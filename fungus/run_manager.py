#!/usr/bin/python3

import argparse
import dbus  # type: ignore
import gi  # type: ignore
import os
import re
import shlex
import signal
import subprocess
import psutil  # type: ignore
import sys
import time
from pathlib import Path
from threading import Thread, Event
from typing import ClassVar


gi.require_version("Gtk", "3.0")

from gi.repository import Gtk, GLib, GdkPixbuf  # type: ignore
from fungus.config_manager import ConfigManager
from fungus.constants import (
    envar_dir,
    fungus_png,
    games_json,
    share_dir,
    umu_run,
)
from fungus.game_model import Game, load_games_json, save_games_json
from fungus.path_manager import PathManager
from fungus.utils import has_proton_installed, is_executable_in_whitelist
from fungus.dialogs import SandboxWarningDialog, SteamRuntimeWarningDialog
from fungus.umu_manager import proton_to_steamrt_variant

compatibility_dir = os.path.expanduser("~/.local/share/Steam/compatibilitytools.d")
os.makedirs(compatibility_dir, exist_ok=True)


class FungusRun:
    # Environment variables to pass through into the sandbox
    SANDBOX_ENV_KEYS: tuple[str, ...] = (
        "DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD",
        "__VK_LAYER_NV_OPTIMUS", "__GLX_VENDOR_LIBRARY_NAME",
        "GAMEID", "PROTONFIXES_DISABLE", "WINEPREFIX",
    )

    # Predefined bwrap mount entries, grouped by type.
    # Each entry is a tuple: (flag, *args) — the number of args depends
    # on the flag (e.g. "--bind" takes 2, "--proc" takes 1).
    # To change a mount's access mode, simply swap the flag
    # (e.g. "--bind" ↔ "--ro-bind").
    SYSTEM_RO_BINDS: ClassVar[list[tuple[str, ...]]] = [
        ("--ro-bind", "/usr", "/usr"),
        ("--ro-bind", "/usr/lib", "/lib"),
        ("--ro-bind", "/usr/lib64", "/lib64"),
        ("--ro-bind", "/usr/bin", "/bin"),
        ("--ro-bind", "/etc", "/etc"),
        ("--ro-bind", "/sys", "/sys"),
    ]
    """Read-only system directories mapped into the sandbox."""

    SYSTEM_BINDS: ClassVar[list[tuple[str, ...]]] = [
        ("--bind", "/tmp", "/tmp"),
        ("--proc", "/proc"),
        ("--dev-bind", "/dev", "/dev"),
    ]
    """Writable or special-purpose system mounts (tmp, proc, dev)."""

    HOME_SHARED_BINDS: ClassVar[list[tuple[str, ...]]] = [
        ("--bind", str(Path.home() / ".local" / "share" / "umu"),
                        str(Path.home() / ".local" / "share" / "umu")),
        ("--bind", str(Path.home() / ".local" / "share" / "Steam"),
                        str(Path.home() / ".local" / "share" / "Steam")),
        ("--bind", str(Path.home() / ".local" / "share" / "fungus-launcher"),
                        str(Path.home() / ".local" / "share" / "fungus-launcher")),
        ("--ro-bind", str(Path.home() / ".Xauthority"),
                        str(Path.home() / ".Xauthority")),
    ]
    """User home directories shared with the sandbox (UMU runtime, Steam, launcher data, X auth)."""

    @staticmethod
    def _flatten_bwrap_args(entries: list[tuple[str, ...]]) -> list[str]:
        """Flatten a list of (flag, *args) tuples into a bwrap argument list.

        Parameters
        ----------
        entries : list[tuple[str, ...]]
            Each tuple is ``(flag, *args)`` where *flag* is a bwrap mount
            directive.  The number of positional args depends on the flag
            (e.g. ``"--bind"`` takes 2, ``"--proc"`` takes 1).

        Returns
        -------
        list[str]
            A flat list suitable for ``bwrap_args.extend(...)``, e.g.
            ``["--ro-bind", "/usr", "/usr", "--proc", "/proc", ...]``.
        """
        args: list[str] = []
        for entry in entries:
            args.extend(entry)
        return args

    def __init__(self, game: Game, igpu: bool = False):
        """Initialize with a Game and register signal handlers.

        Parameters
        ----------
        game : Game
            The game to launch.
        igpu : bool
            If True, force use of the integrated GPU regardless of the
            global discrete-GPU setting.  This is a per-invocation
            override only.
        """
        self.game = game
        self.igpu = igpu
        self.process = None
        self.splash_window = None
        self.error_output = []
        self._cleanup_event = Event()  # signals cleanup thread to stop

        self.load_config()
        self._resolve_command_path()
        signal.signal(signal.SIGUSR1, self.on_sigusr1)
        signal.signal(signal.SIGTERM, self.on_sigterm)

    def _resolve_command_path(self) -> None:
        """Resolve a simple command name (e.g. winecfg) to a full path.

        If *game.path* is already an absolute path that exists, it is left
        untouched.  Otherwise we look for it inside the Wine prefix's
        ``drive_c/windows/system32`` and ``drive_c/windows`` directories,
        trying both the bare name and ``<name>.exe``.
        """
        path = self.game.path
        if not path or (os.path.isabs(path) and os.path.isfile(path)):
            return

        prefix = self.game.prefix
        if not prefix:
            return

        search_dirs = [
            os.path.join(prefix, "drive_c", "windows", "system32"),
            os.path.join(prefix, "drive_c", "windows"),
        ]
        candidates = [path, f"{path}.exe"]

        for search_dir in search_dirs:
            for name in candidates:
                full = os.path.join(search_dir, name)
                if os.path.isfile(full):
                    self.game.path = full
                    print(f"[cmd-resolve] {path!r} -> {full!r}")
                    return

        # If nothing found, leave the path as-is — the sandbox check will
        # handle it (either allow via prefix-system-path or warn).
        print(f"[cmd-resolve] no match for {path!r} in prefix system dirs")

    def start_process(self):
        """Prepare the environment and launch the game process.

        Sets GPU/environment variables, validates the Steam Runtime
        and Proton paths, then delegates to ``execute_final_command``.

        If ``--igpu`` was passed, the global discrete-GPU setting is
        overridden and the integrated GPU is used instead.
        """
        use_discrete = self.discrete_gpu and not self.igpu
        if use_discrete:
            os.environ["DRI_PRIME"] = "1"
            os.environ["__NV_PRIME_RENDER_OFFLOAD"] = "1"
            os.environ["__VK_LAYER_NV_OPTIMUS"] = "NVIDIA_only"
            os.environ["__GLX_VENDOR_LIBRARY_NAME"] = "nvidia"

        # Resolve the effective runner once — used for runtime check and env vars
        proton_dir = self.game.runner or ""

        # Set environment variables for UMU-Launcher
        os.environ["GAMEID"] = self.game.protonfix or self.game.gameid or ""
        os.environ["WINEPREFIX"] = self.game.prefix or ""
        if proton_dir:
            os.environ["PROTONPATH"] = proton_dir

        self.start_time = time.time()

        os.environ["UMU_RUNTIME_UPDATE"] = "0"

        if (
            "umu" not in os.environ.get("GAMEID", "")
            and not (os.environ.get("GAMEID", "").isnumeric())
        ):
            os.environ["PROTONFIXES_DISABLE"] = "1"

        # Validate that the correct Steam Runtime is available for this Proton
        steamrt_dir = os.path.expanduser(
            f"~/.local/share/umu/{proton_to_steamrt_variant(proton_dir)}"
        )
        if not os.path.isdir(steamrt_dir):
            self.close_splash_window()
            self.show_error_dialog_steam_runtime()

        # Validate that the selected Proton directory exists
        protonpath = proton_dir
        if protonpath:
            protonpath_path = Path(share_dir) / "Steam/compatibilitytools.d" / protonpath
            if not protonpath_path.is_dir():
                self.close_splash_window()
                if not has_proton_installed():
                    self.show_error_dialog_no_proton()
                else:
                    self.show_error_dialog(protonpath)

        self.env_from_file = self.load_env_from_file(envar_dir)
        if self.env_from_file:
            print("\n=== GLOBAL ENVIRONMENT VARIABLES ===")
            for key in sorted(self.env_from_file):
                print(f"{key}={self.env_from_file[key]}")

        print("\n=== ENVIRONMENT VARIABLES ===")
        for key in sorted(self.SANDBOX_ENV_KEYS):
            print(f"{key}={os.environ.get(key, '')}")

        print("\n=== GAME INFORMATION ===")
        print(f"Game: {self.game.title or self.game.gameid}")
        print(f"Path: {self.game.path}")
        print(f"Runner: {self.game.runner or 'default'}")
        print(f"Prefix: {self.game.prefix}\n")

        # Start the cleanup watchdog thread (monitors for orphaned bwrap)
        self._watchdog_thread = Thread(target=self._watchdog_loop, daemon=True)
        self._watchdog_thread.start()

        self.execute_final_command()

    def build_bwrap_command(
        self,
        game: Game,
        game_dirs: list[str],
        env_from_file: dict[str, str] | None = None,
    ) -> tuple[list[str], dict[str, str]]:
        """Construct the bwrap command and its environment variables.

        Returns a tuple of (bwrap_args_list, env_dict) where env_dict
        contains only the variables that should be set inside the sandbox.
        """
        bwrap_args: list[str] = []
        sandbox_env: dict[str, str] = {}

        # ── Construct inner command from game properties ────────────────
        inner_cmd_parts: list[str] = []
        if game.protonfix:
            inner_cmd_parts.append(f"GAMEID={game.protonfix}")
        else:
            inner_cmd_parts.append(f"GAMEID={game.gameid}")
        if game.runner:
            inner_cmd_parts.append(f"WINEPREFIX={shlex.quote(game.prefix)}")
            inner_cmd_parts.append(f"PROTONPATH='{game.runner}'")
        else:
            inner_cmd_parts.append(f"WINEPREFIX={shlex.quote(game.prefix)}")
        if game.launch_arguments:
            inner_cmd_parts.append(game.launch_arguments)
        inner_cmd_parts.append(f"'{umu_run}'")
        inner_cmd_parts.append(shlex.quote(game.path))
        if game.game_arguments:
            inner_cmd_parts.append(game.game_arguments)
        inner_cmd = " ".join(inner_cmd_parts)

        # ── Sandbox namespaces ──────────────────────────────────────────
        # NOTE: We deliberately omit --as-pid-1. Without it, bwrap installs
        # a proper reaper (PID 1) inside the namespace that reaps zombies
        # and exits when the command exits. With --as-pid-1, bwrap becomes
        # PID 1 itself and can linger after the inner command finishes.
        bwrap_args.extend([
            "bwrap",
            "--die-with-parent",
            "--unshare-user",
            "--unshare-cgroup",
            "--unshare-pid",
            "--unshare-uts",
            "--unshare-net",
            "--new-session",
        ])

        # ── Environment variables from env file (base layer) ────────────
        if env_from_file:
            sandbox_env.update(env_from_file)

        # ── Environment variables to pass through (override layer) ──────
        for key in self.SANDBOX_ENV_KEYS:
            sandbox_env[key] = os.environ.get(key, "")

        for key, val in sandbox_env.items():
            bwrap_args.extend(["--setenv", key, val])

        # ── Read-only system binds ──────────────────────────────────────
        bwrap_args.extend(self._flatten_bwrap_args(self.SYSTEM_RO_BINDS))

        # ── GAME_DIRS bind mounts ───────────────────────────────────────
        for dir_path in game_dirs:
            bwrap_args.extend(["--bind", dir_path, dir_path])

        # ── Writable / shared binds ─────────────────────────────────────
        xdg_runtime = os.environ.get("XDG_RUNTIME_DIR", "")
        if xdg_runtime:
            bwrap_args.extend(["--bind", xdg_runtime, xdg_runtime])
            # Mask the SSH agent socket so the sandbox cannot reach it
            bwrap_args.extend([
                "--bind", "/dev/null",
                os.path.join(xdg_runtime, "ssh-agent.socket"),
            ])

        # ── System writable / special mounts ────────────────────────────
        bwrap_args.extend(self._flatten_bwrap_args(self.SYSTEM_BINDS))

        wineprefix = os.environ.get("WINEPREFIX", "")
        if wineprefix:
            bwrap_args.extend(["--bind", wineprefix, wineprefix])

        # ── Home shared directories ─────────────────────────────────────
        bwrap_args.extend(self._flatten_bwrap_args(self.HOME_SHARED_BINDS))

        # ── Config files (read-only) ────────────────────────────────────
        config_dir = Path(PathManager.user_config("fungus-launcher"))
        for cfg_file in ("games.json", "config.ini"):
            cfg_path = config_dir / cfg_file
            if cfg_path.exists():
                bwrap_args.extend(["--ro-bind", str(cfg_path), str(cfg_path)])

        # ── Final command ───────────────────────────────────────────────
        bwrap_args.extend(["/bin/bash", "-c", inner_cmd])

        return bwrap_args, sandbox_env

    def execute_final_command(self):
        """Build and execute the sandboxed bwrap command.

        Inhibits system sleep, validates the game executable against
        the whitelist, constructs the bwrap sandbox, and launches it
        with GLib I/O watches on stdout/stderr.
        """
        # Inhibit sleep while a game is running
        try:
            bus = dbus.SessionBus()
            portal = bus.get_object(
                "org.freedesktop.portal.Desktop",
                "/org/freedesktop/portal/desktop",
            )
            iface = dbus.Interface(portal, "org.freedesktop.portal.Inhibit")
            iface.Inhibit("", 8, {"reason": "Game is running"})
        except Exception:
            pass

        # Build GAME_DIRS from config, append the current prefix
        valid_dirs: list[str] = []
        if self.game_directories:
            valid_dirs = [d.strip() for d in self.game_directories.split(",") if os.path.isdir(d.strip())]

        prefix = os.environ.get("WINEPREFIX", "")
        if prefix and os.path.isdir(prefix):
            valid_dirs.append(prefix)

        # Check whether the game executable's directory is within the whitelist
        exec_path = self.game.path
        print(f"[sandbox-check] exec_path: {exec_path!r}")
        if exec_path and valid_dirs and not is_executable_in_whitelist(exec_path, valid_dirs):
            GLib.idle_add(
                self._show_sandbox_warning, exec_path, valid_dirs
            )

        bwrap_cmd, sandbox_env = self.build_bwrap_command(self.game, valid_dirs, self.env_from_file)

        print("\n=== FINAL BWRAP COMMAND ===")
        print(f"{bwrap_cmd}\n")

        print("\n=== FINAL SANDBOX ENV ===")
        for key in sorted(sandbox_env):
            print(f"{key}={os.environ.get(key, '')}")

        # Merge sandbox env into a copy of the current environment
        run_env = os.environ.copy()
        run_env.update(sandbox_env)

        try:
            self.process = subprocess.Popen(
                bwrap_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=8192,
                text=True,
                env=run_env,
            )
        except (FileNotFoundError, OSError) as exc:
            error_msg = (
                f"Failed to start game runner: {exc}\n"
                f"Command: {' '.join(bwrap_cmd[:5])}..."
            )
            GLib.idle_add(self._show_spawn_error, error_msg)
            return

        self.stdout_watch_id = GLib.io_add_watch(
            self.process.stdout,
            GLib.PRIORITY_LOW,
            GLib.IO_IN,
            self.on_output,
        )
        self.stderr_watch_id = GLib.io_add_watch(
            self.process.stderr,
            GLib.PRIORITY_LOW,
            GLib.IO_IN,
            self.on_output,
        )

        GLib.child_watch_add(
            GLib.PRIORITY_DEFAULT,
            self.process.pid,
            self.on_process_exit,
        )



    def show_error_dialog_steam_runtime(self):
        """Show error when UMU Steam Runtime is not available."""
        SteamRuntimeWarningDialog()
        Gtk.main_quit()
        sys.exit()

    def _show_spawn_error(self, error_msg: str) -> None:
        """Show an error dialog when the process could not be spawned."""
        if self.splash_window:
            self.splash_window.destroy()
            self.splash_window = None

        dialog = Gtk.Dialog(title="Fungus Launcher")
        dialog.set_resizable(False)
        dialog.set_icon_from_file(fungus_png)

        content_area = dialog.get_content_area()
        content_area.set_border_width(0)
        content_area.set_halign(Gtk.Align.CENTER)
        content_area.set_valign(Gtk.Align.CENTER)
        content_area.set_vexpand(True)
        content_area.set_hexpand(True)

        box_top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box_top.set_margin_start(20)
        box_top.set_margin_end(20)
        box_top.set_margin_top(20)
        box_top.set_margin_bottom(20)

        label = Gtk.Label(
            label="The game runner could not be started.",
        )
        label.set_halign(Gtk.Align.CENTER)
        label.set_line_wrap(True)
        label.set_max_width_chars(60)

        label2 = Gtk.Label(
            label="Check the terminal output for details.",
        )
        label2.set_halign(Gtk.Align.CENTER)

        box_top.pack_start(label, True, True, 0)
        box_top.pack_start(label2, True, True, 0)

        if error_msg:
            scrolled = Gtk.ScrolledWindow()
            scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            scrolled.set_min_content_height(120)
            text_view = Gtk.TextView()
            text_view.set_editable(False)
            text_view.set_cursor_visible(False)
            buffer = text_view.get_buffer()
            buffer.set_text(error_msg)
            scrolled.add(text_view)
            box_top.pack_start(scrolled, True, True, 0)

        button_ok = Gtk.Button(label="Ok")
        button_ok.set_size_request(150, -1)
        button_ok.connect("clicked", lambda w: dialog.response(Gtk.ResponseType.OK))

        box_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box_bottom.set_margin_start(10)
        box_bottom.set_margin_end(10)
        box_bottom.set_margin_bottom(10)
        box_bottom.pack_start(button_ok, True, True, 0)

        content_area.add(box_top)
        content_area.add(box_bottom)

        dialog.show_all()
        dialog.run()
        dialog.destroy()
        Gtk.main_quit()
        sys.exit()

    def _show_process_error(self, exit_code: int) -> bool:
        """Show process error in the splash window with accumulated output."""
        if not self.splash_window:
            self.show_splash_window()

        # Update label with exit code
        self.label.set_text(
            "Process exited with code %d" % exit_code
        )

        # Show accumulated stderr in the text view
        if self.error_output:
            error_text = "\n".join(self.error_output)
            self._append_output(f"\n--- stderr ({len(self.error_output)} lines) ---")
            self._append_output(error_text)

        # Reveal output view and close button
        self.scrolled_output.set_visible(True)
        self.close_button.set_visible(True)
        self.close_button.set_sensitive(True)

        return False

    def show_error_dialog_no_proton(self):
        """Show error when no proton versions are installed at all."""
        dialog = Gtk.Dialog(title="Fungus Launcher")
        dialog.set_resizable(False)
        dialog.set_icon_from_file(fungus_png)

        content_area = dialog.get_content_area()
        content_area.set_border_width(0)
        content_area.set_halign(Gtk.Align.CENTER)
        content_area.set_valign(Gtk.Align.CENTER)
        content_area.set_vexpand(True)
        content_area.set_hexpand(True)

        box_top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box_top.set_margin_start(20)
        box_top.set_margin_end(20)
        box_top.set_margin_top(20)
        box_top.set_margin_bottom(20)

        label = Gtk.Label(label="No Proton version is installed.")
        label.set_halign(Gtk.Align.CENTER)

        label2 = Gtk.Label(
            label="Please install one via Settings → Proton Manager.",
        )
        label2.set_halign(Gtk.Align.CENTER)

        box_top.pack_start(label, True, True, 0)
        box_top.pack_start(label2, True, True, 0)

        button_ok = Gtk.Button(label="Ok")
        button_ok.set_size_request(150, -1)
        button_ok.connect("clicked", lambda w: dialog.response(Gtk.ResponseType.OK))

        box_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box_bottom.set_margin_start(10)
        box_bottom.set_margin_end(10)
        box_bottom.set_margin_bottom(10)
        box_bottom.pack_start(button_ok, True, True, 0)

        content_area.add(box_top)
        content_area.add(box_bottom)

        dialog.show_all()
        dialog.run()
        dialog.destroy()
        Gtk.main_quit()
        sys.exit()

    def show_error_dialog(self, protonpath=None, network_error=False):
        """Show a generic error dialog for missing Proton or network errors."""
        dialog = Gtk.Dialog(title="Fungus Launcher")
        dialog.set_resizable(False)
        dialog.set_icon_from_file(fungus_png)

        content_area = dialog.get_content_area()
        content_area.set_border_width(0)
        content_area.set_halign(Gtk.Align.CENTER)
        content_area.set_valign(Gtk.Align.CENTER)
        content_area.set_vexpand(True)
        content_area.set_hexpand(True)

        box_top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box_top.set_margin_start(20)
        box_top.set_margin_end(20)
        box_top.set_margin_top(20)
        box_top.set_margin_bottom(20)

        if network_error:
            label = Gtk.Label(label="Internet connection error.")
            label.set_halign(Gtk.Align.CENTER)
            box_top.pack_start(label, True, True, 0)
        else:
            label = Gtk.Label(label="%s was not found." % protonpath)
            label.set_halign(Gtk.Align.CENTER)

            label2 = Gtk.Label(
                label="Please install it or use another Proton version.",
            )
            label2.set_halign(Gtk.Align.CENTER)

            box_top.pack_start(label, True, True, 0)
            box_top.pack_start(label2, True, True, 0)

        button_ok = Gtk.Button(label="Ok")
        button_ok.set_size_request(150, -1)
        button_ok.connect("clicked", lambda w: dialog.response(Gtk.ResponseType.OK))

        box_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box_bottom.set_margin_start(10)
        box_bottom.set_margin_end(10)
        box_bottom.set_margin_bottom(10)
        box_bottom.pack_start(button_ok, True, True, 0)

        content_area.add(box_top)
        content_area.add(box_bottom)

        dialog.show_all()
        dialog.run()
        dialog.destroy()
        Gtk.main_quit()
        sys.exit()

    def load_env_from_file(self, filename=envar_dir):
        """Read key=value pairs from *filename* and merge them into os.environ.

        Returns a dict of the loaded variables.  Silently returns an
        empty dict when the file does not exist.
        """
        env_from_file = {}

        try:
            with open(filename, encoding="utf-8") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line or "=" not in line:
                        continue

                    key, value = line.split("=", 1)
                    key, value = key.strip(), value.strip()

                    os.environ[key] = value
                    env_from_file[key] = value

        except FileNotFoundError:
            pass

        return env_from_file

    def load_config(self):
        """Load discrete-GPU and game-directories from config."""
        cfg = ConfigManager()

        self.discrete_gpu = cfg.get_bool("discrete-gpu", False)
        self.game_directories = cfg.get("game-directories", "").strip()

    def _watchdog_loop(self):
        """Background thread that monitors our specific bwrap process.

        Runs every 5 seconds. If the launcher subprocess has exited but
        our bwrap process (tracked by PID) is still alive, it is killed.
        Only targets our own bwrap — never indiscriminately kills bwrap.
        """
        while not self._cleanup_event.is_set():
            self._cleanup_event.wait(timeout=5.0)
            if self._cleanup_event.is_set():
                break

            # Check if our main process is still alive
            if self.process and self.process.poll() is None:
                continue  # game is still running, no action needed

            # Process has exited — check if our specific bwrap is still alive
            if self.process and self.process.pid:
                try:
                    bwrap_proc = psutil.Process(self.process.pid)
                    if bwrap_proc.is_running() and bwrap_proc.status() != psutil.STATUS_ZOMBIE:
                        print(f"[watchdog] Killing orphaned bwrap (PID {bwrap_proc.pid})")
                        bwrap_proc.kill()
                        bwrap_proc.wait(timeout=2)
                except psutil.NoSuchProcess:
                    pass  # already gone
                except psutil.TimeoutExpired:
                    pass  # give up, it'll be cleaned up by the system

    def _show_sandbox_warning(self, exec_path: str, valid_dirs: list[str]) -> bool:
        """Show the sandbox whitelist warning dialog."""
        SandboxWarningDialog(exec_path, valid_dirs)
        return False  # do not repeat

    def _kill_children(self):
        """Kill the bwrap process and all its descendants.

        Uses a two-phase approach: SIGTERM first, then SIGKILL after
        a brief timeout, to give the process tree a chance to clean up.
        """
        if self.process and self.process.poll() is None:
            try:
                parent = psutil.Process(self.process.pid)
                children = parent.children(recursive=True)

                # Phase 1: SIGTERM to all children, then parent
                for child in children:
                    try:
                        child.send_signal(signal.SIGTERM)
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                try:
                    parent.send_signal(signal.SIGTERM)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

                # Phase 2: Wait briefly, then SIGKILL stragglers
                time.sleep(0.5)
                still_alive = parent.children(recursive=True)
                try:
                    still_alive.append(parent)
                except psutil.NoSuchProcess:
                    pass

                for proc in still_alive:
                    try:
                        if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                            proc.kill()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass

                # Final wait to let zombies be reaped
                try:
                    parent.wait(timeout=2)
                except (psutil.TimeoutExpired, psutil.NoSuchProcess):
                    pass

            except psutil.NoSuchProcess:
                pass

    def show_splash_window(self):
        """Create and display the splash window with logo, title, and output view."""
        self.splash_window = Gtk.Window(title="Fungus Launcher")
        self.splash_window.set_decorated(False)
        self.splash_window.set_resizable(False)
        self.splash_window.set_default_size(840, 400)
        self.splash_window.set_icon_from_file(fungus_png)

        frame = Gtk.Frame()
        frame.set_label_align(0.5, 0.5)
        frame.set_shadow_type(Gtk.ShadowType.ETCHED_IN)

        grid = Gtk.Grid()
        grid.set_hexpand(True)
        grid.set_vexpand(True)
        grid.set_row_spacing(10)
        frame.add(grid)

        # Logo
        image_path = fungus_png
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(image_path)
        pixbuf = pixbuf.scale_simple(75, 75, GdkPixbuf.InterpType.BILINEAR)
        image = Gtk.Image.new_from_pixbuf(pixbuf)
        image.set_margin_top(20)
        image.set_margin_bottom(5)
        grid.attach(image, 0, 0, 1, 1)

        # Game title
        self.label = Gtk.Label(label=self.game.title or self.game.gameid or "")
        self.label.set_halign(Gtk.Align.CENTER)
        self.label.set_margin_bottom(5)
        grid.attach(self.label, 0, 1, 1, 1)

        # Live output text view (hidden until output arrives)
        self.output_buffer = Gtk.TextBuffer()
        self.text_view = Gtk.TextView(buffer=self.output_buffer)
        self.text_view.set_editable(False)
        self.text_view.set_cursor_visible(False)
        self.text_view.set_monospace(True)
        self.text_view.set_margin_top(5)
        self.text_view.set_margin_bottom(5)
        self.text_view.set_margin_start(10)
        self.text_view.set_margin_end(10)
        self.text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text_view.get_style_context().add_class("output-view")

        self.scrolled_output = Gtk.ScrolledWindow()
        self.scrolled_output.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.scrolled_output.set_min_content_height(120)
        self.scrolled_output.set_hexpand(True)
        self.scrolled_output.set_vexpand(True)
        self.scrolled_output.set_visible(False)
        self.scrolled_output.add(self.text_view)
        grid.attach(self.scrolled_output, 0, 2, 1, 1)

        # Close button (hidden until error)
        self.close_button = Gtk.Button(label="Close")
        self.close_button.set_sensitive(False)
        self.close_button.set_size_request(150, -1)
        self.close_button.connect("clicked", self._on_splash_close)
        grid.attach(self.close_button, 0, 3, 1, 1)

        self.splash_window.add(frame)
        self.splash_window.show_all()

    def _on_splash_close(self, _widget):
        """Close the splash window and quit the application."""
        if self.splash_window:
            self.splash_window.destroy()
            self.splash_window = None
        Gtk.main_quit()
        sys.exit(0)

    def _append_output(self, line: str) -> None:
        """Append a line to the output text buffer."""
        buf = self.output_buffer
        end = buf.get_end_iter()
        buf.insert(end, line + "\n")
        # Scroll to bottom
        self.text_view.scroll_to_iter(end, 0.0, True, 0.0, 1.0)

    def on_output(self, source, condition):
        """GLib I/O watch callback — reads lines from stdout/stderr.

        Strips ANSI escape codes, accumulates stderr for error
        reporting, and dispatches each line to the splash window
        and output heuristics.
        """
        def remove_ansi_escape(text):
            ansi_escape = re.compile(
                r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])"
            )
            return ansi_escape.sub("", text)

        raw = source.readline()

        if raw:
            if isinstance(raw, bytes):
                line = raw.decode("utf-8", errors="ignore")
            else:
                line = raw

            clean_line = remove_ansi_escape(line).strip()

            # Accumulate stderr lines for error reporting on non-zero exit
            if self.process and source is self.process.stderr and clean_line:
                self.error_output.append(clean_line)

            # Show output in splash window (io_add_watch already runs in main thread)
            self._show_output_in_splash(clean_line)

            self.check_game_output(clean_line)

            print(line, end="")

        return True

    def _show_output_in_splash(self, line: str) -> None:
        """Append a line to the splash output text view."""
        if self.splash_window and self.scrolled_output:
            self.scrolled_output.set_visible(True)
            self._append_output(line)

    def check_game_output(self, clean_line):
        """Detect when the game has started and close the splash window.

        Heuristic: certain log lines indicate the game runtime is active
        and we can safely dismiss the splash.
        """
        game_running_signals = [
            "fsync", "NTSync",
            "Selected GPU", "Skipping fix execution",
            "Executable a unix path", "status: 0",
            "PosixPath", "SingleInstance", "mtree is OK",
        ]
        if any(signal in clean_line for signal in game_running_signals):
            GLib.timeout_add_seconds(0, self.close_splash_window)

    def close_splash_window(self):
        """Destroy the splash window and reset the reference."""
        if self.splash_window:
            self.splash_window.destroy()
            self.splash_window = None

    def on_sigusr1(self, signum, frame):
        """Handle SIGUSR1: kill children, then terminate ourselves via SIGTERM."""
        self._kill_children()
        os.kill(os.getpid(), signal.SIGTERM)

    def on_sigterm(self, signum, frame):
        """Handle SIGTERM: perform full cleanup and exit."""
        self.do_process_exit()

    def on_process_exit(self, pid, condition):
        """GLib child watch callback — fires when bwrap exits.

        Checks the exit status and shows an error dialog if the
        process terminated with a non-zero exit code.
        """
        if os.WIFEXITED(condition):
            exit_code = os.WEXITSTATUS(condition)
            if exit_code != 0:
                GLib.idle_add(
                    self._show_process_error, exit_code
                )
                return False  # skip normal cleanup

        self.do_process_exit()
        return False

    def do_process_exit(self):
        """Shared cleanup: kill children, save playtime, close UI, quit."""
        # Stop the watchdog thread
        self._cleanup_event.set()

        # Kill any remaining child processes (bwrap + descendants)
        self._kill_children()

        # Save playtime
        end_time = time.time()
        runtime = int(end_time - getattr(self, "start_time", end_time))

        game_id = os.environ.get("GAMEID")

        if game_id and os.path.exists(games_json):
            try:
                games = load_games_json(games_json)
                for game in games:
                    if game.gameid == game_id:
                        game.playtime = int(game.playtime or 0) + runtime
                        break
                save_games_json(games_json, games)
            except Exception:
                pass

        GLib.idle_add(self.close_splash_window)
        GLib.idle_add(Gtk.main_quit)


