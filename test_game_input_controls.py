import unittest

try:
    import game_input_controls as controls
except ModuleNotFoundError:
    controls = None


class GameInputControlsTests(unittest.TestCase):
    def require_controls(self):
        self.assertIsNotNone(controls, "game input safety controls are not implemented")

    def test_requires_expected_foreground_window(self):
        self.require_controls()
        self.assertTrue(controls.validate_target("Camera Mode", "Camera Mode - World"))
        with self.assertRaises(ValueError):
            controls.validate_target("Camera Mode", "Notepad")

    def test_rejects_unsafe_keys_and_accepts_game_keys(self):
        self.require_controls()
        self.assertEqual(controls.validate_key("W"), "w")
        self.assertEqual(controls.validate_key("space"), "space")
        with self.assertRaises(ValueError):
            controls.validate_key("alt+f4")

    def test_bounds_key_hold_duration(self):
        self.require_controls()
        self.assertEqual(controls.validate_duration_ms(1200), 1200)
        with self.assertRaises(ValueError):
            controls.validate_duration_ms(2001)

    def test_always_releases_a_held_key(self):
        self.require_controls()
        events = []

        def fail_sleep(_duration):
            raise RuntimeError("simulated interruption")

        with self.assertRaises(RuntimeError):
            controls.bounded_hold(
                lambda: events.append("down"),
                lambda: events.append("up"),
                100,
                sleep=fail_sleep,
            )
        self.assertEqual(events, ["down", "up"])

    def test_releases_even_if_press_reports_an_error(self):
        self.require_controls()
        events = []

        def fail_press():
            events.append("down")
            raise RuntimeError("simulated input error")

        with self.assertRaises(RuntimeError):
            controls.bounded_hold(
                fail_press,
                lambda: events.append("up"),
                100,
            )
        self.assertEqual(events, ["down", "up"])

    def test_bounds_relative_mouse_movement(self):
        self.require_controls()
        self.assertEqual(controls.validate_mouse_delta(-500, 300), (-500, 300))
        with self.assertRaises(ValueError):
            controls.validate_mouse_delta(900, 0)

    def test_observation_wait_counts_toward_sequence_limit(self):
        action = {"keys": ["w"], "duration_ms": 2000, "button": "left",
                  "click_ms": 1400, "tap": "e", "tap_ms": 500, "settle_ms": 0}
        controls.validate_sequence_steps([action, action, {"settle_ms": 200}])
        with self.assertRaisesRegex(ValueError, "combined requested action time"):
            controls.validate_sequence_steps([action, action, {"settle_ms": 201}])


if __name__ == "__main__":
    unittest.main()


POINTER = {"pointer_x": 10, "pointer_y": 20, "view_width": 640, "view_height": 360}


class TitleScrollDragValidationTests(unittest.TestCase):
    def test_stable_part_of_a_changing_title_still_matches(self):
        for title in ("xboard: gnuchess", "root vs. gnuchess"):
            self.assertTrue(controls.validate_target("gnuchess", title))

    def test_too_short_title_text_is_refused(self):
        for expected in ("e", "ab", "  x  "):
            with self.subTest(expected=expected), self.assertRaisesRegex(ValueError, "at least 3"):
                controls.validate_target(expected, "Some Game - Level 1")

    def test_scroll_is_bounded_and_nonzero(self):
        self.assertEqual(controls.validate_step_options({"scroll": -3})["scroll"], -3)
        for bad in (0, 11, -11, 1.5, True, "2"):
            with self.subTest(scroll=bad), self.assertRaises(ValueError):
                controls.validate_step_options({"scroll": bad})

    def test_drag_needs_a_start_point_inside_the_image(self):
        step = controls.validate_step_options({**POINTER, "drag_to_x": 300, "drag_to_y": 200})
        self.assertEqual(step["button"], "left")
        self.assertTrue(controls.is_drag(step))
        with self.assertRaisesRegex(ValueError, "start"):
            controls.validate_step_options({"drag_to_x": 3, "drag_to_y": 4})
        with self.assertRaisesRegex(ValueError, "inside"):
            controls.validate_step_options({**POINTER, "drag_to_x": 640, "drag_to_y": 4})
        with self.assertRaisesRegex(ValueError, "integer"):
            controls.validate_step_options({**POINTER, "drag_to_x": 3})
        with self.assertRaises(ValueError):
            controls.validate_step_options({**POINTER, "drag_to_x": 3, "drag_to_y": 4, "drag_ms": 2001})

    def test_drag_and_scroll_count_toward_the_sequence_limit(self):
        drag = controls.validate_step_options(
            {**POINTER, "drag_to_x": 30, "drag_to_y": 40, "drag_ms": 2000, "settle_ms": 0})
        self.assertEqual(controls.step_budget_ms(drag), 2000 + 60)
        scroll = controls.validate_step_options({"scroll": 10, "settle_ms": 0})
        self.assertEqual(controls.step_budget_ms(scroll), 10 * controls.SCROLL_CLICK_MS)
        long_drag = {**POINTER, "drag_to_x": 30, "drag_to_y": 40, "drag_ms": 2000, "settle_ms": 500}
        controls.validate_sequence_steps([long_drag] * 3)  # 3 x 2560 ms fits in 8000
        with self.assertRaisesRegex(ValueError, "combined"):
            controls.validate_sequence_steps([dict(long_drag, scroll=10)] * 3)  # 3 x 2760 ms
