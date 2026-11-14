#include "scene.h"
#include "assets_manifest.h"
#include "config.h"
#include "psp-log.h"
#include "diag.h"
#include "assets_bounds.h"
#include <math.h>
#include <pspkernel.h>
#include <pspgu.h>
#include <stdio.h>
#include <string.h>

enum TexId {
  T_FLOOR, T_WALNUT, T_TEAK, T_TRIM, T_CEILING, T_RUG, T_COUCH, T_PILLOWS, T_BRASS, T_CHROME,
  T_TVPLASTIC, T_GRILLE, T_TVSCREEN, T_TVOFF, T_ART, T_BOOKS, T_CURTAIN, T_WINDOW, T_LEAF,
  T_TERRACOTTA, T_CERAMIC, T_SHADE, T_PENDANT, T_SHEET,
  T_GLASS, T_LIQUID, T_HALO, T_GLOW_WARM, T_GLOW_COOL, T_BULB, T_WAX0, T_WAX1, T_WAX2,
  T_COUNT
};
struct TexDef { const char *file; u32 psm; };
static const TexDef kTex[T_COUNT] = {
  {"floor", COLOR_5650}, {"walnut", COLOR_5650}, {"teak", COLOR_5650}, {"trim", COLOR_5650},
  {"ceiling", COLOR_5650}, {"rug", COLOR_5650}, {"couch", COLOR_5650}, {"pillows", COLOR_5650},
  {"brass", COLOR_5650}, {"chrome", COLOR_5650}, {"tvplastic", COLOR_5650}, {"grille", COLOR_5650},
  {"tvscreen", COLOR_5650}, {"tvoff", COLOR_5650}, {"art", COLOR_5650}, {"books", COLOR_5650},
  {"curtain", COLOR_5650}, {"window", COLOR_5650}, {"leaf", COLOR_5650}, {"terracotta", COLOR_5650},
  {"ceramic", COLOR_5650}, {"shade", COLOR_5650}, {"pendant", COLOR_5650}, {"sheet", COLOR_5650},
  {"glass", COLOR_4444}, {"liquid", COLOR_4444}, {"halo", COLOR_4444}, {"glow_warm", COLOR_4444},
  {"glow_cool", COLOR_4444}, {"bulb", COLOR_4444}, {"wax0", COLOR_4444}, {"wax1", COLOR_4444}, {"wax2", COLOR_4444}
};
static M3D_Texture *g_tex[T_COUNT];

