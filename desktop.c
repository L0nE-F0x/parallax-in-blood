// SDL3 desktop transport for the Blood scene. All input slices are borrowed
// for one call. OpenGL copies the two immutable vertex streams at upload.
#include "graphics/gl_api.h"
#include "graphics/ui.h"
#include "graphics/studio.h"
#include <math.h>
#include "scenery.h"
#include "land.h"
#include "graphics/material.h"
#include "graphics/regions.h"
#include "graphics/present.h"
#include "graphics/passes.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    GLint basis, distanceToCore, time, resolution, weight, front, points;
} GalaxyLocs;

typedef struct {
    GLint field, quality, squall, restored, lens, camera, beam, coast, history;
    GLint transition, islandWeight, exposure, direction, overlay, game, look, cinema;
} FinishLocs;

typedef struct {
    SDL_Window *window;
    SDL_GLContext context;
    GLuint cloud, hdr, hud, framebuffer, depth, previous;
    GLuint volume, stars, links, finish, gate;
    GLint gate_eye, gate_basis, gate_aspect, gate_data, gate_time, gate_reactive;
    GalaxyLocs volume_loc, stars_loc, links_loc;
    FinishLocs finish_loc;
    GLuint vao[3], buffer[2];
    GLuint gpu_queries[4];
    bool gpu_q_pending[4];
    uint64_t gpu_swap[4];
    PresentLog *present;
    PassTimer *passes;
    int gpu_q_cursor;
    uint64_t last_gpu_ns;
    int width, height, count, edges;
    int vx, vy, vw, vh;
    int rw, rh, quality, cap, selected_slot;
    Uint64 presented;
    float storm;
    int safe_fx,village;
    int mist;
    bool antialias, cinematic, in_studio, windowed, show_hud, replay, placing, focus_lost, incoming_valid;
    int editor[6], editor_xyz[3], rescue[13], telemetry[14];
    bool game, has_telemetry, grid;
    int chart[7]; // state, pin X/Z, resident, requested, rows uploaded, depart
    GLuint island, incoming, trail;
    int destination, heading;
    int view, prior, hdr_view;
    Uint64 changed, last_hud, last_tel, now;
    int exposure, sunlight, clouds;
    uint64_t hud_key;
} Desktop;
static Desktop app;

static void cache_galaxy_locs(GLuint id, GalaxyLocs *l) {
    l->basis = glGetUniformLocation(id, "basis");
    l->distanceToCore = glGetUniformLocation(id, "distanceToCore");
    l->time = glGetUniformLocation(id, "time");
    l->resolution = glGetUniformLocation(id, "resolution");
    l->weight = glGetUniformLocation(id, "weight");
    l->front = glGetUniformLocation(id, "front");
    l->points = glGetUniformLocation(id, "points");
}

static void cache_finish_locs(GLuint id, FinishLocs *l) {
    l->field = glGetUniformLocation(id, "field");
    l->quality = glGetUniformLocation(id, "quality");
    l->squall = glGetUniformLocation(id, "squall");
    l->restored = glGetUniformLocation(id, "restored");
    l->lens = glGetUniformLocation(id, "lens");
    l->camera = glGetUniformLocation(id, "camera");
    l->beam = glGetUniformLocation(id, "beam");
    l->history=glGetUniformLocation(id,"hasHistory");
    l->coast = glGetUniformLocation(id, "coast");
    l->transition = glGetUniformLocation(id, "transition");
    l->islandWeight = glGetUniformLocation(id, "islandWeight");
    l->exposure = glGetUniformLocation(id, "exposure");
    l->game = glGetUniformLocation(id, "game");
    l->look = glGetUniformLocation(id, "look");
    l->cinema = glGetUniformLocation(id, "cinema");
    l->direction = glGetUniformLocation(id, "direction");
    l->overlay = glGetUniformLocation(id, "overlay");
}

static int failure(const char *message) {
    fprintf(stderr,"Parallax | %s | %s\n",message,SDL_GetError());
    return -1;
}

bool look_classic(void) { return !app.cinematic; }
#include "graphics/look.h"
static GLuint shader(const char *name, GLenum type) {
    char path[4096], log[4096];
    const char *base = SDL_GetBasePath();
    if (!base || snprintf(path,sizeof(path),"%s../shaders/%s",base,name)>=(int)sizeof(path)) return 0;
    const char *source=SDL_LoadFile(path,NULL);
    if (!source) { failure(path); return 0; }
    GLuint id=glCreateShader(type);
    if(!id) { SDL_free((void *)source); return 0; }
    bool whole=look_source(id,source);
    SDL_free((void *)source);
    if(!whole) { glDeleteShader(id); failure("look.glsl"); return 0; }
    glCompileShader(id);
    GLint ok;
    glGetShaderiv(id,GL_COMPILE_STATUS,&ok);
    if (!ok) {
        glGetShaderInfoLog(id,sizeof(log),NULL,log);
        fprintf(stderr,"%s\n%s\n",name,log);
        glDeleteShader(id);
        return 0;
    }
    return id;
}

// Select a look before opening a fresh context. Closing clears the flag.
void px_look(int enabled,int aa,int mist) {
    app.cinematic=enabled==1;
    app.antialias=aa!=0;
    app.mist=mist>=0 && mist<=100?mist:35;
}
// The window of a game carries the name of that game.
void px_title(const char *text,size_t n) {
    char name[256];
    if(!app.window || !text || !n || n>=sizeof name) return;
    memcpy(name,text,n);
    name[n]=0;
    SDL_SetWindowTitle(app.window,name);
}
// The letters of the game that starts now. Nothing for the built-in ones.
int px_play_font(const unsigned char *sheet,size_t size) { return ui_game_sheet(sheet,size); }
#include "graphics/storm.h"

void px_weather(float amount,int safe,int village,const float *street,size_t count) {
    app.storm=isfinite(amount)?amount:0.f; app.safe_fx=safe; app.village=village;
    storm_street(count==4?street:NULL);
}
static GLuint program(const char *vertex, const char *fragment) {
    GLuint vs=shader(vertex,GL_VERTEX_SHADER), fs=shader(fragment,GL_FRAGMENT_SHADER);
    GLuint id=vs && fs ? glCreateProgram() : 0;
    if(!id) {
        if(vs) glDeleteShader(vs);
        if(fs) glDeleteShader(fs);
        return 0;
    }
    glAttachShader(id,vs);
    glAttachShader(id,fs);
    glDeleteShader(vs);
    glDeleteShader(fs);
    if(!strcmp(fragment,"stage.frag") || !strcmp(fragment,"ground.frag") || !strcmp(fragment,"grass.frag") || !strcmp(fragment,"prop.frag") || !strcmp(fragment,"land.frag") || !strcmp(fragment,"landsea.frag")) {
        GLuint lights=shader("lighting.frag",GL_FRAGMENT_SHADER);
        if(!lights) { glDeleteProgram(id); return 0; }
        glAttachShader(id,lights);
        glDeleteShader(lights);
    }
    glLinkProgram(id);
    GLint ok;
    glGetProgramiv(id,GL_LINK_STATUS,&ok);
    if (!ok) {
        char log[4096];
        glGetProgramInfoLog(id,sizeof(log),NULL,log);
        fprintf(stderr,"%s + %s\n%s\n",vertex,fragment,log);
        glDeleteProgram(id);
        return 0;
    }
    static const struct { const char *name; GLint unit; } samplers[] = {
        { "clouds", 0 }, { "galaxy", 0 }, { "atlas", 0 }, { "image", 0 },
        { "hud", 1 }, { "previous", 2 }, { "accumulation", 4 }, { "treeShadow", 11 },
        { "albedoMap", 3 }, { "sceneDepth", 3 },
        { "detailMap", 4 }, { "surfaceMap", 5 }, { "shadowMap", 6 },
        { "island", 7 }, { "emissionMap", 8 }, { "horizons", 9 }, { "nearby", 10 }, { "priorTransforms", 13 },
        { "landShadow", LAND_SHADOW }, { "groundMap", LAND_MAP }, { "heightMap", LAND_HEIGHTS }, { "nearLight", 9 }, { "blaze", 10 }
    };
    glUseProgram(id);
    GLint look=glGetUniformLocation(id,"cinematic");
    if(look>=0) glUniform1i(look,app.cinematic && app.quality!=0);
    for (size_t i = 0; i < sizeof(samplers) / sizeof(samplers[0]); i++) {
        GLint loc = glGetUniformLocation(id, samplers[i].name);
        if (loc >= 0) glUniform1i(loc, samplers[i].unit);
    }
    storm_link(id);
    glUseProgram(0);
    return id;
}

static GLuint texture(int w,int h, bool hdr, bool mips) {
    GLuint id;
    glGenTextures(1,&id);
    glBindTexture(GL_TEXTURE_2D,id);
    int maxdim = w > h ? w : h;
    int levels = 1;
    if (mips) {
        int full = 1 + (int)floorf(log2f((float)(maxdim > 1 ? maxdim : 1)));
        levels = full < 7 ? full : 7;
    }
    px_tex_storage_2d(GL_TEXTURE_2D,levels,hdr?GL_RGBA16F:GL_RGBA8,w,h);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAX_LEVEL,levels-1);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,mips?GL_LINEAR_MIPMAP_LINEAR:GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    return id;
}

static bool attach(GLuint id) {
    glBindFramebuffer(GL_FRAMEBUFFER,app.framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,id,0);
    return glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
}

static void triangle(GLuint program_id) {
    glBindVertexArray(app.vao[0]);
    glUseProgram(program_id);
    glDrawArrays(GL_TRIANGLES,0,3);
}

#include "graphics/temporal.h"
#include "graphics/play_screen.h"
#include "graphics/near_light.h"

