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
#include "diag_state.h"

PSP_MODULE_INFO("kirk-lava-lamp", 0, 1, 1);
PSP_HEAP_SIZE_KB(-1024);
PSP_MAIN_THREAD_ATTR(PSP_THREAD_ATTR_VFPU | PSP_THREAD_ATTR_USER);

static M3D_Texture *g_font0, *g_font1;

volatile uint32_t g_diag_main_seq = 0;
volatile uint32_t g_diag_main_frame = 0;
volatile uint32_t g_diag_main_stage = DIAG_STAGE_NOT_STARTED;
volatile uint32_t g_diag_main_detail = 0;
volatile uint32_t g_diag_main_stage_since_us = 0;
volatile uint32_t g_diag_main_line = 0;
const char * volatile g_diag_main_file = "not-started";

void diagMark(uint32_t frame, uint32_t stage, uint32_t detail,
              const char *file, uint32_t line) {
  const uint32_t now_us = (uint32_t)sceKernelGetSystemTimeWide();
  ++g_diag_main_seq; /* odd = snapshot update in progress */
  __sync_synchronize();
  g_diag_main_frame = frame;
  g_diag_main_detail = detail;
  g_diag_main_file = file;
  g_diag_main_line = line;
  g_diag_main_stage_since_us = now_us;
  __sync_synchronize();
  g_diag_main_stage = stage; /* publish stage last */
  __sync_synchronize();
  ++g_diag_main_seq; /* even = stable snapshot */
}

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
  DIAG_MARK(0, DIAG_STAGE_LOGGER_OPEN, 0);
  unsigned long long process_start = sceKernelGetSystemTimeWide();
  int lr = pspLogOpenAppend(APP_LOG_PATH);
  pspLogWrite("============================================================");
  pspLogWrite("KIRK LAVA LAMP compiled %s %s", __DATE__, __TIME__);
  pspLogWrite("APP: logger open rc=%d is_open=%d path=%s", lr, pspLogIsOpen(), APP_LOG_PATH);
  pspLogWrite("APP: process entry elapsed_us=%llu sizeof(void*)=%u sizeof(long)=%u",
              sceKernelGetSystemTimeWide() - process_start, (unsigned)sizeof(void *), (unsigned)sizeof(long));
  pspLogWrite("APP: startup stage=KIRK_HELPER begin");

  /* 1) KIRK first: load the kernel helper, run one smoke draw, before the GPU is touched */
  DIAG_MARK(0, DIAG_STAGE_KIRK_LOAD, 0);
  int load_rc = kcallLoadPrx();
  pspLogWrite("APP: kcallLoadPrx -> %d (0x%08X)", load_rc, (unsigned)load_rc);
  int kirk_rc = -1;
  unsigned char smoke[20] = {0};
  if (load_rc == 0) {
    DIAG_MARK(0, DIAG_STAGE_KIRK_SMOKE, 0);
    pspLogWrite("APP: KIRK smoke test begin output=%p bytes=%u", (void *)smoke, (unsigned)sizeof(smoke));
    kirk_rc = kirk_trng_once(smoke);
    pspLogWrite("APP: kirk_trng_once -> %d (0x%08X)", kirk_rc, (unsigned)kirk_rc);
  } else {
    pspLogWrite("APP: KIRK smoke test skipped because helper load failed");
  }
  bool kirkOk = (load_rc == 0 && kirk_rc == 0);
  pspLogWrite("APP: startup stage=KIRK_HELPER done available=%d elapsed_us=%llu", kirkOk,
              sceKernelGetSystemTimeWide() - process_start);

  /* 2) graphics */
  pspLogWrite("APP: startup stage=M3D_INIT begin");
  DIAG_MARK(0, DIAG_STAGE_M3D_INIT, 0);
  M3D_Init(COLOR_5650, 0);
  pspLogWrite("APP: M3D_Init returned");
  M3D_DITHER(1);
  pspLogWrite("APP: M3D_DITHER enabled");
  M3D_KEYS->analogToDPadSensivity = 0;           /* we read the analog stick ourselves */
  pspLogWrite("APP: keys pointer=%p sensitivity=%d", (void *)M3D_KEYS, M3D_KEYS->analogToDPadSensivity);
  pspLogWrite("APP: M3D_GetFont(0) begin");
  DIAG_MARK(0, DIAG_STAGE_FONT0, 0);
  g_font0 = M3D_GetFont(0);
  pspLogWrite("APP: font0=%p", (void *)g_font0);
  pspLogWrite("APP: M3D_GetFont(1) begin");
  DIAG_MARK(0, DIAG_STAGE_FONT1, 1);
  g_font1 = M3D_GetFont(1);
  pspLogWrite("APP: font1=%p", (void *)g_font1);
  pspLogWrite("APP: startup stage=M3D_INIT done elapsed_us=%llu", sceKernelGetSystemTimeWide() - process_start);

  if (!kirkOk) {
#ifdef KIRK_LAVA_DEV_SOFT_RNG
    pspLogWrite("APP: DEV BUILD continuing without KIRK (software PRNG will be shown in red)");
#else
    char l2[100], l3[100];
    snprintf(l2, sizeof(l2), "kcallLoadPrx=%d  kirk_trng_once=%d (0x%08X)", load_rc, kirk_rc, (unsigned)kirk_rc);
    snprintf(l3, sizeof(l3), "needs custom firmware + kernel-mode PRX loading");
    pspLogWrite("APP: fatal condition KIRK unavailable; entering fatalScreen");
    fatalScreen("KIRK UNAVAILABLE", l2, l3);
    return 0;
#endif
  }

  Scene scene;
  char err[160] = {0};
  pspLogWrite("APP: startup stage=ASSET_LOAD begin total=%d", scene.totalAssets());
  DIAG_MARK(0, DIAG_STAGE_ASSET_LOAD, 0);
  loadingScreen("assets", 0, scene.totalAssets());
  if (!scene.load(loadingScreen, err, sizeof(err))) {
    pspLogWrite("APP: scene.load failed err=%s", err);
    fatalScreen("ASSET ERROR", err, "copy the assets/ folder next to the EBOOT / PRX");
    return 0;
  }
  pspLogWrite("APP: startup stage=ASSET_LOAD done elapsed_us=%llu", sceKernelGetSystemTimeWide() - process_start);

  pspLogWrite("APP: M3D_CameraInit begin");
  DIAG_MARK(0, DIAG_STAGE_CAMERA_INIT, 0);
  M3D_Camera *cam = M3D_CameraInit();
  pspLogWrite("APP: M3D_CameraInit result=%p", (void *)cam);
  pspLogWrite("APP: M3D_InitMatrixSystem begin fov=42 near=0.5 far=100");
  DIAG_MARK(0, DIAG_STAGE_MATRIX_INIT, 0);
  M3D_InitMatrixSystem(42.0f, 0.5f, 100.0f, 1);
  pspLogWrite("APP: M3D_InitMatrixSystem done");
  pspLogWrite("APP: M3D_SetMipMapping begin");
  DIAG_MARK(0, DIAG_STAGE_MIPMAP_INIT, 0);
  M3D_SetMipMapping(1, 0.6f);
  pspLogWrite("APP: M3D_SetMipMapping done");

  RoomState room = { false, false, true, true };
  pspLogWrite("APP: initial room state ceiling=%d floor=%d tv=%d lava=%d", room.ceiling, room.floorLamp, room.tv, room.lava);
  DIAG_MARK(0, DIAG_STAGE_CONFIGURE_LIGHTS, 0);
  scene.configureLights(room);

  M3D_Model *blobModels[3] = { scene.blobModel(0), scene.blobModel(1), scene.blobModel(2) };
  pspLogWrite("APP: blob palette models=%p/%p/%p dome=%p",
              (void *)blobModels[0], (void *)blobModels[1], (void *)blobModels[2], (void *)scene.dome());
  Lava lava;
  pspLogWrite("APP: Lava::init begin");
  DIAG_MARK(0, DIAG_STAGE_LAVA_INIT, 0);
  lava.init(blobModels, scene.dome());
  pspLogWrite("APP: Lava::init done active=%d spawned=%u", lava.active(), (unsigned)lava.spawned());

  pspLogWrite("APP: kirkFeedStart begin");
  DIAG_MARK(0, DIAG_STAGE_FEED_START, 0);
  int feed_start_rc = kirkFeedStart();
  pspLogWrite("APP: kirkFeedStart -> %d (0x%08X)", feed_start_rc, (unsigned)feed_start_rc);

  float yaw = 0.0f, pitch = 0.20f, dist = 8.8f, helpTimer = 12.0f, fps = 0.f;
  int hudMode = 0;
  unsigned long long last = sceKernelGetSystemTimeWide(), lastLog = last;
  float tUpd = 0, tScene = 0, tHud = 0; int tN = 0;
  float maxSimUs = 0, maxSceneUs = 0, maxHudUs = 0, maxFrameUs = 0;
  unsigned int frameNo = 0;
  const float tx = LAMP_X, ty = GLASS_Y0 + GLASS_H * 0.5f + 0.1f, tz = LAMP_Z + 0.2f;
  DIAG_MARK(0, DIAG_STAGE_FRAME_BEGIN, 0);
  pspLogWrite("APP: startup complete; entering frame loop camera_target=%+.3f/%+.3f/%+.3f", tx, ty, tz);

  for (;;) {
    unsigned long long now = sceKernelGetSystemTimeWide();
    unsigned long long frameStart = now;
    float dt = (float)(now - last) * 1e-6f; last = now;
    if (dt <= 0.f) dt = 1.f / 60.f;
    if (dt > 0.1f) dt = 0.1f;
    fps = (fps <= 0.f) ? 1.f / dt : fps + (1.f / dt - fps) * 0.05f;
    ++frameNo;
    DIAG_MARK(frameNo, DIAG_STAGE_FRAME_BEGIN, 0);
    const bool traceFrame = (frameNo <= 4u || (frameNo % 60u) == 0u);
    if (traceFrame) pspLogWrite("FRAME: #%u begin dt=%.6f fps=%.2f cam_yaw=%.3f pitch=%.3f dist=%.3f", frameNo, dt, fps, yaw, pitch, dist);

    /* ---- input ---- */
    DIAG_MARK(frameNo, DIAG_STAGE_INPUT, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=INPUT begin", frameNo);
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
    if (M3D_KEYS->pressed.start) {
      pspLogWrite("APP: START pressed at frame=%u; exiting loop", frameNo);
      break;
    }
    if (relight) { DIAG_MARK(frameNo, DIAG_STAGE_INPUT_LIGHTS, 0); scene.configureLights(room); }
    if (M3D_KEYS->pressed.cross || M3D_KEYS->pressed.square || M3D_KEYS->pressed.circle || M3D_KEYS->pressed.triangle)
      pspLogWrite("INPUT: ceiling=%d floor=%d tv=%d lava=%d", room.ceiling, room.floorLamp, room.tv, room.lava);
    if (helpTimer > 0) helpTimer -= dt;
    if (traceFrame) pspLogWrite("FRAME: #%u phase=INPUT done ax=%+.3f ay=%+.3f room=%d/%d/%d/%d hud=%d", frameNo, ax, ay, room.ceiling, room.floorLamp, room.tv, room.lava, hudMode);

    /* ---- simulation ---- */
    unsigned long long p0 = sceKernelGetSystemTimeWide();
    if (traceFrame) pspLogWrite("FRAME: #%u phase=SIMULATION begin", frameNo);
    DIAG_MARK(frameNo, DIAG_STAGE_FEED_TICK, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=FEED_TICK begin", frameNo);
    kirkFeedTick();
    if (traceFrame) pspLogWrite("FRAME: #%u phase=FEED_TICK done", frameNo);
    DIAG_MARK(frameNo, DIAG_STAGE_LAVA_UPDATE, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=LAVA_UPDATE begin dt=%.6f lamp=%d", frameNo, dt, room.lava);
    lava.update(dt, room.lava);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=LAVA_UPDATE done", frameNo);
    unsigned long long p1 = sceKernelGetSystemTimeWide();
    if (traceFrame) pspLogWrite("FRAME: #%u phase=SIMULATION done elapsed_us=%llu active=%d heat=%.3f spawned=%u", frameNo, p1 - p0, lava.active(), lava.heat(), (unsigned)lava.spawned());

    /* ---- render ---- */
    DIAG_MARK(frameNo, DIAG_STAGE_SCREEN_CLEAR, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=RENDER_CLEAR begin", frameNo);
    M3D_updateScreen(RGBA(0, 0, 0, 255));
    if (traceFrame) pspLogWrite("FRAME: #%u phase=RENDER_CLEAR done", frameNo);
    DIAG_MARK(frameNo, DIAG_STAGE_CAMERA_SET, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=CAMERA_SET begin cam=%p", frameNo, (void *)cam);
    M3D_CameraSet(cam);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=CAMERA_SET done", frameNo);
    DIAG_MARK(frameNo, DIAG_STAGE_CAMERA_POSITION, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=CAMERA_POSITION begin cam=%p", frameNo, (void *)cam);
    M3D_CameraSetPosition(cam, tx + dist * sinf(yaw) * cosf(pitch), ty + dist * sinf(pitch), tz + dist * cosf(yaw) * cosf(pitch));
    DIAG_MARK(frameNo, DIAG_STAGE_CAMERA_EYE, 0);
    M3D_CameraSetEye(cam, tx, ty, tz);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=CAMERA_POSITION done", frameNo);
    DIAG_MARK(frameNo, DIAG_STAGE_SCENE_CAMERA_SET, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=SCENE_RENDER begin", frameNo);
    scene.render(cam, lava, room);
    unsigned long long p2 = sceKernelGetSystemTimeWide();
    if (traceFrame) pspLogWrite("FRAME: #%u phase=SCENE_RENDER done elapsed_us=%llu", frameNo, p2 - p1);
    HudInfo hi = { hudMode, fps, helpTimer, &room };
    DIAG_MARK(frameNo, DIAG_STAGE_HUD_BEGIN, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=HUD begin", frameNo);
    hudDraw(hi, lava, g_font0, g_font1);
    unsigned long long p3 = sceKernelGetSystemTimeWide();
    if (traceFrame) pspLogWrite("FRAME: #%u phase=HUD done elapsed_us=%llu", frameNo, p3 - p2);
    tUpd += (float)(p1 - p0); tScene += (float)(p2 - p1); tHud += (float)(p3 - p2); tN++;
    if ((float)(p1 - p0) > maxSimUs) maxSimUs = (float)(p1 - p0);
    if ((float)(p2 - p1) > maxSceneUs) maxSceneUs = (float)(p2 - p1);
    if ((float)(p3 - p2) > maxHudUs) maxHudUs = (float)(p3 - p2);

    if (now - lastLog > 2000000ULL) {
      DIAG_MARK(frameNo, DIAG_STAGE_STATS, 0);
      const KirkStats *s = kirkFeedStats();
      pspLogWrite("STAT: frame=%u draws=%u rate=%u/s us/draw=%u feed_calls=%u last_call_at=%u last_call_us=%u max_call_us=%u batch=%u used=%u dropped=%u bubbles=%u active=%d heat=%.2f fps=%.1f rc=%d failures=%d state=%d",
                  frameNo, (unsigned)s->drawn, (unsigned)s->perSec, (unsigned)s->usPerDraw,
                  (unsigned)s->calls, (unsigned)s->lastCallAt, (unsigned)s->lastCallUs, (unsigned)s->maxCallUs, (unsigned)s->lastBatch,
                  (unsigned)s->consumed, (unsigned)s->dropped, (unsigned)lava.spawned(), lava.active(), lava.heat(), fps, s->lastRc, s->failures, (int)s->state);
      if (tN) pspLogWrite("TIME: avg_us/frame sim=%.0f scene=%.0f hud=%.0f max_us sim=%.0f scene=%.0f hud=%.0f frame=%.0f samples=%d",
                          tUpd / tN, tScene / tN, tHud / tN, maxSimUs, maxSceneUs, maxHudUs, maxFrameUs, tN);
      pspLogWrite("STATE: yaw=%.3f pitch=%.3f dist=%.3f room=%d/%d/%d/%d hud=%d help=%.2f cam=%p keys=%p",
                  yaw, pitch, dist, room.ceiling, room.floorLamp, room.tv, room.lava, hudMode, helpTimer, (void *)cam, (void *)M3D_KEYS);
      tUpd = tScene = tHud = 0; tN = 0;
      maxSimUs = maxSceneUs = maxHudUs = maxFrameUs = 0;
      lastLog = now;
    }

    /* Preserve the original ordering: read buttons after periodic stats. */
    unsigned long long buttonsStart = sceKernelGetSystemTimeWide();
    DIAG_MARK(frameNo, DIAG_STAGE_READ_BUTTONS, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u phase=BUTTONS begin", frameNo);
    M3D_ReadButtons();
    unsigned long long frameEnd = sceKernelGetSystemTimeWide();
    float frameUs = (float)(frameEnd - frameStart);
    if (frameUs > maxFrameUs) maxFrameUs = frameUs;
    if (traceFrame) pspLogWrite("FRAME: #%u phase=BUTTONS done elapsed_us=%llu total_frame_us=%.0f", frameNo, frameEnd - buttonsStart, frameUs);
    if (frameUs > 50000.0f) {
      pspLogWrite("SLOW_FRAME: frame=%u total_us=%.0f sim_us=%.0f scene_us=%.0f hud_us=%.0f dt=%.6f active=%d draws=%u",
                  frameNo, frameUs, (float)(p1 - p0), (float)(p2 - p1), (float)(p3 - p2), dt, lava.active(), (unsigned)kirkFeedStats()->drawn);
    }
    DIAG_MARK(frameNo, DIAG_STAGE_FRAME_COMPLETE, 0);
    if (traceFrame) pspLogWrite("FRAME: #%u complete", frameNo);
  }

  DIAG_MARK(frameNo, DIAG_STAGE_EXIT, 0);
  pspLogWrite("APP: exit requested after frame=%u", frameNo);
  kirkFeedStop();
  pspLogWrite("APP: closing log and quitting M3D");
  pspLogClose();
  M3D_Quit();
  return 0;
}
