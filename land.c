// Keep the active height atlas readable while the next island streams in.
// Both atlases use persistent immutable storage with incremental per-band
// mipmap generation, eliminating glGenerateMipmap and VRAM reallocation stalls.
#include "land.h"
#include "graphics/material.h"
#include <math.h>
#include <stdbool.h>
#include <string.h>

enum { SIDE=2049, TILES=32, CELLS=64, LEVELS=5, ATLAS_MIPS=8 };
_Static_assert(sizeof(int)==4, "Blood terrain batches use i32");

typedef struct {
    GLint basis, eye, aspect, time, cover, biome, sun;
    GLint localPort, fidelity, connected, neighbor, propCount, worldEyeX;
    GLint treePass,treeBasis,treeOrigin,treeShadow;
} LandLocs;

static struct {
    GLuint sky, land, canopy, snow, atlas, incoming, horizons, vao, tiles, canopy_vao, canopy_vbo;
    LandLocs sky_loc, land_loc, canopy_loc, snow_loc;
    int rows, biome, connected;
    bool wire, ready, near_trees, shadows_valid, sky_first, stage, proof;
    GLint proof_loc;
    GLuint tree_vao, tree_indices, tree_depth, tree_fbo;
    float light_basis[9],light_origin[3];
    float cover, world_eye_x;
} world;

// Static BSS buffers for incremental separable polyphase L0->L1 and 2x2 L1->L7
// mip pyramid uploads. Zero per-frame heap allocation; deterministic across
// full startup loads and 32- or 64-strip streaming.
static float mip1[1024 * 1024];
static float mip2[512 * 512];
static float mip3[256 * 256];
static float mip4[128 * 128];
static float mip5[64 * 64];
static float mip6[32 * 32];
static float mip7[16 * 16];
static float tail_rows[2 * SIDE];
static float poly_wx0[1024], poly_wx2[1024];
static bool poly_ready;

static void init_polyphase(void) {
    if (poly_ready) return;
    const float inv = 1.0f / (float)SIDE;
    for (int c = 0; c < 1024; c++) {
        poly_wx0[c] = (float)(1024 - c) * inv;
        poly_wx2[c] = (float)(c + 1) * inv;
    }
    poly_ready = true;
}

static void cache_locs(GLuint prog, LandLocs *loc) {
    loc->treePass = glGetUniformLocation(prog,"treePass");
    loc->treeBasis = glGetUniformLocation(prog,"treeBasis");
    loc->treeOrigin = glGetUniformLocation(prog,"treeOrigin");
    loc->treeShadow = glGetUniformLocation(prog,"treeShadow");
    loc->basis = glGetUniformLocation(prog, "basis");
    loc->eye = glGetUniformLocation(prog, "eye");
    loc->aspect = glGetUniformLocation(prog, "aspect");
    loc->time = glGetUniformLocation(prog, "time");
    loc->cover = glGetUniformLocation(prog, "cover");
    loc->biome = glGetUniformLocation(prog, "biome");
    loc->sun = glGetUniformLocation(prog, "sun");
    loc->localPort = glGetUniformLocation(prog, "localPort");
    loc->fidelity = glGetUniformLocation(prog, "fidelity");
    loc->connected = glGetUniformLocation(prog, "connected");
    loc->neighbor = glGetUniformLocation(prog, "neighbor");
    loc->propCount = glGetUniformLocation(prog, "propCount");
    loc->worldEyeX = glGetUniformLocation(prog, "worldEyeX");
}

static void alloc_atlas(GLuint *texture) {
    glGenTextures(1, texture);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, *texture);
    px_tex_storage_2d(GL_TEXTURE_2D, ATLAS_MIPS, GL_R32F, SIDE, SIDE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, ATLAS_MIPS - 1);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
}

static inline const float *src_row(int sr, int first, const float *data) {
    if (sr < first) return tail_rows + (sr - (first - 2)) * SIDE;
    return data + (size_t)(sr - first) * SIDE;
}

static void downsample_box(const float *src, int src_w, float *dst, int dst_w, int r_begin, int r_end) {
    for (int r = r_begin; r < r_end; r++) {
        const float *a = src + (size_t)(2 * r) * (size_t)src_w;
        const float *b = a + src_w;
        float *out = dst + (size_t)r * (size_t)dst_w;
        for (int c = 0; c < dst_w; c++) {
            int x = 2 * c;
            out[c] = 0.25f * (a[x] + a[x + 1] + b[x] + b[x + 1]);
        }
    }
}

