// The half-width pass of a cinematic game, see shaders/near.frag. Included by
// desktop.c. Low quality and the classic look never allocate it.
static struct { GLuint program,frame,image[2]; GLint basis,eye,aspect,lens,look; int w,h; bool failed; } near_pass;

static void near_release(void) {
    if(near_pass.image[0]) glDeleteTextures(2,near_pass.image);
    if(near_pass.frame) glDeleteFramebuffers(1,&near_pass.frame);
    near_pass.image[0]=near_pass.image[1]=near_pass.frame=0;
}
static void near_close(void) {
    near_release();
    if(near_pass.program) { prop_forget_receiver(near_pass.program); glDeleteProgram(near_pass.program); }
    memset(&near_pass,0,sizeof near_pass);
}
// Compiled while the world loads, or the first picture would wait for it.
static bool near_load(void) {
    if(near_pass.failed) return false;
    if(!near_pass.program) {
        near_pass.program=program("screen.vert","near.frag");
        if(!near_pass.program) { near_pass.failed=true; fprintf(stderr,"Cinematic light unavailable, drawing without it\n"); return false; }
        near_pass.basis=glGetUniformLocation(near_pass.program,"basis");
        near_pass.eye=glGetUniformLocation(near_pass.program,"eye");
        near_pass.aspect=glGetUniformLocation(near_pass.program,"aspect");
        near_pass.lens=glGetUniformLocation(near_pass.program,"lens");
        near_pass.look=glGetUniformLocation(near_pass.program,"look");
    }
    return true;
}
static bool near_open(void) {
    if(!near_load()) return false;
    if(near_pass.frame) return true;
    near_pass.w=(app.rw+1)/2; near_pass.h=(app.rh+1)/2;
    glActiveTexture(GL_TEXTURE0);
    near_pass.image[0]=texture(near_pass.w,near_pass.h,true,false);
    near_pass.image[1]=texture(near_pass.w,near_pass.h,true,true);
    glGenFramebuffers(1,&near_pass.frame);
    glBindFramebuffer(GL_FRAMEBUFFER,near_pass.frame);
    for(int i=0;i<2;i++) glFramebufferTexture2D(GL_FRAMEBUFFER,(GLenum)(GL_COLOR_ATTACHMENT0+i),GL_TEXTURE_2D,near_pass.image[i],0);
    const GLenum both[]={GL_COLOR_ATTACHMENT0,GL_COLOR_ATTACHMENT1};
    glDrawBuffers(2,both);
    if(glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE) return true;
    near_release();
    near_pass.failed=true;
    fprintf(stderr,"Cinematic light unavailable, drawing without it\n");
    return false;
}
static void near_bind(void) {
    for(int i=0;i<2;i++) {
        glActiveTexture((GLenum)(GL_TEXTURE9+i));
        glBindTexture(GL_TEXTURE_2D,near_pass.image[i]);
    }
    glActiveTexture(GL_TEXTURE0);
}
static bool near_draw(const float *pose) {
    if(!(play.on || play.dressed) || app.quality==0 || !(play.stage[43]>0.f) || !near_open()) return false;
    float s=sinf(pose[3]),c=cosf(pose[3]),p=sinf(pose[4]),q=cosf(pose[4]);
    const float basis[]={c,0,s,-p*s,q,p*c,s*q,p,-c*q};
    glBindFramebuffer(GL_FRAMEBUFFER,near_pass.frame);
    glViewport(0,0,near_pass.w,near_pass.h);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    glUseProgram(near_pass.program);
    prop_receiver(near_pass.program);
    glUniformMatrix3fv(near_pass.basis,1,GL_FALSE,basis);
    glUniform3fv(near_pass.eye,1,pose);
    glUniform1f(near_pass.aspect,(float)app.rw/(float)app.rh);
    glUniform1f(near_pass.lens,play_lens());
    glUniform4fv(near_pass.look,PLAY_LENS/4,play.stage);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D,app.hdr);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D,app.depth);
    glActiveTexture(GL_TEXTURE0);
    triangle(near_pass.program);
    glBindTexture(GL_TEXTURE_2D,near_pass.image[1]);
    glGenerateMipmap(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D,app.hdr);
    return true;
}
