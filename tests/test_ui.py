"""Offscreen interaction tests, using no audio device or recording library."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['QT_QPA_PLATFORMTHEME'] = 'none'
os.environ['QT_QPA_PLATFORMTHEME_QT6'] = 'none'
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from steam_saver import desktop
from steam_saver.timeline import DRAFT, OUTPUT, Overview, Timeline
from steam_saver.viewer import Canvas


class InteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(['test', '-platform', 'offscreen'])

    def setUp(self):
        t = self.timeline = Timeline()
        t.resize(1036, 157)
        t.duration = 100
        t.selection = 25, 50
        t.sections = [(10, 20), (40, 60)]
        t.selectionChanged.connect(lambda a, b: setattr(t, 'selection', (a, b)))
        t.show()
        self.app.processEvents()

    def tearDown(self):
        self.timeline.close()

    def test_fit_and_select_section_keys(self):
        from steam_saver.edit import Section

        t = self.timeline
        t.fit_kept()
        self.assertLess(t.offset, 10)
        self.assertGreater(t.offset + t.span, 60)
        self.assertLess(t.span, 60)
        clip = Section(10, 20, keys=[(i, 0.5, 0.5, 1) for i in (11, 14, 18)])
        t.set_keys([clip])
        for time, modifier, count in [
            (11, Qt.NoModifier, 1),
            (18, Qt.ShiftModifier, 3),
            (14, Qt.ControlModifier, 2),
        ]:
            QTest.mouseClick(t, Qt.LeftButton, modifier, QPoint(round(t.x(time)), OUTPUT + 23))
            self.assertEqual(len(t.selected_keys), count)

    def test_boundary_navigation_and_ctrl_scrub(self):
        t = self.timeline
        t.sections = [(40, 60), (10, 20), (20, 33)]
        self.assertEqual(t.boundary(20, 1), 33)
        self.assertEqual(t.boundary(40, -1), 33)
        self.assertEqual(t.boundary(35, 1), 40)
        self.assertIsNone(t.boundary(60, 1))
        self.assertIsNone(t.boundary(10, -1))
        seeks = []
        t.seek.connect(seeks.append)
        start = QPoint(round(t.x(19.2)), 54)
        QTest.mousePress(t, Qt.LeftButton, Qt.ControlModifier, start)
        self.assertEqual(seeks[-1], 20)
        for offset, key, expected in [
            (5, Qt.ControlModifier, 20),
            (6, Qt.NoModifier, 19.8),
            (9, Qt.ControlModifier, 20),
            (29, Qt.ControlModifier, 22.1),
        ]:
            dest = QPointF(start + QPoint(offset, 0))
            self.app.sendEvent(
                t,
                QMouseEvent(
                    QEvent.MouseMove, dest, t.mapToGlobal(dest), Qt.NoButton, Qt.LeftButton, key
                ),
            )
            self.assertAlmostEqual(seeks[-1], expected)
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, dest.toPoint())
        t.sections = []
        self.assertEqual(t.scrub_time(0.1, Qt.ControlModifier, 1), 0.1)

    def test_frame_step_separates_decode_time_from_exact_key_time(self):
        from steam_saver.timeline import frame_step

        frames = (0, 0.041, 0.084, 0.125, 0.167)
        keys = [('a', 0.041), ('a', 0.122)]
        self.assertEqual(frame_step(frames, keys, 0, 1, 24), (0.041, 0.0625))
        self.assertEqual(frame_step(frames, keys, 0.084, 1, 24)[0], 0.122)
        self.assertEqual(frame_step(frames, keys, 0.167, -1, 24)[0], 0.122)
        self.assertEqual(frame_step(frames, keys, 0.122, -1, 24)[0], 0.084)
        self.assertEqual(frame_step(frames, keys, 0.122, 1, 24)[0], 0.167)
        self.assertEqual(frame_step((), keys, 0, 1, 24)[0], 0.041)

    def test_motion_groups_respect_cut_boundaries_and_disjoint_keys(self):
        from steam_saver.easing import default_side, transitions
        from steam_saver.edit import Section

        clips = [Section(0, 4), Section(4, 8)]
        for clip in clips:
            clip.keys = [(clip.start + i, 0.5, 0.5, 1) for i in range(4)]
        self.timeline.set_keys(clips)
        keys = self.timeline.keys
        selected = set(keys[2:6])
        groups = transitions(clips, selected)
        self.assertEqual(default_side(groups, 4), 'Between')
        self.assertEqual(groups['Between'], [(clips[0], 2), (clips[1], 0)])
        self.assertEqual(len(groups['Before']), 3)
        self.assertEqual(len(groups['After']), 3)
        self.assertEqual(len(groups['Both']), 4)
        groups = transitions(clips, {keys[1], keys[6]})
        self.assertEqual(default_side(groups, 2), 'Both')
        self.assertFalse(groups['Between'])
        self.assertEqual(groups['Before'], [(clips[0], 0), (clips[1], 1)])
        self.assertEqual(groups['After'], [(clips[0], 1), (clips[1], 2)])

    def test_matching_keys_connect_only_within_their_section(self):
        from steam_saver.edit import Section
        from steam_saver.timeline import PIN, PURPLE

        t = self.timeline
        t.markers = [(50, 'Marker', 'Win'), (50, 'Screenshot', 'Still')]
        a, b = (0.5, 0.5, 1), (0.6, 0.5, 1)
        t.set_keys(
            [
                Section(10, 20, keys=[(10, *a), (13, 0.5 + 1e-12, 0.5, 1), (18, *b)]),
                Section(40, 60, keys=[(40, *b), (44, 0.6, 0.5, 0.7)]),
            ]
        )
        self.assertEqual(t.key_links, [(t.keys[0], t.keys[1])])
        image = t.grab().toImage()
        self.assertEqual(image.pixelColor(round(t.x(11)), OUTPUT + 23), QColor('#ffdb42'))
        t.key_draft = t.keys[1]
        self.assertNotEqual(
            t.grab().toImage().pixelColor(round(t.x(11)), OUTPUT + 23), QColor('#ffdb42')
        )
        t.key_draft = None
        self.assertEqual(image.pixelColor(round(t.x(50)), 28), QColor(PIN))
        self.assertEqual(image.pixelColor(round(t.x(50)) - 5, 38), QColor(PURPLE))
        point = QPoint(round(t.x(13)), OUTPUT + 23)
        QTest.mouseMove(t, point)
        self.assertEqual(t.cursor().shape(), Qt.PointingHandCursor)
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, point)
        QTest.mouseMove(t, point + QPoint(20, 0))
        self.assertEqual(t.key_links[0][1][1], 15)
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, point + QPoint(20, 0))

    def test_section_and_key_drags(self):
        from steam_saver.edit import Section

        t = self.timeline
        t.frame = 0.05
        clip = Section(10, 20, keys=[(v, 0.5, 0.5, 1) for v in (10, 12, 16, 20)])
        t.set_keys([clip])
        self.assertEqual(len(t.keys), 3)
        p = QPoint(round(t.x(15)), OUTPUT + 5)
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, p)
        QTest.mouseMove(t, p + QPoint(40, 0))
        self.assertEqual([v for _, v in t.keys], [14, 16, 20])
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, p + QPoint(40, 0))
        t.sections[0] = clip.bounds
        t.set_keys([clip])
        p = QPoint(round(t.x(12)), OUTPUT + 23)
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, p)
        dest = QPointF(p + QPoint(20, 0))
        self.app.sendEvent(
            t,
            QMouseEvent(
                QEvent.MouseMove, dest, t.mapToGlobal(dest), Qt.NoButton, Qt.LeftButton, Qt.ShiftModifier
            ),
        )
        self.assertAlmostEqual(t.keys[1][1], 12.2)
        QTest.mouseMove(t, p + QPoint(120, 0))
        self.assertEqual(t.keys[1][1], 16)
        self.assertAlmostEqual(t.keys[2][1], 19.95)
        self.assertEqual(t.selected_keys, {t.keys[2]})
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, p + QPoint(120, 0))

    def test_icon_spacing(self):
        from steam_saver.widgets import ActionButton

        button = ActionButton('Platforms', 'warning')
        text_width = button.fontMetrics().horizontalAdvance(button.text())
        icon_width = button.iconSize().width()
        self.assertEqual(button.label_width(), text_width + icon_width + ActionButton.ICON_TEXT_GAP)
        button.setText('')
        self.assertEqual(button.label_width(), icon_width)
        self.assertEqual(ActionButton('Platforms').label_width(), text_width)

    def test_portrait_detail_editor(self):
        from steam_saver.composition import LayoutDialog
        from steam_saver.edit import Layout

        image = QImage(640, 360, QImage.Format_RGB32)
        image.fill(Qt.red)
        dialog = LayoutDialog(None, image, (0.5, 0.5, 1), Layout(), 'Entire recording')
        self.addCleanup(dialog.close)
        dialog.show()
        self.app.processEvents()
        dialog.modes['overlay'].click()
        self.app.processEvents()
        source, output = dialog.source, dialog.output

        def drag(view, start, delta):
            point = start.toPoint()
            QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, point)
            QTest.mouseMove(view, point + delta)
            QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, point + delta)

        drag(source, source.bounds().center(), QPoint(100, 50))
        self.assertAlmostEqual(source.detail_rect().width(), 100, delta=1)
        self.assertAlmostEqual(source.detail_rect().height(), 50, delta=1)
        drag(source, source.detail_rect().topLeft(), QPoint(-30, 0))
        self.assertAlmostEqual(source.detail_rect().width(), 130, delta=1)
        before = output.detail_rect()
        drag(output, before.center(), QPoint(12, 65))
        self.assertAlmostEqual(output.detail_rect().y(), before.y() + 65, delta=1)
        drag(output, output.detail_rect().bottomRight(), QPoint(15, 10))
        self.assertGreater(output.detail_rect().width(), before.width())
        self.assertAlmostEqual(
            output.detail_rect().width() / output.detail_rect().height(), 2.6, delta=0.1
        )
        for view in (source, output):
            before = view.detail_rect()
            point = before.bottomRight().toPoint()
            end = point - QPoint(10, 5)
            QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, point)
            QTest.mouseMove(view, end)
            normal = view.detail_rect()
            QTest.keyPress(dialog, Qt.Key_Alt)
            self.assertLess(view.detail_rect().width(), normal.width())
            self.assertEqual(view.detail_rect().center(), before.center())
            QTest.keyRelease(dialog, Qt.Key_Alt)
            self.assertEqual(view.detail_rect(), normal)
            QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, end)
        dialog.modes['stack'].click()
        self.app.processEvents()
        drag(output, QPointF(output.bounds().center().x(), output.divider()), QPoint(0, -35))
        self.assertGreater(dialog.value.share, 1 / 3)
        dialog.swap.click()
        self.assertTrue(dialog.value.above)
        self.assertAlmostEqual(output.detail_rect().top(), output.bounds().top())
        self.assertAlmostEqual(
            source.detail_rect().width() / source.detail_rect().height(),
            output.detail_rect().width() / output.detail_rect().height(),
        )

        panel = dialog.value
        dialog.modes['combined'].click()
        self.app.processEvents()
        self.assertEqual(dialog.active.mode, 'overlay')
        drag(source, source.detail_rect().center(), QPoint(-15, -12))
        overlay = dialog.active
        self.assertEqual(dialog.value.region, panel.region)
        self.assertNotEqual(dialog.value.second, panel.second)
        dialog.panel_button.click()
        self.app.processEvents()
        # A divider drag may already round to 42% on some display sizes.
        dialog.slider.setValue(60)
        dialog.slider.setValue(42)
        self.assertAlmostEqual(dialog.value.share, 0.42)
        self.assertEqual(dialog.value.second, overlay.region)
        dialog.overlay_button.click()
        self.assertEqual(dialog.active.region, overlay.region)
        self.assertEqual(dialog.value.mode, 'combined')

    def test_window_controls(self):
        from PySide6.QtWidgets import QPushButton, QWidget

        from steam_saver.shortcuts import WindowControls

        for session_name in ('niri', 'KDE'):
            window = QWidget()
            with patch.dict(os.environ, {'XDG_CURRENT_DESKTOP': session_name, 'NIRI_SOCKET': ''}):
                controls = WindowControls(window)
            buttons = {b.accessibleName(): b for b in controls.findChildren(QPushButton)}
            self.assertEqual('Minimize' in buttons, session_name != 'niri')
            window.show()
            buttons['Maximize'].click()
            self.assertTrue(window.isMaximized())
            self.assertEqual(controls.maximize.accessibleName(), 'Restore')
            controls.maximize.click()
            self.assertFalse(window.isMaximized())
            buttons['Close'].click()
            self.assertFalse(window.isVisible())

    def test_live_frame_rates(self):
        from PySide6.QtMultimedia import QVideoFrame

        from steam_saver.viewer import Viewer

        viewer = Viewer()
        self.addCleanup(viewer.close)
        shown = []
        viewer.framePresented.connect(shown.append)
        image = QImage(16, 16, QImage.Format_RGB32)
        image.fill(Qt.red)
        frame = QVideoFrame(image)
        # 60 source frames over one second, played at half speed.
        for i in range(60):
            viewer.present_paced(frame, 10 + i / 60, 10 + (i + 1) / 60, 10, 12, 0.5)
            if viewer.pending_frame:
                viewer.frame_timer.stop()
                viewer.present_pending()
        self.assertEqual(len(shown), 24)
        for i, t in enumerate(shown):
            self.assertAlmostEqual(t, 10 + i / 24)
        self.assertIs(viewer.stack.currentWidget(), viewer.canvas)
        self.assertFalse(viewer.canvas.image.isNull())
        viewer.present_paced(frame, 11, 11.02, 11, 5, 1)
        self.assertEqual(shown[-1], 11)
        viewer.present_paced(frame, 11.08, 11.10, 11, 5, 1)
        self.assertEqual(shown[-1], 11)
        viewer.present_paced(frame, 11.04, 11.06, 11, 5, 1)
        self.assertEqual(shown[-1], 11.04)
        viewer.present_paced(frame, 11.18, 11.23, 11, 5, 1)
        self.assertTrue(viewer.frame_timer.isActive())
        viewer.present(frame, 11.19)
        self.assertFalse(viewer.frame_timer.isActive())
        self.assertIsNone(viewer.pending_frame)
        self.assertEqual(shown[-1], 11.19)
        self.assertIs(viewer.stack.currentWidget(), viewer.native)

    def test_custom_fps(self):
        from steam_saver.widgets import FpsBox

        box = FpsBox('Project')
        self.addCleanup(box.close)
        box.show()
        box.setFocus()
        self.app.processEvents()
        box.sync(None, 60)
        values = []
        box.committed.connect(values.append)

        def enter(text):
            box.lineEdit().selectAll()
            QTest.keyClicks(box, text)
            QTest.keyClick(box, Qt.Key_Return)

        enter('22.125')
        enter('999')
        enter('nan')
        enter('12,5')
        self.assertEqual(values, [22.125, 12.5])
        self.assertEqual(box.currentText(), '12.5')
        enter('30')
        self.assertEqual(values, [22.125, 12.5, 30])
        box.lineEdit().selectAll()
        QTest.keyClicks(box, '10')
        QTest.keyClick(box, Qt.Key_Escape)
        self.assertEqual(box.currentText(), '30')
        box.lineEdit().selectAll()
        QTest.keyClick(box, Qt.Key_Backspace)
        QTest.keyClick(box, Qt.Key_Return)
        self.assertIsNone(values[-1])
        self.assertEqual(box.currentText(), 'Project')

    def test_clip_checks(self):
        from steam_saver.platforms import clip_checks

        self.assertFalse(clip_checks(1080, 1080, 180, 30)[0].warnings)
        self.assertFalse(any(c.warnings for c in clip_checks(720, 1280, 140, 30)))
        shorts, tiktok, reels, web = clip_checks(1920, 1080, 180.001, 60, size_mb=513, bitrate=26)
        self.assertEqual(len(shorts.warnings), 2)
        self.assertIn('recommended', tiktok.warnings[0])
        self.assertIn('recommendations', reels.warnings[0])
        self.assertEqual(len(web.warnings), 4)
        self.assertFalse(clip_checks(608, 1080, 3600, 30)[1].warnings)
        self.assertTrue(clip_checks(720, 1280, 3601, 30)[1].warnings)
        self.assertIn('20 minutes', clip_checks(720, 1280, 1201, 30)[2].warnings[0])

    def test_download_completion_and_cancel(self):
        from PySide6.QtWidgets import QMessageBox

        from steam_saver import runtime

        def accept_setup(prompt):
            next(b for b in prompt.buttons() if prompt.buttonRole(b) == QMessageBox.AcceptRole).click()

        def download(progress, cancelled):
            progress(45)
            if cancel:
                cancelled.wait(2)
            else:
                progress(100)

        for cancel in (False, True):
            with (
                self.subTest(cancel=cancel),
                patch.object(runtime, 'check_tools', side_effect=RuntimeError('Missing')),
                patch.object(runtime, 'install_tools', side_effect=download),
                patch.object(runtime.platform, 'machine', return_value='x86_64'),
                patch.object(runtime.sys, 'platform', 'linux'),
                patch.object(QMessageBox, 'exec', accept_setup),
            ):
                if cancel:
                    QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
                self.assertEqual(runtime.ensure_tools(), not cancel)

    def test_download_progress_and_eta(self):
        from steam_saver.widgets import DownloadDialog

        dialog = DownloadDialog()
        self.assertEqual(dialog.minimumSize(), dialog.maximumSize())
        dialog.started -= 10
        dialog.advance(45)
        self.assertFalse(dialog.bar.isTextVisible())
        self.assertEqual(dialog.percent.text(), '45%')
        self.assertIn('00:00:10', dialog.eta.text())
        dialog.advance(90)
        self.assertIn('Verifying', dialog.stage.text())
        dialog.advance(100)
        self.assertEqual(dialog.percent.text(), '100%')
        dialog.close()

    def test_freehand_draw_and_resize_after_stretch(self):
        canvas = Canvas(QImage(640, 360, QImage.Format_RGB32))
        canvas.resize(668, 388)
        canvas.aspect = 4 / 3
        canvas.crop = (0.5, 0.5, 1)
        canvas.edit_crop = canvas.free_crop = True
        seen = []
        canvas.freeFrame.connect(lambda *args: seen.append(args))
        canvas.origin = canvas.bounds().topLeft() + QPointF(20, 30)
        canvas.initial_box = canvas.crop_rect()
        canvas.drawing = True
        canvas.crop_drag(QPointF(240, 120), False)
        *canvas.crop, canvas.crop_aspect = seen[-1]
        box = canvas.crop_rect()
        self.assertAlmostEqual(box.width(), 240)
        self.assertAlmostEqual(box.height(), 120)
        self.assertAlmostEqual(box.left(), canvas.origin.x())
        canvas.drawing = False
        canvas.initial_box = box
        canvas.crop_handle = (1, 0)
        canvas.crop_drag(QPointF(-120, 0), False)
        *canvas.crop, canvas.crop_aspect = seen[-1]
        self.assertAlmostEqual(canvas.crop_aspect, 1)
        self.assertAlmostEqual(canvas.crop_rect().height(), 120)
        canvas.edit_crop = False
        self.assertAlmostEqual(canvas.bounds().width(), canvas.bounds().height())

    def test_alt_resize_fixed_and_freehand_crops(self):
        canvas = Canvas(QImage(640, 360, QImage.Format_RGB32))
        canvas.resize(668, 388)
        canvas.aspect = 4 / 3
        canvas.edit_crop = True
        canvas.show()
        self.addCleanup(canvas.close)

        def set_frame(x, y, size, ratio=1):
            canvas.crop = x, y, size
            canvas.crop_aspect = ratio

        canvas.cropChange.connect(set_frame)
        canvas.freeFrame.connect(set_frame)
        for free in (False, True):
            canvas.free_crop = free
            set_frame(0.5, 0.5, 0.5)
            box = canvas.crop_rect()
            start = QPointF(box.right(), box.center().y()).toPoint()
            end = start + QPoint(20, 0)
            QTest.mousePress(canvas, Qt.LeftButton, Qt.AltModifier, start)
            self.assertFalse(canvas.drawing)
            QTest.mouseMove(canvas, end)
            centered = canvas.crop_rect()
            self.assertEqual(centered.center(), box.center())
            self.assertAlmostEqual(centered.width(), box.width() + 40)
            self.assertAlmostEqual(centered.height(), box.height() + (0 if free else 40))
            QTest.keyRelease(self.timeline, Qt.Key_Alt)
            self.assertAlmostEqual(canvas.crop_rect().left(), box.left())
            self.assertAlmostEqual(canvas.crop_rect().width(), box.width() + 20)
            QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, end)
        inside = canvas.crop_rect().center().toPoint()
        QTest.mousePress(canvas, Qt.LeftButton, Qt.AltModifier, inside)
        self.assertTrue(canvas.drawing)
        QTest.mouseRelease(canvas, Qt.LeftButton, Qt.AltModifier, inside)

    def test_freehand_alt_drag_stops_at_aspect_limit(self):
        canvas = Canvas(QImage(640, 360, QImage.Format_RGB32))
        canvas.resize(668, 388)
        canvas.crop = (0.5, 0.5, 0.5)
        canvas.crop_aspect = 1
        canvas.free_crop = canvas.edit_crop = True
        canvas.initial_box = canvas.crop_rect()
        canvas.crop_handle = (1, 0)
        seen = []
        canvas.freeFrame.connect(lambda *args: seen.append(args))
        delta = QPointF(-canvas.initial_box.width() * 0.6, 0)
        canvas.crop_drag(delta, False, centered=True)
        self.assertAlmostEqual(seen[-1][0], 0.5)
        self.assertAlmostEqual(seen[-1][-1], 0.1)
        canvas.crop_drag(delta, False)
        self.assertLess(seen[-1][0], 0.5)
        self.assertAlmostEqual(seen[-1][-1], 0.4)

    def test_crop_resize_and_axis_lock(self):
        canvas = Canvas(QImage(640, 360, QImage.Format_RGB32))
        canvas.resize(668, 388)
        canvas.crop = (0.5, 0.5, 1)
        canvas.edit_crop = True
        box = canvas.crop_rect()
        self.assertLess(box.bottom(), canvas.height() - 10)
        for corner, sides in [
            (box.topLeft(), (-1, -1)),
            (box.topRight(), (1, -1)),
            (box.bottomRight(), (1, 1)),
            (box.bottomLeft(), (-1, 1)),
        ]:
            self.assertEqual(canvas.grip(corner + QPointF(sides[0] * 12, sides[1] * 12)), sides)
        seen = []
        canvas.cropChange.connect(lambda *args: seen.append(args))
        canvas.initial_box = box
        canvas.crop_handle = (1, 1)
        canvas.crop_drag(QPointF(-50, -80), False)
        canvas.crop = seen[-1]
        new = canvas.crop_rect()
        self.assertAlmostEqual(new.top(), box.top())
        self.assertAlmostEqual(new.left(), box.left())
        self.assertLess(new.width(), box.width())
        self.assertEqual(canvas.grip(QPointF(new.right() + 8, new.center().y())), (1, 0))
        canvas.initial_box = new
        canvas.crop_handle = (0, 0)
        canvas.axis = None
        canvas.crop_drag(QPointF(26, 11), True)
        self.assertAlmostEqual(seen[-1][1], canvas.crop[1])
        self.assertGreater(seen[-1][0], canvas.crop[0])

    def test_multi_section_selection_moves_in_source_order(self):
        from steam_saver.edit import Section

        t = self.timeline
        t.sections = [(40, 45), (10, 15), (20, 25), (65, 75)]
        clips = [Section(a, b, keys=[(a + 1, 0.3, 0.5, 1)]) for a, b in t.sections]
        t.set_keys(clips)
        moved = []
        t.sectionsMoved.connect(moved.append)

        def at(time):
            return QPoint(round(t.x(time)), OUTPUT + 6)

        QTest.mouseClick(t, Qt.LeftButton, Qt.NoModifier, at(12))
        QTest.mouseClick(t, Qt.LeftButton, Qt.ShiftModifier, at(42))
        self.assertEqual(t.selected_sections, {0, 1, 2})
        QTest.mouseClick(t, Qt.LeftButton, Qt.ControlModifier, at(22))
        self.assertEqual(t.selected_sections, {0, 1})
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, at(12))
        QTest.mouseMove(t, at(21))
        self.assertEqual(t.sections[1], (15, 20))
        self.assertEqual(t.sections[0], (45, 50))
        QTest.mouseMove(t, at(29))
        self.assertEqual(t.sections, [(57, 62), (27, 32), (20, 25), (65, 75)])
        self.assertEqual([time for _, time in t.keys], [21, 28, 58, 66])
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, at(29))
        self.assertEqual(moved, [{0: (57, 62), 1: (27, 32)}])

    def test_keys_cross_and_redraw_links_without_collisions(self):
        from steam_saver.edit import Section

        t = self.timeline
        t.frame = 0.1
        a, b = (0.25, 0.5, 1), (0.75, 0.5, 1)
        clip = Section(10, 20, keys=[(11, *a), (13, *b), (15, *a), (18, *b)])
        clip.change_curve(0, 'in', 1.5)
        clip.change_curve(1, 'out', 0.8)
        t.set_keys([clip])
        t.keysMoved.connect(lambda mapping, _: clip.move_keys(mapping))

        def at(time):
            return QPoint(round(t.x(time)), OUTPUT + 23)

        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, at(11))
        QTest.mouseMove(t, at(13))
        self.assertEqual(len(set(t.keys)), 4)
        QTest.mouseMove(t, at(14))
        self.assertEqual(t.key_links, [(t.keys[1], t.keys[2])])
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, at(14))
        self.assertEqual(clip.keys, [(13, *b), (14, *a), (15, *a), (18, *b)])
        self.assertEqual(clip.curve(0), ('out', 0, 1, 0.8))
        self.assertEqual(clip.curve(1), ('in', 0, 1, 1.5))

    def test_move_output_and_scrub_are_independent(self):
        t = self.timeline
        changes, seeks = [], []
        t.sectionChanged.connect(lambda *args: changes.append(args))
        t.seek.connect(seeks.append)
        QTest.mouseClick(t, Qt.LeftButton, Qt.NoModifier, QPoint(518, 57))
        self.assertEqual(seeks, [50])
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, QPoint(518, OUTPUT + 5))
        QTest.mouseMove(t, QPoint(618, OUTPUT + 5))
        self.assertFalse(changes)
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, QPoint(618, OUTPUT + 5))
        self.assertEqual(changes, [(1, 50, 70)])
        self.assertEqual(seeks, [50])

    def test_alt_replays_selection_drag_without_moving_pointer(self):
        t = self.timeline
        start = QPoint(int(t.x(50)) + 6, DRAFT + 5)
        end = start + QPoint(40, 0)
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(t, end)
        self.assertEqual(t.selection, (25, 54))
        QTest.keyPress(t, Qt.Key_Alt)
        self.assertEqual(t.selection, (21, 54))
        end += QPoint(10, 0)
        QTest.mouseMove(t, end)
        self.assertEqual(t.selection, (20, 55))
        QTest.keyRelease(t, Qt.Key_Alt)
        self.assertEqual(t.selection, (25, 55))
        QTest.keyPress(t, Qt.Key_Alt)
        QTest.mouseRelease(t, Qt.LeftButton, Qt.AltModifier, end)
        QTest.keyRelease(t, Qt.Key_Alt)
        self.assertEqual(t.selection, (20, 55))

    def test_alt_section_stops_at_neighbor_and_commits_once(self):
        t = self.timeline
        t.active = 1
        changes = []
        t.sectionChanged.connect(lambda *args: changes.append(args))
        start = QPoint(int(t.x(60)) + 5, OUTPUT + 5)
        end = start + QPoint(300, 0)
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(t, end)
        QTest.keyPress(t, Qt.Key_Alt)
        self.assertEqual(t.sections[1], (20, 80))
        QTest.keyRelease(t, Qt.Key_Alt)
        self.assertEqual(t.sections[1], (40, 90))
        self.assertFalse(changes)
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, end)
        self.assertEqual(changes, [(1, 40, 90)])

    def test_alt_overview_honors_minimum_and_restores_normal_zoom(self):
        t = self.timeline
        bar = Overview(t)
        bar.resize(t.width(), 20)
        bar.show()
        self.addCleanup(bar.close)
        end = QPoint(612, 10)
        QTest.mousePress(bar, Qt.LeftButton, Qt.NoModifier, QPoint(12, 10))
        QTest.mouseMove(bar, end)
        QTest.keyPress(t, Qt.Key_Alt)
        self.assertAlmostEqual(t.span, 0.5)
        self.assertAlmostEqual(t.offset + t.span / 2, 50)
        QTest.keyRelease(t, Qt.Key_Alt)
        self.assertEqual((t.offset, t.span), (60, 40))
        QTest.mouseRelease(bar, Qt.LeftButton, Qt.NoModifier, end)

    def test_grip_preserves_click_offset_and_shift_precision(self):
        t = self.timeline
        preview = []
        t.preview.connect(lambda *args: preview.append(args))
        t.previewEnded.connect(lambda: preview.append(None))
        x = int(t.x(25)) - 10
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, QPoint(x, DRAFT + 5))
        self.assertEqual(t.selection, (25, 50))
        QTest.mouseMove(t, QPoint(x + 30, DRAFT + 5))
        self.assertEqual(t.selection, (28, 50))
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, QPoint(x + 30, DRAFT + 5))
        self.assertEqual(preview, [(25, 268), (28, 298), None])
        self.assertEqual(t.hit(t.x(28) + 1, DRAFT + 4), ('move', -1))
        self.assertEqual(t.hit(t.x(50) + 1, DRAFT + 4), ('end', -1))
        QTest.mousePress(t, Qt.LeftButton, Qt.ShiftModifier, QPoint(522, DRAFT + 5))
        point = QPointF(552, DRAFT + 5)
        self.app.sendEvent(
            t,
            QMouseEvent(
                QEvent.MouseMove,
                point,
                t.mapToGlobal(point),
                Qt.NoButton,
                Qt.LeftButton,
                Qt.ShiftModifier,
            ),
        )
        QTest.mouseRelease(t, Qt.LeftButton, Qt.ShiftModifier, QPoint(552, DRAFT + 5))
        self.assertAlmostEqual(t.selection[1], 50.3)

    def test_overview_scroll_repositions_then_zooms_at_pointer(self):
        t = self.timeline
        bar = Overview(t)
        bar.resize(1036, 20)
        t.zoom, t.offset = 5, 10

        def wheel(time, modifiers=Qt.NoModifier):
            point = QPointF(18 + time * 10, 10)
            event = QWheelEvent(
                point,
                bar.mapToGlobal(point),
                QPoint(),
                QPoint(0, 120),
                Qt.NoButton,
                modifiers,
                Qt.ScrollUpdate,
                False,
            )
            self.app.sendEvent(bar, event)
            self.assertTrue(event.isAccepted())

        wheel(15)
        self.assertAlmostEqual((15 - t.offset) / t.span, 0.25)
        self.assertAlmostEqual(t.zoom, 7)
        wheel(65)
        self.assertAlmostEqual(t.offset + t.span / 2, 65)
        zoom = t.zoom
        wheel(65, Qt.ShiftModifier)
        self.assertEqual(t.zoom, zoom)
        self.assertLess(t.offset + t.span / 2, 65)

    def test_overview_grips_pan_and_reset(self):
        t = self.timeline
        bar = Overview(t)
        bar.resize(t.width(), 20)
        bar.show()
        self.addCleanup(bar.close)
        self.app.processEvents()

        def drag(x, delta):
            QTest.mousePress(bar, Qt.LeftButton, Qt.NoModifier, QPoint(x, 10))
            QTest.mouseMove(bar, QPoint(x + delta, 10))
            QTest.mouseRelease(bar, Qt.LeftButton, Qt.NoModifier, QPoint(x + delta, 10))

        self.assertEqual(bar.edges(), (18, 1018))
        drag(12, 250)
        self.assertEqual((t.offset, t.span), (25, 75))
        drag(1024, -250)
        self.assertEqual((t.offset, t.span), (25, 50))
        drag(400, 100)
        self.assertEqual((t.offset, t.span), (35, 50))
        QTest.mousePress(t, Qt.MiddleButton, Qt.NoModifier, QPoint(450, 90))
        QTest.mouseMove(t, QPoint(550, 90))
        QTest.mouseRelease(t, Qt.MiddleButton, Qt.NoModifier, QPoint(550, 90))
        self.assertEqual((t.offset, t.span), (30, 50))
        QTest.mouseClick(bar, Qt.RightButton, Qt.NoModifier, QPoint(500, 10))
        self.assertEqual((t.offset, t.zoom), (0, 1))
        t.set_zoom(30)
        QTest.mouseDClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(500, 10))
        self.assertEqual((t.offset, t.zoom), (0, 1))
        self.assertEqual(bar.height(), 20)

    def test_coincident_highlights_have_separate_hits(self):
        t = self.timeline
        t.markers = [(50, 'Marker', 'Win'), (50, 'Screenshot', 'Still')]
        self.assertEqual(t.marker_at(t.x(50), 25)[2], 'Win')
        self.assertEqual(t.marker_at(t.x(50), 38)[2], 'Still')

    def test_compare_aligned_zoom_and_split(self):
        a = QImage(800, 400, QImage.Format_RGB32)
        b = QImage(400, 200, QImage.Format_RGB32)
        a.fill(Qt.red)
        b.fill(Qt.blue)
        canvas = Canvas(a, b)
        canvas.resize(400, 200)
        canvas.set_zoom(2)
        image = canvas.grab().toImage()
        self.assertEqual(image.pixelColor(75, 50), QColor(Qt.red))
        self.assertEqual(image.pixelColor(325, 50), QColor(Qt.blue))
        QTest.mousePress(canvas, Qt.MiddleButton, Qt.NoModifier, QPoint(200, 100))
        QTest.mouseMove(canvas, QPoint(215, 105))
        QTest.mouseRelease(canvas, Qt.MiddleButton, Qt.NoModifier, QPoint(215, 105))
        self.assertEqual(canvas.pan, QPointF(15, 5))
        self.assertEqual(canvas.split, 50)
        canvas.split = 100
        self.assertEqual(canvas.grab().toImage().pixelColor(325, 50), QColor(Qt.red))
        canvas.close()

    def test_play_export_reports_errors_and_allows_retry(self):
        from steam_saver.share import ShareDialog

        def run(work, done, fail):
            done(work(None))

        self.timeline.start_job = run
        with tempfile.TemporaryDirectory() as work, patch('steam_saver.share.open_video') as play:
            path = Path(work) / 'Demo clip.mp4'
            path.touch()
            dialog = ShareDialog(self.timeline, path)
            play.side_effect = [False, True, False]
            dialog.play_button.click()
            play.assert_called_once_with(path)
            self.assertIn('Open folder', dialog.status.text())
            self.assertTrue(dialog.play_button.isEnabled())
            dialog.play_button.click()
            self.assertIn('default video player', dialog.status.text())
            path.unlink()
            dialog.play_button.click()
            self.assertIn('moved or deleted', dialog.status.text())
            dialog.close()


class DesktopTests(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'Linux only')
    def test_bundled_video_uses_system_libraries_and_fallback(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'Demo (1) # &.mp4'
            path.touch()
            with (
                patch.object(desktop.sys, 'platform', 'linux'),
                patch.object(desktop.sys, 'frozen', True, create=True),
                patch.object(desktop.sys, '_MEIPASS', '/bundle', create=True),
                patch.dict(
                    os.environ,
                    LD_LIBRARY_PATH='/bundle',
                    LD_LIBRARY_PATH_ORIG='/host',
                    QT_PLUGIN_PATH='/bundle/qt:/system/qt',
                    QML2_IMPORT_PATH='/bundle/qml',
                ),
                patch.object(desktop.subprocess, 'Popen') as launch,
            ):
                launch.return_value.wait.side_effect = [1, 0]
                self.assertTrue(desktop.open_video(path))
                self.assertEqual(
                    [c.args[0] for c in launch.call_args_list],
                    [['gio', 'open', str(path)], ['xdg-open', str(path)]],
                )
                for call in launch.call_args_list:
                    env = call.kwargs['env']
                    self.assertEqual(env['LD_LIBRARY_PATH'], '/host')
                    self.assertEqual(env['QT_PLUGIN_PATH'], '/system/qt')
                    self.assertNotIn('QML2_IMPORT_PATH', env)
                self.assertEqual(os.environ['LD_LIBRARY_PATH'], '/bundle')
                launch.reset_mock()
                del os.environ['LD_LIBRARY_PATH_ORIG']
                launch.return_value.wait.side_effect = subprocess.TimeoutExpired('gio', 1)
                self.assertTrue(desktop.open_video(path))
                launch.assert_called_once()
                self.assertNotIn('LD_LIBRARY_PATH', launch.call_args.kwargs['env'])
                launch.side_effect = FileNotFoundError()
                self.assertFalse(desktop.open_video(path))

    def test_video_uses_native_handler_on_windows(self):
        with (
            patch.object(desktop.sys, 'platform', 'win32'),
            patch.object(desktop.QDesktopServices, 'openUrl', return_value=True) as launch,
            tempfile.TemporaryDirectory() as work,
        ):
            path = Path(work) / 'Video with spaces.mp4'
            self.assertFalse(desktop.open_video(path))
            launch.assert_not_called()
            path.touch()
            self.assertTrue(desktop.open_video(path))
            self.assertEqual(Path(launch.call_args.args[0].toLocalFile()), path)

    @unittest.skipIf(os.name == 'nt', 'Linux only')
    def test_linux_terminal_preserves_path(self):
        path = Path('/recording folder')
        with (
            patch.dict(os.environ, TERMINAL='kitty'),
            patch.object(desktop.shutil, 'which', return_value='kitty'),
            patch.object(desktop.subprocess, 'Popen') as launch,
        ):
            self.assertTrue(desktop.open_terminal(path))
            launch.assert_called_once_with(['kitty'], cwd=path, start_new_session=True)

    def test_windows_launchers(self):
        with patch.object(desktop.sys, 'platform', 'win32'), patch.object(desktop, 'launch') as launch:
            path = Path('/recording folder')
            desktop.open_folder(path)
            self.assertEqual(launch.call_args.args[0][0], ['explorer.exe', str(path)])
            desktop.open_terminal(path)
            self.assertEqual(launch.call_args.args[0][0], ['wt.exe', '-d', str(path)])
