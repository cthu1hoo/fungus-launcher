#!/usr/bin/python3

import json
import os
import re
import unicodedata
from pathlib import Path

import gi
gi.require_version('Pango', '1.0')
from gi.repository import Pango  # type: ignore


def format_title(title):
    title = title.strip().lower()
    title = re.sub(r"[^a-z0-9 ]+", "", title)
    return re.sub(r"\s+", "-", title)


def is_valid_prefix_path(path: str) -> bool:
    """Check whether *path* lies within the configured prefixes directory.

    Returns ``True`` only if the resolved path is the prefixes directory
    itself or a descendant of it.
    """
    from fungus.constants import prefixes_dir

    expanded = os.path.expanduser(path)
    resolved = os.path.realpath(expanded)
    safe_root = os.path.realpath(prefixes_dir)

    return resolved == safe_root or resolved.startswith(safe_root + os.sep)


def is_safe_prefix_path(path: str) -> bool:
    """Check whether *path* is a safe target for recursive deletion.

    Returns ``True`` only if the resolved path lies within the fungus
    user-data or user-config directories (``~/.local/share/fungus-launcher``
    or ``~/.config/fungus-launcher``), or is one of those directories
    itself.
    """
    from fungus.path_manager import PathManager

    expanded = os.path.expanduser(path)
    resolved = os.path.realpath(expanded)

    safe_roots = [
        os.path.realpath(PathManager.user_data()),
        os.path.realpath(PathManager.user_config()),
    ]

    for root in safe_roots:
        if resolved == root or resolved.startswith(root + os.sep):
            return True

    return False




def _validate_text(entry):
    text = entry.get_text()
    for i, c in enumerate(text):
        if c.isalpha() and "LATIN" not in unicodedata.name(c, ""):
            new_text = text[:i] + text[i+1:]
            entry.set_text(new_text)
            entry.set_position(i)
            break


def _resolve_runner_to_directory(runner):
    """Resolve an old-style runner name to the actual directory on disk.

    If a matching directory exists in compatibilitytools.d, return it.
    Otherwise fall back to the newest installed version of that family,
    or None if nothing is available.
    """
    from fungus.constants import share_dir

    compat_path = Path(share_dir) / "Steam/compatibilitytools.d"
    if not compat_path.exists():
        return None

    # Direct directory names pass through unchanged
    if (compat_path / runner).is_dir():
        return runner

    old_aliases = {
        "Proton-GE Latest": "GE-Proton",
        "GE-Proton Latest (default)": "GE-Proton",
        "Proton-EM Latest": "Proton-EM",
        "UMU-Proton Latest": None,  # no directory equivalent
    }

    family = old_aliases.get(runner)
    if family is None:
        return None  # Linux-Native, Steam, or unknown — caller handles

    # Find matching directories in compatibilitytools.d
    matches = [
        d for d in compat_path.iterdir()
        if d.is_dir() and d.name.startswith(family)
    ]
    if not matches:
        return None  # user hasn't installed any version yet

    def sort_key(d):
        parts = re.split(r'(\d+)', d.name.replace(family, ''))
        return [int(p) if p.isdigit() else p for p in parts]

    matches.sort(key=sort_key, reverse=True)
    return matches[0].name


def update_games_and_config():
    """Migrate games.json and config.ini to the latest schema.

    Handles runner-name renames, empty playtime normalisation,
    and deprecated key removal.  Called once at startup by both
    the launcher (app.py) and the standalone runner (fungus_run.py).

    Note: This function intentionally works with raw dicts instead of
    ``Game`` objects.  It runs before any ``Game`` instances are
    constructed and needs to touch fields that may not match the
    current ``Game`` dataclass schema (e.g. deprecated keys).
    """
    from fungus.constants import games_json, config_file_dir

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
            # Migrate old-style runner names to actual directory names
            if runner in ("Linux-Native", "Steam"):
                del game["runner"]
            elif runner is not None:
                resolved = _resolve_runner_to_directory(runner)
                if resolved and resolved != runner:
                    game["runner"] = resolved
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

            resolved = _resolve_runner_to_directory(value)
            if resolved and resolved != value:
                new_lines.append(f'default-runner="{resolved}"')
                changed = True
            else:
                # Keep as-is (including empty, Linux-Native, Steam — they pass through)
                new_lines.append(raw_line)
        else:
            new_lines.append(raw_line)

    if changed:
        config_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

