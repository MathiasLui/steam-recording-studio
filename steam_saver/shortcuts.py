"""One source for window bindings and the searchable keyboard reference."""

import os

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from .widgets import icon, tool


class WindowControls(QWidget):
    """Provide visible controls even when the compositor omits a title bar."""

    def __init__(self, window):
        super().__init__(window)
        self.target = window
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        desktop = os.environ.get('XDG_CURRENT_DESKTOP', '').lower().split(':')
        if 'niri' not in desktop and not os.environ.get('NIRI_SOCKET'):
            row.addWidget(tool('minimize', 'Minimize', window.showMinimized))
        self.maximize = tool('maximize', 'Maximize', self.toggle)
        row.addWidget(self.maximize)
        close = tool('close', 'Close', window.close)
        close.setStyleSheet('QPushButton#tool:hover {background:#af3947;}')
        row.addWidget(close)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        window.installEventFilter(self)

    def toggle(self):
        if self.target.isMaximized():
            self.target.showNormal()
        else:
            self.target.showMaximized()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.WindowStateChange:
            name = 'Restore' if obj.isMaximized() else 'Maximize'
            self.maximize.setIcon(icon(name.lower()))
            self.maximize.setAccessibleName(name)
            self.maximize.setToolTip(name)
        return False


def register(window):
    w = window
    groups = {
        'Playback': [
            ('Play or pause', ('Space', 'K'), w.toggle_play),
            ('Mute or unmute playback', ('M',), w.toggle_mute),
            ('Toggle fullscreen video', ('F', 'F11'), w.toggle_fullscreen),
            ('Leave fullscreen video', ('Esc',), w.leave_fullscreen),
            ('Previous frame', ('Q', ','), lambda: w.step(-1)),
            ('Next frame', ('E', '.'), lambda: w.step(1)),
            ('Back 5 seconds', ('Left',), lambda: w.seek_by(-5)),
            ('Forward 5 seconds', ('Right',), lambda: w.seek_by(5)),
            ('Previous section boundary', ('Ctrl+Left',), lambda: w.jump_boundary(-1)),
            ('Next section boundary', ('Ctrl+Right',), lambda: w.jump_boundary(1)),
            ('Previous highlight', ('Shift+Left',), lambda: w.highlight(-1)),
            ('Next highlight', ('Shift+Right',), lambda: w.highlight(1)),
            ('Start of recording', ('Home',), lambda: w.jump(0)),
            ('End of recording', ('End',), lambda: w.jump(w.timeline.duration - w.timeline.frame)),
            ('Slower playback', ('[', '-'), lambda: w.speed.step(-1)),
            ('Faster playback', (']', '+'), lambda: w.speed.step(1)),
        ],
        'Editing': [
            ('Set selection start', ('I',), lambda: w.set_boundary('start')),
            ('Set selection end', ('O',), lambda: w.set_boundary('end')),
            ('Select entire recording', ('Ctrl+A',), w.select_recording),
            ('Set In to recording start', ('Ctrl+I',), lambda: w.select_recording('start')),
            ('Set Out to recording end', ('Ctrl+O',), lambda: w.select_recording('end')),
            ('Keep only selection', ('Ctrl+K',), w.trim_selection),
            ('Fit sections', ('Shift+F',), w.timeline.fit_kept),
            ('Duplicate selected keys or sections', ('Ctrl+D',), w.timeline_clipboard.duplicate),
            ('Copy selected keys or sections', ('Ctrl+C',), w.timeline_clipboard.copy),
            ('Cut selected keys or sections', ('Ctrl+X',), lambda: w.timeline_clipboard.copy(cut=True)),
            ('Paste at the timeline pointer', ('Ctrl+V',), w.timeline_clipboard.paste),
            ('Choose keyframe easing', ('T',), w.crop_panel.motion_shortcut),
            ('Pick a mode in the easing menu', ('1–5',), None),
            ('Split at playhead', ('C',), w.split_section),
            ('Rename selected section', ('F2',), w.rename_section),
            ('Extend or merge sections', ('Shift+A',), lambda: w.add_selection(extend=True)),
            ('Add section', ('A',), w.add_selection),
            ('Delete selected keys or remove selected time', ('X', 'Del'), w.delete_selected),
            ('Play selection', ('P',), w.preview_selection),
            ('Play kept sections', ('Shift+P',), w.preview_edit),
            ('Undo', ('Ctrl+Z',), w.undo),
            ('Redo', ('Ctrl+Shift+Z', 'Ctrl+Y'), w.redo),
        ],
        'Mouse': [
            ('Snap playhead to section edges', ('Ctrl+Drag',), None),
            ('Scrub the blue track', ('Click or drag',), None),
            ('Select a new range on the timeline', ('Shift+Drag',), None),
            ('Move a selection or kept section', ('Drag body',), None),
            ('Place a duplicate', ('Left click',), None),
            ('Cancel a duplicate', ('Right click', 'Esc'), None),
            ('Move crop keys', ('Drag diamond', 'Shift for fine control'), None),
            ('Select a range of sections', ('Shift+click',), None),
            ('Toggle a section in the selection', ('Ctrl+click',), None),
            ('Select a range of crop keys', ('Shift+click',), None),
            ('Toggle a crop key', ('Ctrl+click',), None),
            ('Edit crop easing', ('Right-click key',), None),
            ('Resize a range, zoom or crop from its center', ('Alt+Drag grip',), None),
            ('Draw a new freehand crop inside the frame', ('Alt+drag',), None),
            ('Lock crop movement to one axis', ('Shift+drag',), None),
            ('Fine scrub or move', ('Hold Shift while dragging',), None),
            ('Change fine drag speed', ('Shift+Wheel during drag',), None),
            ('Fine trim at either grip', ('Shift+Drag grip',), None),
            ('Zoom to a section in the list', ('Middle click',), None),
            ('Zoom timeline or picture', ('Wheel',), None),
            ('Pan timeline or zoomed video', ('Middle drag',), None),
            ('Zoom with the overview', ('Drag ends',), None),
            ('Fit from the overview', ('Right-click', 'Double-click'), None),
            ('Pan the timeline', ('Shift+Wheel',), None),
            ('Change speed over video', ('Ctrl+Wheel',), None),
            ('Pan zoomed video', ('Drag',), None),
            ('Fit video', ('Right-click', 'Double-click'), None),
        ],
        'Export': [
            ('Compare export quality', ('Ctrl+P',), w.preview_quality),
            ('Toggle fullscreen in comparison', ('F', 'F11'), None),
            ('Close or cancel comparison', ('Esc',), None),
            ('Export MP4', ('Ctrl+E',), w.export),
            ('Show shortcuts', ('F1',), w.help),
        ],
    }
    for rows in groups.values():
        for _, keys, callback in rows:
            if callback:
                for key in keys:
                    shortcut = QShortcut(QKeySequence(key), window, activated=callback)
                    shortcut.setAutoRepeat(
                        key in ('Q', 'E', '.', ',', 'Left', 'Right', '[', ']', '+', '-')
                    )
    return groups


