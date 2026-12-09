# Reflex mode

An assistant decides about once every one to five seconds. A game changes
every frame. Reflex mode splits the work the way people play: the assistant
chooses a short goal, and the bridge carries it out with fast, simple
reactions until the goal ends, then returns a fresh image for the next
decision.

## What it does

`reflex_follow` runs one bounded loop inside the bridge, reacting up to 60
times a second without waiting for the assistant:

- **Track a target.** The assistant points at something in the latest image
  (`target_x`, `target_y`). The bridge samples its colour and, each frame,
  finds that colour and corrects toward it:
  - `mode: "camera"` turns the camera with relative mouse motion to keep the
    target near the centre of the view.
  - `mode: "pointer"` moves the pointer onto the target, for 2D games and
    menus with moving items.
- **Move while reacting.** `keys` holds movement keys (W, A, S, D, Space,
  Shift, Ctrl) for the whole goal, for example to walk after a character while
  keeping it centred.
- **Stop when blocked.** With `stop_when_still`, the goal ends when under 0.5%
  of the view has changed over the last quarter second while keys are held,
  which usually means the character is stuck against something. Counting
  changed pixels, not averaging them, keeps a small moving part of the view,
  such as ground passing underfoot, from looking still. Games with constant
  ambient animation may never look still; the goal then ends on time.

Either part can be used alone: a target without keys, or keys with
`stop_when_still` and no target.

## What it does not do

- It does not recognise objects, read text, plan routes or choose goals. It
  follows one colour and notices a still view; the assistant does everything
  else between goals.
- It does not keep running. Each goal lasts at most 2 seconds, the same limit
  as every other hold, and nothing happens until the assistant asks again.
- It is not for online or competitive games. Automatic aiming and movement
  there is cheating under most rules and may get an account banned.

## Limits and safety

| Rule | Value |
| --- | --- |
| Longest goal | 2000 ms |
| Reaction rate | at most 60 per second |
| Camera turn per frame | at most 60 pixels per axis |
| Camera turn per goal | at most 2400 pixels per axis; how far that turns depends on the game's sensitivity (150 degrees in the test window). `move_mouse` keeps its own 600 |
| Target lost | the goal stops after about 0.25 s without the target |
| Focus | checked every frame; on any change the goal stops |
| Emergency stop | pointer in the top-left corner, checked every frame |
| Release | every held key is released on every exit, including errors |

The target point must come from the latest bridge image, checked the same way
as aimed clicks, so a goal never starts from an outdated view.

## How results are reported

The returned image is taken after the goal ends. The metadata gives:

- `stop_reason`: `time`, `target_lost`, `still`, `camera_limit`, or an error.
- `frames` and `reaction_hz`: how many reactions ran and how fast.
- `target_seen`: the share of frames where the target was found.
- `final_offset`: where the target was relative to the centre at the end,
  from -1 to 1 on each axis, to judge whether `gain` should change.
- `camera_total`: the total camera turn sent.
- `centre_crossings`: how often the target crossed the centre; many means
  overshoot.
- `gain_hint`: `lower`, `raise` or nothing, from the two values above.

`gain` scales camera corrections. Game mouse sensitivity differs, so start
with the default and follow `gain_hint`. In the live test, a game four times
as sensitive overshot at gain 0.3 (63 centre crossings, target out of view in
9% of frames) and tracked smoothly at 0.08.

## Measured

On an X11 virtual display with a first-person-style test window that grabs
the mouse (see the [Linux field test](linux-field-test.md)):

- 59.5 to 59.9 reactions per second.
- The target went from 73% of the way to the edge to 8% in 0.13 s, then
  stayed within 4% of centre while moving at 12 degrees a second.
- With the earlier 600 per-goal limit, that goal stopped at the limit after
  1.39 s; with 2400 it followed for the full 2 seconds, using 723, and stayed
  within 3% of centre.
- Walking into a wall with `stop_when_still` stopped 0.33 s after reaching it.

## Speed

Reaction time is a frame capture (about 1 ms with the capture kept open), a
small colour search on a reduced copy of the frame, and one input event. The
assistant still decides only between goals, so a game feels responsive
within a goal and pauses briefly between goals.

Smaller images also speed up the assistant's own turn: `view_max_width`
(320 to 1280) on `play_step`, `play_sequence` and `reflex_follow` returns a
smaller image, and `zoom_view` still shows detail when needed.