// Upload L0 band [first .. first+rows) and incrementally compute/upload all
// newly completed rows of mip levels 1..7. Bit-identical whether called once
// with rows=2049 or streamed across 32- or 64-row bands.
static int upload_atlas_band(GLuint texture, int first, const float *data, int rows) {
    init_polyphase();
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, first, SIDE, rows, GL_RED, GL_FLOAT, data);

    const int end_src = first + rows;
    int r1_begin = first >= 3 ? (first - 1) / 2 : 0;
    int r1_end = end_src >= 3 ? (end_src - 1) / 2 : 0;
    if (r1_end > 1024) r1_end = 1024;

    if (r1_end > r1_begin) {
        const float inv = 1.0f / (float)SIDE;
        const float w1 = 1024.0f * inv;
        float vrow[SIDE];
        for (int r = r1_begin; r < r1_end; r++) {
            const float *s0 = src_row(2 * r, first, data);
            const float *s1 = src_row(2 * r + 1, first, data);
            const float *s2 = src_row(2 * r + 2, first, data);
            const float wy0 = (float)(1024 - r) * inv;
            const float wy2 = (float)(r + 1) * inv;
            for (int x = 0; x < SIDE; x++) {
                vrow[x] = wy0 * s0[x] + w1 * s1[x] + wy2 * s2[x];
            }
            float *dst = mip1 + (size_t)r * 1024u;
            for (int c = 0; c < 1024; c++) {
                int x = 2 * c;
                dst[c] = poly_wx0[c] * vrow[x] + w1 * vrow[x + 1] + poly_wx2[c] * vrow[x + 2];
            }
        }
        glTexSubImage2D(GL_TEXTURE_2D, 1, 0, r1_begin, 1024, r1_end - r1_begin,
                        GL_RED, GL_FLOAT, mip1 + (size_t)r1_begin * 1024u);

        float *const levels[7] = { mip1, mip2, mip3, mip4, mip5, mip6, mip7 };
        int prev_b = r1_begin, prev_e = r1_end;
        int src_w = 1024;
        for (int lv = 2; lv < ATLAS_MIPS; lv++) {
            int dst_w = src_w >> 1;
            int cb = prev_b >> 1;
            int ce = prev_e >> 1;
            if (ce <= cb) break;
            downsample_box(levels[lv - 2], src_w, levels[lv - 1], dst_w, cb, ce);
            glTexSubImage2D(GL_TEXTURE_2D, lv, 0, cb, dst_w, ce - cb,
                            GL_RED, GL_FLOAT, levels[lv - 1] + (size_t)cb * (size_t)dst_w);
            prev_b = cb;
            prev_e = ce;
            src_w = dst_w;
        }
    }

    if (rows >= 2) {
        memcpy(tail_rows, data + (size_t)(rows - 2) * SIDE, 2u * SIDE * sizeof(float));
    } else if (rows == 1) {
        memcpy(tail_rows, tail_rows + SIDE, SIDE * sizeof(float));
        memcpy(tail_rows + SIDE, data, SIDE * sizeof(float));
    }
    return glGetError() == GL_NO_ERROR ? 0 : -1;
}

// Three 257x257 previews. Their vertices are exact subsets of the
// 2049x2049 height textures and share the same tile coordinates.
int px_horizons(const float *maps,size_t n) {
    const int edge=257;
    if (!maps || n!=3u*edge*edge || world.horizons) return -1;
    glGenTextures(1,&world.horizons);
    glActiveTexture(GL_TEXTURE9);
    glBindTexture(GL_TEXTURE_2D_ARRAY,world.horizons);
    px_tex_storage_3d(GL_TEXTURE_2D_ARRAY,6,GL_R32F,edge,edge,3);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_MAX_LEVEL,5);
    glTexSubImage3D(GL_TEXTURE_2D_ARRAY,0,0,0,0,edge,edge,3,GL_RED,GL_FLOAT,maps);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_MIN_FILTER,GL_LINEAR_MIPMAP_LINEAR);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D_ARRAY,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glGenerateMipmap(GL_TEXTURE_2D_ARRAY);
    glActiveTexture(GL_TEXTURE0);
    return glGetError()==GL_NO_ERROR?0:-1;
}

