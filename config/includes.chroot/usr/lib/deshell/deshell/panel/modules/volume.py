"""Volume indicator and slider popover, driven by ``pactl``.

``pactl subscribe`` runs in a daemon thread and posts refreshes onto the GTK
main loop, so changes made by other apps show up without polling.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ..popup import PanelPopup  # noqa: E402

log = logging.getLogger(__name__)

VOLUME_RE = re.compile(r"(\d+)%")
MUTE_RE = re.compile(r"Mute:\s*(yes|no)", re.IGNORECASE)

POLL_SECONDS = 15
DEBOUNCE_MS = 150


def parse_volume(text: str) -> int | None:
    match = VOLUME_RE.search(text)
    return int(match.group(1)) if match else None


def parse_mute(text: str) -> bool | None:
    match = MUTE_RE.search(text)
    if match is None:
        return None
    return match.group(1).lower() == "yes"


def _pactl(*args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(
            ["pactl", *args], capture_output=True, text=True, timeout=3
        )
    except (OSError, subprocess.TimeoutExpired):
        log.debug("pactl %s failed", args, exc_info=True)
        return None


def read_volume() -> tuple[int, bool] | None:
    volume = _pactl("get-sink-volume", "@DEFAULT_SINK@")
    mute = _pactl("get-sink-mute", "@DEFAULT_SINK@")
    if volume is None or mute is None:
        return None
    if volume.returncode != 0 or mute.returncode != 0:
        return None
    percent = parse_volume(volume.stdout)
    muted = parse_mute(mute.stdout)
    if percent is None or muted is None:
        return None
    return percent, muted


def set_volume(percent: int) -> None:
    _pactl("set-sink-volume", "@DEFAULT_SINK@", f"{max(0, min(150, percent))}%")


def toggle_mute() -> None:
    _pactl("set-sink-mute", "@DEFAULT_SINK@", "toggle")


def icon_name(percent: int, muted: bool) -> str:
    if muted or percent == 0:
        return "audio-volume-muted-symbolic"
    if percent < 34:
        return "audio-volume-low-symbolic"
    if percent < 67:
        return "audio-volume-medium-symbolic"
    return "audio-volume-high-symbolic"


class Volume(Gtk.Button):
    def __init__(self, panel) -> None:
        super().__init__()
        self.get_style_context().add_class("panel-button")
        self.get_style_context().add_class("indicator")
        self.set_name("volume-button")
        self.set_can_focus(False)
        self.set_tooltip_text("Volume")

        self._percent = 0
        self._muted = False
        self._updating = False
        self._pending: int | None = None
        self._apply_id: int | None = None
        self._refresh_idle: int | None = None

        self._icon = Gtk.Image.new_from_icon_name(
            "audio-volume-muted-symbolic", Gtk.IconSize.MENU
        )
        self._label = Gtk.Label(label="--")
        self._label.get_style_context().add_class("indicator-value")
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        content.pack_start(self._icon, False, False, 0)
        content.pack_start(self._label, False, False, 0)
        self.add(content)

        self._popup = self._build_popup()
        self.connect("clicked", lambda *_: self._popup.toggle())

        if shutil.which("pactl") is None:
            log.warning("pactl not found, hiding volume indicator")
            self.set_no_show_all(True)
            self.hide()
            return

        self._refresh()
        self._start_watcher()
        GLib.timeout_add_seconds(POLL_SECONDS, self._refresh)

    # -- UI ------------------------------------------------------------

    def _build_popup(self) -> PanelPopup:
        popup = PanelPopup(self, "volume-popup")

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("popup-card")
        card.set_size_request(240, -1)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._mute_button = Gtk.Button()
        self._mute_button.set_relief(Gtk.ReliefStyle.NONE)
        self._mute_button.set_can_focus(False)
        self._mute_button.set_image(
            Gtk.Image.new_from_icon_name(
                "audio-volume-muted-symbolic", Gtk.IconSize.BUTTON
            )
        )
        self._mute_button.connect("clicked", self._on_mute)
        row.pack_start(self._mute_button, False, False, 0)

        self._scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self._scale.set_draw_value(False)
        self._scale.set_hexpand(True)
        self._scale.connect("value-changed", self._on_scale)
        row.pack_start(self._scale, True, True, 0)

        self._popover_label = Gtk.Label(label="--%")
        self._popover_label.get_style_context().add_class("indicator-value")
        row.pack_start(self._popover_label, False, False, 0)

        card.pack_start(row, False, False, 0)
        popup.set_card(card)
        # Never map the popup at build time; popup() does that on click.
        card.show_all()
        return popup

    # -- refresh -------------------------------------------------------

    def _refresh(self) -> bool:
        self._refresh_idle = None
        state = read_volume()
        if state is None:
            return True
        percent, muted = state
        self._percent, self._muted = percent, muted

        self._updating = True
        self._scale.set_value(percent)
        self._updating = False

        self._popover_label.set_text(f"{percent}%")
        self._icon.set_from_icon_name(icon_name(percent, muted), Gtk.IconSize.MENU)
        self._label.set_text("Muted" if muted else f"{percent}%")
        self._mute_button.set_image(
            Gtk.Image.new_from_icon_name(
                "audio-volume-muted-symbolic" if muted else "audio-volume-high-symbolic",
                Gtk.IconSize.BUTTON,
            )
        )
        suffix = " (muted)" if muted else ""
        self.set_tooltip_text(f"Volume {percent}%{suffix}")
        return True

    def _schedule_refresh(self) -> bool:
        if self._refresh_idle is None:
            self._refresh_idle = GLib.idle_add(self._refresh)
        return False

    # -- actions -------------------------------------------------------

    def _on_scale(self, scale: Gtk.Scale) -> None:
        if self._updating:
            return
        value = int(scale.get_value())
        self._popover_label.set_text(f"{value}%")
        self._pending = value
        if self._apply_id is not None:
            GLib.source_remove(self._apply_id)
        self._apply_id = GLib.timeout_add(DEBOUNCE_MS, self._apply_volume)

    def _apply_volume(self) -> bool:
        self._apply_id = None
        if self._pending is not None:
            set_volume(self._pending)
            self._pending = None
        return False

    def _on_mute(self, *_args) -> None:
        toggle_mute()
        self._refresh()

    # -- events --------------------------------------------------------

    def _start_watcher(self) -> None:
        threading.Thread(target=self._watch, name="deshell-volume", daemon=True).start()

    def _watch(self) -> None:
        try:
            proc = subprocess.Popen(
                ["pactl", "subscribe"],
                stdout=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            for line in proc.stdout:
                if "sink" in line:
                    GLib.idle_add(self._schedule_refresh)
        except Exception:
            log.debug("pactl subscribe ended", exc_info=True)
