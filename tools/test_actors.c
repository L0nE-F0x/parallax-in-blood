// The pose state machine without GL: order, pacing, fades and strides.
#include "../graphics/actors.h"
#include <stdio.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr,"Actor test failed at line %d: %s\n",__LINE__,#test); return 1; } } while (0)

enum { STEPS=30 };
// One joint. Each take holds its own height and sweeps X from 0 to 1.
static Rig fixture(void) {
    static const int ticks[RIG_TAKES]={240,60,24,40,80,44,36,84,48};
    static const int mode[RIG_TAKES]={TAKE_LOOP,TAKE_STRIDE,TAKE_HOLD,TAKE_ONCE,TAKE_LOOP,TAKE_ONCE,TAKE_HOLD,TAKE_HOLD,TAKE_STRIDE};
    Rig r={.joints=1,.samples=RIG_TAKES*(STEPS+1),.frames=calloc(RIG_TAKES*(STEPS+1)*12,sizeof(float))};
    for(int t=0;t<RIG_TAKES;t++) {
        r.takes[t]=(Take){t*(STEPS+1),STEPS,ticks[t],mode[t],t==1?1.f:t==8?2.f:0.f};
        for(int s=0;s<=STEPS;s++) {
            float *m=r.frames+(t*(STEPS+1)+s)*12;
            m[0]=m[5]=m[10]=1;
            m[3]=(float)s/STEPS;
            m[7]=(float)t;
        }
    }
    return r;
}

static bool tick(Cast *c,const Rig *rig,const int *row,int count,float height) {
    int slots[CAST_MAX]={0};
    float tall[CAST_MAX];
    const Rig *rigs[1]={rig};
    for(int i=0;i<count;i++) tall[i]=height;
    return cast_update(c,row,slots,tall,(size_t)count,rigs);
}

static unsigned seed=1;
static int roll(int n) { seed=seed*1103515245u+12345u; return (int)((seed>>16)%(unsigned)n); }

// A plausible life: walk, run, hop, get hit, always one row per tick.
static void live(int id,int t,int *row) {
    static const int plan[][3]={{0,90,0},{1,70,900},{1,60,5200},{3,25,0},{1,40,2600},{5,60,300},{6,33,1500},{2,20,6000},{0,12,0},{4,80,0},{1,55,30},{7,55,0}};
    int at=(t+id*37)%600;
    for(int i=0;i<12;i++) {
        if(at<plan[i][1]) { row[0]=id; row[1]=plan[i][0]; row[2]=at; row[3]=plan[i][2]; return; }
        at-=plan[i][1];
    }
}

static int test_pacing(const Rig *rig) {
    // Step 600 ticks and draw once, or draw after every tick. Same pose.
    Cast a={0},b={0};
    float pa[12],pb[12];
    for(int t=0;t<600;t++) {
        int rows[5*4];
        for(int i=0;i<5;i++) live(i+1,t,rows+4*i);
        CHECK(tick(&a,rig,rows,5,1.4f) && tick(&b,rig,rows,5,1.4f));
        for(int i=0;i<5;i++) actor_pose(&b.list[i],rig,pb);
    }
    for(int i=0;i<5;i++) {
        actor_pose(&a.list[i],rig,pa); actor_pose(&b.list[i],rig,pb);
        CHECK(!memcmp(pa,pb,sizeof pa));
    }
    cast_clear(&a); cast_clear(&b);
    return 0;
}

static int test_order(const Rig *rig) {
    // Spawned and hidden neighbours shift the rows, never the pose.
    Cast alone={0},crowd={0};
    float pa[12],pb[12];
    for(int t=0;t<1500;t++) {
        int row[4],rows[CAST_MAX*4],n=0,extra=roll(100);
        live(7,t,row);
        for(int i=0;i<extra;i++) if(roll(3)) live(100+i,t,rows+4*n++);
        memcpy(rows+4*n++,row,sizeof row);
        for(int i=0;i<27;i++) if(roll(2)) live(300+i,t,rows+4*n++);
        CHECK(tick(&alone,rig,row,1,1.f) && tick(&crowd,rig,rows,n,1.f) && crowd.count==n);
        actor_pose(cast_find(&alone,7,0),rig,pa);
        actor_pose(cast_find(&crowd,7,0),rig,pb);
        CHECK(!memcmp(pa,pb,sizeof pa));
    }
    // A full stage can be replaced at once, and an empty one forgets it.
    int rows[CAST_MAX*4];
    for(int i=0;i<CAST_MAX;i++) live(1000+i,0,rows+4*i);
    CHECK(tick(&crowd,rig,rows,CAST_MAX,1.f) && crowd.count==CAST_MAX && !cast_find(&crowd,7,0));
    CHECK(tick(&crowd,rig,rows,0,1.f) && crowd.count==0);
    cast_clear(&alone);
    return 0;
}

static int test_fades(const Rig *rig) {
    // No change of clip moves a joint further than its fade allows, even when
    // a fade is itself interrupted.
    Cast c={0};
    float before[12],now[12];
    int clip=0,since=0,changes=0;
    float worst=0;
    for(int t=0;t<20000;t++) {
        if(t>0 && roll(9)==0) { clip=roll(8); since=0; changes++; } else since++;
        int row[]={3,clip,since,clip==1?roll(7000):0};
        CHECK(tick(&c,rig,row,1,1.f));
        actor_pose(&c.list[0],rig,now);
        // Takes differ by at most 8 in Y. The shortest fade is five ticks and
        // smoothstep moves at most 1.5 times the average.
        if(t>0) worst=fmaxf(worst,fabsf(now[7]-before[7]));
        memcpy(before,now,sizeof now);
    }
    CHECK(changes>1000 && worst>.5f && worst<=8.f*1.5f/5.f+.01f);
    cast_clear(&c);
    return 0;
}

