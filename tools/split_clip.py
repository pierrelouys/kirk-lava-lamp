#!/usr/bin/env python3
"""Cuts site/clip.swf into small movies that are streamed one at a time.
split_clip.py [frames_per_chunk]   (default 10, one second)

clip_s.swf loads s0.swf into _level1. Each chunk stops on its last picture and loads
the next one into the same level, which unloads itself. The last one loads s0 again.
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
    return struct.pack('<H', code << 6 | len(body)) + body

def movie(rect, count, body):
    data = rect + struct.pack('<HH', 10 << 8, count) + body + tag(0)
    return b'FWS\x06' + struct.pack('<I', len(data) + 8) + data

def stop_and_load(url):
    """DoAction: stop(); loadMovie(url, "_level1")"""
    arg = url.encode() + b'\0_level1\0'
    return tag(12, b'\x07' + b'\x83' + struct.pack('<H', len(arg)) + arg + b'\0')

rect, all_tags = tags(open('clip.swf', 'rb').read())
frames, cur = [], []
for code, raw, body in all_tags:
    if code == 1:
        frames.append(cur)
        cur = []
    elif code not in (0, 9):
        cur.append((code, raw, body))

per = int(sys.argv[1]) if len(sys.argv) > 1 else 10
chunks = [frames[i:i + per] for i in range(0, len(frames), per)]
for old in glob.glob('s[0-9]*.swf'):
    os.remove(old)
for c, chunk in enumerate(chunks):
    body = b''
    for i, frame in enumerate(chunk):
        for code, raw, data in frame:
            if code == 26 and i == 0:       # nothing to replace yet: plain place
                raw = tag(26, b'\x02' + data[1:])
            body += raw
        if i == len(chunk) - 1:
            body += stop_and_load('s%d.swf' % ((c + 1) % len(chunks)))
        body += tag(1)
    open('s%d.swf' % c, 'wb').write(movie(rect, len(chunk), body))

open('clip_s.swf', 'wb').write(movie(rect, 1, tag(9, bytes(3)) + stop_and_load('s0.swf') + tag(1)))
print(len(chunks), 'chunks, largest', max(os.path.getsize('s%d.swf' % c) for c in range(len(chunks))), 'bytes')
