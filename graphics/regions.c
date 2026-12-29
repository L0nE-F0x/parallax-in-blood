// GPU side of large worlds. Blood decides what is resident and visible. This
// file owns buffers, textures and five small programs, uploads within the
// caller's budget and never reads a file or a scene.
#include "regions.h"
#include "gl_api.h"
#include "material.h"
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "look.h"
// material.c holds the implementation and its limits.
#define STBI_ONLY_PNG
#define STBI_ONLY_JPEG
#define STBI_NO_STDIO
#define STBI_NO_HDR
#define STBI_NO_LINEAR
#include "stb_image.h"

enum { SLOTS=512, LODS=3, BATCHES=SLOTS*LODS, FLOATS=10, STRIDE=FLOATS*sizeof(float), MAX_MAP=1024 };
typedef struct { GLuint array,vertices,elements; GLsizei count; size_t bytes; } Part;
typedef struct { Part part[LODS]; GLuint maps[2]; int side[2][2]; size_t bytes; float factors[11]; bool ready; } Kind;
typedef struct { GLuint id; GLint camera,rays,eye,land,look,light,lights,tint,gloss; } Program;
enum { OBJECT, DEPTH, GROUND, SKY, PROGRAMS };

static struct {
    bool open,cast;
    Kind kinds[SLOTS];
    Program programs[PROGRAMS];
    GLuint empty,white,ground,depth,target,instances[2];
    int side;
    size_t bytes,capacity[2];
    float land[4],lights[2][16];
    unsigned runs[2][BATCHES*2];
    unsigned draws,triangles;
} region;

bool regions_active(void) { return region.open; }

static GLuint stage(const char *source,const char *name,GLenum type) {
    char log[4096],*text=NULL;
    if(name && SDL_asprintf(&text,"#version 410 core\n#define STAGE_%s\n%s",name,source)<0) return 0;
    GLuint id=glCreateShader(type);
    bool whole=id && look_source(id,text?text:source);
    SDL_free(text);
    if(!whole) { if(id) glDeleteShader(id); return 0; }
    glCompileShader(id);
    GLint ok=0;
    glGetShaderiv(id,GL_COMPILE_STATUS,&ok);
    if(ok) return id;
    glGetShaderInfoLog(id,sizeof log,NULL,log);
    fprintf(stderr,"regions.glsl %s\n%s\n",name?name:"lighting.frag",log);
    glDeleteShader(id);
    return 0;
}

static bool link_program(Program *p,const char *source,const char *vertex,const char *fragment,GLuint more) {
    GLuint v=stage(source,vertex,GL_VERTEX_SHADER),f=stage(source,fragment,GL_FRAGMENT_SHADER);
    p->id=v && f?glCreateProgram():0;
    if(p->id) {
        glAttachShader(p->id,v);
        glAttachShader(p->id,f);
        if(more) glAttachShader(p->id,more);
        glLinkProgram(p->id);
    }
    if(v) glDeleteShader(v);
    if(f) glDeleteShader(f);
    GLint ok=0;
    if(p->id) glGetProgramiv(p->id,GL_LINK_STATUS,&ok);
    if(!ok) return false;
    p->camera=glGetUniformLocation(p->id,"camera");
    p->rays=glGetUniformLocation(p->id,"rays");
    p->eye=glGetUniformLocation(p->id,"eye");
    p->land=glGetUniformLocation(p->id,"land");
    p->look=glGetUniformLocation(p->id,"look");
    p->light=glGetUniformLocation(p->id,"LIGHT");
    p->lights=glGetUniformLocation(p->id,"LIGHTS");
    p->tint=glGetUniformLocation(p->id,"tint");
    p->gloss=glGetUniformLocation(p->id,"gloss");
    glUseProgram(p->id);
    // Units 0 and 1 are free inside the scene pass. The finish pass binds its own.
    const char *names[]={"albedoMap","surfaceMap","shadowMap","landShadow","groundMap"};
    const int units[]={0,1,6,LAND_SHADOW,LAND_MAP};
    for(int i=0;i<5;i++) {
        GLint at=glGetUniformLocation(p->id,names[i]);
        if(at>=0) glUniform1i(at,units[i]);
    }
    glUseProgram(0);
    return true;
}

