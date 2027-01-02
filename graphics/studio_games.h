// A person's own games in the Hub: picture, date, one name, and a menu to
// rename a game, copy it or move it to the system's trash.
enum { SHOT_W=436, SHOT_H=280, OWN_LIMIT=128 };
#define SHOT_FILE ".parallax-picture.png"
static SDL_Time changed[OWN_LIMIT];
static struct { GLuint image; bool tried; } shots[OWN_LIMIT];

// One name per game: its folder, as agents and files know it, without the
// underscores that stand for spaces.
static void shown_name(char *out,size_t cap,const char *folder) {
    SDL_strlcpy(out,folder,cap);
    for(char *p=out;*p;p++) if(*p=='_') *p=' ';
}
static void forget_shots(void) {
    for(int i=0;i<OWN_LIMIT;i++) if(shots[i].image) glDeleteTextures(1,&shots[i].image);
    memset(shots,0,sizeof shots);
}
static SDL_Time file_time(const char *folder,const char *name) {
    char path[4400];
    SDL_PathInfo info;
    return SDL_snprintf(path,sizeof path,"%s/%s",folder,name)<(int)sizeof path &&
           SDL_GetPathInfo(path,&info) && info.type==SDL_PATHTYPE_FILE?info.modify_time:0;
}
// When the game itself last changed: its list of files or one of its levels.
static SDL_Time game_time(const char *folder) {
    SDL_Time last=file_time(folder,"parallax.json");
    int n=0;
    char **levels=SDL_GlobDirectory(folder,"*.pxs",0,&n);
    for(int i=0;levels && i<n;i++) last=SDL_max(last,file_time(folder,levels[i]));
    SDL_free(levels);
    return last;
}
// A game that only agents have touched has no picture, or an old one. While the
// Hub is open a second Parallax draws them without a window, one at a time.
static SDL_Process *painter;
static int painting,painted;
static void shot_paths(int i,char *path,char *part,size_t cap) {
    SDL_snprintf(path,cap,"%s/%s/%s",s.directory,s.projects[i],SHOT_FILE);
    SDL_snprintf(part,cap,"%s/%s/.parallax-picture-part.png",s.directory,s.projects[i]);
}
static void stop_painter(void) {
    if(!painter) return;
    char path[4400],part[4400];
    SDL_KillProcess(painter,true);
    SDL_WaitProcess(painter,true,NULL);
    SDL_DestroyProcess(painter);
    painter=NULL;
    shot_paths(painting,path,part,sizeof path);
    SDL_RemovePath(part);
}
#if defined(__linux__)
static void paint_shots(void) {
    char path[4400],part[4400],folder[4300],program[4200];
    if(painter) {
        int code=1;
        if(!SDL_WaitProcess(painter,false,&code)) return;
        SDL_DestroyProcess(painter);
        painter=NULL;
        shot_paths(painting,path,part,sizeof path);
        if(code || !SDL_RenamePath(part,path)) SDL_RemovePath(part);
        if(shots[painting].image) glDeleteTextures(1,&shots[painting].image);
        shots[painting].image=0; shots[painting].tried=false;
    }
    const char *base=SDL_GetBasePath();
    SDL_PathInfo info;
    if(s.task || s.naming || !base || SDL_snprintf(program,sizeof program,"%sparallax",base)>=(int)sizeof program || !SDL_GetPathInfo(program,&info)) return;
    while(!painter && painted<SDL_min(s.nprojects,24)) {
        painting=painted++;
        SDL_snprintf(folder,sizeof folder,"%s/%s",s.directory,s.projects[painting]);
        if(file_time(folder,SHOT_FILE)>=changed[painting]) continue;
        shot_paths(painting,path,part,sizeof path);
        const char *args[]={program,"--play-project",folder,"--shot","wide","--game-light","--size","872x560","--capture",part,NULL};
        SDL_Environment *env=SDL_CreateEnvironment(true);
        SDL_PropertiesID make=SDL_CreateProperties();
        SDL_SetEnvironmentVariable(env,"SDL_VIDEODRIVER","offscreen",true);
        SDL_SetEnvironmentVariable(env,"SDL_VIDEO_DRIVER","offscreen",true);
        SDL_SetEnvironmentVariable(env,"SDL_AUDIO_DRIVER","dummy",true);
        SDL_SetPointerProperty(make,SDL_PROP_PROCESS_CREATE_ARGS_POINTER,(void *)args);
        SDL_SetPointerProperty(make,SDL_PROP_PROCESS_CREATE_ENVIRONMENT_POINTER,env);
        SDL_SetNumberProperty(make,SDL_PROP_PROCESS_CREATE_STDOUT_NUMBER,SDL_PROCESS_STDIO_NULL);
        SDL_SetNumberProperty(make,SDL_PROP_PROCESS_CREATE_STDERR_NUMBER,SDL_PROCESS_STDIO_NULL);
        painter=SDL_CreateProcessWithProperties(make);
        SDL_DestroyProperties(make);
        SDL_DestroyEnvironment(env);
    }
}
#else
static void paint_shots(void) { (void)painted; }
#endif
typedef struct { char name[128]; SDL_Time when; } OwnGame;
static int newest(const void *a,const void *b) {
    const OwnGame *x=a,*y=b;
    return x->when==y->when?SDL_strcasecmp(x->name,y->name):x->when<y->when?1:-1;
}
static void list_games(void) {
    static OwnGame found[OWN_LIMIT];
    stop_painter();
    painted=0;
    forget_shots();
    s.nprojects=0;
    SDL_EnumerateDirectory(s.directory,collect,NULL);
    for(int i=0;i<s.nprojects;i++) {
        char folder[4300];
        SDL_strlcpy(found[i].name,s.projects[i],sizeof found[i].name);
        SDL_snprintf(folder,sizeof folder,"%s/%s",s.directory,s.projects[i]);
        found[i].when=game_time(folder);
    }
    qsort(found,(size_t)s.nprojects,sizeof found[0],newest);
    for(int i=0;i<s.nprojects;i++) {
        SDL_strlcpy(s.projects[i],found[i].name,sizeof s.projects[i]);
        shown_name(game_names[i],sizeof game_names[i],found[i].name);
        changed[i]=found[i].when;
    }
    if(s.page>=s.nprojects) s.page=0;
}
static void when_text(char *out,size_t cap,SDL_Time when) {
    static const char *months[]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
    SDL_DateTime then,today,before;
    SDL_Time now;
    *out=0;
    if(!when || !SDL_GetCurrentTime(&now) || !SDL_TimeToDateTime(when,&then,true) || !SDL_TimeToDateTime(now,&today,true) ||
       !SDL_TimeToDateTime(now-SDL_SECONDS_TO_NS(86400),&before,true)) return;
    if(then.year==today.year && then.month==today.month && then.day==today.day)
        SDL_snprintf(out,cap,"Today  %02d:%02d",then.hour,then.minute);
    else if(then.year==before.year && then.month==before.month && then.day==before.day) SDL_strlcpy(out,"Yesterday",cap);
    else if(then.month>=1 && then.month<=12) {
        if(then.year==today.year) SDL_snprintf(out,cap,"%d %s",then.day,months[then.month-1]);
        else SDL_snprintf(out,cap,"%d %s %d",then.day,months[then.month-1],then.year);
    }
}

