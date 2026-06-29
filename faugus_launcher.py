#!/usr/bin/python3

import gi
import json
import os
import subprocess
import sys
from pathlib import Path

IS_RPM_BUILD = "@IS_RPM_BUILD@"
PYTHON_SITE_PACKAGES = "@PYTHON_SITE_PACKAGES@"

# only for custom builds, use system paths for RPM packages
if IS_RPM_BUILD == "true":
    pass
else:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dev_site_packages = os.path.join(base_dir, PYTHON_SITE_PACKAGES)
    sys.path.insert(0, dev_site_packages)

from faugus.constants import (
    setup_i18n,
)

_ = setup_i18n()

from faugus.app import FaugusApp

def main():
    app = FaugusApp()
    app.run(sys.argv)

if __name__ == "__main__":
    main()
