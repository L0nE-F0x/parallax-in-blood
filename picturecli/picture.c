// Picture files of other programs, for bin/picture. It runs in a process of its
// own and without the network, see tools/open_file.py. PNG, JPEG, TGA, BMP, PSD,
// GIF, HDR and PNM come from stb_image. DDS, KTX2, EXR and a plain form for
// decoders of the system are read here.
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// As in graphics/material.c, keep assertion diagnostics without recording the
// builder's source directory in the converter or changing third-party code.
#define STBI_ASSERT(test) do { if(!(test)) { \
    fprintf(stderr,"stb_image.h:%d: assertion failed: %s\n",__LINE__,#test); abort(); \
} } while(0)
#define STB_IMAGE_IMPLEMENTATION
#define STBI_MAX_DIMENSIONS 16384
#include "../graphics/stb_image.h"
#undef STBI_ASSERT

#define FILE_ROOM ((size_t)128<<20)
#define PIXELS ((size_t)67108864)  // 8192 x 8192
#define SIDE 16384

typedef struct { int w,h; bool deep,alpha; uint8_t *px; float *fx; const char *kind; } Picture;

static char why[200];
static bool no(const char *text) { if(!*why) snprintf(why,sizeof why,"%s",text); return false; }

static uint32_t le32(const uint8_t *p) { return p[0]|p[1]<<8|p[2]<<16|(uint32_t)p[3]<<24; }
static uint32_t le16(const uint8_t *p) { return p[0]|p[1]<<8; }
static uint64_t le64(const uint8_t *p) { return le32(p)|(uint64_t)le32(p+4)<<32; }

static bool room(uint64_t w,uint64_t h) {
    if(!w || !h || w>SIDE || h>SIDE || w*h>PIXELS) return no("The picture is larger than 16384 pixels on a side or 67 million pixels. Save it smaller.");
    return true;
}
static bool blank(Picture *p,uint64_t w,uint64_t h,bool deep) {
    if(!room(w,h)) return false;
    p->w=(int)w; p->h=(int)h; p->deep=deep;
    if(deep) p->fx=calloc(w*h*4,sizeof(float)); else p->px=calloc(w*h,4);
    return (deep?(void*)p->fx:(void*)p->px)?true:no("The picture needs too much memory. Save it smaller.");
}

