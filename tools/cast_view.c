// Draw imported characters through the desktop's own prop path, without a
// game: contact sheets of every clip, GPU against CPU skinning, timings, and
// the joint matrices the browser must reproduce. Input is `character pack`.
//   cast_view sheet  MODEL.pxc OUT.ppm [TURN] [RRGGBB]   eight clips, four moments each
//   cast_view strip  MODEL.pxc OUT.ppm [--stage] [--focus X Y Z FOV] STATE ANGLE EYE_Y TICK...  selected poses
//   cast_view cast   OUT.ppm MODEL.pxc[:STATE:SHARE] ...  up to 23 side by side, close up
//   cast_view match  MODEL.pxc              GPU frames against CPU skinning
//   cast_view bench  MODEL.pxc              1, 16 and 64 characters
//   cast_view extras MODEL.pxc [OUT.ppm]    extra rows against placements, pixel for pixel
//   cast_view gaits  MODEL.pxc OUT          the poses that a crowd shares
//   cast_view poses  MODEL.pxc SCRIPT OUT   matrices after each scripted tick
#include "../graphics/material.c"
#include "../graphics/mesh.c"
#include "../graphics/gl_api.c"

// This harness never opens a streamed world. Mirror regions_shade's closed
// state without linking the terrain renderer and its streaming dependencies.
void regions_shade(int on,int lights,int land) {
    (void)lights;
    (void)land;
    if(on>=0) glUniform1i(on,0);
}

typedef struct {
    int nv,ni,joints,shown,nb,nf,parts;     // floats, indices, ...
    float radius;
    const float *vertices,*bind,*frames,*strides;
    const unsigned *indices;
    const int *takes;
    const unsigned char *binding,*tail;     // tail: the parts
    size_t size;
} Pack;
typedef struct { int first,count; float factors[11]; int same[4]; const unsigned char *map[4]; int bytes[4]; } PackPart;

static int fail(const char *what) { fprintf(stderr,"cast_view: %s\n",what); return 1; }

static bool pack_open(const char *path,Pack *p) {
    size_t n=0;
    const unsigned char *d=SDL_LoadFile(path,&n);
    if(!d || n<256 || memcmp(d,"PXC1",4)) return false;
    const int *h=(const int*)(d+4);
    p->nv=h[0]; p->ni=h[1]; p->joints=h[2]; p->shown=h[3];
    int bind=h[4]; p->nb=h[5]; p->nf=h[6]; p->parts=h[7];
    memcpy(&p->radius,h+8,4);
    p->takes=h+9;
    int moves=p->joints?RIG_TAKES:0;
    p->strides=(const float*)(p->takes+moves*4);
    p->vertices=p->strides+moves;
    p->indices=(const unsigned*)(p->vertices+p->nv);
    p->bind=(const float*)(p->indices+p->ni);
    p->binding=(const unsigned char*)(p->bind+bind);
    p->frames=(const float*)(p->binding+p->nb);
    p->tail=(const unsigned char*)(p->frames+p->nf);
    p->size=n;
    return p->tail<d+n && p->parts>0 && p->parts<=PART_MAX;
}

static int parts_read(const Pack *p,PackPart *out) {
    const unsigned char *d=p->tail;
    for(int i=0;i<p->parts;i++) {
        PackPart *q=out+i;
        memcpy(&q->first,d,4); memcpy(&q->count,d+4,4); memcpy(q->factors,d+8,44); memcpy(q->same,d+52,16);
        d+=68;
        for(int k=0;k<4;k++) {
            memcpy(&q->bytes[k],d,4); d+=4;
            q->map[k]=d; d+=(q->bytes[k]+3)/4*4;
        }
    }
    return p->parts;
}

#include "../graphics/look.h"
bool look_classic(void) { return false; }
static GLuint compile(const char *name,GLenum type) {
    char path[4096],log[4096];
    snprintf(path,sizeof path,"%s../shaders/%s",SDL_GetBasePath(),name);
    char *source=SDL_LoadFile(path,NULL);
    if(!source) return 0;
    GLuint id=glCreateShader(type);
    bool whole=look_source(id,source);
    SDL_free(source);
    if(!whole) return 0;
    glCompileShader(id);
    GLint ok=0;
    glGetShaderiv(id,GL_COMPILE_STATUS,&ok);
    if(!ok) { glGetShaderInfoLog(id,sizeof log,NULL,log); fprintf(stderr,"%s\n%s\n",name,log); return 0; }
    return id;
}

static GLuint build(const char *vertex,const char *fragment) {
    GLuint id=glCreateProgram();
    GLuint vs=compile(vertex,GL_VERTEX_SHADER),fs=compile(fragment,GL_FRAGMENT_SHADER);
    GLuint lights=strcmp(fragment,"prop.frag")?0:compile("lighting.frag",GL_FRAGMENT_SHADER);
    if(!vs || !fs) return 0;
    glAttachShader(id,vs); glAttachShader(id,fs);
    if(lights) glAttachShader(id,lights);
    glLinkProgram(id);
    GLint ok=0;
    glGetProgramiv(id,GL_LINK_STATUS,&ok);
    if(!ok) { char log[4096]; glGetProgramInfoLog(id,sizeof log,NULL,log); fprintf(stderr,"%s\n",log); return 0; }
    const struct { const char *name; int unit; } units[]={{"atlas",0},{"albedoMap",3},{"detailMap",4},{"surfaceMap",5},{"shadowMap",6},{"emissionMap",8}};
    glUseProgram(id);
    for(size_t i=0;i<SDL_arraysize(units);i++) {
        GLint at=glGetUniformLocation(id,units[i].name);
        if(at>=0) glUniform1i(at,units[i].unit);
    }
    return id;
}

