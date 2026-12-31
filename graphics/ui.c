// A single context-local vertex stream for text, icons, shapes and maps.
// Geometry is measured in device pixels so stroke coverage stays stable
// across DPI scales. Texture changes, clipping and capacity end a batch.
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

// Studio metrics and pixels travel together. Players carry only the original
// atlas, even when built from the same native host as Studio.
enum { STUDIO_W=2048, STUDIO_H=1024, STUDIO_CHARS=191, DISPLAY_EM=96 };
static Glyph studio_glyphs[3][STUDIO_CHARS];
// The font of the game that runs: texts, then titles and numbers.
static Glyph game_glyphs[2][FONT_CHARS];
static GLuint game_atlas;
static int game_high;
static bool game_fonts;
_Static_assert(sizeof(Glyph)==10 && FONT_EM==48, "See build_studio_font.py");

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
    GLuint program, vao, buffer, atlas, fbo, texture, title, studio_atlas;
    GLint projection;
    int count, width, height;
    GLint original_clip[4];
    bool to_texture, clipped;
    float scale;
    bool active, tried_title, tried_studio, studio;
    SavedGL saved;
} UiState;
static UiState ui;
static Vertex vertices[CAPACITY];

void ui_close(void) {
    if (ui.active) ui_end();
    if (ui.fbo) glDeleteFramebuffers(1,&ui.fbo);
    if (ui.atlas) glDeleteTextures(1,&ui.atlas);
    if (ui.title) glDeleteTextures(1,&ui.title);
    if (ui.studio_atlas) glDeleteTextures(1,&ui.studio_atlas);
    if (game_atlas) glDeleteTextures(1,&game_atlas);
    game_atlas=0;
    game_fonts=false;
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

// Flush on each edge of a scrolling viewport. Texture row zero corresponds
// to the top of the UI, while the window's framebuffer starts at the bottom.
void ui_clip_rows(float top,float bottom) {
    if (!ui.active) return;
    flush();
    if (!ui.clipped) {
        glGetIntegerv(GL_SCISSOR_BOX,ui.original_clip);
        glEnable(GL_SCISSOR_TEST);
        ui.clipped=true;
    }
    int a=(int)ceilf(fminf(ui.height,fmaxf(0,top*ui.scale)));
    int b=(int)floorf(fminf(ui.height,fmaxf(0,bottom*ui.scale)));
    if (b<a) b=a;
    glScissor(0,ui.to_texture?a:ui.height-b,ui.width,b-a);
}

void ui_unclip(void) {
    if (!ui.clipped) return;
    flush();
    const GLint *box=ui.original_clip;
    glScissor(box[0],box[1],box[2],box[3]);
    glDisable(GL_SCISSOR_TEST);
    ui.clipped=false;
}

void ui_end(void) {
    if (!ui.active) return;
    ui_unclip();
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
    ui.width=w;
    ui.height=h;
    ui.to_texture=target!=0;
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

static void smooth_image(unsigned texture,float x,float y,float w,float h,float u0,float v0,float u1,float v1) {
    if (!ui.active || !texture || !(w>0 && h>0)) return;
    float k=ui.scale;
    Vertex a=point(x*k,y*k,0xffffffff);
    a.hw=-6; a.u=u0; a.v=v0;
    Vertex b=a, c=a, d=a;
    b.x=c.x=(x+w)*k; b.u=c.u=u1;
    c.y=d.y=(y+h)*k; c.v=d.v=v1;
    quad(a,b,c,d,texture);
}
void ui_art(unsigned texture,float x,float y,float w,float h) { smooth_image(texture,x,y,w,h,0,0,1,1); }
void ui_capsule(unsigned texture,float x,float y,float w,float h) {
    if(w<=h || w*34==h*112) { ui_art(texture,x,y,w,h); return; }
    const float edge=h*.5f, u=17.f/112.f;
    smooth_image(texture,x,y,edge,h,0,0,u,1);
    smooth_image(texture,x+edge,y,w-h,h,u,0,1-u,1);
    smooth_image(texture,x+w-edge,y,edge,h,1-u,0,1,1);
}
// Drawn by GL, so its first row is at the bottom.
void ui_picture(unsigned texture,float x,float y,float w,float h) { smooth_image(texture,x,y,w,h,0,1,1,0); }
void ui_part(unsigned texture,float x,float y,float w,float h,float u,float v,float uw,float vh) {
    // Every part is 16:9. Cut away what the box has no room for.
    float across=fminf(1.f,w/h*9.f/16.f),down=fminf(1.f,h/w*16.f/9.f);
    u+=uw*(1-across)*.5f; v+=vh*(1-down)*.5f;
    smooth_image(texture,x,y,w,h,u,v,u+uw*across,v+vh*down);
}

void ui_shade(float x,float y,float w,float h,bool border,unsigned rgba) {
    if (!ui.active || !(w>0 && h>0)) return;
    float s=ui.scale;
    Vertex a=point(x*s,y*s,rgba);
    a.hw=border?-4:-5;
    a.u=a.v=-1;
    Vertex b=a, c=a, d=a;
    b.x=c.x=(x+w)*s; b.u=c.u=1;
    c.y=d.y=(y+h)*s; c.v=d.v=1;
    quad(a,b,c,d,ui.texture);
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

typedef enum { SHEET, STUDIO_SHEET, GAME_SHEET } Sheet;

static const Glyph *next_glyph(UiFont face,const char **text,Sheet *sheet) {
    // SDL consumes one invalid sequence at a time. Unsupported characters
    // have a visible, measurable fallback even when supplied by a project.
    uint32_t cp=SDL_StepUTF8(text,NULL);
    if (face==UI_DISPLAY && cp>='a' && cp<='z') cp-=32;
    unsigned index='?'-32;
    if (cp>=32 && cp<=126) index=cp-32;
    else if (cp>=160 && cp<=255) index=95+cp-160;
    else for (unsigned i=0;i<sizeof(extra_codes)/sizeof(extra_codes[0]);i++) {
        if (cp==extra_codes[i]) { index=191+i; break; }
    }
    *sheet=SHEET;
    if (game_fonts && (face==UI_SANS || face==UI_BOLD)) {
        *sheet=GAME_SHEET;
        return &game_glyphs[face][index];
    }
    if (ui.studio && index<STUDIO_CHARS && (face==UI_SANS || face==UI_BOLD || face==UI_DISPLAY)) *sheet=STUDIO_SHEET;
    if (*sheet==STUDIO_SHEET) return &studio_glyphs[face==UI_DISPLAY?2:face][index];
    return &glyphs[face==UI_DISPLAY?UI_BOLD:face][index];
}

float ui_measure(UiFont face,float size,const char *text) {
    if (!text || (unsigned)face>UI_DISPLAY || !(size>0)) return 0;
    float width=0;
    Sheet sheet;
    while (*text) width+=next_glyph(face,&text,&sheet)->advance;
    return width*size/(16*FONT_EM);
}

void ui_label(UiFont face,float x,float baseline,float size,unsigned color,const char *text) {
    if (!ui.active || !text || (unsigned)face>UI_DISPLAY || !(size>0)) return;
    float em=ui.scale*size/FONT_EM;
    float pen=ui.scale*x;
    float y=roundf(ui.scale*baseline);
    while (*text) {
        Sheet sheet;
        const Glyph *g=next_glyph(face,&text,&sheet);
        if (g->w && g->h) {
            float scale=sheet==STUDIO_SHEET && face==UI_DISPLAY?ui.scale*size/DISPLAY_EM:em;
            float w=sheet==STUDIO_SHEET?STUDIO_W:FONT_W, h=sheet==STUDIO_SHEET?STUDIO_H:sheet==GAME_SHEET?game_high:FONT_H;
            float left=pen+(g->left-2)*scale;
            float top=y+(g->top-2)*scale;
            image(sheet==STUDIO_SHEET?ui.studio_atlas:sheet==GAME_SHEET?game_atlas:ui.atlas,left,top,(g->w+4)*scale,(g->h+4)*scale,
                  (g->x-2.f)/w,(g->y-2.f)/h,(g->x+g->w+2.f)/w,(g->y+g->h+2.f)/h,color,true);
        }
        pen+=g->advance*em/16;
    }
}

static void *read_mask(const char *name,size_t expected) {
    char path[4096];
    const char *base=SDL_GetBasePath();
    SDL_PathInfo info;
    if (!base || snprintf(path,sizeof path,"%s../shaders/%s",base,name)>=(int)sizeof path ||
        !SDL_GetPathInfo(path,&info) || info.type!=SDL_PATHTYPE_FILE ||
        info.size!=expected) return NULL;
    SDL_IOStream *file=SDL_IOFromFile(path,"rb");
    if (!file) return NULL;
    void *data=SDL_malloc(expected);
    if (data && SDL_ReadIO(file,data,expected)!=expected) { SDL_free(data); data=NULL; }
    SDL_CloseIO(file);
    return data;
}

static GLuint upload_mask(int w,int h,const void *pixels) {
    GLuint texture=0;
    glGenTextures(1,&texture);
    if (!texture) return 0;
    // A lazy load can interrupt another uploader. Never interpret these
    // client bytes as an offset in its transfer buffer or skip any rows.
    GLint old,row,skip_rows,skip_pixels,buffer,uploaded=0;
    glGetIntegerv(GL_TEXTURE_BINDING_2D,&old);
    glGetIntegerv(GL_UNPACK_ROW_LENGTH,&row);
    glGetIntegerv(GL_UNPACK_SKIP_ROWS,&skip_rows);
    glGetIntegerv(GL_UNPACK_SKIP_PIXELS,&skip_pixels);
    glGetIntegerv(GL_PIXEL_UNPACK_BUFFER_BINDING,&buffer);
    glBindBuffer(GL_PIXEL_UNPACK_BUFFER,0);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,0);
    glPixelStorei(GL_UNPACK_SKIP_ROWS,0);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS,0);
    glBindTexture(GL_TEXTURE_2D,texture);
    glTexImage2D(GL_TEXTURE_2D,0,GL_R8,w,h,0,GL_RED,GL_UNSIGNED_BYTE,pixels);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAX_LEVEL,2);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glGetTexLevelParameteriv(GL_TEXTURE_2D,0,GL_TEXTURE_WIDTH,&uploaded);
    if (uploaded==w) glGenerateMipmap(GL_TEXTURE_2D);
    else { glDeleteTextures(1,&texture); texture=0; }
    glBindTexture(GL_TEXTURE_2D,(GLuint)old);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,row);
    glPixelStorei(GL_UNPACK_SKIP_ROWS,skip_rows);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS,skip_pixels);
    glBindBuffer(GL_PIXEL_UNPACK_BUFFER,(GLuint)buffer);
    return texture;
}

