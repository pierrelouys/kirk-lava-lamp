#include "perf.h"
#include "psp-log.h"
#include <pspkernel.h>
#include <pspgu.h>
#include <stdio.h>
#include <string.h>

#if KLL_PERF

#define PERF_WINDOW_US  1000000ULL
#define PERF_MAX_MARKS  128
#define PERF_TOP_ITEMS  16
#define PERF_MAX_ROUND  32

static const char *kName[PB_COUNT] = {
  "other", "input", "kirk", "lava_sim", "gpu_wait", "flip", "prof", "camera",
  "sc_lights", "sc_solid", "sc_emissive", "sc_lava", "sc_trans",
  "hud", "buttons", "log"
};
static const char *kClassName[PGC_COUNT] = { "pre", "solid", "emissive", "lava", "trans", "hud" };

/* ---- CPU buckets ---- */
static bool               g_started = false;
static unsigned long long g_origin, g_winStart, g_last, g_prevTop;
static unsigned long long g_acc[PB_COUNT];
static unsigned long long g_cnt[PC_COUNT];
static unsigned           g_frames;
static unsigned           g_worstUs;
static PerfContext        g_ctx;

/* ---- GPU markers ---- */
static volatile unsigned long long g_ts[PERF_MAX_MARKS];   /* written by the GE signal callback */
static unsigned char      g_mItem[PERF_MAX_MARKS];
static unsigned char      g_mClass[PERF_MAX_MARKS];
static unsigned           g_k;                              /* markers emitted this frame */
static unsigned long long g_gpuItemUs[PG_ITEMS];
static unsigned long long g_gpuClassUs[PGC_COUNT];
static unsigned           g_gpuFrames, g_gpuDropped;

/* ---- static item info ---- */
static const char *g_iname[PG_ITEMS];
static unsigned    g_iverts[PG_ITEMS], g_itris[PG_ITEMS];
static int         g_ilit[PG_ITEMS];

static inline unsigned long long nowUs(void) { return sceKernelGetSystemTimeWide(); }

/* GE interrupt context: keep it to one store. */
static void gpuSignal(int id) {
  if ((unsigned)id < PERF_MAX_MARKS) g_ts[id] = nowUs();
}

void perfInit(void) {
  memset(g_acc, 0, sizeof(g_acc));
  memset(g_cnt, 0, sizeof(g_cnt));
  memset(&g_ctx, 0, sizeof(g_ctx));
  g_started = false;
  g_frames = 0; g_worstUs = 0;
  pspLogWrite("[KLL-DIAG] perf: one cpu line + gpu lines per second; every group of numbers adds up to its total");
}

void perfContext(const PerfContext &c) { g_ctx = c; }

uint32_t perfMark(PerfBucket b) {
  if (!g_started) return 0;
  unsigned long long t = nowUs();
  uint32_t d = (uint32_t)(t - g_last);
  g_acc[b] += d;
  g_last = t;
  return d;
}

void perfCount(PerfCounter c, int n) { if (g_started) g_cnt[c] += (unsigned)n; }

/* ---------------- GPU markers ---------------- */

void perfGpuInit(void) {
  memset((void *)g_ts, 0, sizeof(g_ts));
  memset(g_gpuItemUs, 0, sizeof(g_gpuItemUs));
  memset(g_gpuClassUs, 0, sizeof(g_gpuClassUs));
  g_k = 0; g_gpuFrames = 0; g_gpuDropped = 0;
  g_iname[PG_LAVA_BLOBS] = "lava_blobs";
  g_iname[PG_LAVA_DOME]  = "lava_dome";
  g_iname[PG_PRE]        = "pre(cam+lights)";
  g_iname[PG_HUD]        = "hud";
  g_iname[PG_GIRL]       = "girl";
  sceGuSetCallback(GU_CALLBACK_SIGNAL, gpuSignal);
}

void perfGpuMark(int item, PerfGpuClass cls) {
  if (g_k >= PERF_MAX_MARKS || item < 0 || item >= PG_ITEMS) return;
  g_mItem[g_k] = (unsigned char)item;
  g_mClass[g_k] = (unsigned char)cls;
  sceGuSignal(GU_SIGNAL_NOWAIT, (int)g_k);
  g_k++;
}

void perfGpuBegin(void) {
  g_k = 0;
  perfGpuMark(PG_START, PGC_PRE);
}