static int resize(void) {
    int w,h;
    if(!SDL_GetWindowSizeInPixels(app.window,&w,&h)) return failure("window size");
    if(w<1 || h<1) return -1;
    int vx,vy,vw,vh;
    studio_view(w,h,&vx,&vy,&vw,&vh);
    bool same_size=w==app.width && h==app.height;
    if(!same_size && app.width && app.replay && app.windowed) {
        fprintf(stderr,"Present | replay window changed from %dx%d to %dx%d, aborting mixed-size run\n",
                app.width,app.height,w,h);
        return -1;
    }
    if(same_size && app.in_studio==studio_active() && vx==app.vx && vy==app.vy &&
       vw==app.vw && vh==app.vh) return 0;
    app.in_studio=studio_active();
    bool changed=app.width!=0;
    history_release();
    near_release();
    glDeleteTextures(1,&app.hdr);
    app.hud_key=UINT64_MAX;
    app.width=w;
    app.height=h;
    if(!same_size || !app.hud) {
        glDeleteTextures(1,&app.hud);
        app.hud=texture(w,h,false,false);
    }
    app.vx=vx; app.vy=vy; app.vw=vw; app.vh=vh;
    w=app.vw;
    h=app.vh;
    float scale=app.quality==0?.60f:app.quality==1?.8f:1.f;
    app.rw=w=(int)fmaxf(1,roundf(w*scale));
    app.rh=h=(int)fmaxf(1,roundf(h*scale));
    if(changed) fprintf(stderr,"Resized to %dx%d | scene %dx%d\n",app.width,app.height,w,h);
    app.hdr=texture(w,h,true,true);
    glDeleteTextures(1,&app.previous);
    app.previous=texture(w,h,true,false);
    app.hdr_view=-1;
    app.changed=0;
    glBindFramebuffer(GL_FRAMEBUFFER,app.framebuffer);
    if(app.depth) glDeleteTextures(1,&app.depth);
    glGenTextures(1,&app.depth);
    glBindTexture(GL_TEXTURE_2D,app.depth);
    px_tex_storage_2d(GL_TEXTURE_2D,1,GL_DEPTH_COMPONENT24,w,h);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,app.depth,0);
    if(!attach(app.hdr)) return failure("HDR framebuffer");
    history_init(w,h);
    glBindFramebuffer(GL_FRAMEBUFFER,0);
    return 0;
}

static void upload(int index,const float *data,size_t n) {
    glBindVertexArray(app.vao[index+1]);
    glBindBuffer(GL_ARRAY_BUFFER,app.buffer[index]);
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(n*sizeof(float)),data,GL_STATIC_DRAW);
    glVertexAttribPointer(0,4,GL_FLOAT,GL_FALSE,0,NULL);
    glEnableVertexAttribArray(0);
}

// Only a running game pays for the marker program. Context teardown releases
// it with other host programs. Keep the depth image intact for snow and FXAA.
static bool draw_gates(const float *pose, float time) {
    const float *gates=game_gates();
    if(!gates) return true;
    if(!app.gate) {
        app.gate=program("gate.vert","gate.frag");
        if(!app.gate) return false;
        app.gate_eye=glGetUniformLocation(app.gate,"eye");
        app.gate_basis=glGetUniformLocation(app.gate,"basis");
        app.gate_aspect=glGetUniformLocation(app.gate,"aspect");
        app.gate_data=glGetUniformLocation(app.gate,"gates[0]");
        app.gate_time=glGetUniformLocation(app.gate,"seconds");
        app.gate_reactive=glGetUniformLocation(app.gate,"reactive");
    }
    float s=sinf(pose[3]),c=cosf(pose[3]),p=sinf(pose[4]),q=cosf(pose[4]);
    float basis[]={c,0,s,-p*s,q,p*c,s*q,p,-c*q};
    glUseProgram(app.gate);
    glUniform3f(app.gate_eye,pose[0],pose[1],pose[2]);
    glUniformMatrix3fv(app.gate_basis,1,GL_FALSE,basis);
    glUniform1f(app.gate_aspect,(float)app.rw/app.rh);
    glUniform4fv(app.gate_data,2,gates);
    glUniform1f(app.gate_time,time);
    glUniform1i(app.gate_reactive,temporal.active && temporal.motion);
    glBindVertexArray(app.vao[0]);
    glEnable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE,GL_ONE);
    glDrawArraysInstanced(GL_TRIANGLE_STRIP,0,4,gates[7]>0?2:1);
    glDisable(GL_BLEND);
    glDepthMask(GL_TRUE);
    glDisable(GL_DEPTH_TEST);
    return true;
}

// The Hub and Workbench recreate the SDL window on every transition. Keep
// its logical size for this process only. The drawable may be denser.
static SDL_Point studio_window;

static void studio_open_size(int *w,int *h) {
    // Offscreen windows have no desktop work area to fit.
    if(!strcmp(SDL_GetCurrentVideoDriver(),"offscreen")) return;
    if(studio_window.x) { *w=studio_window.x; *h=studio_window.y; }
    // A compositor may send its first resize only after the first swap.
    SDL_DisplayID display=SDL_GetPrimaryDisplay();
    SDL_Rect area;
    if(display && (SDL_GetDisplayUsableBounds(display,&area) || SDL_GetDisplayBounds(display,&area))) {
        *w=SDL_max(800,SDL_min(*w,area.w));
        *h=SDL_max(450,SDL_min(*h,area.h));
    }
}

void px_close(void) {
    if(app.window && app.windowed && studio_active() &&
       !(SDL_GetWindowFlags(app.window)&(SDL_WINDOW_FULLSCREEN|SDL_WINDOW_MINIMIZED))) {
        int w,h;
        if(SDL_GetWindowSize(app.window,&w,&h) && w>=800 && h>=450)
            studio_window=(SDL_Point){SDL_min(w,3840),SDL_min(h,2160)};
    }
    passes_close(app.passes);
    if(app.present) {
        present_report(app.present,stderr);
        free(app.present);
    }
    storm_reset();
    play_close();
    near_close();
    // The context owns all GL objects, including partially built programs.
    history_release();
    studio_close();
    ui_close();
    if (app.island) glDeleteTextures(1,&app.island);
    if (app.incoming) glDeleteTextures(1,&app.incoming);
    if (app.trail) glDeleteTextures(1,&app.trail);
    land_close();
    sky_close();
    prop_close();
    regions_close();
    if (app.context) SDL_GL_DestroyContext(app.context);
    if (app.window) SDL_DestroyWindow(app.window);
    SDL_Quit();
    app=(Desktop){0};
}

uint64_t px_gpu_time_ns(void) {
    return app.last_gpu_ns;
}

void px_telemetry(const int *stats, size_t n) {
    if (!stats || n != 14) return;
    bool first_gpu = app.telemetry[4] == 0 && stats[4] > 0;
    memcpy(app.telemetry, stats, sizeof(app.telemetry));
    app.has_telemetry = true;
    if (!app.windowed || first_gpu || app.now - app.last_tel >= 250000000u) {
        app.last_tel = app.now;
        app.hud_key = UINT64_MAX;
    }
}

// Mode 0 is a still or export, 1 is a live window, 2 is the timed replay and 3
// is a live window with every pixel of the display, for Studio. Mode 4
// presents the same fixed replay as 2 and times swap returns instead of reads.
int px_open(int mode,int quality,int cap,int width,int height,const float *stars,size_t n,const float *links,size_t m) {
    if (n<4 || n%4 || n>4000000 || m%8 || m>8*2400) return -1;
    if (width<800 || width>3840 || height<450 || height>2160) return -1;
    bool interactive=mode==1 || mode==3;
    bool showing=mode==4;
    if((unsigned)quality>2 || (cap && cap!=30 && cap!=60)) return -1;
    app.quality=quality;
    app.cap=cap;
    app.windowed=interactive || showing;
    app.replay=mode==2 || showing;
    if (!SDL_Init(SDL_INIT_VIDEO)) return failure("SDL video");
    if(showing && !strcmp(SDL_GetCurrentVideoDriver(),"offscreen")) {
        fprintf(stderr,"Present | --present needs a display. Use --replay without --present for offscreen timing.\n");
        return -1;
    }
    const char *env_gl41=getenv("PARALLAX_GL41");
    bool force_gl41=env_gl41 && env_gl41[0]=='1';
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK,SDL_GL_CONTEXT_PROFILE_CORE);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS,SDL_GL_CONTEXT_FORWARD_COMPATIBLE_FLAG);
    SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER,1);
    SDL_WindowFlags flags=SDL_WINDOW_OPENGL;
    if(!app.windowed) flags|=SDL_WINDOW_HIDDEN;
    if(interactive) flags|=SDL_WINDOW_RESIZABLE;
    if(mode==3) {
        flags|=SDL_WINDOW_HIGH_PIXEL_DENSITY;
        studio_open_size(&width,&height);
    }
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION,4);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION,force_gl41?1:3);
    app.window=SDL_CreateWindow("Parallax",width,height,flags);
    if (app.window) app.context=SDL_GL_CreateContext(app.window);
    if (!app.context && !force_gl41) {
        if(app.window) SDL_DestroyWindow(app.window);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION,4);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION,1);
        app.window=SDL_CreateWindow("Parallax",width,height,flags);
        if (!app.window) return failure("window");
        app.context=SDL_GL_CreateContext(app.window);
        if (app.context) force_gl41=true;
    }
    if (!app.context) return failure("requires OpenGL 4.1+ core");
    if (!px_gl_load(force_gl41)) return failure("OpenGL 4.1+ function loader");
    if (!ui_init(program)) return failure("GPU user interface");
    fprintf(stderr,"GL %s (%s) | %s | %s\n",glGetString(GL_VERSION),
            px_gl_is_gl41_compat()?"4.1 compat":"4.3",
            glGetString(GL_RENDERER),SDL_GetCurrentVideoDriver());
    SDL_GL_SetSwapInterval(app.windowed && cap==0?1:0);
    const char *present=getenv("PARALLAX_PRESENT");
    if(showing || (interactive && present && !strcmp(present,"1"))) {
        app.present=calloc(1,sizeof(*app.present));
        if(app.present) {
            const SDL_DisplayMode *display=SDL_GetCurrentDisplayMode(SDL_GetDisplayForWindow(app.window));
            double refresh=display?display->refresh_rate:0;
            app.present->hitch_ns=present_hitch_ns(cap,refresh);
            fprintf(stderr,"Present | CPU swap returns | %s | refresh %.3f Hz | cap %d | swap interval ",
                    SDL_GetCurrentVideoDriver(),refresh,cap);
            int interval;
            if(SDL_GL_GetSwapInterval(&interval)) fprintf(stderr,"%d\n",interval);
            else fprintf(stderr,"unknown\n");
        } else {
            fprintf(stderr,"Present | diagnostic allocation failed\n");
            if(showing) return -1;
        }
    }
    if(interactive) SDL_SetWindowMinimumSize(app.window,800,450);
    app.passes=passes_init();
    glGenVertexArrays(3,app.vao);
    glGenBuffers(2,app.buffer);
    glGenFramebuffers(1,&app.framebuffer);
    glGenQueries(4,app.gpu_queries);
    glEnable(GL_PROGRAM_POINT_SIZE);
    glDisable(GL_DITHER);
    GLuint bake=program("screen.vert","clouds.frag");
    app.volume=program("screen.vert","volume.frag");
    app.stars=program("stars.vert","stars.frag");
    app.links=program("links.vert","links.frag");
    app.finish=program("screen.vert","finish.frag");
    if (!bake || !app.volume || !app.stars || !app.finish || !app.links) return -1;
    cache_galaxy_locs(app.volume, &app.volume_loc);
    cache_galaxy_locs(app.stars, &app.stars_loc);
    cache_galaxy_locs(app.links, &app.links_loc);
    cache_finish_locs(app.finish, &app.finish_loc);
    int clouds=quality==0?1024:quality==1?2048:3072;
    app.cloud=texture(clouds,clouds,true,false);
    if(!attach(app.cloud)) return failure("cloud framebuffer");
    glViewport(0,0,clouds,clouds);
    triangle(bake);
    glDeleteProgram(bake);

    app.count=(int)(n/4);
    app.edges=(int)(m/4);
    upload(0,stars,n);
    upload(1,links,m);
    if(resize()<0) return -1;
    fprintf(stderr,"%dx%d | %d stars | %d expansion links\n",app.width,app.height,app.count,app.edges/2);
    fprintf(stderr,"Quality %s | scene %dx%d | live cap %d\n",
        quality==2?"high":quality==1?"balanced":"low",app.rw,app.rh,cap);
    if(!interactive && (app.width!=width || app.height!=height))
        return failure(showing?"unexpected replay window size":"unexpected offscreen size");
    return glGetError()==GL_NO_ERROR ? 0 : failure("GL initialization");
}

