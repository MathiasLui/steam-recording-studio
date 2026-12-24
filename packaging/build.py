"""Build per-user, self-contained installers on a Linux build host."""

import argparse
import hashlib
import importlib.metadata
import runpy
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = ROOT / 'build'
DIST = ROOT / 'dist'
PACKAGE = ROOT / 'steam_saver'
VERSION = runpy.run_path(str(PACKAGE / '__init__.py'))['__version__']
NAME = f'Steam-Recording-Studio-v{VERSION}'
PYTHON_URL = 'https://www.python.org/ftp/python/3.13.9/python-3.13.9-embed-amd64.zip'
PYTHON_HASH = '91d828c2da3a029b41699e918674a0cb379c02cf20dab9c501306885f837402a'
WHEELS = {
    'pyside6_addons': 'c20150068525a17494f3b6576c5d61c417cf9a5870659e29f5ebd83cd20a78ea',
    'pyside6_essentials': '0741018c2b6395038cad4c41775cfae3f13a409e87995ac9f7d89e5b1fb6b22a',
    'shiboken6': '10f3c8c5e1b8bee779346f21c10dbc14cff068f0b0b4e62420c82a6bf36ac2e7',
}


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def extract(archive, digest, output, include=lambda name: True):
    with archive.open('rb') as src:
        if hashlib.file_digest(src, 'sha256').hexdigest() != digest:
            raise ValueError(f'Checksum failed for {archive}')
        with zipfile.ZipFile(src) as z:
            for name in z.namelist():
                if include(name):
                    z.extract(name, output)


def windows_module(name):
    modules = [
        'Core',
        'Gui',
        'Widgets',
        'Network',
        'Multimedia',
        'MultimediaWidgets',
        'OpenGL',
        'OpenGLWidgets',
        'Svg',
        'Test',
    ]
    if name.startswith(('shiboken6/', 'PySide6/support/')) or '.dist-info/licenses/' in name:
        return True
    if name.startswith('PySide6/plugins/'):
        return name.split('/')[2] in ('platforms', 'multimedia', 'styles', 'iconengines', 'imageformats')
    if not name.startswith('PySide6/') or name.count('/') != 1:
        return False
    file = name.split('/')[1]
    if file.startswith('Qt6'):
        return file in {f'Qt6{module}.dll' for module in modules}
    if file.endswith('.pyd'):
        return file in {f'Qt{module}.pyd' for module in modules}
    return file.endswith(('.dll', '.py')) and file not in ('pyside6qml.abi3.dll', 'opengl32sw.dll')


def render_icon(dest):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    image = QImage(256, 256, QImage.Format_ARGB32)
    image.fill(0)
    with QPainter(image) as painter:
        QSvgRenderer(str(PACKAGE / 'assets/icon.svg')).render(painter)
    if not image.save(str(dest)):
        raise RuntimeError('Could not render the application icon')


def icon(dest):
    from PIL import Image

    render_icon(BUILD / 'icon.png')
    with Image.open(BUILD / 'icon.png') as rendered:
        rendered.save(dest, format='ICO')


def windows(cache):
    cache.mkdir(parents=True, exist_ok=True)
    python = cache / 'python.zip'
    if not python.exists():
        urllib.request.urlretrieve(PYTHON_URL, python)
    payload = BUILD / 'windows'
    if payload.exists():
        shutil.rmtree(payload)
    extract(python, PYTHON_HASH, payload)
    for project, digest in WHEELS.items():
        wheel = cache / f'{project}-6.10.2-cp39-abi3-win_amd64.whl'
        if not wheel.exists():
            run(
                sys.executable,
                '-m',
                'pip',
                'download',
                '--dest',
                cache,
                '--platform',
                'win_amd64',
                '--only-binary=:all:',
                '--no-deps',
                '--python-version',
                '3.13',
                project + '==6.10.2',
            )
        extract(wheel, digest, payload, windows_module)
    shutil.copytree(
        PACKAGE, payload / 'steam_saver', ignore=shutil.ignore_patterns('__pycache__', '*.pyc')
    )
    shutil.copytree(HERE / 'notices', payload / 'notices')
    (payload / 'studio.install').touch()
    icon(payload / 'studio.ico')
    output = DIST / f'{NAME}-windows-x64.exe'
    run(
        'makensis',
        f'-DVERSION={VERSION}',
        f'-DPAYLOAD={payload}',
        f'-DOUTPUT={output}',
        HERE / 'windows.nsi',
    )
    return output


def linux():
    app = 'steam-recording-studio'
    run(
        sys.executable,
        '-m',
        'PyInstaller',
        '--clean',
        '--noconfirm',
        '--onedir',
        '--name',
        app,
        '--paths',
        ROOT,
        '--distpath',
        BUILD / 'linux',
        '--specpath',
        BUILD,
        '--workpath',
        BUILD / 'work',
        '--add-data',
        f'{PACKAGE}/assets:steam_saver/assets',
        HERE / 'launch.py',
    )
    payload = BUILD / 'linux' / app
    (payload / 'studio.install').touch()
    notices = payload / 'notices'
    shutil.copytree(HERE / 'notices', notices)
    shutil.copyfile(Path(sysconfig.get_path('stdlib')) / 'LICENSE.txt', notices / 'Python.txt')
    pyinstaller = importlib.metadata.distribution('pyinstaller')
    for item in pyinstaller.files:
        if 'licenses' in item.parts:
            shutil.copyfile(pyinstaller.locate_file(item), notices / ('PyInstaller-' + item.name))
    shutil.copyfile(PACKAGE / 'assets/icon.svg', payload / 'icon.svg')
    render_icon(payload / 'icon.png')
    output = DIST / f'{NAME}-linux-x86_64.run'
    with output.open('wb') as stream:
        stream.write((HERE / 'linux.sh').read_bytes())
        with tarfile.open(fileobj=stream, mode='w:gz', compresslevel=5) as archive:

            def anonymous(info):
                info.uid = info.gid = 0
                info.uname = info.gname = ''
                return info

            archive.add(payload, arcname='app', filter=anonymous)
    output.chmod(0o755)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('platform', choices=('windows', 'linux'))
    parser.add_argument('--cache', type=Path, default=BUILD / 'downloads')
    args = parser.parse_args()
    DIST.mkdir(exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    output = windows(args.cache.resolve()) if args.platform == 'windows' else linux()
    print(output)
