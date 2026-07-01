"""Faugus Launcher — a game library manager for Linux/Wine."""

__all__ = [
    "VERSION",
    "ConfigManager",
    "ConfirmationDialog",
    "FaugusApp",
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
    "faugus_launcher_dir",
    "faugus_notification",
    "faugus_png",
    "faugus_run",
    "format_title",
    "icons_dir",
    "latest_games",
    "load_games_json",
    "run_file",
    "running_games",
    "save_games_json",
    "update_game_field",
    "update_games_and_config",
]

__version__ = "0.1.0"

from faugus.app import FaugusApp, update_games_and_config
from faugus.config_manager import ConfigManager
from faugus.constants import (
    VERSION,
    app_dir,
    backup_dir,
    config_file_dir,
    desktop_dir,
    envar_dir,
    faugus_launcher_dir,
    faugus_notification,
    faugus_png,
    faugus_run,
    icons_dir,
    latest_games,
    running_games,
)
from faugus.dialogs import ConfirmationDialog, SandboxWarningDialog
from faugus.game_model import Game, load_games_json, save_games_json, update_game_field
from faugus.main_window import Main
from faugus.path_manager import PathManager
from faugus.settings_dialog import SettingsDialog
from faugus.utils import format_title, run_file
