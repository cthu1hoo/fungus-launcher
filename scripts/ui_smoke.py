#!/usr/bin/env python3
"""Headless UI construction smoke test.

Builds the real GTK windows and dialogs under a virtual display and exercises
the small public surfaces the pytest suite cannot reach (it has no display, so
no widget can be constructed there).  This catches broken widget wiring — a
renamed attribute, a handler connected to a method that no longer exists, a
helper that returns the wrong type — long before a desktop smoke run.

Run it with::

    xvfb-run -a .venv/bin/python scripts/ui_smoke.py

Exit code 0 means every window built.  This is **not** part of ``pytest``: it
needs a display.  The ``ui-smoke`` CI job runs it under Xvfb (CLEANUP.md 5.11);
locally, use the command above.
"""

from __future__ import annotations

import os
import pathlib
import struct
import sys
import tempfile
import zlib

# Running this file puts scripts/ on sys.path, not the repository root.
ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gi

gi.require_version("Gtk", "3.0")

from gi.repository import Gtk  # type: ignore


def _write_placeholder_icon(path: pathlib.Path) -> None:
    """Write a valid 8x8 PNG so ``set_icon_from_file`` succeeds."""
    width = height = 8
    raw = b"".join(b"\x00" + b"\x00\x00\x00\x00" * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def main() -> int:
    # Keep the run hermetic: fungus.constants resolves the config and data
    # directories at import time, so this must happen before the first import
    # below.  Without it the smoke run writes into the developer's real
    # ~/.config/fungus-launcher/config.ini.
    sandbox = pathlib.Path(tempfile.mkdtemp(prefix="fungus-ui-smoke-"))
    for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        os.environ[var] = str(sandbox / var.lower())

    import fungus.add_game_dialog as ag_mod
    import fungus.dialogs as dialogs_mod
    import fungus.main_window as mw_mod
    import fungus.settings_dialog as sd_mod
    import fungus.shortcuts as shortcuts_mod
    import fungus.splash_window as splash_mod
    from fungus.add_game_dialog import AddGame
    from fungus.app import FungusApp
    from fungus.main_window import Main
    from fungus.settings_dialog import SettingsDialog
    from fungus.ui_helpers import EnvVarList

    icon = pathlib.Path(tempfile.gettempdir()) / "ui-smoke-icon.png"
    _write_placeholder_icon(icon)
    # The packaged icon is not installed in a dev checkout, and every window
    # calls set_icon_from_file(fungus_png).
    for module in (sd_mod, ag_mod, mw_mod, dialogs_mod, shortcuts_mod, splash_mod):
        setattr(module, "fungus_png", str(icon))

    env = EnvVarList()
    env.set_values(["A=1", "", "B=2"])
    assert env.get_values() == ["A=1", "B=2"], env.get_values()
    env.adjust_rows()
    assert len(env.liststore) == 3, "expected A, B and the trailing empty row"
    print("EnvVarList: set_values / get_values / adjust_rows ok")

    app = FungusApp()
    parent = Gtk.Window()

    settings = SettingsDialog(parent)
    settings.env_list.set_values(["X=1", "Y=2"])
    assert settings.env_list.get_values() == ["X=1", "Y=2"]
    assert settings.dispatcher._pump_id is not None, (
        "a dialog built without a dispatcher still needs one that runs its queue"
    )
    print("SettingsDialog: built, env_list wired, fallback dispatcher pumps")

    add_game = AddGame(parent, "")
    add_game.env_list.set_values(["Q=1"])
    assert add_game.env_list.get_values() == ["Q=1"]
    assert add_game.validate_fields(entry="path+prefix") is False, (
        "an empty title/path/prefix must fail validation"
    )
    assert add_game.entry_title.get_style_context().has_class("required")
    assert add_game.dispatcher._pump_id is not None
    print("AddGame: built, env_list, validate_fields and dispatcher ok")

    window = Main(app)
    assert window._pre_launch_blocker() in (None, "game-directories", "umu-run")
    print("Main: built, _pre_launch_blocker ok")

    # The launch session: splash window + the ten UI callbacks + the watches.
    from fungus.game_model import Game
    from fungus.run_manager import _LaunchSession

    session = _LaunchSession(Game(gameid="smoke", title="Smoke", path="/bin/true"))
    bundle = session.callbacks()
    hooks = [
        bundle.on_output_line, bundle.on_error, bundle.on_process_exit,
        bundle.on_process_fail, bundle.on_sandbox_warning,
        bundle.on_steam_runtime_missing, bundle.on_proton_missing,
        bundle.on_proton_path_missing, bundle.on_spawn_error,
        bundle.on_splash_close,
    ]
    assert all(callable(hook) for hook in hooks), "every callback must be bound"
    session.on_output_line("fsync: enabled", False)
    session.on_process_fail(1)
    session.close_splash()
    print("_LaunchSession: splash built, ten callbacks bound")

    print("ALL UI CONSTRUCTION OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
