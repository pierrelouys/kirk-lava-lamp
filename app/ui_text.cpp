#include "ui_text.h"
#include "psp-log.h"
#include <pspkernel.h>
#include <pspsdk.h>
#include <pspgu.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <malloc.h>

#if defined(__has_include)
#  if __has_include(<pspfont.h>) && !defined(KIRK_LAVA_M3D_FONT)
#    include <pspfont.h>
#    define HAVE_SCEFONT 1
#  endif
#endif
#ifndef HAVE_SCEFONT
#  define HAVE_SCEFONT 0
#endif

static M3D_Texture *g_f0, *g_f1;
static bool g_sce = false;

#if !HAVE_SCEFONT
void uiTextInit(M3D_Texture *f0, M3D_Texture *f1, bool) { g_f0 = f0; g_f1 = f1; g_sce = false;
  pspLogWrite("TEXT: built without sceFont (pspfont.h not found) -> M3D bitmap font"); }
const char *uiTextBackend(void) { return "M3D bitmap font"; }
void uiTextShutdown(void) {}
#else

#include <psputils.h>

#define ATLAS_W 512
#define ATLAS_H 256
#define FIRST_CH 32
#define LAST_CH 126
#define NCH (LAST_CH - FIRST_CH + 1)
#define MAX_SPRITES 1400

struct Glyph { short x, y, w, h; short offX, offY; float adv; bool ok; };
struct SizeSet { Glyph g[NCH]; int capH; int lineH; float monoAdv; };

static void *g_lib = NULL, *g_font = NULL;
static SizeSet g_set[2];
static unsigned int *g_atlas = NULL;          /* ARGB8888 (ABGR in GU terms), white + alpha */
static int g_packX = 1, g_packY = 1, g_rowH = 0;

struct Vtx { float u, v; unsigned int color; float x, y, z; };
static Vtx *g_vtx = NULL; static int g_nv = 0;

/* ---- sceFont plumbing: the library reads the system PGF files through these callbacks ---- */
static void *fAlloc(void *, unsigned int size) { return memalign(64, size); }
static void  fFree(void *, void *p) { free(p); }
static void *fOpen(void *, char *path, int *err) {
  SceUID fd = sceIoOpen(path, PSP_O_RDONLY, 0);
  if (err) *err = fd < 0 ? fd : 0;
  return fd < 0 ? NULL : (void *)(intptr_t)fd;
}
static int fClose(void *, void *fh) { sceIoClose((SceUID)(intptr_t)fh); return 0; }
static unsigned int fRead(void *, void *fh, void *out, unsigned int size, unsigned int num, int *err) {
  int r = sceIoRead((SceUID)(intptr_t)fh, out, size * num);
  if (err) *err = r < 0 ? r : 0;
  return r < 0 ? 0 : (size ? (unsigned)r / size : 0);
}
static int fSeek(void *, void *fh, unsigned int off) { return sceIoLseek32((SceUID)(intptr_t)fh, off, PSP_SEEK_SET) < 0 ? -1 : 0; }

/* ---- glyph rasterisation ---- */
static const int SCR = 96;                    /* scratch bitmap is SCR x SCR, 8 bit */
static unsigned char *g_scratch = NULL;
static int g_unit64 = 1;                      /* 1: position args are 26.6 fixed point, 0: plain pixels */
static bool g_topLeft = false;                /* position = bitmap top-left (true) or glyph origin (false) */
static const int PADX = 16, PADY = 56;

static bool renderGlyph(unsigned short code, int *bx0, int *by0, int *bx1, int *by1) {
  memset(g_scratch, 0, SCR * SCR);
  SceFontImageBuffer buf; memset(&buf, 0, sizeof(buf));
  buf.pixelFormat = SCE_FONT_PIXEL_FORMAT_8;
  buf.x = g_unit64 ? (PADX << 6) : PADX;
  buf.y = g_unit64 ? (PADY << 6) : PADY;
  buf.size.width = SCR; buf.size.height = SCR;
  buf.bytesPerLine = SCR;
  buf.data = g_scratch;
  int rc = sceFontGetCharGlyphImage(g_font, code, &buf);
  if (rc < 0) return false;
  int x0 = SCR, y0 = SCR, x1 = -1, y1 = -1;
  for (int y = 0; y < SCR; ++y) for (int x = 0; x < SCR; ++x)
    if (g_scratch[y * SCR + x] > 8) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  *bx0 = x0; *by0 = y0; *bx1 = x1; *by1 = y1;
  return x1 >= 0;
}