// The picture is what the editor showed when the game was last saved, so it
// costs nothing to make. It lies in the project and moves with it.
static void shot_when_opened(void) {
    size_t n=strlen(s.directory);
    bool own=*s.root && !s.external && !strncmp(s.root,s.directory,n) && s.root[n]=='/';
    shot_due=own && file_time(s.root,SHOT_FILE)<game_time(s.root)?45:own?0:-1;
}
static void keep_shot(void) {
    GLint v[4];
    if(shot_due<=0 || s.mode || --shot_due) return;
    glGetIntegerv(GL_VIEWPORT,v);
    if(v[2]<SHOT_W || v[3]<SHOT_H) return;
    // The middle of the view, in the shape of a card.
    int w=SDL_min(v[2],v[3]*SHOT_W/SHOT_H),h=SDL_min(v[3],w*SHOT_H/SHOT_W);
    unsigned char *all=SDL_malloc((size_t)w*(size_t)h*4),*small=SDL_malloc(SHOT_W*SHOT_H*4);
    char path[4300],part[4300];
    SDL_snprintf(path,sizeof path,"%s/%s",s.root,SHOT_FILE);
    SDL_snprintf(part,sizeof part,"%s/.parallax-picture-part.png",s.root);
    if(all && small) {
        glReadPixels(v[0]+(v[2]-w)/2,v[1]+(v[3]-h)/2,w,h,GL_RGBA,GL_UNSIGNED_BYTE,all);
        for(int y=0;y<SHOT_H;y++) for(int x=0;x<SHOT_W;x++) {
            int x0=x*w/SHOT_W,x1=SDL_max(x0+1,(x+1)*w/SHOT_W),y0=y*h/SHOT_H,y1=SDL_max(y0+1,(y+1)*h/SHOT_H),sum[3]={0};
            for(int b=y0;b<y1;b++) for(int a=x0;a<x1;a++) for(int c=0;c<3;c++) sum[c]+=all[(b*w+a)*4+c];
            unsigned char *to=small+((SHOT_H-1-y)*SHOT_W+x)*4; // OpenGL starts at the bottom
            for(int c=0;c<3;c++) to[c]=(unsigned char)(sum[c]/((x1-x0)*(y1-y0)));
            to[3]=255;
        }
        SDL_Surface *image=SDL_CreateSurfaceFrom(SHOT_W,SHOT_H,SDL_PIXELFORMAT_RGBA32,small,SHOT_W*4);
        if(image && (!SDL_SavePNG(image,part) || !SDL_RenamePath(part,path))) SDL_RemovePath(part);
        SDL_DestroySurface(image);
    }
    SDL_free(all); SDL_free(small);
}

