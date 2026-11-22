#!/usr/bin/env python3
"""
Generator for the player character (late-1970s anime schoolgirl) of KIRK LAVA LAMP.

Writes
  assets/girl/girl.m3a      M3D skinned model: mesh + skeleton + every animation clip (text format)
  assets/girl/girl.png      256x256 8-bit paletted texture (face, hair ramps, flat colour swatches)
  app/girl_layout.h         constants shared with the C++ side (scale, clip frame ranges, furniture colliders, seats)

Usage:   python3 tools/gen_girl.py [--preview DIR] [--detail 1.0]
Needs:   numpy, Pillow  (the furniture bounds are read from assets/models/*.ply, so run gen_assets.py first)

Conventions (M3D / AMGLib): Y up, -Z is the character's front, +X is her right, CCW front faces.
The model is authored in metres (feet at y=0, 1.48 m tall).  The game scales it by GIRL_SCALE (world units per metre).

How M3D's skinned actors work (read from AMGLib/AMG_ModelAnim.cpp), and what this file does about it:
  * one texture per actor (<model>.png beside the .m3a), at most 32 bones and 32 keyframes per file;
  * every vertex belongs to ONE bone and a triangle may touch at most TWO bones (checked below);
  * bone rotations are quaternions about the bone's rest pivot (frame 0 position), composed down the hierarchy;
  * only bone 0 translates, and that translation is applied in world axes, unscaled -> we only animate its Y;
  * vertex weights are 8-bit 255, which the GE reads as 255/128: everything is drawn ~2x too big (that is M3D's
    "x2 bug", compensated by the loader's default Scale of 0.5).  GIRL_WEIGHT_GAIN below carries that factor.
"""
import math, os, sys, argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
OUT_DIR = os.path.join(ROOT, "assets", "girl")
LAYOUT_H = os.path.join(ROOT, "app", "girl_layout.h")

# ----------------------------------------------------------------------------------------------
# tunables
# ----------------------------------------------------------------------------------------------
GIRL_SCALE = 2.4                  # world units per metre of character (the room is ~0.5 m per unit, furniture is oversized)
WEIGHT_GAIN = 255.0 / 128.0       # 8-bit skin weight 255 is read as 1.99 by the GE
OUTLINE_WORLD = 0.028             # ink outline thickness in world units
NORMAL_LEN = 1.0 / GIRL_SCALE     # stored normal length: the GE does not renormalise, and the model matrix scales it
DETAIL = 1.0                      # multiplies ring / segment counts (triangle budget knob)

SKIN = (247, 214, 190)
HAIR_BASE = (150, 66, 44)
HAIR_SHADE = (104, 40, 28)
HAIR_LIGHT = (204, 112, 74)
INK = (58, 28, 24)

def dcount(n, lo=3):
    return max(lo, int(round(n * DETAIL)))

# ----------------------------------------------------------------------------------------------
# small math helpers
# ----------------------------------------------------------------------------------------------
def normalize(v, eps=1e-9):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, eps)

def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)

def lerp(a, b, t):
    return a + (b - a) * t

def spline(xs, ys):
    """monotone-ish smooth interpolation (Catmull-Rom on a dense grid) -> callable"""
    xs = np.asarray(xs, float); ys = np.asarray(ys, float)
    def f(x):
        x = np.asarray(x, float)
        out = np.empty_like(x)
        flat = x.ravel(); o = out.ravel()
        for k, xv in enumerate(flat):
            xv = min(max(xv, xs[0]), xs[-1])
            i = int(np.searchsorted(xs, xv) - 1); i = min(max(i, 0), len(xs) - 2)
            t = (xv - xs[i]) / (xs[i + 1] - xs[i])
            p0 = ys[max(i - 1, 0)]; p1 = ys[i]; p2 = ys[i + 1]; p3 = ys[min(i + 2, len(xs) - 1)]
            m1 = (p2 - p0) / (xs[min(i + 2, len(xs) - 1)] - xs[max(i - 1, 0)] + 1e-12) * (xs[i + 1] - xs[i]) if i > 0 else (p2 - p1)
            m2 = (p3 - p1) / (xs[min(i + 2, len(xs) - 1)] - xs[i] + 1e-12) * (xs[i + 1] - xs[i]) if i < len(xs) - 2 else (p2 - p1)
            t2 = t * t; t3 = t2 * t
            o[k] = (2 * t3 - 3 * t2 + 1) * p1 + (t3 - 2 * t2 + t) * m1 + (-2 * t3 + 3 * t2) * p2 + (t3 - t2) * m2
        return out
    return f

def rot_x(a): c, s = math.cos(a), math.sin(a); return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
def rot_y(a): c, s = math.cos(a), math.sin(a); return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
def rot_z(a): c, s = math.cos(a), math.sin(a); return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])

def quat_from_axis(axis, ang):
    axis = normalize(axis); s = math.sin(ang / 2)
    return np.array([axis[0] * s, axis[1] * s, axis[2] * s, math.cos(ang / 2)])

def quat_mul(a, b):
    ax, ay, az, aw = a; bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])

def quat_to_mat(q):
    x, y, z, w = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])

def euler_q(rx=0.0, ry=0.0, rz=0.0):
    """degrees; applied X then Y then Z in the (world aligned) rest frame"""
    q = quat_from_axis((0, 0, 1), math.radians(rz))
    q = quat_mul(q, quat_from_axis((0, 1, 0), math.radians(ry)))
    q = quat_mul(q, quat_from_axis((1, 0, 0), math.radians(rx)))
    return q

# ----------------------------------------------------------------------------------------------
# mesh accumulator
# ----------------------------------------------------------------------------------------------
class Acc:
    """All parts of the character. Normals are smoothed inside one add() call, never across calls."""
    def __init__(self):
        self.P = []; self.N = []; self.UV = []; self.B = []; self.T = []; self.n = 0; self.names = []
    def add(self, P, T, UV, B, name="", normals=None):
        P = np.asarray(P, float); T = np.asarray(T, int)
        UV = np.asarray(UV, float)
        if UV.ndim == 1: UV = np.tile(UV, (len(P), 1))
        B = np.asarray(B, int)
        if B.ndim == 0: B = np.full(len(P), int(B))
        if normals is None:
            N = np.zeros_like(P)
            fn = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
            for k in range(3): np.add.at(N, T[:, k], fn)
            N = normalize(N)
        else:
            N = normalize(normals)
        self.P.append(P); self.N.append(N); self.UV.append(UV); self.B.append(B); self.T.append(T + self.n)
        self.n += len(P); self.names.append((name, len(T)))
    def finish(self):
        return (np.concatenate(self.P), np.concatenate(self.N), np.concatenate(self.UV),
                np.concatenate(self.B), np.concatenate(self.T))

def grid_tris(nr, nu, wrap=True):
    """quads between consecutive rings of nu vertices each; returns (m,3) indices (orientation fixed later)"""
    T = []
    ncol = nu if wrap else nu - 1
    for r in range(nr - 1):
        for c in range(ncol):
            c1 = (c + 1) % nu
            a = r * nu + c; b = r * nu + c1; cc = (r + 1) * nu + c; d = (r + 1) * nu + c1
            T.append((a, cc, b)); T.append((b, cc, d))
    return np.array(T, int)

def orient_out(P, T, centres):
    """flip each triangle so it faces away from the given per-vertex reference centres"""
    P = np.asarray(P); T = np.array(T)
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    fn = np.cross(b - a, c - a)
    cen = (a + b + c) / 3.0
    ref = (centres[T[:, 0]] + centres[T[:, 1]] + centres[T[:, 2]]) / 3.0
    flip = np.einsum("ij,ij->i", fn, cen - ref) < 0
    T[flip] = T[flip][:, [0, 2, 1]]
    return T

def loft(rings, bones, uv, name, acc, cap_start=False, cap_end=False, wrap=True, centres=None):
    """rings: (nr, nu, 3). bones: per ring (nr,) or per vertex (nr,nu) or int. uv: (nr,nu,2) or (2,)."""
    rings = np.asarray(rings, float); nr, nu, _ = rings.shape
    P = rings.reshape(-1, 3)
    if centres is None:
        cr = rings.mean(axis=1, keepdims=True)
        centres = np.repeat(cr, nu, axis=1).reshape(-1, 3)
    bones = np.asarray(bones)
    if bones.ndim == 0: B = np.full(nr * nu, int(bones))
    elif bones.ndim == 1: B = np.repeat(bones, nu)
    else: B = bones.reshape(-1)
    uv = np.asarray(uv, float)
    UV = np.tile(uv, (nr * nu, 1)) if uv.ndim == 1 else uv.reshape(-1, 2)
    T = orient_out(P, grid_tris(nr, nu, wrap), centres)
    axis = normalize(rings[-1].mean(axis=0) - rings[0].mean(axis=0))
    extraP = []; extraUV = []; extraB = []; extraT = []
    def cap(ring_idx, direction):
        ci = len(P) + len(extraP)
        extraP.append(rings[ring_idx].mean(axis=0)); extraUV.append(UV[ring_idx * nu]); extraB.append(B[ring_idx * nu])
        for k in range(nu if wrap else nu - 1):
            a_ = ring_idx * nu + k; b_ = ring_idx * nu + (k + 1) % nu
            tri = (ci, a_, b_)
            pa, pb, pc = (extraP[-1], P[a_], P[b_])
            if np.dot(np.cross(pb - pa, pc - pa), direction) < 0: tri = (ci, b_, a_)
            extraT.append(tri)
    if cap_start: cap(0, -axis)
    if cap_end: cap(nr - 1, axis)
    if extraP:
        P = np.vstack([P, np.array(extraP)]); UV = np.vstack([UV, np.array(extraUV)]); B = np.concatenate([B, np.array(extraB)])
        T = np.vstack([T, np.array(extraT)])
    acc.add(P, T, UV, B, name)

