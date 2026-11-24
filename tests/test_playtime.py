"""Playtime persistence — CLEANUP.md 1.4.

``cleanup()`` used to look the game up under ``os.environ["GAMEID"]``, which
``start()`` sets to ``protonfix or gameid``.  A game with a protonfix (an UMU
component id) therefore got looked up under an id that has no ``.ini`` file and
its playtime was dropped without a word.
"""

import os
import signal
import time

import pytest

from fungus.game_launcher import GameLauncher
from fungus.game_model import Game, GameLibrary


@pytest.fixture()
def isolated_library(tmp_path, monkeypatch):
    """Point the game library at a tmp XDG_CONFIG_HOME and restore signals."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("GAMEID", raising=False)

    old_usr1 = signal.getsignal(signal.SIGUSR1)
    old_term = signal.getsignal(signal.SIGTERM)

    yield GameLibrary(str(tmp_path / "config" / "fungus-launcher" / "games"))

    signal.signal(signal.SIGUSR1, old_usr1)
    signal.signal(signal.SIGTERM, old_term)


def _make_launcher(game: Game) -> GameLauncher:
    launcher = GameLauncher(game)
    launcher._cleanup_event.set()  # stop the watchdog thread started in __init__
    return launcher


def test_playtime_is_saved_under_gameid_with_protonfix(isolated_library, tmp_path):
    game = Game(
        gameid="my-game",
        title="My Game",
        path=str(tmp_path / "game.exe"),
        prefix=str(tmp_path / "prefix"),
        protonfix="umu-2783670",
        runner="GE-Proton11-1",
    )
    isolated_library.save(game)

    launcher = _make_launcher(game)
    launcher.start_time = time.time() - 120
    # What start() would have put in the environment.
    os.environ["GAMEID"] = "umu-2783670"

    launcher.cleanup(0)

    saved = isolated_library.load("my-game")
    assert saved is not None
    assert saved.playtime >= 120


def test_playtime_is_not_written_under_the_protonfix_id(isolated_library, tmp_path):
    game = Game(
        gameid="my-game",
        title="My Game",
        path=str(tmp_path / "game.exe"),
        prefix=str(tmp_path / "prefix"),
        protonfix="umu-2783670",
    )
    isolated_library.save(game)

    launcher = _make_launcher(game)
    launcher.start_time = time.time() - 60
    os.environ["GAMEID"] = "umu-2783670"

    launcher.cleanup(0)

    assert isolated_library.load("umu-2783670") is None


def test_playtime_accumulates_across_runs(isolated_library, tmp_path):
    game = Game(
        gameid="my-game",
        title="My Game",
        path=str(tmp_path / "game.exe"),
        prefix=str(tmp_path / "prefix"),
        playtime=500,
    )
    isolated_library.save(game)

    launcher = _make_launcher(game)
    launcher.start_time = time.time() - 30

    launcher.cleanup(0)

    saved = isolated_library.load("my-game")
    assert saved is not None
    assert saved.playtime >= 530
