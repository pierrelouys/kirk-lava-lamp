#!/usr/bin/env python3
"""Cuts site/clip.swf into small movies, each downloaded while the one before plays.
split_clip.py [frames_per_chunk]   (default 10, one second)

clip_s.swf loads s0.swf into _level1. The chunks then take turns in _level1 and
_level2. A chunk waits, showing nothing, until the one before it starts it. Once
playing, it drops the previous chunk and loads the next one into that level. If the
next one has not arrived by the last picture, that picture stays up until it has.
JPEG and shape tags are copied byte for byte from clip.swf."""
import glob, os, struct, sys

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

body = tag(9, bytes(3)) + do(get_url('s0.swf', 1)) + tag(1) + hold(1, 0)
open('clip_s.swf', 'wb').write(movie(rect, 3, body))
print(len(chunks), 'chunks, largest', max(os.path.getsize('s%d.swf' % c) for c in range(len(chunks))), 'bytes')
