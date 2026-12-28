// Shared first-run and help views. Compiled only in the studio host.
#include "blood_mark.h"
static GLuint mark;
static void close_brand(void) {
    if(mark) glDeleteTextures(1,&mark);
    mark=0;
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

// Isometric shapes for the start screen and primitive tray. Base point is
// the front bottom corner. Width, depth and height are in logical pixels.
static void block(float x,float y,float w,float d,float h,bool ramp,bool red) {
    float l=x-w,r=x+d,back=l+d;
    float ly=y-w*.44f,ry=y-d*.44f,by=ly-d*.44f;
    float front=ramp?0:h;
    unsigned top=red?0xff6475ff:s.proof?0xd6ccc2ff:0xe6e2dbff;
    unsigned left=red?0xd71837ff:0x969595ff;
    unsigned right=red?0x831126ff:0x5e5e63ff;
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
static void new_project(float x,float y) {
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x040406ce);
    float h=s.options?510:336;
    y-=h/2;
    ui_rect(x,y,514,h,6,palette_ui->panel);
    ui_outline(x,y,514,h,6,1,palette_ui->line);
    bold(x+28,y+23,23,palette_ui->text,"New project");
    mono(x+28,y+75,13,palette_ui->muted,"PROJECT NAME");
    ui_rect(x+28,y+100,458,43,3,palette_ui->canvas);
    ui_outline(x+28,y+100,458,43,3,1.5f,palette_ui->accent);
    mono(x+43,y+111,15,*s.input?palette_ui->text:palette_ui->muted,*s.input?s.input:"Untitled");
    ui_rect(x+42+ui_measure(UI_MONO,15,s.input),y+110,1,22,0,palette_ui->text);
    clipped(x+28,y+155,458,13,palette_ui->muted,s.directory);
    if(!s.options) {
        cube(x+28,y+197,21,palette_ui->accent);
        mono(x+61,y+201,13,palette_ui->text,"Empty grid   /   1 m");
        button(x+298,y+191,188,34,"Browse templates",OPTIONS,false);
    } else {
        const char *templates[]={"Empty land","Harbor","Circuit","Salvage","Tempest"};
        bool active[]={!s.harbor && !s.circuit && !s.salvage && !s.tempest,s.harbor,s.circuit,s.salvage,s.tempest};
        for(int i=0;i<5;i++) button(x+28+93*i,y+196,86,44,templates[i],i?TEMPLATE+49+i:TEMPLATE,active[i]);
        const char *worlds[]={"Cape Aster","Rime Sound","Ember Cay"};
        for(int i=0;i<3;i++) button(x+28+155*i,y+254,148,40,worlds[i],REGION+i,s.region==i);
        button(x+28,y+308,458,39,s.classic?"Look    /    Classic":"Look    /    Cinematic",LOOK,false);
        button(x+28,y+359,458,34,"Return to empty grid",OPTIONS,false);
    }
    clipped(x+28,y+h-100,458,13,*s.log[0]?palette_ui->warning:palette_ui->muted,*s.log[0]?s.log[0]:"Start with a letter. Use letters, numbers and underscores.");
    button(x+28,y+h-70,130,41,"Cancel",CANCEL,false);
    button(x+310,y+h-70,176,41,s.task?"Creating...":"Create project",*s.input && !s.task?CONFIRM:0,true);
}
static void hub(void) {
    float x=(s.w-1176)*.5f,y=(s.h-630)*.5f+80;
    if(!s.samples) ui_rect(0,0,s.w,s.h,0,palette_ui->canvas);
    topbar();
    mono(198,20,13,palette_ui->muted,"PROJECT HUB");
    button(s.w-659,11,144,34,s.proof?"Use Ink   F12":"Use Proof   F12",THEME,false);
    button(s.w-505,11,147,34,s.samples?"Back to welcome":"Quick tour   F1",s.samples?SAMPLES:TOUR,false);
    button(s.w-348,11,156,34,"Connect agents",CONNECT,false);
    button(s.w-182,11,160,34,"Install update",UPDATE,false);
    palette_ui=body_palette();
    bold(x,y-61,30,palette_ui->text,"Projects");
    button(x+220,y-60,115,38,"Open...",OPEN,false);
    button(x+345,y-60,145,38,"+  New project",NEW,true);
    ui_rect(x,y,490,545,4,palette_ui->panel);
    mono(x+22,y+18,12,palette_ui->accent,"LOCAL LIBRARY");
    clipped(x+22,y+42,450,13,palette_ui->muted,s.directory);
    ui_rect(x+22,y+72,446,1,0,palette_ui->line);
    if(!s.nprojects) {
        cube(x+214,y+156,62,palette_ui->accent);
        bold(x+112,y+255,20,palette_ui->text,"Create your first project");
        label(x+85,y+296,15,palette_ui->muted,"Give it a name to open an empty grid.");
        label(x+73,y+322,15,palette_ui->muted,"Or drop an existing parallax.json here.");
        button(x+126,y+383,238,43,"+  New project",NEW,true);
    }
    for(int i=0;i<6 && i+s.page<s.nprojects;i++) {
        float yy=y+79+i*68;
        bool over=inside(x+10,yy,470,60);
        ui_rect(x+10,yy,470,60,4,over?palette_ui->tile:palette_ui->panel);
        ui_rect(x+22,yy+9,42,42,3,over?palette_ui->selected:palette_ui->tile);
        cube(x+33,yy+19,20,over?palette_ui->accent:palette_ui->text);
        clipped(x+83,yy+10,350,16,palette_ui->text,s.projects[i+s.page]);
        mono(x+83,yy+33,11,palette_ui->muted,"PARALLAX PROJECT");
        label(x+449,yy+15,18,palette_ui->muted,"→");
        hit(x+10,yy,470,60,LIBRARY+i+s.page);
    }
    if(s.nprojects>6) {
        button(x+20,y+497,100,32,"Previous",s.page?PREV:0,false);
        button(x+370,y+497,100,32,"Next",s.page+6<s.nprojects?NEXT:0,false);
    }
    x+=526;
    bold(x,y-57,24,palette_ui->text,s.samples?"Samples":"Getting started");
    if(s.samples) samples(x,y);
    else {
        ui_rect(x,y,650,363,4,s.proof?0xfff9f0ff:0x131315ff);
        ui_outline(x,y,650,363,4,1,palette_ui->line);
        stage_art(x+432,y+250);
        mono(x+25,y+26,13,palette_ui->muted,"BUILT WITH");
        blood(x+23,y+51,217);
        bold(x+25,y+151,26,palette_ui->text,"Start with a grid.");
        label(x+25,y+199,15,palette_ui->muted,"Place your first shapes.");
        label(x+25,y+224,15,palette_ui->muted,"Press Play to step inside.");
        button(x+25,y+287,153,42,"Take the tour   F1",TOUR,true);
        for(int i=0;i<2;i++) {
            float xx=x+i*331;
            bool over=inside(xx,y+379,319,166);
            ui_rect(xx,y+379,319,166,4,over?palette_ui->tile:palette_ui->panel);
            mono(xx+22,y+400,12,palette_ui->accent,i?"02   /   LEARN":"01   /   COLLABORATE");
            bold(xx+22,y+437,19,palette_ui->text,i?"Explore samples  →":"Connect agents  →");
            label(xx+22,y+476,14,palette_ui->muted,i?"Try a landscape or play through":"Copy your local MCP setup.");
            label(xx+22,y+499,14,palette_ui->muted,i?"a complete example.":"Review proposed edits together.");
            hit(xx,y+379,319,166,i?SAMPLES:CONNECT);
        }
    }
    float credit=footer_credit(x+650,s.h-39,14);
    clipped(x-526,s.h-39,credit-(x-526)-24,14,*s.log[0]?palette_ui->warning:palette_ui->muted,*s.log[0]?s.log[0]:"N   New project         O   Open project         F1   Tour         F2   Connect agents         Esc   Quit");
    if(s.naming) new_project(s.w/2-257,s.h/2);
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
static void guide(void) {
    static const char *head[]={"Name your project","Block out a scene","Find your angle","Test your level","Connect agents"};
    static const char *steps[][3]={
        {"In the Hub, press N. Type a name and press Enter.",
         "The editor opens an empty grid with one metre squares.",
         "Use Browse templates only if you want a landscape or sample."},
        {"Drag a shape from the tray onto the grid. Insert adds a cube.",
         "Select an object. Drag X or Z to move it, or H to resize it.",
         "Use 1 and 2 to rotate. Ctrl+Z undoes the last edit."},
        {"Drag in the viewport to look. Fly with W A S D and E / C.",
         "Select an object in the list and press B to frame it.",
         "Use F6 to F9 for camera presets. I checks the selected site."},
        {"F5 plays a copy of the level. Press F5 again to pause.",
         "Escape returns to the editor with the scene intact.",
         "Save with Ctrl+S before building or reviewing proposals."},
        {"Copy the JSON. Merge the parallax entry into your client's mcpServers.",
         "Restart the client. Ask it to run project_list, then project_propose.",
         "Press F4 in a saved project to compare, approve or reject edits."}
    };
    int i=s.guide-1;
    const char *issue=i==4?mcp_issue():NULL;
    float x=s.w/2-372,y=s.h/2-228;
    s.nhits=0;
    ui_rect(0,0,s.w,s.h,0,0x050506d6);
    ui_rect(x,y,744,456,5,palette_ui->panel);
    ui_outline(x,y,744,456,5,1,palette_ui->line);
    mono(x+34,y+28,13,palette_ui->accent,i==4?"AGENT SETUP  /  LOCAL STDIO":"PARALLAX  /  QUICK TOUR");
    for(int k=0;k<5;k++) ui_rect(x+534+k*36,y+33,30,4,1,i==k?palette_ui->accent:palette_ui->line);
    bold(x+34,y+68,27,palette_ui->text,head[i]);
    for(int k=0;k<3;k++) {
        char n[8]; SDL_snprintf(n,sizeof n,"0%d",k+1);
        mono(x+34,y+136+47*k,14,palette_ui->accent,n);
        label(x+77,y+134+47*k,16,palette_ui->text,steps[i][k]);
    }
    if(i==4) {
        mono(x+34,y+286,12,palette_ui->muted,"PROPOSALS ONLY  /  LIBRARY");
        clipped(x+34,y+308,672,14,palette_ui->text,s.directory);
        label(x+34,y+337,13,issue || s.copied<0?palette_ui->warning:palette_ui->muted,issue?issue:s.copied<0?"Check the server file and clipboard. Use an existing absolute projects directory.":
            s.copied?"Copied. Each agent can use the same entry in its own client.":
            "Only this MCP connection is restricted. Separate shell and file access are unchanged.");
    } else {
        mono(x+34,y+313,13,palette_ui->muted,"LEFT / RIGHT    Navigate       ESC    Close       F1    Reopen tour");
    }
    button(x+34,y+383,105,42,"Close",CANCEL,false);
    button(x+350,y+383,112,42,"Previous",i?PREV:0,false);
    button(x+477,y+383,233,42,i==4?"Copy MCP settings   C":"Next   →",issue?0:i==4?COPY_MCP:NEXT,true);
}
static void palette(float right,float bottom,bool edit,bool saved,int n) {
    const char *names[]={"Cube","Wall","Pillar","Ramp","Slab"};
    float stride=(right-208)/SDL_max(5,s.slots);
    float y=bottom+54;
    for(int i=0;i<s.slots;i++) {
        float x=14+stride*i,w=stride-9,cx=x+w/2;
        bool active=n && i==s.slot,over=inside(x,y,w,87);
        bool known=i<5 && SDL_strncasecmp(s.label[i],names[i],strlen(names[i]))==0 &&
                   !SDL_strcasecmp(s.label[i]+strlen(names[i]),".glb");
        ui_rect(x,y,w,87,4,over?palette_ui->tile:palette_ui->canvas);
        ui_outline(x,y,w,87,4,active||over?1.5f:1,active||over?palette_ui->accent:palette_ui->line);
        if(known) {
            if(i==0) block(cx,y+52,20,20,26,false,false);
            if(i==1) block(cx-19,y+55,8,46,25,false,false);
            if(i==2) block(cx,y+56,12,12,38,false,false);
            if(i==3) block(cx-10,y+53,19,39,17,true,false);
            if(i==4) block(cx,y+48,30,30,8,false,false);
        } else cube(cx-15,y+15,30,palette_ui->text);
        const char *title=known?names[i]:s.label[i];
        clipped(x+SDL_max(6.f,(w-ui_width(14,title))/2),y+60,w-12,14,active?palette_ui->accent:palette_ui->text,title);
        hit(x,y,w,87,edit && n<PROP_LIMIT?ADD_A+i:0);
        button(x,y+93,w*.5f-2,30,"Assign",edit && n?ASSIGN_A+i:0,false);
        button(x+w*.5f+2,y+93,w*.5f-2,30,"Swap",edit && saved?IMPORT_A+i:0,false);
    }
    bool space=edit && saved && s.slots<PROP_SLOTS;
    button(right-186,y,168,38,"+  Import GLB",space?IMPORT_A+s.slots:0,false);
    button(right-186,y+45,168,38,"+  Forge station",space?FORGE_ADD:0,false);
    button(right-186,y+90,168,33,"Quick tour   F1",edit?TOUR:0,false);
}
