// Native image decoders own temporary pixels only. Blood validates GLB structure
// and supplies the instance matrices in metres, in the same space as the island.
#include "material.h"
#include "mesh.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
// Only decode bounded in-memory PNG/JPEG material payloads.
// Preserve invariant diagnostics without embedding a builder's absolute
// source directory in every exported player through assert's __FILE__.
#define STBI_ASSERT(test) do { if(!(test)) { \
    fprintf(stderr,"stb_image.h:%d: assertion failed: %s\n",__LINE__,#test); abort(); \
} } while(0)
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#define STBI_ONLY_JPEG
#define STBI_NO_STDIO
#define STBI_NO_HDR
#define STBI_NO_LINEAR
#define STBI_MAX_DIMENSIONS 8192
#include "stb_image.h"
#undef STBI_ASSERT

typedef struct { Geometry mesh; GLuint maps[4]; size_t texture_bytes; float radius,factors[11]; } Asset;
static Asset assets[PROP_SLOTS];
static Asset pending[PROP_SLOTS];
static bool staging, complete_set;
static Geometry cube;
static float filtering=1.f;
// Project data is bounded and copied before the next draw. The legacy mask
// is read only for the reference workloads, where it has at most 16 bits.
static unsigned char slots[PROP_LIMIT], requested[PROP_LIMIT];
static int ids[PROP_LIMIT];
static int entity_count=-1;
static int overrides[PROP_SLOTS*2];
int px_entities(const int *pairs,size_t n,const int *values,size_t count) {
    if(n%2 || n>PROP_LIMIT*2 || count!=PROP_SLOTS*2 || (!pairs && n) || !values) return -1;
    for(size_t i=0;i<n;i+=2) {
        if((unsigned)pairs[i]>=PROP_SLOTS || !assets[pairs[i]].mesh.count || pairs[i+1]<0) return -1;
    }
    for(size_t i=0;i<count;i++) if(values[i]<-1 || values[i]>10) return -1;
    for(size_t i=0;i<n;i+=2) { requested[i/2]=(unsigned char)pairs[i]; ids[i/2]=pairs[i+1]; }
    entity_count=(int)(n/2);
    memcpy(overrides,values,sizeof(overrides));
    return 0;
}
int prop_slot_at(size_t i) { return i<PROP_LIMIT ? requested[i] : -1; }
int prop_id_at(size_t i) { return i<PROP_LIMIT ? ids[i] : -1; }
int prop_override(int slot,int index) {
    return (unsigned)slot<PROP_SLOTS && (unsigned)index<2 ? overrides[2*slot+index] : -1;
}
static int resolution;
static GLuint material,shadow,target,depth;
static float saved[(PROP_LIMIT+1)*16], footprints[PROP_LIMIT*4];
static size_t savedCount;
// Slot 5 of the Forge village kit contains a lamp. Only shaders with
// village mode enabled use this cache. Lamps are capped in scene order.
enum { LAMP_MAX=8, LAMP_SLOT=5 };
static float lampCenters[LAMP_MAX*3];
static GLsizei lampCount;
static bool wasMoving;

static struct {
    GLint mat_basis, mat_eye, mat_aspect, mat_seconds, mat_sun, mat_kind, mat_selected, mat_tag;
    GLint overrides, mat_baseFactor, mat_surfaceFactor, mat_emission;
    GLint mat_biome, mat_connected, mat_worldEyeX, mat_cover;
    GLint sh_lightSpace, sh_textured, sh_alphaFactor;
} prop_loc;
static int atmo_biome, atmo_connected;
static float atmo_worldEyeX, atmo_cover = 0.8f;

typedef struct {
    GLuint prog;
    GLint bulbCount, bulbs, sweep, lightSpace, propCount, footprints, lampCount, lampCenters;
} ReceiverCache;
static ReceiverCache recv_cache[8];
static int recv_count;