static bool measureCap(int *capOut) {
  SceFontCharacterInfo ci; memset(&ci, 0, sizeof(ci));
  if (sceFontGetCharInfo(g_font, 'H', &ci) < 0) return false;
  *capOut = (int)ci.height;
  return ci.height > 0;
}

static bool calibratePlacement() {
  /* try 26.6 first, then plain pixels; pick the one that puts 'H' near (PADX,PADY) */
  for (int u = 1; u >= 0; --u) {
    g_unit64 = u;
    int x0, y0, x1, y1;
    if (!renderGlyph('H', &x0, &y0, &x1, &y1)) continue;
    if (x0 < PADX - 14 || x0 > PADX + 14) continue;
    SceFontCharacterInfo ci; memset(&ci, 0, sizeof(ci)); sceFontGetCharInfo(g_font, 'H', &ci);
    /* origin semantics: ink top is well above PADY; top-left semantics: ink top ~ PADY */
    g_topLeft = (y0 >= PADY - 1 && y0 <= PADY + 2);
    pspLogWrite("TEXT: sceFont calibrated: unit64=%d topLeft=%d  H ink=(%d,%d)-(%d,%d) bitmap=%ux%u left=%d top=%d",
                g_unit64, g_topLeft ? 1 : 0, x0, y0, x1, y1, ci.width, ci.height, ci.x, ci.y);
    return true;
  }
  return false;
}

static bool rasterSet(int which, int targetCap) {
  /* tune the resolution until the capital 'H' bitmap is targetCap pixels tall */
  float res = 128.0f; int cap = 0;
  for (int i = 0; i < 4; ++i) {
    sceFontSetResolution(g_lib, res, res);
    if (!measureCap(&cap)) return false;
    if (cap == targetCap) break;
    res *= (float)targetCap / (float)cap;
  }
  SizeSet &S = g_set[which]; memset(&S, 0, sizeof(S));
  S.capH = cap;
  if (!calibratePlacement()) return false;
  int maxBottom = 0;
  for (int c = FIRST_CH; c <= LAST_CH; ++c) {
    Glyph &G = S.g[c - FIRST_CH]; memset(&G, 0, sizeof(G));
    SceFontCharacterInfo ci; memset(&ci, 0, sizeof(ci));
    if (sceFontGetCharInfo(g_font, (unsigned short)c, &ci) < 0) continue;
    G.adv = (float)ci.data.hShift / 64.0f;
    if (G.adv < 1.0f) G.adv = (float)ci.data.width / 64.0f + 1.0f;
    int x0, y0, x1, y1;
    if (!renderGlyph((unsigned short)c, &x0, &y0, &x1, &y1)) { G.ok = false; continue; }  /* blank glyph (space) */
    int w = x1 - x0 + 1, h = y1 - y0 + 1;
    if (g_packX + w + 1 > ATLAS_W) { g_packX = 1; g_packY += g_rowH + 1; g_rowH = 0; }
    if (g_packY + h + 1 > ATLAS_H) { pspLogWrite("TEXT: atlas full"); return false; }
    for (int y = 0; y < h; ++y) for (int x = 0; x < w; ++x) {
      unsigned a = g_scratch[(y0 + y) * SCR + (x0 + x)];
      g_atlas[(g_packY + y) * ATLAS_W + (g_packX + x)] = (a << 24) | 0x00FFFFFF;
    }
    /* offsets of the ink relative to pen origin (x) and baseline (y) */
    int originX = g_topLeft ? PADX - ci.x : PADX;
    int baseY   = g_topLeft ? PADY + ci.y : PADY;
    G.x = (short)g_packX; G.y = (short)g_packY; G.w = (short)w; G.h = (short)h;
    G.offX = (short)(x0 - originX); G.offY = (short)(y0 - baseY); G.ok = true;
    if (-G.offY + 0 > 0 && h + G.offY > maxBottom) maxBottom = h + G.offY;
    g_packX += w + 1; if (h > g_rowH) g_rowH = h;
  }
  S.lineH = S.capH + (maxBottom > 0 ? maxBottom : 2) + 3;
  S.monoAdv = S.g['0' - FIRST_CH].adv;
  for (int c = '0'; c <= '9'; ++c) if (S.g[c - FIRST_CH].adv > S.monoAdv) S.monoAdv = S.g[c - FIRST_CH].adv;
  for (int c = 'A'; c <= 'F'; ++c) if (S.g[c - FIRST_CH].adv > S.monoAdv) S.monoAdv = S.g[c - FIRST_CH].adv;
  pspLogWrite("TEXT: size %d: res=%.1f capH=%d lineH=%d monoAdv=%.1f", which, res, S.capH, S.lineH, S.monoAdv);
  return true;
}

