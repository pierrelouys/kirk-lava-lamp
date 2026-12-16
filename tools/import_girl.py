#!/usr/bin/env python3
"""
Imports the player character from assets_src/girl_tripo_rigged.glb (Tripo AI auto-rig: a Mixamo skeleton, 4-influence skin weights,
one 2048x2048 texture, no animation clips; packed by gltfpack with EXT_meshopt_compression + KHR_mesh_quantization) and writes
what the game loads:

  assets/girl/girl.m3a   M3D skinned-actor text file: mesh, skeleton and every animation clip
  assets/girl/girl.png   512x512 RGB texture (downscaled from 2048x2048)
  app/girl_layout.h      constants shared with the C++ side (scale, clip frame ranges, furniture colliders, seats)

What it does, step by step
  1. decodes the GLB (tools/meshopt_decode.py) and reads the skin;
  2. bakes a natural standing pose into the mesh with the file's own skin weights (arms down, hands relaxed) - the T-pose of
     the export is not usable as a rest pose;
  3. maps the 65 Mixamo joints onto 26 M3D bones (fingers merge into the hand, toes into the foot) and adds skirt-panel and
     twin-tail bones;
  4. reduces the weights to M3D's limits: ONE bone per vertex, at most TWO bones per triangle (fixed up by re-assigning);
  5. writes the clips (idle, walk, sit down, sit idle, stand up) from tools/gen_girl.py's pose tables, remapped to these bones.

Usage: python3 tools/import_girl.py [path/to/rigged.glb] [--preview DIR]       (needs numpy + Pillow)
"""
import os, sys, io, json, struct, math, argparse
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import meshopt_decode as mo
import gen_girl as g           # clip/pose tables, layout writer, preview raster (its procedural mesh is retired)

GLB = os.path.join(ROOT, "assets_src", "girl_tripo_rigged.glb")
OUT = os.path.join(ROOT, "assets", "girl")
HEIGHT_M = 1.50                # authored height; the game scales it by GIRL_SCALE
TEX = 512

# ----------------------------------------------------------------------------------------------------------------------
# GLB decoding
# ----------------------------------------------------------------------------------------------------------------------
def load_rigged(path):
    b = open(path, "rb").read(); off = 12; ch = []
    while off < len(b):
        l, t = struct.unpack("<I4s", b[off:off + 8]); ch.append(b[off + 8:off + 8 + l]); off += 8 + l
    j = json.loads(ch[0]); bin_ = ch[1]
    def view(i):
        v = j["bufferViews"][i]; e = v["extensions"]["EXT_meshopt_compression"]
        raw = bin_[e["byteOffset"]:e["byteOffset"] + e["byteLength"]]
        if e["mode"] == "ATTRIBUTES":
            dec = mo.decode_vertex_buffer(raw, e["count"], e["byteStride"])
            return mo.apply_filter(dec.reshape(-1), e["count"], e["byteStride"], e.get("filter"))
        return mo.decode_index_buffer(raw, e["count"], e["byteStride"])
    A = j["accessors"]; prim = j["meshes"][0]["primitives"][0]; at = prim["attributes"]
    def acc(i, dt, n):
        a = A[i]; stride = j["bufferViews"][a["bufferView"]]["extensions"]["EXT_meshopt_compression"]["byteStride"]
        raw = np.asarray(view(a["bufferView"])).reshape(a["count"], stride)
        return raw[:, :np.dtype(dt).itemsize * n].copy().view(dt).reshape(a["count"], n)
    P = acc(at["POSITION"], "<f4", 3).astype(float)
    N = acc(at["NORMAL"], "i1", 3).astype(float) / 127.0
    UV = acc(at["TEXCOORD_0"], "<f4", 2).astype(float)
    J = acc(at["JOINTS_0"], "u1", 4).astype(int)
    W = acc(at["WEIGHTS_0"], "u1", 4).astype(float) / 255.0
    T = np.asarray(view(A[prim["indices"]]["bufferView"])).reshape(-1, 3).astype(int)
    assert T.max() < len(P), "index decode failed"
    sk = j["skins"][0]
    ibm = acc(sk["inverseBindMatrices"], "<f4", 16).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
    im = j["images"][0]; v = j["bufferViews"][im["bufferView"]]
    tex = Image.open(io.BytesIO(bin_[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]])).convert("RGB")
    node_of = sk["joints"]; names = [j["nodes"][k]["name"].replace("mixamorig:", "") for k in node_of]
    jidx = {n: i for i, n in enumerate(node_of)}
    parent = [-1] * len(node_of)
    for i, n in enumerate(node_of):
        for c in j["nodes"][n].get("children", []):
            if c in jidx: parent[jidx[c]] = i
    return dict(P=P, N=N, UV=UV, J=J, W=W, T=T, ibm=ibm, tex=tex, names=names, parent=parent)


