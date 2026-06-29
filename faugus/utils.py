#!/usr/bin/python3

import re
import subprocess
import unicodedata
from pathlib import Path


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
