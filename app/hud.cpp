#include "hud.h"
#include "kirk_feed.h"
#include "perf.h"
#include <stdio.h>
#include <string.h>
#include <pspkernel.h>
#include <pspgu.h>

static void hex(const uint8_t *p, int n, char *out) {
  static const char *H = "0123456789ABCDEF";
  for (int i = 0; i < n; ++i) { out[2 * i] = H[p[i] >> 4]; out[2 * i + 1] = H[p[i] & 15]; }
  out[2 * n] = 0;
}
/* tiny formatters: snprintf drags in the full printf machinery (and soft float) for what is a few digits */
static char *putS(char *p, const char *s) { while (*s) *p++ = *s++; return p; }
static char *putU(char *p, unsigned v, int minDigits = 1) {
  char t[10]; int n = 0;
  do { t[n++] = (char)('0' + v % 10); v /= 10; } while (v && n < 10);
  while (n < minDigits) t[n++] = '0';
  while (n) *p++ = t[--n];
  return p;
}
static void text(M3D_Texture *f, int x, int y, u32 col, const char *s) {
  PERF_ZONE(PZ_HUD_TEXT);
  perfCount(PC_TEXTS);
  M3D_Print(f, x, y, col, 0, 0, 0, (char *)s);     /* M3D_Print only reads the string */
}
static void rect(int x, int y, int w, int h, u32 c) { PERF_ZONE(PZ_HUD_RECT); perfCount(PC_RECTS); M3D_DrawGradientRect(x, y, w, h, c, c, c, c); }

static const char *kPal[3] = {"ORANGE", "PINK", "AMBER"};

