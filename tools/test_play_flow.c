// Linux-only fixture, compiled in place of desktop.c in a temporary copy. It
// runs a small script against the real window: one line after each drawn frame.
// Every event stays in this hidden process.
//   wait N | key NAME | ctrl NAME | down NAME | up NAME | click ID | at X Y
//   press ROW | chip ROW | less ROW | more ROW | field ROW | said TEXT | unsaid TEXT
// ROW is the start of a name in the open Behavior or Game tab.
//   edit LINE | sweep screen A | sweep sheet A | sweep keys A   see below
//   drag CODE DX DY | motion X Y | right X Y | tap CODE [right] | stretch X Y DX DY | turn X Y DX DY | shift KEY | mods shift
//   hold X Y | touch X Y | lift X Y   the mouse or a finger, down and up
//   pad on | pad off | stick X Y (-100..100) | button NAME 1 | button NAME 0
//   type TEXT | wipe N | shot NAME | expect FIELD LOW [HIGH] | until FIELD VALUE | none ID | reach ID BY
//   hud ROW [TEXT] | lock RELATIVE_DIRECTORY | unlock | terminate
//   drop PATH | drop-pair PATH<TAB>PATH   one batch, with spaces allowed in each path
#include <SDL3/SDL.h>
#include <fcntl.h>
#include <signal.h>
#include <sys/file.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static SDL_Window *script_window(const char *title,int w,int h,SDL_WindowFlags flags) {
    const char *driver=SDL_GetCurrentVideoDriver();
    if(!driver || strcmp(driver,"offscreen") || !SDL_getenv("PX_PLAY_SCRIPT")) {
        SDL_SetError("The play flow needs an offscreen script");
        return NULL;
    }
    // PX_PLAY_SIZE=2560x1440 looks at another window size.
    const char *size=SDL_getenv("PX_PLAY_SIZE");
    if(size && sscanf(size,"%dx%d",&w,&h)!=2) return NULL;
    return SDL_CreateWindow(title,w,h,flags | SDL_WINDOW_HIDDEN);
}
// The choice in a file dialog is always PX_PLAY_FILE.
void SDLCALL SDL_ShowOpenFileDialog(SDL_DialogFileCallback callback,void *data,SDL_Window *window,
                                    const SDL_DialogFileFilter *filters,int count,const char *place,bool many) {
    (void)window; (void)filters; (void)count; (void)place; (void)many;
    const char *files[]={SDL_getenv("PX_PLAY_FILE"),NULL};
    callback(data,files,0);
}
// PX_PLAY_DISPLAY=2 is a display that asks for everything twice as large.
float SDLCALL SDL_GetWindowDisplayScale(SDL_Window *window) {
    const char *scale=SDL_getenv("PX_PLAY_DISPLAY");
    (void)window;
    return scale?(float)atof(scale):1;
}
static bool script_present(SDL_Window *window);
// Pushed key events do not reach SDL's own table of held keys.
static bool script_keys[SDL_SCANCODE_COUNT];
static const bool *script_state(int *n) { if(n) *n=SDL_SCANCODE_COUNT; return script_keys; }
#define SDL_CreateWindow script_window
#define px_input window_input
#define SDL_GetKeyboardState script_state
static SDL_Window *script_focus(void);
#define SDL_GetKeyboardFocus script_focus
#define SDL_GL_SwapWindow script_present
#include "../desktop.c"
#undef SDL_CreateWindow
#undef px_input
#undef SDL_GetKeyboardState
#undef SDL_GetKeyboardFocus
static SDL_Window *script_focus(void) { return app.window; }
#undef SDL_GL_SwapWindow

// A button found by its code answers through the same call as a real click.
int px_studio_click(int action);
int px_studio_hit(int i,float *at);
int px_studio_state(int what); // 0 unsaved, 1 undo steps, 2 objects, 3 typing, 4 and 5 pointer, 6 layout faults, 7 Hub or editor, 8 selected objects, 9 the game world behind the editor
int px_sheet_control(int i,bool show);
// studio.c includes the sheet, so ask it for the code behind a visible name.
int px_sheet_code(const char *name,int part);
int px_sheet_find(const char *name,int part); // without bringing it into view
const char *px_studio_title(int slot);
float studio_size(int w,int h,int tall,float display,int percent);
static int clicked;
int px_input(float *delta,size_t n) {
    int a=clicked;
    clicked=0;
    return a?a:window_input(delta,n);
}
static FILE *script;
static int line_number,frames_left,waited;
static int wanted;
static int moved=-1,drag_x,drag_y,drag_dx,drag_dy;
static char until[64];
static int until_value,reach,reach_by;
static int tab_to,tabs;         // Tab until this control has the highlight
static bool tab_back;

