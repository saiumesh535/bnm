#!/usr/bin/env python3
"""Three-way macOS benchmark: release bnm vs Volta 2.0.2 vs mise (shims and hook modes).

Requires an existing Volta 2.0.2 installation with Node 22.14.0 + 24.22.0, network access for
bnm/mise to install those Node versions into isolated homes, and a mise binary at $MISE
(or passed as the first argument). Does not change the host Volta installation.

mise has two activation models:
  * shims: every `node` invocation goes through a mise shim (directly comparable to bnm/Volta).
  * hook-env (default): the shell hook runs `mise hook-env` on directory changes/prompts and puts
    the selected Node's real bin directory on PATH, so `node` itself bypasses mise. We measure
    the per-command cost of the node binary itself as the direct-Node row, plus the hook-env
    calculation separately.
"""
from __future__ import annotations

import json
import os
import platform
import re
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BLOOD = os.environ.get("BLOOD", str(Path.home() / ".blood/bin/blood"))
BNM = REPO / "dist/bnm-macos-arm64"
VOLTA_BIN = Path.home() / ".volta/bin"
VOLTA = VOLTA_BIN / "volta"
VOLTA_HOME = Path.home() / ".volta"
NODE_A = "22.14.0"
NODE_B = "24.22.0"
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
RUNS = 40
CPU_RUNS = 40
MEM_RUNS = 7
WARMUP = 5
MISE = Path(os.environ.get("MISE") or (sys.argv[1] if len(sys.argv) > 1 else "")).expanduser()


def run(cmd, cwd=None, env=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"failed: {cmd}\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")
    return r


def pct(vals, p):
    s = sorted(vals)
    k = max(0, min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1)))))
    return s[k]


def stats(vals):
    return {"runs": len(vals), "median_ms": round(statistics.median(vals), 3),
            "p95_ms": round(pct(vals, 95), 3)}


def timed(fn, n, cpu=False):
    for _ in range(WARMUP):
        fn()
    vals = []
    for _ in range(n):
        if cpu:
            before = resource.getrusage(resource.RUSAGE_CHILDREN)
            fn()
            after = resource.getrusage(resource.RUSAGE_CHILDREN)
            vals.append(((after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)) * 1000.0)
        else:
            t0 = time.perf_counter_ns()
            fn()
            vals.append((time.perf_counter_ns() - t0) / 1e6)
    return stats(vals)


def max_rss_bytes(cmd, cwd, env):
    r = subprocess.run(["/usr/bin/time", "-l", *cmd], cwd=cwd, env=env, text=True, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"time failed: {cmd}\n{r.stderr}")
    m = re.search(r"(\d+)\s+maximum resident set size", r.stderr)
    if not m:
        raise RuntimeError(r.stderr)
    return int(m.group(1))


def du_kib(path: Path) -> int:
    return int(run(["du", "-sk", str(path)]).stdout.split()[0])


