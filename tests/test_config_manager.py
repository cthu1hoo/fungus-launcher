"""Tests for fungus.config_manager — ConfigManager INI wrapper."""

import os
from unittest.mock import patch

import pytest

from fungus.config_manager import ConfigManager, config_path


@pytest.fixture()
def config_file(tmp_config_dir):
    """Return a path for the config.ini file and ensure clean state."""
    config_dir = tmp_config_dir / "fungus-launcher"
    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir / "config.ini"


@pytest.fixture()
def config_manager(config_file):
    """Return a ConfigManager instance backed by a temporary file.

    The ``tmp_config_dir`` fixture behind ``config_file`` patches
    ``XDG_CONFIG_HOME``, and ``config_path()`` resolves it per call, so no
    monkey-patching of module state is needed here (CLEANUP.md 5.10).
    """
    return ConfigManager()


class TestConfigManagerDefaults:
    def test_default_runner(self, config_manager):
        assert config_manager.get("default-runner") == "GE-Proton"

    def test_default_discrete_gpu(self, config_manager):
        assert config_manager.get("discrete-gpu") == "False"

    def test_default_show_hidden(self, config_manager):
        assert config_manager.get("show-hidden") == "False"

    def test_default_game_directories(self, config_manager):
        assert config_manager.get("game-directories") == ""


class TestConfigManagerGetSet:
    def test_set_and_get(self, config_manager):
        config_manager.set("default-runner", "Proton-9.0")
        assert config_manager.get("default-runner") == "Proton-9.0"

    def test_get_nonexistent_key_returns_empty(self, config_manager):
        assert config_manager.get("nonexistent-key") == ""

    def test_get_with_fallback(self, config_manager):
        assert config_manager.get("nonexistent-key", "fallback") == "fallback"


class TestConfigManagerBool:
    def test_true_values(self, config_manager):
        for val in ("True", "true", "1", "Yes", "yes", "ON", "on"):
            config_manager.set("discrete-gpu", val)
            assert config_manager.get_bool("discrete-gpu") is True

    def test_false_values(self, config_manager):
        for val in ("False", "false", "0", "No", "no", "OFF", "off"):
            config_manager.set("discrete-gpu", val)
            assert config_manager.get_bool("discrete-gpu") is False

    def test_default_false(self, config_manager):
        assert config_manager.get_bool("nonexistent-key") is False

    def test_custom_fallback(self, config_manager):
        assert config_manager.get_bool("nonexistent-key", fallback=True) is True


class TestConfigManagerSave:
    def test_save_and_reload(self, config_manager, config_file):
        config_manager.set("discrete-gpu", "True")
        config_manager.set("game-directories", "/home/user/Games")
        config_manager.save()

        # Reload from disk
        fresh = ConfigManager()
        assert fresh.get("discrete-gpu") == "True"
        assert fresh.get("game-directories") == "/home/user/Games"

    def test_save_creates_directory(self, config_manager, tmp_path):
        """save() creates the config tree when it does not exist yet."""
        missing = tmp_path / "absent"
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(missing)}):
            config_manager.save()
            assert (missing / "fungus-launcher").is_dir()
            assert (missing / "fungus-launcher" / "config.ini").is_file()

    def test_save_overwrites_existing(self, config_manager, config_file):
        config_manager.set("default-runner", "GE-Proton9-11")
        config_manager.save()

        config_manager.set("default-runner", "Proton-10")
        config_manager.save()

        # Reload
        fresh = ConfigManager()
        assert fresh.get("default-runner") == "Proton-10"


class TestConfigManagerLegacy:
    def test_legacy_key_value_format(self, config_file):
        # Write a legacy-style config (no section header)
        config_file.write_text(
            'default-runner = GE-Proton-GE-Latest\ndiscrete-gpu = true\n'
            '; comment line\nshow-hidden = false\n'
        )

        mgr = ConfigManager()

        assert mgr.get("default-runner") == "GE-Proton-GE-Latest"
        assert mgr.get_bool("discrete-gpu") is True
        assert mgr.get("show-hidden") == "false"

    def test_legacy_ignores_unknown_keys(self, config_file):
        config_file.write_text("unknown-key = something\ndefault-runner = TestRunner\n")

        mgr = ConfigManager()

        assert mgr.get("default-runner") == "TestRunner"
        assert mgr.get("unknown-key") == ""  # not in defaults


