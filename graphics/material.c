// Native image decoders own temporary pixels only. Blood validates GLB structure
// and supplies the instance matrices in metres, in the same space as the island.
#include "material.h"
#include "regions.h"
#include "mesh.h"
#include "actors.h"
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

enum { PART_MAX=16, JOINT_UNIT=14, THINS=3, HIDDEN_ROW=255 };
typedef struct { size_t first; GLsizei count; GLuint maps[4]; float factors[11]; } Part;
// What Studio's edit mode shows. The browser and the play host pose each object.
typedef struct { int clip,shown,playing,last,ticks; bool frozen; } Preview;
typedef struct {
    Geometry mesh;
    Part parts[PART_MAX];
    int part_count;
    size_t texture_bytes, floats;
    float radius;
    unsigned holes;             // parts whose picture has holes, one bit each
    Rig rig;
    Preview preview;
    float low[3],high[3];       // bounds, for the picture in Studio
    GLuint picture;
    bool pictured;
    // Shorter lists of triangles for the distance, and the corners of each material in them.
    GLuint thin;
    int thins;
    struct { size_t first; GLsizei count; } ranges[THINS][PART_MAX];
} Asset;
static Asset assets[PROP_SLOTS];
static Asset pending[PROP_SLOTS];
static bool staging, complete_set;
static Geometry cube;
static GLuint (*build_program)(const char *,const char *);
#include "picture.h"
static float filtering=1.f;
// Project data is bounded and copied before the next draw. The legacy mask
// is read only for the reference workloads, where it has at most 16 bits.
static unsigned char slots[PROP_LIMIT], requested[PROP_LIMIT];
static int ids[PROP_LIMIT];
static bool highlighted[PROP_LIMIT];
void prop_select(size_t index,bool active) {
    if(index<PROP_LIMIT) highlighted[index]=active;
}
static int entity_count=-1;
static float heights[PROP_LIMIT];
static size_t height_count;
static int overrides[PROP_SLOTS*2];
int px_entities(const int *pairs,size_t n,const int *values,size_t count) {
    // Eight-slot hosts send 16 material values. Later slots keep the GLB's own.
    if(n%2 || n>PROP_LIMIT*2 || (count!=16 && count!=PROP_SLOTS*2) || (!pairs && n) || !values) return -1;
    for(size_t i=0;i<n;i+=2) {
        if((unsigned)pairs[i]>=PROP_SLOTS || !assets[pairs[i]].mesh.count || pairs[i+1]<0) return -1;
    }
    for(size_t i=0;i<count;i++) if(values[i]<-1 || values[i]>10) return -1;
    for(size_t i=0;i<n;i+=2) { requested[i/2]=(unsigned char)pairs[i]; ids[i/2]=pairs[i+1]; }
    entity_count=(int)(n/2);
    if(height_count!=n/2) height_count=0;
    for(size_t i=0;i<PROP_SLOTS*2;i++) overrides[i]=i<count?values[i]:-1;
    return 0;
}

// Per-object colour, multiplied with the base colour of the model.
static GLuint tints[PROP_LIMIT];
static size_t tint_count;
int px_tints(const int *rgb,size_t n) {
    if(n>PROP_LIMIT || (n && !rgb)) return -1;
    for(size_t i=0;i<n;i++) if(rgb[i]<-1 || (rgb[i]>=0 && (rgb[i]>>24&3)==3)) return -1; // the tag, see veiled in look.glsl
    for(size_t i=0;i<n;i++) tints[i]=rgb[i]<0?0xffffffu:(GLuint)rgb[i];
    tint_count=n;
    return 0;
}

// Rows beyond the placements: loose bodies, ropes, crowds. A matrix has no use
// for its bottom row, so each carries its look there and needs no table.
typedef struct { int slot; float matrix[16]; } Extra;
static Extra extras[EXTRA_LIMIT];
static size_t extra_count;
static bool extras_changed;
static unsigned extra_slots,rested; // slots in use, and those with a rest pose
static GLuint joint_map; // One row of joint matrices per skinned object. Slots own consecutive rows.
static int sheet_room;   // sheets that fit behind them
static int sheet_at[24],sheets;     // first row of the poses that a crowd shares, 0 for none
static unsigned sheeted;            // those that are on the GPU
int px_extras(const int *heads,size_t nh,const float *models,size_t nm) {
    size_t n=nh/2;
    if(nh%2 || n>EXTRA_LIMIT || nm!=n*16 || (n && (!heads || !models))) return -1;
    for(size_t i=0;i<n;i++)
        if(!(models[16*i+7]>=0 && models[16*i+7]<16) || (unsigned)heads[2*i]>=PROP_SLOTS || !assets[heads[2*i]].mesh.count || heads[2*i+1]<-1 || heads[2*i+1]>0x2ffffff) return -1;
    for(size_t i=0;i<nm;i++) if(!isfinite(models[i])) return -1;
    if(n!=extra_count) extras_changed=true;
    extra_slots=0;
    for(size_t i=0;i<n;i++) {
        Extra e={.slot=heads[2*i]};
        int rgb=heads[2*i+1]<0?0xffffff:heads[2*i+1];
        memcpy(e.matrix,models+16*i,sizeof e.matrix);
        const Rig *rig=&assets[e.slot].rig;
        const float look[4]={e.matrix[3],e.matrix[7],e.matrix[11],e.matrix[15]};
        e.matrix[3]=(float)(rgb&0xffffff)+1.f;
        e.matrix[7]=(float)(rgb>>24);
        e.matrix[11]=(float)(PROP_LIMIT+e.slot);
        e.matrix[15]=1.f;
        if(rig->frames && ((int)look[1]&3)) {
            if(!sheet_at[e.slot] && (sheets+2)*SHEET<=SHEET_FAR) sheet_at[e.slot]=SHEET*++sheets;
            if(sheet_at[e.slot]) e.matrix[11]=(float)gait_code(rig,sheet_at[e.slot],look);
        }
        if(memcmp(&extras[i],&e,sizeof e)) { extras[i]=e; extras_changed=true; }
        extra_slots|=1u<<e.slot;
    }
    extra_count=n;
    return 0;
}

// The list of triangles for each placement and extra row, see px_thin_rows.
static unsigned char levels[PROP_LIMIT+EXTRA_LIMIT];
static size_t level_count;
static unsigned shown[3];
int px_thin(int slot,const int *counts,size_t n,const unsigned *indices,size_t ni) {
    if((unsigned)slot>=PROP_SLOTS || !counts || !n || (ni && !indices)) return -1;
    Asset *a=&assets[slot];
    if(!a->mesh.count || a->part_count<=0 || a->part_count>PART_MAX || n%(size_t)a->part_count || n/(size_t)a->part_count>THINS) return -1;
    size_t at=0;
    for(size_t i=0;i<n;i++) { if(counts[i]<0 || counts[i]%3) return -1; at+=(size_t)counts[i]; }
    if(at!=ni || !ni) return -1;
    for(size_t i=0;i<ni;i++) if(indices[i]>=a->floats/8) return -1;
    // Keep the usable ranges and buffer together until the upload succeeds.
    GLuint next=0;
    glGenBuffers(1,&next);
    if(next) {
        glBindBuffer(GL_ARRAY_BUFFER,next);
        glBufferData(GL_ARRAY_BUFFER,(GLsizeiptr)(ni*sizeof *indices),indices,GL_STATIC_DRAW);
    }
    if(glGetError()!=GL_NO_ERROR || !next) {
        if(next) glDeleteBuffers(1,&next);
        return -1;
    }
    if(a->thin) glDeleteBuffers(1,&a->thin);
    a->thin=next;
    at=0;
    for(size_t i=0;i<n;i++) {
        a->ranges[i/a->part_count][i%a->part_count].first=at;
        a->ranges[i/a->part_count][i%a->part_count].count=counts[i];
        at+=(size_t)counts[i];
    }
    a->thins=(int)(n/(size_t)a->part_count);
    return 0;
}

