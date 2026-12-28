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
    g->count=(GLsizei)nt;
    glBindVertexArray(0);
    return glGetError()==GL_NO_ERROR;
}

void geometry_draw(Geometry *g,const float *matrices,GLsizei instances) {
    if(!g->count || instances<=0) return;
    glBindVertexArray(g->array);
    glBindBuffer(GL_ARRAY_BUFFER,g->matrices);
    size_t need=(size_t)instances;
    if(need>g->matrix_cap) {
        g->matrix_cap=need;
        glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(need*16u*sizeof(float)),matrices,GL_DYNAMIC_DRAW);
    } else {
        glBufferSubData(GL_ARRAY_BUFFER,0,(GLsizeiptr)(need*16u*sizeof(float)),matrices);
    }
    glDrawElementsInstanced(GL_TRIANGLES,g->count,GL_UNSIGNED_INT,0,instances);
}
