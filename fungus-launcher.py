#!/usr/bin/python3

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

from fungus.app import FungusApp

def main():
    app = FungusApp()
    app.run(sys.argv)

if __name__ == "__main__":
    main()