enum ModelId {
  M_FLOOR, M_WALL_BACK, M_WALL_LEFT, M_WALL_RIGHT, M_WALL_FRONT, M_CEILING, M_TRIM,
  M_PENDANT_FIX, M_PENDANT_GLOBE, M_CREDENZA, M_CREDENZA_PULLS, M_LAMP_BASE, M_LAMP_CAP,
  M_LAMP_GLASS, M_LAMP_LIQUID, M_LAMP_HALO, M_LAMP_BULB, M_LAMP_POOL, M_LAMP_WALLGLOW,
  M_COUCH, M_COUCH_LEGS, M_PILLOWS, M_COFFEE_TABLE, M_COFFEE_MISC, M_COFFEE_CERAMIC, M_RUG,
  M_TV_CABINET, M_TV_BEZEL, M_TV_SCREEN, M_TV_SCREEN_OFF, M_TV_GRILLE, M_TV_KNOBS, M_TV_ANTENNA, M_TV_GLOW,
  M_FL_STAND, M_FL_SHADE, M_BOOKSHELF, M_BOOKS, M_ART, M_ART_FRAMES,
  M_WINDOW_GLASS, M_WINDOW_FRAME, M_CURTAINS, M_PLANT_POT, M_PLANT_LEAVES, M_BLOB, M_DOME,
  M_COUNT
};
struct ModelDef { const char *file; TexId tex; };
static const ModelDef kModel[M_COUNT] = {
  {"floor", T_FLOOR}, {"wall_back", T_WALNUT}, {"wall_left", T_WALNUT}, {"wall_right", T_WALNUT},
  {"wall_front", T_WALNUT}, {"ceiling", T_CEILING}, {"trim", T_TRIM},
  {"pendant_fixture", T_BRASS}, {"pendant_globe", T_PENDANT}, {"credenza", T_TEAK}, {"credenza_pulls", T_BRASS},
  {"lamp_base", T_BRASS}, {"lamp_cap", T_BRASS}, {"lamp_glass", T_GLASS}, {"lamp_liquid", T_LIQUID},
  {"lamp_halo", T_HALO}, {"lamp_bulb", T_BULB}, {"lamp_pool", T_GLOW_WARM}, {"lamp_wallglow", T_GLOW_WARM},
  {"couch", T_COUCH}, {"couch_legs", T_TEAK}, {"pillows", T_PILLOWS}, {"coffee_table", T_TEAK},
  {"coffee_misc", T_BOOKS}, {"coffee_ceramic", T_CERAMIC}, {"rug", T_RUG},
  {"tv_cabinet", T_TEAK}, {"tv_bezel", T_TVPLASTIC}, {"tv_screen", T_TVSCREEN}, {"tv_screen", T_TVOFF},
  {"tv_grille", T_GRILLE}, {"tv_knobs", T_CHROME}, {"tv_antenna", T_CHROME}, {"tv_glow", T_GLOW_COOL},
  {"floorlamp_stand", T_TRIM}, {"floorlamp_shade", T_SHADE}, {"bookshelf", T_TEAK}, {"books", T_BOOKS},
  {"art", T_ART}, {"art_frames", T_ART}, {"window_glass", T_WINDOW}, {"window_frame", T_SHEET},
  {"curtains", T_CURTAIN}, {"plant_pot", T_TERRACOTTA}, {"plant_leaves", T_LEAF}, {"blob", T_WAX0}, {"blob_dome", T_WAX0}
};
static M3D_Model *g_m[M_COUNT];

static float g_bmin[M_COUNT][3], g_bmax[M_COUNT][3];
static int   g_tris[M_COUNT];
static int   g_stDrawn, g_stCulled, g_stTris, g_stLights;

static void lookupBounds(int i, const char *name) {
  for (unsigned k = 0; k < sizeof(kBounds) / sizeof(kBounds[0]); ++k)
    if (!strcmp(kBounds[k].name, name)) {
      for (int a = 0; a < 3; ++a) { g_bmin[i][a] = kBounds[k].mn[a]; g_bmax[i][a] = kBounds[k].mx[a]; }
      g_tris[i] = kBounds[k].tris; return;
    }
  for (int a = 0; a < 3; ++a) { g_bmin[i][a] = -1e4f; g_bmax[i][a] = 1e4f; }   /* unknown: never cull */
  g_tris[i] = 0;
}

static bool fileExists(const char *p) {
  SceUID fd = sceIoOpen(p, PSP_O_RDONLY, 0);
  if (fd < 0) return false;
  sceIoClose(fd); return true;
}

int Scene::statDrawn() const { return g_stDrawn; }
int Scene::statCulled() const { return g_stCulled; }
int Scene::statTris() const { return g_stTris; }
int Scene::statLights() const { return g_stLights; }
int Scene::totalAssets() const { return T_COUNT + M_COUNT; }
M3D_Texture *Scene::waxTexture(int i) const { return g_tex[T_WAX0 + i]; }
M3D_Model *Scene::sphere() const { return g_m[M_BLOB]; }
M3D_Model *Scene::dome() const { return g_m[M_DOME]; }

