"""Offline checks for exported clips. Sources and upload paths are in docs/guide.md."""

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout

from .widgets import icon


@dataclass(frozen=True)
class Check:
    name: str
    guidance: str
    warnings: tuple[str, ...]


def clip_checks(width, height, seconds, fps, *, min_fps=None, size_mb=None, bitrate=None):
    """Use encoded dimensions and duration. Allow for even-pixel rounding at 9:16."""
    low = fps if min_fps is None else min_fps
    short, long = sorted((width, height))
    vertical = abs(width - height * 9 / 16) <= 1
    results = []

    def check(name, guidance, *conditions):
        results.append(Check(name, guidance, tuple(message for failed, message in conditions if failed)))

    check(
        'YouTube Shorts',
        'Square or vertical, up to 3 minutes.',
        (width > height, 'Use square or vertical video.'),
        (seconds > 180 + 1e-8, 'Trim to 3 minutes or less.'),
    )
    check(
        'TikTok (app)',
        'App uploads up to 60 minutes. 9:16 fills the screen. Account limits can vary.',
        (seconds > 3600 + 1e-8, 'Trim to 60 minutes or less for app uploads.'),
        (not vertical, '9:16 is recommended for fullscreen viewing. Other shapes may upload.'),
    )
    check(
        'Instagram Reels',
        '9:16 to 1.91:1, 720 px and 30 fps. Up to 20 minutes, with 3 minutes recommended for discovery.',
        (width < height * 9 / 16 - 1 or width > height * 1.91 + 1, 'Use a ratio from 9:16 to 1.91:1.'),
        (short < 720, 'Aim for at least 720 px on the short side.'),
        (low < 29.97, f'{low:g} fps is below the 30 fps target.'),
        (seconds > 1200 + 1e-8, 'Trim to 20 minutes or less.'),
        (
            180 + 1e-8 < seconds <= 1200 + 1e-8,
            'Over 3 minutes may limit recommendations to new viewers.',
        ),
    )
    max_width, max_height = (1920, 1200) if width >= height else (1200, 1900)
    check(
        'X (standard web)',
        'Up to 140 s, 40 fps, 25 Mb/s and 512 MB. Final file size and bitrate can vary.',
        (seconds > 140 + 1e-8, 'Trim to 140 seconds or less.'),
        (
            short < 32 or width > max_width or height > max_height,
            f'Use 32 × 32 through {max_width} × {max_height} px.',
        ),
        (long > 2.39 * short, 'Use a ratio from 1:2.39 to 2.39:1.'),
        (fps > 40, f'{fps:g} fps exceeds 40 fps.'),
        (bitrate and bitrate > 25, 'Target bitrate exceeds 25 Mb/s.'),
        (size_mb and size_mb > 512, 'Estimated size exceeds 512 MB.'),
    )
    return results


class PlatformButton(QPushButton):
    """A non-modal hover card inside the editor, including on Wayland."""

    def __init__(self):
        super().__init__('Platforms')
        self.hide()
        self.card = None
        self.checks = []
        self.rows = []
        self.dismiss = QTimer(self, singleShot=True, interval=250)
        self.dismiss.timeout.connect(self.hide_card)
        self.clicked.connect(self.show_card)

    def set_checks(self, checks):
        if checks == self.checks:
            return
        self.checks = checks
        if not checks:
            self.hide_card()
            self.hide()
            return
        self.show()
        warnings = any(item.warnings for item in checks)
        self.setIcon(icon('warning' if warnings else 'check', '#ffbd69' if warnings else '#75e2b2'))
        self.setAccessibleName('Platform guidance' + (' with warnings' if warnings else ''))
        self.setAccessibleDescription(
            '\n'.join(item.name + ': ' + (' '.join(item.warnings) or item.guidance) for item in checks)
        )
        if self.card and self.card.isVisible():
            self.show_card()

    def build_card(self):
        self.card = QFrame(self.window())
        self.card.setObjectName('platformCard')
        self.card.setFixedWidth(298)
        self.card.setStyleSheet("""
            QFrame#platformCard {background:#182636; border:1px solid #49627c; border-radius:8px;}
            QLabel {background:transparent;}
            QPushButton {text-align:left; background:#1e3043; border:0; padding:7px;}
            QPushButton:hover, QPushButton:focus {background:#31516a;}
        """)
        box = QVBoxLayout(self.card)
        box.setSpacing(4)
        box.addWidget(QLabel('Clip format checks'))
        for _ in self.checks:
            row = QPushButton()
            row.installEventFilter(self)
            box.addWidget(row)
            self.rows.append(row)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        box.addWidget(self.detail)
        self.card.installEventFilter(self)
        self.window().installEventFilter(self)

    def show_card(self):
        if not self.checks:
            return
        self.dismiss.stop()
        if self.card is None:
            self.build_card()
        for row, item in zip(self.rows, self.checks):
            row.setText('  ' + item.name)
            row.setIcon(
                icon('warning' if item.warnings else 'check', '#ffbd69' if item.warnings else '#75e2b2')
            )
            row.setAccessibleDescription(' '.join(item.warnings) or item.guidance)
        self.detail.setText(
            'Hover over a platform for its checks. These are estimates. Account and upload limits may differ.'
        )
        width = self.card.width() - self.card.layout().contentsMargins().left() * 2 - 4
        self.detail.setFixedHeight(
            max(
                self.detail.fontMetrics().lineSpacing() * 4,
                *(
                    self.detail.fontMetrics()
                    .boundingRect(0, 0, width, 1000, Qt.TextWordWrap, row.accessibleDescription())
                    .height()
                    + 6
                    for row in self.rows
                ),
            )
        )
        self.card.adjustSize()
        anchor = self.mapTo(self.window(), QPoint(self.width(), 0))
        self.card.move(anchor.x() - self.card.width(), max(2, anchor.y() - self.card.height()))
        self.card.show()
        self.card.raise_()

    def hide_card(self):
        self.dismiss.stop()
        if self.card:
            self.card.hide()

    def enterEvent(self, event):
        super().enterEvent(event)
        self.show_card()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.dismiss.start()

    def hideEvent(self, event):
        self.hide_card()
        super().hideEvent(event)

    def eventFilter(self, obj, event):
        if obj is self.window():
            if event.type() in (QEvent.Resize, QEvent.WindowDeactivate):
                self.hide_card()
            return False
        if event.type() in (QEvent.Enter, QEvent.FocusIn):
            self.dismiss.stop()
            if self.checks and obj in self.rows:
                item = self.checks[self.rows.index(obj)]
                self.detail.setText(' '.join(item.warnings) or item.guidance)
        elif obj is self.card and event.type() == QEvent.Leave:
            self.dismiss.start()
        return False
