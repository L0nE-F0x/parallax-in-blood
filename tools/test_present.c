#include <assert.h>
#include "../graphics/present.h"

static void emit(PresentLog *log,uint64_t interval) {
    uint64_t t=log->previous;
    present_record(log,t+2,t+8,t+10,t+interval);
}

int main(void) {
    assert(present_hitch_ns(30,60)==50000000);
    assert(present_hitch_ns(60,120)==25000000);
    assert(present_hitch_ns(0,120)==12500000);
    assert(present_hitch_ns(0,0)==25000000);
    PresentLog *log=calloc(1,sizeof(*log));
    assert(log && !present_count(log));
    log->hitch_ns=present_hitch_ns(60,60);
    for(int i=0;i<PRESENT_WARMUP;i++) emit(log,200000000);
    assert(!present_count(log) && !present_stats(log,P_INTERVAL).count);

    emit(log,25000000);
    const uint64_t first=PRESENT_WARMUP+1;
    const PresentSample *s=present_sample(log,first);
    assert(s->ns[P_BEFORE_DRAW]==2 && s->ns[P_DRAW]==6);
    assert(s->ns[P_LIMITER]==2 && s->ns[P_SWAP]==24999990);
    assert(present_stats(log,P_INTERVAL).median==25000000);
    present_gpu(log,first-1,8100); // delayed warmup
    present_gpu(log,first+1,8200); // not yet rendered
    assert(!present_stats(log,P_GPU).count);
    emit(log,25000001);
    present_gpu(log,first,9900);
    assert(s->ns[P_GPU]==9900 && present_stats(log,P_GPU).count==1);
    assert(!present_sample(log,first+1)->ns[P_GPU]);
    present_report(log,stdout);

    // The first two intervals are both outliers. The other 98 arrive in
    // descending order. Check nearest-rank tails and an even median.
    for(int i=98;i>0;i--) emit(log,100+i);
    PresentStats stats=present_stats(log,P_INTERVAL);
    assert(stats.count==100 && stats.median==150 && stats.p95==195);
    assert(stats.p99==25000000 && stats.max==25000001);
    for(int i=100;i<PRESENT_WINDOW;i++) emit(log,1000);
    assert(present_count(log)==PRESENT_WINDOW && present_stats(log,P_GPU).count==1);
    emit(log,42000);
    present_gpu(log,first,777); // the slot has since been reused
    assert(!present_stats(log,P_GPU).count);
    present_gpu(log,first+1,4321);
    assert(present_stats(log,P_GPU).median==4321);
    emit(log,42000);
    assert(present_count(log)==PRESENT_WINDOW && !present_stats(log,P_GPU).count);
    assert(present_stats(log,P_INTERVAL).max==42000);
    free(log);
    puts("Presentation intervals, split costs, query lag, rolling window and percentiles passed");
}
