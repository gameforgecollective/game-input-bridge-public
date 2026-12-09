# Game Input Bridge

**Bounded controls. Useful feedback. Learning that stays yours.**

Game Input Bridge lets an AI assistant control games on your Windows or Linux PC through
short, supervised keyboard and mouse actions. It is a local MCP server: the
assistant sends a short action, inspects the returned view, and keeps a record
of what actually worked. How well a game gets played depends on the assistant
you connect; the bridge supplies the controls and the view.

This is a **public testing preview**. It ships with an empty learning journal,
neutral examples and optional sharing turned off.

## What you can try

- **Short, controlled actions:** key taps, movement chords, relative camera input,
  aimed clicks, click-and-drag and scroll-wheel clicks, with holds limited to two
  seconds.
- **Controls before input:** inspect the selected keyboard method, binding hints
  and safety limits without sending a test key or moving the pointer.
- **Action-and-view calls:** perform one action or up to three planned steps and
  receive a fresh image for inspection.
- **Zoom:** `zoom_view` returns a sharp, enlarged image of part of the latest
  view for small text, icons or grid cells. It sends no input.
- **Reflex mode:** `reflex_follow` reacts up to 60 times a second for one goal
  of up to 2 seconds: keep a picked colour centred with the camera or under the
  pointer, hold movement keys, and stop when the view goes still. See
  [reflex mode](docs/reflex-mode.md).
- **Smaller images:** `view_max_width` (320 to 1280) returns smaller images,
  which an assistant reads faster.
