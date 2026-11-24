"""Logging tests — CLEANUP.md 1.1 / 5.5.

The shared ``StreamHandler`` must be installed on the **root** logger.  It used
to be attached to whichever named logger was created first, so every other
module propagated to a handler-less root and its ``INFO``/``DEBUG`` records were
dropped — only ``WARNING`` and above escaped via ``logging.lastResort``, without
the ``[name] LEVEL message`` prefix.

``fungus.constants`` calls ``get_logger`` at import time, so in the real
applications that first logger is always ``fungus.constants`` and the bug hid
behind it.  The check runs in a subprocess because the handler is process-wide
state.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_CHILD = textwrap.dedent(
    """
    import logging
    import sys

    from fungus.logger import get_logger, set_level

    # Mirrors the real import order: fungus.constants logs at import time.
    first = get_logger("fungus.constants")
    set_level(logging.INFO)

    second = get_logger("fungus.game_launcher")
    second.info("info from second")
    second.warning("warning from second")
    first.info("info from first")

    print("ROOT_HANDLERS=%d" % len(logging.root.handlers), file=sys.stderr)
    print("FIRST_OWN_HANDLERS=%d" % len(first.handlers), file=sys.stderr)
    print("SECOND_OWN_HANDLERS=%d" % len(second.handlers), file=sys.stderr)
    """
)


def _run_child() -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run(
        [sys.executable, "-c", _CHILD],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_handler_lives_on_the_root_logger() -> None:
    """Exactly one handler, on root, and named loggers keep none of their own."""
    proc = _run_child()
    assert proc.returncode == 0, proc.stderr

    assert "ROOT_HANDLERS=1" in proc.stderr
    assert "FIRST_OWN_HANDLERS=0" in proc.stderr
    assert "SECOND_OWN_HANDLERS=0" in proc.stderr


def test_records_from_an_unrelated_logger_are_emitted() -> None:
    """A logger created after the first one must still reach the handler."""
    proc = _run_child()
    assert proc.returncode == 0, proc.stderr

    assert "[fungus.game_launcher] INFO info from second" in proc.stderr
    assert "[fungus.game_launcher] WARNING warning from second" in proc.stderr
    assert "[fungus.constants] INFO info from first" in proc.stderr


def test_records_are_not_duplicated() -> None:
    """One handler means one line per record — no double printing."""
    proc = _run_child()
    assert proc.returncode == 0, proc.stderr

    assert proc.stderr.count("info from second") == 1
    assert proc.stderr.count("warning from second") == 1
