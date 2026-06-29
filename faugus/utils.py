#!/usr/bin/python3

import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path

from faugus.config_manager import ConfigManager

from faugus.constants import (
    faugus_run,
)

def get_desktop_dir():
    try:
        return subprocess.check_output(['xdg-user-dir', 'DESKTOP'], text=True).strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        print("xdg-user-dir not found or failed; falling back to ~/Desktop")
        return str(Path.home() / 'Desktop')


def format_title(title):
    title = title.strip().lower()
    title = re.sub(r"[^a-z0-9 ]+", "", title)
    return re.sub(r"\s+", "-", title)


def convert_runner(runner):
    if runner == "Proton-GE Latest":
        return "GE-Proton Latest (default)"

    if runner == "GE-Proton Latest (default)":
        return "Proton-GE Latest"

    if runner == "UMU-Proton Latest":
        return ""

    if runner == "":
        return "UMU-Proton Latest"

    return runner


def _validate_text(entry):
    text = entry.get_text()
    for i, c in enumerate(text):
        if c.isalpha() and "LATIN" not in unicodedata.name(c, ""):
            new_text = text[:i] + text[i+1:]
            entry.set_text(new_text)
            entry.set_position(i)
            break


def update_games_and_config():
    """Migrate games.json and config.ini to the latest schema.

    Handles runner-name renames, empty playtime normalisation,
    and deprecated key removal.  Called once at startup by both
    the launcher (app.py) and the standalone runner (faugus_run.py).
    """
    from faugus.constants import games_json, config_file_dir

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

    config_path = Path(config_file_dir)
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

def run_file(file_path):
    """Launch a file (e.g. .reg) via faugus_run.

    Called when the user double-clicks a file associated with the launcher.
    """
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
    command_parts.append(
        os.path.expanduser(f'WINEPREFIX="{default_prefix}/default"')
    )
    command_parts.append("GAMEID=default")
    if default_runner:
        command_parts.append(f'PROTONPATH="{default_runner}"')
    command_parts.append(f'"{faugus_run}"')
    if file_path.endswith(".reg"):
        command_parts.append(f'regedit "{file_path}"')
    else:
        command_parts.append(f'"{file_path}"')

    command = " ".join(command_parts)
    subprocess.run([faugus_run, command], cwd=file_dir, check=False)
