#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif
#include "studio.h"
#include "studio_docks.h"
#include "material.h"
#include "ui.h"
#include "credit.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <fcntl.h>
#include <signal.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

// Workbench events 200+ are consumed by studio.blood. Ordinary commands reuse
// the desktop key map. Native file dialogs never run Blood on their callback.
enum {
    PLAY=200, PAUSE, STOP, SAVE, RELOAD, BUILD, HOME, PICK, RECOVER,
    HANDLE_PREVIEW=209, HANDLE_COMMIT, HANDLE_CANCEL, SET_TRANSFORM=212, SET_NAME, SET_GROUP,
    ASSETS=215, LOG, PROFILE, BUILD_WEB=219,
    OPEN=220, NEW, TEMPLATE, PROJECT, HARBOR, EXPLORE, BEACON, STORM, ICE,
    UPDATE, QUIT, CANCEL, DISCARD, CONFIRM, PREV, NEXT, COMBINE=236, COMBINE_DRAFT=237,
    REGION=250, LOOK=254, ASSET_BACK, ASSET_NEXT,
    ENTITY=300, ADD_A=500, ADD_B, FORGE_ADD=531, LIBRARY=600, HANDLE_X=760, HANDLE_SIZE, HANDLE_Z, HANDLE_TURN,
    CREDIT=770, CHECK_SITE=771, SAMPLES, OPTIONS, TOUR, CONNECT, COPY_MCP, THEME=777,
    SIZE_DOWN=810, SIZE_UP, SIZE_USUAL, COPY_MESSAGE,
    SETTINGS=780, ABOUT, UPDATES, ENTER_APP, SHOW_WELCOME, THEME_MENU,
    SET_INK, SET_PROOF, TOGGLE_START, SHOW_GRID,
    DIVIDER=1000, DIVIDER_RIGHT, DIVIDER_BOTTOM, MAXIMIZE, RESET_LAYOUT,
    EXACT_X=1010, EXACT_H, EXACT_Z, EXACT_YAW, FIND_OBJECT, PLAY_WEB,
    RENAME_NODE=1020, GROUP_NODES, UNGROUP_NODES, NEXT_POSE, PAUSE_POSE, WEB_TRAY, WEB_FORMAT, WEB_BACKEND, SHELF_FOCUS, FOLLOW_EDITS=1030, CHANGES=1031,
    INVITE_TAB=1037, INVITE_SHOW, INVITE_DISMISS,
    REVIEW_OPEN=1040, REVIEW_PREV, REVIEW_NEXT, REVIEW_BEFORE, REVIEW_SHOW, REVIEW_AFTER, REVIEW_CLIP,
    FRAME_OBJECT=1200, TOGGLE_OBJECT=1330, TOGGLE_PICK=1458, SELECT_GROUP, SELECT_ALL, HIDE_GROUP, LOCK_GROUP, SHOW_ALL,
    BRANCH=1700, FOLD=2100,
    ASSIGN_A=3000, IMPORT_A=3030, DROP_A=3060, STARTER=3090, KEYS=3100,
    NODES_COPY=3350, NODES_PASTE, NODES_PASTE_HERE, LOOK_HERE, BOX_PICK, BOX_ADD,
    SHAPE_MENU=3360, GAME_MENU=3430, RENAME_GAME=3560, COPY_GAME, TRASH_GAME, SOUND_FILE, DROPPED, END_NOW,
    FIND_FAR=3570, FIND_FAR_LAST=3633, LIFT_DOWN=3640, LIFT_UP, EXACT_LIFT, PLANTS_PAGE, BRUSH_ESC,
    HIDE_OBJECT=7100, LOCK_OBJECT=7228, HIDE_BRANCH=7400, LOCK_BRANCH=7800
};
typedef struct { char name[25],group[40]; bool active,hidden,locked; } SceneNode;
typedef struct { char path[40]; int parent,depth,total,own,marked,hidden,locked; bool closed; } Branch;
typedef struct { int action,depth; } OutlineRow;
enum { BRANCH_LIMIT=3*PROP_LIMIT };
// Every group of codes ends before the next one starts. An overlap would let
// one click run a second command.
#define CODES_FIT(first,count,next) _Static_assert((first)+(count)<=(next),"action codes overlap: " #first " and " #next)
CODES_FIT(ENTITY,PROP_LIMIT,ADD_A);
CODES_FIT(ADD_A,PROP_SLOTS,FORGE_ADD);
CODES_FIT(REVIEW_OPEN,REVIEW_CLIP-REVIEW_OPEN+1,FRAME_OBJECT);
CODES_FIT(FRAME_OBJECT,PROP_LIMIT,TOGGLE_OBJECT);
CODES_FIT(TOGGLE_OBJECT,PROP_LIMIT,TOGGLE_PICK);
CODES_FIT(BRANCH,BRANCH_LIMIT,FOLD);
CODES_FIT(FOLD,BRANCH_LIMIT,ASSIGN_A);
CODES_FIT(ASSIGN_A,PROP_SLOTS,IMPORT_A);
CODES_FIT(IMPORT_A,PROP_SLOTS,DROP_A);
CODES_FIT(DROP_A,PROP_SLOTS,STARTER);
CODES_FIT(SHAPE_MENU,PROP_SLOTS,GAME_MENU);
CODES_FIT(GAME_MENU,128,RENAME_GAME);
CODES_FIT(LIBRARY,128,HANDLE_X);
CODES_FIT(HIDE_OBJECT,PROP_LIMIT,LOCK_OBJECT);
CODES_FIT(LOCK_OBJECT,PROP_LIMIT,HIDE_BRANCH);
CODES_FIT(HIDE_BRANCH,BRANCH_LIMIT,LOCK_BRANCH);
static bool in_slots(int code,int first) { return code>=first && code<first+PROP_SLOTS; }
static bool on_branch(int code) { // hide or lock a whole group
    return code>=HIDE_BRANCH && code<LOCK_BRANCH+BRANCH_LIMIT;
}
static bool model_change(int code) { return code==FORGE_ADD || in_slots(code,IMPORT_A); }
typedef struct { float x,y,w,h; int action; } Hit;
typedef struct { const char *name, *shortcut; int action; } SearchResult;
static struct {
    bool searching,objects;
    char query[80];
    int results,cursor,first,hint;
    Uint64 hint_since;
    SearchResult matches[PROP_LIMIT];
    SceneNode nodes[PROP_LIMIT];
    Branch branches[BRANCH_LIMIT];
    OutlineRow rows[BRANCH_LIMIT+PROP_LIMIT];
    int parents[PROP_LIMIT],nbranches,nrows,nactive,node_edit;
    bool tree_dirty,reveal,bad_text,none;
    char node_text[40];
    int kind, grid, mode, tab, selected, count, pending, choice, scroll, page, slot;
    bool external, dirty, draft, wire, naming, harbor, drag, focus_lost, classic, circuit, salvage, tempest, picked_world;
    char game[80];
    int site[10], site_state;
    float outline[384];
    int progress[8];
    float goal[8];
    Shelf shelf;
    bool menu_keyboard;
    int menu_slot,tree_fit,tight,starter,menu,menu_at,menu_from,following;
    char tight_text[48];
    float menu_x[7],menu_y[7];
    int own,asking; // the game in the Hub that a menu or a question is about
    // The right button and the selection box: 1 is down, 2 has moved.
    bool here_view; // the menu came from the scene, not from the Outliner
    int right,box,clip,here; // copied objects, and 1 for a point on the ground, 2 for an object
    float press_x,press_y,here_at[2];
    char moves[72];
    int region, slots, guide, copied, payload;
    bool samples, options, proof, welcome;
    int settings;
    bool maximized,replace_value,invalid_number;
    bool far_number,number_from_focus; // large-world units and keyboard return
    int number,values[4],entered,entered_axis,disabled;
    Docks docks;
    bool docks_loaded;
    char numeric[10];
    SDL_Cursor *resize_cursor[2];
    int cursor_shape;
    int handle, offset;
    bool moved,close_after_drag,credit_pressed;
    float axis_x[3],axis_y[3],start_x,start_y,rate_x,rate_y;
    int place[4]; // X, height, Z and rotation of the pivot, as shown
    float ring[6],held_ring[6],angle,turned,swept,turn_last; // centre, then what one unit along x and z is on screen
    int undo,redo,revision;
    enum { NORMAL_NOTICE, UNDO_TIP, EXPIRED_TIP } notice;
    unsigned heard,play_intro; // messages so far, and the notice at the start of Play
    float scale,w,h,mx,my;
    int vx,vy,vw,vh;
    int invitation; char invite_lines[512];
    int changes[20]; char change_lines[1536];
    int review[12],review_scroll,review_folded; char review_lines[1536]; bool review_maximized;
    char name[129], root[4096], label[PROP_SLOTS][256], title[PROP_SLOTS][256], log[4][256];
    char path[4096], projects[128][128], input[36], directory[4096];
    const char *name_issue;
    int previous_starter;
    int nprojects, nhits;
    Hit hits[512];
    SDL_Window *window;
    SDL_Process *task;
    int task_id,build_target;
    char export_result[256], web_mode[32], web_role[40], web_issue[64];
    int saved_format, saved_backend, web_format, web_backend;
    size_t export_used;
    unsigned long long last;
} s;
#include "studio_theme.h"
// A running game sends its own objects to the renderer. The panels keep
// showing the edited scene, so they read the last list from Edit mode.
static struct { int id[PROP_LIMIT],slot[PROP_LIMIT],n,selected,values[4]; } edited;
static void keep_nodes(int n) {
    if(!s.mode) for(int i=0;i<n && i<PROP_LIMIT;i++) { edited.id[i]=prop_id_at((size_t)i); edited.slot[i]=prop_slot_at((size_t)i); }
}
static int node_id(size_t i) { return i<PROP_LIMIT?edited.id[i]:-1; }
static int node_slot(size_t i) { return i<PROP_LIMIT?edited.slot[i]:-1; }

static const char *leaf(const char *p) {
    const char *name=p;
    while(*p) { if (*p=='/' || *p=='\\') name=p+1; ++p; }
    return name;
}

static void title_models(void) {
    px_shelf_titles(s.label[0],sizeof s.label,s.title[0],sizeof s.title,s.slots);
}
static const char *model_title(int slot) { return (unsigned)slot<PROP_SLOTS?s.title[slot]:""; }

static bool copy(char *dst,size_t cap,const char *v,size_t n) {
    if (!v || !n) { *dst=0; return true; }
    if (n>=cap || memchr(v,0,n)) return false;
    memcpy(dst,v,n);
    dst[n]=0;
    return true;
}

// Cooperate with revision-checked MCP commits. Never block the render loop
// waiting on a second writer. Win32 currently uses the project byte recheck.
static int build_lock=-1;
static bool web_task(int id) { return id==BUILD_WEB || id==PLAY_WEB; }
static bool export_task(int id) { return id==BUILD || web_task(id); }
int px_world_edit(const char *root,size_t a,const char *scene,size_t b,const char *wish,size_t c,char *out,size_t n);
static int project_lock(const char *path,size_t length,bool shared) {
    char dir[4096];
    if(!length || !copy(dir,sizeof(dir),path,length)) return -1;
#ifndef _WIN32
    for(int turn=0;;turn++) {
        int fd=open(dir,O_RDONLY|O_NONBLOCK);
        if(fd<0) return -1;
        struct stat st;
        if(fstat(fd,&st)<0 || !S_ISDIR(st.st_mode) || flock(fd,(shared?LOCK_SH:LOCK_EX)|LOCK_NB)<0) {
            close(fd);
            return -1;
        }
        // An agent or tool was cut off in the middle of a change of several
        // files. tools/project_mcp.py finishes it, under its own lock.
        if(fstatat(fd,".mcp-change",&st,AT_SYMLINK_NOFOLLOW)<0) return fd;
        close(fd);
        char said[8192];
        int n=turn?0:px_world_edit(dir,strlen(dir),"-",1,"[]",2,said,sizeof(said)-1);
        if(turn || n<=0) {
            fputs("A change of this project was cut off and cannot be finished. Look at .mcp-change in its folder.\n",stderr);
            return -1;
        }
    }
#else
    (void)shared;
    return 0;
#endif
}
int px_project_lock(const char *path,size_t length) { return project_lock(path,length,false); }
void px_project_unlock(int fd) {
#ifndef _WIN32
    if(fd>=0) close(fd);
#else
    (void)fd;
#endif
}

int px_label_asset(int index,const char *v,size_t n) {
    char path[1025];
    if((unsigned)index>=PROP_SLOTS || !copy(path,sizeof(path),v,n)) return -1;
    SDL_strlcpy(s.label[index],leaf(path),sizeof(s.label[index]));
    if(!index) s.slots=2;
    if(index>=s.slots) s.slots=index+1;
    title_models();
    return 0;
}
// For tests: what a shape is called on screen.
const char *px_studio_title(int slot) { return slot<s.slots?model_title(slot):""; }

// studio_keys.h names the keys for everything that is drawn before it.
enum { KEYS_PAGE=98 };
static const char *key_text(int action);
static const char *with_keys(const char *text);

int px_message(const char *v,size_t n) {
    if(n==0 || n>=sizeof(s.log[0])) return -1;
    memmove(s.log[1],s.log[0],sizeof(s.log)-sizeof(s.log[0]));
    if(!copy(s.log[0],sizeof(s.log[0]),v,n)) return -1;
    if(strchr(s.log[0],'{')) SDL_strlcpy(s.log[0],with_keys(s.log[0]),sizeof s.log[0]);
    fprintf(stderr,"Studio | %s\n",s.log[0]);
    s.last=SDL_GetTicks();
    s.notice=NORMAL_NOTICE;
    s.heard++;
    return 0;
}
// The action explains the step just installed. Keep the Console entry
// after another edit or Undo, and let any later message stand on its own.
void px_undo_tip(const char *v,size_t n) {
    if(!px_message(v,n)) s.notice=UNDO_TIP;
}
static void notice(const char *msg) { px_message(msg,strlen(msg)); }
static SDL_EnumerationResult SDLCALL collect(void *user,const char *dir,const char *name) {
    (void)user;
    char f[4096];
    SDL_PathInfo info;
    if (name[0]!='.' && strlen(name)<128 &&
        SDL_snprintf(f,sizeof(f),"%s%s/parallax.json",dir,name)<(int)sizeof(f)
        && SDL_GetPathInfo(f,&info) && info.type==SDL_PATHTYPE_FILE)
        SDL_strlcpy(s.projects[s.nprojects++],name,128);
    return s.nprojects==(int)SDL_arraysize(s.projects) ? SDL_ENUM_SUCCESS : SDL_ENUM_CONTINUE;
}
static void list_games(void);
static void forget_shots(void);
static void stop_painter(void);
static void shot_when_opened(void);
static void keep_shot(void);
static void shown_name(char *out,size_t cap,const char *folder);
static char game_names[128][128]; // as they are shown
static int shot_due; // frames until the picture for the Hub is taken, -1 for never

static bool welcome_on_start(void);
static void read_panels(void);
static void release_cursors(void);
static void task(int id);
static int focused_action;
static int focus_last; // where the keyboard was, to go on from there
static void focus_clear(void);
static void focus_models(void);
static void focus_step(bool back);
static bool focus_active(void);
static const char *focus_hint(void);
static int interface_percent(void);
static bool started;
static void window_title(void) {
    if(s.window) SDL_SetWindowTitle(s.window,s.welcome?"Parallax  /  Welcome":
        s.kind==1?"Parallax  /  Project Hub":"Parallax  /  Scene Workbench");
}

int px_studio(int kind,const char *title,size_t nt,const char *root,size_t nr,
              const char *a,size_t na,const char *b,size_t nb,int world,int interactive) {
    if(kind!=1 && kind!=2) return -1;
    if(!copy(s.name,sizeof(s.name),title,nt) || !copy(s.root,sizeof(s.root),root,nr)) return -1;
    if(kind==2 && *s.root && SDL_isalnum((unsigned char)*leaf(s.root))) shown_name(s.name,sizeof s.name,leaf(s.root));
    char path[4096];
    for(int k=0;k<2;k++) {
        if(!copy(path,sizeof(path),k?b:a,k?nb:na)) return -1;
        SDL_strlcpy(s.label[k],*path?leaf(path):k?"lookout.glb":"lighthouse.glb",sizeof(s.label[k]));
    }
    s.slots=SDL_max(s.slots,2);
    title_models();
    if(s.kind) return 0;
    s.proof=load_theme();
    s.kind=kind; s.grid=world==3; s.slots=2;
    const char *skip=SDL_getenv("PARALLAX_SKIP_WELCOME");
    const char *force=SDL_getenv("PARALLAX_SHOW_WELCOME");
    bool show=welcome_on_start();
    s.welcome=kind==1 && !started && !(skip && !strcmp(skip,"1")) &&
              ((interactive && show) || (force && !strcmp(force,"1")));
    started=true;
    const char *dir=SDL_getenv("PARALLAX_PROJECTS");
    const char *base=SDL_GetBasePath();
    if(dir && *dir) {
        if(SDL_strlcpy(s.directory,dir,sizeof s.directory)>=sizeof s.directory) return -1;
    } else {
        // SDL supplies the directory containing bin/parallax with its final
        // separator. Make the default sibling path canonical even before the
        // first project exists. The MCP server rejects ".." and symlinks.
        if(!base || SDL_strlcpy(s.directory,base,sizeof s.directory)>=sizeof s.directory) return -1;
        size_t n=strlen(s.directory);
        if(n<2) return -1;
        s.directory[n-1]=0;
        size_t prefix=(size_t)(leaf(s.directory)-s.directory);
        if(!prefix || prefix+sizeof "projects">sizeof s.directory) return -1;
        memcpy(s.directory+prefix,"projects",sizeof "projects");
    }
    if(kind==1) {
        list_games();
    } else shot_when_opened();
    if(kind==2) notice(*s.root?"Scene loaded  /  project ready":"Harbor sandbox  /  create a project in the Hub to save edits");
    return 0;
}
int px_site(const int *v,size_t n,const float *outline,size_t length) {
    if(!v || !outline) return -1;
    if(n==1 && length==1 && (*v==0 || *v==-1 || *v==-2)) {
        s.site_state=*v;
        return 0;
    }
    if(n!=10 || length!=384) return -1;
    for(size_t i=0;i<length;i++) if(!isfinite(outline[i])) return -1;
    memcpy(s.outline,outline,sizeof s.outline);
    memcpy(s.site,v,sizeof s.site);
    s.site_state=1;
    return 0;
}