// ---- Blocks of graphics cards ------------------------------------------------
static void rgb565(uint32_t c,int *o) {
    int r=c>>11&31,g=c>>5&63,b=c&31;
    o[0]=r<<3|r>>2; o[1]=g<<2|g>>4; o[2]=b<<3|b>>2;
}
static void bc1(const uint8_t *b,uint8_t out[16][4],bool four) {
    uint32_t a=le16(b),c=le16(b+2),bits=le32(b+4);
    int p[4][4]={{0}};
    rgb565(a,p[0]); rgb565(c,p[1]);
    for(int i=0;i<4;i++) p[i][3]=255;
    for(int k=0;k<3;k++) {
        if(a>c || four) { p[2][k]=(2*p[0][k]+p[1][k]+1)/3; p[3][k]=(p[0][k]+2*p[1][k]+1)/3; }
        else { p[2][k]=(p[0][k]+p[1][k])/2; p[3][k]=0; }
    }
    if(!(a>c || four)) p[3][3]=0;
    for(int i=0;i<16;i++) for(int k=0;k<4;k++) out[i][k]=(uint8_t)p[bits>>(2*i)&3][k];
}
static void bc4(const uint8_t *b,uint8_t out[16][4],int lane) {
    int v[8]={b[0],b[1]};
    for(int i=2;i<8;i++) v[i]=b[0]>b[1]?((8-i)*b[0]+(i-1)*b[1])/7:i<6?((6-i)*b[0]+(i-1)*b[1])/5:i==6?0:255;
    uint64_t bits=le64(b)>>16;
    for(int i=0;i<16;i++) out[i][lane]=(uint8_t)v[bits>>(3*i)&7];
}
enum { BC1=1,BC2,BC3,BC4,BC5,RGBA8,BGRA8,BGRX8,R8,RG8 };
static bool blocks(Picture *p,const uint8_t *d,size_t n,int form) {
    size_t w=(size_t)p->w,h=(size_t)p->h;
    if(form>=RGBA8) {
        size_t step=form==R8?1:form==RG8?2:4;
        if(n<w*h*step) return no("The picture ends too early. Export it again.");
        for(size_t i=0;i<w*h;i++,d+=step) {
            uint8_t *o=p->px+4*i;
            if(step<4) { o[0]=d[0]; o[1]=step>1?d[1]:d[0]; o[2]=step>1?0:d[0]; o[3]=255; }
            else { bool swap=form!=RGBA8; o[0]=d[swap?2:0]; o[1]=d[1]; o[2]=d[swap?0:2]; o[3]=form==BGRX8?255:d[3]; }
        }
        return true;
    }
    size_t size=form==BC1 || form==BC4?8:16,across=(w+3)/4,down=(h+3)/4;
    if(n<across*down*size) return no("The picture ends too early. Export it again.");
    for(size_t y=0;y<down;y++) for(size_t x=0;x<across;x++,d+=size) {
        uint8_t t[16][4];
        for(int i=0;i<16;i++) { t[i][0]=t[i][1]=t[i][2]=0; t[i][3]=255; }
        if(form==BC1) bc1(d,t,false);
        else if(form==BC2) {
            bc1(d+8,t,true);
            for(int i=0;i<16;i++) t[i][3]=(uint8_t)((d[i/2]>>(i%2*4)&15)*17);
        } else if(form==BC3) { bc1(d+8,t,true); bc4(d,t,3); }
        else if(form==BC4) { bc4(d,t,0); for(int i=0;i<16;i++) t[i][1]=t[i][2]=t[i][0]; }
        else {
            bc4(d,t,0); bc4(d+8,t,1);
            for(int i=0;i<16;i++) {  // Two channels are a normal map. The third follows.
                float a=t[i][0]/127.5f-1.f,b=t[i][1]/127.5f-1.f,z=1.f-a*a-b*b;
                t[i][2]=(uint8_t)((sqrtf(z>0?z:0)+1.f)*127.5f+.5f);
            }
        }
        for(size_t i=0;i<16;i++) {
            size_t px=4*x+i%4,py=4*y+i/4;
            if(px<w && py<h) memcpy(p->px+4*(py*w+px),t[i],4);
        }
    }
    return true;
}
static bool dds(Picture *p,const uint8_t *d,size_t n) {
    p->kind="DDS";
    if(n<128 || le32(d+4)!=124) return no("The header of this DDS file is damaged. Export it again.");
    uint32_t h=le32(d+12),w=le32(d+16),flags=le32(d+80);
    const uint8_t *four=d+84;
    size_t at=128;
    int form=0;
    if(flags&4) {
        if(!memcmp(four,"DXT1",4)) form=BC1;
        else if(!memcmp(four,"DXT2",4) || !memcmp(four,"DXT3",4)) form=BC2;
        else if(!memcmp(four,"DXT4",4) || !memcmp(four,"DXT5",4)) form=BC3;
        else if(!memcmp(four,"ATI1",4) || !memcmp(four,"BC4U",4)) form=BC4;
        else if(!memcmp(four,"ATI2",4) || !memcmp(four,"BC5U",4)) form=BC5;
        else if(!memcmp(four,"DX10",4) && n>=148) {
            uint32_t f=le32(d+128); at=148;
            form=f==71||f==72?BC1:f==74||f==75?BC2:f==77||f==78?BC3:f==80?BC4:f==83?BC5:f==28||f==29?RGBA8:f==87||f==91?BGRA8:f==88||f==93?BGRX8:f==61?R8:f==49?RG8:0;
            if(f>=94 && f<=99) return no("This DDS file uses BC6H or BC7, which only a graphics card reads here. Save it as PNG, or as DDS with DXT5.");
        }
    } else if(flags&64 && le32(d+88)==32) {
        uint32_t red=le32(d+92);
        form=red==0xff?RGBA8:red==0xff0000?(flags&1?BGRA8:BGRX8):0;
    } else if(le32(d+88)==8) form=R8;
    if(!form) return no("This DDS file has a pixel form that Parallax does not read. Save it as PNG, or as DDS with DXT1 or DXT5.");
    return blank(p,w,h,false) && blocks(p,d+at,n-at,form);
}
static bool ktx2(Picture *p,const uint8_t *d,size_t n) {
    p->kind="KTX2";
    if(n<104) return no("The header of this KTX2 file is damaged. Export it again.");
    uint32_t f=le32(d+12),w=le32(d+20),h=le32(d+24),pack=le32(d+44);
    if(pack==1 || f==0) return no("This KTX2 file is packed with Basis Universal. Save the picture as PNG or JPEG.");
    if(pack!=0 && pack!=3) return no("This KTX2 file is packed with Zstandard. Save it without supercompression, or as PNG.");
    int form=f==131||f==132||f==133||f==134?BC1:f==135||f==136?BC2:f==137||f==138?BC3:f==139?BC4:f==141?BC5:f==37||f==43?RGBA8:f==44||f==50?BGRA8:f==9?R8:f==16?RG8:0;
    if(!form) return no("This KTX2 file has a pixel form that Parallax does not read. Save the picture as PNG or JPEG.");
    uint64_t at=le64(d+80),size=le64(d+88);
    if(at>n || size>n-at) return no("This KTX2 file ends too early. Export it again.");
    uint8_t *own=NULL;
    if(pack==3) {
        int got=0;
        if(!room(w,h) || size>INT32_MAX) return no("The picture is too large. Save it smaller.");
        own=(uint8_t*)stbi_zlib_decode_malloc_guesssize((const char*)d+at,(int)size,(int)(w*h*4/2+64),&got);
        if(!own) return no("The packed data of this KTX2 file is damaged. Export it again.");
        d=own; at=0; size=(uint64_t)got;
    }
    bool ok=blank(p,w,h,false) && blocks(p,d+at,(size_t)size,form);
    free(own);
    return ok;
}

