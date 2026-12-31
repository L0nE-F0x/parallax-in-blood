// Every shortcut of Studio. This one table handles the keys, fills the page
// behind "?", and names the keys in tooltips, search, tour and footer, so none
// of them can go out of date. People can change it; their choice lives in
// their own settings, never in a project.
enum { ON_HUB=1, ON_EDIT=2, ON_PLAY=4, ON_ALL=7 };
enum { WITH_CTRL=1, WITH_SHIFT=2 };
enum { NEEDS_NOTHING, NEEDS_OBJECT, NEEDS_SCENE, NEEDS_SHEET, NEEDS_ROOT, NEEDS_HUB };
enum { UNDO_KEY='z', REDO_KEY=142 };
enum { KEYS_CLEAR=3101, KEYS_TAKE, KEYS_BACK, KEYS_NEXT, KEYS_ROW=3110, KEYS_DEFAULT=3210 };
typedef struct { SDL_Keycode key; int mods; } Chord;
typedef struct {
    const char *id,*group,*name;
    int where,needs,action;
    Chord usual[2];
} Shortcut;
#define CTRL(k) {k,WITH_CTRL}
#define SHIFT(k) {k,WITH_SHIFT}
#define BOTH(k) {k,WITH_CTRL|WITH_SHIFT}
#define KEY(k) {k,0}
static const Shortcut shortcuts[]={
    {"play","Play","Play, pause and resume",ON_EDIT|ON_PLAY,0,PLAY,{KEY(SDLK_F5)}},
    {"play-start","Play","Play from the first level",ON_EDIT,NEEDS_SHEET,PLAY_START,{CTRL(SDLK_F5)}},
    {"stop","Play","Stop",ON_EDIT|ON_PLAY,0,STOP,{SHIFT(SDLK_F5)}},
    {"pause","Play","Pause a scene",ON_PLAY,0,PAUSE,{KEY(SDLK_SPACE)}},
    {"save","Project","Save",ON_EDIT,0,SAVE,{CTRL(SDLK_S)}},
    {"reload","Project","Reload from disk",ON_EDIT,0,RELOAD,{CTRL(SDLK_O)}},
    {"recover","Project","Restore unsaved work after a crash",ON_EDIT,NEEDS_ROOT,RECOVER,{KEY(SDLK_F10)}},
    {"combine-draft","Project","Combine a draft with newer saved edits",ON_EDIT,NEEDS_ROOT,COMBINE_DRAFT,{CTRL(SDLK_F10)}},
    {"review","Project","Review agent edits",ON_EDIT|ON_PLAY,0,TEAM_OPEN,{KEY(SDLK_F4)}},
    {"undo","Edit","Undo",ON_EDIT,0,UNDO_KEY,{CTRL(SDLK_Z),KEY(SDLK_Z)}},
    {"redo","Edit","Redo",ON_EDIT,0,REDO_KEY,{CTRL(SDLK_Y),SHIFT(SDLK_Z)}},
    {"duplicate","Edit","Duplicate",ON_EDIT,0,'n',{KEY(SDLK_N),CTRL(SDLK_D)}},
    {"copy","Edit","Copy",ON_EDIT,NEEDS_OBJECT,NODES_COPY,{CTRL(SDLK_C)}},
    {"paste","Edit","Paste where you point",ON_EDIT,0,NODES_PASTE,{CTRL(SDLK_V)}},
    {"remove","Edit","Remove",ON_EDIT,0,'x',{KEY(SDLK_DELETE),KEY(SDLK_X)}},
    {"add","Edit","Add the first model",ON_EDIT,0,ADD_A,{KEY(SDLK_INSERT)}},
    {"add-second","Edit","Add the second model",ON_EDIT,0,ADD_B,{SHIFT(SDLK_INSERT)}},
    {"model","Edit","Use the next model",ON_EDIT,0,'t',{KEY(SDLK_T)}},
    {"rename","Edit","Rename",ON_EDIT,NEEDS_OBJECT,RENAME_NODE,{SHIFT(SDLK_F2)}},
    {"group","Edit","Group",ON_EDIT,NEEDS_OBJECT,GROUP_NODES,{CTRL(SDLK_G)}},
    {"ungroup","Edit","Ungroup",ON_EDIT,NEEDS_OBJECT,UNGROUP_NODES,{BOTH(SDLK_G)}},
    {"find","Select","Find an object",ON_EDIT,0,FIND_OBJECT,{CTRL(SDLK_F)}},
    {"all","Select","Select everything",ON_EDIT,NEEDS_SCENE,SELECT_ALL,{CTRL(SDLK_A)}},
    {"next","Select","Next object",ON_EDIT,0,'\t',{KEY(SDLK_TAB)}},
    {"focus","Select","Show the selected object",ON_EDIT,0,'b',{KEY(SDLK_B)}},
    {"position","Move and turn","Type a position",ON_EDIT,NEEDS_OBJECT,EXACT_X,{CTRL(SDLK_T)}},
    {"left","Move and turn","Left 1 m",ON_EDIT,0,128,{KEY(SDLK_LEFT)}},
    {"right","Move and turn","Right 1 m",ON_EDIT,0,129,{KEY(SDLK_RIGHT)}},
    {"up","Move and turn","Away 1 m",ON_EDIT,0,130,{KEY(SDLK_UP)}},
    {"down","Move and turn","Closer 1 m",ON_EDIT,0,131,{KEY(SDLK_DOWN)}},
    {"left-5","Move and turn","Left 5 m",ON_EDIT,0,136,{SHIFT(SDLK_LEFT)}},
    {"right-5","Move and turn","Right 5 m",ON_EDIT,0,137,{SHIFT(SDLK_RIGHT)}},
    {"up-5","Move and turn","Away 5 m",ON_EDIT,0,138,{SHIFT(SDLK_UP)}},
    {"down-5","Move and turn","Closer 5 m",ON_EDIT,0,139,{SHIFT(SDLK_DOWN)}},
    {"turn-left","Move and turn","Turn left 15°",ON_EDIT,0,'1',{KEY(SDLK_1)}},
    {"turn-right","Move and turn","Turn right 15°",ON_EDIT,0,'2',{KEY(SDLK_2)}},
    {"turn-left-45","Move and turn","Turn left 45°",ON_EDIT,0,140,{SHIFT(SDLK_1)}},
    {"turn-right-45","Move and turn","Turn right 45°",ON_EDIT,0,141,{SHIFT(SDLK_2)}},
    {"smaller","Move and turn","Smaller",ON_EDIT,0,'3',{KEY(SDLK_3)}},
    {"bigger","Move and turn","Bigger",ON_EDIT,0,'4',{KEY(SDLK_4)}},
    {"site","Move and turn","Check the ground below",ON_EDIT,NEEDS_OBJECT,CHECK_SITE,{KEY(SDLK_I)}},
    {"object-page","Panels","Object page",ON_EDIT,NEEDS_SHEET,SHEET_TAB,{CTRL(SDLK_1)}},
    {"behavior-page","Panels","Behavior page",ON_EDIT,NEEDS_SHEET,SHEET_TAB+1,{CTRL(SDLK_2)}},
    {"game-page","Panels","Game page",ON_EDIT,NEEDS_SHEET,SHEET_TAB+2,{CTRL(SDLK_3)}},
    {"shelf","Panels","Browse models",ON_EDIT,0,SHELF_FOCUS,{CTRL(SDLK_M)}},
    {"profiler","Panels","Profiler",ON_EDIT|ON_PLAY,0,PROFILE,{KEY(SDLK_F3)}},
    {"expand","Panels","Hide or show the panels",ON_EDIT|ON_PLAY,0,MAXIMIZE,{KEY(SDLK_F11)}},
    {"panel-sizes","Panels","Reset panel sizes",ON_EDIT|ON_PLAY,0,RESET_LAYOUT,{BOTH(SDLK_0)}},
    {"hero","View","Main view",ON_EDIT,0,550,{KEY(SDLK_F6)}},
    {"wide","View","Wide view",ON_EDIT,0,551,{KEY(SDLK_F7)}},
    {"plan","View","View from above",ON_EDIT,0,552,{KEY(SDLK_F8)}},
    {"vista","View","Low view",ON_EDIT,0,553,{KEY(SDLK_F9)}},
    {"wire","View","Wireframe",ON_EDIT,0,'v',{KEY(SDLK_V)}},
    {"grid","View","Construction grid",ON_EDIT,NEEDS_SHEET,SHOW_GRID,{KEY(SDLK_G)}},
    {"darker","View","Darker picture",ON_EDIT,0,'[',{KEY(SDLK_LEFTBRACKET)}},
    {"brighter","View","Brighter picture",ON_EDIT,0,']',{KEY(SDLK_RIGHTBRACKET)}},
    {"sun-down","View","Lower sun",ON_EDIT,0,',',{KEY(SDLK_COMMA)}},
    {"sun-up","View","Higher sun",ON_EDIT,0,'.',{KEY(SDLK_PERIOD)}},
    {"clear-sky","View","Fewer clouds",ON_EDIT,0,'-',{KEY(SDLK_MINUS)}},
    {"clouds","View","More clouds",ON_EDIT,0,'=',{KEY(SDLK_EQUALS),KEY(SDLK_PLUS)}},
    {"look-reset","View","Reset light and sky",ON_EDIT,0,'0',{KEY(SDLK_0)}},
    {"search","Studio","Search every action",ON_HUB|ON_EDIT,0,SEARCH,{CTRL(SDLK_K)}},
    {"keys","Studio","This page",ON_HUB|ON_EDIT,0,KEYS,{KEY(SDLK_QUESTION)}},
    {"tour","Studio","Guided tour",ON_HUB|ON_EDIT,0,TOUR,{KEY(SDLK_F1)}},
    {"agents","Studio","Connect agents",ON_HUB|ON_EDIT,0,CONNECT,{KEY(SDLK_F2)}},
    {"settings","Studio","Settings",ON_ALL,0,SETTINGS,{CTRL(SDLK_COMMA)}},
    {"size-up","Studio","Larger interface",ON_ALL,0,SIZE_UP,{CTRL(SDLK_EQUALS),CTRL(SDLK_PLUS)}},
    {"size-down","Studio","Smaller interface",ON_ALL,0,SIZE_DOWN,{CTRL(SDLK_MINUS)}},
    {"size-usual","Studio","Usual interface size",ON_ALL,0,SIZE_USUAL,{CTRL(SDLK_0)}},
    {"theme","Studio","Light or dark",ON_ALL,0,THEME,{KEY(SDLK_F12)}},
    {"new","Project Hub","New project",ON_HUB,0,NEW,{KEY(SDLK_N)}},
    {"open","Project Hub","Open a project file",ON_HUB,0,OPEN,{KEY(SDLK_O)}},
    {"sample-1","Project Hub","First sample",ON_HUB,NEEDS_HUB,EXPLORE,{KEY(SDLK_1)}},
    {"sample-2","Project Hub","Second sample",ON_HUB,NEEDS_HUB,EXPLORE+1,{KEY(SDLK_2)}},
    {"sample-3","Project Hub","Third sample",ON_HUB,NEEDS_HUB,EXPLORE+2,{KEY(SDLK_3)}},
    {"sample-4","Project Hub","Fourth sample",ON_HUB,NEEDS_HUB,EXPLORE+3,{KEY(SDLK_4)}},
};
#undef CTRL
#undef SHIFT
#undef BOTH
#undef KEY
enum { SHORTCUTS=(int)SDL_arraysize(shortcuts) };
// Usual keys that came after people could already choose their own: 1 for the
// first, 2 for the second. They give way to a choice that somebody saved.
static int late_keys(int action) {
    return action==SIZE_UP?3:action==SIZE_DOWN || action==SIZE_USUAL || action==NODES_COPY || action==NODES_PASTE || action==SHELF_FOCUS?1:action=='n'?2:0;
}
// The keys in use now, and how they are written.
static struct { Chord now[2]; char text[64]; bool gave; } bound[SHORTCUTS];
CODES_FIT(STARTER,10,KEYS);
CODES_FIT(KEYS_ROW,SHORTCUTS,KEYS_DEFAULT);
CODES_FIT(KEYS_DEFAULT,SHORTCUTS,SHEET);
static struct {
    bool loaded,broken,eat;
    char query[32],message[160];
    int page,pages,waiting,clash; // row + 1
    Chord chosen;
} keys;