int px_thin_rows(const unsigned char *v,size_t n) {
    if(n>sizeof levels || (n && !v)) return -1;
    for(size_t i=0;i<n;i++) if(v[i]>THINS && v[i]!=HIDDEN_ROW) return -1;
    // A still scene keeps its shadows, but not those of a coarser model.
    if(n!=level_count || (n && memcmp(levels,v,n))) extras_changed=true;
    if(n) memcpy(levels,v,n);
    level_count=n;
    return 0;
}

int px_drawn(unsigned *out,size_t n) {
    if(!out || n!=3) return -1;
    memcpy(out,shown,sizeof shown);
    return 0;
}

// `count` are the placements, `row` one of them or behind them an extra one.
static int level_of(const Asset *a,size_t count,size_t row) {
    if(level_count!=count+extra_count) return 0;
    return levels[row]<a->thins?levels[row]:a->thins;
}

// Draws a material of one of the lists. Bind the list first, with draw_list.
static void draw_part(const Asset *a,int part,int level,GLsizei rows) {
    if(!level) { geometry_range(&a->mesh,a->parts[part].first,a->parts[part].count,rows); return; }
    glDrawElementsInstanced(GL_TRIANGLES,a->ranges[level-1][part].count,GL_UNSIGNED_INT,
                            (void*)(uintptr_t)(a->ranges[level-1][part].first*sizeof(unsigned)),rows);
}

static void draw_list(const Asset *a,int level) { glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,level?a->thin:a->mesh.elements); }

// Poses for the crowds of a model instead of its clips, or none for those.
int px_crowd_poses(int slot,const float *rows,size_t nr,const float *ways,size_t nw) {
    if((unsigned)slot>=PROP_SLOTS) return -1;
    Rig *rig=&assets[slot].rig;
    float *copy=NULL;
    if(nr) {
        if(!rig->frames || nr!=(size_t)SHEET*rig->joints*12 || nw!=2 || !rows || !ways || !(ways[0]>0) || !(ways[1]>0) || !isfinite(ways[0]) || !isfinite(ways[1])) return -1;
        for(size_t i=0;i<nr;i++) if(!isfinite(rows[i])) return -1;
        if(!(copy=malloc(nr*sizeof *copy))) return -1;
        memcpy(copy,rows,nr*sizeof *copy);
        memcpy(rig->ways,ways,sizeof rig->ways);
    }
    if(copy || rig->crowd) { sheeted&=~(1u<<slot); extras_changed=true; }
    free(rig->crowd);
    rig->crowd=copy;
    return 0;
}

// What each object is doing. Keyed by id, since spawning shifts the order.
static Cast cast;
static bool posing,poses_changed;
int px_heights(const float *metres,size_t n) {
    if(n>PROP_LIMIT || (n && (!metres || (int)n!=entity_count))) return -1;
    for(size_t i=0;i<n;i++) if(!isfinite(metres[i]) || metres[i]<=0) return -1;
    if(n) memcpy(heights,metres,n*sizeof(float));
    height_count=n;
    return 0;
}

// Row i is normally placement i. Objects without a row keep still.
static int placement(int id,size_t hint) {
    if((int)hint<entity_count && ids[hint]==id) return (int)hint;
    for(int i=0;i<entity_count;i++) if(ids[i]==id) return i;
    return -1;
}

// Figures of the next picture, see px_figures. Offsets into figure_rows.
static float figure_rows[PROP_LIMIT*RIG_JOINTS*12];
static struct { int id,joints; size_t at; } figures[PROP_LIMIT];
static int figure_count;
int px_figures(const int *v,size_t n,const float *rows,size_t nr) {
    if(n%2 || n>PROP_LIMIT*2 || (n && (!v || !rows)) || nr>sizeof figure_rows/sizeof *figure_rows) return -1;
    size_t need=0;
    for(size_t i=0;i<n;i+=2) {
        if(v[i]<1 || v[i+1]<1 || v[i+1]>RIG_JOINTS) return -1;
        need+=(size_t)v[i+1]*12;
    }
    if(need!=nr) return -1;
    for(size_t i=0;i<nr;i++) if(!isfinite(rows[i])) return -1;
    if(n || figure_count) poses_changed=true;
    figure_count=(int)(n/2);
    if(!n) return 0;
    memcpy(figure_rows,rows,nr*sizeof *rows);
    for(size_t i=0,at=0;i<n;at+=(size_t)v[i+1]*12,i+=2) {
        figures[i/2].id=v[i]; figures[i/2].joints=v[i+1]; figures[i/2].at=at;
    }
    return 0;
}
static const float *figure_pose(int id,int joints) {
    for(int i=0;i<figure_count;i++) if(figures[i].id==id && figures[i].joints==joints) return figure_rows+figures[i].at;
    return NULL;
}

int px_actors(const int *v,size_t n) {
    if(n%4 || n>PROP_LIMIT*4 || (n && !v)) return -1;
    int slot[PROP_LIMIT];
    float height[PROP_LIMIT];
    const Rig *rigs[PROP_SLOTS];
    for(size_t i=0;i<n;i+=4) {
        if(v[i]<1 || (unsigned)v[i+1]>7 || v[i+2]<0 || v[i+3]<0) return -1;
        int at=placement(v[i],i/4);
        if(at<0) return -1;
        slot[i/4]=requested[at];
        height[i/4]=height_count?heights[at]:0;
    }
    for(int i=0;i<PROP_SLOTS;i++) rigs[i]=assets[i].rig.frames?&assets[i].rig:NULL;
    posing=n>0;
    poses_changed=true;
    if(!n) { cast_clear(&cast); figure_count=0; return 0; }
    return cast_update(&cast,v,slot,height,n/4,rigs)?0:-1;
}

