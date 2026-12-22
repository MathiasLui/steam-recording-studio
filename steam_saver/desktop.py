"""Open an existing directory without passing user paths through a shell."""

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from .runtime import tool_environment


def launch(commands, path):
    for command in commands:
        if not command or not shutil.which(command[0]):
            continue
        try:
            options = {'env': tool_environment()} if getattr(sys, 'frozen', False) else {}
            if os.name == 'nt' and command[0] in ('pwsh.exe', 'powershell.exe', 'cmd.exe'):
                options['creationflags'] = subprocess.CREATE_NEW_CONSOLE
            subprocess.Popen(command, cwd=path, start_new_session=True, **options)
            return True
        except OSError:
            continue
    return False


def open_folder(path: Path):
    if sys.platform == 'win32':
        return launch([['explorer.exe', str(path)]], path)
    url = QUrl.fromLocalFile(str(path))
    if sys.platform.startswith('linux'):
        # Some desktops register a terminal as the directory MIME handler.
        try:
            result = subprocess.run(
                [
                    'dbus-send',
                    '--session',
                    '--print-reply',
                    '--reply-timeout=1500',
                    '--dest=org.freedesktop.FileManager1',
                    '/org/freedesktop/FileManager1',
                    'org.freedesktop.FileManager1.ShowFolders',
                    'array:string:' + url.toString(QUrl.FullyEncoded).replace(',', '%2C'),
                    'string:',
                ],
                check=False,
                capture_output=True,
                env=tool_environment(),
                timeout=2,
            )
            if result.returncode == 0:
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            desktop = subprocess.run(
                ['xdg-mime', 'query', 'default', 'inode/directory'],
                check=False,
                capture_output=True,
                env=tool_environment(),
                text=True,
                timeout=2,
            ).stdout.lower()
        except (OSError, subprocess.TimeoutExpired):
            desktop = ''
        if not desktop or any(
            t in desktop
            for t in ('kitty', 'terminal', 'konsole', 'alacritty', 'wezterm', 'foot.', 'ghostty')
        ):
            return launch(
                [
                    [app, str(path)]
                    for app in ('dolphin', 'nautilus', 'thunar', 'nemo', 'pcmanfm', 'caja')
                ],
                path,
            )
    return QDesktopServices.openUrl(url)


def open_terminal(path: Path):
    if sys.platform == 'win32':
        return launch(
            [
                ['wt.exe', '-d', str(path)],
                ['pwsh.exe', '-NoExit'],
                ['powershell.exe', '-NoExit'],
                ['cmd.exe', '/K'],
            ],
            path,
        )
    try:
        preferred = shlex.split(os.environ.get('TERMINAL', ''))
    except ValueError:
        preferred = []
    return launch(
        [
            preferred,
            ['xdg-terminal-exec', '--dir=' + str(path)],
            ['x-terminal-emulator'],
            ['konsole', '--workdir', str(path)],
            ['gnome-terminal', '--working-directory', str(path)],
            ['kitty'],
            ['alacritty'],
            ['xfce4-terminal'],
            ['xterm'],
        ],
        path,
    )
