import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .runtime import check_tools, ensure_tools


def main():
    parser = argparse.ArgumentParser(
        description='Play and edit Steam game recordings without changing the originals.'
    )
    parser.add_argument('--version', action='version', version=f'Steam Recording Studio v{__version__}')
    parser.add_argument(
        '--folder', action='append', default=[], help='Additional recording folder (repeatable)'
    )
    parser.add_argument(
        '--list', action='store_true', help='List detected recordings without opening the app'
    )
    parser.add_argument('--state-dir', type=Path, help='Override settings/edit storage location')
    parser.add_argument('--check', action='store_true', help='Check desktop and export dependencies')
    args = parser.parse_args()
    if args.check:
        import subprocess

        import PySide6.QtMultimedia
        import PySide6.QtMultimediaWidgets  # noqa: F401
        from PySide6 import __version_info__

        if __version_info__[:2] < (6, 8):
            sys.exit('PySide6 6.8 or later is required.')
        try:
            check_tools()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            sys.exit(str(error))
        print('Qt Multimedia and FFmpeg are available.')
        return
    if args.list:
        from .discovery import discover
        from .edit import timecode

        recordings, steams, roots, errors = discover(args.folder)
        for p in steams:
            print('Steam:', p)
        for p in roots:
            print('Recordings:', p)
        for r in recordings:
            print(
                f'{r.game} | {r.date:%Y-%m-%d %H:%M} | ~{timecode(r.duration)} | {r.video.width}x{r.video.height} | {r.manifest}'
            )
        for error in errors:
            print('Skipped:', error, file=sys.stderr)
        return
    os.environ.setdefault('QT_MEDIA_BACKEND', 'ffmpeg')
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        sys.exit('PySide6 is missing. Run setup.bat on Windows or ./setup.sh on Linux.')
    from .ui import STYLE, MainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationVersion(__version__)
    app.setApplicationName('Steam Recording Studio')
    app.setOrganizationName('SteamRecordingStudio')
    app.setDesktopFileName('steam-recording-studio')
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    from PySide6.QtGui import QIcon

    app.setWindowIcon(QIcon(str(Path(__file__).parent / 'assets/icon.svg')))
    app.setQuitOnLastWindowClosed(False)
    if not ensure_tools():
        return
    app.setQuitOnLastWindowClosed(True)
    window = MainWindow(args.folder, args.state_dir)
    window.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
