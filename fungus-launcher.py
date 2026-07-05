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
    parser = argparse.ArgumentParser(
        description="Fungus Launcher — a game library manager for Linux/Wine.",
    )
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Enable debug logging output")
    args = parser.parse_args()

    if args.verbose:
        set_level(logging.DEBUG)
    else:
        set_level(logging.INFO)

    from fungus.app import FungusApp

    app = FungusApp()
    app.run(sys.argv)


if __name__ == "__main__":
    main()
