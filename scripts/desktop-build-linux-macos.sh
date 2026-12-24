#!/usr/bin/env bash
# Build KAI desktop bundles on Linux or macOS using Tauri CLI (no code signing here).
set -euo pipefail
target="${1:-}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
desk="$root/apps/desktop"
if [ -z "$target" ] || { [ "$target" != "linux" ] && [ "$target" != "macos" ]; }; then
  echo "usage: $0 linux|macos" >&2; exit 2
fi
if [ ! -d "$desk" ]; then echo "apps/desktop is not present" >&2; exit 1; fi
for tool in node npm cargo; do
  command -v "$tool" >/dev/null 2>&1 || { echo "missing build tool: $tool" >&2; exit 1; }
done
if ! command -v cargo-tauri >/dev/null 2>&1 && ! npx --no-install tauri --version >/dev/null 2>&1; then
  echo "missing Tauri CLI (install cargo-tauri or @tauri-apps/cli)" >&2; exit 1
fi
if [ "$target" = "macos" ] && [ "$(uname -s)" != "Darwin" ]; then
  echo "macOS bundles require a macOS host" >&2; exit 1
fi
if [ "$target" = "linux" ] && [ "$(uname -s)" != "Linux" ]; then
  echo "Linux bundles should be built on Linux (CI ubuntu-22.04)" >&2; exit 1
fi
cd "$desk"
if [ -f package.json ]; then npm ci || npm install; fi
if command -v cargo-tauri >/dev/null 2>&1; then
  cargo tauri build
else
  npx --no-install tauri build
fi
echo "Bundle output is under apps/desktop/src-tauri/target/release/bundle (not signed here)."
