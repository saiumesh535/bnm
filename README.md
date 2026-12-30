# bnm

A Node.js version manager written in [Blood](https://blood-lang.org). bnm manages Node.js runtimes only. npm, Yarn, pnpm, and global packages stay outside its scope.

Normal `bnm` mode keeps its state in `$BNM_HOME` (default `~/.bnm`) and leaves Volta alone. `dist/volta` is the same binary under another name. It runs as a Node-only Volta drop-in that uses `VOLTA_HOME` and Volta CLI syntax.

Website: https://bnm.saiumesh.workers.dev  
Source: https://github.com/saiumesh535/bnm

Status: macOS arm64 prototype. Blood is pre-1.0 and its TLS and crypto code are unaudited. Do not treat bnm as a production security boundary yet.

## Install

Build requirements: Blood 0.0.26 on macOS 15+ arm64.

```sh
git clone https://github.com/saiumesh535/bnm
cd bnm
scripts/build-release.sh
scripts/install.sh --prefix ~/.local/bin
```

`build-release.sh` writes `dist/bnm-macos-arm64` and an identical `dist/volta`. `install.sh` verifies and copies the binary, then stops. It does not edit `.zshrc`, `.bashrc`, `.profile`, PATH, or anything that belongs to Volta. Add the install directory to PATH yourself if you want to type `bnm`.

## Quick start

```sh
bnm install node             # latest LTS; also becomes default
bnm install node@22          # latest 22.x
bnm install node@22.14.0     # exact version
bnm fetch node@24            # download only; default unchanged

cd my-project
bnm pin node@22              # resolve exact version; write volta.node
bnm pin node                 # latest LTS

bnm list                     # installed, default, current project pin
bnm which node               # real selected binary; never downloads
bnm run --node 24 -- npm -v  # one-off version override
bnm run --env FOO=bar -- node -v

bnm uninstall node           # drop default; cached versions remain

eval "$(bnm activate zsh)"   # opt in for this shell only
node --version               # switches by directory
eval "$(bnm deactivate zsh)" # restore the previous PATH
```

For bash, use `bnm activate bash`. For fish, use `bnm activate fish | source` and `bnm deactivate fish | source`. Deactivation restores the PATH saved at activation, so later PATH edits are discarded. Keep the CLI binary on PATH yourself; `$BNM_HOME/bin` holds only shims.

## Resolution and pins

bnm selects Node in this order:

1. `bnm run --node <spec>`
2. `volta.node` in the nearest project config
3. `$BNM_HOME/default`
4. error

Project lookup walks up to the nearest `package.json` outside `node_modules`. A `volta.node` pin wins; otherwise bnm follows `volta.extends`, relative to that manifest. Shared configs accept `volta.node` or root-level `node`. Cycles, missing files, and malformed JSON fail. Matching Volta 2.0.2, a nearer `package.json` with no `volta` section stops the search.

`bnm pin node@<spec>` installs the version, then writes the exact version to the closest `package.json`, atomically and without changing other keys.

Supported specs: omitted (latest LTS), `lts`, `latest`, exact (`22.14.0`), partial (`22`, `22.14`), wildcards (`20.x`), npm-style ranges (`^22`, `~22.5`, `>=20, <23`, `20 - 22`, `20 || 22`), and explicit prereleases. Exact versions go straight to the distribution URL; other specs check platform availability against the Node index.

## Shims and activation

`bnm activate <shell>` copies the binary to `$BNM_HOME/bin` as `node`, `npm`, `npx`, and `corepack`. A shim resolves the project or default version, downloads and verifies it if missing, then replaces itself with real Node (or runs Node's bundled npm/npx/Corepack entry with it). The selected Node's `bin` directory goes first in the child PATH. Arguments, stdio, exit status, and signals survive the `exec`.

If the selected Node lacks Corepack, the `corepack` shim exits 1 with `corepack is not bundled with Node vX.Y.Z`.

In normal mode bnm does not touch `VOLTA_HOME`, `~/.volta`, Volta shims, profiles, or PATH entries. bnm never creates `yarn` or `pnpm` shims, so Volta-managed Yarn/pnpm shims keep using Volta's recorded Node.

## Volta drop-in mode

`dist/volta` is byte-identical to `bnm`. When invoked as `volta`, it uses Volta CLI syntax and a Node-only namespace:

- Commands: `volta install node@22`, `pin node@22`, `fetch node@24`, `uninstall node`, `list`, `which node`, `run --node 22 --env FOO=bar -- node -v`, `help`, `--version`.
- Home: `VOLTA_HOME`, default `~/.volta`, with nodes, default marker, and `$VOLTA_HOME/bin` shims.
- Pins and hooks: `volta.node` / `volta.extends` in `package.json`; `$VOLTA_HOME/hooks.json` and `.volta/hooks.json`, including hooks reached through explicit `extends` chains.
- Settings: `VOLTA_HOME`, `VOLTA_NODE_MIRROR` (a bnm convenience), `VOLTA_NETWORK_TIMEOUT_SECS`, `VOLTA_LOGLEVEL`; `BNM_*` is ignored. `--verbose` sets debug logging and `--quiet` sets error level; nested calls inherit the level, and flags after `run --` go to the child.
- Package-manager commands (`volta install pnpm`, `volta pin npm@...`, Yarn/pnpm shims, global packages) exit 2 with a Node.js-only message.

Isolate `VOLTA_HOME` before testing:

```sh
export VOLTA_HOME=/tmp/my-volta-home
export PATH="/path/to/dist:$VOLTA_HOME/bin:$PATH"
volta install node@22
volta pin node@22
node --version
```

Without `VOLTA_HOME`, `dist/volta` defaults to `~/.volta` and can read or replace shims in your real Volta home. `scripts/volta-dropin-demo.sh` runs a self-contained demo in temporary directories. The drop-in never runs `volta setup` or edits shell profiles.

## Hooks and environment

Normal mode reads:

| Variable | Meaning |
| --- | --- |
| `BNM_HOME` | Data directory. Default `~/.bnm`. |
| `BNM_NODE_MIRROR` | Base distribution URL. Default `https://nodejs.org/dist`. |
| `BNM_NETWORK_TIMEOUT_SECS` | Per-request curl timeout. Default 600s for archives, 120s for index; `0` uses the default. |
| `BNM_LOGLEVEL` | `debug` or `verbose` adds URL diagnostics on stderr. |
| `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` | Honored by the curl transport. |

Global hooks live in `$BNM_HOME/hooks.json`; project hooks in the nearest `.bnm/hooks.json` walking up from the current directory. Drop-in uses `$VOLTA_HOME/hooks.json` and `.volta/hooks.json`, including hooks reached through explicit `extends` chains. Project hooks override global hooks.

Hooks support Node `index`, `latest`, and `distro` actions. Each action uses one of `prefix` (append the public filename), `template` (replace `{{os}}`, `{{arch}}`, `{{version}}`, `{{filename}}`, and `{{ext}}`), or `bin` (run a script and read one URL from stdout; relative paths resolve from the hooks file's directory, and `distro` passes the requested version as the first argument). Non-zero exit or empty output fails. `latest` resolves its own index URL and falls back to the normal index. `SHASUMS256.txt` always comes from the normal mirror base, so a distro hook changes the archive source, not the checksum source. npm/Yarn/pnpm hook keys are ignored. See the website for a full example.

## Cache, integrity, and failure behavior

```
$BNM_HOME/              drop-in: $VOLTA_HOME
  default               selected default version
  index.json            last successful Node index
  nodes/<version>/      verified Node distribution
  bin/                  node, npm, npx, corepack shims
  locks/                advisory install locks
  tmp/                  staging and downloads
  hooks.json            optional global hooks
```

bnm verifies SHA-256 against Node's published `SHASUMS256.txt`, rejects path traversal and escaping symlinks, extracts to staging, then renames into `nodes/<version>`. Per-version advisory locks make concurrent first-use shims download once. A damaged install is replaced after a fresh verified download.

Interactive downloads show a progress bar on stderr; `NO_COLOR=1` or `TERM=dumb` drops color, and pipes or CI get no bar.

`uninstall node` removes only the default marker; cached distributions stay so pinned projects work offline. Delete `$BNM_HOME/nodes/<version>` to reclaim disk space. Exact cached versions never touch the network; non-exact specs refresh the index and fall back to the cached copy when offline. bnm uses macOS `curl`, `tar`, and `shasum`.

## Commands

| Command | Purpose |
| --- | --- |
| `bnm install [node[@spec] ...]` | Install versions; the last becomes default. `node` alone means latest LTS. |
| `bnm fetch node[@spec] ...` | Download without changing defaults. |
| `bnm uninstall node` | Remove the default selection. |
| `bnm pin node[@spec]` | Resolve, install, and write exact `volta.node`. |
| `bnm list [node\|all]` | Installed versions, default, current project pin. |
| `bnm which <node\|npm\|npx\|corepack>` | Print the real selected binary. Never downloads. |
| `bnm run [--node <spec>] [--env NAME=value]... [--] <cmd> [args...]` | One-off override and env vars without changing config or defaults. |
| `bnm activate [zsh\|bash\|fish]` | Print shell code that prepends the shim directory. |
| `bnm deactivate [zsh\|bash\|fish]` | Print shell code that restores the saved PATH. |
| `bnm completions [zsh\|bash\|fish\|powershell\|elvish] [-o FILE] [-f]` | Print or write completions. `pwsh` is accepted for PowerShell. |
| `bnm help [command]` | Help. |
| `bnm --version` | Print the version. |

Exit codes: `0` success, `2` usage error, `1` other failures.

## Status and tests

Supported on macOS arm64: bnm mode and the Node-only `volta` drop-in. Fish activation code is tested but unexecuted. Linux and Windows are unverified. bnm does not set up shell profiles or persistent PATH.

Out of scope: npm/Yarn/pnpm version management, pins, shims, or hooks; global packages; `.npmrc`; package-manager interception; `volta setup`; a system installer or MSI.

```sh
blood check
blood test                 # 18 Blood unit tests
python3 tests/e2e.py       # 20 black-box fixture tests
python3 tests/compat.py    # differential checks against Volta 2.0.2
```

`tests/e2e.py` builds the binary and serves synthetic Node distributions from localhost with isolated homes and PATH. `tests/compat.py` needs network access and an installed Volta 2.0.2 with Node 22.14.0 and 24.22.0.

See [REPORT.md](REPORT.md) for the release matrix, and `benchmarks/latest.md` and `benchmarks/three-way.md` for measurements.