static int test_states(const Rig *rig) {
    Cast c={0};
    for(int t=0;t<200;t++) { int row[]={1,CLIP_HURT,t,0}; CHECK(tick(&c,rig,row,1,1.f)); if(t==39) CHECK(c.list[0].shown==CLIP_HURT); }
    CHECK(c.list[0].shown==CLIP_IDLE); // Played once, then stands
    for(int t=0;t<200;t++) { int row[]={1,CLIP_ATTACK,t,1000}; CHECK(tick(&c,rig,row,1,1.f)); }
    CHECK(c.list[0].shown==CLIP_MOVE); // Still walking after the swing
    float m[12];
    for(int t=0;t<400;t++) { int row[]={1,CLIP_DIE,t,0}; CHECK(tick(&c,rig,row,1,1.f)); }
    actor_pose(&c.list[0],rig,m);
    CHECK(m[3]==1.f && m[7]==7.f);     // Lies in its last pose
    { int row[]={1,CLIP_DIE,0,0}; CHECK(tick(&c,rig,row,1,1.f)); }
    CHECK(c.list[0].age==0);           // A restart plays again
    // Walk at 60 ticks a metre, run at 48 ticks per two. Speeds that hover at
    // the limit must not flicker between them.
    int flips=0,last=-1;
    for(int t=0;t<900;t++) {
        int row[]={2,CLIP_MOVE,t,t<300?1500:t<600?6000:3100+(t%2)*120};
        CHECK(tick(&c,rig,row,1,1.f));
        if(t==299) CHECK(c.list[0].shown==CLIP_MOVE);
        if(t==599) CHECK(c.list[0].shown==CLIP_RUN);
        if(t>600) flips+=c.list[0].shown!=last;
        last=c.list[0].shown;
    }
    CHECK(flips<=2);
    cast_clear(&c);
    return 0;
}

static int test_stride(const Rig *rig) {
    // Phase follows distance: a model twice as tall takes half the steps.
    for(int tall=1;tall<=2;tall++) {
        Cast c={0};
        for(int t=0;t<=240;t++) { int row[]={5,CLIP_MOVE,t,1250}; CHECK(tick(&c,rig,row,1,(float)tall)); }
        CHECK(fabs(c.list[0].travel-2.5)<.02);
        float m[12];
        actor_pose(&c.list[0],rig,m);
        CHECK(fabs(m[3]-wrap(actor_seed(5)+c.list[0].travel/tall))<1e-4);
        cast_clear(&c);
    }
    // Legs never spin faster than four cycles a second.
    Cast c={0};
    for(int t=0;t<=120;t++) { int row[]={5,CLIP_MOVE,t,90000}; CHECK(tick(&c,rig,row,1,.5f)); }
    CHECK(c.list[0].travel<=4.*2.*.5+.8);
    cast_clear(&c);
    double low=1,high=0;
    for(int i=1;i<=64;i++) { low=fmin(low,actor_seed(i)); high=fmax(high,actor_seed(i)); }
    CHECK(low>=0 && high<1 && high-low>.9);
    return 0;
}

static int test_sheet(const Rig *rig) {
    // Check all three gait ranges, both when sampling and when a host bakes the sheet.
    float poses[SHEET*12],out[12];
    Rig baked=*rig;
    baked.crowd=poses; baked.ways[0]=1.f; baked.ways[1]=2.f;
    for(int row=0;row<SHEET;row++) {
        int start=row<48?0:row<160?48:160;
        int count=start==0?48:start==48?112:96;
        sheet_pose(rig,row,poses+row*12);
        sheet_pose(&baked,row,out);
        CHECK(fabsf(out[3]-(float)(row-start)/count)<1e-6f);
        CHECK(out[7]==(start==0?CLIP_IDLE:start==48?CLIP_MOVE:CLIP_RUN));
    }
    // Last sheet, including a loop from the last row, a partial step and
    // the middle of a walk-to-run fade. Packed rows must survive float storage.
    int base=SHEET_FAR-SHEET;
    float looks[][4]={{0,1,0,237.5f},{.25f,2,0,0},{.5f,3,0,0},{.5f,11.5f,0,0},{0,3,.99999f,0}};
    int rows[]={47+SHEET_FAR*(8*SHEET),76,184,184+SHEET_FAR*(104+8*SHEET),160};
    for(size_t i=0;i<sizeof rows/sizeof *rows;i++) {
        int code=gait_code(rig,base,looks[i]);
        CHECK(code==base+rows[i] && code==gait_code(&baked,base,looks[i]));
        CHECK((int)(float)code==code);
    }
    return 0;
}

int main(void) {
    Rig rig=fixture();
    int bad=test_pacing(&rig) || test_order(&rig) || test_fades(&rig) || test_states(&rig) || test_stride(&rig) || test_sheet(&rig);
    free(rig.frames);
    if(bad) return 1;
    puts("Actors passed | pacing, order, interrupted fades, one-shots, gait, stride and crowds");
    return 0;
}
