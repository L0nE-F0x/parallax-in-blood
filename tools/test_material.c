// Exercise the exact native import path without an OpenGL context.
// Compile this translation unit alone with -ffunction-sections -fdata-sections
// and link with -Wl,--gc-sections -lSDL3 -lm to omit all GL functions.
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
    pairs[0]=8;
    CHECK(px_entities(pairs,256,values,16)<0 && prop_slot_at(0)==0);
    values[5]=11;
    CHECK(px_entities(NULL,0,values,16)<0);
    CHECK(prop_override(0,0)==-1 && prop_override(0,1)==10);
    CHECK(prop_override(1,0)==0 && prop_override(1,1)==-1);
    CHECK(prop_override(-1,0)==-1 && prop_override(8,0)==-1 && prop_override(0,2)==-1);
    prop_close();
    CHECK(prop_override(0,1)==-1 && prop_override(1,0)==-1);
    puts("Material import passed | RGBA PNG, baseline and progressive JPEG, bounds, overrides");
    return 0;
}
