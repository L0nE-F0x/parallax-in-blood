// Which pose each object shows. Pure state, no GL, no clock: everything
// follows from the rows a host sends per simulation tick. browser/skin/cast.js
// is the same logic and must give the same matrices.
#pragma once
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>

enum { RIG_TAKES=9, RIG_JOINTS=256, CAST_MAX=128 };
enum { TAKE_LOOP, TAKE_HOLD, TAKE_ONCE, TAKE_STRIDE };
enum { CLIP_IDLE, CLIP_MOVE, CLIP_DASH, CLIP_HURT, CLIP_CHEER, CLIP_ATTACK, CLIP_JUMP, CLIP_DIE, CLIP_RUN };

typedef struct { int first,steps,ticks,mode; float stride; } Take;
typedef struct {
    int joints,samples;
    Take takes[RIG_TAKES];
    float *frames;              // sample x joint x 12, model height 1
    float *crowd;               // SHEET poses that a host made for crowds, or NULL
    float ways[2];              // and how far their walk and run loops go, in model heights
} Rig;

typedef struct {
    int id,slot,clip,ticks,speed;
    int shown,age;              // Take on screen and its own ticks
    int since,fade;             // Cross-fade progress out of `from`
    float height;               // Metres. 0 until known
    double travel;              // Metres walked
    float *from;                // Pose at the last change
    int from_joints;
    bool seen;
} Performer;
typedef struct { Performer list[CAST_MAX]; int count; } Cast;

static const int fade_ticks[RIG_TAKES]={18,14,6,5,14,6,8,10,14};
enum { STILL_SPEED=60 };        // mm/s. Below this a walk would tread on the spot.

// Neighbours made from one model must not breathe and step in unison.
static double actor_seed(int id) {
    unsigned h=(unsigned)id*2654435761u;
    return ((h^(h>>15))&0xffffu)/65536.;
}

// Matrices blend linearly between samples at most 1/60 s apart.
static void rig_sample(const Rig *rig,int take,double cycle,float *out) {
    const Take *t=&rig->takes[take];
    double at=(cycle<0?0:cycle>1?1:cycle)*t->steps;
    int i=(int)at;
    if(i>=t->steps) i=t->steps-1;
    float mix=(float)(at-i);
    size_t n=(size_t)rig->joints*12;
    const float *a=rig->frames+(size_t)(t->first+i)*n,*b=a+n;
    for(size_t k=0;k<n;k++) out[k]=a[k]+(b[k]-a[k])*mix;
}

static double wrap(double x) { return x-floor(x); }

static void actor_pose(const Performer *p,const Rig *rig,float *out) {
    const Take *t=&rig->takes[p->shown];
    double cycle;
    if(t->mode==TAKE_STRIDE) cycle=wrap(actor_seed(p->id)+p->travel/(t->stride*(p->height>0?p->height:1.f)));
    else if(t->mode==TAKE_LOOP) cycle=wrap((p->shown==CLIP_IDLE?actor_seed(p->id):0.)+(double)p->age/t->ticks);
    else cycle=p->age>=t->ticks?1.:(double)p->age/t->ticks;
    rig_sample(rig,p->shown,cycle,out);
    if(p->since<p->fade && p->from && p->from_joints==rig->joints) {
        float u=(float)p->since/p->fade;
        u=u*u*(3.f-2.f*u);
        for(int k=0;k<rig->joints*12;k++) out[k]=p->from[k]+(out[k]-p->from[k])*u;
    }
}

// Walk or run by speed, with a dead band so the gait does not flicker.
static int actor_gait(const Performer *p,const Rig *rig) {
    if(p->speed<STILL_SPEED) return CLIP_IDLE;
    const Take *walk=&rig->takes[CLIP_MOVE],*run=&rig->takes[CLIP_RUN];
    if(walk->first==run->first || walk->mode!=TAKE_STRIDE || run->mode!=TAKE_STRIDE) return CLIP_MOVE;
    double slow=(double)walk->stride/walk->ticks,fast=(double)run->stride/run->ticks;
    double limit=sqrt(slow*fast)*120.*(p->height>0?p->height:1.f)*1000.;
    return p->speed>limit*(p->shown==CLIP_RUN?.9:1.1)?CLIP_RUN:CLIP_MOVE;
}

static int actor_take(const Performer *p,const Rig *rig,int *late) {
    *late=0;
    if(p->clip==CLIP_MOVE) return actor_gait(p,rig);
    const Take *t=&rig->takes[p->clip];
    if(t->mode==TAKE_ONCE && p->ticks>=t->ticks) { *late=p->ticks-t->ticks; return actor_gait(p,rig); }
    return p->clip;
}

static void actor_drop(Performer *p) { free(p->from); memset(p,0,sizeof *p); }

static void cast_clear(Cast *cast) {
    for(int i=0;i<cast->count;i++) actor_drop(&cast->list[i]);
    cast->count=0;
}

static Performer *cast_find(Cast *cast,int id,int hint) {
    if(hint<cast->count && cast->list[hint].id==id) return &cast->list[hint];
    for(int i=0;i<cast->count;i++) if(cast->list[i].id==id) return &cast->list[i];
    return NULL;
}

