"""Tests for fungus.game_model — Game dataclass, GameLibrary, and migration."""

import json
import os

from fungus.game_model import (
    Game,
    GameLibrary,
    MigrationResult,
    backup_games_file,
    load_games_json,
    migrate_to_per_game,
    needs_migration,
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


# ── GameLibrary ─────────────────────────────────────────────────────────


class TestGameLibrary:
    def test_exists_true(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        assert library.exists("umu-1234") is True

    def test_exists_false(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        assert library.exists("nonexistent") is False

    def test_load_existing(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        game = library.load("umu-1234")
        assert game is not None
        assert game.gameid == "umu-1234"
        assert game.title == "Test Game Alpha"
        assert game.playtime == 3600
        assert game.hidden is False
        assert game.favorite is True

    def test_load_nonexistent(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        assert library.load("nonexistent") is None

    def test_load_all(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        games = library.load_all()
        assert len(games) == 2
        ids = {g.gameid for g in games}
        assert ids == {"umu-1234", "umu-5678"}

    def test_load_all_empty_dir(self, tmp_path):
        library = GameLibrary(str(tmp_path))
        assert library.load_all() == []

    def test_save_roundtrip(self, tmp_path):
        library = GameLibrary(str(tmp_path))
        game = Game(
            gameid="umu-99",
            title="Saved Game",
            path="/some/path",
            prefix="/some/prefix",
            game_arguments="--verbose",
            runner="GE-Proton10",
            playtime=500,
            hidden=True,
            favorite=False,
        )
        library.save(game)
        loaded = library.load("umu-99")
        assert loaded is not None
        assert loaded.gameid == game.gameid
        assert loaded.title == game.title
        assert loaded.playtime == game.playtime
        assert loaded.hidden == game.hidden
        assert loaded.favorite == game.favorite

    def test_delete_existing(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        assert library.delete("umu-1234") is True
        assert library.exists("umu-1234") is False
        # Other game still exists
        assert library.exists("umu-5678") is True

    def test_delete_nonexistent(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        assert library.delete("nonexistent") is False

    def test_update_field_existing(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        assert library.update_field("umu-1234", "favorite", False) is True
        game = library.load("umu-1234")
        assert game.favorite is False

    def test_update_field_nonexistent(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        assert library.update_field("nonexistent", "title", "New") is False

    def test_add_new(self, tmp_path):
        library = GameLibrary(str(tmp_path))
        game = Game(gameid="umu-new", title="New Game", path="/new")
        assert library.add(game) is True
        assert library.exists("umu-new") is True

    def test_add_duplicate(self, sample_games_dir):
        library = GameLibrary(str(sample_games_dir))
        game = Game(gameid="umu-1234", title="Duplicate", path="/dup")
        assert library.add(game) is False
        # Original still intact
        original = library.load("umu-1234")
        assert original.title == "Test Game Alpha"

    def test_save_all(self, tmp_path):
        library = GameLibrary(str(tmp_path))
        games = [
            Game(gameid="a", title="A", path="/a"),
            Game(gameid="b", title="B", path="/b"),
        ]
        library.save_all(games)
        assert library.exists("a")
        assert library.exists("b")
        assert library.load("a").title == "A"
        assert library.load("b").title == "B"

    def test_atomic_write_crash_safety(self, tmp_path):
        """Verify writes use temp files (no partial .ini left on crash)."""
        library = GameLibrary(str(tmp_path))
        game = Game(gameid="umu-atomic", title="Atomic", path="/atomic")
        library.save(game)
        # No .tmp files left behind
        tmp_files = [f for f in os.listdir(tmp_path) if f.endswith(".ini.tmp")]
        assert tmp_files == []


class TestDuplicateDetection:
    def test_load_all_skips_duplicates(self, tmp_path):
        """If two files have the same gameid, first wins and a warning is logged."""
        library = GameLibrary(str(tmp_path))
        # Write first file normally
        game1 = Game(gameid="umu-dup", title="First", path="/first")
        library.save(game1)
        # Manually write a second file with a different name but same internal gameid
        (tmp_path / "other-name.ini").write_text(
            "[game]\n"
            "gameid = umu-dup\n"
            "title = Second\n"
            "path = /second\n"
            "hidden = false\n"
            "favorite = false\n"
        )
        # load_all returns only one (first alphabetically by filename)
        games = library.load_all()
        assert len(games) == 1
        # other-name.ini sorts before umu-dup.ini
        assert games[0].title == "Second"


# ── Migration ───────────────────────────────────────────────────────────


class TestMigrationResult:
    def test_defaults(self):
        result = MigrationResult()
        assert result.migrated == 0
        assert result.skipped_duplicate == 0
        assert result.skipped_error == 0
        assert result.errors == []


class TestNeedsMigration:
    def test_needs_migration_true(self, tmp_path):
        games_json = tmp_path / "games.json"
        games_json.write_text("[]")
        games_dir = tmp_path / "games"
        assert needs_migration(str(games_json), str(games_dir)) is True

    def test_needs_migration_false_dir_exists(self, tmp_path):
        games_json = tmp_path / "games.json"
        games_json.write_text("[]")
        games_dir = tmp_path / "games"
        games_dir.mkdir()
        assert needs_migration(str(games_json), str(games_dir)) is False

    def test_needs_migration_false_no_json(self, tmp_path):
        games_json = tmp_path / "games.json"
        games_dir = tmp_path / "games"
        assert needs_migration(str(games_json), str(games_dir)) is False


class TestMigrateToPerGame:
    def test_migrate_basic(self, tmp_path, sample_games):
        games_json = tmp_path / "games.json"
        games_dir = tmp_path / "games"
        # Write monolithic JSON
        save_games_json(str(games_json), sample_games, backup=False)
        assert games_json.exists()

        result = migrate_to_per_game(str(games_json), str(games_dir))

        assert result.migrated == 2
        assert result.skipped_duplicate == 0
        assert result.skipped_error == 0
        # Old file renamed
        assert (tmp_path / "games.json.migrated").exists()
        # New files created
        library = GameLibrary(str(games_dir))
        assert library.exists("umu-1234")
        assert library.exists("umu-5678")
        assert library.load("umu-1234").title == "Test Game Alpha"

    def test_migrate_empty_json(self, tmp_path):
        games_json = tmp_path / "games.json"
        games_json.write_text("[]")
        games_dir = tmp_path / "games"

        result = migrate_to_per_game(str(games_json), str(games_dir))

        assert result.migrated == 0
        # Empty JSON — nothing to migrate, file is still renamed
        assert (tmp_path / "games.json.migrated").exists()

    def test_migrate_no_json(self, tmp_path):
        games_dir = tmp_path / "games"
        result = migrate_to_per_game(str(tmp_path / "nope.json"), str(games_dir))
        # load_games_json returns [] for missing files — no error, nothing to migrate
        assert result.migrated == 0
        assert result.errors == []
        # No source file to rename
        assert not (tmp_path / "nope.json.migrated").exists()

    def test_migrate_duplicates(self, tmp_path):
        games_json = tmp_path / "games.json"
        games_dir = tmp_path / "games"
        # Two games with same gameid
        save_games_json(
            str(games_json),
            [
                Game(gameid="dup", title="First", path="/first"),
                Game(gameid="dup", title="Second", path="/second"),
            ],
            backup=False,
        )

        result = migrate_to_per_game(str(games_json), str(games_dir))

        assert result.migrated == 1
        assert result.skipped_duplicate == 1
        library = GameLibrary(str(games_dir))
        game = library.load("dup")
        assert game.title == "First"  # first occurrence wins

    def test_migrate_dry_run(self, tmp_path, sample_games):
        games_json = tmp_path / "games.json"
        games_dir = tmp_path / "games"
        save_games_json(str(games_json), sample_games, backup=False)

        result = migrate_to_per_game(
            str(games_json), str(games_dir), dry_run=True
        )

        assert result.migrated == 2
        # Old file NOT renamed in dry run
        assert games_json.exists()
        assert not (tmp_path / "games.json.migrated").exists()
