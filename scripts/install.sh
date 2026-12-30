#!/bin/sh
# Install a prebuilt bnm binary. This script NEVER edits shell profiles, PATH, Volta,
# or any file outside the chosen install directory.
#
# usage:
#   scripts/install.sh [--from FILE] [--prefix DIR]
# Environment:
#   BNM_INSTALL_DIR  destination directory (default: $HOME/.local/bin)
#   BNM_BINARY       binary to install (default: <repo>/dist/bnm-macos-arm64)
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
from=${BNM_BINARY:-"$root/dist/bnm-macos-arm64"}
prefix=${BNM_INSTALL_DIR:-"$HOME/.local/bin"}

while [ $# -gt 0 ]; do
  case "$1" in
    --from) [ $# -ge 2 ] || { echo "install.sh: --from needs a file" >&2; exit 2; }; from=$2; shift 2 ;;
    --prefix) [ $# -ge 2 ] || { echo "install.sh: --prefix needs a directory" >&2; exit 2; }; prefix=$2; shift 2 ;;
    -h|--help) echo "usage: scripts/install.sh [--from FILE] [--prefix DIR]"; exit 0 ;;
    *) echo "install.sh: unknown argument: $1" >&2; exit 2 ;;
  esac
done

[ -f "$from" ] || { echo "install.sh: binary not found: $from" >&2; exit 1; }
[ -x "$from" ] || { echo "install.sh: binary is not executable: $from" >&2; exit 1; }

if [ -f "$from.sha256" ]; then
  expected=$(cut -d' ' -f1 "$from.sha256")
  actual=$(shasum -a 256 "$from" | cut -d' ' -f1)
  if [ "$expected" != "$actual" ]; then
    echo "install.sh: SHA-256 mismatch for $from" >&2
    exit 1
  fi
fi

mkdir -p "$prefix"
tmp="$prefix/.bnm.tmp.$$"
trap 'rm -f "$tmp"' EXIT HUP INT TERM
cp "$from" "$tmp"
chmod 755 "$tmp"
mv -f "$tmp" "$prefix/bnm"
trap - EXIT HUP INT TERM

echo "Installed bnm to $prefix/bnm"
echo "No shell profile or PATH entry was changed."
echo "Add $prefix to PATH yourself, or invoke $prefix/bnm directly."
echo "Activate in a shell with: eval \"\$($prefix/bnm activate zsh)\""
