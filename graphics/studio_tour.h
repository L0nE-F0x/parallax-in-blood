// F1 follows controls in the current window. F2 and the agent setup dialog
// have their own input handling. Neither tour changes the project or the tab.
enum { TOUR_STEP=840 };

typedef struct {
    int target;
    const char *title,*first,*second;
} TourPage;

static const TourPage hub_tour[]={
    {NEW,"Start a project",
     "Choose New project, then a game or the empty grid.",
     "Type a name and press Enter."},
    {LIBRARY,"Return to your work",
     "Pick a project from your local library. To open one",
     "elsewhere, press O and choose its parallax.json."},
    {STARTER,"Start with a finished game",
     "One click copies a game and opens it in the editor.",
     "Play it, then change it. Your copy is yours."},
    {SETTINGS,"Make the workspace yours",
     "Choose Ink for dark panels or Proof for ivory.",
     "The editor theme leaves your game unchanged."},
    {CONNECT,"Connect an agent",
     "Press {agents}, then C to copy a message for your agent.",
     "Choose access and check the saved game in chat."}
};

static const TourPage editor_tour[]={
    {ASSETS,"Place a shape",
     "Drag a shape from the tray onto the grid.",
     "{add} adds the first shape. {undo} undoes it."},
    {550,"Find your angle",
     "The View menu jumps to an angle. Drag to look around.",
     "Fly with WASD. Use E and C to climb and descend."},
    {ENTITY,"Organize your scene",
     "Ctrl-click objects, then {group} to group them.",
     "Find a name or group with {find}. {focus} frames it."},
    {CHECK_SITE,"Adjust the selection",
     "Drag X or Z to move the object and H to resize it.",
     "Fine-tune values here. Press {site} to check the site."},
    {PLAY,"Try your level",
     "{play} plays a copy. Press {play} again to pause or resume.",
     "Esc restores your scene. {save} saves your edits."},
    {TEAM_OPEN,"Review proposed edits",
     "In a saved project, press {review} to open Agents.",
     "Read each change and compare both views."}
};

// A project with game rules shows how to use them.
static const TourPage game_tour[]={
    {ASSETS,"Place a shape",
     "Drag a shape from the tray onto the grid.",
     "{add} adds the first shape. {undo} undoes it."},
    {SHEET_TAB+1,"Give it a job",
     "Select an object, then choose its role in Behavior.",
     "Every game needs one player. Add a goal or a pickup."},
    {SHEET_TAB+2,"Set the rules",
     "Game holds the goal, the player, the camera and the",
     "words on screen. The number counts what is missing."},
    {PLAY,"Play it",
     "{play} plays a copy. Press {play} again to pause or resume.",
     "Esc brings your scene back. Nothing you do is lost."},
    {SAVE,"Keep it",
     "{save} saves. {undo} and {redo} undo and redo, also",
     "for roles, rules and words."},
    {BUILD,"Share it",
     "Export makes a folder with your game that runs",
     "on its own, or a page for the browser."},
    {TEAM_OPEN,"Work with an agent",
     "Press {agents} and paste the message into your agent. It",
     "edits this game too. {review} shows what it proposes."}
};

static const TourPage *tour_pages(void) { return s.kind==1?hub_tour:sheet.on?game_tour:editor_tour; }
static int tour_count(void) {
    return s.kind==1?(int)SDL_arraysize(hub_tour):sheet.on?(int)SDL_arraysize(game_tour):(int)SDL_arraysize(editor_tour);
}

// The host clears this mark before laying out each frame. A panel can have
// no enabled controls (e.g. an empty Outliner) and still be a useful target.
static Hit tour_panel;
static void tour_mark(int action,float x,float y,float w,float h) {
    if(!action) { tour_panel=(Hit){0}; return; }
    if(s.guide<1 || s.guide>tour_count()) return;
    if(action==tour_pages()[s.guide-1].target) tour_panel=(Hit){x,y,w,h,action};
}

static Hit tour_anchor(int action) {
    if(tour_panel.action==action) return tour_panel;
    for(int i=0;i<s.nhits;i++) if(s.hits[i].action==action) return s.hits[i];
    // The viewport remains a landmark when its controls are disabled.
    if(action==550) return (Hit){s.vx/s.scale,s.vy/s.scale-38,s.vw/s.scale,38,action};
    return (Hit){0};
}

static int tour_key(SDL_Keycode k) {
    if(k==SDLK_ESCAPE || k==SDLK_F1) return CANCEL;
    if(k==SDLK_LEFT || k==SDLK_UP || k==SDLK_BACKSPACE) return PREV;
    // An auto-repeating arrow must never close the tour and move an object.
    if(k==SDLK_RIGHT || k==SDLK_DOWN) return s.guide<tour_count()?NEXT:0;
    if(k==SDLK_SPACE || k==SDLK_RETURN || k==SDLK_KP_ENTER) return NEXT;
    if(k==SDLK_HOME) return TOUR_STEP;
    if(k==SDLK_END) return TOUR_STEP+tour_count()-1;
    if(k>=SDLK_1 && k<SDLK_1+(SDL_Keycode)tour_count()) return TOUR_STEP+(int)(k-SDLK_1);
    return 0;
}

