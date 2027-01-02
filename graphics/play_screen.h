// A playing "game" project: its ground and sky, effects, HUD, menus and pad.
// Blood owns every number. This file only draws them and reports input. It is
// included by desktop.c, which owns the GL context and the window.
enum { PLAY_STAGE=108, PLAY_WAKE=64, PLAY_BEDS=200, PLAY_LENS=96, PLAY_AIR=100, PLAY_SPARKS=192, PLAY_QUAD=44, PLAY_QUADS=6144, PLAY_INFO=62, PLAY_TEXTS=16, PLAY_BUTTONS=12 };
enum { PLAY_ACCEPT=900, PLAY_BACK, PLAY_RESTART, PLAY_MUTE, PLAY_UP, PLAY_DOWN, PLAY_PAUSE,
       PLAY_LEFT, PLAY_RIGHT, PLAY_BAG, PLAY_CHOOSE, PLAY_HOVER=920,
       PLAY_SLIDE=930, // + 11 * row + volume
       PLAY_PICK=20000, PLAY_ABOVE=20100, PLAY_TAKEN=20200, PLAY_PAD_TAKEN=20800 }; // see play_controls.blood
enum { SCREEN_NONE, SCREEN_TITLE, SCREEN_PAUSED, SCREEN_WON, SCREEN_LOST, SCREEN_CARD, SCREEN_SHOP, SCREEN_CONTROLS };
enum { SHOP_INFO=14, SHOP_ROWS=6, SHOP_LINES=5+4*SHOP_ROWS };
// The words of the menus, in the order of play/menu_words.blood.
enum { W_START, W_CONTINUE, W_NEW_GAME, W_START_OVER, W_QUIT, W_PAUSED, W_RESUME, W_RESTART, W_RESTART_LEVEL, W_MAIN_MENU,
       W_NEXT_LEVEL, W_PLAY_AGAIN, W_LEVEL, W_TIME_LEFT, W_NEXT, W_SOUND_ON, W_SOUND_OFF, W_MUSIC, W_EFFECTS, W_VOICES,
       W_AMBIENCE, W_SCORE, W_ELAPSED, W_TIME, W_TOTAL, W_COLLECTED, W_DEFEATED, W_BEST, W_BEST_TIME, W_NEW_BEST,
       W_NEW_BEST_TIME, W_WIN, W_WINS, W_CONTROLS, W_MOVE, W_LOOK, W_JUMP, W_DASH, W_ATTACK, W_PAUSE, W_SOUND,
       W_FORWARD, W_BACK, W_LEFT, W_RIGHT, W_PRESS_KEY, W_STANDARD_KEYS, W_DONE, W_CAPTIONS, W_ON, W_OFF, W_HEARD_HIT,
       W_HEARD_DEFEAT, W_HEARD_SWITCH, W_HEARD_SHOT, W_HEARD_DOOR, W_HEARD_CHECKPOINT, W_HEARD_KEY, W_HEARD_POWER,
       W_HEARD_SPAWN, W_HEARD_PUSH, W_HEARD_THUNDER, W_HOW_TO_PLAY, W_TRY_AGAIN, W_ASK_AGAIN, W_USE, W_SHIELD, W_HASTE, W_GATE_OPEN, W_GATE_CLOSED, PLAY_WORDS };
// After the words: labels of the keys and pad buttons, three captions, then three lines for each row of the controls.
enum { PLAY_KEYS=8, PLAY_PADS=4, LABEL_MOVE=PLAY_WORDS, LABEL_STRAFE, LABEL_MAIN, LABEL_DASH, LABEL_ATTACK, LABEL_BAG,
       LABEL_PAD, PLAY_HEARD=LABEL_PAD+PLAY_PADS, PLAY_ROWS=PLAY_HEARD+3, PLAY_LINES=PLAY_ROWS+3*PLAY_BUTTONS, KEY_INFO=2+PLAY_KEYS+PLAY_PADS };
typedef struct { GLuint id; GLint at[9]; } PlayProgram; // basis, eye, aspect, lens, look, LIGHT, LIGHTS, wake, beds
static struct {
    bool on,hud,lost,pads,mouse,dressed;
    float stage[PLAY_STAGE],wake[PLAY_WAKE],beds[PLAY_BEDS],sparks[PLAY_SPARKS*12];
    float pool[PLAY_QUADS*PLAY_QUAD]; // water of the basins, from play/pool_mesh.blood
    GLuint sheet[2];
    int npool,nsparks,info[PLAY_INFO],nbuttons,stick;
    char text[PLAY_TEXTS][256];
    int shop[SHOP_INFO];               // see shop_page in play_shop.blood
    char wares[SHOP_LINES][256];
    char line[PLAY_LINES][96];         // see words_page in play_controls.blood
    int keys[KEY_INFO];                // rows, the one that waits for a key, eight scancodes, four pad buttons
    struct { float x,y,w,h; } button[PLAY_BUTTONS]; // window pixels
    unsigned tapped;
    int stale,grab;      // the mouse of a game that turns its camera, see px_play_capture
    float turn[2];       // its counts since the last px_play_look
    SDL_Gamepad *pad;
    PlayProgram ground,water,spark,grass,air;
    GLuint scatter[2];
    GLint s_spark;
} play;

bool play_active(void) { return play.on; }

int px_reduced_motion(void) {
    const char *calm=SDL_getenv("PARALLAX_REDUCED_MOTION");
    return calm && !SDL_strcmp(calm,"1");
}

static void play_copy_stage(const float *v,size_t n) {
    memcpy(play.stage,v,sizeof play.stage);
    if(n>PLAY_STAGE) memcpy(play.wake,v+PLAY_STAGE,sizeof play.wake);
    else memset(play.wake,0,sizeof play.wake);
    if(n>PLAY_STAGE+PLAY_WAKE) memcpy(play.beds,v+PLAY_STAGE+PLAY_WAKE,sizeof play.beds);
    else memset(play.beds,0,sizeof play.beds);
    regions_beds(play.beds);
    prop_wind(v[3],v[PLAY_LENS+2]);
    if(play.stage[95]>0 && px_reduced_motion()) play.stage[95]=-play.stage[95];
    // Blood sends the cinematic numbers. The classic look has none of them.
    if(!app.cinematic) play.stage[43]=0.f;
    prop_stage(play.stage,PLAY_LENS);
}

// The 96 floats of `look` in shaders/look.glsl, a row with the lens tangent and
// the ground style, and two rows for the air, then optional wake data and after it optional beds. An empty slice ends the game.
int px_play_capture(int on);
int px_play_stage(const float *v,size_t n) {
    if(n && ((n!=PLAY_STAGE && n!=PLAY_STAGE+PLAY_WAKE && n!=PLAY_STAGE+PLAY_WAKE+PLAY_BEDS) || !v)) return -1;
    for(size_t i=0;i<n;i++) if(!isfinite(v[i])) return -1;
    play.on=n!=0;
    if(!n) {
        px_play_capture(0);
        play.hud=false; play.nsparks=play.npool=0; play.tapped=0;
        prop_stage(NULL,0);
        prop_view(0.f,NULL);
        prop_lamps(NULL,0);
        px_tints(NULL,0);
        px_actors(NULL,0);
        px_extras(NULL,0,NULL,0);
        px_thin_rows(NULL,0);
        return 0;
    }
    play_copy_stage(v,n);
    prop_view(v[PLAY_LENS],v+4);
    if(!play.pads && app.windowed) {
        play.pads=true;
        SDL_InitSubSystem(SDL_INIT_GAMEPAD); // A missing driver leaves the keyboard.
    }
    return 0;
}

// The pictures of the ground, see play/soils.blood. The programs that draw them
// are made with the first ones.
int px_soils(const float *rows,size_t n) {
    if(n && !look_soils()) {
        prop_soils_start();
        for(int i=0;i<2;i++) {
            PlayProgram *p=i?&play.grass:&play.ground;
            if(p->id) { prop_forget_receiver(p->id); glDeleteProgram(p->id); }
            *p=(PlayProgram){0};
        }
        if(!regions_repaint()) return -1;
    }
    return prop_soils(rows,n,app.quality);
}

// The same numbers while a level is edited. An empty slice, or the switch
// in the View menu, brings the construction grid back.
int px_play_scene(const float *v,size_t n) {
    if((n && ((n!=PLAY_STAGE && n!=PLAY_STAGE+PLAY_WAKE+PLAY_BEDS) || !v)) || play.on) return -1;
    for(size_t i=0;i<n;i++) if(!isfinite(v[i])) return -1;
    bool on=n && !studio_grid();
    if(on!=play.dressed) {
        play.dressed=on;
        if(!on) { prop_stage(NULL,0); prop_view(0.f,NULL); }
        px_cut();
    }
    if(on) {
        play_copy_stage(v,n);
        prop_view(v[PLAY_LENS],v+4);
    }
    return 0;
}

// The lights of this picture, 12 numbers each, from shine() in play/lamps.blood.
int px_play_lights(const float *v,size_t n) {
    if(n%12 || n>48*4 || (n && !v)) return -1;
    for(size_t i=0;i<n;i++) if(!isfinite(v[i])) return -1;
    prop_lamps(v,(int)(n/12));
    return 0;
}

int px_play_sparks(const float *v,size_t n) {
    if(n%12 || n>PLAY_SPARKS*12 || (n && !v)) return -1;
    for(size_t i=0;i<n;i++) if(!isfinite(v[i])) return -1;
    if(n) memcpy(play.sparks,v,n*sizeof *v);
    play.nsparks=(int)(n/12);
    return 0;
}

int px_play_pool(const float *v,size_t n) {
    if(n%PLAY_QUAD || n>PLAY_QUADS*PLAY_QUAD || (n && !v)) return -1;
    for(size_t i=0;i<n;i++) if(!isfinite(v[i])) return -1;
    if(n) memcpy(play.pool,v,n*sizeof *v);
    play.npool=(int)(n/PLAY_QUAD);
    return 0;
}