static bool upload_pack(int slot,const Pack *p) {
    PackPart parts[PART_MAX];
    parts_read(p,parts);
    PackPart *a=parts;
    if(px_prop(slot,p->radius,p->vertices,(size_t)p->nv,p->indices,(size_t)p->ni,a->map[0],(size_t)a->bytes[0],a->map[1],(size_t)a->bytes[1],
               a->map[2],(size_t)a->bytes[2],a->map[3],(size_t)a->bytes[3],a->factors,11)) return false;
    for(int i=0;i<p->parts;i++) {
        a=parts+i;
        if(px_prop_part(slot,i,a->first,a->count,a->map[0],(size_t)a->bytes[0],a->map[1],(size_t)a->bytes[1],
                        a->map[2],(size_t)a->bytes[2],a->map[3],(size_t)a->bytes[3],a->factors,11,a->same,4)) return false;
    }
    return !p->joints || !px_skin(slot,p->joints,p->shown,p->bind,(size_t)p->nv,p->binding,(size_t)p->nb,p->frames,(size_t)p->nf,
                                  p->takes,RIG_TAKES*4,p->strides,RIG_TAKES);
}

// Directional key with a cool rim and warm fill for contact previews.
// browser/skin/sheet.cjs uses the same setup rotated 180 degrees.
static bool stage_light;

// A slab whose top is the grid floor at y=1.
static bool upload_floor(void) {
    float v[4*8]; const float at[4][2]={{-1,-1},{1,-1},{1,1},{-1,1}};
    for(int i=0;i<4;i++) { float q[]={at[i][0],0,at[i][1],0,1,0,at[i][0],at[i][1]}; memcpy(v+i*8,q,sizeof q); }
    const unsigned tri[]={0,2,1,0,3,2};
    float factors[]={.30f,.33f,.40f,1,.72f,0,1,0,0,0,0};
    if(stage_light) memcpy(factors,(float[]){.026f,.036f,.062f},3*sizeof(float));
    return !px_prop(0,1.f,v,32,tri,6,NULL,0,NULL,0,NULL,0,NULL,0,factors,11);
}

static void matrix(float *m,float x,float y,float z,float yaw,float sx,float sy,float sz) {
    float s=sinf(yaw),c=cosf(yaw);
    const float t[]={c*sx,0,-s*sx,0, 0,sy,0,0, s*sz,0,c*sz,0, x,y,z,1};
    memcpy(m,t,sizeof t);
}

// The way to the sun, as prop_draw has it.
static void sunward(float *l,float sun) {
    const float day[]={.247f,.025f+.30f*sun+1.40f*sun*sun*sun,-1.f};
    const float studio[]={.854f,1.12f,-.545f};
    const float *v=stage_light?studio:day;
    float n=sqrtf(v[0]*v[0]+v[1]*v[1]+v[2]*v[2]);
    for(int i=0;i<3;i++) l[i]=v[i]/n;
}

// Orthographic light camera around the stage.
static void light(float *m,float sun,float reach) {
    float l[3];
    sunward(l,sun);
    float r=sqrtf(l[0]*l[0]+l[2]*l[2]),a[3]={l[2]/r,0,-l[0]/r};
    float u[3]={l[1]*a[2]-l[2]*a[1],l[2]*a[0]-l[0]*a[2],l[0]*a[1]-l[1]*a[0]};
    for(int i=0;i<3;i++) { m[i*4]=a[i]/reach; m[i*4+1]=u[i]/reach; m[i*4+2]=-l[i]/(reach*4); m[i*4+3]=0; }
    m[12]=-u[1]*0-a[1]; m[13]=-u[1]/reach; m[14]=l[1]/(reach*4); m[15]=1;
    m[12]=-a[1]/reach;
}

enum { CELL=600 };
static GLuint fbo,color,zbuffer;
static int width,height;
static bool screen(int w,int h) {
    width=w; height=h;
    glGenFramebuffers(1,&fbo);
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glGenTextures(1,&color);
    glBindTexture(GL_TEXTURE_2D,color);
    glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA16F,w,h,0,GL_RGBA,GL_FLOAT,NULL);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,color,0);
    glGenTextures(1,&zbuffer);
    glBindTexture(GL_TEXTURE_2D,zbuffer);
    glTexImage2D(GL_TEXTURE_2D,0,GL_DEPTH_COMPONENT24,w,h,0,GL_DEPTH_COMPONENT,GL_FLOAT,NULL);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,zbuffer,0);
    return glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
}

// Daylight with a positive look[8].w reach. A zero reach fogs every
// fragment to the horizon and makes even broken skinning look identical.
static float rig_light[96]={0,0,0,0, 0,0,0,.72f, 3.0f,2.7f,2.3f,1.f, .50f,.60f,.78f,0, .30f,.26f,.24f,.002f, .16f,.20f,.29f,4.f, .10f,.13f,.20f,.35f, [35]=150.f};
static const float stage_rig[96]={
    [7]=.82f, 2.55f,2.30f,2.06f,1, .25f,.32f,.41f,0, .13f,.09f,.08f,.29f,
    .022f,.029f,.048f,5.5f, .013f,.018f,.03f,0, [35]=18,
    [48]=-.34f,1.74f,.78f,2.18f, -.65f,1.16f,-1.48f,2.2f,
    [72]=.63f,1.2f,2.2f,0, .86f,.60f,.36f,0,
};
static const int own[48]={[0 ... 47]=-1};
static int crop[4];     // keeps a zoomed view inside its cell
static float sunlight=.55f;

