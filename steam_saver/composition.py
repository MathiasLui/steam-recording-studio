"""Arrange two views of one video frame on the export canvas."""

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .edit import Layout, output_width, portrait_box
from .handles import ResizeDrag
from .widgets import ActionButton

MODES = {'single': 'Single crop', 'overlay': 'Overlay', 'stack': 'Stacked', 'combined': 'Both'}
GOLD = QColor('#ffca62')
CYAN = QColor('#61e4e9')


def project(rect, box):
    x, y, w, h = box
    return QRectF(
        rect.x() + x * rect.width(), rect.y() + y * rect.height(), w * rect.width(), h * rect.height()
    )


def draw_layout(painter, dest, image, frame, layout, aspect=0):
    # Map stretched display coordinates back to the original pixel buffer,
    # avoiding a full-frame rescale for every playback frame.
    height = image.height()
    width = output_width(height, aspect) if aspect else image.width()

    def sample(region):
        x, y, w, h = region
        return QRectF(x * image.width() / width, y, w * image.width() / width, h)

    ratio = dest.width() / dest.height()
    main = portrait_box(width, height, frame, layout.main_aspect(ratio))
    painter.drawImage(project(dest, layout.main_rect()), image, sample(main))
    for layer in layout.layers:
        region, extra = layer.detail(width, height, ratio)
        painter.drawImage(project(dest, extra), image, sample(region))


def clamp(value, low, high):
    return min(high, max(low, value))


def resize(box, bounds, grip, delta, aspect, *, centered=False, min_height=None, aspect_limits=None):
    """Project the drag onto the active axes, keeping the opposite grip or center fixed."""
    sx, sy = grip
    ax, ay = (0, 0) if centered else grip
    if centered:
        delta = delta * 2
    anchor = box.center() - QPointF(ax * box.width() / 2, ay * box.height() / 2)
    room_x = bounds.right() - anchor.x() if ax > 0 else anchor.x() - bounds.left()
    room_y = bounds.bottom() - anchor.y() if ay > 0 else anchor.y() - bounds.top()
    if not ax:
        room_x = 2 * min(room_x, bounds.right() - anchor.x())
    if not ay:
        room_y = 2 * min(room_y, bounds.bottom() - anchor.y())
    if aspect:
        dy = (sx * delta.x() * aspect + sy * delta.y()) / ((sx * aspect) ** 2 + sy**2)
        minimum = min_height if min_height is not None else max(10, 10 / aspect)
        h = clamp(box.height() + dy, minimum, min(room_y, room_x / aspect))
        w = h * aspect
    else:
        w = clamp(box.width() + sx * delta.x(), 10, room_x) if sx else box.width()
        h = clamp(box.height() + sy * delta.y(), 10, room_y) if sy else box.height()
        if aspect_limits:
            # Stay within the export ratios without moving the fixed grip.
            low, high = aspect_limits
            if sy:
                h = clamp(
                    h, (min(10, room_x) if sx else w) / high, min(room_y, (room_x if sx else w) / low)
                )
            if sx:
                w = clamp(w, h * low, min(room_x, h * high))
    return QRectF(anchor.x() + (ax - 1) * w / 2, anchor.y() + (ay - 1) * h / 2, w, h)


