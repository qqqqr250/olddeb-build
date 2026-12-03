"""Session concerns: single-instance locking and clean shutdown."""

from __future__ import annotations

import fcntl
import logging
import os
import signal
from pathlib import Path

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib  # noqa: E402

log = logging.getLogger(__name__)


class SingleInstance:
    """Advisory lock so a second shell cannot fight over struts and hotkeys."""

    def __init__(self, name: str = "deshell") -> None:
        runtime = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
        self.path = Path(runtime) / f"{name}-{os.getuid()}.lock"
        self._handle = None

    def acquire(self) -> bool:
        try:
            handle = open(self.path, "w")
        except OSError as exc:
            # A read-only runtime dir should not stop the shell from starting.
            log.warning("cannot create lock %s: %s", self.path, exc)
            return True
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            return False
        handle.write(str(os.getpid()))
        handle.flush()
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            fcntl.flock(self._handle, fcntl.LOCK_UN)
            self._handle.close()
        except OSError:
            pass
        self._handle = None


def install_signal_handlers(callback) -> None:
    """Run ``callback`` on SIGINT/SIGTERM through the GLib main loop."""

    def _handler() -> bool:
        callback()
        return False

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, _handler)
        except Exception:
            log.exception("could not install handler for signal %s", sig)
