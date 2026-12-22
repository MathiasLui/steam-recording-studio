#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$(readlink -f -- "$0")")"
python_bin=python3
if [[ -x .venv/bin/python ]]; then
    python_bin=.venv/bin/python
fi
"$python_bin" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11 or later is required.")'
if ! "$python_bin" -c 'import PySide6.QtMultimediaWidgets; assert (6,8) <= PySide6.__version_info__[:2] < (7,0)' 2>/dev/null; then
    if [[ ! -x .venv/bin/python ]]; then
        python3 -m venv .venv
    fi
    python_bin=.venv/bin/python
    "$python_bin" -m pip install -e .
fi
"$python_bin" -m steam_saver --check || echo "Check the message above. Media tools can be downloaded on first launch."
echo 'Ready. Launch with ./run.sh'