class LayoutView(QWidget):
    def __init__(self, editor, output):
        super().__init__()
        self.editor = editor
        self.resizing = ResizeDrag(self, self.apply_drag)
        self.output = output
        self.setMouseTracking(True)
        self.setMinimumSize(142 if output else 310, 190)
        self.origin = None

    def bounds(self):
        image = self.editor.image
        ratio = self.editor.ratio if self.output else image.width() / image.height()
        h = min(self.height() - 24, (self.width() - 24) / ratio)
        rect = QRectF(0, 0, h * ratio, h)
        rect.moveCenter(QRectF(self.rect()).center())
        return rect

    def detail_rect(self):
        rect = self.bounds()
        image = self.editor.image
        region, extra = self.editor.active.detail(image.width(), image.height(), self.editor.ratio)
        if self.output:
            return project(rect, extra)
        x, y, w, h = region
        return project(
            rect, (x / image.width(), y / image.height(), w / image.width(), h / image.height())
        )

    def divider(self):
        box = self.detail_rect()
        return box.bottom() if self.editor.value.above else box.top()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#090f16'))
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = self.bounds()
        image, frame, layout = self.editor.image, self.editor.frame, self.editor.value
        if self.output:
            draw_layout(p, rect, image, frame, layout)
        else:
            p.drawImage(rect, image)
            main = QRectF(
                *portrait_box(rect.width(), rect.height(), frame, layout.main_aspect(self.editor.ratio))
            )
            main.translate(rect.topLeft())
            p.setPen(QPen(CYAN, 2))
            p.drawRect(main)
        if layout.mode == 'single':
            return
        box = self.detail_rect()
        p.setPen(QPen(GOLD, 2))
        if self.output and self.editor.active.mode == 'stack':
            y = self.divider()
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            p.fillRect(QRectF(rect.center().x() - 19, y - 4, 38, 8), GOLD)
            return
        p.drawRect(box)
        for corner in [box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()]:
            p.fillRect(QRectF(corner.x() - 5, corner.y() - 5, 10, 10), GOLD)

    def hit(self, point):
        mode = self.editor.active.mode
        if mode == 'single':
            return None
        box = self.detail_rect()
        if self.output and mode == 'stack':
            if abs(point.y() - self.divider()) <= 14 and box.left() <= point.x() <= box.right():
                return 'divide'
            return None
        if box.adjusted(-10, -10, 10, 10).contains(point):

            def side(value, low, high):
                margin = min(11, (high - low) / 3)
                return -1 if value <= low + margin else (1 if value >= high - margin else 0)

            sx = side(point.x(), box.left(), box.right())
            sy = side(point.y(), box.top(), box.bottom())
            return (sx, sy) if sx or sy else 'move'
        if not self.output and self.bounds().contains(point):
            return 'draw'
        return None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.action = self.hit(e.position())
            if self.action:
                self.origin = e.position()
                self.original = self.detail_rect()
                self.start = self.editor.active
                if isinstance(self.action, tuple):
                    self.resizing.begin(e.modifiers())

    def mouseReleaseEvent(self, e):
        self.resizing.stop()
        self.origin = None
        self.unsetCursor()

    def mouseMoveEvent(self, e):
        if self.origin is None:
            action = self.hit(e.position())
            if isinstance(action, tuple):
                sx, sy = action
                self.setCursor(
                    (Qt.SizeFDiagCursor if sx == sy else Qt.SizeBDiagCursor)
                    if sx and sy
                    else Qt.SizeHorCursor
                    if sx
                    else Qt.SizeVerCursor
                )
            else:
                self.setCursor(
                    {'move': Qt.OpenHandCursor, 'draw': Qt.CrossCursor, 'divide': Qt.SplitVCursor}.get(
                        action, Qt.ArrowCursor
                    )
                )
            return
        delta = e.position() - self.origin
        if self.resizing.active:
            self.resizing.update(delta, e.modifiers())
        else:
            self.apply_drag(delta)

    def apply_drag(self, delta, centered=False):
        rect = self.bounds()
        box = QRectF(self.original)
        layout = self.start
        if self.action == 'divide':
            share = layout.share + delta.y() / rect.height() * (1 if layout.above else -1)
            self.editor.set_active(replace(layout, share=clamp(share, 0.15, 0.8)))
            return
        if self.action == 'draw':
            box = QRectF(self.origin, self.origin + delta).normalized().intersected(rect)
            if min(box.width(), box.height()) < 8:
                return
        elif self.action == 'move':
            self.setCursor(Qt.ClosedHandCursor)
            box.moveLeft(clamp(box.left() + delta.x(), rect.left(), rect.right() - box.width()))
            box.moveTop(clamp(box.top() + delta.y(), rect.top(), rect.bottom() - box.height()))
        else:
            aspect = box.width() / box.height() if self.output or layout.mode == 'stack' else None
            minimum = max(10, 10 / aspect, rect.width() * 0.05 / aspect) if self.output else None
            box = resize(box, rect, self.action, delta, aspect, centered=centered, min_height=minimum)
        x = max(0, (box.left() - rect.left()) / rect.width())
        y = max(0, (box.top() - rect.top()) / rect.height())
        w = min(1, box.width() / rect.width())
        h = min(1, box.height() / rect.height())
        if self.output:
            layout = replace(layout, inset=(x, y, max(0.05, w)))
        else:
            layout = replace(layout, region=(x, y, w, h))
        self.editor.set_active(layout)


