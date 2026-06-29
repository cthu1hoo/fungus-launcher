#!/usr/bin/python3

import gi
import json
import os
import subprocess
import sys
from pathlib import Path

IS_RPM_BUILD = "@IS_RPM_BUILD@"
PYTHON_SITE_PACKAGES = "@PYTHON_SITE_PACKAGES@"

# only for custom builds, use system paths for RPM packages
if IS_RPM_BUILD == "true":
    pass
else:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dev_site_packages = os.path.join(base_dir, PYTHON_SITE_PACKAGES)
    sys.path.insert(0, dev_site_packages)

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib, Gio, Pango
from PIL import Image

from faugus.dark_theme import apply_dark_theme

# ── Phase 1: extracted constants & utilities ───────────────────────────
from faugus.constants import (
    VERSION,
    faugus_launcher_dir,
    faugus_run,
    umu_run,
    games_json,
    latest_games,
    running_games,
    setup_i18n,
)


# ── Phase 2: extracted application core ────────────────────────────────
from faugus.app import FaugusApp, run_file, update_games_and_config

# ── Phase 3: extracted game model & I/O helpers ────────────────────────
from faugus.game_model import (
    Game,
    load_games_json as _load_games_json,
    save_games_json as _save_games_json,
    backup_games_file as _backup_games_file,
    update_latest_games_file as _update_latest_games_file,
    remove_game_from_latest_games_file as _remove_game_from_latest_games_file,
)

# ── Phase 4: extracted dialog classes ──────────────────────────────────
from faugus.dialogs import DuplicateDialog, ConfirmationDialog

# ── Phase 5: extracted Settings dialog ─────────────────────────────────
from faugus.settings_dialog import SettingsDialog

# ── Phase 6: extracted AddGame dialog ──────────────────────────────────
from faugus.add_game_dialog import AddGame

# ── Phase 7: extracted Main window & process manager ───────────────────
from faugus.main_window import Main

# ── i18n (must happen before any UI code) ─────────────────────────────
_ = setup_i18n()

# FaugusApp imported from faugus.app (Phase 2)
# SettingsDialog, Game, DuplicateDialog, ConfirmationDialog — all imported above.
# run_file and update_games_and_config imported from faugus.app (Phase 2).


def faugus_launcher():
    os.environ["GTK_USE_PORTAL"] = "1"
    apply_dark_theme()

    if len(sys.argv) == 1:
        app = Main()
        app.connect("destroy", app.on_destroy)
        Gtk.main()

    elif len(sys.argv) == 2:
        if sys.argv[1] == "--hide":
            app = Main()
            app.hide()
            app.connect("destroy", app.on_destroy)
            Gtk.main()

    else:
        print("Invalid arguments")

def main():
    app = FaugusApp()
    app.run(sys.argv)

if __name__ == "__main__":
    update_games_and_config()
    main()