def fill_holes(P, T, max_loop=8, max_extent=0.17, min_y=1.2):
    """The export has small genuine holes in the face and hair (some bordered by triangles wound the other way round).
    Find boundary loops on the position-welded mesh using UNDIRECTED edges, and fan-fill the small head loops with the
    existing vertices (UVs / weights come from the neighbouring triangles), wound to face away from the body axis."""
    key = {}; weld = np.zeros(len(P), int)
    for i, p in enumerate(P): weld[i] = key.setdefault(tuple(np.round(p, 4)), len(key))
    cnt = {}
    for tri in T:
        for a, b in ((0, 1), (1, 2), (2, 0)):
            wa, wb = weld[tri[a]], weld[tri[b]]
            if wa != wb: cnt[(min(wa, wb), max(wa, wb))] = cnt.get((min(wa, wb), max(wa, wb)), 0) + 1
    adj = {}
    for (wa, wb), c in cnt.items():
        if c == 1: adj.setdefault(wa, []).append(wb); adj.setdefault(wb, []).append(wa)
    rep = {}
    for i in range(len(P)): rep.setdefault(weld[i], i)
    new = []; used = set(); nloops = 0
    for start in sorted(adj):
        if start in used or len(adj[start]) != 2: continue
        loop = [start]; prev = None; cur = start; ok = True
        while True:
            nb = [x for x in adj[cur] if x != prev]
            if not nb: ok = False; break
            prev, cur = cur, nb[0]
            if cur == start: break
            if cur in loop or len(loop) >= max_loop or len(adj.get(cur, [])) != 2: ok = False; break
            loop.append(cur)
        if not ok or len(loop) < 3: continue
        pts = np.array([P[rep[w]] for w in loop])
        if np.ptp(pts, axis=0).max() > max_extent or pts[:, 1].mean() < min_y: continue
        for w in loop: used.add(w)
        vi = [rep[w] for w in loop]
        for k in range(1, len(vi) - 1):
            tri = [vi[0], vi[k], vi[k + 1]]
            n_ = np.cross(P[tri[1]] - P[tri[0]], P[tri[2]] - P[tri[0]]); c_ = P[tri].mean(axis=0) - np.array([0.0, P[tri].mean(axis=0)[1], 0.0])
            if np.dot(n_, c_) < 0: tri = [tri[0], tri[2], tri[1]]
            new.append(tuple(tri))
        nloops += 1
    print("filled %d head holes with %d triangles" % (nloops, len(new)))
    return np.vstack([T, np.array(new, int)]) if new else T

def fill_holes_directed(P, T, max_loop=8, max_extent=0.17):
    """second pass: loops that are boundaries in the directed sense (consistently wound neighbours)"""
    key = {}; weld = np.zeros(len(P), int)
    for i, p in enumerate(P): weld[i] = key.setdefault(tuple(np.round(p, 4)), len(key))
    edges = {}
    for t, tri in enumerate(T):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            wa, wb = weld[tri[a]], weld[tri[b]]
            if wa != wb: edges.setdefault((wa, wb), []).append((t, tri[a]))
    boundary = {}
    for (wa, wb), lst in edges.items():
        if (wb, wa) not in edges and len(lst) == 1: boundary.setdefault(wb, []).append((wa, lst[0][1]))
    rep = {}
    for i in range(len(P)): rep.setdefault(weld[i], i)
    new = []; used = set()
    for start in list(boundary):
        if start in used: continue
        loop = [start]; cur = start; ok = True
        while True:
            nxt = boundary.get(cur)
            if not nxt: ok = False; break
            cur = nxt[0][0]
            if cur == start: break
            if cur in loop or len(loop) > max_loop: ok = False; break
            loop.append(cur)
        if not ok or len(loop) < 3: continue
        pts = np.array([P[rep[w]] for w in loop])
        if np.ptp(pts, axis=0).max() > max_extent or pts[:, 1].mean() < 1.0: continue
        for w in loop: used.add(w)
        vi = [rep[w] for w in loop]
        for k in range(1, len(vi) - 1): new.append((vi[0], vi[k], vi[k + 1]))
    print("directed pass: filled %d triangles" % len(new))
    return np.vstack([T, np.array(new, int)]) if new else T


def add_missing_face_triangles(m, region=((-0.02, 0.09), (1.24, 1.40), (-9.0, -0.03)), rounds=4):
    """The export is missing triangles on the cheek: the head interior shows through. Find triples of welded vertices whose edges are
    open (used by one triangle or none) and which form no triangle yet, and add them (front-facing). Returns the new triangle ids."""
    import itertools
    R = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float)
    new_ids = []
    for _ in range(rounds):
        P = m["P"] @ R.T * 1.5; T = m["T"]
        key = {}; weld = np.zeros(len(P), int)
        for i, p in enumerate(P): weld[i] = key.setdefault(tuple(np.round(p, 4)), len(key))
        rep = {}
        for i in range(len(P)): rep.setdefault(weld[i], i)
        cnt = {}
        for tri in T:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                wa, wb = weld[tri[a]], weld[tri[b]]
                if wa != wb: cnt[(min(wa, wb), max(wa, wb))] = cnt.get((min(wa, wb), max(wa, wb)), 0) + 1
        ec = lambda a, b: cnt.get((min(a, b), max(a, b)), 0)
        near = [w for w, i in rep.items() if region[0][0] < P[i, 0] < region[0][1] and region[1][0] < P[i, 1] < region[1][1] and region[2][0] < P[i, 2] < region[2][1]]
        have = {tuple(sorted(weld[t])) for t in T}
        found = None
        for a, b, c in itertools.combinations(near, 3):
            es = [ec(a, b), ec(b, c), ec(c, a)]
            if tuple(sorted((a, b, c))) in have or max(es) > 1 or es.count(1) < 2: continue
            found = (a, b, c); break
        if not found: break
        tri = [rep[w] for w in found]
        n_ = np.cross(P[tri[1]] - P[tri[0]], P[tri[2]] - P[tri[0]])
        if n_[2] > 0: tri = [tri[0], tri[2], tri[1]]
        ids = []
        for v in tri:
            nv = len(m["P"])
            for k_ in ("P", "N", "UV", "J", "W"): m[k_] = np.vstack([m[k_], m[k_][v:v + 1]])
            ids.append(nv)
        m["T"] = np.vstack([m["T"], np.array([ids])]); new_ids.append(len(m["T"]) - 1)
    print("missing face triangles added: %d" % len(new_ids))
    return m, new_ids

