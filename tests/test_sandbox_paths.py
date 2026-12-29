"""Sandbox path tests — CLEANUP.md 5.1.

The bwrap bind list must follow ``XDG_DATA_HOME`` / ``XDG_CONFIG_HOME`` /
``XDG_RUNTIME_DIR`` / ``HOME`` rather than hardcoded ``~/.local/share`` paths.
Before CLEANUP.md 1.2 and 1.3 the home binds and the Steam Runtime check were
built from literal ``~/.local/share`` strings, so a user with a custom
``XDG_DATA_HOME`` got bind mounts that do not exist — and bwrap aborts outright
on a missing source (``Can't find source path``).

These tests would have caught 1.2, 1.3 and 3.9.
"""

import os
import signal

import pytest

from fungus.game_launcher import GameLauncher
from fungus.game_model import Game

BIND_FLAGS = ("--bind", "--ro-bind", "--rw-bind", "--dev-bind", "--symlink", "--tmpfs")


def _binds(args: list[str]) -> list[tuple[str, str, str]]:
    """Extract ``(flag, source, destination)`` triples from a bwrap argv list."""
    found: list[tuple[str, str, str]] = []
    for index, token in enumerate(args):
        if token in BIND_FLAGS and index + 2 < len(args):
            found.append((token, args[index + 1], args[index + 2]))
    return found


def _bound_sources(args: list[str]) -> set[str]:
    """Return every source path that the sandbox binds or mounts."""
    return {src for _flag, src, _dst in _binds(args)}


@pytest.fixture()
def xdg_tree(tmp_path, monkeypatch):
    """Point HOME and every XDG variable at an isolated tmp tree.

    Also restores the SIGUSR1/SIGTERM handlers that ``GameLauncher.__init__``
    installs, so the rest of the suite is not affected (CLEANUP.md 4.2 removes
    that registration from the constructor).
    """
    home = tmp_path / "home"
    data = tmp_path / "data"
    config = tmp_path / "config"
    runtime = tmp_path / "runtime"
    for directory in (home, data, config, runtime):
        directory.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))

    old_usr1 = signal.getsignal(signal.SIGUSR1)
    old_term = signal.getsignal(signal.SIGTERM)

    yield {
        "home": home,
        "data": data,
        "config": config,
        "runtime": runtime,
    }

    signal.signal(signal.SIGUSR1, old_usr1)
    signal.signal(signal.SIGTERM, old_term)


@pytest.fixture()
def game(tmp_path):
    """Provide a minimal game with a prefix and multi-word arguments."""
    prefix = tmp_path / "prefix"
    prefix.mkdir()
    return Game(
        gameid="test-game",
        title="Test Game",
        path=str(tmp_path / "game.exe"),
        prefix=str(prefix),
        protonfix="",
        runner="GE-Proton11-1",
        game_arguments="-d3d11 -fullscreen",
    )


@pytest.fixture()
def launcher(game, xdg_tree):
    """Provide a GameLauncher with no callbacks, inside the isolated XDG tree."""
    instance = GameLauncher(game)
    yield instance
    instance._cleanup_event.set()  # stop the watchdog thread


class TestHomeSharedBinds:
    """``_home_shared_binds`` must resolve through PathManager, not ``~/.local/share``."""

    def test_follows_custom_xdg_data_home(self, launcher, xdg_tree):
        for name in ("umu", "Steam", "fungus-launcher"):
            (xdg_tree["data"] / name).mkdir()

        sources = _bound_sources(
            GameLauncher._flatten_bwrap_args(launcher._home_shared_binds())
        )

        assert str(xdg_tree["data"] / "umu") in sources
        assert str(xdg_tree["data"] / "Steam") in sources
        assert str(xdg_tree["data"] / "fungus-launcher") in sources

    def test_does_not_hardcode_dot_local_share(self, launcher, xdg_tree):
        hardcoded = xdg_tree["home"] / ".local" / "share" / "umu"
        hardcoded.mkdir(parents=True)

        sources = _bound_sources(
            GameLauncher._flatten_bwrap_args(launcher._home_shared_binds())
        )

        assert str(hardcoded) not in sources

    def test_missing_sources_are_skipped(self, launcher, xdg_tree):
        """bwrap aborts on a missing bind source, so absent paths must be dropped."""
        entries = launcher._home_shared_binds()

        assert all(os.path.exists(src) for _flag, src, _dst in entries)
        # Nothing was created in this fixture, so even the runtime dirs are gone.
        assert entries == []

    def test_xauthority_not_bound_by_default(self, launcher, xdg_tree):
        """The session cookie must not reach the sandbox unless X11 is allowed."""
        (xdg_tree["home"] / ".Xauthority").write_bytes(b"x")

        entries = launcher._home_shared_binds()

        assert not any(".Xauthority" in src for _flag, src, _dst in entries)

    def test_xauthority_bound_read_only_when_x11_allowed(self, launcher, xdg_tree):
        launcher.allow_x11 = True
        (xdg_tree["home"] / ".Xauthority").write_bytes(b"x")

        entries = launcher._home_shared_binds()

        assert ("--ro-bind", str(xdg_tree["home"] / ".Xauthority"),
                str(xdg_tree["home"] / ".Xauthority")) in entries


