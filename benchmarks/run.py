#!/usr/bin/env python3
"""Benchmark release bnm against the installed Volta 2.0.2.

Writes benchmarks/results.json and benchmarks/latest.md. This uses real Node distributions
and the existing host Volta installation read-only (its normal shims are executed).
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
BNM = REPO / "dist/bnm-macos-arm64"
BLOOD = os.environ.get("BLOOD", str(Path.home() / ".blood/bin/blood"))
VOLTA_BIN = Path.home() / ".volta/bin"
VOLTA = VOLTA_BIN / "volta"
VOLTA_HOME = Path.home() / ".volta"
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
NODE_A = "22.14.0"
NODE_B = "24.22.0"
SHIM_RUNS = 60
CLI_RUNS = 40
MEM_RUNS = 7
CPU_RUNS = 40
WARMUP = 5


def run(cmd, cwd=None, env=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"command failed: {cmd}\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")
    return r


def pct(values, p):
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1)))))
    return s[k]


def samples(fn, n, warmup=WARMUP):
    for _ in range(warmup):
        fn()
    vals = []
    for _ in range(n):
        t0 = time.perf_counter_ns()
        fn()
        vals.append((time.perf_counter_ns() - t0) / 1e6)
    return vals


def stats(vals):
    return {
        "runs": len(vals),
        "median_ms": round(statistics.median(vals), 3),
        "mean_ms": round(statistics.mean(vals), 3),
        "p95_ms": round(pct(vals, 95), 3),
        "min_ms": round(min(vals), 3),
        "max_ms": round(max(vals), 3),
    }


def cpu_samples(fn, n, warmup=WARMUP):
    """Total CPU time (user + system, ms) consumed by the child process tree per run."""
    for _ in range(warmup):
        fn()
    vals = []
    for _ in range(n):
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        fn()
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        user = after.ru_utime - before.ru_utime
        sys_ = after.ru_stime - before.ru_stime
        vals.append((user + sys_) * 1000.0)
    return vals


def max_rss_bytes(cmd, cwd, env):
    r = subprocess.run(["/usr/bin/time", "-l", *cmd], cwd=cwd, env=env, text=True, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"time failed: {cmd}\n{r.stderr}")
    m = re.search(r"(\d+)\s+maximum resident set size", r.stderr)
    if not m:
        raise RuntimeError(f"could not parse /usr/bin/time -l output:\n{r.stderr}")
    return int(m.group(1))


def du_kib(path: Path) -> int:
    r = run(["du", "-sk", str(path)])
    return int(r.stdout.split()[0])


def main():
    if not BNM.exists():
        raise SystemExit(f"release binary missing: {BNM}; run scripts/build-release.sh")
    if not VOLTA.exists():
        raise SystemExit(f"Volta 2.0.2 is required for comparison: {VOLTA}")
    work = Path(tempfile.mkdtemp(prefix="bnm-bench-"))
    home = work / "bnm-home"
    isolated_home = work / "empty-home"
    isolated_home.mkdir()
    proj_a = work / "proj-a"
    proj_b = work / "proj-b"
    for p, v in ((proj_a, NODE_A), (proj_b, NODE_B)):
        p.mkdir()
        (p / "package.json").write_text(json.dumps({"name": p.name, "volta": {"node": v}}, indent=2) + "\n")

    base = {"HOME": str(isolated_home), "PATH": SYSTEM_PATH, "LANG": "C", "LC_ALL": "C",
            "BNM_HOME": str(home)}
    bnm_cli_env = dict(base)
    volta_cli_env = {"HOME": str(Path.home()), "PATH": f"{VOLTA_BIN}:{SYSTEM_PATH}", "LANG": "C",
                     "LC_ALL": "C"}
    # read-only in the sense that only shim execution occurs; no install/config calls on Volta.
    check_volta = run([str(VOLTA_BIN / "node"), "--version"], cwd=proj_a, env=dict(volta_cli_env), check=False)
    print("Volta fixture check:", check_volta.stdout.strip(), check_volta.stderr.strip(), file=sys.stderr)

    # Install the two versions into the isolated bnm home using the release binary.
    if not (home / f"nodes/{NODE_A}/bin/node").exists() or not (home / f"nodes/{NODE_B}/bin/node").exists():
        r = run([str(BNM), "install", f"node@{NODE_A}", f"node@{NODE_B}"], cwd=work, env=bnm_cli_env, check=False)
        print(r.stdout, r.stderr, file=sys.stderr)
        if r.returncode != 0:
            raise SystemExit("failed to install benchmark Nodes")
    # activate to create shims (writes only inside the isolated home)
    run([str(BNM), "activate", "zsh"], cwd=work, env=bnm_cli_env)

    bnm_shim_env = dict(base)
    bnm_shim_env["PATH"] = f"{home / 'bin'}:{SYSTEM_PATH}"
    volta_shim_env = dict(volta_cli_env)

    def shim(manager, project, arg="--version"):
        env = bnm_shim_env if manager == "bnm" else volta_shim_env
        r = run([str((home / "bin" if manager == "bnm" else VOLTA_BIN) / "node"), arg], cwd=project, env=env)
        return r.stdout.strip()

    # Assert both managers actually use the right version for each project.
    for p, v in ((proj_a, NODE_A), (proj_b, NODE_B)):
        got_b = shim("bnm", p).lstrip("v")
        got_v = shim("volta", p).lstrip("v")
        if got_b != v or got_v != v:
            raise SystemExit(f"fixture mismatch in {p}: bnm={got_b} volta={got_v}, expected {v}")

    direct = {
        "bnm": home / f"nodes/{NODE_A}/bin/node",
        "volta": VOLTA_HOME / f"tools/image/node/{NODE_A}/bin/node",
    }

    results = {"environment": {
        "machine": platform.machine(), "system": platform.platform(),
        "macos": run(["sw_vers", "-productVersion"]).stdout.strip(),
        "cpu": run(["sysctl", "-n", "machdep.cpu.brand_string"]).stdout.strip(),
        "blood": "0.0.26", "bnm": "0.1.0", "volta": run([str(VOLTA), "--version"], env=volta_cli_env).stdout.strip(),
        "nodes": [NODE_A, NODE_B], "shim_runs": SHIM_RUNS, "cli_runs": CLI_RUNS,
        "timing": "wall clock, warm caches, single process at a time, ms",
    }, "latency": {}, "cpu": {}, "memory": {}, "size": {}}

    def measure(key, fn, n):
        results["latency"][key] = stats(samples(fn, n))

    # 1. Direct Node vs each manager's node shim in the pinned project (same Node version).
    measure("direct_node_version", lambda: run([str(direct["bnm"]), "--version"], cwd=proj_a, env=base), SHIM_RUNS)
    measure("bnm_shim_node_version", lambda: run([str(home / "bin/node"), "--version"], cwd=proj_a, env=bnm_shim_env), SHIM_RUNS)
    measure("volta_shim_node_version", lambda: run([str(VOLTA_BIN / "node"), "--version"], cwd=proj_a, env=volta_shim_env), SHIM_RUNS)
    # 2. Switching between two pinned projects, repeatedly running the shim.
    measure("bnm_shim_project_a", lambda: run([str(home / "bin/node"), "--version"], cwd=proj_a, env=bnm_shim_env), SHIM_RUNS)
    measure("bnm_shim_project_b", lambda: run([str(home / "bin/node"), "--version"], cwd=proj_b, env=bnm_shim_env), SHIM_RUNS)
    measure("volta_shim_project_a", lambda: run([str(VOLTA_BIN / "node"), "--version"], cwd=proj_a, env=volta_shim_env), SHIM_RUNS)
    measure("volta_shim_project_b", lambda: run([str(VOLTA_BIN / "node"), "--version"], cwd=proj_b, env=volta_shim_env), SHIM_RUNS)
    # 3. Control commands.
    measure("bnm_which_node", lambda: run([str(BNM), "which", "node"], cwd=proj_a, env=bnm_cli_env), CLI_RUNS)
    measure("volta_which_node", lambda: run([str(VOLTA), "which", "node"], cwd=proj_a, env=volta_cli_env), CLI_RUNS)
    measure("bnm_list", lambda: run([str(BNM), "list"], cwd=proj_a, env=bnm_cli_env), CLI_RUNS)
    measure("volta_list", lambda: run([str(VOLTA), "list"], cwd=proj_a, env=volta_cli_env), CLI_RUNS)
    measure("bnm_version", lambda: run([str(BNM), "--version"], cwd=proj_a, env=bnm_cli_env), CLI_RUNS)
    measure("volta_version", lambda: run([str(VOLTA), "--version"], cwd=proj_a, env=volta_cli_env), CLI_RUNS)

    # CPU time (user + system) for the same workloads. For shim rows this includes Node itself.
    cpu_cases = {
        "direct_node_version": lambda: run([str(direct["bnm"]), "--version"], cwd=proj_a, env=base),
        "bnm_shim_node_version": lambda: run([str(home / "bin/node"), "--version"], cwd=proj_a, env=bnm_shim_env),
        "volta_shim_node_version": lambda: run([str(VOLTA_BIN / "node"), "--version"], cwd=proj_a, env=volta_shim_env),
        "bnm_which_node": lambda: run([str(BNM), "which", "node"], cwd=proj_a, env=bnm_cli_env),
        "volta_which_node": lambda: run([str(VOLTA), "which", "node"], cwd=proj_a, env=volta_cli_env),
        "bnm_list": lambda: run([str(BNM), "list"], cwd=proj_a, env=bnm_cli_env),
        "volta_list": lambda: run([str(VOLTA), "list"], cwd=proj_a, env=volta_cli_env),
        "bnm_version": lambda: run([str(BNM), "--version"], cwd=proj_a, env=bnm_cli_env),
        "volta_version": lambda: run([str(VOLTA), "--version"], cwd=proj_a, env=volta_cli_env),
    }
    for key, fn in cpu_cases.items():
        results["cpu"][key] = stats(cpu_samples(fn, CPU_RUNS))
    direct_cpu = results["cpu"]["direct_node_version"]["median_ms"]
    results["cpu_overhead_ms"] = {
        "bnm": round(results["cpu"]["bnm_shim_node_version"]["median_ms"] - direct_cpu, 3),
        "volta": round(results["cpu"]["volta_shim_node_version"]["median_ms"] - direct_cpu, 3),
    }

    # Derived shim overhead: same Node, same `--version`, shim minus direct.
    direct_med = results["latency"]["direct_node_version"]["median_ms"]
    results["shim_overhead_ms"] = {
        "bnm": round(results["latency"]["bnm_shim_node_version"]["median_ms"] - direct_med, 3),
        "volta": round(results["latency"]["volta_shim_node_version"]["median_ms"] - direct_med, 3),
    }

    # Memory for manager-only commands; excludes Node child processes (these commands do not launch Node).
    def mem(command, cwd, env):
        return statistics.median([max_rss_bytes(command, cwd, env) for _ in range(MEM_RUNS)])

    results["memory"]["bnm"] = {
        "which_node_max_rss_bytes": mem([str(BNM), "which", "node"], proj_a, bnm_cli_env),
        "list_max_rss_bytes": mem([str(BNM), "list"], proj_a, bnm_cli_env),
        "version_max_rss_bytes": mem([str(BNM), "--version"], proj_a, bnm_cli_env),
    }
    results["memory"]["volta"] = {
        "which_node_max_rss_bytes": mem([str(VOLTA), "which", "node"], proj_a, volta_cli_env),
        "list_max_rss_bytes": mem([str(VOLTA), "list"], proj_a, volta_cli_env),
        "version_max_rss_bytes": mem([str(VOLTA), "--version"], proj_a, volta_cli_env),
    }

    results["size"] = {
        "bnm_binary_bytes": BNM.stat().st_size,
        "volta_cli_bytes": (VOLTA_BIN / "volta").stat().st_size,
        "volta_shim_bytes": (VOLTA_BIN / "volta-shim").stat().st_size,
        "bnm_node_dir_kib": du_kib(home / f"nodes/{NODE_A}"),
        "volta_node_dir_kib": du_kib(VOLTA_HOME / f"tools/image/node/{NODE_A}"),
    }

    out_dir = REPO / "benchmarks"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(results, indent=2) + "\n")

    L = results["latency"]
    O = results["shim_overhead_ms"]
    C = results["cpu"]
    CO = results["cpu_overhead_ms"]
    M = results["memory"]
    S = results["size"]
    md = f"""# bnm vs Volta 2.0.2: release measurements

