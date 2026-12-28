#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif
#include "studio.h"
#include "material.h"
#include "ui.h"
#include "credit.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

// Workbench events 200+ are consumed by studio.blood. Ordinary commands reuse
// the desktop key map. Native file dialogs never run Blood on their callback.
enum {
    PLAY=200, PAUSE, STOP, SAVE, RELOAD, BUILD, HOME, PICK, RECOVER,
    HANDLE_PREVIEW=209, HANDLE_COMMIT, HANDLE_CANCEL,
    ASSETS=215, LOG, PROFILE,
    OPEN=220, NEW, TEMPLATE, PROJECT, HARBOR, EXPLORE, BEACON, STORM, ICE,
    UPDATE, QUIT, CANCEL, DISCARD, CONFIRM, PREV, NEXT,
    REGION=250, LOOK=254, ASSET_BACK, ASSET_NEXT,
    ENTITY=300, ADD_A=500, ADD_B, ASSIGN_A=510, IMPORT_A=520, FORGE_ADD=531, LIBRARY=600, HANDLE_X=760,
    CREDIT=770, CHECK_SITE=771, SAMPLES, OPTIONS, TOUR, CONNECT, COPY_MCP, THEME=777,
    SETTINGS=780, ABOUT, UPDATES, ENTER_APP, SHOW_WELCOME, THEME_MENU,
    SET_INK, SET_PROOF, TOGGLE_START
};
typedef struct { float x,y,w,h; int action; } Hit;
typedef struct { const char *name, *shortcut; int action; } SearchResult;
static struct {
    bool searching;
    char query[80];
    int results,cursor,first,hint;
    Uint64 hint_since;
    SearchResult matches[96];
    int kind, grid, mode, tab, selected, count, pending, scroll, page, slot;
    bool external, dirty, wire, naming, harbor, drag, focus_lost, classic, circuit, salvage, tempest, picked_world;
    char game[80];
    int site[10], site_state;
    float outline[384];
    int progress[8];
    float goal[8];
    int region, asset_page, slots, guide, copied, payload;
    bool samples, options, proof, welcome;
    int settings;
    int handle, offset;
    bool moved,close_after_drag,credit_pressed;
    float axis_x[3],axis_y[3],start_x,start_y,rate_x,rate_y;
    int undo,redo;
    float scale,w,h,mx,my;
    int vx,vy,vw,vh;
    char name[129], root[4096], label[PROP_SLOTS][256], log[4][256];
    char path[4096], projects[64][128], input[36], directory[4096];
    int nprojects, nhits;
    Hit hits[256];
    SDL_Window *window;
    SDL_Process *task;
    int task_id;
    unsigned long long last;
} s;
#include "studio_theme.h"

static const char *leaf(const char *p) {
    const char *name=p;
    while(*p) { if (*p=='/' || *p=='\\') name=p+1; ++p; }
    return name;
}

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
static int project_lock(const char *path,size_t length,bool shared) {
    char dir[4096];
    if(!length || !copy(dir,sizeof(dir),path,length)) return -1;
#ifndef _WIN32
    int fd=open(dir,O_RDONLY|O_NONBLOCK);
    if(fd<0) return -1;
    struct stat st;
    if(fstat(fd,&st)<0 || !S_ISDIR(st.st_mode) || flock(fd,(shared?LOCK_SH:LOCK_EX)|LOCK_NB)<0) {
        close(fd);
        return -1;
    }
    return fd;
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
    if(!index) { s.slots=2; s.asset_page=0; }
    if(index>=s.slots) {
        s.slots=index+1;
        if(!s.grid) s.asset_page=index/2;
    }
    return 0;
}

int px_message(const char *v,size_t n) {
    if(n==0 || n>=sizeof(s.log[0])) return -1;
    memmove(s.log[1],s.log[0],sizeof(s.log)-sizeof(s.log[0]));
    if(!copy(s.log[0],sizeof(s.log[0]),v,n)) return -1;
    fprintf(stderr,"Studio | %s\n",s.log[0]);
    s.last=SDL_GetTicks();
    return 0;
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
    return s.nprojects==64 ? SDL_ENUM_SUCCESS : SDL_ENUM_CONTINUE;
}
static int cmp_name(const void *a,const void *b) { return SDL_strcasecmp(a,b); }

static bool welcome_on_start(void);
static bool started;
static void window_title(void) {
    if(s.window) SDL_SetWindowTitle(s.window,s.welcome?"Parallax  /  Welcome":
        s.kind==1?"Parallax  /  Project Hub":"Parallax  /  Scene Workbench");
}

