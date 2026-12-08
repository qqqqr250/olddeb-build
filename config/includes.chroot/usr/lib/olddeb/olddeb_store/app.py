"""OldDeb Store: a small GTK3 application installer."""

from __future__ import annotations

import sys
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import __version__, backend, catalog  # noqa: E402

CSS = """
.hero { font-size: 25px; font-weight: bold; }
button.card {
    background-color: @theme_base_color;
    border: 1px solid @borders;
    border-radius: 10px;
    padding: 11px;
}
button.card:hover { background-color: shade(@theme_base_color, 1.06); }
.sidebar { background: transparent; }
.sidebar-title {
    font-size: 80%;
    font-weight: bold;
    opacity: 0.55;
    padding: 10px 8px 2px;
}
.badge {
    background-color: #2d7d46;
    color: #ffffff;
    border-radius: 999px;
    padding: 1px 7px;
    font-size: 75%;
    font-weight: bold;
}
.installed { color: #2d7d46; font-weight: bold; }
.dim-label { opacity: 0.70; }
.warning { color: #b9770e; }
.error { color: #c0392b; }
"""


def escape(text: str) -> str:
    return GLib.markup_escape_text(str(text))


def hint(text: str) -> Gtk.Label:
    label = Gtk.Label(xalign=0, label=text)
    label.set_line_wrap(True)
    label.get_style_context().add_class("dim-label")
    return label


def section(text: str, size: str = "") -> Gtk.Label:
    label = Gtk.Label(xalign=0)
    if size:
        label.set_markup(
            f"<span size='{size}' weight='bold'>{escape(text)}</span>"
        )
    else:
        label.set_markup(f"<b>{escape(text)}</b>")
    return label


def icon_image(name: str, size: Gtk.IconSize) -> Gtk.Image:
    theme = Gtk.IconTheme.get_default()
    if not name or not theme.has_icon(name):
        name = "package-x-generic"
    return Gtk.Image.new_from_icon_name(name, size)


def installed_packages() -> dict[str, str]:
    try:
        return backend.installed()
    except backend.Error:
        return {}


class Page(Gtk.ScrolledWindow):
    def __init__(self) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.box.set_margin_start(22)
        self.box.set_margin_end(22)
        self.box.set_margin_top(18)
        self.box.set_margin_bottom(24)
        self.add(self.box)

    def pack(self, widget: Gtk.Widget, expand: bool = False) -> None:
        self.box.pack_start(widget, expand, True, 0)


def app_card(window, app: dict, installed: bool) -> Gtk.Button:
    button = Gtk.Button()
    button.set_relief(Gtk.ReliefStyle.NONE)
    button.get_style_context().add_class("card")
    button.set_size_request(210, 108)
    button.set_tooltip_text(f"Show details for {app['name']}")

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
    top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    top.pack_start(icon_image(app["icon"], Gtk.IconSize.DND), False, False, 0)

    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    name = Gtk.Label(xalign=0)
    name.set_markup(f"<b>{escape(app['name'])}</b>")
    name.set_ellipsize(Pango.EllipsizeMode.END)
    titles.pack_start(name, False, False, 0)
    package = Gtk.Label(label=app["package"], xalign=0)
    package.get_style_context().add_class("dim-label")
    package.set_ellipsize(Pango.EllipsizeMode.END)
    titles.pack_start(package, False, False, 0)
    top.pack_start(titles, True, True, 0)

    if installed:
        badge = Gtk.Label(label="✓")
        badge.get_style_context().add_class("installed")
        badge.set_tooltip_text("Installed")
        badge.set_valign(Gtk.Align.START)
        top.pack_end(badge, False, False, 0)

    tagline = Gtk.Label(label=app["tagline"], xalign=0)
    tagline.set_line_wrap(True)
    tagline.set_lines(2)
    tagline.set_max_width_chars(30)
    tagline.set_ellipsize(Pango.EllipsizeMode.END)
    tagline.get_style_context().add_class("dim-label")

    box.pack_start(top, False, False, 0)
    box.pack_start(tagline, True, True, 0)
    button.add(box)
    button.connect("clicked", lambda _b: window.open_details(app["package"], app))
    return button


