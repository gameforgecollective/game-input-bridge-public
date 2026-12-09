"""Optional virtual Xbox 360 controller for games that play better with sticks.

Uses the vgamepad package: ViGEmBus on Windows, uinput on Linux. Nothing here
loads until a controller tool is used, so the bridge works without it. A
virtual controller is not tied to a window, so the bridge only changes it while
the expected game is in front and returns it to neutral after every action.
"""

import threading

# Bridge names -> vgamepad XUSB_BUTTON names. Guide is left out on purpose:
# it opens system and launcher overlays rather than controlling the game.
BUTTONS = {
    "a": "XUSB_GAMEPAD_A", "b": "XUSB_GAMEPAD_B", "x": "XUSB_GAMEPAD_X", "y": "XUSB_GAMEPAD_Y",
    "lb": "XUSB_GAMEPAD_LEFT_SHOULDER", "rb": "XUSB_GAMEPAD_RIGHT_SHOULDER",
    "ls": "XUSB_GAMEPAD_LEFT_THUMB", "rs": "XUSB_GAMEPAD_RIGHT_THUMB",
    "start": "XUSB_GAMEPAD_START", "back": "XUSB_GAMEPAD_BACK",
    "dpad_up": "XUSB_GAMEPAD_DPAD_UP", "dpad_down": "XUSB_GAMEPAD_DPAD_DOWN",
    "dpad_left": "XUSB_GAMEPAD_DPAD_LEFT", "dpad_right": "XUSB_GAMEPAD_DPAD_RIGHT",
}
BUTTON_ALIASES = {"left_bumper": "lb", "right_bumper": "rb", "left_stick": "ls", "right_stick": "rs",
                  "select": "back", "view": "back", "menu": "start"}
MAX_BUTTONS = 4
SETUP_HINT = ("Install the optional controller support with "
              "'pip install -r requirements-gamepad.txt'. On Windows this also installs the "
              "ViGEmBus driver; on Linux the user needs write access to /dev/uinput.")

_lock = threading.RLock()
_pad = None


class GamepadUnavailable(RuntimeError):
    pass


def _number(name: str, value, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise ValueError(f"{name} must be a number from {low:g} to {high:g}.")
    if not low <= value <= high:
        raise ValueError(f"{name} must be from {low:g} to {high:g}.")
    return float(value)


def validate_state(*, left_x=0.0, left_y=0.0, right_x=0.0, right_y=0.0,
                   left_trigger=0.0, right_trigger=0.0, buttons=None) -> dict:
    """Check a controller state before any input. Stick Y is positive up."""
    state = {name: _number(name, value, -1.0, 1.0) for name, value in (
        ("left_x", left_x), ("left_y", left_y), ("right_x", right_x), ("right_y", right_y))}
    state["left_trigger"] = _number("left_trigger", left_trigger, 0.0, 1.0)
    state["right_trigger"] = _number("right_trigger", right_trigger, 0.0, 1.0)
    if buttons is None:
        buttons = []
    if not isinstance(buttons, list) or len(buttons) > MAX_BUTTONS:
        raise ValueError(f"buttons must be a list of up to {MAX_BUTTONS} controller buttons.")
    normalized = []
    for button in buttons:
        name = str(button).strip().casefold()
        name = BUTTON_ALIASES.get(name, name)
        if name not in BUTTONS:
            raise ValueError("Unsupported controller button. Use a, b, x, y, lb, rb, ls, rs, "
                             "start, back or dpad_up/down/left/right.")
        if name not in normalized:
            normalized.append(name)
    if {"dpad_up", "dpad_down"} <= set(normalized) or {"dpad_left", "dpad_right"} <= set(normalized):
        raise ValueError("Opposing d-pad directions cannot be held together.")
    state["buttons"] = normalized
    return state


def is_neutral(state: dict) -> bool:
    return not state["buttons"] and not any(
        state[name] for name in ("left_x", "left_y", "right_x", "right_y", "left_trigger", "right_trigger"))


def _module():
    try:
        import vgamepad
    except Exception as error:  # missing package, driver or uinput access
        raise GamepadUnavailable(f"Controller support is not available: {error}. {SETUP_HINT}") from error
    return vgamepad


def status() -> dict:
    """Report whether a virtual controller exists or could be created; creates nothing."""
    with _lock:
        if _pad is not None:
            return {"available": True, "connected": True, "type": "xbox360"}
    try:
        _module()
    except GamepadUnavailable as error:
        return {"available": False, "connected": False, "problem": str(error)}
    return {"available": True, "connected": False, "type": "xbox360"}


def connect():
    """Plug in one neutral virtual controller for this bridge process."""
    global _pad
    with _lock:
        if _pad is None:
            vgamepad = _module()
            try:
                pad = vgamepad.VX360Gamepad()
            except Exception as error:
                raise GamepadUnavailable(f"The virtual controller could not be created: {error}. {SETUP_HINT}") from error
            pad.reset()
            pad.update()
            _pad = pad
        return _pad


def apply(state: dict) -> None:
    """Send one complete controller state; anything not named is released."""
    vgamepad = _module()
    with _lock:
        pad = connect()
        pad.reset()
        for name in state["buttons"]:
            pad.press_button(button=getattr(vgamepad.XUSB_BUTTON, BUTTONS[name]))
        pad.left_joystick_float(x_value_float=state["left_x"], y_value_float=state["left_y"])
        pad.right_joystick_float(x_value_float=state["right_x"], y_value_float=state["right_y"])
        pad.left_trigger_float(value_float=state["left_trigger"])
        pad.right_trigger_float(value_float=state["right_trigger"])
        pad.update()


def neutral() -> bool:
    """Return the controller to rest. True when there was a controller to reset."""
    with _lock:
        if _pad is None:
            return False
        _pad.reset()
        _pad.update()
        return True


def _forget() -> None:
    """Drop the controller (tests and shutdown)."""
    global _pad
    with _lock:
        _pad = None
