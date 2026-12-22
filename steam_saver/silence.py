from PySide6.QtCore import Qt, QTimer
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
    QVBoxLayout,
)

from .audio import automatic_threshold, silence
from .edit import timecode
from .widgets import tool


class SilenceDialog(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.setWindowTitle('Review silence')
        self.resize(490, 510)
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
        layout.addWidget(self.results)
        layout.addWidget(QLabel('Select to jump. Ctrl or Shift selects multiple stretches.'))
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

    def jump(self, item):
        if item:
            self.parent().jump_highlight(item.data(Qt.UserRole)[0])

    def apply(self, all_items):
        items = (
            [self.results.item(i) for i in range(self.results.count())]
            if all_items
            else self.results.selectedItems()
        )
        self.cuts = [i.data(Qt.UserRole) for i in items]
        self.accept()