Generated by `benchmarks/run.py` on {platform.platform()} ({results['environment']['cpu']}), Blood 0.0.26.
Warm caches, one process at a time, wall-clock milliseconds. bnm is the release binary (`dist/bnm-macos-arm64`).
Both tools use real Node v{NODE_A} and v{NODE_B} in projects pinned through `package.json` -> `volta.node`.
Volta's existing installation was used read-only (shims executed normally); no Volta configuration was changed.

## Speed (median / p95, ms)

| Workload | bnm | Volta | Runs |
| --- | ---: | ---: | ---: |
| Direct `node --version` (no manager) | {L['direct_node_version']['median_ms']:.2f} / {L['direct_node_version']['p95_ms']:.2f} | same binary baseline | {SHIM_RUNS} |
| `node --version` in project A through shim | {L['bnm_shim_project_a']['median_ms']:.2f} / {L['bnm_shim_project_a']['p95_ms']:.2f} | {L['volta_shim_project_a']['median_ms']:.2f} / {L['volta_shim_project_a']['p95_ms']:.2f} | {SHIM_RUNS} |
| `node --version` in project B through shim | {L['bnm_shim_project_b']['median_ms']:.2f} / {L['bnm_shim_project_b']['p95_ms']:.2f} | {L['volta_shim_project_b']['median_ms']:.2f} / {L['volta_shim_project_b']['p95_ms']:.2f} | {SHIM_RUNS} |
| `which node` | {L['bnm_which_node']['median_ms']:.2f} / {L['bnm_which_node']['p95_ms']:.2f} | {L['volta_which_node']['median_ms']:.2f} / {L['volta_which_node']['p95_ms']:.2f} | {CLI_RUNS} |
| `list` | {L['bnm_list']['median_ms']:.2f} / {L['bnm_list']['p95_ms']:.2f} | {L['volta_list']['median_ms']:.2f} / {L['volta_list']['p95_ms']:.2f} | {CLI_RUNS} |
| `--version` | {L['bnm_version']['median_ms']:.2f} / {L['bnm_version']['p95_ms']:.2f} | {L['volta_version']['median_ms']:.2f} / {L['volta_version']['p95_ms']:.2f} | {CLI_RUNS} |