static void fail(const char *why) {
    fprintf(stderr,"Play flow line %d failed | %s\n",line_number,why);
    exit(82);
}
static void push(SDL_Event e) { if(!SDL_PushEvent(&e)) fail("push event"); }
static void press(const char *name,SDL_Keymod mod,int part) {
    SDL_Keycode code=SDL_GetKeyFromName(name);
    SDL_Scancode scan=SDL_GetScancodeFromName(name);
    if(!code) fail("unknown key");
    script_keys[scan]=part==1;
    if(part&1) push((SDL_Event){.key={.type=SDL_EVENT_KEY_DOWN,.key=code,.scancode=scan,.mod=mod,.down=true}});
    if(part&2) push((SDL_Event){.key={.type=SDL_EVENT_KEY_UP,.key=code,.scancode=scan,.mod=mod}});
}
// A gamepad that SDL itself reports, so the real driver path runs.
static SDL_Joystick *pad;
static SDL_JoystickID pad_id;
static void pad_plug(bool on) {
    if(on) {
        SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS,"1");
        SDL_VirtualJoystickDesc d;
        SDL_INIT_INTERFACE(&d);
        d.type=SDL_JOYSTICK_TYPE_GAMEPAD; d.naxes=SDL_GAMEPAD_AXIS_COUNT; d.nbuttons=SDL_GAMEPAD_BUTTON_COUNT;
        if(!(pad_id=SDL_AttachVirtualJoystick(&d)) || !(pad=SDL_OpenJoystick(pad_id))) fail(SDL_GetError());
    } else { SDL_CloseJoystick(pad); pad=NULL; if(!SDL_DetachVirtualJoystick(pad_id)) fail(SDL_GetError()); }
}
// How many recovery drafts lie next to the scene? Every level has its own.
static int draft(void) {
    int n=0;
    SDL_free(SDL_GlobDirectory(SDL_getenv("PX_PLAY_PROJECT"),".parallax-draft*",0,&n));
    return n;
}
static int field(const char *name) {
    if(!strcmp(name,"dirty")) return px_studio_state(0);
    if(!strcmp(name,"choice_action")) return px_studio_state(45);
    if(!strcmp(name,"recoverable")) return px_studio_state(47);
    if(!strcmp(name,"notice")) return px_studio_state(48);
    if(!strcmp(name,"undo")) return px_studio_state(1);
    if(!strcmp(name,"count")) return px_studio_state(2);
    if(!strcmp(name,"typing")) return px_studio_state(3);
    if(!strcmp(name,"following")) return px_studio_state(24);
    if(!strcmp(name,"external")) return px_studio_state(25);
    if(!strcmp(name,"changes")) return px_studio_state(26);
    if(!strcmp(name,"change_first")) return px_studio_state(27);
    if(!strcmp(name,"tray")) return px_studio_state(28);
    if(!strcmp(name,"review")) return px_studio_state(29);
    if(!strcmp(name,"shown")) return px_studio_state(32);
    if(!strcmp(name,"clip")) return px_studio_state(39);
    if(!strcmp(name,"selected")) return px_studio_state(36);
    if(!strcmp(name,"source")) return px_studio_state(37);
    if(!strcmp(name,"invitation")) return px_studio_state(38);
    if(!strcmp(name,"far")) return px_studio_state(40);
    if(!strcmp(name,"things")) return px_studio_state(41);
    if(!strcmp(name,"world")) return px_studio_state(42);
    if(!strcmp(name,"brush")) return px_studio_state(43);
    if(!strcmp(name,"task")) return px_studio_state(44);
    if(!strcmp(name,"focused")) return px_studio_state(22);
    if(!strcmp(name,"first")) return px_studio_state(23);
    if(!strcmp(name,"faults")) return px_studio_state(6);
    if(!strcmp(name,"kind")) return px_studio_state(7);
    if(!strcmp(name,"picked")) return px_studio_state(8);
    if(!strcmp(name,"dressed")) return px_studio_state(9);
    if(!strcmp(name,"draft")) return draft();
    if(!strcmp(name,"open")) return px_studio_state(10);
    if(!strcmp(name,"listed")) return px_studio_state(11);
    if(!strcmp(name,"asked")) return px_studio_state(12);
    if(!strcmp(name,"rows")) return px_studio_state(13);
    if(!strcmp(name,"shapes")) return px_studio_state(14);
    if(!strcmp(name,"room")) return px_studio_state(15);
    if(!strcmp(name,"size")) return px_studio_state(16);
    if(!strcmp(name,"panel")) return px_studio_state(17);
    if(!strcmp(name,"x")) return px_studio_state(18);
    if(!strcmp(name,"tall")) return px_studio_state(19);
    if(!strcmp(name,"z")) return px_studio_state(20);
    if(!strcmp(name,"yaw")) return px_studio_state(21);

    if(!strcmp(name,"playing")) return play_active();
    if(!strcmp(name,"menu")) return play_active()?play.info[P_MENU]:-1;
    if(!strcmp(name,"saved")) return play.info[P_SAVED];
    if(!strcmp(name,"score")) return play.info[P_SCORE];
    if(!strcmp(name,"got")) return play.info[P_GOT];
    if(!strcmp(name,"level")) return play.info[P_LEVEL];
    if(!strcmp(name,"levels")) return play.info[P_LEVELS];
    if(!strcmp(name,"sum")) return play.info[P_SUM];
    if(!strcmp(name,"back")) return play.info[P_BACK];
    if(!strcmp(name,"best")) return play.info[P_BEST];
    if(!strcmp(name,"wins")) return play.info[P_WINS];
    if(!strcmp(name,"besttime")) return play.info[P_BEST_TIME];
    if(!strcmp(name,"new")) return play.info[P_NEW];
    if(!strcmp(name,"points")) return play.info[P_POINTS];
    if(!strcmp(name,"elapsed")) return play.info[P_ELAPSED];
    if(!strcmp(name,"health")) return play.info[P_HEALTH];
    if(!strcmp(name,"pressed")) return play.info[P_PRESSED];
    if(!strcmp(name,"dash")) return play.info[P_DASH];
    if(!strcmp(name,"muted")) return play.info[P_MUTED];
    if(!strcmp(name,"near")) return play.shop[0];
    if(!strcmp(name,"wares")) return play.shop[2];
    if(!strcmp(name,"choice_ready")) return play.shop[2]>0 && play.info[P_AGE]>=22; // fade finished, past SHOP_HOLD
    if(!strcmp(name,"choice")) return play.info[P_CHOICE];
    if(!strcmp(name,"keys")) return play.keys[0];
    if(!strcmp(name,"asks")) return play.keys[1];
    if(!strcmp(name,"captions")) { int k=0; for(int i=0;i<3;i++) k+=!!*play.line[PLAY_HEARD+i]; return k; }
    if(!strcmp(name,"stock")) return play.info[P_STOCK]*100+play.info[P_STOCK+1]*10+play.info[P_STOCK+2];
    if(!strcmp(name,"count")) return app.editor[1];
    fail("unknown field");
    return 0;
}
static void shot(const char *name) {
    const char *dir=SDL_getenv("PX_PLAY_SHOTS");
    if(!dir) return;
    char path[4096];
    SDL_snprintf(path,sizeof path,"%s/%s.png",dir,name);
    SDL_Surface *image=SDL_CreateSurface(app.width,app.height,SDL_PIXELFORMAT_RGBA32);
    if(!image) fail("shot");
    glReadPixels(0,0,app.width,app.height,GL_RGBA,GL_UNSIGNED_BYTE,image->pixels);
    if(!SDL_FlipSurface(image,SDL_FLIP_VERTICAL) || !SDL_SavePNG(image,path)) fail("shot");
    SDL_DestroySurface(image);
}
static void sweep_begin(const char *text);
static void sweep_one(char *line);
static bool sweeping(void);
static void swept_last(void);
static void run_line(char *line) {
    static int busy=-1;
    char word[32]="",a[64]="",b[64]="",c[64]="";
    int n=0;
    sscanf(line,"%31s %n%63s %63s %63s",word,&n,a,b,c);
    if(!*word || *word=='#') return;
    fprintf(stderr,"flow %d | %s\n",line_number,line);
    if(!strcmp(word,"wait")) frames_left=atoi(a);
    else if(!strcmp(word,"key")) press(a,0,3);
    else if(!strcmp(word,"ctrl")) press(a,SDL_KMOD_CTRL,3);
    else if(!strcmp(word,"shift")) press(a,SDL_KMOD_SHIFT,3);
    else if(!strcmp(word,"sweep")) sweep_begin(line+n);
    else if(!strcmp(word,"edit")) sweep_one(line+n);
    else if(!strcmp(word,"right")) {
        push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=SDL_BUTTON_RIGHT,.down=true,.x=(float)atof(a),.y=(float)atof(b)}});
        push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=SDL_BUTTON_RIGHT,.x=(float)atof(a),.y=(float)atof(b)}});
    }
    // `tap CODE [right]` presses the middle of a control with the real mouse events.
    else if(!strcmp(word,"tap")) {
        float at[2]; int found=-1;
        for(int i=0,code;(code=px_studio_hit(i,at))>=0;i++) if(code==atoi(a)) { found=i; break; }
        if(found<0) fail("no such control to tap");
        int button=!strcmp(b,"right")?SDL_BUTTON_RIGHT:SDL_BUTTON_LEFT;
        push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=(Uint8)button,.down=true,.x=at[0],.y=at[1]}});
        push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=(Uint8)button,.x=at[0],.y=at[1]}});
    }
    // `stretch X Y DX DY`: press, move there, let go. `turn` does it with the right button.
    else if(!strcmp(word,"stretch") || !strcmp(word,"turn")) {
        float x=0,y=0,dx=0,dy=0;
        if(sscanf(line+n,"%f %f %f %f",&x,&y,&dx,&dy)!=4) fail("bad stretch");
        int button=*word=='t'?SDL_BUTTON_RIGHT:SDL_BUTTON_LEFT;
        push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=(Uint8)button,.down=true,.x=x,.y=y}});
        for(int i=1;i<=4;i++) push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=x+dx*i/4,.y=y+dy*i/4,.xrel=dx/4,.yrel=dy/4}});
        push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=(Uint8)button,.x=x+dx,.y=y+dy}});
    }
    else if(!strcmp(word,"motion")) push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=(float)atof(a),.y=(float)atof(b)}});
    // Held while the mouse works: mods shift | mods ctrl | mods both | mods none
    else if(!strcmp(word,"mods"))
        SDL_SetModState(!strcmp(a,"shift")?SDL_KMOD_LSHIFT:!strcmp(a,"ctrl")?SDL_KMOD_LCTRL:!strcmp(a,"both")?SDL_KMOD_LSHIFT|SDL_KMOD_LCTRL:SDL_KMOD_NONE);
    else if(!strcmp(word,"drag")) {
        int code=atoi(a);
        if(px_studio_click(code)<0) fail("nothing to drag");
        drag_x=px_studio_state(4); drag_y=px_studio_state(5);
        drag_dx=atoi(b); drag_dy=atoi(c); moved=0;
    }
    else if(!strcmp(word,"down")) press(a,0,1);
    else if(!strcmp(word,"up")) press(a,0,2);
    else if(!strcmp(word,"click")) {
        if((clicked=px_studio_click(atoi(a)))<0) { if(sweeping()) swept_last(); fail("no such button"); }
    }
    else if(!strcmp(word,"none")) { if(px_studio_click(atoi(a))>=0) fail("button should be missing"); }
    else if(!strcmp(word,"press") || !strcmp(word,"less") || !strcmp(word,"more") || !strcmp(word,"field") || !strcmp(word,"chip")) {
        int code=px_sheet_code(line+n,*word=='l'?1:*word=='m'?2:*word=='f'?3:*word=='c'?5:0);
        if(code<=0) fail("no such control in the sheet");
        // Two frames bring it into view first.
        wanted=code; frames_left=2;
    }
    else if(!strcmp(word,"said")) { if(px_sheet_code(line+n,4)<0) fail("the sheet does not say that"); }
    else if(!strcmp(word,"hud")) {
        int i=atoi(a);
        const char *want=strchr(line+n,' ');
        if(i<0 || i>=PLAY_TEXTS || strcmp(want?want+1:"",play.text[i])) fail("wrong HUD text");
        if(i==5 && play.info[P_MENU]==SCREEN_NONE && want && !play.info[P_SAY]) fail("hidden HUD text");
    }
    else if(!strcmp(word,"line")) {
        // A line that the menus were given, see px_play_words. "line 4 Paused"
        const int i=atoi(a);
        const char *want=strchr(line+n,' ');
        if(i<0 || i>=PLAY_LINES || strcmp(want?want+1:"",play.line[i])) { fprintf(stderr,"line %d is \"%s\"\n",i,play.line[i]); fail("wrong words"); }
    }
    // `resize W H`: the person changes the window.
    else if(!strcmp(word,"resize")) { if(!SDL_SetWindowSize(app.window,atoi(a),atoi(b))) fail(SDL_GetError()); }
    // `tab CODE` and `tabrow NAME`, `tabless`, `tabmore`, `tabfield`: with the keyboard alone, like a person. `back CODE` goes the other way.
    else if(!strcmp(word,"tab") || !strcmp(word,"back")) { tab_to=atoi(a); tabs=0; tab_back=*word=='b'; }
    else if(!strcmp(word,"tabrow") || !strcmp(word,"tabless") || !strcmp(word,"tabmore") || !strcmp(word,"tabfield")) {
        int code=px_sheet_find(line+n,word[3]=='l'?1:word[3]=='m'?2:word[3]=='f'?3:0);
        if(code<=0) fail("no such control in the sheet");
        tab_to=code; tabs=0; tab_back=false;
    }
    else if(!strcmp(word,"unsaid")) { if(px_sheet_code(line+n,4)>=0) fail("the sheet should not say that"); }
    // `measure W H SCREEN DISPLAY PERCENT WANT`: the size on a display that is not here.
    else if(!strcmp(word,"measure")) {
        int w,h,tall,percent,want; float display;
        if(sscanf(line+n,"%d %d %d %f %d %d",&w,&h,&tall,&display,&percent,&want)!=6) fail("bad measure");
        int got=(int)roundf(studio_size(w,h,tall,display,percent)*100);
        if(got!=want) { fprintf(stderr,"size is %d, expected %d\n",got,want); fail("wrong size"); }
    }
    // `shape 2 Mail coach`: what the third model is called on screen.
    else if(!strcmp(word,"shape")) {
        const char *want=strchr(line+n,' '),*got=px_studio_title(atoi(a));
        if(!want || strcmp(want+1,got)) { fprintf(stderr,"shape %s is \"%s\"\n",a,got); fail("wrong name"); }
    }
    else if(!strcmp(word,"at")) {
        float x=(float)atof(a),y=(float)atof(b);
        push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=x,.y=y}});
        push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=SDL_BUTTON_LEFT,.down=true,.x=x,.y=y}});
        push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=SDL_BUTTON_LEFT,.x=x,.y=y}});
    }
    else if(!strcmp(word,"hold") || !strcmp(word,"touch") || !strcmp(word,"lift")) {
        // SDL turns a finger into this mouse. `lift` ends either of them.
        push((SDL_Event){.button={.type=*word=='l'?SDL_EVENT_MOUSE_BUTTON_UP:SDL_EVENT_MOUSE_BUTTON_DOWN,.which=*word=='t'?SDL_TOUCH_MOUSEID:0,
             .button=SDL_BUTTON_LEFT,.down=*word!='l',.x=(float)atof(a),.y=(float)atof(b)}});
    }
    else if(!strcmp(word,"drop") || !strcmp(word,"drop-pair")) {
        static char file[4096]; // SDL keeps only the pointer.
        SDL_strlcpy(file,line+n,sizeof file);
        char *second=NULL;
        if(!strcmp(word,"drop-pair")) {
            second=strchr(file,'\t');
            if(!second || second==file || !second[1] || strchr(second+1,'\t')) fail("expected two tab-separated paths");
            *second++='\0';
            push((SDL_Event){.drop={.type=SDL_EVENT_DROP_BEGIN}});
        }
        push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data=file}});
        if(second) {
            push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data=second}});
            push((SDL_Event){.drop={.type=SDL_EVENT_DROP_COMPLETE}});
        }
    }
    else if(!strcmp(word,"wheel")) {
        push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=(float)atof(a),.y=(float)atof(b)}});
        push((SDL_Event){.wheel={.type=SDL_EVENT_MOUSE_WHEEL,.y=(float)atof(c),.mouse_x=(float)atof(a),.mouse_y=(float)atof(b)}});
    }
    else if(!strcmp(word,"pad")) pad_plug(!strcmp(a,"on"));
    else if(!strcmp(word,"stick")) {
        if(!SDL_SetJoystickVirtualAxis(pad,SDL_GAMEPAD_AXIS_LEFTX,(Sint16)(atoi(a)*327)) ||
           !SDL_SetJoystickVirtualAxis(pad,SDL_GAMEPAD_AXIS_LEFTY,(Sint16)(atoi(b)*327))) fail(SDL_GetError());
    }
    else if(!strcmp(word,"button")) {
        SDL_GamepadButton k=SDL_GetGamepadButtonFromString(a);
        if(k==SDL_GAMEPAD_BUTTON_INVALID || !SDL_SetJoystickVirtualButton(pad,k,atoi(b)!=0)) fail("pad button");
    }
    else if(!strcmp(word,"wipe")) for(int i=atoi(a);i>0;i--) press("Backspace",0,3);
    else if(!strcmp(word,"type")) {
        if(!SDL_TextInputActive(app.window)) fail("no text field is active");
        static char text[8][256];
        static int at;
        char *t=text[at++%8];
        SDL_strlcpy(t,line+n,256);
        push((SDL_Event){.text={.type=SDL_EVENT_TEXT_INPUT,.text=t}});
    }
    else if(!strcmp(word,"shot")) shot(a);
    else if(!strcmp(word,"until")) { SDL_strlcpy(until,a,sizeof until); until_value=atoi(b); waited=0; }
    else if(!strcmp(word,"reach")) { reach=atoi(a); reach_by=atoi(b); waited=0; }
    else if(!strcmp(word,"tell")) fprintf(stderr,"%s is %d\n",a,field(a));
    else if(!strcmp(word,"expect")) {
        int v=field(a),low=atoi(b),high=*c?atoi(c):low;
        if(v<low || v>high) {
            fprintf(stderr,"%s is %d, expected %d to %d\n",a,v,low,high);
            fail("wrong value");
        }
    }
    // Another program replaces or removes a project file, or the power fails.
    else if(!strcmp(word,"swap") || !strcmp(word,"lose")) {
        char path[4200],from[4200];
        SDL_snprintf(path,sizeof path,"%s/%s",SDL_getenv("PX_PLAY_PROJECT"),a);
        SDL_snprintf(from,sizeof from,"%s/../staged",SDL_getenv("PX_PLAY_PROJECT"));
        if(*word=='s'?rename(from,path):remove(path)) fail("could not change the file");
    }
    else if(!strcmp(word,"lock")) {
        char path[4200];
        SDL_snprintf(path,sizeof path,"%s/%s",SDL_getenv("PX_PLAY_PROJECT"),a);
        if(busy>=0 || (busy=open(path,O_RDONLY))<0 || flock(busy,LOCK_EX|LOCK_NB)) fail("cannot hold the folder");
    }
    else if(!strcmp(word,"unlock")) {
        if(busy<0 || close(busy)) fail("cannot unlock the folder");
        busy=-1;
    }
    else if(!strcmp(word,"terminate")) raise(SIGTERM);
    else if(!strcmp(word,"die")) _Exit(9);
    else if(!strcmp(word,"refocus")) {
        push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_LOST});
        push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_GAINED});
    }
    else if(!strcmp(word,"quit")) push((SDL_Event){.type=SDL_EVENT_QUIT});
    else fail("unknown word");
}
// ---- Every edit --------------------------------------------------------------
// `edit LINE` runs a line that must change the scene. `sweep screen A | B`
// brings a page up with the lines A and B and then clicks every control on it,
// one by one. `sweep sheet` does so for the right panel and `sweep keys` for
// the shortcuts. Whatever a click changes must count as unsaved work, must be
// in the recovery draft and must be gone after a single undo.
typedef struct { int code; const char *key; SDL_Keymod mod; } Item;
static struct {
    int step,line,at,n,undo,edits,lines;
    char setup[6][96];
    Item item[1200];
    bool on,must;
} sweep;
// These leave the scene, open a page of their own, change only the view or
// start a program. A new control is swept unless someone adds it here.
static bool not_an_edit(int code) {
    static const int out[]={200,201,202,203,204,205,206,208,218,219,530,531,770,774,775,776,777,780,781,782,785,860,
                            1014,1015,1025,1026,1027,1003,1004,7010,789,3100,3300,3301,3302,3310,3312};
    for(size_t i=0;i<SDL_arraysize(out);i++) if(out[i]==code) return true;
    return (code>=760 && code<764) || (code>=1000 && code<1003) || (code>=3030 && code<3060) || (code>=3360 && code<3384) || (code>=7100 && code<8200) || (code>=7000 && code<7003);
}
static void item_add(Item it) {
    for(int i=0;i<sweep.n;i++) if(it.code && sweep.item[i].code==it.code) return;
    if(sweep.n==(int)SDL_arraysize(sweep.item)) fail("too many controls");
    sweep.item[sweep.n++]=it;
}
static void item_name(char *out,size_t n) {
    const Item *it=&sweep.item[sweep.at];
    if(it->key) SDL_snprintf(out,n,"key %s%s%s",it->mod&SDL_KMOD_CTRL?"Ctrl+":"",it->mod&SDL_KMOD_SHIFT?"Shift+":"",it->key);
    else if(it->code>=0) SDL_snprintf(out,n,"control %d",it->code);
    else SDL_snprintf(out,n,"edit");
}
static bool sweeping(void) { return sweep.on && sweep.at>0; }
static void swept_last(void) {
    char what[64];
    sweep.at--;
    item_name(what,sizeof what);
    fprintf(stderr,"after %s\n",what);
}
static void sweep_fail(const char *why) {
    char what[64];
    item_name(what,sizeof what);
    fprintf(stderr,"%s | dirty %d draft %d undo %d, before %d\n",what,field("dirty"),field("draft"),field("undo"),sweep.undo);
    fail(why);
}
static void sweep_begin(const char *text) {
    memset(&sweep,0,sizeof sweep);
    sweep.on=true;
    bool sheet=!strncmp(text,"sheet",5),keys=!strncmp(text,"keys",4);
    text+=strcspn(text," ");
    while(*text) {
        text+=strspn(text," |");
        size_t n=strcspn(text,"|");
        while(n && text[n-1]==' ') n--;
        if(n) SDL_strlcpy(sweep.setup[sweep.lines++],text,SDL_min(n+1,sizeof sweep.setup[0]));
        text+=strcspn(text,"|");
    }
    sweep.at=sheet?-1:keys?-2:-3;
}
static void sweep_collect(int kind) {
    static const char *keys[]={"Left","Right","Up","Down","1","2","3","4","[","]","-","=",",",".","N","T","X","B","V","0","Delete","Insert","I"};
    if(kind==-1) for(int i=0,c;(c=px_sheet_control(i,false))>=0;i++) if(c) item_add((Item){.code=c});
    if(kind==-3) for(int i=0,c;(c=px_studio_hit(i,NULL))>=0;i++) if(!not_an_edit(c) && !(c>=4000 && c<7000)) item_add((Item){.code=c});
    if(kind==-2) {
        for(size_t i=0;i<SDL_arraysize(keys);i++) {
            item_add((Item){.key=keys[i]});
            item_add((Item){.key=keys[i],.mod=SDL_KMOD_SHIFT});
        }
        item_add((Item){.key="G",.mod=SDL_KMOD_CTRL});
        item_add((Item){.key="G",.mod=SDL_KMOD_CTRL|SDL_KMOD_SHIFT});
        item_add((Item){.key="T",.mod=SDL_KMOD_CTRL});
        item_add((Item){.key="F2",.mod=SDL_KMOD_SHIFT});
    }
    if(!sweep.n) fail("nothing to sweep");
}
// One step whenever the script would read its next line.
static void sweep_step(void) {
    const Item *it=&sweep.item[SDL_max(0,sweep.at)];
    frames_left=2;
    switch(sweep.step) {
    case 0: // The page.
        if(sweep.line<sweep.lines) { run_line(sweep.setup[sweep.line++]); frames_left=SDL_max(frames_left,2); return; }
        if(sweep.at<0) { int kind=sweep.at; sweep.at=0; sweep_collect(kind); it=sweep.item; }
        if(field("dirty") || field("draft")) sweep_fail("the scene should be clean here");
        sweep.undo=field("undo");
        for(int i=0,c;it->code && (c=px_sheet_control(i,false))>=0;i++) if(c==it->code) { px_sheet_control(i,true); break; }
        sweep.step=1;
        return;
    case 1: // The control. One that went away with its page is no fault.
        if(it->key) press(it->key,it->mod,3);
        else if(it->code>=0 && (clicked=px_studio_click(it->code))<0) { clicked=0; sweep.step=4; return; }
        sweep.step=2;
        return;
    case 2:
        if(field("typing")) {
            push((SDL_Event){.text={.type=SDL_EVENT_TEXT_INPUT,.text="7"}});
            press("Return",0,3);
        }
        sweep.step=3; frames_left=3;
        return;
    case 3:
        if(field("dirty")) {
            sweep.edits++;
            if(!field("draft")) sweep_fail("this edit is not in the recovery draft");
            if(field("undo")!=sweep.undo+1) sweep_fail("this edit is not one undo step");
            press("Z",SDL_KMOD_CTRL,3);
            sweep.must=false;
        } else if(field("undo")!=sweep.undo) sweep_fail("this edit is not marked as unsaved");
        else if(sweep.must) sweep_fail("this line should change the scene");
        sweep.step=4;
        return;
    default:
        if(field("dirty")) sweep_fail("one undo does not take this edit back");
        if(field("draft")) sweep_fail("the draft stays after undo");
        // Reopen folded palettes and groups before the next setup needs their controls.
        if((it->code>=1005 && it->code<=1007) || (it->code>=2100 && it->code<3000)) {
            px_studio_click(it->code); clicked=0;
        }
        sweep.step=sweep.line=0;
        if(++sweep.at<sweep.n) return;
        sweep.on=false;
        fprintf(stderr,"swept %d controls | %d edits\n",sweep.n,sweep.edits);
    }
}
static void sweep_one(char *line) {
    if(field("dirty") || field("draft")) fail("the scene should be clean here");
    memset(&sweep,0,sizeof sweep);
    sweep.on=sweep.must=true;
    sweep.n=1; sweep.step=2; sweep.item[0].code=-1; sweep.undo=field("undo");
    run_line(line);
    frames_left=SDL_max(frames_left,3);
}
static bool script_present(SDL_Window *window) {
    if(!script && !(script=fopen(SDL_getenv("PX_PLAY_SCRIPT"),"r"))) fail("no script");
    if(*until) {
        if(field(until)==until_value) *until=0;
        else if(++waited>3600) fail("waited too long");
    } else if(frames_left>0) frames_left--;
    else if(reach) {
        // Press one button until another one shows up.
        int i=0,c;
        while((c=px_studio_hit(i,NULL))>=0 && c!=reach) i++;
        if(c==reach) reach=0;
        else if(++waited>64 || (clicked=px_studio_click(reach_by))<0) fail("the button never shows up");
        frames_left=2;
    }
    else if(tab_to) {
        int at=px_studio_state(22);
        if(at==tab_to) { fprintf(stderr,"%d tabs to %d\n",tabs,at); tab_to=0; }
        else if(++tabs>300) fail("Tab never gets there");
        else { press("Tab",(at?0:SDL_KMOD_CTRL)|(tab_back?SDL_KMOD_SHIFT:0),3); frames_left=1; }
    }
    else if(wanted) {
        clicked=px_studio_click(wanted);
        wanted=0;
        if(clicked<0) fail("the control does not answer");
        frames_left=1;
    }
    else if(moved>=0) {
        // A drag: press, move in two steps, let go.
        float x=(float)(drag_x+drag_dx*moved/2),y=(float)(drag_y+drag_dy*moved/2);
        push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=x,.y=y}});
        if(moved==2) push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=SDL_BUTTON_LEFT,.x=x,.y=y}});
        moved=moved==2?-1:moved+1;
        frames_left=1;
    }
    else if(sweep.on) sweep_step();
    else {
        char line[512];
        if(!fgets(line,sizeof line,script)) fail("the script ended before the window closed");
        line[strcspn(line,"\n")]=0;
        line_number++;
        run_line(line);
    }
    return SDL_GL_SwapWindow(window);
}
