// Direct handoff. Local settings and the last disk revision are hints only.
// The chosen client owns trust and must read the project itself.
enum { DIRECT_CLIENT_BACK=814, DIRECT_CLIENT_NEXT, DIRECT_EDIT, DIRECT_PROPOSE, DIRECT_PATH,
       DIRECT_VIEW, DIRECT_PREV, DIRECT_NEXT, DIRECT_FIRST, DIRECT_LAST, DIRECT_ROWS=12, DIRECT_COLS=88 };
enum { PROMPT_UNAVAILABLE=-3, PROPOSAL_UNAVAILABLE, CLIPBOARD_UNAVAILABLE, COPY_IDLE,
       PROMPT_COPIED, PROPOSAL_COPIED, FOLDER_COPIED, COPY_PENDING };
static const char *direct_names[]={"My usual agent","Claude Code","Codex","Gemini CLI","Antigravity","OpenCode","Cursor","VS Code","Windsurf"};
static const char *direct_keys[]={"","claude-code","codex","gemini","antigravity","opencode","cursor","vscode","windsurf"};
enum { DIRECT_COUNT=SDL_arraysize(direct_keys) };
static struct {
    SDL_Process *reader;
    Uint64 until;
    GLuint picture;
    char revision[65],roles[DIRECT_COUNT],project[128];
    int client,role,page,pages;
    bool preview;
} direct;
static void direct_stop(void) {
    if(!direct.reader) return;
    int code;
    if(!SDL_WaitProcess(direct.reader,false,&code)) SDL_KillProcess(direct.reader,true);
    SDL_DestroyProcess(direct.reader);
    direct.reader=NULL;
}
static void direct_close(void) {
    direct_stop();
    if(direct.picture) glDeleteTextures(1,&direct.picture);
    memset(&direct,0,sizeof direct);
}
static void direct_open(void) {
    direct_close();
    if(message_issue()) return;
    if(s.kind==2 && *s.root) {
        const char *key=leaf(s.root);
        const char *letters="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ";
        if(*key && strchr(letters,*key) && strlen(key)<sizeof direct.project &&
           strspn(key,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")==strlen(key))
            SDL_strlcpy(direct.project,key,sizeof direct.project);
        // Never represent a draft or a changed file as a current saved preview.
        if(*direct.project && !s.external && !s.dirty && file_time(s.root,SHOT_FILE)>=game_time(s.root)) {
            char path[4200];
            SDL_snprintf(path,sizeof path,"%s/%s",s.root,SHOT_FILE);
            direct.picture=read_picture(path,SHOT_W,SHOT_H);
            if(!direct.picture) direct.picture=read_picture(path,2*SHOT_W,2*SHOT_H);
        }
    }
#ifndef _WIN32
    const char *base=SDL_GetBasePath(),*python=SDL_getenv("PARALLAX_PYTHON");
    char tool[4200];
    if(!base || SDL_snprintf(tool,sizeof tool,"%s../tools/direct_context.py",base)>=(int)sizeof tool) return;
    const char *args[]={python && *python?python:"python3","-I","-B",tool,s.directory,*direct.project?direct.project:NULL,NULL};
    direct.reader=SDL_CreateProcess(args,true);
    direct.until=SDL_GetTicks()+5000;
#endif
}
static char direct_saved(void) { return direct.client?direct.roles[direct.client-1]:0; }
static int direct_choice(void) {
    if(direct_saved()=='w') return 2;
    return direct.role?direct.role:direct_saved()=='a'?1:0;
}
static void direct_poll(void) {
    if(!direct.reader) return;
    int code;
    if(!SDL_WaitProcess(direct.reader,false,&code)) {
        if(SDL_GetTicks()>=direct.until) direct_stop();
        return;
    }
    // The helper returns either a digest or a dash, then eight role codes.
    char line[80]={0};
    SDL_IOStream *out=SDL_GetProcessOutput(direct.reader);
    size_t n=out && !code?SDL_ReadIO(out,line,sizeof line-1):0;
    SDL_DestroyProcess(direct.reader);
    direct.reader=NULL;
    char *space=strchr(line,' ');
    if(!space || n!=(size_t)(space-line)+DIRECT_COUNT+1 || line[n-1]!='\n' ||
       strspn(space+1,"aw-")!=DIRECT_COUNT-1) return;
    *space=0;
    if(strcmp(line,"-") && !team_digest(line)) return;
    memcpy(direct.roles,space+1,DIRECT_COUNT-1);
    if(*direct.project && team_digest(line)) SDL_strlcpy(direct.revision,line,sizeof direct.revision);
}
static bool direct_prompt(char *out,size_t cap) {
    int role=direct_choice();
    if(!setup_prompt(out,cap,direct.client?direct_keys[direct.client]:"CLIENT",
                    role==2?"worker":role==1?"author":"ROLE")) return false;
    // Keep the generic Hub prompt identical to ./start --message. Only append
    // bounded identifiers, never scene content, draft text or live selection.
    char extra[512];
    if(direct.client) {
        SDL_snprintf(extra,sizeof extra," Use client %s. Stop if this is a different client.",direct_keys[direct.client]);
        if(SDL_strlcat(out,extra,cap)>=cap) return false;
    }
    if(role && SDL_strlcat(out,role==2?" Keep proposal-only access (worker). Never widen it.":
                          " I prefer edits (author). Confirm first and never widen an existing grant.",cap)>=cap) return false;
    if(*direct.project) {
        SDL_snprintf(extra,sizeof extra," Check the saved project %s with project_inspect.",direct.project);
        if(SDL_strlcat(out,extra,cap)>=cap) return false;
        if(*direct.revision && !s.external) {
            SDL_snprintf(extra,sizeof extra," Compare revision %s and stop if it changed.",direct.revision);
            if(SDL_strlcat(out,extra,cap)>=cap) return false;
        }
    }
    return true;
}
static int direct_key(SDL_Keycode k) {
    if(k==SDLK_ESCAPE) return direct.preview?DIRECT_VIEW:CANCEL;
    if(k==SDLK_F2) return CANCEL;
    if(k==SDLK_V) return DIRECT_VIEW;
    if(k==SDLK_C || k==SDLK_RETURN || k==SDLK_KP_ENTER) return COPY_MESSAGE;
    if(k==SDLK_L) return DIRECT_PATH;
    if(direct.preview) {
        if(k==SDLK_HOME) return DIRECT_FIRST;
        if(k==SDLK_END) return DIRECT_LAST;
        if(k==SDLK_PAGEUP || k==SDLK_LEFT) return DIRECT_PREV;
        if(k==SDLK_PAGEDOWN || k==SDLK_RIGHT) return DIRECT_NEXT;
        return 0;
    }
    if(k==SDLK_LEFT) return DIRECT_CLIENT_BACK;
    if(k==SDLK_RIGHT) return DIRECT_CLIENT_NEXT;
    if(k==SDLK_1) return DIRECT_EDIT;
    if(k==SDLK_2) return DIRECT_PROPOSE;
    return k==SDLK_P?COPY_MCP:0;
}
static void direct_action(int a) {
    char text[25088];
    // The keyboard must respect the same unavailable actions as the buttons.
    // Back and Copy path stay available even when a folder disappears.
    if(a!=DIRECT_PATH && !(a==DIRECT_VIEW && direct.preview) && message_issue()) {
        s.copied=0;
        return;
    }
    if(a==COPY_MESSAGE) {
        // A fast click should still include the last saved revision. Cancel
        // pending copy on a change of client, role, dialog or window focus.
        if(direct.reader && (*direct.project || direct.client)) { s.copied=COPY_PENDING; return; }
        s.copied=!direct_prompt(text,sizeof text)?PROMPT_UNAVAILABLE:
                 SDL_SetClipboardText(text)?PROMPT_COPIED:CLIPBOARD_UNAVAILABLE;
        if(s.copied<0) { direct.preview=true; s.nhits=0; }
    } else if(a==COPY_MCP) s.copied=mcp_issue()?PROPOSAL_UNAVAILABLE:copy_mcp()?PROPOSAL_COPIED:CLIPBOARD_UNAVAILABLE;
    else if(a==DIRECT_PATH) s.copied=SDL_SetClipboardText(s.directory)?FOLDER_COPIED:CLIPBOARD_UNAVAILABLE;
    else if(a==DIRECT_VIEW) {
        direct.preview=!direct.preview;
        direct.page=s.copied=0;
        s.nhits=0;
    } else if(a==DIRECT_FIRST) direct.page=0;
    else if(a==DIRECT_LAST) direct.page=SDL_max(0,direct.pages-1);
    else if(a==DIRECT_PREV && direct.page>0) direct.page--;
    else if(a==DIRECT_NEXT && direct.page+1<direct.pages) direct.page++;
    else if(a==DIRECT_CLIENT_BACK || a==DIRECT_CLIENT_NEXT) {
        direct.client=(direct.client+(a==DIRECT_CLIENT_NEXT?1:DIRECT_COUNT-1))%DIRECT_COUNT;
        direct.role=s.copied=0;
    } else if(a==DIRECT_EDIT || a==DIRECT_PROPOSE) {
        if(a==DIRECT_EDIT && direct_saved()=='w') return;
        int role=a==DIRECT_EDIT?1:2;
        direct.role=direct.role==role?0:role;
        s.copied=0;
    }
}
// A scrollable copy of the actual command is available even if the clipboard fails.
static void direct_view(float x,float y) {
    char text[25088];
    if(!direct_prompt(text,sizeof text)) SDL_strlcpy(text,"Check the games folder and the start launcher in this kit.",sizeof text);
    // Even the longest line occupies at least half a row unless it is the last.
    size_t start[2*sizeof text/DIRECT_COLS+3]={0},rows=0,end=strlen(text);
    for(size_t i=0;i<end;) {
        size_t next=SDL_min(i+DIRECT_COLS,end);
        if(next<end) {
            // Prefer whole words and never cut a UTF-8 path inside a character.
            size_t space=next;
            while(space>i && text[space-1]!=' ') space--;
            if(space>i+DIRECT_COLS/2) next=space;
            else {
                while(next>i+DIRECT_COLS/2 && (text[next]&0xc0)==0x80) next--;
            }
        }
        start[++rows]=i=next;
    }
    direct.pages=(int)((rows+DIRECT_ROWS-1)/DIRECT_ROWS);
    direct.page=SDL_min(direct.page,direct.pages-1);
    home_title(x,y+49,44,"Setup prompt");
    label(x,y+72,16,palette_ui->muted,"Review the message. Continue your conversation or add a new game idea.");
    horizon_well(x,y+115,1008,322,false);
    size_t row=(size_t)direct.page*DIRECT_ROWS;
    for(int i=0;i<DIRECT_ROWS && row<rows;i++,row++) {
        char line[DIRECT_COLS+1];
        size_t n=start[row+1]-start[row];
        memcpy(line,text+start[row],n); line[n]=0;
        // The inset stays dark in both Ink and Proof.
        mono(x+18,y+133+24*i,16,charcoal.text,line);
    }
    if(direct.pages>1) {
        char counter[32];
        SDL_snprintf(counter,sizeof counter,"Page %d of %d",direct.page+1,direct.pages);
        button(x+314,y+468,116,44,"Previous",direct.page?DIRECT_PREV:0,false);
        button(x+442,y+468,116,44,"Next",direct.page+1<direct.pages?DIRECT_NEXT:0,false);
        mono(x+578,y+482,14,palette_ui->muted,counter);
    }
    button(x,y+468,130,44,"Back   Esc",DIRECT_VIEW,false);
    button(x+776,y+468,232,44,"Copy setup prompt   C",message_issue()?0:COPY_MESSAGE,true);
}
static void direct_card(float x,float y) {
    const StudioPalette *p=body_palette();
    horizon_panel(x,y,454,512,12);
    // Crop the existing Split Sun art around the traveler. Label it separately
    // from the local thumbnail so an illustration is never mistaken for a save.
    bool cached=direct.picture && !s.external && !s.dirty;
    GLuint image=cached?direct.picture:landing_picture();
    if(image) {
        if(cached) {
            float span=(float)SHOT_W/SHOT_H*9/16;
            ui_part(image,x+2,y+2,450,394,0,(1-span)/2,1,span);
        } else ui_part(image,x+2,y+2,450,394,.296f,0,855.f/1840*16/9,1);
    } else stage_art(x+227,y+235);
    ui_rect(x+1,y+396,452,1,0,p->line);
    mono(x+20,y+414,13,p->accent,cached?"CACHED PROJECT PREVIEW":"SPLIT SUN  /  CONCEPT ART");
    if(*direct.project) {
        char last[96];
        clipped(x+20,y+440,414,19,p->text,direct.project);
        if(s.external) SDL_strlcpy(last,"Changed on disk. Recheck before editing.",sizeof last);
        else if(*direct.revision) SDL_snprintf(last,sizeof last,"Saved revision   %.16s",direct.revision);
        else SDL_strlcpy(last,direct.reader?"Reading last save...":"Check the last save in your agent.",sizeof last);
        mono(x+20,y+475,14,p->muted,last);
    } else {
        bold(x+20,y+440,19,p->text,"Keep your idea in the conversation.");
        label(x+20,y+475,16,p->muted,"Paste the prompt into your usual agent.");
    }
}
static void direct_options(float x,float y) {
    const StudioPalette *p=body_palette();
    const char *issue=message_issue();
    int choice=direct_choice();
    bool project=*direct.project;
    const char *title=project?"Use the last save":"Connect your agent";
    float size=SDL_min(52.f,500.f/ui_measure(UI_DISPLAY,1,title));
    home_title(x,y+49,size,title);
    label(x,y+72,16,project && s.dirty?p->accent:p->muted,
          project?s.dirty?"Unsaved changes stay here in Studio.":"Ask your agent to check the saved revision in chat.":
          "Copying grants no access. Confirm in your agent.");
    ui_rect(x,y+114,512,1,0,p->line);
    home_folder(x,y+131,p->muted);
    label(x+27,y+132,15,p->muted,"Games folder");
    button(x+393,y+125,119,34,"Copy path   L",DIRECT_PATH,false);
    clipped(x,y+166,512,16,p->text,s.directory);
    ui_rect(x,y+201,512,1,0,p->line);
    label(x,y+228,16,p->muted,"Agent");
    button(x+151,y+216,38,40,"<",issue?0:DIRECT_CLIENT_BACK,false);
    const char *name=direct_names[direct.client];
    bold(x+331-ui_measure(UI_BOLD,17,name)/2,y+226,17,p->text,name);
    button(x+474,y+216,38,40,">",issue?0:DIRECT_CLIENT_NEXT,false);
    for(int i=0;i<2;i++) {
        float left=x+262*i;
        bool on=choice==i+1,restricted=!i && direct_saved()=='w',disabled=issue || restricted;
        bool over=!disabled && inside(left,y+281,250,74);
        horizon_key(left,y+281,250,74,over,horizon_down(over),on);
        unsigned tone=disabled?p->disabled:p->text;
        ui_outline(left+16,y+300,13,13,6.5f,1.5f,on?p->accent:p->muted);
        if(on) ui_rect(left+19,y+303,7,7,3.5f,p->accent);
        bold(left+40,y+296,16,tone,i?"Propose changes   2":"Edit games   1");
        label(left+16,y+325,14,disabled?p->disabled:p->muted,
              i?with_keys("Review in Studio with {review}"):restricted?"Keep your current restriction":"Create and save in this folder");
        if(!disabled) hit(left,y+281,250,74,i?DIRECT_PROPOSE:DIRECT_EDIT);
    }
    const char *note=direct_saved()=='w'?"Saved for proposals only. Verify in your agent.":
        choice==2 && project?"Review each proposal before it changes your saved game.":
        choice==2?"Choose a saved game before proposing a change.":
        choice==1?"Edit access applies to every game in this folder.":"Choose here or decide in chat. No settings change here.";
    label(x,y+376,16,p->text,note);
    label(x,y+404,15,p->muted,"Your agent handles trust and checks the folder and access.");
    button(x,y+465,218,47,s.copied==PROMPT_COPIED?"Copy again   C":"Copy setup prompt   C",issue?0:COPY_MESSAGE,true);
    button(x+228,y+465,117,47,"Preview   V",issue?0:DIRECT_VIEW,false);
    button(x+355,y+465,157,47,"Proposal JSON   P",mcp_issue()?0:COPY_MCP,false);
}
static void agent_setup(void) {
    direct_poll();
    if(s.copied==COPY_PENDING) {
        if(s.focus_lost) s.copied=0;
        else if(!direct.reader) direct_action(COPY_MESSAGE);
    }
    float x=(s.w-1104)/2,y=(s.h-662)/2;
    const StudioPalette *p=body_palette();
    palette_ui=p;
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x050506d6);
    horizon_panel(x,y,1104,662,15);
    ui_rect(x+2,y+2,1100,55,10,STUDIO_CARBON);
    ui_rect(x+2,y+37,1100,20,0,STUDIO_CARBON);
    palette_ui=&charcoal;
    lockup(x+25,y+19,135);
    ui_rect(x+183,y+16,1,25,0,charcoal.line);
    bold(x+206,y+19,16,charcoal.text,"Connect agent");
    button(x+954,y+10,128,36,direct.preview?"Close":"Close   Esc",CANCEL,false);
    palette_ui=p;
    if(direct.preview) direct_view(x+48,y+84);
    else {
        direct_card(x+48,y+84);
        direct_options(x+544,y+84);
    }
    ui_rect(x+1,y+622,1102,1,0,p->line);
    const char *issue=message_issue();
    const char *status=s.copied==FOLDER_COPIED?"Games folder copied.":issue?issue:
        s.copied==PROMPT_UNAVAILABLE?"Could not prepare the prompt. Check the games folder and start launcher.":
        s.copied==PROPOSAL_UNAVAILABLE?"Create a project to use Proposal JSON. You can still copy the setup prompt.":
        s.copied==CLIPBOARD_UNAVAILABLE?"Clipboard unavailable. Check your clipboard and try again.":
        s.copied==COPY_PENDING?"Checking saved settings before copying...":
        s.copied==PROMPT_COPIED?"Copied. Paste into your agent and check access in chat.":
        s.copied==PROPOSAL_COPIED?with_keys("Copied manual proposal settings. Review changes with {review}."):
        direct.preview && direct.pages>1?"Left / Right   Change page        Home / End   First / Last        Esc   Back":
        direct.preview?"Message preview. Copying leaves your client settings alone.":
        "Left / Right   Choose agent        1 / 2   Choose access        Esc   Cancel";
    clipped(x+26,y+635,1036,15,issue || s.copied<0?p->warning:p->muted,status);
}
