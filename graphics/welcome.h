// Shared first-run and help views. Compiled only in the studio host.
#include "blood_mark.h"
static GLuint mark,sun,ink_logo,proof_logo;
static bool tried_identity;
static void horizon_close_welcome(void);
static void close_brand(void) {
    horizon_close_welcome();
    for(int i=0;i<3;i++) {
        if(horizon_art[i]) glDeleteTextures(1,&horizon_art[i]);
        horizon_art[i]=0;
        horizon_tried[i]=false;
    }
    if(mark) glDeleteTextures(1,&mark);
    if(sun) glDeleteTextures(1,&sun);
    if(ink_logo) glDeleteTextures(1,&ink_logo);
    if(proof_logo) glDeleteTextures(1,&proof_logo);
    mark=sun=ink_logo=proof_logo=0;
    tried_identity=false;
}
static void blood(float x,float y,float w) {
    if(!mark) {
        int a,b,channels;
        unsigned char *data=stbi_load_from_memory(blood_mark,sizeof blood_mark,&a,&b,&channels,4);
        if(data) {
            GLint old,row;
            glGetIntegerv(GL_TEXTURE_BINDING_2D,&old);
            glGetIntegerv(GL_UNPACK_ROW_LENGTH,&row);
            glPixelStorei(GL_UNPACK_ROW_LENGTH,0);
            glGenTextures(1,&mark);
            glBindTexture(GL_TEXTURE_2D,mark);
            glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
            glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
            glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
            glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA8,a,b,0,GL_RGBA,GL_UNSIGNED_BYTE,data);
            glBindTexture(GL_TEXTURE_2D,(GLuint)old);
            glPixelStorei(GL_UNPACK_ROW_LENGTH,row);
            stbi_image_free(data);
        }
    }
    if(mark) ui_image(mark,x,y,w,w*87/306);
    else bold(x,y,w*.21f,palette_ui->accent,"BLOOD");
}

// A PNG of exactly this size, or 0.
static GLuint studio_picture(const char *path,int width,int height,bool icon,bool premultiply) {
    SDL_PathInfo info;
    if(!SDL_GetPathInfo(path,&info) || info.type!=SDL_PATHTYPE_FILE || info.size>8*1024*1024) return 0;
    size_t bytes;
    SDL_IOStream *file=SDL_IOFromFile(path,"rb");
    if(!file) return 0;
    unsigned char *source=SDL_malloc((size_t)info.size);
    bytes=source?SDL_ReadIO(file,source,(size_t)info.size):0;
    SDL_CloseIO(file);
    if(!source || !bytes) { SDL_free(source); return 0; }
    int w,h,n;
    unsigned char *rgba=NULL;
    if(bytes==info.size && stbi_info_from_memory(source,(int)bytes,&w,&h,&n) && w==width && h==height)
        rgba=stbi_load_from_memory(source,(int)bytes,&w,&h,&n,4);
    SDL_free(source);
    if(!rgba) return 0;
    // Only the Horizon faces arrive as straight RGBA. GL_ONE expects
    // premultiplied colour at every mip level, including transparent edges.
    if(premultiply) for(size_t i=0;i<(size_t)w*h*4;i+=4)
        for(int c=0;c<3;c++) rgba[i+c]=(unsigned char)((rgba[i+c]*rgba[i+3]+127)/255);
    if(icon) {
        SDL_Window *window=s.window?s.window:SDL_GL_GetCurrentWindow();
        SDL_Surface *surface=SDL_CreateSurfaceFrom(w,h,SDL_PIXELFORMAT_RGBA32,rgba,w*4);
        if(window && surface) SDL_SetWindowIcon(window,surface);
        if(surface) SDL_DestroySurface(surface);
    }
    GLint old,row,pbo,skip_x,skip_y,alignment;
    glGetIntegerv(GL_PIXEL_UNPACK_BUFFER_BINDING,&pbo);
    glGetIntegerv(GL_UNPACK_SKIP_PIXELS,&skip_x);
    glGetIntegerv(GL_UNPACK_SKIP_ROWS,&skip_y);
    glGetIntegerv(GL_UNPACK_ALIGNMENT,&alignment);
    glBindBuffer(GL_PIXEL_UNPACK_BUFFER,0);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS,0);
    glPixelStorei(GL_UNPACK_SKIP_ROWS,0);
    glPixelStorei(GL_UNPACK_ALIGNMENT,1);
    GLuint made;
    glGetIntegerv(GL_TEXTURE_BINDING_2D,&old);
    glGetIntegerv(GL_UNPACK_ROW_LENGTH,&row);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,0);
    glGenTextures(1,&made);
    glBindTexture(GL_TEXTURE_2D,made);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA8,w,h,0,GL_RGBA,GL_UNSIGNED_BYTE,rgba);
    glGenerateMipmap(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D,(GLuint)old);
    glPixelStorei(GL_UNPACK_ROW_LENGTH,row);
    glPixelStorei(GL_UNPACK_ALIGNMENT,alignment);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS,skip_x);
    glPixelStorei(GL_UNPACK_SKIP_ROWS,skip_y);
    glBindBuffer(GL_PIXEL_UNPACK_BUFFER,(GLuint)pbo);
    stbi_image_free(rgba);
    return made;
}
static GLuint read_picture(const char *path,int width,int height) {
    return studio_picture(path,width,height,false,false);
}
// The same from the SDK's shaders folder.
static GLuint load_picture(const char *name,int width,int height) {
    char path[4096];
    const char *base=SDL_GetBasePath();
    if(!base || SDL_snprintf(path,sizeof path,"%s../shaders/%s",base,name)>=(int)sizeof path) return 0;
    return studio_picture(path,width,height,!strcmp(name,"studio-mark.png"),
                          !strncmp(name,"studio-horizon-",15));
}

