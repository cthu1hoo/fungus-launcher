"""Tests for the GTK main-loop dispatcher (CLEANUP.md 4.6).

These need GLib but not a display, so they run in the normal suite.
"""

from __future__ import annotations

import pytest

pytest.importorskip("gi")
from gi.repository import GLib  # type: ignore

from fungus.dispatcher import GtkDispatcher


def pumping(dispatcher: GtkDispatcher) -> int:
    """The real pump used by the application."""
    return GLib.timeout_add(50, dispatcher.pump)


class TestGtkDispatcher:
    def test_submitted_work_runs_on_pump(self):
        seen = []
        dispatcher = GtkDispatcher(pumping)
        try:
            dispatcher.submit(seen.append, "first")
            dispatcher.submit(seen.append, "second")
            assert seen == [], "submit must not run the callback inline"
            assert dispatcher.pump() is True
            assert seen == ["first", "second"]
        finally:
            dispatcher.stop()

    def test_pump_keeps_the_timeout_alive(self):
        dispatcher = GtkDispatcher(pumping)
        try:
            assert dispatcher.pump() is True
        finally:
            dispatcher.stop()

    def test_stop_removes_the_source_and_clears_pending_work(self):
        seen = []
        dispatcher = GtkDispatcher(pumping)
        dispatcher.submit(seen.append, "dropped")
        source_id = dispatcher._pump_id
        assert source_id is not None
        dispatcher.stop()
        assert dispatcher._pump_id is None
        dispatcher.pump()
        assert seen == [], "stop() must clear pending work"

    def test_dispatcher_without_a_pump_silently_drops_work(self):
        """Why the dialog fallbacks must not use a no-op pump (4.6)."""
        seen = []
        dispatcher = GtkDispatcher(lambda _: None)
        dispatcher.submit(seen.append, "lost")
        assert dispatcher._pump_id is None
        dispatcher.pump()
        assert seen == ["lost"], "manual pump still runs it, but nothing pumps it"
