"""Small, labeled vector controls for the editor toolbars."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QComboBox, QPushButton

PATHS = {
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
    'volume': 'M3 9h4l5-4v14l-5-4H3ZM16 9q3 3 0 6M19 5q6 7 0 14',
    'fit': 'M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6',
    'photo': 'M3 7h5l2-3h4l2 3h5v13H3ZM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
    'marker': 'M12 3l8 9-8 9-8-9Z',
    'settings': 'M3 7h4m4 0h10M3 17h10m4 0h4M7 4v6h4V4ZM13 14v6h4v-6Z',
}


def icon(name, color='#d7e4f4'):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    image = QPixmap(40, 40)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(image)


def tool(name, tip, callback):
    w = QPushButton()
    w.setObjectName('tool')
    image = icon(name)
    image.addPixmap(icon(name, '#435369').pixmap(18, 18), QIcon.Disabled)
    w.setIcon(image)
    w.setIconSize(QSize(18, 18))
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
        self.setToolTip('Playback speed · Wheel here or Ctrl+wheel over the video · [ / ]')

    def step(self, direction):
        self.setCurrentIndex(max(0, min(self.count() - 1, self.currentIndex() + direction)))

    def wheelEvent(self, event):
        self.step(1 if event.angleDelta().y() > 0 else -1)
        event.accept()


class Choice(QComboBox):
    """Let the export inspector scroll without accidentally changing options."""

    def wheelEvent(self, event):
        event.ignore()


def confirm_removal(parent, message):
    """Place the affirmative button under the pointer without warping it."""
    from PySide6.QtGui import QCursor
    from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout

    popup = QDialog(parent, Qt.Popup | Qt.FramelessWindowHint)
    popup.setStyleSheet('QDialog {border: 1px solid #53677c;}')
    layout = QVBoxLayout(popup)
    layout.addWidget(QLabel(message))
    row = QHBoxLayout()
    yes, no = QPushButton('Yes'), QPushButton('No')
    yes.setDefault(True)
    yes.clicked.connect(popup.accept)
    no.clicked.connect(popup.reject)
    row.addWidget(yes)
    row.addWidget(no)
    layout.addLayout(row)
    popup.adjustSize()
    popup.move(QCursor.pos() - yes.geometry().center())
    result = popup.exec()
    popup.deleteLater()
    return result == QDialog.Accepted
