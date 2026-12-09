"""Linux (X11) support: offline checks, plus a live test on a virtual display."""

import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from importlib.metadata import PackageNotFoundError, distribution
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

import game_input_x11 as x11
from game_input_controls import ALLOWED_KEYS

ROOT = Path(__file__).resolve().parent
HAS_XLIB = find_spec("Xlib") is not None


def installed(package: str) -> bool:
    """Check the install, not sys.modules, which may hold the offline stub."""
    try:
        distribution(package)
    except PackageNotFoundError:
        return False
    return True


class SessionCheckTests(unittest.TestCase):
    def test_wayland_session_is_refused_with_guidance(self):
        with patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}):
            self.assertIn("X11 session", x11.session_problem())
        with patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, clear=True):
            self.assertIn("Wayland", x11.session_problem())

    def test_missing_display_is_refused(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIn("DISPLAY", x11.session_problem())

    def test_x11_session_is_accepted(self):
        with patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}, clear=True):
            self.assertIsNone(x11.session_problem())

    def test_refused_session_sends_nothing(self):
        # Runs without python-xlib too: the session is checked before Xlib is imported.
        x11._reset_connection()
        with patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}):
            with self.assertRaisesRegex(OSError, "Wayland"):
                x11.send_key("w", up=False)
            with self.assertRaisesRegex(OSError, "Wayland"):
                x11.send_relative_motion(5, 0)
            with self.assertRaisesRegex(OSError, "Wayland"):
                x11.foreground_client_region()


@unittest.skipUnless(HAS_XLIB, "python-xlib is installed with pyautogui on Linux")
class KeyMappingTests(unittest.TestCase):
    def test_every_allowed_key_has_an_x_keysym(self):
        from Xlib import XK
        for key in sorted(ALLOWED_KEYS):
            with self.subTest(key=key):
                self.assertTrue(XK.string_to_keysym(x11.KEY_SYMBOLS.get(key, key)))


DRIVER = textwrap.dedent("""
    import json, sys, time
    sys.path.insert(0, sys.argv[1])
    from Xlib import display, X
    d = display.Display(); root = d.screen().root
    def find(win):
        # Focus only a shown window; X rejects focus on an unmapped one.
        if (win.get_wm_name() == "Camera Mode"
                and win.get_attributes().map_state == X.IsViewable):
            return win
        for child in win.query_tree().children:
            hit = find(child)
            if hit:
                return hit
    for _ in range(100):
        target = find(root)
        if target:
            break
        time.sleep(0.05)
    target.set_input_focus(X.RevertToParent, X.CurrentTime); d.sync()
    import game_input_mcp as bridge
    report = {"title": bridge.inspect_active_window()["title"]}
    for key in ("h", "i", "enter"):
        bridge.tap_key("Camera Mode", key, 30)
    before = root.query_pointer()
    report["move"] = bridge.move_mouse("Camera Mode", 37, -21, 40)["events_sent"]
    after = root.query_pointer()
    report["delta"] = [after.root_x - before.root_x, after.root_y - before.root_y]
    shot = bridge.play_step("Camera Mode", [], settle_ms=0)
    report["shot"] = [shot.structuredContent["screenshot_available"],
                      shot.structuredContent.get("source_width")]
    meta = shot.structuredContent
    zoom = bridge.zoom_view("Camera", 0, 0, 40, 20, meta["image_width"], meta["image_height"])
    report["zoom"] = [zoom.structuredContent["image_width"], zoom.structuredContent["capture_scope"]]
    try:
        bridge.tap_key("Other Window", "w", 30)
        report["wrong_window"] = "accepted"
    except ValueError:
        report["wrong_window"] = "refused"
    print(json.dumps(report))
""")


@unittest.skipUnless(sys.platform.startswith("linux") and HAS_XLIB and installed("pyautogui")
                     and shutil.which("Xvfb") and shutil.which("xterm"),
                     "needs Linux with Xvfb, xterm and pyautogui")
class LiveX11Tests(unittest.TestCase):
    """Send real input to an xterm on a private virtual display."""

    def test_keys_mouse_and_capture_reach_the_focused_window(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            typed = folder / "typed.txt"
            auth = folder / "Xauthority"
            auth.touch()
            display_number = 90 + os.getpid() % 9
            env = {k: v for k, v in os.environ.items()
                   if k not in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE")}
            env.update(DISPLAY=f":{display_number}", XAUTHORITY=str(auth),
                       GAME_INPUT_LEARNING_DB=str(folder / "learning.sqlite3"))
            server = subprocess.Popen(["Xvfb", f":{display_number}", "-screen", "0", "1024x768x24"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.addCleanup(lambda: (server.kill(), server.wait()))
            time.sleep(0.8)
            terminal = subprocess.Popen(
                ["xterm", "-T", "Camera Mode", "-geometry", "60x20+120+90",
                 "-e", "sh", "-c", f"stty -echo; cat > '{typed}'"],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.addCleanup(lambda: (terminal.kill(), terminal.wait()))
            result = subprocess.run([sys.executable, "-c", DRIVER, str(ROOT)], env=env,
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr[-2000:])
            import json
            report = json.loads(result.stdout.strip().splitlines()[-1])
            self.assertEqual(report["title"], "Camera Mode")
            self.assertEqual(report["delta"], [37, -21])
            self.assertGreater(report["move"], 0)
            self.assertTrue(report["shot"][0])
            self.assertGreater(report["shot"][1], 100)
            self.assertEqual(report["zoom"], [160, "zoomed_game_region"])  # 4x, sharp PNG
            self.assertEqual(report["wrong_window"], "refused")
            for _ in range(20):
                if typed.exists() and typed.read_text() == "hi\n":
                    break
                time.sleep(0.05)
            self.assertEqual(typed.read_text(), "hi\n")


if __name__ == "__main__":
    unittest.main()
