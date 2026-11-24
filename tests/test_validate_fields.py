"""``AddGame.validate_fields`` — CLEANUP.md 3.7.

The method only touches ``get_text()``, ``get_style_context()`` and
``notebook.set_current_page``, so a stub ``self`` exercises it without a
display.  These tests pin the behaviour the three hand-written branches used to
implement, including that *every* missing field gets the ``required`` class.
"""

from unittest.mock import patch

import pytest

from fungus.add_game_dialog import AddGame


class _StyleContext:
    def __init__(self):
        self.classes = set()

    def add_class(self, name):
        self.classes.add(name)

    def remove_class(self, name):
        self.classes.discard(name)


class _Entry:
    def __init__(self, text=""):
        self._text = text
        self._context = _StyleContext()
        self.tooltip = None

    def get_text(self):
        return self._text

    def get_style_context(self):
        return self._context

    def set_tooltip_text(self, text):
        self.tooltip = text


class _Notebook:
    def __init__(self):
        self.page = None

    def set_current_page(self, page):
        self.page = page


class _Stub:
    """Just enough of AddGameDialog for validate_fields."""

    validate_fields = AddGame.validate_fields

    def __init__(self, title="", prefix="", path=""):
        self.entry_title = _Entry(title)
        self.entry_prefix = _Entry(prefix)
        self.entry_path = _Entry(path)
        self.notebook = _Notebook()


@pytest.fixture()
def prefix_valid(monkeypatch):
    """Force the prefix-path check to accept anything."""
    monkeypatch.setattr("fungus.add_game_dialog.is_valid_prefix_path", lambda p: True)


@pytest.fixture()
def prefix_invalid(monkeypatch):
    """Force the prefix-path check to reject anything."""
    monkeypatch.setattr("fungus.add_game_dialog.is_valid_prefix_path", lambda p: False)


class TestValidateFields:
    def test_path_mode_rejects_missing_title_and_path(self):
        stub = _Stub(title="", path="")
        assert stub.validate_fields(entry="path") is False
        assert "required" in stub.entry_title.get_style_context().classes
        assert "required" in stub.entry_path.get_style_context().classes
        assert stub.notebook.page == 0

    def test_every_missing_field_is_marked_not_just_the_first(self):
        stub = _Stub(title="", prefix="", path="")
        assert stub.validate_fields(entry="path+prefix") is False
        for entry in (stub.entry_title, stub.entry_path, stub.entry_prefix):
            assert "required" in entry.get_style_context().classes

    def test_path_mode_ignores_the_prefix(self):
        """A bogus prefix must not fail validation when only the path is needed."""
        stub = _Stub(title="Game", path="/games/game.exe", prefix="/totally/wrong")
        with patch("fungus.add_game_dialog.is_valid_prefix_path", return_value=False):
            assert stub.validate_fields(entry="path") is True
        assert "invalid" not in stub.entry_prefix.get_style_context().classes

    def test_valid_prefix_passes(self, prefix_valid):
        stub = _Stub(title="Game", prefix="/prefixes/game", path="/games/game.exe")
        assert stub.validate_fields(entry="path+prefix") is True
        assert stub.notebook.page is None

    def test_invalid_prefix_is_marked_and_switches_tab(self, prefix_invalid):
        stub = _Stub(title="Game", prefix="/outside/prefix", path="/games/game.exe")
        assert stub.validate_fields(entry="path+prefix") is False
        assert "invalid" in stub.entry_prefix.get_style_context().classes
        assert "required" not in stub.entry_prefix.get_style_context().classes
        assert "Prefix must be inside" in (stub.entry_prefix.tooltip or "")
        assert stub.notebook.page == 1

    def test_stale_classes_are_cleared_on_every_call(self, prefix_valid):
        stub = _Stub(title="Game", prefix="/prefixes/game", path="/games/game.exe")
        stub.entry_title.get_style_context().add_class("required")
        stub.entry_prefix.get_style_context().add_class("invalid")

        assert stub.validate_fields(entry="path+prefix") is True
        assert "required" not in stub.entry_title.get_style_context().classes
        assert "invalid" not in stub.entry_prefix.get_style_context().classes