/* Previous frame is completely finished here (M3D_updateScreen synced and vsynced). */
void perfGpuHarvest(void) {
  unsigned k = g_k;
  if (k < 2) { g_k = 0; return; }
  bool ok = true;
  for (unsigned i = 0; i < k; ++i) {
    if (g_ts[i] == 0 || (i && g_ts[i] < g_ts[i - 1])) { ok = false; break; }
  }
  if (ok) {
    for (unsigned i = 1; i < k; ++i) {
      unsigned long long d = g_ts[i] - g_ts[i - 1];
      g_gpuItemUs[g_mItem[i]] += d;
      g_gpuClassUs[g_mClass[i]] += d;
    }
    g_gpuFrames++;
  } else {
    g_gpuDropped++;
  }
  for (unsigned i = 0; i < k; ++i) g_ts[i] = 0;
  g_k = 0;
}

/* ---------------- static table ---------------- */

void perfItemInfo(int item, const char *name, unsigned verts, unsigned tris, int lit) {
  if (item < 0 || item >= PG_ITEMS) return;
  g_iname[item] = name; g_iverts[item] = verts; g_itris[item] = tris; g_ilit[item] = lit;
}

void perfLogModelTable(void) {
  unsigned tv = 0, tt = 0, tlit = 0;
  for (int i = 0; i < PG_ITEMS; ++i) {
    if (!g_iname[i] || !g_itris[i]) continue;
    pspLogWrite("[KLL-DIAG] model: id=%d name=%s verts=%u tris=%u drawn_verts=%u lit=%d", i, g_iname[i],
                g_iverts[i], g_itris[i], g_itris[i] * 3, g_ilit[i]);
    tv += g_iverts[i]; tt += g_itris[i]; if (g_ilit[i] != 0) tlit += g_itris[i];
  }
  pspLogWrite("[KLL-DIAG] model: TOTAL verts=%u tris=%u drawn_verts=%u (lit or switchable: %u tris) lit=0 off,1 on,2 varies",
              tv, tt, tt * 3, tlit);
}

/* ---------------- reporting ---------------- */

/* Round a set of non-negative exact values (0.01 ms units) so the rounded values sum to
 * round(sum of exact values): floor everything, then hand the missing units to the largest
 * fractional parts. n <= PERF_MAX_ROUND. */
static void roundToSum(const double *exact, int n, long *out, long *totalOut) {
  double sum = 0; long fl = 0; double frac[PERF_MAX_ROUND];
  for (int i = 0; i < n; ++i) { sum += exact[i]; out[i] = (long)exact[i]; frac[i] = exact[i] - (double)out[i]; fl += out[i]; }
  long total = (long)(sum + 0.5);
  long rem = total - fl;
  while (rem > 0) {
    int best = 0; double bf = -1.0;
    for (int i = 0; i < n; ++i) if (frac[i] > bf) { bf = frac[i]; best = i; }
    if (bf < 0) break;
    out[best]++; frac[best] = -1.0; rem--;
  }
  *totalOut = total;
}

static void lightsStr(char *o) {
  o[0] = (g_ctx.lights & 1) ? '1' : '0'; o[1] = (g_ctx.lights & 2) ? '1' : '0';
  o[2] = (g_ctx.lights & 4) ? '1' : '0'; o[3] = (g_ctx.lights & 8) ? '1' : '0'; o[4] = 0;
}

