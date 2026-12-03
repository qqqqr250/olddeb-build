"""Desktop surface: the wallpaper layer that sits behind every window.

A DESKTOP-type window is the EWMH-sanctioned way to own the background; the
window manager keeps it below normal windows and on every workspace. We paint
it ourselves with Cairo so a wallpaper image and the generated gradient share
one code path.
"""

from __future__ import annotations

import logging
from pathlib import Path

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gtk  # noqa: E402

from .config import DesktopConfig, ThemeConfig  # noqa: E402
from .theme import parse_colour  # noqa: E402

log = logging.getLogger(__name__)


class Desktop(Gtk.Window):
    def __init__(self, cfg: DesktopConfig, theme: ThemeConfig) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.cfg = cfg
        self._accent = tuple(c / 255.0 for c in parse_colour(theme.accent))
        self._top = tuple(c / 255.0 for c in parse_colour(cfg.top_color, (35, 42, 58)))
        self._bottom = tuple(
            c / 255.0 for c in parse_colour(cfg.bottom_color, (15, 18, 24))
        )
        self._pixbuf = self._load_wallpaper(cfg.wallpaper)

        self.set_name("desktop")
        self.set_title("deshell desktop")
        self.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_keep_below(True)
        self.set_app_paintable(True)

        self.connect("draw", self._on_draw)
        screen = self.get_screen()
        screen.connect("monitors-changed", self._on_monitors_changed)
        self.stick()
        self._place()

    # -- setup ---------------------------------------------------------

    def _load_wallpaper(self, path: str) -> GdkPixbuf.Pixbuf | None:
        if not path:
            return None
        target = Path(path).expanduser()
        if not target.is_file():
            log.warning("wallpaper %s does not exist, using gradient", target)
            return None
        try:
            return GdkPixbuf.Pixbuf.new_from_file(str(target))
        except Exception:
            log.exception("could not load wallpaper %s", target)
            return None

    def _place(self) -> None:
        geo = self.get_screen().get_monitor_geometry(0)
        self.set_default_size(max(1, geo.width), max(1, geo.height))
        self.move(geo.x, geo.y)

    def _on_monitors_changed(self, *_args) -> None:
        self._place()
        self.queue_draw()

    # -- painting ------------------------------------------------------

    def _on_draw(self, widget, cr) -> bool:
        alloc = widget.get_allocation()
        width, height = alloc.width, alloc.height
        if width <= 0 or height <= 0:
            return False
        cr.save()
        if self._pixbuf is not None:
            self._draw_wallpaper(cr, width, height)
        else:
            self._draw_gradient(cr, width, height)
        cr.restore()
        return False

    def _draw_gradient(self, cr, width: int, height: int) -> None:
        gradient = cairo.LinearGradient(0, 0, 0, height)
        gradient.add_color_stop_rgb(0, *self._top)
        gradient.add_color_stop_rgb(1, *self._bottom)
        cr.set_source(gradient)
        cr.paint()

        # A soft accent glow keeps the background from looking like a flat
        # rectangle without needing a wallpaper file.
        radius = max(width, height) * 0.6
        glow = cairo.RadialGradient(
            width * 0.78, height * 0.02, 0, width * 0.78, height * 0.02, radius
        )
        glow.add_color_stop_rgba(0, *self._accent, 0.16)
        glow.add_color_stop_rgba(1, *self._accent, 0.0)
        cr.set_source(glow)
        cr.paint()

    def _draw_wallpaper(self, cr, width: int, height: int) -> None:
        pixbuf = self._pixbuf
        pw, ph = pixbuf.get_width(), pixbuf.get_height()
        if pw <= 0 or ph <= 0:
            self._draw_gradient(cr, width, height)
            return
        # Cover-fit: scale until both axes are filled, then centre-crop.
        scale = max(width / pw, height / ph)
        draw_w = pw * scale
        draw_h = ph * scale
        cr.translate((width - draw_w) / 2.0, (height - draw_h) / 2.0)
        cr.scale(draw_w / pw, draw_h / ph)
        Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
        cr.paint()
