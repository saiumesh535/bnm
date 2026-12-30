#!/usr/bin/env python3
"""Black-box tests for bnm on macOS.

The suite builds the Blood binary, serves synthetic Node distributions from a local HTTP
server, and runs every command with an isolated BNM_HOME/HOME/PATH. No real Node download
or host Volta installation is touched.
"""
from __future__ import annotations

import functools
import hashlib
import http.server
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BLOOD = os.environ.get("BLOOD") or str(Path.home() / ".blood/bin/blood")
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
PLATFORM_TRIPLE = "darwin-arm64"
INDEX_FILE = "osx-arm64-tar"

RELEASES = [
    # newest first, like nodejs.org/dist/index.json
    {"version": "v27.0.0", "lts": False, "files": [INDEX_FILE]},
    {"version": "v26.1.0", "lts": False, "files": [INDEX_FILE]},
    {"version": "v25.4.0", "lts": False, "files": [INDEX_FILE]},
    {"version": "v24.2.0", "lts": "Krypton", "files": [INDEX_FILE]},
    {"version": "v24.1.0", "lts": "Krypton", "files": [INDEX_FILE]},
    {"version": "v22.5.0", "lts": "Jod", "files": [INDEX_FILE]},
    {"version": "v21.0.0", "lts": False, "files": ["linux-x64"]},
    {"version": "v20.1.0", "lts": "Iron", "files": [INDEX_FILE]},
]


def fake_node_script(version: str) -> bytes:
    return f"""#!/bin/sh
case "$1" in
  -v|--version) echo "v{version}"; exit 0 ;;
esac
if [ -n "$1" ]; then
  case "$1" in
    *npm-cli.js) shift; echo "npm({version}) $*"; exit 0 ;;
    *npx-cli.js) shift; echo "npx({version}) $*"; exit 0 ;;
    *corepack.js) shift; echo "corepack({version}) $*"; exit 0 ;;
  esac
  echo "node({version}) $*"
else
  echo "node({version})"
fi
""".encode()


