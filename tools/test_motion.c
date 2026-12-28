// Standalone CPU checks for the transform rows uploaded to history.frag.
#include "../graphics/motion.h"
#include <assert.h>
#include <stdio.h>

static const float identity[16]={1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1};

static void rejected(const float *rows) {
    for(int i=0;i<12;i++) assert(rows[i]==0);
}

static void translation(const float *rows,float x,float y,float z) {
    const float expected[]={1,0,0,x, 0,1,0,y, 0,0,1,z};
    for(int i=0;i<12;i++) assert(rows[i]==expected[i]);
}

static float world(const float *matrix,const float *point,int i) {
    return matrix[i]*point[0]+matrix[i+4]*point[1]+matrix[i+8]*point[2]+matrix[i+12];
}

// Check corresponding points independently of the inverse calculation.
static void transforms(void) {
    const float now[]={0,0,-2,0, .25f,3,0,0, .5f,0,0,0, 11,9,-17,1};
    const float old[]={-2,.5f,0,0, 0,0,1,0, 0,-4,0,0, 12,5,-13,1};
    const float points[][3]={{0,0,0},{1,0,0},{0,1,0},{0,0,1},{-.75f,.25f,1.5f}};
    float rows[12];
    assert(motion_map(rows,now,old));
    for(size_t j=0;j<sizeof(points)/sizeof(*points);j++) {
        const float *p=points[j];
        for(int i=0;i<3;i++) {
            const float *r=rows+4*i;
            float prior=r[0]*world(now,p,0)+r[1]*world(now,p,1)+r[2]*world(now,p,2)+r[3];
            assert(fabsf(prior-world(old,p,i))<1.e-5f);
        }
    }
    float input[16];
    memcpy(input,identity,sizeof(input));
    input[12]=12;
    assert(motion_map(rows,input,identity));
    translation(rows,-12,0,0);
    input[13]=1;
    assert(!motion_map(rows,input,identity)); // total displacement over 12 m
    memcpy(input,identity,sizeof(input));
    input[3]=1;
    assert(!motion_map(rows,input,identity));
    input[3]=0;
    input[0]=100001;
    assert(!motion_map(rows,identity,input));
    input[0]=.01f;
    assert(!motion_map(rows,input,identity)); // excessive inverse scale
}

static void continuity(void) {
    PxMotion m={0};
    const int groups[]={1,1,0,0,1,0}, changed[]={1,0,0,0,1,1};
    float batch[48];
    for(int i=0;i<3;i++) memcpy(batch+i*16,identity,sizeof(identity));
    assert(motion_update(&m,batch,48,groups,true));
    for(int i=0;i<3;i++) rejected(m.rows[i]);
    batch[12]=1;
    batch[16+13]=-2;
    batch[32+14]=3;
    assert(motion_update(&m,batch,48,groups,true));
    rejected(m.rows[0]); // debris can reorder even with an unchanged count
    translation(m.rows[1],0,2,0);
    translation(m.rows[2],0,0,-3);
    assert(motion_update(&m,batch,48,changed,true)); // same length, new groups
    for(int i=0;i<3;i++) rejected(m.rows[i]);
    assert(motion_update(&m,batch,48,changed,true));
    translation(m.rows[2],0,0,0);
    assert(motion_update(&m,batch,48,changed,false)); // camera cut
    for(int i=0;i<3;i++) rejected(m.rows[i]);
    batch[16+13]=20;
    assert(motion_update(&m,batch,48,changed,true));
    rejected(m.rows[1]); // teleport invalidates only this item
    translation(m.rows[2],0,0,0);
    batch[16+13]=21;
    assert(motion_update(&m,batch,48,changed,true));
    translation(m.rows[1],0,-1,0);
}

static void invalid_frames(void) {
    const int groups[]={0,1,0,0,0,0};
    const float bad[]={NAN,INFINITY,-INFINITY,0,1.e-12f};
    for(size_t i=0;i<sizeof(bad)/sizeof(*bad);i++) {
        PxMotion m={0};
        float singular[16];
        memcpy(singular,identity,sizeof(singular));
        singular[10]=bad[i];
        assert(motion_update(&m,identity,16,groups,false));
        assert(motion_update(&m,singular,16,groups,true));
        rejected(m.rows[0]);
        assert(motion_update(&m,identity,16,groups,true));
        rejected(m.rows[0]); // previous sample still invalid
        assert(motion_update(&m,identity,16,groups,true));
        translation(m.rows[0],0,0,0);
    }
}

static void bounds(void) {
    PxMotion m={0}, before;
    const int none[6]={0}, one[]={0,1,0,0,0,0}, full[]={0,256,0,0,0,256};
    float batch[16*PX_MOTION_MAX];
    for(int i=0;i<PX_MOTION_MAX;i++) memcpy(batch+16*i,identity,sizeof(identity));
    assert(motion_update(&m,NULL,0,none,true));
    assert(motion_update(&m,batch,16*PX_MOTION_MAX,full,true));
    rejected(m.rows[PX_MOTION_MAX-1]);
    assert(motion_update(&m,batch,16*PX_MOTION_MAX,full,true));
    translation(m.rows[PX_MOTION_MAX-1],0,0,0);
    memcpy(&before,&m,sizeof(m));
    assert(!motion_update(&m,NULL,16,one,true));
    assert(!motion_update(&m,batch,16,NULL,true));
    assert(!motion_update(&m,batch,17,one,true));
    assert(!motion_update(&m,batch,0,one,true));
    assert(!motion_update(&m,batch,16,(int[]){-1,2,0,0,0,0},true));
    assert(!motion_update(&m,batch,16*257,(int[]){0,257,0,0,0,0},true));
    assert(!motion_update(&m,batch,16*513,(int[]){0,256,1,0,0,256},true));
    assert(!memcmp(&before,&m,sizeof(m))); // bad input cannot poison valid history
    assert(motion_update(&m,NULL,0,none,true));
    assert(motion_update(&m,batch,16,one,true));
    rejected(m.rows[0]);
}

int main(void) {
    transforms();
    continuity();
    invalid_frames();
    bounds();
    puts("Motion mapping, continuity, invalid transforms and batch limits passed");
    return 0;
}
