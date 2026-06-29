#!/usr/bin/python3

import gi # type: ignore
import os
import subprocess
import sys

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gio # type: ignore

from faugus.config_manager import ConfigManager
from faugus.constants import faugus_run
from faugus.dark_theme import apply_dark_theme
from faugus.utils import update_games_and_config, run_file


class FaugusApp(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id="io.github.Faugus.faugus-launcher",
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        self.window = None

        update_games_and_config()

    def do_startup(self):
        Gtk.Application.do_startup(self)
        os.environ["GTK_USE_PORTAL"] = "1"
        apply_dark_theme()

    def do_activate(self):
        if not self.window:
            from faugus.main_window import Main

            self.window = Main(self)
        self.window.present()

    def do_open(self, files, n_files, hint):
        self.do_activate()
        for file in files:
            run_file(file.get_path())
