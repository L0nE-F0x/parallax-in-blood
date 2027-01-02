#pragma once
#include "gl_api.h"
#include <stdbool.h>
#include <stddef.h>

// Vertex format matches engine.Mesh. One mat4 per instance, column major.
typedef struct {
    GLuint array, vertices, elements, matrices, skin;
    GLsizei count;
    size_t matrix_cap;
} Geometry;
bool geometry_upload(Geometry *g, const float *vertices, size_t nv,
                     const unsigned *triangles, size_t nt);
void geometry_draw(Geometry *g, const float *matrices, GLsizei instances);
// Upload the instances once, then draw index ranges that differ in material.
bool geometry_place(Geometry *g, const float *matrices, GLsizei instances);
// From which of them on the next draw takes its matrices.
void geometry_from(const Geometry *g, size_t instance);
void geometry_range(const Geometry *g, size_t first, GLsizei count, GLsizei instances);
// Replace the vertices of a skinned mesh and add its joints, weights and ink:
// four u8, four normalized u16 and four normalized u16 per vertex.
bool geometry_skin(Geometry *g, const float *vertices, size_t nv, const unsigned char *binding, size_t nb);
