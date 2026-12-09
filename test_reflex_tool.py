"""reflex_follow tool checks with fake capture and input; no real input is sent."""

import sys
import types
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from PIL import Image

import offline_stubs  # noqa: F401  (must load before the bridge)
import game_input_mcp as bridge
import game_reflex

bridge.IS_LINUX = False


class FakeShot:
    def __init__(self, size):
        self.size = size
        self.raw = Image.new("RGB", size, (200, 30, 30)).convert("RGBX").tobytes("raw", "BGRX")


class FakeCapture:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def grab(self, region):
        return FakeShot((region["width"], region["height"]))


class ReflexToolTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.region = {"left": 30, "top": 20, "width": 640, "height": 360}
        stack.enter_context(patch.object(bridge, "last_view", {
            "hwnd": 7, "region": dict(self.region), "image_width": 640, "image_height": 360}))
        stack.enter_context(patch.object(bridge, "require_target", return_value="Camera Mode"))
        stack.enter_context(patch.object(bridge, "foreground_client_region",
                                         side_effect=lambda: (7, dict(self.region))))
        self.keys = []
        stack.enter_context(patch.object(bridge, "send_keyboard_key",
                                         side_effect=lambda key, up, backend: self.keys.append((key, up))))
        self.capture = stack.enter_context(patch.object(bridge, "capture_result",
                                                        side_effect=lambda *a, **kw: (a, kw)))
        fake_mss = types.SimpleNamespace(mss=FakeCapture)
        stack.enter_context(patch.dict(sys.modules, {"mss": fake_mss}))
        bridge.held_keys.clear()

    def follow(self, **options):
        return bridge.reflex_follow("Camera Mode", **options)

    def test_invalid_goals_are_refused_before_any_input(self):
        for options, message in (
            ({"duration_ms": 2001, "keys": ["w"]}, "between 1 and 2000"),
            ({}, "target to follow"),
            ({"keys": ["w"], "mode": "orbit"}, "camera or pointer"),
            ({"keys": ["w"], "gain": 5}, "gain"),
            ({"keys": ["w"], "tolerance": 1}, "tolerance"),
            ({"target_x": 5, "target_y": 5}, "integer"),
            ({"keys": ["w"], "view_max_width": 100}, "view_max_width"),
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                self.follow(**options)
        self.assertEqual(self.keys, [])

    def test_target_from_an_outdated_view_is_refused_before_keys(self):
        with self.assertRaisesRegex(ValueError, "Observe the current game image"):
            self.follow(keys=["w"], target_x=10, target_y=10, view_width=1280, view_height=720)
        self.assertEqual(self.keys, [])

    def test_keys_are_released_when_the_goal_fails(self):
        with patch.object(game_reflex, "run_reflex", side_effect=ValueError("focus lost")):
            args, kwargs = self.follow(keys=["w", "shift"], stop_when_still=True)
        self.assertEqual(self.keys, [("w", False), ("shift", False), ("shift", True), ("w", True)])
        self.assertFalse(bridge.held_keys)
        metadata = args[2]
        self.assertEqual(metadata["stop_reason"], "error")
        self.assertTrue(metadata["input_outcome_unknown"])
        self.assertTrue(kwargs["failed"])

    def test_goal_samples_the_target_colour_and_reports(self):
        report = game_reflex.ReflexReport(stop_reason="time", frames=31, seen=31, elapsed_s=0.51, active_s=0.5,
                                          final_offset=[0.01, 0.0], camera_total=[40, 0])
        with patch.object(game_reflex, "run_reflex", return_value=report) as run:
            args, kwargs = self.follow(target_x=320, target_y=180, view_width=640, view_height=360,
                                       view_max_width=640)
        goal = run.call_args.args[0]
        self.assertEqual(goal.color, (200, 30, 30))
        self.assertEqual(goal.mode, "camera")
        metadata = args[2]
        self.assertEqual(metadata["reaction_hz"], 60.0)
        self.assertEqual(metadata["target_color"], [200, 30, 30])
        self.assertFalse(metadata["automatic_pathfinding"])
        self.assertEqual(kwargs["max_width"], 640)
        self.assertFalse(kwargs["failed"])


if __name__ == "__main__":
    unittest.main()


class SmallerViewTests(unittest.TestCase):
    def test_view_max_width_shrinks_the_returned_image(self):
        import game_input_view as view
        region = {"left": 0, "top": 0, "width": 1280, "height": 720}
        with patch.dict(sys.modules, {"mss": types.SimpleNamespace(mss=FakeCapture)}), \
                patch.object(view, "foreground_client_region", return_value=(7, region)):
            _, full = view.capture_game_view(7, lambda: None)
            _, small = view.capture_game_view(7, lambda: None, max_width=640)
        self.assertEqual((full["image_width"], full["image_height"]), (1280, 720))
        self.assertEqual((small["image_width"], small["image_height"]), (640, 360))
        self.assertLess(small["image_bytes"], full["image_bytes"])
        for bad in (319, 1281, True, 640.0):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                view.validate_view_max_width(bad)
