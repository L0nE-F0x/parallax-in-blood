// Render-thread history for the six ordered 4x4 instance batches. No caller
// pointer survives a draw. Matrices are column major, output rows are vec4.
#pragma once
#include <math.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

enum { PX_MOTION_MAX=512, PX_MOTION_GROUPS=6 };
typedef struct {
    float previous[PX_MOTION_MAX][16];
    float rows[PX_MOTION_MAX][12];
    int count[PX_MOTION_GROUPS];
} PxMotion;

static bool motion_valid(const float *m) {
    for(int i=0;i<16;i++) if(!isfinite(m[i]) || fabsf(m[i])>100000.f) return false;
    double det=0;
    for(int k=0;k<3;k++) {
        int i=(k+1)%3,j=(k+2)%3;
        det+=m[k]*((double)m[4+i]*m[8+j]-(double)m[4+j]*m[8+i]);
    }
    return fabs(det)>=1.e-9 && m[3]==0 && m[7]==0 && m[11]==0 && m[15]==1;
}

// previous * inverse(current), in world metres. Cofactors also support
// non-uniformly scaled bones. An all-zero record asks for a fresh sample.
static bool motion_map(float *out,const float *now,const float *old) {
    if(!motion_valid(now) || !motion_valid(old)) return false;
    double distance2=0,adj[3][3];
    for(int i=0;i<3;i++) {
        double d=now[12+i]-old[12+i];
        distance2+=d*d;
        int a=(i+1)%3*4,b=(i+2)%3*4;
        for(int j=0;j<3;j++) {
            int u=(j+1)%3,v=(j+2)%3;
            adj[i][j]=(double)now[a+u]*now[b+v]-(double)now[a+v]*now[b+u];
        }
    }
    if(distance2>144.) return false;
    double det=now[0]*adj[0][0]+now[1]*adj[0][1]+now[2]*adj[0][2];
    if(fabs(det)<1.e-9) return false;
    for(int i=0;i<3;i++) {
        double t=old[12+i];
        for(int j=0;j<3;j++) {
            double v=(old[i]*adj[0][j]+old[4+i]*adj[1][j]+old[8+i]*adj[2][j])/det;
            if(fabs(v)>64.) return false;
            out[4*i+j]=(float)v;
            t-=v*now[12+j];
        }
        out[4*i+3]=(float)t;
    }
    return true;
}

static bool motion_update(PxMotion *m,const float *data,size_t n,const int *groups,bool continuous) {
    if(!groups || (n && !data) || n%16 || n/16>PX_MOTION_MAX) return false;
    size_t total=0;
    for(int g=0;g<PX_MOTION_GROUPS;g++) {
        if((unsigned)groups[g]>256) return false;
        total+=(size_t)groups[g];
    }
    if(total!=n/16) return false;
    // Changing topology invalidates all slots for one frame. Debris can
    // compact/reorder without a count change, so never infer its identity.
    bool stable=continuous && !memcmp(groups,m->count,sizeof(m->count));
    for(size_t i=0;i<total;i++) {
        const float *now=data+16*i;
        if(!stable || i<(size_t)groups[0] || !motion_map(m->rows[i],now,m->previous[i]))
            memset(m->rows[i],0,sizeof(m->rows[i]));
        memcpy(m->previous[i],now,sizeof(m->previous[i]));
    }
    memcpy(m->count,groups,sizeof(m->count));
    return true;
}
