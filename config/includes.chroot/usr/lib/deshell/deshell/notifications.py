"""Desktop notification daemon (``org.freedesktop.Notifications``).

The shell owns the notification name on the session bus and forwards incoming
notifications to the UI. Owning the name is best-effort: with
``DO_NOT_QUEUE`` we never displace another daemon (xfce4-notifyd, dunst) that
already runs, we just log that notifications stay with it.

Only the parts of the spec a desktop shell needs are implemented: plain
notifications, replace-by-id, actions, urgency and timeouts. Persistence
across restarts is deliberately not advertised in ``GetCapabilities``.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gio", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from . import __version__  # noqa: E402

log = logging.getLogger(__name__)

BUS_NAME = "org.freedesktop.Notifications"
OBJECT_PATH = "/org/freedesktop/Notifications"

# Close reasons from the specification.
REASON_EXPIRED = 1
REASON_DISMISSED = 2
REASON_CLOSED = 3
REASON_UNDEFINED = 4

INTERFACE_XML = """\
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="Notify">
      <arg name="app_name" type="s" direction="in"/>
      <arg name="replaces_id" type="u" direction="in"/>
      <arg name="app_icon" type="s" direction="in"/>
      <arg name="summary" type="s" direction="in"/>
      <arg name="body" type="s" direction="in"/>
      <arg name="actions" type="as" direction="in"/>
      <arg name="hints" type="a{sv}" direction="in"/>
      <arg name="expire_timeout" type="i" direction="in"/>
      <arg name="id" type="u" direction="out"/>
    </method>
    <method name="CloseNotification">
      <arg name="id" type="u" direction="in"/>
    </method>
    <method name="GetCapabilities">
      <arg name="capabilities" type="as" direction="out"/>
    </method>
    <method name="GetServerInformation">
      <arg name="name" type="s" direction="out"/>
      <arg name="vendor" type="s" direction="out"/>
      <arg name="version" type="s" direction="out"/>
      <arg name="spec_version" type="s" direction="out"/>
    </method>
    <signal name="NotificationClosed">
      <arg name="id" type="u"/>
      <arg name="reason" type="u"/>
    </signal>
    <signal name="ActionInvoked">
      <arg name="id" type="u"/>
      <arg name="action_key" type="s"/>
    </signal>
  </interface>