static ReceiverCache *find_receiver(GLuint id) {
    for (int i = 0; i < recv_count; i++) {
        if (recv_cache[i].prog == id) return &recv_cache[i];
    }
    if (recv_count < 8) {
        ReceiverCache *r = &recv_cache[recv_count++];
        r->prog = id;
        r->bulbCount = glGetUniformLocation(id, "bulbCount");
        r->bulbs = glGetUniformLocation(id, "bulbs");
        r->sweep = glGetUniformLocation(id, "sweep");
        r->lightSpace = glGetUniformLocation(id, "lightSpace");
        r->lampCount = glGetUniformLocation(id, "lampCount");
        r->lampCenters = glGetUniformLocation(id, "lampCenters");
        r->propCount = glGetUniformLocation(id, "propCount");
        r->footprints = glGetUniformLocation(id, "footprints");
        return r;
    }
    return NULL;
}

void prop_forget_receiver(GLuint id) {
    for(int i=0;i<recv_count;i++) if(recv_cache[i].prog==id) {
        recv_cache[i]=recv_cache[--recv_count];
        break;
    }
}

void prop_close(void) {
    memset(assets, 0, sizeof(assets));
    memset(pending, 0, sizeof(pending));
    staging=complete_set=false;
    memset(&cube, 0, sizeof(cube));
    memset(recv_cache, 0, sizeof(recv_cache));
    recv_count = 0;
    material = shadow = target = depth = 0;
    savedCount = 0;
    lampCount = 0;
    entity_count=-1;
    memset(slots,0,sizeof(slots));
    memset(requested,0,sizeof(requested));
    memset(ids,0,sizeof(ids));
    for(int i=0;i<PROP_SLOTS*2;i++) overrides[i]=-1;
    wasMoving = false;
    filtering = 1.f;
}

int prop_init(int quality, GLuint (*build)(const char *,const char *)) {
    for(int i=0;i<PROP_SLOTS*2;i++) overrides[i]=-1;
    resolution=quality==0?1024:quality==1?1536:3072;
    GLint n=0;
    glGetIntegerv(GL_NUM_EXTENSIONS,&n);
    for(GLint i=0;i<n;i++) {
        const char *ext=(const char *)glGetStringi(GL_EXTENSIONS,i);
        if(!strcmp(ext,"GL_EXT_texture_filter_anisotropic") || !strcmp(ext,"GL_ARB_texture_filter_anisotropic")){
            float max_filter=1;
            glGetFloatv(GL_MAX_TEXTURE_MAX_ANISOTROPY,&max_filter);
            filtering=fminf(max_filter,quality==0?1.f:quality==1?4.f:16.f);
            break;
        }
    }
    fprintf(stderr,"Shadow %d | Anisotropic %.0fx\n",resolution,filtering);
    material=build("prop.vert","prop.frag");
    shadow=build("shadow.vert","shadow.frag");
    if (!material || !shadow) return -1;
    prop_loc.mat_basis = glGetUniformLocation(material, "basis");
    prop_loc.mat_eye = glGetUniformLocation(material, "eye");
    prop_loc.mat_aspect = glGetUniformLocation(material, "aspect");
    prop_loc.mat_seconds = glGetUniformLocation(material, "seconds");
    prop_loc.mat_sun = glGetUniformLocation(material, "sun");
    prop_loc.mat_tag = glGetUniformLocation(material, "motionBase");
    prop_loc.mat_kind = glGetUniformLocation(material, "kind");
    prop_loc.mat_selected = glGetUniformLocation(material, "selected");
    prop_loc.overrides = glGetUniformLocation(material,"materialOverride");
    prop_loc.mat_baseFactor = glGetUniformLocation(material, "baseFactor");
    prop_loc.mat_surfaceFactor = glGetUniformLocation(material, "surfaceFactor");
    prop_loc.mat_emission = glGetUniformLocation(material, "emission");
    prop_loc.mat_biome = glGetUniformLocation(material, "biome");
    prop_loc.mat_connected = glGetUniformLocation(material, "connected");
    prop_loc.mat_worldEyeX = glGetUniformLocation(material, "worldEyeX");
    prop_loc.mat_cover = glGetUniformLocation(material, "cover");
    prop_loc.sh_lightSpace = glGetUniformLocation(shadow, "lightSpace");
    prop_loc.sh_textured = glGetUniformLocation(shadow, "textured");
    prop_loc.sh_alphaFactor = glGetUniformLocation(shadow, "alphaFactor");

    glGenTextures(1,&depth);
    glBindTexture(GL_TEXTURE_2D,depth);
    px_tex_storage_2d(GL_TEXTURE_2D,1,GL_DEPTH_COMPONENT24,resolution,resolution);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_MODE,GL_COMPARE_REF_TO_TEXTURE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_FUNC,GL_LEQUAL);
    glGenFramebuffers(1,&target);
    glBindFramebuffer(GL_FRAMEBUFFER,target);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,depth,0);
    glDrawBuffer(GL_NONE);
    glReadBuffer(GL_NONE);
    bool ok=glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
    glBindFramebuffer(GL_FRAMEBUFFER,0);
    savedCount=0;
    return ok?0:-1;
}