// ---- OpenEXR: scan lines, plain or with RLE or ZIP -----------------------------
static float half(uint32_t v) {
    uint32_t e=v>>10&31,m=v&1023;
    float f=e==31?(m?0.f:65504.f):e?ldexpf((float)(m|1024),(int)e-25):ldexpf((float)m,-24);
    return v>>15?-f:f;
}
static const uint8_t *word(const uint8_t *p,const uint8_t *end,char *out,size_t n) {
    const uint8_t *stop=p<end?memchr(p,0,(size_t)(end-p)):NULL;
    if(!stop || (size_t)(stop-p)>=n) return NULL;
    memcpy(out,p,(size_t)(stop-p)+1);
    return stop+1;
}
static bool exr(Picture *p,const uint8_t *d,size_t n) {
    static const char *bad="This EXR file is damaged. Export it again.";
    struct { int lane,type; } ch[32];
    int channels=0,pack=-1,box[4]={0,0,-1,-1};
    size_t line=0;
    bool only=true;
    const uint8_t *q=d+8,*end=d+n;
    p->kind="EXR";
    if(n<16) return no(bad);
    if(le32(d+4)&0x1a00) return no("This EXR file has tiles, depth or several parts. Save it as one flat picture with scan lines, or as PNG.");
    while(q<end && *q) {
        char name[256],type[256];
        if(!(q=word(q,end,name,sizeof name)) || !(q=word(q,end,type,sizeof type)) || end-q<4) return no(bad);
        uint32_t size=le32(q); q+=4;
        if(size>(size_t)(end-q)) return no(bad);
        const uint8_t *v=q,*stop=q+size;
        q=stop;
        if(!strcmp(name,"compression") && size) pack=*v;
        else if(!strcmp(name,"dataWindow") && size==16) for(int i=0;i<4;i++) box[i]=(int)le32(v+4*i);
        else if(!strcmp(name,"channels")) while(v<stop && *v) {
            char lane[256];
            if(channels==32) return no("This EXR file has more than 32 channels. Save only colour and alpha.");
            if(!(v=word(v,stop,lane,sizeof lane)) || stop-v<16) return no(bad);
            uint32_t kind=le32(v);
            if(kind>2 || le32(v+8)!=1 || le32(v+12)!=1) return no("This EXR file has channels of different sizes. Save it as RGB.");
            const char *dot=strrchr(lane,'.'),*c=dot?dot+1:lane;
            int to=!strcmp(c,"R")||!strcmp(c,"X")?0:!strcmp(c,"G")||!strcmp(c,"Y")?1:!strcmp(c,"B")||!strcmp(c,"Z")?2:!strcmp(c,"A")?3:-1;
            if(!strcmp(lane,"Y") || !strcmp(lane,"V")) to=4;  // Brightness alone
            if(to==3) p->alpha=true;
            for(int k=0;k<channels;k++) if(ch[k].lane==to) to=-1;  // The first layer wins.
            only&=to==4 || to<0;
            ch[channels].lane=to; ch[channels++].type=(int)kind;
            v+=16;
        }
    }
    if(q>=end || !channels) return no(bad);
    q++;
    if(pack<0 || pack>3) return no(pack==4?"This EXR file is packed with PIZ. Save it with ZIP compression, or as PNG.":
                                   "This EXR file has a lossy or unknown compression. Save it with ZIP compression, or as PNG.");
    int64_t w=(int64_t)box[2]-box[0]+1,h=(int64_t)box[3]-box[1]+1;
    if(w<1 || h<1) return no(bad);
    if(!blank(p,(uint64_t)w,(uint64_t)h,true)) return false;
    for(int i=0;i<channels;i++) line+=(size_t)w*(ch[i].type==1?2:4);
    for(size_t i=0;i<(size_t)(w*h);i++) p->fx[4*i+3]=1.f;
    int rows=pack==3?16:1;
    int64_t parts=(h+rows-1)/rows;
    if((end-q)/8<parts) return no(bad);
    size_t most=line*(size_t)rows;
    if(most>FILE_ROOM) return no(bad);
    uint8_t *flat=malloc(most+16),*mix=malloc(most+16);
    bool ok=flat && mix;
    for(int64_t c=0;ok && c<parts;c++) {
        uint64_t at=le64(q+8*c);
        if(at>n-8) { ok=false; break; }
        int64_t y=(int64_t)(int32_t)le32(d+at)-box[1];
        size_t size=le32(d+at+4),want;
        const uint8_t *s=d+at+8;
        if(y<0 || y>=h || y%rows || size>n-at-8) { ok=false; break; }
        want=line*(size_t)(h-y<rows?h-y:rows);
        if(size==want) memcpy(flat,s,want);
        else if(pack>=1) {
            if(pack==1) {
                size_t i=0,o=0;
                while(i<size && o<want) {
                    int run=(int8_t)s[i++];
                    size_t len=(size_t)(run<0?-run:run+1);
                    if(len>want-o || (run<0?len:1)>size-i) break;
                    if(run<0) { memcpy(mix+o,s+i,len); i+=len; } else memset(mix+o,s[i++],len);
                    o+=len;
                }
                ok=o==want;
            } else ok=size<=INT32_MAX && stbi_zlib_decode_buffer((char*)mix,(int)want,(const char*)s,(int)size)==(int)want;
            if(!ok) break;
            for(size_t i=1;i<want;i++) mix[i]=(uint8_t)(mix[i-1]+mix[i]-128);
            for(size_t i=0;i<want;i++) flat[i]=mix[i%2?(want+1)/2+i/2:i/2];
        } else { ok=false; break; }
        const uint8_t *v=flat;
        for(int64_t r=y;r<h && r<y+rows;r++) for(int k=0;k<channels;k++) for(int64_t x=0;x<w;x++) {
            float f;
            if(ch[k].type==1) { f=half(le16(v)); v+=2; }
            else { uint32_t u=le32(v); v+=4; if(ch[k].type==2) memcpy(&f,&u,4); else f=(float)u; }
            if(!isfinite(f)) f=0;
            float *o=p->fx+4*(r*w+x);
            if(ch[k].lane==4) { if(only) o[0]=o[1]=o[2]=f; }
            else if(ch[k].lane>=0) o[ch[k].lane]=f;
        }
    }
    free(flat); free(mix);
    return ok?true:no(bad);
}

