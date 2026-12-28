// A fixed attribution link, never a URL supplied by a project or an agent.
#pragma once
#include <SDL3/SDL.h>
#include "ui.h"

static inline float px_credit_width(float size) {
    return ui_measure(UI_SANS,size,"Built by ") + ui_measure(UI_BOLD,size,"ApexForge");
}

static inline void px_credit_draw(float x,float y,float size,bool hover) {
    ui_label(UI_SANS,x,y+size,size,0xb3c4d3ff,"Built by ");
    x+=ui_measure(UI_SANS,size,"Built by ");
    ui_label(UI_BOLD,x,y+size,size,hover?0xffffffff:0x7be7d6ff,"ApexForge");
    if(hover) ui_rect(x,y+size+3,ui_measure(UI_BOLD,size,"ApexForge"),1,0,0x7be7d6ff);
}

static inline bool px_credit_open(void) {
    if(SDL_OpenURL("https://ame-apexforge.org/")) return true;
    SDL_LogWarn(SDL_LOG_CATEGORY_APPLICATION,"Cannot open ApexForge in the browser: %s",SDL_GetError());
    return false;
}

// Standalone players use the same measured rectangle for drawing and input.
// The rect is in framebuffer pixels, but SDL delivers pointer positions in
// window coordinates. Deliberate down + up on the same visible link only.
typedef struct { float x,y,w,h; bool pressed; } PxCredit;

static inline bool px_credit_contains(const PxCredit *r,float x,float y) {
    return x>=r->x && x<r->x+r->w && y>=r->y && y<r->y+r->h;
}

static inline bool px_credit_event(PxCredit *r,SDL_Window *window,int pw,int ph,const SDL_Event *e) {
    if(e->type==SDL_EVENT_WINDOW_HIDDEN || e->type==SDL_EVENT_WINDOW_MINIMIZED ||
       e->type==SDL_EVENT_KEY_DOWN || e->type==SDL_EVENT_WINDOW_FOCUS_LOST || e->type==SDL_EVENT_WINDOW_RESIZED ||
       e->type==SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED || e->type==SDL_EVENT_WINDOW_MOUSE_LEAVE) {
        r->pressed=false;
        return false;
    }
    bool drag=e->type==SDL_EVENT_MOUSE_MOTION;
    if(drag && !r->pressed) return false;
    if(!drag && ((e->type!=SDL_EVENT_MOUSE_BUTTON_DOWN && e->type!=SDL_EVENT_MOUSE_BUTTON_UP)
              || e->button.button!=SDL_BUTTON_LEFT)) return false;
    int w,h;
    if(!SDL_GetWindowSize(window,&w,&h) || w<=0 || h<=0) { r->pressed=false; return false; }
    float x=(drag?e->motion.x:e->button.x)*pw/w;
    float y=(drag?e->motion.y:e->button.y)*ph/h;
    bool inside=px_credit_contains(r,x,y);
    if(drag) { if(!inside) r->pressed=false; return true; }
    if(e->type==SDL_EVENT_MOUSE_BUTTON_DOWN) { r->pressed=inside; return inside; }
    bool activate=r->pressed && inside;
    r->pressed=false;
    if(activate) px_credit_open();
    return activate;
}