static bool frame(const float *batch,size_t count,const float *eye,int w,int h,int x,int y) {
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glViewport(x,y,w,h);
    if(prop_shadow(batch,(count+1)*16,0,NULL,0)) return false;
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glViewport(x,y,w,h);
    prop_atmosphere(3,0,0,0);
    memcpy(rig_light,(float[]){eye[0],eye[1]-1,eye[2]},12);
    sunward(rig_light+4,sunlight);
    prop_stage(rig_light,96);
    static const int groups[6]={0};
    if(crop[2]) { glEnable(GL_SCISSOR_TEST); glScissor(crop[0],crop[1],crop[2],crop[3]); }
    bool ok=!prop_draw(eye,batch+16,count*16,sunlight,(float)w/h,-1,0,0,NULL,0,groups,false);
    glDisable(GL_SCISSOR_TEST);
    return ok;
}

static void look(float *eye,float x,float y,float z,float yaw,float pitch,float away) {
    float f[3]={sinf(yaw)*cosf(pitch),sinf(pitch),-cosf(yaw)*cosf(pitch)};
    eye[0]=x-f[0]*away; eye[1]=y-f[1]*away; eye[2]=z-f[2]*away; eye[3]=yaw; eye[4]=pitch;
}

// curve() of shaders/look.glsl for one channel.
static float display_channel(const float *rgb,int k) {
    float x=fmaxf(0,fminf(rgb[0],fminf(rgb[1],rgb[2]))),deep=.75f*(x<.08f?x-6.25f*x*x:.04f);
    float c=fmaxf(0,rgb[k]-deep),peak=fmaxf(rgb[0],fmaxf(rgb[1],rgb[2]))-deep;
    if(peak>.76f) {
        float d=.24f,fresh=1-d*d/(peak+d-.76f);
        c*=fresh/peak;
        c+=(fresh-c)*(1-1/(.15f*(peak-fresh)+1));
    }
    c=fminf(1,c);
    return c<.0031308f?12.92f*c:1.055f*powf(c,1/2.4f)-.055f;
}

static unsigned char *grab(void) {
    float *px=malloc((size_t)width*height*12);
    unsigned char *out=malloc((size_t)width/2*(height/2)*3);
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glPixelStorei(GL_PACK_ALIGNMENT,1);
    glReadPixels(0,0,width,height,GL_RGB,GL_FLOAT,px);
    for(int y=0;y<height/2;y++) for(int x=0;x<width/2;x++) for(int k=0;k<3;k++) {
        float s=0;
        for(int j=0;j<4;j++) s+=display_channel(px+((size_t)(height-1-2*y-j/2)*width+2*x+j%2)*3,k)/4;
        out[((size_t)y*(width/2)+x)*3+k]=(unsigned char)(255*s+.5f);
    }
    free(px);
    return out;
}

static bool write_ppm(const char *path,const unsigned char *px) {
    FILE *f=fopen(path,"wb");
    if(!f) return false;
    fprintf(f,"P6\n%d %d\n255\n",width/2,height/2);
    size_t n=(size_t)(width/2)*(height/2);
    bool ok=fwrite(px,3,n,f)==n;
    return !fclose(f) && ok;
}

// Speed that plays the walk cycle at its authored rate.
static int walk_speed(const Rig *rig,float metres) {
    const Take *t=&rig->takes[CLIP_MOVE];
    return t->mode==TAKE_STRIDE?(int)(t->stride*metres*120000.f/t->ticks):1000;
}

static const char *states[8]={"idle","move","dash","hurt","cheer","attack","jump","die"};

static int dyed=-1;
static int sheet(const char *path,float turn) {
    enum { ROWS=4, TALL=640 };
    if(!screen(8*CELL,ROWS*TALL)) return fail("no framebuffer");
    glClearColor(rig_light[20],rig_light[21],rig_light[22],1);
    glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
    float batch[48];
    light(batch,.55f,3.2f);
    matrix(batch+16,0,1,0,0,60,1,60);
    matrix(batch+32,0,1,0,3.14159f+turn,1.5f,1.5f,1.5f);
    const int pairs[]={0,1,1,2};
    const float tall[]={1,1.5f};
    const int dye[]={-1,dyed};
    if(px_entities(pairs,4,own,48) || px_heights(tall,2) || px_tints(dye,2)) return fail("scene");
    const Rig *rig=&assets[1].rig;
    for(int s=0;s<8;s++) {
        px_actors(NULL,0);
        int length=rig->takes[s].ticks,speed=s==CLIP_MOVE || s==CLIP_DASH?walk_speed(rig,1.5f):0,tick=0;
        for(int r=0;r<ROWS;r++) {
            // Loops show even phases, single actions end on their last pose.
            bool loop=rig->takes[s].mode==TAKE_LOOP || rig->takes[s].mode==TAKE_STRIDE;
            int until=loop?length*r/ROWS:r==0?length/6:length*r/(ROWS-1)-(rig->takes[s].mode==TAKE_ONCE && r==3?1+length/8:0);
            for(;tick<=until;tick++) {
                int row[]={2,s,tick,speed};
                if(px_actors(row,4)) return fail("actors");
            }
            float eye[5];
            look(eye,0,1.75f,0,3.14159f-.62f,-.17f,2.75f+fmaxf(0,assets[1].radius-.55f)*1.6f);
            if(!frame(batch,2,eye,CELL,TALL,s*CELL,(ROWS-1-r)*TALL)) return fail("draw");
        }
        fprintf(stderr,"%s | %d ticks\n",states[s],length);
    }
    return write_ppm(path,grab())?0:fail("cannot write");
}