def main():
    if not BNM.exists():
        raise SystemExit("build the release binary first: scripts/build-release.sh")
    if not VOLTA.exists():
        raise SystemExit("Volta 2.0.2 is required")
    if not MISE.exists() or not os.access(MISE, os.X_OK):
        raise SystemExit("set MISE=/path/to/mise (or pass it as the first argument)")

    work = Path(tempfile.mkdtemp(prefix="bnm-three-"))
    empty_home = work / "empty-home"
    empty_home.mkdir()
    bnm_home = work / "bnm-home"
    mise_data = work / "mise-data"
    mise_cfg = work / "mise-config"
    mise_cache = work / "mise-cache"
    mise_state = work / "mise-state"
    mise_home = work / "mise-home"
    for d in (mise_data, mise_cfg, mise_cache, mise_state, mise_home):
        d.mkdir()

    proj_a = work / "proj22"
    proj_b = work / "proj24"
    for p, v in ((proj_a, NODE_A), (proj_b, NODE_B)):
        p.mkdir()
        (p / "package.json").write_text(json.dumps({"name": p.name, "volta": {"node": v}}, indent=2) + "\n")
        (p / ".mise.toml").write_text(f'[tools]\nnode = "{v}"\n')

    bnm_env = {"HOME": str(empty_home), "PATH": SYSTEM_PATH, "BNM_HOME": str(bnm_home),
               "LANG": "C", "LC_ALL": "C"}
    volta_env = {"HOME": str(Path.home()), "PATH": f"{VOLTA_BIN}:{SYSTEM_PATH}", "LANG": "C",
                 "LC_ALL": "C"}
    mise_env = {"HOME": str(mise_home), "PATH": f"{MISE.parent}:{SYSTEM_PATH}",
                "MISE_DATA_DIR": str(mise_data), "MISE_CONFIG_DIR": str(mise_cfg),
                "MISE_CACHE_DIR": str(mise_cache), "MISE_STATE_DIR": str(mise_state),
                "MISE_TRUSTED_CONFIG_PATHS": str(work), "MISE_YES": "1",
                "LANG": "C", "LC_ALL": "C"}

    # Provision isolated homes.
    r = run([str(BNM), "install", f"node@{NODE_A}", f"node@{NODE_B}"], work, bnm_env, check=False)
    if r.returncode != 0:
        raise SystemExit(f"bnm install failed:\n{r.stderr}")
    run([str(BNM), "activate", "zsh"], work, bnm_env)
    for v in (NODE_A, NODE_B):
        r = run([str(MISE), "install", f"node@{v}"], work, mise_env, check=False)
        if r.returncode != 0:
            raise SystemExit(f"mise install node@{v} failed:\n{r.stdout}\n{r.stderr}")
    run([str(MISE), "reshim"], work, mise_env, check=False)

    bnm_shim_env = dict(bnm_env); bnm_shim_env["PATH"] = f"{bnm_home / 'bin'}:{SYSTEM_PATH}"
    mise_shim_env = dict(mise_env); mise_shim_env["PATH"] = f"{mise_data / 'shims'}:{SYSTEM_PATH}"
    # A fresh interactive-like environment for one mise hook-env calculation (the work a
    # default-activated shell does when the directory changes and tools need exporting).
    mise_hook_env = dict(mise_env)
    mise_hook_env.update({"PATH": SYSTEM_PATH, "MISE_SHELL": "zsh",
                          "__MISE_ACTIVATE_DIR": str(MISE.parent)})

    shims = {
        "bnm": bnm_home / "bin/node",
        "volta": VOLTA_BIN / "node",
        "mise": mise_data / "shims/node",
    }
    shim_envs = {"bnm": bnm_shim_env, "volta": volta_env, "mise": mise_shim_env}
    direct_node = bnm_home / f"nodes/{NODE_A}/bin/node"
    mise_direct = mise_data / f"installs/node/{NODE_A}/bin/node"
    volta_direct = VOLTA_HOME / f"tools/image/node/{NODE_A}/bin/node"

    # Verify all modes resolve the right Node in both projects.
    for name, shim in shims.items():
        for p, v in ((proj_a, NODE_A), (proj_b, NODE_B)):
            r = run([str(shim), "--version"], p, shim_envs[name])
            got = r.stdout.strip().lstrip("v")
            if got != v:
                raise SystemExit(f"{name} shim gave {got} in {p.name}, expected {v}: {r.stderr}")
    for p, v in ((proj_a, NODE_A), (proj_b, NODE_B)):
        got = run([str(mise_direct) if p == proj_a else str(mise_data / f"installs/node/{NODE_B}/bin/node"), "--version"], p, mise_env).stdout.strip().lstrip("v")
        if got != v:
            raise SystemExit("mise direct node mismatch")

    def cmd(fn):
        return fn

    benches = {
        "direct_node_a": (lambda: run([str(direct_node), "--version"], proj_a, bnm_env)),
        "bnm_shim_a": (lambda: run([str(shims["bnm"]), "--version"], proj_a, bnm_shim_env)),
        "bnm_shim_b": (lambda: run([str(shims["bnm"]), "--version"], proj_b, bnm_shim_env)),
        "volta_shim_a": (lambda: run([str(shims["volta"]), "--version"], proj_a, volta_env)),
        "volta_shim_b": (lambda: run([str(shims["volta"]), "--version"], proj_b, volta_env)),
        "mise_shim_a": (lambda: run([str(shims["mise"]), "--version"], proj_a, mise_shim_env)),
        "mise_shim_b": (lambda: run([str(shims["mise"]), "--version"], proj_b, mise_shim_env)),
        "mise_hook_env_a": (lambda: run([str(MISE), "hook-env"], proj_a, mise_hook_env)),
        "mise_hook_env_b": (lambda: run([str(MISE), "hook-env"], proj_b, mise_hook_env)),
        "bnm_which": (lambda: run([str(BNM), "which", "node"], proj_a, bnm_env)),
        "volta_which": (lambda: run([str(VOLTA), "which", "node"], proj_a, volta_env)),
        "mise_which": (lambda: run([str(MISE), "which", "node"], proj_a, mise_env)),
        "bnm_list": (lambda: run([str(BNM), "list"], proj_a, bnm_env)),
        "volta_list": (lambda: run([str(VOLTA), "list"], proj_a, volta_env)),
        "mise_ls": (lambda: run([str(MISE), "ls"], proj_a, mise_env)),
        "bnm_version": (lambda: run([str(BNM), "--version"], proj_a, bnm_env)),
        "volta_version": (lambda: run([str(VOLTA), "--version"], proj_a, volta_env)),
        "mise_version": (lambda: run([str(MISE), "--version"], proj_a, mise_env)),
    }
    res = {"environment": {"macos": run(["sw_vers", "-productVersion"]).stdout.strip(),
                           "cpu": run(["sysctl", "-n", "machdep.cpu.brand_string"]).stdout.strip(),
                           "blood": "0.0.26", "volta": run([str(VOLTA), "--version"], env=volta_env).stdout.strip(),
                           "mise": run([str(MISE), "--version"], env=mise_env).stdout.strip(),
                           "nodes": [NODE_A, NODE_B], "runs": RUNS, "cpu_runs": CPU_RUNS},
           "wall": {}, "cpu": {}, "rss_kb": {}, "size": {}}
    for key, fn in benches.items():
        res["wall"][key] = timed(fn, RUNS)
        res["cpu"][key] = timed(fn, CPU_RUNS, cpu=True)

    def mem(fn):
        # reuse the same command line/environment but wrap it with /usr/bin/time -l
        pass

    mem_targets = {
        "bnm_which": ([str(BNM), "which", "node"], proj_a, bnm_env),
        "volta_which": ([str(VOLTA), "which", "node"], proj_a, volta_env),
        "mise_which": ([str(MISE), "which", "node"], proj_a, mise_env),
        "bnm_list": ([str(BNM), "list"], proj_a, bnm_env),
        "volta_list": ([str(VOLTA), "list"], proj_a, volta_env),
        "mise_ls": ([str(MISE), "ls"], proj_a, mise_env),
        "bnm_version": ([str(BNM), "--version"], proj_a, bnm_env),
        "volta_version": ([str(VOLTA), "--version"], proj_a, volta_env),
        "mise_version": ([str(MISE), "--version"], proj_a, mise_env),
        "mise_hook_env": ([str(MISE), "hook-env"], proj_a, mise_hook_env),
    }
    for key, (c, cwd, env) in mem_targets.items():
        res["rss_kb"][key] = round(statistics.median([max_rss_bytes(c, cwd, env) for _ in range(MEM_RUNS)]) / 1024.0)

    res["size"] = {
        "bnm_binary_bytes": BNM.stat().st_size,
        "volta_cli_bytes": (VOLTA_BIN / "volta").stat().st_size,
        "volta_shim_bytes": (VOLTA_BIN / "volta-shim").stat().st_size,
        "mise_binary_bytes": MISE.stat().st_size,
        "bnm_node_dir_kib": du_kib(bnm_home / f"nodes/{NODE_A}"),
        "mise_node_dir_kib": du_kib(mise_data / f"installs/node/{NODE_A}"),
        "volta_node_dir_kib": du_kib(VOLTA_HOME / f"tools/image/node/{NODE_A}"),
    }
    res["derived"] = {
        "bnm_wall_overhead_ms": round(res["wall"]["bnm_shim_a"]["median_ms"] - res["wall"]["direct_node_a"]["median_ms"], 3),
        "volta_wall_overhead_ms": round(res["wall"]["volta_shim_a"]["median_ms"] - res["wall"]["direct_node_a"]["median_ms"], 3),
        "mise_wall_overhead_ms": round(res["wall"]["mise_shim_a"]["median_ms"] - res["wall"]["direct_node_a"]["median_ms"], 3),
        "bnm_cpu_overhead_ms": round(res["cpu"]["bnm_shim_a"]["median_ms"] - res["cpu"]["direct_node_a"]["median_ms"], 3),
        "volta_cpu_overhead_ms": round(res["cpu"]["volta_shim_a"]["median_ms"] - res["cpu"]["direct_node_a"]["median_ms"], 3),
        "mise_cpu_overhead_ms": round(res["cpu"]["mise_shim_a"]["median_ms"] - res["cpu"]["direct_node_a"]["median_ms"], 3),
    }

    (REPO / "benchmarks").mkdir(exist_ok=True)
    (REPO / "benchmarks/three-way.json").write_text(json.dumps(res, indent=2) + "\n")

    W, C, R, S, D = res["wall"], res["cpu"], res["rss_kb"], res["size"], res["derived"]
    md = f"""# bnm vs Volta vs mise: three-way macOS benchmark

Generated by `benchmarks/three_way.py` on {platform.platform()} ({res['environment']['cpu']}).
bmn 0.1.0 (Blood 0.0.26), Volta {res['environment']['volta']}, mise {res['environment']['mise']}.
Real Node {NODE_A} and {NODE_B}; projects pin their version through `volta.node` and `.mise.toml`.
Warm caches; median of {RUNS} wall runs, {CPU_RUNS} CPU runs. CPU is user+system from
`getrusage(RUSAGE_CHILDREN)`, including the launched Node process when applicable.

## Per-invocation latency through the `node` shim (ms, median / p95)

| Workload | bnm | Volta | mise (shims) |
| --- | ---: | ---: | ---: |
| Project A ({NODE_A}) | {W['bnm_shim_a']['median_ms']:.2f} / {W['bnm_shim_a']['p95_ms']:.2f} | {W['volta_shim_a']['median_ms']:.2f} / {W['volta_shim_a']['p95_ms']:.2f} | {W['mise_shim_a']['median_ms']:.2f} / {W['mise_shim_a']['p95_ms']:.2f} |
| Project B ({NODE_B}) | {W['bnm_shim_b']['median_ms']:.2f} / {W['bnm_shim_b']['p95_ms']:.2f} | {W['volta_shim_b']['median_ms']:.2f} / {W['volta_shim_b']['p95_ms']:.2f} | {W['mise_shim_b']['median_ms']:.2f} / {W['mise_shim_b']['p95_ms']:.2f} |
| Direct Node, no manager | {W['direct_node_a']['median_ms']:.2f} / {W['direct_node_a']['p95_ms']:.2f} | same | same |

Added wall time over direct Node ({NODE_A}): **bnm {D['bnm_wall_overhead_ms']:.2f} ms**, Volta {D['volta_wall_overhead_ms']:.2f} ms,
mise shims {D['mise_wall_overhead_ms']:.2f} ms.

## CPU time per invocation (ms, median)

| Workload | bnm | Volta | mise |
| --- | ---: | ---: | ---: |
| `node --version` through shim, project A | {C['bnm_shim_a']['median_ms']:.2f} | {C['volta_shim_a']['median_ms']:.2f} | {C['mise_shim_a']['median_ms']:.2f} |
| `node --version` through shim, project B | {C['bnm_shim_b']['median_ms']:.2f} | {C['volta_shim_b']['median_ms']:.2f} | {C['mise_shim_b']['median_ms']:.2f} |
| Direct Node baseline | {C['direct_node_a']['median_ms']:.2f} | same | same |
| `which node` (manager only) | {C['bnm_which']['median_ms']:.2f} | {C['volta_which']['median_ms']:.2f} | {C['mise_which']['median_ms']:.2f} |
| list command (manager only) | {C['bnm_list']['median_ms']:.2f} | {C['volta_list']['median_ms']:.2f} | {C['mise_ls']['median_ms']:.2f} (mise ls) |
| `--version` (manager only) | {C['bnm_version']['median_ms']:.2f} | {C['volta_version']['median_ms']:.2f} | {C['mise_version']['median_ms']:.2f} |

Added shim CPU over direct Node: **bnm {D['bnm_cpu_overhead_ms']:.2f} ms**, Volta {D['volta_cpu_overhead_ms']:.2f} ms,
mise shims {D['mise_cpu_overhead_ms']:.2f} ms.

## mise's default hook mode

With `mise activate` (not `--shims`), mise does not wrap each `node` call. On a directory change or prompt
it runs `mise hook-env`, which exports PATH/env; after that, `node` is the real Node binary and costs the
direct-Node row above. The tradeoff is hook work outside the `node` invocation:

| mise hook-env calculation | Wall median / p95 | CPU median | Peak RSS |
| --- | ---: | ---: | ---: |
| Project A ({NODE_A}) | {W['mise_hook_env_a']['median_ms']:.2f} / {W['mise_hook_env_a']['p95_ms']:.2f} ms | {C['mise_hook_env_a']['median_ms']:.2f} ms | {R['mise_hook_env']:.0f} KB |
| Project B ({NODE_B}) | {W['mise_hook_env_b']['median_ms']:.2f} / {W['mise_hook_env_b']['p95_ms']:.2f} ms | {C['mise_hook_env_b']['median_ms']:.2f} ms | — |

This measures one cold hook-env state calculation from a fresh environment (the work needed to export a
tool environment); an interactive shell may skip or shorten recalculation when nothing changed. bnm and
Volta have no hook-env step: their per-command shim is the only overhead.

## Manager-only command latency (wall ms, median / p95)

| Command | bnm | Volta | mise |
| --- | ---: | ---: | ---: |
| Resolve Node path (`which`) | {W['bnm_which']['median_ms']:.2f} / {W['bnm_which']['p95_ms']:.2f} | {W['volta_which']['median_ms']:.2f} / {W['volta_which']['p95_ms']:.2f} | {W['mise_which']['median_ms']:.2f} / {W['mise_which']['p95_ms']:.2f} |
| List | {W['bnm_list']['median_ms']:.2f} / {W['bnm_list']['p95_ms']:.2f} | {W['volta_list']['median_ms']:.2f} / {W['volta_list']['p95_ms']:.2f} | {W['mise_ls']['median_ms']:.2f} / {W['mise_ls']['p95_ms']:.2f} |
| Version | {W['bnm_version']['median_ms']:.2f} / {W['bnm_version']['p95_ms']:.2f} | {W['volta_version']['median_ms']:.2f} / {W['volta_version']['p95_ms']:.2f} | {W['mise_version']['median_ms']:.2f} / {W['mise_version']['p95_ms']:.2f} |

## Peak RSS for manager-only commands (KB)

| Command | bnm | Volta | mise |
| --- | ---: | ---: | ---: |
| Resolve Node path | {R['bnm_which']:.0f} | {R['volta_which']:.0f} | {R['mise_which']:.0f} |
| List | {R['bnm_list']:.0f} | {R['volta_list']:.0f} | {R['mise_ls']:.0f} |
| Version | {R['bnm_version']:.0f} | {R['volta_version']:.0f} | {R['mise_version']:.0f} |

## Footprint

| Item | bnm | Volta | mise |
| --- | ---: | ---: | ---: |
| CLI binary | {S['bnm_binary_bytes']/1024:.0f} KB | {S['volta_cli_bytes']/1024/1024:.1f} MB + {S['volta_shim_bytes']/1024/1024:.1f} MB shim | {S['mise_binary_bytes']/1024/1024:.1f} MB |
| Node {NODE_A} install dir | {S['bnm_node_dir_kib']/1024:.1f} MB | {S['volta_node_dir_kib']/1024:.1f} MB | {S['mise_node_dir_kib']/1024:.1f} MB |

mise is a general multi-tool manager; bnm and Volta (for this comparison) only manage Node. mise's binary
is much larger because it embeds backends for many tools. Node directory sizes differ only in metadata
and layout. All figures are for this machine and workload and are not universal guarantees.
"""
    (REPO / "benchmarks/three-way.md").write_text(md)
    print(md)
    print(f"workdir kept for inspection: {work}")


if __name__ == "__main__":
    main()
