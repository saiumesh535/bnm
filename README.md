# bnm

A Node.js-only version manager written in [Blood](https://blood-lang.org), with opt-in activation and Volta-compatible Node pins.

Website: **https://bnm.saiumesh.workers.dev** · Source: **https://github.com/saiumesh535/bnm**

`bnm` manages **Node.js runtimes only**. It does not manage npm, Yarn, pnpm, or global packages. In its normal `bnm` mode it lives alongside Volta without reading or writing Volta's home, shims, profiles, or PATH entries. It also has a **Node-only Volta drop-in mode** (see below) that uses `volta` CLI syntax and `VOLTA_HOME`.

> Status: macOS arm64 prototype. Blood is pre-1.0 and its TLS/crypto are unaudited. Do not treat this as a production security boundary yet.

## What it does

- Installs, caches, switches and removes default selections for Node.js.
- Pins Node in `package.json` as `volta.node` and follows Volta's `extends` chain.
- Lazily provisions a pinned version the first time a shim runs in that project.
- Exposes `node`, `npm`, `npx`, and `corepack` from the selected Node distribution.
- Uses `exec` on macOS/Linux, so a running `node`/`npm` is the real process, not a wrapper around it.
- Leaves Yarn, pnpm and how you install them entirely to you.

## Volta drop-in mode (Node-only, isolated proof)

`scripts/build-release.sh` produces `dist/volta`, the same binary as `bnm`. When invoked under the name **`volta`**, it switches to a Volta-compatible Node-only namespace:

- Commands use Volta syntax: `volta install node@22`, `volta pin node@22`, `volta fetch node@24`, `volta uninstall node`, `volta list`, `volta which node`, `volta run --node 22 --env FOO=bar -- node -v`, `volta help`, `volta --version`.
- Home defaults to **`VOLTA_HOME`**, or `~/.volta` when unset. Nodes live under `$VOLTA_HOME/nodes`, the old default marker under `$VOLTA_HOME/default`, and `node`/`npm`/`npx`/`corepack` shims under **`$VOLTA_HOME/bin`**.
- Project pins use `package.json` -> `volta.node` and `volta.extends`, exactly like Volta.
- Hooks: global `$VOLTA_HOME/hooks.json`; project `.volta/hooks.json` found from the current directory upward. Node `index`, `latest`, and `distro` actions are honored (prefix/template/executable). The `latest` hook resolves `index.json` like Volta.
- Environment: `VOLTA_HOME`, `VOLTA_NETWORK_TIMEOUT_SECS`, `VOLTA_LOGLEVEL`; `VOLTA_NODE_MIRROR` is a bnm-specific convenience. `VOLTA_*` settings are read only in drop-in mode; `BNM_*` settings in normal mode.
- `--verbose` turns on `VOLTA_LOGLEVEL=debug` diagnostics and `--quiet` sets `error` level for that invocation (nested calls inherit it; flags after `run --` pass to the child).
- Package-manager commands are rejected with exit code 2 and a clear "Node.js only" message: `volta install pnpm`, `volta pin npm@...`, Yarn/pnpm shims, and global packages are outside the drop-in.

To use it in isolation, put the directory containing the `volta` binary and `$VOLTA_HOME/bin` on PATH:

```sh
export VOLTA_HOME=/tmp/my-volta-home
export PATH="/path/to/dist:$VOLTA_HOME/bin:$PATH"
volta install node@22
volta pin node@22
node --version
```

The easiest proof is the self-contained demo; it uses only temporary directories and never reads or writes your real `~/.volta` or `~/.bnm`:

```sh
scripts/volta-dropin-demo.sh
```

**Important:** if you invoke `dist/volta` with no `VOLTA_HOME` set, it defaults to `~/.volta`, exactly like Volta. That will use and may create/overwrite shims in your real Volta home. Until you intend to replace Volta, always set an isolated `VOLTA_HOME` and PATH as above. The drop-in does not run `volta setup`, so it does not edit shell profiles or persistent PATH.

Resolved after the first drop-in proof: npm-style ranges (`||`, hyphen ranges, space-separated comparators), `.volta/hooks.json` discovery through explicit `extends` chains (including shared configs outside cwd ancestry), PowerShell/elvish completions branded for `volta`, and real `--verbose`/`--quiet` behavior. Remaining differences from full Volta: package-manager/global-package features (out of scope), no automatic shell-profile/PATH setup (this proof does not edit profiles), and fish activation was generated/tested but not executed because fish is not installed on this Mac. Linux/Windows are not verified.

## Install

Build requirements: Blood 0.0.26 on macOS 15+ arm64.

```sh
git clone https://github.com/saiumesh535/bnm
cd bnm
scripts/build-release.sh
scripts/install.sh --prefix ~/.local/bin
```

The installer only copies the verified binary. It does not edit `.zshrc`, `.bashrc`, `.profile`, PATH, or anything belonging to Volta. Add the chosen directory to PATH yourself if you want to invoke `bnm` by name (or invoke it by full path).

## Use

```sh
bnm install node             # latest LTS; also becomes the default
bnm install node@22          # latest 22.x
bnm install node@22.14.0     # exact version
bnm fetch node@24            # download only; default unchanged

cd my-project
bnm pin node@22              # resolves exact version, writes volta.node
bnm pin node                 # latest LTS

bnm list                     # installed, default, current project pin
bnm which node               # real selected binary; does not download
bnm run --node 24 -- npm -v  # one-off version override
bnm run -- node --version    # project pin or default
bnm uninstall node           # drop default; cached versions remain

eval "$(bnm activate zsh)"   # opt in for this shell only
node --version               # switches automatically by directory
eval "$(bnm deactivate zsh)" # restore the previous PATH
```

For bash use `eval "$(bnm activate bash)"`. For fish use `bnm activate fish | source` and `bnm deactivate fish | source`.

`bnm` commands use `bnm`'s own shell code. Activation puts `$BNM_HOME/bin` first for that shell and saves the previous PATH; deactivation restores the saved PATH. Changes you make to PATH while active are discarded when restoring that snapshot. `bnm` (the CLI binary) is not placed there; invoke it by its installed path, or keep its directory on PATH yourself.

## What "opt-in" means

- The installer never touches persistent PATH or shell profiles.
- `bnm` never reads or writes `VOLTA_HOME`, `~/.volta`, or Volta shims.
- In an activated shell, bnm's shim directory comes first, so `node` there means bnm's selected Node. Volta's files remain untouched. Opening another shell, or deactivating, leaves that shell under whatever manager was configured before.
- bnm never creates shims for `yarn` or `pnpm`. If a Volta-managed Yarn/pnpm shim is first on PATH, that shim continues to use Volta's recorded Node version. A package manager installed independently that launches `node` through PATH (for example a script using `#!/usr/bin/env node`, or Corepack's shims run through the selected Node) follows the selected Node. Package managers that embed their own Node runtime are outside bnm's control.