void hudDraw(const HudInfo &h, const Lava &lava, M3D_Texture *f0, M3D_Texture *f1) {
  const KirkStats *st = kirkFeedStats();
  KirkRecord cur; bool have = kirkFeedRecent(0, &cur);
  char b[160], hx[64];

  M3D_2DMode(1);
  if (h.prompt && h.prompt[0]) {              /* context action, centred above the panel */
    int w = (int)strlen(h.prompt) * 16, x = 240 - w / 2;
    rect(x - 10, 160, w + 20, 22, RGBA(0, 0, 0, 150));
    text(f1, x, 163, RGBA(255, 236, 170, 255), h.prompt);
  }
  bool bad = (st->state == KIRK_STATE_FAILED || st->state == KIRK_STATE_IDLE);
  bool soft = (st->state == KIRK_STATE_DEV_SOFT);

  if (h.mode == 2) {                         /* off: just a status dot */
    rect(6, 6, 6, 6, bad ? RGBA(255, 40, 40, 255) : (soft ? RGBA(255, 160, 0, 255) : RGBA(60, 255, 90, 255)));
    M3D_2DMode(0);
    return;
  }

  if (h.mode == 1) {                         /* compact: one strip */
    rect(0, 246, 480, 26, RGBA(0, 0, 0, 170));
    char *p = putS(b, "KIRK ");
    if (have) { hex(cur.rnd, 20, hx); putS(p, hx); } else putS(p, "waiting...");
    text(f0, 6, 250, RGBA(130, 255, 150, 255), b);
    p = putS(b, "draws "); p = putU(p, st->drawn); p = putS(p, "  "); p = putU(p, st->perSec);
    p = putS(p, "/s  bubbles "); p = putU(p, lava.spawned()); p = putS(p, "  "); p = putU(p, (unsigned)(h.fps + 0.5f));
    putS(p, " fps");
    text(f0, 6, 261, RGBA(200, 200, 200, 255), b);
    M3D_2DMode(0);
    return;
  }

  /* ---- full panel ---- */
  perfCount(PC_RECTS, 2);   /* panel gradient + top line */
  M3D_DrawGradientRect(0, 186, 480, 86, RGBA(0, 0, 0, 120), RGBA(0, 0, 0, 120), RGBA(0, 0, 0, 215), RGBA(0, 0, 0, 215));
  M3D_DrawLine(0, 186, RGBA(60, 255, 120, 255), 480, 186, RGBA(255, 150, 40, 255));

  const char *tag = bad ? "KIRK TRNG  *** UNAVAILABLE ***" : (soft ? "SOFTWARE RNG - NOT KIRK (dev build)" : "KIRK HARDWARE TRNG");
  u32 tagc = bad ? RGBA(255, 70, 70, 255) : (soft ? RGBA(255, 160, 0, 255) : RGBA(120, 255, 160, 255));
  text(f0, 6, 190, tagc, tag);
  { char *p = putS(b, "draw #"); p = putU(p, have ? (unsigned)cur.seq : 0u); p = putS(p, "   "); p = putU(p, st->perSec);
    p = putS(p, "/s   "); p = putU(p, st->usPerDraw); p = putS(p, " us   used "); p = putU(p, lava.recordsUsed());
    p = putS(p, "   "); p = putU(p, (unsigned)(h.fps + 0.5f)); putS(p, " fps"); }
  text(f0, 6, 200, RGBA(200, 200, 200, 255), b);

  if (have) {
    hex(cur.rnd, 10, hx);       text(f1, 6, 212, RGBA(150, 255, 170, 255), hx);
    hex(cur.rnd + 10, 10, hx);  text(f1, 6, 228, RGBA(150, 255, 170, 255), hx);
    hex(cur.counter, 8, hx);    putS(putS(b, "CTR "), hx);
    text(f0, 6, 245, RGBA(120, 150, 130, 255), b);
  } else {
    text(f1, 6, 212, RGBA(255, 190, 90, 255), "WAITING FOR KIRK");
  }

  /* 160-bit matrix of the live record */
  const int gx = 346, gy = 208, cs = 6;
  text(f0, gx, 196, RGBA(120, 255, 160, 255), "160 BITS");
  rect(gx - 2, gy - 2, 20 * cs + 3, 8 * cs + 3, RGBA(10, 30, 16, 220));
  if (have) {
    /* all lit cells in ONE GE draw (GU_SPRITES, two corners each) instead of up to 160 separate rectangle submits */
    PERF_ZONE(PZ_HUD_BITS);
    struct CellV { u32 color; s16 x, y, z; };
    CellV *v = (CellV *)sceGuGetMemory(2 * 160 * sizeof(CellV));
    const u32 on = RGBA(120, 255, 150, 255);
    int n = 0;
    for (int by = 0; by < 20; ++by) {
      const unsigned bits = cur.rnd[by];
      for (int bit = 0; bit < 8; ++bit) {
        if (!((bits >> (7 - bit)) & 1)) continue;
        const s16 x0 = (s16)(gx + by * cs), y0 = (s16)(gy + bit * cs);
        v[n].color = on;     v[n].x = x0;                v[n].y = y0;                v[n].z = 0;
        v[n + 1].color = on; v[n + 1].x = (s16)(x0 + cs - 1); v[n + 1].y = (s16)(y0 + cs - 1); v[n + 1].z = 0;
        n += 2;
      }
    }
    if (n) {
      perfCount(PC_RECTS);
      sceGuDisable(GU_TEXTURE_2D);
      sceGuColor(0xFFFFFFFF);
      sceGuDrawArray(GU_SPRITES, GU_COLOR_8888 | GU_VERTEX_16BIT | GU_TRANSFORM_2D, n, 0, v);
      sceKernelDcacheWritebackRange(v, n * sizeof(CellV));
      sceGuEnable(GU_TEXTURE_2D);
    }
  }

  /* latest bubble: seed record and what it decoded to */
  const SpawnInfo &s = lava.last();
  if (s.valid) {
    u32 hot = lava.flash() > 0.01f ? RGBA(255, 255, 255, 255) : RGBA(255, 190, 90, 255);
    hex(s.rnd, 13, hx);
    { char *p = putS(b, "BUBBLE #"); p = putU(p, s.serial); p = putS(p, " <- draw "); putU(p, s.recSeq); }
    text(f0, 6, 255, hot, b);
    snprintf(b, sizeof(b), "%s r%.2f T%.2f x%+.2f z%+.2f", kPal[s.pal % 3], s.r, s.T0, s.x, s.z);
    text(f0, 168, 255, RGBA(255, 190, 90, 255), b);
    putS(putS(b, "seed "), hx);
    text(f0, 168, 263, RGBA(190, 140, 70, 255), b);
  } else {
    text(f0, 6, 255, RGBA(255, 190, 90, 255), "no bubble yet");
  }
  { char *p = putS(b, "bubbles "); p = putU(p, lava.spawned()); p = putS(p, "/"); putU(p, LAVA_MAX_BLOBS); }
  text(f0, 346, 262, RGBA(200, 200, 200, 255), b);

  /* scrolling stream of recent records, top right */
  rect(340, 4, 138, 60, RGBA(0, 0, 0, 110));
  text(f0, 344, 6, RGBA(120, 255, 160, 255), "KIRK STREAM");
  for (int i = 0; i < 6; ++i) {
    KirkRecord r;
    if (!kirkFeedRecent(i, &r)) break;
    hex(r.rnd, 6, hx);
    { char *p = putU(b, (unsigned)(r.seq % 100000), 5); *p++ = ' '; putS(p, hx); }
    int a = 255 - i * 36;
    text(f0, 344, 16 + i * 8, RGBA(120, 255, 160, a), b);
  }

  /* lamp-heat bar + on-screen controls (fades out) */
  if (h.helpTimer > 0.f) {
    int a = h.helpTimer > 1.f ? 190 : (int)(190 * h.helpTimer);
    rect(0, 0, 330, 44, RGBA(0, 0, 0, a / 2));
    text(f0, 4, 3, RGBA(255, 255, 255, a + 65 > 255 ? 255 : a + 65), "STICK walk  DPAD camera  R/L zoom");
    text(f0, 4, 13, RGBA(255, 255, 255, a + 65 > 255 ? 255 : a + 65), "X sit/stand, switch lights up close");
    text(f0, 4, 23, RGBA(255, 255, 255, a + 65 > 255 ? 255 : a + 65), "TRIANGLE first person   SELECT hud mode");
  }
  const RoomState &r = *h.room;
  { char *p = putS(b, "ceil "); p = putS(p, r.ceiling ? "ON" : "off"); p = putS(p, "  floor "); p = putS(p, r.floorLamp ? "ON" : "off");
    p = putS(p, "  tv "); p = putS(p, r.tv ? "ON" : "off"); p = putS(p, "  lava "); p = putS(p, r.lava ? "ON" : "off");
    p = putS(p, " "); p = putU(p, (unsigned)(lava.heat() * 100)); putS(p, "%"); }
  text(f0, 4, 34, RGBA(255, 200, 120, 255), b);
  M3D_2DMode(0);
}
