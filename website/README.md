# bnm website

Static site for `bnm`. No build step or framework.

## Files

- `index.html`: page content
- `styles.css`: light/dark themes and responsive layout
- `app.js`: benchmark charts and tables, copy buttons, theme toggle
- `favicon.svg`, `_headers`: Cloudflare assets and response headers

The site follows `prefers-color-scheme` by default. The navbar toggle stores the
choice in `localStorage` (`bnm-theme`); `?theme=light` or `?theme=dark` forces a
theme for testing.

Benchmark numbers in `app.js` come from `benchmarks/three-way.json`. Timing, CPU,
and RSS were measured on the 866 KB build; the size comparison uses the current
898 KB release.

## Local preview

```sh
cd website
python3 -m http.server 8788 --bind 127.0.0.1
```

Open http://127.0.0.1:8788/.

## Deploy

Live at https://bnm.saiumesh.dev (Cloudflare Workers static assets).

```sh
npx wrangler deploy --assets ./website --name bnm --compatibility-date=2026-12-30 --domains bnm.saiumesh.dev
```
