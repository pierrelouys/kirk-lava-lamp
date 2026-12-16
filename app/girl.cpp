#include "girl.h"
#include "girl_layout.h"
#include "assets_manifest.h"
#include "app-path.h"
#include "psp-log.h"
#include "perf.h"
#include "vfpu.h"
#include <pspkernel.h>
#include <pspgu.h>
#include <math.h>
#include <stdio.h>

namespace {
const float kWalkSpeed   = 3.0f;    /* world units per second at full stick */
const float kAccel       = 14.0f;
const float kTurnRate    = 9.0f;    /* rad/s */
const float kSitSeconds  = 1.6f;
const float kStandSeconds = 1.4f;
const float kIdleKey     = 0.9f;    /* seconds per keyframe of the two idle loops */
const float kSeatReach   = 1.6f;    /* how close to the front of a cushion she must stand to be offered "sit" */
const float kSeatFrontX  = -5.75f;  /* front edge of the cushions */
const float kPi = 3.14159265f;

float wrapPi(float a) { while (a > kPi) a -= 2 * kPi; while (a < -kPi) a += 2 * kPi; return a; }
float smoothstep01(float t) { t = t < 0 ? 0 : (t > 1 ? 1 : t); return t * t * (3 - 2 * t); }
}

bool Girl::load(char *err, int errLen) {
  char path[200];
  snprintf(path, sizeof(path), "%sassets/girl/girl.m3a", appDir());
  SceUID fd = sceIoOpen(path, PSP_O_RDONLY, 0);
  if (fd < 0) { snprintf(err, errLen, "MISSING %s", path); pspLogWrite("LOAD: %s", err); return false; }
  sceIoClose(fd);
  snprintf(path, sizeof(path), "%sassets/girl/girl.png", appDir());
  fd = sceIoOpen(path, PSP_O_RDONLY, 0);
  if (fd < 0) { snprintf(err, errLen, "MISSING %s", path); pspLogWrite("LOAD: %s", err); return false; }
  sceIoClose(fd);
  snprintf(path, sizeof(path), "%sassets/girl/girl.m3a", appDir());
  /* The texture (girl.png) is found by M3D next to the .m3a; its pixel format is GIRL_TEX_PSM (girl_layout.h). */
  a_ = M3D_LoadSkinnedActor(path, GIRL_OUTLINE, GIRL_TEX_PSM);
  if (!a_) { snprintf(err, errLen, "BAD MODEL %s", path); pspLogWrite("LOAD: %s", err); return false; }
  M3D_SkinnedActorSetLighting(a_, 1);
  /* M3D's loader sets Scale 0.5 to cancel the GE's 255/128 skin-weight gain; we want GIRL_SCALE world units per metre. */
  const float s = GIRL_SCALE / GIRL_WEIGHT_GAIN;
  M3D_SkinnedActorSetScale(a_, s, s, s);
  reset(0.f, 0.f, 0.f);
  return true;
}

void Girl::reset(float x, float z, float heading) {
  px_ = x; pz_ = z; heading_ = heading; speed_ = 0; state_ = IDLE; t_ = 0; clipBegin_ = -1;
}

/* Plays frames [begin, end] so that the whole clip takes clipSeconds (keys = number of intervals in it).
 * M3D's speed is "render calls per keyframe", so it is recomputed from the measured frame time every frame. */
void Girl::setClip(int begin, int end, int keys, float clipSeconds, bool loop) {
  float renders = (clipSeconds / (float)keys) / dtAvg_;
  if (renders < 1.0f) renders = 1.0f;
  M3D_SkinnedActorConfig(a_, begin, end, renders, loop ? 1 : 0, 0);
  clipBegin_ = begin;
}

int Girl::nearestSeat(float *dist) const {
  int best = 0; float bd = 1e9f;
  for (int i = 0; i < (int)(sizeof(kGirlSeats) / sizeof(kGirlSeats[0])); ++i) {
    float dx = px_ - kSeatFrontX, dz = pz_ - kGirlSeats[i].z;
    float d = vf_sqrtf(dx * dx + dz * dz);
    if (d < bd) { bd = d; best = i; }
  }
  if (dist) *dist = bd;
  return best;
}