static void prepare_identity(void) {
    if(tried_identity) return;
    tried_identity=true;
    sun=load_picture("studio-mark.png",1024,1024);
    ink_logo=load_picture("studio-lockup-ink.png",1600,228);
    proof_logo=load_picture("studio-lockup-proof.png",1600,228);
    if(!sun || !ink_logo || !proof_logo)
        fprintf(stderr,"Parallax | Incomplete Studio artwork. Restore the studio-*.png files in shaders.\n");
}
static void emblem(float x,float y,float side) {
    if(sun) ui_art(sun,x,y,side,side);
    else ui_rect(x,y,side,side,side/2,primary_fill(false));
}
static void lockup(float x,float y,float width) {
    GLuint logo=palette_ui==&ivory?proof_logo:ink_logo;
    float height=width*228.f/1600.f;
    if(logo) ui_art(logo,x,y,width,height);
    else {
        emblem(x,y,height);
        bold(x+height*1.35f,y-height*.15f,height,palette_ui->text,"PARALLAX");
    }
}

// Isometric shapes for the start screen and primitive tray. Base point is
// the front bottom corner. Width, depth and height are in logical pixels.
static void block(float x,float y,float w,float d,float h,bool ramp,bool red) {
    float l=x-w,r=x+d,back=l+d;
    float ly=y-w*.44f,ry=y-d*.44f,by=ly-d*.44f;
    float front=ramp?0:h;
    unsigned top=red?0xff594cff:s.proof?0xd6ccc2ff:0xe6e2dbff;
    unsigned left=red?0xff392bff:0x969595ff;
    unsigned right=red?0xa21d14ff:0x5e5e63ff;
    ui_triangle(l,ly,x,y,l,ly-front,left);
    ui_triangle(x,y,x,y-front,l,ly-front,left);
    ui_triangle(x,y,r,ry,r,ry-h,right);
    ui_triangle(x,y,x,y-front,r,ry-h,right);
    ui_triangle(x,y-front,l,ly-front,r,ry-h,top);
    ui_triangle(l,ly-front,back,by-h,r,ry-h,top);
}
static void stage_art(float x,float y) {
    for(int i=-7;i<=7;i++) {
        unsigned tone=s.proof?(i==0?0xe7a1a6ff:0xdad3ccff):(i==0?0x713640ff:0x29292cff);
        float a=(7-abs(i))*21.f;
        float cx=x+i*21.f,cy=y+i*9.24f;
        ui_line(cx-a,cy+a*.44f,cx+a,cy-a*.44f,1,tone);
        ui_line(cx-a,2*y-cy-a*.44f,cx+a,2*y-cy+a*.44f,1,tone);
    }
    block(x+5,y-23,66,108,12,false,false);
    block(x+5,y-35,66,22,64,false,false);
    block(x+91,y-73,66,22,64,false,false);
    block(x+5,y-99,66,108,17,false,false);
    block(x-99,y+17,45,83,33,false,false);
    block(x+119,y+7,28,28,65,false,false);
    block(x-16,y+66,57,96,38,true,false);
    block(x+64,y+68,37,37,69,false,true);
}
// Shared by Welcome and the Hub. Only the primary action gets the red arc.
static void home_arrow(float x,float y,unsigned color) {
    ui_line(x-15,y,x,y,1.6f,color);
    ui_line(x-6,y-6,x,y,1.6f,color);
    ui_line(x-6,y+6,x,y,1.6f,color);
}
static void home_folder(float x,float y,unsigned color) {
    ui_line(x,y+3,x+6,y+3,1.5f,color);
    ui_line(x+6,y+3,x+9,y+5,1.5f,color);
    ui_line(x+9,y+5,x+16,y+5,1.5f,color);
    ui_line(x,y+7,x+16,y+7,1.5f,color);
    ui_line(x,y+3,x,y+16,1.5f,color);
    ui_line(x+16,y+5,x+16,y+16,1.5f,color);
    ui_line(x,y+16,x+16,y+16,1.5f,color);
}
static void home_action(float x,float y,float w,float h,const char *title,bool over) {
    bool down=horizon_down(over);
    horizon_primary(x,y,w,h,over,down);
    float size=h>50?18:16,cy=y+h/2+(down?1:0);
    float tw=ui_measure(UI_BOLD,size,title);
    if(tw>w-60) size*=(w-60)/tw;
    bold(x+21,cy-size*.6f,size,0xffffffff,title);
    home_arrow(x+w-23,cy,charcoal.accent);
}
static void home_title(float x,float baseline,float size,const char *title) {
    ui_label(UI_DISPLAY,x,baseline,size,palette_ui->text,title);
    ui_label(UI_DISPLAY,x+ui_measure(UI_DISPLAY,size,title),baseline,size,palette_ui->accent,".");
}
static void home_header(void) {
    topbar();
    bold(196,18,16,charcoal.text,s.welcome?"Welcome":"Project Hub");
    search_button(324,12);
    float x=s.w-731;
    button(x,11,108,34,s.welcome?"New project":"Welcome",s.welcome?NEW:SHOW_WELCOME,false);
    button(x+116,11,70,34,"Tour",TOUR,false);
    button(x+194,11,132,34,"Connect agents",CONNECT,false);
    button(x+334,11,98,34,s.samples?"Back to Hub":"Samples",SAMPLES,false);
    button(x+440,11,84,34,"Settings",SETTINGS,false);
    button(x+532,11,66,34,"About",ABOUT,false);
    // One-click switch and the existing choice menu remain independent.
    x+=606;
    bool over=inside(x,11,105,34),down=horizon_down(over);
    horizon_key(x,11,105,34,over,down,false);
    float cy=28+(down?1:0);
    if(s.proof) {
        ui_outline(x+14,cy-4,8,8,4,1.3f,charcoal.text);
        for(int i=0;i<8;i++) {
            float a=i*.7853982f,u=cosf(a),v=sinf(a);
            ui_line(x+18+6*u,cy+6*v,x+18+8*u,cy+8*v,1.3f,charcoal.text);
        }
    } else {
        // Two open arcs give the moon a transparent centre.
        for(int i=0;i<12;i++) {
            float a=i*.3926991f,b=a+.3926991f;
            ui_line(x+18+7*cosf(a),cy+7*sinf(a),x+18+7*cosf(b),cy+7*sinf(b),1.3f,charcoal.text);
            a=1.5707963f+i*.1308997f; b=a+.1308997f;
            ui_line(x+25+7*cosf(a),cy-7+7*sinf(a),x+25+7*cosf(b),cy-7+7*sinf(b),1.3f,charcoal.text);
        }
    }
    bold(x+32,cy-9,14,charcoal.text,s.proof?"Proof":"Ink");
    ui_rect(x+74,cy-8,1,16,0,charcoal.line);
    ui_line(x+85,cy-2,x+90,cy+3,1.5f,charcoal.text);
    ui_line(x+90,cy+3,x+95,cy-2,1.5f,charcoal.text);
    hit(x,11,74,34,THEME);
    hit(x+74,11,31,34,THEME_MENU);
    palette_ui=body_palette();
}
static void home_footer(const char *note,const char *context) {
    float y=s.h-44;
    ui_rect(0,y,s.w,44,0,palette_ui->canvas);
    ui_rect(0,y,s.w,1,0,palette_ui->line);
    float right=footer_credit(s.w-32,y+13,14)-18;
    ui_rect(right,y+15,1,14,0,palette_ui->line);
    float width=ui_measure(UI_SANS,14,context);
    label(right-width-16,y+13,14,palette_ui->muted,context);
    clipped(32,y+13,right-width-78,14,*s.log[0]?palette_ui->warning:palette_ui->muted,
        focus_active()?focus_hint():*s.log[0]?s.log[0]:note);
}
static void samples(float x,float y) {
    ui_rect(x+16,y+15,120,26,3,s.proof?0xfffff5ed:0x121212db);
    mono(x+27,y+21,11,palette_ui->accent,"● LIVE VIEW");
    ui_rect(x,y+316,650,88,0,palette_ui->panel);
    bold(x+19,y+329,19,palette_ui->text,"Cape Aster");
    label(x+19,y+359,14,palette_ui->muted,"Harbor  /  editable sample scene");
    button(x+454,y+337,176,42,"Open in editor  →",HARBOR,true);
    mono(x,y+433,12,palette_ui->muted,"PLAY SAMPLES");
    const char *names[]={"Tidal","Beacon Rescue","Storm Signal","Icebound"};
    const char *tags[]={"GALAXY","COAST","STORM","FJORD"};
    for(int i=0;i<4;i++) {
        float xx=x+165*i,yy=y+464;
        ui_rect(xx,yy,155,81,3,inside(xx,yy,155,81)?palette_ui->tile:palette_ui->panel);
        mono(xx+14,yy+14,11,palette_ui->accent,tags[i]);
        bold(xx+14,yy+42,14,palette_ui->text,names[i]);
        hit(xx,yy,155,81,EXPLORE+i);
    }
}
// The finished games of tools/starter_games.py. The picture of each one is a
// sixth of shaders/starters.png, see tools/render_starters.py.
enum { STARTERS=6 };
static const struct { const char *kind,*name,*title,*line,*brief; } starters[STARTERS]={
    {"valley","Beacon_Valley","Beacon Valley","Six lights, one sunset, a beacon to light","A walk at sunset"},
    {"escape","Fox_Garden","Fox Garden","Collect everything, slip past the slimes","Find the key"},
    {"arena","Slime_Yard","Slime Yard","Hold the yard against every wave","Fight every wave"},
    {"climb","Sky_Climb","Sky Climb","Jump from island to island to the flag","Jump to the flag"},
    {"runner","Trail_Run","Trail Run","Leap the logs, dodge the rocks","Jump the logs"},
    {"wide","Wide_Valley","Wide Valley","Follow the road through a large world","A large world"}};

