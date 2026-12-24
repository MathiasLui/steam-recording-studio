"""Choose and preview motion across one or more crop transitions."""

from itertools import pairwise

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .edit import ADJUSTABLE, EASING, interpolate, timecode
from .widgets import ActionButton


def transitions(sections, selection):
    """Group each interval by its selected endpoints, never crossing a cut."""
    groups = {name: [] for name in ('Before', 'Between', 'After', 'Both')}
    for clip in sections:
        for i, (left, right) in enumerate(pairwise(clip.keys)):
            after = (clip.uid, left[0]) in selection
            before = (clip.uid, right[0]) in selection
            if not (after or before):
                continue
            interval = clip, i
            groups['Both'].append(interval)
            if before:
                groups['Before'].append(interval)
            if after:
                groups['After'].append(interval)
            if before and after:
                groups['Between'].append(interval)
    return groups


def default_side(groups, count):
    if groups['Between']:
        return 'Between'
    if count > 1 and groups['Before'] and groups['After']:
        return 'Both'
    return 'After' if groups['After'] else 'Before'


class CurveGraph(QWidget):
    """Normalized time runs left to right and motion progress runs bottom to top."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(78)
        self.setAccessibleName('Easing graph')
        self.setToolTip('Time runs left to right. A steeper curve means faster motion.')
        self.curves = ()

    def set_curves(self, curves):
        unique = tuple(dict.fromkeys(curves))
        if self.curves != unique:
            self.curves = unique
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor('#0d1722'))
        p.setPen(QColor('#2c4152'))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
        plot = QRectF(self.rect()).adjusted(10, 9, -10, -9)

        def at(x, y):
            return QPointF(plot.left() + x * plot.width(), plot.bottom() - y * plot.height())

        p.setBrush(Qt.NoBrush)
        p.setPen(QColor('#213242'))
        for step in (0.25, 0.5, 0.75):
            p.drawLine(at(step, 0), at(step, 1))
            p.drawLine(at(0, step), at(1, step))
        p.setPen(QPen(QColor('#567285'), 1, Qt.DashLine))
        p.drawLine(at(0, 0), at(1, 1))
        for index, curve in enumerate(self.curves):
            line = QPainterPath(at(0, 0))
            if curve[0] == 'hold':
                line.lineTo(at(1, 0))
                line.lineTo(at(1, 1))
            else:
                for i in range(1, 101):
                    line.lineTo(at(i / 100, interpolate(curve, i / 100)))
            color = ('#62e3ed', '#ce9aff', '#88caff', '#70e0b2')[index % 4]
            p.setPen(QPen(QColor(color), 2))
            p.drawPath(line)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#ffdb42'))
        for end in (0, 1):
            p.drawEllipse(at(end, end), 3, 3)


class MotionMenu(QMenu):
    """Number bindings are local to the open popup."""

    def __init__(self, parent, title, mode, enabled):
        super().__init__(parent)
        self.setMinimumWidth(212)
        self.addAction(title).setEnabled(False)
        self.addSeparator()
        self.choices = {}
        for number, (name, label) in enumerate(EASING.items(), 1):
            action = self.addAction(f'{label}\t{number}')
            action.setData(name)
            action.setCheckable(True)
            action.setChecked(name == mode)
            action.setEnabled(enabled)
            self.choices[int(Qt.Key_0) + number] = action

    def keyPressEvent(self, event):
        action = self.choices.get(event.key())
        if action and action.isEnabled():
            self.close()
            action.trigger()
            return
        super().keyPressEvent(event)


class MotionEditor(QWidget):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.selection = set()
        self.side = None
        self.mode = None
        self.targets = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.sides = QButtonGroup(self)
        row = QHBoxLayout()
        row.setSpacing(3)
        for label, tip in [
            ('Before', 'Motion arriving at each selected key'),
            ('Between', 'Only transitions with both endpoints selected'),
            ('After', 'Motion leaving each selected key'),
            ('Both', 'Motion on both sides of each selected key'),
        ]:
            button = QPushButton(label)
            button.setObjectName('toggle')
            button.setStyleSheet(
                'QPushButton {padding: 4px 3px;}'
                'QPushButton#toggle:disabled {color:#687e92; border-color:#263748;}'
            )
            button.setToolTip(tip)
            button.setCheckable(True)
            self.sides.addButton(button)
            row.addWidget(button, 1)
        self.sides.buttonClicked.connect(lambda button: self.choose_side(button.text()))
        layout.addLayout(row)
        self.summary = QLabel()
        self.summary.setObjectName('subtitle')
        layout.addWidget(self.summary)
        self.mode_button = ActionButton('Easing', 'curve', key='T', color='#62e3ed')
        self.mode_button.setToolTip('Choose easing for the highlighted transitions (T)')
        self.mode_button.clicked.connect(self.open_menu)
        layout.addWidget(self.mode_button)
        self.graph = CurveGraph()
        layout.addWidget(self.graph)
        row = QHBoxLayout()
        row.addWidget(QLabel('Strength'))
        self.strength = QSlider(Qt.Horizontal)
        self.strength.setAccessibleName('Easing strength')
        self.strength.setRange(0, 200)
        self.strength.setToolTip('0% is linear, 100% is standard easing and 200% is strongest.')
        self.strength.sliderPressed.connect(panel.begin)
        self.strength.sliderReleased.connect(panel.window.end_change)
        self.strength.valueChanged.connect(lambda value: panel.apply_easing(strength=value / 100))
        row.addWidget(self.strength, 1)
        self.amount = QLabel()
        self.amount.setMinimumWidth(45)
        self.amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.amount)
        layout.addLayout(row)

    def choose_side(self, side):
        self.side = side
        self.sync(self.selection)

    def sync(self, selection):
        groups = transitions(self.panel.window.edit.sections, selection) if selection else {}
        if selection != self.selection or not groups.get(self.side):
            self.side = default_side(groups, len(selection)) if selection else None
        self.selection = set(selection)
        self.targets = groups.get(self.side, [])
        self.setVisible(bool(self.targets))
        if not self.targets:
            self.mode = None
            return
        for button in self.sides.buttons():
            name = button.text()
            button.setVisible(name != 'Between' or len(selection) > 1)
            button.setEnabled(
                bool(groups[name]) and (name != 'Both' or bool(groups['Before'] and groups['After']))
            )
            button.setChecked(name == self.side)
        if len(self.targets) == 1:
            clip, i = self.targets[0]
            text = f'{timecode(clip.keys[i][0], True)}  →  {timecode(clip.keys[i + 1][0], True)}'
        else:
            text = f'{len(self.targets)} transitions'
        self.summary.setText(text)
        curves = [clip.curve(i) for clip, i in self.targets]
        self.graph.set_curves(curves)
        modes = {c[0] for c in curves}
        self.mode = next(iter(modes)) if len(modes) == 1 else None
        self.mode_button.setText(EASING.get(self.mode, 'Mixed easing'))
        values = {round(c[3] * 100) for c in curves if c[0] in ADJUSTABLE}
        self.strength.setEnabled(bool(values))
        value = next(iter(values)) if len(values) == 1 else 100
        with QSignalBlocker(self.strength):
            self.strength.setValue(value)
        self.amount.setText('Mixed' if len(values) > 1 else f'{value}%' if values else '—')

    def open_menu(self):
        point = self.mode_button.mapToGlobal(self.mode_button.rect().bottomLeft())
        self.popup(point)

    def popup(self, point, *, remove=False):
        selection = self.selection.copy()
        count = len(selection)
        title = f'{self.side} {count} selected keys' if count > 1 else f'{self.side} selected key'
        if self.side == 'Both':
            title = f'Both sides of {count} keys' if count > 1 else 'Both sides of selected key'
        if not self.targets:
            title = 'No neighboring keys'
        menu = MotionMenu(self, title, self.mode, bool(self.targets))
        if remove:
            menu.addSeparator()
            action = menu.addAction('Remove selected keys' if count > 1 else 'Remove key')
            action.triggered.connect(lambda: self.panel.remove(selection))
        menu.triggered.connect(
            lambda action: self.panel.apply_easing(action.data(), selection) if action.data() else None
        )
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(point)