// An empty first band cancels a transfer. Reject gaps or partial rows.
int land_band(int first,const float *data,size_t n) {
    if (!world.atlas || (unsigned)first>=SIDE || n%SIDE || n/SIDE>(size_t)(SIDE-first)) return -1;
    if (!first) {
        world.ready=false;
        world.rows=0;
        if (!n) return 0; // Keep persistent immutable incoming atlas allocated.
    }
    if (!n || !data || !world.incoming || first!=world.rows) return -1;
    int rows=(int)(n/SIDE);
    if (upload_atlas_band(world.incoming,first,data,rows)<0) return -1;
    world.rows+=rows;
    return 0;
}

int land_prepare(void) {
    if (!world.incoming || world.rows!=SIDE) return -1;
    // All mip levels 0..7 are already uploaded incrementally during land_band.
    world.ready=true;
    return 0;
}

int land_exchange(void) {
    if (!world.ready || !world.atlas || !world.incoming) return -1;
    GLuint old=world.atlas;
    world.atlas=world.incoming;
    world.incoming=old;
    return 0;
}

int land_publish(void) {
    if (land_prepare()<0) return -1;
    GLuint old=world.atlas;
    world.atlas=world.incoming;
    world.incoming=old;
    world.rows=0;
    world.ready=false;
    return 0;
}

static void forest_close(void) {
    if(world.tree_fbo) glDeleteFramebuffers(1,&world.tree_fbo);
    if(world.tree_depth) glDeleteTextures(1,&world.tree_depth);
    if(world.tree_vao) glDeleteVertexArrays(1,&world.tree_vao);
    if(world.tree_indices) glDeleteBuffers(1,&world.tree_indices);
    world.tree_fbo=world.tree_depth=world.tree_vao=world.tree_indices=0;
    world.near_trees=world.shadows_valid=false;
}

void land_close(void) {
    if(world.stage) {
        if(world.vao) glDeleteVertexArrays(1,&world.vao);
        if(world.land) {
            prop_forget_receiver(world.land);
            glDeleteProgram(world.land);
        }
    }
    forest_close();
    memset(&world, 0, sizeof(world));
}

// The desktop owns projection jitter and restores its exact subpixel viewport.
void px_scene_viewport(int width,int height);

enum { FOREST_SIDE=40, SHADOW_PIXELS=1536, TREE_SIDES=8, TREE_BANDS=6,
       TOP_BANDS=3, FORK_SIDES=4, FORK_INDICES=6*FORK_SIDES*(TREE_BANDS-1),
       TREE_INDICES=6*TREE_SIDES*(1+2*TREE_BANDS),
       ASTER_INDICES=TREE_INDICES+12*TREE_SIDES*TOP_BANDS+FORK_INDICES };

// Join a pair of rings. Cap the boughs with one triangle per side,
// sharing their centre vertex so the tips have continuous normals.
static unsigned short *ring_pair(unsigned short *dst,int start,int sides,int cap) {
    for(int i=0;i<sides;i++) {
        int a=start+i, b=start+(i+1)%sides;
        if(cap>=0) {
            *dst++=a;
            *dst++=b;
            *dst++=(cap>0?start:a)+sides;
        }
        if(cap<=0) {
            *dst++=cap<0?start:b;
            *dst++=b+sides;
            *dst++=a+sides;
        }
    }
    return dst;
}

