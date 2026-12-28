#pragma once

#include <stdbool.h>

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
void ui_end(void);
void ui_close(void);

// Texture batches write logical row zero into texture row zero. HUD and
// map textures can be composited repeatedly, without a GPU readback.
bool ui_begin_texture(unsigned texture, int pixel_w, int pixel_h, float scale, bool clear);
void ui_image(unsigned texture, float x, float y, float w, float h);
typedef enum { UI_SANS, UI_BOLD, UI_MONO, UI_MONO_BOLD } UiFont;
float ui_measure(UiFont face, float size, const char *text);
void ui_label(UiFont face, float x, float baseline, float size, unsigned rgba, const char *text);
// Large bold headings may use a pre-rendered mask. The ordinary atlas is the fallback.
void ui_heading(float x, float baseline, float size, unsigned rgba, const char *text);
void ui_triangle(float x0, float y0, float x1, float y1, float x2, float y2, unsigned rgba);
