/*
 * KIRK LAVA LAMP  -  a 1970s living room whose lava lamp is driven by the
 * PSP's KIRK hardware true random number generator.
 *
 * Built on: M3D (OSLib + AMGLib + Bullet) for the 3D scene, and the KIRK
 * TRNG kernel helper (kcall.prx) from the kirk-rng project (MIT, (c) m-c/d).
 */
#include "m3d_include.h"
#include <pspkernel.h>
#include <stdio.h>
#include <math.h>
#include <string.h>
#include "config.h"
#include "app-path.h"
#include "psp-log.h"
#ifndef KIRK_LAVA_NO_KIRK
#include "kcall-loader.h"
#include "kirk-trng.h"
#endif
#include "kirk_feed.h"
#include "interact.h"
#include "assets_manifest.h"
#include "lava.h"
#include "scene.h"
#include "hud.h"
#include "girl.h"
#include "girl_layout.h"
#include "perf.h"
#include "vfpu.h"
#include "cull.h"

PSP_MODULE_INFO("kirk-lava-lamp", 0, 1, 1);
PSP_HEAP_SIZE_KB(-1024);
PSP_MAIN_THREAD_ATTR(PSP_THREAD_ATTR_VFPU | PSP_THREAD_ATTR_USER);

static M3D_Texture *g_font0, *g_font1;

static void centered(M3D_Texture *f, int y, u32 c, const char *s) {
  char b[200]; strncpy(b, s, 199); b[199] = 0;
  int x = 240 - (int)strlen(b) * (f == g_font1 ? 8 : 4);
  M3D_Print(f, x < 0 ? 0 : x, y, c, 0, 0, 0, b);
}

static void loadingScreen(const char *what, int i, int n) {
  M3D_updateScreen(RGBA(10, 6, 4, 255));
  M3D_2DMode(1);
  centered(g_font1, 90, RGBA(255, 190, 90, 255), "KIRK LAVA LAMP");
  char b[100]; snprintf(b, sizeof(b), "loading %s  (%d/%d)", what, i, n);
  centered(g_font0, 130, RGBA(220, 220, 220, 255), b);
  M3D_DrawGradientRect(80, 150, 320 * i / (n ? n : 1), 6, RGBA(120, 255, 150, 255), RGBA(255, 150, 40, 255), RGBA(120, 255, 150, 255), RGBA(255, 150, 40, 255));
  M3D_2DMode(0);
}

static void fatalScreen(const char *l1, const char *l2, const char *l3) {
  for (;;) {
    M3D_updateScreen(RGBA(30, 0, 0, 255));
    M3D_2DMode(1);
    centered(g_font1, 70, RGBA(255, 80, 80, 255), l1);
    centered(g_font0, 110, RGBA(255, 255, 255, 255), l2);
    centered(g_font0, 126, RGBA(255, 200, 160, 255), l3);
    centered(g_font0, 200, RGBA(200, 200, 200, 255), "HOME to exit. Details: kirk-lava-lamp.log");
    M3D_2DMode(0);
    M3D_ReadButtons();
  }   /* leaves through the HOME button (exit callback) */
}

static inline float clampf(float v, float a, float b) { return vf_clampf(v, a, b); }

