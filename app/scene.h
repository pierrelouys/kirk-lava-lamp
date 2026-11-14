#pragma once
#include "m3d_include.h"
#include "lava.h"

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
  M3D_Texture *waxTexture(int i) const;
  M3D_Model *sphere() const;
  M3D_Model *dome() const;
  void configureLights(const RoomState &s);
  /* eye/tgt: camera position and look-at point (for view culling) */
  void render(M3D_Camera *cam, Lava &lava, const RoomState &s, const float eye[3], const float tgt[3]);
  /* statistics of the last rendered frame */
  int statDrawn() const; int statCulled() const; int statTris() const; int statLights() const;
  int totalAssets() const;
};
