/* XPD extractor. Unpacks "data.zip" from its own folder to the root of the device it
 * runs from (ms0: or ef0:), then removes the zip, itself and the folder.
 * No C library, no zlib, no pthreads: it is built with -nostdlib to stay small. */
#include <pspkernel.h>
#include <pspdisplay.h>
#include "font.h"

PSP_MODULE_INFO("xpd_extract", 0, 1, 0);

/* Bounds of the export and import tables, which module info points at. The startup
 * files normally provide these; -nostartfiles leaves them to us. */
__asm__(
    ".pushsection .lib.ent.top, \"a\", @progbits\n"
    ".align 2\n .word 0\n .global __lib_ent_top\n__lib_ent_top:\n"
    ".section .lib.ent.btm, \"a\", @progbits\n"
    ".align 2\n .global __lib_ent_bottom\n__lib_ent_bottom:\n .word 0\n"
    ".section .lib.stub.top, \"a\", @progbits\n"
    ".align 2\n .word 0\n .global __lib_stub_top\n__lib_stub_top:\n"
    ".section .lib.stub.btm, \"a\", @progbits\n"
    ".align 2\n .global __lib_stub_bottom\n__lib_stub_bottom:\n .word 0\n"
    ".popsection\n");

#ifndef VRAM
#define VRAM ((unsigned *)0x44000000) /* uncached, so no cache write-back is needed */
#endif

static unsigned char in[32768], tail[65557];
static int zipfd, outfd;
static unsigned in_pos, in_len, zip_left, crc, written, crc_table[256];

/* 6x8 cells on a 480x272 screen: 80 columns */
static void text(int col, int row, const char *s, int width) {
    int i, x, y;
    for (i = 0; i < width && col + i < 80; i++) {
        int c = *s ? (unsigned char)*s++ : ' ';
        if (c < 32 || c > 126) c = '?';
        for (x = 0; x < 6; x++)
            for (y = 0; y < 8; y++)
                VRAM[(row * 8 + y) * 512 + (col + i) * 6 + x] =
                    x < 5 && (font[c - 32][x] >> y & 1) ? 0xffffffff : 0xff000000;
    }
}

static int length(const char *s) { int n = 0; while (s[n]) n++; return n; }
static const char *find(const char *s, char c) { for (; *s; s++) if (*s == c) return s; return 0; }
static int join(char *to, int cap, const char *a, const char *b) {
    int n = 0;
    while (*a && n < cap - 1) to[n++] = *a++;
    while (*b && n < cap - 1) to[n++] = *b++;
    to[n] = 0;
    return !*a && !*b;
}
static char *number(char *p, unsigned v) {
    char d[10];
    int n = 0;
    do d[n++] = '0' + v % 10; while (v /= 10);
    while (n) *p++ = d[--n];
    return p;
}

static unsigned le16(const unsigned char *p) { return p[0] | p[1] << 8; }
static unsigned le32(const unsigned char *p) { return le16(p) | le16(p + 2) << 16; }
static int get(unsigned at, void *p, int n) {
    return sceIoLseek32(zipfd, at, PSP_SEEK_SET) == (int)at && sceIoRead(zipfd, p, n) == n;
}

/* sequential reader over the current entry's data */
static int next_byte(void) {
    if (in_pos == in_len) {
        int n = zip_left < sizeof in ? zip_left : sizeof in;
        if (!n || sceIoRead(zipfd, in, n) != n) return -1;
        zip_left -= n; in_len = n; in_pos = 0;
    }
    return in[in_pos++];
}

static int flush(const unsigned char *p, unsigned n) {
    unsigned i;
    if (sceIoWrite(outfd, p, n) != (int)n) return 0;
    for (i = 0; i < n; i++) crc = crc_table[(crc ^ p[i]) & 255] ^ (crc >> 8);
    written += n;
    return 1;
}

#include "inflate.h"

static void parents(char *path) {
    char *p;
    int first = 1;
    for (p = path; *p; p++)
        if (*p == '/') {
            if (first) { first = 0; continue; } /* "ms0:/" */
            *p = 0; sceIoMkdir(path, 0777); *p = '/';
        }
}