# ----------------------------------------------------------------------------------------------
# skeleton: (name, parent, rest pivot x, y, z)   - parents always come before their children
# ----------------------------------------------------------------------------------------------
BONES = [
    ("root",     -1, (0.000, 0.780, 0.000)),   # 0  hips; translates (Y only) and rotates the whole body
    ("spine",     0, (0.000, 0.860, 0.000)),   # 1
    ("chest",     1, (0.000, 0.990, 0.000)),   # 2
    ("neck",      2, (0.000, 1.130, 0.000)),   # 3
    ("head",      3, (0.000, 1.200, 0.005)),   # 4
    ("pigL_a",    4, (-0.118, 1.275, 0.035)),  # 5  twin tail, left (her left = -X)
    ("pigL_b",    5, (-0.134, 1.150, 0.045)),  # 6
    ("pigR_a",    4, (0.118, 1.275, 0.035)),   # 7
    ("pigR_b",    7, (0.134, 1.150, 0.045)),   # 8
    ("armL_up",   2, (-0.150, 1.085, 0.000)),  # 9
    ("armL_lo",   9, (-0.185, 0.825, 0.000)),  # 10
    ("handL",    10, (-0.205, 0.585, 0.005)),  # 11
    ("armR_up",   2, (0.150, 1.085, 0.000)),   # 12
    ("armR_lo",  12, (0.185, 0.825, 0.000)),   # 13
    ("handR",    13, (0.205, 0.585, 0.005)),   # 14
    ("thighL",    0, (-0.078, 0.740, 0.000)),  # 15
    ("shinL",    15, (-0.082, 0.400, 0.000)),  # 16
    ("footL",    16, (-0.085, 0.085, 0.000)),  # 17
    ("thighR",    0, (0.078, 0.740, 0.000)),   # 18
    ("shinR",    18, (0.082, 0.400, 0.000)),   # 19
    ("footR",    19, (0.085, 0.085, 0.000)),   # 20
    ("skirtF",    0, (0.000, 0.800, 0.000)),   # 21 skirt panels swing about the waist
    ("skirtL",    0, (0.000, 0.800, 0.000)),   # 22
    ("skirtB",    0, (0.000, 0.800, 0.000)),   # 23
    ("skirtR",    0, (0.000, 0.800, 0.000)),   # 24
    ("tie",       2, (0.000, 1.070, -0.075)),  # 25 ribbon tails
]
BI = {b[0]: i for i, b in enumerate(BONES)}
NB = len(BONES)
assert NB <= 32

# ----------------------------------------------------------------------------------------------
# texture atlas layout (256 x 256, 8-bit palette)
#   face      x 0..127   y 0..127      painted face, planar projection of the head front
#   hair cap  x 128..191 y 0..63       vertical ramp: u const, v = height on the hair cap  (angel ring)
#   hair tail x 192..255 y 0..63       u = across the strand, v = along it
#   swatches  y 128..255, 8x8 px cells: flat colours; UV = cell centre
# ----------------------------------------------------------------------------------------------
TEX = 256
FACE_Y_TOP, FACE_Y_BOT = 1.41, 1.20      # head heights covered by the face square
FACE_HALF_W = 0.105

def face_uv(x, y):
    px = (FACE_HALF_W - x) / (2 * FACE_HALF_W) * 124 + 2        # +x (her right) is the viewer's left -> image left
    py = (FACE_Y_TOP - y) / (FACE_Y_TOP - FACE_Y_BOT) * 124 + 2
    px = np.clip(px, 2, 126); py = np.clip(py, 2, 126)
    return np.stack([px / TEX, py / TEX], axis=-1)

SWATCHES = [
    ("skin", SKIN), ("skin_shade", (236, 196, 172)), ("blouse", (248, 246, 240)), ("cuff", (240, 238, 232)),
    ("ribbon", (198, 44, 50)), ("ribbon_dark", (150, 30, 38)), ("skirt", (48, 76, 140)), ("skirt_dark", (36, 58, 112)),
    ("sock", (244, 244, 240)), ("sock_band", (48, 76, 140)), ("shoe", (84, 48, 38)), ("sole", (44, 30, 28)),
    ("bow", (240, 128, 44)), ("bow_dark", (196, 90, 24)), ("button", (228, 218, 196)), ("lip", (232, 132, 128)),
]
SW_INDEX = {n: i for i, (n, _) in enumerate(SWATCHES)}
def swatch_uv(name):
    i = SW_INDEX[name]; c, r = i % 32, i // 32
    return np.array([(c * 8 + 4) / TEX, (128 + r * 8 + 4) / TEX])

HAIR_CAP_V0, HAIR_CAP_V1 = 1.50, 1.15   # heights mapped to v=0..1 of the cap ramp
def hair_cap_uv(y):
    t = np.clip((HAIR_CAP_V0 - y) / (HAIR_CAP_V0 - HAIR_CAP_V1), 0, 1)
    return np.stack([np.full_like(t, 160 / TEX), (2 + t * 60) / TEX], axis=-1)

def hair_tail_uv(across, along):
    """across, along in 0..1"""
    across = np.clip(across, 0, 1); along = np.clip(along, 0, 1)
    return np.stack([(194 + across * 60) / TEX, (2 + along * 60) / TEX], axis=-1)

def _mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))

def paint_hair_ramps(img):
    px = img.load()
    # cap ramp (top = crown). two-step cel highlight band, darker towards the hem
    stops = [(0.00, HAIR_SHADE), (0.10, HAIR_SHADE), (0.11, HAIR_BASE), (0.22, HAIR_BASE), (0.23, HAIR_LIGHT), (0.30, HAIR_LIGHT),
             (0.31, _mix(HAIR_LIGHT, HAIR_BASE, 0.5)), (0.36, _mix(HAIR_LIGHT, HAIR_BASE, 0.5)), (0.37, HAIR_BASE),
             (0.70, HAIR_BASE), (0.71, HAIR_SHADE), (1.00, _mix(HAIR_SHADE, (70, 26, 20), 0.6))]
    for y in range(64):
        t = y / 63.0
        col = stops[0][1]
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t0 <= t <= t1:
                col = c0 if t1 - t0 < 0.015 else _mix(c0, c1, (t - t0) / (t1 - t0)); break
        for x in range(128, 192): px[x, y] = col
    # tail strands: u across (stripe highlight on the lit side), v along (darker at the tip)
    for y in range(64):
        tv = y / 63.0
        for x in range(192, 256):
            tu = (x - 192) / 63.0
            base = HAIR_BASE
            if tu > 0.62 and tu < 0.84 and 0.05 < tv < 0.85: base = HAIR_LIGHT
            elif tu > 0.84: base = HAIR_SHADE
            if tv > 0.80: base = _mix(base, HAIR_SHADE, min(1, (tv - 0.80) / 0.2))
            px[x, y] = base