bool Scene::load(void (*progress)(const char *, int, int), char *err, int errLen) {
  char path[160];
  int step = 0, total = totalAssets();
  for (int i = 0; i < T_COUNT; ++i) {
    snprintf(path, sizeof(path), TEX_DIR "%s.png", kTex[i].file);
    if (!fileExists(path)) { snprintf(err, errLen, "MISSING %s", path); pspLogWrite("LOAD: %s", err); return false; }
    g_tex[i] = M3D_LoadTexture(path, M3D_IN_VRAM, kTex[i].psm);
    if (!g_tex[i]) { snprintf(err, errLen, "BAD TEXTURE %s", path); return false; }
    pspLogWrite("LOAD: tex %s", path);
    if (progress) progress(kTex[i].file, ++step, total);
  }
  for (int i = 0; i < M_COUNT; ++i) {
    snprintf(path, sizeof(path), MODEL_DIR "%s.ply", kModel[i].file);
    if (!fileExists(path)) { snprintf(err, errLen, "MISSING %s", path); pspLogWrite("LOAD: %s", err); return false; }
    g_m[i] = M3D_LoadModelPLY(path, 0, COLOR_5650);
    if (!g_m[i]) { snprintf(err, errLen, "BAD MODEL %s", path); return false; }
    M3D_ModelSetTexture(g_m[i], 0, 0, g_tex[kModel[i].tex]);
    lookupBounds(i, kModel[i].file);
    pspLogWrite("LOAD: model %s", path);
    if (progress) progress(kModel[i].file, ++step, total);
  }
  /* material setup */
  M3D_ModelSetTextureMapping(g_m[M_LAMP_BASE], 0, 0, 0, M3D_ENVIRONMENT_MAP);
  M3D_ModelSetTextureMapping(g_m[M_LAMP_CAP], 0, 0, 0, M3D_ENVIRONMENT_MAP);
  M3D_ModelSetTextureMapping(g_m[M_CREDENZA_PULLS], 0, 0, 0, M3D_ENVIRONMENT_MAP);
  M3D_ModelSetTextureMapping(g_m[M_TV_KNOBS], 0, 0, 0, M3D_ENVIRONMENT_MAP);
  M3D_ModelSetTextureMapping(g_m[M_TV_ANTENNA], 0, 0, 0, M3D_ENVIRONMENT_MAP);
  static u8 tvAnim[17] = {16, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15};
  M3D_ModelTexture3D_Animate(g_m[M_TV_SCREEN], 0, 0, 4, 4, tvAnim, 0.35f);
  M3D_ModelSetTextureFilter(g_m[M_TV_SCREEN], 0, 0, 0, 0);
  M3D_ModelSetLighting(g_m[M_TV_SCREEN], 0, 0);
  M3D_ModelSetLighting(g_m[M_WINDOW_GLASS], 0, 0);
  M3D_ModelSetLighting(g_m[M_LAMP_LIQUID], 0, 0);
  M3D_ModelSetLighting(g_m[M_LAMP_GLASS], 0, 0);
  M3D_ModelSetLighting(g_m[M_LAMP_HALO], 0, 0);
  M3D_ModelSetLighting(g_m[M_LAMP_BULB], 0, 0);
  M3D_ModelSetLighting(g_m[M_LAMP_POOL], 0, 0);
  M3D_ModelSetLighting(g_m[M_LAMP_WALLGLOW], 0, 0);
  M3D_ModelSetLighting(g_m[M_TV_GLOW], 0, 0);
  return true;
}

/* light slots */
enum { L_CEIL = 0, L_FLOOR = 1, L_TV = 2, L_LAVA = 3 };
static const float kAtt[4] = {0.010f, 0.030f, 0.040f, 0.055f};   /* quadratic attenuation */

