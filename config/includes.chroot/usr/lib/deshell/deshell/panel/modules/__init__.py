"""Module registry.

A module is any Gtk.Widget with a constructor taking the panel. Keeping the
registry here means config files refer to stable names and new modules can be
added without editing the panel.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from .battery import Battery  # noqa: E402
from .clock import Clock  # noqa: E402
from .launcher import LauncherButton  # noqa: E402
from .power import PowerButton  # noqa: E402
from .tasklist import TaskList  # noqa: E402
from .tray import Tray  # noqa: E402
from .volume import Volume  # noqa: E402
from .workspaces import Workspaces  # noqa: E402

log = logging.getLogger(__name__)

BUILTIN = {
    "battery": Battery,
    "clock": Clock,
    "launcher": LauncherButton,
    "power": PowerButton,
    "tasklist": TaskList,
    "tray": Tray,
    "volume": Volume,
    "workspaces": Workspaces,
}


def build(name: str, panel) -> Gtk.Widget | None:
    factory = BUILTIN.get(name)
    if factory is None:
        log.warning("unknown panel module %r, skipping", name)
        return None
    try:
        return factory(panel)
    except Exception:
        log.exception("module %r failed to build", name)
        return None
