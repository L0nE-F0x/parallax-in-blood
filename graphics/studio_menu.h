// Three small menus keep the frame calm: the project, export, and the view.
// Each line runs an ordinary action code, so shortcuts, search and the tour
// reach the same thing.
enum { MENU_PROJECT=3300, MENU_EXPORT, MENU_VIEW, MENU_CLOSE, MENU_UP, MENU_DOWN, MENU_RUN };
typedef struct { int action; const char *title,*what; bool on,ticked; } MenuRow;
enum { ICON_UNDO, ICON_REDO, ICON_PAUSE, ICON_STOP, ICON_HELP, ICON_GEAR, ICON_GROW, ICON_DOWN };

static void icon(int kind,float x,float y,unsigned c) { // the centre
    if(kind==ICON_UNDO || kind==ICON_REDO) {
        float side=kind==ICON_UNDO?1:-1;
        float px=0,py=0;
        for(int i=0;i<=9;i++) {
            float a=-2.5f+i*.44f,xx=x+side*(1+6.2f*cosf(a)),yy=y+1+6.2f*sinf(a);
            if(i) ui_line(px,py,xx,yy,1.9f,c);
            px=xx; py=yy;
        }
        float tx=x-side*4,ty=y-2.8f;
        ui_triangle(tx-side*5,ty+3.4f,tx+side*2.6f,ty+3.8f,tx-side*3.4f,ty-4.6f,c);
    } else if(kind==ICON_PAUSE) { ui_rect(x-6,y-6,4,12,1,c); ui_rect(x+2,y-6,4,12,1,c); }
    else if(kind==ICON_STOP) ui_rect(x-6,y-6,12,12,2,c);
    else if(kind==ICON_HELP) bold(x-ui_measure(UI_BOLD,16,"?")*.5f,y-10,16,c,"?");
    else if(kind==ICON_GEAR) {
        ui_outline(x-5.5f,y-5.5f,11,11,5.5f,2.2f,c);
        for(int i=0;i<8;i++) {
            float a=i*.7853982f,u=cosf(a),v=sinf(a);
            ui_line(x+u*6,y+v*6,x+u*8.4f,y+v*8.4f,2.6f,c);
        }
    } else if(kind==ICON_GROW) {
        for(int i=0;i<4;i++) {
            float u=i&1?1:-1,v=i&2?1:-1;
            ui_line(x+u*7,y+v*6,x+u*7,y+v*2,1.7f,c);
            ui_line(x+u*7,y+v*6,x+u*3,y+v*6,1.7f,c);
        }
    } else { ui_line(x-4,y-2,x,y+2,1.8f,c); ui_line(x,y+2,x+4,y-2,1.8f,c); }
}
static void icon_button(int kind,float x,float y,float w,int action,bool enabled) {
    bool over=enabled && inside(x,y,w,34),down=horizon_down(over);
    if(!enabled && inside(x,y,w,34)) s.disabled=action;
    bool active=(kind==ICON_GEAR && s.settings) || (kind==ICON_HELP && s.guide==KEYS_PAGE);
    if(active || over || kind==ICON_GEAR || kind==ICON_PAUSE || kind==ICON_STOP)
        horizon_key(x,y,w,34,over,down,active);
    unsigned ink=!enabled?palette_ui->disabled:over || active?palette_ui->text:
        palette_ui==&charcoal?0xdde3eaff:palette_ui->muted;
    icon(kind,x+w/2,y+17+down,ink);
    hit(x,y,w,34,enabled?action:0);
}
// A button that opens a menu below itself.
static void menu_button(float x,float y,float w,float h,const char *title,int menu,bool enabled) {
    bool over=enabled && inside(x,y,w,h),open=s.menu==menu;
    const StudioPalette *before=palette_ui;
    if(menu==MENU_VIEW) palette_ui=&charcoal;
    bool down=horizon_down(over);
    if(open || over || menu!=MENU_PROJECT) horizon_key(x,y,w,h,over,down,open);
    unsigned c=enabled?palette_ui->text:palette_ui->disabled;
    if(menu==MENU_PROJECT) clipped(x+10,y+(h-16)/2-2+down,w-34,16,c,title);
    else bold(x+12,y+(h-13)/2-1+down,13,c,title);
    float cy=y+h/2+down+(open?2:-2);
    unsigned arrow=!enabled?palette_ui->disabled:menu==MENU_VIEW?0xff9281ff:palette_ui->muted;
    ui_line(x+w-18,cy,x+w-14,cy+(open?-4:4),1.6f,arrow);
    ui_line(x+w-14,cy+(open?-4:4),x+w-10,cy,1.6f,arrow);
    palette_ui=before;
    hit(x,y,w,h,enabled?menu:0);
    s.menu_x[menu-MENU_PROJECT]=x; s.menu_y[menu-MENU_PROJECT]=y+h+4;
}
// The head of the Outliner says which level this is, and opens the list.
static void levels_head(float left,bool edit,float ox,float oy) {
    float w=left-16;
    bool on=edit && *s.root,over=on && inside(ox+8,oy+99,w,50);
    if(over || s.menu==MENU_LEVELS) horizon_key(ox+8,oy+99,w,50,over,horizon_down(over),s.menu==MENU_LEVELS);
    cube(ox+17,oy+115,20,palette_ui->muted);
    char where[48]="1 metre steps";
    if(levels.n) SDL_snprintf(where,sizeof where,"Level %d of %d",levels.at+1,levels.n);
    if(levels.n && far_world.count) SDL_snprintf(where,sizeof where,"Level %d of %d, world + %d",levels.at+1,levels.n,far_world.count);
    else if(far_world.count) SDL_snprintf(where,sizeof where,"+ %d in the large world",far_world.count);
    clipped(ox+48,oy+105,left-82,15,palette_ui->text,levels.n?levels.name[levels.at]:"Your level");
    label(ox+48,oy+127,13,palette_ui->muted,where);
    if(!on) return;
    icon(ICON_DOWN,ox+left-26,oy+124,palette_ui->muted);
    hit(ox+8,oy+99,w,50,MENU_LEVELS);
    s.menu_x[3]=ox+8; s.menu_y[3]=oy+153;
}
static int level_rows(MenuRow *r,bool idle) {
    int n=0;
    for(int i=0;i<levels.n;i++) r[n++]=(MenuRow){LEVEL_OPEN+i,levels.row[i],"",idle,i==levels.at};
    r[n++]=(MenuRow){LEVELS_PAGE,levels.n?"Add or arrange levels":"Add a level","",idle,false};
    if(levels.n) r[n++]=(MenuRow){PLAY_START,"Play from the start","",idle,false};
    return n;
}

