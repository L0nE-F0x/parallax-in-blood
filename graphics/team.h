// Included in studio.c. A single asynchronous reviewer reads the trusted SDK
// child through its non-blocking pipe. Python owns snapshots and revision locks.
// Only the parent GL thread may decode and upload a completed review strip.
#include "stb_image.h"
enum {
    TEAM_OPEN=218, TEAM_REFRESH=740, TEAM_PREV, TEAM_NEXT, TEAM_REJECT, TEAM_APPROVE,
    TEAM_OLD, TEAM_NEW, TEAM_DIFF, TEAM_UP, TEAM_DOWN,
    TEAM_LIMIT=8*1024*1024+34816, TEAM_ROWS=12
};
static struct {
    bool open,valid,conflict;
    int index,total,command,pane,page,lines,focus,drawn;
    char token[65],revision[65],author[161],task[161],status[32],message[256];
    char text[1200][42];
    GLuint image[3];
    SDL_Process *process;
    char *reply;
    size_t used;
} board;

static void team_release(void) {
    if(board.image[0]) glDeleteTextures(3,board.image);
    memset(board.image,0,sizeof(board.image));
    free(board.reply); board.reply=NULL; board.used=0;
    if(board.process) SDL_DestroyProcess(board.process);
    board.process=NULL; board.valid=false;
    board.focus=board.drawn=0;
}
static void team_close(void) {
    team_release();
    memset(&board,0,sizeof(board));
}
static bool team_image(const unsigned char *bytes,int size) {
    int w,h,c;
    if(size<8 || size>8*1024*1024 || memcmp(bytes,"\x89PNG\r\n\032\n",8) ||
       !stbi_info_from_memory(bytes,size,&w,&h,&c) || w!=2400 || h!=450) return false;
    unsigned char *pixels=stbi_load_from_memory(bytes,size,&w,&h,&c,4);
    if(!pixels) return false;
    GLint texture,previous;
    glGetIntegerv(GL_TEXTURE_BINDING_2D,&texture);
    glGetIntegerv(GL_UNPACK_ROW_LENGTH,&previous);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,w);
    glGenTextures(3,board.image);
    for(int i=0;i<3;i++) {
        glBindTexture(GL_TEXTURE_2D,board.image[i]);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA8,800,h,0,GL_RGBA,GL_UNSIGNED_BYTE,pixels+i*800*4);
    }
    glPixelStorei(GL_UNPACK_ROW_LENGTH,previous);
    glBindTexture(GL_TEXTURE_2D,(GLuint)texture);
    stbi_image_free(pixels);
    return glGetError()==GL_NO_ERROR && board.image[0] && board.image[1] && board.image[2];
}
static bool team_digest(const char *v) {
    return strlen(v)==64 && strspn(v,"0123456789abcdef")==64;
}
static bool team_lines(const char *src) {
    // Break at operation boundaries, wrap long values and retain every line.
    while(*src) {
        const char *end=strstr(src," / ");
        size_t count=end?(size_t)(end-src):strlen(src);
        while(count) {
            if(board.lines>=1200) return false;
            size_t n=count>40?40:count;
            if(count>40) for(size_t k=40;k>20;--k) if(src[k]==' ') { n=k; break; }
            if(!copy(board.text[board.lines++],42,src,n)) return false;
            src+=n; count-=n;
            while(count && *src==' ') { src++; count--; }
        }
        if(!end) break;
        src=end+3;
    }
    return board.lines>0;
}
static void team_fail(const char *message) {
    SDL_strlcpy(board.message,message,sizeof(board.message));
    team_release();
}
static void team_start(int action,int index) {
    if(board.process) return;
    team_release();
    board.command=action; board.page=board.lines=0; board.conflict=false;
    board.author[0]=board.task[0]=board.message[0]=board.status[0]=0;
    char tool[4096],number[24],level[24];
    const char *base=SDL_GetBasePath(),*py=SDL_getenv("PARALLAX_PYTHON");
    if(!py || !*py) py="python3";
    if(!base || SDL_snprintf(tool,sizeof(tool),"%s../tools/team.py",base)>=(int)sizeof(tool)) {
        team_fail("Could not locate tools/team.py"); return;
    }
    bool read=action==TEAM_REFRESH;
    SDL_snprintf(number,sizeof(number),"%d",index);
    SDL_snprintf(level,sizeof level,"%d",levels.n?levels.at+1:1);
    const char *args[]={py,"-I","-B",tool,s.root,read?"show":action==TEAM_APPROVE?"approve":"reject",
                        read?number:board.token,read?"--panel":board.revision,
                        action==TEAM_APPROVE?"--panel":NULL,action==TEAM_APPROVE?level:NULL,NULL};
    board.reply=malloc(TEAM_LIMIT);
    if(!board.reply || !(board.process=SDL_CreateProcess(args,true))) team_fail("Check Python 3 and the local SDK.");
}
static int team_receive(int exit_code) {
    char *fields[9],*p=board.reply,*end=memchr(p,'\n',board.used);
    if(!end || end-p>34816 || memchr(p,0,(size_t)(end-p))) goto error;
    *end=0;
    int count=0;
    for(;;) {
        if(count==9) goto error;
        fields[count++]=p;
        p=strchr(p,'\t');
        if(!p) break;
        *p++=0;
    }
    if(count==2 && !strcmp(fields[0],"ERROR")) { team_fail(fields[1]); return 0; }
    if(exit_code || strcmp(fields[0],"OK")) goto error;
    if(board.command!=TEAM_REFRESH) {
        if(count!=2 || end+1!=board.reply+board.used) goto error;
        notice(fields[1]);
        bool reload=board.command==TEAM_APPROVE;
        team_close(); s.nhits=0;
        return reload?RELOAD:0;
    }
    if(count!=9 || !team_digest(fields[4])) goto error;
    for(int i=1;i<=2;i++) if(!*fields[i] || strlen(fields[i])>2 || strspn(fields[i],"0123456789")!=strlen(fields[i])) goto error;
    int index=atoi(fields[1]),total=atoi(fields[2]);
    if(total>16 || (total && index>=total)) goto error;
    board.index=index; board.total=total;
    if(!total) {
        team_fail(with_keys("No proposals yet. Connect an agent with {agents} and ask it for a change, then refresh."));
        return 0;
    }
    if(!team_digest(fields[3]) || !copy(board.author,sizeof(board.author),fields[5],strlen(fields[5])) ||
       !copy(board.task,sizeof(board.task),fields[6],strlen(fields[6])) || !team_lines(fields[7]) ||
       !copy(board.status,sizeof(board.status),fields[8],strlen(fields[8]))) goto error;
    board.conflict=!strcmp(board.status,"conflict");
    if(!board.conflict) {
        if(strcmp(board.status,"ready") && strcmp(board.status,"rebased")) goto error;
        if(!team_image((unsigned char *)end+1,(int)(board.used-(size_t)(end+1-board.reply)))) goto error;
    }
    SDL_strlcpy(board.token,fields[3],65);
    SDL_strlcpy(board.revision,fields[4],65);
    board.valid=true;
    free(board.reply); board.reply=NULL; board.used=0;
    return 0;
error:
    team_fail("Invalid review response. Check the SDK and refresh.");
    return 0;
}
static int team_poll(void) {
    if(!board.process) return 0;
    SDL_IOStream *pipe=SDL_GetProcessOutput(board.process);
    if(!pipe) { team_fail("The review pipe closed unexpectedly."); return 0; }
    for(int i=0;i<32;i++) {
        size_t remaining=TEAM_LIMIT-board.used;
        if(!remaining) { team_fail("Review response too large."); return 0; }
        size_t got=SDL_ReadIO(pipe,board.reply+board.used,remaining>32768?32768:remaining);
        board.used+=got;
        if(got) continue;
        SDL_IOStatus state=SDL_GetIOStatus(pipe);
        if(state==SDL_IO_STATUS_NOT_READY) return 0;
        if(state!=SDL_IO_STATUS_EOF) { team_fail("Could not read the review."); return 0; }
        int code;
        if(!SDL_WaitProcess(board.process,false,&code)) return 0;
        SDL_DestroyProcess(board.process); board.process=NULL;
        return team_receive(code);
    }
    return 0;
}
static bool team_clean(void) { return !s.mode && !s.dirty && !s.external && !s.draft && *s.root; }
// A decision has no direct shortcut. Enter only runs a button that had a
// visible focus ring on the last draw of the same review.
static int team_key(const SDL_KeyboardEvent *e) {
    SDL_Keycode k=e->key;
    if(k==SDLK_ESCAPE || k==SDLK_F4) return CANCEL;
    if(board.process || e->repeat || (e->mod&(SDL_KMOD_CTRL|SDL_KMOD_GUI|SDL_KMOD_ALT))) return 0;
    if(k==SDLK_TAB) {
        int at=-1;
        bool back=(e->mod&SDL_KMOD_SHIFT)!=0;
        for(int i=0;i<s.nhits;i++) if(s.hits[i].action==board.focus) at=i;
        if(s.nhits) {
            if(at<0 && back) at=0;
            board.focus=s.hits[(at+s.nhits+(back?-1:1))%s.nhits].action;
        }
        board.drawn=0;
        return 0;
    }
    if(k==SDLK_RETURN || k==SDLK_KP_ENTER || k==SDLK_SPACE) return board.focus==board.drawn?board.focus:0;
    if(k==SDLK_LSHIFT || k==SDLK_RSHIFT) return 0;
    board.focus=board.drawn=0;
    if(k==SDLK_LEFT || k==SDLK_RIGHT) return k==SDLK_LEFT?TEAM_PREV:TEAM_NEXT;
    if(k==SDLK_PAGEUP || k==SDLK_PAGEDOWN) return k==SDLK_PAGEUP?TEAM_UP:TEAM_DOWN;
    if(k>='1' && k<='3') return TEAM_OLD+(int)k-'1';
    return k==SDLK_R?TEAM_REFRESH:0;
}
static int team_action(int a) {
    if(board.process && (board.command!=TEAM_REFRESH || (a!=CANCEL && a!=QUIT))) return 0;
    if(a==CANCEL || a==QUIT) { team_close(); s.nhits=0; return a==QUIT?QUIT:0; }
    if(a==TEAM_REFRESH) team_start(a,board.index);
    if(!board.valid) return 0;
    if(a==TEAM_PREV && board.index>0) team_start(TEAM_REFRESH,board.index-1);
    if(a==TEAM_NEXT && board.index+1<board.total) team_start(TEAM_REFRESH,board.index+1);
    if(a>=TEAM_OLD && a<=TEAM_DIFF) board.pane=a-TEAM_OLD;
    if(a==TEAM_UP && board.page) board.page--;
    if(a==TEAM_DOWN && (board.page+1)*TEAM_ROWS<board.lines) board.page++;
    if(a==TEAM_REJECT || (a==TEAM_APPROVE && team_clean() && !board.conflict)) team_start(a,board.index);
    return 0;
}
static void team_draw(void) {
    s.nhits=0;
    char buf[160];
    float x=(s.w-1190)/2,y=(s.h-662)/2,r=x+850;
    bool busy=board.process!=NULL,preview=board.valid && !board.conflict;
    ui_rect(0,0,s.w,s.h,0,0x02070adf);
    horizon_panel(x,y,1190,662,18);
    bold(x+26,y+21,21,palette_ui->text,"Agent review");
    clipped(x+205,y+26,380,15,palette_ui->muted,s.name);
    SDL_snprintf(buf,sizeof(buf),"%02d / %02d",board.total?board.index+1:0,board.total);
    horizon_well(x+660,y+17,89,32,false);
    mono(x+704-ui_measure(UI_MONO,14,buf)*.5f,y+24,14,0xf5f5f3ff,buf);
    button(x+764,y+15,94,38,"Previous",board.valid && board.index?TEAM_PREV:0,false);
    button(x+867,y+15,85,38,"Next",board.valid && board.index+1<board.total?TEAM_NEXT:0,false);
    button(x+961,y+15,100,38,"Refresh",busy?0:TEAM_REFRESH,false);
    button(x+1070,y+15,94,38,"Close",busy && board.command!=TEAM_REFRESH?0:CANCEL,false);
    ui_rect(x+26,y+73,800,450,7,palette_ui->canvas);
    if(preview) ui_image(board.image[board.pane],x+26,y+73,800,450);
    else {
        const char *state=busy?(board.command==TEAM_REFRESH?"Rendering the comparison...":"Recording your decision..."):
            board.conflict?"Conflict with the saved project":"Agent inbox";
        bold(x+56,y+243,22,palette_ui->text,state);
        clipped(x+56,y+287,733,15,palette_ui->warning,board.message);
    }
    const char *panes[]={"Saved","Proposed","Difference"};
    for(int i=0;i<3;i++) {
        float px=x+26+134*i;
        bool over=preview && inside(px,y+540,124,39);
        horizon_key(px,y+540,124,39,over,horizon_down(over),preview && board.pane==i);
        bold(px+(124-ui_measure(UI_BOLD,13,panes[i]))*.5f,y+551+horizon_down(over),13,
             preview?palette_ui->text:palette_ui->disabled,panes[i]);
        hit(px,y+540,124,39,preview?TEAM_OLD+i:0);
    }
    mono(x+448,y+551,12,palette_ui->muted,preview?"1 / 2 / 3   Compare at the same camera":"R   Refresh     Esc   Close");
    ui_rect(r,y+73,314,506,12,palette_ui->canvas);
    ui_outline(r,y+73,314,506,12,1,palette_ui->line);
    if(board.valid) {
        mono(r+17,y+88,14,board.conflict?palette_ui->coral:palette_ui->accent,board.status);
        SDL_snprintf(buf,sizeof(buf),"%.12s",board.revision);
        mono(r+194,y+89,12,palette_ui->muted,buf);
        clipped(r+17,y+118,282,18,palette_ui->text,board.author);
        const char *task=board.task;
        for(int line=0;line<5 && *task;line++) {
            size_t n=strlen(task);
            if(n>34) {
                n=34;
                for(size_t k=34;k>17;k--) if(task[k]==' ') { n=k; break; }
            }
            copy(buf,sizeof(buf),task,n);
            mono(r+17,y+151+18*line,13,palette_ui->muted,buf);
            task+=n;
            while(*task==' ') task++;
        }
        ui_rect(r+17,y+245,280,1,0,palette_ui->line);
        for(int i=0;i<TEAM_ROWS;i++) {
            int row=i+board.page*TEAM_ROWS;
            if(row<board.lines) mono(r+17,y+258+21*i,11,board.conflict?palette_ui->coral:palette_ui->text,board.text[row]);
        }
        int pages=(board.lines+TEAM_ROWS-1)/TEAM_ROWS;
        SDL_snprintf(buf,sizeof(buf),"Page %d / %d",board.page+1,pages);
        mono(r+18,y+532,13,palette_ui->muted,buf);
        button(r+196,y+521,45,34,"<",board.page?TEAM_UP:0,false);
        button(r+248,y+521,45,34,">",board.page+1<pages?TEAM_DOWN:0,false);
    }
    const char *note=busy?"":!board.valid?"Refresh to check for proposals, or close to return to the scene.":
        board.conflict?"Conflict. Ask the agent to revise this proposal or reject it.":
        s.external?"Project changed on disk. Close and reload before approval.":
        s.dirty?"Save or undo your edits before approving.":
        s.draft?"Close and recover or combine the local draft. Save to keep it or undo to discard it.":
        "Approval saves a recovery snapshot and reloads the scene.";
    clipped(x+26,y+594,790,14,board.valid && (!team_clean() || board.conflict)?palette_ui->warning:palette_ui->text,note);
    if(!busy) mono(x+26,y+622,12,palette_ui->muted,"Tab   Move focus     Enter   Choose     Esc   Close     Arrows   Proposals     R   Refresh");
    button(r,y+599,123,42,"Reject",board.valid?TEAM_REJECT:0,false);
    if(board.valid) ui_outline(r,y+599,123,42,11,1,0xff786872);
    button(r+134,y+599,180,42,"Approve",preview && team_clean()?TEAM_APPROVE:0,true);
    board.drawn=0;
    for(int i=0;i<s.nhits;i++) if(s.hits[i].action==board.focus) {
        Hit h=s.hits[i];
        key_ring(h.x,h.y,h.w,h.h,10);
        board.drawn=board.focus;
    }
    if(!board.drawn) board.focus=0;
}