// ---- Any file ------------------------------------------------------------------
static bool tga_like(const uint8_t *d,size_t n) {
    if(n<18 || d[1]>1) return false;
    int t=d[2],bits=d[16];
    return (t==1||t==2||t==3||t==9||t==10||t==11) && (bits==8||bits==15||bits==16||bits==24||bits==32) && le16(d+12) && le16(d+14);
}
static bool whole_png(const uint8_t *d,size_t n) {
    for(size_t i=8;n-i>=12;) {
        size_t size=(size_t)d[i]<<24|d[i+1]<<16|d[i+2]<<8|d[i+3];
        if(size>n-i-12) return false;
        if(!memcmp(d+i+4,"IEND",4)) return true;
        i+=size+12;
    }
    return false;
}
static bool whole_jpeg(const uint8_t *d,size_t n) {
    size_t i=n;
    while(i>4 && n-i<65536) if(d[--i-1]==0xff && d[i]==0xd9) return true;
    return false;
}
// The reader fills what is missing with nothing. These two formats tell how long they are.
static bool whole_tga(const uint8_t *d,size_t n) {
    size_t at=18u+d[0]+(d[1]?(size_t)le16(d+5)*((d[7]+7u)/8u):0u), step=(d[16]+7u)/8u, left=(size_t)le16(d+12)*le16(d+14);
    if(d[2]<8) return at<=n && (n-at)/step>=left;
    while(left) {
        if(at>=n) return false;
        size_t run=(d[at]&127u)+1u, size=1u+(d[at]&128u?step:run*step);
        if(n-at<size) return false;
        at+=size; left-=run<left?run:left;
    }
    return true;
}
static bool whole_bmp(const uint8_t *d,size_t n) {
    if(n<54 || le32(d+14)<40 || le32(d+30)==1 || le32(d+30)==2) return true;
    size_t wide=le32(d+18), high=le32(d+22), at=le32(d+10);
    if(high>0x7fffffffu) high=0x100000000ull-high;
    size_t line=(wide*le16(d+28)+31)/32*4;
    return wide<=65536 && high<=65536 && at<=n && n-at>=line*high;
}
static uint32_t be32(const uint8_t *p) { return (uint32_t)p[0]<<24|(uint32_t)p[1]<<16|(uint32_t)p[2]<<8|p[3]; }
static bool whole_psd(const uint8_t *d,size_t n) {
    size_t at=26;
    for(int i=0;i<3;i++) {
        if(n-at<4 || n-at-4<be32(d+at)) return false;
        at+=4u+be32(d+at);
    }
    if(n-at<2) return false;
    size_t lanes=d[12]<<8|d[13], high=be32(d+14), wide=be32(d+18), bytes=(size_t)(d[22]<<8|d[23])/8u, packed=(size_t)(d[at]<<8|d[at+1]);
    at+=2;
    if(lanes>56 || high>30000 || wide>30000) return true;   // Refused elsewhere, with its own reason.
    if(!packed) return (n-at)>=lanes*high*wide*bytes;
    if(packed!=1 || n-at<lanes*high*2) return packed!=1;
    size_t sum=0;
    for(size_t i=0;i<lanes*high;i++) sum+=(size_t)(d[at+2*i]<<8|d[at+2*i+1]);
    return n-at-lanes*high*2>=sum;
}
static bool load(Picture *p,const char *path) {
    memset(p,0,sizeof *p);
    FILE *f=fopen(path,"rb");
    if(!f) return no("The picture cannot be opened.");
    uint8_t *d=NULL;
    long size=fseek(f,0,SEEK_END)?-1:ftell(f);
    if(size<16 || (size_t)size>FILE_ROOM) { fclose(f); return no(size<16?"The picture file is empty or cut off.":"The picture file is larger than 128 MiB."); }
    size_t n=(size_t)size;
    d=malloc(n);
    bool ok=d && !fseek(f,0,SEEK_SET) && fread(d,1,n,f)==n;
    fclose(f);
    if(!ok) { free(d); return no("The picture cannot be read."); }
    if(!memcmp(d,"DDS ",4)) ok=dds(p,d,n);
    else if(!memcmp(d,"\xabKTX 20\xbb",8)) ok=ktx2(p,d,n);
    else if(le32(d)==20000630) ok=exr(p,d,n);
    else if(!memcmp(d,"PXI1",4)) {  // Width, height and RGBA bytes
        p->kind="plain";
        ok=blank(p,le32(d+4),le32(d+8),false);
        if(ok && n-16<(size_t)p->w*(size_t)p->h*4) ok=no("The picture ends too early.");
        if(ok) memcpy(p->px,d+16,(size_t)p->w*(size_t)p->h*4);
    } else {
        int w=0,h=0,c=0;
        p->kind=!memcmp(d,"\x89PNG",4)?"PNG":d[0]==0xff&&d[1]==0xd8?"JPEG":!memcmp(d,"8BPS",4)?"PSD":!memcmp(d,"GIF8",4)?"GIF":!memcmp(d,"BM",2)?"BMP":
                stbi_is_hdr_from_memory(d,(int)n)?"HDR":d[0]=='P'&&(d[1]=='5'||d[1]=='6')?"PNM":tga_like(d,n)?"TGA":NULL;
        if(!p->kind) ok=no("This is no picture that Parallax knows. Save it as PNG or JPEG.");
        else if((!strcmp(p->kind,"PNG") && !whole_png(d,n)) || (!strcmp(p->kind,"JPEG") && !whole_jpeg(d,n)) || (!strcmp(p->kind,"TGA") && !whole_tga(d,n)) || (!strcmp(p->kind,"BMP") && !whole_bmp(d,n)) || (!strcmp(p->kind,"PSD") && (n<26 || !whole_psd(d,n)))) ok=no("The picture file is cut off. Export or download it again.");
        else if(!stbi_info_from_memory(d,(int)n,&w,&h,&c)) {
            snprintf(why,sizeof why,"This %s file cannot be read (%s). Save it as an ordinary RGB picture or as PNG.",p->kind,stbi_failure_reason());
            ok=false;
        } else if((ok=room((uint64_t)w,(uint64_t)h))) {
            p->w=w; p->h=h; p->deep=!strcmp(p->kind,"HDR");
            if(p->deep) p->fx=stbi_loadf_from_memory(d,(int)n,&w,&h,&c,4); else p->px=stbi_load_from_memory(d,(int)n,&w,&h,&c,4);
            ok=p->deep?p->fx!=NULL:p->px!=NULL;
            if(!ok) snprintf(why,sizeof why,"This %s file is damaged (%s). Export it again.",p->kind,stbi_failure_reason());
        }
    }
    free(d);
    return ok;
}
static float srgb(float v) { return v<=.0031308f?v*12.92f:1.055f*powf(v,1.f/2.4f)-.055f; }
// Bytes for the players. A deep colour picture becomes sRGB, a deep map keeps its numbers.
static bool shallow(Picture *p,bool colour) {
    if(!p->deep) return true;
    size_t n=(size_t)p->w*(size_t)p->h;
    if(!(p->px=malloc(n*4))) return no("The picture needs too much memory. Save it smaller.");
    for(size_t i=0;i<4*n;i++) {
        float v=p->fx[i];
        v=v>0?v<1?v:1:0;
        p->px[i]=(uint8_t)((colour && i%4<3?srgb(v):v)*255.f+.5f);
    }
    free(p->fx); p->fx=NULL; p->deep=false;
    return true;
}
// Halve by averages while that is possible, then blend between pixels. Edges repeat.
static bool resize(Picture *p,int w,int h) {
    while(p->w>=2*w && p->h>=2*h) {
        int nw=p->w/2,nh=p->h/2;
        for(int y=0;y<nh;y++) for(int x=0;x<nw;x++) for(int k=0;k<4;k++) {
            const uint8_t *s=p->px+4*((size_t)2*y*p->w+2*x)+k;
            p->px[4*((size_t)y*nw+x)+k]=(uint8_t)((s[0]+s[4]+s[4*(size_t)p->w]+s[4*(size_t)p->w+4]+2)/4);
        }
        p->w=nw; p->h=nh;
    }
    if(p->w==w && p->h==h) return true;
    uint8_t *out=malloc((size_t)w*(size_t)h*4);
    if(!out) return no("The picture needs too much memory. Save it smaller.");
    for(int y=0;y<h;y++) for(int x=0;x<w;x++) {
        float fx=(x+.5f)*p->w/w-.5f,fy=(y+.5f)*p->h/h-.5f;
        int x0=(int)floorf(fx),y0=(int)floorf(fy);
        float ax=fx-x0,ay=fy-y0;
        for(int k=0;k<4;k++) {
            float sum=0;
            for(int j=0;j<4;j++) {
                int sx=x0+j%2,sy=y0+j/2;
                sx=sx<0?0:sx>=p->w?p->w-1:sx; sy=sy<0?0:sy>=p->h?p->h-1:sy;
                sum+=p->px[4*((size_t)sy*p->w+sx)+k]*(j%2?ax:1-ax)*(j/2?ay:1-ay);
            }
            out[4*((size_t)y*w+x)+k]=(uint8_t)(sum+.5f);
        }
    }
    free(p->px);
    p->px=out; p->w=w; p->h=h;
    return true;
}
static void drop(Picture *p) { free(p->px); free(p->fx); memset(p,0,sizeof *p); }

