// Linux-only fixture. A *temporary* package compiles this file in place of
// desktop.c. All events stay in this hidden process's real SDL event queue.
#include <SDL3/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static SDL_Window *flow_window(const char *title, int w, int h, SDL_WindowFlags flags) {
    const char *driver=SDL_GetCurrentVideoDriver();
    if (!driver || strcmp(driver,"offscreen") || !SDL_getenv("PARALLAX_PROJECTS")) {
        SDL_SetError("Studio flow requires an isolated offscreen library");
        return NULL;
    }
    return SDL_CreateWindow(title,w,h,flags | SDL_WINDOW_HIDDEN);
}
static bool flow_present(SDL_Window *window);
#define SDL_CreateWindow flow_window
#define SDL_GL_SwapWindow flow_present
#include "../desktop.c"
#undef SDL_CreateWindow
#undef SDL_GL_SwapWindow

static int step;
static void require_flow(bool ok, const char *what) {
    if (!ok) {
        fprintf(stderr,"Studio flow step %d failed | %s\n",step,what);
        exit(81);
    }
}
// Interpose SDL's browser service in this Linux-only executable. A hidden
// integration test must never hand a real URI to the desktop.
static int site_visits;
bool SDLCALL SDL_OpenURL(const char *url) {
    require_flow(url && !strcmp(url,"https://ame-apexforge.org/"),"unexpected URL");
    require_flow(++site_visits<=2,"unintended browser request");
    return site_visits==1 || SDL_SetError("No browser in fixture");
}
// Only the configured update probe may open a picker. Reply with the
// synthetic feed without ever reaching the desktop's file chooser.
static int picker_calls;
void SDLCALL SDL_ShowOpenFileDialog(SDL_DialogFileCallback callback,void *data,SDL_Window *window,
                                    const SDL_DialogFileFilter *filters,int count,const char *path,bool many) {
    (void)path;
    const char *phase=SDL_getenv("PX_TEST_ONBOARD");
    const char *files[]={SDL_getenv("PX_TEST_FEED"),NULL};
    require_flow(phase && !strcmp(phase,"update") && !picker_calls++ && files[0] && callback &&
                 (SDL_GetWindowFlags(window)&SDL_WINDOW_HIDDEN) && !many && count==1 &&
                 !strcmp(filters[0].pattern,"json"),"unexpected native file dialog");
    callback(data,files,0);
}
static void push(SDL_Event event) {
    require_flow(SDL_PushEvent(&event),"push event");
}
static void key(SDL_Keycode code, SDL_Keymod mods) {
    push((SDL_Event){.key={.type=SDL_EVENT_KEY_DOWN,.key=code,.mod=mods,.down=true}});
    push((SDL_Event){.key={.type=SDL_EVENT_KEY_UP,.key=code,.mod=mods}});
}
static void click_at(float x, float y) {
    push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=SDL_BUTTON_LEFT,.down=true,.x=x,.y=y}});
    push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=SDL_BUTTON_LEFT,.x=x,.y=y}});
}
static void credit_gestures(float x,float y) {
    // A release on its own, another mouse button, a cancelled drag, and
    // focus loss must leave the browser alone. Finish with one real click.
    SDL_Event down={.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=SDL_BUTTON_LEFT,.down=true,.x=x,.y=y}};
    SDL_Event up={.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=SDL_BUTTON_LEFT,.x=x,.y=y}};
    push(up);
    push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=SDL_BUTTON_RIGHT,.down=true,.x=x,.y=y}});
    push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=SDL_BUTTON_RIGHT,.x=x,.y=y}});
    push(down);
    push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=30,.y=y}});
    push(up);
    push(down);
    push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_LOST});
    push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_GAINED});
    push(up);
    push(down);
    push(up);
}

// Only the Python parent writes the isolated project. Wait for its atomic
// replacement before sending another gesture to the still-open editor.
static void external_edit(const char *kind) {
    char reply[16];
    fprintf(stderr,"External edit | %s\n",kind);
    fflush(stderr);
    require_flow(fgets(reply,sizeof(reply),stdin) && !strcmp(reply,"ok\n"),"external edit");
}
int px_studio_click(int action);