class HomePage(Page):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        hero = Gtk.Label(xalign=0, label="Software for your OldDeb PC")
        hero.get_style_context().add_class("hero")
        self.pack(hero)
        self.pack(
            hint(
                "Install popular applications from Debian, or search the "
                "whole archive. Packages and their documentation are "
                "downloaded only when you choose them."
            )
        )
        self.pack(section("Featured"))
        self.featured = Gtk.FlowBox()
        self.featured.set_selection_mode(Gtk.SelectionMode.NONE)
        self.featured.set_homogeneous(True)
        self.featured.set_max_children_per_line(3)
        self.featured.set_min_children_per_line(3)
        self.featured.set_row_spacing(10)
        self.featured.set_column_spacing(10)
        self.pack(self.featured)

        self.pack(section("Browse by category"))
        self.categories = Gtk.FlowBox()
        self.categories.set_selection_mode(Gtk.SelectionMode.NONE)
        self.categories.set_homogeneous(True)
        self.categories.set_max_children_per_line(4)
        self.categories.set_min_children_per_line(2)
        self.categories.set_row_spacing(8)
        self.categories.set_column_spacing(8)
        self.pack(self.categories)
        self.pack(
            hint(
                "Use the search box above to find a package by name or "
                "description. The Updates page keeps installed software "
                "current."
            )
        )
        self.reload()

    def reload(self) -> None:
        installed = installed_packages()
        for child in self.featured.get_children():
            child.destroy()
        for app in catalog.FEATURED:
            self.featured.add(app_card(self.window, app, app["package"] in installed))

        for child in self.categories.get_children():
            child.destroy()
        for category in catalog.CATEGORIES:
            count = len(catalog.BY_CATEGORY[category["key"]])
            button = Gtk.Button()
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.get_style_context().add_class("card")
            button.set_size_request(170, 68)
            button.set_tooltip_text(
                f"Browse {count} applications in {category['title']}"
            )
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
            box.pack_start(
                icon_image(category["icon"], Gtk.IconSize.LARGE_TOOLBAR),
                False,
                False,
                0,
            )
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            title = Gtk.Label(label=category["title"], xalign=0)
            title.set_markup(f"<b>{escape(category['title'])}</b>")
            title.set_ellipsize(Pango.EllipsizeMode.END)
            text.pack_start(title, False, False, 0)
            label = Gtk.Label(label=f"{count} applications", xalign=0)
            label.get_style_context().add_class("dim-label")
            text.pack_start(label, False, False, 0)
            box.pack_start(text, True, True, 0)
            button.add(box)
            key = f"cat:{category['key']}"
            button.connect("clicked", lambda _b, k=key: self.window.show_key(k))
            self.categories.add(button)


class CategoryPage(Page):
    def __init__(self, window, category: dict) -> None:
        super().__init__()
        self.window = window
        self.category = category

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        head.pack_start(
            icon_image(category["icon"], Gtk.IconSize.DIALOG), False, False, 0
        )
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        titles.pack_start(section(category["title"], "xx-large"), False, False, 0)
        titles.pack_start(hint(category["blurb"]), False, False, 0)
        head.pack_start(titles, True, True, 0)
        self.pack(head)

        self.flow = Gtk.FlowBox()
        self.flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow.set_homogeneous(True)
        self.flow.set_max_children_per_line(3)
        self.flow.set_min_children_per_line(3)
        self.flow.set_row_spacing(10)
        self.flow.set_column_spacing(10)
        self.pack(self.flow)
        self.reload()

    def reload(self) -> None:
        installed = installed_packages()
        for child in self.flow.get_children():
            child.destroy()
        for app in catalog.BY_CATEGORY[self.category["key"]]:
            self.flow.add(app_card(self.window, app, app["package"] in installed))


class PackageRow(Gtk.ListBoxRow):
    def __init__(self, window, package: str, short: str, installed: bool) -> None:
        super().__init__()
        self.window = window
        self.package = package
        app = catalog.BY_PACKAGE.get(package)
        name = app["name"] if app else package

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
        box.set_margin_top(7)
        box.set_margin_bottom(7)
        box.set_margin_start(7)
        box.set_margin_end(9)
        box.pack_start(
            icon_image(app["icon"] if app else "package-x-generic", Gtk.IconSize.DND),
            False,
            False,
            0,
        )
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        title = Gtk.Label(xalign=0)
        title.set_markup(f"<b>{escape(name)}</b>")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        text.pack_start(title, False, False, 0)
        subtitle = Gtk.Label(label=short or package, xalign=0)
        subtitle.set_ellipsize(Pango.EllipsizeMode.END)
        subtitle.get_style_context().add_class("dim-label")
        text.pack_start(subtitle, False, False, 0)
        box.pack_start(text, True, True, 0)
        if installed:
            badge = Gtk.Label(label="Installed")
            badge.get_style_context().add_class("installed")
            box.pack_end(badge, False, False, 0)
        box.pack_end(
            Gtk.Image.new_from_icon_name("go-next-symbolic", Gtk.IconSize.MENU),
            False,
            False,
            0,
        )
        self.add(box)


class SearchPage(Page):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.heading = section("Search results", "x-large")
        self.pack(self.heading)
        self.summary = hint("")
        self.pack(self.summary)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.listbox.set_activate_on_single_click(True)
        self.listbox.connect("row-activated", self._activated)
        self.pack(self.listbox)

    def loading(self, query: str) -> None:
        self.heading.set_markup(
            f"<span size='x-large' weight='bold'>Results for "
            f"“{escape(query)}”</span>"
        )
        self.summary.set_text("Searching the package lists…")
        for child in self.listbox.get_children():
            child.destroy()

    def show_error(self, query: str, message: str) -> None:
        self.heading.set_markup(
            f"<span size='x-large' weight='bold'>Results for "
            f"“{escape(query)}”</span>"
        )
        self.summary.set_text("")
        for child in self.listbox.get_children():
            child.destroy()
        row = Gtk.ListBoxRow()
        row.set_selectable(False)
        row.set_activatable(False)
        label = Gtk.Label(xalign=0, label=message)
        label.set_line_wrap(True)
        label.get_style_context().add_class("error")
        row.add(label)
        self.listbox.add(row)

    def render(self, query: str, results: list[dict]) -> None:
        self.heading.set_markup(
            f"<span size='x-large' weight='bold'>Results for "
            f"“{escape(query)}”</span>"
        )
        for child in self.listbox.get_children():
            child.destroy()
        if not results:
            self.summary.set_text(
                "No packages matched. Try another word, or refresh the "
                "package lists from the toolbar."
            )
            return
        self.summary.set_text(
            f"{len(results)} package{'s' if len(results) != 1 else ''} "
            "found. Select one to see its details."
        )
        for item in results:
            self.listbox.add(
                PackageRow(
                    self.window,
                    item["package"],
                    item["short"],
                    item["installed"],
                )
            )
        self.listbox.show_all()

    def _activated(self, _listbox, row) -> None:
        if isinstance(row, PackageRow):
            self.window.open_details(row.package)


