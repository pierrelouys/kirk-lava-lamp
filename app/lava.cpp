#include "lava.h"
#include "perf.h"
#include "vfpu.h"
#include "cull.h"
#include "assets_manifest.h"
#include "psp-log.h"
#include <pspkernel.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static inline float clampf(float v, float a, float b) { return v < a ? a : (v > b ? b : v); }
static inline float sstep(float a, float b, float x) {
  float t = clampf((x - a) / (b - a), 0.f, 1.f); return t * t * (3.f - 2.f * t);
}
static inline float byte01(uint8_t b) { return (float)b * (1.0f / 255.0f); }

/* Soft repulsion of one blob pair on the VFPU. a and b are 16-byte aligned {x, y, z, r}.
 * d = b - a; if |d| < 0.85 (ra + rb) and |d| > 1e-4 both move apart by d * 0.25 (md - |d|) / |d|, else nothing. */
static inline void vfRepel(float *a, float *b) {
  const float kMd = 0.85f, kPush = 0.25f, kEps = 1e-4f;
  __asm__ volatile (
    "lv.q     C000, 0(%0)\n"
    "lv.q     C010, 0(%1)\n"
    "mtv      %2, S100\n"
    "mtv      %3, S101\n"
    "mtv      %4, S102\n"
    "vsub.t   C020, C010, C000\n"
    "vdot.t   S110, C020, C020\n"
    "vsqrt.s  S111, S110\n"                /* d */
    "vadd.s   S112, S003, S013\n"
    "vmul.s   S112, S112, S100\n"          /* md */
    "vsub.s   S113, S112, S111\n"
    "vzero.s  S120\n"
    "vmax.s   S113, S113, S120\n"          /* max(md - d, 0) */
    "vmul.s   S113, S113, S101\n"
    "vmax.s   S121, S111, S102\n"
    "vrcp.s   S121, S121\n"                /* 1 / max(d, eps) */
    "vmul.s   S113, S113, S121\n"
    "vsge.s   S122, S111, S102\n"          /* d >= eps */
    "vmul.s   S113, S113, S122\n"
    "vscl.t   C030, C020, S113\n"
    "vsub.t   C000, C000, C030\n"
    "vadd.t   C010, C010, C030\n"
    "sv.q     C000, 0(%0)\n"
    "sv.q     C010, 0(%1)\n"
  : : "r"(a), "r"(b), "r"(kMd), "r"(kPush), "r"(kEps) : "memory");
}

void Lava::init(M3D_Model *blobModels[3], M3D_Model *dome) {
  memset(&last_, 0, sizeof(last_));
  dome_ = dome; heat_ = 1.0f; poolH_ = 0.3f; turbT_ = 0; serial_ = 0; used_ = 0; flash_ = 0;
  for (int i = 0; i < 3; ++i) {
    blobModels_[i] = blobModels[i];
    M3D_ModelSetLighting(blobModels_[i], 0, 0);
  }
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) {
    Blob &b = blobs_[i];
    memset(&b, 0, sizeof(b));
    b.pal = 0;
    b.idle = 0.4f + 1.9f * (float)i;          /* staggered first births (timing only; no randomness) */
  }
  /* Scene::load assigns the dome's texture once.  Do not replace it here:
   * M3D_ModelSetTexture unloads a model's previous texture. */
  M3D_ModelSetLighting(dome_, 0, 0);
}

int Lava::active() const {
  int n = 0; for (int i = 0; i < LAVA_MAX_BLOBS; ++i) if (blobs_[i].active) ++n; return n;
}

