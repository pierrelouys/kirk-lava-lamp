#!/usr/bin/env python3
"""
Procedural asset generator for KIRK LAVA LAMP.

Writes into ../assets :
  *.ply   Stanford PLY (ascii) with x y z nx ny nz s t r g b  - the layout M3D's
          M3D_LoadModelPLY() reads (same as the M3D samples).
  *.png   textures (24-bit RGB or 32-bit RGBA; no palettes on purpose)
  ../app/assets_manifest.h   constants shared with the C++ code

Conventions (same as M3D / Blender export): Y up, -Z forward, CCW front faces.
All static models are baked in WORLD coordinates, so the game renders them with
an identity transform.  Every UV stays inside [0,1] (no reliance on wrap mode).

Usage:  python3 tools/gen_assets.py [--flip-winding] [--preview]
Needs:  numpy, Pillow
"""
import math, os, sys, argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
OUT = os.path.join(ROOT, "assets")
OUT_MODELS = os.path.join(OUT, "models")
OUT_TEX = os.path.join(OUT, "tex")
RES = os.path.join(ROOT, "resources")
MANIFEST = os.path.join(ROOT, "app", "assets_manifest.h")

# ----------------------------------------------------------------------------
# World layout (units; 1 unit ~ 0.5 m)
# ----------------------------------------------------------------------------
RX0, RX1 = -9.0, 9.0       # room x extent
RZ0, RZ1 = -8.0, 7.0       # room z extent (back wall at RZ0)
RH = 6.0                   # ceiling height
CRED_TOP = 1.6             # credenza top
LAMP_X, LAMP_Z = 0.0, -7.1
BASE_H = 0.48              # lamp base height (glass starts here)
GLASS_R = 0.62
GLASS_H = 3.05
GLASS_Y0 = CRED_TOP + BASE_H
CAP_H = 0.36
TV_POS = (7.2, -1.6)
TV_FACE = (-1.0, 2.0)      # point the TV looks at (x, z)

rng = np.random.default_rng(1977)
FLIP = False
FLIP_V = True      # PLY t = 1 - v (Blender convention; the M3D samples are exported that way)

# ----------------------------------------------------------------------------
# Mesh
# ----------------------------------------------------------------------------
class Mesh:
    def __init__(self):
        self.v = []   # [x,y,z,nx,ny,nz,u,v,r,g,b]
        self.f = []

    def add(self, p, n=(0, 1, 0), uv=(0, 0), col=(255, 255, 255)):
        self.v.append([float(p[0]), float(p[1]), float(p[2]), float(n[0]), float(n[1]), float(n[2]), float(uv[0]), float(uv[1]), float(col[0]), float(col[1]), float(col[2])])
        return len(self.v) - 1

    def tri(self, a, b, c):
        self.f.append((a, b, c))

    def quad(self, a, b, c, d):
        self.f.append((a, b, c)); self.f.append((a, c, d))

    def pos(self, i):
        return np.array(self.v[i][0:3], dtype=float)

    def merge(self, o):
        base = len(self.v)
        self.v.extend([list(x) for x in o.v])
        self.f.extend([(a + base, b + base, c + base) for a, b, c in o.f])
        return self

    def recompute_normals(self, only=None):
        """Smooth area-weighted vertex normals from the faces."""
        n = np.zeros((len(self.v), 3))
        for a, b, c in self.f:
            pa, pb, pc = self.pos(a), self.pos(b), self.pos(c)
            fn = np.cross(pb - pa, pc - pa)
            n[a] += fn; n[b] += fn; n[c] += fn
        for i in range(len(self.v)):
            l = np.linalg.norm(n[i])
            if l > 1e-12:
                n[i] /= l
                self.v[i][3:6] = list(n[i])

    def xform(self, M):
        M = np.array(M, dtype=float)
        R = M[:3, :3]
        Rn = np.linalg.inv(R).T
        for v in self.v:
            p = M @ np.array([v[0], v[1], v[2], 1.0])
            v[0], v[1], v[2] = p[0], p[1], p[2]
            nn = Rn @ np.array(v[3:6])
            l = np.linalg.norm(nn)
            if l > 1e-12: nn /= l
            v[3], v[4], v[5] = nn
        if np.linalg.det(R) < 0:                       # mirrored: keep CCW
            self.f = [(a, c, b) for a, b, c in self.f]
        return self

    def tint(self, rgb):
        for v in self.v:
            v[8] = int(v[8] * rgb[0] / 255); v[9] = int(v[9] * rgb[1] / 255); v[10] = int(v[10] * rgb[2] / 255)
        return self

    def uv_remap(self, u0, v0, u1, v1):
        """Squeeze this mesh's 0..1 UVs into a sub-rectangle (texture atlas)."""
        for v in self.v:
            v[6] = u0 + v[6] * (u1 - u0); v[7] = v0 + v[7] * (v1 - v0)
        return self

    def save(self, name):
        path = os.path.join(OUT_MODELS, name + ".ply")
        faces = self.f
        if FLIP:
            faces = [(a, c, b) for a, b, c in faces]
            # normals stay as authored (they describe the intended outside)
        with open(path, "w", newline="\n") as fh:
            fh.write("ply\nformat ascii 1.0\ncomment kirk-lava-lamp generated\n")
            fh.write("element vertex %d\n" % len(self.v))
            for p in ("x", "y", "z", "nx", "ny", "nz", "s", "t"):
                fh.write("property float %s\n" % p)
            for p in ("red", "green", "blue"):
                fh.write("property uchar %s\n" % p)
            fh.write("element face %d\nproperty list uchar uint vertex_indices\nend_header\n" % len(faces))
            for v in self.v:
                u = min(1.0, max(0.0, v[6])); w = min(1.0, max(0.0, v[7]))
                if FLIP_V: w = 1.0 - w
                fh.write("%.4f %.4f %.4f %.4f %.4f %.4f %.4f %.4f %d %d %d\n" % (
                    v[0], v[1], v[2], v[3], v[4], v[5], u, w,
                    max(0, min(255, int(v[8]))), max(0, min(255, int(v[9]))), max(0, min(255, int(v[10])))))
            for a, b, c in faces:
                fh.write("3 %d %d %d\n" % (a, b, c))
        return len(self.v), len(faces)


def T(x=0, y=0, z=0):
    M = np.eye(4); M[0, 3], M[1, 3], M[2, 3] = x, y, z; return M

def RY(deg):
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    M = np.eye(4); M[0, 0], M[0, 2], M[2, 0], M[2, 2] = c, s, -s, c; return M

def RX(deg):
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    M = np.eye(4); M[1, 1], M[1, 2], M[2, 1], M[2, 2] = c, -s, s, c; return M

def RZ(deg):
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    M = np.eye(4); M[0, 0], M[0, 1], M[1, 0], M[1, 1] = c, -s, s, c; return M

def SC(x=1, y=None, z=None):
    y = x if y is None else y; z = x if z is None else z
    M = np.eye(4); M[0, 0], M[1, 1], M[2, 2] = x, y, z; return M


def facing_angle(px, pz, tx, tz):
    """Y rotation that turns a local +Z facing model to look at (tx,tz)."""
    return math.degrees(math.atan2(tx - px, tz - pz))

# ---- parametric surface (smooth) -------------------------------------------
def surface(f, nu, nv, wrap_u=True, flip=False, col=(255, 255, 255)):
    """f(u,v)->xyz with u,v in 0..1.  u runs around, v runs along the profile.
    Orientation: u toward +Z at +X side, v up  => outward normals."""
    m = Mesh()
    cols = nu + 1
    for j in range(nv + 1):
        for i in range(nu + 1):
            u, v = i / nu, j / nv
            m.add(f(u, v), (0, 1, 0), (u, v), col)
    for j in range(nv):
        for i in range(nu):
            a = j * cols + i; b = a + 1; c = a + cols + 1; d = a + cols
            p = [m.pos(a), m.pos(b), m.pos(c), m.pos(d)]
            # skip fully degenerate quads (poles)
            if np.linalg.norm(np.cross(p[1] - p[0], p[3] - p[0])) < 1e-12 and np.linalg.norm(np.cross(p[1] - p[2], p[3] - p[2])) < 1e-12:
                continue
            if flip: m.quad(a, b, c, d)
            else:    m.quad(b, a, d, c)
    # smooth normals, welding the seam
    m.recompute_normals()
    if wrap_u:
        for j in range(nv + 1):
            a = j * cols; b = a + nu
            n = np.array(m.v[a][3:6]) + np.array(m.v[b][3:6])
            l = np.linalg.norm(n)
            if l > 1e-12:
                n /= l; m.v[a][3:6] = list(n); m.v[b][3:6] = list(n)
    return m