class UpdatesPage(Page):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        head.pack_start(section("Updates", "xx-large"), True, True, 0)
        self.refresh_button = Gtk.Button(label="Refresh Package Lists")
        self.refresh_button.connect("clicked", lambda _b: window.refresh_lists())
        head.pack_end(self.refresh_button, False, False, 0)
        self.upgrade_all = Gtk.Button(label="Upgrade All")
        self.upgrade_all.get_style_context().add_class("suggested-action")
        self.upgrade_all.connect("clicked", lambda _b: self._upgrade_all())
        head.pack_end(self.upgrade_all, False, False, 0)
        self.pack(head)

        self.status = Gtk.Label(xalign=0)
        self.status.set_line_wrap(True)
        self.pack(self.status)
        self.spinner = Gtk.Spinner()
        self.spinner.set_halign(Gtk.Align.START)
        self.pack(self.spinner)

        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.listbox.set_activate_on_single_click(True)
        self.listbox.connect("row-activated", self._activated)
        self.pack(self.listbox)
        self.pack(
            hint(
                "Updating keeps OldDeb and its applications current. "
                "Configuration files are kept, and new dependencies are "
                "installed where a package needs them."
            )
        )

    def set_loading(self) -> None:
        for child in self.listbox.get_children():
            child.destroy()
        self.status.set_markup("<b>Checking for updates…</b>")
        self.spinner.start()
        self.spinner.show()
        self.upgrade_all.set_sensitive(False)
        self.refresh_button.set_sensitive(False)

    def render(self, items: list[dict], error: str = "") -> None:
        self.spinner.stop()
        self.refresh_button.set_sensitive(True)
        for child in self.listbox.get_children():
            child.destroy()
        if error:
            self.status.set_markup(
                f"<span foreground='#c0392b'>Could not check for updates: "
                f"{escape(error)}</span>"
            )
            self.upgrade_all.set_sensitive(False)
            self.listbox.show_all()
            return
        if not items:
            self.status.set_markup(
                "<span foreground='#2d7d46' weight='bold'>"
                "Everything is up to date.</span>"
            )
            self.upgrade_all.set_sensitive(False)
            self.listbox.show_all()
            return

        self.status.set_markup(
            f"<b>{len(items)} update"
            f"{'s' if len(items) != 1 else ''} available.</b>"
        )
        self.upgrade_all.set_sensitive(not self.window.busy)
        for item in items:
            self.listbox.add(self._row(item))
        self.listbox.show_all()

    def _row(self, item: dict) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.package = item["package"]
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.set_margin_top(7)
        box.set_margin_bottom(7)
        box.set_margin_start(7)
        box.set_margin_end(7)
        app = catalog.BY_PACKAGE.get(item["package"])
        box.pack_start(
            icon_image(
                app["icon"] if app else "software-update-available",
                Gtk.IconSize.DND,
            ),
            False,
            False,
            0,
        )
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        name = Gtk.Label(xalign=0)
        name.set_markup(
            f"<b>{escape(catalog.app_name(item['package']))}</b>"
        )
        text.pack_start(name, False, False, 0)
        versions = Gtk.Label(
            label=f"{item['package']}  {item['installed']} → {item['candidate']}",
            xalign=0,
        )
        versions.set_ellipsize(Pango.EllipsizeMode.END)
        versions.get_style_context().add_class("dim-label")
        text.pack_start(versions, False, False, 0)
        box.pack_start(text, True, True, 0)
        button = Gtk.Button(label="Upgrade")
        button.connect(
            "clicked",
            lambda _b, p=item["package"]: self.window.run_action(
                f"Upgrading {catalog.app_name(p)}…",
                "upgrade-one",
                [p],
            ),
        )
        box.pack_end(button, False, False, 0)
        row.add(box)
        return row

    def _upgrade_all(self) -> None:
        count = len(self.listbox.get_children())
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text=f"Upgrade {count} package{'s' if count != 1 else ''}?",
        )
        dialog.format_secondary_text(
            "OldDeb uses apt for updates, so new dependencies are installed "
            "where needed. Existing configuration files are kept."
        )
        dialog.add_button("Later", Gtk.ResponseType.CANCEL)
        dialog.add_button("Upgrade", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self.window.run_action("Installing updates…", "upgrade", [])

    def _activated(self, _listbox, row) -> None:
        if isinstance(row, Gtk.ListBoxRow) and hasattr(row, "package"):
            self.window.open_details(row.package)


class DetailsWindow(Gtk.Window):
    def __init__(self, parent, package: str, curated: dict | None) -> None:
        super().__init__(
            title="App details",
            transient_for=parent,
            type=Gtk.WindowType.TOPLEVEL,
        )
        self.parent_window = parent
        self.package = package
        self.curated = curated
        self.set_default_size(660, 590)
        self.set_size_request(560, 440)
        self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        self.set_icon_name("olddeb-store")
        self.set_destroy_with_parent(True)
        self.default_button: Gtk.Widget | None = None
        self.connect("map", self._focus_default)

        self.header = Gtk.HeaderBar()
        self.header.set_show_close_button(True)
        self.header.set_title("App details")
        self.set_titlebar(self.header)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
        self.content.set_margin_start(22)
        self.content.set_margin_end(22)
        self.content.set_margin_top(18)
        self.content.set_margin_bottom(18)
        self.scroller.add(self.content)
        outer.pack_start(self.scroller, True, True, 0)
        outer.pack_start(Gtk.Separator(), False, False, 0)
        self.action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.action_bar.set_margin_start(16)
        self.action_bar.set_margin_end(16)
        self.action_bar.set_margin_top(10)
        self.action_bar.set_margin_bottom(10)
        outer.pack_start(self.action_bar, False, False, 0)
        self.add(outer)
        self.refresh()
        self.show_all()

    def _focus_default(self, _window) -> None:
        # Selecting a value label would highlight its text when the window
        # opens. Give the primary button the focus once the window is mapped.
        if self.default_button is not None:
            self.default_button.grab_focus()

    def refresh(self) -> None:
        for child in self.content.get_children():
            child.destroy()
        for child in self.action_bar.get_children():
            child.destroy()

        installed = installed_packages()
        current = installed.get(self.package)
        try:
            data = backend.show(self.package)
        except backend.Error as exc:
            data = None
            error = str(exc)
        else:
            error = ""

        app = self.curated or catalog.BY_PACKAGE.get(self.package) or {}
        name = app.get("name") or self.package
        tagline = app.get("tagline") or (data or {}).get("short", "")
        icon = app.get("icon") or "package-x-generic"
        self.header.set_title(name)

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        head.pack_start(icon_image(icon, Gtk.IconSize.DIALOG), False, False, 0)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title = Gtk.Label(xalign=0)
        title.set_markup(
            f"<span size='x-large' weight='bold'>{escape(name)}</span>"
        )
        title.set_line_wrap(True)
        titles.pack_start(title, False, False, 0)
        package = Gtk.Label(label=self.package, xalign=0)
        package.set_selectable(True)
        package.set_can_focus(False)
        package.get_style_context().add_class("dim-label")
        titles.pack_start(package, False, False, 0)
        if tagline:
            line = Gtk.Label(label=tagline, xalign=0)
            line.set_line_wrap(True)
            line.set_max_width_chars(64)
            titles.pack_start(line, False, False, 0)
        head.pack_start(titles, True, True, 0)
        self.content.pack_start(head, False, False, 0)

        status = Gtk.Label(xalign=0)
        status.set_line_wrap(True)
        if current and data and backend.version_is_newer(data["version"], current):
            status.set_markup(
                f"Installed {escape(current)} · "
                f"<span foreground='#b9770e' weight='bold'>"
                f"{escape(data['version'])} available</span>"
            )
        elif current:
            status.set_markup(
                f"<span foreground='#2d7d46' weight='bold'>Installed</span>"
                f" · version {escape(current)}"
            )
        else:
            status.set_text("Not installed")
            status.get_style_context().add_class("dim-label")
        self.content.pack_start(status, False, False, 0)

        if data is None:
            message = (
                "This package is not in the current package lists. Refresh "
                "the lists from the toolbar, or check the network connection."
            )
            if error:
                message = error
            label = Gtk.Label(label=message, xalign=0)
            label.set_line_wrap(True)
            label.get_style_context().add_class("error")
            self.content.pack_start(label, False, False, 0)
        else:
            grid = Gtk.Grid(column_spacing=18, row_spacing=6)
            rows = [
                ("Candidate version", data["version"] or "unknown"),
                ("Download size", backend.format_bytes(data["download_size"])),
                ("Installed size", backend.format_bytes(data["installed_size"])),
                ("Section", data["section"] or "unknown"),
                ("Architecture", data["architecture"] or "unknown"),
            ]
            for index, (label_text, value) in enumerate(rows):
                key = Gtk.Label(label=label_text, xalign=0)
                key.get_style_context().add_class("dim-label")
                grid.attach(key, 0, index, 1, 1)
                val = Gtk.Label(label=str(value), xalign=0)
                val.set_selectable(True)
                val.set_line_wrap(True)
                grid.attach(val, 1, index, 1, 1)
            self.content.pack_start(grid, False, False, 0)
            self.content.pack_start(
                hint("Sizes are for this package; dependencies can add more."),
                False,
                False,
                0,
            )

            if data.get("homepage"):
                link = Gtk.LinkButton(uri=data["homepage"], label=data["homepage"])
                link.set_halign(Gtk.Align.START)
                self.content.pack_start(link, False, False, 0)

            self.content.pack_start(Gtk.Separator(), False, False, 0)
            self.content.pack_start(section("Description"), False, False, 0)
            description = Gtk.Label(
                label=data.get("description") or "No description available.",
                xalign=0,
            )
            description.set_selectable(True)
            description.set_line_wrap(True)
            description.set_max_width_chars(72)
            self.content.pack_start(description, False, False, 0)

        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda _b: self.destroy())
        self.action_bar.pack_end(close, False, False, 0)
        self.default_button = close

        if data is None:
            self.show_all()
            return
        if backend.is_protected(self.package):
            note = hint(
                "This package is part of the OldDeb system. Manage it with "
                "apt in a terminal."
            )
            self.action_bar.pack_start(note, True, True, 0)
            self.show_all()
            return

        action = None
        if not current:
            action = Gtk.Button(label="Install")
            action.get_style_context().add_class("suggested-action")
            action.connect("clicked", lambda _b: self._install())
        elif backend.version_is_newer(data["version"], current):
            action = Gtk.Button(label="Upgrade")
            action.get_style_context().add_class("suggested-action")
            action.connect("clicked", lambda _b: self._upgrade())
        else:
            action = Gtk.Button(label="Remove")
            action.get_style_context().add_class("destructive-action")
            action.connect("clicked", lambda _b: self._remove())
        action.set_sensitive(not self.parent_window.busy)
        self.action_bar.pack_end(action, False, False, 0)
        self.default_button = action
        self.show_all()

    def _run(self, title: str, action: str, packages: list[str]) -> None:
        def done(_code: int) -> None:
            # The user can close this window while the operation runs.
            if self.get_visible():
                self.refresh()

        self.parent_window.run_action(title, action, packages, done)

    def _install(self) -> None:
        name = catalog.app_name(self.package)
        self._run(f"Installing {name}…", "install", [self.package])

    def _upgrade(self) -> None:
        name = catalog.app_name(self.package)
        self._run(f"Upgrading {name}…", "upgrade-one", [self.package])

    def _remove(self) -> None:
        name = catalog.app_name(self.package)
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text=f"Remove {name}?",
        )
        dialog.format_secondary_text(
            "The package will be removed. Other packages that depend on it "
            "may be removed too; the package manager output shows exactly "
            "what happens."
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Remove", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self._run(f"Removing {name}…", "remove", [self.package])


class ProgressDialog(Gtk.Window):
    def __init__(
        self,
        parent,
        title: str,
        action: str,
        packages: list[str],
        on_done,
    ) -> None:
        super().__init__(
            title=title,
            transient_for=parent,
            modal=True,
            type=Gtk.WindowType.TOPLEVEL,
        )
        self.action = action
        self.packages = packages
        self.on_done = on_done
        self.running = True
        self.lines = 0
        self.pulse_id = 0

        self.set_default_size(720, 470)
        self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        self.set_icon_name("olddeb-store")
        self.set_destroy_with_parent(True)
        self.connect("delete-event", self._delete)

        self.header = Gtk.HeaderBar()
        self.header.set_show_close_button(False)
        self.header.set_title(title)
        self.set_titlebar(self.header)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        outer.set_margin_start(16)
        outer.set_margin_end(16)
        outer.set_margin_top(12)
        outer.set_margin_bottom(12)

        self.status = Gtk.Label(xalign=0)
        self.status.set_line_wrap(True)
        self.status.set_markup("<b>Waiting for authentication…</b>")
        outer.pack_start(self.status, False, False, 0)

        self.progress = Gtk.ProgressBar()
        outer.pack_start(self.progress, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.view = Gtk.TextView()
        self.view.set_editable(False)
        self.view.set_cursor_visible(False)
        self.view.set_monospace(True)
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.view.set_left_margin(8)
        self.view.set_right_margin(8)
        self.view.set_top_margin(8)
        self.view.set_bottom_margin(8)
        self.buffer = self.view.get_buffer()
        scroller.add(self.view)
        outer.pack_start(scroller, True, True, 0)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.pack_start(
            hint(
                "The package manager runs with administrator rights. Its "
                "complete output appears above."
            ),
            True,
            True,
            0,
        )
        copy = Gtk.Button(label="Copy Log")
        copy.connect("clicked", self._copy)
        buttons.pack_end(copy, False, False, 0)
        self.close_button = Gtk.Button(label="Close")
        self.close_button.connect("clicked", lambda _b: self.destroy())
        self.close_button.set_sensitive(False)
        buttons.pack_end(self.close_button, False, False, 0)
        outer.pack_start(buttons, False, False, 0)
        self.add(outer)

        self.show_all()
        self.close_button.set_sensitive(False)
        self.pulse_id = GLib.timeout_add(160, self._pulse)
        threading.Thread(target=self._work, daemon=True).start()

    def _pulse(self) -> bool:
        if self.running:
            self.progress.pulse()
            return True
        self.pulse_id = 0
        return False

    def _append(self, line: str) -> bool:
        if self.lines > 5000:
            return False
        self.lines += 1
        end = self.buffer.get_end_iter()
        self.buffer.insert(end, line + "\n")
        mark = self.buffer.create_mark(None, self.buffer.get_end_iter(), False)
        self.view.scroll_mark_onscreen(mark)
        return False

    def _work(self) -> None:
        try:
            code = backend.run_privileged(
                self.action,
                self.packages,
                lambda line: GLib.idle_add(self._append, line),
            )
        except Exception as exc:  # keep the window usable on unexpected errors
            GLib.idle_add(self._append, f"Unexpected error: {exc}")
            code = 1
        GLib.idle_add(self._finished, code)

    def _finished(self, code: int) -> bool:
        self.running = False
        self.header.set_show_close_button(True)
        self.close_button.set_sensitive(True)
        if code == 0:
            self.status.set_markup(
                "<span foreground='#2d7d46' weight='bold'>Finished.</span>"
            )
            self._append("")
            self._append("Finished successfully.")
        elif code in (126, 127):
            self.status.set_markup(
                "<span foreground='#c0392b' weight='bold'>"
                "Authentication failed or was cancelled.</span>"
            )
            self._append("")
            self._append("No changes were made.")
        else:
            self.status.set_markup(
                f"<span foreground='#c0392b' weight='bold'>"
                f"Finished with errors (exit code {code}).</span>"
            )
            self._append("")
            self._append(f"Command exited with code {code}.")
        if self.pulse_id:
            GLib.source_remove(self.pulse_id)
            self.pulse_id = 0
        self.progress.set_fraction(1.0)
        self.on_done(code)
        return False

    def _delete(self, _window, _event) -> bool:
        return self.running

    def _copy(self, _button) -> None:
        start, end = self.buffer.get_bounds()
        text = self.buffer.get_text(start, end, True)
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)


class StoreWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title="OldDeb Store")
        self.set_default_size(1000, 690)
        self.set_size_request(820, 560)
        self.set_icon_name("olddeb-store")
        self.busy = False
        self.current_key = "home"
        self.category_pages: dict[str, CategoryPage] = {}
        self.rows: dict[str, Gtk.ListBoxRow] = {}
        self.selecting = False
        self.search_generation = 0
        self.search_timeout = 0
        self.updates_generation = 0
        self.status_timeout = 0
        self.details_window: DetailsWindow | None = None
        self.progress_dialog: ProgressDialog | None = None
        self.updates_count = 0

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title("OldDeb Store")
        header.set_subtitle("Install and remove applications")
        self.set_titlebar(header)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        toolbar.set_margin_start(12)
        toolbar.set_margin_end(12)
        toolbar.set_margin_top(8)
        toolbar.set_margin_bottom(8)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search all available applications")
        self.search_entry.set_width_chars(36)
        self.search_entry.connect("changed", self._search_changed)
        self.search_entry.connect("activate", self._search_activated)
        toolbar.pack_start(self.search_entry, True, True, 0)

        self.search_spinner = Gtk.Spinner()
        toolbar.pack_start(self.search_spinner, False, False, 0)

        about = Gtk.Button.new_from_icon_name("help-about-symbolic", Gtk.IconSize.BUTTON)
        about.set_tooltip_text("About OldDeb Store")
        about.connect("clicked", lambda _b: self._about())
        toolbar.pack_end(about, False, False, 0)

        refresh = Gtk.Button.new_from_icon_name(
            "view-refresh-symbolic", Gtk.IconSize.BUTTON
        )
        refresh.set_tooltip_text("Refresh package lists (asks for authentication)")
        refresh.connect("clicked", lambda _b: self.refresh_lists())
        toolbar.pack_end(refresh, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(110)
        self.home = HomePage(self)
        self.updates = UpdatesPage(self)
        self.search_page = SearchPage(self)
        self.stack.add_named(self.home, "home")
        self.stack.add_named(self.updates, "updates")
        self.stack.add_named(self.search_page, "search")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        content.pack_start(toolbar, False, False, 0)
        content.pack_start(Gtk.Separator(), False, False, 0)
        content.pack_start(self.stack, True, True, 0)
        content.pack_start(Gtk.Separator(), False, False, 0)
        self.status_label = Gtk.Label(
            xalign=0,
            label="Ready. Choose an application or search for one.",
        )
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.status_label.set_margin_start(12)
        self.status_label.set_margin_end(12)
        self.status_label.set_margin_top(5)
        self.status_label.set_margin_bottom(5)
        self.status_label.get_style_context().add_class("dim-label")
        content.pack_start(self.status_label, False, False, 0)

        self.sidebar = Gtk.ListBox()
        self.sidebar.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.sidebar.get_style_context().add_class("sidebar")
        self.sidebar.connect("row-selected", self._sidebar_selected)
        self._add_row("home", "Home", "go-home")
        self.update_row = self._add_row(
            "updates", "Updates", "software-update-available", badge=True
        )
        self._add_heading("Categories")
        for category in catalog.CATEGORIES:
            self._add_row(
                f"cat:{category['key']}",
                category["title"],
                category["icon"],
            )

        sidebar_scroll = Gtk.ScrolledWindow()
        sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sidebar_scroll.set_size_request(196, -1)
        sidebar_scroll.add(self.sidebar)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        body.pack_start(sidebar_scroll, False, False, 0)
        body.pack_start(
            Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0
        )
        body.pack_start(content, True, True, 0)
        self.add(body)

        self.selecting = True
        self.sidebar.select_row(self.rows["home"])
        self.selecting = False
        GLib.idle_add(self._first_refresh)

    def _add_row(
        self, key: str, text: str, icon: str, badge: bool = False
    ) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.key = key
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
        box.set_margin_top(5)
        box.set_margin_bottom(5)
        box.set_margin_start(6)
        box.set_margin_end(6)
        box.pack_start(icon_image(icon, Gtk.IconSize.MENU), False, False, 0)
        label = Gtk.Label(label=text, xalign=0)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        box.pack_start(label, True, True, 0)
        if badge:
            row.badge = Gtk.Label()
            row.badge.get_style_context().add_class("badge")
            row.badge.set_no_show_all(True)
            row.badge.set_visible(False)
            box.pack_end(row.badge, False, False, 0)
        row.add(box)
        self.sidebar.add(row)
        self.rows[key] = row
        return row

    def _add_heading(self, text: str) -> None:
        row = Gtk.ListBoxRow()
        row.set_selectable(False)
        row.set_activatable(False)
        label = Gtk.Label(label=text, xalign=0)
        label.get_style_context().add_class("sidebar-title")
        row.add(label)
        self.sidebar.add(row)

    def _sidebar_selected(self, _listbox, row) -> None:
        if self.selecting or row is None or not hasattr(row, "key"):
            return
        self.current_key = row.key
        if self.search_entry.get_text():
            self.search_entry.set_text("")
        self.show_key(row.key, select=False)

    def _ensure_category(self, key: str) -> str:
        name = key.split(":", 1)[1]
        category = catalog.category(name)
        if category is None:
            return "home"
        if key not in self.category_pages:
            page = CategoryPage(self, category)
            self.category_pages[key] = page
            self.stack.add_named(page, key)
            page.show_all()
        return key

    def show_key(self, key: str, select: bool = True) -> None:
        if key.startswith("cat:"):
            key = self._ensure_category(key)
        if self.stack.get_child_by_name(key) is None:
            key = "home"
        self.current_key = key
        self.stack.set_visible_child_name(key)
        if select and key in self.rows:
            self.selecting = True
            self.sidebar.select_row(self.rows[key])
            self.selecting = False

    def open_details(self, package: str, curated: dict | None = None) -> None:
        if self.details_window is not None:
            self.details_window.destroy()
        self.details_window = DetailsWindow(
            self, package, curated or catalog.BY_PACKAGE.get(package)
        )
        self.details_window.connect(
            "destroy", lambda _w: setattr(self, "details_window", None)
        )

    def notify(self, text: str) -> None:
        self.status_label.set_text(text)
        if self.status_timeout:
            GLib.source_remove(self.status_timeout)
        self.status_timeout = GLib.timeout_add_seconds(14, self._clear_status)

    def _clear_status(self) -> bool:
        self.status_label.set_text("Ready.")
        self.status_timeout = 0
        return False

    def _first_refresh(self) -> bool:
        self.refresh_updates()
        return False

    # ---- updates ---------------------------------------------------------

    def refresh_updates(self) -> None:
        self.updates_generation += 1
        generation = self.updates_generation
        self.updates.set_loading()
        threading.Thread(
            target=self._updates_worker, args=(generation,), daemon=True
        ).start()

    def _updates_worker(self, generation: int) -> None:
        try:
            items = backend.upgradable()
            error = ""
        except backend.Error as exc:
            items = []
            error = str(exc)
        GLib.idle_add(self._updates_done, generation, items, error)

    def _updates_done(self, generation: int, items: list[dict], error: str) -> bool:
        if generation != self.updates_generation:
            return False
        self.updates_count = len(items)
        if hasattr(self.update_row, "badge"):
            badge = self.update_row.badge
            if items:
                badge.set_text(str(len(items)) if len(items) < 100 else "99+")
                badge.set_visible(True)
            else:
                badge.set_visible(False)
        self.updates.render(items, error)
        return False

    # ---- search ----------------------------------------------------------

    def _search_changed(self, _entry) -> None:
        if self.search_timeout:
            GLib.source_remove(self.search_timeout)
            self.search_timeout = 0
        text = self.search_entry.get_text().strip()
        if not text:
            self._end_search()
            return
        if len(text) < 2:
            return
        self.search_timeout = GLib.timeout_add(320, self._start_search, text)

    def _search_activated(self, _entry) -> None:
        if self.search_timeout:
            GLib.source_remove(self.search_timeout)
            self.search_timeout = 0
        self._start_search(self.search_entry.get_text().strip())

    def _start_search(self, text: str) -> bool:
        if self.search_timeout:
            GLib.source_remove(self.search_timeout)
            self.search_timeout = 0
        text = text.strip()
        if len(text) < 2:
            return False
        self.search_generation += 1
        generation = self.search_generation
        self.search_spinner.start()
        self.search_page.loading(text)
        self.stack.set_visible_child_name("search")
        self.sidebar.unselect_all()
        threading.Thread(
            target=self._search_worker,
            args=(generation, text),
            daemon=True,
        ).start()
        return False

    def _search_worker(self, generation: int, text: str) -> None:
        try:
            results = backend.search(text)
            error = ""
        except backend.Error as exc:
            results = []
            error = str(exc)
        GLib.idle_add(self._search_done, generation, text, results, error)

    def _search_done(
        self, generation: int, text: str, results: list[dict], error: str
    ) -> bool:
        if generation != self.search_generation:
            return False
        self.search_spinner.stop()
        if error:
            self.search_page.show_error(text, error)
        else:
            self.search_page.render(text, results)
        return False

    def set_search(self, text: str) -> bool:
        """Open the search page for ``text`` (used by --search)."""
        self.search_entry.set_text(text)
        self._start_search(text)
        return False

    def _end_search(self) -> None:
        self.search_generation += 1
        self.search_spinner.stop()
        key = self.current_key
        if key == "search" or key not in self.rows and not key.startswith("cat:"):
            key = "home"
        self.show_key(key, select=True)

    # ---- operations ------------------------------------------------------

    def refresh_lists(self) -> None:
        self.run_action("Refreshing package lists…", "update", [])

    def run_action(
        self,
        title: str,
        action: str,
        packages: list[str],
        on_success=None,
    ) -> None:
        if self.busy:
            self.notify("Another package operation is already running.")
            return
        self.busy = True
        dialog = ProgressDialog(
            self,
            title,
            action,
            list(packages),
            lambda code: self._action_finished(
                code, action, list(packages), on_success
            ),
        )
        self.progress_dialog = dialog
        dialog.connect(
            "destroy", lambda _w: setattr(self, "progress_dialog", None)
        )
        dialog.show_all()

    def _action_finished(self, code, action, packages, on_success) -> None:
        self.busy = False
        if code == 0:
            names = ", ".join(catalog.app_name(p) for p in packages)
            if action == "update":
                self.notify("Package lists refreshed.")
            elif action == "upgrade":
                self.notify("Installed updates.")
            elif action == "install":
                self.notify(f"Installed {names}.")
            elif action == "remove":
                self.notify(f"Removed {names}.")
            elif action == "upgrade-one":
                self.notify(f"Upgraded {names}.")
        elif code in (126, 127):
            self.notify("Authentication was cancelled; nothing was changed.")
        else:
            self.notify("The package operation failed. See the log for details.")

        backend.invalidate()
        self.reload_after_change()
        if on_success is not None:
            on_success(code)

    def reload_after_change(self) -> None:
        self.home.reload()
        self.refresh_updates()
        for page in self.category_pages.values():
            page.reload()
        if self.search_entry.get_text().strip():
            self._start_search(self.search_entry.get_text().strip())

    def _about(self) -> None:
        dialog = Gtk.AboutDialog(transient_for=self, modal=True)
        dialog.set_program_name("OldDeb Store")
        dialog.set_version(__version__)
        dialog.set_comments(
            "Install and remove applications on OldDeb, a Debian 12 system "
            "for old PCs."
        )
        dialog.set_website("https://qqqqr250.github.io/olddeb/")
        dialog.set_website_label("OldDeb project page")
        dialog.set_logo_icon_name("olddeb-store")
        dialog.set_license_type(Gtk.License.MIT_X11)
        dialog.set_authors(["OldDeb contributors"])
        dialog.run()
        dialog.destroy()


class StoreApp(Gtk.Application):
    def __init__(
        self,
        initial: str | None = None,
        search: str | None = None,
        package: str | None = None,
    ) -> None:
        super().__init__(
            application_id="org.olddeb.Store",
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )
        self.initial = initial
        self.initial_search = search
        self.initial_package = package
        self.window: StoreWindow | None = None

    def do_activate(self) -> None:
        if self.window is None:
            self.window = StoreWindow(self)
            if self.initial == "updates":
                self.window.show_key("updates")
            if self.initial_package:
                package = self.initial_package
                GLib.idle_add(self.window.open_details, package, None)
            if self.initial_search:
                search = self.initial_search
                GLib.idle_add(self.window.set_search, search)
            self.initial = None
            self.initial_search = None
            self.initial_package = None
        self.window.show_all()
        self.window.present()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    initial = None
    search = None
    package = None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("--version", "-V"):
            print(f"olddeb-store {__version__}")
            return 0
        if arg in ("--help", "-h"):
            print(
                "Usage: olddeb-store [--updates] [--search TERM] [PACKAGE]\n"
                "Open the OldDeb Store, optionally on the Updates page, with a\n"
                "search already running, or on a package's details."
            )
            return 0
        if arg == "--updates":
            initial = "updates"
        elif arg == "--search":
            index += 1
            if index >= len(argv):
                print("olddeb-store: --search needs a term", file=sys.stderr)
                return 2
            search = argv[index]
        elif arg.startswith("-"):
            print(f"olddeb-store: unknown option {arg}", file=sys.stderr)
            return 2
        else:
            package = arg
        index += 1

    Gtk.Window.set_default_icon_name("olddeb-store")
    GLib.set_prgname("olddeb-store")
    GLib.set_application_name("OldDeb Store")
    app = StoreApp(initial=initial, search=search, package=package)
    return app.run([sys.argv[0]])
