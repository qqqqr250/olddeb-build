"""Global hotkeys through XGrabKey on a private Xlib connection.

GTK has no portable global-hotkey API on X11, so a dedicated connection runs
XNextEvent in a daemon thread and posts the callback onto the GTK main loop.
"""

from __future__ import annotations

import ctypes
import logging
import re
import threading

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib  # noqa: E402

from .x11 import Display, Window, _lib  # noqa: E402

log = logging.getLogger(__name__)

KeyPress = 2
GrabModeAsync = 1
KeyPressMask = 1 << 0

SHIFT_MASK = 1 << 0
CONTROL_MASK = 1 << 2
MOD1_MASK = 1 << 3  # Alt
MOD4_MASK = 1 << 6  # Super

MODIFIERS = {
    "shift": SHIFT_MASK,
    "ctrl": CONTROL_MASK,
    "control": CONTROL_MASK,
    "alt": MOD1_MASK,
    "mod1": MOD1_MASK,
    "super": MOD4_MASK,
    "mod4": MOD4_MASK,
}

_lib.XStringToKeysym.argtypes = [ctypes.c_char_p]
_lib.XStringToKeysym.restype = ctypes.c_ulong
_lib.XKeysymToKeycode.argtypes = [Display, ctypes.c_ulong]
_lib.XKeysymToKeycode.restype = ctypes.c_ubyte
_lib.XGrabKey.argtypes = [
    Display,
    ctypes.c_int,
    ctypes.c_uint,
    Window,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
]
_lib.XGrabKey.restype = None
_lib.XUngrabKey.argtypes = [Display, ctypes.c_int, ctypes.c_uint, Window]
_lib.XNextEvent.argtypes = [Display, ctypes.c_void_p]
_lib.XNextEvent.restype = ctypes.c_int
_lib.XSelectInput.argtypes = [Display, Window, ctypes.c_long]
_lib.XSelectInput.restype = ctypes.c_int
_lib.XSetErrorHandler.argtypes = [ctypes.c_void_p]
_lib.XSetErrorHandler.restype = ctypes.c_void_p


class _XKeyEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", Display),
        ("window", Window),
        ("root", Window),
        ("subwindow", Window),
        ("time", ctypes.c_ulong),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("x_root", ctypes.c_int),
        ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("keycode", ctypes.c_uint),
        ("same_screen", ctypes.c_int),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xkey", _XKeyEvent),
        ("pad", ctypes.c_long * 24),
    ]


def parse_accelerator(accelerator: str) -> tuple[int, str]:
    """Turn ``"<Super>space"`` into a modifier mask and a keysym name."""
    modifiers = 0
    for name in re.findall(r"<([^>]+)>", accelerator):
        mask = MODIFIERS.get(name.lower())
        if mask is None:
            raise ValueError(f"unknown modifier <{name}>")
        modifiers |= mask
    key = re.sub(r"<[^>]+>", "", accelerator).strip()
    if not key:
        raise ValueError(f"no key in accelerator {accelerator!r}")
    return modifiers, key


class Hotkey:
    """Grab one accelerator and call ``callback`` whenever it fires."""

    def __init__(self, accelerator: str, callback) -> None:
        self.accelerator = accelerator
        self.callback = callback
        self._thread: threading.Thread | None = None
        self._display = None

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._run, name="deshell-hotkey", daemon=True
        )
        self._thread.start()

    # -- worker --------------------------------------------------------

    def _run(self) -> None:
        try:
            modifiers, key = parse_accelerator(self.accelerator)
        except ValueError as exc:
            log.error("invalid hotkey %r: %s", self.accelerator, exc)
            return

        display = _lib.XOpenDisplay(None)
        if not display:
            log.error("hotkey: cannot open display")
            return
        self._display = display

        keysym = _lib.XStringToKeysym(key.encode())
        keycode = _lib.XKeysymToKeycode(display, keysym)
        if not keycode:
            log.error("hotkey: unknown key %r", key)
            return

        root = _lib.XDefaultRootWindow(display)

        failures: list[bool] = []

        def _on_error(_display, _event):
            failures.append(True)
            return 0

        handler = ctypes.CFUNCTYPE(ctypes.c_int, Display, ctypes.c_void_p)(_on_error)

        # Caps Lock and Num Lock alter the modifier state, so grab all four
        # combinations; otherwise the hotkey dies when either is on.
        lock_combos = [0, 1 << 1, 1 << 4, (1 << 1) | (1 << 4)]
        previous = _lib.XSetErrorHandler(ctypes.cast(handler, ctypes.c_void_p))
        try:
            for extra in lock_combos:
                _lib.XGrabKey(
                    display,
                    keycode,
                    modifiers | extra,
                    root,
                    False,
                    GrabModeAsync,
                    GrabModeAsync,
                )
            _lib.XSync(display, False)
        finally:
            _lib.XSetErrorHandler(previous)

        if failures:
            log.warning(
                "hotkey %s is already grabbed by another client", self.accelerator
            )
        else:
            log.info("hotkey %s grabbed", self.accelerator)

        _lib.XSelectInput(display, root, KeyPressMask)

        event = _XEvent()
        while True:
            _lib.XNextEvent(display, ctypes.byref(event))
            if event.type == KeyPress:
                GLib.idle_add(self._fire)

    def _fire(self) -> bool:
        try:
            self.callback()
        except Exception:
            log.exception("hotkey callback failed")
        return False
