#pragma once
#include "gl_api.h"
#include <stddef.h>

enum { PROP_SLOTS=24, PROP_LIMIT=128, EXTRA_LIMIT=2048 };
int prop_slot_at(size_t index);
int prop_id_at(size_t index);
void prop_select(size_t index,bool active);
int prop_init(int quality, GLuint (*build)(const char *, const char *));
void prop_warmup(void);
void prop_close(void);
int prop_draw(const float *eye, const float *models, size_t n, float sun,
              float aspect, int selected, int wire, float seconds,
              const float *motion, size_t nm, const int *groups,bool track);

int prop_shadow(const float *batch, size_t n, unsigned mask,const float *motion,size_t nm);
void prop_lights(const float *records,size_t n,float time);
void prop_atmosphere(int biome, int connected, float worldEyeX, float cover);
void prop_receiver(GLuint program);

int prop_clip(int slot,bool *frozen);
void prop_control(int slot,bool pause);
int prop_override(int slot,int index);

// The play host sends these after px_entities, in the same object order.
// Tints are sRGB 0xRRGGBB or -1. With 0x1000000 added the model opens where it
// stands between the camera and the player of a game, and 0x4000000 times 0..31 more
// says how far it is gone, see squares/veil.blood. Actors are four ints per object: id, clip,
// ticks since the clip began (120 Hz) and ground speed in mm/s. Clips are
// 0 idle, 1 move, 2 dash, 3 hurt, 4 cheer, 5 attack, 6 jump, 7 die.
// Call px_actors once per simulation tick so a pose never depends on pacing.
int px_tints(const int *rgb,size_t n);
int px_actors(const int *v,size_t n);
// Joint matrices that the app worked out itself, before a picture. Pairs of an
// ID and its joints, then 12 numbers for each joint of them all. They replace
// the clips of px_actors until the next call.
int px_figures(const int *v,size_t n,const float *rows,size_t nr);
// Metres per placement, after px_entities and before px_actors. A stride
// depends on it, so without it a pose waits for the first drawn matrix.
int px_heights(const float *metres,size_t n);

// Rows drawn beyond the placements, until the next call: slot and tint of each
// (as in px_tints), then a matrix of each. Its bottom row is 0 0 0 1, or for a
// figure that walks what gait_code in graphics/actors.h takes.
int px_extras(const int *heads,size_t nh,const float *models,size_t nm);
// 256 poses for the crowds of a slot, made of its clips by figures/sheet.blood, and
// the way of a walk and a run loop. Nothing for the clips as they are.
int px_crowd_poses(int slot,const float *rows,size_t nr,const float *ways,size_t nw);
// Shorter lists of triangles for the model of a slot, at most three, for whoever is
// far away: how many corners each material has, list after list, and the corners.
int px_thin(int slot,const int *counts,size_t n,const unsigned *indices,size_t ni);
// Which list each placement and then each extra row is drawn with, until the
// next call. 0 is the whole model. 255 hides the first-person body.
int px_thin_rows(const unsigned char *levels,size_t n);
// Model triangles, calls and triangles at full detail in the main colour pass.
int px_drawn(unsigned *out,size_t n);

// Follow px_prop for the same slot. The first adds joints and motions, the
// second gives an index range its own material. shown is how many clips the
// Studio preview cycles through.
int px_skin(int slot,int joints,int shown,const float *bind,size_t nv,const unsigned char *binding,size_t nb,
            const float *frames,size_t nf,const int *takes,size_t nt,const float *strides,size_t ns);
int px_prop_part(int slot,int index,int first,int count,
                 const unsigned char *albedo,size_t a,const unsigned char *normal,size_t b,
                 const unsigned char *orm,size_t c,const unsigned char *emissive,size_t d,
                 const float *factors,size_t nf,const int *same,size_t ng);
// Small pictures of the models for Studio. 0 while there is none.
void prop_pictures(void);
unsigned prop_picture(int slot);
// Studio's edit mode: every object of a model shows its picked clip.
int px_preview(int tick);
// Light rig of the grid world. 16 linear floats, or n==0 for the studio light:
// key rgb, ambient strength, sky rgb, fog per metre, ground rgb, unused,
// fog rgb, rim strength.
void prop_stage(const float *v,size_t n);
void prop_lamps(const float *v,int count); // the lights of shaders/look.glsl
const float *prop_lit(int *count);
int px_play_shades(const float *v,size_t n);
// Vertical half-angle tangent and direction to the sun. 0 restores the editor's.
void prop_view(float lens,const float *sun);
// The wind of this picture: seconds and strength. Shadows take its seconds in
// steps, so that they are not drawn again for each picture.
void prop_wind(float seconds,float strength);
const float *prop_gale(void);
#define WIND_STEPS 30.f

void prop_forget_receiver(GLuint id);
bool look_classic(void); // desktop.c, for graphics/look.h
// The pictures of the ground, see graphics/soils.h.
bool look_soils(void);
void prop_soils_start(void);
int prop_soils(const float *rows,size_t n,int quality);
