import sys

from PySide6.QtCore import QMimeData, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QDrag, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .desktop import open_folder, open_video
from .destinations import Destinations
from .webhook import endpoint_for, request


class VideoFile(QWidget):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.setAccessibleName(path.name)
        self.setToolTip(str(path))
        self.setCursor(Qt.OpenHandCursor)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.flags = Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWrapAnywhere
        self.setMinimumHeight(self.heightForWidth(448))

    def heightForWidth(self, width):
        box = QRect(0, 0, max(80, width - 28), 10000)
        return self.fontMetrics().boundingRect(box, self.flags, self.path.name).height() + 28

    def resizeEvent(self, event):
        self.setMinimumHeight(self.heightForWidth(self.width()))

    def paintEvent(self, event):
        from PySide6.QtGui import QColor

        p = QPainter(self)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#1b3946'))
        p.drawRoundedRect(self.rect(), 5, 5)
        p.setPen(QColor('#88ebee'))
        p.drawText(self.rect().adjusted(14, 10, -14, -10), self.flags, self.path.name)

    def mime(self):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(self.path))])
        return data

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            drag = QDrag(self)
            drag.setMimeData(self.mime())
            drag.exec(Qt.CopyAction)


class SettingsDialog(QDialog):
    """Manage saved and session webhooks without contacting a posting service."""

    def header(self, layout):
        self.setWindowTitle('Settings')
        title = QLabel('Discord and Fluxer webhooks')
        title.setObjectName('title')
        layout.addWidget(title)
        layout.addWidget(QLabel('Choose a service and a destination to use after export.'))

    def __init__(self, w):
        super().__init__(w)
        self.setMinimumWidth(440)
        self.resize(520, 310)
        self.busy = False
        self.review = None
        self.toggle = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        self.header(layout)
        self.provider = QComboBox()
        self.provider.addItems(['Discord', 'Fluxer'])
        self.provider.setCurrentText(
            getattr(w, 'last_service', getattr(w, 'config', {}).get('platform', 'Discord'))
        )
        self.options = QWidget()
        panel = QVBoxLayout(self.options)
        panel.setContentsMargins(0, 0, 0, 0)
        if self.toggle:
            layout.addWidget(self.toggle)
            self.options.hide()
            self.toggle.setCheckable(True)
            self.toggle.toggled.connect(self.options.setVisible)
            self.toggle.toggled.connect(self.fit)
        row = QHBoxLayout()
        layout.addWidget(self.options)
        row.addWidget(self.provider)
        self.dest = QComboBox()
        self.dest.setMinimumContentsLength(12)
        self.dest.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.dest.setAccessibleName('Saved destination')
        row.addWidget(self.dest, 1)
        panel.addLayout(row)
        self.url = QLineEdit()
        self.url.setPlaceholderText('Paste HTTPS webhook URL for this session')
        self.url.setEchoMode(QLineEdit.Password)
        if not hasattr(w, 'webhooks'):
            w.webhooks = {}
        if not hasattr(w, 'saved_ids'):
            w.saved_ids = {}
        panel.addWidget(self.url)
        self.host = QLabel()
        self.host.setTextFormat(Qt.PlainText)
        self.host.setWordWrap(True)
        self.url.textChanged.connect(self.update_host)
        self.url.textEdited.connect(
            lambda text: w.webhooks.update({self.provider.currentText(): text.strip()})
        )
        panel.addWidget(self.host)
        row = QHBoxLayout()
        self.save = QPushButton('Save as…')
        self.rename = QPushButton('Rename…')
        self.forget = QPushButton('Forget')
        self.save.clicked.connect(self.name_destination)
        self.rename.clicked.connect(self.name_destination)
        self.forget.clicked.connect(self.remove)
        for control in self.save, self.rename, self.forget:
            row.addWidget(control)
        row.addStretch()
        if self.review:
            row.addWidget(self.review)
        panel.addLayout(row)
        help_label = QLabel(
            'Save as stores the URL in your system keyring. Unsaved URLs last until you quit. '
            'You’ll confirm the file and destination before posting.'
        )
        help_label.setObjectName('subtitle')
        help_label.setWordWrap(True)
        panel.addWidget(help_label)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        layout.addWidget(self.status)
        self.close_button = QPushButton('Done')
        self.close_button.clicked.connect(self.accept)
        self.close_button.setDefault(True)
        layout.addWidget(self.close_button)
        self.store = None
        if hasattr(w, 'state_dir'):
            try:
                self.store = Destinations(w.state_dir)
            except ValueError as error:
                self.status.setText(str(error))
        self.provider.currentTextChanged.connect(self.refresh)
        if not self.review:
            self.provider.currentTextChanged.connect(lambda service: setattr(w, 'last_service', service))
        self.dest.activated.connect(self.select)
        self.refresh()

    def fit(self):
        QTimer.singleShot(0, self.resize_to_contents)

    def resize_to_contents(self):
        if self.isVisible():
            self.resize(
                self.width(),
                self.layout().totalHeightForWidth(self.width())
                if self.layout().hasHeightForWidth()
                else self.sizeHint().height(),
            )

    def refresh(self):
        service = self.provider.currentText()
        self.dest.clear()
        self.dest.addItem('Paste for this session', None)
        if self.store:
            for uid, row in self.store.items.items():
                if row['service'] == service:
                    self.dest.addItem(row['name'], uid)
        self.dest.setCurrentIndex(max(0, self.dest.findData(self.parent().saved_ids.get(service, ''))))
        self.select()

    def select(self):
        uid = self.dest.currentData()
        w = self.parent()
        service = self.provider.currentText()
        self.loaded = None
        self.url.setVisible(not uid)
        self.save.setVisible(not uid and bool(self.store))
        self.forget.setVisible(bool(uid))
        self.rename.setVisible(bool(uid))
        self.dest.setToolTip(self.dest.currentText())
        self.url.setText(w.webhooks.get(service, '') if not uid else '')
        self.update_host()
        if self.review:
            self.review.setEnabled(not uid)
        if uid:

            def loaded(url):
                self.loaded = url
                self.update_host()
                if self.review:
                    self.review.setEnabled(True)
                w.saved_ids[service] = uid

            self.run_action(lambda: self.store.get(uid), loaded)
        else:
            w.saved_ids.pop(service, None)
        self.fit()

    def run_action(self, work, done, message='Accessing keyring…'):
        self.pending(True)
        self.status.setText(message)

        def complete(value):
            self.pending(False)
            self.status.clear()
            done(value)

        def fail(message):
            self.pending(False)
            self.status.setText(message)
            self.fit()

        self.parent().start_job(lambda _: work(), complete, fail)

    def name_destination(self):
        uid = self.dest.currentData()
        service = self.provider.currentText()
        url = self.url.text().strip()
        if not uid:
            try:
                endpoint_for(url, service)
            except ValueError as error:
                self.status.setText(str(error))
                return
        name, ok = QInputDialog.getText(
            self,
            'Rename webhook' if uid else 'Save webhook',
            'Destination name',
            text=self.dest.currentText() if uid else '',
        )
        if ok:

            def done(value):
                self.parent().saved_ids[service] = uid or value
                if not uid:
                    self.parent().webhooks.pop(service, None)
                self.refresh()

            self.run_action(
                lambda: self.store.rename(uid, name) if uid else self.store.add(service, name, url), done
            )

    def remove(self):
        uid = self.dest.currentData()
        if (
            uid
            and QMessageBox.question(
                self,
                'Forget webhook',
                'Remove this saved destination from this computer?',
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.run_action(lambda: self.store.remove(uid), lambda _: self.refresh())

    def update_host(self):
        try:
            host, _ = endpoint_for(self.loaded or self.url.text().strip(), self.provider.currentText())
            self.host.setText('Host: ' + host)
        except ValueError:
            self.host.clear()

    def pending(self, value):
        self.busy = value
        self.options.setEnabled(not value)
        self.close_button.setEnabled(not value)

    def reject(self):
        if not self.busy:
            super().reject()


class ShareDialog(SettingsDialog):
    def __init__(self, w, path):
        self.path = path
        super().__init__(w)

    def header(self, layout):
        self.setWindowTitle('Export complete')
        path = self.path
        self.file = VideoFile(path)
        info = path.stat()
        self.identity = (info.st_size, info.st_mtime_ns, info.st_ino)
        self.size = f'{info.st_size / 1e6:,.2f} MB'
        layout.addWidget(QLabel(f'MP4   /   {self.size}      Drag the file into a chat or copy it.'))
        layout.addWidget(self.file)
        row = QHBoxLayout()
        self.play_button = QPushButton('Play video')
        for button, fn in [
            (QPushButton('Copy file'), self.copy),
            (self.play_button, self.play_video),
            (QPushButton('Open folder'), lambda: open_folder(path.parent)),
        ]:
            button.clicked.connect(fn)
            row.addWidget(button)
        layout.addLayout(row)
        self.toggle = QPushButton('Post to Discord or Fluxer…')
        self.review = QPushButton('Review and post…')
        self.review.setObjectName('primary')
        self.review.clicked.connect(self.check)

    def pending(self, value):
        super().pending(value)
        self.toggle.setEnabled(not value)
        self.play_button.setEnabled(not value)

    def copy(self):
        QApplication.clipboard().setMimeData(self.file.mime())
        self.status.setText('File copied. Paste into a chat that accepts files.')

    def play_video(self):
        path = self.file.path

        def finish(opened):
            if opened:
                self.status.setText('Sent to the default video player.')
            elif not path.is_file():
                self.status.setText('The exported file was moved or deleted.')
            else:
                self.status.setText(
                    'Could not open the video. Use Open folder and choose a player for MP4 files.'
                )
            self.fit()

        if sys.platform.startswith('linux'):
            self.run_action(lambda: open_video(path), finish, 'Opening video…')
        else:
            finish(open_video(path))

    def check(self):
        url = self.loaded or self.url.text().strip()
        w = self.parent()
        service = self.provider.currentText()
        if not self.loaded:
            w.webhooks.pop(service, None)
        self.pending(True)
        self.status.setText('Checking channel…')

        def finish(message):
            self.pending(False)
            self.status.setText(message)

        def confirm(destination):
            w.last_service = service
            if not self.loaded:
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
