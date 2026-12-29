// End-to-end smoke check. Run from bin/ so the shader paths match the host.
// Readback is confined to this executable. Success requires actual pixel output.
#include "../graphics/gl_api.h"
#include "../graphics/ui.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#define REQUIRE(condition) do {                                                \
    if (!(condition)) {                                                        \
        fprintf(stderr,"UI smoke failure at line %d: %s | %s\n",                \
                __LINE__, #condition, SDL_GetError());                         \
        abort();                                                               \
    }                                                                          \
} while (0)

enum { W=256,H=128 };

static GLuint compile_shader(GLenum type,const char *name) {
    char path[4096],log[2048];
    int n=snprintf(path,sizeof(path),"%s../shaders/%s",SDL_GetBasePath(),name);
    REQUIRE(n>0 && (size_t)n<sizeof(path));
    const char *source=SDL_LoadFile(path,NULL);
    REQUIRE(source);
    GLuint shader=glCreateShader(type);
    glShaderSource(shader,1,&source,NULL);
    SDL_free((void *)source);
    glCompileShader(shader);
    GLint compiled=0;
    glGetShaderiv(shader,GL_COMPILE_STATUS,&compiled);
    if(!compiled) {
        glGetShaderInfoLog(shader,sizeof(log),NULL,log);
        fprintf(stderr,"%s: %s\n",name,log);
        abort();
    }
    return shader;
}

static GLuint program(const char *vert,const char *frag) {
    GLuint vs=compile_shader(GL_VERTEX_SHADER,vert);
    GLuint fs=compile_shader(GL_FRAGMENT_SHADER,frag);
    GLuint id=glCreateProgram();
    glAttachShader(id,vs);
    glAttachShader(id,fs);
    glLinkProgram(id);
    glDeleteShader(vs);
    glDeleteShader(fs);
    GLint linked=0;
    glGetProgramiv(id,GL_LINK_STATUS,&linked);
    REQUIRE(linked);
    return id;
}

static unsigned char frame[H][W][4];

static void check(int x,int y,int r,int g,int b) {
    unsigned char *p=frame[H-1-y][x];
    if(abs((int)p[0]-r)>2 || abs((int)p[1]-g)>2 || abs((int)p[2]-b)>2) {
        fprintf(stderr,"UI (%d,%d) expected (%d,%d,%d), got (%d,%d,%d)\n",
                x,y,r,g,b,p[0],p[1],p[2]);
        abort();
    }
}

// Run with PX_TEST_FONT_FALLBACK=1 in a player-style copy without Studio's
// atlas, or with a damaged atlas, to check the same draw via the fallback.
static void font_frame(void) {
    REQUIRE(ui_begin(W,H,1));
    ui_rect(0,0,W,H,0,0x000000ff);
    ui_label(UI_SANS,8,20,20,0xffffffff,"Studio");
    ui_label(UI_BOLD,8,44,20,0xffffffff,"Studio");
    ui_label(UI_DISPLAY,8,92,42,0xffffffff,"Studio");
    ui_label(UI_MONO,8,119,18,0xffffffff,"123");
    ui_label(UI_SANS,62,119,18,0xffffffff,"↑→✓…◀");
    ui_end();
    glReadPixels(0,0,W,H,GL_RGBA,GL_UNSIGNED_BYTE,frame);
}

static void studio_fonts(void) {
    bool fallback=SDL_getenv("PX_TEST_FONT_FALLBACK")!=NULL;
    float body=ui_width(18,"Studio"),button=ui_measure(UI_BOLD,18,"Studio");
    float mono=ui_measure(UI_MONO,18,"123"),icons=ui_width(18,"↑→✓…◀");
    REQUIRE(ui_measure(UI_DISPLAY,42,"Studio")==ui_measure(UI_BOLD,42,"STUDIO"));
    font_frame();
    static unsigned char original[H][W][4];
    SDL_memcpy(original,frame,sizeof frame);
    GLuint transfer;
    glGenBuffers(1,&transfer);
    glBindBuffer(GL_PIXEL_UNPACK_BUFFER,transfer);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,32);
    glPixelStorei(GL_UNPACK_SKIP_ROWS,3);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS,7);
    ui_studio_fonts(true);
    GLint row;
    glGetIntegerv(GL_UNPACK_ROW_LENGTH,&row);
    REQUIRE(row==32);
    glGetIntegerv(GL_UNPACK_SKIP_ROWS,&row);
    REQUIRE(row==3);
    glGetIntegerv(GL_UNPACK_SKIP_PIXELS,&row);
    REQUIRE(row==7);
    glGetIntegerv(GL_PIXEL_UNPACK_BUFFER_BINDING,&row);
    REQUIRE((GLuint)row==transfer);
    glDeleteBuffers(1,&transfer);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,0);
    glPixelStorei(GL_UNPACK_SKIP_ROWS,0);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS,0);
    REQUIRE((ui_width(18,"Studio")==body)==fallback);
    REQUIRE((ui_measure(UI_BOLD,18,"Studio")==button)==fallback);
    REQUIRE(ui_measure(UI_DISPLAY,42,"Studio")==ui_measure(UI_DISPLAY,42,"STUDIO"));
    REQUIRE(ui_measure(UI_MONO,18,"123")==mono && ui_width(18,"↑→✓…◀")==icons);
    REQUIRE(ui_width(18,"Studio↑→✓…◀")==ui_width(18,"Studio")+icons);
    font_frame();
    int lit[3]={0},changed[3]={0};
    for (int y=0;y<H;y++) for (int x=0;x<W;x++) {
        int i=y<25?0:y<49?1:2;
        unsigned char pixel=frame[H-1-y][x][0];
        if (pixel>96) lit[i]++;
        if (pixel!=original[H-1-y][x][0]) { REQUIRE(y<99); changed[i]++; }
    }
    for (int i=0;i<3;i++) REQUIRE(lit[i]>100 && (fallback?changed[i]==0:changed[i]>100));
    ui_studio_fonts(false);
    font_frame();
    REQUIRE(!SDL_memcmp(original,frame,sizeof frame));
}

