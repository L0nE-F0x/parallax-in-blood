// Owned by desktop.c's GL context. Two bounded half-float targets store
// resolved linear RGB plus forward distance in metres, never the HUD.
#include "motion.h"
typedef struct {
    GLuint fbo, images[2], program, transforms;
    PxMotion *motion;
    GLint trackObjects;
    PFNGLVIEWPORTINDEXEDFPROC viewport;
    GLint basis,eye,prior_basis,prior_eye,jitter,steps,sun,mist,biome,trees,tree_basis,tree_origin;
    int phase,age,last_sun,last_cover,last_world;
    bool enabled,active;
    float dx,dy,last_pose[5],last_time;
} Temporal;
static Temporal temporal;

static void history_release(void) {
    free(temporal.motion);
    if(temporal.transforms) glDeleteTextures(1,&temporal.transforms);
    if(temporal.images[0]) glDeleteTextures(2,temporal.images);
    if(temporal.fbo) glDeleteFramebuffers(1,&temporal.fbo);
    if(temporal.program) { storm_forget(temporal.program); prop_forget_receiver(temporal.program); glDeleteProgram(temporal.program); }
    temporal=(Temporal){0};
}

static void history_init(int width,int height) {
    if(!app.cinematic || app.quality!=2 || (!app.antialias && !app.mist)) return;
    Temporal *t=&temporal;
    GLint bits=0;
    glGetIntegerv(GL_VIEWPORT_SUBPIXEL_BITS,&bits);
    if(bits>=4 && app.antialias)
        t->viewport=(PFNGLVIEWPORTINDEXEDFPROC)SDL_GL_GetProcAddress("glViewportIndexedf");
    if(!t->viewport && !app.mist) return;
    // Compilation and allocation are optional. Leave the complete original
    // FBO available for 4.1 implementations with limited resources.
    t->program=program("screen.vert","history.frag");
    if(!t->program) goto unavailable;
    glGenFramebuffers(1,&t->fbo);
    if(!t->fbo) goto unavailable;
    glBindFramebuffer(GL_FRAMEBUFFER,t->fbo);
    for(int i=0;i<2;i++) {
        t->images[i]=texture(width,height,true,false);
        glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,t->images[i],0);
        if(!t->images[i] || glCheckFramebufferStatus(GL_FRAMEBUFFER)!=GL_FRAMEBUFFER_COMPLETE ||
           glGetError()!=GL_NO_ERROR) goto unavailable;
    }
    #define PX_HISTORY_LOC(field) t->field=glGetUniformLocation(t->program,#field)
    PX_HISTORY_LOC(basis); PX_HISTORY_LOC(eye); PX_HISTORY_LOC(prior_basis);
    PX_HISTORY_LOC(prior_eye); PX_HISTORY_LOC(jitter); PX_HISTORY_LOC(steps);
    PX_HISTORY_LOC(sun); PX_HISTORY_LOC(mist); PX_HISTORY_LOC(biome);
    PX_HISTORY_LOC(trees); PX_HISTORY_LOC(tree_basis); PX_HISTORY_LOC(tree_origin);
    PX_HISTORY_LOC(trackObjects);
    #undef PX_HISTORY_LOC
    // The RGB image already has a half-float alpha channel. Use the exact
    // integer range above 1 for instance IDs, leaving water tilt untouched.
    const char *toggle=getenv("PARALLAX_MOTION");
    if(t->viewport && (!toggle || strcmp(toggle,"0"))) {
        t->motion=calloc(1,sizeof(*t->motion));
        if(t->motion) {
            glGenTextures(1,&t->transforms);
            if(t->transforms) {
                glBindTexture(GL_TEXTURE_2D,t->transforms);
                glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
                glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
                glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA32F,3,PX_MOTION_MAX,0,GL_RGBA,GL_FLOAT,NULL);
            }
        }
        if(!t->transforms || glGetError()!=GL_NO_ERROR) {
            if(t->transforms) glDeleteTextures(1,&t->transforms);
            free(t->motion); t->motion=NULL; t->transforms=0;
            for(int i=0;i<8 && glGetError()!=GL_NO_ERROR;i++) {}
            fprintf(stderr,"Motion unavailable, keeping camera reprojection\n");
        }
    }
    if(t->motion) fprintf(stderr,"Motion | per-instance | %zu bytes GPU table\n",sizeof(t->motion->rows));
    t->enabled=true;
    fprintf(stderr,"High | temporal %s | mist %d | history %zu bytes\n",t->viewport?"8-phase":"off",app.mist,(size_t)width*height*16);
    glBindFramebuffer(GL_FRAMEBUFFER,0);
    return;
