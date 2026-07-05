# pyright: reportUnsupportedDunderAll=false
"""Fungus Launcher — a game library manager for Linux/Wine."""

__all__ = [
    "ConfigManager",
    "FungusApp",
    "Game",
    "GameLauncher",
    "GameLibrary",
    "LaunchHandle",
    "Main",
    "PathManager",
    "SandboxWarningDialog",
    "SettingsDialog",
    "app_dir",
    "config_file_path",
    "desktop_dir",
    "envar_dir",
    "format_title",
    "fungus_launcher_dir",
    "fungus_png",
    "fungus_run",
    "fungus_version",
    "icons_dir",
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
        "GameLauncher": "fungus.game_launcher",
        "GameLibrary": "fungus.game_model",
        "LaunchHandle": "fungus.game_launcher",
        "Main": "fungus.main_window",
        "PathManager": "fungus.path_manager",
        "SandboxWarningDialog": "fungus.dialogs",
        "SettingsDialog": "fungus.settings_dialog",
        "format_title": "fungus.utils_pure",
    }
    if name in _modules:
        import importlib

        mod = importlib.import_module(_modules[name])
        return getattr(mod, name.replace("_", "")) if name.startswith("_") else getattr(mod, name)
    # Fall back to module-level constants
    from fungus.constants import (
        app_dir,
        config_file_path,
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
        "config_file_path": config_file_path,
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
