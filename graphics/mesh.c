#include "mesh.h"
#include <limits.h>
#include <stdint.h>

bool geometry_upload(Geometry *g,const float *v,size_t nv,const unsigned *tri,size_t nt) {
    if (!nv || nv%8 || !nt || nt%3 || nt>INT_MAX || nv>INT_MAX) return false;
    for (size_t i=0;i<nt;i++) if(tri[i]>=nv/8) return false;
    glGenVertexArrays(1,&g->array);
    glBindVertexArray(g->array);
    glGenBuffers(1,&g->vertices);
    glGenBuffers(1,&g->elements);
    glGenBuffers(1,&g->matrices);
    glBindBuffer(GL_ARRAY_BUFFER,g->vertices);
    glBufferData(GL_ARRAY_BUFFER,nv*sizeof(float),v,GL_STATIC_DRAW);
    for (unsigned i=0;i<3;i++) {
        glVertexAttribPointer(i,i==2?2:3,GL_FLOAT,GL_FALSE,8*sizeof(float),(void*)(uintptr_t)(3*i*sizeof(float)));
        glEnableVertexAttribArray(i);
    }
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,g->elements);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER,nt*sizeof(unsigned),tri,GL_STATIC_DRAW);
    glBindBuffer(GL_ARRAY_BUFFER,g->matrices);
    g->matrix_cap=16;
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(g->matrix_cap*16u*sizeof(float)),NULL,GL_DYNAMIC_DRAW);
    for(unsigned i=0;i<4;i++) {
        glVertexAttribPointer(3+i,4,GL_FLOAT,GL_FALSE,16*sizeof(float),(void*)(uintptr_t)(4*i*sizeof(float)));
        glVertexAttribDivisor(3+i,1);
        glEnableVertexAttribArray(3+i);
    }
    // Without a skin these stay off, and an integer input with no integer value
    // is undefined. Chrome on the same driver drew such meshes black.
    glVertexAttribI4ui(7,0,0,0,0); glVertexAttrib4f(8,0,0,0,0); glVertexAttrib4f(9,1,1,1,1);
    g->count=(GLsizei)nt;
    glBindVertexArray(0);
    return glGetError()==GL_NO_ERROR;
}

bool geometry_place(Geometry *g,const float *matrices,GLsizei instances) {
    if(!g->count || instances<=0) return false;
    glBindVertexArray(g->array);
    glBindBuffer(GL_ARRAY_BUFFER,g->matrices);
    size_t need=(size_t)instances;
    if(need>g->matrix_cap) {
        // A growing crowd must not get a new buffer in every frame.
        while(g->matrix_cap<need) g->matrix_cap*=2;
        glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(g->matrix_cap*16u*sizeof(float)),NULL,GL_DYNAMIC_DRAW);
        glBufferSubData(GL_ARRAY_BUFFER,0,(GLsizeiptr)(need*16u*sizeof(float)),matrices);
    } else {
        glBufferSubData(GL_ARRAY_BUFFER,0,(GLsizeiptr)(need*16u*sizeof(float)),matrices);
    }
    return true;
}

void geometry_from(const Geometry *g,size_t instance) {
    glBindBuffer(GL_ARRAY_BUFFER,g->matrices);
    for(unsigned i=0;i<4;i++)
        glVertexAttribPointer(3+i,4,GL_FLOAT,GL_FALSE,16*sizeof(float),(void*)(uintptr_t)((instance*16+4*i)*sizeof(float)));
}

void geometry_range(const Geometry *g,size_t first,GLsizei count,GLsizei instances) {
    if(first+(size_t)count>(size_t)g->count) return;
    glDrawElementsInstanced(GL_TRIANGLES,count,GL_UNSIGNED_INT,(void*)(uintptr_t)(first*sizeof(unsigned)),instances);
}

void geometry_draw(Geometry *g,const float *matrices,GLsizei instances) {
    if(geometry_place(g,matrices,instances)) geometry_range(g,0,g->count,instances);
}

bool geometry_skin(Geometry *g,const float *v,size_t nv,const unsigned char *binding,size_t nb) {
    enum { STEP=20 };
    if(!g->count || !nv || nv%8 || nb!=nv/8*STEP) return false;
    glBindVertexArray(g->array);
    glBindBuffer(GL_ARRAY_BUFFER,g->vertices);
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(nv*sizeof(float)),v,GL_STATIC_DRAW);
    if(!g->skin) glGenBuffers(1,&g->skin);
    glBindBuffer(GL_ARRAY_BUFFER,g->skin);
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)nb,binding,GL_STATIC_DRAW);
    glVertexAttribIPointer(7,4,GL_UNSIGNED_BYTE,STEP,(void*)0);
    glVertexAttribPointer(8,4,GL_UNSIGNED_SHORT,GL_TRUE,STEP,(void*)(uintptr_t)4);
    glVertexAttribPointer(9,4,GL_UNSIGNED_SHORT,GL_TRUE,STEP,(void*)(uintptr_t)12);
    for(unsigned i=7;i<10;i++) glEnableVertexAttribArray(i);
    glBindVertexArray(0);
    return glGetError()==GL_NO_ERROR;
}