static void render(void) {
    REQUIRE(ui_init(program));
    REQUIRE(!ui_init(program));
    REQUIRE(!ui_begin(W,H,0));
    REQUIRE(!ui_begin(0,H,1));
    REQUIRE(!ui_begin(W,H,NAN));
    REQUIRE(ui_width(14,NULL)==0 && ui_width(14,"")==0);
    REQUIRE(ui_width(16,"WWW")>ui_width(16,"iii"));
    REQUIRE(ui_measure(UI_MONO,16,"abc")==ui_measure(UI_MONO,16,"XYZ"));
    REQUIRE(ui_width(16,"\xff")==ui_width(16,"?"));

    GLuint tex;
    glGenTextures(1,&tex);
    glBindTexture(GL_TEXTURE_2D,tex);
    glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA8,32,32,0,GL_RGBA,GL_UNSIGNED_BYTE,NULL);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    REQUIRE(ui_begin_texture(tex,32,32,2,true));
    ui_rect(0,0,16,8,0,0x804020ff);
    ui_rect(0,8,16,8,0,0x8080ff80);
    ui_end();

    glViewport(7,9,20,13);
    glEnable(GL_DEPTH_TEST);
    glEnable(GL_SCISSOR_TEST);
    glScissor(1,1,2,2);
    glDisable(GL_BLEND);
    glBlendFuncSeparate(GL_ZERO,GL_ONE,GL_ONE,GL_ZERO);
    glActiveTexture(GL_TEXTURE1);
    REQUIRE(ui_begin(W,H,1));
    REQUIRE(!ui_begin(W,H,1));
    ui_rect(0,0,W,H,0,0x000000ff);
    ui_rect(4,4,32,32,12,0xff0000ff);
    ui_rect(19,4,10,32,0,0x0000ff80);
    ui_outline(50,10,30,30,4,3,0x00ff00ff);
    ui_image(tex,90,4,32,32);
    ui_line(130,10,180,10,4,0x102030ff);
    ui_triangle(132,18,150,26,132,34,0x203040ff);
    ui_text(6,60,20,0xffffffff,"Cafe · 23° ↑");
    // Force batch overflow. Verify ordering on both sides of the flush.
    for(int i=0;i<4100;i++) ui_rect(-4,-4,6,6,0,0x556677ff);
    ui_rect(194,10,15,15,0,0xaa44bbff);
    ui_end();
    REQUIRE(glIsEnabled(GL_DEPTH_TEST) && glIsEnabled(GL_SCISSOR_TEST));
    REQUIRE(!glIsEnabled(GL_BLEND));
    GLint value,view[4];
    glGetIntegerv(GL_BLEND_DST_RGB,&value); REQUIRE(value==GL_ONE);
    glGetIntegerv(GL_BLEND_DST_ALPHA,&value); REQUIRE(value==GL_ZERO);
    glGetIntegerv(GL_VIEWPORT,view);
    REQUIRE(view[0]==7 && view[1]==9 && view[2]==20 && view[3]==13);
    glGetIntegerv(GL_ACTIVE_TEXTURE,&value); REQUIRE(value==GL_TEXTURE1);
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_TEXTURE_BINDING_2D,&value); REQUIRE((GLuint)value==tex);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_SCISSOR_TEST);
    glReadPixels(0,0,W,H,GL_RGBA,GL_UNSIGNED_BYTE,frame);
    check(0,0,85,102,119);
    check(4,4,0,0,0);
    check(14,20,255,0,0);
    check(23,20,127,0,128);
    check(50,25,0,255,0);
    check(60,25,0,0,0);
    check(106,12,128,64,32);
    check(106,28,64,64,128);
    check(147,10,16,32,48);
    check(136,26,32,48,64);
    check(201,17,170,68,187);
    int lit=0;
    for(int y=60;y<86;y++) for(int x=2;x<170;x++)
        if(frame[H-1-y][x][0]>96) lit++;
    REQUIRE(lit>100 && lit<1300);
    studio_fonts();
    glDeleteTextures(1,&tex);
    ui_close();
    ui_close();
    REQUIRE(glGetError()==GL_NO_ERROR);
}

int main(void) {
    REQUIRE(SDL_Init(SDL_INIT_VIDEO));
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK,SDL_GL_CONTEXT_PROFILE_CORE);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION,4);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION,1);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS,SDL_GL_CONTEXT_FORWARD_COMPATIBLE_FLAG);
    SDL_Window *window=SDL_CreateWindow("UI test",W,H,SDL_WINDOW_OPENGL|SDL_WINDOW_HIDDEN);
    REQUIRE(window);
    SDL_GLContext context=SDL_GL_CreateContext(window);
    REQUIRE(context && px_gl_load(true));
    render();
    render();
    printf("UI pass | %s | %s\n",glGetString(GL_VERSION),glGetString(GL_RENDERER));
    SDL_GL_DestroyContext(context);
    SDL_DestroyWindow(window);
    SDL_Quit();
    return 0;
}
