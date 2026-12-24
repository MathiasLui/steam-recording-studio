"""Private media setup never executes an unverified download."""

import hashlib
import io
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from steam_saver import runtime


class DownloadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name) / 'tools'
        self.cancel = threading.Event()
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as archive:
            for name in ['ffmpeg', 'ffprobe', 'ffplay']:
                archive.writestr('ffmpeg/binaries/bin/' + runtime.tool_name(name), b'tool')
            archive.writestr('ffmpeg/__init__.py', b'ignored')
            archive.writestr('ffmpeg/binaries/LICENSE', b'notice')
        self.content = data.getvalue()

    def install(self, bad_digest=False):
        digest = hashlib.sha256(self.content).hexdigest()
        info = (
            'https://example.invalid/tools.whl',
            'bogus' if bad_digest else digest,
            len(self.content),
        )
        with (
            patch.dict(runtime.DOWNLOADS, {sys.platform: info}),
            patch.object(runtime, 'tools_dir', return_value=self.dest),
            patch.object(runtime.urllib.request, 'urlopen', return_value=io.BytesIO(self.content)),
            patch.object(runtime, 'check_tools') as check,
        ):
            steps = []
            runtime.install_tools(steps.append, self.cancel)
            return check.called, steps

    def test_installed_tools_follow_app_but_source_uses_user_data(self):
        root = self.dest.parent / 'Custom Studio'
        app = root / 'app'
        app.mkdir(parents=True)
        data = self.dest.parent / 'data'
        with (
            patch.object(sys, 'executable', str(app / 'python.exe')),
            patch.dict(os.environ, LOCALAPPDATA=str(data), XDG_DATA_HOME=str(data)),
        ):
            expected = Path('media-tools/1.1.0')
            self.assertEqual(runtime.tools_dir(), data / 'steam-recording-studio' / expected)
            (app / 'studio.install').touch()
            self.assertEqual(runtime.tools_dir(), root.resolve() / expected)

    def test_selective_extract(self):
        checked, steps = self.install()
        self.assertTrue(checked)
        self.assertEqual(steps, [90, 95, 100])
        self.assertEqual(
            {p.name for p in self.dest.iterdir()},
            {runtime.tool_name('ffmpeg'), runtime.tool_name('ffprobe'), 'LICENSE'},
        )

    def test_cancel_does_not_activate_tools(self):
        self.cancel.set()
        self.assertEqual(self.install(), (False, []))
        self.assertFalse(self.dest.exists())

    def test_wrong_digest_preserves_previous_files(self):
        self.dest.mkdir()
        original = self.dest / runtime.tool_name('ffmpeg')
        original.write_bytes(b'original')
        with self.assertRaisesRegex(RuntimeError, 'verification'):
            self.install(True)
        self.assertEqual(original.read_bytes(), b'original')
