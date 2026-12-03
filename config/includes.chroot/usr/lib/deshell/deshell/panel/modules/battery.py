"""Battery indicator backed by /sys/class/power_supply.

The parsing is a pure function so it can be tested against a fake sysfs tree
without a battery or a display.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

log = logging.getLogger(__name__)

UPDATE_SECONDS = 30

LEVELS = (
    (90, "battery-full-symbolic"),
    (65, "battery-good-symbolic"),
    (35, "battery-low-symbolic"),
    (15, "battery-caution-symbolic"),
    (0, "battery-empty-symbolic"),
)


@dataclass(frozen=True)
class BatteryState:
    capacity: int
    status: str
    seconds_left: int | None = None


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _read_number(path: Path) -> float | None:
    value = _read(path)
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _seconds_left(entry: Path, status: str) -> int | None:
    if status != "Discharging":
        return None
    energy = _read_number(entry / "energy_now")
    power = _read_number(entry / "power_now")
    if energy and power:
        return int(energy / power * 3600)
    charge = _read_number(entry / "charge_now")
    current = _read_number(entry / "current_now")
    if charge and current:
        return int(charge / current * 3600)
    return None


def read_battery(base: str | Path = "/sys/class/power_supply") -> BatteryState | None:
    """Return the first usable battery, or None if there is none."""
    root = Path(base)
    if not root.is_dir():
        return None
    for entry in sorted(root.glob("BAT*")):
        present = _read(entry / "present")
        if present == "0":
            continue
        capacity = _read_number(entry / "capacity")
        if capacity is None:
            continue
        status = _read(entry / "status") or "Unknown"
        return BatteryState(
            capacity=max(0, min(100, int(capacity))),
            status=status,
            seconds_left=_seconds_left(entry, status),
        )
    return None


def icon_name(state: BatteryState) -> str:
    for threshold, name in LEVELS:
        if state.capacity >= threshold:
            break
    else:
        name = "battery-empty-symbolic"
    if state.status == "Charging":
        charging = name.replace("-symbolic", "-charging-symbolic")
        if Gtk.IconTheme.get_default().has_icon(charging):
            return charging
    return name


def _format_time(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes = remainder // 60
    return f"{hours}h {minutes:02d}m"


class Battery(Gtk.Box):
    def __init__(self, panel) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.set_valign(Gtk.Align.CENTER)
        self.get_style_context().add_class("indicator")
        self.set_no_show_all(True)

        self._icon = Gtk.Image()
        self._label = Gtk.Label()
        self._label.get_style_context().add_class("indicator-value")
        self.pack_start(self._icon, False, False, 0)
        self.pack_start(self._label, False, False, 0)

        self._refresh()
        GLib.timeout_add_seconds(UPDATE_SECONDS, self._refresh)

    def _refresh(self) -> bool:
        state = read_battery()
        if state is None:
            # no_show_all also blocks our own show_all(), so toggle it back.
            self.set_no_show_all(True)
            self.hide()
            return True

        self.set_no_show_all(False)
        self.show_all()
        self._icon.set_from_icon_name(icon_name(state), Gtk.IconSize.MENU)
        self._label.set_text(f"{state.capacity}%")

        detail = state.status
        if state.seconds_left:
            detail = f"{state.status}, {_format_time(state.seconds_left)} left"
        self.set_tooltip_text(f"Battery {state.capacity}% — {detail}")
        return True