// Optional evidence from the real back buffer, before SDL swaps it. The
// Python harness creates a private destination for each invocation.
static void grid_snapshot(const char *name) {
    const char *dir=SDL_getenv("PX_TEST_SCREENSHOTS");
    if (!dir || !*dir) return;
    char path[4096];
    int n=SDL_snprintf(path,sizeof(path),"%s/%02d-%s.png",dir,step,name);
    require_flow(n>0 && (size_t)n<sizeof(path),"grid capture path");
    SDL_Surface *image=SDL_CreateSurface(app.width,app.height,SDL_PIXELFORMAT_RGBA32);
    require_flow(image && image->pitch==app.width*4,"grid capture size");
    glReadPixels(0,0,app.width,app.height,GL_RGBA,GL_UNSIGNED_BYTE,image->pixels);
    require_flow(glGetError()==GL_NO_ERROR && SDL_FlipSurface(image,SDL_FLIP_VERTICAL) &&
                 SDL_SavePNG(image,path),"grid capture");
    SDL_DestroySurface(image);
}
static void start_drop(float from,float x,float y) {
    push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=SDL_BUTTON_LEFT,.down=true,.x=from,.y=765}});
    push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.state=SDL_BUTTON_LMASK,
                              .x=x,.y=y,.xrel=x-from,.yrel=y-765}});
}
static void end_drop(float x,float y) {
    push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,.button=SDL_BUTTON_LEFT,.x=x,.y=y}});
}
static void read_config(void) {
    // flow_window restricts this fixture to SDL's offscreen driver.
    char *json=SDL_GetClipboardText();
    require_flow(json && *json,"copy agent configuration");
    fprintf(stderr,"Grid clipboard begin\n%s\nGrid clipboard end\n",json);
    SDL_free(json);
}
// Sample empty panel space in the actual frame. Both styles keep the
// topbar dark, while the Hub background and inspector change together.
static void check_theme(bool hub,bool proof) {
    unsigned char pixel[4];
    glReadPixels(hub?70:1570,app.height-1-(hub?110:376),1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel);
    require_flow(glGetError()==GL_NO_ERROR,"theme readback");
    bool ok=proof ? pixel[0]>200 && pixel[1]>180 && pixel[2]>180
                  : pixel[0]<60 && pixel[1]<60 && pixel[2]<60;
    if(!ok) fprintf(stderr,"Expected %s on %s, got RGB %u %u %u\n",proof?"Proof":"Ink",
                    hub?"Hub":"inspector",pixel[0],pixel[1],pixel[2]);
    require_flow(ok,"rendered theme");
}
// A short sequence of expected Hub colours in a fresh process exercises
// loading and saving preferences independently of editor navigation.
static bool theme_flow(SDL_Window *w,const char *sequence) {
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN) && strstr(SDL_GetWindowTitle(w),"Project Hub") &&
                 step>=0 && (size_t)step<strlen(sequence),"hidden theme probe");
    check_theme(true,sequence[step]=='P');
    if(sequence[++step]) key(SDLK_F12,0);
    else key(SDLK_ESCAPE,0);
    return SDL_GL_SwapWindow(w);
}

