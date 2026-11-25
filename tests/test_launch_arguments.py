"""Launch Arguments — CLEANUP.md 6.2.

``Game.launch_arguments`` was stored, edited in the Add/Edit dialog and written
to the per-game INI file, but no launch path ever read it, so the field could do
nothing.  Upstream (pre-fork ``faugus/shortcut.py``) pasted it into a shell
command line in front of ``umu-run`` — which is why its tooltip shows both
``NAME=value`` assignments and a wrapper command.  This fork spawns through an
argv list with no shell, so the field is now split into those two halves:
assignments go to the sandbox environment, the rest becomes a wrapper in front
of ``umu-run``.

``Game.game_arguments`` is the separate, already-working field for what the game
itself sees; it stays after the executable path.
"""

import pytest

from fungus.constants import umu_run
from fungus.game_launcher import GameLauncher
from fungus.game_model import Game
from fungus.utils_pure import split_launch_arguments


class TestSplitLaunchArguments:
    """The pure half: one string in, env dict + wrapper argv out."""

    def test_empty_and_blank_give_nothing(self):
        assert split_launch_arguments("") == ({}, [])
        assert split_launch_arguments("   ") == ({}, [])

    def test_wrapper_only(self):
        assert split_launch_arguments("gamescope -W 2560 -H 1440") == (
            {},
            ["gamescope", "-W", "2560", "-H", "1440"],
        )

    def test_leading_assignment_becomes_env(self):
        assert split_launch_arguments("PROTON_USE_WINED3D=1 mangohud") == (
            {"PROTON_USE_WINED3D": "1"},
            ["mangohud"],
        )

    def test_assignment_scan_stops_at_the_command(self):
        """A shell only reads assignments before the command name."""
        assert split_launch_arguments("gamescope FOO=bar") == (
            {},
            ["gamescope", "FOO=bar"],
        )

    def test_value_may_contain_equals_signs(self):
        env, wrapper = split_launch_arguments(
            "MANGOHUD_CONFIG=vsync=1,fontsize=20 gamemoderun"
        )

        assert env == {"MANGOHUD_CONFIG": "vsync=1,fontsize=20"}
        assert wrapper == ["gamemoderun"]

    def test_quoted_value_is_unquoted_once(self):
        env, wrapper = split_launch_arguments('WINEDLLOVERRIDES="mscoree,mshtml=" wine')

        assert env == {"WINEDLLOVERRIDES": "mscoree,mshtml="}
        assert wrapper == ["wine"]

    def test_quoted_wrapper_option_stays_one_token(self):
        _env, wrapper = split_launch_arguments('gamescope -x "a b"')

        assert wrapper == ["gamescope", "-x", "a b"]

    def test_token_that_is_not_a_valid_name_starts_the_wrapper(self):
        """``1BAD=x`` and ``-W`` are argv, not assignments."""
        assert split_launch_arguments("1BAD=x -W 2560") == ({}, ["1BAD=x", "-W", "2560"])

    def test_unbalanced_quotes_are_ignored_not_raised(self):
        """A malformed field must not abort a launch."""
        assert split_launch_arguments('gamescope -x "oops') == ({}, [])


@pytest.fixture()
def game(tmp_path):
    """A game with both argument fields set, so their positions are comparable."""
    prefix = tmp_path / "prefix"
    prefix.mkdir()
    return Game(
        gameid="test-game",
        title="Test Game",
        path=str(tmp_path / "game.exe"),
        prefix=str(prefix),
        launch_arguments="PROTON_USE_WINED3D=1 gamescope -W 2560",
        game_arguments="-d3d11 -fullscreen",
    )


@pytest.fixture()
def launcher(game):
    """A GameLauncher with no callbacks (tests/conftest.py isolates the XDG tree)."""
    instance = GameLauncher(game)
    yield instance
    instance._cleanup_event.set()


def _setenv(args: list[str]) -> dict[str, str]:
    """Collect the ``--setenv NAME VALUE`` pairs from a bwrap argv list."""
    return {args[i + 1]: args[i + 2] for i, arg in enumerate(args) if arg == "--setenv"}


class TestLaunchArgumentsInSandbox:
    """``build_bwrap_command`` must apply the field; before 6.2 it ignored it."""

    def test_wrapper_precedes_umu_run(self, launcher, game):
        _args, _env, inner = launcher.build_bwrap_command(game, [], {}, {})

        assert inner == [
            "gamescope", "-W", "2560",
            umu_run, game.path,
            "-d3d11", "-fullscreen",
        ]

    def test_empty_field_leaves_the_command_as_it_was(self, launcher, game):
        game.launch_arguments = ""
        _args, _env, inner = launcher.build_bwrap_command(game, [], {}, {})

        assert inner == [umu_run, game.path, "-d3d11", "-fullscreen"]

    def test_assignments_reach_the_sandbox_environment(self, launcher, game):
        _args, env, inner = launcher.build_bwrap_command(game, [], {}, {})

        assert env["PROTON_USE_WINED3D"] == "1"
        assert "PROTON_USE_WINED3D=1" not in inner

    def test_assignments_are_emitted_as_bwrap_setenv(self, launcher, game):
        args, _env, _inner = launcher.build_bwrap_command(game, [], {}, {})

        assert _setenv(args)["PROTON_USE_WINED3D"] == "1"

    def test_wrapper_and_game_arguments_do_not_blend(self, launcher, game):
        """The wrapper sits before the runner, the game arguments after the exe."""
        _args, _env, inner = launcher.build_bwrap_command(game, [], {}, {})

        assert inner.index("gamescope") < inner.index(umu_run) < inner.index("-d3d11")


class TestLaunchArgumentsPrecedence:
    """Where the field's assignments sit in the environment stack."""

    def test_beats_the_global_and_per_game_layers(self, launcher, game):
        _args, env, _inner = launcher.build_bwrap_command(
            game,
            [],
            {"PROTON_USE_WINED3D": "global"},
            {"GAMEMODE": "per-game"},
        )

        assert env["PROTON_USE_WINED3D"] == "1"
        assert env["GAMEMODE"] == "per-game"

    def test_beats_a_host_inherited_value(self, launcher, game, monkeypatch):
        """An explicit assignment must not be overwritten by the desktop session."""
        monkeypatch.setenv("UMU_LOG", "host")
        game.launch_arguments = "UMU_LOG=1"

        _args, env, _inner = launcher.build_bwrap_command(game, [], {}, {})

        assert env["UMU_LOG"] == "1"

    def test_launcher_decisions_still_win(self, launcher, game):
        """A field cannot hijack GAMEID / WINEPREFIX / PROTONPATH."""
        game.launch_arguments = "GAMEID=hijack WINEPREFIX=/ WINE_SIMULATE_WRITECOPY=1"

        launcher_env = launcher._build_launcher_env()
        _args, env, _inner = launcher.build_bwrap_command(
            game, [], {}, {}, launcher_env
        )

        assert env["GAMEID"] == "test-game"
        assert env["WINEPREFIX"] == game.prefix
        assert env["WINE_SIMULATE_WRITECOPY"] == "1"
