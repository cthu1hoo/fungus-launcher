"""Desktop shortcut and icon helpers for Fungus Launcher.

Provides functions to create and remove ``.desktop`` entries,
check whether a shortcut already exists, and prepare shortcut
icon previews (GTK-dependent).
"""

from __future__ import annotations

import os
import shutil
from typing import TYPE_CHECKING

from gi.repository import GdkPixbuf, Gtk  # type: ignore

from fungus.constants import (
    app_dir,
    desktop_dir,
    fungus_png,
    fungus_run,
    icons_dir,
)
from fungus.utils_pure import format_title

if TYPE_CHECKING:
    from fungus.game_model import Game


# ── .desktop shortcut management ──────────────────────────────────────────


def create_shortcut(
    game: Game,
    shortcut_state: bool,
    shortcut: str,
    icon_temp: str,
    icon_final: str,
) -> None:
    """Create or remove a ``.desktop`` shortcut for *game*.

    Parameters
    ----------
    game : Game
        The game entry.
    shortcut_state : bool
        If ``True`` a shortcut is created; if ``False`` it is removed.
    shortcut : str
        Either ``"desktop"``, ``"appmenu"``, or ``"both"``.
    icon_temp : str
        Temporary icon path (copied/renamed to *icon_final*).
    icon_final : str
        Final icon path on disk.
    """
    applications_shortcut_path = f"{app_dir}/{game.gameid}.desktop"
    desktop_shortcut_path = f"{desktop_dir}/{game.gameid}.desktop"

    if not shortcut_state:
        remove_shortcut(game, shortcut)
        # Move icon even when no shortcut is created
        if os.path.isfile(os.path.expanduser(icon_temp)):
            os.rename(os.path.expanduser(icon_temp), icon_final)
        return

    # Move icon to final location
    if os.path.isfile(os.path.expanduser(icon_temp)):
        os.rename(os.path.expanduser(icon_temp), icon_final)

    new_icon_path = f"{icons_dir}/{game.gameid}.ico"
    if not os.path.exists(new_icon_path):
        new_icon_path = fungus_png

    game_directory = os.path.dirname(game.path)

    desktop_file_content = (
        f'[Desktop Entry]\n'
        f'Name={game.title}\n'
        f'Exec={fungus_run} --game {game.gameid}\n'
        f'Icon={new_icon_path}\n'
        f'Type=Application\n'
        f'Categories=Game;\n'
        f'Path={game_directory}\n'
    )

    if not os.path.exists(app_dir):
        os.makedirs(app_dir)
    if not os.path.exists(desktop_dir):
        os.makedirs(desktop_dir)

    if shortcut == "appmenu":
        with open(applications_shortcut_path, "w") as fh:
            fh.write(desktop_file_content)
        os.chmod(applications_shortcut_path, 0o755)

    if shortcut == "desktop":
        with open(desktop_shortcut_path, "w") as fh:
            fh.write(desktop_file_content)
        os.chmod(desktop_shortcut_path, 0o755)


def remove_shortcut(game: Game, shortcut: str) -> None:
    """Delete the ``.desktop`` shortcut for *game*.

    Parameters
    ----------
    game : Game
        The game entry.
    shortcut : str
        Either ``"desktop"``, ``"appmenu"``, or ``"both"``.
    """
    applications_shortcut_path = f"{app_dir}/{game.gameid}.desktop"
    desktop_shortcut_path = f"{desktop_dir}/{game.gameid}.desktop"

    if shortcut in ("appmenu", "both"):
        if os.path.exists(applications_shortcut_path):
            os.remove(applications_shortcut_path)
    if shortcut in ("desktop", "both"):
        if os.path.exists(desktop_shortcut_path):
            os.remove(desktop_shortcut_path)


def shortcut_exists(game: Game, shortcut: str) -> bool:
    """Return ``True`` if a ``.desktop`` shortcut for *game* exists.

    Parameters
    ----------
    game : Game
        The game entry.
    shortcut : str
        Either ``"desktop"``, ``"appmenu"``, or ``"both"``.
    """
    applications_shortcut_path = f"{app_dir}/{game.gameid}.desktop"
    desktop_shortcut_path = f"{desktop_dir}/{game.gameid}.desktop"

    if shortcut == "appmenu":
        return os.path.exists(applications_shortcut_path)
    if shortcut == "desktop":
        return os.path.exists(desktop_shortcut_path)
    # "both" — exists if either exists
    return os.path.exists(applications_shortcut_path) or os.path.exists(
        desktop_shortcut_path
    )


# ── Pure utility ──────────────────────────────────────────────────────────


def find_largest_resolution(directory: str) -> str | None:
    """Find the image file with the largest pixel area in *directory*.

    Parameters
    ----------
    directory : str
        Directory to search.

    Returns
    -------
    str or None
        Path to the largest image file, or ``None`` if none found.
    """
    from PIL import Image

    largest_image: str | None = None
    largest_resolution = (0, 0)  # (width, height)

    valid_extensions = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff"}

    for file_name in os.listdir(directory):
        file_path = os.path.join(directory, file_name)
        if not os.path.isfile(file_path):
            continue
        if os.path.splitext(file_name)[1].lower() not in valid_extensions:
            continue
        try:
            with Image.open(file_path) as img:
                width, height = img.size
                if width * height > largest_resolution[0] * largest_resolution[1]:
                    largest_resolution = (width, height)
                    largest_image = file_path
        except OSError:
            pass

    return largest_image


# ── GTK-dependent icon helpers ────────────────────────────────────────────


def make_scaled_image(path: str, size: int = 50) -> Gtk.Image:
    """Return a ``Gtk.Image`` showing *path* scaled to *size* x *size*.

    The widget is built from the file and then handed the scaled pixbuf:
    ``new_from_file`` on its own would draw the icon at its native size.
    """
    pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
    scaled_pixbuf = pixbuf.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)

    image = Gtk.Image.new_from_file(path)
    image.set_from_pixbuf(scaled_pixbuf)
    return image


def set_image_shortcut_icon(
    title: str,
    icons_path: str,
    icon_temp: str,
) -> Gtk.Image:
    """Prepare a scaled icon image for use in a dialog widget.

    Copies the stored icon for *title* into *icon_temp* (falling back
    to the default *fungus_png* if no icon exists), then creates and
    returns a scaled ``Gtk.Image`` widget.

    Parameters
    ----------
    title : str
        Game title (used to locate the stored icon).
    icons_path : str
        Directory where game icons are stored.
    icon_temp : str
        Path to write the temporary icon file.

    Returns
    -------
    Gtk.Image
        A scaled (50x50) image widget.
    """
    title_formatted = format_title(title)
    icon_path = os.path.join(icons_path, f"{title_formatted}.ico")

    if os.path.exists(icon_path):
        shutil.copyfile(icon_path, icon_temp)
    if not os.path.exists(icon_path):
        icon_temp = fungus_png

    return make_scaled_image(icon_temp)


def set_default_icon(icon_temp: str) -> Gtk.Image:
    """Set the default launcher icon as a scaled preview widget.

    Parameters
    ----------
    icon_temp : str
        Path to write the temporary icon file.

    Returns
    -------
    Gtk.Image
        A scaled (50x50) image widget.
    """
    shutil.copyfile(fungus_png, icon_temp)

    return make_scaled_image(icon_temp)