// One render-thread scratch buffer serves the trail and both island charts.
// Each strip is copied once to its destination texture. An incomplete map
// is never sampled until the height grid and atlas are also ready.
static Uint32 map_pixels[512*512];

static bool update_map(GLuint *map,int side,int first,int rows) {
    GLint bound;
    glGetIntegerv(GL_TEXTURE_BINDING_2D,&bound);
    if(!*map) *map=texture(side,side,false,false);
    glBindTexture(GL_TEXTURE_2D,*map);
    glTexSubImage2D(GL_TEXTURE_2D,0,0,first,side,rows,GL_BGRA,GL_UNSIGNED_INT_8_8_8_8_REV,map_pixels);
    glBindTexture(GL_TEXTURE_2D,bound);
    return glGetError()==GL_NO_ERROR;
}

// Every chart texel uses the middle and two adjacent samples in a group
// of four terrain rows. All three are available in the same upload.
static bool chart_band(GLuint *dest,int id,int first,const float *grid,size_t n) {
    if((unsigned)id>2 || !grid || (unsigned)first>=2049 || first%4 || n%2049 ||
       n/2049>(size_t)(2049-first) || (n/2049%4 && first+n/2049!=2049)) return false;
    int rows=(int)(n/2049/4);
    for(int row=0;row<rows;row++) {
        Uint32 *line=map_pixels+row*512;
        for(int col=0;col<512;col++) {
            int at=(4*row+2)*2049+4*col+2;
            float h=grid[at],b=grid[at-2049]-grid[at+2049]+grid[at-1]-grid[at+1];
            float t=fminf(1,fmaxf(0,1+h/45.f));
            if(h<.8f) line[col]=0x091f37+(int)(8*t)*65536+(int)(77*t)*256+(int)(74*t);
            else if(h<5.f) line[col]=0xffdc94;
            else {
                float shade=fminf(1.15f,fmaxf(.42f,.84f+.045f*b));
                float k=fminf(1,h/320.f);
                int r=(int)((54+150*k)*shade),g=(int)((152+54*k)*shade),blue=(int)((110+94*k)*shade);
                if(id==1) { r=(int)((118+100*k)*shade); g=(int)((166+54*k)*shade); blue=(int)((201+20*k)*shade); }
                if(id==2) { r=(int)((220-37*k)*shade); g=(int)((161-81*k)*shade); blue=(int)((96-51*k)*shade); }
                line[col]=(r<<16)|(g<<8)|blue;
            }
            line[col]|=0xff000000u;
        }
    }
    return update_map(dest,512,first/4,rows);
}

int px_band(int id,int first,const float *rows,size_t n) {
    if(first==0) app.destination=id;
    if(id!=app.destination || land_band(first,rows,n)<0) return failure("height strip");
    if(!n) {
        app.incoming_valid=false;
    } else {
        if(!chart_band(&app.incoming,id,first,rows,n)) return failure("chart strip");
        app.incoming_valid=true;
    }
    return 0;
}

int px_prepare_neighbor(int id) {
    if(id!=app.destination || !app.incoming || !app.incoming_valid) return -1;
    return land_prepare();
}

int px_exchange(int old,int id) {
    if(id!=app.destination || !app.incoming || !app.incoming_valid || !app.island || abs(old-id)!=1 || land_exchange()<0) return -1;
    GLuint prior=app.island;
    app.island=app.incoming;
    app.incoming=prior;
    app.incoming_valid=true;
    app.destination=old;
    app.hud_key=UINT64_MAX;
    return 0;
}

int px_publish(int id) {
    if(id!=app.destination || !app.incoming || !app.incoming_valid || land_publish()<0) return failure("island transfer");
    GLuint prior=app.island;
    app.island=app.incoming;
    app.incoming=prior;
    app.incoming_valid=false;
    app.hud_key=UINT64_MAX;
    return 0;
}

int px_world_init(int id,const float *heights,size_t n) {
    if(id==LAND_GRID) {
        if(!heights || n!=2049*2049) return failure("grid height field");
        app.grid=true;
        app.mist=0;
        if(land_stage_init(program)<0 || prop_init(app.quality,program)<0)
            return failure("grid initialization");
        if(app.cinematic && app.quality!=0) near_load();
        return 0;
    }
    if(n && (n!=2049*2049 || !chart_band(&app.island,id,0,heights,n))) return failure("landing chart");
    if(sky_init(program)<0 || (n && (land_init(heights,n,program,app.cinematic && app.quality==2)<0 || prop_init(app.quality,program)<0))) return failure("scene initialization");
    if(n) {
        glBindFramebuffer(GL_FRAMEBUFFER,app.framebuffer);
        glViewport(0,0,1,1);
        land_warmup();
        glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
        glBindFramebuffer(GL_FRAMEBUFFER,0);
    }
    return 0;
}

typedef struct {
    float x,y;
    unsigned ink;
} Hud;

static void rgba(Hud *c,float r,float g,float b,float a) {
    c->ink=((unsigned)(255*r+.5f)<<24)|((unsigned)(255*g+.5f)<<16)|
           ((unsigned)(255*b+.5f)<<8)|(unsigned)(255*a+.5f);
}

static void rgb(Hud *c,float r,float g,float b) { rgba(c,r,g,b,1); }

static void panel(Hud *c,float x,float y,float w,float h) {
    ui_rect(c->x+x,c->y+y,w,h,0,c->ink);
}

static void text(Hud *c,double x,double y,double size,const char *s,bool bold) {
    ui_label(bold?UI_BOLD:UI_MONO,c->x+x,c->y+y,size,c->ink,s);
}

static void text_sans(Hud *c,float x,float y,float size,const char *s) {
    ui_label(UI_SANS,c->x+x,c->y+y,size,c->ink,s);
}

static void arrow(float x,float y,float angle,float size,unsigned ink) {
    float s=sinf(angle)*size,c=cosf(angle)*size;
    float tip_x=x+s,tip_y=y-c;
    float tail_x=x-.39f*s,tail_y=y+.39f*c;
    for(int side=-1;side<=1;side+=2) {
        float dx=.67f*side*c-.73f*s;
        float dy=.67f*side*s+.73f*c;
        ui_triangle(tip_x,tip_y,x+dx,y+dy,tail_x,tail_y,ink);
    }
}

typedef struct { const char *key; const char *label; bool accent; } Pill;

static double measure_pill(const Pill *p,double *cap_out) {
    double cap_w=fmax(24.,ui_measure(UI_MONO_BOLD,12.5f,p->key)+13.);
    if(cap_out) *cap_out=cap_w;
    return cap_w+7.+ui_width(13.5f,p->label);
}

static void draw_pill(Hud *c,double x,double y,const Pill *p) {
    double cap_w;
    measure_pill(p,&cap_w);
    x+=c->x;
    y+=c->y;
    ui_rect(x,y-16.5,cap_w,23,4.5,p->accent?0x174d54eb:0x061420db);
    ui_outline(x,y-16.5,cap_w,23,4.5,1.15,p->accent?0x7afae6eb:0x78f0e06b);
    float key_w=ui_measure(UI_MONO_BOLD,12.5f,p->key);
    ui_label(UI_MONO_BOLD,x+(cap_w-key_w)*.5,y-.5,12.5,p->accent?0xe0faf0ff:0x8ffaf0ff,p->key);
    ui_label(UI_SANS,x+cap_w+7.,y,13.5,0xdbe8f7ff,p->label);
}

static double draw_pills_left(Hud *c, double x, double y, const Pill *pills, int count, double max_x) {
    const double gap = 16.0;
    for (int i = 0; i < count; i++) {
        double w = measure_pill(&pills[i], NULL);
        if (i > 0 && x + w > max_x) break;
        draw_pill(c, x, y, &pills[i]);
        x += w + gap;
    }
    return x;
}

// Lay out right-aligned shortcut badges inward from right_edge so they never
// clip past the viewport edge or collide with the left-side primary controls.
static void draw_pills_right(Hud *c, double right_edge, double min_x, double y, const Pill *pills, int count) {
    const double gap = 15.0;
    double widths[12];
    int fit = 0;
    double cursor = right_edge;
    for (int i = 0; i < count && i < 12; i++) {
        double w = measure_pill(&pills[i], NULL);
        double need = w + (fit > 0 ? gap : 0.0);
        if (cursor - need < min_x) break;
        widths[i] = w;
        cursor -= need;
        fit++;
    }
    double x = right_edge;
    for (int i = 0; i < fit; i++) {
        x -= widths[i];
        draw_pill(c, x, y, &pills[i]);
        x -= gap;
    }
}

