/*
 * Diagnostics: breadcrumbs, exception handler, hang watchdog and run-time probe switches.
 *
 *  - DIAG_STAGE("name") / diagDetail(n): breadcrumbs that say what the main thread was doing last.
 *  - Exception handler: logs EPC/RA/SP/cause/bad address, all registers, the module load address
 *    (so that  psp-addr2line -e build-psplink/kirk-lava-lamp  can map EPC - text_addr) and the breadcrumb.
 *  - Watchdog thread: if the main loop stops producing frames for ~1.5 s it logs the breadcrumb,
 *    the state of the main/feed threads and the KIRK feed counters, then repeats every 2 s.
 *  - probe.txt (next to the app, host0:/probe.txt under PSPLink) switches subsystems off at run time
 *    so a crash can be bisected without rebuilding.
 */
#pragma once
#include <stdint.h>

#define DIAG_NOFEED        0x01   /* do not start the KIRK worker thread (lava gets no entropy) */
#define DIAG_NOBLOBS       0x02   /* skip wax blobs/pool entirely (update + render) */
#define DIAG_NOTRANSLUCENT 0x04   /* skip glass/liquid/halo/glow layers */
#define DIAG_NOLIGHTS      0x08   /* render the room without any lights */
#define DIAG_NOHUD         0x10   /* skip the HUD */
#define DIAG_NOENV         0x20   /* skip environment-mapped (shiny) models */
#define DIAG_NOTVANIM      0x40   /* skip the animated TV screen */
#define DIAG_NOCULL        0x80   /* disable per-model view culling / light selection */

struct DiagConfig {
  int mask;          /* DIAG_* bits */
  int maxBlobs;      /* 1..LAVA_MAX_BLOBS, cap on simultaneously active wax blobs */
  bool m3dFont;      /* force the M3D bitmap font instead of sceFont */
};

extern volatile const char *g_diagStage;
extern volatile int g_diagDetail;
extern volatile uint32_t g_diagFrame;
extern DiagConfig g_diagCfg;

#define DIAG_STAGE(s) (g_diagStage = (s))
static inline void diagDetail(int d) { g_diagDetail = d; }
static inline void diagFrame(void) { g_diagFrame++; }
static inline bool diagOn(int bit) { return (g_diagCfg.mask & bit) != 0; }

void diagLoadConfig(const char *path);
void diagInstall(void);          /* exception handler + watchdog; call right after the log is open */
void diagRegisterFeedThread(int thid);
void diagShutdown(void);
