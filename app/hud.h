#pragma once
#include "m3d_include.h"
#include "lava.h"
#include "scene.h"

struct HudInfo {
  int mode;               /* 0 full, 1 compact, 2 off */
  float fps;
  float helpTimer;        /* seconds of control help left */
  const RoomState *room;
  const char *prompt;     /* action offered right now ("X  sit down"), or 0 */
};

void hudDraw(const HudInfo &h, const Lava &lava, M3D_Texture *font0, M3D_Texture *font1);