int px_play_hud(const int *info,size_t n,const char *text,size_t len) {
    if(!n) { play.hud=false; return 0; }
    if((n!=40 && n!=46 && n!=PLAY_INFO) || !info || !text || (unsigned)info[0]>SCREEN_CONTROLS) return -1;
    unsigned mask=n>=46?(unsigned)info[40]:0;
    if(mask>15) return -1;
    for(size_t i=41;i<n && i<45;i++) if((unsigned)info[i]>9999) return -1;
    for(size_t i=46;i<n;i++) if((unsigned)info[i]>16384) return -1;
    size_t limit=mask?PLAY_TEXTS:12, line=0, at=0;
    if(len>limit*256) return -1;
    char rows[PLAY_TEXTS][256]={{0}};
    for(size_t i=0;i<len;i++) {
        if(line>=limit) return -1;
        if(text[i]=='\n') { line++; at=0; continue; }
        if(at>=sizeof rows[0]-1) return -1;
        if(line>=12 && (at>=10 || (unsigned char)text[i]<32 || (unsigned char)text[i]>126)) return -1;
        rows[line][at++]=text[i];
    }
    if(mask) for(int i=12;i<PLAY_TEXTS;i++) if(!rows[i][0]) return -1;
    memcpy(play.text,rows,sizeof rows);
    memset(play.info,0,sizeof play.info);
    memcpy(play.info,info,n*sizeof *info);
    play.hud=true;
    return 0;
}

// A shop in reach or on the screen. Numbers first, then lines as in play_shop.blood.
int px_play_shop(const int *info,size_t n,const char *text,size_t len) {
    if(n!=SHOP_INFO || !info || (len && !text) || len>SHOP_LINES*256 ||
       (unsigned)info[0]>1 || (unsigned)info[1]>1 || (unsigned)info[3]>1 || (unsigned)info[4]>1 ||
       (unsigned)info[12]>1 || (unsigned)info[13]>1 || (unsigned)info[2]>SHOP_ROWS-(unsigned)info[13] ||
       (info[12] && info[2]>4) || (unsigned)info[5]>(unsigned)(info[2]+1+info[13])) return -1;
    if((play.info[0]==SCREEN_SHOP)!=(info[2]>0) || (info[2] && !info[0] && !info[1])) return -1;
    char rows[SHOP_LINES][256]={{0}};
    size_t line=0,at=0;
    for(size_t i=0;i<len;i++) {
        if(text[i]=='\n') { if(++line>=SHOP_LINES) return -1; at=0; continue; }
        if(at>=sizeof rows[0]-1) return -1;
        rows[line][at++]=text[i];
    }
    const size_t count=(size_t)info[2];
    const bool language_only=!count && info[13];
    if(language_only) {
        if((play.info[0]!=SCREEN_TITLE && play.info[0]!=SCREEN_PAUSED) || !len || len>16) return -1;
        for(size_t i=0;i<13;i++) if(info[i]) return -1;
        for(size_t i=0;i<len;i++) if(text[i]<32 || text[i]>125) return -1;
    }
    const size_t expected=language_only?1:count?5+4*count:(info[0] || info[1]?3:0);
    if((len?line+1:0)!=expected) return -1;
    if(count && (info[13]!=!!rows[4+4*count][0] || !rows[3+4*count][0])) return -1;
    memcpy(play.shop,info,sizeof play.shop);
    memcpy(play.wares,rows,sizeof rows);
    return 0;
}

// The words of the menus, what keys are called and do, captions and the page of the controls.
int px_play_words(const int *info,size_t n,const char *text,size_t len) {
    if(n!=KEY_INFO || !info || !text || len>PLAY_LINES*96 || (unsigned)info[0]>PLAY_BUTTONS || info[1]<-1 || info[1]>=PLAY_BUTTONS) return -1;
    for(int i=0;i<PLAY_KEYS;i++) if(info[2+i]<4 || info[2+i]>=SDL_SCANCODE_COUNT) return -1;
    for(int i=0;i<PLAY_PADS;i++) if(info[2+PLAY_KEYS+i]<0 || info[2+PLAY_KEYS+i]>=SDL_GAMEPAD_BUTTON_COUNT) return -1;
    static char rows[PLAY_LINES][96];
    memset(rows,0,sizeof rows);
    size_t line=0,at=0;
    for(size_t i=0;i<len;i++) {
        if(text[i]=='\n') { if(++line>=PLAY_LINES) return -1; at=0; continue; }
        if(at>=sizeof rows[0]-1) return -1;
        rows[line][at++]=text[i];
    }
    if(line+1<(size_t)(PLAY_ROWS+3*info[0])) return -1;
    memcpy(play.line,rows,sizeof rows);
    memcpy(play.keys,info,sizeof play.keys);
    return 0;
}
// What the keyboard in use calls a key at this place.
int px_key_name(int code,char *out,size_t cap) {
    if(code<0 || code>=SDL_SCANCODE_COUNT || !out || !cap) return -1;
    const char *name=SDL_GetKeyName(SDL_GetKeyFromScancode((SDL_Scancode)code,SDL_KMOD_NONE,false));
    if(!name || !*name) name=SDL_GetScancodeName((SDL_Scancode)code);
    size_t n=name?strlen(name):0;
    if(!n || n>cap) return -1;
    memcpy(out,name,n);
    return (int)n;
}
static float play_lens(void) { return play.on?play.stage[PLAY_LENS]:.59f; }

// The camera of every program here. True when the program is ready to draw.
static bool play_program(PlayProgram *p,const char *vertex,const char *fragment,const float *pose,int w,int h) {
    if(!p->id) {
        p->id=program(vertex,fragment);
        if(!p->id) return false;
        const char *names[]={"basis","eye","aspect","lens","look","LIGHT","LIGHTS","wake[0]","beds"};
        for(int i=0;i<9;i++) p->at[i]=glGetUniformLocation(p->id,names[i]);
    }
    float s=sinf(pose[3]),c=cosf(pose[3]),u=sinf(pose[4]),v=cosf(pose[4]);
    float basis[]={c,0,s,-u*s,v,u*c,s*v,u,-c*v};
    glUseProgram(p->id);
    glUniformMatrix3fv(p->at[0],1,GL_FALSE,basis);
    glUniform3fv(p->at[1],1,pose);
    glUniform1f(p->at[2],(float)w/h);
    glUniform1f(p->at[3],play_lens());
    if(p->at[4]>=0) glUniform4fv(p->at[4],PLAY_LENS/4,play.stage);
    if(p->at[7]>=0) glUniform4fv(p->at[7],PLAY_WAKE/4,play.wake);
    if(p->at[8]>=0) glUniform4fv(p->at[8],PLAY_BEDS/4,play.beds);
    if(p->at[6]>=0) {
        int count;
        const float *lights=prop_lit(&count);
        glUniform1i(p->at[6],count);
        if(count) glUniform4fv(p->at[5],count*3,lights);
    }
    return true;
}

// Only while drawing the editor's camera is known. The floor is Y=1.
static void play_dress(const float *pose) {
    if(!play.dressed) return;
    play.stage[0]=pose[0]; play.stage[1]=pose[1]-1.f; play.stage[2]=pose[2];
    prop_stage(play.stage,PLAY_LENS);
}

static bool play_ground(const float *pose,int w,int h) {
    if(!play_program(&play.ground,"screen.vert","ground.frag",pose,w,h)) return false;
    prop_receiver(play.ground.id);
    glBindVertexArray(app.vao[0]);
    glDisable(GL_BLEND);
    glEnable(GL_DEPTH_TEST);
    glDepthMask(GL_TRUE);
    glDepthFunc(GL_ALWAYS);
    glDrawArrays(GL_TRIANGLES,0,3);
    glDepthFunc(GL_LESS);
    glDisable(GL_DEPTH_TEST);
    return true;
}

// Grass and motes stand where the browser puts them: the same seeds, the same
// arithmetic in shaders/look.glsl.
enum { TUFTS=5200, MOTES=260, BLADES=27, STYLE_MEADOW=2 };
static float play_random(Uint32 *s) {
    *s+=0x6d2b79f5u;
    Uint32 t=(*s^*s>>15)*(1u|*s);
    t=(t+(t^t>>7)*(61u|t))^t;
    return (float)((t^t>>14)/4294967296.);
}
static void play_buffer(int location,int size,const float *data,size_t bytes,int divisor) {
    GLuint buffer;
    glGenBuffers(1,&buffer);
    glBindBuffer(GL_ARRAY_BUFFER,buffer);
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)bytes,data,GL_STATIC_DRAW);
    glEnableVertexAttribArray((GLuint)location);
    glVertexAttribPointer((GLuint)location,size,GL_FLOAT,GL_FALSE,0,NULL);
    glVertexAttribDivisor((GLuint)location,(GLuint)divisor);
}
static bool play_scatter(void) {
    float *seeds=SDL_malloc((TUFTS+MOTES)*4*sizeof(float)),blade[BLADES*3],*at=blade;
    if(!seeds) return false;
    for(int k=0;k<3;k++) {
        double a=k*2.1+.3,x=cos(a),z=sin(a),w=.13,lean=.34;
        const double side[]={-1,1,-1,1,0},high[]={0,0,.55,.55,1};
        const int order[]={0,1,3,0,3,2,2,3,4};
        for(int i=0;i<9;i++) {
            double s=side[order[i]],h=high[order[i]];
            *at++=(float)(x*w*s*(1-h)+z*lean*h*h+z*.09);
            *at++=(float)h;
            *at++=(float)(z*w*s*(1-h)-x*lean*h*h-x*.09);
        }
    }
    Uint32 s=0x51f15eu;
    for(int i=0;i<(TUFTS+MOTES)*4;i++) {
        float v=play_random(&s);
        seeds[i]=i>=TUFTS*4 || i%4<2?v:i%4==2?v*6.283f:.7f+v*.6f;
    }
    glGenVertexArrays(2,play.scatter);
    glBindVertexArray(play.scatter[0]);
    play_buffer(0,3,blade,sizeof blade,0);
    play_buffer(1,4,seeds,TUFTS*4*sizeof(float),1);
    glBindVertexArray(play.scatter[1]);
    play_buffer(0,4,seeds+TUFTS*4,MOTES*4*sizeof(float),1);
    SDL_free(seeds);
    return true;
}
static bool play_weather(const float *pose,int w,int h) {
    if(!play.scatter[0] && !play_scatter()) return false;
    int style=(int)play.stage[PLAY_LENS+1],part=app.quality==0?4:app.quality==1?2:1;
    glEnable(GL_DEPTH_TEST);
    if(style==STYLE_MEADOW) {
        if(!play_program(&play.grass,"grass.vert","grass.frag",pose,w,h)) return false;
        prop_receiver(play.grass.id);
        glBindVertexArray(play.scatter[0]);
        glDrawArraysInstanced(GL_TRIANGLES,0,BLADES,TUFTS/part);
    }
    if(!play_program(&play.air,"air.vert","air.frag",pose,w,h)) return false;
    prop_receiver(play.air.id);
    glUniform4fv(glGetUniformLocation(play.air.id,"weather"),2,play.stage+PLAY_AIR);
    glBindVertexArray(play.scatter[1]);
    glDepthMask(GL_FALSE);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE,GL_ONE_MINUS_SRC_ALPHA);
    if(play.stage[95]>0) glDrawArraysInstanced(GL_TRIANGLES,0,60,MOTES/part);
    else if(play.stage[95]==0) glDrawArraysInstanced(GL_TRIANGLE_STRIP,0,4,MOTES/part);
    glDisable(GL_BLEND);
    glDepthMask(GL_TRUE);
    glDisable(GL_DEPTH_TEST);
    return true;
}

