"""Reflex mode: a short, bounded loop that reacts every frame between decisions.

The assistant picks a goal; this loop follows one colour and notices a still
view, up to 60 times a second, for at most MAX_REFLEX_MS. It does not
recognise objects or plan. Capture, input and timing are passed in, so the
loop is the same on Windows and Linux and can be tested with a simulated game.
"""

from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image, ImageChops, ImageStat

MAX_REFLEX_MS = 2000
MAX_REFLEX_HZ = 60
MAX_TURN_PER_FRAME = 60
MAX_TURN_PER_GOAL = 2400  # per axis; each frame stays capped at MAX_TURN_PER_FRAME
LOST_AFTER_S = 0.25
STILL_AFTER_S = 0.25
STILL_CHANGED_PERCENT = 0.5   # under this share of changed pixels counts as still
PIXEL_CHANGE_LEVEL = 12        # a pixel counts as changed above this brightness step
ANALYSIS_WIDTH = 160
MIN_TARGET_PIXELS = 3


def reduce_frame(frame: Image.Image) -> Image.Image:
    """Small copy for fast analysis; colours are kept, detail is not needed."""
    height = max(1, round(frame.height * ANALYSIS_WIDTH / frame.width))
    return frame.convert("RGB").resize((ANALYSIS_WIDTH, height), Image.NEAREST)


def sample_color(frame: Image.Image, x: int, y: int, radius: int = 2) -> tuple[int, int, int]:
    """Median colour of a small patch, so one stray pixel does not decide the target."""
    left, top = max(0, x - radius), max(0, y - radius)
    patch = frame.convert("RGB").crop((left, top, min(frame.width, x + radius + 1),
                                       min(frame.height, y + radius + 1)))
    stat = ImageStat.Stat(patch)
    return tuple(int(value) for value in stat.median)


def find_color(small: Image.Image, color: tuple[int, int, int], tolerance: int):
    """Return the target centre as offsets from -1 to 1 and its pixel count, or None."""
    difference = ImageChops.difference(small, Image.new("RGB", small.size, color))
    red, green, blue = difference.split()
    largest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    mask = largest.point(lambda value: 255 if value <= tolerance else 0)
    count = mask.histogram()[255]
    if count < MIN_TARGET_PIXELS:
        return None, count
    # Column and row averages give the centroid without a per-pixel Python loop.
    columns = list(mask.resize((mask.width, 1), Image.BOX).tobytes())
    rows = list(mask.resize((1, mask.height), Image.BOX).tobytes())
    cx = sum(index * value for index, value in enumerate(columns)) / sum(columns)
    cy = sum(index * value for index, value in enumerate(rows)) / sum(rows)
    return (cx / max(1, mask.width - 1) * 2 - 1, cy / max(1, mask.height - 1) * 2 - 1), count


def changed_percent(previous: Image.Image, current: Image.Image) -> float:
    """Share of pixels whose brightness changed noticeably, from 0 to 100.

    Counting changed pixels, not averaging the change, keeps a small moving part
    of the view (ground passing underfoot) from looking still.
    """
    histogram = ImageChops.difference(previous.convert("L"), current.convert("L")).histogram()
    return sum(histogram[PIXEL_CHANGE_LEVEL + 1:]) * 100 / max(1, sum(histogram))


@dataclass
class ReflexGoal:
    duration_ms: int
    mode: str = "camera"            # camera, pointer or none (no target)
    color: tuple[int, int, int] | None = None
    tolerance: int = 40
    gain: float = 0.3
    track_vertical: bool = True
    stop_when_still: bool = False