static void draw_controls_card(Hud *c, double width) {
    double card_w = fmin(860.0, width - 104.0);
    double cx = (width - card_w) * 0.5;
    double cy = 148.0;
    ui_rect(cx,cy,card_w,476,8,0x03070cf0);
    ui_outline(cx,cy,card_w,476,8,1.2f,0x78f0e061);
    rgb(c, .47, .94, .88);
    panel(c, cx + 24, cy, card_w - 48.0, 2.5);
    text(c, cx + 28, cy + 38, 17, "C O N T R O L S   &   S H O R T C U T S", true);
    rgb(c, .66, .76, .84);
    text(c, cx + card_w - 178.0, cy + 38, 13, "F1 or Esc  Close", false);

    const char *left_keys[] = {
        "WASD", "Drag / Arrows", "E / C", "Shift", "Enter", "J / G", "Y / B / U", "L / P", "Tab / Bksp"
    };
    const char *left_desc[] = {
        "Fly, walk or orbit camera", "Look or orbit viewpoint", "Climb or descend in flight",
        "1.6x flight boost / 5 m edit", "Visit, descend, land or act",
        "Jump on foot / throw crate", "Find Pip / focus prop / lamp", "Landing chart / return to orbit",
        "Cycle bodies / step back"
    };
    const char *right_keys[] = {
        "I", "1 2 / 3 4", "Right Click", "N / X / T", "Z / Sh+Z", "K / L", "Space / R", "9 / M", "F3 / H / Q"
    };
    const char *right_desc[] = {
        "Scene lighting & object editor", "Rotate 15° (Shift 45°) / height",
        "Move selected prop to terrain", "Duplicate / remove / swap slot",
        "Undo / redo layout edits", "Save or load island / mission",
        "Pause simulation / reset scene", "Toggle ambience / mute audio",
        "Telemetry / HUD / quit"
    };
    double col2 = cx + card_w * 0.5 + 14.0;
    rgb(c, .50, .96, .89);
    text(c, cx + 28, cy + 74, 13.5, "NAVIGATION & FLIGHT", true);
    text(c, col2, cy + 74, 13.5, "EDITOR, AUDIO & SYSTEM", true);
    for (int i = 0; i < 9; i++) {
        double y = cy + 108 + i * 38.0;
        rgb(c, .64, .98, .92);
        text(c, cx + 28, y, 12.5, left_keys[i], false);
        rgb(c, .88, .93, .98);
        text_sans(c, cx + 150, y, 14.0, left_desc[i]);
        rgb(c, .64, .98, .92);
        text(c, col2, y, 12.5, right_keys[i], false);
        rgb(c, .88, .93, .98);
        text_sans(c, col2 + 124, y, 14.0, right_desc[i]);
    }
}

static void draw_telemetry_card(Hud *c, int resident, int requested, int rows) {
    double x = 52.0, y = 104.0;
    ui_rect(x,y,344,212,7,0x02070ce6);
    ui_outline(x,y,344,212,7,1.1f,0x78f0e057);
    rgb(c, .47, .94, .88);
    text(c, x + 16, y + 28, 14, "ENGINE TELEMETRY", true);
    const char *qual = app.quality == 2 ? "High" : app.quality == 1 ? "Bal" : "Low";
    char buf[96];
    snprintf(buf, sizeof(buf), "%dx%d · %s", app.rw, app.rh, qual);
    rgb(c, .66, .78, .86);
    text(c, x + 194, y + 28, 12.5, buf, false);

    const int *t = app.telemetry;
    rgb(c, .95, .98, 1.0);
    if (app.has_telemetry && t[1] > 0) {
        snprintf(buf, sizeof(buf), "FPS   %d.%d    Hitches  %d", t[0] / 10, t[0] % 10, t[13]);
        text(c, x + 16, y + 58, 13.5, buf, false);
        snprintf(buf, sizeof(buf), "CPU   %.2f med  %.2f p95  %.2f max", t[1]/1000., t[2]/1000., t[3]/1000.);
        text(c, x + 16, y + 84, 12.5, buf, false);
        snprintf(buf, sizeof(buf), "GPU   %.2f med  %.2f p95 ms", t[4]/1000., t[5]/1000.);
        text(c, x + 16, y + 108, 12.5, buf, false);
        rgb(c, .76, .87, .95);
        snprintf(buf, sizeof(buf), "Sim %.2f  Strm %.2f  Cull %.2f  Draw %.2f",
                 t[6]/1000., t[7]/1000., t[8]/1000., t[9]/1000.);
        text(c, x + 16, y + 134, 12.0, buf, false);
    } else {
        text(c, x + 16, y + 62, 13.0, "Sampling rolling frame window...", false);
    }
    snprintf(buf, sizeof(buf), "Patches  %d total  %d near  %d canopy", t[10], t[11], t[12]);
    rgb(c, .56, .95, .89);
    text(c, x + 16, y + 164, 12.5, buf, false);
    const char *names[] = {"Aster", "Rime", "Ember", "Grid"};
    if (resident != requested) {
        snprintf(buf, sizeof(buf), "Stream   %s -> %s (%d%%)", names[resident], names[requested], 100 * rows / 2049);
    } else {
        snprintf(buf, sizeof(buf), "Region   %s  |  F3 Close", names[resident]);
    }
    rgb(c, .72, .81, .89);
    text(c, x + 16, y + 190, 12.5, buf, false);
}

// Icebound inset. Render the surveyed inlet and the actual A* polyline
// once. Only the player heading and two marker positions change per frame.
enum { INSET=224, WEST=-229, NORTH=1203 };
static double inset(double metres,int origin) { return (metres-origin)*(INSET/64.); }

int px_trail_map(const float *grid,size_t n,const float *route,size_t count) {
    if(!grid || n!=2049*2049 || !route || count<4 || count%2 || count>20000) return -1;
    for(int row=0;row<INSET;row++) {
        Uint32 *line=map_pixels+row*INSET;
        double z=(NORTH+2048+row*64./INSET)*.5;
        for(int col=0;col<INSET;col++) {
            double x=(WEST+2048+col*64./INSET)*.5;
            int i=(int)z*2049+(int)x;
            double u=x-(int)x,v=z-(int)z;
            double h=u+v<=1?grid[i]*(1-u-v)+grid[i+1]*u+grid[i+2049]*v:
                grid[i+2050]*(u+v-1)+grid[i+1]*(1-v)+grid[i+2049]*(1-u);
            line[col]=h<0?0x0a223a:h<.25?0x74c9d3:h<1.15?0x1e475e:
                h<2.1?0x26546a:h<3.25?0x336077:0x406d83;
            line[col]|=0xff000000u;
        }
    }
    if(!update_map(&app.trail,INSET,0,INSET) ||
       !ui_begin_texture(app.trail,INSET,INSET,1,false)) return -1;
    for(int i=1;i<4;i++) {
        ui_line(i*56,0,i*56,INSET,1,0xd4faff24);
        ui_line(0,i*56,INSET,i*56,1,0xd4faff24);
    }
    for(int pass=0;pass<2;pass++) {
        for(size_t i=2;i<count;i+=2)
            ui_line(inset(route[i-2],WEST),inset(route[i-1],NORTH),
                    inset(route[i],WEST),inset(route[i+1],NORTH),
                    pass?2.5f:6.f,pass?0xffc75cff:0x030d1cd4);
    }
    ui_outline(inset(route[count-2],WEST)-6,inset(route[count-1],NORTH)-6,
               12,12,6,2.5f,0xffc75cff);
    ui_label(UI_BOLD,12,24,14,0xf0faffff,"N ↑");
    ui_label(UI_MONO,144,206,13,0xf0faffff,"64 m");
    ui_end();
    app.hud_key=UINT64_MAX;
    return glGetError()==GL_NO_ERROR?0:-1;
}

static void trail_panel(double width) {
    float left=width-284,top=159;
    ui_rect(left-8,top-38,240,270,0,0x030a12db);
    ui_label(UI_BOLD,left+6,top-13,14,0xffc75cff,"PIP");
    ui_label(UI_BOLD,left+165,top-13,14,0x6effe0ff,"YOU");
    ui_image(app.trail,left,top,INSET,INSET);
    float x=left+inset(.25*app.rescue[10],WEST),y=top+inset(.25*app.rescue[11],NORTH);
    ui_rect(x-6,y-6,12,12,6,0xffa11fff);
    ui_outline(x-6,y-6,12,12,6,2,0x17120dff);
    x=left+fmax(6,fmin(INSET-6,inset(.25*app.rescue[8],WEST)));
    y=top+fmax(6,fmin(INSET-6,inset(.25*app.rescue[9],NORTH)));
    arrow(x,y,app.rescue[12]*.01745329252,12,0x031421ff);
    arrow(x,y,app.rescue[12]*.01745329252,10,0x6effe0ff);
}