// Explicit app ticks, with the same camera as browser/skin/sheet.cjs.
// The floor is one metre above the editor origin. EYE_Y is above the floor.
static int strip(const char *path,int n,char **args) {
    enum { WIDE=896, TALL=1024, MAX_POSES=8 };
    float focus[4]={0,.75f,0,27};
    if(n>0 && !strcmp(args[0],"--focus")) {
        if(n<5) return fail("--focus needs target X Y Z and vertical field of view");
        for(int i=0;i<4;i++) {
            char *end;
            float v=strtof(args[i+1],&end);
            if(end==args[i+1] || *end || !isfinite(v) || (i<3?fabsf(v)>3.f:v<8.f || v>75.f))
                return fail("use --focus X Y Z in -3 to 3 stage metres, then a vertical field of view in 8 to 75 degrees");
            focus[i]=v;
        }
        n-=5; args+=5;
    }
    if(n<4 || n>3+MAX_POSES) return fail("strip needs STATE ANGLE EYE_Y and 1 to 8 ticks");
    int clip=0;
    while(clip<8 && strcmp(args[0],states[clip])) clip++;
    if(clip==8) return fail("unknown state");
    char *end;
    float angle=strtof(args[1],&end);
    if(end==args[1] || *end || !isfinite(angle) || fabsf(angle)>360.f) return fail("angle outside -360 to 360");
    float above=strtof(args[2],&end);
    if(end==args[2] || *end || !isfinite(above) || above<.01f || above>3.f) return fail("eye height outside .01 to 3 m");
    int ticks[MAX_POSES],count=n-3;
    for(int i=0;i<count;i++) {
        long t=strtol(args[3+i],&end,10);
        if(end==args[3+i] || *end || t<0 || t>1200 || (i && t<=ticks[i-1])) return fail("ticks must increase from 0 to 1200");
        ticks[i]=(int)t;
    }
    float eye[5],batch[48],sun[3];
    float away=3.8f+fmaxf(0,assets[1].radius-.55f)*1.6f;
    float yaw=3.14159265f*(1.f-angle/180.f);
    if(fabsf(focus[1]-above)>=away) return fail("focus is too far above or below the eye");
    // Rotate the target through the same 180 degrees as the model.
    look(eye,-focus[0],1+focus[1],-focus[2],yaw,asinf((focus[1]-above)/away),away);
    sunward(sun,sunlight);
    prop_view(tanf(focus[3]*3.14159265f/360.f),sun);
    light(batch,sunlight,3.2f);
    matrix(batch+16,0,1,0,0,60,1,60);
    matrix(batch+32,0,1,0,3.14159265f,1.5f,1.5f,1.5f);
    const int pairs[]={0,1,1,2};
    const float tall[]={1,1.5f};
    if(px_entities(pairs,4,own,48) || px_heights(tall,2)) return fail("scene");
    if(!screen(count*WIDE,TALL)) return fail("no framebuffer");
    glClearColor(rig_light[20],rig_light[21],rig_light[22],1);
    glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
    int tick=0,speed=clip==CLIP_MOVE || clip==CLIP_DASH?walk_speed(&assets[1].rig,1.5f):0;
    px_actors(NULL,0);
    for(int i=0;i<count;i++) {
        for(;tick<=ticks[i];tick++) {
            int row[]={2,clip,tick,speed};
            if(px_actors(row,4)) return fail("actors");
        }
        if(!frame(batch,2,eye,WIDE,TALL,i*WIDE,0)) return fail("draw");
    }
    return write_ppm(path,grab())?0:fail("cannot write");
}

