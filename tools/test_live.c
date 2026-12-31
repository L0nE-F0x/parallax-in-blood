// Preloaded into a desktop player by tools/test_live.py. It plays a script of
// gamepad, keyboard and mouse input, runs a 60 Hz clock unless LIVE_HZ is set,
// and writes down every frame and every sound sample. Two
// programs that follow the same rules then leave the same files.
//   LIVE_SCRIPT lines of "frame verb a b c", LIVE_OUT a folder
#define _GNU_SOURCE
#include <SDL3/SDL.h>
#include <SDL3/SDL_opengl.h>
#include <dlfcn.h>
#include <link.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

typedef struct { int frame; char verb[8]; int a,b,c; } Step;
static Step steps[512];
static bool on;
static int count,at,frame;
static int hz,stalls;
static long long delay_ms;
// A stall adds an entire frame of its own. Use absolute boundaries so
// rounding a 30 or 144 Hz interval never loses a tick at a whole second.
static long long frame_ns(void) {
    long long n=frame-stalls;
    return delay_ms*1000000+(hz?(n*1000000000+hz-1)/hz:n*16666667);
}
static long long sample_clock(void) {
    return delay_ms*48+(long long)(frame-stalls)*48000/(hz?hz:60);
}
static uintptr_t low,high;          // the program itself, not its libraries
static SDL_Joystick *pad;
static SDL_JoystickID pad_id;
static bool keys[SDL_SCANCODE_COUNT];
static FILE *frames,*sound,*mouse;
static long long put;               // bytes of sound handed over
static long long first_sound=-1;
static FILE *queue_profile;
static int poll_frame=-1;
static long long played;
static char out[512];

static void *next(const char *name) {
    void *f=dlsym(RTLD_NEXT,name);
    if(!f) { fprintf(stderr,"live: no %s\n",name); _exit(99); }
    return f;
}

static int program(struct dl_phdr_info *info,size_t size,void *data) {
    (void)size; (void)data;
    low=UINTPTR_MAX;
    for(int i=0;i<info->dlpi_phnum;i++) if(info->dlpi_phdr[i].p_type==PT_LOAD) {
        uintptr_t a=info->dlpi_addr+info->dlpi_phdr[i].p_vaddr,b=a+info->dlpi_phdr[i].p_memsz;
        if(a<low) low=a;
        if(b>high) high=b;
    }
    return 1; // the first entry is the program
}

__attribute__((constructor)) static void start(void) {
    const char *script=getenv("LIVE_SCRIPT"),*folder=getenv("LIVE_OUT");
    if(!script || !folder) return;
    const char *rate=getenv("LIVE_HZ");
    if(rate) {
        if(!strcmp(rate,"30")) hz=30;
        else if(!strcmp(rate,"60")) hz=60;
        else if(!strcmp(rate,"144")) hz=144;
        else { fprintf(stderr,"live: choose 30, 60 or 144 Hz\n"); _exit(99); }
    }
    on=true;
    dl_iterate_phdr(program,NULL);
    FILE *f=fopen(script,"r");
    char line[128];
    while(f && fgets(line,sizeof line,f) && count<512) {
        Step s={0};
        if(sscanf(line,"%d %7s %d %d %d",&s.frame,s.verb,&s.a,&s.b,&s.c)>=2) steps[count++]=s;
    }
    if(f) fclose(f);
    snprintf(out,sizeof out,"%s",folder);
    char path[600];
    if(getenv("LIVE_AUDIO_STRESS")) {
        snprintf(path,sizeof path,"%s/queue.txt",out);
        queue_profile=fopen(path,"w");
        if(!queue_profile) _exit(99);
    }
    snprintf(path,sizeof path,"%s/frames.txt",out); frames=fopen(path,"w");
    snprintf(path,sizeof path,"%s/sound.f32",out); sound=fopen(path,"wb");
    snprintf(path,sizeof path,"%s/mouse.txt",out); mouse=fopen(path,"w");
    if(!count || !frames || !sound || !mouse) { fprintf(stderr,"live: bad LIVE_SCRIPT or LIVE_OUT\n"); _exit(99); }
}

