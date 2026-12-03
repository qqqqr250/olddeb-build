"""Taskbar: one button per window on the active workspace.

Icons and titles come from Wnck. Clicking the focused window minimises it;
clicking any other activates it. Rebuilds are coalesced through an idle
callback because a single user action can emit several Wnck signals.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Wnck", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, GLib, Gtk, Pango, Wnck  # noqa: E402

log = logging.getLogger(__name__)

ICON_SIZE = 16
MAX_TITLE_CHARS = 22

SCREEN_SIGNALS = (
    "window-opened",
    "window-closed",
    "active-window-changed",
    "active-workspace-changed",
    "window-stacking-changed",
)

WINDOW_SIGNALS = ("name-changed", "icon-changed", "state-changed", "workspace-changed")


class TaskList(Gtk.Box):
    def __init__(self, panel) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.set_valign(Gtk.Align.CENTER)
        self._idle: int | None = None
        self._watched: dict[Wnck.Window, list[int]] = {}

        self.screen = Wnck.Screen.get_default()
        self.screen.force_update()

        for name in SCREEN_SIGNALS:
            try:
                self.screen.connect(name, self._on_screen_signal)
            except TypeError:
                log.warning("Wnck screen has no %s signal", name)

        for window in self.screen.get_windows():
            self._watch(window)

        self._schedule()

    # -- signals -------------------------------------------------------

    def _on_screen_signal(self, _screen, window=None) -> None:
        if window is not None:
            self._watch(window)
        self._schedule()

    def _watch(self, window: Wnck.Window) -> None:
        if window in self._watched:
            return
        handlers = []
        for name in WINDOW_SIGNALS:
            try:
                handlers.append(window.connect(name, self._schedule))
            except TypeError:
                pass
        self._watched[window] = handlers

    def _schedule(self, *_args) -> None:
        if self._idle is None:
            self._idle = GLib.idle_add(self._rebuild)

    # -- rendering -----------------------------------------------------

    def _rebuild(self) -> bool:
        self._idle = None
        for child in self.get_children():
            self.remove(child)

        active_workspace = self.screen.get_active_workspace()
        for window in self.screen.get_windows():
            if window.get_window_type() != Wnck.WindowType.NORMAL:
                continue
            if window.is_skip_tasklist():
                continue
            workspace = window.get_workspace()
            if (
                not window.is_sticky()
                and workspace is not None
                and active_workspace is not None
                and workspace != active_workspace
            ):
                continue
            self.pack_start(self._button(window), False, False, 0)

        self.show_all()
        return False

    def _button(self, window: Wnck.Window) -> Gtk.Button:
        button = Gtk.Button()
        button.get_style_context().add_class("panel-button")
        button.get_style_context().add_class("task-button")
        if window.is_active():
            button.get_style_context().add_class("active")
        if window.is_minimized():
            button.get_style_context().add_class("minimized")
        button.set_can_focus(False)
        button.set_tooltip_text(window.get_name() or "")

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        icon = window.get_icon()
        if icon is not None:
            scaled = icon.scale_simple(
                ICON_SIZE, ICON_SIZE, GdkPixbuf.InterpType.BILINEAR
            )
            image = Gtk.Image.new_from_pixbuf(scaled or icon)
        else:
            image = Gtk.Image.new_from_icon_name(
                "application-x-executable", Gtk.IconSize.MENU
            )
        content.pack_start(image, False, False, 0)

        label = Gtk.Label(label=window.get_name() or "Untitled")
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(MAX_TITLE_CHARS)
        content.pack_start(label, False, False, 0)

        button.add(content)
        button.connect("clicked", self._on_clicked, window)
        return button

    def _on_clicked(self, _button, window: Wnck.Window) -> None:
        try:
            if window.is_active() and not window.is_minimized():
                window.minimize()
            else:
                window.activate(Gtk.get_current_event_time())
        except Exception:
            log.exception("could not activate or minimise window")
