"""Configuration: dataclass defaults, a TOML file, and first-run bootstrap.

Python 3.11+ ships ``tomllib``, so reading needs no dependency. We write the
default file by hand rather than pulling in a TOML writer.
"""

from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass, field, is_dataclass
from pathlib import Path

log = logging.getLogger(__name__)

CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
DEFAULT_PATH = CONFIG_HOME / "deshell" / "config.toml"


@dataclass
class PanelConfig:
    position: str = "top"  # "top" or "bottom"
    height: int = 34
    margin: int = 0  # outer gap; 0 means edge to edge
    left: list[str] = field(default_factory=lambda: ["launcher", "workspaces"])
    center: list[str] = field(default_factory=lambda: ["tasklist"])
    right: list[str] = field(
        default_factory=lambda: ["volume", "battery", "tray", "clock", "power"]
    )


@dataclass
class ThemeConfig:
    accent: str = "#7aa2f7"
    background: str = "rgba(18, 18, 20, 0.86)"
    foreground: str = "#d8dae0"
    muted: str = "#8b8f9a"
    border: str = "rgba(255, 255, 255, 0.06)"
    font_family: str = "Sans"
    font_size: str = "10.5pt"


@dataclass
class LauncherConfig:
    hotkey: str = "<Super>space"
    width: int = 720
    height: int = 520


@dataclass
class DesktopConfig:
    wallpaper: str = ""  # empty means the generated gradient
    top_color: str = "#232a3a"
    bottom_color: str = "#0f1218"


@dataclass
class NotificationsConfig:
    enabled: bool = True
    timeout: int = 6000  # milliseconds used when the client sends -1
    max_visible: int = 3


@dataclass
class ShellConfig:
    panel: PanelConfig = field(default_factory=PanelConfig)
    theme: ThemeConfig = field(default_factory=ThemeConfig)
    launcher: LauncherConfig = field(default_factory=LauncherConfig)
    desktop: DesktopConfig = field(default_factory=DesktopConfig)
    notifications: NotificationsConfig = field(
        default_factory=NotificationsConfig
    )


DEFAULT_TOML = """\
# deshell configuration
# Rewritten with defaults on first run; edits are picked up on restart.

[panel]
position = "top"      # "top" or "bottom"
height = 34
margin = 0
left = ["launcher", "workspaces"]
center = ["tasklist"]
right = ["volume", "battery", "tray", "clock", "power"]

[theme]
accent = "#7aa2f7"
background = "rgba(18, 18, 20, 0.86)"
foreground = "#d8dae0"
muted = "#8b8f9a"
border = "rgba(255, 255, 255, 0.06)"
font_family = "Sans"
font_size = "10.5pt"

[launcher]
hotkey = "<Super>space"
width = 720
height = 520

[desktop]
# Leave empty to use the generated gradient.
wallpaper = ""
top_color = "#232a3a"
bottom_color = "#0f1218"

[notifications]
enabled = true
timeout = 6000        # ms used when a client asks for the server default
max_visible = 3
"""


def _merge(obj, data: dict, prefix: str = "") -> None:
    for key, value in data.items():
        if not hasattr(obj, key):
            log.warning("unknown config key %s%s", prefix, key)
            continue
        current = getattr(obj, key)
        if is_dataclass(current) and isinstance(value, dict):
            _merge(current, value, f"{prefix}{key}.")
        elif isinstance(value, list):
            setattr(obj, key, [str(item) for item in value])
        else:
            setattr(obj, key, value)


def _validate(cfg: ShellConfig) -> None:
    panel = cfg.panel
    if panel.position not in ("top", "bottom"):
        log.warning("panel.position %r is invalid, using 'top'", panel.position)
        panel.position = "top"
    panel.height = max(24, min(96, int(panel.height)))
    panel.margin = max(0, int(panel.margin))
    cfg.launcher.width = max(360, int(cfg.launcher.width))
    cfg.launcher.height = max(240, int(cfg.launcher.height))
    cfg.notifications.timeout = max(0, int(cfg.notifications.timeout))
    cfg.notifications.max_visible = max(1, int(cfg.notifications.max_visible))


def load_config(path: str | os.PathLike | None = None) -> ShellConfig:
    """Load config, writing defaults when no file exists yet."""
    target = Path(path) if path else DEFAULT_PATH
    cfg = ShellConfig()

    if target.exists():
        try:
            with target.open("rb") as fh:
                _merge(cfg, tomllib.load(fh))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            log.error("could not read %s: %s (using defaults)", target, exc)
    else:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(DEFAULT_TOML, encoding="utf-8")
            log.info("wrote default config to %s", target)
        except OSError as exc:
            log.warning("could not write default config to %s: %s", target, exc)

    _validate(cfg)
    return cfg
