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
// The offscreen driver has no desktop work area. Emulate the small display
// seen by Studio, keeping the real driver check and hidden window above.
static const char *flow_driver(void) {
    return SDL_getenv("PX_TEST_WINDOW")?"small-display-fixture":SDL_GetCurrentVideoDriver();
}
static bool flow_bounds(SDL_DisplayID display,SDL_Rect *bounds) {
    if(!SDL_getenv("PX_TEST_WINDOW")) return SDL_GetDisplayUsableBounds(display,bounds);
    *bounds=(SDL_Rect){-854,32,854,480};
    return true;
}
static bool flow_present(SDL_Window *window);
#define SDL_GetCurrentVideoDriver flow_driver
#define SDL_GetDisplayUsableBounds flow_bounds
#define SDL_CreateWindow flow_window
#define SDL_GL_SwapWindow flow_present
#include "../desktop.c"
#undef SDL_GetCurrentVideoDriver
#undef SDL_GetDisplayUsableBounds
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
    if(SDL_getenv("PX_TEST_POSE")) {
        require_flow(url && !strncmp(url,"file:///",8) && strstr(url,".html?backend=webgpu") &&
                     ++site_visits==1,"expected one WebGPU preview");
        return true;
    }
    if(SDL_getenv("PX_TEST_PREVIEW")) {
        require_flow(url && !strncmp(url,"file:///",8) && (step==12 || step==15),"unexpected preview URL");
        fprintf(stderr,"Preview request | %s\n",url);
        require_flow(++site_visits<=2,"unintended preview");
        return site_visits==1 || SDL_SetError("No browser in fixture");
    }
    require_flow(url && !strcmp(url,"https://ame-apexforge.org/"),"unexpected URL");
    require_flow(++site_visits<=2,"unintended browser request");
    return site_visits==1 || SDL_SetError("No browser in fixture");
}
// Only the update and replay probes may open a picker. The fixture
// supplies its own JSON file without opening the desktop file chooser.
static int picker_calls;
void SDLCALL SDL_ShowOpenFileDialog(SDL_DialogFileCallback callback,void *data,SDL_Window *window,
                                    const SDL_DialogFileFilter *filters,int count,const char *path,bool many) {
    (void)path;
    const char *phase=SDL_getenv("PX_TEST_ONBOARD");
    const char *files[]={SDL_getenv("PX_TEST_FEED"),NULL};
    require_flow(((phase && !strcmp(phase,"update")) || SDL_getenv("PX_TEST_REVIEW")) && !picker_calls++ && files[0] && callback &&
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
int px_project_lock(const char *path,size_t length);
void px_project_unlock(int fd);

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
static void control_center(int id,const char *description,float at[2]);
static bool shows(int id);
static void start_drop(int slot,float x,float y) {
    float at[2];
    control_center(500+slot,"source tile for drag",at);
    push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=SDL_BUTTON_LEFT,.down=true,.x=at[0],.y=at[1]}});
    push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.state=SDL_BUTTON_LMASK,
                              .x=x,.y=y,.xrel=x-at[0],.yrel=y-at[1]}});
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
static void read_message(void) {
    char *text=SDL_GetClipboardText();
    require_flow(text && *text,"copy the message for an agent");
    fprintf(stderr,"Agent message begin\n%s\nAgent message end\n",text);
    SDL_free(text);
}
// Sample empty panel space in the actual frame. Both styles keep the
// topbar dark, while the Hub background and inspector change together.
static void check_theme(bool hub,bool proof) {
    unsigned char pixel[4];
    // The first letter of PROJECT HUB now covers (70,110). The left
    // gutter is empty in both themes and at both supported Hub scales.
    glReadPixels(hub?20:1570,app.height-1-(hub?110:376),1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel);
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
    FLOW_WEB=219, FLOW_EXPORT_MENU=3301, FLOW_VIEW_MENU=3302,
    FLOW_SETTINGS=780, FLOW_ABOUT=781, FLOW_UPDATES=782, FLOW_ENTER=783, FLOW_WELCOME=784,
    FLOW_THEME_MENU=785, FLOW_PROOF=787, FLOW_TOGGLE_START=788, FLOW_FASTER=801,
    FLOW_INVERT=802, FLOW_LIBRARY=804, FLOW_INSTALL=805, FLOW_RECHECK=806, FLOW_VERSION=807
};
static void activate_button(int id,const char *description) {
    require_flow(px_studio_click(id)==0,description);
}
int px_studio_hit(int i,float *at);
int px_studio_state(int what);
// A real mouse event on a control, for an action that Studio has to get.
static void control_center(int id,const char *description,float at[2]) {
    int i=0,code;
    while((code=px_studio_hit(i,at))>=0 && code!=id) i++;
    require_flow(code==id,description);
}
static void click_on(int id,const char *description) {
    float at[2];
    control_center(id,description,at);
    click_at(at[0],at[1]);
}
// Opens a menu of the top bar and chooses a line, as two quick clicks.
static void from_menu(int menu,int id) {
    activate_button(menu,"open the menu");
    click_on(id,"line of the menu");
}
// A refused export keeps its action to itself.
static void refused_export(const char *why) {
    activate_button(FLOW_EXPORT_MENU,"open the export menu");
    activate_button(FLOW_WEB,why);
}
static void check_clipboard(const char *expected) {
    char *value=SDL_GetClipboardText();
    require_flow(value && expected && !strcmp(value,expected),"settings clipboard");
    SDL_free(value);
}
static void type_text(SDL_Window *w,const char *query) {
    require_flow(SDL_TextInputActive(w),"expected active text input");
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
        click_at(hub?600:455,hub?180:765);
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
            check_clipboard("Parallax Studio 0.1.0-beta.4 / Blood 0.0.26");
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
        case 6: type_text(w,"settings"); break;
        case 7: grid_snapshot("commands-settings"); key(SDLK_RETURN,0); break;
        case 8:
            require_flow(!SDL_TextInputActive(w),"settings retained palette text input");
            activate_button(FLOW_LIBRARY,"Settings opened from palette");
            key(SDLK_ESCAPE,0); break;
        case 9: check_theme(true,false); key(SDLK_K,SDL_KMOD_CTRL); break;
        case 10:
            // A real key press precedes its text event. N must not open
            // New project until Return deliberately selects the command.
            key(SDLK_N,0); type_text(w,"new project"); break;
        case 11: grid_snapshot("commands-new"); key(SDLK_RETURN,0); break;
        case 12:
            require_flow(SDL_TextInputActive(w),"naming field did not acquire text input");
            activate_button(773,"New project's template picker");
            grid_snapshot("new-project");
            key(SDLK_ESCAPE,0); break;
        case 13:
            require_flow(!SDL_TextInputActive(w),"escaped project name retained text input");
            check_theme(true,false);
            fprintf(stderr,"Hub palette passed\n"); done=true; break;
        default: require_flow(false,"unexpected revisit frame");
        }
    } else if(!strcmp(phase,"direct")) {
        require_flow(hub && !px_studio_state(6),"Direct stays within the compact Hub");
        switch(step) {
        case 0:
            require_flow(SDL_SetWindowSize(w,800,450),"compact Direct window");
            require_flow(SDL_SetClipboardText("untouched"),"offscreen clipboard");
            // Ask for the selected client before the helper can return. Both
            // focus events arrive before Studio renders the next frame.
            key(SDLK_F2,0); key(SDLK_RIGHT,0); key(SDLK_C,0);
            push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_LOST});
            push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_GAINED}); break;
        case 1:
            if(px_studio_state(46)) return SDL_GL_SwapWindow(w);
            check_clipboard("untouched");
            require_flow(!shows(776) && shows(813),"new folder should offer setup but not manual settings");
            key(SDLK_P,0); break;
        case 2:
            check_clipboard("untouched");
            require_flow(app.width==800 && app.height==450,"Direct compact size");
            require_flow(shows(818),"disabled JSON shortcut changed the page");
            grid_snapshot("manual-unavailable"); key(SDLK_V,0); break;
        case 3:
            require_flow(!shows(820) && shows(821),"long prompt first page");
            grid_snapshot("prompt-first"); key(SDLK_END,0); break;
        case 4:
            require_flow(shows(820) && !shows(821),"End in preview");
            grid_snapshot("prompt-last");
            push((SDL_Event){.wheel={.type=SDL_EVENT_MOUSE_WHEEL,.y=1}}); break;
        case 5:
            require_flow(shows(821),"wheel in preview");
            key(SDLK_HOME,0); break;
        case 6:
            require_flow(!shows(820) && shows(821),"Home in preview");
            key(SDLK_ESCAPE,0); break;
        case 7:
            require_flow(shows(818),"Back from preview");
            check_clipboard("untouched"); key(SDLK_ESCAPE,0); break;
        case 8: done=true; break;
        default: require_flow(false,"unexpected Direct frame");
        }
    } else if(!strcmp(phase,"rename")) {
        require_flow(hub && !px_studio_state(6),"rename stays in the Hub");
        switch(step) {
        case 0:
            from_menu(3430,3560); break;
        case 1:
            require_flow(SDL_TextInputActive(w) && px_studio_click(233)==-1,"long name prefilled a shortened rename");
            grid_snapshot("long-project-name"); key(SDLK_RETURN,0); break;
        case 2:
            require_flow(SDL_TextInputActive(w),"Enter renamed a project without input");
            type_text(w,"New/Title"); key(SDLK_RETURN,0); break;
        case 3:
            require_flow(SDL_TextInputActive(w) && px_studio_click(233)==-1,"invalid name was silently changed");
            grid_snapshot("rename-invalid"); type_text(w,"New Title"); break;
        case 4:
            require_flow(SDL_TextInputActive(w),"correction closed Rename");
            key(SDLK_KP_ENTER,0); break;
        case 5:
            require_flow(!SDL_TextInputActive(w),"keypad Enter did not finish Rename");
            done=true; break;
        default: require_flow(false,"unexpected rename frame");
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

static void divider_drag(float x,float y,float dx,float dy) {
    push((SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_DOWN,.button=SDL_BUTTON_LEFT,.down=true,.x=x,.y=y}});
    push((SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.state=SDL_BUTTON_LMASK,
                              .x=x+dx,.y=y+dy,.xrel=dx,.yrel=dy}});
}
static bool shows(int id) {
    int code;
    for(int i=0;(code=px_studio_hit(i,NULL))>=0;i++) if(code==id) return true;
    return false;
}
// Check the first back buffer itself, before a compositor could resize
// the window. Each trip through the Hub creates a fresh SDL window.
static bool window_flow(SDL_Window *w) {
    bool hub=px_studio_state(7)==1;
    static int waiting;
    if(step==3 && hub) {
        require_flow(px_studio_state(44) && ++waiting<1800,"Fox Garden creation did not complete");
        return SDL_GL_SwapWindow(w);
    }
    fprintf(stderr,"Window flow %d | %s %dx%d\n",step,SDL_GetWindowTitle(w),app.width,app.height);
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIGH_PIXEL_DENSITY)!=0,"Studio high pixel density");
    switch(step) {
    case 0:
        if(hub) {
            grid_snapshot("first-hub");
            require_flow(app.width==854 && app.height==480,"first Hub frame must fit the work area");
            key(SDLK_N,0); break;
        }
        // A direct --project launch starts in the editor.
        // fall through
    case 3: case 6:
        grid_snapshot(step==0?"first-direct":step==3?"first-new":"first-reopened");
        require_flow(px_studio_state(7)==2 && app.placing && app.editor[1]>0,"open starter scene");
        require_flow(app.width==(step==6?800:854) && app.height==(step==6?450:480),
                     "first editor frame must fit the current window");
        require_flow(shows(1001) && shows(1002) && shows(FLOW_SETTINGS) && !px_studio_state(6),
                     "visible Inspector, shelf and settings without clipped controls");
        if(step==3) key(SDLK_ESCAPE,0);
        else {
            fprintf(stderr,"Window flow complete\n");
            push((SDL_Event){.type=SDL_EVENT_QUIT});
        }
        break;
    case 1:
        type_text(w,"garden"); key(SDLK_DOWN,0); key(SDLK_DOWN,0); break;
    case 2: key(SDLK_RETURN,0); break;
    case 4:
        require_flow(hub && app.width==854 && app.height==480,"first returning Hub frame");
        require_flow(SDL_SetWindowSize(w,800,450),"resize Hub"); break;
    case 5:
        require_flow(hub && app.width==800 && app.height==450,"resized Hub");
        grid_snapshot("resized-hub"); click_on(600,"reopen Fox Garden"); break;
    default: require_flow(false,"unexpected frame after window check");
    }
    ++step;
    return SDL_GL_SwapWindow(w);
}
// The scene no longer changes size. Compare live divider hit positions.
static bool workshop_size(int left,int right,int bottom) {
    float l[2],r[2],b[2];
    control_center(1000,"Outliner divider",l);
    control_center(1001,"Inspector divider",r);
    control_center(1002,"shelf divider",b);
    return (int)l[0]==left+22 && (int)r[0]==1578-right && (int)b[1]==851-bottom;
}
static void workshop_view(void) {
    float l[2],r[2],b[2];
    control_center(1000,"Outliner divider",l);
    control_center(1001,"Inspector divider",r);
    control_center(1002,"shelf divider",b);
    fprintf(stderr,"Workshop view %d %d %d %d dividers %d %d %d\n",
            app.vx,app.vy,app.vw,app.vh,(int)l[0],(int)r[0],(int)b[1]);
}
static bool workshop_flow(SDL_Window *w,const char *phase) {
    const char *title=SDL_GetWindowTitle(w);
    bool welcome=strstr(title,"Welcome")!=NULL, hub=strstr(title,"Project Hub")!=NULL;
    bool edit=strstr(title,"Scene Workbench") && app.placing;
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN) && app.width==1600 && app.height==900,
                 "expected hidden 1600x900 workshop");
    const SDL_Rect base={0,56,1600,814},view={app.vx,app.vy,app.vw,app.vh};
    static int waiting;
    bool first=!strcmp(phase,"edit");
    if(first && step==6 && hub) {
        require_flow(++waiting<1800,"timed out creating workshop");
        return SDL_GL_SwapWindow(w);
    }
    fprintf(stderr,"Workshop %s %d | %s | %d %d %d %d\n",phase,step,title,view.x,view.y,view.w,view.h);
    if(edit) require_flow(SDL_RectsEqual(&view,&base),"same camera rectangle with open, folded and hidden panels");
    static int fold;
    if(first && step==9 && fold<6) {
        int id=1005+(fold<3?fold:5-fold);
        if(fold==3) {
            require_flow(!shows(1000) && !shows(1001) && !shows(1002) && !shows(500) && !shows(1010) &&
                         !shows(300) && shows(1003) && shows('b'),"fold hides contents and leaves scene tools");
            grid_snapshot("folded-palettes");
        }
        click_on(id,"toggle floating panel");
        ++fold;
        return SDL_GL_SwapWindow(w);
    }
    if(!first) {
        // Both restore and reset start in a new process with the same project.
        if(!step) {
            require_flow(edit && app.editor[1]==1 && app.editor_xyz[0]==-37,"reopen exact placement");
            workshop_view();
            bool restore=!strcmp(phase,"restore");
            require_flow(restore?workshop_size(277,335,244):workshop_size(232,290,199),"persisted panel geometry");
            if(restore) key(SDLK_0,SDL_KMOD_CTRL|SDL_KMOD_SHIFT);
        } else if(step==1) {
            require_flow(edit && workshop_size(232,290,199),"reset all panels");
            key(SDLK_ESCAPE,0);
        } else require_flow(step==2 && hub,"layout reset changed scene");
    } else {
        // Enter is also a direct shortcut, so verify Tab drew a ring on
        // the primary button before relying on keyboard activation.
        if(step<2) {
            static unsigned char first_frame[270*80*4],now[sizeof(first_frame)];
            glReadPixels(205,app.height-618,270,80,GL_RGBA,GL_UNSIGNED_BYTE,now);
            require_flow(glGetError()==GL_NO_ERROR,"focus readback");
            if(!step) memcpy(first_frame,now,sizeof(now));
            else require_flow(memcmp(first_frame,now,sizeof(now))!=0,"Welcome focus ring");
        }
        if(step>=7 && step<=28) {
            require_flow(edit && app.editor[0]==0 && app.editor[1]==1 && app.editor[2]==1 &&
                         app.editor[3]==0 && !app.editor_xyz[2] && prop_id_at(0)==1,
                         "controls changed selection, count, height, yaw, Z or identity");
        }
        switch(step) {
        case 0:
            require_flow(welcome,"workshop first launch"); key(SDLK_TAB,0); break;
        case 1:
            grid_snapshot("focus-welcome"); key(SDLK_RETURN,0); break;
        case 2:
            require_flow(hub,"keyboard entry to Hub"); key(SDLK_TAB,0); break;
        case 3:
            grid_snapshot("focus-hub"); key(SDLK_SPACE,0); break;
        case 4:
            require_flow(SDL_TextInputActive(w),"focus did not open New project");
            push((SDL_Event){.text={.type=SDL_EVENT_TEXT_INPUT,.text="Workshop"}}); break;
        case 5: key(SDLK_RETURN,0); break;
        case 6:
            require_flow(edit && !app.editor[1] && SDL_RectsEqual(&view,&base),"empty workshop");
            key(SDLK_INSERT,0); break;
        case 7:
            require_flow(!app.editor_xyz[0],"cube at origin"); key(SDLK_TAB,SDL_KMOD_CTRL); break;
        case 8: grid_snapshot("focus-editor"); key(SDLK_ESCAPE,0); break;
        case 9:
            require_flow(px_studio_click(231)==-1,"Escape after Ctrl+Tab opened discard");
            divider_drag(254,340,45,0);
            key(SDLK_INSERT,0); key(SDLK_RIGHT,0); key(SDLK_F11,0); break;
        case 10:
            require_flow(workshop_size(232,290,199),"resize preview committed early");
            grid_snapshot("drag-divider"); key(SDLK_ESCAPE,0); end_drop(299,340); break;
        case 11:
            require_flow(workshop_size(232,290,199),"Escape during resize");
            divider_drag(700,652,0,-45);
            push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_LOST});
            push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_GAINED});
            end_drop(700,607); break;
        case 12:
            require_flow(workshop_size(232,290,199),"focus loss during resize");
            divider_drag(254,340,45,0); end_drop(299,340); break;
        case 13:
            require_flow(workshop_size(277,290,199),"resize Outliner");
            divider_drag(1288,340,-45,0); end_drop(1243,340); break;
        case 14:
            require_flow(workshop_size(277,335,199),"resize Inspector");
            divider_drag(700,652,0,-45); end_drop(700,607); break;
        case 15:
            require_flow(workshop_size(277,335,244),"resize tray");
            workshop_view(); grid_snapshot("custom-panels"); key(SDLK_F11,0); break;
        case 16:
            require_flow(!shows(1000) && !shows(1001) && !shows(1002) && !shows(1005) && shows(1003) && shows(200),
                         "expanded viewport should retain top bar and status");
            grid_snapshot("expanded"); key(SDLK_F11,0); break;
        case 17:
            require_flow(workshop_size(277,335,244),"restore customized layout");
            click_on(1010,"resized Position X field"); break; // Resized Inspector, Position X.
        case 18:
            type_text(w,"1851"); key(SDLK_RETURN,0); break;
        case 19:
            require_flow(SDL_TextInputActive(w) && !app.editor_xyz[0],"reject out-of-bounds X");
            grid_snapshot("invalid-x");
            // Typed decimal punctuation arrives separately from its digits.
            // Losing the middle event would silently turn 1.5 into 15.
            key(SDLK_A,SDL_KMOD_CTRL);
            type_text(w,"1"); type_text(w,"."); type_text(w,"5"); key(SDLK_RETURN,0); break;
        case 20:
            require_flow(SDL_TextInputActive(w) && !app.editor_xyz[0],"typed decimal became an integer");
            key(SDLK_A,SDL_KMOD_CTRL); type_text(w,"7");
            type_text(w,"000000000123456789"); key(SDLK_RETURN,0); break;
        case 21:
            require_flow(SDL_TextInputActive(w) && !app.editor_xyz[0],"oversized field accepted");
            key(SDLK_ESCAPE,0); break;
        case 22:
            require_flow(!SDL_TextInputActive(w) && !app.editor_xyz[0],"cancel exact entry");
            key(SDLK_T,SDL_KMOD_CTRL); break;
        case 23:
            key(SDLK_INSERT,0); key(SDLK_RIGHT,0); type_text(w,"-37"); break;
        case 24:
            require_flow(!app.editor_xyz[0],"typing leaked a move before commit");
            grid_snapshot("exact-x"); key(SDLK_RETURN,0); break;
        case 25:
            require_flow(!SDL_TextInputActive(w) && app.editor_xyz[0]==-37,"exact X commit");
            key(SDLK_Z,SDL_KMOD_CTRL); break;
        case 26: require_flow(!app.editor_xyz[0],"undo exact edit"); key(SDLK_Y,SDL_KMOD_CTRL); break;
        case 27: require_flow(app.editor_xyz[0]==-37,"redo exact edit"); key(SDLK_S,SDL_KMOD_CTRL); break;
        case 28: key(SDLK_ESCAPE,0); break;
        case 29: require_flow(hub,"saved scene exited without discard"); break;
        default: require_flow(false,"workshop failed to quit");
        }
    }
    if(step==(first?29:2)) {
        require_flow(!site_visits && !picker_calls,"unintended external action");
        fprintf(stderr,"Workshop flow complete\n");
        key(SDLK_ESCAPE,0);
    }
    ++step;
    return SDL_GL_SwapWindow(w);
}

