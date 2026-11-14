#include "lava.h"
#include "assets_manifest.h"
#include "psp-log.h"
#include "diag_state.h"
#include <pspkernel.h>
#include <math.h>
#include <string.h>

static inline float clampf(float v, float a, float b) { return v < a ? a : (v > b ? b : v); }
static inline float sstep(float a, float b, float x) {
  float t = clampf((x - a) / (b - a), 0.f, 1.f); return t * t * (3.f - 2.f * t);
}
static inline float byte01(uint8_t b) { return (float)b * (1.0f / 255.0f); }

void Lava::init(M3D_Model *blobModels[3], M3D_Model *dome) {
  unsigned long long init_start = sceKernelGetSystemTimeWide();
  pspLogWrite("LAVA: init begin blob_models=%p/%p/%p dome=%p max_blobs=%d",
              (void *)blobModels[0], (void *)blobModels[1], (void *)blobModels[2],
              (void *)dome, LAVA_MAX_BLOBS);
  memset(&last_, 0, sizeof(last_));
  dome_ = dome; heat_ = 1.0f; poolH_ = 0.3f; turbT_ = 0; serial_ = 0; used_ = 0; flash_ = 0;
  for (int i = 0; i < 3; ++i) {
    blobModels_[i] = blobModels[i];
    pspLogWrite("LAVA: palette model[%d]=%p", i, (void *)blobModels_[i]);
    DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_INIT, (uint32_t)(10 + i));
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
  DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_INIT, 30);
  M3D_ModelSetLighting(dome_, 0, 0);
  pspLogWrite("LAVA: init done elapsed_us=%llu", sceKernelGetSystemTimeWide() - init_start);
}

int Lava::active() const {
  int n = 0; for (int i = 0; i < LAVA_MAX_BLOBS; ++i) if (blobs_[i].active) ++n; return n;
}

void Lava::trySpawn(Blob &b) {
  KirkRecord rec;
  DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_FEED_TAKE, 0);
  if (!kirkFeedTake(&rec)) { b.idle = 0.15f; return; }     /* wait for entropy */
  used_++;
  const uint8_t *q = rec.rnd;
  float ang = byte01(q[0]) * 6.2831853f;
  float rad = sqrtf(byte01(q[1])) * (GLASS_R * 0.55f);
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
  b.x = rad * cosf(ang); b.z = rad * sinf(ang);
  b.y = poolH_ + b.r * 0.9f; b.vy = 0.02f; b.age = 0; b.grow = 0.35f; b.active = true;
  /* The palette is represented by one of three independently loaded,
   * pre-textured models.  Avoid runtime texture swaps: M3D_ModelSetTexture
   * unloads the previous texture, while M3D_ModelClone shallow-copies the
   * material-group pointers. */
  DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_BLOB_PALETTE, (uint32_t)b.pal);

  last_.valid = true; last_.serial = ++serial_; last_.recSeq = rec.seq;
  memcpy(last_.rnd, q, KIRK_RND_BYTES);
  last_.x = b.x; last_.z = b.z; last_.r = b.r; last_.T0 = b.T;
  last_.kh = b.kh; last_.kc = b.kc; last_.A = b.A; last_.pal = b.pal;
  flash_ = 1.0f;
  pspLogWrite("BUBBLE #%u <- KIRK draw %u : x=%+.2f z=%+.2f r=%.2f T=%.2f kh=%.2f kc=%.2f A=%.2f pal=%d",
              last_.serial, rec.seq, b.x, b.z, b.r, b.T, b.kh, b.kc, b.A, b.pal);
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
    DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_FEED_TAKE, 1);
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
    DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_SIM_BLOB, (uint32_t)i);
    Blob &b = blobs_[i];
    if (!b.active) {
      ++idleCount;
      b.idle -= dt;
      if (b.idle <= 0.f && heat_ > 0.55f) { DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_FEED_TAKE, (uint32_t)i + 2u); trySpawn(b); }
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
    float rho = sqrtf(b.x * b.x + b.z * b.z);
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
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) for (int j = i + 1; j < LAVA_MAX_BLOBS; ++j) {
    DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_PAIR_REPULSION, (uint32_t)(i * LAVA_MAX_BLOBS + j));
    Blob &a = blobs_[i], &b = blobs_[j];
    if (!a.active || !b.active) continue;
    float dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z;
    float d = sqrtf(dx * dx + dy * dy + dz * dz), md = (a.r + b.r) * 0.85f;
    if (d < md && d > 1e-4f) {
      float k = (md - d) * 0.25f / d;
      a.x -= dx * k; a.y -= dy * k; a.z -= dz * k;
      b.x += dx * k; b.y += dy * k; b.z += dz * k;
    }
  }
  DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_POOL_ADJUSTMENT, (uint32_t)idleCount);
  float target = 0.10f + 0.055f * (float)idleCount;
  poolH_ += (target - poolH_) * clampf(dt * 1.5f, 0.f, 1.f);
}