/* one entry: stored (0) or deflated (8), checked against its size and CRC */
static int put(unsigned at, unsigned left, unsigned size, unsigned want, int method, const char *path) {
    int ok;
    if (method != 0 && method != 8) return 0;
    if (sceIoLseek32(zipfd, at, PSP_SEEK_SET) != (int)at) return 0;
    outfd = sceIoOpen(path, PSP_O_WRONLY | PSP_O_CREAT | PSP_O_TRUNC, 0777);
    if (outfd < 0) return 0;
    zip_left = left; in_pos = in_len = written = 0; crc = 0xffffffff;
    if (method == 8) ok = inflate_stream(size);
    else {
        ok = 1;
        while (ok && zip_left) {
            int n = zip_left < sizeof in ? zip_left : sizeof in;
            ok = sceIoRead(zipfd, in, n) == n && flush(in, n);
            zip_left -= n;
        }
    }
    if (sceIoClose(outfd) < 0) ok = 0;
    return ok && written == size && (crc ^ 0xffffffff) == want;
}

static int entries(const char *root) {
    unsigned char h[46], l[30];
    char name[256], path[272], line[32], *p;
    int size = sceIoLseek32(zipfd, 0, PSP_SEEK_END), n, i, count;
    unsigned at;
    n = size < (int)sizeof tail ? size : (int)sizeof tail;
    if (n < 22 || !get(size - n, tail, n)) return 0;
    for (i = n - 22; i >= 0 && le32(tail + i) != 0x06054b50; i--) ;
    if (i < 0) return 0;
    count = le16(tail + i + 10);
    at = le32(tail + i + 16);
    for (i = 0; i < count; i++) {
        unsigned len, local, j;
        if (!get(at, h, 46) || le32(h) != 0x02014b50) return 0;
        len = le16(h + 28);
        if (len == 0 || len >= sizeof name || sceIoRead(zipfd, name, len) != (int)len) return 0;
        name[len] = 0;
        at += 46 + len + le16(h + 30) + le16(h + 32);
        /* refuse anything that could leave the device root */
        if (name[0] == '/' || find(name, ':') || find(name, '\\')) return 0;
        for (j = 0; name[j]; j++) if (name[j] == '.' && name[j + 1] == '.') return 0;
        if (!join(path, sizeof path, root, name)) return 0;
        parents(path);
        if (name[len - 1] == '/') continue;
        p = number(line, i + 1); *p++ = '/'; p = number(p, count); *p = 0;
        text(0, 3, line, 11);
        text(12, 3, name, 68);
        local = le32(h + 42);
        if (!get(local, l, 30)) return 0;
        if (!put(local + 30 + le16(l + 26) + le16(l + 28), le32(h + 20), le32(h + 24),
                 le32(h + 16), le16(h + 10), path)) return 0;
    }
    return 1;
}

static int run(SceSize args, void *argp) {
    const char *self = args ? argp : "";
    char dir[256], zip[272], root[8];
    const char *colon;
    int i, k, slash;

    sceDisplaySetMode(0, 480, 272);
    for (i = 0; i < 512 * 272; i++) VRAM[i] = 0xff000000;
    sceDisplaySetFrameBuf(VRAM, 512, PSP_DISPLAY_PIXEL_FORMAT_8888, PSP_DISPLAY_SETBUF_NEXTFRAME);

    for (i = 0; i < 256; i++) {
        unsigned c = i;
        for (k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >> 1) : c >> 1;
        crc_table[i] = c;
    }

    join(dir, sizeof dir, self, "");
    for (slash = length(dir) - 1; slash >= 0 && dir[slash] != '/'; slash--) ;
    colon = find(dir, ':');
    if (slash >= 0 && colon && colon - dir < 6) {
        dir[slash] = 0;
        for (i = 0; i <= colon - dir; i++) root[i] = dir[i];
        root[i++] = '/'; root[i] = 0;
        join(zip, sizeof zip, dir, "/data.zip");
        text(0, 0, "Installing, do not turn off.", 80);
        zipfd = sceIoOpen(zip, PSP_O_RDONLY, 0);
        i = zipfd >= 0 && entries(root);
        if (zipfd >= 0) sceIoClose(zipfd);
        if (i) {
            sceIoRemove(zip);
            sceIoRemove(self);
            sceIoRmdir(dir);
            text(0, 5, "Done.", 80);
        } else {
            text(0, 5, "Failed. data.zip was kept: check free space and run again.", 80);
        }
    }
    sceKernelDelayThread(4000000);
    sceKernelExitGame();
    return 0;
}

/* entry point, exported by the PSPSDK's default PRX exports; argp is our own path */
int module_start(SceSize args, void *argp) {
    int id = sceKernelCreateThread("xpd_extract", run, 0x20, 0x4000, PSP_THREAD_ATTR_USER, 0);
    if (id >= 0) sceKernelStartThread(id, args, argp);
    return 0;
}
