"""Pre-launch validation — CLEANUP.md 2.3.

The "game directories not configured" and "UMU-Launcher not installed" checks
used to live in ``on_button_play_clicked``, which was never connected to any
widget: no launch path (double-click, context menu Play, Play on iGPU, Enter)
ran them at all.  They now sit in ``_launch_game`` through
``_pre_launch_blocker``, which is what these tests cover.
"""

import pytest

from fungus.main_window import Main


class _Stub:
    """Just enough of ``Main`` for the blocker check."""

    _pre_launch_blocker = Main._pre_launch_blocker

    def __init__(self, game_directories: str):
        self.game_directories = game_directories


@pytest.fixture()
def umu_installed(tmp_path, monkeypatch):
    """Point ``main_window.umu_run`` at a real file."""
    umu = tmp_path / "umu-run"
    umu.write_text("#!/bin/sh\n")
    monkeypatch.setattr("fungus.main_window.umu_run", str(umu))
    return umu


@pytest.fixture()
def umu_missing(tmp_path, monkeypatch):
    """Point ``main_window.umu_run`` at a path that does not exist."""
    monkeypatch.setattr(
        "fungus.main_window.umu_run", str(tmp_path / "absent" / "umu-run")
    )


class TestPreLaunchBlocker:
    def test_empty_game_directories_blocks(self, umu_installed):
        """``load_config`` stores ``cfg.get('game-directories', '').strip()``."""
        assert _Stub("")._pre_launch_blocker() == "game-directories"

    def test_missing_umu_run_blocks(self, umu_missing):
        assert _Stub("/games")._pre_launch_blocker() == "umu-run"

    def test_game_directories_checked_first(self, umu_missing):
        """Both broken → the directory dialog is the one that gets offered."""
        assert _Stub("")._pre_launch_blocker() == "game-directories"

    def test_no_blocker_when_configured(self, umu_installed):
        assert _Stub("/games,/other")._pre_launch_blocker() is None