static bool grid_flow(SDL_Window *w) {
    bool hub=strstr(SDL_GetWindowTitle(w),"Project Hub")!=NULL;
    bool edit=strstr(SDL_GetWindowTitle(w),"Scene Workbench")!=NULL;
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN)!=0 && (hub || edit),"hidden grid session");
    bool small=step>30;  // The last steps read the agent window at the smallest size.
    require_flow(step==30 || (app.width==(small?800:1600) && app.height==(small?450:900)),"grid test size");
    static int waiting;
    if (step==4 && hub) {
        require_flow(++waiting<1800,"grid creation did not complete");
        return SDL_GL_SwapWindow(w);
    }
    // Keep the whole name when moving between landscapes and the grid.
    static int naming;
    if(step==2 && naming<5) {
        require_flow(SDL_TextInputActive(w) && !px_studio_state(6),"new project input or layout");
        switch(naming++) {
        case 0:
            type_text(w,"This_is_longer_than_thirty_five_characters"); break;
        case 1:
            require_flow(!shows(233),"overlong name was truncated");
            grid_snapshot("new-too-long");
            require_flow(SDL_SetClipboardText("grid test"),"offscreen clipboard");
            key(SDLK_V,SDL_KMOD_CTRL); break;
        case 2:
            require_flow(shows(233),"paste was rejected");
            key(SDLK_TAB,0); break;
        case 3:
            require_flow(shows(254),"landscape chooser");
            key(SDLK_F2,0); key(SDLK_RIGHT,0); break;
        case 4:
            grid_snapshot("landscapes"); key(SDLK_TAB,SDL_KMOD_SHIFT); break;
        }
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
        case 3: type_text(w,"guided tour"); break;
        case 4: grid_snapshot("commands-guide"); key(SDLK_RETURN,0); break;
        case 5:
            require_flow(!SDL_TextInputActive(w),"tour retained palette text input");
            activate_button(840,"first page of editor tour");
            key(SDLK_ESCAPE,0); break;
        case 6: check_theme(false,false); fprintf(stderr,"Editor palette passed\n"); break;
        }
        return SDL_GL_SwapWindow(w);
    }
    // Drafts stay local. Verify the actual message in Ink, then inspect the
    // new saved revision in Proof after leaving the editor and reopening it.
    static int direct_stage[2];
    static Uint64 copy_start;
    if(step==17 || step==23) {
        bool draft=step==17;
        int *stage=&direct_stage[draft?0:1];
        if(*stage<9) {
            require_flow(edit && app.placing && app.editor[1]==2 && px_studio_state(0)==draft,"F2 changed dirty state");
            if(draft) require_flow(!memcmp(selection,app.editor,sizeof selection) &&
                !memcmp(position,app.editor_xyz,sizeof position),"F2 changed draft or selection");
            require_flow(px_studio_state(6)==0,"F2 controls overflow or overlap");
            switch((*stage)++) {
            case 0: key(SDLK_F2,0); break;
            case 1: key(SDLK_L,0); break;
            case 2: check_clipboard(SDL_getenv("PARALLAX_PROJECTS")); key(SDLK_RIGHT,0); break;
            case 3: key(SDLK_RIGHT,0); break;
            case 4: key(SDLK_2,0); break;
            case 5: copy_start=SDL_GetTicks(); key(SDLK_C,0); break;
            case 6: {
                char *text=SDL_GetClipboardText();
                if(text && !strcmp(text,SDL_getenv("PARALLAX_PROJECTS"))) {
                    SDL_free(text);
                    require_flow(SDL_GetTicks()-copy_start<7000,"F2 saved revision did not arrive");
                    (*stage)--; break;
                }
                require_flow(text && strstr(text,"--client codex --role worker") && strstr(text,"proposal-only access") &&
                             strstr(text,"project grid_test") && strstr(text,"Compare revision ") &&
                             !strstr(text,"--allow-upgrade"),"selected worker handoff");
                fprintf(stderr,"Direct %s message | %s\n",draft?"draft":"saved",text);
                SDL_free(text);
                grid_snapshot(draft?"agents-draft":"agents-saved"); key(SDLK_V,0); break;
            }
            case 7: {
                // Both skins use a dark inset. Sample text and background
                // inside the first prompt row of this 1600 x 900 fixture.
                unsigned char pixels[220*28][4];
                int light=0,dark=0;
                glReadPixels(314,app.height-364,220,28,GL_RGBA,GL_UNSIGNED_BYTE,pixels);
                for(size_t i=0;i<SDL_arraysize(pixels);i++) {
                    light+=pixels[i][1]>175;
                    dark+=pixels[i][1]<50;
                }
                require_flow(glGetError()==GL_NO_ERROR && light>100 && dark>2000,"prompt foreground contrast");
                grid_snapshot(draft?"prompt-draft":"prompt-saved"); key(SDLK_ESCAPE,0); break;
            }
            case 8: key(SDLK_ESCAPE,0); break;
            }
            return SDL_GL_SwapWindow(w);
        }
    }
    // Find by partial filename and exact entity ID. Reframing the
    // unsaved wall must not add history or remove it from the next undo.
    static int locate;
    if(step==17 && locate<9) {
        require_flow(edit && app.placing && app.editor[1]==2,"object finder changed scene count");
        switch(locate++) {
        case 0: key(SDLK_F,SDL_KMOD_CTRL); break;
        case 1: type_text(w,"cuBE"); key(SDLK_INSERT,0); break;
        case 2: grid_snapshot("find-cube"); key(SDLK_RETURN,0); break;
        case 3:
            require_flow(app.editor[0]==0 && !SDL_TextInputActive(w),"frame cube by filename");
            key(SDLK_K,SDL_KMOD_CTRL); break;
        case 4: type_text(w,"find object"); key(SDLK_RETURN,0); break;
        case 5: type_text(w,"#22"); key(SDLK_RETURN,0); break;
        case 6:
            require_flow(SDL_TextInputActive(w) && !app.editor[0],"unknown ID changed selection");
            key(SDLK_BACKSPACE,0); break;
        case 7: grid_snapshot("find-wall"); key(SDLK_RETURN,0); break;
        case 8: require_flow(!SDL_TextInputActive(w) && app.editor[0]==1,"locate wall by ID"); break;
        }
        return SDL_GL_SwapWindow(w);
    }
    static int settings;
    if(step==20 && settings<3) {
        switch(settings++) {
        case 0: check_theme(false,false); key(SDLK_COMMA,SDL_KMOD_CTRL); break;
        case 1:
            grid_snapshot("editor-settings");
            click_at(455,765); key(SDLK_INSERT,0);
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
    case 2: require_flow(shows(3090) && shows(233),"back to grid with the typed name"); break;
    case 3: grid_snapshot("new"); key(SDLK_KP_ENTER,0); break;
    case 4:
        require_flow(edit && app.placing && !app.editor[1],"empty grid");
        check_theme(false,true); grid_snapshot("grid-proof"); key(SDLK_F1,0); break;
    case 5: grid_snapshot("tour"); key(SDLK_RIGHT,0); break;
    case 6: grid_snapshot("tour-next"); key(SDLK_LEFT,0); break;
    case 7: click_at(455,765); key(SDLK_INSERT,0); key(SDLK_ESCAPE,0); break;
    case 8:
        require_flow(edit && app.placing && !app.editor[1],"tour must block edits");
        key(SDLK_F2,0); break;
    case 9: grid_snapshot("agents"); key(SDLK_P,0); break;
    case 10:
        read_config(); grid_snapshot("agents-settings");
        click_at(625,765); key(SDLK_INSERT,0); key(SDLK_ESCAPE,0); break;
    case 11:
        require_flow(edit && app.placing && !app.editor[1],"agent setup must block edits");
        click_on(500,"add first model"); break;
    case 12:
        require_flow(app.editor[1]==1 && app.editor[2]==1 && prop_slot_at(0)==0 && prop_id_at(0)==1 &&
                     !app.editor_xyz[0] && app.editor_xyz[1]==1 && !app.editor_xyz[2],"cube at origin");
        check_theme(false,true); grid_snapshot("cube-proof");
        start_drop(1,1500,340); end_drop(1500,340); break;
    case 13:
        require_flow(app.editor[1]==1,"release outside viewport");
        start_drop(1,685,462); key(SDLK_ESCAPE,0); end_drop(685,462);
        start_drop(1,500,390);
        push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_LOST});
        push((SDL_Event){.type=SDL_EVENT_WINDOW_FOCUS_GAINED});
        end_drop(500,390); break;
    case 14:
        require_flow(edit && app.placing && app.editor[1]==1,"escape or lost focus during palette drag");
        start_drop(1,1090,405); break;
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
    case 22: require_flow(hub,"return to Hub"); check_theme(true,true); click_at(330,360); break;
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
    case 27: grid_snapshot("hub-agents"); key(SDLK_P,0); break;
    case 28: read_config(); key(SDLK_C,0); break;
    case 29: read_message(); grid_snapshot("hub-agents-copied"); SDL_SetWindowSize(w,800,450); break;
    case 30: break;
    case 31: grid_snapshot("hub-agents-small"); key(SDLK_ESCAPE,0); break;
    case 32:
        require_flow(hub,"exit agent setup");
        fprintf(stderr,"Grid flow reached final Hub\n");
        key(SDLK_ESCAPE,0); break;
    default: require_flow(false,"grid failed to quit");
    }
    ++step;
    return SDL_GL_SwapWindow(w);
}

