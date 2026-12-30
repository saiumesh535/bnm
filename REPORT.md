# bnm 0.1.0 — support report and measurements

Date: 2026-12-29. Target comparison: Volta 2.0.2. Platform measured: macOS 26.6.2, Apple M4 (arm64). Compiler: Blood 0.0.26.

Release artifact: `dist/bnm-macos-arm64` and identical `dist/volta` (898 KB), SHA-256 `b7cf13252a3e0613836fc7044ffab31d3b2e3ad70a6161a9b3b7ab112c66da01`.

## Status summary

`bnm` is a working macOS arm64 Node version manager written in Blood. It installs and verifies real Node distributions, pins `volta.node`, switches Node per project through direct-exec shims, provision-pins lazily, supports Node mirror hooks, and coexists with Volta without changing Volta's home, shims, profiles, or persistent PATH.

It does **not** manage package managers. Yarn, pnpm, and npm version management, global package shims, and package-manager interception are outside this implementation.

## Supported features

| Area | Supported | Evidence |
| --- | --- | --- |
| Own namespace | `bnm`, `BNM_HOME` (default `~/.bnm`), `$BNM_HOME/bin`; no `VOLTA_*` reads or writes | e2e 01, 08; compatibility run sentinel check |
| Activation | zsh and bash runtime-tested; fish generator tested (fish binary unavailable on this host) | e2e 04, 13 |
| Deactivation | Restores the saved PATH, unsets `BNM_ACTIVE`; no profile/persistent PATH edits | e2e 04, 08, 13 |
| Install/update | `install node`, omitted = latest LTS, exact, major/minor partial, ranges, `latest`, tags, multiple specs | e2e 01, 02; unit tests |
| Fetch | `fetch node@...` without changing defaults | e2e 02, 05 |
| Uninstall | `uninstall node` removes only the default; cache and pins stay usable | e2e 05 |
| Pin | Resolves and installs, writes exact `volta.node`, preserves other fields | e2e 03; unit tests |
| List | Installed versions, default, current project pin/source | e2e 01, 04 |
| Which | Real selected binary for node/npm/npx/corepack; never downloads | e2e 06; unit-via-CLI |
| Run | `--node` override without state changes; argv/exit/PATH handling | e2e 04, 05 |
| Completions | zsh, bash, fish; `-o` and `-f`; shell detection; overwrite refusal | e2e 17 |
| Help/version/errors | Top-level and per-command help, `--version`, exit codes 0/1/2 | e2e 01, 02; CLI checks |
| Node specs | Exact fast path, partials, semver ranges, prereleases, LTS, latest, platform availability | unit tests; e2e 02 |
| Selection precedence | `run --node` > nearest project pin > default > clear error; no system-Node fallback | e2e 04, 05; Volta differential |
| Project discovery | Nearest non-`node_modules` `package.json`; nested projects; no-pin behavior | e2e 04; Volta differential |
| `extends` | Relative chains, nearer file wins, root-level shared config accepted, cycles/missing/bad JSON rejected | e2e 11; unit tests; Volta differential |
| Lazy provisioning | First shim use of a missing exact pin downloads it | e2e 05 |
| Offline cached pins | Exact cached pin runs with network unreachable | e2e 05 |
| Node-bundled tools | npm/npx/corepack resolved from selected Node and run with it; absent Corepack reported clearly | e2e 06; real Node smoke |
| Package-manager boundary | Yarn/pnpm/npm versions never managed, never shimmed; PATH-using tools see selected Node | e2e 07; see limitation below |
| Node distribution | macOS arm64 tarball, SHASUMS256 verification, symlink/executable preservation | e2e 01, 09; live installs |
| Archive safety | Path traversal, absolute path, escaping symlinks rejected before publication | e2e 09, 10 |
| Cache | Immutable version directories, reuse, atomic staging/publish, stale temp cleanup, explicit `uninstall` semantics | e2e 01, 05, 09; unit/CLI |
| Concurrency | Per-version advisory lock; six simultaneous lazy installs download once | e2e 12 |
| Cache repair | Missing npm entry detected; next shim use reinstalls verified archive | e2e 14 |
| Network | curl redirects, retry, connect/max time limits, proxy env support, timeout override | e2e suite; README env table |
| Hooks | Global and project Node hooks; prefix, template, bin; project overrides global | e2e 16; unit placeholder test |
| Environment | `BNM_HOME`, `BNM_NODE_MIRROR`, `BNM_NETWORK_TIMEOUT_SECS`, `BNM_LOGLEVEL` debug, curl proxy vars | README; e2e suite |
| Volta non-interference | Snapshot checks for files, profiles, and Volta sentinels; project files remain valid for both | e2e 08; compatibility script |
| Packaging | Release build script, checksum, profile-neutral installer, release binary | installer smoke; artifact |
| Download progress | Interactive archive downloads show a live colored bar with percentage and transferred/total size; `NO_COLOR` removes color while keeping the bar; non-TTY/CI output has no progress characters | e2e 18; progress unit tests; pseudo-terminal smoke |
| Volta drop-in (Node-only) | `volta` argv0 namespace, `VOLTA_HOME`/`~/.volta`, `$VOLTA_HOME/bin` shims, `volta.node`/extends pins, `.volta/hooks.json` + `$VOLTA_HOME/hooks.json` including `extends` chains, `node.latest` hook, npm-style ranges (`||`, hyphen, space comparators), `run --env`, real `--verbose/--quiet`, all-shell completions, isolated proof tests | e2e 19–21; drop-in demo script |
| Documentation | README, checklist, this report, generated benchmark report | repository files |

