"""Launcher: a searchable application grid, shown as a centred card."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from .config import LauncherConfig  # noqa: E402

log = logging.getLogger(__name__)

ICON_PIXELS = 48
COLUMNS = 6
CARD_TOP = 72


@dataclass
class AppEntry:
    info: Gio.AppInfo
    key: str
    name: str
    haystack: str


def load_apps() -> list[AppEntry]:
    entries: list[AppEntry] = []
    seen: set[str] = set()
    for info in Gio.AppInfo.get_all():
        try:
            if not info.should_show():
                continue
            name = info.get_display_name() or info.get_name()
        except Exception:
            continue
        if not name:
            continue
        key = info.get_id() or name
        if key in seen:
            continue
        seen.add(key)
        keywords = " ".join(info.get_keywords() or [])
        haystack = " ".join(
            part for part in (name, info.get_generic_name() or "", keywords) if part
        ).casefold()
        entries.append(AppEntry(info=info, key=key, name=name, haystack=haystack))
    entries.sort(key=lambda entry: entry.name.casefold())
    return entries


class Launcher(Gtk.Window):
    def __init__(self, cfg: LauncherConfig) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.cfg = cfg
        self._apps = load_apps()
        self._ordered: list[AppEntry] = list(self._apps)
        self._child_by_key: dict[str, Gtk.FlowBoxChild] = {}

        self.set_name("launcher")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_modal(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        self._build_ui()
        self._place()

        self.connect("key-press-event", self._on_key_press)
        self.connect("focus-out-event", self._on_focus_out)
        self.connect("delete-event", self._on_delete)

    # -- construction --------------------------------------------------

    def _build_ui(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_margin_top(16)
        outer.set_margin_bottom(16)
        outer.set_margin_start(16)
        outer.set_margin_end(16)
        self.add(outer)

        self._search = Gtk.SearchEntry()
        self._search.set_placeholder_text("Search applications…")
        self._search.get_style_context().add_class("launcher-entry")
        self._search.connect("search-changed", self._on_search_changed)
        self._search.connect("activate", self._on_search_activate)
        self._search.connect("key-press-event", self._on_entry_key)
        outer.pack_start(self._search, False, False, 0)

        self._empty = Gtk.Label(label="No applications found")
        self._empty.get_style_context().add_class("launcher-empty")
        self._empty.set_no_show_all(True)
        outer.pack_start(self._empty, False, False, 0)

        self.flow = Gtk.FlowBox()
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flow.set_homogeneous(True)
        self.flow.set_max_children_per_line(COLUMNS)
        self.flow.set_min_children_per_line(COLUMNS)
        self.flow.set_row_spacing(4)
        self.flow.set_column_spacing(4)
        self.flow.connect("child-activated", self._on_child_activated)
        self.flow.connect("key-press-event", self._on_flow_key)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_overlay_scrolling(True)
        scroller.add(self.flow)
        outer.pack_start(scroller, True, True, 0)

        for entry in self._apps:
            child = self._make_child(entry)
            self._child_by_key[entry.key] = child
            self.flow.add(child)

    def _make_child(self, entry: AppEntry) -> Gtk.FlowBoxChild:
        child = Gtk.FlowBoxChild()
        child.app_key = entry.key  # type: ignore[attr-defined]
        child.get_style_context().add_class("launcher-item")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_size_request(96, 96)

        icon = None
        try:
            icon = entry.info.get_icon()
        except Exception:
            icon = None
        if icon is not None:
            image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DIALOG)
        else:
            image = Gtk.Image.new_from_icon_name(
                "application-x-executable", Gtk.IconSize.DIALOG
            )
        image.set_pixel_size(ICON_PIXELS)
        box.pack_start(image, False, False, 0)

        label = Gtk.Label(label=entry.name)
        label.get_style_context().add_class("launcher-label")
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_justify(Gtk.Justification.CENTER)
        label.set_max_width_chars(16)
        label.set_lines(2)
        box.pack_start(label, False, False, 0)

        child.add(box)
        return child

    def _place(self) -> None:
        geo = self.get_screen().get_monitor_geometry(0)
        width = min(int(self.cfg.width), max(360, geo.width - 80))
        height = min(int(self.cfg.height), max(240, geo.height - 160))
        self.set_default_size(width, height)
        self.move(geo.x + (geo.width - width) // 2, geo.y + CARD_TOP)

    # -- visibility ----------------------------------------------------

    def toggle(self) -> None:
        if self.get_visible():
            self.hide()
        else:
            self.open()

    def open(self) -> None:
        self._search.set_text("")
        self._apply_filter("")
        self.show_all()
        self.present()
        self._search.grab_focus()
        # present() may not have made the window active yet; retry once the
        # main loop has processed the map/focus round trip.
        GLib.idle_add(self._focus_search)

    def _focus_search(self) -> bool:
        if self.get_visible():
            self._search.grab_focus()
        return False

    def _on_delete(self, *_args) -> bool:
        self.hide()
        return True

    def _on_focus_out(self, *_args) -> bool:
        GLib.timeout_add(120, self._hide_if_inactive)
        return False

    def _hide_if_inactive(self) -> bool:
        if self.get_visible() and not self.is_active():
            self.hide()
        return False

    # -- filtering -----------------------------------------------------

    def _apply_filter(self, query: str) -> None:
        needle = query.strip().casefold()
        if needle:
            ordered = [entry for entry in self._apps if needle in entry.haystack]
            # Prefix matches on the visible name beat substring matches, which
            # beat matches that only hit keywords or the generic name. Without
            # this, searching "thun" puts "Bulk Rename" above "Thunar".
            ordered.sort(
                key=lambda entry: (self._score(entry.name, needle), entry.name.casefold())
            )
        else:
            ordered = list(self._apps)
        self._ordered = ordered

        # FlowBox does not support reordering or reliable post-filter
        # selection, so the grid is rebuilt in ranked order. Widgets are
        # cached, so this is a reparent rather than a reconstruct.
        for child in self.flow.get_children():
            self.flow.remove(child)
        for entry in ordered:
            self.flow.add(self._child_by_key[entry.key])
        self.flow.show_all()

        self._empty.set_visible(not ordered)
        if ordered:
            GLib.idle_add(self._select, self._child_by_key[ordered[0].key])
        else:
            self.flow.unselect_all()

    def _select(self, child: Gtk.FlowBoxChild) -> bool:
        self.flow.select_child(child)
        return False

    @staticmethod
    def _score(name: str, needle: str) -> int:
        folded = name.casefold()
        if folded.startswith(needle):
            return 0
        if needle in folded:
            return 1
        return 2

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._apply_filter(entry.get_text())

    # -- keyboard ------------------------------------------------------

    def _on_key_press(self, _window, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        return False

    def _on_entry_key(self, _entry, event) -> bool:
        if event.keyval in (Gdk.KEY_Down, Gdk.KEY_Tab):
            self.flow.grab_focus()
            return True
        return False

    def _on_flow_key(self, _flow, event) -> bool:
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._activate_selected()
            return True
        if event.keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        return False

    def _on_search_activate(self, _entry) -> None:
        self._activate_selected()

    def _on_child_activated(self, _flow, child) -> None:
        self._launch(child.app_key)  # type: ignore[attr-defined]

    def _activate_selected(self) -> None:
        selected = self.flow.get_selected_children()
        if selected:
            key = selected[0].app_key  # type: ignore[attr-defined]
            if any(entry.key == key for entry in self._ordered):
                self._launch(key)
                return
        if self._ordered:
            self._launch(self._ordered[0].key)

    # -- launching -----------------------------------------------------

    def _launch(self, key: str) -> None:
        entry = next((e for e in self._apps if e.key == key), None)
        if entry is None:
            return
        try:
            context = Gdk.AppLaunchContext()
            context.set_timestamp(Gtk.get_current_event_time())
            entry.info.launch([], context)
        except Exception:
            log.exception("could not launch %s", entry.name)
        self.hide()
