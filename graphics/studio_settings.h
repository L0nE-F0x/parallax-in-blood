// Application preferences survive Hub / Workbench transitions. Project files,
// exported players and the separate F12 theme preference never carry them.
#include <errno.h>

enum {
    SPEED_DOWN=800, SPEED_UP, INVERT_Y, RESET_CAMERA, COPY_LIBRARY,
    PICK_FEED, CHECK_SETUP, COPY_VERSION, DISMISS_MENU, HIGHLIGHT_THEME
};
enum { UPDATE_READY, UPDATE_HOME, UPDATE_KEY, UPDATE_PEM };

static struct {
    bool loaded,seen,welcome,invert,grid;
    int speed; // Quarter steps, from 25% through 200%.
    int size;  // One of the interface sizes, in percent.
} prefs={.speed=4,.size=100};
static const int sizes[]={75,80,90,100,110,125,150,175,200};
static struct {
    bool menu,highlight;
    int update;
    const char *message;
} options_ui;

#ifndef _WIN32
static const char prefs_file[]="studio-settings.txt";
// The last two lines are there only when they say something, so older files
// stay valid.
static int prefs_text(char *out,size_t cap,int seen,int welcome,int speed,int invert,int grid,int size) {
    char last[16]="";
    if(size!=100) SDL_snprintf(last,sizeof last,"size %d\n",size);
    return SDL_snprintf(out,cap,"PARALLAX 1\nseen %d\nwelcome %d\nspeed %d\ninvert %d\n%s%s",
                       seen,welcome,speed,invert,grid?"grid 1\n":"",last);
}
static void read_prefs(void) {
    int dir=preferences_dir();
    if(dir<0) return;
    int fd=openat(dir,prefs_file,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    close(dir);
    if(fd<0) return;
    char raw[96]={0},canonical[96];
    struct stat st;
    int n=(!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size>0 && st.st_size<(off_t)sizeof raw)
        ?(int)read(fd,raw,sizeof raw-1):0;
    close(fd);
    int seen,welcome,speed,invert,grid=strstr(raw,"\ngrid 1\n")!=NULL,size=100;
    const char *sized=strstr(raw,"\nsize ");
    bool known=!sized;
    if(sized && sscanf(sized,"\nsize %3d",&size)==1) for(size_t i=0;i<SDL_arraysize(sizes);i++) known|=size==sizes[i];
    if(!n || n!=st.st_size ||
       sscanf(raw,"PARALLAX 1\nseen %1d\nwelcome %1d\nspeed %1d\ninvert %1d",&seen,&welcome,&speed,&invert)!=4 ||
       seen>1 || welcome>1 || speed<1 || speed>8 || invert>1 || !known ||
       prefs_text(canonical,sizeof canonical,seen,welcome,speed,invert,grid,size)!=n || memcmp(raw,canonical,(size_t)n)) return;
    prefs.seen=seen; prefs.welcome=welcome; prefs.speed=speed; prefs.invert=invert; prefs.grid=grid; prefs.size=size;
}
static bool store_preference(const char *file,const char *raw,int len) {
    int dir=preferences_dir();
    if(dir<0) return false;
    struct stat st;
    if(fstatat(dir,file,&st,AT_SYMLINK_NOFOLLOW)==0 ? !S_ISREG(st.st_mode) : errno!=ENOENT) {
        close(dir);
        return false;
    }
    char name[96];
    SDL_snprintf(name,sizeof name,".settings-%ld-%llu",(long)getpid(),(unsigned long long)SDL_GetTicksNS());
    int fd=openat(dir,name,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
    if(fd<0) { close(dir); return false; }
    bool ok=write(fd,raw,(size_t)len)==len && !fsync(fd);
    if(close(fd)) ok=false;
    if(!ok || renameat(dir,name,dir,file)) {
        unlinkat(dir,name,0);
        ok=false;
    }
    close(dir);
    return ok;
}
static bool write_prefs(void) {
    char raw[96];
    int len=prefs_text(raw,sizeof raw,prefs.seen,prefs.welcome,prefs.speed,prefs.invert,prefs.grid,prefs.size);
    return store_preference(prefs_file,raw,len);
}
#else
static void read_prefs(void) {}
static bool write_prefs(void) { return false; }
#endif
static void load_prefs(void) {
    if(!prefs.loaded) { read_prefs(); prefs.loaded=true; }
}
static bool welcome_on_start(void) {
    load_prefs();
    return !prefs.seen || prefs.welcome;
}
static void entered_app(void) {
    load_prefs();
    if(!prefs.seen) { prefs.seen=true; (void)write_prefs(); }
}
static float editor_sensitivity(void) { load_prefs(); return prefs.speed*.25f; }
static bool editor_invert(void) { load_prefs(); return prefs.invert; }
static int interface_percent(void) { load_prefs(); return prefs.size; }
// The window has no room for more, so a larger setting changes nothing.
static bool interface_full(void) { return s.w<=1281 || s.h<=761; }
static bool size_step(int a) {
    load_prefs();
    int i=0;
    while(i<(int)SDL_arraysize(sizes)-1 && sizes[i]<prefs.size) i++;
    if(a==SIZE_USUAL) i=3;
    else i=SDL_clamp(i+(a==SIZE_UP?1:-1),0,(int)SDL_arraysize(sizes)-1);
    prefs.size=sizes[i];
    s.nhits=0;
    return write_prefs(); // Without a writable home it lasts for the session.
}
bool studio_grid(void) { load_prefs(); return prefs.grid; }
static bool dressed(void) { return sheet.on && !studio_grid(); }

// Cheap preflight only, on entry or explicit recheck. The SDK verifies the
// signed feed and archives at install time, outside the UI thread.
static int update_setup(void) {
    const char *key=SDL_getenv("PARALLAX_UPDATE_KEY");
#ifndef _WIN32
    int dir=preferences_dir();
    if(dir<0) return UPDATE_HOME;
    bool writable=faccessat(dir,".",W_OK|X_OK,0)==0;
    close(dir);
    if(!writable) return UPDATE_HOME;
    if(!key || key[0]!='/') return UPDATE_KEY;
    int fd=open(key,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    if(fd<0) return UPDATE_KEY;
    struct stat st;
    char pem[8193]={0};
    bool ok=!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_size>0 &&
            st.st_size<(off_t)sizeof pem && read(fd,pem,(size_t)st.st_size)==st.st_size;
    close(fd);
#else
    const char *home=SDL_getenv("PARALLAX_HOME");
    SDL_PathInfo info;
    if(!home || !SDL_GetPathInfo(home,&info) || info.type!=SDL_PATHTYPE_DIRECTORY) return UPDATE_HOME;
    if(!key || !SDL_GetPathInfo(key,&info) || info.type!=SDL_PATHTYPE_FILE) return UPDATE_KEY;
    char pem[8193]={0};
    bool ok=info.size>0 && info.size<sizeof pem;
    SDL_IOStream *file=ok?SDL_IOFromFile(key,"rb"):NULL;
    if(!file) return UPDATE_KEY;
    ok=SDL_ReadIO(file,pem,(size_t)info.size)==(size_t)info.size;
    SDL_CloseIO(file);
#endif
    const char begin[]="-----BEGIN PUBLIC KEY-----",end[]="-----END PUBLIC KEY-----";
    if(!ok || strncmp(pem,begin,sizeof begin-1)) return UPDATE_PEM;
    const char *body=pem+sizeof begin-1;
    const char *tail=body+strspn(body,"\r\nABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=");
    if((*body!='\n' && *body!='\r') || tail-body<60 || strncmp(tail,end,sizeof end-1)) return UPDATE_PEM;
    tail+=sizeof end-1;
    return tail[strspn(tail," \t\r\n")]?UPDATE_PEM:UPDATE_READY;
}

static int settings_key(SDL_Keycode k,bool shift) {
    if(k==SDLK_ESCAPE) return options_ui.menu?DISMISS_MENU:CANCEL;
    if(options_ui.menu) {
        if(k==SDLK_UP || k==SDLK_DOWN) return HIGHLIGHT_THEME;
        if(k==SDLK_RETURN || k==SDLK_KP_ENTER) return options_ui.highlight?SET_PROOF:SET_INK;
        return k==SDLK_T?DISMISS_MENU:0;
    }
    if(k==SDLK_SLASH && !shift) return KEYS;
    if(k==SDLK_TAB && shift) return s.settings==SETTINGS?UPDATES:s.settings-1;
    if(k==SDLK_TAB) return s.settings==UPDATES?SETTINGS:s.settings+1;
    if(k>=SDLK_1 && k<=SDLK_3) return SETTINGS+(int)(k-SDLK_1);
    if(s.settings==SETTINGS) {
        if(k==SDLK_T) return THEME_MENU;
        if(k==SDLK_W) return TOGGLE_START;
        if(k==SDLK_Y) return INVERT_Y;
        if(k==SDLK_MINUS || k==SDLK_KP_MINUS) return SPEED_DOWN;
        if(k==SDLK_EQUALS || k==SDLK_PLUS || k==SDLK_KP_PLUS) return SPEED_UP;
        if(k==SDLK_R) return RESET_CAMERA;
        if(k==SDLK_C) return COPY_LIBRARY;
    }
    if(s.settings==ABOUT && k==SDLK_C) return COPY_VERSION;
    if(s.settings==UPDATES && k==SDLK_R) return CHECK_SETUP;
    return 0;
}
static int settings_action(int a) {
    load_prefs();
    s.drag=false;
    s.nhits=0;
    options_ui.message=NULL;
    if(a==QUIT || a==CANCEL) {
        options_ui.menu=false;
        s.settings=0;
        return a==QUIT?QUIT:0;
    }
    if(a==KEYS) { options_ui.menu=false; s.settings=0; return KEYS; }
    if(a==HIGHLIGHT_THEME) { options_ui.highlight=!options_ui.highlight; return 0; }
    options_ui.menu=false;
    if(a>=SETTINGS && a<=UPDATES) {
        s.settings=a;
        if(a==UPDATES) options_ui.update=update_setup();
    } else if(a==THEME_MENU) {
        s.settings=SETTINGS;
        options_ui.menu=true;
        options_ui.highlight=s.proof;
    } else if(a==SET_INK || a==SET_PROOF) {
        s.proof=theme.light=a==SET_PROOF;
        options_ui.message=theme.override?"Temporary theme override is active.":
                           store_theme()?"Theme saved.":"Theme changed for this session only.";
    } else if(a>=SIZE_DOWN && a<=SIZE_USUAL) {
        options_ui.message=size_step(a)?"Preferences saved.":"Changes apply to this session only.";
    } else if(a==COPY_LIBRARY || a==COPY_VERSION) {
        const char *text=a==COPY_LIBRARY?s.directory:"Parallax Studio 0.1.0-beta.4 / Blood 0.0.26";
        options_ui.message=SDL_SetClipboardText(text)?
            (a==COPY_LIBRARY?"Library path copied.":"Version copied."):"Clipboard unavailable.";
    } else if(s.settings==UPDATES && (a==CHECK_SETUP || a==PICK_FEED)) {
        options_ui.update=update_setup();
        if(a==PICK_FEED && options_ui.update==UPDATE_READY) { s.settings=0; return UPDATE; }
        options_ui.message="Local configuration checked.";
    } else if(s.settings==SETTINGS) {
        if(a==TOGGLE_START) prefs.welcome=!prefs.welcome;
        else if(a==INVERT_Y) prefs.invert=!prefs.invert;
        else if(a==SPEED_DOWN && prefs.speed>1) prefs.speed--;
        else if(a==SPEED_UP && prefs.speed<8) prefs.speed++;
        else if(a==RESET_CAMERA) { prefs.speed=4; prefs.invert=false; }
        else return 0;
        options_ui.message=write_prefs()?"Preferences saved.":"Changes apply to this session only.";
    }
    return 0;
}

static void settings_switch(float x,float y,bool value,int cmd) {
    bold(x-38,y+5,13,value?palette_ui->accent:palette_ui->muted,value?"On":"Off");
    field_switch(x,y,48,26,value,inside(x-43,y-7,98,40),true);
    hit(x-43,y-7,98,40,cmd);
}
static void settings_step(float x,float y,const char *value,int less,int more) {
    horizon_well(x,y,183,36,inside(x,y,183,36));
    field_end(x,y,40,36,false,less,inside(x,y,40,36));
    field_end(x+143,y,40,36,true,more,inside(x+143,y,40,36));
    mono(x+91.5f-ui_measure(UI_MONO,15,value)/2,y+9,15,well_text,value);
    hit(x,y,40,36,less);
    hit(x+143,y,40,36,more);
}
static void theme_row(float x,float y,bool proof,bool list,bool active,int cmd) {
    const StudioPalette *swatch=proof?&ivory:&charcoal;
    bool over=inside(x,y,220,42);
    if(list) {
        choice_row(x,y+1,220,40,proof==s.proof,over);
        if(active) {
            key_ring(x+4,y+4,212,34,5);
            if(proof==s.proof) ui_line(x+5,y+9,x+5,y+33,2,palette_ui->accent);
        }
    } else horizon_key(x,y,220,42,over,horizon_down(over),options_ui.menu);
    ui_rect(x+12,y+11,27,20,3,swatch->panel);
    ui_outline(x+12,y+11,27,20,3,1,swatch->line);
    ui_rect(x+15,y+14,21,3,1,swatch->accent);
    ui_rect(x+15,y+21,12,2,1,swatch->muted);
    bold(x+50,y+11,14,palette_ui->text,proof?"Proof":"Ink");
    label(x+112,y+11,14,palette_ui->muted,proof?"Light":"Dark");
    if(list) {
        if(proof==s.proof) choice_tick(x+196,y+21,palette_ui->text);
    } else {
        ui_line(x+190,y+18,x+196,y+24,1.6f,palette_ui->text);
        ui_line(x+196,y+24,x+202,y+18,1.6f,palette_ui->text);
    }
    hit(x,y,220,42,cmd);
}
static void general_page(float x,float y) {
    const StudioPalette *p=palette_ui;
    bold(x,y+89,16,p->text,"Theme");
    label(x,y+115,13,p->muted,with_keys(theme.override?"Temporary override active":"{theme} switches between light and dark."));
    theme_row(x+378,y+87,s.proof,false,false,THEME_MENU);
    bold(x,y+157,16,p->text,"Interface size");
    char value[12];
    SDL_snprintf(value,sizeof value,"%d%%",prefs.size);
    clipped(x,y+183,400,13,p->muted,interface_full() && prefs.size>=100?"This window has no room for larger panels.":
        with_keys("{size-up} to enlarge, {size-down} to shrink. {size-usual} resets."));
    settings_step(x+415,y+155,value,prefs.size>75?SIZE_DOWN:0,prefs.size<200?SIZE_UP:0);
    y+=62;
    bold(x,y+162,16,p->text,"Show welcome at startup");
    settings_switch(x+550,y+159,prefs.welcome,TOGGLE_START);
    ui_rect(x,y+211,598,1,0,p->line);
    mono(x,y+245,12,p->accent,"EDITOR CAMERA");
    button(x+469,y+236,129,30,"Reset controls",RESET_CAMERA,false);
    bold(x,y+279,16,p->text,"Look sensitivity");
    label(x,y+304,13,p->muted,"Adjust how quickly the view turns as you drag.");
    SDL_snprintf(value,sizeof value,"%d%%",prefs.speed*25);
    settings_step(x+415,y+277,value,prefs.speed>1?SPEED_DOWN:0,prefs.speed<8?SPEED_UP:0);
    bold(x,y+347,16,p->text,"Invert vertical look");
    settings_switch(x+550,y+344,prefs.invert,INVERT_Y);
    ui_rect(x,y+398,598,1,0,p->line);
    mono(x,y+424,12,p->accent,"PROJECT LIBRARY");
    clipped(x,y+452,448,14,p->text,s.directory);
    button(x+469,y+441,129,36,"Copy path   C",COPY_LIBRARY,false);
    if(options_ui.menu) {
        y-=62;
        s.nhits=0;
        hit(0,0,s.w,s.h,DISMISS_MENU);
        palette_ui=&charcoal;
        horizon_panel(x+372,y+134,232,94,13);
        theme_row(x+378,y+140,false,true,!options_ui.highlight,SET_INK);
        theme_row(x+378,y+182,true,true,options_ui.highlight,SET_PROOF);
        palette_ui=p;
    }
}
static void about_page(float x,float y) {
    const StudioPalette *p=palette_ui;
    ui_rect(x,y+91,598,153,6,charcoal.canvas);
    palette_ui=&charcoal;
    lockup(x+30,y+129,220);
    mono(x+76,y+177,12,charcoal.muted,"STUDIO    BETA 4");
    ui_rect(x+282,y+123,1,87,0,charcoal.line);
    mono(x+324,y+112,11,charcoal.muted,"BUILT IN");
    blood(x+320,y+135,217);
    palette_ui=p;
    bold(x,y+282,18,p->text,"Parallax in Blood  /  Beta 4");
    label(x,y+317,15,p->muted,"A 3D game engine and scene editor for Blood projects.");
    ui_rect(x,y+371,598,1,0,p->line);
    mono(x,y+397,12,p->accent,"TOOLCHAIN");
    bold(x,y+425,16,p->text,"Blood 0.0.26");
    label(x,y+451,14,p->muted,"Native desktop host with SDL3 and OpenGL.");
    button(x+440,y+422,158,38,"Copy version   C",COPY_VERSION,false);
}
static void updates_page(float x,float y) {
    const StudioPalette *p=palette_ui;
    bool ready=options_ui.update==UPDATE_READY;
    mono(x,y+94,12,p->accent,"RUNNING ENGINE");
    bold(x,y+120,20,p->text,"Parallax Studio 0.1.0-beta.4");
    const char *base=SDL_GetBasePath();
    // Keep the slot name visible even with a long installation prefix.
    if(base && ui_width(14,base)>598) {
        size_t n=strlen(base);
        if(n>150) base+=n-150;
        while(*base && ui_width(14,base)>572) base++;
        label(x,y+154,14,p->muted,"...");
        clipped(x+20,y+154,578,14,p->muted,base);
    } else clipped(x,y+154,598,14,p->muted,base?base:"Engine directory unavailable");
    ui_rect(x,y+199,598,1,0,p->line);
    bold(x,y+227,18,p->text,"Signed local updates");
    label(x,y+262,14,p->muted,"Install a preview build alongside this one. Your editor stays open.");
    label(x,y+286,14,p->muted,"Your launcher may continue to open the current build.");
    ui_rect(x,y+331,598,86,11,p->tile);
    ui_line(x+1,y+342,x+1,y+406,2,ready?p->line:p->warning);
    const char *state[]={"Ready to select a signed release file","Update folder unavailable",
                         "Public key not configured","Public key file unavailable or invalid"};
    const char *hint[]={"Choose parallax-release.json from a trusted local bundle.",
                        "Set PARALLAX_HOME to an existing writable application folder.",
                        "Point PARALLAX_UPDATE_KEY to a trusted public key file.",
                        "Provide a readable PEM public key in PARALLAX_UPDATE_KEY."};
    bold(x+17,y+347,15,ready?p->text:p->warning,state[options_ui.update]);
    label(x+17,y+374,14,p->muted,hint[options_ui.update]);
    button(x,y+444,169,38,"Check setup   R",CHECK_SETUP,false);
    button(x+384,y+444,214,38,"Choose signed file...",ready?PICK_FEED:0,true);
}
static void settings_draw(void) {
    const float high=642;
    float x=(s.w-900)/2,y=(s.h-high)/2;
    const StudioPalette *previous=palette_ui,*p=body_palette();
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x030305b8);
    palette_ui=p;
    horizon_panel(x,y,900,high,16);
    ui_rect(x,y,222,high,16,charcoal.canvas);
    ui_rect(x+207,y,15,high,0,charcoal.canvas);
    ui_outline(x,y,900,high,16,1,p->line);
    palette_ui=&charcoal;
    emblem(x+24,y+26,26);
    bold(x+63,y+24,20,charcoal.text,"Settings");
    const char *names[]={"General","About","Updates"};
    for(int i=0;i<3;i++) {
        float row=y+87+52*i;
        bool active=s.settings==SETTINGS+i;
        choice_row(x+13,row,196,44,active,inside(x+13,row,196,44));
        bold(x+30,row+12,15,active?charcoal.text:charcoal.muted,names[i]);
        char n[2]={(char)('1'+i),0};
        mono(x+180,row+14,12,active?charcoal.accent:charcoal.muted,n);
        hit(x+13,row,196,44,SETTINGS+i);
    }
    mono(x+26,y+high-48,12,charcoal.muted,"ESC   Close");
    button(x+13,y+high-104,196,36,with_keys("All shortcuts   {keys}"),KEYS,false);
    palette_ui=p;
    float body=x+262;
    bold(body,y+22,25,p->text,names[s.settings-SETTINGS]);
    ui_rect(body,y+68,598,1,0,p->line);
    ui_rect(body,y+high-73,598,1,0,p->line);
    const char *hints[]={"Changes take effect immediately.","Built by ApexForge","Local files only. No online update check."};
    if(s.settings==ABOUT && !options_ui.message) footer_credit(body+px_credit_width(14),y+high-50,14);
    else label(body,y+high-50,14,p->muted,options_ui.message?options_ui.message:hints[s.settings-SETTINGS]);
    button(body+486,y+high-59,112,38,"Done",CANCEL,true);
    if(s.settings==SETTINGS) general_page(body,y);
    else if(s.settings==ABOUT) about_page(body,y);
    else updates_page(body,y);
    palette_ui=previous;
}
