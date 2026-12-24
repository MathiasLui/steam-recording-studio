"""Small, labeled vector controls for the editor toolbars."""

import time

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QKeySequence, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QVBoxLayout,
)

from .edit import frame_rate, timecode

PATHS = {
    'crop': 'M6 2v16h16M2 6h16v16',
    'keep': 'M6 4H3v16h3M18 4h3v16h-3M7 12l4 4 6-8',
    'split': 'M12 2v20M8 6H3v12h5M16 6h5v12h-5',
    'silence': 'M2 11v2M6 6v12M10 10v4M14 11v2M18 6v12M22 10v4',
    'export': 'M12 3v12M7 10l5 5 5-5M4 15v5h16v-5',
    'compare': 'M12 2v20M9 5H3v14h6M15 5h6v14h-6',
    'keyboard': 'M2 5h20v14H2ZM6 9h.1M10 9h.1M14 9h.1M18 9h.1M7 14h10',
    'close': 'M6 6l12 12M6 18L18 6',
    'maximize': 'M4 4h16v16H4Z',
    'restore': 'M4 8h12v12H4ZM8 5V4h12v12h-1',
    'minimize': 'M5 18h14',
    'combined': 'M5 2h14v20H5ZM5 15h14M8 5h8v6H8Z',
    'single': 'M6 2h12v20H6Z',
    'overlay': 'M5 2h14v20H5ZM8 5h8v6H8Z',
    'stack': 'M5 2h14v20H5ZM5 14h14',
    'curve': 'M3 19C14 19 10 5 21 5M3 16v5M21 3v5',
    'diamond': 'M12 2 22 12 12 22 2 12Z',
    'check': 'M4 12l5 5L20 6',
    'undo': 'M9 5 3 11l6 6M4 11h10q7 0 7 8',
    'redo': 'M15 5l6 6-6 6m5-6H10q-7 0-7 8',
    'folder': 'M2 6q0-2 2-2h6l3 3h7q2 0 2 2v9q0 2-2 2H4q-2 0-2-2ZM2 10h20',
    'terminal': 'M3 4h18v16H3ZM7 9l3 3-3 3m6 0h4',
    'add': 'M5 12h14M12 5v14',
    'minus': 'M5 12h14',
    'refresh': 'M20 11a8 8 0 1 0-1 6M15 10h6V4',
    'previous': 'M5 5v14M19 5l-10 7 10 7Z',
    'next': 'M19 5v14M5 5l10 7-10 7Z',
    'play': 'M6 4l13 8-13 8Z',
    'pause': 'M8 5v14M16 5v14',
    'back': 'M13 5l-7 7 7 7m6-14-7 7 7 7',
    'forward': 'M11 5l7 7-7 7M5 5l7 7-7 7',
    'left': 'M14 6l-6 6 6 6',
    'right': 'M10 6l6 6-6 6',
    'muted': 'M3 9h4l5-4v14l-5-4H3ZM16 9l6 6M22 9l-6 6',
    'warning': 'M12 3 2 21h20ZM12 9v5M12 17v.2',
    'volume': 'M3 9h4l5-4v14l-5-4H3ZM16 9q3 3 0 6M19 5q6 7 0 14',
    'fit': 'M2 5v14M22 5v14M5 12h14M9 8l-4 4 4 4m6-8 4 4-4 4',
    'exit-fullscreen': 'M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6',
    'fullscreen': 'M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6',
    'photo': 'M3 7h5l2-3h4l2 3h5v13H3ZM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
    'marker': 'M12 22S4 14 4 10a8 8 0 1 1 16 0c0 4-8 12-8 12ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
    'settings': 'M3 7h4m4 0h10M3 17h10m4 0h4M7 4v6h4V4ZM13 14v6h4v-6Z',
}


def icon(name, color='#d7e4f4'):
    fill = color if name == 'diamond' else 'none'
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" fill="{fill}" stroke="{color}" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    image = QPixmap(40, 40)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(image)


