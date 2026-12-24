"""Exercise the full GUI on generated footage in a temporary library."""

import json
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QModelIndex, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QCursor, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QLabel, QMessageBox, QPushButton

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steam_saver.easing import MotionMenu
from steam_saver.edit import Layout
from steam_saver.media import prepare_playback_window
from steam_saver.share import ShareDialog
from steam_saver.shortcuts import ShortcutDialog
from steam_saver.silence import SilenceDialog
from steam_saver.timeline import DRAFT, OUTPUT
from steam_saver.ui import STYLE, MainWindow
from steam_saver.viewer import QualityDialog
from steam_saver.widgets import ActionButton


def generate(root):
    folder = root / 'video' / 'bg_123_20260101_120000'
    folder.mkdir(parents=True)
    subprocess.run(
        [
            'ffmpeg',
            '-v',
            'error',
            '-f',
            'lavfi',
            '-i',
            'testsrc2=s=320x180:r=20:d=130',
            '-f',
            'lavfi',
            '-i',
            'anullsrc=r=48000:cl=stereo:d=130',
            # Compensate for AAC priming so video frame zero remains at t=0.
            '-af',
            'asetpts=PTS+1024',
            '-c:a',
            'aac',
            '-c:v',
            'libx264',
            '-preset',
            'ultrafast',
            '-g',
            '20',
            '-sc_threshold',
            '0',
            '-pix_fmt',
            'yuv420p',
            '-threads',
            '2',
            '-f',
            'dash',
            '-seg_duration',
            '1',
            '-use_timeline',
            '0',
            '-use_template',
            '1',
            'session.mpd',
        ],
        check=True,
        cwd=folder,
    )