void px_changed(int value) { s.external=value!=0; }
void px_draft_available(int value) { s.draft=value!=0; }
static bool draft_ready(void) {
    return s.kind==2 && *s.root && !s.mode && !s.review[0] && s.draft && !s.dirty && !s.external && !s.task;
}
void px_panel(int mode,int dirty,int undo,int redo,int revision,int slot) {
    if(s.dirty && !dirty && shot_due==0) shot_due=2; // just saved
    if(dirty) s.draft=false; // Never advertise this session's own working copy.
    if(!s.mode && mode==1) s.play_intro=s.heard;
    // A new step at the 64-entry limit keeps both history counts unchanged.
    if(s.notice==UNDO_TIP && (revision!=s.revision || !dirty)) s.notice=EXPIRED_TIP;
    s.revision=revision;
    s.mode=mode; s.dirty=dirty!=0; s.undo=undo; s.redo=redo;
    s.slot=(unsigned)slot<PROP_SLOTS?slot:0;
    if(s.none!=(slot<0)) s.tree_dirty=true;
    s.none=slot<0; // nothing is selected
}
int px_chosen(char *out,size_t n) {
    size_t len=strlen(s.path);
    if(!len || n<len) return -1;
    memcpy(out,s.path,len);
    return (int)len;
}
// What stands in the large world around the level, which the Outliner does not
// list: how many things, and the models of those that are loaded.
static struct { int count,n; char name[FIND_FAR_LAST-FIND_FAR+1][40]; } far_world;
int px_far(int count,const char *text,size_t n) {
    far_world.count=SDL_max(count,0); far_world.n=0;
    const char *end;
    while(n && far_world.n<(int)SDL_arraysize(far_world.name) && (end=memchr(text,'\n',n))) {
        size_t k=(size_t)(end-text);
        if(k && k<sizeof far_world.name[0]) { memcpy(far_world.name[far_world.n],text,k); far_world.name[far_world.n++][k]=0; }
        else return -1; // the numbers of the rows are the answers
        n-=k+1; text=end+1;
    }
    return 0;
}

// The thing of the large world that is selected, see studio_far.blood: its
// place, height, turn and lift in the order of the handles, then a new one or
// one that acts, how many are selected, its foot and the corners of its box,
// then those of the others.
enum { FAR_FRAMES=201 };
static struct { int id,slot,at[5],kind,many,frames; float spots[3+24*FAR_FRAMES]; char name[40]; } far_thing;
int px_far_pick(const int *v,size_t nv,const float *spots,size_t ns,const char *name,size_t n) {
    if(nv!=9 || ns<27 || (ns-3)%24 || ns>SDL_arraysize(far_thing.spots)) return -1;
    bool changed=far_thing.id!=v[0];
    far_thing.id=v[0]; far_thing.slot=v[1]; far_thing.kind=v[7]; far_thing.many=v[8];
    far_thing.frames=(int)(ns-3)/24;
    memcpy(far_thing.at,v+2,sizeof far_thing.at);
    memcpy(far_thing.spots,spots,ns*sizeof *spots);
    n=SDL_min(n,sizeof far_thing.name-1);
    if(n) memcpy(far_thing.name,name,n);
    far_thing.name[n]=0;
    if(changed) s.nhits=0;
    return 0;
}
static bool far_on(void) { return far_thing.id!=0 && s.kind==2 && !s.mode; }

// The brush of the page Plants, see studio_plants.blood. Blood asks each frame
// where it is, and answers with a line around it on the land.
static struct { int mode,ink,points; bool held,down; float press[2],line[3*64]; } brush;
static bool point_in_view(float *delta);
static int hovered(void);
void px_ring(const float *line,size_t n,int ink) {
    n=SDL_min(n,SDL_arraysize(brush.line));
    if(n) memcpy(brush.line,line,n*sizeof *line);
    brush.points=(int)n/3; brush.ink=ink;
}

// The files of one drop, one path to a line. studio_drop.blood decides what
// becomes of them, by what lies below the pointer.
static struct { char paths[32768]; size_t n; int count; bool open,full; } dropped;
int px_dropped(char *out,size_t n) {
    size_t len=dropped.n;
    if(!len || n<len) return -1;
    memcpy(out,dropped.paths,len);
    dropped.n=0;
    return (int)len;
}
bool studio_active(void) { return s.kind!=0; }
// A running game uses the full scene. Stop restores the editor without
// rewriting its folded state, preferred sizes or F11 setting.
static bool playtest_view(void) { return s.kind==2 && s.mode && play_active() && !s.review[0]; }
bool studio_covers_game(void) {
    return s.kind==2 && (s.review[0] || s.pending || s.guide || s.settings || s.task);
}
bool studio_needs_world(void) { return s.kind!=1 || (!s.welcome && s.samples); }
static void sheet_clear(void);
bool studio_nothing(void) { return s.kind==2 && !s.mode && s.none; }
bool studio_proof(void) { return s.kind==2 && !s.mode && s.proof; }
static void end_build(void) { px_project_unlock(build_lock); build_lock=-1; }
static void team_close(void);
static void close_brand(void);
static void direct_close(void);
static void close_art(void);
static void blood(float x,float y,float w);
void studio_close(void) {
    release_cursors();
    focus_clear();
    focus_last=0;
    close_art();
    stop_painter();
    forget_shots();
    direct_close();
    close_brand();
    team_close();
    end_build();
    if(s.task) SDL_DestroyProcess(s.task);
    memset(&s,0,sizeof(s));
    sheet_clear();
}

// Also exercised by the SDL fixture on emulated display sizes.
float studio_size(int w,int h,int tall,float display,int percent) {
    return px_dock_size(w,h,tall,display,percent,0);
}
static float interface_size(int w,int h) {
    SDL_Window *window=s.window?s.window:SDL_GL_GetCurrentWindow();
    float display=window?SDL_GetWindowDisplayScale(window):1;
    const SDL_DisplayMode *mode=window?SDL_GetCurrentDisplayMode(SDL_GetDisplayForWindow(window)):NULL;
    int tall=mode?(int)(SDL_min(mode->w,mode->h)*mode->pixel_density):0;
    return px_dock_size(w,h,SDL_max(tall,SDL_min(w,h)),display,interface_percent(),s.kind==1);
}

void studio_view(int w,int h,int *x,int *y,int *width,int *height) {
    if(!s.kind) { *x=*y=0; *width=w; *height=h; return; }
    float size=interface_size(w,h);
    if(s.scale>0 && s.scale!=size) { s.mx*=s.scale/size; s.my*=s.scale/size; s.nhits=0; }
    s.scale=size;
    s.w=w/s.scale; s.h=h/s.scale;
    if(!s.docks_loaded) { read_panels(); s.docks_loaded=true; }
    px_dock_layout(&s.docks,s.w,s.h,s.kind==1,s.maximized || playtest_view());
    s.vx=*x=(int)roundf(s.docks.x*s.scale);
    s.vy=*y=(int)roundf(s.docks.y*s.scale);
    s.vw=*width=(int)roundf(s.docks.w*s.scale);
    s.vh=*height=(int)roundf(s.docks.h*s.scale);
}

static bool inside(float x,float y,float w,float h) {
    return s.mx>=x && s.mx<x+w && s.my>=y && s.my<y+h;
}
static void hit(float x,float y,float w,float h,int action) {
    if(action && s.nhits<(int)SDL_arraysize(s.hits)) s.hits[s.nhits++]=(Hit){x,y,w,h,action};
}
static int hovered(void) {
    for(int i=s.nhits-1;i>=0;i--) {
        Hit r=s.hits[i];
        if(inside(r.x,r.y,r.w,r.h)) return r.action;
    }
    return 0;
}
static float footer_credit(float right,float y,float size) {
    float width=px_credit_width(size),x=right-width;
    hit(x-5,y-5,width+10,size+12,CREDIT);
    ui_label(UI_SANS,x,y+size,size,palette_ui->muted,"Built by ");
    ui_label(UI_BOLD,x+ui_measure(UI_SANS,size,"Built by "),y+size,size,
         inside(x-5,y-5,width+10,size+12)?palette_ui->text:palette_ui->accent,"ApexForge");
    return x;
}
static void label(float x,float y,float size,unsigned color,const char *t) {
    ui_label(UI_SANS,x,y+size,size,color,t);
}
static void bold(float x,float y,float size,unsigned color,const char *t) {
    ui_label(UI_BOLD,x,y+size,size,color,t);
}
static void mono(float x,float y,float size,unsigned color,const char *t) {
    ui_label(UI_MONO,x,y+size,size,color,t);
}
// Overlay the exact same world axes as the transform handles. Skip segments
// crossing the near plane or panels. The approach uses a dashed contour.
static void site_outline(const float *eye) {
    float sy=sinf(eye[3]),cy=cosf(eye[3]),sp=sinf(eye[4]),cp=cosf(eye[4]);
    for(int area=0;area<2;area++) {
        int *v=s.site+5*area;
        unsigned color=v[2] || v[3] || v[4]?palette_ui->warning:palette_ui->accent;
        float u=0,w=0;
        bool previous=false;
        for(int i=0;i<=64;i++) {
            const float *p=s.outline+3*(64*area+i%64);
            float x=p[0]-eye[0],y=p[1]-eye[1],z=p[2]-eye[2];
            float fx=x*sy-z*cy,depth=fx*cp+y*sp;
            if(depth<1) { previous=false; continue; }
            float unit=s.vh/(1.18f*depth*s.scale);
            float a=(s.vx+s.vw*.5f)/s.scale+(cy*x+sy*z)*unit;
            float b=(s.vy+s.vh*.5f)/s.scale-(cp*y-sp*fx)*unit;
            bool visible=a*s.scale>s.vx+3 && a*s.scale<s.vx+s.vw-3 &&
                         b*s.scale>s.vy+3 && b*s.scale<s.vy+s.vh-3;
            if(visible && previous && (!area || i%4!=0)) {
                ui_line(u,w,a,b,4,0x02111fbd);
                ui_line(u,w,a,b,2,color);
            }
            previous=visible;
            u=a; w=b;
        }
    }
}

static void site_card(float x,float y) {
    char line[128];
    ui_rect(x,y,476,s.site_state<0?42:94,7,s.proof?0xfffbf5fb:0x09131ff5);
    if(s.site_state<0) {
        mono(x+15,y+12,13,palette_ui->warning,s.site_state==-2?"This level cannot start yet. Play says why.":"Site unavailable. Check island and model bounds.");
        return;
    }
    mono(x+15,y+11,12,palette_ui->accent,"SITE CHECK");
    mono(x+128,y+11,12,palette_ui->muted,"MIN Y");
    mono(x+211,y+11,12,palette_ui->muted,"GRADE");
    mono(x+291,y+11,12,palette_ui->muted,"8 x 2 m APPROACH  /  +Z");
    ui_rect(x+15,y+32,446,1,0,palette_ui->line);
    for(int i=0;i<2;i++) {
        float row=y+39+24*i;
        int *v=s.site+5*i;
        bool clear=!v[2] && !v[3] && !v[4];
        mono(x+15,row,13,palette_ui->text,i?"Approach":"Footprint");
        SDL_snprintf(line,sizeof line,"%.1f m",v[0]/10.);
        mono(x+128,row,13,palette_ui->text,line);
        SDL_snprintf(line,sizeof line,"%.1f%%",v[1]/10.);
        mono(x+211,row,13,palette_ui->text,line);
        if(v[4]) SDL_snprintf(line,sizeof line,"%s%s#%d",v[2]&1?"Wet ":"",v[3]?"Steep ":v[2]?"":"Blocked ",v[4]);
        else SDL_snprintf(line,sizeof line,"%s",clear?"Clear":v[2]&2?"Outside the play area":v[2]?(v[3]?"Wet and steep":"Wet"):"Steep");
        mono(x+291,row,13,clear?palette_ui->accent:palette_ui->warning,line);
    }
}


static void clipped(float x,float y,float w,float size,unsigned color,const char *t) {
    char buf[256];
    size_t n=0;
    while(*t && n<sizeof(buf)-1) {
        unsigned char c=(unsigned char)*t++;
        if((c&192)!=128) buf[n++]=(c<32 || c>=127)?'?':(char)c;
    }
    buf[n]=0;
    if(ui_width(size,buf)>w) {
        while(n && ui_width(size,buf)>w-18) buf[--n]=0;
        SDL_strlcat(buf,"...",sizeof(buf));
    }
    label(x,y,size,color,buf);
}
// Studio-only controls. The shape never changes the hit rectangle or the
// activation event. Holding a key has an immediate visual response.
static GLuint horizon_art[3];
static bool horizon_tried[3];
static GLuint load_picture(const char *name,int width,int height);
static bool horizon_down(bool over) {
    return over && !s.focus_lost && (SDL_GetMouseState(NULL,NULL)&SDL_BUTTON_LMASK);
}
static void horizon_panel(float x,float y,float w,float h,float radius) {
    if(w<=0 || h<=0) return;
    ui_rect(x-3,y+2,w+6,h+6,radius+3,0x03041024);
    ui_rect(x-1,y+2,w+2,h+1,radius+1,0x00000050);
    ui_rect(x,y,w,h,radius,palette_ui->panel);
    ui_outline(x,y,w,h,radius,1,palette_ui==&ivory?0x24263345:0xe6eaff30);
    if(w>2*radius+4) ui_line(x+radius,y+.7f,x+w-radius,y+.7f,1,0xffffff21);
}
static void horizon_well(float x,float y,float w,float h,bool active) {
    float r=SDL_min(h*.44f,11.f);
    ui_rect(x,y+1,w,h,r,0xffffff2a);
    ui_rect(x,y,w,h,r,0x101015ff);
    ui_outline(x,y,w,h,r,1,active?0x8f929dff:0x07080aff);
    if(w>22) {
        ui_line(x+r,y+1,x+w-r,y+1,1.5f,0x00000093);
        ui_line(x+w*.31f,y+h-.5f,x+w*.69f,y+h-.5f,active?2:1,active?0xff5544ff:0xff392b64);
    }
}
static void horizon_key(float x,float y,float w,float h,bool over,bool down,bool active) {
    bool proof=palette_ui==&ivory;
    float r=SDL_min(11.f,SDL_min(w,h)*.38f);
    unsigned idle=proof?0xe3e3e6ff:0x1d1d21ff;
    unsigned lit=proof?0xfdfdfcff:0x35353bff;
    ui_rect(x,y+1,w,h,r,proof?0x0c0c0d25:0x0303059d);
    ui_rect(x,y,w,h,r,down?(proof?0xd0d0d5ff:0x0f1013ff):over||active?lit:idle);
    ui_outline(x,y,w,h,r,1,over||active?(proof?0x66687391:0xd5daed85):proof?0x1c1e2928:0xe9efff1b);
    if(w>2*r+1) ui_line(x+r,y+1,x+w-r,y+1,1,down?0x00000038:proof?0xffffffc0:over?0xffffff5a:0xffffff14);
    if(active) {
        ui_line(x+w*.21f,y+h-1,x+w*.79f,y+h-1,3,0xff392b50);
        ui_line(x+w*.31f,y+h-1,x+w*.69f,y+h-1,1.5f,0xff493aff);
    }
}
static void horizon_primary(float x,float y,float w,float h,bool over,bool down) {
    static const char *names[]={"studio-horizon-idle.png","studio-horizon-hover.png","studio-horizon-pressed.png"};
    int i=down?2:over?1:0;
    if(!horizon_tried[i]) {
        horizon_art[i]=load_picture(names[i],224,68);
        horizon_tried[i]=true;
    }
    float lift=down?1:0;
    ui_rect(x,y+2,w,h,h*.5f,0x00000061);
    if(horizon_art[i]) ui_capsule(horizon_art[i],x,y+lift,w,h);
    else {
        ui_rect(x,y+lift,w,h,h*.5f,over?0x33343bff:0x18181cff);
        ui_outline(x,y+lift,w,h,h*.5f,1,0xa3a4abff);
        ui_line(x+w*.4f,y+h-1+lift,x+w*.7f,y+h-1+lift,2,0xff392bff);
    }
}
static void horizon_play(float x,bool playing,bool paused) {
    bool over=!playing && inside(x,11,112,34),down=horizon_down(over);
    if(playing) {
        ui_rect(x,11,112,34,17,0x2a2a2eb8);
        ui_outline(x,11,112,34,17,1,0x898b9431);
    } else horizon_primary(x,11,112,34,over,down);
    const char *title=paused?"Resume":"Play";
    float left=x+(112-26-ui_measure(UI_BOLD,15,title))*.5f;
    float center=28+(down?1:0);
    ui_triangle(left+3,center-7,left+3,center+7,left+16,center,playing?0x98999ab8:0xff503fff);
    bold(left+26,center-9,15,playing?0xb4b5bcb8:0xffffffff,title);
    if(!playing) hit(x,11,112,34,PLAY);
}
static void button(float x,float y,float w,float h,const char *title,int cmd,bool accent) {
    bool over=cmd && inside(x,y,w,h);
    bool down=horizon_down(over);
    if(accent && cmd) horizon_primary(x,y,w,h,over,down);
    else horizon_key(x,y,w,h,over,down,false);
    float sz=13;
    float tw=ui_measure(UI_BOLD,sz,title);
    if(tw>w-4) { s.tight++; SDL_strlcpy(s.tight_text,title,sizeof s.tight_text); } // a test looks for words that leave their button
    unsigned color=!cmd?palette_ui->disabled:accent?0xffffffff:cmd==DISCARD?palette_ui->coral:palette_ui->text;
    bold(x+(w-tw)*.5f,y+(h-sz)*.5f-1+(down?1:0),sz,color,title);
    hit(x,y,w,h,cmd);
}
// A disabled control has no hit region. Record just its reason for a tooltip.
static void edit_button(float x,float y,float w,float h,const char *title,int action,bool enabled) {
    if(!enabled && inside(x,y,w,h)) s.disabled=action;
    button(x,y,w,h,title,enabled?action:0,false);
}
static void lockup(float x,float y,float width);
static void cube(float x,float y,float r,unsigned c);
// The model itself, or the plain icon until its picture exists.
static void picture(int slot,float x,float y,float w,float h,unsigned c) {
    unsigned t=prop_picture(slot);
    float wide=fminf(w,h*4/3);
    if(t) ui_picture(t,x+(w-wide)*.5f,y+(h-wide*.75f)*.5f,wide,wide*.75f);
    else { float r=fminf(26.f,h*.8f); cube(x+(w-r)*.5f,y+(h-r)*.5f,r,c); }
}
static void cube(float x,float y,float r,unsigned c) {
    float h=r*.5f;
    ui_line(x,y+r*.25f,x+h,y,1.4f,c);
    ui_line(x+h,y,x+r,y+r*.25f,1.4f,c);
    ui_line(x,y+r*.25f,x+h,y+h,1.4f,c);
    ui_line(x+h,y+h,x+r,y+r*.25f,1.4f,c);
    for(int i=0;i<3;i++) {
        float yy=i==1?y+h:y+r*.25f;
        ui_line(x+i*h,yy,x+i*h,yy+h,1.4f,c);
    }
    ui_line(x,y+r*.75f,x+h,y+r,1.4f,c);
    ui_line(x+h,y+r,x+r,y+r*.75f,1.4f,c);
}
static void panel_tag(float x,float y,const char *name) {
    unsigned c=palette_ui->accent;
    if(name[0]=='O') {
        for(int i=0;i<3;i++) {
            ui_rect(x,y+4+i*6,3,3,1,c);
            ui_rect(x+5,y+4+i*6,11-i*2,3,1,c);
        }
    } else if(name[0]=='V') {
        ui_outline(x,y+4,18,15,2,1.5f,c);
        ui_line(x+2,y+14,x+7,y+10,1.6f,c);
        ui_line(x+7,y+10,x+12,y+15,1.6f,c);
        ui_rect(x+12,y+7,3,3,1,c);
    } else {
        for(int i=0;i<3;i++) {
            ui_rect(x,y+5+i*6,16,1,0,c);
            ui_rect(x+(i==1?10:4),y+3+i*6,4,5,1,c);
        }
    }
    ui_label(UI_MONO_BOLD,x+25,y+16,13,palette_ui->text,name);
}
static void topbar(void) {
    palette_ui=&charcoal;
    ui_rect(0,0,s.w,56,0,palette_ui->canvas);
    ui_rect(0,55,s.w,1,0,palette_ui->line);
    lockup(14,7,148);
    mono(44,32,10,palette_ui->muted,"BUILT WITH");
    blood(109,30,52);
    ui_rect(176,17,1,22,0,palette_ui->line);
}
static void fill_outside(void) {
    float x=s.vx/s.scale,y=s.vy/s.scale,w=s.vw/s.scale,h=s.vh/s.scale;
    ui_rect(0,0,s.w,y+.15f,0,palette_ui->canvas);
    ui_rect(0,y+h-.15f,s.w,s.h-y-h+1,0,palette_ui->canvas);
    ui_rect(0,y,x+.15f,h,0,palette_ui->canvas);
    ui_rect(x+w-.15f,y,s.w-x-w+1,h,0,palette_ui->canvas);
}
static void property_row(float x,float y,const char *name,const char *buf,int less,int more,int exact) {
    float end=x+s.docks.panel[1]-33;
    int axis=less==128?0:less=='3'?1:less==130?2:less=='1'?3:-1;
    if(axis>=0) {
        unsigned stripes[]={palette_ui->coral,s.proof?0x137751ff:0x8fe6bcff,palette_ui->blue,palette_ui->warning};
        ui_rect(x,y+6,3,17,1,stripes[axis]);
    }
    label(x+(axis<0?0:10),y+5,14,palette_ui->muted,name);
    button(end-150,y,30,29,"−",s.mode?0:less,false);
    bool writable=exact && !s.mode;
    horizon_well(end-116,y,82,29,writable && inside(end-116,y,82,29));
    if(writable) hit(end-116,y,82,29,exact);
    mono(end-75-ui_measure(UI_MONO,14,buf)/2,y+5,14,s.mode?0xb4bcc6ff:0xf5f5f3ff,buf);
    button(end-30,y,30,29,"+",s.mode?0:more,false);
}
static void property(float x,float y,const char *name,int value,const char *unit,int less,int more) {
    int axis=less==128?0:less=='3'?1:less==130?2:less=='1'?3:-1;
    char buf[32];
    if(less>=240) value<0?(void)SDL_strlcpy(buf,"As made",sizeof buf):(void)SDL_snprintf(buf,sizeof buf,"%d %%",value);
    else if(less=='[') SDL_snprintf(buf,sizeof buf,value?"%+d":"%d",value);
    else SDL_snprintf(buf,sizeof(buf),"%d%s",value,unit);
    property_row(x,y,name,buf,less,more,axis<0?0:EXACT_X+axis);
}