int px_studio(int kind,const char *title,size_t nt,const char *root,size_t nr,
              const char *a,size_t na,const char *b,size_t nb,int world,int interactive) {
    if(kind!=1 && kind!=2) return -1;
    if(!copy(s.name,sizeof(s.name),title,nt) || !copy(s.root,sizeof(s.root),root,nr)) return -1;
    char path[4096];
    for(int k=0;k<2;k++) {
        if(!copy(path,sizeof(path),k?b:a,k?nb:na)) return -1;
        SDL_strlcpy(s.label[k],*path?leaf(path):k?"lookout.glb":"lighthouse.glb",sizeof(s.label[k]));
    }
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
        SDL_EnumerateDirectory(s.directory,collect,NULL);
        qsort(s.projects,(size_t)s.nprojects,sizeof(s.projects[0]),cmp_name);
    } else notice(*s.root?"Scene loaded  /  project ready":"Harbor sandbox  /  create a project in the Hub to save edits");
    return 0;
}
int px_site(const int *v,size_t n,const float *outline,size_t length) {
    if(!v || !outline) return -1;
    if(n==1 && length==1 && (*v==0 || *v==-1)) {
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
void px_panel(int mode,int dirty,int undo,int redo,int slot) {
    s.mode=mode; s.dirty=dirty!=0; s.undo=undo; s.redo=redo;
    s.slot=(unsigned)slot<PROP_SLOTS?slot:0;
}
int px_chosen(char *out,size_t n) {
    size_t len=strlen(s.path);
    if(!len || n<len) return -1;
    memcpy(out,s.path,len);
    return (int)len;
}
bool studio_active(void) { return s.kind!=0; }
bool studio_needs_world(void) { return s.kind!=1 || (!s.welcome && s.samples); }
bool studio_proof(void) { return s.kind==2 && !s.mode && s.proof; }
static void end_build(void) { px_project_unlock(build_lock); build_lock=-1; }
static void team_close(void);
static void close_brand(void);
static void close_art(void);
static void blood(float x,float y,float w);
void studio_close(void) {
    close_art();
    close_brand();
    team_close();
    end_build();
    if(s.task) SDL_DestroyProcess(s.task);
    memset(&s,0,sizeof(s));
}

void studio_view(int w,int h,int *x,int *y,int *width,int *height) {
    if(!s.kind) { *x=*y=0; *width=w; *height=h; return; }
    s.scale=fmaxf(.01f,fminf(w/1280.f,h/760.f));
    if(s.scale>1 && s.scale<1.35f) s.scale=1;
    s.w=w/s.scale; s.h=h/s.scale;
    float vx,vy,vw,vh;
    if(s.kind==1) {
        float left=(s.w-1176)/2;
        vx=left+526; vy=(s.h-630)/2+80; vw=650; vh=316;
    } else {
        vx=234; vy=96; vw=s.w-526; vh=s.h-327;
    }
    s.vx=*x=(int)roundf(vx*s.scale);
    s.vy=*y=(int)roundf(vy*s.scale);
    s.vw=*width=(int)roundf(vw*s.scale);
    s.vh=*height=(int)roundf(vh*s.scale);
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
            bool visible=a>238 && a<s.w-296 && b>99 && b<s.h-235;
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
        mono(x+15,y+12,13,palette_ui->warning,"Site unavailable. Check island and model bounds.");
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
        if(v[4]) SDL_snprintf(line,sizeof line,"%s%s#%d",v[2]?"Wet ":"",v[3]?"Steep ":v[2]?"":"Blocked ",v[4]);
        else SDL_snprintf(line,sizeof line,"%s",clear?"Clear":v[2]?(v[3]?"Wet and steep":"Wet"):"Steep");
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
static void button(float x,float y,float w,float h,const char *title,int cmd,bool accent) {
    bool over=cmd && inside(x,y,w,h);
    bool light=palette_ui==&ivory;
    unsigned primary=light?(over?0xb80d28ff:0xcc1230ff):(over?0xff5b6eff:0xf43752ff);
    unsigned bg=accent && cmd?primary:(over?palette_ui->hover:palette_ui->tile);
    ui_rect(x,y,w,h,5,bg);
    if(!accent) ui_outline(x,y,w,h,5,1,palette_ui->line);
    float sz=13;
    float tw=ui_measure(UI_BOLD,sz,title);
    bold(x+(w-tw)*.5f,y+(h-sz)*.5f-1,sz,!cmd?palette_ui->disabled:accent?(light?0xffffffff:0x0a0607ff):palette_ui->text,title);
    hit(x,y,w,h,cmd);
}
static void emblem(float x,float y,float r) {
    for(int i=0;i<3;i++) {
        float yy=y+i*r*.26f;
        unsigned c=i==0?palette_ui->accent:i==1?0xe82742ff:0xab1532ff;
        ui_line(x,yy+r*.25f,x+r*.5f,yy,r*.12f,c);
        ui_line(x+r*.5f,yy,x+r,yy+r*.25f,r*.12f,c);
    }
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
    float w=ui_measure(UI_MONO_BOLD,13,name);
    ui_rect(x,y,w+19,23,2,palette_ui==&ivory?0xcc1230ff:0xf13b53ff);
    ui_label(UI_MONO_BOLD,x+9,y+16,13,palette_ui->canvas,name);
}
static void topbar(void) {
    palette_ui=&charcoal;
    ui_rect(0,0,s.w,56,0,palette_ui->canvas);
    ui_rect(0,55,s.w,1,0,palette_ui->line);
    emblem(14,16,30);
    bold(54,2,20,palette_ui->text,"PARALLAX");
    mono(55,33,10,palette_ui->text,"BUILT WITH");
    blood(119,29,52);
    ui_rect(176,17,1,22,0,palette_ui->line);
}
static void fill_outside(void) {
    float x=s.vx/s.scale,y=s.vy/s.scale,w=s.vw/s.scale,h=s.vh/s.scale;
    ui_rect(0,0,s.w,y+.15f,0,palette_ui->canvas);
    ui_rect(0,y+h-.15f,s.w,s.h-y-h+1,0,palette_ui->canvas);
    ui_rect(0,y,x+.15f,h,0,palette_ui->canvas);
    ui_rect(x+w-.15f,y,s.w-x-w+1,h,0,palette_ui->canvas);
}
static void property(float x,float y,const char *name,int value,const char *unit,int less,int more) {
    label(x,y+5,14,palette_ui->muted,name);
    button(x+107,y,30,29,"−",s.mode?0:less,false);
    button(x+227,y,30,29,"+",s.mode?0:more,false);
    char buf[32];
    if(less>=240 && value<0) SDL_strlcpy(buf,"GLB",sizeof(buf));
    else SDL_snprintf(buf,sizeof(buf),"%d%s",value,unit);
    mono(x+181-ui_measure(UI_MONO,14,buf)/2,y+5,14,palette_ui->text,buf);
}

// Project the selected pivot and world axes with the same camera as prop.vert.
// Freeze the projected direction and metres per pixel when grabbing a handle.
static void handles(const int *c,const float *eye) {
    float sy=sinf(eye[3]),cy=cosf(eye[3]),sp=sinf(eye[4]),cp=cosf(eye[4]);
    float x=c[30]-eye[0],y=c[31]+c[8]*.48f-eye[1],z=c[32]-eye[2];
    float fx=x*sy-z*cy,depth=fx*cp+y*sp;
    if(depth<1) return;
    float unit=s.vh/(1.18f*depth*s.scale);
    float px=(s.vx+s.vw*.5f)/s.scale+(cy*x+sy*z)*unit;
    float py=(s.vy+s.vh*.5f)/s.scale-(cp*y-sp*fx)*unit;
    if(px<310 || py<175 || px>s.w-365 || py>s.h-310) return;
    float xx[]={cy,0,sy},yy[]={sp*sy,-cp,-sp*cy};
    // Near the horizon, nearly parallel X/Z projections would hide one
    // handle. Spread their labels without rotating the movement axes.
    if(fabsf(sp)<.34f) {
        float dy=(sp<=0?-.34f:.34f);
        yy[0]=dy*sy; yy[2]=-dy*cy;
    }
    const unsigned col[]={palette_ui->coral,s.proof?0x137751ff:0x8fe6bcff,palette_ui->blue};
    const char *t[]={"X","H","Z"};

    for(int i=0;i<3;i++) {
        float k=57.f/fmaxf(.46f,hypotf(xx[i],yy[i]));
        float u=px+xx[i]*k,v=py+yy[i]*k;
        // Keep the vertical handle reachable when looking down an axis.
        if(i!=1 && v<py-32 && fabsf(u-px)<26) u=px+copysignf(26,xx[i]);
        ui_line(px,py,u,v,4,0x101824aa);
        ui_line(px,py,u,v,2,col[i]);
        ui_rect(u-11,v-11,22,22,11,col[i]);
        bold(u-5,v-8,13,palette_ui->canvas,t[i]);
        float length=fmaxf(1.f,hypotf(u-px,v-py));
        float speed=1.f/fmaxf(5.f,unit*hypotf(xx[i],yy[i])*(i==1?.48f:1.f));
        s.axis_x[i]=(u-px)*speed/length; s.axis_y[i]=(v-py)*speed/length;
        hit(u-12,v-12,24,24,HANDLE_X+i);
    }
    ui_rect(px-4,py-4,8,8,4,palette_ui->text);
}
#include "team.h"
static void tour_mark(int action,float x,float y,float w,float h);
#include "studio_search.h"
#include "welcome.h"
#include "studio_settings.h"
#include "studio_tour.h"
#include "studio_home.h"

static void workspace(const int *c,const int *stats,const float *eye) {
    char buf[160];
    int n=c[7],selected=c[6];
    bool changed=selected!=s.selected || n!=s.count;
    s.selected=selected; s.count=n; s.wire=(c[1]&16)!=0;
    s.slot=n?prop_slot_at((size_t)selected):0;
    bool edit=!s.mode, saved=*s.root!=0;
    float right=s.w-290,bottom=s.h-229;
    topbar();
    button(190,11,74,34,"Hub",HOME,false);
    clipped(282,17,220,16,palette_ui->text,s.name);
    if(s.dirty) mono(504,19,13,palette_ui->warning,"●");
    float x=s.w/2-114;
    tour_mark(PLAY,x,10,266,36);
    button(x,11,95,34,s.mode==2?"▶ Resume":"▶ Play",s.mode==1?0:PLAY,true);
    button(x+101,11,81,34,"Pause",s.mode==1?PAUSE:0,false);
    button(x+188,11,77,34,"■ Stop",s.mode?STOP:0,false);
    button(s.w-398,11,66,34,"Undo",edit && s.undo?'z':0,false);
    button(s.w-327,11,66,34,"Redo",edit && s.redo?142:0,false);
    button(s.w-239,11,62,34,"Save",edit && saved && !s.external?SAVE:0,false);
    button(s.w-171,11,76,34,"Reload",edit && saved?RELOAD:0,false);
    button(s.w-89,11,73,34,"Build",edit && saved && !s.external && !s.task?BUILD:0,false);
    ui_rect(0,58,232,bottom-60,0,palette_ui->panel);
    tour_mark(ENTITY,0,58,232,bottom-60);
    panel_tag(14,65,"OUTLINER");
    SDL_snprintf(buf,sizeof(buf),"%d / 128",n);
    mono(145,69,13,palette_ui->muted,buf);
    ui_rect(0,95,232,1,0,palette_ui->line);
    bold(15,109,14,palette_ui->text,"▾  World");
    const char *worlds[]={"Cape Aster","Rime Sound","Ember Cay","Construction grid"};
    SDL_snprintf(buf,sizeof(buf),"Terrain  /  %s",(unsigned)c[22]<4?worlds[c[22]]:"Unknown");
    label(35,140,14,palette_ui->muted,s.grid?"Construction grid":buf);
    label(35,168,14,palette_ui->muted,s.grid?"1 metre spacing":"Sun & atmosphere");
    bold(15,208,14,palette_ui->text,"▾  Objects");
    int rows=(int)((bottom-293)/29);
    if(changed && (selected<s.scroll || selected>=s.scroll+rows)) s.scroll=selected-rows/2;
    if(s.scroll>n-rows) s.scroll=n-rows;
    if(s.scroll<0) s.scroll=0;
    for(int i=s.scroll;i<n && i<s.scroll+rows;i++) {
        float y=239+(i-s.scroll)*29;
        int slot=prop_slot_at((size_t)i);
        bool active=i==selected;
        if(active || inside(8,y,216,28)) ui_rect(8,y,216,28,4,active?palette_ui->selected:palette_ui->tile);
        cube(21,y+7,14,active?palette_ui->accent:palette_ui->muted);
        SDL_snprintf(buf,sizeof(buf),"#%d   %s",prop_id_at((size_t)i),s.label[slot]);
        clipped(47,y+4,166,13,active?palette_ui->accent:palette_ui->text,buf);
        hit(8,y,216,28,edit?ENTITY+i:0);
    }
    if(!n) label(31,248,13,palette_ui->muted,s.grid?"No objects yet":"Add an asset below");
    button(15,bottom-45,97,31,"Duplicate",edit && n && n<PROP_LIMIT?'n':0,false);
    button(119,bottom-45,97,31,"Remove",edit && n?'x':0,false);
    palette_ui=body_palette();
    ui_rect(234,58,s.w-526,38,0,palette_ui->panel);
    tour_mark(550,234,58,s.w-526,38);
    if(edit) panel_tag(249,65,"VIEWPORT");
    else mono(251,70,12,palette_ui->warning,s.mode==1?"● PLAYING":"PAUSED");
    const char *camera[]={"Hero", "Wide", "Plan", "Vista"};
    for(int i=0;i<4;i++) button(373+73*i,63,68,28,camera[i],edit?550+i:0,false);
    button(right-212,63,94,28,"Focus  B",edit && n?'b':0,false);
    button(right-111,63,96,28,"Wire  V",edit?'v':0,s.wire);
    if(edit && n && s.site_state>0 && !s.handle) site_outline(eye);
    if(edit && n) handles(c,eye);
    if(edit && n && s.site_state && !s.handle) site_card(248,109);
    if(s.handle) {
        SDL_snprintf(buf,sizeof(buf),"%c   %+d m     /     Esc   Cancel","XHZ"[s.handle-1],s.offset);
        ui_rect(248,bottom-48,265,32,6,s.proof?0xfffbf5fa:0x071520ed);
        mono(260,bottom-41,13,palette_ui->accent,buf);
    }
    if(!edit) ui_outline(235,97,s.w-528,bottom-101,2,2,palette_ui->warning);

    ui_rect(right,58,290,s.h-87,0,palette_ui->panel);
    x=right+16;
    panel_tag(x,65,"INSPECTOR");
    tour_mark(CHECK_SITE,right,58,290,331);
    button(x+105,63,73,28,"Theme ▾",THEME_MENU,false);
    button(x+184,63,81,28,"Settings",SETTINGS,false);
    ui_rect(right,95,290,1,0,palette_ui->line);
    cube(x,117,22,palette_ui->accent);
    clipped(x+34,117,219,16,palette_ui->text,n?s.label[s.slot]:"No selection");
    mono(x,166,12,palette_ui->accent,"TRANSFORM");
    button(x+140,157,117,29,"Site check   I",edit && n?CHECK_SITE:0,s.site_state!=0);
    if(n) {
        property(x,197,"Position X",c[30]," m",128,129);
        property(x,234,"Position Z",c[32]," m",130,131);
        property(x,271,"Height",c[8]," m",'3','4');
        property(x,308,"Rotation",c[9],"°",'1','2');
        SDL_snprintf(buf,sizeof(buf),"Ground Y     %d m",c[31]);
        mono(x,355,12,palette_ui->muted,buf);
    } else {
        label(x,208,14,palette_ui->muted,s.grid?"Drag a shape onto the grid.":"Add a model from Assets.");
        if(s.grid && edit) {
            label(x,241,14,palette_ui->muted,"Or click a shape to place it.");
            button(x,295,257,36,"Connect agents   F2",CONNECT,false);
        }
    }
    ui_rect(x,388,257,1,0,palette_ui->line);
    mono(x,406,12,palette_ui->accent,s.grid?"STUDIO LIGHT":"ATMOSPHERE");
    property(x,437,"Sun height",c[4]*10,"%",',','.');
    if(!s.grid) property(x,474,"Cloud cover",c[5]*10,"%",'-','+');
    property(x,s.grid?474:511,"Exposure",c[3]," /10",'[',']');
    ui_rect(x,563,257,1,0,palette_ui->line);
    mono(x,585,12,palette_ui->accent,"MATERIAL SOURCE");
    clipped(x,614,257,14,palette_ui->text,n?s.label[s.slot]:"No selection");
    if(n) {
        property(x,647,"Roughness",10*prop_override(s.slot,0),"%",240,241);
        property(x,687,"Metallic",10*prop_override(s.slot,1),"%",242,243);
    }

    ui_rect(0,bottom,right-2,199,0,palette_ui->panel);
    const char *labels[]={s.grid?"Shapes":"Assets","Console","Profiler","Agents  F4"};
    for(int i=0;i<4;i++) {
        x=17+111*i;
        bold(x,bottom+12,14,i==s.tab?palette_ui->accent:palette_ui->muted,labels[i]);
        if(i==s.tab) ui_rect(x,bottom+39,74,2,0,palette_ui->accent);
        hit(x-4,bottom,99,42,ASSETS+i);
    }
    if(edit) search_button(right-204,bottom+5);
    clipped(466,bottom+13,right-(edit?682:484),13,palette_ui->muted,s.grid && !s.tab?
        "Click or drag a shape to place it.":
        *s.root?s.root:"In-memory sample");
    ui_rect(0,bottom+42,right-2,1,0,palette_ui->line);
    if(!s.tab) tour_mark(ASSETS,0,bottom,right-2,199);
    if(!s.tab && s.grid) {
        palette(right,bottom,edit,saved,n);
    } else if(!s.tab) {
        float card=(right-245)/2;
        for(int column=0;column<2;column++) {
            int i=s.asset_page*2+column;
            if(i>=s.slots) break;
            x=16+column*(card+12);
            float y=bottom+57;
            ui_rect(x,y,card,122,6,palette_ui->tile);
            cube(x+17,y+20,25,i?palette_ui->blue:palette_ui->accent);
            clipped(x+59,y+12,card-70,15,palette_ui->text,s.label[i]);
            SDL_snprintf(buf,sizeof(buf),"SLOT %c   /   GLB",'A'+i);
            mono(x+59,y+36,11,n && i==s.slot?palette_ui->accent:palette_ui->muted,buf);
            button(x+14,y+71,72,35,"+ Add",edit && n<PROP_LIMIT?ADD_A+i:0,true);
            button(x+94,y+71,80,35,"Assign",edit && n?ASSIGN_A+i:0,false);
            button(x+182,y+71,card-195,35,"Import...",saved && edit?IMPORT_A+i:0,false);
        }
        x=right-191;
        button(x,bottom+55,35,31,"<",s.asset_page?ASSET_BACK:0,false);
        SDL_snprintf(buf,sizeof(buf),"%d / %d",s.asset_page+1,(s.slots+1)/2);
        mono(x+59,bottom+64,13,palette_ui->text,buf);
        button(x+133,bottom+55,35,31,">",s.asset_page*2+2<s.slots?ASSET_NEXT:0,false);
        bool space=edit && saved && s.slots<PROP_SLOTS;
        button(x,bottom+94,168,34,"+ Import GLB",space?IMPORT_A+s.slots:0,false);
        button(x,bottom+136,168,35,"+ Forge station",space?FORGE_ADD:0,false);
    } else if(s.tab==1) {
        for(int i=0;i<4;i++) if(*s.log[i]) clipped(19,bottom+59+i*31,right-45,14,i?palette_ui->muted:palette_ui->text,s.log[i]);
    } else {
        const char *metrics[]={"CPU wall","GPU","Simulation","Streaming","Culling","Draw + wait"};
        int at[]={1,4,6,7,8,9};
        for(int i=0;i<6;i++) {
            x=20+i*(right-34)/6;
            label(x,bottom+59,14,palette_ui->muted,metrics[i]);
            SDL_snprintf(buf,sizeof(buf),"%.2f ms",stats[at[i]]/1000.);
            mono(x,bottom+84,16,palette_ui->text,buf);
            ui_rect(x,bottom+117,(right-90)/6,4,2,palette_ui->line);
            ui_rect(x,bottom+117,(right-90)/6*fminf(1,stats[at[i]]/16667.f),4,2,palette_ui->accent);
        }
        SDL_snprintf(buf,sizeof(buf),"p95   CPU %.2f ms    GPU %.2f ms      /      Hitches %d      /      Terrain %d    Canopy %d",
            stats[2]/1000.,stats[5]/1000.,stats[13],stats[10],stats[12]);
        mono(20,bottom+150,13,palette_ui->muted,buf);
    }
    palette_ui=&charcoal;
    ui_rect(0,s.h-30,s.w,30,0,palette_ui->canvas);
    bool recent=SDL_GetTicks()-s.last<4500;
    float credit=footer_credit(s.w-17,s.h-24,13);
    ui_rect(credit-17,s.h-22,1,14,0,palette_ui->line);
    SDL_snprintf(buf,sizeof(buf),"%s    CPU %.2f ms    GPU %.2f ms",s.dirty?"Modified":"Ready",stats[1]/1000.,stats[4]/1000.);
    float metrics=credit-34-ui_measure(UI_MONO,12,buf);
    mono(metrics,s.h-24,12,palette_ui->accent,buf);
    clipped(17,s.h-24,metrics-40,13,recent || s.external?palette_ui->warning:palette_ui->muted,recent?s.log[0]:
        s.external?"Project changed on disk. Reload (Ctrl+O) to review the latest scene and models.":
        edit?"Drag X H Z   Transform     Right click   Place     WASD   Fly     F5   Play     Ctrl+S   Save":
        s.grid?"WASD   Move      E / C   Altitude      Enter   Land or fly      J   Jump      Esc   Stop":
        "WASD   Move      E / C   Altitude      Enter   Land      J   Jump      G   Crate      Esc   Stop");
    palette_ui=body_palette();
    if(s.pending && s.pending!=UPDATE) {
        s.nhits=0;
        ui_rect(0,0,s.w,s.h,0,0x020509bf);
        x=s.w/2-212; float y=s.h/2-96;
        ui_rect(x,y,424,192,9,palette_ui->panel);
        bool replace=s.pending>=IMPORT_A && s.pending<=FORGE_ADD;
        bool append=s.pending==FORGE_ADD || s.pending==IMPORT_A+s.slots;
        if(replace) {
            int slot=s.pending==FORGE_ADD?s.slots:s.pending-IMPORT_A;
            SDL_snprintf(buf,sizeof(buf),append?"Add model to slot %c?":"Replace slot %c in this project?",'A'+slot);
            bold(x+25,y+21,19,palette_ui->text,buf);
            clipped(x+25,y+54,375,14,palette_ui->accent,s.pending==FORGE_ADD?"Forge station.glb":leaf(s.path));
            label(x+25,y+81,13,palette_ui->muted,append?"Saves the asset reference. Use Add to place it.":"Updates all uses now. Undo excludes imports.");
        } else {
            bold(x+25,y+26,20,palette_ui->text,"Discard unsaved changes?");
            label(x+25,y+70,14,palette_ui->muted,"Cancel to return to your scene.");
        }
        button(x+24,y+123,169,42,"Cancel",CANCEL,true);
        button(x+227,y+123,170,42,append?"Add model":replace?"Replace":"Discard",DISCARD,false);
    }
}
bool studio_draw(int w,int h,const int *config,const int *stats,const float *eye) {
    if(!ui_begin(w,h,s.scale)) return false;
    s.nhits=0;
    palette_ui=body_palette();
    tour_mark(0,0,0,0,0);
    fill_outside();
    if(s.welcome) landing();
    else if(s.kind==1) hub();
    else workspace(config,stats,eye);
    if(s.payload) {
        float x=SDL_clamp(s.mx+15,0,s.w-166),y=SDL_clamp(s.my-46,0,s.h-40);
        ui_rect(x,y,162,37,4,palette_ui->selected);
        cube(x+9,y+9,18,palette_ui->accent);
        clipped(x+35,y+8,117,14,palette_ui->text,s.label[s.payload-1]);
    }
    if(board.open) team_draw();
    if(s.guide==99) agent_setup();
    else if(s.guide) tour_draw();
    if(s.settings) settings_draw();
    if(s.searching) search_draw();
    if(s.pending==UPDATE) update_confirm();
    hover_help();
    ui_end();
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
    static const SDL_DialogFileFilter json={"Parallax manifest","json"};
    static const SDL_DialogFileFilter glb={"Binary glTF","glb"};
    waiting=true;
    dialogue=action;
    SDL_ShowOpenFileDialog(chosen,NULL,s.window,(action==OPEN || action==UPDATE)?&json:&glb,1,NULL,false);
}
static void task(int id) {
    char tool[4096];
    const char *base=SDL_GetBasePath();
    const char *py=SDL_getenv("PARALLAX_PYTHON");
    if(!py || !*py) py="python3";
    if(!base || SDL_snprintf(tool,sizeof(tool),"%s../tools/%s.py",base,id==BUILD?"player":"px")>=(int)sizeof(tool)) return;
    const char *args[18]={py,"-I","-B",tool};
    if(id==NEW) {
        if(SDL_snprintf(s.path,sizeof(s.path),"%s/%s",s.directory,s.input)>=(int)sizeof(s.path)) return;
        args[4]="new"; args[5]=s.path; args[6]="--template"; args[7]=s.tempest?"tempest":s.salvage?"salvage":s.circuit?"circuit":s.harbor?"harbor":"blank";
        args[8]="--world"; args[9]=!s.options?"grid":s.region==2?"ember":s.region==1?"rime":"aster";
        args[10]="--look"; args[11]=s.options && s.classic?"classic":"cinematic";
    } else if(id==BUILD) args[4]=s.root;
    else {
        const char *key=SDL_getenv("PARALLAX_UPDATE_KEY"),*home=SDL_getenv("PARALLAX_HOME");
        if(!key || !*key || !home || !*home) {
            notice("Configure PARALLAX_UPDATE_KEY and PARALLAX_HOME before installing a signed local bundle.");
            return;
        }
        args[4]="update"; args[5]="--feed"; args[6]=s.path; args[7]="--home"; args[8]=home;
        args[9]="--public-key"; args[10]=key; args[11]="--apply";
    }
    s.task=SDL_CreateProcess(args,false);
    s.task_id=id;
    if(id==UPDATE) {
        settings_action(UPDATES);
        options_ui.message=s.task?"Checking signature and installing...":"Cannot start the updater. Check Python 3.";
        return;
    }
    notice(s.task?"Working...":"Tool unavailable. Check Python 3.");
}

// The child validates its own staged snapshot. Hold the shared lock from
// Blood's scene check until the child reports success or failure.
void px_approve_build(int current) {
    if(build_lock<0) return;
    if(current && !s.task) task(BUILD);
    else notice("Project changed. Reload before building.");
    if(!s.task) end_build();
}

static int activate(int a) {
    if(!a || waiting || s.task) return 0;
    if(board.open) {
        a=team_action(a);
        if(a!=QUIT) return a;
        // A window close still needs the ordinary unsaved-edit prompt.
    }
    if(s.pending) {
        if(s.pending==UPDATE && a==CONFIRM) { s.pending=0; s.nhits=0; task(UPDATE); return 0; }
        if(a==DISCARD && s.pending!=UPDATE) { int v=s.pending; s.pending=0; return v; }
        if(a==CANCEL || a==QUIT) { s.pending=0; s.nhits=0; }
        return 0;
    }
    if(s.searching || a==SEARCH) {
        a=search_action(a);
        if(!a) return 0;
    }
    if(s.guide==99) {
        if(a==CANCEL || a==QUIT) { s.guide=0; s.nhits=0; }
        else if(a==COPY_MCP) s.copied=copy_mcp()?1:-1;
        if(a!=QUIT) return 0;
    } else if(s.guide) {
        a=tour_action(a);
        if(!a) return 0;
    }
    if(s.settings || (!s.naming && (a==SETTINGS || a==ABOUT || a==UPDATES || a==THEME_MENU))) {
        s.drag=false;
        a=settings_action(a);
        if(a==UPDATE) { choose(UPDATE); return 0; }
        if(a!=QUIT) return 0;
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
    if(s.naming) {
        if(a==OPTIONS) {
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
        else if(a==CONFIRM && *s.input) task(NEW);
        return 0;
    }
    if((a==HOME || a==QUIT || a==RELOAD) && s.dirty) { s.pending=a; return 0; }
    if(a==THEME) {
        theme.light=s.proof=!s.proof;
        if(!theme.override && !store_theme()) notice("Theme changed for this session. Set PARALLAX_HOME to a writable app directory to remember it.");
        return 0;
    }
    if(a==SAMPLES && s.kind==1) { s.samples=!s.samples; s.nhits=0; return 0; }
    if(a==TOUR || a==CONNECT) {
        if(a==TOUR) s.samples=false;
        s.guide=a==CONNECT?99:1; s.nhits=0; s.copied=0; s.drag=false;
        return 0;
    }
    if(a==NEW) {
        s.naming=true; s.nhits=0;
        s.options=s.harbor=s.circuit=s.tempest=s.salvage=s.classic=s.picked_world=false;
        s.region=0;
        *s.input=0;
        *s.log[0]=0;
        SDL_StartTextInput(s.window);
        return 0;
    }
    if(a>=LIBRARY && a<LIBRARY+s.nprojects) {
        if(SDL_snprintf(s.path,sizeof(s.path),"%s/%s",s.directory,s.projects[a-LIBRARY])>=(int)sizeof(s.path)) return 0;
        return PROJECT;
    }
    if(a==PREV || a==NEXT) {
        if(a==NEXT && s.page+6<s.nprojects) s.page+=6;
        if(a==PREV && s.page>=6) s.page-=6;
        return 0;
    }
    if(a==ASSET_BACK || a==ASSET_NEXT) {
        if(a==ASSET_BACK && s.asset_page>0) s.asset_page--;
        if(a==ASSET_NEXT && s.asset_page*2+2<s.slots) s.asset_page++;
        return 0;
    }
    if(a>=HANDLE_X && a<HANDLE_X+3 && !s.mode && s.count>0) {
        int i=a-HANDLE_X;
        s.start_x=s.mx; s.start_y=s.my;
        s.rate_x=s.axis_x[i]; s.rate_y=s.axis_y[i];
        s.drag=s.moved=false; s.offset=0; s.handle=i+1;
        return 0;
    }
    if(a==TEAM_OPEN) {
        if(!*s.root || s.mode || s.kind!=2) { notice("Open a saved project in Edit mode to review changes."); return 0; }
        s.drag=false; s.nhits=0; board.open=true; board.pane=1; team_start(TEAM_REFRESH,0);
        return 0;
    }
    if(a>=ASSETS && a<=PROFILE) { s.tab=a-ASSETS; return 0; }
    if(a==OPEN || (a>=IMPORT_A && a<IMPORT_A+PROP_SLOTS)) { choose(a); return 0; }
    if(a==FORGE_ADD) { s.pending=a; return 0; }
    if(a==BUILD) {
        if(s.mode || build_lock>=0) return 0;
        if(s.external) notice("Reload the updated project before building.");
        else if(s.dirty) notice("Save your scene before building.");
        else {
            build_lock=project_lock(s.root,strlen(s.root),true);
            if(build_lock>=0) return BUILD;
            notice("Project busy. Try Build again.");
        }
        return 0;
    }
    return a;
}
static int file_result(int a,const char *p) {
    if(!*p) return 0;
    if(!copy(s.path,sizeof(s.path),p,strlen(p))) { notice("Path too long."); return 0; }
    if(a==OPEN) {
        const char *f=leaf(s.path);
        if(strcmp(f,"parallax.json") || f==s.path) { notice("Select the project's parallax.json."); return 0; }
        s.path[f-s.path-1]=0;
        return PROJECT;
    }
    if(a==UPDATE) { s.pending=UPDATE; s.nhits=0; return 0; }
    if((a>=IMPORT_A && a<IMPORT_A+PROP_SLOTS)) { s.pending=a; return 0; }
    return a;
}

static int hotkey(const SDL_KeyboardEvent *e) {
    SDL_Keycode k=e->key;
    bool shift=(e->mod&SDL_KMOD_SHIFT)!=0,ctrl=(e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI))!=0;
    if(board.open) {
        if(k==SDLK_ESCAPE || k==SDLK_F4) return CANCEL;
        if(k==SDLK_LEFT || k==SDLK_RIGHT) return k==SDLK_LEFT?TEAM_PREV:TEAM_NEXT;
        if(k==SDLK_PAGEUP || k==SDLK_PAGEDOWN) return k==SDLK_PAGEUP?TEAM_UP:TEAM_DOWN;
        if(k>='1' && k<='3') return TEAM_OLD+(int)k-'1';
        return k==SDLK_R?TEAM_REFRESH:0;
    }
    if(s.searching) return search_key(k,ctrl);
    if(s.settings) return settings_key(k);
    if(s.guide==99) {
        if(k==SDLK_ESCAPE || k==SDLK_F2) return CANCEL;
        return k==SDLK_C?COPY_MCP:0;
    }
    if(s.guide) return tour_key(k);
    if(k==SDLK_ESCAPE) return s.pending || s.naming ? CANCEL : s.mode ? STOP : s.kind==1?QUIT:HOME;
    if(s.pending) return k==SDLK_RETURN && s.pending>=IMPORT_A && s.pending<=FORGE_ADD?DISCARD:0;
    if(s.naming) {
        if(k==SDLK_BACKSPACE && *s.input) s.input[strlen(s.input)-1]=0;
        if(!s.options && (k==SDLK_LEFT || k==SDLK_RIGHT || k==SDLK_TAB)) return OPTIONS;
        if(k==SDLK_TAB) { bool blank=!s.harbor && !s.circuit && !s.salvage && !s.tempest; s.tempest=s.salvage; if(!s.picked_world) s.region=s.tempest?1:0; s.salvage=s.circuit; s.circuit=s.harbor; s.harbor=blank; }
        if(k==SDLK_LEFT || k==SDLK_RIGHT) { s.picked_world=true; s.region=(s.region+(k==SDLK_RIGHT?1:2))%3; }
        if(s.options && k==SDLK_F2) s.classic=!s.classic;
        return k==SDLK_RETURN?CONFIRM:0;
    }
    if(ctrl && !s.mode && k==SDLK_K) return SEARCH;
    if(ctrl && k==SDLK_COMMA) return SETTINGS;
    if(k==SDLK_F12) return THEME;
    if(!s.mode && k==SDLK_F1) return TOUR;
    if(!s.mode && k==SDLK_F2) return CONNECT;
    if(s.kind==1) {
        if(k==SDLK_O) return OPEN;
        if(k==SDLK_N) return NEW;
        if(k==SDLK_RETURN || k==SDLK_KP_ENTER) return s.welcome?ENTER_APP:HARBOR;
        if(s.welcome) return 0;
        if(k>='1' && k<='4') return EXPLORE+(int)k-'1';
        return 0;
    }
    if(k==SDLK_F5) return shift?STOP:s.mode==1?PAUSE:PLAY;
    if(k==SDLK_F4) return TEAM_OPEN;
    if(k==SDLK_F3) return PROFILE;
    if(s.mode) {
        if(k==SDLK_SPACE) return PAUSE;
        if(k==SDLK_RETURN || k==SDLK_J || k==SDLK_G || k==SDLK_U || k==SDLK_M || k==SDLK_R) return (int)k;
        return 0;
    }
    if(k==SDLK_I && !ctrl && s.count) return CHECK_SITE;
    if(k==SDLK_F10 && *s.root) return RECOVER;
    if(k>=SDLK_F6 && k<=SDLK_F9) return 550+(int)(k-SDLK_F6);
    if(ctrl && k==SDLK_S) return SAVE;
    if(ctrl && k==SDLK_O) return RELOAD;
    if((ctrl && k==SDLK_Y) || (shift && k==SDLK_Z)) return 142;
    if(k==SDLK_DELETE) return 'x';
    if(k==SDLK_INSERT) return shift?ADD_B:ADD_A;
    if(k==SDLK_LEFT) return shift?136:128;
    if(k==SDLK_RIGHT) return shift?137:129;
    if(k==SDLK_UP) return shift?138:130;
    if(k==SDLK_DOWN) return shift?139:131;
    if(shift && k==SDLK_1) return 140;
    if(shift && k==SDLK_2) return 141;
    return k>0 && k<127 && strchr("1234[]-+=,.ntxbvz0\t",(int)k)?(int)k:0;
}
static void pointer(float x,float y) {
    int w,h;
    if(SDL_GetWindowSize(s.window,&w,&h) && w>0 && h>0) { s.mx=x*s.w/w; s.my=y*s.h/h; }
    else s.mx=s.my=-1;
}
static bool credit_target(void) {
    return !s.focus_lost && !s.searching && (!s.settings || s.settings==ABOUT) && !s.guide && !s.payload && !s.drag && !s.naming && !s.pending && !board.open &&
           !waiting && !s.task && hovered()==CREDIT;
}
static int click(int button,float *delta) {
    if(button==SDL_BUTTON_LEFT) {
        int action=hovered();
        // Only a matching SDL press and release may launch an external URL.
        if(action) return action==CREDIT?0:activate(action);
    }
    if(s.searching || s.settings || s.guide || s.focus_lost || board.open || s.kind!=2 || s.pending || s.task || waiting) return 0;
    float x=s.mx*s.scale-s.vx,y=s.my*s.scale-s.vy;
    if(x<0 || x>=s.vw || y<0 || y>=s.vh) return 0;
    if(button==SDL_BUTTON_LEFT) s.drag=true;
    if(s.mode) return 0;
    delta[8]=(2*x-s.vw)/s.vh;
    delta[9]=1-2*y/s.vh;
    return button==SDL_BUTTON_RIGHT?132:button==SDL_BUTTON_LEFT?PICK:0;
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
int studio_input(SDL_Window *window,float *delta) {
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
    if(s.task && SDL_WaitProcess(s.task,false,&status)) {
        SDL_DestroyProcess(s.task); s.task=NULL;
        end_build();
        if(s.task_id==UPDATE) {
            options_ui.message=status?"Update failed. Check the bundle and trusted key.":"Verified and installed. The running editor is unchanged.";
        } else if(status) notice(s.task_id==NEW?"Choose a new valid name. The destination must be empty.":"Tool failed. Check the terminal log.");
        else if(s.task_id==NEW) { SDL_StopTextInput(window); return PROJECT; }
        else notice("Player exported to the project's builds directory.");
    }
    SDL_Event e;
    while(SDL_PollEvent(&e)) {
        int a=0;
        if(e.type==SDL_EVENT_KEY_DOWN || e.type==SDL_EVENT_WINDOW_FOCUS_LOST ||
           e.type==SDL_EVENT_WINDOW_HIDDEN || e.type==SDL_EVENT_WINDOW_MINIMIZED || e.type==SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED ||
           e.type==SDL_EVENT_WINDOW_MOUSE_LEAVE || e.type==SDL_EVENT_WINDOW_RESIZED ||
           e.type==SDL_EVENT_DROP_FILE || e.type==SDL_EVENT_WINDOW_CLOSE_REQUESTED ||
           e.type==SDL_EVENT_QUIT) s.credit_pressed=false;
        if(s.payload) {
            // Drag is purely visual until release. Cancellation never touches history.
            if(e.type==SDL_EVENT_MOUSE_MOTION) { pointer(e.motion.x,e.motion.y); continue; }
            if(e.type==SDL_EVENT_MOUSE_BUTTON_UP && e.button.button==SDL_BUTTON_LEFT) {
                int slot=s.payload-1;
                s.payload=0;
                pointer(e.button.x,e.button.y);
                float x=s.mx*s.scale-s.vx,y=s.my*s.scale-s.vy;
                if(hovered()==ADD_A+slot) return ADD_A+slot;
                if(x>=0 && x<s.vw && y>=0 && y<s.vh) {
                    delta[8]=(2*x-s.vw)/s.vh;
                    delta[9]=1-2*y/s.vh;
                    return 532+slot;
                }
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
                float shift=dx*s.rate_x+dy*s.rate_y;
                int step=SDL_GetModState()&SDL_KMOD_SHIFT?5:1;
                int amount=s.moved?(int)roundf(SDL_clamp(shift,-4000.f,4000.f)/step)*step:step;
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
        case SDL_EVENT_QUIT: case SDL_EVENT_WINDOW_CLOSE_REQUESTED: a=activate(QUIT); break;
        case SDL_EVENT_WINDOW_FOCUS_LOST: s.focus_lost=true; s.drag=false; memset(delta,0,10*sizeof(float)); break;
        case SDL_EVENT_WINDOW_FOCUS_GAINED: s.focus_lost=false; break;
        case SDL_EVENT_DROP_FILE:
            if(!s.searching && !s.settings && !s.guide && !board.open && !s.task && !s.naming && !waiting && !s.pending && e.drop.data &&
               (s.kind==1 || (!s.mode && *s.root)))
                a=file_result(s.kind==1?OPEN:IMPORT_A+s.slot,e.drop.data);
            break;
        case SDL_EVENT_MOUSE_MOTION:
            s.hint_since=SDL_GetTicks();
            pointer(e.motion.x,e.motion.y);
            if(s.credit_pressed && !credit_target()) s.credit_pressed=false;
            if(s.drag && !s.settings && !s.guide && !s.pending) {
                float gain=s.mode?1.f:editor_sensitivity();
                delta[0]+=e.motion.xrel*gain;
                delta[1]+=e.motion.yrel*gain*(!s.mode && editor_invert()?-1.f:1.f);
            }
            break;
        case SDL_EVENT_MOUSE_BUTTON_DOWN:
            pointer(e.button.x,e.button.y);
            s.credit_pressed=e.button.button==SDL_BUTTON_LEFT && credit_target();
            if(!s.credit_pressed && !s.focus_lost) a=click(e.button.button,delta);
            if(s.grid && a>=ADD_A && a<ADD_A+PROP_SLOTS) {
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
            break;
        case SDL_EVENT_MOUSE_WHEEL:
            if(s.searching) { search_action(e.wheel.y<0?SEARCH_DOWN:SEARCH_UP); break; }
            if(s.settings || s.guide || s.naming || s.pending) break;
            if(board.open) { team_action(e.wheel.y<0?TEAM_DOWN:TEAM_UP); break; }
            if(s.mx<232) s.scroll+=e.wheel.y<0?1:-1;
            break;
        case SDL_EVENT_TEXT_INPUT:
            if(s.searching) { search_input(e.text.text); break; }
            if(s.naming && !s.task) for(const char *p=e.text.text;*p;p++) {
                size_t n=strlen(s.input);
                if(n+1<sizeof(s.input) && (SDL_isalpha((unsigned char)*p) ||
                   (n && (SDL_isdigit((unsigned char)*p) || *p=='_')))) {
                    s.input[n]=*p; s.input[n+1]=0;
                }
            }
            break;
        case SDL_EVENT_KEY_DOWN:
            if(!s.task && !waiting && (!e.key.repeat || e.key.key==SDLK_BACKSPACE ||
               (e.key.key>=SDLK_RIGHT && e.key.key<=SDLK_UP))) a=activate(hotkey(&e.key));
            break;
        }
        if(a) return a;
    }
    if(!s.searching && !s.settings && !s.guide && !s.payload && !s.handle && !board.open && s.kind==2 && !s.focus_lost && !s.pending && !waiting && !s.task) {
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

bool game_at_rest(void) { return *s.game && s.progress[4]!=0 && !s.pending; }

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
