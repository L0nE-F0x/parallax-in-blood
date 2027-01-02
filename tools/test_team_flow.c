// Only compiled in the private SDL test tree from test_team_flow.py.
#include <SDL3/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static SDL_Window *hidden_window(const char *name,int w,int h,SDL_WindowFlags flags) {
    if(!SDL_GetCurrentVideoDriver() || strcmp(SDL_GetCurrentVideoDriver(),"offscreen") ||
       !SDL_getenv("PARALLAX_PROJECTS")) return NULL;
    return SDL_CreateWindow(name,w,h,flags | SDL_WINDOW_HIDDEN);
}
static bool present(SDL_Window *w);
#define SDL_CreateWindow hidden_window
#define SDL_GL_SwapWindow present
#include "../desktop.c"
#undef SDL_CreateWindow
#undef SDL_GL_SwapWindow
int px_studio_click(int action);
int team_test_state(void);
int team_test_focus(void);
int team_test_draft(void);
int team_drag(int release);
static int stage;
static void check(bool ok) {
    if(!ok) { fprintf(stderr,"Team flow failure at stage %d\n",stage); exit(81); }
}
static void key(SDL_Keycode k) {
    check(SDL_PushEvent(&(SDL_Event){.key={.type=SDL_EVENT_KEY_DOWN,.key=k,.down=true}}));
    check(SDL_PushEvent(&(SDL_Event){.key={.type=SDL_EVENT_KEY_UP,.key=k}}));
}
static void capture(const char *file) {
    SDL_Surface *im=SDL_CreateSurface(app.width,app.height,SDL_PIXELFORMAT_RGBA32);
    check(im!=NULL);
    glReadPixels(0,0,app.width,app.height,GL_RGBA,GL_UNSIGNED_BYTE,im->pixels);
    check(glGetError()==GL_NO_ERROR && SDL_FlipSurface(im,SDL_FLIP_VERTICAL) && SDL_SavePNG(im,file));
    SDL_DestroySurface(im);
}
static void previous(void) {
    check(SDL_PushEvent(&(SDL_Event){.key={.type=SDL_EVENT_KEY_DOWN,.key=SDLK_TAB,.mod=SDL_KMOD_SHIFT,.down=true}}));
    check(SDL_PushEvent(&(SDL_Event){.key={.type=SDL_EVENT_KEY_UP,.key=SDLK_TAB}}));
}
static void review_keys(int state,bool interrupt) {
    if(interrupt) {
        switch(stage++) {
        case 0: key(SDLK_F6); return;
        case 1: check(state==0 && team_drag(0)==0); return;
        case 2: check(state==6 && team_drag(1)==0); return;
        case 3: check(state==7); _Exit(9);
        default: check(false);
        }
    }
    switch(stage++) {
    case 0: check(state==0 && team_test_draft()); key(SDLK_F4); break;
    case 1: check(state==3 && px_studio_click(744)==-1); previous(); break;
    case 2: check(team_test_focus()==743); capture("draft-blocked.png"); key(SDLK_ESCAPE); break;
    case 3: check(state==0); key(SDLK_F10); break;
    case 4: check(state==7); key(SDLK_Z); break;
    case 5: check(state==0 && !team_test_draft()); key(SDLK_F4); break;
    case 6: check(state==3); key(SDLK_RETURN); break; // opening does not arm a decision
    case 7: check(state==3 && team_test_focus()==0); previous(); break;
    case 8: check(team_test_focus()==744);
            check(SDL_PushEvent(&(SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_LOST}));
            check(SDL_PushEvent(&(SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_GAINED}));
            key(SDLK_RETURN); break;
    case 9: check(state==3 && team_test_focus()==0); previous(); break;
    case 10: check(team_test_focus()==744); key(SDLK_R); break;
    case 11: check(state==3 && !team_test_focus()); key(SDLK_TAB); break;
    case 12: check(team_test_focus()==740); key(SDLK_3); break;
    case 13: check(state==4 && !team_test_focus()); previous(); break;
    case 14: check(team_test_focus()==744); capture("approve-focus.png"); key(SDLK_RETURN); break;
    case 15: check(state==0); check(SDL_PushEvent(&(SDL_Event){.type=SDL_EVENT_QUIT})); break;
    default: check(false);
    }
}
static bool present(SDL_Window *w) {
    int state=team_test_state();
    if(state==1) return SDL_GL_SwapWindow(w);
    check(SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN);
    const char *run=SDL_getenv("PX_TEAM_KEYS");
    if(run) { review_keys(state,!strcmp(run,"interrupt")); return SDL_GL_SwapWindow(w); }
    switch(stage) {
    case 0: check(state==0); key(SDLK_F4); break;
    case 1: check(state==3); capture("proposed.png"); key(SDLK_1); break;
    case 2: check(state==2); capture("saved.png"); key(SDLK_3); break;
    case 3: check(state==4); capture("difference.png"); key(SDLK_ESCAPE); break;
    case 4: check(state==0); key(SDLK_F6); break;
    case 5: check(state==0 && team_drag(0)==0); break;
    case 6: check(state==6); capture("drag.png"); key(SDLK_ESCAPE); break;
    case 7: check(state==0 && team_drag(0)==0); break;
    case 8: check(state==6 && team_drag(1)==0); break;
    case 9: check(state==7 && px_studio_click(218)==0); break;
    case 10: check(state==3 && px_studio_click(744)==-1);
             check(SDL_PushEvent(&(SDL_Event){.type=SDL_EVENT_QUIT})); break;
    case 11: check(state==9); key(SDLK_ESCAPE); break;
    case 12: check(state==7 && team_drag(0)==0); break;
    case 13: check(state==6); check(SDL_PushEvent(&(SDL_Event){.type=SDL_EVENT_QUIT})); break;
    case 14: check(state==9); key(SDLK_ESCAPE); break;
    case 15: key(SDLK_Z); break; // undo the whole drag
    case 16: check(px_studio_click(218)==0); break;
    case 17: check(state==3 && px_studio_click(744)==0); break;
    case 18: check(state==0); key(SDLK_F4); break;
    case 19: check(state==5); key(SDLK_ESCAPE); break;
    case 20: check(state==0); check(SDL_PushEvent(&(SDL_Event){.type=SDL_EVENT_QUIT})); break;
    default: check(false);
    }
    stage++;
    return SDL_GL_SwapWindow(w);
}
