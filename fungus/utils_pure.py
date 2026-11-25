#!/usr/bin/python3

"""Pure utility functions — no GTK/GI dependencies.

These can be imported and tested in isolation.
"""

import os
import re
import shlex
from pathlib import Path

from fungus.logger import get_logger

log = get_logger(__name__)


def format_title(title):
    """Normalize a title into a slug-like identifier.

    Lowercases, strips, removes non-alphanumeric characters (except spaces),
    and collapses whitespace to single hyphens.
    """
    title = title.strip().lower()
    title = re.sub(r"[^a-z0-9 ]+", "", title)
    return re.sub(r"\s+", "-", title)


def is_valid_prefix_path(path: str, prefixes_dir: str | None = None) -> bool:
    """Check whether *path* lies within the configured prefixes directory.

    Returns ``True`` only if the resolved path is the prefixes directory
    itself or a descendant of it.

    Parameters
    ----------
    path : str
        The path to check.
    prefixes_dir : str, optional
        The prefixes directory to check against.  Defaults to the value
        from ``fungus.constants``.
    """
    if prefixes_dir is None:
        from fungus.constants import prefixes_dir as _pd
        prefixes_dir = _pd

    expanded = os.path.expanduser(path)
    resolved = os.path.realpath(expanded)
    safe_root = os.path.realpath(prefixes_dir)

    return resolved == safe_root or resolved.startswith(safe_root + os.sep)


def is_safe_prefix_path(
    path: str,
    user_data: str | None = None,
    user_config: str | None = None,
) -> bool:
    """Check whether *path* is a safe target for recursive deletion.

    Returns ``True`` only if the resolved path lies within the fungus
    user-data or user-config directories (``~/.local/share/fungus-launcher``
    or ``~/.config/fungus-launcher``), or is one of those directories
    itself.

    Parameters
    ----------
    path : str
        The path to check.
    user_data : str, optional
        The user-data directory.  Defaults to ``PathManager.user_data()``.
    user_config : str, optional
        The user-config directory.  Defaults to ``PathManager.user_config()``.
    """
    if user_data is None:
        from fungus.path_manager import PathManager
        user_data = PathManager.user_data()
    if user_config is None:
        from fungus.path_manager import PathManager
        user_config = PathManager.user_config()

    expanded = os.path.expanduser(path)
    resolved = os.path.realpath(expanded)

    safe_roots = [
        os.path.realpath(user_data),
        os.path.realpath(user_config),
    ]

    for root in safe_roots:
        if resolved == root or resolved.startswith(root + os.sep):
            return True

    return False


def has_proton_installed() -> bool:
    """Check whether any proton/compatibility tool directories exist on disk."""
    from fungus.constants import COMPAT_TOOLS_SUBPATH, share_dir

    compat_path = Path(share_dir) / COMPAT_TOOLS_SUBPATH
    if not compat_path.exists():
        return False

    for entry in compat_path.iterdir():
        if entry.is_dir() and entry.name not in ("LegacyRuntime",):
            return True
    return False


def is_executable_in_whitelist(exec_path: str, game_dirs: list[str]) -> bool:
    """Check whether *exec_path* resides inside one of the whitelisted directories.

    The executable directory (or the file itself) must be a prefix of, or equal
    to, at least one whitelisted directory.

    Returns ``True`` if *game_dirs* is empty (no whitelist configured) or if the
    executable path falls within a whitelisted directory.
    """
    if not game_dirs:
        return True  # no whitelist configured — allow everything

    exec_dir = os.path.realpath(os.path.dirname(os.path.abspath(exec_path)))

    for whitelisted in game_dirs:
        wl_real = os.path.realpath(whitelisted)
        match_exact = exec_dir == wl_real
        match_prefix = exec_dir.startswith(wl_real + os.sep)
        if match_exact or match_prefix:
            return True

    return False


# ``NAME=value`` — the shape of a shell environment assignment.  Only tokens in
# front of the command name have this meaning; that is what ``sh`` does, and it
# is why the scan below stops at the first token that does not match.
_ENV_ASSIGNMENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


def split_launch_arguments(raw: str) -> tuple[dict[str, str], list[str]]:
    """Split a *Launch Arguments* string into env assignments and a wrapper argv.

    ``Game.launch_arguments`` describes how to run the launcher; it is not what
    the game sees — ``Game.game_arguments`` is that, and it is already appended
    after the executable.  Upstream wrote this field verbatim into a shell
    command line in front of ``umu-run``, so it holds the two things a shell
    prefix can hold (CLEANUP.md 6.2):

    - ``NAME=value`` assignments, e.g. ``PROTON_USE_WINED3D=1``;
    - a wrapper command and its own options, e.g. ``gamescope -W 2560 -H 1440``,
      ``mangohud``, ``gamemoderun``.

    This fork spawns through an argv list with no shell in between, so the two
    halves have to be separated before the command is built.  Returns
    ``(env, wrapper_argv)``.  Only leading assignments become *env* — the first
    token that is not ``NAME=value`` starts the wrapper, and everything from
    there on is argv, exactly as in a shell.

    An empty string gives ``({}, [])``.  Unbalanced quotes are logged and give
    ``({}, [])`` too: a malformed field must not abort a launch.
    """
    raw = (raw or "").strip()
    if not raw:
        return {}, []

    try:
        tokens = shlex.split(raw)
    except ValueError as exc:
        log.warning("Ignoring launch arguments %r: %s", raw, exc)
        return {}, []

    env: dict[str, str] = {}
    index = 0
    while index < len(tokens) and _ENV_ASSIGNMENT_RE.match(tokens[index]):
        key, value = tokens[index].split("=", 1)
        env[key] = value
        index += 1

    return env, tokens[index:]