// A thing of the large world. Its places are in centimetres and its turn in
// tenths of a degree, because it does not stand on whole metres.
static void far_words(char *out,size_t n,int axis,int value) {
    if(axis==3) SDL_snprintf(out,n,"%d.%d\xc2\xb0",value/10,abs(value%10));
    else SDL_snprintf(out,n,"%.2f m",value*.01);
}
static void far_panel(float x,float y) {
    static const struct { const char *name; int axis,less,more,exact; } rows[]={
        {"Position X",0,128,129,EXACT_X},{"Position Z",2,130,131,EXACT_Z},{"Height",1,'3','4',EXACT_H},
        {"Rotation",3,'1','2',EXACT_YAW},{"Above ground",4,LIFT_DOWN,LIFT_UP,EXACT_LIFT}};
    char buf[32];
    for(int i=0;i<5;i++) {
        far_words(buf,sizeof buf,rows[i].axis,far_thing.at[rows[i].axis]);
        property_row(x,y+37*i,rows[i].name,buf,rows[i].less,rows[i].more,rows[i].exact);
    }
}
static bool in_view(float x,float y,float edge) {
    return x>s.vx/s.scale+edge && y>s.vy/s.scale+edge && x<(s.vx+s.vw)/s.scale-edge && y<(s.vy+s.vh)/s.scale-edge;
}
// Its box, so that it can be told from its neighbours.
static void far_box(const float *eye,const float *spots,bool main) {
    float sy=sinf(eye[3]),cy=cosf(eye[3]),sp=sinf(eye[4]),cp=cosf(eye[4]),at[8][2];
    float w=s.vw/s.scale,h=s.vh/s.scale,ox=s.vx/s.scale,oy=s.vy/s.scale;
    for(int i=0;i<8;i++) {
        const float *p=spots+3*i;
        float x=p[0]-eye[0],y=p[1]-eye[1],z=p[2]-eye[2],fx=x*sy-z*cy,depth=fx*cp+y*sp;
        if(depth<.3f) return;
        float unit=s.vh/(1.18f*depth*s.scale);
        at[i][0]=ox+w*.5f+(cy*x+sy*z)*unit;
        at[i][1]=oy+h*.5f-(cp*y-sp*fx)*unit;
    }
    for(int i=0;i<8;i++) for(int k=1;k<8;k*=2) {
        float *a=at[i],*b=at[i|k];
        if(i&k || !in_view(a[0],a[1],2) || !in_view(b[0],b[1],2)) continue;
        if(main) ui_line(a[0],a[1],b[0],b[1],3.4f,0x10182488);
        ui_line(a[0],a[1],b[0],b[1],main?1.5f:1.1f,main?palette_ui->accent:(palette_ui->accent&~0xffu)|0xb0);
    }
}
static void far_frame(const float *eye) {
    for(int i=far_thing.frames;i-->0;) far_box(eye,far_thing.spots+3+24*i,i==0);
}
static void brush_ring(const float *eye) {
    float sy=sinf(eye[3]),cy=cosf(eye[3]),sp=sinf(eye[4]),cp=cosf(eye[4]),at[64][2];
    float w=s.vw/s.scale,h=s.vh/s.scale,ox=s.vx/s.scale,oy=s.vy/s.scale;
    bool there[64];
    for(int i=0;i<brush.points;i++) {
        const float *p=brush.line+3*i;
        float x=p[0]-eye[0],y=p[1]-eye[1],z=p[2]-eye[2],fx=x*sy-z*cy,depth=fx*cp+y*sp;
        there[i]=depth>.3f;
        if(!there[i]) continue;
        float unit=s.vh/(1.18f*depth*s.scale);
        at[i][0]=ox+w*.5f+(cy*x+sy*z)*unit;
        at[i][1]=oy+h*.5f-(cp*y-sp*fx)*unit;
        there[i]=in_view(at[i][0],at[i][1],2);
    }
    unsigned ink=brush.ink==1?palette_ui->coral:brush.ink==2?palette_ui->muted:s.proof?0x137751ff:0x8fe6bcff;
    for(int pass=0;pass<2;pass++) for(int i=0;i<brush.points;i++) {
        int k=(i+1)%brush.points;
        if(there[i] && there[k]) ui_line(at[i][0],at[i][1],at[k][0],at[k][1],pass?brush.held?2.6f:1.8f:4.6f,pass?ink:0x10182488);
    }
}

// Project the selected pivot and world axes with the same camera as prop.vert.
// Freeze the projected direction and metres per pixel when grabbing a handle.
// One set of handles for every kind of world. They count centimetres, and
// tenths of a degree for turning; a scene rounds that to its whole metres and
// degrees. Several objects turn by quarters, see transform_nodes.
static int handle_step(int axis,bool big) {
    if(far_on()) return axis==3?(big?450:10):big?100:5;
    if(axis==3) return s.nactive>1?900:big?450:50;
    return big?500:100;
}
// The direction from the middle of the ring to a point of the screen, in
// degrees: 0 along +Z, 90 along +X, like the rotation of an object.
static float ring_angle(const float *r,float x,float y) {
    float u=x-r[0],v=y-r[1],d=r[2]*r[5]-r[3]*r[4];
    if(fabsf(d)<1e-4f) return 0;
    return atan2f((u*r[5]-v*r[3])/d,(v*r[2]-u*r[4])/d)*57.29578f;
}
static void ring_point(const float *r,float degrees,float radius,float *x,float *y) {
    float a=degrees*.0174532925f,sx=sinf(a)*radius,cz=cosf(a)*radius;
    *x=r[0]+r[2]*sx+r[3]*cz;
    *y=r[1]+r[4]*sx+r[5]*cz;
}
// The ring turns the object. A small arrow on it shows where the object faces.
// Its knob stays on the corner of the ground axes that is clear of the others.
static void turn_ring(const float (*tips)[2],int yaw) {
    enum { RADIUS=92 };
    const unsigned ink=palette_ui->warning;
    float x,y,u,v;
    bool turning=s.handle==4,over=false;
    float at=s.turned;
    if(!turning) {
        float most=-1;
        for(int k=0;k<4;k++) {
            ring_point(s.ring,45+90.f*k,RADIUS,&x,&y);
            float near=1e9f;
            for(int i=0;i<3;i++) near=fminf(near,hypotf(x-tips[i][0],y-tips[i][1]));
            if(near>most) { most=near; at=45+90.f*k; }
        }
        s.angle=at;
    } else at=s.angle+s.turned;
    ring_point(s.ring,at,RADIUS,&x,&y);
    if(!in_view(x,y,16)) return;
    over=turning || inside(x-12,y-12,24,24);
    ring_point(s.ring,0,RADIUS,&u,&v);
    for(int i=1;i<=60;i++) {
        float n,m;
        ring_point(s.ring,i*6.f,RADIUS,&n,&m);
        if(in_view(u,v,3) && in_view(n,m,3)) {
            ui_line(u,v,n,m,3.4f,0x10182488);
            ui_line(u,v,n,m,over?2.2f:1.4f,over?ink:(ink&~0xffu)|0xb0);
        }
        u=n; v=m;
    }
    float a,b,c,d,e,f;
    ring_point(s.ring,yaw,RADIUS+15,&a,&b);
    ring_point(s.ring,yaw-6.f,RADIUS-1,&c,&d);
    ring_point(s.ring,yaw+6.f,RADIUS-1,&e,&f);
    if(in_view(a,b,4) && in_view(c,d,4) && in_view(e,f,4)) ui_triangle(a,b,c,d,e,f,ink);
    ui_rect(x-11,y-11,22,22,11,ink);
    ui_outline(x-5,y-5,10,10,5,2,palette_ui->canvas);
    hit(x-12,y-12,24,24,HANDLE_TURN);
}
// `at` is the foot of the object, and `tall` its height in metres.
static void handles(const float *at,float tall,const int *place,const float *eye) {
    float sy=sinf(eye[3]),cy=cosf(eye[3]),sp=sinf(eye[4]),cp=cosf(eye[4]);
    float x=at[0]-eye[0],y=at[1]+tall*.48f-eye[1],z=at[2]-eye[2];
    float fx=x*sy-z*cy,depth=fx*cp+y*sp;
    if(depth<1) return;
    float unit=s.vh/(1.18f*depth*s.scale);
    float px=(s.vx+s.vw*.5f)/s.scale+(cy*x+sy*z)*unit;
    float py=(s.vy+s.vh*.5f)/s.scale-(cp*y-sp*fx)*unit;
    if(px<s.vx/s.scale+74 || py<s.vy/s.scale+74 ||
       px>(s.vx+s.vw)/s.scale-74 || py>(s.vy+s.vh)/s.scale-74) return;
    float xx[]={cy,0,sy},yy[]={sp*sy,-cp,-sp*cy};
    // Near the horizon, nearly parallel X/Z projections would hide one
    // handle. Spread their labels without rotating the movement axes.
    if(fabsf(sp)<.34f) {
        float dy=(sp<=0?-.34f:.34f);
        yy[0]=dy*sy; yy[2]=-dy*cy;
    }
    const unsigned col[]={palette_ui->coral,s.proof?0x137751ff:0x8fe6bcff,palette_ui->blue};
    const char *t[]={"X","H","Z"};
    float tips[3][2]={{px,py},{px,py},{px,py}};
    const float ring[]={px,py,xx[0],xx[2],yy[0],yy[2]};
    memcpy(s.ring,ring,sizeof ring);

    for(int i=0;i<3;i++) {
        if(i==1 && s.nactive>1) continue;
        float k=57.f/fmaxf(.46f,hypotf(xx[i],yy[i]));
        float u=px+xx[i]*k,v=py+yy[i]*k;
        // Keep the vertical handle reachable when looking down an axis.
        if(i!=1 && v<py-32 && fabsf(u-px)<26) u=px+copysignf(26,xx[i]);
        ui_line(px,py,u,v,4,0x101824aa);
        ui_line(px,py,u,v,2,col[i]);
        ui_rect(u-11,v-11,22,22,i==1?4:11,col[i]); // square, because it changes the size
        bold(u-5,v-8,13,palette_ui->canvas,t[i]);
        tips[i][0]=u; tips[i][1]=v;
        float length=fmaxf(1.f,hypotf(u-px,v-py));
        float speed=1.f/fmaxf(5.f,unit*hypotf(xx[i],yy[i])*(i==1?.48f:1.f));
        s.axis_x[i]=(u-px)*speed/length; s.axis_y[i]=(v-py)*speed/length;
        hit(u-12,v-12,24,24,HANDLE_X+i);
    }
    turn_ring(tips,far_on()?place[3]/10:place[3]);
    ui_rect(px-4,py-4,8,8,4,palette_ui->text);
    if(!s.handle) return;
    // What the object has now, below the ring, where the eyes are.
    char now[40];
    if(far_on()) {
        if(s.handle==4 || s.handle==2) far_words(now,sizeof now,s.handle-1,far_thing.at[s.handle-1]);
        else SDL_snprintf(now,sizeof now,"%+.2f m",s.offset*.01);
    } else if(s.handle==4) SDL_snprintf(now,sizeof now,s.nactive>1?"%+d\xc2\xb0":"%d\xc2\xb0",s.nactive>1?s.offset/10:place[3]);
    else if(s.handle==2) SDL_snprintf(now,sizeof now,"%d m tall",place[1]);
    else SDL_snprintf(now,sizeof now,"%+d m",s.offset/100);
    float w=ui_measure(UI_MONO,14,now)+20,below=py+92*hypotf(yy[0],yy[2])+18;
    if(!in_view(px,below+27,8)) below=py-120;
    ui_rect(px-w/2,below,w,27,5,s.proof?0xfffbf5fa:0x071520ed);
    mono(px-w/2+10,below+5,14,palette_ui->text,now);
}
static void tour_mark(int action,float x,float y,float w,float h);
#include "studio_sheet.h"
#include "studio_levels.h"
#include "team.h"
#include "studio_search.h"
#include "studio_nodes.h"
#include "welcome.h"
#include "studio_settings.h"
#include "studio_keys.h"
#include "studio_menu.h"
#include "studio_games.h"
#include "studio_tour.h"
#include "studio_home.h"
#include "studio_direct.h"
#include "studio_panels.h"
#include "studio_number.h"
#include "studio_focus.h"
#include "studio_browser.h"

// Keep the focus inside questions about unsaved work. Only a deliberate
// change of focus can select Discard. Import and update have separate guards.
static int dialog_action(void) {
    if(s.pending==ASK) return ANSWER+s.choice;
    if(s.pending!=HOME && s.pending!=QUIT && s.pending!=RELOAD) return 0;
    if(!s.choice) return CANCEL;
    return s.pending==RELOAD && s.choice==1?COMBINE:DISCARD;
}
static void dialog_default(void) {
    s.choice=s.pending==ASK?ask.main:s.pending==RELOAD?1:0;
}
static int dialog_key(const SDL_KeyboardEvent *e) {
    SDL_Keycode key=e->key;
    if(key==SDLK_ESCAPE) return CANCEL;
    if(e->repeat || (e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI|SDL_KMOD_ALT))) return 0;
    if(key==SDLK_RETURN || key==SDLK_KP_ENTER || key==SDLK_SPACE) return dialog_action();
    int n=s.pending==ASK?ask.n:s.pending==RELOAD?3:2;
    if(key==SDLK_TAB || key==SDLK_LEFT || key==SDLK_RIGHT) {
        bool back=key==SDLK_LEFT || (key==SDLK_TAB && (e->mod&SDL_KMOD_SHIFT));
        s.choice=(s.choice+(back?n-1:1))%n;
    }
    return 0;
}
static void dialog_ring(void) {
    int a=dialog_action();
    if(!a || s.focus_lost) return;
    for(int i=0;i<s.nhits;i++) if(s.hits[i].action==a) {
        Hit r=s.hits[i];
        key_ring(r.x,r.y,r.w,r.h,11);
        return;
    }
}
static bool recent_notice(void) {
    return s.notice!=EXPIRED_TIP && !s.review[0] && *s.log[0] &&
        ((s.task && export_task(s.task_id)) || SDL_GetTicks()-s.last<4500);
}

