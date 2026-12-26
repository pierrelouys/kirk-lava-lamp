#!/usr/bin/env python3
"""Cuts site/clip.swf into small movies, each downloaded while the one before plays.
split_clip.py [frames_per_chunk]   (default 10, one second)

clip_s.swf draws a loading screen, then loads s0.swf into _level1. Needs Pillow.
The chunks then take turns in _level1 and
_level2. A chunk waits, showing nothing, until the one before it starts it. Once
playing, it drops the previous chunk and loads the next one into that level. If the
next one has not arrived by the last picture, that picture stays up until it has.
JPEG and shape tags are copied byte for byte from clip.swf."""
import glob, io, os, struct, sys
from PIL import Image, ImageDraw, ImageFont
from clip import bits, rect as swf_rect, shape as picture_shape, width

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'site'))

def tags(data):
    pos = 8 + (5 + 4 * (data[8] >> 3) + 7) // 8 + 4        # header, frame rect, rate, count
    head = data[8:pos - 4]
    out = []
    while pos < len(data):
        h = struct.unpack_from('<H', data, pos)[0]
        code, n, start = h >> 6, h & 63, pos
        pos += 2
        if n == 63:
            n = struct.unpack_from('<I', data, pos)[0]
            pos += 4
        out.append((code, data[start:pos + n], data[pos:pos + n]))
        pos += n
    return head, out

def tag(code, body=b''):
    if len(body) < 63:
        return struct.pack('<H', code << 6 | len(body)) + body
    return struct.pack('<HI', code << 6 | 63, len(body)) + body

def movie(rect, count, body):
    data = rect + struct.pack('<HH', 10 << 8, count) + body + tag(0)
    return b'FWS\x06' + struct.pack('<I', len(data) + 8) + data

# ActionScript 1 bytecode
STOP, PLAY, PREV, NOT, STREQ, GETVAR, SETVAR = (bytes([c]) for c in (7, 6, 5, 0x12, 0x13, 0x1C, 0x1D))

def act(code, body):
    return struct.pack('<BH', code, len(body)) + body

def push(*values):
    return act(0x96, b''.join(b'\0' + v.encode() + b'\0' for v in values))

def get_url(url, level):
    """loadMovie(url, "_levelN"); an empty url unloads that level"""
    return act(0x83, url.encode() + b'\0_level%d\0' % level)

def do(*actions):
    return tag(12, b''.join(actions) + b'\0')

def start_next(level, number, otherwise=b''):
    """if chunk `number` has arrived in _levelN: play it and stop here"""
    ready = push('_level%d.me' % level) + GETVAR + push(str(number)) + STREQ
    then = act(0x8B, b'_level%d\0' % level) + PLAY + act(0x8B, b'\0') + STOP
    if otherwise:
        then += act(0x99, struct.pack('<h', len(otherwise)))
    return ready + NOT + act(0x9D, struct.pack('<h', len(then))) + then + otherwise

def hold(level, number):
    """two frames that go round until the chunk arrives"""
    return (do(start_next(level, number)) + tag(1) +
            do(start_next(level, number, PREV + PLAY)) + tag(1))

rect, all_tags = tags(open('clip.swf', 'rb').read())
frames, cur = [], []
for code, raw, body in all_tags:
    if code == 1:
        frames.append(cur)
        cur = []
    elif code not in (0, 9):
        cur.append((code, raw, body))

