// The Behavior and Game tabs of the inspector. Blood describes them as rows,
// this file lays the rows out, scrolls them and reports codes. It knows no
// gameplay: every name, range and value arrives as text.
enum { SHEET=4000, SHEET_LAST=6999, SHEET_TAB=7000, SHEET_LIGHT=7003, SHEET_ESC=7010, MAKE_GAME=7011,
       SHEET_ROWS=400, SHEET_INTS=6, SHEET_BYTES=40000 };
CODES_FIT(DROP_A,PROP_SLOTS,SHEET);
enum { ROW_HEAD, ROW_STEP, ROW_PICK, ROW_SWITCH, ROW_CHIP, ROW_BUTTON, ROW_NOTE, ROW_TEXT, ROW_CARD };
typedef struct { int kind,code,less,more,state,color; const char *name,*value; float y; } SheetRow;
// Shared with studio_line.blood. Only the adapter knows the font, SDL
// keycodes and clipboard. All input spans are borrowed for one call.
typedef struct { char text[204]; int32_t length,limit,cursor,anchor,first; } FieldLine;
_Static_assert(sizeof(FieldLine)==224,"FieldLine layout");
enum { LINE_TYPE, LINE_ALL, LINE_HOME, LINE_END, LINE_LEFT, LINE_RIGHT, LINE_BACK, LINE_DELETE };
void px_line_begin(FieldLine *,int32_t,const char *,size_t);
void px_line_edit(FieldLine *,int32_t,int32_t,int32_t,const char *,size_t);
int32_t px_line_window(FieldLine *,const float *,size_t,float);
void px_line_at(FieldLine *,const float *,size_t,float,int32_t);
static struct {
    bool on,picking,choosing;
    int reveal,focus;
    float before_choose;
    int tab,badge,key,n;
    SheetRow row[SHEET_ROWS];
    char text[SHEET_BYTES];
    float scroll,height,view;
    // One field at a time is typed in place.
    int field,sent,end;
    FieldLine line;
    char before[204];
    float start,widths[200];
} sheet;

