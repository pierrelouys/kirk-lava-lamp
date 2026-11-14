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
Standalone: copy `dist/memstick/PSP/GAME/KIRK-LAVA-LAMP` to the Memory Stick (needs custom firmware, as kirk-rng).

## Quick build + run loop (tools/psplink)
Modelled on the NHPSP `run.sh`: resolves PSPDEV, incremental build (always `nproc` jobs), stages `dist/psplink-kirk-lava-lamp/`
(= `host0:/`: PRX, `kcall.prx`, `assets/`, ELF, `probe.txt`), starts `usbhostfs_pc`, waits for PSPLink, `ldstart`s the PRX and follows
`kirk-lava-lamp.log` (EXCEPTION/WATCHDOG lines in red). On WSL2 it attaches the PSP through usbipd-win like before.
```sh
tools/psplink/run.sh                       # build + stage + run
tools/psplink/run.sh --build-only          # build + stage only
tools/psplink/run.sh --clean               # wipe build-psplink first
tools/psplink/launch.sh                    # JUST RUN the already built app (re-stages assets + probe.txt, no compiling)
tools/psplink/run.sh --mask 0x02 --blobs 6 # (also on launch.sh) write a one-off probe.txt for bisecting
tools/psplink/addr2line.sh 0x1a2b4         # map the offset printed in an EXC log line to a source line
```
PowerShell: `.\tools\psplink\run.ps1` (`-BuildOnly -Clean -Mask 0x02 -Blobs 6 -M3DFont`) and `.\tools\psplink\launch.ps1`.
The older `scripts/` folder (build-and-push.sh/.ps1, psplink-shell.ps1, attach-psp-wsl.ps1) is unchanged and still works.

## Diagnostics (crash / freeze hunting)
Everything goes to `kirk-lava-lamp.log` (unbuffered, so the last line is the last thing that happened):
* `EXCEPTION` block (only if built with `-DKIRK_LAVA_EXC_HANDLER=ON` / `run.sh --exc-handler`; off by default because it does not link on every SDK; PSPLink prints crash registers itself): exception code, EPC/RA/SP, bad address, all registers, the module's `text_addr` and the offset to feed to
  `psp-addr2line -e build-psplink/kirk-lava-lamp <offset>`, plus the breadcrumb (`stage`, `detail`; detail = model index while drawing,
  1000+n = wax blob n, 1100 = pool).
* `WATCHDOG` block when no frame completes for ~1.5 s: breadcrumb, state/wait-object of the main and feed threads, KIRK counters, free memory.
* Every 2 s: `STAT` (KIRK counters), `TIME` (CPU ms per phase, models drawn/culled, triangles, light slots, free memory), `CAM`.
* `probe.txt` (see `probe.txt.example`) switches subsystems off without rebuilding, for bisecting. Typical order: `mask=0x01` (no KIRK thread),
  `mask=0x02` (no blobs), `blobs=6`, `mask=0x04`, `mask=0x20`, `mask=0x08`, `font=m3d`.
  `scripts/build-and-push.sh` copies `probe.txt` next to the PRX if it exists.

Changes made while chasing the crash (both logs ended right before the 8th bubble would spawn): wax blobs now share ONE sphere model instead of
`M3D_ModelClone` copies, the sphere is 192 triangles instead of 640, every value handed to M3D is checked for NaN/inf, camera is kept
inside the room, models outside the view are culled and lights are only enabled for models within their range.

## STATUS: NOT built or run on a PSP
No PSP toolchain or hardware was available where this was written. Done: all five app sources were
syntax-checked on a host against stub PSP headers and the real `M3D.h` / `kirk-trng.h`; shell scripts passed `bash -n`;
the lava dynamics were tuned in a host-side simulation (cycle 10-18 s); meshes were checked for winding/normal agreement.
Things most likely to need a tweak on first run:
1. **Texture V direction** - PLY `t` is written as `1-v` (Blender convention as in the M3D samples). If textures are upside
   down: `python3 tools/gen_assets.py --raw-v`.
2. **Face winding** - if meshes look inside-out: `python3 tools/gen_assets.py --flip-winding`.
3. **Lighting** - uses `sceGuLightAtt` for distance falloff on top of M3D's lights; if it misbehaves, configure with
   `-DKIRK_LAVA_NO_LIGHT_ATT=ON`.
4. Text uses sceFont (`pspfont.h`); CMake enables it only if `pspfont.h` and a `libpspfont`/`libfont` exist in the SDK, otherwise (or with `font=m3d`) M3D's bitmap font. The sceFont glyph placement is auto-calibrated at start-up and logged (`TEXT:` lines).
5. KIRK draws cost ~140-200 us each; the feed is throttled to ~100 draws/s (`KIRK_FEED_BURST`, `KIRK_FEED_SLEEP_US`). The log prints per-frame sim/scene/hud timings every 2 s. Font metrics for the HUD are assumed (Font1 16 px, Font0 8 px).
6. Performance (~13k static triangles, 4 lights) is untested; ASCII PLY loading may take several seconds.

## Licences
kirk-rng parts: MIT (c) m-c/d (`LICENSE.md`). M3D / OSLib: see `third_party/M3D/LICENSE.md` (GPLv2 text) and
`OSLIB-LICENSE.md` - linking them means distributing the combined program under their terms.
