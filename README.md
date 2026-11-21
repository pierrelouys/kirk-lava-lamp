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
./build.sh
```
Produces the **`KIRK-LAVA-LAMP/`** folder at the project root: `EBOOT.PBP`, `kirk-lava-lamp.prx`, `assets/` and this
README. That folder is everything needed to run.

* **Memory Stick:** copy `KIRK-LAVA-LAMP/` to `ms0:/PSP/GAME/` and launch it from the XMB (needs custom firmware).
* **PSPLink:** `ldstart kirk-lava-lamp.prx` from within that folder.

Everything the app reads or writes (assets, the kernel helper it unpacks as `kcall.prx`, anything else) is addressed
relative to the EBOOT/PRX it was started from; no fixed paths or devices are built in.
M3D is vendored in `third_party/M3D`; nothing needs installing into the SDK.

Assets are pre-generated in `assets/`. Regenerate with `python3 tools/gen_assets.py` (numpy + Pillow).

## STATUS: NOT built or run on a PSP
No PSP toolchain or hardware is available in the current environment, so this revision has not been compiled or tested on hardware. `build.sh` passed `bash -n`.
Things most likely to need a tweak on first run:
1. **Texture V direction** - PLY `t` is written as `1-v` (Blender convention as in the M3D samples). If textures are upside
   down: `python3 tools/gen_assets.py --raw-v`.
2. **Face winding** - if meshes look inside-out: `python3 tools/gen_assets.py --flip-winding`.
3. **Lighting** - uses `sceGuLightAtt` for distance falloff on top of M3D's lights; if it misbehaves, configure with
   `-DKIRK_LAVA_NO_LIGHT_ATT=ON`.
4. KIRK draws cost ~140-200 us each; the feed is throttled to ~100 draws/s (`KIRK_FEED_BURST`, `KIRK_FEED_SLEEP_US`); the HUD shows the measured rate. Font metrics for the HUD are assumed (Font1 16 px, Font0 8 px).
5. Performance (~16k static triangles, 4 lights) is untested; ASCII PLY loading may take several seconds.

## Licences
kirk-rng parts: MIT (c) m-c/d (`LICENSE.md`). M3D / OSLib: see `third_party/M3D/LICENSE.md` (GPLv2 text) and
`OSLIB-LICENSE.md` - linking them means distributing the combined program under their terms.
