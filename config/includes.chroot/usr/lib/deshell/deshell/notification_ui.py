"""Toast windows for incoming notifications.

Each toast is its own override-redirect ``POPUP`` window so it can overlap
applications and extend anywhere on screen. They never take focus, so typing
continues in the focused window. Newest toasts sit at the bottom-right and
older ones move up as they arrive.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from .notifications import (  # noqa: E402
    REASON_DISMISSED,
    REASON_EXPIRED,
    Notification,
    load_icon,
)

log = logging.getLogger(__name__)

WIDTH = 380
MARGIN = 14
SPACING = 10


def set_body_text(label: Gtk.Label, text: str) -> None:
    """Render markup when it parses, otherwise show the raw text.

    ``Gtk.Label.set_markup`` only logs a warning on bad markup and leaves the
    label empty, so validity has to be checked first.
    """
    try:
        Pango.parse_markup(text, -1, "_")
    except GLib.Error:
        label.set_text(text)
    else:
        label.set_markup(text)


class Toast(Gtk.Window):
    def __init__(self, stack: "NotificationStack", notification: Notification) -> None:
        super().__init__(type=Gtk.WindowType.POPUP)
        self.stack = stack
        self.notification = notification
        self.set_name("notification-window")
        self.set_title("deshell notification")
        self.get_style_context().add_class("notification-window")
        self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)

        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        self._source = 0
        self._hovered = False
        self.height = 1

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.get_style_context().add_class("notification-card")
        # Non-resizable windows take their child's request as the final size,
        # so the width has to be pinned on the card, not just resize().
        card.set_size_request(WIDTH, -1)
        if notification.urgency >= 2:
            card.get_style_context().add_class("critical")

        # The card is windowless, so clicks on labels would go straight to the
        # toplevel and never reach a handler. An invisible EventBox gives the
        # card an input window while its child buttons keep their own windows.
        surface = Gtk.EventBox()
        surface.set_visible_window(False)
        surface.add(card)
        surface.connect("button-press-event", self._on_card_press)
        surface.connect("enter-notify-event", self._on_enter)
        surface.connect("leave-notify-event", self._on_leave)
        self.add(surface)
        self.card = card

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        icon = load_icon(notification)
        if icon is not None:
            image = Gtk.Image.new_from_pixbuf(icon)
            header.pack_start(image, False, False, 0)

        title = Gtk.Label()
        title.set_text(notification.app_name or "Notification")
        title.get_style_context().add_class("notification-app")
        title.set_xalign(0)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        header.pack_start(title, True, True, 0)

        close = Gtk.Button(label="\u2715")
        close.get_style_context().add_class("notification-close")
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.set_focus_on_click(False)
        close.connect("clicked", lambda *_: self.dismiss(REASON_DISMISSED))
        header.pack_end(close, False, False, 0)
        card.pack_start(header, False, False, 0)

        summary = Gtk.Label()
        summary.set_text(notification.summary)
        summary.get_style_context().add_class("notification-summary")
        summary.set_xalign(0)
        summary.set_line_wrap(True)
        summary.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        summary.set_max_width_chars(46)
        card.pack_start(summary, False, False, 0)

        if notification.body:
            body = Gtk.Label()
            body.get_style_context().add_class("notification-body")
            body.set_xalign(0)
            body.set_line_wrap(True)
            body.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            body.set_max_width_chars(46)
            body.set_lines(4)
            body.set_ellipsize(Pango.EllipsizeMode.END)
            set_body_text(body, notification.body)
            card.pack_start(body, False, False, 0)

        buttons = notification.buttons
        if buttons:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.set_halign(Gtk.Align.END)
            for key, label in buttons[:3]:
                button = Gtk.Button(label=label)
                button.get_style_context().add_class("notification-action")
                button.set_relief(Gtk.ReliefStyle.NONE)
                button.set_focus_on_click(False)
                button.connect("clicked", self._on_action, key)
                row.pack_start(button, False, False, 0)
            card.pack_start(row, False, False, 0)

        self._restart_timer()

    # -- behaviour -----------------------------------------------------

    def _restart_timer(self) -> None:
        self._stop_timer()
        timeout = self.notification.timeout
        if timeout > 0 and not self._hovered:
            self._source = GLib.timeout_add(timeout, self._on_timeout)

    def _stop_timer(self) -> None:
        if self._source:
            GLib.source_remove(self._source)
            self._source = 0

    def _on_timeout(self) -> bool:
        self._source = 0
        self.dismiss(REASON_EXPIRED)
        return False

    def _on_enter(self, *_args) -> bool:
        self._hovered = True
        self._stop_timer()
        return False

    def _on_leave(self, *_args) -> bool:
        self._hovered = False
        self._restart_timer()
        return False

    def _on_card_press(self, _widget, event) -> bool:
        if event.button == 1 and self.notification.default_action is not None:
            self._invoke(self.notification.default_action)
            return True
        return False

    def _on_action(self, _button, key: str) -> None:
        self._invoke(key)

    def _invoke(self, key: str) -> None:
        self._stop_timer()
        self.stack.invoke(self.notification.id, key)

    def dismiss(self, reason: int = REASON_DISMISSED) -> None:
        self._stop_timer()
        self.stack.dismiss(self.notification.id, reason)

    def cancel(self) -> None:
        """Remove the toast without telling the server (used on replace)."""
        self._stop_timer()
        self.destroy()


class NotificationStack:
    """Keeps the visible toasts positioned and bounded in number."""

    def __init__(self, max_visible: int = 3, bottom_offset: int = 0) -> None:
        self.max_visible = max(1, max_visible)
        self.bottom_offset = max(0, bottom_offset)
        self.on_dismiss = None  # Callable[[int, int], None]
        self.on_action = None  # Callable[[int, str], None]
        self._toasts: dict[int, Toast] = {}
        self._order: list[int] = []

    def show(self, notification: Notification) -> None:
        existing = self._toasts.get(notification.id)
        if existing is not None:
            existing.cancel()
            self._toasts.pop(notification.id)
            if notification.id in self._order:
                self._order.remove(notification.id)

        while len(self._order) >= self.max_visible:
            oldest = self._order[0]
            toast = self._toasts.get(oldest)
            if toast is None:
                self._order.pop(0)
                continue
            toast.dismiss(REASON_EXPIRED)
            if oldest in self._order:
                self._order.remove(oldest)
                self._toasts.pop(oldest, None)

        toast = Toast(self, notification)
        self._toasts[notification.id] = toast
        self._order.append(notification.id)
        self._place_toast(toast)
        toast.show_all()
        self._reflow()

    def remove(self, nid: int) -> None:
        toast = self._toasts.pop(nid, None)
        if toast is not None:
            toast.cancel()
        if nid in self._order:
            self._order.remove(nid)
        self._reflow()

    def dismiss(self, nid: int, reason: int) -> None:
        if nid not in self._toasts:
            return
        if self.on_dismiss is not None:
            self.on_dismiss(nid, reason)
        else:
            self.remove(nid)

    def invoke(self, nid: int, key: str) -> None:
        if self.on_action is not None:
            self.on_action(nid, key)
        else:
            self.remove(nid)

    # -- placement -----------------------------------------------------

    def _monitor_geometry(self):
        display = Gdk.Display.get_default()
        if display is None:
            return None
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        return monitor.get_geometry() if monitor is not None else None

    def _place_toast(self, toast: Toast) -> None:
        geo = self._monitor_geometry()
        if geo is None:
            return
        toast.realize()
        _, natural = toast.card.get_preferred_size()
        height = max(1, natural.height)
        toast.height = height
        toast.resize(WIDTH, height)

    def _reflow(self) -> None:
        geo = self._monitor_geometry()
        if geo is None:
            return
        bottom = geo.y + geo.height - MARGIN - self.bottom_offset
        for nid in reversed(self._order):
            toast = self._toasts.get(nid)
            if toast is None:
                continue
            height = toast.height
            if height <= 1:
                _, natural = toast.card.get_preferred_size()
                height = max(1, natural.height)
                toast.height = height
                toast.resize(WIDTH, height)
            x = max(geo.x + MARGIN, geo.x + geo.width - WIDTH - MARGIN)
            y = bottom - height
            toast.move(x, y)
            bottom = y - SPACING