static void sheet_clear(void) { memset(&sheet,0,sizeof sheet); }
// The controls of a row from left to right, or 0.
static int sheet_part(const SheetRow *r,int part) {
    int code=part==0?r->code:part==1?r->less:part==2?r->state:r->more;
    return code>=SHEET && code<=SHEET_LAST?code:0;
}
// Codes are new after every change. The keyboard keeps its place by name, or
// by row when the control has changed its name, such as a switch.
typedef struct { int row,part,kind; char name[64]; } SheetPlace;
static SheetPlace sheet_place(int code) {
    SheetPlace p={-1,0,0,""};
    if(code) for(int i=0;i<sheet.n;i++) for(int k=0;k<4;k++) if(sheet_part(&sheet.row[i],k)==code) {
        p.row=i; p.part=k; p.kind=sheet.row[i].kind;
        SDL_strlcpy(p.name,sheet.row[i].name,sizeof p.name);
        return p;
    }
    return p;
}
static int sheet_again(const SheetPlace *p,bool same) {
    int best=-1;
    for(int i=0;i<sheet.n;i++) {
        const SheetRow *r=&sheet.row[i];
        if(r->kind!=p->kind || strncmp(r->name,p->name,sizeof p->name-1) || !sheet_part(r,p->part)) continue;
        if(best<0 || abs(i-p->row)<abs(best-p->row)) best=i;
    }
    if(best<0 && same && p->row<sheet.n && sheet.row[p->row].kind==p->kind) best=p->row;
    return best<0?0:sheet_part(&sheet.row[best],p->part);
}
// Bring the row of a control into view, whole.
static void sheet_show(int code) {
    int i=sheet_place(code).row;
    if(i<0) return;
    float y=sheet.row[i].y,end=i+1<sheet.n?sheet.row[i+1].y:sheet.height;
    if(end>sheet.scroll+sheet.view-6) sheet.scroll=end-sheet.view+6;
    if(y<sheet.scroll+6) sheet.scroll=y-6;
}
int px_sheet(const int *head,size_t h,const int *v,size_t n,const char *text,size_t length) {
    if(!h) { sheet_clear(); return 0; }
    if((h!=4 && h!=6) || !head || n%SHEET_INTS || n/SHEET_INTS>SHEET_ROWS || (n && !v) || length>=SHEET_BYTES ||
       (length && !text) || (unsigned)head[0]>2 || head[1]<0) return -1;
    // Blood sends whole UTF-8 and every line ends in a newline.
    if(length) memcpy(sheet.text,text,length);
    sheet.text[length]=0;
    bool same=sheet.key==head[3] && sheet.tab==head[0];
    SheetPlace now=sheet_place(focused_action),last=sheet_place(focus_last);
    if(!same) sheet.scroll=0;
    if(head[2]==2 && !sheet.choosing) {
        sheet.before_choose=sheet.scroll;
        focus_clear();
    }
    if(head[2]!=2 && sheet.choosing && same) sheet.scroll=sheet.before_choose;
    sheet.reveal=h==6 && !(sheet.choosing && head[2]==2)?head[4]:0;
    sheet.choosing=head[2]==2;
    sheet.focus=h==6?head[5]:0;
    sheet.on=true; sheet.tab=head[0]; sheet.badge=head[1]; sheet.picking=head[2]==1; sheet.key=head[3];
    sheet.n=0;
    char *at=sheet.text;
    for(size_t i=0;i<n/SHEET_INTS;i++) {
        const int *r=v+i*SHEET_INTS;
        SheetRow row={r[0],r[1],r[2],r[3],r[4],r[5],"","",0};
        if((unsigned)r[0]>ROW_CARD) return -1;
        for(int k=1;k<4;k++) if(r[k] && (r[k]<SHEET || r[k]>SHEET_LAST) && !((r[0]==ROW_TEXT || r[0]==ROW_BUTTON || r[0]==ROW_CHIP) && k==2)) return -1;
        if(r[0]==ROW_STEP && r[4] && (r[4]<SHEET || r[4]>SHEET_LAST)) return -1;
        for(int k=0;k<2;k++) {
            char *end=strchr(at,'\n');
            if(!end) return -1;
            *end=0;
            if(k) row.value=at; else row.name=at;
            at=end+1;
        }
        sheet.row[sheet.n++]=row;
    }
    if(now.row>=0) focused_action=sheet_again(&now,same);
    if(last.row>=0) focus_last=sheet_again(&last,same);
    return *at?-1:0;
}
// What was typed into the field whose code Blood just received.
int px_sheet_text(char *out,size_t n) {
    size_t length=strlen(sheet.line.text);
    if(!out || n<length) return -1;
    memcpy(out,sheet.line.text,length);
    return (int)length;
}

// For tests: the code of a control by its visible name. The next frame shows
// it, scrolled into view when needed. Part 0 presses, 1 and 2 step, 3 types, 4 searches all text.
int px_sheet_find(const char *name,int part) {
    // Prefer the When and At selectors over earlier card summaries
    // starting with the same word. Keep prefix matching as a fallback.
    for(int pass=0;pass<2;pass++) for(int i=0;i<sheet.n;i++) {
        const SheetRow *r=&sheet.row[i];
        if(part==5 && r->kind!=ROW_CHIP) continue;
        if(part==4) { if(strstr(r->name,name) || strstr(r->value,name)) return 0; continue; }
        const char *label=*r->name?r->name:r->value;
        if(pass ? strncmp(label,name,strlen(name)) : strcmp(label,name)) continue;
        int code=part==1?r->less:part==2?r->more:part==3?(r->kind==ROW_TEXT?r->code:r->state):r->code;
        if(code>=SHEET) return code;
    }
    return -1;
}
int px_sheet_code(const char *name,int part) {
    int code=px_sheet_find(name,part),i=sheet_place(code>=SHEET?code:0).row;
    if(i>=0) {
        float y=sheet.row[i].y;
        if(y<sheet.scroll || y+70>sheet.scroll+sheet.view) sheet.scroll=y-60;
    }
    return code;
}