// Cross the actual SDL -> C -> Blood -> scene file boundary. Group rows
// select descendants, while the chevron folds without modifying selection.
static bool nodes_flow(SDL_Window *w) {
    require_flow(app.placing && app.editor[1]==(step==30?0:3),"node count");
    switch(step) {
    case 0: key(SDLK_F2,SDL_KMOD_SHIFT); break;
    case 1: type_text(w,"North Arch"); break;
    case 2: grid_snapshot("rename"); key(SDLK_RETURN,0); break;
    case 3:
        require_flow(!SDL_TextInputActive(w),"rename closed");
        SDL_SetModState(SDL_KMOD_CTRL);
        click_on(301,"second node"); break;
    case 4:
        SDL_SetModState(SDL_KMOD_NONE);
        require_flow(app.editor[0]==0 && px_studio_click('x')==-1,"multi retains pivot and blocks Remove");
        key(SDLK_G,SDL_KMOD_CTRL); break;
    case 5: type_text(w,"City//Gate"); key(SDLK_RETURN,0); break;
    case 6:
        require_flow(SDL_TextInputActive(w),"empty group segment must be refused");
        key(SDLK_A,SDL_KMOD_CTRL); type_text(w,"City/North Gate"); break;
    case 7: grid_snapshot("group"); key(SDLK_RETURN,0); break;
    case 8: grid_snapshot("multi"); key(SDLK_RIGHT,0); break;
    case 9:
        require_flow(app.editor_xyz[0]==1,"multi translation");
        key(SDLK_2,0); break;
    case 10: require_flow(app.editor[3]==90,"multi rotation"); key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 11: require_flow(!app.editor[3] && app.editor_xyz[0]==1,"one undo per group edit");
        key(SDLK_Y,SDL_KMOD_CTRL); break;
    case 12: key(SDLK_ESCAPE,0); break;
    case 13:
        require_flow(app.editor[3]==90 && px_studio_click('x')=='x',"Escape releases selection");
        click_on(2100,"parent chevron"); break;
    case 14:
        require_flow(px_studio_click(301)==-1,"fold hides descendants");
        grid_snapshot("folded"); key(SDLK_F,SDL_KMOD_CTRL); break;
    case 15: type_text(w,"North arch"); break;
    case 16: grid_snapshot("find-name"); key(SDLK_RETURN,0); break;
    case 17:
        require_flow(!SDL_TextInputActive(w) && !app.editor[0] && px_studio_click(301)==301,
                     "name search reveals folded row");
        click_on(1700,"parent group"); break;
    case 18:
        require_flow(px_studio_click('x')==-1,"parent row selects descendants");
        key(SDLK_T,SDL_KMOD_CTRL); break;
    case 19: type_text(w,"8"); key(SDLK_RETURN,0); break;
    case 20:
        require_flow(app.editor_xyz[0]==8,"typed group translation");
        key(SDLK_G,SDL_KMOD_CTRL|SDL_KMOD_SHIFT); break;
    case 21: key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 22: key(SDLK_S,SDL_KMOD_CTRL); break;
    case 23: key(SDLK_O,SDL_KMOD_CTRL); break;
    case 24: key(SDLK_F,SDL_KMOD_CTRL); break;
    case 25: type_text(w,"city/north"); key(SDLK_DOWN,0); key(SDLK_DOWN,0); break; // the group itself comes first
    case 26: grid_snapshot("find-group"); key(SDLK_RETURN,0); break;
    case 27:
        require_flow(app.editor[0]==1 && app.editor_xyz[0]==8 && app.editor_xyz[2]==-4 &&
                     app.editor[3]==90 && prop_id_at(1)==2,"reloaded rigid offset and ID");
        key(SDLK_A,SDL_KMOD_CTRL); break;
    case 28: key(SDLK_F12,0); break;
    case 29: grid_snapshot("select-all"); key(SDLK_DELETE,0); break;
    // Delete took all three at once, and one undo brings all of them back.
    case 30: key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 31:
        require_flow(!SDL_TextInputActive(w) && !site_visits && !picker_calls && px_studio_state(8)==3,"node cleanup");
        fprintf(stderr,"Node flow complete\n"); push((SDL_Event){.type=SDL_EVENT_QUIT}); break;
    default: require_flow(false,"unexpected frame after node test");
    }
    step++;
    return SDL_GL_SwapWindow(w);
}