// Basins lie over everything solid and under everything in the air.
static bool play_water(const float *pose,int w,int h) {
    if(!play.npool) return true;
    if(!play_program(&play.water,"pool.vert","pool.frag",pose,w,h)) return false;
    prop_receiver(play.water.id);
    if(!play.sheet[0]) {
        glGenVertexArrays(1,play.sheet);
        glGenBuffers(1,play.sheet+1);
        glBindVertexArray(play.sheet[0]);
        glBindBuffer(GL_ARRAY_BUFFER,play.sheet[1]);
        for(GLuint i=0;i<PLAY_QUAD/4;i++) {
            glEnableVertexAttribArray(i);
            glVertexAttribPointer(i,4,GL_FLOAT,GL_FALSE,PLAY_QUAD*sizeof(float),(void *)(i*4*sizeof(float)));
            glVertexAttribDivisor(i,1);
        }
    }
    glBindVertexArray(play.sheet[0]);
    glBindBuffer(GL_ARRAY_BUFFER,play.sheet[1]);
    glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)play.npool*PLAY_QUAD*(GLsizeiptr)sizeof(float),play.pool,GL_STREAM_DRAW);
    glEnable(GL_DEPTH_TEST);
    glDepthMask(GL_TRUE);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE,GL_ONE_MINUS_SRC_ALPHA);
    glDrawArraysInstanced(GL_TRIANGLE_STRIP,0,4,play.npool);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    return true;
}

static bool play_effects(const float *pose,int w,int h) {
    if(!play.nsparks) return true;
    if(!play_program(&play.spark,"spark.vert","spark.frag",pose,w,h)) return false;
    prop_receiver(play.spark.id);
    if(play.s_spark<=0) play.s_spark=glGetUniformLocation(play.spark.id,"spark");
    glUniform4fv(play.s_spark,play.nsparks*3,play.sparks);
    glBindVertexArray(app.vao[0]);
    glEnable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE,GL_ONE_MINUS_SRC_ALPHA);
    glDrawArraysInstanced(GL_TRIANGLE_STRIP,0,4,play.nsparks);
    glDisable(GL_BLEND);
    glDepthMask(GL_TRUE);
    glDisable(GL_DEPTH_TEST);
    return true;
}

// ---- HUD ----------------------------------------------------------------
enum { P_MENU,P_CHOICE,P_SAVED,P_HEALTH,P_HEALTH_MAX,P_LIVES,P_LIVES_MAX,P_SCORE,P_TARGET,
       P_GOT,P_TOTAL,P_BEATEN,P_FOES,P_TIME,P_TIME_WINS,P_STREAK,P_KEYS,P_SHIELD,P_HASTE,
       P_SAY,P_GOAL,P_ACCENT,P_MUTED,P_MOVES,P_ELAPSED,P_AGE,P_STUDIO,P_DASH,P_HURT,P_INTRO,
       P_PRESSED, // buttons of the last tick, for the tests
       // For a game with levels. P_LEVELS is 0 for one scene, P_SCORE counts this level, P_SUM the run.
       P_LEVEL,P_LEVELS,P_SUM,P_BACK,
       P_BEST,P_WINS,P_BEST_TIME,P_NEW,    // records, P_NEW: 1 score, 2 time
       P_POINTS, // 0: this game has no score to show
       P_INVENTORY,P_STOCK, // visible mask and four quantities
       P_MIX=P_STOCK+4, // four volumes of four bits, then which of them are there
       P_GUIDE }; // dark outline and accent, each four (x,y) pairs
enum { INK=0xf6f4efff, SOFT=0xc3c9d4ff, PLATE=0x0a1019b8, DANGER=0xff5b57ff, GOLDEN=0xffc861ff };
static const char *W(int i) { return play.line[i]; }
// The word with values where it has #. Without one they come behind it.
static const char *play_filled(char *out,size_t cap,const char *word,const char *a,const char *b) {
    const char *value[2]={a,b},*hash;
    int used=0;
    *out=0;
    if(!strchr(word,'#')) { SDL_snprintf(out,cap,"%s %s",word,a); return out; }
    while((hash=strchr(word,'#'))) {
        size_t n=strlen(out);
        SDL_snprintf(out+n,cap-n,"%.*s%s",(int)(hash-word),word,used<2 && value[used]?value[used]:"");
        used++;
        word=hash+1;
    }
    SDL_strlcat(out,word,cap);
    return out;
}
static const char *play_level(char *out,size_t cap) {
    char a[16],b[16];
    SDL_snprintf(a,sizeof a,"%d",play.info[P_LEVEL]);
    SDL_snprintf(b,sizeof b,"%d",play.info[P_LEVELS]);
    return play_filled(out,cap,W(W_LEVEL),a,b);
}
// Small captions over a number are capitals.
static const char *play_capital(char *out,size_t cap,const char *word) {
    size_t i=0;
    for(;word[i] && word[i]!='#' && i+1<cap;i++) out[i]=(char)SDL_toupper(word[i]);
    while(i && out[i-1]==' ') i--;
    out[i]=0;
    return out;
}

