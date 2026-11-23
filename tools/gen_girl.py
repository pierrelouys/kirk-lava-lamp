"""
Generator for the player character (late-1970s anime schoolgirl) of KIRK LAVA LAMP.

Writes
  assets/girl/girl.m3a      M3D skinned model: mesh + skeleton + every animation clip (text format)
  assets/girl/girl.png      256x256 8-bit paletted texture (face, hair ramps, flat colour swatches)
  app/girl_layout.h         constants shared with the C++ side (scale, clip frame ranges, furniture colliders, seats)

Usage:   python3 tools/gen_girl.py [--preview DIR] [--detail 1.0]
Needs:   numpy, Pillow  (the furniture bounds are read from assets/models/*.ply, so run gen_assets.py first)

Conventions (M3D / AMGLib): Y up, -Z is the character's front, +X is her right, CCW front faces.
The model is authored in metres (feet at y=0, 1.50 m tall, about 6.5 heads).  The game scales it by GIRL_SCALE (world units per metre).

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

SKIN = (244, 204, 164)
SKIN_SH = (226, 176, 136)
HAIR_BASE = (30, 66, 56)
HAIR_SHADE = (16, 40, 36)
HAIR_LIGHT = (52, 100, 84)
INK = (52, 30, 26)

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
    def add(self, P, T, UV, B, name="", normals=None, flat=False, shade=None):
        """flat=True gives every triangle its own vertices and its face normal (faceted look);
        shade(face_normal) -> (u, v) then picks the swatch for that facet (baked cel tones)."""
        P = np.asarray(P, float); T = np.asarray(T, int)
        UV = np.asarray(UV, float)
        if UV.ndim == 1: UV = np.tile(UV, (len(P), 1))
        B = np.asarray(B, int)
        if B.ndim == 0: B = np.full(len(P), int(B))
        if flat:
            fn = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
            fn = normalize(fn)
            P2 = P[T].reshape(-1, 3); N2 = np.repeat(fn, 3, axis=0); B2 = B[T].reshape(-1)
            if shade is not None: UV2 = np.repeat(np.array([shade(n) for n in fn]), 3, axis=0)
            else: UV2 = UV[T].reshape(-1, 2)
            T2 = np.arange(len(T) * 3).reshape(-1, 3)
            P, N, UV, B, T = P2, N2, UV2, B2, T2
        elif normals is None:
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

def loft(rings, bones, uv, name, acc, cap_start=False, cap_end=False, wrap=True, centres=None, flat=False, shade=None):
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
    acc.add(P, T, UV, B, name, flat=flat, shade=shade)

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

def sweep(path, radii, nu, bones, uvfn, name, acc, cap_start=False, cap_end=False, flat=None, ref=None, ex=2.0, shade=None):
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
    loft(rings, bones, UV, name, acc, cap_start, cap_end, True, centres, flat=bool(flat), shade=shade)
    return rings

def const_uv(name):
    uv = swatch_uv(name)
    return lambda i, k, nu, a: uv

def ellipsoid(c, rx, ry, rz, nu, nv, bone, uv, name, acc, rot=None, ex=2.0, flat=False, shade=None):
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
    loft(rings, bone, uvv, name, acc, cap_start=True, cap_end=True, wrap=True, flat=flat, shade=shade)

# ----------------------------------------------------------------------------------------------
# skeleton: (name, parent, rest pivot x, y, z)   - parents always come before their children
# ----------------------------------------------------------------------------------------------
BONES = [
    ("root",     -1, (0.000, 0.800, 0.000)),   # 0  hips; translates (Y only) and rotates the whole body
    ("spine",     0, (0.000, 0.930, 0.000)),   # 1
    ("chest",     1, (0.000, 1.070, 0.000)),   # 2
    ("neck",      2, (0.000, 1.240, 0.000)),   # 3
    ("head",      3, (0.000, 1.275, 0.008)),   # 4
    ("pigL_a",    4, (-0.100, 1.300, 0.048)),  # 5  twin tail, left (her left = -X)
    ("pigL_b",    5, (-0.108, 1.230, 0.056)),  # 6
    ("pigR_a",    4, (0.100, 1.300, 0.048)),   # 7
    ("pigR_b",    7, (0.108, 1.230, 0.056)),   # 8
    ("armL_up",   2, (-0.142, 1.205, 0.000)),  # 9
    ("armL_lo",   9, (-0.172, 0.935, 0.000)),  # 10
    ("handL",    10, (-0.196, 0.705, 0.008)),  # 11
    ("armR_up",   2, (0.142, 1.205, 0.000)),   # 12
    ("armR_lo",  12, (0.172, 0.935, 0.000)),   # 13
    ("handR",    13, (0.196, 0.705, 0.008)),   # 14
    ("thighL",    0, (-0.074, 0.800, 0.000)),  # 15
    ("shinL",    15, (-0.079, 0.420, 0.000)),  # 16
    ("footL",    16, (-0.082, 0.078, 0.000)),  # 17
    ("thighR",    0, (0.074, 0.800, 0.000)),   # 18
    ("shinR",    18, (0.079, 0.420, 0.000)),   # 19
    ("footR",    19, (0.082, 0.078, 0.000)),   # 20
    ("skirtF",    0, (0.000, 0.940, 0.000)),   # 21 skirt panels swing about the waist
    ("skirtL",    0, (0.000, 0.940, 0.000)),   # 22
    ("skirtB",    0, (0.000, 0.940, 0.000)),   # 23
    ("skirtR",    0, (0.000, 0.940, 0.000)),   # 24
    ("tie",       2, (0.000, 1.185, -0.078)),  # 25 ribbon tails
]
BI = {b[0]: i for i, b in enumerate(BONES)}
NB = len(BONES)
assert NB <= 32
HIP_Y = BONES[0][2][1]

# ----------------------------------------------------------------------------------------------
# texture atlas layout (512 x 256, 8-bit palette = 128 KB)
#   face      x 0..255, y 0..255      painted face, planar projection of the head front
#   swatches  x 256..511, y 0..255    8x8 px flat colour cells (32 x 32): UV = cell centre
# ----------------------------------------------------------------------------------------------
TEX_W, TEX_H = 512, 256
FACE_Y_TOP, FACE_Y_BOT = 1.47, 1.27      # head heights covered by the face square
FACE_HALF_W = 0.100

def face_uv(x, y):
    px = (FACE_HALF_W - x) / (2 * FACE_HALF_W) * 250 + 3        # +x (her right) is the viewer's left -> image left
    py = (FACE_Y_TOP - y) / (FACE_Y_TOP - FACE_Y_BOT) * 250 + 3
    px = np.clip(px, 3, 253); py = np.clip(py, 3, 253)
    return np.stack([px / TEX_W, py / TEX_H], axis=-1)

SWATCHES = [
    ("skin", SKIN), ("skin_shade", SKIN_SH), ("blouse", (232, 221, 199)), ("blouse_sh", (210, 198, 174)), ("collar", (251, 247, 238)), ("collar_edge", (118, 92, 80)), ("cuff", (230, 220, 198)),
    ("ribbon", (150, 36, 42)), ("ribbon_dark", (112, 24, 32)), ("skirt", (52, 78, 142)), ("skirt_dark", (38, 58, 112)), ("skirt_lt", (66, 94, 160)),
    ("sock", (238, 230, 210)), ("sock_sh", (214, 204, 182)), ("shoe", (94, 54, 38)), ("shoe_dk", (66, 36, 28)), ("sole", (40, 26, 22)),
    ("bow", (216, 90, 38)), ("bow_dark", (168, 62, 26)), ("hair_dk", HAIR_SHADE), ("hair", HAIR_BASE), ("hair_lt", HAIR_LIGHT),
    ("ink", INK), ("ear_in", (212, 150, 112)), ("band", (44, 66, 126)),
]
SW_INDEX = {n: i for i, (n, _) in enumerate(SWATCHES)}
def swatch_uv(name):
    i = SW_INDEX[name]; c, r = i % 32, i // 32
    return np.array([(256 + c * 8 + 4) / TEX_W, (r * 8 + 4) / TEX_H])

_HL = np.array([0.35, 0.80, -0.50]); _HL = _HL / np.linalg.norm(_HL)
def hair_shade(n):
    """baked three-tone facet colour for hair, chosen by the facet's orientation"""
    d = float(np.dot(n, _HL))
    return tuple(swatch_uv("hair_lt" if d > 0.38 else ("hair" if d > -0.10 else "hair_dk")))
