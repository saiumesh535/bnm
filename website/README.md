# bnm website

Static marketing site for `bnm` — no build step, no framework.

## Files

- `index.html` — page content (features, how it works, drop-in, benchmarks, comparison, commands, docs)
- `styles.css` — light/dark theme and responsive layout
- `app.js` — interactive benchmark charts/tables, copy buttons, light/dark theme toggle
- `favicon.svg`, `_headers` — Cloudflare Pages assets/headers

Light/dark theme: defaults to the OS `prefers-color-scheme`, toggle in the
navbar, choice persists in `localStorage` (`bnm-theme`). Append `?theme=light`
or `?theme=dark` to force a theme for testing.

## Feature coverage (verified against repo)

- Normal `bnm` mode: install/fetch/uninstall/pin/list/which/run, lazy
  provisioning, opt-in zsh/bash/fish activation, completions, Volta
  `volta.node` pins + `extends`, direct-`exec` shims for node/npm/npx/corepack,
  SHA-256 verification, archive safety, atomic cache, advisory locks, cache
  repair, live download progress, Node `index`/`latest`/`distro` hooks.
- `run --node`, repeatable `--env NAME=value` / `--env=`, `--node=` forms;
  `--verbose`/`--quiet` accepted and stripped (diagnostics via
  `BNM_LOGLEVEL`/`VOLTA_LOGLEVEL=debug`).
- Node-only Volta drop-in: `dist/volta` (same binary invoked as `volta`),
  `VOLTA_HOME` / `~/.volta`, `$VOLTA_HOME/bin` shims, `.volta/hooks.json`,
  Volta CLI syntax, package-manager commands rejected with exit 2, no
  `volta setup` or profile edits. Isolated demo: `scripts/volta-dropin-demo.sh`.
- Test snapshot: 17 Blood unit, 19 e2e, 8 differential checks vs Volta 2.0.2.
- Known gaps listed on the site: npm-style ranges (`||`, hyphen, space-only
  comparators), explicit `extends`-chain hook lookup outside cwd ancestry,
  PowerShell/elvish completions, fish runtime verification, Linux/Windows.

Benchmarks are from `benchmarks/three-way.json` (bnm 0.1.0 vs Volta 2.0.2 vs
mise 2026.12.21, Apple M4 / macOS 26.6.2, warm caches, 40 runs). Timing/CPU/RSS
were captured on the 866 KB build; the size comparison uses the current 882 KB
release that adds the Volta drop-in.

## Test locally

```sh
cd website
python3 -m http.server 8788 --bind 127.0.0.1
# open http://127.0.0.1:8788/
```

## Deploy to Cloudflare Pages (when ready)

Not deployed yet. When approved:

```sh
npx wrangler pages deploy website --project-name=bnm
```

The `_headers` file applies security and cache headers automatically on Pages.