// One portrait each, as large as on a title screen. The lens of the engine is
// wide, so stand back and enlarge the middle: faces keep their proportions.
static int portraits(const char *path,int n,char **names) {
    enum { COLS=4, WIDE=1280, TALL=1440 };
    const float zoom=2.4f;
    sunlight=.78f;      // short shadows stay inside their cell
    int rows=(n+COLS-1)/COLS;
    if(n<1 || n>PROP_SLOTS-1) return fail("cast takes 1 to 23 models");
    if(!screen(COLS*WIDE,rows*TALL)) return fail("no framebuffer");
    glClearColor(rig_light[20],rig_light[21],rig_light[22],1);
    glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
    for(int i=0;i<n;i++) {
        char name[4096];
        Pack pack={0};
        SDL_strlcpy(name,names[i],sizeof name);
        char *state=strchr(name,':'),*share=state?strchr(state+1,':'):NULL;
        if(state) *state++=0;
        if(share) *share++=0;
        int s=0;
        while(state && s<8 && strcmp(state,states[s])) s++;
        if(s==8) return fail("unknown state");
        if(!pack_open(name,&pack) || !pack.joints || !upload_pack(i+1,&pack)) return fail(name);
        const Rig *rig=&assets[i+1].rig;
        const int pairs[]={0,1,i+1,2};
        const float tall[]={1,1.5f};
        float batch[48];
        light(batch,sunlight,3.2f);
        matrix(batch+16,0,1,0,-.42f,60,1,60);   // square to the camera: a level horizon
        matrix(batch+32,0,1,0,3.14159f+.3f,1.5f,1.5f,1.5f);
        if(px_entities(pairs,4,own,48) || px_heights(tall,2)) return fail("scene");
        px_actors(NULL,0);
        int until=(int)((share?atof(share):0)*rig->takes[s].ticks);
        for(int tick=0;tick<=until;tick++) {
            int row[]={2,s,tick,s==CLIP_MOVE || s==CLIP_DASH?walk_speed(rig,1.5f):0};
            if(px_actors(row,4)) return fail("actors");
        }
        int x=i%COLS*WIDE,y=(rows-1-i/COLS)*TALL,w=(int)(WIDE*zoom),h=(int)(TALL*zoom);
        float eye[5];
        look(eye,0,1.78f,0,3.14159f-.42f,-.13f,zoom*fmaxf(1.72f,2.35f*assets[i+1].radius));
        memcpy(crop,(int[4]){x,y,WIDE,TALL},sizeof crop);
        if(!frame(batch,2,eye,w,h,x-(w-WIDE)/2,y-(h-TALL)/2)) return fail("draw");
    }
    return write_ppm(path,grab())?0:fail("cannot write");
}

// The CPU reference: the same matrices, applied vertex by vertex.
static void skin_cpu(const Pack *p,const float *pose,const float *model,float *out) {
    for(int i=0;i<p->nv/8;i++) {
        const float *v=p->bind+i*8;
        const unsigned char *b=p->binding+i*20;
        unsigned short w[4];
        memcpy(w,b+4,8);
        float m[12]={0};
        for(int k=0;k<4;k++) if(w[k]) {
            float s=w[k]/65535.f;
            const float *j=pose+b[k]*12;
            for(int e=0;e<12;e++) m[e]+=s*j[e];
        }
        float a[3],n[3],x[3],y[3],z[3];
        for(int r=0;r<3;r++) a[r]=m[r*4]*v[0]+m[r*4+1]*v[1]+m[r*4+2]*v[2]+m[r*4+3];
        #define CROSS(o,p,q) o[0]=p[1]*q[2]-p[2]*q[1]; o[1]=p[2]*q[0]-p[0]*q[2]; o[2]=p[0]*q[1]-p[1]*q[0]
        const float *A=m,*B=m+4,*C=m+8;
        CROSS(x,B,C); CROSS(y,C,A); CROSS(z,A,B);
        float sign=A[0]*x[0]+A[1]*x[1]+A[2]*x[2]<0?-1.f:1.f;
        n[0]=sign*(x[0]*v[3]+x[1]*v[4]+x[2]*v[5]);
        n[1]=sign*(y[0]*v[3]+y[1]*v[4]+y[2]*v[5]);
        n[2]=sign*(z[0]*v[3]+z[1]*v[4]+z[2]*v[5]);
        float l=1.f/sqrtf(fmaxf(1e-20f,n[0]*n[0]+n[1]*n[1]+n[2]*n[2]));
        float *o=out+i*8;
        // The reference crowd shares one floor elevation in the draw
        // transform. prop.vert also uses it to shade the base of each model.
        for(int r=0;r<3;r++) o[r]=model[r]*a[0]+model[4+r]*a[1]+model[8+r]*a[2]+(r==1?0.f:model[12+r]);
        for(int r=0;r<3;r++) o[3+r]=(model[r]*n[0]+model[4+r]*n[1]+model[8+r]*n[2])*l;
        o[6]=v[6]; o[7]=v[7];
    }
}

// All copies in one mesh, one upload and one draw: the best case for a CPU.
static bool cpu_mesh(const Pack *p,int copies,float **vertices) {
    PackPart parts[PART_MAX];
    parts_read(p,parts);
    size_t nv=(size_t)p->nv*copies,ni=(size_t)p->ni*copies,at=0;
    float *v=calloc(nv,sizeof(float));
    unsigned *tri=malloc(ni*sizeof(unsigned));
    Asset *a=&assets[2];
    release_asset(a);
    a->radius=1; a->floats=nv; a->part_count=p->parts;
    for(int k=0;k<p->parts;k++) {
        a->parts[k]=assets[1].parts[k];
        a->parts[k].first=at;
        a->parts[k].count=parts[k].count*copies;
        for(int c=0;c<copies;c++) for(int i=0;i<parts[k].count;i++) tri[at++]=p->indices[parts[k].first+i]+(unsigned)(c*(p->nv/8));
    }
    bool ok=geometry_upload(&a->mesh,v,nv,tri,ni);
    free(tri);
    // One still joint carries the vertex colours through the same shader.
    size_t nb=(size_t)p->nb*copies;
    unsigned char *still=malloc(nb);
    for(size_t i=0;i<nb;i+=20) {
        const unsigned char whole[12]={0,0,0,0,255,255};
        memcpy(still+i,whole,12);
        memcpy(still+i+12,p->binding+i%(size_t)p->nb+12,8);
    }
    ok=ok && geometry_skin(&a->mesh,v,nv,still,nb);
    free(still);
    a->rig=(Rig){.joints=1,.samples=2,.frames=calloc(24,sizeof(float))};
    for(int i=0;i<6;i++) a->rig.frames[i*4+i%3]=1;
    for(int i=0;i<RIG_TAKES;i++) a->rig.takes[i]=(Take){0,1,1,TAKE_LOOP,0};
    *vertices=v;
    return ok;
}