**Added shim overhead** (shim median minus direct `node --version` median, same Node {NODE_A}):
bnm **{O['bnm']:.2f} ms**, Volta **{O['volta']:.2f} ms**. This is the cost of `exec`-ing the real Node binary;
Node's own startup dominates both rows. Volta's reported overhead is whatever remained above the direct
baseline on this machine, including measurement noise.

## CPU time (user + system, median ms per invocation, child process tree)

| Workload | bnm | Volta | Runs |
| --- | ---: | ---: | ---: |
| Direct `node --version` (no manager) | {C['direct_node_version']['median_ms']:.2f} | same binary baseline | {CPU_RUNS} |
| `node --version` through shim, project A (includes Node) | {C['bnm_shim_node_version']['median_ms']:.2f} | {C['volta_shim_node_version']['median_ms']:.2f} | {CPU_RUNS} |
| `which node` (manager only) | {C['bnm_which_node']['median_ms']:.2f} | {C['volta_which_node']['median_ms']:.2f} | {CPU_RUNS} |
| `list` (manager only) | {C['bnm_list']['median_ms']:.2f} | {C['volta_list']['median_ms']:.2f} | {CPU_RUNS} |
| `--version` (manager only) | {C['bnm_version']['median_ms']:.2f} | {C['volta_version']['median_ms']:.2f} | {CPU_RUNS} |

