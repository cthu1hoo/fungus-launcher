"""Tests for fungus.game_model — Game dataclass and JSON I/O helpers."""

import json
import os

from fungus.game_model import (
    Game,
    backup_games_file,
    load_games_json,
    save_games_json,
    update_game_field,
)


# ── Game dataclass ──────────────────────────────────────────────────────


class TestGameDataclass:
    def test_default_values(self):
        game = Game()
        assert game.gameid == ""
        assert game.title == ""
        assert game.path == ""
        assert game.prefix == ""
        assert game.launch_arguments == ""
        assert game.game_arguments == ""
        assert game.protonfix == ""
        assert game.runner == ""
        assert game.playtime == 0
        assert game.hidden is False
        assert game.favorite is False

    def test_custom_values(self):
        game = Game(
            gameid="umu-42",
            title="My Game",
            path="/opt/games/mygame/run.sh",
            prefix="/home/user/pfx",
            game_arguments="-fullscreen",
            runner="GE-Proton9-11",
            playtime=1234,
            hidden=False,
            favorite=True,
        )
        assert game.gameid == "umu-42"
        assert game.title == "My Game"
        assert game.playtime == 1234
        assert game.favorite is True

    def test_to_dict_roundtrip(self):
        original = Game(
            gameid="umu-99",
            title="Round Trip",
            path="/some/path",
            prefix="/some/prefix",
            launch_arguments="--opt",
            game_arguments="-v",
            protonfix="umu-99",
            runner="GE-Proton10",
            playtime=500,
            hidden=True,
            favorite=False,
        )
        d = original.to_dict()
        restored = Game.from_dict(d)
        assert restored.gameid == original.gameid
        assert restored.title == original.title
        assert restored.path == original.path
        assert restored.prefix == original.prefix
        assert restored.launch_arguments == original.launch_arguments
        assert restored.game_arguments == original.game_arguments
        assert restored.protonfix == original.protonfix
        assert restored.runner == original.runner
        assert restored.playtime == original.playtime
        assert restored.hidden == original.hidden
        assert restored.favorite == original.favorite

    def test_from_dict_missing_keys_use_defaults(self):
        game = Game.from_dict({})
        assert game.gameid == ""
        assert game.title == ""
        assert game.playtime == 0
        assert game.hidden is False

    def test_from_dict_partial(self):
        game = Game.from_dict({"gameid": "umu-1", "title": "Partial"})
        assert game.gameid == "umu-1"
        assert game.title == "Partial"
        assert game.path == ""  # default
        assert game.favorite is False  # default


# ── load_games_json ─────────────────────────────────────────────────────


class TestLoadGamesJson:
    def test_load_from_valid_file(self, populated_games_file):
        games = load_games_json(str(populated_games_file))
        assert len(games) == 2
        assert games[0].gameid == "umu-1234"
        assert games[1].title == "Test Game Beta"

    def test_load_empty_file(self, games_file):
        games_file.write_text("[]")
        games = load_games_json(str(games_file))
        assert games == []

    def test_load_nonexistent_file(self, games_file):
        games_file.unlink(missing_ok=True)
        games = load_games_json(str(games_file))
        assert games == []

    def test_load_invalid_json(self, games_file):
        games_file.write_text("{not valid json!!!")
        games = load_games_json(str(games_file))
        assert games == []


# ── save_games_json ─────────────────────────────────────────────────────


class TestSaveGamesJson:
    def test_save_and_reload(self, games_file, sample_games):
        save_games_json(str(games_file), sample_games, backup=False)
        games = load_games_json(str(games_file))
        assert len(games) == 2
        assert games[0].gameid == "umu-1234"
        assert games[1].favorite is False  # should be preserved

    def test_save_with_deleted_gameid(self, games_file, sample_games):
        save_games_json(
            str(games_file), sample_games, deleted_gameid="umu-1234", backup=False
        )
        games = load_games_json(str(games_file))
        assert len(games) == 1
        assert games[0].gameid == "umu-5678"

    def test_save_hidden_games_preserved(self, games_file, sample_games):
        save_games_json(str(games_file), sample_games, backup=False)
        games = load_games_json(str(games_file))
        hidden_games = [g for g in games if g.hidden]
        assert len(hidden_games) == 1
        assert hidden_games[0].gameid == "umu-5678"

    def test_save_empty_list(self, games_file):
        save_games_json(str(games_file), [], backup=False)
        with open(games_file) as f:
            data = json.load(f)
        assert data == []

    def test_backup_is_created(self, games_file, sample_games, tmp_path):
        # Write initial file
        save_games_json(str(games_file), sample_games, backup=False)
        initial_mtime = os.path.getmtime(str(games_file))

        # Now save again with backup
        save_games_json(str(games_file), sample_games, backup=True)
        assert os.path.getmtime(str(games_file)) > initial_mtime


# ── update_game_field ───────────────────────────────────────────────────


class TestUpdateGameField:
    def test_update_existing_game(self, populated_games_file):
        update_game_field(
            str(populated_games_file), "umu-1234", "favorite", True
        )
        games = load_games_json(str(populated_games_file))
        game = next(g for g in games if g.gameid == "umu-1234")
        assert game.favorite is True

    def test_update_nonexistent_gameid(self, populated_games_file):
        # Should not raise; silently skips
        update_game_field(
            str(populated_games_file), "nonexistent", "title", "New Title"
        )
        games = load_games_json(str(populated_games_file))
        assert all(g.title != "New Title" for g in games)

    def test_update_playtime(self, populated_games_file):
        update_game_field(
            str(populated_games_file), "umu-5678", "playtime", 9999
        )
        games = load_games_json(str(populated_games_file))
        game = next(g for g in games if g.gameid == "umu-5678")
        assert game.playtime == 9999


# ── backup_games_file ───────────────────────────────────────────────────


class TestBackupGamesFile:
    def test_creates_backup(self, games_file, tmp_config_dir, sample_games):

        # Write a games file
        save_games_json(str(games_file), sample_games, backup=False)

        # Set backup dir
        backup_dest = tmp_config_dir / "backups"

        backup_games_file(str(games_file), backup_dir=str(backup_dest))

        backups = list(backup_dest.glob("games-data-*.json"))
        assert len(backups) == 1

    def test_prunes_old_backups(self, games_file, tmp_config_dir, sample_games):
        backup_dest = tmp_config_dir / "backups"
        backup_dest.mkdir(parents=True, exist_ok=True)

        # Create 22 fake old backups
        for i in range(22):
            ts = f"2025-01-01_00-00-{i:02d}"
            (backup_dest / f"games-data-{ts}.json").write_text("[]")

        save_games_json(str(games_file), sample_games, backup=False)
        backup_games_file(str(games_file), backup_dir=str(backup_dest))

        backups = list(backup_dest.glob("games-data-*.json"))
        assert len(backups) <= 20

    def test_nonexistent_source_does_nothing(self, tmp_config_dir):
        backup_dest = tmp_config_dir / "backups"
        backup_games_file("/nonexistent/path.json", backup_dir=str(backup_dest))
        assert not backup_dest.exists()
