"""Release integration tests use only disposable, local repositories and installer paths."""

import os
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('git') and sys.platform.startswith('linux'), 'Linux Git runner')
class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name) / 'checkout'
        self.work.mkdir()
        self.git('init', '-b', 'main')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.org')
        self.git('config', 'commit.gpgSign', 'false')
        self.git('config', 'tag.gpgSign', 'false')
        self.git('init', '--bare', '../remote.git')
        self.git('remote', 'add', 'origin', '../remote.git')
        for path in ('release.sh', 'release.ps1', 'packaging/publish.py'):
            (self.work / path).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / path, self.work / path)
        (self.work / 'steam_saver').mkdir()
        (self.work / 'steam_saver/__init__.py').write_text("__version__ = '0.10.0'\n")
        self.notes = self.work / 'docs/releases'
        self.notes.mkdir(parents=True)
        self.draft = self.notes / 'next.md'
        self.draft.write_text('## Features\n\n- A new feature\n\n## Bug fixes\n\n- A fix\n')
        self.git('add', '.')
        self.git('commit', '-m', 'Initial')
        self.git('tag', 'v0.9.9')
        self.git('tag', 'v0.10.0')
        self.git('push', '--tags', 'origin', 'main')

    def git(self, *args):
        return subprocess.run(
            ['git', *args], cwd=self.work, check=True, capture_output=True, text=True
        ).stdout.strip()

    def command(self, *args, ok=True):
        result = subprocess.run(
            ['bash', 'release.sh', *args], cwd=self.work, capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def test_release(self):
        start = self.git('rev-parse', 'HEAD')
        body = self.draft.read_text()
        self.assertIn('v0.11.0', self.command('minor'))
        self.assertEqual(start, self.git('rev-parse', 'HEAD'))
        self.assertEqual(self.git('status', '--porcelain'), '')
        self.command('0.11.0', '--publish')
        self.command('--check-tag', 'v0.11.0')
        self.command('--check-tag', 'v0.10.0', ok=False)
        self.assertEqual((self.notes / 'v0.11.0.md').read_text(), body)
        self.assertNotIn('A fix', self.draft.read_text())
        self.assertEqual(self.git('status', '--porcelain'), '')
        for ref in ('refs/heads/main', 'refs/tags/v0.11.0'):
            self.assertEqual(
                self.git('ls-remote', 'origin', ref).split()[0], self.git('rev-parse', 'HEAD')
            )
        self.command('minor', '--publish', ok=False)  # empty draft

    def test_draft_for_specific_version(self):
        self.draft.write_text('<!-- Release v0.11.0 -->\n\n' + self.draft.read_text())
        self.git('commit', '-am', 'Reserve notes for v0.11.0')
        self.command('patch', '--publish', ok=False)
        self.command('major', ok=False)
        self.command('minor', '--publish')
        self.command('--check-tag', 'v0.11.0')

    def test_rejections(self):
        start = self.git('rev-parse', 'HEAD')
        for bad in ('0.9.0', '0.10.0', '1.2.3', 'v0.10.01', 'v0.11', '0.11.0-rc', '0.10.2'):
            self.command(bad, '--publish', ok=False)
        self.git('tag', 'v0.10.1')
        self.command('patch', '--publish', ok=False)
        self.git('switch', '-c', 'test')
        self.command('minor', '--publish', ok=False)
        self.git('switch', 'main')
        self.draft.write_text('## Features\n- No fixes heading\n')
        self.command('minor', '--publish', ok=False)
        self.assertEqual(start, self.git('rev-parse', 'HEAD'))
        self.git('commit', '-am', 'Incomplete notes')
        self.command('minor', '--publish', ok=False)

    def test_retry_after_atomic_push_rejected(self):
        hook = self.work.parent / 'remote.git/hooks/update'
        hook.write_text('#!/bin/sh\n[ "$1" != "refs/tags/v0.10.1" ]\n')
        hook.chmod(0o755)
        previous = self.git('rev-parse', 'HEAD')
        self.command('patch', '--publish', ok=False)
        prepared = self.git('rev-parse', 'HEAD')
        self.assertNotEqual(previous, prepared)
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/main').split()[0], previous)
        self.assertFalse(self.git('tag', '-l', 'v0.10.1'))
        hook.unlink()
        self.command('patch', '--publish')
        self.assertEqual(self.git('rev-parse', 'v0.10.1'), prepared)


@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux installer only')
class InstallerTests(unittest.TestCase):
    def test_launcher_upgrade(self):
        name = 'steam-recording-studio'
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / 'User data'
            app = root / 'app'
            app.mkdir()
            (app / name).write_text('#!/bin/sh\nexit 0\n')
            (app / name).chmod(0o755)
            shutil.copyfile(ROOT / 'steam_saver/assets/icon.svg', app / 'icon.svg')
            runpy.run_path(str(ROOT / 'packaging/build.py'))['render_icon'](app / 'icon.png')
            script = root / 'installer.run'
            with script.open('wb') as stream:
                stream.write((ROOT / 'packaging/linux.sh').read_bytes())
                with tarfile.open(fileobj=stream, mode='w:gz') as archive:
                    archive.add(app, arcname='app')

            def install(*args):
                subprocess.run(
                    ['bash', script, *args],
                    check=True,
                    capture_output=True,
                    env=dict(os.environ, XDG_DATA_HOME=str(data)),
                )

            install()
            desktop = data / f'applications/{name}.desktop'
            icon = data / name / 'app/icon.png'
            named = data / f'icons/hicolor/256x256/apps/{name}.png'
            desktop.write_text('Icon=old')
            named.unlink()
            install()
            if shutil.which('desktop-file-validate'):
                subprocess.run(['desktop-file-validate', desktop], check=True)
            self.assertIn(f'Icon={icon}\n', desktop.read_text())
            self.assertEqual(icon.read_bytes(), named.read_bytes())
            self.assertEqual(icon.read_bytes()[:4], b'\x89PNG')
            install('--uninstall')
            self.assertFalse(any(path.exists() for path in (desktop, named, icon)))