// Colour images are sRGB, so they filter and light in linear units.
static GLuint image(int w,int h,const void *pixels,bool repeat,bool srgb) {
    GLuint id;
    glGenTextures(1,&id);
    glBindTexture(GL_TEXTURE_2D,id);
    glTexImage2D(GL_TEXTURE_2D,0,srgb?GL_SRGB8_ALPHA8:GL_RGBA8,w,h,0,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,repeat?GL_REPEAT:GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,repeat?GL_REPEAT:GL_CLAMP_TO_EDGE);
    return id;
}

static char *shader_text(const char *name) {
    char path[4096];
    const char *base=SDL_GetBasePath();
    if(!base || snprintf(path,sizeof path,"%s../shaders/%s",base,name)>=(int)sizeof path) return NULL;
    char *source=SDL_LoadFile(path,NULL);
    if(!source) fprintf(stderr,"Parallax | %s\n",SDL_GetError());
    return source;
}

int px_region_open(int quality) {
    if(region.open || (unsigned)quality>2) return -1;
    char *source=shader_text("regions.glsl"),*lighting=shader_text("lighting.frag");
    // castShadow, for the shadows of the game's own things.
    GLuint cast=lighting?stage(lighting,NULL,GL_FRAGMENT_SHADER):0;
    region.open=true;
    bool ok=source && cast && link_program(&region.programs[OBJECT],source,"OBJECT_VERT","OBJECT_FRAG",cast) &&
            link_program(&region.programs[DEPTH],source,"DEPTH_VERT","DEPTH_FRAG",0) &&
            link_program(&region.programs[GROUND],source,"GROUND_VERT","GROUND_FRAG",cast) &&
            link_program(&region.programs[SKY],source,"SKY_VERT","SKY_FRAG",cast);
    if(cast) glDeleteShader(cast);
    SDL_free(source);
    SDL_free(lighting);
    const unsigned char white[4]={255,255,255,255};
    // A meadow with no roads, water or forest until a map is supplied.
    const unsigned char meadow[4]={0,128,0,20};
    region.white=image(1,1,white,true,false);
    region.ground=image(1,1,meadow,false,false);
    region.land[2]=1.f;
    glGenVertexArrays(1,&region.empty);
    glGenBuffers(2,region.instances);
    region.side=quality==0?1024:2048;
    glGenTextures(1,&region.depth);
    glBindTexture(GL_TEXTURE_2D,region.depth);
    glTexImage2D(GL_TEXTURE_2D,0,GL_DEPTH_COMPONENT24,region.side*2,region.side,0,GL_DEPTH_COMPONENT,GL_UNSIGNED_INT,NULL);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_MODE,GL_COMPARE_REF_TO_TEXTURE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_FUNC,GL_LEQUAL);
    GLint fbo;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&fbo);
    glGenFramebuffers(1,&region.target);
    glBindFramebuffer(GL_FRAMEBUFFER,region.target);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,region.depth,0);
    glDrawBuffer(GL_NONE);
    glReadBuffer(GL_NONE);
    ok=ok && glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
    glBindFramebuffer(GL_FRAMEBUFFER,(GLuint)fbo);
    region.bytes=(size_t)region.side*(size_t)region.side*2*4;
    if(ok && glGetError()==GL_NO_ERROR) return 0;
    regions_close();
    return -1;
}

static void free_kind(Kind *k) {
    for(int i=0;i<LODS;i++) {
        Part *p=&k->part[i];
        if(p->array) glDeleteVertexArrays(1,&p->array);
        if(p->vertices) glDeleteBuffers(1,&p->vertices);
        if(p->elements) glDeleteBuffers(1,&p->elements);
    }
    for(int i=0;i<2;i++) if(k->maps[i]) glDeleteTextures(1,&k->maps[i]);
    region.bytes-=k->bytes;
    *k=(Kind){0};
}