def exercise(window):
    timeline = window.timeline
    tour = window.tour
    yield lambda: tour.isVisible()
    tour.next.click()
    assert tour.index == 1
    tour.back.click()
    assert tour.index == 0
    QTest.keyClick(tour, Qt.Key_Escape)
    assert not tour.isVisible() and json.loads(window.config_path.read_text())['tour_seen']
    window.tour_button.click()
    for i in range(len(tour.steps)):
        assert tour.isVisible() and tour.index == i and tour.spot.isValid()
        assert not tour.panel.geometry().intersects(tour.spot), i
        tour.next.click()
    assert not tour.isVisible() and not window.video.touring
    yield lambda: window.current_window and not window.loading_source
    assert window.playlist.has_audio and window.player.hasAudio()
    assert window.retried_open
    timeline.setFocus()
    original = window.mute.icon().cacheKey()
    assert window.audio.isMuted() and window.mute.isChecked()
    QTest.keyClick(timeline, Qt.Key_M)
    assert not window.audio.isMuted() and not window.mute.isChecked()
    assert window.mute.icon().cacheKey() != original and 'Mute' in window.mute.toolTip()
    window.mute.click()
    assert window.audio.isMuted() and window.mute.isChecked()
    assert 'Unmute' in window.mute.toolTip()
    checks = window.platform_checks
    checks.click()
    assert checks.card.isVisible()
    for control in window.findChildren(QPushButton):
        if control.text() and not control.icon().isNull():
            assert isinstance(control, ActionButton), control.text()
            assert control.text() == control.text().strip()
    QTest.mouseMove(checks.rows[0])
    yield lambda: 'vertical' in checks.detail.text()
    checks.hide_card()
    # Slow all 130 seconds past both duration limits, then export a short range.
    section = window.edit.sections[0]
    section.speed = 0.5
    window.update_edit()
    assert len(checks.checks[0].warnings) == 2  # landscape and too long
    before = timeline.selection
    window.set_selection(10, 30)
    window.selection_only.click()
    assert window.export_settings().duration == 40
    assert len(checks.checks[0].warnings) == 1
    window.selection_only.click()
    assert len(checks.checks[0].warnings) == 2
    section.speed = 1
    window.set_selection(*before)
    window.update_edit()
    footer = window.export_footer.geometry()
    for tab in (1, 2, 0):
        window.inspector.setCurrentIndex(tab)
        yield lambda: window.export_footer.isVisible()
        assert window.export_footer.geometry() == footer
        assert window.selection_only.y() > window.quality_button.y()
    assert not window.stretch.isChecked()
    window.aspect.setCurrentText('4:3')
    window.aspect.activated.emit(window.aspect.currentIndex())
    assert window.stretch.isChecked() and window.export_settings().aspect == 4 / 3
    assert window.video.canvas.source().width() == 240
    assert json.loads(window.config_path.read_text())['game_aspects']['123']['ratio'] == '4:3'
    window.recording.appid = '456'
    window.load_aspect()
    assert not window.stretch.isChecked()
    window.recording.appid = '123'
    window.load_aspect()
    assert window.stretch.isChecked() and window.video.canvas.aspect == 4 / 3
    window.stretch.click()
    assert not window.export_settings().aspect
    marker_dir = window.recording.manifest.parent.parent.parent / 'timelines'
    marker_dir.mkdir(exist_ok=True)
    file = marker_dir / 'timeline_123_1.json'
    file.write_text(
        json.dumps(
            {
                'daterecorded': window.recording.date.timestamp(),
                'entries': [{'type': 'usermarker', 'time': 1500}],
            }
        )
    )
    window.refresh_markers()
    yield lambda: not window.marker_job
    assert timeline.markers == [(1.5, 'Marker', 'Marker')] and window.next_marker.isEnabled()
    file.unlink()
    window.refresh_markers()
    yield lambda: not window.marker_job
    assert timeline.markers == []
    # Exercise renderer teardown during consecutive seeks, including the first
    # paused frame. The outer process timeout also catches a blocked GUI thread.
    for i in range(24):
        window.set_source_position((i % 5) * 0.25, False)
    window.set_source_position(0, False)
    yield lambda: not window.player.isPlaying() and window.source_position() < 0.065
    assert not window.undo_button.isEnabled() and not window.redo_button.isEnabled()
    states = []
    window.player.playbackStateChanged.connect(states.append)
    timeline.markers = [(5.0, 'Marker', 'Test'), (125.25, 'Screenshot', 'Still')]
    window.highlight(1)
    yield lambda: not window.switching and abs(window.source_position() - 5) < 0.065
    assert len(window.highlights()) == 1
    window.screenshots.setChecked(True)
    window.highlight(1)
    yield lambda: not window.switching and abs(window.source_position() - 125.25) < 0.065
    window.highlight(-1)
    yield lambda: not window.switching and abs(window.source_position() - 5) < 0.065
    assert window.player.PlaybackState.PlayingState not in states

    def check_overlay():
        rect = window.video.fullscreen_button.geometry()
        assert window.video.rect().right() - rect.right() == 12
        assert window.video.rect().bottom() - rect.bottom() == 12

    QTest.mouseMove(window.video.native, QPoint(40, 40))
    yield lambda: window.video.fullscreen_button.isVisible()
    check_overlay()
    window.video.fullscreen_button.click()
    yield lambda: window.isFullScreen()
    assert window.pages.currentWidget() is window.video
    check_overlay()
    rail = window.video.rail

    def check_rail():
        assert rail.isVisible() and window.video.hide_timer.interval() == 2000
        # A visible child behind the video cannot receive real mouse events.
        center = rail.mapTo(window.video, rail.rect().center())
        assert window.video.childAt(center) is rail

    check_rail()
    QTest.mouseClick(rail, Qt.LeftButton, pos=QPoint(12 + round(rail.track_width() / 5), 16))
    yield lambda: abs(window.source_position() - 26) < 0.3
    assert not window.player.isPlaying()
    mark = QPoint(12 + round(rail.track_width() * 5 / timeline.duration), rail.height() // 2 - 12)
    assert rail.marker_at(mark)[1] == 'Marker'
    QTest.mouseClick(rail, Qt.LeftButton, pos=mark)
    yield lambda: abs(window.source_position() - 5) < 0.065
    assert not window.player.isPlaying()
    yield lambda: not rail.isVisible()
    QTest.mouseMove(window.video.canvas, QPoint(68, 64))
    yield lambda: rail.isVisible()
    check_rail()
    QTest.keyClick(window, Qt.Key_Escape)
    yield lambda: not window.isFullScreen()
    assert window.video_layout.indexOf(window.video) >= 0
    QTest.keyClick(window, Qt.Key_F)
    yield lambda: window.isFullScreen()
    check_rail()
    QTest.keyClick(window, Qt.Key_F11)
    yield lambda: not window.isFullScreen()
    QTest.keyClick(window, Qt.Key_F11)
    yield lambda: window.isFullScreen()
    check_rail()
    window.video.fullscreen_button.click()
    assert not window.isFullScreen()
    QTest.mouseMove(window.timeline, QPoint(50, 45))
    yield lambda: not window.video.fullscreen_button.isVisible()
    assert window.video.videoSink().videoFrame().isValid()
    window.set_source_position(30.25, False)
    yield lambda: abs(window.source_position() - 30.25) < 0.065
    window.selection_changed(25, 40)
    window.trim_selection()
    window.selection_changed(31, 34)
    window.cut_selection()
    assert window.edit.kept() == [(25, 31), (34, 40)]
    timeline.setFocus()
    for key, edge in [(Qt.Key_Right, 31), (Qt.Key_Right, 34), (Qt.Key_Left, 31)]:
        QTest.keyClick(timeline, key, Qt.ControlModifier)
        assert window.cursor_time() == edge and not window.player.isPlaying()
    window.selection_only.click()
    assert not window.platform_checks.isVisible()
    assert not window.export_button.isEnabled() and 'No kept footage' in window.export_info.text()
    window.set_selection(30, 36)
    assert window.platform_checks.isVisible()
    assert window.export_button.isEnabled() and window.export_settings().duration == 3
    window.set_selection(31, 34)
    window.selection_only.click()
    assert window.export_settings().duration == 12
    items = window.cuts_list
    QTest.mouseClick(items.viewport(), Qt.MiddleButton, pos=items.visualItemRect(items.item(1)).center())
    assert 6 < timeline.span < 7 and timeline.offset < 34 and 40 < timeline.offset + timeline.span
    timeline.fit_range(0, timeline.duration)
    window.undo()
    assert window.edit.kept() == [(25, 40)] and window.redo_button.isEnabled()
    window.redo()
    assert window.edit.kept() == [(25, 31), (34, 40)]
    window.selection_changed(32, 33)
    window.add_selection()
    assert len(window.edit.kept()) == 3
    window.pick_section(1)
    project, cap = window.project_fps, window.clip_fps
    history = len(window.history)
    project.setFocus()
    project.lineEdit().selectAll()
    QTest.keyClicks(project, '59.94')
    QTest.keyClick(project, Qt.Key_Return)
    assert window.edit.fps == 59.94 and len(window.history) == history + 1
    QTest.keyClick(project, Qt.Key_Z, Qt.ControlModifier)
    assert window.edit.fps is None and project.currentText().startswith('Source')
    QTest.keyClick(project, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert window.edit.fps == 59.94 and project.currentText() == '59.94'
    assert 'exceeds 40 fps' in checks.checks[-1].warnings[0]
    cap.setCurrentIndex(cap.findData(24.0))
    cap.activated.emit(cap.currentIndex())
    assert window.export_settings().fps_range(20) == (24, 59.94)
    assert len(window.history) == history + 2
    window.selection_only.click()
    assert window.export_settings().fps_range(20) == (24, 24)
    assert not checks.checks[-1].warnings
    assert any('24 fps' in text for text in checks.checks[2].warnings)
    timeline.setFocus()
    QTest.keyClick(timeline, Qt.Key_Z, Qt.ControlModifier)
    assert cap.value is None and window.edit.fps == 59.94
    assert checks.checks[-1].warnings
    window.redo()
    assert cap.value == 24 and not checks.checks[-1].warnings
    window.undo()
    window.undo()
    assert window.edit.fps is None and project.currentText().startswith('Source')
    window.selection_only.click()
    box = window.clip_rate
    QApplication.sendEvent(
        box,
        QWheelEvent(
            QPointF(),
            QPointF(),
            QPoint(),
            QPoint(0, 120),
            Qt.NoButton,
            Qt.NoModifier,
            Qt.ScrollUpdate,
            False,
        ),
    )
    assert window.edit.sections[1].speed == 1.25
    window.undo()
    assert window.edit.sections[1].speed == 1
    window.clip_rate.setCurrentIndex(window.clip_rate.findData(0.5))
    window.clip_sound.setCurrentIndex(2)
    window.change_replay()
    assert window.export_settings().at(32).speed == 0.5
    window.preview_mode = (window.edit.kept(), 1)
    assert window.audio.volume() == 0 and window.player.playbackRate() == 0.5
    window.preview_mode = None
    window.set_source_position(32.3, False)
    yield lambda: abs(window.source_position() - 32.3) < 0.07
    assert window.player.playbackRate() == 0.5 and window.speed.currentData() == 0.5
    # The source runs at 20 fps, half speed delivers 10 frames/sec.
    # A 4 fps cap must hold frames without changing the half-speed clock.
    window.change_fps(8)
    window.change_fps(4, section=True)
    presented = []
    window.video.framePresented.connect(presented.append)
    window.player.play()
    yield lambda: window.source_position() >= 32.8
    assert window.player.playbackRate() == 0.5
    assert window.video.cadence == (32, 4, 0.5)
    assert 2 <= len(presented) <= 6, presented
    assert window.audio.volume() == 0
    window.video.framePresented.disconnect(presented.append)
    yield lambda: window.source_position() >= 33.25
    assert window.video.cadence == (0, 8, 1)
    assert window.player.playbackRate() == 1
    window.player.pause()
    assert window.video.cadence is None
    window.undo()
    window.undo()
    window.set_source_position(32.3, False)
    yield lambda: abs(window.source_position() - 32.3) < 0.07
    window.speed.step(1)
    assert window.apply_speed.isVisible() and window.edit.at(32).speed == 0.5
    window.apply_speed.click()
    assert window.edit.at(32).speed == 0.75 and not window.apply_speed.isVisible()
    window.undo()
    assert window.player.playbackRate() == 0.5
    window.speed.step(1)
    window.set_source_position(34.5, False)
    yield lambda: abs(window.source_position() - 34.5) < 0.07
    assert window.player.playbackRate() == 1 and not window.apply_speed.isVisible()
    window.undo()
    window.save_edit()
    assert window.edit_path().is_file()
    window.set_source_position(59.4, True)
    yield lambda: window.current_window.block == 1 and not window.loading_source
    # Qt can report the preceding frame until the playback clock advances.
    assert window.pending_position >= 60
    assert window.source_position() >= 60 - timeline.frame - 0.002, window.source_position()
    yield lambda: window.source_position() >= 60
    window.last_frame -= 10
    window.check_playback()
    assert window.recoveries == 1 and window.player.isPlaying()
    window.last_frame -= 10
    window.check_playback()
    assert window.loading_source and window.video.holding
    yield lambda: not window.switching and window.player.isPlaying()
    assert window.source_position() >= 59.9 and not window.video.holding, (
        window.pending_position,
        window.source_position(),
        window.video.holding,
    )
    window.set_source_position(125.25, False)
    yield lambda: window.current_window.block == 2 and not window.loading_source
    assert abs(window.source_position() - 125.25) < 0.1
    assert len(window.windows) <= 3
    window.mode.setCurrentIndex(1)
    yield lambda: window.bitrate.isVisible()
    assert window.bitrate.lineEdit().width() > 60 and not window.quality.isVisible()
    window.apply_profile(4)
    assert window.export_settings().bitrate_mbps == 0.15
    assert window.export_settings().height == 240
    window.destination.setText(str(window.state_dir))
    window.remember_folder()
    assert json.loads(window.config_path.read_text())['output_folder'] == str(window.state_dir)
    assert window.filename.text().endswith('.mp4')
    window.adjustments['Brightness'].setValue(10)
    window.video.canvas.set_zoom(2)
    QTest.mouseClick(window.video.canvas, Qt.RightButton)
    assert window.video.canvas.zoom == 1
    window.video.canvas.set_zoom(2)
    assert not window.video.canvas.image.isNull()
    window.selection_changed(10, 15)
    timeline.setFocus()
    QTest.keyClick(timeline, Qt.Key_I)
    assert abs(timeline.selection[0] - 125.25) < 0.1, (
        timeline.selection,
        window.isActiveWindow(),
        window.cursor_time(),
    )
    assert timeline.selection[1] == timeline.duration
    window.selection_changed(10, 45)
    for shortcut, expected in [
        (Qt.Key_I, (0, 45)),
        (Qt.Key_O, (10, timeline.duration)),
        (Qt.Key_A, (0, timeline.duration)),
    ]:
        QTest.keyClick(timeline, shortcut, Qt.ControlModifier)
        assert timeline.selection == expected
        window.undo()
        assert timeline.selection == (10, 45)
    window.in_time.setFocus()
    QTest.keyClick(window.in_time, Qt.Key_A, Qt.ControlModifier)
    assert window.in_time.selectedText() == window.in_time.text()
    assert timeline.selection == (10, 45)
    timeline.setFocus()
    QTest.keyClick(timeline, Qt.Key_K)
    assert window.player.isPlaying()
    QTest.keyClick(timeline, Qt.Key_K)
    assert not window.player.isPlaying()
    QTest.keyClick(timeline, Qt.Key_K, Qt.ControlModifier)
    assert window.edit.kept() == [(10, 45)]
    window.scope.setCurrentIndex(1)
    window.adjustments['Gamma'].setValue(115)
    assert window.edit.colors_at(20)['Gamma'] == 115
    assert window.edit.colors_at(85)['Gamma'] == 100
    assert window.export_settings().at(20).brightness == 10

    def at_time(seconds):
        return QPoint(round(timeline.x(seconds)), OUTPUT + 8)

    window.pick_section(0)
    timeline.set_zoom(1)
    count = len(window.history)
    QTest.keyClick(timeline, Qt.Key_D, Qt.ControlModifier)
    assert timeline.copy_bounds == (45, 80) and window.edit.kept() == [(10, 45)]
    QTest.mouseMove(timeline, at_time(4))
    assert timeline.copy_bounds == (0, 10)
    QTest.mouseClick(timeline, Qt.RightButton, pos=at_time(4))
    assert timeline.copy_bounds is None and len(window.history) == count
    QTest.keyClick(timeline, Qt.Key_D, Qt.ControlModifier)
    QTest.keyClick(timeline, Qt.Key_Escape)
    assert timeline.copy_bounds is None
    QTest.keyClick(timeline, Qt.Key_D, Qt.ControlModifier)
    QTest.mouseMove(timeline, at_time(60))
    ghost = timeline.copy_bounds
    assert abs(ghost[0] - 60) < 0.3 and ghost[1] - ghost[0] == 35
    QTest.mouseClick(timeline, Qt.LeftButton, pos=at_time(60))
    assert window.edit.kept() == [(10, 45), ghost] and timeline.active == 1
    assert window.edit.sections[1].colors == {'Gamma': 115}
    original = window.edit.kept()
    QTest.mouseClick(timeline, Qt.LeftButton, Qt.ShiftModifier, at_time(20))
    assert timeline.selected_sections == {0, 1}
    assert len(window.cuts_list.selectedItems()) == 2
    QTest.mousePress(timeline, Qt.LeftButton, pos=at_time(20))
    QTest.mouseMove(timeline, at_time(27))
    QTest.mouseRelease(timeline, Qt.LeftButton, pos=at_time(27))
    shifts = [s.start - old[0] for s, old in zip(window.edit.sections, original)]
    assert abs(shifts[0] - 7) < 0.3 and abs(shifts[0] - shifts[1]) < 1e-8
    window.undo()
    assert window.edit.kept() == original and timeline.selected_sections == {0, 1}
    QTest.keyClick(timeline, Qt.Key_X, Qt.ControlModifier)
    assert window.edit.kept() == []
    QCursor.setPos(timeline.mapToGlobal(at_time(20)))
    QTest.keyClick(timeline, Qt.Key_V, Qt.ControlModifier)
    assert len(window.edit.sections) == 2 and timeline.selected_sections == {0, 1}
    assert abs(window.edit.sections[0].start - 20) < 0.3
    window.undo()
    window.undo()
    assert window.edit.kept() == original and timeline.selected_sections == {0, 1}
    window.undo()  # Shift-click changed the active selection.
    assert window.edit.kept() == original and timeline.selected_sections == {1}
    window.undo()
    assert window.edit.kept() == [(10, 45)] and timeline.active == 0
    QTest.keyClick(timeline, Qt.Key_C, Qt.ControlModifier)
    QCursor.setPos(timeline.mapToGlobal(at_time(4)))
    QTest.keyClick(timeline, Qt.Key_V, Qt.ControlModifier)
    assert window.edit.kept() == [(0, 10), (10, 45)] and timeline.copy_bounds is None
    QTest.mousePress(timeline, Qt.LeftButton, pos=at_time(4))
    QTest.mouseMove(timeline, at_time(65))
    QTest.mouseRelease(timeline, Qt.LeftButton, pos=at_time(65))
    assert timeline.active == 1 and window.edit.sections[1].start > 45
    window.undo()
    window.undo()
    assert window.edit.kept() == [(10, 45)]
    for lane in [DRAFT, OUTPUT]:
        start = QPoint(round(timeline.x(20)), lane + 10)
        before = len(window.history)
        QTest.mousePress(timeline, Qt.LeftButton, Qt.NoModifier, start)
        for dx in (10, 30, 40):
            QTest.mouseMove(timeline, start + QPoint(dx, 0))
        QTest.mouseRelease(timeline, Qt.LeftButton, Qt.NoModifier, start + QPoint(40, 0))
        assert len(window.history) == before + 1
        moved = timeline.selection
        assert moved[0] > 10
        assert window.edit.colors_at(moved[1] - 0.1)['Gamma'] == (115 if lane == OUTPUT else 100)
        window.undo()
        assert timeline.selection == (10, 45)
        window.redo()
        assert timeline.selection == moved
        window.undo()
    window.selection_changed(20, 35)
    assert not window.redo_button.isEnabled()
    grip = QPoint(round(timeline.x(20)) - 6, DRAFT + 10)
    QTest.mousePress(timeline, Qt.LeftButton, Qt.NoModifier, grip)
    assert window.thumb.isVisible()
    yield lambda: not window.frame_job
    assert not window.thumb.pixmap().isNull()
    QTest.mouseRelease(timeline, Qt.LeftButton, Qt.NoModifier, grip)
    assert not window.thumb.isVisible()
    window.save_edit()
    saved = json.loads(window.edit_path().read_text())
    assert saved['adjustments']['Brightness'] == 10 and saved['sections'][0]['colors'] == {'Gamma': 115}
    window.help()
    dialog = window.shortcut_dialog
    assert isinstance(dialog, ShortcutDialog) and not dialog.isModal()
    window.help()
    assert window.shortcut_dialog is dialog
    window.activateWindow()
    yield lambda: window.isActiveWindow()
    assert dialog.isVisible() and not QApplication.activeModalWidget()
    timeline.setFocus()
    QTest.keyClick(timeline, Qt.Key_F1)
    assert window.shortcut_dialog is dialog
    dialog.search.setText('play or pause')
    assert not dialog.rows['Playback'][0].isHidden() and dialog.rows['Editing'][0].isHidden()
    assert 'Blender' not in dialog.rows
    dialog.close()
    window.activateWindow()
    yield lambda: window.isActiveWindow()
    timeline.setFocus()
    QTest.keyClick(timeline, Qt.Key_G)
    QTest.keyClick(timeline, Qt.Key_S)
    assert timeline.drag is None
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
        window.full_recording()
    assert window.edit.kept() == [(10, 45)]
    with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
        window.full_recording()
    assert window.edit.kept() == [(0, timeline.duration)]
    window.undo()
    assert window.edit.kept() == [(10, 45)]
    window.mode.setCurrentIndex(2)
    window.limit.setValue(0.1)
    assert not window.export_button.isEnabled()
    window.platform.setCurrentIndex(1)
    window.upload_target.activated.emit(1)
    assert window.limit.value() == 25 and window.upload_target.currentText().startswith('Free')
    window.platform.setCurrentIndex(0)
    assert window.upload_target.currentText().startswith('Legacy')
    window.limit.setValue(1)
    window.limit.stepDown()
    assert window.limit.value() == 0.9
    window.limit.stepUp()
    assert window.limit.value() == 1
    window.begin_task('Test', True, 100)
    window.task_started -= 10
    window.report_progress(('Pass 2', 0.7, 70))
    window.report_progress(0.85)
    assert '00:01:10 / 00:01:40' in window.timing.text() and 'left' in window.timing.text()
    assert window.total_bar.isVisible() and window.total_bar.value() == 850
    assert not window.progress.isTextVisible() and '70%' in window.stage_text.text()
    assert all(not w.isEnabled() for w in [window.destination, window.browse_button, window.filename])
    window.cancel_task()
    window.end_task()
    assert window.filename.isEnabled()
    window.limit.setValue(20)
    assert window.export_button.isEnabled()
    window.set_source_position(20, False)
    yield lambda: not window.switching
    window.inspector.setCurrentIndex(1)
    window.scope.setCurrentIndex(0)
    crop = window.crop_panel
    crop.enabled.click()
    assert window.edit.portrait and window.video.canvas.edit_crop
    assert crop.key.icon().pixmap(16, 16).toImage().pixelColor(8, 8).name() == '#ffdb42'
    canvas = window.video.canvas
    with patch.object(QInputDialog, 'getText', return_value=('7:5', True)):
        crop.choose_ratio(crop.custom_index)
    assert window.export_settings().crop_aspect == 7 / 5 and '7:5' in crop.ratio.currentText()
    crop.choose_ratio(crop.ratio.findText('1:1'))
    assert window.export_settings().crop_aspect == 1 and not window.platform_checks.checks[0].warnings
    crop.choose_ratio(crop.ratio.findText('Freehand'))
    assert canvas.free_crop
    crop.set_frame(0.5, 0.5, 1, 1.5)
    assert 'square or vertical' in window.platform_checks.checks[0].warnings[0]
    window.undo()
    assert window.export_settings().crop_aspect == 1
    crop.choose_ratio(0)
    assert not canvas.free_crop
    crop.apply_layout(Layout('stack', share=0.5))
    assert canvas.composition.mode == 'stack'
    assert abs(canvas.crop_rect().width() / canvas.crop_rect().height() - 9 / 8) < 0.001
    window.scope.setCurrentIndex(1)
    crop.apply_layout(Layout('overlay'))
    assert crop.inherit.isVisible() and window.export_settings().at(20).composition.mode == 'overlay'
    window.undo()
    assert window.edit.sections[0].layout is None and canvas.composition.mode == 'stack'
    window.redo()
    assert canvas.composition.mode == 'overlay'
    window.undo()
    window.undo()
    assert canvas.composition.mode == 'single'
    window.scope.setCurrentIndex(0)
    crop.apply_layout(Layout('combined', share=0.4))
    with patch.object(QInputDialog, 'getText', return_value=('Face camera', True)):
        crop.populate_save_menu()
        for action in crop.save_menu.actions():
            action.trigger()
    saved = json.loads(window.config_path.read_text())['crop_presets']
    assert saved['123']['Face camera'] == saved['*']['Face camera']
    window.undo()
    window.recording.appid = '456'
    crop.populate_presets()
    assert sum(a.text() == 'Face camera' for a in crop.preset_menu.actions()) == 1
    window.recording.appid = '123'
    crop.populate_presets()
    assert sum(a.text() == 'Face camera' for a in crop.preset_menu.actions()) == 2
    next(a for a in crop.preset_menu.actions() if a.text() == 'Face camera').trigger()
    assert canvas.composition.mode == 'combined' and canvas.composition.share == 0.4
    window.undo()
    assert canvas.composition.mode == 'single'
    crop.editing.setChecked(True)
    for point, delta in [
        (canvas.crop_rect().center(), QPoint(30, 0)),
        (canvas.crop_rect().bottomRight(), QPoint(-20, -40)),
    ]:
        original = window.edit.crop
        count = len(window.history)
        QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, point.toPoint())
        QTest.mouseMove(canvas, point.toPoint() + delta / 2)
        QTest.mouseMove(canvas, point.toPoint() + delta)
        if any(canvas.crop_handle):
            normal = window.edit.crop
            QTest.keyPress(window, Qt.Key_Alt)
            assert window.edit.crop != normal
            QTest.keyRelease(window, Qt.Key_Alt)
            assert window.edit.crop == normal
        QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, point.toPoint() + delta)
        changed = window.edit.crop
        assert changed != original and len(window.history) == count + 1
        window.undo()
        assert canvas.crop == original
        window.redo()
        assert canvas.crop == changed
        window.undo()
    crop.toggle_key()
    assert len(window.edit.sections[0].keys) == 1
    window.step(1)
    yield lambda: not window.seek_timer.isActive() and window.source_position() > 20.04
    assert abs(timeline.position - 20.05) < 1e-6
    window.step(-1)
    yield lambda: not window.seek_timer.isActive()
    assert timeline.position == timeline.keys[0][1] == window.cursor_time()
    assert timeline.selected_keys == {timeline.keys[0]}
    window.step(1)
    yield lambda: not window.seek_timer.isActive()
    assert not timeline.selected_keys
    crop.center()
    crop.key.click()
    assert abs(window.edit.sections[0].keys[1][0] - window.edit.sections[0].keys[0][0] - 0.05) < 0.001
    crop.delete_key()
    window.scope.setCurrentIndex(1)
    window.jump_highlight(22)
    yield lambda: abs(window.source_position() - 22) < 0.06
    crop.zoom.setValue(170)
    assert len(window.edit.sections[0].keys) == 1
    crop.key.click()
    assert len(window.edit.sections[0].keys) == 2
    crop.move_frame(0.1, 0)
    assert crop.key.text() == 'Update key' and window.edit.sections[0].keys[-1][1] == 0.5
    assert crop.key.icon().pixmap(16, 16).toImage().pixelColor(8, 8).name() == '#55adff'
    moved = crop.draft
    window.undo()
    assert crop.draft is None and window.redo_button.isEnabled()
    window.redo()
    assert crop.draft == moved
    crop.begin()
    crop.zoom.setValue(185)
    crop.zoom.setValue(190)
    window.end_change()
    window.undo()
    assert crop.draft == moved
    crop.move_frame(0.02, 0)
    assert not window.redo_button.isEnabled()
    crop.key.click()
    assert window.edit.sections[0].keys[-1][1] > 0.55
    window.undo()
    assert crop.draft is None and window.edit.sections[0].keys[-1][1] == 0.5
    window.redo()
    assert window.edit.sections[0].keys[-1][1] > 0.55
    assert len(timeline.keys) == 2
    motion = crop.motion
    timeline.fit_kept()
    timeline.setFocus()

    def click_key(index, modifiers=Qt.NoModifier):
        point = QPoint(round(timeline.x(timeline.keys[index][1])), OUTPUT + 23)
        QTest.mouseClick(timeline, Qt.LeftButton, modifiers, point)

    def choose_easing(number):
        QTest.keyClick(timeline, Qt.Key_T)
        menu = QApplication.activePopupWidget()
        assert isinstance(menu, MotionMenu), menu
        QTest.keyClick(menu, number)

    click_key(0)
    original_keys = window.edit.sections[0].keys.copy()
    QTest.keyClick(timeline, Qt.Key_X, Qt.ControlModifier)
    assert len(timeline.keys) == 1
    QCursor.setPos(timeline.mapToGlobal(at_time(24)))
    QTest.keyClick(timeline, Qt.Key_V, Qt.ControlModifier)
    reordered = window.edit.sections[0].keys
    assert reordered[0] == original_keys[1] and reordered[1][1:] == original_keys[0][1:]
    window.undo()
    window.undo()
    assert window.edit.sections[0].keys == original_keys
    start = QPoint(round(timeline.x(20)), OUTPUT + 23)
    end = QPoint(round(timeline.x(24)), OUTPUT + 23)
    QTest.mousePress(timeline, Qt.LeftButton, pos=start)
    QTest.mouseMove(timeline, end)
    QTest.mouseRelease(timeline, Qt.LeftButton, pos=end)
    reordered = window.edit.sections[0].keys
    assert reordered[0] == original_keys[1] and reordered[1][1:] == original_keys[0][1:]
    window.undo()
    assert window.edit.sections[0].keys == original_keys
    click_key(0)
    QTest.keyClick(timeline, Qt.Key_D, Qt.ControlModifier)
    assert timeline.copy_keys and len(timeline.keys) == 2
    QTest.mouseMove(timeline, at_time(21))
    assert abs(timeline.copy_keys[0] - 21) < 0.1
    QTest.mouseClick(timeline, Qt.LeftButton, pos=at_time(21))
    assert len(timeline.keys) == 3 and timeline.selected_keys == {timeline.keys[1]}
    assert timeline.key_links == [(timeline.keys[0], timeline.keys[1])]
    window.undo()
    assert len(timeline.keys) == 2
    click_key(1)
    QTest.keyClick(timeline, Qt.Key_C, Qt.ControlModifier)
    QCursor.setPos(timeline.mapToGlobal(at_time(18)))
    QTest.keyClick(timeline, Qt.Key_V, Qt.ControlModifier)
    assert abs(timeline.keys[0][1] - 18) < 0.1 and len(timeline.keys) == 3
    assert not timeline.copy_keys and not timeline.key_links
    window.undo()
    click_key(1)
    assert motion.side == 'Before' and motion.isVisible()
    choose_easing(Qt.Key_4)
    assert window.edit.sections[0].curve(0)[0] == 'both'
    window.undo()
    assert window.edit.sections[0].curve(0)[0] == 'linear'
    window.redo()
    assert window.edit.sections[0].curve(0)[0] == 'both'
    window.jump_highlight(24)
    crop.toggle_key()
    click_key(0)
    click_key(2, Qt.ShiftModifier)
    assert motion.side == 'Between' and len(motion.targets) == 2
    assert '3 keys selected' in crop.key_info.text() and motion.mode is None
    assert len(motion.graph.curves) == 2
    choose_easing(Qt.Key_2)
    assert [curve[0] for curve in window.edit.sections[0].curves] == ['in', 'in']
    before = len(window.history)
    motion.strength.setSliderDown(True)
    motion.strength.setValue(120)
    motion.strength.setValue(175)
    motion.strength.setSliderDown(False)
    assert len(window.history) == before + 1 and motion.amount.text() == '175%'
    assert [curve[3] for curve in window.edit.sections[0].curves] == [1.75, 1.75]
    window.undo()
    assert motion.amount.text() == '100%' and len(timeline.selected_keys) == 3
    window.undo()
    assert motion.mode is None
    click_key(1)
    assert motion.side == 'After'
    next(button for button in motion.sides.buttons() if button.text() == 'Before').click()
    choose_easing(Qt.Key_3)
    assert [curve[0] for curve in window.edit.sections[0].curves] == ['out', 'linear']
    window.undo()
    window.undo()
    assert len(timeline.keys) == 2
    click_key(1)
    timeline.fit_kept()
    pos = QPoint(round(timeline.x(22)), OUTPUT + 23)
    QTest.mousePress(timeline, Qt.LeftButton, Qt.NoModifier, pos)
    QTest.mouseMove(timeline, pos + QPoint(45, 0))
    QTest.mouseRelease(timeline, Qt.LeftButton, Qt.NoModifier, pos + QPoint(45, 0))
    moved_key = timeline.keys[-1]
    assert moved_key[1] > 22 and moved_key[1] == window.edit.sections[0].keys[-1][0]
    window.undo()
    assert timeline.keys[-1][1] == 22 and window.cursor_time() == 22, (
        timeline.keys,
        window.cursor_time(),
    )
    window.redo()
    assert timeline.keys[-1] == moved_key and window.cursor_time() == moved_key[1]
    window.undo()
    timeline.set_zoom(1)
    window.split_section()
    assert len(timeline.keys) == 2 and timeline.keys[-1][0] == window.edit.sections[1].uid
    crop.previous.click()
    assert timeline.selected_keys == {timeline.keys[0]}
    window.jump_highlight(9.98)
    assert crop.next.isEnabled() and not timeline.selected_keys
    window.delete_selected()
    assert len(timeline.keys) == 2 and len(window.edit.sections) == 2
    crop.next.click()
    assert window.cursor_time() == 20 and crop.delete.isEnabled()
    crop.next.click()
    assert window.cursor_time() == 22 and crop.delete.isEnabled() and not crop.next.isEnabled()
    crop.previous.click()
    assert window.cursor_time() == 20
    crop.next.click()
    crop.delete.click()
    assert len(timeline.keys) == 1 and crop.previous.isEnabled()
    crop.previous.click()
    crop.delete.click()
    assert not timeline.keys
    window.undo()
    window.undo()
    assert len(timeline.keys) == 2
    window.undo()
    assert len(window.edit.sections) == 1
    window.timeline.setFocus()
    for shortcut in Qt.Key_Delete, Qt.Key_X:
        crop.pick_key(timeline.keys[-1], Qt.NoModifier)
        timeline.selected_keys = {timeline.keys[-1]}
        QTest.keyClick(timeline, shortcut)
        assert len(timeline.keys) == 1 and window.edit.kept() == [(10, 45)]
        window.undo()
        assert len(timeline.keys) == 2
    timeline.selected_keys = set(timeline.keys)
    QTest.keyClick(timeline, Qt.Key_Delete)
    QTest.keyClick(timeline, Qt.Key_Delete)
    assert not timeline.keys and window.edit.kept() == [(10, 45)]
    window.undo()
    assert len(timeline.keys) == 2 and timeline.selected_keys == set(timeline.keys)
    crop.editing.click()
    assert not window.video.canvas.edit_crop
    window.preview_quality()
    preview = window.findChild(QualityDialog)
    assert preview.isFullScreen() and preview.loading.isVisible()
    preview.reject()
    yield lambda: window.runner is None
    window.mode.setCurrentIndex(0)
    window.preview_quality()
    preview = next(d for d in window.findChildren(QualityDialog) if d.isVisible())
    yield lambda: window.runner is None and hasattr(preview, 'canvas') and preview.canvas.isVisible()
    assert preview.isFullScreen(), (preview.windowState(), preview.isVisible(), preview.size())
    preview.toggle_fullscreen()
    assert not preview.isFullScreen()
    note = next(w for w in preview.findChildren(QLabel) if 'sample is typical' in w.text())
    for width in (560, 1100):
        preview.resize(width, 500)
        yield lambda: True
        assert note.height() >= note.fontMetrics().height() and note.height() >= note.heightForWidth(
            note.width()
        )
    preview.reject()
    timeline.peaks = [8000] * 1000 + [0] * 100 + [8000] * 50 + [0] * 100 + [8000] * 5250
    before = window.edit.kept()
    window.review_silence()
    review = window.findChild(SilenceDialog)
    yield lambda: review.isActiveWindow()
    assert review.padding.value() == 0.5
    review.padding.setValue(1)
    yield lambda: not review.debounce.isActive()
    assert not review.results.count() and not review.all.isEnabled()
    review.padding.setValue(0.5)
    yield lambda: not review.debounce.isActive()
    assert review.results.count() == 2
    review.results.setCurrentRow(0)
    review.results.setFocus()
    QTest.keyClick(review.results, Qt.Key_Space)
    assert window.preview_mode == ([(20.5, 21.5)], 0)
    yield lambda: window.player.isPlaying() and 'Detected pause' in review.phase.text()
    review.listen.click()
    assert window.preview_mode == ([(18.5, 23)], 0)
    yield lambda: window.player.isPlaying() and not review.preview.pixmap().isNull()
    review.stop_button.click()
    assert not window.player.isPlaying() and not window.preview_mode
    review.join.click()
    assert window.preview_mode == ([(18.5, 20.5), (21.5, 23)], 0)
    yield lambda: window.preview_mode and window.preview_mode[1] == 1
    yield lambda: not window.preview_mode and not window.player.isPlaying()
    assert window.cursor_time() == 23
    review.selected.click()
    yield lambda: not review.checking
    assert window.edit.kept() == [(10, 20.5), (21.5, 45)] and review.isVisible()
    assert review.results.count() == 1
    review.minimum.setFocus()
    QTest.keyClick(review.minimum, Qt.Key_Z, Qt.ControlModifier)
    assert (
        window.edit.kept() == before and review.results.count() == 2 and review.strip.pause.start == 20.5
    )
    QTest.keyClick(review.results, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert review.results.count() == 1
    review.undo.click()
    assert review.results.count() == 2
    review.all.click()
    yield lambda: not review.checking
    assert window.edit.kept() == [(10, 20.5), (21.5, 23.5), (24.5, 45)]
    assert not review.results.count() and not review.only.isEnabled()
    QTest.keyClick(review, Qt.Key_Z, Qt.ControlModifier)
    assert review.results.count() == 2 and window.edit.kept() == before
    QTest.keyClick(review, Qt.Key_Y, Qt.ControlModifier)
    assert not review.results.count()
    review.undo.click()
    review.results.setCurrentRow(1)
    review.listen.click()
    review.reject()
    assert not window.preview_mode and not window.player.isPlaying()
    assert window.edit.kept() == before and not window.reviewing_silence
    window.jump_highlight(30)
    yield lambda: abs(window.source_position() - 30) < 0.06
    window.activateWindow()
    window.timeline.setFocus()
    yield lambda: window.isActiveWindow()
    QTest.keyClick(window.timeline, Qt.Key_C)
    assert len(window.edit.sections) == 2
    with patch.object(QInputDialog, 'getText', return_value=('Finale', True)):
        QTest.keyClick(window.timeline, Qt.Key_F2)
    assert window.edit.sections[1].name == 'Finale'
    assert window.cuts_list.model().moveRow(QModelIndex(), 1, QModelIndex(), 0)
    yield lambda: window.edit.manual
    assert window.edit.sections[0].name == 'Finale'
    window.selection_changed(2, 5)
    window.add_selection()
    assert window.edit.kept()[-1] == (2, 5)
    window.undo()
    assert window.edit.sections[0].name == 'Finale' and len(window.edit.sections) == 2
    window.timeline.set_zoom(2)
    expected = window.edit.to_dict()
    window.seen.clear()
    with patch.object(window, 'ask_restore', return_value=True) as resume:
        window.scan()
        yield lambda: resume.called and window.current_window and not window.loading_source
    assert window.edit.to_dict() == expected
    assert window.timeline.zoom == 2 and window.timeline.selection == (2, 5)
    assert abs(window.source_position() - 30) < 0.07
    assert window.player.playbackState() != window.player.PlaybackState.PlayingState
    window.selection_changed(25, 27)
    window.trim_selection()
    window.mode.setCurrentIndex(2)
    window.limit.setValue(0.4)
    window.set_selection(25.25, 26.75)
    window.selection_only.click()
    output = window.state_dir / window.filename.text()
    shared = []

    def dismiss_share():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, ShareDialog):
            shared.append(dialog.file.path)
            dialog.accept()
            check.stop()

    output.write_bytes(b'old export')
    prompts = []

    def answer_prompt(accept):
        box = QApplication.activeModalWidget()
        if isinstance(box, QMessageBox):
            prompts.append((box.text(), box.defaultButton() == box.button(QMessageBox.Cancel)))
            if accept:
                next(
                    button
                    for button in box.buttons()
                    if box.buttonRole(button) == QMessageBox.DestructiveRole
                ).click()
            else:
                QTest.keyClick(box, Qt.Key_Escape)

    QTimer.singleShot(0, lambda: answer_prompt(False))
    window.export()
    assert window.runner is None and output.read_bytes() == b'old export'
    assert len(prompts) == 1 and output.name in prompts[0][0] and prompts[0][1]
    QTimer.singleShot(0, lambda: answer_prompt(True))
    check = QTimer()
    check.timeout.connect(dismiss_share)
    check.start(50)
    window.export()
    assert window.runner and not window.destination.isEnabled()
    assert window.task_duration == 1.5
    yield lambda: window.runner is None and shared
    assert len(prompts) == 2 and shared == [output] and 1000 < output.stat().st_size < 400000
    with patch.object(window, 'ask_restore', return_value=False) as prompt:
        for i in range(2):
            window.seen.clear()
            generation = window.generation
            window.scan()
            yield (
                lambda generation=generation: (
                    window.generation > generation
                    and window.current_window
                    and not window.loading_source
                )
            )
            assert window.edit.pristine and prompt.call_count == 1, i


