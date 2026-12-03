"""Popup surface for panel controls.

``Gtk.Popover`` is not usable in a panel: GTK3 renders popovers as child
windows of their toplevel, so inside a 34px dock every popover is clipped to
the bar. A ``POPUP`` toplevel with the ``POPUP_MENU`` hint is an
override-redirect window that can extend below the panel.

The popup takes an input grab while open, so a click anywhere outside it
dismisses it and Escape always works.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

log = logging.getLogger(__name__)

MARGIN = 8


class PanelPopup(Gtk.Window):
    def __init__(self, anchor: Gtk.Widget, name: str) -> None:
        super().__init__(type=Gtk.WindowType.POPUP)
        self.anchor = anchor
        self.set_name(name)
        self.set_type_hint(Gdk.WindowTypeHint.POPUP_MENU)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_accept_focus(True)
        self.set_focus_on_map(True)

        # An RGBA visual lets the rounded card keep transparent corners.
        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        self._visible = False
        self._grabbed = False
        self._tooltip_hidden = False
        self.connect("key-press-event", self._on_key)
        self.connect("button-press-event", self._on_button)
        self.connect("grab-broken-event", self._on_grab_broken)
        self.connect("delete-event", self._on_delete)

    # -- content -------------------------------------------------------

    def set_card(self, card: Gtk.Widget) -> None:
        self.add(card)

    # -- lifecycle -----------------------------------------------------

    @property
    def is_open(self) -> bool:
        return self._visible

    def toggle(self) -> None:
        if self._visible:
            self.popdown()
        else:
            self.popup()

    def popup(self) -> None:
        if self._visible:
            return
        # Realise (without mapping) so the preferred size is known before the
        # window appears; otherwise it flashes at its default position.
        self.realize()
        self._place()
        self.show_all()
        self._visible = True
        self._hide_anchor_tooltip()
        window = self.get_window()
        if window is not None:
            ok, x, y = window.get_origin()
            log.debug(
                "popup %s shown at %s,%s size %sx%s",
                self.get_name(),
                x,
                y,
                window.get_width(),
                window.get_height(),
            )

        seat = Gdk.Display.get_default().get_default_seat()
        # owner_events=True: clicks over the popup's children go to their own
        # input windows (buttons and the scale work), while clicks elsewhere
        # are redirected to us by the GTK grab above.
        status = seat.grab(
            self.get_window(), Gdk.SeatCapabilities.ALL, True, None, None, None
        )
        self._grabbed = status == Gdk.GrabStatus.SUCCESS
        if self._grabbed:
            # Gtk's own grab makes it route events to widgets inside the
            # popup; the seat grab only captures events from the X server.
            self.grab_add()
        log.debug("popup %s grab %s", self.get_name(), status)
        if not self._grabbed:
            log.warning("could not grab input for %s", self.get_name())

    def popdown(self) -> None:
        if not self._visible:
            return
        log.debug("popup %s hiding", self.get_name())
        self._visible = False
        if self._grabbed:
            self.grab_remove()
            seat = Gdk.Display.get_default().get_default_seat()
            seat.ungrab()
            self._grabbed = False
        self.hide()
        self._restore_anchor_tooltip()

    # -- tooltip -------------------------------------------------------

    def _hide_anchor_tooltip(self) -> None:
        # The anchor's tooltip is shown just below the panel, exactly where
        # the popup appears, so suppress it while the popup is open.
        if self.anchor.get_has_tooltip():
            self.anchor.set_has_tooltip(False)
            self._tooltip_hidden = True

    def _restore_anchor_tooltip(self) -> None:
        if getattr(self, "_tooltip_hidden", False):
            self.anchor.set_has_tooltip(True)
            self._tooltip_hidden = False

    # -- placement -----------------------------------------------------

    def _place(self) -> None:
        anchor = self.anchor
        toplevel = anchor.get_toplevel()
        ax, ay = anchor.translate_coordinates(toplevel, 0, 0)
        # get_position() is the client area in root coordinates; the GdkWindow
        # origin would include the WM frame (titlebar) and shift the popup up.
        wx, wy = toplevel.get_position()

        x = wx + ax
        y = wy + ay + anchor.get_allocated_height()

        _, natural = self.get_preferred_size()
        width, height = natural.width, natural.height
        child = self.get_child()
        if child is not None:
            _, child_size = child.get_preferred_size()
            if child_size.width > width:
                width = child_size.width
            if child_size.height > height:
                height = child_size.height
        if width <= 1 or height <= 1:
            log.warning(
                "popup %s has no size (%sx%s)", self.get_name(), width, height
            )
            return
        log.debug(
            "place %s: anchor %s,%s h=%s toplevel %s,%s -> %s,%s size %sx%s",
            self.get_name(),
            ax,
            ay,
            anchor.get_allocated_height(),
            wx,
            wy,
            x,
            y,
            width,
            height,
        )
        self.resize(width, height)

        display = anchor.get_display()
        monitor = display.get_monitor_at_point(x, y)
        geo = monitor.get_geometry()
        x = max(geo.x + MARGIN, min(x, geo.x + geo.width - width - MARGIN))
        if y + height > geo.y + geo.height - MARGIN:
            # No room below: flip above the anchor.
            y = wy + ay - height
        y = max(geo.y + MARGIN, y)
        self.move(x, y)

    # -- events --------------------------------------------------------

    def _on_key(self, _widget, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.popdown()
            return True
        return False

    def _on_button(self, _widget, event) -> bool:
        # Clicks delivered through the grab can carry coordinates relative to
        # the grab window or to the root, so compare in root coordinates.
        window = self.get_window()
        alloc = self.get_allocation()
        inside = False
        if window is not None:
            ok, wx, wy = window.get_origin()
            inside = (
                wx <= event.x_root < wx + alloc.width
                and wy <= event.y_root < wy + alloc.height
            )
        if not inside:
            log.debug(
                "popup %s click outside at %s,%s",
                self.get_name(),
                event.x_root,
                event.y_root,
            )
            self.popdown()
            return True
        return False

    def _on_grab_broken(self, *_args) -> bool:
        self._grabbed = False
        self.popdown()
        return False

    def _on_delete(self, *_args) -> bool:
        self.popdown()
        return True