static unsigned fade(unsigned c,float a) {
    return (c&0xffffff00u)|(unsigned)((c&255u)*SDL_clamp(a,0.f,1.f)+.5f);
}
static unsigned play_accent(void) { return (unsigned)play.info[P_ACCENT]<<8|255u; }
// Dark text on a light accent, light text on a dark one.
static unsigned on_accent(void) {
    unsigned c=play_accent();
    float y=.299f*(c>>24)+.587f*(c>>16&255)+.114f*(c>>8&255);
    return y>140?0x0b1119ff:0xffffffff;
}
// Light accents read well on dark plates. Lift a dark one until it does.
static unsigned accent_text(void) {
    unsigned c=play_accent();
    float k[3]={(float)(c>>24),(float)(c>>16&255),(float)(c>>8&255)};
    float y=.299f*k[0]+.587f*k[1]+.114f*k[2],up=y<150?(150-y)/(256-y):0;
    unsigned out=255;
    for(int i=0;i<3;i++) out|=(unsigned)(k[i]+(255-k[i])*up)<<(24-8*i);
    return out;
}
static void play_centre(UiFont f,float x,float base,float size,unsigned c,const char *t) {
    ui_label(f,x-ui_measure(f,size,t)*.5f,base,size,c,t);
}
static void play_right(UiFont f,float x,float base,float size,unsigned c,const char *t) {
    ui_label(f,x-ui_measure(f,size,t),base,size,c,t);
}
static void play_heart(float x,float y,float d,unsigned c) {
    float r=d*.29f;
    ui_rect(x,y,2*r,2*r,r,c);
    ui_rect(x+d-2*r,y,2*r,2*r,r,c);
    ui_triangle(x+d*.055f,y+r*1.42f,x+d*.945f,y+r*1.42f,x+d*.5f,y+d*.94f,c);
    ui_rect(x+r,y+r*.55f,d-2*r,r*1.0f,0,c);
}
// Word wrap. Returns the baseline after the last line.
static float play_wrap(UiFont f,float x,float base,float size,float width,float step,unsigned c,const char *t,bool centre) {
    char line[256]="";
    while(*t) {
        const char *end=strchr(t,' ');
        size_t n=end?(size_t)(end-t):strlen(t),have=strlen(line);
        if(n>120) n=120;
        char next[512];
        SDL_snprintf(next,sizeof next,"%s%s%.*s",line,have?" ":"",(int)n,t);
        if(have && (ui_measure(f,size,next)>width || strlen(next)>=sizeof line)) {
            if(centre) play_centre(f,x,base,size,c,line); else ui_label(f,x,base,size,c,line);
            base+=step;
            SDL_snprintf(line,sizeof line,"%.*s",(int)n,t);
        } else SDL_strlcpy(line,next,sizeof line);
        t+=n;
        while(*t==' ') t++;
    }
    if(*line) {
        if(centre) play_centre(f,x,base,size,c,line); else ui_label(f,x,base,size,c,line);
        base+=step;
    }
    return base;
}
static void play_number(char *out,size_t cap,int n) {
    if(n<0) { SDL_snprintf(out,cap,"-%d",-n); return; }
    if(n<1000) SDL_snprintf(out,cap,"%d",n);
    else if(n<1000000) SDL_snprintf(out,cap,"%d,%03d",n/1000,n%1000);
    else SDL_snprintf(out,cap,"%d,%03d,%03d",n/1000000,n/1000%1000,n%1000);
}
// Where button i can be clicked.
static void play_place(int i,float x,float y,float w,float h,float scale) {
    if(i>=PLAY_BUTTONS) return;
    play.button[i].x=x*scale; play.button[i].y=y*scale;
    play.button[i].w=w*scale; play.button[i].h=h*scale;
    if(play.nbuttons<=i) play.nbuttons=i+1;
}
static float play_fitting(UiFont f,float size,float least,float room,const char *t);
static void play_button(int i,float x,float y,float w,float h,float scale,float a,const char *t) {
    bool picked=i==play.info[P_CHOICE];
    const int menu=play.info[P_MENU];
    const float size=play_fitting(UI_BOLD,menu==SCREEN_SHOP && play.shop[12]?25:20,12,w-22,t);
    if(picked) {
        ui_rect(x,y,w,h,h*.5f,fade(play_accent(),a));
        play_centre(UI_BOLD,x+w*.5f,y+h*.5f+7,size,fade(on_accent(),a),t);
    } else {
        ui_rect(x,y,w,h,h*.5f,fade(0xffffff1a,a));
        ui_outline(x,y,w,h,h*.5f,1.5f,fade(0xffffff55,a));
        play_centre(UI_BOLD,x+w*.5f,y+h*.5f+7,size,fade(INK,a),t);
    }
    play_place(i,x,y,w,h,scale);
}
// The volumes in the pause menu, as in host/screen.blood.
enum { SLIDER_W=332, SLIDER_AT=110, SLIDER_LINE=166 };
static int play_volumes(void) {
    int n=0;
    for(int i=16;i<20;i++) n+=play.info[P_MIX]>>i&1;
    return n;
}
static int play_volume_at(int row,int *part) {
    for(int i=0;i<4;i++)
        if(play.info[P_MIX]>>(16+i)&1 && !row--) { if(part) *part=i; return play.info[P_MIX]>>(4*i)&15; }
    return 0;
}
static void play_volume(int row,float x,float y,float scale,float a) {
    int part=0,value=play_volume_at(row,&part),i=3+row;
    const bool picked=play.info[P_CHOICE]==i;
    const unsigned ink=fade(picked?INK:SOFT,a);
    const float at=x+SLIDER_AT,on=SLIDER_LINE*value*.1f;
    char buf[8];
    if(picked) ui_rect(x,y,SLIDER_W,32,10,fade(0xffffff1f,a));
    ui_label(UI_SANS,x+10,y+21,play_fitting(UI_SANS,15,9,SLIDER_AT-24,W(W_MUSIC+part)),ink,W(W_MUSIC+part));
    ui_rect(at,y+13,SLIDER_LINE,6,3,fade(0xffffff2e,a));
    if(value) ui_rect(at,y+13,on,6,3,fade(play_accent(),a));
    ui_rect(at+on-7,y+9,14,14,7,fade(INK,a));
    SDL_snprintf(buf,sizeof buf,"%d",value*10);
    play_right(UI_SANS,x+SLIDER_W-10,y+21,15,ink,buf);
    play_place(i,x,y,SLIDER_W,32,scale);
}
// The volume at this place on the slider of button i, or 0 for a button.
static int play_slide(int i,float x) {
    if(play.info[P_MENU]!=SCREEN_PAUSED || i<3 || i>=3+play_volumes()) return 0;
    const float s=play.button[i].w/SLIDER_W;
    int step=(int)floorf((x-play.button[i].x-SLIDER_AT*s)/(SLIDER_LINE*s)*10+.5f);
    return PLAY_SLIDE+(i-3)*11+SDL_clamp(step,0,10);
}
static void play_controls(char *out,size_t cap) {
    // Same rules as the button mapping in play_host.blood.
    int m=play.info[P_MOVES];
    bool jump=m&1,dash=m&2,act=m&4,pad=play.pad!=NULL;
    const int first=pad?LABEL_PAD:LABEL_MAIN;
    size_t n=0;
    *out=0;
#define ADD(KEY,WORD) do { n=strlen(out); SDL_snprintf(out+n,cap-n,"%s%s  %s",n?"     ":"",KEY,W(WORD)); } while(0)
    ADD(pad?"Stick":W(m&8?LABEL_STRAFE:LABEL_MOVE),W_MOVE);
    if(jump) ADD(W(first),W_JUMP);
    if(dash) ADD(W(first+(jump?1:0)),W_DASH);
    if(act) ADD(W(first+2),W_ATTACK);
    ADD(pad?"Start":"Esc",W_PAUSE);
    if(!pad) ADD("M",W_SOUND);
#undef ADD
}

// Fit the objective and opening hint beside the action. Split long words
// between UTF-8 glyphs, as hud_lines does in the Blood player.
typedef struct { char text[2*sizeof play.text[0]]; int count; float width; } PlayLines;
static PlayLines play_lines(UiFont font,float size,const char *text,float room) {
    PlayLines lines={0};
    char *out=lines.text; // At most 255 bytes of text and one NUL per byte.
    if(!room) {
        // Balance two short lines instead of leaving the last word alone.
        float full=ui_measure(font,size,text);
        room=full>420 && full<720?fmaxf(290,full*.6f):420;
    }
    while(*text) {
        int count=0,gap=0;
        float width=0;
        while(text[count]) {
            const char *next=text+count;
            if(SDL_StepUTF8(&next,NULL)==' ') gap=count;
            int bytes=(int)(next-(text+count));
            if(bytes<1 || bytes>4) bytes=1;
            char one[5]={0};
            memcpy(one,text+count,bytes);
            width+=ui_measure(font,size,one);
            if(width>room && count) { if(gap) count=gap; break; }
            count+=bytes;
        }
        memcpy(out,text,count);
        out[count]=0;
        lines.width=fmaxf(lines.width,ui_measure(font,size,out));
        lines.count++;
        out+=count+1;
        text+=count;
        while(*text==' ') text++;
    }
    return lines;
}

static float play_words(PlayLines lines,UiFont font,float x,float base,float size,float step,unsigned ink) {
    const char *line=lines.text;
    for(int i=0;i<lines.count;i++,line+=strlen(line)+1) {
        ui_label(font,x,base,size,ink,line);
        base+=step;
    }
    return base;
}

static void play_objective(float x,float y,bool small) {
    const int *v=play.info;
    float size=small?22:18,step=size+5,number=small?17:14;
    PlayLines title=play_lines(UI_BOLD,size,play.text[1],0);
    struct { const char *name; int done,all; char value[32]; } goals[]={
        {play.text[8],v[P_GOT],v[P_TOTAL],""},{play.text[9],v[P_BEATEN],v[P_FOES],""},{play.text[10],v[P_SCORE],v[P_TARGET],""}};
    float b=fmaxf(214,title.width+42),rows=0;
    for(int i=0;i<3;i++) if(goals[i].all>0) {
        int count=(i==2 || goals[i].done<goals[i].all)?goals[i].done:goals[i].all;
        SDL_snprintf(goals[i].value,sizeof goals[i].value,"%d / %d",count,goals[i].all);
        b=fmaxf(b,ui_measure(UI_SANS,number,goals[i].name)+ui_measure(UI_BOLD,number,goals[i].value)+42);
        rows+=number+20;
    }
    float top=title.count*step;
    if(top || rows) {
        ui_rect(x,y,b,17+top+rows,12,0x0a1019d9);
        if(top) ui_rect(x+12,y+11,4,top-4,2,accent_text());
        play_words(title,UI_BOLD,x+25,y+9+size,size,step,v[P_GOAL]==2?accent_text():INK);
        y+=9+top;
    }
    for(int i=0;i<3;i++) if(goals[i].all>0) {
        bool done=goals[i].done>=goals[i].all;
        ui_label(UI_SANS,x+14,y+number+3,number,SOFT,goals[i].name);
        play_right(UI_BOLD,x+b-14,y+number+3,number,done?accent_text():INK,goals[i].value);
        ui_rect(x+14,y+number+10,b-28,4,2,0xffffff2e);
        float part=SDL_clamp((float)goals[i].done/goals[i].all,0.f,1.f);
        if(part>0) ui_rect(x+14,y+number+10,fmaxf(4,(b-28)*part),4,2,play_accent());
        y+=number+20;
    }
    if(v[P_INTRO]>0 && *play.text[2]) {
        float a=v[P_INTRO]/100.f;
        size=small?20:16;
        PlayLines hint=play_lines(UI_SANS,size,play.text[2],0);
        if(top || rows) y+=16;
        ui_rect(x,y,hint.width+28,16+hint.count*(size+5),10,fade(0x0a1019ca,a));
        play_words(hint,UI_SANS,x+14,y+8+size,size,size+5,fade(INK,a));
    }
}

