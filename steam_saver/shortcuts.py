"""One source for window bindings and the searchable keyboard reference."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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


def register(window):
    w = window
    groups = {
        'Playback': [
            ('Play or pause', ('Space', 'K'), w.toggle_play),
            ('Previous frame', ('Q', ','), lambda: w.step(-1)),
            ('Next frame', ('E', '.'), lambda: w.step(1)),
            ('Back 5 seconds', ('Left',), lambda: w.seek_by(-5)),
            ('Forward 5 seconds', ('Right',), lambda: w.seek_by(5)),
            ('Previous highlight', ('Shift+Left',), lambda: w.highlight(-1)),
            ('Next highlight', ('Shift+Right',), lambda: w.highlight(1)),
            ('Start of recording', ('Home',), lambda: w.jump(0)),
            ('End of recording', ('End',), lambda: w.jump(w.timeline.duration - w.timeline.frame)),
            ('Slower playback', ('[',), lambda: w.speed.step(-1)),
            ('Faster playback', (']',), lambda: w.speed.step(1)),
        ],
        'Editing': [
            ('Set selection start', ('I',), lambda: w.set_boundary('start')),
            ('Set selection end', ('O',), lambda: w.set_boundary('end')),
            ('Keep only selection', ('Ctrl+K',), w.trim_selection),
            ('Add section', ('A',), w.add_selection),
            ('Remove selected time', ('X',), w.remove_shortcut),
            ('Play selection', ('P',), w.preview_selection),
            ('Play kept sections', ('Shift+P',), w.preview_edit),
            ('Undo', ('Ctrl+Z',), w.undo),
            ('Redo', ('Ctrl+Shift+Z', 'Ctrl+Y'), w.redo),
        ],
        'Mouse': [
            ('Scrub the blue track', ('Click or drag',), None),
            ('Select a new range on the timeline', ('Shift+Drag',), None),
            ('Move a selection or kept section', ('Drag body',), None),
            ('Fine trim at either grip', ('Shift+Drag grip',), None),
            ('Zoom timeline or picture', ('Wheel',), None),
            ('Pan timeline or zoomed video', ('Middle drag',), None),
            ('Zoom with the overview', ('Drag ends',), None),
            ('Fit from the overview', ('Right-click', 'Double-click'), None),
            ('Pan the timeline', ('Shift+Wheel',), None),
            ('Change speed over video', ('Ctrl+Wheel',), None),
            ('Pan zoomed video', ('Drag',), None),
            ('Fit video', ('Double-click',), None),
        ],
        'Blender': [
            ('Grab selected grip or section', ('G',), w.timeline.begin_transform),
            ('Scale around the center', ('S',), lambda: w.timeline.begin_transform(True)),
            ('Fine adjustment', ('Hold Shift',), None),
            ('Apply transform', ('Left click', 'Enter'), None),
            ('Cancel transform', ('Right click', 'Esc'), None),
            ('Remove with confirmation', ('X',), None),
        ],
        'Export': [
            ('Compare export quality', ('Ctrl+P',), w.preview_quality),
            ('Toggle fullscreen in comparison', ('F11',), None),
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
                    shortcut.setAutoRepeat(key in ('Q', 'E', '.', ',', 'Left', 'Right', '[', ']'))
    return groups


class ShortcutDialog(QDialog):
    def __init__(self, groups, errors, parent):
        super().__init__(parent)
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
        layout.addWidget(title)
        controls = QHBoxLayout()
        self.blender = QCheckBox('Blender controls')
        self.blender.setChecked(parent.timeline.blender)
        controls.addWidget(self.blender)
        controls.addStretch()
        controls.addWidget(QLabel('Select with'))
        self.select = QComboBox()
        self.select.addItems(['Left click', 'Right click'])
        self.select.setCurrentIndex(int(parent.config.get('right_select', False)))
        self.select.setEnabled(self.blender.isChecked())
        controls.addWidget(self.select)
        layout.addLayout(controls)
        self.blender.toggled.connect(self.select.setEnabled)
        self.blender.toggled.connect(self.apply_controls)
        self.select.currentIndexChanged.connect(self.apply_controls)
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

    def apply_controls(self):
        self.parent().configure_controls(self.blender.isChecked(), self.select.currentIndex() == 1)
        if self.blender.isChecked():
            self.search.clear()
            self.tabs.setCurrentIndex(list(self.rows).index('Blender') + 1)
        elif self.tabs.tabText(self.tabs.currentIndex()) == 'Blender':
            self.tabs.setCurrentIndex(0)
        self.filter()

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