void uiTextInit(M3D_Texture *f0, M3D_Texture *f1, bool allowSce) {
  g_f0 = f0; g_f1 = f1; g_sce = false;
  if (!allowSce) { pspLogWrite("TEXT: sceFont disabled by probe.txt -> M3D bitmap font"); return; }
  SceFontLibData d; memset(&d, 0, sizeof(d));
  d.maxFonts = 2; d.alloc = fAlloc; d.free = fFree; d.open = fOpen; d.close = fClose; d.read = fRead; d.seek = fSeek;
  /* Some firmwares need libfont.prx loaded explicitly; harmless if it already is. */
  pspSdkLoadStartModule("flash0:/kd/libfont.prx", PSP_MEMORY_PARTITION_USER);
  int err = 0;
  g_lib = sceFontNewLib(&d, &err);
  pspLogWrite("TEXT: sceFontNewLib -> %p err=0x%08X", g_lib, (unsigned)err);
  if (!g_lib || err < 0) return;
  SceFontStyle style; memset(&style, 0, sizeof(style));
  style.family = SCE_FONT_FAMILY_SANS_SERIF; style.style = SCE_FONT_STYLE_REGULAR; style.language = SCE_FONT_LANGUAGE_DEFAULT;
  int idx = sceFontFindOptimumFont(g_lib, &style, &err);
  if (idx < 0 || err < 0) idx = 0;
  g_font = sceFontOpen(g_lib, idx, 0, &err);
  pspLogWrite("TEXT: sceFontOpen(index %d) -> %p err=0x%08X", idx, g_font, (unsigned)err);
  if (!g_font || err < 0) return;

  g_atlas = (unsigned int *)memalign(64, ATLAS_W * ATLAS_H * 4);
  g_scratch = (unsigned char *)memalign(64, SCR * SCR);
  g_vtx = (Vtx *)memalign(64, sizeof(Vtx) * MAX_SPRITES * 2);
  if (!g_atlas || !g_scratch || !g_vtx) { pspLogWrite("TEXT: out of memory"); return; }
  memset(g_atlas, 0, ATLAS_W * ATLAS_H * 4);
  g_packX = 1; g_packY = 1; g_rowH = 0;
  if (!rasterSet(UI_SMALL, 7) || !rasterSet(UI_BIG, 12)) { pspLogWrite("TEXT: rasterisation failed -> fallback"); return; }
  sceKernelDcacheWritebackRange(g_atlas, ATLAS_W * ATLAS_H * 4);
  g_sce = true;
  pspLogWrite("TEXT: sceFont backend ready (atlas %dx%d)", ATLAS_W, ATLAS_H);
}

const char *uiTextBackend(void) { return g_sce ? "sceFont" : "M3D bitmap font"; }

static void emit(const Glyph &G, float px, float py, unsigned col) {
  if (g_nv + 2 > MAX_SPRITES * 2 || !G.ok) return;
  float x0 = px + G.offX, y0 = py + G.offY, x1 = x0 + G.w, y1 = y0 + G.h;
  Vtx *v = &g_vtx[g_nv]; g_nv += 2;
  v[0].u = (float)G.x / ATLAS_W;           v[0].v = (float)G.y / ATLAS_H;           v[0].color = col; v[0].x = x0; v[0].y = y0; v[0].z = 0;
  v[1].u = (float)(G.x + G.w) / ATLAS_W;   v[1].v = (float)(G.y + G.h) / ATLAS_H;   v[1].color = col; v[1].x = x1; v[1].y = y1; v[1].z = 0;
}