// px_studio_click uses the current hidden window's live button rectangles.
// These IDs are private native actions and never pass through to Blood.
enum {
    FLOW_SETTINGS=780, FLOW_ABOUT=781, FLOW_UPDATES=782, FLOW_ENTER=783, FLOW_WELCOME=784,
    FLOW_THEME_MENU=785, FLOW_PROOF=787, FLOW_TOGGLE_START=788, FLOW_FASTER=801,
    FLOW_INVERT=802, FLOW_LIBRARY=804, FLOW_INSTALL=805, FLOW_RECHECK=806, FLOW_VERSION=807
};
static void activate_button(int id,const char *description) {
    require_flow(px_studio_click(id)==0,description);
}
static void check_clipboard(const char *expected) {
    char *value=SDL_GetClipboardText();
    require_flow(value && expected && !strcmp(value,expected),"settings clipboard");
    SDL_free(value);
}
static void type_command(SDL_Window *w,const char *query) {
    require_flow(SDL_TextInputActive(w),"palette must accept text");
    push((SDL_Event){.text={.type=SDL_EVENT_TEXT_INPUT,.text=query}});
}
static void tour_page(bool hub,int page) {
    char name[48];
    SDL_snprintf(name,sizeof(name),"%s-guide-%d",hub?"hub":"editor",page);
    grid_snapshot(name);
    // Neither a keyboard shortcut nor a click in the underlying UI should
    // add an object or create a project while these controls are highlighted.
    require_flow(px_studio_click(hub?221:500)==-1,"tour leaked background controls");
    if (page==1) {
        click_at(hub?600:124,hub?180:765);
        key(hub?SDLK_N:SDLK_INSERT,0);
        if(!hub) push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data="models/lookout.glb"}});
    }
    key(page==1?SDLK_RIGHT:page==2?SDLK_SPACE:SDLK_RETURN,0);
}
static bool welcome_flow(SDL_Window *w,const char *phase) {
    const char *title=SDL_GetWindowTitle(w);
    bool welcome=strstr(title,"Welcome")!=NULL;
    bool hub=!welcome && strstr(title,"Project Hub")!=NULL;
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN) && (welcome || hub),"hidden welcome session");
    fprintf(stderr,"Welcome flow %s %d | %s\n",phase,step,title);
    bool done=false;
    if(!strcmp(phase,"first")) {
        switch(step) {
        case 0:
            require_flow(welcome,"first launch should welcome");
            grid_snapshot("welcome"); key(SDLK_COMMA,SDL_KMOD_CTRL); break;
        case 1:
            require_flow(welcome,"settings should preserve welcome");
            grid_snapshot("welcome-settings");
            activate_button(FLOW_LIBRARY,"copy library"); break;
        case 2:
            check_clipboard(SDL_getenv("PARALLAX_PROJECTS"));
            key(SDLK_ESCAPE,0); break;
        case 3:
            require_flow(welcome,"close settings on welcome");
            activate_button(FLOW_ENTER,"Enter Parallax button"); break;
        case 4:
            require_flow(hub,"first entry to Hub");
            check_theme(true,false); grid_snapshot("hub-first");
            key(SDLK_F1,0); break;
        case 5: case 6: case 7: case 8: case 9:
            require_flow(hub,"Hub tour"); tour_page(true,step-4); break;
        case 10:
            activate_button(FLOW_WELCOME,"return to welcome after tour"); break;
        case 11:
            require_flow(welcome,"show welcome again"); key(SDLK_RETURN,0); break;
        case 12: done=true; break;
        default: require_flow(false,"unexpected first launch frame");
        }
    } else if(!strcmp(phase,"settings")) {
        require_flow(hub,"accepted welcome must not repeat by default");
        switch(step) {
        case 0: activate_button(FLOW_SETTINGS,"Hub settings"); break;
        case 1:
            grid_snapshot("general"); key(SDLK_N,0);
            activate_button(FLOW_FASTER,"increase camera speed"); break;
        case 2: activate_button(FLOW_INVERT,"invert Y"); break;
        case 3: activate_button(FLOW_TOGGLE_START,"show welcome on launch"); break;
        case 4: activate_button(FLOW_THEME_MENU,"theme menu"); break;
        case 5:
            grid_snapshot("theme-menu"); key(SDLK_DOWN,0); key(SDLK_RETURN,0); break;
        case 6:
            grid_snapshot("general-proof");
            activate_button(FLOW_ABOUT,"About tab"); break;
        case 7:
            grid_snapshot("about");
            require_flow(SDL_SetClipboardText(""),"clear offscreen clipboard");
            activate_button(FLOW_VERSION,"copy version"); break;
        case 8:
            check_clipboard("Parallax 0.1.0 / Blood 0.0.24");
            activate_button(FLOW_UPDATES,"Updates tab"); break;
        case 9:
            grid_snapshot("updates");
            require_flow(px_studio_click(FLOW_INSTALL)==-1,"no installer without trusted key");
            activate_button(FLOW_RECHECK,"refresh local update status"); break;
        case 10: key(SDLK_ESCAPE,0); break;
        case 11: check_theme(true,true); done=true; break;
        default: require_flow(false,"unexpected settings frame");
        }
    } else if(!strcmp(phase,"repeat")) {
        switch(step) {
        case 0:
            require_flow(welcome,"show welcome preference");
            grid_snapshot("welcome-proof"); key(SDLK_RETURN,0); break;
        case 1:
            require_flow(hub,"enter on repeated welcome");
            check_theme(true,true); key(SDLK_COMMA,SDL_KMOD_CTRL); break;
        case 2: key(SDLK_W,0); key(SDLK_R,0); key(SDLK_T,0); break;
        case 3: key(SDLK_ESCAPE,0); break; // Dismiss only the dropdown.
        case 4: activate_button(FLOW_THEME_MENU,"reopen dropdown"); break;
        case 5: key(SDLK_UP,0); key(SDLK_RETURN,0); break;
        case 6: key(SDLK_ESCAPE,0); break;
        case 7: check_theme(true,false); done=true; break;
        default: require_flow(false,"unexpected repeated welcome frame");
        }
    } else if(!strcmp(phase,"revisit")) {
        switch(step) {
        case 0:
            require_flow(hub,"start directly in Hub");
            activate_button(FLOW_WELCOME,"revisit welcome"); break;
        case 1: require_flow(welcome,"open welcome from Hub"); key(SDLK_F1,0); break;
        case 2:
            require_flow(hub && px_studio_click(FLOW_WELCOME)==-1,"start Hub tour from welcome");
            key(SDLK_ESCAPE,0); break;
        case 3: activate_button(FLOW_WELCOME,"welcome after dismissed tour"); break;
        case 4: require_flow(welcome,"revisit again"); key(SDLK_RETURN,0); break;
        case 5: require_flow(hub,"re-enter Hub"); key(SDLK_K,SDL_KMOD_CTRL); break;
        case 6: type_command(w,"settings"); break;
        case 7: grid_snapshot("commands-settings"); key(SDLK_RETURN,0); break;
        case 8:
            require_flow(!SDL_TextInputActive(w),"settings retained palette text input");
            activate_button(FLOW_LIBRARY,"Settings opened from palette");
            key(SDLK_ESCAPE,0); break;
        case 9: check_theme(true,false); key(SDLK_K,SDL_KMOD_CTRL); break;
        case 10:
            // A real key press precedes its text event. N must not open
            // New project until Return deliberately selects the command.
            key(SDLK_N,0); type_command(w,"new project"); break;
        case 11: grid_snapshot("commands-new"); key(SDLK_RETURN,0); break;
        case 12:
            require_flow(SDL_TextInputActive(w),"naming field did not acquire text input");
            activate_button(773,"New project's template picker");
            key(SDLK_ESCAPE,0); break;
        case 13:
            require_flow(!SDL_TextInputActive(w),"escaped project name retained text input");
            check_theme(true,false);
            fprintf(stderr,"Hub palette passed\n"); done=true; break;
        default: require_flow(false,"unexpected revisit frame");
        }
    } else if(!strcmp(phase,"update") || !strcmp(phase,"bad-key")) {
        require_flow(hub,"update test must stay in Hub");
        switch(step) {
        case 0: activate_button(FLOW_SETTINGS,"open update settings"); break;
        case 1: activate_button(FLOW_UPDATES,"local updates"); break;
        case 2:
            if(!strcmp(phase,"bad-key")) {
                require_flow(px_studio_click(FLOW_INSTALL)==-1 && !picker_calls,"malformed key opened picker");
                key(SDLK_ESCAPE,0);
            } else activate_button(FLOW_INSTALL,"choose synthetic local feed");
            break;
        case 3:
            if(!strcmp(phase,"bad-key")) { done=true; break; }
            require_flow(picker_calls==1,"expected one mocked feed picker");
            grid_snapshot("update-confirmation");
            require_flow(px_studio_click(FLOW_SETTINGS)==-1,"confirmation leaked Hub controls");
            activate_button(231,"cancel local update"); break;
        case 4: check_theme(true,false); done=true; break;
        default: require_flow(false,"unexpected update frame");
        }
    } else if(!strcmp(phase,"fallback")) {
        if(!step) {
            require_flow(welcome,"invalid preferences should open welcome");
            key(SDLK_RETURN,0);
        } else done=true;
    } else require_flow(false,"unknown welcome phase");
    if(done) {
        require_flow(hub && !site_visits,"finished in Hub without browser");
        fprintf(stderr,"Welcome flow complete\n");
        key(SDLK_ESCAPE,0);
    }
    ++step;
    return SDL_GL_SwapWindow(w);
}

