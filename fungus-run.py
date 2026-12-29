#!/usr/bin/python3

import argparse
import os
import sys

# Custom builds run from a source tree, so point sys.path at the build's
# site-packages; RPM builds use the system paths.  This cannot move into the
# fungus package: it has to run before fungus can be imported (CLEANUP.md 3.1).
if "@IS_RPM_BUILD@" != "true":
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(base_dir, "@PYTHON_SITE_PACKAGES@"))

from fungus.cli import add_verbose_flag, apply_verbosity


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch a game via Fungus.")
    add_verbose_flag(parser)
    parser.add_argument("--game")
    parser.add_argument("--cmd", help="Override the game executable path")
    parser.add_argument("--igpu", action="store_true",
                        help="Force integrated GPU")
    parser.add_argument("--network", action="store_true",
                        help="Allow network access (skip --unshare-net)")
    parser.add_argument("--terminal", action="store_true",
                        help="Open a terminal inside the game sandbox "
                             "instead of launching the game")
    args = parser.parse_args()
    apply_verbosity(args)

    from fungus.game_launcher import load_game
    from fungus.run_manager import handle_command

    if not args.game:
        parser.error("no game provided. Use --game <gameid>.")

    game = load_game(args.game)
    if not game:
        parser.error(f'game "{args.game}" not found in games.json.')

    handle_command(game, cmd_override=args.cmd, igpu=args.igpu,
                   network=args.network, terminal=args.terminal)


if __name__ == "__main__":
    main()