static float stage[96]; // `look` in shaders/look.glsl
static bool staged;
void prop_stage(const float *v,size_t n) {
    staged=v && n==96;
    for(int i=0;staged && i<96;i++) staged=isfinite(v[i]);
    if(staged) memcpy(stage,v,sizeof stage);
}
// One optional perspective depth map per GL context. Light order and
// transforms come from the game's Blood rules. Slots are 1-based here.
static struct {
    GLuint map, frame;
    GLint slot, bearer, size, draws;
    bool cast;
    float space[32];
} spot;
// Shadows of up to four lamps in one map: a row for each, six sides of a cube
// in a row. play/shades.blood chooses the lamps and makes the matrices.
enum { SHADES=4, SHADE_ROW=108, SHADE_UNIT=20 };   // regions.h has 16 to 19 and 21
static struct {
    GLuint map, frame;
    int side;
    bool on, failed;
    float rows[SHADES*SHADE_ROW], drawn[SHADES][SHADE_ROW-4]; // place and matrices of the last picture
    unsigned long long sum[SHADES][6]; // what each side shows, 0 when something in it moved
} shades;
static float lamp_rows[48*4];
static int lamp_total;
void prop_lamps(const float *v,int count) {
    spot.slot=spot.draws=0;
    shades.on=false;
    lamp_total=count;
    if(count) memcpy(lamp_rows,v,(size_t)count*12*sizeof *v);
}
const float *prop_lit(int *count) { *count=lamp_total; return lamp_rows; }
// A game brings its own lens and sun. A zero lens restores the editor's.
static float view_lens,view_sun[3];
void prop_view(float lens,const float *sun) {
    view_lens=isfinite(lens) && lens>.05f && lens<5.f && sun?lens:0.f;
    if(view_lens>0.f) memcpy(view_sun,sun,sizeof view_sun);
}
static float gale[2],sways[PROP_SLOTS];
static bool blown;              // does a slot in use sway, and has the wind moved on?
void prop_wind(float seconds,float strength) {
    float step=floorf(seconds*WIND_STEPS);
    if(step!=floorf(gale[0]*WIND_STEPS) || strength!=gale[1]) blown=true;
    gale[0]=seconds;
    gale[1]=strength;
}
const float *prop_gale(void) { return gale; }
// How far the wind bends each model of the scene, 1 as usual.
int px_sways(const float *v,size_t n) {
    if(n!=PROP_SLOTS || !v) return -1;
    for(size_t i=0;i<n;i++) if(!(v[i]>=0.f && v[i]<=3.f)) return -1;
    if(memcmp(sways,v,sizeof sways)) { memcpy(sways,v,sizeof sways); blown=true; }
    return 0;
}
int prop_slot_at(size_t i) { return i<PROP_LIMIT ? requested[i] : -1; }
int prop_id_at(size_t i) { return i<PROP_LIMIT ? ids[i] : -1; }
int prop_override(int slot,int index) {
    return (unsigned)slot<PROP_SLOTS && (unsigned)index<2 ? overrides[2*slot+index] : -1;
}
static int resolution;
static GLuint material,shadow,target,depth;
static int joint_rows[PROP_SLOTS];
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
    GLint tints, staged, stage, light, lights;
    GLint overrides, mat_baseFactor, mat_surfaceFactor, mat_emission;
    GLint mat_biome, mat_connected, mat_worldEyeX, mat_cover;
    GLint sh_lightSpace, sh_textured, sh_alphaFactor, sh_omit;
    GLint rig, sh_rig, gale, sway, sh_gale, sh_sway;
} prop_loc;
static int atmo_biome, atmo_connected;
static float atmo_worldEyeX, atmo_cover = 0.8f;

typedef struct {
    GLuint prog;
    GLint spotSlot, spotSpace, spotDepth, shades, lampDepth, soils;
    GLint bulbCount, bulbs, sweep, lightSpace, propCount, footprints, lampCount, lampCenters, landOn, landLights, land;
} ReceiverCache;
enum { RECEIVERS=16 };
static ReceiverCache recv_cache[RECEIVERS];
static int recv_count;

static ReceiverCache *find_receiver(GLuint id) {
    for (int i = 0; i < recv_count; i++) {
        if (recv_cache[i].prog == id) return &recv_cache[i];
    }
    if (recv_count < RECEIVERS) {
        ReceiverCache *r = &recv_cache[recv_count++];
        r->prog = id;
        r->bulbCount = glGetUniformLocation(id, "bulbCount");
        r->bulbs = glGetUniformLocation(id, "bulbs");
        r->sweep = glGetUniformLocation(id, "sweep");
        r->lightSpace = glGetUniformLocation(id, "lightSpace");
        r->spotSlot = glGetUniformLocation(id, "spotSlot");
        r->spotDepth = glGetUniformLocation(id, "spotDepth");
        r->spotSpace = glGetUniformLocation(id, "spotSpace");
        r->shades = glGetUniformLocation(id, "shades");
        r->lampDepth = glGetUniformLocation(id, "lampDepth");
        r->soils = glGetUniformLocation(id, "soils");
        r->lampCount = glGetUniformLocation(id, "lampCount");
        r->lampCenters = glGetUniformLocation(id, "lampCenters");
        r->propCount = glGetUniformLocation(id, "propCount");
        r->footprints = glGetUniformLocation(id, "footprints");
        r->landOn = glGetUniformLocation(id, "landOn");
        r->landLights = glGetUniformLocation(id, "landLights[0]");
        r->land = glGetUniformLocation(id, "land");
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
    for(int i=0;i<PROP_SLOTS;i++) { free(assets[i].rig.frames); free(assets[i].rig.crowd); free(pending[i].rig.frames); free(pending[i].rig.crowd); }
    memset(assets, 0, sizeof(assets));
    memset(pending, 0, sizeof(pending));
    cast_clear(&cast);
    extra_count=0;
    extra_slots=rested=sheeted=0;
    memset(sheet_at,0,sizeof sheet_at);
    sheets=sheet_room=0;
    height_count=0;
    posing=poses_changed=false;
    joint_map=0;
    staging=complete_set=false;
    memset(&cube, 0, sizeof(cube));
    memset(recv_cache, 0, sizeof(recv_cache));
    recv_count = 0;
    material = shadow = target = depth = 0;
    memset(&shades,0,sizeof shades);
    memset(&spot,0,sizeof spot);
    picture_program=0;
    picture_tried=false;
    savedCount = 0;
    lampCount = 0;
    entity_count=-1;
    memset(highlighted,0,sizeof highlighted);
    memset(slots,0,sizeof(slots));
    memset(requested,0,sizeof(requested));
    memset(ids,0,sizeof(ids));
    tint_count=0;
    staged=false;
    view_lens=0.f;
    for(int i=0;i<PROP_SLOTS*2;i++) overrides[i]=-1;
    wasMoving = false;
    filtering = 1.f;
}

static void joint_storage(int rows) {
    glGenTextures(1,&joint_map);
    glBindTexture(GL_TEXTURE_2D,joint_map);
    px_tex_storage_2d(GL_TEXTURE_2D,1,GL_RGBA32F,RIG_JOINTS*3,rows);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
}

// Only a game with crowds pays for the sheets.
static void sheet_storage(void) {
    if(sheets<=sheet_room) return;
    sheet_room=sheets;
    glActiveTexture(GL_TEXTURE0+JOINT_UNIT);
    glDeleteTextures(1,&joint_map);
    joint_storage(SHEET*(sheets+1));
    glActiveTexture(GL_TEXTURE0);
    rested=sheeted=0;
    poses_changed=true;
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
    build_program=build;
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
    prop_loc.tints = glGetUniformLocation(material,"tints");
    prop_loc.staged = glGetUniformLocation(material,"staged");
    prop_loc.stage = glGetUniformLocation(material,"look");
    prop_loc.light = glGetUniformLocation(material,"LIGHT");
    prop_loc.lights = glGetUniformLocation(material,"LIGHTS");
    prop_loc.overrides = glGetUniformLocation(material,"materialOverride");
    prop_loc.mat_baseFactor = glGetUniformLocation(material, "baseFactor");
    prop_loc.mat_surfaceFactor = glGetUniformLocation(material, "surfaceFactor");
    prop_loc.mat_emission = glGetUniformLocation(material, "emission");
    prop_loc.mat_biome = glGetUniformLocation(material, "biome");
    prop_loc.mat_connected = glGetUniformLocation(material, "connected");
    prop_loc.mat_worldEyeX = glGetUniformLocation(material, "worldEyeX");
    prop_loc.mat_cover = glGetUniformLocation(material, "cover");
    prop_loc.rig = glGetUniformLocation(material,"rig");
    prop_loc.sh_rig = glGetUniformLocation(shadow,"rig");
    prop_loc.gale = glGetUniformLocation(material,"gale");
    prop_loc.sway = glGetUniformLocation(material,"sway");
    prop_loc.sh_gale = glGetUniformLocation(shadow,"gale");
    prop_loc.sh_sway = glGetUniformLocation(shadow,"sway");
    glUseProgram(material);
    glUniform1i(glGetUniformLocation(material,"joints"),JOINT_UNIT);
    glUseProgram(shadow);
    glUniform1i(glGetUniformLocation(shadow,"joints"),JOINT_UNIT);
    glUseProgram(0);
    joint_storage(PROP_LIMIT+PROP_SLOTS);
    prop_loc.sh_omit = glGetUniformLocation(shadow, "omit");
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
    glUniform1f(prop_loc.sh_alphaFactor, assets[0].parts[0].factors[3]);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, assets[0].parts[0].maps[0]);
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
    GLuint buffers[]={a->mesh.vertices,a->mesh.elements,a->mesh.matrices,a->mesh.skin,a->thin};
    glDeleteBuffers(5,buffers);
    glDeleteVertexArrays(1,&a->mesh.array);
    glDeleteTextures(1,&a->picture);
    // Parts may share a map. GL ignores a name that is already gone.
    for(int i=0;i<a->part_count;i++) glDeleteTextures(4,a->parts[i].maps);
    free(a->rig.frames);
    free(a->rig.crowd);
    *a=(Asset){0};
}

