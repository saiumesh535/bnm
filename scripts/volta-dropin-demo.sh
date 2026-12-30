#!/bin/sh
# Isolated proof of bnm's Node-only Volta drop-in mode.
# Uses only temp directories for HOME, VOLTA_HOME and PATH. The real ~/.volta and
# ~/.bnm are never read or written.
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
source_bin="$root/dist/volta"
[ -x "$source_bin" ] || { echo "Missing $source_bin; run scripts/build-release.sh first" >&2; exit 1; }

work=$(mktemp -d "${TMPDIR:-/tmp}/volta-dropin.XXXXXX")
cleanup() { rm -rf "$work"; }
trap cleanup EXIT HUP INT TERM

prefix="$work/prefix"; mkdir -p "$prefix"
cp "$source_bin" "$prefix/volta"; chmod 755 "$prefix/volta"
export VOLTA_HOME="$work/volta-home"
export HOME="$work/home"
mkdir -p "$VOLTA_HOME" "$HOME" "$work/a" "$work/b"
unset BNM_HOME BNM_ACTIVE BNM_SAVED_PATH || true
PATH="$prefix:$VOLTA_HOME/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PATH
printf '{"name":"a"}\n' > "$work/a/package.json"
printf '{"name":"b"}\n' > "$work/b/package.json"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

say "1. Volta-compatible CLI, isolated VOLTA_HOME, no real Volta touched"
volta --version
echo "VOLTA_HOME=$VOLTA_HOME"

say "2. Real Node installs through the volta command"
volta install node@22
volta install node@26
ls -1 "$VOLTA_HOME/bin"

say "3. Pin projects with volta pin (package.json -> volta.node)"
(cd "$work/a" && volta pin node@22)
(cd "$work/b" && volta pin node@26)
cat "$work/a/package.json"

say "4. Shims in \$VOLTA_HOME/bin switch Node by project"
echo "project a: $(cd "$work/a" && node --version)  npm $(cd "$work/a" && npm --version)"
echo "project b: $(cd "$work/b" && node --version)  npm $(cd "$work/b" && npm --version)"

say "5. volta run --node ... --env NAME=value -- command"
(cd "$work/a" && volta run --node 26 --env DEMO=works -- /bin/sh -c 'printf "DEMO=%s node=%s\n" "$DEMO" "$(node -v)"')

say "6. Inspect"
(cd "$work/a" && volta list)
(cd "$work/a" && volta which node)

say "Drop-in proof passed in an isolated temp environment. Your real ~/.volta and ~/.bnm were not used."