## Project resolution and pinning

Precedence for Node selection:

1. `bnm run --node <spec>`
2. `volta.node` in the nearest project configuration
3. bnm's default (`$BNM_HOME/default`)
4. A clear error. bnm does not silently fall back to an unrelated system Node.

Project lookup starts at the current directory and walks upward to the nearest `package.json` **not inside `node_modules`**. If that manifest has `volta.node`, it wins. Otherwise bnm follows `volta.extends` (relative to that manifest), accepts `volta.node` in the referenced file (and root-level `node` in shared config files), and rejects cycles, missing files, and malformed JSON. A nearer pin wins. Matching Volta 2.0.2, a nearer `package.json` with no `volta` section stops the search.

`bnm pin node@<spec>` writes the resolved **exact** version into the closest `package.json`. It preserves all other bytes of the JSON as far as practical, including `volta.npm`, `volta.yarn`, `volta.pnpm`, and unrelated keys. Writes are atomic.

Supported Node specs: omitted (latest LTS), `lts`, `latest`, exact (`22.14.0`), partial (`22`, `22.14`), semver ranges via the Blood `semver` package (`^22`, `~22.5`, `>=20, <23`), and explicit prereleases. Platform availability is checked against the official index. Exact `x.y.z` requests go straight to the distribution URL without consulting the index.

## Activation and shims

`bnm activate <shell>` creates (or refreshes) four copies of the current bnm executable in `$BNM_HOME/bin`: `node`, `npm`, `npx`, `corepack`. Invoked through one of those names, the binary:

1. resolves the project/default Node version;
2. lazily downloads/verifies it if needed;
3. replaces itself with the real Node executable (or runs the Node-bundled npm/npx/Corepack JavaScript entry with that Node).