// One synchronous Blood transaction per GL context. No frame is drawn until
// all geometry, maps and the project manifest are ready. Abort needs no disk IO.
static unsigned asset_changes;   // of what the slots hold, see soils.h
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
    if(commit) { rested=sheeted=0; asset_changes++; }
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

static int upload(Asset *asset,Part *part,size_t budget,int i,const unsigned char *data,size_t size) {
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
    if(!i && p) for(size_t k=0;k<(size_t)w*h;k++) if((float)p[k*4+3]*part->factors[3]<.4f*255.f) { asset->holes|=1u<<(part-asset->parts); break; }
    glBindTexture(GL_TEXTURE_2D,part->maps[i]);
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
    Asset next={.radius=radius,.floats=nv,.part_count=1};
    Part *part=&next.parts[0];
    part->count=(GLsizei)nt;
    memcpy(part->factors,factors,sizeof(part->factors));
    bool ok=geometry_upload(&next.mesh,v,nv,tri,nt);
    if(ok) picture_bounds(&next,v,nv);
    if(ok) {
        size_t budget=available_maps(slot);
        glGenTextures(4,part->maps);
        ok=!upload(&next,part,budget,0,albedo,a) && !upload(&next,part,budget,1,normal,b)
           && !upload(&next,part,budget,2,orm,c) && !upload(&next,part,budget,3,emissive,d);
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
    asset_changes++;
    savedCount=0;
    if (slot==0 && first) prop_warmup();
    return 0;
}

static Asset *fresh(int slot);
/// Which parts of the model that was last given to this slot are pictures with holes.
int px_prop_holes(int slot) { const Asset *a=fresh(slot); return a?(int)a->holes:0; }
static Asset *fresh(int slot) {
    asset_changes++;
    if((unsigned)slot>=PROP_SLOTS) return NULL;
    Asset *a=staging && pending[slot].mesh.count?&pending[slot]:&assets[slot];
    return a->mesh.count?a:NULL;
}

int px_prop_part(int slot,int index,int first,int count,
                 const unsigned char *albedo,size_t a,const unsigned char *normal,size_t b,
                 const unsigned char *orm,size_t c,const unsigned char *emissive,size_t d,
                 const float *factors,size_t nf,const int *same,size_t ng) {
    Asset *asset=fresh(slot);
    if(!asset || nf!=11 || !factors || ng!=4 || !same || first<0 || count<3 || count%3 ||
       first>asset->mesh.count-count) return -1;
    // Part 0 is the material of px_prop. It only learns its range here.
    if(index==0) { asset->parts[0].first=(size_t)first; asset->parts[0].count=count; return 0; }
    if(index!=asset->part_count || index>=PART_MAX) return -1;
    for(int i=0;i<4;i++) if(same[i]<-1 || same[i]>=index) return -1;
    Part *part=&asset->parts[asset->part_count++];
    *part=(Part){.first=(size_t)first,.count=count};
    memcpy(part->factors,factors,sizeof part->factors);
    size_t budget=available_maps(slot);
    const unsigned char *data[]={albedo,normal,orm,emissive};
    size_t size[]={a,b,c,d};
    for(int i=0;i<4;i++) {
        if(same[i]>=0) { part->maps[i]=asset->parts[same[i]].maps[i]; continue; }
        glGenTextures(1,&part->maps[i]);
        if(upload(asset,part,budget,i,data[i],size[i])) return -1;
    }
    return 0;
}

// Check everything the shader would index blindly.
static bool rig_valid(int joints,const unsigned char *binding,size_t nb,const float *frames,size_t nf,
                      const int *takes,size_t nt,const float *strides,size_t ns) {
    if(joints<1 || joints>RIG_JOINTS || !binding || !frames || !takes || !strides || nt!=RIG_TAKES*4 || ns!=RIG_TAKES) return false;
    size_t size=(size_t)joints*12;
    if(!nf || nf%size || nf>(size_t)16*1024*1024 || nb%20) return false;
    for(size_t i=0;i<nb;i+=20) for(int k=0;k<4;k++) if(binding[i+k]>=joints) return false;
    for(size_t i=0;i<nf;i++) if(!isfinite(frames[i])) return false;
    int samples=(int)(nf/size);
    for(int i=0;i<RIG_TAKES;i++) {
        const int *t=takes+i*4;
        if(t[0]<0 || t[1]<1 || t[1]>=samples || t[0]>=samples-t[1] || t[2]<1 || (unsigned)t[3]>TAKE_STRIDE) return false;
        if(!isfinite(strides[i]) || strides[i]<0 || (t[3]==TAKE_STRIDE && strides[i]<=0)) return false;
    }
    return true;
}

int px_skin(int slot,int joints,int shown,const float *bind,size_t nv,const unsigned char *binding,size_t nb,
            const float *frames,size_t nf,const int *takes,size_t nt,const float *strides,size_t ns) {
    Asset *a=fresh(slot);
    if(!a || a->rig.frames || !bind || a->floats!=nv || shown<1 || shown>8 ||
       !rig_valid(joints,binding,nb,frames,nf,takes,nt,strides,ns)) return -1;
    float *copy=malloc(nf*sizeof(float));
    if(!copy) return -1;
    if(!geometry_skin(&a->mesh,bind,nv,binding,nb)) { free(copy); return -1; }
    memcpy(copy,frames,nf*sizeof(float));
    a->rig=(Rig){.joints=joints,.samples=(int)(nf/((size_t)joints*12)),.frames=copy};
    for(int i=0;i<RIG_TAKES;i++) a->rig.takes[i]=(Take){takes[i*4],takes[i*4+1],takes[i*4+2],takes[i*4+3],strides[i]};
    a->preview=(Preview){.shown=shown,.playing=-1};
    rested=sheeted=0;
    poses_changed=true;
    return 0;
}

// Preview settings belong to the uploaded asset. A failed staged import
// preserves both the current pose and its playback controls.
int prop_clip(int slot,bool *frozen) {
    if((unsigned)slot>=PROP_SLOTS || !assets[slot].rig.frames) return -1;
    *frozen=assets[slot].preview.frozen;
    return assets[slot].preview.clip;
}
void prop_control(int slot,bool pause) {
    if((unsigned)slot>=PROP_SLOTS || !assets[slot].rig.frames) return;
    Preview *p=&assets[slot].preview;
    if(pause) p->frozen=!p->frozen;
    else { p->clip=(p->clip+1)%p->shown; p->frozen=false; }
}
int px_preview(int tick) {
    if(tick<0) return -1;
    for(int slot=0;slot<PROP_SLOTS;slot++) {
        Preview *p=&assets[slot].preview;
        if(!assets[slot].rig.frames) continue;
        int last=p->last;
        p->last=tick;
        if(p->frozen) continue;
        if(p->clip!=p->playing) { p->playing=p->clip; p->ticks=0; }
        else if(tick>last) p->ticks+=tick-last;
        else continue;
        poses_changed=true;
    }
    return 0;
}

// Pose every skinned object in slot order, the order draw_models packs them.
// Returns whether anything moved, so still scenes keep their shadow map.
static bool pose_objects(const float *models,size_t count) {
    static float rows[PROP_LIMIT*RIG_JOINTS*12];
    if(!height_count) for(size_t i=0;i<count;i++) for(int k=0;k<cast.count;k++)
        if(cast.list[k].id==ids[i]) cast.list[k].height=models[i*16+5];
    int row=0;
    bool any=false;
    glActiveTexture(GL_TEXTURE0+JOINT_UNIT);
    glBindTexture(GL_TEXTURE_2D,joint_map);
    for(int slot=0;slot<PROP_SLOTS;slot++) {
        const Asset *a=&assets[slot];
        if(!a->rig.frames) continue;
        size_t size=(size_t)a->rig.joints*12;
        int used=0;
        joint_rows[slot]=row;
        for(size_t i=0;i<count;i++) {
            if(requested[i]!=slot) continue;
            float *out=rows+size*used++;
            const Performer *p=posing?cast_find(&cast,ids[i],(int)i):NULL;
            const float *own=p?figure_pose(ids[i],a->rig.joints):NULL;
            if(own) memcpy(out,own,size*sizeof(float));
            else if(p && p->slot==slot) actor_pose(p,&a->rig,out);
            else if(used>1 && !posing) memcpy(out,rows,size*sizeof(float));
            else {
                const Preview *v=&a->preview;
                bool playing=!posing && v->playing>=0;
                int take=playing?v->playing:CLIP_IDLE,ticks=a->rig.takes[take].ticks;
                rig_sample(&a->rig,take,playing?(double)(v->ticks%ticks)/ticks:0.,out);
            }
        }
        if(!used) continue;
        glTexSubImage2D(GL_TEXTURE_2D,0,0,row,a->rig.joints*3,used,GL_RGBA,GL_FLOAT,rows);
        row+=used;
        any=true;
    }
    glActiveTexture(GL_TEXTURE0);
    return any;
}

// An extra row of a figure stands at rest, in the rows behind the placements.
static void rest_extras(void) {
    static float rest[RIG_JOINTS*12];
    for(int slot=0;slot<PROP_SLOTS;slot++) {
        const Rig *rig=&assets[slot].rig;
        if(!(extra_slots&~rested&1u<<slot) || !rig->frames) continue;
        rig_sample(rig,CLIP_IDLE,0.,rest);
        glActiveTexture(GL_TEXTURE0+JOINT_UNIT);
        glBindTexture(GL_TEXTURE_2D,joint_map);
        glTexSubImage2D(GL_TEXTURE_2D,0,0,PROP_LIMIT+slot,rig->joints*3,1,GL_RGBA,GL_FLOAT,rest);
        glActiveTexture(GL_TEXTURE0);
        rested|=1u<<slot;
    }
}

static void fill_sheets(void) {
    static float poses[SHEET*RIG_JOINTS*12];
    for(int slot=0;slot<PROP_SLOTS;slot++) {
        const Rig *rig=&assets[slot].rig;
        if(!sheet_at[slot] || sheeted&1u<<slot || !rig->frames) continue;
        for(int i=0;i<SHEET;i++) sheet_pose(rig,i,poses+(size_t)i*rig->joints*12);
        glActiveTexture(GL_TEXTURE0+JOINT_UNIT);
        glBindTexture(GL_TEXTURE_2D,joint_map);
        glTexSubImage2D(GL_TEXTURE_2D,0,0,sheet_at[slot],rig->joints*3,SHEET,GL_RGBA,GL_FLOAT,poses);
        glActiveTexture(GL_TEXTURE0);
        sheeted|=1u<<slot;
        savedCount=0;
    }
}

int px_cube(const float *vertices,size_t nv,const unsigned *indices,size_t ni) {
    return geometry_upload(&cube,vertices,nv,indices,ni)?0:-1;
}

// Preserve the layout indices for the editor while drawing each model in one batch.
// The selector never allocates more than one additional map. On failure
// leave the original lamp lit and let the caller explain the fallback.
int px_play_spot(const float *v,size_t n,int slot,int bearer) {
    if(!v || n!=32 || slot<0 || slot>lamp_total ||
       (slot && (bearer<0 || bearer>=entity_count)) || prop_loc.sh_omit<0) return 0;
    for(size_t i=0;i<n;i++) if(!isfinite(v[i])) return 0;
    if(!spot.size) {
        if(glGetUniformLocation(material,"spotSlot")<0) return 0;
        GLint draw,read,texture;
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&draw);
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING,&read);
        glGetIntegerv(GL_TEXTURE_BINDING_2D,&texture);
        int side=resolution>=2048?1024:512;
        glGenTextures(1,&spot.map);
        glBindTexture(GL_TEXTURE_2D,spot.map);
        px_tex_storage_2d(GL_TEXTURE_2D,1,GL_DEPTH_COMPONENT24,side,side);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_MODE,GL_COMPARE_REF_TO_TEXTURE);
        glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_FUNC,GL_LEQUAL);
        glGenFramebuffers(1,&spot.frame);
        glBindFramebuffer(GL_FRAMEBUFFER,spot.frame);
        glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,spot.map,0);
        glDrawBuffer(GL_NONE);
        glReadBuffer(GL_NONE);
        bool ok=glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE;
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER,draw);
        glBindFramebuffer(GL_READ_FRAMEBUFFER,read);
        glBindTexture(GL_TEXTURE_2D,texture);
        if(glGetError()!=GL_NO_ERROR || !ok) {
            glDeleteFramebuffers(1,&spot.frame);
            glDeleteTextures(1,&spot.map);
            memset(&spot,0,sizeof spot);
            return 0;
        }
        spot.size=side;
    }
    if(slot && (!spot.cast || spot.bearer!=bearer || memcmp(v,spot.space,sizeof spot.space))) savedCount=0;
    spot.slot=slot;
    spot.bearer=bearer;
    memcpy(spot.space,v,sizeof spot.space);
    return spot.size;
}
int px_spot_draws(void) { return spot.draws; }

