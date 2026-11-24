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
    parser = argparse.ArgumentParser(
        description="Fungus Launcher — a game library manager for Linux/Wine.",
    )
    add_verbose_flag(parser)
    args = parser.parse_args()
    apply_verbosity(args)

    from fungus.app import FungusApp

    app = FungusApp()
    app.run(sys.argv)


if __name__ == "__main__":
    main()