void Scene::configureLights(const RoomState &s) {
  M3D_LightSet(L_CEIL, M3D_LIGHT_POINTLIGHT, RGBA(255, 214, 160, 255), RGBA(90, 80, 60, 255), RGBA(54, 38, 24, 255));
  if (s.floorLamp)
    M3D_LightSet(L_FLOOR, M3D_LIGHT_POINTLIGHT, RGBA(255, 176, 96, 255), RGBA(60, 40, 20, 255), RGBA(40, 26, 12, 255));
  else   /* dim bluish moonlight keeps the room from going fully black */
    M3D_LightSet(L_FLOOR, M3D_LIGHT_DIRECTIONAL, RGBA(52, 66, 110, 255), RGBA(10, 10, 20, 255), RGBA(30, 34, 54, 255));
  M3D_LightSet(L_TV, M3D_LIGHT_POINTLIGHT, RGBA(120, 170, 255, 255), RGBA(40, 60, 90, 255), RGBA(14, 20, 36, 255));
  M3D_LightSet(L_LAVA, M3D_LIGHT_POINTLIGHT, RGBA(255, 112, 36, 255), RGBA(120, 50, 20, 255), RGBA(44, 16, 4, 255));
}

/* ---- per-frame state ---- */
struct Frustum { float n[4][3]; float d[4]; };
static Frustum g_fr;
static unsigned g_lightCur = 0;            /* currently enabled light bits */
static float g_lpos[4][3];
static const float kRange[4] = {1e9f, 11.0f, 9.0f, 8.5f};   /* beyond this the falloff makes a light irrelevant */
static unsigned g_lightOn;                 /* which lights the room state allows this frame */

static inline float dot3(const float *a, const float *b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
static inline void norm3(float *v) { float l = sqrtf(dot3(v, v)); if (l > 1e-6f) { v[0] /= l; v[1] /= l; v[2] /= l; } }

static void buildFrustum(const float eye[3], const float tgt[3]) {
  float f[3] = { tgt[0] - eye[0], tgt[1] - eye[1], tgt[2] - eye[2] }; norm3(f);
  float up[3] = { 0, 1, 0 };
  float r[3] = { f[1] * up[2] - f[2] * up[1], f[2] * up[0] - f[0] * up[2], f[0] * up[1] - f[1] * up[0] }; norm3(r);
  float u[3] = { r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0] };
  const float tv = tanf(0.5f * 42.0f * 3.14159265f / 180.0f) * 1.10f;   /* vertical half-angle (with slack) */
  const float th = tv * (480.0f / 272.0f);
  for (int k = 0; k < 3; ++k) {
    g_fr.n[0][k] = r[k] + f[k] * th;     /* left  */
    g_fr.n[1][k] = -r[k] + f[k] * th;    /* right */
    g_fr.n[2][k] = u[k] + f[k] * tv;     /* bottom */
    g_fr.n[3][k] = -u[k] + f[k] * tv;    /* top */
  }
  for (int i = 0; i < 4; ++i) { norm3(g_fr.n[i]); g_fr.d[i] = -dot3(g_fr.n[i], eye); }
}

static bool visible(int id) {
  const float *mn = g_bmin[id], *mx = g_bmax[id];
  float c[3] = { (mn[0] + mx[0]) * 0.5f, (mn[1] + mx[1]) * 0.5f, (mn[2] + mx[2]) * 0.5f };
  float e[3] = { (mx[0] - mn[0]) * 0.5f, (mx[1] - mn[1]) * 0.5f, (mx[2] - mn[2]) * 0.5f };
  for (int i = 0; i < 4; ++i) {
    float dist = dot3(g_fr.n[i], c) + g_fr.d[i];
    float rad = fabsf(g_fr.n[i][0]) * e[0] + fabsf(g_fr.n[i][1]) * e[1] + fabsf(g_fr.n[i][2]) * e[2];
    if (dist + rad < 0.f) return false;
  }
  return true;
}

static void setLights(unsigned want) {
  for (int i = 0; i < 4; ++i) {
    unsigned b = 1u << i;
    if ((want & b) && !(g_lightCur & b)) M3D_LightEnable(i);
    else if (!(want & b) && (g_lightCur & b)) M3D_LightDisable(i);
  }
  g_lightCur = want;
}

