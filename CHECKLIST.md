# bnm implementation checklist

A Node.js-only, opt-in, Volta-compatible version manager written in Blood.

Status: macOS arm64 Node-only scope and isolated Volta drop-in proof complete (2026-12-30). Second parity audit closed the npm-range, extends-hook, latest-hook, verbose/quiet, completions, and run --env gaps. Remaining: fish runtime execution on a host without fish, automatic shell-profile/PATH setup (deliberately not done in the isolated proof), package managers/global packages (out of scope), and Linux/Windows platform work.

## Scope

- Node.js runtimes only. No npm/Yarn/pnpm version management, no global package manager, no interception of package-manager commands.
- Own namespace: `bnm`, `BNM_HOME` (default `~/.bnm`), shims in `$BNM_HOME/bin`.
- Volta's home, shims, persistent PATH, and shell profiles are never modified.
- Activation changes only the current shell. `node`, `npm`, `npx`, and `corepack` come from the selected Node distribution.
- Project Node pins use `package.json` -> `volta.node`, including `extends`.
- Platform order: macOS arm64, Linux, Windows. `npm`/`yarn`/`pnpm` remain the user's own tools.

## A. Namespace, CLI, and activation

- [x] A1 Own namespace (`bnm`, `BNM_HOME`, `~/.bnm/bin`); never read or write `VOLTA_HOME`, Volta shims, or profile entries.
- [x] A2 Activation for zsh, bash, and fish prepends only this tool's shim directory to the current shell; repeated activation is idempotent. (zsh and bash runtime-tested; fish generator tested, fish binary not installed on this host.)
- [x] A3 Deactivation removes only this tool's PATH entry and restores the shell's usable PATH.
- [x] A4 Installing/updating the binary modifies no shell profiles, persistent PATH, or Volta files.
- [x] A5 Core commands: `install`, `fetch`, `uninstall`, `pin`, `list`, `which`, `run`, `activate`, `deactivate`.
- [x] A6 Top-level and per-command help, `--version`, documented exit codes.
- [x] A7 `install`: select default Node; omitted = latest LTS; exact/partial/range/latest/LTS specs; multiple specs.
- [x] A8 `fetch`: prepare Node versions without changing defaults.
- [x] A9 `uninstall`: remove default selection; cached Node stays usable by pinned projects; document cache removal.
- [x] A10 `pin`: resolve, install if needed, write the exact version to `volta.node` in the closest `package.json`.
- [x] A11 `list`: installed versions, default, and the version applying in the current directory.
- [x] A12 `which`: actual binary for `node`, `npm`, `npx`, or `corepack`.
- [x] A13 `run --node <spec> -- <command> [args...]`: temporary override; does not alter defaults or project files; passes args through. (`--env` is still open — see parity audit.)
- [x] A14 Completions for zsh, bash, fish, PowerShell, and elvish.
- [x] A15 Output discipline: diagnostics/progress on stderr; machine-readable stdout for `which`, completions, and shell code.
- [x] A16 Interactive archive downloads show a live colored progress bar with percentage and transferred/total size on a TTY; `NO_COLOR` disables color, and non-TTY stderr stays free of progress redraws (unit + pseudo-terminal e2e tests).

## V. Node resolution and projects

- [x] V1 Node version matching: exact, partial, ranges (Cargo-dialect subset; npm `||`/hyphen not yet), prereleases, LTS lines, latest matching, platform availability.
- [x] V2 Precedence: `run --node` > project pin > default > clear error. No silent unrelated system Node fallback.
- [x] V3 Project discovery: walk upward to the applicable `package.json`; nested projects; directories without `package.json`.
- [x] V4 `extends`: relative paths, merge with nearer file winning, reject missing/invalid/bad-shape/cycles.
- [x] V5 Volta-compatible pins: read/write only `volta.node`; preserve other `volta` fields and unrelated fields.
- [x] V6 Safe project editing: preserve formatting where practical, atomic write, unchanged on failure.
- [x] V7 Lazy provisioning: missing pinned version downloads on first use with clear progress/offline error.
- [x] V8 Cached exact pin runs offline without network.
- [x] V9 Node-bundled `npm`, `npx`, `corepack` from selected Node, launched with that Node; absent Corepack reports clearly.
- [x] V10 No package-manager management: no npm/Yarn/pnpm resolution, pinning, shims, installs, or interception.

## I. Installation and storage

