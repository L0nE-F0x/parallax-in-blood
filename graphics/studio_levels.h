// The levels of a game: their names at the head of the Outliner, the menu
// below it, and the question Blood asks before a step that cannot be undone.
// Every decision is made in level_page.blood.
enum { MENU_LEVELS=3310, MENU_HERE, MENU_SHAPE, MENU_GAME, LEVEL_OPEN=3320, LEVELS_PAGE=3332, PLAY_START, ASK=3340, ANSWER, LEVEL_MOST=12, ANSWERS=3 };
_Static_assert(LEVEL_OPEN+LEVEL_MOST==LEVELS_PAGE,"level codes overlap");
static struct { int n,at; char name[LEVEL_MOST][41],row[LEVEL_MOST][48]; } levels;
static struct { int n,main; char line[2+ANSWERS][256]; } ask;

// Lines of text, each ended by a newline, into fixed fields.
static bool take_lines(const char *text,size_t n,char *out,size_t each,int count) {
    for(int i=0;i<count;i++,out+=each) {
        const char *end=n?memchr(text,'\n',n):NULL;
        if(!end || (size_t)(end-text)>=each) return false;
        size_t k=(size_t)(end-text);
        for(size_t c=0;c<k;c++) if(text[c]<32 || text[c]>126) return false;
        memcpy(out,text,k);
        out[k]=0;
        text=end+1; n-=k+1;
    }
    return !n;
}
// No levels: the game has one scene, or this is no game.
int px_levels(int count,int at,const char *text,size_t n) {
    levels.n=0;
    if(count<0 || count>LEVEL_MOST || at<0 || at>=SDL_max(count,1) || (n && !text) ||
       !take_lines(text,n,levels.name[0],sizeof levels.name[0],count)) return -1;
    for(int i=0;i<count;i++) SDL_snprintf(levels.row[i],sizeof levels.row[i],"%d   %s",i+1,levels.name[i]);
    levels.n=count; levels.at=at;
    return 0;
}
// A title, an explanation and two or three answers. The last one changes
// nothing, and Escape gives it. Enter gives answer `main`.
int px_ask(int answers,int main,const char *text,size_t n) {
    if(s.pending || answers<2 || answers>ANSWERS || main<0 || main>=answers || !text ||
       !take_lines(text,n,ask.line[0],sizeof ask.line[0],2+answers)) return -1;
    ask.n=answers; ask.main=main;
    s.pending=ASK; s.choice=main; s.nhits=0; s.drag=false;
    return 0;
}
static int ask_action(int a) {
    if(a==CANCEL || a==QUIT) a=ANSWER+ask.n-1;
    if(a<ANSWER || a>=ANSWER+ask.n) return 0;
    s.pending=0; s.nhits=0;
    return a;
}
static void ask_draw(void) {
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x020509bf);
    float w=468,tall=sheet_wrap(0,0,w-50,14,0,ask.line[1],false),h=tall+146;
    float x=s.w/2-w/2,y=s.h/2-h/2;
    horizon_panel(x,y,w,h,14);
    clipped(x+25,y+24,w-50,19,palette_ui->text,ask.line[0]);
    float top=sheet_top,bottom=sheet_bottom;
    sheet_top=0; sheet_bottom=s.h;
    sheet_wrap(x+25,y+60,w-50,14,palette_ui->muted,ask.line[1],true);
    sheet_top=top; sheet_bottom=bottom;
    float each=(w-48-12*(ask.n-1))/ask.n;
    for(int i=0;i<ask.n;i++) button(x+24+i*(each+12),y+h-62,each,42,ask.line[2+i],ANSWER+i,i==ask.main);
}
