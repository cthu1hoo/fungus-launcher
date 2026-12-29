#!/usr/bin/python3
"""GTK adapter for game launching.

All Gtk/Glib/D-Bus coupling lives here.  For pure business logic, see
``fungus.game_launcher.GameLauncher``.
"""

from __future__ import annotations

import os
import sys

import gi  # type: ignore

gi.require_version("Gtk", "3.0")

from gi.repository import Gtk, GLib  # type: ignore

from fungus.game_launcher import (
    GameLauncher,
    LauncherCallbacks,
    LaunchHandle,
    install_signal_handlers,
    run_winetricks as _run_winetricks,
)
from fungus.splash_window import SplashWindow
from fungus.dialogs import (
    SandboxWarningDialog,
    create_error_dialog,
)
from fungus.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# GTK-specific error dialog helpers
# ---------------------------------------------------------------------------


def _show_error_dialog_steam_runtime() -> None:
    create_error_dialog(
        title="Fungus Launcher",
        primary="The UMU Steam Runtime directory was not found.",
        secondary=(
            "Games using UMU-Launcher will not be able to run. "
            "Please open Settings → UMU-Launcher and update the runtime."
        ),
        quit_app=True,
    )


def _show_error_dialog_no_proton() -> None:
    create_error_dialog(
        title="Fungus Launcher",
        primary="No Proton version is installed.",
        secondary="Please install one via Settings → Proton Manager.",
        quit_app=True,
    )


def _show_error_dialog_proton_path(protonpath: str) -> None:
    create_error_dialog(
        title="Fungus Launcher",
        primary=f"{protonpath} was not found.",
        secondary="Please install it or use another Proton version.",
        quit_app=True,
    )


def _show_spawn_error(error_msg: str) -> None:
    create_error_dialog(
        title="Fungus Launcher",
        primary="The game runner could not be started.",
        secondary="Check the terminal output for details.",
        error_text=error_msg,
        quit_app=True,
    )


# ---------------------------------------------------------------------------
# handle_command — main entry point
# ---------------------------------------------------------------------------


