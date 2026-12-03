"""XEmbed system tray module.

Each docked client gets its own ``Gtk.Socket``; ``Gtk.Socket`` is a
single-window embedder, so one socket per icon is the simplest way to host
several clients. The module hides itself while no client is docked.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ...tray import TrayManager  # noqa: E402

log = logging.getLogger(__name__)

ICON_SIZE = 24


class Tray(Gtk.Box):
    def __init__(self, panel) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.panel = panel
        self.set_name("tray")
        # The panel calls show_all() on every module; keep an empty tray out
        # of the layout until an icon actually docks.
        self.set_no_show_all(True)
        self._sockets: dict[int, Gtk.Socket] = {}
        self._manager = TrayManager()
        self._manager.on_dock = self._dock
        self._manager.on_release = self._release_all
        self._started = False
        # The manager needs the panel's visual, which only exists once the
        # panel window is realised.
        self.panel.connect("realize", self._on_panel_realize)
        if self.panel.get_realized():
            GLib.idle_add(self._on_panel_realize, None)

    def _on_panel_realize(self, *_args) -> bool:
        if self._started:
            return False
        self._started = True
        window = self.panel.get_window()
        xid = window.get_xid() if window is not None else 0
        screen = self.get_screen()
        self._manager.start(
            screen.get_number() if screen is not None else 0, manager_xid=xid
        )
        return False

    # -- docking -------------------------------------------------------

    def _dock(self, xid: int) -> bool:
        if xid in self._sockets:
            return False
        socket = Gtk.Socket()
        socket.set_size_request(ICON_SIZE, ICON_SIZE)
        socket.connect("plug-removed", self._on_plug_removed, xid)
        self.pack_start(socket, False, False, 0)
        socket.show_all()
        try:
            socket.add_id(xid)
        except GLib.Error as exc:
            log.warning("tray: cannot embed window %#x: %s", xid, exc.message)
            socket.destroy()
            return False
        self._sockets[xid] = socket
        self._update_visibility()
        log.debug("tray: embedded window %#x", xid)
        return False

    def _on_plug_removed(self, socket: Gtk.Socket, xid: int) -> bool:
        log.debug("tray: window %#x removed", xid)
        self._sockets.pop(xid, None)
        socket.destroy()
        self._update_visibility()
        return False

    def _release_all(self) -> None:
        log.info("tray: another manager took the selection")
        for socket in self._sockets.values():
            socket.destroy()
        self._sockets.clear()
        self._update_visibility()

    def _update_visibility(self) -> None:
        if self._sockets:
            # show_all() honours no_show_all on the widget itself, so clear it
            # before revealing the tray with its sockets.
            self.set_no_show_all(False)
            self.show_all()
        else:
            self.set_no_show_all(True)
            self.hide()

    # -- lifecycle -----------------------------------------------------

    def shutdown(self) -> None:
        self._manager.stop()