// Without values only the answer: how many lamps may have shadows now.
int px_play_shades(const float *v,size_t n) {
    if(n && (n!=SHADES*SHADE_ROW || !v)) return -1;
    for(size_t i=0;i<n;i++) if(!isfinite(v[i])) return -1;
    shades.on=n>0;
    if(n) memcpy(shades.rows,v,sizeof shades.rows);
    if(!staged || stage[43]<=0.f || shades.failed) return 0;
    return resolution>=2048?SHADES:resolution>1024?SHADES/2:0;
}

static bool shade_storage(void) {
    if(shades.map) return true;
    if(shades.failed) return false;
    shades.side=resolution>=2048?512:256;
    glGenTextures(1,&shades.map);
    glActiveTexture(GL_TEXTURE0+SHADE_UNIT);
    glBindTexture(GL_TEXTURE_2D,shades.map);
    px_tex_storage_2d(GL_TEXTURE_2D,1,GL_DEPTH_COMPONENT24,shades.side*6,shades.side*SHADES);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_MODE,GL_COMPARE_REF_TO_TEXTURE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_COMPARE_FUNC,GL_LEQUAL);
    glActiveTexture(GL_TEXTURE0);
    glGenFramebuffers(1,&shades.frame);
    glBindFramebuffer(GL_FRAMEBUFFER,shades.frame);
    glFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_ATTACHMENT,GL_TEXTURE_2D,shades.map,0);
    glDrawBuffer(GL_NONE);
    glReadBuffer(GL_NONE);
    if(glCheckFramebufferStatus(GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE && glGetError()==GL_NO_ERROR) return true;
    glDeleteFramebuffers(1,&shades.frame);
    glDeleteTextures(1,&shades.map);
    shades.map=shades.frame=0;
    shades.failed=true;
    return false;
}