def run_winetricks(game: Game) -> None:
    """Run winetricks GUI unsandboxed with the game's WINEPREFIX.

    This is a simplified execution path that skips bwrap entirely.
    Environment variables (GAMEID, WINEPREFIX, PROTONPATH) are set
    from the game entry, and ``umu-run winetricks`` is invoked
    directly (umu-run provides the Steam Runtime).
    """
    gameid = game.gameid
    prefix = game.prefix or ""
    runner = game.runner or ""

    # ── Prepare environment ──────────────────────────────────────────
    run_env = os.environ.copy()
    run_env["GAMEID"] = gameid
    run_env["WINEPREFIX"] = prefix
    if runner:
        run_env["PROTONPATH"] = runner

    # ── Build command: umu-run winetricks  ────────────────────────────
    winetricks_cmd = [umu_run, "winetricks", "--gui"]

    print(f"\n=== WINETRICKS (unsandboxed) ===")
    print(f"GAMEID={gameid}")
    print(f"WINEPREFIX={prefix}")
    if runner:
        print(f"PROTONPATH={runner}")
    print(f"Command: {' '.join(winetricks_cmd)}\n")

    # ── Launch and wait ──────────────────────────────────────────────
    start_time = time.time()
    proc = subprocess.run(winetricks_cmd, env=run_env, check=False)
    runtime = int(time.time() - start_time)

    # ── Save playtime ────────────────────────────────────────────────
    if gameid and os.path.exists(games_json):
        try:
            games = load_games_json(games_json)
            for g in games:
                if g.gameid == gameid:
                    g.playtime = int(g.playtime or 0) + runtime
                    break
            save_games_json(games_json, games)
        except Exception:
            pass

    sys.exit(proc.returncode)


