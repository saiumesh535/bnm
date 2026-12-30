#!/usr/bin/env python3
"""Differential Node-selection tests: bnm vs the installed Volta 2.0.2.

Requires network access (for bnm to install the two real Node versions) and an existing
read-only Volta 2.0.2 installation with Node 22.14.0 and 24.22.0. Volta's home is never
changed by this script; it only executes its Node shims and `volta run`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BNM = REPO / "dist/bnm-macos-arm64"
VOLTA_BIN = Path.home() / ".volta/bin"
VOLTA = VOLTA_BIN / "volta"
NODE_A = "22.14.0"
NODE_B = "24.22.0"
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"


def run(cmd, cwd, env, check=True):
    r = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"failed: {cmd}\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")
    return r


def main():
    if not BNM.exists():
        raise SystemExit("build the release binary first: scripts/build-release.sh")
    if not VOLTA.exists():
        raise SystemExit("Volta 2.0.2 is not installed")
    work = Path(tempfile.mkdtemp(prefix="bnm-compat-"))
    home = work / "bnm-home"
    bnm_env = {"HOME": str(work / "empty-home"), "PATH": SYSTEM_PATH, "BNM_HOME": str(home),
               "LANG": "C", "LC_ALL": "C"}
    (work / "empty-home").mkdir()
    volta_env = {"HOME": str(Path.home()), "PATH": f"{VOLTA_BIN}:{SYSTEM_PATH}", "LANG": "C",
                 "LC_ALL": "C"}
    snapshots_before = {}
    for rel in ("layout.v4", "inventory.json"):
        p = Path.home() / ".volta" / rel
        snapshots_before[rel] = p.read_bytes() if p.exists() else None

    r = run([str(BNM), "install", f"node@{NODE_A}", f"node@{NODE_B}"], work, bnm_env, check=False)
    print(r.stderr, file=sys.stderr)
    if r.returncode != 0:
        raise SystemExit("bnm failed to install comparison Nodes")
    run([str(BNM), "activate", "zsh"], work, bnm_env)

    def manifest(path: Path, data: dict):
        path.mkdir(parents=True, exist_ok=True)
        (path / "package.json").write_text(json.dumps(data, indent=2) + "\n")

    a = work / "a"
    manifest(a, {"name": "a", "volta": {"node": NODE_A, "npm": "10.9.2"}})
    b = work / "b"
    manifest(b, {"name": "b", "volta": {"node": NODE_B}})
    nested = b / "packages/tool"
    manifest(nested, {"name": "tool", "volta": {"extends": "../../package.json"}})
    no_volta = b / "other/deep"
    manifest(b / "other", {"name": "other"})
    no_volta.mkdir(parents=True)
    # a package inside node_modules must not become the project root
    nm = b / "node_modules/some-pkg"
    manifest(nm, {"name": "some-pkg", "volta": {"node": NODE_A}})

    cases = [
        ("pin A", a, NODE_A),
        ("pin B", b, NODE_B),
        ("nested extends", nested, NODE_B),
        ("nearest package.json without volta uses default", no_volta, NODE_B),
        ("node_modules package is skipped", nm, NODE_B),
    ]
    for label, cwd, expected in cases:
        eb = dict(bnm_env); eb["PATH"] = f"{home / 'bin'}:{SYSTEM_PATH}"
        ev = dict(volta_env); ev["PATH"] = f"{VOLTA_BIN}:{SYSTEM_PATH}"
        rb = run([str(home / "bin/node"), "--version"], cwd, eb)
        rv = run([str(VOLTA_BIN / "node"), "--version"], cwd, ev)
        got_b = rb.stdout.strip().lstrip("v")
        got_v = rv.stdout.strip().lstrip("v")
        assert got_b == got_v == expected, f"{label}: bnm={got_b} volta={got_v} expected={expected}"
        print(f"ok  {label}: both {expected}")

    # run --node overrides without changing configuration
    rb = run([str(BNM), "run", "--node", NODE_B, "--", "node", "--version"], a, bnm_env)
    rv = run([str(VOLTA), "run", "--node", NODE_B, "node", "--version"], a, volta_env)
    assert rb.stdout.strip().lstrip("v") == rv.stdout.strip().lstrip("v") == NODE_B
    assert json.loads((a / "package.json").read_text())["volta"]["node"] == NODE_A
    print(f"ok  run --node override in project A: both {NODE_B}")

    # `which node` resolves to the same version directory for both in project A.
    rb = run([str(BNM), "which", "node"], a, bnm_env)
    rv = run([str(VOLTA), "which", "node"], a, volta_env)
    assert f"/{NODE_A}/bin/node" in rb.stdout and f"/{NODE_A}/bin/node" in rv.stdout, (rb.stdout, rv.stdout)
    print(f"ok  which node in project A: both select {NODE_A}")

    # non-interference: Volta's declared layout/inventory did not change during the run
    for rel, before in snapshots_before.items():
        p = Path.home() / ".volta" / rel
        after = p.read_bytes() if p.exists() else None
        assert after == before, f"Volta file changed unexpectedly: {rel}"
    print("ok  Volta home sentinel files unchanged")

    shutil.rmtree(work, ignore_errors=True)
    print("differential compatibility checks passed")


if __name__ == "__main__":
    main()
