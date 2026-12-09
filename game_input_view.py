"""Fast, foreground-game-only screenshots for the input bridge."""

import ctypes
import io
import sys
from ctypes import wintypes

from mcp.server.fastmcp import Image


def foreground_client_region() -> tuple[int, dict[str, int]]:
    """Return the foreground window id and its client area in desktop pixels."""
    if sys.platform.startswith("linux"):
        import game_input_x11
        return game_input_x11.foreground_client_region()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    hwnd = user32.GetForegroundWindow()
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not hwnd or not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        raise OSError("Cannot locate the foreground game client area.")
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        raise OSError("Cannot locate the game on the desktop.")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width < 2 or height < 2:
        raise ValueError("The game is minimized or has no visible client area.")
    return hwnd, {"left": origin.x, "top": origin.y, "width": width, "height": height}


ZOOM_TARGET = 768
MAX_ZOOM = 4
MAX_VIEW_WIDTH = 1280
MIN_VIEW_WIDTH = 320


def open_capture():
    """Screen capture handle; newer mss names the class MSS and deprecates mss()."""
    import mss
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def validate_view_max_width(value) -> int:
    """Smaller images are quicker for an assistant to read; zoom_view restores detail."""
    if value is None:
        return MAX_VIEW_WIDTH
    if isinstance(value, bool) or not isinstance(value, int) or not MIN_VIEW_WIDTH <= value <= MAX_VIEW_WIDTH:
        raise ValueError(f"view_max_width must be a whole number from {MIN_VIEW_WIDTH} to {MAX_VIEW_WIDTH}.")
    return value


def capture_game_view(expected_hwnd: int, require_focus, crop: dict | None = None,
                      max_width: int = MAX_VIEW_WIDTH) -> tuple[Image, dict]:
    """Capture the foreground game, or with crop (client pixels) an enlarged part of it."""
    from PIL import Image as PillowImage

    require_focus()
    hwnd, region = foreground_client_region()
    if hwnd != expected_hwnd:
        raise ValueError("The foreground game window changed; no screenshot was captured.")
    grab = region
    if crop is not None:
        if (crop["left"] < 0 or crop["top"] < 0 or crop["width"] < 1 or crop["height"] < 1
                or crop["left"] + crop["width"] > region["width"]
                or crop["top"] + crop["height"] > region["height"]):
            raise ValueError("The zoom area must stay inside the game window.")
        grab = {"left": region["left"] + crop["left"], "top": region["top"] + crop["top"],
                "width": crop["width"], "height": crop["height"]}
    with open_capture() as capture:
        shot = capture.grab(grab)
    require_focus()
    current_hwnd, current_region = foreground_client_region()
    if current_hwnd != hwnd or current_region != region:
        raise ValueError("The game window changed during capture; the image was discarded.")
    frame = PillowImage.frombytes("RGB", shot.size, shot.raw, "raw", "BGRX")
    if crop is not None:
        # Whole-pixel enlargement keeps small text and grid lines sharp.
        factor = max(1, min(MAX_ZOOM, ZOOM_TARGET // max(frame.width, frame.height)))
        if factor > 1:
            frame = frame.resize((frame.width * factor, frame.height * factor), PillowImage.NEAREST)
        if frame.width > MAX_VIEW_WIDTH:
            frame = frame.resize((MAX_VIEW_WIDTH, round(frame.height * MAX_VIEW_WIDTH / frame.width)))
        output = io.BytesIO()
        frame.save(output, format="PNG", optimize=True)
        data = output.getvalue()
        return Image(data=data, format="png"), {
            "source_width": region["width"], "source_height": region["height"],
            "zoom_source": dict(crop), "image_width": frame.width, "image_height": frame.height,
            "image_bytes": len(data), "capture_scope": "zoomed_game_region",
        }
    max_width = validate_view_max_width(max_width)
    if frame.width > max_width:
        frame = frame.resize((max_width, max(2, round(frame.height * max_width / frame.width))))
    output = io.BytesIO()
    frame.save(output, format="JPEG", quality=78)
    data = output.getvalue()
    return Image(data=data, format="jpeg"), {
        "source_width": region["width"], "source_height": region["height"],
        "image_width": frame.width, "image_height": frame.height,
        "image_bytes": len(data), "capture_scope": "foreground_game_client",
    }
