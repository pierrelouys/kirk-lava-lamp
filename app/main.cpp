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
#include "diag.h"
#include "ui_text.h"

PSP_MODULE_INFO("kirk-lava-lamp", 0, 1, 1);
PSP_HEAP_SIZE_KB(-1024);
PSP_MAIN_THREAD_ATTR(PSP_THREAD_ATTR_VFPU | PSP_THREAD_ATTR_USER);

static M3D_Texture *g_font0, *g_font1;

static void centered(int size, int y, u32 c, const char *s) {
  int x = 240 - uiTextWidth(size, s) / 2;
  uiText(x < 0 ? 0 : x, y, size, c, s);
}

static void loadingScreen(const char *what, int i, int n) {
  DIAG_STAGE("loading");
  diagDetail(i);
  M3D_updateScreen(RGBA(10, 6, 4, 255));
  M3D_2DMode(1);
  centered(UI_BIG, 90, RGBA(255, 190, 90, 255), "KIRK LAVA LAMP");
  char b[100]; snprintf(b, sizeof(b), "loading %s  (%d/%d)", what, i, n);
  centered(UI_SMALL, 130, RGBA(220, 220, 220, 255), b);
  M3D_DrawGradientRect(80, 150, 320 * i / (n ? n : 1), 6, RGBA(120, 255, 150, 255), RGBA(255, 150, 40, 255), RGBA(120, 255, 150, 255), RGBA(255, 150, 40, 255));
  uiTextEnd();
  M3D_2DMode(0);
  diagFrame();
}

