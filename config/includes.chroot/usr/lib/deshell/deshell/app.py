"""Application wiring: display, theme, X11 connection, surfaces."""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import __version__, theme  # noqa: E402
from .config import ShellConfig  # noqa: E402
from .desktop import Desktop  # noqa: E402
from .hotkeys import Hotkey  # noqa: E402
from .launcher import Launcher  # noqa: E402
from .notification_ui import NotificationStack  # noqa: E402
from .notifications import NotificationServer  # noqa: E402
from .panel.panel import Panel  # noqa: E402
from .session import SingleInstance, install_signal_handlers  # noqa: E402
from .x11 import X11  # noqa: E402

log = logging.getLogger(__name__)


class Shell:
    def __init__(self, cfg: ShellConfig) -> None:
        self.cfg = cfg
        Gtk.init(None)

        self._lock = SingleInstance()
        if not self._lock.acquire():
            raise RuntimeError("another deshell instance is already running")

        try:
            self.screen = Gdk.Screen.get_default()
            if self.screen is None:
                raise RuntimeError("cannot open display")

            theme.install(self.screen, cfg.theme)
            self.x11 = X11()

            self.desktop = Desktop(cfg.desktop, cfg.theme)
            self.panel = Panel(cfg.panel, self.x11)
            self.launcher = Launcher(cfg.launcher)
            self.panel.on_launcher = self.launcher.toggle

            self.hotkey = Hotkey(cfg.launcher.hotkey, self.launcher.toggle)
            self.hotkey.start()

            self.notification_stack = None
            self.notification_server = None
            if cfg.notifications.enabled:
                stack = NotificationStack(
                    cfg.notifications.max_visible,
                    cfg.panel.height if cfg.panel.position == "bottom" else 0,
                )
                server = NotificationServer(cfg.notifications.timeout)
                server.on_notify = stack.show
                server.on_close = stack.remove
                stack.on_dismiss = server.close
                stack.on_action = server.invoke_action
                server.start()
                self.notification_stack = stack
                self.notification_server = server

            install_signal_handlers(self.quit)
        except Exception:
            self._lock.release()
            raise

        display = Gdk.Display.get_default()
        name = display.get_name() if display is not None else "?"
        log.info("deshell %s on display %s", __version__, name)

    def run(self) -> None:
        # The desktop goes first so the panel is stacked above it even before
        # the window manager has applied the DESKTOP hint.
        self.desktop.show_all()
        self.panel.show_all()
        try:
            Gtk.main()
        finally:
            self.panel.shutdown()
            if self.notification_server is not None:
                self.notification_server.stop()
            self._lock.release()
            self.x11.close()

    def quit(self) -> None:
        Gtk.main_quit()
