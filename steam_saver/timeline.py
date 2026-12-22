"""Separate lanes keep scrubbing, draft selection and output editing unambiguous."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPolygonF
from PySide6.QtWidgets import QWidget

from .edit import timecode

CYAN = '#61dce7'
GREEN = '#70e0b2'
GOLD = '#ffc66a'
PURPLE = '#ce9aff'
GRIP = 14
DRAFT = 78
OUTPUT = 117
HEIGHT = 32


class Timeline(QWidget):
    rename = Signal(int)
    menu = Signal(int, object)
    seek = Signal(float)
    markerClicked = Signal(float)
    hint = Signal(str)
    selectionChanged = Signal(float, float)
    sectionChanged = Signal(int, float, float)
    sectionSelected = Signal(int)
    viewChanged = Signal()
    preview = Signal(float, int)
    previewEnded = Signal()
    editStarted = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedHeight(157)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.duration = 1.0
        self.selection = (0, 1)
        self.sections = []
        self.names = []
        self.active = -1
        self.markers = []
        self.position = 0
        self.zoom = 1
        self.offset = 0
        self.drag = None
        self.frame = 1 / 60

    @property
    def span(self):
        return self.duration / self.zoom

    def x(self, t):
        return 18 + (t - self.offset) / self.span * max(1, self.width() - 36)

    def time(self, x):
        return min(self.duration, max(0, self.offset + (x - 18) / max(1, self.width() - 36) * self.span))

    def set_zoom(self, zoom, anchor=None):
        anchor = self.position if anchor is None else anchor
        fraction = max(0, min(1, (anchor - self.offset) / self.span))
        if anchor == self.position and (fraction < 0.1 or fraction > 0.9):
            fraction = 0.5
        self.zoom = min(max(200, self.duration / 2), max(1, zoom))
        self.offset = max(0, min(self.duration - self.span, anchor - fraction * self.span))
        self.viewChanged.emit()
        self.update()

    def reveal(self, t):
        if not self.offset <= t <= self.offset + self.span:
            self.offset = max(0, min(self.duration - self.span, t - self.span / 2))
            self.viewChanged.emit()
            self.update()

    def grips(self, p, a, b, y, color):
        # The inner edge is the timestamp. All six dots sit outside the range.
        for x in (self.x(a) - GRIP, self.x(b)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(x, y, GRIP, HEIGHT), 3, 3)
            p.setBrush(QColor('#15303a'))
            for dx in (5, 9):
                for dy in (11, 16, 21):
                    p.drawEllipse(QPointF(x + dx, y + dy), 1.3, 1.3)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor('#0d141e'))
        width = self.width() - 36
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        desired = self.span / max(2, width / 106)
        candidates = [0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600]
        step = next((s for s in candidates if s >= desired), 3600)
        t = math.ceil(self.offset / step) * step
        p.save()
        p.setClipRect(QRectF(18, 0, width, self.height()))
        p.fillRect(18, 47, width, 24, QColor('#223445'))
        p.fillRect(18, DRAFT, width, HEIGHT, QColor('#15232f'))
        p.fillRect(18, OUTPUT, width, HEIGHT, QBrush(QColor('#334050'), Qt.BDiagPattern))
        while t <= self.offset + self.span:
            x = self.x(t)
            p.setPen(QColor('#a0afc3'))
            if x < self.width() - 75:
                p.drawText(QPointF(x + 2, 15), timecode(t, step < 1))
            p.setPen(QColor('#405466'))
            p.drawLine(QPointF(x, 47), QPointF(x, 71))
            for i in range(1, 5):
                tick = self.x(t + step * i / 5)
                p.drawLine(QPointF(tick, 47), QPointF(tick, 54))
            t += step
        p.setPen(QColor('#b6cada'))
        p.drawText(QRectF(18, 48, width, 23), Qt.AlignCenter, 'SCRUB')
        for i, (a, b) in enumerate(self.sections):
            x = self.x(a)
            size = max(2, self.x(b) - x)
            rect = QRectF(x, OUTPUT, size, HEIGHT)
            p.fillRect(rect, QColor('#267963' if i == self.active else '#1c574e'))
            p.fillRect(QRectF(x, OUTPUT, size, 2), QColor(GREEN))
            p.fillRect(QRectF(x, OUTPUT, 1, HEIGHT), QColor('#0d141e'))
            if size > 40:
                p.setPen(QColor('#cef6e7'))
                title = self.names[i] if i < len(self.names) else f'{i + 1:02}'
                p.drawText(
                    rect.adjusted(8, 0, -3, 0),
                    Qt.AlignVCenter,
                    p.fontMetrics().elidedText(title, Qt.ElideRight, int(size) - 12),
                )
        a, b = self.selection
        x, size = self.x(a), self.x(b) - self.x(a)
        p.fillRect(QRectF(x, DRAFT, size, HEIGHT), QColor('#1d4e5e'))
        for y in (DRAFT, DRAFT + HEIGHT - 2):
            p.fillRect(QRectF(x, y, size, 2), QColor(CYAN))
        if size > 95:
            p.setPen(QColor('#a9f4f7'))
            p.drawText(QRectF(x, DRAFT, size, HEIGHT), Qt.AlignCenter, 'SELECTION')
        p.restore()
        self.grips(p, a, b, DRAFT, CYAN)
        if 0 <= self.active < len(self.sections):
            self.grips(p, *self.sections[self.active], OUTPUT, GREEN)
        for t, kind, _ in self.markers:
            x = self.x(t)
            if not 16 <= x <= self.width() - 16:
                continue
            p.setPen(Qt.NoPen)
            if kind == 'Screenshot':
                p.setBrush(QColor(PURPLE))
                p.drawRoundedRect(QRectF(x - 6, 34, 12, 9), 2, 2)
                p.drawRect(QRectF(x - 3, 32, 6, 3))
                p.setBrush(QColor('#171f2d'))
                p.drawEllipse(QPointF(x, 38), 2.4, 2.4)
            else:
                p.setBrush(QColor(GOLD))
                p.drawPolygon(
                    QPolygonF(
                        [QPointF(x + dx, 25 + dy) for dx, dy in [(0, -6), (6, 0), (0, 6), (-6, 0)]]
                    )
                )
        x = self.x(self.position)
        if 17 <= x <= self.width() - 17:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#f6f9ff'))
            p.drawPolygon(QPolygonF([QPointF(x - 6, 47), QPointF(x + 6, 47), QPointF(x, 55)]))
            p.fillRect(QRectF(x - 1, 48, 2, 105), QColor('#f6f9ff'))

    def marker_at(self, x, y):
        if 18 <= y < 46:
            nearby = [
                m
                for m in self.markers
                if abs(self.x(m[0]) - x) <= 7 and (m[1] == 'Screenshot') == (y >= 32)
            ]
            return min(nearby, key=lambda m: abs(self.x(m[0]) - x), default=None)

    def hit(self, x, y):
        if DRAFT <= y <= DRAFT + HEIGHT:
            idx, (a, b) = -1, self.selection
        elif OUTPUT <= y <= OUTPUT + HEIGHT:
            idx = self.active
            if 0 <= idx < len(self.sections):
                a, b = self.sections[idx]
            else:
                a = b = -math.inf
            if not self.x(a) - GRIP <= x <= self.x(b) + GRIP:
                for i, (start, end) in enumerate(self.sections):
                    if self.x(start) - 1 <= x <= max(self.x(start) + 2, self.x(end)):
                        return 'move', i
                return 'seek', -1
        else:
            return 'seek', -1
        if self.x(a) - GRIP <= x <= self.x(a):
            return 'start', idx
        if self.x(b) <= x <= self.x(b) + GRIP:
            return 'end', idx
        if self.x(a) < x < self.x(b):
            return 'move', idx
        return 'seek', -1

    def mouseDoubleClickEvent(self, event):
        x, y = event.position().toTuple()
        _action, i = self.hit(x, y)
        if event.button() == Qt.LeftButton and i >= 0:
            self.rename.emit(i)
        else:
            self.mousePressEvent(event)

    def mousePressEvent(self, event):
        button = event.button()
        if self.drag:
            return
        x, y = event.position().toTuple()
        self.last_x = x
        if button == Qt.MiddleButton:
            self.drag = 'pan'
            self.setCursor(Qt.ClosedHandCursor)
            return
        action, index = self.hit(x, y)
        if button == Qt.RightButton:
            if index >= 0:
                self.menu.emit(index, event.globalPosition().toPoint())
            return
        if (
            button == Qt.LeftButton
            and event.modifiers() & Qt.ShiftModifier
            and action not in ('start', 'end')
        ):
            self.editStarted.emit()
            self.drag, self.index = 'select', -1
            self.anchor = self.time(x)
            self.original = self.selection
            self.delta = 0
        elif action != 'seek' and button == Qt.LeftButton:
            self.editStarted.emit()
            self.drag, self.index = action, index
            self.delta = 0
            self.original = self.working = self.selection if index < 0 else self.sections[index]
            self.low, self.high = 0, self.duration
            if index >= 0:
                a, b = self.original
                self.low = max((y for x, y in self.sections if y <= a), default=0)
                self.high = min((x for x, y in self.sections if x >= b), default=self.duration)
                self.sectionSelected.emit(index)
            self.setCursor(Qt.ClosedHandCursor)
            self.show_preview()
        elif button == Qt.LeftButton:
            marker = self.marker_at(x, y)
            self.drag = 'seek'
            if marker:
                self.markerClicked.emit(marker[0])
            else:
                self.seek.emit(self.time(x))
        self.setToolTip('')
        self.update()

    def show_preview(self):
        if self.drag in ('start', 'end'):
            a, b = self.selection
            t = a if self.drag == 'start' else max(a, b - self.frame)
            self.preview.emit(t, round(self.x(a if self.drag == 'start' else b)))

    def mouseMoveEvent(self, event):
        x, y = event.position().toTuple()
        if not self.drag:
            action, _ = self.hit(x, y)
            marker = self.marker_at(x, y)
            self.setCursor(
                Qt.PointingHandCursor
                if marker
                else Qt.OpenHandCursor
                if action != 'seek'
                else Qt.CrossCursor
            )
            if marker:
                t, kind, name = marker
                self.setToolTip(f'{kind}  {timecode(t, True)}' + (f' · {name}' if name != kind else ''))
            else:
                self.setToolTip(
                    timecode(self.time(x), True)
                    + '\n'
                    + (
                        'Drag to move or resize · Shift for fine control'
                        if action != 'seek'
                        else 'Drag to scrub · Shift+drag to select · Wheel to zoom'
                    )
                )
            return
        if self.drag == 'pan':
            step = self.span / max(1, self.width() - 36)
            self.offset = max(0, min(self.duration - self.span, self.offset - (x - self.last_x) * step))
            self.last_x = x
            self.viewChanged.emit()
            self.update()
            return
        if self.drag == 'seek':
            self.seek.emit(self.time(x))
            return
        step = self.span / max(1, self.width() - 36)
        if event.modifiers() & Qt.ShiftModifier:
            step = min(step / 10, self.frame)
        self.delta += (x - self.last_x) * step
        self.last_x = x
        a, b = self.original
        minimum = min(self.frame, b - a)
        if self.drag == 'start':
            a = max(self.low, min(b - minimum, a + self.delta))
        elif self.drag == 'end':
            b = min(self.high, max(a + minimum, b + self.delta))
        elif self.drag == 'move':
            delta = max(self.low - a, min(self.high - b, self.delta))
            a, b = a + delta, b + delta
        else:
            a, b = sorted((self.anchor, self.time(x)))
            if b - a < 0.001:
                return
        self.working = a, b
        if self.index >= 0:
            self.sections[self.index] = self.working
        self.selectionChanged.emit(a, b)
        self.show_preview()
        self.update()

    def mouseReleaseEvent(self, event):
        if not self.drag:
            return
        button = Qt.MiddleButton if self.drag == 'pan' else Qt.LeftButton
        if event.button() == button:
            self.finish_drag()

    def finish_drag(self):
        if (
            self.drag not in ('select', 'seek', 'pan')
            and self.index >= 0
            and self.original != self.working
        ):
            self.sectionChanged.emit(self.index, *self.working)
        self.drag = None
        self.previewEnded.emit()
        self.unsetCursor()
        self.update()

    def wheelEvent(self, event):
        if self.drag:
            return
        if event.modifiers() & Qt.ShiftModifier:
            self.offset = max(
                0,
                min(
                    self.duration - self.span,
                    self.offset - event.angleDelta().y() / 120 * self.span * 0.1,
                ),
            )
            self.viewChanged.emit()
            self.update()
        else:
            self.set_zoom(
                self.zoom * (1.4 if event.angleDelta().y() > 0 else 1 / 1.4),
                self.time(event.position().x()),
            )
        event.accept()


class Overview(QWidget):
    """The handles delimit the visible interval in full-recording coordinates."""

    def __init__(self, timeline):
        super().__init__()
        self.timeline = timeline
        timeline.viewChanged.connect(self.update)
        self.setFixedHeight(20)
        self.setMouseTracking(True)
        self.drag = None
        self.setAccessibleName('Timeline zoom and pan')
        self.setToolTip(
            'Drag edges to zoom · Drag the middle to pan · Right-click or double-click to fit'
        )

    def edges(self):
        t = self.timeline
        scale = max(1, self.width() - 36) / t.duration
        return 18 + t.offset * scale, 18 + (t.offset + t.span) * scale

    def hit(self, x):
        a, b = self.edges()
        if abs(x - (a + b) / 2) <= max(3, (b - a) / 2):
            return 'move'
        if a - 13 <= x < a:
            return 'left'
        if b < x <= b + 13:
            return 'right'
        return 'center'

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        a, b = self.edges()
        p.fillRect(18, 6, self.width() - 36, 8, QColor('#223445'))
        p.fillRect(QRectF(a, 3, max(1, b - a), 14), QColor('#365e71'))
        p.setBrush(QColor('#93c4d6'))
        for x in (a - 12, b):
            p.drawRoundedRect(QRectF(x, 2, 12, 16), 3, 3)
            for dx in (4, 7):
                p.fillRect(QRectF(x + dx, 6, 1, 8), QColor('#143344'))

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.reset()
            return
        if event.button() not in (Qt.LeftButton, Qt.MiddleButton):
            return
        x = self.origin = event.position().x()
        t = self.timeline
        self.drag = 'move' if event.button() == Qt.MiddleButton else self.hit(x)
        if self.drag == 'center':
            t.offset = max(
                0,
                min(t.duration - t.span, (x - 18) * t.duration / max(1, self.width() - 36) - t.span / 2),
            )
            t.viewChanged.emit()
            t.update()
            self.drag = 'move'
        self.initial = t.offset, t.offset + t.span
        self.setCursor(Qt.ClosedHandCursor if self.drag == 'move' else Qt.SizeHorCursor)

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if not self.drag:
            self.setCursor(Qt.SizeHorCursor if self.hit(x) in ('left', 'right') else Qt.OpenHandCursor)
            return
        t = self.timeline
        dx = (x - self.origin) * t.duration / max(1, self.width() - 36)
        a, b = self.initial
        minimum = min(2, t.duration / 200)
        if self.drag == 'left':
            a = max(0, min(a + dx, b - minimum))
        elif self.drag == 'right':
            b = min(t.duration, max(a + minimum, b + dx))
        else:
            dx = max(-a, min(t.duration - b, dx))
            a, b = a + dx, b + dx
        t.offset = a
        t.zoom = max(1, t.duration / (b - a))
        t.viewChanged.emit()
        t.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event):
        self.reset()

    def reset(self):
        self.drag = None
        self.timeline.set_zoom(1)
        self.unsetCursor()