void prop_warmup(void) {
    if (!material || !shadow || !assets[0].mesh.count) return;
    static const float eye[5] = { 0.f, 180.f, 1200.f, 0.f, 0.f };
    static const float identity[16] = { 1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1 };
    GLint fbo = 0, vp[4] = {0};
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &fbo);
    glGetIntegerv(GL_VIEWPORT, vp);

    glBindFramebuffer(GL_FRAMEBUFFER, target);
    glViewport(0, 0, 1, 1);
    glEnable(GL_DEPTH_TEST);
    glUseProgram(shadow);
    glUniformMatrix4fv(prop_loc.sh_lightSpace, 1, GL_FALSE, identity);
    glUniform1i(prop_loc.sh_textured, 1);
    glUniform1f(prop_loc.sh_alphaFactor, assets[0].factors[3]);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, assets[0].maps[0]);
    glActiveTexture(GL_TEXTURE0);
    geometry_draw(&assets[0].mesh, identity, 1);
    glClear(GL_DEPTH_BUFFER_BIT);

    glBindFramebuffer(GL_FRAMEBUFFER, fbo);
    glViewport(0, 0, 1, 1);
    static const int zero_groups[6] = {0};
    prop_draw(eye, identity, 16, 0.3f, 16.f/9.f, -1, 0, 0.f, NULL, 0, zero_groups,false);
    prop_draw(eye, identity, 16, 0.3f, 16.f/9.f, -1, 1, 0.f, NULL, 0, zero_groups,false);
    glDisable(GL_DEPTH_TEST);
    glViewport(vp[0], vp[1], vp[2], vp[3]);
}

static int valid(int w,int h) {
    return w>0 && w<=8192 && h>0 && h<=8192 && (size_t)w*h<=16777216;
}

// stb skips PNG checksums and tolerates partial JPEGs. Reject broken framing
// before a live import can replace a working model. An embedded image may
// have padding after its end marker.
static Uint32 image_be32(const unsigned char *p) {
    return (Uint32)p[0]<<24 | (Uint32)p[1]<<16 | (Uint32)p[2]<<8 | p[3];
}

static bool complete_png(const unsigned char *data,size_t size) {
    if (size<8 || memcmp(data,"\x89PNG\r\n\x1a\n",8)) return false;
    for (size_t i=8;size-i>=12;) {
        const unsigned char *type=data+i+4;
        size_t length=image_be32(data+i);
        if (length>size-i-12 || SDL_crc32(0,type,length+4)!=image_be32(type+length+4)) return false;
        if (!memcmp(type,"IEND",4)) return length==0;
        i+=length+12;
    }
    return false;
}

