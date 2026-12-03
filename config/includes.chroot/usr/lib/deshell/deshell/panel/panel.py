"""The panel: a dock window that reserves screen space via EWMH struts.

Layout is three boxes -- left, centre, right -- filled from the config's
module lists. The centre box uses Gtk.Box.set_center_widget so it stays
centred no matter how wide the side boxes get.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..config import PanelConfig  # noqa: E402
from .modules import build as build_module  # noqa: E402

log = logging.getLogger(__name__)


class Panel(Gtk.Window):
    def __init__(self, cfg: PanelConfig, x11) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.cfg = cfg
        self.x11 = x11
        self._strut_idle: int | None = None
        self._last_alloc: tuple[int, int] | None = None
        self._geometry = None
        self._modules: list[Gtk.Widget] = []
        # Set by the shell once the launcher surface exists.
        self.on_launcher = None

        self.set_name("panel")
        self.set_title("deshell panel")
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_keep_above(True)
        # Deliberately *not* app-paintable: GtkWindow then draws the CSS
        # background itself, alpha included, which is what gives us a
        # translucent bar. App-paintable would skip that drawing entirely.

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        if cfg.position == "bottom":
            self.get_style_context().add_class("bottom")

        self._build_ui()
        self._place()

        self.connect("map-event", self._on_map)
        self.connect("size-allocate", self._on_size_allocate)
        self.stick()

    # -- construction --------------------------------------------------

    def _build_ui(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        outer.set_margin_start(8)
        outer.set_margin_end(8)
        self.add(outer)

        self._left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._center = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._right = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)

        outer.pack_start(self._left, False, False, 0)
        outer.pack_end(self._right, False, False, 0)
        outer.set_center_widget(self._center)

        self._populate()

    def _populate(self) -> None:
        sections = (
            (self._left, self.cfg.left),
            (self._center, self.cfg.center),
            (self._right, self.cfg.right),
        )
        for box, names in sections:
            for name in names:
                widget = build_module(name, self)
                if widget is None:
                    continue
                widget.get_style_context().add_class("panel-module")
                box.pack_start(widget, False, False, 0)
                self._modules.append(widget)

    def shutdown(self) -> None:
        """Give modules with background resources a chance to clean up."""
        for widget in self._modules:
            stop = getattr(widget, "shutdown", None)
            if stop is not None:
                try:
                    stop()
                except Exception:
                    log.exception("module shutdown failed")

    def _place(self) -> None:
        screen = self.get_screen()
        geo = screen.get_monitor_geometry(0)
        self._geometry = geo
        height = max(20, int(self.cfg.height))
        margin = int(self.cfg.margin)
        if self.cfg.position == "bottom":
            y = geo.y + geo.height - height - margin
        else:
            y = geo.y + margin
        x = geo.x + margin
        width = max(1, geo.width - 2 * margin)
        self.set_default_size(width, height)
        self.move(x, y)

    # -- actions -------------------------------------------------------

    def toggle_launcher(self) -> None:
        if self.on_launcher is not None:
            self.on_launcher()

    # -- struts --------------------------------------------------------

    def _on_map(self, *_args) -> bool:
        self._schedule_strut()
        return False

    def _on_size_allocate(self, _widget, alloc) -> None:
        current = (alloc.width, alloc.height)
        if current != self._last_alloc:
            self._last_alloc = current
            self._schedule_strut()

    def _schedule_strut(self) -> None:
        if self._strut_idle is None:
            self._strut_idle = GLib.idle_add(self._apply_strut)

    def _apply_strut(self) -> bool:
        self._strut_idle = None
        window = self.get_window()
        if window is None or self._geometry is None:
            return False

        xid = window.get_xid()
        geo = self._geometry
        thickness = self.get_allocation().height + int(self.cfg.margin)

        try:
            if self.cfg.position == "bottom":
                self.x11.set_strut_partial(
                    xid,
                    bottom=thickness,
                    bottom_start_x=geo.x,
                    bottom_end_x=geo.x + geo.width - 1,
                )
            else:
                self.x11.set_strut_partial(
                    xid,
                    top=thickness,
                    top_start_x=geo.x,
                    top_end_x=geo.x + geo.width - 1,
                )
        except Exception:
            log.exception("could not apply panel struts")
            return False

        log.debug(
            "strut applied: %s %dpx on %dx%d",
            self.cfg.position,
            thickness,
            geo.width,
            geo.height,
        )
        return False