static int facts(const char *path) {
    Picture p;
    if(!load(&p,path)) return 1;
    size_t n=(size_t)p.w*(size_t)p.h;
    double sum[4]={0};
    float low=1;
    bool gray=true;
    for(size_t i=0;i<n;i++) {
        float v[4];
        for(int k=0;k<4;k++) { v[k]=p.deep?p.fx[4*i+k]:p.px[4*i+k]/255.f; sum[k]+=v[k]; }
        if(v[3]<low) low=v[3];
        if(fabsf(v[0]-v[1])>.02f || fabsf(v[1]-v[2])>.02f) gray=false;
    }
    printf("{\"ok\":true,\"kind\":\"%s\",\"width\":%d,\"height\":%d,\"deep\":%s,\"alpha\":%s,\"gray\":%s,\"mean\":[%.4f,%.4f,%.4f,%.4f]}\n",p.kind,p.w,p.h,
           p.deep?"true":"false",low<.99f?"true":"false",gray?"true":"false",sum[0]/n,sum[1]/n,sum[2]/n,sum[3]/n);
    drop(&p);
    return 0;
}

// Rows for a PNG, each with the filter whose bytes are the smallest. The caller packs them.
static bool rows(const char *path,const uint8_t *px,size_t w,size_t h,size_t c) {
    FILE *f=fopen(path,"wbx");
    if(!f) return no("The new picture cannot be written.");
    size_t line=w*c;
    uint8_t *out=malloc(5*(line+1)),*zero=calloc(line,1);
    bool ok=out && zero;
    for(size_t y=0;ok && y<h;y++) {
        const uint8_t *row=px+y*line,*up=y?row-line:zero;
        uint64_t best=UINT64_MAX;
        int pick=0;
        for(int k=0;k<5;k++) {
            uint8_t *o=out+(size_t)k*(line+1);
            uint64_t sum=0;
            *o++=(uint8_t)k;
            for(size_t i=0;i<line;i++) {
                int a=i>=c?row[i-c]:0,b=up[i],q=i>=c?up[i-c]:0,g=0;
                if(k==1) g=a; else if(k==2) g=b; else if(k==3) g=(a+b)/2;
                else if(k==4) { int pa=abs(b-q),pb=abs(a-q),pc=abs(a+b-2*q); g=pa<=pb && pa<=pc?a:pb<=pc?b:q; }
                o[i]=(uint8_t)(row[i]-g);
                sum+=(uint64_t)abs((int8_t)o[i]);
            }
            if(sum<best) { best=sum; pick=k; }
        }
        ok=fwrite(out+(size_t)pick*(line+1),1,line+1,f)==line+1;
    }
    free(out); free(zero);
    if(fclose(f) || !ok) return no("The new picture cannot be written.");
    return true;
}

