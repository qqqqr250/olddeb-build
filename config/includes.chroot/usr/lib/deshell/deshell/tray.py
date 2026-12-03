"""XEmbed system tray manager.

The tray protocol predates GTK: a manager owns the ``_NET_SYSTEM_TRAY_S<n>``
selection on the root window, announces itself with a ``MANAGER`` client
message, and then receives ``_NET_SYSTEM_TRAY_OPCODE`` messages asking it to
embed client windows. ``Gtk.Socket`` does the actual embedding (reparenting,
XEMBED messages, sizing).

GTK does not expose ``gdk_window_add_filter`` through PyGObject, so the
selection owner window lives on a private Xlib connection that is polled in a
daemon thread. Dock requests are handed to the GTK main loop with
``GLib.idle_add``.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import threading
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

log = logging.getLogger(__name__)

Display = ctypes.c_void_p
Window = ctypes.c_ulong
Atom = ctypes.c_ulong
Time = ctypes.c_ulong

CLIENT_MESSAGE = 33
SELECTION_CLEAR = 29

SYSTEM_TRAY_REQUEST_DOCK = 0
SYSTEM_TRAY_BEGIN_MESSAGE = 1
SYSTEM_TRAY_CANCEL_MESSAGE = 2

STRUCTURE_NOTIFY_MASK = 1 << 17
PROP_MODE_REPLACE = 0

_lib = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")

_lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
_lib.XOpenDisplay.restype = Display
_lib.XCloseDisplay.argtypes = [Display]
_lib.XCloseDisplay.restype = ctypes.c_int
_lib.XDefaultRootWindow.argtypes = [Display]
_lib.XDefaultRootWindow.restype = Window
_lib.XInternAtom.argtypes = [Display, ctypes.c_char_p, ctypes.c_int]
_lib.XInternAtom.restype = Atom
_lib.XGetSelectionOwner.argtypes = [Display, Atom]
_lib.XGetSelectionOwner.restype = Window
_lib.XSetSelectionOwner.argtypes = [Display, Atom, Window, Time]
_lib.XSetSelectionOwner.restype = ctypes.c_int
_lib.XCreateSimpleWindow.argtypes = [
    Display,
    Window,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_uint,
    ctypes.c_uint,
    ctypes.c_uint,
    ctypes.c_ulong,
    ctypes.c_ulong,
]
_lib.XCreateSimpleWindow.restype = Window
_lib.XDestroyWindow.argtypes = [Display, Window]
_lib.XDestroyWindow.restype = ctypes.c_int
_lib.XSendEvent.argtypes = [Display, Window, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
_lib.XSendEvent.restype = ctypes.c_int
_lib.XChangeProperty.argtypes = [
    Display,
    Window,
    Atom,
    Atom,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_int,
]
_lib.XChangeProperty.restype = ctypes.c_int
_lib.XSync.argtypes = [Display, ctypes.c_int]
_lib.XSync.restype = ctypes.c_int
_lib.XFlush.argtypes = [Display]
_lib.XFlush.restype = ctypes.c_int
_lib.XPending.argtypes = [Display]
_lib.XPending.restype = ctypes.c_int
_lib.XNextEvent.argtypes = [Display, ctypes.c_void_p]
_lib.XNextEvent.restype = ctypes.c_int
_lib.XGetWindowAttributes.argtypes = [Display, Window, ctypes.c_void_p]
_lib.XGetWindowAttributes.restype = ctypes.c_int
_lib.XVisualIDFromVisual.argtypes = [ctypes.c_void_p]
_lib.XVisualIDFromVisual.restype = ctypes.c_ulong


class _XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", Window),
        ("message_type", Atom),
        ("format", ctypes.c_int),
        ("data", ctypes.c_long * 5),
    ]


class _XSelectionClearEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", Window),
        ("selection", Atom),
        ("time", Time),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [("type", ctypes.c_int), ("pad", ctypes.c_long * 24)]


class _XWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("border_width", ctypes.c_int),
        ("depth", ctypes.c_int),
        ("visual", ctypes.c_void_p),
        ("root", Window),
        ("class_", ctypes.c_int),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("map_installed", ctypes.c_int),
        ("map_state", ctypes.c_int),
        ("all_event_masks", ctypes.c_long),
        ("your_event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("screen", ctypes.c_void_p),
    ]


def selection_name(screen: int) -> str:
    return f"_NET_SYSTEM_TRAY_S{screen}"


class TrayManager:
    """Owns the tray selection and reports dock requests.

    ``on_dock(xid)`` is called on the GTK main loop for every client that
    asks to be embedded. ``on_release()`` is called when another manager takes
    the selection away.
    """

    def __init__(self) -> None:
        self.on_dock = None  # Callable[[int], None]
        self.on_release = None  # Callable[[], None]
        self._display = None
        self._root = 0
        self._window = 0
        self._selection = 0
        self._opcode = 0
        self._screen = 0
        self._running = False
        self._owner = False
        self._thread: threading.Thread | None = None

    @property
    def active(self) -> bool:
        return self._owner

    # -- lifecycle -----------------------------------------------------

    def start(self, screen: int = 0, manager_xid: int = 0, icon_size: int = 24) -> bool:
        if self._display is not None:
            return self._owner
        display = _lib.XOpenDisplay(None)
        if not display:
            log.warning("tray: cannot open X display")
            return False

        self._screen = screen
        self._selection = _lib.XInternAtom(
            display, selection_name(screen).encode(), 0
        )
        self._opcode = _lib.XInternAtom(
            display, b"_NET_SYSTEM_TRAY_OPCODE", 0
        )
        owner = _lib.XGetSelectionOwner(display, self._selection)
        if owner:
            log.info(
                "another system tray manager owns %s; not embedding icons",
                selection_name(screen),
            )
            _lib.XCloseDisplay(display)
            return False

        root = _lib.XDefaultRootWindow(display)
        window = _lib.XCreateSimpleWindow(display, root, 0, 0, 1, 1, 0, 0, 0)
        _lib.XSetSelectionOwner(display, self._selection, window, 0)
        _lib.XSync(display, 0)
        if _lib.XGetSelectionOwner(display, self._selection) != window:
            log.warning("tray: could not acquire %s", selection_name(screen))
            _lib.XDestroyWindow(display, window)
            _lib.XCloseDisplay(display)
            return False

        self._display = display
        self._root = root
        self._window = window
        self._set_orientation(display, window)
        self._set_icon_size(display, window, icon_size)
        if manager_xid:
            self._set_visual(display, window, manager_xid)
        self._announce(display, root, self._selection, window)
        self._owner = True
        self._running = True
        self._thread = threading.Thread(
            target=self._event_loop, name="tray", daemon=True
        )
        self._thread.start()
        log.info("system tray manager owns %s", selection_name(screen))
        return True

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        display = self._display
        if display is None:
            return
        if (
            self._window
            and _lib.XGetSelectionOwner(display, self._selection) == self._window
        ):
            _lib.XSetSelectionOwner(display, self._selection, 0, 0)
            _lib.XFlush(display)
        if self._window:
            _lib.XDestroyWindow(display, self._window)
        _lib.XCloseDisplay(display)
        self._display = None
        self._window = 0
        self._owner = False

    # -- protocol ------------------------------------------------------

    def _set_orientation(self, display, window: Window) -> None:
        orientation = _lib.XInternAtom(
            display, b"_NET_SYSTEM_TRAY_ORIENTATION", 0
        )
        self._set_cardinal(display, window, orientation, 0)

    def _set_icon_size(self, display, window: Window, size: int) -> None:
        atom = _lib.XInternAtom(display, b"_NET_SYSTEM_TRAY_ICON_SIZE", 0)
        self._set_cardinal(display, window, atom, size)

    def _set_cardinal(self, display, window: Window, atom: Atom, value: int) -> None:
        cardinal = _lib.XInternAtom(display, b"CARDINAL", 0)
        data = (ctypes.c_long * 1)(value)
        _lib.XChangeProperty(
            display,
            window,
            atom,
            cardinal,
            32,
            PROP_MODE_REPLACE,
            ctypes.cast(data, ctypes.c_void_p),
            1,
        )
        _lib.XFlush(display)

    def _set_visual(self, display, window: Window, manager_xid: int) -> None:
        """Advertise the panel's visual so clients realise matching windows.

        The panel uses the RGBA visual; without this property tray clients
        pick the system visual, fail to match the socket, and re-realise in a
        loop instead of staying embedded.
        """
        attributes = _XWindowAttributes()
        if not _lib.XGetWindowAttributes(
            display, manager_xid, ctypes.byref(attributes)
        ):
            log.debug("tray: cannot read visual of window %#x", manager_xid)
            return
        visual_id = _lib.XVisualIDFromVisual(attributes.visual)
        atom = _lib.XInternAtom(display, b"_NET_SYSTEM_TRAY_VISUAL", 0)
        visualid_type = _lib.XInternAtom(display, b"VISUALID", 0)
        data = (ctypes.c_long * 1)(visual_id)
        _lib.XChangeProperty(
            display,
            window,
            atom,
            visualid_type,
            32,
            PROP_MODE_REPLACE,
            ctypes.cast(data, ctypes.c_void_p),
            1,
        )
        _lib.XFlush(display)
        log.debug("tray: advertising visual %#x", visual_id)

    def _announce(self, display, root: Window, selection: Atom, window: Window) -> None:
        event = _XClientMessageEvent()
        event.type = CLIENT_MESSAGE
        event.window = root
        event.message_type = _lib.XInternAtom(display, b"MANAGER", 0)
        event.format = 32
        event.data[0] = 0  # CurrentTime
        event.data[1] = selection
        event.data[2] = window
        _lib.XSendEvent(
            display,
            root,
            0,
            STRUCTURE_NOTIFY_MASK,
            ctypes.cast(ctypes.byref(event), ctypes.c_void_p),
        )
        _lib.XFlush(display)

    # -- event thread --------------------------------------------------

    def _event_loop(self) -> None:
        display = self._display
        event = _XEvent()
        while self._running:
            while _lib.XPending(display):
                _lib.XNextEvent(display, ctypes.byref(event))
                if event.type == CLIENT_MESSAGE:
                    message = ctypes.cast(
                        ctypes.byref(event),
                        ctypes.POINTER(_XClientMessageEvent),
                    ).contents
                    if message.message_type == self._opcode:
                        log.debug(
                            "tray: opcode message format=%s data=%s",
                            message.format,
                            list(message.data),
                        )
                    if (
                        message.message_type == self._opcode
                        and message.format == 32
                        and message.data[1] == SYSTEM_TRAY_REQUEST_DOCK
                    ):
                        xid = message.data[2]
                        log.debug("tray: dock request for window %#x", xid)
                        if self.on_dock is not None:
                            GLib.idle_add(self.on_dock, xid)
                elif event.type == SELECTION_CLEAR:
                    clear = ctypes.cast(
                        ctypes.byref(event),
                        ctypes.POINTER(_XSelectionClearEvent),
                    ).contents
                    if clear.selection == self._selection:
                        self._owner = False
                        if self.on_release is not None:
                            GLib.idle_add(self.on_release)
                        return
            time.sleep(0.05)
