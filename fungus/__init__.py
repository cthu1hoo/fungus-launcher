"""Fungus Launcher — a game library manager for Linux/Wine."""

__all__ = [
    "ConfigManager",
    "FungusApp",
    "Game",
    "Main",
    "PathManager",
    "SandboxWarningDialog",
    "SettingsDialog",
    "app_dir",
    "backup_dir",
    "config_file_dir",
    "desktop_dir",
    "envar_dir",
    "format_title",
    "fungus_launcher_dir",
    "fungus_png",
    "fungus_run",
    "fungus_version",
    "icons_dir",
    "load_games_json",
    "save_games_json",
    "update_game_field",
    "update_games_and_config",
]

__version__ = "0.1.0"

from fungus.app import FungusApp, update_games_and_config
from fungus.config_manager import ConfigManager
from fungus.constants import (
    fungus_version,
    app_dir,
    backup_dir,
    config_file_dir,
    desktop_dir,
    envar_dir,
    fungus_launcher_dir,
    fungus_png,
    fungus_run,
    icons_dir,
)
from fungus.dialogs import SandboxWarningDialog
from fungus.game_model import Game, load_games_json, save_games_json, update_game_field
from fungus.main_window import Main
from fungus.path_manager import PathManager
from fungus.settings_dialog import SettingsDialog
from fungus.utils import format_title