const char *Girl::prompt() const {
  if (state_ == SEATED) return "X  stand up";
  if (GIRL_RIGGED && (state_ == IDLE || state_ == WALK)) { float d; nearestSeat(&d); if (d < kSeatReach) return "X  sit down"; }
  return 0;
}

void Girl::collide() {
  PERF_ZONE(PZ_GIRL_COLLIDE);
  const float R = GIRL_RADIUS;
  for (int it = 0; it < 2; ++it) {
    for (unsigned i = 0; i < sizeof(kGirlBoxes) / sizeof(kGirlBoxes[0]); ++i) {
      const GirlBox &b = kGirlBoxes[i];
      float cx = px_ < b.x0 ? b.x0 : (px_ > b.x1 ? b.x1 : px_);
      float cz = pz_ < b.z0 ? b.z0 : (pz_ > b.z1 ? b.z1 : pz_);
      float dx = px_ - cx, dz = pz_ - cz, d2 = dx * dx + dz * dz;
      if (d2 >= R * R) continue;
      if (d2 > 1e-8f) { float d = vf_sqrtf(d2), k = (R - d) / d; px_ += dx * k; pz_ += dz * k; }
      else {   /* centre inside the box: leave through the nearest side */
        float l = px_ - b.x0, r = b.x1 - px_, f = pz_ - b.z0, bk = b.z1 - pz_;
        float m = l; int side = 0;
        if (r < m) { m = r; side = 1; } if (f < m) { m = f; side = 2; } if (bk < m) { m = bk; side = 3; }
        if (side == 0) px_ = b.x0 - R; else if (side == 1) px_ = b.x1 + R; else if (side == 2) pz_ = b.z0 - R; else pz_ = b.z1 + R;
      }
    }
    for (unsigned i = 0; i < sizeof(kGirlCircles) / sizeof(kGirlCircles[0]); ++i) {
      const GirlCircle &c = kGirlCircles[i];
      float dx = px_ - c.x, dz = pz_ - c.z, d2 = dx * dx + dz * dz, rr = c.r + R;
      if (d2 >= rr * rr || d2 < 1e-8f) continue;
      float d = vf_sqrtf(d2), k = rr / d; px_ = c.x + dx * k; pz_ = c.z + dz * k;
    }
    const float pad = R + 0.15f;
    if (px_ < ROOM_X0 + pad) px_ = ROOM_X0 + pad;
    if (px_ > ROOM_X1 - pad) px_ = ROOM_X1 - pad;
    if (pz_ < ROOM_Z0 + pad) pz_ = ROOM_Z0 + pad;
    if (pz_ > ROOM_Z1 - pad) pz_ = ROOM_Z1 - pad;
  }
}

