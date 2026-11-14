/*
 * On-screen text.
 *
 * Primary backend: the PSP system font through sceFont (pspfont.h).  Glyphs are
 * rasterised once into an 8-bit-alpha atlas (two sizes) and every string of a frame
 * is drawn as one batch of GU sprites.  If sceFont is unavailable (header/library
 * missing at build time, or initialisation fails at run time) the code falls back to
 * M3D's bitmap fonts automatically; uiTextBackend() tells which one is active.
 *
 * Usage per frame, inside M3D_2DMode(1):  uiText(...)... then uiTextEnd() before M3D_2DMode(0).
 */
#pragma once
#include "m3d_include.h"

enum { UI_SMALL = 0, UI_BIG = 1 };

/* Call once after M3D_Init().  f0/f1 are M3D's fonts, used only by the fallback. */
void uiTextInit(M3D_Texture *f0, M3D_Texture *f1, bool allowSce = true);
const char *uiTextBackend(void);          /* "sceFont" or "M3D bitmap font" */

/* y = top of the capital letters. Colour is M3D RGBA(). */
void uiText(int x, int y, int size, u32 color, const char *s);
/* Fixed-pitch (for hex dumps); adds `gap` extra pixels after every `every` characters. */
void uiTextMono(int x, int y, int size, u32 color, const char *s, int every, int gap);
int  uiTextWidth(int size, const char *s);
int  uiLineHeight(int size);
void uiTextEnd(void);                     /* flush the batch */
void uiTextShutdown(void);
