"""Coordinated game-input checks with fake native I/O; no real keys are sent."""

import ctypes
from ctypes import wintypes
import struct
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

import offline_stubs  # noqa: F401  (must load before the bridge)
import game_input_mcp as bridge

# These tests drive the Windows input path with a mocked user32 on any OS.
bridge.IS_LINUX = False


class PointerPreflightTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.region = {"left": 30, "top": 20, "width": 1280, "height": 720}
        stack.enter_context(patch.object(bridge, "last_view", {
            "hwnd": 7, "region": dict(self.region),
            "image_width": 1280, "image_height": 720,
        }))
        stack.enter_context(patch.object(bridge, "require_target", return_value="Pointer Mode"))
        stack.enter_context(patch.object(
            bridge, "foreground_client_region", side_effect=lambda: (7, dict(self.region))))
        self.effects = {}
        for name in ("tap_key", "control_character", "wait_for_game",
                     "send_relative_mouse", "release_all_inputs", "capture_result"):
            self.effects[name] = stack.enter_context(patch.object(bridge, name))
        for name in ("failSafeCheck", "moveTo", "mouseDown", "mouseUp"):
            self.effects[name] = stack.enter_context(patch.object(bridge.pyautogui, name))
        self.pointer = {"pointer_x": 100, "pointer_y": 100, "view_width": 1280,
                        "view_height": 720, "button": "left"}

    def execute(self, **options):
        step = bridge.validate_step_options({**self.pointer, "settle_ms": 0, **options})
        return bridge.execute_step("Pointer Mode", step, 7)

    def test_mismatched_view_prevents_earlier_inputs_in_the_same_step(self):
        with self.assertRaisesRegex(ValueError, "Observe the current game image"):
            self.execute(view_height=721, slot=2, tap="e", keys=["w"])
        for effect in self.effects.values():
            effect.assert_not_called()

    def test_mismatched_view_in_later_step_prevents_all_sequence_inputs(self):
        with self.assertRaisesRegex(ValueError, "Observe the current game image"):
            bridge.play_sequence("Pointer Mode", [
                {"slot": 2}, {**self.pointer, "view_height": 721},
            ])
        for effect in self.effects.values():
            effect.assert_not_called()

    def test_resize_while_pointer_settles_prevents_click(self):
        self.effects["wait_for_game"].side_effect = lambda *_: self.region.update(height=721)
        with self.assertRaisesRegex(ValueError, "Observe the current game image"):
            self.execute()
        self.effects["moveTo"].assert_called_once()
        self.effects["mouseDown"].assert_not_called()
        self.effects["mouseUp"].assert_not_called()
        self.effects["send_relative_mouse"].assert_not_called()

    def test_unchanged_view_preserves_the_click(self):
        self.execute()
        self.effects["moveTo"].assert_called_once_with(130, 120)
        self.effects["mouseDown"].assert_called_once_with(button="left")
        self.effects["mouseUp"].assert_called_once_with(button="left")

    # Drag, scroll and zoom use the same observed-view checks as clicks.
    def drag(self, **options):
        return self.execute(button=None, drag_to_x=740, drag_to_y=460, drag_ms=30, **options)

    def test_drag_holds_the_button_from_start_to_target(self):
        result = self.drag()
        self.effects["mouseDown"].assert_called_once_with(button="left")
        self.effects["mouseUp"].assert_called_once_with(button="left")
        moves = [call.args for call in self.effects["moveTo"].call_args_list]
        self.assertEqual(moves[0], (130, 120))   # aimed start
        self.assertEqual(moves[-1], (770, 480))  # 740, 460 mapped into the window
        self.assertEqual(result["drag"]["to"], [740, 460])
        self.assertFalse(bridge.held_buttons)

    def test_drag_target_outside_the_observed_view_sends_nothing(self):
        with self.assertRaisesRegex(ValueError, "Observe the current game image"):
            self.drag(view_height=721)
        for effect in self.effects.values():
            effect.assert_not_called()

    def test_focus_loss_during_drag_releases_the_button(self):
        calls = {"n": 0}

        def focus(_title):
            calls["n"] += 1
            if calls["n"] > 1:
                raise ValueError("The active window changed during the action")
            return "Pointer Mode"
        with patch.object(bridge, "require_target_mid_action", side_effect=focus):
            with self.assertRaisesRegex(ValueError, "changed during"):
                self.drag()
        self.effects["mouseDown"].assert_called_once()
        self.effects["mouseUp"].assert_called_once_with(button="left")
        self.assertFalse(bridge.held_buttons)

    def test_scroll_goes_to_the_pointer_over_the_game(self):
        with patch.object(bridge.pyautogui, "scroll") as scroll, \
                patch.object(bridge.pyautogui, "position", return_value=(130, 120)):
            result = self.execute(button=None, scroll=-3)
        scroll.assert_called_once_with(-3)
        self.assertEqual(result["scroll"], -3)

    def test_scroll_is_refused_when_the_pointer_is_outside_the_game(self):
        with patch.object(bridge.pyautogui, "scroll") as scroll, \
                patch.object(bridge.pyautogui, "position", return_value=(5, 5)):
            with self.assertRaisesRegex(ValueError, "outside the game window"):
                bridge.execute_step("Pointer Mode", bridge.validate_step_options(
                    {"scroll": 2, "settle_ms": 0}), 7)
        scroll.assert_not_called()

    def test_zoom_maps_image_pixels_to_window_pixels_without_input(self):
        captured = {}

        def fake_capture(hwnd, require_focus, crop=None):
            captured.update(crop)
            return Mock(to_image_content=lambda: {"type": "image"}), {
                "image_width": crop["width"] * 4, "image_height": crop["height"] * 4,
                "source_width": 1280, "source_height": 720}
        with patch.object(bridge, "capture_game_view", side_effect=fake_capture), \
                patch.object(bridge, "CallToolResult", side_effect=lambda **kw: kw):
            result = bridge.zoom_view("Pointer Mode", 100, 50, 40, 30, 1280, 720)
        self.assertEqual(captured, {"left": 100, "top": 50, "width": 40, "height": 30})
        self.assertEqual(result["structuredContent"]["zoom_scale_x"], 4.0)
        for effect in self.effects.values():
            effect.assert_not_called()

    def test_zoom_requires_the_latest_view(self):
        with self.assertRaisesRegex(ValueError, "Observe the current game image"):
            bridge.zoom_view("Pointer Mode", 0, 0, 40, 30, 640, 360)


class CharacterControlTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.pressed = set()
        self.moves = []
        self.sleep_states = []
        self.key_events = []
        bridge.held_keys.clear()
        self.addCleanup(bridge.held_keys.clear)

        def capture(count, pointer, size):
            packet = ctypes.string_at(pointer, size)
            offset = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4
            dx, dy = struct.unpack_from("<ll", packet, offset)
            self.moves.append((dx, dy, set(self.pressed)))
            return 1

        def press(key):
            self.key_events.append(("down", key))
            self.pressed.add(key)

        def release(key):
            self.key_events.append(("up", key))
            self.pressed.discard(key)

        def sleep(seconds):
            self.assertGreaterEqual(seconds, 0)
            self.sleep_states.append(set(self.pressed))
            self.now += seconds

        self.native = Mock()
        self.native.SendInput = Mock(side_effect=capture)
        for patcher in (
            patch.object(ctypes, "WinDLL", return_value=self.native),
            patch.object(bridge, "active_window_title", return_value="Camera Mode"),
            patch.object(bridge.pyautogui, "keyDown", side_effect=press),
            patch.object(bridge.pyautogui, "keyUp", side_effect=release),
            patch.object(bridge.pyautogui, "failSafeCheck"),
            patch.object(bridge.time, "perf_counter", side_effect=lambda: self.now),
            patch.object(bridge.time, "sleep", side_effect=sleep),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def control(self, **kwargs):
        self.assertTrue(callable(getattr(bridge, "control_character", None)), "Coordinated movement is not implemented")
        return bridge.control_character("Camera Mode", **kwargs)

    @unittest.skipUnless(ctypes.sizeof(wintypes.LONG) == 4, "checks the Windows SendInput layout")
    def test_sprint_and_look_happen_while_both_keys_are_held(self):
        result = self.control(keys=["W", "ctrl"], dx=60, dy=-30, duration_ms=60)
        self.assertTrue(self.moves)
        self.assertTrue(all(held == {"w", "ctrl"} for _, _, held in self.moves))
        self.assertEqual((sum(x for x, _, _ in self.moves), sum(y for _, y, _ in self.moves)), (60, -30))
        self.assertEqual(self.pressed, set())
        self.assertEqual(bridge.held_keys, set())
        self.assertTrue(result["released"])
        self.assertAlmostEqual(self.now, 0.06)

    def test_forward_jump_without_camera_motion_holds_for_the_requested_time(self):
        self.control(keys=["w", "space"], duration_ms=80)
        self.assertFalse(self.moves)
        self.assertTrue(self.sleep_states)
        self.assertTrue(all(held == {"w", "space"} for held in self.sleep_states))
        self.assertAlmostEqual(self.now, 0.08)
        self.assertFalse(self.pressed)

    def test_observation_step_honors_wait_without_input(self):
        step = bridge.validate_step_options({"settle_ms": 125})
        with patch.object(bridge, "foreground_client_region", return_value=(7, {})):
            result = bridge.execute_step("Camera Mode", step, 7)
        self.assertEqual(result["render_wait_ms"], 125)
        self.assertAlmostEqual(self.now, 0.125)
        self.assertFalse(self.key_events)
        self.assertFalse(self.moves)

    def test_interaction_key_stays_held_during_camera_motion(self):
        result = self.control(keys=[], hold_key="R", dx=60, duration_ms=60)
        self.assertTrue(self.moves)
        self.assertTrue(all(held == {"r"} for _, _, held in self.moves))
        self.assertEqual(result["keys"], ["r"])
        self.assertFalse(self.pressed)
        self.assertFalse(bridge.held_keys)

    def test_interaction_key_releases_when_camera_input_fails(self):
        self.native.SendInput.side_effect = None
        self.native.SendInput.return_value = 0
        with self.assertRaises(OSError):
            self.control(keys=["w"], hold_key="r", dx=20, duration_ms=40)
        self.assertFalse(self.pressed)
        self.assertFalse(bridge.held_keys)

    def test_invalid_or_movement_hold_key_is_rejected_before_input(self):
        for key in ("alt+f4", "s", "ctrl", ""):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.control(keys=["w"], hold_key=key, dx=20, duration_ms=40)
        self.assertFalse(self.key_events)
        self.assertFalse(self.moves)

    def test_smooth_turn_starts_and_ends_gently_without_losing_distance(self):
        self.control(keys=[], dx=100, duration_ms=100)
        amounts = [x for x, _, _ in self.moves]
        self.assertEqual(sum(amounts), 100)
        self.assertTrue(all(x > 0 for x in amounts))
        self.assertLess(amounts[0], max(amounts))
        self.assertLess(amounts[-1], max(amounts))

    def test_focus_loss_releases_all_keys_and_stops_camera_events(self):
        with patch.object(bridge, "active_window_title", side_effect=["Camera Mode", "Camera Mode", "Notepad"]):
            with self.assertRaisesRegex(ValueError, "active window"):
                self.control(keys=["w", "ctrl", "space"], dx=60, duration_ms=60)
        self.assertEqual(len(self.moves), 1)
        self.assertFalse(self.pressed)
        self.assertFalse(bridge.held_keys)

    def test_focus_loss_mid_action_does_not_claim_nothing_was_sent(self):
        with patch.object(bridge, "active_window_title", side_effect=["Camera Mode", "Camera Mode", "Notepad"]):
            with self.assertRaises(ValueError) as caught:
                self.control(keys=["w"], dx=60, duration_ms=60)
        message = str(caught.exception)
        self.assertIn("may have taken effect", message)
        self.assertNotIn("no input was sent", message)
        self.assertFalse(bridge.held_keys)

    def test_focus_loss_before_input_still_reports_nothing_sent(self):
        with patch.object(bridge, "active_window_title", return_value="Notepad"):
            with self.assertRaisesRegex(ValueError, "no input was sent"):
                self.control(keys=["w"], dx=60, duration_ms=60)
        self.assertFalse(self.pressed)

    def test_partially_failed_key_press_is_released(self):
        def fail_second(key):
            self.pressed.add(key)
            if key == "space":
                raise OSError("simulated partial key press")

        with patch.object(bridge.pyautogui, "keyDown", side_effect=fail_second):
            with self.assertRaises(OSError):
                self.control(keys=["w", "space"], duration_ms=50)
        self.assertFalse(self.pressed)
        self.assertFalse(bridge.held_keys)

    def test_native_mouse_failure_releases_movement_keys(self):
        self.native.SendInput.side_effect = None
        self.native.SendInput.return_value = 0
        with self.assertRaises(OSError):
            self.control(keys=["w", "ctrl"], dx=20, duration_ms=40)
        self.assertFalse(self.pressed)

    def test_emergency_stop_still_releases_keys_and_restores_the_stop_setting(self):
        def release_with_stop_check(key):
            self.assertFalse(bridge.pyautogui.FAILSAFE)
            self.pressed.discard(key)

        with patch.object(bridge.pyautogui, "failSafeCheck", side_effect=[None, None, bridge.pyautogui.FailSafeException("stop")]):
            with patch.object(bridge.pyautogui, "keyUp", side_effect=release_with_stop_check):
                with self.assertRaises(bridge.pyautogui.FailSafeException):
                    self.control(keys=["w", "ctrl"], dx=40, duration_ms=60)
        self.assertFalse(self.pressed)
        self.assertTrue(bridge.pyautogui.FAILSAFE)

    def test_one_failed_release_does_not_prevent_releasing_the_other_keys(self):
        def release_except_space(key):
            if key == "space":
                raise OSError("simulated failed key release")
            self.pressed.discard(key)

        with patch.object(bridge.pyautogui, "keyUp", side_effect=release_except_space):
            with self.assertRaisesRegex(RuntimeError, "could not be released"):
                self.control(keys=["w", "space"], duration_ms=30)
        self.assertEqual(self.pressed, {"space"})
        self.assertEqual(bridge.held_keys, {"space"})
        self.assertTrue(bridge.pyautogui.FAILSAFE)

    def test_native_call_overhead_does_not_accumulate_into_extra_hold_time(self):
        capture = self.native.SendInput.side_effect

        def delayed_capture(*args):
            result = capture(*args)
            self.now += 0.003
            return result

        self.native.SendInput.side_effect = delayed_capture
        self.control(keys=["w"], dx=100, duration_ms=100)
        self.assertAlmostEqual(self.now, 0.1)

    def test_invalid_movement_is_rejected_before_any_key_press(self):
        for args in (
            {"keys": ["e"]}, {"keys": ["w", "s"]},
            {"keys": ["a", "d"]}, {"keys": ["w"], "dx": 601},
            {"keys": ["w"], "duration_ms": 2001},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.control(**args)
        self.assertFalse(self.key_events)
        self.assertFalse(self.moves)


if __name__ == "__main__":
    unittest.main()
