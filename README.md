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
| Analog stick | walk (relative to the camera); she turns to face the way you push |
| D-pad left / right | orbit the camera around her |
| D-pad up / down | raise / lower the camera |
| R / L | camera closer / farther |
| Cross | sit down on the couch (when close to it) / stand up again |
| Select | HUD: full / compact / off |
| Start | quit |

All four room lights (ceiling, floor lamp, TV, lava lamp) are on and stay on until the girl can operate the switches herself. `RoomState` and `Scene::configureLights` are unchanged for that purpose.

## The player character
A model made with Tripo AI, auto-rigged by Tripo (`assets_src/girl_tripo_rigged.glb`): 1,388 triangles, one mesh, one 2048x2048
painted texture, a Mixamo skeleton (65 joints, 4-influence skin weights) and no animation clips. `python3 tools/import_girl.py`
(numpy + Pillow; `build.sh` runs it when the files are missing) turns it into what M3D loads:

* **Decoding:** the GLB is gltfpack output (`EXT_meshopt_compression` + `KHR_mesh_quantization`); `tools/meshopt_decode.py` is a small
  pure-Python decoder for it (vertex codec v0, index codec v0, exponential filter). A decode is checked by the largest index being
  exactly vertex-count - 1.
* **Rest pose:** the export is a T-pose. The importer bakes a standing pose into the mesh with the file's own skin weights (arms 20
  degrees off the body so they clear the skirt, elbows and hands relaxed, fingers curled), and the skeleton is exported in that pose,
  so the clips' rotations (written for a hanging-arm rig) apply directly.
* **Skeleton:** 65 Mixamo joints become 23 M3D bones: fingers merge into the hand, toes into the foot, neck into the head, clavicles into
  the chest; four skirt-panel bones (waist pivot) and two twin-tail bones are added and assigned by texture colour (blue = skirt,
  dark green low at the sides of the head = tails), so the skirt swings with the sit/walk clips instead of being dragged by the legs.
* **M3D limits:** one bone per vertex (the dominant influence) and at most two bones per triangle; offending triangles are re-assigned
  by a randomized relaxation (fixed seed) - joints therefore bend by stretching a seam strip, not by blending.
* **Mesh repairs:** two sliver triangles (one ran 0.6 m from the face to the chest) are removed; small holes in the hair are
  filled; the head and hair are emitted double-sided (some locks are wound inwards, ~360 extra triangles). One defect of the export
  remains: a dark triangle across the right eye (her left, viewer's right when facing her) - it is part of the model's eyelash/eyeliner
  geometry.
* **Texture:** 512x512 RGB, `COLOR_5650` (512 KB, will sit in main RAM). Outline pass off (`GIRL_OUTLINE 0`): the texture has its own ink lines.
* **Clips:** idle, walk, sit down, sit idle, stand up, from `tools/gen_girl.py`'s pose tables (31 of the 32 allowed keyframes; its
  procedural mesh is retired). No blinking: one mesh, one texture.

M3D skinned-actor facts this relies on (from AMGLib/AMG_ModelAnim.cpp): one texture per actor, <= 32 bones and
<= 32 keyframes, one bone per vertex and <= 2 bones per triangle (checked by the generator), bone 0 translation is
applied in world axes and unscaled (so only its Y is animated and pre-multiplied by `GIRL_SCALE`), skin weights of 255
are read by the GE as 255/128 (everything draws ~2x too big; `GIRL_WEIGHT_GAIN` cancels it), and the GE does not
renormalise normals (so stored normals have length 1/`GIRL_SCALE`).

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

## Profiling (CPU cost centers + GPU cost per model)
Once a second the run log gets a CPU line and two GPU lines. Every group of numbers adds up to its total.

```
[KLL-DIAG] perf: t=3s fps=30.0 | ms/frame: total=33.37 other=… input=… kirk=… lava_sim=… gpu_wait=… flip=… prof=… camera=… sc_lights=… sc_solid=… sc_emissive=… sc_lava=… sc_trans=… hud=… buttons=… log=… | worst=… | models=… rects=… texts=… | lights=1011 cam=yaw/pitch/dist heat=… blobs=… hud=… vram=used/total
[KLL-DIAG] gpu: busy=… ms/frame (frames=… dropped=…) | by class: pre=… solid=… emissive=… lava=… trans=… hud=… | lights=1011 cam=… heat=… blobs=…
[KLL-DIAG] gpu top ms/frame (sum=…): floor=… wall_back=… … rest=…
```
* CPU buckets: `sc_*` / `hud` are CPU time spent building the display list; `gpu_wait` is the CPU idling while the GPU
  finishes the frame's list; `flip` is vblank wait + swap + clear; `prof` is the profiler's own work.
