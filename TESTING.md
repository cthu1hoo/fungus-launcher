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

If the dev container is rebuilt or reset, **both** halves disappear — the apt
packages and the venv. A `ModuleNotFoundError: No module named 'gi'` inside an
otherwise working venv means the apt layer is gone; rerun the `apt-get install`
line above.

## 2. Automated checks

Run all five after every change:

```sh
.venv/bin/ruff check .
.venv/bin/python -m pytest
npx --registry=https://nexus.fakecake.org/repository/npm pyright \
    --pythonpath .venv/bin/python fungus tests scripts fungus-launcher.py fungus-run.py fungus-proton-manager.py
python3 scripts/check_handlers.py
python3 scripts/check_meson_py_files.py
```

Do not run bare `pyright .` locally: it also walks `.venv/`. CI runs `pyright .`
inside a clean checkout, so that is fine there. **`scripts` must be in the list**
— CI checks it, and omitting it let two errors in `scripts/ui_smoke.py` reach CI
(pipeline 73122).

### Recorded baseline — `master` @ `be750d4`, 2026-10-09

| Check | Local (dev container) | CI |
|-------|-----------------------|----|
| `pytest` | 272 passed | 272 passed (job 149732) |
| `ruff check .` | clean | clean (job 149728) |
| `pyright .` | 0 errors, 0 warnings | 0 errors, 0 warnings (job 149731) |
| `check_handlers.py` | clean | clean (job 149729) |
| `check_meson_py_files.py` | clean | clean (job 149730) |
| `build-45` | n/a | green (branch pipeline 73076) |

Python in CI: 3.13.14, pytest 9.1.1. Locally: 3.13.5, pytest 9.x.

**Current baseline after Phase 5: 382 passed, 1 skipped; after 6.2: 399 passed,
1 skipped.** Progress: 272 → 273 (0.4)
→ 291 (1A) → 302 (1B) → 292 (2A, which deletes 10 tests for removed code) →
296 (2B, +4 pre-launch validation tests) → 294 (3A, −2 tests for the deleted
`get_umu_run_path()`) → 299 (3B, +5 icon extraction) → 305 (3C, +6
validate_fields) → 305 (3D–3F, no new pytest cases: the new coverage there is
`scripts/ui_smoke.py`) → 344 (Phase 4: +24 launch-lifecycle, +3 sandbox-builder
purity, +3 signal-handler ownership, +4 watchdog ownership, +4 dispatcher, +1
import-purity) → 382 (Phase 5: +23 shortcuts, +17 legacy config and corrupt
config, +3 config-path isolation) → 399 (6.2: +17 launch-argument splitting and
sandbox application).

**The suite no longer touches your real `~/.config` or `~/.local/share`.** An
autouse session fixture in `tests/conftest.py` redirects `XDG_CONFIG_HOME`,
`XDG_DATA_HOME` and `XDG_CACHE_HOME` for the whole run. Before that, a test that
forgot to request `tmp_config_dir` could read — and in one recorded case did
write — your real `config.ini`.

### Import smoke check

`tests/test_imports.py` discovers every `fungus/*.py` from disk and imports all
of them in a clean subprocess against real GTK 3, with `XDG_CONFIG_HOME` /
`XDG_DATA_HOME` / `XDG_CACHE_HOME` pointed at a tmp dir (`fungus/constants.py`
resolves every path at import time, so the subprocess needs its own values —
see CLEANUP.md 5.12). It runs as part of `pytest`; the baseline is 20 / 20, and
a second test asserts that importing `fungus.constants` creates no directories
at all.

It skips only when the `gi` package is absent. If `gi` is present but the GTK 3
typelib is not, it fails and points at `apt-packages.txt` and §1 above.

### Headless UI construction smoke (in CI, not part of `pytest`)

```bash
xvfb-run -a .venv/bin/python scripts/ui_smoke.py
```

