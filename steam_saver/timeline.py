"""Separate lanes keep scrubbing, draft selection and output editing unambiguous."""

import math
from bisect import bisect_right
from itertools import pairwise

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .audio import columns
from .edit import timecode
from .handles import ResizeDrag
from .placement import allowed_offsets, closest_offset, section_offsets, shifted_bounds

CYAN = '#61dce7'
GREEN = '#70e0b2'
GOLD = '#ffc66a'
PIN = '#88caff'
PURPLE = '#ce9aff'
GRIP = 14
DRAFT = 78
OUTPUT = 117
HEIGHT = 32


def frame_step(frames, keys, position, direction, fps):
    """Return the exact edit time and a separate, safe seek inside the decoded frame."""
    epsilon = 0.0006
    i = bisect_right(frames, position + epsilon) - 1
    on_key = any(abs(t - position) < 1e-6 for _, t in keys)
    if on_key and 0 <= i < len(frames) - 1 and position > (frames[i] + frames[i + 1]) / 2:
        i += 1
    i += direction
    if 0 <= i < len(frames) and abs(frames[i] - position) < 3 / fps:
        start = frames[i]
        end = frames[i + 1] if i + 1 < len(frames) else start + 1 / fps
        previous = frames[i - 1] if i else start - 1 / fps
    else:
        index = round(position * fps) if on_key else math.floor((position + epsilon) * fps)
        start = (index + direction) / fps
        previous, end = start - 1 / fps, start + 1 / fps
    # Retiming or dragging can put a key between source timestamps. Visit it
    # at its stored time instead of merely highlighting a nearby frame.
    edge = (start + (end if direction > 0 else previous)) / 2
    candidates = (
        t for _, t in keys if (t - position) * direction > 1e-6 and (t - edge) * direction <= 0
    )
    target = min(candidates, key=lambda t: abs(t - position), default=start)
    return target, (start + end) / 2


def resize_span(original, dx, left, low, high, minimum, centered):
    a, b = original
    if centered:
        # Both ends stop as soon as either hits a boundary.
        growth = min(a - low, high - b, max((minimum - (b - a)) / 2, -dx if left else dx))
        return max(low, a - growth), min(high, b + growth)
    if left:
        return max(low, min(b - minimum, a + dx)), b
    return a, min(high, max(a + minimum, b + dx))


def draw_pin(p, x, y, scale=1):
    p.save()
    p.translate(x, y)
    p.scale(scale, scale)
    path = QPainterPath(QPointF(0, 7))
    path.cubicTo(-1, 5, -5.5, 1, -5.5, -1.5)
    path.cubicTo(-5.5, -8.8, 5.5, -8.8, 5.5, -1.5)
    path.cubicTo(5.5, 1, 1, 5, 0, 7)
    path.addEllipse(QPointF(0, -1.7), 2, 2)
    p.fillPath(path, QColor(PIN))
    p.restore()


def draw_marker(p, x, y, kind):
    p.setPen(Qt.NoPen)
    if kind == 'Screenshot':
        p.setBrush(QColor(PURPLE))
        p.drawRoundedRect(QRectF(x - 6, y - 4, 12, 9), 2, 2)
        p.drawRect(QRectF(x - 3, y - 6, 6, 3))
        p.setBrush(QColor('#171f2d'))
        p.drawEllipse(QPointF(x, y), 2.4, 2.4)
    else:
        draw_pin(p, x, y)


