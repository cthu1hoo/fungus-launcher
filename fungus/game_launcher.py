#!/usr/bin/python3
"""Core game-launch business logic (no Gtk/Glib/D-Bus).

The GTK adapter lives in ``fungus.run_manager``.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Thread, Event
from typing import ClassVar

import psutil  # type: ignore

from fungus.constants import COMPAT_TOOLS_SUBPATH, share_dir, umu_run
from fungus.game_model import Game, GameLibrary
from fungus.path_manager import PathManager
from fungus.config_manager import ConfigManager
from fungus.umu_manager import proton_to_steamrt_variant
from fungus.utils_pure import (
    has_proton_installed,
    is_executable_in_whitelist,
    split_launch_arguments,
)
from fungus.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# UI callbacks
# ---------------------------------------------------------------------------


@dataclass
class LauncherCallbacks:
    """The UI hooks ``GameLauncher`` needs, as one object (CLEANUP.md 4.4).

    ``__init__`` used to take ten keyword callbacks, which made the signature
    longer than the constructor body and forced the GTK adapter to pass a dozen
    named arguments.  Every field defaults to ``None``: a caller with no UI (a
    test, or ``fungus-run`` before the splash exists) simply omits it.
    """

    on_output_line: Callable[[str, bool], None] | None = None
    on_error: Callable[[str], None] | None = None
    on_process_exit: Callable[[], None] | None = None
    on_sandbox_warning: Callable[[str, list[str]], None] | None = None
    on_steam_runtime_missing: Callable[[], None] | None = None
    on_proton_missing: Callable[[], None] | None = None
    on_proton_path_missing: Callable[[str], None] | None = None
    on_spawn_error: Callable[[str], None] | None = None
    on_process_fail: Callable[[int], None] | None = None
    on_splash_close: Callable[[], None] | None = None


# ---------------------------------------------------------------------------
# Return type for launch
# ---------------------------------------------------------------------------


@dataclass
class LaunchHandle:
    """Handle for a launched process (for GLib watches).

    ``process`` is ``None`` when launch was skipped due to validation
    failure (missing Steam Runtime, missing Proton, spawn error).  In
    those cases the GTK adapter has already been notified via callbacks.

    ``pid`` deliberately duplicates ``process.pid`` when a process exists:
    it is ``0`` in the failure case, so callers can test ``handle.pid``
    without first unwrapping an optional ``process``.
    """

    process: subprocess.Popen | None
    pid: int


# ---------------------------------------------------------------------------
# GameLauncher — pure business logic
# ---------------------------------------------------------------------------


class GameLauncher:
    """Game-launch business logic (no Gtk/Glib/D-Bus).

    The caller (GTK adapter) provides callbacks for UI interactions.

    The sandbox built by :meth:`build_bwrap_command` is deliberately air-gapped
    (``--unshare-net``) and only sees explicitly whitelisted bind mounts.  That
    restriction is the reason this fork exists — see TESTING.md §5 before
    widening it.  The ``network`` flag lifts only the network namespace and is
    meant for explicit, per-invocation opt-ins ("Play with Network"), never as
    a default; it also shares the DNS resolver directory so name resolution
    works.
    """

    # Fallback in case a subclass (or a future code path) reads the flag
    # before load_config() has run; the config value overrides it.
    allow_x11: bool = False

    # Environment variables to pass through into the sandbox
    SANDBOX_ENV_KEYS: tuple[str, ...] = (
        "DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD",
        "__VK_LAYER_NV_OPTIMUS", "__GLX_VENDOR_LIBRARY_NAME",
        "GAMEID", "PROTONFIXES_DISABLE", "WINEPREFIX", "WINEDLLOVERRIDES",
        "UMU_LOG", "PROTON_LOG"
    )

    # Predefined bwrap mount entries, grouped by type.
    SYSTEM_RO_BINDS: ClassVar[list[tuple[str, ...]]] = [
        ("--ro-bind", "/usr", "/usr"),
        ("--ro-bind", "/usr/lib", "/lib"),
        ("--ro-bind", "/usr/lib64", "/lib64"),
        ("--ro-bind", "/usr/bin", "/bin"),
        ("--ro-bind", "/etc", "/etc"),
        ("--ro-bind", "/sys", "/sys"),
    ]

    # /tmp is deliberately NOT in this list: it is mounted by
    # :meth:`_tmp_entry`, which picks a private tmpfs or a shared bind
    # depending on the ``x11-windowing`` setting (see there).
    SYSTEM_BINDS: ClassVar[list[tuple[str, ...]]] = [
        ("--proc", "/proc"),
        ("--dev-bind", "/dev", "/dev"),
    ]

    # systemd-resolved hosts symlink /etc/resolv.conf into this directory;
    # /run is not bound by default, so a network-enabled run must share it
    # explicitly (see _network_binds).
    RESOLVER_DIR: ClassVar[str] = "/run/systemd/resolve"

    # Terminal emulators tried in order by the sandbox "Terminal" button;
    # xterm is the last-resort fallback.
    TERMINAL_CANDIDATES: ClassVar[tuple[str, ...]] = (
        "konsole", "gnome-terminal", "xfce4-terminal", "xterm",
    )

    # Konsole theme/profile files a sandboxed terminal needs to render with
    # the user's theme; each is skipped when absent (see
    # _terminal_config_binds).
    TERMINAL_CONFIG_BINDS: ClassVar[tuple[str, ...]] = (
        ".config/kdeglobals",
        ".config/konsolerc",
        ".local/share/konsole",
    )

    @staticmethod
    def _existing_binds(entries: list[tuple[str, ...]]) -> list[tuple[str, ...]]:
        """Drop bind entries whose source path does not exist.

        bwrap aborts with ``Can't find source path`` instead of skipping a
        missing source.  ``SYSTEM_RO_BINDS`` lists ``/usr/lib64``, which does not
        exist on Debian/Ubuntu and their derivatives, so without this filter the
        sandbox cannot start at all on those distros (CLEANUP.md 1.12).
        """
        return [entry for entry in entries if os.path.exists(entry[1])]

    @classmethod
    def _network_binds(cls) -> list[tuple[str, ...]]:
        """Extra read-only binds a network-enabled run needs for DNS.

        Without this, /etc/resolv.conf (bound via /etc) is a dangling symlink
        on systemd-resolved hosts and name resolution fails even though the
        network namespace is shared with the host.  A missing directory is
        dropped by :meth:`_existing_binds`, so non-resolved hosts are
        unaffected.
        """
        return cls._existing_binds(
            [("--ro-bind", cls.RESOLVER_DIR, cls.RESOLVER_DIR)]
        )

    @classmethod
    def find_terminal(cls) -> str | None:
        """Return the absolute path of the first available terminal.

        Tries :attr:`TERMINAL_CANDIDATES` (via ``cls``, so subclasses may
        reorder or extend it) in order.  Client-server emulators
        (gnome-terminal, xfce4-terminal) would hand the shell to a host-side
        server process over D-Bus; :meth:`build_bwrap_command` masks the bus
        socket in terminal mode so that cannot happen inside the sandbox.
        """
        for name in cls.TERMINAL_CANDIDATES:
            path = shutil.which(name)
            if path:
                return path
        return None

    @classmethod
    def _terminal_config_binds(cls) -> list[tuple[str, ...]]:
        """Read-only Konsole theme/profile binds for terminal mode.

        Without these, Konsole inside the sandbox cannot see the user's
        color scheme / profile and renders half-themed.  Resolved through
        PathManager so a relocated XDG_CONFIG_HOME / XDG_DATA_HOME is
        honoured; absent entries are dropped, so non-KDE hosts are
        unaffected.
        """
        resolved = []
        for rel in cls.TERMINAL_CONFIG_BINDS:
            if rel.startswith(".config/"):
                resolved.append(PathManager.user_config(rel[len(".config/"):]))
            elif rel.startswith(".local/share/"):
                resolved.append(PathManager.user_data(rel[len(".local/share/"):]))
            else:  # pragma: no cover - defensive; keeps typos loud
                raise ValueError(f"unsupported TERMINAL_CONFIG_BINDS entry: {rel}")
        return cls._existing_binds(
            [("--ro-bind", str(path), str(path)) for path in resolved]
        )

    def _tmp_entry(self) -> tuple[str, ...]:
        """Return the bwrap entry for the sandbox's ``/tmp``.

        Binding the host ``/tmp`` exposes ``/tmp/.X11-unix`` — the X server's
        Unix socket — and with a valid cookie any sandboxed game could then
        read the whole desktop session (keylogging, screen capture, input
        injection).  The default is therefore a private tmpfs: X11 is
        unreachable unless the user opts in via the ``x11-windowing``
        setting ("Allow X11 windowing"), which restores the shared bind.
        """
        if self.allow_x11:
            return ("--bind", "/tmp", "/tmp")
        return ("--tmpfs", "/tmp")

    def _home_shared_binds(self) -> list[tuple[str, ...]]:
        """Return the bwrap entries for the per-user directories a game needs.

        Paths are resolved through :class:`PathManager` so a custom
        ``XDG_DATA_HOME`` is honoured — hardcoding ``~/.local/share`` produced
        bind mounts that did not exist.  Absent sources are skipped: the UMU /
        Steam runtime directories do not exist before the first download.

        ``~/.Xauthority`` is a session credential, not a config file: with it,
        an X client can read and inject input across the whole desktop.  It is
        only bound when ``x11-windowing`` is enabled; without X11 access there
        is nothing to authenticate against.
        """
        candidates = [
            ("--bind", PathManager.user_data("umu")),
            ("--bind", PathManager.user_data("Steam")),
            ("--bind", PathManager.user_data("fungus-launcher")),
        ]
        if self.allow_x11:
            candidates.append(("--ro-bind", str(Path.home() / ".Xauthority")))
        return self._existing_binds([(flag, path, path) for flag, path in candidates])

    def __init__(
        self,
        game: Game,
        igpu: bool = False,
        network: bool = False,
        terminal: bool = False,
        callbacks: LauncherCallbacks | None = None,
    ):
        self.game = game
        self.igpu = igpu
        self.network = network
        self.terminal = terminal
        self.process: subprocess.Popen | None = None
        self._cleanup_event = Event()
        self._cb = callbacks or LauncherCallbacks()
        self.load_config()
        self._resolve_command_path()
        # Started by start(), once a process actually exists (CLEANUP.md 4.5).
        self._watchdog_thread: Thread | None = None

    # ── Sleep inhibition ────────────────────────────────────────────

    def _build_inhibit_prefix(self, gameid: str) -> list[str]:
        """Return [systemd-inhibit, …] if available, else []."""
        systemd_inhibit = PathManager.find_binary("systemd-inhibit")
        if not systemd_inhibit:
            log.debug("systemd-inhibit not found; sleep inhibition unavailable")
            return []
        return [
            systemd_inhibit,
            "--what=sleep:idle",
            f"--why={gameid} is running",
            "--mode=block",
        ]

    # ── Pure helpers ──────────────────────────────────────────────────

    @staticmethod
    def _flatten_bwrap_args(entries: list[tuple[str, ...]]) -> list[str]:
        """Flatten a list of (flag, *args) tuples into a bwrap argument list."""
        args: list[str] = []
        for entry in entries:
            args.extend(entry)
        return args

    # ── Environment / config ──────────────────────────────────────────

    def load_global_env(self) -> dict[str, str]:
        """Read global environment variables from config.ini.

        Returns a dict suitable for merging into sandbox_env.
        """
        env: dict[str, str] = {}
        cfg = ConfigManager()
        for raw_line in cfg.get_envars():
            line = raw_line.strip()
            if not line or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
        return env

    def load_config(self) -> None:
        """Load discrete-GPU and game-directories from config."""
        cfg = ConfigManager()

        self.discrete_gpu = cfg.get_bool("discrete-gpu", False)
        self.allow_x11 = cfg.get_bool("x11-windowing", False)
        self.game_directories = cfg.get("game-directories", "").strip()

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
                    log.debug("cmd-resolve: %r -> %r", path, full)
                    return

        log.debug("cmd-resolve: no match for %r in prefix system dirs", path)

    # ── Sandbox command builder ───────────────────────────────────────

    def _build_per_game_env(self) -> dict[str, str]:
        """Parse the game's environment list into a dict.

        Returns an empty dict when the game has no per-game env vars.
        """
        env: dict[str, str] = {}
        for raw_line in self.game.environment or []:
            line = raw_line.strip()
            if not line or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
        return env

    def build_bwrap_command(
        self,
        game: Game | None = None,
        game_dirs: list[str] | None = None,
        global_env: dict[str, str] | None = None,
        per_game_env: dict[str, str] | None = None,
        launcher_env: dict[str, str] | None = None,
        *,
        host_env: Mapping[str, str] | None = None,
    ) -> tuple[list[str], dict[str, str], list[str]]:
        """Construct the bwrap sandbox and inner command.

        *launcher_env* carries the values the launcher itself decides (GPU
        offload, ``GAMEID``, ``WINEPREFIX``, ``PROTONPATH``, UMU switches) — see
        :meth:`_build_launcher_env`.  *host_env* is the environment to inherit
        pass-through keys from and defaults to ``os.environ``; it is a parameter
        so the builder can be exercised without mutating process state.

        Returns ``(bwrap_args, sandbox_env, inner_cmd)``.

        ``game.launch_arguments`` is applied here (CLEANUP.md 6.2): its leading
        ``NAME=value`` tokens join the environment between the per-game layer
        and the launcher's own decisions, and the rest of the string becomes a
        wrapper in front of ``umu-run``.
        """
        if game is None:
            game = self.game
        if game_dirs is None:
            game_dirs = []
        if global_env is None:
            global_env = {}
        if per_game_env is None:
            per_game_env = {}
        if launcher_env is None:
            launcher_env = {}
        env_source: Mapping[str, str] = os.environ if host_env is None else host_env

        bwrap_args: list[str] = []
        sandbox_env: dict[str, str] = {}

        # ── Sandbox namespaces ──────────────────────────────────────
        bwrap_args.extend([
            "bwrap",
            "--die-with-parent",
            "--unshare-user",
            "--unshare-cgroup",
            "--unshare-pid",
            "--unshare-uts",
            "--new-session",
        ])
        if self.network:
            log.warning(
                "network namespace NOT isolated for %s — this run has "
                "unrestricted network access", self.game.gameid,
            )
            bwrap_args.extend(self._flatten_bwrap_args(self._network_binds()))
        else:
            bwrap_args.append("--unshare-net")

        # ── Environment variables from config (base layer) ─────────
        if global_env:
            sandbox_env.update(global_env)

        # ── Per-game environment (override layer) ──────────────────
        sandbox_env.update(per_game_env)

        # ── Assignments written in the Launch Arguments field ───────
        # Ahead of the host pass-through on purpose: an explicit assignment
        # must also stop that variable being inherited from the desktop.
        # The launcher's own layer below still wins, so a field cannot break
        # GAMEID / WINEPREFIX / PROTONPATH.
        launch_env, wrapper_cmd = split_launch_arguments(game.launch_arguments)
        sandbox_env.update(launch_env)

        # ── Pass-through variables inherited from the host ─────────
        for key in self.SANDBOX_ENV_KEYS:
            if key not in sandbox_env:
                sandbox_env[key] = env_source.get(key, "")

        # ── Launcher decisions (highest layer) ─────────────────────
        sandbox_env.update(launcher_env)

        for key, val in sandbox_env.items():
            bwrap_args.extend(["--setenv", key, val])

        # ── Read-only system binds ─────────────────────────────────
        bwrap_args.extend(
            self._flatten_bwrap_args(self._existing_binds(self.SYSTEM_RO_BINDS))
        )

        # ── GAME_DIRS bind mounts ──────────────────────────────────
        for dir_path in game_dirs:
            bwrap_args.extend(["--bind", dir_path, dir_path])

        # ── Writable / shared binds ────────────────────────────────
        xdg_runtime = env_source.get("XDG_RUNTIME_DIR", "")
        if xdg_runtime:
            bwrap_args.extend(["--bind", xdg_runtime, xdg_runtime])
            bwrap_args.extend([
                "--bind", "/dev/null",
                os.path.join(xdg_runtime, "ssh-agent.socket"),
            ])
            if self.terminal:
                # Client-server terminals (gnome-terminal, xfce4-terminal)
                # hand the shell to a host-side server over the session bus,
                # which would run it OUTSIDE the sandbox.  Mask the bus so
                # the terminal must run its shell in-sandbox or fail loudly.
                bwrap_args.extend([
                    "--bind", "/dev/null",
                    os.path.join(xdg_runtime, "bus"),
                ])

        # ── System writable / special mounts ───────────────────────
        # The /tmp entry comes first on purpose: bwrap resolves bind sources
        # against the host, so the specific binds layered after it (WINEPREFIX,
        # game dirs, home shares) mount on top of the tmpfs and keep working.
        # Mounting the tmpfs last would instead shadow any of those paths that
        # live under /tmp.
        bwrap_args.extend(self._flatten_bwrap_args(
            [self._tmp_entry(), *self.SYSTEM_BINDS]
        ))

        wineprefix = sandbox_env.get("WINEPREFIX", "")
        if wineprefix:
            bwrap_args.extend(["--bind", wineprefix, wineprefix])

        # ── Home shared directories ─────────────────────────────────
        bwrap_args.extend(self._flatten_bwrap_args(self._home_shared_binds()))

        if self.terminal:
            # Konsole theming/profile files (theme-mode-only, not for games).
            bwrap_args.extend(
                self._flatten_bwrap_args(self._terminal_config_binds())
            )

        # ── Config files (read-only) ────────────────────────────────
        config_dir = Path(PathManager.user_config("fungus-launcher"))
        for cfg_file in ("games.json", "games.json.migrated", "config.ini"):
            cfg_path = config_dir / cfg_file
            if cfg_path.exists():
                bwrap_args.extend(["--ro-bind", str(cfg_path), str(cfg_path)])

        # ── Inner command ───────────────────────────────────────────
        # bwrap execs this argv directly (no shell), so the wrapper from the
        # Launch Arguments field has to be its own argv prefix.  /usr is bound
        # read-only above, so a wrapper in /usr/bin resolves inside the sandbox.
        if self.terminal:
            # Debug mode: a shell inside the same sandbox instead of the game.
            # start() has already validated that a terminal exists.
            inner_cmd: list[str] = [self.find_terminal() or "xterm"]
        else:
            inner_cmd = [*wrapper_cmd, umu_run, game.path]
            if game.game_arguments:
                # Split into real argv entries — passing the whole string as one
                # argument makes the game see "-d3d11 -fullscreen" as a single
                # (nonsensical) parameter.
                inner_cmd.extend(shlex.split(game.game_arguments))

        return bwrap_args, sandbox_env, inner_cmd

    # ── Validation ────────────────────────────────────────────────────

    def _check_steam_runtime(self) -> bool:
        """Check whether the correct Steam Runtime is available.

        Returns ``True`` if the runtime directory exists, ``False`` otherwise.
        """
        proton_dir = self.game.runner or ""
        steamrt_dir = PathManager.user_data(
            "umu", proton_to_steamrt_variant(proton_dir)
        )
        return os.path.isdir(steamrt_dir)

    def _check_proton_path(self) -> bool:
        """Check whether the selected Proton directory exists.

        Returns ``True`` if the directory exists, ``False`` otherwise.
        """
        protonpath = self.game.runner
        if not protonpath:
            return True
        protonpath_path = Path(share_dir) / COMPAT_TOOLS_SUBPATH / protonpath
        return protonpath_path.is_dir()

    def _check_whitelist(self, exec_path: str, valid_dirs: list[str]) -> bool:
        """Check whether *exec_path* is within the sandbox whitelist.

        Returns ``True`` if the path is whitelisted or if no whitelist
        is configured.
        """
        return is_executable_in_whitelist(exec_path, valid_dirs)

    # ── Process lifecycle ─────────────────────────────────────────────

    def _build_launcher_env(self) -> dict[str, str]:
        """Return the environment values the launcher decides for this game.

        These used to be written into ``os.environ`` by :meth:`start()` and then
        read back out by :meth:`build_bwrap_command`.  That made one launch leak
        into the next inside the same process, and made the sandbox builder
        depend on global state it did not own (CLEANUP.md 4.1, the bug class of
        1.2 / 1.3).
        """
        env: dict[str, str] = {}

        # ── GPU selection ───────────────────────────────────────────
        if self.discrete_gpu and not self.igpu:
            env["DRI_PRIME"] = "1"
            env["__NV_PRIME_RENDER_OFFLOAD"] = "1"
            env["__VK_LAYER_NV_OPTIMUS"] = "NVIDIA_only"
            env["__GLX_VENDOR_LIBRARY_NAME"] = "nvidia"

        # ── UMU-Launcher variables ──────────────────────────────────
        gameid = self.game.protonfix or self.game.gameid or ""
        env["GAMEID"] = gameid
        env["WINEPREFIX"] = self.game.prefix or ""
        if self.game.runner:
            env["PROTONPATH"] = self.game.runner

        env["UMU_RUNTIME_UPDATE"] = "0"

        if logging.root.level <= logging.DEBUG:
            env["UMU_LOG"] = "debug"
            env["PROTON_LOG"] = "1"

        if "umu" not in gameid and not gameid.isnumeric():
            env["PROTONFIXES_DISABLE"] = "1"

        return env

    def start(self) -> LaunchHandle:
        """Validate the environment, build the bwrap command, and spawn.

        Returns a ``LaunchHandle`` for the GTK adapter to attach watches to.
        """
        launcher_env = self._build_launcher_env()

        self.start_time = time.time()

        # ── Validation ──────────────────────────────────────────────
        if self.terminal:
            # A debug shell needs no Proton / Steam Runtime — only a
            # terminal emulator to host it inside the sandbox.
            if self.find_terminal() is None:
                if self._cb.on_splash_close:
                    self._cb.on_splash_close()
                if self._cb.on_spawn_error:
                    self._cb.on_spawn_error(
                        "No terminal emulator found. Tried: "
                        + ", ".join(self.TERMINAL_CANDIDATES)
                    )
                return LaunchHandle(None, 0)
        else:
            if not self._check_steam_runtime():
                if self._cb.on_splash_close:
                    self._cb.on_splash_close()
                if self._cb.on_steam_runtime_missing:
                    self._cb.on_steam_runtime_missing()
                return LaunchHandle(None, 0)

            proton_dir = self.game.runner or ""
            if proton_dir and not self._check_proton_path():
                if not has_proton_installed():
                    if self._cb.on_splash_close:
                        self._cb.on_splash_close()
                    if self._cb.on_proton_missing:
                        self._cb.on_proton_missing()
                    return LaunchHandle(None, 0)

                if self._cb.on_splash_close:
                    self._cb.on_splash_close()
                if self._cb.on_proton_path_missing:
                    self._cb.on_proton_path_missing(proton_dir)
                return LaunchHandle(None, 0)

        # ── Load global env ─────────────────────────────────────────
        global_env = self.load_global_env()

        # ── Build per-game environment ──────────────────────────────
        per_game_env = self._build_per_game_env()

        # ── Build sandbox ───────────────────────────────────────────
        valid_dirs: list[str] = []
        if self.game_directories:
            valid_dirs = [d.strip() for d in self.game_directories.split(",") if os.path.isdir(d.strip())]

        prefix = launcher_env["WINEPREFIX"]
        if prefix and os.path.isdir(prefix):
            valid_dirs.append(prefix)

        # Check whitelist
        exec_path = self.game.path

        log.debug("sandbox-check: exec_path=%r", exec_path)
        if exec_path and valid_dirs and not self._check_whitelist(exec_path, valid_dirs):
            if self._cb.on_sandbox_warning:
                self._cb.on_sandbox_warning(exec_path, valid_dirs)

        bwrap_cmd, sandbox_env, inner_cmd = self.build_bwrap_command(
            self.game, valid_dirs, global_env, per_game_env, launcher_env,
        )

        log.info(f"final bwrap command: {bwrap_cmd}")
        log.info(f"sandbox environment: {sandbox_env}")

        # ── Launch ──────────────────────────────────────────────────
        run_env = dict(os.environ)
        run_env.update(sandbox_env)

        full_cmd = self._build_inhibit_prefix(self.game.gameid) + bwrap_cmd + inner_cmd

        try:
            # we invoke popen() setting work directory as a dirname() of our executable
            # this seems to be a common practice for launchers
            self.process = subprocess.Popen(
                full_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=8192,
                text=True,
                env=run_env,
                cwd=os.path.dirname(exec_path)
            )
        except (FileNotFoundError, OSError) as exc:
            error_msg = (
                f"Failed to start game runner: {exc}\n"
                f"Command: {' '.join(full_cmd[:5])}..."
            )
            if self._cb.on_spawn_error:
                self._cb.on_spawn_error(error_msg)
            return LaunchHandle(None, 0)

        self._start_watchdog()
        return LaunchHandle(self.process, self.process.pid)

    def _start_watchdog(self) -> None:
        """Start the orphan sweep — only ever after a successful spawn.

        The GLib child watch installed by ``fungus.run_manager._LaunchSession``
        owns the normal exit path.  This thread exists only for the leftover
        case, so running it from the constructor (with no process to watch) was
        pure overhead (CLEANUP.md 4.5).
        """
        if self._watchdog_thread is not None:
            return
        self._watchdog_thread = Thread(target=self._watchdog_loop, daemon=True)
        self._watchdog_thread.start()

    def cleanup(self, exit_code: int = 0) -> None:
        """Kill children, save playtime, and dispatch the appropriate callback.

        Parameters
        ----------
        exit_code : int
            The process exit status.  Zero means success; non-zero
            triggers the failure callback instead of
            ``on_process_exit``.
        """
        # Stop the watchdog thread
        self._cleanup_event.set()

        # Kill any remaining child processes (bwrap + descendants)
        self._kill_children()

        # Save playtime
        end_time = time.time()
        runtime = int(end_time - getattr(self, "start_time", end_time))

        # GAMEID is "protonfix or gameid" (see start()), so it is not a
        # reliable library key — a game with a protonfix would be looked up
        # under the wrong id and its playtime silently lost.
        game_id = self.game.gameid

        if game_id:
            try:
                library = GameLibrary()
                game = library.load(game_id)
                if game:
                    game.playtime = int(game.playtime or 0) + runtime
                    library.save(game)
            except Exception as exc:
                log.warning("Failed to save playtime for %r: %s", game_id, exc)

        if exit_code == 0:
            if self._cb.on_process_exit:
                self._cb.on_process_exit()
        else:
            log.warning("Process exited with code %d", exit_code)
            if self._cb.on_process_fail:
                self._cb.on_process_fail(exit_code)

    # ── Watchdog ──────────────────────────────────────────────────────

    def _watchdog_loop(self) -> None:
        """Sweep a sandboxed process that exited without being reaped.

        One-shot: it stops after the first sweep, because the child watch (or
        :meth:`cleanup`) handles everything after that.  Respects
        ``_cleanup_event`` so it never interferes with the normal exit path.
        """
        while not self._cleanup_event.wait(timeout=5.0):
            if self._cleanup_event.is_set():
                break

            if self.process and self.process.poll() is None:
                continue  # game is still running

            if self.process and self.process.pid:
                try:
                    bwrap_proc = psutil.Process(self.process.pid)
                    if bwrap_proc.is_running() and bwrap_proc.status() != psutil.STATUS_ZOMBIE:
                        log.warning("Killing orphaned bwrap (PID %d)", bwrap_proc.pid)
                        bwrap_proc.kill()
                        bwrap_proc.wait(timeout=2)
                except Exception:
                    pass  # already gone or other error
            return

    # ── Process tree killing ──────────────────────────────────────────

    def _kill_children(self) -> None:
        """Kill the bwrap process and all its descendants (SIGTERM → SIGKILL)."""
        if not self.process:
            return
        if self.process.poll() is None:
            try:
                parent = psutil.Process(self.process.pid)
                children = parent.children(recursive=True)

                # Phase 1: SIGTERM
                for child in children:
                    try:
                        child.send_signal(signal.SIGTERM)
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                try:
                    parent.send_signal(signal.SIGTERM)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

                # Phase 2: SIGKILL stragglers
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

                try:
                    parent.wait(timeout=2)
                except (psutil.TimeoutExpired, psutil.NoSuchProcess):
                    pass

            except psutil.NoSuchProcess:
                pass

    # ── Output processing ─────────────────────────────────────────────

    def feed_output_line(self, raw: str, is_stderr: bool = False) -> None:
        """Process a single output line.

        Public entry point for the GTK adapter's GLib I/O watches; it used to be
        ``_on_io_line``, which made the adapter reach into a private method
        (CLEANUP.md 4.3).

        Parameters
        ----------
        raw : str
            The raw output line.
        is_stderr : bool, default False
            Whether this line came from stderr (affects error accumulation).
        """
        if not raw:
            return

        if isinstance(raw, bytes):
            line = raw.decode("utf-8", errors="ignore")
        else:
            line = raw

        clean_line = self._remove_ansi(line).strip()

        if not clean_line:
            return

        # log.debug("feed_output_line: [%s] %s", "err" if is_stderr else "out", clean_line)

        # Dispatch to callback
        if self._cb.on_output_line:
            self._cb.on_output_line(clean_line, is_stderr)

        # Check for game-running signals — signal the adapter to close.
        if self._detect_game_running(clean_line):
            if self._cb.on_splash_close:
                log.debug("invoking splash-close callback")
                self._cb.on_splash_close()

        log.info("%s", line.rstrip())

    @staticmethod
    def _remove_ansi(text: str) -> str:
        """Strip ANSI escape codes from *text*."""
        ansi_escape = re.compile(
            r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])"
        )
        return ansi_escape.sub("", text)

    @staticmethod
    def _detect_game_running(clean_line: str) -> bool:
        """Detect whether the game has started based on log output.

        Returns ``True`` if a game-running signal is detected.
        """
        game_running_signals = [
            "fsync", "NTSync",
            "Selected GPU", "Skipping fix execution",
            "Executable a unix path", "status: 0",
            "PosixPath", "SingleInstance", "mtree is OK",
        ]
        for pattern in game_running_signals:
            if pattern in clean_line:
                log.debug(
                    "game-running signal detected: %r in %r",
                    pattern, clean_line,
                )
                return True
        return False

    # ── Signal handlers ───────────────────────────────────────────────

    def on_sigusr1(self, signum: int, frame) -> None:
        """Handle SIGUSR1: kill children, then terminate ourselves via SIGTERM."""
        self._kill_children()
        os.kill(os.getpid(), signal.SIGTERM)

    def on_sigterm(self, signum: int, frame) -> None:
        """Handle SIGTERM: perform full cleanup and exit."""
        self.cleanup()


def install_signal_handlers(launcher: GameLauncher) -> None:
    """Install ``SIGUSR1`` / ``SIGTERM`` handlers for *launcher*.

    Signal handlers are process-wide, so constructing a ``GameLauncher`` must not
    install them: a test, or the GUI importing this module, would silently
    replace whatever the host process already had installed (CLEANUP.md 4.2).

    Only the process that owns the game process should call this — in practice
    ``fungus-run``, via :func:`fungus.run_manager.handle_command`.
    """
    signal.signal(signal.SIGUSR1, launcher.on_sigusr1)
    signal.signal(signal.SIGTERM, launcher.on_sigterm)


# ---------------------------------------------------------------------------
# Unsandboxed winetricks runner
# ---------------------------------------------------------------------------


def run_winetricks(game: Game) -> None:
    """Run winetricks GUI unsandboxed with the game's WINEPREFIX."""
    gameid = game.gameid
    prefix = game.prefix or ""
    runner = game.runner or ""

    run_env = os.environ.copy()
    run_env["GAMEID"] = gameid
    run_env["WINEPREFIX"] = prefix
    run_env["PROTONPATH"] = runner

    winetricks_cmd = [umu_run, "winetricks", "--gui"]

    start_time = time.time()
    proc = subprocess.run(winetricks_cmd, env=run_env, check=False)
    runtime = int(time.time() - start_time)

    if gameid:
        try:
            library = GameLibrary()
            g = library.load(gameid)
            if g:
                g.playtime = int(g.playtime or 0) + runtime
                library.save(g)
        except Exception:
            pass

    sys.exit(proc.returncode)


# ---------------------------------------------------------------------------
# Convenience: load a game from the library
# ---------------------------------------------------------------------------


def load_game(gameid: str) -> Game | None:
    """Load a ``Game`` object from the library by its gameid."""
    library = GameLibrary()
    if library.exists(gameid):
        return library.load(gameid)
    return None