static void layout(int x, int y, int size, u32 col, const char *s, bool mono, int every, int gap) {
  SizeSet &S = g_set[size];
  float pen = (float)x, base = (float)(y + S.capH);
  u32 shadow = (col & 0xFF000000u) ? (((col >> 24) * 170 / 255) << 24) : 0;     /* black, 2/3 alpha */
  int n = 0;
  for (const char *p = s; *p; ++p, ++n) {
    unsigned c = (unsigned char)*p; if (c < FIRST_CH || c > LAST_CH) c = '?';
    const Glyph &G = S.g[c - FIRST_CH];
    emit(G, pen + 1, base + 1, shadow);
    emit(G, pen, base, col);
    pen += mono ? (S.monoAdv + 1.0f) : G.adv;
    if (mono && every > 0 && ((n + 1) % every) == 0) pen += (float)gap;
  }
}

int uiTextWidth(int size, const char *s) {
  if (!g_sce) return (int)strlen(s) * (size == UI_BIG ? 16 : 8);
  float w = 0; for (const char *p = s; *p; ++p) { unsigned c = (unsigned char)*p; if (c < FIRST_CH || c > LAST_CH) c = '?'; w += g_set[size].g[c - FIRST_CH].adv; }
  return (int)w;
}
int uiLineHeight(int size) { return g_sce ? g_set[size].lineH : (size == UI_BIG ? 16 : 8); }

void uiText(int x, int y, int size, u32 color, const char *s) {
  if (!g_sce) { char b[256]; strncpy(b, s, 255); b[255] = 0; M3D_Print(size == UI_BIG ? g_f1 : g_f0, x, y, color, 0, 0, 0, b); return; }
  layout(x, y, size, (unsigned)color, s, false, 0, 0);
}
void uiTextMono(int x, int y, int size, u32 color, const char *s, int every, int gap) {
  if (!g_sce) { char b[256]; strncpy(b, s, 255); b[255] = 0; M3D_Print(size == UI_BIG ? g_f1 : g_f0, x, y, color, 0, 0, 0, b); return; }
  layout(x, y, size, (unsigned)color, s, true, every, gap);
}

void uiTextEnd(void) {
  if (!g_sce || g_nv == 0) { g_nv = 0; return; }
  sceKernelDcacheWritebackRange(g_vtx, sizeof(Vtx) * g_nv);
  sceGuDisable(GU_DEPTH_TEST); sceGuDisable(GU_LIGHTING); sceGuDisable(GU_CULL_FACE);
  sceGuEnable(GU_TEXTURE_2D); sceGuEnable(GU_BLEND);
  sceGuBlendFunc(GU_ADD, GU_SRC_ALPHA, GU_ONE_MINUS_SRC_ALPHA, 0, 0);
  sceGuTexMode(GU_PSM_8888, 0, 0, 0);
  sceGuTexImage(0, ATLAS_W, ATLAS_H, ATLAS_W, g_atlas);
  sceGuTexFunc(GU_TFX_MODULATE, GU_TCC_RGBA);
  sceGuTexFilter(GU_LINEAR, GU_LINEAR);
  sceGuTexWrap(GU_CLAMP, GU_CLAMP);
  sceGuTexScale(1.0f, 1.0f); sceGuTexOffset(0.0f, 0.0f);
  sceGuDrawArray(GU_SPRITES, GU_TEXTURE_32BITF | GU_COLOR_8888 | GU_VERTEX_32BITF | GU_TRANSFORM_2D, g_nv, 0, g_vtx);
  sceGuDisable(GU_TEXTURE_2D);
  g_nv = 0;
}

void uiTextShutdown(void) {
  if (g_font) { sceFontClose(g_font); g_font = NULL; }
  if (g_lib) { sceFontDoneLib(g_lib); g_lib = NULL; }
}
#endif /* HAVE_SCEFONT */

#if !HAVE_SCEFONT
void uiText(int x, int y, int size, u32 color, const char *s) {
  char b[256]; strncpy(b, s, 255); b[255] = 0; M3D_Print(size == UI_BIG ? g_f1 : g_f0, x, y, color, 0, 0, 0, b);
}
void uiTextMono(int x, int y, int size, u32 color, const char *s, int, int) { uiText(x, y, size, color, s); }
int uiTextWidth(int size, const char *s) { return (int)strlen(s) * (size == UI_BIG ? 16 : 8); }
int uiLineHeight(int size) { return size == UI_BIG ? 16 : 8; }
void uiTextEnd(void) {}
#endif
