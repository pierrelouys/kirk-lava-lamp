#ifndef KIRK_TRNG_PSP_LOG_H
#define KIRK_TRNG_PSP_LOG_H

#ifdef __cplusplus
extern "C" {
#endif

/* Opens (truncating) the run log at the given PSP path. */
int pspLogOpen(const char *path);
int pspLogWrite(const char *format, ...);
void pspLogClose(void);

#ifdef __cplusplus
}
#endif

#endif
