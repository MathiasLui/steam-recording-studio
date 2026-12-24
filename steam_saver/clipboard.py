"""Editor-local clipboard and click-to-place previews for timeline items."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QWidget

from .edit import Section, timecode
from .placement import adjacent_position, copy_item, key_position, place_section, section_position


class TimelineClipboard(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.timeline = window.timeline
        self.saved = self.pending = None
        self.timeline.viewChanged.connect(self.refresh)

    def reset(self):
        self.cancel()
        self.saved = None

    def cancel(self):
        if self.pending is None:
            return
        QApplication.instance().removeEventFilter(self)
        self.pending = None
        t = self.timeline
        t.copy_keys, t.copy_bounds = (), None
        t.unsetCursor()
        t.hint.emit('')
        t.update()

    def selected(self):
        t = self.timeline
        if not self.window.edit or t.drag or not t.isEnabled():
            return None
        if t.key_mode and not t.selected_keys:
            return None
        return copy_item(self.window.edit, t.selected_keys, t.active)

    def copy(self):
        item = self.selected()
        if item is not None:
            self.saved = item
            text = 'Section copied' if isinstance(item, Section) else 'Crop keys copied'
            self.window.statusBar().showMessage(text, 2000)

    def locate(self, item, point=None):
        w = self.window
        if isinstance(item, Section):
            spaces = w.edit.excluded()
            if point is None:
                return adjacent_position(spaces, item)
            return section_position(spaces, item.end - item.start, point, trim=True)
        if not w.edit.portrait:
            return None
        clips = w.edit.sections
        if point is None:
            point = item.keys[-1][0] + self.timeline.frame
            clips = [s for s in clips if s.start <= item.keys[0][0] < s.end]
        frames = w.current_window.frames if w.current_window and not w.switching else ()
        return key_position(clips, item, point, self.timeline.frame, frames)

    def paste(self):
        t = self.timeline
        if not self.saved or t.drag or not self.window.edit or not t.isEnabled():
            return
        point = t.time(t.mapFromGlobal(QCursor.pos()).x())
        location = self.locate(self.saved, point)
        if location:
            self.commit(self.saved, location)
        else:
            self.window.statusBar().showMessage('No room to paste here.', 3000)

    def duplicate(self):
        item = self.selected()
        if item is None:
            return
        location = self.locate(item)
        if location is None:
            self.window.statusBar().showMessage('No room to duplicate here.', 3000)
            return
        self.window.player.pause()
        self.pending = item
        self.pointer = self.timeline.mapFromGlobal(QCursor.pos()).x()
        self.timeline.setCursor(Qt.CrossCursor)
        self.preview(location)
        QApplication.instance().installEventFilter(self)

    def preview(self, location):
        t = self.timeline
        self.location = location
        if isinstance(self.pending, Section):
            t.copy_bounds = location
            start = location[0]
        else:
            _, start = location
            t.copy_keys = self.pending.times(start)
        t.hint.emit(f'Copy at {timecode(start, True)}. Click to place or right-click to cancel.')
        t.update()

    def refresh(self):
        if self.pending is not None:
            location = self.locate(self.pending, self.timeline.time(self.pointer))
            if location:
                self.preview(location)
            else:
                self.cancel()

    def eventFilter(self, obj, event):
        kind = event.type()
        t = self.timeline
        if kind == QEvent.MouseMove and obj is t:
            self.pointer = event.position().x()
            self.refresh()
            return True
        if kind == QEvent.MouseButtonPress and isinstance(obj, QWidget):
            if event.button() == Qt.LeftButton and obj is t:
                if self.pointer != event.position().x():
                    self.pointer = event.position().x()
                    self.refresh()
                if self.pending is not None:
                    item, location = self.pending, self.location
                    self.cancel()
                    self.commit(item, location)
                return True
            self.cancel()
            return event.button() == Qt.RightButton
        if kind == QEvent.ShortcutOverride and event.key() == Qt.Key_Escape:
            event.accept()
            return True
        if kind == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.cancel()
            return True
        if (
            kind == QEvent.Shortcut
            or (kind == QEvent.WindowDeactivate and obj is self.window)
            or (kind == QEvent.Hide and obj is t)
        ):
            self.cancel()
        return False

    def commit(self, item, location):
        w = self.window
        t = self.timeline
        with w.changing():
            if isinstance(item, Section):
                index = place_section(w.edit, item, location)
                w.focus_section(index)
                t.reveal(location[0])
            else:
                clip, start = location
                keys = item.insert(clip, start)
                t.selected_keys = set(keys)
                t.key_anchor = keys[0]
                w.crop_panel.changed()
                w.crop_panel.pick_key(keys[0], Qt.NoModifier)