def fix_face_uvs(m, tex, extra=()):
    """One face triangle of the export (cheek / lower right eye) has no eye in its UV island: the texture there is hair.
    The face is symmetric, so bake that triangle's appearance from its mirror image (the intact left eye): the triangle gets
    fresh UVs in a free block of the texture, filled by sampling the mirrored point of the face. Returns (m, texture)."""
    P = m["P"] @ np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float).T * 1.5; UV = m["UV"]; T = m["T"]
    S = tex.size[0]; tx = np.asarray(tex).astype(int)
    def col(uv): return tx[int(uv[1] * (S - 1)) % S, int(uv[0] * (S - 1)) % S]
    c = P[T].mean(axis=1)
    face = np.where((c[:, 2] < -0.06) & (np.abs(c[:, 0]) < 0.10) & (c[:, 1] > 1.28) & (c[:, 1] < 1.44))[0]
    def is_dark(t):
        cc = col(UV[T[t]].mean(axis=0)); return cc.max() < 60 and abs(int(cc[1]) - int(cc[0])) < 6
    def is_hair(t):
        cc = col(UV[T[t]].mean(axis=0)); return cc[1] > cc[0] + 4 and cc[0] < 95
    def area(t): return 0.5 * np.linalg.norm(np.cross(P[T[t, 1]] - P[T[t, 0]], P[T[t, 2]] - P[T[t, 0]]))
    def on_cheek(t):
        q = P[T[t]]; return (q[:, 1].min() > 1.32 and q[:, 1].max() < 1.38 and q[:, 2].max() < -0.06 and q[:, 2].min() > -0.095 and np.abs(q[:, 0]).max() < 0.07)
    old = [t for t in face if (is_dark(t) or is_hair(t)) and area(t) > 0.0008 and on_cheek(t)]
    bad = old + [t for t in extra if t not in old]
    if not bad: print("face fix: nothing to do"); return m, tex
    # free block in the texture: rasterize every triangle's UV footprint, dilate, find an empty square
    from PIL import ImageDraw, ImageFilter
    maskimg = Image.new("L", (S, S), 0); md = ImageDraw.Draw(maskimg)
    for t in range(len(T)):
        md.polygon([tuple(p) for p in (UV[T[t]] * (S - 1))], fill=255, outline=255)
    cov = np.asarray(maskimg.filter(ImageFilter.MaxFilter(3))) > 0
    B = 24
    def find_block():
        for y in range(4, S - B - 4, 4):
            for x in range(4, S - B - 4, 4):
                if not cov[y:y + B, x:x + B].any(): cov[y - 3:y + B + 3, x - 3:x + B + 3] = True; return (x, y)
        raise AssertionError("no free texture block")
    out = tex.copy(); px = out.load()
    cand = [t for t in face if t not in bad and t < len(T) - len(extra) and not is_hair(t) and not is_dark(t)]
    def tri_bary(pt, tri):
        a, b, c_ = tri[:, :2]; v0 = b - a; v1 = c_ - a; v2 = pt - a
        d00 = v0 @ v0; d01 = v0 @ v1; d11 = v1 @ v1; d20 = v2 @ v0; d21 = v2 @ v1; den = d00 * d11 - d01 * d01
        if abs(den) < 1e-12: return None
        v = (d11 * d20 - d01 * d21) / den; w = (d00 * d21 - d01 * d20) / den; u = 1 - v - w
        return (u, v, w) if min(u, v, w) >= -1e-6 else None
    new_uv = []
    hi = np.asarray(m["tex"]).astype(float); SH = hi.shape[0]            # sample the ORIGINAL 2048 texture, 3x3 sub-samples per block pixel
    def sample_hi(uv):
        fx, fy = uv[0] * (SH - 1), uv[1] * (SH - 1); x0_, y0_ = int(fx) % SH, int(fy) % SH; x1_, y1_ = (x0_ + 1) % SH, (y0_ + 1) % SH; ax, ay = fx - int(fx), fy - int(fy)
        return hi[y0_, x0_] * (1 - ax) * (1 - ay) + hi[y0_, x1_] * ax * (1 - ay) + hi[y1_, x0_] * (1 - ax) * ay + hi[y1_, x1_] * ax * ay
    for t in bad:
        free = find_block()
        for yy in range(free[1] - 2, free[1] + B + 2):             # start from plain skin: whatever the AI texture had here is unrelated
            for xx in range(free[0] - 2, free[0] + B + 2): px[xx, yy] = (244, 208, 159)
        tri = P[T[t]]; xy = tri[:, :2]
        lo = xy.min(axis=0); span = max(np.ptp(xy[:, 0]), np.ptp(xy[:, 1])); sc = (B - 8) / span
        uvs_px = (xy - lo) * sc + 4 + np.array(free)
        uvs_px[:, 1] = (np.array(free)[1] + B - 4) - (xy[:, 1] - lo[1]) * sc          # image y grows downwards, world y upwards
        new_uv.append(uvs_px / (S - 1))
        for yy in range(free[1], free[1] + B):
            for xx in range(free[0], free[0] + B):
                acc_ = np.zeros(3); nacc = 0
                for sy in (-1 / 3, 0, 1 / 3):
                    for sx_ in (-1 / 3, 0, 1 / 3):
                        wx = (xx + sx_ - free[0] - 4) / sc + lo[0]; wy = (free[1] + B - 4 - (yy + sy)) / sc + lo[1]
                        if tri_bary(np.array([wx, wy]), tri) is None:                    # margin pixels: pull the sample point inside
                            d = np.linalg.norm(xy - np.array([wx, wy]), axis=1); k = int(d.argmin()); wx, wy = xy[k] * 0.85 + xy.mean(axis=0) * 0.15
                        if t in old and not (1.322 < wy < 1.372 and 0.018 < wx < 0.066): continue
                        mx = -wx; best = None
                        for ct in cand:
                            b2 = tri_bary(np.array([mx, wy]), P[T[ct]])
                            if b2 is None: continue
                            z = (np.array(b2) * P[T[ct]][:, 2]).sum()
                            if best is None or z < best[0]: best = (z, ct, b2)
                        if best is None: continue
                        acc_ += sample_hi((np.array(best[2])[:, None] * UV[T[best[1]]]).sum(axis=0)); nacc += 1
                if nacc: px[xx, yy] = tuple(int(round(v)) for v in acc_ / nacc)
    for t, uvq in zip(bad, new_uv):
        for k in range(3):
            v = T[t, k]; nv = len(m["P"])
            for key in ("P", "N", "UV", "J", "W"): m[key] = np.vstack([m[key], m[key][v:v + 1]])
            m["UV"][nv] = uvq[k]; T[t, k] = nv
    m["T"] = T
    print("face fix: %d cheek triangle(s) baked from the mirrored face" % len(bad))
    return m, out

