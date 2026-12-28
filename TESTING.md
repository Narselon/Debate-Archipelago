# Testing guide

All commands run from the `trap_overlay` folder in PowerShell. Run this once per terminal so the commands below can be pasted as-is:
```
$G = "Pokemon Red and Blue"
```
After any edit, `python tools/check_install.py` confirms every file is the current version.
`--test` takes **effect names** (`blinds`, `pip`, ...). `--test-item` takes **profile item names** (`"Mutator: Picture in Picture"`). Quit with Ctrl+C.
`--test-item` fires **profile item names exactly as written in `games/pokemon_rb.yaml`**, using that entry's
full settings. `--test-gap N` sets seconds between firings (default 0.2). Panic key: **Ctrl+Alt+F12**.

## 0. Setup
- Select your interpreter (Ctrl+Shift+P > Python: Select Interpreter), then `py -m pip install -r requirements.txt`.
- For gamepad tests, install the **ViGEmBus** driver and plug in your real pad *before* starting anything.
- Put any short .mp4/.webm in `clips/` (a 3s `test_pattern.mp4` works).

## 1. Automated (no Windows needed)
`pytest` (Linux/CI: `QT_QPA_PLATFORM=offscreen pytest`). Covers remap math, color math, delay buffer, manager rules
(stack / cap / queue / cooldown / cleanse / self-ending effects), PiP+video layouts, and the AP listener against a
fake server (live items, restart without replay, items-before-datapackage, `--skip-backlog`).

## 1b. Can this PC hide overlays from screen capture? (needed by PiP and rotate)
`python tools/capture_selftest.py` (about 15s) opens magenta test windows of each kind (plain vs click-through,
small vs fullscreen), asks Windows to hide each from capture at different moments, then screenshots the spot.
Pass if the "retry helper" rows say `hidden in capture: yes`. Paste the table to me if any row is `NO`/`REFUSED`.

## 2. Each effect on its own (Windows, no server, no game)
| Feature | Command | Pass if |
|---|---|---|
| Blinds | `python main.py --game $G --test-item "Mutator: Blinds"` | slow slats close/open over the emulator window (or whole screen if no emulator); never flickers faster than ~1 cycle / 3s |
| Grayscale | `python main.py --game $G --test-item "Mutator: Grayscale"` | whole desktop goes gray, returns to color on expiry |
| Invert | `python main.py --game $G --test-item "Mutator: Invert Colors"` | colors invert, restore on expiry |
| Stacked color | `python main.py --game $G --test-item "Mutator: Grayscale,Mutator: Invert Colors" --test-gap 3` | gray, then inverted gray; when the first expires the other stays; screen normal after both |
| Zoom | `python main.py --game $G --test-item "Mutator: Zoom"` | eases into 2.5x on the centre of the game window, eases back out over the last 1.5s, desktop normal afterwards. Affects the whole **primary** monitor |
| Zoom focus | set `focus_x: 0.9, focus_y: 0.1` | zooms toward the top-right of the game window |
| Rotate 180 | `python main.py --game $G --test-item "Mutator: Rotate"` | a rotated live copy covers the game and eases to upside-down and back; your controls are unchanged. Needs the emulator window (or it rotates the whole screen) |
| Rotate 90 | `... --test-item "Mutator: Rotate Sideways"` | sideways, letterboxed to fit. If the log says "rotate cancelled", capture-exclusion failed: see section 7 |
| Slow spin | entry with `angle: 0, spin: 20` | continuously rotating at 20 deg/s, then eases back upright |
| Scroll sideways | `python main.py --game $G --test-item "Mutator: Scroll Sideways"` | the picture slides right and wraps around (whatever leaves one side re-enters the other), eases in/out, and lines up exactly at the end with no snap; controls unchanged |
| Scroll vertical / diagonal | `... --test-item "Mutator: Scroll Vertical"` then `"Mutator: Scroll Diagonal"` | slides up (negative speed) / diagonally; smooth at 60 fps even though the game copy refreshes at 30 |
| Static split | entry with `speed: 0, offset: 0.5` | picture cut in half and swapped left/right for the duration, then eases back |
| Layering | `... --test-item "Mutator: Scroll Sideways,Mutator: Blinds"` then again as `"Mutator: Blinds,Mutator: Scroll Sideways"` | in both orders the blinds are drawn on top of the scrolling picture and don't scroll with it (blinds > PiP > video > scroll/rotate) |
| PiP bounce | `... --test-item "Mutator: Bouncing Picture in Picture"` | small live copy drifts away from the corner and bounces off the game window's edges, smoothly, never leaving the window |
| Zoom bounce | `... --test-item "Mutator: Bouncing Zoom"` | zoomed view pans around the game window and bounces off its edges; eases in/out as normal, desktop normal afterwards |
| PiP | `python main.py --game $G --test-item "Mutator: Picture in Picture"` | mirrored live copy in bottom-right, **not** a tunnel of itself; follows the emulator window if dragged |
| PiP variants | edit the YAML entry: `mode: flip`, `corner: tl`, `scale: 0.5`, `delay: 3` | flipped / moved / bigger / copy lags ~3s behind the game |
| Video | `python main.py --game $G --test-item "Mutator: Video"` | clip covers the game, plays with sound, ends when the clip ends, emulator keeps keyboard focus |
| Small video | set `size: 0.3`, `corner: tr` on the video entry | small clip in the corner, no black bars around it |
| Gameplay over video | `python main.py --game $G --test-item "Mutator: Gameplay Over Video"` | full-size clip with a small live game copy on top (PiP stays above the video) |
| Video over gameplay | `python main.py --game $G --test-item "Mutator: Video Over Gameplay"` | game stays full size, small clip in the top-right |
| Panic key | start any effect above, press Ctrl+Alt+F12 | everything clears immediately, including the video and the color filter |

