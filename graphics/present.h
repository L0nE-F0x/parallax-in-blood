// CPU timings at the SDL swap boundary, in nanoseconds. The presentation
// timestamp is when the driver returns control to us. It cannot tell us when
// the compositor or display scanned the image out.
#ifndef PX_PRESENT_H
#define PX_PRESENT_H

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

// Keep a whole --frames run or the tail of a longer interactive session.
enum { PRESENT_WARMUP=24, PRESENT_WINDOW=10000 };
enum { P_INTERVAL, P_BEFORE_DRAW, P_DRAW, P_LIMITER, P_SWAP, P_GPU, P_FIELDS };
typedef struct { uint64_t ns[P_FIELDS]; } PresentSample;
typedef struct {
    uint64_t swaps, previous, hitch_ns;
    PresentSample samples[PRESENT_WINDOW];
    uint64_t scratch[PRESENT_WINDOW]; // Used only after the final swap.
} PresentLog;

static uint64_t present_hitch_ns(int cap,double refresh) {
    double hz=cap>0?cap:(refresh>=1 && refresh<=10000?refresh:60);
    return (uint64_t)(1500000000.0/hz+0.5);
}

static size_t present_count(const PresentLog *log) {
    if(log->swaps<=PRESENT_WARMUP) return 0;
    uint64_t n=log->swaps-PRESENT_WARMUP;
    return n>PRESENT_WINDOW?PRESENT_WINDOW:(size_t)n;
}

static PresentSample *present_sample(PresentLog *log,uint64_t swap) {
    return &log->samples[(swap-PRESENT_WARMUP-1)%PRESENT_WINDOW];
}

// All four stamps come from the same monotonic clock. Even the first measured
// interval starts at a real swap return (the last warmup).
static void present_record(PresentLog *log,uint64_t draw,uint64_t ready,uint64_t swap,uint64_t end) {
    if(++log->swaps>PRESENT_WARMUP)
        *present_sample(log,log->swaps)=(PresentSample){{
            end-log->previous,draw-log->previous,ready-draw,swap-ready,end-swap,0
        }};
    log->previous=end;
}

// Attach delayed, available GL query results to the original frame. Never
// duplicate a stale result or wait for the last queries during shutdown.
static void present_gpu(PresentLog *log,uint64_t swap,uint64_t ns) {
    if(swap<=log->swaps && log->swaps-swap<present_count(log))
        present_sample(log,swap)->ns[P_GPU]=ns;
}

typedef struct { size_t count; uint64_t median,p95,p99,max; } PresentStats;

static int present_compare(const void *a,const void *b) {
    uint64_t x=*(const uint64_t *)a,y=*(const uint64_t *)b;
    return (x>y)-(x<y);
}

static PresentStats present_stats(PresentLog *log,int field) {
    uint64_t *v=log->scratch;
    size_t n=0,count=present_count(log);
    for(size_t i=0;i<count;i++) {
        uint64_t value=log->samples[i].ns[field];
        if(field!=P_GPU || value) v[n++]=value;
    }
    if(!n) return (PresentStats){0};
    qsort(v,n,sizeof(*v),present_compare);
    uint64_t lo=v[(n-1)/2],hi=v[n/2];
    return (PresentStats){n,lo+(hi-lo)/2,v[(n*95-1)/100],v[(n*99-1)/100],v[n-1]};
}

static void present_report(PresentLog *log,FILE *out) {
    size_t count=present_count(log),hitches=0,over60=0;
    uint64_t first=log->swaps-count+1,worst=first;
    for(size_t i=0;i<count;i++) {
        uint64_t ns=present_sample(log,first+i)->ns[P_INTERVAL];
        if(ns>log->hitch_ns) hitches++;
        if(ns>16666667) over60++;
        if(ns>present_sample(log,worst)->ns[P_INTERVAL]) worst=first+i;
    }
    fprintf(out,"Present | %" PRIu64 " swaps | warmup %d | window %zu | hitch >%" PRIu64
                " ns | %zu hitches | %zu over 16666667 ns\n",
            log->swaps,PRESENT_WARMUP,count,log->hitch_ns,hitches,over60);
    if(!count) return;
    static const char *const labels[P_FIELDS]={"interval","before_draw","draw","limiter","swap","gpu"};
    for(int field=0;field<P_FIELDS;field++) {
        PresentStats s=present_stats(log,field);
        if(!s.count) { fprintf(out,"Present %s | no samples\n",labels[field]); continue; }
        fprintf(out,"Present %s | %zu samples | %" PRIu64 " ns median | %" PRIu64
                    " ns p95 | %" PRIu64 " ns p99 | %" PRIu64 " ns max\n",
                labels[field],s.count,s.median,s.p95,s.p99,s.max);
    }
    fprintf(out,"Present worst | swap #%" PRIu64,worst);
    const PresentSample *row=present_sample(log,worst);
    for(int field=0;field<P_FIELDS;field++) {
        if(field==P_GPU && !row->ns[field]) fprintf(out," | gpu unavailable");
        else fprintf(out," | %s %" PRIu64 " ns",labels[field],row->ns[field]);
    }
    fputc('\n',out);
}
#endif