static void rescue_panel(Hud *c,unsigned flags,double width,double height){
    int stage=app.rescue[0],cells=app.rescue[1],distance=app.rescue[2];
    int angle=app.rescue[3],hint=app.rescue[4],seconds=app.rescue[5];
    int route=app.rescue[6];
    bool paused=(flags&2)!=0,in_range=hint==1;
    const char *title=stage==0?"Find the power cells":stage==1?"Bring the cells to Pip":
        stage==2?(hint==2?"Catch up with Pip":"Walk with Pip"):stage==3?"Light the beacon":"Cape Aster is safe!";
    const char *action=stage==4?"Play again":stage==1 && in_range?"Give cells":stage==3 && in_range?"Power on":"Face target";
    const char *target=stage==0?"CELL":"PIP";
    const char *note=stage==0?"Walk into each glowing battery to collect it.":
        stage==1?"Meet your robot friend on the beach.":
        stage==2?(hint==2?"Pip is waiting for you. Get within five metres.":"Stay close on the way to the lighthouse."):
        stage==3?"Stand beside Pip to switch the light back on.":"The light is back. Ships can find the shore again.";
    if(route==1) {
        if(stage==0) note="Recover three cells washed up on the shore.";
        if(stage==1) note="Pip needs power to find the stranded boat.";
        if(stage==2 && hint!=2) note="Follow Pip to the wreck to call for help.";
        if(stage==3) {
            title="Send the distress call";
            note="Stand next to Pip and use the boat radio.";
            if(in_range) action="Call shore";
        }
    } else if(route==2) {
        if(stage==2 && hint!=2) note="Help is on the way. Escort Pip to the lighthouse.";
        if(stage==3) note="Switch on the light to guide the rescue crew.";
        if(stage==4) { title="Signal received!"; note="The beam is cutting through the squall. The crew can find the boat."; }
    } else if(route==3) {
        if(stage==0) note="Recover the three cells on the snowfield.";
        if(stage==1) note="Bring the cells to Pip by the water.";
        if(stage==2 && hint!=2) { title="Round the inlet"; note="Follow Pip around the water to reach the beacon."; }
        if(stage==3) note="Stand beside Pip and restart the fjord beacon.";
        if(stage==4) { title="Rime Sound is clear!"; note="The beacon marks a safe passage through the fjord."; }
    }
    rgb(c,.46,.98,.90);
    text(c,52,63,19,route==3?"I C E B O U N D":route?"S T O R M    S I G N A L":"B E A C O N    R E S C U E",true);
    char label[96];
    snprintf(label,sizeof(label),"%02d:%02d",seconds/60,seconds%60);
    text(c,width-146,64,23,label,false);
    const char *save=app.rescue[7]==1?"Progress saved":app.rescue[7]==2?"Loaded   /   Space to resume":
        app.rescue[7]==3?"Checkpoint unavailable":app.rescue[7]==4?"Autoplay   /   Move to take over":"K  Save     L  Load";
    text(c,width-54-ui_measure(UI_MONO,16,save),102,16,save,false);
    for(int i=0;i<3;i++){
        double x=54+i*39;
        ui_outline(x,87,26,15,0,2,c->ink);
        panel(c,x+26,91,4,7);
        if(i<cells){ panel(c,x+3,90,20,9); }
    }
    snprintf(label,sizeof(label),"%d / 3",cells);
    text(c,182,101,17,label,true);
    if(route) {
        rgb(c,1.,.80,.45);
        text(c,54,140,16,route==3?"RIME SOUND   /   FJORD BEACON":route==1?"01   /   DISTRESS CALL":"02   /   GUIDE THE CREW",true);
    }
    if(stage<4 && !paused) {
        if(route==3 && stage>0 && app.trail) trail_panel(width);
        // A rotating compass also works when the target is behind the player.
        ui_rect(width*.5-33,32,66,66,33,0x040e17c2);
        arrow(width*.5,65,angle*.01745329252,21,0x6effe0ff);
        snprintf(label,sizeof(label),"%s   %d m",target,distance);
        rgb(c,1,1,1);
        text(c,(width-ui_measure(UI_MONO,19,label))*.5,128,19,label,false);
    }
    c->y=height-900;
    rgb(c,.98,.99,1.);
    text(c,50,755,45,paused?"Paused":title,true);
    text(c,53,796,20,paused?"Press Space to resume.":note,true);
    if(!paused) {
        rgb(c,.48,.96,.84);
        panel(c,width-346,748,294,58);
        rgb(c,.013,.068,.087);
        text(c,width-326,783,18,action,true);
        text(c,width-126,783,15,"ENTER",false);
    }
    const Pill left_r[] = {
        {"WASD", "Walk", false}, {"Arrows / Drag", "Look", false}, {"J", "Jump", false}
    };
    const Pill right_r[] = {
        {"Esc", "Exit", false}, {"R", "Restart", false}, {"M", "Mute", false},
        {"9", "Ambience", false}, {"Space", "Pause", false}
    };
    double lx = draw_pills_left(c, 52.0, 862.0, left_r, 3, width - 220.0);
    draw_pills_right(c, width - 52.0, lx + 20.0, 862.0, right_r, 5);
}

static void draw_compass_box(Hud *c, double width, int resident, unsigned flags) {
    const char *names[]={"Cape Aster","Rime Sound","Ember Cay","Grid"};
    const char *compass[]={"N","NE","E","SE","S","SW","W","NW"};
    int octant=((app.heading+22)/45)%8;
    char bearing[32];
    snprintf(bearing,sizeof(bearing),"%03d° %s",app.heading,compass[octant]);
    Hud previous=*c;
    c->x=width*.5; c->y=63;
    rgba(c,.008,.025,.043,.70);
    panel(c,-279,-23,558,46);
    rgb(c,.51,.98,.91);
    text(c,-41,7,19,bearing,false);
    for(int dir=-1;dir<=1;dir+=2) {
        int id=resident+dir;
        bool available=id>=0 && id<3;
        double x=dir<0?-257:96;
        rgb(c,.55,.76,.84);
        text(c,x,6,15,dir<0?"W":"E",true);
        bool toward=dir<0?octant>=5 && octant<=7:octant>=1 && octant<=3;
        if(available) rgb(c,toward?.98:.76,toward?.84:.84,toward?.51:.92);
        text(c,x+31,6,16,available?names[id]:"Map edge",true);
        rgba(c,.67,.89,.95,.37);
        panel(c,dir*76,-12,1,24);
    }
    if(flags&512) {
        rgba(c,.008,.025,.043,.72);
        panel(c,-167,26,334,34);
        rgb(c,.87,.96,1.);
        text(c,-145,48,15,"Autopilot    /    Move to take over",false);
    }
    *c=previous;
}

static void format_subtitle(char *info, size_t cap, int view, unsigned flags, int resident, unsigned colonies) {
    const char *types[]={"Temperate forest","Glacier fjords","Sandstone mesas","Drafting grid"};
    const char *detail[]={"","FOUR PLANETS   /   ONE MOON","OCEAN WORLD   /   CAPE ASTER BELOW",
        "GAS GIANT   /   ICE AND DUST RINGS","ROCKY MOON   /   ORBITS NERIS","SURVEY FORMATION",
        "INNER PLANET   /   BASALT","ICE WORLD   /   OUTER ORBIT",""};
    if(view==0 && (flags&4)) snprintf(info,cap,"PROBE NETWORK   /   %u OF 2,400 SYSTEMS REACHED",colonies);
    else if(view==0) {
        char count[18];
        if(app.count==1000000) snprintf(count,sizeof(count),"1,000,000");
        else if(app.count>=1000) snprintf(count,sizeof(count),"%d,%03d",app.count/1000,app.count%1000);
        else snprintf(count,sizeof(count),"%d",app.count);
        snprintf(info,cap,"SPIRAL  10036    /    %s STARS    /    2,400 SYSTEMS",count);
    } else if(view==8) snprintf(info,cap,"NERIS    /    %s    /    %u m ABOVE GROUND",types[resident],colonies);
    else if(view==2 || view==5) snprintf(info,cap,"%s    /    %u IN TRAFFIC    /    T  TOGGLE",
        view==2?"OCEAN WORLD":"18 SURVEY CRAFT",colonies);
    else snprintf(info,cap,"%s",detail[view]);
}

