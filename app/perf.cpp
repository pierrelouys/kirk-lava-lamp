#include "perf.h"
#include "psp-log.h"
#include <pspkernel.h>
#include <pspgu.h>
#include <pspdisplay.h>
#include <psppower.h>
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

/* ---- detail ---- */
#define HITCH_US 42000u        /* the lamp runs at 30 fps (33.4 ms); above this a vblank was missed */
#define HITCH_PER_WINDOW 6
static const char *kZone[PZ_COUNT] = { "girl_upd", "girl_collide", "girl_draw", "lava_spawn", "lava_repel", "lava_draw",
                                       "hud_text", "hud_rect", "hud_bits" };
static unsigned g_zUs[PZ_COUNT], g_zN[PZ_COUNT], g_zMax[PZ_COUNT], g_mUs[PG_ITEMS];
static volatile unsigned g_kCalls, g_kDraws, g_kUs, g_kMax, g_kFail;
static unsigned long long g_acc0[PB_COUNT];
static unsigned g_vb[4], g_lastVb, g_hitches;
static volatile unsigned g_serial;
static volatile int g_lastMark;
#define MAX_THREADS 6
static struct { SceUID id; const char *name; unsigned long long clk; unsigned ip, tp; } g_th[MAX_THREADS];
static int g_nth;
static unsigned long long g_idle0; static unsigned g_switch0;

void perfZoneAdd(PerfZoneId z, unsigned us) { g_zUs[z] += us; g_zN[z]++; if (us > g_zMax[z]) g_zMax[z] = us; }
void perfCpuItem(int item, unsigned us) { if (item >= 0 && item < PG_ITEMS) g_mUs[item] += us; }
void perfKirk(unsigned us, int got) {
  g_kCalls++; g_kUs += us; if (us > g_kMax) g_kMax = us;
  if (got > 0) g_kDraws += got; else g_kFail++;
}
static unsigned long long clk64(const SceKernelSysClock &c) { return ((unsigned long long)c.hi << 32) | c.low; }
void perfThread(SceUID id, const char *name) {
  if (id >= 0 && g_nth < MAX_THREADS) { g_th[g_nth].id = id; g_th[g_nth].name = name; g_nth++; }
}

/* Logs where the main thread was if frames stop arriving. Flushes itself: a spinning main thread starves the writer. */
static int watchdog(SceSize, void *) {
  unsigned last = 0; int same = 0;
  for (;;) {
    sceKernelDelayThread(1000000);
    if (g_serial && g_serial == last) {
      if (++same == 4) { pspLogWrite("[KLL-WD] no new frame for %ds: frame=%u last finished bucket=%s", same, last, kName[g_lastMark]); pspLogFlush(); }
    } else same = 0;
    last = g_serial;
  }
  return 0;
}

