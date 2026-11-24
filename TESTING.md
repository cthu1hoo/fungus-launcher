# Testing and verification

Part of the [cleanup plan](CLEANUP.md). Read this before changing anything.

## 1. Local environment

The dev container does not ship PyGObject or the GTK 3 typelib, so the suite
silently skips real imports. Set them up once:

```sh
sudo apt-get install -y --no-install-recommends \
    python3-gi python3-gi-cairo gir1.2-gtk-3.0 python3-venv python3-pip

python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt pytest ruff

# optional, for pyright (fetched on demand, nothing lands in the repo)
npx --registry=https://nexus.fakecake.org/repository/npm pyright --version
```

`--system-site-packages` is required: `gi` comes from apt (`python3-gi`), the
`Gtk 3.0` typelib from `gir1.2-gtk-3.0`.

## 2. Automated checks

Run all five after every change:

```sh
.venv/bin/ruff check .
.venv/bin/python -m pytest
npx --registry=https://nexus.fakecake.org/repository/npm pyright \
    --pythonpath .venv/bin/python fungus tests fungus-launcher.py fungus-run.py fungus-proton-manager.py
python3 scripts/check_handlers.py
python3 scripts/check_meson_py_files.py
```

Do not run bare `pyright .` locally: it also walks `.venv/`. CI runs `pyright .`
inside a clean checkout, so that is fine there.

### Recorded baseline — `master` @ `be750d4`, 2026-10-09

| Check | Local (dev container) | CI |
|-------|-----------------------|----|
| `pytest` | 272 passed | 272 passed (job 149732) |
| `ruff check .` | clean | clean (job 149728) |
| `pyright .` | 0 errors, 0 warnings | 0 errors, 0 warnings (job 149731) |
| `check_handlers.py` | clean | clean (job 149729) |
| `check_meson_py_files.py` | clean | clean (job 149730) |
| `build-43/44/45` | n/a | **failing** — see CLEANUP.md task 0.6 |

Python in CI: 3.13.14, pytest 9.1.1. Locally: 3.13.5, pytest 9.x.

### Import smoke check

Every module under `fungus/` must import against real GTK 3:

```sh
.venv/bin/python - <<'EOF'
import importlib
mods = ['constants','logger','path_manager','config_manager','game_model',
        'utils_pure','utils','dispatcher','dark_theme','shortcuts','dialogs',
        'splash_window','game_launcher','run_manager','proton_manager',
        'umu_manager','main_window','settings_dialog','add_game_dialog','app']
bad = []
for m in mods:
    try:
        importlib.import_module('fungus.' + m)
    except Exception as exc:
        bad.append((m, type(exc).__name__, str(exc)[:100]))
print('OK:', len(mods) - len(bad), '/', len(mods))
for b in bad:
    print('FAIL', b)
raise SystemExit(1 if bad else 0)
EOF
```

Baseline: 20 / 20. This is currently a manual step; see CLEANUP.md task 0.4 for
turning it into a test.

## 3. What the automated checks do **not** cover

- No test imports `main_window`, `settings_dialog`, `add_game_dialog`,
  `dialogs`, `splash_window`, `shortcuts`, or `app`. `test_run_manager.py`
  replaces `gi` with a `MagicMock`. pyright type-checks those files, but nothing
  ever executes them.
- CI installs `gir1.2-gtk-4.0` (see `apt-packages.txt`) while the app asks for
  `gi.require_version("Gtk", "3.0")`. Nothing in CI proves the GTK 3 typelib is
  present. Tracked as CLEANUP.md 7.2 / 0.4.
- Nothing launches the real `bwrap` command. The sandbox is only asserted
  against a constructed argument list.
- No coverage of `GameLauncher.start()`, `cleanup()`, `_kill_children()`.
  Tracked as CLEANUP.md 5.2.

So: **run the manual checklist in section 4 for any change that touches
`game_launcher.py`, `run_manager.py`, or any file under `fungus/` that ends in
`_window.py` / `_dialog.py`.**

## 4. Manual smoke checklist

Setup: a machine with a Wine prefix and one working Proton + UMU Steam Runtime.
Keep a terminal open running `./build/bin/fungus-launcher -v`.

