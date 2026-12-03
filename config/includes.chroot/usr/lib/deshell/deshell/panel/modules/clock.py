"""A clock that ticks once a second."""

from __future__ import annotations

import datetime

from gi.repository import GLib, Gtk

FORMAT = "%a %d %b  %H:%M"


class Clock(Gtk.Label):
    def __init__(self, panel) -> None:
        super().__init__()
        self.set_name("clock")
        self.set_valign(Gtk.Align.CENTER)
        self._tick()
        GLib.timeout_add_seconds(1, self._tick)

    def _tick(self) -> bool:
        self.set_text(datetime.datetime.now().strftime(FORMAT))
        return True