static void workspace(const int *c,const int *stats,const float *eye) {
    menu_camera(eye);
    char buf[160];
    int n=c[7],selected=c[6],place[4]={c[30],c[8],c[32],c[9]};
    memcpy(s.place,place,sizeof place);
    keep_nodes(n);
    if(!s.mode) { edited.n=n; edited.selected=selected; memcpy(edited.values,place,sizeof place); }
    // A running game draws its own objects. The panels stay with the scene.
    else if(play_active()) { n=edited.n; selected=edited.selected; memcpy(place,edited.values,sizeof place); }
    bool changed=selected!=s.selected || n!=s.count;
    bool count_changed=n!=s.count;
    s.selected=selected; s.count=n; s.wire=(c[1]&16)!=0;
    update_tree(changed,count_changed);
    bool multi=s.nactive>1;
    s.slot=n?node_slot((size_t)selected):0;
    int held=s.none?0:n; // panels about the selection stay empty without one
    bool edit=!s.mode, saved=*s.root!=0;
    float left=s.docks.panel[0],right=s.w-s.docks.panel[1],bottom=s.h-s.docks.panel[2]-30;
    memcpy(s.values,place,sizeof place);
    topbar();
    button(190,11,64,34,"Hub",HOME,false);
    float x=s.w/2-66;
    float title=SDL_min(ui_width(16,s.name)+40,x-312);
    menu_button(262,11,title,34,s.name,MENU_PROJECT,edit);
    if(s.dirty) mono(268+title,19,13,palette_ui->warning,"●");
    // Play is the one loud button. The small ones speak through tooltips.
    tour_mark(PLAY,x,10,192,36);
    if(s.review[0]) button(x,11,190,34,"Stop review",STOP,true);
    else {
        horizon_play(x,s.mode==1,s.mode==2);
        icon_button(ICON_PAUSE,x+118,11,34,PAUSE,s.mode==1);
        icon_button(ICON_STOP,x+156,11,34,STOP,s.mode!=0);
    }
    bool can_start=s.grid && saved && edit && !sheet.on;
    bool web=s.grid && saved,can_build=edit && saved && !s.external && !s.task;
    icon_button(ICON_UNDO,s.w-356,11,34,'z',edit && s.undo);
    icon_button(ICON_REDO,s.w-320,11,34,142,edit && s.redo);
    edit_button(s.w-276,11,66,34,"Save",SAVE,edit && saved && !s.external);
    menu_button(s.w-202,11,94,34,"Export",MENU_EXPORT,edit && saved);
    tour_mark(BUILD,s.w-202,11,94,34);
    icon_button(ICON_HELP,s.w-92,11,34,KEYS,edit);
    icon_button(ICON_GEAR,s.w-54,11,34,SETTINGS,true);
    bool testing=playtest_view();
    if(testing) {
        horizon_well(x+203,14,103,28,false);
        ui_rect(x+215,25,6,6,3,s.mode==1?0xff503fff:palette_ui->warning);
        mono(x+230,20,12,palette_ui->text,s.mode==1?"PLAYING":"PAUSED");
    } else if(s.maximized) button(x-134,11,118,34,with_keys("Show panels"),MAXIMIZE,false);
    palette_ui=body_palette();
    float vx=s.vx/s.scale,vy=s.vy/s.scale;
    if(edit && held && s.site_state>0 && !s.handle) site_outline(eye);
    if(edit && held && !held_fast()) handles((const float[]){(float)c[30],(float)c[31],(float)c[32]},(float)c[8],place,eye);
    bool far=edit && far_on();
    if(edit && brush.mode && brush.points) brush_ring(eye);
    if(far) { far_frame(eye); handles(far_thing.spots,far_thing.at[1]*.01f,far_thing.at,eye); }
    if(s.box==2) {
        float bx=fminf(s.press_x,s.mx),by=fminf(s.press_y,s.my),bw=fabsf(s.mx-s.press_x),bh=fabsf(s.my-s.press_y);
        bx=fmaxf(bx,vx); by=fmaxf(by,vy);
        bw=fminf(fmaxf(s.press_x,s.mx),vx+s.vw/s.scale)-bx; bh=fminf(fmaxf(s.press_y,s.my),vy+s.vh/s.scale)-by;
        ui_rect(bx,by,bw,bh,2,(palette_ui->accent&~0xffu)|0x28);
        ui_outline(bx,by,bw,bh,2,1.5f,palette_ui->accent);
    }
    const DockBox tree=s.docks.tree,inspector=s.docks.inspector,shelf=s.docks.shelf,bar=s.docks.bar;
    float scene_x=s.maximized?vx+14:bar.x,scene_y=s.maximized?vy+13:bar.y+bar.h+12;
    float scene_floor=s.maximized?vy+s.vh/s.scale-14:shelf.y-14;
    if(edit && held && s.site_state && !s.handle) site_card(scene_x,scene_y);
    if(s.handle) {
        const char *finer[]={"Shift   1 m steps","Shift   1 m steps","Shift   1 m steps","Shift   45\xc2\xb0 steps"};
        const char *how[]={"Shift   5 m steps","Shift   5 m steps","Shift   5 m steps",s.nactive>1?"Quarter turns":"Shift   45° steps"};
        SDL_snprintf(buf,sizeof(buf),"%s     Esc   Cancel",(far?finer:how)[s.handle-1]);
        ui_rect(scene_x,scene_floor-32,ui_measure(UI_MONO,13,buf)+24,32,6,s.proof?0xfffbf5fa:0x071520ed);
        mono(scene_x+12,scene_floor-25,13,palette_ui->accent,buf);
    }
    first_steps(scene_x,scene_floor,scene_floor-scene_y);
    if(!edit) ui_outline(vx+1,vy+1,s.vw/s.scale-2,s.vh/s.scale-2,2,2,palette_ui->warning);

    if(!s.maximized && !testing) {
        float ox=tree.x,oy=tree.y-58;
        panel_surface(tree);
        tour_mark(ENTITY,ox,tree.y,left,tree.h);
        panel_tag(ox+14,tree.y+11,"OUTLINER");
        SDL_snprintf(buf,sizeof buf,n>=PROP_LIMIT-28?"%d of %d":"%d",n,PROP_LIMIT);
        mono(ox+left-46-ui_measure(UI_MONO,13,buf),tree.y+14,13,n>=PROP_LIMIT-8?palette_ui->warning:palette_ui->muted,buf);
        fold_button(tree,FOLD_TREE);
        if(tree.h>46) {
            ui_rect(ox+1,tree.y+39,left-2,1,0,palette_ui->line);
            const char *worlds[]={"Cape Aster","Rime Sound","Ember Cay","Construction grid"};
            if(sheet.on) levels_head(left,edit,ox,oy);
            else {
                cube(ox+17,oy+115,20,palette_ui->accent);
                clipped(ox+48,oy+105,left-55,15,palette_ui->text,(unsigned)c[22]<4?worlds[c[22]]:"World");
                label(ox+48,oy+127,13,palette_ui->muted,s.grid?"1 metre spacing":"Terrain & atmosphere");
            }
            if(edit) search_box(ox+12,oy+158,left-24,"Find object",with_keys("{find}"),FIND_OBJECT);
            outliner(left,tree.y+tree.h-oy,edit,ox,oy);
        } else s.tree_fit=0;

        panel_surface(bar);
        tour_mark(550,bar.x,bar.y,bar.w,bar.h);
        menu_button(bar.x+7,bar.y+6,105,34,"View",MENU_VIEW,edit);
        if(edit) edit_button(bar.x+118,bar.y+6,126,34,s.none && !far?"Whole level":"Go to selected",'b',n);
        else mono(bar.x+131,bar.y+15,12,palette_ui->warning,s.review[0]?"REPLAY":s.mode==1?"● PLAYING":"PAUSED");
        icon_button(ICON_GROW,bar.x+252,bar.y+6,34,MAXIMIZE,true);

        right=inspector.x;
        float wide=inspector.w-290,end=inspector.y+inspector.h;
        oy=inspector.y-58;
        panel_surface(inspector);
        x=right+16;
        panel_tag(x,inspector.y+11,"INSPECTOR");
        tour_mark(CHECK_SITE,right,inspector.y,inspector.w,fminf(inspector.h,331));
        fold_button(inspector,FOLD_INSPECTOR);
        if(inspector.h>46) {
        ui_rect(right+1,inspector.y+39,inspector.w-2,1,0,palette_ui->line);
        // Games have three tabs under the header. Other projects keep the
        // plain inspector.
        float down=oy+(sheet.on?38:0);
        if(s.review[0]) {
            Painting inspect;
            px_inspect_review(&s.docks,s.review,SDL_arraysize(s.review),s.review_lines,sizeof s.review_lines,&inspect);
            draw_widgets(&inspect);
        } else if(sheet.on && sheet.tab) {
            float top=oy+(sheet.tab==2?142:192);
            sheet_draw(x,257+wide,top,s.h-30-end);
            // Rows scroll under the title.
            ui_rect(right+1,oy+98,inspector.w-2,top-98-oy,0,palette_ui->panel);
        }
        if(!s.review[0] && sheet.on) sheet_header(x,257+wide,oy);
        if(!s.review[0] && (!sheet.on || sheet.tab<2)) {
        if(held) picture(s.slot,x-6,down+104,34,40,palette_ui->accent);
        else if(far && far_thing.slot<PROP_SLOTS) picture(far_thing.slot,x-6,down+104,34,40,palette_ui->accent);
        else cube(x,down+115,20,palette_ui->accent);
        if(far) {
            if(far_thing.many>1) SDL_snprintf(buf,sizeof buf,"%d things",far_thing.many);
            else SDL_strlcpy(buf,far_thing.name,sizeof buf);
            clipped(x+30,down+105,133+wide,15,palette_ui->text,buf);
            if(far_thing.many>1) SDL_strlcpy(buf,"They turn as one",sizeof buf);
            else if(far_thing.kind&1) SDL_strlcpy(buf,"Large world, new",sizeof buf);
            else SDL_snprintf(buf,sizeof buf,"Large world%s  #%d",far_thing.kind&2?", acts":"",far_thing.id);
            clipped(x+30,down+128,137+wide,12,palette_ui->muted,buf);
            button(x+169+wide,down+109,88,32,"Plant more",PLANTS_PAGE,false);
        } else if(held) {
            const SceneNode *item=&s.nodes[selected];
            if(multi) SDL_snprintf(buf,sizeof buf,"%d objects",s.nactive);
            else SDL_strlcpy(buf,*item->name?item->name:model_title(s.slot),sizeof buf);
            clipped(x+30,down+105,139+wide,15,palette_ui->text,buf);
            if(multi) SDL_snprintf(buf,sizeof buf,"They turn around #%d",node_id((size_t)selected));
            else SDL_strlcpy(buf,*item->group?item->group:"In no group",sizeof buf);
            clipped(x+30,down+128,143+wide,12,palette_ui->muted,buf);
            button(x+177+wide,down+109,80,32,multi?"Group...":"Rename",edit?(multi?GROUP_NODES:RENAME_NODE):0,false);
        } else label(x+34,down+117,16,palette_ui->text,s.none?"Nothing selected":"No selection");
        }
        if(!s.review[0] && (!sheet.on || !sheet.tab)) {
        mono(x,down+166,12,palette_ui->accent,"PLACE");
        button(x+140+wide,down+157,117,29,with_keys("Check   {site}"),edit && held?CHECK_SITE:0,s.site_state!=0);
        if(far) far_panel(x,down+197);
        else if(held) {
            property(x,down+197,"Position X",place[0]," m",128,129);
            property(x,down+234,"Position Z",place[2]," m",130,131);
            if(multi) {
                label(x,down+274,14,palette_ui->muted,"Turn around pivot");
                button(x,down+304,124+wide/2,33,with_keys("−90°    {turn-left}"),edit?'1':0,false);
                button(x+133+wide/2,down+304,124+wide/2,33,with_keys("+90°    {turn-right}"),edit?'2':0,false);
                label(x,down+351,13,palette_ui->muted,"Ctrl-click to change the selection.");
            } else {
                property(x,down+271,"Height",place[1]," m",'3','4');
                property(x,down+308,"Rotation",place[3],"°",'1','2');
                SDL_snprintf(buf,sizeof buf,"Ground at %d m",c[31]);
                if(!s.grid) label(x,down+353,13,palette_ui->muted,buf); // a grid is flat
                if(edit && *s.nodes[selected].group) button(x+143+wide,down+349,114,29,"Ungroup",UNGROUP_NODES,false);
            }
        } else {
            label(x,down+208,14,palette_ui->muted,s.none?"Click something in your level.":s.grid?"Drag a shape onto the grid.":"Add a model from Assets.");
            if(s.none) label(x,down+241,14,palette_ui->muted,"Its position and rotation appear here.");
            if(edit && s.none && far_world.count) button(x,down+295,257+wide,36,"Plants of the large world",PLANTS_PAGE,false);
            else if(s.grid && edit) {
                if(!s.none) label(x,down+241,14,palette_ui->muted,"Or click a shape to place it.");
                button(x,down+295,257+wide,36,with_keys("Connect agents   {agents}"),CONNECT,false);
            }
        }
        ui_rect(x,down+388,257+wide,1,0,palette_ui->line);
        mono(x,down+406,12,palette_ui->accent,dressed()?"LIGHT":s.grid?"STUDIO LIGHT":"ATMOSPHERE");
        // The time of day of a game is one of its own settings.
        if(dressed()) button(x,down+430,257+wide,32,"Sun and sky...",edit?SHEET_LIGHT:0,false);
        else property(x,down+437,"Sun height",c[4]*10,"%",',','.');
        if(!s.grid) property(x,down+474,"Cloud cover",c[5]*10,"%",'-','+');
        property(x,down+(s.grid?474:511),"Brightness",c[3],"",'[',']');
        bool frozen=false;
        int clip=s.grid && held && !multi?prop_clip(s.slot,&frozen):-1;
        if(clip>=0) {
            const char *takes[]={"Idle","Move","Dash","Hurt","Cheer","Attack","Jump","Die"};
            mono(x,down+525,12,palette_ui->accent,"POSE");
            SDL_snprintf(buf,sizeof buf,"%s   >",takes[clip]);
            button(x+57,down+516,106+wide,32,buf,edit?NEXT_POSE:0,false);
            button(x+171+wide,down+516,86,32,frozen?"Resume":"Pause",edit?PAUSE_POSE:0,frozen);
        }
        // A low window moves the name beside the title, so all of it stays
        // above the footer.
        bool low=down+726+(can_start?47:0)>end;
        ui_rect(x,down+(low?553:563),257+wide,1,0,palette_ui->line);
        mono(x,down+(low?565:585),12,palette_ui->accent,"SURFACE");
        if(held) {
            SDL_snprintf(buf,sizeof buf,"The same on every %s",model_title(s.slot));
            if(ui_width(14,buf)>(low?183:257)+wide) SDL_strlcpy(buf,"Shared by model",sizeof buf);
        }
        clipped(low?x+74:x,down+(low?563:614),(low?183:257)+wide,14,palette_ui->muted,
                held?buf:far?"From the model":low?"Select an object":"Select an object to change it.");
        if(held) {
            property(x,down+(low?593:647),"Roughness",10*prop_override(s.slot,0),"%",240,241);
            property(x,down+(low?629:687),"Metal",10*prop_override(s.slot,1),"%",242,243);
        }
            if(can_start) {
                if(end>down+815) {
                    ui_rect(x,end-103,257+wide,1,0,palette_ui->line);
                    mono(x,end-91,12,palette_ui->accent,"GAME");
                    label(x,end-69,13,palette_ui->muted,"Add a player, goals and rules.");
                }
                button(x,end-43,257+wide,34,"Make it a game",MAKE_GAME,true);
            }
        }
        }

        bottom=shelf.y;
        panel_surface(shelf);
        Painting paint;
        if(!s.review[0]) fold_button(shelf,FOLD_SHELF);
        if(shelf.h==46) {
            panel_tag(shelf.x+18,bottom+11,"SHELF");
        } else if(s.review[0]) {
            px_dock_review(&s.docks,s.review,SDL_arraysize(s.review),s.review_lines,sizeof s.review_lines,&paint);
            draw_widgets(&paint);
        } else {
            bool watching=(s.kind==2 && *s.root) || s.following || s.changes[1]>0 || s.tab==5;
            int tabs=s.following && s.grid && !can_start?(s.invitation==1?3:2):watching;
            px_dock_tabs(&s.docks,s.tab,web,tabs,&paint);
            draw_widgets(&paint);
            if(edit && s.tab!=5) search_button(shelf.x+shelf.w-242,bottom+6);
            ui_rect(shelf.x+1,bottom+42,shelf.w-2,1,0,palette_ui->line);
            if(!s.tab) tour_mark(ASSETS,shelf.x,bottom,shelf.w,shelf.h);
            if(!s.tab) palette(edit,saved,n,held_fast());
            else {
                if(s.tab==6) {
                    px_dock_invite(&s.docks,s.invitation,s.invite_lines,sizeof s.invite_lines,edit && s.following,&paint);
                } else if(s.tab==5) {
                    px_dock_changes(&s.docks,s.changes,SDL_arraysize(s.changes),s.change_lines,sizeof s.change_lines,edit,s.following,&paint);
                } else if(s.tab==4) {
                    BrowserTray b={can_build,s.dirty,s.external,held?node_id((size_t)selected):0,
                        s.web_backend,s.web_format,s.saved_backend,s.saved_format};
                    px_dock_browser(&s.docks,&b,s.web_mode,strlen(s.web_mode),s.web_role,strlen(s.web_role),
                                    s.web_issue,strlen(s.web_issue),&paint);
                } else if(s.tab==1) px_dock_console(&s.docks,(const char *)s.log,sizeof s.log,&paint);
                else px_dock_profile(&s.docks,stats,14,&paint);
                draw_widgets(&paint);
            }
        }
        px_dock_dividers(&s.docks,s.mx,s.my,edit,!s.handle && !s.payload,&paint);
        draw_widgets(&paint);
    }
    palette_ui=&charcoal;
    ui_rect(0,s.h-30,s.w,30,0,palette_ui->canvas);
    bool recent=recent_notice();
    // Pausing immediately after Play must not leave the start instructions
    // under the pause menu. Later messages, including save errors, still win.
    bool paused=testing && s.mode==2;
    if(paused && s.heard==s.play_intro) recent=false;
    float credit=footer_credit(s.w-17,s.h-24,13);
    ui_rect(credit-17,s.h-22,1,14,0,palette_ui->line);
    // Frame times belong to the Profiler. Everyone else wants to know if the
    // work is safe.
    if(s.tab==PROFILE-ASSETS) SDL_snprintf(buf,sizeof(buf),"CPU %.2f ms    GPU %.2f ms",stats[1]/1000.,stats[4]/1000.);
    else if(draft_ready()) SDL_strlcpy(buf,s.following?"Follow paused  /  Local draft":"Local draft",sizeof buf);
    else if(s.following) SDL_strlcpy(buf,s.dirty?"Follow paused  /  Unsaved changes":
        s.following==2 || s.mode?"Follow paused":s.following==3?"Follow paused  /  Check files":
        s.external?"Following  /  Waiting":"Following edits",sizeof buf);
    else SDL_strlcpy(buf,s.dirty?"Unsaved changes":s.external?"Changed on disk":saved?"Saved":"Ready",sizeof buf);
    float metrics=credit-34-ui_measure(UI_MONO,12,buf);
    mono(metrics,s.h-24,12,s.tab==PROFILE-ASSETS?palette_ui->accent:s.dirty || s.external || draft_ready()?palette_ui->warning:palette_ui->muted,buf);
    bool menu_keys=s.menu && s.menu_keyboard;
    clipped(17,s.h-24,metrics-40,13,(recent || s.external) && !menu_keys && !focus_active()?palette_ui->warning:palette_ui->muted,
        menu_keys?"Arrows   Browse     Enter   Choose     Esc   Close menu":
        focus_active()?focus_hint():
        s.docks.split?"Drag to resize     Release to apply     Esc to cancel":
        s.review[0]?s.review_lines+1280:
        recent?s.log[0]:
        paused?with_keys("Paused     {play}   Resume     {stop}   Back to editor"):
        s.external && s.dirty?with_keys("Project changed on disk. Draft paused. Use Reload ({reload}) to combine scene edits."):
        s.external?with_keys("Project changed on disk. Reload ({reload}) to review the latest scene and models."):
        draft_ready()?with_keys("Project menu     {recover}   Recover draft     {combine-draft}   Combine with newer edits"):
        with_keys(edit?s.maximized?"{expand}   Restore panels     {position}   Transform     {search}   Search     {play}   Play":
        multi?"Arrows   Move     {turn-left} / {turn-right}   Turn 90°     {group}   Group     Esc   Clear":
        "Shift-drag   Select a box     Right click   Menu     {position}   Position     {keys}   All shortcuts     {play}   Play":
        play_active()?"Esc   Pause      R   Start over      M   Sound      {stop}   Stop":
        s.grid?"WASD   Move      E / C   Altitude      Enter   Land or fly      J   Jump      Esc   Stop":
        "WASD   Move      E / C   Altitude      Enter   Land      J   Jump      G   Crate      Esc   Stop"));
    palette_ui=body_palette();
    if(s.pending && s.pending!=UPDATE && s.pending!=ASK) {
        s.nhits=0;
        ui_rect(0,0,s.w,s.h,0,0x020509bf);
        if(s.pending==RELOAD) {
            x=s.w/2-260; float y=s.h/2-112;
            horizon_panel(x,y,520,224,16);
            bold(x+24,y+20,21,palette_ui->text,"Reload this scene?");
            label(x+24,y+60,15,palette_ui->text,"Combine keeps independent edits in one undo step.");
            label(x+24,y+86,14,palette_ui->muted,"Discard mine replaces your edits with the saved scene.");
            button(x+24,y+128,112,42,"Cancel",CANCEL,false);
            button(x+152,y+128,172,42,"Combine",COMBINE,true);
            button(x+340,y+128,156,42,"Discard mine",DISCARD,false);
            label(x+24,y+189,13,palette_ui->muted,"Tab   Switch choice      Enter   Confirm      Esc   Cancel");
            return;
        }
        if(model_change(s.pending)) {
            int slot=s.pending==FORGE_ADD?s.slots:s.pending-IMPORT_A;
            const char *old=model_title(slot),*file=s.pending==FORGE_ADD?"Forge station.glb":leaf(s.path);
            Painting prompt;
            px_shelf_confirm(&s.docks,slot,s.slots,edited.slot,(size_t)s.count,old,strlen(old),file,strlen(file),s.external,&prompt);
            draw_widgets(&prompt);
            return;
        }
        x=s.w/2-240; float y=s.h/2-112;
        horizon_panel(x,y,480,224,16);
        bold(x+24,y+20,21,palette_ui->text,s.pending==HOME?"Leave for the Hub?":"Quit Studio?");
        clipped(x+24,y+60,432,15,palette_ui->text,*s.name?s.name:"Current scene");
        clipped(x+24,y+86,432,14,palette_ui->muted,s.external?"Unsaved edits. Return to combine them with the saved scene.":
                saved?with_keys("Unsaved edits. Return to save with {save} before leaving."):
                      "Leaving this sample discards your edits.");
        button(x+24,y+128,208,42,"Keep editing",CANCEL,true);
        button(x+248,y+128,208,42,"Discard changes",DISCARD,false);
        label(x+24,y+189,13,palette_ui->muted,"Tab   Switch choice      Enter   Confirm      Esc   Return");
    }
}
bool studio_draw(int w,int h,const int *config,const int *stats,const float *eye) {
    if(s.kind==2) { keep_shot(); prop_pictures(); }
    prepare_identity();
    ui_studio_fonts(true);
    if(!ui_begin(w,h,s.scale)) { ui_studio_fonts(false); return false; }
    s.nhits=0; s.disabled=0; s.tight=0;
    palette_ui=body_palette();
    tour_mark(0,0,0,0,0);
    fill_outside();
    if(s.kind==1) first.on=false; // Opening a different file must not resume a starter's guide.
    if(s.welcome) landing();
    else if(s.kind==1) hub();
    else workspace(config,stats,eye);
    if(s.payload) {
        float x=SDL_clamp(s.mx+15,0,s.w-166),y=SDL_clamp(s.my-46,0,s.h-40);
        ui_rect(x,y,162,37,4,palette_ui->selected);
        picture(s.payload-1,x+2,y+3,32,31,palette_ui->accent);
        clipped(x+38,y+8,117,14,palette_ui->text,model_title(s.payload-1));
    }
    menu_draw();
    if(board.open) team_draw();
    if(s.guide==99) agent_setup();
    else if(s.guide==KEYS_PAGE) keys_draw();
    else if(s.guide) tour_draw();
    if(s.settings) settings_draw();
    if(s.searching) search_draw();
    if(s.pending==UPDATE) update_confirm();
    if(s.pending==ASK) ask_draw();
    dialog_ring();
    if(s.number) number_draw();
    if(s.node_edit) node_dialog();
    if(!focus_active() && !s.node_edit && !s.number && !sheet.field && !s.docks.split) hover_help();
    focus_draw();
    panel_cursor();
    ui_end();
    ui_studio_fonts(false);
    return true;
}