// A name nobody uses yet in the library: Fox_Garden, Fox_Garden_2, ...
static bool free_name(char *out,size_t cap,const char *base) {
    for(int i=1;i<100;i++) {
        char path[4200];
        SDL_PathInfo info;
        SDL_snprintf(out,cap,i>1?"%s_%d":"%s",base,i);
        if(SDL_snprintf(path,sizeof path,"%s/%s",s.directory,out)>=(int)sizeof path) break;
        if(!SDL_GetPathInfo(path,&info)) return true;
    }
    *out=0;
    return false;
}

// Each text event is one edit. Never turn an invalid name into a different
// project by deleting the first character, stripping punctuation or truncating.
static void game_type(const char *text) {
    char name[sizeof s.input];
    size_t n=SDL_strlcpy(name,s.input,sizeof name);
    for(;*text;++text) {
        unsigned char c=(unsigned char)*text;
        if(n+1>=sizeof name) { s.name_issue="Use up to 35 characters. Ctrl+Backspace clears the name."; return; }
        if(!n && !SDL_isalpha(c)) { s.name_issue="Start the name with a letter from A to Z."; return; }
        if(c>=128 || (!SDL_isalnum(c) && c!='_' && c!='-' && c!=' ')) {
            s.name_issue="Use letters A to Z, numbers, spaces, hyphens and underscores.";
            return;
        }
        name[n++]=c==' '?'_':(char)c;
    }
    name[n]=0;
    SDL_strlcpy(s.input,name,sizeof s.input);
    s.name_issue=NULL;
    *s.log[0]=0;
}

