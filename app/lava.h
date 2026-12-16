/*
 * Lava lamp simulation.  Every bubble is born from one raw KIRK TRNG record:
 * the 20 random bytes choose where the wax pinches off, how big it is, how
 * hot, how fast it heats/cools, its colour, its wobble and how long the
 * pool rests before the next birth.  A second record every 0.25 s kicks all
 * bubbles sideways (convection turbulence).  No other randomness exists.
 */
#pragma once
#include "m3d_include.h"
#include "kirk_feed.h"
#include <stdint.h>

#define LAVA_MAX_BLOBS 9

struct SpawnInfo {
  bool     valid;
  uint32_t serial;      /* bubble number */
  uint32_t recSeq;      /* KIRK draw number that created it */
  uint8_t  rnd[KIRK_RND_BYTES];
  float    x, z, r, T0, kh, kc, A;
  int      pal;
};

class Lava {
public:
  void init(M3D_Model *blobModels[3], M3D_Model *dome);
  void update(float dt, bool lampOn);
  void renderOpaque(bool lit);       /* blobs + pool */
  float heat() const { return heat_; }
  int   active() const;
  uint32_t spawned() const { return serial_; }
  uint32_t recordsUsed() const { return used_; }
  const SpawnInfo &last() const { return last_; }
  float flash() const { return flash_; }
private:
  struct Blob {
    float x, y, z, r;            /* one 16-byte quad: the VFPU repulsion loads it whole */
    float vx, vy, vz, T;
    float kh, kc, A, wf;
    float wp, age, idle, grow;
    int   pal;
    bool  active;
  } __attribute__((aligned(16)));
  void trySpawn(Blob &b);
  Blob blobs_[LAVA_MAX_BLOBS];
  M3D_Model *blobModels_[3];
  M3D_Model *dome_;
  float heat_, poolH_, turbT_;
  uint32_t serial_, used_;
  SpawnInfo last_;
  float flash_;
};
