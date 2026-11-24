"""Small shared UI helpers for Fungus Launcher dialogs."""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable, Iterable, Sequence

import gi  # type: ignore

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")

from gi.repository import Gdk, Gtk  # type: ignore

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


class EnvVarList(Gtk.ScrolledWindow):
    """An editable single-column list of environment-variable lines.

    Owns a ``Gtk.ListStore(str)`` that always keeps exactly one trailing empty
    row (so the user can always type a new entry), an editable ellipsizing cell
    renderer, ``Delete``-key removal that never removes that trailing row, and
    a tooltip revealing the full text of a truncated row.

    The Settings dialog and the Add/Edit game dialog each carried a private copy
    of all of this (CLEANUP.md 3.5).
    """

    def __init__(self, min_content_height: int = 130) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.set_min_content_height(min_content_height)

        self.liststore = Gtk.ListStore(str)
        self.liststore.append([""])

        self.treeview = Gtk.TreeView(model=self.liststore)
        self.treeview.set_has_tooltip(True)
        self.treeview.set_headers_visible(False)
        self.treeview.connect("query-tooltip", self._on_query_tooltip)
        self.treeview.connect("key-press-event", self._on_key_press)

        renderer = Gtk.CellRendererText()
        renderer.set_property("editable", True)
        renderer.set_property("ellipsize", 3)  # PANGO_ELLIPSIZE_END
        renderer.connect("edited", self._on_cell_edited)

        self.treeview.append_column(Gtk.TreeViewColumn("", renderer, text=0))
        self.add(self.treeview)

    # ── Public API ────────────────────────────────────────────────

    def get_values(self) -> list[str]:
        """Return the non-empty rows; the trailing empty row is excluded."""
        return [row[0] for row in self.liststore if row[0].strip()]

    def set_values(self, values: Iterable[str]) -> None:
        """Replace every row with *values*, keeping the trailing empty row."""
        self.liststore.clear()
        for value in values:
            self.liststore.append([value])
        self.liststore.append([""])

    def adjust_rows(self) -> None:
        """Drop empty rows and re-add the single trailing empty row."""
        self.set_values(self.get_values())

    # ── Signal handlers ───────────────────────────────────────────

    def _on_cell_edited(self, renderer, path: str, text: str) -> None:
        self.liststore[path][0] = text
        self.adjust_rows()

    def _on_key_press(self, widget, event) -> bool:
        if event.keyval != Gdk.KEY_Delete:
            return False

        selection = widget.get_selection()
        model, treeiter = selection.get_selected()
        if not treeiter:
            return False

        index = model.get_path(treeiter).get_indices()[0]
        if index == len(model) - 1:
            return True  # the trailing empty row is not removable

        model.remove(treeiter)
        return True

    def _on_query_tooltip(self, widget, x, y, keyboard_mode, tooltip) -> bool:
        result = widget.get_path_at_pos(x, y)
        if result is None:
            return False

        try:
            treeiter = self.liststore.get_iter(result[0])
        except ValueError:
            return False

        value = self.liststore.get_value(treeiter, 0)
        if value.strip():
            tooltip.set_text(value)
            return True
        return False


def pad(widget, *, top: int = 0, start: int = 0, end: int = 0, bottom: int = 0) -> None:
    """Set a widget's four margins in one call (CLEANUP.md 3.8).

    The layout code used to spell the same group out two to four lines at a
    time — 141 ``set_margin_*`` calls, almost all of them ``10``.  Unset sides
    keep GTK's default of ``0``.
    """
    widget.set_margin_top(top)
    widget.set_margin_start(start)
    widget.set_margin_end(end)
    widget.set_margin_bottom(bottom)
