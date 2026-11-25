# Lessons learned — environment notes for this host

Not part of the [cleanup plan](CLEANUP.md). Records what the dev host actually
provides, so the next session does not re-discover it.

## Verification commands that work here (2026-11-25, `master` @ `b71fd49`)

| Check | Result |
|-------|--------|
| `.venv/bin/ruff check .` | clean |
| `.venv/bin/python -m pytest` (4 files ignored, see below) | 344 passed, 1 failed |
| `npx --registry=https://nexus.fakecake.org/repository/npm pyright fungus tests scripts fungus-launcher.py fungus-run.py fungus-proton-manager.py` | 0 errors, 0 warnings |
| `python3 scripts/check_handlers.py` | clean |
| `python3 scripts/check_meson_py_files.py` | clean |
| CI pipeline 73152 (`master`) | all 8 jobs green, incl. `ui-smoke`, `pytest`, `build-45`, `deploy-45` |

## The venv is not persistent

`.venv/` was absent on a fresh session. Recreate it (pip is preconfigured to use
`https://nexus.fakecake.org/repository/pip/simple`, so this works offline):

```sh
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt pytest ruff
```

`python3-gi` **is** installed system-wide (`import gi` works), so `--system-site-packages`
is already satisfied.

## `gir1.2-gtk-3.0` is missing and cannot be installed here

No typelib beyond GLib/GObject/Gio/GIRepository exists in
`/usr/lib/x86_64-linux-gnu/girepository-1.0/`, so `gi.require_version("Gtk", "3.0")`
raises `ValueError: Namespace Gtk not available`. Consequences:

- collection errors in `tests/test_icon_extraction.py`, `tests/test_shortcuts.py`,
  `tests/test_validate_fields.py`, `tests/test_pre_launch_validation.py`;
- `tests/test_imports.py::test_every_module_imports` fails (by design — it fails
  rather than skips when `gi` exists but the GTK 3 typelib does not).

Workaround for a local run (CI covers the rest):

```sh
.venv/bin/python -m pytest -q \
  --ignore=tests/test_icon_extraction.py --ignore=tests/test_shortcuts.py \
  --ignore=tests/test_validate_fields.py --ignore=tests/test_pre_launch_validation.py
```

344 passed + those 4 files (23 + 5 + 6 + 4 = 38 tests) = the recorded 382 baseline.

`apt` points at Nexus (`/etc/apt/sources.list.d/debian.sources`), but this session
runs as uid 1001 with **no sudo**, so `apt-get install gir1.2-gtk-3.0` (TESTING.md §1)
is not possible. Ask for the package to be installed in the image instead.

## Meson packaging probes work here

`meson` and `ninja` are not on the host, but pip installs both into the venv
(Nexus proxy):

```sh
.venv/bin/pip install meson ninja
PATH="$PWD/.venv/bin:$PATH" meson setup /tmp/probe .
PATH="$PWD/.venv/bin:$PATH" DESTDIR=/tmp/destdir ninja -C /tmp/probe install
find /tmp/destdir -name "*.desktop"
```

Use the `DESTDIR` **environment variable** — `ninja install --destdir …` fails
silently. This is how a `.desktop` / install-payload change is verified without
an RPM build; CI `build-45` then confirms the real RPM (`Provides: application(…)`
lists the installed desktop files).

## `CLEANUP.md` progress-log rows collide between MRs

Every phase appends a row to the same place (just above the trailing empty row of
the progress-log table), so two open MRs that both add a row **will** conflict in
`CLEANUP.md`. Check `detailed_merge_status` before pushing:

```sh
glab api "projects/git%2Ffungus-launcher/merge_requests?state=opened" \
  | python3 -c "import sys,json;[print(m['iid'],m['detailed_merge_status'],m['has_conflicts']) for m in json.load(sys.stdin)]"
```

Fix: `git fetch && git rebase origin/master`, keep **both** rows in date order,
`git add CLEANUP.md`, then
`GIT_EDITOR=true git rebase --continue` — without `GIT_EDITOR` the rebase aborts
with "Terminal is dumb, but EDITOR unset". Verify the resolution with
`git diff origin/master -- CLEANUP.md` so nothing was dropped. `git push
--force-with-lease` then flips the MR back to `mergeable`.

Related: a branch created with `git checkout -b` while another feature branch is
checked out **stacks on it**, so the new MR would show both commits. Recreate it
from `origin/master` instead.

## GitLab access

`~/.pi/agent/bin/glab` is preconfigured; always pass `-R git/fungus-launcher`.
`glab mr list` has no `--state` flag — the default already lists open MRs.
Project path is `git/fungus-launcher`. `git config user.name/email` is **unset**,
so a commit lands as `Pi Coding Agent <noreply@fakecake.org>`; the history uses
`fox <fox@fakecake.org>`, so amend the author (and set `GIT_COMMITTER_NAME` /
`GIT_COMMITTER_EMAIL`) to match. MR numbers are predictable — the progress log in
`CLEANUP.md` names the MR before it is created, so create the MR right after the
commit that cites it.