// One optional mask per context, only for the welcome heading.
static void load_title(void) {
    ui.tried_title=true;
    void *pixels=read_mask("title.bin",UI_TITLE_W*UI_TITLE_H);
    if (pixels) ui.title=upload_mask(UI_TITLE_W,UI_TITLE_H,pixels);
    SDL_free(pixels);
}

bool ui_game_sheet(const void *sheet,size_t size) {
    const uint8_t *data=sheet;
    const size_t head=12+sizeof game_glyphs;
    if (game_atlas) glDeleteTextures(1,&game_atlas);
    game_atlas=0;
    game_fonts=false;
    if (!size) return true;
    if (!ui.program || size<head || SDL_memcmp(data,"PXF1",4)) return false;
    uint32_t crc;
    uint16_t shape[2];
    SDL_memcpy(&crc,data+4,4);
    SDL_memcpy(shape,data+8,4);
    int high=SDL_Swap16LE(shape[1]);
    if (SDL_Swap16LE(shape[0])!=FONT_CHARS || high<1 || high>2048 || size!=head+(size_t)FONT_W*high ||
        SDL_Swap32LE(crc)!=SDL_crc32(0,data+8,size-8)) return false;
    SDL_memcpy(game_glyphs,data+12,sizeof game_glyphs);
    for (int i=0;i<2;i++) for (int j=0;j<FONT_CHARS;j++) {
        Glyph *g=&game_glyphs[i][j];
        g->x=SDL_Swap16LE(g->x);
        g->y=SDL_Swap16LE(g->y);
        g->advance=SDL_Swap16LE(g->advance);
        if (g->w && g->h && (g->x<2 || g->y<2 || g->x+g->w+2>FONT_W || g->y+g->h+2>high)) return false;
    }
    game_high=high;
    game_atlas=upload_mask(FONT_W,high,data+head);
    return game_atlas!=0;
}