static bool pose_flow(SDL_Window *w) {
    bool frozen=false;
    require_flow(app.placing && prop_slot_at(0)==5,"pose project expected");
    int clip=prop_clip(5,&frozen);
    require_flow(prop_clip(-1,&frozen)==-1 && prop_clip(0,&frozen)==-1,"non-rig slots");
    if(step==0) {
        require_flow(clip==0 && !frozen,"initial idle pose");
        grid_snapshot("idle");
        require_flow(px_studio_click(1024)==0,"pause pose");
    } else if(step==1) {
        require_flow(clip==0 && frozen,"frozen pose");
        grid_snapshot("frozen");
        require_flow(px_studio_click(1024)==0,"resume pose");
    } else if(step<=6) {
        require_flow(clip==step-2 && !frozen,"cycle takes");
        if(step==6) grid_snapshot("cheer");
        require_flow(px_studio_click(1023)==0,"next pose");
    } else if(step==7) {
        require_flow(clip==0 && !frozen,"wrap poses");
        activate_button(1025,"browser tray");
    } else if(step==8 || step==9) {
        if(step==8) grid_snapshot("browser-tab");
        activate_button(1026,"package type");
        activate_button(1027,"renderer");
    } else if(step==10) {
        grid_snapshot("browser-ready");
        click_on(1015,"browser preview");
    } else {
        static int waiting;
        if(!px_studio_click(203)) {
            require_flow(++waiting<1800,"browser inspection stalled");
            return SDL_GL_SwapWindow(w);
        }
        require_flow(site_visits==1,"browser preview");
        if(step==11) {
            click_on(219,"export folder");
            step++;
            return SDL_GL_SwapWindow(w);
        }
        grid_snapshot("folder-export");
        fprintf(stderr,"Pose flow complete\n");
        push((SDL_Event){.type=SDL_EVENT_QUIT});
    }
    step++;
    return SDL_GL_SwapWindow(w);
}

