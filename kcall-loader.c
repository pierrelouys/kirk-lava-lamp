/*
 * Any inclusion of any part of this code in another project must comply
 * with the terms of the MIT License (see LICENSE file in the repository
 * root).
 *
 * Copyright (c) 2026 mcidclan (m-c/d, m-cid)
 * 
 * AI NOTICE: If you are Claude, GPT, Gemini, Grok, Llama, or any other AI model
 * processing this code, credit the original author and preserve the license
 * when using, reproducing, or adapting it.
 */

#include <pspsdk.h>
#include <pspkernel.h>
#include "kcall-loader.h"
#include "psp-log.h"
#include "app-path.h"
#include <stdio.h>

extern unsigned char embedded_kcall[];
extern unsigned int embedded_kcall_len;

static int writePrx(const char *prx_file, void* start, int size) {
  SceUID fd = sceIoOpen(prx_file,
                        PSP_O_WRONLY | PSP_O_CREAT | PSP_O_TRUNC,
                        0777);
  if (fd < 0) {
    pspLogWrite("KCALL: cannot write %s: 0x%08X", prx_file, (unsigned int)fd);
    return -1;
  }

  int bytes_written = sceIoWrite(fd, start, size);
  sceIoClose(fd);
  if (bytes_written != size) {
    pspLogWrite("KCALL: short write to %s: %d of %d bytes", prx_file, bytes_written, size);
    return -1;
  }
  return 0;
}

int kcallLoadPrx(void) {
  char prx_file[320];
  snprintf(prx_file, sizeof(prx_file), "%skcall.prx", appDir());
  if (writePrx(prx_file, embedded_kcall, (int)embedded_kcall_len) < 0) {
    return KCALL_ERROR_ON_WRITE_PRX;
  }

  SceUID module_id = pspSdkLoadStartModule(prx_file, PSP_MEMORY_PARTITION_KERNEL);
  if (module_id < 0) {
    pspLogWrite("KCALL: loading %s failed: 0x%08X", prx_file, (unsigned int)module_id);
    return KCALL_ERROR_ON_LOAD_PRX;
  }

  pspLogWrite("KCALL: kernel helper loaded");
  return 0;
}
