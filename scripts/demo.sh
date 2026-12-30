#!/bin/sh
# End-to-end local demo with real Node downloads and an isolated bnm home.
# It never modifies ~/.bnm, ~/.volta, shell profiles, or persistent PATH.
set -eu

root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
bnm="$root/dist/bnm-macos-arm64"
[ -x "$bnm" ] || { echo "Missing $bnm; run scripts/build-release.sh first" >&2; exit 1; }
command -v curl >/dev/null 2>&1 || { echo "curl is required" >&2; exit 1; }

work=$(mktemp -d "${TMPDIR:-/tmp}/bnm-demo.XXXXXX")
cleanup() { rm -rf "$work"; }
trap cleanup EXIT HUP INT TERM

export BNM_HOME="$work/home"
proj_a="$work/project-a"
proj_b="$work/project-b"
mkdir -p "$proj_a" "$proj_b"
printf '{"name":"project-a"}\n' > "$proj_a/package.json"
printf '{"name":"project-b"}\n' > "$proj_b/package.json"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

say "1. Install two real Node versions (downloads into an isolated temp home)"
"$bnm" install node@22
"$bnm" install node@26
"$bnm" list

say "2. Pin each project (writes volta.node to package.json)"
(cd "$proj_a" && "$bnm" pin node@22)
(cd "$proj_b" && "$bnm" pin node@26)
echo "project-a/package.json:"; cat "$proj_a/package.json"
echo "project-b/package.json:"; cat "$proj_b/package.json"

say "3. Activate for this shell only (PATH prepends the isolated shim directory)"
eval "$("$bnm" activate bash)"
echo "PATH starts with: ${PATH%%:*}"

say "4. Move between projects: Node switches automatically, no shell restart"
echo "--- project-a ---"
(cd "$proj_a" && printf 'node:  ' && node --version && printf 'npm:   ' && npm --version)
echo "--- project-b ---"
(cd "$proj_b" && printf 'node:  ' && node --version && printf 'npm:   ' && npm --version)

say "5. Inspect the selection and run a one-off override"
(cd "$proj_a" && "$bnm" which node)
"$bnm" run --node 22 -- node -e 'console.log("one-off:", process.version)'

say "6. Deactivate: PATH is restored; any existing Volta setup is untouched"
eval "$("$bnm" deactivate bash)"
echo "BNM_ACTIVE=${BNM_ACTIVE:-unset}"
echo "node after deactivation: $(command -v node || true)"
if command -v node >/dev/null 2>&1; then node --version; fi
if [ -x "$HOME/.volta/bin/volta" ]; then
  printf 'Volta still works: '
  "$HOME/.volta/bin/volta" --version
fi

say "Demo done. Temporary home and projects were removed; persistent ~/.bnm and ~/.volta were not touched."
