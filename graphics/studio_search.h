// A bounded view of the existing action map and project library. Every result
// goes through activate() so it keeps the same save, import and review guards.
enum { SEARCH=860, SEARCH_UP, SEARCH_DOWN, SEARCH_FIRST, SEARCH_LAST, SEARCH_ROW=900, SEARCH_ROWS=7 };
static void search_add(int action,const char *title,const char *key,const char *terms) {
    const char *q=s.query;
    if(*q && !SDL_strcasestr(title,q) && !SDL_strcasestr(terms,q) && !SDL_strcasestr(key,q)) return;
    if(s.results<(int)SDL_arraysize(s.matches)) s.matches[s.results++]=(SearchResult){title,key,action};
}
static void search_filter(void) {
    s.results=s.cursor=s.first=s.nhits=0;
    if(s.kind==1) {
        search_add(NEW,"New project","N","blank empty grid create template");
        search_add(OPEN,"Open project file","O","parallax.json browse");
        if(s.welcome) search_add(ENTER_APP,"Go to Project Hub","Enter","library");
        else search_add(SHOW_WELCOME,"Welcome screen","","start home");
        search_add(SAMPLES,s.samples?"Back to Project Hub":"Explore samples","","examples islands");
        for(int i=0;i<s.nprojects;i++) search_add(LIBRARY+i,s.projects[i],"PROJECT","library open");
    } else {
        if(*s.root && !s.external) {
            search_add(SAVE,"Save project","Ctrl S","scene");
            search_add(BUILD,"Build player","","export");
        }
        search_add(PLAY,"Play scene","F5","run");
        if(s.count) {
            search_add('b',"Focus selection","B","camera frame");
            search_add(CHECK_SITE,"Check site","I","footprint terrain");
        }
        search_add(ASSETS,s.grid?"Shapes tray":"Assets tray","","models palette");
        search_add(LOG,"Console","","logs");
        search_add(PROFILE,"Profiler","F3","performance");
        if(*s.root) search_add(TEAM_OPEN,"Review agent edits","F4","proposals approve");
        search_add('v',"Toggle wireframe","V","view");
        search_add(550,"Hero camera","F6","view");
        search_add(551,"Wide camera","F7","view");
        search_add(552,"Plan camera","F8","view top");
        search_add(553,"Vista camera","F9","view");
        if(*s.root) search_add(RELOAD,"Reload project","Ctrl O","refresh");
        search_add(HOME,"Back to Project Hub","Esc","library home");
    }
    search_add(TOUR,"Guided tour","F1","help tutorial");
    search_add(CONNECT,"Connect agents","F2","mcp clipboard");
    search_add(SETTINGS,"Settings","Ctrl ,","preferences look sensitivity invert");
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
static int search_key(SDL_Keycode k,bool ctrl) {
    if(k==SDLK_ESCAPE || (ctrl && k==SDLK_K)) return CANCEL;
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
    if(a==SEARCH) {
        s.searching=true;
        s.drag=false;
        s.query[0]=0;
        search_filter();
        SDL_StartTextInput(s.window);
        return 0;
    }
    if(a>=SEARCH_UP && a<=SEARCH_LAST && s.results) {
        if(a==SEARCH_FIRST || a==SEARCH_LAST) s.cursor=a==SEARCH_FIRST?0:s.results-1;
        else s.cursor=(s.cursor+s.results+(a==SEARCH_UP?-1:1))%s.results;
        s.first=SDL_clamp(s.first,s.cursor-SEARCH_ROWS+1,s.cursor);
        s.nhits=0;
        return 0;
    }
    if(a==CONFIRM && s.results) a=SEARCH_ROW+s.cursor;
    if(a>=SEARCH_ROW && a<SEARCH_ROW+s.results) a=s.matches[a-SEARCH_ROW].action;
    else if(a!=CANCEL && a!=QUIT) return 0;
    s.searching=false;
    s.nhits=0;
    SDL_StopTextInput(s.window);
    return a==CANCEL?0:a;
}
static void search_button(float x,float y) {
    bool over=inside(x,y,190,32);
    ui_rect(x,y,190,32,5,over?palette_ui->hover:palette_ui->tile);
    ui_outline(x,y,190,32,5,1,over?palette_ui->muted:palette_ui->line);
    ui_outline(x+11,y+8,12,12,6,1.5f,palette_ui->text);
    ui_line(x+21,y+18,x+26,y+23,1.5f,palette_ui->text);
    label(x+36,y+6,14,palette_ui->text,"Search");
    mono(x+125,y+7,13,palette_ui->muted,"Ctrl K");
    hit(x,y,190,32,SEARCH);
}
static void search_draw(void) {
    float x=s.w*.5f-333,y=s.h*.5f-254;
    const StudioPalette *p=palette_ui=body_palette();
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040407be);
    hit(0,0,s.w,s.h,CANCEL);
    hit(x,y,666,508,-1);
    ui_rect(x,y,666,508,10,p->panel);
    ui_outline(x,y,666,508,10,1,p->line);
    mono(x+26,y+20,13,p->accent,s.kind==1?"FIND A PROJECT OR ACTION":"FIND AN EDITOR ACTION");
    button(x+569,y+11,77,31,"Esc",CANCEL,false);
    ui_rect(x+22,y+56,622,52,5,p->canvas);
    ui_outline(x+22,y+56,622,52,5,1,p->accent);
    const char *q=s.query;
    while(ui_width(19,q)>570) q++;
    label(x+39,y+69,19,*q?p->text:p->muted,*q?q:"Type to search...");
    ui_rect(x+37+ui_width(19,q),y+70,2,24,0,p->accent);
    if(!s.results) {
        bold(x+39,y+153,18,p->text,"No matches");
        label(x+39,y+190,15,p->muted,"Try another word or press Ctrl + Backspace to clear.");
    }
    for(int i=s.first;i<s.results && i<s.first+SEARCH_ROWS;i++) {
        float top=y+121+47*(i-s.first);
        SearchResult item=s.matches[i];
        bool active=i==s.cursor;
        if(active || inside(x+22,top,622,44))
            ui_rect(x+22,top,622,44,5,active?p->selected:p->hover);
        if(active) ui_rect(x+22,top+9,3,26,1,p->accent);
        clipped(x+40,top+11,468,16,active?p->accent:p->text,item.name);
        mono(x+625-ui_measure(UI_MONO,13,item.shortcut),top+13,13,p->muted,item.shortcut);
        hit(x+22,top,622,44,SEARCH_ROW+i);
    }
    ui_rect(x+22,y+460,622,1,0,p->line);
    label(x+35,y+474,14,p->muted,"Up / Down    Navigate         Enter    Open         Esc    Close");
    char progress[32];
    SDL_snprintf(progress,sizeof progress,"%d / %d",s.results?s.cursor+1:0,s.results);
    mono(x+626-ui_measure(UI_MONO,13,progress),y+475,13,p->muted,progress);
}

