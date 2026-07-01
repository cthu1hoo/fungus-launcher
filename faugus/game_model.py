#!/usr/bin/python3

import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime

# ── Game data model ─────────────────────────────────────────────────────


@dataclass
class Game:
    gameid: str = ""
    title: str = ""
    path: str = ""
    prefix: str = ""
    launch_arguments: str = ""
    game_arguments: str = ""
    disable_hidraw: bool = False
    protonfix: str = ""
    runner: str = ""
    playtime: int | str = 0
    hidden: bool = False
    favorite: bool = False

    def to_dict(self):
        """Convert to a dict suitable for JSON storage."""
        return {
            "gameid": self.gameid,
            "title": self.title,
            "path": self.path,
            "prefix": self.prefix,
            "launch_arguments": self.launch_arguments,
            "game_arguments": self.game_arguments,
            "disable_hidraw": True if self.disable_hidraw else "",
            "protonfix": self.protonfix,
            "runner": self.runner,
            "playtime": self.playtime,
            "hidden": self.hidden,
            "favorite": self.favorite,
        }

    @classmethod
    def from_dict(cls, data: dict):
        """Create a Game instance from a JSON-compatible dict."""
        return cls(
            gameid=data.get("gameid", ""),
            title=data.get("title", ""),
            path=data.get("path", ""),
            prefix=data.get("prefix", ""),
            launch_arguments=data.get("launch_arguments", ""),
            game_arguments=data.get("game_arguments", ""),
            disable_hidraw=data.get("disable_hidraw", False),
            protonfix=data.get("protonfix", ""),
            runner=data.get("runner", ""),
            playtime=data.get("playtime", 0),
            hidden=data.get("hidden", False),
            favorite=data.get("favorite", False),
        )


# ── JSON I/O helpers (pure functions, no UI coupling) ───────────────────


def load_games_json(path):
    """Load games from a JSON file.

    Returns a list of Game objects.  Returns an empty list if the file does
    not exist or is invalid JSON.
    """
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []

    return [Game.from_dict(d) for d in raw]


def save_games_json(path, games, *, deleted_gameid=None, backup=True):
    """Save a list of Game objects to a JSON file.

    Hidden and visible games are both preserved unless *deleted_gameid* is
    given — in that case the matching game is excluded from output.

    Parameters
    ----------
    path : str
        Path to the games JSON file.
    games : list[Game]
        Games to persist.
    deleted_gameid : str, optional
        If given, exclude the matching game from output.
    backup : bool, default True
        If True, create a timestamped backup before writing.
    """
    if backup:
        backup_games_file(path)

    if deleted_gameid:
        games = [g for g in games if g.gameid != deleted_gameid]

    with open(path, "w", encoding="utf-8") as f:
        json.dump([g.to_dict() for g in games], f, ensure_ascii=False, indent=4)


def update_game_field(path, gameid, field, value):
    """Update a single field on a game entry in the JSON file.

    Loads all games, finds the one matching *gameid*, sets the field,
    and saves back with a backup.

    Parameters
    ----------
    path : str
        Path to the games JSON file.
    gameid : str
        The gameid of the game to update.
    field : str
        Attribute name to set on the Game object.
    value : any
        Value to assign.
    """
    games = load_games_json(path)
    for game in games:
        if game.gameid == gameid:
            setattr(game, field, value)
            break
    else:
        return  # gameid not found — silently skip

    save_games_json(path, games)


def backup_games_file(source_path, backup_dir=None):
    """Create a timestamped backup of *source_path*.

    Keeps at most 20 backups (oldest are pruned).

    Parameters
    ----------
    source_path : str
        Path to the file to back up.
    backup_dir : str, optional
        Directory to store backups in.  If not provided, uses the default
        ``backup_dir`` constant (must be set before calling).
    """
    if backup_dir is None:
        from faugus.constants import backup_dir as _default_backup_dir
        backup_dir = _default_backup_dir

    if not os.path.isfile(source_path):
        return

    os.makedirs(backup_dir, exist_ok=True)

    now = datetime.now()
    timestamp = now.strftime("%Y-%m-%d_%H-%M-%S")

    backup_file = os.path.join(backup_dir, f"games-data-{timestamp}.json")
    shutil.copy2(source_path, backup_file)

    backups = sorted(
        f for f in os.listdir(backup_dir) if f.startswith("games-data-") and f.endswith(".json")
    )

    while len(backups) > 20:
        oldest = backups.pop(0)
        os.remove(os.path.join(backup_dir, oldest))


def update_latest_games_file(path, title):
    """Add *title* to the top of the recent-games list (max 5 entries)."""
    try:
        with open(path) as f:
            games = f.read().splitlines()
    except FileNotFoundError:
        games = []

    if title in games:
        games.remove(title)
    games.insert(0, title)
    games = games[:5]

    with open(path, "w") as f:
        f.write("\n".join(games))


def remove_game_from_latest_games_file(path, title):
    """Remove *title* from the recent-games list."""
    try:
        with open(path) as f:
            recent = f.read().splitlines()
    except FileNotFoundError:
        return

    if title in recent:
        recent.remove(title)
        with open(path, "w") as f:
            f.write("\n".join(recent[:5]))