class ShortcutDialog(QDialog):
    def __init__(self, groups, errors, parent):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint)
        self.setWindowTitle('Shortcuts')
        self.resize(620, min(680, self.screen().availableGeometry().height() - 80))
        self.setStyleSheet("""
            QLabel#key { padding: 4px 8px; border: 1px solid #415467;
                          border-bottom: 2px solid #51677c; border-radius: 4px;
                          background: #1c2b3a; color: #e2eff7; }
            QLabel#group { padding: 12px 0 3px; color: #61dce7; font-weight: bold; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        title = QLabel('Keyboard and mouse')
        title.setObjectName('title')
        header = QHBoxLayout()
        header.addWidget(title, 1)
        header.addWidget(WindowControls(self))
        layout.addLayout(header)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('Find an action or key…')
        layout.addWidget(self.search)
        self.tabs = QTabBar()
        for name in ['All', *groups]:
            self.tabs.addTab(name)
        layout.addWidget(self.tabs)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        contents = QWidget()
        body = QVBoxLayout(contents)
        body.setContentsMargins(0, 0, 12, 0)
        body.setSpacing(3)
        self.rows = {}
        for group, actions in groups.items():
            heading = QLabel(group.upper())
            heading.setObjectName('group')
            body.addWidget(heading)
            rows = []
            for name, keys, _ in actions:
                row = QWidget()
                line = QHBoxLayout(row)
                line.setContentsMargins(0, 2, 0, 2)
                line.addWidget(QLabel(name), 1)
                for i, key in enumerate(keys):
                    if i:
                        line.addWidget(QLabel('or'))
                    cap = QLabel(
                        key.replace('Left', '←').replace('Right', '→')
                        if key.endswith(('Left', 'Right'))
                        else key
                    )
                    cap.setObjectName('key')
                    line.addWidget(cap)
                rows.append(
                    (row, ' '.join((group, name, *keys)).casefold(), {k.casefold() for k in keys})
                )
                body.addWidget(row)
            self.rows[group] = heading, rows
        self.empty = QLabel('No matches. Try another action or key.')
        body.addWidget(self.empty)
        if errors:
            diagnostics = QLabel('Unreadable recordings\n' + '\n'.join(errors))
            diagnostics.setTextFormat(Qt.PlainText)
            diagnostics.setWordWrap(True)
            diagnostics.setTextInteractionFlags(Qt.TextSelectableByMouse)
            body.addWidget(diagnostics)
        body.addStretch()
        self.scroll.setWidget(contents)
        layout.addWidget(self.scroll, 1)
        close = QPushButton('Close')
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)
        self.tabs.currentChanged.connect(self.filter)
        self.search.textChanged.connect(self.filter)
        self.filter()
        self.search.setFocus()

    def filter(self):
        group = self.tabs.tabText(self.tabs.currentIndex())
        query = self.search.text().strip().casefold()
        any_results = False
        for name, (heading, rows) in self.rows.items():
            visible = False
            for row, text, keys in rows:
                match = group in ('All', name) and (query in keys if len(query) == 1 else query in text)
                row.setVisible(match)
                visible |= match
            heading.setVisible(visible)
            any_results |= visible
        self.empty.setVisible(not any_results)
        self.scroll.verticalScrollBar().setValue(0)