// Cache the premultiplied instrument texture until the visible state changes.
// All glyphs and panels now redraw in one batch with no CPU raster upload.
static bool instruments(unsigned flags,unsigned colonies) {
    unsigned hud_flags=flags & ~4096u;
    uint64_t key=((((uint64_t)app.view*8192+hud_flags)*41+(app.exposure+20))*11+app.sunlight)*11+app.clouds;
    key=(key<<32)|colonies;
    if(app.hud_key==key) return true;
    if(key>>32==app.hud_key>>32 && app.now-app.last_hud<100000000) return true;
    double scale=fmin(app.width/1600.,app.height/900.);
    double width=app.width/scale, height=app.height/scale;
    if(!ui_begin_texture(app.hud,app.width,app.height,scale,true)) return false;
    Hud hud={0};
    Hud *c=&hud;
    app.last_hud=app.now;
    if(app.game) {
        rescue_panel(c,flags,width,height);
        goto upload_panel;
    }
    rgb(c,.47,.94,.88);
    float px=71+26*cosf(.55f),py=64-26*sinf(.55f);
    for(int i=1;i<=48;i++) {
        float a=i*6.2831853f/48;
        float x=71+26*(cosf(a)*cosf(.55f)+.39f*sinf(a)*sinf(.55f));
        float y=64+26*(.39f*sinf(a)*cosf(.55f)-cosf(a)*sinf(.55f));
        ui_line(px,py,x,y,1.8f,c->ink);
        px=x; py=y;
    }
    ui_rect(65,58,12,12,6,c->ink);
    text(c,112,70,19,"P A R A L L A X",true);
    const char *names[]={"Cape Aster","Rime Sound","Ember Cay","Grid"};
    const char *types[]={"Temperate forest","Glacier fjords","Sandstone mesas","Drafting grid"};
    int resident=app.chart[3],selected=app.chart[4];
    bool loading=resident!=selected;
    const char *titles[]={"Tidal","Helion","Neris","Vesper","Luma","Kite 01","Cinder","Frost",names[resident]};
    int view=app.view;
    bool walking=flags&32, transfer=flags&64, transit=flags&128;
    const char *state=flags&2?"II   PAUSED":transit?(flags&256?"●   ASCENT":"●   DESCENT"):view!=8?"●   IN ORBIT":
                      transfer?(walking?"●   TAKING OFF":"●   LANDING"):walking?"●   ON FOOT":"●   FLIGHT";
    text(c,width-202,69,16,state,false);
    if(view==8 && !walking && !transfer && !transit && !(flags&8)) {
        draw_compass_box(c,width,resident,flags);
    }
    if((flags&8) && !transit) {
        double x=width-366;
        rgba(c,.011,.031,.051,.92);
        int rows=1+(view!=0)+(view==8)+(view==8 || view==2);
        panel(c,x,102,310,100+33*rows);
        rgb(c,.47,.94,.88);
        text(c,x+20,139,16,"SCENE CONTROLS",true);
        char settings[72];
        rgb(c,.94,.97,1.);
        int y=181;
        snprintf(settings,sizeof(settings),"[ ]   Exposure     %+.1f EV",app.exposure/10.);
        text(c,x+20,y,15,settings,false);
        if(view==8) {
            snprintf(settings,sizeof(settings),", .   Sun height   %d%%",app.sunlight*10);
            text(c,x+20,y+=33,15,settings,false);
        }
        if(view==8 || view==2) {
            snprintf(settings,sizeof(settings),"- +   Cloud cover  %d%%",app.clouds*10);
            text(c,x+20,y+=33,15,settings,false);
        }
        if(view!=0) text(c,x+20,y+=33,15,flags&16?"V     Wireframe    ON":"V     Wireframe    OFF",false);
        rgb(c,.66,.75,.82);
        text(c,x+20,y+34,14,"0  Defaults        I  Close",false);
    }
    if(app.chart[0] && app.island) {
        rgb(c,.50,.98,.90);
        text(c,54,166,16,"N E R I S     /     L A N D I N G   S I T E S",true);
        for(int i=0;i<3;i++) {
            double y=188+92*i;
            bool focus=i==selected;
            rgba(c,.01,.04,.07,focus?.95:.74);
            panel(c,52,y,347,82);
            rgb(c,.50,.98,.90);
            if(focus) { panel(c,52,y,4,82); }
            char index[8];
            snprintf(index,sizeof(index),"0%d",i+1);
            text(c,76,y+49,20,index,false);
            if(!focus) rgb(c,.87,.93,1.);
            text(c,131,y+35,23,names[i],true);
            rgb(c,.77,.86,.94);
            text(c,132,y+61,16,types[i],false);
        }
        Hud previous=*c;
        c->x=width-590; c->y=152;
        rgba(c,.01,.04,.065,.96);
        panel(c,-19,-64,550,638);
        rgb(c,.47,.94,.88);
        text(c,0,-25,21,names[resident],true);
        text(c,243,-25,16,"4.1 km",false);
        text(c,386,-25,16,"L   Close",false);
        ui_image(app.island,c->x,c->y,512,512);
        for(int i=1;i<8;i++) {
            rgba(c,.64,.94,.94,.18);
            ui_line(c->x+i*64,c->y,c->x+i*64,c->y+512,1,c->ink);
            ui_line(c->x,c->y+i*64,c->x+512,c->y+i*64,1,c->ink);
        }
        rgb(c,1.,.78,.39);
        ui_rect(c->x+251-218./8,c->y+251+1202./8,10,10,5,c->ink);
        text(c,241,435,16,"Beacon",true);
        bool bad=app.chart[0]==3;
        if(app.chart[0]>1) {
            double u=256+app.chart[1]/8.,v=256+app.chart[2]/8.;
            ui_outline(c->x+u-10,c->y+v-10,20,20,10,6,0x000000a1);
            ui_outline(c->x+u-10,c->y+v-10,20,20,10,3,bad?0xff523bff:0xffffffff);
        }
        rgb(c,1,bad?.62:1,bad?.4:1);
        if(loading) {
            rgba(c,.01,.04,.07,.61);
            panel(c,0,0,512,512);
            rgb(c,.48,.97,.90);
            panel(c,0,517,512.*app.chart[5]/2049.,4);
            char progress[100];
            snprintf(progress,sizeof(progress),"Charting %s    /    %d%%",names[selected],100*app.chart[5]/2049);
            text(c,0,551,18,progress,true);
        } else text(c,0,551,18,bad?"Choose dry land inside the island.":app.chart[0]==2?"Pin set. Arrive 60 m above this spot.":"Click land for a pin or fly to the coast.",true);
        *c=previous;
    }
    if(app.placing) {
        double x=width-366;
        rgba(c,.011,.031,.051,.93);
        panel(c,x,346,310,368);
        rgb(c,.47,.94,.88);
        char line[80];
        snprintf(line,sizeof(line),"OBJECT    %02d / %02d",app.editor[0]+1,app.editor[1]);
        text(c,x+20,381,16,line,true);
        rgb(c,.66,.92,.88);
        snprintf(line,sizeof(line),"Site  X %+d  Y %d  Z %+d m",app.editor_xyz[0],app.editor_xyz[1],app.editor_xyz[2]);
        text(c,x+20,409,14,line,false);
        rgb(c,.94,.97,1.);
        snprintf(line,sizeof(line),"1 2   Rotation      %3d°",app.editor[3]);
        text(c,x+20,441,15,line,false);
        snprintf(line,sizeof(line),"3 4   Height        %3d m",app.editor[2]);
        text(c,x+20,469,15,line,false);
        text(c,x+20,497,15,"Right click  Move to land",false);
        text(c,x+20,525,15,"Arrows  Nudge     B  Focus",false);
        text(c,x+20,553,15,"N  Copy     Tab  Select",false);
        text(c,x+20,581,15,"X  Remove   Z/Sh+Z Undo/Redo",false);
        text(c,x+20,609,15,"K  Save     L  Load",false);
        text(c,x+20,637,15,app.selected_slot?"T  Model   B  /  secondary":"T  Model   A  /  primary",false);
        const char *message[]={"Select a spot on the island","Layout changed","Island layout saved",
            "Island layout loaded","Choose dry ground","16 object limit","Keep one object","Could not save or load"};
        int state=app.editor[4];
        rgb(c,state>3?1.:.47,state>3?.68:.94,state>3?.42:.88);
        if(state>=0 && state<8) text(c,x+20,681,15,message[state],false);
    }
    if((flags&2048) && !app.chart[0]) draw_telemetry_card(c,resident,selected,app.chart[5]);
    if(flags&1024) draw_controls_card(c,width);
    c->y=height-900;
    rgb(c,.95,.97,1.);
    text(c,50,765,48,titles[view],true);
    char info[140];
    format_subtitle(info,sizeof(info),view,flags,resident,colonies);
    text(c,53,804,16,info,false);
    const char *action=app.chart[0]?(loading?(app.chart[6]?"Flight queued":"Queue flight"):app.chart[0]==2?"Fly to pin":app.chart[0]==3?"Pick a site":"Fly to coast"):transit?"Skip flight":view==0?"Visit Helion":view==1?"Orbit Neris":view==2?(walking || transfer?"Resume at coast":"Fly to the coast"):
                       view==8?(transfer?"Finish now":walking?"Take off":"Land here"):"Return to Neris";
    rgb(c,.49,.93,.86);
    panel(c,width-346,748,294,58);
    rgb(c,.013,.068,.087);
    text(c,width-326,783,17,action,true);
    text(c,width-126,783,14,"ENTER",false);
    Pill left[6];
    int nleft = 0;
    if(view==0) {
        left[nleft++]=(Pill){"Drag","Orbit",false}; left[nleft++]=(Pill){"Scroll","Zoom",false};
        left[nleft++]=(Pill){"1-3","Views",false}; left[nleft++]=(Pill){"G","Probes",false};
    } else if(transit) {
        left[nleft++]=(Pill){"P","Reverse",false}; left[nleft++]=(Pill){"Enter","Skip",false};
    } else if(view==8 && transfer) {
        left[nleft++]=(Pill){"Enter","Finish",false}; left[nleft++]=(Pill){"Bksp","Orbit",false};
    } else if(view==8 && walking) {
        left[nleft++]=(Pill){"WASD","Walk",false}; left[nleft++]=(Pill){"J","Jump",false};
        left[nleft++]=(Pill){"G","Crate",false}; left[nleft++]=(Pill){"L","Islands",false};
        left[nleft++]=(Pill){"P","Orbit",false};
    } else if(view==8) {
        left[nleft++]=(Pill){"WASD","Fly",false}; left[nleft++]=(Pill){"E/C","Alt",false};
        left[nleft++]=(Pill){"Y","Pip",false}; left[nleft++]=(Pill){"L","Islands",false};
        left[nleft++]=(Pill){"P","Orbit",false};
    } else if(app.chart[0]) {
        left[nleft++]=(Pill){"1-3","Island",false}; left[nleft++]=(Pill){"Click","Pin",false};
        left[nleft++]=(Pill){"Enter","Fly",false}; left[nleft++]=(Pill){"L","Close",false};
    } else if(view==2) {
        left[nleft++]=(Pill){"L","Map",false}; left[nleft++]=(Pill){"Tab","Body",false};
        left[nleft++]=(Pill){"Drag","Orbit",false}; left[nleft++]=(Pill){"Scroll","Zoom",false};
    } else {
        left[nleft++]=(Pill){"Tab","Body",false}; left[nleft++]=(Pill){"Drag","Orbit",false};
        left[nleft++]=(Pill){"Scroll","Zoom",false}; left[nleft++]=(Pill){"Bksp","Back",false};
    }
    const Pill right[] = {
        {"Q", "Quit", false},
        {"F1", "Controls", (flags & 1024) != 0},
        {"F3", "Perf", (flags & 2048) != 0},
        {"I", "Edit", (flags & 8) != 0},
        {"Space", "Pause", (flags & 2) != 0},
        {"M", "Mute", false},
        {"H", "Hide", false}
    };
    double left_end = draw_pills_left(c, 52.0, 862.0, left, nleft, width - 220.0);
    draw_pills_right(c, width - 52.0, left_end + 20.0, 862.0, right, 7);
upload_panel:
    ui_end();
    app.hud_key=key;
    return true;
}

int px_lines(void) {
    int w=0,h=0;
    return SDL_GetWindowSizeInPixels(app.window,&w,&h) && h>0?h:1080;
}

double px_aspect(void) {
    int w=0,h=0;
    if(!SDL_GetWindowSizeInPixels(app.window,&w,&h) || w<=0 || h<=0) return 16./9.;
    if(studio_active()) {
        int x,y,vw,vh;
        studio_view(w,h,&x,&y,&vw,&vh);
        return (double)vw/vh;
    }
    return (double)w/h;
}

int px_root(unsigned char *buf,size_t n) {
    const char *dir=SDL_GetBasePath();
    if(!dir || strlen(dir)>=n) return -1;
    memcpy(buf,dir,strlen(dir));
    return (int)strlen(dir);
}

// Called only for an explicit save/load. SDL creates the platform-specific
// preferences directory. The caller owns the output and receives a byte count.
static int pref_dir(const char *owner,const char *name,unsigned char *out,size_t capacity) {
    if(!out || capacity<2) return -1;
    char *dir=SDL_GetPrefPath(owner,name);
    if(!dir) return -1;
    size_t n=strlen(dir);
    int result=-1;
    if(n>0 && n<capacity && n<=INT32_MAX) {
        memcpy(out,dir,n+1);
        result=(int)n;
    }
    SDL_free(dir);
    return result;
}
// Tempest. Its first saves went to ApexForge/Parallax. Where that folder exists
// it stays in use, but a game that somebody exports never makes one.
int px_save_dir(unsigned char *out,size_t capacity) {
    int n=pref_dir("Parallax","Tempest",out,capacity);
    if(n<=0) return n;
    char old[4096];
    int size=SDL_snprintf(old,sizeof old,"%s../../ApexForge/Parallax",(const char*)out);
    if(size<0 || size>=(int)sizeof old || !SDL_GetPathInfo(old,NULL)) return n;
    return pref_dir("ApexForge","Parallax",out,capacity);
}
int px_play_dir(unsigned char *out,size_t capacity) { return pref_dir("Parallax","Games",out,capacity); }