// Every control of the open page in turn, also those scrolled away. 0: a gap,
// -1: past the end. `show` brings it into view.
int px_sheet_control(int i,bool show) {
    if(i<0 || i>=sheet.n*4) return -1;
    const SheetRow *r=&sheet.row[i/4];
    int code=i%4==0?r->code:i%4==1?r->less:i%4==2?r->more:r->state;
    if(code<SHEET || code>SHEET_LAST) return 0;
    if(show && (r->y<sheet.scroll || r->y+70>sheet.scroll+sheet.view)) sheet.scroll=r->y-60;
    return code;
}

static void sheet_type(const char *text) {
    px_line_edit(&sheet.line,LINE_TYPE,0,0,text,SDL_strnlen(text,200));
}
static void sheet_edit(const SheetRow *r) {
    if(!SDL_StartTextInput(s.window)) { notice("Text entry is unavailable."); return; }
    bool number=r->kind==ROW_STEP;
    sheet.field=number?r->state:r->code;
    // Placeholders are display only. Leave units out of a number.
    const char *text=r->kind==ROW_TEXT && r->state?"":r->value;
    size_t n=number?strspn(text,"-0123456789."):strlen(text);
    px_line_begin(&sheet.line,number?12:r->less,text,n);
    SDL_strlcpy(sheet.before,sheet.line.text,sizeof sheet.before);
    sheet.end=0;
    s.drag=false;
}
// Returns the code of a changed field, or 0.
static int sheet_done(bool keep) {
    int code=sheet.field;
    if(!code) return 0;
    sheet.field=0;
    SDL_StopTextInput(s.window);
    return keep && strcmp(sheet.line.text,sheet.before)?code:0;
}
static int sheet_key(SDL_Keycode k,bool ctrl,bool shift) {
    if(k==SDLK_ESCAPE || k==SDLK_RETURN || k==SDLK_KP_ENTER || k==SDLK_TAB) {
        int at=sheet.field;
        sheet.sent=sheet_done(k!=SDLK_ESCAPE);
        // Whoever came here by keyboard goes on from here. Tab takes the next one.
        if(at && at==focus_last) {
            focused_action=at;
            if(k==SDLK_TAB) focus_step(shift);
        }
        return sheet.sent;
    }
    if(ctrl && k==SDLK_V) {
        char *t=SDL_GetClipboardText();
        if(t) sheet_type(t);
        SDL_free(t);
        return 0;
    }
    FieldLine *f=&sheet.line;
    if(ctrl && (k==SDLK_X || k==SDLK_C) && f->cursor!=f->anchor) {
        char selection[204];
        int n=SDL_abs(f->cursor-f->anchor);
        memcpy(selection,f->text+SDL_min(f->cursor,f->anchor),n);
        selection[n]=0;
        if(!SDL_SetClipboardText(selection)) { notice("Could not copy the selection."); return 0; }
        if(k==SDLK_X) px_line_edit(f,LINE_DELETE,0,0,NULL,0);
        return 0;
    }
    int op=ctrl && k==SDLK_A?LINE_ALL:k==SDLK_HOME?LINE_HOME:k==SDLK_END?LINE_END:
        k==SDLK_LEFT?LINE_LEFT:k==SDLK_RIGHT?LINE_RIGHT:
        k==SDLK_BACKSPACE?LINE_BACK:k==SDLK_DELETE?LINE_DELETE:0;
    if(op) px_line_edit(f,op,ctrl,shift,NULL,0);
    return 0;
}
// A click on a field starts typing. Other codes go to Blood.
static int sheet_click(int code) {
    // Enter already closed this field, so its code is an answer, not a click.
    if(code==sheet.sent) { sheet.sent=0; return code; }
    for(int i=0;i<sheet.n;i++) {
        const SheetRow *r=&sheet.row[i];
        if((r->kind==ROW_TEXT && r->code==code) || (r->kind==ROW_STEP && r->state==code)) { sheet_edit(r); return 0; }
    }
    return code;
}

