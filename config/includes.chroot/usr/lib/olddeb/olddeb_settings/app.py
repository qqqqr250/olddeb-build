"""OldDeb Settings: a small GTK3 control center."""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .pages import (  # noqa: E402
    AboutPage,
    AppearancePage,
    DisplayPage,
    LanguagePage,
    NetworkPage,
    TimePage,
)
from . import __version__  # noqa: E402

CSS = """
.title { font-weight: bold; }
.dim-label { opacity: 0.72; }
stacksidebar list { background: transparent; }
stacksidebar row { padding: 8px 6px; }
"""

PAGES = (
    ("language", "Language", LanguagePage),
    ("appearance", "Appearance", AppearancePage),
    ("display", "Display", DisplayPage),
    ("network", "Network", NetworkPage),
    ("time", "Date & Time", TimePage),
    ("about", "About", AboutPage),
)

ALIASES = {
    "language": "language",
    "keyboard": "language",
    "appearance": "appearance",
    "theme": "appearance",
    "wallpaper": "appearance",
    "display": "display",
    "screen": "display",
    "network": "network",
    "wifi": "network",
    "time": "time",
    "date": "time",
    "about": "about",
}


class SettingsWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title="OldDeb Settings")
        self.set_default_size(900, 620)
        self.set_icon_name("olddeb-settings")
        self.set_border_width(0)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_transition_duration(120)
        self.pages: dict[str, Gtk.Widget] = {}
        for key, title, page_class in PAGES:
            page = page_class()
            self.pages[key] = page
            stack.add_titled(page, key, title)

        sidebar = Gtk.StackSidebar()
        sidebar.set_stack(stack)
        sidebar.set_size_request(185, -1)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        box.pack_start(sidebar, False, False, 0)
        box.pack_start(
            Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0
        )
        box.pack_start(stack, True, True, 0)
        self.add(box)
        self.stack = stack

    def show_page(self, name: str) -> None:
        key = ALIASES.get(name.lower())
        if key:
            self.stack.set_visible_child_name(key)


class SettingsApp(Gtk.Application):
    def __init__(self, page: str | None = None) -> None:
        super().__init__(
            application_id="org.olddeb.Settings",
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )
        self.page = page
        self.window: SettingsWindow | None = None

    def do_activate(self) -> None:
        if self.window is None:
            self.window = SettingsWindow(self)
        self.window.show_all()
        self.window.present()
        if self.page:
            self.window.show_page(self.page)
            self.page = None


def main(argv: list[str] | None = None) -> int:
    Gtk.Window.set_default_icon_name("olddeb-settings")
    GLib.set_prgname("olddeb-settings")
    GLib.set_application_name("OldDeb Settings")
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("--version", "-V"):
        print(f"olddeb-settings {__version__}")
        return 0
    if argv and argv[0] in ("--help", "-h"):
        print(
            "Usage: olddeb-settings [PAGE]\n\n"
            "Pages: language, appearance, display, network, time, about.\n"
            "Without PAGE, opens the control center."
        )
        return 0
    page = None
    if argv and not argv[0].startswith("-"):
        page = argv[0]
    elif len(argv) > 1 and argv[0] in ("--page", "-p"):
        page = argv[1]

    app = SettingsApp(page)
    return app.run([])


if __name__ == "__main__":
    sys.exit(main())
