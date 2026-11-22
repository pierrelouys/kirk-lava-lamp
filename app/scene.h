#pragma once
#include "m3d_include.h"
#include "lava.h"

class Girl;

struct RoomState {
  bool ceiling;     /* pendant light       (PSP light 0) */
  bool floorLamp;   /* tripod floor lamp   (PSP light 1; otherwise dim moonlight) */
  bool tv;          /* CRT television      (PSP light 2) */
  bool lava;        /* lava lamp heater    (PSP light 3) */
};

class Scene {
public:
  /* progress(label, done, total) is called while loading. Returns false and
   * fills err if an asset is missing. */
  bool load(void (*progress)(const char *, int, int), char *err, int errLen);
  M3D_Model *blobModel(int palette) const;
  M3D_Model *dome() const;
  void configureLights(const RoomState &s);
  void render(M3D_Camera *cam, Lava &lava, const RoomState &s, Girl *girl = 0);
  int totalAssets() const;
};