static int tour_action(int a) {
    int count=tour_count(),step=s.guide;
    if(a==QUIT || a==CANCEL) step=0;
    else if(a==NEXT) step=step==count?0:step+1;
    else if(a==PREV && step>1) step--;
    else if(a>=TOUR_STEP && a<TOUR_STEP+count) step=a-TOUR_STEP+1;
    if(step!=s.guide) {
        s.guide=step;
        s.nhits=0;
    }
    return a==QUIT?QUIT:0;
}

static void tour_leader(float x,float y,float dx,float dy) {
    // The tip points at the outside of the focus ring. A dark keyline keeps
    // it legible against light panels, shaded terrain and the dark Outliner.
    float tx=x+dx*37,ty=y+dy*37;
    for(int i=0;i<2;i++) {
        unsigned ink=i?0xff445aff:0x100e13ff;
        float b=i?8:11,length=i?12:16;
        float u=tx-length*dx,v=ty-length*dy;
        ui_line(x,y,u,v,i?4:7,ink);
        ui_triangle(tx,ty,u+b*dy,v-b*dx,u-b*dy,v+b*dx,ink);
    }
}

static void tour_draw(void) {
    int count=tour_count();
    if(s.guide<1 || s.guide>count) return;
    TourPage page=tour_pages()[s.guide-1];
    if(page.target==ASSETS && !s.grid)
        page=(TourPage){ASSETS,"Place a model","Open Shapes and click a picture.",
                         "Select it in the scene or press {undo} to undo."};
    else if(page.target==ASSETS && s.tab)
        page.first="Open Shapes, then drag a shape onto the grid.";
    if(page.target==PLAY && !*s.root)
        page.second="Esc restores the scene in this temporary session.";
    Hit r=tour_anchor(page.target);
    s.nhits=0; // Only the tour controls can receive input, including in the cutout.
    palette_ui=body_palette();
    // At small window sizes preserve a readable text height by widening the
    // card. The host guarantees at least 1280 by 760 logical units.
    const float size=SDL_clamp(13.f/s.scale,16.f,20.f);
    const float w=48+27*size,h=232,gap=40,margin=16;
    float x=(s.w-w)/2,y=(s.h-h)/2;
    float l=SDL_max(3.f,r.x-6),t=SDL_max(3.f,r.y-6);
    float right=SDL_min(s.w-3,r.x+r.w+6),bottom=SDL_min(s.h-3,r.y+r.h+6);
    float cx=(l+right)/2,cy=(t+bottom)/2;
    bool beside=SDL_max(l,s.w-right)>=w+margin+gap;
    bool above=SDL_max(t,s.h-bottom)>=h+margin+gap;
    unsigned shade=0x07070bbc;
    if(r.w>0 && r.h>0 && (beside || above)) {
        ui_rect(0,0,s.w,t,0,shade);
        ui_rect(0,bottom,s.w,s.h-bottom,0,shade);
        ui_rect(0,t,l,bottom-t,0,shade);
        ui_rect(right,t,s.w-right,bottom-t,0,shade);
        ui_outline(l,t,right-l,bottom-t,6,5,0x100e13ff);
        ui_outline(l,t,right-l,bottom-t,6,2.5f,0xff445aff);
        // Stay beside tall panels and above or below horizontal toolbars.
        // Clamp along the other axis so the card fits near window corners.
        if(beside && (!above || r.h>r.w)) {
            bool left=l>s.w-right;
            x=left?l-gap-w:right+gap;
            y=SDL_clamp(cy-h/2,margin,s.h-h-margin);
            tour_leader(left?x+w:x,SDL_clamp(cy,y+16,y+h-16),left?1:-1,0);
        } else {
            bool up=t>s.h-bottom;
            x=SDL_clamp(cx-w/2,margin,s.w-w-margin);
            y=up?t-gap-h:bottom+gap;
            tour_leader(SDL_clamp(cx,x+16,x+w-16),up?y+h:y,0,up?1:-1);
        }
    } else ui_rect(0,0,s.w,s.h,0,shade);

    ui_rect(x-3,y+6,w+6,h+4,10,0x00000044);
    horizon_panel(x,y,w,h,13);
    ui_outline(x,y,w,h,8,1,palette_ui->line);
    char progress[48];
    SDL_snprintf(progress,sizeof progress,"%s TOUR    %02d / %02d",s.kind==1?"HUB":"EDITOR",s.guide,count);
    mono(x+24,y+19,size-3,palette_ui->accent,progress);
    for(int i=0;i<count;i++) {
        float u=x+w-24-28*(count-i);
        bool current=i+1==s.guide;
        bool hover=inside(u,y+12,28,28);
        ui_rect(u+3,y+(current?22:24),22,current?8:4,2,current || hover?palette_ui->accent:palette_ui->line);
        hit(u,y+12,28,28,TOUR_STEP+i);
    }
    bold(x+24,y+48,24,palette_ui->text,page.title);
    label(x+24,y+89,size,palette_ui->text,with_keys(page.first));
    label(x+24,y+114,size,palette_ui->text,with_keys(page.second));
    ui_rect(x+24,y+154,w-48,1,0,palette_ui->line);
    button(x+24,y+173,112,38,"Close   Esc",CANCEL,false);
    button(x+w-255,y+173,105,38,"←   Back",s.guide>1?PREV:0,false);
    button(x+w-140,y+173,116,38,s.guide==count?"Done   ↵":"Next   →",NEXT,true);
}