static bool same_chord(Chord a,Chord b) { return a.key==b.key && a.mods==b.mods; }
static bool usual(int i) { return same_chord(bound[i].now[0],shortcuts[i].usual[0]) && same_chord(bound[i].now[1],shortcuts[i].usual[1]); }
static void chord_text(Chord c,char *out,size_t cap) {
    SDL_snprintf(out,cap,"%s%s%s",c.mods&WITH_CTRL?"Ctrl+":"",c.mods&WITH_SHIFT?"Shift+":"",SDL_GetKeyName(c.key));
}
static void bind_keys(int i,Chord first,Chord second) {
    char a[32]="",b[32]="";
    bound[i].now[0]=first; bound[i].now[1]=second; bound[i].gave=false;
    if(first.key) chord_text(first,a,sizeof a);
    if(second.key) chord_text(second,b,sizeof b);
    SDL_snprintf(bound[i].text,sizeof bound[i].text,"%s%s%s",a,*b?" or ":"",b);
}
static void usual_keys(void) {
    for(int i=0;i<SHORTCUTS;i++) bind_keys(i,shortcuts[i].usual[0],shortcuts[i].usual[1]);
}
// Why a key cannot be used for this row, or NULL.
static const char *key_refused(const Shortcut *r,Chord c) {
    SDL_Keycode k=c.key;
    const char *name=SDL_GetKeyName(k);
    if(!*name || strlen(name)>18) return "This key has no name. Choose another one.";
    if(k==SDLK_ESCAPE || k==SDLK_RETURN || k==SDLK_KP_ENTER || k==SDLK_TAB || k==SDLK_BACKSPACE)
        return "Esc, Enter, Tab and Backspace keep their meaning everywhere.";
    bool plain=!(c.mods&WITH_CTRL),letter=k>0 && k<127;
    if((r->where&ON_EDIT) && plain && letter && strchr("wasdec",(int)k)) return "W A S D E C move the camera.";
    if((r->where&ON_PLAY) && r->action!=PAUSE && plain && !(k>=SDLK_F1 && k<=SDLK_F12))
        return "This one also works while a game runs. Use Ctrl or a function key.";
    if(r->action==PAUSE && letter && strchr("jgumr",(int)k)) return "Games use J G U M R.";
    return NULL;
}
static int key_clash(int row,Chord c) {
    for(int i=0;i<SHORTCUTS;i++) if(i!=row && (shortcuts[i].where&shortcuts[row].where) &&
        (same_chord(bound[i].now[0],c) || same_chord(bound[i].now[1],c))) return i;
    return -1;
}