// Show a take that suits the new row. Fade from whatever is on screen, so an
// interrupted fade never jumps.
static bool actor_advance(Performer *p,const Rig *rig,const int *row) {
    bool again=row[1]!=p->clip || row[2]<p->ticks;
    int elapsed=again?row[2]:row[2]-p->ticks;
    Performer next=*p;
    next.clip=row[1]; next.ticks=row[2]; next.speed=row[3];
    int late=0,take=rig?actor_take(&next,rig,&late):row[1];
    bool change=take!=p->shown || (again && rig && rig->takes[take].mode!=TAKE_LOOP && rig->takes[take].mode!=TAKE_STRIDE);
    if(change && rig) {
        size_t bytes=(size_t)rig->joints*12*sizeof(float);
        float *pose=malloc(bytes);
        if(!pose) return false;
        actor_pose(p,rig,pose);
        free(p->from);
        next.from=pose; next.from_joints=rig->joints;
        next.fade=fade_ticks[take];
    }
    if(change) {
        next.shown=take;
        next.age=next.since=late?late:again?row[2]:0;
    } else { next.age+=elapsed; next.since+=elapsed; }
    if(next.since>next.fade) next.since=next.fade;
    // Past four steps a second legs only blur, so let the ground slip instead.
    double metres=(double)row[3]*elapsed/120000.;
    if(rig && next.height>0 && rig->takes[next.shown].mode==TAKE_STRIDE)
        metres=fmin(metres,4.*rig->takes[next.shown].stride*next.height*elapsed/120.);
    next.travel+=metres;
    *p=next;
    return true;
}

// rows: id, clip, ticks since the clip began, speed in mm/s. slots and heights
// follow the rows. A height of 0 keeps the last one known. rigs by slot.
static bool cast_update(Cast *cast,const int *rows,const int *slots,const float *heights,size_t n,const Rig *const *rigs) {
    for(int i=0;i<cast->count;i++) cast->list[i].seen=false;
    for(size_t i=0;i<n;i++) {
        const int *row=rows+4*i;
        Performer *p=cast_find(cast,row[0],(int)i);
        // A changed model starts afresh, like a new object.
        if(!p || p->slot!=slots[i] || p->seen) continue;
        p->seen=true;
        if(heights[i]>0) p->height=heights[i];
        if(!actor_advance(p,rigs[p->slot],row)) return false;
    }
    // Make room before adding, since a full stage can change all at once.
    for(int i=0;i<cast->count;) {
        if(cast->list[i].seen) { i++; continue; }
        actor_drop(&cast->list[i]);
        cast->list[i]=cast->list[--cast->count];
        memset(&cast->list[cast->count],0,sizeof(Performer));
    }
    for(size_t i=0;i<n;i++) {
        const int *row=rows+4*i;
        if(cast_find(cast,row[0],(int)i)) continue;
        if(cast->count==CAST_MAX) return false;
        Performer *p=&cast->list[cast->count++];
        *p=(Performer){.id=row[0],.slot=slots[i],.clip=row[1],.ticks=row[2],.speed=row[3],.shown=row[1],
            .age=row[2],.height=heights[i],.seen=true,.travel=(double)row[3]*row[2]/120000.};
        const Rig *rig=rigs[p->slot];
        int late=0;
        if(rig) p->shown=actor_take(p,rig,&late);
        if(late) p->age=late;
    }
    return true;
}

// Hundreds of figures share one sheet of poses for each model, which is made
// once: rows of standing, walking and running. A figure picks its rows from the
// body heights it has walked, so its steps fit the way at any speed, like the player's.
// host/actors.blood and browser/skin/cast.js have the same.
enum { SHEET=256, SHEET_FAR=4096 };
static const int gait_take[3]={CLIP_IDLE,CLIP_MOVE,CLIP_RUN},gait_first[3]={0,48,160},gait_many[3]={48,112,96};
static double sheet_cycle(const Take *t,int k,int many) {
    return t->mode==TAKE_HOLD || t->mode==TAKE_ONCE?1.:(double)k/many;
}
static void sheet_pose(const Rig *rig,int row,float *out) {
    size_t n=(size_t)rig->joints*12;
    if(rig->crowd) { memcpy(out,rig->crowd+(size_t)row*n,n*sizeof *out); return; }
    int g=row<gait_first[1]?0:row<gait_first[2]?1:2;
    rig_sample(rig,gait_take[g],sheet_cycle(&rig->takes[gait_take[g]],row-gait_first[g],gait_many[g]),out);
}
// How far a figure is in the loop of a gait, in rows.
static double gait_at(const Rig *rig,int g,double heights,double seed,double ticks) {
    const Take *t=&rig->takes[gait_take[g]];
    double way=rig->crowd && g?rig->ways[g-1]:t->stride;
    return wrap(seed+(t->mode==TAKE_STRIDE?heights/way:ticks/t->ticks))*gait_many[g];
}
static int gait_row(int g,double at) { return gait_first[g]+(int)(at+.5)%gait_many[g]; }
// look: body heights walked, gait + 4 x the one before + how far it has
// changed, seed, tick. Two rows of the sheet that starts at `first` and the share
// of the second in 16 parts, in one number that a float holds exactly: the older
// gait while a change lasts, else the next row of the loop, so slow steps are smooth.
static int gait_code(const Rig *rig,int first,const float *look) {
    int code=(int)look[1],now=(code&3)-1,before=(code>>2)-1;
    double at=gait_at(rig,now,look[0],look[2],look[3]);
    double u=look[1]-code;
    int left=(int)((1.-u*u*(3.-2.*u))*16.+.5);
    if(before>=0 && before!=now && left>0)
        return first+gait_row(now,at)+SHEET_FAR*(gait_row(before,gait_at(rig,before,look[0],look[2],look[3]))+SHEET*(left>15?15:left));
    int from=gait_first[now],many=gait_many[now],row=(int)at<many?(int)at:many-1,next=from+(row+1)%many;
    int part=(int)((at-row)*16.+.5);
    return first+(part>15?next:from+row+(part>0?SHEET_FAR*(next+SHEET*part):0));
}
