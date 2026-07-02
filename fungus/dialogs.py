#!/usr/bin/python3

import subprocess

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk # type: ignore

from fungus.constants import fungus_png


def show_warning_dialog(
    parent: Gtk.Window,
    title: str,
    secondary: str | None = None,
    confirm: bool = False,
) -> bool | None:
    """Show a modal warning/confirmation dialog.

    Parameters
    ----------
    parent : Gtk.Window
        Transient parent window.
    title : str
            Primary message text.
    secondary : str, optional
            Secondary message text (shown below *title*). Ignored when
            *confirm* is ``True``.
    confirm : bool
            When ``True`` the dialog shows *Yes* / *No* buttons and
            returns ``True`` if the user clicked *Yes*, ``False`` if
            *No*, and ``None`` on window-close.
            When ``False`` (default) the dialog shows an *Ok* button
            and returns ``None``.

    Returns
    -------
    bool or None
    """
    if confirm:
        message_type = Gtk.MessageType.QUESTION
        buttons_type = Gtk.ButtonsType.YES_NO
    else:
        message_type = Gtk.MessageType.WARNING
        buttons_type = Gtk.ButtonsType.OK

    dialog = Gtk.MessageDialog(
        parent=parent,
        flags=Gtk.DialogFlags.MODAL,
        message_type=message_type,
        buttons=buttons_type,
        text=title,
    )

    if secondary and not confirm:
        dialog.format_secondary_text(secondary)

    dialog.set_resizable(False)
    dialog.set_icon_from_file(fungus_png)

    response = dialog.run()
    dialog.destroy()

    if confirm:
        return response == Gtk.ResponseType.YES
    return None


class SandboxWarningDialog(Gtk.MessageDialog):
    """Warn the user that the game executable's directory is not in the sandbox whitelist."""

    def __init__(self, exec_path: str, game_dirs: list[str]):
        secondary = (
            'The executable "{exec_path}" is outside the sandbox whitelist. '
            'The game may fail to launch or may not access its required files.\n\n'
            'Whitelisted directories: {game_dirs}\n\n'
            'Please add the game directory to Settings → Game Directories.'
        ).format(
            exec_path=exec_path,
            game_dirs=", ".join(game_dirs),
        )
        super().__init__(
            parent=None,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text="Executable directory not in sandbox whitelist",
        )
        self.format_secondary_text(secondary)
        self.set_resizable(False)
        self.set_icon_from_file(fungus_png)
        subprocess.Popen(["canberra-gtk-play", "-i", "dialog-warning"])
        self.run()
        self.destroy()


class GameDirectoriesNotConfiguredDialog(Gtk.MessageDialog):
    """Warn the user that game-directories is empty and offer to open Settings."""

    def __init__(self, parent: Gtk.Window):
        secondary = (
            "The game-directories setting is currently empty. "
            "Without at least one directory configured, the sandboxed "
            "game environment will have no access to your game files.\n\n"
            "Please add at least one game directory in Settings before launching."
        )
        super().__init__(
            parent=parent,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Game Directories Not Configured",
        )
        self.format_secondary_text(secondary)
        self.set_resizable(False)
        self.set_icon_from_file(fungus_png)

        self.add_button("Open Settings", Gtk.ResponseType.YES)
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.set_default_response(Gtk.ResponseType.YES)

        self.result = self.run()
        self.destroy()


class SteamRuntimeWarningDialog(Gtk.MessageDialog):
    """Warn the user that the UMU Steam Runtime is not available."""

    def __init__(self):
        super().__init__(
            parent=None,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK,
            text="Steam Runtime not available",
        )
        self.format_secondary_text(
            "The UMU Steam Runtime directory was not found. "
            "Games using UMU-Launcher will not be able to run.\n\n"
            "Please open Settings → UMU-Launcher and update the runtime."
        )
        self.set_resizable(False)
        self.set_icon_from_file(fungus_png)
        subprocess.Popen(["canberra-gtk-play", "-i", "dialog-warning"])
        self.run()
        self.destroy()