// ---- JPEG ----------------------------------------------------------------
// A photo of 4096 x 4096 is 40 MB as PNG. This baseline writer keeps the colour of every pixel (4:4:4), because
// roughness, metal and normals live in single channels.
static const uint8_t zigzag[64]={0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63};
static const uint8_t bright_table[64]={16,11,10,16,24,40,51,61,12,12,14,19,26,58,60,55,14,13,16,24,40,57,69,56,14,17,22,29,51,87,80,62,18,22,37,56,68,109,103,77,24,35,55,64,81,104,113,92,49,64,78,87,103,121,120,101,72,92,95,98,112,100,103,99};
static const uint8_t tint_table[64]={17,18,24,47,99,99,99,99,18,21,26,66,99,99,99,99,24,26,56,99,99,99,99,99,47,66,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99,99};
static const uint8_t dc_count[2][16]={{0,1,5,1,1,1,1,1,1},{0,3,1,1,1,1,1,1,1,1,1}};
static const uint8_t ac_count[2][16]={{0,2,1,3,3,2,4,3,5,5,4,4,0,0,1,0x7d},{0,2,1,2,4,4,3,4,7,5,4,4,0,1,2,0x77}};
static const uint8_t ac_value[2][162]={
    {1,2,3,0,4,17,5,18,33,49,65,6,19,81,97,7,34,113,20,50,129,145,161,8,35,66,177,193,21,82,209,240,36,51,98,114,130,9,10,22,23,24,25,26,37,38,39,40,41,42,52,53,54,55,56,57,58,67,68,69,70,71,72,73,74,83,84,85,86,87,88,89,90,99,100,101,102,103,104,105,106,115,116,117,118,119,120,121,122,131,132,133,134,135,136,137,138,146,147,148,149,150,151,152,153,154,162,163,164,165,166,167,168,169,170,178,179,180,181,182,183,184,185,186,194,195,196,197,198,199,200,201,202,210,211,212,213,214,215,216,217,218,225,226,227,228,229,230,231,232,233,234,241,242,243,244,245,246,247,248,249,250},
    {0,1,2,3,17,4,5,33,49,6,18,65,81,7,97,113,19,34,50,129,8,20,66,145,161,177,193,9,35,51,82,240,21,98,114,209,10,22,36,52,225,37,241,23,24,25,26,38,39,40,41,42,53,54,55,56,57,58,67,68,69,70,71,72,73,74,83,84,85,86,87,88,89,90,99,100,101,102,103,104,105,106,115,116,117,118,119,120,121,122,130,131,132,133,134,135,136,137,138,146,147,148,149,150,151,152,153,154,162,163,164,165,166,167,168,169,170,178,179,180,181,182,183,184,185,186,194,195,196,197,198,199,200,201,202,210,211,212,213,214,215,216,217,218,226,227,228,229,230,231,232,233,234,242,243,244,245,246,247,248,249,250}};