**Added shim CPU** (shim median minus direct `node --version` median):
bnm **{CO['bnm']:.2f} ms**, Volta **{CO['volta']:.2f} ms** of CPU per invocation. Shim rows include Node's
own CPU time; manager-only rows show bnm's resolver/startup versus Volta's. CPU is user+system time from
`getrusage(RUSAGE_CHILDREN)`, so it is less sensitive to background load than wall time.

## Memory (maximum RSS, manager-only commands, KB)

| Command | bnm | Volta |
| --- | ---: | ---: |
| `which node` | {M['bnm']['which_node_max_rss_bytes']/1024:.0f} | {M['volta']['which_node_max_rss_bytes']/1024:.0f} |
| `list` | {M['bnm']['list_max_rss_bytes']/1024:.0f} | {M['volta']['list_max_rss_bytes']/1024:.0f} |
| `--version` | {M['bnm']['version_max_rss_bytes']/1024:.0f} | {M['volta']['version_max_rss_bytes']/1024:.0f} |

Manager-only peak RSS excludes Node itself. A shim's Node execution is an `exec` (bnm) or an equivalent
hand-off (Volta), so the steady-state process is Node, not the manager.

## Footprint

| Item | bnm | Volta |
| --- | ---: | ---: |
| CLI binary | {S['bnm_binary_bytes']/1024:.0f} KB | {S['volta_cli_bytes']/1024/1024:.1f} MB (`volta`) |
| Shim launcher | same binary (hard copies named node/npm/npx/corepack) | {S['volta_shim_bytes']/1024/1024:.1f} MB (`volta-shim`) |
| Installed Node {NODE_A} directory | {S['bnm_node_dir_kib']/1024:.1f} MB | {S['volta_node_dir_kib']/1024:.1f} MB |

Directory sizes are from `du -sk`; they are nearly identical because both store the same official Node
distribution. The numbers describe this one macOS arm64 machine and should not be read as universal.
"""
    (out_dir / "latest.md").write_text(md)
    print(md)
    print(f"workdir kept for inspection: {work}")


if __name__ == "__main__":
    main()
