#ifndef PARALLAX_LAND_H
#define PARALLAX_LAND_H
#include <stddef.h>
#include "graphics/gl_api.h"

enum { LAND_GRID=3 };
// The drafting stage consumes no chart, height textures or patch stream.
int land_stage_init(GLuint (*build)(const char *, const char *));
// Report palette changes so the host can discard stale temporal samples.
bool land_stage_proof(bool enabled);
void land_bind_atlas(void);
void land_snow(int quality);
int land_init(const float *map, size_t n, GLuint (*build)(const char *, const char *),int detailed);
// Unit 11 stores a comparison depth texture only if the current frame returns 1.
int land_tree_shadows(float basis[9],float origin[3]);
void land_warmup(void);
void land_close(void);
int land_publish(void);
int land_prepare(void);
int land_exchange(void);
int land_band(int first,const float *data,size_t n);
void land_options(int wire, float cover, int biome);
int land_draw(const float *pose, size_t n, float time, float sun, int w, int h,
              const int *batch, size_t length, const int *regions);
#endif
