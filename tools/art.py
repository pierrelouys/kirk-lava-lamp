#!/usr/bin/env python3
"""Draws the page's settings detectors (sign.gif, mem.png) and its Flash lava (lava.swf)."""
import os, struct
from PIL import Image, ImageDraw, ImageFont
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'site'))
BG = (26, 8, 38)
font = ImageFont.load_default(size=13)

def label(d, text, color):
    d.text((210, 13), text, font=font, fill=color, anchor='mm')

# Animation off: the PSP shows only frame 1 (the warning). On: it plays once and rests on the last.
frames = []
for n in range(25):
    f = Image.new('RGB', (420, 26), BG); d = ImageDraw.Draw(f)
    if n == 0:
        label(d, 'ANIMATION OFF? Tools > Settings > View Settings', (255, 205, 30))
    else:
        for i in range(30):
            c = (255, 205, 30) if (i + n) % 3 == 0 else (255, 47, 134)
            for y in (1, 21):
                d.ellipse((i * 14 + 4, y, i * 14 + 8, y + 4), fill=c)
        label(d, 'NOW GLOWING ON A REAL PSP', (47, 243, 224))
    frames.append(f)
frames[0].save('sign.gif', save_all=True, append_images=frames[1:], duration=[20] + [90] * 24)

# Conserve Memory on disables PNG alpha: these fully transparent pixels then show their colour.
rgb = Image.new('RGB', (420, 26), BG)
label(ImageDraw.Draw(rgb), 'TURN CONSERVE MEMORY OFF: Tools > Settings > View Settings', (255, 205, 30))
rgb.putalpha(0)
rgb.save('mem.png')

# Flash 6 movie: blobs of wax rising through a 420x80 window
def pack(fields):
    s = ''.join(format(v & ((1 << n) - 1), '0%db' % n) for v, n in fields if n)
    s += '0' * (-len(s) % 8)
    return int(s, 2).to_bytes(len(s) // 8, 'big')

def sbits(*v):
    return max((x if x >= 0 else ~x).bit_length() + 1 for x in v)

def rect(a, b, c, d):
    n = sbits(a, b, c, d)
    return pack([(n, 5), (a, n), (b, n), (c, n), (d, n)])

def tag(code, body=b''):
    if len(body) < 63:
        return struct.pack('<H', code << 6 | len(body)) + body
    return struct.pack('<HI', code << 6 | 63, len(body)) + body

def circle(ident, r, color):
    r *= 20  # twips
    a, b = round(r * .4142), round(r * .7071)
    pts = [(r, 0), (r, a), (b, b), (a, r), (0, r), (-a, r), (-b, b), (-r, a), (-r, 0),
           (-r, -a), (-b, -b), (-a, -r), (0, -r), (a, -r), (b, -b), (r, -a), (r, 0)]
    n = sbits(r, 0)
    bits = [(0, 1), (0, 1), (0, 1), (1, 1), (0, 1), (1, 1),   # style change: move, fill 1
            (n, 5), (r, n), (0, n), (1, 1)]
    for i in range(0, 16, 2):
        (x0, y0), (cx, cy), (x1, y1) = pts[i:i + 3]
        d = [cx - x0, cy - y0, x1 - cx, y1 - cy]
        m = max(sbits(*d), 2)
        bits += [(1, 1), (0, 1), (m - 2, 4)] + [(v, m) for v in d]
    bits.append((0, 6))
    shape = struct.pack('<H', ident) + rect(-r, r, -r, r) + bytes([1, 0, *color, 0, 0x10]) + pack(bits)
    return tag(2, shape)

def place(depth, x, y, ident=None):
    x, y = x * 20, y * 20
    n = sbits(x, y)
    head = struct.pack('<BH', 6, depth) + struct.pack('<H', ident) if ident else struct.pack('<BH', 5, depth)
    return tag(26, head + pack([(0, 1), (0, 1), (n, 5), (x, n), (y, n)]))

W, H, N = 420, 80, 80
colors = [(255, 47, 134), (255, 110, 60), (255, 205, 30)]
blobs = [(10 + i * 7 % 17, 20 + i * 61 % 390, i * 37 % 160, 1 + i % 2) for i in range(14)]
body = tag(9, bytes((74, 16, 82)))
body += b''.join(circle(i + 1, b[0], colors[i % 3]) for i, b in enumerate(blobs))
for t in range(N):
    for i, (r, x, y0, v) in enumerate(blobs):
        y = (y0 - t * 2 * v) % 160 - 40   # loops cleanly over N frames
        body += place(i + 1, x, y, i + 1 if t == 0 else None)
    body += tag(1)
body += tag(0)
head = rect(0, W * 20, 0, H * 20) + struct.pack('<HH', 15 << 8, N) + body
open('lava.swf', 'wb').write(b'FWS\x06' + struct.pack('<I', len(head) + 8) + head)
