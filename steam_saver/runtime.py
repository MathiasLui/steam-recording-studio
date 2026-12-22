"""Find compatible command-line media tools, or install a private, verified pair."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

subprocess_flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
# Extract just the two executables and their notices. Never import or execute wheel code.
DOWNLOADS = {
    'win32': (
        'https://files.pythonhosted.org/packages/00/ba/b3b0bc096cf3662a7a771976145d060e6fdc5d51360d18adfc918ebdd017/ffmpeg_binaries-1.1.0-py3-none-win_amd64.whl',
        '8d5fbaf2d28fcc72e8d2c22628977cf8863641592c9ec15358290490f9195b9e',
        91169531,
    ),
    'linux': (
        'https://files.pythonhosted.org/packages/59/e0/bc323ac2de7630f6d5dd5f0a2e737fd267a6b02eb904faddc9003b9bb3a7/ffmpeg_binaries-1.1.0-py3-none-manylinux1_x86_64.whl',
        'b8a6d67f5895a8a105e25746db3bb3a4d6b76629cde22814f9866fd9af76a399',
        60253578,
    ),
}


def tools_dir():
    base = os.environ.get('LOCALAPPDATA') if os.name == 'nt' else os.environ.get('XDG_DATA_HOME')
    return (
        Path(base or Path.home() / '.local/share') / 'steam-recording-studio' / 'media-tools' / '1.1.0'
    )


def tool_name(name):
    return name + ('.exe' if os.name == 'nt' else '')


def executable(name):
    private = tools_dir() / tool_name(name)
    if private.is_file():
        return str(private)
    return shutil.which(name)


def tool_environment():
    env = os.environ.copy()
    if getattr(sys, 'frozen', False) and sys.platform == 'linux':
        # External programs should use their own libraries, not PyInstaller's.
        if 'LD_LIBRARY_PATH_ORIG' in env:
            env['LD_LIBRARY_PATH'] = env['LD_LIBRARY_PATH_ORIG']
        else:
            env.pop('LD_LIBRARY_PATH', None)
    return env


def check_tools(folder=None):
    def run(name, *args):
        path = str(folder / tool_name(name)) if folder else executable(name)
        if not path:
            raise RuntimeError(f'{name} is missing.')
        return subprocess.check_output(
            [path, '-hide_banner', *args],
            text=True,
            errors='replace',
            creationflags=subprocess_flags,
            env=tool_environment(),
            stderr=subprocess.STDOUT,
            timeout=15,
        )

    encoders = run('ffmpeg', '-encoders')
    for encoder in ('libx264', 'aac'):
        if not any(row.split()[1:2] == [encoder] for row in encoders.splitlines()):
            raise RuntimeError(f'Your FFmpeg build lacks {encoder}.')
    run('ffprobe', '-version')


def install_tools(progress, cancelled):
    url, digest, size = DOWNLOADS[sys.platform]
    destination = tools_dir()
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        work = Path(work)
        archive = work / 'download.whl'
        received = 0
        checksum = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=25) as source, archive.open('wb') as output:
            while chunk := source.read(256 * 1024):
                if cancelled.is_set():
                    return
                received += len(chunk)
                if received > size:
                    raise RuntimeError('Unexpected archive size.')
                checksum.update(chunk)
                output.write(chunk)
                progress(int(90 * received / size))
        if cancelled.is_set():
            return
        if received != size or checksum.hexdigest() != digest:
            raise RuntimeError('The downloaded file did not pass verification.')
        stage = work / 'tools'
        stage.mkdir()
        with zipfile.ZipFile(archive) as wheel:
            for info in wheel.infolist():
                name = Path(info.filename).name
                if info.filename.startswith('ffmpeg/binaries/') and name in {
                    tool_name('ffmpeg'),
                    tool_name('ffprobe'),
                    'LICENSE',
                    'README.txt',
                    'GPLv3.txt',
                    'readme.txt',
                }:
                    with wheel.open(info) as source, (stage / name).open('wb') as output:
                        shutil.copyfileobj(source, output)
                    if name in (tool_name('ffmpeg'), tool_name('ffprobe')):
                        (stage / name).chmod(0o755)
        progress(95)
        check_tools(stage)
        if cancelled.is_set():
            return
        destination.mkdir(exist_ok=True)
        for file in stage.iterdir():
            file.replace(destination / file.name)
        progress(100)


def ensure_tools():
    from PySide6.QtCore import Qt, QThread, Signal, Slot
    from PySide6.QtWidgets import QMessageBox, QProgressDialog

    class Progress(QProgressDialog):
        @Slot(int)
        def advance(self, percent):
            if percent >= 90:
                self.setLabelText('Verifying and installing…')
            self.setValue(percent)

    class Download(QThread):
        progress = Signal(int)
        error = None

        def run(self):
            try:
                install_tools(self.progress.emit, cancelled)
            except Exception as exc:  # noqa: BLE001 - report background download failures to the dialog
                self.error = str(exc)

    try:
        check_tools()
        return True
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        reason = str(exc)
    if sys.platform not in DOWNLOADS or platform.machine().lower() not in ('amd64', 'x86_64'):
        QMessageBox.warning(
            None, 'FFmpeg required', reason + ' Install FFmpeg with libx264 and AAC, and ffprobe.'
        )
        return False
    while True:
        prompt = QMessageBox()
        prompt.setWindowTitle('Steam Recording Studio')
        prompt.setText('Set up FFmpeg for playback and export?')
        mb = DOWNLOADS[sys.platform][2] / 1e6
        prompt.setInformativeText(
            f'{reason}\n\nDownload FFmpeg and ffprobe from the ffmpeg-binaries package on PyPI ({mb:.0f} MB, GPLv3). Only this app will use the downloaded copy. You can also install compatible tools on PATH and reopen the app.'
        )
        get = prompt.addButton('Download and install', QMessageBox.AcceptRole)
        prompt.addButton(QMessageBox.Cancel)
        prompt.exec()
        if prompt.clickedButton() != get:
            return False
        cancelled = threading.Event()
        dialog = Progress('Downloading FFmpeg and ffprobe…', 'Cancel', 0, 100)
        dialog.setWindowTitle('Steam Recording Studio')
        dialog.setWindowModality(Qt.ApplicationModal)
        dialog.setMinimumWidth(400)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.canceled.connect(cancelled.set)
        worker = Download()
        worker.progress.connect(dialog.advance)
        worker.finished.connect(dialog.accept)
        worker.start()
        if dialog.exec() != QProgressDialog.DialogCode.Accepted:
            cancelled.set()
        worker.wait()
        if cancelled.is_set():
            return False
        if not worker.error:
            return True
        reason = 'Installation failed. ' + worker.error
