"""Edit portrait framing in source coordinates, independently of inspection zoom."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from .edit import portrait_box
from .widgets import tool


class CropPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        canvas = window.video.canvas
        canvas.cropStart.connect(self.begin)
        canvas.cropMove.connect(self.move_frame)
        canvas.cropEnd.connect(window.end_change)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.enabled = QCheckBox('Vertical 9:16')
        self.enabled.setToolTip('Use a portrait canvas for the entire export')
        self.enabled.toggled.connect(self.toggle)
        row.addWidget(self.enabled)
        self.editing = QPushButton('Frame crop')
        self.editing.setCheckable(True)
        self.editing.toggled.connect(self.toggle_edit)
        row.addWidget(self.editing)
        layout.addLayout(row)
        self.options = QWidget()
        layout.addWidget(self.options)
        options = QVBoxLayout(self.options)
        options.setContentsMargins(0, 0, 0, 0)
        self.hint = QLabel('Drag in the video to pan the crop.')
        self.hint.setWordWrap(True)
        self.hint.setObjectName('subtitle')
        options.addWidget(self.hint)
        row = QHBoxLayout()
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(100, 1000)
        self.zoom.setAccessibleName('Crop zoom')
        self.zoom.sliderPressed.connect(self.begin)
        self.zoom.sliderReleased.connect(window.end_change)
        self.zoom.valueChanged.connect(self.change_zoom)
        row.addWidget(self.zoom, 1)
        self.readout = QLabel()
        row.addWidget(self.readout)
        options.addLayout(row)
        self.keys = QWidget()
        options.addWidget(self.keys)
        row = QHBoxLayout(self.keys)
        row.setContentsMargins(0, 0, 0, 0)
        self.previous = tool('left', 'Previous keyframe', lambda: self.navigate(-1))
        self.next = tool('right', 'Next keyframe', lambda: self.navigate(1))
        self.key = QPushButton('Add key')
        self.key.clicked.connect(self.toggle_key)
        for w in self.previous, self.key, self.next:
            row.addWidget(w)
        self.reset = QPushButton()
        self.reset.clicked.connect(self.clear)
        options.addWidget(self.reset)

    def target(self):
        w = self.window
        i = w.scope.currentIndex() - 1
        return w.edit.sections[i] if w.edit and 0 <= i < len(w.edit.sections) else None

    def toggle(self, value):
        w = self.window
        if w.edit:
            with w.changing():
                w.edit.portrait = value
                self.editing.setChecked(value)
                self.changed()

    def toggle_edit(self, value):
        w = self.window
        if value:
            w.player.pause()
            w.preview_mode = None
            clip = self.target()
            if clip and not clip.start <= w.cursor_time() < clip.end:
                w.jump(clip.start)
        self.sync(w.cursor_time())

    def begin(self):
        self.window.player.pause()
        self.window.begin_change()

    def nearby(self, t):
        clip = self.target()
        if clip:
            return next((k for k in clip.keys if abs(k[0] - t) < 0.55 / self.window.fps), None)

    def navigate(self, direction):
        w = self.window
        t = w.cursor_time()
        times = [k[0] for k in self.target().keys if (k[0] - t) * direction > 0.55 / w.fps]
        if times:
            w.jump_highlight(min(times) if direction > 0 else max(times))

    def sync(self, t):
        w = self.window
        edit = w.edit
        canvas = w.video.canvas
        enabled = bool(edit and edit.portrait)
        editing = (
            enabled and self.editing.isChecked() and w.adjust_button.isChecked() and not w.preview_mode
        )
        with QSignalBlocker(self.enabled):
            self.enabled.setChecked(enabled)
        self.editing.setEnabled(enabled)
        self.editing.setText('Done framing' if editing else 'Frame crop')
        self.options.setVisible(bool(editing))
        frame = None
        if enabled:
            clip = self.target() if editing else edit.at(t)
            frame = clip.framing(t, edit.crop) if clip else edit.crop
            if editing:
                inside = not clip or clip.start <= t <= clip.end
                self.hint.setText(
                    (
                        'Drag to pan · Zoom below'
                        if clip
                        else 'Drag to pan · Select a section above to add keyframes.'
                    )
                    if inside
                    else 'Move the playhead inside this section.'
                )
                self.zoom.setEnabled(inside)
                with QSignalBlocker(self.zoom):
                    self.zoom.setValue(round(100 / frame[2]))
                self.readout.setText(f'{1 / frame[2]:.2f}×')
                self.reset.setText('Use global crop' if clip else 'Center and reset crop')
                self.keys.setVisible(bool(clip))
                if clip:
                    self.key.setText(
                        ('Remove' if self.nearby(t) else 'Add') + f' key  ·  {len(clip.keys)}'
                    )
                    self.key.setEnabled(inside)
                    self.previous.setEnabled(any(k[0] < t - 0.55 / w.fps for k in clip.keys))
                    self.next.setEnabled(any(k[0] > t + 0.55 / w.fps for k in clip.keys))
        switch = bool(canvas.crop) != enabled
        if canvas.crop != frame or canvas.edit_crop != editing:
            canvas.crop = frame
            canvas.edit_crop = editing
            if switch:
                w.video.sync()
            canvas.update()

    def changed(self):
        w = self.window
        self.sync(w.cursor_time())
        w.save_timer.start()
        w.settings_changed()

    def set_frame(self, x, y, size, force_key=False):
        w = self.window
        clip = self.target()
        t = w.cursor_time()
        if clip and not clip.start <= t <= clip.end:
            return
        with w.changing():
            width, height = w.recording.video.width, w.recording.video.height
            left, top, bw, bh = portrait_box(width, height, (x, y, size))
            frame = ((left + bw / 2) / width, (top + bh / 2) / height, size)
            if not clip:
                w.edit.crop = frame
            elif clip.keys or force_key:
                key = self.nearby(t)
                if key:
                    clip.keys.remove(key)
                    t = key[0]
                clip.keys.append((t, *frame))
                clip.keys.sort()
            else:
                clip.crop = frame
            self.changed()

    def move_frame(self, dx, dy):
        x, y, size = self.window.video.canvas.crop
        self.set_frame(x + dx, y + dy, size)

    def change_zoom(self, value):
        x, y, _ = self.window.video.canvas.crop
        self.set_frame(x, y, 100 / value)

    def toggle_key(self):
        w = self.window
        key = self.nearby(w.cursor_time())
        if key:
            with w.changing():
                clip = self.target()
                clip.keys.remove(key)
                if not clip.keys:
                    clip.crop = key[1:]
                self.changed()
        else:
            self.set_frame(*w.video.canvas.crop, force_key=True)

    def clear(self):
        with self.window.changing():
            clip = self.target()
            if clip:
                clip.keys.clear()
                clip.crop = None
            else:
                self.window.edit.crop = (0.5, 0.5, 1.0)
            self.changed()