static bool complete_jpeg(const unsigned char *data,size_t size) {
    if (size<2 || data[0]!=0xff || data[1]!=0xd8) return false;
    unsigned scans=0;
    bool entropy=false,payload=false;
    for (size_t i=2;i<size;) {
        if (data[i++]!=0xff) {
            if (!entropy) return false;
            payload=true;
            continue;
        }
        while (i<size && data[i]==0xff) ++i;
        if (i==size) return false;
        unsigned marker=data[i++];
        if (entropy && marker==0) { payload=true; continue; } // stuffed 0xff
        if (entropy && marker>=0xd0 && marker<=0xd7) continue; // restart
        if (entropy && !payload) return false;
        if (marker==0xd9) return scans>0;
        // Skip whole segments, including any thumbnail nested in metadata.
        if (marker==0 || (marker>=0xd0 && marker<=0xd8) || size-i<2) return false;
        size_t length=(size_t)data[i]<<8 | data[i+1];
        if (length<2 || length>size-i) return false;
        i+=length;
        entropy=marker==0xda;
        payload=false;
        if (entropy && ++scans>128) return false; // retain the old progressive scan limit
    }
    return false;
}

static unsigned char *decode(const unsigned char *data,size_t size,int *w,int *h) {
    if (!data || size<8 || size>64*1024*1024) return NULL;
    int channels=0;
    if (!stbi_info_from_memory(data,(int)size,w,h,&channels) || !valid(*w,*h)) return NULL;
    if (data[0]==0x89 ? !complete_png(data,size) : !complete_jpeg(data,size)) return NULL;
    unsigned char *pixels=stbi_load_from_memory(data,(int)size,w,h,&channels,4);
    if (pixels && !valid(*w,*h)) { stbi_image_free(pixels); return NULL; }
    return pixels;
}

static void release_asset(Asset *a) {
    GLuint buffers[]={a->mesh.vertices,a->mesh.elements,a->mesh.matrices};
    glDeleteBuffers(3,buffers);
    glDeleteVertexArrays(1,&a->mesh.array);
    glDeleteTextures(4,a->maps);
    *a=(Asset){0};
}

// One synchronous Blood transaction per GL context. No frame is drawn until
// all geometry, maps and the project manifest are ready. Abort needs no disk IO.
void px_finish_assets(int commit) {
    bool first=!assets[0].mesh.count;
    bool retained[PROP_SLOTS]={false};
    for(int i=0;i<PROP_SLOTS;i++) if(pending[i].mesh.count) {
        retained[i]=true;
        if(commit) {
            release_asset(&assets[i]);
            assets[i]=pending[i];
            pending[i]=(Asset){0};
            savedCount=0;
        } else release_asset(&pending[i]);
    }
    if(commit && complete_set) {
        // A project reload may drop slots after an agent reverts the manifest.
        for(int i=0;i<PROP_SLOTS;i++) if(!retained[i] && assets[i].mesh.count) release_asset(&assets[i]);
    }
    staging=complete_set=false;
    if(commit && first && assets[0].mesh.count) prop_warmup();
}
void px_begin_assets(int complete) {
    if(staging) px_finish_assets(0);
    staging=true;
    complete_set=complete!=0;
}

// Sum RGBA8 mip levels exactly, including 1xN maps. Driver overhead,
// terrain, framebuffers and mesh buffers are separate from this budget.
#define MAP_BUDGET ((size_t)768*1024*1024)
static size_t map_bytes(int w,int h) {
    size_t bytes=0;
    for(;;) {
        bytes+=(size_t)w*h*4;
        if(w==1 && h==1) return bytes;
        w=w>1?w/2:1;
        h=h>1?h/2:1;
    }
}
static size_t available_maps(int slot) {
    size_t left=MAP_BUDGET;
    for(int i=0;i<PROP_SLOTS;i++) if(i!=slot) {
        size_t used=staging && pending[i].mesh.count?pending[i].texture_bytes:
                    complete_set?0:assets[i].texture_bytes;
        if(used>=left) return 0;
        left-=used;
    }
    return left;
}

