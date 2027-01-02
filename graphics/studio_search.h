// A bounded view of the existing action map and project library. Every result
// goes through activate() so it keeps the same save, import and review guards.
enum { SEARCH=860, SEARCH_UP, SEARCH_DOWN, SEARCH_FIRST, SEARCH_LAST, SEARCH_ROW=1500, SEARCH_ROWS=7 };
static void search_add(int action,const char *title,const char *key,const char *terms) {
    const char *q=s.query,*now=key_text(action);
    if(*now) key=now;
    if(*q && !SDL_strcasestr(title,q) && !SDL_strcasestr(terms,q) && !SDL_strcasestr(key,q)) return;
    if(s.results<(int)SDL_arraysize(s.matches)) s.matches[s.results++]=(SearchResult){title,key,action};
}
static bool dressed(void);
static bool search_draft;
static void search_filter(void) {
    s.results=s.cursor=s.first=s.nhits=0;
    search_draft=draft_ready();
    if(s.objects) {
        // A whole group by its name, ahead of what is in it.
        if(*s.query && *s.query!='#') for(int i=0;i<s.nbranches && s.results<(int)SDL_arraysize(s.matches);i++)
            if(SDL_strcasestr(s.branches[i].path,s.query)) s.matches[s.results++]=(SearchResult){s.branches[i].path,"GROUP",BRANCH+i};
        for(int i=0;i<s.count && s.results<(int)SDL_arraysize(s.matches);i++) {
            int slot=node_slot((size_t)i);
            const char *model=model_title(slot),*file=(unsigned)slot<PROP_SLOTS?s.label[slot]:"";
            const SceneNode *item=&s.nodes[i];
            const char *name=*item->name?item->name:model;
            char code[24];
            SDL_snprintf(code,sizeof code,"%s%d",*s.query=='#'?"#":"",node_id((size_t)i));
            if(!*s.query || !SDL_strcmp(code,s.query) || (*s.query!='#' &&
               (SDL_strcasestr(name,s.query) || SDL_strcasestr(model,s.query) || SDL_strcasestr(file,s.query) || SDL_strcasestr(item->group,s.query))))
                s.matches[s.results++]=(SearchResult){name,"",FRAME_OBJECT+i};
        }
        // Without a word the list is that of the Outliner.
        if(*s.query && *s.query!='#') for(int i=0;i<far_world.n && s.results<(int)SDL_arraysize(s.matches);i++)
            if(SDL_strcasestr(far_world.name[i],s.query)) s.matches[s.results++]=(SearchResult){far_world.name[i],"LARGE WORLD",FIND_FAR+i};
        return;
    }
    if(s.kind==1) {
        search_add(NEW,"New project","","blank empty grid create template");
        search_add(OPEN,"Open project file","","parallax.json browse");
        if(s.welcome) search_add(ENTER_APP,"Go to Project Hub","Enter","library");
        else search_add(SHOW_WELCOME,"Welcome screen","","start home");
        search_add(SAMPLES,s.samples?"Back to Project Hub":"Explore samples","","examples islands");
        for(int i=0;i<s.nprojects;i++) search_add(LIBRARY+i,game_names[i],"GAME","library open project");
    } else {
        if(*s.root && !s.external) {
            search_add(SAVE,"Save project","","scene");
            search_add(BUILD,"Build player","","export");
            if(s.grid) search_add(BUILD_WEB,"Export web player","","html browser build offline folder");
            if(s.grid) search_add(WEB_TRAY,"Browser inspector","","bindings renderer package");
            if(s.grid) search_add(PLAY_WEB,"Play web preview","","open browser html standalone");
            if(search_draft) {
                search_add(RECOVER,"Recover draft","","restore crash unsaved edits");
                search_add(COMBINE_DRAFT,"Combine draft","","recover merge newer scene");
            }
        }
        search_add(PLAY,"Play scene","","run");
        if(s.grid && *s.root && !sheet.on) search_add(MAKE_GAME,"Make it a game","","player goal rules play");
        if(sheet.on) {
            search_add(SHEET_TAB+1,"Object behavior","","role motion enemy player");
            search_add(SHEET_TAB+2,"Game settings","","goal rules camera world music check");
            if(dressed()) search_add(SHEET_LIGHT,"Sun and sky","","light atmosphere warmth exposure haze fog beams shafts bloom saturation colour");
            if(far_world.count) search_add(PLANTS_PAGE,"Plants of the large world","","place paint erase brush tree grass rock forest scenery");
            if(*s.root) search_add(LEVELS_PAGE,"Levels","","add copy rename order remove scenes");
            if(levels.n) search_add(PLAY_START,"Play from the start","","first level run");
            for(int i=0;i<levels.n;i++) if(i!=levels.at) search_add(LEVEL_OPEN+i,levels.name[i],"LEVEL","open");
        }
        search_add(FIND_OBJECT,"Find object","","search models outliner");
        search_add(MAXIMIZE,s.maximized?"Restore panels":"Expand viewport","","maximize distraction free");
        search_add(RESET_LAYOUT,"Reset panel sizes","","reset layout restore defaults");
        if(s.count) search_add(SELECT_ALL,"Select all objects","","scene selection");
        search_add(NODES_PASTE,"Paste","","clipboard copy objects");
        if(s.count && !s.none) {
            search_add(NODES_COPY,"Copy","","clipboard objects");
            if(s.nactive>1) {
                search_add('n',"Duplicate selection","","copy objects");
                search_add('x',"Remove selection","","delete objects");
            }
            search_add(EXACT_X,"Edit position X","","transform coordinates");
            search_add(EXACT_Z,"Edit position Z","","transform coordinates");
            if(s.nactive<=1) {
                search_add(RENAME_NODE,"Rename object","","name alias label");
                search_add(EXACT_H,"Edit height","","transform scale size");
                search_add(EXACT_YAW,"Edit rotation","","transform yaw angle");
            }
            search_add(GROUP_NODES,"Group selection","","folder path hierarchy");
            search_add(SHOW_ALL,"Show everything","","hidden unhide visible objects");
            search_add(UNGROUP_NODES,"Ungroup selection","","remove folder");
            search_add('b',"Focus selection","","camera frame");
            search_add(CHECK_SITE,"Check the ground","","site footprint terrain");
        }
        search_add(ASSETS,"Shapes tray","","models palette assets");
        if(*s.root && !s.external && s.slots<PROP_SLOTS) {
            search_add(IMPORT_A+s.slots,"Add a model","","import glb gltf file shape");
            search_add(FORGE_ADD,"Add a Forge station","","generate blood model");
        }
        search_add(LOG,"Console","","logs");
        search_add(PROFILE,"Profiler","","performance");
        if(*s.root) search_add(FOLLOW_EDITS,s.following?"Stop following saved edits":"Follow saved edits","","live watch agent reload");
        if(*s.root) search_add(TEAM_OPEN,"Review agent edits","","proposals approve");
        search_add('v',"Toggle wireframe","","view");
        if(sheet.on) search_add(SHOW_GRID,"Construction grid","","view ground sky metres light");
        search_add(550,"Hero camera","","view");
        search_add(551,"Wide camera","","view");
        search_add(552,"Plan camera","","view top");
        search_add(553,"Vista camera","","view");
        if(*s.root) search_add(RELOAD,"Reload project","","refresh");
        search_add(HOME,"Back to Project Hub","Esc","library home");
    }
    search_add(TOUR,"Guided tour","","help tutorial");
    search_add(KEYS,"All shortcuts","","keyboard keys change rebind help");
    search_add(CONNECT,"Connect agents","","mcp clipboard");
    search_add(SIZE_UP,"Larger interface","","size zoom scale text font bigger");
    search_add(SIZE_DOWN,"Smaller interface","","size zoom scale text font");
    search_add(SIZE_USUAL,"Usual interface size","","size zoom scale text font 100");
    search_add(SETTINGS,"Settings","","preferences look sensitivity invert");
    search_add(THEME_MENU,"Choose theme","","light dark ink proof appearance day night");
    search_add(ABOUT,"About Parallax","","version blood");
    search_add(UPDATES,"Local updates","","install signed bundle");
}
static void search_input(const char *text) {
    size_t n=strlen(s.query);
    for(;*text && n+1<sizeof s.query;text++)
        if(*text>=32 && *text<=126 && (n || *text!=' ')) s.query[n++]=*text;
    s.query[n]=0;
    search_filter();
}
static bool search_adds; // Ctrl+Enter: one more, as a click with Ctrl
static int search_key(SDL_Keycode k,bool ctrl) {
    search_adds=ctrl;
    if(k==SDLK_ESCAPE || (ctrl && (k==SDLK_K || (s.objects && k==SDLK_F)))) return CANCEL;
    if(k==SDLK_RETURN || k==SDLK_KP_ENTER) return CONFIRM;
    if(k==SDLK_UP || k==SDLK_DOWN) return k==SDLK_UP?SEARCH_UP:SEARCH_DOWN;
    if(k==SDLK_HOME || k==SDLK_END) return k==SDLK_HOME?SEARCH_FIRST:SEARCH_LAST;
    if(k==SDLK_BACKSPACE && *s.query) {
        s.query[ctrl?0:strlen(s.query)-1]=0;
        search_filter();
    }
    return 0;
}
static int search_action(int a) {
    if(a==SEARCH || a==FIND_OBJECT) {
        if(a==FIND_OBJECT && (s.kind!=2 || s.mode)) return 0;
        s.objects=a==FIND_OBJECT;
        s.searching=true;
        s.drag=false;
        s.query[0]=0;
        search_filter();
        SDL_StartTextInput(s.window);
        return 0;
    }
    if(a>=SEARCH_UP && a<=SEARCH_LAST && s.results) {
        if(a==SEARCH_FIRST || a==SEARCH_LAST) s.cursor=a==SEARCH_FIRST?0:s.results-1;
        else if(s.cursor<0) s.cursor=a==SEARCH_UP?s.results-1:0;
        else s.cursor=(s.cursor+s.results+(a==SEARCH_UP?-1:1))%s.results;
        s.first=SDL_clamp(s.first,s.cursor-SEARCH_ROWS+1,s.cursor);
        s.nhits=0;
        return 0;
    }
    if(a==CONFIRM && s.results && s.cursor>=0) a=SEARCH_ROW+s.cursor;
    if(a>=SEARCH_ROW && a<SEARCH_ROW+s.results) a=s.matches[a-SEARCH_ROW].action;
    else if(a!=CANCEL && a!=QUIT) return 0;
    if(s.objects && a>=FRAME_OBJECT && a<FRAME_OBJECT+s.count) {
        s.reveal=true;
        if(search_adds) a=TOGGLE_OBJECT+a-FRAME_OBJECT;
    }
    search_adds=false;
    s.objects=false;
    s.searching=false;
    s.nhits=0;
    SDL_StopTextInput(s.window);
    return a==CANCEL?0:a;
}
static void search_box(float x,float y,float width,const char *text,const char *key,int action) {
    bool over=inside(x,y,width,32);
    horizon_key(x,y,width,32,over,horizon_down(over),s.searching);
    ui_outline(x+11,y+8,12,12,6,1.5f,palette_ui->text);
    ui_line(x+21,y+18,x+26,y+23,1.5f,palette_ui->text);
    label(x+36,y+6,14,palette_ui->text,text);
    mono(x+width-12-ui_measure(UI_MONO,13,key),y+7,13,palette_ui->muted,key);
    hit(x,y,width,32,action);
}
static void search_button(float x,float y) {
    search_box(x,y,190,"Search",with_keys("{search}"),SEARCH);
}
static void search_draw(void) {
    if(!s.objects && search_draft!=draft_ready()) {
        // Keep the command under Enter stable as the project is polled.
        int selected=s.cursor>=0 && s.cursor<s.results?s.matches[s.cursor].action:0;
        search_filter();
        s.cursor=-1;
        for(int i=0;i<s.results;i++) if(s.matches[i].action==selected) { s.cursor=i; break; }
        s.first=SDL_max(0,s.cursor-SEARCH_ROWS+1);
    }
    float x=s.w*.5f-333,y=s.h*.5f-254;
    const StudioPalette *p=palette_ui=body_palette();
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040407be);
    hit(0,0,s.w,s.h,CANCEL);
    hit(x,y,666,508,-1);
    horizon_panel(x,y,666,508,16);
    mono(x+26,y+20,13,p->accent,s.objects?"FIND AND FRAME AN OBJECT":s.kind==1?"FIND A PROJECT OR ACTION":"FIND AN EDITOR ACTION");
    button(x+569,y+11,77,31,"Esc",CANCEL,false);
    horizon_well(x+22,y+56,622,52,true);
    const char *q=s.query;
    while(ui_width(19,q)>570) q++;
    label(x+39,y+69,19,*q?well_text:well_muted,*q?q:s.objects?"Name, group, model or ID like #2...":"Type to search...");
    ui_rect(x+37+ui_width(19,q),y+70,2,24,0,charcoal.accent);
    if(!s.results) {
        bold(x+39,y+153,18,p->text,s.objects && !s.count?"No objects in this scene":"No matches");
        label(x+39,y+190,15,p->muted,s.objects && !s.count?"Add a model to the scene and try again.":"Try another word or press Ctrl + Backspace to clear.");
    }
    for(int i=s.first;i<s.results && i<s.first+SEARCH_ROWS;i++) {
        float top=y+121+47*(i-s.first);
        SearchResult item=s.matches[i];
        bool active=i==s.cursor;
        choice_row(x+22,top,622,44,active,inside(x+22,top,622,44));
        float tx=x+40;
        bool own=s.objects && item.action<TOGGLE_OBJECT;
        char held[32]="";
        if(s.objects && item.action>=BRANCH && item.action<BRANCH+s.nbranches)
            SDL_snprintf(held,sizeof held,"%d objects",s.branches[item.action-BRANCH].total);
        if(own) {
            int index=item.action-FRAME_OBJECT;
            char id[24];
            SDL_snprintf(id,sizeof id,"#%d",node_id((size_t)index));
            picture(node_slot((size_t)index),x+36,top+6,43,32,p->muted);
            mono(x+88,top+13,14,p->accent,id);
            tx=x+fmaxf(151,102+ui_measure(UI_MONO,14,id));
            item.shortcut=index==s.selected && !s.none?"SELECTED":"FRAME";
        }
        const char *path=own?s.nodes[item.action-FRAME_OBJECT].group:held;
        float right=x+625-ui_measure(UI_MONO,13,item.shortcut);
        clipped(tx,top+(*path?2:11),right-tx-12,16,p->text,item.name);
        if(*path) clipped(tx,top+24,right-tx-12,12,p->muted,path);
        mono(right,top+13,13,p->muted,item.shortcut);
        hit(x+22,top,622,44,SEARCH_ROW+i);
    }
    ui_rect(x+22,y+460,622,1,0,p->line);
    label(x+35,y+474,14,p->muted,s.objects?"Up / Down    Navigate      Enter    Frame      Ctrl+Enter    Add      Esc    Close":"Up / Down    Navigate         Enter    Open         Esc    Close");
    char progress[32];
    SDL_snprintf(progress,sizeof progress,"%d / %d",s.results?s.cursor+1:0,s.results);
    mono(x+626-ui_measure(UI_MONO,13,progress),y+475,13,p->muted,progress);
}

