from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from .audio import automatic_threshold, silence
from .edit import timecode
from .widgets import tool


class SilenceDialog(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.setWindowTitle('Review silence')
        self.resize(510, min(690, self.screen().availableGeometry().height() - 70))
        self.cuts = []
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f'{w.audio_tracks.currentText()}   ·   Only kept footage is shown'))
        form = self.form = QFormLayout()
        self.mode = QComboBox()
        for title, offset in [
            ('Only clear pauses', -9),
            ('Balanced · automatic', 0),
            ('Include quieter sounds', 7),
            ('Manual threshold', None),
        ]:
            self.mode.addItem(title, offset)
        self.mode.setCurrentIndex(1)
        self.auto = automatic_threshold(w.timeline.peaks, w.edit.kept())
        form.addRow('Detect', self.mode)
        self.threshold, self.minimum = QDoubleSpinBox(), QDoubleSpinBox()
        for spin, title, low, high, step, default, suffix in [
            (self.threshold, 'Peak below', -85, -5, 1, -40, ' dB'),
            (self.minimum, 'Minimum silence', 0.1, 120, 0.1, 0.6, ' s'),
        ]:
            spin.setRange(low, high)
            spin.setDecimals(1)
            spin.setSingleStep(step)
            spin.setValue(default)
            spin.setSuffix(suffix)
            form.addRow(title, spin)
        layout.addLayout(form)
        self.guide = QLabel()
        self.guide.setWordWrap(True)
        self.guide.setObjectName('subtitle')
        layout.addWidget(self.guide)
        row = QHBoxLayout()
        self.summary = QLabel()
        row.addWidget(self.summary, 1)
        row.addWidget(tool('previous', 'Previous silence', lambda: self.step(-1)))
        row.addWidget(tool('next', 'Next silence', lambda: self.step(1)))
        layout.addLayout(row)
        self.results = QListWidget()
        self.results.setSelectionMode(QListWidget.ExtendedSelection)
        self.results.currentItemChanged.connect(self.jump)
        self.results.itemDoubleClicked.connect(lambda: self.play(False))
        layout.addWidget(self.results, 1)
        layout.addWidget(
            QLabel('Ctrl or Shift selects multiple stretches. Preview plays the current row.')
        )
        self.preview = QLabel('Select a stretch to preview')
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedHeight(148)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.preview.setStyleSheet('background: #090c10')
        layout.addWidget(self.preview)
        row = QHBoxLayout()
        self.listen = QPushButton('Play with context')
        self.join = QPushButton('Preview cut')
        self.stop_button = QPushButton('Stop')
        self.listen.setToolTip('Play the pause with up to 1.5 seconds on each side  ·  Space')
        self.join.setToolTip('Skip this pause to hear the join without changing your edit')
        self.listen.clicked.connect(lambda: self.play(False))
        self.join.clicked.connect(lambda: self.play(True))
        self.stop_button.clicked.connect(self.stop)
        for control in (self.listen, self.join, self.stop_button):
            control.setAutoDefault(False)
            control.setEnabled(False)
            row.addWidget(control)
        layout.addLayout(row)
        QShortcut(Qt.Key_Space, self, activated=self.toggle)
        w.video.videoSink().videoFrameChanged.connect(self.render)
        w.player.playbackStateChanged.connect(self.update_stop)
        self.finished.connect(self.stop)
        row = QHBoxLayout()
        self.selected = QPushButton('Remove selected')
        self.all = QPushButton('Remove all')
        self.selected.clicked.connect(lambda: self.apply(False))
        self.all.clicked.connect(lambda: self.apply(True))
        self.results.itemSelectionChanged.connect(
            lambda: self.selected.setEnabled(bool(self.results.selectedItems()))
        )
        cancel = QPushButton('Cancel')
        cancel.clicked.connect(self.reject)
        for control in (cancel, self.all, self.selected):
            control.setAutoDefault(False)
            row.addWidget(control)
        layout.addLayout(row)
        self.debounce = QTimer(self, singleShot=True, interval=180)
        self.debounce.timeout.connect(self.refresh)
        for spin in self.threshold, self.minimum:
            spin.valueChanged.connect(self.schedule)
        self.mode.currentIndexChanged.connect(self.choose)
        self.choose()
        self.debounce.stop()
        self.refresh()

    def choose(self):
        value = self.mode.currentData()
        self.form.setRowVisible(self.threshold, value is None)
        if value is not None:
            self.threshold.setValue(self.auto + value)
            self.guide.setText(
                'Adjusted to the volume of your kept clips. Choose “Only clear pauses” to protect soft sounds.'
            )
        else:
            self.guide.setText(
                'A higher threshold treats louder sounds as silence. Review the results before removing them.'
            )
        self.schedule()

    def schedule(self):
        self.all.setEnabled(False)
        self.results.clear()
        self.debounce.start()

    def refresh(self):
        w = self.parent()
        self.results.clear()
        total = 0
        kept = sorted(w.edit.kept())
        index = 0
        for a, b in silence(
            w.timeline.peaks, self.threshold.value(), self.minimum.value(), w.edit.duration
        ):
            while index < len(kept) and kept[index][1] <= a:
                index += 1
            j = index
            while j < len(kept) and kept[j][0] < b:
                start, end = max(a, kept[j][0]), min(b, kept[j][1])
                total += end - start
                item = QListWidgetItem(
                    f'{timecode(start, True)}   →   {timecode(end, True)}     {end - start:.2f} s'
                )
                item.setData(Qt.UserRole, (start, end))
                item.setData(Qt.UserRole + 1, kept[j])
                self.results.addItem(item)
                j += 1
        self.summary.setText(f'{self.results.count()} stretches   ·   {total:.2f} s of source audio')
        self.selected.setEnabled(False)
        self.all.setEnabled(bool(self.results.count()))

    def step(self, delta):
        n = self.results.count()
        if n:
            i = self.results.currentRow()
            self.results.setCurrentRow(((0 if i < 0 and delta < 0 else i) + delta) % n)

    def ranges(self, skip):
        item = self.results.currentItem()
        if not item:
            return []
        a, b = item.data(Qt.UserRole)
        start, end = item.data(Qt.UserRole + 1)
        left, right = max(start, a - 1.5), min(end, b + 1.5)
        if skip:
            return [(x, y) for x, y in [(left, a), (b, right)] if y - x >= 0.05]
        return [(left, right)]

    def render(self, frame):
        if self.results.currentItem() and frame.isValid():
            image = frame.toImage().scaled(
                self.preview.size(), Qt.KeepAspectRatio, Qt.FastTransformation
            )
            self.preview.setPixmap(QPixmap.fromImage(image))

    def update_stop(self):
        self.stop_button.setEnabled(bool(self.parent().preview_mode))

    def stop(self):
        w = self.parent()
        if w.preview_mode or w.player.isPlaying():
            w.jump_highlight(w.cursor_time())
        self.update_stop()

    def toggle(self):
        if self.parent().preview_mode:
            self.stop()
        else:
            self.play(False)

    def play(self, skip):
        self.parent().preview_ranges(self.ranges(skip))
        self.update_stop()

    def jump(self, item):
        self.stop()
        self.listen.setEnabled(bool(item))
        self.join.setEnabled(bool(self.ranges(True)))
        if item:
            w = self.parent()
            w.jump_highlight(item.data(Qt.UserRole)[0])
            self.render(w.video.videoSink().videoFrame())
        else:
            self.preview.setText('Select a stretch to preview')

    def apply(self, all_items):
        items = (
            [self.results.item(i) for i in range(self.results.count())]
            if all_items
            else self.results.selectedItems()
        )
        self.cuts = [i.data(Qt.UserRole) for i in items]
        self.accept()
