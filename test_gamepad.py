"""Virtual controller checks with a fake vgamepad module; no device is created."""

import sys
import types
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import offline_stubs  # noqa: F401  (must load before the bridge)
import game_input_gamepad as gamepad
import game_input_mcp as bridge

bridge.IS_LINUX = False


def fake_vgamepad(calls, fail_create=False):
    """A stand-in for vgamepad that records every controller call."""
    buttons = types.SimpleNamespace(**{name: name for name in gamepad.BUTTONS.values()})

    class FakePad:
        def __init__(self):
            if fail_create:
                raise OSError("driver missing")
            calls.append(("create",))

        def reset(self):
            calls.append(("reset",))

        def update(self):
            calls.append(("update",))

        def press_button(self, button):
            calls.append(("press", button))

        def left_joystick_float(self, x_value_float, y_value_float):
            calls.append(("left", x_value_float, y_value_float))

        def right_joystick_float(self, x_value_float, y_value_float):
            calls.append(("right", x_value_float, y_value_float))

        def left_trigger_float(self, value_float):
            calls.append(("lt", value_float))

        def right_trigger_float(self, value_float):
            calls.append(("rt", value_float))

    return types.SimpleNamespace(VX360Gamepad=FakePad, XUSB_BUTTON=buttons)


class GamepadTestCase(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.calls = []
        stack.enter_context(patch.dict(sys.modules, {"vgamepad": fake_vgamepad(self.calls)}))
        gamepad._forget()
        self.addCleanup(gamepad._forget)
        self.stack = stack


class ValidationTests(unittest.TestCase):
    def test_valid_state_is_normalized(self):
        state = gamepad.validate_state(left_y=1, right_x=-0.5, right_trigger=1,
                                       buttons=["A", "left_bumper", "a"])
        self.assertEqual(state["buttons"], ["a", "lb"])
        self.assertEqual(state["left_y"], 1.0)
        self.assertFalse(gamepad.is_neutral(state))
        self.assertTrue(gamepad.is_neutral(gamepad.validate_state()))

    def test_bad_values_are_refused(self):
        for options in ({"left_x": 1.5}, {"right_y": -2}, {"left_trigger": -0.1},
                        {"right_trigger": 2}, {"left_x": True}, {"left_x": "1"},
                        {"left_x": float("nan")}, {"buttons": "a"},
                        {"buttons": ["a", "b", "x", "y", "lb"]}, {"buttons": ["guide"]},
                        {"buttons": ["home"]}, {"buttons": ["dpad_up", "dpad_down"]},
                        {"buttons": ["dpad_left", "dpad_right"]}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                gamepad.validate_state(**options)


class ModuleTests(GamepadTestCase):
    def test_status_creates_nothing(self):
        self.assertEqual(gamepad.status(), {"available": True, "connected": False, "type": "xbox360"})
        self.assertEqual(self.calls, [])

    def test_missing_library_gives_setup_hint(self):
        with patch.dict(sys.modules, {"vgamepad": None}):
            report = gamepad.status()
            self.assertFalse(report["available"])
            self.assertIn("requirements-gamepad.txt", report["problem"])
            with self.assertRaises(gamepad.GamepadUnavailable):
                gamepad.connect()

    def test_driver_failure_is_reported(self):
        with patch.dict(sys.modules, {"vgamepad": fake_vgamepad([], fail_create=True)}):
            with self.assertRaisesRegex(gamepad.GamepadUnavailable, "driver missing"):
                gamepad.connect()
        self.assertFalse(gamepad.neutral())

    def test_connect_once_and_neutral(self):
        first = gamepad.connect()
        self.assertIs(gamepad.connect(), first)
        self.assertEqual(self.calls, [("create",), ("reset",), ("update",)])

    def test_apply_sends_complete_state(self):
        gamepad.apply(gamepad.validate_state(left_x=0.25, left_y=1, right_trigger=0.5, buttons=["a"]))
        self.assertEqual(self.calls[3:], [
            ("reset",), ("press", "XUSB_GAMEPAD_A"), ("left", 0.25, 1.0), ("right", 0.0, 0.0),
            ("lt", 0.0), ("rt", 0.5), ("update",)])
        self.assertTrue(gamepad.neutral())
        self.assertEqual(self.calls[-2:], [("reset",), ("update",)])


class GamepadToolTests(GamepadTestCase):
    def setUp(self):
        super().setUp()
        stack = self.stack
        self.target = stack.enter_context(patch.object(bridge, "require_target", return_value="Game"))
        stack.enter_context(patch.object(bridge, "foreground_client_region",
                                         return_value=(7, {"left": 0, "top": 0, "width": 640, "height": 360})))
        self.capture = stack.enter_context(patch.object(bridge, "capture_result",
                                                        side_effect=lambda *a, **kw: (a, kw)))
        self.mid = stack.enter_context(patch.object(bridge, "require_target_mid_action", return_value="Game"))
        stack.enter_context(patch.object(bridge.pyautogui, "failSafeCheck", create=True))

    def last_state(self):
        resets = [i for i, call in enumerate(self.calls) if call == ("reset",)]
        return self.calls[resets[-1]:]

    def test_step_holds_then_returns_to_neutral(self):
        args, kwargs = bridge.gamepad_step("Game", left_y=1, buttons=["a"], duration_ms=30)
        metadata = args[2]
        self.assertTrue(metadata["returned_to_neutral"])
        self.assertEqual(metadata["gamepad"], {"left_y": 1.0, "buttons": ["a"]})
        self.assertFalse(kwargs["failed"])
        self.assertIn(("press", "XUSB_GAMEPAD_A"), self.calls)
        self.assertEqual(self.last_state(), [("reset",), ("update",)])
        self.assertGreaterEqual(self.mid.call_count, 3)

    def test_focus_loss_mid_hold_returns_to_neutral(self):
        self.mid.side_effect = ["Game", ValueError("The game lost focus.")]
        args, kwargs = bridge.gamepad_step("Game", right_x=1, duration_ms=100)
        self.assertTrue(kwargs["failed"])
        self.assertIn("lost focus", args[2]["error"])
        self.assertTrue(args[2]["returned_to_neutral"])
        self.assertEqual(self.last_state(), [("reset",), ("update",)])

    def test_invalid_input_is_refused_before_any_controller_call(self):
        for options in ({"left_x": 2}, {"buttons": ["guide"]}, {"duration_ms": 2001},
                        {"settle_ms": 501}, {"view_max_width": 100}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                bridge.gamepad_step("Game", **options)
        self.assertEqual(self.calls, [])

    def test_wrong_window_sends_nothing(self):
        self.target.side_effect = ValueError("The expected game window is not in front.")
        with self.assertRaises(ValueError):
            bridge.gamepad_step("Game", left_y=1)
        self.assertEqual(self.calls, [])

    def test_unavailable_library_is_a_clear_error(self):
        with patch.dict(sys.modules, {"vgamepad": None}):
            with self.assertRaisesRegex(ValueError, "requirements-gamepad.txt"):
                bridge.gamepad_step("Game", left_y=1)
            self.assertFalse(bridge.connect_gamepad()["connected"])

    def test_connect_tool_and_release_all(self):
        self.assertTrue(bridge.connect_gamepad()["connected"])
        report = bridge.release_all_inputs()
        self.assertIn("gamepad", report["released"])
        self.assertFalse(report["gamepad_reset_failed"])
        self.assertEqual(self.calls[-2:], [("reset",), ("update",)])

    def test_release_all_without_controller_creates_none(self):
        report = bridge.release_all_inputs()
        self.assertNotIn("gamepad", report["released"])
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