def lathe(profile, seg=24, col=(255, 255, 255), vmap=None):
    """Revolve [(r,y),...] (bottom->top) around Y. Duplicate a point for a hard edge."""
    pts = list(profile)
    total = 0.0; acc = [0.0]
    for i in range(1, len(pts)):
        total += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); acc.append(total)
    total = max(total, 1e-9)
    nv = len(pts) - 1

    def f(u, v):
        # v in 0..1 over profile index
        k = v * nv; i = min(int(k), nv - 1); t = k - i
        r = pts[i][0] * (1 - t) + pts[i + 1][0] * t
        y = pts[i][1] * (1 - t) + pts[i + 1][1] * t
        a = u * 2 * math.pi
        return (r * math.cos(a), y, r * math.sin(a))
    # build manually so each profile point is its own ring (hard edges for duplicates)
    m = Mesh(); cols = seg + 1
    for j, (r, y) in enumerate(pts):
        for i in range(seg + 1):
            u = i / seg; a = u * 2 * math.pi
            vv = acc[j] / total if vmap is None else vmap(j, y)
            m.add((r * math.cos(a), y, r * math.sin(a)), (0, 1, 0), (u, vv), col)
    for j in range(nv):
        if abs(pts[j][0] - pts[j + 1][0]) < 1e-9 and abs(pts[j][1] - pts[j + 1][1]) < 1e-9:
            continue
        for i in range(seg):
            a = j * cols + i; b = a + 1; c = a + cols + 1; d = a + cols
            m.quad(b, a, d, c)
    m.recompute_normals()
    for j in range(len(pts)):
        a = j * cols; b = a + seg
        n = np.array(m.v[a][3:6]) + np.array(m.v[b][3:6]); l = np.linalg.norm(n)
        if l > 1e-12:
            n /= l; m.v[a][3:6] = list(n); m.v[b][3:6] = list(n)
    return m


def _sc(w, e):
    c = math.cos(w); return math.copysign(abs(c) ** e, c)

def _ss(w, e):
    s = math.sin(w); return math.copysign(abs(s) ** e, s)

def superellipsoid(sx, sy, sz, e1=0.3, e2=0.3, nu=20, nv=12, col=(255, 255, 255)):
    """Soft box / cushion, size = full extents, centred at origin."""
    def f(u, v):
        th = u * 2 * math.pi; ph = (v - 0.5) * math.pi
        return (0.5 * sx * _sc(ph, e1) * _sc(th, e2), 0.5 * sy * _ss(ph, e1), 0.5 * sz * _sc(ph, e1) * _ss(th, e2))
    return surface(f, nu, nv, True, False, col)


def sphere(r=1.0, nu=16, nv=10, col=(255, 255, 255)):
    def f(u, v):
        th = u * 2 * math.pi; ph = (v - 0.5) * math.pi
        return (r * math.cos(ph) * math.cos(th), r * math.sin(ph), r * math.cos(ph) * math.sin(th))
    return surface(f, nu, nv, True, False, col)


def dome(r=1.0, nu=20, nv=6, col=(255, 255, 255)):
    def f(u, v):
        th = u * 2 * math.pi; ph = v * 0.5 * math.pi
        return (r * math.cos(ph) * math.cos(th), r * math.sin(ph), r * math.cos(ph) * math.sin(th))
    return surface(f, nu, nv, True, False, col)


def cylinder(r, h, seg=16, caps=True, col=(255, 255, 255), r2=None):
    r2 = r if r2 is None else r2
    prof = []
    if caps: prof += [(0, 0), (r, 0)]
    else:    prof += [(r, 0)]
    prof += [(r, 0), (r2, h)] if caps else [(r2, h)]
    if caps: prof += [(r2, h), (0, h)]
    return lathe(prof, seg, col)