// Drive the real command palette with a concurrent writer, an unsaved edit,
// and then two clean attempts. No URI ever reaches an actual desktop service.
static bool preview_flow(SDL_Window *w) {
    static int lock=-1,waiting;
    const char *project=SDL_getenv("PX_TEST_PREVIEW");
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN) && app.placing && app.editor[1]==2 &&
                 prop_id_at(0)==1 && prop_slot_at(0)==5 && prop_slot_at(1)==6,
                 "hidden preview fixture");
    if(step==12 || step==15) {
        int save=px_studio_click(203);
        if(!save) {
            require_flow(++waiting<1800,"web preview did not complete");
            return SDL_GL_SwapWindow(w);
        }
        require_flow(save==203,"child blocked scene after preview");
        waiting=0;
        int writer=px_project_lock(project,strlen(project));
        require_flow(writer>=0,"preview retained lock");
        px_project_unlock(writer);
    }
    switch(step) {
    case 0: case 4: case 9: key(SDLK_K,SDL_KMOD_CTRL); break;
    case 1: case 5: case 10: case 13: type_text(w,"play web preview"); break;
    case 2:
        lock=px_project_lock(project,strlen(project));
        require_flow(lock>=0,"initial project lock");
        key(SDLK_RETURN,0); break;
    case 3:
        px_project_unlock(lock); lock=-1;
        require_flow(!site_visits && !SDL_TextInputActive(w),"preview during writer lock");
        key(SDLK_RIGHT,0); break;
    case 6:
        require_flow(app.editor_xyz[0]==1,"unsaved preview edit");
        key(SDLK_RETURN,0); break;
    case 7:
        require_flow(!site_visits && !SDL_TextInputActive(w),"preview with unsaved edits");
        key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 8: require_flow(!app.editor_xyz[0],"restore prior to preview"); break;
    case 11: grid_snapshot("preview-command"); key(SDLK_RETURN,0); break;
    case 12: grid_snapshot("preview-result"); key(SDLK_K,SDL_KMOD_CTRL); break;
    case 14: key(SDLK_RETURN,0); break;
    case 15:
        require_flow(!picker_calls && !SDL_TextInputActive(w),"unexpected preview UI");
        grid_snapshot("preview-retry");
        fprintf(stderr,"Preview flow complete\n");
        push((SDL_Event){.type=SDL_EVENT_QUIT}); break;
    default: require_flow(false,"unexpected frame after preview test");
    }
    step++;
    return SDL_GL_SwapWindow(w);
}

