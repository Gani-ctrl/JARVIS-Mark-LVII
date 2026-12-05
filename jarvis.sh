#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
if [[ -f ".venv/bin/activate" ]]; then
    source ".venv/bin/activate"
fi
exec python3 main.py "$@"