unavailable:
    fprintf(stderr,"History unavailable, keeping spatial filter\n");
    glBindFramebuffer(GL_FRAMEBUFFER,0);
    history_release();
    // Consume errors only from this optional allocation attempt.
    for(int i=0;i<8 && glGetError()!=GL_NO_ERROR;i++) {}
}

void px_scene_viewport(int w,int h) {
    if(temporal.active && temporal.viewport) temporal.viewport(0,temporal.dx,temporal.dy,(float)w,(float)h);
    else glViewport(0,0,w,h);
}

void px_cut(void) { temporal.age=temporal.phase=0; }

static void history_begin(bool available,const float *pose,float time) {
    Temporal *t=&temporal;
    t->active=t->enabled && available;
    if(!t->active) { px_cut(); return; }
    float x=pose[0]-t->last_pose[0],y=pose[1]-t->last_pose[1],z=pose[2]-t->last_pose[2];
    if(x*x+y*y+z*z>144.f || fabsf(pose[3]-t->last_pose[3])>.32f ||
       fabsf(pose[4]-t->last_pose[4])>.32f || time<t->last_time || time-t->last_time>.125f ||
       app.sunlight!=t->last_sun || app.clouds!=t->last_cover || app.chart[3]!=t->last_world) px_cut();
    // Zero-mean eight queens sequence in units of one sixteenth pixel.
    static const int sample[8][2]={{-7,-1},{-5,5},{-3,-3},{-1,7},{1,-7},{3,1},{5,-5},{7,3}};
    t->dx=t->viewport?sample[t->phase][0]/16.f:0;
    t->dy=t->viewport?sample[t->phase][1]/16.f:0;
}

static void history_basis(GLint location,const float *pose) {
    float s=sinf(pose[3]),c=cosf(pose[3]),p=sinf(pose[4]),q=cosf(pose[4]);
    float basis[]={c,0,s,-p*s,q,p*c,s*q,p,-c*q};
    glUniformMatrix3fv(location,1,GL_FALSE,basis);
}

// Called only after prop_draw has validated the packed draw counts.
static GLuint history_draw(const float *pose,float time,const float *motion,size_t n,const int *groups) {
    Temporal *t=&temporal;
    if(!t->active) return 0;
    GLuint target=t->images[t->phase&1];
    glBindFramebuffer(GL_FRAMEBUFFER,t->fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,target,0);
    glViewport(0,0,app.rw,app.rh);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    glUseProgram(t->program);
    prop_receiver(t->program);
    land_bind_atlas();
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D,app.hdr);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D,app.depth);
    glActiveTexture(GL_TEXTURE4);
    glBindTexture(GL_TEXTURE_2D,t->images[1-(t->phase&1)]);
    if(t->motion) {
        bool valid=motion_update(t->motion,motion,n,groups,t->age>0);
        if(!valid) t->age=0; // Preserve ping-pong target parity.
        glActiveTexture(GL_TEXTURE13);
        glBindTexture(GL_TEXTURE_2D,t->transforms);
        if(valid && n && t->age>0)
            glTexSubImage2D(GL_TEXTURE_2D,0,0,0,3,(GLsizei)(n/16),GL_RGBA,GL_FLOAT,t->motion->rows);
        glActiveTexture(GL_TEXTURE4);
    }
    glUniform1i(t->trackObjects,t->motion!=NULL);
    glUniform3fv(t->eye,1,pose);
    glUniform3fv(t->prior_eye,1,t->last_pose);
    history_basis(t->basis,pose);
    history_basis(t->prior_basis,t->last_pose);
    glUniform2f(t->jitter,t->dx,t->dy);
    glUniform1i(t->steps,t->viewport?t->age:0);
    glUniform1f(t->mist,.01f*app.mist);
    glUniform1i(t->biome,app.chart[3]);
    float elevation=app.sunlight*.1f;
    glUniform3f(t->sun,.247f,.025f+.30f*elevation+1.40f*elevation*elevation*elevation,-1.f);
    float basis[9],origin[3];
    int trees=land_tree_shadows(basis,origin);
    glUniform1i(t->trees,trees);
    if(trees) {
        glUniformMatrix3fv(t->tree_basis,1,GL_FALSE,basis);
        glUniform3fv(t->tree_origin,1,origin);
    }
    triangle(t->program);
    t->phase=(t->phase+1)&7;
    if(t->age<7) t->age++;
    t->last_time=time;
    t->last_sun=app.sunlight; t->last_cover=app.clouds; t->last_world=app.chart[3];
    memcpy(t->last_pose,pose,sizeof(t->last_pose));
    return target;
}