// Click the saved-grid toolbar and run the same command via the palette.
// The live Save region reports 0 while the child is active. Probing its
// action here never sends a save event to Blood.
static bool web_flow(SDL_Window *w) {
    static int waiting;
    const char *project=SDL_getenv("PX_TEST_WEB");
    require_flow((SDL_GetWindowFlags(w)&SDL_WINDOW_HIDDEN) && app.width==1600 && app.height==900 &&
                 app.placing && app.editor[1]==1,"hidden grid project");
    if(step==3 || step==6) {
        int save=px_studio_click(203);
        if(!save) {
            require_flow(++waiting<1800,"web export did not complete");
            return SDL_GL_SwapWindow(w);
        }
        require_flow(save==203,"child blocked scene after export");
        waiting=0;
    }
    if(step==0 || step==3 || step==6) {
        int lock=px_project_lock(project,strlen(project));
        require_flow(lock>=0,"project still locked");
        // Now, not as an event: the lock is only held during this frame.
        if(step==0) refused_export("another writer's edit");
        px_project_unlock(lock);
    }
    switch(step) {
    case 0: grid_snapshot("web-toolbar"); key(SDLK_RIGHT,0); break;
    case 1:
        require_flow(app.editor_xyz[0]==1,"unsaved scene edit");
        refused_export("an unsaved scene");
        key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 2:
        require_flow(app.editor_xyz[0]==0,"restore saved layout");
        from_menu(FLOW_EXPORT_MENU,FLOW_WEB); break;
    case 3: grid_snapshot("web-result"); key(SDLK_K,SDL_KMOD_CTRL); break;
    case 4: type_text(w,"export web"); break;
    case 5: grid_snapshot("web-command"); key(SDLK_RETURN,0); break;
    case 6:
        require_flow(!site_visits && !picker_calls && !SDL_TextInputActive(w),"unexpected export UI");
        fprintf(stderr,"Web flow complete\n");
        push((SDL_Event){.type=SDL_EVENT_QUIT}); break;
    default: require_flow(false,"unexpected frame after web test");
    }
    step++;
    return SDL_GL_SwapWindow(w);
}

