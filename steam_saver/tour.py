"""A short, replayable walkthrough of the live editor."""

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class Tour(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.hide()
        self.editor = w = window
        self.setFocusPolicy(Qt.StrongFocus)
        self.steps = [
            (
                (w.refresh, w.library, w.add_folder_button),
                'Choose a recording',
                'Pick a game from the library. If it’s missing, use + to add a recording folder, then refresh. Your original Steam files stay untouched.',
            ),
            (
                (w.video, w.play, w.stretch, w.aspect),
                'Review the footage',
                'Space plays or pauses. Q and E step one frame. Press F for fullscreen. For a different aspect ratio, turn on Stretch. The editor remembers it for this game.',
            ),
            (
                (w.prev_marker, w.next_marker, w.overview, w.timeline),
                'Find a highlight',
                'Click the ruler to seek. Gold diamonds are markers and purple cameras are screenshots. Shift + ← or → jumps between highlights. Scroll to zoom.',
            ),
            (
                (w.in_time, w.out_time, w.add_button, w.keep_button),
                'Pick your first clip',
                'Press I at the start and O at the end. Choose Keep only for your first clip. Mark another range and choose Add section to include it.',
            ),
            (
                (w.tabs, w.cuts_list, w.clip_rate),
                'Arrange your sections',
                'Drag sections in the list to change export order. Middle-click one to zoom to it. Select a section and scroll over its speed to change playback and export.',
            ),
            (
                (w.inspector, w.export_footer),
                'Frame and export',
                'Open Crop to draw a frame or choose a ratio. Color adjusts the picture. Below any tab, use Selection only to limit the export to the cyan range. Hover over Platforms for clip checks.',
            ),
        ]
        self.index = 0
        self.panel = QFrame(self)
        self.panel.setObjectName('tourPanel')
        self.panel.setFixedWidth(368)
        self.panel.setStyleSheet("""
            QFrame#tourPanel { background:#15212e; border:1px solid #53697d; border-radius:10px; }
            QLabel {background: transparent;}
            QLabel#stepCount {color:#72e3ea; font-weight:700; font-size:11px;}
            QLabel#tourBody {color:#d7e3ed; font-size:14px;}
            QPushButton#skip {background:transparent; color:#b5c5d6; border:none;}
            QPushButton#skip:hover {color:white;}
        """)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(21, 17, 21, 19)
        layout.setSpacing(11)
        self.count = QLabel()
        self.count.setObjectName('stepCount')
        layout.addWidget(self.count)
        self.title = QLabel()
        self.title.setObjectName('title')
        layout.addWidget(self.title)
        self.body = QLabel()
        self.body.setObjectName('tourBody')
        self.body.setWordWrap(True)
        layout.addWidget(self.body)
        layout.addSpacing(5)
        buttons = QHBoxLayout()
        self.skip = QPushButton('Skip tour')
        self.skip.setObjectName('skip')
        self.back = QPushButton('Back')
        self.next = QPushButton('Next')
        self.next.setObjectName('primary')
        self.next.setMinimumWidth(84)
        self.skip.clicked.connect(self.finish)
        self.back.clicked.connect(lambda: self.go(self.index - 1))
        self.next.clicked.connect(lambda: self.go(self.index + 1))
        buttons.addWidget(self.skip)
        buttons.addStretch()
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)
        layout.addLayout(buttons)
        self.spot = QRect()
        self.layout_timer = QTimer(self, singleShot=True, interval=0)
        self.layout_timer.timeout.connect(self.place)

    def start(self):
        w = self.editor
        if w.runner or self.isVisible():
            return
        w.leave_fullscreen()
        if w.player.isPlaying():
            w.player.pause()
        w.video.touring = True
        w.video.sync()
        self.old_scroll = w.sidebar.verticalScrollBar().value()
        self.setGeometry(w.rect())
        self.show()
        self.raise_()
        self.go(0)

    def go(self, index):
        if index >= len(self.steps):
            self.finish()
            return
        self.index = max(0, index)
        _, title, text = self.steps[self.index]
        self.count.setText(f'QUICK TOUR     {self.index + 1} / {len(self.steps)}')
        self.title.setText(title)
        self.body.setText(text)
        self.back.setEnabled(self.index > 0)
        self.next.setText('Finish' if self.index == len(self.steps) - 1 else 'Next')
        if self.index == len(self.steps) - 1:
            self.editor.sidebar.verticalScrollBar().setValue(0)
        self.setFocus()
        self.place()

    def place(self):
        if not self.isVisible():
            return
        self.setGeometry(self.editor.rect())
        bounds = QRect()
        for widget in self.steps[self.index][0]:
            if widget.isVisible():
                pos = widget.mapTo(self.editor, QPoint())
                bounds = bounds.united(QRect(pos, widget.size()))
        self.spot = bounds.adjusted(-5, -5, 5, 5).intersected(self.rect().adjusted(3, 3, -3, -3))
        self.panel.adjustSize()
        pw, ph = self.panel.width(), self.panel.height()
        s = self.spot
        x, y = s.center().x() - pw // 2, s.center().y() - ph // 2
        if self.width() - s.right() > pw + 32:
            x = s.right() + 16
        elif s.left() > pw + 32:
            x = s.left() - pw - 16
        elif s.top() > ph + 32:
            y = s.top() - ph - 16
        elif self.height() - s.bottom() > ph + 32:
            y = s.bottom() + 16
        else:
            y = self.height() - ph - 16
        self.panel.move(
            max(14, min(self.width() - pw - 14, x)), max(14, min(self.height() - ph - 14, y))
        )
        self.update()

    def filter_input(self, obj, event):
        kind = event.type()
        if obj is self.editor and kind in (QEvent.Resize, QEvent.LayoutRequest):
            self.layout_timer.start()
        if kind not in (QEvent.KeyPress, QEvent.ShortcutOverride):
            return False
        key = event.key()
        if kind == QEvent.ShortcutOverride:
            event.accept()
        elif key in (Qt.Key_Tab, Qt.Key_Backtab):
            controls = [b for b in (self.next, self.back, self.skip) if b.isEnabled()]
            step = -1 if key == Qt.Key_Backtab or event.modifiers() & Qt.ShiftModifier else 1
            index = controls.index(obj) + step if obj in controls else (0 if step == 1 else -1)
            controls[index % len(controls)].setFocus(Qt.TabFocusReason)
        elif key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and obj in (
            self.next,
            self.skip,
            self.back,
        ):
            obj.click()
        elif key == Qt.Key_Escape:
            self.finish()
        elif key == Qt.Key_Left:
            self.go(self.index - 1)
        elif key in (Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.go(self.index + 1)
        return True

    def finish(self):
        self.hide()
        w = self.editor
        w.video.touring = False
        w.video.sync()
        w.sidebar.verticalScrollBar().setValue(self.old_scroll)
        w.config['tour_seen'] = True
        w.save_settings()
        w.timeline.setFocus()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        path.addRoundedRect(QRectF(self.spot), 7, 7)
        p.fillPath(path, QColor(3, 8, 15, 192))
        p.setPen(QPen(QColor('#69e3ea'), 2))
        p.drawRoundedRect(self.spot, 7, 7)