void ui_game_fonts(bool enable) { game_fonts=enable && game_atlas!=0; }

static GLuint load_studio(void) {
    size_t size=sizeof studio_glyphs+STUDIO_W*STUDIO_H;
    uint8_t *data=read_mask("studio_font.bin",8+size);
    if (!data) return 0;
    GLuint texture=0;
    uint32_t crc;
    SDL_memcpy(&crc,data+4,4);
    if (!SDL_memcmp(data,"PSF1",4) && SDL_Swap32LE(crc)==SDL_crc32(0,data+8,size)) {
        SDL_memcpy(studio_glyphs,data+8,sizeof studio_glyphs);
        for (int i=0;i<3;i++) for (int j=0;j<STUDIO_CHARS;j++) {
            Glyph *g=&studio_glyphs[i][j];
            g->x=SDL_Swap16LE(g->x);
            g->y=SDL_Swap16LE(g->y);
            g->advance=SDL_Swap16LE(g->advance);
        }
        texture=upload_mask(STUDIO_W,STUDIO_H,data+8+sizeof studio_glyphs);
    }
    SDL_free(data);
    return texture;
}

void ui_studio_fonts(bool enable) {
    if (enable && ui.program && !ui.tried_studio) {
        ui.tried_studio=true;
        ui.studio_atlas=load_studio();
        if (!ui.studio_atlas) fprintf(stderr,"Parallax | Studio font atlas unavailable. Using default fonts.\n");
    }
    ui.studio=enable && ui.studio_atlas!=0;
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