class _LaunchSession:
    """One game launch: the splash window, the UI callbacks, the process watches.

    ``handle_command`` used to be ~170 lines of nested closures sharing a
    ``splash_container = [None]`` mutable cell, because the callbacks had to be
    defined before the splash window existed.  As a class the splash is built in
    the constructor, so every callback can rely on it — and the "splash is
    missing" branches those closures carried turned out to be unreachable: no
    callback could fire before ``launcher.start()`` (CLEANUP.md 4.3).
    """

    def __init__(self, game, igpu: bool = False, network: bool = False,
                 terminal: bool = False) -> None:
        self.game = game
        self.igpu = igpu
        self.network = network
        self.terminal = terminal
        self.splash = SplashWindow(game.title or game.gameid or "", self.close_splash)
        self.launcher: GameLauncher | None = None

    # ── UI callbacks handed to GameLauncher ─────────────────────────

    def on_output_line(self, line: str, is_stderr: bool) -> None:
        color = "#e06c75" if is_stderr else None  # soft red for stderr
        GLib.idle_add(lambda: self.splash.append_output(line, color=color))

    def on_error(self, msg: str) -> None:
        log.error("GameLauncher error: %s", msg)

    def on_process_exit(self) -> None:
        log.debug("on_process_exit: destroying splash and quitting GTK")
        GLib.idle_add(self.splash.on_process_exit)
        GLib.idle_add(Gtk.main_quit)

    def on_process_fail(self, exit_code: int) -> None:
        log.debug("on_process_fail: exit_code=%d", exit_code)
        GLib.idle_add(self.splash.show_error, exit_code)

    def on_sandbox_warning(self, exec_path: str, valid_dirs: list[str]) -> None:
        GLib.idle_add(SandboxWarningDialog, exec_path, valid_dirs)

    def on_steam_runtime_missing(self) -> None:
        GLib.idle_add(_show_error_dialog_steam_runtime)

    def on_proton_missing(self) -> None:
        GLib.idle_add(_show_error_dialog_no_proton)

    def on_proton_path_missing(self, protonpath: str) -> None:
        GLib.idle_add(_show_error_dialog_proton_path, protonpath)

    def on_spawn_error(self, error_msg: str) -> None:
        GLib.idle_add(_show_spawn_error, error_msg)

    def close_splash(self) -> None:
        """Hide the splash once a game-running signal appears in the output."""
        log.debug("close_splash: scheduling splash close")
        GLib.idle_add(self.splash.close)

    def callbacks(self) -> LauncherCallbacks:
        """Bundle every UI hook into the object ``GameLauncher`` expects."""
        return LauncherCallbacks(
            on_output_line=self.on_output_line,
            on_error=self.on_error,
            on_process_exit=self.on_process_exit,
            on_process_fail=self.on_process_fail,
            on_sandbox_warning=self.on_sandbox_warning,
            on_steam_runtime_missing=self.on_steam_runtime_missing,
            on_proton_missing=self.on_proton_missing,
            on_proton_path_missing=self.on_proton_path_missing,
            on_spawn_error=self.on_spawn_error,
            on_splash_close=self.close_splash,
        )

    # ── Process watches ─────────────────────────────────────────────

    def _make_io_handler(self, launcher: GameLauncher, is_stderr: bool):
        """Create an I/O line handler for the given stream."""
        def io_handler(source, condition):
            raw = source.readline()
            if raw:
                launcher.feed_output_line(raw, is_stderr=is_stderr)
            return True
        return io_handler

    def _on_child_exit(self, pid: int, condition: int) -> bool:
        """GLib child watch callback — fires when the bwrap process exits.

        Extracts the exit code from *condition* and dispatches cleanup
        appropriately: success (0) goes through ``on_process_exit``, a
        non-zero status through ``on_process_fail``.
        """
        if os.WIFEXITED(condition):
            exit_code = os.WEXITSTATUS(condition)
        elif os.WIFSIGNALED(condition):
            exit_code = -os.WTERMSIG(condition)
        else:
            exit_code = condition

        log.debug(
            "_on_child_exit: pid=%d condition=%d -> exit_code=%d",
            pid, condition, exit_code,
        )
        if self.launcher is not None:
            self.launcher.cleanup(exit_code)
        return False

    def attach_process_watches(self, launcher: GameLauncher, handle: LaunchHandle) -> None:
        """Watch the child's output streams and its exit status."""
        process = handle.process
        if process is None:  # pragma: no cover - guarded by the caller
            return

        GLib.io_add_watch(
            process.stdout, GLib.PRIORITY_LOW, GLib.IO_IN,
            self._make_io_handler(launcher, False),
        )
        GLib.io_add_watch(
            process.stderr, GLib.PRIORITY_LOW, GLib.IO_IN,
            self._make_io_handler(launcher, True),
        )
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, handle.pid, self._on_child_exit)

    # ── Run ─────────────────────────────────────────────────────────

    def run(self) -> None:
        """Show the splash, start the game, and run the GTK main loop."""
        self.splash.show()

        launcher = GameLauncher(
            self.game, igpu=self.igpu, network=self.network,
            terminal=self.terminal, callbacks=self.callbacks(),
        )
        self.launcher = launcher

        # This process (fungus-run) owns the game process, so it is the right
        # place to take over SIGUSR1 / SIGTERM (CLEANUP.md 4.2).
        install_signal_handlers(launcher)

        handle: LaunchHandle = launcher.start()

        # A handle with process=None means validation failed; the matching error
        # dialog has already been scheduled through the callbacks.
        if handle.process is not None:
            self.attach_process_watches(launcher, handle)

        # The child watch above owns the process lifecycle.  Nothing here may
        # call wait() on the child: that would reap it and prevent GLib's child
        # watch from firing (glib docs: waitid ECHILD when child already reaped).
        Gtk.main()

        sys.exit(0)


def handle_command(
    game,
    cmd_override: str | None = None,
    igpu: bool = False,
    network: bool = False,
    terminal: bool = False,
) -> None:
    """Entry point: launch winetricks or the game."""
    # ── Unsandboxed winetricks path ───────────────────────────────
    if cmd_override == "winetricks":
        _run_winetricks(game)
        return

    if cmd_override:
        game.path = cmd_override
        game.game_arguments = ""

    _LaunchSession(game, igpu=igpu, network=network, terminal=terminal).run()
