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
#include "psp-log.h"
#include "kcall-loader.h"
#include "kirk-trng.h"
#include "kirk_feed.h"
#include "assets_manifest.h"
#include "lava.h"
#include "scene.h"
#include "hud.h"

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
    centered(g_font0, 200, RGBA(200, 200, 200, 255), "START to exit. Details: kirk-lava-lamp.log");
    M3D_2DMode(0);
    M3D_ReadButtons();
    if (M3D_KEYS->pressed.start) break;
  }
  pspLogClose();
  M3D_Quit();
}

static float clampf(float v, float a, float b) { return v < a ? a : (v > b ? b : v); }

int main() {
  int lr = pspLogOpenAppend(APP_LOG_PATH);
  pspLogWrite("============================================================");
  pspLogWrite("KIRK LAVA LAMP  compiled %s %s", __DATE__, __TIME__);
  (void)lr;

  /* 1) KIRK first: load the kernel helper, run one smoke draw, before the GPU is touched */
  int load_rc = kcallLoadPrx();
  pspLogWrite("APP: kcallLoadPrx -> %d (0x%08X)", load_rc, (unsigned)load_rc);
  int kirk_rc = -1;
  unsigned char smoke[20] = {0};
  if (load_rc == 0) {
    kirk_rc = kirk_trng_once(smoke);
    pspLogWrite("APP: kirk_trng_once -> %d (0x%08X)", kirk_rc, (unsigned)kirk_rc);
  }
  bool kirkOk = (load_rc == 0 && kirk_rc == 0);

  /* 2) graphics */
  M3D_Init(COLOR_5650, 0);
  M3D_DITHER(1);
  M3D_KEYS->analogToDPadSensivity = 0;           /* we read the analog stick ourselves */
  g_font0 = M3D_GetFont(0);
  g_font1 = M3D_GetFont(1);

  if (!kirkOk) {
#ifdef KIRK_LAVA_DEV_SOFT_RNG
    pspLogWrite("APP: DEV BUILD continuing without KIRK (software PRNG will be shown in red)");
#else
    char l2[100], l3[100];
    snprintf(l2, sizeof(l2), "kcallLoadPrx=%d  kirk_trng_once=%d (0x%08X)", load_rc, kirk_rc, (unsigned)kirk_rc);
    snprintf(l3, sizeof(l3), "needs custom firmware + kernel-mode PRX loading");
    fatalScreen("KIRK UNAVAILABLE", l2, l3);
    return 0;
#endif
  }

  Scene scene;
  char err[160] = {0};
  loadingScreen("assets", 0, scene.totalAssets());
  if (!scene.load(loadingScreen, err, sizeof(err))) {
    fatalScreen("ASSET ERROR", err, "copy the assets/ folder next to the EBOOT / PRX");
    return 0;
  }

  M3D_Camera *cam = M3D_CameraInit();
  M3D_InitMatrixSystem(42.0f, 0.5f, 100.0f, 1);
  M3D_SetMipMapping(1, 0.6f);

  RoomState room = { false, false, true, true };
  scene.configureLights(room);

  M3D_Texture *wax[3] = { scene.waxTexture(0), scene.waxTexture(1), scene.waxTexture(2) };
  Lava lava;
  lava.init(scene.sphere(), scene.dome(), wax);

  kirkFeedStart();

  float yaw = 0.0f, pitch = 0.20f, dist = 8.8f, helpTimer = 12.0f, fps = 0.f;
  int hudMode = 0;
  unsigned long long last = sceKernelGetSystemTimeWide(), lastLog = last;
  float tUpd = 0, tScene = 0, tHud = 0; int tN = 0;
  const float tx = LAMP_X, ty = GLASS_Y0 + GLASS_H * 0.5f + 0.1f, tz = LAMP_Z + 0.2f;

  for (;;) {
    unsigned long long now = sceKernelGetSystemTimeWide();
    float dt = (float)(now - last) * 1e-6f; last = now;
    if (dt <= 0.f) dt = 1.f / 60.f;
    if (dt > 0.1f) dt = 0.1f;
    fps = (fps <= 0.f) ? 1.f / dt : fps + (1.f / dt - fps) * 0.05f;

    /* ---- input ---- */
    float ax = 0, ay = 0;
    if (M3D_KEYS->analogX > 24 || M3D_KEYS->analogX < -24) ax = M3D_KEYS->analogX / 128.f;
    if (M3D_KEYS->analogY > 24 || M3D_KEYS->analogY < -24) ay = M3D_KEYS->analogY / 128.f;
    yaw   += ax * dt * 1.8f;
    pitch += -ay * dt * 1.1f;
    if (M3D_KEYS->held.left)  yaw -= dt * 1.4f;
    if (M3D_KEYS->held.right) yaw += dt * 1.4f;
    if (M3D_KEYS->held.up)    dist -= dt * 5.0f;
    if (M3D_KEYS->held.down)  dist += dt * 5.0f;
    if (M3D_KEYS->held.L) pitch += dt * 0.8f;
    if (M3D_KEYS->held.R) pitch -= dt * 0.8f;
    pitch = clampf(pitch, -0.15f, 1.25f);
    dist = clampf(dist, 3.0f, 14.0f);

    bool relight = false;
    if (M3D_KEYS->pressed.cross)    { room.ceiling = !room.ceiling;     }
    if (M3D_KEYS->pressed.square)   { room.floorLamp = !room.floorLamp; relight = true; }
    if (M3D_KEYS->pressed.triangle) { room.tv = !room.tv;               }
    if (M3D_KEYS->pressed.circle)   { room.lava = !room.lava;           }
    if (M3D_KEYS->pressed.select)   { hudMode = (hudMode + 1) % 3; }
    if (M3D_KEYS->pressed.start)    break;
    if (relight) scene.configureLights(room);
    if (M3D_KEYS->pressed.cross || M3D_KEYS->pressed.square || M3D_KEYS->pressed.circle || M3D_KEYS->pressed.triangle)
      pspLogWrite("INPUT: ceiling=%d floor=%d tv=%d lava=%d", room.ceiling, room.floorLamp, room.tv, room.lava);
    if (helpTimer > 0) helpTimer -= dt;

    /* ---- simulation ---- */
    unsigned long long p0 = sceKernelGetSystemTimeWide();
    kirkFeedTick();
    lava.update(dt, room.lava);
    unsigned long long p1 = sceKernelGetSystemTimeWide();

    /* ---- render ---- */
    M3D_updateScreen(RGBA(0, 0, 0, 255));
    M3D_CameraSet(cam);
    M3D_CameraSetPosition(cam, tx + dist * sinf(yaw) * cosf(pitch), ty + dist * sinf(pitch), tz + dist * cosf(yaw) * cosf(pitch));
    M3D_CameraSetEye(cam, tx, ty, tz);
    scene.render(cam, lava, room);

    unsigned long long p2 = sceKernelGetSystemTimeWide();
    HudInfo hi = { hudMode, fps, helpTimer, &room };
    hudDraw(hi, lava, g_font0, g_font1);
    unsigned long long p3 = sceKernelGetSystemTimeWide();
    tUpd += (float)(p1 - p0); tScene += (float)(p2 - p1); tHud += (float)(p3 - p2); tN++;

    if (now - lastLog > 2000000ULL) {
      const KirkStats *s = kirkFeedStats();
      pspLogWrite("STAT: draws=%u rate=%u/s us/draw=%u used=%u dropped=%u bubbles=%u active=%d heat=%.2f fps=%.1f rc=%d",
                  (unsigned)s->drawn, (unsigned)s->perSec, (unsigned)s->usPerDraw, (unsigned)s->consumed,
                  (unsigned)s->dropped, (unsigned)lava.spawned(), lava.active(), lava.heat(), fps, s->lastRc);
      if (tN) pspLogWrite("TIME: avg per frame (CPU submit, us): sim=%.0f scene=%.0f hud=%.0f  frames=%d", tUpd / tN, tScene / tN, tHud / tN, tN);
      tUpd = tScene = tHud = 0; tN = 0;
      lastLog = now;
    }
    M3D_ReadButtons();
  }

  pspLogWrite("APP: exit requested");
  kirkFeedStop();
  pspLogClose();
  M3D_Quit();
  return 0;
}
