#pragma once
#include "gl_api.h"
#include <stddef.h>

enum { PROP_SLOTS=8, PROP_LIMIT=128 };
int prop_slot_at(size_t index);
int prop_id_at(size_t index);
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

int prop_override(int slot,int index);

void prop_forget_receiver(GLuint id);
