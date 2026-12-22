from copy import deepcopy

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap, QShortcut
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
    QWidget,
)

from .audio import DEFAULT_PADDING, automatic_threshold, columns, review_pauses
from .edit import timecode
from .session import fingerprint
from .widgets import tool


class PauseStrip(QWidget):
    """Show the same source interval for all three listening modes."""

    def __init__(self, peaks):
        super().__init__()
        self.peaks = peaks
        self.pause = None
        self.position = 0
        self.setFixedHeight(34)
        self.setToolTip('Gold is the proposed removal. The white line follows playback.')

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#0c151f'))
        pause = self.pause
        if not pause or not self.width():
            p.end()
            return
        span = pause.right - pause.left

        def x(t):
            return round((t - pause.left) / span * self.width())

        a, b = x(pause.start), x(pause.end)
        p.fillRect(a, 0, b - a, self.height(), QColor('#513f24'))
        mid = self.height() // 2
        for i, v in enumerate(columns(self.peaks, pause.left, span, self.width())):
            if i in (0, a, b):
                p.setPen(QColor('#ffce72' if a <= i < b else '#74d5da'))
            h = max(1, round(1.35 * v))
            p.drawLine(i, mid - h, i, mid + h)
        p.fillRect(max(0, min(self.width() - 2, x(self.position))), 0, 2, self.height(), Qt.white)
        p.end()


