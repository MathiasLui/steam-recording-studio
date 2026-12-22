#!/usr/bin/env bash
# For disposable Python 3.13 Bookworm containers only.
set -euo pipefail
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    binutils desktop-file-utils fonts-dejavu-core libegl1 libgl1 libglib2.0-0 libopengl0 \
    libpulse0 libxcb-cursor0 libxkbcommon-x11-0 nsis pulseaudio ffmpeg
python3 -m pip install --no-cache-dir PySide6==6.10.2 pyinstaller==6.19.0 Pillow