static void crowd(int n,float *batch,int *pairs,float *tall) {
    light(batch,.55f,n>16?14.f:n>1?8.f:3.f);
    matrix(batch+16,0,1,0,0,60,1,60);
    pairs[0]=0; pairs[1]=1; tall[0]=1;
    int side=n>16?8:n>1?4:1;
    for(int i=0;i<n;i++) {
        matrix(batch+32+i*16,(i%side-(side-1)*.5f)*1.9f,1,(i/side-(side-1)*.5f)*1.9f,.3f*sinf(i*2.1f),1.5f,1.5f,1.5f);
        pairs[2+i*2]=1; pairs[3+i*2]=2+i; tall[1+i]=1.5f;
    }
}

static int crowd_rows(int n,int tick,int *rows) {
    for(int i=0;i<n;i++) {
        int clip=(i*5)%8;
        const int row[]={2+i,clip,tick%240,clip==1?900+i*20:0};
        memcpy(rows+i*4,row,sizeof row);
    }
    return n*4;
}

static int compare(const Pack *p,int n,bool bench) {
    static float batch[(PROP_LIMIT+1)*16],tall[PROP_LIMIT],pose[RIG_JOINTS*12];
    static int pairs[PROP_LIMIT*2],rows[PROP_LIMIT*4];
    float flat[48],eye[5],*v=NULL;
    crowd(n,batch,pairs,tall);
    memcpy(flat,batch,32*sizeof(float));
    matrix(flat+32,0,batch[32+13],0,0,1,1,1);
    look(eye,0,1.7f,0,-.5f,-.42f,n>16?17.f:n>1?9.f:3.4f);
    if(!cpu_mesh(p,n,&v)) return fail("CPU mesh");
    GLuint query;
    glGenQueries(1,&query);
    unsigned char *shots[2];
    int worst=0; double sum=0;
    for(int way=0;way<2;way++) {
        // The two ways share joint sampling and state, the CPU way then skins.
        px_actors(NULL,0);
        double cpu=0,gpu=0;
        int frames=bench?240:1,skip=bench?40:0,tick=0;
        for(int f=0;f<frames+skip;f++) {
            int steps=bench?2:101;
            glFinish();
            Uint64 t0=SDL_GetTicksNS();
            px_entities(pairs,(size_t)(n+1)*2,own,48);
            px_heights(tall,(size_t)n+1);
            for(int k=0;k<steps;k++,tick++) if(px_actors(rows,(size_t)crowd_rows(n,tick,rows))) return fail("actors");
            glBindFramebuffer(GL_FRAMEBUFFER,fbo);
            glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
            glBeginQuery(GL_TIME_ELAPSED,query);
            if(way==0) { if(!frame(batch,(size_t)n+1,eye,width,height,0,0)) return fail("GPU draw"); }
            else {
                for(int i=0;i<n;i++) {
                    actor_pose(cast_find(&cast,2+i,i),&assets[1].rig,pose);
                    skin_cpu(p,pose,batch+32+i*16,v+(size_t)i*p->nv);
                }
                glBindBuffer(GL_ARRAY_BUFFER,assets[2].mesh.vertices);
                glBufferSubData(GL_ARRAY_BUFFER,0,(GLsizeiptr)((size_t)n*p->nv*sizeof(float)),v);
                const int two[]={0,1,2,200};
                px_entities(two,4,own,48);
                savedCount=0;
                if(!frame(flat,2,eye,width,height,0,0)) return fail("CPU draw");
            }
            glEndQuery(GL_TIME_ELAPSED);
            double spent=(SDL_GetTicksNS()-t0)*1e-6;
            GLuint64 ns=0;
            glGetQueryObjectui64v(query,GL_QUERY_RESULT,&ns);
            if(f>=skip) { cpu+=spent; gpu+=ns*1e-6; }
        }
        if(bench) printf("%3d characters | %s skinning | CPU %.3f ms | GPU %.3f ms\n",n,way?"CPU":"GPU",cpu/frames,gpu/frames);
        else {
            shots[way]=grab();
            if(SDL_getenv("CAST_SHOTS")) {
                char name[4096];
                snprintf(name,sizeof name,"%s/%d-%s.ppm",SDL_getenv("CAST_SHOTS"),n,way?"cpu":"gpu");
                if(!write_ppm(name,shots[way])) return fail("cannot write the frame");
            }
        }
    }
    free(v);
    // The parts of the CPU mesh borrow the maps of the character.
    assets[2].part_count=0;
    release_asset(&assets[2]);
    if(bench) return 0;
    size_t count=(size_t)(width/2)*(height/2)*3;
    // A fogged-out or missing scene can make two broken paths agree.
    int lo=765,hi=0;
    for(size_t i=0;i<count;i+=3) {
        int lightness=shots[0][i]+shots[0][i+1]+shots[0][i+2];
        if(lightness<lo) lo=lightness;
        if(lightness>hi) hi=lightness;
    }
    if(hi-lo<48) return fail("blank comparison frame");
    int far_off=0;
    for(size_t i=0;i<count;i++) { int d=abs(shots[0][i]-shots[1][i]); worst=d>worst?d:worst; sum+=d; far_off+=d>8; }
    printf("%d characters | mean difference %.4f of 255 | largest %d | %d of %zu values differ by more than 8\n",n,sum/count,worst,far_off,count);
    return sum/count<.05 && far_off<(int)(count/5000)?0:fail("GPU and CPU frames differ");
}

