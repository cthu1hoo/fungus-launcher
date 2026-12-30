"""Configuration manager using Python's configparser (INI format)."""

import configparser
from pathlib import Path

from fungus.logger import get_logger
from fungus.path_manager import PathManager

log = get_logger(__name__)

__all__ = ["ConfigManager", "config_dir", "config_path"]

_CONFIG_SECTION = "settings"


def config_dir() -> Path:
    """Directory holding config.ini, resolved on every call.

    This used to be a module-level constant, so the path was frozen at import
    time: patching ``XDG_CONFIG_HOME`` afterwards (which is what the test
    fixtures do) had no effect and ``ConfigManager`` read the real
    ``~/.config/fungus-launcher/config.ini`` - CLEANUP.md 5.10.
    """
    return Path(PathManager.user_config("fungus-launcher"))


def config_path() -> Path:
    """Path of config.ini, resolved on every call."""
    return config_dir() / "config.ini"

_DEFAULTS = {
    "default-runner": "GE-Proton",
    "discrete-gpu": "False",
    "show-hidden": "False",
    "x11-windowing": "False",
    "game-directories": "",
}


class ConfigManager:
    """Thin wrapper around configparser for the fungus-launcher settings."""

    def __init__(self):
        self._config = configparser.ConfigParser()
        self._config[_CONFIG_SECTION] = dict(_DEFAULTS)
        self._load()

    # ── public helpers ──────────────────────────────────────────────────

    def get(self, key: str, fallback: str = "") -> str:
        """Return the value for *key* as a string."""
        return self._config.get(_CONFIG_SECTION, key, fallback=fallback)

    def get_bool(self, key: str, fallback: bool = False) -> bool:
        """Return the value for *key* interpreted as a boolean."""
        raw = self._config.get(_CONFIG_SECTION, key, fallback=str(fallback))
        return raw.strip().lower() in ("true", "1", "yes", "on")

    def set(self, key: str, value) -> None:
        """Store *value* for *key* (converted to string)."""
        self._config.set(_CONFIG_SECTION, key, str(value))

    # ── Global environment variables ──────────────────────────────────

    def get_envars(self) -> list[str]:
        """Return global environment variables as a list of KEY=VALUE strings."""
        raw = self._config.get(_CONFIG_SECTION, "environment", fallback="").strip()
        if not raw:
            return []
        return [line for line in raw.splitlines() if line.strip()]

    def set_envars(self, envvars: list[str]) -> None:
        """Store global environment variables as a multiline string."""
        if envvars:
            self._config.set(_CONFIG_SECTION, "environment", "\n".join(envvars))
        else:
            # Remove the key if empty to keep INI clean
            try:
                self._config.remove_option(_CONFIG_SECTION, "environment")
            except KeyError:
                pass

    def save(self) -> None:
        """Persist the current state to disk."""
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            self._config.write(fh)

    # ── internal ────────────────────────────────────────────────────────

    def _load(self) -> None:
        path = config_path()
        if path.is_file():
            self._read_file(path)

    def _read_file(self, path: Path) -> None:
        """Read an INI file, handling legacy key=value format gracefully."""
        try:
            self._config.read(path, encoding="utf-8")
        except UnicodeDecodeError:
            log.error("%s is not valid UTF-8; keeping the default settings", path)
        except configparser.Error:
            # File exists but isn't valid INI — fall back to legacy parser
            self._read_legacy(path)

    def _read_legacy(self, path: Path) -> None:
        """Parse old-style key=value files (no sections, optional quoting).

        Only keys present in ``_DEFAULTS`` are imported; stray or deprecated
        entries are silently ignored.
        """
        try:
            with open(path, encoding="utf-8") as fh:
                for raw_line in fh:
                    if (line := raw_line.strip()) and "=" in line \
                       and not line.startswith(";") and not line.startswith("#"):
                        key, value = line.split("=", 1)
                        key = key.strip()
                        if key in _DEFAULTS:
                            value = value.strip().strip('"').strip("'")
                            self._config.set(_CONFIG_SECTION, key, value)
        except (OSError, UnicodeDecodeError):
            # Unreadable or non-UTF-8: keep the defaults rather than raising.
            # An unhandled UnicodeDecodeError here used to stop the launcher
            # from starting at all - CLEANUP.md 5.4.
            log.error("Could not read %s; keeping the default settings", path)
