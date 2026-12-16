/*
 * VFPU (COP2) primitives for the app code.
 *
 * Every asm block is self-contained (mtv -> op -> mfv, or lv.q -> op -> sv.q): no VFPU register is assumed to
 * survive between two blocks, so any code (M3D included) may use the VFPU in between. The calling thread must have
 * PSP_THREAD_ATTR_VFPU (the main thread does).
 *
 * Register naming: Cmcr is column c (rows r..r+3) of matrix m, Smcr is one element. A column vector Cm c 0 is
 * Smc0..Smc3, so e.g. C000 and S010 never alias.
 */
#pragma once

static inline void vf_sincos(float rad, float *s, float *c) {
  float so, co;
  __asm__ volatile (
    "mtv      %2, S002\n"
    "vcst.s   S003, VFPU_2_PI\n"
    "vmul.s   S002, S002, S003\n"
    "vrot.p   C000, S002, [s, c]\n"
    "mfv      %0, S000\n"
    "mfv      %1, S001\n"
  : "=r"(so), "=r"(co) : "r"(rad));
  *s = so; *c = co;
}

static inline float vf_sinf(float rad) {
  float r;
  __asm__ volatile (
    "mtv      %1, S000\n"
    "vcst.s   S001, VFPU_2_PI\n"
    "vmul.s   S000, S000, S001\n"
    "vsin.s   S000, S000\n"
    "mfv      %0, S000\n"
  : "=r"(r) : "r"(rad));
  return r;
}

static inline float vf_cosf(float rad) {
  float r;
  __asm__ volatile (
    "mtv      %1, S000\n"
    "vcst.s   S001, VFPU_2_PI\n"
    "vmul.s   S000, S000, S001\n"
    "vcos.s   S000, S000\n"
    "mfv      %0, S000\n"
  : "=r"(r) : "r"(rad));
  return r;
}

static inline float vf_sqrtf(float x) {
  float r;
  __asm__ volatile (
    "mtv      %1, S000\n"
    "vsqrt.s  S000, S000\n"
    "mfv      %0, S000\n"
  : "=r"(r) : "r"(x));
  return r;
}

static inline float vf_rsqrtf(float x) {
  float r;
  __asm__ volatile (
    "mtv      %1, S000\n"
    "vrsq.s   S000, S000\n"
    "mfv      %0, S000\n"
  : "=r"(r) : "r"(x));
  return r;
}

/* atan(t) = asin(t / sqrt(1 + t^2)); vasin returns units of pi/2 */
static inline float vf_atanf(float t) {
  float r;
  __asm__ volatile (
    "mtv      %1, S000\n"
    "vmul.s   S001, S000, S000\n"
    "vone.s   S002\n"
    "vadd.s   S001, S001, S002\n"
    "vrsq.s   S001, S001\n"
    "vmul.s   S000, S000, S001\n"
    "vasin.s  S000, S000\n"
    "vcst.s   S003, VFPU_PI_2\n"
    "vmul.s   S000, S000, S003\n"
    "mfv      %0, S000\n"
  : "=r"(r) : "r"(t));
  return r;
}

static inline float vf_atan2f(float y, float x) {
  const float PI = 3.14159265f, PI_2 = 1.57079633f;
  float ax = x < 0.f ? -x : x, ay = y < 0.f ? -y : y, r;
  if (ax >= ay) {
    if (ax < 1e-20f) return 0.f;                 /* x == y == 0 */
    r = vf_atanf(y / x);
    if (x < 0.f) r += (y >= 0.f ? PI : -PI);
  } else {
    r = -vf_atanf(x / y);
    r += (y < 0.f ? -PI_2 : PI_2);
  }
  return r;
}

static inline float vf_minf(float a, float b) {
  float r;
  __asm__ volatile (
    "mtv      %1, S000\n"
    "mtv      %2, S001\n"
    "vmin.s   S002, S000, S001\n"
    "mfv      %0, S002\n"
  : "=r"(r) : "r"(a), "r"(b));
  return r;
}

static inline float vf_maxf(float a, float b) {
  float r;
  __asm__ volatile (
    "mtv      %1, S000\n"
    "mtv      %2, S001\n"
    "vmax.s   S002, S000, S001\n"
    "mfv      %0, S002\n"
  : "=r"(r) : "r"(a), "r"(b));
  return r;
}

/* clamp(x, lo, hi) in one block */
static inline float vf_clampf(float x, float lo, float hi) {
  float r;
  __asm__ volatile (
    "mtv      %1, S000\n"
    "mtv      %2, S001\n"
    "mtv      %3, S002\n"
    "vmax.s   S000, S000, S001\n"
    "vmin.s   S000, S000, S002\n"
    "mfv      %0, S000\n"
  : "=r"(r) : "r"(x), "r"(lo), "r"(hi));
  return r;
}
