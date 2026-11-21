/*
 * Build-time configuration shared by the app sources.
 *
 *   KIRK_LAVA_DEV_SOFT_RNG  (OFF by default) emulator-only escape hatch: if the KIRK
 *                        kernel helper cannot run, feed the lamp from a software
 *                        PRNG and show a red "SOFTWARE RNG" banner. Never use for
 *                        the real thing: the whole point is true hardware entropy.
 *
 * All files (assets/, kcall.prx, the run log) live next to the EBOOT/PRX; see app-path.h.
 */
#pragma once

#define APP_NAME      "kirk-lava-lamp"
