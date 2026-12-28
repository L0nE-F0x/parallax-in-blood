// Compile against SDL headers only. Neither a window nor a browser is used.
#include <SDL3/SDL.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>

static int visits,warnings;
static bool size_ok=true;
static bool window_size(SDL_Window *window,int *w,int *h) {
    (void)window;
    *w=800; *h=600;
    return size_ok;
}
static bool open_url(const char *url) {
    assert(url && !strcmp(url,"https://ame-apexforge.org/"));
    return ++visits==1; // Simulate an unavailable browser on the next click.
}
#define SDL_GetWindowSize window_size
#define SDL_OpenURL open_url
#define SDL_LogWarn(...) (++warnings)
#include "../graphics/credit.h"

// Different X/Y scaling catches accidental reuse of one axis for both.
static bool send_event(PxCredit *r,SDL_Event e) {
    return px_credit_event(r,NULL,1600,900,&e);
}
static bool button(PxCredit *r,Uint32 type,Uint8 which,float x,float y) {
    return send_event(r,(SDL_Event){.button={.type=type,.button=which,.x=x,.y=y}});
}
static bool left(PxCredit *r,Uint32 type) {
    return button(r,type,SDL_BUTTON_LEFT,600,500);
}

int main(void) {
    const Uint32 down=SDL_EVENT_MOUSE_BUTTON_DOWN,up=SDL_EVENT_MOUSE_BUTTON_UP;
    PxCredit r={0};
    assert(!left(&r,down) && !left(&r,up)); // hidden
    r=(PxCredit){1200,750,200,45,false};
    assert(!button(&r,down,SDL_BUTTON_LEFT,700,500)); // right edge
    assert(!button(&r,down,SDL_BUTTON_LEFT,600,530)); // bottom edge
    assert(!button(&r,down,SDL_BUTTON_RIGHT,610,510));
    assert(!button(&r,up,SDL_BUTTON_RIGHT,610,510));
    assert(!left(&r,up) && !r.pressed);
    assert(left(&r,down) && r.pressed);
    assert(!button(&r,up,SDL_BUTTON_LEFT,599,500) && !r.pressed);
    assert(left(&r,down));
    assert(send_event(&r,(SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=590,.y=500}}));
    assert(!r.pressed && !left(&r,up));

    const Uint32 cancel[]={SDL_EVENT_KEY_DOWN,SDL_EVENT_WINDOW_FOCUS_LOST,SDL_EVENT_WINDOW_MOUSE_LEAVE,
        SDL_EVENT_WINDOW_RESIZED,SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED,
        SDL_EVENT_WINDOW_HIDDEN,SDL_EVENT_WINDOW_MINIMIZED};
    for(size_t i=0;i<sizeof(cancel)/sizeof(cancel[0]);i++) {
        assert(left(&r,down));
        assert(!send_event(&r,(SDL_Event){.type=cancel[i]}));
        assert(!r.pressed && !left(&r,up));
    }
    assert(left(&r,down));
    size_ok=false;
    assert(!left(&r,up) && !r.pressed);
    size_ok=true;
    assert(!visits && !warnings);

    assert(left(&r,down));
    assert(send_event(&r,(SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=612,.y=518}}));
    assert(button(&r,up,SDL_BUTTON_LEFT,612,518) && !r.pressed);
    assert(!left(&r,up) && visits==1 && !warnings);
    assert(left(&r,down) && left(&r,up));
    assert(!r.pressed && visits==2 && warnings==1);
    puts("Standalone credit scaling, cancellation, fixed URL and browser failure passed");
}