## Intentional exclusions and limitations

- **Package managers are out of scope.** There are no npm/Yarn/pnpm version pins, downloads, shims, global package management, `.npmrc` handling, or command interception. Node's bundled npm/npx are exposed as part of the selected Node distribution; Corepack is exposed only where that Node release includes it.
- **Package managers installed by Volta stay Volta-managed.** An active bnm shell puts bnm's `node` shim first, but if a user runs a `pnpm` or `yarn` shim owned by Volta, that shim can still choose Volta's recorded Node. Package managers installed independently and launching `node` through PATH follow bnm's selection (covered by e2e 07). Corepack shims invoked through the selected Node follow it too. README states this clearly.
- **Platforms.** Verified only on macOS arm64. Linux platform mappings exist in code but have not been compiled or run there. Windows is not implemented.
- **Fish runtime.** Activation/deactivation code for fish is generated and unit-tested, but fish is not installed on the test machine, so it was not executed. zsh and bash were executed for real.
- **Hooks.** Node `index` and `distro` actions are supported with `prefix`, `template`, and `bin`. A separate `latest` action is not used because Node latest/LTS data comes from the index. npm/Yarn hooks are ignored. `SHASUMS256.txt` remains pinned to the normal mirror base, not the hook URL, because archive location is configurable independently from the trust anchor.
- **External tools.** Transport, extraction, and checksums use macOS `curl`, `tar`, and `shasum`.
- **PATH snapshot.** Deactivation restores the PATH saved at activation. PATH edits made while the shell is active are discarded when restarted/deactivated. CLI binary directory management is left to the user; the installer prints instructions and edits nothing.
- **Security status.** Blood is pre-1.0 and its TLS/crypto are unaudited. Downloads use HTTPS via the system curl, SHA-256 verification, archive member checks, and atomic publication, but this prototype should not be treated as a hardened supply-chain product yet.
- **No Volta-compatible CLI/home.** The project deliberately uses `bnm` and `BNM_HOME`; only project `volta.node`/`extends` compatibility is shared with Volta.

## Test results

- **Blood unit tests:** 18 passed (`blood test`), covering version parsing/resolution (including OR/hyphen/space npm ranges), JSON manifest extraction/edit preservation, extends/cycles, hook templates, activation generators, checksum parsing, tar member/link validation, command naming, TTY query, progress-frame layout/colors, and header parsing.
- **Black-box fixture suite:** 20 passed (`python3 tests/e2e.py`). It builds the binary, serves synthetic Node releases from localhost, and exercises both the `bnm` namespace and the Node-only `volta` drop-in namespace in isolated homes/PATHs, including live TTY progress, clean non-TTY downloads, Volta hooks, extends-chain hook discovery, `run --env`, npm-style ranges, verbose/quiet, completions, and project pinning.
- **Differential Volta 2.0.2 run:** 8 checks passed (`python3 tests/compat.py`): pin A, pin B, nested `extends`, nearest manifest without `volta` uses default, `node_modules` package skipped, `run --node` override, `which node`, and unchanged Volta sentinel files.
- **Live macOS smoke:** real Node v22.24.0, v26.15.1, and v20.20.2 installed and switched through an activated zsh; npx/npm and shell stdin/async Node processes worked; real Volta remained at 2.0.2. Node 26 lacked Corepack and bnm reported it instead of borrowing another one.
- **Installer smoke:** installed the release binary into a temp HOME, SHA matched, `.zshrc` was byte-identical, and no shell profile was created or edited.

## Performance and memory vs Volta 2.0.2

Full details: [`benchmarks/latest.md`](benchmarks/latest.md); raw numbers: [`benchmarks/results.json`](benchmarks/results.json). Reproduce with `scripts/build-release.sh && python3 benchmarks/run.py`.

Quick summary on this Apple M4 / macOS 26.6.2 machine (warm caches, same real Node versions in both tools):