static void fatalScreen(const char *l1, const char *l2, const char *l3) {
  for (;;) {
    M3D_updateScreen(RGBA(30, 0, 0, 255));
    M3D_2DMode(1);
    centered(UI_BIG, 70, RGBA(255, 80, 80, 255), l1);
    centered(UI_SMALL, 110, RGBA(255, 255, 255, 255), l2);
    centered(UI_SMALL, 126, RGBA(255, 200, 160, 255), l3);
    centered(UI_SMALL, 200, RGBA(200, 200, 200, 255), "START to exit. Details: kirk-lava-lamp.log");
    uiTextEnd();
    M3D_2DMode(0);
    diagFrame();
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
  diagLoadConfig(APP_DIR "probe.txt");
  diagInstall();

  /* 1) KIRK first: load the kernel helper, run one smoke draw, before the GPU is touched */
  DIAG_STAGE("kcall.load");
  int load_rc = kcallLoadPrx();
  pspLogWrite("APP: kcallLoadPrx -> %d (0x%08X)", load_rc, (unsigned)load_rc);
  int kirk_rc = -1;
  unsigned char smoke[20] = {0};
  if (load_rc == 0) {
    DIAG_STAGE("kirk.once");
    kirk_rc = kirk_trng_once(smoke);
    pspLogWrite("APP: kirk_trng_once -> %d (0x%08X)", kirk_rc, (unsigned)kirk_rc);
  }
  bool kirkOk = (load_rc == 0 && kirk_rc == 0);

  /* 2) graphics */
  DIAG_STAGE("m3d.init");
  M3D_Init(COLOR_5650, 0);
  M3D_DITHER(1);
  M3D_KEYS->analogToDPadSensivity = 0;           /* we read the analog stick ourselves */
  g_font0 = M3D_GetFont(0);
  g_font1 = M3D_GetFont(1);
  DIAG_STAGE("text.init");
  uiTextInit(g_font0, g_font1, !g_diagCfg.m3dFont);
  pspLogWrite("APP: text backend = %s", uiTextBackend());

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
  pspLogWrite("APP: assets loaded; free mem %d bytes (largest block %d)", (int)sceKernelTotalFreeMemSize(), (int)sceKernelMaxFreeMemSize());

  DIAG_STAGE("camera.init");
  M3D_Camera *cam = M3D_CameraInit();
  M3D_InitMatrixSystem(42.0f, 0.5f, 100.0f, 1);
  M3D_SetMipMapping(1, 0.6f);

  RoomState room = { false, false, true, true };
  scene.configureLights(room);

  M3D_Texture *wax[3] = { scene.waxTexture(0), scene.waxTexture(1), scene.waxTexture(2) };
  Lava lava;
  lava.init(scene.sphere(), scene.dome(), wax);
  lava.setMaxActive(g_diagCfg.maxBlobs);

  if (!diagOn(DIAG_NOFEED)) kirkFeedStart();
  else pspLogWrite("APP: probe: KIRK feed thread NOT started");

  float yaw = 0.0f, pitch = -0.10f, dist = 8.6f, helpTimer = 12.0f, fps = 0.f;
  int hudMode = 0;
  unsigned long long last = sceKernelGetSystemTimeWide(), lastLog = last;
  float tUpd = 0, tScene = 0, tHud = 0; int tN = 0;
  const float tx = LAMP_X, ty = GLASS_Y0 + GLASS_H * 0.5f, tz = LAMP_Z + 0.2f;
  pspLogWrite("APP: entering main loop");

  for (;;) {
    DIAG_STAGE("frame.begin");
    unsigned long long now = sceKernelGetSystemTimeWide();
    float dt = (float)(now - last) * 1e-6f; last = now;
    if (dt <= 0.f) dt = 1.f / 60.f;
    if (dt > 0.1f) dt = 0.1f;
    fps = (fps <= 0.f) ? 1.f / dt : fps + (1.f / dt - fps) * 0.05f;

    /* ---- input ---- */
    DIAG_STAGE("input");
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
    yaw   = clampf(yaw, -1.7f, 1.7f);              /* stay in front of the back wall */
    pitch = clampf(pitch, -0.30f, 0.80f);
    dist  = clampf(dist, 3.0f, 12.0f);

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
    if (!diagOn(DIAG_NOBLOBS)) lava.update(dt, room.lava);
    unsigned long long p1 = sceKernelGetSystemTimeWide();

    /* ---- camera: orbit around the lamp but never leave the room ---- */
    float eye[3] = { tx + dist * sinf(yaw) * cosf(pitch), ty + dist * sinf(pitch), tz + dist * cosf(yaw) * cosf(pitch) };
    eye[0] = clampf(eye[0], ROOM_X0 + 0.7f, ROOM_X1 - 0.7f);
    eye[1] = clampf(eye[1], 0.9f, ROOM_H - 0.8f);
    eye[2] = clampf(eye[2], ROOM_Z0 + 0.7f, ROOM_Z1 - 0.7f);
    const float tgt[3] = { tx, ty, tz };

    /* ---- render ---- */
    DIAG_STAGE("m3d.updateScreen");
    M3D_updateScreen(RGBA(0, 0, 0, 255));
    DIAG_STAGE("camera.set");
    M3D_CameraSet(cam);
    M3D_CameraSetPosition(cam, eye[0], eye[1], eye[2]);
    M3D_CameraSetEye(cam, tgt[0], tgt[1], tgt[2]);
    scene.render(cam, lava, room, eye, tgt);
    unsigned long long p2 = sceKernelGetSystemTimeWide();
    if (!diagOn(DIAG_NOHUD)) {
      DIAG_STAGE("hud");
      HudInfo hi = { hudMode, fps, helpTimer, &room };
      hudDraw(hi, lava, g_font0, g_font1);
    }
    unsigned long long p3 = sceKernelGetSystemTimeWide();
    tUpd += (float)(p1 - p0); tScene += (float)(p2 - p1); tHud += (float)(p3 - p2); tN++;

    if (now - lastLog > 2000000ULL) {
      const KirkStats *s = kirkFeedStats();
      pspLogWrite("STAT: draws=%u rate=%u/s us/draw=%u used=%u dropped=%u bubbles=%u active=%d heat=%.2f fps=%.1f rc=%d bad=%u",
                  (unsigned)s->drawn, (unsigned)s->perSec, (unsigned)s->usPerDraw, (unsigned)s->consumed,
                  (unsigned)s->dropped, (unsigned)lava.spawned(), lava.active(), lava.heat(), fps, s->lastRc, (unsigned)lava.sanitized());
      if (tN) pspLogWrite("TIME: avg per frame (CPU, us): sim=%.0f scene=%.0f hud=%.0f frames=%d | scene: drawn=%d culled=%d tris=%d lightSlots=%d | free mem=%d",
                          tUpd / tN, tScene / tN, tHud / tN, tN, scene.statDrawn(), scene.statCulled(), scene.statTris(), scene.statLights(), (int)sceKernelTotalFreeMemSize());
      pspLogWrite("CAM: yaw=%.2f pitch=%.2f dist=%.1f eye=(%.1f,%.1f,%.1f)", yaw, pitch, dist, eye[0], eye[1], eye[2]);
      tUpd = tScene = tHud = 0; tN = 0;
      lastLog = now;
    }
    DIAG_STAGE("buttons");
    M3D_ReadButtons();
    diagFrame();
  }

  pspLogWrite("APP: exit requested");
  diagShutdown();
  kirkFeedStop();
  uiTextShutdown();
  pspLogClose();
  M3D_Quit();
  return 0;
}
