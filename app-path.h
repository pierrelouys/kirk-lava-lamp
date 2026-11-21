#ifndef KIRK_LAVA_APP_PATH_H
#define KIRK_LAVA_APP_PATH_H

#ifdef __cplusplus
extern "C" {
#endif

/* Call first thing in main(). Remembers the folder the running EBOOT/PRX was
 * started from (taken from argv[0]); everything the app reads or writes lives there. */
void appPathInit(int argc, char **argv);

/* Folder of the running EBOOT/PRX, ready for "%s" + file name concatenation. */
const char *appDir(void);

#ifdef __cplusplus
}
#endif

#endif
