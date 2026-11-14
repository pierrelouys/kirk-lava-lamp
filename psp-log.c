#include "psp-log.h"

#include <pspiofilemgr.h>
#include <pspkernel.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

static SceUID g_psp_log_fd = -1;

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

int pspLogOpenAppend(const char *path) {
  if (g_psp_log_fd >= 0) {
    sceIoClose(g_psp_log_fd);
    g_psp_log_fd = -1;
  }
  if (path == NULL) {
    return -1;
  }

  g_psp_log_fd = sceIoOpen(path,
                           PSP_O_WRONLY | PSP_O_CREAT | PSP_O_APPEND,
                           0777);
  if (g_psp_log_fd < 0) {
    /* Append unsupported on this device: fall back to truncating. */
    return pspLogOpen(path);
  }
  return g_psp_log_fd;
}

int pspLogWrite(const char *format, ...) {
  char line[768];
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
  written = sceIoWrite(g_psp_log_fd, line, length);
  return (written == length) ? written : (written < 0 ? written : -2);
}

void pspLogClose(void) {
  if (g_psp_log_fd >= 0) {
    sceIoClose(g_psp_log_fd);
    g_psp_log_fd = -1;
  }
}

int pspLogIsOpen(void) {
  return g_psp_log_fd >= 0;
}