def populate_combobox_with_runners(combobox):
    """Populate a GTK ComboBoxText with available Proton/compatibility tool runners.

    Scans ``<share_dir>/Steam/compatibilitytools.d/`` for directories,
    sorts them by natural version ordering (newest first), and sets the
    first item as active.  The cell renderer is configured for ellipsiation.
    """
    from fungus.constants import share_dir

    runner_path = f'{share_dir}/Steam/compatibilitytools.d/'
    versions = []

    try:
        if os.path.exists(runner_path):
            for entry in os.listdir(runner_path):
                entry_path = os.path.join(runner_path, entry)
                if os.path.isdir(entry_path) and entry != "LegacyRuntime":
                    versions.append(entry)

            def version_key(v):
                parts = re.split(r'(\d+)', v)
                return [int(p) if p.isdigit() else p for p in parts]

            versions.sort(key=version_key, reverse=True)

            for version in versions:
                combobox.append_text(version)

    except Exception as e:
        print(f"Error accessing the directory: {e}")

    if versions:
        combobox.set_active(0)

    cell_renderer = combobox.get_cells()[0]
    cell_renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
    cell_renderer.set_property("max-width-chars", 20)


def has_proton_installed() -> bool:
    """Check whether any proton/compatibility tool directories exist on disk."""
    from fungus.constants import share_dir

    compat_path = Path(share_dir) / "Steam/compatibilitytools.d"
    if not compat_path.exists():
        return False

    for entry in compat_path.iterdir():
        if entry.is_dir() and entry.name not in ("LegacyRuntime",):
            return True
    return False


def is_executable_in_whitelist(exec_path: str, game_dirs: list[str]) -> bool:
    """Check whether *exec_path* resides inside one of the whitelisted directories.

    The executable directory (or the file itself) must be a prefix of, or equal
    to, at least one whitelisted directory.

    Returns ``True`` if *game_dirs* is empty (no whitelist configured) or if the
    executable path falls within a whitelisted directory.
    """
    if not game_dirs:
        return True  # no whitelist configured — allow everything

    exec_dir = os.path.realpath(os.path.dirname(os.path.abspath(exec_path)))
    print(f"[sandbox-check] exec_path={exec_path!r}")
    print(f"[sandbox-check] exec_dir={exec_dir!r}")
    print(f"[sandbox-check] game_dirs={game_dirs!r}")

    for whitelisted in game_dirs:
        wl_real = os.path.realpath(whitelisted)
        match_exact = exec_dir == wl_real
        match_prefix = exec_dir.startswith(wl_real + os.sep)
        print(f"[sandbox-check]   wl={whitelisted!r} -> realpath={wl_real!r}")
        print(f"[sandbox-check]     exact match: {match_exact}")
        print(f"[sandbox-check]     prefix match: {match_prefix}")
        if match_exact or match_prefix:
            print(f"[sandbox-check]   => MATCH")
            return True

    print(f"[sandbox-check]   => NO MATCH")
    return False


def pick_folder(title: str, transient_for, current_folder: str | None = None) -> str | None:
    """Open a GTK folder picker and return the selected path (or ``None``).

    Parameters
    ----------
    title : str
        Dialog window title.
    transient_for : Gtk.Window
        Transient parent window.
    current_folder : str, optional
        Folder to open by default.  Falls back to ``~/`` if omitted or
        the path does not exist.
    """
    from gi.repository import Gtk  # type: ignore

    chooser = Gtk.FileChooserNative(
        title=title,
        transient_for=transient_for,
        action=Gtk.FileChooserAction.SELECT_FOLDER,
        accept_label="Open",
        cancel_label="Cancel",
    )

    if current_folder and os.path.isdir(current_folder):
        chooser.set_current_folder(current_folder)
    else:
        chooser.set_current_folder(os.path.expanduser("~"))

    response = chooser.run()

    if response == Gtk.ResponseType.ACCEPT:
        result = chooser.get_filename()
    else:
        result = None

    chooser.destroy()
    return result


class EntryTooltipMixin:
    """Mixin providing a standard ``query-tooltip`` handler for GTK Entry widgets.

    Displays the entry's current text when non-empty, otherwise falls back
    to the entry's ``tooltip-text`` property.
    """

    def on_entry_query_tooltip(self, widget, x, y, keyboard_mode, tooltip):
        current_text = widget.get_text()
        if current_text.strip():
            tooltip.set_text(current_text)
        else:
            tooltip.set_text(widget.get_tooltip_text())
        return True
