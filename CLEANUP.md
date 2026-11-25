# Fungus Launcher — cleanup plan

Working document. No new functionality. Each phase is a separate branch + MR.

## How to use this file

- Tick the checkbox when the task is merged, and add a line to [Progress log](#progress-log).
- One task = one commit where possible. One phase = one MR.
- Do not start Phase 3 or 4 without the tests from Phase 5.0 in place.

Ground rules for every change:

```sh
.venv/bin/ruff check .
.venv/bin/python -m pytest
npx --registry=https://nexus.fakecake.org/repository/npm pyright \
    --pythonpath .venv/bin/python fungus tests fungus-launcher.py fungus-run.py fungus-proton-manager.py
python3 scripts/check_handlers.py
python3 scripts/check_meson_py_files.py
```

Environment setup and the manual smoke checklist live in
[TESTING.md](TESTING.md). Re-run the smoke items named at the end of each phase.

Line numbers below refer to `master` at the time of writing (commit `be750d4`).
Re-check them with `grep -n` before editing.

---

## Phase 0 — baseline

Status: **complete**. Only **0.8** (cosmetic CI artifact warnings from the shared
template) is left open and is not ours to fix. See the notes under each task.

- [x] **0.1** CI coverage confirmed. `.gitlab-ci.yml` wires `ruff`, `signals`
      (`check_handlers.py`), `meson-modules`, `pyright` and `pytest`, all in the
      `lint` stage via `ci/ci-templates` → `.ci-lint-common.yml`. Rules: run on the
      default branch and on MR events. Verified against pipeline 72137 (`master`,
      `be750d4`):
      - `pytest` job 149732 — **272 passed** (Python 3.13.14, pytest 9.1.1);
      - `pyright` job 149731 — **0 errors, 0 warnings**;
      - `ruff` 149728, `signals` 149729, `meson-modules` 149730 — all clean.
      The dev container now reproduces this exactly (272 passed, 0/0/0, all clean);
      setup steps are in [TESTING.md](TESTING.md) §1.
- [x] **0.2** Manual smoke checklist written: [TESTING.md](TESTING.md) §4, 20 items
      (S1-S20) with expected results. Each phase below names the items to re-run.
- [x] **0.3** Intentional-but-odd behaviour recorded in
      [TESTING.md](TESTING.md) §5: the child-watch/`wait()` rule
      (`run_manager.py:250-258`), the `--unshare-net` whitelist, `signal.signal()`
      in the `GameLauncher` constructor, the `os.environ` round-trip between
      `start()` and `build_bwrap_command()`, `filter="fully_trusted"`, and
      `LaunchHandle.process is None`.

### Findings from Phase 0 — new tasks

- [x] **0.4** No test ever imported a real GTK module. `test_run_manager.py:14-40`
      replaces `gi` with a `MagicMock`, and `main_window`, `settings_dialog`,
      `add_game_dialog`, `dialogs`, `splash_window`, `shortcuts`, `app` were not
      imported by any test — 7 of 20 modules had zero executed coverage.
      pyright type-checks them, but nothing ran them.
      Done: `tests/test_imports.py` discovers every `fungus/*.py` from disk and
      imports all of them in a clean subprocess with `XDG_*` pointed at a tmp dir,
      after asserting `gi.require_version("Gtk", "3.0")` succeeds. Exit codes 2/3
      distinguish "no PyGObject" (skip) from "no GTK 3 typelib" (fail with a
      pointer to `apt-packages.txt`). Depends on **0.5**.
- [x] **0.5** `apt-packages.txt` installed `gir1.2-gtk-4.0`, but every module calls
      `gi.require_version("Gtk", "3.0")`. CI builds PyGObject from source
      (`requirements.txt` → `PyGObject`) against `libgirepository-2.0-dev`, so `gi`
      existed there, but nothing proved the GTK **3** typelib was installed.
      Done: `gir1.2-gtk-4.0` → `gir1.2-gtk-3.0`. This also closes **7.2**.
- [x] **0.6** `build-45` failed on `master` (pipeline 72137) because the shared
      template's mirror returned 404 for
      `fedora/linux/releases/45/Everything/x86_64/os/repodata/repomd.xml`, so
      `dnf install rpm-build` aborted and `build-43`/`build-44` were cancelled.
      Resolved: the 404 was transient — `build-43`, `build-44` and `build-45` all
      succeeded in branch pipeline 73076. Fedora 43/44 jobs were then removed
      (`5942d88`), leaving `build-45`/`deploy-45` only.
      Note for later: `.build` runs on any branch pipeline (`if: $CI_COMMIT_BRANCH`)
      but **not** on MR pipelines, while the lint jobs run on MR pipelines and are
      suppressed on branch pipelines that have an open MR. So a branch shows either
      lint or build, never both.
- [x] **0.7** Dev-container setup is now documented in [TESTING.md](TESTING.md) §1.
      `.venv/` added to `.gitignore` (the venv writes its own ignore file, so this
      is cosmetic).
- [ ] **0.8** `pytest` in CI declares junit/coverage artifacts but the `--junitxml`
      and `--cov` flags are commented out in the shared template, so the job logs
      `WARNING: report.xml: no matching files`. Harmless; ignore unless coverage
      tracking becomes useful for Phase 5.

---

## Phase 1 — correctness fixes

Low risk, no API change, no behaviour change for the default setup.

Split into **1A** (launch path: 1.1–1.5 + 5.1) and **1B** (UI, Proton Manager and
the remaining sandbox binds: 1.6–1.12). **Both are complete.**

- [x] **1.1** `fungus/logger.py:48-68` — `get_logger()` attaches the shared handler to
      whichever logger is created first instead of to the root logger.
      Reproduce: `get_logger("fungus.constants")` then `get_logger("fungus.x").info(...)`
      → the INFO line is dropped. Affects `fungus-proton-manager.py` (module-level
      `get_logger` runs before `set_level()`).
      Done: a single `_ensure_handler()` installs the handler on `logging.root`;
      `get_logger()` is now `_ensure_handler()` + `logging.getLogger(name)`.
      Covered by `tests/test_logger.py` (subprocess, mirrors the real import order):
      one handler on root, none on named loggers, an unrelated logger's INFO is
      emitted, no duplicated lines. This also closes **5.5**.
- [x] **1.2** `fungus/game_launcher.py:88-98` — `HOME_SHARED_BINDS` hardcodes
      `~/.local/share/{umu,Steam,fungus-launcher}` and `~/.Xauthority`.
      Everything else uses `PathManager`. With a custom `XDG_DATA_HOME` the sandbox
      binds non-existent paths.
      Done: the `ClassVar` is gone; `_home_shared_binds()` resolves through
      `PathManager.user_data(...)` / `Path.home()` at call time. It also **skips
      entries whose source does not exist** — verified against bwrap 0.12.0, which
      aborts with `Can't find source path` rather than ignoring a missing bind, so
      a missing `~/.Xauthority` (normal on Wayland-only sessions) or a not-yet
      downloaded `~/.local/share/umu` killed the sandbox outright.
      Covered by `tests/test_sandbox_paths.py`. Follow-up opened: **1.12**.
- [x] **1.3** `fungus/game_launcher.py:333-341` — `_check_steam_runtime()` hardcoded
      `~/.local/share/umu/<variant>`. Now `PathManager.user_data("umu", variant)`.
      Covered by `tests/test_sandbox_paths.py::TestSteamRuntimeCheck`.
- [x] **1.4** `fungus/game_launcher.py:508` — playtime was saved under
      `os.environ["GAMEID"]`, which `start()` sets to `protonfix or gameid`
      (`:381`). When a protonfix is set, `library.load()` misses and playtime is lost.
      Done: uses `self.game.gameid`, and the silent `except Exception: pass` now
      logs a warning. Covered by `tests/test_playtime.py`.
- [x] **1.5** `fungus/game_launcher.py:327` — `inner_cmd.append(game.game_arguments)`
      passed the whole string as one argv element, so `-d3d11 -fullscreen` was a
      single argument. Done: `inner_cmd.extend(shlex.split(game.game_arguments))`.
      Covered by `tests/test_sandbox_paths.py` (splitting and quoting); the existing
      `test_run_manager.py::test_game_arguments_appended` still passes unchanged.
      The dead `# inner_cmd = ["/bin/bash", "-c", ...]` comment next to it was removed.
- [x] **1.6** `fungus/main_window.py:760` — `os.system(f'chmod -R u+rwX "{prefix_path}"')`
      interpolated a user path into a shell string. Now
      `subprocess.run(["chmod", "-R", "u+rwX", prefix_path], check=False)`.
- [x] **1.7** `fungus/main_window.py:159-162` — `on_destroy` was never connected, so
      `dispatcher.stop()` never ran and the 50 ms pump timeout lived for the whole
      session. Chose the `on_close` route: `on_close` now calls
      `self.dispatcher.stop()` before quitting, and `on_destroy` is deleted. This
      also completes the `on_destroy` bullet of **2.3**.
- [x] **1.8** `fungus/main_window.py:327` — `on_item_right_click` called
      `self.library.load_all()` (one INI read per game, per right-click) to find a
      single playtime. Now `self.library.load(game.gameid)`.
- [x] **1.9** `fungus/proton_manager.py:396` — the release archive was written to
      `os.getcwd()`; a killed or failed download left a several-hundred-megabyte
      tarball in whatever directory the Proton Manager was started from. Now staged
      in a `tempfile.mkdtemp()` directory that is removed in a `finally`. The
      download also moved inside the `try` (a connection error used to escape the
      function entirely) and gained a 60 s socket timeout — the request previously
      had none and could hang forever. Covered by
      `tests/test_proton_manager.py::TestDownloadAndExtract`.
- [x] **1.10** `fungus/proton_manager.py:137-175` — `fetch_releases()` paginated with
      no cap and indexed `release["tag_name"]` unguarded. Now capped at
      `MAX_RELEASE_PAGES = 5`, releases without a `tag_name` and assets without a
      `name` are skipped, and a non-JSON 403 body no longer raises. Covered by
      `tests/test_proton_manager.py::TestFetchReleasesHardening`.
- [x] **1.11** `fungus/add_game_dialog.py:581,828` — `subprocess.run(f'icoextract "..."',
      shell=True)` with interpolated paths. Both call sites now use argv form.
      **3.3** still applies (the two blocks remain near-duplicates).
- [x] **1.12** `SYSTEM_RO_BINDS` bound `/usr/lib64` and `/usr/bin` unconditionally.
      bwrap 0.12.0 aborts with `Can't find source path` rather than skipping a
      missing source, so the sandbox could not start at all on a distro without
      `/usr/lib64` (Debian, Ubuntu — i.e. any dev build made in this container).
      Added `GameLauncher._existing_binds()`, applied to `SYSTEM_RO_BINDS` and
      reused by `_home_shared_binds()`. Covered by
      `tests/test_sandbox_paths.py::TestSystemBindExistence`.

Also fixed while in the area: `fungus-proton-manager.py:_gtk_events_pending` claimed
in its docstring to "always return True to keep pumping" while returning `None`.
Returning `True` would have spun `download_and_extract`'s pre-extraction loop
forever, so the loop was replaced with a single explicit pump call and the
docstring corrected.

**Not covered by tests:** 1.6, 1.7, 1.8 and 1.11 are UI code that the suite still
does not execute (only `tests/test_imports.py` imports those modules). They need
smoke items **S6, S7, S13, S15, S16** and a normal app shutdown.

Manual smoke for Phase 1: launch a game with a protonfix set (check playtime is
recorded), launch with multi-word game arguments, delete a game with a prefix,
run the Proton Manager download.

**1A verified on a real desktop** (RPM build, 2026-11-24): game launches
normally — S1, S2, S3, S20 pass.

For 1A the sandbox was additionally smoke-tested by hand: the generated bwrap
argv was executed with `--proc` removed (this container cannot mount proc) and
the sandbox started with `/usr` read-only, the custom-`XDG_DATA_HOME` `Steam`
directory, `/tmp` and `/dev` all present. **1B still needs a desktop run:**
S6, S7, S13, S15, S16 plus a normal app shutdown.

---

## Phase 2 — dead code removal

Roughly 350 production LOC and 120 test LOC. Each item was verified to have no
references outside its own definition (AST scan over every `.py`, `.ui`, `.in`,
`.build`, `.desktop` and `.md` file in the tree — there are no Glade `.ui` files,
so a handler that no Python `connect()` mentions is genuinely unreachable).

Split into **2A** (unambiguous removals) and **2B** (items that needed a Phase 6
decision). **Both are complete.**

- [x] **2.1** `fungus/__init__.py` — removed the lazy `__getattr__` + `__all__`
      machinery (76 LOC). Nothing does `from fungus import X`; all importers use
      `fungus.<module>` directly. `from fungus import config_manager as cm` keeps
      working — that is a submodule import, not `__getattr__`.
- [x] **2.2** `fungus/utils_pure.py` — removed `_resolve_runner_to_directory()`,
      its re-export in `fungus/utils.py`, and `tests/test_utils_pure.py::TestResolveRunnerToDirectory`
      (10 tests).
- [x] **2.3** `fungus/main_window.py` — removed `save_games()` and the
      write-only `self._deleted_gameid`, the unused `add_shortcut()` wrapper, the
      never-populated `self.processes = {}`, and turned `self.flowbox_child` into a
      local in `add_item_list`. `on_destroy` went in **1.7**.
      `on_button_play_clicked` went too, but its two pre-launch checks were **moved
      into `_launch_game()`** rather than deleted (option A, see the note at the end
      of this phase): they are the only place those validations exist, and before
      this no launch path ran them. The check itself is now
      `_pre_launch_blocker() -> "game-directories" | "umu-run" | None`, covered by
      `tests/test_pre_launch_validation.py`.
- [x] **2.4** `fungus/settings_dialog.py` — removed `on_entry_changed()`
      (this dialog has no `Gtk.Entry` widgets) and `get_dir_size()`; `os` became an
      unused import and went too. Per **6.3** (option B) also removed
      `check_modified()`, `track_modifications()` and its call in `__init__`, the
      `show_warning_dialog2()` wrapper that only `check_modified()` used, and
      `self.modified`. Note `track_modifications()` *was* called — from `__init__` —
      so it connected handlers on every Entry, CheckButton, ComboBox and TreeView in
      the dialog; only the result was never read.
- [x] **2.5** `fungus/add_game_dialog.py` — removed `update_preview()` (never
      connected: no file chooser here sets a preview widget), the write-only
      `self._environment_vars`, and the `find_largest_resolution` wrapper method
      (the one call site now calls the imported function directly).
- [x] **2.6** `fungus/shortcuts.py` — kept `shortcut_exists()` and used it, which
      was the preferred branch: three hand-built
      `f"{app_dir}/{game.gameid}.desktop"` / `f"{desktop_dir}/…"` paths in
      `main_window` (context-menu labels, desktop toggle, appmenu toggle) now call
      it, and the `app_dir` / `desktop_dir` imports are gone.
- [x] **2.7** `fungus/dispatcher.py` — removed `_NoOpDispatcher`.
- [x] **2.8** `fungus/proton_manager.py` — removed `RateLimited` (never raised) and
      its `__all__` entry; `RateLimitError` is raised at `:161` and stays. Fixed the
      stale comment in `fungus-proton-manager.py` that named it.
- [x] **2.9** `fungus-proton-manager.py` — option A: `_fetch_releases_async()` now
      catches `RateLimitError` before the blanket `except Exception` and calls
      `_render_rate_limited()`. The prepared message and the render method both
      existed; a rate-limited GitHub API used to show the generic error label with
      raw exception text instead. Not new functionality — one line of routing that
      makes an existing message reachable.
- [x] **2.10** `fungus/game_launcher.py` — option B: deleted `stop()`. Nothing ever
      called it; process termination goes through `cleanup()` / `_kill_children()`,
      which stay.
- [x] **2.11** `fungus/run_manager.py` — removed the no-op `run_process` /
      `process_thread` (the comment explaining why nobody may call `wait()` on the
      child is kept), the no-op `on_process_started` callback and the matching
      `GameLauncher` parameter (nothing else supplied it, and no test mentions it),
      and the `load_game` re-export shim — `fungus-run.py` now imports the real
      `load_game` from `fungus.game_launcher`.
- [x] **2.12** `fungus/game_launcher.py` — `LaunchHandle.pid` is used
      (`run_manager` passes it to `child_watch_add`), so it stays; documented that
      it is `0` in the failure case, which is why callers do not unwrap
      `handle.process`.
- [x] **2.13** `fungus/main_window.py` — removed `self.working_directory` and
      `os.chdir(self.working_directory)`. `fungus_launcher_dir` is the **config**
      directory (`~/.config/fungus-launcher`), so the whole process was running with
      its config directory as the working directory. Nothing reads a relative path:
      every constant is absolute, `fungus-run` is invoked by absolute path, and
      Python puts the script's directory — not the cwd — on `sys.path`. Safe only
      once **1.9** landed, which is why it waited for MR 52.
- [x] **2.14** option B: removed the `start-maximized` config read in
      `main_window.load_config()`, `self.start_maximized`, and the
      `checkbox_start_maximized` widget in Settings. The checkbox was **created but
      never packed into any container**, so it was not even visible — and
      `update_config_file()` never wrote the key, so it could never have had an
      effect. The key is now absent from the code entirely.
- [x] **2.15** `fungus/run_manager.py` — dropped the `FungusRun = GameLauncher` alias;
      `tests/test_run_manager.py` now imports `GameLauncher` directly.

### 2.3: the Play button never existed

`on_button_play_clicked` was **not connected to anything** — the UI is built in
Python, there are no Glade files, and no `connect()` mentions it. It held the only
two pre-launch validations in the main window:

- "game directories are not configured" (`GameDirectoriesNotConfiguredDialog`), and
- "UMU-Launcher is not installed" (`UmuLauncherNotInstalledDialog`).

All five real launch paths (double-click, context menu Play, context menu Play on
iGPU, Enter key, and the dead button) went straight into `_launch_game()`, which
checked nothing, and `fungus-run` / `GameLauncher` do not check `umu_run` either —
so a missing UMU-Launcher produced a bare spawn error.

**Resolved with option A:** the checks moved into `_launch_game()`, the dead button
was deleted, and both dialog classes stay. This is the one Phase 2 item that changes
what a user sees: launching with no game directories configured, or without
UMU-Launcher installed, now shows a dialog offering to open Settings instead of
spawning a runner that fails. Smoke item **S18** covers the UMU case.

Manual smoke for Phase 2: add / edit / delete a game, open Settings, launch a game.


---

## Phase 3 — duplication collapse

**Complete** (3.1–3.12, MRs 55–60). Mechanical, no behaviour change. Production
code: **+923 / −772, net −151 lines** across the whole phase — the additions are
the new `fungus/ui_helpers.py` and `fungus/cli.py`, which is where the deleted
duplicates went.

Split into tranches: **3A** paths and small helpers (3.4, 3.9, 3.10, 3.11, 3.12),
**3B** dialogs and icon extraction (3.3, 3.6), **3C** the blocking-subprocess
helper and `validate_fields` (3.2, 3.7), **3D** the environment list widget (3.5),
**3E** margins (3.8), **3F** entry-point bootstrap (3.1).

Two things this phase established for the rest of the cleanup:

- **Parity is measured, not asserted.** 3.7 tests pass against both the old and new
  `validate_fields`; 3.8's margin change is proven by a byte-identical 167-node
  widget-tree margin dump.
- **`pytest` cannot construct a single widget** (no display). `scripts/ui_smoke.py`
  covers that locally under Xvfb; making it run in CI is **5.11**.

- [x] **3.1** Entry-point bootstrap. All three entry points carried an identical
      `IS_RPM_BUILD` / `PYTHON_SITE_PACKAGES` / `sys.path.insert` block.
      **The suggested `fungus/bootstrap.py` is impossible**: the block has to run before
      `fungus` is importable, which is the whole reason it exists. So it stays in each
      script, but the `if IS_RPM_BUILD == "true": pass else:` shape and the two
      module-level constants are gone — meson now substitutes the placeholders inline,
      leaving a 4-line block per script. Verified against a real `meson setup`: the
      generated `fungus-launcher` reads `if "true" != "true":` and no `@…@` placeholder
      survives in any of the three.
      The duplicated `-v/--verbose` + `set_level()` preamble **can** be shared, because
      it runs after the import: `fungus/cli.py` adds `add_verbose_flag()` and
      `apply_verbosity()`. Checked that `-v` still means DEBUG: effective level 20
      without the flag, 10 with it.
      `fungus/meson.build` gained `cli.py`; `meson.build` and
      `scripts/check_meson_py_files.py` needed no change (the entry points were already
      generated by a `foreach` loop).
- [x] **3.2** "Run a subprocess in a thread behind a blocking window" — four copies
      (`add_game_dialog`: run / winecfg / winetricks, `settings_dialog`: Proton
      Manager) now call `run_blocking(dispatcher, blocker_parent, widgets, cmd,
      on_finished)` in the new **`fungus/ui_helpers.py`**. The helper creates the
      blocker *before* starting the thread; all four copies assigned
      `self.blocking_window` **after** `Thread.start()`, so a child that exited
      immediately could reach the attribute before it existed. The thread stays
      non-daemon, as it was.
      Not covered by tests — it constructs a `Gtk.Window`, which needs a display.
      Smoke: **S14** (Winecfg / Winetricks) and **S15** (Tools → Run), plus the
      Proton Manager button re-enabling and the runner list refreshing after it
      closes.
- [x] **3.7** `validate_fields()` — the three branches with the same body are now a
      module-level `REQUIRED_FIELDS` table plus one loop. Behaviour is **proven
      identical**: `tests/test_validate_fields.py` (6 tests, run against a stub
      `self` because the method only touches `get_text()`, `get_style_context()` and
      `notebook.set_current_page`) passes against both the old three-branch code and
      the table-driven version. It pins the detail that *every* missing field gets the
      `required` class, not just the first, and that `"path"` mode ignores the prefix
      entirely.
- [x] **3.3** Icon extraction — `extract_icon_from_exe(exe_path, ico_dest, png_dest)`
      in `fungus/shortcuts.py` replaces both ~35-line copies in `add_game_dialog`.
      It returns an `IconExtraction` NamedTuple `(png_path, no_icons)` because the
      caller resets its preview **only** when the executable has no icons
      (`NoIconsAvailableError` / `PEFormatError`), not when `icoextract` genuinely
      failed — a plain `str | None` would have merged those two cases.
      `subprocess` and `PIL.Image` moved into `shortcuts.py`; `add_game_dialog` no
      longer imports PIL. Covered by `tests/test_icon_extraction.py` (5 tests,
      including that the path is passed as an argv entry — the **1.11** guarantee).
Also fixed while in `shortcuts.py`: it imported `Gtk` and `GdkPixbuf` **without ever
calling `gi.require_version`**, which emitted a `PyGIWarning` and would have loaded
GTK 4 if that typelib were installed. Both versions are now pinned.
- [x] **3.4** Scaled icon widget — added `make_scaled_image(path, size=50)` to
      `fungus/shortcuts.py` and replaced all five copies (`shortcuts.py` ×2,
      `add_game_dialog.py` ×2, `main_window.py` ×1 at size 40). `GdkPixbuf` became an
      unused import in `main_window` and went.
- [x] **3.5** Environment-variable list — the two private copies are now **
      `EnvVarList`** in `fungus/ui_helpers.py`: a `Gtk.ScrolledWindow` subclass owning a
      `ListStore(str)` that always keeps one trailing empty row, an editable ellipsizing
      renderer, `Delete`-key removal that never removes the trailing row, a tooltip
      revealing a truncated row, and the empty-row normalisation.
      `settings_dialog` and `add_game_dialog` both expose `env_list` and call
      `get_values()` / `set_values()`; `liststore_environment`, `treeview_environment`
      and eight handler methods are gone.
      The game-directories treeview is deliberately **not** folded in: it has a
      right-click context menu and no trailing-empty-row rule, so it is a different
      widget. No pytest coverage (a widget needs a display); covered by
      `scripts/ui_smoke.py`, see TESTING.md §2.
- [x] **3.6** Dialogs:
      - `GameDirectoriesNotConfiguredDialog` and `UmuLauncherNotInstalledDialog` are
        now one `PreLaunchWarningDialog(parent, blocker)` plus a
        `PRE_LAUNCH_WARNINGS` text table keyed by the **same strings**
        `_pre_launch_blocker()` returns, so the blocker and its message live side by
        side;
      - `settings_dialog` built five raw `Gtk.MessageDialog`s (three INFO in
        `_on_umu_download_done`, two ERROR) — all five now call
        `dialogs.show_message(parent, text, secondary, message_type=…)`;
      - the 44-line hand-built dialog in `add_game_dialog` is now a 7-line
        `create_error_dialog(...)` call. To do that without changing behaviour,
        `create_error_dialog` gained **`parent`** (transient parent) and **`modal`**
        keyword arguments — the hand-built one had both and the shared helper had
        neither.

- [x] **3.8** Margin boilerplate — **141** `set_margin_*` calls (the original estimate of
      95 was low), almost always in groups of two to four on one widget with the same
      value. `pad(widget, top=…, start=…, end=…, bottom=…)` in `fungus/ui_helpers.py`
      replaces 134 of them with 39 calls; the 7 left are single-sided and stay.
      Equivalence is **measured, not eyeballed**: a script walked the widget tree of
      `Main`, `SettingsDialog` and `AddGame` under Xvfb and printed all four margins of
      every node — 167 nodes, byte-identical before and after. Separately, the 134
      removed calls map 1:1 onto 134 keyword arguments in the new calls, so no margin
      was dropped or overwritten.
      Also removed a commented-out `#self.label_miscellaneous.set_margin_top(10)`.

Manual smoke for Phase 3: full pass of the Phase 0.2 checklist.

---

## Phase 4 — structural refactors

**Complete** (4.1–4.9, plus the 5.2 test prerequisite). Done as one MR with one
commit per item, because the items share the same code and reviewing them
together shows whether the ownership boundaries actually hold.

Landed as MR 62. Every commit is green on its own, and each behaviour-changing
item carries a test that **fails against the previous implementation** — checked
by stashing the source change and re-running, not by assumption.

- [x] **4.1** Sandbox builder is pure. `start()` no longer writes into
      `os.environ`; it builds one dict in `_build_launcher_env()` and passes it to
      `build_bwrap_command(..., launcher_env=...)`. The builder reads inherited
      variables from a `host_env` parameter (default `os.environ`) and derives the
      `WINEPREFIX` bind from the env dict instead of reading it back out of the
      process. The leak was real: while writing the 5.2 tests, a case that must
      *not* disable protonfixes failed because an earlier test in the same process
      had launched a game that set `PROTONFIXES_DISABLE=1`.
      Pinned by `test_start_does_not_mutate_the_process_environment`.
- [x] **4.2** Signal handlers. The constructor no longer registers `SIGUSR1` /
      `SIGTERM` for the whole process. `install_signal_handlers(launcher)` is an
      explicit call made by `run_manager` — the path that only runs inside
      `fungus-run`, the process that owns the game.
- [x] **4.3** `_LaunchSession` in `run_manager` replaces ~170 lines and 11 nested
      closures sharing a `splash_container = [None]` cell. The splash is built in
      the constructor, so the "splash is missing" branches (unreachable: no
      callback could fire before `start()`) are gone rather than carried over.
      Private cross-module access removed: `GameLauncher.feed_output_line()` and
      `SplashWindow.on_process_exit()` are now public.
- [x] **4.4** `LauncherCallbacks` dataclass replaces the ten keyword callbacks of
      `GameLauncher.__init__`; internally the ten write-only attributes became one
      `self._cb`.
- [x] **4.5** Watchdog ownership. The GLib child watch owns the exit path; the
      watchdog thread is now started by `_start_watchdog()` only after a
      successful spawn, and `_watchdog_loop` returns after its first sweep
      instead of looping forever. The sweep logic itself is unchanged.
- [x] **4.6** Dispatcher. The docstring claim ("replaces scattered `GLib.idle_add`")
      was false — `run_manager` and `splash_window` still use `idle_add`, and
      correctly so (splash output must be immediate, and `fungus-run` has no
      main-window dispatcher to inherit). The docstring now says what it covers.
      **Real bug found on the way:** `add_game_dialog` and `settings_dialog` fell
      back to `GtkDispatcher(lambda _: None)`, which creates no timeout source, so
      every `submit()` on such a dialog was queued and never run. Both defaults now
      install the real pump. Covered by `tests/test_dispatcher.py` and by
      `ui_smoke` asserting a fallback dialog actually has a pump source.
- [x] **4.7** `main_window` builds `Game(...)` with keyword arguments, and calls the
      now-public `AddGame.collect_environment_vars()` instead of reaching into a
      private method in two places.
- [x] **4.8** `constants.py` no longer runs `os.makedirs()` at import time. Every
      consumer already creates what it writes into (`GameLibrary.__init__`,
      `ConfigManager.save`, `umu_manager`, `proton_manager`, `AddGame`,
      `main_window`). Pinned by a subprocess test that imports `fungus.constants`
      with `XDG_*` pointed at a temp dir and asserts nothing was created.
- [x] **4.9** `scripts/check_handlers.py` walks the AST. The old regex
      (`self.X.connect("sig", self.y)`) missed lambdas, `connect_after` /
      `connect_object`, and every scheduler call, so the signals job passed
      trivially. It now checks connect variants, widget assignments from `Store`
      contexts, and `self.<handler>` passed to `idle_add` / `timeout_add` /
      `io_add_watch` / `child_watch_add` / `submit` for project-style names.
      Verified by injection: four planted defects produce exactly four errors.

## Phase 5 — tests

**Complete except 5.6**, which is a decision rather than a task. Landed as MR 63,
one commit per item. Both new-coverage items produced a real fix, which is the
argument for writing the tests.

- [ ] **5.0** Baseline: confirm `pytest` is green in CI and record the count
      (235 passed, 37 sandbox-only errors).
- [x] **5.1** Sandbox-path tests: assert the bwrap bind list follows
      `XDG_DATA_HOME` / `XDG_CONFIG_HOME` / `XDG_RUNTIME_DIR`. Landed with 1A as
      `tests/test_sandbox_paths.py`. It would have caught **1.2**, **1.3**,
      **3.9**, **3.10**.
- [x] **5.2** `GameLauncher.start()` / `cleanup()` / `_kill_children()` have no direct
      tests. Cover: playtime is written under `game.gameid` even when `protonfix` is
      set (done — `tests/test_playtime.py`); validation failures return
      `LaunchHandle(None, 0)` and fire the right callback; spawn error path.
- [x] **5.3** `fungus/shortcuts.py` has no tests. 23 tests in
      `tests/test_shortcuts.py` for the three `.desktop` helpers and
      `find_largest_resolution` — pure filesystem work despite living in a
      GTK-dependent module, so they need no display. **Found:**
      `create_shortcut(game, True, "both", ...)` wrote nothing — the docstring
      lists `"both"`, `remove_shortcut` and `shortcut_exists` handle it, only the
      create path matched neither branch. Latent (no caller passes `"both"`
      there), fixed and pinned by a test that fails against the old code.
- [x] **5.4** `config_manager._read_legacy()` had two tests; it now has eleven,
      including the trigger (a file `configparser` rejects, i.e. no section
      header) and the fact that a valid INI file never reaches it. **Found:** a
      `config.ini` with a non-UTF-8 byte raised an unhandled `UnicodeDecodeError`
      out of `ConfigManager()`, which is constructed during startup — the
      launcher would not start. `_read_file` / `_read_legacy` now log and keep
      the defaults.
- [x] **5.5** `logger` test from **1.1** — landed with 1A as `tests/test_logger.py`.
- [ ] **5.6** Decide the retention policy for the two migration paths
      (`game_model.migrate_to_per_game` / `needs_migration`, and
      `config_manager._read_legacy`). Keep the tests either way.
- [x] **5.10** Test isolation: `fungus/config_manager.py:13` used to bind
      `_config_path = Path(fungus_launcher_dir) / "config.ini"` **at import time**, so the
      `tmp_config_dir` fixture in `tests/conftest.py` (which patches `XDG_CONFIG_HOME`)
      has no effect on it.
      `test_run_manager.py::TestLoadGlobalEnv::test_loads_envars_from_config` reads the
      developer's real `~/.config/fungus-launcher/config.ini` and passes only because
      that file usually has no `environment` key. Demonstrated: a scratch script that
      wrote `X=1`, `Y=2` into the real config made that test fail with no code change.
      Either patch `_config_path` in the fixture or resolve the path per call.
      **Resolved by resolving per call**: `config_dir()` / `config_path()` go
      through `PathManager` on every call, the four hand-patched tests are
      simplified, and `TestConfigPathIsolation` pins it (re-introducing the
      import-time binding fails 6 tests). Two unused duplicates of the same path
      (`constants.fungus_launcher_dir`, `constants.config_file_path`) are gone.
      Follow-up commit adds an autouse session fixture that redirects
      `XDG_CONFIG_HOME` / `XDG_DATA_HOME` / `XDG_CACHE_HOME` for the whole run,
      so no test can reach the real home: with it, a full run leaves both real
      directories uncreated; without it, something still creates
      `~/.config/fungus-launcher`.
- [x] **5.11** CI has no display, so no widget is constructed anywhere in the
      suite. A `ui-smoke` lint job now runs `xvfb-run -a python scripts/ui_smoke.py`
      (same image and `apt-packages.txt` as the other lint jobs, plus `xvfb` and
      `xauth`). A dedicated job was chosen over "a pytest test that skips when
      there is no display" because a skip is not a check. `ui_smoke.py` now puts
      the repository root on `sys.path` itself — running a file puts *its own*
      directory on `sys.path`, so it had needed `PYTHONPATH=.` by hand.

- [ ] **5.12** Found while fixing 5.10: `fungus/constants.py` binds every user
      path at import time, so which value a test sees depends on import order.
      `tests/test_steamrt_timestamp.py` created `~/.local/share/fungus-launcher`
      for real, but only when it ran *after* another test file: run alone,
      `fungus.constants` is first imported inside a test while `tmp_data_dir`
      has patched `XDG_DATA_HOME`, so `UMU_INSTALL_DIR` lands in the temp tree;
      run after a file that imports it at module level, it is frozen to the real
      home. The session-wide XDG fixture contains the damage, and that fixture
      now patches `UMU_INSTALL_DIR` as well as `STEAMRT_CHECK_FILE`. The real fix
      would be to resolve these paths per call, as `config_path()` does — worth
      doing before anything else grows an import-time dependency on them.

---

## Phase 6 — open decisions

Five of these are answered — **6.1**, **6.3** and **6.4** on 2026-11-24, **6.2** and
**6.5** on 2026-11-25 — and are recorded here so the reasoning does not get
re-litigated.

- [x] **6.1** `start-maximized` — **decided: delete.** The checkbox was created but
      never packed into a container, so it was invisible, and `update_config_file()`
      never wrote the key. Removed with **2.14**.
- [x] **6.2** `launch_arguments` — **decided: apply it.** It is *not* the field that
      reaches the game: `game_arguments` already does that (`game_launcher.py`, the
      `shlex.split` fix in **1.5**). Upstream (`faugus/shortcut.py:731` on
      `pre-fork`) pasted `launch_arguments` into the generated shell command **in
      front of** `umu-run`, which is why its tooltip reads
      `PROTON_USE_WINED3D=1 gamescope -W 2560 -H 1440` — a shell prefix holds
      `NAME=value` assignments and a wrapper command (`gamescope`, `mangohud`,
      `gamemoderun`). This fork replaced that shell line with an argv list and
      never re-implemented the prefix, so the field went inert.
      `split_launch_arguments()` in `utils_pure.py` now splits it the way a shell
      would: leading `NAME=value` tokens join the sandbox environment, and the
      first non-assignment token starts a wrapper argv placed **before** `umu_run`
      (`/usr` is bound read-only, so a wrapper in `/usr/bin` resolves inside the
      sandbox). Assignments sit above the global and per-game Environment layers
      but below the launcher's own, so the field cannot hijack `GAMEID` /
      `WINEPREFIX` / `PROTONPATH`. Unbalanced quotes are logged and ignored rather
      than aborting the launch. The tooltip now says what the field does.
      Covered by `tests/test_launch_arguments.py` (17 tests; 7 of them fail against
      the previous code). Smoke item **S26**.
- [x] **6.3** Settings "unsaved changes" prompt — **decided: delete the tracking
      machinery.** `check_modified()` was never called, so the prompt could not
      appear; wiring it would be new functionality. Removed with **2.4**.
- [x] **6.4** `GameLauncher.stop()` — **decided: delete.** Removed with **2.10**;
      termination goes through `cleanup()` / `_kill_children()`.
- [x] **6.5** `data/run.desktop.in` — **decided: delete.** The entry was
      `Exec=fungus-run` with no `--game`, and `fungus-run.py` answers that with
      `parser.error("no game provided. Use --game <gameid>.")` — usage text on
      stderr, exit 2, no window. `NoDisplay=true` keeps it out of the application
      menus and the "Open With" list, so nothing normally launches it, and the
      entry is spec-valid, which is why `desktop-file-validate` during the RPM
      build never complained. It also gives the runner no desktop identity:
      startup notification matches a window to the `.desktop` file that was
      launched (the per-game shortcut), and the app sets no `StartupWMClass` /
      `GLib.set_prgname()`.
      History: upstream shipped a second entry of this shape that **was**
      functional — `io.github.Faugus.faugus-launcher.shortcut.desktop.in`, with
      `MimeType=application/x-ms-dos-executable;application/x-msi;…` and
      `Exec=python -m faugus.shortcut %f`, i.e. "click an .exe, add it as a game".
      The fork deleted that one along with `faugus/shortcut.py` in `2d7e9e2`;
      `run.desktop.in` never had a `MimeType` key and survived by accident.
      Bringing the MIME handler back would be new functionality, so it stays out.
      Deleted the file plus its `configure_file` and `install_data` entries in
      `data/meson.build`. Proven with a real `meson setup` + `ninja install` into
      a `DESTDIR`: `%{_datadir}/applications/` now receives exactly
      `fungus-launcher.desktop` and `fungus-proton-manager.desktop`. Game
      shortcuts are untouched — `fungus/shortcuts.py` still writes
      `Exec=<fungus-run> --game <gameid>` at runtime. Closes **7.5**.
- [ ] **6.6** `fungus_backup` (`constants.py:45`) is always `False`; the branch in
      `main_window.on_settings_dialog_response` runs `subprocess.Popen([sys.executable,
      __file__])`, which cannot work after install. Delete the flag and the branch?

---

## Phase 7 — repo and packaging hygiene

- [ ] **7.1** Version drift: `meson.build:3` says `1.15.5`, `.gitlab-ci.yml:7` says
      `VERSION: 1.15.13`. Single source of truth.
- [x] **7.2** `apt-packages.txt` listed `gir1.2-gtk-4.0` while the code requires
      GTK 3 (`gi.require_version("Gtk", "3.0")`). Fixed early by **0.5**.
- [ ] **7.3** `README.md` dependency list (`meson ninja pygobject requests pillow
      psutil icoextract bubblewrap`) does not mention `libcanberra` (used by
      `dialogs.py:92` `canberra-gtk-play`) and does not match the RPM `Requires:` in
      `fungus-launcher.spec`. Align both.
- [ ] **7.4** `ruff.toml` sets `target-version = "py310"` while the code uses
      `X | None` unions and `match`-free 3.10+ syntax; the RPM builds against Fedora
      43-45 Python. Confirm the floor and set it in one place (also
      `pyproject`/pyright `pythonVersion` if added).
- [x] **7.5** — **closed by 6.5.** The `%files` glob
      `%{_datadir}/applications/*.desktop` now covers exactly the two entries that
      work, so there is no third file to name explicitly.
- [ ] **7.6** `AGENTS.md` is 2 lines. Extend it with the commands from "How to use
      this file" once the plan is finished, or move them into `CONTRIBUTING.md`.
- [ ] **7.7** When this file is finished, delete it or move it to `doc/` (note that
      `.gitignore` currently ignores `doc/`).

---

## Progress log

| Date | Phase/task | Branch / MR | Notes |
|------|------------|-------------|-------|
| 2026-10-09 | 0.1-0.3 done, 0.4-0.8 opened | [MR 49](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/49) → `dev` | Baseline recorded: 272 tests, pyright 0/0/0, ruff/signals/meson clean (CI pipeline 72137, reproduced locally). `TESTING.md` added. Dev container now runs the full suite (apt `python3-gi` + `gir1.2-gtk-3.0`, `.venv --system-site-packages`). `build-45` red for infra reasons. |
| 2026-11-24 | 0.4, 0.5, 7.2 done; 0.6 resolved | [MR 50](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/50) → `dev` | `tests/test_imports.py` imports all 20 modules for real in a subprocess; `apt-packages.txt` now installs `gir1.2-gtk-3.0`. CI proof: job 155422 installed the GTK 3 typelib, collected 273 items and ran `tests/test_imports.py` (not skipped) — 273 passed. Fedora 45 mirror 404 was transient. |
| 2026-11-24 | 1.1-1.5, 5.1, 5.5 done; 1.12 opened | [MR 51](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/51) → `dev` | Launch-path fixes: root logger handler, `PathManager`-based home binds (plus skipping missing sources — bwrap aborts on them), `PathManager` Steam Runtime path, playtime under `game.gameid`, `shlex.split` game arguments. New `test_sandbox_paths.py` / `test_logger.py` / `test_playtime.py`; 14 of 18 fail against the old code. CI job shows 291 passed. **Needs a real desktop smoke run (S1, S2, S3, S20).** |
| 2026-11-24 | 1A smoke-tested on a real desktop | — | RPM build, game launches normally: S1, S2, S3, S20 pass. |
| 2026-11-24 | 1.6-1.12 done | [MR 52](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/52) → `dev` | chmod argv, callback pump stopped on close (`on_destroy` deleted), single-game playtime read, Proton archive staged in a temp dir + download timeout + error handling, pagination cap and malformed-entry guards, icoextract argv, `_existing_binds()` for `/usr/lib64`. 10 new tests, 8 fail against the old code. CI: 302 passed. **Needs a desktop run: S6, S7, S13, S15, S16 + clean shutdown.** |
| 2026-11-24 | 2A dead code removed | [MR 53](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/53) → `dev` | 2.1, 2.2, 2.3 (partial), 2.4 (partial), 2.5, 2.6, 2.7, 2.8, 2.11, 2.12, 2.13, 2.15. Production −235 LOC, tests −10. Verified with an AST scan: no Glade files exist, so an unconnected handler is unreachable. 292 passed (302 − 10), ruff clean, pyright 0/0/0. **Found:** `on_button_play_clicked` is connected to nothing, so both pre-launch validation dialogs are unreachable — see the 2.3 note. |
| 2026-11-24 | 2B: decided items done | [MR 54](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/54) → `dev` | Decisions: **A** for 2.3 and 2.9, **B** (delete) for 2.4, 2.10, 2.14. Pre-launch checks moved into `_launch_game()` via `_pre_launch_blocker()` — they had been unreachable, so this is the one Phase 2 item that changes what a user sees. `_render_rate_limited()` wired to `RateLimitError`. Deleted `check_modified`/`track_modifications`/`show_warning_dialog2`/`self.modified`, `GameLauncher.stop()`, and `start-maximized` (its Settings checkbox was created but never packed, so it was invisible). 4 new tests in `test_pre_launch_validation.py`. 296 passed. **Needs S1 and S21 on a desktop.** |
| 2026-11-24 | 3A paths and small helpers | [MR 55](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/55) → `dev` | 3.4 `make_scaled_image()` (5 copies), 3.9 `COMPAT_TOOLS_SUBPATH` (5 spellings; kept as a fragment so runtime `share_dir`/`XDG_DATA_HOME` patching keeps working), 3.10 single `umu_run` definition + `get_umu_run_path()` deleted, 3.11 `utils.py` re-export shim deleted, 3.12 wrapper methods deleted — `settings_dialog.show_warning_dialog` was fully dead and `main_window`'s three wrappers shadowed the functions they wrapped. 294 passed (−2 deleted `get_umu_run_path` tests), ruff clean, pyright 0/0/0. |
| 2026-11-24 | 3B dialogs and icon extraction | [MR 56](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/56) → `dev` | 3.3 `extract_icon_from_exe()` replaces two ~35-line copies; returns an `IconExtraction` NamedTuple so the "no icons" vs "icoextract failed" distinction (which decides whether the preview resets) survives. 3.6 the two pre-launch dialogs became one `PreLaunchWarningDialog(parent, blocker)` + a text table keyed by the same blocker strings; five raw `Gtk.MessageDialog`s in `settings_dialog` now call `dialogs.show_message()`; the 44-line hand-built dialog in `add_game_dialog` is a 7-line `create_error_dialog()` call — the helper gained `parent` and `modal` so transience and modality are unchanged. Bonus: `shortcuts.py` imported Gtk/GdkPixbuf without `gi.require_version`. 5 new tests, 299 passed. |
| 2026-11-24 | 3C subprocess helper + validate_fields | [MR 57](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/57) → `dev` | 3.2 four copies of "run a subprocess in a thread behind an invisible modal blocker" now call `run_blocking()` in the new `fungus/ui_helpers.py`; the helper creates the blocker before starting the thread, which the four copies did not (latent race if the child exited immediately). 3.7 `validate_fields()` is table-driven over `REQUIRED_FIELDS`; 6 new tests pass against both the old and new implementations, so parity is proven rather than asserted. Production −77 LOC. 305 passed. |
| 2026-11-24 | 3D environment list widget | [MR 58](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/58) → `dev` | 3.5 the two private environment-variable liststores collapse into `EnvVarList` in `fungus/ui_helpers.py`; both dialogs now expose `env_list` and eight handlers plus two widget attributes are gone. Added `scripts/ui_smoke.py`: builds `SettingsDialog`, `AddGame` and `Main` under Xvfb and asserts the wiring `pytest` cannot reach (no display there). Found **5.10** while writing it — `ConfigManager` binds its path at import time, so the `tmp_config_dir` fixture does not isolate it. 305 passed. |
| 2026-11-24 | 3E margin boilerplate | [MR 59](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/59) → `dev` | 3.8 `pad()` in `fungus/ui_helpers.py` replaces 134 of the 141 `set_margin_*` calls with 39 calls across six files. Proven equivalent: a widget-tree margin dump of `Main`, `SettingsDialog` and `AddGame` under Xvfb is byte-identical (167 nodes), and the 134 removed calls map 1:1 onto the new keyword arguments. 305 passed. |
| 2026-11-24 | 3F entry-point bootstrap | [MR 60](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/60) → `dev` | 3.1 the three bootstrap blocks shrink from 11 lines to 4 (meson substitutes inline); the shared `fungus/cli.py` carries `add_verbose_flag()` / `apply_verbosity()`. The planned `fungus/bootstrap.py` turns out to be impossible — the block must run before `fungus` is importable. Verified with a real `meson setup`: substitution correct, no placeholders left. **This closes Phase 3.** 305 passed. |
| 2026-11-25 | Phase 4 (all items) | [MR 62](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/62) → `master` | 4.1–4.9 plus the 5.2 prerequisite, one commit per item on a single branch. Launch path ownership made explicit: env dict instead of `os.environ`, entry point owns signal handlers, `_LaunchSession` owns a launch, child watch owns the exit path. Found and fixed a real bug in 4.6 (fallback `GtkDispatcher(lambda _: None)` silently dropped every `submit()`). 344 passed. |
| 2026-11-25 | Phase 5 (5.3, 5.4, 5.10, 5.11) | [MR 63](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/63) → `master` | Test isolation first: `config_path()` resolves per call, and an autouse session fixture redirects the XDG tree so no test can touch the real home (demonstrated: the old code wrote `default-runner = Isolated-Runner` into it). 23 shortcuts tests + 11 legacy-config tests. Two real fixes: `create_shortcut(..., "both", ...)` wrote nothing, and a non-UTF-8 `config.ini` raised out of `ConfigManager()` and stopped the launcher starting. New `ui-smoke` CI job builds the real widgets under Xvfb. Found **5.12**. 382 passed, 1 skipped. |
| 2026-11-25 | 6.2 decided and applied | [MR 64](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/64) → `master` | **Launch Arguments now work.** The field was stored, edited and persisted but read by nothing. Decided to apply it rather than delete it, and to apply it with its upstream meaning — a prefix in front of `umu-run`, not arguments for the game (that is `game_arguments`, already handled by **1.5**). `split_launch_arguments()` splits it shell-style: leading `NAME=value` → sandbox environment, remainder → wrapper argv before `umu_run`; the assignments outrank the Environment tab but never the launcher's own `GAMEID`/`WINEPREFIX`/`PROTONPATH`. 17 new tests, 7 fail against the old code. 399 passed, 1 skipped. **Needs S26 on a desktop.** |
| 2026-11-25 | 6.5 done, closes 7.5 | [MR 65](https://gitlab.fakecake.org/git/fungus-launcher/-/merge_requests/65) → `master` | `data/run.desktop.in` deleted, with its `configure_file` and `install_data` entries. The entry was `Exec=fungus-run` with no `--game` (argparse usage error, exit 2) and `NoDisplay=true`, so nothing could reach it; upstream's functional sibling — the `.exe`/`.msi` MIME handler — was already removed in `2d7e9e2`. Proven with a real `meson setup` + `ninja install` into a `DESTDIR`: `share/applications/` now gets exactly two files. No test coverage possible (no code reads it); `build-45` is the check that the RPM payload is still valid. |
|      |            |             |       |
