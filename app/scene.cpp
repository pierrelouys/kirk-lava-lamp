#include "scene.h"
#include "assets_manifest.h"
#include "app-path.h"
#include "psp-log.h"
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
  M_WINDOW_GLASS, M_WINDOW_FRAME, M_CURTAINS, M_PLANT_POT, M_PLANT_LEAVES,
  M_BLOB_WAX0, M_BLOB_WAX1, M_BLOB_WAX2, M_DOME,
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
  {"curtains", T_CURTAIN}, {"plant_pot", T_TERRACOTTA}, {"plant_leaves", T_LEAF},
  {"blob", T_WAX0}, {"blob", T_WAX1}, {"blob", T_WAX2}, {"blob_dome", T_WAX0}
};
static M3D_Model *g_m[M_COUNT];

static bool fileExists(const char *p) {
  SceUID fd = sceIoOpen(p, PSP_O_RDONLY, 0);
  if (fd < 0) return false;
  sceIoClose(fd); return true;
}

int Scene::totalAssets() const { return T_COUNT + M_COUNT; }
M3D_Model *Scene::blobModel(int palette) const {
  if (palette < 0 || palette >= 3) return 0;
  return g_m[M_BLOB_WAX0 + palette];
}
M3D_Model *Scene::dome() const { return g_m[M_DOME]; }

bool Scene::load(void (*progress)(const char *, int, int), char *err, int errLen) {
  char path[160];
  int step = 0, total = totalAssets();
  for (int i = 0; i < T_COUNT; ++i) {
    snprintf(path, sizeof(path), "%sassets/tex/%s.png", appDir(), kTex[i].file);
    if (!fileExists(path)) { snprintf(err, errLen, "MISSING %s", path); pspLogWrite("LOAD: %s", err); return false; }
    g_tex[i] = M3D_LoadTexture(path, M3D_IN_VRAM, kTex[i].psm);
    if (!g_tex[i]) { snprintf(err, errLen, "BAD TEXTURE %s", path); pspLogWrite("LOAD: %s", err); return false; }
    if (progress) progress(kTex[i].file, ++step, total);
  }
  for (int i = 0; i < M_COUNT; ++i) {
    snprintf(path, sizeof(path), "%sassets/models/%s.ply", appDir(), kModel[i].file);
    if (!fileExists(path)) { snprintf(err, errLen, "MISSING %s", path); pspLogWrite("LOAD: %s", err); return false; }
    g_m[i] = M3D_LoadModelPLY(path, 0, COLOR_5650);
    if (!g_m[i]) { snprintf(err, errLen, "BAD MODEL %s", path); pspLogWrite("LOAD: %s", err); return false; }
    M3D_ModelSetTexture(g_m[i], 0, 0, g_tex[kModel[i].tex]);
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

static void lightsOn(const RoomState &s) {
  M3D_LightSetPosition(L_CEIL, PENDANT_X, PENDANT_Y + 0.2f, PENDANT_Z);
  if (s.floorLamp) M3D_LightSetPosition(L_FLOOR, FLOORLAMP_X, FLOORLAMP_Y, FLOORLAMP_Z);
  else             M3D_LightSetPosition(L_FLOOR, 1.0f, 0.5f, 0.2f);       /* direction (from the window) */
  M3D_LightSetPosition(L_TV, TV_X, TV_LIGHT_Y, TV_Z);
  M3D_LightSetPosition(L_LAVA, LAMP_X, GLASS_Y0 + GLASS_H * 0.5f, LAMP_Z + 1.2f);
  M3D_LightEnable(L_FLOOR);
  if (s.ceiling) { M3D_LightEnable(L_CEIL); }
  if (s.tv)      { M3D_LightEnable(L_TV); }
  if (s.lava)    { M3D_LightEnable(L_LAVA); }
#ifndef KIRK_LAVA_NO_LIGHT_ATT
  /* distance falloff so each lamp only lights its own corner of the room */
  if (s.ceiling) { sceGuLightAtt(L_CEIL, 1.0f, 0.0f, kAtt[L_CEIL]); }
  if (s.floorLamp) { sceGuLightAtt(L_FLOOR, 1.0f, 0.0f, kAtt[L_FLOOR]); }
  if (s.tv)      { sceGuLightAtt(L_TV, 1.0f, 0.0f, kAtt[L_TV]); }
  if (s.lava)    { sceGuLightAtt(L_LAVA, 1.0f, 0.0f, kAtt[L_LAVA]); }
#endif
}
static void lightsOff() {
  for (int i = 0; i < 4; ++i) { M3D_LightDisable(i); }
}

void Scene::render(M3D_Camera *cam, Lava &lava, const RoomState &s) {
  M3D_CameraSet(cam);
  lightsOn(s);
  static const int solid[] = {
    M_FLOOR, M_WALL_BACK, M_WALL_LEFT, M_WALL_RIGHT, M_WALL_FRONT, M_CEILING, M_TRIM, M_PENDANT_FIX,
    M_CREDENZA, M_CREDENZA_PULLS, M_LAMP_BASE, M_LAMP_CAP, M_RUG, M_COUCH, M_COUCH_LEGS, M_PILLOWS,
    M_COFFEE_TABLE, M_COFFEE_MISC, M_COFFEE_CERAMIC, M_TV_CABINET, M_TV_BEZEL, M_TV_GRILLE, M_TV_KNOBS,
    M_TV_ANTENNA, M_FL_STAND, M_BOOKSHELF, M_BOOKS, M_ART, M_ART_FRAMES, M_WINDOW_FRAME, M_CURTAINS,
    M_PLANT_POT, M_PLANT_LEAVES
  };
  for (unsigned i = 0; i < sizeof(solid) / sizeof(solid[0]); ++i) {
    M3D_ModelRender(g_m[solid[i]], 0);
  }

  /* emissive things switch between "lit by the room" (off) and "full bright" (on) */
  M3D_ModelSetLighting(g_m[M_PENDANT_GLOBE], 0, s.ceiling ? 0 : 1);
  M3D_ModelRender(g_m[M_PENDANT_GLOBE], 0);
  M3D_ModelSetLighting(g_m[M_FL_SHADE], 0, s.floorLamp ? 0 : 1);
  M3D_ModelRender(g_m[M_FL_SHADE], 0);
  M3D_ModelRender(g_m[M_WINDOW_GLASS], 0);
  if (s.tv) {
    M3D_ModelRender(g_m[M_TV_SCREEN], 0);
  } else {
    M3D_ModelSetLighting(g_m[M_TV_SCREEN_OFF], 0, 0);
    M3D_ModelRender(g_m[M_TV_SCREEN_OFF], 0);
  }

  /* the stars of the show: wax inside the lamp (opaque), then translucent layers */
  bool hot = lava.heat() > 0.35f;
  lava.renderOpaque(!hot);
  lightsOff();

  if (s.lava) {
    float h = lava.heat();
    if (h > 0.15f) {
      M3D_ModelRender(g_m[M_LAMP_WALLGLOW], 2);
      M3D_ModelRender(g_m[M_LAMP_POOL], 2);
    }
  }
  if (s.tv) {
    M3D_ModelRender(g_m[M_TV_GLOW], 2);
  }
  M3D_ModelRender(g_m[M_LAMP_LIQUID], 2);
  if (s.lava) {
    M3D_ModelRender(g_m[M_LAMP_BULB], 2);
    M3D_ModelRender(g_m[M_LAMP_HALO], 2);
  }
  M3D_ModelRender(g_m[M_LAMP_GLASS], 2);
}
