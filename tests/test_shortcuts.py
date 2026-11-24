"""Tests for ``fungus/shortcuts.py`` — CLEANUP.md 5.3.

Nothing in this module was covered before.  The three ``.desktop`` functions
are pure filesystem work despite living in a GTK-dependent module, so they run
here without a display; the widget helpers (``make_scaled_image`` and friends)
are covered by ``scripts/ui_smoke.py`` instead.

The path constants are imported into ``fungus.shortcuts`` at import time, so
every test repoints them at a temporary tree with ``monkeypatch``.
"""

import os
import stat

import pytest
from PIL import Image

from fungus import shortcuts
from fungus.game_model import Game


@pytest.fixture()
def shortcut_tree(tmp_path, monkeypatch):
    """Repoint every path constant at a temporary tree."""
    app_dir = tmp_path / "share" / "applications"
    desktop_dir = tmp_path / "Desktop"
    icons_dir = tmp_path / "config" / "icons"
    for directory in (app_dir, desktop_dir, icons_dir):
        directory.mkdir(parents=True)

    monkeypatch.setattr(shortcuts, "app_dir", str(app_dir))
    monkeypatch.setattr(shortcuts, "desktop_dir", str(desktop_dir))
    monkeypatch.setattr(shortcuts, "icons_dir", str(icons_dir))
    monkeypatch.setattr(shortcuts, "fungus_png", str(tmp_path / "default.png"))
    monkeypatch.setattr(shortcuts, "fungus_run", "/usr/bin/fungus-run")

    return {
        "app_dir": app_dir,
        "desktop_dir": desktop_dir,
        "icons_dir": icons_dir,
        "tmp": tmp_path,
    }


@pytest.fixture()
def game():
    return Game(
        gameid="umu-1234",
        title="Test Game Alpha",
        path="/home/user/Games/alpha/game.exe",
        prefix="/home/user/prefixes/umu-1234",
    )


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


class TestCreateShortcut:
    def test_appmenu_writes_into_the_applications_dir(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "appmenu", "", "")

        written = shortcut_tree["app_dir"] / "umu-1234.desktop"
        assert written.is_file()
        assert (shortcut_tree["desktop_dir"] / "umu-1234.desktop").exists() is False

    def test_desktop_writes_into_the_desktop_dir(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "desktop", "", "")

        written = shortcut_tree["desktop_dir"] / "umu-1234.desktop"
        assert written.is_file()
        assert (shortcut_tree["app_dir"] / "umu-1234.desktop").exists() is False

    def test_both_writes_into_both_dirs(self, game, shortcut_tree):
        """The docstring allows "both"; it used to write nothing at all."""
        shortcuts.create_shortcut(game, True, "both", "", "")

        assert (shortcut_tree["app_dir"] / "umu-1234.desktop").is_file()
        assert (shortcut_tree["desktop_dir"] / "umu-1234.desktop").is_file()

    def test_desktop_file_contents(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "appmenu", "", "")

        content = (shortcut_tree["app_dir"] / "umu-1234.desktop").read_text()
        assert "[Desktop Entry]" in content
        assert "Name=Test Game Alpha" in content
        assert "Exec=/usr/bin/fungus-run --game umu-1234" in content
        assert "Type=Application" in content
        assert "Categories=Game;" in content
        # Path= is the directory the game lives in, so the shortcut starts it
        # with the right working directory.
        assert "Path=/home/user/Games/alpha" in content

    def test_file_is_executable(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "appmenu", "", "")

        assert _mode(shortcut_tree["app_dir"] / "umu-1234.desktop") == 0o755

    def test_icon_falls_back_to_the_launcher_icon(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "appmenu", "", "")

        content = (shortcut_tree["app_dir"] / "umu-1234.desktop").read_text()
        assert "Icon=/default.png" in content.replace(str(shortcut_tree["tmp"]), "")

    def test_stored_game_icon_is_preferred(self, game, shortcut_tree):
        stored = shortcut_tree["icons_dir"] / "umu-1234.ico"
        stored.write_bytes(b"\x00\x00\x01\x00")

        shortcuts.create_shortcut(game, True, "appmenu", "", "")

        content = (shortcut_tree["app_dir"] / "umu-1234.desktop").read_text()
        assert f"Icon={stored}" in content

    def test_creates_the_target_directory_when_it_is_missing(
        self, game, shortcut_tree, monkeypatch
    ):
        missing = shortcut_tree["tmp"] / "does" / "not" / "exist"
        monkeypatch.setattr(shortcuts, "app_dir", str(missing))

        shortcuts.create_shortcut(game, True, "appmenu", "", "")

        assert (missing / "umu-1234.desktop").is_file()