def main():
    app = QApplication(['smoke', '-platform', 'offscreen'])
    print('Qt platform', app.platformName(), flush=True)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    attempts = []

    def transient_lock(*args):
        attempts.append(args[1])
        if len(attempts) <= 2:
            raise PermissionError('Fragment temporarily locked')
        return prepare_playback_window(*args)

    with (
        patch('steam_saver.ui.prepare_playback_window', side_effect=transient_lock),
        tempfile.TemporaryDirectory() as state,
        patch('steam_saver.discovery.steam_paths', return_value=[]),
    ):
        root = Path(state)
        generate(root)
        window = MainWindow(extra=[root], state_dir=root / 'settings')
        errors = []
        window.show_error = errors.append
        window.audio.setMuted(True)
        window.show()
        window.activateWindow()
        actions = exercise(window)
        ready = lambda: True
        start = time.monotonic()
        timer = QTimer()

        def tick():
            nonlocal ready
            try:
                if errors:
                    raise AssertionError(errors)
                if time.monotonic() - start > 55:
                    raise AssertionError(
                        f'Timed out at line {ready.__code__.co_firstlineno}, position {window.source_position()}, loading={window.loading_source}, playing={window.player.isPlaying()}'
                    )
                if ready():
                    ready = next(actions)
                return
            except StopIteration:
                assert attempts[:3] == [0, 0, 0]
                print('PASS: playback, history, shortcuts, settings, section colors, dragging, preview')
                code = 0
            except Exception:  # noqa: BLE001 - fail the process on any Qt callback error
                traceback.print_exc()
                code = 1
            timer.stop()
            window.close()
            app.exit(code)

        timer.timeout.connect(tick)
        timer.start(75)
        return app.exec()


if __name__ == '__main__':
    sys.exit(main())