`pytest` has no display, so **no widget can be constructed anywhere in the
suite**. `scripts/ui_smoke.py` builds the real `SettingsDialog`, `AddGame` and
`Main` under Xvfb and asserts the wiring the suite cannot reach: `EnvVarList`
round-trips its rows, both dialogs expose `env_list`, `validate_fields()` marks
the title entry `required`, and `_pre_launch_blocker()` returns a valid key. It
exits non-zero on a broken reference — verified by running it against the
pre-3.5 tree, where it fails on `SettingsDialog.env_list`.

It points `XDG_CONFIG_HOME` / `XDG_DATA_HOME` / `XDG_CACHE_HOME` at a temp dir,
so it does not touch the developer's real config (see CLEANUP.md 5.10 for why
that matters). Since CLEANUP.md 5.11 the **`ui-smoke` CI job runs it** on every
MR, so a broken widget wiring fails CI rather than turning up on a desktop. It
adds no `PYTHONPATH`: the script puts the repository root on `sys.path` itself.

### Configure-time substitution smoke (optional)

```bash
.venv/bin/pip install meson ninja
PATH="$PWD/.venv/bin:$PATH" meson setup /tmp/meson-probe .
head -14 /tmp/meson-probe/fungus-launcher
```

The three entry points are `configure_file` inputs, so `@IS_RPM_BUILD@` and
`@PYTHON_SITE_PACKAGES@` are replaced at build time and never appear in the
source that `pytest` sees. After touching that bootstrap, confirm the generated
files substitute correctly and that no `@…@` placeholder survives:

```bash
grep -n '@[A-Z_]*@' /tmp/meson-probe/fungus-launcher /tmp/meson-probe/fungus-run \
    /tmp/meson-probe/fungus-proton-manager
```

`ninja` must be on `PATH`, not just in the venv, or `meson setup` fails with
"Could not detect Ninja".

## 3. What the automated checks do **not** cover

- `main_window`, `settings_dialog`, `add_game_dialog`, `dialogs`,
  `splash_window`, `shortcuts` and `app` are imported by `tests/test_imports.py`
  and by nothing else — the smoke check proves they load, not that they work.
  `test_run_manager.py` still replaces `gi` with a `MagicMock` for its own
  assertions.
- CI installs `gir1.2-gtk-3.0` (see `apt-packages.txt`) and the import smoke check
  asserts `gi.require_version("Gtk", "3.0")` resolves. If that ever regresses the
  suite fails.
- Nothing launches the real `bwrap` command. The sandbox is only asserted
  against a constructed argument list.
- No coverage of `GameLauncher.start()` or `_kill_children()`.
  Tracked as CLEANUP.md 5.2.

So: **run the manual checklist in section 4 for any change that touches
`game_launcher.py`, `run_manager.py`, or any file under `fungus/` that ends in
`_window.py` / `_dialog.py`.**

## 4. Manual smoke checklist

### Optional: running the real sandbox locally

`apt-get install bubblewrap` lets you execute the generated argv directly, which
is the fastest way to check a bind change:

```sh
.venv/bin/python -c "
import os, subprocess
from fungus.game_launcher import GameLauncher
from fungus.game_model import Game
gl = GameLauncher(Game(gameid='smoke', path='/bin/true', prefix='/tmp/pref'))
args, env, inner = gl.build_bwrap_command(gl.game, ['/tmp'], {}, {})
print(subprocess.run(args + ['/usr/bin/env','sh','-c','echo ok'],
                     capture_output=True, text=True, check=False).stderr)
"
```