static unsigned lightsFor(int id) {
  if (diagOn(DIAG_NOLIGHTS)) return 0;
  if (diagOn(DIAG_NOCULL)) return g_lightOn;
  const float *mn = g_bmin[id], *mx = g_bmax[id];
  float c[3] = { (mn[0] + mx[0]) * 0.5f, (mn[1] + mx[1]) * 0.5f, (mn[2] + mx[2]) * 0.5f };
  float rad = 0.5f * sqrtf((mx[0] - mn[0]) * (mx[0] - mn[0]) + (mx[1] - mn[1]) * (mx[1] - mn[1]) + (mx[2] - mn[2]) * (mx[2] - mn[2]));
  unsigned m = 0;
  for (int i = 0; i < 4; ++i) {
    if (!(g_lightOn & (1u << i))) continue;
    float d[3] = { c[0] - g_lpos[i][0], c[1] - g_lpos[i][1], c[2] - g_lpos[i][2] };
    if (i == L_FLOOR && !(g_lightOn & 0x100)) { m |= 1u << i; continue; }      /* moonlight is directional: no range */
    if (sqrtf(dot3(d, d)) - rad < kRange[i]) m |= 1u << i;
  }
  return m;
}

static void drawLit(int id) {
  if (!diagOn(DIAG_NOCULL) && !visible(id)) { g_stCulled++; return; }
  diagDetail(id);
  unsigned m = lightsFor(id); setLights(m);
  g_stDrawn++; g_stTris += g_tris[id]; g_stLights += __builtin_popcount(m);
  M3D_ModelRender(g_m[id], 0);
}
static void drawUnlit(int id, int mode) {
  if (!diagOn(DIAG_NOCULL) && !visible(id)) { g_stCulled++; return; }
  diagDetail(id);
  g_stDrawn++; g_stTris += g_tris[id];
  M3D_ModelRender(g_m[id], mode);
}

static void lightPositions(const RoomState &s) {
  g_lpos[L_CEIL][0] = PENDANT_X; g_lpos[L_CEIL][1] = PENDANT_Y + 0.2f; g_lpos[L_CEIL][2] = PENDANT_Z;
  if (s.floorLamp) { g_lpos[L_FLOOR][0] = FLOORLAMP_X; g_lpos[L_FLOOR][1] = FLOORLAMP_Y; g_lpos[L_FLOOR][2] = FLOORLAMP_Z; }
  else             { g_lpos[L_FLOOR][0] = 1.0f; g_lpos[L_FLOOR][1] = 0.5f; g_lpos[L_FLOOR][2] = 0.2f; }
  g_lpos[L_TV][0] = TV_X; g_lpos[L_TV][1] = TV_LIGHT_Y; g_lpos[L_TV][2] = TV_Z;
  g_lpos[L_LAVA][0] = LAMP_X; g_lpos[L_LAVA][1] = GLASS_Y0 + GLASS_H * 0.5f; g_lpos[L_LAVA][2] = LAMP_Z + 1.2f;
  for (int i = 0; i < 4; ++i) M3D_LightSetPosition(i, g_lpos[i][0], g_lpos[i][1], g_lpos[i][2]);
#ifndef KIRK_LAVA_NO_LIGHT_ATT
  for (int i = 0; i < 4; ++i) sceGuLightAtt(i, 1.0f, 0.0f, kAtt[i]);   /* distance falloff (independent of enable) */
#endif
  g_lightOn = 1u << L_FLOOR;                                 /* moonlight / floor lamp is always on */
  if (s.floorLamp) g_lightOn |= 0x100;                       /* marks "floor light is a point light" */
  if (s.ceiling) g_lightOn |= 1u << L_CEIL;
  if (s.tv)      g_lightOn |= 1u << L_TV;
  if (s.lava)    g_lightOn |= 1u << L_LAVA;
}

