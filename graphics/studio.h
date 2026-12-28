#pragma once
#include "gl_api.h"

// Host side of the workbench. Blood owns the scene, history and game clock.
// Each hit region is emitted with its visual and consumed before the next draw.
bool studio_active(void);
bool studio_needs_world(void);
bool studio_proof(void);
void studio_close(void);
void studio_view(int w,int h,int *x,int *y,int *width,int *height);
int studio_input(SDL_Window *window,float *delta);
bool studio_draw(int w,int h,const int *config,const int *telemetry,const float *eye);

// Project HUD stays inside the active 3D pane during Play and Pause.
const float *game_gates(void);
bool game_at_rest(void);
bool game_overlay(int width,int height,int vx,int vy,int vw,int vh,const float *eye);
