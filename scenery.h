#pragma once
#include "graphics/gl_api.h"
#include <stddef.h>

int sky_init(GLuint (*build)(const char *,const char *));
void sky_close(void);
int sky_draw(GLuint galaxy, GLuint fullscreen, const float *frame, size_t n,
             const float *ships, size_t ns, const float *lights, size_t nl, int width, int height, int view, int wire, int biome, int reuse_traffic);