// Only changed rows are written: "save Ctrl+E" or "site none".
#define KEYS_HEAD "PARALLAX KEYS 1\n"
enum { KEYS_BYTES=6144 };
static int keys_write(char *out,size_t cap) {
    int n=SDL_snprintf(out,cap,KEYS_HEAD);
    for(int i=0;i<SHORTCUTS;i++) {
        if(usual(i) || bound[i].gave) continue;
        char one[40]="none";
        if(bound[i].now[0].key) chord_text(bound[i].now[0],one,sizeof one);
        n+=SDL_snprintf(out+n,cap-(size_t)n,"%s %s\n",shortcuts[i].id,one);
        if(n>=(int)cap) return -1;
    }
    return n;
}
static bool keys_parse(const char *raw) {
    if(strncmp(raw,KEYS_HEAD,sizeof KEYS_HEAD-1)) return false;
    bool own[SHORTCUTS]={0};
    for(const char *p=raw+sizeof KEYS_HEAD-1;*p;) {
        const char *end=strchr(p,'\n'),*gap=strchr(p,' ');
        if(!end || !gap || gap>end || end-gap>39) return false;
        int row=0;
        while(row<SHORTCUTS && (strlen(shortcuts[row].id)!=(size_t)(gap-p) || strncmp(shortcuts[row].id,p,(size_t)(gap-p)))) row++;
        if(row==SHORTCUTS) return false;
        char text[40];
        SDL_strlcpy(text,gap+1,(size_t)(end-gap));
        Chord c={0};
        if(strcmp(text,"none")) {
            const char *q=text;
            if(!strncmp(q,"Ctrl+",5)) { c.mods|=WITH_CTRL; q+=5; }
            if(!strncmp(q,"Shift+",6)) { c.mods|=WITH_SHIFT; q+=6; }
            // SDL turns "?" or "!" into the key below it on a US keyboard.
            c.key=q[0]>32 && q[0]<127 && !q[1]?(SDL_Keycode)q[0]:SDL_GetKeyFromName(q);
            if(c.key>='A' && c.key<='Z') c.key+=32;
            if(!c.key || key_refused(&shortcuts[row],c)) return false;
        }
        bind_keys(row,c,(Chord){0});
        own[row]=true;
        p=end+1;
    }
    // A key that a person chose before Studio had this action stays theirs.
    for(int i=0;i<SHORTCUTS;i++) if(!own[i] && late_keys(shortcuts[i].action)) {
        Chord left[2]={bound[i].now[0],bound[i].now[1]};
        bool gave=false;
        for(int k=0;k<2;k++) {
            int other=late_keys(shortcuts[i].action)&(1<<k) && left[k].key?key_clash(i,left[k]):-1;
            if(other>=0 && own[other]) { left[k]=(Chord){0}; gave=true; }
        }
        if(gave) { bind_keys(i,left[0].key?left[0]:left[1],left[0].key?left[1]:(Chord){0}); bound[i].gave=true; }
    }
    for(int i=0;i<SHORTCUTS;i++) for(int k=0;k<2;k++)
        if(bound[i].now[k].key && key_clash(i,bound[i].now[k])>=0) return false;
    return true;
}
#ifndef _WIN32
static const char keys_file[]="studio-keys.txt";
static bool store_keys(void) {
    char raw[KEYS_BYTES];
    int n=keys_write(raw,sizeof raw);
    return n>0 && store_preference(keys_file,raw,n);
}
static void read_keys(void) {
    int dir=preferences_dir();
    if(dir<0) return;
    int fd=openat(dir,keys_file,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    close(dir);
    if(fd<0) return;
    char raw[KEYS_BYTES]={0},again[KEYS_BYTES];
    struct stat st;
    ssize_t n=(!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size>0 && st.st_size<(off_t)sizeof raw)
        ?read(fd,raw,sizeof raw-1):0;
    close(fd);
    // Reading back what we would write refuses repeats, odd spelling and zeros.
    if(n>0 && n==st.st_size && keys_parse(raw) && keys_write(again,sizeof again)==n && !memcmp(raw,again,(size_t)n)) return;
    usual_keys();
    keys.broken=true;
}
#else
static bool store_keys(void) { return false; }
static void read_keys(void) {}
#endif
static void load_keys(void) {
    if(keys.loaded) return;
    keys.loaded=true;
    usual_keys();
    read_keys();
}
static const char *key_text(int action) {
    load_keys();
    for(int i=0;i<SHORTCUTS;i++) if(shortcuts[i].action==action) return bound[i].text;
    return "";
}
// "Save.   {save}" becomes "Save.   Ctrl+S". Short lived: a few per frame.
static const char *with_keys(const char *text) {
    static char ring[24][256];
    static int at;
    load_keys();
    char *out=ring[at=(at+1)%24];
    size_t n=0;
    while(*text && n<sizeof ring[0]-1) {
        const char *end=*text=='{'?strchr(text,'}'):NULL;
        bool known=false;
        if(end) {
            for(int i=0;i<SHORTCUTS;i++) {
                const Shortcut *r=&shortcuts[i];
                if(strlen(r->id)!=(size_t)(end-text-1) || strncmp(r->id,text+1,strlen(r->id))) continue;
                known=true;
                // One key is enough in a sentence.
                char one[40]="";
                if(bound[i].now[0].key) chord_text(bound[i].now[0],one,sizeof one);
                n+=SDL_strlcpy(out+n,one,sizeof ring[0]-n);
                if(n>sizeof ring[0]-1) n=sizeof ring[0]-1;
            }
        }
        // Other braces belong to the text.
        if(known) text=end+1; else out[n++]=*text++;
    }
    while(n && out[n-1]==' ') n--;
    out[n]=0;
    return out;
}

static bool needs_met(int needs) {
    return needs==NEEDS_OBJECT?s.count>0 && !s.none:needs==NEEDS_SCENE?s.count>0:needs==NEEDS_SHEET?sheet.on:needs==NEEDS_ROOT?*s.root!=0:
           needs==NEEDS_HUB?!s.welcome:true;
}
// "?" sits on another key in many languages, so ask for the letter it types.
static Chord pressed(const SDL_KeyboardEvent *e) {
    Chord c={e->key,(e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI)?WITH_CTRL:0)|(e->mod&SDL_KMOD_SHIFT?WITH_SHIFT:0)};
    bool mark=c.key==SDLK_SLASH && (c.mods&WITH_SHIFT);
    if(e->scancode && !mark) mark=SDL_GetKeyFromScancode(e->scancode,e->mod,false)==SDLK_QUESTION;
    if(mark) { c.key=SDLK_QUESTION; c.mods&=~WITH_SHIFT; }
    return c;
}
// The exact keys first. After that Ctrl or Shift may be left out, as before:
// Ctrl+N still duplicates.
static int shortcut(Chord c,int where) {
    load_keys();
    static const int without[]={0,WITH_CTRL,WITH_SHIFT,WITH_CTRL|WITH_SHIFT};
    for(int t=0;t<4;t++) {
        if((c.mods&without[t])!=without[t]) continue;
        Chord want={c.key,c.mods&~without[t]};
        int refused=0;
        for(int i=0;i<SHORTCUTS;i++) {
            const Shortcut *r=&shortcuts[i];
            if((r->where&where) && (same_chord(bound[i].now[0],want) || same_chord(bound[i].now[1],want))) {
                if(needs_met(r->needs) || (far_on() && r->action==EXACT_X)) return r->action;
                refused=r->needs;
            }
        }
        // Ctrl+G without an object must not turn into G, which is the grid.
        if(refused) {
            if(refused==NEEDS_OBJECT && s.count) notice(far_on()?"This key works on the level only. Things of the large world move, turn, grow and copy.":"Click an object first. Then this key works on it.");
            return 0;
        }
    }
    return 0;
}

