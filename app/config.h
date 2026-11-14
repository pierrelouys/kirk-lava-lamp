/*
 * Build-time configuration shared by the app sources.
 *
 *   KIRK_PSPLINK_HOST0   app is a PSPLink PRX; files live on host0:/
 *   KIRK_STANDALONE      app is an EBOOT.PBP; the CWD is the EBOOT folder
 *   KIRK_LAVA_DEV_SOFT_RNG  (OFF by default) emulator-only escape hatch: if the KIRK
 *                        kernel helper cannot run, feed the lamp from a software
 *                        PRNG and show a red "SOFTWARE RNG" banner. Never use for
 *                        the real thing: the whole point is true hardware entropy.
 */
#pragma once

#if defined(KIRK_PSPLINK_HOST0)
  #define APP_DIR "host0:/"
#else
  #define APP_DIR "./"
#endif

#define APP_NAME      "kirk-lava-lamp"
#define APP_LOG_PATH  APP_DIR "kirk-lava-lamp.log"
#define ASSET_DIR     APP_DIR "assets/"
#define MODEL_DIR     ASSET_DIR "models/"
#define TEX_DIR       ASSET_DIR "tex/"