## 3. Manager rules
| Rule | Command | Pass if |
|---|---|---|
| Stacking extends | `--test-item "Mutator: Blinds,Mutator: Blinds" --test-gap 5` | one blinds window, lasts ~30s past the second firing (capped by `max_duration`), log shows one `started blinds` |
| Concurrency cap + queue | `--test-item "Mutator: Blinds,Mutator: Grayscale,Mutator: Invert Colors" --test-gap 1` (`max_concurrent: 2`) | third effect starts only when one of the first two ends |
| Cooldown | `--test-item "Mutator: Reverse Controls,Mutator: Reverse Controls" --test-gap 25` with `duration: 20, cooldown: 60` | second firing waits until ~60s after the first ended |
| Cleanse all | `--test-item "Mutator: Blinds,Mutator: Grayscale,Mutator: Cleanse" --test-gap 3` | log shows `cleansed all`, blinds and gray vanish, queued effects dropped |
| Targeted cleanse | `--test-item "Mutator: Blinds,Mutator: Reverse Controls,Mutator: Cleanse Reverse Controls" --test-gap 3` | only `reverse_controls` is cleared, blinds continue |
| Unknown item | `--test-item "Nope"` | clear error listing the valid item names |

## 4. Reverse controls
**Gamepad** (needs ViGEmBus + `vgamepad`; log must say `virtual gamepad proxy running`).
Start with `python tools/pad_check.py --game $G --reverse`: it shows your real pad and the virtual pad side by
side as you press buttons, and which XInput slot (X1, X2...) each one is. The emulator must be bound to the
VIRTUAL one. If the right-hand column mirrors/reverses your presses but the game doesn't react, the emulator is
still bound to your real pad (or to both). Then:
1. Open a gamepad tester website or Windows "Set up USB game controllers" and look at the **virtual** pad (usually the 2nd one).
2. Idle: press buttons on your real pad. The virtual pad should mirror them with no noticeable delay.
3. `python main.py --game $G --test-item "Mutator: Reverse Controls"` (20s). Now Up reads as Down, Left as Right, A as B, and so on.
4. Hold a button as the effect expires. It must not stay stuck; mapping returns to normal.
5. Fire `"Mutator: Reverse Controls"` then `"Mutator: Cleanse"` (`--test-gap 3`): mapping restores at the cleanse.
6. OoT profile: sticks should read inverted (both axes), C-stick too; A/B swapped.

**Keyboard**: set `input: keyboard` (or `both`) in the YAML, run `--test-item "Mutator: Reverse Controls"`, focus Notepad.
Pressing Left arrow should move the caret right, Up down. Hold a key through expiry: no stuck key afterward.
This path is the least tested. If an emulator ignores injected keys, tell me which one and how it reads input.

**In the emulator**: BizHawk > Config > Controllers, bind to the virtual pad (X2), load the ROM, fire the effect,
confirm menus and movement are reversed. Super Metroid's profile only swaps A/B by default (gentle).