// Keep gl_VertexID in landtrees.vert in sync. Trunk rings 0..1 and
// boughs 2..25 are common. Aster adds lobes 26..37 and five forks.
static int forest_init(void) {
    unsigned short indices[ASTER_INDICES];
    unsigned short *dst=ring_pair(indices,0,TREE_SIDES,0);
    int start=2*TREE_SIDES;
    for(int b=0;b<TREE_BANDS+TOP_BANDS;b++,start+=4*TREE_SIDES) {
        for(int r=0;r<3;r++) dst=ring_pair(dst,start+r*TREE_SIDES,TREE_SIDES,r-1);
    }
    for(int b=1;b<TREE_BANDS;b++,start+=2*FORK_SIDES)
        dst=ring_pair(dst,start,FORK_SIDES,0);
    glGenVertexArrays(1,&world.tree_vao);
    glBindVertexArray(world.tree_vao);
    glGenBuffers(1,&world.tree_indices);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,world.tree_indices);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER,sizeof(indices),indices,GL_STATIC_DRAW);
    glBindVertexArray(0);
    GLint prior,reader;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&prior);
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING,&reader);
    glGenTextures(1,&world.tree_depth);
    glActiveTexture(GL_TEXTURE11);
    glBindTexture(GL_TEXTURE_2D,world.tree_depth);
    px_tex_storage_2d(GL_TEXTURE_2D,1,GL_DEPTH_COMPONENT24,SHADOW_PIXELS,SHADOW_PIXELS);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_MODE,GL_COMPARE_REF_TO_TEXTURE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_FUNC,GL_LEQUAL);
    glActiveTexture(GL_TEXTURE0);
    glGenFramebuffers(1,&world.tree_fbo);
    glBindFramebuffer(GL_FRAMEBUFFER,world.tree_fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,world.tree_depth,0);
    glDrawBuffer(GL_NONE);
    glReadBuffer(GL_NONE);
    GLenum status=glCheckFramebufferStatus(GL_FRAMEBUFFER);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER,(GLuint)prior);
    glBindFramebuffer(GL_READ_FRAMEBUFFER,(GLuint)reader);
    if(status!=GL_FRAMEBUFFER_COMPLETE) {
        SDL_Log("No compatible forest depth target (0x%x). Using distant canopy.",status);
        forest_close();
    }
    return glGetError()==GL_NO_ERROR?0:-1;
}

int land_tree_shadows(float basis[9],float origin[3]) {
    if(!world.shadows_valid || !basis || !origin) return 0;
    memcpy(basis,world.light_basis,sizeof(world.light_basis));
    memcpy(origin,world.light_origin,sizeof(world.light_origin));
    return 1;
}

int land_stage_init(GLuint (*build)(const char *, const char *)) {
    if(!build || world.land) return -1;
    world.stage=true;
    world.land=build("screen.vert","stage.frag");
    if(!world.land) return -1;
    cache_locs(world.land,&world.land_loc);
    world.proof_loc=glGetUniformLocation(world.land,"proof");
    glGenVertexArrays(1,&world.vao);
    return world.vao && glGetError()==GL_NO_ERROR?0:-1;
}

bool land_stage_proof(bool enabled) {
    if(!world.stage || world.proof==enabled) return false;
    world.proof=enabled;
    return true;
}

int land_init(const float *map, size_t n, GLuint (*build)(const char *, const char *),int detailed) {
    const char *order=SDL_getenv("PARALLAX_SKY_FIRST");
    world.sky_first=order && !strcmp(order,"1");
    if (!map || n!=SIDE*SIDE || !build) return -1;
    world.cover=.8f;
    world.sky=build("screen.vert","landsea.frag");
    world.land=build("land.vert","land.frag");
    world.canopy=build("landtrees.vert","landtrees.frag");
    world.snow=build("snow.vert","snow.frag");
    if (!world.sky || !world.land || !world.canopy || !world.snow) return -1;
    cache_locs(world.sky, &world.sky_loc);
    cache_locs(world.land, &world.land_loc);
    cache_locs(world.canopy, &world.canopy_loc);
    cache_locs(world.snow, &world.snow_loc);
    world.near_trees=detailed!=0;
    if(world.near_trees && forest_init()<0) return -1;
    glUseProgram(world.land);
    glUniform1i(world.land_loc.treeShadow,11);
    glUseProgram(0);
    alloc_atlas(&world.atlas);
    alloc_atlas(&world.incoming);
    if (upload_atlas_band(world.atlas, 0, map, SIDE) < 0) return -1;
    glGenVertexArrays(1,&world.vao);
    glBindVertexArray(world.vao);
    glGenBuffers(1,&world.tiles);
    glBindBuffer(GL_ARRAY_BUFFER,world.tiles);
    glBufferData(GL_ARRAY_BUFFER, (GLsizeiptr)(4u * TILES * TILES * sizeof(int)), NULL, GL_STREAM_DRAW);
    glEnableVertexAttribArray(0);
    glVertexAttribIPointer(0,4,GL_INT,4*sizeof(int),NULL);
    glVertexAttribDivisor(0,1);
    glGenVertexArrays(1,&world.canopy_vao);
    glBindVertexArray(world.canopy_vao);
    glGenBuffers(1,&world.canopy_vbo);
    glBindBuffer(GL_ARRAY_BUFFER,world.canopy_vbo);
    glBufferData(GL_ARRAY_BUFFER, (GLsizeiptr)(4u * TILES * TILES * sizeof(int)), NULL, GL_STREAM_DRAW);
    glEnableVertexAttribArray(0);
    glVertexAttribIPointer(0,4,GL_INT,4*sizeof(int),NULL);
    glVertexAttribDivisor(0,1);
    glBindVertexArray(world.vao);
    return glGetError()==GL_NO_ERROR?0:-1;
}

