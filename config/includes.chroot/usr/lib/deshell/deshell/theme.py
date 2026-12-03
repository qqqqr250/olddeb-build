"""CSS generation and installation.

GTK3 styles everything through CSS; keeping the palette in one template means
the config file can recolour the whole shell without touching widget code.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from .config import ThemeConfig  # noqa: E402

CSS_TEMPLATE = """\
#panel {{
    background-color: {background};
    color: {foreground};
    font-family: "{font_family}";
    font-size: {font_size};
    border-bottom: 1px solid {border};
}}

#panel.bottom {{
    border-bottom: none;
    border-top: 1px solid {border};
}}

.panel-module {{
    padding: 0 6px;
}}

/* Flat, theme-independent buttons. Adwaita's gradients and shadows are
   explicitly cleared so the bar keeps a single visual language. */
.panel-button {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {foreground};
    padding: 1px 8px;
    min-height: 0;
    min-width: 0;
    border-radius: 8px;
}}

.panel-button:hover {{
    background-color: rgba(255, 255, 255, 0.08);
}}

.panel-button:active {{
    background-color: rgba(255, 255, 255, 0.14);
}}

#launcher-button {{
    padding: 3px 8px;
}}

.ws-pill {{
    font-size: 9pt;
    font-weight: 600;
    padding: 1px 9px;
    color: {muted};
}}

.ws-pill.active {{
    background-color: {accent};
    color: #0e1016;
}}

.task-button {{
    padding: 1px 8px;
}}

.task-button.active {{
    background-color: {accent_soft};
}}

.task-button.minimized {{
    opacity: 0.55;
}}

#clock {{
    color: {foreground};
    font-weight: 500;
}}

#launcher {{
    /* Opaque rather than translucent: without a blur-behind compositor,
       alpha here only leaks hard window edges through the card. */
    background-color: #181a20;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 16px;
}}

.launcher-entry {{
    background-color: rgba(255, 255, 255, 0.06);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    padding: 8px 12px;
    color: {foreground};
    min-height: 0;
}}

.launcher-entry:focus {{
    border-color: {accent};
}}

.launcher-item {{
    border-radius: 12px;
    padding: 8px 4px;
}}

.launcher-item:hover {{
    background-color: rgba(255, 255, 255, 0.06);
}}

.launcher-item:selected {{
    background-color: {accent_soft};
}}

.launcher-label {{
    font-size: 9pt;
    color: {foreground};
}}

.launcher-empty {{
    color: {muted};
    font-size: 10pt;
    padding: 10px 4px;
}}

/* Status indicators: battery, volume and the power button. */
.indicator {{
    padding: 0 6px;
    color: {foreground};
}}

.indicator-value {{
    font-size: 9pt;
    color: {foreground};
}}

#volume-button,
#power-button {{
    padding: 3px 6px;
}}

/* Popup surface shared by volume and power. The window itself stays
   transparent so the rounded card keeps transparent corners. */
#volume-popup,
#power-popup {{
    background-color: transparent;
}}

.popup-card {{
    background-color: #181a20;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    padding: 10px;
}}

.popup-card button {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {foreground};
}}

.power-item {{
    padding: 8px 10px;
    border-radius: 8px;
}}

.power-item:hover {{
    background-color: rgba(255, 255, 255, 0.08);
}}

.power-danger {{
    color: #f7768e;
}}

.popup-card scale trough {{
    background-color: rgba(255, 255, 255, 0.14);
    border-radius: 4px;
    min-height: 6px;
}}

.popup-card scale highlight {{
    background-color: {accent};
    border-radius: 4px;
}}

.popup-card scale slider {{
    background-color: #e6e8ee;
    background-image: none;
    border: none;
    box-shadow: none;
    min-width: 14px;
    min-height: 14px;
    border-radius: 7px;
}}

/* Notification toasts: one override-redirect window per toast. */
#notification-window {{
    background-color: transparent;
}}

.notification-card {{
    background-color: #1c1e26;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 14px;
    padding: 12px 14px;
}}

.notification-card.critical {{
    border-left: 3px solid #f7768e;
}}

.notification-card button {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {foreground};
    min-height: 0;
    min-width: 0;
}}

.notification-app {{
    color: {muted};
    font-size: 9pt;
    font-weight: 600;
}}

.notification-summary {{
    color: {foreground};
    font-size: 10.5pt;
    font-weight: 600;
}}

.notification-body {{
    color: {muted};
    font-size: 10pt;
}}

.notification-close {{
    padding: 0 5px;
    border-radius: 6px;
    color: {muted};
}}

.notification-close:hover {{
    background-color: rgba(255, 255, 255, 0.10);
    color: {foreground};
}}

.notification-action {{
    padding: 4px 10px;
    border-radius: 8px;
    color: {accent};
    background-color: {accent_weak};
}}

.notification-action:hover {{
    background-color: {accent_soft};
}}
"""


def parse_colour(hex_colour: str, fallback: tuple[int, int, int] = (122, 162, 247)) -> tuple[int, int, int]:
    """Turn ``#rrggbb`` or ``#rgb`` into an ``(r, g, b)`` tuple of 0-255 ints."""
    value = (hex_colour or "").lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    try:
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except (ValueError, IndexError):
        return fallback


def _rgba(hex_colour: str, alpha: float) -> str:
    red, green, blue = parse_colour(hex_colour)
    return f"rgba({red}, {green}, {blue}, {alpha})"


def build_css(theme: ThemeConfig) -> str:
    return CSS_TEMPLATE.format(
        accent=theme.accent,
        accent_soft=_rgba(theme.accent, 0.20),
        accent_weak=_rgba(theme.accent, 0.14),
        background=theme.background,
        foreground=theme.foreground,
        muted=theme.muted,
        border=theme.border,
        font_family=theme.font_family,
        font_size=theme.font_size,
    )


def install(screen, theme: ThemeConfig) -> Gtk.CssProvider:
    provider = Gtk.CssProvider()
    provider.load_from_data(build_css(theme).encode("utf-8"))
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    return provider