* GPU lines: a GE signal marker is placed after every draw and its interrupt callback timestamps when the GPU reached it,
  so the gap between markers is that draw's GPU time on the real, pipelined frame (nothing is drained or serialised).
  `busy` is first marker to last marker (the frame's clear is queued before the first marker and is not included).
  `lights=` is ceiling, floor lamp, TV, lava lamp (1 = on): toggle a light and compare the per-model numbers.
* At startup the log also gets a `model:` table with vertices, triangles and whether lighting applies to each model.

## Texture mip levels (floor only)
The 256x256 floor texture is minified heavily at grazing angles, which is slow on the PSP's small texture cache. It has two
extra mip levels, 128x128 and 64x64, stored as `assets/tex/floor_mip1.png` and `floor_mip2.png` (an exact 2x2 box average of
the level above; `tools/gen_assets.py` writes them, see `MIP_TEX`). Level 0 is untouched. On the device this took the floor
from 12-26 ms to 3-5 ms at the worst camera angles. Walls and rug did not improve with mips (they are cheap face-on), so they
have none.

M3D only uses mip levels when the mipmap switch is on *during* `M3D_LoadTexture` **and** the two files sit beside the PNG;
if either is missing it silently loads without mips. `Scene::load` switches it on per texture (`TexDef::mip`); `main.cpp`
sets the draw-time bias to 0.0 (no extra blur).

## Texture load order (VRAM priority)
VRAM is full, so each texture goes in VRAM only if it still fits when it loads, otherwise in slower main RAM. `kLoadOrder` in
`app/scene.cpp` therefore loads the big, widely drawn textures first (floor, walls, rug), then the textures of the heavily drawn
models (couch, teak, brass, pillows, books, lava lamp liquid and blobs), then the small ones, and the large textures of cheap
models (art, TV screen) last. Only the order changed: no texture is smaller or different.

## Long trim boxes are subdivided
The PSP GE drops a triangle outright when it reaches behind the camera or far outside the screen. The ceiling beams and the
baseboards/crown were single 18 m (and 15 m) boxes, fine from outside the room but gone once the viewer stands inside it. `box()` in
`tools/gen_assets.py` now takes `seg`, and `build_trim()` cuts those boxes into cells of at most 1 m (`TRIM_SEG`). UVs interpolate across
the cells, so the look is identical; only `assets/models/trim.ply` changed (264 -> 3064 vertices). Other long boxes (credenza 7.4 m,
bookshelf, couch) are not subdivided; if one of them vanishes at close range, pass `seg=` to its `box()` call.

## STATUS: NOT built or run on a PSP
No PSP toolchain or hardware is available in the current environment, so this revision has not been compiled or tested on hardware. `build.sh` passed `bash -n`.
Things most likely to need a tweak on first run:
1. **Texture V direction** - PLY `t` is written as `1-v` (Blender convention as in the M3D samples). If textures are upside
   down: `python3 tools/gen_assets.py --raw-v`.
2. **Face winding** - if meshes look inside-out: `python3 tools/gen_assets.py --flip-winding`.
3. **Lighting** - uses `sceGuLightAtt` for distance falloff on top of M3D's lights; if it misbehaves, configure with
   `-DKIRK_LAVA_NO_LIGHT_ATT=ON`.
4. KIRK draws cost ~140-200 us each; the feed is throttled to ~100 draws/s (`KIRK_FEED_BURST`, `KIRK_FEED_SLEEP_US`); the HUD shows the measured rate. Font metrics for the HUD are assumed (Font1 16 px, Font0 8 px).
5. **The character is entirely untested on the device.** Most likely to need a tweak: (a) size - if she is half the intended height set `GIRL_WEIGHT_GAIN` to 1.0 (generator constant `WEIGHT_GAIN`); (b) brightness - stored normal length is `NORMAL_LEN` in `gen_girl.py`; (c) `COLOR_T8` texture loading of the paletted PNG (the M3D demo does the same for its fox); (d) the .m3a is ~2.4 MB of text and takes a few seconds to load; (e) animation pops when a clip starts mid-interpolation, because M3D does not expose resetting the interpolation phase; (f) cost: ~28k lit + 28k outline vertices on top of the room.
6. The load order is untested on the device. ASCII PLY loading may take several seconds.

## Licences
kirk-rng parts: MIT (c) m-c/d (`LICENSE.md`). M3D / OSLib: see `third_party/M3D/LICENSE.md` (GPLv2 text) and
`OSLIB-LICENSE.md` - linking them means distributing the combined program under their terms.
