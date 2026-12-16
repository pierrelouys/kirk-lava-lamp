#include "cull.h"

#define TAN_HALF_FOV_Y 0.38386404f   /* tan(42 deg / 2) */
#define ASPECT      (480.0f / 272.0f)
#define Z_NEAR      0.5f
#define Z_FAR       100.0f

unsigned g_cullTested, g_cullSkipped;

/* left, right, bottom, top, near, far; each (nx, ny, nz, w), normal pointing inside: inside <=> n.c + w >= -R */
static float g_planes[6][4] __attribute__((aligned(16)));
static float g_consts[4] __attribute__((aligned(16)));    /* tan(half fov x), tan(half fov y), near, far */

/* Up is always (0,1,0) here (the camera never changes it), so right and up come from f = normalize(E - P) without a
 * cross product:  r = (-fz, 0, fx)/h,  u = (-fx*fy/h, h, -fz*fy/h),  h = sqrt(fx^2 + fz^2).  The camera never looks
 * straight up or down (pitch is clamped), so h stays well away from 0. */
void cullSetCamera(float px, float py, float pz, float ex, float ey, float ez) {
  static float cam[8] __attribute__((aligned(16)));
  cam[0] = px; cam[1] = py; cam[2] = pz; cam[3] = 0.f;
  cam[4] = ex; cam[5] = ey; cam[6] = ez; cam[7] = 0.f;
  g_consts[1] = TAN_HALF_FOV_Y;            /* tan(21 deg) for the 42 deg vertical fov */
  g_consts[0] = TAN_HALF_FOV_Y * ASPECT;
  g_consts[2] = Z_NEAR; g_consts[3] = Z_FAR;
  __asm__ volatile (
    "lv.q     C000, 0(%0)\n"               /* P */
    "lv.q     C010, 16(%0)\n"              /* E */
    "lv.q     C120, 0(%1)\n"               /* tx, ty, near, far */
    "vsub.t   C020, C010, C000\n"          /* E - P */
    "vdot.t   S130, C020, C020\n"
    "vrsq.s   S130, S130\n"
    "vscl.t   C020, C020, S130\n"          /* f (unit) */
    "vmul.s   S131, S020, S020\n"          /* fx^2 */
    "vmul.s   S132, S022, S022\n"          /* fz^2 */
    "vadd.s   S131, S131, S132\n"          /* h^2 */
    "vrsq.s   S132, S131\n"                /* 1/h */
    "vmul.s   S100, S022, S132\n"
    "vneg.s   S100, S100\n"                /* rx = -fz/h */
    "vzero.s  S101\n"                      /* ry = 0 */
    "vmul.s   S102, S020, S132\n"          /* rz = fx/h */
    "vmul.s   S110, S102, S021\n"
    "vneg.s   S110, S110\n"                /* ux = -rz*fy */
    "vmul.s   S111, S131, S132\n"          /* uy = h */
    "vmul.s   S112, S100, S021\n"          /* uz = rx*fy */
    "vmul.s   S400, S120, S120\n"
    "vone.s   S401\n"
    "vadd.s   S400, S400, S401\n"
    "vrsq.s   S400, S400\n"                /* cx = 1/sqrt(1+tx^2) */
    "vmul.s   S402, S121, S121\n"
    "vadd.s   S402, S402, S401\n"
    "vrsq.s   S402, S402\n"                /* cy = 1/sqrt(1+ty^2) */
    "vmul.s   S403, S120, S400\n"          /* sx = tx*cx */
    "vmul.s   S410, S121, S402\n"          /* sy = ty*cy */
    "vscl.t   C300, C020, S403\n"          /* sx*f */
    "vscl.t   C310, C020, S410\n"          /* sy*f */
    "vscl.t   C200, C100, S400\n"          /* cx*r */
    "vscl.t   C210, C100, S400\n"
    "vscl.t   C220, C110, S402\n"          /* cy*u */
    "vscl.t   C230, C110, S402\n"
    "vadd.t   C200, C200, C300\n"          /* left   =  cx*r + sx*f */
    "vsub.t   C210, C300, C210\n"          /* right  = -cx*r + sx*f */
    "vadd.t   C220, C220, C310\n"          /* bottom =  cy*u + sy*f */
    "vsub.t   C230, C310, C230\n"          /* top    = -cy*u + sy*f */
    "vdot.t   S420, C200, C000\n"
    "vneg.s   S420, S420\n"
    "vmov.s   S203, S420\n"                /* w = -n.P */
    "vdot.t   S420, C210, C000\n"
    "vneg.s   S420, S420\n"
    "vmov.s   S213, S420\n"
    "vdot.t   S420, C220, C000\n"
    "vneg.s   S420, S420\n"
    "vmov.s   S223, S420\n"
    "vdot.t   S420, C230, C000\n"
    "vneg.s   S420, S420\n"
    "vmov.s   S233, S420\n"
    "vmov.t   C500, C020\n"                /* near: n = f, w = -f.P - near */
    "vdot.t   S421, C020, C000\n"
    "vneg.s   S422, S421\n"
    "vsub.s   S422, S422, S122\n"
    "vmov.s   S503, S422\n"
    "vneg.t   C510, C020\n"                /* far: n = -f, w = f.P + far */
    "vadd.s   S421, S421, S123\n"
    "vmov.s   S513, S421\n"
    "sv.q     C200, 0(%2)\n"
    "sv.q     C210, 16(%2)\n"
    "sv.q     C220, 32(%2)\n"
    "sv.q     C230, 48(%2)\n"
    "sv.q     C500, 64(%2)\n"
    "sv.q     C510, 80(%2)\n"
  : : "r"(cam), "r"(g_consts), "r"(g_planes) : "memory");
  g_cullTested = g_cullSkipped = 0;
}

bool cullSphere(const float *sphere) {
  float m;
  __asm__ volatile (
    "lv.q     C000, 0(%1)\n"               /* (cx, cy, cz, 1) */
    "lv.s     S100, 16(%1)\n"              /* R */
    "lv.q     C200, 0(%2)\n"
    "lv.q     C210, 16(%2)\n"
    "lv.q     C220, 32(%2)\n"
    "lv.q     C230, 48(%2)\n"
    "lv.q     C300, 64(%2)\n"
    "lv.q     C310, 80(%2)\n"
    "vdot.q   S110, C200, C000\n"
    "vdot.q   S111, C210, C000\n"
    "vdot.q   S112, C220, C000\n"
    "vdot.q   S113, C230, C000\n"
    "vdot.q   S120, C300, C000\n"
    "vdot.q   S121, C310, C000\n"
    "vmin.s   S130, S110, S111\n"
    "vmin.s   S130, S130, S112\n"
    "vmin.s   S130, S130, S113\n"
    "vmin.s   S130, S130, S120\n"
    "vmin.s   S130, S130, S121\n"
    "vadd.s   S130, S130, S100\n"          /* smallest signed distance + R: < 0 means fully outside one plane */
    "mfv      %0, S130\n"
  : "=r"(m) : "r"(sphere), "r"(g_planes) : "memory");
  g_cullTested++;
  if (m < 0.f) { g_cullSkipped++; return false; }
  return true;
}

bool cullSphere(float cx, float cy, float cz, float r) {
  static float s[8] __attribute__((aligned(16)));
  s[0] = cx; s[1] = cy; s[2] = cz; s[3] = 1.f; s[4] = r;
  return cullSphere(s);
}
