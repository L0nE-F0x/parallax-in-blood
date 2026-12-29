// Small pictures of the models for Studio, drawn once per model by the engine
// and kept until that model changes. Included by material.c, which owns the
// meshes and their materials.
enum { PICTURE_W=384, PICTURE_H=288 };
static GLuint picture_program;
static bool picture_tried;

static void picture_bounds(Asset *a,const float *v,size_t nv) {
    for(int k=0;k<3;k++) { a->low[k]=1e9f; a->high[k]=-1e9f; }
    for(size_t i=0;i+7<nv;i+=8) for(int k=0;k<3;k++) {
        a->low[k]=fminf(a->low[k],v[i+(size_t)k]);
        a->high[k]=fmaxf(a->high[k],v[i+(size_t)k]);
    }
}

static bool picture_draw(Asset *a) {
    // Right, up and towards the viewer, for a camera above the front right.
    static const float view[3]={.5f,.38f,.86f};
    float d=sqrtf(view[0]*view[0]+view[1]*view[1]+view[2]*view[2]);
    float z[3]={view[0]/d,view[1]/d,view[2]/d},flat=sqrtf(z[0]*z[0]+z[2]*z[2]);
    float x[3]={z[2]/flat,0,-z[0]/flat};
    float y[3]={z[1]*x[2]-z[2]*x[1],z[2]*x[0]-z[0]*x[2],z[0]*x[1]-z[1]*x[0]};
    float half[3]={0},middle[3];
    for(int k=0;k<3;k++) middle[k]=(a->low[k]+a->high[k])*.5f;
    for(int k=0;k<3;k++) {
        float e=(a->high[k]-a->low[k])*.5f;
        half[0]+=fabsf(x[k])*e; half[1]+=fabsf(y[k])*e; half[2]+=fabsf(z[k])*e;
    }
    float size=fmaxf(half[1],half[0]*PICTURE_H/PICTURE_W)*1.06f;
    if(!(size>0) || !isfinite(size)) return false;
    GLint old,view_was[4];
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&old);
    glGetIntegerv(GL_VIEWPORT,view_was);
    GLuint frame,depth,joints=0;
    glActiveTexture(GL_TEXTURE0);
    glGenTextures(1,&a->picture);
    glBindTexture(GL_TEXTURE_2D,a->picture);
    glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA8,PICTURE_W,PICTURE_H,0,GL_RGBA,GL_UNSIGNED_BYTE,NULL);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glGenTextures(1,&depth);
    glBindTexture(GL_TEXTURE_2D,depth);
    glTexImage2D(GL_TEXTURE_2D,0,GL_DEPTH_COMPONENT24,PICTURE_W,PICTURE_H,0,GL_DEPTH_COMPONENT,GL_UNSIGNED_INT,NULL);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
    glGenFramebuffers(1,&frame);
    glBindFramebuffer(GL_FRAMEBUFFER,frame);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,a->picture,0);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,depth,0);
    bool ok=glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
    if(ok) {
        glViewport(0,0,PICTURE_W,PICTURE_H);
        glDisable(GL_BLEND);
        glEnable(GL_DEPTH_TEST);
        glDepthMask(GL_TRUE);
        glClearColor(0,0,0,0);
        glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);
        glUseProgram(picture_program);
        const float basis[9]={x[0],x[1],x[2],y[0],y[1],y[2],z[0],z[1],z[2]};
        glUniformMatrix3fv(glGetUniformLocation(picture_program,"basis"),1,GL_FALSE,basis);
        glUniform3fv(glGetUniformLocation(picture_program,"middle"),1,middle);
        glUniform3f(glGetUniformLocation(picture_program,"fit"),PICTURE_H/(size*PICTURE_W),1/size,.4f/fmaxf(half[2],.001f));
        glUniform1i(glGetUniformLocation(picture_program,"albedo"),0);
        glUniform1i(glGetUniformLocation(picture_program,"emissive"),1);
        glUniform1i(glGetUniformLocation(picture_program,"joints"),2);
        glUniform1i(glGetUniformLocation(picture_program,"rig"),a->rig.frames?1:0);
        if(a->rig.frames) {
            // The first moment of the idle clip.
            glActiveTexture(GL_TEXTURE2);
            glGenTextures(1,&joints);
            glBindTexture(GL_TEXTURE_2D,joints);
            glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA32F,a->rig.joints*3,1,0,GL_RGBA,GL_FLOAT,
                         a->rig.frames+(size_t)a->rig.takes[CLIP_IDLE].first*(size_t)a->rig.joints*12);
            glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
        }
        const float one[16]={1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1};
        GLint base=glGetUniformLocation(picture_program,"base"),glow=glGetUniformLocation(picture_program,"emission");
        if(geometry_place(&a->mesh,one,1)) for(int k=0;k<a->part_count;k++) {
            const Part *part=&a->parts[k];
            glUniform4fv(base,1,part->factors);
            glUniform3fv(glow,1,part->factors+8);
            glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D,part->maps[0]);
            glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D,part->maps[3]);
            geometry_range(&a->mesh,part->first,part->count,1);
        }
        glDisable(GL_DEPTH_TEST);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D,a->picture);
        glGenerateMipmap(GL_TEXTURE_2D);
    }
    glBindFramebuffer(GL_FRAMEBUFFER,(GLuint)old);
    glViewport(view_was[0],view_was[1],view_was[2],view_was[3]);
    glDeleteFramebuffers(1,&frame);
    glDeleteTextures(1,&depth);
    if(joints) glDeleteTextures(1,&joints);
    glBindTexture(GL_TEXTURE_2D,0);
    return ok && glGetError()==GL_NO_ERROR;
}

// Call outside of ui_begin and ui_end. A few per frame, so that opening a
// project with many models never stalls.
void prop_pictures(void) {
    int left=6;
    for(int i=0;i<PROP_SLOTS && left;i++) {
        Asset *a=&assets[i];
        if(!a->mesh.count || a->picture || a->pictured) continue;
        if(!picture_tried) { picture_tried=true; picture_program=build_program?build_program("picture.vert","picture.frag"):0; }
        if(!picture_program) return;
        a->pictured=true; // one try: a model that fails keeps its plain icon
        if(!picture_draw(a)) { glDeleteTextures(1,&a->picture); a->picture=0; }
        left--;
    }
}
unsigned prop_picture(int slot) { return (unsigned)slot<PROP_SLOTS?assets[slot].picture:0; }