// Blood supplies five draw counts followed by a packed ivec4 per patch.
// Validate the stream before using atlas coordinates and sizes in GLSL.
static int valid_batch(const int *batch,size_t length) {
    if (!batch || length<LEVELS || length>LEVELS+4*TILES*TILES) return 0;
    size_t pos=LEVELS;
    for (int i=0; i<LEVELS; i++) {
        if (batch[i]<0 || (size_t)batch[i]>(length-pos)/4) return 0;
        for (int j=0; j<batch[i]; j++,pos+=4) {
            const int *tile=batch+pos;
            if ((unsigned)tile[0]>SIDE-1-CELLS || tile[0]%CELLS ||
                (unsigned)tile[1]>SIDE-1-CELLS || tile[1]%CELLS ||
                tile[2]!=(1<<i) || (unsigned)tile[3]>15) return 0;
        }
    }
    return pos==length;
}

void land_options(int wire, float cover, int biome) {
    world.biome=biome;
    world.wire=wire!=0;
    world.cover=fminf(1.f,fmaxf(0.f,cover));
}

static float sun_y(float sun) { return .025f+.30f*sun+1.40f*sun*sun*sun; }

static void camera(GLuint id, const LandLocs *loc, const float *eye, const float *basis, float aspect, float time, float sun) {
    glUseProgram(id);
    prop_receiver(id);
    if (loc->basis >= 0) glUniformMatrix3fv(loc->basis,1,GL_FALSE,basis);
    if (loc->eye >= 0) glUniform3fv(loc->eye,1,eye);
    if (loc->aspect >= 0) glUniform1f(loc->aspect,aspect);
    if (loc->time >= 0) glUniform1f(loc->time,time);
    if (loc->cover >= 0) glUniform1f(loc->cover,world.cover);
    if (loc->biome >= 0) glUniform1i(loc->biome,world.biome);
    if (loc->connected >= 0) glUniform1i(loc->connected,world.connected);
    if (loc->worldEyeX >= 0) glUniform1f(loc->worldEyeX,world.world_eye_x);
    if (loc->sun >= 0) glUniform3f(loc->sun,.247f,sun_y(sun),-1.f);
}

static void draw_sky(const float *pose,const float *basis,float aspect,float time,float sun,int neighbor,bool warmup) {
    if(!world.sky_first) {
        glEnable(GL_DEPTH_TEST);
        glDepthMask(GL_FALSE);
        glDepthRange(1.,1.);
        glDepthFunc(GL_EQUAL);
    }
    glBindVertexArray(world.vao);
    camera(world.sky,&world.sky_loc,pose,basis,aspect,time,sun);
    if(warmup && world.sky_loc.connected>=0) glUniform1i(world.sky_loc.connected,0);
    if(world.sky_loc.neighbor>=0) glUniform1i(world.sky_loc.neighbor,neighbor);
    glDrawArrays(GL_TRIANGLES,0,3);
    if(!world.sky_first) {
        glDepthFunc(GL_LESS);
        glDepthRange(0.,1.);
        glDepthMask(GL_TRUE);
    }
}