| # | Action | Expected |
|---|--------|----------|
| S1 | Double-click a game in the list | Splash window appears with live output; it hides once the game starts; the game runs; after the game exits the splash stays hidden and playtime increases |
| S2 | Settings → "Use discrete GPU", then right-click → "Play on iGPU" | The menu item only appears while discrete GPU is on; the iGPU run uses the integrated GPU |
| S3 | Launch a game whose exe is outside Settings → Game Directories | Warning dialog naming the exe path and the whitelisted directories |
| S4 | Add a game | Title auto-fills the prefix as `<prefixes_dir>/<slug>`; "Creating prefix…" then "Prefix ready"; OK saves the game and it appears in the list |
| S5 | Add a game with a prefix outside `<prefixes_dir>` | Prefix entry gets the invalid style, tooltip says it must be inside the prefixes dir, save is refused |
| S6 | Edit a game, change fields and the Environment tab, OK | All fields and env vars persist across a restart |
| S7 | Delete a game | Confirmation dialog; the Wine prefix directory is removed; `.desktop` shortcuts are removed |
| S8 | Right-click → Hide / Add to favorites | Hidden games disappear; favorites sort to the top and get the highlighted background |
| S9 | Type in the search entry | List filters live; the first match is selected |
| S10 | Settings → Game Directories add/remove, Global Environment Variables add/edit/Delete key | Lists behave as described (a trailing empty row is always kept); OK writes `~/.config/fungus-launcher/config.ini` |
| S11 | Settings → UMU-Launcher → Check for Updates, then Download/Update | Installed and latest labels update; progress bar fills; `version.txt` and `umu-run` are updated |
| S12 | Settings → Steam Runtime | "Expected: steamrt3/4" follows the selected Proton; Update Runtime runs and "Last checked" updates |
| S13 | Settings → Proton Manager | GE-Proton and Proton-EM tabs load; Download shows progress and becomes Remove; Remove deletes; Refresh re-fetches; with no network the cached list or an error message is shown |
| S14 | Add/Edit dialog → Tools → Winecfg / Winetricks | Runs against the prefix in the dialog; the dialog is insensitive while it runs and re-enables afterwards |
| S15 | Add/Edit dialog → Tools → Run | File chooser runs the selected `.exe`/`.msi` inside the prefix |
| S16 | Right-click → Add to Desktop / Add to App Menu | `.desktop` file with correct `Name`, `Exec=fungus-run --game <id>`, `Icon`, `Path`; selecting the item again removes it |
| S17 | `fungus-run --game <id>`, `--cmd winecfg`, `--igpu`, `-v` | Each behaves as documented in `--help` |
| S18 | While a game runs, inspect the process tree | `bwrap` is the parent; the game has no network (`--unshare-net`) and cannot read `$HOME` outside the bound directories |
| S19 | Rename `~/.config/fungus-launcher/games` and restart with an old `games.json` present | Games migrate to per-game `.ini` files, `games.json` becomes `games.json.migrated` |
| S20 | Kill a running game with `kill <fungus-run pid>` | The whole bwrap process tree dies; playtime is saved; no orphaned processes |

## 5. Behaviour that is intentional — do not "fix" it

| Where | Why it looks wrong but is not |
|-------|-------------------------------|
| `run_manager.py:250-258` | The placeholder thread must never call `wait()`/`poll()` on the child. `GLib.child_watch_add` owns the reap; a Python `wait()` makes the child watch fire `ECHILD` and the app hangs. |
| `game_launcher.py` `build_bwrap_command` | `--unshare-net` plus an explicit bind whitelist is the entire point of this fork. Widening access is a feature decision, not a bug fix. |
| `game_launcher.py:133-134` | `signal.signal()` in the constructor is correct for `fungus-run` (a short-lived single-game process). CLEANUP.md 4.2 moves it; do not delete the handlers. |
| `game_launcher.py:373-397` | `start()` mutates `os.environ` and `build_bwrap_command()` reads it back. Ugly, but the two halves must stay in sync until 4.1 makes the builder pure. |
| `proton_manager.py:436` `filter="fully_trusted"` | Proton release archives contain symlinks and executable bits that the safe filters reject. Deliberate; the source is GitHub. |
| `LaunchHandle.process` may be `None` | Means validation failed and an error dialog was already shown through a callback. `run_manager` relies on this. |
| `Game.playtime: int \| str` | Old `games.json` files could hold a string. The coercion in `GameLibrary.load` is the guard. |
| `config_manager._read_legacy` | Reads pre-INI `key=value` config files. Keep until the migration window closes (CLEANUP.md 5.6). |