// 600 ticks with one draw at the end, or a draw after each: the same frame.
static int steady(void) {
    enum { N=16 };
    float batch[(N+2)*16],tall[N+1],eye[5];
    int pairs[(N+1)*2],rows[N*4];
    unsigned char *shots[2];
    crowd(N,batch,pairs,tall);
    look(eye,0,1.7f,0,-.5f,-.42f,9.f);
    for(int way=0;way<2;way++) {
        px_actors(NULL,0);
        for(int t=0;t<600;t++) {
            if(px_entities(pairs,(N+1)*2,own,48) || px_heights(tall,N+1) || px_actors(rows,(size_t)crowd_rows(N,t,rows))) return fail("actors");
            if(way || t==599) {
                glBindFramebuffer(GL_FRAMEBUFFER,fbo);
                glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
                if(!frame(batch,N+1,eye,width,height,0,0)) return fail("draw");
            }
        }
        shots[way]=grab();
    }
    if(memcmp(shots[0],shots[1],(size_t)(width/2)*(height/2)*3)) return fail("600 ticks drawn once and drawn every tick differ");
    puts("600 ticks | drawn once and drawn every tick | identical frames");
    return 0;
}

// A thing must look the same as a placement and as an extra row: shape, light,
// colour, shadow and rest pose. Then the most rows at once, and none again.
static int extra_rows(const char *path) {
    enum { N=5 };
    const int dye[N+1]={-1,-1,0x3380ff,0x1ff6a00,-1,0x2a0ffc0};
    static float batch[(N+2)*16],many[EXTRA_LIMIT*16];
    static int heads[EXTRA_LIMIT*2];
    int pairs[(N+1)*2]={0,1};
    float eye[5];
    light(batch,.55f,3.2f);
    matrix(batch+16,0,1,0,0,60,1,60);
    for(int i=1;i<=N;i++) {
        pairs[2*i]=i%2; pairs[2*i+1]=i+1;
        matrix(batch+16*(i+1),(float)i*.7f-2.1f,1.f,(i%3)*.5f,3.14159f+i*.4f,1.2f,1.2f,1.2f);
        if(!(i%2)) { // a leaning box in the air
            float c=.8f*.4f,s=.6f*.4f,*m=batch+16*(i+1);
            m[0]=c; m[1]=s; m[2]=0; m[4]=-s; m[5]=c; m[6]=0; m[8]=m[9]=0; m[10]=.4f; m[13]=1.6f;
        }
    }
    size_t shot=(size_t)(width/2)*(height/2)*3;
    unsigned char *seen[4]={0};
    look(eye,0,1.75f,0,3.14159f-.62f,-.17f,4.2f);
    // All as placements, the last three as rows, those three left out.
    for(int pass=0;pass<3;pass++) {
        int kept=pass?N-3:N;
        px_actors(NULL,0);
        if(px_entities(pairs,(size_t)(kept+1)*2,own,48) || px_tints(dye,(size_t)kept+1)) return fail("scene");
        for(int i=0;i<3;i++) { heads[2*i]=pairs[2*(N-2+i)]; heads[2*i+1]=dye[N-2+i]; }
        if(px_extras(heads,pass==1?6:0,batch+16*(N-1),pass==1?48:0)) return fail("extras");
        glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
        if(!frame(batch,(size_t)kept+1,eye,width,height,0,0)) return fail("draw");
        seen[pass]=grab();
        if(pass==1 && path) write_ppm(path,seen[1]);
    }
    int apart=0,gone=0;
    for(size_t i=0;i<shot;i++) { apart+=seen[0][i]!=seen[1][i]; gone+=seen[1][i]!=seen[2][i]; }
    printf("%d of %zu values differ between placements and rows, %d without the rows\n",apart,shot,gone);
    if(apart || gone<10000) return fail("rows do not look like placements");
    for(int i=0;i<EXTRA_LIMIT;i++) {
        heads[2*i]=i%2; heads[2*i+1]=-1;
        matrix(many+16*i,(i%64-32)*.5f,1.f,(float)(i/64)*.5f,0,.3f,.3f,.3f);
    }
    if(px_extras(heads,EXTRA_LIMIT*2,many,EXTRA_LIMIT*16) || !frame(batch,N-2,eye,width,height,0,0)) return fail("a full table");
    many[5]=NAN;
    if(!px_extras(heads,EXTRA_LIMIT*2,many,EXTRA_LIMIT*16) || !px_extras(heads,EXTRA_LIMIT*2+2,many,EXTRA_LIMIT*16+16)) return fail("a bad table was taken");
    if(px_extras(NULL,0,NULL,0)) return fail("no rows");
    glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
    if(!frame(batch,N-2,eye,width,height,0,0)) return fail("draw");
    seen[3]=grab();
    return memcmp(seen[2],seen[3],shot)?fail("rows left something behind"):0;
}