static bool grid_flow(SDL_Window *w) {
    bool hub=strstr(SDL_GetWindowTitle(w),"Project Hub")!=NULL;
    bool edit=strstr(SDL_GetWindowTitle(w),"Scene Workbench")!=NULL;
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN)!=0 && (hub || edit),"hidden grid session");
    require_flow(app.width==1600 && app.height==900,"grid test size");
    static int waiting;
    if (step==4 && hub) {
        require_flow(++waiting<1800,"grid creation did not complete");
        return SDL_GL_SwapWindow(w);
    }
    // After visiting and dismissing the first pages, replay the complete
    // editor tour, including its final Enter action, before opening F2.
    static int page;
    if(step==8 && page<=6) {
        require_flow(edit && app.placing && !app.editor[1],"tour edited empty project");
        if(!page) key(SDLK_F1,0);
        else tour_page(false,page);
        ++page;
        return SDL_GL_SwapWindow(w);
    }
    // Exercise the palette on a dirty scene. The next normal step must
    // still undo the wall placement with one Ctrl+Z.
    static int command_step,selection[4],position[3];
    if(step==17 && command_step<7) {
        if(!command_step) {
            memcpy(selection,app.editor,sizeof(selection));
            memcpy(position,app.editor_xyz,sizeof(position));
        }
        require_flow(edit && app.placing && !memcmp(selection,app.editor,sizeof(selection)) &&
                     !memcmp(position,app.editor_xyz,sizeof(position)),"palette changed the scene");
        switch(command_step++) {
        case 0: key(SDLK_K,SDL_KMOD_CTRL); break;
        case 1:
            require_flow(SDL_TextInputActive(w),"open editor palette");
            grid_snapshot("commands-editor"); key(SDLK_INSERT,0); key(SDLK_ESCAPE,0); break;
        case 2:
            require_flow(!SDL_TextInputActive(w),"dismiss editor palette");
            key(SDLK_K,SDL_KMOD_CTRL); break;
        case 3: type_command(w,"guided tour"); break;
        case 4: grid_snapshot("commands-guide"); key(SDLK_RETURN,0); break;
        case 5:
            require_flow(!SDL_TextInputActive(w),"tour retained palette text input");
            activate_button(840,"first page of editor tour");
            key(SDLK_ESCAPE,0); break;
        case 6: check_theme(false,false); fprintf(stderr,"Editor palette passed\n"); break;
        }
        return SDL_GL_SwapWindow(w);
    }
    static int settings;
    if(step==20 && settings<3) {
        switch(settings++) {
        case 0: check_theme(false,false); key(SDLK_COMMA,SDL_KMOD_CTRL); break;
        case 1:
            grid_snapshot("editor-settings");
            click_at(124,765); key(SDLK_INSERT,0);
            activate_button(FLOW_THEME_MENU,"editor theme menu"); break;
        case 2: activate_button(FLOW_PROOF,"choose Proof"); break;
        }
        return SDL_GL_SwapWindow(w);
    }
    // Only the middle of the workbench is compared. The performance
    // counters and notifications in the footer legitimately change.
    if (step>=5 && step<=7) {
        static unsigned char first[640*360*4], current[sizeof(first)];
        glReadPixels(480,270,640,360,GL_RGBA,GL_UNSIGNED_BYTE,current);
        require_flow(glGetError()==GL_NO_ERROR,"tour readback");
        if (step==5) memcpy(first,current,sizeof(first));
        else require_flow((memcmp(first,current,sizeof(first))!=0)==(step==6),"tour page navigation");
    }
    fprintf(stderr,"Grid flow %d | %s\n",step,SDL_GetWindowTitle(w));
    switch (step) {
    case 0:
        require_flow(hub,"initial Hub"); check_theme(true,false);
        grid_snapshot("hub"); key(SDLK_F12,0); break;
    case 1:
        check_theme(true,true); grid_snapshot("hub-proof"); key(SDLK_N,0); break;
    case 2: push((SDL_Event){.text={.type=SDL_EVENT_TEXT_INPUT,.text="grid_test"}}); break;
    case 3: grid_snapshot("new"); key(SDLK_RETURN,0); break;
    case 4:
        require_flow(edit && app.placing && !app.editor[1],"empty grid");
        check_theme(false,true); grid_snapshot("grid-proof"); key(SDLK_F1,0); break;
    case 5: grid_snapshot("tour"); key(SDLK_RIGHT,0); break;
    case 6: grid_snapshot("tour-next"); key(SDLK_LEFT,0); break;
    case 7: click_at(124,765); key(SDLK_INSERT,0); key(SDLK_ESCAPE,0); break;
    case 8:
        require_flow(edit && app.placing && !app.editor[1],"tour must block edits");
        key(SDLK_F2,0); break;
    case 9: grid_snapshot("agents"); key(SDLK_C,0); break;
    case 10:
        read_config();
        click_at(344,765); key(SDLK_INSERT,0); key(SDLK_ESCAPE,0); break;
    case 11:
        require_flow(edit && app.placing && !app.editor[1],"agent setup must block edits");
        click_at(124,765); break;
    case 12:
        require_flow(app.editor[1]==1 && app.editor[2]==1 && prop_slot_at(0)==0 && prop_id_at(0)==1 &&
                     !app.editor_xyz[0] && app.editor_xyz[1]==1 && !app.editor_xyz[2],"cube at origin");
        check_theme(false,true); grid_snapshot("cube-proof");
        start_drop(784,1500,340); end_drop(1500,340); break;
    case 13:
        require_flow(app.editor[1]==1,"release outside viewport");
        start_drop(784,685,462); key(SDLK_ESCAPE,0); end_drop(685,462);
        start_drop(784,500,390);
        push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_LOST});
        push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_GAINED});
        end_drop(500,390); break;
    case 14:
        require_flow(edit && app.placing && app.editor[1]==1,"escape or lost focus during palette drag");
        start_drop(344,1090,405); break;
    case 15:
        require_flow(app.editor[1]==1,"drag preview must not commit");
        grid_snapshot("drag"); end_drop(1090,405); break;
    case 16:
        require_flow(app.editor[1]==2 && app.editor[0]==1 && app.editor[2]==2 &&
                     prop_slot_at(1)==1 && prop_id_at(1)==2 && (app.editor_xyz[0] || app.editor_xyz[2]),
                     "drop wall at cursor");
        check_theme(false,true); grid_snapshot("wall-proof"); key(SDLK_F12,0); break;
    case 17:
        check_theme(false,false);
        require_flow(app.editor[1]==2 && app.editor[0]==1 && prop_id_at(1)==2,
                     "theme switch preserved unsaved wall and selection");
        grid_snapshot("wall-ink"); key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 18: require_flow(app.editor[1]==1 && prop_id_at(0)==1,"single undo"); key(SDLK_Y,SDL_KMOD_CTRL); break;
    case 19: require_flow(app.editor[1]==2 && prop_id_at(1)==2,"redo"); key(SDLK_S,SDL_KMOD_CTRL); break;
    case 20:
        require_flow(app.editor[1]==2 && prop_id_at(1)==2,"settings blocked edits");
        key(SDLK_ESCAPE,0); break;
    case 21:
        // A clean scene must still close directly without a discard prompt.
        check_theme(false,true); key(SDLK_ESCAPE,0); break;
    case 22: require_flow(hub,"return to Hub"); check_theme(true,true); click_at(434,322); break;
    case 23:
        require_flow(edit && app.placing && app.editor[1]==2 && prop_slot_at(1)==1 &&
                     prop_id_at(1)==2,"reopen saved grid");
        check_theme(false,true); grid_snapshot("reopen-proof"); key(SDLK_F5,0); break;
    case 24: require_flow(!app.placing,"play grid"); grid_snapshot("play"); key(SDLK_ESCAPE,0); break;
    case 25:
        require_flow(edit && app.placing && app.editor[1]==2 && prop_id_at(1)==2,"stop grid playback");
        key(SDLK_ESCAPE,0); break;
    case 26:
        require_flow(hub && !site_visits,"finished grid session");
        check_theme(true,true);
        require_flow(SDL_SetClipboardText("pending"),"reset offscreen clipboard");
        key(SDLK_F2,0); break;
    case 27: grid_snapshot("hub-agents"); key(SDLK_C,0); break;
    case 28: read_config(); key(SDLK_ESCAPE,0); break;
    case 29:
        require_flow(hub,"exit agent setup");
        fprintf(stderr,"Grid flow reached final Hub\n");
        key(SDLK_ESCAPE,0); break;
    default: require_flow(false,"grid failed to quit");
    }
    ++step;
    return SDL_GL_SwapWindow(w);
}

