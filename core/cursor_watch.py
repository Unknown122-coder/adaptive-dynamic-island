"""Knowing where the cursor is without taking it.

The island needs to react to the pointer while letting clicks fall
through to whatever is underneath. Windows will not do both: the
extended style that makes a window ignore clicks
(``WS_EX_TRANSPARENT``) also stops it receiving hover, so a
click-through island is blind and can never decide to come back.

The usual fix is a global low-level mouse hook. That works, and it is
the wrong tool here: such a hook sees every click and every scroll
everywhere on the machine, which is an enormous amount of access to
take for the sake of fading a pill. Reading the pointer position is a
far smaller ask, and it is all the island actually needs.

So this polls ``GetCursorPos``. The call costs around a microsecond,
and at sixteen reads a second the whole watcher is lost in the noise of
the measurement. It learns nothing about clicks, keys or window
contents.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QObject, QPoint, QRect, QTimer, Signal

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
_user32.GetCursorPos.restype = wintypes.BOOL

DEFAULT_INTERVAL_MS = 60
DEFAULT_DWELL_MS = 500
# How far the pointer may drift and still count as held still. A few
# pixels of hand tremor should not cancel a deliberate pause.
DEFAULT_TOLERANCE_PX = 4


def cursor_position() -> QPoint | None:
    point = wintypes.POINT()
    if not _user32.GetCursorPos(ctypes.byref(point)):
        return None
    return QPoint(int(point.x), int(point.y))


class CursorWatcher(QObject):
    """Reports the pointer entering, resting in, and leaving a rectangle.

    ``dwelled`` is the interesting one. It separates "the cursor crossed
    this on its way somewhere" from "the user stopped here and means it",
    which is the whole difference between an island that is in the way
    and one that is not.
    """

    entered = Signal()
    left = Signal()
    dwelled = Signal()

    def __init__(
        self,
        interval_ms: int = DEFAULT_INTERVAL_MS,
        dwell_ms: int = DEFAULT_DWELL_MS,
        tolerance_px: int = DEFAULT_TOLERANCE_PX,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._rect = QRect()
        self._inside = False
        self._dwell_ms = max(0, int(dwell_ms))
        self._tolerance = max(0, int(tolerance_px))
        self._anchor: QPoint | None = None
        self._still_for_ms = 0
        self._dwell_sent = False

        self._timer = QTimer(self)
        self._timer.setInterval(max(16, int(interval_ms)))
        self._timer.timeout.connect(self._tick)

    # ---- control ---------------------------------------------------------

    def set_rect(self, rect: QRect) -> None:
        """The region to watch, in global screen coordinates."""
        self._rect = QRect(rect)

    def set_dwell(self, milliseconds: int) -> None:
        self._dwell_ms = max(0, int(milliseconds))

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._reset()

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    @property
    def inside(self) -> bool:
        return self._inside

    def _reset(self) -> None:
        self._inside = False
        self._anchor = None
        self._still_for_ms = 0
        self._dwell_sent = False

    # ---- polling ---------------------------------------------------------

    def _tick(self) -> None:
        position = cursor_position()
        if position is not None:
            self._tick_at(position)

    def _tick_at(self, position: QPoint) -> None:
        """One poll against a known position.

        Split out from :meth:`_tick` so the state machine can be tested by
        feeding it a path, rather than by moving the user's real pointer.
        """
        if self._rect.isEmpty():
            return

        inside = self._rect.contains(position)
        if inside and not self._inside:
            self._inside = True
            self._anchor = position
            self._still_for_ms = 0
            self._dwell_sent = False
            self.entered.emit()
        elif not inside and self._inside:
            self._reset()
            self.left.emit()
            return

        if not inside or self._dwell_sent:
            return

        # Accumulate time only while the pointer is effectively still.
        if self._anchor is not None and (
            abs(position.x() - self._anchor.x()) > self._tolerance
            or abs(position.y() - self._anchor.y()) > self._tolerance
        ):
            self._anchor = position
            self._still_for_ms = 0
            return

        self._still_for_ms += self._timer.interval()
        if self._still_for_ms >= self._dwell_ms:
            self._dwell_sent = True
            self.dwelled.emit()
