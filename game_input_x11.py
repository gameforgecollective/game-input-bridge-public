"""Linux (X11) window, keyboard and relative-mouse access for the input bridge.

The Windows build uses user32 directly. On Linux the same jobs go through the X
server: the focused window's title and client area come from EWMH properties
(falling back to the input focus when no window manager publishes them), and
keys and relative mouse motion are injected with the XTest extension, which
games see like device input. Wayland sessions are refused because they do not
let one client read another's focus or inject input into it.
"""

import os
import threading

KEY_SYMBOLS = {
    "space": "space", "shift": "Shift_L", "ctrl": "Control_L",
    "escape": "Escape", "enter": "Return", "tab": "Tab",
    "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "backspace": "BackSpace", "delete": "Delete", "home": "Home", "end": "End",
    "pageup": "Prior", "pagedown": "Next",
    "/": "slash", "-": "minus", "=": "equal", ",": "comma", ".": "period",
    "\\": "backslash",
    **{f"f{number}": f"F{number}" for number in range(1, 13)},
}

_lock = threading.RLock()
_display = None


def session_problem() -> str | None:
    """Explain why this Linux session cannot be driven, or return None."""
    if (os.environ.get("XDG_SESSION_TYPE", "").casefold() == "wayland"
            or os.environ.get("WAYLAND_DISPLAY")):
        return ("This is a Wayland session. Linux support needs an X11 session; choose an "
                "Xorg/X11 session at the login screen (for example 'GNOME on Xorg' or 'Plasma (X11)').")
    if not os.environ.get("DISPLAY"):
        return "No X11 display is available (DISPLAY is not set). Run the bridge inside your desktop session."
    return None


def _connection():
    global _display
    with _lock:
        if _display is None:
            problem = session_problem()
            if problem:
                raise OSError(problem)
            from Xlib import display as xdisplay
            connection = xdisplay.Display()
            if not connection.has_extension("XTEST"):
                connection.close()
                raise OSError("The X server does not offer the XTEST extension needed for input.")
            _display = connection
        return _display


def _reset_connection() -> None:
    global _display
    with _lock:
        if _display is not None:
            try:
                _display.close()
            except Exception:
                pass
        _display = None


def _atom(connection, name: str) -> int:
    return connection.intern_atom(name)


def _text_property(connection, window, name: str) -> str | None:
    prop = window.get_full_property(_atom(connection, name), 0)
    if prop is None or not prop.value:
        return None
    value = prop.value
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, str):
        return value
    return bytes(value).decode("utf-8", "replace")


def _window_title(connection, window) -> str:
    return (_text_property(connection, window, "_NET_WM_NAME")
            or _text_property(connection, window, "WM_NAME") or "")


def _focused_window(connection):
    """Return the top-level window that has focus, or None."""
    root = connection.screen().root
    active = root.get_full_property(_atom(connection, "_NET_ACTIVE_WINDOW"), 0)
    if active is not None and len(active.value) and active.value[0]:
        return connection.create_resource_object("window", int(active.value[0]))
    focus = connection.get_input_focus().focus
    if not hasattr(focus, "id") or focus.id in (0, 1, root.id):  # None, PointerRoot, root
        return None
    # The focus may sit on an unnamed child; climb to the first named window.
    window = focus
    while window is not None and window.id != root.id:
        if _window_title(connection, window):
            return window
        window = window.query_tree().parent
    return focus


def _call(action):
    """Run one X request, reconnecting once if the server connection dropped."""
    with _lock:
        try:
            return action(_connection())
        except (ConnectionError, BrokenPipeError):
            _reset_connection()
            return action(_connection())


def active_window_title() -> str:
    def read(connection):
        window = _focused_window(connection)
        return _window_title(connection, window) if window is not None else ""
    try:
        return _call(read)
    except OSError:
        raise
    except Exception:
        # A window that closes mid-query is treated as no foreground window.
        return ""


def foreground_client_region() -> tuple[int, dict[str, int]]:
    def read(connection):
        from Xlib import X  # _call connects first, which checks the session
        window = _focused_window(connection)
        if window is None:
            raise OSError("Cannot locate the foreground game client area.")
        if window.get_attributes().map_state != X.IsViewable:
            raise ValueError("The game is minimized or has no visible client area.")
        geometry = window.get_geometry()
        origin = window.translate_coords(connection.screen().root, 0, 0)
        # translate_coords gives the root origin relative to the window.
        left, top = -origin.x, -origin.y
        if geometry.width < 2 or geometry.height < 2:
            raise ValueError("The game is minimized or has no visible client area.")
        return window.id, {"left": left, "top": top,
                           "width": geometry.width, "height": geometry.height}
    return _call(read)


def keycode_for(key: str) -> int:
    _connection()  # refuse unsupported sessions before touching Xlib
    from Xlib import XK
    symbol = XK.string_to_keysym(KEY_SYMBOLS.get(key, key))
    if not symbol:
        raise ValueError(f"No X keysym for {key}.")

    def lookup(connection):
        return connection.keysym_to_keycode(symbol)
    code = _call(lookup)
    if not code:
        raise ValueError(f"No physical key mapping for {key}.")
    return code


def send_key(key: str, *, up: bool) -> None:
    code = keycode_for(key)
    from Xlib import X
    from Xlib.ext import xtest

    def send(connection):
        xtest.fake_input(connection, X.KeyRelease if up else X.KeyPress, code)
        connection.sync()
    _call(send)


def send_relative_motion(dx: int, dy: int) -> None:
    _connection()  # refuse unsupported sessions before touching Xlib
    from Xlib import X
    from Xlib.ext import xtest

    def send(connection):
        xtest.fake_input(connection, X.MotionNotify, detail=True, x=dx, y=dy)
        connection.sync()
    _call(send)
