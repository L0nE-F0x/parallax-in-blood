// Owned by desktop.c, with the same lifetime as the current GL context.
// Programs without weather uniforms never join this list. Only the temporal
// program changes at resize. The other five live until context teardown.
typedef struct {
    GLuint id;
    GLint strength, seconds, pulse, windows, volume, street;
} StormProgram;
typedef struct {
    StormProgram program[8];
    unsigned count;
    GLuint noise;
    bool attempted, active;
    float street[4];
} StormContext;
static StormContext storm_context;

// Optional world-space path [x0,z0,x1,z1], in local island metres.
// The caller owns the original array, including during shutdown.
static void storm_street(const float *ends) {
    float *p=storm_context.street;
    if(ends && isfinite(ends[0]) && isfinite(ends[1]) && isfinite(ends[2]) && isfinite(ends[3]))
        memcpy(p,ends,4*sizeof(float));
    else memset(p,0,4*sizeof(float));
}
static void storm_forget(GLuint id) {
    StormContext *s=&storm_context;
    for(unsigned i=0;i<s->count;i++) if(s->program[i].id==id) {
        s->program[i]=s->program[--s->count];
        return;
    }
}
static void storm_reset(void) {
    if(storm_context.noise) glDeleteTextures(1,&storm_context.noise);
    storm_context=(StormContext){0};
}
// Called just after linking, while 'id' is current.
static void storm_link(GLuint id) {
    StormContext *s=&storm_context;
    GLint strength=glGetUniformLocation(id,"storm");
    if(strength<0) return;
    GLint tile=glGetUniformLocation(id,"stormNoise");
    if(tile>=0) glUniform1i(tile,12);
    glUniform1i(glGetUniformLocation(id,"stormQuality"),app.quality);
    storm_forget(id);
    if(s->count>=sizeof(s->program)/sizeof(s->program[0])) {
        fprintf(stderr,"Storm uniform capacity reached. Keeping this program clear.\n");
        return;
    }
    s->program[s->count++]=(StormProgram){id,strength,glGetUniformLocation(id,"stormTime"),
        glGetUniformLocation(id,"stormPulse"),glGetUniformLocation(id,"village"),
        glGetUniformLocation(id,"hasStormNoise"),glGetUniformLocation(id,"street")};
}

// One repeating 64^3 R8 lattice, trilinearly interpolated at several scales
// in the High and Balanced cloud marcher. Low uses projected cloud layers.
static void storm_noise(void) {
    StormContext *s=&storm_context;
    s->attempted=true;
    unsigned char *bytes=malloc(64*64*64);
    if(bytes) {
        Uint32 x=0x53d38d82u;
        for(int i=0;i<64*64*64;i++) {
            x=x*1664525u+1013904223u;
            bytes[i]=(unsigned char)(x>>24);
        }
        glActiveTexture(GL_TEXTURE12);
        glGenTextures(1,&s->noise);
        if(s->noise) {
            glBindTexture(GL_TEXTURE_3D,s->noise);
            glTexParameteri(GL_TEXTURE_3D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
            glTexParameteri(GL_TEXTURE_3D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
            glTexImage3D(GL_TEXTURE_3D,0,GL_R8,64,64,64,0,GL_RED,GL_UNSIGNED_BYTE,bytes);
        }
        glActiveTexture(GL_TEXTURE0);
        free(bytes);
        if(glGetError()!=GL_NO_ERROR) {
            if(s->noise) glDeleteTextures(1,&s->noise);
            s->noise=0;
        }
    }
    if(!s->noise) fprintf(stderr,"Storm volume unavailable, keeping projected cloud layers\n");
}

// A single slow burst through the cloud deck, not a full-screen exposure
// change. Use simulation seconds so captures and paused sessions stay still.
static float storm_flash(float seconds) {
    float phase=(fmodf(seconds,12.f)-2.f)/.26f;
    return expf(-phase*phase);
}
static void storm_upload(float strength,float seconds,int safe,int village) {
    StormContext *s=&storm_context;
    strength=isfinite(strength)?fminf(1.f,fmaxf(0.f,strength)):0.f;
    seconds=isfinite(seconds)?fmaxf(0.f,seconds):0.f;
    bool active=strength>0.f || village;
    if(!active && !s->active) return;
    s->active=active;
    if(strength>0.f && app.quality>0 && !s->attempted) storm_noise();
    float pulse=safe?0.f:storm_flash(seconds);
    for(unsigned i=0;i<s->count;i++) {
        const StormProgram *p=&s->program[i];
        glUseProgram(p->id);
        glUniform1f(p->strength,strength);
        glUniform1f(p->seconds,seconds);
        glUniform1f(p->pulse,pulse);
        glUniform1i(p->windows,village!=0);
        glUniform1i(p->volume,s->noise!=0);
        glUniform4fv(p->street,1,s->street);
    }
    glUseProgram(0);
}
