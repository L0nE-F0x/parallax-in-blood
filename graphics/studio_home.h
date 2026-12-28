// Welcome illustration, baked from the procedural model in tools/render_welcome.py.
// Load once per GL context, even for a missing or invalid optional illustration.
static GLuint illustration;
static bool tried_art;
static void close_art(void) {
    if(illustration) glDeleteTextures(1,&illustration);
    illustration=0;
    tried_art=false;
}
static void prepare_illustration(void) {
    if(tried_art) return;
    tried_art=true;
    char path[4096];
    SDL_PathInfo info;
    const char *base=SDL_GetBasePath();
    if(!base || SDL_snprintf(path,sizeof path,"%s../shaders/welcome.png",base)>=(int)sizeof path ||
       !SDL_GetPathInfo(path,&info) || info.type!=SDL_PATHTYPE_FILE || info.size>8*1024*1024) return;
    size_t bytes;
    unsigned char *source=SDL_LoadFile(path,&bytes);
    if(!source) return;
    int w,h,n;
    unsigned char *rgba=NULL;
    if(bytes==info.size && stbi_info_from_memory(source,(int)bytes,&w,&h,&n) && w==1440 && h==1280)
        rgba=stbi_load_from_memory(source,(int)bytes,&w,&h,&n,4);
    SDL_free(source);
    if(!rgba) return;
    GLint old,row;
    glGetIntegerv(GL_TEXTURE_BINDING_2D,&old);
    glGetIntegerv(GL_UNPACK_ROW_LENGTH,&row);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,0);
    glGenTextures(1,&illustration);
    glBindTexture(GL_TEXTURE_2D,illustration);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA8,w,h,0,GL_RGBA,GL_UNSIGNED_BYTE,rgba);
    glGenerateMipmap(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D,(GLuint)old);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,row);
    stbi_image_free(rgba);
}
static void landing_key(float x,float y,float w,const char *key,const char *title,int id) {
    bool over=inside(x,y,w,48);
    unsigned tone=over?palette_ui->accent:palette_ui->muted;
    ui_rect(x,y+9,36,29,5,palette_ui->tile);
    ui_outline(x,y+9,36,29,5,1,over?tone:palette_ui->line);
    mono(x+18-ui_measure(UI_MONO,13,key)/2,y+15,13,tone,key);
    label(x+46,y+14,15,over?tone:palette_ui->text,title);
    hit(x,y,w,48,id);
}
static void landing(void) {
    float x=(s.w-1168)*.5f,y=(s.h-610)*.5f+19;
    ui_rect(0,0,s.w,s.h,0,palette_ui->canvas);
    topbar();
    mono(198,20,13,palette_ui->muted,"WELCOME");
    search_button(327,12);
    button(s.w-398,11,134,34,"Theme   ▾",THEME_MENU,false);
    button(s.w-254,11,118,34,"Settings",SETTINGS,false);
    button(s.w-126,11,104,34,"About",ABOUT,false);
    palette_ui=body_palette();
    float cx=x+858,cy=y+365;
    for(int i=-7;i<=7;i++) {
        float shift=i*23.f,a=23.f*(7-abs(i));
        unsigned line=s.proof?0x9a746e40:0xe8b8bc22;
        ui_line(cx+shift-a,cy+(shift+a)*.48f,cx+shift+a,cy+(shift-a)*.48f,1,line);
        ui_line(cx+shift-a,cy-(shift+a)*.48f,cx+shift+a,cy-(shift-a)*.48f,1,line);
    }
    prepare_illustration();
    if(illustration) ui_image(illustration,cx-300,y-5,600,533.33f);
    else stage_art(cx,cy);
    mono(x+3,y+57,14,palette_ui->muted,"3D GAME ENGINE   /   NATIVE EDITOR");
    ui_heading(x-4,y+164,84,palette_ui->text,"Parallax");
    mono(x+3,y+214,15,palette_ui->muted,"BUILT WITH");
    blood(x+112,y+194,162);
    label(x+3,y+273,20,palette_ui->text,"Build your first level from an empty grid.");
    label(x+3,y+307,18,palette_ui->muted,"Shape it by hand or review edits from your agents.");
    bool over=inside(x,y+385,248,58);
    ui_rect(x,y+385,248,58,6,s.proof?(over?0xb70e2cff:0xd2203dff):(over?0xff6073ff:0xff425aff));
    bold(x+22,y+400,18,s.proof?0xffffffff:0x13080aff,"Enter Parallax");
    float tx=x+(over?221:217);
    unsigned arrow=s.proof?0xffffffff:0x13080aff;
    ui_line(tx-20,y+414,tx,y+414,2,arrow);
    ui_line(tx-8,y+406,tx,y+414,2,arrow);
    ui_line(tx-8,y+422,tx,y+414,2,arrow);
    hit(x,y+385,248,58,ENTER_APP);
    button(x+267,y+385,164,58,"Take the tour   F1",TOUR,false);
    ui_rect(x,y+523,1168,1,0,palette_ui->line);
    landing_key(x,y+545,201,"N","New project",NEW);
    landing_key(x+205,y+545,202,"O","Open project",OPEN);
    landing_key(x+419,y+545,212,"F2","Connect agents",CONNECT);
    landing_key(x+644,y+545,200,"F12","Switch theme",THEME);
    button(x+982,y+549,186,40,"Explore samples  →",SAMPLES,false);
    float credit=footer_credit(x+1168,s.h-39,14);
    clipped(x,s.h-39,credit-x-20,13,*s.log[0]?palette_ui->warning:palette_ui->muted,
        *s.log[0]?s.log[0]:"Parallax 0.1.0   /   Blood 0.0.24");
}
static void update_confirm(void) {
    float x=s.w/2-282,y=s.h/2-133;
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040407cb);
    ui_rect(x,y,564,266,7,palette_ui->panel);
    ui_outline(x,y,564,266,7,1,palette_ui->line);
    bold(x+26,y+23,21,palette_ui->text,"Verify and install this local update?");
    clipped(x+26,y+72,512,15,palette_ui->accent,leaf(s.path));
    label(x+26,y+115,14,palette_ui->muted,"The SDK checks the signature and installs a separate version.");
    label(x+26,y+141,14,palette_ui->muted,"Your running version and launcher will stay unchanged.");
    button(x+26,y+197,156,42,"Cancel",CANCEL,false);
    button(x+331,y+197,207,42,"Verify and install",CONFIRM,true);
}
