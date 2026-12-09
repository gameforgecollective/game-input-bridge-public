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
| xterm (automated test) | Keys, relative motion, capture, wrong-window call | See `test_linux_x11.py`; runs wherever `Xvfb` and `xterm` exist. |

## What the safety checks did

- **Window title changes count as a different window.** XBoard renames its
  window from `xboard: gnuchess` to `root vs. gnuchess` once a game starts. The
  bridge stopped the sequence at that moment, released the held button and
  reported `input_outcome_unknown`. Call `inspect_active_window` again when a
  game retitles its window.
- **Invalid plans are refused before any input.** A sequence asking for a
  1500 ms render wait was rejected whole (the limit is 500 ms).

## Limits found

- **Small graphics are hard to read.** Minesweeper's 8-pixel squares on a
  48x48 board are barely legible in the returned image. Larger boards, zoomed
  game windows or bigger UI scales help an assistant read the view.
- **Slow engines are not the bridge.** GNU Chess stalled on this container's
  CPU; the bridge delivered Ctrl+M and the Engine > Move Now click, which the
  stalled engine ignored. The same Ctrl+M chord reached the SDL window intact.
- **Not yet tried:** a full 3D game, Steam or Proton titles, a desktop with a
  window manager and compositor, and any Windows run of this build.