void Lava::trySpawn(Blob &b) {
  PERF_ZONE(PZ_LAVA_SPAWN);
  KirkRecord rec;
  if (!kirkFeedTake(&rec)) { b.idle = 0.15f; return; }     /* wait for entropy */
  used_++;
  const uint8_t *q = rec.rnd;
  float ang = byte01(q[0]) * 6.2831853f;
  float rad = vf_sqrtf(byte01(q[1])) * (GLASS_R * 0.55f);
  b.r    = 0.17f + byte01(q[2]) * 0.20f;
  b.T    = 0.90f + byte01(q[3]) * 0.10f;
  b.kh   = 0.15f + byte01(q[4]) * 0.15f;
  b.kc   = 0.45f + byte01(q[5]) * 0.35f;
  b.A    = 2.30f + byte01(q[6]) * 0.70f;
  b.pal  = (q[7] * 3) >> 8;
  b.wf   = 1.5f + byte01(q[8]) * 2.5f;
  b.wp   = byte01(q[9]) * 6.2831853f;
  b.vx   = (byte01(q[10]) - 0.5f) * 0.10f;
  b.vz   = (byte01(q[11]) - 0.5f) * 0.10f;
  b.idle = 1.5f + byte01(q[12]) * 6.0f;      /* rest time AFTER this bubble returns to the pool */
  { float sa, ca; vf_sincos(ang, &sa, &ca); b.x = rad * ca; b.z = rad * sa; }
  b.y = poolH_ + b.r * 0.9f; b.vy = 0.02f; b.age = 0; b.grow = 0.35f; b.active = true;
  /* The palette is represented by one of three independently loaded,
   * pre-textured models.  Avoid runtime texture swaps: M3D_ModelSetTexture
   * unloads the previous texture, while M3D_ModelClone shallow-copies the
   * material-group pointers. */

  last_.valid = true; last_.serial = ++serial_; last_.recSeq = rec.seq;
  memcpy(last_.rnd, q, KIRK_RND_BYTES);
  last_.x = b.x; last_.z = b.z; last_.r = b.r; last_.T0 = b.T;
  last_.kh = b.kh; last_.kc = b.kc; last_.A = b.A; last_.pal = b.pal;
  flash_ = 1.0f;
  char hx[2 * KIRK_RND_BYTES + 1];
  for (int i = 0; i < KIRK_RND_BYTES; ++i) snprintf(hx + 2 * i, 3, "%02X", q[i]);
  pspLogWrite("BUBBLE #%u <- KIRK draw %u rnd=%s : x=%+.2f z=%+.2f r=%.2f T=%.2f pal=%d",
              last_.serial, rec.seq, hx, b.x, b.z, b.r, b.T, b.pal);
}