typedef struct { FILE *f; uint32_t bits; int used; } Bits;
typedef struct { uint16_t code[256]; uint8_t size[256]; } Huffman;
static void huffman(Huffman *h,const uint8_t *count,const uint8_t *value) {
    int code=0,k=0;
    memset(h,0,sizeof *h);
    for(int size=1;size<=16;size++,code<<=1) for(int i=0;i<count[size-1];i++) { h->code[value[k]]=(uint16_t)code++; h->size[value[k++]]=(uint8_t)size; }
}
static void put_bits(Bits *b,uint32_t value,int size) {
    b->used+=size;
    b->bits|=(value&((1u<<size)-1u))<<(24-b->used);
    while(b->used>=8) {
        int c=b->bits>>16&255;
        putc(c,b->f);
        if(c==255) putc(0,b->f);
        b->bits<<=8; b->used-=8;
    }
}
static int width_of(int v) { int n=0; for(v=v<0?-v:v;v;v>>=1) n++; return n; }
static void put_number(Bits *b,const Huffman *h,int head,int v) {
    int n=width_of(v);
    put_bits(b,h->code[head|n],h->size[head|n]);
    if(n) put_bits(b,(uint32_t)(v<0?v-1:v),n);
}
static int block(Bits *b,const float *in,const float *divide,const float waves[8][8],int before,const Huffman *dc,const Huffman *ac) {
    float half[64];
    int out[64];
    for(int y=0;y<8;y++) for(int u=0;u<8;u++) { float s=0; for(int x=0;x<8;x++) s+=in[8*y+x]*waves[u][x]; half[8*y+u]=s; }
    for(int i=0;i<64;i++) {
        int u=zigzag[i]&7,v=zigzag[i]>>3;
        float s=0;
        for(int y=0;y<8;y++) s+=half[8*y+u]*waves[v][y];
        out[i]=(int)lrintf(s*divide[i]);
    }
    put_number(b,dc,0,out[0]-before);
    int last=63,zeros=0;
    while(last && !out[last]) last--;
    for(int i=1;i<=last;i++) {
        if(!out[i]) { zeros++; continue; }
        for(;zeros>15;zeros-=16) put_bits(b,ac->code[0xf0],ac->size[0xf0]);
        put_number(b,ac,zeros<<4,out[i]);
        zeros=0;
    }
    if(last<63) put_bits(b,ac->code[0],ac->size[0]);
    return out[0];
}
static bool jpeg(const char *path,const uint8_t *px,int w,int h) {
    static const uint8_t tones[12]={0,1,2,3,4,5,6,7,8,9,10,11};
    uint8_t table[2][64];
    float divide[2][64],waves[8][8];
    for(int t=0;t<2;t++) for(int i=0;i<64;i++) {
        int v=((t?tint_table:bright_table)[zigzag[i]]*10+50)/100;    // Quality 95
        table[t][i]=(uint8_t)(v<1?1:v);
        divide[t][i]=1.f/table[t][i];
    }
    for(int u=0;u<8;u++) for(int x=0;x<8;x++) waves[u][x]=(u?.5f:.35355339f)*cosf((float)((2*x+1)*u)*.19634954f);
    Huffman dc[2],ac[2];
    for(int t=0;t<2;t++) { huffman(dc+t,dc_count[t],tones); huffman(ac+t,ac_count[t],ac_value[t]); }
    FILE *f=fopen(path,"wbx");
    if(!f) return no("The new picture cannot be written.");
    static const uint8_t start[20]={255,0xd8,255,0xe0,0,16,'J','F','I','F',0,1,1,0,0,1,0,1,0,0};
    fwrite(start,1,sizeof start,f);
    const uint8_t quant[4]={255,0xdb,0,132};
    fwrite(quant,1,4,f);
    for(int t=0;t<2;t++) { putc(t,f); fwrite(table[t],1,64,f); }
    const uint8_t frame[19]={255,0xc0,0,17,8,(uint8_t)(h>>8),(uint8_t)h,(uint8_t)(w>>8),(uint8_t)w,3,1,17,0,2,17,1,3,17,1};
    fwrite(frame,1,sizeof frame,f);
    const uint8_t codes[4]={255,0xc4,1,0xa2};
    fwrite(codes,1,4,f);
    for(int t=0;t<2;t++) { putc(t,f); fwrite(dc_count[t],1,16,f); fwrite(tones,1,12,f); putc(16|t,f); fwrite(ac_count[t],1,16,f); fwrite(ac_value[t],1,162,f); }
    static const uint8_t scan[14]={255,0xda,0,12,3,1,0,2,17,3,17,0,63,0};
    fwrite(scan,1,sizeof scan,f);
    Bits b={f,0,0};
    int before[3]={0,0,0};
    for(int y=0;y<h;y+=8) for(int x=0;x<w;x+=8) {
        float lane[3][64];
        for(int i=0;i<64;i++) {
            int col=x+(i&7),row=y+(i>>3);
            const uint8_t *p=px+3*((size_t)(row<h?row:h-1)*(size_t)w+(size_t)(col<w?col:w-1));
            lane[0][i]=.299f*p[0]+.587f*p[1]+.114f*p[2]-128.f;
            lane[1][i]=-.168736f*p[0]-.331264f*p[1]+.5f*p[2];
            lane[2][i]=.5f*p[0]-.418688f*p[1]-.081312f*p[2];
        }
        for(int c=0;c<3;c++) before[c]=block(&b,lane[c],divide[c>0],waves,before[c],dc+(c>0),ac+(c>0));
    }
    put_bits(&b,127,7);
    putc(255,f); putc(0xd9,f);
    bool ok=!ferror(f);
    if(fclose(f) || !ok) return no("The new picture cannot be written.");
    return true;
}