// Pre-warm all surface shaders on a 1x1 offscreen pixel during initialization
// so the NVIDIA driver finalizes pipeline state before the first descent frame.
void land_warmup(void) {
    if (!world.land || !world.atlas) return;
    static const float eye[3] = { 0.f, 180.f, 1200.f };
    static const float basis[9] = { 1,0,0, 0,1,0, 0,0,-1 };
    static const int dummy_tile[4] = { 0, 0, 16, 0 };
    glBindVertexArray(world.vao);
    glActiveTexture(GL_TEXTURE10);
    glBindTexture(GL_TEXTURE_2D, world.atlas);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, world.atlas);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_TRUE);
    glClear(GL_DEPTH_BUFFER_BIT);
    draw_sky(eye,basis,16.f/9.f,0.f,0.3f,-1,true);

    glEnable(GL_DEPTH_TEST);
    glBindBuffer(GL_ARRAY_BUFFER, world.tiles);
    glBufferSubData(GL_ARRAY_BUFFER, 0, sizeof(dummy_tile), dummy_tile);
    camera(world.land, &world.land_loc, eye, basis, 16.f/9.f, 0.f, 0.3f);
    if (world.land_loc.localPort >= 0) glUniform1i(world.land_loc.localPort, 1);
    if (world.land_loc.fidelity >= 0) glUniform1f(world.land_loc.fidelity, 1.f);
    glDrawArraysInstanced(GL_TRIANGLES, 0, 6, 1);
    glPolygonMode(GL_FRONT_AND_BACK, GL_LINE);
    glDrawArraysInstanced(GL_TRIANGLES, 0, 6, 1);
    glPolygonMode(GL_FRONT_AND_BACK, GL_FILL);

    camera(world.canopy, &world.canopy_loc, eye, basis, 16.f/9.f, 0.f, 0.3f);
    glDrawArraysInstanced(GL_TRIANGLES, 0, 6, 1);

    camera(world.snow, &world.snow_loc, eye, basis, 16.f/9.f, 0.f, 0.3f);
    glDrawArrays(GL_POINTS, 0, 1);
    glDisable(GL_DEPTH_TEST);
}

static int valid_canopy(const int *batch, size_t count) {
    if (!count) return 1;
    if (!batch || count > TILES * TILES) return 0;
    for (size_t i = 0; i < count; i++) {
        const int *tile = batch + i * 4;
        if ((unsigned)tile[0] > SIDE - 1 - CELLS || tile[0] % CELLS ||
            (unsigned)tile[1] > SIDE - 1 - CELLS || tile[1] % CELLS) return 0;
    }
    return 1;
}

static void draw_forest(void) {
    int count=world.biome==1?TREE_INDICES:ASTER_INDICES;
    glBindVertexArray(world.tree_vao);
    glDrawElementsInstanced(GL_TRIANGLES,count,GL_UNSIGNED_SHORT,NULL,FOREST_SIDE*FOREST_SIDE);
}

// Snap the centre to the light-space texel grid. Radial fades remove
// edge discontinuities as trees enter the 40 by 40 candidate lattice.
// UVW = (point-origin) * light_basis + 0.5, independent of camera yaw.
static void forest_shadow(const float *eye,const float *basis,float aspect,float time,float sun,int w,int h) {
    const float lx=.247f, ly=sun_y(sun);
    const float horizontal=sqrtf(1.f+lx*lx);
    const float len=sqrtf(horizontal*horizontal+ly*ly);
    const float light[9]={1.f/horizontal,0,lx/horizontal,
        -ly*lx/(horizontal*len),horizontal/len,ly/(horizontal*len),
        -lx/len,-ly/len,1.f/len};
    for(int i=0;i<3;i++) {
        const float *v=light+3*i;
        float c=v[0]*eye[0]+v[1]*eye[1]+v[2]*eye[2];
        float span=i==2?256.f:224.f;
        float grid=span/(float)SHADOW_PIXELS;
        float snapped=roundf(c/grid)*grid;
        for(int k=0;k<3;k++) {
            world.light_origin[k]=(i==0?0.f:world.light_origin[k])+snapped*v[k];
            world.light_basis[3*i+k]=v[k]/span;
        }
    }
    GLint prior;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&prior);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER,world.tree_fbo);
    glViewport(0,0,SHADOW_PIXELS,SHADOW_PIXELS);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LESS);
    glDepthMask(GL_TRUE);
    glDisable(GL_BLEND);
    glClear(GL_DEPTH_BUFFER_BIT);
    camera(world.canopy,&world.canopy_loc,eye,basis,aspect,time,sun);
    glUniform1i(world.canopy_loc.treePass,3);
    glUniformMatrix3fv(world.canopy_loc.treeBasis,1,GL_FALSE,world.light_basis);
    glUniform3fv(world.canopy_loc.treeOrigin,1,world.light_origin);
    draw_forest();
    glUniform1i(world.canopy_loc.treePass,0);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER,(GLuint)prior);
    px_scene_viewport(w,h);
    glActiveTexture(GL_TEXTURE11);
    glBindTexture(GL_TEXTURE_2D,world.tree_depth);
    glActiveTexture(GL_TEXTURE0);
    world.shadows_valid=true;
}

