/* XPD extractor. Unpacks "data.zip" from its own folder to the root of the device it
 * runs from (ms0: or ef0:), then removes the zip, itself and the folder. */
#include <pspkernel.h>
#include <pspdebug.h>
#include <string.h>
#include <stdio.h>
#include <zlib.h>

PSP_MODULE_INFO("xpd_extract", 0, 1, 0);
PSP_MAIN_THREAD_ATTR(PSP_THREAD_ATTR_USER);
PSP_HEAP_SIZE_KB(256);
#define say pspDebugScreenPrintf

static unsigned char in[32768], out[32768], tail[65557];

static unsigned le16(const unsigned char *p) { return p[0] | p[1] << 8; }
static unsigned le32(const unsigned char *p) { return le16(p) | le16(p + 2) << 16; }
static int get(int fd, unsigned at, void *p, int n) {
    return sceIoLseek32(fd, at, PSP_SEEK_SET) == (int)at && sceIoRead(fd, p, n) == n;
}

static void parents(char *path) {
    char *p = strchr(path, '/');
    while (p && (p = strchr(p + 1, '/'))) { *p = 0; sceIoMkdir(path, 0777); *p = '/'; }
}

/* one entry: stored (0) or deflated (8), checked against its CRC */
static int put(int zip, unsigned at, unsigned left, unsigned size, unsigned crc, int method, const char *path) {
    z_stream z;
    unsigned got = 0, sum = crc32(0, 0, 0);
    int ok = 1, r = Z_OK, fd;
    if (method != 0 && method != 8) return 0;
    memset(&z, 0, sizeof z);
    if (method == 8 && inflateInit2(&z, -MAX_WBITS) != Z_OK) return 0;
    fd = sceIoOpen(path, PSP_O_WRONLY | PSP_O_CREAT | PSP_O_TRUNC, 0777);
    ok = fd >= 0;
    while (ok && left && r != Z_STREAM_END) {
        int n = left < sizeof in ? left : sizeof in;
        if (!get(zip, at, in, n)) { ok = 0; break; }
        at += n; left -= n;
        z.next_in = in; z.avail_in = n;
        do {
            unsigned char *data = in;
            int m = n;
            if (method == 8) {
                z.next_out = out; z.avail_out = sizeof out;
                r = inflate(&z, Z_NO_FLUSH);
                if (r != Z_OK && r != Z_STREAM_END && r != Z_BUF_ERROR) { ok = 0; break; }
                data = out; m = sizeof out - z.avail_out;
            }
            if (m && sceIoWrite(fd, data, m) != m) { ok = 0; break; }
            sum = crc32(sum, data, m); got += m;
        } while (method == 8 && r != Z_STREAM_END && z.avail_out == 0);
    }
    if (method == 8) inflateEnd(&z);
    if (fd >= 0) sceIoClose(fd);
    return ok && got == size && sum == crc;
}

static int extract(const char *zipname, const char *root) {
    unsigned char h[46];
    char name[256], path[272];
    int fd = sceIoOpen(zipname, PSP_O_RDONLY, 0), size, n, i, count, ok = 0;
    unsigned at;
    if (fd < 0) return 0;
    size = sceIoLseek32(fd, 0, PSP_SEEK_END);
    n = size < (int)sizeof tail ? size : (int)sizeof tail;
    if (n < 22 || !get(fd, size - n, tail, n)) goto end;
    for (i = n - 22; i >= 0 && le32(tail + i) != 0x06054b50; i--) ;
    if (i < 0) goto end;
    count = le16(tail + i + 10);
    at = le32(tail + i + 16);
    for (i = 0; i < count; i++) {
        unsigned len, local;
        if (!get(fd, at, h, 46) || le32(h) != 0x02014b50) goto end;
        len = le16(h + 28);
        if (len == 0 || len >= sizeof name || sceIoRead(fd, name, len) != (int)len) goto end;
        name[len] = 0;
        at += 46 + len + le16(h + 30) + le16(h + 32);
        if (name[0] == '/' || strchr(name, ':') || strchr(name, '\\') || strstr(name, "..")) goto end;
        snprintf(path, sizeof path, "%s%s", root, name);
        parents(path);
        if (name[len - 1] == '/') continue;
        pspDebugScreenSetXY(0, 3);
        say("%d/%d  %-55.55s", i + 1, count, name);
        local = le32(h + 42);
        {
            unsigned char l[30];
            if (!get(fd, local, l, 30)) goto end;
            if (!put(fd, local + 30 + le16(l + 26) + le16(l + 28), le32(h + 20), le32(h + 24),
                     le32(h + 16), le16(h + 10), path)) goto end;
        }
    }
    ok = 1;
end:
    sceIoClose(fd);
    return ok;
}

int main(int argc, char **argv) {
    char dir[256], zip[272], root[8];
    char *slash, *colon;
    pspDebugScreenInit();
    snprintf(dir, sizeof dir, "%s", argc ? argv[0] : "");
    slash = strrchr(dir, '/');
    colon = strchr(dir, ':');
    if (slash && colon && colon - dir < 6) {
        *slash = 0;
        snprintf(root, sizeof root, "%.*s/", (int)(colon - dir + 1), dir);
        snprintf(zip, sizeof zip, "%s/data.zip", dir);
        say("Installing, do not turn off.\n");
        if (extract(zip, root)) {
            sceIoRemove(zip);
            sceIoRemove(argv[0]);
            sceIoRmdir(dir);
            say("\n\nDone.");
        } else {
            say("\n\nFailed. data.zip was kept: check free space and run again.");
        }
    }
    sceKernelDelayThread(4000000);
    sceKernelExitGame();
    return 0;
}
