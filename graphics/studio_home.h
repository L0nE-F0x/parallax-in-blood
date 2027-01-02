// Welcome illustration, baked from the procedural model in tools/render_welcome.py.
// Load once per GL context, even for a missing or invalid optional illustration.
static GLuint illustration;
static bool tried_art;
static void close_art(void) {
    if(illustration) glDeleteTextures(1,&illustration);
    if(starter_art) glDeleteTextures(1,&starter_art);
    illustration=starter_art=0;
    tried_art=tried_starters=false;
}
static GLuint prepare_illustration(void) {
    if(!tried_art) illustration=load_picture("welcome.png",1440,1280);
    tried_art=true;
    return illustration;
}
// After a finished game was made in the Hub: the four steps from playing to
// changing it. They tick themselves off. Kept outside of `s`, because the
// editor starts with a fresh one.
// The last starter is Wide Valley. Its one-click action must stay independent
// of the tutorial, including as more starters are added.
enum { FIRST_CLOSE=STARTER+STARTERS+1, FIRST_PICK, FIRST_CARD=-2 };
CODES_FIT(FIRST_CLOSE,2,KEYS);
static struct { bool on; int done,undo; } first;
static void first_steps(float x,float floor,float room) {
    if(!first.on || s.kind!=2 || s.review[0]) return;
    // Each step counts only after the one before it.
    if(first.done==0 && s.mode==1) first.done=1;
    // A game opens with nothing selected, so any selection was made by hand.
    bool picked=!s.none && s.count;
    if(first.done==1 && !s.mode && picked) first.done=2;
    if(first.done==2) { if(!first.undo) first.undo=s.undo+1; else if(s.undo>=first.undo) first.done=3; }
    if(first.done==3 && s.mode==1) first.done=4;
    // A playtest counts even though its whole frame belongs to the game.
    if(s.mode || s.maximized || s.handle) return;
    static const char *steps[]={"Play it","Select an object","Change it in Behavior","Play your version"};
    static const char *names[]={"{play}","{next}","{behavior-page}","{play}"};
    const int go[]={PLAY,s.count?FIRST_PICK:0,SHEET_TAB+1,PLAY};
    // A low view shows only the step that is next, or the card would hide the level.
    bool all=room>=560;
    float h=all?184:78,y=floor-h;
    horizon_panel(x,y,308,h,12);
    hit(x,y,308,h,FIRST_CARD); // Blank space must not select the scene behind it.
    char title[48];
    SDL_snprintf(title,sizeof title,all || first.done==4?"%s":"%s   %d / 4",first.done==4?"That is the whole loop":"Make it yours",first.done+1);
    bold(x+18,y+14,15,palette_ui->text,title);
    button(x+258,y+10,36,26,"x",FIRST_CLOSE,false);
    for(int i=all?0:SDL_min(first.done,3);i<(all?4:SDL_min(first.done,3)+1);i++) {
        float yy=y+(all?48+i*32:46);
        bool done=i<first.done || (i==1 && picked),now=i==first.done,over=now && go[i] && inside(x+8,yy-4,292,28);
        if(over) ui_rect(x+8,yy-4,292,28,4,palette_ui->hover);
        ui_rect(x+18,yy,18,18,9,done?palette_ui->accent:palette_ui->tile);
        ui_outline(x+18,yy,18,18,9,1.5f,done||now?palette_ui->accent:palette_ui->line);
        if(done) { ui_line(x+22,yy+9,x+26,yy+13,2,0xffffffff); ui_line(x+26,yy+13,x+32,yy+5,2,0xffffffff); }
        (now?bold:label)(x+48,yy,14,done?palette_ui->muted:palette_ui->text,steps[i]);
        const char *key=with_keys(names[i]);
        float width=ui_measure(UI_MONO,12,key);
        if(width+ui_measure(now?UI_BOLD:UI_SANS,14,steps[i])<=228)
            mono(x+288-width,yy+2,12,palette_ui->muted,key);
        if(now && go[i]) hit(x+8,yy-4,292,28,go[i]);
    }
}
// Original Split Sun concept art. Keep it separate from the project pictures
// and load only the theme in use. The small procedural stage is the fallback.
static struct { GLuint picture; bool tried; } welcome_art[2];
static void horizon_close_welcome(void) {
    for(int i=0;i<2;i++) if(welcome_art[i].picture) glDeleteTextures(1,&welcome_art[i].picture);
    memset(welcome_art,0,sizeof welcome_art);
}
static GLuint landing_picture(void) {
    int i=s.proof?1:0;
    if(!welcome_art[i].tried) {
        welcome_art[i].tried=true;
        welcome_art[i].picture=load_picture(i?"studio-welcome-proof.png":"studio-welcome-ink.png",1840,855);
    }
    return welcome_art[i].picture;
}
static bool landing_art(float y,float h) {
    GLuint art=landing_picture();
    if(!art) {
        prepare_illustration();
        float side=SDL_min(h*.93f,s.w*.43f);
        if(illustration) ui_art(illustration,s.w*.73f-side/2,y+h/2-side*4/9,side,side*8/9);
        else stage_art(s.w*.73f,y+h*.6f);
        return false;
    }
    // Cover the image area, keeping the horizon at the same 71% anchor as
    // the approved composition. A tall window needs extra contrast at left.
    float scale=SDL_max(s.w/1840.f,h/855.f),w=1840*scale,high=855*scale;
    ui_clip_rows(y,y+h);
    ui_art(art,(s.w-w)*.71f,y+(h-high)/2,w,high);
    if(w>s.w*1.25f) ui_shade(0,y,s.w*.7f,h,false,s.proof?0xf5f5f3d8:0x0c0c0dd8);
    ui_unclip();
    return true;
}
static void landing(void) {
    ui_rect(0,0,s.w,s.h,0,palette_ui->canvas);
    home_header();
    float h=s.h-100,cy=56+h/2,x=s.w*.061f;
    bool art=landing_art(56,h);
    float size=SDL_min(118.f,s.w*.082f);
    float width=ui_measure(UI_DISPLAY,size,"WELCOME TO");
    if(width>s.w*.39f) size*=s.w*.39f/width;
    ui_label(UI_DISPLAY,x,cy-size*.88f,size,palette_ui->text,"WELCOME TO");
    home_title(x,cy+.16f*size,size,"STUDIO");
    label(x,cy+size*.16f+34,22,palette_ui->text,"Make games by hand or with an agent.");
    float y=cy+size*.16f+102;
    home_action(x,y,208,56,"Enter Parallax",inside(x,y,208,56));
    hit(x,y,208,56,ENTER_APP);
    // This opens a real project selected by the creator.
    x+=222;
    bool over=inside(x,y,188,56),down=horizon_down(over);
    palette_ui=&charcoal;
    horizon_key(x,y,188,56,over,down,false);
    home_folder(x+23,y+18+down,0xdde1e8ff);
    bold(x+53,y+17+down,18,charcoal.text,"Open project");
    hit(x,y,188,56,OPEN);
    palette_ui=body_palette();
    home_footer("Studio preview    /    Blood 0.0.26",art?"Split Sun  ·  Concept art":"Parallax Studio");
}
static void update_confirm(void) {
    float x=s.w/2-282,y=s.h/2-133;
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040407cb);
    horizon_panel(x,y,564,266,14);
    bold(x+26,y+23,21,palette_ui->text,"Verify and install this local update?");
    clipped(x+26,y+72,512,15,palette_ui->accent,leaf(s.path));
    label(x+26,y+115,14,palette_ui->muted,"The SDK checks the signature and installs a separate version.");
    label(x+26,y+141,14,palette_ui->muted,"Your running version and launcher will stay unchanged.");
    button(x+26,y+197,156,42,"Cancel",CANCEL,false);
    button(x+331,y+197,207,42,"Verify and install",CONFIRM,true);
}