class TestCreateShortcutRemovalPath:
    def test_state_false_removes_the_shortcut(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "appmenu", "", "")
        assert shortcuts.shortcut_exists(game, "appmenu")

        shortcuts.create_shortcut(game, False, "appmenu", "", "")
        assert shortcuts.shortcut_exists(game, "appmenu") is False

    def test_state_false_still_moves_the_icon(self, game, shortcut_tree):
        """The preview icon is renamed even when no shortcut is written."""
        icon_temp = shortcut_tree["tmp"] / "icon_temp.ico"
        icon_temp.write_bytes(b"data")
        icon_final = shortcut_tree["tmp"] / "final.ico"

        shortcuts.create_shortcut(game, False, "appmenu", str(icon_temp), str(icon_final))

        assert icon_final.is_file()
        assert icon_temp.exists() is False

    def test_missing_icon_is_not_an_error(self, game, shortcut_tree):
        shortcuts.create_shortcut(
            game, True, "appmenu", str(shortcut_tree["tmp"] / "absent.ico"), ""
        )
        assert shortcuts.shortcut_exists(game, "appmenu")


class TestRemoveShortcut:
    def test_removes_appmenu(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "appmenu", "", "")
        shortcuts.remove_shortcut(game, "appmenu")
        assert shortcuts.shortcut_exists(game, "appmenu") is False

    def test_removes_desktop(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "desktop", "", "")
        shortcuts.remove_shortcut(game, "desktop")
        assert shortcuts.shortcut_exists(game, "desktop") is False

    def test_both_removes_both(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "both", "", "")
        shortcuts.remove_shortcut(game, "both")
        assert shortcuts.shortcut_exists(game, "both") is False

    def test_removing_a_missing_shortcut_is_not_an_error(self, game, shortcut_tree):
        shortcuts.remove_shortcut(game, "both")


class TestShortcutExists:
    def test_no_shortcut_yet(self, game, shortcut_tree):
        assert shortcuts.shortcut_exists(game, "appmenu") is False
        assert shortcuts.shortcut_exists(game, "desktop") is False
        assert shortcuts.shortcut_exists(game, "both") is False

    def test_appmenu_only(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "appmenu", "", "")
        assert shortcuts.shortcut_exists(game, "appmenu") is True
        assert shortcuts.shortcut_exists(game, "desktop") is False
        # "both" means "anywhere", not "everywhere"
        assert shortcuts.shortcut_exists(game, "both") is True

    def test_desktop_only(self, game, shortcut_tree):
        shortcuts.create_shortcut(game, True, "desktop", "", "")
        assert shortcuts.shortcut_exists(game, "both") is True


def _make_image(path, width, height):
    Image.new("RGB", (width, height), "red").save(path)


class TestFindLargestResolution:
    def test_picks_the_largest_by_area(self, tmp_path):
        _make_image(tmp_path / "small.png", 10, 10)
        _make_image(tmp_path / "large.png", 64, 64)
        _make_image(tmp_path / "tall.png", 8, 200)  # 1600 px, less than 4096

        assert shortcuts.find_largest_resolution(str(tmp_path)) == str(
            tmp_path / "large.png"
        )

    def test_ignores_files_that_are_not_images(self, tmp_path):
        _make_image(tmp_path / "icon.png", 16, 16)
        (tmp_path / "notes.txt").write_text("not an image")
        (tmp_path / "fake.png").write_text("also not an image")

        assert shortcuts.find_largest_resolution(str(tmp_path)) == str(
            tmp_path / "icon.png"
        )

    def test_ignores_subdirectories(self, tmp_path):
        nested = tmp_path / "sub"
        nested.mkdir()
        _make_image(nested / "huge.png", 512, 512)
        _make_image(tmp_path / "small.png", 32, 32)

        assert shortcuts.find_largest_resolution(str(tmp_path)) == str(
            tmp_path / "small.png"
        )

    def test_returns_none_for_an_empty_directory(self, tmp_path):
        assert shortcuts.find_largest_resolution(str(tmp_path)) is None

    def test_accepts_other_supported_extensions(self, tmp_path):
        _make_image(tmp_path / "big.jpg", 128, 128)
        _make_image(tmp_path / "small.png", 16, 16)

        assert shortcuts.find_largest_resolution(str(tmp_path)) == str(
            tmp_path / "big.jpg"
        )
