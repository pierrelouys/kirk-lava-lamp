#include "hud.h"
#include "kirk_feed.h"
#include "psp-log.h"
#include "diag_state.h"
#include <stdio.h>
#include <string.h>

static void hex(const uint8_t *p, int n, char *out) {
  static const char *H = "0123456789ABCDEF";
  for (int i = 0; i < n; ++i) { out[2 * i] = H[p[i] >> 4]; out[2 * i + 1] = H[p[i] & 15]; }
  out[2 * n] = 0;
}
static unsigned int g_hud_frame_current = 0;
static uint32_t hudCoordDetail(int x, int y) {
  return ((uint32_t)(x & 0xffff) << 16) | (uint32_t)(y & 0xffff);
}
static void text(M3D_Texture *f, int x, int y, u32 col, const char *s) {
  DIAG_MARK(g_hud_frame_current, DIAG_STAGE_HUD_TEXT, hudCoordDetail(x, y));
  char buf[200]; strncpy(buf, s, sizeof(buf) - 1); buf[sizeof(buf) - 1] = 0;
  M3D_Print(f, x, y, col, 0, 0, 0, buf);
}
static void rect(int x, int y, int w, int h, u32 c) { DIAG_MARK(g_hud_frame_current, DIAG_STAGE_HUD_RECT, hudCoordDetail(x, y)); M3D_DrawGradientRect(x, y, w, h, c, c, c, c); }

static const char *kPal[3] = {"ORANGE", "PINK", "AMBER"};