void Lava::update(float dt, bool lampOn) {
  if (dt > 0.05f) dt = 0.05f;
  heat_ += ((lampOn ? 1.f : 0.f) - heat_) * clampf(dt * (lampOn ? 0.10f : 0.05f), 0.f, 1.f);
  flash_ = clampf(flash_ - dt * 0.8f, 0.f, 1.f);

  /* turbulence record: a second, independent use of the hardware entropy */
  turbT_ += dt;
  float kickx[LAVA_MAX_BLOBS] = {0}, kickz[LAVA_MAX_BLOBS] = {0};
  if (turbT_ >= 0.25f) {
    turbT_ = 0;
    KirkRecord rec;
    if (kirkFeedTake(&rec)) {
      used_++;
      for (int i = 0; i < LAVA_MAX_BLOBS; ++i) {
        kickx[i] = (rec.rnd[(2 * i) % 20] - 127.5f) * (0.12f / 127.5f);
        kickz[i] = (rec.rnd[(2 * i + 1) % 20] - 127.5f) * (0.12f / 127.5f);
      }
    }
  }

  const float H = GLASS_H, c = 2.4f;
  int idleCount = 0;
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) {
    Blob &b = blobs_[i];
    if (!b.active) {
      ++idleCount;
      b.idle -= dt;
      if (b.idle <= 0.f && heat_ > 0.55f) trySpawn(b);
      continue;
    }
    b.age += dt;
    b.grow = clampf(b.grow + dt * 0.55f, 0.f, 1.f);
    float wh = 1.f - sstep(0.10f * H, 0.34f * H, b.y);     /* near the bulb */
    float wc = sstep(0.62f * H, 0.90f * H, b.y);           /* near the cap  */
    float kc = b.kc * (b.age > 35.f ? 4.f : 1.f);          /* failsafe against hovering */
    b.T += b.kh * wh * (heat_ - b.T) * dt;
    b.T += kc * wc * (0.f - b.T) * dt;
    if (heat_ < 0.5f) b.T += 0.12f * (0.f - b.T) * dt;
    float ay = b.A * (b.T - 0.5f) - c * b.vy;
    b.vy += ay * dt;
    b.vx += kickx[i] + (-1.5f * b.vx) * dt;
    b.vz += kickz[i] + (-1.5f * b.vz) * dt;
    b.x += b.vx * dt; b.y += b.vy * dt; b.z += b.vz * dt;
    float lim = GLASS_R - b.r * 0.85f; if (lim < 0.05f) lim = 0.05f;
    float rho = vf_sqrtf(b.x * b.x + b.z * b.z);
    if (rho > lim) {
      float s = lim / rho; b.x *= s; b.z *= s;
      float nx = b.x / lim, nz = b.z / lim, vn = b.vx * nx + b.vz * nz;
      if (vn > 0) { b.vx -= 1.5f * vn * nx; b.vz -= 1.5f * vn * nz; }
    }
    if (b.y > H - b.r * 0.8f) { b.y = H - b.r * 0.8f; if (b.vy > 0) b.vy = -0.05f; }
    if (b.age > 1.0f && b.vy <= 0.02f && b.y - b.r * 0.75f <= poolH_ * 0.85f) {   /* back into the pool */
      b.active = false;
    }
  }
  /* soft blob-blob repulsion so bubbles overlap a little but never merge completely */
  {
  PERF_ZONE(PZ_LAVA_REPEL);
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) for (int j = i + 1; j < LAVA_MAX_BLOBS; ++j) {
    Blob &a = blobs_[i], &b = blobs_[j];
    if (!a.active || !b.active) continue;
    vfRepel(&a.x, &b.x);
  }
  }
  float target = 0.10f + 0.055f * (float)idleCount;
  poolH_ += (target - poolH_) * clampf(dt * 1.5f, 0.f, 1.f);
}

void Lava::renderOpaque(bool lit) {
  PERF_ZONE(PZ_LAVA_DRAW);
  const float ox = LAMP_X, oy = GLASS_Y0, oz = LAMP_Z;
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) {
    Blob &b = blobs_[i];
    if (!b.active) continue;
    float wob = 0.07f * vf_sinf(b.age * b.wf + b.wp);
    float sy = 1.f + clampf(fabsf(b.vy) * 1.2f, 0.f, 0.45f) + wob;
    float sx = vf_rsqrtf(sy);
    float s = b.r * (0.4f + 0.6f * b.grow);
    if (!cullSphere(ox + b.x, oy + b.y, oz + b.z, 1.04f * s * (sx > sy ? sx : sy))) continue;   /* blob model radius is 1.03 */
    M3D_Model *model = (b.pal >= 0 && b.pal < 3) ? blobModels_[b.pal] : blobModels_[0];
    if (!model) continue;
    M3D_ModelSetPosition(model, 0, ox + b.x, oy + b.y, oz + b.z);
    M3D_ModelSetScale(model, 0, s * sx, s * sy, s * sx);
    M3D_ModelSetLighting(model, 0, lit ? 1 : 0);
    M3D_ModelRender(model, 0);
    perfCount(PC_MODELS);
    perfGpuMark(PG_LAVA_BLOBS, PGC_LAVA);
  }
  { float dr = GLASS_R * 0.97f; if (poolH_ > dr) dr = poolH_;
    if (!cullSphere(ox, oy + 0.5f * poolH_, oz, 1.16f * dr)) return; }     /* dome model: centre (0, .5, 0), radius 1.15 */
  M3D_ModelSetPosition(dome_, 0, ox, oy, oz);
  M3D_ModelSetScale(dome_, 0, GLASS_R * 0.97f, poolH_, GLASS_R * 0.97f);
  M3D_ModelSetLighting(dome_, 0, lit ? 1 : 0);
  M3D_ModelRender(dome_, 0);
  perfCount(PC_MODELS);
  perfGpuMark(PG_LAVA_DOME, PGC_LAVA);
}