// ---- Layout ----------------------------------------------------------------
static float sheet_top,sheet_bottom;
// Omit tiny fragments of a control at either edge. The same condition
// governs drawing and hit registration. Tall paragraphs can span the view.
static bool sheet_seen(float y,float h) {
    return fminf(y+h,sheet_bottom)-fmaxf(y,sheet_top)>=fminf(h*.5f,15);
}
static void sheet_hit(float x,float y,float w,float h,int code) {
    float a=fmaxf(y,sheet_top),b=fminf(y+h,sheet_bottom);
    if(code && !s.mode && sheet_seen(y,h)) hit(x,a,w,b-a,code);
}
static bool sheet_over(float x,float y,float w,float h) {
    return !s.mode && s.my>=sheet_top && s.my<sheet_bottom && inside(x,y,w,h);
}
// Units and arrows are not plain ASCII, which is all clipped() keeps.
static void sheet_text(float x,float y,float w,unsigned c,const char *t) {
    if(ui_width(13,t)<=w) label(x,y,13,c,t);
    else clipped(x,y,w,13,c,t);
}
static float sheet_wrap(float x,float y,float w,float size,unsigned c,const char *t,bool draw) {
    char line[256]="";
    float step=size*1.42f;
    while(*t) {
        size_t n=strcspn(t," "),have=strlen(line);
        if(n>100) n=100;
        // A word without spaces may be wider than the box, such as a file name.
        char word[101];
        SDL_snprintf(word,sizeof word,"%.*s",(int)n,t);
        while(n>1 && ui_width(size,word)>w) word[--n]=0;
        char next[380];
        SDL_snprintf(next,sizeof next,"%s%s%.*s",line,have?" ":"",(int)n,t);
        if(have && (ui_width(size,next)>w || strlen(next)>=sizeof line)) {
            if(draw && sheet_seen(y,step)) label(x,y,size,c,line);
            y+=step;
            SDL_snprintf(line,sizeof line,"%.*s",(int)n,t);
        } else SDL_strlcpy(line,next,sizeof line);
        t+=n; t+=strspn(t," ");
    }
    if(*line) { if(draw && sheet_seen(y,step)) label(x,y,size,c,line); y+=step; }
    return y;
}
// Shared by fields, settings and popovers. The recessed bed stays dark even
// on Proof paper. Keep its selection and warning ink independent of the page.
static const unsigned well_text=0xf5f5f3ff,well_muted=0xb4bcc6ff,well_selection=0x873a35ff;
static void choice_tick(float x,float y,unsigned ink) {
    ui_line(x-5,y,x-1.5f,y+3.5f,1.7f,ink);
    ui_line(x-1.5f,y+3.5f,x+6,y-4,1.7f,ink);
}
static void choice_row(float x,float y,float w,float h,bool on,bool over) {
    if(!on && !over) return;
    const StudioPalette *p=palette_ui;
    ui_rect(x,y,w,h,7,on?p->selected:p->hover);
    if(on) {
        ui_line(x+1,y+6,x+1,y+h-6,2,p->accent);
        ui_line(x+7,y+.5f,x+w-7,y+.5f,1,0xffded135);
    }
    if(over) ui_outline(x,y,w,h,7,1,p==&ivory?0x592a242b:0xf4e9e335);
}
// A two-pixel white ring outside the control, with a two-pixel dark gap.
static void key_ring(float x,float y,float w,float h,float radius) {
    ui_outline(x-2.5f,y-2.5f,w+5,h+5,radius+2.5f,5,0x08080bff);
    ui_outline(x-3,y-3,w+6,h+6,radius+3,2,0xffffffff);
}
static void field_switch(float x,float y,float w,float h,bool on,bool over,bool enabled) {
    float d=h-6,cx=x+(on?w-h*.5f:h*.5f),cy=y+h*.5f;
    ui_rect(x,y,w,h,h*.5f,!enabled?0x333338ff:on?0xbf3025ff:0x19191eff);
    ui_outline(x,y,w,h,h*.5f,1,over?0xff9c8cff:0x9398a199);
    ui_line(x+h*.5f,y+h-1.5f,x+w-h*.5f,y+h-1.5f,1,0xf2faff26);
    ui_rect(cx-d*.5f,cy-d*.5f,d,d,d*.5f,enabled?0xbfc4cdff:0x878991ff);
    if(enabled) {
        ui_rect(cx-d*.46f,cy-d*.49f,d*.92f,d*.89f,d*.45f,0xededefff);
        ui_rect(cx-d*.31f,cy-d*.39f,d*.48f,d*.32f,d*.16f,0xffffffd9);
    }
}
// The stepper ends share a single recessed bed with the value. Keep each
// existing hit rectangle, including its sheet clip, independent of the ink.
static void field_end(float x,float y,float w,float h,bool plus,bool enabled,bool over) {
    float cx=x+w*.5f,cy=y+h*.5f;
    if(enabled && over) {
        ui_rect(x+2,y+2,w-4,h-4,6,0xe5f0ff22);
        if(horizon_down(over)) cy++;
    }
    unsigned ink=enabled?well_text:0x74777eff;
    ui_line(cx-5,cy,cx+5,cy,1.5f,ink);
    if(plus) ui_line(cx,cy-5,cx,cy+5,1.5f,ink);
}
static void sheet_value(float x,float y,float w,float h,const char *text,int code,bool centre,const char *placeholder) {
    if(!sheet_seen(y,h)) return;
    bool typing=code && sheet.field==code,over=!typing && code && sheet_over(x,y,w,h);
    if(!centre) horizon_well(x,y,w,h,typing || over);
    if(typing) {
        FieldLine *f=&sheet.line;
        float edges[201]={0};
        for(int i=0;i<f->length;i++) {
            sheet.widths[i]=ui_width(13,(char[]){f->text[i],0});
            edges[i+1]=edges[i]+sheet.widths[i];
        }
        int end=px_line_window(f,sheet.widths,(size_t)f->length,w-20);
        if(end<f->first || end>f->length) return;
        sheet.end=end;
        sheet.start=x+9;
        float origin=sheet.start-edges[f->first];
        int lo=SDL_max(f->first,SDL_min(f->cursor,f->anchor));
        int hi=SDL_min(end,SDL_max(f->cursor,f->anchor));
        if(hi>lo) ui_rect(origin+edges[lo],y+5,edges[hi]-edges[lo],h-10,2,well_selection);
        char t[204];
        memcpy(t,f->text+f->first,end-f->first);
        t[end-f->first]=0;
        label(sheet.start,y+(h-13)*.5f-2,13,well_text,t);
        ui_rect(origin+edges[f->cursor],y+6,1.5f,h-12,0,hi>lo?well_text:charcoal.accent);
    } else if(centre) {
        float tw=fminf(w-8,ui_width(13,text));
        sheet_text(x+(w-tw)*.5f,y+(h-13)*.5f-2,w-6,s.mode?well_muted:well_text,text);
    } else sheet_text(x+9,y+(h-13)*.5f-2,w-16,*text && !s.mode?well_text:well_muted,*text?text:placeholder);
    sheet_hit(x,y,w,h,code);
}
static void sheet_button(float x,float y,float w,float h,const char *title,int code,int state) {
    bool over=code && sheet_over(x,y,w,h);
    if(!sheet_seen(y,h)) return;
    bool on=state==1 && code && !s.mode;
    bool down=horizon_down(over);
    if(on) horizon_primary(x,y,w,h,over,down);
    else horizon_key(x,y,w,h,over,down,false);
    float tw=fminf(w-10,ui_measure(UI_BOLD,13,title));
    bold(x+(w-tw)*.5f,y+(h-13)*.5f-1+down,13,!code || s.mode?palette_ui->disabled:on?0xffffffff:palette_ui->text,title);
    sheet_hit(x,y,w,h,code);
}
// Chips without a name are swatches.
static float sheet_chip_width(const SheetRow *r) {
    if(!*r->name) return 28;
    return (r->color>=0?18:0)+ui_width(13,r->name)+22;
}

