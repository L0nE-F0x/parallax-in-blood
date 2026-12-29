// Native storage and input. Blood owns layout, hit areas and the drag.
static const char panel_file[]="studio-panels.txt";
static void read_panels(void) {
    char raw[64];
    size_t count=0;
#ifndef _WIN32
    int dir=preferences_dir();
    if(dir>=0) {
        int fd=openat(dir,panel_file,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
        close(dir);
        if(fd>=0) {
            struct stat st;
            if(!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size>0 && st.st_size<(off_t)sizeof raw &&
               read(fd,raw,sizeof raw)==st.st_size) count=(size_t)st.st_size;
            close(fd);
        }
    }
#endif
    px_dock_load(&s.docks,raw,count);
}
static bool store_panels(void) {
#ifndef _WIN32
    char raw[64];
    int len=px_dock_save(&s.docks,raw,sizeof raw);
    return len>0 && store_preference(panel_file,raw,len);
#else
    return false;
#endif
}
static void save_layout(void) {
    s.nhits=0;
    s.drag=false;
    if(!store_panels()) notice("Panel sizes changed for this session. Set a writable PARALLAX_HOME to keep them.");
}
static void begin_split(int i) {
    px_dock_drag(&s.docks,1+i,s.mx,s.my);
    s.nhits=0;
    s.drag=false;
}
static bool panel_event(const SDL_Event *e) {
    if(!s.docks.split) return false;
    bool release=e->type==SDL_EVENT_MOUSE_BUTTON_UP && e->button.button==SDL_BUTTON_LEFT;
    if(e->type==SDL_EVENT_MOUSE_MOTION || release) {
        if(px_dock_drag(&s.docks,release?5:4,s.mx,s.my)) save_layout();
        return true;
    }
    if(e->type==SDL_EVENT_KEY_DOWN || e->type==SDL_EVENT_MOUSE_BUTTON_DOWN) {
        if(e->type==SDL_EVENT_MOUSE_BUTTON_DOWN || e->key.key==SDLK_ESCAPE) px_dock_drag(&s.docks,0,s.mx,s.my);
        return true;
    }
    if(e->type==SDL_EVENT_WINDOW_FOCUS_LOST || e->type==SDL_EVENT_WINDOW_RESIZED ||
       e->type==SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED || e->type==SDL_EVENT_WINDOW_MOUSE_LEAVE ||
       e->type==SDL_EVENT_WINDOW_HIDDEN || e->type==SDL_EVENT_WINDOW_MINIMIZED ||
       e->type==SDL_EVENT_QUIT || e->type==SDL_EVENT_WINDOW_CLOSE_REQUESTED) {
        px_dock_drag(&s.docks,0,s.mx,s.my);
        return false;
    }
    return true;
}
// Render only. Disabled edit buttons keep their tooltip but have no hit.
static void draw_widgets(const Painting *paint) {
    const StudioPalette *p=body_palette();
    const unsigned colors[]={0,p->line,p->accent,p->muted,p->text,p->warning,charcoal.panel,charcoal.accent,charcoal.text,p->panel};
    if((unsigned)paint->count>SDL_arraysize(paint->list)) return;
    for(int i=0;i<paint->count;i++) {
        const Widget *w=&paint->list[i];
        if(w->kind==W_SWATCH && (unsigned)w->ink<=0xffffffu) {
            ui_rect(w->x,w->y,w->w,w->h,w->size,(unsigned)w->ink<<8|255u);
            ui_outline(w->x,w->y,w->w,w->h,w->size,1,p->line);
            continue;
        }
        if((unsigned)w->ink>=SDL_arraysize(colors)) continue;
        unsigned ink=colors[w->ink];
        switch(w->kind) {
        case W_RECT: ui_rect(w->x,w->y,w->w,w->h,w->size,ink); break;
        case W_STROKE: ui_outline(w->x,w->y,w->w,w->h,w->size,1,ink); break;
        case W_TARGET: hit(w->x,w->y,w->w,w->h,w->action); break;
        case W_PLAIN: label(w->x,w->y,w->size,ink,w->text); break;
        case W_BOLD: bold(w->x,w->y,w->size,ink,w->text); break;
        case W_MONO: mono(w->x,w->y,w->size,ink,w->text); break;
        case W_CLIPPED: clipped(w->x,w->y,w->w,w->size,ink,w->text); break;
        case W_BUTTON: edit_button(w->x,w->y,w->w,w->h,w->text,SDL_abs(w->action),w->action>0); break;
        case W_PRIMARY: button(w->x,w->y,w->w,w->h,w->text,w->action,true); break;
        }
    }
}
static void panel_cursor(void) {
    if(!s.window || (SDL_GetWindowFlags(s.window)&SDL_WINDOW_HIDDEN)) return;
    int action=s.docks.split?DIVIDER+s.docks.split-1:hovered();
    int shape=s.focus_lost?0:action==DIVIDER_BOTTOM?2:action==DIVIDER || action==DIVIDER_RIGHT?1:0;
    if(s.cursor_shape==shape) return;
    s.cursor_shape=shape;
    if(!shape) { SDL_SetCursor(SDL_GetDefaultCursor()); return; }
    SDL_Cursor **cursor=&s.resize_cursor[shape-1];
    if(!*cursor) *cursor=SDL_CreateSystemCursor(shape==1?SDL_SYSTEM_CURSOR_EW_RESIZE:SDL_SYSTEM_CURSOR_NS_RESIZE);
    if(*cursor) SDL_SetCursor(*cursor);
}
static void release_cursors(void) {
    if(s.cursor_shape) SDL_SetCursor(SDL_GetDefaultCursor());
    for(int i=0;i<2;i++) if(s.resize_cursor[i]) SDL_DestroyCursor(s.resize_cursor[i]);
}

// Local editor actions, never forwarded to project code.
enum { FOLD_TREE=1005,FOLD_INSPECTOR,FOLD_SHELF };
CODES_FIT(FOLD_TREE,3,EXACT_X);
static void fold_button(DockBox box,int action) {
    float x=box.x+box.w-42,y=box.y+7;
    bool over=inside(x,y,32,30),down=horizon_down(over);
    if(over) horizon_key(x,y,32,30,over,down,false);
    float dy=box.h==46?3:-3,cx=x+16,cy=y+15+(down?1:0);
    unsigned ink=over?palette_ui->text:palette_ui->muted;
    ui_line(cx-5,cy-dy*.7f,cx,cy+dy*.7f,1.6f,ink);
    ui_line(cx,cy+dy*.7f,cx+5,cy-dy*.7f,1.6f,ink);
    hit(x,y,32,30,action);
}
// A handle projecting behind a palette must not be clickable through its
// background or compete with the palette in keyboard and hit-list probes.
static void panel_surface(DockBox box) {
    horizon_panel(box.x,box.y,box.w,box.h,14);
    int n=0;
    for(int i=0;i<s.nhits;i++) {
        Hit a=s.hits[i];
        if(a.action>=HANDLE_X && a.action<=HANDLE_TURN &&
           a.x+a.w>box.x-5 && a.x<box.x+box.w+5 && a.y+a.h>box.y-5 && a.y<box.y+box.h+5) continue;
        s.hits[n++]=a;
    }
    s.nhits=n;
}