def paint_face(size=128, ss=4):
    from PIL import ImageChops
    W = size * ss
    img = Image.new("RGBA", (W, W), SKIN + (255,))
    def P(x, y):   # metres -> supersampled pixel
        return ((FACE_HALF_W - x) / (2 * FACE_HALF_W) * 124 + 2) * ss, ((FACE_Y_TOP - y) / (FACE_Y_TOP - FACE_Y_BOT) * 124 + 2) * ss
    def pts(arr): return [P(x, y) for x, y in arr]
    def layer(): return Image.new("RGBA", (W, W), (0, 0, 0, 0))
    def stroke(d, poly, w0, w1, col):
        """variable-width stroke along polyline (metres), widths in metres"""
        n = len(poly)
        left = []; right = []
        for i, (x, y) in enumerate(poly):
            a = poly[max(i - 1, 0)]; b = poly[min(i + 1, n - 1)]
            tx, ty = b[0] - a[0], b[1] - a[1]; l = math.hypot(tx, ty) or 1
            nx, ny = -ty / l, tx / l
            w = lerp(w0, w1, i / max(n - 1, 1)) * 0.5
            left.append((x + nx * w, y + ny * w)); right.append((x - nx * w, y - ny * w))
        d.polygon(pts(left + right[::-1]), fill=col)
        for (x, y) in (poly[0], poly[-1]):
            r = (w0 if (x, y) == poly[0] else w1) * 0.5
            cx, cy = P(x, y); rr = r * (2 * 124 / (2 * FACE_HALF_W) / 2) * ss / 1.0
            d.ellipse([cx - r * 600 * ss / 4 * 0.5 * 2, cy - r * 600 * ss / 4 * 0.5 * 2, cx + r * 600 * ss / 4 * 0.5 * 2, cy + r * 600 * ss / 4 * 0.5 * 2], fill=col)
    def ell(cx, cy, rx, ry, rot=0.0, n=64, ex=2.0):
        out = []
        for k in range(n):
            t = 2 * math.pi * k / n
            c, s = math.cos(t), math.sin(t)
            x = rx * math.copysign(abs(c) ** (2 / ex), c); y = ry * math.copysign(abs(s) ** (2 / ex), s)
            xr = x * math.cos(rot) - y * math.sin(rot); yr = x * math.sin(rot) + y * math.cos(rot)
            out.append((cx + xr, cy + yr))
        return out
    px_per_m = 124 / (2 * FACE_HALF_W) * ss
    # ---- blush (soft)
    bl = Image.new("RGBA", (W, W), (240, 138, 140, 0)); bd = ImageDraw.Draw(bl)
    for s in (-1, 1):
        bd.polygon(pts(ell(s * 0.064, 1.280, 0.027, 0.0135)), fill=(240, 138, 140, 150))
    bl = bl.filter(ImageFilter.GaussianBlur(2.2 * ss))
    img = Image.alpha_composite(img, bl)
    d = ImageDraw.Draw(img)
    for s in (-1, 1):
        cx, cy = s * 0.0475, 1.3205
        rot = -s * math.radians(-7)          # outer corner a little lower (gentle droop)
        # eye aperture mask
        outline = ell(cx, cy, 0.0295, 0.0345, rot, 80, 2.35)
        m = Image.new("L", (W, W), 0); ImageDraw.Draw(m).polygon(pts(outline), fill=255)
        ly = layer(); ld = ImageDraw.Draw(ly)
        ld.polygon(pts(outline), fill=(255, 250, 244, 255))
        # upper-lid shadow on the white
        ld.polygon(pts(ell(cx, cy + 0.012, 0.031, 0.0345, rot, 80, 2.35)), fill=(226, 218, 226, 255))
        ld.polygon(pts(ell(cx, cy - 0.0015, 0.031, 0.034, rot, 80, 2.35)), fill=(255, 250, 244, 255)) if False else None
        # iris with a cel-shaded vertical gradient
        ir = 0.0262; icx, icy = cx - s * 0.0012, cy - 0.0025
        iris = layer(); idr = ImageDraw.Draw(iris)
        bands = [(0.00, (22, 30, 60)), (0.30, (30, 52, 104)), (0.52, (52, 98, 160)), (0.74, (96, 158, 204)), (0.90, (150, 206, 228))]
        for yy in range(int(-ir * 1.05 * px_per_m), int(ir * 1.05 * px_per_m)):
            t = (yy / px_per_m + ir) / (2 * ir)
            col = bands[0][1]
            for (tb, cb), (tb2, cb2) in zip(bands, bands[1:]):
                if tb <= t <= tb2: col = _mix(cb, cb2, (t - tb) / (tb2 - tb)); break
            if t > bands[-1][0]: col = bands[-1][1]
            cxp, cyp = P(icx, icy)
            idr.line([(cxp - ir * px_per_m * 1.1, cyp + yy), (cxp + ir * px_per_m * 1.1, cyp + yy)], fill=col + (255,), width=2)
        im = Image.new("L", (W, W), 0); ImageDraw.Draw(im).polygon(pts(ell(icx, icy, ir, ir * 1.04, 0, 60)), fill=255)
        iris.putalpha(ImageChops.multiply(iris.getchannel("A"), im))
        ly = Image.alpha_composite(ly, iris)
        ld = ImageDraw.Draw(ly)
        ld.polygon(pts(ell(icx, icy - 0.0035, 0.0112, 0.0125, 0, 40)), fill=(14, 16, 32, 255))                       # pupil
        ld.line(pts(ell(icx, icy, ir, ir * 1.04, 0, 60) + [ell(icx, icy, ir, ir * 1.04, 0, 60)[0]]), fill=(18, 22, 46, 255), width=int(0.0018 * px_per_m))
        ld.polygon(pts(ell(icx - s * 0.0075, icy + 0.0125, 0.0082, 0.0092, 0, 40)), fill=(255, 255, 255, 255))     # big highlight
        ld.polygon(pts(ell(icx + s * 0.0100, icy - 0.0105, 0.0036, 0.0036, 0, 24)), fill=(255, 255, 255, 235))     # small highlight
        ld.polygon(pts(ell(icx + s * 0.0035, icy + 0.0185, 0.0022, 0.0022, 0, 16)), fill=(255, 255, 255, 220))
        ly.putalpha(ImageChops.multiply(ly.getchannel("A"), m))
        img = Image.alpha_composite(img, ly)
        d = ImageDraw.Draw(img)
        # upper lid: thick, heavier towards the outer corner, flicking up past it; plus lashes
        top = [p for p in outline]
        # take the upper half, ordered from inner to outer corner
        rr = [(x - cx, y - cy) for x, y in top]
        up = sorted([(x, y) for x, y in rr if y > -0.004 * 0 + 0.0 - 0.0 and True], key=lambda p: p[0] * s * -1)
        upper = sorted([(x, y) for x, y in rr if y >= -0.002], key=lambda p: -p[0] * s)   # inner (towards nose) first
        upper = [(cx + x, cy + y) for x, y in upper]
        stroke(d, upper, 0.0030, 0.0072, INK + (255,))
        ox, oy = upper[-1]
        stroke(d, [(ox, oy), (ox + s * 0.0045, oy + 0.0025), (ox + s * 0.0100, oy + 0.0075)], 0.0050, 0.0012, INK + (255,))
        for k, (dx, dy, ln) in enumerate([(0.0, 0.0, 0.0), (0.004, 0.0075, 0.0105), (0.0085, 0.0045, 0.0100)]):
            if k == 0: continue
            bx, by = upper[-1 - 2 * k][0], upper[-1 - 2 * k][1]
            stroke(d, [(bx, by), (bx + s * dx * 0.7, by + 0.0035), (bx + s * (dx + 0.002), by + ln)], 0.0030, 0.0008, INK + (255,))
        # crease and lower lid
        crease = [(cx + s * (-0.021 + 0.0105 * k / 8.0 * 4), cy + 0.0405 - 0.0004 * (k - 4) ** 2 - 0.0) for k in range(9)]
        stroke(d, [(c[0], c[1]) for c in crease], 0.0009, 0.0013, (150, 96, 84, 255))
        lower = sorted([(x, y) for x, y in rr if y <= -0.012], key=lambda p: -p[0] * s)
        lower = [(cx + x, cy + y) for x, y in lower]
        if len(lower) > 3: stroke(d, lower, 0.0016, 0.0010, (150, 92, 84, 255))
        # brow
        bro = [(s * (0.022 + 0.0545 * k / 9.0), 1.3755 + 0.0115 * math.sin(math.pi * (k / 9.0) ** 0.9) - 0.0045 * (k / 9.0) ** 2) for k in range(10)]
        stroke(d, bro, 0.0016, 0.0026, HAIR_SHADE + (255,))
        stroke(d, bro[3:], 0.0026, 0.0010, HAIR_SHADE + (255,))
    # nose: two tiny nostril marks and a faint bridge shadow
    for s in (-1, 1):
        d.polygon(pts(ell(s * 0.0048, 1.2845, 0.0019, 0.0014, 0, 16)), fill=(176, 106, 94, 255))
    stroke(d, [(0.0, 1.3010), (-0.0008, 1.2900), (0.0, 1.2870)], 0.0022, 0.0010, (236, 196, 172, 255))
    # mouth: small, softly smiling
    stroke(d, [(-0.0125, 1.2475), (-0.0055, 1.2445), (0.0, 1.2440), (0.0055, 1.2445), (0.0125, 1.2475)], 0.0014, 0.0014, (146, 62, 58, 255))
    d.polygon(pts(ell(0.0, 1.2385, 0.0082, 0.0034, 0, 24)), fill=(236, 140, 136, 255))
    stroke(d, [(-0.0125, 1.2475), (-0.0140, 1.2492)], 0.0012, 0.0008, (146, 62, 58, 255))
    stroke(d, [(0.0125, 1.2475), (0.0140, 1.2492)], 0.0012, 0.0008, (146, 62, 58, 255))
    out = img.resize((size, size), Image.LANCZOS)
    return out.convert("RGB")