static void play_meters(float l,float t,float w,float h,float scale) {
    const int *v=play.info;
    if((v[P_MOVES]&16) && v[P_MENU]==SCREEN_NONE) {
        // First person: where attacks go.
        ui_rect(l+w*.5f-5,t+h*.5f-5,10,10,5,0x00000080);
        ui_rect(l+w*.5f-3,t+h*.5f-3,6,6,3,0xfffffff0);
    }
    char buf[64],num[32];
    float x=l+26,y=t+24;
    int top=v[P_HEALTH_MAX];
    if(top>0 && top<=10) {
        float wide=18+top*29;
        ui_rect(x,y,wide,42,21,PLATE);
        for(int i=0;i<top;i++) {
            bool full=i<v[P_HEALTH];
            float d=22+(full && v[P_HURT]>0?v[P_HURT]*.05f:0);
            play_heart(x+12+i*29-(d-22)*.5f,y+11-(d-22)*.5f,d,full?DANGER:0x3d4551ff);
        }
        x+=wide+10;
    } else if(top>10) {
        ui_rect(x,y,230,42,21,PLATE);
        play_heart(x+12,y+11,22,DANGER);
        ui_rect(x+44,y+15,170,12,6,0xffffff2e);
        ui_rect(x+44,y+15,fmaxf(12,170.f*v[P_HEALTH]/top),12,6,DANGER);
        x+=240;
    }
    if(v[P_LIVES_MAX]>1) {
        SDL_snprintf(buf,sizeof buf,"x%d",v[P_LIVES]);
        float wide=54+ui_measure(UI_BOLD,18,buf);
        ui_rect(x,y,wide,42,21,PLATE);
        ui_rect(x+16,y+10,11,11,5.5f,INK);
        ui_rect(x+12,y+23,19,10,5,INK);
        ui_label(UI_BOLD,x+38,y+27.5f,18,INK,buf);
        x+=wide+10;
    }
    if(v[P_KEYS]>0) {
        SDL_snprintf(buf,sizeof buf,"%d",v[P_KEYS]);
        ui_rect(x,y,72,42,21,PLATE);
        ui_outline(x+13,y+14,14,14,7,3.5f,GOLDEN);
        ui_rect(x+26,y+19.5f,15,3.5f,1,GOLDEN);
        ui_rect(x+36,y+21,3.5f,7,1,GOLDEN);
        ui_label(UI_BOLD,x+50,y+27.5f,18,INK,buf);
    }
    if(v[P_MENU]==SCREEN_NONE) play_objective(l+26,y+52,scale<.8f);
    // Score on the right, clock in the middle.
    play_number(num,sizeof num,v[P_SUM]);
    float wide=fmaxf(118,ui_measure(UI_BOLD,30,num)+40);
    x=l+w-26;
    if(v[P_POINTS]) {
        ui_rect(x-wide,t+24,wide,58,14,PLATE);
        { char over[32]; play_right(UI_SANS,x-18,t+43,13,SOFT,play_capital(over,32,W(W_SCORE))); }
        play_right(UI_BOLD,x-18,t+72,30,INK,num);
    }
    if(v[P_POINTS] && v[P_STREAK]>1) {
        SDL_snprintf(buf,sizeof buf,"x%d streak",v[P_STREAK]);
        float b=ui_measure(UI_BOLD,17,buf)+28;
        ui_rect(x-b,t+90,b,32,16,play_accent());
        play_centre(UI_BOLD,x-b*.5f,t+112,17,on_accent(),buf);
    }
    if(v[P_INVENTORY]) {
        // Same layout as Hud.inventory in host/screen.blood.
        float top=t+(!v[P_POINTS]?24:v[P_STREAK]>1?130:90);
        float width=136;
        int rows=0;
        for(int i=0;i<4;i++) if(v[P_INVENTORY]&(1<<i)) {
            width=fmaxf(width,ui_measure(UI_BOLD,17,play.text[12+i])+108);
            rows++;
        }
        ui_rect(x-width,top,width,rows*34+8,13,PLATE);
        top+=4;
        for(int i=0;i<4;i++) if(v[P_INVENTORY]&(1<<i)) {
            int n=v[P_STOCK+i];
            SDL_snprintf(buf,sizeof buf,"%d",n);
            ui_label(UI_BOLD,x-width+15,top+23,17,INK,play.text[12+i]);
            play_right(UI_BOLD,x-15,top+24,20,n?accent_text():SOFT,buf);
            top+=34;
        }
    }
    if(v[P_TIME]>=0) {
        int s=(v[P_TIME]+9)/10;
        bool hurry=s<=10 && !v[P_TIME_WINS];
        SDL_snprintf(buf,sizeof buf,"%d:%02d",s/60,s%60);
        float cx=l+w*.5f,b=fmaxf(116,ui_measure(UI_BOLD,30,buf)+44);
        ui_rect(cx-b*.5f,t+24,b,50,25,hurry?0x7c1520e0:PLATE);
        play_centre(UI_BOLD,cx,t+60,30,INK,buf);
    }
    // Timed powers and the dash, bottom left.
    x=l+26; y=t+h-50;
    const struct { const char *name; int left,span; unsigned ink; } bars[]={
        {(v[P_MOVES]&2)?W(W_DASH):NULL,v[P_DASH],100,INK},{v[P_SHIELD]>0?W(W_SHIELD):NULL,v[P_SHIELD],80,0x7cc4ffff},
        {v[P_HASTE]>0?W(W_HASTE):NULL,v[P_HASTE],80,GOLDEN}};
    for(int i=0;i<3;i++) if(bars[i].name) {
        float part=SDL_clamp((float)bars[i].left/bars[i].span,0.f,1.f);
        ui_rect(x,y,124,30,15,PLATE);
        ui_label(UI_BOLD,x+14,y+20,play_fitting(UI_BOLD,13,8,46,bars[i].name),part>=1 || i?INK:SOFT,bars[i].name);
        ui_rect(x+64,y+13,46,5,2.5f,0xffffff2e);
        if(part>0) ui_rect(x+64,y+13,fmaxf(5,46*part),5,2.5f,i?bars[i].ink:play_accent());
        x+=132;
    }
}

static void play_time(char *out,size_t cap,int tenths) {
    SDL_snprintf(out,cap,"%d:%02d.%d",tenths/600,tenths/10%60,tenths%10);
}
// The records in one line, such as "Best 1,240   /   3 wins   /   Best time 0:38.2".
static bool play_records(char *out,size_t cap) {
    const int *v=play.info;
    char part[3][64]={"","",""},number[32];
    if(v[P_POINTS] && v[P_BEST]>0) {
        play_number(number,sizeof number,v[P_BEST]);
        SDL_snprintf(part[0],sizeof part[0],"%s %s",W(v[P_NEW]&1?W_NEW_BEST:W_BEST),number);
    }
    if(v[P_WINS]>0) {
        play_number(number,sizeof number,v[P_WINS]);
        SDL_snprintf(part[1],sizeof part[1],"%s %s",number,W(v[P_WINS]==1?W_WIN:W_WINS));
        play_time(number,sizeof number,v[P_BEST_TIME]);
        SDL_snprintf(part[2],sizeof part[2],"%s %s",W(v[P_NEW]&2?W_NEW_BEST_TIME:W_BEST_TIME),number);
    }
    *out=0;
    for(int i=0;i<3;i++) if(*part[i]) {
        if(*out) SDL_strlcat(out,"   /   ",cap);
        SDL_strlcat(out,part[i],cap);
    }
    return *out;
}
// Between two levels: what was reached and what comes next. The won level
// stays visible behind it.
static void play_card(float l,float t,float w,float h,float scale,float a) {
    const int *v=play.info;
    char buf[200],stats[3][32],over[3][32];
    const char *names[3]={v[P_POINTS]?play_capital(over[0],32,W(W_SCORE)):NULL,play_capital(over[1],32,W(W_TIME)),v[P_POINTS]?play_capital(over[2],32,W(W_TOTAL)):NULL};
    bool words=*play.text[3];
    float wide=560,tall=words?372:340,x=l+(w-wide)*.5f,y=t+(h-tall)*.5f+(1-a)*18,cx=l+w*.5f;
    ui_rect(l,t,w,h,0,fade(0x05080e8c,a));
    ui_rect(x,y,wide,tall,22,fade(0x0f1622f2,a));
    // One dot for each level, filled up to this one.
    float gap=fminf(26,300.f/v[P_LEVELS]),dx=cx-gap*(v[P_LEVELS]-1)*.5f;
    for(int i=0;i<v[P_LEVELS];i++) ui_rect(dx+i*gap-5,y+27,10,10,5,fade(i<v[P_LEVEL]?play_accent():0xffffff33,a));
    play_centre(UI_SANS,cx,y+68,16,fade(SOFT,a),play_level(buf,sizeof buf));
    float size=38;
    while(size>20 && ui_measure(UI_BOLD,size,play.text[6])>wide-60) size-=2;
    play_centre(UI_BOLD,cx,y+110,size,fade(INK,a),play.text[6]);
    float at=y+128;
    if(words) {
        size=17;
        while(size>12 && ui_measure(UI_SANS,size,play.text[3])>wide-60) size-=1;
        play_centre(UI_SANS,cx,at+16,size,fade(0xe3e6ecff,a),play.text[3]);
        at+=32;
    }
    play_number(stats[0],sizeof stats[0],v[P_SCORE]);
    play_time(stats[1],sizeof stats[1],v[P_ELAPSED]);
    play_number(stats[2],sizeof stats[2],v[P_SUM]);
    for(int i=0;i<3;i++) if(names[i]) {
        float bx=cx-247+i*168;
        ui_rect(bx,at+6,158,68,12,fade(0xffffff17,a));
        play_centre(UI_SANS,bx+79,at+30,13,fade(SOFT,a),names[i]);
        play_centre(UI_BOLD,bx+79,at+59,24,fade(INK,a),stats[i]);
    }
    play_filled(buf,sizeof buf,W(W_NEXT),play.text[7],NULL);
    play_centre(UI_BOLD,cx,at+107,play_fitting(UI_BOLD,17,10,wide-60,buf),fade(accent_text(),a),buf);
    play_button(0,cx-150,at+128,300,54,scale,a,W(W_NEXT_LEVEL));
}

