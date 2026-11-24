#!/usr/bin/python3

import subprocess

from pathlib import Path

from fungus.logger import get_logger
from fungus.path_manager import PathManager

log = get_logger(__name__)

fungus_version = "@VERSION@-@RELEASE@"

def get_desktop_dir():
    try:
        return subprocess.check_output(['xdg-user-dir', 'DESKTOP'], text=True).strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        log.warning("xdg-user-dir not found or failed; falling back to ~/Desktop")
        return str(Path.home() / 'Desktop')

# ── User config / data paths ────────────────────────────────────────────
fungus_launcher_dir = PathManager.user_config('fungus-launcher')
icons_dir = PathManager.user_config('fungus-launcher/icons')
config_file_path = PathManager.user_config('fungus-launcher/config.ini')
share_dir = PathManager.user_data()

app_dir = PathManager.user_data('applications')
fungus_png = PathManager.get_icon('fungus-launcher.png')

# ── Binary / runtime paths ──────────────────────────────────────────────
fungus_run = PathManager.find_binary('fungus-run')
fungus_proton_manager = PathManager.find_binary('fungus-proton-manager')
umu_run = PathManager.user_data('fungus-launcher/umu-run')

games_dir = PathManager.user_config('fungus-launcher/games')
games_json = PathManager.user_config('fungus-launcher/games.json')
prefixes_dir = PathManager.user_config('fungus-launcher/prefixes')
fungus_launcher_share_dir = PathManager.user_data('fungus-launcher')

# ── Computed paths ─────────────────────────────────────────────────────
desktop_dir = get_desktop_dir()

# Steam's compatibility-tool directory, as a fragment relative to the XDG data
# dir.  Deliberately not a resolved absolute path: several callers (and tests)
# resolve it against a patched ``share_dir`` at call time (CLEANUP.md 3.9).
COMPAT_TOOLS_SUBPATH = "Steam/compatibilitytools.d"

# ── Flags & defaults ────────────────────────────────────────────────────
fungus_backup = False


# No directory creation here.  Importing this module used to mkdir the config,
# data and prefixes trees as a side effect, which meant every tool that merely
# imported a constant (a test, a future CLI) wrote into the user's home.  Each
# consumer creates what it writes into: GameLibrary.__init__ (games),
# ConfigManager.save (config.ini), umu_manager (share dir), proton_manager
# (compat tools), AddGame (icons), main_window (a prefix) — CLEANUP.md 4.8.
