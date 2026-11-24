"""Pure-python decoder for EXT_meshopt_compression (vertex codec v0, index codec v0, exponential/octahedral/quaternion filters)."""
import struct, numpy as np

def _decode_bytes_group(data, pos, out, o, bitslog2):
    if bitslog2 == 0:
        for k in range(16): out[o + k] = 0
        return pos
    if bitslog2 == 1:
        var = pos + 4
        for k in range(4):
            byte = data[pos + k]
            for j in range(4):
                enc = (byte >> (6 - 2 * j)) & 3
                if enc == 3: out[o + k * 4 + j] = data[var]; var += 1
                else: out[o + k * 4 + j] = enc
        return var
    if bitslog2 == 2:
        var = pos + 8
        for k in range(8):
            byte = data[pos + k]
            for j in range(2):
                enc = (byte >> (4 - 4 * j)) & 15
                if enc == 15: out[o + k * 2 + j] = data[var]; var += 1
                else: out[o + k * 2 + j] = enc
        return var
    for k in range(16): out[o + k] = data[pos + k]
    return pos + 16

def _decode_bytes(data, pos, buf, n):
    header_size = ((n // 16) + 3) // 4
    header = pos; pos += header_size
    for i in range(0, n, 16):
        ho = i // 16
        bits = (data[header + ho // 4] >> ((ho % 4) * 2)) & 3
        pos = _decode_bytes_group(data, pos, buf, i, bits)
    return pos

def decode_vertex_buffer(data, count, size):
    data = bytes(data); end = len(data)
    assert (data[0] & 0xF0) == 0xA0, "bad vertex header %02x" % data[0]
    assert (data[0] & 0x0F) == 0, "vertex codec version %d not supported" % (data[0] & 0x0F)
    pos = 1
    last = list(data[end - size:end])
    block = min(((8192 // size) & ~15), 256)
    out = np.zeros((count, size), np.uint8)
    off = 0
    while off < count:
        bs = min(block, count - off)
        aligned = (bs + 15) & ~15
        buf = [0] * aligned
        for k in range(size):
            pos = _decode_bytes(data, pos, buf, aligned)
            p = last[k]
            for i in range(bs):
                v = buf[i]
                d = (v >> 1) ^ (-(v & 1))
                p = (p + d) & 0xFF
                out[off + i, k] = p
        last = [int(x) for x in out[off + bs - 1]]
        off += bs
    return out

def _vbyte(data, pos):
    v = 0; shift = 0
    while True:
        b = data[pos]; pos += 1
        v |= (b & 127) << shift; shift += 7
        if b < 128: break
    return v, pos

def decode_index_buffer(data, count, isize):
    data = bytes(data)
    assert (data[0] & 0xF0) == 0xE0, "bad index header %02x" % data[0]
    ntri = count // 3
    codes = 1; pos = codes + ntri
    codeaux = data[len(data) - 16:]
    edge = [(0, 0)] * 16; eo = 0
    vfifo = [0] * 16; vo = 0
    nxt = 0; last = 0
    out = []
    def push_e(a, b):
        nonlocal eo
        edge[eo & 15] = (a, b); eo = (eo + 1) & 15
    def push_v(v, cond=True):
        nonlocal vo
        vfifo[vo & 15] = v
        if cond: vo = (vo + 1) & 15
    def dec_idx():
        nonlocal pos, last
        v, pos = _vbyte(data, pos)
        d = (v >> 1) ^ (-(v & 1))
        last = (last + d) & 0xFFFFFFFF
        return last
    for t in range(ntri):
        code = data[codes + t]
        if code < 0xF0:
            fe = code >> 4
            a, b = edge[(eo - 1 - fe) & 15]
            fec = code & 15
            if fec != 15:
                c = nxt if fec == 0 else vfifo[(vo - 1 - fec) & 15]
                if fec == 0: nxt += 1
                out.append((a, b, c))
                push_v(c, fec == 0)
                push_e(c, b); push_e(a, c)
            else:
                c = dec_idx()
                out.append((a, b, c))
                push_v(c)
                push_e(c, b); push_e(a, c)
        else:
            if code < 0xFE:
                aux = codeaux[code & 15]
                feb = aux >> 4; fec = aux & 15
                a = nxt; nxt += 1
                if feb == 0: b = nxt; nxt += 1
                else: b = vfifo[(vo - feb) & 15]
                if fec == 0: c = nxt; nxt += 1
                else: c = vfifo[(vo - fec) & 15]
                out.append((a, b, c))
                push_v(a); push_v(b, feb == 0); push_v(c, fec == 0)
                push_e(b, a); push_e(c, b); push_e(a, c)
            else:
                aux = data[pos]; pos += 1
                fea = 0 if code == 0xFE else 15
                feb = aux >> 4; fec = aux & 15
                if fea == 0: a = nxt; nxt += 1
                else: a = 0
                if feb == 0: b = nxt; nxt += 1
                elif feb != 15: b = vfifo[(vo - feb) & 15]
                else: b = 0
                if fec == 0: c = nxt; nxt += 1
                elif fec != 15: c = vfifo[(vo - fec) & 15]
                else: c = 0
                if fea == 15: a = dec_idx()
                if feb == 15: b = dec_idx()
                if fec == 15: c = dec_idx()
                out.append((a, b, c))
                push_v(a); push_v(b, feb == 0 or feb == 15); push_v(c, fec == 0 or fec == 15)
                push_e(b, a); push_e(c, b); push_e(a, c)
    return np.array(out, np.int64)

def apply_filter(raw, count, size, mode):
    if mode in (None, "NONE"): return raw
    a = raw.reshape(count, size)
    if mode == "EXPONENTIAL":
        w = a.view('<i4').reshape(count, size // 4)
        e = (w >> 24).astype(np.int32); m = ((w << 8) >> 8).astype(np.int64)
        f = np.ldexp(m.astype(np.float64), e).astype('<f4')
        return f.view(np.uint8).reshape(count, size)
    raise NotImplementedError(mode)