static float play_cap_wide(const char *cap) { return fmaxf(30,ui_measure(UI_BOLD,18,cap)+16); }
static float play_prompt_wide(const char *cap,const char *name) { return ui_measure(UI_BOLD,19,name)+46+play_cap_wide(cap); }
// A key and what it opens, centred on x.
static void play_prompt(float x,float y,const char *cap,const char *name) {
    const float box=play_cap_wide(cap),wide=play_prompt_wide(cap,name),left=x-wide*.5f;
    ui_rect(left,y,wide,46,23,0x0a1019d8);
    ui_rect(left+9,y+8,box,30,8,play_accent());
    play_centre(UI_BOLD,left+9+box*.5f,y+30,18,on_accent(),cap);
    ui_label(UI_BOLD,left+22+box,y+30,19,INK,name);
}
// The largest size, down to a floor, in which the words fit.
static float play_fitting(UiFont f,float size,float least,float room,const char *t) {
    while(size>least && ui_measure(f,size,t)>room) size-=1;
    return size;
}
// The shop or the bag, as Hud.counter in host/screen.blood draws it.
static void play_counter(float l,float t,float w,float h,float scale,float a) {
    const int *v=play.shop,rows=v[2];
    const bool big=v[12]!=0;
    const float wide=big?1036:820,step=big?96:74,head=big?128:110,high=head+rows*step+90;
    const float font=big?26:20,small=big?20:16,cx=l+w*.5f,x=cx-wide*.5f,y=t+(h-high)*.5f;
    ui_rect(l,t,w,h,0,fade(0x05080ea6,a));
    ui_rect(x,y,wide,high,20,fade(0x0f1622f2,a));
    ui_rect(x+34,y+28,40,5,2.5f,fade(play_accent(),a));
    // The bag has no zone. Its name is the second line.
    const char *name=play.wares[v[0]?0:1],*goods=play.wares[2];
    const float size=play_fitting(UI_BOLD,big?37:30,18,wide-68,name);
    const float base=!*goods?head*.65f:big?73:65;
    ui_label(UI_BOLD,x+33,y+base,size,fade(INK,a),name);
    ui_label(UI_BOLD,x+34,y+head-18,play_fitting(UI_BOLD,small+2,9,wide-68,goods),fade(accent_text(),a),goods);
    float top=y+head;
    if(v[3]) ui_triangle(cx-7,top-4,cx+7,top-4,cx,top-13,fade(SOFT,a));
    for(int k=0;k<rows;k++) {
        const bool ready=!v[6+k],picked=v[5]==k;
        const unsigned ink=fade(picked?on_accent():ready?INK:SOFT,picked && !ready?a*.72f:a);
        const char *line[4];
        for(int i=0;i<4;i++) line[i]=play.wares[3+4*k+i];
        ui_rect(x+20,top,wide-40,step-8,14,fade(picked?play_accent():0xffffff14,a));
        const float price=play_fitting(UI_BOLD,font-1,10,wide*.32f,line[2]);
        const float why=play_fitting(UI_SANS,small,9,wide*.32f,line[3]);
        const float room=wide-100-fmaxf(ui_measure(UI_BOLD,price,line[2]),ui_measure(UI_SANS,why,line[3]));
        const float mid=top+step*.5f+3,first=mid-(big?13:10),next=mid+(big?16:13);
        ui_label(UI_BOLD,x+38,*line[1]?first:mid,play_fitting(UI_BOLD,font,7,room,line[0]),ink,line[0]);
        ui_label(UI_SANS,x+38,next,play_fitting(UI_SANS,small,7,room,line[1]),ink,line[1]);
        play_right(UI_BOLD,x+wide-38,*line[3]?first:mid,price,ink,line[2]);
        play_right(UI_SANS,x+wide-38,next,why,ink,line[3]);
        play_place(k,x+20,top,wide-40,step-8,scale);
        top+=step;
    }
    if(v[4]) ui_triangle(cx-7,top-3,cx+7,top-3,cx,top+6,fade(SOFT,a));
    const int end=3+4*rows;
    const float each=(wide-176)*.5f,bottom=y+high-70,shift=v[13]?0:(each+12)*.5f;
    play_button(rows,x+24+shift,bottom,each,50,scale,a,play.wares[end]);
    play_button(rows+1,cx-52+shift,bottom,104,50,scale,a,big?"A-":"A+");
    if(v[13]) play_button(rows+2,x+wide-24-each,bottom,each,50,scale,a,play.wares[end+1]);
}

// The controls: an action, its key and its pad button on each row, then captions, the usual keys and Done.
static void play_keys_page(float l,float t,float w,float h,float scale) {
    const int rows=play.keys[0];
    const float wide=620,step=46,high=106+rows*step+24,cx=l+w*.5f,x=cx-wide*.5f,y=t+(h-high)*.5f;
    ui_rect(l,t,w,h,0,0x05080ecc);
    ui_rect(x,y,wide,high,20,0x0f1622f2);
    ui_rect(x+34,y+28,40,5,2.5f,play_accent());
    ui_label(UI_BOLD,x+33,y+72,play_fitting(UI_BOLD,30,14,wide-68,W(W_CONTROLS)),INK,W(W_CONTROLS));
    for(int i=0;i<rows;i++) {
        const char *name=play.line[PLAY_ROWS+3*i],*key=play.line[PLAY_ROWS+3*i+1],*pad=play.line[PLAY_ROWS+3*i+2];
        const float at=y+100+i*step;
        const bool picked=i==play.info[P_CHOICE],asks=i==play.keys[1];
        const unsigned ink=picked?on_accent():INK;
        ui_rect(x+20,at,wide-40,step-6,12,picked?play_accent():0xffffff14);
        ui_label(UI_BOLD,x+38,at+26,play_fitting(UI_BOLD,18,9,240,name),ink,name);
        if(asks) play_right(UI_BOLD,x+wide-38,at+26,play_fitting(UI_BOLD,18,9,270,W(W_PRESS_KEY)),ink,W(W_PRESS_KEY));
        else {
            play_right(UI_BOLD,x+wide-(*pad?118:38),at+26,play_fitting(UI_BOLD,18,9,190,key),ink,key);
            if(*pad) play_right(UI_SANS,x+wide-38,at+26,18,ink,pad);
        }
        play_place(i,x+20,at,wide-40,step-6,scale);
    }
}

static void play_screens(float l,float t,float w,float h,float scale) {
    const int *v=play.info;
    const int menu=v[P_MENU];
    float a=SDL_clamp(v[P_AGE]/22.f,0.f,1.f),cx=l+w*.5f;
    char buf[200];
    const char *leave=v[P_STUDIO]?"Back to editor":W(W_QUIT);
    a=a*a*(3-2*a);
    if(menu==SCREEN_TITLE) {
        // A soft shade behind the words keeps the level visible on the right.
        ui_shade(l,t,w*.75f,h,false,0x060a12f0);
        float x=l+78,y=t+h*.5f-118;
        float size=62;
        while(size>34 && ui_measure(UI_BOLD,size,play.text[0])>w*.60f) size-=2;
        ui_rect(x,y-size-14,58,6,3,play_accent());
        ui_label(UI_BOLD,x-2,y,size,INK,play.text[0]);
        y=play_words(play_lines(UI_SANS,23,play.text[1],w*.46f),UI_SANS,x,y+42,23,30,0xe3e6ecff);
        y=play_wrap(UI_SANS,x,y+6,17,w*.40f,25,SOFT,play.text[4],false)+8;
        int i=0;
        if(v[P_SAVED]) { play_button(i++,x,y,224,54,scale,1,W(W_CONTINUE)); play_button(i++,x+238,y,190,54,scale,1,W(v[P_SAVED]>1?W_START_OVER:W_NEW_GAME)); }
        else play_button(i++,x,y,224,54,scale,1,W(W_START));
        if(!v[P_STUDIO]) play_button(i++,x+(v[P_SAVED]?442:238),y,120,54,scale,1,leave);
        if(play.shop[13]) play_button(i++,l+w-294,t+36,248,48,scale,1,play.wares[0]);
        play_button(i,l+w-294,t+(play.shop[13]?96:36),248,48,scale,1,W(W_CONTROLS));
        // Something the player must know, such as a save that was put aside.
        if(*play.text[5]) play_wrap(UI_SANS,x,y+88,15,w*.46f,22,GOLDEN,play.text[5],false);
        else if(play_records(buf,sizeof buf)) ui_label(UI_SANS,x,y+88,15,SOFT,buf);
        play_controls(buf,sizeof buf);
        ui_label(UI_SANS,x,t+h-42,play_fitting(UI_SANS,15,9,w-2*78,buf),SOFT,buf);
        return;
    }
    if(menu==SCREEN_PAUSED) {
        ui_rect(l,t,w,h,0,fade(0x05080ea6,a));
        const int rows=play_volumes();
        const float space=rows?rows*34+12.f:0;
        const float more=space+(play.shop[13]?116:58);
        float x=cx-190,y=t+(h-more)*.5f-182;
        ui_rect(x,y,380,364+more,20,fade(0x0f1622f2,a));
        ui_rect(x+34,y+34,40,5,2.5f,fade(play_accent(),a));
        ui_label(UI_BOLD,x+33,y+76,32,fade(INK,a),W(W_PAUSED));
        if(v[P_LEVELS]) play_right(UI_SANS,x+346,y+74,16,fade(SOFT,a),play_level(buf,sizeof buf));
        // Reserve enough space above Resume for the full objective.
        float size=16;
        PlayLines task=play_lines(UI_SANS,size,play.text[1],312);
        while(task.count>3 && size>12) task=play_lines(UI_SANS,--size,play.text[1],312);
        play_words(task,UI_SANS,x+34,y+104,size,task.count>3?14:21,fade(SOFT,a));
        play_button(0,x+34,y+156,312,48,scale,a,W(W_RESUME));
        play_button(1,x+34,y+214,312,48,scale,a,W(v[P_LEVELS]?W_RESTART_LEVEL:W_RESTART));
        play_button(2,x+34,y+272,312,48,scale,a,leave);
        for(int i=0;i<rows;i++) play_volume(i,x+24,y+332+i*34,scale,a);
        if(play.shop[13]) play_button(3+rows,x+34,y+330+space,312,48,scale,a,play.wares[0]);
        play_button(3+rows+!!play.shop[13],x+34,y+272+more,312,48,scale,a,W(W_CONTROLS));
        SDL_snprintf(buf,sizeof buf,"%s   /   M",W(v[P_MUTED]?W_SOUND_OFF:W_SOUND_ON));
        play_centre(UI_SANS,cx,y+346+more,14,fade(SOFT,a),buf);
        return;
    }
    if(menu==SCREEN_CARD) { play_card(l,t,w,h,scale,a); return; }
    if(menu==SCREEN_SHOP) { play_counter(l,t,w,h,scale,a); return; }
    if(menu==SCREEN_CONTROLS) { play_keys_page(l,t,w,h,scale); return; }
    bool won=menu==SCREEN_WON;
    ui_rect(l,t,w,h,0,fade(won?0x060b1299:0x12060ab8,a));
    const bool explain=!won && *play.text[5];
    float y=t+h*.5f-104-(explain?15:0),rise=(1-a)*18;
    ui_rect(cx-34,y-70+rise,68,6,3,fade(won?play_accent():DANGER,a));
    play_centre(UI_BOLD,cx,y-38+rise,18,fade(0xe3e6ecff,a),play.text[0]);
    // The author's words are the headline. Long ones get smaller, then wrap.
    float room=w*.76f,size=SDL_clamp(58*room/fmaxf(room,ui_measure(UI_BOLD,58,play.text[3])),36.f,58.f);
    y=play_wrap(UI_BOLD,cx,y+18+rise,size,room,size*1.15f,fade(INK,a),play.text[3],true)+14;
    if(explain) {
        play_centre(UI_SANS,cx,y+8,19,fade(0xe3e6ecff,a),play.text[5]);
        y+=30;
    }
    char over[3][32];
    const char *names[3]={v[P_POINTS]?play_capital(over[0],32,W(W_SCORE)):NULL,NULL,play_capital(over[2],32,W(W_ELAPSED))};
    char stats[3][32]={"","",""};
    play_number(stats[0],sizeof stats[0],v[P_SUM]);
    if(v[P_LEVELS]) { names[1]=play_capital(over[1],32,W(W_LEVEL)); SDL_snprintf(stats[1],sizeof stats[1],"%d / %d",v[P_LEVEL],v[P_LEVELS]); }
    else if(v[P_TOTAL]>0) { names[1]=play_capital(over[1],32,W(W_COLLECTED)); SDL_snprintf(stats[1],sizeof stats[1],"%d / %d",v[P_GOT],v[P_TOTAL]); }
    else if(v[P_FOES]>0) { names[1]=play_capital(over[1],32,W(W_DEFEATED)); SDL_snprintf(stats[1],sizeof stats[1],"%d / %d",v[P_BEATEN],v[P_FOES]); }
    play_time(stats[2],sizeof stats[2],v[P_ELAPSED]);
    int count=(names[0]!=NULL)+(names[1]!=NULL)+1;
    float x=cx-count*83+5;
    for(int i=0;i<3;i++) if(names[i]) {
        ui_rect(x,y,156,70,12,fade(0xffffff17,a));
        play_centre(UI_SANS,x+78,y+25,13,fade(SOFT,a),names[i]);
        play_centre(UI_BOLD,x+78,y+54,24,fade(INK,a),stats[i]);
        x+=166;
    }
    y+=94;
    if(play_records(buf,sizeof buf)) play_centre(UI_SANS,cx,y+86,16,fade(v[P_NEW]?GOLDEN:SOFT,a),buf);
    if(!won && v[P_LEVELS]) {
        // Continue leads to the last checkpoint. The clock goes on there too.
        const bool back=v[P_BACK]>-2;
        const float each=v[P_BACK]>=0?252:214;
        float at=cx-(back?each+16+430:430)*.5f;
        int i=0;
        if(back) {
            SDL_strlcpy(buf,W(W_CONTINUE),sizeof buf);
            if(v[P_BACK]>=0) {
                char left[32],full[64];
                SDL_snprintf(left,sizeof left,"%d:%02d",(v[P_BACK]+9)/600,(v[P_BACK]+9)/10%60);
                SDL_snprintf(buf,sizeof buf,"%s, %s",W(W_CONTINUE),play_filled(full,sizeof full,W(W_TIME_LEFT),left,NULL));
            }
            play_button(i++,at,y,each,54,scale,a,buf);
            at+=each+16;
        }
        play_button(i++,at,y,207,54,scale,a,W(W_RESTART_LEVEL));
        play_button(i,at+223,y,207,54,scale,a,W(W_MAIN_MENU));
        return;
    }
    play_button(0,cx-222,y,214,54,scale,a,W(W_PLAY_AGAIN));
    play_button(1,cx+8,y,214,54,scale,a,leave);
}