class ActionButton(QPushButton):
    """Shared button layout for icons, labels and optional keyboard shortcuts."""

    ICON_TEXT_GAP = 8
    KEY_GAP = 7

    def __init__(self, text, symbol=None, key='', color='#d7e4f4', *, left_aligned=False):
        super().__init__(text)
        self.left_aligned = left_aligned
        self.key = key
        self.compact = False
        if symbol:
            self.setIcon(icon(symbol, color))
            self.setIconSize(QSize(16, 16))

    def set_key(self, key):
        self.key = key
        self.updateGeometry()
        self.update()

    def cap_font(self):
        font = self.font()
        font.setPixelSize(11)
        font.setBold(False)
        return font

    def cap_width(self):
        if not self.key or self.compact:
            return 0
        return max(18, QFontMetrics(self.cap_font()).horizontalAdvance(self.key) + 10)

    def icon_width(self):
        if self.icon().isNull():
            return 0
        return self.iconSize().width() + (self.ICON_TEXT_GAP if self.text() else 0)

    def label_width(self):
        return self.icon_width() + self.fontMetrics().horizontalAdvance(self.text())

    def minimumSizeHint(self):
        return QSize(
            self.label_width() + (18 if self.text() else 12), max(30, super().sizeHint().height())
        )

    def sizeHint(self):
        size = self.minimumSizeHint()
        if cap := self.cap_width():
            size.setWidth(size.width() + cap + self.KEY_GAP + 2)
        return size

    def paintEvent(self, event):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ''
        option.icon = QIcon()
        painter = QStylePainter(self)
        painter.drawControl(QStyle.CE_PushButton, option)
        width = self.label_width()
        cap = self.cap_width()
        if cap and self.width() >= width + cap + self.KEY_GAP + 7:
            width += cap + self.KEY_GAP
        else:
            cap = 0
        x, y = (self.width() - width) // 2, self.height() // 2
        if self.left_aligned:
            x = self.style().subElementRect(QStyle.SE_PushButtonContents, option, self).left()
        if not self.icon().isNull():
            side = self.iconSize().width()
            mode = QIcon.Normal if self.isEnabled() else QIcon.Disabled
            self.icon().paint(painter, QRect(x, y - side // 2, side, side), Qt.AlignCenter, mode)
            x += self.icon_width()
        if self.text():
            painter.setPen(self.palette().color(QPalette.ButtonText))
            length = self.fontMetrics().horizontalAdvance(self.text())
            painter.drawText(QRect(x, 0, length + 2, self.height()), Qt.AlignVCenter, self.text())
            x += length
        if cap:
            x += self.KEY_GAP
            if not self.isEnabled():
                painter.setOpacity(0.55)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QColor('#51677c'))
            painter.setBrush(QColor('#152331'))
            box = QRect(x, y - 9, cap, 18)
            painter.drawRoundedRect(box, 3, 3)
            painter.setPen(QColor('#d2e3f2'))
            painter.setFont(self.cap_font())
            painter.drawText(box, Qt.AlignCenter, self.key)
        painter.end()


def tool(name, tip, callback, key=''):
    w = ActionButton('', key=key) if key else QPushButton()
    w.setObjectName('tool')
    image = icon(name)
    image.addPixmap(icon(name, '#435369').pixmap(18, 18), QIcon.Disabled)
    w.setIcon(image)
    w.setIconSize(QSize(18, 18))
    if key:
        w.setFixedHeight(30)
    else:
        w.setFixedSize(30, 30)
    w.setToolTip(tip)
    w.setAccessibleName(tip)
    w.clicked.connect(callback)
    return w


class SpeedBox(QComboBox):
    def __init__(self):
        super().__init__()
        for rate in (0.1, 0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4):
            self.addItem(f'{rate:g}×', rate)
        self.setCurrentIndex(4)
        self.setToolTip(
            'Temporary playback speed · Wheel here or Ctrl+wheel over the video · [ / ] or − / +'
        )

    def step(self, direction):
        self.setCurrentIndex(max(0, min(self.count() - 1, self.currentIndex() + direction)))

    def wheelEvent(self, event):
        previous = self.currentIndex()
        self.step(1 if event.angleDelta().y() > 0 else -1)
        if previous != self.currentIndex():
            self.activated.emit(self.currentIndex())
        event.accept()


class Choice(QComboBox):
    """Let the export inspector scroll without accidentally changing options."""

    def wheelEvent(self, event):
        event.ignore()


class FpsBox(Choice):
    """Commit a preset or typed number once, without recording intermediate keystrokes."""

    committed = Signal(object)
    invalid = Signal(str)

    def __init__(self, inherited):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setCompleter(None)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(5)
        self.setMinimumHeight(34)
        self.addItem(inherited)
        for fps in (10, 12, 15, 20, 23.976, 24, 25, 29.97, 30, 40, 48, 50, 59.94, 60, 90, 120, 144, 240):
            self.addItem(f'{fps:g}', float(fps))
        self.value = None
        self.maximum = 240
        self.lineEdit().editingFinished.connect(self.commit_text)
        self.activated.connect(lambda index: self.commit(self.itemData(index)))

    def sync(self, value, maximum=240):
        self.value = value
        self.maximum = min(240, maximum)
        for index in range(1, self.count()):
            self.model().item(index).setEnabled(self.itemData(index) <= self.maximum)
        index = 0 if value is None else self.findData(value)
        self.setCurrentIndex(index)
        self.setEditText(self.itemText(0) if value is None else f'{value:g}')
        self.lineEdit().setModified(False)

    def commit(self, value):
        if value is not None and value > self.maximum:
            self.invalid.emit(f'Choose a section rate at or below {self.maximum:g} FPS.')
            self.sync(self.value, self.maximum)
        elif value != self.value:
            self.sync(value, self.maximum)
            self.committed.emit(value)
        else:
            self.sync(value, self.maximum)

    def commit_text(self):
        if not self.lineEdit().isModified():
            return
        text = self.currentText().strip().replace(',', '.')
        if not text or text.casefold() == self.itemText(0).casefold():
            self.commit(None)
            return
        try:
            value = frame_rate(float(text))
        except ValueError:
            self.invalid.emit(f'Enter a frame rate from 1 to {self.maximum:g} FPS.')
            self.sync(self.value, self.maximum)
            return
        self.commit(round(value, 3))

    def event(self, event):
        # Let the editor own undo/redo once typing has been committed.
        if (
            event.type() == QEvent.ShortcutOverride
            and not self.lineEdit().isModified()
            and (
                event.matches(QKeySequence.Undo)
                or event.matches(QKeySequence.Redo)
                or (event.key() == Qt.Key_Y and event.modifiers() == Qt.ControlModifier)
            )
        ):
            event.ignore()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and not self.view().isVisible():
            self.sync(self.value, self.maximum)
            return
        super().keyPressEvent(event)


def remaining_time(elapsed, fraction):
    if fraction >= 0.99:
        return 'Finishing…'
    if fraction <= 0.001 or elapsed < 0.6:
        return 'Estimating…'
    return '≈ ' + timecode(max(1, round(elapsed * (1 - fraction) / fraction))) + ' left'


class DownloadDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Steam Recording Studio')
        self.started = time.monotonic()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        top = QHBoxLayout()
        self.stage = QLabel('Downloading FFmpeg and ffprobe…')
        self.percent = QLabel('100%')
        self.percent.setMinimumWidth(self.percent.sizeHint().width())
        self.percent.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top.addWidget(self.stage, 1)
        top.addWidget(self.percent)
        layout.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        layout.addWidget(self.bar)
        bottom = QHBoxLayout()
        self.eta = QLabel()
        self.eta.setObjectName('clock')
        bottom.addWidget(self.eta, 1)
        cancel = QPushButton('Cancel')
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        layout.addLayout(bottom)
        self.advance(0)
        self.setFixedSize(self.sizeHint().expandedTo(QSize(420, 0)))

    @Slot(int)
    def advance(self, percent):
        self.percent.setText(f'{percent}%')
        self.bar.setValue(percent)
        # Bytes account for the first 90%. Verification is a separate phase.
        if percent >= 90:
            self.stage.setText('Verifying and installing…' if percent < 100 else 'Installed')
            self.eta.setText('Finishing…' if percent < 100 else 'Done')
        else:
            self.eta.setText(remaining_time(time.monotonic() - self.started, percent / 90))