// Async native dialogs hand off one owned path. Only the main thread mutates
// the UI or starts a child. Keep the parent window alive until completion.
static void *answer;
static bool waiting;
static int dialogue;
static void SDLCALL chosen(void *unused,const char *const *paths,int filter) {
    (void)unused; (void)filter;
    char *result=SDL_strdup(paths && paths[0]?paths[0]:"");
    SDL_SetAtomicPointer(&answer,result?result:(void *)&waiting);
}
static void choose(int action) {
    static const SDL_DialogFileFilter json={"Parallax manifest","json"},record={"Replay recording","json"};
    static const SDL_DialogFileFilter glb={"Models","glb;gltf;fbx;obj;stl;ply;blend;usd;usda;usdc;usdz;zip;png;jpg;jpeg;webp;tga;psd;exr;hdr;dds"},sound={"Sound","wav;mp3;ogg;flac;aif;aiff;m4a"};
    waiting=true;
    dialogue=action;
    SDL_ShowOpenFileDialog(chosen,NULL,s.window,action==REVIEW_OPEN?&record:(action==OPEN || action==UPDATE)?&json:action==SOUND_FILE?&sound:&glb,1,NULL,false);
}
static int sound_kind,sound_id;
static void task(int id) {
    static const char *const kinds[]={"effect","voice","music"};
    static char number[8];
    char tool[4096];
    const char *base=SDL_GetBasePath();
    const char *py=SDL_getenv("PARALLAX_PYTHON");
    if(!py || !*py) py="python3";
    if(!base || SDL_snprintf(tool,sizeof(tool),"%s../tools/%s.py",base,id==BUILD?"player":id==SOUND_FILE?"sound_tools":"px")>=(int)sizeof(tool)) {
        notice("Could not locate the SDK tools.");
        return;
    }
    const char *args[18]={py,"-I","-B",tool};
    if(id==NEW) {
        if(SDL_snprintf(s.path,sizeof(s.path),"%s/%s",s.directory,s.input)>=(int)sizeof(s.path)) {
            notice("Project path too long. Use a shorter name or games folder.");
            return;
        }
        args[4]="new"; args[5]=s.path; args[6]="--template"; args[7]=s.starter?starters[s.starter-1].kind:s.tempest?"tempest":s.salvage?"salvage":s.circuit?"circuit":s.harbor?"harbor":"blank";
        args[8]="--world"; args[9]=!s.options || s.starter?"grid":s.region==2?"ember":s.region==1?"rime":"aster";
        args[10]="--look"; args[11]=s.options && s.classic?"classic":"cinematic";
    } else if(id==COPY_GAME) {
        static char from[4300];
        SDL_snprintf(from,sizeof from,"%s/%s",s.directory,s.projects[s.own]);
        args[4]="copy-project"; args[5]=from; args[6]=s.path;
    } else if(id==SOUND_FILE) {
        SDL_snprintf(number,sizeof number,"%d",sound_id);
        args[4]=s.root; args[5]=s.path; args[6]=sound_id?"--id":"--kind"; args[7]=sound_id?number:kinds[sound_kind];
    } else if(id==BUILD) { args[4]=s.root; args[5]="--studio"; }
    else if(web_task(id)) {
        args[4]="web"; args[5]=s.root; args[6]="--studio";
        if(id==PLAY_WEB) args[7]="--preview";
        else if(s.web_format) { args[7]="--format"; args[8]=s.web_format==1?"html":"folder"; }
    } else {
        const char *key=SDL_getenv("PARALLAX_UPDATE_KEY"),*home=SDL_getenv("PARALLAX_HOME");
        if(!key || !*key || !home || !*home) {
            notice("Configure PARALLAX_UPDATE_KEY and PARALLAX_HOME before installing a signed local bundle.");
            return;
        }
        args[4]="update"; args[5]="--feed"; args[6]=s.path; args[7]="--home"; args[8]=home;
        args[9]="--public-key"; args[10]=key; args[11]="--apply";
    }
    if(export_task(id)) s.export_used=0;
    s.task=SDL_CreateProcess(args,export_task(id) || id==SOUND_FILE);
    s.task_id=id;
    if(id==UPDATE) {
        settings_action(UPDATES);
        options_ui.message=s.task?"Checking signature and installing...":"Cannot start the updater. Check Python 3.";
        return;
    }
    notice(!s.task?"Tool unavailable. Check Python 3.":id==PLAY_WEB?"Preparing web preview...":
           id==BUILD_WEB?"Exporting web player...":id==BUILD?"Exporting desktop game...":
           id==NEW?"Creating project...":"Working...");
}

// Let tools/studio_world.py save changes of the large world. It reads them as
// JSON and answers with one line of JSON, whose length comes back, or -1.
int px_world_edit(const char *root,size_t a,const char *scene,size_t b,const char *wish,size_t c,char *out,size_t n) {
    char tool[4096],from[4096],name[256];
    const char *base=SDL_GetBasePath(),*py=SDL_getenv("PARALLAX_PYTHON");
    if(!py || !*py) py="python3";
    if(!base || SDL_snprintf(tool,sizeof tool,"%s../tools/studio_world.py",base)>=(int)sizeof tool ||
       !copy(from,sizeof from,root,a) || !copy(name,sizeof name,scene,b)) return -1;
    const char *args[]={py,"-I","-B",tool,from,name,NULL};
    SDL_Process *process=SDL_CreateProcess(args,true);
    if(!process) return -1;
    SDL_IOStream *pipe=SDL_GetProcessInput(process);
    for(size_t sent=0;pipe && sent<c;) {
        size_t k=SDL_WriteIO(pipe,wish+sent,c-sent);
        sent+=k;
        if(!k) {
            if(SDL_GetIOStatus(pipe)!=SDL_IO_STATUS_NOT_READY) break;
            SDL_Delay(1); // the pipe is full until Python reads it
        }
    }
    if(pipe) SDL_CloseIO(pipe);
    size_t used=0;
    int code=-1;
    char *text=SDL_ReadProcess(process,&used,&code);
    SDL_DestroyProcess(process);
    bool fits=text && used>0 && used<=n && (code==0 || code==1);
    if(fits) memcpy(out,text,used);
    SDL_free(text);
    return fits?(int)used:-1;
}

// Let tools/adopt_glb.py write a model that the importer refused in a form it
// reads. A file with only movements goes onto `character`, if there is one.
// Waits for it, as an import does. The length of its JSON answer, or -1.
int px_adopt(const char *source,size_t a,const char *target,size_t b,const char *character,size_t c,char *out,size_t n) {
    char tool[4096],from[4096],to[4096],onto[4096];
    const char *base=SDL_GetBasePath(),*py=SDL_getenv("PARALLAX_PYTHON");
    if(!py || !*py) py="python3";
    if(!base || SDL_snprintf(tool,sizeof tool,"%s../tools/adopt_glb.py",base)>=(int)sizeof tool ||
       !copy(from,sizeof from,source,a) || !copy(to,sizeof to,target,b) || !copy(onto,sizeof onto,character,c)) return -1;
    const char *args[]={py,"-I","-B",tool,from,to,c?"--slot":NULL,onto,NULL};
    SDL_Process *process=SDL_CreateProcess(args,true);
    if(!process) return -1;
    size_t used=0;
    int code=-1;
    char *text=SDL_ReadProcess(process,&used,&code);
    SDL_DestroyProcess(process);
    bool fits=text && used>0 && used<=n && (code==0 || code==1);
    if(fits) memcpy(out,text,used);
    SDL_free(text);
    return fits?(int)used:-1;
}

// Both exporters write a short ASCII line for --studio. Drain stdout incrementally so
// even a noisy or mismatched SDK cannot fill its pipe and block the editor.
static void export_read(void) {
    SDL_IOStream *pipe=SDL_GetProcessOutput(s.task);
    if(!pipe) return;
    char chunk[1024];
    for(int i=0;i<16;i++) {
        size_t got=SDL_ReadIO(pipe,chunk,sizeof(chunk));
        if(!got) break;
        size_t room=sizeof(s.export_result)-s.export_used;
        size_t n=got<room?got:room;
        if(n) memcpy(s.export_result+s.export_used,chunk,n);
        s.export_used+=n;
    }
}
// Accept one SDK-generated basename. The child never supplies a URL or an
// arbitrary path. Recheck the local file before releasing the project lock.
static bool web_preview(const char *name) {
    if(strlen(name)!=25 || strncmp(name,"web-",4) ||
       strspn(name+4,"0123456789abcdef")!=16 || strcmp(name+20,".html")) return false;
    char path[sizeof(s.root)+40],uri[3*sizeof(path)+32]="file://";
    SDL_snprintf(path,sizeof path,"%s/builds/%s",s.root,name);
#ifndef _WIN32
    struct stat project,current,file;
    if(*path!='/' || fstat(build_lock,&project) || lstat(s.root,&current) ||
       current.st_dev!=project.st_dev || current.st_ino!=project.st_ino) return false;
    int folder=openat(build_lock,"builds",O_RDONLY|O_DIRECTORY|O_NOFOLLOW);
    if(folder<0) return false;
    bool regular=!fstatat(folder,name,&file,AT_SYMLINK_NOFOLLOW) &&
                 S_ISREG(file.st_mode) && file.st_size>0 && file.st_nlink==1;
    close(folder);
    if(!regular) return false;
    size_t i=0,j=7;
#else
    SDL_PathInfo file;
    if(!SDL_isalpha(path[0]) || path[1]!=':' || (path[2]!='/' && path[2]!='\\') ||
       !SDL_GetPathInfo(path,&file) || file.type!=SDL_PATHTYPE_FILE || !file.size) return false;
    SDL_snprintf(uri,sizeof uri,"file:///%c:",path[0]);
    size_t i=2,j=10;
    for(char *p=path;*p;p++) if(*p=='\\') *p='/';
#endif
    static const char hex[]="0123456789ABCDEF";
    for(;path[i];i++) {
        unsigned char c=(unsigned char)path[i];
        if((c>='A' && c<='Z') || (c>='a' && c<='z') || (c>='0' && c<='9') || strchr("/-._~",c))
            uri[j++]=(char)c;
        else { uri[j++]='%'; uri[j++]=hex[c>>4]; uri[j++]=hex[c&15]; }
    }
    uri[j]=0;
    if(s.web_backend) SDL_strlcat(uri,s.web_backend==1?"?backend=webgl2":"?backend=webgpu",sizeof uri);
    char message[128];
    SDL_snprintf(message,sizeof message,SDL_OpenURL(uri)?"Opened builds/%s in the browser.":
                 "Could not launch the browser. Open builds/%s manually.",name);
    notice(message);
    return true;
}
static void export_notice(int status) {
    size_t n=s.export_used;
    bool desktop=s.task_id==BUILD,preview=s.task_id==PLAY_WEB && !status;
    if(n && n<sizeof s.export_result && s.export_result[n-1]=='\n') {
        if(--n && s.export_result[n-1]=='\r') n--;
        s.export_result[n]=0;
        bool valid=n>0;
        for(size_t i=0;i<n;i++) if(s.export_result[i]<' ' || s.export_result[i]>'~') valid=false;
        const char *prefix=status?(desktop?"Desktop export failed. ":"Web export failed. "):
                                  preview?"Preview builds/":"Exported builds/";
        if(valid && SDL_strncmp(s.export_result,prefix,strlen(prefix))==0) {
            if(!preview) { notice(s.export_result); return; }
            if(web_preview(s.export_result+strlen(prefix))) return;
        }
    }
    if(desktop) {
        notice(status?"Desktop export failed. Check the project and terminal log.":
                      "Desktop export finished. Check the project's builds folder.");
        return;
    }
    notice(preview?"Could not verify the preview file. Check this project's builds folder.":
           status?"Web export failed. Check the SDK and terminal log.":"Web player exported to the project's builds folder.");
}

// The child validates its own staged snapshot. Hold the shared lock from
// Blood's scene check until the child reports success or failure.
void px_approve_build(int current) {
    if(build_lock<0) return;
    if(current && !s.task) task(s.build_target);
    else notice("Project changed. Reload before building.");
    if(!s.task) end_build();
}