# ----------------------------------------------------------------------------------------------------------------------
# pose baking: FK with world-axis rotations about each joint's posed pivot (parent first, then own rotation)
# ----------------------------------------------------------------------------------------------------------------------
def rot_axis(axis, deg):
    a = np.asarray(axis, float); a = a / np.linalg.norm(a); t = math.radians(deg); c, s = math.cos(t), math.sin(t)
    x, y, z = a
    return np.array([[c + x*x*(1-c), x*y*(1-c) - z*s, x*z*(1-c) + y*s], [y*x*(1-c) + z*s, c + y*y*(1-c), y*z*(1-c) - x*s], [z*x*(1-c) - y*s, z*y*(1-c) + x*s, c + z*z*(1-c)]])

# desired rotations (world axes, glTF axes: the model faces +X, arms run along +/-Z, Y is up) applied after the parent's pose
# ARM_DOWN 58: the arms hang 32 degrees off the body. Measured with --check: at 70 degrees 68-75 arm vertices were inside the skirt
# (up to 3.7 cm) during idle/walk, at 58 it is 4 vertices (6 mm) in idle and 0 in walk.
ARM_DOWN = float(os.environ.get("ARM_DOWN", 58.0))          # degrees from the T-pose; leaves the arms 20 degrees off the body so they clear the skirt
def pose0_rotations(names):
    Q = {}
    for side, sgn in (("Left", -1.0), ("Right", 1.0)):
        # left arm runs towards -Z; rotating about +X by +angle swings -Z downwards (and the right arm the opposite way)
        Q[side + "Arm"] = rot_axis((1, 0, 0), -ARM_DOWN if side == "Left" else ARM_DOWN)     # left arm runs along -Z, right along +Z
        Q[side + "ForeArm"] = rot_axis((0, 0, 1), 8.0)             # elbows bent slightly forward (+X)
        Q[side + "Hand"] = rot_axis((0, 0, 1), 6.0)
        for f, curls in (("Index", (22, 30, 26)), ("Middle", (26, 34, 28)), ("Ring", (28, 36, 30)), ("Pinky", (30, 38, 30))):
            for k, c in enumerate(curls): Q["%sHand%s%d" % (side, f, k + 1)] = rot_axis((1, 0, 0), (c if side == "Left" else -c) * -1.0)
        for k, c in enumerate((12, 10, 8)): Q["%sHandThumb%d" % (side, k + 1)] = rot_axis((1, 0, 0), (c if side == "Left" else -c) * -1.0)
    return Q

def bake_pose(m, Q):
    names, parent, ibm = m["names"], m["parent"], m["ibm"]
    n = len(names); bind = np.array([np.linalg.inv(M) for M in ibm]); piv = bind[:, :3, 3]
    M = [None] * n
    order = sorted(range(n), key=lambda k: sum(1 for _ in iter(lambda k=k: None, 1)) if False else 0)
    depth = [0] * n
    for k in range(n):
        d = 0; p = parent[k]
        while p >= 0: d += 1; p = parent[p]
        depth[k] = d
    for k in sorted(range(n), key=lambda k: depth[k]):
        Mp = M[parent[k]] if parent[k] >= 0 else np.eye(4)
        p = (Mp @ np.append(piv[k], 1.0))[:3]
        R = np.eye(4)
        if names[k] in Q:
            R[:3, :3] = Q[names[k]]; R[:3, 3] = p - Q[names[k]] @ p
        M[k] = R @ Mp
    M = np.array(M)
    P = m["P"]; N = m["N"]; J = m["J"]; W = m["W"]
    Ph = np.hstack([P, np.ones((len(P), 1))])
    Pn = np.zeros_like(P); Nn = np.zeros_like(N)
    for i in range(4):
        Mi = M[J[:, i]]
        Pn += W[:, i:i + 1] * np.einsum("vij,vj->vi", Mi, Ph)[:, :3]
        Nn += W[:, i:i + 1] * np.einsum("vij,vj->vi", Mi[:, :3, :3], N)
    Nn /= np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-9)
    pivots_posed = np.array([(M[k] @ np.append(piv[k], 1.0))[:3] for k in range(n)])
    return Pn, Nn, pivots_posed