@dataclass
class ReflexReport:
    stop_reason: str = "time"
    frames: int = 0
    seen: int = 0
    elapsed_s: float = 0.0
    active_s: float = 0.0
    final_offset: list | None = None
    crossings: int = 0
    camera_total: list = field(default_factory=lambda: [0, 0])

    def gain_hint(self) -> str | None:
        """Plain advice from what the goal saw; None when tracking looked steady."""
        if not self.frames or self.seen == 0:
            return None
        if self.crossings >= 4 or (self.seen / self.frames < 0.95 and self.crossings >= 2):
            return "lower: the target kept crossing the centre (overshoot)"
        if self.final_offset and max(abs(v) for v in self.final_offset) > 0.25 and self.crossings == 0:
            return "raise: the target stayed off-centre"
        return None

    def as_dict(self) -> dict:
        return {"stop_reason": self.stop_reason, "frames": self.frames,
                "reaction_hz": round((self.frames - 1) / self.active_s, 1) if self.active_s else 0.0,
                "target_seen": round(self.seen / self.frames, 3) if self.frames else 0.0,
                "final_offset": self.final_offset, "camera_total": list(self.camera_total),
                "centre_crossings": self.crossings,
                "gain_hint": self.gain_hint(),
                "elapsed_ms": round(self.elapsed_s * 1000, 1)}


def run_reflex(goal: ReflexGoal, *, grab: Callable[[], Image.Image], check: Callable[[], None],
               turn: Callable[[int, int], None], point: Callable[[float, float], None],
               now: Callable[[], float], sleep: Callable[[float], None]) -> ReflexReport:
    """Run one goal. check() raises to stop (focus or emergency stop); callers release keys."""
    report = ReflexReport()
    started = now()
    deadline = started + goal.duration_ms / 1000
    frame_time = 1 / MAX_REFLEX_HZ
    last_seen = started
    history = deque()   # (time, reduced frame) covering the last STILL_AFTER_S
    first_frame = last_frame = None
    width = None
    while True:
        frame_started = now()
        if frame_started >= deadline:
            report.stop_reason = "time"
            break
        check()
        first_frame = first_frame if first_frame is not None else frame_started
        last_frame = frame_started
        frame = grab()
        width = width or frame.width
        small = reduce_frame(frame)
        report.frames += 1
        if goal.color is not None:
            offset, _ = find_color(small, goal.color, goal.tolerance)
            if offset is None:
                if frame_started - last_seen >= LOST_AFTER_S:
                    report.stop_reason = "target_lost"
                    break
            else:
                report.seen += 1
                last_seen = frame_started
                if report.final_offset is not None and any(
                        old * new < 0 and abs(new) > 0.02
                        for old, new in zip(report.final_offset, offset)):
                    report.crossings += 1
                report.final_offset = [round(offset[0], 3), round(offset[1], 3)]
                if goal.mode == "camera":
                    # Offsets are fractions of half the view; scale to frame pixels.
                    dx = round(goal.gain * offset[0] * width / 2)
                    dy = round(goal.gain * offset[1] * width / 2) if goal.track_vertical else 0
                    dx = max(-MAX_TURN_PER_FRAME, min(MAX_TURN_PER_FRAME, dx))
                    dy = max(-MAX_TURN_PER_FRAME, min(MAX_TURN_PER_FRAME, dy))
                    if (abs(report.camera_total[0] + dx) > MAX_TURN_PER_GOAL
                            or abs(report.camera_total[1] + dy) > MAX_TURN_PER_GOAL):
                        report.stop_reason = "camera_limit"
                        break
                    if dx or dy:
                        turn(dx, dy)
                        report.camera_total[0] += dx
                        report.camera_total[1] += dy
                elif goal.mode == "pointer":
                    point(offset[0], offset[1])
        if goal.stop_when_still:
            # Compare with the view a quarter second ago, so slow steady motion
            # (small per-frame change) still counts as moving.
            history.append((frame_started, small))
            while len(history) > 1 and frame_started - history[1][0] >= STILL_AFTER_S:
                history.popleft()
            oldest_time, oldest = history[0]
            if (frame_started - oldest_time >= STILL_AFTER_S
                    and changed_percent(oldest, small) < STILL_CHANGED_PERCENT):
                report.stop_reason = "still"
                break
        remaining = frame_started + frame_time - now()
        if remaining > 0:
            sleep(remaining)
    report.elapsed_s = now() - started
    if first_frame is not None and last_frame is not None:
        report.active_s = last_frame - first_frame
    return report
