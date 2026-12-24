from __future__ import annotations

import hashlib
import itertools
import json
import os
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import (
    Q_ARG,
    QEvent,
    QMetaObject,
    QObject,
    QPoint,
    QRunnable,
    QSignalBlocker,
    QStandardPaths,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .audio import analyze
from .clipboard import TimelineClipboard
from .crop import CropPanel
from .desktop import open_folder, open_terminal
from .discovery import discover, parse_recording, read_markers
from .edit import ASPECTS, CHANNELS, DEFAULTS, Edit, Layout, Section, sections_duration, timecode
from .media import (
    ExportSettings,
    MediaError,
    Playlist,
    Runner,
    export_file_version,
    export_video,
    ffprobe,
    handle_frame,
    inspect_recording,
    prepare_playback_window,
    quality_sample,
)
from .platforms import PlatformButton, clip_checks
from .session import fingerprint, restore
from .share import SettingsDialog, ShareDialog
from .shortcuts import ShortcutDialog, WindowControls, register
from .silence import SilenceDialog
from .timeline import GOLD, PIN, PURPLE, Overview, Timeline, frame_step
from .tour import Tour
from .viewer import QualityDialog, Viewer
from .widgets import ActionButton, Choice, FpsBox, SpeedBox, icon, remaining_time, tool

CRF_HINT = 'Compare quality for a sample size estimate. Choose File size limit for upload caps.'

PROFILES = {
    'Original size (high quality)': (0, 20, 0, 'fast'),
    '1080p (balanced)': (1080, 23, 0, 'fast'),
    '720p (share)': (720, 28, 0, 'veryfast'),
    '480p (small file)': (480, 28, 1, 'veryfast'),
    '240p (lo-fi)': (240, 42, 0.15, 'veryfast'),
}


STYLE = """
QWidget { background: #10161e; color: #dbe5ef; font-family: "Segoe UI", "Noto Sans", "DejaVu Sans", sans-serif; font-size: 13px; }
QMainWindow, QDialog { background: #10161e; }
QLabel#title { font-size: 18px; font-weight: 700; color: #f0f6fc; }
QLabel#subtitle { color: #91a1b5; font-size: 12px; }
QLabel#section { color: #91a1b5; font-size: 11px; font-weight: 700; }
QLabel#game { font-size: 15px; font-weight: 700; color: #eef4fa; }
QLabel#clock { font-family: monospace; font-size: 12px; color: #c8d8e9; }
QLabel#thumb { background: #0b1119; padding: 3px; border: 1px solid #61dce7; }
QTabBar::tab { background: #15202d; color: #a4b7ca; padding: 7px; border-bottom: 2px solid #253344; }
QTabBar::tab:selected { background: #203744; color: #b7f5f8; border-color: #58dbe0; }
QPushButton#tool { padding: 2px; border: none; background: transparent; }
QPushButton#tool:hover, QPushButton:checked { background: #2a4357; }
QPushButton#toggle {color:#b4cad8; background:#162330; border:1px solid #415468;}
QPushButton#toggle:checked {background:#16424c; color:#aff7fa; border-color:#50c4cb;}
QPushButton#toggle:hover {border-color:#72e6eb;}
QFrame#exportFooter {background:#162331; border-top:2px solid #33586a;}
QFrame#exportFooter QLabel {background:transparent;}
QFrame#selection {background:#13232f; border-left:3px solid #58dbe0; border-radius:4px;}
QFrame#selection QLabel {background:transparent;}
QLabel#selectionTitle {color:#77e4ea; font-size:11px; font-weight:bold;}
QPushButton#keep {background:#1b4446; border-color:#346868; color:#b6f7e9;}
QPushButton#keep:hover {background:#235659;}
QPushButton#play { padding: 2px; background: #226673; border: none; }
QPushButton#play:hover { background: #278693; }
QScrollBar:vertical { width: 10px; background: #111922; margin: 3px 0; }
QScrollBar::handle:vertical { background: #405267; border-radius: 4px; min-height: 34px; }
QScrollBar::handle:vertical:hover { background: #61798d; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QPushButton { background: #202d3b; border: 1px solid #334355; border-radius: 5px; padding: 6px 9px; }
QPushButton:hover { background: #304357; border-color: #64a4b1; }
QPushButton:pressed { background: #3b566b; }
QPushButton:disabled { color: #637284; background: #18222d; border-color: #26323f; }
QPushButton#primary { color: #0b252b; background: #58dbe0; border: 0; font-weight: 700; padding: 10px; }
QPushButton#primary:hover { background: #8ce8eb; }
QPushButton#primary:disabled { color: #637284; background: #20343e; }
QLineEdit, QComboBox, QDoubleSpinBox { background: #18232f; border: 1px solid #344355; border-radius: 5px; padding: 6px; selection-background-color: #277e8c; }
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 0; border: 0; }
QComboBox:editable QLineEdit { padding:0; border:0; background:transparent; }
QDoubleSpinBox QLineEdit { padding: 0 5px; border: 0; background: transparent; }
QLineEdit:focus, QComboBox:focus { border-color: #58dbe0; }
QComboBox QAbstractItemView { background: #1c2937; selection-background-color: #2d5e72; }
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected {
    background:#2d5e72; color:#fff;
}
QMenu {background:#18232f; border:1px solid #405267; padding:4px;}
QMenu::item {padding:6px 26px; border-radius:4px;}
QMenu::item:selected {background:#2d5e72; color:white;}
QMenu::item:disabled {color:#8b9eb2;}
QMenu::separator {height:1px; background:#344456; margin:4px;}
QPushButton#mute {background:transparent; padding:2px; border:1px solid transparent;}
QPushButton#mute:hover {background:#2a4357;}
QPushButton#mute:checked {background:#482a2e; border-color:#c66c6e;}
QListWidget { background: #141e29; border: 1px solid #253344; border-radius: 4px; outline: none; }
QListWidget::item { padding: 13px 10px; border-bottom: 1px solid #263341; }
QListWidget::item:selected { background: #214d60; color: white; border-left: 3px solid #58dbe0; }
QListWidget::item:hover { background: #203345; }
QSplitter::handle { background: #263341; width: 1px; height: 1px; }
QProgressBar { border: 0; border-radius: 4px; background: #263443; height: 7px; text-align: center; }
QProgressBar::chunk { background: #58dbe0; border-radius: 4px; }
QSlider::groove:horizontal { height: 4px; background: #344456; border-radius: 2px; }
QSlider::handle:horizontal { width: 12px; margin: -5px 0; background: #68d8df; border-radius: 6px; }
QScrollBar:horizontal { background: #17232f; height: 12px; }
QScrollBar::handle:horizontal { background: #44576a; min-width: 25px; border-radius: 5px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QStatusBar { background: #18232e; color: #9eafc1; }
QToolTip { background: #243749; color: #fff; border: 1px solid #4a657d; padding: 5px; }
"""


def button(text, callback, primary=False, *, symbol=None, key='', color='#d7e4f4'):
    b = ActionButton(text, symbol, key, color)
    b.clicked.connect(callback)
    if primary:
        b.setObjectName('primary')
    return b


def label(text, name=None):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    return w


def parse_time(text):
    parts = text.strip().split(':')
    if len(parts) > 3:
        raise ValueError('Use HH:MM:SS.mmm or seconds')
    values = [float(x) for x in parts]
    if any(x < 0 for x in values):
        raise ValueError('Time cannot be negative')
    result = 0
    for val in values:
        result = result * 60 + val
    import math

    if not math.isfinite(result):
        raise ValueError('Invalid time')
    return result


class DraftStep(NamedTuple):
    before: tuple | None
    after: tuple


class UploadLimit(QDoubleSpinBox):
    def stepBy(self, steps):
        value = self.value()
        for _ in range(abs(steps)):
            if steps < 0:
                value = max(1, value - 1) if value > 1 else value - 0.1
            else:
                value = min(1, value + 0.1) if value < 1 else value + 1
            value = round(value, 2)
        self.setValue(value)


FLUXER = {'Free (25 MB)': 25, 'Plutonium (500 MB)': 500}
DISCORD = {
    'Free (20 MB)': 20,
    'Basic / Classic (50 MB)': 50,
    'Nitro (1 GB)': 1000,
    'Legacy Free (8 MB)': 8,
    'Legacy Free (10 MB)': 10,
    'Legacy Free (25 MB)': 25,
    'Legacy Nitro (100 MB)': 100,
    'Legacy Nitro (500 MB)': 500,
}


class Signals(QObject):
    result = Signal(object)
    error = Signal(str)
    finished = Signal()
    progress = Signal(object)


class Job(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = Signals()

    def run(self):
        try:
            self.signals.result.emit(self.fn(self.signals.progress.emit))
        except Exception as error:  # noqa: BLE001 - forward worker failures to the UI
            self.signals.error.emit(str(error))
        finally:
            self.signals.finished.emit()


class MainWindow(QMainWindow):
    def __init__(self, extra=(), state_dir=None):
        super().__init__()
        self.setWindowTitle('Steam Recording Studio')
        self.setMinimumSize(1080, 680)
        screen = self.screen().availableGeometry()
        self.resize(min(1510, screen.width() - 48), min(980, screen.height() - 72))
        config = os.environ.get('APPDATA') if os.name == 'nt' else os.environ.get('XDG_CONFIG_HOME')
        self.state_dir = Path(
            state_dir or Path(config or Path.home() / '.config') / 'steam-recording-studio'
        )
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.state_dir / 'settings.json'
        try:
            self.config = json.loads(self.config_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.config = {}
        first_run = not self.config.get('tour_seen', self.config_path.is_file())
        self.extra = list(dict.fromkeys([*self.config.get('folders', []), *map(str, extra)]))
        self.temp = tempfile.TemporaryDirectory(
            prefix='steam-recording-studio-', ignore_cleanup_errors=True
        )
        self.recordings = []
        self.seen = set()
        self.recording = None
        self.edit = None
        self.playlist = None
        self.analysis = threading.Event()
        self.jobs = set()
        self.runner = None
        self.history = []
        self.future = []
        self.fps = 60
        self._preview_mode = None
        self.reviewing_silence = False
        self.paused_target = None
        self.pending_position = None
        self.generation = 0
        self.window_offset = 0
        self.window_end = 0
        self.current_window = None
        self.windows = {}
        self.preparing = set()
        self.playback_request = 0
        self.desired_window = None
        self.loading_source = False
        self.load_playing = False
        self.failed_position = None
        self.prefetch_failed = set()
        self.recoveries = 0
        self.good_frames = 0
        self.last_frame = time.monotonic()
        self.watchdog = QTimer(self, interval=500)
        self.watchdog.timeout.connect(self.check_playback)
        self.watchdog.start()
        self.marker_job = False
        self.marker_timer = QTimer(self, interval=4000)
        self.marker_timer.timeout.connect(self.refresh_markers)
        self.marker_timer.start()
        self.switching = False
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.7)
        self.player.setAudioOutput(self.audio)
        self.player.positionChanged.connect(self.position_changed)
        self.player.playbackStateChanged.connect(self.playback_state)
        self.player.playbackStateChanged.connect(
            lambda state: self.play.setIcon(
                icon('pause' if state == QMediaPlayer.PlaybackState.PlayingState else 'play')
            )
        )
        self.player.mediaStatusChanged.connect(self.media_status)
        self.player.errorOccurred.connect(self.decoder_error)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(450)
        self.save_timer.timeout.connect(self.save_edit)
        self.seek_timer = QTimer(self)
        self.seek_timer.setSingleShot(True)
        self.seek_timer.setInterval(35)
        self.seek_timer.timeout.connect(self.flush_seek)
        self.display_colors = None
        self.before = None
        self.valid_budget = True
        self.build_ui()
        self.timeline_clipboard = TimelineClipboard(self)
        self.bindings = register(self)
        self.restore_settings()
        self.tour = Tour(self)
        if first_run:
            QTimer.singleShot(0, self.tour.start)
        QApplication.instance().installEventFilter(self)
        self.set_busy_controls()
        QTimer.singleShot(50, self.scan)

    def build_ui(self):
        root = QWidget()
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.pages.addWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 10, 12, 8)
        outer.setSpacing(9)
        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(32, 32))
        header.addWidget(logo)
        header.addWidget(label('Steam Recording Studio', 'title'))
        header.addWidget(label(f'v{__version__}', 'subtitle'))
        header.addSpacing(15)
        self.undo_button = tool('undo', 'Undo (Ctrl+Z)', self.undo, 'Ctrl+Z')
        self.redo_button = tool('redo', 'Redo (Ctrl+Shift+Z or Ctrl+Y)', self.redo, 'Ctrl+Y')
        header.addWidget(self.undo_button)
        header.addWidget(self.redo_button)
        header.addStretch()
        self.settings_button = button('Settings', self.open_settings, symbol='settings')
        header.addWidget(self.settings_button)
        self.tour_button = button('Quick tour', lambda: self.tour.start())
        header.addWidget(self.tour_button)
        self.shortcut_dialog = None
        header.addWidget(button('Shortcuts', self.help, symbol='keyboard', key='F1'))
        self.window_controls = WindowControls(self)
        header.addWidget(self.window_controls)
        outer.addLayout(header)
        split = QSplitter(Qt.Horizontal)
        outer.addWidget(split, 1)
        self.build_library(split)
        self.build_editor(split)
        self.build_export(split)
        split.setSizes([230, 930, 315])
        split.setStretchFactor(1, 1)
        self.statusBar().showMessage('Ready')

    def build_library(self, split):
        library = QWidget()
        library.setMinimumWidth(204)
        lib = QVBoxLayout(library)
        lib.setContentsMargins(0, 0, 12, 0)
        row = QHBoxLayout()
        row.addWidget(label('RECORDINGS', 'section'))
        row.addStretch()
        self.refresh = tool('refresh', 'Refresh library', self.scan)
        row.addWidget(self.refresh)
        self.add_folder_button = tool('add', 'Add recording folder', self.add_folder)
        row.addWidget(self.add_folder_button)
        lib.addLayout(row)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search games or dates…')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_library)
        lib.addWidget(self.search)
        self.library = QListWidget()
        self.library.currentItemChanged.connect(self.open_item)
        lib.addWidget(self.library, 3)
        self.library_info = label('Detecting Steam…', 'subtitle')
        lib.addWidget(self.library_info)
        row = QHBoxLayout()
        self.source_button = button('Open source folder', self.open_source)
        self.source_button.setIcon(icon('folder'))
        row.addWidget(self.source_button, 1)
        self.terminal = tool('terminal', 'Open in terminal', self.open_in_terminal)
        row.addWidget(self.terminal)
        lib.addLayout(row)
        lib.addSpacing(10)
        lib.addWidget(label('SECTIONS', 'section'))
        self.tabs = QTabBar()
        self.tabs.addTab('Kept')
        self.tabs.addTab('Excluded')
        self.tabs.setExpanding(True)
        lib.addWidget(self.tabs)
        self.cuts_list = QListWidget()
        self.cuts_list.setMinimumHeight(94)
        self.cuts_list.itemClicked.connect(self.pick_list)
        self.cuts_list.itemDoubleClicked.connect(self.double_list)
        self.cuts_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.cuts_list.customContextMenuRequested.connect(self.list_menu)
        self.cuts_list.model().rowsMoved.connect(self.reorder_sections)
        self.cuts_list.setDefaultDropAction(Qt.MoveAction)
        self.cuts_list.currentRowChanged.connect(self.section_actions)
        lib.addWidget(self.cuts_list, 2)
        row = QHBoxLayout()
        self.play_section = button('Preview', self.play_list)
        self.change_section = button('Remove', self.change_list)
        row.addWidget(self.play_section)
        row.addWidget(self.change_section)
        lib.addLayout(row)
        row = QHBoxLayout()
        self.clip_rate = SpeedBox()
        self.clip_sound = Choice()
        for name, value in [('Keep pitch', 'preserve'), ('Shift pitch', 'pitch'), ('Mute', 'mute')]:
            self.clip_sound.addItem(name, value)
        for combo, tip in [
            (self.clip_rate, 'Section speed for playback and export (scroll to adjust)'),
            (self.clip_sound, 'Selected section audio'),
        ]:
            combo.setToolTip(tip)
            combo.setAccessibleName(tip)
            combo.activated.connect(self.change_replay)
            row.addWidget(combo)
        lib.addLayout(row)
        row = QHBoxLayout()
        self.clip_fps_label = QLabel('Section FPS')
        self.clip_fps = FpsBox('Project')
        self.clip_fps.setAccessibleName('Section FPS')
        self.clip_fps.committed.connect(lambda value: self.change_fps(value, section=True))
        self.clip_fps.invalid.connect(lambda message: self.statusBar().showMessage(message, 5000))
        row.addWidget(self.clip_fps_label)
        row.addWidget(self.clip_fps, 1)
        lib.addLayout(row)
        self.tabs.currentChanged.connect(self.populate_sections)
        self.section_actions()
        split.addWidget(library)

    def build_editor(self, split):
        center = self.editor = QWidget()
        content = QVBoxLayout(center)
        content.setContentsMargins(12, 0, 12, 0)
        content.setSpacing(7)
        top = QHBoxLayout()
        self.game_title = label('Choose a recording', 'game')
        self.game_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.meta = label('', 'subtitle')
        self.meta.setMinimumWidth(0)
        self.meta.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        top.addWidget(self.game_title, 1)
        top.addWidget(self.meta)
        top.addSpacing(8)
        self.stretch = QPushButton('Stretch')
        self.stretch.setCheckable(True)
        self.stretch.setStyleSheet(
            'QPushButton:checked {background:#16424c;color:#aff7fa;border-color:#50c4cb;}'
        )
        self.stretch.setToolTip(
            'Stretch the entire image in playback and export. Remembered for this game'
        )
        self.aspect = Choice()
        self.aspect.addItems(list(ASPECTS))
        self.aspect.setAccessibleName('Target aspect ratio for this game')
        self.aspect.setToolTip(
            'Choose a target ratio to enable stretch. Turn Stretch off for the original'
        )
        self.aspect.activated.connect(self.choose_aspect)
        self.stretch.toggled.connect(self.change_aspect)
        top.addWidget(self.stretch)
        top.addWidget(self.aspect)
        top.addSpacing(6)
        self.video = Viewer()
        canvas = self.video.canvas
        self.video_zoom = button('Fit', lambda: canvas.set_zoom(1))
        self.video_zoom.setToolTip('Reset preview zoom. Right-click or double-click video')
        self.video_zoom.setFixedWidth(66)
        canvas.zoomChanged.connect(lambda z: self.video_zoom.setText('Fit' if z == 1 else f'{z:.2g}×'))
        top.addWidget(tool('minus', 'Zoom out of video', lambda: canvas.set_zoom(canvas.zoom / 1.5)))
        top.addWidget(self.video_zoom)
        top.addWidget(tool('add', 'Zoom into video', lambda: canvas.set_zoom(canvas.zoom * 1.5)))
        content.addLayout(top)
        self.player.setVideoOutput(self.video.native)
        self.video.videoSink().videoFrameChanged.connect(self.first_frame)
        self.video.framePresented.connect(self.show_colors)
        self.video_layout = content
        self.video.fullscreenRequested.connect(self.toggle_fullscreen)
        content.addWidget(self.video, 1)
        self.notice = label('', 'subtitle')
        self.notice.setWordWrap(True)
        self.notice.hide()
        content.addWidget(self.notice)
        # Equal side columns keep Play on the video centerline as the clock
        # and temporary speed controls change width.
        transport = QGridLayout()
        transport.setColumnStretch(0, 1)
        transport.setColumnStretch(2, 1)
        self.clock = label('00:00:00.000 / 00:00:00', 'clock')
        self.clock.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.clock.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        transport.addWidget(self.clock, 0, 0)
        buttons = QHBoxLayout()
        buttons.setSpacing(3)
        self.transport_buttons = []
        for name, tip, key, fn in [
            ('back', 'Back 5 seconds', '←', lambda: self.seek_by(-5)),
            ('previous', 'Previous frame', 'Q', lambda: self.step(-1)),
            ('play', 'Play or pause', 'Space', self.toggle_play),
            ('next', 'Next frame', 'E', lambda: self.step(1)),
            ('forward', 'Forward 5 seconds', '→', lambda: self.seek_by(5)),
        ]:
            control = tool(name, f'{tip} ({key})', fn, key)
            if name == 'play':
                self.play = control
                self.play.setObjectName('play')
            buttons.addWidget(control)
            self.transport_buttons.append(control)
        transport.addLayout(buttons, 0, 1)
        controls = QHBoxLayout()
        controls.setSpacing(4)
        controls.addStretch()
        self.speed = SpeedBox()
        self.rate_owner = None
        self.temp_speed = None
        self.apply_speed = tool('check', 'Apply temporary speed to this section', self.commit_speed)
        self.apply_speed.hide()
        controls.addWidget(self.apply_speed)
        self.speed.currentIndexChanged.connect(self.temporary_speed)
        canvas.speedStep.connect(self.speed.step)
        controls.addWidget(self.speed)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(70)
        self.volume.setFixedWidth(62)
        self.volume.setToolTip('Volume')
        self.volume.valueChanged.connect(lambda _: self.sync_rate())
        self.mute = tool('volume', 'Mute playback (M)', self.toggle_mute, 'M')
        self.mute.setObjectName('mute')
        self.mute.setCheckable(True)
        self.audio.mutedChanged.connect(self.mute_changed)
        controls.addWidget(self.mute)
        controls.addWidget(self.volume)
        transport.addLayout(controls, 0, 2)
        content.addLayout(transport)
        self.timeline = Timeline()
        self.timeline.setEnabled(False)
        self.timeline.seek.connect(self.seek_to)
        self.video.rail.timeline = self.timeline
        self.video.rail.seek.connect(self.seek_to)
        self.video.rail.markerClicked.connect(self.jump_highlight)
        self.video.playRequested.connect(self.toggle_play)
        self.player.playbackStateChanged.connect(
            lambda _: self.video.transport.setIcon(icon('pause' if self.player.isPlaying() else 'play'))
        )
        self.timeline.selectionChanged.connect(self.selection_changed)
        self.timeline.sectionSelected.connect(self.pick_section)
        self.timeline.sectionChanged.connect(self.move_section)
        self.timeline.sectionsMoved.connect(self.move_sections)
        self.timeline.rename.connect(self.rename_section)
        self.timeline.menu.connect(self.section_menu)
        self.timeline.markerClicked.connect(self.jump_highlight)
        self.timeline.hint.connect(self.statusBar().showMessage)
        self.timeline.preview.connect(self.request_frame)
        self.timeline.previewEnded.connect(self.hide_frame)
        self.timeline.editStarted.connect(self.begin_change)
        self.timeline.previewEnded.connect(self.end_change)
        self.thumb = QLabel(self, Qt.ToolTip | Qt.FramelessWindowHint)
        self.thumb.setAttribute(Qt.WA_ShowWithoutActivating)
        self.thumb.setObjectName('thumb')
        self.thumb.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.thumb.hide()
        self.frame_job = False
        self.frame_pending = None
        self.frame_session = 0
        row = QHBoxLayout()
        row.setSpacing(4)
        self.prev_marker = tool(
            'left', 'Previous highlight (Shift+←)', lambda: self.highlight(-1), 'Shift+←'
        )
        self.next_marker = tool(
            'right', 'Next highlight (Shift+→)', lambda: self.highlight(1), 'Shift+→'
        )
        row.addWidget(self.prev_marker)
        marker = QLabel()
        marker.setPixmap(icon('marker', PIN).pixmap(16, 16))
        row.addWidget(marker)
        self.marker_label = label('Markers', 'subtitle')
        row.addWidget(self.marker_label)
        row.addSpacing(2)
        self.screenshots = ActionButton('Screenshots', 'photo', color=PURPLE)
        self.screenshots.setCheckable(True)
        self.screenshots.setChecked(self.config.get('screenshots', False))
        self.screenshots.setAccessibleName('Include screenshots when skipping')
        self.screenshots.setStyleSheet(
            'QPushButton {padding:4px 7px;color:#a6b3c5;background:#151e29;}'
            'QPushButton:hover {border-color:#ce9aff;}'
            'QPushButton:checked {background:#3d2954;color:#f6eeff;border-color:#ce9aff;}'
        )
        self.screenshots.toggled.connect(self.toggle_screenshots)
        self.screenshot_state(self.screenshots.isChecked())
        row.addWidget(self.screenshots)
        row.addWidget(self.next_marker)
        row.addStretch()
        self.silence_button = button('Silence…', self.review_silence, symbol='silence', color=GOLD)
        self.silence_button.setEnabled(False)
        row.addWidget(self.silence_button)
        divider = QFrame()
        divider.setFixedSize(1, 21)
        divider.setStyleSheet('background:#415467;')
        row.addSpacing(5)
        row.addWidget(divider)
        row.addSpacing(5)
        row.addWidget(
            tool('minus', 'Zoom out of timeline', lambda: self.timeline.set_zoom(self.timeline.zoom / 2))
        )
        row.addWidget(
            tool('add', 'Zoom into timeline', lambda: self.timeline.set_zoom(self.timeline.zoom * 2))
        )
        self.fit_sections = button('Fit sections', self.timeline.fit_kept, key='Shift+F')
        self.fit_sections.setToolTip('Zoom to all kept sections (Shift+F)')
        row.addWidget(self.fit_sections)
        row.addWidget(tool('fit', 'Fit recording', lambda: self.timeline.set_zoom(1)))
        content.addLayout(row)
        self.overview = Overview(self.timeline)
        content.addWidget(self.overview)
        content.addWidget(self.timeline)
        panel = QFrame()
        panel.setObjectName('selection')
        selection = QVBoxLayout(panel)
        selection.setContentsMargins(10, 6, 8, 6)
        selection.setSpacing(5)
        select = QHBoxLayout()
        select.setSpacing(6)
        select.addWidget(label('SELECTION', 'selectionTitle'))
        self.in_time, self.out_time = QLineEdit(), QLineEdit()
        for title, field, which, key in [
            ('Set in', self.in_time, 'start', 'I'),
            ('Set out', self.out_time, 'end', 'O'),
        ]:
            field.setText('00:00:00.000')
            field.setMaximumWidth(110)
            field.setMinimumWidth(96)
            field.editingFinished.connect(self.read_selection)
            control = button(title, lambda checked=False, edge=which: self.set_boundary(edge), key=key)
            control.setToolTip(f'Set {which} at playhead ({key}) or recording {which} (Ctrl+{key})')
            select.addWidget(control)
            select.addWidget(field)
        self.selection_length = label('', 'subtitle')
        select.addWidget(self.selection_length)
        select.addStretch()
        selection.addLayout(select)
        actions = QHBoxLayout()
        actions.setSpacing(5)
        self.keep_button = button(
            'Keep only', self.trim_selection, symbol='keep', key='Ctrl+K', color='#80f1ce'
        )
        self.keep_button.setObjectName('keep')
        self.keep_button.setToolTip('Replace the edit with the selection (Ctrl+K)')
        self.add_button = button(
            'Add section', self.add_selection, symbol='add', key='A', color='#80f1ce'
        )
        self.add_button.setToolTip('Add missing footage (A). Hold Shift to extend and merge (Shift+A).')
        remove = button('Remove section', self.cut_selection, symbol='minus', key='X', color='#ffafa2')
        remove.setToolTip('Exclude the selection. X removes selected crop keys first.')
        for action in (self.keep_button, self.add_button, remove):
            actions.addWidget(action)
        actions.addStretch()
        self.play_range = button('Play selection', self.preview_selection, symbol='play', key='P')
        self.play_range.setToolTip('Play selection (P)')
        self.play_range.setAccessibleName('Play selection')
        actions.addWidget(self.play_range)
        selection.addLayout(actions)
        content.addWidget(panel)
        bottom = QHBoxLayout()
        bottom.addWidget(button('Split', self.split_section, symbol='split', key='C'))
        bottom.addWidget(button('Reset edit', self.full_recording, symbol='refresh'))
        bottom.addStretch()
        self.output_summary = label('', 'subtitle')
        bottom.addWidget(self.output_summary)
        bottom.addWidget(button('Play edit', self.preview_edit, symbol='play', key='Shift+P'))
        content.addLayout(bottom)
        split.addWidget(center)

    def load_aspect(self):
        record = self.recording
        saved = (
            self.config.get('game_aspects', {}).get(record.appid, {})
            if record.appid != 'unknown'
            else {}
        )
        default = '4:3' if record.video.width * 9 == record.video.height * 16 else '16:9'
        name = saved.get('ratio')
        self.aspect.setCurrentText(name if name in ASPECTS else default)
        with QSignalBlocker(self.stretch):
            self.stretch.setChecked(bool(saved.get('enabled')))
        self.apply_aspect()

    def choose_aspect(self):
        if self.stretch.isChecked():
            self.change_aspect(True)
        else:
            self.stretch.setChecked(True)

    def change_aspect(self, enabled):
        if not self.recording:
            return
        if self.recording.appid != 'unknown':
            self.config.setdefault('game_aspects', {})[self.recording.appid] = {
                'enabled': enabled,
                'ratio': self.aspect.currentText(),
            }
            self.save_settings()
        self.apply_aspect()
        self.settings_changed()

    def apply_aspect(self):
        self.video.canvas.aspect = ASPECTS[self.aspect.currentText()] if self.stretch.isChecked() else 0
        self.video.sync()
        self.video.canvas.update()

    def toggle_fullscreen(self):
        if self.pages.currentWidget() is self.video:
            self.leave_fullscreen()
            return
        self.previous_state = self.windowState()
        self.video_index = self.video_layout.indexOf(self.video)
        self.pages.addWidget(self.video)
        self.pages.setCurrentWidget(self.video)
        self.statusBar().hide()
        self.showFullScreen()
        self.video.set_fullscreen(True)

    def leave_fullscreen(self):
        if self.pages.currentWidget() is not self.video:
            return
        self.pages.removeWidget(self.video)
        self.video_layout.insertWidget(self.video_index, self.video, 1)
        self.video.show()
        self.statusBar().show()
        self.setWindowState(self.previous_state)
        self.video.set_fullscreen(False)
        self.timeline.setFocus()

    def build_export(self, split):
        pane = QWidget()
        pane.setMinimumWidth(296)
        outer = QVBoxLayout(pane)
        outer.setContentsMargins(0, 6, 0, 0)
        outer.setSpacing(0)
        scroll = self.sidebar = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        side = QWidget()
        sidebar = QVBoxLayout(side)
        sidebar.setContentsMargins(12, 12, 12, 12)
        sidebar.setSpacing(12)
        self.inspector = QTabBar()
        for title in ('Export', 'Crop', 'Color'):
            self.inspector.addTab(title)
        self.inspector.setExpanding(True)
        self.inspector.setDrawBase(False)
        outer.addWidget(self.inspector)
        self.encode_panel = QWidget()
        encoding = QVBoxLayout(self.encode_panel)
        encoding.setSpacing(12)
        encoding.setContentsMargins(0, 0, 0, 0)
        sidebar.addWidget(self.encode_panel)
        row = QHBoxLayout()
        row.addWidget(label('ENCODING', 'section'))
        row.addStretch()
        row.addWidget(label('MP4   /   H.264', 'subtitle'))
        encoding.addLayout(row)
        self.profile = Choice()
        self.profile.addItems([*PROFILES, 'Custom'])
        self.profile.model().item(len(PROFILES)).setEnabled(False)
        self.profile.setAccessibleName('Export preset')
        encoding.addWidget(self.profile)
        self.form = QFormLayout()
        self.form.setSpacing(8)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        def choice(name, values):
            w = Choice()
            for title, data in values:
                w.addItem(title, data)
            self.form.addRow(name, w)
            return w

        self.resolution = choice(
            'Resolution',
            [('Original', 0)] + [(f'{h}p', h) for h in (1440, 1080, 720, 480, 360, 240, 144)],
        )
        self.project_fps = FpsBox('Source')
        self.project_fps.setAccessibleName('Project FPS')
        self.project_fps.setToolTip(
            'Preview and export frame rate. Choose a preset or type a number from 1 to 240. '
            'Use Section FPS below Kept to lower the rate for one section.'
        )
        self.project_fps.committed.connect(self.change_fps)
        self.project_fps.invalid.connect(lambda message: self.statusBar().showMessage(message, 5000))
        self.form.addRow('Project FPS', self.project_fps)
        self.mode = choice(
            'Rate control', [('Constant quality', 0), ('Target bitrate', 1), ('File size limit', 2)]
        )
        self.quality = choice(
            'Quality (CRF)',
            [
                (f'{title} ({value})', value)
                for title, value in [
                    ('Excellent', 16),
                    ('High', 20),
                    ('Balanced', 23),
                    ('Smaller', 28),
                    ('Low', 34),
                    ('Very low', 42),
                    ('Minimum', 51),
                ]
            ],
        )
        self.quality.setCurrentIndex(1)
        self.bitrate = QDoubleSpinBox()
        self.bitrate.setRange(0.05, 200)
        self.bitrate.setSingleStep(0.25)
        self.bitrate.setValue(12)
        self.bitrate.setSuffix(' Mb/s')
        self.bitrate.setDecimals(2)
        self.bitrate.setToolTip('Type a video bitrate in Mb/s or use ↑ and ↓')
        self.bitrate.setMinimumHeight(34)
        self.bitrate_row = QWidget()
        rate = QHBoxLayout(self.bitrate_row)
        rate.setContentsMargins(0, 0, 0, 0)
        rate.setSpacing(2)
        rate.addWidget(self.bitrate, 1)
        rate.addWidget(tool('minus', 'Reduce bitrate', self.bitrate.stepDown))
        rate.addWidget(tool('add', 'Increase bitrate', self.bitrate.stepUp))
        self.form.addRow('Video bitrate', self.bitrate_row)
        self.platform = choice('Platform', [('Discord', 0), ('Fluxer', 1)])
        self.platform.setCurrentIndex(int(self.config.get('platform') == 'Fluxer'))
        self.upload_target = choice('File preset', [])
        self.upload_target.activated.connect(
            lambda i: self.limit.setValue(self.upload_target.itemData(i)) if i else self.limit.setFocus()
        )
        self.platform.currentIndexChanged.connect(self.update_targets)
        self.update_targets()
        self.limit = UploadLimit()
        self.limit.lineEdit().setTextMargins(6, 0, 0, 0)
        self.limit.setRange(0.1, 100000)
        self.limit.setDecimals(2)
        self.limit.setSuffix(' MB')
        self.limit.setValue(20)
        self.limit.setToolTip(
            'Strict cap in decimal MB. The finished file must be smaller than this limit.'
        )
        self.form.addRow('Upload limit', self.limit)
        self.preset = choice(
            'Encoder',
            [('Fastest', 'veryfast'), ('Fast', 'fast'), ('Balanced', 'medium'), ('Slow', 'slow')],
        )
        self.preset.setCurrentIndex(1)
        self.audio_tracks = choice('Audio', [])
        self.audio_tracks.currentIndexChanged.connect(self.change_audio)
        encoding.addLayout(self.form)
        self.estimate = label('', 'subtitle')
        self.estimate.setWordWrap(True)
        encoding.addWidget(self.estimate)
        self.adjust_panel = QWidget()
        sliders = QVBoxLayout(self.adjust_panel)
        sliders.setContentsMargins(0, 0, 0, 0)
        sliders.setSpacing(12)
        sliders.addWidget(label('APPLY TO', 'section'))
        self.scope = Choice()
        self.scope.setAccessibleName('Apply image adjustments to')
        self.scope.addItem('Entire recording')
        self.scope.currentIndexChanged.connect(self.refresh_adjustments)
        self.scope.activated.connect(self.select_scope)
        sliders.addWidget(self.scope)
        self.scope_note = label('Cyan values override global settings.', 'subtitle')
        self.scope_note.hide()

        self.crop_panel = CropPanel(self)
        sliders.addWidget(self.crop_panel)
        self.color_panel = QWidget()
        sliders.addWidget(self.color_panel)
        sliders = QVBoxLayout(self.color_panel)
        sliders.setSpacing(16)
        sliders.setContentsMargins(0, 0, 0, 0)
        sliders.addWidget(label('COLOR CORRECTION', 'section'))
        sliders.addWidget(self.scope_note)
        self.adjustments = {}
        self.readouts = {}
        for key, (low, high, default) in CHANNELS.items():
            row = QHBoxLayout()
            row.addWidget(label(key))
            w = QSlider(Qt.Horizontal)
            w.setRange(low, high)
            w.setValue(default)
            w.setAccessibleName(key)
            self.adjustments[key] = w
            row.addWidget(w, 1)
            readout = label(str(default) + '%', 'subtitle')
            readout.setFixedWidth(40)
            self.readouts[key] = readout
            w.sliderPressed.connect(self.begin_change)
            w.sliderReleased.connect(self.end_change)
            w.valueChanged.connect(lambda value, name=key: self.apply_adjustments(name, value))
            row.addWidget(readout)
            sliders.addLayout(row)
        self.reset_image = button('Reset global settings', self.reset_adjustments)
        sliders.addWidget(self.reset_image)
        self.adjust_panel.hide()
        self.inspector.currentChanged.connect(self.change_inspector)
        sidebar.addWidget(self.adjust_panel)
        sidebar.addStretch()
        scroll.setWidget(side)
        outer.addWidget(scroll, 1)
        self.export_footer = QFrame()
        self.export_footer.setObjectName('exportFooter')
        self.build_export_footer()
        outer.addWidget(self.export_footer)
        split.addWidget(pane)
        self.profile.activated.connect(self.apply_profile)
        self.profile.setToolTip('Export preset. Choose a starting point, then customize below')
        self.choices = {
            'resolution': self.resolution,
            'mode': self.mode,
            'quality': self.quality,
            'preset': self.preset,
        }
        for widget in self.choices.values():
            widget.currentIndexChanged.connect(self.settings_changed)
        self.bitrate.valueChanged.connect(self.settings_changed)
        self.limit.valueChanged.connect(self.settings_changed)

    def build_export_footer(self):
        footer = QVBoxLayout(self.export_footer)
        footer.setContentsMargins(12, 10, 12, 8)
        footer.setSpacing(7)
        self.quality_button = button(
            'Compare export quality', self.preview_quality, symbol='compare', key='Ctrl+P'
        )
        self.quality_button.setToolTip('Encode a temporary sample near the playhead (Ctrl+P)')
        footer.addWidget(self.quality_button)
        self.selection_only = ActionButton('Selection only: off', 'keep')
        self.selection_only.setCheckable(True)
        self.selection_only.toggled.connect(self.change_export_scope)
        self.selection_only.setObjectName('toggle')
        self.selection_only.setToolTip(
            'When on, export only kept footage inside the cyan selection, in list order.'
        )
        footer.addWidget(self.selection_only)
        row = QHBoxLayout()
        self.export_info = label('', 'subtitle')
        self.export_info.setWordWrap(True)
        self.export_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        row.addWidget(self.export_info, 1)
        self.platform_checks = PlatformButton()
        row.addWidget(self.platform_checks)
        footer.addLayout(row)
        footer.addWidget(label('SAVE TO', 'section'))
        row = QHBoxLayout()
        self.destination = QLineEdit()
        self.destination.setAccessibleName('Export folder')
        self.destination.editingFinished.connect(self.remember_folder)
        self.destination.textChanged.connect(self.destination.setToolTip)
        row.addWidget(self.destination, 1)
        self.browse_button = tool('folder', 'Choose export folder', self.browse_output)
        row.addWidget(self.browse_button)
        footer.addLayout(row)
        self.filename = QLineEdit()
        self.filename.setAccessibleName('MP4 filename')
        self.filename.setPlaceholderText('Filename.mp4')
        self.filename.textChanged.connect(self.filename.setToolTip)
        footer.addWidget(self.filename)
        self.export_button = button(
            'Export MP4', self.export, True, symbol='export', key='Ctrl+E', color='#0b252b'
        )
        footer.addWidget(self.export_button)
        self.multiple = False
        self.progress, self.total_bar = QProgressBar(), QProgressBar()
        self.stage_text, self.total_text = label(''), label('')
        for title, bar in [(self.stage_text, self.progress), (self.total_text, self.total_bar)]:
            footer.addWidget(title)
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            footer.addWidget(bar)
        self.timing = label('', 'clock')
        self.timing.setWordWrap(True)
        self.timing.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        footer.addWidget(self.timing)
        self.task_duration = 0
        self.cancel_button = button('Cancel task', self.cancel_task)
        footer.addWidget(self.cancel_button)
        self.task_label = label('', 'subtitle')
        self.task_label.setTextFormat(Qt.PlainText)
        self.task_label.setMaximumHeight(self.task_label.fontMetrics().lineSpacing() * 2 + 4)
        self.task_label.setWordWrap(True)
        self.task_label.hide()
        self.task_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        footer.addWidget(self.task_label)

    def start_job(self, fn, result, error=None, progress=None):
        job = Job(fn)
        if progress:
            job.signals.progress.connect(progress)
        self.jobs.add(job)
        job.signals.result.connect(result)
        job.signals.error.connect(error or self.show_error)
        job.signals.finished.connect(lambda: self.jobs.discard(job))
        self.pool.start(job)
        return job

    def scan(self):
        if not self.refresh.isEnabled():
            return
        self.save_edit()
        self.refresh.setEnabled(False)
        self.statusBar().showMessage('Scanning local Steam recording folders…')

        def complete(data):
            self.recordings, _, roots, errors = data
            self.refresh.setEnabled(True)
            self.filter_library()
            count = len(self.recordings)
            files = '1 recording' if count == 1 else f'{count} recordings'
            folders = '1 folder' if len(roots) == 1 else f'{len(roots)} folders'
            self.library_info.setText(f'{files} in {folders}')
            self.library_info.setToolTip('\n'.join(map(str, roots)) or 'Use + to add a recording folder')
            self.statusBar().showMessage(
                f'Found {len(self.recordings)} recordings'
                + (f' · {len(errors)} unreadable (see Shortcuts)' if errors else '')
            )
            self.scan_errors = errors
            last = self.config.get('last_recording')
            if last and not any(r.key == last for r in self.recordings):
                self.statusBar().showMessage(
                    'The last recording is missing. Its edits were not applied.'
                )
                if self.recording and self.recording.key == last:
                    self.generation += 1
                    self.analysis.set()
                    self.seek_timer.stop()
                    self.reset_player()
                    self.playlist = None
                    self.timeline.peaks = None
                    self.timeline.sections = []
                    self.timeline.set_keys([])
                    self.timeline.active = -1
                    self.timeline.markers = []
                    self.timeline.setEnabled(False)
                    self.silence_button.setEnabled(False)
                    self.history, self.future, self.edit = [], [], None
                    self.selection_only.setChecked(False)
                    self.export_info.clear()
                    self.platform_checks.set_checks([])
                    self.cuts_list.clear()
                    self.adjust_panel.setEnabled(False)
                    self.set_busy_controls()
                    self.notice.setText('Recording no longer available. Select another recording.')
                    self.notice.show()
                    if self.library.count():
                        self.library.setCurrentRow(0)

        def fail(message):
            self.refresh.setEnabled(True)
            self.show_error(message)

        self.start_job(lambda _: discover(self.extra), complete, fail)

    def filter_library(self):
        previous = self.recording.key if self.recording else self.config.get('last_recording')
        self.library.blockSignals(True)
        self.library.clear()
        selected = None
        query = self.search.text().casefold()
        for recording in self.recordings:
            text = f'{recording.game}\n{recording.date:%d %b %Y, %H:%M}\n{timecode(recording.duration)}   {recording.kind}'
            if query not in text.casefold():
                continue
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, recording)
            item.setToolTip(str(recording.manifest))
            self.library.addItem(item)
            if recording.key == previous:
                selected = item
        self.library.blockSignals(False)
        if selected:
            self.library.setCurrentItem(selected)
        elif self.library.count() and self.recording is None:
            self.library.setCurrentRow(0)

    def add_folder(self):
        path = QFileDialog.getExistingDirectory(self, 'Select Steam recording folder')
        if path:
            self.extra = list(dict.fromkeys([*self.extra, path]))
            self.save_settings()
            self.scan()

    def edit_path(self):
        return self.state_dir / (
            'edit-' + hashlib.sha256(self.recording.key.encode()).hexdigest()[:24] + '.json'
        )

    def reset_player(self):
        self.loading_source = self.switching = False
        self.desired_window = self.current_window = None
        self.failed_position = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.video.clear_frame()

    def refresh_markers(self):
        record = self.recording
        if not record or not self.edit or self.marker_job:
            return
        self.marker_job = True

        def done(markers):
            self.marker_job = False
            if self.recording is not record or markers is None or markers == record.markers:
                return
            record.markers = markers
            self.timeline.markers = markers
            self.timeline.update()
            self.overview.update()
            self.video.rail.update()
            self.set_busy_controls()

        self.start_job(lambda _: read_markers(record), done, lambda _: done(None))

    def retry_open(self):
        # A retry against the old fragment list cannot recover from Steam
        # rotating a recording. Reparse once, with a new playback cache.
        if self.retried_open or self.history or self.runner or not self.recording:
            return
        self.retried_open = True
        old, generation = self.recording, self.generation
        request = self.playback_request

        def reopen(record):
            if (
                self.generation != generation
                or self.playback_request != request
                or self.history
                or self.runner
                or self.recording is not old
            ):
                return
            item = self.library.currentItem()
            if item is None or item.data(Qt.UserRole) is not old:
                return
            self.recordings = [record if r is old else r for r in self.recordings]
            item.setData(Qt.UserRole, record)
            self.open_item(item, retry=True)

        def reread(_):
            time.sleep(0.6)
            return parse_recording(old.manifest, {old.appid: old.game})

        self.statusBar().showMessage('Checking for updated recording files…', 3000)
        self.start_job(reread, reopen, lambda _: None)

    def open_item(self, item, previous=None, *, retry=False):
        if item is None:
            return
        recording = item.data(Qt.ItemDataRole.UserRole)
        if self.recording is recording:
            return
        self.timeline_clipboard.reset()
        self.save_edit()
        self.save_timer.stop()
        self.seek_timer.stop()
        self.paused_target = None
        self.generation += 1
        generation = self.generation
        self.reset_player()
        self.playlist = None
        self.preview_mode = None
        self.windows = {}
        self.preparing = set()
        self.current_window = None
        self.window_offset = 0
        self.window_end = 0
        self.playback_request += 1
        self.switching = False
        self.recording = recording
        self.load_aspect()
        self.retried_open = retry
        self.temp_speed = None
        self.apply_speed.hide()
        self.history, self.future, self.edit = [], [], None
        self.selection_only.setChecked(False)
        self.export_info.clear()
        self.platform_checks.set_checks([])
        self.hide_frame()
        self.timeline.active = -1
        self.timeline.resizing.stop()
        self.timeline.drag = None
        self.analysis.set()
        self.timeline.peaks = None
        self.silence_button.setEnabled(False)
        self.timeline.sections = []
        self.timeline.set_keys([])
        self.timeline.clear_key_selection()
        self.timeline.markers = []
        self.timeline.setEnabled(False)
        self.cuts_list.clear()
        self.video.canvas.set_zoom(1)
        self.before = None
        self.crop_panel.editing.setChecked(False)
        self.scope.clear()
        self.scope.addItem('Entire recording')
        self.adjust_panel.setEnabled(False)
        self.refresh_adjustments()
        self.default_name()
        self.game_title.setText(recording.game)
        self.game_title.setToolTip(recording.game)
        self.meta.clear()
        self.notice.setText('Reading video details…')
        self.notice.show()
        self.set_busy_controls()

        def ready(data):
            if generation != self.generation:
                return
            fps, self.stamp, modified = data
            self.fps = fps if fps > 0 else 60
            self.timeline.frame = 1 / self.fps
            view = {}
            self.edit = Edit(recording.duration)
            try:
                saved = json.loads(self.edit_path().read_text(encoding='utf-8'))
                restored, state = restore(saved, self.stamp, recording.duration)
                added = recording.duration - saved['duration'] >= 0.001
                if (
                    restored.pristine
                    or (recording.key in self.seen and not added)
                    or self.ask_restore(added)
                ):
                    self.edit, view = restored, state
            except FileNotFoundError:
                pass
            except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
                path = self.edit_path()
                try:
                    path.rename(path.with_suffix(f'.unverified-{time.time_ns()}.json'))
                except OSError:
                    self.statusBar().showMessage('Could not back up the previous edit.')
                recording.warnings.append(
                    'Footage changed or the saved edit could not be verified. Opened without cuts.'
                )
            self.config['last_recording'] = recording.key
            self.seen.add(recording.key)
            self.timeline.setEnabled(True)
            self.timeline.active = view.get('active', -1)
            self.timeline.duration = max(0.001, recording.duration)
            self.timeline.zoom = max(1, view.get('zoom', 1))
            self.timeline.offset = max(
                0, min(recording.duration - self.timeline.span, view.get('offset', 0))
            )
            self.timeline.markers = [m for m in recording.markers if m[0] <= recording.duration]
            self.timeline.position = view.get('position', 0)
            self.adjust_panel.setEnabled(True)
            self.set_selection(*view.get('selection', (0, recording.duration)))
            self.audio_tracks.blockSignals(True)
            self.audio_tracks.clear()
            for idx, track in enumerate(t for t in recording.tracks if t.kind == 'audio'):
                self.audio_tracks.addItem(f'Track {idx + 1} ({track.codec})', idx)
            self.audio_tracks.addItem('No audio', -1)
            self.audio_tracks.setCurrentIndex(max(0, self.audio_tracks.findData(view.get('track', 0))))
            self.audio_tracks.blockSignals(False)
            self.make_playlist(self.timeline.position)
            self.update_edit()
            self.overview.update()
            self.clock.setText(
                f'{timecode(self.timeline.position, True)} / {timecode(recording.duration)}'
            )
            self.meta.setText(
                f'{recording.date:%d %b %Y, %H:%M}    /    {recording.video.height}p   ≈{self.fps:.0f} fps'
            )
            self.meta.setToolTip(
                f'{recording.video.width} × {recording.video.height}  ·  {recording.video.codec}  ·  {recording.size / 1e9:.2f} GB  ·  {len(recording.video.segments):,} fragments  ·  App {recording.appid}'
            )
            notice = ' '.join(recording.warnings)
            if modified > time.time() - 90:
                notice += ' Recording may be active. Stop the game before exporting.'
            self.notice.setToolTip('')
            self.notice.setText(notice)
            self.notice.setVisible(bool(notice))
            self.set_busy_controls()

        def unavailable(message):
            if generation == self.generation:
                self.notice.setText(
                    'Recording unavailable. Refresh the library to check for surviving footage.'
                )
                self.notice.setToolTip(message)
                self.notice.show()
                self.retry_open()

        def inspect(_):
            fps = inspect_recording(recording)
            # Steam and antivirus scanners can briefly lock a newly written file.
            try:
                return fps, fingerprint(recording), recording.manifest.stat().st_mtime
            except OSError:
                time.sleep(0.45)
                return fps, fingerprint(recording), recording.manifest.stat().st_mtime

        self.start_job(inspect, ready, unavailable)

    def ask_restore(self, added):
        box = QMessageBox(self)
        box.setWindowTitle('Resume editing')
        box.setText(f'Restore the last edit for {self.recording.game}?')
        box.setInformativeText(
            'New footage will be added after your kept sections.'
            if added
            else 'Starting with the full recording will replace your saved edit.'
        )
        resume = box.addButton(
            'Restore and include new footage' if added else 'Restore edit', QMessageBox.AcceptRole
        )
        whole = box.addButton('Use full recording', QMessageBox.DestructiveRole)
        box.setDefaultButton(resume)
        box.setEscapeButton(resume)
        box.exec()
        return box.clickedButton() != whole

    def make_playlist(self, position=0):
        self.reset_player()
        self.prefetch_failed.clear()
        self.playlist = Playlist(
            self.recording,
            Path(self.temp.name) / f'playback-{self.generation}-{self.audio_tracks.currentData()}',
            self.audio_tracks.currentData() if self.audio_tracks.currentData() is not None else 0,
        )
        self.windows = {}
        self.preparing = set()
        self.desired_window = None
        self.current_window = None
        self.window_offset = 0
        self.window_end = 0
        self.analysis.set()
        self.timeline.peaks = None
        self.silence_button.setEnabled(False)
        self.analysis_pending = True
        self.request_window(position, False)

    def analyze_track(self):
        self.analysis.set()
        cancel = self.analysis = threading.Event()
        playlist = self.playlist
        self.timeline.peaks = None
        self.timeline.update()
        button = self.silence_button
        button.setEnabled(False)
        button.setText('Analyzing…' if playlist.has_audio else 'Silence…')
        button.setToolTip(
            'Analyzing audio in the background' if playlist.has_audio else 'Select an audio track'
        )
        if not playlist.has_audio:
            return

        def done(peaks):
            if cancel.is_set() or self.playlist is not playlist:
                return
            self.timeline.peaks = peaks
            self.timeline.update()
            button.setText('Silence…')
            button.setEnabled(bool(peaks))
            button.setToolTip(
                'Review silent stretches before removing them' if peaks else 'Audio analysis unavailable'
            )

        self.start_job(lambda _: analyze(playlist, cancel), done, lambda _: done(None))

    def review_silence(self):
        if not self.playlist or not self.timeline.peaks or self.reviewing_silence:
            return
        self.jump_highlight(self.cursor_time())
        dialog = SilenceDialog(self)
        self.reviewing_silence = True
        self.sync_rate()

        def finished():
            self.reviewing_silence = False
            self.sync_rate()
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()

    def change_audio(self):
        if not self.recording or not self.playlist or self.runner:
            return
        position = self.source_position()
        self.player.pause()
        self.make_playlist(position)
        self.settings_changed()

    def decoder_error(self, error, message):
        self.statusBar().showMessage('Playback error: ' + message)
        # A decoder error may stop the clock, so the stall check alone cannot see it.
        if (
            self.current_window
            and not self.switching
            and not self.loading_source
            and self.failed_position is None
        ):
            self.playback_failed(self.cursor_time(), message)

    def seek_player(self, seconds):
        self.video.reset_cadence()
        # The direct PySide setPosition binding keeps the GIL while Qt connects
        # the new audio renderer. The old renderer needs the GIL in disconnectNotify
        # while holding Qt's connection mutex. invokeMethod releases the GIL and
        # DirectConnection keeps the seek synchronous on the GUI thread.
        ms = round(max(0, seconds - self.window_offset) * 1000)
        if not QMetaObject.invokeMethod(
            self.player, 'setPosition', Qt.DirectConnection, Q_ARG('qlonglong', ms)
        ):
            raise RuntimeError('Qt could not dispatch the playback seek.')

    def check_playback(self):
        if not self.playlist or not self.current_window or self.desired_window:
            return
        if not self.loading_source and not self.player.isPlaying():
            return
        now = time.monotonic()
        if now - self.last_frame < (5 if self.loading_source else 2.5):
            return
        self.last_frame = now
        self.good_frames = 0
        position = self.pending_position if self.loading_source else self.source_position()
        playing = self.load_playing if self.loading_source else True
        self.recoveries += 1
        if self.recoveries == 1 and not self.loading_source:
            self.player.pause()
            self.seek_player(position)
            self.player.play()
        elif self.recoveries <= 2:
            self.load_window(self.current_window, position, playing, retry=True)
        else:
            self.playback_failed(position, self.player.errorString() or 'No video frames received.')

    def playback_failed(self, position, message):
        self.desired_window = None
        self.loading_source = self.switching = False
        self.failed_position = position
        self.player.pause()
        self.statusBar().showMessage('Playback stopped. Press Play to retry. ' + message)
        if self.analysis_pending:
            self.retry_open()

    def playback_state(self, state):
        if state != QMediaPlayer.PlaybackState.PlayingState and self.video.cadence is not None:
            self.video.reset_cadence()
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.paused_target = None
            self.last_frame = time.monotonic()
        elif state == QMediaPlayer.PlaybackState.PausedState and self.edit and not self.switching:
            self.crop_panel.sync(self.cursor_time())

    def media_status(self, status):
        if status == QMediaPlayer.MediaStatus.LoadedMedia and self.loading_source:
            self.awaiting_media = False
            self.seek_player(self.pending_position)
            self.sync_rate(self.pending_position, force=True)
            if self.load_playing:
                self.player.play()
            else:
                self.player.pause()
        elif (
            status == QMediaPlayer.MediaStatus.EndOfMedia
            and self.recording
            and self.current_window
            and not self.switching
            and self.window_end < self.recording.duration - 0.1
        ):
            self.request_window(self.window_end - 0.01, True, force_block=self.current_window.block + 1)

    def first_frame(self, frame):
        if not frame.isValid() or (self.switching and (not self.loading_source or self.awaiting_media)):
            return
        if self.loading_source and not self.video.videoSink().videoFrame().isValid():
            # A queued frame from the previous source can outlive the sink reset.
            return
        self.last_frame = time.monotonic()
        self.good_frames += 1
        if self.good_frames == 8:
            self.recoveries = 0
        self.present_frame(frame)
        if self.loading_source:
            self.loading_source = False
            self.video.hold_frame(False)
            if self.analysis_pending:
                self.analysis_pending = False
                self.analyze_track()
            self.switching = False
            if not self.load_playing:
                self.player.pause()
            # Some Qt backends reset to the first buffered frame when play()
            # follows LoadedMedia. Correct a lost seek once the renderer exists.
            tolerance = max(0.08, 1.5 / self.fps) if self.load_playing else 0.001
            if abs(self.source_position() - self.pending_position) > tolerance:
                self.seek_player(self.pending_position)
            self.position_changed(self.player.position())

    def present_frame(self, frame):
        if not self.edit or not self.player.isPlaying() or frame.startTime() < 0:
            self.video.present(frame, self.cursor_time())
            return
        position = self.window_offset + frame.startTime() / 1e6
        clip = self.playback_clip(position)
        project = self.edit.fps or self.fps
        fps = clip.output_fps(project) if clip else project
        speed = self.player.playbackRate()
        if (
            self.reviewing_silence
            or self.timeline.drag == 'seek'
            or self.video.rail.dragging
            or fps >= self.fps * speed
        ):
            self.video.present(frame, position)
            return
        origin, limit = clip.bounds if clip else (0, self.edit.duration)
        if self.preview_mode:
            ranges, index = self.preview_mode
            origin, limit = ranges[index]
        duration = (frame.endTime() - frame.startTime()) / 1e6
        end = position + (duration if duration > 0 else 1 / self.fps)
        self.video.present_paced(frame, position, min(end, limit), origin, fps, speed)

    def source_position(self):
        return self.window_offset + self.player.position() / 1000

    def window_dir(self):
        return self.playlist.path.parent / 'windows'

    def request_window(self, position, playing=False, force_block=None, prefetch=False):
        if not self.playlist:
            return
        position = max(0, min(self.recording.duration - 0.001, position))
        block = int(position // 60) if force_block is None else force_block
        if prefetch and (block in self.windows or block in self.prefetch_failed):
            return
        if not prefetch:
            if self.loading_source:
                # A second jump supersedes a source whose decoder is not ready.
                self.current_window = None
                self.loading_source = False
            self.failed_position = None
            self.playback_request += 1
            request = self.playback_request
            self.switching = True
            self.desired_window = (block, position, playing, request)
            self.player.pause()
        generation = self.generation
        playlist = self.playlist
        directory = self.window_dir()

        def deliver(window):
            if generation != self.generation or self.playlist is not playlist:
                return
            self.preparing.discard(block)
            self.windows[block] = window
            desired = getattr(self, 'desired_window', None)
            if desired and desired[0] == block:
                _, pos, play, request = desired
                if request == self.playback_request:
                    self.desired_window = None
                    self.load_window(window, pos, play)
            # Keep current and neighboring windows; memory/disk use is bounded.
            for key in list(self.windows):
                current = self.current_window.block if self.current_window else block
                if abs(key - current) > 1 and key != block:
                    path = self.windows.pop(key).path
                    try:
                        path.unlink(missing_ok=True)
                    except PermissionError:
                        # Windows may still have the previous source open. Retry at shutdown.
                        pass

        if block in self.windows:
            deliver(self.windows[block])
            return
        if block in self.preparing:
            return
        self.preparing.add(block)
        if not prefetch:
            self.statusBar().showMessage('Preparing a small, lossless playback window…')

        def fail(message):
            if generation != self.generation or self.playlist is not playlist:
                return
            self.preparing.discard(block)
            self.prefetch_failed.add(block)
            if self.desired_window and self.desired_window[0] == block:
                self.playback_failed(self.desired_window[1], message)

        def prepare(_):
            try:
                return prepare_playback_window(playlist, block * 60, directory)
            except (MediaError, OSError):
                time.sleep(0.45)
                return prepare_playback_window(playlist, block * 60, directory)

        self.start_job(prepare, deliver, fail)

    def load_window(self, window, position, playing, *, retry=False):
        self.switching = True
        self.video.hold_frame(True)
        self.failed_position = None
        self.good_frames = 0
        self.last_frame = time.monotonic()
        if not retry:
            self.recoveries = 0
        self.current_window = window
        self.window_offset = window.start
        self.window_end = window.end
        self.paused_target = None if playing else position
        self.pending_position = position
        self.load_playing = playing
        # Stopping the old decoder inside setSource can synchronously emit
        # LoadedMedia for the OLD URL. Only arm the new seek after setSource.
        self.awaiting_media = True
        self.loading_source = False
        url = QUrl.fromLocalFile(str(window.path))
        if self.player.source() == url:
            self.player.setSource(QUrl())
        self.statusBar().showMessage('Ready')
        self.player.setSource(url)
        self.loading_source = True
        if self.player.mediaStatus() == QMediaPlayer.MediaStatus.LoadedMedia:
            self.media_status(QMediaPlayer.MediaStatus.LoadedMedia)

    def set_source_position(self, seconds, playing=None, *, decode=None):
        if not self.playlist:
            return
        seconds = max(0, min(self.recording.duration - 0.001, seconds))
        if playing is None:
            playing = (
                self.desired_window[2]
                if self.desired_window
                else (self.load_playing if self.loading_source else self.player.isPlaying())
            )
        self.paused_target = None if playing else seconds
        if not playing:
            if (
                self.crop_panel.editing.isChecked()
                and self.inspector.currentIndex() == 1
                and self.scope.currentIndex() > 0
            ):
                clip = self.edit.at(seconds)
                if clip and clip is not self.crop_panel.target():
                    self.scope.setCurrentIndex(self.edit.sections.index(clip) + 1)
            self.crop_panel.sync(seconds)
        if (
            self.current_window
            and self.failed_position is None
            and self.current_window.start <= seconds < self.current_window.end
            and (
                seconds < self.current_window.end - 0.1
                or self.current_window.end >= self.recording.duration - 0.05
            )
        ):
            self.desired_window = None
            self.switching = self.loading_source
            if self.loading_source:
                self.pending_position = seconds
                self.load_playing = playing
                if not self.awaiting_media:
                    self.media_status(QMediaPlayer.MediaStatus.LoadedMedia)
                return
            self.seek_player(seconds if decode is None else decode)
            if playing:
                self.player.play()
            else:
                self.player.pause()
        else:
            self.request_window(seconds, playing)

    def toggle_mute(self):
        self.audio.setMuted(not self.audio.isMuted())

    def mute_changed(self, muted):
        self.mute.setChecked(muted)
        self.mute.setIcon(icon('muted', '#ffaaaa') if muted else icon('volume'))
        action = 'Unmute playback' if muted else 'Mute playback'
        self.mute.setToolTip(f'{action} (M)')
        self.mute.setAccessibleName(action)

    def toggle_play(self):
        if not self.playlist:
            return
        self.preview_mode = None
        if self.failed_position is not None:
            self.request_window(self.failed_position, True)
            return
        if self.desired_window:
            block, position, play, request = self.desired_window
            self.desired_window = (block, position, not play, request)
            return
        if self.loading_source:
            self.load_playing = not self.load_playing
            if not self.awaiting_media:
                self.media_status(QMediaPlayer.MediaStatus.LoadedMedia)
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def seek_to(self, seconds, *, decode=None):
        if not self.playlist:
            return
        self.preview_mode = None
        self.seek_decode = decode
        self.seek_target = max(0, min(self.recording.duration - 0.001, seconds))
        self.timeline.deselect_distant_keys(self.seek_target)
        self.timeline.position = self.seek_target
        self.video.rail.update()
        self.clock.setText(f'{timecode(self.seek_target, True)} / {timecode(self.recording.duration)}')
        self.timeline.update()
        # Throttle scrubbing inside an indexed window. Debounce distant jumps so
        # a single swipe across hours of footage doesn't queue dozens of remuxes.
        local = (
            self.current_window
            and self.current_window.start <= self.seek_target < self.current_window.end - 0.1
        )
        if not (
            local
            and (self.timeline.drag == 'seek' or self.video.rail.dragging)
            and self.seek_timer.isActive()
        ):
            self.seek_timer.start()

    def flush_seek(self):
        if self.playlist:
            self.set_source_position(self.seek_target, decode=self.seek_decode)

    def seek_by(self, delta):
        self.jump(self.cursor_time() + delta)

    def step(self, direction):
        if not self.playlist:
            return
        self.player.pause()
        t = self.cursor_time()
        frames = self.current_window.frames if self.current_window and not self.switching else ()
        if self.paused_target is None and not self.seek_timer.isActive() and frames:
            frame = self.video.videoSink().videoFrame()
            if frame.isValid() and frame.startTime() >= 0:
                t = self.window_offset + frame.startTime() / 1e6
        target, decode = frame_step(frames, self.timeline.keys, t, direction, self.fps)
        self.timeline.reveal(target)
        self.seek_to(target, decode=min(self.recording.duration - 0.001, max(0, decode)))
        key = next((k for k in self.timeline.keys if k[1] == target), None)
        if key:
            self.timeline.key_mode = True
            self.timeline.key_anchor = key
            self.timeline.selected_keys = {key}

    def position_changed(self, ms):
        if not self.recording:
            return
        if self.switching or self.loading_source:
            return
        t = (
            self.paused_target
            if self.paused_target is not None and not self.player.isPlaying()
            else self.window_offset + ms / 1000
        )
        if not self.player.isPlaying():
            self.crop_panel.sync(t)
        self.sync_rate(t)
        self.clock.setText(f'{timecode(t, True)} / {timecode(self.recording.duration)}')
        if (
            self.timeline.drag != 'seek'
            and not self.video.rail.dragging
            and not self.seek_timer.isActive()
        ):
            self.timeline.position = t
            self.video.rail.update()
            self.timeline.update()
        if self.preview_mode:
            ranges, index = self.preview_mode
            _, b = ranges[index]
            if t >= b - 0.015:
                if index + 1 < len(ranges):
                    self.preview_mode = (ranges, index + 1)
                    self.set_source_position(ranges[index + 1][0], True)
                else:
                    self.preview_mode = None
                    self.player.pause()
                    self.set_source_position(b, False)
                return

        if (
            self.current_window
            and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        ):
            next_block = self.current_window.block + 1
            if next_block * 60 < self.recording.duration and t > next_block * 60 - 18:
                self.request_window(next_block * 60, True, prefetch=True)
            if t >= next_block * 60 and next_block in self.windows and not self.switching:
                self.load_window(self.windows[next_block], t, True)

    def selection_changed(self, a, b):
        with self.changing():
            self.set_selection(a, b)

    def set_selection(self, a, b):
        if not self.edit:
            return
        a = max(0, min(a, self.edit.duration))
        b = max(a, min(b, self.edit.duration))
        self.timeline.selection = a, b
        self.in_time.setText(timecode(a, True))
        self.out_time.setText(timecode(b, True))
        self.selection_length.setText(timecode(b - a, True))
        if self.selection_only.isChecked():
            self.update_estimate(self.export_settings())
        self.timeline.update()

    def read_selection(self):
        if not self.edit or not (self.in_time.isModified() or self.out_time.isModified()):
            return
        try:
            a, b = parse_time(self.in_time.text()), parse_time(self.out_time.text())
            if max(a, b) > self.edit.duration + 0.001:
                raise ValueError('Enter a time inside the recording.')
            if a >= b:
                if self.sender() == self.in_time:
                    b = self.edit.duration
                else:
                    a = 0
            if a >= b:
                raise ValueError('Choose a non-empty selection.')
            self.timeline.clear_key_selection()
            self.selection_changed(a, b)
        except ValueError as error:
            self.statusBar().showMessage(str(error))
            self.selection_changed(*self.timeline.selection)

    def select_recording(self, which='both'):
        if not self.edit:
            return
        a, b = self.timeline.selection
        with self.changing():
            self.timeline.clear_key_selection()
            self.set_selection(0 if which != 'end' else a, self.edit.duration if which != 'start' else b)

    def set_boundary(self, which):
        if not self.edit:
            return
        a, b = self.timeline.selection
        t = self.cursor_time()
        if which == 'start':
            a = min(t, self.edit.duration - self.timeline.frame)
            if a >= b - 0.001:
                b = self.edit.duration
        else:
            b = max(t, self.timeline.frame)
            if b <= a + 0.001:
                a = 0
        self.timeline.clear_key_selection()
        self.selection_changed(a, b)

    def cursor_time(self):
        if self.seek_timer.isActive():
            return self.seek_target
        if self.switching:
            if self.desired_window:
                return self.desired_window[1]
            if self.pending_position is not None:
                return self.pending_position
        if self.paused_target is not None and not self.player.isPlaying():
            return self.paused_target
        return self.source_position()

    def jump(self, t):
        self.timeline.reveal(t)
        self.seek_to(t)

    def jump_boundary(self, direction):
        if self.playlist:
            edge = self.timeline.boundary(self.cursor_time(), direction)
            if edge is not None:
                self.jump_highlight(edge)

    def jump_highlight(self, position):
        if not self.playlist:
            return
        self.seek_timer.stop()
        self.preview_mode = None
        self.player.pause()
        self.timeline.deselect_distant_keys(position)
        self.timeline.reveal(position)
        self.timeline.position = position
        self.video.rail.update()
        self.timeline.update()
        self.set_source_position(position, False)

    def screenshot_state(self, enabled):
        prefix = 'Photos' if self.editor.width() < 650 else 'Screenshots'
        self.screenshots.setText(prefix + (' on' if enabled else ' off'))
        self.screenshots.setToolTip(
            'Jump to markers and screenshots'
            if enabled
            else 'Jump to markers only. Click to include screenshots'
        )

    def toggle_screenshots(self, enabled):
        self.screenshot_state(enabled)
        self.config['screenshots'] = enabled
        self.set_busy_controls()
        self.save_settings()

    def highlights(self):
        return [m for m in self.timeline.markers if m[1] != 'Screenshot' or self.screenshots.isChecked()]

    def highlight(self, direction):
        t = self.cursor_time()
        markers = self.highlights()
        for pos, kind, desc in markers if direction > 0 else reversed(markers):
            if (pos - t) * direction > 0.002:
                self.jump_highlight(pos)
                self.statusBar().showMessage(
                    f'{kind}  ·  {timecode(pos, True)}' + (f'  ·  {desc}' if desc != kind else '')
                )
                return
        self.statusBar().showMessage('No further highlights in this direction.')

    def request_frame(self, t, x):
        if not self.edit:
            return
        self.frame_x = x
        self.frame_pending = t
        if not self.thumb.isVisible():
            self.thumb.setText(timecode(t, True))
        self.position_thumb()
        if not self.frame_job:
            self.decode_frame()

    def position_thumb(self):
        self.thumb.adjustSize()
        point = self.timeline.mapTo(self, QPoint(self.frame_x, 0))
        left = max(0, min(self.width() - self.thumb.width(), point.x() - self.thumb.width() // 2))
        self.thumb.move(self.mapToGlobal(QPoint(left, point.y() - self.thumb.height())))
        self.thumb.raise_()
        self.thumb.show()

    def decode_frame(self):
        session, recording, t = self.frame_session, self.recording, self.frame_pending
        self.frame_pending = None
        self.frame_job = True

        def display(data):
            self.frame_job = False
            if self.frame_session == session:
                image = QPixmap()
                if data and image.loadFromData(data):
                    self.thumb.setPixmap(image)
                else:
                    self.thumb.setText(timecode(t, True))
                self.position_thumb()
            if self.frame_pending is not None:
                self.decode_frame()

        self.start_job(lambda _: handle_frame(recording, t), display, lambda _: display(None))

    def hide_frame(self):
        self.frame_session += 1
        self.frame_pending = None
        self.thumb.hide()

    def snapshot(self):
        return (
            deepcopy(self.edit),
            self.timeline.selection,
            self.timeline.active,
            self.scope.currentIndex(),
            self.timeline.selected_keys.copy(),
            self.timeline.key_anchor,
            self.timeline.selected_sections.copy(),
            self.timeline.section_anchor,
        )

    def drop_draft_steps(self):
        for stack in self.history, self.future:
            stack[:] = [entry for entry in stack if not isinstance(entry, DraftStep)]
        self.set_busy_controls()

    def begin_change(self):
        if self.edit is not None and self.before is None:
            self.before = self.snapshot()
            self.draft_before = self.crop_panel.draft
            self.draft_touched = False

    def end_change(self):
        if self.before is None:
            return
        before, self.before = self.before, None
        if self.draft_touched and self.crop_panel.draft and self.crop_panel.draft != self.draft_before:
            before = DraftStep(self.draft_before, self.crop_panel.draft)
        elif before[0] == self.edit and before[1] == self.timeline.selection:
            return
        self.history = [*self.history[-99:], before]
        self.future.clear()
        self.set_busy_controls()

    @contextmanager
    def changing(self):
        # A drag can change the selection, edit, and current section together.
        nested = self.before is not None
        if not nested:
            self.begin_change()
        try:
            yield
        finally:
            if not nested:
                self.end_change()

    def eventFilter(self, obj, event):
        if (
            self.tour.isVisible()
            and QApplication.activeModalWidget() is None
            and self.tour.filter_input(obj, event)
        ):
            return True
        if (
            event.type() == QEvent.MouseButtonPress
            and event.button() == Qt.MiddleButton
            and obj is self.cuts_list.viewport()
        ):
            item = self.cuts_list.itemAt(event.position().toPoint())
            if item:
                self.timeline.fit_range(*item.data(Qt.UserRole))
                return True
        if obj is self.editor and event.type() == QEvent.Resize:
            width = event.size().width()
            compact = width < 780
            self.marker_label.setVisible(width >= 650)
            self.meta.setVisible(width >= 670)
            self.screenshot_state(self.screenshots.isChecked())
            self.play_range.setText('' if width < 650 else 'Play selection')
            self.selection_length.setVisible(width >= 595)
            for control in self.prev_marker, self.next_marker, self.fit_sections, self.mute:
                control.compact = compact
                control.updateGeometry()
            for control in self.transport_buttons:
                control.compact = compact
                control.setFixedWidth(30 if compact else 86 if control is self.play else 58)
            self.volume.setFixedWidth(42 if event.size().width() < 620 else 62)
        if event.type() in (QEvent.KeyPress, QEvent.KeyRelease) and event.key() == Qt.Key_Shift:
            self.add_button.set_key('Shift+A' if event.type() == QEvent.KeyPress else 'A')
            self.add_button.setText(
                'Extend section' if event.type() == QEvent.KeyPress else 'Add section'
            )
        elif obj is self and event.type() == QEvent.WindowDeactivate:
            self.add_button.setText('Add section')
            self.add_button.set_key('A')
        return super().eventFilter(obj, event)

    def focus_section(self, index, rows=None, anchor=None):
        self.timeline.clear_key_selection()
        self.preview_mode = None
        self.timeline.select_sections(index, rows, anchor)
        self.tabs.setCurrentIndex(0)
        self.update_edit()
        if index >= 0:
            self.set_selection(*self.edit.sections[index].bounds)

    def trim_selection(self):
        if self.edit:
            a, b = self.timeline.selection
            if b - a < 0.001:
                return
            with self.changing():
                parent = self.edit.at(a)
                self.edit.sections = [
                    parent.piece(a, b) if parent and b <= parent.end else Section(a, b)
                ]
                self.edit.manual = False
                self.focus_section(0)

    def add_selection(self, checked=False, *, extend=None):
        if not self.edit:
            return
        a, b = self.timeline.selection
        if b - a < 0.001:
            return
        if extend is None:
            extend = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
        if extend:
            indices = [i for i, c in enumerate(self.edit.sections) if c.start <= b and c.end >= a]
            if indices:
                self.merge_sections(indices, a, b)
                return
        with self.changing():
            index = self.edit.add(a, b)
            if index is not None:
                self.focus_section(index)
            else:
                self.statusBar().showMessage(
                    'Already kept. Use C to split or Keep only to start a clip.', 4000
                )

    def merge_sections(self, indices, a, b):
        sections = self.edit.sections
        source = indices[0]
        if any(sections[i].settings() != sections[source].settings() for i in indices):
            choices = [self.section_title(i) for i in indices]
            value, ok = QInputDialog.getItem(
                self,
                'Merge sections',
                'Which section’s settings should the merged section use?',
                choices,
                0,
                False,
            )
            if not ok:
                return
            source = indices[choices.index(value)]
        with self.changing():
            self.focus_section(self.edit.merge(indices, source, a, b))

    def split_section(self):
        if not self.edit or self.timeline.drag:
            return
        with self.changing():
            index = self.edit.split(self.cursor_time(), self.timeline.frame)
            if index is None:
                self.statusBar().showMessage(
                    'Place the playhead inside a kept section to split it.', 4000
                )
            else:
                self.focus_section(index)

    def section_title(self, i):
        clip = self.edit.sections[i]
        return f'{i + 1:02}  {clip.name or "Section"}'

    def rename_section(self, index=None):
        if not self.edit:
            return
        if index is None:
            index = self.timeline.active
        if not 0 <= index < len(self.edit.sections):
            return
        clip = self.edit.sections[index]
        name, ok = QInputDialog.getText(self, 'Rename section', 'Section name', text=clip.name)
        if ok:
            with self.changing():
                clip.name = name.strip()[:120]
                self.focus_section(index)

    def double_list(self, item):
        if self.tabs.currentIndex():
            self.play_list()
        else:
            self.rename_section(self.cuts_list.row(item))

    def list_menu(self, point):
        row = self.cuts_list.indexAt(point).row()
        if row >= 0 and not self.tabs.currentIndex():
            self.section_menu(row, self.cuts_list.viewport().mapToGlobal(point))

    def section_menu(self, index, position):
        self.pick_section(index)
        clip = self.edit.sections[index]
        menu = QMenu(self)
        zoom = menu.addAction('Zoom to section    Middle click')
        rename = menu.addAction('Rename…    F2')
        merges = {}
        for i, other in enumerate(self.edit.sections):
            if other.start == clip.end or other.end == clip.start:
                merges[menu.addAction('Merge with ' + self.section_title(i))] = i
        chosen = menu.exec(position)
        menu.deleteLater()
        if chosen == zoom:
            self.timeline.fit_range(*clip.bounds)
        elif chosen == rename:
            self.rename_section(index)
        elif chosen in merges:
            self.merge_sections([index, merges[chosen]], *clip.bounds)

    def reorder_sections(self, parent, first, last, dest, row):
        if not self.edit or self.tabs.currentIndex():
            return
        with self.changing():
            sections = self.edit.sections
            moved = sections[first : last + 1]
            del sections[first : last + 1]
            index = row - len(moved) if row > first else row
            sections[index:index] = moved
            self.edit.manual = True
            self.timeline.select_sections(index, range(index, index + len(moved)))
            self.set_selection(*sections[index].bounds)
            self.preview_mode = None
        # The item model must finish the drop before its items are rebuilt.
        QTimer.singleShot(0, self.update_edit)

    def delete_selected(self):
        if self.timeline.drag or not self.edit:
            return
        if self.timeline.selected_keys:
            self.crop_panel.remove(self.timeline.selected_keys.copy())
        elif not self.timeline.key_mode:
            self.cut_selection()
        else:
            self.statusBar().showMessage('Select a key or click the timeline to edit a range.', 3000)

    def cut_selection(self):
        if self.edit:
            with self.changing():
                self.edit.subtract(self.timeline.selection)
                self.timeline.active = -1
                self.preview_mode = None
                self.update_edit()

    def full_recording(self):
        if (
            self.edit
            and QMessageBox.question(
                self,
                'Reset edit',
                'Restore the full recording and discard all cuts?',
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            with self.changing():
                self.selection_changed(0, self.edit.duration)
                self.trim_selection()

    def restore_snapshot(self, source, destination):
        if not source or self.before is not None or self.timeline.drag:
            return
        if isinstance(source[-1], DraftStep):
            step = source.pop()
            destination.append(step)
            self.crop_panel.draft = step.before if source is self.history else step.after
            self.crop_panel.sync(self.cursor_time())
            self.set_busy_controls()
            return
        previous = self.snapshot()
        destination.append(previous)
        self.edit, selection, active, scope, selected, anchor, rows, section_anchor = source.pop()
        self.timeline.select_sections(active, rows, section_anchor)
        self.timeline.selected_keys = selected
        self.timeline.key_anchor = anchor
        self.timeline.key_mode = bool(selected) or bool(previous[4])
        self.preview_mode = None
        self.set_selection(*selection)
        self.update_edit()
        self.scope.setCurrentIndex(scope)
        self.refresh_adjustments()
        if anchor in selected and anchor in self.timeline.keys and previous[5] != anchor:
            self.jump_highlight(anchor[1])

    def undo(self):
        self.restore_snapshot(self.history, self.future)

    def redo(self):
        self.restore_snapshot(self.future, self.history)

    def sync_section_list(self):
        t = self.timeline
        if self.cuts_list.currentRow() != t.active:
            self.cuts_list.setCurrentRow(t.active)
        for i in range(self.cuts_list.count()):
            self.cuts_list.item(i).setSelected(i in t.selected_sections)

    def pick_section(self, index, rows=None, anchor=None):
        self.timeline.clear_key_selection()
        with self.changing():
            self.timeline.select_sections(index, rows, anchor)
            if index >= 0:
                self.set_selection(*self.timeline.sections[index])
            self.tabs.setCurrentIndex(0)
            self.sync_section_list()
            if self.scope.currentIndex() > 0:
                self.scope.setCurrentIndex(index + 1)
            self.timeline.update()

    def move_sections(self, moves):
        with self.changing():
            clips = self.edit.sections
            for index, bounds in moves.items():
                clips[index] = clips[index].piece(*bounds, move=True)
            selected = {clips[i].uid for i in moves}
            active = clips[self.timeline.active]
            anchor = clips[self.timeline.section_anchor]
            if not self.edit.manual:
                clips.sort(key=lambda s: s.start)
            rows = {i for i, clip in enumerate(clips) if clip.uid in selected}
            self.focus_section(clips.index(active), rows, clips.index(anchor))

    def move_section(self, index, a, b):
        with self.changing():
            clip = self.edit.sections[index]
            moving = abs((clip.end - clip.start) - (b - a)) < 1e-8
            moved = clip.piece(a, b, move=moving)
            self.edit.sections[index] = moved
            if moving and not self.edit.manual:
                self.edit.sections.sort(key=lambda section: section.start)
                index = self.edit.sections.index(moved)
            self.focus_section(index)

    def populate_sections(self):
        self.cuts_list.clear()
        if not self.edit:
            return
        excluded = self.tabs.currentIndex()
        sections = self.edit.excluded() if excluded else self.edit.kept()
        self.cuts_list.setSelectionMode(
            QAbstractItemView.SingleSelection if excluded else QAbstractItemView.ExtendedSelection
        )
        self.cuts_list.setDragDropMode(QListWidget.NoDragDrop if excluded else QListWidget.InternalMove)
        for i, (a, b) in enumerate(sections):
            item = QListWidgetItem(
                f'{timecode(a)}  →  {timecode(b)}'
                if b - a >= 1
                else f'{timecode(a, True)}   {(b - a) * 1000:.0f} ms'
            )
            if not excluded:
                clip = self.edit.sections[i]
                speed = f'   {clip.speed:g}×' if clip.speed != 1 else ''
                title = self.section_title(i)
                if clip.fps:
                    title += f'   {clip.output_fps(self.edit.fps or self.fps):g} fps'
                item.setText(title + '\n' + item.text() + speed)
            if not excluded and self.edit.sections[i].colors:
                item.setIcon(icon('settings', '#61dce7'))
            item.setData(Qt.UserRole, (a, b))
            item.setToolTip(f'{timecode(a, True)} — {timecode(b, True)}\nMiddle click to zoom')
            self.cuts_list.addItem(item)
        if not excluded:
            self.sync_section_list()
        self.section_actions()

    def section_actions(self):
        valid = self.cuts_list.currentRow() >= 0
        self.play_section.setEnabled(valid)
        self.change_section.setEnabled(valid)
        excluded = self.tabs.currentIndex()
        clip = (
            self.edit.sections[self.cuts_list.currentRow()]
            if valid
            and not excluded
            and self.edit
            and self.cuts_list.currentRow() < len(self.edit.sections)
            else None
        )
        self.clip_rate.setCurrentIndex(self.clip_rate.findData(clip.speed if clip else 1))
        self.clip_sound.setCurrentIndex(self.clip_sound.findData(clip.sound if clip else 'preserve'))
        project = (self.edit.fps if self.edit else None) or self.fps
        self.clip_fps.sync(clip.fps if clip else None, project)
        self.clip_fps.setToolTip(
            f'Limit preview and export for this section. Project uses {project:g} FPS. '
            'If the project rate drops below this limit, the lower rate applies.'
        )
        self.clip_fps_label.setVisible(not excluded)
        for box in self.clip_rate, self.clip_sound, self.clip_fps:
            box.setEnabled(bool(clip))
            box.setVisible(not excluded)
        self.play_section.setText('Play join' if excluded else 'Preview')
        self.change_section.setText('Restore' if excluded else 'Remove')

    def change_fps(self, value, *, section=False):
        if not self.edit:
            return
        target = self.edit
        if section:
            index = self.cuts_list.currentRow()
            if self.tabs.currentIndex() or not 0 <= index < len(self.edit.sections):
                return
            target = self.edit.sections[index]
        with self.changing():
            target.fps = value
            self.update_edit()

    def change_replay(self):
        index = self.cuts_list.currentRow()
        if self.edit and index >= 0 and not self.tabs.currentIndex():
            with self.changing():
                clip = self.edit.sections[index]
                self.temp_speed = None
                clip.speed = self.clip_rate.currentData()
                clip.sound = self.clip_sound.currentData()
                self.focus_section(index)

    def pick_list(self, item):
        a, b = item.data(Qt.UserRole)
        if not self.tabs.currentIndex():
            rows = {idx.row() for idx in self.cuts_list.selectedIndexes()}
            index = self.cuts_list.row(item)
            active = index if index in rows else min(rows, default=-1)
            anchor = self.timeline.section_anchor if self.timeline.section_anchor in rows else active
            self.pick_section(active, rows, anchor)
            if index not in rows:
                return
        else:
            self.timeline.active = -1
            self.selection_changed(a, b)
        self.jump(a)

    def change_list(self):
        item = self.cuts_list.currentItem()
        if item:
            with self.changing():
                self.selection_changed(*item.data(Qt.UserRole))
                if self.tabs.currentIndex():
                    self.add_selection()
                else:
                    self.cut_selection()

    def play_list(self):
        item = self.cuts_list.currentItem()
        if item:
            if self.tabs.currentIndex():
                self.preview_join()
            else:
                self.preview_ranges([item.data(Qt.UserRole)])

    def update_edit(self):
        if not self.edit:
            return
        kept = self.edit.kept()
        self.project_fps.setItemText(0, f'Source ({round(self.fps, 3):g})')
        self.project_fps.sync(self.edit.fps)
        self.sync_rate()
        self.timeline.sections = kept
        self.timeline.set_keys(self.edit.sections if self.edit.portrait else [])
        self.fit_sections.setEnabled(bool(kept))
        self.timeline.names = [self.section_title(i) for i in range(len(kept))]
        self.overview.update()
        self.timeline.update()
        self.tabs.setTabText(0, f'Kept  {len(kept)}')
        self.tabs.setTabText(1, f'Excluded  {len(self.edit.excluded())}')
        self.populate_sections()
        self.refresh_scope()
        duration = self.edit.output_duration
        self.output_summary.setText(f'{timecode(duration, duration < 1)} kept')
        self.save_timer.start()
        self.settings_changed()
        self.set_busy_controls()

    @property
    def preview_mode(self):
        return self._preview_mode

    @preview_mode.setter
    def preview_mode(self, value):
        if self._preview_mode is None and value is None:
            return
        self._preview_mode = value
        self.sync_rate()
        self.crop_panel.sync(self.cursor_time())

    def playback_clip(self, position=None):
        if not self.edit or self.reviewing_silence:
            return None
        if self.preview_mode:
            ranges, index = self.preview_mode
            return self.edit.at(ranges[index][0])
        return self.edit.at(self.cursor_time() if position is None else position)

    def temporary_speed(self):
        clip = self.playback_clip()
        rate = self.speed.currentData()
        self.temp_speed = rate if rate != (clip.speed if clip else 1) else None
        self.sync_rate(force=True)

    def commit_speed(self):
        clip = self.playback_clip()
        if clip and self.temp_speed is not None and clip.uid == self.rate_owner:
            with self.changing():
                clip.speed = self.temp_speed
                self.temp_speed = None
                self.update_edit()

    def sync_rate(self, position=None, *, force=False):
        clip = self.playback_clip(position)
        owner = clip.uid if clip else None
        if self.rate_owner != owner:
            self.temp_speed = None
            self.rate_owner = owner
        base = clip.speed if clip else 1
        if self.temp_speed == base:
            self.temp_speed = None
        rate = self.temp_speed or base
        sound = clip.sound if clip else 'preserve'
        state = (owner, rate, base, sound, self.volume.value())
        if not force and getattr(self, 'last_rate_state', None) == state:
            return
        self.last_rate_state = state
        with QSignalBlocker(self.speed):
            self.speed.setCurrentIndex(self.speed.findData(rate))
        self.apply_speed.setVisible(bool(clip and self.temp_speed))
        if clip and self.temp_speed:
            self.apply_speed.setToolTip(
                f'Apply {rate:g}× to {self.section_title(self.edit.sections.index(clip))}'
            )
        self.audio.setVolume(0 if sound == 'mute' else self.volume.value() / 100)
        if hasattr(self.player, 'setPitchCompensation'):
            self.player.setPitchCompensation(sound != 'pitch')
        self.player.setPlaybackRate(rate)

    def preview_ranges(self, ranges):
        if not self.playlist or not ranges:
            return
        self.seek_timer.stop()
        self.temp_speed = None
        self.preview_mode = (ranges, 0)
        self.set_source_position(ranges[0][0], True)

    def preview_selection(self):
        if self.edit:
            a, b = self.timeline.selection
            edges = sorted({a, b, *(t for s in self.edit.sections for t in s.bounds if a < t < b)})
            self.preview_ranges(list(itertools.pairwise(edges)))

    def preview_edit(self):
        if self.edit:
            self.preview_ranges(self.edit.kept())

    def preview_join(self, item=None):
        row = self.cuts_list.currentRow()
        if not self.edit or row < 0:
            return
        a, b = self.edit.excluded()[row]
        kept = sorted(self.edit.kept())
        ranges = []
        before = [(x, y) for x, y in kept if y <= a + 0.001]
        after = [(x, y) for x, y in kept if x >= b - 0.001]
        if before:
            ranges.append((max(before[-1][0], before[-1][1] - 2), before[-1][1]))
        if after:
            ranges.append((after[0][0], min(after[0][1], after[0][0] + 2)))
        self.preview_ranges(ranges)

    def change_inspector(self, index):
        self.encode_panel.setVisible(index == 0)
        self.adjust_panel.setVisible(index != 0)
        self.crop_panel.setVisible(index == 1)
        self.color_panel.setVisible(index == 2)
        self.crop_panel.sync(self.cursor_time())
        self.sidebar.verticalScrollBar().setValue(0)

    def refresh_scope(self):
        local = self.scope.currentIndex() > 0
        self.scope.blockSignals(True)
        self.scope.clear()
        self.scope.addItem('Entire recording')
        for index, (a, b) in enumerate(self.edit.kept(), 1):
            self.scope.addItem(self.section_title(index - 1), (a, b))
        self.scope.setCurrentIndex(self.timeline.active + 1 if local else 0)
        self.scope.blockSignals(False)
        self.refresh_adjustments()

    def select_scope(self, index):
        if index > 0:
            self.pick_section(index - 1)
            a, b = self.scope.currentData()
            if not a <= self.cursor_time() < b:
                self.jump(a)

    def refresh_adjustments(self):
        section = self.scope.currentData()
        local = self.edit.sections[self.scope.currentIndex() - 1].colors if self.edit and section else {}
        values = (self.edit.adjustments if self.edit else DEFAULTS) | local
        for key, w in self.adjustments.items():
            w.blockSignals(True)
            w.setValue(values[key])
            w.blockSignals(False)
            self.readouts[key].setText(f'{values[key]}%')
            self.readouts[key].setStyleSheet('color: #61dce7;' if key in local else '')
        self.reset_image.setText('Use global settings' if section else 'Reset global settings')
        self.reset_image.setEnabled(bool(local) if section else values != DEFAULTS)
        self.scope_note.setVisible(bool(section))
        changed = self.edit and (
            self.edit.adjustments != DEFAULTS or any(s.colors for s in self.edit.sections)
        )
        self.inspector.setTabText(2, 'Color •' if changed else 'Color')
        self.show_colors(self.cursor_time() if self.playlist else 0)

    def show_colors(self, position):
        self.crop_panel.sync(position)
        values = self.edit.colors_at(position) if self.edit else DEFAULTS
        colors = tuple(values[key] for key in CHANNELS)
        if colors != self.display_colors:
            self.display_colors = colors
            self.video.adjust(*colors)

    def apply_adjustments(self, key, value):
        if not self.edit:
            return
        with self.changing():
            section = self.scope.currentData()
            if section:
                local = self.edit.sections[self.scope.currentIndex() - 1].colors
                local[key] = value
            else:
                self.edit.adjustments[key] = value
            self.refresh_adjustments()
            if self.mode.currentIndex() == 0:
                self.estimate.setText(CRF_HINT)
            self.save_timer.start()

    def reset_adjustments(self):
        if not self.edit:
            return
        with self.changing():
            section = self.scope.currentData()
            if section:
                self.edit.sections[self.scope.currentIndex() - 1].colors.clear()
            else:
                self.edit.adjustments = DEFAULTS.copy()
            self.refresh_adjustments()
            if self.mode.currentIndex() == 0:
                self.estimate.setText(CRF_HINT)
            self.save_timer.start()

    def change_export_scope(self, selected):
        self.selection_only.setText('Selection only: on' if selected else 'Selection only: off')
        if self.edit:
            self.update_estimate(self.export_settings())

    def export_sections(self):
        if not self.edit:
            return []
        selection = self.timeline.selection if self.selection_only.isChecked() else None
        return self.edit.export_sections(selection)

    def update_output_info(self, settings=None):
        if not self.recording or not self.edit:
            self.export_info.clear()
            self.platform_checks.set_checks([])
            return
        settings = settings or self.export_settings()
        width, height = settings.dimensions(self.recording)
        duration = settings.duration
        if duration <= 0.01:
            self.platform_checks.set_checks([])
            self.export_info.setText(
                'No kept footage in the selection.'
                if self.selection_only.isChecked()
                else 'Keep some footage to export.'
            )
            return
        if not width or not height:
            self.platform_checks.set_checks([])
            self.export_info.setText(f'{timecode(duration, True)}   /   Unknown video size')
            return
        low, high = settings.fps_range(self.fps)
        rates = f'{low:g}' if low == high else f'{low:g}–{high:g}'
        self.export_info.setText(f'{width} × {height}   /   {rates} fps\n{timecode(duration, True)}')
        audio = self.audio_tracks.currentData() != -1
        self.platform_checks.set_checks(
            clip_checks(
                width,
                height,
                duration,
                high,
                min_fps=low,
                size_mb=settings.estimate_mb(duration, audio) if settings.bitrate_mbps else None,
                bitrate=settings.bitrate_mbps,
            )
        )

    def export_settings(self):
        values = self.edit.adjustments if self.edit else DEFAULTS
        return ExportSettings(
            height=self.resolution.currentData(),
            fps=self.edit.fps if self.edit else None,
            crf=self.quality.currentData(),
            bitrate_mbps=self.bitrate.value() if self.mode.currentIndex() == 1 else 0,
            limit_mb=self.limit.value() if self.mode.currentIndex() == 2 else 0,
            preset=self.preset.currentData(),
            aspect=self.video.canvas.aspect,
            portrait=bool(self.edit and self.edit.portrait),
            crop_aspect=self.edit.crop_aspect if self.edit else 9 / 16,
            layout=self.edit.layout if self.edit else Layout(),
            crop=self.edit.crop if self.edit else (0.5, 0.5, 1),
            sections=tuple(deepcopy(self.export_sections())),
            **{k.lower(): value for k, value in values.items()},
        )

    def apply_profile(self, index):
        profile = PROFILES.get(self.profile.itemText(index))
        if not profile:
            return
        height, crf, rate, preset = profile
        for w, value in [
            (self.resolution, height),
            (self.quality, crf),
            (self.mode, int(bool(rate))),
            (self.preset, preset),
        ]:
            w.blockSignals(True)
            w.setCurrentIndex(w.findData(value))
            w.blockSignals(False)
        if rate:
            self.bitrate.setValue(rate)
        self.settings_changed()

    def update_targets(self):
        self.upload_target.clear()
        self.upload_target.addItem('Custom', 0)
        choices = FLUXER if self.platform.currentIndex() else DISCORD
        for title, limit in choices.items():
            self.upload_target.addItem(title, limit)
        if hasattr(self, 'limit'):
            self.config['platform'] = self.platform.currentText()
            self.settings_changed()

    def settings_changed(self, *args):
        mode = self.mode.currentIndex()
        self.form.setRowVisible(self.quality, mode == 0)
        self.form.setRowVisible(self.bitrate_row, mode == 1)
        self.form.setRowVisible(self.limit, mode == 2)
        self.form.setRowVisible(self.platform, mode == 2)
        self.form.setRowVisible(self.upload_target, mode == 2)
        self.upload_target.setCurrentIndex(max(0, self.upload_target.findData(self.limit.value())))
        settings = self.export_settings()
        for title, (height, crf, mbps, preset) in PROFILES.items():
            if (
                not settings.limit_mb
                and settings.height == height
                and settings.preset == preset
                and settings.bitrate_mbps == mbps
                and (mode or settings.crf == crf)
            ):
                self.profile.setCurrentText(title)
                break
        else:
            self.profile.setCurrentText('Custom')
        self.update_estimate(settings)
        self.save_settings()

    def update_estimate(self, settings):
        plan = settings
        mode = self.mode.currentIndex()
        self.valid_budget = True
        if mode and self.edit:
            audio = self.audio_tracks.currentData() != -1
            duration = settings.duration
            try:
                plan = settings.budget(duration, audio, len(settings.sections))
                approx = plan.estimate_mb(duration, audio)
                if mode == 2:
                    sound = f' + {plan.audio_kbps} kb/s audio' if audio else ''
                    text = (
                        f'≈ {approx:,.2f} MB in two passes\n{plan.bitrate_mbps:.2f} Mb/s video{sound}.'
                    )
                else:
                    text = f'About {approx:,.2f} MB. Actual size varies with motion.'
            except MediaError as error:
                text = str(error)
                self.valid_budget = False
        elif mode == 2:
            text = 'Select footage to calculate a video bitrate for this limit.'
        elif mode == 1:
            text = 'Enter a video bitrate in Mb/s.'
        else:
            text = CRF_HINT
        self.update_output_info(plan)
        self.estimate.setText(text)
        self.estimate.setStyleSheet('' if self.valid_budget else 'color: #ffc66a;')
        self.set_busy_controls()

    def restore_settings(self):
        for obsolete in ('blender', 'right_select'):
            self.config.pop(obsolete, None)
        for name, widget in self.choices.items():
            widget.blockSignals(True)
            value = self.config.get(name, widget.currentIndex())
            if isinstance(value, int):
                widget.setCurrentIndex(max(0, min(widget.count() - 1, value)))
            widget.blockSignals(False)
        self.bitrate.blockSignals(True)
        self.bitrate.setValue(self.config.get('bitrate', 12))
        self.bitrate.blockSignals(False)
        self.limit.blockSignals(True)
        self.limit.setValue(self.config.get('limit_mb', 20))
        self.limit.blockSignals(False)
        default = Path(QStandardPaths.writableLocation(QStandardPaths.MoviesLocation))
        folder = self.config.get('output_folder', str(default if default.is_dir() else Path.home()))
        self.destination.setText(folder)
        self.settings_changed()

    def browse_output(self):
        path = QFileDialog.getExistingDirectory(self, 'Export folder', self.destination.text())
        if path:
            self.destination.setText(path)
            self.remember_folder()

    def remember_folder(self):
        folder = Path(self.destination.text()).expanduser()
        if self.destination.text() and folder.is_dir():
            self.config['output_folder'] = str(folder.absolute())
            self.save_settings()

    def default_name(self):
        if self.runner:
            return
        safe = ''.join(c if c.isalnum() or c in ' .-_' else '_' for c in self.recording.game).strip(' .')
        stem = f'{safe or self.recording.appid} - {self.recording.date:%Y-%m-%d %H-%M-%S}'
        folder = Path(self.destination.text()).expanduser()
        name = f'{stem}.mp4'
        n = 2
        while (folder / name).exists():
            name = f'{stem} ({n}).mp4'
            n += 1
        self.filename.setText(name)
        self.filename.setCursorPosition(0)

    def save_settings(self):
        self.config.update({name: w.currentIndex() for name, w in self.choices.items()})
        self.config.update(bitrate=self.bitrate.value(), limit_mb=self.limit.value(), folders=self.extra)
        self.write_json(self.config_path, self.config)

    def save_edit(self):
        if not self.recording or not self.edit:
            return
        self.write_json(
            self.edit_path(),
            dict(
                self.edit.to_dict(),
                fragments=self.stamp,
                view={
                    'selection': self.timeline.selection,
                    'position': max(0, min(self.edit.duration, self.timeline.position)),
                    'active': self.timeline.active,
                    'track': self.audio_tracks.currentData(),
                    'zoom': self.timeline.zoom,
                    'offset': self.timeline.offset,
                },
            ),
        )

    def write_json(self, path, data):
        try:
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(data, indent=2), encoding='utf-8')
            temp.replace(path)
        except OSError as error:
            self.statusBar().showMessage(f'Could not save settings: {error}')

    def set_busy_controls(self):
        ready = self.playlist is not None
        busy = self.runner is not None
        self.tour_button.setEnabled(not busy)
        self.settings_button.setEnabled(not busy)
        self.undo_button.setEnabled(bool(self.history))
        self.redo_button.setEnabled(bool(self.future))
        self.prev_marker.setEnabled(bool(self.highlights()))
        self.next_marker.setEnabled(bool(self.highlights()))
        self.source_button.setEnabled(bool(self.recording))
        self.terminal.setEnabled(bool(self.recording))
        self.selection_only.setEnabled(ready and not busy)
        can_export = (
            ready
            and not busy
            and self.valid_budget
            and self.edit is not None
            and sections_duration(self.export_sections()) > 0.01
        )
        self.export_button.setEnabled(can_export)
        self.quality_button.setEnabled(can_export)
        self.project_fps.setEnabled(ready and not busy)
        if not self.edit:
            self.project_fps.setItemText(0, 'Source')
            self.project_fps.sync(None)
        self.audio_tracks.setEnabled(ready and not busy)
        self.stretch.setEnabled(ready and not busy)
        self.aspect.setEnabled(ready and not busy)
        self.cancel_button.setVisible(busy)
        self.progress.setVisible(busy)
        self.stage_text.setVisible(busy)
        self.timing.setVisible(busy and self.task_duration > 0)
        self.total_text.setVisible(busy and self.multiple)
        self.total_bar.setVisible(busy and self.multiple)
        for w in self.destination, self.filename, self.browse_button:
            w.setEnabled(not busy)

    def report_progress(self, value):
        if isinstance(value, tuple):
            title, ratio, *written = value
            if written:
                self.written = written[0]
            self.stage_text.setText(f'{title}    {ratio:.0%}')
            self.progress.setValue(round(ratio * 1000))
        else:
            self.total_text.setText(f'Overall    {value:.0%}')
            self.total_bar.setValue(round(value * 1000))
            if self.task_duration:
                now = time.monotonic()
                if value == 0 and self.task_fraction > 0:
                    self.task_started = now
                    self.written = 0
                self.task_fraction = value
                elapsed = now - self.task_started
                eta = remaining_time(elapsed, value)
                digits = self.task_duration < 1
                self.timing.setText(
                    f'{timecode(self.written, digits)} / {timecode(self.task_duration, digits)} encoded\n{eta}'
                )

    def set_task_message(self, message):
        self.task_label.setText(message)
        self.task_label.setToolTip(message)
        self.task_label.setVisible(bool(message))

    def begin_task(self, text, multiple=False, duration=0):
        self.task_duration = duration
        self.task_started = time.monotonic()
        self.task_fraction = 0
        self.written = 0
        self.multiple = multiple
        self.task_generation = self.generation
        self.report_progress(('Preparing', 0))
        self.report_progress(0)
        self.runner = Runner()
        self.progress.setValue(0)
        self.set_task_message(text)
        self.set_busy_controls()
        return self.runner

    def end_task(self):
        self.runner = None
        if self.task_generation != self.generation:
            self.default_name()
        self.set_busy_controls()

    def cancel_task(self):
        if self.runner:
            self.runner.cancel()
            self.set_task_message('Cancelling…')

    def preview_quality(self):
        if not self.playlist or self.runner or not self.valid_budget:
            return
        self.player.pause()
        self.timeline.setFocus()
        playlist = self.playlist
        position = self.cursor_time()
        settings = self.export_settings()
        duration = settings.duration
        if duration <= 0.01:
            return
        if self.selection_only.isChecked() and not settings.at(position).clip:
            position = settings.sections[0].start
        settings = settings.budget(duration, playlist.has_audio, len(settings.sections))
        directory = Path(tempfile.mkdtemp(prefix='preview-', dir=self.temp.name))
        dialog = QualityDialog(self)
        runner = self.begin_task('Preparing preview…')

        def dismissed():
            if self.runner is runner:
                runner.cancel()
            else:
                shutil.rmtree(directory, ignore_errors=True)
                dialog.deleteLater()
            self.quality_button.setFocus()

        dialog.finished.connect(dismissed)
        dialog.showFullScreen()

        def encode(_):
            paths = quality_sample(runner, playlist, position, settings, directory)
            estimate = ''
            if not settings.bitrate_mbps and duration:
                sample = paths[2]
                metadata = ffprobe(['-show_entries', 'format=duration', str(sample)])
                seconds = float(metadata['format']['duration'])
                if seconds > 0:
                    mb = sample.stat().st_size * duration / seconds / 1e6
                    estimate = f'≈ {mb:,.2f} MB if this sample is typical'
            return paths, estimate

        def complete(result):
            self.end_task()
            if runner.cancelled.is_set():
                self.set_task_message('')
                dismissed()
                return
            paths, estimate = result
            self.set_task_message('')
            if estimate:
                self.estimate.setText(estimate + '. Use File size limit for a hard cap.')
            dialog.ready(*paths, estimate)

        def fail(message):
            self.end_task()
            self.set_task_message('')
            if dialog.isVisible():
                dialog.reject()
            else:
                dismissed()
            if message != 'Cancelled':
                self.show_error(message)

        self.start_job(encode, complete, fail)

    def confirm_replace(self, target):
        box = QMessageBox(self)
        box.setWindowTitle('Replace export?')
        box.setIcon(QMessageBox.Warning)
        box.setTextFormat(Qt.PlainText)
        box.setText(f'Replace “{target.name}”?')
        box.setInformativeText(
            f'A file with this name already exists in {target.parent}.\n\n'
            'The existing file will be replaced only after the new MP4 passes validation.'
        )
        replace = box.addButton('Replace', QMessageBox.DestructiveRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is replace

    def export(self):
        if not self.playlist or self.runner or not self.valid_budget or not self.edit.kept():
            return
        settings = self.export_settings()
        if settings.duration <= 0.01:
            return
        folder = Path(self.destination.text()).expanduser()
        if not self.destination.text() or not folder.is_dir():
            self.show_error('Choose an existing export folder.')
            return
        name = self.filename.text().strip()
        if name in ('', '.', '..') or Path(name).name != name or any(c in name for c in '<>:"/\\|?*'):
            self.show_error('Enter a filename without a path or special characters.')
            return
        if not name.lower().endswith('.mp4'):
            name += '.mp4'
        self.filename.setText(name)
        target = folder.absolute() / name
        try:
            version = export_file_version(target)
        except (MediaError, OSError) as error:
            self.show_error(str(error))
            return
        if version is not None and not self.confirm_replace(target):
            return
        self.remember_folder()
        self.player.pause()
        runner = self.begin_task(
            'Exporting kept sections…',
            self.mode.currentIndex() == 2 or len(settings.sections) > 1,
            settings.duration,
        )
        playlist = self.playlist
        ranges = [s.bounds for s in settings.sections]

        def complete(result):
            self.end_task()
            if self.filename.text() == result.name and self.destination.text() == str(result.parent):
                self.default_name()
            self.set_task_message(f'Saved {result.name} ({result.stat().st_size / 1e6:,.2f} MB)')
            self.statusBar().showMessage('Export complete: ' + str(result))
            dialog = ShareDialog(self, result)
            dialog.exec()
            dialog.deleteLater()

        def fail(message):
            self.end_task()
            self.set_task_message(message)
            self.show_error(message) if message != 'Cancelled' else None

        def render(progress):
            runner.stage = lambda title, value: progress((title, value, runner.written))
            return export_video(
                runner, playlist, ranges, target, settings, progress, replace_version=version
            )

        self.start_job(render, complete, fail, self.report_progress)

    def open_source(self):
        if self.recording and not open_folder(self.recording.manifest.parent):
            self.show_error('Could not launch the file manager.')

    def open_in_terminal(self):
        if self.recording and not open_terminal(self.recording.manifest.parent):
            self.show_error('Could not launch a terminal.')

    def show_error(self, message):
        QMessageBox.warning(self, 'Steam Recording Studio', message)

    def open_settings(self):
        dialog = SettingsDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def help(self):
        if self.shortcut_dialog is None:
            self.shortcut_dialog = ShortcutDialog(self.bindings, getattr(self, 'scan_errors', []), self)
            self.shortcut_dialog.finished.connect(self.close_shortcuts)
        if self.shortcut_dialog.isMinimized():
            self.shortcut_dialog.showNormal()
        self.shortcut_dialog.show()
        self.shortcut_dialog.raise_()
        self.shortcut_dialog.activateWindow()
        self.shortcut_dialog.search.setFocus()

    def close_shortcuts(self):
        self.shortcut_dialog.deleteLater()
        self.shortcut_dialog = None

    def closeEvent(self, event):
        self.analysis.set()
        self.hide_frame()
        self.save_timer.stop()
        self.save_edit()
        self.save_settings()
        self.marker_timer.stop()
        self.watchdog.stop()
        self.generation += 1
        self.reset_player()
        if self.runner:
            self.runner.cancel()
        if not self.pool.waitForDone(5000):
            event.ignore()
            QTimer.singleShot(500, self.close)
            return
        if self.shortcut_dialog:
            self.shortcut_dialog.close()
        self.temp.cleanup()
        event.accept()