static int upload(Asset *asset,size_t budget,int i,const unsigned char *data,size_t size) {
    const unsigned char fallback[][4]={{255,255,255,255},{128,128,255,255},{255,255,255,255},{255,255,255,255}};
    int w=1,h=1;
    unsigned char *p=size?decode(data,size,&w,&h):NULL;
    if(!p && size) { fprintf(stderr,"Invalid or oversized material image %d\n",i); return -1; }
    size_t bytes=map_bytes(w,h);
    if(asset->texture_bytes>budget || bytes>budget-asset->texture_bytes) {
        stbi_image_free(p);
        fprintf(stderr,"Material texture budget exceeded (768 MiB including mipmaps)\n");
        return -1;
    }
    asset->texture_bytes+=bytes;
    glBindTexture(GL_TEXTURE_2D,asset->maps[i]);
    glTexImage2D(GL_TEXTURE_2D,0,(i==0 || i==3)?GL_SRGB8_ALPHA8:GL_RGBA8,w,h,0,GL_RGBA,GL_UNSIGNED_BYTE,p?p:fallback[i]);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    if(filtering>1.f) glTexParameterf(GL_TEXTURE_2D,GL_TEXTURE_MAX_ANISOTROPY,filtering);
    glGenerateMipmap(GL_TEXTURE_2D);
    stbi_image_free(p);
    return glGetError()==GL_NO_ERROR?0:-1;
}

int px_prop(int slot,float radius,const float *v,size_t nv,const unsigned *tri,size_t nt,
            const unsigned char *albedo,size_t a,const unsigned char *normal,size_t b,
            const unsigned char *orm,size_t c,const unsigned char *emissive,size_t d,
            const float *factors,size_t nf) {
    if(nf!=11 || !factors || !v || !tri) return -1;
    if((unsigned)slot>=PROP_SLOTS || !isfinite(radius) || radius<=0) return -1;
    // Do not evict the current slot on a bad live import. Build the full
    // replacement first, then invalidate shadows even if transforms match.
    Asset next={.radius=radius};
    memcpy(next.factors,factors,sizeof(next.factors));
    bool ok=geometry_upload(&next.mesh,v,nv,tri,nt);
    if(ok) {
        size_t budget=available_maps(slot);
        glGenTextures(4,next.maps);
        ok=!upload(&next,budget,0,albedo,a) && !upload(&next,budget,1,normal,b)
           && !upload(&next,budget,2,orm,c) && !upload(&next,budget,3,emissive,d);
    }
    if (!ok) { release_asset(&next); return -1; }
    if(staging) {
        release_asset(&pending[slot]);
        pending[slot]=next;
        return 0;
    }
    bool first=!assets[0].mesh.count;
    release_asset(&assets[slot]);
    assets[slot]=next;
    savedCount=0;
    if (slot==0 && first) prop_warmup();
    return 0;
}

int px_cube(const float *vertices,size_t nv,const unsigned *indices,size_t ni) {
    return geometry_upload(&cube,vertices,nv,indices,ni)?0:-1;
}

// Preserve the layout indices for the editor while drawing each model in one batch.
static void draw_models(const float *models,size_t count,int selected,bool depth_pass){
    for(unsigned slot=0;slot<PROP_SLOTS;slot++){
        float transforms[PROP_LIMIT*16];
        int active=-1,used=0;
        for(size_t i=0;i<count;i++){
            if(slots[i]!=slot) continue;
            if(selected==(int)i) active=used;
            memcpy(transforms+used*16,models+i*16,16*sizeof(float));
            used++;
        }
        if(!used) continue;
        const float *f=assets[slot].factors;
        if(depth_pass) glUniform1f(prop_loc.sh_alphaFactor,f[3]);
        else {
            glUniform2f(prop_loc.overrides,overrides[slot*2]*.1f,overrides[slot*2+1]*.1f);
            glUniform4fv(prop_loc.mat_baseFactor,1,f);
            glUniform4fv(prop_loc.mat_surfaceFactor,1,f+4);
            glUniform3fv(prop_loc.mat_emission,1,f+8);
        }
        for(int m=0;m<(depth_pass?1:4);m++){
            glActiveTexture(m==3?GL_TEXTURE8:GL_TEXTURE3+m);
            glBindTexture(GL_TEXTURE_2D,assets[slot].maps[m]);
        }
        glActiveTexture(GL_TEXTURE0);
        if(!depth_pass) glUniform1i(prop_loc.mat_selected,active);
        geometry_draw(&assets[slot].mesh,transforms,used);
    }
}

