"""Small shared UI helpers for Fungus Launcher dialogs."""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable, Sequence

import gi  # type: ignore

gi.require_version("Gtk", "3.0")

from gi.repository import Gtk  # type: ignore

from fungus.dispatcher import GtkDispatcher


def run_blocking(
    dispatcher: GtkDispatcher,
    blocker_parent: Gtk.Window,
    sensitive_widgets: Sequence[Gtk.Widget],
    cmd: list[str],
    on_finished: Callable[[], None] | None = None,
) -> Gtk.Window:
    """Run *cmd* in a worker thread behind an invisible modal blocker window.

    The blocker is an undecorated modal window transient for
    *blocker_parent*: it swallows input while the child process runs, without
    pretending to be a progress dialog.  When the child exits, the dispatcher
    re-enables *sensitive_widgets*, destroys the blocker and then runs
    *on_finished* on the main thread.

    Parameters
    ----------
    dispatcher : GtkDispatcher
        Marshals the worker thread's follow-up work onto the GTK main loop.
    blocker_parent : Gtk.Window
        Transient parent for the blocker.
    sensitive_widgets : sequence of Gtk.Widget
        Widgets to set sensitive again once the child has exited.
    cmd : list of str
        The command to run, as an argv list.
    on_finished : callable, optional
        Main-thread work to run after the windows are re-enabled.

    Returns
    -------
    Gtk.Window
        The blocker, so the caller can destroy it early (e.g. if the owning
        dialog is closed while the child still runs).

    Notes
    -----
    The blocker is created and stored *before* the thread starts.  The four
    copies this replaced assigned it after ``Thread.start()``, so a child that
    exited immediately could reach ``blocking_window`` before it existed.
    """
    blocker = Gtk.Window()
    blocker.set_transient_for(blocker_parent)
    blocker.set_decorated(False)
    blocker.set_modal(True)

    def run_command() -> None:
        process = subprocess.Popen(cmd)
        process.wait()

        for widget in sensitive_widgets:
            dispatcher.submit(widget.set_sensitive, True)
        dispatcher.submit(blocker.destroy)
        if on_finished is not None:
            dispatcher.submit(on_finished)

    threading.Thread(target=run_command).start()
    return blocker