class TestConfigPathIsolation:
    """5.10: the config path must follow XDG_CONFIG_HOME at call time.

    ``_config_path`` used to be a module-level constant, so these three
    assertions failed against the previous implementation: patching
    ``XDG_CONFIG_HOME`` changed nothing and ``ConfigManager`` read the real
    ``~/.config/fungus-launcher/config.ini``.
    """

    def test_config_path_follows_xdg_config_home(self, tmp_config_dir):
        assert config_path() == tmp_config_dir / "fungus-launcher" / "config.ini"

    def test_config_path_is_not_frozen_at_import(self, tmp_path):
        before = config_path()
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(tmp_path / "other")}):
            after = config_path()
        assert before != after
        assert after == tmp_path / "other" / "fungus-launcher" / "config.ini"

    def test_save_and_reload_stay_inside_the_patched_tree(self, tmp_config_dir):
        manager = ConfigManager()
        manager.set("default-runner", "Isolated-Runner")
        manager.save()

        written = tmp_config_dir / "fungus-launcher" / "config.ini"
        assert written.is_file()
        assert "Isolated-Runner" in written.read_text(encoding="utf-8")
        assert ConfigManager().get("default-runner") == "Isolated-Runner"


class TestLegacyConfigReader:
    """5.4: the pre-INI ``key=value`` format, and the "known keys only" rule.

    ``_read_legacy`` only runs when ``configparser`` rejects the file, so the
    first test pins that trigger; the rest exercise the reader itself.
    """

    def test_a_file_without_a_section_header_triggers_the_legacy_reader(
        self, config_file
    ):
        config_file.write_text("default-runner = Legacy-Proton\n")

        assert ConfigManager().get("default-runner") == "Legacy-Proton"

    def test_a_valid_ini_file_is_not_read_as_legacy(self, config_file):
        config_file.write_text("[settings]\ndefault-runner = Modern-Proton\n")

        assert ConfigManager().get("default-runner") == "Modern-Proton"

    def test_double_quoted_values_are_unquoted(self, config_file):
        config_file.write_text('game-directories = "/home/user/Games"\n')

        assert ConfigManager().get("game-directories") == "/home/user/Games"

    def test_single_quoted_values_are_unquoted(self, config_file):
        config_file.write_text("game-directories = '/home/user/Games'\n")

        assert ConfigManager().get("game-directories") == "/home/user/Games"

    def test_hash_comments_and_blank_lines_are_skipped(self, config_file):
        config_file.write_text(
            "# a comment\n\ndefault-runner = Runner\n\n; another comment\n"
        )

        assert ConfigManager().get("default-runner") == "Runner"

    def test_value_containing_equals_keeps_everything_after_the_first(self, config_file):
        config_file.write_text("game-directories = /a=1:/b=2\n")

        assert ConfigManager().get("game-directories") == "/a=1:/b=2"

    def test_whitespace_around_key_and_value_is_stripped(self, config_file):
        config_file.write_text("   default-runner   =    GE-Proton   \n")

        assert ConfigManager().get("default-runner") == "GE-Proton"

    def test_deprecated_keys_are_dropped(self, config_file):
        """start-maximized was removed by CLEANUP.md 2.14."""
        config_file.write_text("start-maximized = true\ndefault-runner = Runner\n")

        manager = ConfigManager()
        assert manager.get("start-maximized") == ""
        assert manager.get("default-runner") == "Runner"

    def test_a_legacy_file_with_no_known_keys_yields_the_defaults(self, config_file):
        config_file.write_text("nonsense = 1\nother = 2\n")

        assert ConfigManager().get("default-runner") == "GE-Proton"

    def test_legacy_values_survive_a_save_as_valid_ini(self, config_file):
        """Reading the old format and writing produces the new one."""
        config_file.write_text("default-runner = Legacy-Proton\n")

        manager = ConfigManager()
        manager.save()

        rewritten = config_file.read_text(encoding="utf-8")
        assert "[settings]" in rewritten
        assert ConfigManager().get("default-runner") == "Legacy-Proton"

    def test_a_non_utf8_config_falls_back_to_the_defaults(self, config_file):
        """A stray non-UTF-8 byte used to raise and stop the launcher starting."""
        config_file.write_bytes(b"[settings]\ndefault-runner = GE-\xff\xfeProton\n")

        assert ConfigManager().get("default-runner") == "GE-Proton"

    def test_read_legacy_swallows_an_unreadable_path(self, config_file, tmp_path):
        manager = ConfigManager()
        manager._read_legacy(tmp_path / "does-not-exist.ini")
        assert manager.get("default-runner") == "GE-Proton"

    def test_an_unreadable_file_is_ignored(self, config_file):
        if os.geteuid() == 0:
            pytest.skip("root ignores file permissions")
        config_file.write_text("default-runner = Hidden\n")
        config_file.chmod(0o000)
        try:
            assert ConfigManager().get("default-runner") == "GE-Proton"
        finally:
            config_file.chmod(0o600)
