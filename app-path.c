#include "app-path.h"

#include <string.h>

static char g_app_dir[256] = "./";

void appPathInit(int argc, char **argv) {
  char tmp[sizeof(g_app_dir)];
  char *cut;

  if (argc < 1 || argv == NULL || argv[0] == NULL) {
    return;
  }
  strncpy(tmp, argv[0], sizeof(tmp) - 1);
  tmp[sizeof(tmp) - 1] = '\0';

  cut = strrchr(tmp, '/');
  if (cut == NULL) {
    cut = strrchr(tmp, ':');        /* "ms0:EBOOT.PBP" style */
  }
  if (cut == NULL) {
    return;                          /* keep "./" */
  }
  cut[1] = '\0';
  strcpy(g_app_dir, tmp);
}

const char *appDir(void) {
  return g_app_dir;
}
