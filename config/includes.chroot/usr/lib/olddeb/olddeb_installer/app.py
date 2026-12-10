"""OldDeb Installer: a small GTK3 wizard for the live desktop.

The common install engine lives in ``/usr/local/sbin/install-to-disk``.  This
window collects the answers, then runs that engine through PolicyKit and shows
its progress.  Console users still get the whiptail installer by running
``sudo install-to-disk``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from . import __version__  # noqa: E402

CSS = """
.installer-title { font-size: 22px; font-weight: bold; }
.installer-subtitle { opacity: 0.72; }
.welcome-icon { color: #3584e4; }
.warning {
    background: alpha(#e5a50a, 0.16);
    border: 1px solid alpha(#e5a50a, 0.45);
    border-radius: 8px;
    padding: 12px;
}
.disk-row { padding: 10px 8px; }
.page-title { font-size: 18px; font-weight: bold; }
.error { color: #c01c28; }
.dim { opacity: 0.72; }
"""

# Keep this in step with the whiptail installer.  The label is what the user
# sees; the locale is written to /etc/default/locale.
LOCALES = (
    ("en_US.UTF-8", "English (United States)"),
    ("en_GB.UTF-8", "English (United Kingdom)"),
    ("de_DE.UTF-8", "German"),
    ("fr_FR.UTF-8", "French"),
    ("es_ES.UTF-8", "Spanish"),
    ("it_IT.UTF-8", "Italian"),
    ("pt_BR.UTF-8", "Portuguese (Brazil)"),
    ("pt_PT.UTF-8", "Portuguese (Portugal)"),
    ("nl_NL.UTF-8", "Dutch"),
    ("pl_PL.UTF-8", "Polish"),
    ("cs_CZ.UTF-8", "Czech"),
    ("ru_RU.UTF-8", "Russian"),
    ("uk_UA.UTF-8", "Ukrainian"),
    ("tr_TR.UTF-8", "Turkish"),
    ("ar_SA.UTF-8", "Arabic"),
    ("fa_IR.UTF-8", "Persian"),
    ("he_IL.UTF-8", "Hebrew"),
    ("hi_IN.UTF-8", "Hindi"),
    ("zh_CN.UTF-8", "Chinese (Simplified)"),
    ("zh_TW.UTF-8", "Chinese (Traditional)"),
    ("ja_JP.UTF-8", "Japanese"),
    ("ko_KR.UTF-8", "Korean"),
    ("th_TH.UTF-8", "Thai"),
    ("vi_VN.UTF-8", "Vietnamese"),
    ("el_GR.UTF-8", "Greek"),
    ("C.UTF-8", "English (minimal C locale)"),
)


def default_layout(locale: str) -> str:
    fixed = {
        "en_GB": "gb", "en_IE": "ie", "de_CH": "ch", "fr_CA": "ca",
        "fr_CH": "ch", "it_CH": "ch", "pt_BR": "br", "nl_BE": "be",
        "zh_TW": "tw", "zh_HK": "tw", "zh": "cn", "cs": "cz", "sk": "sk",
        "hu": "hu", "ro": "ro", "bg": "bg", "el": "gr", "ru": "ru",
        "uk": "ua", "sr": "rs", "hr": "hr", "tr": "tr", "ar": "ara",
        "fa": "ir", "he": "il", "ja": "jp", "ko": "kr", "th": "th",
        "vi": "vn", "sv": "se", "nb": "no", "nn": "no", "no": "no",
        "da": "dk", "fi": "fi",
    }
    for prefix, layout in fixed.items():
        if locale.startswith(prefix):
            return layout
    if re.match(r"hi|bn|gu|kn|ml|mr|or|pa|ta|te", locale):
        return "in"
    if locale.startswith("de"):
        return "de"
    if locale.startswith("fr"):
        return "fr"
    if locale.startswith("es"):
        return "es"
    if locale.startswith("it"):
        return "it"
    if locale.startswith("pt"):
        return "pt"
    if locale.startswith("nl"):
        return "nl"
    if locale.startswith("pl"):
        return "pl"
    return "us"


def _run(argv: list[str]) -> str:
    try:
        return subprocess.run(
            argv, capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return ""


def live_disk() -> str:
    """Return the parent disk of the live medium, if it can be found."""
    for path in ("/run/live/medium", "/lib/live/mount/medium"):
        source = _run(["findmnt", "-no", "SOURCE", path]).strip()
        if not source:
            continue
        parents = _run(["lsblk", "-no", "PKNAME", source]).split()
        if parents:
            return parents[0]
    return ""


def list_disks() -> list[tuple[str, str, str]]:
    """Return (device, size, model) for whole disks we may install to."""
    try:
        data = json.loads(_run(["lsblk", "-J", "-d", "-o",
                                "NAME,SIZE,MODEL,TYPE"]))
    except ValueError:
        return []
    skip = live_disk()
    disks = []
    for item in data.get("blockdevices", []):
        name = str(item.get("name") or "")
        if not name or item.get("type") != "disk" or name == skip:
            continue
        if re.match(r"^(loop|ram|zram|sr|fd)", name):
            continue
        disks.append(
            (f"/dev/{name}", str(item.get("size") or ""),
             str(item.get("model") or "").strip())
        )
    return disks


def page_box(scroll: bool = False) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    box.set_border_width(26)
    return box


def scroll_page() -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
    box = page_box()
    window = Gtk.ScrolledWindow()
    window.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    window.add(box)
    return window, box


class InstallerWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title="Install OldDeb")
        screen = self.get_screen()
        width = min(780, max(620, screen.get_width() - 80))
        height = min(600, max(480, screen.get_height() - 80))
        self.set_default_size(width, height)
        self.set_icon_name("drive-harddisk")
        self.set_border_width(0)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self.disks: list[tuple[str, str, str]] = []
        self.selected_disk: str | None = None
        self.proc: subprocess.Popen | None = None
        self.running = False
        self.temp_dir: str | None = None
        self.answer_file: str | None = None
        self.progress_file: str | None = None
        self.log_file: str | None = None
        self.log_handle = None
        self.progress_pos = 0
        self.progress_buf = ""
        self.last_percent = 0
        self.saw_done = False
        self.failed = False
        self.error_message = ""

        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        title = Gtk.Label(label="Install OldDeb")
        title.get_style_context().add_class("title")
        subtitle = Gtk.Label(label="Set up this PC")
        subtitle.get_style_context().add_class("dim")
        title_box.pack_start(title, False, False, 0)
        title_box.pack_start(subtitle, False, False, 0)
        header.set_custom_title(title_box)
        self.set_titlebar(header)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.add_named(self._welcome_page(), "welcome")
        self.stack.add_named(self._disk_page(), "disk")
        self.stack.add_named(self._setup_page(), "setup")
        self.stack.add_named(self._summary_page(), "summary")
        self.stack.add_named(self._progress_page(), "progress")
        self.stack.add_named(self._finish_page(), "finish")

        self.back_btn = Gtk.Button(label="Back")
        self.cancel_btn = Gtk.Button(label="Cancel")
        self.next_btn = Gtk.Button(label="Next")
        self.next_btn.get_style_context().add_class("suggested-action")
        self.back_btn.connect("clicked", self._on_back)
        self.cancel_btn.connect("clicked", self._on_cancel)
        self.next_btn.connect("clicked", self._on_next)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_border_width(12)
        actions.pack_start(self.cancel_btn, False, False, 0)
        actions.pack_end(self.next_btn, False, False, 0)
        actions.pack_end(self.back_btn, False, False, 0)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.pack_start(self.stack, True, True, 0)
        outer.pack_start(Gtk.Separator(), False, False, 0)
        outer.pack_start(actions, False, False, 0)
        self.add(outer)

        self.connect("delete-event", self._on_delete)
        self._show_page("welcome")

    # ------------------------------------------------------------------ pages
    def _welcome_page(self) -> Gtk.Widget:
        box = page_box()
        box.set_valign(Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name("drive-harddisk",
                                            Gtk.IconSize.DIALOG)
        icon.set_pixel_size(96)
        icon.get_style_context().add_class("welcome-icon")
        title = Gtk.Label(label="Welcome to OldDeb")
        title.get_style_context().add_class("installer-title")
        intro = Gtk.Label(
            label="This wizard installs OldDeb on a disk and makes it start "
                  "on its own. It takes a few minutes.",
        )
        intro.set_line_wrap(True)
        intro.set_max_width_chars(58)
        intro.set_xalign(0)
        note = Gtk.Label(
            label="The selected disk is erased completely. Back up anything "
                  "you still need before continuing.",
        )
        note.set_line_wrap(True)
        note.set_max_width_chars(58)
        note.set_xalign(0)
        note.get_style_context().add_class("warning")
        text = Gtk.Label(
            label="A text installer is still available on the console:\n"
                  "sudo install-to-disk",
        )
        text.set_xalign(0)
        text.get_style_context().add_class("dim")
        box.pack_start(icon, False, False, 0)
        box.pack_start(title, False, False, 0)
        box.pack_start(intro, False, False, 0)
        box.pack_start(note, False, False, 8)
        box.pack_start(text, False, False, 0)
        return box

    def _disk_page(self) -> Gtk.Widget:
        wrapper, box = scroll_page()
        title = Gtk.Label(label="Choose a disk")
        title.set_xalign(0)
        title.get_style_context().add_class("page-title")
        hint = Gtk.Label(
            label="OldDeb needs a whole disk. Everything on it will be "
                  "removed.",
        )
        hint.set_xalign(0)
        hint.set_line_wrap(True)
        self.disk_list = Gtk.ListBox()
        self.disk_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.disk_list.connect("row-selected", self._on_disk_selected)
        frame = Gtk.Frame()
        frame.add(self.disk_list)
        refresh = Gtk.Button(label="Refresh disk list")
        refresh.set_halign(Gtk.Align.START)
        refresh.connect("clicked", lambda _b: self._refresh_disks())
        self.disk_error = Gtk.Label()
        self.disk_error.set_xalign(0)
        self.disk_error.get_style_context().add_class("error")
        box.pack_start(title, False, False, 0)
        box.pack_start(hint, False, False, 0)
        box.pack_start(frame, False, False, 0)
        box.pack_start(refresh, False, False, 0)
        box.pack_start(self.disk_error, False, False, 0)
        return wrapper

    def _setup_page(self) -> Gtk.Widget:
        wrapper, box = scroll_page()
        title = Gtk.Label(label="Set up the system")
        title.set_xalign(0)
        title.get_style_context().add_class("page-title")
        box.pack_start(title, False, False, 0)

        grid = Gtk.Grid(column_spacing=18, row_spacing=12)
        grid.set_column_homogeneous(False)
        self.setup_grid = grid

        self.hostname_entry = Gtk.Entry(text="olddeb")
        self.hostname_entry.set_hexpand(True)
        self._grid_label(grid, 0, "Computer name")
        grid.attach(self.hostname_entry, 1, 0, 1, 1)

        self.password_entry = Gtk.Entry(visibility=False)
        self.password_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.password_entry.set_hexpand(True)
        self._grid_label(grid, 1, "Password for user")
        grid.attach(self.password_entry, 1, 1, 1, 1)

        self.password2_entry = Gtk.Entry(visibility=False)
        self.password2_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.password2_entry.set_hexpand(True)
        self._grid_label(grid, 2, "Repeat password")
        grid.attach(self.password2_entry, 1, 2, 1, 1)

        self.locale_combo = Gtk.ComboBoxText()
        for locale, label in LOCALES:
            self.locale_combo.append(locale, label)
        self.locale_combo.set_active_id("en_US.UTF-8")
        self.locale_combo.connect("changed", self._on_locale_changed)
        self._grid_label(grid, 3, "Language")
        grid.attach(self.locale_combo, 1, 3, 1, 1)

        self.layout_entry = Gtk.Entry(text="us")
        self.layout_entry.set_hexpand(True)
        self._grid_label(grid, 4, "Keyboard layout")
        grid.attach(self.layout_entry, 1, 4, 1, 1)
        box.pack_start(grid, False, False, 0)

        options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        options_title = Gtk.Label(label="Options")
        options_title.set_xalign(0)
        options_title.get_style_context().add_class("page-title")
        options.pack_start(options_title, False, False, 0)

        self.autologin_switch = Gtk.Switch()
        self.autologin_switch.set_active(True)
        options.pack_start(
            self._option_row("Start the desktop automatically",
                             "Logs in on tty1 and starts Openbox + deshell.",
                             self.autologin_switch),
            False, False, 0)

        self.ssh_switch = Gtk.Switch()
        options.pack_start(
            self._option_row("Enable the SSH server",
                             "Useful for remote administration; off by default.",
                             self.ssh_switch),
            False, False, 0)

        self.luks_switch = Gtk.Switch()
        self.luks_switch.connect("state-set", self._on_luks_toggled)
        options.pack_start(
            self._option_row("Encrypt the disk",
                             "Asks for a passphrase at every boot.",
                             self.luks_switch),
            False, False, 0)

        self.luks_revealer = Gtk.Revealer()
        luks_box = Gtk.Grid(column_spacing=18, row_spacing=12)
        luks_box.set_margin_start(34)
        self.luks_pass1 = Gtk.Entry(visibility=False)
        self.luks_pass1.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.luks_pass1.set_hexpand(True)
        self.luks_pass2 = Gtk.Entry(visibility=False)
        self.luks_pass2.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.luks_pass2.set_hexpand(True)
        self._grid_label(luks_box, 0, "Encryption passphrase")
        luks_box.attach(self.luks_pass1, 1, 0, 1, 1)
        self._grid_label(luks_box, 1, "Repeat passphrase")
        luks_box.attach(self.luks_pass2, 1, 1, 1, 1)
        self.luks_revealer.add(luks_box)
        options.pack_start(self.luks_revealer, False, False, 0)
        box.pack_start(options, False, False, 0)

        self.setup_error = Gtk.Label()
        self.setup_error.set_xalign(0)
        self.setup_error.set_line_wrap(True)
        self.setup_error.get_style_context().add_class("error")
        box.pack_start(self.setup_error, False, False, 0)
        return wrapper

    def _summary_page(self) -> Gtk.Widget:
        wrapper, box = scroll_page()
        title = Gtk.Label(label="Ready to install")
        title.set_xalign(0)
        title.get_style_context().add_class("page-title")
        box.pack_start(title, False, False, 0)

        self.summary_grid = Gtk.Grid(column_spacing=24, row_spacing=10)
        box.pack_start(self.summary_grid, False, False, 0)

        warn = Gtk.Label()
        warn.set_xalign(0)
        warn.set_line_wrap(True)
        warn.set_max_width_chars(60)
        warn.get_style_context().add_class("warning")
        self.summary_warning = warn
        box.pack_start(warn, False, False, 8)
        return wrapper

    def _progress_page(self) -> Gtk.Widget:
        box = page_box()
        box.set_valign(Gtk.Align.CENTER)
        self.progress_title = Gtk.Label(label="Installing OldDeb")
        self.progress_title.get_style_context().add_class("installer-title")
        self.progress_stage = Gtk.Label(label="Starting the installer ...")
        self.progress_stage.set_line_wrap(True)
        self.progress_stage.set_xalign(0)
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.set_show_text(True)

        spinner_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.spinner = Gtk.Spinner()
        self.spinner.start()
        spinner_box.pack_start(self.spinner, False, False, 0)
        spinner_box.pack_start(self.progress_stage, True, True, 0)

        self.progress_log = Gtk.TextView()
        self.progress_log.set_editable(False)
        self.progress_log.set_cursor_visible(False)
        self.progress_log.set_monospace(True)
        self.progress_log.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        log_window = Gtk.ScrolledWindow()
        log_window.set_policy(Gtk.PolicyType.AUTOMATIC,
                              Gtk.PolicyType.AUTOMATIC)
        log_window.set_size_request(-1, 130)
        log_window.add(self.progress_log)
        expander = Gtk.Expander(label="Details")
        expander.add(log_window)

        box.pack_start(self.progress_title, False, False, 0)
        box.pack_start(self.progress_bar, False, False, 8)
        box.pack_start(spinner_box, False, False, 0)
        self.progress_note = Gtk.Label(
            label="Keep the computer on until the installation has finished.",
        )
        self.progress_note.set_xalign(0)
        self.progress_note.get_style_context().add_class("dim")
        box.pack_start(self.progress_note, False, False, 0)
        box.pack_start(expander, False, False, 8)
        return box

    def _finish_page(self) -> Gtk.Widget:
        box = page_box()
        box.set_valign(Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name("emblem-ok-symbolic",
                                            Gtk.IconSize.DIALOG)
        icon.set_pixel_size(88)
        icon.get_style_context().add_class("welcome-icon")
        title = Gtk.Label(label="OldDeb is installed")
        title.get_style_context().add_class("installer-title")
        self.finish_text = Gtk.Label(
            label="Remove the live medium and reboot to start the installed "
                  "system.",
        )
        self.finish_text.set_line_wrap(True)
        self.finish_text.set_max_width_chars(58)
        self.finish_text.set_xalign(0)
        self.reboot_btn = Gtk.Button(label="Reboot now")
        self.reboot_btn.set_halign(Gtk.Align.CENTER)
        self.reboot_btn.get_style_context().add_class("suggested-action")
        self.reboot_btn.connect("clicked", self._on_reboot)
        box.pack_start(icon, False, False, 0)
        box.pack_start(title, False, False, 0)
        box.pack_start(self.finish_text, False, False, 0)
        box.pack_start(self.reboot_btn, False, False, 12)
        return box

    # ------------------------------------------------------------- small bits
    @staticmethod
    def _grid_label(grid: Gtk.Grid, row: int, text: str) -> None:
        label = Gtk.Label(label=text)
        label.set_xalign(0)
        label.set_valign(Gtk.Align.CENTER)
        grid.attach(label, 0, row, 1, 1)

    @staticmethod
    def _option_row(title: str, hint: str, control: Gtk.Widget) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        name = Gtk.Label(label=title)
        name.set_xalign(0)
        note = Gtk.Label(label=hint)
        note.set_xalign(0)
        note.set_line_wrap(True)
        note.get_style_context().add_class("dim")
        text.pack_start(name, False, False, 0)
        text.pack_start(note, False, False, 0)
        box.pack_start(text, True, True, 0)
        box.pack_end(control, False, False, 0)
        return box

    def _show_page(self, name: str) -> None:
        self.stack.set_visible_child_name(name)
        self.current_page = name

        show_back = name in ("disk", "setup", "summary")
        self.back_btn.set_visible(show_back)
        self.back_btn.set_sensitive(show_back)
        self.cancel_btn.set_visible(
            name in ("welcome", "disk", "setup", "summary"))
        self.cancel_btn.set_sensitive(True)
        self.next_btn.show()
        self.next_btn.set_sensitive(True)

        if name == "welcome":
            self.next_btn.set_label("Next")
        elif name == "disk":
            self._refresh_disks()
            self.next_btn.set_label("Next")
            self.next_btn.set_sensitive(self.selected_disk is not None)
        elif name == "summary":
            self.next_btn.set_label("Install")
        elif name == "progress":
            self.next_btn.set_label("Installing ...")
            self.next_btn.set_sensitive(False)
        elif name == "finish":
            self.next_btn.set_label("Close")
        else:
            self.next_btn.set_label("Next")

    def show_initial_page(self) -> None:
        """Show the window without re-showing buttons hidden by _show_page."""
        self.show_all()
        self._show_page(self.current_page)

    def _on_locale_changed(self, combo: Gtk.ComboBoxText) -> None:
        locale = combo.get_active_id() or "en_US.UTF-8"
        self.layout_entry.set_text(default_layout(locale))

    def _on_luks_toggled(self, switch: Gtk.Switch, state: bool) -> bool:
        self.luks_revealer.set_reveal_child(state)
        return False

    def _refresh_disks(self) -> None:
        for row in self.disk_list.get_children():
            self.disk_list.remove(row)
        self.disks = list_disks()
        self.selected_disk = None
        if not self.disks:
            row = Gtk.ListBoxRow()
            label = Gtk.Label(
                label="No installable disk found. Attach one and refresh.",
            )
            label.set_margin_top(12)
            label.set_margin_bottom(12)
            row.add(label)
            row.set_activatable(False)
            self.disk_list.add(row)
            self.disk_list.show_all()
            return
        for dev, size, model in self.disks:
            row = Gtk.ListBoxRow()
            row.device = dev
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            box.get_style_context().add_class("disk-row")
            name = Gtk.Label(label=dev)
            name.set_xalign(0)
            name.set_width_chars(12)
            detail = Gtk.Label(label=f"{size}   {model}".strip())
            detail.set_xalign(0)
            detail.get_style_context().add_class("dim")
            box.pack_start(name, False, False, 0)
            box.pack_start(detail, True, True, 0)
            row.add(box)
            self.disk_list.add(row)
        self.disk_list.show_all()
        if len(self.disks) == 1:
            self.disk_list.select_row(self.disk_list.get_row_at_index(0))

    def _on_disk_selected(self, _list: Gtk.ListBox,
                          row: Gtk.ListBoxRow | None) -> None:
        self.selected_disk = getattr(row, "device", None)
        self.disk_error.set_text("")
        if self.current_page == "disk":
            self.next_btn.set_sensitive(self.selected_disk is not None)

    # --------------------------------------------------------------- actions
    def _on_back(self, _button: Gtk.Button) -> None:
        order = ["welcome", "disk", "setup", "summary"]
        try:
            index = order.index(self.current_page)
        except ValueError:
            return
        if index > 0:
            self._show_page(order[index - 1])

    def _on_cancel(self, _button: Gtk.Button) -> None:
        if self.running:
            return
        self._cleanup_temp()
        self.close()

    def _on_next(self, _button: Gtk.Button) -> None:
        page = self.current_page
        if page == "welcome":
            self._show_page("disk")
        elif page == "disk":
            if not self.selected_disk:
                self.disk_error.set_text("Select a disk first.")
                return
            self._show_page("setup")
        elif page == "setup":
            if not self._validate_setup():
                return
            self._build_summary()
            self._show_page("summary")
        elif page == "summary":
            self._start_install()
        elif page == "progress":
            if self.failed:
                self.close()
        elif page == "finish":
            self.close()

    def _validate_setup(self) -> bool:
        errors = []
        hostname = self.hostname_entry.get_text().strip()
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9-]*$", hostname):
            errors.append("The computer name may use letters, digits and "
                          "hyphens.")
        password = self.password_entry.get_text()
        if not password:
            errors.append("Enter a password for the user.")
        elif ":" in password:
            errors.append("The password must not contain ':'.")
        elif password != self.password2_entry.get_text():
            errors.append("The passwords do not match.")
        layout = self.layout_entry.get_text().strip()
        if not re.match(r"^[A-Za-z0-9_-]+$", layout):
            errors.append("Enter a keyboard layout such as us, gb or de.")
        if self.luks_switch.get_active():
            first = self.luks_pass1.get_text()
            if not first:
                errors.append("Enter an encryption passphrase.")
            elif first != self.luks_pass2.get_text():
                errors.append("The encryption passphrases do not match.")
        if errors:
            self.setup_error.set_text("\n".join(errors))
            return False
        self.setup_error.set_text("")
        return True

    def _build_summary(self) -> None:
        for child in self.summary_grid.get_children():
            self.summary_grid.remove(child)
        locale = self.locale_combo.get_active_id() or "en_US.UTF-8"
        rows = [
            ("Disk", self.selected_disk or ""),
            ("Computer name", self.hostname_entry.get_text().strip()),
            ("Language", locale),
            ("Keyboard", self.layout_entry.get_text().strip()),
            ("Start desktop", "automatically at boot"
             if self.autologin_switch.get_active() else "manual (startx)"),
            ("SSH server", "enabled" if self.ssh_switch.get_active()
             else "disabled"),
            ("Encryption", "LUKS, passphrase at boot"
             if self.luks_switch.get_active() else "none"),
        ]
        for index, (key, value) in enumerate(rows):
            name = Gtk.Label(label=key)
            name.set_xalign(0)
            name.get_style_context().add_class("dim")
            detail = Gtk.Label(label=value)
            detail.set_xalign(0)
            detail.set_selectable(True)
            self.summary_grid.attach(name, 0, index, 1, 1)
            self.summary_grid.attach(detail, 1, index, 1, 1)
        self.summary_grid.show_all()
        self.summary_warning.set_text(
            f"Everything on {self.selected_disk} will be erased. "
            "This cannot be undone."
        )

    def _start_install(self) -> None:
        try:
            # Keep the answer, progress and log files in a private directory.
            # Root writes the progress file through pkexec, and files created
            # directly in the sticky world-writable /tmp are protected by
            # fs.protected_regular, which makes them unwritable even for root.
            self.temp_dir = tempfile.mkdtemp(prefix="olddeb-install-")
            answer_fd, self.answer_file = tempfile.mkstemp(
                prefix="answers-", dir=self.temp_dir)
            os.fchmod(answer_fd, 0o600)
            with os.fdopen(answer_fd, "w") as handle:
                handle.write(f"TARGET={self.selected_disk}\n")
                handle.write(
                    f"HOSTNAME={self.hostname_entry.get_text().strip()}\n")
                handle.write(f"PASSWORD={self.password_entry.get_text()}\n")
                handle.write(
                    f"AUTOLOGIN={1 if self.autologin_switch.get_active() else 0}\n")
                handle.write(
                    f"LOCALE={self.locale_combo.get_active_id()}\n")
                handle.write(
                    f"LAYOUT={self.layout_entry.get_text().strip()}\n")
                handle.write(
                    f"ENABLE_SSH={1 if self.ssh_switch.get_active() else 0}\n")
                handle.write(
                    f"ENCRYPT={1 if self.luks_switch.get_active() else 0}\n")
                handle.write(f"LUKS_PASS={self.luks_pass1.get_text()}\n")

            progress_fd, self.progress_file = tempfile.mkstemp(
                prefix="progress-", dir=self.temp_dir)
            os.close(progress_fd)
            os.chmod(self.progress_file, 0o666)

            log_fd, self.log_file = tempfile.mkstemp(
                prefix="log-", dir=self.temp_dir)
            self.log_handle = os.fdopen(log_fd, "w")
        except OSError as exc:
            self._error(f"Cannot prepare the installer: {exc}")
            self._cleanup_temp()
            return

        backend = os.environ.get("OLDEB_INSTALLER_BACKEND", "").strip()
        if backend:
            command = shlex.split(backend)
        else:
            command = ["pkexec", "/usr/local/sbin/install-to-disk"]
        command += ["--answers", self.answer_file,
                    "--progress", self.progress_file]

        self._clear_log()
        self.running = True
        self.failed = False
        self.error_message = ""
        self.last_percent = 0
        self.saw_done = False
        self.progress_bar.set_fraction(0.0)
        self.progress_bar.set_text("Starting ...")
        self.progress_stage.set_text(
            "Waiting for administrator authorization ...")
        self.progress_note.show()
        self.spinner.start()
        self._show_page("progress")

        try:
            self.proc = subprocess.Popen(
                command, stdout=subprocess.DEVNULL,
                stderr=self.log_handle,
            )
        except OSError as exc:
            self.running = False
            self._fail(f"Cannot start the installer: {exc}")
            return
        GLib.timeout_add(300, self._poll)

    def _poll(self) -> bool:
        if self.progress_file:
            try:
                with open(self.progress_file, "r", errors="replace") as handle:
                    handle.seek(0, os.SEEK_END)
                    if handle.tell() < self.progress_pos:
                        self.progress_pos = 0
                        self.progress_buf = ""
                    handle.seek(self.progress_pos)
                    chunk = handle.read()
                    self.progress_pos = handle.tell()
            except OSError:
                chunk = ""
            if chunk:
                self.progress_buf += chunk
                lines = self.progress_buf.split("\n")
                self.progress_buf = lines.pop()
                for line in lines:
                    self._handle_line(line)

        if self.proc is None:
            return False
        code = self.proc.poll()
        if code is None:
            return True

        self.running = False
        self.spinner.stop()
        self.progress_note.hide()
        error = self.error_message
        if not error:
            error = self._read_log_tail()
        if code == 0 and (self.saw_done or self.last_percent >= 99):
            self.progress_bar.set_fraction(1.0)
            self.progress_bar.set_text("100%")
            self.progress_stage.set_text("Installation complete.")
            self.finish_text.set_text(
                "OldDeb is installed. Remove the live medium and reboot to "
                "start it."
            )
            self._show_page("finish")
        else:
            if not error:
                error = f"The installer stopped with exit code {code}."
            self._fail(error)
        self._cleanup_temp()
        return False

    def _read_log_tail(self) -> str:
        if self.log_handle is not None:
            try:
                self.log_handle.flush()
            except OSError:
                pass
        if not self.log_file:
            return ""
        try:
            with open(self.log_file, "r", errors="replace") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - 4000))
                text = handle.read().strip()
        except OSError:
            return ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return "\n".join(lines[-12:])

    def _handle_line(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        if line.startswith("STAGE|"):
            parts = line.split("|", 2)
            if len(parts) != 3:
                return
            try:
                percent = int(parts[1])
            except ValueError:
                return
            message = parts[2]
            self.last_percent = percent
            if percent >= 100:
                self.saw_done = True
            self.progress_bar.set_fraction(max(0.0, min(1.0, percent / 100)))
            self.progress_bar.set_text(f"{percent}%")
            self.progress_stage.set_text(message)
            self._append_log(message)
        elif line.startswith("ERROR|"):
            self.error_message = line[6:]
            self._append_log(self.error_message)

    def _append_log(self, text: str) -> None:
        buffer = self.progress_log.get_buffer()
        end = buffer.get_end_iter()
        if buffer.get_char_count():
            buffer.insert(end, "\n")
            end = buffer.get_end_iter()
        buffer.insert(end, text)
        mark = buffer.create_mark(None, buffer.get_end_iter(), False)
        self.progress_log.scroll_mark_onscreen(mark)

    def _clear_log(self) -> None:
        self.progress_log.get_buffer().set_text("")

    def _fail(self, message: str) -> None:
        self.running = False
        self.failed = True
        self.spinner.stop()
        self.progress_note.hide()
        self.progress_stage.set_text("The installation failed.")
        self.progress_bar.set_text("Failed")
        self._append_log(f"ERROR: {message}")
        self.back_btn.hide()
        self.cancel_btn.hide()
        self.next_btn.show()
        self.next_btn.set_label("Close")
        self.next_btn.set_sensitive(True)
        self._error(message)

    def _error(self, message: str) -> None:
        self.spinner.stop()
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.CLOSE,
        )
        dialog.set_markup("<b>The installation could not finish</b>")
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()

    def _cleanup_temp(self) -> None:
        if self.log_handle is not None:
            try:
                self.log_handle.close()
            except OSError:
                pass
            self.log_handle = None
        for path in (self.answer_file, self.progress_file, self.log_file):
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        if self.temp_dir:
            try:
                os.rmdir(self.temp_dir)
            except OSError:
                pass
        self.temp_dir = None
        self.answer_file = None
        self.progress_file = None
        self.log_file = None

    def _on_reboot(self, _button: Gtk.Button) -> None:
        try:
            # logind lets an active local session reboot without another
            # password prompt; the installer already ran as root.
            subprocess.Popen(["systemctl", "reboot"])
        except OSError as exc:
            self._error(f"Cannot reboot: {exc}")
            return
        self.close()

    def _on_delete(self, *_args) -> bool:
        if self.running:
            dialog = Gtk.MessageDialog(
                transient_for=self, modal=True,
                message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.NONE,
            )
            dialog.set_markup("<b>The installation is still running</b>")
            dialog.format_secondary_text(
                "Wait for it to finish before closing this window.")
            dialog.add_button("Keep installing", Gtk.ResponseType.CLOSE)
            dialog.run()
            dialog.destroy()
            return True
        self._cleanup_temp()
        return False


class InstallerApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id="org.olddeb.Installer",
            flags=Gio.ApplicationFlags.FLAGS_NONE,
        )
        self.window: InstallerWindow | None = None

    def do_activate(self) -> None:
        if self.window is None:
            self.window = InstallerWindow(self)
        self.window.show_initial_page()
        self.window.present()


def main(argv: list[str] | None = None) -> int:
    Gtk.Window.set_default_icon_name("drive-harddisk")
    GLib.set_prgname("olddeb-installer")
    GLib.set_application_name("OldDeb Installer")
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("--version", "-V"):
        print(f"olddeb-installer {__version__}")
        return 0
    if argv and argv[0] in ("--help", "-h"):
        print(
            "Usage: olddeb-installer\n\n"
            "Graphical installer for the live desktop. The console installer "
            "is: sudo install-to-disk"
        )
        return 0
    return InstallerApp().run([])


if __name__ == "__main__":
    sys.exit(main())