// The project can change while a native picker is open. Refuse the
// returned file or a drop before it can leave a disabled modal behind.
static bool stale_import(int action) {
    if(!s.external || !model_change(action)) return false;
    notice("Import failed. The project changed on disk. Reload before importing.");
    return true;
}
static int activate(int a) {
    if(!a || waiting || s.task) return 0;
    if(board.open) {
        a=team_action(a);
        if(a!=QUIT) return a;
        // A window close still needs the ordinary unsaved-edit prompt.
    }
    if(s.pending==ASK) return ask_action(a);
    if(s.pending) {
        if(s.pending==RELOAD && a==COMBINE) { s.pending=0; s.nhits=0; return COMBINE; }
        if(s.pending==UPDATE && a==CONFIRM) { s.pending=0; s.nhits=0; task(UPDATE); return 0; }
        if(a==DISCARD && model_change(s.pending) && s.external) return 0;
        if(a==DISCARD && s.pending!=UPDATE) { int v=s.pending; s.pending=0; s.nhits=0; return v; }
        if(a==CANCEL || a==QUIT) { s.pending=0; s.nhits=0; }
        return 0;
    }
    a=menu_action(a);
    if(!a) return 0;
    if(a>=SHEET && a<=SHEET_LAST) return sheet_click(a);
    if(s.searching || a==SEARCH || a==FIND_OBJECT) {
        a=search_action(a);
        if(a==FIND_OBJECT) return search_action(a);
        if(!a) return 0;
    }
    if(s.node_edit || (a>=RENAME_NODE && a<=UNGROUP_NODES) ||
       on_branch(a) || (a>=BRANCH && a<BRANCH+s.nbranches) || (a>=FOLD && a<FOLD+s.nbranches)) {
        a=node_action(a);
        if(a!=QUIT) return a;
    }
    if(s.number || (a>=EXACT_X && a<=EXACT_YAW) || a==EXACT_LIFT) {
        a=number_action(a);
        if(a!=QUIT) return a;
    }
    if(s.kind==2 && !s.guide && !s.settings) {
        if(a>=FOLD_TREE && a<=FOLD_SHELF && !s.maximized) {
            s.docks.folded^=1<<(a-FOLD_TREE);
            s.nhits=0;
            s.drag=false;
            return 0;
        }
        if(a>=DIVIDER && a<=DIVIDER_BOTTOM && !s.mode) { begin_split(a-DIVIDER); return 0; }
        if(a==MAXIMIZE && playtest_view()) return 0;
        if(a==MAXIMIZE || a==RESET_LAYOUT) {
            s.maximized=a==MAXIMIZE && !s.maximized;
            s.nhits=0;
            s.drag=false;
            if(a==RESET_LAYOUT) {
                px_dock_load(&s.docks,NULL,0);
                save_layout();
            }
            return 0;
        }
        if(a==SHELF_FOCUS && !s.mode) {
            focused_action=SHELF_FOCUS; // resolve after restoring the docks
            a=ASSETS;
        }
        if(a==TOUR) s.docks.folded=0;
        bool tray=a==ASSETS || a==WEB_TRAY || a==LOG || a==PROFILE || a==CHANGES || a==INVITE_TAB;
        bool page=(a>=SHEET_TAB && a<=SHEET_LIGHT) || a==MAKE_GAME;
        if(tray) s.docks.folded&=~4;
        if(page) s.docks.folded&=~2;
        if(s.maximized && (a==TOUR || tray || page)) {
            s.maximized=false;
            s.nhits=0;
        }
    }
    if(s.guide==99) {
        if(a==QUIT || a==CANCEL) { direct_close(); s.guide=0; s.nhits=0; }
        else direct_action(a);
        if(a!=QUIT) return 0;
    } else if(s.guide==KEYS_PAGE) {
        return keys_action(a);
    } else if(s.guide) {
        a=tour_action(a);
        if(!a) return 0;
    }
    if(s.settings || (!s.naming && (a==SETTINGS || a==ABOUT || a==UPDATES || a==THEME_MENU))) {
        s.drag=false;
        a=settings_action(a);
        if(a==UPDATE) { choose(UPDATE); return 0; }
        if(a!=QUIT && a!=KEYS) return 0;
    }
    if(s.kind==1 && !s.naming) {
        if(a==SHOW_WELCOME) {
            s.welcome=true; s.samples=false; s.nhits=0; window_title(); return 0;
        }
        if(s.welcome && (a==ENTER_APP || a==NEW || a==OPEN || a==TOUR || a==SAMPLES || (a>=LIBRARY && a<LIBRARY+s.nprojects))) {
            s.welcome=false; s.nhits=0; entered_app(); window_title();
            if(a==ENTER_APP) return 0;
        }
    }
    if(s.kind==1 && a>=RENAME_GAME && a<=TRASH_GAME) { game_ask(a); return 0; }
    if(s.naming && s.asking) { game_answer(a); return 0; }
    if(s.naming) {
        if(a>=STARTER && a<=STARTER+STARTERS) { s.starter=a-STARTER; return 0; }
        if(a==OPTIONS) {
            if(!s.options) s.previous_starter=s.starter;
            s.starter=s.options?s.previous_starter:0;
            s.options=!s.options;
            s.harbor=s.circuit=s.tempest=s.salvage=s.classic=s.picked_world=false;
            s.region=0;
            s.nhits=0;
        } else if(a==CANCEL || a==QUIT) {
            s.naming=false; s.nhits=0;
            SDL_StopTextInput(s.window);
            s.log[0][0]=0;
        } else if(a==TEMPLATE || a==TEMPLATE+50 || a==TEMPLATE+51 || a==TEMPLATE+52 || a==TEMPLATE+53) {
            s.tempest=a==TEMPLATE+53; if(!s.picked_world) s.region=s.tempest?1:0;
            s.harbor=a==TEMPLATE+50; s.circuit=a==TEMPLATE+51; s.salvage=a==TEMPLATE+52;
        }
        else if(a>=REGION && a<REGION+3) { s.region=a-REGION; s.picked_world=true; }
        else if(a==LOOK) s.classic=!s.classic;
        else if(a==CONFIRM && !s.task && !s.name_issue && (*s.input || s.starter)) {
            if(!*s.input && !free_name(s.input,sizeof s.input,starters[s.starter-1].name)) {
                notice("The suggested names are taken. Type a project name.");
                return 0;
            }
            task(NEW);
        }
        return 0;
    }
    if((a==HOME || a==QUIT || a==RELOAD) && s.dirty) {
        s.pending=a; s.nhits=0; s.drag=false;
        dialog_default();
        return 0;
    }
    if(a==FIRST_CARD) return 0;
    if(a==FIRST_PICK) return '\t'; // The same selection command as Next object.
    if(a==FIRST_CLOSE) { first.on=false; s.nhits=0; return 0; }
    if(a==THEME) {
        theme.light=s.proof=!s.proof;
        if(!theme.override && !store_theme()) notice("Theme changed for this session. Set PARALLAX_HOME to a writable app directory to remember it.");
        return 0;
    }
    if(a>=SIZE_DOWN && a<=SIZE_USUAL) {
        size_step(a);
        char text[96];
        SDL_snprintf(text,sizeof text,"Interface size %d %%%s",prefs.size,interface_full()?", as large as this window allows.":".");
        notice(text);
        return 0;
    }
    if(a==SHOW_GRID) {
        if(!sheet.on || s.mode) return 0;
        prefs.grid=!studio_grid();
        (void)write_prefs(); // Without a writable home it lasts for the session.
        s.nhits=0;
        return 0;
    }
    if(a==SAMPLES && s.kind==1) { s.samples=!s.samples; s.nhits=0; return 0; }
    if(a==KEYS) { if(!s.naming && !s.pending) keys_open(); return 0; }
    if(a==TOUR || a==CONNECT) {
        if(a==TOUR) s.samples=false;
        if(a==CONNECT) {
            if(s.mode || s.review[0] || s.naming || s.task) return 0;
            direct_open();
        }
        s.guide=a==CONNECT?99:1; s.nhits=0; s.copied=0; s.drag=false;
        return 0;
    }
    if(a==NEW || (a>STARTER && a<=STARTER+STARTERS && s.kind==1)) {
        s.starter=a==NEW?0:a-STARTER;
        s.options=s.harbor=s.circuit=s.tempest=s.salvage=s.classic=s.picked_world=false;
        s.region=0;
        // A Hub starter goes straight to the editor. If the suggestions
        // are taken, keep the same game selected and let the creator name it.
        if(s.starter && free_name(s.input,sizeof s.input,starters[s.starter-1].name)) { task(NEW); return 0; }
        s.naming=true; s.nhits=0; s.name_issue=NULL;
        *s.input=0;
        *s.log[0]=0;
        SDL_StartTextInput(s.window);
        return 0;
    }
    if(a>=LIBRARY && a<LIBRARY+s.nprojects) {
        first.on=false;
        if(SDL_snprintf(s.path,sizeof(s.path),"%s/%s",s.directory,s.projects[a-LIBRARY])>=(int)sizeof(s.path)) return 0;
        return PROJECT;
    }
    if(a==PREV || a==NEXT) {
        if(a==NEXT && s.page+6<s.nprojects) s.page+=6;
        if(a==PREV && s.page>=6) s.page-=6;
        return 0;
    }
    if(a==ASSET_BACK || a==ASSET_NEXT) { px_shelf_scroll(&s.shelf,a==ASSET_NEXT?1:-1,1); return 0; }
    if(a>=HANDLE_X && a<=HANDLE_TURN && !s.mode && ((s.count>0 && !s.none) || far_on())) {
        int i=a-HANDLE_X;
        s.start_x=s.mx; s.start_y=s.my;
        if(i<3) { s.rate_x=s.axis_x[i]; s.rate_y=s.axis_y[i]; }
        else { memcpy(s.held_ring,s.ring,sizeof s.ring); s.turned=0; s.swept=0; s.turn_last=ring_angle(s.ring,s.mx,s.my); }
        s.drag=s.moved=false; s.offset=0; s.handle=i+1;
        return 0;
    }
    if(a==WEB_TRAY || a==WEB_BACKEND || a==WEB_FORMAT) {
        if(s.grid && *s.root) {
            if(a==WEB_TRAY) s.tab=4;
            else if(!s.task && !s.mode) {
                if(a==WEB_FORMAT) s.web_format=(s.web_format+1)%3;
                else s.web_backend=(s.web_backend+1)%3;
            }
        }
        return 0;
    }
    if(a==NEXT_POSE || a==PAUSE_POSE) {
        if(s.grid && !s.mode && s.count>0 && !s.none) prop_control(s.slot,a==PAUSE_POSE);
        return 0;
    }
    if(a==TEAM_OPEN) {
        if(!*s.root || s.mode || s.kind!=2) { notice("Open a saved project in Edit mode to review changes."); return 0; }
        s.drag=false; s.nhits=0; board.open=true; board.pane=1; team_start(TEAM_REFRESH,0);
        return 0;
    }
    if(a==INVITE_TAB) { s.tab=6; return 0; }
    if(a==INVITE_SHOW || a==INVITE_DISMISS) return a;
    if(a==CHANGES) { s.tab=5; return 0; }
    if(a>=ASSETS && a<=PROFILE) { s.tab=a-ASSETS; return 0; }
    if(stale_import(a)) return 0;
    if(a==OPEN || a==REVIEW_OPEN || in_slots(a,IMPORT_A)) { choose(a); return 0; }
    if(a==FORGE_ADD) { s.pending=a; return 0; }
    if(export_task(a)) {
        if(s.kind!=2 || !*s.root || s.mode || build_lock>=0 || (web_task(a) && !s.grid)) return 0;
        if(s.external) notice(s.dirty?"Project changed. Use Reload ({reload}) to combine edits before exporting.":
                                     "Project changed. Reload ({reload}) before exporting.");
        else if(s.dirty) notice(a==PLAY_WEB?"Save your scene before previewing.   {save}":"Save your scene before building.   {save}");
        else {
            build_lock=project_lock(s.root,strlen(s.root),true);
            if(build_lock>=0) {
                // Both targets pass through Blood's saved/current checks.
                s.build_target=a;
                return BUILD;
            }
            notice(a==PLAY_WEB?"Project busy. Try preview again.":"Project busy. Try Build again.");
        }
        return 0;
    }
    menu_command(a);
    return a;
}
static int file_result(int a,const char *p) {
    if(!*p || stale_import(a)) return 0;
    if(!copy(s.path,sizeof(s.path),p,strlen(p))) { notice("Path too long."); return 0; }
    if(a==OPEN) {
        const char *f=leaf(s.path);
        if(strcmp(f,"parallax.json") || f==s.path) { notice("Select the project's parallax.json."); return 0; }
        s.path[f-s.path-1]=0;
        return PROJECT;
    }
    if(a==UPDATE) { s.pending=UPDATE; s.nhits=0; return 0; }
    if(in_slots(a,IMPORT_A)) { s.pending=a; return 0; }
    if(a==SOUND_FILE) { task(SOUND_FILE); return 0; }
    return a;
}
// The page Game > Sound asks for a file: a new sound of this kind, or a new
// file for the sound with this number.
int px_sound_file(int kind,int id) {
    if(kind<0 || kind>2 || id<0 || id>64 || waiting || s.task || s.kind!=2 || !*s.root) return -1;
    sound_kind=kind; sound_id=id;
    choose(SOUND_FILE);
    return 0;
}
// sound_tools.py says in one line of JSON what it did.
static void sound_done(void) {
    size_t n=0;
    int code;
    char *said=SDL_ReadProcess(s.task,&n,&code),line[200];
    const char *from=said?strstr(said,"\"message\": \""):NULL;
    size_t k=0;
    if(from) for(from+=12;*from && *from!='"' && k<sizeof line-1;from++) {
        if(*from=='\\' && from[1]) from++;
        line[k++]=*from;
    }
    line[k]=0;
    SDL_free(said);
    notice(k?line:"The sound could not be added. Check the terminal log.");
}

// SDL sends each file by itself. Those of one drop belong together.
static void drop_file(const char *path) {
    size_t len=strlen(path);
    if(!len || len>4095 || strchr(path,'\n') || dropped.count==24 || dropped.n+len+1>sizeof dropped.paths) { dropped.full=true; return; }
    memcpy(dropped.paths+dropped.n,path,len);
    dropped.n+=len;
    dropped.paths[dropped.n++]='\n';
    dropped.count++;
}
static bool point_in_view(float *delta);
static int drop_done(float *delta) {
    bool some=dropped.count>0,full=dropped.full;
    dropped.count=0; dropped.full=false;
    if(full) { dropped.n=0; notice("Too many files at once, or a path that is too long. Drop up to 24 files."); return 0; }
    if(!some) return 0;
    if(s.external) { dropped.n=0; notice("Import failed. The project changed on disk. Reload before importing."); return 0; }
    // Outside the picture there is no place for a model, only the tray.
    if(!point_in_view(delta)) delta[8]=delta[9]=9;
    return DROPPED;
}

// ---- Typing first ----------------------------------------------------------
// Text in an open field is part of the edit. A shortcut or a closing window
// applies it, waits for Blood and then runs. If Blood refuses the text, the
// message stays and nothing else happens.
static struct { SDL_Event e; bool on,always; unsigned heard; } later;
static bool typing(void) { return sheet.field || s.number || s.node_edit; }
static bool leaves_typing(const SDL_KeyboardEvent *e) {
    SDL_Keycode k=e->key;
    if(k>=SDLK_F1 && k<=SDLK_F12) return true;
    // Select, copy, cut and paste belong to the field.
    return (e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI)) && k>32 && k<127 && !strchr("acvx",(int)k);
}
static int typed_then(const SDL_Event *e) {
    int value,a;
    // Names are checked here, and Blood confirms them with a message.
    later.always=s.node_edit!=0;
    if(sheet.field) a=sheet_done(true);
    else if(s.number) {
        // A shortcut must never silently discard the field and save or play
        // the old value. Leave invalid input in place for correction or Esc.
        bool valid=number_valid(&value);
        if(!valid && e->type==SDL_EVENT_KEY_DOWN) return 0;
        a=number_action(valid && value!=number_now()?CONFIRM:CANCEL);
    } else {
        bool valid=node_valid();
        if(!valid && e->type==SDL_EVENT_KEY_DOWN) return 0;
        const SceneNode *n=&s.nodes[s.selected];
        a=node_action(valid && strcmp(s.node_text,s.node_edit==RENAME_NODE?n->name:n->group)?CONFIRM:CANCEL);
    }
    later.e=*e; later.on=true; later.heard=s.heard;
    return a;
}
static bool next_event(SDL_Event *e) {
    if(later.on) {
        later.on=false;
        if(later.always || s.heard==later.heard) { *e=later.e; return true; }
    }
    return SDL_PollEvent(e);
}

