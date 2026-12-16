#include "psp-log.h"

#include <pspiofilemgr.h>
#include <pspkernel.h>
#include <pspintrman.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

static SceUID g_psp_log_fd = -1;

#define RING_BYTES 0x10000u
static char g_ring[RING_BYTES];
static volatile unsigned g_head, g_tail;          /* free-running byte counters */
static SceUID g_thread = -1, g_drainSema = -1;
static unsigned g_lines, g_bytes, g_drop, g_wus, g_wmax;

void pspLogFlush(void) {
  if (g_drainSema < 0 || g_psp_log_fd < 0) return;
  sceKernelWaitSema(g_drainSema, 1, NULL);
  while (g_tail != g_head) {
    unsigned at = g_tail % RING_BYTES, n = g_head - g_tail, us;
    if (n > RING_BYTES - at) n = RING_BYTES - at;
    if (n > 4096) n = 4096;
    unsigned long long t0 = sceKernelGetSystemTimeWide();
    sceIoWrite(g_psp_log_fd, g_ring + at, n);
    us = (unsigned)(sceKernelGetSystemTimeWide() - t0);
    g_wus += us; if (us > g_wmax) g_wmax = us;
    g_tail += n;
  }
  sceKernelSignalSema(g_drainSema, 1);
}

static int writerThread(SceSize args, void *argp) {
  (void)args; (void)argp;
  for (;;) { pspLogFlush(); sceKernelDelayThread(20000); }
  return 0;
}

int pspLogStartAsync(void) {
  if (g_psp_log_fd < 0) return -1;
  g_drainSema = sceKernelCreateSema("log_drain", 0, 1, 1, NULL);
  if (g_drainSema < 0) return g_drainSema;
  int id = sceKernelCreateThread("log_writer", writerThread, 0x28, 0x2000, PSP_THREAD_ATTR_USER, NULL);
  if (id >= 0 && sceKernelStartThread(id, 0, NULL) >= 0) g_thread = id;
  return g_thread;
}

void pspLogStats(unsigned *lines, unsigned *bytes, unsigned *dropped, unsigned *writeUs, unsigned *writeMaxUs) {
  *lines = g_lines; *bytes = g_bytes; *dropped = g_drop; *writeUs = g_wus; *writeMaxUs = g_wmax;
  g_lines = g_bytes = g_drop = g_wus = g_wmax = 0;
}

int pspLogOpen(const char *path) {
  if (g_psp_log_fd >= 0) {
    sceIoClose(g_psp_log_fd);
    g_psp_log_fd = -1;
  }
  if (path == NULL) {
    return -1;
  }

  g_psp_log_fd = sceIoOpen(path,
                           PSP_O_WRONLY | PSP_O_CREAT | PSP_O_TRUNC,
                           0777);
  return g_psp_log_fd;
}

int pspLogWrite(const char *format, ...) {
  char line[1024];
  int prefix;
  int body;
  int length;
  int written;
  va_list args;
  unsigned long long now_us;

  if (g_psp_log_fd < 0 || format == NULL) {
    return -1;
  }

  now_us = sceKernelGetSystemTimeWide();
  prefix = snprintf(line, sizeof(line) - 2, "[%llu us] ", now_us);
  if (prefix < 0 || prefix >= (int)sizeof(line) - 2) {
    return -3;
  }

  va_start(args, format);
  body = vsnprintf(line + prefix, sizeof(line) - (unsigned)prefix - 2, format, args);
  va_end(args);

  if (body < 0) {
    return body;
  }
  if (body > (int)sizeof(line) - prefix - 3) {
    body = (int)sizeof(line) - prefix - 3;
  }

  length = prefix + body;
  line[length++] = '\r';
  line[length++] = '\n';
  if (g_thread >= 0) {          /* never blocks: a full ring drops the line and counts it */
    unsigned intr = sceKernelCpuSuspendIntr();
    if (RING_BYTES - (g_head - g_tail) >= (unsigned)length) {
      for (int i = 0; i < length; ++i) g_ring[(g_head + i) % RING_BYTES] = line[i];
      g_head += length; g_lines++; g_bytes += length;
    } else g_drop++;
    sceKernelCpuResumeIntr(intr);
    return length;
  }
  written = sceIoWrite(g_psp_log_fd, line, length);
  return (written == length) ? written : (written < 0 ? written : -2);
}

void pspLogClose(void) {
  pspLogFlush();
  if (g_thread >= 0) { sceKernelTerminateDeleteThread(g_thread); g_thread = -1; }
  if (g_psp_log_fd >= 0) {
    sceIoClose(g_psp_log_fd);
    g_psp_log_fd = -1;
  }
}
