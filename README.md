# KIRK LAVA LAMP

A high-detail 1970s living room (wood panelling, avocado-green couch, big console CRT, shag rug,
teak credenza) in real-time 3D on the PSP. The focal point is a big straight-tube lava lamp
(deliberately not rocket-shaped) whose wax bubbles are created from the **KIRK hardware true
random number generator**.

```
M3D (OSLib+AMGLib+Bullet)  ->  3D room, lights, camera, models      (third_party/M3D)
kirk-rng kernel helper     ->  kcall.prx, kirk_trng_bulk() syscall  (kernel/, kcall-loader.*)
```

## How KIRK drives the lamp
* A kernel PRX (`kcall.prx`, from the kirk-rng project, unchanged) exposes `kirk_trng_bulk()`.
* A low-priority worker thread (`app/kirk_feed.cpp`) draws raw 28-byte KIRK 0x0F records
  (8-byte counter + 20 random bytes) into a ring buffer, so rendering never waits on the chip.
* **Every bubble is born from one record** (`app/lava.cpp`, `Lava::trySpawn`): bytes choose the pinch-off
  position, radius, starting temperature, heating rate, cooling rate, buoyancy, colour, wobble, initial drift and
  the pool's rest time. A second record every 0.25 s gives all bubbles a sideways kick (turbulence).
* No other randomness exists in the program. If KIRK is unavailable the app stops with an error screen;
  there is **no silent software fallback**. (`-DKIRK_LAVA_DEV_SOFT_RNG=ON` is an explicit, red-bannered
  emulator-only option, OFF by default.)
* The HUD shows the live record big (20 bytes in hex), its 8-byte counter, a 160-bit matrix, a scrolling record
  stream, draws/s, µs/draw, and for the newest bubble the exact draw number and decoded parameters.

## Controls
| Input | Action |
|---|---|
| Analog stick | orbit camera (yaw/pitch) |
| D-pad left/right | orbit; up/down zoom |
| L / R | camera tilt up / down |
| Cross | ceiling pendant light |
| Square | floor lamp (otherwise dim moonlight) |
| Triangle | CRT television (blue glow) |
| Circle | lava lamp heater (turning it off lets the wax cool and sink) |
| Select | HUD: full / compact / off |
| Start | quit |

## Build (WSL2 / Linux with PSPDEV)
```sh
make psplink          # or: ./scripts/build-and-push.sh --build-only
make standalone       # EBOOT.PBP
```
All builds use every core (`nproc`): see `Makefile`, `scripts/build-and-push.sh`, `build-samples.sh`.
M3D is vendored in `third_party/M3D`; nothing needs installing into the SDK.

Assets are pre-generated in `assets/`. Regenerate with `python3 tools/gen_assets.py` (numpy + Pillow).

## PSPLink debugging (kept from kirk-rng)
```sh
./scripts/build-and-push.sh                 # build, stage, usbhostfs_pc, ldstart host0:/kirk-lava-lamp.prx
PSPLINK_PORT=10000 ./scripts/build-and-push.sh
```
Windows: `.\scripts\build-and-push.ps1` (runs the script in WSL), `.\scripts\psplink-shell.ps1` (pspsh).
`scripts/wsl-usb.sh` + `scripts/attach-psp-wsl.ps1` (usbipd-win handoff) are byte-identical to kirk-rng.
`dist/psplink-kirk-lava-lamp/` is `host0:/` (the app, `kcall.prx`, `assets/`, `kirk-lava-lamp.log`).
The log records load steps, KIRK statistics every 2 s and every bubble with its source draw number.

### Main-thread stall watchdog

The KIRK feed worker emits a `HEARTBEAT: MAIN_PROGRESS` line once per second using a snapshot
published by the main thread. If the most recently entered stage has not changed for at least
500 ms, it emits `WATCHDOG: MAIN_STALLED` instead. The line includes frame number, stage name,
source file and line, stage detail, elapsed time, and feed counters. This watchdog uses the
already-running feed worker; it creates no additional PSP thread and calls no new PSP kernel API.

`detail` is a model/light/blob index for the corresponding stage. For `HUD_TEXT` and `HUD_RECT`,
`detail` packs X in the upper 16 bits and Y in the lower 16 bits. The source line identifies the
instrumented call site. This is a last-entered-call watchdog, not a sampled CPU program counter.
Standalone: copy `dist/memstick/PSP/GAME/KIRK-LAVA-LAMP` to the Memory Stick (needs custom firmware, as kirk-rng).

## STATUS: NOT built or run on a PSP
No PSP toolchain or hardware is available in the current environment. The updated main-thread watchdog has been source-reviewed, but this revision has not been compiled or tested on hardware. Shell scripts passed `bash -n`. The watchdog reports the last entered instrumented call site; it does not capture CPU registers or a live program counter.
Things most likely to need a tweak on first run:
1. **Texture V direction** - PLY `t` is written as `1-v` (Blender convention as in the M3D samples). If textures are upside
   down: `python3 tools/gen_assets.py --raw-v`.
2. **Face winding** - if meshes look inside-out: `python3 tools/gen_assets.py --flip-winding`.
3. **Lighting** - uses `sceGuLightAtt` for distance falloff on top of M3D's lights; if it misbehaves, configure with
   `-DKIRK_LAVA_NO_LIGHT_ATT=ON`.
4. KIRK draws cost ~140-200 us each; the feed is throttled to ~100 draws/s (`KIRK_FEED_BURST`, `KIRK_FEED_SLEEP_US`). The log prints per-frame sim/scene/hud timings every 2 s. Font metrics for the HUD are assumed (Font1 16 px, Font0 8 px).
5. Performance (~16k static triangles, 4 lights) is untested; ASCII PLY loading may take several seconds.

## Licences
kirk-rng parts: MIT (c) m-c/d (`LICENSE.md`). M3D / OSLib: see `third_party/M3D/LICENSE.md` (GPLv2 text) and
`OSLIB-LICENSE.md` - linking them means distributing the combined program under their terms.
