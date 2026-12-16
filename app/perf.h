/*
 * Per-frame profiler: CPU cost centers and GPU cost per model.
 *
 * CPU side. Every microsecond of wall time between two reports is charged to exactly one
 * bucket: perfMark(B) charges "time since the previous mark" to B, so the buckets telescope and
 * always add up to `total`.  The printed (rounded) values are distributed with the
 * largest-remainder rule, so the numbers you read also sum to the printed total.
 *   sc_* / hud    CPU time spent *building* the display list.
 *   gpu_wait      sceGuFinish + sceGuSync: CPU idle while the GPU drains the frame's list.
 *   flip          rest of M3D_updateScreen: vblank wait, swap, sceGuStart, clear.
 *   prof          the profiler's own per-frame work (GPU harvest).
 *
 * GPU side. After every draw a GE signal marker (sceGuSignal, no-wait) is put into the display
 * list; its interrupt callback timestamps the moment the GPU reached it.  The gap between two
 * consecutive markers is the GPU time of the draw in between, measured on the real pipelined
 * frame (nothing is drained or serialised).  Gaps add up to `busy` (first marker -> last marker);
 * by-class and top-model lines are rounded to sum to `busy` exactly.  The frame's clear is queued
 * before the first marker, so it is not part of `busy`.
 */
#pragma once
#include <stdint.h>

/* KLL_PERF=0 (build.sh release) compiles the profiler out: every call below becomes a no-op and nothing
 * is measured or logged. Default 1. */
#ifndef KLL_PERF
#define KLL_PERF 1
#endif

/* OSLib entry point inside libM3D.a: sceGuFinish + sceGuSync(0,0). Guarded by osl_isDrawingStarted,
 * so calling it before M3D_updateScreen() (which calls it again) is safe. */
extern "C" void oslEndDrawing(void);

enum PerfBucket {
  PB_OTHER = 0,   /* loop overhead, dt/fps math, anything not named below */
  PB_INPUT,       /* stick / buttons / toggles / relight */
  PB_KIRK,        /* kirkFeedTick() */
  PB_LAVA_SIM,    /* lava.update() */
  PB_GPU_WAIT,    /* oslEndDrawing(): GPU drain of the previous frame's list */
  PB_FLIP,        /* rest of M3D_updateScreen(): vsync + swap + restart + clear */
  PB_PROF,        /* profiler overhead: GPU marker harvest */
  PB_CAMERA,      /* camera set / position / eye */
  PB_SC_LIGHTS,   /* scene: camera matrix + light setup */
  PB_SC_SOLID,    /* scene: the lit solid models */
  PB_SC_EMISSIVE, /* scene: pendant globe, floor lamp shade, window glass, TV screen */
  PB_SC_LAVA,     /* scene: wax blobs + pool dome + lights off */
  PB_SC_TRANS,    /* scene: translucent glow / liquid / bulb / halo / glass */
  PB_HUD,         /* hudDraw() */
  PB_BUTTONS,     /* M3D_ReadButtons() */
  PB_LOG,         /* writing the perf lines (previous report's write cost) */
  PB_COUNT
};

enum PerfCounter {
  PC_MODELS = 0,  /* M3D_ModelRender calls */
  PC_RECTS,       /* 2D rectangles / lines */
  PC_TEXTS,       /* M3D_Print calls */
  PC_COUNT
};

/* GPU attribution: item ids 0..57 are scene model ids; the rest are fixed. */
enum PerfGpuItem {
  PG_LAVA_BLOBS = 57,   /* all wax blobs (3 palette models, variable count) */
  PG_LAVA_DOME  = 58,   /* wax pool dome */
  PG_PRE        = 59,   /* camera matrix + light setup commands */
  PG_HUD        = 60,   /* whole 2D HUD */
  PG_GIRL       = 62,   /* the player character (skinned actor + outline pass) */
  PG_START      = 61,   /* first marker of a frame (not an item) */
  PG_ITEMS      = 64
};
enum PerfGpuClass { PGC_PRE = 0, PGC_SOLID, PGC_EMISSIVE, PGC_LAVA, PGC_TRANS, PGC_HUD, PGC_COUNT };

struct PerfContext {
  int   lights;             /* bit0 ceiling, bit1 floor lamp, bit2 tv, bit3 lava lamp */
  float yaw, pitch, dist;   /* camera orbit */
  float heat;               /* lamp heat 0..1 */
  int   blobs;              /* active wax blobs */
  int   hudMode;
  unsigned vramUsed, vramTotal;   /* raw M3D_GetUsedVRAM / M3D_GetTotalVRAM values */
};

/* Detail timers nested inside the buckets (they overlap the buckets and, for hud_bits, hud_rect). */
enum PerfZoneId { PZ_GIRL_UPD = 0, PZ_GIRL_COLLIDE, PZ_GIRL_DRAW, PZ_LAVA_SPAWN, PZ_LAVA_REPEL, PZ_LAVA_DRAW,
                  PZ_HUD_TEXT, PZ_HUD_RECT, PZ_HUD_BITS, PZ_COUNT };

#if KLL_PERF
#include <pspkernel.h>
void perfZoneAdd(PerfZoneId z, unsigned us);
void perfCpuItem(int item, unsigned us);          /* CPU time to submit one model (ids as PerfGpuItem) */
void perfKirk(unsigned us, int got);              /* one kirk_trng_bulk call, from the feed thread */
void perfThread(SceUID id, const char *name);     /* include a thread in the per-second thread line */
struct PerfZone {
  PerfZoneId z; unsigned long long t;
  PerfZone(PerfZoneId id) : z(id), t(sceKernelGetSystemTimeWide()) {}
  ~PerfZone() { perfZoneAdd(z, (unsigned)(sceKernelGetSystemTimeWide() - t)); }
};
#define PERF_ZONE(id) PerfZone perfZone_##id(id)
void perfInit(void);
/* Charges the time since the previous mark to `b`; returns that time in microseconds. */
uint32_t perfMark(PerfBucket b);
/* Call exactly once per frame, at the very top of the loop. */
void perfFrameTop(void);
void perfCount(PerfCounter c, int n = 1);
void perfContext(const PerfContext &c);

/* GPU markers. perfGpuInit after M3D_Init; perfGpuHarvest right after M3D_updateScreen (previous
 * frame fully finished); perfGpuBegin straight after the harvest (first marker of the new list);
 * perfGpuMark after each draw, naming what was just drawn. */
void perfGpuInit(void);
void perfGpuHarvest(void);
void perfGpuBegin(void);
void perfGpuMark(int item, PerfGpuClass cls);

/* Static per-item info for the one-time model table in the log. */
void perfItemInfo(int item, const char *name, unsigned verts, unsigned tris, int lit /*0 off,1 on,2 varies*/);
void perfLogModelTable(void);
#else
#define PERF_ZONE(id) ((void)0)
static inline void perfKirk(unsigned, int) {}
static inline void perfThread(int, const char *) {}
static inline void perfInit(void) {}
static inline uint32_t perfMark(PerfBucket) { return 0; }
static inline void perfFrameTop(void) {}
static inline void perfCount(PerfCounter, int = 1) {}
static inline void perfContext(const PerfContext &) {}
static inline void perfGpuInit(void) {}
static inline void perfGpuHarvest(void) {}
static inline void perfGpuBegin(void) {}
static inline void perfGpuMark(int, PerfGpuClass) {}
static inline void perfItemInfo(int, const char *, unsigned, unsigned, int) {}
static inline void perfLogModelTable(void) {}
#endif
