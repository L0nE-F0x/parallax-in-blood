#pragma once
#include "gl_api.h"
#include <stdbool.h>
#include <stddef.h>

// Vertex format matches engine.Mesh. One mat4 per instance, column major.
typedef struct {
    GLuint array, vertices, elements, matrices;
    GLsizei count;
    size_t matrix_cap;
} Geometry;
bool geometry_upload(Geometry *g, const float *vertices, size_t nv,
                     const unsigned *triangles, size_t nt);
void geometry_draw(Geometry *g, const float *matrices, GLsizei instances);