static int patches(const float *eye,const float *basis,float aspect,float time,float sun,
                   const int *batch,size_t length,int id,GLuint texture,
                   const int *canopy_batch,size_t canopy_count) {
    if (!valid_batch(batch,length)) return -1;
    if (length==LEVELS) return 0;
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D,texture?texture:world.atlas);
    camera(world.land,&world.land_loc,eye,basis,aspect,time,sun);
    bool detail=world.shadows_valid && id==world.biome;
    glUniform1i(world.land_loc.treePass,detail);
    if(detail) {
        glUniformMatrix3fv(world.land_loc.treeBasis,1,GL_FALSE,world.light_basis);
        glUniform3fv(world.land_loc.treeOrigin,1,world.light_origin);
    }
    if (world.land_loc.biome >= 0) glUniform1i(world.land_loc.biome,id);
    if (world.land_loc.localPort >= 0) glUniform1i(world.land_loc.localPort,id==world.biome);
    float fidelity=texture?fminf(1.f,fmaxf(0.f,(3700.f-fabsf(eye[0]))/870.f)):0.f;
    if (world.land_loc.fidelity >= 0) glUniform1f(world.land_loc.fidelity,fidelity*fidelity*(3.f-2.f*fidelity));
    const int *counts=batch;
    glBindVertexArray(world.vao);
    glBindBuffer(GL_ARRAY_BUFFER,world.tiles);
    if (length>LEVELS) glBufferSubData(GL_ARRAY_BUFFER,0,(GLsizeiptr)((length-LEVELS)*sizeof(int)),batch+LEVELS);
    if (world.wire) glPolygonMode(GL_FRONT_AND_BACK,GL_LINE);
    GLuint first=0;
    for (int lod=0; lod<LEVELS; lod++) {
        int size=CELLS>>lod;
        if (counts[lod]) px_draw_instanced_tiles(6*size*size,counts[lod],first,world.tiles);
        first+=(GLuint)counts[lod];
    }
    // Draw trees only over biome-culled canopy patches for the active island,
    // or the local rings for a detailed adjacent neighbor.
    int local=counts[0]+counts[1]+counts[2];
    if (world.wire) glPolygonMode(GL_FRONT_AND_BACK,GL_FILL);
    else if (texture && id!=2) {
        if (id==world.biome) {
            if (canopy_count > 0) {
                camera(world.canopy,&world.canopy_loc,eye,basis,aspect,time,sun);
                if (world.canopy_loc.biome >= 0) glUniform1i(world.canopy_loc.biome,id);
                if(detail) {
                    glUniform1i(world.canopy_loc.treePass,2);
                    draw_forest();
                }
                glUniform1i(world.canopy_loc.treePass,detail);
                glBindVertexArray(world.canopy_vao);
                glBindBuffer(GL_ARRAY_BUFFER,world.canopy_vbo);
                glBufferSubData(GL_ARRAY_BUFFER,0,(GLsizeiptr)(canopy_count*4u*sizeof(int)),canopy_batch);
                glDrawArraysInstanced(GL_TRIANGLES,0,6*24*24,(GLsizei)canopy_count);
                glUniform1i(world.canopy_loc.treePass,0);
                glBindVertexArray(world.vao);
            }
        } else if (local) {
            camera(world.canopy,&world.canopy_loc,eye,basis,aspect,time,sun);
            if (world.canopy_loc.biome >= 0) glUniform1i(world.canopy_loc.biome,id);
            if (world.canopy_loc.propCount >= 0) glUniform1i(world.canopy_loc.propCount,0);
            glDrawArraysInstanced(GL_TRIANGLES,0,6*24*24,local);
        }
    }
    return 0;
}

