import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox, QWidget

from steam_saver.destinations import Destinations, secret
from steam_saver.share import SettingsDialog, ShareDialog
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

    @patch('steam_saver.share.request')
    def test_configure_before_export(self, post):
        app = QApplication.instance() or QApplication(['test', '-platform', 'offscreen'])
        w = QWidget()
        settings = SettingsDialog(w)
        settings.show()
        app.processEvents()
        self.assertIsNone(settings.review)
        settings.provider.setCurrentText('Fluxer')
        url = URL.replace('discord.com', 'chat.example.org')
        settings.url.insert(url)
        settings.close_button.click()
        share = ShareDialog(w, self.file)
        self.assertEqual(share.provider.currentText(), 'Fluxer')
        self.assertEqual(share.url.text(), url)
        post.assert_not_called()
        w.close()

    @patch('steam_saver.destinations.secret')
    def test_saved_destinations_and_session_paste(self, backend):
        app = QApplication.instance() or QApplication(['test', '-platform', 'offscreen'])
        vault = {}

        def fake(action, uid, value=None):
            if action == 'store':
                vault[uid] = value
            elif action == 'lookup':
                return vault[uid]
            else:
                del vault[uid]

        backend.side_effect = fake
        w = QWidget()
        w.state_dir = self.file.parent
        w.start_job = lambda fn, ok, error, progress=None: ok(fn(progress))
        long_file = self.file.with_name('clip-' + 'W' * 120 + '.mp4')
        long_file.write_bytes(self.file.read_bytes())
        d = ShareDialog(w, long_file)
        d.show()
        d.toggle.click()
        app.processEvents()
        self.assertGreaterEqual(d.file.height(), d.file.heightForWidth(d.file.width()))
        d.url.setText(URL)
        with patch.object(QInputDialog, 'getText', return_value=('Highlights', True)):
            d.save.click()
        self.assertEqual(d.loaded, URL)
        self.assertFalse(d.url.isVisible())
        self.assertEqual(d.dest.currentText(), 'Highlights')
        with patch.object(QInputDialog, 'getText', return_value=('Friends', True)):
            d.rename.click()
        self.assertEqual(d.dest.currentText(), 'Friends')
        d.provider.setCurrentText('Fluxer')
        d.url.setText(URL.replace('discord.com', 'chat.example.org'))
        with patch.object(QInputDialog, 'getText', return_value=('Friends', True)):
            d.save.click()
        self.assertEqual(len(vault), 2)
        d.close()
        w.saved_ids.clear()
        d = ShareDialog(w, self.file)
        self.assertEqual(d.dest.count(), 2)
        d.dest.setCurrentIndex(1)
        d.select()
        self.assertEqual(d.loaded, URL)
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            d.remove()
        self.assertEqual(len(vault), 1)
        d.url.setText(URL)
        d.close()
        data = Destinations(w.state_dir)
        self.assertEqual(len(data.items), 1)
        self.assertNotIn('webhooks/', data.path.read_text())
        self.assertNotIn('example', data.path.read_text())
        w.close()

    @unittest.skipUnless(os.name == 'nt', 'Windows Credential Manager only')
    def test_windows_credential_roundtrip(self):
        from uuid import uuid4

        uid = uuid4().hex
        secret('store', uid, URL)
        try:
            self.assertEqual(secret('lookup', uid), URL)
        finally:
            secret('clear', uid)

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
