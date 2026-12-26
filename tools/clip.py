#!/usr/bin/env python3
"""Frames to a Flash 6 movie (site/clip.swf): clip.py FRAME_DIR [width quality]
One JPEG per frame, stretched to fill 480x272. 10 fps, loops."""
import glob, io, os, struct, sys
from PIL import Image, ImageOps

def bits(fields):
    s = ''.join(format(v & ((1 << n) - 1), '0%db' % n) for v, n in fields if n)
    s += '0' * (-len(s) % 8)
    return int(s, 2).to_bytes(len(s) // 8, 'big')

def width(*v):
    return max((x if x >= 0 else ~x).bit_length() + 1 for x in v)

def rect(w, h):
    n = width(w, h)
    return bits([(n, 5), (0, n), (w, n), (0, n), (h, n)])

def tag(code, body=b''):
    if len(body) < 63 and code != 21:
        return struct.pack('<H', code << 6 | len(body)) + body
    return struct.pack('<HI', code << 6 | 63, len(body)) + body

def shape(ident, bitmap, w, h):
    W, H = 480 * 20, 272 * 20
    sx, sy = round(W / w * 65536), round(H / h * 65536)     # twips per pixel, 16.16
    n = width(sx, sy)
    matrix = bits([(1, 1), (n, 5), (sx, n), (sy, n), (0, 1), (0, 5)])
    fill = bytes([1, 0x41]) + struct.pack('<H', bitmap) + matrix + bytes([0])
    m = width(W, H)
    edge = lambda vertical, d: [(1, 1), (1, 1), (m - 2, 4), (0, 1), (vertical, 1), (d, m)]
    path = [(0, 1), (0, 1), (0, 1), (1, 1), (0, 1), (1, 1), (1, 5), (0, 1), (0, 1), (1, 1)]
    path += edge(0, W) + edge(1, H) + edge(0, -W) + edge(1, -H) + [(0, 6)]
    return tag(2, struct.pack('<H', ident) + rect(W, H) + fill + bytes([0x10]) + bits(path))

def build(frames, w, q):
    h = round(w * 272 / 480)
    body = tag(9, bytes(3))
    for i, f in enumerate(frames):
        pic = ImageOps.fit(Image.open(f).convert('RGB'), (w, h), Image.LANCZOS)
        j = io.BytesIO()
        pic.save(j, 'JPEG', quality=q, optimize=True, subsampling=2)
        bm, sh = 2 * i + 1, 2 * i + 2
        body += tag(21, struct.pack('<H', bm) + j.getvalue()) + shape(sh, bm, w, h)
        # first frame places the shape at depth 1, later ones swap it
        body += tag(26, struct.pack('<BHH', 0x02 if i == 0 else 0x03, 1, sh)) + tag(1)
    body += tag(0)
    data = rect(480 * 20, 272 * 20) + struct.pack('<HH', 10 << 8, len(frames)) + body
    return b'FWS\x06' + struct.pack('<I', len(data) + 8) + data

if __name__ == '__main__':
    frames = sorted(glob.glob(os.path.join(sys.argv[1], '*.jpg')))
    w, q = (int(a) for a in sys.argv[2:4]) if len(sys.argv) > 3 else (320, 55)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'site', 'clip.swf')
    open(out, 'wb').write(build(frames, w, q))
    print(len(frames), 'frames', os.path.getsize(out), 'bytes')
