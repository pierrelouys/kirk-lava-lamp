/* Small streaming inflate (raw deflate), after the canonical method in Mark Adler's puff.
 * The includer provides: int next_byte(void) (-1 at end) and int flush(const u8 *, unsigned). */
#define WSIZE 32768
#define FAST 9
typedef unsigned char u8;
typedef unsigned short u16;

typedef struct { u16 count[16], sym[288], fast[1 << FAST]; } Huff;

static u8 win[WSIZE];
static unsigned wpos, total, limit, bitbuf;
static int nbits, bad;
static Huff lit, dist;

static void fill(void) {
    int c;
    while (nbits <= 24 && (c = next_byte()) >= 0) { bitbuf |= (unsigned)c << nbits; nbits += 8; }
}

static unsigned bits(int n) {
    unsigned v;
    if (nbits < n) fill();
    if (nbits < n) { bad = 1; return 0; }
    v = bitbuf & ((1u << n) - 1);
    bitbuf >>= n; nbits -= n;
    return v;
}

static int build(Huff *h, const u8 *len, int n) {
    u16 off[16];
    int i, l, code = 0, k = 0, left = 1;
    for (l = 0; l < 16; l++) h->count[l] = 0;
    for (i = 0; i < n; i++) h->count[len[i]]++;
    for (l = 1; l < 16; l++) if ((left = (left << 1) - h->count[l]) < 0) return 0;
    for (off[1] = 0, l = 1; l < 15; l++) off[l + 1] = off[l] + h->count[l];
    for (i = 0; i < n; i++) if (len[i]) h->sym[off[len[i]]++] = i;
    for (i = 0; i < 1 << FAST; i++) h->fast[i] = 0;
    for (l = 1; l <= FAST; l++, code <<= 1)
        for (i = 0; i < h->count[l]; i++, code++, k++) {
            int rev = 0, b;
            for (b = 0; b < l; b++) rev |= (code >> b & 1) << (l - 1 - b);
            for (; rev < 1 << FAST; rev += 1 << l) h->fast[rev] = l << FAST | h->sym[k];
        }
    return 1;
}

static int decode(const Huff *h) {
    int code = 0, first = 0, index = 0, l, e;
    if (nbits < 15) fill();
    e = h->fast[bitbuf & ((1 << FAST) - 1)];
    if (e && e >> FAST <= nbits) { bitbuf >>= e >> FAST; nbits -= e >> FAST; return e & 511; }
    for (l = 1; l < 16; l++) { /* long codes, one bit at a time */
        code |= bits(1);
        if (code - first < h->count[l]) return h->sym[index + code - first];
        index += h->count[l];
        first = (first + h->count[l]) << 1;
        code <<= 1;
    }
    bad = 1;
    return 0;
}

static void emit(u8 c) {
    if (total >= limit) { bad = 1; return; }
    win[wpos++] = c; total++;
    if (wpos == WSIZE) { if (!flush(win, wpos)) bad = 1; wpos = 0; }
}

static void codes(void) {
    static const u16 lbase[29] = {3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258};
    static const u8 lext[29] = {0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0};
    static const u16 dbase[30] = {1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577};
    while (!bad) {
        int s = decode(&lit), len;
        unsigned d;
        if (s < 256) { emit(s); continue; }
        if (s == 256) return;
        if ((s -= 257) >= 29) break;
        len = lbase[s] + bits(lext[s]);
        s = decode(&dist);
        if (s >= 30) break;
        d = dbase[s] + bits(s < 4 ? 0 : s / 2 - 1);
        if (d > total) break;
        while (len-- && !bad) emit(win[(wpos - d) & (WSIZE - 1)]);
    }
    bad = 1;
}

static void tables(int type) {
    static const u8 order[19] = {16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15};
    u8 len[320];
    int i, nl = 288, nd = 30, nc;
    if (type == 1) {
        for (i = 0; i < 288; i++) len[i] = i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8;
        for (; i < 318; i++) len[i] = 5;
    } else {
        nl = bits(5) + 257; nd = bits(5) + 1; nc = bits(4) + 4;
        if (nl > 286 || nd > 30) { bad = 1; return; }
        for (i = 0; i < 19; i++) len[order[i]] = i < nc ? bits(3) : 0;
        if (!build(&lit, len, 19)) { bad = 1; return; }
        for (i = 0; i < nl + nd && !bad;) {
            int s = decode(&lit), rep, v = 0;
            if (s < 16) { len[i++] = s; continue; }
            if (s == 16) { if (!i) { bad = 1; return; } v = len[i - 1]; rep = 3 + bits(2); }
            else rep = s == 17 ? 3 + bits(3) : 11 + bits(7);
            if (i + rep > nl + nd) { bad = 1; return; }
            while (rep--) len[i++] = v;
        }
    }
    if (bad || !build(&lit, len, nl) || !build(&dist, len + nl, nd)) bad = 1;
}

static int inflate_stream(unsigned size) {
    int last = 0;
    wpos = total = bitbuf = 0; nbits = bad = 0; limit = size;
    while (!last && !bad) {
        int type;
        last = bits(1); type = bits(2);
        if (type == 0) {
            unsigned n;
            bits(nbits & 7);
            n = bits(16);
            if ((n ^ bits(16)) != 0xffff) return 0;
            while (n-- && !bad) emit(bits(8));
        } else if (type < 3) {
            tables(type);
            if (!bad) codes();
        } else return 0;
    }
    if (!bad && wpos && !flush(win, wpos)) return 0;
    return !bad;
}
