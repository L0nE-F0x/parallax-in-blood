// A single context-local vertex stream for text, icons, shapes and maps.
// Geometry is measured in device pixels so stroke coverage stays stable
// across DPI scales. A batch ends only at a texture change or capacity.
#include "ui.h"
#include "gl_api.h"
#include <math.h>
#include <stdint.h>
#include <stdio.h>

typedef struct {
    uint16_t x,y;
    uint8_t w,h;
    int8_t left,top;
    uint16_t advance;
} Glyph;
#include "ui_font.h"

typedef struct {
    float x,y,u,v;
    float hw,hh,radius,stroke;
    uint8_t rgba[4];
} Vertex;

typedef struct {
    GLint program, vao, vbo, target, viewport[4], polygon[2];
    GLint active, texture, src, dst, src_a, dst_a, eq, eq_a;
    GLboolean blend, depth, cull, scissor, stencil;
    GLfloat clear[4];
} SavedGL;

enum { CAPACITY = 6 * 2048 };
typedef struct {
    GLuint program, vao, buffer, atlas, fbo, texture, title;
    GLint projection;
    int count;
    float scale;
    bool active, tried_title;
    SavedGL saved;
} UiState;
static UiState ui;
static Vertex vertices[CAPACITY];

void ui_close(void) {
    if (ui.active) ui_end();
    if (ui.fbo) glDeleteFramebuffers(1,&ui.fbo);
    if (ui.atlas) glDeleteTextures(1,&ui.atlas);
    if (ui.title) glDeleteTextures(1,&ui.title);
    if (ui.buffer) glDeleteBuffers(1,&ui.buffer);
    if (ui.vao) glDeleteVertexArrays(1,&ui.vao);
    if (ui.program) glDeleteProgram(ui.program);
    ui=(UiState){0};
}

bool ui_init(unsigned (*load_program)(const char *, const char *)) {
    if (ui.program || !load_program) return false;
    char path[4096];
    const char *base=SDL_GetBasePath();
    if (!base || snprintf(path,sizeof(path),"%s../shaders/ui_font.bin",base)>=(int)sizeof(path))
        return false;
    size_t bytes=0;
    void *pixels=SDL_LoadFile(path,&bytes);
    if (!pixels || bytes!=FONT_W*FONT_H) {
        fprintf(stderr,"Parallax | missing or invalid UI atlas %s\n",path);
        SDL_free(pixels);
        return false;
    }
    ui.program=load_program("ui.vert","ui.frag");
    if (!ui.program) {
        SDL_free(pixels);
        return false;
    }
    ui.projection=glGetUniformLocation(ui.program,"projection");
    glGenFramebuffers(1,&ui.fbo);
    glGenTextures(1,&ui.atlas);
    glBindTexture(GL_TEXTURE_2D,ui.atlas);
    glTexImage2D(GL_TEXTURE_2D,0,GL_R8,FONT_W,FONT_H,0,GL_RED,GL_UNSIGNED_BYTE,pixels);
    SDL_free(pixels);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAX_LEVEL,2);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glGenerateMipmap(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D,0);
    glGenVertexArrays(1,&ui.vao);
    glBindVertexArray(ui.vao);
    glGenBuffers(1,&ui.buffer);
    glBindBuffer(GL_ARRAY_BUFFER,ui.buffer);
    glVertexAttribPointer(0,2,GL_FLOAT,GL_FALSE,sizeof(Vertex),NULL);
    glVertexAttribPointer(1,2,GL_FLOAT,GL_FALSE,sizeof(Vertex),(void *)offsetof(Vertex,u));
    glVertexAttribPointer(2,4,GL_FLOAT,GL_FALSE,sizeof(Vertex),(void *)offsetof(Vertex,hw));
    glVertexAttribPointer(3,4,GL_UNSIGNED_BYTE,GL_TRUE,sizeof(Vertex),(void *)offsetof(Vertex,rgba));
    for (int i=0;i<4;i++) glEnableVertexAttribArray(i);
    glBindVertexArray(0);
    glBindBuffer(GL_ARRAY_BUFFER,0);
    if (glGetError()!=GL_NO_ERROR || !ui.fbo || ui.projection<0) {
        ui_close();
        return false;
    }
    return true;
}