static bool play_overlay(void) {
    if(!play.on || !play.hud) return true;
    float scale=fminf(app.vw/1280.f,app.vh/720.f);
    if(scale<=0 || !ui_begin(app.width,app.height,scale)) return false;
    ui_game_fonts(true);
    float l=app.vx/scale,t=app.vy/scale,w=app.vw/scale,h=app.vh/scale;
    const int *v=play.info;
    play.nbuttons=0;
    // Hits tint the rim of the view. Shield and low health stay readable.
    if(v[P_HURT]>0) ui_shade(l,t,w,h,true,fade(0xf0262cff,v[P_HURT]*.0075f));
    // Positions come from the same Blood camera as the game.
    if(v[P_MENU]==SCREEN_NONE && v[P_GUIDE]) {
        for(int i=P_GUIDE;i<PLAY_INFO;i+=8) {
            unsigned ink=i==P_GUIDE?0x0a1019ffu:play_accent();
            ui_triangle(l+v[i],t+v[i+1],l+v[i+2],t+v[i+3],l+v[i+4],t+v[i+5],ink);
            ui_triangle(l+v[i],t+v[i+1],l+v[i+4],t+v[i+5],l+v[i+6],t+v[i+7],ink);
        }
    }
    if(v[P_MENU]==SCREEN_NONE || v[P_MENU]==SCREEN_PAUSED) play_meters(l,t,w,h,scale);
    if(v[P_MENU]==SCREEN_NONE) {
        float y=t+h-78;
        if(v[P_SAY]>0 && *play.text[5]) {
            float a=v[P_SAY]/100.f,b=fminf(w-120,ui_measure(UI_BOLD,21,play.text[5])+56);
            ui_rect(l+(w-b)*.5f,y-10*(1-a),b,50,25,fade(0x0a1019d8,a));
            play_centre(UI_BOLD,l+w*.5f,y+32-10*(1-a),21,fade(INK,a),play.text[5]);
            y-=60;
        }
        const char *use=W(play.pad?LABEL_PAD+2:LABEL_ATTACK),*bag=W(play.pad?LABEL_PAD+3:LABEL_BAG);
        if(play.shop[0]) play_prompt(l+w*.5f,y,use,play.wares[0]);
        if(play.shop[1]) play_prompt(l+w-30-play_prompt_wide(bag,play.wares[1])*.5f,t+h-78,bag,play.wares[1]);
        // What is heard, for who does not hear it. An arrow says from which side.
        for(int i=0,n=0;i<3;i++) {
            const char *said=play.line[PLAY_HEARD+2-i];
            if(!*said) continue;
            const float wide=ui_measure(UI_BOLD,17,said+1)+72,x=l+w-30-wide,top=t+h-132-44*n++;
            ui_rect(x,top,wide,36,18,0x0a1019d8);
            play_centre(UI_BOLD,x+wide*.5f,top+24,17,INK,said+1);
            if(*said=='<') ui_triangle(x+14,top+18,x+25,top+11,x+25,top+25,play_accent());
            if(*said=='>') ui_triangle(x+wide-14,top+18,x+wide-25,top+11,x+wide-25,top+25,play_accent());
        }
    } else {
        play_screens(l,t,w,h,scale);
        // A persistent storage notice. Leave all menu buttons in place.
        if(v[P_MENU]>=SCREEN_PAUSED && v[P_MENU]<=SCREEN_CARD && *play.text[4]) {
            float size=play_fitting(UI_BOLD,19,12,w-100,play.text[4]);
            float wide=ui_measure(UI_BOLD,size,play.text[4])+40;
            ui_rect(l+(w-wide)*.5f,t+h-41,wide,36,14,0x0a1019f0);
            play_centre(UI_BOLD,l+w*.5f,t+h-16,size,GOLDEN,play.text[4]);
        }
    }
    ui_game_fonts(false);
    ui_end();
    return true;
}

// ---- Input --------------------------------------------------------------
static bool play_spot(float x,float y,float *px,float *py) {
    int w,h;
    if(!SDL_GetWindowSize(app.window,&w,&h) || w<=0 || h<=0) return false;
    *px=x*app.width/w; *py=y*app.height/h;
    return *px>=app.vx && *px<app.vx+app.vw && *py>=app.vy && *py<app.vy+app.vh;
}
static int play_over(float x,float y) {
    for(int i=0;i<play.nbuttons;i++)
        if(x>=play.button[i].x && x<play.button[i].x+play.button[i].w &&
           y>=play.button[i].y && y<play.button[i].y+play.button[i].h) return i;
    return -1;
}

enum { GRAB_FREE, GRAB_WAITING, GRAB_HELD };
static void play_grab(void) {
    play.turn[0]=play.turn[1]=0;
    if(SDL_GetKeyboardFocus()!=app.window) { play.grab=GRAB_WAITING; return; }
    // A system that cannot hold the mouse still turns the camera while it is over the window.
    SDL_SetWindowRelativeMouseMode(app.window,true);
    // The way to the middle of the window is no turn.
    SDL_PumpEvents();
    SDL_FlushEvent(SDL_EVENT_MOUSE_MOTION);
    play.grab=GRAB_HELD;
}
static void play_let_go(int next) {
    if(play.grab==GRAB_HELD) SDL_SetWindowRelativeMouseMode(app.window,false);
    play.grab=next;
}

// 1 hides the mouse and keeps it for the camera, 0 lets it go. Returns whether
// the game has it now. A window in the background gets it with the next click.
int px_play_capture(int on) {
    if(!on || !app.windowed || !play.on) { play_let_go(GRAB_FREE); return 0; }
    if(play.grab!=GRAB_HELD) play_grab();
    return play.grab==GRAB_HELD;
}

