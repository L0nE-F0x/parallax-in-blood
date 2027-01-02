// Exercise the exact native import path without an OpenGL context.
// Compile this translation unit alone with -ffunction-sections -fdata-sections
// and link with -Wl,--gc-sections -lSDL3 -lm to omit all GL functions.
#include "../graphics/gl_api.h"
// Only the optional geometry path uses these test calls. Simulate a driver
// rejecting a new buffer without needing a live OpenGL context.
static GLuint generated,deleted,bound;
static GLenum failure;
static GLenum mock_error(void) { GLenum result=failure; failure=GL_NO_ERROR; return result; }
static void APIENTRY make_buffer(GLsizei n,GLuint *id) { if(n==1) *id=++generated; }
static void APIENTRY drop_buffer(GLsizei n,const GLuint *id) { if(n==1) deleted=*id; }
static void APIENTRY bind_buffer(GLenum target,GLuint id) { if(target==GL_ARRAY_BUFFER) bound=id; }
static void APIENTRY give_buffer(GLenum target,GLsizeiptr n,const void *data,GLenum mode) {
    if(target!=GL_ARRAY_BUFFER || !bound || !n || !data || mode!=GL_STATIC_DRAW) failure=GL_INVALID_OPERATION;
}
PxGL px_gl={.GenBuffers=make_buffer,.DeleteBuffers=drop_buffer,.BindBuffer=bind_buffer,.BufferData=give_buffer};
#define glGetError mock_error
#include "../graphics/material.c"

// Single unfiltered RGBA row. Non-opaque first pixel detects premultiplication.
static const unsigned char png[]={
    137, 80, 78, 71, 13, 10, 26, 10,  0,  0,  0, 13, 73, 72,
     68, 82,  0,  0,  0,  2,  0,  0,  0,  1,  8,  6,  0,  0,
      0,244, 34,127,138,  0,  0,  0, 17, 73, 68, 65, 84,120,
    156, 99, 16,223,241, 76,254,173, 85,244,127,  0, 17,223,
      4, 86,178, 10, 84,181,  0,  0,  0,  0, 73, 69, 78, 68,
    174, 66, 96,130
};

// Baseline 1x1 grayscale JPEG. One all-zero block with one-bit Huffman
// codes for a zero DC difference and end-of-block should produce gray 128.
static const unsigned char jpeg[]={
    0xff,0xd8,
    0xff,0xdb,0,67,0,
    #define QROW 1,1,1,1,1,1,1,1
    QROW,QROW,QROW,QROW,QROW,QROW,QROW,QROW,
    #undef QROW
    0xff,0xc0,0,11,8,0,1,0,1,1,1,0x11,0,
    0xff,0xc4,0,38,
    0x00,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0, 0,
    0x10,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0, 0,
    0xff,0xda,0,8,1,1,0,0,63,0, 0x3f,0xff,0xd9
};

static bool rejected(const unsigned char *bytes,size_t count) {
    int w=0,h=0;
    unsigned char *pixels=decode(bytes,count,&w,&h);
    if (!pixels) return true;
    stbi_image_free(pixels);
    return false;
}

