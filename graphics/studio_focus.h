// The draw list is rebuilt every frame. Retain only an action, never a pointer
// or index that could later refer to a different widget. Activation goes
// through the usual hotkey -> activate path, including its unsaved-edit guard.
static bool focus_active(void) { return focused_action!=0; }
static void focus_clear(void) { focused_action=0; }
static void focus_models(void) {
    // Reveal a previously scrolled-away selection before building its hit list.
    if(focused_action==SHELF_FOCUS) focused_action=px_shelf_nav(&s.shelf,0,1);
}
static bool shelf_focused(void) {
    return s.kind==2 && !s.tab && !s.maximized && (in_slots(focused_action,ADD_A) ||
           in_slots(focused_action,SHAPE_MENU) || in_slots(focused_action,IMPORT_A));
}
static const char *focus_hint(void) {
    if(focused_action==INVITE_TAB && s.invitation==1) return "Agent review, 1 pending     Enter   Open tab     Esc   Leave controls";
    if(shelf_focused()) return "Arrows   Browse     Home / End   First / Last     Enter   Activate     M   Menu     Esc   Leave";
    return "Tab   Next     Shift+Tab   Previous     Enter   Activate     Esc   Leave controls";
}

static bool focus_available(void) {
    return !s.focus_lost && !s.mode && !s.guide && !s.settings && !s.naming &&
           !s.node_edit && !s.number && !sheet.field && !s.searching && !s.pending && !s.menu && !board.open && !s.task &&
           !s.drag && !s.handle && !s.payload && !s.docks.split && !s.credit_pressed;
}

static int focus_index(int action) {
    if(action<=0 || action==CREDIT || action==QUIT || action==DISCARD || action==CONFIRM ||
       action==TEAM_APPROVE || action==TEAM_REJECT || action==UPDATE ||
       (action>=HANDLE_X && action<=HANDLE_TURN) || (action>=DIVIDER && action<=DIVIDER_BOTTOM)) return -1;
    for(int i=0;i<s.nhits;i++) {
        Hit r=s.hits[i];
        if(r.action==action && r.w>0 && r.h>0 && r.x>=0 && r.y>=0 &&
           r.x+r.w<=s.w && r.y+r.h<=s.h) return i;
    }
    return -1;
}

static void focus_step(bool back) {
    int i=focus_index(focused_action);
    if(i<0) {
        // Begin on each screen's primary action. Reverse traversal starts
        // immediately before it. Enlarging the viewport may hide Play.
        i=focus_index(s.kind==1?(s.welcome?ENTER_APP:NEW):PLAY);
        if(!back && i>=0) { focused_action=s.hits[i].action; return; }
        if(i<0) i=back?0:-1;
    }
    focus_clear();
    for(int n=0;n<s.nhits;n++) {
        i=(i+(back?-1:1)+s.nhits)%s.nhits;
        // New project, Tour and Connect can appear twice in the same Hub.
        if(focus_index(s.hits[i].action)==i) {
            focused_action=s.hits[i].action;
            return;
        }
    }
}

static bool focus_key(const SDL_KeyboardEvent *e,int *action) {
    *action=0;
    if(!focus_available()) { focus_clear(); return s.focus_lost; }
    SDL_Keycode key=e->key;
    if(key==SDLK_TAB && !(e->mod&SDL_KMOD_ALT) &&
       (s.kind==1 || focus_active() || (e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI)))) {
        focus_step((e->mod&SDL_KMOD_SHIFT)!=0);
        return true;
    }
    if(!focus_active()) return false;
    // Modifier presses precede Shift+Tab and Ctrl+Tab in a real SDL queue.
    if(key==SDLK_LSHIFT || key==SDLK_RSHIFT || key==SDLK_LCTRL || key==SDLK_RCTRL ||
       key==SDLK_LGUI || key==SDLK_RGUI) return true;
    if(shelf_focused() && !(e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI|SDL_KMOD_ALT))) {
        bool menu=key==SDLK_M || key==SDLK_APPLICATION || (key==SDLK_F10 && (e->mod&SDL_KMOD_SHIFT));
        int intent=key==SDLK_LEFT?2:key==SDLK_RIGHT?3:key==SDLK_UP?4:key==SDLK_DOWN?5:
                   key==SDLK_HOME?6:key==SDLK_END?7:key==SDLK_PAGEUP?8:key==SDLK_PAGEDOWN?9:menu?10:0;
        if(intent) {
            int next=px_shelf_nav(&s.shelf,focused_action,intent);
            if(menu && next) { *action=next; focus_clear(); }
            else if(next) focused_action=next;
            return true;
        }
    }
    bool run=key==SDLK_RETURN || key==SDLK_KP_ENTER || key==SDLK_SPACE;
    if(run && (shelf_focused() || focus_index(focused_action)>=0)) *action=focused_action;
    focus_clear();
    return run || key==SDLK_ESCAPE;
}

static void focus_draw(void) {
    if(!focus_active()) return;
    int i=focus_index(focused_action);
    if(i<0 || !focus_available()) { focus_clear(); return; }
    Hit r=s.hits[i];
    key_ring(r.x,r.y,r.w,r.h,r.action==PLAY?r.h*.5f:fminf(11,r.h*.38f));
}