int px_input(float *delta,size_t len) {
    if(len!=10) return -1;
    if(studio_active()) return studio_input(app.window,delta);
    SDL_Event e;
    while(SDL_PollEvent(&e)) {
        int game=play_event(&e);
        if(game>=0) { if(game) return game; continue; }
        switch(e.type) {
        case SDL_EVENT_QUIT: case SDL_EVENT_WINDOW_CLOSE_REQUESTED: return 'q';
        case SDL_EVENT_WINDOW_FOCUS_LOST:
            app.focus_lost = true;
            for (int k = 0; k < 10; k++) delta[k] = 0.f;
            break;
        case SDL_EVENT_WINDOW_FOCUS_GAINED:
            app.focus_lost = false;
            break;
        case SDL_EVENT_MOUSE_BUTTON_DOWN:
            app.focus_lost = false;
            if(app.placing && e.button.button==SDL_BUTTON_RIGHT) {
                int w=0,h=0;
                if(SDL_GetWindowSize(app.window,&w,&h) && h>0) {
                    delta[8]=(2.f*e.button.x-w)/h;
                    delta[9]=1.f-2.f*e.button.y/h;
                    return 132;
                }
            }
            if(e.button.button==SDL_BUTTON_LEFT && app.show_hud) {
                int w=0,h=0;
                SDL_GetWindowSize(app.window,&w,&h);
                float scale=fminf(w/1600.f,h/900.f);
                float x=w-e.button.x,y=h-e.button.y;
                if(app.chart[0] && scale>0) {
                    float left=e.button.x/scale,top=e.button.y/scale-188.f;
                    if(left>=52 && left<=399 && top>=0 && top<276 && fmodf(top,92)<82) return '1'+(int)(top/92);
                    float u=(590.f-x/scale)/512.f,v=(e.button.y/scale-152.f)/512.f;
                    if(u>=0 && u<=1 && v>=0 && v<=1) {
                        delta[8]=u; delta[9]=v; return 133;
                    }
                }
                if(x>=52*scale && x<=346*scale && y>=94*scale && y<=152*scale) return 127;
            }
            break;
        case SDL_EVENT_MOUSE_MOTION:
            if(e.motion.state & SDL_BUTTON_LMASK) {
                delta[0]+=e.motion.xrel;
                delta[1]+=e.motion.yrel;
            }
            break;
        case SDL_EVENT_MOUSE_WHEEL:
            delta[2]+=e.wheel.y*(e.wheel.direction==SDL_MOUSEWHEEL_FLIPPED?-1:1);
            break;
        case SDL_EVENT_KEY_DOWN:
            app.focus_lost = false;
            if(app.placing) {
                bool fast = (e.key.mod & SDL_KMOD_SHIFT) != 0;
                bool ctrl = (e.key.mod & SDL_KMOD_CTRL) != 0;
                if(e.key.key==SDLK_LEFT) return fast ? 136 : 128;
                if(e.key.key==SDLK_RIGHT) return fast ? 137 : 129;
                if(e.key.key==SDLK_UP) return fast ? 138 : 130;
                if(e.key.key==SDLK_DOWN) return fast ? 139 : 131;
                if(fast && e.key.key==SDLK_1) return 140;
                if(fast && e.key.key==SDLK_2) return 141;
                if((fast && e.key.key==SDLK_Z) || (ctrl && e.key.key==SDLK_Y)) return 142;
            }
            if(e.key.repeat) break;
            if(e.key.key==SDLK_F1) return 134;
            if(e.key.key==SDLK_F3) return 135;
            if(e.key.key==SDLK_ESCAPE) return 27;
            if(e.key.key==SDLK_KP_ENTER) return 13;
            if(e.key.key==SDLK_F || e.key.key==SDLK_F11) {
                SDL_SetWindowFullscreen(app.window,!(SDL_GetWindowFlags(app.window)&SDL_WINDOW_FULLSCREEN));
                break;
            }
            if(e.key.key<127) return (int)e.key.key;
            break;
        }
    }
    if(app.windowed && app.focus_lost) return 0;
    const bool *held=SDL_GetKeyboardState(NULL);
    delta[3]=held[SDL_SCANCODE_W]-held[SDL_SCANCODE_S];
    delta[4]=held[SDL_SCANCODE_D]-held[SDL_SCANCODE_A];
    delta[5]=held[SDL_SCANCODE_E]-held[SDL_SCANCODE_C];
    delta[6]=app.placing?0:held[SDL_SCANCODE_RIGHT]-held[SDL_SCANCODE_LEFT];
    delta[7]=app.placing?0:held[SDL_SCANCODE_UP]-held[SDL_SCANCODE_DOWN];
    if(app.windowed && !app.replay && (held[SDL_SCANCODE_LSHIFT] || held[SDL_SCANCODE_RSHIFT])) delta[9]=1.f;
    return 0;
}

static void scene(GLuint id,const GalaxyLocs *l,const float *axes,float distance,float t) {
    glUseProgram(id);
    if(l->basis>=0) glUniformMatrix3fv(l->basis,1,GL_FALSE,axes);
    if(l->distanceToCore>=0) glUniform1f(l->distanceToCore,distance);
    if(l->time>=0) glUniform1f(l->time,t);
    if(l->resolution>=0) glUniform2f(l->resolution,(float)app.rw,(float)app.rh);
}

static void galaxy(const float *axes,float distance,float t,float front,int flags) {
    glBindTexture(GL_TEXTURE_2D,app.cloud);
    scene(app.volume,&app.volume_loc,axes,distance,t);
    triangle(app.volume);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE,GL_ONE);
    scene(app.stars,&app.stars_loc,axes,distance,t);
    float scale=150000.f/(float)app.count;
    glUniform1f(app.stars_loc.weight,fminf(scale,2.f));
    glBindVertexArray(app.vao[1]);
    glDrawArrays(GL_POINTS,0,app.count);
    if(flags&4) {
        glBlendFunc(GL_SRC_ALPHA,GL_ONE_MINUS_SRC_ALPHA);
        scene(app.links,&app.links_loc,axes,distance,t);
        glUniform1f(app.links_loc.front,front);
        glBindVertexArray(app.vao[2]);
        glUniform1i(app.links_loc.points,0); glDrawArrays(GL_LINES,0,app.edges);
        glUniform1i(app.links_loc.points,1); glDrawArrays(GL_POINTS,0,app.edges);
    }
    glDisable(GL_BLEND);
}

// Every scene writes linear color to the same target before the final grade.
// Keep out-of-band checks (for example, reading both sides of a seam)
// off the screen and out of the measured swaps. A hidden replay is unchanged.
int px_replay_end(uint64_t frames) {
    if(!app.replay || !app.windowed) return 0;
    app.windowed=false;
    if(!app.present || present_count(app.present)!=frames || app.present->swaps!=PRESENT_WARMUP+frames) {
        fprintf(stderr,"Present | incomplete replay, expected %" PRIu64 " measured swaps\n",frames);
        return -1;
    }
    fprintf(stderr,"Present replay | %" PRIu64 " frames | frame 0 at swap #%d\n",frames,PRESENT_WARMUP+1);
    return 0;
}