enum { MENU_ROWS=16 };
_Static_assert(LEVEL_MOST+2<=MENU_ROWS,"a full list of levels fits the menu");
// Something that is selected is locked.
static bool held_fast(void) {
    for(int i=0;i<s.count;i++) if(s.nodes[i].locked && (s.nodes[i].active || (!s.none && i==s.selected))) return true;
    return false;
}
// The right click menu. Its first line moves what was selected before, so that
// an object below the mouse, such as a floor, is no obstacle.
static int here_rows(MenuRow *r,bool idle) {
    int n=0;
    bool one=s.nactive==1 && !s.none && s.count>0,any=one || s.nactive>1;
    if(s.here_view) {
        r[n++]=(MenuRow){132,s.moves,"",idle && s.here && strcmp(s.moves,"Move here"),false};
        r[n++]=(MenuRow){NODES_PASTE_HERE,"Paste here","",idle && s.here && s.clip,false};
    }
    if(far_on()) {
        r[n++]=(MenuRow){'n',"Duplicate","",idle,false};
        r[n++]=(MenuRow){'b',"Go to it","",idle,false};
        r[n++]=(MenuRow){PLANTS_PAGE,"Plant more like this","",idle,false};
        r[n++]=(MenuRow){'x',"Remove","",idle,false};
    } else if(any) {
        r[n++]=(MenuRow){'n',"Duplicate","",idle && s.count+s.nactive<=PROP_LIMIT,false};
        r[n++]=(MenuRow){NODES_COPY,"Copy","",idle,false};
        r[n++]=(MenuRow){'b',"Go to it","",idle,false};
        if(one) r[n++]=(MenuRow){RENAME_NODE,"Rename","",idle,false};
        r[n++]=(MenuRow){GROUP_NODES,"Group...","",idle,false};
        if(one) {
            const SceneNode *item=&s.nodes[s.selected];
            r[n++]=(MenuRow){HIDE_OBJECT+s.selected,item->hidden?"Show":"Hide","",idle,false};
            r[n++]=(MenuRow){LOCK_OBJECT+s.selected,item->locked?"Unlock":"Lock","",idle,false};
        }
        r[n++]=(MenuRow){'x',"Remove","",idle && !held_fast(),false};
    } else r[n++]=(MenuRow){SELECT_ALL,"Select everything","",idle && s.count,false};
    return n;
}
// What a shape in the tray can do.
static int shape_rows(MenuRow *r) {
    static char use[72];
    int n=0,i=s.menu_slot;
    ShelfTile t;
    px_shelf_tile(&s.shelf,i,&t);
    bool one=s.nactive==1 && !s.none && s.count>0;
    if(one) SDL_snprintf(use,sizeof use,"Use it on %s",*s.nodes[s.selected].name?s.nodes[s.selected].name:"the selected object");
    r[n++]=(MenuRow){t.add,"Add to the scene",t.add?"You can also drag the picture there.":"Scene limit reached (128 placements).",t.add!=0,false};
    r[n++]=(MenuRow){t.assign,one?use:"Use it on an object",!one?"Select one object first.":
        held_fast()?"Unlock the selected object first.":t.active?"This object already uses this model.":"Only this object changes its shape.",t.assign!=0,false};
    r[n++]=(MenuRow){t.file,"Replace the file...",s.external?"Reload the changed project first.":
        !*s.root?"Save a project first.":"Every object with this shape changes, in all levels.",t.file!=0,false};
    return n;
}
static bool is_menu(int a) { return (a>=MENU_PROJECT && a<=MENU_VIEW) || a==MENU_LEVELS || a==MENU_HERE || a==MENU_SHAPE || a==MENU_GAME; }
static bool menu_lines(void) { return s.menu==MENU_LEVELS || s.menu==MENU_HERE; } // one line for each entry
// Blood computes each framing from this project. Remember the actual pose
// after a preset command instead of predicting it from a particular asset.
static struct { int pending,active,level; float eye[5]; } camera_choice;
static void menu_command(int action) {
    if(action>=550 && action<=553 && s.kind==2 && !s.mode) camera_choice.pending=action;
    if(action==HOME || action==QUIT || action==RELOAD) camera_choice.pending=camera_choice.active=0;
}
static void menu_camera(const float *eye) {
    if(s.mode || !eye) return; // playback uses a temporary camera
    if(camera_choice.pending) {
        camera_choice.active=camera_choice.pending;
        camera_choice.pending=0;
        camera_choice.level=levels.at;
        memcpy(camera_choice.eye,eye,sizeof camera_choice.eye);
    } else if(camera_choice.active && (camera_choice.level!=levels.at || memcmp(camera_choice.eye,eye,sizeof camera_choice.eye)))
        camera_choice.active=0;
}
static int game_rows(MenuRow *r);
static int menu_rows(MenuRow *r) {
    int n=0;
    bool saved=*s.root!=0,idle=!s.mode;
    if(s.menu==MENU_LEVELS) return level_rows(r,idle && saved);
    if(s.menu==MENU_HERE) return here_rows(r,idle);
    if(s.menu==MENU_SHAPE) return shape_rows(r);
    if(s.menu==MENU_GAME) return game_rows(r);
    if(s.menu==MENU_PROJECT) {
        r[n++]=(MenuRow){SAVE,"Save",s.external?"The project changed. Review it with Reload first.":
            "Write the scene to its project folder.",idle && saved && !s.external,false};
        r[n++]=(MenuRow){RELOAD,"Reload from disk",s.dirty?"Review how to combine your edits with the saved scene.":
            "Read the latest scene and models.",idle && saved,false};
        r[n++]=(MenuRow){FOLLOW_EDITS,s.following?"Stop following saved edits":"Follow saved edits",
            "Watch updates from other editors and agents.",idle && saved,s.following!=0};
        r[n++]=(MenuRow){TEAM_OPEN,"Review agent edits","Compare what an agent proposes with your scene.",idle && saved,false};
        if(sheet.on) r[n++]=(MenuRow){REVIEW_OPEN,"Inspect replay...","Review damage in a JSON recording, hit by hit.",idle && saved,false};
        r[n++]=(MenuRow){HOME,"All projects","Back to the Hub.",true,false};
        if(draft_ready()) {
            r[n++]=(MenuRow){RECOVER,"Recover draft","Restore unsaved changes for review before saving.",true,false};
            r[n++]=(MenuRow){COMBINE_DRAFT,"Combine draft","Check for compatible edits if the saved scene changed.",true,false};
        }
    } else if(s.menu==MENU_EXPORT) {
        bool can=idle && saved && !s.external && !s.task;
        const char *why=s.external?with_keys("Reload first.   {reload}"):s.dirty?with_keys("Save your changes first.   {save}"):NULL;
        r[n++]=(MenuRow){BUILD,"Desktop game",why?why:"Create a standalone game in this project's builds folder.",can,false};
        if(s.grid) {
            r[n++]=(MenuRow){BUILD_WEB,"Web game",why?why:"Export a page or folder using Web options.",can,false};
            r[n++]=(MenuRow){PLAY_WEB,"Try it in the browser",why?why:"Open a fresh copy next to Studio.",can,false};
            r[n++]=(MenuRow){WEB_TRAY,"Web options","One file or a folder, and which renderer.",idle,false};
        }
    } else {
        static const char *names[]={"Main view","Wide view","From above","Low view"};
        static const char *what[]={"The angle a game usually starts with.","Everything in one picture.","Straight down, for laying things out.","Close to the ground, across the level."};
        for(int i=0;i<4;i++) r[n++]=(MenuRow){550+i,names[i],what[i],idle,camera_choice.active==550+i};
        if(sheet.on) r[n++]=(MenuRow){SHOW_GRID,"Construction grid","Plain metres without ground and sky.",idle,studio_grid()};
        r[n++]=(MenuRow){'v',"Wireframe","Show how the models are built.",idle,s.wire};
        r[n++]=(MenuRow){MAXIMIZE,"Hide the panels","More room for the scene.",true,false};
    }
    return n;
}
// The list of levels has one line for each, so that twelve fit.
static float menu_wide(void) { return menu_lines()?300:392; }
static float menu_step(void) { return menu_lines()?34:48; }
// Also right after opening, so a quick second click already meets the menu.
static Hit menu_hits(const MenuRow *rows,int n) {
    int m=s.menu==MENU_LEVELS?3:s.menu==MENU_HERE?4:s.menu==MENU_SHAPE?5:s.menu==MENU_GAME?6:s.menu-MENU_PROJECT;
    float step=menu_step(),wide=menu_wide(),h=12+step*n;
    Hit at={SDL_clamp(s.menu_x[m],8,s.w-wide-8),SDL_min(s.menu_y[m],s.h-h-8),wide,h,0};
    s.nhits=0;
    s.disabled=0;
    hit(0,0,s.w,s.h,MENU_CLOSE);
    hit(at.x,at.y,at.w,at.h,-1);
    for(int i=0;i<n;i++) hit(at.x+6,at.y+6+step*i,at.w-12,step,rows[i].on?rows[i].action:-1);
    return at;
}
// Camera diagrams explain scale and orientation. No sample scene or GPU
// readback is needed to open the menu, including on an empty construction grid.
static void menu_angle(float x,float y,int preset) {
    unsigned grid=0x646e7fff,subject=0xff9385ff;
    ui_rect(x,y,50,30,6,0x101218ff);
    ui_outline(x,y,50,30,6,1,0xe1edff42);
    if(preset==2) {
        for(int i=0;i<5;i++) ui_line(x+7+9*i,y+4,x+7+9*i,y+26,1,grid);
        for(int i=0;i<3;i++) ui_line(x+4,y+6+9*i,x+46,y+6+9*i,1,grid);
        ui_rect(x+19,y+9,12,12,1,0x702921ff);
        ui_outline(x+19,y+9,12,12,1,1.5f,subject);
        return;
    }
    float floor=y+(preset==3?21:preset==1?9:15);
    for(int i=-2;i<=2;i++) ui_line(x+25+5*i,floor,x+25+10*i,y+26,1,grid);
    ui_line(x+4,floor,x+46,floor,1,grid);
    ui_line(x+5,(y+26+floor)*.5f,x+45,(y+26+floor)*.5f,1,grid);
    float side=preset==1?10:preset==3?20:16;
    cube(x+25-side*.5f,y+(preset==3?4:preset==1?9:6),side,subject);
}
static void menu_draw(void) {
    if(s.kind!=2) camera_choice.pending=camera_choice.active=0;
    if(!s.menu) return;
    MenuRow rows[MENU_ROWS];
    int n=menu_rows(rows);
    Hit at=menu_hits(rows,n);
    const StudioPalette *previous=palette_ui,*p=palette_ui=&charcoal;
    float w=at.w,h=at.h,x=at.x,y=at.y,step=menu_step();
    horizon_panel(x,y,w,h,14);
    // A draft can disappear while this menu is open. Do not turn Enter on
    // a vanished recovery row into a request to leave for All projects.
    if(!s.menu_keyboard || s.menu_at>=n) s.menu_at=-1;
    if(s.menu==MENU_HERE && s.here_view) ui_rect(x+12,y+5.5f+step*2,w-24,1,0,p->line);
    if(s.menu==MENU_LEVELS && levels.n) ui_rect(x+12,y+5.5f+step*levels.n,w-24,1,0,p->line);
    for(int i=0;i<n;i++) {
        MenuRow r=rows[i];
        float yy=y+6+step*i;
        bool over=!s.menu_keyboard && inside(x+6,yy,w-12,step);
        if(over && r.on) s.menu_at=i;
        bool focus=s.menu_keyboard && i==s.menu_at && r.on;
        choice_row(x+6,yy+1,w-12,step-2,r.ticked,r.on && (over || i==s.menu_at));
        if(focus) {
            key_ring(x+10,yy+4,w-20,step-8,5);
            if(r.ticked) ui_line(x+11,yy+9,x+11,yy+step-9,2,p->accent);
        }
        const char *key=key_text(r.action);
        float right=x+w-19,tx=x+20;
        unsigned ink=!r.on?p->disabled:r.action=='x' || r.action==TRASH_GAME?p->coral:p->text;
        if(r.ticked) { choice_tick(right-5,yy+step*.5f,ink); right-=24; }
        if(*key) {
            right-=ui_measure(UI_MONO,12,key);
            mono(right,yy+(*r.what?8:9),12,r.on?p->muted:p->disabled,key);
            right-=8;
        }
        if(s.menu==MENU_VIEW) {
            if(r.action>=550 && r.action<=553) menu_angle(x+17,yy+9,r.action-550);
            else if(r.action==MAXIMIZE) icon(ICON_GROW,x+42,yy+24,ink);
            else if(r.action=='v') cube(x+32,yy+14,20,ink);
            else for(int k=-1;k<=1;k++) {
                ui_line(x+42+7*k,yy+14,x+42+7*k,yy+34,1.4f,ink);
                ui_line(x+32,yy+24+7*k,x+52,yy+24+7*k,1.4f,ink);
            }
            tx=x+78;
        } else if(s.menu==MENU_SHAPE && !i) {
            picture(s.menu_slot,x+17,yy+7,44,33,p->muted);
            tx=x+70;
        }
        if(*r.what) {
            if(ui_measure(UI_BOLD,14,r.title)<=right-tx) bold(tx,yy+7,14,ink,r.title);
            else clipped(tx,yy+7,right-tx,14,ink,r.title);
            clipped(tx,yy+26,x+w-tx-(r.ticked?43:20),12,r.on?p->muted:p->disabled,r.what);
        } else clipped(tx,yy+8,right-tx,14,ink,r.title);
    }
    palette_ui=previous;
}
// A menu owns navigation until it closes. Tab must not select the next
// scene object, nor may the horizontal arrows move the selection.
static int menu_key(SDL_Keycode k,bool shift) {
    if(k==SDLK_ESCAPE) { focused_action=s.menu_from; return MENU_CLOSE; }
    if(k==SDLK_TAB) return shift?MENU_UP:MENU_DOWN;
    if(k==SDLK_HOME || k==SDLK_END) { s.menu_at=-1; return k==SDLK_HOME?MENU_DOWN:MENU_UP; }
    if(k==SDLK_UP || k==SDLK_LEFT) return MENU_UP;
    if(k==SDLK_DOWN || k==SDLK_RIGHT) return MENU_DOWN;
    if(k==SDLK_RETURN || k==SDLK_KP_ENTER || k==SDLK_SPACE) return MENU_RUN;
    return 0;
}
// The action to go on with, or 0 when the menu used it up.
static int menu_action(int a) {
    if(s.kind==1 && a>=GAME_MENU && a<GAME_MENU+s.nprojects) { // the dots on a game
        s.own=a-GAME_MENU;
        s.menu_x[6]=s.mx-8; s.menu_y[6]=s.my+14;
        if(focused_action==a) for(int i=0;i<s.nhits;i++) if(s.hits[i].action==a) {
            Hit dots=s.hits[i];
            s.menu_x[6]=dots.x+dots.w-menu_wide(); s.menu_y[6]=dots.y+dots.h+4;
            break;
        }
        a=MENU_GAME;
    }
    if(in_slots(a,SHAPE_MENU)) { // the dots on a picture
        s.menu_slot=a-SHAPE_MENU;
        ShelfTile t;
        px_shelf_tile(&s.shelf,s.menu_slot,&t);
        s.menu_x[5]=t.x+s.shelf.width-31; s.menu_y[5]=t.y+26;
        a=MENU_SHAPE;
    }
    if(is_menu(a)) {
        s.menu=s.menu==a?0:a;
        s.menu_from=focused_action;
        focus_clear();
        s.menu_at=-1; s.menu_keyboard=s.menu_from!=0; s.nhits=0; s.drag=false;
        MenuRow rows[MENU_ROWS];
        if(s.menu) menu_hits(rows,menu_rows(rows));
        return 0;
    }
    if(!s.menu) return a;
    MenuRow rows[MENU_ROWS];
    int n=menu_rows(rows);
    if(a==MENU_RUN && (s.menu_at<0 || s.menu_at>=n || !rows[s.menu_at].on)) a=MENU_DOWN;
    if(a==MENU_UP || a==MENU_DOWN) {
        s.menu_keyboard=true;
        for(int i=0,at=s.menu_at;i<n;i++) {
            at=a==MENU_DOWN?(at+1)%n:(SDL_max(at,0)+n-1)%n;
            if(rows[at].on) { s.menu_at=at; break; }
        }
        return 0;
    }
    if(a==-1) return 0;
    if(a==MENU_RUN) a=rows[s.menu_at].action;
    s.menu=0; s.nhits=0;
    return a==MENU_CLOSE?0:a;
}
