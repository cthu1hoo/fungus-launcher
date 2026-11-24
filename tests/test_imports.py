"""Import smoke test — every module under ``fungus/`` must import against real GTK 3.

CLEANUP.md task 0.4.  The rest of the suite either avoids the GTK-dependent
modules entirely or replaces ``gi`` with a ``MagicMock``
(``tests/test_run_manager.py``), so before this test nothing ever executed
``main_window``, ``settings_dialog``, ``add_game_dialog``, ``dialogs``,
``splash_window``, ``shortcuts`` or ``app``.  pyright type-checks them, but a
missing typelib, a wrong ``gi.require_version`` call or an import-time side
effect would pass CI unnoticed.

The check runs in a subprocess: ``fungus.constants`` calls
``gi.require_version`` and resolves paths at import time, and module state is
cached process-wide, so a clean interpreter with patched ``XDG_*`` variables is
the only way to exercise it deterministically and independently of test order.
"""

import importlib.util
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FUNGUS_DIR = ROOT / "fungus"

_NO_PYGOBJECT = 2
_NO_GTK3_TYPELIB = 3

# Child script: require the GTK 3 typelib, then import every module handed to it
# and report all failures at once instead of stopping at the first one.
_CHILD = textwrap.dedent(
    """
    import importlib
    import sys

    try:
        import gi
    except ImportError:
        print("gi is not importable in the child interpreter", file=sys.stderr)
        raise SystemExit(2)

    try:
        gi.require_version("Gtk", "3.0")
    except ValueError as exc:
        print(f"GTK 3 typelib unavailable: {exc}", file=sys.stderr)
        raise SystemExit(3)

    failed = []
    for name in sys.argv[1:]:
        try:
            importlib.import_module("fungus." + name)
        except Exception as exc:
            failed.append(f"{name}: {type(exc).__name__}: {exc}")

    if failed:
        print("\\n".join(failed), file=sys.stderr)
        raise SystemExit(1)
    """
)


def _fungus_modules() -> list[str]:
    """Return every module name under ``fungus/`` except the package itself.

    Discovered from disk so a module added later is covered automatically.
    """
    return sorted(
        path.stem
        for path in FUNGUS_DIR.glob("*.py")
        if path.name != "__init__.py"
    )


def test_every_module_imports(tmp_path: Path) -> None:
    """Import every ``fungus`` module in a clean interpreter against GTK 3."""
    if importlib.util.find_spec("gi") is None:
        pytest.skip("PyGObject (python3-gi) is not installed in this environment")

    modules = _fungus_modules()
    assert modules, f"no modules discovered under {FUNGUS_DIR}"

    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    env["PYTHONPATH"] = str(ROOT)

    proc = subprocess.run(
        [sys.executable, "-c", _CHILD, *modules],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )

    detail = proc.stderr.strip()

    if proc.returncode == _NO_PYGOBJECT:
        pytest.skip(f"PyGObject unavailable in the child interpreter: {detail}")

    if proc.returncode == _NO_GTK3_TYPELIB:
        pytest.fail(
            f"{detail}\n"
            "The app calls gi.require_version('Gtk', '3.0') everywhere. "
            "Install gir1.2-gtk-3.0 (see apt-packages.txt and TESTING.md §1)."
        )

    assert proc.returncode == 0, (
        f"import smoke test failed ({len(modules)} modules, "
        f"exit {proc.returncode}):\n{detail}"
    )


def test_importing_constants_creates_no_directories(tmp_path: Path) -> None:
    """4.8: importing the package must not write into the user's home.

    ``fungus/constants.py`` used to ``os.makedirs`` the config, data and
    prefixes trees at import time, so any tool that merely imported a constant
    created them.
    """
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    env["PYTHONPATH"] = str(ROOT)

    proc = subprocess.run(
        [sys.executable, "-c", "import fungus.constants"],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr

    created = sorted(str(path.relative_to(tmp_path)) for path in tmp_path.rglob("*"))
    assert created == [], f"importing fungus.constants created {created}"
