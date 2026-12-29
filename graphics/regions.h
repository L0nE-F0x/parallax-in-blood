#pragma once
#include <stdbool.h>
#include <stddef.h>

// Region scenery replaces the ground of a game while a world is open.
bool regions_active(void);
void regions_close(void);
// Draws into the bound framebuffer. pose is x, y, z, yaw, pitch. look is the
// 24 rows of shaders/look.glsl, and lens the tangent of half the view's height.
int regions_draw(const float *pose,const float *look,float lens,int w,int h);
// Tell a program where the scenery throws shadows and where its ground map lies.
// Its samplers landShadow and groundMap stay on these units.
enum { LAND_SHADOW=16, LAND_MAP=17 };
void regions_shade(int on,int lights,int land);
