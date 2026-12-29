#pragma once
#include "gl_api.h"

// Host side of the workbench. Blood owns the scene, history and game clock.
// Each hit region is emitted with its visual and consumed before the next draw.
bool studio_active(void);
bool studio_covers_game(void); // a Studio dialog or the replay inspector owns the overlay
bool studio_needs_world(void);
bool studio_proof(void);
bool studio_nothing(void); // an open scene without a selected object
bool studio_grid(void); // a game is edited on the construction grid
void studio_close(void);
void studio_view(int w,int h,int *x,int *y,int *width,int *height);
int studio_input(SDL_Window *window,float *delta);
bool studio_draw(int w,int h,const int *config,const int *telemetry,const float *eye);

// Project HUD stays inside the active 3D pane during Play and Pause.
const float *game_gates(void);
bool game_overlay(int width,int height,int vx,int vy,int vw,int vh,const float *eye);

// A playing "game" project takes keys, pad and clicks in the 3D pane first.
bool play_active(void);
int play_event(const SDL_Event *e);
