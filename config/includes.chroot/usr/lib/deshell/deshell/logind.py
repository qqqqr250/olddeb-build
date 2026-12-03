"""logind integration for session actions, with a hard sandbox guard.

The nested test server shares the real machine's logind, so every destructive
call is refused when ``DESHELL_SANDBOX=1`` (set by ``run-nested.sh``).
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

log = logging.getLogger(__name__)

BUS_NAME = "org.freedesktop.login1"
OBJECT_PATH = "/org/freedesktop/login1"
INTERFACE = "org.freedesktop.login1.Manager"

LOCKERS = (
    ("light-locker-command", ["-l"]),
    ("xdg-screensaver", ["lock"]),
    ("xfce4-screensaver-command", ["-l"]),
)


def sandboxed() -> bool:
    return os.environ.get("DESHELL_SANDBOX") == "1"


class PowerManager:
    def __init__(self, sandbox: bool | None = None) -> None:
        self.sandbox = sandboxed() if sandbox is None else sandbox
        self._proxy = None

    # -- plumbing ------------------------------------------------------

    def _get_proxy(self):
        if self._proxy is None:
            self._proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SYSTEM,
                Gio.DBusProxyFlags.NONE,
                None,
                BUS_NAME,
                OBJECT_PATH,
                INTERFACE,
                None,
            )
        return self._proxy

    def _call(self, method: str, params: GLib.Variant | None = None) -> bool:
        if self.sandbox:
            log.info("sandbox: refusing %s (no real action taken)", method)
            return False
        try:
            self._get_proxy().call_sync(
                method, params, Gio.DBusCallFlags.NONE, 5000, None
            )
            log.info("logind: %s requested", method)
            return True
        except Exception:
            log.exception("logind: %s failed", method)
            return False

    def _can(self, action: str) -> bool:
        try:
            reply = self._get_proxy().call_sync(
                f"Can{action}", None, Gio.DBusCallFlags.NONE, 1500, None
            )
            return reply.unpack()[0] == "yes"
        except Exception as exc:
            log.debug("logind: Can%s unavailable: %s", action, exc)
            return False

    # -- queries -------------------------------------------------------

    def can_suspend(self) -> bool:
        return self._can("Suspend")

    def can_power_off(self) -> bool:
        return self._can("PowerOff")

    # -- actions -------------------------------------------------------

    def suspend(self) -> bool:
        return self._call("Suspend", GLib.Variant("(b)", (True,)))

    def reboot(self) -> bool:
        return self._call("Reboot", GLib.Variant("(b)", (True,)))

    def power_off(self) -> bool:
        return self._call("PowerOff", GLib.Variant("(b)", (True,)))

    def log_out(self) -> bool:
        session = os.environ.get("XDG_SESSION_ID", "")
        if not session:
            log.error("cannot log out: XDG_SESSION_ID is unset")
            return False
        return self._call("TerminateSession", GLib.Variant("(s)", (session,)))

    def lock(self) -> bool:
        if self.sandbox:
            log.info("sandbox: refusing Lock (no real action taken)")
            return False
        for command, args in LOCKERS:
            if shutil.which(command):
                try:
                    subprocess.run([command, *args], check=False, timeout=5)
                    return True
                except Exception:
                    log.exception("lock command %s failed", command)
        log.warning("no screen locker found")
        return False