// A stationary hazard sits at spawn. Safety lasts four ticks.
static bool review_flow(SDL_Window *w,const char *phase) {
    enum { STAGE=29, HIT=30, HITS=31, TICK=32, AT=34, MODE=35, SELECTED=36, SOURCE=37 };
    static int old_selection;
    bool stale=!strcmp(phase,"stale");
    int stage=px_studio_state(STAGE),tick=px_studio_state(TICK);
    if(stage==1 || stage==2) return SDL_GL_SwapWindow(w);
    require_flow(!px_studio_state(6),"damage review layout");
    switch(step) {
    case 0:
        require_flow(!stage && !px_studio_state(MODE) && px_studio_state(8)==1 && !px_studio_state(SOURCE),"editing a selection");
        old_selection=px_studio_state(SELECTED);
        grid_snapshot("edit");
        activate_button(3300,"project menu");
        activate_button(1040,"inspect replay");
        break;
    case 1:
        require_flow(picker_calls==1 && px_studio_state(MODE)==2,"replay is paused");
        if(stale) {
            require_flow(stage==4 && px_studio_click(1044)<0 && px_studio_click(1042)<0,"stale jumps disabled");
            grid_snapshot("stale");
            key(SDLK_RIGHT,0);
        } else {
            require_flow(stage==3 && tick==1 && px_studio_state(HIT)==1 && px_studio_state(HITS)==3,"first of three");
            require_flow(px_studio_state(SOURCE)==3 && px_studio_state(SELECTED)==old_selection,"source highlighted without selecting it");
            require_flow(px_studio_click(1041)<0,"no earlier hit");
            grid_snapshot("first");
            click_on(1042,"next hit");
        }
        break;
    case 2:
        if(stale) {
            require_flow(stage==4 && tick==0,"keyboard cannot seek a stale recording");
            click_on(202,"stop review");
            step=8;
        } else {
            require_flow(tick==5 && px_studio_state(AT)==5 && px_studio_state(HIT)==2,"second hit");
            click_on(1043,"before hit");
        }
        break;
    case 3:
        require_flow(tick==4 && px_studio_state(AT)==5,"before the second hit");
        grid_snapshot("before");
        key(SDLK_RETURN,0);
        break;
    case 4:
        require_flow(tick==5 && px_studio_state(AT)==5,"show hit");
        grid_snapshot("hit");
        click_on(1045,"after hit");
        break;
    case 5:
        require_flow(tick==6 && px_studio_state(AT)==5,"after the second hit");
        grid_snapshot("after");
        key(SDLK_DOWN,0);
        break;
    case 6:
        require_flow(tick==9 && px_studio_state(HIT)==3,"last hit");
        require_flow(px_studio_click(1045)<0 && px_studio_click(1042)<0,"no tick or hit after death");
        click_on(1041,"previous hit");
        break;
    case 7: require_flow(tick==5,"rewound"); key(SDLK_LEFT,0); break;
    case 8: require_flow(tick==4,"keyboard before"); key(SDLK_ESCAPE,0); break;
    case 9:
        require_flow(!stage && !px_studio_state(MODE) && px_studio_state(8)==1 &&
                     px_studio_state(SELECTED)==old_selection && !px_studio_state(SOURCE) && !px_studio_state(0),"original edit and selection restored");
        grid_snapshot("returned");
        fprintf(stderr,"Review flow complete\n");
        push((SDL_Event){.type=SDL_EVENT_QUIT});
        break;
    default: require_flow(false,"unexpected replay frame");
    }
    step++;
    return SDL_GL_SwapWindow(w);
}

