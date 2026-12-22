import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from steam_saver.share import ShareDialog
from steam_saver.webhook import request

URL = 'https://discord.com/api/webhooks/123/' + 'example' * 6


class ShareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / 'clip.mp4'
        self.file.write_bytes(b'local video')
        info = self.file.stat()
        self.identity = (info.st_size, info.st_mtime_ns, info.st_ino)

    @patch('steam_saver.webhook.http.client.HTTPSConnection')
    def test_only_discord_no_redirect_or_token_in_errors(self, http):
        for url in (URL.replace('https', 'http'), URL.replace('.com/', '.com.example/'), URL + '?test'):
            with self.assertRaises(ValueError):
                request(url)
        http.assert_not_called()
        http.return_value.getresponse.return_value.status = 307
        with self.assertRaises(ValueError) as error:
            request(URL)
        self.assertNotIn('example', str(error.exception))
        self.assertEqual(http.return_value.request.call_count, 1)

    @patch('steam_saver.webhook.http.client.HTTPSConnection')
    def test_multipart(self, http):
        response = http.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"name":"Clips","channel_id":"321"}'
        sent = []

        def record(method, path, headers, body=None):
            if body:
                sent.append(b''.join(body))
                self.assertEqual(int(headers['Content-Length']), len(sent[-1]))

        http.return_value.request.side_effect = record
        self.assertIn('321', request(URL))
        self.assertEqual(sent, [])
        request(URL, self.file, self.identity)
        self.assertIn(self.file.read_bytes(), sent[0])
        self.assertNotIn(URL.encode(), sent[0])
        flux = URL.replace('discord.com', 'chat.example.org')
        request(flux, self.file, self.identity, service='Fluxer')
        self.assertIn(b'payload_json', sent[-1])
        self.assertEqual(http.call_args.args[0], 'chat.example.org')
        self.file.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            request(URL, self.file, self.identity)

    @patch('steam_saver.share.request', return_value='Test channel')
    def test_confirm_each_send(self, post):
        app = QApplication.instance() or QApplication(['test', '-platform', 'offscreen'])
        w = QWidget()
        w.start_job = lambda fn, ok, error, progress=None: ok(fn(progress))
        dialog = ShareDialog(w, self.file)
        dialog.url.setText(URL)
        self.assertEqual(dialog.file.mime().urls()[0].toLocalFile(), self.file.as_posix())
        with patch.object(QMessageBox, 'exec', return_value=QMessageBox.Cancel):
            dialog.check()
        post.assert_called_once_with(URL, service='Discord')
        with patch.object(QMessageBox, 'exec', return_value=QMessageBox.Yes):
            dialog.check()
        self.assertEqual(post.call_count, 3)
        self.assertEqual(post.call_args.args[1], self.file)
        dialog.close()
        w.close()
        app.processEvents()