int land_draw(const float *pose, size_t n, float time, float sun, int w, int h,
              const int *batch, size_t length, const int *regions) {
    world.shadows_valid=false;
    if (!world.land || !pose || n!=5 || w<=0 || h<=0 || !regions) return -1;
    float s=sinf(pose[3]), c=cosf(pose[3]), p=sinf(pose[4]), q=cosf(pose[4]);
    float basis[]={c,0,s,-p*s,q,p*c,s*q,p,-c*q};
    float aspect=(float)w/h;
    if(world.stage) {
        if(world.biome!=LAND_GRID || length || regions[1] || regions[2] || regions[3]) return -1;
        // Write floor depth analytically, including 1.0 for empty background.
        // Restore the conventional GL_LESS test for imported geometry.
        glBindVertexArray(world.vao);
        glDisable(GL_BLEND);
        glEnable(GL_DEPTH_TEST);
        glDepthMask(GL_TRUE);
        glDepthFunc(GL_ALWAYS);
        camera(world.land,&world.land_loc,pose,basis,aspect,time,sun);
        glUniform1i(world.proof_loc,world.proof);
        glDrawArrays(GL_TRIANGLES,0,3);
        glDepthFunc(GL_LESS);
        glDisable(GL_DEPTH_TEST);
        return glGetError()==GL_NO_ERROR?0:-1;
    }
    if(!batch) return -1;
    int neighbor=regions[0];
    size_t primary=(size_t)regions[1],second=(size_t)regions[2];
    if (regions[3] < 0) return -1;
    size_t canopy_count=(size_t)regions[3];
    if (canopy_count > TILES*TILES || canopy_count*4u > length) return -1;
    size_t terrain_len = length - canopy_count*4u;
    const int *canopy_batch = batch + terrain_len;
    if (!valid_canopy(canopy_batch, canopy_count)) return -1;
    if(primary>terrain_len || second>terrain_len-primary || (!second && primary!=terrain_len) ||
       (second && !world.horizons) || (neighbor!=-1 && ((unsigned)neighbor>2 || !world.ready))) return -1;
    world.connected = second != 0 ? 1 : 0;
    world.world_eye_x = world.connected ? (float)(world.biome - 1) * 4096.f + pose[0] : 0.f;
    if(world.near_trees && !world.wire && world.biome!=2 && pose[1]<490.f) {
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D,world.atlas);
        forest_shadow(pose,basis,aspect,time,sun,w,h);
    }
    glBindVertexArray(world.vao);
    glActiveTexture(GL_TEXTURE9);
    glBindTexture(GL_TEXTURE_2D_ARRAY,world.horizons);
    glActiveTexture(GL_TEXTURE10);
    glBindTexture(GL_TEXTURE_2D,neighbor>=0?world.incoming:world.atlas);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D,world.atlas);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_TRUE);
    // The last program belonged to the shadow pass. Leaving it bound
    // during this clear costs ~10 ms on a cold NVIDIA driver cache.
    // Both sky and terrain bind their own program before drawing.
    glUseProgram(0);
    glClear(GL_DEPTH_BUFFER_BIT);
    if(world.sky_first) draw_sky(pose,basis,aspect,time,sun,neighbor,false);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LESS);
    if(patches(pose,basis,aspect,time,sun,batch,primary,world.biome,world.atlas,canopy_batch,canopy_count)<0) return -1;
    if(second) {
        size_t offset=primary;
        for(int id=0;id<3;id++) {
            if (id==world.biome) continue;
            size_t count=offset==primary?second:terrain_len-offset;
            float eye[]={pose[0]+4096.f*(world.biome-id),pose[1],pose[2]};
            if (patches(eye,basis,aspect,time,sun,batch+offset,count,id,id==neighbor?world.incoming:0,NULL,0)<0) return -1;
            offset+=count;
        }
    }
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D,world.atlas);
    // GL_LESS leaves uncovered pixels at exactly the depth clear value.
    // Testing the full-screen triangle there lets early depth rejection skip
    // the expensive water and sky shader behind opaque terrain and trees.
    if(!world.sky_first) draw_sky(pose,basis,aspect,time,sun,neighbor,false);
    if (world.biome==1 && !world.wire) camera(world.snow,&world.snow_loc,pose,basis,aspect,time,sun);
    glDisable(GL_DEPTH_TEST);
    return glGetError()==GL_NO_ERROR?0:-1;
}

// Transparent particles use the completed depth buffer, including Pip
// and the buildings. Leave the depth image untouched for postprocessing.
void land_snow(int quality) {
    if (world.biome!=1 || world.wire) return;
    glBindVertexArray(world.vao);
    glUseProgram(world.snow);
    glEnable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    glEnable(GL_BLEND);
    // Snow changes radiance only. Preserve the surface tag underneath.
    glBlendFuncSeparate(GL_SRC_ALPHA,GL_ONE_MINUS_SRC_ALPHA,GL_ZERO,GL_ONE);
    glDrawArrays(GL_POINTS,0,quality==0?1500:4300);
    glDisable(GL_BLEND);
    glDepthMask(GL_TRUE);
    glDisable(GL_DEPTH_TEST);
}

void land_bind_atlas(void) {
    glActiveTexture(GL_TEXTURE7);
    glBindTexture(GL_TEXTURE_2D,world.atlas);
    glActiveTexture(GL_TEXTURE0);
}
