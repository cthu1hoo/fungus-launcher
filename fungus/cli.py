#!/usr/bin/python3
"""Shared command-line plumbing for the three entry points (CLEANUP.md 3.1).

``-v`` / ``--verbose`` means the same thing in every entry point, and all three
map it onto the same ``set_level()`` call.
"""

import argparse
import logging

from fungus.logger import set_level


def add_verbose_flag(parser: argparse.ArgumentParser) -> None:
    """Add the ``-v`` / ``--verbose`` flag used by every entry point."""
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging output",
    )


def apply_verbosity(args: argparse.Namespace) -> None:
    """Set the log level from a parsed ``--verbose`` flag."""
    set_level(logging.DEBUG if args.verbose else logging.INFO)