// Queue one gesture per presented frame. Navigation tears down the GL
// context and starts a fresh window. Wait for actual presentation before
// interacting with each new screen, including after the async px new process.
static bool flow_present(SDL_Window *w) {
    if(SDL_getenv("PX_TEST_WINDOW")) return window_flow(w);
    if(SDL_getenv("PX_TEST_REVIEW")) return review_flow(w,SDL_getenv("PX_TEST_REVIEW"));
    if(SDL_getenv("PX_TEST_POSE")) return pose_flow(w);
    if(SDL_getenv("PX_TEST_PREVIEW")) return preview_flow(w);
    if(SDL_getenv("PX_TEST_WEB")) return web_flow(w);
    if(SDL_getenv("PX_TEST_NODES")) return nodes_flow(w);
    const char *controls=SDL_getenv("PX_TEST_CONTROLS");
    if (controls) return workshop_flow(w,controls);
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
            else click_on(771,"toggle site card");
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
    // Credit width varies with available fonts. Repeat the same pointer
    // gestures at its actual position, including while a modal obscures it.
    static float credit[2];
    fprintf(stderr,"Studio flow %d | %s\n",step,SDL_GetWindowTitle(w));
    switch (step) {
    case 0:
        require_flow(hub && !site_visits,"start in Hub without opening a browser");
        control_center(770,"Hub credit",credit);
        credit_gestures(credit[0],credit[1]);
        key(SDLK_N,0);
        break;
    case 1:
        require_flow(site_visits==1,"Hub credit click");
        click_at(credit[0],credit[1]); // blocked by naming dialog
        push((SDL_Event){.text={.type=SDL_EVENT_TEXT_INPUT,.text="studio_test"}});
        key(SDLK_RIGHT,0); // select Aster explicitly instead of the default construction grid
        break;
    case 2: require_flow(site_visits==1,"modal overlay intercepted click"); key(SDLK_RETURN,0); break;
    case 3:
        require_flow(edit && app.placing && !app.editor[1],"blank project");
        require_flow(px_studio_click(FLOW_WEB)==-1,"web export shown for an island");
        control_center(770,"Editor credit",credit);
        credit_gestures(credit[0],credit[1]);
        key(SDLK_INSERT,0);
        break;
    case 4: require_flow(site_visits==2 && app.editor[1]==1,"insert after browser failure"); key(SDLK_RIGHT,0); break;
    case 5: key(SDLK_2,0); break;
    case 6: click_on(241,"roughness +"); break; // roughness +
    case 7:
        require_flow(prop_override(0,0)==0,"material control");
        push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data="models/lookout.glb"}});
        break;
    case 8: key(SDLK_ESCAPE,0); break; // cancel first drop
    case 9: push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data="models/broken.glb"}}); break;
    case 10: click_on(3342,"replace with a malformed model"); break; // Enter would add
    case 11: push((SDL_Event){.drop={.type=SDL_EVENT_DROP_FILE,.data="models/lookout.glb"}}); break;
    case 12: { // a valid replacement, taken back and done again
        static int turn;
        if(!turn++) { click_on(3342,"replace the model"); return SDL_GL_SwapWindow(w); }
        if(turn<4) { key(turn==2?SDLK_Z:SDLK_Y,SDL_KMOD_CTRL); return SDL_GL_SwapWindow(w); }
        break;
    }
    case 13: key(SDLK_S,SDL_KMOD_CTRL); break;
    case 14: key(SDLK_ESCAPE,0); break;
    case 15: require_flow(hub,"return after save"); click_at(330,360); break; // first library row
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
    case 23: require_flow(edit,"discard confirmation"); click_at(credit[0],credit[1]); key(SDLK_ESCAPE,0); break; // blocked link, cancel
    case 24: key(SDLK_Z,SDL_KMOD_CTRL); break;
    case 25: require_flow(app.editor[2]==30,"undo"); key(SDLK_Y,SDL_KMOD_CTRL); break;
    case 26: require_flow(app.editor[2]==31,"redo"); key(SDLK_S,SDL_KMOD_CTRL); break;
    case 27: { // Append a station in slot C, through the search
        static int typed;
        if(!typed++) { key(SDLK_K,SDL_KMOD_CTRL); return SDL_GL_SwapWindow(w); }
        if(typed==2) { type_text(w,"forge station"); return SDL_GL_SwapWindow(w); }
        key(SDLK_RETURN,0); break;
    }
    case 28: key(SDLK_RETURN,0); break;
    case 29: click_on(502,"picture of slot C"); break;
    case 30:
        require_flow(app.editor[1]==2 && app.editor[0]==1 && prop_slot_at(1)==2 && prop_id_at(1)==2,
                     "add station from slot C");
        key(SDLK_Z,SDL_KMOD_CTRL);
        break;
    case 31:
        require_flow(app.editor[1]==1 && prop_slot_at(0)==0,"undo station placement");
        from_menu(FLOW_VIEW_MENU,550); break; // Main view
    case 32: from_menu(FLOW_VIEW_MENU,551); break; // Wide
    case 33: from_menu(FLOW_VIEW_MENU,552); break; // From above
    case 34: from_menu(FLOW_VIEW_MENU,553); break; // Low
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
    case 39:
        require_flow(px_studio_click(232)==-1,"a stale model drop left a confirmation dialog");
        key(SDLK_RETURN,0); break;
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
        click_on(503,"picture of slot D"); // confirms the refreshed tray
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