# ----------------------------------------------------------------------------------------------------------------------
# M3D skeleton
# ----------------------------------------------------------------------------------------------------------------------
# (bone name, Mixamo joint it follows or None, parent bone name)
BONE_TABLE = [
    ("root", "Hips", None), ("spine", "Spine", "root"), ("spine1", "Spine1", "spine"), ("chest", "Spine2", "spine1"),
    ("head", "Head", "chest"),
    ("armL_up", "LeftArm", "chest"), ("armL_lo", "LeftForeArm", "armL_up"), ("handL", "LeftHand", "armL_lo"),
    ("armR_up", "RightArm", "chest"), ("armR_lo", "RightForeArm", "armR_up"), ("handR", "RightHand", "armR_lo"),
    ("thighL", "LeftUpLeg", "root"), ("shinL", "LeftLeg", "thighL"), ("footL", "LeftFoot", "shinL"),
    ("thighR", "RightUpLeg", "root"), ("shinR", "RightLeg", "thighR"), ("footR", "RightFoot", "shinR"),
    ("skirtF", None, "root"), ("skirtL", None, "root"), ("skirtB", None, "root"), ("skirtR", None, "root"),
    ("pigL", None, "head"), ("pigR", None, "head"),
]
BNAME = [b[0] for b in BONE_TABLE]; BIDX = {n: i for i, n in enumerate(BNAME)}
def joint_to_bone(jname):
    """map any Mixamo joint onto one of our bones (fingers -> hand, toes -> foot, ...)"""
    for side in ("Left", "Right"):
        if jname.startswith(side + "Hand"): return BIDX["handL" if side == "Left" else "handR"]
        if jname.startswith(side + "Toe"): return BIDX["footL" if side == "Left" else "footR"]
    for b, jn, _ in BONE_TABLE:
        if jn == jname: return BIDX[b]
    if jname.startswith("Head") or jname == "Neck": return BIDX["head"]
    return BIDX["chest"]            # clavicles etc.

