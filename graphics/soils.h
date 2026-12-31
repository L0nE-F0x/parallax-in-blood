// Pictures of the creator on the ground, see play/soils.blood and the part soil
// of shaders/look.glsl. Each is the material of a model that is already here,
// copied into a layer of three arrays: colour, relief and matter. Included by
// material.c, which has the models. host/soils.blood is the same in Blood.
enum { SOILS=4, SOIL_ROW=8, SOIL_UNIT=22 };   // and the two units after it
static struct { bool on; float rows[SOILS*SOIL_ROW],table[32]; size_t n; unsigned changes; GLuint maps[3]; } soil;

bool look_soils(void) { return soil.on; }
void prop_soils_start(void) { soil.on=true; }

static void soil_light(GLuint id,GLint rows) {
    static const char *const names[]={"soilColour","soilRelief","soilMatter"};
    glUniform4fv(rows,8,soil.table);
    for(int i=0;i<3;i++) {
        GLint at=glGetUniformLocation(id,names[i]);
        if(at>=0) glUniform1i(at,SOIL_UNIT+i);
        glActiveTexture(GL_TEXTURE0+SOIL_UNIT+i);
        glBindTexture(GL_TEXTURE_2D_ARRAY,soil.maps[i]);
    }
    glActiveTexture(GL_TEXTURE0);
}

static void soil_size(GLuint id,int *w,int *h) {
    glBindTexture(GL_TEXTURE_2D,id);
    glGetTexLevelParameteriv(GL_TEXTURE_2D,0,GL_TEXTURE_WIDTH,w);
    glGetTexLevelParameteriv(GL_TEXTURE_2D,0,GL_TEXTURE_HEIGHT,h);
}

// These pictures as the layers of one array, or 0 where none is more than a pixel.
static GLuint soil_stack(const GLuint *ids,int n,int most,GLenum inside) {
    int side=1,levels=0,w=0,h=0;
    for(int i=0;i<n;i++) if(ids[i]) {
        soil_size(ids[i],&w,&h);
        while(side<most && (side<w || side<h)) side*=2;
    }
    if(side==1) return 0;
    GLuint out,frames[2];
    glGenTextures(1,&out);
    glBindTexture(GL_TEXTURE_2D_ARRAY,out);
    for(;side>>levels;levels++) glTexImage3D(GL_TEXTURE_2D_ARRAY,levels,(GLint)inside,side>>levels,side>>levels,n,0,GL_RGBA,GL_UNSIGNED_BYTE,NULL);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_MAX_LEVEL,levels-1);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_WRAP_S,GL_REPEAT);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_WRAP_T,GL_REPEAT);
    if(filtering>1.f) glTexParameterf(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_MAX_ANISOTROPY,filtering);
    glGenFramebuffers(2,frames);
    glBindFramebuffer(GL_READ_FRAMEBUFFER,frames[0]);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER,frames[1]);
    glDisable(GL_SCISSOR_TEST);
    for(int i=0;i<n;i++) if(ids[i]) {
        soil_size(ids[i],&w,&h);
        // From the level that is just larger, so that nothing flickers.
        int level=0;
        while((w<h?w:h)>>(level+1)>=side) level++;
        glFramebufferTexture2D(GL_READ_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,ids[i],level);
        glFramebufferTextureLayer(GL_DRAW_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,out,0,i);
        glBlitFramebuffer(0,0,w>>level>1?w>>level:1,h>>level>1?h>>level:1,0,0,side,side,GL_COLOR_BUFFER_BIT,GL_LINEAR);
    }
    glBindFramebuffer(GL_FRAMEBUFFER,0);
    glDeleteFramebuffers(2,frames);
    glGenerateMipmap(GL_TEXTURE_2D_ARRAY);
    return out;
}

// Rows of play.soil_rows. A slot without a model is left out.
int prop_soils(const float *v,size_t n,int quality) {
    if(n%SOIL_ROW || n>SOILS*SOIL_ROW || (n && !v)) return -1;
    for(size_t i=0;i<n;i++) if(!isfinite(v[i])) return -1;
    for(size_t i=0;i<n;i+=SOIL_ROW) if(!(v[i]>=0.f && v[i]<4.f && v[i+1]>=0.f && v[i+1]<PROP_SLOTS)) return -1;
    if(n==soil.n && !memcmp(v?v:soil.rows,soil.rows,n*sizeof *v) && (!n || soil.changes==asset_changes)) return 0;
    glDeleteTextures(3,soil.maps);
    memset(soil.maps,0,sizeof soil.maps);
    memset(soil.table,0,sizeof soil.table);
    if(n) memcpy(soil.rows,v,n*sizeof *v);
    soil.n=n; soil.changes=asset_changes;
    GLuint maps[3][SOILS]={0};
    int count=(int)(n/SOIL_ROW);
    for(int i=0;i<count;i++) {
        const float *r=soil.rows+i*SOIL_ROW;
        const Asset *a=&assets[(int)r[1]];
        if(!a->mesh.count) continue;
        const Part *part=&a->parts[0];
        int w=0,h=0;
        soil_size(part->maps[0],&w,&h);
        if(w<=1) continue;    // no picture, only a colour
        soil_size(part->maps[1],&w,&h);
        bool relief=quality>0 && w>1;
        soil_size(part->maps[2],&w,&h);
        bool matter=quality>0 && w>1;
        maps[0][i]=part->maps[0];
        if(relief) maps[1][i]=part->maps[1];
        if(matter) maps[2][i]=part->maps[2];
        float *t=soil.table+(int)r[0]*8;
        t[0]=r[2]; t[1]=r[3]; t[2]=relief; t[3]=(float)matter+(r[7]>0.f?2.f:0.f);
        for(int k=0;k<3;k++) t[4+k]=r[4+k]*part->factors[k];
        t[7]=(float)i;
    }
    int most=quality==0?512:quality==1?1024:2048;
    for(int k=0;k<3;k++) soil.maps[k]=soil_stack(maps[k],count,k && most>1024?1024:most,k?GL_RGBA8:GL_SRGB8_ALPHA8);
    glActiveTexture(GL_TEXTURE0);
    return glGetError()==GL_NO_ERROR?0:-1;
}