</node>
"""


@dataclass
class Notification:
    id: int
    app_name: str
    app_icon: str
    summary: str
    body: str
    actions: list[tuple[str, str]] = field(default_factory=list)
    hints: dict = field(default_factory=dict)
    timeout: int = 0  # milliseconds; 0 means never expire
    urgency: int = 1  # 0 low, 1 normal, 2 critical

    @property
    def desktop_entry(self) -> str:
        value = self.hints.get("desktop-entry", "")
        return value if isinstance(value, str) else ""

    @property
    def default_action(self) -> str | None:
        for key, _label in self.actions:
            if key == "default":
                return key
        return None

    @property
    def buttons(self) -> list[tuple[str, str]]:
        return [(key, label) for key, label in self.actions if key != "default"]


def parse_actions(raw: list[str] | None) -> list[tuple[str, str]]:
    """Turn the flat ``[key, label, key, label]`` list into pairs."""
    if not raw:
        return []
    return [(raw[i], raw[i + 1]) for i in range(0, len(raw) - 1, 2)]


def urgency_from_hints(hints: dict) -> int:
    value = hints.get("urgency", 1)
    try:
        value = int(value)
    except (TypeError, ValueError):
        return 1
    return min(2, max(0, value))


def resolve_timeout(expire_timeout: int, urgency: int, default_ms: int) -> int:
    """Map the spec timeout to a concrete one; 0 means "stay until dismissed".

    ``-1`` means the server decides. Critical notifications default to never
    expiring, which is what most daemons do for them.
    """
    if expire_timeout > 0:
        return expire_timeout
    if expire_timeout == 0:
        return 0
    if urgency >= 2:
        return 0
    return max(0, default_ms)


def build_notification(
    nid: int,
    app_name: str,
    app_icon: str,
    summary: str,
    body: str,
    actions: list[str] | None,
    hints: dict | None,
    expire_timeout: int,
    default_ms: int,
) -> Notification:
    hints = dict(hints or {})
    urgency = urgency_from_hints(hints)
    return Notification(
        id=nid,
        app_name=app_name or "",
        app_icon=app_icon or "",
        summary=summary or "",
        body=body or "",
        actions=parse_actions(actions),
        hints=hints,
        timeout=resolve_timeout(expire_timeout, urgency, default_ms),
        urgency=urgency,
    )


def load_icon(notification: Notification, size: int = 34):
    """Return a scaled ``GdkPixbuf`` for the notification, or ``None``."""
    theme = Gtk.IconTheme.get_default()
    names: list[str] = []

    icon = notification.app_icon
    if icon and os.path.isabs(icon) and os.path.exists(icon):
        try:
            return GdkPixbuf.Pixbuf.new_from_file_at_scale(icon, size, size, True)
        except GLib.Error:
            log.debug("cannot load icon file %s", icon)
    elif icon:
        names.append(icon)

    entry = notification.desktop_entry
    if entry:
        try:
            info = Gio.DesktopAppInfo.new(entry)
            gicon = info.get_icon() if info is not None else None
            if isinstance(gicon, Gio.ThemedIcon):
                names.extend(gicon.get_names())
            elif isinstance(gicon, Gio.FileIcon):
                path = gicon.get_file().get_path()
                if path:
                    return GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        path, size, size, True
                    )
        except (GLib.Error, AttributeError, TypeError):
            log.debug("cannot resolve desktop entry %s", entry)

    names.append("application-x-executable")
    for name in names:
        try:
            return theme.load_icon(name, size, Gtk.IconLookupFlags.FORCE_SIZE)
        except GLib.Error:
            continue
    return None


class NotificationServer:
    """Owns the notification bus name and turns D-Bus calls into callbacks."""

    def __init__(self, default_timeout: int = 6000) -> None:
        self.default_timeout = default_timeout
        self.on_notify = None  # Callable[[Notification], None]
        self.on_close = None  # Callable[[int], None]
        self.available = False
        self._stopping = False
        self._next_id = 1
        self._connection: Gio.DBusConnection | None = None
        self._owner_id = 0

    # -- lifecycle -----------------------------------------------------

    def start(self) -> bool:
        self._stopping = False
        self._owner_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            BUS_NAME,
            Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
            self._on_bus_acquired,
            self._on_name_acquired,
            self._on_name_lost,
        )
        return True

    def stop(self) -> None:
        self._stopping = True
        if self._owner_id:
            Gio.bus_unown_name(self._owner_id)
            self._owner_id = 0
        self._connection = None
        self.available = False

    def _on_bus_acquired(self, connection: Gio.DBusConnection, _name: str) -> None:
        try:
            info = Gio.DBusNodeInfo.new_for_xml(INTERFACE_XML)
            connection.register_object(
                OBJECT_PATH, info.interfaces[0], self._on_method, None, None
            )
        except GLib.Error:
            log.exception("cannot export %s", BUS_NAME)
            return
        self._connection = connection
        log.debug("notification bus connection ready")

    def _on_name_acquired(self, _connection, _name: str) -> None:
        self.available = True
        log.info("notification daemon listening on %s", BUS_NAME)

    def _on_name_lost(self, _connection, _name: str) -> None:
        if self._stopping:
            log.debug("released notification bus name")
        elif self.available:
            log.warning("lost notification bus name")
        else:
            log.info(
                "another notification daemon owns %s; notifications stay there",
                BUS_NAME,
            )
        self.available = False

    # -- D-Bus methods -------------------------------------------------

    def _on_method(
        self,
        _connection,
        _sender,
        _path,
        _interface,
        method,
        params,
        invocation,
    ) -> None:
        try:
            if method == "Notify":
                args = params.unpack()
                nid = self._notify(*args)
                invocation.return_value(GLib.Variant("(u)", (nid,)))
            elif method == "CloseNotification":
                (nid,) = params.unpack()
                self.close(nid, REASON_CLOSED)
                invocation.return_value(None)
            elif method == "GetCapabilities":
                invocation.return_value(
                    GLib.Variant(
                        "(as)",
                        (["body", "body-markup", "actions", "icon-static"],),
                    )
                )
            elif method == "GetServerInformation":
                invocation.return_value(
                    GLib.Variant(
                        "(ssss)", ("deshell", "deshell", __version__, "1.2")
                    )
                )
            else:
                invocation.return_error_literal(
                    Gio.DBusError,
                    Gio.DBusError.UNKNOWN_METHOD,
                    f"unknown method {method}",
                )
        except Exception:
            log.exception("notification method %s failed", method)
            invocation.return_dbus_error(
                "org.freedesktop.Notifications.Error",
                "internal error",
            )

    def _notify(
        self,
        app_name,
        replaces_id,
        app_icon,
        summary,
        body,
        actions,
        hints,
        expire_timeout,
    ) -> int:
        nid = replaces_id if replaces_id else self._next_id
        if not replaces_id:
            self._next_id += 1
        notification = build_notification(
            nid,
            app_name,
            app_icon,
            summary,
            body,
            actions,
            hints,
            expire_timeout,
            self.default_timeout,
        )
        log.debug(
            "notify %s from %r: %r (timeout=%sms urgency=%s)",
            nid,
            notification.app_name,
            notification.summary,
            notification.timeout,
            notification.urgency,
        )
        if self.on_notify is not None:
            self.on_notify(notification)
        return nid

    # -- outgoing signals ----------------------------------------------

    def _emit(self, signal: str, variant: GLib.Variant) -> None:
        if self._connection is None:
            return
        try:
            self._connection.emit_signal(
                None, OBJECT_PATH, BUS_NAME, signal, variant
            )
        except GLib.Error:
            log.debug("cannot emit %s", signal)

    def close(self, nid: int, reason: int = REASON_DISMISSED) -> None:
        if self.on_close is not None:
            self.on_close(nid)
        self._emit("NotificationClosed", GLib.Variant("(uu)", (nid, reason)))

    def invoke_action(self, nid: int, key: str) -> None:
        self._emit("ActionInvoked", GLib.Variant("(us)", (nid, key)))
        self.close(nid, REASON_DISMISSED)
