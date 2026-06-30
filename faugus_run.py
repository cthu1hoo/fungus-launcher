#!/usr/bin/python3

import os
import sys

# only for custom builds, use system paths for RPM packages
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
dev_site_packages = os.path.join(base_dir, "lib", "python3.*", "site-packages")
if os.path.exists(dev_site_packages):
    sys.path.insert(0, dev_site_packages)

from faugus.run_manager import main

if __name__ == "__main__":
    main()