class LayoutDialog(QDialog):
    def __init__(self, parent, image, frame, value, scope, ratio=9 / 16):
        super().__init__(parent)
        self.ratio = ratio
        self.image = image
        self.frame = frame
        self.setWindowTitle('Crop layout')
        self.resize(QSize(1100, 690).boundedTo(self.screen().availableGeometry().size() - QSize(60, 90)))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(12)
        top = QHBoxLayout()
        title = QLabel('Crop layout')
        title.setObjectName('title')
        top.addWidget(title)
        target = QLabel(self.fontMetrics().elidedText(scope, Qt.ElideRight, 180))
        target.setObjectName('subtitle')
        top.addWidget(target)
        top.addStretch()
        self.edit_overlay = False
        self.modes = {}
        self.group = QButtonGroup(self)
        for mode, name in MODES.items():
            button = ActionButton(name, mode)
            button.setCheckable(True)
            button.setStyleSheet(
                'QPushButton:checked { background:#173941; border-color:#58dbe0; color:#aff7fa; }'
            )
            button.setAutoDefault(False)
            button.clicked.connect(lambda _, m=mode: self.switch_mode(m))
            if mode == 'combined':
                button.setToolTip('Stack a second panel and float an overlay on top')
            self.group.addButton(button)
            self.modes[mode] = button
            top.addWidget(button)
        outer.addLayout(top)
        self.layer_bar = QWidget()
        layer_row = QHBoxLayout(self.layer_bar)
        layer_row.setContentsMargins(0, 0, 0, 0)
        layer_row.addWidget(QLabel('Edit region'))
        self.panel_button = ActionButton('Stacked panel', 'stack')
        self.overlay_button = ActionButton('Floating overlay', 'overlay')
        for widget in self.panel_button, self.overlay_button:
            widget.setCheckable(True)
            widget.setAutoDefault(False)
            widget.setStyleSheet(
                'QPushButton:checked {background:#443925; border-color:#ffca62; color:#ffe4ae;}'
            )
            layer_row.addWidget(widget)
        self.panel_button.clicked.connect(lambda: self.choose_layer(False))
        self.overlay_button.clicked.connect(lambda: self.choose_layer(True))
        layer_row.addStretch()
        outer.addWidget(self.layer_bar)
        views = QHBoxLayout()
        views.setSpacing(14)
        self.source = LayoutView(self, False)
        self.output = LayoutView(self, True)
        for view, text, stretch in [
            (self.source, 'SOURCE', 7),
            (self.output, 'OUTPUT PREVIEW', 5 if ratio >= 1 else 3),
        ]:
            column = QVBoxLayout()
            label = QLabel(text)
            label.setObjectName('section')
            heading = QHBoxLayout()
            heading.addWidget(label)
            heading.addStretch()
            if view is self.source:
                for name, color in [('Main crop', CYAN), ('Detail', GOLD)]:
                    item = QLabel(name)
                    item.setStyleSheet(f'color:{color.name()};font-size:12px;')
                    heading.addWidget(item)
                    if color == GOLD:
                        self.legend = item
            column.addLayout(heading)
            column.addWidget(view, 1)
            views.addLayout(column, stretch)
        outer.addLayout(views, 1)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        outer.addWidget(self.hint)
        bottom = QHBoxLayout()
        self.swap = QPushButton()
        self.swap.clicked.connect(
            lambda: self.set_value(replace(self.value, above=not self.value.above))
        )
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName('Detail size')
        self.slider.valueChanged.connect(self.change_size)
        self.slider.setMaximumWidth(240)
        self.label = QLabel()
        for widget in self.swap, self.label, self.slider:
            bottom.addWidget(widget)
        bottom.addStretch()
        for text, action in [
            ('Reset', self.reset),
            ('Cancel', self.reject),
            ('Apply layout', self.accept),
        ]:
            button = QPushButton(text)
            button.clicked.connect(action)
            button.setAutoDefault(False)
            if text == 'Apply layout':
                button.setObjectName('primary')
                button.setDefault(True)
            bottom.addWidget(button)
        outer.addLayout(bottom)
        self.set_value(value)

    @property
    def active(self):
        if self.value.mode == 'combined':
            return self.value.layers[int(self.edit_overlay)]
        return self.value

    def choose_layer(self, overlay):
        self.edit_overlay = overlay
        self.set_value(self.value)

    def switch_mode(self, mode):
        if mode == 'combined' and self.value.mode != 'combined':
            self.edit_overlay = self.value.mode == 'stack'
        self.set_value(self.value.with_mode(mode))

    def set_active(self, layer):
        self.set_value(layer.with_mode(self.value.mode))

    def reset(self):
        self.set_value(Layout(mode=self.value.mode))

    def change_size(self, percent):
        layer = self.active
        if layer.mode == 'stack':
            self.set_active(replace(layer, share=percent / 100))
        else:
            self.set_active(replace(layer, inset=(*layer.inset[:2], percent / 100)))

    def set_value(self, value):
        self.value = value
        self.modes[value.mode].setChecked(True)
        self.layer_bar.setVisible(value.mode == 'combined')
        self.panel_button.setChecked(not self.edit_overlay)
        self.overlay_button.setChecked(self.edit_overlay)
        value = self.active
        stack = value.mode == 'stack'
        self.legend.setVisible(value.mode != 'single')
        self.swap.setVisible(stack)
        self.swap.setText('Move below' if value.above else 'Move above')
        self.slider.setVisible(value.mode != 'single')
        self.label.setVisible(value.mode != 'single')
        with QSignalBlocker(self.slider):
            self.slider.setRange(*((15, 80) if stack else (5, 100)))
            self.slider.setValue(round(100 * (value.share if stack else value.inset[2])))
        self.label.setText(('Height' if stack else 'Width') + f'  {self.slider.value()}%')
        self.hint.setText(
            {
                'single': 'The cyan frame follows your crop and keyframes. Use Frame crop in the editor to adjust it.',
                'overlay': 'Draw around a detail in the source. Alt+drag a gold grip in either view to resize from the center.',
                'stack': 'Draw around a detail in the source. Alt+drag a grip to resize from the center. Drag the divider to adjust the split.',
            }[value.mode]
        )
        self.source.update()
        self.output.update()