int main(int argc, char **argv) {
  appPathInit(argc, argv);
  char logPath[320];
  snprintf(logPath, sizeof(logPath), "%s" APP_NAME ".log", appDir());
  pspLogOpen(logPath);
  perfThread(pspLogStartAsync(), "log_writer");
  pspLogWrite("BUILD %s %s KLL_PERF=%d", __DATE__, __TIME__, KLL_PERF);

  /* 1) KIRK first: load the kernel helper, run one smoke draw, before the GPU is touched */
#ifdef KIRK_LAVA_NO_KIRK
  /* TEMP / PPSSPP build: KIRK is off. Nothing below touches the kernel helper. */
  pspLogWrite("KIRK: OFF in this build (KIRK_LAVA_NO_KIRK); software PRNG only");
  bool kirkOk = true;
#else
  int load_rc = kcallLoadPrx();
  int kirk_rc = -1;
  unsigned char smoke[20] = {0};
  if (load_rc == 0) {
    kirk_rc = kirk_trng_once(smoke);
    if (kirk_rc == 0) {
      char hx[2 * sizeof(smoke) + 1];
      for (unsigned i = 0; i < sizeof(smoke); ++i) snprintf(hx + 2 * i, 3, "%02X", smoke[i]);
      pspLogWrite("KIRK: first draw ok: %s", hx);
    } else {
      pspLogWrite("KIRK: first draw failed rc=%d (0x%08X)", kirk_rc, (unsigned)kirk_rc);
    }
  }
  bool kirkOk = (load_rc == 0 && kirk_rc == 0);

#endif

  /* 2) graphics */
  M3D_Init(COLOR_5650, 0);
  M3D_DITHER(1);
  M3D_KEYS->analogToDPadSensivity = 0;           /* we read the analog stick ourselves */
  g_font0 = M3D_GetFont(0);
  g_font1 = M3D_GetFont(1);

  if (!kirkOk) {
#ifdef KIRK_LAVA_DEV_SOFT_RNG
    pspLogWrite("KIRK: DEV BUILD continuing without KIRK (software PRNG will be shown in red)");
#else
    char l2[100], l3[100];
    snprintf(l2, sizeof(l2), "kcallLoadPrx=%d  kirk_trng_once=%d (0x%08X)", load_rc, kirk_rc, (unsigned)kirk_rc);
    snprintf(l3, sizeof(l3), "needs custom firmware + kernel-mode PRX loading");
    fatalScreen("KIRK UNAVAILABLE", l2, l3);
    return 0;
#endif
  }

  unsigned long long loadT0 = sceKernelGetSystemTimeWide();
  Scene scene;
  char err[160] = {0};
  loadingScreen("assets", 0, scene.totalAssets());
  if (!scene.load(loadingScreen, err, sizeof(err))) {
    fatalScreen("ASSET ERROR", err, "copy the assets/ folder next to the EBOOT / PRX");
    return 0;
  }

  M3D_Camera *cam = M3D_CameraInit();
  M3D_InitMatrixSystem(42.0f, 0.5f, 100.0f, 1);
  M3D_SetMipMapping(1, 0.0f);  /* draw-time level bias; the mip levels themselves are loaded per texture in Scene::load */

  RoomState room = { true, true, true, true };   /* all lights on; the girl switches them from up close (app/interact.h) */
  scene.configureLights(room);

  M3D_Model *blobModels[3] = { scene.blobModel(0), scene.blobModel(1), scene.blobModel(2) };
  Lava lava;
  lava.init(blobModels, scene.dome());

  /* the player character: ~2.4 MB of text model, so this takes a few seconds on the device */
  Girl girl;
  loadingScreen("girl", 0, 1);
  if (!girl.load(err, sizeof(err))) {
    fatalScreen("ASSET ERROR", err, "copy the assets/ folder next to the EBOOT / PRX");
    return 0;
  }
  perfItemInfo(PG_GIRL, "girl", GIRL_TRIS * 3, GIRL_TRIS, 1);
  pspLogWrite("[KLL-LOAD] all assets %u ms", (unsigned)((sceKernelGetSystemTimeWide() - loadT0) / 1000));
  kirkFeedStart();
  perfInit();
  perfGpuInit();

  /* Third-person camera orbiting the girl. yaw 0 looks towards -z (the lamp wall); yaw grows turning right. */
  const float kLookAtH = 2.3f, kDistMin = 3.5f, kDistMax = 15.0f;
  float camYaw = 0.0f, camPitch = 0.30f, camDist = 9.0f;
  girl.reset(1.5f, -2.5f, 0.0f);
  float helpTimer = 12.0f, fps = 0.f;
  int hudMode = 1;                                  /* 0 full, 1 compact (default), 2 off */
  /* first person (Triangle): she stands still and the stick looks around, like Ocarina of Time's first-person mode */
  bool fpv = false; float fpvYaw = 0.f, fpvPitch = 0.f, fpvEyeY = 3.5f;
  unsigned long long last = sceKernelGetSystemTimeWide();

  for (;;) {
    perfFrameTop();
    unsigned long long now = sceKernelGetSystemTimeWide();
    float dt = (float)(now - last) * 1e-6f; last = now;
    if (dt <= 0.f) dt = 1.f / 60.f;
    if (dt > 0.1f) dt = 0.1f;
    fps = (fps <= 0.f) ? 1.f / dt : fps + (1.f / dt - fps) * 0.05f;
    perfMark(PB_OTHER);

    /* ---- input ----
     * stick: walk (relative to the camera)   D-pad: orbit left/right, tilt up/down   R/L: zoom   Cross: sit / stand up / switch
     * Triangle: first person on/off. In first person the stick only looks around (no walking); D-pad and R/L do nothing. */
    float ax = 0, ay = 0;
    if (M3D_KEYS->analogX > 24 || M3D_KEYS->analogX < -24) ax = M3D_KEYS->analogX / 128.f;
    if (M3D_KEYS->analogY > 24 || M3D_KEYS->analogY < -24) ay = M3D_KEYS->analogY / 128.f;
    if (M3D_KEYS->pressed.triangle) {
      fpv = !fpv;
      pspLogWrite("[KLL-EV] first person %d", (int)fpv);
      if (fpv) { fpvYaw = girl.heading(); fpvPitch = 0.f; fpvEyeY = girl.seated() ? 2.6f : 3.5f; }
      else     { camYaw = fpvYaw; }                       /* the orbit camera comes back behind where she was looking */
    }
    if (fpv) {
      fpvYaw += ax * dt * 2.2f;                           /* stick right = turn right */
      fpvPitch = clampf(fpvPitch - ay * dt * 1.6f, -1.2f, 1.2f);   /* stick up = look up */
    } else {
      if (M3D_KEYS->held.right) camYaw += dt * 1.8f;
      if (M3D_KEYS->held.left)  camYaw -= dt * 1.8f;
      if (M3D_KEYS->held.up)    camPitch += dt * 0.9f;
      if (M3D_KEYS->held.down)  camPitch -= dt * 0.9f;
      camPitch = clampf(camPitch, 0.05f, 1.25f);
      if (M3D_KEYS->held.R) camDist -= dt * 6.0f;
      if (M3D_KEYS->held.L) camDist += dt * 6.0f;
      camDist = clampf(camDist, kDistMin, kDistMax);
    }
    {
      Girl::Input gi;
      float f = -ay, r = ax;                                   /* stick up = forward */
      float sy, cy; vf_sincos(camYaw, &sy, &cy);
      gi.dirX = sy * f + cy * r;
      gi.dirZ = -cy * f + sy * r;
      if (fpv) { gi.dirX = 0.f; gi.dirZ = 0.f; }          /* no walking in first person */
      gi.interact = M3D_KEYS->pressed.cross;
      /* Cross near the couch sits; otherwise near the tv / lava lamp / floor light / wall switch it toggles that light */
      if (gi.interact && girl.canAct() && !girl.prompt()) {
        int act = interactNearest(girl.x(), girl.z());
        if (act >= 0) {
          bool *f = interactFlag(room, act); *f = !*f;
          scene.configureLights(room);
          pspLogWrite("ROOM: switch %d is now %s", act, *f ? "on" : "off");
          gi.interact = false;
        }
      }
      { PERF_ZONE(PZ_GIRL_UPD); girl.update(dt, gi); }
    }
    if (M3D_KEYS->pressed.select)   { hudMode = (hudMode + 1) % 3; pspLogWrite("[KLL-EV] hud mode %d", hudMode); }
    if (helpTimer > 0) helpTimer -= dt;
    perfMark(PB_INPUT);

    /* ---- simulation ---- */
    kirkFeedTick();
    perfMark(PB_KIRK);
    lava.update(dt, room.lava);
    perfMark(PB_LAVA_SIM);

    /* ---- render ---- */
    /* M3D_updateScreen() starts with oslEndDrawing() (guarded, so a second call is a no-op).
     * Calling it first separates "GPU still draining the last frame" from the vsync/flip. */
    oslEndDrawing();
    perfMark(PB_GPU_WAIT);
    M3D_updateScreen(RGBA(0, 0, 0, 255));
    perfMark(PB_FLIP);
    perfGpuHarvest();                         /* previous frame is fully finished here */
    perfGpuBegin();
    perfMark(PB_PROF);
    M3D_CameraSet(cam);
    if (fpv) {
      /* eyes of the girl: a little in front of her head, height follows sit / stand smoothly */
      float k = dt * 6.f; if (k > 1.f) k = 1.f;
      fpvEyeY += ((girl.seated() ? 2.6f : 3.5f) - fpvEyeY) * k;
      float sp, cp, sya, cya, sh, ch;
      vf_sincos(fpvPitch, &sp, &cp); vf_sincos(fpvYaw, &sya, &cya); vf_sincos(girl.heading(), &sh, &ch);
      float dx = sya * cp, dy = sp, dz = -cya * cp;
      float ex = girl.x() + sh * 0.15f, ez = girl.z() - ch * 0.15f;
      M3D_CameraSetPosition(cam, ex, fpvEyeY, ez);
      M3D_CameraSetEye(cam, ex + dx, fpvEyeY + dy, ez + dz);
      cullSetCamera(ex, fpvEyeY, ez, ex + dx, fpvEyeY + dy, ez + dz);
    } else {
      /* eye = look-at point pulled back along the orbit direction, shortened until it is inside the room */
      float tx = girl.x(), ty = girl.seated() ? kLookAtH - 0.5f : kLookAtH, tz = girl.z();
      float sya, cya, sp, cp; vf_sincos(camYaw, &sya, &cya); vf_sincos(camPitch, &sp, &cp);
      float dx = -sya * cp, dy = sp, dz = cya * cp;
      float d = camDist;
      const float pad = 0.5f;
      if (dx > 1e-4f)  d = vf_minf(d, (ROOM_X1 - pad - tx) / dx);
      if (dx < -1e-4f) d = vf_minf(d, (ROOM_X0 + pad - tx) / dx);
      if (dz > 1e-4f)  d = vf_minf(d, (ROOM_Z1 - pad - tz) / dz);
      if (dz < -1e-4f) d = vf_minf(d, (ROOM_Z0 + pad - tz) / dz);
      if (dy > 1e-4f)  d = vf_minf(d, (ROOM_H - pad - ty) / dy);
      if (dy < -1e-4f) d = vf_minf(d, (0.4f - ty) / dy);
      if (d < 1.5f) d = 1.5f;
      M3D_CameraSetPosition(cam, tx + dx * d, ty + dy * d, tz + dz * d);
      M3D_CameraSetEye(cam, tx, ty, tz);
      cullSetCamera(tx + dx * d, ty + dy * d, tz + dz * d, tx, ty, tz);
    }
    {
      PerfContext pc;
      pc.lights = (room.ceiling ? 1 : 0) | (room.floorLamp ? 2 : 0) | (room.tv ? 4 : 0) | (room.lava ? 8 : 0);
      pc.yaw = camYaw; pc.pitch = camPitch; pc.dist = camDist;
      pc.heat = lava.heat(); pc.blobs = lava.active(); pc.hudMode = hudMode;
      pc.vramUsed = M3D_GetUsedVRAM(); pc.vramTotal = M3D_GetTotalVRAM();
      perfContext(pc);
    }
    perfMark(PB_CAMERA);
    scene.render(cam, lava, room, fpv ? 0 : &girl);            /* marks sc_* buckets itself */
    const char *prompt = girl.prompt();
    if (!prompt && girl.canAct()) { int act = interactNearest(girl.x(), girl.z()); if (act >= 0) prompt = interactPrompt(act, room); }
    HudInfo hi = { hudMode, fps, helpTimer, &room, prompt };
    hudDraw(hi, lava, g_font0, g_font1);
    perfGpuMark(PG_HUD, PGC_HUD);
    perfMark(PB_HUD);

    M3D_ReadButtons();
    perfMark(PB_BUTTONS);
  }

  /* the loop has no exit of its own: the HOME button ends the app through the system's exit callback */
  kirkFeedStop();
  pspLogClose();
  M3D_Quit();
  return 0;
}
