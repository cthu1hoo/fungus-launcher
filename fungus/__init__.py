# pyright: reportUnsupportedDunderAll=false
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
    "update_game_field"
]

__version__ = "0.1.0"

# Lazy imports — avoids loading GTK/GI dependencies when only
# pure modules (e.g. game_model, config_manager) are needed.

def __getattr__(name):
    """Lazy-load symbols on first access."""
    _modules = {
        "FungusApp": "fungus.app",
        "ConfigManager": "fungus.config_manager",
        "Game": "fungus.game_model",
        "Main": "fungus.main_window",
        "PathManager": "fungus.path_manager",
        "SandboxWarningDialog": "fungus.dialogs",
        "SettingsDialog": "fungus.settings_dialog",
        "format_title": "fungus.utils_pure",
        "load_games_json": "fungus.game_model",
        "save_games_json": "fungus.game_model",
        "update_game_field": "fungus.game_model",
    }
    if name in _modules:
        import importlib

        mod = importlib.import_module(_modules[name])
        return getattr(mod, name.replace("_", "")) if name.startswith("_") else getattr(mod, name)
    # Fall back to module-level constants
    from fungus.constants import (
        app_dir,
        backup_dir,
        config_file_dir,
        desktop_dir,
        envar_dir,
        fungus_launcher_dir,
        fungus_png,
        fungus_run,
        icons_dir,
        fungus_version,
    )

    _constants = {
        "app_dir": app_dir,
        "backup_dir": backup_dir,
        "config_file_dir": config_file_dir,
        "desktop_dir": desktop_dir,
        "envar_dir": envar_dir,
        "fungus_launcher_dir": fungus_launcher_dir,
        "fungus_png": fungus_png,
        "fungus_run": fungus_run,
        "icons_dir": icons_dir,
        "fungus_version": fungus_version,
    }
    if name in _constants:
        return _constants[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