- **Optional controller:** `gamepad_step` drives a virtual Xbox 360 controller
  for games where sticks work better than keys and mouse. See
  [Optional controller](#optional-controller).
- **Local learning:** save controls, routines, failures and open questions with
  evidence references. Corrections retain the original history.
- **Optional private sharing:** exchange lessons between your own installations
  using a separate private Git repository you configure.
- **A portable client:** keep a stdio connection open from JavaScript without
  hard-coded installation paths.

The bridge supplies tools and a journal. Your assistant interprets the view and
records the lesson; the bridge does not independently learn from video, recognise
objects or plan routes. Reflex mode follows one colour and notices a still view,
within a goal the assistant chose. Input delivery alone does not prove that the
intended action happened.

## What it suits

Every step is an action, a fresh screenshot and a pause while the assistant
decides what to do next, so expect one to five seconds per decision. The bridge
itself is fast (about 12 ms per screenshot); the assistant's thinking is the
slow part. Reflex mode reacts every frame within a short goal, which suits
following and steering, but the assistant still decides only between goals.

- **Good fit:** turn-based and strategy games, puzzles, card games, menus,
  settings screens and slow exploration.
- **Poor fit:** anything that needs fast reactions, such as shooters,
  platformers, racing, rhythm and fighting games.
- **The game must stay in front.** Input goes only to the expected foreground
  window, so the PC is busy while the assistant plays.

> **Online games:** automated input can break a game's terms of service, and
> anti-cheat systems may flag or ban the account. Use the bridge with
> single-player or offline games, or where the game's rules allow automation.

## Quick start

You need Windows, or Linux with an X11 desktop session (see
[Linux notes](#linux-notes)), and Python **3.12 recommended** (3.10 or newer
supported by the source). Git is needed to clone this repository and run the
exchange tests. Node.js is optional for the JavaScript client.

**Windows:** open PowerShell in a new working folder:

```powershell
git clone https://github.com/gameforgecollective/game-input-bridge-public.git
Set-Location game-input-bridge-public
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-mcp.txt
```

**Linux:** open a terminal inside your X11 desktop session:

```bash
git clone https://github.com/gameforgecollective/game-input-bridge-public.git
cd game-input-bridge-public
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
```

Add the server to your MCP client using the structure in
[examples/codex-mcp.example.toml](examples/codex-mcp.example.toml). Replace its
example paths with your checkout's absolute paths (on Linux the interpreter is
`.venv/bin/python`) and keep your other settings.
The server needs no API key and communicates through local stdio.

Reconnect your MCP client after updating the server.

## Linux notes

- **X11 only.** The bridge reads the focused window and sends input through the
  X server's XTEST extension. Wayland sessions do not let one program read
  another's focus or send it input, so the bridge refuses them and
  `inspect_active_window` explains why. Most distributions offer an X11 session
  at the login screen, such as "GNOME on Xorg" or "Plasma (X11)".
- **Keys** are sent as physical keycodes, which suits games that read the
  keyboard layout. The Windows-only `keyboard_backend` and `relative_mouse_mode`
  settings have no effect on Linux; `inspect_active_window` reports what is used.
- **Camera look** uses XTEST relative motion. Games that read raw mouse motion
  usually accept it, but check a short look before longer sequences.
- **Emergency stop** works as on Windows: move the pointer into the top-left
  corner of the screen.
- **Checked so far:** see the [Linux field test](docs/linux-field-test.md) for
  what was verified with real programs and what has not been tried yet.
- **Steam and Proton games** need the X11 session too. Their window title is
  the one to pass as `expected_window`.

## Your window, your controls

Start with `inspect_active_window`. Pass the foreground title, or a stable part
of it, as `expected_window` for each input call. The bridge checks that the
active title contains that text (ignoring case) before sending input; it does
not activate another window for you. Many games change their title while
running, for example to show a level, a score or an opponent, so pass a part
that stays the same, such as the game's name. At least 3 characters are
required, so very short text cannot match unrelated windows.

Pointer actions use pixel coordinates from the latest bridge image:

- `pointer_x`/`pointer_y` with `button` aim and click.
- Adding `drag_to_x`/`drag_to_y` holds the button (default left) from the
  pointer point to the drag point over `drag_ms` instead of clicking.
- `scroll` sends up to 10 wheel clicks, positive up. Wheel input goes to the
  window under the pointer, so the bridge scrolls only while the pointer is
  over the game; aim first if it may be elsewhere.
- `zoom_view` takes an area of the latest image and returns it enlarged. Keep
  aiming in full-image coordinates: `pointer_x = x + zoom_x / zoom_scale_x`.

Its `control_settings` report describes configuration, with runtime verification
and authorization explicitly false. It does not prove that a world is loaded or
that the controls work. Follow the [movement calibration guide](docs/movement-calibration.md)
to measure short walking, jumping and camera actions separately before longer travel.

Physical scan-code keyboard input is the default for an unrecognized title.
If you need to select a keyboard method or pointer-style interaction, copy
[examples/input-settings.example.json](examples/input-settings.example.json) to
`input-settings.local.json` beside the server and enter your own window title:

```json
{
  "window_title": "Your Foreground Window",
  "input_style": "pointer",
  "keyboard_backend": "sendinput_scancode",
  "relative_mouse_mode": "no_coalesce"
}
```

`input_style` accepts `pointer` or `camera`. The alternative keyboard method is
`pyautogui_virtual_key`. Reconnect after changing this local file. Your bindings
still determine the result, so verify a short action before longer sequences.

`relative_mouse_mode` accepts `no_coalesce` (the existing default) or `plain`.
Both send bounded signed relative mouse events. Some applications with a captured
camera respond to plain events but ignore the default event-delivery flag. If
camera look fails, compare these modes one at a time during an authorized local
test, reconnecting after each settings change. The selected mode appears in
`control_settings`; it does not establish that the camera moved.

For an interaction that requires holding a key while looking, `control_character`
accepts an optional `hold_key`, for example `"r"`, alongside `keys`, `dx`, `dy`
and `duration_ms`. Put movement keys in `keys`. The interaction key uses the same
two-second limit, foreground checks and release-on-error behavior as movement.
This option applies to `control_character`, not `play_step` or `play_sequence`.

### Optional controller

If keyboard and mouse movement is awkward in a game, the bridge can drive a
virtual Xbox 360 controller instead. Install it separately:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-gamepad.txt
```

On Windows this installs the `vgamepad` package, and its installer starts the
ViGEmBus driver setup, which needs your approval. On Linux use
`.venv/bin/python -m pip install -r requirements-gamepad.txt`; the user running
the bridge needs write access to `/dev/uinput`, for example through a `udev`
rule, and `libevdev` must be installed.

- `connect_gamepad` plugs in one controller in a neutral state. Some games
  only notice a controller that was connected before they started: connect,
  then restart the game if it ignores the controller.
- `gamepad_step` holds sticks, triggers and up to 4 buttons for at most
  2 seconds, returns the controller to neutral and returns a game image.
  Sticks run from -1 to 1 with positive `y` meaning up; triggers run from 0 to 1.
  Buttons are `a`, `b`, `x`, `y`, `lb`, `rb`, `ls`, `rs`, `start`, `back` and
  `dpad_up`/`down`/`left`/`right`. The Guide button is not offered because it
  opens system and launcher overlays.
- A controller is not tied to a window. The bridge only changes it while the
  expected game is in front, checks focus and the emergency stop every 10 ms
  during a hold, and returns it to neutral on any problem.
  `release_all_inputs` also returns it to neutral.
- Controller input is checked with mocks only so far; check a short step in
  your game before longer play.

### Optional JavaScript client

```javascript
const { connectGameBridge } = await import('./fast_game_client.mjs');
const bridge = await connectGameBridge();
console.log((await bridge.listTools()).tools.map(tool => tool.name));
console.log(await bridge.call('inspect_active_window'));
await bridge.close({ releaseInputs: false });
```

The client resolves the server and `.venv` relative to its own file. You can
override `python` and `serverPath` when calling `connectGameBridge`, or set
`GAME_INPUT_PYTHON`. Use `bridge.step(expectedWindow, args)` or
`bridge.sequence(expectedWindow, steps)` only for already-authorized input.

## Learn from results

Use `get_game_learning` before a session. After observing an outcome, save a
`record_game_lesson` entry with the attempted action, expected result, before
state, observed result and evidence references.

| Status | Meaning |
| --- | --- |
| `observed` | A demonstration was observed. |
| `verified` | The caller checked the result of an authorized bridge action. |
| `failed` | The attempted result failed. |
| `uncertain` | The outcome or explanation still needs checking. |

Use `correct_game_lesson` to append a correction and `get_game_lesson_history` to
read earlier revisions. Failures remain counted after recovery. Evidence
references are stored as text; the journal does not independently verify them.

Journals are saved under `learning_data/`, scoped by the computer's hostname and
excluded from Git. No journal or prelearned content is included in this preview.
You can choose another database with `GAME_INPUT_LEARNING_DB`.

### Optional sharing

Sharing is **disabled by default**. To use it, create your own private Git
repository and follow [the sharing setup guide](docs/private-sharing.md).
No existing private exchange or account is bundled with this project.

Shared entries retain their source computer and status. They appear separately
from local lessons and always require a local check. A result verified elsewhere
does not establish that it works on your computer.

## Testing

The automated suite uses synthetic records, mocked input and temporary local Git
repositories. It does not send controls to your desktop. The Windows input and
capture calls are mocked, so the suite also runs on macOS and Linux; tests that
check the exact Windows input layout are skipped there. On Linux with `Xvfb`
and `xterm` installed, one test also sends real input to an xterm on a private
virtual display; it is skipped where they are missing.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe examples\learning_smoke_test.py
node --test test_fast_game_client.mjs
```

On Linux use `.venv/bin/python -m unittest discover -v` and
`.venv/bin/python examples/learning_smoke_test.py`.

The smoke test starts a real stdio server with a temporary journal and real
sharing disabled. It checks discovery, persistence across reconnects, correction
history and rejected invalid updates.

## Testing responsibly

Use the bridge only in a session you are authorized to control. Check the
foreground title and a fresh view before input. Keep the pointer emergency stop
available, reobserve after transitions or uncertain results, and respect the
rules of the software you are testing. The bridge does not bypass access rules,
detect every obstacle or guarantee compatibility with every application.

## Feedback

Found a reproducible issue or have a feature request?
[Open an issue](https://github.com/gameforgecollective/game-input-bridge-public/issues).
Include the expected behavior, observed behavior, Python version and a minimal
example using a neutral window label. Keep credentials, personal journals,
private screenshots and account details out of public reports.

This preview is intended for evaluation and feedback. Updates are planned weekly;
follow the repository for published changes.