def add_tar_bytes(tar: tarfile.TarFile, name: str, data: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = mode
    info.mtime = 1_700_000_000
    tar.addfile(info, io.BytesIO(data))


def add_tar_symlink(tar: tarfile.TarFile, name: str, target: str) -> None:
    info = tarfile.TarInfo(name)
    info.type = tarfile.SYMTYPE
    info.linkname = target
    info.mode = 0o777
    info.mtime = 1_700_000_000
    tar.addfile(info)


def make_archive(path: Path, version: str, corepack: bool = True, evil: str | None = None) -> str:
    root = f"node-v{version}-{PLATFORM_TRIPLE}"
    with tarfile.open(path, "w:gz") as tar:
        add_tar_bytes(tar, f"{root}/bin/node", fake_node_script(version), 0o755)
        add_tar_bytes(tar, f"{root}/lib/node_modules/npm/bin/npm-cli.js", b"// npm\n")
        add_tar_bytes(tar, f"{root}/lib/node_modules/npm/bin/npx-cli.js", b"// npx\n")
        add_tar_symlink(tar, f"{root}/bin/npm", "../lib/node_modules/npm/bin/npm-cli.js")
        add_tar_symlink(tar, f"{root}/bin/npx", "../lib/node_modules/npm/bin/npx-cli.js")
        if corepack:
            add_tar_bytes(tar, f"{root}/lib/node_modules/corepack/dist/corepack.js", b"// corepack\n")
            add_tar_symlink(tar, f"{root}/bin/corepack", "../lib/node_modules/corepack/dist/corepack.js")
        if evil == "traversal":
            add_tar_bytes(tar, f"{root}/../../bnm-evil", b"bad")
        elif evil == "symlink":
            add_tar_symlink(tar, f"{root}/bin/evil", "../../../etc/passwd")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest


class Fixture:
    def __init__(self, root: Path):
        self.root = root
        self.counts: dict[str, int] = {}
        for r in RELEASES:
            v = r["version"][1:]
            # Node 26 in this fixture mirrors a real world case where Corepack is absent.
            corepack = not v.startswith("26.")
            pkg = root / ("v" + v)
            pkg.mkdir(parents=True)
            archive = pkg / f"node-v{v}-{PLATFORM_TRIPLE}.tar.gz"
            digest = make_archive(archive, v, corepack=corepack)
            (pkg / "SHASUMS256.txt").write_text(f"{digest}  {archive.name}\n")
        # Evil archives for integrity tests (never referenced by the production index).
        for ver, kind in [("99.0.0", "traversal"), ("99.0.1", "symlink")]:
            pkg = root / ("v" + ver)
            pkg.mkdir(parents=True, exist_ok=True)
            archive = pkg / f"node-v{ver}-{PLATFORM_TRIPLE}.tar.gz"
            digest = make_archive(archive, ver, evil=kind)
            (pkg / "SHASUMS256.txt").write_text(f"{digest}  {archive.name}\n")
        # Node 27 is deliberately not present in the fixture index; 21 exists only for Linux.
        (root / "index.json").write_text(json.dumps(RELEASES))

    def serve(self):
        counts = self.counts

        class Handler(http.server.SimpleHTTPRequestHandler):
            def do_GET(self):
                counts[self.path] = counts.get(self.path, 0) + 1
                super().do_GET()

            def log_message(self, fmt, *args):
                pass

        handler = functools.partial(Handler, directory=str(self.root))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server


class BnmTests(unittest.TestCase):
    server = None
    fixture: Fixture
    server_root: Path
    work: Path
    binary: Path
    mirror: str

    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp(prefix="bnm-e2e-"))
        cls.server_root = cls.work / "server"
        cls.server_root.mkdir()
        cls.fixture = Fixture(cls.server_root)
        cls.server = cls.fixture.serve()
        cls.mirror = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.binary = cls.work / "bnm"
        result = subprocess.run([BLOOD, "build", "-o", str(cls.binary)], cwd=REPO, text=True, capture_output=True)
        if result.returncode != 0:
            raise RuntimeError(f"blood build failed:\n{result.stdout}\n{result.stderr}")

    @classmethod
    def tearDownClass(cls):
        if cls.server:
            cls.server.shutdown()
            cls.server.server_close()
        shutil.rmtree(cls.work, ignore_errors=True)

    def setUp(self):
        self.case = Path(tempfile.mkdtemp(prefix="case-", dir=self.work))
        self.home = self.case / "home"
        self.user_home = self.case / "user-home"
        self.user_home.mkdir()
        self.bin = self.case / "user-bin"
        self.bin.mkdir()
        self.env = os.environ.copy()
        # remove any host Volta influence
        self.env.pop("VOLTA_HOME", None)
        self.env.pop("BNM_ACTIVE", None)
        self.env.pop("BNM_SAVED_PATH", None)
        self.env["BNM_HOME"] = str(self.home)
        self.env["HOME"] = str(self.user_home)
        self.env["BNM_NODE_MIRROR"] = self.mirror
        self.env["PATH"] = f"{self.bin}:{SYSTEM_PATH}"

    def run_bnm(self, *args, cwd=None, env=None, check=False, input=None):
        e = self.env.copy()
        if env:
            e.update(env)
        r = subprocess.run([str(self.binary), *args], cwd=cwd or self.case, env=e, text=True,
                           capture_output=True, input=input)
        if check and r.returncode != 0:
            self.fail(f"bnm {' '.join(args)} failed ({r.returncode})\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")
        return r

    def make_project(self, rel: str, manifest) -> Path:
        d = self.case / rel
        d.mkdir(parents=True, exist_ok=True)
        if isinstance(manifest, str):
            (d / "package.json").write_text(manifest)
        else:
            (d / "package.json").write_text(json.dumps(manifest, indent=2) + "\n")
        return d

    def which_node(self, cwd) -> Path:
        r = self.run_bnm("which", "node", cwd=cwd, check=True)
        return Path(r.stdout.strip())

    def test_01_install_latest_lts_and_use_cli_commands(self):
        r = self.run_bnm("install", "node", check=True)
        self.assertIn("installed Node v24.2.0", r.stderr)
        self.assertEqual((self.home / "default").read_text().strip(), "24.2.0")
        self.assertEqual(self.which_node(self.case).name, "node")
        self.assertIn("/nodes/24.2.0/bin/node", str(self.which_node(self.case)))
        self.assertTrue(os.access(self.which_node(self.case), os.X_OK))
        # exactly the four Node commands are shimmed; Yarn/pnpm are not
        self.assertEqual(sorted(p.name for p in (self.home / "bin").iterdir()),
                         ["corepack", "node", "npm", "npx"])
        out = self.run_bnm("list", check=True).stdout
        self.assertIn("v24.2.0 (default)", out)
        self.assertIn("Default: v24.2.0", out)
        self.assertIn("Current project: (no volta.node pin)", out)
        self.assertEqual(self.run_bnm("--version", check=True).stdout.strip(), "bnm 0.1.0")
        self.assertEqual(self.run_bnm("help", "which", check=True).stdout.splitlines()[0],
                         "Usage: bnm which <node|npm|npx|corepack>")

    def test_02_resolution_ranges_partial_latest_and_errors(self):
        self.run_bnm("fetch", "node@24", check=True)
        self.assertEqual((self.home / "default").exists(), False)
        self.run_bnm("fetch", "node@^22", check=True)
        self.run_bnm("fetch", "node@latest", check=True)
        self.run_bnm("fetch", "node@24.1", check=True)
        vs = sorted(p.name for p in (self.home / "nodes").iterdir())
        self.assertEqual(vs, ["22.5.0", "24.1.0", "24.2.0", "27.0.0"])
        # unavailable on macOS, and unknown versions
        for spec in ("21", "latest-does-not-exist", "99"):
            r = self.run_bnm("fetch", f"node@{spec}")
            self.assertNotEqual(r.returncode, 0, spec)
            self.assertIn("no Node release matches", r.stderr)
        # package managers are rejected as usage errors
        for tool in ("npm", "yarn", "pnpm", "yarn@1.22.0", "typescript"):
            r = self.run_bnm("install", tool)
            self.assertEqual(r.returncode, 2, tool)
        self.assertEqual(self.run_bnm("which", "yarn").returncode, 2)
        self.assertEqual(self.run_bnm("install").returncode, 2)

    def test_03_pin_writes_exact_version_and_preserves_volta_fields(self):
        d = self.make_project("app", {"name": "app", "private": True, "volta": {"npm": "10.0.0", "yarn": "1.22.0"}})
        r = self.run_bnm("pin", "node@24", cwd=d, check=True)
        self.assertIn("Pinned Node v24.2.0", r.stdout)
        data = json.loads((d / "package.json").read_text())
        self.assertEqual(data["volta"]["node"], "24.2.0")
        self.assertEqual(data["volta"]["npm"], "10.0.0")
        self.assertEqual(data["volta"]["yarn"], "1.22.0")
        self.assertTrue(data["private"])
        # pin again updates only node
        self.run_bnm("pin", "node@24.1", cwd=d, check=True)
        data2 = json.loads((d / "package.json").read_text())
        self.assertEqual(data2["volta"]["node"], "24.1.0")
        self.assertEqual(data2["volta"]["npm"], "10.0.0")
        # no project manifest
        loose = self.case / "loose"
        loose.mkdir()
        r = self.run_bnm("pin", "node@24", cwd=loose)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no package.json", r.stderr)

    def test_04_project_switching_nested_extends_and_activate(self):
        a = self.make_project("a", {"name": "a", "volta": {"node": "22.5.0"}})
        b = self.make_project("b", {"name": "b", "volta": {"node": "24.2.0"}})
        nested = b / "packages" / "tool"
        nested.mkdir(parents=True)
        (nested / "package.json").write_text(json.dumps({"name": "tool", "volta": {"extends": "../../package.json"}}))
        no_pin = self.make_project("b/other", {"name": "other"})  # nearest package.json has no volta
        deep = no_pin / "src" / "x"
        deep.mkdir(parents=True)
        # default is 26.1.0
        self.run_bnm("install", "node@26", check=True)
        shims = self.home / "bin"
        node = str(shims / "node")
        # install pins through pin (also tests lazy provisioning)
        self.run_bnm("pin", "node@22", cwd=a, check=True)
        self.run_bnm("pin", "node@24", cwd=b, check=True)
        self.run_bnm("install", "node@26", check=True)

        def shim(cwd, *args):
            r = subprocess.run([node, *args], cwd=cwd, env=self.env, text=True, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.strip()

        self.assertEqual(shim(a, "--version"), "v22.5.0")
        self.assertEqual(shim(b, "--version"), "v24.2.0")
        # nested package extends the parent pin
        self.assertEqual(shim(nested, "--version"), "v24.2.0")
        # nearest package.json without volta stops the search (matches Volta 2.0.2)
        self.assertEqual(shim(no_pin, "--version"), "v26.1.0")
        self.assertEqual(shim(deep, "--version"), "v26.1.0")

        # activation in a real zsh: no restart, immediate switching, clean deactivation
        script = f'''
eval "$("{self.binary}" activate zsh)"
printf 'a=%s\\n' "$(cd {a} && node --version)"
printf 'b=%s\\n' "$(cd {b} && node --version)"
printf 'nested=%s\\n' "$(cd {nested} && node --version)"
printf 'count=%s\\n' "$(printf '%s' "$PATH" | tr ':' '\\n' | grep -c '^{shims}$')"
eval "$("{self.binary}" activate zsh)"
printf 'count2=%s\\n' "$(printf '%s' "$PATH" | tr ':' '\\n' | grep -c '^{shims}$')"
printf 'npm=%s\\n' "$(cd {b} && npm --version)"
cd {a}
printf 'before=%s\\n' "$(node --version)"
eval "$("{self.binary}" deactivate zsh)"
printf 'after=%s\\n' "$(node --version)"
printf 'path=%s\\n' "$PATH"
printf 'active=%s\\n' "${{BNM_ACTIVE:-unset}}"
'''
        env = self.env.copy()
        r = subprocess.run(["/bin/zsh", "-c", script], cwd=b, env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        lines = dict(line.split("=", 1) for line in r.stdout.strip().splitlines())
        self.assertEqual(lines["a"], "v22.5.0")
        self.assertEqual(lines["b"], "v24.2.0")
        self.assertEqual(lines["nested"], "v24.2.0")
        self.assertEqual(lines["count"], "1")
        self.assertEqual(lines["count2"], "1")
        self.assertEqual(lines["npm"], "npm(24.2.0) --version")
        # After deactivation, PATH is exactly restored to the fixture, where no host Node exists.
        self.assertEqual(lines["path"], env["PATH"])
        self.assertEqual(lines["active"], "unset")
        self.assertEqual(lines["after"], "")

    def test_05_lazy_provision_and_run_and_fetch_uninstall_semantics(self):
        d = self.make_project("lazy", {"name": "lazy", "volta": {"node": "20.1.0"}})
        self.run_bnm("install", "node@22", check=True)
        shims = self.home / "bin"
        node = str(shims / "node")
        # pin is present in package.json but not installed: first shim use provisions it
        self.assertFalse((self.home / "nodes/20.1.0").exists())
        r = subprocess.run([node, "--version"], cwd=d, env=self.env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "v20.1.0")
        self.assertIn("fetching Node v20.1.0", r.stderr)
        self.assertTrue((self.home / "nodes/20.1.0/bin/node").exists())
        # run --node overrides without changing default or project
        r = self.run_bnm("run", "--node", "24.1", "--", "node", "--version", cwd=d, check=True)
        self.assertEqual(r.stdout.strip(), "v24.1.0")
        self.assertEqual((self.home / "default").read_text().strip(), "22.5.0")
        self.assertEqual(json.loads((d / "package.json").read_text())["volta"]["node"], "20.1.0")
        # Node bin dir is first on PATH; argv with spaces is preserved
        r = self.run_bnm("run", "--node=24", "--", "node", "hello world", "x", cwd=d, check=True)
        self.assertEqual(r.stdout.strip(), "node(24.2.0) hello world x")
        # exit code and child failure are preserved by run
        r = self.run_bnm("run", "--node", "24", "--", "/bin/sh", "-c", "exit 7", cwd=d)
        self.assertEqual(r.returncode, 7)
        r = self.run_bnm("run", "--node", "24", "--", "definitely-not-a-command", cwd=d)
        self.assertEqual(r.returncode, 127)
        # Direct exec preserves POSIX signal termination (the child kills itself with SIGTERM).
        r = self.run_bnm("run", "--node", "24", "--", "/bin/sh", "-c", "kill -TERM $$", cwd=d)
        self.assertEqual(r.returncode, -15)
        # fetch does not set a default; uninstall removes default but keeps cache and pins usable
        self.run_bnm("uninstall", "node", check=True)
        self.assertFalse((self.home / "default").exists())
        self.assertTrue((self.home / "nodes/22.5.0").exists())
        r = self.run_bnm("uninstall", "node")
        self.assertNotEqual(r.returncode, 0)
        # pinned project still works offline from cache
        env = self.env.copy()
        env["BNM_NODE_MIRROR"] = "http://127.0.0.1:1"
        r = subprocess.run([node, "--version"], cwd=d, env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "v20.1.0")
        # run without override now fails (no default); project pin still wins there
        r = self.run_bnm("run", "--", "node", "--version", cwd=self.case)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no Node version is selected", r.stderr)

    def test_06_npm_npx_corepack_follow_selected_node(self):
        d22 = self.make_project("p22", {"name": "p22", "volta": {"node": "22.5.0"}})
        d24 = self.make_project("p24", {"name": "p24", "volta": {"node": "24.2.0"}})
        d26 = self.make_project("p26", {"name": "p26", "volta": {"node": "26.1.0"}})
        self.run_bnm("install", "node@22", check=True)
        self.run_bnm("pin", "node@24", cwd=d24, check=True)
        self.run_bnm("pin", "node@26", cwd=d26, check=True)
        shims = self.home / "bin"
        for cwd, ver, has_corepack in [(d22, "22.5.0", True), (d24, "24.2.0", True), (d26, "26.1.0", False)]:
            for tool, out in [("node", f"v{ver}"), ("npm", f"npm({ver}) --version"), ("npx", f"npx({ver}) --version")]:
                r = subprocess.run([str(shims / tool), "--version"], cwd=cwd, env=self.env, text=True, capture_output=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.strip(), out, f"{tool} in {cwd}")
            r = subprocess.run([str(shims / "corepack"), "--version"], cwd=cwd, env=self.env, text=True, capture_output=True)
            if has_corepack:
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.strip(), f"corepack({ver}) --version")
            else:
                self.assertEqual(r.returncode, 1)
                self.assertIn("not bundled", r.stderr)
        # Which reports the current version's paths.
        self.assertIn("/nodes/24.2.0/bin/node", self.run_bnm("which", "node", cwd=d24, check=True).stdout)
        self.assertIn("/nodes/24.2.0/bin/npm", self.run_bnm("which", "npm", cwd=d24, check=True).stdout)
        self.assertIn("/nodes/26.1.0/", self.run_bnm("which", "npm", cwd=d26, check=True).stdout)
        # which never downloads a missing but pinned version
        d20 = self.make_project("p20", {"name": "p20", "volta": {"node": "20.1.0"}})
        r = self.run_bnm("which", "node", cwd=d20)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not installed", r.stderr)
        self.assertFalse((self.home / "nodes/20.1.0").exists())

    def test_07_package_managers_are_not_managed_but_use_path_node(self):
        d = self.make_project("p", {"name": "p", "volta": {"node": "24.2.0"}})
        self.run_bnm("install", "node@24", check=True)
        # A user-owned tool whose shebang invokes node through PATH follows the selection.
        pnpm = self.bin / "pnpm"
        pnpm.write_text("#!/bin/sh\nexec node \"$0.args\" \"$@\"\n")
        pnpm.chmod(0o755)
        self.run_bnm("install", "node@22", check=True)
        self.run_bnm("pin", "node@24", cwd=d, check=True)
        script = f'eval "$("{self.binary}" activate zsh)"\ncd {d}\npnpm install\n'
        env = self.env.copy()
        r = subprocess.run(["/bin/zsh", "-c", script], env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("node(24.2.0)", r.stdout)
        # No package-manager shims are created.
        self.assertEqual(sorted(p.name for p in (self.home / "bin").iterdir()),
                         ["corepack", "node", "npm", "npx"])
        # Package-manager pinning is rejected and leaves package.json untouched.
        before = (d / "package.json").read_text()
        r = self.run_bnm("pin", "pnpm@9", cwd=d)
        self.assertEqual(r.returncode, 2)
        self.assertEqual((d / "package.json").read_text(), before)

    def test_08_activation_does_not_touch_profiles_volta_or_home(self):
        # A fake Volta installation and profile files in the isolated HOME.
        volta = self.user_home / ".volta"
        (volta / "bin").mkdir(parents=True)
        (volta / "bin/volta").write_text("fake volta")
        (volta / "bin/node").write_text("fake volta node")
        (volta / "tools").mkdir()
        (volta / "tools/marker").write_text("keep me")
        profile = self.user_home / ".zshrc"
        profile.write_text("# existing profile\nexport FOO=bar\n")

        def snapshot():
            out = {}
            for p in sorted(self.user_home.rglob("*")):
                if p.is_file():
                    out[str(p.relative_to(self.user_home))] = hashlib.sha256(p.read_bytes()).hexdigest()
            return out

        before = snapshot()
        self.run_bnm("install", "node@24", check=True)
        script = f'''
eval "$("{self.binary}" activate zsh)"
printf 'shim=%s\\n' "$(command -v node)"
node --version >/dev/null
eval "$("{self.binary}" deactivate zsh)"
printf 'bnmhome=%s\\n' "${{BNM_HOME:-unset}}"
printf 'active=%s\\n' "${{BNM_ACTIVE:-unset}}"
'''
        env = self.env.copy()
        r = subprocess.run(["/bin/zsh", "-c", script], env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"shim={self.home / 'bin/node'}", r.stdout)
        self.assertEqual(snapshot(), before, "Volta files, profiles, or other HOME files changed")
        self.assertIn(f"bnmhome={self.home}", r.stdout)  # pre-existing in this env; not changed by activate
        self.assertIn("active=unset", r.stdout)
        # Without a pre-existing BNM_HOME, activation/deactivation leaves BNM_HOME unset.
        env2 = self.env.copy()
        env2.pop("BNM_HOME")
        script2 = f'''export HOME={self.user_home}
eval "$("{self.binary}" activate zsh)"
eval "$("{self.binary}" deactivate zsh)"
printf 'bnmhome=%s\\n' "${{BNM_HOME:-unset}}"'''
        r = subprocess.run(["/bin/zsh", "-c", script2], env=env2, text=True, capture_output=True)
        # Default home is ~/.bnm and lives under the isolated HOME, not Volta's.
        self.assertIn("bnmhome=unset", r.stdout, r.stderr)
        self.assertTrue((self.user_home / ".bnm/bin/node").exists())
        self.assertEqual(hashlib.sha256((volta / "tools/marker").read_bytes()).hexdigest(),
                         before[".volta/tools/marker"])

    def test_09_integrity_and_download_failures_leave_no_partial_install(self):
        # Checksum mismatch: corrupt the served checksum for version 24.1.0.
        sums = self.server_root / "v24.1.0/SHASUMS256.txt"
        original = sums.read_text()
        sums.write_text("0" * 64 + "  node-v24.1.0-darwin-arm64.tar.gz\n")
        try:
            r = self.run_bnm("install", "node@24.1.0")
            self.assertEqual(r.returncode, 1)
            self.assertIn("SHA-256 mismatch", r.stderr)
            self.assertFalse((self.home / "nodes/24.1.0").exists())
            self.assertFalse((self.home / "default").exists())
        finally:
            sums.write_text(original)
        # Missing archive (99.0.0 exists on disk but the mirror URL layout is valid; 98.0.0 is absent)
        r = self.run_bnm("fetch", "node@98.0.0")
        self.assertEqual(r.returncode, 1)
        self.assertFalse((self.home / "nodes/98.0.0").exists())
        # Path traversal archive with a valid checksum.
        r = self.run_bnm("fetch", "node@99.0.0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("outside its distribution root", r.stderr)
        self.assertFalse((self.home / "nodes/99.0.0").exists())
        self.assertFalse((self.case / "bnm-evil").exists())

    def test_10_symlink_escape_archive_is_rejected(self):
        r = self.run_bnm("fetch", "node@99.0.1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("escaping link", r.stderr)
        self.assertFalse((self.home / "nodes/99.0.1").exists())

    def test_11_invalid_manifests_and_extends_errors(self):
        d = self.make_project("bad", "{not json")
        r = self.run_bnm("which", "node", cwd=d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("invalid JSON", r.stderr)
        # cycle
        c = self.case / "cycle"
        c.mkdir()
        (c / "package.json").write_text(json.dumps({"name": "c", "volta": {"extends": "a.json"}}))
        (c / "a.json").write_text(json.dumps({"volta": {"extends": "b.json"}}))
        (c / "b.json").write_text(json.dumps({"volta": {"extends": "a.json"}}))
        r = self.run_bnm("which", "node", cwd=c)
        self.assertEqual(r.returncode, 1)
        self.assertIn("cycle", r.stderr)
        # missing extends target
        m = self.case / "missing"
        m.mkdir()
        (m / "package.json").write_text(json.dumps({"volta": {"extends": "nope.json"}}))
        r = self.run_bnm("which", "node", cwd=m)
        self.assertEqual(r.returncode, 1)
        self.assertIn("missing file", r.stderr)
        # malformed shared config
        s = self.case / "shared"
        s.mkdir()
        (s / "base.json").write_text('{"volta": {"extends": "nope.json"}}')
        (s / "package.json").write_text(json.dumps({"volta": {"extends": "base.json"}}))
        r = self.run_bnm("which", "node", cwd=s)
        self.assertEqual(r.returncode, 1)
        self.assertIn("missing file", r.stderr)

    def test_12_concurrent_lazy_provision_downloads_archive_once(self):
        self.run_bnm("activate", "zsh", check=True)
        d = self.make_project("race", {"name": "race", "volta": {"node": "20.1.0"}})
        before = self.fixture.counts.get("/v20.1.0/node-v20.1.0-darwin-arm64.tar.gz", 0)
        procs = [subprocess.Popen([str(self.home / "bin/node"), "--version"], cwd=d, env=self.env,
                                  text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(6)]
        outs = [p.communicate(timeout=60) + (p.returncode,) for p in procs]
        for out, err, code in outs:
            self.assertEqual(code, 0, err)
            self.assertEqual(out.strip(), "v20.1.0", err)
        after = self.fixture.counts.get("/v20.1.0/node-v20.1.0-darwin-arm64.tar.gz", 0)
        self.assertEqual(after - before, 1, "archive was downloaded more than once")
        self.assertTrue((self.home / "nodes/20.1.0/bin/node").exists())

    def test_13_shell_generators_are_deterministic_and_fish_syntax_is_separate(self):
        r = self.run_bnm("activate", "bash", check=True)
        self.assertIn("BNM_SAVED_PATH", r.stdout)
        self.assertIn(str(self.home / "bin"), r.stdout)
        self.assertNotIn("VOLTA", r.stdout)
        d = self.run_bnm("deactivate", "bash", check=True)
        self.assertIn('export PATH="$BNM_SAVED_PATH"', d.stdout)
        f = self.run_bnm("activate", "fish", check=True)
        self.assertIn("set -gx", f.stdout)
        self.assertIn(str(self.home / "bin"), f.stdout)
        self.assertNotIn("VOLTA", f.stdout)
        bad = self.run_bnm("activate", "powershell")
        self.assertEqual(bad.returncode, 2)
        # Real bash activation/deactivation, including switching to a pinned project.
        d = self.make_project("bashproj", {"name": "bashproj", "volta": {"node": "24.2.0"}})
        self.run_bnm("install", "node@24", check=True)
        script = f'''eval "$("{self.binary}" activate bash)"
cd {d}
printf 'head=%s\\n' "${{PATH%%:*}}"
printf 'node=%s\\n' "$(node --version)"
eval "$("{self.binary}" deactivate bash)"
printf 'path=%s\\n' "$PATH"
printf 'active=%s\\n' "${{BNM_ACTIVE:-unset}}"
'''
        env = self.env.copy()
        r = subprocess.run(["/bin/bash", "-c", script], env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = dict(line.split("=", 1) for line in r.stdout.strip().splitlines())
        self.assertEqual(lines["head"], str(self.home / "bin"))
        self.assertEqual(lines["node"], "v24.2.0")
        self.assertEqual(lines["path"], env["PATH"])
        self.assertEqual(lines["active"], "unset")


    def test_14_cache_corruption_is_detected_and_repaired(self):
        self.run_bnm("install", "node@24", check=True)
        self.run_bnm("activate", "zsh", check=True)
        node = str(self.home / "bin/node")
        npm_cli = self.home / "nodes/24.2.0/lib/node_modules/npm/bin/npm-cli.js"
        self.assertTrue(npm_cli.exists())
        npm_cli.unlink()  # simulate a damaged installed distribution
        r = self.run_bnm("which", "node")
        self.assertEqual(r.returncode, 1)
        self.assertIn("not installed", r.stderr)
        r = subprocess.run([node, "--version"], cwd=self.case, env=self.env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "v24.2.0")
        self.assertIn("fetching Node v24.2.0", r.stderr)
        self.assertTrue(npm_cli.exists())

    def test_16_node_mirror_hooks_prefix_template_bin_and_project_override(self):
        # Fixture endpoints reached only through hooks.
        (self.server_root / "hook-index").mkdir(exist_ok=True)
        shutil.copy(self.server_root / "index.json", self.server_root / "hook-index/index.json")
        (self.server_root / "hook-dist").mkdir(exist_ok=True)
        for v in ("24.2.0", "24.1.0"):
            shutil.copy(self.server_root / f"v{v}/node-v{v}-darwin-arm64.tar.gz",
                        self.server_root / f"hook-dist/node-{v}.tar.gz")
        # Global hooks: prefix for index, template for distro archives.
        self.home.mkdir(exist_ok=True)
        (self.home / "hooks.json").write_text(json.dumps({
            "node": {
                "index": {"prefix": self.mirror + "/hook-index/"},
                "distro": {"template": self.mirror + "/hook-dist/node-{{version}}.{{ext}}"},
            }
        }))
        before_idx = self.fixture.counts.get("/hook-index/index.json", 0)
        before_dist = self.fixture.counts.get("/hook-dist/node-24.2.0.tar.gz", 0)
        self.run_bnm("install", "node@24", check=True)
        self.assertEqual(self.fixture.counts.get("/hook-index/index.json", 0), before_idx + 1)
        self.assertEqual(self.fixture.counts.get("/hook-dist/node-24.2.0.tar.gz", 0), before_dist + 1)
        self.assertEqual((self.home / "default").read_text().strip(), "24.2.0")
        # A project-level hook overrides the global distro hook using an executable (bin) hook.
        d = self.make_project("hooked", {"name": "hooked", "volta": {"node": "24.1.0"}})
        hookdir = d / ".bnm"
        hookdir.mkdir()
        script = hookdir / "distro-url.sh"
        script.write_text(f"""#!/bin/sh
# called with the requested version as argv[1]
test "$1" = "24.1.0" || exit 9
echo "{self.mirror}/hook-dist/node-24.1.0.tar.gz"
""")
        script.chmod(0o755)
        (hookdir / "hooks.json").write_text(json.dumps({
            "node": {"distro": {"bin": "./distro-url.sh"}}
        }))
        before_bin = self.fixture.counts.get("/hook-dist/node-24.1.0.tar.gz", 0)
        r = self.run_bnm("fetch", "node@24.1.0", cwd=d, check=True)
        self.assertEqual(self.fixture.counts.get("/hook-dist/node-24.1.0.tar.gz", 0), before_bin + 1)
        self.assertTrue((self.home / "nodes/24.1.0/bin/node").exists())

    def test_17_completions_and_output_file(self):
        z = self.run_bnm("completions", "zsh", check=True).stdout
        self.assertIn("#compdef bnm", z)
        self.assertIn("install fetch uninstall", z)
        b = self.run_bnm("completions", "bash", check=True).stdout
        self.assertIn("complete -F _bnm_complete bnm", b)
        f = self.run_bnm("completions", "fish", check=True).stdout
        self.assertIn("complete -c bnm", f)
        # SHELL detection
        r = self.run_bnm("completions", env={"SHELL": "/bin/zsh"}, check=True)
        self.assertIn("#compdef bnm", r.stdout)
        # output to a file, refusing overwrite without -f
        out = self.case / "sub" / "_bnm"
        r = self.run_bnm("completions", "zsh", "-o", str(out), check=True)
        self.assertIn("Wrote zsh completions", r.stdout)
        self.assertEqual(out.read_text().rstrip("\n"), z.rstrip("\n"))
        out.write_text("keep")
        r = self.run_bnm("completions", "zsh", "-o", str(out))
        self.assertEqual(r.returncode, 1)
        self.assertIn("already exists", r.stderr)
        self.assertEqual(out.read_text(), "keep")
        self.run_bnm("completions", "bash", "--output=" + str(out), "-f", check=True)
        self.assertEqual(out.read_text().rstrip("\n"), b.rstrip("\n"))
        self.assertEqual(self.run_bnm("completions", "powershell").returncode, 0)
        self.assertEqual(self.run_bnm("completions", "nu").returncode, 2)


    def test_18_progress_bar_on_tty_and_clean_non_tty(self):
        # /usr/bin/script gives curl/bnm a real pseudo-terminal; the download progress bar
        # should appear there. In a normal captured subprocess it must stay completely quiet.
        tty_home = self.case / "tty-home"
        env = self.env.copy(); env["BNM_HOME"] = str(tty_home)
        env.pop("NO_COLOR", None)
        env["TERM"] = "xterm-256color"
        r = subprocess.run(["/usr/bin/script", "-q", "/dev/null", str(self.binary),
                            "fetch", "node@24.1.0"], cwd=self.case, env=env,
                           text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("fetching Node v24.1.0", r.stdout)
        self.assertIn("100.0%", r.stdout)
        self.assertIn("%", r.stdout)
        self.assertIn("38;5;42", r.stdout)  # green complete bar
        self.assertIn("█", r.stdout)
        self.assertTrue((tty_home / "nodes/24.1.0/bin/node").exists())
        # NO_COLOR keeps the progress bar but removes color escapes.
        plain_home = self.case / "plain-tty-home"
        env2 = env.copy(); env2["BNM_HOME"] = str(plain_home); env2["NO_COLOR"] = "1"
        r2 = subprocess.run(["/usr/bin/script", "-q", "/dev/null", str(self.binary),
                             "fetch", "node@24.1.0"], cwd=self.case, env=env2,
                            text=True, capture_output=True)
        self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)
        self.assertIn("100.0%", r2.stdout)
        self.assertIn("█", r2.stdout)
        self.assertNotIn("38;5;", r2.stdout)
        # Fresh home, non-TTY: no progress redraws, carriage returns, or default curl meter.
        quiet_home = self.case / "quiet-home"
        r = self.run_bnm("fetch", "node@24.1.0", env={"BNM_HOME": str(quiet_home)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("fetching Node v24.1.0", r.stderr)
        self.assertIn("installed Node v24.1.0", r.stderr)
        self.assertNotIn("%", r.stderr)
        self.assertNotIn("\r", r.stderr)
        self.assertNotIn("Xferd", r.stderr)
        self.assertEqual(r.stdout.strip(), "Node v24.1.0 is ready")


    def _volta_env(self, prefix: Path, volta_home: Path | None, home: Path | None = None):
        """Environment for the drop-in binary: no BNM_* variables, Volta PATH layout."""
        e = os.environ.copy()
        for k in ("BNM_HOME", "BNM_ACTIVE", "BNM_SAVED_PATH", "VOLTA_HOME", "VOLTA_ACTIVE"):
            e.pop(k, None)
        e["HOME"] = str(home or self.user_home)
        if volta_home is not None:
            e["VOLTA_HOME"] = str(volta_home)
            shim_dir = volta_home / "bin"
        else:
            shim_dir = e["HOME"] + "/.volta/bin"
        e["PATH"] = f"{prefix}:{shim_dir}:{SYSTEM_PATH}"
        return e

    def _install_volta_dropin(self):
        prefix = self.case / "volta-bin"
        prefix.mkdir(exist_ok=True)
        target = prefix / "volta"
        shutil.copy2(self.binary, target)
        target.chmod(0o755)
        return prefix, target

    def test_19_volta_dropin_isolated_node_cli_pinning_and_shims(self):
        prefix, volta = self._install_volta_dropin()
        vh = self.case / "volta-home"
        vh.mkdir()
        # Hooks in Volta's own layout: $VOLTA_HOME/hooks.json. Index, latest and distro
        # endpoints are served by the fixture server.
        (self.server_root / "hook-index").mkdir(exist_ok=True)
        shutil.copy(self.server_root / "index.json", self.server_root / "hook-index/index.json")
        (self.server_root / "hook-latest").mkdir(exist_ok=True)
        shutil.copy(self.server_root / "index.json", self.server_root / "hook-latest/index.json")
        (self.server_root / "hook-dist").mkdir(exist_ok=True)
        for v in ("22.5.0", "24.1.0", "24.2.0", "26.1.0", "27.0.0"):
            shutil.copy(self.server_root / f"v{v}/node-v{v}-darwin-arm64.tar.gz",
                        self.server_root / f"hook-dist/node-{v}.tar.gz")
        (vh / "hooks.json").write_text(json.dumps({
            "node": {
                "index": {"prefix": self.mirror + "/hook-index/"},
                "latest": {"prefix": self.mirror + "/hook-latest/"},
                "distro": {"template": self.mirror + "/hook-dist/node-{{version}}.{{ext}}"},
            }
        }))
        env = self._volta_env(prefix, vh)
        env["VOLTA_NODE_MIRROR"] = self.mirror
        def runv(*args, cwd=None, check=True, e=None):
            r = subprocess.run([str(volta), *args], cwd=cwd or self.case, env=e or env,
                               text=True, capture_output=True)
            if check and r.returncode != 0:
                self.fail(f"volta {' '.join(args)} failed ({r.returncode})\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")
            return r
        self.assertEqual(runv("--version").stdout.strip(), "volta 0.1.0")
        help_text = runv("help").stdout
        self.assertIn("volta", help_text)
        self.assertNotIn("bnm", help_text)
        self.assertIn("VOLTA_HOME", help_text)
        # Latest hook is used for `node@latest` (distinct endpoint from the index hook).
        before_latest = self.fixture.counts.get("/hook-latest/index.json", 0)
        runv("fetch", "node@latest")
        self.assertEqual(self.fixture.counts.get("/hook-latest/index.json", 0), before_latest + 1)
        self.assertTrue((vh / "nodes/27.0.0/bin/node").exists())
        # LTS install uses node.index + node.distro hooks and creates Volta-layout shims.
        before_idx = self.fixture.counts.get("/hook-index/index.json", 0)
        before_dist = self.fixture.counts.get("/hook-dist/node-24.2.0.tar.gz", 0)
        runv("install", "node@24")
        self.assertEqual(self.fixture.counts.get("/hook-index/index.json", 0), before_idx + 1)
        self.assertEqual(self.fixture.counts.get("/hook-dist/node-24.2.0.tar.gz", 0), before_dist + 1)
        self.assertEqual((vh / "default").read_text().strip(), "24.2.0")
        self.assertEqual(sorted(p.name for p in (vh / "bin").iterdir()), ["corepack", "node", "npm", "npx"])
        # --verbose enables namespace debug diagnostics (VOLTA_LOGLEVEL=debug) without changing
        # how the flag itself is parsed. --quiet keeps stderr clean.
        rv = runv("--verbose", "fetch", "node@24.1.0")
        self.assertIn("volta[debug]: Node archive URL", rv.stderr)
        rq = runv("--quiet", "fetch", "node@24.1.0")
        self.assertNotIn("[debug]", rq.stderr)
        # Print/project pin via the Volta CLI, then shims resolve by project.
        a = self.make_project("volta-a", {"name": "a"})
        b = self.make_project("volta-b", {"name": "b"})
        runv("pin", "node@22", cwd=a)
        runv("pin", "node@26", cwd=b)
        self.assertEqual(json.loads((a / "package.json").read_text())["volta"]["node"], "22.5.0")
        self.assertEqual(json.loads((b / "package.json").read_text())["volta"]["node"], "26.1.0")
        # Shims under a custom VOLTA_HOME find the namespace via VOLTA_HOME.
        r = subprocess.run(["node", "--version"], cwd=a, env=env, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "v22.5.0")
        r = subprocess.run(["node", "--version"], cwd=b, env=env, text=True, capture_output=True)
        self.assertEqual(r.stdout.strip(), "v26.1.0")
        r = runv("which", "node", cwd=a)
        self.assertIn("/nodes/22.5.0/bin/node", r.stdout)
        self.assertIn("v22.5.0", runv("list", cwd=a).stdout)
        # run --node with repeatable --env (Volta syntax).
        r = runv("run", "--node", "24", "--env", "FOO=bar", "--env=BAZ=qux", "--",
                 "/bin/sh", "-c", 'printf "%s|%s|%s" "$FOO" "$BAZ" "$(node -v)"', cwd=a)
        self.assertEqual(r.stdout, "bar|qux|v24.2.0")
        # Package-manager commands are explicitly outside the Node-only drop-in.
        r = runv("install", "pnpm", check=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("Node.js only", r.stderr)

    def test_20_volta_dropin_default_home_without_volta_home_env(self):
        prefix, volta = self._install_volta_dropin()
        home = self.case / "dropin-home"
        home.mkdir()
        env = self._volta_env(prefix, None, home=home)
        env["VOLTA_NODE_MIRROR"] = self.mirror
        def runv(*args, cwd=None, check=True):
            r = subprocess.run([str(volta), *args], cwd=cwd or self.case, env=env, text=True, capture_output=True)
            if check and r.returncode != 0:
                self.fail(f"volta {' '.join(args)} failed ({r.returncode})\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")
            return r
        # No VOLTA_HOME is set: default home is ~/.volta, same as real Volta.
        runv("install", "node@24")
        self.assertTrue((home / ".volta/nodes/24.2.0/bin/node").exists())
        self.assertTrue((home / ".volta/bin/node").exists())
        a = home / "proj-a"; b = home / "proj-b"
        a.mkdir(); b.mkdir()
        (a / "package.json").write_text('{"name":"a"}')
        (b / "package.json").write_text('{"name":"b"}')
        runv("pin", "node@22", cwd=a)
        runv("pin", "node@26", cwd=b)
        # Shims detect the Volta namespace from their own location under ~/.volta/bin,
        # even with no VOLTA_HOME environment variable.
        self.assertEqual(subprocess.run(["node", "--version"], cwd=a, env=env, text=True, capture_output=True).stdout.strip(), "v22.5.0")
        self.assertEqual(subprocess.run(["node", "--version"], cwd=b, env=env, text=True, capture_output=True).stdout.strip(), "v26.1.0")
        # Re-invoking the volta binary with no env vars clearly selects drop-in mode.
        self.assertEqual(subprocess.run([str(volta), "--version"], cwd=a, env=env, text=True, capture_output=True).stdout.strip(), "volta 0.1.0")


    def test_21_volta_extends_hook_completions_and_more(self):
        prefix, volta = self._install_volta_dropin()
        vh = self.case / "volta-home"
        vh.mkdir()
        env = self._volta_env(prefix, vh)
        env["VOLTA_NODE_MIRROR"] = self.mirror
        def runv(*args, cwd=None, e=None, check=True):
            r = subprocess.run([str(volta), *args], cwd=cwd or self.case, env=e or env,
                               text=True, capture_output=True)
            if check and r.returncode != 0:
                self.fail(f"volta {' '.join(args)} failed ({r.returncode})\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")
            return r

        # A shared config outside the project's ancestor chain. Its sibling .volta/hooks.json
        # must be discovered through volta.extends (not by walking up from cwd).
        (self.server_root / "hook-dist").mkdir(exist_ok=True)
        shutil.copy(self.server_root / "v24.1.0/node-v24.1.0-darwin-arm64.tar.gz",
                    self.server_root / "hook-dist/node-24.1.0.tar.gz")
        shared = self.case / "shared"
        (shared / ".volta").mkdir(parents=True)
        proj = self.case / "proj-extends"
        proj.mkdir()
        (shared / "package.json").write_text(json.dumps({"volta": {"node": "24.1.0"}}))
        (proj / "package.json").write_text(json.dumps({"name": "p", "volta": {"extends": "../shared/package.json"}}))
        hook = shared / ".volta/hook.sh"
        hook.write_text(f"""#!/bin/sh
test "$1" = "24.1.0" || exit 9
echo "{self.mirror}/hook-dist/node-24.1.0.tar.gz"
""")
        hook.chmod(0o755)
        (shared / ".volta/hooks.json").write_text(json.dumps({"node": {"distro": {"bin": "./hook.sh"}}}))
        before = self.fixture.counts.get("/hook-dist/node-24.1.0.tar.gz", 0)
        runv("fetch", "node@24.1.0", cwd=proj)
        self.assertEqual(self.fixture.counts.get("/hook-dist/node-24.1.0.tar.gz", 0), before + 1)
        self.assertTrue((vh / "nodes/24.1.0/bin/node").exists())

        # Completion scripts are branded for the drop-in command and support all Volta shells.
        z = runv("completions", "zsh").stdout
        self.assertIn("#compdef volta", z); self.assertIn("_volta()", z); self.assertNotIn("bnm", z)
        b = runv("completions", "bash").stdout
        self.assertIn("_volta_complete", b); self.assertIn("complete -F _volta_complete volta", b)
        f = runv("completions", "fish").stdout
        self.assertIn("complete -c volta", f)
        pw = runv("completions", "powershell").stdout
        self.assertIn("Register-ArgumentCompleter -Native -CommandName volta", pw)
        self.assertIn("volta", pw)
        el = runv("completions", "elvish").stdout
        self.assertIn("edit:completion:arg-completer[volta]", el)
        # --verbose before the command and --quiet both still parse correctly. Remove the
        # cached copy first so the fetch actually walks the hook/download path again.
        shutil.rmtree(vh / "nodes/24.1.0")
        v = runv("--verbose", "fetch", "node@24.1.0", cwd=proj)
        self.assertIn("volta[debug]: Node archive URL", v.stderr)
        shutil.rmtree(vh / "nodes/24.1.0")
        q = runv("fetch", "--quiet", "node@24.1.0", cwd=proj)
        self.assertNotIn("[debug]", q.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