// Keep model replacement and per-instance assignment visually distinct even
// when the compact tray only has room for the short button labels.
static const char *action_help(int action) {
    if(in_slots(action,IMPORT_A))
        return action==IMPORT_A+s.slots?"Add a GLB or glTF model to the project library.":
            "Replace this model everywhere in the project. Undo brings the old file back.";
    if(in_slots(action,ASSIGN_A))
        return "Use this model for the selected object only.";
    if((action>=LOCK_OBJECT && action<LOCK_OBJECT+PROP_LIMIT) || action>=LOCK_BRANCH)
        return "Lock or unlock. The mouse passes what is locked, and nothing moves or removes it.";
    if(action>=HIDE_OBJECT) return "Hide or show while you work. The game always shows it.";
    if(in_slots(action,ADD_A)) {
        // The one place that shows the whole name of the file.
        static char text[240];
        char file[90];
        SDL_utf8strlcpy(file,s.label[action-ADD_A],sizeof file);
        SDL_snprintf(text,sizeof text,"%s   %s",s.grid?"Click to add this shape or drag it onto the grid.":"Place a new copy of this model.",file);
        return text;
    }
    if(action==HANDLE_X || action==HANDLE_Z) return "Drag to move along this line. Shift moves in steps of 5 m.";
    if(action==HANDLE_SIZE) return "Drag up or down to change the size. Shift changes it in steps of 5 m.";
    if(action==HANDLE_TURN) return s.nactive>1?"Drag around to turn these objects by quarters.":"Drag around to turn. Shift turns in steps of 45°.";
    if(action>=EXACT_X && action<=EXACT_YAW) return "Click to type an exact value. Enter applies one edit.";
    if(action>=DIVIDER && action<=DIVIDER_BOTTOM) return "Drag to resize.   {panel-sizes} resets all panels.";
    switch(action) {
    case FIND_OBJECT: return "Find by name, group, model or ID and frame it.   {find}";
    case RENAME_NODE: return "Name this object without changing its ID.   {rename}";
    case GROUP_NODES: return "Ctrl-click selects multiple objects. {group} assigns a group path.";
    case UNGROUP_NODES: return "Move the selection to the scene root.   {ungroup}";
    case MAXIMIZE: return "Toggle a wider view of the scene.   {expand}";
    case FORGE_ADD: return "Generate a coastal station and add it to your model library.";
    case SAVE: return "Save the current scene.   {save}";
    case RELOAD: return "Read the saved scene from disk.   {reload}";
    case BUILD: return s.dirty?"Save your edits before exporting a player.   {save}":"Export the saved scene as a standalone player.";
    case WEB_TRAY: return "Inspect the selected browser binding, try a renderer or choose an export format.";
    case WEB_BACKEND: return "Cycle saved settings, WebGL 2 and WebGPU for previews. F3 in the game shows the active renderer.";
    case WEB_FORMAT: return "Cycle saved settings, offline HTML and a folder for hosting. Applies until you close this project.";
    case NEXT_POSE: return "Preview the next animation for every instance of this model. Gameplay stays unchanged.";
    case PAUSE_POSE: return "Freeze or resume the selected model's preview.";
    case BUILD_WEB: return s.dirty?"Save your edits before exporting.   {save}":"Export using the format shown in the Browser tab.";
    case PLAY_WEB: return s.dirty?"Save your edits before previewing.   {save}":"Open a new standalone HTML preview in your browser.";
    case SHEET_TAB: return "Place, size and name the selected object.   {object-page}";
    case SHEET_TAB+1: return "Choose what the selected object does in the game.   {behavior-page}";
    case SHEET_LIGHT: return "Turn, raise and warm the sun, and set haze, sunbeams and tone of this level.";
    case SHEET_TAB+2: return "Set the goal, player, camera, world, rules and words.   {game-page}";
    case MAKE_GAME: return "Add roles, rules, a HUD and saves to this project. Your scene stays as it is.";
    case PLAY: return "Play a copy of your scene. Your edits stay intact.   {play}";
    case STOP: return "Stop play and return to the editor.   {stop}";
    case CHECK_SITE: return "Check the footprint and approach to this object.   {site}";
    case 'z': return "Take back the last edit.   {undo}";
    case 142: return "Do it again.   {redo}";
    case PAUSE: return "Pause.   {play}";
    case KEYS: return "Every shortcut, and how to change it.   {keys}";
    case 'b': return "Move the camera to frame the selected object.   {focus}";
    case 'v': return "Switch between surfaces and wireframe.   {wire}";
    case SHOW_GRID: return "Switch between the world of your game and plain metres.   {grid}";
    case TEAM_OPEN: return "Compare agent proposals against the saved scene.   {review}";
    case CONNECT: return "Copy a setup prompt for your coding agent.   {agents}";
    case THEME_MENU: return "Choose Ink (dark) or Proof (light).   {theme} switches instantly.";
    case SETTINGS: return "Change the theme, startup screen and camera controls.   {settings}";
    case TOUR: return "Follow the highlighted controls in this window.   {tour}";
    case OPEN: return "Choose the parallax.json file in a project folder.   {open}";
    case SEARCH: return s.kind==1?"Find a project or action by name.   {search}":"Find an editor action by name.   {search}";
    default: return NULL;
    }
}
static const char *disabled_help(int action) {
    if(action==PAUSE && s.mode==2) return "Already paused. Choose Resume to continue.";
    if(action==PAUSE || action==STOP) return "Nothing is playing. Play starts a copy of your scene.   {play}";
    if(s.mode) return "Stop playback to edit your scene.   {stop}";
    if(action=='z') return "Make an edit before using Undo.";
    if(action==142) return "Undo an edit before using Redo.";
    if(s.nactive>1 && in_slots(action,ASSIGN_A))
        return "Select one object to change its model.";
    if(action=='n' && s.count>=PROP_LIMIT) return "This scene is full. Remove an object before duplicating.";
    if(action=='n' || action=='x' || action=='b' || in_slots(action,ASSIGN_A))
        return s.count?"Click an object in the view or in the Outliner first.":"Place an object first, then select it in the Outliner.";
    if(!*s.root) return "Open or create a project in the Hub to use this control.";
    if(s.external) return s.dirty?"Use Reload to combine your edits with the saved scene.   {reload}":
                                  "Reload to see the latest saved scene.   {reload}";
    return NULL;
}
static void hover_help(void) {
    int item=(!s.focus_lost && !s.drag && !s.right && !s.box && !s.payload && !s.handle && !s.settings && !s.searching &&
              !s.guide && !s.pending && !s.naming && !s.task && !s.menu && !board.open)?(s.disabled?-s.disabled:hovered()):0;
    Uint64 now=SDL_GetTicks();
    if(item!=s.hint) { s.hint=item; s.hint_since=now; return; }
    if(!item || now-s.hint_since<600) return;
    const char *text=item<0?disabled_help(-item):action_help(item);
    if(!text) return;
    text=with_keys(text);
    float w=ui_width(14,text)+30;
    float x=SDL_clamp(s.mx-w*.5f,12,s.w-w-12),y=s.my<100?s.my+31:s.my-59;
    // Beside what it explains, never over it. Pictures in the tray get theirs
    // above the whole tray.
    float tray=s.maximized?s.h:s.h-s.docks.panel[2]-30;
    for(int i=s.nhits-1;i>=0;i--) if(s.hits[i].action==item) {
        Hit r=s.hits[i];
        y=r.y<100?r.y+r.h+8:r.y>tray+40?tray-46:r.y-46;
        break;
    }
    const StudioPalette *before=palette_ui;
    palette_ui=&charcoal;
    horizon_panel(x,y,w,39,11);
    label(x+15,y+10,14,charcoal.text,text);
    palette_ui=before;
}