// Keep geometry bounded, with room for the rounded corners outside the clip.
static void sheet_box(float x,float y,float w,float h,float r,unsigned fill,unsigned line) {
    float a=fmaxf(y,sheet_top-20),b=fminf(y+h,sheet_bottom+20);
    if(b-a<2*r) return;
    ui_rect(x,a,w,b-a,r,fill);
    if(line) ui_outline(x,a,w,b-a,r,1,line);
}
static float sheet_rows(float x,float y,float w,bool draw) {
    const StudioPalette *p=palette_ui;
    for(int i=0;i<sheet.n;i++) {
        const SheetRow *r=&sheet.row[i];
        if(!draw) sheet.row[i].y=y;
        bool seen=draw && sheet_seen(y,r->kind==ROW_TEXT?64:29);
        switch(r->kind) {
        case ROW_HEAD:
            if(i) y+=10;
            if(seen) {
                mono(x,y+6,12,p->accent,r->name);
                if(*r->value) label(x+w-ui_width(12,r->value),y+5,12,p->muted,r->value);
            }
            y+=30;
            break;
        case ROW_STEP:
            if(seen) {
                float extra=SDL_clamp(ui_width(13,r->value)+16-76,0.f,40.f);
                sheet_text(x,y+6,w-140-extra,p->muted,r->name);
                float bx=x+w-134-extra;
                bool typing=r->state && sheet.field==r->state;
                horizon_well(bx,y,134+extra,29,typing || sheet_over(bx,y,134+extra,29));
                field_end(bx,y,26,29,false,r->less && !s.mode,sheet_over(bx,y,26,29));
                sheet_hit(bx,y,26,29,r->less);
                sheet_value(bx+29,y,76+extra,29,r->value,r->state,true,NULL);
                field_end(x+w-26,y,26,29,true,r->more && !s.mode,sheet_over(x+w-26,y,26,29));
                sheet_hit(x+w-26,y,26,29,r->more);
            }
            y+=35;
            break;
        case ROW_PICK:
            if(seen) {
                float bx=*r->name?x+w-(w<300?146:190):x,bw=x+w-bx;
                bool over=r->code && sheet_over(bx,y,bw,29);
                if(*r->name) sheet_text(x,y+6,bx-x-8,p->muted,r->name);
                horizon_key(bx,y,bw,29,over,horizon_down(over),r->state);
                float tx=bx+10;
                if(r->color>=0) {
                    ui_rect(tx,y+7,15,15,4,(unsigned)r->color<<8|255u);
                    ui_outline(tx,y+7,15,15,4,1,p->line);
                    tx+=22;
                }
                sheet_text(tx,y+6,bx+bw-tx-22,s.mode?p->disabled:p->text,r->value);
                float ay=y+(r->state?17:12);
                ui_line(bx+bw-17,ay,bx+bw-13,ay+(r->state?-4:4),1.6f,p->muted);
                ui_line(bx+bw-13,ay+(r->state?-4:4),bx+bw-9,ay,1.6f,p->muted);
                sheet_hit(bx,y,bw,29,r->code);
            }
            y+=35;
            break;
        case ROW_SWITCH:
            if(seen) {
                sheet_text(x,y+6,w-56,p->muted,r->name);
                field_switch(x+w-42,y+4,42,21,r->state,sheet_over(x,y,w,29),!s.mode && r->code);
                sheet_hit(x,y,w,29,r->code);
            }
            y+=33;
            break;
        case ROW_CHIP: {
            if(r->less) {
                // Pages, not actions: one quiet strip with the open page lit.
                int columns=r->less,count=0;
                while(i+count<sheet.n && sheet.row[i+count].kind==ROW_CHIP && sheet.row[i+count].less==columns) count++;
                float cw=(w-8)/columns,tall=(float)((count+columns-1)/columns)*30+8;
                if(draw) sheet_box(x,y,w,tall,8,p->canvas,p->line);
                for(int k=0;k<count;k++) {
                    float cx=x+4+cw*(float)(k%columns),cy=y+4+30*(float)(k/columns);
                    r=&sheet.row[i+k];
                    if(!draw) { sheet.row[i+k].y=cy; continue; }
                    if(!sheet_seen(cy,30)) continue;
                    bool over=r->code && sheet_over(cx,cy,cw,30);
                    if(r->state || over) horizon_key(cx+1,cy+1,cw-2,28,over,horizon_down(over),r->state);
                    int font=r->state?UI_BOLD:UI_SANS;
                    float tw=ui_measure(font,13,r->name);
                    unsigned ink=s.mode?p->disabled:r->state || over?p->text:p->muted;
                    if(font==UI_BOLD) bold(cx+(cw-tw)*.5f,cy+6,13,ink,r->name);
                    else label(cx+(cw-tw)*.5f,cy+6,13,ink,r->name);
                    sheet_hit(cx,cy,cw,30,r->code);
                }
                i+=count-1;
                y+=tall+4;
                break;
            }
            // Chips flow until the line is full.
            float cx=x;
            for(;i<sheet.n && sheet.row[i].kind==ROW_CHIP;i++) {
                r=&sheet.row[i];
                float cw=fminf(w,sheet_chip_width(r));
                if(cx>x && cx+cw>x+w) { cx=x; y+=34; }
                if(!draw) sheet.row[i].y=y;
                if(draw && sheet_seen(y,28)) {
                    bool over=r->code && sheet_over(cx,y,cw,28);
                    horizon_key(cx,y,cw,28,over,horizon_down(over),r->state);
                    float tx=cx+11;
                    if(!*r->name) ui_rect(cx+5,y+5,18,18,4,(unsigned)r->color<<8|255u);
                    else if(r->color>=0) { ui_rect(tx-2,y+7,14,14,4,(unsigned)r->color<<8|255u); tx+=18; }
                    sheet_text(tx,y+5,cx+cw-tx-7,s.mode || !r->code?p->disabled:p->text,r->name);
                    sheet_hit(cx,y,cw,28,r->code);
                }
                cx+=cw+6;
            }
            i--;
            y+=38;
            break;
        }
        case ROW_BUTTON: {
            int count=1;
            while(count<3 && i+count<sheet.n && sheet.row[i+count].kind==ROW_BUTTON && sheet.row[i+count].less==0 && r->less==0) count++;
            // Names that do not fit side by side get a line each.
            for(int k=0;k<count;k++)
                if(ui_measure(UI_BOLD,13,sheet.row[i+k].name)>(w-8*(count-1))/count-16) { count=1; break; }
            float bw=(w-8*(count-1))/count;
            for(int k=0;k<count && !draw;k++) sheet.row[i+k].y=y;
            for(int k=0;k<count;k++) if(draw)
                sheet_button(x+k*(bw+8),y,bw,33,sheet.row[i+k].name,sheet.row[i+k].code,sheet.row[i+k].state);
            i+=count-1;
            y+=42;
            break;
        }
        case ROW_NOTE: {
            unsigned c=r->state==1?p->warning:r->state==2?(palette_ui==&ivory?0x137751ff:0x8fe6bcff):p->muted;
            float inner=r->state?w-24:w;
            float end=sheet_wrap(0,0,inner,13,c,r->name,false),tall=end+(r->state?18:0);
            if(draw && sheet_seen(y,tall)) {
                if(r->state) {
                    bool over=r->code && sheet_over(x,y,w,tall);
                    sheet_box(x,y,w,tall,6,over?p->hover:p->tile,0);
                    sheet_box(x,y,3,tall,1.5f,c,0);
                    sheet_hit(x,y,w,tall,r->code);
                }
                sheet_wrap(x+(r->state?14:0),y+(r->state?8:0),inner,13,r->state?p->text:c,r->name,true);
            }
            y+=tall+(r->state?8:9);
            break;
        }
        case ROW_TEXT:
            if(seen) {
                const char *value=r->state?"":r->value;
                char left[24];
                SDL_snprintf(left,sizeof left,"%d / %d",(int)strlen(sheet.field==r->code?sheet.line.text:value),r->less);
                if(sheet_seen(y,20)) {
                    sheet_text(x,y,w-60,p->muted,r->name);
                    mono(x+w-ui_measure(UI_MONO,11,left),y+2,11,p->muted,left);
                }
                sheet_value(x,y+21,w,31,value,r->code,false,r->state?r->value:"Type here");
            }
            y+=62;
            break;
        case ROW_CARD: {
            float tall=sheet_wrap(0,0,w-24,13,0,r->name,false)+18;
            if(*r->value) tall+=18;
            if(draw && sheet_seen(y,tall)) {
                bool over=sheet_over(x,y,w,tall);
                sheet_box(x,y,w,tall,8,r->state?p->selected:over?p->hover:p->tile,p->line);
                if(r->state) sheet_box(x,y+6,2,tall-12,1,p->accent,0);
                sheet_wrap(x+12,y+8,w-24,13,p->text,r->name,true);
                if(*r->value) clipped(x+12,y+tall-25,w-24,12,p->muted,r->value);
                sheet_hit(x,y,w,tall,r->code);
            }
            y+=tall+8;
            break;
        }
        }
    }
    return y;
}