class SilenceDialog(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.setWindowTitle('Review silence')
        self.resize(560, min(760, self.screen().availableGeometry().height() - 60))
        self.checking = False
        self.play_mode = None
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        header.addWidget(
            QLabel(f'{w.audio_tracks.currentText()}   ·   Kept footage   ·   Source speed'), 1
        )
        self.undo = tool('undo', 'Undo  ·  Ctrl+Z', lambda: self.history(False))
        self.redo = tool('redo', 'Redo  ·  Ctrl+Shift+Z or Ctrl+Y', lambda: self.history(True))
        header.addWidget(self.undo)
        header.addWidget(self.redo)
        layout.addLayout(header)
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
        self.padding = QDoubleSpinBox()
        self.padding.setToolTip(
            'Keep this much quiet audio before and after the cut. Set to zero for a tight cut.'
        )
        for spin, title, low, high, step, default, suffix in [
            (self.threshold, 'Peak below', -85, -5, 1, -40, ' dB'),
            (self.minimum, 'Minimum silence', 0.1, 120, 0.1, 0.6, ' s'),
            (self.padding, 'Keep on each side', 0, 10, 0.1, DEFAULT_PADDING, ' s'),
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
        self.results.itemDoubleClicked.connect(lambda: self.play('only'))
        layout.addWidget(self.results, 1)
        self.results.setToolTip(
            'Ctrl or Shift selects multiple stretches. Double-click to hear just the pause.'
        )
        self.preview = QLabel('Select a stretch to preview')
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedHeight(122)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.preview.setStyleSheet('background: #090c10')
        layout.addWidget(self.preview)
        self.strip = PauseStrip(w.timeline.peaks)
        layout.addWidget(self.strip)
        self.phase = QLabel()
        self.phase.setObjectName('subtitle')
        self.phase.setWordWrap(True)
        layout.addWidget(self.phase)
        self.only = QPushButton('Play pause only')
        self.only.setToolTip('Play only the gold interval  ·  Space')
        self.only.clicked.connect(lambda: self.play('only'))
        row = QHBoxLayout()
        self.listen = QPushButton('Play with context')
        self.join = QPushButton('Preview cut')
        self.stop_button = QPushButton('Stop')
        self.listen.setToolTip('Play the pause with up to 1.5 seconds on each side')
        self.listen.clicked.connect(lambda: self.play('context'))
        self.join.clicked.connect(lambda: self.play('cut'))
        self.stop_button.clicked.connect(self.stop)
        for control in (self.only, self.listen, self.join, self.stop_button):
            control.setAutoDefault(False)
            control.setEnabled(False)
            row.addWidget(control)
        layout.addLayout(row)
        QShortcut(Qt.Key_Space, self, activated=self.toggle)
        w.video.videoSink().videoFrameChanged.connect(self.render)
        w.player.playbackStateChanged.connect(self.update_stop)
        w.player.positionChanged.connect(self.update_phase)
        self.finished.connect(self.stop)
        row = QHBoxLayout()
        self.selected = QPushButton('Remove selected')
        self.all = QPushButton('Remove all')
        self.selected.clicked.connect(lambda: self.apply(False))
        self.all.clicked.connect(lambda: self.apply(True))
        self.results.itemSelectionChanged.connect(
            lambda: self.selected.setEnabled(bool(self.results.selectedItems()))
        )
        self.feedback = QLabel('Short pauses stay intact. Changes apply immediately. Ctrl+Z to undo.')
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        done = QPushButton('Done')
        done.clicked.connect(self.accept)
        for control in (self.selected, self.all, done):
            control.setAutoDefault(False)
            row.addWidget(control)
        layout.addLayout(row)
        self.debounce = QTimer(self, singleShot=True, interval=180)
        self.debounce.timeout.connect(self.refresh)
        for spin in self.threshold, self.minimum, self.padding:
            spin.valueChanged.connect(self.schedule)
        self.mode.currentIndexChanged.connect(self.choose)
        self.choose()
        self.refresh()
        # Spin boxes and their embedded line edits normally consume Ctrl+Z.
        for widget in [self, *self.findChildren(QWidget)]:
            widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.ShortcutOverride, QEvent.KeyPress):
            ctrl, shift = Qt.ControlModifier, Qt.ShiftModifier
            mods, key = event.modifiers(), event.key()
            if (mods == ctrl and key in (Qt.Key_Z, Qt.Key_Y)) or (
                mods == ctrl | shift and key == Qt.Key_Z
            ):
                event.accept()
                if event.type() == QEvent.KeyPress and not event.isAutoRepeat():
                    self.history(key == Qt.Key_Y or mods == ctrl | shift)
                return True
        return super().eventFilter(obj, event)

    def choose(self):
        value = self.mode.currentData()
        self.form.setRowVisible(self.threshold, value is None)
        if value is not None:
            self.threshold.setValue(self.auto + value)
            self.guide.setText(
                f'Quiet audio below {self.threshold.value():g} dB. Soft speech can qualify. Choose “Only clear pauses” to be more selective.'
            )
        else:
            self.guide.setText(
                'A higher threshold treats louder sounds as silence. Review the results before removing them.'
            )
        self.schedule()

    def schedule(self):
        self.stop()
        self.all.setEnabled(False)
        self.results.clear()
        self.debounce.start()

    def refresh(self, near=None, previous=None):
        self.debounce.stop()
        w = self.parent()
        self.results.clear()
        pauses = list(
            review_pauses(
                w.timeline.peaks,
                self.threshold.value(),
                self.minimum.value(),
                w.edit.duration,
                w.edit.kept(),
                self.padding.value(),
            )
        )
        for pause in pauses:
            start, end = pause.start, pause.end
            item = QListWidgetItem(
                f'{timecode(start, True)}   →   {timecode(end, True)}     {end - start:.2f} s'
            )
            item.setData(Qt.UserRole, pause)
            self.results.addItem(item)
        total = sum(p.end - p.start for p in pauses)
        self.summary.setText(f'{len(pauses)} cuts   ·   {total:.2f} s to remove')
        if not pauses and self.padding.value():
            self.summary.setText(
                f'No cuts   ·   Need more than {2 * self.padding.value():g} s for both sides'
            )
        self.selected.setEnabled(False)
        self.all.setEnabled(bool(pauses))
        self.undo.setEnabled(bool(w.history))
        self.redo.setEnabled(bool(w.future))
        if previous is not None:
            near = next((p.start for p in pauses if (p.start, p.end) not in previous), near)
        if pauses and near is not None:
            self.results.setCurrentRow(
                next((i for i, p in enumerate(pauses) if p.end > near), len(pauses) - 1)
            )
        elif not self.results.currentItem():
            self.jump(None)

    def step(self, delta):
        n = self.results.count()
        if n:
            i = self.results.currentRow()
            self.results.setCurrentRow(((0 if i < 0 and delta < 0 else i) + delta) % n)

    def render(self, frame):
        if self.results.currentItem() and frame.isValid():
            image = frame.toImage().scaled(
                self.preview.size(), Qt.KeepAspectRatio, Qt.FastTransformation
            )
            self.preview.setPixmap(QPixmap.fromImage(image))

    def update_stop(self):
        active = bool(self.parent().preview_mode)
        self.stop_button.setEnabled(active)
        if not active:
            self.play_mode = None
        self.update_phase()

    def update_phase(self):
        p = self.strip.pause
        if not p:
            self.phase.setText('Select a pause to review. Ctrl or Shift selects multiple rows.')
            return
        t = self.parent().cursor_time()
        self.strip.position = t
        self.strip.update()
        if self.play_mode == 'cut':
            label = 'Preview cut · before' if t < p.start else 'Preview cut · after'
        elif not self.play_mode:
            label = 'Gold marks the cut'
        elif t < p.start:
            label = 'Before pause'
        elif t < p.end:
            label = 'Detected pause'
        else:
            label = 'After pause'
        self.phase.setText(
            f'{label}   ·   {p.end - p.start:.2f} s to remove   ·   Playhead {timecode(t, True)}'
        )

    def stop(self):
        w = self.parent()
        if w.preview_mode or w.player.isPlaying():
            w.jump_highlight(w.cursor_time())
        self.update_stop()

    def toggle(self):
        if self.parent().preview_mode:
            self.stop()
        else:
            self.play('only')

    def play(self, mode):
        if not self.strip.pause or self.checking:
            return
        ranges = self.strip.pause.preview(mode)
        if not ranges:
            return
        self.stop()
        self.play_mode = mode
        self.parent().preview_ranges(ranges)
        self.update_stop()

    def jump(self, item):
        self.stop()
        self.strip.pause = pause = item.data(Qt.UserRole) if item else None
        self.only.setEnabled(bool(item))
        self.listen.setEnabled(bool(item))
        self.join.setEnabled(bool(pause and pause.preview('cut')))
        if pause:
            if not self.join.isEnabled():
                self.join.setToolTip('There is no surrounding audio to play here.')
            elif pause.left == pause.start:
                self.join.setToolTip('Only the audio after this pause will remain.')
            elif pause.right == pause.end:
                self.join.setToolTip('Only the audio before this pause will remain.')
            else:
                self.join.setToolTip('Skip the gold interval and hear the join with your padding')
            w = self.parent()
            w.jump_highlight(pause.start)
            self.render(w.video.videoSink().videoFrame())
        else:
            self.preview.setText(
                'Select a stretch to preview' if self.results.count() else 'No pauses to review'
            )
        self.strip.update()
        self.update_phase()

    def history(self, redo):
        w = self.parent()
        if self.checking or not (w.future if redo else w.history):
            return
        self.stop()
        near = self.strip.pause.start if self.strip.pause else w.cursor_time()
        previous = set()
        for i in range(self.results.count()):
            p = self.results.item(i).data(Qt.UserRole)
            previous.add((p.start, p.end))
        if redo:
            w.redo()
        else:
            w.undo()
        self.refresh(near, previous)
        self.feedback.setText('Redid the last edit.' if redo else 'Undid the last edit.')

    def apply(self, all_items):
        if self.checking:
            return
        items = (
            [self.results.item(i) for i in range(self.results.count())]
            if all_items
            else self.results.selectedItems()
        )
        pauses = [i.data(Qt.UserRole) for i in items]
        cuts = sorted((p.start, p.end) for p in pauses)
        if not cuts:
            return
        self.stop()
        w = self.parent()
        playlist = w.playlist
        snapshot = deepcopy(w.edit)
        self.checking = True
        self.feedback.setText('Checking the source recording…')
        self.setEnabled(False)

        def verified(stamp):
            self.checking = False
            self.setEnabled(True)
            if playlist is not w.playlist or stamp != w.stamp or snapshot != w.edit:
                self.feedback.setText(
                    'Footage or edits changed. Close this window and refresh the library.'
                )
                return
            with w.changing():
                w.edit.remove_ranges(cuts)
                w.focus_section(-1)
            self.refresh(cuts[0][0])
            total = sum(b - a for a, b in cuts)
            self.feedback.setText(f'Removed {total:.2f} s. Press Ctrl+Z to restore.')

        w.start_job(lambda _: fingerprint(playlist.recording), verified, lambda _: verified(None))

    def done(self, result):
        if not self.checking:
            super().done(result)
