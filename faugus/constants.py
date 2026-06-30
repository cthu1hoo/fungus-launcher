#!/usr/bin/python3

import gettext
import os
import subprocess

from pathlib import Path

from faugus.language_config import LOCALE_DIR, lang
from faugus.path_manager import PathManager

VERSION = "@VERSION@-@RELEASE@"

def get_desktop_dir():
    try:
        return subprocess.check_output(['xdg-user-dir', 'DESKTOP'], text=True).strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        print("xdg-user-dir not found or failed; falling back to ~/Desktop")
        return str(Path.home() / 'Desktop')

# ── System data paths (installed with the package) ──────────────────────
faugus_banner = PathManager.system_data('faugus-launcher/faugus-banner.png')
faugus_notification = PathManager.system_data('faugus-launcher/faugus-notification.ogg')

# ── User config / data paths ────────────────────────────────────────────
faugus_launcher_dir = PathManager.user_config('faugus-launcher')
prefixes_dir = str(Path.home() / 'Faugus')
logs_dir = PathManager.user_config('faugus-launcher/logs')
icons_dir = PathManager.user_config('faugus-launcher/icons')
banners_dir = PathManager.user_config('faugus-launcher/banners')
config_file_dir = PathManager.user_config('faugus-launcher/config.ini')
envar_dir = PathManager.user_config('faugus-launcher/envar.txt')
share_dir = PathManager.user_data()
backup_dir = PathManager.user_config("faugus-launcher/games-backup")

app_dir = PathManager.user_data('applications')
faugus_png = PathManager.get_icon('faugus-launcher.png')

# ── Binary / runtime paths ──────────────────────────────────────────────
faugus_run = PathManager.find_binary('faugus-run')
faugus_proton_manager = PathManager.find_binary('faugus-proton-manager')
umu_run = PathManager.user_data('faugus-launcher/umu-run')

games_json = PathManager.user_config('faugus-launcher/games.json')
latest_games = PathManager.user_config('faugus-launcher/latest-games.txt')
faugus_launcher_share_dir = PathManager.user_data('faugus-launcher')
running_games = PathManager.user_data('faugus-launcher/running_games.json')

# ── Computed paths ─────────────────────────────────────────────────────
desktop_dir = get_desktop_dir()

# ── Flags & defaults ────────────────────────────────────────────────────
faugus_backup = False

def setup_i18n():
    """Set up gettext translation and expose ``_`` as a module-level symbol.

    The caller can access it via ``from faugus.constants import _`` or by
    importing the whole package.
    """
    try:
        translation = gettext.translation(
            'faugus-launcher',
            localedir=LOCALE_DIR,
            languages=[lang] if lang else ['en_US'],
        )
        translation.install()
        return translation.gettext
    except FileNotFoundError:
        gettext.install('faugus-launcher', localedir=LOCALE_DIR)
        return gettext.gettext


# ── Ensure required directories exist ───────────────────────────────────
os.makedirs(faugus_launcher_share_dir, exist_ok=True)
os.makedirs(faugus_launcher_dir, exist_ok=True)
