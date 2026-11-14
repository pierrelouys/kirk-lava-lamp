#include "diag.h"
#include "kirk_feed.h"
#include "lava.h"
#include "psp-log.h"
#include <pspkernel.h>
#ifndef KIRK_LAVA_NO_EXC_HANDLER
#include <pspdebug.h>
#endif
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

volatile const char *g_diagStage = "boot";
volatile int g_diagDetail = 0;
volatile uint32_t g_diagFrame = 0;
DiagConfig g_diagCfg = { 0, LAVA_MAX_BLOBS, false };

static SceUID g_mainThread = -1, g_feedThread = -1, g_watchThread = -1;
static volatile int g_watchStop = 0;

void diagRegisterFeedThread(int thid) { g_feedThread = thid; }

void diagLoadConfig(const char *path) {
  SceUID fd = sceIoOpen(path, PSP_O_RDONLY, 0);
  if (fd < 0) { pspLogWrite("DIAG: no %s (all subsystems on)", path); return; }
  char buf[256]; int n = sceIoRead(fd, buf, sizeof(buf) - 1); sceIoClose(fd);
  if (n <= 0) return;
  buf[n] = 0;
  /* lines:  mask=0x04   blobs=5   font=m3d */
  for (char *line = strtok(buf, "\r\n"); line; line = strtok(NULL, "\r\n")) {
    if (!strncmp(line, "mask=", 5)) g_diagCfg.mask = (int)strtol(line + 5, NULL, 0);
    else if (!strncmp(line, "blobs=", 6)) { int v = atoi(line + 6); if (v >= 1 && v <= LAVA_MAX_BLOBS) g_diagCfg.maxBlobs = v; }
    else if (!strncmp(line, "font=m3d", 8)) g_diagCfg.m3dFont = true;
  }
  pspLogWrite("DIAG: probe.txt -> mask=0x%02X maxBlobs=%d m3dFont=%d", g_diagCfg.mask, g_diagCfg.maxBlobs, g_diagCfg.m3dFont ? 1 : 0);
}

static void logThread(const char *label, SceUID id) {
  if (id < 0) { pspLogWrite("  %s: (none)", label); return; }
  SceKernelThreadInfo ti; memset(&ti, 0, sizeof(ti)); ti.size = sizeof(ti);
  int rc = sceKernelReferThreadStatus(id, &ti);
  if (rc < 0) { pspLogWrite("  %s: ReferThreadStatus=0x%08X", label, (unsigned)rc); return; }
  pspLogWrite("  %s: status=0x%X prio=%d waitType=%d waitId=0x%X entry=%p stackFree=%d runClocks=%u",
              label, ti.status, ti.currentPriority, ti.waitType, (unsigned)ti.waitId, (void *)ti.entry, ti.stackSize ? (int)(ti.stackSize) : 0, (unsigned)ti.runClocks.low);
}

static int watchThread(SceSize, void *) {
  uint32_t last = g_diagFrame; int stale = 0, reports = 0;
  while (!g_watchStop) {
    sceKernelDelayThread(500000);
    uint32_t f = g_diagFrame;
    if (f != last) { last = f; stale = 0; reports = 0; continue; }
    if (++stale >= 3 && (stale % 4) == 3 && reports < 12) {
      ++reports;
      const KirkStats *s = kirkFeedStats();
      pspLogWrite("WATCHDOG: no frame for %.1f s  frame=%u stage=%s detail=%d", stale * 0.5, (unsigned)f, (const char *)g_diagStage, (int)g_diagDetail);
      pspLogWrite("  feed: drawn=%u perSec=%u lastRc=%d state=%d", (unsigned)s->drawn, (unsigned)s->perSec, s->lastRc, (int)s->state);
      logThread("main", g_mainThread); logThread("feed", g_feedThread);
      pspLogWrite("  free mem: %d bytes (largest block %d)", (int)sceKernelTotalFreeMemSize(), (int)sceKernelMaxFreeMemSize());
    }
  }
  return 0;
}

#ifndef KIRK_LAVA_NO_EXC_HANDLER
static void excHandler(PspDebugRegBlock *r) {
  unsigned exc = (r->cause >> 2) & 31;
  pspLogWrite("=================== EXCEPTION ===================");
  pspLogWrite("EXC: code=%u cause=0x%08X status=0x%08X epc=0x%08X badvaddr=0x%08X", exc, (unsigned)r->cause, (unsigned)r->status, (unsigned)r->epc, (unsigned)r->badvaddr);
  pspLogWrite("EXC: ra=0x%08X sp=0x%08X gp=0x%08X", (unsigned)r->r[31], (unsigned)r->r[29], (unsigned)r->r[28]);
  pspLogWrite("EXC: breadcrumb stage=%s detail=%d frame=%u", (const char *)g_diagStage, (int)g_diagDetail, (unsigned)g_diagFrame);
  for (int i = 0; i < 32; i += 4)
    pspLogWrite("EXC: r%02d=%08X r%02d=%08X r%02d=%08X r%02d=%08X", i, (unsigned)r->r[i], i + 1, (unsigned)r->r[i + 1], i + 2, (unsigned)r->r[i + 2], i + 3, (unsigned)r->r[i + 3]);
  const unsigned addrs[2] = { (unsigned)r->epc, (unsigned)r->r[31] };
  for (int k = 0; k < 2; ++k) {
    SceUID mid = sceKernelGetModuleIdByAddress((const void *)(uintptr_t)addrs[k]);
    if (mid >= 0) {
      SceKernelModuleInfo mi; memset(&mi, 0, sizeof(mi)); mi.size = sizeof(mi);
      if (sceKernelQueryModuleInfo(mid, &mi) >= 0)
        pspLogWrite("EXC: %s 0x%08X is in module '%s' text_addr=0x%08X  -> offset 0x%X  (psp-addr2line -e <elf> 0x%X)",
                    k ? "ra " : "epc", addrs[k], mi.name, (unsigned)mi.text_addr, addrs[k] - (unsigned)mi.text_addr, addrs[k] - (unsigned)mi.text_addr);
    } else pspLogWrite("EXC: %s 0x%08X is not inside any module (rc=0x%08X)", k ? "ra " : "epc", addrs[k], (unsigned)mid);
  }
  pspLogWrite("EXC: parking this thread; the watchdog keeps reporting");
  sceKernelSleepThread();
}
#endif

void diagInstall(void) {
  g_mainThread = sceKernelGetThreadId();
#ifndef KIRK_LAVA_NO_EXC_HANDLER
  pspDebugInstallErrorHandler(excHandler);
#else
  pspLogWrite("DIAG: exception handler compiled out (PSPLink will print crash registers itself)");
#endif
  g_watchThread = sceKernelCreateThread("kirk_watchdog", watchThread, 0x10, 0x2000, PSP_THREAD_ATTR_USER, NULL);
  if (g_watchThread >= 0) sceKernelStartThread(g_watchThread, 0, NULL);
  pspLogWrite("DIAG: exception handler + watchdog installed (main thread id 0x%X)", (unsigned)g_mainThread);
}

void diagShutdown(void) {
  g_watchStop = 1;
  if (g_watchThread >= 0) { sceKernelWaitThreadEnd(g_watchThread, NULL); sceKernelDeleteThread(g_watchThread); g_watchThread = -1; }
}