def tone_shade(light, mid, dark, lo=-0.10, hi=0.40):
    def f(n):
        d = float(np.dot(n, _HL))
        return tuple(swatch_uv(light if d > hi else (mid if d > lo else dark)))
    return f

def _mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))

# ---- eye geometry in eye space (metres, x outward from the nose, y up); shared by the painter and the lid geometry
EYE_CY = 1.372; EYE_CX = 0.0395
EYE_INNER = (-0.0185, 0.0010); EYE_OUTER = (0.0190, -0.0035)
def bez3_pts(a, c1, c2, b, n=40):
    out = []
    for i in range(n + 1):
        t = i / n; u = 1 - t
        out.append((u**3*a[0]+3*u*u*t*c1[0]+3*u*t*t*c2[0]+t**3*b[0], u**3*a[1]+3*u*u*t*c1[1]+3*u*t*t*c2[1]+t**3*b[1]))
    return out
def eye_upper(): return bez3_pts(EYE_INNER, (-0.0115, 0.0155), (0.0050, 0.0170), EYE_OUTER)
def eye_lower(): return bez3_pts(EYE_OUTER, (0.0105, -0.0120), (-0.0085, -0.0120), EYE_INNER)

def paint_face(size=256, ss=3):
    from PIL import ImageChops
    W = size * ss
    img = Image.new("RGBA", (W, W), SKIN + (255,))
    k = 250.0 / (2 * FACE_HALF_W)                  # px per metre in the 256 face image
    def P(x, y):
        return ((FACE_HALF_W - x) / (2 * FACE_HALF_W) * 250 + 3) * ss, ((FACE_Y_TOP - y) / (FACE_Y_TOP - FACE_Y_BOT) * 250 + 3) * ss
    def pts(arr): return [P(x, y) for x, y in arr]
    def layer(col=(0, 0, 0, 0)): return Image.new("RGBA", (W, W), col)
    def stroke(d, poly, w0, w1, col):
        n = len(poly); L = []; R = []
        for i, (x, y) in enumerate(poly):
            a = poly[max(i - 1, 0)]; b = poly[min(i + 1, n - 1)]
            tx, ty = b[0] - a[0], b[1] - a[1]; l = math.hypot(tx, ty) or 1
            nx, ny = -ty / l, tx / l; w = lerp(w0, w1, i / max(n - 1, 1)) * 0.5
            L.append((x + nx * w, y + ny * w)); R.append((x - nx * w, y - ny * w))
        d.polygon(pts(L + R[::-1]), fill=col)
        for (x, y), w in ((poly[0], w0), (poly[-1], w1)):
            cx, cy = P(x, y); r = max(w * k * ss / 2, 0.6)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
    def ell(cx, cy, rx, ry, rot=0.0, n=64):
        out = []
        for i in range(n):
            t = 2 * math.pi * i / n
            x, y = rx * math.cos(t), ry * math.sin(t)
            out.append((cx + x * math.cos(rot) - y * math.sin(rot), cy + x * math.sin(rot) + y * math.cos(rot)))
        return out
    d = ImageDraw.Draw(img)
    # ---- flat cel shadows, as in the concept: under the bangs, along both cheeks, under the nose and chin
    d.polygon(pts([(0.100, 1.470), (-0.100, 1.470), (-0.100, 1.428), (-0.052, 1.436), (0.0, 1.430), (0.052, 1.436), (0.100, 1.428)]), fill=SKIN_SH)
    for s in (-1, 1):
        d.polygon(pts([(s * 0.100, 1.470), (s * 0.100, 1.270), (s * 0.072, 1.270), (s * 0.079, 1.330), (s * 0.082, 1.400), (s * 0.076, 1.470)]), fill=SKIN_SH)
    d.polygon(pts([(0.0, 1.327), (-0.0075, 1.318), (-0.004, 1.312), (0.0035, 1.314), (0.008, 1.320)]), fill=SKIN_SH)
    d.polygon(pts([(-0.026, 1.272), (0.026, 1.272), (0.020, 1.283), (0.0, 1.288), (-0.020, 1.283)]), fill=SKIN_SH)
    # soft blush
    bl = layer((232, 146, 120, 0)); bd = ImageDraw.Draw(bl)
    for s in (-1, 1): bd.polygon(pts(ell(s * 0.050, 1.328, 0.020, 0.0105)), fill=(232, 146, 120, 70))
    bl = bl.filter(ImageFilter.GaussianBlur(3.2 * ss))
    img = Image.alpha_composite(img, bl); d = ImageDraw.Draw(img)
    for s in (-1, 1):
        cx, cy = s * EYE_CX, EYE_CY
        E = lambda pts_: [(cx + s * x, cy + y) for x, y in pts_]
        up = E(eye_upper()); lo = E(eye_lower())
        outline = up + lo[1:]
        m = Image.new("L", (W, W), 0); ImageDraw.Draw(m).polygon(pts(outline), fill=255)
        ly = layer(); ld = ImageDraw.Draw(ly)
        ld.polygon(pts(outline), fill=(236, 228, 210, 255))                                              # eye white
        ld.polygon(pts(E([(-0.019, 0.001), (-0.011, 0.0135), (0.005, 0.0160), (0.019, -0.0035), (0.019, 0.0), (0.006, 0.0105), (-0.010, 0.0090)])), fill=(196, 182, 166, 255))   # lid shadow on the white
        # iris: tall ellipse, faceted lighter wedges towards the bottom
        icx, icy, irx, iry = cx - s * 0.0010, cy + 0.0004, 0.0102, 0.0140
        ir = layer(); idr = ImageDraw.Draw(ir)
        idr.polygon(pts(ell(icx, icy, irx, iry, 0, 72)), fill=(30, 62, 108, 255))
        for a0, a1, col in ((200, 250, (50, 92, 142)), (250, 300, (62, 106, 158)), (300, 340, (48, 88, 138)), (150, 200, (44, 80, 130)), (100, 150, (40, 72, 120))):
            poly = [(icx, icy)] + [(icx + irx * 1.05 * math.cos(math.radians(a)), icy + iry * 1.05 * math.sin(math.radians(a))) for a in np.linspace(a0, a1, 10)]
            idr.polygon(pts(poly), fill=col + (255,))
        im = Image.new("L", (W, W), 0); ImageDraw.Draw(im).polygon(pts(ell(icx, icy, irx, iry, 0, 72)), fill=255)
        ir.putalpha(ImageChops.multiply(ir.getchannel("A"), im))
        ly = Image.alpha_composite(ly, ir); ld = ImageDraw.Draw(ly)
        ld.line(pts(ell(icx, icy, irx, iry, 0, 72) + [ell(icx, icy, irx, iry, 0, 72)[0]]), fill=(14, 24, 50, 255), width=max(1, int(0.0010 * k * ss)))
        ld.polygon(pts(ell(icx, icy - 0.0004, 0.0049, 0.0083, 0, 48)), fill=(12, 22, 44, 255))          # tall pupil
        ld.polygon(pts(ell(icx + s * 0.0046, icy + 0.0062, 0.0042, 0.0042, 0, 32)), fill=(250, 248, 240, 255))   # big highlight (upper, outer)
        ld.polygon(pts(ell(icx - s * 0.0046, icy - 0.0058, 0.0017, 0.0017, 0, 20)), fill=(206, 220, 230, 255))   # small one (lower, inner)
        ly.putalpha(ImageChops.multiply(ly.getchannel("A"), m))
        img = Image.alpha_composite(img, ly); d = ImageDraw.Draw(img)
        # heavy upper lid with a flick at the outer end and a short one at the inner, faint lash line, crease, lower lid under the iris only
        stroke(d, up, 0.0022, 0.0046, INK + (255,))
        ox, oy = up[-1]
        stroke(d, [(ox, oy), (ox + s * 0.0035, oy + 0.0006), (ox + s * 0.0085, oy + 0.0030)], 0.0034, 0.0006, INK + (255,))
        ix, iy = up[0]
        stroke(d, [(ix, iy), (ix - s * 0.0035, iy + 0.0012)], 0.0020, 0.0006, INK + (255,))
        stroke(d, [(up[-9][0], up[-9][1]), (up[-9][0] + s * 0.0075, up[-9][1] + 0.0036), (up[-9][0] + s * 0.0125, up[-9][1] + 0.0046)], 0.0012, 0.0005, (92, 56, 44, 255))
        lw = [(cx + s * (-0.0070 + 0.0140 * i / 8.0), cy - 0.0108 - 0.0018 * math.sin(math.pi * i / 8.0) * -1 * 0 - 0.0004 * math.sin(math.pi * i / 8.0)) for i in range(9)]
        stroke(d, lw, 0.0008, 0.0008, (74, 50, 44, 255))
        cr = [(cx + s * (-0.0150 + 0.0330 * i / 10.0), cy + 0.0205 + 0.0035 * math.sin(math.pi * i / 10.0) - 0.0035 * (i / 10.0)) for i in range(11)]
        stroke(d, cr, 0.0006, 0.0010, (196, 146, 108, 255))
        # brow: thin, dark green, tapering both ends
        br = [(cx + s * (-0.0160 + 0.0450 * i / 12.0), cy + 0.0300 + 0.0050 * math.sin(math.pi * (i / 12.0) ** 0.8) - 0.0070 * (i / 12.0) ** 2) for i in range(13)]
        stroke(d, br[:7], 0.0008, 0.0021, HAIR_SHADE + (255,)); stroke(d, br[6:], 0.0021, 0.0005, HAIR_SHADE + (255,))
    # nose: small tick on the shadow side + nostril dot
    stroke(d, [(0.0012, 1.346), (-0.0022, 1.331), (-0.0010, 1.323), (0.0040, 1.320)], 0.0008, 0.0014, (150, 98, 74, 255))
    d.polygon(pts(ell(-0.0045, 1.3175, 0.0020, 0.0011, 0, 16)), fill=(168, 108, 82, 255))
    # mouth: small, slightly open smile with a hint of teeth, pink lips
    mouth = pts([(-0.0105, 1.2995), (-0.0040, 1.3022), (0.0040, 1.3022), (0.0105, 1.2995), (0.0070, 1.2930), (0.0, 1.2915), (-0.0070, 1.2930)])
    d.polygon(mouth, fill=(122, 48, 50, 255))
    d.polygon(pts([(-0.0070, 1.2998), (-0.0030, 1.3017), (0.0030, 1.3017), (0.0070, 1.2998), (0.0050, 1.2972), (-0.0050, 1.2972)]), fill=(244, 236, 222, 255))
    d.polygon(pts([(-0.0040, 1.2938), (0.0, 1.2926), (0.0040, 1.2938), (0.0, 1.2950)]), fill=(206, 104, 98, 255))
    stroke(d, [(-0.0118, 1.3002), (-0.0040, 1.3026), (0.0040, 1.3026), (0.0118, 1.3002)], 0.0012, 0.0012, (104, 44, 42, 255))
    stroke(d, [(-0.0090, 1.2930), (0.0, 1.2900), (0.0090, 1.2930)], 0.0012, 0.0012, (214, 118, 108, 255))
    out = img.resize((size, size), Image.LANCZOS)
    return out.convert("RGB")