int prop_draw(const float *eye,const float *models,size_t n,float sun,
              float aspect,int selected,int wire,float seconds,
              const float *motion,size_t nm,const int *groups,bool track) {
    if(!n && !nm) return 0;
    if(n%16 || n>PROP_LIMIT*16 || !assets[0].mesh.count) return -1;
    float s=sinf(eye[3]),c=cosf(eye[3]),p=sinf(eye[4]),q=cosf(eye[4]);
    const float basis[]={c,0,s,-p*s,q,p*c,s*q,p,-c*q};
    glUseProgram(material);
    prop_receiver(material);
    glUniformMatrix3fv(prop_loc.mat_basis,1,GL_FALSE,basis);
    glUniform3fv(prop_loc.mat_eye,1,eye);
    glUniform1f(prop_loc.mat_aspect,aspect);
    glUniform1f(prop_loc.mat_seconds,seconds);
    glUniform3f(prop_loc.mat_sun,.247f, .025f+.30f*sun+1.40f*sun*sun*sun,-1.f);
    if(prop_loc.mat_biome>=0) glUniform1i(prop_loc.mat_biome,atmo_biome);
    if(prop_loc.mat_connected>=0) glUniform1i(prop_loc.mat_connected,atmo_connected);
    if(prop_loc.mat_worldEyeX>=0) glUniform1f(prop_loc.mat_worldEyeX,atmo_worldEyeX);
    if(prop_loc.mat_cover>=0) glUniform1f(prop_loc.mat_cover,atmo_cover);
    glEnable(GL_DEPTH_TEST);
    if(wire) glPolygonMode(GL_FRONT_AND_BACK,GL_LINE);
    glUniform1i(prop_loc.mat_kind,0);
    glUniform1i(prop_loc.mat_tag,0);
    draw_models(models,n/16,selected,false);
    glUniform1i(prop_loc.mat_selected,-1);
    size_t offset=0;
    for(int i=0;i<6;i++) {
        if(groups[i]<0 || groups[i]>256 || (size_t)groups[i]>(nm-offset)/16) return -1;
        if(!groups[i]) continue;
        glUniform1i(prop_loc.mat_kind,i+1);
        if(track) glUniform1i(prop_loc.mat_tag,8+3*(int)(offset/16));
        geometry_draw(&cube,motion+offset,groups[i]);
        offset+=16*groups[i];
    }
    if(offset!=nm) return -1;
    glPolygonMode(GL_FRONT_AND_BACK,GL_FILL);
    glDisable(GL_DEPTH_TEST);
    return glGetError()==GL_NO_ERROR?0:-1;
}