- [x] I1 macOS `darwin-arm64` Node archive selection, checksum verification, safe extraction, preserved symlinks/exec bits.
- [x] I2 Cache layout: multiple versions side by side, shared across projects, immutable installed versions.
- [x] I3 Transaction safety: staged extraction, atomic publication, stale staging cleanup, interrupted install safety.
- [x] I4 Concurrency: parallel shims requesting a missing pin download/extract once, no deadlock or partial visibility.
- [x] I5 Network: redirects, proxies, `NO_PROXY`, timeout, bounded retries, readable errors.
- [x] I6 Integrity/archive safety: reject checksum mismatch, truncation, traversal, escaping symlinks before publishing.
- [x] I7 Cache corruption detection and safe recovery.
- [x] I8 Disk semantics: uninstall/pin never delete cached distributions.

## X. Shims and execution

- [x] X1 Standard shims: `node`, `npm`, `npx`, `corepack`.
- [x] X2 Transparent execution: args, env, cwd, stdio, TTY, exit status, signals.
- [x] X3 Recursion safety for npm/npx/Corepack/scripts spawning `node`.
- [x] X4 Immediate switching between projects without shell restart.
- [x] X5 Session boundaries: deactivate/new shell leaves no shim or env residue.
- [x] X6 Clear error when activated with no pin and no default.

## H. Hooks, environment, coexistence

- [x] H1 Node mirror hooks (`index`, `distro`; `prefix`, `template`, executable `bin`) in this tool's own config. (Open gaps: Volta's `latest` hook and `.volta` hooks at extends levels — see parity audit.)
- [x] H2 `BNM_HOME`, logging, timeout, proxies, Node mirror override; no `VOLTA_*` variable required or modified.
- [x] H3 Non-interference: snapshot Volta files/config/profiles before and after install, activation, switching, pinning, deactivation.
- [x] H4 Shared project files: `volta.node` valid for both tools; other Volta settings untouched.

## D. Packaging and platforms

- [x] D1 macOS arm64 release: self-contained binary, installer that edits no shell config, activation/completions/uninstall docs.
- [x] D2 Documentation and support matrix: CLI, precedence, activation, cache layout, coexistence guarantees, intentional differences.
- [ ] D3 Linux (x86-64, arm64) parity.
- [ ] D4 Windows parity once Blood's Windows target is reliable.

## Test and measurement milestones

- [x] T0 Blood 0.0.26 installed; project scaffolded; isolated Volta 2.0.2 oracle harness; fixture Node index/archive server.
- [x] T1 Pure-core unit/property tests (versions, project resolution, extends, package.json edits, archive safety).
- [x] T2 Fixture integration tests (missing downloads, bad checksums, malicious archives, offline cached pins, concurrency, cache repair).
- [x] T3 Live macOS tests (actual Node distributions, shims, npm/npx/corepack, project switching, stdin/stdout, exit codes, POSIX signal termination through `run`).
- [x] T4 Coexistence tests with Volta present (PATH order, exact PATH restoration, no Volta file/profile changes).
- [x] T5 Independent Yarn/pnpm smoke tests (tools using PATH `node` see selected Node; standalone embedded Node limitation documented).
- [x] T6 Differential tests against isolated real Volta 2.0.2 for Node-only decisions.
- [x] T7 Final release benchmarks vs Volta: added shim overhead, project switching, control commands, p50/p95, memory, binary size, cache disk; install throughput separated.
- [x] T8 Final support matrix and measured results written in README/REPORT.

## Volta drop-in mode (Node-only, isolated proof — 2026-12-30)

- [x] D1 Invoked as `volta`, uses Volta CLI syntax for Node commands (`install`, `fetch`, `uninstall node`, `pin`, `list`, `which`, `run --node`, `help`, `--version`, completions).
- [x] D2 Volta environment: `VOLTA_HOME`, fallback `~/.volta`, nodes/default/cache under home, shims in `$VOLTA_HOME/bin`; shims detect namespace from location even when `VOLTA_HOME` is unset.
- [x] D3 Project pinning: `volta pin node@...` writes exact `volta.node`; reads nearest manifest + `extends`; preserves other fields; shims switch per project with no activation step.
- [x] D4 Volta hook paths/schema for Node: `$VOLTA_HOME/hooks.json` and `.volta/hooks.json` across the nearest manifest + explicit `extends` chain; `index`, `latest`, `distro`; prefix/template/bin. `latest` resolves its own index URL.
- [x] D5 `run --env NAME=value` and `--env=NAME=value` (repeatable), alongside `--node`.
- [x] D6 `--verbose`/`--quiet` accepted on commands and before the command; verbose re-execs the CLI with `<NS>_LOGLEVEL=debug`, quiet with `error`; flags after `run --` pass to the child unchanged.
- [x] D7 Pin argument strictness: extra arguments are rejected (Node-only `pin` accepts one spec).
- [x] D8 Node-only drop-in boundary: package-manager commands exit 2 with a clear message and create no shims.
- [x] D9 Isolated proof tests 19/20 and `scripts/volta-dropin-demo.sh`; real `~/.volta` and `~/.bnm` untouched by tests/demo.
- [x] D10 npm-style Node ranges: OR (`||`), hyphen (`20 - 22`), space-separated comparator lists (`>=20 <23`), comma lists, and wildcards.
- [x] D11 Hook discovery via explicit `extends` chains, including shared config directories outside cwd ancestry (e2e 21).
- [x] D12 Completions for zsh, bash, fish, PowerShell, and elvish, branded for the active command name.
- [x] D13 Real `--verbose`/`--quiet` diagnostics using one-shot re-exec; child flags after `run --` untouched.