class TestBuildBwrapCommand:
    """The assembled sandbox must reference the isolated XDG tree."""

    def test_binds_custom_data_dirs(self, launcher, game, xdg_tree):
        for name in ("umu", "Steam", "fungus-launcher"):
            (xdg_tree["data"] / name).mkdir()

        args, _env, _cmd = launcher.build_bwrap_command(game, [], {}, {})
        sources = _bound_sources(args)

        assert str(xdg_tree["data"] / "Steam") in sources
        assert str(xdg_tree["data"] / "fungus-launcher") in sources

    def test_binds_xdg_runtime_dir(self, launcher, game, xdg_tree):
        args, _env, _cmd = launcher.build_bwrap_command(game, [], {}, {})

        assert str(xdg_tree["runtime"]) in _bound_sources(args)

    def test_ro_binds_config_from_custom_xdg_config_home(self, launcher, game, xdg_tree):
        fungus_config = xdg_tree["config"] / "fungus-launcher"
        fungus_config.mkdir()
        (fungus_config / "config.ini").write_text("[settings]\n", encoding="utf-8")

        args, _env, _cmd = launcher.build_bwrap_command(game, [], {}, {})
        binds = _binds(args)

        assert ("--ro-bind", str(fungus_config / "config.ini"),
                str(fungus_config / "config.ini")) in binds

    def test_game_arguments_become_separate_argv_entries(self, launcher, game):
        _args, _env, inner_cmd = launcher.build_bwrap_command(game, [], {}, {})

        assert inner_cmd[-2:] == ["-d3d11", "-fullscreen"]

    def test_quoted_game_argument_stays_one_entry(self, launcher, game):
        game.game_arguments = '-title "Three Word Title"'

        _args, _env, inner_cmd = launcher.build_bwrap_command(game, [], {}, {})

        assert inner_cmd[-2:] == ["-title", "Three Word Title"]


class TestSteamRuntimeCheck:
    """``_check_steam_runtime`` must look under ``XDG_DATA_HOME/umu``."""

    def test_finds_runtime_under_custom_data_home(self, launcher, game, xdg_tree):
        # GE-Proton11 maps to steamrt4 (see proton_to_steamrt_variant).
        (xdg_tree["data"] / "umu" / "steamrt4").mkdir(parents=True)

        assert launcher._check_steam_runtime() is True

    def test_missing_runtime_is_reported(self, launcher, game, xdg_tree):
        assert launcher._check_steam_runtime() is False

    def test_dot_local_share_is_not_consulted(self, launcher, game, xdg_tree):
        (xdg_tree["home"] / ".local" / "share" / "umu" / "steamrt4").mkdir(parents=True)

        assert launcher._check_steam_runtime() is False


class TestSystemBindExistence:
    """CLEANUP.md 1.12 — bwrap aborts on a missing bind source.

    ``SYSTEM_RO_BINDS`` lists ``/usr/lib64``, which does not exist on
    Debian/Ubuntu and derivatives, so the sandbox could not start there at all.
    """

    def test_existing_binds_drops_missing_sources(self):
        entries = [
            ("--ro-bind", "/usr", "/usr"),
            ("--ro-bind", "/definitely-not-here", "/lib64"),
        ]

        assert GameLauncher._existing_binds(entries) == [("--ro-bind", "/usr", "/usr")]

    def test_missing_system_bind_is_absent_from_the_command(self, launcher, game, monkeypatch):
        monkeypatch.setattr(
            GameLauncher,
            "SYSTEM_RO_BINDS",
            [
                ("--ro-bind", "/usr", "/usr"),
                ("--ro-bind", "/definitely-not-here", "/lib64"),
            ],
        )

        args, _env, _cmd = launcher.build_bwrap_command(game, [], {}, {})
        binds = _binds(args)

        assert ("--ro-bind", "/definitely-not-here", "/lib64") not in binds
        assert ("--ro-bind", "/usr", "/usr") in binds

    def test_default_system_binds_are_all_present_on_this_host(self, launcher, game):
        """Guards the filter itself: every default bind must survive here."""
        args, _env, _cmd = launcher.build_bwrap_command(game, [], {}, {})
        sources = _bound_sources(args)

        assert "/usr" in sources
        assert "/etc" in sources


class TestTmpMount:
    """The sandbox /tmp masks the host X socket unless X11 is explicitly allowed."""

    def test_tmp_is_private_tmpfs_by_default(self, launcher, game):
        args, _env, _cmd = launcher.build_bwrap_command(game, [], {}, {})

        assert ("--bind", "/tmp", "/tmp") not in _binds(args)
        # Pair check: --tmpfs must target /tmp itself, not merely appear.
        assert any(args[i] == "--tmpfs" and args[i + 1] == "/tmp"
                   for i in range(len(args) - 1))

    def test_tmp_is_shared_when_x11_allowed(self, launcher, game):
        launcher.allow_x11 = True

        args, _env, _cmd = launcher.build_bwrap_command(game, [], {}, {})

        assert ("--bind", "/tmp", "/tmp") in _binds(args)
        assert "--tmpfs" not in args

    def test_xauthority_not_in_sandbox_by_default(self, launcher, game, xdg_tree):
        (xdg_tree["home"] / ".Xauthority").write_bytes(b"x")

        args, _env, _cmd = launcher.build_bwrap_command(game, [], {}, {})

        assert not any(".Xauthority" in src for _flag, src, _dst in _binds(args))
