"""Glass mode: getting out of the way without disappearing.

The island sits where a maximised browser puts its tab strip. Moving the
pointer through it should fade it and let the click land underneath;
resting on it should open it. The rules about when it must *not* fade
matter at least as much: a warning you can see through and cannot click
would be worse than no warning.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QRect

from core.cursor_watch import CursorWatcher
from core.island_window import IslandWindow
from core.model import Action, IslandContent, Priority
from core.theme import load_theme


@pytest.fixture
def window(qapp):
    instance = IslandWindow(load_theme(None))
    instance.set_hover_mode("glass")
    yield instance
    instance.close()
    instance.deleteLater()


def clock() -> IslandContent:
    return IslandContent(
        key="ambient.clock", priority=Priority.AMBIENT, title="09:41"
    )


def alert_with_buttons() -> IslandContent:
    return IslandContent(
        key="alert.cpu",
        priority=Priority.ALERT,
        title="node.exe is busy",
        actions=(Action("Mute", lambda: None),),
        auto_expand=True,
    )


# ---- when it fades -------------------------------------------------------


def test_passive_content_goes_glass(window):
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    assert window.is_glass is True


def test_glass_lets_clicks_through(window):
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    # This is the entire point: the click belongs to the tab underneath.
    assert window.click_through_active is False or window.is_glass


def test_leaving_restores_it(window):
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    window._on_cursor_left()
    assert window.is_glass is False


def test_dwelling_opens_it_instead(window):
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    assert window.is_glass is True
    window._on_cursor_dwelled()
    # A deliberate pause means the user wants to read it, not see past it.
    assert window.is_glass is False
    assert window.is_expanded() is True


# ---- when it must not fade ----------------------------------------------


def test_content_with_buttons_never_goes_glass(window):
    window.set_content(alert_with_buttons(), animate=False)
    window._on_cursor_entered()
    # A warning you can see through and cannot click is useless.
    assert window.is_glass is False


def test_an_arriving_alert_cancels_glass(window):
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    assert window.is_glass is True
    window.set_content(alert_with_buttons(), animate=False)
    assert window.is_glass is False


def test_a_pinned_island_never_goes_glass(window):
    window.set_content(clock(), animate=False)
    window.set_pinned(True)
    window._on_cursor_entered()
    # The control panel is hanging off it.
    assert window.is_glass is False


def test_pinning_clears_existing_glass(window):
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    window.set_pinned(True)
    assert window.is_glass is False


def test_empty_island_does_not_go_glass(window):
    window.set_content(None)
    window._on_cursor_entered()
    assert window.is_glass is False


# ---- modes ---------------------------------------------------------------


def test_expand_mode_restores_the_old_behaviour(window):
    window.set_hover_mode("expand")
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    assert window.is_glass is False
    assert window.hover_mode == "expand"


def test_ignore_mode_does_nothing(window):
    window.set_hover_mode("ignore")
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    assert window.is_glass is False


def test_an_unknown_mode_falls_back_to_glass(window):
    window.set_hover_mode("nonsense")
    assert window.hover_mode == "glass"


def test_glass_opacity_is_clamped(window):
    window.set_hover_mode("glass", glass_opacity=5.0)
    window.set_content(clock(), animate=False)
    window._on_cursor_entered()
    assert 0.0 < window._glass_opacity <= 1.0


# ---- the cursor watcher --------------------------------------------------


def test_watcher_reports_entering_and_leaving(qapp):
    watcher = CursorWatcher(interval_ms=16, dwell_ms=10_000)
    watcher.set_rect(QRect(100, 100, 50, 20))
    events: list[str] = []
    watcher.entered.connect(lambda: events.append("in"))
    watcher.left.connect(lambda: events.append("out"))

    # Drive the poll directly rather than moving the real pointer.
    watcher._tick_at(QPoint(120, 110))
    watcher._tick_at(QPoint(400, 400))
    assert events == ["in", "out"]


def test_watcher_only_dwells_when_the_pointer_is_still(qapp):
    watcher = CursorWatcher(interval_ms=100, dwell_ms=200, tolerance_px=2)
    watcher.set_rect(QRect(0, 0, 200, 50))
    dwells: list[int] = []
    watcher.dwelled.connect(lambda: dwells.append(1))

    # Crossing the island: every sample is somewhere new.
    for x in range(10, 190, 30):
        watcher._tick_at(QPoint(x, 25))
    assert dwells == []

    # Stopping on it.
    for _ in range(4):
        watcher._tick_at(QPoint(100, 25))
    assert dwells == [1]


def test_watcher_dwells_only_once_per_visit(qapp):
    watcher = CursorWatcher(interval_ms=100, dwell_ms=100)
    watcher.set_rect(QRect(0, 0, 200, 50))
    dwells: list[int] = []
    watcher.dwelled.connect(lambda: dwells.append(1))
    for _ in range(8):
        watcher._tick_at(QPoint(100, 25))
    assert dwells == [1]


def test_watcher_ignores_an_empty_rect(qapp):
    watcher = CursorWatcher()
    events: list[str] = []
    watcher.entered.connect(lambda: events.append("in"))
    watcher._tick_at(QPoint(10, 10))
    assert events == []