## 4b. Emulator speed (BizHawk only)
`speed_up` / `speed_down` work by writing the wanted speed to `state/bizhawk_speed.txt`; a small Lua script inside
BizHawk reads it and sets the emulator speed. One-time setup per BizHawk session:
1. Start the overlay (`python main.py --game $G --test-item "Mutator: Speed Up"` is fine). The log prints the script path
   (`lua/trap_overlay_speed.lua`; regenerated on every start).
2. In BizHawk: **Tools > Lua Console > Script > Open Script...** and pick it. The console prints
   `Trap overlay speed bridge running`.
3. Check the bridge without any effect: `python tools/speed_check.py` should say `script: running`. Then
   `python tools/speed_check.py --try 200` asks BizHawk for 200% for ~10s and puts it back; if that visibly
   speeds the game up, everything on the BizHawk side works. Use `--watch` in a second terminal while testing.
   The Lua script only runs while a ROM is loaded and the game is not paused.
| Feature | Command | Pass if |
|---|---|---|
| Speed up | `python main.py --game $G --test-item "Mutator: Speed Up"` | game ramps to 200% over ~1.5s, holds, eases back to 100% before the effect ends |
| Very fast | `... --test-item "Mutator: Fast Forward"` | ramps smoothly up to 800% (the ramp is geometric, so 1x to 8x feels even), eases back |
| Slow down | `... --test-item "Mutator: Slow Down"` | ramps to 50% and back |
| They cancel | `... --test-item "Mutator: Speed Up,Mutator: Slow Down" --test-gap 1` | speeds ramp up then settle back to ~100% while both are active |
| Cleanse | `... --test-item "Mutator: Speed Up,Mutator: Cleanse" --test-gap 5` | speed returns to normal at the cleanse |
| Ctrl+C mid-effect | press Ctrl+C in the terminal during an effect | speed returns to normal immediately |
| Crash safety | kill the terminal window (or the python process) mid-effect | BizHawk returns to normal within ~6 seconds by itself |
| Script not loaded | close the Lua script, fire an effect | the log warns once that BizHawk's speed script isn't running |
Leave BizHawk's own **Unthrottled** option off while testing: when it's on it overrides these speeds.
If BizHawk ever starts at a strange speed, loading the script resets it to `base_speed`; otherwise use
Config > Speed/Skip.