int clock_gettime(clockid_t id,struct timespec *t) {
    static int (*real)(clockid_t,struct timespec*);
    if(!real) real=next("clock_gettime");
    uintptr_t from=(uintptr_t)__builtin_return_address(0);
    if(!on || id!=CLOCK_MONOTONIC || from<low || from>=high) return real(id,t);
    long long ns=1000000000LL*100+frame_ns();
    t->tv_sec=ns/1000000000; t->tv_nsec=ns%1000000000;
    return 0;
}

// ---- Sound ----------------------------------------------------------------
bool SDL_PutAudioStreamData(SDL_AudioStream *s,const void *data,int bytes) {
    if(on) {
        if(first_sound<0) first_sound=sample_clock();
        put+=bytes;
        return fwrite(data,1,bytes,sound)==(size_t)bytes;
    }
    return ((bool(*)(SDL_AudioStream*,const void*,int))next("SDL_PutAudioStreamData"))(s,data,bytes);
}
int SDL_GetAudioStreamQueued(SDL_AudioStream *s) {
    if(!on) return ((int(*)(SDL_AudioStream*))next("SDL_GetAudioStreamQueued"))(s);
    long long left=first_sound<0?0:put-(sample_clock()-first_sound)*8; // 48000 frames a second
    if(queue_profile) {
        // Only change the simulated audio device. Input and simulation keep the
        // identical frame clock. Report negative sample counts before clamping.
        if(poll_frame!=frame) {
            int take=frame<20||frame>=84?800:frame<32?2560:frame<44?3520:frame<56?4480:5400;
            if(first_sound>=0) played+=take;
            fprintf(queue_profile,"%d %lld\n",frame,put/8-played);
            poll_frame=frame;
        }
        left=put-played*8;
    }
    if(left<0) { put-=left; left=0; }
    return (int)left;
}

// ---- Input ----------------------------------------------------------------
const bool *SDL_GetKeyboardState(int *n) {
    if(!on) return ((const bool*(*)(int*))next("SDL_GetKeyboardState"))(n);
    if(n) *n=SDL_SCANCODE_COUNT;
    return keys;
}
// Without a window there is no mouse to hold, so only the wish is written down.
bool SDL_SetWindowRelativeMouseMode(SDL_Window *w,bool hold) {
    if(!on) return ((bool(*)(SDL_Window*,bool))next("SDL_SetWindowRelativeMouseMode"))(w,hold);
    fprintf(mouse,"%d %s\n",frame,hold?"hold":"free");
    fflush(mouse);
    return true;
}
SDL_Window *SDL_GetKeyboardFocus(void) {
    if(!on) return ((SDL_Window*(*)(void))next("SDL_GetKeyboardFocus"))();
    return SDL_GL_GetCurrentWindow();
}

