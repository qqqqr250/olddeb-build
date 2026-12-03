"""Launcher button: the left-most affordance on the panel."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

ICON_NAMES = ("view-app-grid-symbolic", "view-app-grid", "system-run-symbolic")


class LauncherButton(Gtk.Button):
    def __init__(self, panel) -> None:
        super().__init__()
        self.set_name("launcher-button")
        self.get_style_context().add_class("panel-button")
        self.set_can_focus(False)
        self.set_tooltip_text("Applications")

        theme = Gtk.IconTheme.get_default()
        icon_name = next((n for n in ICON_NAMES if theme.has_icon(n)), None)
        if icon_name:
            self.add(Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU))
        else:
            self.add(Gtk.Label(label="Apps"))

        self.connect("clicked", lambda *_: panel.toggle_launcher())