void regions_close(void) {
    if(!region.open) return;
    for(int i=0;i<SLOTS;i++) free_kind(&region.kinds[i]);
    for(int i=0;i<PROGRAMS;i++) if(region.programs[i].id) {
        prop_forget_receiver(region.programs[i].id);
        glDeleteProgram(region.programs[i].id);
    }
    GLuint textures[]={region.white,region.ground,region.depth};
    glDeleteTextures(3,textures);
    glDeleteFramebuffers(1,&region.target);
    glDeleteVertexArrays(1,&region.empty);
    glDeleteBuffers(2,region.instances);
    memset(&region,0,sizeof region);
}
void px_region_close(void) { regions_close(); }

// Runs on a worker. No GL call and no shared state, so a second one is safe.
// Halves images until they fit into MAX_MAP, then shrink times more.
int px_region_decode(const unsigned char *data,size_t n,int shrink,unsigned char *out,size_t room,int *size,size_t ns) {
    if(!data || !n || n>INT32_MAX || shrink<0 || shrink>4 || !out || !size || ns!=2) return -1;
    int w=0,h=0,channels=0;
    if(!stbi_info_from_memory(data,(int)n,&w,&h,&channels) || w<1 || h<1 || w>8192 || h>8192) return -1;
    unsigned char *pixels=stbi_load_from_memory(data,(int)n,&w,&h,&channels,4);
    if(!pixels) return -1;
    while(w>MAX_MAP || h>MAX_MAP || shrink-->0) {
        if(w==1 && h==1) break;
        int hw=w>1?w/2:1,hh=h>1?h/2:1;
        for(int y=0;y<hh;y++) for(int x=0;x<hw;x++) for(int c=0;c<4;c++) {
            int x1=w>1?2*x+1:x,y1=h>1?2*y+1:y;
            size_t a=(size_t)(h>1?2*y:y)*(size_t)w,b=(size_t)y1*(size_t)w;
            int x0=w>1?2*x:x;
            int sum=pixels[(a+(size_t)x0)*4+(size_t)c]+pixels[(a+(size_t)x1)*4+(size_t)c]
                   +pixels[(b+(size_t)x0)*4+(size_t)c]+pixels[(b+(size_t)x1)*4+(size_t)c];
            pixels[((size_t)y*(size_t)hw+(size_t)x)*4+(size_t)c]=(unsigned char)((sum+2)/4);
        }
        w=hw; h=hh;
    }
    size_t bytes=(size_t)w*(size_t)h*4;
    if(bytes>room) { stbi_image_free(pixels); return -1; }
    memcpy(out,pixels,bytes);
    stbi_image_free(pixels);
    size[0]=w; size[1]=h;
    return 0;
}

int px_region_ground(const unsigned char *pixels,size_t n,int side,const float *place,size_t np) {
    if(!region.open || !pixels || side<1 || side>1024 || n!=(size_t)side*(size_t)side*4 || !place || np!=4 ||
       !(place[2]>=1.f) || !isfinite(place[0]+place[1]+place[2]+place[3])) return -1;
    glDeleteTextures(1,&region.ground);
    region.ground=image(side,side,pixels,false,false);
    glGenerateMipmap(GL_TEXTURE_2D);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    memcpy(region.land,place,sizeof region.land);
    region.bytes+=n*4/3;
    return glGetError()==GL_NO_ERROR?0:-1;
}