// One event. -1: not for the game, 0: consumed, otherwise a PLAY_ code. Taps
// are kept until the next tick, so a press shorter than a frame still counts.
// Right Shift and J also work as long as nobody changed the key beside them or needs them elsewhere.
static int play_second(int action,int usual,int second) {
    if(play.keys[2+action]!=usual) return -1;
    for(int i=0;i<PLAY_KEYS;i++) if(play.keys[2+i]==second) return -1;
    return second;
}
int play_event(const SDL_Event *e) {
    if(!play.on || !play.hud) return -1;
    bool menu=play.info[P_MENU]!=SCREEN_NONE;
    float x,y;
    switch(e->type) {
    case SDL_EVENT_WINDOW_FOCUS_LOST: 
        play.lost=true; play.tapped=0; play.mouse=false;
        if(play.grab) play_let_go(GRAB_WAITING);
        return -1;
    case SDL_EVENT_GAMEPAD_ADDED:
        if(!play.pad) play.pad=SDL_OpenGamepad(e->gdevice.which);
        return 0;
    case SDL_EVENT_GAMEPAD_REMOVED:
        if(play.pad && SDL_GetGamepadID(play.pad)==e->gdevice.which) {
            SDL_CloseGamepad(play.pad); play.pad=NULL; play.lost=true;
        }
        return 0;
    case SDL_EVENT_GAMEPAD_AXIS_MOTION: {
        if(e->gaxis.axis!=SDL_GAMEPAD_AXIS_LEFTY || !menu) return 0;
        int way=e->gaxis.value>19000?1:e->gaxis.value<-19000?-1:abs(e->gaxis.value)<11000?0:play.stick;
        if(way==play.stick) return 0;
        play.stick=way;
        return way?way>0?PLAY_DOWN:PLAY_UP:0;
    }
    case SDL_EVENT_GAMEPAD_BUTTON_DOWN: {
        const int *pads=play.keys+2+PLAY_KEYS,b=e->gbutton.button;
        if(menu && play.keys[1]>=0) return b==SDL_GAMEPAD_BUTTON_START?PLAY_BACK:PLAY_PAD_TAKEN+b;
        if(b==pads[3] && b!=SDL_GAMEPAD_BUTTON_SOUTH && b!=SDL_GAMEPAD_BUTTON_EAST) return PLAY_BAG;
        if(!menu) {
            if(b==pads[3]) return PLAY_BAG;
            for(int i=0;i<3;i++) if(b==pads[i]) { play.tapped|=1u<<i; return 0; }
        }
        switch(b) {
        case SDL_GAMEPAD_BUTTON_START: return PLAY_PAUSE;
        case SDL_GAMEPAD_BUTTON_DPAD_UP: return menu?PLAY_UP:0;
        case SDL_GAMEPAD_BUTTON_DPAD_DOWN: return menu?PLAY_DOWN:0;
        case SDL_GAMEPAD_BUTTON_DPAD_LEFT: return menu?PLAY_LEFT:0;
        case SDL_GAMEPAD_BUTTON_DPAD_RIGHT: return menu?PLAY_RIGHT:0;
        case SDL_GAMEPAD_BUTTON_SOUTH: return menu?PLAY_ACCEPT:0;
        case SDL_GAMEPAD_BUTTON_EAST: return menu?PLAY_BACK:0;
        default: return 0;
        }
    }
    case SDL_EVENT_MOUSE_MOTION: {
        if(play.grab==GRAB_HELD && !menu) { play.turn[0]+=e->motion.xrel; play.turn[1]+=e->motion.yrel; return 0; }
        if(!play_spot(e->motion.x,e->motion.y,&x,&y)) return -1;
        // A held button drags the volume that it took.
        int code=menu && e->motion.state&SDL_BUTTON_LMASK?play_slide(play.info[P_CHOICE],x):0;
        if(code) return play_volume_at((code-PLAY_SLIDE)/11,NULL)==(code-PLAY_SLIDE)%11?0:code;
        int i=menu?play_over(x,y):-1;
        return i>=0 && i!=play.info[P_CHOICE]?(play.info[P_MENU]==SCREEN_CONTROLS?PLAY_ABOVE:PLAY_HOVER)+i:0;
    }
    case SDL_EVENT_MOUSE_BUTTON_UP:
        if(e->button.button==SDL_BUTTON_LEFT) play.mouse=false;
        return -1;
    case SDL_EVENT_MOUSE_BUTTON_DOWN:
        // A held mouse has no place on the screen.
        if((menu || play.grab!=GRAB_HELD) && !play_spot(e->button.x,e->button.y,&x,&y)) return -1;
        if(e->button.button!=SDL_BUTTON_LEFT) return 0;
        if(!menu && play.grab==GRAB_WAITING) { play_grab(); return 0; } // this click is no attack
        if(menu) { int i=play_over(x,y),code=play_slide(i,x); return code?code:i>=0?(play.info[P_MENU]==SCREEN_CONTROLS?PLAY_PICK:PLAY_CHOOSE)+i:0; }
        play.tapped|=4; play.mouse=true;
        return 0;
    case SDL_EVENT_KEY_DOWN: {
        SDL_Keycode k=e->key.key;
        if(e->key.mod&(SDL_KMOD_CTRL|SDL_KMOD_ALT|SDL_KMOD_GUI)) return -1;
        const int *keys=play.keys+2,code=e->key.scancode;
        // Only Escape and the bag's key may leave the game. P and Start stop and go on.
        if(k==SDLK_ESCAPE) return e->key.repeat?0:PLAY_BACK;
        if(menu && play.keys[1]>=0) return e->key.repeat?0:PLAY_TAKEN+code;
        if(k==SDLK_P) return e->key.repeat?0:PLAY_PAUSE;
        if(k==SDLK_M) return e->key.repeat?0:PLAY_MUTE;
        if(k==SDLK_R) return e->key.repeat?0:PLAY_RESTART;
        if(code==keys[7]) return e->key.repeat?0:PLAY_BAG;
        if(menu) {
            if(k==SDLK_UP || k==SDLK_W) return PLAY_UP;
            if(k==SDLK_LEFT || k==SDLK_A) return PLAY_LEFT;
            if(k==SDLK_RIGHT || k==SDLK_D) return PLAY_RIGHT;
            if(k==SDLK_DOWN || k==SDLK_S || k==SDLK_TAB) return PLAY_DOWN;
            if(!e->key.repeat && (k==SDLK_RETURN || k==SDLK_KP_ENTER || k==SDLK_SPACE || k==SDLK_E)) return PLAY_ACCEPT;
        } else if(!e->key.repeat) {
            if(code==keys[4]) play.tapped|=1;
            if(code==keys[5] || code==play_second(5,SDL_SCANCODE_LSHIFT,SDL_SCANCODE_RSHIFT)) play.tapped|=2;
            if(code==keys[6] || code==play_second(6,SDL_SCANCODE_E,SDL_SCANCODE_J)) play.tapped|=4;
        }
        // Function keys and full screen stay with the host.
        return (k>=SDLK_F1 && k<=SDLK_F12) || k==SDLK_F?-1:0;
    }
    default: return -1;
    }
}

static void play_stick(SDL_GamepadAxis across,SDL_GamepadAxis down,float *axes) {
    float x=SDL_GetGamepadAxis(play.pad,across)/32767.f;
    float y=SDL_GetGamepadAxis(play.pad,down)/32767.f;
    float r=hypotf(x,y),dead=.19f;
    // Rescale after the dead zone, so slow walking stays possible.
    if(r>dead) { float k=fminf(1,(r-dead)/(1-dead))/r; axes[0]+=x*k; axes[1]+=y*k; }
}

// Held and tapped buttons: 1 Space or A, 2 Shift or B, 4 E, J, mouse or X.
// Bit 8 reports a lost window or pad once. axes[0] is right, axes[1] is back.
// The key that chose Start or Resume must be let go before it plays a move.
int px_play_pad(float *axes,size_t n) {
    if(n!=2 || !axes) return -1;
    int bits=(int)play.tapped,held=0;
    play.tapped=0;
    axes[0]=axes[1]=0;
    if(play.lost) { bits|=8; play.lost=false; }
    if(!app.windowed || !play.on) return bits;
    if(SDL_GetKeyboardFocus()==app.window) {
        const bool *k=SDL_GetKeyboardState(NULL);
        const int *own=play.keys+2;
        const int shift=play_second(5,SDL_SCANCODE_LSHIFT,SDL_SCANCODE_RSHIFT),j=play_second(6,SDL_SCANCODE_E,SDL_SCANCODE_J);
        axes[0]=(float)((k[own[3]] || k[SDL_SCANCODE_RIGHT])-(k[own[1]] || k[SDL_SCANCODE_LEFT]));
        axes[1]=(float)((k[own[2]] || k[SDL_SCANCODE_DOWN])-(k[own[0]] || k[SDL_SCANCODE_UP]));
        if(k[own[4]]) held|=1;
        if(k[own[5]] || (shift>=0 && k[shift])) held|=2;
        if(k[own[6]] || (j>=0 && k[j]) || play.mouse) held|=4;
    }
    if(play.pad) {
        play_stick(SDL_GAMEPAD_AXIS_LEFTX,SDL_GAMEPAD_AXIS_LEFTY,axes);
        axes[0]+=(float)(SDL_GetGamepadButton(play.pad,SDL_GAMEPAD_BUTTON_DPAD_RIGHT)-SDL_GetGamepadButton(play.pad,SDL_GAMEPAD_BUTTON_DPAD_LEFT));
        axes[1]+=(float)(SDL_GetGamepadButton(play.pad,SDL_GAMEPAD_BUTTON_DPAD_DOWN)-SDL_GetGamepadButton(play.pad,SDL_GAMEPAD_BUTTON_DPAD_UP));
        for(int i=0;i<3;i++) if(SDL_GetGamepadButton(play.pad,(SDL_GamepadButton)play.keys[2+PLAY_KEYS+i])) held|=1<<i;
    }
    play.stale=play.info[P_MENU]!=SCREEN_NONE?held:play.stale&held;
    return bits|(held&~play.stale);
}

// What turns the camera, raw: mouse counts since the last call, then the right
// stick from -1 to 1. Right and down are positive. Nothing turns behind a menu.
int px_play_look(float *out,size_t n) {
    if(n!=4 || !out) return -1;
    out[0]=play.turn[0]; out[1]=play.turn[1]; out[2]=out[3]=0;
    play.turn[0]=play.turn[1]=0;
    if(app.windowed && play.on && play.pad && play.info[P_MENU]==SCREEN_NONE)
        play_stick(SDL_GAMEPAD_AXIS_RIGHTX,SDL_GAMEPAD_AXIS_RIGHTY,out+2);
    return 0;
}
static void play_close(void) {
    play_let_go(GRAB_FREE);
    if(play.pad) SDL_CloseGamepad(play.pad);
    memset(&play,0,sizeof play);
}