void Scene::render(M3D_Camera *cam, Lava &lava, const RoomState &s, const float eye[3], const float tgt[3]) {
  g_stDrawn = g_stCulled = g_stTris = g_stLights = 0;
  DIAG_STAGE("scene.camera");
  M3D_CameraSet(cam);
  buildFrustum(eye, tgt);
  DIAG_STAGE("scene.lights");
  lightPositions(s);
  g_lightCur = 0;
  for (int i = 0; i < 4; ++i) M3D_LightDisable(i);

  DIAG_STAGE("scene.solid");
  static const int solid[] = {
    M_FLOOR, M_WALL_BACK, M_WALL_LEFT, M_WALL_RIGHT, M_WALL_FRONT, M_CEILING, M_TRIM, M_PENDANT_FIX,
    M_CREDENZA, M_RUG, M_COUCH, M_COUCH_LEGS, M_PILLOWS,
    M_COFFEE_TABLE, M_COFFEE_MISC, M_COFFEE_CERAMIC, M_TV_CABINET, M_TV_BEZEL, M_TV_GRILLE,
    M_FL_STAND, M_BOOKSHELF, M_BOOKS, M_ART, M_ART_FRAMES, M_WINDOW_FRAME, M_CURTAINS,
    M_PLANT_POT, M_PLANT_LEAVES
  };
  for (unsigned i = 0; i < sizeof(solid) / sizeof(solid[0]); ++i) drawLit(solid[i]);
  if (!diagOn(DIAG_NOENV)) {
    DIAG_STAGE("scene.env");
    static const int shiny[] = { M_CREDENZA_PULLS, M_LAMP_BASE, M_LAMP_CAP, M_TV_KNOBS, M_TV_ANTENNA };
    for (unsigned i = 0; i < sizeof(shiny) / sizeof(shiny[0]); ++i) drawLit(shiny[i]);
  }

  DIAG_STAGE("scene.emissive");
  M3D_ModelSetLighting(g_m[M_PENDANT_GLOBE], 0, s.ceiling ? 0 : 1);
  if (s.ceiling) { setLights(0); drawUnlit(M_PENDANT_GLOBE, 0); } else drawLit(M_PENDANT_GLOBE);
  M3D_ModelSetLighting(g_m[M_FL_SHADE], 0, s.floorLamp ? 0 : 1);
  if (s.floorLamp) { setLights(0); drawUnlit(M_FL_SHADE, 0); } else drawLit(M_FL_SHADE);
  setLights(0);
  drawUnlit(M_WINDOW_GLASS, 0);
  if (s.tv) { if (!diagOn(DIAG_NOTVANIM)) drawUnlit(M_TV_SCREEN, 0); }
  else { M3D_ModelSetLighting(g_m[M_TV_SCREEN_OFF], 0, 0); drawUnlit(M_TV_SCREEN_OFF, 0); }

  if (!diagOn(DIAG_NOBLOBS)) {
    bool hot = lava.heat() > 0.35f;
    if (!hot) { /* cold wax is lit by the room */ setLights(lightsFor(M_LAMP_GLASS)); }
    else setLights(0);
    lava.renderOpaque(!hot);
  }
  setLights(0);
  for (int i = 0; i < 4; ++i) M3D_LightDisable(i);
  g_lightCur = 0;

  if (!diagOn(DIAG_NOTRANSLUCENT)) {
    DIAG_STAGE("scene.translucent");
    if (s.lava && lava.heat() > 0.15f) { drawUnlit(M_LAMP_WALLGLOW, 2); drawUnlit(M_LAMP_POOL, 2); }
    if (s.tv) drawUnlit(M_TV_GLOW, 2);
    drawUnlit(M_LAMP_LIQUID, 2);
    if (s.lava) { drawUnlit(M_LAMP_BULB, 2); drawUnlit(M_LAMP_HALO, 2); }
    drawUnlit(M_LAMP_GLASS, 2);
  }
  DIAG_STAGE("scene.done");
}