// config contains view, display flags, telemetry, exposure, sun and cloud levels.
int px_draw(const float *data,size_t n,const float *ships,size_t ns,
            const float *extra,size_t nx,const int *tiles,size_t nt,
            const float *motion,size_t nm,const int *config,size_t nc,const int *status,size_t nh,const float *l,size_t nl,float time,float front) {
    if(app.replay && app.windowed) {
        SDL_Event event;
        while(SDL_PollEvent(&event)) {
            if(event.type==SDL_EVENT_QUIT || event.type==SDL_EVENT_WINDOW_CLOSE_REQUESTED ||
               (event.type==SDL_EVENT_KEY_DOWN && event.key.key==SDLK_ESCAPE)) {
                fprintf(stderr,"Present | replay cancelled\n");
                return -1;
            }
        }
    }
    Uint64 draw_start=app.present?SDL_GetTicksNS():0;
    if(!config || nc!=33) return -1;
    if(app.grid) {
        // The stage never accepts an island transfer, an orbital camera or a
        // tile stream. Reject stale submissions before starting a GPU query.
        if(config[22]!=LAND_GRID || config[23]!=LAND_GRID || config[0]!=8 ||
           config[19] || (config[1]&128) || front!=1.f || !data || n!=5 ||
           !extra || nx<16 || nx%16 || nx>(PROP_LIMIT+1)*16 ||
           nt || config[26]!=-1 || config[27] || config[28] || config[29]) return -1;
    } else if((unsigned)config[22]>2 || (unsigned)config[23]>2) return -1;
    if((unsigned)config[6]>=PROP_LIMIT || (unsigned)config[7]>PROP_LIMIT || config[0]<0 || config[0]>8 || resize()<0) return -1;
    if((nh!=0 && nh!=sizeof(app.rescue)/sizeof(app.rescue[0])) || nl%4 || nl>12) return -1;
    bool render_world=studio_needs_world();
    if(render_world) {
        if(app.grid) storm_upload(0.f,time,1,0);
        else storm_upload(app.storm,time,app.safe_fx,app.village);
        prop_lights(l,nl,time);
    }
    app.game=nh!=0;
    if(memcmp(app.chart,config+19,sizeof(app.chart))) {
        memcpy(app.chart,config+19,sizeof(app.chart));
        app.hud_key=UINT64_MAX;
    }
    if(app.game && (app.rescue[6]!=status[6] || app.hdr_view<0)) {
        SDL_SetWindowTitle(app.window,status[6]==3?"Parallax   /   Icebound":status[6]?"Parallax   /   Storm Signal":"Parallax   /   Beacon Rescue");
    }
    if(app.game && memcmp(app.rescue,status,sizeof(app.rescue))) {
        memcpy(app.rescue,status,sizeof(app.rescue));
        app.hud_key=UINT64_MAX;
    }
    app.now=app.replay?app.now+16666667:SDL_GetTicksNS();
    int flags=config[1];
    app.view=config[0]; app.exposure=config[3]; app.sunlight=config[4]; app.clouds=config[5];
    glActiveTexture(GL_TEXTURE0);
    app.show_hud=(flags&1)!=0;
    app.placing=app.view==8 && (flags&8) && !(flags&(64|128));
    if(app.show_hud && app.view==8 && !app.game && !(flags&(8|32|64|128)) && n>=5) {
        int heading=((int)lroundf(fmodf(data[3],6.283185307f)*57.2957795f)+360)%360;
        if(heading!=app.heading) { app.heading=heading; app.hud_key=UINT64_MAX; }
    }
    if(app.placing && (memcmp(config+6,app.editor,sizeof(app.editor))!=0 ||
       memcmp(config+30,app.editor_xyz,sizeof(app.editor_xyz))!=0)) {
        memcpy(app.editor,config+6,sizeof(app.editor));
        memcpy(app.editor_xyz,config+30,sizeof(app.editor_xyz));
        app.selected_slot=studio_active()?prop_slot_at((size_t)config[6]):(config[12]>>(config[6]&15))&1;
        app.hud_key=UINT64_MAX;
    }
    if(app.show_hud && !instruments((unsigned)flags,(unsigned)config[2])) return failure("HUD draw");
    int qslot=app.gpu_q_cursor;
    // Blood interprets zero as unavailable. Never attribute a delayed sample twice.
    app.last_gpu_ns=0;
    if(app.gpu_q_pending[qslot]) {
        GLuint ready=0;
        glGetQueryObjectuiv(app.gpu_queries[qslot],GL_QUERY_RESULT_AVAILABLE,&ready);
        if(ready) {
            GLuint64 ns=0;
            glGetQueryObjectui64v(app.gpu_queries[qslot],GL_QUERY_RESULT,&ns);
            app.last_gpu_ns=(uint64_t)ns;
            if(app.present) present_gpu(app.present,app.gpu_swap[qslot],app.last_gpu_ns);
            app.gpu_q_pending[qslot]=false;
        }
    }
    bool timing_gpu=!app.gpu_q_pending[qslot];
    if(timing_gpu) glBeginQuery(GL_TIME_ELAPSED,app.gpu_queries[qslot]);
    if(!render_world) {
        // The welcome page covers the whole window. Drop old samples before
        // reopening the live preview and keep UI timing and swaps intact.
        history_begin(false,data,time);
        passes_begin(app.passes,false);
        glBindFramebuffer(GL_FRAMEBUFFER,0);
        glClear(GL_COLOR_BUFFER_BIT);
        goto overlays;
    }
    glBindFramebuffer(GL_FRAMEBUFFER,app.framebuffer);
    glViewport(0,0,app.rw,app.rh);
    bool passage=app.view==8 && (flags&128);
    if(app.grid && land_stage_proof(studio_proof())) px_cut();
    // The history pass reprojects with the editor's lens and tracks its props.
    history_begin(!play.on && (!play.dressed || (regions_active() && !studio_active())) && app.view==8 && n>=5 && front>=1.f && !(flags&(128|16)),data,time);
    if(passage || (app.view==2 && app.hdr_view==8)) app.changed=0;
    else if ((app.windowed || app.replay) && app.hdr_view>=0 && app.hdr_view!=app.view) {
        glBindTexture(GL_TEXTURE_2D,app.previous);
        glCopyTexSubImage2D(GL_TEXTURE_2D,0,0,0,0,0,app.rw,app.rh);
        app.changed=app.now;
        app.prior=app.hdr_view;
    }
    app.hdr_view=app.view;
    passes_begin(app.passes,app.view==8 && front>=1.f);
    if(app.view==0) {
        if(n!=10) return -1;
        galaxy(data,data[9],time*.018f,front,flags);
    } else if(app.view==8) {
        // Render the island from orbit, then overlap the two cameras across
        // a short, footprint-matched altitude range using the same height grid.
        if((n!=5 && n!=43) || front<0.f || front>1.f || (front<1.f && n!=43)) return -1;
        if(front<1.f) {
            // During the overlap the two colour targets have the same size
            // and format. Draw the orbit directly into the texture the fade
            // samples. The terrain clears depth before reusing it.
            if(front>0.f && !attach(app.previous)) return failure("orbit framebuffer");
            land_bind_atlas();
            if(sky_draw(app.cloud,app.vao[0],data+5,38,ships,ns,NULL,0,app.rw,app.rh,8,0,app.chart[3],0)<0)
                return failure("planet approach");
            if(front>0.f && !attach(app.hdr)) return failure("terrain framebuffer");
        }
        if(front>0.f) {
            land_options(flags&16,app.clouds*.1f,app.chart[3]);
            if(prop_shadow(extra,nx,(unsigned)config[12],motion,nm)<0) return failure("shadow map");
            passes_end(app.passes,P_SHADOW);
            if(temporal.active) px_scene_viewport(app.rw,app.rh);
            play_dress(data);
            if(regions_active() && (play.on || play.dressed)) {
                if(regions_draw(data,play.stage,play_lens(),app.rw,app.rh)<0) return failure("world");
            } else if(play.on || play.dressed) {
                if(!app.grid || !play_ground(data,app.rw,app.rh)) return failure("game ground");
            } else if(land_draw(data,5,time,app.sunlight*.1f,app.rw,app.rh,tiles,nt,config+26)<0) return failure("terrain");
            passes_end(app.passes,P_LAND);
            prop_atmosphere(app.chart[3],config[28]!=0,config[28]!=0?(float)(app.chart[3]-1)*4096.f+data[0]:0.f,app.clouds*.1f);
            if(prop_draw(data,extra+16,nx-16,app.sunlight*.1f,(float)app.rw/app.rh,
                         app.placing && !studio_nothing()?config[6]:-1,flags&16,time,motion,nm,config+13,temporal.active && temporal.motion)<0) return failure("prop");
            if(!draw_gates(data,time)) return failure("gate");
            if((play.on || play.dressed) && !play_water(data,app.rw,app.rh)) return failure("game water");
            if(play.on && (!play_weather(data,app.rw,app.rh) || !play_effects(data,app.rw,app.rh))) return failure("game effects");
            if(!passage && data[1]<350.f) land_snow(app.quality);
            passes_end(app.passes,P_ACTORS);
        }
    } else if(sky_draw(app.cloud,app.vao[0],data,n,ships,ns,extra,nx,app.rw,app.rh,
                       app.view,flags&16,app.chart[3],(flags&4096)!=0)<0) return failure("3D scene");
    bool cinema=app.view==8 && near_draw(data);
    glBindFramebuffer(GL_FRAMEBUFFER,0);
    GLuint resolved=history_draw(data,time,motion,nm,config+13);
    passes_end(app.passes,P_HISTORY);
    if(resolved) {
        glBindFramebuffer(GL_FRAMEBUFFER,0);
        glActiveTexture(GL_TEXTURE4);
        glBindTexture(GL_TEXTURE_2D,resolved);
    }
    glViewport(app.vx,app.height-app.vy-app.vh,app.vw,app.vh);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D,app.hdr);
    if(!play.on && !play.dressed) glGenerateMipmap(GL_TEXTURE_2D); // Only bloom reads them.
    passes_end(app.passes,P_MIPS);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D,app.hud);
    glActiveTexture(GL_TEXTURE2);
    glBindTexture(GL_TEXTURE_2D,app.previous);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D,app.depth);
    if(cinema) near_bind();
    glUseProgram(app.finish);
    glUniform1f(app.finish_loc.field,play_lens());
    glUniform1i(app.finish_loc.game,play.on || play.dressed);
    if(play.on || play.dressed) glUniform4fv(app.finish_loc.look,PLAY_LENS/4,play.stage);
    glUniform1i(app.finish_loc.quality,app.quality);
    glUniform1i(app.finish_loc.cinema,cinema);
    glUniform1i(app.finish_loc.history,resolved?(temporal.viewport?2:1):0);
    bool lit=app.view==8 && nl==4 && l[3]>1.f;
    bool squall=app.game && (app.rescue[6]==1 || app.rescue[6]==2) && app.view==8;
    glUniform3f(app.finish_loc.squall,squall?(lit?.33f:1.f):0.f,
                time,squall?data[3]:0.f);
    glUniform1i(app.finish_loc.restored,lit);
    if(lit) glUniform4fv(app.finish_loc.lens,1,l);
    if(lit || app.view==8) {
        glUniform4fv(app.finish_loc.camera,1,data);
        glUniform2f(app.finish_loc.beam,data[4],time*1.21f);
    }
    glUniform1i(app.finish_loc.coast,app.view==8 && front>=1.f && !(flags&16));
    float fade=app.changed?fminf(1.f,(app.now-app.changed)/650000000.f):1.f;
    glUniform1f(app.finish_loc.transition,fade);
    glUniform1f(app.finish_loc.islandWeight,passage?front:1.f);
    // A game sends its exposure with every picture, so that lightning reaches the final grade.
    glUniform1f(app.finish_loc.exposure,play.on?play.stage[11]:exp2f(app.exposure*.1f));
    glUniform1f(app.finish_loc.direction,app.view>app.prior?1.f:-1.f);
    glUniform1i(app.finish_loc.overlay,(flags&1)!=0);
    triangle(app.finish);
    passes_end(app.passes,P_FINISH);
overlays:
    if(studio_active()) {
        if(app.view!=8 || n<5 || !studio_draw(app.width,app.height,config,app.telemetry,data))
            return failure("workbench pass");
    }
    if(app.view==8 && !game_overlay(app.width,app.height,app.vx,app.vy,app.vw,app.vh,data))
        return failure("game overlay");
    if(!studio_covers_game() && !play_overlay()) return failure("game screen");
    passes_end(app.passes,P_OVERLAY);
    glActiveTexture(GL_TEXTURE0);
    if(timing_gpu) {
        glEndQuery(GL_TIME_ELAPSED);
        app.gpu_q_pending[qslot]=true;
        if(app.present) app.gpu_swap[qslot]=app.present->swaps+1;
        app.gpu_q_cursor=(qslot+1)&3;
    }
    if(app.windowed) {
        Uint64 ready=0;
        if(app.cap && app.presented) {
            Uint64 next=app.presented+1000000000u/app.cap;
            ready=SDL_GetTicksNS();
            if(next>ready) SDL_DelayPrecise(next-ready);
        }
        app.presented=SDL_GetTicksNS();
        if(!SDL_GL_SwapWindow(app.window)) return failure("present");
        if(app.present) present_record(app.present,draw_start,ready?ready:app.presented,app.presented,SDL_GetTicksNS());
    } else {
        unsigned char pixel[4];
        glReadPixels(0,0,1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel);
    }
    GLenum err=glGetError();
    if(err!=GL_NO_ERROR) { fprintf(stderr,"GL error 0x%x\n",err); return -1; }
    return 0;
}

int px_read(unsigned char *pixels,size_t size) {
    if(size!=(size_t)app.width*app.height*4 || app.windowed) return -1;
    glReadPixels(0,0,app.width,app.height,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
    return glGetError()==GL_NO_ERROR?0:failure("readback");
}

int px_save(const char *name,size_t len) {
    char path[4096];
    if(!len || len>=sizeof(path) || memchr(name,0,len)) return -1;
    memcpy(path,name,len); path[len]=0;
    SDL_Surface *im=SDL_CreateSurface(app.width,app.height,SDL_PIXELFORMAT_RGBA32);
    if(!im) return failure("capture");
    bool ok=px_read(im->pixels,(size_t)im->pitch*im->h)==0 && SDL_FlipSurface(im,SDL_FLIP_VERTICAL) && SDL_SavePNG(im,path);
    SDL_DestroySurface(im);
    return ok?0:failure("PNG");
}