static GLuint starter_art;
static bool tried_starters;
// One of the pictures, with the name of the game over its lower edge.
static void starter_card(int i,float x,float y,float w,float h,bool chosen) {
    if(!tried_starters) { tried_starters=true; starter_art=load_picture("starters.png",1280,1080); }
    bool over=inside(x,y,w,h);
    ui_rect(x,y,w,h,6,palette_ui->tile);
    // ui_part shows the middle of the wide picture on a tall card. The last lines
    // are left out, a caption of the game may stand there.
    if(starter_art) ui_part(starter_art,x+2,y+2,w-4,h-4,(i%2)*.5f+.0125f,(i/2)/3.f,.475f,.475f*2/3);
    ui_rect(x+2,y+h-51,w-4,49,0,0x090b10d0);
    bold(x+14,y+h-46,15,0xffffffff,starters[i].title);
    clipped(x+14,y+h-25,w-28,12,0xc9ced8ff,w<250?starters[i].brief:starters[i].line);
    ui_outline(x,y,w,h,7,chosen||over?2:1,chosen||over?palette_ui->muted:palette_ui->line);
    if(chosen) ui_line(x+w*.27f,y+h-2,x+w*.73f,y+h-2,3,charcoal.accent);
}
static void home_choice(float x,float y,float w,float h,const char *title,int cmd,bool active) {
    bool over=inside(x,y,w,h),down=horizon_down(over);
    horizon_key(x,y,w,h,over,down,active);
    float size=13,width=ui_measure(UI_BOLD,size,title);
    if(width>w-8) size*=(w-8)/width;
    bold(x+(w-ui_measure(UI_BOLD,size,title))/2,y+(h-size)/2-1+down,size,palette_ui->text,title);
    hit(x,y,w,h,cmd);
}
static void new_project(void) {
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040406ce);
    float w=s.options?514:1076,h=s.options?510:470,x=(s.w-w)/2,y=(s.h-h)/2;
    horizon_panel(x,y,w,h,14);
    ui_label(UI_DISPLAY,x+28,y+49,29,palette_ui->text,"New project");
    float field=y+(s.options?75:305);
    char guess[64]="Type a name";
    bool suggested=s.starter && !*s.input && free_name(guess,sizeof guess,starters[s.starter-1].name);
    if(!s.options) {
        label(x+204,y+29,14,palette_ui->muted,"Use Up and Down to choose a game or the empty grid.");
        const float step=1030.f/(STARTERS+1),card=step-10;
        for(int i=0;i<STARTERS;i++) {
            starter_card(i,x+28+step*i,y+72,card,210,s.starter==i+1);
            hit(x+28+step*i,y+72,card,210,STARTER+i+1);
        }
        float xx=x+28+step*STARTERS;
        bool over=inside(xx,y+72,card,210),chosen=!s.starter;
        horizon_key(xx,y+72,card,210,over,horizon_down(over),chosen);
        block(xx+card/2,y+178,30,30,38,false,false);
        bold(xx+14,y+236,15,palette_ui->text,"Empty grid");
        clipped(xx+14,y+257,card-20,12,palette_ui->muted,"Five shapes");
        hit(xx,y+72,card,210,STARTER);
    } else label(x+204,y+29,14,palette_ui->muted,"Tab   Template      Left / Right   Island");
    mono(x+28,field,13,palette_ui->muted,"PROJECT NAME");
    horizon_well(x+28,field+25,458,43,true);
    mono(x+43,field+36,15,*s.input?charcoal.text:charcoal.muted,*s.input?s.input:guess);
    ui_rect(x+42+ui_measure(UI_MONO,15,s.input),field+35,1,22,0,charcoal.text);
    clipped(x+28,field+80,458,13,palette_ui->muted,s.directory);
    if(!s.options) {
        button(x+w-216,field+25,188,43,"Landscapes   Tab",OPTIONS,false);
    } else {
        const char *templates[]={"Empty land","Harbor","Circuit","Salvage","Tempest"};
        bool active[]={!s.harbor && !s.circuit && !s.salvage && !s.tempest,s.harbor,s.circuit,s.salvage,s.tempest};
        for(int i=0;i<5;i++) home_choice(x+28+93*i,y+196,86,44,templates[i],i?TEMPLATE+49+i:TEMPLATE,active[i]);
        const char *worlds[]={"Cape Aster","Rime Sound","Ember Cay"};
        for(int i=0;i<3;i++) home_choice(x+28+155*i,y+254,148,40,worlds[i],REGION+i,s.region==i);
        button(x+28,y+308,458,39,s.classic?"Look    /    Classic":"Look    /    Cinematic",LOOK,false);
        button(x+28,y+359,458,34,"Back to games and the grid    Shift+Tab",OPTIONS,false);
    }
    float foot=y+h-(s.options?100:48);
    const char *issue=s.name_issue?s.name_issue:*s.log[0]?s.log[0]:
        s.starter && !*s.input && !suggested?"The suggested names are taken. Type a project name.":NULL;
    clipped(x+28,foot,s.options?458:w-380,13,issue?palette_ui->warning:palette_ui->muted,
        issue?issue:"Start with a letter. Spaces become underscores. Up to 35 characters.");
    button(x+w-(s.options?486:344),y+h-70,130,41,"Cancel   Esc",CANCEL,false);
    button(x+w-204,y+h-70,176,41,s.task?"Creating...":"Create project   Enter",(*s.input || suggested) && !s.name_issue && !s.task?CONFIRM:0,true);
}
static void game_card(int i,float x,float y,float w,float h);
static void game_dialog(void);
static void paint_shots(void);
// The live Samples pane still uses the viewport computed by Blood. In the
// ordinary Hub the whole area is UI, including real library thumbnails.
static GLuint prepare_illustration(void);
static void home_empty(float x,float y,float w,float h) {
    bool over=inside(x,y,w,h) && !s.task;
    float view=h-96,cx=x+w/2,cy=y+view*.67f;
    horizon_panel(x,y,w,h,16);
    ui_rect(x+1,y+1,w-2,view,15,0x12161dff);
    ui_rect(x+1,y+view-20,w-2,21,0,0x12161dff);
    ui_clip_rows(y+16,y+view);
    float dx=(w-40)/24;
    for(int i=-12;i<=12;i++) {
        float shift=dx*i,a=dx*(12-abs(i));
        unsigned line=i?0x999ba126:0xfe54464d;
        ui_line(cx+shift-a,cy+(shift+a)*.48f,cx+shift+a,cy+(shift-a)*.48f,1,line);
        ui_line(cx+shift-a,cy-(shift+a)*.48f,cx+shift+a,cy-(shift-a)*.48f,1,line);
    }
    GLuint art=prepare_illustration();
    float side=SDL_min(w-32,view*1.11f);
    if(art) ui_art(art,cx-side*.5f,y+view*.53f-side*4/9,side,side*8/9);
    else stage_art(cx,cy);
    ui_unclip();
    ui_outline(x,y,w,h,16,over?2:1,over?palette_ui->accent:palette_ui->line);
    bold(x+24,y+view+15,25,palette_ui->text,"Create your first project");
    label(x+24,y+view+54,15,palette_ui->muted,"Start from a game or an empty grid, or drop parallax.json here.");
    home_action(x+w-205,y+view+24,181,48,"New project",over);
    hit(x,y,w,h,s.task?0:NEW);
}
static void home_count(float x,float y) {
    char count[32];
    SDL_snprintf(count,sizeof count,"%d project%s",s.nprojects,s.nprojects==1?"":"s");
    palette_ui=&charcoal;
    horizon_well(x,y,254,42,false);
    home_folder(x+16,y+11,charcoal.accent);
    bold(x+43,y+11,15,charcoal.text,"Local library");
    ui_rect(x+142,y+12,1,18,0,charcoal.line);
    label(x+153,y+11,15,0xdde1e8ff,count);
    palette_ui=body_palette();
}
static void home_starters(float x,float y,float w,float h) {
    bold(x,y+3,29,palette_ui->text,"Take the tour");
    label(x,y+45,16,palette_ui->muted,"Five things to try in Parallax");
    float top=y+86,base=y+248,row=(h-248)/STARTERS;
    bool over=inside(x,top,w,122);
    palette_ui=&charcoal;
    horizon_panel(x,top,w,h-86,14);
    horizon_key(x+6,top+6,w-12,46,over,horizon_down(over),true);
    cube(x+19,top+19,19,charcoal.text);
    bold(x+52,top+17,17,charcoal.text,"Explore Studio");
    const char *key=with_keys("{tour}");
    float kw=ui_measure(UI_MONO,13,key);
    if(kw<w-208) mono(x+w-22-kw,top+20,13,charcoal.text,key);
    label(x+20,top+63,15,0xdde1e8ff,"Projects, settings and agent collaboration");
    bold(x+20,top+93,15,charcoal.text,"Start tour");
    home_arrow(x+121,top+103,charcoal.accent);
    hit(x,top,w,122,TOUR);
    bold(x+18,base-29,15,charcoal.text,"Create a project from a game");
    tour_mark(STARTER,x,base,w,h-248);
    if(!tried_starters) { tried_starters=true; starter_art=load_picture("starters.png",1280,1080); }
    for(int i=0;i<STARTERS;i++) {
        float yy=base+row*i;
        bool creating=s.task && s.task_id==NEW && s.starter==i+1;
        bool hot=!s.task && inside(x,yy,w,row);
        ui_rect(x+7,yy,w-14,1,0,charcoal.line);
        if(hot || creating) horizon_key(x+6,yy+4,w-12,row-8,hot,horizon_down(hot),creating);
        if(starter_art) ui_part(starter_art,x+16,yy+(row-43)/2,70,43,(i%2)*.5f+.0125f,(i/2)/3.f,.475f,.475f*2/3);
        else cube(x+38,yy+row/2-12,24,charcoal.muted);
        float ty=yy+row/2+(horizon_down(hot)?1:0);
        bold(x+100,ty-22,16,s.task&&!creating?charcoal.disabled:charcoal.text,starters[i].title);
        clipped(x+100,ty+2,w-140,14,charcoal.muted,creating?"Creating project...":starters[i].brief);
        unsigned tone=hot?charcoal.accent:charcoal.muted;
        ui_line(x+w-32,ty,x+w-20,ty,1.6f,tone);
        ui_line(x+w-26,ty-6,x+w-26,ty+6,1.6f,tone);
        hit(x,yy,w,row,s.task?0:STARTER+i+1);
    }
    palette_ui=body_palette();
}
static void hub(void) {
    paint_shots();
    if(!s.samples) ui_rect(0,0,s.w,s.h,0,palette_ui->canvas);
    home_header();
    float width=s.samples?1176:SDL_min(1296.f,s.w-96);
    float x=(s.w-width)/2,h=s.samples?545:SDL_min(584.f,s.h-230);
    float y=s.samples?(s.h-630)/2+80:(s.h-h)/2+51;
    float w=s.samples?490:width*.636f;
    float gap=s.samples?36:width*.037f;
    home_title(x,y-33,59,"PROJECT HUB");
    home_count(x+width-254,y-78);
    float edge=s.samples?x+width-270:x+w;
    button(edge-258,y-78,106,42,"Open file...",s.task?0:OPEN,false);
    button(edge-142,y-78,142,42,"+  New project",s.task?0:NEW,false);
    tour_mark(LIBRARY,x,y,w,h);
    bool pages=s.nprojects>6;
    float room=h-(pages?48:0);
    int count=SDL_min(6,s.nprojects-s.page);
    if(!count) {
        if(!s.samples) home_empty(x,y,w,h);
        else {
            horizon_panel(x,y,w,h,14);
            stage_art(x+w/2,y+230);
            bold(x+92,y+381,24,palette_ui->text,"Create your first project");
            button(x+130,y+448,230,44,"New project",s.task?0:NEW,true);
        }
    } else if(count==1) game_card(s.page,x,y,w,room);
    else {
        int cols=s.samples || count<=4?2:3,rows=(count+cols-1)/cols;
        float cw=(w-14*(cols-1))/cols;
        float ch=SDL_min((room-14*(rows-1))/rows,cw*.76f+60);
        for(int i=0;i<count;i++) game_card(i+s.page,x+i%cols*(cw+14),y+i/cols*(ch+14),cw,ch);
    }
    if(pages) {
        char range[48];
        SDL_snprintf(range,sizeof range,"%d - %d of %d",s.page+1,s.page+count,s.nprojects);
        label(x+(w-ui_measure(UI_SANS,14,range))/2,y+h-27,14,palette_ui->muted,range);
        button(x,y+h-34,106,34,"Previous",s.page?PREV:0,false);
        button(x+w-106,y+h-34,106,34,"Next",s.page+6<s.nprojects?NEXT:0,false);
    }
    if(s.samples) samples(x+w+gap,y);
    else home_starters(x+w+gap,y,width-w-gap,h);
    home_footer(s.directory,s.samples?"Samples":"Local library");
    if(s.naming && s.asking) game_dialog();
    else if(s.naming) new_project();
}