// The sides of a lamp that a model stands in, one bit each. What holds the
// lamp inside itself, as a lantern does, throws no shadow.
static unsigned lit_sides(const Asset *a,const float *m,const float *row) {
    const float *lamp=row+4,*way=row+104,reach=row[3],edge=row[7];
    float d[3],mid[3],size=0.f,gap=0.f;
    bool inside=true;
    for(int k=0;k<3;k++) d[k]=lamp[k]-m[12+k];
    for(int k=0;k<3;k++) {
        const float *c=m+4*k;
        float l=c[0]*c[0]+c[1]*c[1]+c[2]*c[2],wide=a->high[k]-a->low[k],room=.08f*wide+1e-4f;
        float at=l>0.f?(c[0]*d[0]+c[1]*d[1]+c[2]*d[2])/l:INFINITY;
        if(at<a->low[k]-room || at>a->high[k]+room) inside=false;
        size=fmaxf(size,l);
        gap+=wide*wide;
    }
    if(inside) return 0;
    float r=.5f*sqrtf(gap*size)*1.15f,far=0.f;
    for(int k=0;k<3;k++) {
        mid[k]=-d[k];
        for(int j=0;j<3;j++) mid[k]+=m[4*j+k]*.5f*(a->low[j]+a->high[j]);
        far+=mid[k]*mid[k];
    }
    if(sqrtf(far)>reach+r) return 0;
    if(edge>0.f) { // a cone needs only what stands in it
        float along=mid[0]*way[0]+mid[1]*way[1]+mid[2]*way[2],off=sqrtf(fmaxf(0.f,far-along*along));
        if(off*edge-along*sqrtf(fmaxf(0.f,1.f-edge*edge))>r) return 0;
    }
    unsigned sides=0;
    for(int k=0;k<6;k++) {
        int f=k/2;
        float ahead=k&1?-mid[f]:mid[f];
        if(ahead>-r && fabsf(mid[(f+1)%3])-ahead<r*1.45f && fabsf(mid[(f+2)%3])-ahead<r*1.45f) sides|=1u<<k;
    }
    return sides;
}

static unsigned long long mixed(unsigned long long h,const void *data,size_t n) {
    for(const unsigned char *p=data,*end=p+n;p<end;p+=4) {
        unsigned w;
        memcpy(&w,p,4);
        h=(h^w)*0x100000001b3ull;
        h^=h>>29;
    }
    return h;
}

// Models of one lamp. Draws the sides in `draw`. Without any it fills `sums`
// with what each side would show, as a number, or 0 when somebody in it moves.
static void shade_models(const float *models,size_t count,const float *row,int layer,bool posed,unsigned draw,unsigned long long *sums) {
    static float near[(PROP_LIMIT+EXTRA_LIMIT)*16];
    unsigned moving=0;
    if(!draw) for(int k=0;k<6;k++) sums[k]=0xcbf29ce484222325ull;
    for(int slot=0;slot<PROP_SLOTS;slot++) {
        const Asset *a=&assets[slot];
        if(!a->mesh.count) continue;
        bool bones=a->rig.frames!=NULL;
        int used=0,last=0,level=THINS; // the finest list that anybody here needs
        unsigned sides=0;
        for(size_t i=0;i<count+extra_count;i++) {
            bool extra=i>=count;
            if((extra?extras[i-count].slot:(int)slots[i])!=slot) continue;
            const float *m=extra?extras[i-count].matrix:models+i*16;
            unsigned own=lit_sides(a,m,row);
            if(!draw) {
                if(bones && posed) moving|=own;
                unsigned place[2]={(unsigned)slot,(unsigned)i*4+(unsigned)level_of(a,count,i)};
                for(int k=0;k<6;k++) if(own&1u<<k) sums[k]=mixed(mixed(sums[k],place,sizeof place),m,16*sizeof *m);
                continue;
            }
            own&=draw;
            sides|=own;
            // The rows of a rig belong to places in this list, so one that is
            // left out stays as a point.
            if(own) memcpy(near+16*used,m,16*sizeof *m);
            else if(bones && !extra) memset(near+16*used,0,16*sizeof *m);
            else continue;
            used++;
            if(own) { int l=level_of(a,count,i); last=used; if(l<level) level=l; }
        }
        if(!last) continue;
        glUniform1i(prop_loc.sh_rig,bones?joint_rows[slot]:-1);
        if(bones) { glActiveTexture(GL_TEXTURE0+JOINT_UNIT); glBindTexture(GL_TEXTURE_2D,joint_map); }
        if(!geometry_place(&assets[slot].mesh,near,last)) continue;
        if(level) draw_list(a,level);
        glActiveTexture(GL_TEXTURE3);
        for(int side=0;side<6;side++) if(sides&1u<<side) {
            glViewport(side*shades.side,layer*shades.side,shades.side,shades.side);
            glUniformMatrix4fv(prop_loc.sh_lightSpace,1,GL_FALSE,row+8+16*side);
            for(int k=0;k<a->part_count;k++) {
                const Part *part=&a->parts[k];
                glUniform1f(prop_loc.sh_alphaFactor,part->factors[3]);
                glBindTexture(GL_TEXTURE_2D,part->maps[0]);
                draw_part(a,k,level,last);
            }
        }
        if(level) draw_list(a,0);
        glActiveTexture(GL_TEXTURE0);
    }
    if(!draw) for(int k=0;k<6;k++) sums[k]=moving&1u<<k?0:sums[k]|1;
}

