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
from threading import Thread


gi.require_version("Gtk", "3.0")

from gi.repository import Gtk, GLib, GdkPixbuf  # type: ignore
from faugus.config_manager import ConfigManager
from faugus.constants import (
    envar_dir,
    faugus_notification,
    faugus_png,
    games_json,
    share_dir,
    umu_run,
)
from faugus.game_model import load_games_json, save_games_json
from faugus.path_manager import PathManager
from faugus.utils import update_games_and_config, has_proton_installed, is_executable_in_whitelist
from faugus.dialogs import SandboxWarningDialog, SteamRuntimeWarningDialog

# Path to the UMU Steam Runtime (used by umu-run)
UMU_STEAMRT_DIR = os.path.expanduser("~/.local/share/umu/steamrt3")

compatibility_dir = os.path.expanduser("~/.local/share/Steam/compatibilitytools.d")
os.makedirs(compatibility_dir, exist_ok=True)


class FaugusRun:
    # Environment variables to pass through into the sandbox
    SANDBOX_ENV_KEYS: tuple[str, ...] = (
        "DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD",
        "__VK_LAYER_NV_OPTIMUS", "__GLX_VENDOR_LIBRARY_NAME",
        "GAMEID", "LOG_DIR", "PREVENT_SLEEP",
        "PROTONFIXES_DISABLE", "WINEPREFIX",
    )

    def __init__(self, message):
        self.message = message
        self.process = None
        self.splash_window = None
        self.log_window = None
        self.text_view = None
        self.error_output = []

        self.load_config()
        signal.signal(signal.SIGUSR1, self.on_sigusr1)
        signal.signal(signal.SIGTERM, self.on_sigterm)

    def start_process(self, command):
        if self.discrete_gpu:
            os.environ["DRI_PRIME"] = "1"
            os.environ["__NV_PRIME_RENDER_OFFLOAD"] = "1"
            os.environ["__VK_LAYER_NV_OPTIMUS"] = "NVIDIA_only"
            os.environ["__GLX_VENDOR_LIBRARY_NAME"] = "nvidia"

        self.extract_env_from_message()

        self.start_time = time.time()

        os.environ["UMU_RUNTIME_UPDATE"] = "0"

        if os.environ.get("GAMEID") != "winetricks-gui":
            if (
                "umu" not in os.environ.get("GAMEID", "")
                and not (os.environ.get("GAMEID", "").isnumeric())
            ):
                os.environ["PROTONFIXES_DISABLE"] = "1"

        # Validate that the UMU Steam Runtime is available
        if not os.path.isdir(UMU_STEAMRT_DIR):
            self.close_splash_window()
            self.show_error_dialog_steam_runtime()

        # Validate that the selected Proton directory exists
        protonpath = os.environ.get("PROTONPATH")
        if protonpath:
            protonpath_path = Path(share_dir) / "Steam/compatibilitytools.d" / protonpath
            if not protonpath_path.is_dir():
                self.close_splash_window()
                if not has_proton_installed():
                    self.show_error_dialog_no_proton()
                else:
                    self.show_error_dialog(protonpath)

        env_from_file = self.load_env_from_file(envar_dir)
        if env_from_file:
            print("\n=== GLOBAL ENVIRONMENT VARIABLES ===")
            for key in sorted(env_from_file):
                print(f"{key}={env_from_file[key]}")

        print("\n=== ENVIRONMENT VARIABLES ===")
        for key in sorted(self.SANDBOX_ENV_KEYS):
            print(f"{key}={os.environ.get(key, '')}")

        print("\n=== UMU-LAUNCHER COMMAND ===")
        print(f"{self.message}\n")

        self.execute_final_command(env_from_file)

    def build_bwrap_command(
        self,
        game_command: str,
        game_dirs: list[str],
        env_from_file: dict[str, str] | None = None,
    ) -> tuple[list[str], dict[str, str]]:
        """Construct the bwrap command and its environment variables.

        Returns a tuple of (bwrap_args_list, env_dict) where env_dict
        contains only the variables that should be set inside the sandbox.
        """
        home = Path.home()
        bwrap_args: list[str] = []
        sandbox_env: dict[str, str] = {}

        # ── Sandbox namespaces ──────────────────────────────────────────
        bwrap_args.extend([
            "--die-with-parent",
            "--as-pid-1",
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
        bwrap_args.extend([
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/usr/lib", "/lib",
            "--ro-bind", "/usr/lib64", "/lib64",
            "--ro-bind", "/usr/bin", "/bin",
            "--ro-bind", "/etc", "/etc",
            "--ro-bind", "/sys", "/sys",
        ])

        # ── GAME_DIRS bind mounts ───────────────────────────────────────
        for dir_path in game_dirs:
            bwrap_args.extend(["--bind", dir_path, dir_path])

        # ── Writable / shared binds ─────────────────────────────────────
        xdg_runtime = os.environ.get("XDG_RUNTIME_DIR", "")
        if xdg_runtime:
            bwrap_args.extend(["--bind", xdg_runtime, xdg_runtime])

        bwrap_args.extend([
            "--bind", "/tmp", "/tmp",
            "--proc", "/proc",
            "--dev-bind", "/dev", "/dev",
        ])

        wineprefix = os.environ.get("WINEPREFIX", "")
        if wineprefix:
            bwrap_args.extend(["--bind", wineprefix, wineprefix])

        bwrap_args.extend([
            "--bind", str(home / ".local" / "share" / "umu"),
                       str(home / ".local" / "share" / "umu"),
            "--bind", str(home / ".local" / "share" / "Steam"),
                       str(home / ".local" / "share" / "Steam"),
            "--bind", str(home / ".local" / "share" / "faugus-launcher"),
                       str(home / ".local" / "share" / "faugus-launcher"),
            "--ro-bind", str(home / ".Xauthority"),
                         str(home / ".Xauthority"),
        ])

        # ── Config files (read-only) ────────────────────────────────────
        config_dir = Path(PathManager.user_config("faugus-launcher"))
        for cfg_file in ("games.json", "config.ini"):
            cfg_path = config_dir / cfg_file
            if cfg_path.exists():
                bwrap_args.extend(["--ro-bind", str(cfg_path), str(cfg_path)])

        # ── Final command ───────────────────────────────────────────────
        bwrap_args.extend(["/bin/bash", "-c", game_command])

        return bwrap_args, sandbox_env

    def execute_final_command(self, cmd, env_from_file):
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

        # Build GAME_DIRS from config
        valid_dirs: list[str] = []
        if self.game_directories:
            valid_dirs = [d.strip() for d in self.game_directories.split(",") if os.path.isdir(d.strip())]

        # Check whether the game executable's directory is within the whitelist
        exec_path = self._extract_executable_path(cmd)
        print(f"[sandbox-check] raw exec_path from command: {exec_path!r}")
        if exec_path and valid_dirs and not is_executable_in_whitelist(exec_path, valid_dirs):
            GLib.idle_add(
                self._show_sandbox_warning, exec_path, valid_dirs
            )

        bwrap_args, sandbox_env = self.build_bwrap_command(cmd, valid_dirs, env_from_file)

        # Merge sandbox env into a copy of the current environment
        run_env = os.environ.copy()
        run_env.update(sandbox_env)

        self.process = subprocess.Popen(
            bwrap_args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=8192,
            text=True,
            env=run_env,
        )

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

    def _show_process_error(self, exit_code: int) -> bool:
        """Show an error dialog with the last few stderr lines."""
        if not self.splash_window:
            self.show_splash_window()

        # Take the last 10 non-empty lines for brevity
        error_lines = [
            line for line in self.error_output[-10:]
            if line.strip()
        ]
        if error_lines:
            error_msg = "\n".join(error_lines)
        else:
            error_msg = "No diagnostic output available."

        self.label.set_text(
            "Process exited with code %d" % exit_code
        )
        if self.splash_window:
            self.splash_window.show_all()

        # Queue a timeout to destroy the splash after showing the error
        GLib.timeout_add_seconds(1, self._show_error_dialog, exit_code, error_msg)
        return False

    def _show_error_dialog(self, exit_code: int, error_msg: str) -> bool:
        """Show the error dialog after a brief delay."""
        if self.splash_window:
            self.splash_window.destroy()
            self.splash_window = None

        dialog = Gtk.Dialog(title="Faugus Launcher")
        dialog.set_resizable(False)
        dialog.set_icon_from_file(faugus_png)
        subprocess.Popen(["canberra-gtk-play", "-f", faugus_notification])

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
            label="The game runner terminated with exit code %d." % exit_code,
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

        # Error output details in a scrolled text view
        if error_msg and error_msg != "No diagnostic output available.":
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
        return False  # unreachable, but satisfies lint

    def show_error_dialog_no_proton(self):
        """Show error when no proton versions are installed at all."""
        dialog = Gtk.Dialog(title="Faugus Launcher")
        dialog.set_resizable(False)
        dialog.set_icon_from_file(faugus_png)
        subprocess.Popen(["canberra-gtk-play", "-f", faugus_notification])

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
        dialog = Gtk.Dialog(title="Faugus Launcher")
        dialog.set_resizable(False)
        dialog.set_icon_from_file(faugus_png)
        subprocess.Popen(["canberra-gtk-play", "-f", faugus_notification])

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

    def extract_env_from_message(self):
        if not self.message:
            return
        tokens = shlex.split(self.message, posix=True)
        new_tokens = []

        for token in tokens:
            if "=" in token:
                key, value = token.split("=", 1)

                if key.isidentifier():
                    os.environ[key] = value
                    continue

            new_tokens.append(token)

        self.message = " ".join(shlex.quote(t) for t in new_tokens)

    def load_env_from_file(self, filename=envar_dir):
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
        cfg = ConfigManager()

        self.discrete_gpu = cfg.config.get("discrete-gpu", "False") == "True"
        self.default_runner = cfg.config.get("default-runner", "")
        self.game_directories = cfg.config.get("game-directories", "").strip()

    def _extract_executable_path(self, command: str, env_from_file) -> str | None:
        """Extract the game executable path from the launch command string.

        The command looks like:
            ENV=val ENV2=val2 '/path/to/umu-run' '/path/to/game/exe' args...

        We strip environment-variable assignments and return the last
        path-like token (the game executable).
        """
        try:
            tokens = shlex.split(command, posix=True)
        except ValueError:
            return None

        print(f"[sandbox-check] raw command: {command!r}")
        print(f"[sandbox-check] shlex tokens: {tokens!r}")

        # Filter out environment-variable assignments (KEY=value)
        positional = [
            t for t in tokens
            if "=" not in t.split("/")[0] or t.startswith("/")
        ]

        print(f"[sandbox-check] positional tokens: {positional!r}")

        # The last positional token should be the game executable
        if positional:
            return positional[-1]
        return None

    def _show_sandbox_warning(self, exec_path: str, valid_dirs: list[str]) -> bool:
        """Show the sandbox whitelist warning dialog."""
        SandboxWarningDialog(exec_path, valid_dirs)
        return False  # do not repeat

    def show_splash_window(self):
        self.splash_window = Gtk.Window(title="Faugus Launcher")
        self.splash_window.set_decorated(False)
        self.splash_window.set_resizable(False)
        self.splash_window.set_default_size(280, -1)
        self.splash_window.set_icon_from_file(faugus_png)

        frame = Gtk.Frame()
        frame.set_label_align(0.5, 0.5)
        frame.set_shadow_type(Gtk.ShadowType.ETCHED_IN)

        grid = Gtk.Grid()
        grid.set_halign(Gtk.Align.CENTER)
        grid.set_valign(Gtk.Align.CENTER)
        frame.add(grid)

        image_path = faugus_png
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(image_path)

        pixbuf = pixbuf.scale_simple(75, 75, GdkPixbuf.InterpType.BILINEAR)

        image = Gtk.Image.new_from_pixbuf(pixbuf)
        image.set_margin_top(20)
        image.set_margin_start(20)
        image.set_margin_end(20)
        image.set_margin_bottom(20)
        grid.attach(image, 0, 0, 1, 1)

        self.label = Gtk.Label()
        self.label.set_margin_start(20)
        self.label.set_margin_end(20)
        self.label.set_margin_bottom(20)

        grid.attach(self.label, 0, 1, 1, 1)

        self.splash_window.add(frame)
        self.splash_window.show_all()

    def show_log_window(self):
        self.log_window = Gtk.Window(title="Winetricks Logs")
        self.log_window.set_default_size(600, 400)
        self.log_window.set_icon_from_file(faugus_png)

        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        self.text_view = Gtk.TextView()
        self.text_view.set_editable(False)
        scrolled_window.add(self.text_view)
        self.log_window.add(scrolled_window)

        self.log_window.connect("delete-event", self.on_log_window_delete_event)
        self.log_window.show_all()

    def on_output(self, source, condition):
        try:
            source.set_encoding(None)
        except Exception:
            pass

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

            self.check_game_output(clean_line)

            if os.environ.get("GAMEID") == "winetricks-gui":
                self.append_to_text_view(clean_line)
            else:
                print(line, end="")

        return True

    def check_game_output(self, clean_line):
        if (
            "Downloading" in clean_line
            or "Updating BattlEye..." in clean_line
            or "Updating Easy Anti-Cheat..." in clean_line
            or "Updating UMU-Launcher..." in clean_line
        ):
            if self.splash_window:
                self.splash_window.show_all()

        if "Updating UMU-Launcher..." in clean_line:
            self.label.set_text("Updating UMU-Launcher...")
        if "UMU-Launcher is up to date." in clean_line:
            self.label.set_text("UMU-Launcher is up to date")
        if "Updating BattlEye..." in clean_line:
            self.label.set_text("Updating BattlEye...")
        if "Updating Easy Anti-Cheat..." in clean_line:
            self.label.set_text("Updating Easy Anti-Cheat...")
        if "Components are up to date." in clean_line:
            self.label.set_text("Components are up to date")
        if "Downloading UMU-Proton" in clean_line:
            self.label.set_text("Downloading UMU-Proton...")
        if "Downloading steamrt3 (latest)" in clean_line:
            self.label.set_text("Downloading Steam Runtime...")
        if "SteamLinuxRuntime_sniper.tar.xz" in clean_line:
            self.label.set_text("Extracting Steam Runtime...")
        if "Extracting UMU-Proton" in clean_line:
            self.label.set_text("Extracting UMU-Proton...")
        if "UMU-Proton is up to date" in clean_line:
            self.label.set_text("UMU-Proton is up to date")
        if "steamrt3 is up to date" in clean_line:
            self.label.set_text("Steam Runtime is up to date")
        if "->" in clean_line and "GE-Proton" in clean_line:
            self.label.set_text("GE-Proton is up to date")
        if "->" in clean_line and "UMU-Proton" in clean_line:
            self.label.set_text("UMU-Proton is up to date")
        if "mtree is OK" in clean_line:
            self.label.set_text("Steam Runtime is up to date")

        if "Downloading GE-Proton" in clean_line:
            self.label.set_text("Downloading GE-Proton...")
        if "Extracting GE-Proton" in clean_line:
            self.label.set_text("Extracting GE-Proton...")
        if "GE-Proton is up to date" in clean_line:
            self.label.set_text("GE-Proton is up to date")
        if "Downloading Proton-EM" in clean_line:
            self.label.set_text("Downloading Proton-EM...")
        if "Extracting Proton-EM" in clean_line:
            self.label.set_text("Extracting Proton-EM...")
        if "Proton-EM is up to date" in clean_line:
            self.label.set_text("Proton-EM is up to date")

        if "network error" in clean_line:
            self.show_error_dialog(network_error=True)

        if "steamrt" in clean_line.lower() and ("not found" in clean_line.lower() or "missing" in clean_line.lower() or "error" in clean_line.lower()):
            self.show_error_dialog_steam_runtime()

        if (
            "fsync" in clean_line
            or "NTSync" in clean_line
            or "Using winetricks" in clean_line
            or "Selected GPU" in clean_line
            or "Skipping fix execution" in clean_line
            or "Executable a unix path" in clean_line
            or "status: 0" in clean_line
            or "PosixPath" in clean_line
            or "SingleInstance" in clean_line
            or "mtree is OK" in clean_line
        ):
            GLib.timeout_add_seconds(0, self.close_splash_window)

    def append_to_text_view(self, clean_line):
        if self.text_view:

            if any(
                keyword in clean_line
                for keyword in {"zenity", "Gtk-WARNING", "Gtk-Message", "pixbuf"}
            ) or not clean_line:
                return

            buffer = self.text_view.get_buffer()
            end_iter = buffer.get_end_iter()
            buffer.insert(end_iter, clean_line + "\n")
            adj = self.text_view.get_parent().get_vadjustment()
            adj.set_value(adj.get_upper() - adj.get_page_size())

    def close_splash_window(self):
        if self.splash_window:
            self.splash_window.destroy()
            self.splash_window = None

    def close_log_window(self):
        if self.log_window:
            self.log_window.destroy()
            self.log_window = None

    def on_log_window_delete_event(self, widget, event):
        return True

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
        GLib.idle_add(self.close_log_window)
        GLib.idle_add(Gtk.main_quit)

    def _kill_children(self):
        """Kill the bwrap process and all its descendants."""
        if self.process and self.process.poll() is None:
            try:
                parent = psutil.Process(self.process.pid)
                for child in parent.children(recursive=True):
                    child.kill()
                parent.kill()
            except psutil.NoSuchProcess:
                pass


def handle_command(message, command=None):
    if not message:
        print("Error: no command message provided.", file=sys.stderr)
        sys.exit(1)

    updater = FaugusRun(message)
    updater.show_splash_window()
    if command == "winetricks":
        updater.show_log_window()

    def run_process():
        updater.start_process(command)

    process_thread = Thread(target=run_process)

    def start_thread():
        process_thread.start()

    GLib.idle_add(start_thread)
    Gtk.main()

    process_thread.join()
    sys.exit(0)


def build_launch_command(game):
    # Accept both Game objects and raw dicts for backwards compatibility
    if hasattr(game, "gameid"):
        gameid = game.gameid
        path = game.path
        prefix = game.prefix
        launch_arguments = game.launch_arguments
        game_arguments = game.game_arguments
        protonfix = game.protonfix
        runner = game.runner
    else:
        gameid = game.get("gameid", "")
        path = game.get("path", "")
        prefix = game.get("prefix", "")
        launch_arguments = game.get("launch_arguments", "")
        game_arguments = game.get("game_arguments", "")
        protonfix = game.get("protonfix", "")
        runner = game.get("runner", "")

    command_parts = []

    if gameid:
        command_parts.append(f"LOG_DIR='{gameid}'")
    if protonfix:
        command_parts.append(f"GAMEID={protonfix}")
    else:
        command_parts.append(f"GAMEID={gameid}")
    if runner:
        command_parts.append(f"WINEPREFIX={shlex.quote(prefix)}")
        command_parts.append(f"PROTONPATH='{runner}'")
    else:
        command_parts.append(f"WINEPREFIX={shlex.quote(prefix)}")
    if launch_arguments:
        command_parts.append(launch_arguments)
    command_parts.append(f"'{umu_run}'")
    command_parts.append(shlex.quote(path))

    if game_arguments:
        command_parts.append(game_arguments)

    return " ".join(command_parts)


def load_game_from_json(gameid):
    for game in load_games_json(games_json):
        if game.gameid == gameid:
            return game
    return None


def main():
    from faugus.dark_theme import apply_dark_theme

    apply_dark_theme()
    update_games_and_config()

    parser = argparse.ArgumentParser(description=None)
    parser.add_argument("message", nargs="?")
    parser.add_argument("command", nargs="?", default=None)
    parser.add_argument("--game")

    args = parser.parse_args()

    if args.game:
        game = load_game_from_json(args.game)
        if not game:
            print(
                f'Error: game "{args.game}" not found in games.json.',
                file=sys.stderr,
            )
            sys.exit(1)

        launch_options = build_launch_command(game)
        handle_command(launch_options, None)
    elif args.message:
        handle_command(args.message, args.command)
    else:
        print(
            "Error: no command provided. Use --game <gameid> or pass a message.",
            file=sys.stderr,
        )
        sys.exit(1)