static int hotkey(const SDL_KeyboardEvent *e) {
    if(sheet.choosing && e->key==SDLK_ESCAPE && !s.mode && !sheet.field && !s.pending &&
       !s.searching && !s.menu && !board.open && !s.settings && !s.guide) {
        focus_clear();
        return SHEET_ESC;
    }
    int focused;
    if(focus_key(e,&focused)) return focused;
    if(dialog_action()) return dialog_key(e);
    SDL_Keycode k=e->key;
    bool ctrl=(e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI))!=0;
    if(board.open) return team_key(e);
    if(s.node_edit) return node_key(k,ctrl);
    if(s.number) return number_key(k,ctrl);
    if(sheet.field) return sheet_key(k,ctrl,(e->mod&SDL_KMOD_SHIFT)!=0);
    if(sheet.picking && k==SDLK_ESCAPE) return SHEET_ESC;
    if(s.searching) return search_key(k,ctrl);
    if(s.settings) {
        // Settings has its own single-key controls. Only match the advertised
        // Studio commands here, without running scene shortcuts or their guards.
        if(!options_ui.menu) {
            Chord c=pressed(e);
            load_keys();
            for(int i=0;i<SHORTCUTS;i++) {
                int a=shortcuts[i].action;
                if(a!=KEYS && a!=THEME && !(a>=SIZE_DOWN && a<=SIZE_USUAL)) continue;
                if(c.key && (same_chord(bound[i].now[0],c) || same_chord(bound[i].now[1],c)))
                    return a==THEME?(s.proof?SET_INK:SET_PROOF):a;
            }
        }
        if(ctrl && k!=SDLK_ESCAPE) return 0;
        return settings_key(k,(e->mod&SDL_KMOD_SHIFT)!=0);
    }
    if(s.guide==99) return direct_key(k);
    if(s.guide==KEYS_PAGE) return keys_key(e);
    if(s.guide) return tour_key(k);
    if(s.menu) {
        int command=menu_key(k,(e->mod&SDL_KMOD_SHIFT)!=0);
        if(command) return command;
    }
    if(k==SDLK_ESCAPE) return s.pending || s.naming ? CANCEL : s.mode ? STOP : s.tab==5 && s.changes[14]?1054:s.kind==1?QUIT:
        s.maximized?MAXIMIZE:far_on() && far_thing.many>1?BRUSH_ESC:s.nactive>1?ENTITY+s.selected:HOME;
    if(s.pending) return k==SDLK_RETURN && model_change(s.pending)?DISCARD:0;
    if(s.naming) {
        if(ctrl && k==SDLK_V && s.asking!=TRASH_GAME) {
            char *text=SDL_GetClipboardText();
            if(text && *text) game_type(text);
            else s.name_issue="Nothing to paste. Type a project name.";
            SDL_free(text);
            return 0;
        }
        if(k==SDLK_BACKSPACE) {
            if(*s.input) s.input[ctrl?0:strlen(s.input)-1]=0;
            s.name_issue=NULL;
            *s.log[0]=0;
        }
        if(s.asking) return k==SDLK_RETURN || k==SDLK_KP_ENTER?CONFIRM:0;
        if(!s.options && (k==SDLK_UP || k==SDLK_DOWN)) return STARTER+(s.starter+(k==SDLK_DOWN?1:STARTERS))%(STARTERS+1);
        if(!s.options && (k==SDLK_LEFT || k==SDLK_RIGHT || k==SDLK_TAB)) return OPTIONS;
        if(k==SDLK_TAB && (e->mod&SDL_KMOD_SHIFT)) return OPTIONS;
        if(k==SDLK_TAB) { bool blank=!s.harbor && !s.circuit && !s.salvage && !s.tempest; s.tempest=s.salvage; if(!s.picked_world) s.region=s.tempest?1:0; s.salvage=s.circuit; s.circuit=s.harbor; s.harbor=blank; }
        if(k==SDLK_LEFT || k==SDLK_RIGHT) { s.picked_world=true; s.region=(s.region+(k==SDLK_RIGHT?1:2))%3; }
        if(s.options && k==SDLK_F2) s.classic=!s.classic;
        return k==SDLK_RETURN || k==SDLK_KP_ENTER?CONFIRM:0;
    }
    if(s.kind==1) {
        int a=shortcut(pressed(e),ON_HUB);
        return a?a:k==SDLK_RETURN || k==SDLK_KP_ENTER?(s.welcome?ENTER_APP:HARBOR):0;
    }
    if(s.review[0]) {
        if(k==SDLK_SPACE && !e->repeat && !(e->mod&(SDL_KMOD_CTRL|SDL_KMOD_SHIFT|SDL_KMOD_ALT|SDL_KMOD_GUI))) return REVIEW_CLIP;
        if(k==SDLK_LEFT || k==SDLK_RIGHT) return k==SDLK_LEFT?REVIEW_BEFORE:REVIEW_AFTER;
        if(k==SDLK_UP || k==SDLK_DOWN) return k==SDLK_UP?REVIEW_PREV:REVIEW_NEXT;
        if(k==SDLK_RETURN || k==SDLK_KP_ENTER) return REVIEW_SHOW;
    }
    int a=shortcut(pressed(e),s.mode?ON_PLAY:ON_EDIT);
    if(a==PLAY && s.mode==1) return PAUSE;
    if(s.mode) return a?a:k==SDLK_RETURN || k==SDLK_J || k==SDLK_G || k==SDLK_U || k==SDLK_M || k==SDLK_R?(int)k:0;
    if(s.nactive>1 && a && a<127 && strchr("t34",a)) {
        notice("Select one object to use this action. Esc clears the extra selection."); return 0;
    }
    return a;
}
static void pointer(float x,float y) {
    int w,h;
    if(SDL_GetWindowSize(s.window,&w,&h) && w>0 && h>0) { s.mx=x*s.w/w; s.my=y*s.h/h; }
    else s.mx=s.my=-1;
}
int px_review_page(const int *meta,size_t count,const char *lines,size_t n) {
    if(count!=SDL_arraysize(s.review) || n!=sizeof s.review_lines || !meta || !lines) return -1;
    if(meta[0] && !s.review[0]) {
        s.review_scroll=s.scroll; s.review_folded=s.docks.folded; s.review_maximized=s.maximized; s.maximized=false;
        s.docks.folded=0;
    } else if(!meta[0] && s.review[0]) {
        s.scroll=s.review_scroll; s.docks.folded=s.review_folded; s.maximized=s.review_maximized;
    }
    if(meta[6]!=s.review[6] || (meta[0]==0)!=(s.review[0]==0)) s.reveal=true;
    memcpy(s.review,meta,sizeof s.review);
    memcpy(s.review_lines,lines,n);
    s.review_lines[n-1]=0;
    return 0;
}
int px_invite_page(int status,const char *lines,size_t n) {
    if(status<0 || status>4 || n!=sizeof s.invite_lines || !lines) return -1;
    s.invitation=status;
    memcpy(s.invite_lines,lines,n);
    return 0;
}
int px_change_page(const int *meta,size_t count,const char *lines,size_t n) {
    if(count!=SDL_arraysize(s.changes) || n!=sizeof s.change_lines || !meta || !lines) return -1;
    memcpy(s.changes,meta,sizeof s.changes);
    memcpy(s.change_lines,lines,n);
    return 0;
}
// A CLI can own keyboard focus throughout. Defer swaps during gestures and dialogs.
int px_follow(int status) {
    s.following=status;
    if(!status && s.tab==6) s.tab=0;
    return s.kind==2 && !s.mode && !s.guide && !s.settings && !s.naming && !s.node_edit &&
        !s.number && !sheet.field && !sheet.picking && !sheet.choosing && !s.searching && !s.pending && !s.menu &&
        !board.open && !s.task && !waiting && !s.drag && !s.right && !s.box && !s.handle &&
        !s.payload && !s.docks.split && !s.credit_pressed && !brush.held && !focus_active();
}
static bool credit_target(void) {
    return !s.focus_lost && !s.node_edit && !s.number && !sheet.field && !s.docks.split && !s.searching && (!s.settings || s.settings==ABOUT) && !s.guide && !s.payload && !s.drag && !s.naming && !s.pending && !board.open &&
           !waiting && !s.task && hovered()==CREDIT;
}
// Where the mouse is in the scene, from -1 to 1 for the height of the view.
static bool point_in_view(float *delta) {
    float x=s.mx*s.scale-s.vx,y=s.my*s.scale-s.vy;
    if(x<0 || x>=s.vw || y<0 || y>=s.vh || px_dock_at(&s.docks,s.mx,s.my)) return false;
    delta[8]=(2*x-s.vw)/s.vh;
    delta[9]=1-2*y/s.vh;
    return true;
}
// 1 over the scene, 2 held, 4 pressed since the last call, with both places.
int px_brush(int mode,float *at,size_t n) {
    if(n!=4) return 0;
    brush.mode=mode;
    if(!mode) { brush.held=brush.down=false; brush.points=0; return 0; }
    float d[10];
    int bits=0;
    if(!s.right && !s.menu && point_in_view(d) && (brush.held || !hovered())) { bits=1; at[0]=d[8]; at[1]=d[9]; }
    if(brush.held) bits|=2;
    if(brush.down) { bits|=4; at[2]=brush.press[0]; at[3]=brush.press[1]; }
    brush.down=false;
    return bits;
}
// A right click opens a menu for what is below the mouse. In the scene that
// happens on release, because a drag with this button turns the camera.
static void open_here(void) {
    if(far_on() && far_thing.many>1) SDL_snprintf(s.moves,sizeof s.moves,"Move %d things here",far_thing.many);
    else if(far_on()) SDL_snprintf(s.moves,sizeof s.moves,"Move %s here",far_thing.name);
    else if(s.none || !s.count) SDL_strlcpy(s.moves,"Move here",sizeof s.moves);
    else if(s.nactive>1) SDL_snprintf(s.moves,sizeof s.moves,"Move %d objects here",s.nactive);
    else SDL_snprintf(s.moves,sizeof s.moves,"Move %s here",*s.nodes[s.selected].name?s.nodes[s.selected].name:model_title(s.slot));
    s.menu_x[4]=s.mx+2; s.menu_y[4]=s.my+2;
    s.menu=0;
    menu_action(MENU_HERE);
}
static int right_press(void) {
    float place[10];
    bool shut=s.menu!=0;
    if(shut) { s.menu=0; s.nhits=0; }
    if(point_in_view(place) && (shut || !hovered())) { s.right=1; s.press_x=s.mx; s.press_y=s.my; return 0; }
    int row=shut?0:hovered();
    if(in_slots(row,ADD_A) || in_slots(row,SHAPE_MENU)) {
        s.menu_slot=row-(row>=SHAPE_MENU?SHAPE_MENU:ADD_A);
        s.menu_x[5]=s.mx+2; s.menu_y[5]=s.my+2;
        menu_action(MENU_SHAPE);
        return 0;
    }
    if(s.kind==1 && !s.naming && row>=LIBRARY && row<LIBRARY+s.nprojects) row+=GAME_MENU-LIBRARY;
    if(s.kind==1 && row>=GAME_MENU && row<GAME_MENU+s.nprojects) { menu_action(row); return 0; }
    if(row<ENTITY || row>=ENTITY+PROP_LIMIT) return 0;
    s.here=0; s.here_view=false;
    open_here();
    return s.nodes[row-ENTITY].active && !s.none?0:row;
}
// What a finished right click or box asks for.
static int released(int button,float *delta) {
    int right=s.right,box=s.box;
    s.right=s.box=0;
    if(button==SDL_BUTTON_RIGHT && right==1 && point_in_view(delta)) {
        s.here_at[0]=delta[8]; s.here_at[1]=delta[9];
        s.here=1; s.here_view=true; // Blood looks closer before the next frame
        open_here();
        return LOOK_HERE;
    }
    if(button!=SDL_BUTTON_LEFT || !box) return 0;
    float ends[2]={s.mx,s.my};
    s.mx=s.press_x; s.my=s.press_y;
    bool start=point_in_view(delta);
    delta[6]=delta[8]; delta[7]=delta[9];
    s.mx=ends[0]; s.my=ends[1];
    if(!start) return 0;
    if(box==1) return PICK;
    // A box may end outside the view.
    float x=SDL_clamp(s.mx*s.scale-s.vx,0.f,(float)s.vw),y=SDL_clamp(s.my*s.scale-s.vy,0.f,(float)s.vh);
    delta[8]=(2*x-s.vw)/s.vh;
    delta[9]=1-2*y/s.vh;
    return SDL_GetModState()&(SDL_KMOD_CTRL|SDL_KMOD_GUI)?BOX_ADD:BOX_PICK;
}
// Blood looked: 0 nothing there, 1 ground, 2 an object. -1 leaves that as it is.
void px_here(int kind,int copied) {
    if(kind>=0) s.here=kind;
    s.clip=copied;
}
static int click(int button,float *delta) {
    if(button==SDL_BUTTON_LEFT) {
        int action=hovered();
        // Only a matching SDL press and release may launch an external URL.
        if(action>=ENTITY && action<ENTITY+PROP_LIMIT && (SDL_GetModState()&(SDL_KMOD_CTRL|SDL_KMOD_GUI)))
            action=TOGGLE_OBJECT+action-ENTITY;
        if(action) return action==CREDIT?0:activate(action);
    }
    if(s.node_edit || s.number || sheet.field || s.docks.split || s.searching || s.settings || s.guide || s.focus_lost || board.open || s.kind!=2 || s.pending || s.task || waiting) return 0;
    if(button==SDL_BUTTON_RIGHT && !s.mode) return right_press();
    if(!point_in_view(delta)) return 0;
    SDL_Keymod held=SDL_GetModState();
    bool toggle=(held&(SDL_KMOD_CTRL|SDL_KMOD_GUI))!=0;
    if(brush.mode && button==SDL_BUTTON_LEFT) {
        brush.held=brush.down=true; brush.press[0]=delta[8]; brush.press[1]=delta[9];
        return 0;
    }
    if(button==SDL_BUTTON_LEFT && (held&SDL_KMOD_SHIFT) && !s.mode) { s.box=1; s.press_x=s.mx; s.press_y=s.my; return 0; }
    if(button==SDL_BUTTON_LEFT && !toggle) s.drag=true;
    if(s.mode) return 0;
    return button==SDL_BUTTON_LEFT?(toggle?TOGGLE_PICK:PICK):0;
}
// Deterministic offscreen workbench replay clicks use the live hit regions.
int px_studio_click(int action) {
    if(!s.window || !(SDL_GetWindowFlags(s.window)&SDL_WINDOW_HIDDEN)) return -1;
    for(int i=0;i<s.nhits;i++) if(s.hits[i].action==action) {
        Hit r=s.hits[i];
        s.mx=r.x+r.w/2; s.my=r.y+r.h/2;
        float d[10]={0};
        return click(SDL_BUTTON_LEFT,d);
    }
    return -1;
}
// What the tests need to see: every control on screen, and unsaved work.
int px_studio_hit(int i,float *at) {
    if(i<0 || i>=s.nhits) return -1;
    const Hit *h=&s.hits[i];
    int w,h2;
    if(at && SDL_GetWindowSize(s.window,&w,&h2)) { // where the mouse has to be, see pointer()
        at[0]=(h->x+h->w/2)*w/s.w;
        at[1]=(h->y+h->h/2)*h2/s.h;
    }
    return SDL_max(h->action,0); // -1 swallows a click, and here it means the end
}
// Faults of the last picture: labels wider than their button, buttons that
// cover part of another one or leave the window.
static bool divider(int a) { return a>=DIVIDER && a<=DIVIDER_BOTTOM; }
static int layout_faults(void) {
    int faults=s.tight;
    if(faults) fprintf(stderr,"Layout | %d labels too wide, such as \"%s\"\n",faults,s.tight_text);
    for(int i=0;i<s.nhits;i++) {
        Hit a=s.hits[i];
        if(a.x<-1 || a.y<-1 || a.x+a.w>s.w+1 || a.y+a.h>s.h+1) { faults++; fprintf(stderr,"Layout | %d leaves the window\n",a.action); }
        for(int k=0;k<i;k++) {
            Hit b=s.hits[k];
            float w=fminf(a.x+a.w,b.x+b.w)-fmaxf(a.x,b.x),h=fminf(a.y+a.h,b.y+b.h)-fmaxf(a.y,b.y);
            // A button may lie wholly inside a larger area, such as a row.
            // The strip that resizes a panel reaches 4 units over each side.
            if((divider(a.action) || divider(b.action)) && fminf(w,h)<=5) continue;
            if(w<2 || h<2 || (w>=fminf(a.w,b.w)-1 && h>=fminf(a.h,b.h)-1)) continue;
            faults++; fprintf(stderr,"Layout | %d covers part of %d\n",a.action,b.action);
        }
    }
    return faults;
}
int px_studio_state(int what) {
    const int v[]={s.dirty,s.undo,s.count,typing(),(int)s.mx,(int)s.my,what==6?layout_faults():0,s.kind,s.none?0:s.nactive,dressed(),
                   levels.n?levels.at+1:1,levels.n,s.pending==ASK,
                   s.tree_fit,s.shelf.fit,(int)(100.f*s.vw*s.vh/(s.w*s.h*s.scale*s.scale)),(int)roundf(s.scale*100),(int)s.docks.panel[0],
                   s.place[0],s.place[1],s.place[2],s.place[3],focused_action,s.shelf.first,s.following,s.external,s.changes[1],s.changes[0],s.tab,
                   s.review[0],s.review[1],s.review[2],s.review[3],s.review[4],s.review[5],s.mode,s.selected,s.review[6],s.invitation,s.review[11],far_thing.id,far_on()?far_thing.many:0,far_world.count,brush.mode,
                   s.task!=NULL,dialog_action(),direct.reader!=NULL,draft_ready(),recent_notice()};
    return (unsigned)what<SDL_arraysize(v)?v[what]:-1;
}
// Another program ends Studio: the desktop at logout, or kill. No question can
// be answered then, so Blood writes the recovery draft and leaves. SDL alone
// would make this the same event as the button of the window.
static volatile sig_atomic_t ended;
#ifndef _WIN32
static void end_now(int number) { (void)number; ended=1; }
#endif
int studio_input(SDL_Window *window,float *delta) {
    if(ended) return END_NOW;
#ifndef _WIN32
    static bool listening;
    if(!listening) {
        listening=true;
        struct sigaction own={.sa_handler=end_now};
        sigemptyset(&own.sa_mask);
        sigaction(SIGTERM,&own,NULL);
        sigaction(SIGHUP,&own,NULL);
    }
#endif
    if(!s.window) {
        s.window=window;
        window_title();
    }
    if(waiting) {
        char *path=SDL_SetAtomicPointer(&answer,NULL);
        if(path) {
            waiting=false;
            if(path!= (void *)&waiting) {
                int code=file_result(dialogue,path);
                SDL_free(path);
                if(code) return code;
            }
        }
    }
    if(s.close_after_drag) {
        s.close_after_drag=false;
        return activate(QUIT);
    }
    if(team_poll()==RELOAD) return RELOAD;
    int status;
    if(s.task && export_task(s.task_id)) export_read();
    if(s.task && SDL_WaitProcess(s.task,false,&status)) {
        if(export_task(s.task_id)) export_read();
        if(s.task_id==SOUND_FILE) sound_done();
        SDL_DestroyProcess(s.task); s.task=NULL;
        if(s.task_id==SOUND_FILE) {}
        else if(export_task(s.task_id)) export_notice(status);
        else if(s.task_id==UPDATE) {
            options_ui.message=status?"Update failed. Check the bundle and trusted key.":"Verified and installed. The running editor is unchanged.";
        } else if(s.task_id==COPY_GAME || s.task_id==TRASH_GAME) game_done(status);
        else if(status) {
            SDL_PathInfo info;
            notice(s.task_id==NEW && SDL_GetPathInfo(s.path,&info)?
                   "Check the project folder. Try a new name.":
                   "Could not create the project. Check the name, folder access and free space.");
        }
        else if(s.task_id==NEW) {
            SDL_StopTextInput(window);
            SDL_zero(first); first.on=s.starter!=0;
            return PROJECT;
        }
        end_build();
    }
    SDL_Event e;
    while(next_event(&e)) {
        int a=0;
        // A running game owns its pane, the keyboard and the pad. Panels and
        // dialogs around it still work.
        if(play_active() && s.mode && !s.review[0] && !s.settings && !s.guide && !s.pending && !board.open && !s.task && !waiting) {
            if(e.type==SDL_EVENT_MOUSE_MOTION) pointer(e.motion.x,e.motion.y);
            a=play_event(&e);
            if(a>0) return a;
            if(a==0) continue;
            a=0;
        }
        if(e.type==SDL_EVENT_KEY_DOWN || e.type==SDL_EVENT_WINDOW_FOCUS_LOST ||
           e.type==SDL_EVENT_WINDOW_HIDDEN || e.type==SDL_EVENT_WINDOW_MINIMIZED || e.type==SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED ||
           e.type==SDL_EVENT_WINDOW_MOUSE_LEAVE || e.type==SDL_EVENT_WINDOW_RESIZED ||
           e.type==SDL_EVENT_DROP_FILE || e.type==SDL_EVENT_WINDOW_CLOSE_REQUESTED ||
           e.type==SDL_EVENT_QUIT) s.credit_pressed=false;
        if(e.type==SDL_EVENT_MOUSE_MOTION) s.menu_keyboard=false;
        // A switch away and back can deliver both events in one frame.
        // Leave neither a destructive choice nor a clipboard request armed.
        if(e.type==SDL_EVENT_WINDOW_FOCUS_LOST || e.type==SDL_EVENT_WINDOW_HIDDEN ||
           e.type==SDL_EVENT_WINDOW_MINIMIZED) {
            dialog_default();
            board.focus=board.drawn=0;
            if(s.guide==99 && s.copied==COPY_PENDING) s.copied=COPY_IDLE;
        }
        if(e.type==SDL_EVENT_MOUSE_BUTTON_DOWN || e.type==SDL_EVENT_MOUSE_WHEEL) board.focus=board.drawn=0;
        if(e.type==SDL_EVENT_MOUSE_MOTION || e.type==SDL_EVENT_MOUSE_BUTTON_DOWN ||
           e.type==SDL_EVENT_MOUSE_WHEEL || e.type==SDL_EVENT_DROP_FILE ||
           e.type==SDL_EVENT_WINDOW_FOCUS_LOST || e.type==SDL_EVENT_WINDOW_HIDDEN ||
           e.type==SDL_EVENT_WINDOW_MINIMIZED) focus_clear(); // another size keeps it, see focus_draw
        if(s.docks.split) {
            if(e.type==SDL_EVENT_MOUSE_MOTION) pointer(e.motion.x,e.motion.y);
            if(e.type==SDL_EVENT_MOUSE_BUTTON_UP) pointer(e.button.x,e.button.y);
            if(panel_event(&e)) continue;
        }
        if(s.payload) {
            // Drag is purely visual until release. Cancellation never touches history.
            if(e.type==SDL_EVENT_MOUSE_MOTION) { pointer(e.motion.x,e.motion.y); continue; }
            if(e.type==SDL_EVENT_MOUSE_BUTTON_UP && e.button.button==SDL_BUTTON_LEFT) {
                int slot=s.payload-1;
                s.payload=0;
                pointer(e.button.x,e.button.y);
                if(hovered()==ADD_A+slot) return ADD_A+slot;
                if(point_in_view(delta)) return DROP_A+slot;
                continue;
            }
            if(e.type==SDL_EVENT_MOUSE_BUTTON_DOWN || e.type==SDL_EVENT_KEY_DOWN || e.type==SDL_EVENT_DROP_FILE) {
                s.payload=0; continue;
            }
            if(e.type==SDL_EVENT_WINDOW_FOCUS_LOST || e.type==SDL_EVENT_WINDOW_HIDDEN ||
               e.type==SDL_EVENT_WINDOW_MINIMIZED || e.type==SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED ||
               e.type==SDL_EVENT_WINDOW_RESIZED || e.type==SDL_EVENT_WINDOW_MOUSE_LEAVE ||
               e.type==SDL_EVENT_WINDOW_CLOSE_REQUESTED || e.type==SDL_EVENT_QUIT) s.payload=0;
            else continue;
        }
        if(s.handle) {
            int action=0;
            if(e.type==SDL_EVENT_QUIT || e.type==SDL_EVENT_WINDOW_CLOSE_REQUESTED) {
                // First restore the committed placement. Blood updates dirty
                // state before our next poll, which performs the normal close.
                s.close_after_drag=true;
                action=HANDLE_CANCEL;
            }
            if(e.type==SDL_EVENT_WINDOW_FOCUS_LOST) { s.focus_lost=true; action=HANDLE_CANCEL; }
            if(e.type==SDL_EVENT_KEY_DOWN && e.key.key==SDLK_ESCAPE) action=HANDLE_CANCEL;
            if(e.type==SDL_EVENT_MOUSE_MOTION || (e.type==SDL_EVENT_MOUSE_BUTTON_UP && e.button.button==SDL_BUTTON_LEFT)) {
                bool release=e.type==SDL_EVENT_MOUSE_BUTTON_UP;
                if(release) pointer(e.button.x,e.button.y); else pointer(e.motion.x,e.motion.y);
                float dx=s.mx-s.start_x,dy=s.my-s.start_y;
                if(hypotf(dx,dy)>3) s.moved=true;
                float shift=(dx*s.rate_x+dy*s.rate_y)*100;
                if(s.handle==4) { // Add up the way around, so that the far side is no jump.
                    float to=ring_angle(s.held_ring,s.mx,s.my);
                    s.swept+=remainderf(to-s.turn_last,360);
                    s.turn_last=to;
                    s.swept=remainderf(s.swept,360);
                    shift=s.swept*10;
                }
                int step=handle_step(s.handle-1,(SDL_GetModState()&SDL_KMOD_SHIFT)!=0);
                int amount=s.moved?(int)roundf(SDL_clamp(shift,-400000.f,400000.f)/step)*step:step;
                if(s.handle==4) s.turned=amount*.1f;
                if(release || (s.moved && s.offset!=amount)) {
                    s.offset=amount;
                    action=release?HANDLE_COMMIT:HANDLE_PREVIEW;
                }
            }
            if(!action) continue;
            delta[8]=(float)(s.handle-1); delta[9]=(float)s.offset;
            if(action!=HANDLE_PREVIEW) s.handle=0;
            return action;
        }
        switch(e.type) {
        case SDL_EVENT_QUIT: case SDL_EVENT_WINDOW_CLOSE_REQUESTED: a=typing()?typed_then(&e):activate(QUIT); break;
        case SDL_EVENT_WINDOW_FOCUS_LOST: s.focus_lost=true; s.drag=brush.held=false; s.right=s.box=0; memset(delta,0,10*sizeof(float)); break;
        case SDL_EVENT_WINDOW_FOCUS_GAINED: s.focus_lost=false; break;
        case SDL_EVENT_DROP_FILE:
            if(!s.node_edit && !s.number && !sheet.field && !s.docks.split && !s.searching && !s.settings && !s.guide && !board.open && !s.task && !s.naming && !waiting && !s.pending && e.drop.data &&
               (s.kind==1 || (!s.mode && *s.root))) {
                if(s.kind==1) a=file_result(OPEN,e.drop.data);
                else { pointer(e.drop.x,e.drop.y); drop_file(e.drop.data); }
            }
            break;
        case SDL_EVENT_DROP_BEGIN: dropped.open=true; break;
        case SDL_EVENT_DROP_COMPLETE: dropped.open=false; break;
        case SDL_EVENT_MOUSE_MOTION:
            s.hint_since=SDL_GetTicks();
            pointer(e.motion.x,e.motion.y);
            if(s.credit_pressed && !credit_target()) s.credit_pressed=false;
            if((s.right==1 || s.box==1) && hypotf(s.mx-s.press_x,s.my-s.press_y)>4) {
                if(s.right==1) { s.right=2; s.drag=true; }
                if(s.box==1) s.box=2;
            }
            if(s.drag && !s.node_edit && !s.number && !sheet.field && !s.settings && !s.guide && !s.pending) {
                float gain=s.mode?1.f:editor_sensitivity();
                delta[0]+=e.motion.xrel*gain;
                delta[1]+=e.motion.yrel*gain*(!s.mode && editor_invert()?-1.f:1.f);
            }
            break;
        case SDL_EVENT_MOUSE_BUTTON_DOWN:
            pointer(e.button.x,e.button.y);
            if(sheet.field) {
                if(hovered()==sheet.field) {
                    px_line_at(&sheet.line,sheet.widths,(size_t)sheet.end,s.mx-sheet.start,(SDL_GetModState()&SDL_KMOD_SHIFT)!=0);
                    break;
                }
                a=typed_then(&e);
                break;
            }
            s.credit_pressed=e.button.button==SDL_BUTTON_LEFT && credit_target();
            bool from_menu=s.menu!=0; // its lines act at once, a tile can be dragged
            if(!s.credit_pressed && !s.focus_lost) a=click(e.button.button,delta);
            if(!from_menu && s.grid && in_slots(a,ADD_A)) {
                s.drag=false; s.payload=a-ADD_A+1; a=0;
            }
            break;
        case SDL_EVENT_MOUSE_BUTTON_UP:
            if(s.credit_pressed && e.button.button==SDL_BUTTON_LEFT) {
                pointer(e.button.x,e.button.y);
                if(credit_target() && !px_credit_open()) notice("Could not open the ApexForge website.");
            }
            s.credit_pressed=false;
            s.drag=false;
            if(e.button.button==SDL_BUTTON_LEFT) { if(brush.held) pointer(e.button.x,e.button.y); brush.held=false; }
            if(s.right || s.box) { pointer(e.button.x,e.button.y); a=released(e.button.button,delta); }
            break;
        case SDL_EVENT_MOUSE_WHEEL:
            if(s.node_edit || s.number || s.menu) break;
            if(s.searching) { search_action(e.wheel.y<0?SEARCH_DOWN:SEARCH_UP); break; }
            if(s.guide==KEYS_PAGE) { keys_action(e.wheel.y<0?KEYS_NEXT:KEYS_BACK); break; }
            if(s.guide==99 && direct.preview && e.wheel.y) { direct_action(e.wheel.y<0?DIRECT_NEXT:DIRECT_PREV); break; }
            if(s.settings || s.guide || s.naming || s.pending) break;
            if(board.open) { team_action(e.wheel.y<0?TEAM_DOWN:TEAM_UP); break; }
            switch(px_dock_at(&s.docks,s.mx,s.my)) {
            case 1:
                if(s.docks.tree.h>46 && e.wheel.y) s.scroll+=e.wheel.y<0?1:-1;
                break;
            case 2:
                if(s.docks.inspector.h>46 && sheet.on && sheet.tab) sheet.scroll-=e.wheel.y*54;
                break;
            case 3:
                if(s.docks.shelf.h>46 && !s.tab && !s.review[0]) px_shelf_scroll(&s.shelf,e.wheel.y<0 || e.wheel.x>0?1:-1,0);
                break;
            }
            break;
        case SDL_EVENT_TEXT_INPUT:
            if(s.node_edit) { node_type(e.text.text); break; }
            if(s.number) { number_input(e.text.text); break; }
            if(sheet.field) { sheet_type(e.text.text); break; }
            if(s.searching) { search_input(e.text.text); break; }
            if(s.guide==KEYS_PAGE) { keys_type(e.text.text); break; }
            if(s.naming && !s.task && s.asking!=TRASH_GAME) game_type(e.text.text);
            break;
        case SDL_EVENT_KEY_DOWN:
            if(s.box && e.key.key==SDLK_ESCAPE) { s.box=0; break; }
            if(brush.mode && e.key.key==SDLK_ESCAPE && !typing() && !s.menu && !s.searching && !s.settings && !s.guide && !s.pending) { brush.held=false; a=BRUSH_ESC; break; }
            if(!s.task && !waiting && !e.key.repeat && typing() && leaves_typing(&e.key)) { a=typed_then(&e); break; }
            if(!s.task && !waiting && (!e.key.repeat || e.key.key==SDLK_BACKSPACE || (sheet.field && e.key.key==SDLK_DELETE) ||
               (e.key.key>=SDLK_RIGHT && e.key.key<=SDLK_UP))) a=activate(hotkey(&e.key));
            break;
        }
        if(a==132 || a==NODES_PASTE_HERE) { delta[8]=s.here_at[0]; delta[9]=s.here_at[1]; }
        if(a==NODES_PASTE && point_in_view(delta)) a=NODES_PASTE_HERE;
        if(a==SET_TRANSFORM) { delta[8]=(float)s.entered_axis; delta[9]=(float)s.entered; }
        if(a) return a;
    }
    if((dropped.count || dropped.full) && !dropped.open) return drop_done(delta);
    if(!s.menu && !s.node_edit && !s.number && !sheet.field && !s.docks.split && !s.searching && !s.settings && !s.guide && !s.payload && !s.handle && !board.open && s.kind==2 && !s.focus_lost && !s.pending && !waiting && !s.task) {
        const bool *keys=SDL_GetKeyboardState(NULL);
        if(!keys[SDL_SCANCODE_LCTRL] && !keys[SDL_SCANCODE_RCTRL] && !keys[SDL_SCANCODE_LGUI] && !keys[SDL_SCANCODE_RGUI]) {
            delta[3]=keys[SDL_SCANCODE_W]-keys[SDL_SCANCODE_S];
            delta[4]=keys[SDL_SCANCODE_D]-keys[SDL_SCANCODE_A];
            delta[5]=keys[SDL_SCANCODE_E]-keys[SDL_SCANCODE_C];
        }
    }
    return 0;
}