def build_texture(path):
    img = Image.new("RGB", (TEX, TEX), SKIN)
    img.paste(paint_face(), (0, 0))
    paint_hair_ramps(img)
    px = img.load()
    for i, (n, c) in enumerate(SWATCHES):
        cx, cy = (i % 32) * 8, 128 + (i // 32) * 8
        for y in range(8):
            for x in range(8): px[cx + x, cy + y] = c
    # unused texels get the skin colour so bilinear taps never pull in odd colours
    q = img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q.save(path, optimize=True)
    return img, q


# ----------------------------------------------------------------------------------------------
# geometry helpers
# ----------------------------------------------------------------------------------------------
def superell(n, ex):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    c, s = np.cos(t), np.sin(t)
    return np.copysign(np.abs(s) ** (2 / ex), s), np.copysign(np.abs(c) ** (2 / ex), c)   # (x factor, z factor); t=0 -> +z? see use

def frame_along(path):
    """tangent and a stable (side, up) frame per path point; 'up' starts as world Z-ish for vertical paths"""
    path = np.asarray(path, float)
    T = np.gradient(path, axis=0); T = normalize(T)
    ref = np.array([0.0, 0.0, -1.0])
    S = np.cross(T, ref); S = normalize(S)
    Un = normalize(np.cross(S, T))
    return T, S, Un

def sweep(path, radii, nu, bones, uvfn, name, acc, cap_start=False, cap_end=False, flat=None, ref=None, ex=2.0):
    """tube along path. radii: (n,) or (n,2) (side radius, depth radius). uvfn(i, k, nu, ang)->(u,v)."""
    path = np.asarray(path, float); n = len(path)
    radii = np.asarray(radii, float)
    if radii.ndim == 1: radii = np.stack([radii, radii], axis=1)
    T = normalize(np.gradient(path, axis=0))
    r = np.array([0.0, 0.0, -1.0]) if ref is None else np.asarray(ref, float)
    rings = []
    S_prev = None
    for i in range(n):
        S = np.cross(T[i], r)
        if np.linalg.norm(S) < 1e-4: S = np.cross(T[i], np.array([1.0, 0, 0]))
        S = normalize(S); Uv = normalize(np.cross(S, T[i]))
        ring = []
        for k in range(nu):
            a = 2 * math.pi * k / nu
            c, s = math.cos(a), math.sin(a)
            fc = math.copysign(abs(c) ** (2 / ex), c); fs = math.copysign(abs(s) ** (2 / ex), s)
            ring.append(path[i] + S * radii[i, 0] * fs + Uv * radii[i, 1] * fc)
        rings.append(ring)
    rings = np.array(rings)
    UV = np.zeros((n, nu, 2))
    for i in range(n):
        for k in range(nu):
            UV[i, k] = uvfn(i, k, nu, 2 * math.pi * k / nu)
    centres = np.repeat(path[:, None, :], nu, axis=1).reshape(-1, 3)
    loft(rings, bones, UV, name, acc, cap_start, cap_end, True, centres)
    return rings

def const_uv(name):
    uv = swatch_uv(name)
    return lambda i, k, nu, a: uv

def ellipsoid(c, rx, ry, rz, nu, nv, bone, uv, name, acc, rot=None, ex=2.0):
    """lat-long ellipsoid, poles on the Y axis (rotated by rot)"""
    rings = []
    for j in range(1, nv):
        ph = math.pi * j / nv
        rr = math.sin(ph); yy = math.cos(ph)
        ring = []
        for k in range(nu):
            a = 2 * math.pi * k / nu
            c_, s_ = math.cos(a), math.sin(a)
            fc = math.copysign(abs(c_) ** (2 / ex), c_); fs = math.copysign(abs(s_) ** (2 / ex), s_)
            ring.append((rx * rr * fs, ry * yy, rz * rr * fc))
        rings.append(ring)
    rings = np.array(rings)
    if rot is not None: rings = rings @ np.asarray(rot).T
    rings = rings + np.asarray(c)
    uvv = np.asarray(uv, float)
    loft(rings, bone, uvv, name, acc, cap_start=True, cap_end=True, wrap=True)

# ----------------------------------------------------------------------------------------------
# head
# ----------------------------------------------------------------------------------------------
HY = [1.205, 1.215, 1.230, 1.250, 1.280, 1.310, 1.340, 1.380, 1.420, 1.450, 1.470, 1.485, 1.490]
HW = [0.012, 0.032, 0.054, 0.072, 0.086, 0.092, 0.094, 0.0925, 0.087, 0.074, 0.057, 0.031, 0.0]
HZF = [-0.045, -0.063, -0.075, -0.083, -0.0875, -0.0900, -0.0905, -0.0880, -0.080, -0.066, -0.048, -0.025, 0.0]
HZB = [0.012, 0.040, 0.062, 0.078, 0.088, 0.092, 0.093, 0.092, 0.085, 0.070, 0.052, 0.027, 0.0]
head_hw = spline(HY, HW); head_zf = spline(HY, HZF); head_zb = spline(HY, HZB)

def head_point(y, ang, ex=2.5, grow=0.0):
    """point on the head surface at height y, angle ang (0 = front (-Z), +ang towards +X)"""
    hw = head_hw(y) + grow; zf = head_zf(y) - grow; zb = head_zb(y) + grow
    zc = (zf + zb) / 2; hd = (zb - zf) / 2
    c, s = math.cos(ang), math.sin(ang)
    x = hw * math.copysign(abs(s) ** (2 / ex), s)
    z = zc - hd * math.copysign(abs(c) ** (2 / ex), c)
    return np.array([x, y, z])

def build_head(acc):
    nu = dcount(40); ys = np.linspace(1.205, 1.489, dcount(26))
    rings = []
    for y in ys:
        ring = []
        for k in range(nu):
            a = 2 * math.pi * k / nu
            p = head_point(float(y), a)
            if p[2] < head_zf(y) * 0.55:       # nose tip and chin
                nose = 0.0068 * math.exp(-((p[0] / 0.0085) ** 2 + ((y - 1.2885) / 0.010) ** 2))
                chin = 0.0035 * math.exp(-((p[0] / 0.014) ** 2 + ((y - 1.213) / 0.011) ** 2))
                p[2] -= nose + chin
            ring.append(p)
        rings.append(ring)
    rings = np.array(rings)
    nr = len(ys)
    UV = np.zeros((nr, nu, 2))
    for i in range(nr):
        for k in range(nu):
            UV[i, k] = face_uv(rings[i, k, 0], rings[i, k, 1])
    centres = np.array([[[0, ys[i], (head_zf(ys[i]) + head_zb(ys[i])) / 2]] * nu for i in range(nr)]).reshape(-1, 3)
    P = rings.reshape(-1, 3)
    T = orient_out(P, grid_tris(nr, nu, True), centres)
    # drop what the hair always hides (top of the skull, back of the head)
    cen = P[T].mean(axis=1)
    keep = ~((cen[:, 1] > 1.405) | ((cen[:, 1] > 1.285) & (cen[:, 2] > 0.015)))
    T = T[keep]
    used = np.unique(T); remap = -np.ones(len(P), int); remap[used] = np.arange(len(used))
    acc.add(P[used], remap[T], UV.reshape(-1, 2)[used], np.full(len(used), BI["head"]), "head")

# ----------------------------------------------------------------------------------------------
# forward kinematics exactly as AMG_ModelAnim.cpp does it, plus a small software renderer (preview only)
# ----------------------------------------------------------------------------------------------
def bone_matrices(rots):
    """rots: {bone index: quaternion xyzw}. M_q = parent * T(p) R T(-p), pivots = rest pivots."""
    M = [None] * NB
    for q in range(NB):
        p = np.array(BONES[q][2]); R = quat_to_mat(rots.get(q, np.array([0, 0, 0, 1.0])))
        m = np.eye(4); m[:3, :3] = R; m[:3, 3] = p - R @ p
        par = BONES[q][1]
        M[q] = m if par < 0 else M[par] @ m
    return M

def skin(P, N, B, rots, root_dy=0.0):
    M = bone_matrices(rots)
    Ps = np.empty_like(P); Ns = np.empty_like(N)
    for q in range(NB):
        sel = B == q
        if not sel.any(): continue
        m = M[q]
        Ps[sel] = P[sel] @ m[:3, :3].T + m[:3, 3]; Ns[sel] = N[sel] @ m[:3, :3].T
    Ps[:, 1] += root_dy
    return Ps, Ns

def raster(Ps, Ns, UV, T, tex, view, size=(420, 600), outline=0.0, light=(0.35, 0.55, -0.75), bg=(236, 226, 214), cull=True):
    """view: dict(yaw, pitch, target, dist, fov). simple perspective, z-buffer, lambert + ambient, nearest texture."""
    Wd, Hd = size
    yaw, pitch, tgt, dist, fov = view["yaw"], view["pitch"], np.array(view["target"], float), view["dist"], view["fov"]
    cam = tgt + dist * np.array([math.sin(yaw) * math.cos(pitch), math.sin(pitch), -math.cos(yaw) * math.cos(pitch)])
    # camera looks from 'cam' at 'tgt'
    fwd = normalize(tgt - cam); right = normalize(np.cross(fwd, [0, 1, 0])); up = np.cross(right, fwd)
    f = 0.5 * Hd / math.tan(math.radians(fov) / 2)
    img = np.zeros((Hd, Wd, 3), float); img[:] = bg
    zb = np.full((Hd, Wd), 1e9)
    L = normalize(np.array(light))
    tex = np.asarray(tex.convert("RGB"), float)
    th, tw = tex.shape[:2]
    def proj(P):
        d = P - cam
        x = d @ right; y = d @ up; z = d @ fwd
        return np.stack([Wd / 2 + f * x / z, Hd / 2 - f * y / z, z], axis=1)
    def draw(P, N, T, shade, outlinepass):
        S = proj(P)
        for t in T:
            a, b, c = S[t[0]], S[t[1]], S[t[2]]
            if a[2] < 0.1 or b[2] < 0.1 or c[2] < 0.1: continue
            area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            front = area < 0          # y flipped: CCW in 3D (right-handed, y up) becomes negative here
            if outlinepass:
                if front: continue
            elif cull and not front: continue
            if abs(area) < 1e-9: continue
            x0 = int(max(min(a[0], b[0], c[0]), 0)); x1 = int(min(max(a[0], b[0], c[0]) + 1, Wd - 1))
            y0 = int(max(min(a[1], b[1], c[1]), 0)); y1 = int(min(max(a[1], b[1], c[1]) + 1, Hd - 1))
            if x1 < x0 or y1 < y0: continue
            xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            w0 = ((b[0] - xs) * (c[1] - ys) - (b[1] - ys) * (c[0] - xs)) / area
            w1 = ((c[0] - xs) * (a[1] - ys) - (c[1] - ys) * (a[0] - xs)) / area
            w2 = 1 - w0 - w1
            m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not m.any(): continue
            z = w0 * a[2] + w1 * b[2] + w2 * c[2]
            sub = zb[y0:y1 + 1, x0:x1 + 1]
            m &= z < sub
            if not m.any(): continue
            sub[m] = z[m]
            if outlinepass:
                img[y0:y1 + 1, x0:x1 + 1][m] = INK
                continue
            u = w0 * UV[t[0], 0] + w1 * UV[t[1], 0] + w2 * UV[t[2], 0]
            v = w0 * UV[t[0], 1] + w1 * UV[t[1], 1] + w2 * UV[t[2], 1]
            tx = (np.mod(u, 1.0) * tw).astype(int).clip(0, tw - 1); ty = (np.mod(v, 1.0) * th).astype(int).clip(0, th - 1)
            col = tex[ty, tx]
            n = w0[..., None] * N[t[0]] + w1[..., None] * N[t[1]] + w2[..., None] * N[t[2]]
            n = n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9)
            lam = np.clip(n @ L, 0, 1)
            light_v = 0.52 + 0.55 * lam
            img[y0:y1 + 1, x0:x1 + 1][m] = (col * light_v[..., None])[m].clip(0, 255)
    if outline > 0:
        draw(Ps + Ns * outline, Ns, T, False, True)
    draw(Ps, Ns, T, True, False)
    return Image.fromarray(img.clip(0, 255).astype(np.uint8))


# ----------------------------------------------------------------------------------------------
# hair: one shell over the skull (bangs with pointed locks, side locks, bob hem), twin tails, hair ribbons
# ----------------------------------------------------------------------------------------------
HH_Y  = [1.13, 1.17, 1.21, 1.25, 1.29, 1.33, 1.37, 1.41, 1.45, 1.47, 1.485, 1.50]
HH_W  = [0.074, 0.092, 0.102, 0.108, 0.109, 0.111, 0.110, 0.106, 0.092, 0.074, 0.048, 0.0]
HH_ZF = [-0.030, -0.040, -0.070, -0.095, -0.104, -0.106, -0.108, -0.103, -0.092, -0.074, -0.050, 0.0]
HH_ZB = [0.058, 0.084, 0.102, 0.109, 0.111, 0.112, 0.111, 0.106, 0.094, 0.075, 0.050, 0.0]
hh_w = spline(HH_Y, HH_W); hh_zf = spline(HH_Y, HH_ZF); hh_zb = spline(HH_Y, HH_ZB)

def hair_point(y, ang, ex=2.5):
    hw = float(hh_w(y)); zf = float(hh_zf(y)); zb = float(hh_zb(y))
    zc = (zf + zb) / 2; hd = (zb - zf) / 2
    c, s = math.cos(ang), math.sin(ang)
    return np.array([hw * math.copysign(abs(s) ** (2 / ex), s), y, zc - hd * math.copysign(abs(c) ** (2 / ex), c)])

