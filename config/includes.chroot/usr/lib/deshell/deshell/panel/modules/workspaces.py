"""Workspace switcher: one pill per virtual desktop, active one accented."""

from __future__ import annotations

import logging

import gi

gi.require_version("Wnck", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Wnck  # noqa: E402

log = logging.getLogger(__name__)

SIGNALS = (
    "active-workspace-changed",
    "workspace-created",
    "workspace-destroyed",
    "workspace-name-changed",
)


class Workspaces(Gtk.Box):
    def __init__(self, panel) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        self.set_valign(Gtk.Align.CENTER)
        self._idle: int | None = None

        self.screen = Wnck.Screen.get_default()
        self.screen.force_update()

        for name in SIGNALS:
            try:
                self.screen.connect(name, self._schedule)
            except TypeError:
                log.warning("Wnck screen has no %s signal", name)

        self._schedule()

    def _schedule(self, *_args) -> None:
        if self._idle is None:
            self._idle = GLib.idle_add(self._rebuild)

    def _rebuild(self) -> bool:
        self._idle = None
        for child in self.get_children():
            self.remove(child)

        active = self.screen.get_active_workspace()
        for workspace in self.screen.get_workspaces():
            button = Gtk.Button(label=str(workspace.get_number() + 1))
            button.get_style_context().add_class("panel-button")
            button.get_style_context().add_class("ws-pill")
            if workspace == active:
                button.get_style_context().add_class("active")
            button.set_can_focus(False)
            button.set_tooltip_text(workspace.get_name())
            button.connect(
                "clicked",
                lambda _b, ws=workspace: ws.activate(Gtk.get_current_event_time()),
            )
            self.pack_start(button, False, False, 0)
            button.show()
        return False
