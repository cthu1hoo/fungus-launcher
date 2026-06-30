#!/usr/bin/python3

import gettext
import os
import subprocess

from gi.repository import Gtk # type: ignore

_ = gettext.gettext

from faugus.constants import faugus_notification, faugus_png
from faugus.utils import _validate_text


class DuplicateDialog(Gtk.Dialog):
    """Prompt the user to rename a game when creating a duplicate."""

    def __init__(self, parent, title):
        super().__init__(
            title=_("Duplicate %s") % title,
            transient_for=parent,
            modal=True,
        )
        self.set_resizable(False)
        self.set_icon_from_file(faugus_png)

        label_title = Gtk.Label(label=_("Title"))
        label_title.set_halign(Gtk.Align.START)
        self.entry_title = Gtk.Entry()
        self.entry_title.set_tooltip_text(_("Game Title"))
        self.entry_title.connect("changed", _validate_text)

        button_cancel = Gtk.Button(label=_("Cancel"))
        button_cancel.connect(
            "clicked", lambda widget: self.response(Gtk.ResponseType.CANCEL)
        )
        button_cancel.set_size_request(150, -1)

        button_ok = Gtk.Button(label=_("Ok"))
        button_ok.connect("clicked", lambda widget: self.response(Gtk.ResponseType.OK))
        button_ok.set_size_request(150, -1)

        content_area = self.get_content_area()
        content_area.set_border_width(0)
        content_area.set_halign(Gtk.Align.CENTER)
        content_area.set_valign(Gtk.Align.CENTER)
        content_area.set_vexpand(True)
        content_area.set_hexpand(True)

        box_top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box_top.set_margin_start(10)
        box_top.set_margin_end(10)
        box_top.set_margin_top(10)
        box_top.set_margin_bottom(20)

        box_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box_bottom.set_margin_start(10)
        box_bottom.set_margin_end(10)
        box_bottom.set_margin_bottom(10)

        box_top.pack_start(label_title, True, True, 0)
        box_top.pack_start(self.entry_title, True, True, 0)

        box_bottom.pack_start(button_cancel, True, True, 0)
        box_bottom.pack_start(button_ok, True, True, 0)

        content_area.add(box_top)
        content_area.add(box_bottom)

        self.show_all()


class SandboxWarningDialog(Gtk.Dialog):
    """Warn the user that the game executable's directory is not in the sandbox whitelist."""

    def __init__(self, exec_path: str, game_dirs: list[str]):
        super().__init__(
            title=_("Sandbox Warning"),
            modal=True,
        )
        self.set_resizable(False)
        self.set_icon_from_file(faugus_png)
        subprocess.Popen(["canberra-gtk-play", "-i", "dialog-warning"])

        content_area = self.get_content_area()
        content_area.set_border_width(0)
        content_area.set_halign(Gtk.Align.CENTER)
        content_area.set_valign(Gtk.Align.CENTER)
        content_area.set_vexpand(True)
        content_area.set_hexpand(True)

        box_top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box_top.set_margin_start(20)
        box_top.set_margin_end(20)
        box_top.set_margin_top(20)
        box_top.set_margin_bottom(20)

        # Warning icon
        image = Gtk.Image.new_from_icon_name("dialog-warning", Gtk.IconSize.Dialog)
        image.set_halign(Gtk.Align.CENTER)
        box_top.pack_start(image, False, False, 0)

        # Title label
        title_label = Gtk.Label(label=_("Executable directory not in sandbox whitelist"))
        title_label.set_halign(Gtk.Align.CENTER)
        title_label.set_markup(f'<span weight="bold" size="larger">{_("Executable directory not in sandbox whitelist")}</span>')
        box_top.pack_start(title_label, False, False, 0)

        # Detail label with paths
        detail_text = _(
            'The game executable "{exec_path}" is located outside the whitelisted '
            'directories configured for the bubblewrap sandbox.\n\n'
            'Whitelisted directories: {game_dirs}\n\n'
            'The game may fail to launch or may not have access to its '
            'required files.'
        ).format(
            exec_path=exec_path,
            game_dirs=", ".join(game_dirs),
        )
        detail_label = Gtk.Label(label=detail_text)
        detail_label.set_halign(Gtk.Align.CENTER)
        detail_label.set_line_wrap(True)
        detail_label.set_max_width_chars(50)
        box_top.pack_start(detail_label, False, False, 0)

        # Instruction label
        instruction_text = _("Please add the game's directory to Settings → Game Directories.")
        instruction = Gtk.Label(label=instruction_text)
        instruction.set_halign(Gtk.Align.CENTER)
        instruction.set_markup(f'<span style="italic">{instruction_text}</span>')
        box_top.pack_start(instruction, False, False, 0)

        box_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box_bottom.set_margin_start(10)
        box_bottom.set_margin_end(10)
        box_bottom.set_margin_bottom(10)

        button_ok = Gtk.Button(label=_("Ok"))
        button_ok.set_size_request(150, -1)
        button_ok.connect("clicked", lambda w: self.response(Gtk.ResponseType.OK))

        box_bottom.pack_start(button_ok, True, True, 0)

        content_area.add(box_top)
        content_area.add(box_bottom)

        self.show_all()


class ConfirmationDialog(Gtk.Dialog):
    """Ask the user before deleting a game."""

    def __init__(self, parent, title, prefix, runner):
        super().__init__(
            title=_("Delete %s") % title,
            transient_for=parent,
            modal=True,
        )
        self.set_resizable(False)
        self.set_icon_from_file(faugus_png)
        subprocess.Popen(["canberra-gtk-play", "-f", faugus_notification])

        label = Gtk.Label()
        label.set_label(_("Are you sure you want to delete %s?") % title)
        label.set_halign(Gtk.Align.CENTER)

        button_no = Gtk.Button(label=_("No"))
        button_no.set_size_request(150, -1)
        button_no.connect("clicked", lambda x: self.response(Gtk.ResponseType.NO))

        button_yes = Gtk.Button(label=_("Yes"))
        button_yes.set_size_request(150, -1)
        button_yes.connect("clicked", lambda x: self.response(Gtk.ResponseType.YES))

        self.checkbox = Gtk.CheckButton(label=_("Also remove the prefix"))
        self.checkbox.set_halign(Gtk.Align.CENTER)

        content_area = self.get_content_area()
        content_area.set_border_width(0)
        content_area.set_halign(Gtk.Align.CENTER)
        content_area.set_valign(Gtk.Align.CENTER)
        content_area.set_vexpand(True)
        content_area.set_hexpand(True)

        box_top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        box_top.set_margin_start(20)
        box_top.set_margin_end(20)
        box_top.set_margin_top(20)
        box_top.set_margin_bottom(20)

        box_bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box_bottom.set_margin_start(10)
        box_bottom.set_margin_end(10)
        box_bottom.set_margin_bottom(10)

        box_top.pack_start(label, True, True, 0)
        if os.path.basename(prefix) != "default":
            box_top.pack_start(self.checkbox, True, True, 0)

        box_bottom.pack_start(button_no, True, True, 0)
        box_bottom.pack_start(button_yes, True, True, 0)

        content_area.add(box_top)
        content_area.add(box_bottom)

        self.show_all()

    def get_remove_prefix_state(self):
        """Return the state of the 'remove prefix' checkbox."""
        return self.checkbox.get_active()
