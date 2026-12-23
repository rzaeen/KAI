#!/usr/bin/env bash
# KAI installer for Linux / macOS. Creates a virtualenv, installs the packages and builds the web UI.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  echo "Creating virtualenv .venv ..."
  "$PYTHON" -m venv .venv
fi
PY=".venv/bin/python"
"$PY" -m pip install --upgrade pip >/dev/null
echo "Installing KAI packages ..."
"$PY" -m pip install -q -e packages/kai-core -e packages/kai-models -e packages/kai-memory \
  -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents \
  -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram -e packages/kai-channels -e packages/kai-bots -e packages/kai-api
"$PY" -m pip install -q pytest pytest-asyncio python-multipart

if command -v npm >/dev/null 2>&1; then
  echo "Building web interface ..."
  (cd apps/web && npm install --no-audit --no-fund && npm run build)
else
  echo "npm not found: skipping web UI build (API and CLI still work)."
fi

echo
echo "KAI installed. Activate with: source .venv/bin/activate"
echo "Then run: kai serve --open    or: kai doctor"