# names used by the pose tables in gen_girl.py -> our bones (tables written for the procedural rig)
POSE_ALIAS = {"root": ["root"], "spine": ["spine", "spine1"], "chest": ["chest"], "neck": ["head"], "head": ["head"],
              "armL_up": ["armL_up"], "armL_lo": ["armL_lo"], "handL": ["handL"], "armR_up": ["armR_up"], "armR_lo": ["armR_lo"], "handR": ["handR"],
              "thighL": ["thighL"], "shinL": ["shinL"], "footL": ["footL"], "thighR": ["thighR"], "shinR": ["shinR"], "footR": ["footR"],
              "skirtF": ["skirtF"], "skirtL": ["skirtL"], "skirtB": ["skirtB"], "skirtR": ["skirtR"],
              "pigL_a": ["pigL"], "pigL_b": ["pigL"], "pigR_a": ["pigR"], "pigR_b": ["pigR"]}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("glb", nargs="?", default=GLB); ap.add_argument("--preview", metavar="DIR"); ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    m = load_rigged(args.glb)
    tex512 = m["tex"].resize((TEX, TEX), Image.LANCZOS)
    m, new_tris = add_missing_face_triangles(m)
    m, tex512 = fix_face_uvs(m, tex512, new_tris)
    names = m["names"]
    Pn, Nn, piv = bake_pose(m, pose0_rotations(names))
    # glTF model faces +X; the project's convention is front = -Z, feet on y = 0
    R = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float)
    Pn = Pn @ R.T; Nn = Nn @ R.T; piv = piv @ R.T
    ymin = Pn[:, 1].min(); sc = HEIGHT_M / (Pn[:, 1].max() - ymin)
    Pn[:, 1] -= ymin; piv[:, 1] -= ymin; Pn *= sc; piv *= sc
    T = m["T"].copy(); UV = m["UV"]
    # drop the stray sliver triangles of the export (one runs 0.6 m from the face down to the chest)
    ed = np.stack([np.linalg.norm(Pn[T[:, a_]] - Pn[T[:, b_]], axis=1) for a_, b_ in ((0, 1), (1, 2), (2, 0))], 1)
    keep = ed.max(axis=1) < 0.40
    print("removed %d sliver triangles" % int((~keep).sum())); T = T[keep]
    T = fill_holes_directed(Pn, T)
    T = fill_holes(Pn, T)
    # glTF's winding is kept, but ~75 triangles (hair cards, eyelids) are wound opposite to their normals and would vanish under
    # back-face culling: those are emitted with both windings (the export is evidently meant to be seen from either side)
    fn = np.cross(Pn[T[:, 1]] - Pn[T[:, 0]], Pn[T[:, 2]] - Pn[T[:, 0]]); dis = np.einsum("ij,ij->i", fn, Nn[T].sum(axis=1)) < 0
    cy = Pn[T].mean(axis=1)[:, 1]; dis = dis | (cy > 1.25)        # the whole head / hair is emitted double-sided: some hair locks are wound inwards
    T = np.vstack([T, T[dis][:, [0, 2, 1]]]); print("double-sided triangles: %d" % int(dis.sum()))
    tex = tex512
    nV = len(Pn)

    # ---- per-vertex candidate bones (sum of the weights that map onto each bone)
    cand = np.zeros((nV, len(BNAME)))
    jmap = [joint_to_bone(n) for n in names]
    for i in range(4):
        for v in range(nV): cand[v, jmap[m["J"][v, i]]] += m["W"][v, i]
    # ---- texture colour classification: skirt (blue) and hair (dark green)
    tx = np.asarray(tex).astype(int); col = tx[(UV[:, 1] * (TEX - 1)).astype(int).clip(0, TEX - 1), (UV[:, 0] * (TEX - 1)).astype(int).clip(0, TEX - 1)]
    is_skirt = (col[:, 2] > col[:, 0] + 20) & (col[:, 2] > col[:, 1] + 10) & (Pn[:, 1] > 0.50) & (Pn[:, 1] < 1.10)
    hips_y = piv[names.index("Hips"), 1]; head_y = piv[names.index("Head"), 1]
    is_hair = (col[:, 1] > col[:, 0] + 4) & (col[:, 0] < 95) & (col[:, 2] < 110) & (Pn[:, 1] > head_y - 0.02)
    # twin tails: hair low at the sides of the head
    jaw_y = head_y + 0.03
    is_tail = is_hair & (np.abs(Pn[:, 0]) > 0.075) & (Pn[:, 1] < jaw_y + 0.075)
    # skirt panels by angle (0 = front = -Z); upper part stays on the hips so the waistband doesn't swing
    skirt_top = Pn[is_skirt, 1].max(); skirt_bot = Pn[is_skirt, 1].min(); span = skirt_top - skirt_bot
    for v in np.where(is_skirt)[0]:
        if Pn[v, 1] > skirt_bot + 0.78 * span: cand[v] = 0; cand[v, BIDX["root"]] = 1.0; continue
        a = math.degrees(math.atan2(Pn[v, 0], -Pn[v, 2])) % 360.0
        sec = int(((a + 45.0) % 360.0) // 90.0)
        cand[v] = 0; cand[v, BIDX[("skirtF", "skirtR", "skirtB", "skirtL")[sec]]] = 1.0
    for v in np.where(is_tail)[0]:
        cand[v] = 0; cand[v, BIDX["pigL" if Pn[v, 0] < 0 else "pigR"]] = 1.0
    bone = cand.argmax(axis=1)

    # ---- at most two bones per triangle: randomized relaxation. Re-assign the cheapest vertex of a random offending triangle
    #      (cost = weight lost); noise breaks the cycles a deterministic pass runs into.
    def violators():
        b = bone[T]
        return np.where((b[:, 0] != b[:, 1]) & (b[:, 1] != b[:, 2]) & (b[:, 0] != b[:, 2]))[0].tolist()
    rng = np.random.default_rng(7)
    frozen = np.zeros(nV, bool)
    for outer in range(30):
        for it in range(3000):
            bad = violators()
            if not bad: break
            t = bad[int(rng.integers(len(bad)))]
            vs = T[t]; bs = [bone[v] for v in vs]
            best = None
            for vi in range(3):
                if frozen[vs[vi]]: continue
                for tb in {bs[k] for k in range(3) if k != vi}:
                    cost = cand[vs[vi], bone[vs[vi]]] - cand[vs[vi], tb] + float(rng.random()) * 0.35
                    if best is None or cost < best[0]: best = (cost, vs[vi], tb)
            if best: bone[best[1]] = best[2]
        bad = violators()
        if not bad: break
        for t in bad:                       # stubborn: put the whole triangle on one bone and freeze it
            vs = T[t]; tb = int(sum(cand[v] for v in vs).argmax())
            for v in vs: bone[v] = tb; frozen[v] = True
    left = violators()
    if left:
        for t in left: print("  3-bone tri", [BNAME[bone[v]] for v in T[t]], [tuple(np.round(Pn[v],2)) for v in T[t]])
    assert not left, "%d triangles still touch three bones" % len(left)
    is_skirt_final = is_skirt
    print("bones used %d of %d, triangles %d, vertices %d" % (len(set(bone)), len(BNAME), len(T), nV))

    # ---- bone pivots (posed joints; skirt panels at the waist, twin tails at the root of each tail)
    pv = np.zeros((len(BNAME), 3))
    for bnm, jn, _ in BONE_TABLE:
        if jn: pv[BIDX[bnm]] = piv[names.index(jn)]
    waist = piv[names.index("Hips")].copy(); waist[1] = skirt_top - 0.02
    for s_ in ("skirtF", "skirtL", "skirtB", "skirtR"): pv[BIDX[s_]] = waist
    for side, nm in ((-1, "pigL"), (1, "pigR")):
        sel = is_tail & ((Pn[:, 0] < 0) if side < 0 else (Pn[:, 0] > 0))
        pv[BIDX[nm]] = [Pn[sel, 0].mean(), Pn[sel, 1].max(), Pn[sel, 2].mean()] if sel.any() else piv[names.index("Head")]
    # the pose tables were written for a rig with the hips at HIP_Y; the sit clip needs the real one
    hip_y = float(pv[0, 1]); g.HIP_Y = hip_y; g.SIT_DY = hip_y - g.SEAT_TOP / g.GIRL_SCALE - g.SIT_PELVIS

    os.makedirs(OUT, exist_ok=True)
    tex.save(os.path.join(OUT, "girl.png"), optimize=True)
    frames = g.build_clips(); g.CLIPS_FRAMES = frames
    write_m3a(os.path.join(OUT, "girl.m3a"), Pn, Nn, UV, bone, T, pv, frames)
    g.write_layout(g.LAYOUT_H, len(T))
    with open(g.LAYOUT_H, "a") as fh:
        fh.write("#define GIRL_TEX_PSM COLOR_5650   /* girl.png is a 512x512 RGB image */\n#undef GIRL_OUTLINE\n#define GIRL_OUTLINE 0.0f        /* the painted texture carries its own ink lines: no second outline pass */\n#define GIRL_RIGGED 1\n")
    print("wrote %s (%d bones, %d frames) and girl.png" % (os.path.join(OUT, "girl.m3a"), len(BNAME), len(frames)))
    if args.check: clipping_report(Pn, Nn, bone, T, pv, frames, is_skirt_final)
    if args.preview: preview(args.preview, Pn, Nn, UV, bone, T, pv, frames, tex)

SKIRT_KF = float(os.environ.get("SKIRT_KF", 0.65)); SKIRT_KB = float(os.environ.get("SKIRT_KB", 0.5))
def pose_quats(pose):
    d, dy = dict(pose[0]), pose[1]; q = {}
    # the skirt follows the legs: the front panel lifts with the forward thigh, the back panel with the rear thigh
    rxl = d.get("thighL", (0, 0, 0))[0]; rxr = d.get("thighR", (0, 0, 0))[0]
    d["skirtF"] = (SKIRT_KF * max(rxl, rxr, 0.0), 0, 0)
    d["skirtB"] = (-SKIRT_KB * max(-min(rxl, rxr), 0.0), 0, 0)
    d["skirtL"] = (0, 0, d.get("skirtL", (0, 0, 0))[2]); d["skirtR"] = (0, 0, d.get("skirtR", (0, 0, 0))[2])
    for name, (rx, ry, rz) in d.items():
        k_ = 1.0
        for b in POSE_ALIAS.get(name, []):
            r = g.euler_q(rx * k_, ry * k_, rz * k_)
            q[BIDX[b]] = g.quat_mul(r, q[BIDX[b]]) if BIDX[b] in q else r
    return q, dy

def write_m3a(path, P, N, UV, bone, T, pv, frames):
    NL = "\r\n"; nb = len(BNAME)
    out = ["PSP M3A: M3D SKINNED MODEL", "--------------------------", "NBONES %d" % nb]
    for i, (n, _, par) in enumerate(BONE_TABLE): out.append("b %s index %d parent %d" % (n, i, BIDX[par] if par else -1))
    out.append("NFRAMES %d" % len(frames))
    qs = [[np.array([0, 0, 0, 1.0]) for _ in range(nb)] for _ in frames]; dys = []
    for fi, fr in enumerate(frames):
        qd, dy = pose_quats(fr)
        for b, v in qd.items(): qs[fi][b] = v / np.linalg.norm(v)
        dys.append(dy)
    for name, (a, b_, loop) in g.CLIPS.items():
        for fi in range(a + 1, b_ + 2 if (b_ + 1) < len(frames) else b_ + 1):
            for q in range(nb):
                if np.dot(qs[fi][q], qs[fi - 1][q]) < 0: qs[fi][q] = -qs[fi][q]
    for fi in range(len(frames)):
        out.append("f")
        for q in range(nb):
            px, py, pz = pv[q]
            if q == 0: py = py + dys[fi] * g.GIRL_SCALE        # root translation: world units, unscaled by the actor
            qq = qs[fi][q]
            # M3D applies the INVERSE of each stored quaternion (its Blender exporter writes x, y, z negated): so do we
            out.append(" %.6f %.6f %.6f %.6f %.6f %.6f %.6f" % (px, py, pz, -qq[0], -qq[1], -qq[2], qq[3]))
    out.append("NFACES %d" % len(T))
    Nf = N * g.NORMAL_LEN
    for t in T:
        out.append("t")
        for vi in t:
            out.append(" %d %.6f %.6f %.5f %.5f %.5f %.6f %.6f %.6f" % (bone[vi], UV[vi][0], UV[vi][1] - 1.0, Nf[vi][0], Nf[vi][1], Nf[vi][2], P[vi][0], P[vi][1], P[vi][2]))
    assert max(len(l) for l in out) < 120
    with open(path, "wb") as fh: fh.write((NL.join(out) + NL).encode("ascii"))


def closest_on_tris(p, A, B, C):
    """closest point on each of the triangles (A,B,C arrays (n,3)) to point p (Ericson, vectorized); returns points (n,3)"""
    ab = B - A; ac = C - A; ap = p - A
    d1 = (ab * ap).sum(1); d2 = (ac * ap).sum(1)
    bp = p - B; d3 = (ab * bp).sum(1); d4 = (ac * bp).sum(1)
    cp = p - C; d5 = (ab * cp).sum(1); d6 = (ac * cp).sum(1)
    out = np.empty_like(A)
    va = d3 * d6 - d5 * d4; vb = d5 * d2 - d1 * d6; vc = d1 * d4 - d3 * d2
    den = va + vb + vc; den = np.where(np.abs(den) < 1e-15, 1e-15, den)
    v = vb / den; w = vc / den
    out = A + ab * v[:, None] + ac * w[:, None]
    # clamp barycentrics for points outside the triangle (cheap approximation: project, then clip to the triangle)
    u = 1 - v - w
    outside = (u < 0) | (v < 0) | (w < 0)
    if outside.any():
        best = None
        for (P0, P1) in ((A, B), (B, C), (C, A)):
            e = P1 - P0; t = np.clip(((p - P0) * e).sum(1) / np.maximum((e * e).sum(1), 1e-15), 0, 1); q = P0 + e * t[:, None]
            d = ((q - p) ** 2).sum(1)
            if best is None: best = (d, q)
            else: m_ = d < best[0]; best = (np.where(m_, d, best[0]), np.where(m_[:, None], q, best[1]))
        out = np.where(outside[:, None], best[1], out)
    return out

def clipping_report(P, N, bone, T, pv, frames, is_skirt, verbose=True):
    """arms must stay OUTSIDE the skirt surface, thighs/knees INSIDE it. Returns (worst arm depth, worst leg depth, per-clip table)"""
    armb = {BIDX[n] for n in ("armL_up", "armL_lo", "handL", "armR_up", "armR_lo", "handR")}
    legb = {BIDX[n] for n in ("thighL", "thighR", "shinL", "shinR")}
    ai = np.where(np.isin(bone, list(armb)))[0]; li = np.where(np.isin(bone, list(legb)) & (P[:, 1] > 0.30))[0]
    tris = T[[t for t in range(len(T)) if is_skirt[T[t]].all()]]
    rep = {}
    for name, (a, b_, loop) in g.CLIPS.items():
        worst_a = 0.0; worst_l = 0.0; na = nl = 0
        for fi in range(a, b_ + 1):
            qd, dy = pose_quats(frames[fi]); M = fk_mats(pv, qd)
            Ps = np.empty_like(P)
            for q in range(len(BNAME)):
                sel = bone == q
                if sel.any(): Ps[sel] = P[sel] @ M[q][:3, :3].T + M[q][:3, 3]
            Ps[:, 1] += dy
            A_, B_, C_ = Ps[tris[:, 0]], Ps[tris[:, 1]], Ps[tris[:, 2]]
            nrm = np.cross(B_ - A_, C_ - A_); nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
            cen = (A_ + B_ + C_) / 3.0; axis = Ps[bone == 0].mean(axis=0) if (bone == 0).any() else np.zeros(3)
            out_dir = cen - np.array([axis[0], cen[:, 1].mean() if False else 0, axis[2]]); out_dir[:, 1] = 0
            flip = (nrm * out_dir).sum(1) < 0; nrm[flip] *= -1
            for idx, kind in ((ai, "arm"), (li, "leg")):
                for v in idx[::2]:
                    cp = closest_on_tris(Ps[v], A_, B_, C_); d = np.linalg.norm(cp - Ps[v], axis=1); k = int(d.argmin())
                    sd = float(np.dot(Ps[v] - cp[k], nrm[k]))
                    if kind == "arm" and sd < -0.004 and d[k] < 0.10: worst_a = max(worst_a, -sd); na += 1
                    if kind == "leg" and sd > 0.004 and d[k] < 0.06:
                        worst_l = max(worst_l, sd); nl += 1
                        if verbose and os.environ.get("DBG") and name == "sit_idle" and fi == a: print("     leg vertex", np.round(Ps[v], 3), "bone", BNAME[bone[v]], "sd %.3f" % sd)
        rep[name] = (na, worst_a, nl, worst_l)
        if verbose: print("  clip %-9s arm-in-skirt: %4d verts (worst %.3f m)   leg-out-of-skirt: %4d verts (worst %.3f m)" % (name, na, worst_a, nl, worst_l))
    return rep

# ----------------------------------------------------------------------------------------------------------------------
# preview: the engine's skinning (parent * T(p) R T(-p), one bone per vertex) on the exported data
# ----------------------------------------------------------------------------------------------------------------------
def fk_mats(pv, qd):
    M = [None] * len(BNAME)
    for q in range(len(BNAME)):
        p = pv[q]; Rm = g.quat_to_mat(qd.get(q, np.array([0, 0, 0, 1.0])))
        m_ = np.eye(4); m_[:3, :3] = Rm; m_[:3, 3] = p - Rm @ p
        par = BONE_TABLE[q][2]
        M[q] = m_ if par is None else M[BIDX[par]] @ m_
    return M

def preview(d, P, N, UV, bone, T, pv, frames, tex):
    os.makedirs(d, exist_ok=True)
    def render(fi, yaw, size=(300, 520), tgt=(0, 0.75, 0), dist=3.4):
        qd, dy = pose_quats(frames[fi]); M = fk_mats(pv, qd)
        Ps = np.empty_like(P); Ns = np.empty_like(N)
        for q in range(len(BNAME)):
            sel = bone == q
            if sel.any(): Ps[sel] = P[sel] @ M[q][:3, :3].T + M[q][:3, 3]; Ns[sel] = N[sel] @ M[q][:3, :3].T
        Ps[:, 1] += dy
        return g.raster(Ps, Ns, UV, T, tex, dict(yaw=yaw, pitch=0.05, target=tgt, dist=dist, fov=30), size, cull=True)
    for name, ks in (("idle", [0, 1, 2, 3]), ("walk", [0, 2, 4, 6]), ("sit", [0, 1, 3, 4]), ("stand", [0, 1, 2, 3])):
        a = g.CLIPS[name][0]; W = Image.new("RGB", (1200, 520))
        for i, k in enumerate(ks): W.paste(render(a + k, 1.0), (i * 300, 0))
        W.save(os.path.join(d, "girl_%s.png" % name))
    render(0, 0.0, (420, 640)).save(os.path.join(d, "girl_front.png"))
    W = Image.new("RGB", (1260, 420))
    for i, yw in enumerate((0.0, 0.6, 1.57)): W.paste(render(0, yw, (420, 420), tgt=(0, 1.36, 0), dist=0.9), (i * 420, 0))
    W.save(os.path.join(d, "girl_head.png"))

if __name__ == "__main__":
    main()
