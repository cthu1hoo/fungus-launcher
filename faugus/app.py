#!/usr/bin/python3

import gi
import json
import os
import subprocess
import sys
from pathlib import Path

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gio

from faugus.config_manager import ConfigManager
from faugus.constants import (
    config_file_dir,
    games_json,
    faugus_run,
    umu_run,
)
from faugus.dark_theme import apply_dark_theme
from faugus.path_manager import PathManager
from faugus.utils import format_title


class FaugusApp(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id="io.github.Faugus.faugus-launcher",
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        self.window = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        os.environ["GTK_USE_PORTAL"] = "1"
        apply_dark_theme()

    def do_activate(self):
        if not self.window:
            from faugus_launcher import Main  # Main lives in launcher until Phase 7

            self.window = Main(self)
        self.window.present()

    def do_open(self, files, n_files, hint):
        self.do_activate()
        for file in files:
            run_file(file.get_path())


def run_file(file_path):
    cfg = ConfigManager()

    default_prefix = cfg.config.get("default-prefix", "").strip('"')
    disable_hidraw = cfg.config.get("disable-hidraw", "False") == "True"
    prevent_sleep = cfg.config.get("prevent-sleep", "False") == "True"
    default_runner = cfg.config.get("default-runner", "").strip('"')

    if file_path.endswith(".reg"):
        disable_hidraw = False
        prevent_sleep = False

    file_dir = os.path.dirname(os.path.abspath(file_path))
    command_parts = []

    if disable_hidraw:
        command_parts.append("PROTON_DISABLE_HIDRAW=1")
    if prevent_sleep:
        command_parts.append("PREVENT_SLEEP=1")
    command_parts.append(os.path.expanduser(f'WINEPREFIX="{default_prefix}/default"'))
    command_parts.append("GAMEID=default")
    if default_runner:
        command_parts.append(f'PROTONPATH="{default_runner}"')
    command_parts.append(f'"{umu_run}"')
    if file_path.endswith(".reg"):
        command_parts.append(f'regedit "{file_path}"')
    else:
        command_parts.append(f'"{file_path}"')

    command = " ".join(command_parts)
    subprocess.run([faugus_run, command], cwd=file_dir, check=False)


def update_games_and_config():
    if os.path.exists(games_json):
        try:
            with open(games_json, encoding="utf-8") as f:
                games = json.load(f)
        except json.JSONDecodeError:
            games = []

        changed = False

        for game in games:
            title = game.get("title", "")
            if title:
                formatted = format_title(title)
                if game.get("gameid") != formatted:
                    game["gameid"] = formatted
                    changed = True

            if game.get("playtime", "") == "":
                game["playtime"] = 0
                changed = True

            runner = game.get("runner")
            if runner == "Proton-EM":
                game["runner"] = "Proton-EM Latest"
                changed = True
            elif runner == "GE-Proton":
                game["runner"] = "Proton-GE Latest"
                changed = True
            elif runner == "Steam":
                for key in ("disable_hidraw", "prevent_sleep"):
                    if game.get(key, "") != "":
                        game[key] = ""
                        changed = True

        if changed:
            with open(games_json, "w", encoding="utf-8") as f:
                json.dump(games, f, indent=4, ensure_ascii=False)

    config_path = Path(PathManager.user_config("faugus-launcher/config.ini"))
    if not config_path.exists():
        return

    lines = config_path.read_text(encoding="utf-8").splitlines()
    new_lines = []
    changed = False

    for raw_line in lines:
        if raw_line.startswith("default-runner="):
            value = raw_line.split("=", 1)[1].strip('"')

            if value == "GE-Proton":
                new_lines.append('default-runner="Proton-GE Latest"')
                changed = True
            elif value == "Proton-EM":
                new_lines.append('default-runner="Proton-EM Latest"')
                changed = True
            else:
                new_lines.append(raw_line)
        else:
            new_lines.append(raw_line)

    if changed:
        config_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