// picture bake OUT colour|map MOST SOURCE... with one source for each channel of the result.
// A source is FILE:LANE:HOW. LANE is 0 to 3 or l for brightness, HOW is + or - for the opposite. =N is one value.
static int bake(int n,char **a) {
    int lanes=n-3,most=atoi(a[2]),w=0,h=0,count=0;
    struct { char *file; Picture p; } open[4];
    struct { int from,lane,value; bool turn; } map[4];
    bool colour=!strcmp(a[1],"colour");
    if((lanes!=1 && lanes!=3 && lanes!=4) || most<1 || most>SIDE) return no("Expected one, three or four channels."),1;
    for(int i=0;i<lanes;i++) {
        char *s=a[3+i],*how=strrchr(s,':');
        map[i].from=-1; map[i].turn=false; map[i].lane=0; map[i].value=0;
        if(*s=='=') { map[i].value=atoi(s+1)&255; continue; }
        if(!how || how-s<3 || how[-2]!=':') return no("Expected FILE:LANE:HOW."),1;
        map[i].turn=how[1]=='-';
        map[i].lane=how[-1]=='l'?4:how[-1]-'0';
        if(map[i].lane<0 || map[i].lane>4) return no("Expected a channel 0 to 3."),1;
        how[-2]=0;
        for(int k=0;k<count;k++) if(!strcmp(open[k].file,s)) map[i].from=k;
        if(map[i].from<0) {
            open[count].file=s;
            if(!load(&open[count].p,s) || !shallow(&open[count].p,colour)) return 1;
            if((int64_t)open[count].p.w*open[count].p.h>(int64_t)w*h) { w=open[count].p.w; h=open[count].p.h; }
            map[i].from=count++;
        }
    }
    if(!count) return no("Name at least one picture."),1;
    int side=w>h?w:h;
    // The players take at most 8192 x 2048 or 4096 x 4096.
    double fit=side>most?(double)most/side:1.;
    if((double)w*h*fit*fit>16777216.) fit=sqrt(16777216./((double)w*h));
    w=(int)(w*fit); h=(int)(h*fit); w=w?w:1; h=h?h:1;
    uint8_t *out=malloc((size_t)w*(size_t)h*(size_t)lanes);
    if(!out) return no("The picture needs too much memory. Save it smaller."),1;
    for(int k=0;k<count;k++) if(!resize(&open[k].p,w,h)) return 1;
    for(int i=0;i<lanes;i++) {
        const uint8_t *s=map[i].from<0?NULL:open[map[i].from].p.px;
        for(size_t j=0;j<(size_t)w*(size_t)h;j++) {
            int v=!s?map[i].value:map[i].lane<4?s[4*j+map[i].lane]:(s[4*j]*54+s[4*j+1]*183+s[4*j+2]*19)/256;
            out[j*lanes+i]=(uint8_t)(map[i].turn?255-v:v);
        }
    }
    if(!rows(a[0],out,(size_t)w,(size_t)h,(size_t)lanes)) return 1;
    // A large picture without transparency also comes as OUT.jpg. tools/pictures.py takes the smaller one.
    char photo[4096]="";
    if(lanes==3 && (int64_t)w*h>=1<<20 && ((size_t)snprintf(photo,sizeof photo,"%s.jpg",a[0])>=sizeof photo || !jpeg(photo,out,w,h))) return 1;
    printf("{\"ok\":true,\"width\":%d,\"height\":%d,\"channels\":%d,\"photo\":%s}\n",w,h,lanes,*photo?"true":"false");
    return 0;
}

// The decoded RGBA picture for pixels/, which has no decoder of its own. Two calls: the size, then the bytes.
static Picture opened;
int px_picture_open(const char *path,size_t size,uint32_t *facts,size_t room_for) {
    char *own=malloc(size+1);
    if(!own || room_for<2) { free(own); return 0; }
    memcpy(own,path,size); own[size]=0;
    bool ok=load(&opened,own) && shallow(&opened,true);
    free(own);
    if(!ok) { printf("{\"ok\":false,\"reason\":\"%s\"}\n",*why?why:"The picture cannot be read."); fflush(stdout); return 0; }
    facts[0]=(uint32_t)opened.w; facts[1]=(uint32_t)opened.h;
    return 1;
}
int px_picture_take(uint8_t *out,size_t size) {
    bool ok=opened.px && size==(size_t)opened.w*(size_t)opened.h*4;
    if(ok) memcpy(out,opened.px,size);
    drop(&opened);
    return ok;
}

// `text` holds the arguments, each with a zero byte at its end.
int px_picture(const char *text,size_t size) {
    char *own=malloc(size+1),*args[16];
    int n=0;
    if(!own || !size) { free(own); return 2; }
    memcpy(own,text,size);
    own[size]=0;
    for(size_t i=0;i<size && n<16;i+=strlen(own+i)+1) args[n++]=own+i;
    int code=2;
    if(n==2 && !strcmp(args[0],"facts")) code=facts(args[1]);
    else if(n>=5 && !strcmp(args[0],"bake")) code=bake(n-1,args+1);
    if(code==1) printf("{\"ok\":false,\"reason\":\"%s\"}\n",*why?why:"The picture cannot be read.");
    fflush(stdout);
    free(own);
    return code;
}