void Girl::update(float dt, const Input &in) {
  if (!a_) return;
  dtAvg_ += (dt - dtAvg_) * 0.1f;
  if (dtAvg_ < 1.f / 120.f) dtAvg_ = 1.f / 120.f;

  const State before = state_;
  switch (state_) {
  case IDLE:
  case WALK: {
    float mag = vf_sqrtf(in.dirX * in.dirX + in.dirZ * in.dirZ);
    if (mag > 1.f) mag = 1.f;
    float want = mag * kWalkSpeed;
    if (mag > 0.05f) {
      float target = vf_atan2f(in.dirX, -in.dirZ);
      float diff = wrapPi(target - heading_);
      float step = kTurnRate * dt;
      heading_ = wrapPi(heading_ + (diff > step ? step : (diff < -step ? -step : diff)));
      /* walk only once roughly facing the way we want to go, so she doesn't skate sideways */
      if (fabsf(diff) > 1.2f) want = 0.f;
    } else want = 0.f;
    if (speed_ < want) { speed_ += kAccel * dt; if (speed_ > want) speed_ = want; }
    else               { speed_ -= kAccel * dt; if (speed_ < want) speed_ = want; }
    { float sh, ch; vf_sincos(heading_, &sh, &ch); px_ += sh * speed_ * dt; pz_ += -ch * speed_ * dt; }
    collide();
    if (in.interact && GIRL_RIGGED) {
      float d; int s = nearestSeat(&d);
      if (d < kSeatReach) {
        seat_ = s; state_ = SITTING; t_ = 0; speed_ = 0;
        fromX_ = px_; fromZ_ = pz_; fromH_ = heading_;
        toX_ = kGirlSeats[s].x; toZ_ = kGirlSeats[s].z; toH_ = kPi * 0.5f;     /* the couch faces +X */
        setClip(GIRL_SIT_BEGIN, GIRL_SIT_END, GIRL_SIT_KEYS, kSitSeconds, false);
        break;
      }
    }
    if (speed_ > 0.15f) {
      state_ = WALK;
      float sp = speed_ < 0.8f ? 0.8f : speed_;
      float cycle = GIRL_STRIDE / sp;                 /* seconds per full walk cycle: feet keep up with the ground */
      setClip(GIRL_WALK_BEGIN, GIRL_WALK_END, GIRL_WALK_KEYS, cycle, true);
    } else {
      state_ = IDLE;
      setClip(GIRL_IDLE_BEGIN, GIRL_IDLE_END, GIRL_IDLE_KEYS, kIdleKey * GIRL_IDLE_KEYS, true);
    }
    break;
  }
  case SITTING: {
    t_ += dt;
    float k = smoothstep01((t_ / kSitSeconds - 0.12f) / 0.78f);
    px_ = fromX_ + (toX_ - fromX_) * k; pz_ = fromZ_ + (toZ_ - fromZ_) * k;
    heading_ = wrapPi(fromH_ + wrapPi(toH_ - fromH_) * smoothstep01(t_ / (kSitSeconds * 0.7f)));
    if (t_ >= kSitSeconds) {
      px_ = toX_; pz_ = toZ_; heading_ = toH_; state_ = SEATED; t_ = 0;
      setClip(GIRL_SIT_IDLE_BEGIN, GIRL_SIT_IDLE_END, GIRL_SITIDLE_KEYS, kIdleKey * GIRL_SITIDLE_KEYS, true);
    }
    break;
  }
  case SEATED: {
    if (in.interact) {
      state_ = STANDING; t_ = 0;
      fromX_ = px_; fromZ_ = pz_; fromH_ = heading_;
      toX_ = kGirlSeats[seat_].exitX; toZ_ = kGirlSeats[seat_].exitZ; toH_ = kPi * 0.5f;
      setClip(GIRL_STAND_BEGIN, GIRL_STAND_END, GIRL_STAND_KEYS, kStandSeconds, false);
    }
    break;
  }
  case STANDING: {
    t_ += dt;
    float k = smoothstep01((t_ / kStandSeconds - 0.25f) / 0.70f);
    px_ = fromX_ + (toX_ - fromX_) * k; pz_ = fromZ_ + (toZ_ - fromZ_) * k;
    if (t_ >= kStandSeconds) {
      px_ = toX_; pz_ = toZ_; state_ = IDLE; t_ = 0; speed_ = 0;
      setClip(GIRL_IDLE_BEGIN, GIRL_IDLE_END, GIRL_IDLE_KEYS, kIdleKey * GIRL_IDLE_KEYS, true);
    }
    break;
  }
  }
  if (state_ != before) pspLogWrite("[KLL-EV] girl state %d -> %d at %.2f,%.2f", (int)before, (int)state_, px_, pz_);
}

void Girl::render() {
  if (!a_) return;
  M3D_SkinnedActorSetPosition(a_, px_, 0.0f, pz_);
  M3D_SkinnedActorSetRotation(a_, 0.f, -heading_ * (180.0f / kPi), 0.f);   /* Rot.y = -heading: forward (0,0,-1) -> (sin h, 0, -cos h) */
  M3D_SkinnedActorRender(a_);
  /* the actor renderer leaves the outline pass' state behind: put back what the model renderer assumes */
  sceGuFrontFace(GU_CCW);
  sceGuEnable(GU_TEXTURE_2D);
}
