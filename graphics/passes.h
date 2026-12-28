// Opt-in, context-local timestamps for the coastal pipeline. A logical
// sample is a complete row of monotonically ordered timestamps. Never
// wait for a query and never mix rows when a GPU is behind.
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

enum { P_SHADOW,P_LAND,P_ACTORS,P_HISTORY,P_MIPS,P_FINISH,P_OVERLAY,P_STAGES,
       PASS_LAG=8, PASS_SAMPLES=2048, PASS_WARMUP=24 };

typedef struct {
    uint64_t values[P_STAGES][PASS_SAMPLES];
    uint64_t scratch[PASS_SAMPLES];
    size_t count;
} PassStats;

static bool passes_add(PassStats *stats,const uint64_t *ns) {
    for(int i=0;i<P_STAGES;i++) if(ns[i+1]<ns[i]) return false;
    if(ns[0]==ns[P_STAGES]) return false;
    for(int i=0;i<P_STAGES;i++)
        stats->values[i][stats->count%PASS_SAMPLES]=ns[i+1]-ns[i];
    stats->count++;
    return true;
}

static int passes_compare(const void *a,const void *b) {
    uint64_t x=*(const uint64_t *)a, y=*(const uint64_t *)b;
    return (x>y)-(x<y);
}

static void passes_report(PassStats *stats,FILE *out) {
    const char *names[P_STAGES]={"shadow","terrain_sky","actors_snow","history_mist","mips","finish","interface"};
    size_t n=stats->count>PASS_SAMPLES?PASS_SAMPLES:stats->count;
    fprintf(out,"GPU stages | %zu samples | warmup %d | asynchronous GL timestamps\n",n,PASS_WARMUP);
    if(!n) return;
    for(int i=0;i<P_STAGES;i++) {
        uint64_t *v=stats->scratch;
        memcpy(v,stats->values[i],n*sizeof(*v));
        qsort(v,n,sizeof(*v),passes_compare);
        double med=.5*((double)v[(n-1)/2]+(double)v[n/2]);
        fprintf(out,"GPU stage %s | %.4f ms median | %.4f ms p95 | %.4f ms max\n",
                names[i],med/1.e6,v[(95*n-1)/100]/1.e6,v[n-1]/1.e6);
    }
}

#ifndef PX_PASS_STATS_ONLY
typedef struct {
    PassStats stats;
    PFNGLQUERYCOUNTERPROC stamp;
    PFNGLDELETEQUERIESPROC release;
    GLuint id[PASS_LAG][P_STAGES+1];
    size_t slot,frames,missed;
    bool pending[PASS_LAG],recording;
} PassTimer;

static PassTimer *passes_init(void) {
    const char *setting=getenv("PARALLAX_PASSES");
    if(!setting || strcmp(setting,"1")) return NULL;
    PFNGLQUERYCOUNTERPROC stamp=(PFNGLQUERYCOUNTERPROC)SDL_GL_GetProcAddress("glQueryCounter");
    PFNGLDELETEQUERIESPROC release=(PFNGLDELETEQUERIESPROC)SDL_GL_GetProcAddress("glDeleteQueries");
    PFNGLGETQUERYIVPROC bits=(PFNGLGETQUERYIVPROC)SDL_GL_GetProcAddress("glGetQueryiv");
    GLint precision=0;
    if(bits) bits(GL_TIMESTAMP,GL_QUERY_COUNTER_BITS,&precision);
    PassTimer *t=stamp && release && precision>0?calloc(1,sizeof(*t)):NULL;
    if(!t) {
        fprintf(stderr,"GPU stages unavailable\n");
        return NULL;
    }
    t->stamp=stamp;
    t->release=release;
    for(int i=0;i<PASS_LAG;i++) {
        glGenQueries(P_STAGES+1,t->id[i]);
        if(!t->id[i][P_STAGES]) {
            for(int j=0;j<=i;j++) release(P_STAGES+1,t->id[j]);
            free(t);
            fprintf(stderr,"GPU stage query allocation failed\n");
            return NULL;
        }
    }
    return t;
}

static void passes_begin(PassTimer *t,bool coast) {
    if(!t) return;
    t->recording=false;
    if(!coast || ++t->frames<=PASS_WARMUP) return;
    size_t s=t->slot;
    if(t->pending[s]) {
        GLuint ready=0;
        glGetQueryObjectuiv(t->id[s][P_STAGES],GL_QUERY_RESULT_AVAILABLE,&ready);
        if(!ready) { t->missed++; return; }
        uint64_t ns[P_STAGES+1];
        for(int i=0;i<=P_STAGES;i++) {
            GLuint64 value;
            glGetQueryObjectui64v(t->id[s][i],GL_QUERY_RESULT,&value);
            ns[i]=value;
        }
        if(!passes_add(&t->stats,ns)) t->missed++;
        t->pending[s]=false;
    }
    t->recording=true;
    t->stamp(t->id[s][0],GL_TIMESTAMP);
}

static void passes_end(PassTimer *t,int stage) {
    if(!t || !t->recording) return;
    t->stamp(t->id[t->slot][stage+1],GL_TIMESTAMP);
    if(stage==P_OVERLAY) {
        t->pending[t->slot]=true;
        t->slot=(t->slot+1)%PASS_LAG;
        t->recording=false;
    }
}

static void passes_close(PassTimer *t) {
    if(!t) return;
    size_t pending=0;
    for(int i=0;i<PASS_LAG;i++) {
        pending+=t->pending[i];
        t->release(P_STAGES+1,t->id[i]);
    }
    passes_report(&t->stats,stderr);
    fprintf(stderr,"GPU stages | %zu missed | %zu pending at shutdown\n",t->missed,pending);
    free(t);
}
#endif
