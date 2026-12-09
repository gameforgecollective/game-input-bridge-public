"""Regression checks for game camera input; no input reaches the desktop."""

import ctypes
from ctypes import wintypes
import struct
import unittest
from unittest.mock import Mock, patch

import offline_stubs  # noqa: F401  (must load before the bridge)
import game_input_mcp as bridge

# These tests drive the Windows input path with a mocked user32 on any OS.
bridge.IS_LINUX = False


class RelativeCameraInputTests(unittest.TestCase):
    def setUp(self):
        self.packets = []

        def capture(count, pointer, size):
            self.assertEqual(count, 1)
            self.packets.append(ctypes.string_at(pointer, size))
            return 1

        self.native = Mock()
        self.native.SendInput = Mock(side_effect=capture)
        self.dll_patch = patch.object(ctypes, "WinDLL", return_value=self.native)
        self.dll_patch.start()
        self.addCleanup(self.dll_patch.stop)
        self.target_patch = patch.object(bridge, "active_window_title", return_value="Camera Mode")
        self.target_patch.start()
        self.addCleanup(self.target_patch.stop)
        # Re-entering the old desktop cursor path must fail this regression.
        self.cursor_patch = patch.object(bridge.pyautogui, "moveRel", side_effect=AssertionError("desktop cursor positioning cannot drive the camera"))
        self.cursor_patch.start()
        self.addCleanup(self.cursor_patch.stop)

    @unittest.skipUnless(ctypes.sizeof(wintypes.LONG) == 4, "checks the Windows SendInput layout")
    def test_camera_uses_signed_relative_input_with_correct_native_layout(self):
        result = bridge.move_mouse("Camera Mode", 57, -23, 35)
        self.assertTrue(self.packets, "No relative mouse events were sent")
        movements = []
        for packet in self.packets:
            self.assertEqual(len(packet), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
            self.assertEqual(struct.unpack_from("<I", packet)[0], 0)
            offset = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4
            dx, dy, data, flags = struct.unpack_from("<llII", packet, offset)
            self.assertEqual(data, 0)
            self.assertTrue(flags & 0x0001)
            self.assertFalse(flags & 0x8000, "Camera events must not use absolute coordinates")
            movements.append((dx, dy))
        self.assertEqual(tuple(map(sum, zip(*movements))), (57, -23))
        self.assertGreater(len(movements), 1, "Timed movement must be split into smooth steps")
        self.assertTrue(all(abs(x) <= 15 and abs(y) <= 6 for x, y in movements))
        self.assertEqual(result["backend"], "sendinput_relative")
        self.assertEqual(result["events_sent"], len(self.packets))
        self.assertIs(result["camera_motion_verified"], False)

    def test_native_rejection_is_reported_as_failure(self):
        self.native.SendInput.side_effect = None
        self.native.SendInput.return_value = 0
        with self.assertRaises(OSError):
            bridge.move_mouse("Camera Mode", 10, 0, 1)

    def test_plain_relative_mode_can_be_selected_by_configuration(self):
        from game_input_controls import GAME_PROFILES
        with patch.dict(GAME_PROFILES, {"synthetic_camera": {
            "window_title": "Synthetic Camera", "keyboard_backend": "sendinput_scancode",
            "relative_mouse_mode": "plain",
        }}):
            bridge.active_window_title.return_value = "Synthetic Camera"
            bridge.move_mouse("Synthetic Camera", 20, -10, 20)
        flags = [bridge._INPUT.from_buffer_copy(packet).data.mi.dwFlags for packet in self.packets]
        self.assertEqual(flags, [0x0001] * len(flags))
        self.assertTrue(flags)

    def test_default_relative_mode_keeps_existing_event_flags(self):
        bridge.move_mouse("Camera Mode", 20, -10, 20)
        flags = [bridge._INPUT.from_buffer_copy(packet).data.mi.dwFlags for packet in self.packets]
        self.assertEqual(flags, [0x2001] * len(flags))
        self.assertTrue(flags)

    def test_focus_loss_stops_the_remaining_movement(self):
        self.target_patch.stop()
        self.target_patch = patch.object(bridge, "active_window_title", side_effect=["Camera Mode", "Camera Mode", "Notepad"])
        self.target_patch.start()
        with self.assertRaisesRegex(ValueError, "active window"):
            bridge.move_mouse("Camera Mode", 60, -30, 60)
        self.assertEqual(len(self.packets), 1)

    def test_zero_delta_sends_no_events(self):
        result = bridge.move_mouse("Camera Mode", 0, 0, 1)
        self.assertFalse(self.packets)
        self.assertFalse(result["moved"])

    def test_invalid_input_sends_no_events(self):
        with self.assertRaises(ValueError):
            bridge.move_mouse("Camera Mode", 601, 0, 1)
        self.assertFalse(self.packets)


class MouseButtonCleanupTests(unittest.TestCase):
    def test_failed_release_after_partial_press_can_be_retried(self):
        with (
            patch.object(bridge, "held_buttons", set()),
            patch.object(bridge, "held_keys", set()),
            patch.object(bridge, "require_target", return_value="Test Window"),
            patch.object(bridge.pyautogui, "mouseDown", side_effect=RuntimeError("partial press")),
            patch.object(bridge.pyautogui, "mouseUp", side_effect=[RuntimeError("release failed"), None]) as release,
        ):
            with self.assertRaisesRegex(RuntimeError, "release failed"):
                bridge.hold_mouse_button("Test Window", hold_ms=1)
            self.assertEqual(bridge.held_buttons, {"left"})
            cleanup = bridge.release_all_inputs()
            self.assertTrue(cleanup["safe"])
            self.assertEqual(cleanup["released"], ["mouse:left"])
            self.assertFalse(bridge.held_buttons)
            self.assertEqual(release.call_count, 2)


if __name__ == "__main__":
    unittest.main()
