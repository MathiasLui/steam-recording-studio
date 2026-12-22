#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$(readlink -f -- "$0")")"
if [ -x .venv/bin/python ]; then
    exec .venv/bin/python -m steam_saver "$@"
else
    exec python3 -m steam_saver "$@"
fi
