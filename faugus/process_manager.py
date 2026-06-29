#!/usr/bin/python3
"""Process management helpers — file I/O for running games state."""

import json
import os


def load_processes_from_file(path):
    """Load the running processes JSON, returning a dict.

    Args:
        path: Path to the running_games JSON file.

    Returns:
        Dict of {title: {"faugus-run": pid}} or empty dict on error.
    """
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f)
        except json.JSONDecodeError:
            return {}
    return {}


def save_process_to_file(title, main_pid, path):
    """Save a single process entry to the running games JSON file.

    Args:
        title: Game title (key in the dict).
        main_pid: PID of the faugus-run process.
        path: Path to the running_games JSON file.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)

    try:
        with open(path) as f:
            processos = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        processos = {}

    processos[title] = {
        "faugus-run": main_pid,
    }

    with open(path, "w") as f:
        json.dump(processos, f, indent=2)


