"""Live modifier handling for timeline and crop resize grips."""

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication


class ResizeDrag(QObject):
    """Replay the full displacement when Alt changes, even with a stationary pointer."""

    changed = Signal(object, bool)

    def __init__(self, owner, apply):
        super().__init__(owner)
        self.changed.connect(apply)
        self.active = False

    def begin(self, modifiers):
        self.active = True
        self.delta = None
        self.alt_down = self.centered = bool(modifiers & Qt.AltModifier)
        # Keyboard focus can stay on a different widget during a mouse grab.
        QApplication.instance().installEventFilter(self)

    def update(self, delta, modifiers):
        self.delta = delta
        self.centered = self.alt_down or bool(modifiers & Qt.AltModifier)
        self.changed.emit(delta, self.centered)

    def stop(self):
        if self.active:
            QApplication.instance().removeEventFilter(self)
            self.active = False

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Hide and obj is self.parent():
            self.stop()
        elif (
            kind in (QEvent.KeyPress, QEvent.KeyRelease)
            and event.key() == Qt.Key_Alt
            and not event.isAutoRepeat()
        ):
            self.alt_down = kind == QEvent.KeyPress
            if self.delta is not None and self.alt_down != self.centered:
                self.centered = self.alt_down
                self.changed.emit(self.delta, self.centered)
        return False