void Lava::renderOpaque(bool lit) {
  static unsigned int render_count = 0;
  ++render_count;
  const bool trace = (render_count == 1 || (render_count % 60u) == 0u);
  const float ox = LAMP_X, oy = GLASS_Y0, oz = LAMP_Z;
  if (trace) pspLogWrite("LAVA_DRAW: frame-sample=%u begin active=%d lit=%d dome=%p", render_count, active(), lit, (void *)dome_);
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) {
    Blob &b = blobs_[i];
    if (!b.active) continue;
    float wob = 0.07f * sinf(b.age * b.wf + b.wp);
    float sy = 1.f + clampf(fabsf(b.vy) * 1.2f, 0.f, 0.45f) + wob;
    float sx = 1.f / sqrtf(sy);
    float s = b.r * (0.4f + 0.6f * b.grow);
    M3D_Model *model = (b.pal >= 0 && b.pal < 3) ? blobModels_[b.pal] : blobModels_[0];
    if (!model) continue;
    if (trace) pspLogWrite("LAVA_DRAW: blob[%d] pal=%d model=%p pos=%+.3f/%+.3f/%+.3f scale=%+.3f/%+.3f/%+.3f",
                           i, b.pal, (void *)model, ox + b.x, oy + b.y, oz + b.z, s * sx, s * sy, s * sx);
    DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_BLOB_POSITION, (uint32_t)i);
    M3D_ModelSetPosition(model, 0, ox + b.x, oy + b.y, oz + b.z);
    DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_BLOB_SCALE, (uint32_t)i);
    M3D_ModelSetScale(model, 0, s * sx, s * sy, s * sx);
    DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_BLOB_LIGHTING, (uint32_t)i);
    M3D_ModelSetLighting(model, 0, lit ? 1 : 0);
    DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_BLOB_RENDER, (uint32_t)i);
    M3D_ModelRender(model, 0);
  }
  if (trace) pspLogWrite("LAVA_DRAW: dome ptr=%p pos=%+.3f/%+.3f/%+.3f scale=%+.3f/%+.3f/%+.3f",
                         (void *)dome_, ox, oy, oz, GLASS_R * 0.97f, poolH_, GLASS_R * 0.97f);
  DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_DOME_POSITION, 0);
  M3D_ModelSetPosition(dome_, 0, ox, oy, oz);
  DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_DOME_SCALE, 0);
  M3D_ModelSetScale(dome_, 0, GLASS_R * 0.97f, poolH_, GLASS_R * 0.97f);
  DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_DOME_LIGHTING, 0);
  M3D_ModelSetLighting(dome_, 0, lit ? 1 : 0);
  DIAG_MARK(g_diag_main_frame, DIAG_STAGE_LAVA_DOME_RENDER, 0);
  M3D_ModelRender(dome_, 0);
  if (trace) pspLogWrite("LAVA_DRAW: frame-sample=%u done", render_count);
}