| Measurement | bnm | Volta 2.0.2 |
| --- | ---: | ---: |
| Added shim wall overhead (median, Node 22.14.0) | 1.54 ms | 2.52 ms |
| Added shim CPU (user+system, Node 22.14.0) | 1.19 ms | 2.20 ms |
| `node --version` through shim, project A (wall median / p95) | 11.33 / 11.77 ms | 12.43 / 12.95 ms |
| `node --version` through shim, project B (wall median / p95) | 12.05 / 12.49 ms | 13.00 / 13.75 ms |
| `node --version` through shim, project A (CPU) | 9.09 ms | 10.10 ms |
| `which node` (wall median / p95) | 1.80 / 1.87 ms | 3.60 / 3.98 ms |
| `which node` (CPU) | 1.18 ms | 2.32 ms |
| `list` (wall median / p95) | 1.82 / 1.90 ms | 3.70 / 3.98 ms |
| `list` (CPU) | 1.20 ms | 2.56 ms |
| `--version` (wall median / p95) | 1.73 / 1.86 ms | 3.40 / 3.77 ms |
| `--version` (CPU) | 1.13 ms | 2.22 ms |
| Peak manager RSS, `which node` | 2,144 KB | 7,520 KB |
| Peak manager RSS, `list` | 2,144 KB | 7,520 KB |
| Peak manager RSS, `--version` | 1,952 KB | 7,344 KB |
| CLI binary | 866 KB | 11.9 MB |
| Shim launcher | same binary | 10.4 MB |
| Installed Node 22.14.0 directory | 175.9 MB | 176.7 MB |

### Three-way comparison with mise 2026.12.21

A separate run measured bnm, Volta 2.0.2, and mise 2026.12.21 side by side on the same host with real Node 22.14.0 and 24.22.0. Full details: [`benchmarks/three-way.md`](benchmarks/three-way.md) and [`benchmarks/three-way.json`](benchmarks/three-way.json). Reproduce with `MISE=/path/to/mise python3 benchmarks/three_way.py`.

mise has two activation models:

- **Shims mode** (comparable per-invocation wrapping): `node` executes a mise shim.
- **Default hook mode**: a shell hook runs `mise hook-env` when changing directory/prompt, then puts the real Node bin directory on PATH; individual `node` calls bypass mise and cost the direct-Node baseline.

| Measurement (three-way run, medians) | bnm | Volta 2.0.2 | mise shims |
| --- | ---: | ---: | ---: |
| `node --version` in pinned project A (wall) | 11.33 ms | 12.06 ms | 17.47 ms |
| Added shim wall time over direct Node | 1.68 ms | 2.41 ms | 7.82 ms |
| `node --version` project A CPU (includes Node) | 9.02 ms | 10.20 ms | 14.67 ms |
| Added shim CPU | 1.14 ms | 2.31 ms | 6.79 ms |
| `mise hook-env` state calculation (default hook mode) | — | — | 8.33 ms wall / 6.73 ms CPU / 20.3 MB RSS |
| `which node` wall / CPU | 1.81 ms / 1.19 ms | 3.48 ms / 2.28 ms | 8.77 ms / 7.20 ms |
| `list` wall / CPU | 1.84 ms / 1.21 ms | 3.73 ms / 2.54 ms | 9.08 ms / 7.45 ms (mise `ls`) |
| `--version` wall / CPU | 1.78 ms / 1.14 ms | 3.37 ms / 2.22 ms | 6.37 ms / 5.03 ms |
| Peak RSS: `which node` | 2,144 KB | 7,520 KB | 19,424 KB |
| Peak RSS: `list` | 2,144 KB | 7,520 KB | 19,728 KB |
| Peak RSS: `--version` | 1,952 KB | 7,328 KB | 13,808 KB |
| CLI binary footprint | 0.87 MB | 22.3 MB (two binaries) | 176.0 MB |

On this host, bnm's per-invocation shim overhead is about **4.7× lower than mise's shims** in wall time and **about 6× lower in CPU**. In default hook mode, mise's actual `node` invocations are direct Node, so its steady-state launch cost is the direct-Node baseline (9.65 ms wall), but each recomputed directory/prompt change runs about 8.3 ms of `hook-env` work using about 20 MB RSS. bnm needs no shell hook; its 1.68 ms happens per `node` invocation. Manager-only commands use roughly **9× less memory than mise** (2.1 MB vs 19–20 MB) and about **6× less CPU**. mise is a general multi-tool manager and carries backends for many tools, so its larger binary and memory footprint are not a defect; it is simply a different scope from a Node-only tool.

Interpretation: bnm is a smaller executable and its manager-only commands use about 26–29% of Volta's peak RSS (around 3.4–3.8× less memory) on these workloads. Manager-only CPU is roughly half of Volta's: for example, `which node` uses 1.18 ms vs 2.32 ms and `--version` uses 1.13 ms vs 2.22 ms. Both managers hand off to Node, so real tool startup is dominated by Node itself; the measured shim overhead difference is about 1 ms wall / 1 ms CPU on this run. Network install time was not used for these comparisons because it is dominated by download speed; installs use curl plus verified extraction.

These figures are specific to this host, the two pinned Node versions, and warm-cache conditions. They are measurements, not guarantees.
