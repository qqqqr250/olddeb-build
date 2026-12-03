"""Power menu: lock, log out, suspend, restart, shut down.

Destructive actions go through logind with a confirmation dialog. In sandbox
mode the dialog still appears so the UI can be tested, but the action is only
logged.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from ...logind import PowerManager  # noqa: E402
from ..popup import PanelPopup  # noqa: E402

log = logging.getLogger(__name__)

SUSPEND_ICONS = (
    "system-suspend-symbolic",
    "system-suspend",
    "media-playback-pause-symbolic",
)


def _pick_icon(*candidates: str) -> str:
    theme = Gtk.IconTheme.get_default()
    for name in candidates:
        if theme.has_icon(name):
            return name
    return candidates[0]


class PowerButton(Gtk.Button):
    def __init__(self, panel) -> None:
        super().__init__()
        self.get_style_context().add_class("panel-button")
        self.set_name("power-button")
        self.set_can_focus(False)
        self.set_tooltip_text("Power")
        self.add(
            Gtk.Image.new_from_icon_name(
                "system-shutdown-symbolic", Gtk.IconSize.MENU
            )
        )

        self.manager = PowerManager()
        self._popup = self._build_popup()
        self.connect("clicked", lambda *_: self._popup.toggle())

    # -- UI ------------------------------------------------------------

    def _build_popup(self) -> PanelPopup:
        popup = PanelPopup(self, "power-popup")

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card.get_style_context().add_class("popup-card")
        card.set_size_request(196, -1)

        items = (
            ("Lock", "system-lock-screen-symbolic", self._lock, False),
            ("Log Out", "system-log-out-symbolic", self._log_out, False),
            ("Suspend", _pick_icon(*SUSPEND_ICONS), self._suspend, False),
            ("Restart", "system-reboot-symbolic", self._restart, False),
            ("Shut Down", "system-shutdown-symbolic", self._shut_down, True),
        )
        for label, icon, handler, danger in items:
            button = Gtk.Button()
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.set_can_focus(False)
            button.get_style_context().add_class("power-item")
            if danger:
                button.get_style_context().add_class("power-danger")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.pack_start(
                Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU),
                False,
                False,
                0,
            )
            text = Gtk.Label(label=label)
            text.set_xalign(0)
            row.pack_start(text, True, True, 0)
            button.add(row)
            button.connect("clicked", lambda _b, h=handler: self._activate(h))
            card.pack_start(button, False, False, 0)

        popup.set_card(card)
        card.show_all()
        return popup

    def _activate(self, handler) -> None:
        self._popup.popdown()
        handler()

    # -- actions -------------------------------------------------------

    def _lock(self) -> None:
        self.manager.lock()

    def _log_out(self) -> None:
        self._confirm(
            "Log out?",
            "This will end your session.",
            "Log Out",
            self.manager.log_out,
        )

    def _suspend(self) -> None:
        self._confirm(
            "Suspend?",
            "The system will suspend to memory.",
            "Suspend",
            self.manager.suspend,
        )

    def _restart(self) -> None:
        self._confirm(
            "Restart?",
            "The system will reboot.",
            "Restart",
            self.manager.reboot,
        )

    def _shut_down(self) -> None:
        self._confirm(
            "Shut down?",
            "The system will power off.",
            "Shut Down",
            self.manager.power_off,
        )

    def _confirm(self, title: str, secondary: str, ok_label: str, action) -> None:
        if self.manager.sandbox:
            secondary += "\n\nSandbox mode: the action is logged, not executed."
        dialog = Gtk.MessageDialog(
            transient_for=self.get_toplevel(),
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text=title,
        )
        dialog.format_secondary_text(secondary)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(ok_label, Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            action()