def box(sx, sy, sz, col=(255, 255, 255), uv=None, faces="all", seg=None):
    """Flat-shaded axis aligned box centred at origin. uv: per face (u0,v0,u1,v1) dict or single rect.
    seg: if set, every face is cut into cells of at most this size (UVs interpolate, so the look is unchanged).
    Needed for room-long boxes: the PSP GE drops a triangle outright when it reaches behind the camera or far outside
    the screen, so a single 18 m triangle vanishes as soon as the viewer stands inside the room."""
    m = Mesh(); hx, hy, hz = sx / 2, sy / 2, sz / 2
    defs = {
        "+x": ((hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (1, 0, 0)),
        "-x": ((-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz), (-1, 0, 0)),
        "+y": ((-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz), (0, 1, 0)),
        "-y": ((-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz), (0, -1, 0)),
        "+z": ((-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz), (0, 0, 1)),
        "-z": ((hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz), (0, 0, -1)),
    }
    for k, (a, b, c, d, n) in defs.items():
        if faces != "all" and k not in faces: continue
        r = uv.get(k, (0, 0, 1, 1)) if isinstance(uv, dict) else (uv or (0, 0, 1, 1))
        u0, v0, u1, v1 = r
        if seg:
            ln = lambda p, q: float(np.linalg.norm(np.array(p, float) - np.array(q, float)))
            nx = max(1, int(np.ceil(ln(a, b) / seg - 1e-6))); ny = max(1, int(np.ceil(ln(a, d) / seg - 1e-6)))
            m.merge(grid_quad(a, b, c, d, nx, ny, n, col, cell_uv=False, uvrect=(u0, v0, u1, v1)))
            continue
        i0 = m.add(a, n, (u0, v0), col); i1 = m.add(b, n, (u1, v0), col)
        i2 = m.add(c, n, (u1, v1), col); i3 = m.add(d, n, (u0, v1), col)
        m.quad(i0, i1, i2, i3)
    return m


def grid_quad(p0, p1, p2, p3, nx, ny, n, col=(255, 255, 255), cell_uv=True, uvrect=(0, 0, 1, 1), jitter=None):
    """Quad p0-p1-p2-p3 (CCW seen from outside) subdivided nx*ny, each cell with own verts.
    cell_uv=True: every cell spans the whole uv rect (tiled texture without wrap)."""
    m = Mesh(); P = [np.array(p, float) for p in (p0, p1, p2, p3)]
    u0, v0, u1, v1 = uvrect
    def pt(s, t):
        a = P[0] * (1 - s) + P[1] * s; b = P[3] * (1 - s) + P[2] * s
        return a * (1 - t) + b * t
    for j in range(ny):
        for i in range(nx):
            s0, s1, t0, t1 = i / nx, (i + 1) / nx, j / ny, (j + 1) / ny
            if cell_uv: uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            else:
                uvs = [(u0 + (u1 - u0) * s0, v0 + (v1 - v0) * t0), (u0 + (u1 - u0) * s1, v0 + (v1 - v0) * t0),
                       (u0 + (u1 - u0) * s1, v0 + (v1 - v0) * t1), (u0 + (u1 - u0) * s0, v0 + (v1 - v0) * t1)]
            ids = [m.add(pt(s, t), n, uv, col) for (s, t), uv in zip([(s0, t0), (s1, t0), (s1, t1), (s0, t1)], uvs)]
            m.quad(*ids)
    return m


# ----------------------------------------------------------------------------
# Textures (procedural)
# ----------------------------------------------------------------------------
# Textures that get hardware mip levels. M3D loads <name>_mip1.png (1/2 size) and <name>_mip2.png (1/4 size)
# from beside <name>.png (only when the mipmap switch is on during M3D_LoadTexture; see Scene::load).
# Level 0 is never touched; the smaller levels are an exact 2x2 box average of the level above.
MIP_TEX = ("floor",)


def write_mips(name, img):
    for lvl in (1, 2):
        img = img.reduce(2)
        img.save(os.path.join(OUT_TEX, "%s_mip%d.png" % (name, lvl)))


def save_tex(name, arr, alpha=None):
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    if alpha is not None:
        rgba = np.dstack([arr, np.clip(alpha, 0, 255).astype(np.uint8)])
        img = Image.fromarray(rgba, "RGBA")
    else:
        img = Image.fromarray(arr, "RGB")
    img.save(os.path.join(OUT_TEX, name + ".png"))
    if name in MIP_TEX:
        write_mips(name, img)


def smooth_noise(h, w, cell_y, cell_x):
    gh, gw = max(2, h // cell_y + 2), max(2, w // cell_x + 2)
    g = (rng.random((gh, gw)) * 255).astype(np.uint8)
    return np.asarray(Image.fromarray(g).resize((w, h), Image.BICUBIC), dtype=float) / 255.0


def fbm(h, w, base=32, octaves=4, ax=1.0):
    out = np.zeros((h, w)); amp = 1.0; tot = 0
    for o in range(octaves):
        cy = max(1, int(base / (2 ** o))); cx = max(1, int(base * ax / (2 ** o)))
        out += amp * smooth_noise(h, w, cy, cx); tot += amp; amp *= 0.5
    return out / tot


def lerp_col(t, c0, c1):
    t = t[..., None]
    return np.array(c0, float) * (1 - t) + np.array(c1, float) * t


def wood(h, w, light, dark, rings=9, warp=3.0, streak=0.25, vertical=True):
    """Wood grain; grain runs along v (vertical) when vertical=True."""
    y, x = np.mgrid[0:h, 0:w].astype(float)
    n = fbm(h, w, 48, 4, ax=0.25)
    s = (x if vertical else y) / (w if vertical else h)
    t = 0.5 + 0.5 * np.sin((s * rings + n * warp) * 2 * math.pi)
    fine = smooth_noise(h, w, 64 if vertical else 2, 2 if vertical else 64)
    t = 0.65 * t + 0.35 * fine
    t = np.clip(t * (1 - streak) + streak * fbm(h, w, 8, 2), 0, 1)
    return lerp_col(t, dark, light)


def fabric(h, w, base, var=14, weave=True):
    y, x = np.mgrid[0:h, 0:w]
    n = fbm(h, w, 6, 3)
    col = np.array(base, float)[None, None, :] * (0.88 + 0.24 * n[..., None])
    if weave:
        wv = ((x % 2) ^ (y % 2)).astype(float) * 6
        col += wv[..., None] - 3
    col += (rng.random((h, w, 1)) - 0.5) * var
    return col


# ----------------------------------------------------------------------------
# Textures
# ----------------------------------------------------------------------------
def make_textures(preview):
    # ---- parquet floor: 2x2 basket-weave block (one 1x1 cell of the floor)
    S = 256; img = np.zeros((S, S, 3))
    half = S // 2
    for by in range(2):
        for bx in range(2):
            horiz = (bx + by) % 2 == 0
            slats = 4
            for k in range(slats):
                tone = rng.uniform(0.0, 1.0)
                light = np.array([196, 132, 74]) * (0.85 + 0.2 * tone)
                dark = np.array([112, 66, 32]) * (0.85 + 0.2 * tone)
                if horiz:
                    tile = wood(half // slats, half, light, dark, rings=int(rng.integers(3, 6)), warp=1.5, vertical=False)
                    img[by * half + k * (half // slats): by * half + (k + 1) * (half // slats), bx * half:(bx + 1) * half] = tile
                else:
                    tile = wood(half, half // slats, light, dark, rings=int(rng.integers(2, 4)), warp=1.5, vertical=True)
                    img[by * half:(by + 1) * half, bx * half + k * (half // slats): bx * half + (k + 1) * (half // slats)] = tile
    # dark seams
    for k in range(0, S, S // 8):
        img[k:k + 2, :] *= 0.55; img[:, k:k + 2] *= 0.55
    img[0:2, :] *= 0.5; img[:, 0:2] *= 0.5
    save_tex("floor", img)

    # ---- wall panelling: 8 boards across, grooves are geometry
    S = 256; img = np.zeros((S, S, 3))
    for c in range(8):
        tone = rng.uniform(0, 1)
        light = np.array([150, 92, 52]) * (0.8 + 0.3 * tone); dark = np.array([78, 44, 22]) * (0.8 + 0.3 * tone)
        img[:, c * 32:(c + 1) * 32] = wood(S, 32, light, dark, rings=int(rng.integers(2, 5)), warp=2.5)
    save_tex("walnut", img)

    # ---- teak (furniture)
    save_tex("teak", wood(128, 128, np.array([190, 120, 62]), np.array([96, 54, 26]), rings=6, warp=2.2))
    # ---- dark trim
    save_tex("trim", wood(64, 64, np.array([110, 66, 34]), np.array([56, 30, 14]), rings=3))

    # ---- ceiling (cream stucco)
    save_tex("ceiling", fabric(64, 64, (214, 196, 160), var=22, weave=False))

    # ---- shag rug: radial bands of orange/gold/brown/avocado
    S = 256; y, x = np.mgrid[0:S, 0:S].astype(float)
    rr = np.hypot(x - S / 2, y - S / 2) / (S / 2)
    bands = [(0.00, (214, 98, 30)), (0.22, (236, 160, 40)), (0.40, (120, 62, 28)), (0.56, (214, 98, 30)),
             (0.74, (150, 150, 52)), (0.88, (92, 48, 22)), (1.01, (92, 48, 22))]
    col = np.zeros((S, S, 3))
    for i in range(len(bands) - 1):
        m = (rr >= bands[i][0]) & (rr < bands[i + 1][0]); col[m] = bands[i][1]
    col = col * (0.72 + 0.5 * fbm(S, S, 3, 2)[..., None]) + (rng.random((S, S, 1)) - 0.5) * 50
    save_tex("rug", col)

    # ---- couch: avocado green velvet with tufting dimples
    S = 128; img = fabric(S, S, (70, 112, 48), var=10, weave=False)
    for cy in (32, 96):
        for cx in (32, 96):
            yy, xx = np.mgrid[0:S, 0:S]
            d = np.hypot(xx - cx, yy - cy)
            img *= (1 - 0.35 * np.exp(-(d / 7.0) ** 2))[..., None]
    img[:, ::64] *= 0.86; img[::64, :] *= 0.86
    save_tex("couch", img)
    # ---- pillows: 4 quadrants
    S = 128; img = np.zeros((S, S, 3)); h2 = S // 2
    for (qx, qy, base) in ((0, 0, (222, 112, 28)), (1, 0, (226, 176, 44)), (0, 1, (132, 62, 30)), (1, 1, (190, 86, 56))):
        img[qy * h2:(qy + 1) * h2, qx * h2:(qx + 1) * h2] = fabric(h2, h2, base, var=14)
    save_tex("pillows", img)

    # ---- brass env-map texture (used with M3D_ENVIRONMENT_MAP)
    S = 128; y, x = np.mgrid[0:S, 0:S].astype(float)
    v = y / S; h = 0.55 + 0.45 * np.sin(v * math.pi * 3.0 + 0.6)
    band = (np.exp(-((v - 0.30) / 0.05) ** 2) * 0.9 + np.exp(-((v - 0.72) / 0.07) ** 2) * 0.5)
    col = lerp_col(h, (92, 60, 22), (222, 170, 76)) + band[..., None] * np.array([70, 70, 60])
    col += (fbm(S, S, 4, 2)[..., None] - 0.5) * 14
    save_tex("brass", col)
    # ---- chrome
    col = lerp_col(0.5 + 0.5 * np.sin(v * math.pi * 2.0 + 1.1), (70, 74, 82), (232, 236, 240)) + band[..., None] * 40
    save_tex("chrome", col)

    # ---- TV plastic (dark grey / black bezel) + speaker cloth
    save_tex("tvplastic", fabric(64, 64, (34, 32, 30), var=8, weave=False))
    S = 64; img = fabric(S, S, (150, 120, 70), var=10); img[::4, :] *= 0.55; img[:, ::4] *= 0.75
    save_tex("grille", img)

    # ---- TV screen: 4x4 frames of 64x64 => 256x256 ; test card with rolling bar and snow
    F = 64; S = 256; img = np.zeros((S, S, 3))
    bars = [(235, 235, 235), (235, 235, 30), (30, 235, 235), (30, 235, 30), (235, 30, 235), (235, 30, 30), (60, 60, 235), (16, 16, 16)]
    for fr in range(16):
        tile = np.zeros((F, F, 3))
        for b in range(8):
            tile[:, b * F // 8:(b + 1) * F // 8] = bars[b]
        tile[F * 2 // 3:, :] = (28, 28, 40)
        for k in range(8):
            tile[F * 2 // 3 + 2:F - 2, k * 8 + 1:k * 8 + 7] = [(k * 32) % 256] * 3
        # rolling interference band + scanlines + snow
        yy = np.arange(F)[:, None]
        band_y = (fr * 4) % F
        dim = 1.0 - 0.35 * np.exp(-(((yy - band_y) % F) / 7.0) ** 2)
        tile = tile * dim[..., None]
        tile[::2] *= 0.82
        tile += (rng.random((F, F, 1)) - 0.5) * 38
        # soften & vignette
        tile = np.asarray(Image.fromarray(np.clip(tile, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6)), dtype=float)
        # avoid pure-blue pixels (harmless for RGB, kept safe in case someone converts to palettes)
        fy, fx = divmod(fr, 4)
        img[fy * F:(fy + 1) * F, fx * F:(fx + 1) * F] = tile
    save_tex("tvscreen", img)
    # screen off: dark glass with a soft reflection
    S = 64; y, x = np.mgrid[0:S, 0:S].astype(float)
    refl = np.exp(-(((x + y) / S - 0.55) / 0.12) ** 2) * 26
    col = np.dstack([24 + refl, 30 + refl, 30 + refl])
    save_tex("tvoff", col)

    # ---- art atlas 256x256: 4 quadrants (3 prints + dark frame wood)
    S = 256; img = np.zeros((S, S, 3)); q = S // 2
    # A: concentric sunset circles
    A = np.zeros((q, q, 3)); yy, xx = np.mgrid[0:q, 0:q].astype(float); rr = np.hypot(xx - q * 0.5, yy - q * 0.62) / q
    for i, c in enumerate([(231, 111, 36), (240, 168, 48), (196, 70, 28), (122, 48, 30), (60, 30, 24)]):
        A[rr < 0.60 - i * 0.11] = c
    A[:int(q * 0.25), :] = np.array([232, 214, 176])
    img[0:q, 0:q] = A
    # B: stripes
    B = np.zeros((q, q, 3)); cols = [(206, 120, 36), (236, 190, 70), (110, 120, 48), (150, 64, 40), (236, 224, 196)]
    for i in range(q):
        B[i, :] = cols[(i * len(cols) // q) % len(cols)] if (i // 16) % 2 == 0 else cols[(i // 16) % len(cols)]
    B *= (0.9 + 0.2 * fbm(q, q, 4, 2)[..., None]); img[0:q, q:] = B
    # C: flower power
    C = np.ones((q, q, 3)) * np.array([236, 214, 164]); d = ImageDraw.Draw(Image.fromarray(C.astype(np.uint8)))
    im = Image.fromarray(C.astype(np.uint8)); d = ImageDraw.Draw(im)
    for (cx, cy, r, col) in [(64, 64, 36, (214, 98, 30)), (150, 100, 30, (170, 60, 40)), (90, 170, 40, (110, 130, 50)), (190, 190, 26, (230, 170, 40))]:
        for k in range(8):
            a = k * math.pi / 4; d.ellipse([cx + math.cos(a) * r * 0.7 - r * 0.38, cy + math.sin(a) * r * 0.7 - r * 0.38, cx + math.cos(a) * r * 0.7 + r * 0.38, cy + math.sin(a) * r * 0.7 + r * 0.38], fill=col)
        d.ellipse([cx - r * 0.35, cy - r * 0.35, cx + r * 0.35, cy + r * 0.35], fill=(236, 214, 164))
    img[q:, 0:q] = np.asarray(im, dtype=float)
    # D: frame wood
    img[q:, q:] = wood(q, q, np.array([120, 70, 36]), np.array([60, 32, 16]), rings=4)
    save_tex("art", img)

    # ---- books atlas 128x128 : 16 columns of coloured spines
    S = 128; img = np.zeros((S, S, 3)); pal = [(160, 60, 40), (210, 150, 50), (70, 100, 60), (50, 70, 110), (190, 110, 60), (120, 40, 50), (220, 200, 150), (80, 60, 50)]
    for c in range(16):
        base = np.array(pal[c % len(pal)]) * rng.uniform(0.75, 1.05)
        col = np.ones((S, 8, 3)) * base
        col[8:12, :] = (232, 220, 180); col[S - 14:S - 10, :] = (232, 220, 180)
        col += (rng.random((S, 8, 1)) - 0.5) * 16
        img[:, c * 8:(c + 1) * 8] = col
    save_tex("books", img)

    # ---- curtains: orange/brown vertical stripes
    S = 128; img = np.zeros((S, S, 3))
    for c in range(8):
        base = [(212, 98, 28), (236, 164, 40), (140, 66, 30), (212, 98, 28)][c % 4]
        img[:, c * 16:(c + 1) * 16] = fabric(S, 16, base, var=10)
    save_tex("curtain", img)

    # ---- window: dusk sky with skyline
    S = 128; y, x = np.mgrid[0:S, 0:S].astype(float); v = y / S
    sky = lerp_col(v ** 0.8, (30, 24, 64), (214, 104, 52))
    img = sky.copy()
    for i in range(0, S, 12):
        hh = int(rng.integers(14, 52)); img[S - hh:, i:i + 11] = (18, 14, 26)
        for wy in range(S - hh + 3, S - 2, 6):
            for wx in range(i + 2, i + 9, 4):
                if rng.random() < 0.45: img[wy:wy + 2, wx:wx + 2] = (240, 200, 90)
    stars = rng.random((S, S)) > 0.997; img[stars & (y < S * 0.4)] = (240, 240, 230)
    save_tex("window", img)

    # ---- plant, terracotta, ceramic, lampshade, pendant glass
    save_tex("leaf", fabric(64, 64, (52, 112, 44), var=14, weave=False) * np.dstack([np.ones((64, 64)) * (0.8 + 0.4 * (np.arange(64)[None, :] % 32 < 2)) for _ in range(3)]))
    save_tex("terracotta", fabric(64, 64, (176, 88, 52), var=18, weave=False))
    save_tex("ceramic", fabric(64, 64, (224, 134, 36), var=6, weave=False))
    S = 64; y, x = np.mgrid[0:S, 0:S].astype(float)
    shade = lerp_col(1 - y / S, (214, 150, 80), (255, 226, 160)) * (0.92 + 0.08 * np.sin(x / S * 40))[..., None]
    save_tex("shade", shade)
    save_tex("pendant", lerp_col(np.hypot(x - 32, y - 32) / 45, (255, 238, 190), (232, 130, 50)))
    save_tex("sheet", fabric(64, 64, (214, 204, 184), var=8, weave=False))

    # ---- glass tube (alpha): faint tint + vertical highlight bands (u around, v up)
    S = 128; y, x = np.mgrid[0:S, 0:S].astype(float); u = x / S
    spec = np.exp(-((u - 0.22) / 0.035) ** 2) * 0.9 + np.exp(-((u - 0.30) / 0.015) ** 2) * 0.6 + np.exp(-((u - 0.78) / 0.05) ** 2) * 0.35
    edge = np.exp(-((u - 0.0) / 0.06) ** 2) + np.exp(-((u - 1.0) / 0.06) ** 2)
    a = 20 + spec * 150 + edge * 60
    col = np.dstack([200 + 55 * spec, 215 + 40 * spec, 230 + 25 * spec])
    save_tex("glass", col, a)
    # ---- liquid (alpha): warm amber, brighter at bottom
    S = 64; y, x = np.mgrid[0:S, 0:S].astype(float); v = 1 - y / S   # image y=0 is v=0 (bottom) -> flip so bottom is warm
    v = y / S
    liq = lerp_col(np.clip(v * 1.0, 0, 1), (255, 190, 70), (180, 70, 70))
    save_tex("liquid", liq, 96 + 70 * (1 - v))
    # ---- halo (alpha): vertical gradient used on a larger tube around the lamp
    a = (np.exp(-((x / S - 0.5) / 0.9) ** 2) * 0 + (1 - v) ** 1.4 * 130)
    save_tex("halo", np.dstack([np.ones((S, S)) * 255, np.ones((S, S)) * 150, np.ones((S, S)) * 60]), a)
    # ---- radial glows (alpha): warm / cool
    S = 128; y, x = np.mgrid[0:S, 0:S].astype(float); rr = np.hypot(x - S / 2, y - S / 2) / (S / 2)
    g = np.clip(1 - rr, 0, 1) ** 1.8
    save_tex("glow_warm", np.dstack([np.ones((S, S)) * 255, np.ones((S, S)) * 140, np.ones((S, S)) * 50]), g * 190)
    save_tex("glow_cool", np.dstack([np.ones((S, S)) * 110, np.ones((S, S)) * 170, np.ones((S, S)) * 255]), g * 150)
    # ---- bulb glow disc at the bottom of the liquid
    save_tex("bulb", np.dstack([np.ones((S, S)) * 255, np.ones((S, S)) * 210, np.ones((S, S)) * 120]), np.clip(1 - rr, 0, 1) ** 0.7 * 255)

    # ---- wax blob textures (v bottom->top : deep -> hot); 3 palettes
    for name, deep, hot, core in (("wax0", (190, 40, 20), (255, 120, 40), (255, 210, 120)),
                                  ("wax1", (170, 20, 90), (255, 70, 150), (255, 190, 215)),
                                  ("wax2", (214, 120, 10), (255, 200, 40), (255, 245, 170))):
        S = 64; y, x = np.mgrid[0:S, 0:S].astype(float); v = y / S
        t = np.clip(v * 1.25, 0, 1)
        col = lerp_col(t ** 1.3, deep, hot)
        col = col + np.clip(np.exp(-((v - 0.78) / 0.12) ** 2) * 0.8, 0, 1)[..., None] * (np.array(core) - col) * 0.55
        col *= (0.94 + 0.12 * fbm(S, S, 6, 2))[..., None]
        save_tex(name, col, np.ones((S, S)) * 255)


# ----------------------------------------------------------------------------
# Geometry
# ----------------------------------------------------------------------------
def tap(m, M):
    return m.xform(M)

def build_floor():
    m = Mesh(); n = 0
    for iz in range(int(RZ1 - RZ0)):
        for ix in range(int(RX1 - RX0)):
            x0, z0 = RX0 + ix, RZ0 + iz
            c = grid_quad((x0, 0, z0 + 1), (x0 + 1, 0, z0 + 1), (x0 + 1, 0, z0), (x0, 0, z0), 1, 1, (0, 1, 0))
            if (ix + iz) % 2:                         # rotate texture 90 deg on alternate cells
                for v in c.v: v[6], v[7] = 1 - v[7], v[6]
            m.merge(c)
    return m


def wall_boards(axis_len, height, origin, along, normal, boards=0.75, seg_h=1.0, detailed=True):
    """Vertical grooved boards on a wall.
    origin: wall point at start; along: unit vector along the wall; normal: into the room."""
    m = Mesh(); along = np.array(along, float); normal = np.array(normal, float); up = np.array([0, 1, 0.0])
    nb = int(round(axis_len / boards)); bw = axis_len / nb; g = bw * 0.14; d = 0.05
    for b in range(nb):
        col = b % 8; u0, u1 = col / 8 + 0.006, (col + 1) / 8 - 0.006
        s0 = b * bw; s1 = (b + 1) * bw
        for j in range(int(math.ceil(height / seg_h))):
            y0 = j * seg_h; y1 = min(height, y0 + seg_h)
            v0 = (y0 % 3.0) / 3.0; v1 = v0 + (y1 - y0) / 3.0
            if v1 > 1: v1 = 1.0
            def P(s, y, depth): return np.array(origin, float) + along * s + up * y + normal * depth
            if detailed:
                # flat face, then two bevels into the groove (V-groove)
                m.merge(grid_quad(P(s0 + g, y0, 0), P(s1 - g, y0, 0), P(s1 - g, y1, 0), P(s0 + g, y1, 0), 1, 1, normal, uvrect=(u0 + 0.004, v0, u1 - 0.004, v1)))
                nL = tuple(np.array(normal) * 0.7 - along * 0.7); nR = tuple(np.array(normal) * 0.7 + along * 0.7)
                m.merge(grid_quad(P(s0, y0, -d), P(s0 + g, y0, 0), P(s0 + g, y1, 0), P(s0, y1, -d), 1, 1, nR, col=(150, 150, 150), uvrect=(u0, v0, u0 + 0.01, v1)))
                m.merge(grid_quad(P(s1 - g, y0, 0), P(s1, y0, -d), P(s1, y1, -d), P(s1 - g, y1, 0), 1, 1, nL, col=(150, 150, 150), uvrect=(u1 - 0.01, v0, u1, v1)))
            else:
                m.merge(grid_quad(P(s0, y0, 0), P(s1, y0, 0), P(s1, y1, 0), P(s0, y1, 0), 1, 1, normal, uvrect=(u0, v0, u1, v1)))
    return m


def ao_bake_floor_contact(m, height=1.0):
    """Darken vertices near the floor and ceiling a little (cheap ambient occlusion)."""
    for v in m.v:
        y = v[1]
        k = 1.0
        if y < 0.8: k *= 0.80 + 0.2 * (y / 0.8)
        if y > RH - 0.6: k *= 0.85 + 0.15 * ((RH - y) / 0.6)
        v[8] = int(v[8] * k); v[9] = int(v[9] * k); v[10] = int(v[10] * k)
    return m


def build_walls():
    back = wall_boards(RX1 - RX0, RH, (RX0, 0, RZ0), (1, 0, 0), (0, 0, 1))
    left = wall_boards(RZ1 - RZ0, RH, (RX0, 0, RZ1), (0, 0, -1), (1, 0, 0))
    right = wall_boards(RZ1 - RZ0, RH, (RX1, 0, RZ0), (0, 0, 1), (-1, 0, 0))
    front = wall_boards(RX1 - RX0, RH, (RX1, 0, RZ1), (-1, 0, 0), (0, 0, -1), boards=1.5, seg_h=1.5, detailed=False)
    for m in (back, left, right, front): ao_bake_floor_contact(m)
    return back, left, right, front


def build_ceiling():
    m = Mesh()
    for iz in range(int((RZ1 - RZ0) / 1.5)):
        for ix in range(int((RX1 - RX0) / 1.5)):
            x0, z0 = RX0 + ix * 1.5, RZ0 + iz * 1.5
            m.merge(grid_quad((x0, RH, z0), (x0 + 1.5, RH, z0), (x0 + 1.5, RH, z0 + 1.5), (x0, RH, z0 + 1.5), 1, 1, (0, -1, 0)))
    return m


TRIM_SEG = 1.0   # cell size for the room-long trim boxes (see box())


def build_trim():
    m = Mesh(); ex = 0.12
    # baseboards + crown (boxes hugging walls)
    for (cx, cz, sx, sz) in ((0, RZ0 + ex / 2, RX1 - RX0, ex), (0, RZ1 - ex / 2, RX1 - RX0, ex), (RX0 + ex / 2, 0, ex, RZ1 - RZ0), (RX1 - ex / 2, 0, ex, RZ1 - RZ0)):
        m.merge(box(sx, 0.42, sz, seg=TRIM_SEG).xform(T(cx, 0.21, cz)))
        m.merge(box(sx + (0.1 if sx < 1 else 0), 0.22, sz + (0.1 if sz < 1 else 0), seg=TRIM_SEG).xform(T(cx, RH - 0.11, cz)))
    # ceiling beams across x
    for z in (-5.0, -1.0, 3.0):
        m.merge(box(RX1 - RX0, 0.34, 0.5, seg=TRIM_SEG).xform(T(0, RH - 0.17, z)))
    return m


def build_pendant():
    m = Mesh()
    m.merge(cylinder(0.02, 0.9, 6).xform(T(0, RH - 0.9, -1.0)))
    m.merge(lathe([(0, 0), (0.28, 0), (0.28, 0.04), (0.10, 0.16), (0.10, 0.3), (0, 0.3)], 14).xform(T(0, RH - 0.3, -1.0)))
    return m, sphere(0.55, 18, 12).xform(T(0, RH - 1.35, -1.0))


# ---- credenza -----------------------------------------------------------------
SWITCH_X, SWITCH_Y = 0.0, 2.5   # main-room-light wall switch: front wall (z = RZ1), straight opposite the lava lamp
DOOR_X, DOOR_W, DOOR_H = -2.2, 2.2, 4.7   # door in the front wall (decoration; the girl does not use it)


def _front(m, mesh, x, y, d):
    """put a mesh authored around its own origin at (x, y) on the front wall, d units into the room"""
    m.merge(mesh.xform(T(x, y, RZ1 - d)))


def build_switch(on):
    """Wall plate + rocker on the FRONT wall (the room is towards -z from there). The rocker's top edge is proud when the light is ON,
    its bottom edge when OFF."""
    m = Mesh()
    _front(m, box(0.36, 0.58, 0.05, uv=(0, 0, 1, 1)), SWITCH_X, SWITCH_Y, 0.025)
    _front(m, box(0.15, 0.32, 0.07, uv=(0, 0, 1, 1)).xform(RX(-16 if on else 16)), SWITCH_X, SWITCH_Y, 0.075)
    return m


def build_door():
    """Six-panel door in the front wall: (slab + raised panels, casing, knob). Everything stands at least 0.14 off the wall so it
    clears the 0.12 baseboard that runs behind it."""
    slab = Mesh(); frame = Mesh(); knob = Mesh()
    sw = DOOR_W - 0.04
    _front(slab, box(sw, DOOR_H, 0.11, uv=(0, 0, 1, 1)), DOOR_X, DOOR_H / 2, 0.085)
    pw = (sw - 0.45) / 2
    for cx in (-(pw / 2 + 0.11), pw / 2 + 0.11):
        for (cy, ph) in ((0.95, 1.25), (2.55, 1.35), (3.95, 0.95)):
            _front(slab, box(pw, ph, 0.04, uv=(0.15, 0.15, 0.85, 0.85)), DOOR_X + cx, cy, 0.155)
    cw = 0.2; cd = 0.16; top = DOOR_H + 0.25
    for sx in (-1, 1):
        _front(frame, box(cw, top, cd, uv=(0, 0, 1, 1)), DOOR_X + sx * (DOOR_W / 2 + cw / 2), top / 2, cd / 2)
    _front(frame, box(DOOR_W + 2 * cw, 0.25, cd, uv=(0, 0, 1, 1)), DOOR_X, DOOR_H + 0.125, cd / 2)
    kx = DOOR_X + DOOR_W / 2 - 0.28; ky = 2.4
    _front(knob, cylinder(0.13, 0.03, 12).xform(RX(-90)), kx, ky, 0.14)               # rosette (RX(-90): the axis points into the room)
    _front(knob, cylinder(0.025, 0.2, 8).xform(RX(-90)), kx, ky, 0.15)                # neck
    _front(knob, sphere(0.09, 12, 8), kx, ky, 0.36)
    return slab, frame, knob


def build_credenza():
    # 7.4 m long: every box is cut into <= TRIM_SEG cells, or the GE drops its triangles when the viewer is close (see box())
    m = Mesh(); x0, x1, z0, z1 = -3.7, 3.7, RZ0 + 0.02, RZ0 + 1.52
    body = box(x1 - x0, CRED_TOP - 0.6, z1 - z0, uv=(0, 0, 1, 1), seg=TRIM_SEG).xform(T((x0 + x1) / 2, (CRED_TOP + 0.6) / 2, (z0 + z1) / 2))
    m.merge(body)
    m.merge(box(x1 - x0 + 0.14, 0.09, z1 - z0 + 0.1, seg=TRIM_SEG).xform(T((x0 + x1) / 2, CRED_TOP - 0.045, (z0 + z1) / 2)))
    # legs: tapered, splayed slightly
    for sx in (x0 + 0.35, x1 - 0.35):
        for sz in (z0 + 0.3, z1 - 0.3):
            leg = lathe([(0.08, 0), (0.10, 0), (0.15, 0.6)], 8).xform(T(sx, 0, sz))
            m.merge(leg)
    # sliding doors (3 panels proud of the body) with grooves + brass pulls
    fz = z1 + 0.012; w = (x1 - x0 - 0.3) / 3
    door_uv = {"+z": (0.05, 0.05, 0.45, 0.95)}
    pulls = Mesh()
    for i in range(3):
        cx = x0 + 0.15 + w * (i + 0.5)
        m.merge(box(w - 0.06, CRED_TOP - 0.85, 0.03, uv=door_uv, seg=TRIM_SEG).xform(T(cx, (CRED_TOP + 0.6) / 2, fz)))
        m.merge(box(w - 0.06, 0.02, 0.012, col=(70, 70, 70), seg=TRIM_SEG).xform(T(cx, 0.78, fz + 0.012)))
        m.merge(box(w - 0.06, 0.02, 0.012, col=(70, 70, 70), seg=TRIM_SEG).xform(T(cx, CRED_TOP - 0.38, fz + 0.012)))
        px = cx + (w * 0.33 if i != 1 else -w * 0.33)
        pulls.merge(cylinder(0.05, 0.05, 10).xform(RX(90)).xform(T(px, (CRED_TOP + 0.6) / 2, fz + 0.04)))
    return m, pulls


# ---- lava lamp -----------------------------------------------------------------
def build_lamp():
    ox, oy, oz = LAMP_X, CRED_TOP, LAMP_Z
    base_prof = [(0, 0), (0.86, 0), (0.86, 0.0), (0.88, 0.04), (0.88, 0.07), (0.84, 0.10), (0.80, 0.14), (0.80, 0.32),
                 (0.84, 0.35), (0.84, 0.38), (0.78, 0.41), (0.68, 0.44), (0.66, BASE_H - 0.02), (GLASS_R + 0.02, BASE_H - 0.02),
                 (GLASS_R + 0.02, BASE_H), (0, BASE_H)]
    base = lathe(base_prof, 32).xform(T(ox, oy, oz))
    capy = oy + BASE_H + GLASS_H
    cap_prof = [(GLASS_R + 0.02, 0), (GLASS_R + 0.02, 0), (GLASS_R + 0.10, 0.02), (GLASS_R + 0.10, 0.12), (GLASS_R + 0.06, 0.16),
                (GLASS_R + 0.06, 0.20), (GLASS_R - 0.06, 0.28), (0.30, CAP_H - 0.02), (0.12, CAP_H), (0.12, CAP_H + 0.07), (0.0, CAP_H + 0.10)]
    cap = lathe(cap_prof, 32).xform(T(ox, capy, oz))
    gy = oy + BASE_H
    glass = cylinder(GLASS_R, GLASS_H, 32, caps=False).xform(T(ox, gy, oz))
    liquid = cylinder(GLASS_R - 0.03, GLASS_H - 0.04, 28, caps=False).xform(T(ox, gy + 0.02, oz))
    liquid_top = Mesh()
    halo = cylinder(GLASS_R + 0.55, GLASS_H + 0.2, 28, caps=False).xform(T(ox, gy - 0.05, oz))
    bulb = grid_quad((-GLASS_R * 0.95, 0, GLASS_R * 0.95), (GLASS_R * 0.95, 0, GLASS_R * 0.95), (GLASS_R * 0.95, 0, -GLASS_R * 0.95), (-GLASS_R * 0.95, 0, -GLASS_R * 0.95), 1, 1, (0, 1, 0)).xform(T(ox, gy + 0.012, oz))
    # soft light pool on the credenza top and glow on the back wall
    pool = grid_quad((-2.6, 0, 2.6), (2.6, 0, 2.6), (2.6, 0, -2.6), (-2.6, 0, -2.6), 1, 1, (0, 1, 0)).xform(T(ox, CRED_TOP + 0.012, oz + 0.15))
    wallglow = grid_quad((-3.8, 0, 0), (3.8, 0, 0), (3.8, 7.6, 0), (-3.8, 7.6, 0), 1, 1, (0, 0, 1)).xform(T(ox, 0.9, RZ0 + 0.02))
    return base, cap, glass, liquid, halo, bulb, pool, wallglow


# ---- couch -----------------------------------------------------------------------
def build_couch():
    fab = Mesh(); legs = Mesh(); pill = Mesh()
    W, D = 6.4, 2.6
    armW = 0.72
    # base platform
    fab.merge(superellipsoid(W, 0.56, D, 0.18, 0.12, 24, 10).xform(T(0, 0.64, 0)))
    # backrest body
    fab.merge(superellipsoid(W - 0.1, 1.55, 0.7, 0.22, 0.22, 24, 10).xform(T(0, 1.55, -D / 2 + 0.38)))
    # arms
    for sx in (-1, 1):
        fab.merge(superellipsoid(armW, 1.25, D, 0.28, 0.3, 14, 10).xform(T(sx * (W / 2 - armW / 2), 1.12, 0)))
    # seat + back cushions
    cw = (W - 2 * armW) / 3 - 0.03
    for i in range(3):
        cx = (i - 1) * (cw + 0.03)
        fab.merge(superellipsoid(cw, 0.62, 1.85, 0.3, 0.22, 16, 10).xform(T(cx, 1.17, 0.28)))
        bc = superellipsoid(cw, 1.2, 0.62, 0.24, 0.26, 16, 10)
        fab.merge(bc.xform(RX(-13)).xform(T(cx, 1.92, -0.62)))
    # tapered wooden legs
    for sx in (-1, 1):
        for sz in (-1, 1):
            legs.merge(lathe([(0.10, 0), (0.14, 0), (0.20, 0.38)], 10).xform(T(sx * (W / 2 - 0.35), 0, sz * (D / 2 - 0.3))))
    # throw pillows
    quad_uv = [(0, 0, 0.5, 0.5), (0.5, 0, 1, 0.5), (0, 0.5, 0.5, 1), (0.5, 0.5, 1, 1)]
    for k, (px, py, pz, ry, rx, rz) in enumerate(((-2.1, 1.78, 0.08, 20, -16, 0), (2.0, 1.78, 0.02, -25, -16, 4), (-0.1, 1.85, -0.05, 4, -20, 12))):
        p = superellipsoid(0.85, 0.85, 0.3, 0.45, 0.3, 14, 8).uv_remap(*quad_uv[k])
        pill.merge(p.xform(RZ(rz)).xform(RX(rx)).xform(RY(ry)).xform(T(px, py, pz)))
    # place: couch faces +X against left wall
    M = T(-7.0, 0, -2.2) @ RY(90)
    for m in (fab, legs, pill): m.xform(M)
    return fab, legs, pill


# ---- coffee table --------------------------------------------------------------
def build_coffee_table():
    wood_m = Mesh(); misc = Mesh(); cer = Mesh()
    cx, cz = -3.5, -2.2
    wood_m.merge(lathe([(0, 0.98), (1.7, 0.98), (1.72, 1.0), (1.72, 1.1), (1.55, 1.14), (0, 1.14)], 40).xform(T(cx, 0, cz)))
    wood_m.merge(lathe([(0.85, 0.0), (0.85, 0.0), (0.78, 0.04), (0.7, 0.2), (0.62, 0.9), (0.62, 0.98)], 28).xform(T(cx, 0, cz)))
    # ashtray (glass, orange), bowl, magazines
    cer.merge(lathe([(0, 0), (0.34, 0), (0.42, 0.08), (0.4, 0.12), (0.28, 0.08), (0, 0.06)], 20).xform(T(cx - 0.5, 1.14, cz + 0.4)))
    cer.merge(lathe([(0, 0), (0.30, 0), (0.62, 0.3), (0.64, 0.33), (0.58, 0.33), (0.28, 0.06), (0, 0.04)], 24).xform(T(cx + 0.55, 1.14, cz - 0.5)))
    misc.merge(box(0.9, 0.04, 1.15, uv=(0, 0, 0.5, 0.5)).xform(RY(18)).xform(T(cx + 0.2, 1.16, cz + 0.55)))
    misc.merge(box(0.88, 0.04, 1.1, uv=(0.5, 0, 1, 0.5)).xform(RY(-6)).xform(T(cx + 0.18, 1.2, cz + 0.55)))
    return wood_m, misc, cer


def build_rug():
    cx, cz, R = -2.6, -2.6, 5.2
    nr, na = 10, 48
    def f(u, v):
        a = u * 2 * math.pi; r = v * R
        yy = 0.025 + 0.012 * math.sin(a * 17 + r * 9) * (1 if v < 0.97 else 0)
        return (cx + r * math.cos(a), yy, cz + r * math.sin(a))
    m = surface(f, na, nr, True, True)
    for v in m.v:
        a = (v[0] - cx); b = (v[2] - cz)
        v[6] = 0.5 + a / (2 * R) * 0.995; v[7] = 0.5 + b / (2 * R) * 0.995; v[3:6] = [0, 1, 0]
    return m


# ---- TV --------------------------------------------------------------------------
def build_tv():
    cab = Mesh(); bez = Mesh(); scr = Mesh(); grl = Mesh(); misc = Mesh(); metal = Mesh()
    W, H0, D = 3.7, 2.6, 2.5
    y0 = 0.55
    cab.merge(box(W, H0, D, uv=(0, 0, 1, 1)).xform(T(0, y0 + H0 / 2, 0)))
    cab.merge(box(W + 0.12, 0.1, D + 0.1).xform(T(0, y0 + H0 + 0.05, 0)))
    for sx in (-1, 1):
        for sz in (-1, 1):
            cab.merge(lathe([(0.1, 0), (0.12, 0), (0.17, y0)], 8).xform(T(sx * (W / 2 - 0.35), 0, sz * (D / 2 - 0.35))))
    fz = D / 2 + 0.01
    # bezel (rounded plastic frame) left, speaker grille right
    sw, sh = 2.25, 1.75; scx, scy = -0.45, y0 + H0 * 0.58
    bez.merge(superellipsoid(sw + 0.45, sh + 0.45, 0.18, 0.2, 0.2, 18, 8).xform(T(scx, scy, fz)))
    # curved CRT glass (bulged patch)
    def f(u, v):
        x = (u - 0.5) * sw; y = (v - 0.5) * sh
        rx = abs(x) / (sw / 2); ry = abs(y) / (sh / 2)
        bulge = 0.12 * (1 - rx ** 2) * (1 - ry ** 2)
        k = 1.0 - 0.06 * (rx ** 4 + ry ** 4)               # rounded corners
        return (scx + x * k, scy + y * k, fz + 0.08 + bulge)
    scr = surface(f, 14, 10, wrap_u=False, flip=True)      # u->+x, v->+y, normal toward +z
    for v in scr.v: v[3:6] = [0, 0, 1]
    # fix normals to follow the bulge a little
    scr.recompute_normals()
    grl.merge(box(0.85, 1.7, 0.05, uv=(0, 0, 1, 1)).xform(T(1.38, scy, fz)))
    # control strip: three knobs + dial
    for i, kx in enumerate((-1.4, -0.9, -0.4)):
        misc.merge(lathe([(0.0, 0), (0.17, 0), (0.17, 0.07), (0.13, 0.12), (0.0, 0.12)], 14).xform(RX(90)).xform(T(scx + kx + 0.4, y0 + 0.4, fz + 0.12)))
    misc.merge(box(0.8, 0.12, 0.06).xform(T(1.35, y0 + 0.4, fz + 0.02)).tint((190, 190, 190)))
    # rabbit ears antenna
    metal.merge(lathe([(0, 0), (0.3, 0), (0.3, 0.05), (0.12, 0.2), (0, 0.22)], 14).xform(T(0, y0 + H0 + 0.1, -0.1)))
    for sgn in (-1, 1):
        rod = cylinder(0.018, 2.0, 6, caps=False).xform(RZ(sgn * 32)).xform(T(0, y0 + H0 + 0.3, -0.1))
        metal.merge(rod)
    ang = facing_angle(TV_POS[0], TV_POS[1], TV_FACE[0], TV_FACE[1])
    M = T(TV_POS[0], 0, TV_POS[1]) @ RY(ang)
    parts = (cab, bez, scr, grl, misc, metal)
    for p in parts: p.xform(M)
    # pools of blue light on floor in front of the TV
    tvglow = grid_quad((-3.4, 0, 0.0), (3.4, 0, 0.0), (3.4, 0, 6.4), (-3.4, 0, 6.4), 1, 1, (0, 1, 0)).xform(T(0, 0.03, 0.4)).xform(M)
    tvglow = grid_quad((-3.4, 0, 6.4), (3.4, 0, 6.4), (3.4, 0, 0.0), (-3.4, 0, 0.0), 1, 1, (0, 1, 0)).xform(T(0, 0.035, D / 2 - 0.4)).xform(M)
    return cab, bez, scr, grl, misc, metal, tvglow


# ---- floor lamp (tripod + drum shade) ---------------------------------------------
def build_floor_lamp():
    stand = Mesh(); shade = Mesh()
    cx, cz = -7.7, 2.3
    for k in range(3):
        a = k * 2 * math.pi / 3
        # feet spread on the floor, tops meet on the pole: tilt, then slide the leg so its top sits on the axis, then spin
        leg = cylinder(0.05, 3.0, 8, caps=False).xform(RZ(math.degrees(0.22))).xform(T(3.0 * math.sin(0.22), 0, 0)).xform(RY(-math.degrees(a)))
        stand.merge(leg.xform(T(cx, 0, cz)))
    stand.merge(cylinder(0.06, 1.5, 8, caps=False).xform(T(cx, 2.9, cz)))
    shade.merge(lathe([(0.0, 0.0), (0.95, 0.0), (0.95, 0.0), (0.84, 1.0), (0.84, 1.0), (0, 1.0)], 24).xform(T(cx, 4.0, cz)))
    return stand, shade


def build_bookshelf():
    wood_m = Mesh(); books = Mesh()
    x0, x1, z0 = -8.7, -5.3, RZ0 + 0.02; Dp = 0.95; Hs = 4.7
    for sx in (x0 + 0.05, x1 - 0.05):
        wood_m.merge(box(0.1, Hs, Dp).xform(T(sx, Hs / 2, z0 + Dp / 2)))
    wood_m.merge(box(x1 - x0, Hs, 0.05).xform(T((x0 + x1) / 2, Hs / 2, z0 + 0.025)))
    shelves = [0.5, 1.5, 2.5, 3.5, 4.6]
    for sy in shelves:
        wood_m.merge(box(x1 - x0, 0.08, Dp).xform(T((x0 + x1) / 2, sy, z0 + Dp / 2)))
    for s in range(len(shelves) - 1):
        x = x0 + 0.2; top = shelves[s] + 0.04
        while x < x1 - 0.25:
            w = float(rng.uniform(0.1, 0.22)); h = float(rng.uniform(0.6, 0.92)); d = float(rng.uniform(0.55, 0.75))
            col = int(rng.integers(0, 16))
            b = box(w, h, d, uv={"+z": (col / 16 + 0.005, 0.02, (col + 1) / 16 - 0.005, 0.98), "+x": (col / 16, 0.4, col / 16 + 0.01, 0.6),
                                  "-x": (col / 16, 0.4, col / 16 + 0.01, 0.6), "+y": (col / 16, 0.4, col / 16 + 0.01, 0.6),
                                  "-y": (col / 16, 0.4, col / 16 + 0.01, 0.6), "-z": (col / 16, 0.4, col / 16 + 0.01, 0.6)})
            lean = 0.0 if rng.random() > 0.1 else 9.0
            books.merge(b.xform(RZ(lean)).xform(T(x + w / 2, top + h / 2, z0 + 0.15 + d / 2 + 0.05)))
            x += w + 0.01
            if rng.random() < 0.08: x += 0.35                     # gap
    # a few ceramic items would go here
    return wood_m, books


def build_art():
    m = Mesh(); frames = Mesh()
    specs = [(-3.7, 3.7, 1.9, 2.6, (0, 0, 0.5, 0.5)), (3.8, 3.7, 3.0, 2.1, (0.5, 0, 1.0, 0.5)), (6.6, 4.25, 1.3, 1.3, (0, 0.5, 0.5, 1.0))]
    z = RZ0 + 0.03
    frame_uv = {k: (0.55, 0.55, 0.95, 0.95) for k in ("+x", "-x", "+y", "-y", "+z", "-z")}
    frame_depth = 0.1
    for (cx, cy, w, h, uv) in specs:
        fw = 0.14
        # Build a real four-rail frame. A single box here used to put a solid
        # wooden slab across the print; at oblique camera angles its depth
        # could occlude the separate artwork plane.
        frame_z = z + frame_depth * 0.5
        rails = (
            (fw, h, cx - (w + fw) * 0.5, cy),
            (fw, h, cx + (w + fw) * 0.5, cy),
            (w + 2 * fw, fw, cx, cy - (h + fw) * 0.5),
            (w + 2 * fw, fw, cx, cy + (h + fw) * 0.5),
        )
        for rw, rh, rx, ry in rails:
            frames.merge(box(rw, rh, frame_depth, uv=frame_uv).xform(T(rx, ry, frame_z)))
        m.merge(grid_quad((cx - w / 2, cy - h / 2, z + 0.101), (cx + w / 2, cy - h / 2, z + 0.101), (cx + w / 2, cy + h / 2, z + 0.101), (cx - w / 2, cy + h / 2, z + 0.101), 1, 1, (0, 0, 1),
                          uvrect=(uv[0] + 0.004, uv[1] + 0.004, uv[2] - 0.004, uv[3] - 0.004)))
    return m, frames


def build_window():
    glass = Mesh(); frame = Mesh(); curt = Mesh()
    x = RX1 - 0.02; zc, yc, w, h = -6.3, 3.5, 3.0, 3.0
    # This image is authored top-to-bottom (sky at row 0, skyline at the
    # bottom). Reverse V for this surface only; the generator's global PLY
    # V conversion otherwise leaves the exterior view upside down in M3D.
    glass.merge(grid_quad((x, yc - h / 2, zc - w / 2), (x, yc - h / 2, zc + w / 2), (x, yc + h / 2, zc + w / 2), (x, yc + h / 2, zc - w / 2), 1, 1, (-1, 0, 0),
                          uvrect=(0, 1, 1, 0)))
    fr = 0.14
    for (sy, sz, sc) in ((h + 0.3, 0.14, (0, 0)),):
        pass
    frame.merge(box(0.12, fr, w + 0.3).xform(T(x - 0.04, yc + h / 2 + fr / 2, zc)))
    frame.merge(box(0.12, fr, w + 0.3).xform(T(x - 0.04, yc - h / 2 - fr / 2, zc)))
    frame.merge(box(0.12, h, fr).xform(T(x - 0.04, yc, zc - w / 2 - fr / 2)))
    frame.merge(box(0.12, h, fr).xform(T(x - 0.04, yc, zc + w / 2 + fr / 2)))
    frame.merge(box(0.08, h, 0.07).xform(T(x - 0.04, yc, zc)))
    frame.merge(box(0.08, 0.07, w).xform(T(x - 0.04, yc, zc)))
    # curtains with sine folds (two panels)
    for sgn in (-1, 1):
        zc0 = zc + sgn * (w / 2 + 0.55)
        def f(u, v, sgn=sgn, zc0=zc0):
            zz = zc0 + (u - 0.5) * 1.1 * 1.0
            ff = 0.09 * math.sin(u * 2 * math.pi * 4)
            return (x - 0.18 - ff, 0.4 + v * 5.4, zz)
        c = surface(f, 16, 4, wrap_u=False, flip=(sgn > 0))
        curt.merge(c)
    return glass, frame, curt


def build_plant():
    pot = Mesh(); leaves = Mesh(); cx, cz = 7.7, -7.2
    pot.merge(lathe([(0, 0), (0.5, 0), (0.55, 0.1), (0.75, 1.0), (0.8, 1.05), (0.7, 1.05), (0.62, 0.95), (0, 0.9)], 22).xform(T(cx, 0, cz)))
    for k in range(16):
        a = rng.uniform(0, 2 * math.pi); L = rng.uniform(1.4, 2.6); tilt = rng.uniform(0.45, 0.9); wdt = rng.uniform(0.10, 0.18)
        steps = 6
        pts = []
        for s in range(steps + 1):
            t = s / steps
            r = L * 0.55 * math.sin(tilt * t * 1.2 + 0.2) * t * 1.2
            yy = 0.95 + L * 0.8 * t - L * 0.35 * t * t * (tilt)
            pts.append((r, yy))
        for side in (0, 1):
            m = Mesh()
            for s, (r, yy) in enumerate(pts):
                t = s / steps; ww = wdt * (1 - t * 0.85) + 0.005
                for sg in (-1, 1):
                    p = (math.cos(a) * r - math.sin(a) * ww * sg, yy, math.sin(a) * r + math.cos(a) * ww * sg)
                    m.add(p, (0, 1, 0), (0.5 + 0.45 * sg, t), (255, 255, 255))
            for s in range(steps):
                i0 = s * 2; i1 = i0 + 1; i2 = i0 + 3; i3 = i0 + 2
                if side == 0: m.quad(i0, i1, i2, i3)
                else:         m.quad(i0, i3, i2, i1)
            m.recompute_normals()
            leaves.merge(m.xform(T(cx, 0, cz)))
    return pot, leaves


def build_blob_models():
    sph = sphere(1.0, 16, 10)
    dm = dome(1.0, 28, 7)
    return sph, dm


# ----------------------------------------------------------------------------
def main():
    global FLIP, FLIP_V
    ap = argparse.ArgumentParser()
    ap.add_argument("--flip-winding", action="store_true", help="reverse triangle winding (if M3D shows inside-out meshes)")
    ap.add_argument("--raw-v", action="store_true", help="write t=v unflipped (if M3D shows textures upside down, try the other setting)")
    ap.add_argument("--preview", action="store_true")
    a = ap.parse_args()
    FLIP = a.flip_winding
    FLIP_V = not a.raw_v
    for d in (OUT_MODELS, OUT_TEX, RES): os.makedirs(d, exist_ok=True)

    make_textures(a.preview)
    stats = {}
    def put(name, mesh):
        stats[name] = mesh.save(name)

    put("switch_on", build_switch(True)); put("switch_off", build_switch(False))
    ds, df, dk = build_door(); put("door", ds); put("door_frame", df); put("door_knob", dk)
    put("floor", build_floor())
    b, l, r, f = build_walls()
    put("wall_back", b); put("wall_left", l); put("wall_right", r); put("wall_front", f)
    put("ceiling", build_ceiling()); put("trim", build_trim())
    cord, globe = build_pendant(); put("pendant_fixture", cord); put("pendant_globe", globe)
    cred, pulls = build_credenza(); put("credenza", cred); put("credenza_pulls", pulls)
    base, cap, glass, liquid, halo, bulb, pool, wallglow = build_lamp()
    put("lamp_base", base); put("lamp_cap", cap); put("lamp_glass", glass); put("lamp_liquid", liquid)
    put("lamp_halo", halo); put("lamp_bulb", bulb); put("lamp_pool", pool); put("lamp_wallglow", wallglow)
    fab, legs, pill = build_couch(); put("couch", fab); put("couch_legs", legs); put("pillows", pill)
    ct, misc, cer = build_coffee_table(); put("coffee_table", ct); put("coffee_misc", misc); put("coffee_ceramic", cer)
    put("rug", build_rug())
    cab, bez, scr, grl, tmisc, tmetal, tvglow = build_tv()
    put("tv_cabinet", cab); put("tv_bezel", bez); put("tv_screen", scr); put("tv_grille", grl)
    put("tv_knobs", tmisc); put("tv_antenna", tmetal); put("tv_glow", tvglow)
    stand, shade = build_floor_lamp(); put("floorlamp_stand", stand); put("floorlamp_shade", shade)
    bs, books = build_bookshelf(); put("bookshelf", bs); put("books", books)
    art, frames = build_art(); put("art", art); put("art_frames", frames)
    wg, wf, wc = build_window(); put("window_glass", wg); put("window_frame", wf); put("curtains", wc)
    pot, leaves = build_plant(); put("plant_pot", pot); put("plant_leaves", leaves)
    sph, dm = build_blob_models(); put("blob", sph); put("blob_dome", dm)

    tv = sum(v[0] for v in stats.values()); tt = sum(v[1] for v in stats.values())
    print("models: %d  vertices: %d  triangles: %d" % (len(stats), tv, tt))
    for k, (nv, nt) in sorted(stats.items(), key=lambda kv: -kv[1][1])[:8]:
        print("  %-18s %6d verts %6d tris" % (k, nv, nt))

    with open(MANIFEST, "w", newline="\n") as fh:
        fh.write("/* GENERATED by tools/gen_assets.py - do not edit */\n#pragma once\n")
        fh.write("#define ROOM_X0 %.3ff\n#define ROOM_X1 %.3ff\n#define ROOM_Z0 %.3ff\n#define ROOM_Z1 %.3ff\n#define ROOM_H %.3ff\n" % (RX0, RX1, RZ0, RZ1, RH))
        fh.write("#define LAMP_X %.3ff\n#define LAMP_Z %.3ff\n#define LAMP_BASE_Y %.3ff\n" % (LAMP_X, LAMP_Z, CRED_TOP))
        fh.write("#define GLASS_R %.3ff\n#define GLASS_H %.3ff\n#define GLASS_Y0 %.3ff\n" % (GLASS_R - 0.03, GLASS_H - 0.04, GLASS_Y0 + 0.02))
        fh.write("#define CRED_TOP %.3ff\n" % CRED_TOP)
        fh.write("#define PENDANT_Y %.3ff\n#define PENDANT_X 0.0f\n#define PENDANT_Z -1.0f\n" % (RH - 1.35))
        fh.write("#define TV_X %.3ff\n#define TV_Z %.3ff\n#define TV_LIGHT_Y 2.9f\n" % (TV_POS[0] - 0.9, TV_POS[1] + 0.2))
        fh.write("#define SWITCH_X %.3ff\n#define SWITCH_Y %.3ff\n#define SWITCH_Z %.3ff\n" % (SWITCH_X, SWITCH_Y, RZ1))
        fh.write("#define FLOORLAMP_X -7.7f\n#define FLOORLAMP_Z 2.3f\n#define FLOORLAMP_Y 4.5f\n")
    # app icon
    icon = Image.new("RGB", (144, 80), (36, 22, 14)); d = ImageDraw.Draw(icon)
    for i in range(80): d.line([(0, i), (144, i)], fill=(40 + i // 3, 24 + i // 5, 14))
    d.rectangle([52, 62, 92, 74], fill=(190, 140, 60)); d.rectangle([56, 14, 88, 62], fill=(250, 170, 60), outline=(255, 230, 190))
    d.rectangle([52, 8, 92, 16], fill=(190, 140, 60))
    d.ellipse([62, 40, 82, 58], fill=(255, 60, 120)); d.ellipse([66, 24, 80, 36], fill=(255, 210, 70))
    d.text((6, 4), "KIRK", fill=(120, 255, 140)); d.text((6, 66), "LAVA", fill=(120, 255, 140))
    icon.save(os.path.join(RES, "ICON0.PNG"))
    print("done ->", OUT)


if __name__ == "__main__":
    main()