int px_region_mesh(int slot,int lod,const float *v,size_t nv,const unsigned *tri,size_t nt) {
    if(!region.open || (unsigned)slot>=SLOTS || (unsigned)lod>=LODS || !v || !tri || !nv || nv%8 || !nt || nt%3 ||
       nv>65536u*8*8 || nt>INT32_MAX) return -1;
    for(size_t i=0;i<nt;i++) if(tri[i]>=nv/8) return -1;
    Kind *k=&region.kinds[slot];
    Part *p=&k->part[lod];
    if(k->ready || p->array) return -1;
    glGenVertexArrays(1,&p->array);
    glGenBuffers(1,&p->vertices);
    glGenBuffers(1,&p->elements);
    glBindVertexArray(p->array);
    glBindBuffer(GL_ARRAY_BUFFER,p->vertices);
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(nv*sizeof *v),v,GL_STATIC_DRAW);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,p->elements);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER,(GLsizeiptr)(nt*sizeof *tri),tri,GL_STATIC_DRAW);
    const int size[]={3,3,2},offset[]={0,12,24};
    for(GLuint i=0;i<3;i++) {
        glEnableVertexAttribArray(i);
        glVertexAttribPointer(i,size[i],GL_FLOAT,GL_FALSE,32,(const void *)(intptr_t)offset[i]);
    }
    for(GLuint i=3;i<6;i++) { glEnableVertexAttribArray(i); glVertexAttribDivisor(i,1); }
    glBindVertexArray(0);
    p->count=(GLsizei)nt;
    p->bytes=nv*sizeof *v+nt*sizeof *tri;
    k->bytes+=p->bytes;
    region.bytes+=p->bytes;
    return glGetError()==GL_NO_ERROR?0:-1;
}

int px_region_texture(int slot,int which,int w,int h) {
    if(!region.open || (unsigned)slot>=SLOTS || (unsigned)which>1 || w<1 || h<1 || w>MAX_MAP || h>MAX_MAP) return -1;
    Kind *k=&region.kinds[slot];
    if(k->ready || k->maps[which]) return -1;
    k->maps[which]=image(w,h,NULL,true,which==0);
    k->side[which][0]=w; k->side[which][1]=h;
    size_t bytes=(size_t)w*(size_t)h*16/3;
    k->bytes+=bytes;
    region.bytes+=bytes;
    return glGetError()==GL_NO_ERROR?0:-1;
}

// A band of rows. The caller spreads a large image over several frames.
int px_region_rows(int slot,int which,int first,int rows,const unsigned char *pixels,size_t n) {
    if(!region.open || (unsigned)slot>=SLOTS || (unsigned)which>1 || !pixels) return -1;
    Kind *k=&region.kinds[slot];
    int w=k->side[which][0],h=k->side[which][1];
    if(!k->maps[which] || first<0 || rows<1 || first>h-rows || n!=(size_t)w*(size_t)rows*4) return -1;
    glBindTexture(GL_TEXTURE_2D,k->maps[which]);
    glTexSubImage2D(GL_TEXTURE_2D,0,0,first,w,rows,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
    return glGetError()==GL_NO_ERROR?0:-1;
}

int px_region_ready(int slot,const float *factors,size_t n) {
    if(!region.open || (unsigned)slot>=SLOTS || !factors || n!=11) return -1;
    Kind *k=&region.kinds[slot];
    for(int i=0;i<LODS;i++) if(!k->part[i].count) return -1;
    for(int i=0;i<2;i++) if(k->maps[i]) {
        glBindTexture(GL_TEXTURE_2D,k->maps[i]);
        glGenerateMipmap(GL_TEXTURE_2D);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    }
    memcpy(k->factors,factors,sizeof k->factors);
    k->ready=true;
    return glGetError()==GL_NO_ERROR?0:-1;
}

int px_region_drop(int slot) {
    if(!region.open || (unsigned)slot>=SLOTS) return -1;
    free_kind(&region.kinds[slot]);
    return 0;
}

static bool batches(int which,const float *data,size_t n,const unsigned *runs,size_t nr) {
    if(nr!=BATCHES*2 || !runs || n%FLOATS || (!data && n)) return false;
    size_t next=0;
    for(int i=0;i<BATCHES;i++) {
        if(runs[i*2]!=next || (runs[i*2+1] && !region.kinds[i/LODS].ready)) return false;
        next+=runs[i*2+1];
    }
    if(next*FLOATS!=n) return false;
    memcpy(region.runs[which],runs,sizeof region.runs[which]);
    glBindBuffer(GL_ARRAY_BUFFER,region.instances[which]);
    // A fresh store each time, so the driver never waits for the last frame.
    size_t bytes=n*sizeof *data;
    if(bytes>region.capacity[which]) {
        size_t grown=bytes*3/2;
        region.bytes+=grown-region.capacity[which];
        region.capacity[which]=grown;
    }
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)region.capacity[which],NULL,GL_STREAM_DRAW);
    if(bytes) glBufferSubData(GL_ARRAY_BUFFER,0,(GLsizeiptr)bytes,data);
    return true;
}