class Timeline(QWidget):
    keyPicked = Signal(object, object)
    keySelectionChanged = Signal()
    keysMoved = Signal(object, object)
    keyMenu = Signal(object, object)
    rename = Signal(int)
    menu = Signal(int, object)
    seek = Signal(float)
    markerClicked = Signal(float)
    hint = Signal(str)
    selectionChanged = Signal(float, float)
    sectionChanged = Signal(int, float, float)
    sectionSelected = Signal(int, object, int)
    sectionsMoved = Signal(object)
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
        self.peaks = None
        self.wave_cache = None
        self.sections = []
        self.keys = []
        self.key_clips = []
        self.key_links = []
        self.key_frames = {}
        self.key_draft = None
        self.copy_bounds = None
        self.copy_group = ()
        self.copy_keys = ()
        self.selected_keys = set()
        self.key_anchor = None
        self.key_mode = False
        self.names = []
        self.active = -1
        self.markers = []
        self.position = 0
        self.zoom = 1
        self.offset = 0
        self.resizing = ResizeDrag(self, self.apply_drag)
        self.drag = None
        self.frame = 1 / 60
        self.precision = 1.0

    @property
    def active(self):
        return self._active

    @active.setter
    def active(self, index):
        self.select_sections(index)

    def select_sections(self, index, rows=None, anchor=None):
        self._active = index
        self.section_anchor = index if anchor is None else anchor
        self.selected_sections = set(rows) if rows is not None else ({index} if index >= 0 else set())

    def pick_sections(self, index, modifiers):
        rows = self.selected_sections.copy()
        anchor = self.section_anchor
        self.collapse_click = False
        if modifiers & Qt.ShiftModifier and 0 <= anchor < len(self.sections):
            order = sorted(range(len(self.sections)), key=self.sections.__getitem__)
            left, right = sorted((order.index(anchor), order.index(index)))
            rows = set(order[left : right + 1])
        elif modifiers & Qt.ControlModifier:
            rows.symmetric_difference_update([index])
            if index not in rows:
                index = min(rows, default=-1)
            anchor = index
        elif index in rows and len(rows) > 1:
            self.collapse_click = True
        else:
            rows, anchor = {index}, index
        self.select_sections(index, rows, anchor)
        self.sectionSelected.emit(index, rows, anchor)

    @property
    def span(self):
        return self.duration / self.zoom

    def x(self, t):
        return 18 + (t - self.offset) / self.span * max(1, self.width() - 36)

    def time(self, x):
        return min(self.duration, max(0, self.offset + (x - 18) / max(1, self.width() - 36) * self.span))

    def fit_kept(self):
        if not self.sections:
            return
        a = min(x for x, _ in self.sections)
        b = max(y for _, y in self.sections)
        self.fit_range(a, b)

    def fit_range(self, a, b):
        span = min(self.duration, max(4 * self.frame, (b - a) * 1.12))
        self.zoom = self.duration / span
        self.offset = max(0, min(self.duration - span, (a + b - span) / 2))
        self.viewChanged.emit()
        self.update()

    def set_keys(self, sections):
        self.key_clips = [(s.uid, s.start, s.end) for s in sections]
        self.key_frames = {(s.uid, k[0]): k[1:] for s in sections for k in s.editable_keys}
        self.display_keys(self.key_frames)
        self.selected_keys.intersection_update(self.keys)
        if self.key_anchor not in self.keys:
            self.key_anchor = None
        self.update()

    def display_keys(self, frames):
        self.keys = sorted(frames, key=lambda item: item[1])
        self.key_links = [
            (a, b)
            for a, b in pairwise(self.keys)
            if a[0] == b[0]
            and all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(frames[a], frames[b]))
        ]

    def clear_key_selection(self):
        self.key_mode = False
        self.key_anchor = None
        if self.selected_keys:
            self.selected_keys.clear()
            self.keySelectionChanged.emit()
        self.update()

    def deselect_distant_keys(self, position):
        # A keyboard seek should not leave Delete targeting an off-screen key.
        # Keep key mode until the user explicitly selects a new range or section.
        if self.selected_keys and all(abs(t - position) > 1e-6 for _, t in self.selected_keys):
            self.selected_keys.clear()
            self.key_anchor = None
            self.update()

    def begin_key_drag(self, key, selected, x):
        self.drag = 'key'
        self.press_x = x
        self.drag_key = key
        self.moving_keys = selected
        self.original_keys = self.keys.copy()
        self.key_shift = 0
        self.delta = 0
        self.drag_started = False
        bounds = {uid: (start, end) for uid, start, end in self.key_clips}
        low = max(bounds[uid][0] - t for uid, t in selected)
        high = min(bounds[uid][1] - self.frame - t for uid, t in selected)
        fixed = set(self.keys) - selected
        blocked = (
            (other - t - self.frame, other - t + self.frame)
            for uid, t in selected
            for owner, other in fixed
            if owner == uid
        )
        self.key_offsets = allowed_offsets(min(0, low), max(0, high), blocked)

    def preview_keys(self, mapping):
        # Recompute neighbors while crossing a key, including any newly matching framing.
        self.display_keys(
            {
                new: self.key_frames[key]
                for key in self.original_keys
                if (new := mapping.get(key, key)) is not None
            }
        )

    def move_keys(self, x, dt):
        self.delta += dt
        if not self.drag_started:
            if abs(x - self.press_x) < 3:
                return
            self.drag_started = True
            self.selected_keys = self.moving_keys.copy()
            self.key_anchor = self.drag_key
            self.editStarted.emit()
            self.setCursor(Qt.ClosedHandCursor)
        desired = round(self.delta / self.frame) * self.frame
        self.key_shift = (closest_offset(self.key_offsets, desired) or 0) if desired else 0
        self.key_mapping = {key: (key[0], key[1] + self.key_shift) for key in self.moving_keys}
        self.preview_keys(self.key_mapping)
        self.selected_keys = set(self.key_mapping.values())
        t = self.key_mapping[self.drag_key][1]
        self.hint.emit(f'Crop key at {timecode(t, True)}. Hold Shift for fine control')
        self.preview.emit(t, round(self.x(t)))
        self.update()

    def key_at(self, x, y):
        if abs(y - (OUTPUT + HEIGHT - 9)) <= 10:
            return min(
                (k for k in self.keys if abs(self.x(k[1]) - x) <= 8),
                key=lambda k: abs(self.x(k[1]) - x),
                default=None,
            )

    def boundary(self, position, direction=0):
        """Find the nearest kept edge in source time, regardless of export order."""
        edges = (edge for section in self.sections for edge in section)
        if direction:
            edges = (edge for edge in edges if (edge - position) * direction > 1e-8)
        return min(edges, key=lambda edge: (abs(edge - position), edge), default=None)

    def scrub_time(self, position, modifiers, seconds_per_pixel):
        # Keep the raw drag position independent so the cursor can leave a snap.
        if modifiers & Qt.ControlModifier:
            edge = self.boundary(position)
            if edge is not None and abs(edge - position) <= 12 * seconds_per_pixel:
                return edge
        return position

    def seek_scrub(self, event):
        scale = self.span / max(1, self.width() - 36)
        self.seek.emit(self.scrub_time(self.scrub, event.modifiers(), scale))

    def set_zoom(self, zoom, anchor=None):
        follow_playhead = anchor is None
        anchor = self.position if follow_playhead else anchor
        fraction = max(0, min(1, (anchor - self.offset) / self.span))
        if follow_playhead and (fraction < 0.1 or fraction > 0.9):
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
        if self.peaks and width > 0:
            cache = (id(self.peaks), self.offset, self.span, width)
            if cache != self.wave_cache:
                self.wave_cache = cache
                self.wave = list(columns(self.peaks, self.offset, self.span, width))
            p.setPen(QColor('#80c4d2'))
            for x, h in enumerate(self.wave, 18):
                p.drawLine(QPointF(x, 59 - h), QPointF(x, 59 + h))
        else:
            p.drawText(QRectF(18, 48, width, 23), Qt.AlignCenter, 'SCRUB')
        for i, (a, b) in enumerate(self.sections):
            x = self.x(a)
            size = max(2, self.x(b) - x)
            rect = QRectF(x, OUTPUT, size, HEIGHT)
            p.fillRect(rect, QColor('#267963' if i in self.selected_sections else '#1c574e'))
            p.fillRect(QRectF(x, OUTPUT, size, 2), QColor(GREEN))
            if i in self.selected_sections:
                p.fillRect(QRectF(x, OUTPUT + HEIGHT - 2, size, 2), QColor(GREEN))
            p.fillRect(QRectF(x, OUTPUT, 1, HEIGHT), QColor('#0d141e'))
            if size > 40:
                p.setPen(QColor('#cef6e7'))
                title = self.names[i] if i < len(self.names) else f'{i + 1:02}'
                p.drawText(
                    rect.adjusted(8, -6 if self.keys else 0, -3, -6 if self.keys else 0),
                    Qt.AlignVCenter,
                    p.fontMetrics().elidedText(title, Qt.ElideRight, int(size) - 12),
                )
        for left, right in self.key_links:
            if self.key_draft in (left, right):
                continue
            x, end = self.x(left[1]), self.x(right[1])
            y = OUTPUT + HEIGHT - 9
            p.fillRect(QRectF(x, y - 2, end - x, 4), QColor('#624f23'))
            p.fillRect(QRectF(x, y - 1, end - x, 2), QColor('#ffdb42'))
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
            draw_marker(p, x, 38 if kind == 'Screenshot' else 25, kind)
        x = self.x(self.position)
        if 17 <= x <= self.width() - 17:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#f6f9ff'))
            p.drawPolygon(QPolygonF([QPointF(x - 6, 47), QPointF(x + 6, 47), QPointF(x, 55)]))
            p.fillRect(QRectF(x - 1, 48, 2, 105), QColor('#f6f9ff'))

        for key in self.keys:
            x, y = self.x(key[1]), OUTPUT + HEIGHT - 9
            if 17 <= x <= self.width() - 17:
                selected = key in self.selected_keys
                r = 7 if selected else 5
                p.setPen(QColor('#ffffff' if selected else '#43350d'))
                p.setBrush(QColor('#ffdb42'))
                p.drawPolygon(
                    QPolygonF(
                        [QPointF(x - r, y), QPointF(x, y - r), QPointF(x + r, y), QPointF(x, y + r)]
                    )
                )

        if self.copy_bounds or self.copy_keys or self.copy_group:
            self.paint_copy(p)

    def paint_copy(self, p):
        p.setClipRect(QRectF(18, OUTPUT - 1, self.width() - 36, HEIGHT + 2))
        for a, b in [self.copy_bounds] if self.copy_bounds else self.copy_group:
            rect = QRectF(self.x(a), OUTPUT + 1, max(2, self.x(b) - self.x(a)), HEIGHT - 2)
            p.fillRect(rect, QColor(39, 158, 127, 175))
            p.setPen(QPen(QColor('#afffdd'), 1.5, Qt.DashLine))
            p.drawRect(rect)
            if rect.width() > 45:
                p.setPen(Qt.white)
                p.drawText(rect, Qt.AlignCenter, 'Copy')
        p.setBrush(QColor('#ffdb42'))
        p.setPen(QPen(QColor('#fffadd'), 1.5))
        for t in self.copy_keys:
            x, y = self.x(t), OUTPUT + HEIGHT - 9
            p.drawLine(QPointF(x, OUTPUT), QPointF(x, y - 7))
            p.drawPolygon(
                QPolygonF([QPointF(x - 7, y), QPointF(x, y - 7), QPointF(x + 7, y), QPointF(x, y + 7)])
            )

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
        if self.key_at(x, y):
            return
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
        key = self.key_at(x, y)
        if key and button in (Qt.LeftButton, Qt.RightButton):
            self.key_mode = True
            if button == Qt.RightButton:
                if key not in self.selected_keys:
                    self.selected_keys = {key}
                    self.key_anchor = key
                self.keyMenu.emit(key, event.globalPosition().toPoint())
            else:
                drag_set = self.selected_keys.copy() if key in self.selected_keys else {key}
                if event.modifiers() & Qt.ShiftModifier and self.key_anchor in self.keys:
                    i, j = sorted((self.keys.index(key), self.keys.index(self.key_anchor)))
                    self.selected_keys = set(self.keys[i : j + 1])
                elif event.modifiers() & Qt.ControlModifier:
                    self.selected_keys.symmetric_difference_update([key])
                    self.key_anchor = key
                else:
                    self.selected_keys = {key}
                    self.key_anchor = key
                if key in self.selected_keys:
                    self.keyPicked.emit(key, event.modifiers())
                    if event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier):
                        drag_set = self.selected_keys.copy()
                    self.begin_key_drag(key, drag_set, x)
                else:
                    self.keySelectionChanged.emit()
            self.update()
            return
        self.clear_key_selection()
        action, index = self.hit(x, y)
        if button == Qt.RightButton:
            if index >= 0:
                self.menu.emit(index, event.globalPosition().toPoint())
            return
        if (
            button == Qt.LeftButton
            and event.modifiers() & Qt.ShiftModifier
            and index < 0
            and action not in ('start', 'end')
            and not (47 <= y <= 71 and abs(x - self.x(self.position)) <= 8)
        ):
            self.editStarted.emit()
            self.drag, self.index = 'select', -1
            self.anchor = self.time(x)
            self.original = self.selection
            self.delta = 0
        elif action != 'seek' and button == Qt.LeftButton:
            self.editStarted.emit()
            self.drag, self.index = action, index
            if action in ('start', 'end'):
                self.resizing.begin(event.modifiers())
            self.delta = 0
            self.original = self.working = self.selection if index < 0 else self.sections[index]
            self.low, self.high = 0, self.duration
            if index >= 0:
                a, b = self.original
                self.low = max((y for x, y in self.sections if y <= a), default=0)
                self.high = min((x for x, y in self.sections if x >= b), default=self.duration)
                if action == 'move':
                    self.pick_sections(index, event.modifiers())
                    if index not in self.selected_sections:
                        self.drag = None
                        self.previewEnded.emit()
                        self.update()
                        return
                    self.moving_sections = {i: self.sections[i] for i in self.selected_sections}
                    self.stationary = [
                        s for i, s in enumerate(self.sections) if i not in self.moving_sections
                    ]
                    self.move_offsets = section_offsets(
                        self.moving_sections.values(), self.stationary, self.duration
                    )
                else:
                    self.active = index
                    self.sectionSelected.emit(index, {index}, index)
                self.original_keys = self.keys.copy()
            self.setCursor(Qt.ClosedHandCursor)
            self.show_preview()
        elif button == Qt.LeftButton:
            marker = self.marker_at(x, y)
            self.drag = 'seek'
            self.scrub = self.time(x)
            if marker:
                self.scrub = marker[0]
                self.markerClicked.emit(marker[0])
            else:
                if abs(x - self.x(self.position)) <= 8 and 47 <= y <= 71:
                    self.scrub = self.position
                self.seek_scrub(event)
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
            key = self.key_at(x, y)
            if key:
                self.setCursor(Qt.PointingHandCursor)
                self.setToolTip(
                    f'Crop key at {timecode(key[1], True)}\nDrag to move. Shift selects a range. Ctrl toggles a key. Press T or right-click for easing.'
                )
                return
            action, index = self.hit(x, y)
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
                        'Shift-click selects a range. Ctrl-click toggles a section. Drag to move the group.'
                        if index >= 0 and action == 'move'
                        else 'Drag to move or resize. Alt resizes from the center. Shift for fine control'
                        if action != 'seek'
                        else 'Drag to scrub. Ctrl snaps to section edges. Shift+drag to select. Wheel to zoom'
                    )
                )
            return
        step = self.span / max(1, self.width() - 36)
        if event.modifiers() & Qt.ShiftModifier and self.drag != 'select':
            step = min(step * 0.5, min(step / 10, self.frame) * self.precision)
        dt = (x - self.last_x) * step
        self.last_x = x
        if self.drag == 'key':
            self.move_keys(x, dt)
            return
        if self.drag == 'pan':
            self.offset = max(0, min(self.duration - self.span, self.offset - dt))
            self.viewChanged.emit()
            self.update()
            return
        if self.drag == 'seek':
            self.scrub = max(0, min(self.duration, self.scrub + dt))
            self.seek_scrub(event)
            return
        self.delta += dt
        if self.resizing.active:
            self.resizing.update(self.delta, event.modifiers())
        else:
            self.apply_drag(self.delta)

    def apply_drag(self, delta, centered=False):
        a, b = self.original
        if self.drag in ('start', 'end'):
            a, b = resize_span(
                self.original,
                delta,
                self.drag == 'start',
                self.low,
                self.high,
                min(self.frame, b - a),
                centered,
            )
        elif self.drag == 'move':
            if self.index >= 0:
                delta = closest_offset(self.move_offsets, delta) or 0
                bounds = shifted_bounds(
                    self.moving_sections.values(), self.stationary, self.duration, delta
                )
                for i, span in zip(self.moving_sections, bounds):
                    self.sections[i] = span
                a, b = self.sections[self.index]
                self.collapse_click = False
            else:
                delta = max(self.low - a, min(self.high - b, delta))
                a, b = max(self.low, a + delta), min(self.high, b + delta)
        else:
            a, b = sorted((self.anchor, self.time(self.last_x)))
            if b - a < 0.001:
                return
        self.working = a, b
        if self.index >= 0:
            self.sections[self.index] = self.working
            if self.drag == 'move':
                offsets = {
                    self.key_clips[i][0]: self.sections[i][0] - original[0]
                    for i, original in self.moving_sections.items()
                    if i < len(self.key_clips)
                }
                self.preview_keys(
                    {
                        (uid, t): (uid, t + offsets[uid])
                        for uid, t in self.original_keys
                        if uid in offsets
                    }
                )
            elif self.index < len(self.key_clips):
                uid = self.key_clips[self.index][0]
                self.preview_keys(
                    {key: None for key in self.original_keys if key[0] == uid and not a <= key[1] < b}
                )
            self.viewChanged.emit()
        self.selectionChanged.emit(a, b)
        self.show_preview()
        self.update()

    def mouseReleaseEvent(self, event):
        if not self.drag:
            return
        button = Qt.MiddleButton if self.drag == 'pan' else Qt.LeftButton
        if event.button() == button:
            self.finish_drag()
            if self.key_at(*event.position().toTuple()):
                self.setCursor(Qt.PointingHandCursor)

    def finish_drag(self):
        self.resizing.stop()
        if self.drag == 'key':
            if self.drag_started and self.key_shift:
                self.keysMoved.emit(self.key_mapping, self.drag_key)
        elif self.drag == 'move' and self.index >= 0 and len(self.moving_sections) > 1:
            if self.original != self.working:
                self.sectionsMoved.emit({i: self.sections[i] for i in self.moving_sections})
            elif self.collapse_click:
                self.active = self.index
                self.sectionSelected.emit(self.index, {self.index}, self.index)
        elif (
            self.drag not in ('select', 'seek', 'pan')
            and self.index >= 0
            and self.original != self.working
        ):
            self.sectionChanged.emit(self.index, *self.working)
        self.drag = None
        self.previewEnded.emit()
        self.hint.emit('')
        self.unsetCursor()
        self.update()

    def tune(self, event):
        if event.modifiers() & Qt.ShiftModifier:
            factor = 2 ** max(-4, min(4, event.angleDelta().y() / 120))
            self.precision = max(1 / 32, min(16, self.precision * factor))
            self.hint.emit(f'Fine drag speed   {self.precision:g}×  ·  Shift + wheel to adjust')
        event.accept()

    def wheelEvent(self, event):
        self.scroll_view(event, self.time(event.position().x()))

    def scroll_view(self, event, anchor):
        if self.drag:
            self.tune(event)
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
            if not self.offset <= anchor <= self.offset + self.span:
                self.offset = max(0, min(self.duration - self.span, anchor - self.span / 2))
            self.set_zoom(self.zoom * (1.4 if event.angleDelta().y() > 0 else 1 / 1.4), anchor)
        event.accept()