// The original player overlay is independent of editor preferences.
enum {
    WHITE=0xedf2faff, ACCENT=0x73e7d2ff, DIM=0x9faec2ff, GOLD=0xffc486ff, CORAL=0xff958dff, BLUE=0x90baffff
};
// Game rules send two spheres in world metres plus progress and elapsed tenths.
// Project code controls the data. GL projection and typography stay on the host.
int px_game_hud(const char *title,size_t n,const int *state,size_t count,const float *xyz,size_t length) {
    if(!n && !count && !length) { s.game[0]=0; return 0; }
    if((count!=7 && count!=8) || length!=8 || !title || !state || !xyz || !n || n>=sizeof(s.game)
       || state[1]<0 || state[2]<1 || state[1]>state[2] || state[3]<0 || (unsigned)state[4]>2
       || state[6]<0 || (count==7 && (unsigned)state[5]>2)
       || (count==8 && (state[2]!=5 || state[5]<3 || state[5]>8 || (unsigned)state[7]>=256))) return -1;
    if(xyz[3]<=0 || xyz[7]<0) return -1;
    for(int i=0;i<8;i++) if(!isfinite(xyz[i]) || fabsf(xyz[i])>100000.f) return -1;
    if(!copy(s.game,sizeof(s.game),title,n)) return -1;
    s.progress[7]=0;
    memcpy(s.progress,state,count*sizeof(*state));
    memcpy(s.goal,xyz,sizeof(s.goal));
    return 0;
}


const float *game_gates(void) {
    return *s.game && s.progress[4]!=2 && !s.progress[5] ? s.goal : NULL;
}

static void centered(float x,float y,float size,unsigned ink,const char *value) {
    bold(x-ui_measure(UI_BOLD,size,value)*.5f,y,size,ink,value);
}

// The compass follows the same vertical field of view as the flight camera.
static void tempest_overlay(float l,float t,float w,float h,const float *eye) {
    const char *names[]={"MARA","COPPER COIL","LENS GLASS","WORKBENCH","BEACON","HOME"};
    const unsigned ink=0x061721eb, brass=0xffd793ff;
    int done=s.progress[1],clock=s.progress[3],phase=s.progress[4],target=s.progress[5]-3,bits=s.progress[7];
    bool walking=bits&1,in_range=bits&2,transition=bits&4;
    char buf[110];
    float cx=l+w/2,cy=t+h/2;
    ui_rect(l+24,t+22,231,63,7,ink);
    ui_rect(l+24,t+34,3,40,1,brass);
    bold(l+41,t+30,19,brass,"TEMPEST");
    SDL_snprintf(buf,sizeof(buf),"%02d : %02d",clock/600,clock/10%60);
    mono(l+173,t+34,13,WHITE,buf);
    for(int i=0;i<5;i++) ui_rect(l+41+i*40,t+64,36,4,2,i<done?ACCENT:0x455865ff);
    ui_rect(l+w-268,t+22,244,44,7,ink);
    const char *parts[]={"COIL","GLASS","LENS"};
    for(int i=0;i<3;i++) {
        bool have=(bits&(8<<i))!=0;
        float x=l+w-251+76*i;
        ui_outline(x,t+39,10,10,5,2,have?ACCENT:DIM);
        if(have) ui_rect(x+2,t+41,6,6,3,ACCENT);
        mono(x+17,t+35,13,have?ACCENT:DIM,parts[i]);
    }
    if(phase==2) {
        ui_rect(cx-257,t+22,514,67,9,ink);
        centered(cx,t+29,21,brass,"Three boats home");
        SDL_snprintf(buf,sizeof(buf),"%d points    /    %d.%d s         R   Play again        Esc   Exit",s.progress[0],clock/10,clock%10);
        centered(cx,t+60,13,WHITE,buf);
    } else if(phase==1) {
        bool player=!studio_active();
        ui_rect(cx-264,cy-80,528,player?198:160,12,ink);
        centered(cx,cy-59,26,brass,"Rescue paused");
        SDL_snprintf(buf,sizeof(buf),"%d / 5     •     %d points     •     %d.%d s",done,s.progress[0],clock/10,clock%10);
        centered(cx,cy-11,17,WHITE,buf);
        centered(cx,cy+35,14,ACCENT,player?"K   Save      L   Load      Space   Resume":"Space   Resume");
        if(player) {
            const char *feedback=*s.log[0]?s.log[0]:"Save your progress or return to the last checkpoint.";
            float width=ui_measure(UI_SANS,14,feedback);
            if(width>488) clipped(cx-244,cy+75,488,14,brass,feedback);
            else ui_label(UI_SANS,cx-width*.5f,cy+89,14,brass,feedback);
        }
    } else if(target<5 && !in_range && !transition) {
        float x=s.goal[0]-eye[0],y=s.goal[1]-eye[1],z=s.goal[2]-eye[2];
        float sy=sinf(eye[3]),co=cosf(eye[3]),sp=sinf(eye[4]),cp=cosf(eye[4]);
        float forward=x*sy-z*co,depth=forward*cp+y*sp,k=h/(1.18f*fmaxf(1,depth));
        float dx=(co*x+sy*z)*k,dy=-(cp*y-sp*forward)*k;
        if(depth<=0) { dx=(dx<0?-w:w); dy=0; }
        float edge=fminf((w*.5f-112)/fmaxf(.01f,fabsf(dx)),(h*.5f-133)/fmaxf(.01f,fabsf(dy)));
        float u=cx+dx*fminf(edge,1),v=cy+dy*fminf(edge,1);
        ui_rect(u-96,v-38,192,26,5,ink);
        SDL_snprintf(buf,sizeof(buf),"%s     %d m",names[target],s.progress[6]);
        centered(u,v-34,14,brass,buf);
        float angle=edge<1?atan2f(dy,dx):1.57079633f,a=cosf(angle),b=sinf(angle);
        ui_triangle(u+9*a,v+9*b,u-6*a+9*b,v-6*b-9*a,u-6*a-9*b,v-6*b+9*a,brass);
    }
    if(phase!=1) {
        const char *hint=(bits&128)?"BEACON ONLINE    /    Move or Enter to take over":(bits&64)?"BEACON ONLINE    /    SIGNAL RECEIVED":
            walking?(in_range?"Enter   Interact      WASD   Walk      J   Jump":"WASD   Walk      Drag   Look      J   Jump      Enter   Take off"):
            "WASD   Fly      Drag   Look      E / C   Altitude      Enter   Land";
        float width=fmaxf(582,ui_measure(UI_BOLD,17,s.game)+48);
        ui_rect(cx-width/2,t+h-93,width,71,8,ink);
        centered(cx,t+h-83,17,in_range?brass:WHITE,s.game);
        centered(cx,t+h-51,13,ACCENT,hint);
    }
}

bool game_overlay(int width,int height,int vx,int vy,int vw,int vh,const float *eye) {
    if(!*s.game || s.pending) return true;
    float scale=fminf(vw/1100.f,vh/610.f);
    if(scale<=0 || !ui_begin(width,height,scale)) return false;
    float left=vx/scale,top=vy/scale,w=vw/scale,h=vh/scale,cx=left+w*.5f,cy=top+h*.5f;
    char buf[112];
    const int tow=s.progress[5];
    if(tow>=3) { tempest_overlay(left,top,w,h,eye); ui_end(); return true; }
    int score=s.progress[0],done=s.progress[1],total=s.progress[2],time=s.progress[3],mode=s.progress[4];
    ui_rect(left+23,top+21,254,62,8,0x071520e6);
    ui_rect(left+23,top+32,3,40,1,ACCENT);
    clipped(left+39,top+28,218,16,WHITE,s.game);
    SDL_snprintf(buf,sizeof(buf),"%s  %02d / %02d    %d PTS",tow?"PODS":"GATES",done,total,score);
    mono(left+40,top+54,13,ACCENT,buf);
    ui_rect(left+w-152,top+21,129,42,8,0x071520e6);
    SDL_snprintf(buf,sizeof(buf),"%02d:%02d.%d",time/600,time/10%60,time%10);
    mono(left+w-133,top+29,19,WHITE,buf);
    if(mode) {
        ui_rect(cx-213,cy-79,426,158,14,0x081623ed);
        centered(cx,cy-57,25,mode==1?WHITE:ACCENT,mode==1?(tow?"Tow paused":"Flight paused"):(tow?"Salvage complete":"Course complete"));
        SDL_snprintf(buf,sizeof(buf),"%d points    /    %d.%d s",score,time/10,time%10);
        centered(cx,cy-12,18,WHITE,buf);
        centered(cx,cy+33,14,DIM,mode==1?"Space   Resume":tow?"R   Tow again       Esc   Exit":"R   Fly again       Esc   Exit");
    } else {
        float x=s.goal[0]-eye[0],y=s.goal[1]-eye[1],z=s.goal[2]-eye[2];
        float sy=sinf(eye[3]),co=cosf(eye[3]),sp=sinf(eye[4]),cp=cosf(eye[4]);
        float forward=x*sy-z*co,depth=forward*cp+y*sp;
        float k=h/(1.18f*fmaxf(1,depth));
        float dx=(co*x+sy*z)*k,dy=-(cp*y-sp*forward)*k;
        float distance=sqrtf(x*x+y*y+z*z);
        bool on=depth>1 && fabsf(dx)<w*.5f-115 && fabsf(dy)<h*.5f-140;
        if(!on) {
            if(tow) { dx=s.goal[0]-s.goal[4]; dy=s.goal[2]-s.goal[6]; }
            else if(depth<=1) { dx=dx<0?-1:1; dy=0; }
            float edge=fminf((w*.5f-115)/fmaxf(.001f,fabsf(dx)),(h*.5f-140)/fmaxf(.001f,fabsf(dy)));
            dx*=edge; dy*=edge;
        }
        float u=cx+dx,v=cy+dy,r=on?fminf(88,fmaxf(31,k*s.goal[3])):22;
        if(!on) {
        ui_outline(u-r,v-r,2*r,2*r,r,6,0x062e36aa);
        ui_outline(u-r,v-r,2*r,2*r,r,3,ACCENT);
            float angle=atan2f(dy,dx),a=cosf(angle),b=sinf(angle);
            ui_triangle(u+12*a,v+12*b,u-7*a+9*b,v-7*b-9*a,u-7*a-9*b,v-7*b+9*a,ACCENT);
        }
        float tag=on?fmaxf(top+86,v-r-45):v-r-45;
        if(tow && !on && dy>0 && fabsf(dx)<130) tag=v+r+8;
        if(!tow) ui_rect(cx-2,cy-2,4,4,2,WHITE);
        ui_rect(u-78,tag,156,26,5,0x061a22e8);
        if(tow) SDL_snprintf(buf,sizeof(buf),"%s    /    %d m",tow==1?"PICK UP":"DEPOT",s.progress[6]);
        else SDL_snprintf(buf,sizeof(buf),"%02d     /     %.0f m",done+1,distance);
        centered(u,tag+5,13,ACCENT,buf);
        ui_rect(cx-233,top+h-53,466,31,7,0x081623dc);
        centered(cx,top+h-47,13,WHITE,tow?"WASD   Pilot     E   Brake     Auto tow & unload     R   Restart":"WASD   Fly      Drag   Steer      E/C   Climb / dive      R   Restart");
    }
    ui_end();
    return true;
}
