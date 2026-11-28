"""Drive the real pointer across the running island and check it behaves.

The glass behaviour cannot be verified by reasoning, because its whole
difficulty is a coordinate space: the island's rectangle is in logical
pixels and a naive pointer read answers in physical ones, which agree
only on an unscaled display. The first version of this feature mixed
them and reacted to a strip of screen two thirds of the way toward
itself, which looked like random behaviour to anyone using it.

So this moves the actual cursor to actual places and asserts what the
island does. It restores the pointer where it found it.

    .venv/Scripts/python.exe scripts/e2e_glass.py
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication

from core.cursor_watch import cursor_position
from main import Application

failures: list[str] = []
log: list[str] = []

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]


def physical_cursor() -> tuple[int, int]:
    point = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(point))
    return int(point.x), int(point.y)


def check(condition: bool, message: str) -> None:
    log.append(f"  [{'ok  ' if condition else 'FAIL'}] {message}")
    if not condition:
        failures.append(message)


class Scenario:
    def __init__(self, controller: Application) -> None:
        self.controller = controller
        self.window = controller.window
        self.origin = QCursor.pos()
        self.steps = [
            self.step_coordinate_space,
            self.step_away,
            self.step_over_the_island,
            self.step_beside_the_island,
            self.step_the_old_scaling_fault,
            self.step_dwell,
            self.step_leave,
        ]
        self.index = 0

    # ---- helpers -----------------------------------------------------

    def pill(self):
        return self.window.pill_global_rect()

    def move_to(self, point: QPoint) -> None:
        QCursor.setPos(point)

    def after(self, ms: int, fn) -> None:
        QTimer.singleShot(ms, fn)

    def next_step(self) -> None:
        self.index += 1
        if self.index >= len(self.steps):
            self.finish()
            return
        self.after(250, self.steps[self.index])

    def start(self) -> None:
        self.steps[0]()

    def finish(self) -> None:
        QCursor.setPos(self.origin)
        self.controller.shutdown()

    # ---- steps -------------------------------------------------------

    def step_coordinate_space(self) -> None:
        """The bug itself: logical rectangle against physical pointer."""
        log.append("\n1. coordinate space")
        rect = self.pill()
        target = rect.center()
        self.move_to(target)

        def verify() -> None:
            logical = cursor_position()
            physical = physical_cursor()
            ratio = QGuiApplication.primaryScreen().devicePixelRatio()
            log.append(f"  -> island pill (logical)  {rect}")
            log.append(f"  -> pointer read as        {logical}")
            log.append(f"  -> raw physical pointer   {physical}")
            log.append(f"  -> display scale          {ratio}")
            check(
                abs(logical.x() - target.x()) <= 2
                and abs(logical.y() - target.y()) <= 2,
                "the pointer reads in the same space as the island's geometry",
            )
            check(
                rect.contains(logical),
                "a pointer placed on the island reads as being on it",
            )
            if ratio != 1.0:
                check(
                    abs(physical[0] - logical.x()) > 2,
                    f"the physical read genuinely differs at {ratio}x scale, "
                    "so this test would catch the regression",
                )
            self.next_step()

        self.after(200, verify)

    def step_away(self) -> None:
        log.append("\n2. pointer far from the island")
        screen = QGuiApplication.primaryScreen().geometry()
        self.move_to(QPoint(screen.center().x(), screen.bottom() - 80))

        def verify() -> None:
            check(not self.window.is_glass, "island is solid")
            check(not self.window.is_expanded(), "island is collapsed")
            self.next_step()

        self.after(400, verify)

    def step_over_the_island(self) -> None:
        log.append("\n3. pointer moved onto the island")
        self.move_to(self.pill().center())

        def verify() -> None:
            check(self.window.is_glass, "island faded to glass")
            check(
                self.window.windowOpacity() < 0.6,
                f"window opacity dropped (now {self.window.windowOpacity():.2f})",
            )
            self.next_step()

        self.after(400, verify)

    def step_beside_the_island(self) -> None:
        """Where the reported bug actually bit: a tab near the island."""
        log.append("\n4. pointer on a browser tab beside the island")
        beside = QPoint(self.pill().left() - 140, self.pill().center().y())
        self.move_to(beside)

        def verify() -> None:
            live = self.pill()
            log.append(f"  -> pointer at {cursor_position()}, pill is {live}")
            check(
                not live.contains(cursor_position()),
                "the pointer really is outside the island",
            )
            check(
                not self.window.is_glass,
                "island stays solid when the pointer is NOT on it",
            )
            check(
                not self.window.is_expanded(),
                "and does not open itself",
            )
            self.next_step()

        self.after(600, verify)

    def step_the_old_scaling_fault(self) -> None:
        """The exact point the previous version got wrong.

        When a logical rectangle was tested against a physical pointer,
        the island falsely reacted wherever ``position * scale`` landed
        inside its rectangle. On a 150% display that is two thirds of the
        way toward the island, which is where a browser tab sits.
        """
        log.append("\n5. the point the scaling bug used to fire on")
        ratio = QGuiApplication.primaryScreen().devicePixelRatio()
        if ratio == 1.0:
            log.append("  -> display is unscaled, nothing to reproduce")
            self.next_step()
            return
        rect = self.pill()
        ghost = QPoint(
            int(rect.center().x() / ratio), max(1, int(rect.center().y() / ratio))
        )
        log.append(f"  -> moving to {ghost}, island is at {rect}")
        self.move_to(ghost)

        def verify() -> None:
            check(
                not self.window.is_glass,
                "island ignores the point the old bug reacted to",
            )
            check(
                not self.window.is_expanded(),
                "and does not open there either",
            )
            self.next_step()

        self.after(900, verify)

    def step_dwell(self) -> None:
        log.append("\n6. pointer held still on the island")
        self.move_to(self.pill().center())

        def verify() -> None:
            check(self.window.is_expanded(), "resting on it opens it")
            check(not self.window.is_glass, "and it becomes solid again")
            check(
                self.window.windowOpacity() > 0.9,
                f"opacity restored (now {self.window.windowOpacity():.2f})",
            )
            self.next_step()

        # Comfortably past the one second dwell threshold.
        self.after(2000, verify)

    def step_leave(self) -> None:
        log.append("\n7. pointer taken away again")
        screen = QGuiApplication.primaryScreen().geometry()
        self.move_to(QPoint(screen.center().x(), screen.bottom() - 80))

        def verify() -> None:
            check(not self.window.is_glass, "island is solid")
            check(
                self.window.windowOpacity() > 0.9,
                "opacity is back to normal",
            )
            check(not self.window.is_expanded(), "island collapsed again")
            self.next_step()

        self.after(1200, verify)


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    controller = Application(app)
    controller.start()

    if controller.window.hover_mode != "glass":
        print("SKIPPED: hover_mode is not 'glass'")
        return 0

    scenario = Scenario(controller)
    QTimer.singleShot(700, scenario.start)
    QTimer.singleShot(40000, scenario.finish)
    app.exec()

    print("\n".join(log))
    if failures:
        print(f"\nFAILED ({len(failures)}):")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("\nOK: glass mode verified against the real pointer.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