def build_texture(path):
    img = Image.new("RGB", (TEX_W, TEX_H), SKIN)
    img.paste(paint_face(), (0, 0))
    px = img.load()
    for x in range(256, TEX_W):
        for y in range(TEX_H): px[x, y] = SKIN
    for i, (n, c) in enumerate(SWATCHES):
        cx, cy = 256 + (i % 32) * 8, (i // 32) * 8
        for y in range(8):
            for x in range(8): px[cx + x, cy + y] = c
    q = img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q.save(path, optimize=True)
    return img, q


# ----------------------------------------------------------------------------------------------
# head: the most detailed part. skull + face relief, ears, real eyelid / lash geometry
# ----------------------------------------------------------------------------------------------
HY  = [1.270, 1.280, 1.295, 1.315, 1.340, 1.370, 1.400, 1.430, 1.455, 1.472, 1.483, 1.488]
HW  = [0.010, 0.030, 0.050, 0.064, 0.073, 0.077, 0.079, 0.080, 0.074, 0.058, 0.032, 0.0]
HZF = [-0.040, -0.052, -0.062, -0.068, -0.072, -0.0745, -0.074, -0.070, -0.062, -0.046, -0.026, 0.0]
HZB = [0.0, 0.020, 0.045, 0.065, 0.078, 0.085, 0.088, 0.086, 0.076, 0.056, 0.030, 0.0]
head_hw = spline(HY, HW); head_zf = spline(HY, HZF); head_zb = spline(HY, HZB)
HEAD_EX = 2.4

def face_relief(x, y):
    """how far the front surface is pushed out (positive) at (x, y): nose, lips, brow ridge, eye hollows"""
    nose = 0.0042 * math.exp(-((x / 0.0060) ** 2 + ((y - 1.322) / 0.0085) ** 2))
    bridge = 0.0016 * math.exp(-((x / 0.0050) ** 2 + ((y - 1.352) / 0.0150) ** 2))
    lip = 0.0020 * math.exp(-((x / 0.0100) ** 2 + ((y - 1.296) / 0.0042) ** 2))
    chin = 0.0030 * math.exp(-((x / 0.0120) ** 2 + ((y - 1.279) / 0.0090) ** 2))
    brow = 0.0018 * math.exp(-((abs(x) - 0.040) ** 2 / 0.020 ** 2 + ((y - 1.398) / 0.0070) ** 2))
    hollow = 0.0
    for s in (-1, 1):
        hollow += 0.0013 * math.exp(-(((x - s * EYE_CX) / 0.020) ** 2 + ((y - EYE_CY) / 0.0150) ** 2))
    return nose + bridge + lip + chin + brow - hollow

def head_point(y, ang, grow=0.0):
    hw = float(head_hw(y)) + grow; zf = float(head_zf(y)) - grow; zb = float(head_zb(y)) + grow
    zc = (zf + zb) / 2; hd = (zb - zf) / 2
    c, s = math.cos(ang), math.sin(ang)
    return np.array([hw * math.copysign(abs(s) ** (2 / HEAD_EX), s), y, zc - hd * math.copysign(abs(c) ** (2 / HEAD_EX), c)])

def front_z(x, y, grow=0.0):
    """z of the head's front surface at (x, y), including the face relief"""
    hw = float(head_hw(y)) + grow; zf = float(head_zf(y)) - grow; zb = float(head_zb(y)) + grow
    zc = (zf + zb) / 2; hd = (zb - zf) / 2
    r = min(abs(x) / max(hw, 1e-6), 0.999)
    return zc - hd * (1.0 - r ** HEAD_EX) ** (1.0 / HEAD_EX) - face_relief(x, y)

def build_head(acc):
    nu = dcount(60, 24); ys = np.linspace(1.270, 1.487, dcount(48, 20))
    rings = []
    for y in ys:
        ring = []
        for k in range(nu):
            a = 2 * math.pi * k / nu
            p = head_point(float(y), a)
            if p[2] < head_zf(y) * 0.30: p[2] -= face_relief(p[0], p[1])
            ring.append(p)
        rings.append(ring)
    rings = np.array(rings); nr = len(ys)
    UV = np.zeros((nr, nu, 2))
    for i in range(nr):
        for k in range(nu): UV[i, k] = face_uv(rings[i, k, 0], rings[i, k, 1])
    centres = np.array([[[0, ys[i], (head_zf(ys[i]) + head_zb(ys[i])) / 2]] * nu for i in range(nr)]).reshape(-1, 3)
    P = rings.reshape(-1, 3)
    T = orient_out(P, grid_tris(nr, nu, True), centres)
    cen = P[T].mean(axis=1)
    keep = ~((cen[:, 1] > 1.462) | ((cen[:, 1] > 1.312) & (cen[:, 2] > 0.030)))   # what the hair always hides
    T = T[keep]
    used = np.unique(T); remap = -np.ones(len(P), int); remap[used] = np.arange(len(used))
    acc.add(P[used], remap[T], UV.reshape(-1, 2)[used], np.full(len(used), BI["head"]), "head")
    # ears: outer shell + darker inner shell
    for s in (-1, 1):
        c = np.array([s * 0.0790, 1.358, 0.014]); rot = rot_y(math.radians(-s * 22))
        ellipsoid(c, 0.0070, 0.0215, 0.0150, dcount(14, 8), dcount(10, 6), BI["head"], swatch_uv("skin"), "ear", acc, rot=rot)
        ellipsoid(c + np.array([s * 0.0016, -0.001, -0.0025]), 0.0046, 0.0140, 0.0085, dcount(10, 6), dcount(8, 5), BI["head"], swatch_uv("ear_in"), "ear_in", acc, rot=rot)

def build_lids(acc):
    """thick upper lids, lower lids and lashes as real geometry sitting 1.2 mm in front of the skin"""
    ink = swatch_uv("ink")
    def strip(poly, w0, w1, name, dz=0.0012):
        n = len(poly); L = []; R = []
        for i, (x, y) in enumerate(poly):
            a = poly[max(i - 1, 0)]; b = poly[min(i + 1, n - 1)]
            tx, ty = b[0] - a[0], b[1] - a[1]; l = math.hypot(tx, ty) or 1
            nx, ny = -ty / l, tx / l; w = lerp(w0, w1, i / max(n - 1, 1)) * 0.5
            L.append((x + nx * w, y + ny * w)); R.append((x - nx * w, y - ny * w))
        P3 = [np.array([x, y, front_z(x, y) - dz]) for x, y in L] + [np.array([x, y, front_z(x, y) - dz]) for x, y in R]
        T = []
        for i in range(n - 1):
            a, b, c, d = i, i + 1, n + i, n + i + 1
            T += [(a, c, b), (b, c, d)]
        P3 = np.array(P3); T = np.array(T)
        fn = np.cross(P3[T[:, 1]] - P3[T[:, 0]], P3[T[:, 2]] - P3[T[:, 0]])
        T[fn[:, 2] > 0] = T[fn[:, 2] > 0][:, [0, 2, 1]]          # face the viewer (-Z)
        acc.add(P3, T, np.tile(ink, (len(P3), 1)), BI["head"], name, flat=True)
    for s in (-1, 1):
        cx, cy = s * EYE_CX, EYE_CY
        E = lambda p_: [(cx + s * x, cy + y) for x, y in p_]
        up = E(eye_upper()); up = up[::2]
        strip(up, 0.0022, 0.0046, "lid")
        ox, oy = up[-1]
        strip([(ox, oy), (ox + s * 0.0035, oy + 0.0006), (ox + s * 0.0085, oy + 0.0030)], 0.0034, 0.0006, "lid_flick", dz=0.0016)
        for (u0, du, ln) in ((-5, 0.0030, 0.0095), (-8, 0.0020, 0.0070)):
            bx, by = up[u0]
            strip([(bx, by), (bx + s * (du + 0.0025), by + 0.0020), (bx + s * (du + 0.0085), by + ln * 0.55)], 0.0022, 0.0004, "lash", dz=0.0016)

# ----------------------------------------------------------------------------------------------
# hair: dark green, built from large faceted clumps (flat shaded, baked three-tone facets)
# ----------------------------------------------------------------------------------------------
HAIR_C = np.array([0.0, 1.37, 0.006])      # centre the hair clumps are laid out around

def blade(path, halfw, thick, bone, name, acc, shade=hair_shade, nu_ref=None):
    """one pointed clump: a diamond-section strip along `path`, lying on the head (outward = away from HAIR_C)"""
    path = np.asarray(path, float); n = len(path)
    T = normalize(np.gradient(path, axis=0))
    rings = []
    for i in range(n):
        out = normalize(path[i] - HAIR_C)
        side = normalize(np.cross(T[i], out))
        out2 = normalize(np.cross(side, T[i]))
        w = halfw[i]; t = thick * (1.0 - 0.6 * i / max(n - 1, 1))
        rings.append([path[i] - side * w, path[i] + out2 * t, path[i] + side * w, path[i] - out2 * t * 0.6])
    rings = np.array(rings)
    cen = np.repeat(path[:, None, :], 4, axis=1).reshape(-1, 3)
    loft(rings, bone, swatch_uv("hair"), name, acc, cap_start=True, cap_end=True, wrap=True, centres=cen, flat=True, shade=shade)

def surf_pt(x, y, grow):
    """point `grow` metres outside the head at (x, y) on the front half"""
    return np.array([x, y, front_z(x, y, 0.0) - grow])

def clump_on_front(root, tip, bend, w0, bone, name, acc, grow=0.012, nseg=4, thick=0.007):
    """bang-type clump: starts at root (x, y) and ends at tip (x, y); `bend` is the sideways bulge of the middle (m)."""
    path = []; hw = []
    for i in range(nseg + 1):
        t = i / nseg
        x = lerp(root[0], tip[0], t) + bend * math.sin(math.pi * t)
        y = lerp(root[1], tip[1], t)
        path.append(surf_pt(x, y, grow + 0.003 * math.sin(math.pi * t)))
        hw.append(w0 * (1.0 - t ** 1.6) * (0.85 + 0.15 * math.sin(math.pi * t)))
    hw[-1] = 0.0
    blade(path, hw, thick, bone, name, acc)

HH_Y  = [1.24, 1.27, 1.30, 1.33, 1.37, 1.41, 1.445, 1.47, 1.485, 1.502]
HH_W  = [0.066, 0.090, 0.106, 0.112, 0.113, 0.112, 0.104, 0.086, 0.056, 0.0]
HH_ZF = [-0.020, -0.040, -0.070, -0.090, -0.095, -0.095, -0.090, -0.070, -0.042, 0.0]
HH_ZB = [0.056, 0.080, 0.102, 0.112, 0.115, 0.112, 0.105, 0.086, 0.054, 0.0]
hh_w = spline(HH_Y, HH_W); hh_zf = spline(HH_Y, HH_ZF); hh_zb = spline(HH_Y, HH_ZB)
def hair_point(y, ang, ex=2.4, grow=0.0):
    hw = float(hh_w(y)) + grow; zf = float(hh_zf(y)) - grow; zb = float(hh_zb(y)) + grow
    zc = (zf + zb) / 2; hd = (zb - zf) / 2
    c, s = math.cos(ang), math.sin(ang)
    return np.array([hw * math.copysign(abs(s) ** (2 / ex), s), y, zc - hd * math.copysign(abs(c) ** (2 / ex), c)])

def build_hair(acc):
    hb = BI["head"]
    # --- cranium cap: big faceted dome, lower edge choppy; the face and the ears stay free
    ncol = 24; ang0 = [360.0 * k / ncol for k in range(ncol)]
    jit = [0.0, 0.010, -0.006, 0.014, 0.002, -0.010, 0.008, 0.0]
    def low(a):
        a = abs(((a + 180) % 360) - 180)                  # 0 = front, 180 = back
        pts = [(0, 1.448), (22, 1.448), (42, 1.420), (62, 1.404), (88, 1.402), (100, 1.396), (112, 1.318), (135, 1.290), (180, 1.270)]
        return float(np.interp(a, [p[0] for p in pts], [p[1] for p in pts]))
    rows = []
    nr = 6
    for r in range(nr + 1):
        s = r / nr; ring = []
        for k, a in enumerate(ang0):
            yl = low(a) + (jit[k % len(jit)] if r == 0 else 0.0)
            y = lerp(yl, 1.499, s ** 0.85)
            p = hair_point(y, math.radians(a))
            if r == 0: p[1] = yl
            ring.append(p)
        rows.append(ring)
    loft(np.array(rows), hb, swatch_uv("hair"), "hair_cap", acc, cap_start=False, cap_end=True, wrap=True, flat=True, shade=hair_shade)
    # --- bangs: parted a little to her right, big pointed clumps swept across the forehead
    bangs = [((0.010, 1.492), (0.012, 1.398), -0.008, 0.038), ((0.040, 1.490), (0.062, 1.392), 0.006, 0.040), ((0.066, 1.480), (0.088, 1.366), 0.006, 0.034),
             ((-0.012, 1.492), (-0.026, 1.404), 0.006, 0.038), ((-0.038, 1.488), (-0.060, 1.396), -0.006, 0.040), ((-0.062, 1.478), (-0.090, 1.372), -0.006, 0.034),
             ((0.026, 1.494), (0.040, 1.420), 0.000, 0.030), ((-0.022, 1.494), (-0.040, 1.422), 0.000, 0.030), ((0.0, 1.494), (-0.004, 1.436), 0.0, 0.030)]
    for i, (root, tip, bend, w) in enumerate(bangs):
        clump_on_front(root, tip, bend, w, hb, "bang", acc, grow=0.014 + 0.003 * (i % 3), nseg=4, thick=0.010)
    # --- side locks framing the face, in front of the ears (down to the jaw), choppy ends
    for s in (-1, 1):
        for j, (top_y, bot_y, dx, w) in enumerate(((1.446, 1.312, 0.000, 0.040), (1.436, 1.286, 0.010, 0.030), (1.430, 1.340, -0.008, 0.030))):
            path = []; hw = []
            for i in range(5):
                t = i / 4
                y = lerp(top_y, bot_y, t); ang = math.radians(s * (60 + 6 * math.sin(math.pi * t) + 6 * dx * 100 * 0.1))
                p = head_point(y, ang, grow=0.016 + 0.008 * math.sin(math.pi * t))
                path.append(p); hw.append(w * (1 - t ** 1.7))
            hw[-1] = 0.0
            blade(path, hw, 0.011, hb, "sidelock", acc)
    # --- back / nape: short hanging clumps below the cap, behind the ears
    for k, (a_deg, y0, y1, w) in enumerate(((118, 1.350, 1.290, 0.034), (142, 1.335, 1.276, 0.040), (170, 1.325, 1.272, 0.040), (190, 1.325, 1.274, 0.040), (218, 1.335, 1.278, 0.040), (242, 1.350, 1.292, 0.034))):
        path = []; hw = []
        for i in range(4):
            t = i / 3; y = lerp(y0, y1, t)
            path.append(hair_point(y, math.radians(a_deg), grow=0.004 - 0.003 * t)); hw.append(w * (1 - t ** 1.8))
        hw[-1] = 0.0
        blade(path, hw, 0.010, hb, "nape", acc)
    # --- a few spikes on the crown, swept to the right like the concept
    for (x, z, dx, dz, ln) in ((0.030, -0.012, 0.045, 0.006, 0.040), (0.010, 0.020, 0.030, 0.026, 0.034), (-0.028, -0.020, -0.030, 0.010, 0.028)):
        base = np.array([x, 1.488, z]); tip = base + np.array([dx, ln * 0.55, dz])
        path = [base, (base + tip) / 2 + np.array([0, 0.004, 0]), tip]
        blade(path, [0.030, 0.020, 0.0], 0.010, hb, "spike", acc)

def build_pigtails(acc):
    for sx, ba, bb in ((-1, BI["pigL_a"], BI["pigL_b"]), (1, BI["pigR_a"], BI["pigR_b"])):
        root = np.array([sx * 0.104, 1.292, 0.044])
        # a short bushy tail behind the ear: four fanned, pointed locks
        for j, (dx, dz, ln, w, tilt) in enumerate(((0.000, 0.000, 0.112, 0.036, 0.020), (sx * 0.020, 0.010, 0.098, 0.028, 0.040), (-sx * 0.014, -0.004, 0.092, 0.026, -0.004), (sx * 0.008, 0.020, 0.084, 0.024, 0.026))):
            p0 = root + np.array([dx * 0.2, 0.0, dz * 0.2])
            pts_ = [p0, p0 + np.array([sx * tilt * 0.4 + dx * 0.5, -ln * 0.35, 0.006 + dz * 0.5]), p0 + np.array([sx * tilt + dx, -ln * 0.70, 0.010 + dz]), p0 + np.array([sx * tilt * 1.4 + dx * 1.3, -ln, 0.012 + dz * 1.2])]
            n = len(pts_); path = np.array(pts_)
            hw = [w * 0.80, w * 1.15, w * 0.80, 0.0]
            T = normalize(np.gradient(path, axis=0)); rings = []
            for i in range(n):
                out = normalize(np.array([sx * 0.8, 0.0, 0.6]))
                side = normalize(np.cross(T[i], out)); out2 = normalize(np.cross(side, T[i]))
                rings.append([path[i] - side * hw[i], path[i] + out2 * 0.015, path[i] + side * hw[i], path[i] - out2 * 0.012])
            rings = np.array(rings); cen = np.repeat(path[:, None, :], 4, axis=1).reshape(-1, 3)
            bones = np.array([ba, ba, bb, bb])
            loft(rings, bones, swatch_uv("hair"), "pigtail", acc, cap_start=True, cap_end=True, wrap=True, centres=cen, flat=True, shade=hair_shade)
        # orange-red bow facing the front, tied over the root: knot + two flat loops (outer-up and outer-down)
        k = root + np.array([sx * 0.016, 0.004, -0.014])
        ellipsoid(k, 0.0085, 0.0095, 0.0070, 8, 5, ba, swatch_uv("bow_dark"), "bow_knot", acc, flat=True)
        for ang in (28, -28):
            d = np.array([sx * math.cos(math.radians(ang)), math.sin(math.radians(ang)), 0.0])
            ell_rot = rot_z(math.radians(ang * sx))
            ellipsoid(k + d * 0.020 + np.array([0, 0, -0.001]), 0.0185, 0.0105, 0.0050, 10, 5, ba, swatch_uv("bow"), "bow_loop", acc, rot=ell_rot, flat=True, shade=tone_shade("bow", "bow", "bow_dark"))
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


# ----------------------------------------------------------------------------------------------
# body: neck, blouse torso, big flat collar, ribbon, high-waisted A-line skirt, arms, hands, legs, socks, loafers
# ----------------------------------------------------------------------------------------------
def ring_xz(y, hx, hz, zc, nu, ex=2.2):
    out = []
    for k in range(nu):
        a = 2 * math.pi * k / nu
        c, s = math.cos(a), math.sin(a)
        out.append((hx * math.copysign(abs(s) ** (2 / ex), s), y, zc - hz * math.copysign(abs(c) ** (2 / ex), c)))
    return out

def build_neck(acc):
    ys = np.linspace(1.225, 1.300, 5)
    path = np.array([(0.0, y, 0.006) for y in ys])
    sweep(path, [0.034, 0.0315, 0.030, 0.030, 0.031], dcount(16, 8), BI["neck"], const_uv("skin"), "neck", acc)

def build_torso(acc):
    nu = dcount(28, 12)
    rows = [  # y, hx, hz, zc, bone
        (0.880, 0.106, 0.076, 0.000, "root"), (0.930, 0.099, 0.072, 0.000, "spine"), (1.000, 0.099, 0.073, 0.000, "spine"),
        (1.045, 0.106, 0.078, -0.002, "chest"), (1.100, 0.114, 0.080, -0.004, "chest"), (1.155, 0.124, 0.080, -0.005, "chest"),
        (1.195, 0.134, 0.074, -0.002, "chest"), (1.222, 0.130, 0.064, 0.002, "chest"), (1.243, 0.092, 0.055, 0.004, "chest"), (1.262, 0.050, 0.044, 0.006, "chest"),
    ]
    rings = np.array([ring_xz(y, hx, hz, zc, nu) for (y, hx, hz, zc, _) in rows])
    bones = np.array([BI[b] for (*_, b) in rows])
    loft(rings, bones, swatch_uv("blouse"), "torso", acc, cap_start=True, cap_end=True, flat=False)

TORSO_ROWS = [(0.880, 0.106, 0.076, 0.000), (0.930, 0.099, 0.072, 0.000), (1.000, 0.099, 0.073, 0.000), (1.045, 0.106, 0.078, -0.002), (1.100, 0.114, 0.080, -0.004),
              (1.155, 0.124, 0.080, -0.005), (1.195, 0.134, 0.074, -0.002), (1.222, 0.130, 0.064, 0.002), (1.243, 0.092, 0.055, 0.004), (1.262, 0.050, 0.044, 0.006)]
def torso_front_z(x, y):
    ys = [r[0] for r in TORSO_ROWS]
    hx = float(np.interp(y, ys, [r[1] for r in TORSO_ROWS])); hz = float(np.interp(y, ys, [r[2] for r in TORSO_ROWS])); zc = float(np.interp(y, ys, [r[3] for r in TORSO_ROWS]))
    r = min(abs(x) / hx, 0.995)
    return zc - hz * (1.0 - r ** 2.2) ** (1.0 / 2.2)

def build_collar(acc):
    """two big flat pointed wings lying on the shoulders and chest (the 70s collar of the concept) + a low stand at the back of the neck"""
    for sx in (-1, 1):
        poly = [(0.012, 1.198), (0.028, 1.262), (0.074, 1.252), (0.121, 1.222), (0.116, 1.118)]
        poly = [(sx * x, y) for x, y in poly]
        cen = (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
        n = 4; P3 = []; T = []
        def pt(x, y):
            return np.array([x, y, torso_front_z(x, y) - 0.0065])
        for i in range(len(poly)):
            a, b = poly[i], poly[(i + 1) % len(poly)]
            base = len(P3)
            idx = {}
            for r in range(n + 1):
                for c in range(n + 1 - r):
                    # barycentric point between cen, a, b
                    wa, wb = r / n, c / n; wc = 1 - wa - wb
                    x = cen[0] * wc + a[0] * wa + b[0] * wb; y = cen[1] * wc + a[1] * wa + b[1] * wb
                    idx[(r, c)] = len(P3); P3.append(pt(x, y))
            for r in range(n):
                for c in range(n - r):
                    T.append((idx[(r, c)], idx[(r + 1, c)], idx[(r, c + 1)]))
                    if c < n - r - 1: T.append((idx[(r + 1, c)], idx[(r + 1, c + 1)], idx[(r, c + 1)]))
        P3 = np.array(P3); T = np.array(T)
        fn = np.cross(P3[T[:, 1]] - P3[T[:, 0]], P3[T[:, 2]] - P3[T[:, 0]])
        T[fn[:, 2] > 0] = T[fn[:, 2] > 0][:, [0, 2, 1]]
        acc.add(P3, T, np.tile(swatch_uv("collar"), (len(P3), 1)), BI["chest"], "collar")
        # thin dark edge line along the outer and lower edges, so the collar reads against the blouse
        for (a_, b_) in ((poly[2], poly[3]), (poly[3], poly[4]), (poly[4], poly[0])):
            m = 8; line_pts = [(lerp(a_[0], b_[0], i / m), lerp(a_[1], b_[1], i / m)) for i in range(m + 1)]
            L = []; R = []
            for i, (x, y) in enumerate(line_pts):
                p0 = line_pts[max(i - 1, 0)]; p1 = line_pts[min(i + 1, m)]
                tx, ty = p1[0] - p0[0], p1[1] - p0[1]; l = math.hypot(tx, ty) or 1
                nx, ny = -ty / l * 0.0011, tx / l * 0.0011
                L.append(np.array([x + nx, y + ny, torso_front_z(x + nx, y + ny) - 0.0078])); R.append(np.array([x - nx, y - ny, torso_front_z(x - nx, y - ny) - 0.0078]))
            Pe = np.array(L + R); Te = []
            for i in range(m): Te += [(i, m + 1 + i, i + 1), (i + 1, m + 1 + i, m + 2 + i)]
            Te = np.array(Te); fe = np.cross(Pe[Te[:, 1]] - Pe[Te[:, 0]], Pe[Te[:, 2]] - Pe[Te[:, 0]])
            Te[fe[:, 2] > 0] = Te[fe[:, 2] > 0][:, [0, 2, 1]]
            acc.add(Pe, Te, np.tile(swatch_uv("collar_edge"), (len(Pe), 1)), BI["chest"], "collar_edge", flat=True)
    stand = np.array([(0.0, 1.246, 0.008), (0.0, 1.258, 0.010), (0.0, 1.268, 0.010)])
    sweep(stand, [0.041, 0.0395, 0.0385], dcount(18, 10), BI["chest"], const_uv("collar"), "collar_stand", acc)

def build_tie(acc):
    ellipsoid((0.0, 1.196, -0.074), 0.0095, 0.0095, 0.0075, 8, 5, BI["chest"], swatch_uv("ribbon"), "tie_knot", acc, flat=True)
    for sx, zoff in ((-1, 0.0), (1, 0.003)):
        path = np.array([(sx * 0.003, 1.186, -0.080 - zoff), (sx * 0.006, 1.140, -0.087 - zoff), (sx * 0.010, 1.085, -0.092 - zoff), (sx * 0.014, 1.030, -0.094 - zoff), (sx * 0.020, 0.972, -0.092 - zoff)])
        rad = np.array([(0.0090, 0.0020), (0.0098, 0.0020), (0.0102, 0.0020), (0.0102, 0.0020), (0.0086, 0.0020)])
        sweep(path, rad, 6, BI["tie"], const_uv("ribbon" if sx < 0 else "ribbon_dark"), "tie_tail", acc, cap_end=True, ref=np.array([0.0, 0.0, -1.0]), flat=True)

def build_skirt(acc):
    nc = 16
    ys = [0.935, 0.725, 0.520]
    hx = [0.108, 0.205, 0.302]; hz = [0.086, 0.170, 0.262]
    def sector(k):
        a = (k / nc) * 360.0
        return int(((a + 45.0) % 360.0) // 90.0)
    sector_bones = {0: "skirtF", 1: "skirtR", 2: "skirtB", 3: "skirtL"}
    rings = []; bones = []
    for i, y in enumerate(ys):
        ring = []; br = []
        for k in range(nc):
            a = 2 * math.pi * k / nc
            ring.append((hx[i] * math.sin(a), y, -hz[i] * math.cos(a)))
            br.append(BI[sector_bones[sector(k)]])
        rings.append(ring); bones.append(br)
    last = np.array(rings[-1]); inner = last * np.array([0.95, 1.0, 0.95]) + np.array([0, 0.012, 0])
    rings.append(inner.tolist()); bones.append(bones[-1])
    loft(np.array(rings), np.array(bones), swatch_uv("skirt"), "skirt", acc, wrap=True, flat=True, shade=tone_shade("skirt_lt", "skirt", "skirt_dark", lo=-0.05, hi=0.35),
         centres=np.repeat(np.array([[0, 0.8, 0]]), len(rings) * nc, axis=0))
    # high waistband
    wp = np.array([(0.0, 0.925, 0.0), (0.0, 0.975, 0.0), (0.0, 1.022, 0.0)])
    sweep(wp, [(0.110, 0.088), (0.104, 0.082), (0.100, 0.078)], 28, BI["root"], const_uv("band"), "waistband", acc, cap_start=False, cap_end=False, ex=2.2)

def build_arm(acc, sx):
    up = BI["armL_up"] if sx < 0 else BI["armR_up"]; lo = BI["armL_lo"] if sx < 0 else BI["armR_lo"]; hd = BI["handL"] if sx < 0 else BI["handR"]
    S = np.array([sx * 0.142, 1.205, 0.000]); E = np.array([sx * 0.172, 0.935, 0.000]); Wr = np.array([sx * 0.196, 0.705, 0.008])
    n1, n2 = dcount(6, 3), dcount(6, 3)
    seg1 = [S + (E - S) * (k / n1) for k in range(n1)]
    tE = normalize(E - S) * 0.004
    path = np.array(seg1 + [E - tE, E + tE] + [E + (Wr - E) * ((k + 1) / n2) for k in range(1, n2)] + [Wr])
    split = len(seg1) + 1
    u = np.linspace(0, 1, len(path))
    rad = spline([0, 0.10, 0.30, 0.50, 0.55, 0.75, 0.92, 1.0], [0.031, 0.037, 0.036, 0.030, 0.030, 0.029, 0.026, 0.0235])(u)
    bones = np.array([up if i < split else lo for i in range(len(path))])
    sweep(path, rad, dcount(14, 8), bones, const_uv("blouse"), "sleeve", acc, cap_start=False, cap_end=True)
    ellipsoid(S + np.array([sx * 0.002, 0.002, 0]), 0.036, 0.034, 0.036, dcount(10, 6), dcount(6, 4), up, swatch_uv("blouse"), "shoulder", acc)
    tw = normalize(Wr - E)
    cuff = np.array([Wr - tw * 0.050, Wr - tw * 0.020, Wr + tw * 0.004])
    sweep(cuff, [0.0265, 0.0295, 0.0270], dcount(14, 8), lo, const_uv("cuff"), "cuff", acc, cap_start=False, cap_end=True)
    wr = np.array([Wr - tw * 0.020, Wr + tw * 0.012, Wr + tw * 0.030])
    sweep(wr, [0.0150, 0.0150, 0.0160], dcount(10, 6), hd, const_uv("skin"), "wrist", acc, cap_start=True, cap_end=False)
    pc = Wr + np.array([0.0, -0.043, 0.0])
    ellipsoid(pc, 0.0095, 0.040, 0.0170, dcount(10, 6), dcount(8, 5), hd, swatch_uv("skin"), "palm", acc)
    base_y = Wr[1] - 0.074
    inward = -sx
    fingers = [(-0.0100, 0.021, 0.018, 0.015, 0.0058), (-0.0033, 0.024, 0.020, 0.017, 0.0060), (0.0033, 0.022, 0.018, 0.015, 0.0058), (0.0098, 0.017, 0.014, 0.012, 0.0052)]
    for (dz, l1, l2, l3, rr) in fingers:
        p0 = np.array([Wr[0], base_y, Wr[2] + dz])
        p1 = p0 + np.array([inward * 0.003, -l1, 0.0]); p2 = p1 + np.array([inward * 0.008, -l2, 0.0]); p3 = p2 + np.array([inward * 0.011, -l3 * 0.9, 0.0])
        sweep(np.array([p0, p1, p2, p3]), [rr, rr, rr * 0.92, rr * 0.8], dcount(6, 5), hd, const_uv("skin"), "finger", acc, cap_end=True)
    th0 = np.array([Wr[0] + inward * 0.004, Wr[1] - 0.044, Wr[2] - 0.0150])
    th = np.array([th0, th0 + np.array([inward * 0.002, -0.017, -0.007]), th0 + np.array([inward * 0.006, -0.034, -0.010]), th0 + np.array([inward * 0.011, -0.048, -0.009])])
    sweep(th, [0.0074, 0.0068, 0.0062, 0.0053], dcount(6, 5), hd, const_uv("skin"), "thumb", acc, cap_end=True)

def build_leg(acc, sx):
    th = BI["thighL"] if sx < 0 else BI["thighR"]; sh = BI["shinL"] if sx < 0 else BI["shinR"]; ft = BI["footL"] if sx < 0 else BI["footR"]
    H = np.array([sx * 0.074, 0.830, 0.0]); K = np.array([sx * 0.079, 0.420, 0.0]); A = np.array([sx * 0.082, 0.085, 0.0])
    n1, n2 = dcount(5, 3), dcount(6, 3)
    seg1 = [H + (K - H) * (k / n1) for k in range(n1)]
    tK = normalize(K - H) * 0.004
    path = np.array(seg1 + [K - tK, K + tK] + [K + (A - K) * ((k + 1) / n2) for k in range(1, n2)] + [A])
    split = len(seg1) + 1
    u = np.linspace(0, 1, len(path))
    rad = spline([0, 0.30, 0.50, 0.55, 0.72, 1.0], [0.049, 0.045, 0.039, 0.039, 0.038, 0.0245])(u)
    bones = np.array([th if i < split else sh for i in range(len(path))])
    sweep(path, rad, dcount(14, 8), bones, const_uv("skin"), "leg", acc)
    # cream knee socks to just below the knee
    y0, y1 = 0.088, 0.352
    ys_leg = path[:, 1][::-1]; rs_leg = np.asarray(rad)[::-1]
    sp = np.array([(sx * (0.0825 - 0.0035 * (y - y0) / (y1 - y0)), y, 0.0) for y in np.linspace(y0, y1, dcount(7, 4))])
    srad = [float(np.interp(y, ys_leg, rs_leg)) + 0.0030 for y in sp[:, 1]]
    sweep(sp, srad, dcount(14, 8), sh, const_uv("sock"), "sock", acc, cap_start=True, cap_end=False)
    bp = np.array([(sp[-1][0], y1 - 0.002, 0.0), (sp[-1][0], y1 + 0.016, 0.0)])
    sweep(bp, [srad[-1] + 0.0020, srad[-1] + 0.0025], dcount(14, 8), sh, const_uv("sock_sh"), "sock_top", acc, cap_start=False, cap_end=True)
    # loafer: low heel, round toe, a strap across the vamp
    x0 = sx * 0.082
    tab = [(0.00, 0.0270, 0.066), (0.14, 0.0325, 0.074), (0.38, 0.0340, 0.062), (0.62, 0.0335, 0.046), (0.84, 0.0275, 0.034), (1.00, 0.0100, 0.024)]
    nr = dcount(9, 6); uu = np.linspace(0, 1, nr)
    ws = np.interp(uu, [t[0] for t in tab], [t[1] for t in tab]); tops = np.interp(uu, [t[0] for t in tab], [t[2] for t in tab])
    rings = []; nu = dcount(12, 8)
    for i, u_ in enumerate(uu):
        z = 0.050 - 0.205 * u_
        yb = 0.022 if u_ < 0.38 else lerp(0.022, 0.010, (u_ - 0.38) / 0.62)       # heel lifts the sole
        yc = (tops[i] + yb) / 2; hh = (tops[i] - yb) / 2
        r = []
        for k in range(nu):
            a = 2 * math.pi * k / nu
            c, s = math.cos(a), math.sin(a)
            r.append((x0 + ws[i] * math.copysign(abs(s) ** (2 / 2.6), s), yc + hh * math.copysign(abs(c) ** (2 / 2.6), c), z))
        rings.append(r)
    loft(np.array(rings), ft, swatch_uv("shoe"), "shoe", acc, cap_start=True, cap_end=True, centres=np.repeat(np.array([[x0, 0.04, -0.05]]), nr * nu, axis=0))
    # sole + heel block
    rings = []
    for i, u_ in enumerate(uu):
        z = 0.052 - 0.209 * u_
        yb = 0.022 if u_ < 0.38 else lerp(0.022, 0.010, (u_ - 0.38) / 0.62)
        r = []
        for k in range(nu):
            a = 2 * math.pi * k / nu
            c, s = math.cos(a), math.sin(a)
            r.append((x0 + (ws[i] + 0.0012) * math.copysign(abs(s) ** (2 / 3.0), s), (yb * 0.5) + (yb * 0.5) * math.copysign(abs(c) ** (2 / 3.0), c) * (1 if u_ < 0.40 else 1), z))
        rings.append(r)
    for rr in rings:   # heel block down to the floor behind
        pass
    loft(np.array(rings), ft, swatch_uv("sole"), "sole", acc, cap_start=True, cap_end=True, centres=np.repeat(np.array([[x0, 0.01, -0.05]]), nr * nu, axis=0))
    heel = np.array([(x0, 0.011, 0.040), (x0, 0.011, 0.040)])
    ellipsoid((x0, 0.011, 0.034), 0.0245, 0.0115, 0.0200, 10, 5, ft, swatch_uv("shoe_dk"), "heel", acc)

def build_all():
    acc = Acc()
    build_head(acc); build_lids(acc); build_hair(acc); build_pigtails(acc)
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
SIT_DY = HIP_Y - SEAT_TOP / GIRL_SCALE - SIT_PELVIS     # (negative of the) root drop of the seated pose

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
    P["skirtF"] = (56.0, 0, 0); P["skirtB"] = (-14.0, 0, 0); P["skirtL"] = (0, 0, -9.0); P["skirtR"] = (0, 0, 9.0)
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
    L.append("#define GIRL_STRIDE %.4ff" % (2 * 2 * (HIP_Y - 0.078) * math.sin(math.radians(26.0)) * GIRL_SCALE))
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
