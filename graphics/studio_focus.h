// The draw list is rebuilt every frame. Retain only an action, never a pointer
// or index that could later refer to a different widget. Activation goes
// through the usual hotkey -> activate path, including its unsaved-edit guard.
static bool focus_active(void) { return focused_action!=0; }
static void focus_clear(void) { focused_action=0; }
static void focus_models(void) {
    // Reveal a previously scrolled-away selection before building its hit list.
    if(focused_action==SHELF_FOCUS) focused_action=px_shelf_nav(&s.shelf,0,1);
}
// Controls that are used again and again keep the highlight after Enter.
static bool focus_stays(int a) {
    // Let menus and exact values remember the control that opened them.
    if(is_menu(a) || in_slots(a,SHAPE_MENU) || (a>=GAME_MENU && a<GAME_MENU+s.nprojects)) return true;
    if((a>=EXACT_X && a<=EXACT_YAW) || a==EXACT_LIFT) return true;
    // Place, light and surface step buttons in the Object inspector.
    if((a>=128 && a<=131) || (a>='1' && a<='4') || a==LIFT_DOWN || a==LIFT_UP ||
       (a>=240 && a<=243) || (a>0 && a<128 && strchr(",.-+[]",a))) return true;
    return sheet_place(a).row>=0 || (a>=ENTITY && a<ENTITY+PROP_LIMIT) || (a>=BRANCH && a<FOLD+BRANCH_LIMIT) || a>=HIDE_OBJECT;
}
static bool shelf_focused(void) {
    return s.kind==2 && !s.tab && !s.maximized && (in_slots(focused_action,ADD_A) ||
           in_slots(focused_action,SHAPE_MENU) || in_slots(focused_action,IMPORT_A));
}
static const char *focus_hint(void) {
    if(focused_action==INVITE_TAB && s.invitation==1) return "Agent review, 1 pending     Enter   Open tab     Esc   Leave controls";
    if(shelf_focused()) return "Arrows   Browse     Home / End   First / Last     Enter   Activate     M   Menu     Esc   Leave";
    if(sheet_place(focused_action).row>=0) return "Tab   Next     Shift+Tab   Previous     Home / End   First / Last     Enter   Activate     Esc   Leave";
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

// The next control of the open page beyond its edge, or 0.
static int focus_beyond(int from,bool back) {
    int i=sheet_place(from).row;
    if(i<0) return 0;
    for(i+=back?-1:1;i>=0 && i<sheet.n;i+=back?-1:1) for(int k=0;k<4;k++) {
        int code=sheet_part(&sheet.row[i],back?3-k:k);
        if(code) return code;
    }
    return 0;
}

static void focus_step(bool back) {
    // Go on where the last control was used, also after typing in it.
    if(!focused_action && s.kind==2 && focus_last) {
        sheet_show(focus_last);
        if(focus_index(focus_last)>=0 || sheet_place(focus_last).row>=0) { focused_action=focus_last; return; }
    }
    int i=focus_index(focused_action),from=focused_action;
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
            // Rows that are scrolled away come before whatever else is next.
            if(sheet_place(from).row>=0 && sheet_place(focused_action).row<0) {
                int code=focus_beyond(from,back);
                if(code) focused_action=code;
            }
            sheet_show(focused_action);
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
            if(menu && next) *action=next;
            else if(next) focused_action=next;
            return true;
        }
    }
    // A long page: its ends, or a page further.
    if((key==SDLK_HOME || key==SDLK_END || key==SDLK_PAGEUP || key==SDLK_PAGEDOWN) && !(e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI|SDL_KMOD_ALT)) && sheet_place(focused_action).row>=0) {
        bool back=key==SDLK_HOME || key==SDLK_PAGEUP;
        float from=sheet.row[sheet_place(focused_action).row].y;
        for(int code;(code=focus_beyond(focused_action,back));) {
            focused_action=code;
            if((key==SDLK_PAGEUP || key==SDLK_PAGEDOWN) && fabsf(sheet.row[sheet_place(code).row].y-from)>sheet.view*.8f) break;
        }
        sheet_show(focused_action);
        return true;
    }
    bool run=key==SDLK_RETURN || key==SDLK_KP_ENTER || key==SDLK_SPACE;
    int at=focused_action;
    SheetPlace place=sheet_place(at);
    // A held key repeats only what counts up or down.
    if(run && e->repeat && !(place.row>=0 && sheet.row[place.row].kind==ROW_STEP && (place.part&1))) return true;
    if(run && (shelf_focused() || focus_index(at)>=0)) {
        *action=at;
        // As a click with Ctrl: one more, or one less.
        if((e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI)) && at>=ENTITY && at<ENTITY+PROP_LIMIT) *action=TOGGLE_OBJECT+at-ENTITY;
    }
    focus_clear();
    if(run || key==SDLK_ESCAPE) focus_last=at;
    if(run && focus_stays(at)) focused_action=at;
    return run || key==SDLK_ESCAPE;
}

static void focus_draw(void) {
    if(!focus_active()) return;
    int i=focus_index(focused_action);
    if(i<0 && focus_last==focused_action) focus_last=0;
    if(i<0 || !focus_available()) { focus_clear(); return; }
    Hit r=s.hits[i];
    key_ring(r.x,r.y,r.w,r.h,r.action==PLAY?r.h*.5f:fminf(11,r.h*.38f));
}
