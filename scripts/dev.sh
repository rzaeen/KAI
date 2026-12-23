#!/usr/bin/env bash
# Run KAI locally; installs first if needed.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [ ! -x .venv/bin/kai ]; then ./scripts/install.sh; fi
exec .venv/bin/kai serve --open "$@"
