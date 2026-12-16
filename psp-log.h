#ifndef KIRK_TRNG_PSP_LOG_H
#define KIRK_TRNG_PSP_LOG_H

#ifdef __cplusplus
extern "C" {
#endif

/* Opens (truncating) the run log at the given PSP path. */
int pspLogOpen(const char *path);
int pspLogWrite(const char *format, ...);
void pspLogClose(void);
/* After this, pspLogWrite only copies into a RAM ring; a writer thread does the Memory Stick I/O. */
int pspLogStartAsync(void);   /* returns the writer thread id */
void pspLogFlush(void);
/* Totals since the last call; the call resets them. */
void pspLogStats(unsigned *lines, unsigned *bytes, unsigned *dropped, unsigned *writeUs, unsigned *writeMaxUs);

#ifdef __cplusplus
}
#endif

#endif
