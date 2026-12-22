from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QDrag
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from .desktop import open_folder
from .webhook import endpoint_for, request


class VideoFile(QLabel):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.setTextFormat(Qt.PlainText)
        self.setText(path.name)
        self.setWordWrap(True)
        self.setToolTip(str(path))
        self.setStyleSheet('background:#1b3946; color:#88ebee; padding:16px; border-radius:5px')
        self.setCursor(Qt.OpenHandCursor)

    def mime(self):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(self.path))])
        return data

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            drag = QDrag(self)
            drag.setMimeData(self.mime())
            drag.exec(Qt.CopyAction)


class ShareDialog(QDialog):
    def __init__(self, w, path):
        super().__init__(w)
        self.setWindowTitle('Export complete')
        self.resize(500, 310)
        self.file = VideoFile(path)
        self.busy = False
        info = path.stat()
        self.identity = (info.st_size, info.st_mtime_ns, info.st_ino)
        self.size = f'{info.st_size / 1e6:,.2f} MB'
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f'MP4   /   {self.size}      Drag the file into a chat or copy it.'))
        layout.addWidget(self.file)
        row = QHBoxLayout()
        for title, fn in [
            ('Copy file', self.copy),
            ('Play video', lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))),
            ('Open folder', lambda: open_folder(path.parent)),
        ]:
            button = QPushButton(title)
            button.clicked.connect(fn)
            row.addWidget(button)
        layout.addLayout(row)
        toggle = QPushButton('Post to Discord or Fluxer…')
        self.provider = QComboBox()
        self.provider.addItems(['Discord', 'Fluxer'])
        self.provider.setCurrentText(
            getattr(w, 'last_service', getattr(w, 'config', {}).get('platform', 'Discord'))
        )
        layout.addWidget(toggle)
        layout.addWidget(self.provider)
        toggle.setCheckable(True)
        self.help = QLabel(
            'Review contacts the webhook server. Check the host before continuing. Posting requires confirmation and is subject to channel limits.'
        )
        self.help.setWordWrap(True)
        layout.addWidget(self.help)
        self.url = QLineEdit()
        self.url.setPlaceholderText('HTTPS webhook URL · this session only')
        self.url.setEchoMode(QLineEdit.Password)
        if not hasattr(w, 'webhooks'):
            w.webhooks = {}
        self.provider.currentTextChanged.connect(
            lambda service: self.url.setText(w.webhooks.get(service, ''))
        )
        self.url.setText(w.webhooks.get(self.provider.currentText(), ''))
        self.host = QLabel()
        self.host.setTextFormat(Qt.PlainText)
        self.host.setWordWrap(True)
        self.url.textChanged.connect(self.update_host)
        self.update_host()
        layout.addWidget(self.host)
        self.review = QPushButton('Review…')
        self.review.clicked.connect(self.check)
        row = QHBoxLayout()
        row.addWidget(self.url, 1)
        row.addWidget(self.review)
        layout.addLayout(row)
        for widget in self.provider, self.help, self.host, self.url, self.review:
            widget.hide()
            toggle.toggled.connect(widget.setVisible)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.close_button = QPushButton('Done')
        self.close_button.clicked.connect(self.accept)
        self.close_button.setDefault(True)
        layout.addWidget(self.close_button)

    def update_host(self):
        try:
            host, _ = endpoint_for(self.url.text().strip(), self.provider.currentText())
            self.host.setText('Host  ·  ' + host)
        except ValueError:
            self.host.clear()

    def copy(self):
        QApplication.clipboard().setMimeData(self.file.mime())
        self.status.setText('File copied. Paste into a chat that accepts files.')

    def pending(self, value):
        self.busy = value
        for widget in self.provider, self.review, self.url, self.close_button:
            widget.setEnabled(not value)

    def reject(self):
        if not self.busy:
            super().reject()

    def check(self):
        url = self.url.text().strip()
        w = self.parent()
        service = self.provider.currentText()
        w.webhooks.pop(service, None)
        self.pending(True)
        self.status.setText('Checking channel…')

        def finish(message):
            self.pending(False)
            self.status.setText(message)

        def confirm(destination):
            w.last_service = service
            w.webhooks[service] = url
            box = QMessageBox(self)
            box.setWindowTitle(f'Confirm {service} upload')
            box.setTextFormat(Qt.PlainText)
            box.setText(f'Post {self.file.path.name} ({self.size}) to {service}?')
            box.setInformativeText(destination)
            box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
            box.setDefaultButton(QMessageBox.Cancel)
            if box.exec() != QMessageBox.Yes:
                finish('Upload cancelled.')
                return
            self.status.setText('Posting…')
            w.start_job(
                lambda progress: request(url, self.file.path, self.identity, progress, service=service),
                lambda _: finish(f'Posted to {service}.'),
                finish,
                lambda ratio: self.status.setText(f'Posting… {ratio:.0%}'),
            )

        w.start_job(lambda _: request(url, service=service), confirm, finish)