static void play(const Step *s,SDL_Window *window) {
    static bool held;
    SDL_Event e;
    SDL_zero(e); // ={0} would clear only the first member
    SDL_WindowID id=SDL_GetWindowID(window);
    if(!strcmp(s->verb,"stall")) {
        if(s->a<1 || s->a>5000 || frame<=stalls) { fprintf(stderr,"live: bad stall\n"); _exit(99); }
        stalls++;
        delay_ms+=s->a;
    } else if(!strcmp(s->verb,"pad") && s->a) {
        SDL_VirtualJoystickDesc d;
        SDL_INIT_INTERFACE(&d);
        d.type=SDL_JOYSTICK_TYPE_GAMEPAD; d.naxes=SDL_GAMEPAD_AXIS_COUNT; d.nbuttons=15; d.name="Live test pad";
        pad_id=SDL_AttachVirtualJoystick(&d);
        pad=pad_id?SDL_OpenJoystick(pad_id):NULL;
        if(!pad) { fprintf(stderr,"live: no virtual pad, %s\n",SDL_GetError()); _exit(99); }
    } else if(!strcmp(s->verb,"pad")) {
        SDL_CloseJoystick(pad); pad=NULL;
        SDL_DetachVirtualJoystick(pad_id);
    } else if(!strcmp(s->verb,"button")) SDL_SetJoystickVirtualButton(pad,s->a,s->b!=0);
    else if(!strcmp(s->verb,"axis")) SDL_SetJoystickVirtualAxis(pad,s->a,(Sint16)s->b);
    else if(!strcmp(s->verb,"key")) {           // scancode, key code, down
        keys[s->a]=s->c!=0;
        e.type=s->c?SDL_EVENT_KEY_DOWN:SDL_EVENT_KEY_UP;
        e.key.windowID=id; e.key.scancode=s->a; e.key.key=s->b; e.key.down=s->c!=0;
        SDL_PushEvent(&e);
    } else if(!strcmp(s->verb,"move")) {
        e.type=SDL_EVENT_MOUSE_MOTION; e.motion.windowID=id; e.motion.x=s->a; e.motion.y=s->b;
        e.motion.state=held?SDL_BUTTON_LMASK:0;
        SDL_PushEvent(&e);
    } else if(!strcmp(s->verb,"turn")) {        // counts of a mouse that is held
        e.type=SDL_EVENT_MOUSE_MOTION; e.motion.windowID=id; e.motion.xrel=s->a; e.motion.yrel=s->b;
        SDL_PushEvent(&e);
    } else if(!strcmp(s->verb,"mouse")) {       // x, y, down
        held=s->c!=0;
        e.type=s->c?SDL_EVENT_MOUSE_BUTTON_DOWN:SDL_EVENT_MOUSE_BUTTON_UP;
        e.button.windowID=id; e.button.button=1; e.button.down=s->c!=0; e.button.clicks=1; e.button.x=s->a; e.button.y=s->b;
        SDL_PushEvent(&e);
    } else if(!strcmp(s->verb,"focus")) {
        e.type=s->a?SDL_EVENT_WINDOW_FOCUS_GAINED:SDL_EVENT_WINDOW_FOCUS_LOST; e.window.windowID=id;
        SDL_PushEvent(&e);
    } else if(!strcmp(s->verb,"quit")) { e.type=SDL_EVENT_QUIT; SDL_PushEvent(&e); }
    else if(strcmp(s->verb,"shot")) { fprintf(stderr,"live: unknown verb %s\n",s->verb); _exit(99); }
}

bool SDL_GL_SwapWindow(SDL_Window *window) {
    static bool (*real)(SDL_Window*);
    if(!real) real=next("SDL_GL_SwapWindow");
    if(!on) return real(window);
    bool shot=at<count && steps[at].frame<=frame && !strcmp(steps[at].verb,"shot");
    int w=0,h=0;
    SDL_GetWindowSizeInPixels(window,&w,&h);
    SDL_Surface *s=SDL_CreateSurface(w,h,SDL_PIXELFORMAT_RGBA32);
    ((void(*)(GLint,GLint,GLsizei,GLsizei,GLenum,GLenum,void*))SDL_GL_GetProcAddress("glReadPixels"))
        (0,0,w,h,GL_RGBA,GL_UNSIGNED_BYTE,s->pixels);
    uint64_t sum=1469598103934665603ULL,word;
    for(size_t i=0;i+8<=(size_t)w*h*4;i+=8) { memcpy(&word,(char*)s->pixels+i,8); sum=(sum^word)*1099511628211ULL; }
    fprintf(frames,"%d %dx%d %016llx\n",frame,w,h,(unsigned long long)sum);
    if(shot) {
        char path[600];
        snprintf(path,sizeof path,"%s/%05d.png",out,steps[at].frame);
        SDL_FlipSurface(s,SDL_FLIP_VERTICAL);
        SDL_SavePNG(s,path);
    }
    SDL_DestroySurface(s);
    bool ok=real(window);
    frame++;
    while(at<count && steps[at].frame<=frame) {
        if(!strcmp(steps[at].verb,"shot") && !shot) break; // taken just before the next swap
        play(&steps[at++],window);
        shot=false;
    }
    if(at==count) { fflush(frames); fflush(sound); }
    return ok;
}