static void flush(void) {
    if (!ui.count) return;
    glBindTexture(GL_TEXTURE_2D,ui.texture);
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(ui.count*sizeof(Vertex)),vertices,GL_STREAM_DRAW);
    glDrawArrays(GL_TRIANGLES,0,ui.count);
    ui.count=0;
}

static void enable_if(GLenum state, GLboolean on) {
    if (on) glEnable(state); else glDisable(state);
}

void ui_end(void) {
    if (!ui.active) return;
    flush();
    SavedGL *s=&ui.saved;
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER,s->target);
    glViewport(s->viewport[0],s->viewport[1],s->viewport[2],s->viewport[3]);
    glUseProgram(s->program);
    glBindVertexArray(s->vao);
    glBindBuffer(GL_ARRAY_BUFFER,s->vbo);
    glBindTexture(GL_TEXTURE_2D,s->texture);
    glActiveTexture(s->active);
    glPolygonMode(GL_FRONT_AND_BACK,s->polygon[0]);
    glBlendFuncSeparate(s->src,s->dst,s->src_a,s->dst_a);
    glBlendEquationSeparate(s->eq,s->eq_a);
    glClearColor(s->clear[0],s->clear[1],s->clear[2],s->clear[3]);
    enable_if(GL_BLEND,s->blend);
    enable_if(GL_DEPTH_TEST,s->depth);
    enable_if(GL_CULL_FACE,s->cull);
    enable_if(GL_SCISSOR_TEST,s->scissor);
    enable_if(GL_STENCIL_TEST,s->stencil);
    ui.active=false;
}

static bool begin(unsigned target,int w,int h,float scale,bool clear) {
    if (!ui.program || ui.active || w<1 || h<1 || !(scale>0) || !isfinite(scale)) return false;
    SavedGL *s=&ui.saved;
    glGetIntegerv(GL_CURRENT_PROGRAM,&s->program);
    glGetIntegerv(GL_VERTEX_ARRAY_BINDING,&s->vao);
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING,&s->vbo);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&s->target);
    glGetIntegerv(GL_VIEWPORT,s->viewport);
    glGetIntegerv(GL_POLYGON_MODE,s->polygon);
    glGetIntegerv(GL_ACTIVE_TEXTURE,&s->active);
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_TEXTURE_BINDING_2D,&s->texture);
    glGetIntegerv(GL_BLEND_SRC_RGB,&s->src);
    glGetIntegerv(GL_BLEND_DST_RGB,&s->dst);
    glGetIntegerv(GL_BLEND_SRC_ALPHA,&s->src_a);
    glGetIntegerv(GL_BLEND_DST_ALPHA,&s->dst_a);
    glGetIntegerv(GL_BLEND_EQUATION_RGB,&s->eq);
    glGetIntegerv(GL_BLEND_EQUATION_ALPHA,&s->eq_a);
    glGetFloatv(GL_COLOR_CLEAR_VALUE,s->clear);
    s->blend=glIsEnabled(GL_BLEND);
    s->depth=glIsEnabled(GL_DEPTH_TEST);
    s->cull=glIsEnabled(GL_CULL_FACE);
    s->scissor=glIsEnabled(GL_SCISSOR_TEST);
    s->stencil=glIsEnabled(GL_STENCIL_TEST);
    ui.active=true;
    ui.scale=scale;
    ui.texture=ui.atlas;
    if (target) {
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,ui.fbo);
        glFramebufferTexture2D(GL_DRAW_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,target,0);
        if (glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER)!=GL_FRAMEBUFFER_COMPLETE) {
            ui_end();
            return false;
        }
    }
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_CULL_FACE);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_STENCIL_TEST);
    glEnable(GL_BLEND);
    glBlendEquationSeparate(GL_FUNC_ADD,GL_FUNC_ADD);
    glBlendFunc(GL_ONE,GL_ONE_MINUS_SRC_ALPHA);
    glPolygonMode(GL_FRONT_AND_BACK,GL_FILL);
    glUseProgram(ui.program);
    glBindVertexArray(ui.vao);
    glBindBuffer(GL_ARRAY_BUFFER,ui.buffer);
    glViewport(0,0,w,h);
    glUniform2f(ui.projection,2.f/w,(target?2.f:-2.f)/h);
    if (clear) {
        glClearColor(0,0,0,0);
        glClear(GL_COLOR_BUFFER_BIT);
    }
    return true;
}