// Cache static shadows until an instance or the sun changes. The first matrix
// in this batch is the light camera, followed by the placed models.
int prop_shadow(const float *batch,size_t n,unsigned mask,const float *motion,size_t nm) {
    if(n<16 || n%16 || n>(PROP_LIMIT+1)*16 || !batch) return -1;
    size_t count=n/16-1;
    if(entity_count<0) {
        if(count>16) return -1;
        for(size_t i=0;i<count;i++) requested[i]=(unsigned char)((mask>>i)&1);
    } else if((size_t)entity_count!=count) return -1;
    for(size_t i=0;i<count;i++) if(!assets[requested[i]].mesh.count) return -1;
    if(nm%16 || nm>16*512) return -1;
    if(!memcmp(slots,requested,count) && nm==0 && !wasMoving && n==savedCount && memcmp(batch,saved,n*sizeof(float))==0) return 0;
    memcpy(slots,requested,count);
    wasMoving=nm>0;
    lampCount=0;
    savedCount=n;
    memcpy(saved,batch,n*sizeof(float));
    for(size_t i=0;i<n/16-1;i++) {
        const float *object=batch+16*(i+1);
        memcpy(footprints+i*4,object+12,3*sizeof(float));
        footprints[4*i+3]=object[5]*assets[slots[i]].radius;
        if(slots[i]==LAMP_SLOT && lampCount<LAMP_MAX) {
            // Lamp glass centroid in normalized model space after Blood
            // centers the 3.72 m mesh about its base. Include yaw and scale.
            for(int j=0;j<3;j++)
                lampCenters[3*lampCount+j]=object[12+j]+.844086f*object[4+j]+.116935f*object[8+j];
            lampCount++;
        }
    }
    GLint fbo,viewport[4];
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&fbo);
    glGetIntegerv(GL_VIEWPORT,viewport);
    glBindFramebuffer(GL_FRAMEBUFFER,target);
    glViewport(0,0,resolution,resolution);
    glClear(GL_DEPTH_BUFFER_BIT);
    glEnable(GL_DEPTH_TEST);
    glEnable(GL_POLYGON_OFFSET_FILL);
    glPolygonOffset(1.75f,3.f);
    glUseProgram(shadow);
    glUniformMatrix4fv(prop_loc.sh_lightSpace,1,GL_FALSE,batch);
    glUniform1i(prop_loc.sh_textured,1);
    draw_models(batch+16,n/16-1,-1,true);
    glUniform1i(prop_loc.sh_textured,0);
    if(nm) geometry_draw(&cube,motion,(GLsizei)(nm/16));
    glDisable(GL_POLYGON_OFFSET_FILL);
    glDisable(GL_DEPTH_TEST);
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glViewport(viewport[0],viewport[1],viewport[2],viewport[3]);
    return glGetError()==GL_NO_ERROR?0:-1;
}

static float sources[12],sweep[3];
static GLsizei lights;
void prop_lights(const float *records,size_t n,float time) {
    lights=(GLsizei)(n/4);
    if(n) memcpy(sources,records,n*sizeof(float));
    sweep[0]=cosf(time*1.21f);
    sweep[1]=-.075f;
    sweep[2]=sinf(time*1.21f);
}

void prop_atmosphere(int biome, int connected, float worldEyeX, float cover) {
    atmo_biome = biome;
    atmo_connected = connected;
    atmo_worldEyeX = worldEyeX;
    atmo_cover = cover;
}

void prop_receiver(GLuint id) {
    ReceiverCache *r = find_receiver(id);
    if (!r) return;
    if (r->bulbCount >= 0) glUniform1i(r->bulbCount,lights);
    if(lights) {
        if (r->bulbs >= 0) glUniform4fv(r->bulbs,lights,sources);
        if (r->sweep >= 0) glUniform3fv(r->sweep,1,sweep);
    }
    if(r->lampCount>=0) glUniform1i(r->lampCount,savedCount?lampCount:0);
    if(!savedCount) return;
    if(lampCount && r->lampCenters>=0) glUniform3fv(r->lampCenters,lampCount,lampCenters);
    glActiveTexture(GL_TEXTURE6);
    glBindTexture(GL_TEXTURE_2D,depth);
    glActiveTexture(GL_TEXTURE0);
    if (r->lightSpace >= 0) glUniformMatrix4fv(r->lightSpace,1,GL_FALSE,saved);
    if (r->propCount >= 0) glUniform1i(r->propCount,(GLint)(savedCount/16-1));
    if (r->footprints >= 0) glUniform4fv(r->footprints,(GLsizei)(savedCount/16-1),footprints);
}