The selected Node's `bin` directory is placed before the original PATH in the child environment. That makes shebang scripts (`#!/usr/bin/env node`) and package managers using PATH select the same Node without traversing the shim again. Arguments, stdio, exit status and signals are preserved by the direct `exec`. On non-POSIX targets or if `exec` fails, bnm falls back to a supervised child.

Corepack is not included in every Node release. If the selected Node does not bundle it, invoking the `corepack` shim exits 1 with `corepack is not bundled with Node vX.Y.Z` rather than borrowing an unrelated global Corepack.

## Hooks and environment

Node hooks use this tool's own files, never `~/.volta`:

- Global: `$BNM_HOME/hooks.json` (or `$VOLTA_HOME/hooks.json` in drop-in mode)
- Project: nearest `.bnm/hooks.json` walking up from the current directory (or `.volta/hooks.json` in drop-in mode)

Project hooks override global hooks for the same action. Supported Node actions:

```json
{
  "node": {
    "index": {
      "prefix": "https://mirror.example/node/",
      "template": "https://mirror.example/{{os}}/{{arch}}/index.json",
      "bin": "./resolve-index.sh"
    },
    "latest": {
      "bin": "./resolve-latest.sh"
    },
    "distro": {
      "prefix": "https://mirror.example/files/",
      "template": "https://mirror.example/{{os}}/{{arch}}/node-{{version}}.{{ext}}",
      "bin": "./resolve-archive.sh"
    }
  }
}
```

Each action uses exactly one of `prefix`, `template`, or `bin`.

- `prefix` appends the public filename (`index.json`, or the archive filename).
- `template` replaces `{{os}}` (`darwin`/`linux`/`win`), `{{arch}}` (`arm64`/`x64`), `{{version}}`, `{{filename}}`, and `{{ext}}`.
- `bin` runs the script and reads one URL from stdout. A relative path is resolved against the hooks file's directory. For `distro`, the requested version is passed as the first argument. Non-zero exit or empty output fails the operation.

Hook keys for npm/Yarn/pnpm are ignored. Node actions `index`, `latest`, and `distro` are supported; `latest` resolves its own index URL (falling back to the normal index if no hook is set). SHASUMS256.txt is still retrieved from the normal mirror base (`BNM_NODE_MIRROR`/`VOLTA_NODE_MIRROR` or nodejs.org) and checked before extraction, so a distro hook changes where the archive comes from, not the trust anchor.

Environment variables:

| Variable | Meaning |
| --- | --- |
| `BNM_HOME` | Data directory. Default `~/.bnm`. bnm never uses `VOLTA_HOME`. |
| `BNM_NODE_MIRROR` | Base distribution URL. Default `https://nodejs.org/dist`. |
| `BNM_NETWORK_TIMEOUT_SECS` | Per-request curl max time. Default 600s for archives, 120s for index. 0 means default. |
| `BNM_LOGLEVEL` | `debug` or `verbose` adds URL diagnostics on stderr. |
| `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` | Honored by the `curl` transport. Lower/upper-case variants follow curl's rules. |
| `PROFILE`, `VOLTA_*` | Ignored in bnm mode. bnm does not edit profiles or Volta state. |

In drop-in mode the equivalents are `VOLTA_HOME`, `VOLTA_NODE_MIRROR`, `VOLTA_NETWORK_TIMEOUT_SECS`, and `VOLTA_LOGLEVEL`; `BNM_*` variables are not read there.

## Cache, integrity and failure behavior

```
$BNM_HOME/
  default                 selected default version
  index.json              last successfully fetched Node index
  nodes/<version>/        verified Node distribution
  bin/{node,npm,npx,corepack}
  locks/node-<version>    advisory install locks
  tmp/                    staging and downloads
  hooks.json              optional global Node hooks
```

