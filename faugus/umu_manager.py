#!/usr/bin/python3
"""UMU-Launcher (umu-run) installation and update management.

Provides functions to query the latest version from GitHub, check the
locally installed version, and download/install the binary.
"""

import os

import requests

UMU_URL_TEMPLATE = (
    "https://github.com/Open-Wine-Components/umu-launcher/releases/download/{}/umu-run"
)
UMU_VERSION_API = "https://api.github.com/repos/Open-Wine-Components/umu-launcher/releases"

xdg_data_home = os.getenv("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
UMU_INSTALL_DIR = os.path.join(xdg_data_home, "faugus-launcher")
UMU_VERSION_FILE = os.path.join(UMU_INSTALL_DIR, "version.txt")
UMU_BIN_PATH = os.path.join(UMU_INSTALL_DIR, "umu-run")


def get_latest_umu_version() -> str | None:
    """Query the GitHub releases API for the latest UMU-Launcher tag.

    Returns the tag string (e.g. ``"1.21.4"``) or ``None`` on failure.
    """
    try:
        r = requests.get(UMU_VERSION_API, timeout=5)
        if r.status_code == 200:
            releases = r.json()
            if releases:
                return releases[0]["tag_name"]
    except Exception:
        return None


def get_installed_umu_version() -> str | None:
    """Read the version file from the local UMU-Launcher installation.

    Returns the stored version string or ``None`` if not installed.
    """
    if os.path.exists(UMU_VERSION_FILE):
        with open(UMU_VERSION_FILE, encoding="utf-8") as f:
            return f.read().strip()
    return None


def is_umu_installed() -> bool:
    """Check whether the umu-run binary exists and is executable."""
    return os.path.isfile(UMU_BIN_PATH) and os.access(UMU_BIN_PATH, os.X_OK)


def download_umu_run(version: str, progress_callback=None) -> bool:
    """Download and install the UMU-Launcher binary.

    Args:
        version:    The tag to download (e.g. ``"1.21.4"``).
        progress_callback: Optional callable receiving ``percent: int``.

    Returns:
        ``True`` on success, ``False`` on failure.
    """
    try:
        os.makedirs(UMU_INSTALL_DIR, exist_ok=True)
    except OSError:
        return False

    url = UMU_URL_TEMPLATE.format(version)
    try:
        r = requests.get(url, timeout=10, stream=True)
        if r.status_code != 200:
            return False
    except Exception:
        return False

    total = int(r.headers.get("content-length", 0))

    try:
        with open(UMU_BIN_PATH, "wb") as f:
            downloaded = 0
            for chunk in r.iter_content(chunk_size=8192):
                f.write(chunk)
                downloaded += len(chunk)
                if progress_callback and total:
                    progress_callback(int(downloaded / total * 100))

        os.chmod(UMU_BIN_PATH, 0o755)

        with open(UMU_VERSION_FILE, "w", encoding="utf-8") as f:
            f.write(version)

        return True

    except Exception:
        # Clean up partial download on failure
        try:
            os.remove(UMU_BIN_PATH)
        except OSError:
            pass
        return False


def check_and_install_if_needed(progress_callback=None) -> bool:
    """Install the latest UMU-Launcher if it is not already present.

    Args:
        progress_callback: Optional callable receiving ``percent: int``.

    Returns:
        ``True`` if UMU is now available (was already installed or just
        downloaded), ``False`` if the download failed.
    """
    if is_umu_installed():
        return True

    latest = get_latest_umu_version()
    if latest is None:
        return False

    return download_umu_run(latest, progress_callback)
