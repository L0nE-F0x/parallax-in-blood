#pragma once

#include <stdbool.h>
#include <stddef.h>

// Render-thread only. Each successful begin requires one matching end.
// Logical coordinates start at the top left. Colors are 0xRRGGBBAA.
// The host supplies its shader loader once after GL context creation.
bool ui_init(unsigned (*load_program)(const char *, const char *));
bool ui_begin(int pixel_w, int pixel_h, float scale);
void ui_rect(float x, float y, float w, float h, float radius, unsigned rgba);
void ui_outline(float x, float y, float w, float h, float radius, float stroke, unsigned rgba);
void ui_line(float x1, float y1, float x2, float y2, float width, unsigned rgba);
void ui_text(float x, float y, float size, unsigned rgba, const char *text);
float ui_width(float size, const char *text);
// Replace the clip with logical rows [top, bottom). Clips do not nest.
void ui_clip_rows(float top, float bottom);
void ui_unclip(void);
void ui_end(void);
void ui_close(void);

// Texture batches write logical row zero into texture row zero. HUD and
// map textures can be composited repeatedly, without a GPU readback.
bool ui_begin_texture(unsigned texture, int pixel_w, int pixel_h, float scale, bool clear);
// Downsample upright art with mipmaps. The texture must have a complete mip chain.
void ui_art(unsigned texture,float x,float y,float w,float h);
// Scale a 112 x 34 control face while retaining its two round end caps.
void ui_capsule(unsigned texture,float x,float y,float w,float h);
void ui_image(unsigned texture, float x, float y, float w, float h);
// The same for a texture with mip levels that is shown much smaller.
void ui_picture(unsigned texture,float x,float y,float w,float h);
// A part of a picture, cropped so that it fills the box undistorted.
void ui_part(unsigned texture,float x,float y,float w,float h,float u,float v,float uw,float vh);
typedef enum { UI_SANS, UI_BOLD, UI_MONO, UI_MONO_BOLD, UI_DISPLAY } UiFont;
// Studio opts in around its own measurements and draws, after ui_init. Selection
// persists across batches. UI_DISPLAY uppercases ASCII and falls back to UI_BOLD.
void ui_studio_fonts(bool enable);
// The font of a game, as tools/intake_font.py writes it. No bytes: the built-in one.
// Only the display of the game draws with it, between ui_game_fonts(true) and (false).
bool ui_game_sheet(const void *sheet,size_t size);
void ui_game_fonts(bool enable);
float ui_measure(UiFont face, float size, const char *text);
void ui_label(UiFont face, float x, float baseline, float size, unsigned rgba, const char *text);
// Large bold headings may use a pre-rendered mask. The ordinary atlas is the fallback.
void ui_heading(float x, float baseline, float size, unsigned rgba, const char *text);
// Fades to clear in the middle (border) or towards the right.
void ui_shade(float x,float y,float w,float h,bool border,unsigned rgba);
void ui_triangle(float x0, float y0, float x1, float y1, float x2, float y2, unsigned rgba);