## 4c. Streaming over NDI / OBS
By default every overlay is **hidden from screen capture** (Windows' "exclude from capture"), because scroll,
rotate and PiP capture the screen themselves and would otherwise photograph their own output. NDI Screen Capture
and OBS display capture honour that, so they never see the overlays. To stream them:
1. Set `stream_visible: true` in the profile (or start with `--stream-visible`). Overlays then stay visible to
   capture, and the effects read the emulator window directly instead of the screen.
2. Check the emulator can be read that way: `python tools/window_capture_check.py --game $G` saves
   `state/window_capture.png`; it should show the game (not black) and print `RESULT: OK`.
3. In NDI/OBS, capture the **display** (monitor capture), not just the emulator's window: a window capture of
   BizHawk only ever contains BizHawk's own picture, never the overlays on top of it. Alternatively capture the
   `Trap Overlay (Scroll)` / `Trap Overlay (Rotate)` window itself, which contains the whole transformed picture.
| Check | Pass if |
|---|---|
| `python main.py --game $G --stream-visible --test-item "Mutator: Scroll Sideways"` | the log says `stream-visible mode`; locally it looks the same as before |
| Same, watched through NDI/OBS display capture | the remote view scrolls/rotates too |
| `--stream-visible` with the emulator not running | the effect cancels itself after ~3s with a clear message instead of showing black |
| Effects that read the screen (PiP, rotate, scroll) in stream mode | no infinite-mirror tunnel (they read the window, not the screen) |
Zoom, grayscale and invert use Windows' Magnification API; whether a capture tool sees those depends on the tool,
so check them in your stream separately.

## 5. Archipelago connection
**Fake server** (no Archipelago install):
```
python tools/fake_server.py --game "Pokemon Red and Blue"        # terminal 1
python main.py --server ws://127.0.0.1:38281 --slot Jon --game $G        # terminal 2
```
At the `send>` prompt type `Mutator: Blinds`, `Mutator: Reverse Controls`, `Mutator: Cleanse`... Each should fire its effect.
- **Replay protection:** stop and restart terminal 2. Nothing should re-fire.
- **Reconnect:** stop terminal 1, wait, start it again; terminal 2 logs a connection problem and reconnects.
  *Delete the `state/` folder first*: a restarted fake server forgets its history, so old saved indexes would skip new items.
- **Mid-game start:** delete `state/`, send two items, start terminal 2 with `--skip-backlog`: those two must not fire; the next one does.

**Mutators without apworld items:** mutators have their own names (`Mutator: ...`) that aren't items in the game's
world, so the server can't send them as items. Fire them through the server instead (the overlay must be connected):
```
python tools/send_mutator.py --game $G --list                                  # the names
python tools/send_mutator.py --server localhost:38281 --slot Jon --game $G "Mutator: Blinds"
```
Names are case-insensitive. Unknown names are ignored with a warning in the overlay's log. On connect the overlay
also logs which profile entries aren't real items (typos get a warning; `Mutator:` names get an info line).

**Real server, no emulator:** generate a throwaway multiworld with your game, host it with `MultiServer.py`, run
`python main.py --server localhost:38281 --slot <your slot> --game $G`, and in the server console type `/send <slot> "<item name>"`.
Real item names must match the YAML. List them with `--test-item "Nope"` (shows the YAML's names) and check the apworld's item table.

**Real game:** run your normal AP client for the emulator plus this overlay on the same slot, collect a mapped item.

## 6. Per-game checklist
| Game | Check |
|---|---|
| Pokemon R/B | blinds and PiP over BizHawk; full D-pad + A/B reversal; menus reverse too; cooldown keeps it humane |
| Super Metroid | `snes9x*.exe` window match; A/B swap only; no traps in the pool, so test with `--test-item` or map real items |
| OoT | stick inversion on both sticks; Z-target still works; C buttons follow the right stick if that's how you bound them |

## 7. If something's off
| Symptom | Likely cause |
|---|---|
| `Import "overlay" could not be resolved` | `overlay.py` missing from the folder |
| `PySide6... could not be resolved` | wrong interpreter selected, or PySide6 not installed in it |
| `python -m pip` errors in this folder | an old `pip.py` is still here; delete it (now `pip_effect.py`) |
| Overlay on the wrong monitor / offset | window match failed (check process name) or mixed-DPI monitors |
| `effect 'x' is not implemented yet` | the name isn't in `REGISTRY` in `effects.py` |
| `gamepad proxy unavailable` | ViGEmBus driver or `vgamepad` missing |
| Effects work but nothing from the server | slot/game name mismatch, or the item name isn't in the YAML |
| `SetWindowDisplayAffinity failed: Windows error N` | Windows refused to hide an overlay from capture. PiP may then show itself; rotate refuses to run. Send me the error number and the `layered=` value |
| `no visible window found for process 'emuhawk.exe'` | expected until the emulator is running; overlays cover the whole primary screen meanwhile |
| `[h264_mf]`, `[hevc_mf]`, `Input #0` lines | harmless FFmpeg probe messages from Qt's video backend; the clip is playing normally |
| `python tools/check_install.py` says OLD VERSION | that file is stale; re-save it from the latest attachment, then re-run |
| Clicking on the PiP/rotate overlay does nothing in the emulator | by design: those windows can't be click-through (Windows can't hide click-through windows from capture). Gamepad and keyboard still reach the game; click the emulator's title/menu bar to focus it |
| `speed_up needs BizHawk` | the profile's `window_match.process` isn't `EmuHawk.exe`, so no speed controller was created |
| Speed effect starts but nothing changes | the Lua script isn't loaded in BizHawk (see section 4b), or BizHawk is paused |
| Reverse controls start but nothing changes in the game | the emulator isn't reading the virtual pad. In BizHawk: Config > Controllers, bind every button to the virtual pad (e.g. `X2 DpadUp`) and **clear** the `X1 ...` bindings. Run `python tools/pad_check.py --game $G --reverse` to see which slot is which |
| `no real controller found` | the pad isn't visible to XInput: plug it in before starting, or use Steam Input / DS4Windows for DualShock and Switch pads. Keyboard players: set `input: keyboard` in the profile |

| Effects look right when started with `--test-item` but not over NDI when started from Archipelago (or the other way round) | stream mode is decided per start of `main.py`, not per effect: the startup log says `stream-visible mode` or `normal mode`. Put `stream_visible: true` in the profile so every start uses it |
| Effects visible locally but not over NDI/OBS | overlays are hidden from capture by default; see section 4c (`stream_visible: true`, and capture the display rather than only the emulator window) |
| `got no usable picture from the emulator window` | stream mode can't read the emulator (not running, wrong `window_match.process`, or it renders in a way PrintWindow can't read): run `tools/window_capture_check.py` |