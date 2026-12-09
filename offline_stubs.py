"""Let the offline tests load the bridge where pyautogui or Windows APIs are missing.

Import this before game_input_mcp. On Windows with pyautogui installed it
changes nothing.
"""

import ctypes
import sys
import types

if "pyautogui" not in sys.modules:
    try:
        import pyautogui  # noqa: F401
    except Exception:
        stub = types.ModuleType("pyautogui")

        class FailSafeException(Exception):
            pass

        def _not_available(*_args, **_kwargs):
            raise RuntimeError("pyautogui is not installed; this test must patch it")

        stub.FailSafeException = FailSafeException
        stub.FAILSAFE = True
        stub.PAUSE = 0
        stub.__getattr__ = lambda name: _not_available  # any other pyautogui call
        stub.failSafeCheck = lambda: None
        stub.platformModule = types.SimpleNamespace(keyboardMapping={})
        sys.modules["pyautogui"] = stub

# Windows-only ctypes names the bridge touches; the tests patch the DLL itself.
if not hasattr(ctypes, "WinDLL"):
    _last_error = [0]
    ctypes.WinDLL = None
    ctypes.set_last_error = lambda value: _last_error.__setitem__(0, value)
    ctypes.get_last_error = lambda: _last_error[0]
    ctypes.WinError = lambda code=None, descr=None: OSError(code, descr or f"Windows error {code}")