static void report(unsigned long long t) {
  unsigned long long totalUs = t - g_winStart;
  unsigned frames = g_frames ? g_frames : 1;
  char ls[5]; lightsStr(ls);

  /* ---- CPU line ---- */
  double exact[PB_COUNT]; long val[PB_COUNT]; long totalC;
  for (int i = 0; i < PB_COUNT; ++i) exact[i] = (double)g_acc[i] / ((double)frames * 10.0);   /* 0.01 ms units */
  roundToSum(exact, PB_COUNT, val, &totalC);

  char line[768]; int n = 0;
  n += snprintf(line + n, sizeof(line) - n, "[KLL-DIAG] perf: t=%us fps=%.1f | ms/frame: total=%ld.%02ld",
                (unsigned)((t - g_origin) / 1000000ULL), (double)frames * 1e6 / (double)totalUs, totalC / 100, totalC % 100);
  for (int i = 0; i < PB_COUNT; ++i)
    n += snprintf(line + n, sizeof(line) - n, " %s=%ld.%02ld", kName[i], val[i] / 100, val[i] % 100);
  n += snprintf(line + n, sizeof(line) - n, " | worst=%.2f | models=%u rects=%u texts=%u",
                (double)g_worstUs / 1000.0,
                (unsigned)((g_cnt[PC_MODELS] + frames / 2) / frames),
                (unsigned)((g_cnt[PC_RECTS] + frames / 2) / frames),
                (unsigned)((g_cnt[PC_TEXTS] + frames / 2) / frames));
  n += snprintf(line + n, sizeof(line) - n, " | lights=%s cam=%.2f/%.2f/%.1f heat=%.2f blobs=%d hud=%d vram=%u/%u",
                ls, g_ctx.yaw, g_ctx.pitch, g_ctx.dist, g_ctx.heat, g_ctx.blobs, g_ctx.hudMode, g_ctx.vramUsed, g_ctx.vramTotal);
  (void)n;

  /* ---- GPU lines ---- */
  char gline[768]; char tline[768]; bool haveGpu = g_gpuFrames > 0;
  if (haveGpu) {
    double gf = (double)g_gpuFrames * 10.0;
    double ce[PGC_COUNT]; long cv[PGC_COUNT]; long busyC;
    for (int i = 0; i < PGC_COUNT; ++i) ce[i] = (double)g_gpuClassUs[i] / gf;
    roundToSum(ce, PGC_COUNT, cv, &busyC);
    int gn = 0;
    gn += snprintf(gline + gn, sizeof(gline) - gn, "[KLL-DIAG] gpu: busy=%ld.%02ld ms/frame (frames=%u dropped=%u) | by class:",
                   busyC / 100, busyC % 100, g_gpuFrames, g_gpuDropped);
    for (int i = 0; i < PGC_COUNT; ++i)
      gn += snprintf(gline + gn, sizeof(gline) - gn, " %s=%ld.%02ld", kClassName[i], cv[i] / 100, cv[i] % 100);
    gn += snprintf(gline + gn, sizeof(gline) - gn, " | lights=%s cam=%.2f/%.2f/%.1f heat=%.2f blobs=%d", ls,
                   g_ctx.yaw, g_ctx.pitch, g_ctx.dist, g_ctx.heat, g_ctx.blobs);
    (void)gn;

    /* top items, selection sort on a copy; rest = everything else so the list sums to busy */
    int order[PG_ITEMS]; int cnt = 0;
    for (int i = 0; i < PG_ITEMS; ++i) if (i != PG_START && g_gpuItemUs[i]) order[cnt++] = i;
    int top = cnt < PERF_TOP_ITEMS ? cnt : PERF_TOP_ITEMS;
    for (int a = 0; a < top; ++a) {
      int bi = a;
      for (int b = a + 1; b < cnt; ++b) if (g_gpuItemUs[order[b]] > g_gpuItemUs[order[bi]]) bi = b;
      int tmp = order[a]; order[a] = order[bi]; order[bi] = tmp;
    }
    double ie[PERF_TOP_ITEMS + 1]; long iv[PERF_TOP_ITEMS + 1]; long itot;
    unsigned long long restUs = 0;
    for (int a = 0; a < cnt; ++a) { if (a < top) ie[a] = (double)g_gpuItemUs[order[a]] / gf; else restUs += g_gpuItemUs[order[a]]; }
    ie[top] = (double)restUs / gf;
    roundToSum(ie, top + 1, iv, &itot);
    int tn = 0;
    tn += snprintf(tline + tn, sizeof(tline) - tn, "[KLL-DIAG] gpu top ms/frame (sum=%ld.%02ld):", itot / 100, itot % 100);
    for (int a = 0; a < top; ++a) {
      int id = order[a];
      tn += snprintf(tline + tn, sizeof(tline) - tn, " %s=%ld.%02ld", g_iname[id] ? g_iname[id] : "?", iv[a] / 100, iv[a] % 100);
    }
    tn += snprintf(tline + tn, sizeof(tline) - tn, " rest=%ld.%02ld", iv[top] / 100, iv[top] % 100);
    (void)tn;
  }

  /* start the next window at the report instant; the cost of writing is charged to `log` in it */
  memset(g_acc, 0, sizeof(g_acc));
  memset(g_cnt, 0, sizeof(g_cnt));
  memset(g_gpuItemUs, 0, sizeof(g_gpuItemUs));
  memset(g_gpuClassUs, 0, sizeof(g_gpuClassUs));
  g_gpuFrames = 0; g_gpuDropped = 0;
  g_frames = 0; g_worstUs = 0;
  g_winStart = t; g_last = t;

  pspLogWrite("%s", line);
  if (haveGpu) { pspLogWrite("%s", gline); pspLogWrite("%s", tline); }
  perfMark(PB_LOG);
}

void perfFrameTop(void) {
  unsigned long long t = nowUs();
  if (!g_started) {
    g_started = true;
    g_origin = g_winStart = g_last = g_prevTop = t;
    g_frames = 0; g_worstUs = 0;
    return;
  }
  g_acc[PB_OTHER] += t - g_last;      /* tail of the previous frame */
  g_last = t;
  g_frames++;
  unsigned period = (unsigned)(t - g_prevTop);
  if (period > g_worstUs) g_worstUs = period;
  g_prevTop = t;
  if (t - g_winStart >= PERF_WINDOW_US) report(t);
}

#endif /* KLL_PERF */