static void cast_shades(const float *models,size_t count,bool posed) {
    if(!shades.on) return;
    GLint fbo,viewport[4];
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING,&fbo);
    glGetIntegerv(GL_VIEWPORT,viewport);
    if(!shade_storage()) { shades.on=false; glBindFramebuffer(GL_FRAMEBUFFER,fbo); return; }
    bool open=false;
    for(int i=0;i<SHADES;i++) {
        const float *row=shades.rows+i*SHADE_ROW;
        if(row[0]<=0.f) continue;
        unsigned long long sums[6];
        unsigned stale=0;
        shade_models(models,count,row,i,posed,0,sums);
        bool same=!memcmp(row+4,shades.drawn[i],sizeof shades.drawn[i]);
        for(int k=0;k<6;k++) if(!same || !sums[k] || sums[k]!=shades.sum[i][k]) stale|=1u<<k;
        if(!stale) continue;
        memcpy(shades.sum[i],sums,sizeof sums);
        memcpy(shades.drawn[i],row+4,sizeof shades.drawn[i]);
        if(!open) {
            open=true;
            glBindFramebuffer(GL_FRAMEBUFFER,shades.frame);
            glEnable(GL_DEPTH_TEST);
            glEnable(GL_POLYGON_OFFSET_FILL);
            glPolygonOffset(1.5f,2.f);
            glUseProgram(shadow);
            glUniform1i(prop_loc.sh_textured,1);
            glUniform1i(prop_loc.sh_omit,0);
        }
        glEnable(GL_SCISSOR_TEST);
        for(int k=0;k<6;k++) if(stale&1u<<k) {
            glScissor(k*shades.side,i*shades.side,shades.side,shades.side);
            glClear(GL_DEPTH_BUFFER_BIT);
        }
        glDisable(GL_SCISSOR_TEST);
        shade_models(models,count,row,i,posed,stale,NULL);
    }
    if(open) {
        glUniform1i(prop_loc.sh_rig,-1);
        glUniform1i(prop_loc.sh_textured,0);
        glDisable(GL_POLYGON_OFFSET_FILL);
        glDisable(GL_DEPTH_TEST);
    }
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glViewport(viewport[0],viewport[1],viewport[2],viewport[3]);
}

// Puts the rows of a slot in the order of their lists. A placement gets its pose and
// colour into its bottom row like an extra one, since its number changes.
static float *sort_rows(float *rows,const unsigned char *which,int used,int placed,const GLuint *dye,int first,int each[THINS+1]) {
    static float sorted[(PROP_LIMIT+EXTRA_LIMIT)*16];
    for(int i=0;i<used;i++) if(which[i]!=HIDDEN_ROW) each[which[i]]++;
    if(each[0]==used) return rows;
    for(int i=0;i<placed;i++) {
        rows[16*i+3]=(float)(dye[i]&0xffffffu)+1.f;
        rows[16*i+7]=(float)(dye[i]>>24);
        rows[16*i+11]=(float)(first+i);
    }
    int n=0;
    for(int level=0;level<=THINS;level++) for(int i=0;i<used;i++)
        if(which[i]==level) memcpy(sorted+16*n++,rows+16*i,16*sizeof *rows);
    return sorted;
}

static void draw_models(const float *models,size_t count,int selected,bool depth_pass,bool local){
    if(!depth_pass) shown[0]=shown[1]=shown[2]=0;
    for(unsigned slot=0;slot<PROP_SLOTS;slot++){
        static float transforms[(PROP_LIMIT+EXTRA_LIMIT)*16];
        // gl_InstanceID is local to this slot. Repack the editor selection
        // with the matrices, keeping a single instanced draw per mesh.
        _Static_assert(PROP_LIMIT==128,"one uvec4 selection mask");
        GLuint active[4]={0},dye[PROP_LIMIT];
        static unsigned char which[PROP_LIMIT+EXTRA_LIMIT];
        // The one with a lamp is left out by its number, and Studio marks by it.
        const bool whole=local || selected>=0;
        int used=0,omit=0;
        for(size_t i=0;i<count;i++){
            if(slots[i]!=slot) continue;
            if(local && (int)i==spot.bearer) omit=used+1;
            if(selected==(int)i || (selected>=0 && highlighted[i])) active[used/32]|=1u<<(used%32);
            memcpy(transforms+used*16,models+i*16,16*sizeof(float));
            dye[used]=i<tint_count?tints[i]:0xffffffu;
            bool hidden=!whole && level_count==count+extra_count && levels[i]==HIDDEN_ROW;
            which[used]=hidden?HIDDEN_ROW:whole?0:(unsigned char)level_of(&assets[slot],count,i);
            used++;
        }
        const int placed=used;
        if(extra_slots&1u<<slot) for(size_t i=0;i<extra_count;i++)
            if(extras[i].slot==(int)slot) {
                which[used]=whole?0:(unsigned char)level_of(&assets[slot],count,count+i);
                memcpy(transforms+16*used++,extras[i].matrix,sizeof extras[i].matrix);
            }
        if(!used || (used==1 && omit)) continue;
        if(depth_pass) glUniform1i(prop_loc.sh_omit,omit);
        const Asset *a=&assets[slot];
        glUniform1i(depth_pass?prop_loc.sh_rig:prop_loc.rig,a->rig.frames?joint_rows[slot]:-1);
        glUniform1f(depth_pass?prop_loc.sh_sway:prop_loc.sway,view_lens>0.f && !a->rig.frames?sways[slot]:0.f);
        if(a->rig.frames) { glActiveTexture(GL_TEXTURE0+JOINT_UNIT); glBindTexture(GL_TEXTURE_2D,joint_map); }
        if(!depth_pass) {
            glUniform2f(prop_loc.overrides,overrides[slot*2]*.1f,overrides[slot*2+1]*.1f);
            glUniform4uiv(prop_loc.mat_selected,1,active);
            for(int i=placed;i&3;i++) dye[i]=0xffffffu;
            if(placed) glUniform4uiv(prop_loc.tints,(placed+3)/4,dye);
        }
        int each[THINS+1]={0};
        const float *rows=sort_rows(transforms,which,used,placed,dye,a->rig.frames?joint_rows[slot]:0,each);
        int visible=0;
        for(int level=0;level<=THINS;level++) visible+=each[level];
        if(!visible || !geometry_place(&assets[slot].mesh,rows,visible)) continue;
        if(!depth_pass) shown[2]+=(unsigned)(a->mesh.count/3)*(unsigned)visible;
        for(int level=0,from=0;level<=THINS;from+=each[level++]) if(each[level]) {
        if(from) geometry_from(&a->mesh,(size_t)from);
        if(level) draw_list(a,level);
        for(int k=0;k<a->part_count;k++) {
            const int corners=level?a->ranges[level-1][k].count:a->parts[k].count;
            if(!corners) continue;
            if(!depth_pass) { shown[0]+=(unsigned)(corners/3)*(unsigned)each[level]; shown[1]++; }
            const Part *part=&a->parts[k];
            const float *f=part->factors;
            if(depth_pass) glUniform1f(prop_loc.sh_alphaFactor,f[3]);
            else {
                glUniform4fv(prop_loc.mat_baseFactor,1,f);
                glUniform4fv(prop_loc.mat_surfaceFactor,1,f+4);
                glUniform3fv(prop_loc.mat_emission,1,f+8);
            }
            for(int m=0;m<(depth_pass?1:4);m++){
                glActiveTexture(m==3?GL_TEXTURE8:GL_TEXTURE3+m);
                glBindTexture(GL_TEXTURE_2D,part->maps[m]);
            }
            draw_part(a,k,level,each[level]);
            if(local) spot.draws++;
        }
        }
        if(each[0]!=used) { geometry_from(&a->mesh,0); draw_list(a,0); }
        glActiveTexture(GL_TEXTURE0);
    }
    glUniform1i(depth_pass?prop_loc.sh_rig:prop_loc.rig,-1);
    glUniform1f(depth_pass?prop_loc.sh_sway:prop_loc.sway,0.f);
}