Inside the dev container bwrap fails for environmental reasons rather than code
ones — typically `Can't mount proc on /proc: Operation not permitted` (nested
containers cannot mount proc, drop the `--proc /proc` pair from the argv to
smoke-test the rest), or `Can't find source path …: Permission denied` when the
container cannot read the real `$HOME`. Both are noise; a real failure looks
like `Can't find source path <path>: No such file or directory`, which is what
CLEANUP.md 1.2 prevents.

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
| S21 | Clear Settings → Game Directories, or move `umu-run` aside, then launch a game | A warning dialog appears ("Game Directories Not Configured" / "UMU-Launcher Not Installed") with **Open Settings** and **Cancel**; Open Settings opens Settings, Cancel aborts the launch and spawns nothing. Added by CLEANUP.md 2.3 — these checks used to be unreachable |
| S22 | Launch a game normally (CLEANUP.md 4.1–4.5) | Splash appears, output streams into it live, the splash hides once the game starts, and on exit the splash shows the exit code. Playtime is saved. No orphaned `bwrap`/wine processes afterwards |
| S23 | `kill -TERM <fungus-run pid>` and separately `kill -USR1 <fungus-run pid>` while a game runs | Both tear the game down and exit cleanly. 4.2 moved handler registration out of the constructor into the `fungus-run` path, so this is the check that it still works |
| S24 | Launch game A (with a protonfix), then game B (without one), in the same desktop session | B's log must not inherit A's `PROTONFIXES_DISABLE` / `GAMEID` / `DRI_PRIME`. 4.1 removed the `os.environ` mutation that made this possible |
| S25 | Settings → UMU-Launcher "Check for updates" and "Update Steam Runtime"; Add Game → Environment tab | Progress bars and status labels update while the worker thread runs. 4.6 fixed the fallback dispatcher, which used to queue these updates and never run them |
| S26 | Set a game's **Launch Arguments** to `MANGOHUD=1 gamescope -W 2560 -H 1440` and launch it | The game runs through gamescope at that resolution with the HUD on. `fungus-run -v` logs a sandbox environment containing `MANGOHUD=1` and an inner command starting `gamescope -W 2560 -H 1440 <umu-run> …`. The wrapper is **not** passed to the game — Game Arguments (S1, CLEANUP.md 1.5) are. Added by CLEANUP.md 6.2; before that this field was stored and never read |
| S27 | Set **Launch Arguments** to `GAMEID=hijack WINEPREFIX=/` and launch | The game still starts normally: the launcher's own `GAMEID` and `WINEPREFIX` win over the field (CLEANUP.md 6.2 precedence). Then set a malformed value such as `gamescope -x "oops` — the game launches with no wrapper and the log carries one "Ignoring launch arguments" warning |

## 5. Behaviour that is intentional — do not "fix" it

| Where | Why it looks wrong but is not |
|-------|-------------------------------|
| `run_manager.py` `handle_command` | Nothing may call `wait()`/`poll()` on the child. `GLib.child_watch_add` owns the reap; a Python `wait()` makes the child watch fire `ECHILD` and the app hangs. The placeholder thread that used to sit here was deleted in CLEANUP.md 2.11; the rule still applies. |
| `game_launcher.py` `build_bwrap_command` | `--unshare-net` plus an explicit bind whitelist is the entire point of this fork. Widening access is a feature decision, not a bug fix. |
| `game_launcher.py:133-134` | `signal.signal()` in the constructor is correct for `fungus-run` (a short-lived single-game process). CLEANUP.md 4.2 moves it; do not delete the handlers. |
| `game_launcher.py:373-397` | `start()` mutates `os.environ` and `build_bwrap_command()` reads it back. Ugly, but the two halves must stay in sync until 4.1 makes the builder pure. |
| `proton_manager.py:436` `filter="fully_trusted"` | Proton release archives contain symlinks and executable bits that the safe filters reject. Deliberate; the source is GitHub. |
| `LaunchHandle.process` may be `None` | Means validation failed and an error dialog was already shown through a callback. `run_manager` relies on this. |
| `Game.playtime: int \| str` | Old `games.json` files could hold a string. The coercion in `GameLibrary.load` is the guard. |
| `config_manager._read_legacy` | Reads pre-INI `key=value` config files. Keep until the migration window closes (CLEANUP.md 5.6). |
