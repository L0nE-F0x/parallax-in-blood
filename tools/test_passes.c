#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdbool.h>
#define PX_PASS_STATS_ONLY
#include "../graphics/passes.h"

int main(void) {
    static PassStats stats;
    uint64_t row[P_STAGES+1]={0};
    assert(!passes_add(&stats,row));
    for(int i=0;i<=P_STAGES;i++) row[i]=1000*i;
    row[3]=1;
    assert(!passes_add(&stats,row) && stats.count==0);
    row[3]=3000;
    for(int i=0;i<PASS_SAMPLES;i++) assert(passes_add(&stats,row));
    row[0]=500;
    assert(passes_add(&stats,row));
    assert(stats.values[0][0]==500 && stats.values[0][1]==1000);
    assert(stats.values[P_OVERLAY][0]==1000);
    char report[2048];
    FILE *out=fmemopen(report,sizeof report,"w+");
    assert(out);
    passes_report(&stats,out);
    rewind(out);
    char line[160];
    assert(fgets(line,sizeof(line),out) && strstr(line,"2048 samples"));
    assert(fgets(line,sizeof(line),out) && strstr(line,"shadow | 0.0010 ms median"));
    fclose(out);
    puts("GPU stage ordering, invalid samples and bounded window passed");
}