#define CHECK(test) do { if (!(test)) { fprintf(stderr,"Material test failed: %s\n",#test); return 1; } } while (0)
int main(void) {
    int w=0,h=0;
    const unsigned char row[]={23,184,230,31,237,58,91,255};
    const unsigned char gray[]={128,128,128,255};
    unsigned char *pixels=decode(png,sizeof(png),&w,&h);
    CHECK(pixels && w==2 && h==1 && !memcmp(pixels,row,sizeof(row)));
    stbi_image_free(pixels);
    pixels=decode(jpeg,sizeof(jpeg),&w,&h);
    CHECK(pixels && w==1 && h==1 && !memcmp(pixels,gray,sizeof(gray)));
    stbi_image_free(pixels);

    // Same block encoded as two progressive scans, DC followed by AC.
    const unsigned char tail[]={
        0xff,0xda,0,8,1,1,0,0,0,0,0x7f,
        0xff,0xda,0,8,1,1,0,1,63,0,0x7f,0xff,0xd9
    };
    enum { HEADER=sizeof(jpeg)-13 };
    unsigned char progressive[HEADER+sizeof(tail)];
    memcpy(progressive,jpeg,HEADER);
    progressive[72]=0xc2; // SOF2
    memcpy(progressive+HEADER,tail,sizeof(tail));
    pixels=decode(progressive,sizeof(progressive),&w,&h);
    CHECK(pixels && w==1 && h==1 && !memcmp(pixels,gray,sizeof(gray)));
    stbi_image_free(pixels);
    progressive[HEADER]=0xff;
    progressive[HEADER+1]=0xd9;
    CHECK(rejected(progressive,HEADER+2)); // EOI before image data

    CHECK(rejected(NULL,16) && rejected(png,0) && rejected(png,7));
    CHECK(rejected(png,64*1024*1024+1));
    for (size_t n=0;n<sizeof(png);n++) CHECK(rejected(png,n));
    for (size_t n=0;n<sizeof(jpeg);n++) CHECK(rejected(jpeg,n));
    unsigned char broken[sizeof(png)];
    memcpy(broken,png,sizeof(png));
    broken[59]^=1; // IDAT CRC, pixel bytes unchanged
    CHECK(rejected(broken,sizeof(broken)));
    memset(broken+33,0xff,4); // impossible IDAT length
    CHECK(rejected(broken,sizeof(broken)));

    // An EOI inside a metadata segment must not hide a missing outer EOI.
    unsigned char meta[sizeof(jpeg)+8]={0xff,0xd8,0xff,0xfe,0,4,0xff,0xd9};
    memcpy(meta+8,jpeg+2,sizeof(jpeg)-2);
    CHECK(!rejected(meta,sizeof(meta))); // two padding bytes after EOI
    CHECK(rejected(meta,sizeof(meta)-4));
    unsigned char scans[2+129*14+2]={0xff,0xd8};
    size_t end=2;
    for (int i=1;i<=129;i++) {
        // Test the framing pass alone with byte stuffing and restart markers.
        const unsigned char scan[]={0xff,0xda,0,8,1,1,0,0,63,0,0xff,0,0xff,0xd0};
        memcpy(scans+end,scan,sizeof(scan));
        end+=sizeof(scan);
        scans[end]=0xff;
        scans[end+1]=0xd9;
        CHECK(complete_jpeg(scans,end+2)==(i<=128));
    }
    CHECK(valid(8192,2048) && valid(4096,4096) && valid(1,8192));
    CHECK(!valid(8192,2049) && !valid(1,8193) && !valid(8193,1));
    CHECK(!valid(0,1) && !valid(1,-1));

    CHECK(map_bytes(1,1)==4 && map_bytes(1,4)==28 && map_bytes(7,3)==100);
    assets[7].texture_bytes=MAP_BUDGET-1;
    CHECK(available_maps(0)==1 && available_maps(7)==MAP_BUDGET);
    staging=complete_set=true;
    CHECK(available_maps(0)==MAP_BUDGET);
    pending[7].mesh.count=3;
    pending[7].texture_bytes=MAP_BUDGET;
    CHECK(available_maps(0)==0 && available_maps(7)==MAP_BUDGET);
    prop_close();
    int values[16]={-1,10,0,-1};
    int pairs[256];
    for(int i=0;i<128;i++) { pairs[i*2]=i%8; pairs[i*2+1]=i+1; }
    CHECK(px_entities(pairs,256,values,16)<0); // missing GPU meshes
    for(int i=0;i<8;i++) assets[i].mesh.count=3;
    CHECK(px_entities(pairs,256,values,16)==0);
    CHECK(prop_slot_at(127)==7 && prop_id_at(127)==128 && prop_id_at(128)<0);
    CHECK(px_entities(pairs,257,values,16)<0 && px_entities(pairs,256,values,15)<0);
    pairs[0]=24;
    CHECK(px_entities(pairs,256,values,16)<0 && prop_slot_at(0)==0);
    values[5]=11;
    CHECK(px_entities(NULL,0,values,16)<0);
    CHECK(prop_override(0,0)==-1 && prop_override(0,1)==10);
    CHECK(prop_override(1,0)==0 && prop_override(1,1)==-1);
    CHECK(prop_override(-1,0)==-1 && prop_override(24,0)==-1 && prop_override(0,2)==-1);
    // Later slots inherit the model's own surface from an eight-slot host.
    CHECK(prop_override(8,0)==-1 && prop_override(23,1)==-1);
    int wide[48];
    for(int i=0;i<48;i++) wide[i]=i%11;
    for(int i=8;i<PROP_SLOTS;i++) assets[i].mesh.count=3;
    for(int i=0;i<128;i++) pairs[i*2]=i%24;
    CHECK(px_entities(pairs,256,wide,48)==0 && prop_slot_at(127)==7 && prop_slot_at(23)==23);
    CHECK(prop_override(23,1)==47%11 && px_entities(pairs,256,wide,47)<0 && px_entities(pairs,256,wide,46)<0);
    int dyes[129]={-1,0xffffff,0x336699};
    CHECK(px_tints(dyes,3)==0 && tint_count==3 && tints[0]==0xffffff && tints[2]==0x336699);
    CHECK(px_tints(dyes,129)<0 && px_tints(NULL,1)<0 && tint_count==3);
    dyes[1]=0x1ffffff;
    CHECK(px_tints(dyes,2)==0 && tints[1]==0x1ffffff);
    // Tag 2 is the closed goal. A rejected tag leaves the old palette intact.
    dyes[1]=0x2000000;
    CHECK(px_tints(dyes,2)==0 && tints[1]==0x2000000);
    dyes[1]=0x2ffffff;
    CHECK(px_tints(dyes,2)==0 && tints[1]==0x2ffffff);
    dyes[1]=0x3000000;
    CHECK(px_tints(dyes,2)<0 && tint_count==2 && tints[1]==0x2ffffff);
    dyes[1]=-2;
    CHECK(px_tints(dyes,2)<0 && px_tints(NULL,0)==0 && tint_count==0);
    float tall[128];
    for(int i=0;i<128;i++) tall[i]=.5f+i;
    CHECK(px_heights(tall,127)<0 && px_heights(tall,128)==0 && px_heights(NULL,128)<0);
    tall[3]=0;   CHECK(px_heights(tall,128)<0);
    tall[3]=NAN; CHECK(px_heights(tall,128)<0 && heights[3]==3.5f);
    // Rows may arrive in any order, but only for objects on stage.
    int acts[8]={128,1,7,900, 5,0,3,0};
    CHECK(px_actors(acts,8)==0 && cast.count==2 && cast.list[0].slot==prop_slot_at(127) && cast.list[1].height==4.5f);
    CHECK(px_actors(acts,7)<0 && px_actors(NULL,4)<0 && cast.count==2);
    for(int i=0;i<4;i++) {
        const int bad[4]={129,8,-1,-1},was=acts[i];
        acts[i]=bad[i];
        CHECK(px_actors(acts,8)<0);
        acts[i]=was;
    }
    CHECK(px_actors(NULL,0)==0 && cast.count==0 && !posing);
    // Everything a shader would index is checked first.
    unsigned char bones[20]={0,1,0,0};
    float poses[24*3]={0};
    int takes[36]; float strides[9]={0,1,0,0,0,0,0,0,1};
    for(int i=0;i<9;i++) { const int t[]={0,2,60,i==1 || i==8?TAKE_STRIDE:TAKE_LOOP}; memcpy(takes+i*4,t,sizeof t); }
    CHECK(rig_valid(2,bones,20,poses,72,takes,36,strides,9));
    CHECK(!rig_valid(1,bones,20,poses,72,takes,36,strides,9) && !rig_valid(257,bones,20,poses,72,takes,36,strides,9));
    CHECK(!rig_valid(2,bones,20,poses,71,takes,36,strides,9) && !rig_valid(2,bones,20,poses,48,takes,36,strides,9));
    CHECK(!rig_valid(2,bones,20,poses,72,takes,32,strides,9));
    takes[4]=1; CHECK(!rig_valid(2,bones,20,poses,72,takes,36,strides,9)); takes[4]=0;
    strides[8]=0; CHECK(!rig_valid(2,bones,20,poses,72,takes,36,strides,9)); strides[8]=1;
    poses[9]=INFINITY; CHECK(!rig_valid(2,bones,20,poses,72,takes,36,strides,9));
    prop_close();
    CHECK(height_count==0);
    CHECK(prop_override(0,1)==-1 && prop_override(1,0)==-1);
    // Omitting the hidden first-person body must preserve the pose and
    // tint of a visible character that uses the very same model.
    float bodies[48]={0};
    const unsigned char which[]={HIDDEN_ROW,1,0};
    const GLuint dye[]={3,4,5};
    int each[THINS+1]={0};
    bodies[16+12]=20; bodies[32+12]=30;
    const float *visible=sort_rows(bodies,which,3,3,dye,12,each);
    CHECK(each[0]==1 && each[1]==1 && visible[12]==30 && visible[28]==20);
    CHECK(visible[3]==6 && visible[11]==14 && visible[19]==5 && visible[27]==13);
    CHECK(px_thin_rows(which,3)==0 && px_thin_rows((const unsigned char[]){4},1)<0);
    CHECK(px_thin_rows(NULL,0)==0);
    Asset *a=&assets[0];
    a->floats=24; a->mesh.count=3; a->part_count=0;
    const unsigned list[]={0,1,2,0,1,2};
    const int counts[]={3,3};
    CHECK(px_thin(0,counts,1,list,3)<0 && !generated);
    a->part_count=1;
    failure=GL_OUT_OF_MEMORY;
    CHECK(px_thin(0,counts,1,list,3)<0 && !a->thins && !a->thin && deleted==1);
    CHECK(px_thin(0,counts,1,list,3)==0 && a->thins==1 && a->thin==2);
    failure=GL_OUT_OF_MEMORY;
    CHECK(px_thin(0,counts,2,list,6)<0 && a->thins==1 && a->thin==2 && deleted==3);
    CHECK(px_thin(0,counts,2,list,6)==0 && a->thins==2 && a->thin==4 && deleted==2);
    puts("Material import passed | RGBA PNG, baseline and progressive JPEG, bounds, overrides, actors and joints");
    return 0;
}
