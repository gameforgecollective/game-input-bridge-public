"""Reflex loop checks against a simulated camera game with a fake clock."""

import unittest

from PIL import Image, ImageDraw

import game_reflex as reflex

RED = (220, 30, 30)


class SimulatedGame:
    """A target in front of a camera; relative turns move the view."""

    def __init__(self, target_x=0.5, target_y=0.0, speed=0.0, sensitivity=1.0, size=(320, 180)):
        self.size = size
        self.yaw = self.pitch = 0.0          # in view pixels
        self.target = [target_x * size[0] / 2, target_y * size[1] / 2]
        self.speed = speed                   # view pixels per second, horizontal
        self.sensitivity = sensitivity
        self.t = 0.0
        self.turns = []
        self.points = []
        self.visible = True
        self.scene_moves_until = None
        self.ground_speed = 400

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds

    def grab(self):
        self.t += 0.002
        width, height = self.size
        image = Image.new("RGB", self.size, (90, 110, 90))
        draw = ImageDraw.Draw(image)
        if self.scene_moves_until is None or self.t < self.scene_moves_until:
            stripe = int(self.t * self.ground_speed) % 40   # moving ground while walking
            for x in range(-40, width, 40):
                draw.rectangle((x + stripe, height - 30, x + stripe + 18, height), fill=(60, 60, 60))
        if self.visible:
            x = width / 2 + self.target[0] + self.speed * self.t - self.yaw
            y = height / 2 + self.target[1] - self.pitch
            draw.rectangle((x - 6, y - 6, x + 6, y + 6), fill=RED)
        return image

    def turn(self, dx, dy):
        self.turns.append((dx, dy))
        self.yaw += dx * self.sensitivity
        self.pitch += dy * self.sensitivity

    def point(self, ox, oy):
        self.points.append((ox, oy))

    def run(self, check=lambda: None, **goal):
        goal.setdefault("duration_ms", 1000)
        return reflex.run_reflex(reflex.ReflexGoal(**goal), grab=self.grab, check=check,
                                 turn=self.turn, point=self.point, now=self.now, sleep=self.sleep)


class AnalysisTests(unittest.TestCase):
    def test_finds_the_colour_centre_as_offsets(self):
        image = Image.new("RGB", (320, 180), (0, 0, 0))
        ImageDraw.Draw(image).rectangle((230, 40, 250, 60), fill=RED)
        offset, count = reflex.find_color(reflex.reduce_frame(image), RED, 30)
        self.assertGreater(count, 0)
        self.assertAlmostEqual(offset[0], 240 / 319 * 2 - 1, delta=0.05)
        self.assertAlmostEqual(offset[1], 50 / 179 * 2 - 1, delta=0.08)

    def test_missing_colour_is_reported_as_none(self):
        offset, _ = reflex.find_color(reflex.reduce_frame(Image.new("RGB", (320, 180))), RED, 30)
        self.assertIsNone(offset)

    def test_sampled_colour_ignores_one_stray_pixel(self):
        image = Image.new("RGB", (20, 20), RED)
        image.putpixel((10, 10), (0, 255, 0))
        self.assertEqual(reflex.sample_color(image, 10, 10), RED)


class ReflexLoopTests(unittest.TestCase):
    def test_camera_centres_a_still_target(self):
        game = SimulatedGame(target_x=0.6, target_y=-0.3)
        report = game.run(color=RED, gain=0.3)
        self.assertEqual(report.stop_reason, "time")
        self.assertLess(abs(report.final_offset[0]), 0.08)
        self.assertLess(abs(report.final_offset[1]), 0.1)
        self.assertGreater(report.camera_total[0], 0)

    def test_camera_keeps_up_with_a_moving_target(self):
        game = SimulatedGame(target_x=0.0, speed=120)
        report = game.run(color=RED, gain=0.4, duration_ms=1500)
        self.assertEqual(report.stop_reason, "time")
        self.assertLess(abs(report.final_offset[0]), 0.2)
        self.assertGreater(report.as_dict()["target_seen"], 0.95)

    def test_reaction_rate_is_capped_at_60_per_second(self):
        report = SimulatedGame().run(color=RED, duration_ms=1000)
        self.assertLessEqual(report.frames, reflex.MAX_REFLEX_HZ + 1)
        self.assertGreater(report.frames, 50)

    def test_lost_target_stops_the_goal_quickly(self):
        game = SimulatedGame()
        game.visible = False
        report = game.run(color=RED, duration_ms=2000)
        self.assertEqual(report.stop_reason, "target_lost")
        self.assertLess(report.elapsed_s, reflex.LOST_AFTER_S + 0.05)
        self.assertEqual(game.turns, [])

    def test_still_view_while_walking_stops_the_goal(self):
        game = SimulatedGame()
        game.visible = False
        game.scene_moves_until = 0.4
        report = game.run(stop_when_still=True, duration_ms=2000)
        self.assertEqual(report.stop_reason, "still")
        self.assertLess(report.elapsed_s, 0.4 + reflex.STILL_AFTER_S + 0.06)

    def test_slow_steady_walking_is_not_mistaken_for_still(self):
        game = SimulatedGame()
        game.visible = False
        game.ground_speed = 40     # under one pixel per frame after reduction
        report = game.run(stop_when_still=True, duration_ms=1500)
        self.assertEqual(report.stop_reason, "time")

    def test_reported_rate_stays_within_the_cap(self):
        report = SimulatedGame().run(color=RED, duration_ms=300)
        self.assertLessEqual(report.as_dict()["reaction_hz"], reflex.MAX_REFLEX_HZ + 0.5)

    def test_overshoot_is_counted_and_suggests_a_lower_gain(self):
        steady = SimulatedGame(target_x=0.6).run(color=RED, gain=0.3)
        jumpy = SimulatedGame(target_x=0.6, sensitivity=4.0).run(color=RED, gain=0.6)
        self.assertIsNone(steady.gain_hint())
        self.assertGreater(jumpy.crossings, steady.crossings)
        self.assertTrue(jumpy.gain_hint().startswith("lower"))

    def test_slow_correction_suggests_a_higher_gain(self):
        sluggish = SimulatedGame(target_x=0.8, sensitivity=0.02).run(color=RED, gain=0.05, duration_ms=500)
        self.assertTrue(sluggish.gain_hint().startswith("raise"))

    def test_each_turn_and_the_whole_goal_are_bounded(self):
        game = SimulatedGame(target_x=0.9, sensitivity=0.0)   # camera never catches up
        report = game.run(color=RED, gain=2.0, duration_ms=2000)
        self.assertEqual(report.stop_reason, "camera_limit")
        self.assertTrue(all(abs(dx) <= reflex.MAX_TURN_PER_FRAME for dx, _ in game.turns))
        self.assertLessEqual(abs(report.camera_total[0]), reflex.MAX_TURN_PER_GOAL)

    def test_failed_check_stops_immediately(self):
        game = SimulatedGame()
        calls = []

        def check():
            calls.append(1)
            if len(calls) == 3:
                raise ValueError("The active window changed during the action")
        with self.assertRaisesRegex(ValueError, "changed during"):
            game.run(color=RED, check=check)
        self.assertEqual(len(calls), 3)

    def test_pointer_mode_follows_without_turning(self):
        game = SimulatedGame(target_x=0.5)
        game.run(color=RED, mode="pointer", duration_ms=200)
        self.assertEqual(game.turns, [])
        self.assertTrue(game.points)
        self.assertAlmostEqual(game.points[-1][0], 0.5, delta=0.06)


if __name__ == "__main__":
    unittest.main()