// Keep model replacement and per-instance assignment visually distinct even
// when the compact tray only has room for the short button labels.
static const char *action_help(int action) {
    if(action>=IMPORT_A && action<IMPORT_A+PROP_SLOTS)
        return action==IMPORT_A+s.slots?"Add a GLB model to the project library.":
            "Replace this model everywhere in the project. Imports cannot be undone.";
    if(action>=ASSIGN_A && action<ASSIGN_A+PROP_SLOTS)
        return "Use this model for the selected object only.";
    if(action>=ADD_A && action<ADD_A+PROP_SLOTS)
        return s.grid?"Click to add a shape or drag it onto the grid.":"Place a new copy of this model.";
    switch(action) {
    case FORGE_ADD: return "Generate a coastal station and add it to your model library.";
    case SAVE: return "Save the current scene.   Ctrl+S";
    case RELOAD: return "Read the saved scene from disk.   Ctrl+O";
    case BUILD: return "Export the saved scene as a standalone player.";
    case PLAY: return "Play a copy of your scene. Your edits stay intact.   F5";
    case STOP: return "Stop play and return to the editor.   Shift+F5";
    case CHECK_SITE: return "Check the footprint and approach to this object.   I";
    case 'b': return "Move the camera to frame the selected object.   B";
    case 'v': return "Switch between surfaces and wireframe.   V";
    case TEAM_OPEN: return "Compare agent proposals against the saved scene.   F4";
    case CONNECT: return "Copy local MCP settings for an agent to propose edits.   F2";
    case THEME_MENU: return "Choose Ink (dark) or Proof (light).   F12 switches instantly.";
    case SETTINGS: return "Change the theme, startup screen and camera controls.   Ctrl+,";
    case TOUR: return "Follow the highlighted controls in this window.   F1";
    case OPEN: return "Choose the parallax.json file in a project folder.   O";
    case SEARCH: return s.kind==1?"Find a project or action by name.   Ctrl+K":"Find an editor action by name.   Ctrl+K";
    default: return NULL;
    }
}
static void hover_help(void) {
    int item=(!s.focus_lost && !s.drag && !s.payload && !s.handle && !s.settings && !s.searching &&
              !s.guide && !s.pending && !s.naming && !s.task && !board.open)?hovered():0;
    Uint64 now=SDL_GetTicks();
    if(item!=s.hint) { s.hint=item; s.hint_since=now; return; }
    if(!item || now-s.hint_since<600) return;
    const char *text=action_help(item);
    if(!text) return;
    float w=ui_width(14,text)+30;
    float x=SDL_clamp(s.mx-w*.5f,12,s.w-w-12),y=s.my<100?s.my+31:s.my-59;
    ui_rect(x,y+3,w,39,6,0x00000030);
    ui_rect(x,y,w,39,6,charcoal.panel);
    ui_outline(x,y,w,39,6,1,charcoal.muted);
    label(x+15,y+10,14,charcoal.text,text);
}
