#!/bin/sh
# Build the macOS arm64 release artifact and its SHA-256 file.
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
blood=${BLOOD:-"$HOME/.blood/bin/blood"}

if [ "$(uname -sm)" != "Darwin arm64" ]; then
  echo "build-release.sh: this release target is macOS arm64; current host is $(uname -sm)" >&2
  exit 1
fi
if [ ! -x "$blood" ]; then
  echo "build-release.sh: Blood compiler not found at $blood (set BLOOD)" >&2
  exit 1
fi

mkdir -p "$root/dist"
"$blood" build -o "$root/dist/bnm-macos-arm64"
cp "$root/dist/bnm-macos-arm64" "$root/dist/volta"
chmod 755 "$root/dist/volta"
(
  cd "$root/dist"
  shasum -a 256 bnm-macos-arm64 > bnm-macos-arm64.sha256
  shasum -a 256 volta > volta.sha256
)
echo "release: $root/dist/bnm-macos-arm64"
echo "drop-in: $root/dist/volta (same binary; behaves as volta when invoked by that name)"
echo "sha256:  $(cut -d' ' -f1 "$root/dist/bnm-macos-arm64.sha256")"