class Overview(QWidget):
    """The handles delimit the visible interval in full-recording coordinates."""

    def __init__(self, timeline):
        super().__init__()
        self.timeline = timeline
        self.resizing = ResizeDrag(self, self.apply_drag)
        timeline.viewChanged.connect(self.update)
        self.setFixedHeight(20)
        self.setMouseTracking(True)
        self.drag = None
        self.setAccessibleName('Timeline zoom and pan')
        self.setToolTip(
            'Scroll to zoom at the pointer or drag the edges. Alt keeps the center fixed. Drag the middle to pan. Right-click or double-click to fit'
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
        t = self.timeline
        scale = max(1, self.width() - 36) / t.duration
        p.fillRect(18, 5, self.width() - 36, 10, QColor('#334050'))
        for start, end in t.sections:
            p.fillRect(
                QRectF(18 + start * scale, 5, max(1, (end - start) * scale - 1), 10), QColor('#338e75')
            )
        for x, y in ((18, a), (b, self.width() - 18)):
            p.fillRect(QRectF(x, 5, y - x, 10), QColor(0, 0, 0, 100))
        p.setPen(QColor('#93c4d6'))
        p.drawRect(QRectF(a, 3, max(1, b - a), 14))
        p.setPen(Qt.NoPen)
        for pos, kind, _ in t.markers:
            x = 18 + pos * scale
            if kind == 'Screenshot':
                p.fillRect(QRectF(x - 1.5, 10, 3, 6), QColor(PURPLE))
            else:
                draw_pin(p, x, 6, 0.6)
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
        self.travel = 0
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
        if self.drag in ('left', 'right'):
            self.resizing.begin(event.modifiers())
        self.setCursor(Qt.ClosedHandCursor if self.drag == 'move' else Qt.SizeHorCursor)

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if not self.drag:
            self.setCursor(Qt.SizeHorCursor if self.hit(x) in ('left', 'right') else Qt.OpenHandCursor)
            return
        t = self.timeline
        delta = x - self.origin
        self.origin = x
        self.travel += delta * (
            min(0.5, t.precision / 10) if event.modifiers() & Qt.ShiftModifier else 1
        )
        dx = self.travel * t.duration / max(1, self.width() - 36)
        if self.resizing.active:
            self.resizing.update(dx, event.modifiers())
        else:
            self.apply_drag(dx)

    def apply_drag(self, dx, centered=False):
        t = self.timeline
        a, b = self.initial
        if self.drag == 'move':
            dx = max(-a, min(t.duration - b, dx))
            a, b = a + dx, b + dx
        else:
            a, b = resize_span(
                self.initial, dx, self.drag == 'left', 0, t.duration, min(2, t.duration / 200), centered
            )
        t.offset = a
        t.zoom = max(1, t.duration / (b - a))
        t.viewChanged.emit()
        t.update()

    def wheelEvent(self, event):
        if self.drag:
            self.timeline.tune(event)
        else:
            t = self.timeline
            anchor = (event.position().x() - 18) * t.duration / max(1, self.width() - 36)
            t.scroll_view(event, max(0, min(t.duration, anchor)))

    def mouseReleaseEvent(self, event):
        self.resizing.stop()
        self.timeline.hint.emit('')
        self.drag = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event):
        self.reset()

    def reset(self):
        self.resizing.stop()
        self.drag = None
        self.timeline.set_zoom(1)
        self.unsetCursor()
