"""Native playback at fit, with a shared zoomable canvas for inspection and comparison."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QShortcut, QWindow
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from .composition import clamp, draw_layout, resize
from .edit import Layout, output_width, portrait_box, timecode
from .handles import ResizeDrag
from .timeline import draw_marker
from .widgets import ActionButton, icon, tool


class Canvas(QWidget):
    cropStart = Signal()
    cropChange = Signal(float, float, float)
    freeFrame = Signal(float, float, float, float)
    cropEnd = Signal()
    zoomChanged = Signal(float)
    splitChanged = Signal(int)
    speedStep = Signal(int)

    def __init__(self, source=None, encoded=None):
        super().__init__()
        self.image = source if source is not None else QImage()
        self.encoded = encoded
        self.split = 50
        self.zoom = 1
        self.pan = QPointF()
        self.origin = None
        self.dividing = False
        self.table = None
        self.composition = Layout()
        self.aspect = 0
        self.crop = None
        self.crop_aspect = 9 / 16
        self.free_crop = False
        self.drawing = False
        self.edit_crop = False
        self.resizing = ResizeDrag(self, self.resize_crop)
        self.drag_crop = False
        self.crop_handle = (0, 0)
        self.precision = 0.1
        self.setMouseTracking(True)
        self.setMinimumSize(250, 140)
        self.setToolTip('Wheel to zoom. Drag to pan. Right-click or double-click to fit')

    def source(self):
        if self.crop and not self.edit_crop:
            return QRectF(0, 0, self.image.height() * self.crop_aspect, self.image.height())
        if self.aspect and not self.image.isNull():
            return QRectF(0, 0, output_width(self.image.height(), self.aspect), self.image.height())
        return QRectF(self.image.rect())

    def fit_scale(self):
        source = self.source()
        margin = 28 if self.edit_crop else 0
        return min(
            (self.width() - margin) / max(1, source.width()),
            (self.height() - margin) / max(1, source.height()),
        )

    def bounds(self):
        size = self.source().size() * (self.fit_scale() * self.zoom)
        dx, dy = max(0, (size.width() - self.width()) / 2), max(0, (size.height() - self.height()) / 2)
        self.pan = QPointF(max(-dx, min(dx, self.pan.x())), max(-dy, min(dy, self.pan.y())))
        rect = QRectF(QPointF(), size)
        rect.moveCenter(QRectF(self.rect()).center() + self.pan)
        return rect

    def set_zoom(self, value, anchor=None):
        old = self.zoom
        minimum = min(1.0, 1 / self.fit_scale()) if self.encoded is not None else 1.0
        self.zoom = max(minimum, min(16.0, value))
        delta = (anchor or QRectF(self.rect()).center()) - QRectF(self.rect()).center()
        self.pan = (self.pan - delta) * (self.zoom / old) + delta
        if self.zoom == 1:
            self.pan = QPointF()
        self.zoomChanged.emit(self.zoom)
        self.update()

    def wheelEvent(self, e):
        inc = 1 if e.angleDelta().y() > 0 else -1
        if self.origin is not None and e.modifiers() & Qt.ShiftModifier:
            self.precision = max(0.001, min(1, self.precision * 1.5**inc))
        elif e.modifiers() & Qt.ControlModifier and self.encoded is None:
            self.speedStep.emit(inc)
        else:
            self.set_zoom(self.zoom * (1.25**inc), e.position())
        e.accept()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.set_zoom(1)

    @property
    def main_aspect(self):
        return self.composition.main_aspect(self.crop_aspect)

    def crop_rect(self):
        dest = self.bounds()
        return QRectF(
            *portrait_box(dest.width(), dest.height(), self.crop, self.main_aspect)
        ).translated(dest.topLeft())

    def grip(self, point):
        if not self.crop or not self.edit_crop or self.image.isNull():
            return 0, 0
        box = self.crop_rect()
        x, y = point.x(), point.y()
        if not box.adjusted(-15, -15, 15, 15).contains(point):
            return 0, 0

        def side(v, start, end):
            if start + (end - start) * 0.34 < v < end - (end - start) * 0.34:
                return 0
            return -1 if abs(v - start) <= 15 else 1 if abs(v - end) <= 15 else 0

        sx, sy = side(x, box.left(), box.right()), side(y, box.top(), box.bottom())
        if sx and sy:
            return sx, sy
        if not box.adjusted(-10, -10, 10, 10).contains(point):
            return 0, 0
        return sx, sy

    def resize_crop(self, delta, centered):
        self.crop_drag(delta, lock=False, centered=centered)

    def crop_drag(self, delta, lock, *, centered=False):
        dest = self.bounds()
        box = self.initial_box
        sx, sy = self.crop_handle
        if self.free_crop and (self.drawing or sx or sy):
            if self.drawing:
                box = QRectF(self.origin, self.origin + delta).normalized().intersected(dest)
                if min(box.width(), box.height()) < 8:
                    return
            else:
                limits = (self.composition.main_aspect(0.1), self.composition.main_aspect(10))
                box = resize(
                    box, dest, self.crop_handle, delta, None, centered=centered, aspect_limits=limits
                )
            ratio = box.width() / box.height()
            output_ratio = ratio * self.composition.main_rect()[3]
            if self.drawing and not 0.1 <= output_ratio <= 10:
                return
            center = box.center() - dest.topLeft()
            self.freeFrame.emit(
                center.x() / dest.width(),
                center.y() / dest.height(),
                box.height() / min(dest.height(), dest.width() / ratio),
                clamp(output_ratio, 0.1, 10),
            )
            return
        dx, dy = delta.x(), delta.y()
        center = box.center()
        h = box.height()
        if not (sx or sy):
            if lock:
                if self.axis is None and max(abs(dx), abs(dy)) >= 2:
                    self.axis = 'x' if abs(dx) >= abs(dy) else 'y'
                if self.axis == 'x':
                    dy = 0
                else:
                    dx = 0
            else:
                self.axis = None
            center += QPointF(dx, dy)
        else:
            ratio = self.main_aspect
            box = resize(
                box,
                dest,
                self.crop_handle,
                delta,
                ratio,
                centered=centered,
                min_height=0.1 * min(dest.height(), dest.width() / ratio),
            )
            center, h = box.center(), box.height()
        center -= dest.topLeft()
        self.cropChange.emit(
            center.x() / dest.width(),
            center.y() / dest.height(),
            h / min(dest.height(), dest.width() / self.main_aspect),
        )

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton and self.origin is None:
            self.set_zoom(1)
            e.accept()
            return
        if e.button() in (Qt.LeftButton, Qt.MiddleButton):
            self.origin = e.position()
            self.drag_crop = (
                self.edit_crop
                and self.crop is not None
                and not self.image.isNull()
                and e.button() == Qt.LeftButton
            )
            if self.drag_crop:
                self.crop_handle = self.grip(self.origin)
                if any(self.crop_handle):
                    self.resizing.begin(e.modifiers())
                self.initial_box = self.crop_rect()
                self.drawing = (
                    self.free_crop
                    and not any(self.crop_handle)
                    and (
                        bool(e.modifiers() & Qt.AltModifier)
                        or not self.initial_box.contains(self.origin)
                    )
                )
                self.axis = None
                self.cropStart.emit()
            self.dividing = (
                e.button() == Qt.LeftButton
                and self.encoded is not None
                and abs(self.width() * self.split / 100 - self.origin.x()) < 12
            )

    def mouseMoveEvent(self, e):
        if self.origin is None:
            sx, sy = self.grip(e.position())
            if (
                self.edit_crop
                and self.free_crop
                and not (sx or sy)
                and (e.modifiers() & Qt.AltModifier or not self.crop_rect().contains(e.position()))
            ):
                self.setCursor(Qt.CrossCursor)
                return
            elif sx or sy:
                self.setCursor(
                    (Qt.SizeFDiagCursor if sx == sy else Qt.SizeBDiagCursor)
                    if sx and sy
                    else Qt.SizeHorCursor
                    if sx
                    else Qt.SizeVerCursor
                )
                return
            near = (
                self.encoded is not None and abs(self.width() * self.split / 100 - e.position().x()) < 12
            )
            self.setCursor(
                Qt.SplitHCursor
                if near
                else Qt.OpenHandCursor
                if self.zoom > 1 or self.edit_crop
                else Qt.ArrowCursor
            )
        elif self.dividing:
            self.splitChanged.emit(round(e.position().x() * 100 / self.width()))
        else:
            self.setCursor(Qt.ClosedHandCursor)
            delta = e.position() - self.origin
            if self.drag_crop:
                if self.resizing.active:
                    self.resizing.update(delta, e.modifiers())
                else:
                    self.crop_drag(delta, bool(e.modifiers() & Qt.ShiftModifier))
                return
            self.pan += delta * (self.precision if e.modifiers() & Qt.ShiftModifier else 1)
            self.origin = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
        if self.drag_crop:
            self.resizing.stop()
            self.drag_crop = False
            self.cropEnd.emit()
        self.origin = None
        self.unsetCursor()

    def draw_image(self, p, dest):
        if self.crop and not self.edit_crop:
            draw_layout(p, dest, self.image, self.crop, self.composition, self.aspect)
        else:
            p.drawImage(dest, self.image)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.black)
        if self.image.isNull():
            return
        dest = self.bounds()
        p.setRenderHint(QPainter.SmoothPixmapTransform, dest.width() < self.image.width())
        if self.table:
            # Apply the lookup table only to visible pixels, even at 16× zoom.
            visible = dest.intersected(QRectF(self.rect())).toAlignedRect()
            buf = QImage(visible.size(), QImage.Format_RGB32)
            q = QPainter(buf)
            q.setRenderHint(QPainter.SmoothPixmapTransform)
            self.draw_image(q, dest.translated(-visible.topLeft()))
            q.end()
            buf.bits()[:] = bytes(buf.constBits()).translate(self.table)
            p.drawImage(visible.topLeft(), buf)
        else:
            self.draw_image(p, dest)
        if self.edit_crop and self.crop:
            frame = QRectF(
                *portrait_box(dest.width(), dest.height(), self.crop, self.main_aspect)
            ).translated(dest.topLeft())
            shade = QColor(0, 0, 0, 165)
            for x, y, w, h in (
                (0, 0, frame.left(), self.height()),
                (frame.right(), 0, self.width(), self.height()),
                (frame.left(), 0, frame.width(), frame.top()),
                (frame.left(), frame.bottom(), frame.width(), self.height() - frame.bottom()),
            ):
                if w > 0 and h > 0:
                    p.fillRect(QRectF(x, y, w, h), shade)
            p.setPen(QPen(QColor('#60e5eb'), 2))
            p.drawRect(frame.adjusted(1, 1, -1, -1))
            p.setPen(QColor(255, 255, 255, 90))
            for fraction in (1 / 3, 2 / 3):
                x = frame.left() + frame.width() * fraction
                y = frame.top() + frame.height() * fraction
                p.drawLine(QPointF(x, frame.top()), QPointF(x, frame.bottom()))
                p.drawLine(QPointF(frame.left(), y), QPointF(frame.right(), y))
            for point in (frame.topLeft(), frame.topRight(), frame.bottomLeft(), frame.bottomRight()):
                p.fillRect(QRectF(point.x() - 6, point.y() - 6, 12, 12), QColor('#09232c'))
                p.fillRect(QRectF(point.x() - 5, point.y() - 5, 10, 10), QColor('#73eff0'))
        if self.encoded is not None:
            x = round(self.width() * self.split / 100)
            p.setClipRect(x, 0, self.width() - x, self.height())
            p.setRenderHint(QPainter.SmoothPixmapTransform, dest.width() < self.encoded.width())
            p.drawImage(dest, self.encoded)
            p.setClipping(False)
            if 0 < self.split < 100:
                p.fillRect(x - 1, 0, 2, self.height(), QColor('#61dce7'))


class SeekRail(QWidget):
    """A full-duration scrubber independent of the editor's viewport and selection."""

    seek = Signal(float)
    markerClicked = Signal(float)

    def __init__(self, parent):
        super().__init__(parent)
        self.timeline = None
        self.dragging = False
        self.hover = None
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName('Fullscreen scrubber')

    def marker_at(self, point):
        t = self.timeline
        if not t or not t.isEnabled() or abs(point.y() - self.height() / 2) < 5:
            return None
        scale = self.track_width() / t.duration
        shot = point.y() > self.height() / 2

        def distance(m):
            return abs(12 + m[0] * scale - point.x())

        near = [m for m in t.markers if (m[1] == 'Screenshot') == shot and distance(m) <= 8]
        return min(near, key=distance, default=None)

    def fraction(self, x):
        return min(1, max(0, (x - 12) / max(1, self.track_width())))

    def track_width(self):
        return self.width() - 34 - self.fontMetrics().horizontalAdvance('00:00:00 / 00:00:00')

    def mousePressEvent(self, e):
        if (
            e.button() != Qt.LeftButton
            or not self.timeline
            or not self.timeline.isEnabled()
            or e.position().x() > self.track_width() + 24
        ):
            return
        marker = self.marker_at(e.position())
        if marker:
            self.markerClicked.emit(marker[0])
            return
        self.dragging = True
        self.last = e.position().x()
        if e.modifiers() & Qt.ShiftModifier:
            self.value = self.timeline.position / self.timeline.duration
        else:
            self.value = self.fraction(self.last)
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        x = e.position().x()
        marker = None if self.dragging else self.marker_at(e.position())
        self.setToolTip(f'{marker[1]} · {timecode(marker[0], True)}' if marker else '')
        self.hover = (
            marker[0] / self.timeline.duration
            if marker
            else self.fraction(x)
            if x <= self.track_width() + 24
            else None
        )
        if self.dragging:
            step = 0.1 if e.modifiers() & Qt.ShiftModifier else 1
            delta = step * (x - self.last) / max(1, self.track_width())
            self.value = min(1, max(0, self.value + delta))
            self.last = x
            duration = self.timeline.duration
            position = self.timeline.scrub_time(
                self.value * duration, e.modifiers(), duration / max(1, self.track_width())
            )
            self.hover = position / duration
            self.seek.emit(position)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.dragging:
            self.dragging = False
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def paintEvent(self, e):
        t = self.timeline
        if not t or not t.isEnabled():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        width = self.track_width()
        scale = width / t.duration
        y = self.height() / 2
        p.fillRect(QRectF(12, y - 2, width, 4), QColor('#526476'))
        for a, b in t.sections:
            p.fillRect(QRectF(12 + a * scale, y - 2, (b - a) * scale, 4), QColor('#58dbe3'))
        for at, kind, _ in t.markers:
            draw_marker(p, 12 + at * scale, y + (12 if kind == 'Screenshot' else -12), kind)
        pos = self.value * t.duration if self.dragging else t.position
        p.setPen(Qt.NoPen)
        p.setBrush(Qt.white)
        p.drawEllipse(QPointF(12 + pos * scale, y), 6, 6)
        p.setPen(Qt.white)
        if self.hover is not None:
            pos = self.hover * t.duration
            p.drawLine(QPointF(12 + pos * scale, y - 7), QPointF(12 + pos * scale, y + 7))
        p.drawText(
            self.rect().adjusted(round(width) + 22, 0, 0, 0),
            Qt.AlignVCenter | Qt.AlignLeft,
            f'{timecode(pos)} / {timecode(t.duration)}',
        )