## Volta parity audit (Node-only scope, 2026-12-30)

Open gaps inside the agreed Node-only scope:

- [x] P1 — **Node `latest` hook.** Implemented for both namespaces: `latest` resolves its own index URL (tested in e2e 19).
- [x] P1 — **Full npm-style Node version ranges.** OR ranges (`20 || 22`), hyphen ranges (`20 - 22`), space-separated comparators (`>=20 <23`), comma lists, and wildcards are now parsed into Cargo-dialect alternatives; unit-tested.
- [x] P1 — **Volta hook discovery through explicit `extends` chains.** Nearest manifest + each `volta.extends` target is followed for `.volta/hooks.json`; shared configs outside cwd ancestry are covered (e2e 21).
- [x] P1 — **`run --env NAME=value`.** Implemented for both namespaces, repeatable and `--env=...` form (tested in e2e 19).
- [x] P2 — **`--verbose`/`--quiet` diagnostic behavior.** `--verbose` re-execs with `BNM_LOGLEVEL=debug`/`VOLTA_LOGLEVEL=debug`; `--quiet` sets `error`; nested invocations inherit; e2e 19/21 verify debug output and quietness.
- [x] P2 — **Completions for PowerShell and elvish.** All five shell generators now exist and are branded for `volta` in drop-in mode (e2e 21).
- [ ] P2 — **Fish activation runtime verification.** Generator is unit-tested and correct by inspection, but fish is not installed on this host, so it has not been executed.
- [x] P2 — **Pin argument strictness.** Extra arguments are rejected with usage exit 2.

Intentional differences (not parity bugs):

- No npm/Yarn/pnpm versions, package pins, package shims, global packages, package-manager interception, or npm/Yarn/pnpm hooks. `npm`/`npx`/`corepack` are exposed only as bundled with the selected Node.
- No `volta` command name, no `VOLTA_HOME`, no reading/writing `~/.volta`; no automatic shell-profile modification/SETUP. Use `bnm activate`.
- No `volta run --npm/--yarn/--bundled-npm/--no-yarn`; bundled npm is always what the npm shim uses.
- No `volta setup` equivalent (by design; installer edits no profiles).
- `VOLTA_*` variables are not honored (by design); bnm has `BNM_*` equivalents.
- Linux/macOS x64/Windows installers and platform support are not done (see D3/D4).

## Phase log

- Phase 0 — Contract, Blood toolchain, checklist, oracle/fixtures. (done: Blood 0.0.26, fixtures, Volta differential)
- Phase 1 — Pure core. (done: version/index/project/config/archive validation unit tests)
- Phase 2 — Node lifecycle. (done: install/fetch/uninstall/pin/list/which/run, cache, locks, repair)
- Phase 3 — Activation and shims. (done: zsh/bash runtime, fish generator, direct exec, completions)
- Phase 4 — Compatibility and hardening. (done: hooks, failure cases, concurrency, Volta differential)
- Phase 5 — macOS release and report. (done: dist artifact, installer, README, REPORT, benchmarks)
- Phase 6 — Node-only Volta drop-in mode. (done in isolated proof: `volta` argv0, VOLTA_HOME, .volta hooks, latest hook, run --env; real ~/.volta untouched)
- Later — Linux, Windows. (not started)

## Verification snapshot

- `blood test`: 18 passed.
- `python3 tests/e2e.py`: 20 passed (includes bnm namespace + Volta drop-in namespace).
- `python3 tests/compat.py`: 8 differential checks passed against Volta 2.0.2.
- Live real-Node smoke on macOS arm64: Node 22.24.0, 26.15.1, 20.20.2 switched through activated zsh; npm/npx/corepack and stdin/async behavior checked.
- Release: `dist/bnm-macos-arm64` + `.sha256`; installer left an isolated `.zshrc` byte-identical.
- Benchmarks: see `benchmarks/latest.md`, `benchmarks/results.json`, and `REPORT.md`.