def handle_command(game: Game, cmd_override: str | None = None, igpu: bool = False):
    """Entry point: launch winetricks or the game via FungusRun.

    Parameters
    ----------
    game : Game
        The game to launch.
    cmd_override : str, optional
        If given, override the game executable path.
    igpu : bool
        If True, force integrated GPU for this invocation.
    """
    # ── Special unsandboxed winetricks path ──────────────────────────
    if cmd_override == "winetricks":
        run_winetricks(game)
        return

    if cmd_override:
        game.path = cmd_override
        game.game_arguments = ""

    run = FungusRun(game, igpu=igpu)
    run.show_splash_window()

    def run_process():
        run.start_process()

    process_thread = Thread(target=run_process)

    def start_thread():
        process_thread.start()

    GLib.idle_add(start_thread)
    Gtk.main()

    process_thread.join()
    sys.exit(0)


def load_game_from_json(gameid):
    """Load a ``Game`` object from games.json by its gameid."""
    for game in load_games_json(games_json):
        if game.gameid == gameid:
            return game
    return None


def main():
    """CLI entry point — parse args, load game, and launch it."""
    from fungus.dark_theme import apply_dark_theme

    apply_dark_theme()

    parser = argparse.ArgumentParser(description=None)
    parser.add_argument("--game")
    parser.add_argument("--cmd", help="Override the game executable path")
    parser.add_argument("--igpu", action="store_true",
                        help="Force integrated GPU (overrides global discrete-GPU setting)")

    args = parser.parse_args()

    if not args.game:
        print(
            "Error: no game provided. Use --game <gameid>.",
            file=sys.stderr,
        )
        sys.exit(1)

    game = load_game_from_json(args.game)
    if not game:
        print(
            f'Error: game "{args.game}" not found in games.json.',
            file=sys.stderr,
        )
        sys.exit(1)

    handle_command(game, cmd_override=args.cmd, igpu=args.igpu)