static void game_card(int i,float x,float y,float w,float h) {
    char path[4400],when[32];
    bool dots=inside(x+w-45,y+10,34,30);
    bool over=!s.task && !dots && inside(x,y,w,h),large=w>=480 && h>=380;
    if(!shots[i].tried) {
        shots[i].tried=true;
        SDL_snprintf(path,sizeof path,"%s/%s/%s",s.directory,s.projects[i],SHOT_FILE);
        shots[i].image=read_picture(path,SHOT_W,SHOT_H);
        if(!shots[i].image) shots[i].image=read_picture(path,SHOT_W*2,SHOT_H*2); // from paint_shots()
    }
    float view=h-(large?96:58),corner=large?14:9;
    horizon_panel(x,y,w,h,corner);
    if(shots[i].image) {
        // ui_part expects a 16:9 source. Take the central strip of the
        // saved 436:280 image, preserving both its aspect and its identity.
        float span=(float)SHOT_W/SHOT_H*9/16;
        ui_part(shots[i].image,x+2,y+2,w-4,view-2,0,(1-span)/2,1,span);
    } else {
        float r=large?68:26;
        ui_rect(x+2,y+2,w-4,view-3,corner,0x151920ff);
        cube(x+(w-r)/2,y+(view-r)/2,r,charcoal.muted);
        if(large) label(x+w/2-70,y+view/2+57,15,charcoal.muted,"No project preview");
    }
    ui_rect(x+2,y+view,w-4,1,0,palette_ui->line);
    when_text(when,sizeof when,changed[i]);
    float pad=large?24:14,title=large?25:16,avail=w-pad*2-(large?194:0);
    float ty=y+view+(large?15:7);
    if(ui_measure(UI_BOLD,title,game_names[i])<=avail) bold(x+pad,ty,title,palette_ui->text,game_names[i]);
    else clipped(x+pad,ty,avail,title,palette_ui->text,game_names[i]);
    label(x+pad,y+view+(large?54:32),large?15:13,palette_ui->muted,*when?when:"Local project");
    if(large) {
        ui_rect(x+18,y+view-48,112,31,10,0x0c0c0de8);
        bold(x+30,y+view-42,14,charcoal.text,"Local project");
        home_action(x+w-202,y+view+24,178,48,"Open project",over);
    }
    ui_outline(x,y,w,h,corner,over?2:1,over?palette_ui->accent:palette_ui->line);
    hit(x,y,w,h,s.task?0:LIBRARY+i);
    palette_ui=&charcoal;
    horizon_key(x+w-45,y+10,34,30,dots,horizon_down(dots),false);
    for(int k=0;k<3;k++) ui_rect(x+w-36+k*6.5f,y+23.5f,3,3,1.5f,charcoal.text);
    hit(x+w-45,y+10,34,30,s.task?0:GAME_MENU+i);
    palette_ui=body_palette();
}
static bool has_trash(void) {
#if defined(__linux__)
    return true;
#else
    return false;
#endif
}
static int game_rows(MenuRow *r) {
    int n=0;
    bool idle=!s.task;
    r[n++]=(MenuRow){LIBRARY+s.own,"Open","Go on where you stopped.",idle,false};
    r[n++]=(MenuRow){RENAME_GAME,"Rename...","The folder gets the new name too. Agents use that name.",idle,false};
    r[n++]=(MenuRow){COPY_GAME,"Make a copy...","A second game to try things in. This one stays as it is.",idle,false};
    if(has_trash()) r[n++]=(MenuRow){TRASH_GAME,"Move to the trash...","You can take it back from the trash of your system.",idle,false};
    return n;
}
static void game_dialog(void) {
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040406ce);
    char line[220];
    bool trash=s.asking==TRASH_GAME;
    float w=514,h=trash?210:262,x=(s.w-w)/2,y=(s.h-h)/2;
    horizon_panel(x,y,w,h,14);
    SDL_snprintf(line,sizeof line,"%s \"%s\"%s",trash?"Move":s.asking==COPY_GAME?"Copy":"Rename",game_names[s.own],trash?" to the trash?":"");
    clipped(x+28,y+23,w-56,21,palette_ui->text,line);
    if(trash) label(x+28,y+66,14,palette_ui->muted,"The whole folder goes there. You can take it back from the trash.");
    else {
        char typed[64];
        shown_name(typed,sizeof typed,s.input);
        mono(x+28,y+70,13,palette_ui->muted,"NAME");
        horizon_well(x+28,y+93,458,43,true);
        mono(x+43,y+104,15,charcoal.text,typed);
        ui_rect(x+42+ui_measure(UI_MONO,15,typed),y+103,1,22,0,charcoal.text);
    }
    const char *issue=s.name_issue?s.name_issue:*s.log[0]?s.log[0]:NULL;
    clipped(x+28,y+h-104,458,13,issue?palette_ui->warning:palette_ui->muted,issue?issue:trash?"":
        s.asking==COPY_GAME?"Copies what is saved, without exports and history.":
        !*s.input?"Type a new name (up to 35 characters). Esc keeps the original.":
        "Ctrl+Backspace clears the name. Agents use the new folder name.");
    button(x+w-344,y+h-66,130,41,"Cancel",CANCEL,false);
    if(trash) {
        button(x+w-204,y+h-66,176,41,s.task?"Moving...":"Move to the trash",s.task?0:CONFIRM,false);
        if(!s.task) ui_outline(x+w-204,y+h-66,176,41,14,1.5f,palette_ui->accent);
    } else button(x+w-204,y+h-66,176,41,s.asking==COPY_GAME?(s.task?"Copying...":"Make a copy"):"Rename",
                  *s.input && !s.name_issue && !s.task?CONFIRM:0,true);
}
static void game_ask(int what) {
    if(s.own<0 || s.own>=s.nprojects) return;
    s.asking=what; s.naming=true; s.nhits=0;
    *s.log[0]=0; *s.input=0; s.name_issue=NULL;
    // Agent-created folder names can be 127 bytes. Never put a shortened
    // version in Rename, where pressing Enter would change the actual path.
    const char *old=s.projects[s.own];
    bool simple=SDL_isalpha((unsigned char)*old) && strspn(old,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")==strlen(old);
    if(what==RENAME_GAME && simple && strlen(old)<sizeof s.input) SDL_strlcpy(s.input,old,sizeof s.input);
    if(what==COPY_GAME && simple) {
        char base[sizeof s.input-3];
        SDL_strlcpy(base,s.projects[s.own],sizeof base-5);
        SDL_strlcat(base,"_copy",sizeof base);
        (void)free_name(s.input,sizeof s.input,base);
    }
    if(what!=TRASH_GAME) SDL_StartTextInput(s.window);
}
static void game_asked(void) {
    s.asking=0; s.naming=false; s.nhits=0;
    SDL_StopTextInput(s.window);
}
// Both folders of a rename or a copy. False when the new name is taken.
static bool game_paths(char *from,char *to,size_t cap) {
    SDL_PathInfo info;
    if(SDL_snprintf(from,cap,"%s/%s",s.directory,s.projects[s.own])>=(int)cap ||
       SDL_snprintf(to,cap,"%s/%s",s.directory,s.input)>=(int)cap) { notice("That path is too long."); return false; }
    if(s.asking!=TRASH_GAME && SDL_GetPathInfo(to,&info)) { notice("There is already a game with this name."); return false; }
    return true;
}
static void game_answer(int a) {
    static char from[4096],to[4096];
    char name[64],line[160];
    if(a==CANCEL || a==QUIT) { *s.log[0]=0; game_asked(); return; }
    if(a!=CONFIRM || s.task || (s.asking!=TRASH_GAME && (!*s.input || s.name_issue))) return;
    if(s.asking==RENAME_GAME && !strcmp(s.input,s.projects[s.own])) { game_asked(); return; }
    if(!game_paths(from,to,sizeof from)) return;
    // An agent or a second window may be writing to it.
    int lock=px_project_lock(from,strlen(from));
    stop_painter(); // it may be reading this folder
    if(lock<0) { notice("Another program is working on this game. Try again in a moment."); return; }
    if(s.asking==RENAME_GAME) {
        bool done=SDL_RenamePath(from,to);
        px_project_unlock(lock);
        if(!done) { notice("The folder could not be renamed."); return; }
        shown_name(name,sizeof name,s.input);
        SDL_snprintf(line,sizeof line,"Renamed to %s.",name);
        game_asked(); list_games(); notice(line);
        return;
    }
    px_project_unlock(lock);
    if(s.asking==COPY_GAME) { SDL_strlcpy(s.path,to,sizeof s.path); task(COPY_GAME); return; }
    const char *args[]={"gio","trash",from,NULL};
    s.task=SDL_CreateProcess(args,false);
    s.task_id=TRASH_GAME;
    notice(s.task?"Moving...":"This system has no trash that Parallax can use. Nothing was deleted.");
}
static void game_done(int status) {
    bool copied=s.task_id==COPY_GAME;
    if(status) { notice(copied?"The copy failed. Nothing was changed.":"The game could not be moved to the trash. Nothing was deleted."); return; }
    game_asked(); list_games();
    notice(copied?"The copy is ready.":"Moved to the trash.");
}
