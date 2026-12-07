"""The pages of the OldDeb control center."""

from __future__ import annotations

import os
import socket
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import system  # noqa: E402

OK = Gtk.MessageType.INFO
ERROR = Gtk.MessageType.ERROR


def section(text: str) -> Gtk.Label:
    label = Gtk.Label(xalign=0)
    label.set_markup(f"<b>{GLib.markup_escape_text(text)}</b>")
    label.set_margin_top(6)
    return label


def hint(text: str) -> Gtk.Label:
    label = Gtk.Label(xalign=0, label=text)
    label.set_line_wrap(True)
    label.get_style_context().add_class("dim-label")
    return label


def message() -> Gtk.Label:
    label = Gtk.Label(xalign=0)
    label.set_line_wrap(True)
    label.set_selectable(True)
    return label


def set_message(label: Gtk.Label, text: str, error: bool = False) -> None:
    color = "#c0392b" if error else "#2d7d46"
    label.set_markup(
        f'<span foreground="{color}">{GLib.markup_escape_text(text)}</span>'
    )


def row(label: str, control: Gtk.Widget, detail: str = "", width: int = 280) -> Gtk.Box:
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    text.pack_start(Gtk.Label(label=label, xalign=0), False, False, 0)
    if detail:
        text.pack_start(hint(detail), False, False, 0)
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    box.pack_start(text, True, True, 0)
    if width:
        control.set_size_request(width, -1)
    box.pack_end(control, False, False, 0)
    return box


class Page(Gtk.ScrolledWindow):
    def __init__(self) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.box.set_margin_start(22)
        self.box.set_margin_end(22)
        self.box.set_margin_top(18)
        self.box.set_margin_bottom(22)
        Gtk.ScrolledWindow.add(self, self.box)

    def pack(self, widget: Gtk.Widget, **kwargs) -> None:
        self.box.pack_start(widget, kwargs.get("expand", False), True, 0)


# --------------------------------------------------------------------------
# language


class LanguagePage(Page):
    def __init__(self) -> None:
        super().__init__()
        self.pack(section("Language and keyboard"))
        self.pack(
            hint(
                "OldDeb includes every Debian locale. Choose the language used "
                "by the desktop, console and applications, and the keyboard "
                "layout for this machine."
            )
        )

        self.locale = Gtk.ComboBoxText()
        self.locale.set_size_request(280, -1)
        self.pack(row("Language", self.locale, "Locale, for example de_DE.UTF-8"))

        self.layout = Gtk.ComboBoxText()
        self.pack(row("Keyboard", self.layout, "XKB layout, for example de or gb"))

        self.apply_button = Gtk.Button(label="Apply Language && Keyboard")
        self.apply_button.set_halign(Gtk.Align.END)
        self.apply_button.connect("clicked", self._apply)
        self.pack(self.apply_button)

        self.status = message()
        self.pack(self.status)
        self.pack(
            hint(
                "The language is used by the next login; the keyboard layout "
                "also applies to the current session immediately. The same "
                "settings can be changed in a terminal with olddeb-language."
            )
        )
        self.refresh()

    def refresh(self) -> None:
        locales = system.list_locales()
        self.locale.remove_all()
        for name in locales:
            self.locale.append_text(name)
        current = system.current_locale()
        index = 0
        for i, name in enumerate(locales):
            if name.lower() == current.lower():
                index = i
                break
        if locales:
            self.locale.set_active(index)

        layouts = system.list_layouts()
        self.layout.remove_all()
        for name in layouts:
            self.layout.append_text(name)
        current_layout = system.current_layout()
        index = 0
        for i, name in enumerate(layouts):
            if name == current_layout:
                index = i
                break
        if layouts:
            self.layout.set_active(index)

    def _apply(self, _button) -> None:
        locale = self.locale.get_active_text()
        layout = self.layout.get_active_text()
        if not locale or not layout:
            set_message(self.status, "Choose a language and a keyboard layout.", True)
            return
        set_message(self.status, "Waiting for authentication…")
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        code, _out, err = system.pkexec(["olddeb-language", locale, layout])
        if code != 0:
            set_message(self.status, err or "Could not change the language.", True)
            return
        system.run(["setxkbmap", "-layout", layout], timeout=5)
        set_message(
            self.status,
            f"Set to {locale} with the {layout} keyboard. "
            "Log out and back in to use the new language.",
        )