/// What the next px_draw shows. An empty list of shadow runs keeps the last map.
int px_region_frame(const float *shown,size_t n,const unsigned *runs,size_t nr,const float *cast,size_t nc,
                    const unsigned *cast_runs,size_t ncr,const float *lights,size_t nl) {
    if(!region.open || !lights || nl!=32 || !batches(0,shown,n,runs,nr)) return -1;
    if(ncr) {
        if(!batches(1,cast,nc,cast_runs,ncr)) return -1;
        memcpy(region.lights,lights,sizeof region.lights);
        region.cast=true;
    }
    return glGetError()==GL_NO_ERROR?0:-1;
}

void px_region_stats(unsigned *out,size_t n) {
    if(!out || n!=3) return;
    out[0]=(unsigned)(region.bytes/1024);
    out[1]=region.draws;
    out[2]=region.triangles;
}

static void draw_batches(int which,const Program *p,bool textured) {
    glBindBuffer(GL_ARRAY_BUFFER,region.instances[which]);
    for(int i=0;i<BATCHES;i++) {
        unsigned first=region.runs[which][i*2],count=region.runs[which][i*2+1];
        if(!count) continue;
        Kind *k=&region.kinds[i/LODS];
        Part *part=&k->part[i%LODS];
        if(!k->ready) continue;     // dropped since the shadow list was built
        glBindVertexArray(part->array);
        glBindBuffer(GL_ARRAY_BUFFER,region.instances[which]);
        glVertexAttribPointer(3,4,GL_FLOAT,GL_FALSE,STRIDE,(const void *)(uintptr_t)(first*STRIDE));
        glVertexAttribPointer(4,4,GL_FLOAT,GL_FALSE,STRIDE,(const void *)(uintptr_t)(first*STRIDE+16));
        glVertexAttribPointer(5,2,GL_FLOAT,GL_FALSE,STRIDE,(const void *)(uintptr_t)(first*STRIDE+32));
        if(textured) {
            glActiveTexture(GL_TEXTURE0);
            glBindTexture(GL_TEXTURE_2D,k->maps[0]?k->maps[0]:region.white);
            glActiveTexture(GL_TEXTURE1);
            glBindTexture(GL_TEXTURE_2D,k->maps[1]?k->maps[1]:region.white);
            glUniform4fv(p->tint,1,k->factors);
            float gloss[4]={k->factors[4],k->factors[5],k->factors[7],0.f};
            glUniform4fv(p->gloss,1,gloss);
        }
        glDrawElementsInstanced(GL_TRIANGLES,part->count,GL_UNSIGNED_INT,NULL,(GLsizei)count);
        region.draws++;
        region.triangles+=(unsigned)part->count/3*count;
    }
}

void regions_shade(int on,int lights,int land) {
    if(on>=0) glUniform1i(on,region.open);
    if(!region.open || (lights<0 && land<0)) return;
    if(lights>=0) glUniformMatrix4fv(lights,2,GL_FALSE,region.lights[0]);
    if(land>=0) glUniform4fv(land,1,region.land);
    glActiveTexture(GL_TEXTURE0+LAND_SHADOW);
    glBindTexture(GL_TEXTURE_2D,region.depth);
    glActiveTexture(GL_TEXTURE0+LAND_MAP);
    glBindTexture(GL_TEXTURE_2D,region.ground);
    glActiveTexture(GL_TEXTURE0);
}