int prop_draw(const float *eye,const float *models,size_t n,float sun,
              float aspect,int selected,int wire,float seconds,
              const float *motion,size_t nm,const int *groups,bool track) {
    if(!n && !nm) return 0;
    if(n%16 || n>PROP_LIMIT*16 || !assets[0].mesh.count) return -1;
    float s=sinf(eye[3]),c=cosf(eye[3]),p=sinf(eye[4]),q=cosf(eye[4]);
    float basis[]={c,0,s,-p*s,q,p*c,s*q,p,-c*q};
    // prop.vert divides by the editor's .59. Scale the screen axes to match.
    if(view_lens>0.f) for(int i=0;i<6;i++) basis[i]*=.59f/view_lens;
    glUseProgram(material);
    prop_receiver(material);
    glUniformMatrix3fv(prop_loc.mat_basis,1,GL_FALSE,basis);
    glUniform3fv(prop_loc.mat_eye,1,eye);
    glUniform1f(prop_loc.mat_aspect,aspect);
    glUniform1f(prop_loc.mat_seconds,seconds);
    glUniform2f(prop_loc.gale,gale[0],gale[1]);
    if(view_lens>0.f) glUniform3fv(prop_loc.mat_sun,1,view_sun);
    else glUniform3f(prop_loc.mat_sun,.247f, .025f+.30f*sun+1.40f*sun*sun*sun,-1.f);
    if(prop_loc.mat_biome>=0) glUniform1i(prop_loc.mat_biome,atmo_biome);
    if(prop_loc.mat_connected>=0) glUniform1i(prop_loc.mat_connected,atmo_connected);
    if(prop_loc.mat_worldEyeX>=0) glUniform1f(prop_loc.mat_worldEyeX,atmo_worldEyeX);
    if(prop_loc.mat_cover>=0) glUniform1f(prop_loc.mat_cover,atmo_cover);
    glUniform1i(prop_loc.staged,staged);
    if(staged) {
        glUniform4fv(prop_loc.stage,24,stage);
        glUniform1i(prop_loc.lights,lamp_total);
        if(lamp_total) glUniform4fv(prop_loc.light,lamp_total*3,lamp_rows);
    }
    glEnable(GL_DEPTH_TEST);
    if(wire) glPolygonMode(GL_FRONT_AND_BACK,GL_LINE);
    glUniform1i(prop_loc.mat_kind,0);
    glUniform1i(prop_loc.mat_tag,0);
    draw_models(models,n/16,selected,false,false);
    glUniform4uiv(prop_loc.mat_selected,1,(const GLuint[4]){0});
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
    static size_t posed;
    sheet_storage();
    bool acted=(poses_changed || !savedCount || posed!=count || memcmp(slots,requested,count)) && pose_objects(batch+16,count);
    if(acted) savedCount=0;
    poses_changed=false;
    posed=count;
    if(extra_slots&~rested) { rest_extras(); savedCount=0; }
    fill_sheets();
    if(extras_changed) savedCount=0;
    if(blown && view_lens>0.f) for(size_t i=0;i<count+extra_count;i++)
        if(sways[i<count?requested[i]:extras[i-count].slot]>0.f) { savedCount=0; break; }
    blown=false;
    extras_changed=false;
    if(!memcmp(slots,requested,count) && nm==0 && !wasMoving && n==savedCount && memcmp(batch,saved,n*sizeof(float))==0) {
        cast_shades(batch+16,count,acted);
        return glGetError()==GL_NO_ERROR?0:-1;
    }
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
    glUniform2f(prop_loc.sh_gale,floorf(gale[0]*WIND_STEPS)/WIND_STEPS,gale[1]);
    glUniform1i(prop_loc.sh_textured,1);
    draw_models(batch+16,n/16-1,-1,true,false);
    glUniform1i(prop_loc.sh_textured,0);
    if(nm) geometry_draw(&cube,motion,(GLsizei)(nm/16));
    spot.cast=spot.slot>0;
    if(spot.cast) {
        glBindFramebuffer(GL_FRAMEBUFFER,spot.frame);
        glViewport(0,0,spot.size,spot.size);
        glClear(GL_DEPTH_BUFFER_BIT);
        glPolygonOffset(1.5f,2.f);
        glUniformMatrix4fv(prop_loc.sh_lightSpace,1,GL_FALSE,spot.space+16);
        glUniform1i(prop_loc.sh_textured,1);
        draw_models(batch+16,count,-1,true,true);
        glUniform1i(prop_loc.sh_omit,0);
        glUniform1i(prop_loc.sh_textured,0);
    }
    glDisable(GL_POLYGON_OFFSET_FILL);
    glDisable(GL_DEPTH_TEST);
    glBindFramebuffer(GL_FRAMEBUFFER,fbo);
    glViewport(viewport[0],viewport[1],viewport[2],viewport[3]);
    cast_shades(batch+16,count,acted);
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

#include "soils.h"
void prop_receiver(GLuint id) {
    ReceiverCache *r = find_receiver(id);
    if (!r) return;
    if(r->soils>=0) soil_light(id,r->soils);
    if(r->spotSlot>=0) {
        glUniform1i(r->spotSlot,spot.slot);
        glUniform1i(r->spotDepth,spot.slot?15:6);
        if(spot.slot) {
            glUniformMatrix4fv(r->spotSpace,1,GL_FALSE,spot.space);
            glActiveTexture(GL_TEXTURE15);
            glBindTexture(GL_TEXTURE_2D,spot.map);
            glActiveTexture(GL_TEXTURE0);
        }
    }
    if(r->shades>=0) {
        float rows[SHADES*4]={0};
        if(shades.on) for(int i=0;i<SHADES;i++) memcpy(rows+4*i,shades.rows+i*SHADE_ROW,4*sizeof *rows);
        glUniform4fv(r->shades,SHADES,rows);
        glUniform1i(r->lampDepth,SHADE_UNIT);
        if(shades.on) {
            glActiveTexture(GL_TEXTURE0+SHADE_UNIT);
            glBindTexture(GL_TEXTURE_2D,shades.map);
            glActiveTexture(GL_TEXTURE0);
        }
    }
    if (r->bulbCount >= 0) glUniform1i(r->bulbCount,lights);
    if(lights) {
        if (r->bulbs >= 0) glUniform4fv(r->bulbs,lights,sources);
        if (r->sweep >= 0) glUniform3fv(r->sweep,1,sweep);
    }
    if(r->lampCount>=0) glUniform1i(r->lampCount,savedCount?lampCount:0);
    regions_shade(r->landOn,r->landLights,r->land);
    if(!savedCount) return;
    if(lampCount && r->lampCenters>=0) glUniform3fv(r->lampCenters,lampCount,lampCenters);
    glActiveTexture(GL_TEXTURE6);
    glBindTexture(GL_TEXTURE_2D,depth);
    glActiveTexture(GL_TEXTURE0);
    if (r->lightSpace >= 0) glUniformMatrix4fv(r->lightSpace,1,GL_FALSE,saved);
    if (r->propCount >= 0) glUniform1i(r->propCount,(GLint)(savedCount/16-1));
    if (r->footprints >= 0) glUniform4fv(r->footprints,(GLsizei)(savedCount/16-1),footprints);
}