# --------------------------------------------------------------------------
# appearance


class AppearancePage(Page):
    def __init__(self) -> None:
        super().__init__()
        cfg = system.deshell_config()
        theme = cfg.get("theme", {}) if isinstance(cfg.get("theme"), dict) else {}
        panel = cfg.get("panel", {}) if isinstance(cfg.get("panel"), dict) else {}
        desktop = (
            cfg.get("desktop", {}) if isinstance(cfg.get("desktop"), dict) else {}
        )

        self.pack(section("Wallpaper"))
        self.pack(
            hint(
                "Pick a picture, or keep the generated dark gradient. "
                "Images are shown scaled and cropped to the screen."
            )
        )
        self.wallpaper = Gtk.FileChooserButton(title="Choose a wallpaper")
        self.wallpaper.set_local_only(True)
        image_filter = Gtk.FileFilter()
        image_filter.set_name("Images")
        image_filter.add_mime_type("image/*")
        self.wallpaper.add_filter(image_filter)
        self.wallpaper.connect("file-set", self._preview)
        self.pack(row("Picture", self.wallpaper))

        self.preview = Gtk.Image()
        self.preview.set_size_request(320, 180)
        self.preview.set_halign(Gtk.Align.START)
        self.pack(self.preview)

        self.clear_button = Gtk.Button(label="Use the Generated Gradient")
        self.clear_button.set_halign(Gtk.Align.START)
        self.clear_button.connect("clicked", self._clear_wallpaper)
        self.pack(self.clear_button)

        self.pack(section("Panel and colours"))
        self.accent = Gtk.ColorButton()
        self.accent.set_use_alpha(False)
        self.pack(row("Accent colour", self.accent, "Workspace and selection colour"))

        self.position = Gtk.ComboBoxText()
        self.position.append_text("top")
        self.position.append_text("bottom")
        self.pack(row("Panel position", self.position))

        self.height = Gtk.SpinButton.new_with_range(24, 96, 1)
        self.pack(row("Panel height", self.height, "Pixels"))

        self.font_size = Gtk.SpinButton.new_with_range(7, 20, 0.5)
        self.font_size.set_digits(1)
        self.pack(row("Panel font size", self.font_size, "Points"))

        save = Gtk.Button(label="Save Appearance")
        save.connect("clicked", self._save)
        logout = Gtk.Button(label="Log Out to Apply…")
        logout.connect("clicked", lambda _b: self._offer_logout())
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.set_halign(Gtk.Align.END)
        buttons.pack_start(logout, False, False, 0)
        buttons.pack_end(save, False, False, 0)
        self.pack(buttons)

        self.status = message()
        self.pack(self.status)
        self.pack(
            hint(
                "Appearance is read when the desktop starts. Log out and back "
                "in to apply it."
            )
        )

        if isinstance(desktop.get("wallpaper"), str) and desktop["wallpaper"]:
            self.wallpaper.set_filename(desktop["wallpaper"])
            self._preview(self.wallpaper)
        else:
            self.preview.set_from_icon_name("preferences-desktop-wallpaper", 6)

        accent = theme.get("accent", "#7aa2f7")
        rgba = Gdk.RGBA()
        if rgba.parse(accent):
            self.accent.set_rgba(rgba)
        position = panel.get("position", "top")
        self.position.set_active(0 if position != "bottom" else 1)
        self.height.set_value(float(panel.get("height", 34)))
        size = str(theme.get("font_size", "10.5pt")).rstrip("pt")
        try:
            self.font_size.set_value(float(size))
        except ValueError:
            self.font_size.set_value(10.5)

    def _preview(self, _chooser=None) -> None:
        path = self.wallpaper.get_filename()
        if not path:
            return
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 320, 180, False)
            self.preview.set_from_pixbuf(pixbuf)
        except Exception:
            self.preview.set_from_icon_name("image-missing", 6)

    def _clear_wallpaper(self, _button) -> None:
        self.wallpaper.unselect_all()
        self.preview.set_from_icon_name("preferences-desktop-wallpaper", 6)

    def _save(self, _button) -> None:
        wallpaper = self.wallpaper.get_filename() or ""
        rgba = self.accent.get_rgba()
        accent = "#%02x%02x%02x" % (
            round(rgba.red * 255),
            round(rgba.green * 255),
            round(rgba.blue * 255),
        )
        position = self.position.get_active_text() or "top"
        try:
            system.update_deshell_config(
                {
                    "desktop": {"wallpaper": wallpaper},
                    "theme": {
                        "accent": accent,
                        "font_size": f"{self.font_size.get_value():.1f}pt",
                    },
                    "panel": {
                        "position": position,
                        "height": int(self.height.get_value()),
                    },
                }
            )
        except OSError as exc:
            set_message(self.status, f"Could not save: {exc}", True)
            return
        set_message(
            self.status,
            "Saved. Log out and back in to apply the wallpaper and panel changes.",
        )

    def _offer_logout(self) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self.get_toplevel(),
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text="Log out now?",
        )
        dialog.format_secondary_text(
            "The desktop restarts with the new appearance after you log in again."
        )
        dialog.add_button("Later", Gtk.ResponseType.CANCEL)
        dialog.add_button("Log Out", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return
        session = os.environ.get("XDG_SESSION_ID", "")
        if session:
            system.run(["loginctl", "terminate-session", session], timeout=10)
        else:
            system.run(["pkill", "-TERM", "-x", "deshell"], timeout=5)


# --------------------------------------------------------------------------
# display


class DisplayPage(Page):
    def __init__(self) -> None:
        super().__init__()
        self.outputs: list[dict] = []
        self.pack(section("Display"))
        self.pack(
            hint(
                "Choose a resolution for a connected screen. The choice is "
                "saved and applied again at the next desktop login."
            )
        )

        self.output = Gtk.ComboBoxText()
        self.output.connect("changed", self._output_changed)
        self.pack(row("Screen", self.output))

        self.mode = Gtk.ComboBoxText()
        self.pack(row("Resolution", self.mode))

        self.rotate = Gtk.ComboBoxText()
        for name in ("normal", "left", "right", "inverted"):
            self.rotate.append_text(name)
        self.rotate.set_active(0)
        self.pack(row("Rotation", self.rotate))

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.set_halign(Gtk.Align.END)
        refresh = Gtk.Button(label="Refresh")
        refresh.connect("clicked", lambda _b: self.refresh())
        apply_button = Gtk.Button(label="Apply Display Setting")
        apply_button.connect("clicked", self._apply)
        reset = Gtk.Button(label="Reset to Automatic")
        reset.connect("clicked", self._reset)
        buttons.pack_start(refresh, False, False, 0)
        buttons.pack_start(reset, False, False, 0)
        buttons.pack_end(apply_button, False, False, 0)
        self.pack(buttons)

        self.status = message()
        self.pack(self.status)
        self.refresh()

    def refresh(self) -> None:
        self.outputs = system.xrandr_outputs()
        self.output.remove_all()
        for item in self.outputs:
            label = item["name"]
            if item.get("primary"):
                label += " (primary)"
            self.output.append_text(label)
        if not self.outputs:
            set_message(self.status, "No connected display was reported by xrandr.", True)
            self.mode.remove_all()
            return
        saved = system.display_state()
        index = 0
        for i, item in enumerate(self.outputs):
            if item["name"] == saved.get("OUTPUT") or (
                not saved and item.get("primary")
            ):
                index = i
                break
        self.output.set_active(index)
        self._output_changed(self.output)

    def _output_changed(self, _combo) -> None:
        index = self.output.get_active()
        self.mode.remove_all()
        if index < 0 or index >= len(self.outputs):
            return
        item = self.outputs[index]
        for name in item["modes"]:
            self.mode.append_text(name)
        saved = system.display_state()
        same = saved.get("OUTPUT") == item["name"]
        target = (saved.get("MODE") if same else "") or item["current"]
        if target in item["modes"]:
            self.mode.set_active(item["modes"].index(target))
        elif item["modes"]:
            self.mode.set_active(0)
        rotation = saved.get("ROTATE", "") if same else ""
        rotations = ["normal", "left", "right", "inverted"]
        self.rotate.set_active(
            rotations.index(rotation) if rotation in rotations else 0
        )

    def _apply(self, _button) -> None:
        index = self.output.get_active()
        if index < 0 or index >= len(self.outputs):
            set_message(self.status, "Choose a screen first.", True)
            return
        item = self.outputs[index]
        mode = self.mode.get_active_text()
        rotate = self.rotate.get_active_text() or "normal"
        if not mode:
            set_message(self.status, "Choose a resolution first.", True)
            return
        code, _out, err = system.run(
            [
                "xrandr",
                "--output",
                item["name"],
                "--mode",
                mode,
                "--rotate",
                rotate,
            ],
            timeout=15,
        )
        if code != 0:
            set_message(self.status, err or "xrandr failed.", True)
            return
        system.save_display(item["name"], mode, rotate)
        self.refresh()
        set_message(
            self.status,
            f"{item['name']} set to {mode} ({rotate}). Saved for the next login.",
        )

    def _reset(self, _button) -> None:
        index = self.output.get_active()
        if index < 0 or index >= len(self.outputs):
            return
        item = self.outputs[index]
        code, _out, err = system.run(
            ["xrandr", "--output", item["name"], "--auto", "--rotate", "normal"],
            timeout=15,
        )
        if code != 0:
            set_message(self.status, err or "xrandr failed.", True)
            return
        system.clear_display()
        self.refresh()
        set_message(self.status, f"{item['name']} reset to its automatic mode.")


# --------------------------------------------------------------------------
# network


class NetworkPage(Page):
    def __init__(self) -> None:
        super().__init__()
        self.iface = system.wifi_interface()
        self.selected: dict | None = None

        self.pack(section("Network status"))
        self.wired = message()
        self.pack(self.wired)
        self.wireless = message()
        self.pack(self.wireless)
        refresh = Gtk.Button(label="Refresh Status")
        refresh.set_halign(Gtk.Align.START)
        refresh.connect("clicked", lambda _b: self.refresh_status())
        self.pack(refresh)

        self.pack(section("Wi-Fi"))
        self.pack(
            hint(
                "Scan for nearby networks and connect with WPA/WPA2 or an open "
                "network. The password is stored by wpa_supplicant for this "
                "machine."
            )
        )
        self.scan_button = Gtk.Button(label="Scan for Networks")
        self.scan_button.set_halign(Gtk.Align.START)
        self.scan_button.connect("clicked", self._scan)
        self.pack(self.scan_button)

        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-selected", self._row_selected)
        self.pack(self.listbox)

        self.password = Gtk.Entry()
        self.password.set_visibility(False)
        self.password.set_placeholder_text("Wi-Fi password (leave empty if open)")
        self.pack(row("Password", self.password))

        self.connect_button = Gtk.Button(label="Connect")
        self.connect_button.set_halign(Gtk.Align.END)
        self.connect_button.connect("clicked", self._connect)
        self.pack(self.connect_button)

        self.status = message()
        self.pack(self.status)
        if not self.iface:
            self.scan_button.set_sensitive(False)
            self.connect_button.set_sensitive(False)
            set_message(self.status, "No wireless interface was found.", True)
        self.refresh_status()

    def refresh_status(self) -> None:
        lines = []
        for item in system.interfaces():
            lines.append(f"{item['name']}: {item['state']}  {item['addresses']}".strip())
        self.wired.set_text("\n".join(lines) or "No network interfaces found.")

        if not self.iface:
            self.wireless.set_text("")
            return
        status = system.wifi_status(self.iface)
        if status.get("ssid"):
            signal = status.get("signal", "?")
            self.wireless.set_text(
                f"Wi-Fi {self.iface}: connected to {status['ssid']} ({signal} dBm)"
            )
        else:
            self.wireless.set_text(f"Wi-Fi {self.iface}: not connected")

    def _row_selected(self, _listbox, row) -> None:
        self.selected = row.net if row is not None else None

    def _scan(self, _button) -> None:
        self.scan_button.set_sensitive(False)
        set_message(self.status, "Scanning…")
        for child in self.listbox.get_children():
            self.listbox.remove(child)

        def work():
            ok, result = system.scan_wifi()
            GLib.idle_add(self._scan_done, ok, result)

        threading.Thread(target=work, daemon=True).start()

    def _scan_done(self, ok: bool, result) -> bool:
        self.scan_button.set_sensitive(True)
        if not ok:
            set_message(self.status, str(result), True)
            return False
        if not result:
            set_message(self.status, "No networks found.", True)
            return False
        for net in result:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            icon = Gtk.Image.new_from_icon_name(
                "network-wireless-signal-good-symbolic",
                Gtk.IconSize.MENU,
            )
            box.pack_start(icon, False, False, 0)
            name = Gtk.Label(label=net["ssid"], xalign=0)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            box.pack_start(name, True, True, 0)
            if net["secured"]:
                box.pack_start(
                    Gtk.Image.new_from_icon_name(
                        "channel-secure-symbolic", Gtk.IconSize.MENU
                    ),
                    False,
                    False,
                    0,
                )
            label = Gtk.Label(label=f"{net['signal']} dBm")
            label.get_style_context().add_class("dim-label")
            box.pack_end(label, False, False, 0)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.set_margin_start(8)
            box.set_margin_end(8)
            row.add(box)
            row.net = net
            self.listbox.add(row)
        self.listbox.show_all()
        set_message(self.status, f"{len(result)} networks found. Select one.")
        return False

    def _connect(self, _button) -> None:
        if self.selected is None:
            set_message(self.status, "Select a network first.", True)
            return
        net = self.selected
        password = self.password.get_text()
        self.connect_button.set_sensitive(False)
        set_message(self.status, f"Connecting to {net['ssid']}…")

        def work():
            code, out, err = system.connect_wifi(net["ssid"], password)
            GLib.idle_add(
                self._connect_done, net["ssid"], code, out, err
            )

        threading.Thread(target=work, daemon=True).start()

    def _connect_done(self, ssid: str, code: int, out: str, err: str) -> bool:
        self.connect_button.set_sensitive(True)
        if code != 0:
            set_message(self.status, err or out or "Connection failed.", True)
            return False
        set_message(self.status, f"Connected to {ssid}.")
        self.password.set_text("")
        self.refresh_status()
        return False


# --------------------------------------------------------------------------
# time


class TimePage(Page):
    def __init__(self) -> None:
        super().__init__()
        self.pack(section("Date and time"))
        self.clock = Gtk.Label(xalign=0)
        self.clock.set_markup("<span size='x-large' weight='bold'>—</span>")
        self.pack(self.clock)

        self.timezone = Gtk.ComboBoxText()
        self.pack(row("Time zone", self.timezone, "Choose the city nearest to you"))

        self.ntp = Gtk.Switch()
        self.ntp.set_halign(Gtk.Align.START)
        self.pack(row("Set the clock automatically", self.ntp, "Network time (NTP)", width=0))

        apply_button = Gtk.Button(label="Apply Time Zone")
        apply_button.set_halign(Gtk.Align.END)
        apply_button.connect("clicked", self._apply_timezone)
        self.pack(apply_button)

        self.status = message()
        self.pack(self.status)
        self.pack(
            hint(
                "Changing the time zone affects the clock, logs and file "
                "timestamps. Automatic time needs a network connection."
            )
        )
        self._loading = True
        zones = system.list_timezones()
        for zone in zones:
            self.timezone.append_text(zone)
        current = system.current_timezone()
        if current in zones:
            self.timezone.set_active(zones.index(current))
        elif zones:
            self.timezone.set_active(0)
        self.ntp.set_active(system.ntp_enabled())
        self.ntp.connect("state-set", self._ntp_toggled)
        self._loading = False
        self._tick()
        GLib.timeout_add_seconds(1, self._tick)

    def _tick(self) -> bool:
        self.clock.set_markup(
            f"<span size='x-large' weight='bold'>"
            f"{GLib.markup_escape_text(system.local_time())}</span>"
        )
        return True

    def _apply_timezone(self, _button) -> None:
        zone = self.timezone.get_active_text()
        if not zone:
            return
        set_message(self.status, "Waiting for authentication…")
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        code, _out, err = system.pkexec(["timedatectl", "set-timezone", zone])
        if code != 0:
            set_message(self.status, err or "Could not set the time zone.", True)
            return
        set_message(self.status, f"Time zone set to {zone}.")

    def _ntp_toggled(self, _switch, state: bool) -> bool:
        if self._loading:
            return False
        code, _out, err = system.pkexec(
            ["timedatectl", "set-ntp", "true" if state else "false"]
        )
        if code != 0:
            set_message(self.status, err or "Could not change NTP.", True)
            GLib.idle_add(self.ntp.set_active, not state)
            return True
        set_message(
            self.status,
            "Automatic time enabled." if state else "Automatic time disabled.",
        )
        return False


# --------------------------------------------------------------------------
# about


class AboutPage(Page):
    def __init__(self) -> None:
        super().__init__()
        self.pack(section("About this system"))
        release = system.os_release()
        version = system.package_version("olddeb-base") or release.get("VERSION", "")
        desktop_version = system.package_version("olddeb-desktop")
        rows = [
            ("System", release.get("PRETTY_NAME", "OldDeb")),
            ("OldDeb base", version or "unknown"),
            ("OldDeb desktop", desktop_version or "unknown"),
            ("Debian", system.debian_version()),
            ("Kernel", system.kernel()),
            ("Architecture", system.architecture()),
            ("Processor", system.cpu_model()),
            ("Memory", system.memory_total()),
            ("Disk", system.disk_total()),
            ("Host name", socket.gethostname()),
        ]
        grid = Gtk.Grid(column_spacing=24, row_spacing=6)
        for i, (name, value) in enumerate(rows):
            label = Gtk.Label(label=name, xalign=0)
            label.get_style_context().add_class("dim-label")
            grid.attach(label, 0, i, 1, 1)
            data = Gtk.Label(label=str(value), xalign=0)
            data.set_selectable(True)
            data.set_line_wrap(True)
            grid.attach(data, 1, i, 1, 1)
        grid.set_margin_top(6)
        self.pack(grid)

        self.pack(section("OldDeb on the web"))
        links = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for uri, label in (
            ("https://qqqqr250.github.io/olddeb/", "Project page"),
            ("https://github.com/qqqqr250/olddeb", "Source and releases"),
            ("https://github.com/qqqqr250/olddeb-verification", "Verification logs"),
        ):
            link = Gtk.LinkButton(uri=uri, label=label)
            link.set_halign(Gtk.Align.START)
            links.pack_start(link, False, False, 0)
        self.pack(links)

        copy = Gtk.Button(label="Copy System Details")
        copy.set_halign(Gtk.Align.START)
        copy.connect(
            "clicked",
            lambda _b: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(
                "\n".join(f"{n}: {v}" for n, v in rows), -1
            ),
        )
        self.pack(copy)
        self.pack(
            hint(
                "OldDeb is Debian 12 (bookworm) with a small desktop and "
                "low-RAM tuning. Updates arrive through apt."
            )
        )