per = int(sys.argv[1]) if len(sys.argv) > 1 else 10
# an even number, so the two levels keep alternating, and all about the same size,
# so no chunk is too short to fetch the next one in
n = 2 * max(1, round(len(frames) / per / 2))
chunks = [frames[len(frames) * i // n:len(frames) * (i + 1) // n] for i in range(n)]
for old in glob.glob('s[0-9]*.swf'):
    os.remove(old)
for c, chunk in enumerate(chunks):
    level, other, following = 1 + c % 2, 2 - c % 2, (c + 1) % len(chunks)
    body = do(push('me', str(c)), SETVAR, STOP) + tag(1)    # wait to be started
    for i, frame in enumerate(chunk):
        for code, raw, data in frame:
            if code == 26 and i == 0:       # nothing to replace yet: plain place
                raw = tag(26, b'\x02' + data[1:])
            body += raw
        actions = []
        if i == 0:
            actions.append(get_url('', other))
        if i == 1:
            actions.append(get_url('s%d.swf' % following, other))
        if i == len(chunk) - 1:
            actions.append(start_next(other, following))
        if actions:
            body += do(*actions)
        body += tag(1)
    body += hold(other, following)
    open('s%d.swf' % c, 'wb').write(movie(rect, len(chunk) + 3, body))

# the loading screen: text and bar outline as one picture, a bar that fills as s0
# arrives, and a light that runs along under it to show the player is still going
BAR_X, BAR_Y, BAR_W, BAR_H = 120, 150, 240, 12

def box(ident, w, h, rgb):
    """a solid rectangle, w x h pixels, origin top left"""
    W, H = w * 20, h * 20
    m = width(W, H)
    edge = lambda vertical, d: [(1, 1), (1, 1), (m - 2, 4), (0, 1), (vertical, 1), (d, m)]
    path = [(0, 1), (0, 1), (0, 1), (1, 1), (0, 1), (1, 1), (1, 5), (0, 1), (0, 1), (1, 1)]
    path += edge(0, W) + edge(1, H) + edge(0, -W) + edge(1, -H) + [(0, 6)]
    return tag(2, struct.pack('<H', ident) + swf_rect(W, H) + bytes([1, 0, *rgb, 0, 0x10]) + bits(path))

def at(x, y):
    """a matrix that only moves, to x, y pixels"""
    n = width(x * 20, y * 20)
    return bits([(0, 1), (0, 1), (n, 5), (x * 20, n), (y * 20, n)])

def screen():
    pic = Image.new('RGB', (480, 272), (0, 0, 0))
    d = ImageDraw.Draw(pic)
    d.text((240, 120), 'Loading her...', font=ImageFont.load_default(size=28),
           fill=(255, 233, 201), anchor='mm')
    d.rectangle((BAR_X - 3, BAR_Y - 3, BAR_X + BAR_W + 2, BAR_Y + BAR_H + 2), outline=(47, 243, 224))
    j = io.BytesIO()
    pic.save(j, 'JPEG', quality=80, optimize=True)
    return j.getvalue()

first = len(chunks[0]) + 3                      # frames in s0.swf
loaded = push('_level1._framesloaded') + GETVAR
fill = (push('bar._xscale') + loaded + push(str(first)) + b'\x0d' +     # divide
        push('100') + b'\x0c' + SETVAR)                                 # multiply

def go(otherwise=b''):
    """start s0 once all of it is here, else run `otherwise`"""
    start = start_next(1, 0, otherwise)
    complete = loaded + push(str(first)) + b'\x49' + NOT                 # equals
    return complete + act(0x9D, struct.pack('<h', len(start) - len(otherwise))) + start

def light(step, move=True):
    return tag(26, struct.pack('<BH', 0x05 if move else 0x06, 3) +
               (b'' if move else struct.pack('<H', 5)) + at(BAR_X + step * 44, BAR_Y + 26))

body = tag(9, bytes(3))
body += tag(21, struct.pack('<H', 1) + screen()) + picture_shape(2, 1, 480, 272)
body += tag(26, struct.pack('<BHH', 0x02, 1, 2))
body += box(3, BAR_W, BAR_H, (255, 122, 24))
body += tag(39, struct.pack('<HH', 4, 1) + tag(26, struct.pack('<BHH', 0x02, 1, 3)) + tag(1) + tag(0))
# the bar: instance "bar", starting with no width
body += tag(26, struct.pack('<BHH', 0x26, 2, 4) +
            bits([(1, 1), (18, 5), (66, 18), (65536, 18), (0, 1), (13, 5), (BAR_X * 20, 13), (BAR_Y * 20, 13)]) +
            b'bar\0')
body += box(5, 20, 4, (47, 243, 224)) + light(0, False) + tag(1)     # shown before loading starts
body += light(1) + do(get_url('s0.swf', 1)) + tag(1)
for step in range(6):                           # frames 3 to 8, round and round
    again = act(0x81, struct.pack('<H', 2)) + PLAY if step == 5 else b''
    body += light(step) + do(fill, go(again)) + tag(1)
open('clip_s.swf', 'wb').write(movie(rect, 8, body))
print(len(chunks), 'chunks, largest', max(os.path.getsize('s%d.swf' % c) for c in range(len(chunks))), 'bytes')