// Replay "tick object clip since speed" rows and write every pose as float32.
static int poses(const Pack *p,const char *script,const char *path) {
    Rig rig={.joints=p->joints,.samples=p->nf/(p->joints*12),.frames=(float*)(uintptr_t)p->frames};
    for(int i=0;i<RIG_TAKES;i++) rig.takes[i]=(Take){p->takes[i*4],p->takes[i*4+1],p->takes[i*4+2],p->takes[i*4+3],p->strides[i]};
    FILE *in=fopen(script,"r"),*out=fopen(path,"wb");
    if(!in || !out) return fail("cannot open the script or output");
    const Rig *rigs[PROP_SLOTS]={&rig};
    static float pose[RIG_JOINTS*12];
    int n,total=0;
    while(fscanf(in,"%d",&n)==1) {
        int rows[PROP_LIMIT*4],slot[PROP_LIMIT]={0};
        float tall[PROP_LIMIT];
        if(n<0 || n>PROP_LIMIT) return fail("bad script");
        for(int i=0;i<n;i++) {
            if(fscanf(in,"%d %d %d %d %f",rows+i*4,rows+i*4+1,rows+i*4+2,rows+i*4+3,tall+i)!=5) return fail("bad script");
        }
        if(!cast_update(&cast,rows,slot,tall,(size_t)n,rigs)) return fail("actors");
        for(int i=0;i<n;i++) { actor_pose(cast_find(&cast,rows[i*4],i),&rig,pose); fwrite(pose,4,(size_t)rig.joints*12,out); total++; }
    }
    fclose(in); fclose(out);
    printf("%d poses of %d joints\n",total,rig.joints);
    return 0;
}

// The shared poses of a crowd and the rows that figures pick, for test_character.mjs.
static int gaits(const Pack *p,const char *path) {
    Rig rig={.joints=p->joints,.samples=p->nf/(p->joints*12),.frames=(float*)(uintptr_t)p->frames};
    for(int i=0;i<RIG_TAKES;i++) rig.takes[i]=(Take){p->takes[i*4],p->takes[i*4+1],p->takes[i*4+2],p->takes[i*4+3],p->strides[i]};
    FILE *out=fopen(path,"wb");
    if(!out) return fail("cannot open the output");
    static float pose[RIG_JOINTS*12];
    for(int i=0;i<SHEET;i++) { sheet_pose(&rig,i,pose); fwrite(pose,4,(size_t)rig.joints*12,out); }
    for(int i=0;i<2000;i++) {
        // Quarters, eighths and the like are exact in both languages.
        const float look[4]={i*.375f,(float)(1+i%3+4*(1+i/3%3))+(i%8)*.125f,(i%16)*.0625f,i*7.5f};
        float code=(float)gait_code(&rig,SHEET,look);
        fwrite(&code,4,1,out);
    }
    // The same with poses and strides from elsewhere.
    rig.crowd=malloc(4*sizeof(float));
    rig.ways[0]=1.25f; rig.ways[1]=2.75f;
    for(int i=0;i<2000;i++) {
        const float look[4]={i*.375f,(float)(1+i%3+4*(1+i/3%3))+(i%8)*.125f,(i%16)*.0625f,i*7.5f};
        float code=(float)gait_code(&rig,SHEET,look);
        fwrite(&code,4,1,out);
    }
    free(rig.crowd);
    fclose(out);
    return 0;
}

int main(int argc,char **argv) {
    Pack pack={0};
    bool many=argc>3 && !strcmp(argv[1],"cast");
    if(!many && (argc<3 || !pack_open(argv[2],&pack))) return fail("usage: cast_view sheet|strip|match|bench|poses MODEL.pxc ...");
    if(!strcmp(argv[1],"poses")) return argc==5 && pack.joints?poses(&pack,argv[3],argv[4]):fail("poses needs an animated model, a script and an output");
    if(!strcmp(argv[1],"gaits")) return argc==4 && pack.joints?gaits(&pack,argv[3]):fail("gaits needs an animated model and an output");
    if(!SDL_Init(SDL_INIT_VIDEO)) return fail(SDL_GetError());
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION,4);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION,1);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK,SDL_GL_CONTEXT_PROFILE_CORE);
    SDL_Window *window=SDL_CreateWindow("cast",64,64,SDL_WINDOW_OPENGL|SDL_WINDOW_HIDDEN);
    if(!window || !SDL_GL_CreateContext(window) || !px_gl_load(true)) return fail(SDL_GetError());
    fprintf(stderr,"%s\n",(const char*)glGetString(GL_RENDERER));
    stage_light=!strcmp(argv[1],"strip") && argc>4 && !strcmp(argv[4],"--stage");
    if(stage_light) memcpy(rig_light,stage_rig,sizeof rig_light);
    if(prop_init(2,build) || !upload_floor() || (!many && !upload_pack(1,&pack))) return fail("cannot upload the model");
    if(many) return portraits(argv[2],argc-3,argv+3);
    if(!strcmp(argv[1],"strip")) return argc>=4 && pack.joints?strip(argv[3],argc-4-stage_light,argv+4+stage_light):fail("strip needs an animated model and output path");
    if(!strcmp(argv[1],"sheet") && argc>=4) {
        dyed=argc>5?(int)strtol(argv[5],NULL,16):-1;
        return sheet(argv[3],argc>4?(float)atof(argv[4])*3.14159265f/180:0);
    }
    if(!pack.joints || !screen(1920,1080)) return fail("needs an animated model");
    glClearColor(rig_light[20],rig_light[21],rig_light[22],1);
    if(!strcmp(argv[1],"extras")) return extra_rows(argc>3?argv[3]:NULL);
    int bad=strcmp(argv[1],"bench")?steady():0;
    for(int n=1;n<=64;n=n==1?16:n*4) bad|=compare(&pack,n,!strcmp(argv[1],"bench"));
    return bad;
}