void hudDraw(const HudInfo &h, const Lava &lava, M3D_Texture *f0, M3D_Texture *f1) {
  static unsigned int hud_frame = 0;
  ++hud_frame;
  g_hud_frame_current = hud_frame;
  DIAG_MARK(hud_frame, DIAG_STAGE_HUD_BEGIN, (uint32_t)h.mode);
  const bool trace = (hud_frame == 1 || (hud_frame % 60u) == 0u);
  const KirkStats *st = kirkFeedStats();
  if (trace) pspLogWrite("HUD: frame=%u begin mode=%d fonts=%p/%p stats=%p", hud_frame, h.mode, (void *)f0, (void *)f1, (void *)st);
  KirkRecord cur; bool have = kirkFeedRecent(0, &cur);
  char b[160], hx[64];

  if (trace) pspLogWrite("HUD: frame=%u 2D mode begin", hud_frame);
  DIAG_MARK(hud_frame, DIAG_STAGE_HUD_2D_MODE, 1);
  M3D_2DMode(1);
  if (trace) pspLogWrite("HUD: frame=%u 2D mode active", hud_frame);
  bool bad = (st->state == KIRK_STATE_FAILED || st->state == KIRK_STATE_IDLE);
  bool soft = (st->state == KIRK_STATE_DEV_SOFT);

  if (h.mode == 2) {                         /* off: just a status dot */
    if (trace) pspLogWrite("HUD: frame=%u mode=OFF dot draw", hud_frame);
    rect(6, 6, 6, 6, bad ? RGBA(255, 40, 40, 255) : (soft ? RGBA(255, 160, 0, 255) : RGBA(60, 255, 90, 255)));
    DIAG_MARK(hud_frame, DIAG_STAGE_HUD_2D_MODE, 0);
    M3D_2DMode(0);
    DIAG_MARK(hud_frame, DIAG_STAGE_HUD_COMPLETE, (uint32_t)h.mode);
    if (trace) pspLogWrite("HUD: frame=%u complete mode=OFF", hud_frame);
    return;
  }

  if (h.mode == 1) {                         /* compact: one strip */
    if (trace) pspLogWrite("HUD: frame=%u mode=COMPACT strip draw", hud_frame);
    rect(0, 246, 480, 26, RGBA(0, 0, 0, 170));
    if (have) { hex(cur.rnd, 20, hx); snprintf(b, sizeof(b), "KIRK %s", hx); } else snprintf(b, sizeof(b), "KIRK waiting...");
    text(f0, 6, 250, RGBA(130, 255, 150, 255), b);
    snprintf(b, sizeof(b), "draws %u  %u/s  bubbles %u  %.0f fps", (unsigned)st->drawn, (unsigned)st->perSec, (unsigned)lava.spawned(), h.fps);
    text(f0, 6, 261, RGBA(200, 200, 200, 255), b);
    DIAG_MARK(hud_frame, DIAG_STAGE_HUD_2D_MODE, 0);
    M3D_2DMode(0);
    DIAG_MARK(hud_frame, DIAG_STAGE_HUD_COMPLETE, (uint32_t)h.mode);
    if (trace) pspLogWrite("HUD: frame=%u complete mode=COMPACT", hud_frame);
    return;
  }

  /* ---- full panel ---- */
  if (trace) pspLogWrite("HUD: frame=%u mode=FULL panel begin", hud_frame);
  DIAG_MARK(hud_frame, DIAG_STAGE_HUD_RECT, hudCoordDetail(0, 186));
  M3D_DrawGradientRect(0, 186, 480, 86, RGBA(0, 0, 0, 120), RGBA(0, 0, 0, 120), RGBA(0, 0, 0, 215), RGBA(0, 0, 0, 215));
  DIAG_MARK(hud_frame, DIAG_STAGE_HUD_LINE, hudCoordDetail(0, 186));
  M3D_DrawLine(0, 186, RGBA(60, 255, 120, 255), 480, 186, RGBA(255, 150, 40, 255));

  const char *tag = bad ? "KIRK TRNG  *** UNAVAILABLE ***" : (soft ? "SOFTWARE RNG - NOT KIRK (dev build)" : "KIRK HARDWARE TRNG");
  u32 tagc = bad ? RGBA(255, 70, 70, 255) : (soft ? RGBA(255, 160, 0, 255) : RGBA(120, 255, 160, 255));
  text(f0, 6, 190, tagc, tag);
  snprintf(b, sizeof(b), "draw #%u   %u/s   %u us   used %u   %.0f fps",
           have ? (unsigned)cur.seq : 0u, (unsigned)st->perSec, (unsigned)st->usPerDraw, (unsigned)lava.recordsUsed(), h.fps);
  text(f0, 6, 200, RGBA(200, 200, 200, 255), b);

  if (trace) pspLogWrite("HUD: frame=%u main KIRK panel done have_recent=%d", hud_frame, have);
  if (have) {
    hex(cur.rnd, 10, hx);       text(f1, 6, 212, RGBA(150, 255, 170, 255), hx);
    hex(cur.rnd + 10, 10, hx);  text(f1, 6, 228, RGBA(150, 255, 170, 255), hx);
    hex(cur.counter, 8, hx);    snprintf(b, sizeof(b), "CTR %s", hx);
    text(f0, 6, 245, RGBA(120, 150, 130, 255), b);
  } else {
    text(f1, 6, 212, RGBA(255, 190, 90, 255), "WAITING FOR KIRK");
  }

  /* 160-bit matrix of the live record */
  if (trace) pspLogWrite("HUD: frame=%u matrix begin", hud_frame);
  const int gx = 346, gy = 208, cs = 6;
  text(f0, gx, 196, RGBA(120, 255, 160, 255), "160 BITS");
  rect(gx - 2, gy - 2, 20 * cs + 3, 8 * cs + 3, RGBA(10, 30, 16, 220));
  if (have) {
    for (int by = 0; by < 20; ++by)
      for (int bit = 0; bit < 8; ++bit) {
        bool on = (cur.rnd[by] >> (7 - bit)) & 1;
        if (on) rect(gx + by * cs, gy + bit * cs, cs - 1, cs - 1, RGBA(120, 255, 150, 255));
      }
  }

  if (trace) pspLogWrite("HUD: frame=%u matrix done", hud_frame);
  /* latest bubble: seed record and what it decoded to */
  const SpawnInfo &s = lava.last();
  if (s.valid) {
    u32 hot = lava.flash() > 0.01f ? RGBA(255, 255, 255, 255) : RGBA(255, 190, 90, 255);
    hex(s.rnd, 13, hx);
    snprintf(b, sizeof(b), "BUBBLE #%u <- draw %u", (unsigned)s.serial, (unsigned)s.recSeq);
    text(f0, 6, 255, hot, b);
    snprintf(b, sizeof(b), "%s r%.2f T%.2f x%+.2f z%+.2f", kPal[s.pal % 3], s.r, s.T0, s.x, s.z);
    text(f0, 168, 255, RGBA(255, 190, 90, 255), b);
    snprintf(b, sizeof(b), "seed %s", hx);
    text(f0, 168, 263, RGBA(190, 140, 70, 255), b);
  } else {
    text(f0, 6, 255, RGBA(255, 190, 90, 255), "no bubble yet");
  }
  snprintf(b, sizeof(b), "bubbles %u/%d", (unsigned)lava.spawned(), LAVA_MAX_BLOBS);
  text(f0, 346, 262, RGBA(200, 200, 200, 255), b);

  if (trace) pspLogWrite("HUD: frame=%u bubble panel done", hud_frame);
  /* scrolling stream of recent records, top right */
  if (trace) pspLogWrite("HUD: frame=%u recent-record list begin", hud_frame);
  rect(340, 4, 138, 60, RGBA(0, 0, 0, 110));
  text(f0, 344, 6, RGBA(120, 255, 160, 255), "KIRK STREAM");
  for (int i = 0; i < 6; ++i) {
    KirkRecord r;
    if (!kirkFeedRecent(i, &r)) break;
    hex(r.rnd, 6, hx);
    snprintf(b, sizeof(b), "%05u %s", (unsigned)(r.seq % 100000), hx);
    int a = 255 - i * 36;
    text(f0, 344, 16 + i * 8, RGBA(120, 255, 160, a), b);
  }

  if (trace) pspLogWrite("HUD: frame=%u recent-record list done", hud_frame);
  /* lamp-heat bar + on-screen controls (fades out) */
  if (trace) pspLogWrite("HUD: frame=%u controls begin", hud_frame);
  if (h.helpTimer > 0.f) {
    int a = h.helpTimer > 1.f ? 190 : (int)(190 * h.helpTimer);
    rect(0, 0, 330, 44, RGBA(0, 0, 0, a / 2));
    text(f0, 4, 3, RGBA(255, 255, 255, a + 65 > 255 ? 255 : a + 65), "STICK/DPAD orbit  L/R tilt  UP/DN zoom");
    text(f0, 4, 13, RGBA(255, 255, 255, a + 65 > 255 ? 255 : a + 65), "X ceiling  [] floor lamp  /\\ TV  O lava lamp");
    text(f0, 4, 23, RGBA(255, 255, 255, a + 65 > 255 ? 255 : a + 65), "SELECT hud mode   START quit");
  }
  const RoomState &r = *h.room;
  snprintf(b, sizeof(b), "ceil %s  floor %s  tv %s  lava %s %d%%", r.ceiling ? "ON" : "off", r.floorLamp ? "ON" : "off",
           r.tv ? "ON" : "off", r.lava ? "ON" : "off", (int)(lava.heat() * 100));
  text(f0, 4, 34, RGBA(255, 200, 120, 255), b);
  if (trace) pspLogWrite("HUD: frame=%u controls done; 2D mode exit", hud_frame);
  DIAG_MARK(hud_frame, DIAG_STAGE_HUD_2D_MODE, 0);
  M3D_2DMode(0);
  DIAG_MARK(hud_frame, DIAG_STAGE_HUD_COMPLETE, (uint32_t)h.mode);
  if (trace) pspLogWrite("HUD: frame=%u complete mode=FULL", hud_frame);
}