// Queue one gesture per presented frame. Navigation tears down the GL
// context and starts a fresh window. Wait for actual presentation before
// interacting with each new screen, including after the async px new process.
static bool flow_present(SDL_Window *w) {
    const char *onboard=SDL_getenv("PX_TEST_ONBOARD");
    if (onboard) return welcome_flow(w,onboard);
    const char *theme=SDL_getenv("PX_TEST_THEME");
    if (theme) return theme_flow(w,theme);
    if (SDL_getenv("PX_TEST_GRID")) return grid_flow(w);
    // The player is a separate process. Only its own queue receives keys.
    const char *checkpoint=SDL_getenv("PX_TEST_CHECKPOINT");
    if (checkpoint) {
        require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN)!=0,"visible player");
        require_flow(SDL_getenv("XDG_DATA_HOME") && step>=0 && (size_t)step<strlen(checkpoint),
                     "checkpoint fixture requires an isolated profile and a bounded key sequence");
        if (!SDL_GL_SwapWindow(w)) return false;
        char command=checkpoint[step++];
        if (command=='R') { key(SDLK_R,0); key(SDLK_SPACE,0); }
        else key((SDL_Keycode)command,0);
        return true;
    }
    // A malformed embedded PNG fails after mesh upload. A failed replacement
    // must keep the previous prop on screen. Compare only the fixed viewport
    // center, outside the status bar and transient error messages.
    static unsigned char prior[160*160*4], current[160*160*4];
    if (step>=7 && step<=13 && step%2==1) {
        glReadPixels(691,437,160,160,GL_RGBA,GL_UNSIGNED_BYTE,current);
        require_flow(glGetError()==GL_NO_ERROR,"viewport readback");
        if (step==7) memcpy(prior,current,sizeof(prior));
        if (step==9) require_flow(!memcmp(prior,current,sizeof(prior)),"cancelled import changed viewport");
        if (step==11) require_flow(!memcmp(prior,current,sizeof(prior)),"failed import changed viewport");
        if (step==13) require_flow(memcmp(prior,current,sizeof(prior))!=0,"replacement did not render");
    }
    // Hold the camera still. Toggle the actual site report with I and the
    // inspector button, then require a pixel-exact return to the previous view.
    static int inspection;
    if (step==32 && inspection<3) {
        static unsigned char clear[436*76*4], report[sizeof(clear)];
        glReadPixels(258,708,436,76,GL_RGBA,GL_UNSIGNED_BYTE,report);
        require_flow(glGetError()==GL_NO_ERROR,"site readback");
        if (!inspection) memcpy(clear,report,sizeof(clear));
        else require_flow((memcmp(clear,report,sizeof(clear))!=0)==(inspection==1),"site toggle");
        if (inspection++<2) {
            if (!SDL_GL_SwapWindow(w)) return false;
            if (inspection==1) key(SDLK_I,0);
            else click_at(1519,170);
            return true;
        }
    }
    if (step>=32 && step<=36) {
        static unsigned char hero[sizeof(prior)];
        glReadPixels(691,437,160,160,GL_RGBA,GL_UNSIGNED_BYTE,current);
        require_flow(glGetError()==GL_NO_ERROR,"camera readback");
        if (step==32) memcpy(hero,current,sizeof(hero));
        if (step>32) require_flow(memcmp(prior,current,sizeof(prior))!=0,"camera button did not move");
        if (step==36) require_flow(!memcmp(hero,current,sizeof(hero)),"F6 did not restore Hero");
        memcpy(prior,current,sizeof(prior));
    }
    if (!SDL_GL_SwapWindow(w)) return false;
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN)!=0,"visible window");
    require_flow(app.width==1600 && app.height==900,"expected 1600 by 900");
    require_flow(app.quality==0 && app.cap==60,"lost quality or frame limit");
    bool hub=strstr(SDL_GetWindowTitle(w),"Project Hub")!=NULL;
    bool edit=strstr(SDL_GetWindowTitle(w),"Scene Workbench")!=NULL;
    require_flow(hub || edit,"unexpected window");
    // End a disposable session after an edit without running any close
    // handler. The next process must start with the saved file, then opt in.
    const char *recovery=SDL_getenv("PX_TEST_DRAFT");
    if (recovery && edit) {
        require_flow(app.editor[1]==2,"unexpected saved layout");
        if (!strcmp(recovery,"interrupt")) {
            if (!step++) { key(SDLK_4,0); return true; }
            require_flow(app.editor[2]==30,"unsaved height before interruption");
            _Exit(73);
        }
        switch (step++) {
        case 0: require_flow(app.editor[2]==29,"draft changed saved file"); key(SDLK_F10,0); break;
        case 1: require_flow(app.editor[2]==30,"recover"); key(SDLK_Z,SDL_KMOD_CTRL); break;
        case 2: require_flow(app.editor[2]==29,"undo recovery"); key(SDLK_ESCAPE,0); break;
        default: require_flow(false,"recovery failed to exit");
        }
        return true;
    }
    if (recovery && hub) { key(SDLK_ESCAPE,0); return true; }
    // Limit the wait if project creation fails or navigation goes astray.
    static int waiting;
    if (step==3 && hub) {
        require_flow(++waiting<1800,"project creation did not complete");
        return true;
    }
    fprintf(stderr,"Studio flow %d | %s\n",step,SDL_GetWindowTitle(w));
    switch (step) {
    case 0:
        require_flow(hub && !site_visits,"start in Hub without opening a browser");
        credit_gestures(1330,868);
        key(SDLK_N,0);
        break;
    case 1:
        require_flow(site_visits==1,"Hub credit click");
        click_at(1330,868); // blocked by naming dialog
        push((SDL_Event){.text={.type=SDL_EVENT_TEXT_INPUT,.text="studio_test"}});
        key(SDLK_RIGHT,0); // select Aster explicitly instead of the default construction grid
        break;
    case 2: require_flow(site_visits==1,"modal overlay intercepted click"); key(SDLK_RETURN,0); break;
    case 3:
        require_flow(edit && app.placing && !app.editor[1],"blank project");
        credit_gestures(1520,883);
        key(SDLK_INSERT,0);
        break;
    case 4: require_flow(site_visits==2 && app.editor[1]==1,"insert after browser failure"); key(SDLK_RIGHT,0); break;
    case 5: key(SDLK_2,0); break;
    case 6: click_at(1568,661); break; // roughness +
    case 7:
        require_flow(prop_override(0,0)==0,"material control");
        push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data="models/lookout.glb"}});
        break;
    case 8: key(SDLK_ESCAPE,0); break; // cancel first drop
    case 9: push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data="models/broken.glb"}}); break;
    case 10: key(SDLK_RETURN,0); break; // confirm a malformed model
    case 11: push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data="models/lookout.glb"}}); break;
    case 12: key(SDLK_RETURN,0); break; // confirm the valid replacement
    case 13: key(SDLK_S,SDL_KMOD_CTRL); break;
    case 14: key(SDLK_ESCAPE,0); break;
    case 15: require_flow(hub,"return after save"); click_at(434,322); break; // first library row
    case 16:
        require_flow(edit && app.placing && app.editor[1]==1 && app.editor_xyz[0]==-217 &&
                     app.editor[3]==15 && prop_override(0,0)==0,"reopened transform and material");
        key(SDLK_4,0); // keep an unsaved height through play
        break;
    case 17: key(SDLK_F5,0); break;
    case 18: require_flow(!app.placing,"play"); key(SDLK_G,0); break;
    case 19: key(SDLK_SPACE,0); break;
    case 20: key(SDLK_SPACE,0); break;
    case 21: key(SDLK_ESCAPE,0); break; // stop
    case 22:
        require_flow(edit && app.placing && app.editor[2]==31,"restored unsaved height");
        key(SDLK_ESCAPE,0); // dirty close must ask
        break;
    case 23: require_flow(edit,"discard confirmation"); click_at(1520,883); key(SDLK_ESCAPE,0); break; // blocked link, cancel
    case 24: key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 25: require_flow(app.editor[2]==30,"undo"); key(SDLK_Y,SDL_KMOD_CTRL); break;
    case 26: require_flow(app.editor[2]==31,"redo"); key(SDLK_S,SDL_KMOD_CTRL); break;
    case 27: click_at(1195,815); break; // Append a station in slot C
    case 28: key(SDLK_RETURN,0); break;
    case 29: click_at(60,815); break; // + Add, first card on the new page
    case 30:
        require_flow(app.editor[1]==2 && app.editor[0]==1 && prop_slot_at(1)==2 && prop_id_at(1)==2,
                     "add station from slot C");
        key(SDLK_Z,SDL_KMOD_CTRL);
        break;
    case 31:
        require_flow(app.editor[1]==1 && prop_slot_at(0)==0,"undo station placement");
        click_at(407,76); break; // Hero
    case 32: click_at(480,76); break; // Wide
    case 33: click_at(553,76); break; // Plan
    case 34: click_at(626,76); break; // Vista
    case 35: key(SDLK_F6,0); break;
    case 36:
        require_flow(px_studio_click(203)==203,"save initially enabled");
        key(SDLK_4,0);
        break;
    case 37:
        require_flow(app.editor[2]==32,"dirty local edit");
        external_edit("scene");
        waiting=0;
        break;
    case 38:
        // Probe the live button without dispatching its command. The poll
        // for a changed scene should disable Save within 750 ms.
        if (px_studio_click(203)==203) {
            require_flow(++waiting<300,"external scene not detected");
            return true;
        }
        push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data="models/rowboat.glb"}});
        break;
    case 39: key(SDLK_RETURN,0); break;
    case 40: key(SDLK_S,SDL_KMOD_CTRL); break;
    case 41:
        require_flow(app.editor[2]==32,"stale writes changed local scene");
        external_edit("manifest");
        key(SDLK_O,SDL_KMOD_CTRL);
        break;
    case 42: key(SDLK_ESCAPE,0); break; // cancel reload
    case 43:
        require_flow(edit && app.editor[2]==32 && app.editor[1]==1,"cancelled reload lost edits");
        key(SDLK_O,SDL_KMOD_CTRL);
        break;
    case 44: click_at(892,496); break; // Discard and reload
    case 45:
        require_flow(app.editor[2]==29 && app.editor[1]==2 && prop_slot_at(1)==3 &&
                     prop_id_at(1)==27 && px_studio_click(203)==203,"reload fresh scene and slot D");
        click_at(602,815); // + Add in D confirms refreshed cards
        break;
    case 46:
        require_flow(app.editor[1]==3 && prop_slot_at(2)==3 && prop_id_at(2)==28,"add refreshed D");
        key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 47: key(SDLK_ESCAPE,0); break;
    case 48:
        require_flow(hub && site_visits==2,"return after play");
        fprintf(stderr,"Studio flow reached final Hub\n");
        key(SDLK_ESCAPE,0);
        break;
    default: require_flow(false,"failed to quit");
    }
    ++step;
    return true;
}