static const char *const sheet_tabs[]={"Object","Behavior","Game"};
static void sheet_header(float x,float w,float oy) {
    float each=(w-12)/3;
    for(int i=0;i<3;i++) {
        float bx=x+i*(each+6);
        bool on=i==sheet.tab,over=!s.mode && inside(bx,oy+102,each,28);
        if(on || over) horizon_key(bx,oy+102,each,28,over,horizon_down(over),on);
        float tw=ui_measure(UI_BOLD,13,sheet_tabs[i]);
        bool badge=i==2 && sheet.badge>0;
        float tx=bx+(each-tw-(badge?21:0))*.5f;
        bold(tx,oy+108,13,on?palette_ui->text:palette_ui->muted,sheet_tabs[i]);
        if(badge) {
            char n[8];
            SDL_snprintf(n,sizeof n,"%d",SDL_min(sheet.badge,99));
            ui_rect(tx+tw+6,oy+107,18,17,8.5f,palette_ui->warning);
            float nw=ui_measure(UI_BOLD,11,n);
            bold(tx+tw+15-nw*.5f,oy+109,11,palette_ui->canvas,n);
        }
        if(!s.mode) hit(bx,oy+102,each,28,SHEET_TAB+i);
    }
}
static void sheet_draw(float x,float w,float top,float inset) {
    sheet_top=top; sheet_bottom=s.h-30-inset;
    sheet.view=sheet_bottom-sheet_top;
    sheet.height=sheet_rows(x,0,w,false)+14;
    if(sheet.reveal) {
        for(int i=0;i<sheet.n;i++) if(sheet.row[i].code==sheet.reveal) {
            sheet.scroll=sheet.row[i].y-(sheet.choosing?48:8);
            for(int k=i+1;k<sheet.n;k++) if(sheet.row[k].code==sheet.focus) {
                sheet.scroll=fmaxf(sheet.scroll,sheet.row[k].y+50-sheet.view);
                focused_action=sheet.focus;
                break;
            }
            break;
        }
        sheet.focus=sheet.reveal=0;
    }
    sheet.scroll=SDL_clamp(sheet.scroll,0,fmaxf(0,sheet.height-sheet.view));
    ui_clip_rows(sheet_top,sheet_bottom);
    sheet_rows(x,top-sheet.scroll,w,true);
    ui_unclip();
    if(sheet.height>sheet.view) {
        float tall=fmaxf(28,sheet.view*sheet.view/sheet.height);
        float at=sheet_top+(sheet.view-tall)*sheet.scroll/(sheet.height-sheet.view);
        ui_rect(x+w+7,at,4,tall,2,palette_ui->hover);
    }
    // A field that scrolled away must not keep the keyboard.
    if(sheet.field) {
        bool there=false;
        for(int i=0;i<sheet.n;i++) there|=sheet.row[i].code==sheet.field || sheet.row[i].state==sheet.field;
        if(!there || s.mode) sheet_done(false);
    }
}