LOW_PTS = [(0, None), (40, 1.385), (47, 1.350), (55, 1.270), (62, 1.205), (66, 1.222), (72, 1.200), (95, 1.185), (130, 1.165), (180, 1.160)]
def hair_low(a_deg, rngs):
    a = abs(a_deg)
    if a <= 42.0:
        # bangs: pointed locks, ~13 degrees per lock, tips lower, varied
        k = int(a // 13.0)
        ph = (a % 13.0) / 13.0
        tri = abs(ph - 0.5) * 2.0            # 1 in the valley, 0 at the tip
        tip = 1.352 + rngs[k % len(rngs)] * 0.020
        return tip + (0.040 + rngs[(k + 3) % len(rngs)] * 0.006) * tri ** 0.9
    xs = [p[0] for p in LOW_PTS[1:]]; ys = [p[1] for p in LOW_PTS[1:]]
    return float(np.interp(a, xs, ys))

def build_hair(acc):
    rngs = [0.9, 0.2, 0.7, 0.0, 0.5, 0.8, 0.3, 0.6]
    angs = []
    a = -180.0
    while a < 180.0:
        angs.append(a)
        a += (3.6 if abs(a) < 48 else 7.5 if abs(a) < 110 else 12.0)
    nu = len(angs); ns = dcount(11)
    rings = []; uvs = []
    for r in range(ns + 1):
        s = r / ns
        ring = []; uvr = []
        for a in angs:
            yl = hair_low(a, rngs); yt = 1.494
            y = yl + (yt - yl) * (s ** 0.8)
            p = hair_point(y, math.radians(a))
            ring.append(p); uvr.append(hair_cap_uv(np.array([p[1]]))[0])
        rings.append(ring); uvs.append(uvr)
    # thickness rim: one ring pulled inwards at the hem so the shell is closed
    rim = []; uvr = []
    for a, p in zip(angs, rings[0]):
        q = np.array([p[0] * 0.80, p[1] + 0.012, (p[2] - 0.003) * 0.80 + 0.003]); rim.append(q); uvr.append(uvs[0][0])
    rings = [rim] + rings; uvs = [uvr] + uvs
    # the crown ring is collapsed on purpose: cap it
    loft(np.array(rings), BI["head"], np.array(uvs), "hair_cap", acc, cap_start=False, cap_end=True, wrap=True)

def build_pigtails(acc):
    for sx, ba, bb in ((-1, BI["pigL_a"], BI["pigL_b"]), (1, BI["pigR_a"], BI["pigR_b"])):
        ctrl = np.array([(0.112, 1.262, 0.038), (0.130, 1.225, 0.050), (0.146, 1.170, 0.064), (0.156, 1.115, 0.076), (0.160, 1.070, 0.084), (0.160, 1.030, 0.088)])
        ctrl[:, 0] *= sx
        n = dcount(16)
        t = np.linspace(0, 1, n)
        idx = np.linspace(0, 1, len(ctrl))
        path = np.stack([spline(idx, ctrl[:, k])(t) for k in range(3)], axis=1)
        rad = spline([0, 0.10, 0.20, 0.35, 0.55, 0.75, 0.90, 1.0], [0.0225, 0.0235, 0.0205, 0.028, 0.040, 0.046, 0.036, 0.006])(t)
        bones = np.where(t < 0.45, ba, bb)
        def uvf(i, k, nu, ang, n=n): return hair_tail_uv(0.5 + 0.5 * math.cos(ang), i / (n - 1))
        sweep(path, np.stack([rad * 1.05, rad], axis=1), dcount(10, 6), bones, uvf, "pigtail", acc, cap_start=False, cap_end=True)
        # hair ribbon: a short fat band round the root of the tail, plus a small bow on the outer side
        bt = np.linspace(0.07, 0.25, 3)
        bpath = np.stack([spline(idx, ctrl[:, k])(bt) for k in range(3)], axis=1)
        sweep(bpath, np.full(3, 0.0305)[:len(bpath)] if False else np.full(len(bpath), 0.0305), dcount(10, 6), ba, const_uv("bow"), "hair_band", acc, cap_start=True, cap_end=True)
        p = bpath[1]
        ellipsoid(p + np.array([sx * 0.026, 0.0, -0.010]), 0.013, 0.014, 0.014, 8, 5, ba, swatch_uv("bow"), "bow_knot", acc)
        for k, (dz, dx) in enumerate(((-0.012, 0.010), (0.004, 0.014))):
            tp = np.array([p + np.array([sx * 0.030, -0.006, dz]), p + np.array([sx * (0.034 + dx), -0.034, dz * 1.6]), p + np.array([sx * (0.036 + dx * 1.4), -0.062, dz * 2.2])])
            sweep(tp, [(0.0075, 0.0030), (0.0115, 0.0030), (0.0095, 0.0030)], 8, ba, const_uv("bow_dark"), "bow_tail", acc, cap_end=True, ref=np.array([0.0, 0.0, -1.0]))

# ----------------------------------------------------------------------------------------------
# body: neck, blouse torso, collar, tie, skirt, arms, hands, legs, shoes
# ----------------------------------------------------------------------------------------------
def ring_xz(y, hx, hz, zc, nu, ex=2.2):
    out = []
    for k in range(nu):
        a = 2 * math.pi * k / nu
        c, s = math.cos(a), math.sin(a)
        out.append((hx * math.copysign(abs(s) ** (2 / ex), s), y, zc - hz * math.copysign(abs(c) ** (2 / ex), c)))
    return out

def build_neck(acc):
    ys = np.linspace(1.105, 1.225, 5)
    path = np.array([(0.0, y, 0.004 - 0.004 * (y - 1.1)) for y in ys])
    rad = [0.040, 0.037, 0.035, 0.035, 0.037]
    sweep(path, rad, dcount(14, 8), BI["neck"], const_uv("skin"), "neck", acc, cap_start=False, cap_end=False)

def build_torso(acc):
    nu = dcount(28, 12)
    rows = [  # y, hx, hz, zc, bone
        (0.760, 0.122, 0.082, 0.000, "root"), (0.800, 0.115, 0.078, 0.000, "root"),
        (0.840, 0.106, 0.072, 0.000, "spine"), (0.890, 0.101, 0.070, 0.000, "spine"), (0.930, 0.105, 0.072, 0.000, "spine"),
        (0.970, 0.115, 0.078, -0.004, "chest"), (1.010, 0.124, 0.083, -0.008, "chest"), (1.050, 0.135, 0.082, -0.004, "chest"),
        (1.080, 0.146, 0.076, 0.000, "chest"), (1.100, 0.138, 0.066, 0.002, "chest"), (1.120, 0.100, 0.056, 0.004, "chest"),
        (1.138, 0.052, 0.048, 0.004, "chest"),
    ]
    rings = np.array([ring_xz(y, hx, hz, zc, nu) for (y, hx, hz, zc, _) in rows])
    bones = np.array([BI[b] for (*_, b) in rows])
    loft(rings, bones, swatch_uv("blouse"), "torso", acc, cap_start=True, cap_end=True)

def build_collar(acc):
    uv = const_uv("blouse")
    for sx in (-1, 1):
        # a flat pointed wing lying on the chest, from the back of the neck round to the front, tip pointing down
        ctrl = np.array([(0.030, 1.150, 0.050), (0.072, 1.135, 0.030), (0.090, 1.112, -0.020), (0.078, 1.075, -0.066), (0.058, 1.030, -0.092)])
        ctrl[:, 0] *= sx
        t = np.linspace(0, 1, dcount(9, 5)); idx = np.linspace(0, 1, len(ctrl))
        path = np.stack([spline(idx, ctrl[:, k])(t) for k in range(3)], axis=1)
        wid = spline([0, 0.2, 0.5, 0.8, 1.0], [0.020, 0.030, 0.034, 0.022, 0.0035])(t)
        # frame: 'ref' = away from the torso axis so the sheet lies flat on the shoulder / chest
        centre = np.array([0.0, 1.0, 0.0])
        T = normalize(np.gradient(path, axis=0))
        rings = []
        for i in range(len(t)):
            out = normalize(path[i] - np.array([0.0, path[i][1] - 0.02, 0.0]))
            S = normalize(np.cross(T[i], out)); U = normalize(np.cross(S, T[i]))
            r = []
            for k in range(8):
                a = 2 * math.pi * k / 8
                r.append(path[i] + S * wid[i] * math.cos(a) + U * 0.0042 * math.sin(a) + out * 0.0)
            rings.append(r)
        rings = np.array(rings)
        cen = np.repeat(path[:, None, :], 8, axis=1).reshape(-1, 3)
        loft(rings, BI["chest"], np.tile(swatch_uv("blouse"), (len(t), 8, 1)), "collar", acc, cap_start=True, cap_end=True, centres=cen)

def build_tie(acc):
    uv = swatch_uv("ribbon")
    ellipsoid((0.0, 1.082, -0.085), 0.013, 0.012, 0.011, 10, 6, BI["chest"], uv, "tie_knot", acc)
    for sx in (-1, 1):
        ellipsoid((sx * 0.031, 1.092, -0.082), 0.027, 0.013, 0.007, 8, 5, BI["chest"], uv, "tie_loop", acc, rot=rot_z(math.radians(sx * 18)))
        # tail: a flat ribbon hanging down the chest
        path = np.array([(sx * 0.008, 1.068, -0.086), (sx * 0.016, 1.030, -0.092), (sx * 0.022, 0.990, -0.094), (sx * 0.026, 0.955, -0.092)])
        rad = np.array([(0.011, 0.0030), (0.014, 0.0030), (0.016, 0.0030), (0.010, 0.0030)])
        sweep(path, rad, 8, BI["tie"], const_uv("ribbon_dark"), "tie_tail", acc, cap_end=True, ref=np.array([0.0, 0.0, -1.0]))

def build_skirt(acc):
    nc = 64; pleats = 16
    ys = np.linspace(0.805, 0.465, dcount(7, 4))
    rows = []
    sector_bones = {0: "skirtF", 1: "skirtR", 2: "skirtB", 3: "skirtL"}
    def sector(k):
        a = (k / nc) * 360.0                       # 0 = front, 90 = +X (her right)
        return int(((a + 45.0) % 360.0) // 90.0)
    # sector seams: columns on a boundary stay on the root so no triangle ever touches three bones
    seam = set()
    for k in range(nc):
        if sector(k) != sector((k + 1) % nc): seam.add(k); seam.add((k + 1) % nc)
    rings = []; bones = []; uvs = []
    nr = len(ys)
    for i, y in enumerate(ys):
        t = (y - ys[0]) / (ys[-1] - ys[0])
        hx = lerp(0.128, 0.215, t ** 0.85); hz = lerp(0.090, 0.190, t ** 0.85)
        amp = 0.0 if i == 0 else 0.0125 * smooth(t * 1.6)
        ring = []; br = []; ur = []
        for k in range(nc):
            a = 2 * math.pi * k / nc
            wave = math.cos(a * pleats)
            r = 1.0 + amp / 0.16 * wave
            c, s = math.cos(a), math.sin(a)
            ring.append((hx * r * s, y, -hz * r * c))
            br.append(BI[sector_bones[sector(k)]])
            ur.append(swatch_uv("skirt_dark" if wave < -0.2 and i > 0 else "skirt"))
        rings.append(ring); bones.append(br); uvs.append(ur)
    # hem thickness: tuck the last ring in and up
    last = np.array(rings[-1]); inner = last * np.array([0.93, 1.0, 0.93]) + np.array([0, 0.014, 0])
    rings.append(inner.tolist()); bones.append(bones[-1]); uvs.append(uvs[-1])
    loft(np.array(rings), np.array(bones), np.array(uvs), "skirt", acc, cap_start=False, cap_end=False, wrap=True,
         centres=np.repeat(np.array([[0, 0.7, 0]]), len(rings) * nc, axis=0))
    # waistband
    wp = np.array([(0.0, 0.795, 0.0), (0.0, 0.835, 0.0)])
    sweep(wp, [(0.132, 0.095), (0.128, 0.092)], 28, BI["root"], const_uv("skirt_dark"), "waistband", acc, cap_start=False, cap_end=False, ex=2.2)

def poly_path(pts, counts):
    """resample a polyline by arc length: counts = number of rings per segment (first includes the start point)."""
    out = []
    for i in range(len(pts) - 1):
        a, b = np.array(pts[i]), np.array(pts[i + 1])
        n = counts[i]
        for k in range(n):
            out.append(a + (b - a) * (k / n))
    out.append(np.array(pts[-1]))
    return np.array(out)

def build_arm(acc, sx):
    up = BI["armL_up"] if sx < 0 else BI["armR_up"]; lo = BI["armL_lo"] if sx < 0 else BI["armR_lo"]; hd = BI["handL"] if sx < 0 else BI["handR"]
    S = np.array([sx * 0.150, 1.085, 0.000]); E = np.array([sx * 0.185, 0.825, 0.000]); Wr = np.array([sx * 0.205, 0.585, 0.005])
    n1, n2 = dcount(6, 3), dcount(6, 3)
    seg1 = [S + (E - S) * (k / n1) for k in range(n1)]
    tE = normalize(E - S) * 0.004
    path = np.array(seg1 + [E - tE, E + tE] + [E + (Wr - E) * ((k + 1) / n2) for k in range(1, n2)] + [Wr])
    split = len(seg1) + 1                              # rings [0, split) belong to the upper arm
    u = np.linspace(0, 1, len(path))
    rad = spline([0, 0.10, 0.28, 0.48, 0.52, 0.70, 0.90, 1.0], [0.040, 0.047, 0.042, 0.034, 0.034, 0.033, 0.035, 0.030])(u)
    bones = np.array([up if i < split else lo for i in range(len(path))])
    sweep(path, rad, dcount(14, 8), bones, const_uv("blouse"), "sleeve", acc, cap_start=False, cap_end=True)
    ellipsoid(S + np.array([sx * 0.002, 0.004, 0]), 0.045, 0.040, 0.044, dcount(10, 6), dcount(6, 4), up, swatch_uv("blouse"), "shoulder", acc)
    # cuff + wrist
    tw = normalize(Wr - E)
    cuff = np.array([Wr - tw * 0.042, Wr - tw * 0.012, Wr + tw * 0.004])
    sweep(cuff, [0.0300, 0.0315, 0.0275], dcount(14, 8), lo, const_uv("cuff"), "cuff", acc, cap_start=False, cap_end=True)
    wr = np.array([Wr - tw * 0.020, Wr + tw * 0.012, Wr + tw * 0.030])
    sweep(wr, [0.0165, 0.0165, 0.0175], dcount(10, 6), hd, const_uv("skin"), "wrist", acc, cap_start=True, cap_end=False)
    # hand hanging with the palm towards the thigh
    pc = Wr + np.array([0.0, -0.040, 0.0])
    ellipsoid(pc, 0.0105, 0.037, 0.0185, dcount(10, 6), dcount(8, 5), hd, swatch_uv("skin"), "palm", acc)
    base_y = Wr[1] - 0.068
    inward = -sx
    fingers = [(-0.0110, 0.019, 0.017, 0.015, 0.0062), (-0.0037, 0.021, 0.019, 0.016, 0.0064), (0.0037, 0.019, 0.017, 0.015, 0.0062), (0.0108, 0.015, 0.013, 0.011, 0.0055)]
    for (dz, l1, l2, l3, rr) in fingers:
        p0 = np.array([Wr[0], base_y, Wr[2] + dz])
        p1 = p0 + np.array([inward * 0.003, -l1, 0.0]); p2 = p1 + np.array([inward * 0.008, -l2, 0.0]); p3 = p2 + np.array([inward * 0.011, -l3 * 0.9, 0.0])
        path = np.array([p0, p1, p2, p3])
        sweep(path, [rr, rr, rr * 0.92, rr * 0.8], dcount(6, 5), hd, const_uv("skin"), "finger", acc, cap_end=True)
    th0 = np.array([Wr[0] + inward * 0.004, Wr[1] - 0.040, Wr[2] - 0.0165])
    th = np.array([th0, th0 + np.array([inward * 0.002, -0.016, -0.007]), th0 + np.array([inward * 0.006, -0.032, -0.010]), th0 + np.array([inward * 0.011, -0.046, -0.009])])
    sweep(th, [0.0078, 0.0072, 0.0066, 0.0056], dcount(6, 5), hd, const_uv("skin"), "thumb", acc, cap_end=True)

def build_leg(acc, sx):
    th = BI["thighL"] if sx < 0 else BI["thighR"]; sh = BI["shinL"] if sx < 0 else BI["shinR"]; ft = BI["footL"] if sx < 0 else BI["footR"]
    H = np.array([sx * 0.078, 0.745, 0.0]); K = np.array([sx * 0.082, 0.400, 0.0]); A = np.array([sx * 0.085, 0.095, 0.0])
    n1, n2 = dcount(5, 3), dcount(6, 3)
    seg1 = [H + (K - H) * (k / n1) for k in range(n1)]
    tK = normalize(K - H) * 0.004
    path = np.array(seg1 + [K - tK, K + tK] + [K + (A - K) * ((k + 1) / n2) for k in range(1, n2)] + [A])
    split = len(seg1) + 1
    u = np.linspace(0, 1, len(path))
    rad = spline([0, 0.30, 0.50, 0.55, 0.75, 1.0], [0.050, 0.048, 0.0435, 0.0435, 0.042, 0.0265])(u)
    bones = np.array([th if i < split else sh for i in range(len(path))])
    sweep(path, rad, dcount(14, 8), bones, const_uv("skin"), "leg", acc, cap_start=False, cap_end=False)
    # knee sock (below the knee), with a coloured band at the top
    y0, y1 = 0.092, 0.292
    sp = np.array([(sx * (0.0845 + (0.082 - 0.0845) * (y - y0) / 0.31), y, 0.0) for y in np.linspace(y0, y1, dcount(7, 4))])
    r_leg = spline(np.linspace(0, 1, len(path)), rad)
    ys_leg = path[:, 1][::-1]; rs_leg = np.asarray(rad)[::-1]
    srad = [float(np.interp(y, ys_leg, rs_leg)) + 0.0032 for y in sp[:, 1]]
    sweep(sp, srad, dcount(14, 8), sh, const_uv("sock"), "sock", acc, cap_start=True, cap_end=False)
    bp = np.array([(sp[-1][0], y1 - 0.001, 0.0), (sp[-1][0], y1 + 0.020, 0.0)])
    sweep(bp, [srad[-1] + 0.0012, srad[-1] + 0.0012], dcount(14, 8), sh, const_uv("sock_band"), "sock_band", acc, cap_start=False, cap_end=True)
    # mary-jane shoe
    x0 = sx * 0.085
    tab = [(0.00, 0.0275, 0.080), (0.14, 0.0340, 0.084), (0.40, 0.0350, 0.068), (0.66, 0.0340, 0.050), (0.86, 0.0270, 0.036), (1.00, 0.0090, 0.024)]
    nr = dcount(8, 6)
    uu = np.linspace(0, 1, nr)
    ws = np.interp(uu, [t[0] for t in tab], [t[1] for t in tab]); tops = np.interp(uu, [t[0] for t in tab], [t[2] for t in tab])
    rings = []
    for i, u_ in enumerate(uu):
        z = 0.052 - 0.205 * u_
        yb = 0.011; yc = (tops[i] + yb) / 2; hh = (tops[i] - yb) / 2
        r = []
        for k in range(dcount(10, 8)):
            a = 2 * math.pi * k / dcount(10, 8)
            c, s = math.cos(a), math.sin(a)
            fc = math.copysign(abs(c) ** (2 / 2.6), c); fs = math.copysign(abs(s) ** (2 / 2.6), s)
            r.append((x0 + ws[i] * fs, yc + hh * fc, z))
        rings.append(r)
    loft(np.array(rings), ft, swatch_uv("shoe"), "shoe", acc, cap_start=True, cap_end=True,
         centres=np.repeat(np.array([[x0, 0.04, -0.05]]), nr * dcount(10, 8), axis=0))
    rings = []
    for i, u_ in enumerate(uu):
        z = 0.054 - 0.209 * u_
        r = []
        for k in range(dcount(10, 8)):
            a = 2 * math.pi * k / dcount(10, 8)
            c, s = math.cos(a), math.sin(a)
            fc = math.copysign(abs(c) ** (2 / 3.0), c); fs = math.copysign(abs(s) ** (2 / 3.0), s)
            r.append((x0 + (ws[i] + 0.0015) * fs, 0.0065 + 0.0065 * fc, z))
        rings.append(r)
    loft(np.array(rings), ft, swatch_uv("sole"), "sole", acc, cap_start=True, cap_end=True,
         centres=np.repeat(np.array([[x0, 0.0065, -0.05]]), nr * dcount(10, 8), axis=0))

HEAD_SCALE = 1.20
HEAD_PIVOT = np.array([0.0, 1.205, 0.0])
def _scale_head_pivots():
    for i, (n, par, pv) in enumerate(BONES):
        if n.startswith("pig"):
            BONES[i] = (n, par, tuple(HEAD_PIVOT + (np.array(pv) - HEAD_PIVOT) * HEAD_SCALE))
_scale_head_pivots()

def build_all():
    acc = Acc()
    build_head(acc); build_hair(acc); build_pigtails(acc)
    for k in range(len(acc.P)):
        acc.P[k] = HEAD_PIVOT + (acc.P[k] - HEAD_PIVOT) * HEAD_SCALE
    build_neck(acc); build_torso(acc); build_collar(acc); build_tie(acc); build_skirt(acc)
    for sx in (-1, 1): build_arm(acc, sx)
    for sx in (-1, 1): build_leg(acc, sx)
    return acc

def check_bones(P, B, T):
    bad = 0
    for t in T:
        if len({int(B[t[0]]), int(B[t[1]]), int(B[t[2]])}) > 2: bad += 1
    return bad

# ----------------------------------------------------------------------------------------------
# animation. A pose = ({bone name: (rx, ry, rz) degrees}, root_dy in metres).  Rotations are about the bone's rest
# pivot in the world-aligned rest frame and add up down the chain.
#   thigh +rx swings the leg forward (-Z); head -rx nods; arm +rx swings forward; elbow +rx bends it forward.
# ----------------------------------------------------------------------------------------------
SEAT_TOP = 1.475            # couch cushion height in world units (see assets/models/couch.ply)
SIT_PELVIS = 0.085          # pelvis pivot height above the cushion when seated, in metres of character
SIT_DY = 0.78 - SEAT_TOP / GIRL_SCALE - SIT_PELVIS     # (negative of the) root drop of the seated pose

def S_(deg): return math.radians(deg)

def pose_walk(k, n=8):
    f = 2 * math.pi * k / n
    sn, cs = math.sin(f), math.cos(f)
    def leg(ph):
        th = 26.0 * math.sin(ph)
        flex = 6.0 + 42.0 * max(0.0, math.cos(ph)) ** 1.3
        return th, flex
    thL, fxL = leg(f); thR, fxR = leg(f + math.pi)
    P = {}
    P["thighL"] = (thL, 0, 0); P["shinL"] = (-fxL, 0, 0); P["footL"] = (-0.8 * (thL - fxL) + 4.0, 0, 0)
    P["thighR"] = (thR, 0, 0); P["shinR"] = (-fxR, 0, 0); P["footR"] = (-0.8 * (thR - fxR) + 4.0, 0, 0)
    aL = -22.0 * sn; aR = 22.0 * sn
    P["armL_up"] = (aL, 0, 4.0); P["armR_up"] = (aR, 0, -4.0)
    P["armL_lo"] = (12.0 + 0.6 * max(0.0, aL), 0, 0); P["armR_lo"] = (12.0 + 0.6 * max(0.0, aR), 0, 0)
    P["handL"] = (8.0, 0, 0); P["handR"] = (8.0, 0, 0)
    P["root"] = (0.0, -5.0 * sn, 1.6 * cs)
    P["spine"] = (-2.0, 3.5 * sn, -1.0 * cs); P["chest"] = (-1.0, 1.5 * sn, 0)
    P["neck"] = (0.0, 0.5 * sn, 0); P["head"] = (1.5 * math.cos(2 * f) + 1.0, 2.0 * sn, 1.5 * cs)
    P["pigL_a"] = (-6.0 * math.cos(2 * f - 0.8), 0, -3.0 * sn); P["pigL_b"] = (-9.0 * math.cos(2 * f - 1.6), 0, -4.0 * sn)
    P["pigR_a"] = (-6.0 * math.cos(2 * f - 0.8), 0, -3.0 * sn); P["pigR_b"] = (-9.0 * math.cos(2 * f - 1.6), 0, -4.0 * sn)
    sk = 2.0 + 1.6 * math.cos(2 * f)
    P["skirtF"] = (sk, 0, 0); P["skirtB"] = (-sk, 0, 0); P["skirtL"] = (0, 0, -sk * 0.7); P["skirtR"] = (0, 0, sk * 0.7)
    P["tie"] = (6.0 * math.sin(2 * f + 0.5), 0, 0)
    return P, 0.012 * math.cos(2 * f)

def pose_idle(k, n=4):
    f = 2 * math.pi * k / n
    sn, cs = math.sin(f), math.cos(f)
    P = {}
    P["root"] = (0, 1.5 * sn, 1.2 * sn)
    P["spine"] = (0.6 * sn, 0, -0.8 * sn); P["chest"] = (1.0 * sn, 0, -0.6 * sn)
    P["head"] = (-0.8 * sn, 3.0 * math.sin(f - 0.6), 3.2 * math.sin(f + 0.8))
    P["armL_up"] = (1.0 * sn, 0, 1.5 + 0.6 * sn); P["armR_up"] = (1.0 * sn, 0, -1.5 - 0.6 * sn)
    P["armL_lo"] = (4.0 + 1.0 * sn, 0, 0); P["armR_lo"] = (4.0 + 1.0 * sn, 0, 0)
    P["thighL"] = (0, 0, 0.6 * sn); P["thighR"] = (0, 0, 0.6 * sn)
    P["pigL_a"] = (-2.0 * sn, 0, -2.0 * sn); P["pigL_b"] = (-3.5 * math.sin(f - 0.7), 0, -3.0 * math.sin(f - 0.7))
    P["pigR_a"] = (-2.0 * sn, 0, 2.0 * sn); P["pigR_b"] = (-3.5 * math.sin(f - 0.7), 0, 3.0 * math.sin(f - 0.7))
    P["skirtF"] = (0.8 * sn, 0, 0); P["skirtB"] = (-0.8 * sn, 0, 0)
    P["tie"] = (3.0 * math.sin(f - 0.4), 0, 0)
    return P, 0.0025 * sn

def seated_pose(sway=0.0, swing=0.0):
    P = {}
    P["root"] = (0, 0, 0)
    P["thighL"] = (90.0, 0, -3.0); P["thighR"] = (90.0, 0, 3.0)
    P["shinL"] = (-88.0 + swing, 0, 0); P["shinR"] = (-88.0 - swing, 0, 0)
    P["footL"] = (14.0 - 0.5 * swing, 0, 0); P["footR"] = (14.0 + 0.5 * swing, 0, 0)
    P["spine"] = (-1.0, 0, 0); P["chest"] = (-1.0, 0, 0)
    P["head"] = (-2.0, 0, 2.0 * sway); P["neck"] = (0, 0, 1.0 * sway)
    P["armL_up"] = (30.0, 0, 5.0); P["armR_up"] = (30.0, 0, -5.0)
    P["armL_lo"] = (62.0, 0, 8.0); P["armR_lo"] = (62.0, 0, -8.0)
    P["handL"] = (10.0, 0, 0); P["handR"] = (10.0, 0, 0)
    P["skirtF"] = (70.0, 0, 0); P["skirtB"] = (-24.0, 0, 0); P["skirtL"] = (0, 0, -14.0); P["skirtR"] = (0, 0, 14.0)
    P["pigL_a"] = (-4.0, 0, -2.0 * sway); P["pigR_a"] = (-4.0, 0, 2.0 * sway)
    P["pigL_b"] = (-6.0, 0, -3.0 * sway); P["pigR_b"] = (-6.0, 0, 3.0 * sway)
    P["tie"] = (4.0, 0, 0)
    return P, -SIT_DY

def blend_pose(A, B, t):
    out = {}
    for k in set(A[0]) | set(B[0]):
        a = A[0].get(k, (0, 0, 0)); b = B[0].get(k, (0, 0, 0))
        out[k] = tuple(lerp(a[i], b[i], t) for i in range(3))
    return out, lerp(A[1], B[1], t)

def clip_sit():
    stand = ({}, 0.0); seat = seated_pose()
    crouch = blend_pose(stand, seat, 0.0)[0].copy()
    P1 = dict(thighL=(20, 0, 0), thighR=(20, 0, 0), shinL=(-34, 0, 0), shinR=(-34, 0, 0), footL=(10, 0, 0), footR=(10, 0, 0),
              spine=(-6, 0, 0), chest=(-4, 0, 0), head=(-4, 0, 0), armL_up=(-12, 0, 3), armR_up=(-12, 0, -3), armL_lo=(10, 0, 0), armR_lo=(10, 0, 0),
              skirtF=(10, 0, 0), skirtB=(-6, 0, 0), pigL_a=(-5, 0, 0), pigR_a=(-5, 0, 0), pigL_b=(-8, 0, 0), pigR_b=(-8, 0, 0))
    A1 = (P1, -0.030)
    mid = blend_pose(A1, seat, 0.45)
    mid[0]["spine"] = (-10, 0, 0); mid[0]["head"] = (-7, 0, 0)
    down = blend_pose(A1, seat, 0.85)
    down[0]["spine"] = (-3, 0, 0)
    settle = seated_pose(0, 0); settle[0]["spine"] = (1.5, 0, 0)
    return [stand, A1, mid, down, settle]

def clip_sit_idle(n=4):
    out = []
    for k in range(n):
        f = 2 * math.pi * k / n
        p, dy = seated_pose(sway=math.sin(f), swing=9.0 * math.sin(f))
        p["spine"] = (1.5 + 0.8 * (math.sin(f + 1.0) - math.sin(1.0)), 0, 0); p["chest"] = (-1.0 + 1.0 * (math.sin(f + 1.0) - math.sin(1.0)), 0, 0)
        out.append((p, dy))
    return out

def clip_stand():
    seat = seated_pose()
    lean = blend_pose(seat, ({}, 0.0), 0.15); lean[0]["spine"] = (-12, 0, 0); lean[0]["head"] = (-6, 0, 0)
    lean[0]["armL_up"] = (-10, 0, 8); lean[0]["armR_up"] = (-10, 0, -8); lean[0]["armL_lo"] = (30, 0, 0); lean[0]["armR_lo"] = (30, 0, 0)
    push = blend_pose(seat, ({}, 0.0), 0.50); push[0]["spine"] = (-12, 0, 0); push[0]["head"] = (-4, 0, 0)
    up = blend_pose(seat, ({}, 0.0), 0.82); up[0]["spine"] = (-5, 0, 0)
    return [seat, lean, push, up, ({}, 0.0)]

CLIPS = {}   # name -> (first frame, last frame, loop, keyframes list)
def build_clips():
    frames = []
    def add(name, keys, loop, closing_copy):
        first = len(frames)
        for k in keys: frames.append(k)
        last = len(frames) - 1
        if loop:
            frames.append(keys[0]); last += 1                 # loop end = copy of the start
        else:
            frames.append(keys[-1])                           # M3D reads one frame past the end of a non-looping clip: duplicate it
        CLIPS[name] = (first, last, loop)
    add("idle", [pose_idle(k, 4) for k in range(4)], True, True)
    add("walk", [pose_walk(k, 8) for k in range(8)], True, True)
    add("sit", clip_sit(), False, False)
    add("sit_idle", clip_sit_idle(4), True, True)
    add("stand", clip_stand(), False, False)
    return frames

def pose_to_quats(pose):
    d, dy = pose
    q = {}
    for name, (rx, ry, rz) in d.items():
        q[BI[name]] = euler_q(rx, ry, rz)
    return q, dy

# ----------------------------------------------------------------------------------------------
# export
# ----------------------------------------------------------------------------------------------
def write_m3a(path, P, N, UV, B, T, frames):
    NL = "\r\n"
    out = ["PSP M3A: M3D SKINNED MODEL", "--------------------------", "NBONES %d" % NB]
    for i, (n, par, pv) in enumerate(BONES):
        out.append("b %s index %d parent %d" % (n, i, par))
    out.append("NFRAMES %d" % len(frames))
    # quaternion sign continuity inside every clip (the engine lerps component-wise, so q and -q would take the long way)
    qs = [[np.array([0, 0, 0, 1.0]) for _ in range(NB)] for _ in frames]
    dys = []
    for fi, fr in enumerate(frames):
        qd, dy = pose_to_quats(fr)
        for q, v in qd.items(): qs[fi][q] = v / np.linalg.norm(v)
        dys.append(dy)
    for name, (a, b, loop) in CLIPS.items():
        for fi in range(a + 1, b + 2 if (b + 1) < len(frames) else b + 1):
            for q in range(NB):
                if np.dot(qs[fi][q], qs[fi - 1][q]) < 0: qs[fi][q] = -qs[fi][q]
    for fi in range(len(frames)):
        out.append("f")
        for q in range(NB):
            px, py, pz = BONES[q][2]
            if q == 0: py = py + dys[fi] * GIRL_SCALE          # root translation is applied in world units, unscaled by the actor
            qq = qs[fi][q]
            # M3D's AMG_RotateQuatUser stores the transposed rotation matrix, i.e. it applies the INVERSE of the quaternion;
            # the Blender exporter compensates by writing (-x, -y, -z, w). So do we.
            out.append(" %.6f %.6f %.6f %.6f %.6f %.6f %.6f" % (px, py, pz, -qq[0], -qq[1], -qq[2], qq[3]))
    out.append("NFACES %d" % len(T))
    # the file stores unit-length-by-GIRL_SCALE normals: see NORMAL_LEN
    Nf = N * NORMAL_LEN
    for t in T:
        out.append("t")
        for vi in t:
            u, v = UV[vi]
            out.append(" %d %.6f %.6f %.5f %.5f %.5f %.6f %.6f %.6f" % (B[vi], u, v - 1.0, Nf[vi][0], Nf[vi][1], Nf[vi][2], P[vi][0], P[vi][1], P[vi][2]))
    longest = max(len(l) for l in out)
    assert longest < 120, "a line is longer than the loader's 128-byte fgets buffer (%d)" % longest
    with open(path, "wb") as fh:
        fh.write((NL.join(out) + NL).encode("ascii"))

def read_ply_bounds(name):
    fn = os.path.join(ROOT, "assets", "models", name + ".ply")
    L = open(fn).read().split("\n")
    i = L.index("end_header"); nv = int([l for l in L if l.startswith("element vertex")][0].split()[2])
    a = np.array([[float(x) for x in l.split()[:3]] for l in L[i + 1:i + 1 + nv]])
    return a.min(axis=0), a.max(axis=0)

def write_layout(path, ntris):
    boxes = []
    for nm, note in (("couch", "couch"), ("credenza", "credenza"), ("tv_cabinet", "TV cabinet"), ("bookshelf", "bookshelf"),
                     ("floorlamp_stand", "floor lamp"), ("plant_pot", "plant pot")):
        lo, hi = read_ply_bounds(nm)
        boxes.append((note, lo[0], lo[2], hi[0], hi[2]))
    ct_lo, ct_hi = read_ply_bounds("coffee_table")
    circ = [("coffee table", (ct_lo[0] + ct_hi[0]) / 2, (ct_lo[2] + ct_hi[2]) / 2, (ct_hi[0] - ct_lo[0]) / 2)]
    c_lo, c_hi = read_ply_bounds("couch")
    # three seat cushions (see build_couch in gen_assets.py): centres along z, depth along x; the seat front is at x = c_hi_front
    seat_x = -6.50
    seat_z = [-0.547, -2.200, -3.853]
    exits = [(-5.10, 0.60), (-5.10, -4.60), (-5.10, -4.60)]
    L = []
    L.append("/* GENERATED by tools/gen_girl.py - do not edit */")
    L.append("#pragma once")
    L.append("#define GIRL_SCALE %.4ff            /* world units per metre of character */" % GIRL_SCALE)
    L.append("#define GIRL_WEIGHT_GAIN %.7ff   /* 8-bit skin weight 255 is read as 255/128 by the GE: the model is drawn this much too big.\n                                      If she turns up HALF size on the device, set this to 1.0f. */" % WEIGHT_GAIN)
    L.append("#define GIRL_OUTLINE %.4ff           /* ink outline thickness, world units */" % OUTLINE_WORLD)
    L.append("#define GIRL_TRIS %d" % ntris)
    L.append("#define GIRL_FRAMES %d" % len(CLIPS_FRAMES))
    for name, (a, b, loop) in CLIPS.items():
        L.append("#define GIRL_%s_BEGIN %d\n#define GIRL_%s_END %d" % (name.upper(), a, name.upper(), b))
    L.append("#define GIRL_WALK_KEYS 8")
    L.append("#define GIRL_IDLE_KEYS 4")
    L.append("#define GIRL_SIT_KEYS %d" % (CLIPS["sit"][1] - CLIPS["sit"][0]))
    L.append("#define GIRL_STAND_KEYS %d" % (CLIPS["stand"][1] - CLIPS["stand"][0]))
    L.append("#define GIRL_SITIDLE_KEYS 4")
    L.append("/* distance covered by one full walk cycle (two steps), world units */")
    L.append("#define GIRL_STRIDE %.4ff" % (2 * 2 * 0.655 * math.sin(math.radians(26.0)) * GIRL_SCALE))
    L.append("#define GIRL_RADIUS %.3ff            /* collision radius on the floor */" % (0.19 * GIRL_SCALE))
    L.append("")
    L.append("struct GirlBox    { float x0, z0, x1, z1; };")
    L.append("struct GirlCircle { float x, z, r; };")
    L.append("struct GirlSeat   { float x, z, exitX, exitZ; };")
    L.append("static const GirlBox kGirlBoxes[] = {")
    for note, x0, z0, x1, z1 in boxes: L.append("  { %.3ff, %.3ff, %.3ff, %.3ff },   /* %s */" % (x0, z0, x1, z1, note))
    L.append("};")
    L.append("static const GirlCircle kGirlCircles[] = {")
    for note, x, z, r in circ: L.append("  { %.3ff, %.3ff, %.3ff },   /* %s */" % (x, z, r, note))
    L.append("};")
    L.append("#define GIRL_SEAT_FACING_X 1   /* the couch faces +X: a seated girl looks along +X */")
    L.append("#define GIRL_SEAT_Y 0.0f       /* actor origin height while seated: the sit clip itself lowers the pelvis onto the cushion */")
    L.append("static const GirlSeat kGirlSeats[] = {")
    for z, (ex, ez) in zip(seat_z, exits): L.append("  { %.3ff, %.3ff, %.3ff, %.3ff }," % (seat_x, z, ex, ez))
    L.append("};")
    with open(path, "w") as fh: fh.write("\n".join(L) + "\n")

def main():
    global CLIPS_FRAMES
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", metavar="DIR", help="also write preview sheets there")
    ap.add_argument("--detail", type=float, default=None)
    args = ap.parse_args()
    global DETAIL
    if args.detail: DETAIL = args.detail
    os.makedirs(OUT_DIR, exist_ok=True)
    acc = build_all()
    P, N, UV, B, T = acc.finish()
    bad = check_bones(P, B, T)
    if bad: raise SystemExit("%d triangles touch more than two bones" % bad)
    frames = build_clips(); CLIPS_FRAMES = frames
    assert len(frames) <= 32, len(frames)
    img, q = build_texture(os.path.join(OUT_DIR, "girl.png"))
    write_m3a(os.path.join(OUT_DIR, "girl.m3a"), P, N, UV, B, T, frames)
    write_layout(LAYOUT_H, len(T))
    ngroups = len({(min(B[t]), max(B[t])) for t in T})
    print("girl: %d triangles, %d vertices drawn, %d bones, %d frames, %d bone-pair draw calls" % (len(T), 3 * len(T), NB, len(frames), ngroups))
    if args.preview:
        os.makedirs(args.preview, exist_ok=True)
        preview(args.preview, P, N, UV, B, T, q, frames)

def preview(d, P, N, UV, B, T, tex, frames):
    def render(fi, yaw, size=(300, 520), tgt=(0, 0.75, 0), dist=3.4):
        qd, dy = pose_to_quats(frames[fi]); Ps, Ns = skin(P, N, B, qd, dy)
        return raster(Ps, Ns, UV, T, tex, dict(yaw=yaw, pitch=0.05, target=tgt, dist=dist, fov=30), size, outline=0.003)
    rows = []
    for name, ks in (("idle", [0, 1, 2, 3]), ("walk", [0, 2, 4, 6]), ("sit", [0, 1, 3, 4]), ("stand", [0, 1, 2, 3])):
        a = CLIPS[name][0]
        W = Image.new("RGB", (300 * 4, 520))
        for i, k in enumerate(ks): W.paste(render(a + k, 1.0), (i * 300, 0))
        W.save(os.path.join(d, "girl_%s.png" % name))
    render(0, 0.0, (420, 640)).save(os.path.join(d, "girl_front.png"))

if __name__ == "__main__":
    main()