bool ui_begin(int w,int h,float scale) {
    return begin(0,w,h,scale,false);
}

bool ui_begin_texture(unsigned target,int w,int h,float scale,bool clear) {
    return target && begin(target,w,h,scale,clear);
}

static Vertex point(float x,float y,unsigned color) {
    return (Vertex){.x=x,.y=y,.hw=-3,.rgba={color>>24,color>>16,color>>8,color}};
}

static void quad(Vertex a,Vertex b,Vertex c,Vertex d,GLuint tex) {
    if (ui.count+6>CAPACITY || ui.texture!=tex) flush();
    ui.texture=tex;
    Vertex *v=vertices+ui.count;
    v[0]=a; v[1]=b; v[2]=c; v[3]=a; v[4]=c; v[5]=d;
    ui.count+=6;
}

static void image(unsigned texture,float x,float y,float w,float h,
                  float u0,float v0,float u1,float v1,unsigned color,bool glyph) {
    Vertex a=point(x,y,color);
    a.hw=glyph?-1:-2;
    a.u=u0; a.v=v0;
    Vertex b=a, c=a, d=a;
    b.x=c.x=x+w; b.u=c.u=u1;
    c.y=d.y=y+h; c.v=d.v=v1;
    quad(a,b,c,d,texture);
}

void ui_image(unsigned texture,float x,float y,float w,float h) {
    if (!ui.active || !texture || !(w>0 && h>0)) return;
    image(texture,x*ui.scale,y*ui.scale,w*ui.scale,h*ui.scale,0,0,1,1,0xffffffff,false);
}

void ui_triangle(float x0,float y0,float x1,float y1,float x2,float y2,unsigned rgba) {
    if (!ui.active) return;
    if (ui.count+3>CAPACITY) flush();
    float s=ui.scale;
    vertices[ui.count++]=point(x0*s,y0*s,rgba);
    vertices[ui.count++]=point(x1*s,y1*s,rgba);
    vertices[ui.count++]=point(x2*s,y2*s,rgba);
}

// The extra pixel around a shape contains its outside antialiasing ramp.
static void box(float cx,float cy,float hw,float hh,float r,float stroke,
                float cs,float sn,unsigned color) {
    if (!ui.active || !(hw>0 && hh>0)) return;
    float pad=1.f+.5f*stroke;
    Vertex a=point(cx,cy,color);
    a.hw=hw; a.hh=hh; a.radius=fmaxf(0,fminf(r,fminf(hw,hh))); a.stroke=stroke;
    Vertex v[4]={a,a,a,a};
    for (int i=0;i<4;i++) {
        float u=(i==1 || i==2)?hw+pad:-hw-pad;
        float t=(i>=2)?hh+pad:-hh-pad;
        v[i].u=u; v[i].v=t;
        v[i].x+=cs*u-sn*t; v[i].y+=sn*u+cs*t;
    }
    quad(v[0],v[1],v[2],v[3],ui.texture);
}

void ui_rect(float x,float y,float w,float h,float radius,unsigned color) {
    float s=ui.scale;
    box((x+w*.5f)*s,(y+h*.5f)*s,w*s*.5f,h*s*.5f,radius*s,0,1,0,color);
}

void ui_outline(float x,float y,float w,float h,float radius,float stroke,unsigned color) {
    if (!(stroke>0)) return;
    float s=ui.scale;
    box((x+w*.5f)*s,(y+h*.5f)*s,w*s*.5f,h*s*.5f,radius*s,stroke*s,1,0,color);
}

void ui_line(float x1,float y1,float x2,float y2,float width,unsigned color) {
    if (!(width>0)) return;
    float s=ui.scale, r=.5f*width*s;
    float dx=x2-x1,dy=y2-y1,len=hypotf(dx,dy);
    box(.5f*(x1+x2)*s,.5f*(y1+y2)*s,.5f*len*s+r,r,r,0,
        len>0?dx/len:1,len>0?dy/len:0,color);
}

