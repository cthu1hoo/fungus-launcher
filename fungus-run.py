#!/usr/bin/python3

import argparse
import os
import sys

IS_RPM_BUILD = "@IS_RPM_BUILD@"
PYTHON_SITE_PACKAGES = "@PYTHON_SITE_PACKAGES@"

# only for custom builds, use system paths for RPM packages
if IS_RPM_BUILD == "true":
    pass
else:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dev_site_packages = os.path.join(base_dir, PYTHON_SITE_PACKAGES)
    sys.path.insert(0, dev_site_packages)

from fungus.logger import set_level
import logging


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch a game via Fungus.")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Enable debug logging output")
    parser.add_argument("--game")
    parser.add_argument("--cmd", help="Override the game executable path")
    parser.add_argument("--igpu", action="store_true",
                        help="Force integrated GPU")
    args = parser.parse_args()

    if args.verbose:
        set_level(logging.DEBUG)
    else:
        set_level(logging.INFO)

    from fungus.game_launcher import load_game
    from fungus.run_manager import handle_command

    if not args.game:
        parser.error("no game provided. Use --game <gameid>.")

    game = load_game(args.game)
    if not game:
        parser.error(f'game "{args.game}" not found in games.json.')

    handle_command(game, cmd_override=args.cmd, igpu=args.igpu)


if __name__ == "__main__":
    main()
