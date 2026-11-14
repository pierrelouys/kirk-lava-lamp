#include "lava.h"
#include "assets_manifest.h"
#include "psp-log.h"
#include "diag.h"
#include <math.h>
#include <string.h>

static inline float clampf(float v, float a, float b) { return v < a ? a : (v > b ? b : v); }
static inline float sstep(float a, float b, float x) {
  float t = clampf((x - a) / (b - a), 0.f, 1.f); return t * t * (3.f - 2.f * t);
}
static inline float byte01(uint8_t b) { return (float)b * (1.0f / 255.0f); }

void Lava::init(M3D_Model *sphere, M3D_Model *dome, M3D_Texture *wax[3]) {
  memset(&last_, 0, sizeof(last_));
  sphere_ = sphere; dome_ = dome; maxActive_ = LAVA_MAX_BLOBS; sanitized_ = 0; heat_ = 1.0f; poolH_ = 0.3f; turbT_ = 0; serial_ = 0; used_ = 0; flash_ = 0;
  for (int i = 0; i < 3; ++i) wax_[i] = wax[i];
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) {
    Blob &b = blobs_[i];
    memset(&b, 0, sizeof(b));
    b.idle = 0.4f + 1.9f * (float)i;          /* staggered first births (timing only; no randomness) */
  }
  M3D_ModelSetTexture(dome_, 0, 0, wax_[0]);
  M3D_ModelSetLighting(dome_, 0, 0);
  M3D_ModelSetLighting(sphere_, 0, 0);
}

int Lava::active() const {
  int n = 0; for (int i = 0; i < LAVA_MAX_BLOBS; ++i) if (blobs_[i].active) ++n; return n;
}

void Lava::trySpawn(Blob &b) {
  KirkRecord rec;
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

  last_.valid = true; last_.serial = ++serial_; last_.recSeq = rec.seq;
  memcpy(last_.rnd, q, KIRK_RND_BYTES);
  last_.x = b.x; last_.z = b.z; last_.r = b.r; last_.T0 = b.T;
  last_.kh = b.kh; last_.kc = b.kc; last_.A = b.A; last_.pal = b.pal;
  flash_ = 1.0f;
  pspLogWrite("BUBBLE #%u <- KIRK draw %u : x=%+.2f z=%+.2f r=%.2f T=%.2f kh=%.2f kc=%.2f A=%.2f pal=%d",
              last_.serial, rec.seq, b.x, b.z, b.r, b.T, b.kh, b.kc, b.A, b.pal);
}

void Lava::update(float dt, bool lampOn) {
  DIAG_STAGE("lava.update");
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
      if (b.idle <= 0.f && heat_ > 0.55f && active() < maxActive_) trySpawn(b);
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
    if (!__builtin_isfinite(b.x) || !__builtin_isfinite(b.y) || !__builtin_isfinite(b.z) || !__builtin_isfinite(b.vx) || !__builtin_isfinite(b.vy) || !__builtin_isfinite(b.vz) || !__builtin_isfinite(b.T)) {
      pspLogWrite("LAVA: non-finite state in blob %d (x=%f y=%f z=%f vy=%f T=%f) -> dropped", i, b.x, b.y, b.z, b.vy, b.T);
      b.active = false; b.idle = 2.0f; sanitized_++; continue;
    }
    if (b.age > 1.0f && b.vy <= 0.02f && b.y - b.r * 0.75f <= poolH_ * 0.85f) {   /* back into the pool */
      b.active = false;
    }
  }
  /* soft blob-blob repulsion so bubbles overlap a little but never merge completely */
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) for (int j = i + 1; j < LAVA_MAX_BLOBS; ++j) {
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
  float target = 0.10f + 0.055f * (float)idleCount;
  poolH_ += (target - poolH_) * clampf(dt * 1.5f, 0.f, 1.f);
}

void Lava::renderOpaque(bool lit) {
  DIAG_STAGE("lava.render");
  const float ox = LAMP_X, oy = GLASS_Y0, oz = LAMP_Z;
  M3D_ModelSetLighting(sphere_, 0, lit ? 1 : 0);
  for (int i = 0; i < LAVA_MAX_BLOBS; ++i) {
    Blob &b = blobs_[i];
    if (!b.active) continue;
    diagDetail(1000 + i);
    float wob = 0.07f * sinf(b.age * b.wf + b.wp);
    float sy = 1.f + clampf(fabsf(b.vy) * 1.2f, 0.f, 0.45f) + wob;
    float sx = 1.f / sqrtf(sy);
    float s = b.r * (0.4f + 0.6f * b.grow);
    float px = ox + b.x, py = oy + b.y, pz = oz + b.z, sX = s * sx, sY = s * sy;
    if (!__builtin_isfinite(px) || !__builtin_isfinite(py) || !__builtin_isfinite(pz) || !__builtin_isfinite(sX) || !__builtin_isfinite(sY) || sX <= 0.f || sY <= 0.f) {
      pspLogWrite("LAVA: refusing to render blob %d (p=%f,%f,%f s=%f,%f)", i, px, py, pz, sX, sY);
      b.active = false; sanitized_++; continue;
    }
    M3D_ModelSetTexture(sphere_, 0, 0, wax_[b.pal]);
    M3D_ModelSetPosition(sphere_, 0, px, py, pz);
    M3D_ModelSetScale(sphere_, 0, sX, sY, sX);
    M3D_ModelRender(sphere_, 0);
  }
  diagDetail(1100);
  M3D_ModelSetTexture(dome_, 0, 0, wax_[0]);
  M3D_ModelSetPosition(dome_, 0, ox, oy, oz);
  M3D_ModelSetScale(dome_, 0, GLASS_R * 0.97f, poolH_, GLASS_R * 0.97f);
  M3D_ModelSetLighting(dome_, 0, lit ? 1 : 0);
  M3D_ModelRender(dome_, 0);
}