class Viewer(QWidget):
    fullscreenRequested = Signal()
    playRequested = Signal()
    framePresented = Signal(float)

    def __init__(self):
        super().__init__()
        self.touring = False
        self.holding = False
        self.stack = QStackedLayout(self)
        self.native = QVideoWidget()
        self.native.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas = Canvas()
        self.stack.addWidget(self.native)
        self.stack.addWidget(self.canvas)
        self.canvas.zoomChanged.connect(self.sync)
        self.cadence = None
        self.pending_frame = None
        self.frame_timer = QTimer(self, singleShot=True, timerType=Qt.PreciseTimer)
        self.frame_timer.timeout.connect(self.present_pending)
        self.fullscreen_button = tool(
            'fullscreen', 'Fullscreen (F or F11)', self.fullscreenRequested.emit, 'F'
        )
        self.fullscreen_button.setParent(self)
        self.fullscreen_button.setFixedWidth(72)
        self.fullscreen_button.setFocusPolicy(Qt.NoFocus)
        self.fullscreen_button.setStyleSheet(
            'QPushButton {background:rgba(13,22,32,220);border:1px solid #547182;border-radius:5px;} QPushButton:hover {background:#206575;}'
        )
        self.fullscreen_button.hide()
        self.fullscreen = False
        self.navigation = QWidget(self)
        self.navigation.setObjectName('navigation')
        self.navigation.setAttribute(Qt.WA_StyledBackground)
        self.navigation.setStyleSheet(
            'QWidget#navigation {background:rgba(9,16,24,222);border-radius:6px;}'
        )
        bar = QHBoxLayout(self.navigation)
        bar.setContentsMargins(6, 0, 0, 0)
        self.transport = tool('play', 'Play or pause', self.playRequested.emit, 'Space')
        self.transport.setFocusPolicy(Qt.NoFocus)
        self.rail = SeekRail(self.navigation)
        bar.addWidget(self.transport)
        bar.addWidget(self.rail, 1)
        self.navigation.hide()
        for widget in (self.navigation, self.transport, self.rail, self.fullscreen_button):
            widget.setMouseTracking(True)
            widget.installEventFilter(self)
        self.hide_timer = QTimer(self, singleShot=True, interval=1000)
        self.hide_timer.timeout.connect(self.hide_overlay)
        self.setMouseTracking(True)
        self.canvas.installEventFilter(self)
        self.native.setMouseTracking(True)
        self.native.installEventFilter(self)
        # Native video surfaces may receive the wheel before their parent widget.
        for child in self.native.findChildren(QWindow):
            child.installEventFilter(self)
        self.native.setToolTip('Wheel to zoom. Ctrl+wheel for playback speed')
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def videoSink(self):
        return self.native.videoSink()

    def set_fullscreen(self, active):
        self.fullscreen = active
        self.rail.dragging = False
        self.rail.hover = None
        self.hide_timer.setInterval(2000 if active else 1000)
        if not active:
            self.navigation.hide()
        self.fullscreen_button.setIcon(icon('exit-fullscreen' if active else 'fullscreen'))
        title = 'Exit fullscreen (Esc)' if active else 'Fullscreen (F or F11)'
        self.fullscreen_button.set_key('Esc' if active else 'F')
        self.fullscreen_button.setToolTip(title)
        self.fullscreen_button.setAccessibleName(title)
        self.show_overlay()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        button = self.fullscreen_button
        button.move(
            max(0, self.width() - button.width() - 12), max(0, self.height() - button.height() - 12)
        )

        self.navigation.setGeometry(12, button.y() - 7, max(1, button.x() - 20), button.height() + 14)

    def show_overlay(self):
        if self.fullscreen_button.isHidden() or (self.fullscreen and self.navigation.isHidden()):
            self.fullscreen_button.show()
            self.navigation.setVisible(self.fullscreen)
            self.sync()
        self.hide_timer.start()

    def hide_overlay(self):
        if self.rail.dragging or (not self.fullscreen and self.fullscreen_button.underMouse()):
            self.hide_timer.start()
        else:
            self.navigation.hide()
            self.fullscreen_button.hide()
            self.sync()

    def enterEvent(self, e):
        self.show_overlay()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.hide_timer.start()
        super().leaveEvent(e)

    def eventFilter(self, obj, e):
        if e.type() in (e.Type.MouseMove, e.Type.MouseButtonRelease) and (
            self.fullscreen or not e.buttons()
        ):
            self.show_overlay()
        if e.type() == e.Type.Wheel and obj is not self.canvas:
            self.canvas.wheelEvent(e)
            return True
        return super().eventFilter(obj, e)

    def clear_frame(self):
        self.reset_cadence()
        self.holding = False
        self.canvas.image = QImage()
        self.canvas.update()

    def hold_frame(self, active):
        if active:
            self.reset_cadence()
        self.holding = active
        self.sync()

    def reset_cadence(self, cadence=None):
        self.frame_timer.stop()
        self.pending_frame = None
        self.last_slot = None
        if self.cadence != cadence:
            self.cadence = cadence
            self.sync()

    def present(self, frame, position):
        if self.cadence is not None:
            self.reset_cadence()
        self.display(frame, position)

    def display(self, frame, position):
        self.framePresented.emit(position)
        self.frame(frame)

    def present_paced(self, frame, position, end, origin, fps, speed):
        """Sample source timestamps on the export grid, leaving Qt in charge of audio."""
        cadence = (origin, fps, speed)
        if cadence != self.cadence or position < self.last_position:
            self.reset_cadence(cadence)
        self.last_position = position
        # A slot spans speed/fps seconds of the source. Deriving its number
        # from timestamps avoids accumulating rounded timer intervals.
        period = speed / fps
        slot = math.floor((position - origin + 1e-6) / period)
        if self.pending_frame is not None:
            self.frame_timer.stop()
            # A busy UI may deliver the next decoded frame before the timer.
            # Still use the frame that covered the requested sample time.
            if self.pending_frame[1] == slot:
                self.present_pending()
            else:
                self.pending_frame = None
        if slot != self.last_slot:
            self.last_slot = slot
            self.display(frame, position)

        # At e.g. 60 -> 24 fps, every other output frame falls between
        # decoded frames. Hold the source image until that presentation time.
        due = origin + (slot + 1) * period
        if due < end - 1e-6:
            self.pending_frame = (QVideoFrame(frame), slot + 1, due)
            self.frame_timer.start(max(1, round(1000 * (due - position) / speed)))

    def present_pending(self):
        if self.pending_frame is None:
            return
        frame, self.last_slot, due = self.pending_frame
        self.pending_frame = None
        self.display(frame, due)

    def frame(self, frame):
        if frame.isValid() and self.stack.currentWidget() == self.canvas:
            image = frame.toImage()
            if not image.isNull():
                self.canvas.image = image
                self.canvas.update()

    def sync(self):
        # Native video windows can obscure sibling controls on some platforms.
        if (
            self.holding
            or self.cadence is not None
            or self.touring
            or self.fullscreen
            or self.canvas.aspect
            or self.canvas.zoom > 1
            or self.canvas.table
            or self.canvas.crop
            or not self.fullscreen_button.isHidden()
        ):
            self.stack.setCurrentWidget(self.canvas)
            if self.cadence is None:
                self.frame(self.videoSink().videoFrame())
            # QStackedLayout raises the new video surface over sibling controls.
            # Raise both again AFTER every switch, including the first mouse move.
            if not self.navigation.isHidden():
                self.navigation.raise_()
            if not self.fullscreen_button.isHidden():
                self.fullscreen_button.raise_()
        else:
            self.stack.setCurrentWidget(self.native)

    def adjust(self, brightness, contrast, gamma):
        self.canvas.table = None
        if (brightness, contrast, gamma) != (0, 100, 100):

            def channel(i):
                value = (i / 255 - 0.5) * contrast / 100 + 0.5 + brightness / 100
                return int(255 * min(1, max(0, value)) ** (100 / gamma))

            self.canvas.table = bytes(channel(i) for i in range(256))
        self.sync()


class QualityDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Compare export quality')
        self.resize(1060, min(820, self.screen().availableGeometry().height() - 80))
        self.setWindowModality(Qt.WindowModal)
        self.player = None
        self.setMinimumSize(480, 340)
        self.outer = QVBoxLayout(self)
        self.loading = QWidget()
        box = QVBoxLayout(self.loading)
        box.setAlignment(Qt.AlignCenter)
        title = QLabel('Preparing quality preview')
        title.setObjectName('title')
        box.addWidget(title)
        box.addWidget(QLabel('Encoding a temporary sample near the playhead…'))
        progress = QProgressBar()
        progress.setRange(0, 0)
        progress.setTextVisible(False)
        progress.setFixedHeight(6)
        box.addSpacing(10)
        box.addWidget(progress)
        box.addSpacing(12)
        cancel = ActionButton('Cancel', key='Esc')
        cancel.clicked.connect(self.reject)
        box.addWidget(cancel)
        self.loading.setFixedWidth(420)
        self.outer.addWidget(self.loading, 0, Qt.AlignCenter)
        self.fullscreen = ActionButton('Windowed', key='F11')
        self.fullscreen.setParent(self)
        self.fullscreen.hide()
        self.fullscreen.clicked.connect(self.toggle_fullscreen)
        for key in ('F', 'F11'):
            QShortcut(QKeySequence(key), self, activated=self.toggle_fullscreen)
        self.fullscreen.setText('Windowed')

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.fullscreen.setText('Fullscreen')
        else:
            self.showFullScreen()
            self.fullscreen.setText('Windowed')

    def ready(self, source, encoded, video, estimate=''):
        fullscreen = self.isFullScreen()
        self.loading.hide()
        self.loading.deleteLater()
        layout = self.outer
        self.canvas = Canvas(QImage(str(source)), QImage(str(encoded)))
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(50)
        slider.setAccessibleName('Original versus exported frame')
        slider.valueChanged.connect(self.compare)
        self.canvas.splitChanged.connect(slider.setValue)
        bar = QHBoxLayout()
        a, b = self.canvas.image, self.canvas.encoded
        bar.addWidget(QLabel(f'Original   {a.width()} × {a.height()}'))
        bar.addWidget(slider, 1)
        bar.addWidget(QLabel(f'Export   {b.width()} × {b.height()}'))
        self.slider = slider
        layout.addLayout(bar)
        self.stack = QStackedLayout()
        self.stack.addWidget(self.canvas)
        layout.addLayout(self.stack, 1)
        self.toolbar = QWidget()
        toolbar = QHBoxLayout(self.toolbar)
        toolbar.setContentsMargins(0, 0, 0, 0)
        instructions = QLabel('Drag the divider to compare. Wheel to zoom. Drag to pan')
        instructions.setWordWrap(True)
        toolbar.addWidget(instructions, 1)
        for title, action in [
            ('1:1 source', lambda: self.canvas.set_zoom(1 / self.canvas.fit_scale())),
            ('Fit', lambda: self.canvas.set_zoom(1)),
        ]:
            button = QPushButton(title)
            button.clicked.connect(action)
            toolbar.addWidget(button)
        layout.addWidget(self.toolbar)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.audio.setVolume(0.6)
        self.video = QVideoWidget()
        self.video.setMinimumHeight(140)
        self.video.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.player.setVideoOutput(self.video)
        self.player.setSource(QUrl.fromLocalFile(str(video)))
        self.stack.addWidget(self.video)
        bottom = QHBoxLayout()
        self.play = QPushButton('Play encoded sample')
        self.play.clicked.connect(self.toggle_sample)
        self.player.playbackStateChanged.connect(self.playback_changed)
        bottom.addWidget(self.play)
        self.still = QPushButton('Compare frames')
        self.still.clicked.connect(self.show_comparison)
        self.still.setEnabled(False)
        bottom.addWidget(self.still)
        bottom.addStretch()
        if estimate:
            note = QLabel(estimate)
            note.setWordWrap(True)
            note.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            note.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            layout.addWidget(note)
        bottom.addWidget(self.fullscreen)
        self.fullscreen.show()
        close = ActionButton('Close', key='Esc')
        close.clicked.connect(self.accept)
        bottom.addWidget(close)
        layout.addLayout(bottom)
        if fullscreen:
            self.showFullScreen()

    def toggle_sample(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            return
        self.stack.setCurrentWidget(self.video)
        self.still.setEnabled(True)
        self.slider.setEnabled(False)
        self.toolbar.setEnabled(False)
        self.player.play()

    def playback_changed(self, state):
        if state == QMediaPlayer.PlaybackState.StoppedState:
            self.show_comparison()
        self.play.setText(
            'Pause sample' if state == QMediaPlayer.PlaybackState.PlayingState else 'Play encoded sample'
        )

    def show_comparison(self):
        self.player.stop()
        self.stack.setCurrentWidget(self.canvas)
        self.still.setEnabled(False)
        self.slider.setEnabled(True)
        self.toolbar.setEnabled(True)

    def compare(self, amount):
        self.canvas.split = amount
        self.canvas.update()

    def done(self, result):
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())
        super().done(result)