static const Glyph *next_glyph(UiFont face,const char **text) {
    // SDL consumes one invalid sequence at a time. Unsupported characters
    // have a visible, measurable fallback even when supplied by a project.
    uint32_t cp=SDL_StepUTF8(text,NULL);
    unsigned index='?'-32;
    if (cp>=32 && cp<=126) index=cp-32;
    else if (cp>=160 && cp<=255) index=95+cp-160;
    else for (unsigned i=0;i<sizeof(extra_codes)/sizeof(extra_codes[0]);i++) {
        if (cp==extra_codes[i]) { index=191+i; break; }
    }
    return &glyphs[face][index];
}

float ui_measure(UiFont face,float size,const char *text) {
    if (!text || (unsigned)face>UI_MONO_BOLD || !(size>0)) return 0;
    float width=0;
    while (*text) width+=next_glyph(face,&text)->advance;
    return width*size/(16*FONT_EM);
}

void ui_label(UiFont face,float x,float baseline,float size,unsigned color,const char *text) {
    if (!ui.active || !text || (unsigned)face>UI_MONO_BOLD || !(size>0)) return;
    float scale=ui.scale*size/FONT_EM;
    float pen=ui.scale*x;
    float y=roundf(ui.scale*baseline);
    while (*text) {
        const Glyph *g=next_glyph(face,&text);
        if (g->w && g->h) {
            float left=pen+(g->left-2)*scale;
            float top=y+(g->top-2)*scale;
            image(ui.atlas,left,top,(g->w+4)*scale,(g->h+4)*scale,
                  (g->x-2.f)/FONT_W,(g->y-2.f)/FONT_H,(g->x+g->w+2.f)/FONT_W,
                  (g->y+g->h+2.f)/FONT_H,color,true);
        }
        pen+=g->advance*scale/16;
    }
}

// One optional mask per context. The editor and player never load it unless
// they actually draw the welcome heading. Reuse the normal glyph shader so
// the palette and premultiplied alpha match the adjacent text.
static void load_title(void) {
    ui.tried_title=true;
    char path[4096];
    const char *base=SDL_GetBasePath();
    SDL_PathInfo info;
    if (!base || snprintf(path,sizeof path,"%s../shaders/title.bin",base)>=(int)sizeof path ||
        !SDL_GetPathInfo(path,&info) || info.type!=SDL_PATHTYPE_FILE ||
        info.size!=UI_TITLE_W*UI_TITLE_H) return;
    size_t bytes;
    void *pixels=SDL_LoadFile(path,&bytes);
    if (!pixels || bytes!=info.size) { SDL_free(pixels); return; }
    GLint old,row;
    glGetIntegerv(GL_TEXTURE_BINDING_2D,&old);
    glGetIntegerv(GL_UNPACK_ROW_LENGTH,&row);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,0);
    glGenTextures(1,&ui.title);
    glBindTexture(GL_TEXTURE_2D,ui.title);
    glTexImage2D(GL_TEXTURE_2D,0,GL_R8,UI_TITLE_W,UI_TITLE_H,0,GL_RED,GL_UNSIGNED_BYTE,pixels);
    SDL_free(pixels);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAX_LEVEL,2);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glGenerateMipmap(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D,(GLuint)old);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,row);
}

void ui_heading(float x,float baseline,float size,unsigned color,const char *text) {
    if (!ui.active || !text || !(size>0) || !isfinite(size)) return;
    if (size*ui.scale>FONT_EM && !SDL_strcmp(text,UI_TITLE_TEXT)) {
        if (!ui.tried_title) load_title();
        if (ui.title) {
            float ratio=ui.scale*size/UI_TITLE_EM;
            image(ui.title,ui.scale*x+UI_TITLE_LEFT*ratio,roundf(ui.scale*baseline)+UI_TITLE_TOP*ratio,
                  UI_TITLE_W*ratio,UI_TITLE_H*ratio,0,0,1,1,color,true);
            return;
        }
    }
    ui_label(UI_BOLD,x,baseline,size,color,text);
}

void ui_text(float x,float y,float size,unsigned rgba,const char *text) {
    ui_label(UI_SANS,x,y+size*.82f,size,rgba,text);
}

float ui_width(float size,const char *text) {
    return ui_measure(UI_SANS,size,text);
}