// Quote file paths for an MCP client's JSON. Never interpolate shell commands.
static bool json_path(char *dest,size_t cap,const char *path) {
    if(!path || !*path || !cap) return false;
    while(*path) {
        if((unsigned char)*path<32 || cap<3) return false;
        if(*path=='"' || *path=='\\') { *dest++='\\'; cap--; }
        *dest++=*path++; cap--;
    }
    *dest=0;
    return true;
}
static const char *mcp_issue(void) {
#ifdef _WIN32
    return "Project MCP currently needs a host with POSIX file locks.";
#else
    if(s.directory[0]!='/' || !s.directory[1] || strstr(s.directory,"/../"))
        return "Use an absolute project library without parent path components.";
    SDL_PathInfo info;
    if(!SDL_GetPathInfo(s.directory,&info) || info.type!=SDL_PATHTYPE_DIRECTORY)
        return "Create your first project in the Hub to set up the library.";
    if(*s.root && s.kind==2) {
        size_t n=strlen(s.directory);
        while(n>1 && s.directory[n-1]=='/') n--;
        if(strncmp(s.root,s.directory,n) || s.root[n]!='/' || strchr(s.root+n+1,'/'))
            return "This project is outside the library. Open a library project to connect agents.";
    }
    return NULL;
#endif
}
static bool copy_mcp(void) {
    if(mcp_issue()) return false;
    const char *base=SDL_GetBasePath(),*py=SDL_getenv("PARALLAX_PYTHON");
    if(!py || !*py) py="python3";
    char script[4096],command[8194],server[8194],library[8194],json[25088];
    SDL_PathInfo info;
    if(!base || SDL_snprintf(script,sizeof script,"%s../tools/parallax_mcp.py",base)>=(int)sizeof script ||
       !SDL_GetPathInfo(script,&info) || info.type!=SDL_PATHTYPE_FILE ||
       !SDL_GetPathInfo(s.directory,&info) || info.type!=SDL_PATHTYPE_DIRECTORY ||
       !json_path(command,sizeof command,py) || !json_path(server,sizeof server,script) ||
       !json_path(library,sizeof library,s.directory)) return false;
    int n=SDL_snprintf(json,sizeof json,
        "{\n  \"mcpServers\": {\n    \"parallax\": {\n"
        "      \"command\": \"%s\",\n      \"args\": [\"-I\", \"-B\", \"%s\"],\n"
        "      \"env\": {\n        \"PARALLAX_PROJECTS\": \"%s\",\n"
        "        \"PARALLAX_PROPOSALS_ONLY\": \"1\"\n      }\n    }\n  }\n}",command,server,library);
    return n>0 && n<(int)sizeof json && SDL_SetClipboardText(json);
}
// One word for a POSIX shell, as Python's shlex.quote writes it.
static bool shell_word(char *dest,size_t cap,const char *text) {
    size_t n=0;
    bool safe=*text!=0;
    for(const char *p=text;*p;p++) safe&=SDL_isalnum((unsigned char)*p) || strchr("_@%+=:,./-",*p);
    if(!safe) { if(cap<3) return false; dest[n++]='\''; }
    for(const char *p=text;*p;p++) {
        const char *part=*p=='\''?"'\"'\"'":NULL;
        size_t size=part?5:1;
        if((unsigned char)*p<32 || n+size+2>cap) return false;
        memcpy(dest+n,part?part:p,size); n+=size;
    }
    if(!safe) dest[n++]='\'';
    dest[n]=0;
    return true;
}
// Setup makes a missing library, so only a place that it cannot use is an issue.
static const char *message_issue(void) {
    const char *issue=mcp_issue();
    SDL_PathInfo info;
    return issue && s.directory[0]=='/' && !SDL_GetPathInfo(s.directory,&info) && !*s.root && !strstr(s.directory,"/../")?NULL:issue;
}
// The unselected Hub prompt must match tools/start.py. Copying grants no access.
static bool setup_prompt(char *text,size_t capacity,const char *client,const char *role) {
    const char *base=SDL_GetBasePath();
    char root[4096],start[4110],command[8194],library[8194];
    SDL_PathInfo info;
    if(message_issue() || !base || SDL_strlcpy(root,base,sizeof root)>=sizeof root) return false;
    size_t n=strlen(root);
    if(n<6 || strcmp(root+n-5,"/bin/")) return false;
    root[n-5]=0;
    SDL_snprintf(start,sizeof start,"%s/start",root);
    if(!SDL_GetPathInfo(start,&info) || info.type!=SDL_PATHTYPE_FILE ||
       !shell_word(command,sizeof command,start) || !shell_word(library,sizeof library,s.directory)) return false;
    int size=SDL_snprintf(text,capacity,
        "Set up Parallax in Blood for me. Studio can stay closed. Show me the games folder and ask whether to edit games "
        "or only propose changes. Respect my trust decisions. After I agree, run %s --agent --folder %s --client %s "
        "--role %s with this client's key and the chosen role (author or worker). Follow the checks it prints. Verify the "
        "folder, role and session through this client before saying ready. Keep my game idea and ask only if it is missing.",
        command,library,client,role);
    return size>0 && (size_t)size<capacity;
}
// The tray holds every shape as a large picture, in as few rows as it needs,
// and a last tile that adds a model. It scrolls when they do not fit. What is
// needed less often is in a menu: right click, or the dots on the picture.
static void palette(bool edit,bool saved,int n,bool locked) {
    Shelf *view=&s.shelf;
    px_shelf_layout(view,&s.docks,s.slots,s.none?-1:s.slot,n,s.nactive,locked,edit,saved,s.external);
    focus_models();
    if(view->last) {
        button(view->left-32,view->top,26,view->height,"<",view->first?ASSET_BACK:0,false);
        button(view->right+6,view->top,26,view->height,">",view->first<view->last?ASSET_NEXT:0,false);
    }
    for(int i=view->first;i<view->total && i<view->first+view->fit;i++) {
        ShelfTile t;
        px_shelf_tile(view,i,&t);
        float x=t.x,yy=t.y,w=view->width,h=view->row_height;
        bool over=inside(x,yy,w,h);
        if(i==s.slots) {
            bool space=t.file!=0;
            unsigned c=!space?palette_ui->disabled:over?palette_ui->accent:palette_ui->muted;
            if(over && !space) s.disabled=IMPORT_A+i;
            ui_outline(x,yy,w,h,5,1,space && over?palette_ui->accent:palette_ui->line);
            float cx=x+w/2,cy=yy+h/2-12;
            ui_line(cx-13,cy,cx+13,cy,2.4f,c);
            ui_line(cx,cy-13,cx,cy+13,2.4f,c);
            label(cx-ui_width(14,"Add a model")/2,yy+h-27,14,c,"Add a model");
            hit(x,yy,w,h,t.file);
            continue;
        }
        bool active=t.active!=0;
        const char *title=model_title(i);
        ui_rect(x,yy,w,h,5,over?palette_ui->tile:palette_ui->canvas);
        ui_outline(x,yy,w,h,5,active||over?1.5f:1,active||over?palette_ui->accent:palette_ui->line);
        picture(i,x+4,yy+5,w-8,h-36,palette_ui->text);
        clipped(x+SDL_max(8.f,(w-ui_width(14,title))/2),yy+h-27,w-16,14,active?palette_ui->accent:palette_ui->text,title);
        hit(x,yy,w,h,t.add);
        if(!t.menu) continue;
        bool dots=inside(x+w-31,yy+5,26,20) || (s.menu==MENU_SHAPE && s.menu_slot==i);
        if(dots) ui_rect(x+w-31,yy+5,26,20,4,palette_ui->hover);
        for(int d=0;d<3;d++) ui_rect(x+w-26+d*6.5f,yy+13.5f,3,3,1.5f,over||dots?palette_ui->text:palette_ui->muted);
        hit(x+w-31,yy+5,26,20,t.menu);
    }
}