/* Threads, KIRK, zones, CPU submit per model, vblanks, memory and logger cost for the window just ended. */
static void reportDetail(unsigned long long winUs, unsigned frames) {
  char l[900]; int n;
  const double f = 1000.0 * frames;

  n = snprintf(l, sizeof(l), "[KLL-DIAG] zones ms/frame(calls/frame,max_us):");
  for (int i = 0; i < PZ_COUNT; ++i)
    n += snprintf(l + n, sizeof(l) - n, " %s=%.2f(%.1f,%u)", kZone[i], g_zUs[i] / f, (double)g_zN[i] / frames, g_zMax[i]);
  pspLogWrite("%s", l);

  n = snprintf(l, sizeof(l), "[KLL-DIAG] cpu submit top ms/frame:");
  for (int k = 0; k < 10; ++k) {
    int best = -1;
    for (int i = 0; i < PG_ITEMS; ++i) if (g_mUs[i] && (best < 0 || g_mUs[i] > g_mUs[best])) best = i;
    if (best < 0) break;
    n += snprintf(l + n, sizeof(l) - n, " %s=%.2f", g_iname[best] ? g_iname[best] : "?", g_mUs[best] / f);
    g_mUs[best] = 0;
  }
  pspLogWrite("%s", l);

  SceKernelSystemStatus ss; memset(&ss, 0, sizeof(ss)); ss.size = sizeof(ss);
  n = snprintf(l, sizeof(l), "[KLL-DIAG] threads %%cpu(intr/thread preempts):");
  for (int i = 0; i < g_nth; ++i) {
    SceKernelThreadRunStatus rs; memset(&rs, 0, sizeof(rs)); rs.size = sizeof(rs);
    if (sceKernelReferThreadRunStatus(g_th[i].id, &rs) < 0) continue;
    unsigned long long c = clk64(rs.runClocks);
    n += snprintf(l + n, sizeof(l) - n, " %s=%.1f(%u/%u)", g_th[i].name, (c - g_th[i].clk) * 100.0 / winUs,
                  (unsigned)(rs.intrPreemptCount - g_th[i].ip), (unsigned)(rs.threadPreemptCount - g_th[i].tp));
    g_th[i].clk = c; g_th[i].ip = rs.intrPreemptCount; g_th[i].tp = rs.threadPreemptCount;
  }
  if (sceKernelReferSystemStatus(&ss) >= 0) {
    unsigned long long idle = clk64(ss.idleClocks);
    n += snprintf(l + n, sizeof(l) - n, " | idle=%.1f switches=%u", (idle - g_idle0) * 100.0 / winUs, (unsigned)(ss.threadSwitchCount - g_switch0));
    g_idle0 = idle; g_switch0 = ss.threadSwitchCount;
  }
  pspLogWrite("%s (first window counts since boot)", l);

  unsigned kc = g_kCalls;
  pspLogWrite("[KLL-DIAG] kirk: calls=%u draws=%u fail=%u wall_ms=%.2f avg_us=%u max_us=%u (wall time includes preemption)",
              kc, g_kDraws, g_kFail, g_kUs / 1000.0, kc ? g_kUs / kc : 0, g_kMax);

  unsigned ll, lb, ld, lu, lm;
  pspLogStats(&ll, &lb, &ld, &lu, &lm);
  pspLogWrite("[KLL-DIAG] sys: vblanks/frame 1:%u 2:%u 3:%u 4+:%u hitches=%u | cpu=%dMHz bus=%dMHz free=%u maxblock=%u | log lines=%u bytes=%u dropped=%u write_ms=%.1f max_us=%u",
              g_vb[0], g_vb[1], g_vb[2], g_vb[3], g_hitches, scePowerGetCpuClockFrequencyInt(), scePowerGetBusClockFrequencyInt(),
              (unsigned)sceKernelTotalFreeMemSize(), (unsigned)sceKernelMaxFreeMemSize(), ll, lb, ld, lu / 1000.0, lm);

  memset(g_zUs, 0, sizeof(g_zUs)); memset(g_zN, 0, sizeof(g_zN)); memset(g_zMax, 0, sizeof(g_zMax));
  memset(g_mUs, 0, sizeof(g_mUs)); memset(g_vb, 0, sizeof(g_vb)); memset(g_acc0, 0, sizeof(g_acc0));
  g_kCalls = g_kDraws = g_kUs = g_kMax = g_kFail = 0; g_hitches = 0;
}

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
  perfThread(sceKernelGetThreadId(), "main");
  int wd = sceKernelCreateThread("kll_wd", watchdog, 0x10, 0x2000, PSP_THREAD_ATTR_USER, NULL);
  if (wd >= 0) sceKernelStartThread(wd, 0, NULL);
  pspLogWrite("[KLL-DIAG] perf: one cpu line + gpu lines per second; every group of numbers adds up to its total");
}

void perfContext(const PerfContext &c) { g_ctx = c; }

uint32_t perfMark(PerfBucket b) {
  if (!g_started) return 0;
  unsigned long long t = nowUs();
  uint32_t d = (uint32_t)(t - g_last);
  g_acc[b] += d;
  g_last = t;
  g_lastMark = b;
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

  unsigned winFrames = frames;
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
  reportDetail(totalUs, winFrames);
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
  g_serial++;
  unsigned vc = sceDisplayGetVcount(), dv = vc - g_lastVb; g_lastVb = vc;
  g_vb[dv <= 1 ? 0 : (dv >= 4 ? 3 : dv - 1)]++;
  if (period > HITCH_US && g_hitches++ < HITCH_PER_WINDOW) {
    char l[600]; int n = snprintf(l, sizeof(l), "[KLL-HITCH] frame=%u %.2f ms vblanks=%u blobs=%d hud=%d:", g_serial, period / 1000.0, dv, g_ctx.blobs, g_ctx.hudMode);
    for (int i = 0; i < PB_COUNT; ++i) n += snprintf(l + n, sizeof(l) - n, " %s=%.2f", kName[i], (g_acc[i] - g_acc0[i]) / 1000.0);
    pspLogWrite("%s", l);
  }
  memcpy(g_acc0, g_acc, sizeof(g_acc0));
  if (t - g_winStart >= PERF_WINDOW_US) report(t);
}

#endif /* KLL_PERF */
