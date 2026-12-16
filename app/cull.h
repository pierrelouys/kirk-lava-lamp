/*
 * Frustum culling on the VFPU.
 *
 * M3D submits every model it is given and the GE transforms every vertex before it clips, so a wall behind the camera
 * costs the same as one in front of it. cullSetCamera() builds the 6 world-space frustum planes once per frame
 * (VFPU), cullSphere() tests one bounding sphere against all six (VFPU, one block per call).
 *
 * The camera matches main.cpp: Y-up, M3D_InitMatrixSystem(42 deg vertical, 480/272, near 0.5, far 100).
 */
#pragma once

void cullSetCamera(float px, float py, float pz, float ex, float ey, float ez);

/* sphere = {cx, cy, cz, 1, R}, 16-byte aligned (5 floats used). true = at least partly inside the frustum. */
bool cullSphere(const float *sphere);
bool cullSphere(float cx, float cy, float cz, float r);

extern unsigned g_cullTested, g_cullSkipped;   /* per-frame counters for the profiler */
