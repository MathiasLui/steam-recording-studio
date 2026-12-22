"""Offscreen interaction tests, using no audio device or recording library."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['QT_QPA_PLATFORMTHEME'] = 'none'
os.environ['QT_QPA_PLATFORMTHEME_QT6'] = 'none'
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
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

    def test_blender_transform_handles_and_sections(self):
        t = self.timeline
        t.configure(True, True)
        t.active = 1
        moves, seeks = [], []
        t.sectionChanged.connect(lambda *args: moves.append(args))
        t.seek.connect(seeks.append)

        def move(delta):
            point = QPointF(t.last_x + delta, OUTPUT + 4)
            self.app.sendEvent(
                t,
                QMouseEvent(
                    QEvent.MouseMove,
                    point,
                    t.mapToGlobal(point),
                    Qt.NoButton,
                    Qt.NoButton,
                    Qt.NoModifier,
                ),
            )

        def click(button, x):
            QTest.mouseClick(t, button, Qt.NoModifier, QPoint(x, OUTPUT + 5))

        click(Qt.LeftButton, 518)
        self.assertEqual(seeks, [50])
        click(Qt.RightButton, 412)
        self.assertEqual(t.target, ('start', 1))
        t.begin_transform()
        move(40)
        self.assertEqual(t.sections[1], (44, 60))
        QTest.keyClick(t, Qt.Key_Escape)
        self.assertEqual(t.sections[1], (40, 60))
        self.assertEqual(t.selection, (25, 50))
        self.assertFalse(moves)
        click(Qt.RightButton, 518)
        t.begin_transform(True)
        move(50)
        QTest.keyClick(t, Qt.Key_Return)
        self.assertEqual(moves, [(1, 35, 65)])
        t.begin_transform()
        move(100)
        click(Qt.RightButton, 520)
        self.assertEqual(t.sections[1], (35, 65))
        t.configure(True, False)
        click(Qt.LeftButton, 523)
        t.begin_transform()
        move(-50)
        click(Qt.LeftButton, 480)
        self.assertEqual(moves[-1], (1, 30, 60))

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


class DesktopTests(unittest.TestCase):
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
