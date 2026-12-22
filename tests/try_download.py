"""Manually test the real FFmpeg setup dialog without changing the app's tools."""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steam_saver import runtime
from steam_saver.ui import STYLE


def main():
    app = QApplication(sys.argv[:1])
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    app.setQuitOnLastWindowClosed(False)
    data = 'LOCALAPPDATA' if os.name == 'nt' else 'XDG_DATA_HOME'
    with (
        tempfile.TemporaryDirectory(prefix='studio-download-') as folder,
        patch.dict(os.environ, {data: folder}),
        patch.object(runtime.shutil, 'which', return_value=None),
    ):
        if not runtime.ensure_tools():
            return
        runtime.check_tools()
    QMessageBox.information(
        None, 'Download test passed', 'FFmpeg and ffprobe passed. The test files have been removed.'
    )


if __name__ == '__main__':
    main()