// ---- The page ---------------------------------------------------------------
static void keys_open(void) {
    load_keys();
    s.guide=KEYS_PAGE; s.nhits=0; s.drag=false;
    keys.query[0]=0; keys.page=keys.waiting=keys.clash=0;
    keys.eat=true; // the "?" that opened the page is not a search
    SDL_strlcpy(keys.message,keys.broken?"Your shortcut file could not be read, so these are the usual keys.":"",sizeof keys.message);
    SDL_StartTextInput(s.window);
}
static void keys_type(const char *text) {
    if(keys.waiting || keys.eat) return;
    size_t n=strlen(keys.query),m=strlen(text);
    if(n+m>=sizeof keys.query) return;
    for(size_t i=0;i<m;i++) if((unsigned char)text[i]<32) return;
    memcpy(keys.query+n,text,m+1);
    keys.page=0; s.nhits=0;
}
static void keys_saved(const char *what) {
    keys.broken=false;
    SDL_snprintf(keys.message,sizeof keys.message,"%s%s",what,store_keys()?"":" Only until you close Studio: PARALLAX_HOME is not writable.");
}
static void keys_apply(void) {
    char text[200],one[40];
    int row=keys.waiting-1;
    if(keys.clash) {
        // The other action keeps its second key, when it has one.
        Chord *held=bound[keys.clash-1].now,left=same_chord(held[0],keys.chosen)?held[1]:held[0];
        bind_keys(keys.clash-1,left,(Chord){0});
    }
    bind_keys(row,keys.chosen,(Chord){0});
    chord_text(keys.chosen,one,sizeof one);
    if(keys.clash) SDL_snprintf(text,sizeof text,"%s is now %s. %s: %s.",shortcuts[row].name,one,shortcuts[keys.clash-1].name,
        *bound[keys.clash-1].text?bound[keys.clash-1].text:"no key");
    else SDL_snprintf(text,sizeof text,"%s is now %s.",shortcuts[row].name,one);
    keys.waiting=keys.clash=0;
    keys_saved(text);
}
static int keys_key(const SDL_KeyboardEvent *e) {
    SDL_Keycode k=e->key;
    keys.eat=false;
    if(!keys.waiting) {
        if(k==SDLK_ESCAPE) return CANCEL;
        if(k==SDLK_BACKSPACE && *keys.query) {
            size_t n=strlen(keys.query)-1;
            while(n && ((unsigned char)keys.query[n]&0xc0)==0x80) n--;
            keys.query[e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI)?0:n]=0;
            keys.page=0; s.nhits=0;
        }
        if(k==SDLK_PAGEUP || k==SDLK_LEFT || k==SDLK_UP) return KEYS_BACK;
        if(k==SDLK_PAGEDOWN || k==SDLK_RIGHT || k==SDLK_DOWN) return KEYS_NEXT;
        return 0;
    }
    if(k==SDLK_ESCAPE) { keys.eat=true; keys.waiting=keys.clash=0; keys.message[0]=0; return 0; }
    if(keys.clash && (k==SDLK_RETURN || k==SDLK_KP_ENTER)) return KEYS_TAKE;
    if((k>=SDLK_LCTRL && k<=SDLK_RGUI) || k==SDLK_CAPSLOCK || k==SDLK_MODE || !k) return 0;
    keys.eat=true;
    int row=keys.waiting-1;
    Chord c=pressed(e);
    const char *why=e->mod&SDL_KMOD_ALT?"Use Ctrl or Shift. Alt belongs to the desktop.":key_refused(&shortcuts[row],c);
    keys.clash=0;
    if(why) { SDL_strlcpy(keys.message,why,sizeof keys.message); return 0; }
    keys.chosen=c;
    int other=key_clash(row,c);
    if(other<0) { keys_apply(); return 0; }
    char one[40];
    chord_text(c,one,sizeof one);
    keys.clash=other+1;
    SDL_snprintf(keys.message,sizeof keys.message,"%s is already used for: %s. Enter takes it, or press other keys.",one,shortcuts[other].name);
    return 0;
}
static int keys_action(int a) {
    if(a==QUIT || a==CANCEL) {
        SDL_StopTextInput(s.window);
        s.guide=0; s.nhits=0; keys.waiting=keys.clash=0;
        return a==QUIT?QUIT:0;
    }
    if(a==KEYS_BACK || a==KEYS_NEXT) { keys.page=SDL_clamp(keys.page+(a==KEYS_NEXT?1:-1),0,SDL_max(0,keys.pages-1)); s.nhits=0; }
    if(a==KEYS_TAKE && keys.waiting && keys.clash) keys_apply();
    if(a==KEYS_CLEAR) { usual_keys(); keys.waiting=keys.clash=0; keys_saved("Every shortcut is back to its usual key."); }
    if(a>=KEYS_ROW && a<KEYS_ROW+SHORTCUTS) {
        keys.waiting=a-KEYS_ROW+1; keys.clash=0;
        SDL_snprintf(keys.message,sizeof keys.message,"Press the new keys for: %s. Esc keeps the old ones.",shortcuts[a-KEYS_ROW].name);
    }
    if(a>=KEYS_DEFAULT && a<KEYS_DEFAULT+SHORTCUTS) {
        const Shortcut *r=&shortcuts[a-KEYS_DEFAULT];
        int other=-1;
        for(int k=0;k<2;k++) if(r->usual[k].key && other<0) other=key_clash(a-KEYS_DEFAULT,r->usual[k]);
        keys.waiting=keys.clash=0;
        if(other>=0) SDL_snprintf(keys.message,sizeof keys.message,"First give this one another key: %s.",shortcuts[other].name);
        else {
            bind_keys(a-KEYS_DEFAULT,r->usual[0],r->usual[1]);
            keys_saved("Back to the usual key.");
        }
    }
    return 0;
}
static bool key_shown(int i) {
    const Shortcut *r=&shortcuts[i];
    return !*keys.query || SDL_strcasestr(r->name,keys.query) || SDL_strcasestr(r->group,keys.query) || SDL_strcasestr(bound[i].text,keys.query);
}
static void key_cap(float right,float y,const char *text,unsigned color) {
    float w=ui_measure(UI_MONO,12,text)+16;
    horizon_key(right-w,y,w,22,false,false,false);
    mono(right-w+8,y+4,12,color,text);
}
// What the mouse does. These lines cannot change.
static const char *const mouse_keys[][2]={
    {"Turn the camera","Drag"},{"Turn the camera, also over objects","Right drag"},{"Move the camera","W A S D E C"},
    {"Menu for what is there, such as Move here","Right click"},{"Select with a box","Shift+drag"},{"Add to the selection","Ctrl+click"},
};
static void keys_draw(void) {
    enum { SLOTS=2*(SHORTCUTS+16), MOUSE=2000, MOUSE_KEYS=SDL_arraysize(mouse_keys) };
    static int order[SLOTS]; // row, or -1-row for the heading above it, or SLOTS for a gap
    float w=fminf(940,s.w-48),h=fminf(680,s.h-48),x=(s.w-w)/2,y=(s.h-h)/2;
    const StudioPalette *previous=palette_ui,*p=palette_ui=body_palette();
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x030305b8);
    hit(0,0,s.w,s.h,CANCEL);
    hit(x,y,w,h,-1);
    horizon_panel(x,y,w,h,16);
    bold(x+28,y+22,22,p->text,"Shortcuts");
    horizon_well(x+190,y+18,w-190-124,36,!keys.waiting);
    clipped(x+204,y+26,w-190-150,15,*keys.query?well_text:well_muted,*keys.query?keys.query:"Type an action or a key...");
    if(!keys.waiting) ui_rect(x+203+ui_width(15,keys.query),y+26,2,19,0,charcoal.accent);
    button(x+w-104,y+20,76,32,"Esc",CANCEL,false);
    int lines=(int)((h-150)/30),n=0;
    if(lines<4) lines=4;
    const char *group="";
    for(int i=0;i<MOUSE_KEYS;i++) {
        if(*keys.query && !SDL_strcasestr(mouse_keys[i][0],keys.query) && !SDL_strcasestr(mouse_keys[i][1],keys.query)) continue;
        if(!n) order[n++]=-MOUSE;
        order[n++]=MOUSE+i;
    }
    for(int i=0;i<SHORTCUTS;i++) {
        if(!key_shown(i)) continue;
        if(strcmp(group,shortcuts[i].group)) {
            // A heading never stands alone at the end of a column.
            if(n%lines==lines-1) order[n++]=SLOTS;
            group=shortcuts[i].group;
            order[n++]=-1-i;
        }
        order[n++]=i;
    }
    keys.pages=SDL_max(1,(n+2*lines-1)/(2*lines));
    keys.page=SDL_clamp(keys.page,0,keys.pages-1);
    float column=(w-84)/2;
    bool changed=false;
    for(int i=0;i<SHORTCUTS;i++) if(!usual(i)) changed=true;
    for(int i=0;i<2*lines && i+keys.page*2*lines<n;i++) {
        int row=order[i+keys.page*2*lines];
        float xx=x+28+(i/lines)*(column+28),yy=y+76+(i%lines)*30;
        if(row==SLOTS) continue;
        if(row==-MOUSE) { mono(xx+8,yy+9,12,p->accent,"Mouse"); continue; }
        if(row<0) { mono(xx+8,yy+9,12,p->accent,shortcuts[-1-row].group); continue; }
        if(row>=MOUSE) {
            const char *const *one=mouse_keys[row-MOUSE];
            key_cap(xx+column-8,yy+4,one[1],p->muted);
            clipped(xx+8,yy+5,column-ui_measure(UI_MONO,12,one[1])-42,14,p->text,one[0]);
            continue;
        }
        const Shortcut *r=&shortcuts[row];
        bool now=keys.waiting==row+1,over=inside(xx,yy,column,29);
        choice_row(xx,yy,column,29,now,over);
        float right=xx+column-8;
        hit(xx,yy,column,29,KEYS_ROW+row);
        if(!usual(row)) {
            button(right-58,yy+3,58,23,"Usual",KEYS_DEFAULT+row,false);
            right-=66;
        }
        const char *text=now?"Press keys...":*bound[row].text?bound[row].text:"No key";
        key_cap(right,yy+4,text,now?p->accent:usual(row)?p->text:p->accent);
        clipped(xx+8,yy+5,right-xx-ui_measure(UI_MONO,12,text)-34,14,p->text,r->name);
    }
    if(!n) label(x+36,y+90,15,p->muted,"Nothing found. Try another word, or a key such as Ctrl+S.");
    ui_rect(x+28,y+h-62,w-56,1,0,p->line);
    float tail=x+w-28;
    if(changed) { button(tail-134,y+h-48,134,32,"All usual keys",KEYS_CLEAR,false); tail-=144; }
    if(keys.clash) { button(tail-104,y+h-48,104,32,"Take it",KEYS_TAKE,true); tail-=114; }
    if(keys.pages>1) {
        char count[16];
        SDL_snprintf(count,sizeof count,"%d / %d",keys.page+1,keys.pages);
        button(tail-32,y+h-48,32,32,">",keys.page+1<keys.pages?KEYS_NEXT:0,false);
        mono(tail-42-ui_measure(UI_MONO,13,count),y+h-41,13,p->muted,count);
        button(tail-84-ui_measure(UI_MONO,13,count),y+h-48,32,32,"<",keys.page?KEYS_BACK:0,false);
        tail-=96+ui_measure(UI_MONO,13,count);
    }
    clipped(x+28,y+h-41,tail-x-36,14,keys.waiting?p->accent:p->muted,*keys.message?keys.message:"Click a line to change its keys.");
    palette_ui=previous;
}