static void common(const Program *p,const float *eye,const float *look,const float *camera) {
    glUseProgram(p->id);
    if(p->eye>=0) glUniform3fv(p->eye,1,eye);
    if(p->land>=0) glUniform4fv(p->land,1,region.land);
    if(p->camera>=0) glUniformMatrix4fv(p->camera,1,GL_FALSE,camera);
    if(!look) return;
    if(p->look>=0) glUniform4fv(p->look,24,look);
    if(p->lights>=0) {
        int count;
        const float *lights=prop_lit(&count);
        glUniform1i(p->lights,count);
        if(count) glUniform4fv(p->light,count*3,lights);
    }
    prop_receiver(p->id);
}

int regions_draw(const float *pose,const float *look,float lens,int w,int h) {
    if(!region.open || !pose || !look || !(lens>0.f) || w<1 || h<1) return -1;
    float s=sinf(pose[3]),c=cosf(pose[3]),p=sinf(pose[4]),q=cosf(pose[4]);
    const float right[3]={c,0,s},up[3]={-p*s,q,p*c},ahead[3]={s*q,p,-c*q};
    float tx=lens*(float)w/(float)h,ty=lens;
    // The projection of prop.vert as a matrix, applied after the eye.
    float camera[16];
    for(int i=0;i<3;i++) {
        camera[i*4]=right[i]/tx;
        camera[i*4+1]=up[i]/ty;
        camera[i*4+2]=ahead[i]*1.00002f;
        camera[i*4+3]=ahead[i];
    }
    camera[12]=camera[13]=camera[15]=0.f; camera[14]=-.20f;
    region.draws=region.triangles=0;
    if(region.cast) {
        region.cast=false;
        GLint fbo,view[4];
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&fbo);
        glGetIntegerv(GL_VIEWPORT,view);
        glBindFramebuffer(GL_FRAMEBUFFER,region.target);
        glDepthMask(GL_TRUE);
        glEnable(GL_DEPTH_TEST);
        glDepthFunc(GL_LESS);
        glViewport(0,0,region.side*2,region.side);
        glClear(GL_DEPTH_BUFFER_BIT);
        glEnable(GL_POLYGON_OFFSET_FILL);
        glPolygonOffset(1.75f,3.f);
        const float origin[3]={0};
        for(int i=0;i<2;i++) {
            glViewport(region.side*i,0,region.side,region.side);
            // The clip volume ends at the tile, so neither cascade bleeds.
            common(&region.programs[DEPTH],origin,NULL,region.lights[i]);
            draw_batches(1,&region.programs[DEPTH],false);
        }
        glDisable(GL_POLYGON_OFFSET_FILL);
        glBindFramebuffer(GL_FRAMEBUFFER,(GLuint)fbo);
        glViewport(view[0],view[1],view[2],view[3]);
    }
    glDisable(GL_BLEND);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LESS);
    glDepthMask(GL_TRUE);
    glClear(GL_DEPTH_BUFFER_BIT);
    common(&region.programs[OBJECT],pose,look,camera);
    draw_batches(0,&region.programs[OBJECT],true);
    glBindVertexArray(region.empty);
    common(&region.programs[GROUND],pose,look,camera);
    glDrawArrays(GL_TRIANGLE_STRIP,0,4);
    glDepthFunc(GL_LEQUAL);
    common(&region.programs[SKY],pose,look,camera);
    float rays[9];
    for(int i=0;i<3;i++) { rays[i]=right[i]*tx; rays[3+i]=up[i]*ty; rays[6+i]=ahead[i]; }
    glUniformMatrix3fv(region.programs[SKY].rays,1,GL_FALSE,rays);
    glDrawArrays(GL_TRIANGLES,0,3);
    glDepthFunc(GL_LESS);
    glDisable(GL_DEPTH_TEST);
    glBindVertexArray(0);
    glActiveTexture(GL_TEXTURE0);
    glUseProgram(0);
    return glGetError()==GL_NO_ERROR?0:-1;
}