- Downloads go to `$BNM_HOME/tmp`, are checked against Node's published SHA-256, inspected for path traversal and escaping symlinks, extracted into staging, and only then renamed into `nodes/<version>`.
- Installs of the same version are serialized with an advisory lock. Concurrent first-use shim invocations download the archive once.
- A damaged installation (missing `bin/node` or the bundled npm entry) is treated as absent and replaced after verifying a fresh download.
- Interactive archive downloads show a live colored progress bar on stderr with percentage and transferred/total size. `NO_COLOR=1` (or `TERM=dumb`) keeps the bar but disables color. When stderr is not a terminal (CI, pipes, tests), no progress bar or carriage-return redraws are emitted.
- `uninstall node` removes only the default marker. Cached distributions remain so pinned projects keep working offline. To reclaim disk space, remove `$BNM_HOME/nodes/<version>` manually when no project needs it.
- `fetch` warms the cache without changing defaults. Exact pinned/cached versions never contact the network. Non-exact specs refresh the index, falling back to the cached index when offline.

`bnm` shells out to the system `curl`, `tar`, and `shasum` tools for transport, archive extraction, and SHA-256. These are present by default on macOS.

## Commands

| Command | Purpose |
| --- | --- |
| `bnm install [node[@spec] ...]` | Install versions; the last one becomes default. No arg spec means latest LTS. |
| `bnm fetch node[@spec] ...` | Download without changing defaults. |
| `bnm uninstall node` | Remove the default selection. |
| `bnm pin node[@spec]` | Resolve, install, and write exact `volta.node`. |
| `bnm list [node\|all]` | Installed versions, default, current project pin. |
| `bnm which <node\|npm\|npx\|corepack>` | Real selected binary; never downloads. |
| `bnm run [--node <spec>] [--] <cmd> [args...]` | Temporary override without mutating config/defaults. |
| `bnm activate [zsh\|bash\|fish]` | Print shell code that prepends the shim directory. |
| `bnm deactivate [zsh\|bash\|fish]` | Print shell code that restores the saved PATH. |
| `bnm completions [zsh\|bash\|fish\|powershell\|elvish] [-o FILE] [-f]` | Print or write shell completions. |
| `bnm help [command]` | Help. |
| `bnm --version` | Version. |

Exit codes: `0` success, `2` usage error, `1` other failures.

## Supported now, later, and not planned

**Supported on macOS arm64:** Node install/fetch/uninstall/pin/list/which/run, lazy provisioning, zsh/bash/fish activation code, completions, Volta-compatible Node pins/extends, Node `index`/`latest`/`distro` hooks, integrity checks, concurrent installs, cache repair, `run --env`, and the Node-only `volta` drop-in mode.

**Not yet verified / planned:** Linux x86-64/arm64 and Windows parity. The Blood code contains Linux platform mappings, but no Linux test run has been done. Windows is not implemented. Fish runtime activation is unverified (generator tested only), and automatic shell-profile/PATH setup is intentionally not implemented.

**Deliberately not included:** npm/Yarn/pnpm version management, pinning or shims; global package management; `.npmrc`; package-manager hooks; command interception for package managers; `volta setup` or shell-profile editing; system installer/MSI.

## Tests

```sh
blood check
blood test                 # 18 deterministic Blood unit tests
python3 tests/e2e.py       # 20 black-box tests against a local fixture registry
python3 tests/compat.py    # differential checks against an existing Volta 2.0.2
```

`tests/e2e.py` builds the binary, serves synthetic Node distributions and checksums from localhost, and runs every command with isolated `BNM_HOME`/`VOLTA_HOME`, `HOME`, and PATH. It never downloads real Node or modifies the host Volta installation. It covers both the `bnm` namespace and the Node-only `volta` drop-in: version resolution, pinning/extends, nested projects, lazy provisioning, shims, package-manager independence, activation/deactivation in zsh and bash, anti-interference snapshots, integrity failures, archive traversal/symlink rejection, cache repair, concurrent installs, hooks (including `latest` and `extends`-chain discovery), npm-style ranges, `run --env`, completions for all five shells, and verbose/quiet behavior. The fish activation generator is unit-tested; fish itself was not installed on the test host. `scripts/volta-dropin-demo.sh` is a self-contained isolated drop-in demo.

`tests/compat.py` requires network access (to install two real Node versions into an isolated bnm home) and an existing Volta 2.0.2 with Node 22.14.0 and 24.22.0. It compares pin/nested/extends/default/override resolution and verifies that Volta sentinel files stay unchanged.

See [REPORT.md](REPORT.md) for the release feature matrix and measured speed/memory against Volta 2.0.2 and mise 2026.12.21 (`benchmarks/latest.md`, `benchmarks/three-way.md`).
