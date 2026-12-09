# Linux field test

This records what the bridge was checked against with real programs on Linux,
not mocks. It was run on an `Xvfb` virtual display (X11, no window manager),
so the harness set keyboard focus itself; the bridge never activates windows.
Each input below went through the bridge's own tool functions.

## Results

| Program | What was sent | What happened |
| --- | --- | --- |
| XBoard with GNU Chess | `play_sequence` of two aimed clicks per move | Moves Ng1-f3 and g2-g3 were played on the board. |
| XBoard menus | Aimed click on Action and Engine, `escape` | Menus opened, were read from the returned image and closed. |
| Ace of Penguins Minesweeper | Aimed click at the board centre | The clicked square opened at the aimed spot. |
| SDL window grabbing the mouse in relative mode, as 3D games do | `move_mouse` 120, -40, then `control_character` W+Shift with 80 more | The window received exactly 200, -40 of relative motion and W+Shift as one chord; every key was released afterwards. |
| Same SDL window | `control_character` Ctrl with `hold_key` M | Received as a Ctrl+M chord. |
| Ace of Penguins Solitaire | `play_step` drag, then `play_sequence` of two drags | 4♣ dragged onto 5♥, then 2♥ onto 3♣ and 10♠ onto J♥; the game accepted all three moves. |
| Ace of Penguins Minesweeper | `zoom_view` of a 48x48 area | 4x enlarged, sharp image where 8-pixel squares, mines and grid lines are clear. |
| SDL pointer window | `play_step` drag from (100, 100) to (500, 300) with `scroll: -3` | Button down at exactly (100, 100), up at (500, 300), 25 motion events while held, 3 wheel clicks down. |
| SDL pointer window | `zoom_view` on 11-pixel text | Text read correctly from the enlarged image. |
| SDL first-person-style window grabbing the mouse | `reflex_follow` camera goal on a red target moving 12 degrees a second | 59.9 reactions a second; target from 73% off-centre to 8% in 0.13 s, then within 4% until the per-goal camera limit after 1.39 s. |
| Same, mouse 4x as sensitive | `reflex_follow` at gain 0.3, then 0.08 | 0.3 overshot (63 centre crossings, `gain_hint` "lower"); 0.08 tracked smoothly with the target always in view. |
| Same window, walking scene | `reflex_follow` holding W with `stop_when_still` | Walked to the wall and stopped 0.33 s after reaching it; W released. |
| Same window | `view_max_width: 640` | 640x360 image of about 6 KB instead of 1280 wide. |
| xterm (automated test) | Keys, relative motion, capture, wrong-window call | See `test_linux_x11.py`; runs wherever `Xvfb` and `xterm` exist. |

## What the safety checks did

- **Window title changes count as a different window.** XBoard renames its
  window from `xboard: gnuchess` to `root vs. gnuchess` once a game starts. The
  bridge stopped the sequence at that moment, released the held button and
  reported `input_outcome_unknown`. Pass a part of the title that stays the
  same, such as `gnuchess`, for games that retitle their window.
- **Invalid plans are refused before any input.** A sequence asking for a
  1500 ms render wait was rejected whole (the limit is 500 ms).
- **A stable part of the title keeps working.** `ace-minesweeper` matched
  `The Ace of Penguins - ace-minesweeper`; `gnuchess` would have matched both
  XBoard titles.
- **Aiming at an outdated view is refused.** A click with view dimensions that
  did not match the latest image was rejected before any input.

## Limits found

- **Small graphics need zoom.** Minesweeper's 8-pixel squares are barely
  legible in the full view; `zoom_view` makes them clear. This version of
  Minesweeper does not guarantee a safe first click, and the first click hit
  a mine.
- **Slow engines are not the bridge.** GNU Chess stalled on this container's
  CPU; the bridge delivered Ctrl+M and the Engine > Move Now click, which the
  stalled engine ignored. The same Ctrl+M chord reached the SDL window intact.
- **Not yet tried:** a full 3D game, Steam or Proton titles, a desktop with a
  window manager and compositor, and any Windows run of this build.
