/*
 * Things the girl can switch on and off by standing close to them (Cross).
 * Each spot is a point on the floor plan plus a reach: she is offered the action only when she is within `reach`
 * of that point. The points sit at the front of the object, where she can actually stand (see kGirlBoxes in
 * girl_layout.h: collision keeps her ~0.46 away from the furniture).
 */
#pragma once
#include "scene.h"
#include "assets_manifest.h"
#include <math.h>

enum Action { ACT_TV = 0, ACT_LAVA, ACT_FLOOR, ACT_CEIL, ACT_COUNT };

struct ActionSpot { float x, z, reach; };
static const ActionSpot kActionSpots[ACT_COUNT] = {
  { 5.24f, -1.5f, 1.35f },                   /* TV: front face of the cabinet */
  { LAMP_X, LAMP_Z, 1.50f },                 /* lava lamp: she stands at the front of the credenza */
  { FLOORLAMP_X, FLOORLAMP_Z, 1.50f },       /* tripod floor lamp */
  { SWITCH_X, SWITCH_Z, 1.30f },             /* wall switch of the pendant (main room light), front wall opposite the lamp */
};

/* nearest action within reach of (gx, gz), or -1 */
static inline int interactNearest(float gx, float gz) {
  int best = -1; float bd = 1e9f;
  for (int i = 0; i < ACT_COUNT; ++i) {
    float dx = gx - kActionSpots[i].x, dz = gz - kActionSpots[i].z, d = sqrtf(dx * dx + dz * dz);
    if (d < kActionSpots[i].reach && d < bd) { bd = d; best = i; }
  }
  return best;
}

static inline bool *interactFlag(RoomState &r, int act) {
  switch (act) {
  case ACT_TV:    return &r.tv;
  case ACT_LAVA:  return &r.lava;
  case ACT_FLOOR: return &r.floorLamp;
  default:        return &r.ceiling;
  }
}

static inline const char *interactPrompt(int act, const RoomState &r) {
  bool on = act == ACT_TV ? r.tv : act == ACT_LAVA ? r.lava : act == ACT_FLOOR ? r.floorLamp : r.ceiling;
  return on ? "X  turn off" : "X  turn on";
}
