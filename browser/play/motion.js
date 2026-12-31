// A replay window advances by exactly two Blood ticks per rendered frame.
// It measures host callback pacing, not the refresh rate of a physical screen.
export const MAX_MOTION=240;
export function startTick(end,count,limit){
  if(!Number.isInteger(count)||count<1||count>MAX_MOTION||!Number.isInteger(end)||end<2*count||end>limit)
    throw Error('Choose 1–240 frames and one ending tick in the plan, at least two ticks per frame.');
  return end-2*count;
}

function distribution(rows,key){
  const values=rows.map(r=>r[key]).filter(Number.isFinite).sort((a,b)=>a-b);
  if(!values.length)return null;
  const rank=p=>+values[Math.ceil(values.length*p)-1].toFixed(4);
  return {n:values.length,median:rank(.5),p95:rank(.95),p99:rank(.99),max:rank(1)};
}

// GPU queries can arrive later, repeat, or refer to a warm-up frame. Match
// the device-local render ID, tick and effect epoch before accepting one.
export function summarize(rows,samples){
  const first=rows[0],last=rows.at(-1);
  const byId=new Map(rows.map(r=>[r.renderId,r]));
  const matched=new Map();
  for(const s of samples){
    if(!Number.isInteger(s?.renderId))continue;
    const r=byId.get(s.renderId);
    if(r&&r.tick===s.tick&&r.epoch===s.epoch&&Number.isFinite(s.sceneMs)&&s.sceneMs>=0)matched.set(r.renderId,s);
  }
  const gpu=[...matched.values()];
  const sum=key=>rows.reduce((n,r)=>n+r[key],0);
  const peak=key=>Math.max(...rows.map(r=>r[key]));
  const costs={};
  for(const key of ['intervalMs','cpuMs','rulesMs','drawMs','streamMs','cullMs','bitmapPresentCpuMs','blitSubmitCpuMs'])
    costs[key]=distribution(rows,key);
  for(const key of ['sceneMs','shadowMs','lampsMs','nearMs','gatherMs','mainMs','landMs','shadowVisibilityMs','visibilityMs','effectsMs'])costs[key]=distribution(gpu,key);
  const worst=rows.reduce((a,b)=>b.cpuMs>a.cpuMs?b:a);
  return {
    from:first.tick-2,to:last.tick,frames:rows.length,ticksPerFrame:2,
    over33ms:rows.filter(r=>r.intervalMs>1000/30).length,
    worstCpuTick:worst.tick,costs,
    uploads:{stageBytes:sum('stageBytes'),computeBytes:sum('computeBytes'),visibilityBytes:sum('visibilityBytes'),instanceBytes:sum('instanceBytes'),
      fullInstanceBytes:sum('fullBytes'),instanceWrites:sum('writes'),cacheBytes:peak('cacheBytes')},
    stream:{cullMode:last.cullMode,shadowCullMode:last.shadowCullMode,visible:distribution(rows,'visible'),peakRegions:peak('regions'),peakPlacements:peak('placements'),
      peakLayerBytes:peak('layerBytes'),blockedFrames:rows.filter(r=>r.blocked).length},
    effects:{enabled:last.compute,peakParticles:peak('particles'),waveFrames:sum('waves'),dispatches:sum('dispatches')},
    gpu:{supported:last.supported,reason:last.reason,samples:gpu.length,unmeasured:rows.length-gpu.length}
  };
}

export function sample(tick,stats,layer,times){
  const region=layer?.stats,c=layer?.count,p=stats.profile;
  return {
    tick,...times,renderId:p?.renderId,epoch:p?.epoch,
    bitmapPresentCpuMs:p?.bitmapPresentCpuMs,blitSubmitCpuMs:p?.blitSubmitCpuMs,
    supported:!!p?.supported,reason:p?.reason||null,
    stageBytes:stats.upload??0,computeBytes:stats.effects?.upload??0,instanceBytes:region?.instanceBytes??0,fullBytes:region?.instanceFullBytes??0,
    cullMode:region?(region.cullMode??'blood'):'none',shadowCullMode:region?(region.shadowCullMode??'blood'):'none',
    visibilityBytes:region?.visibilityBytes??0,
    writes:region?.instanceWrites??0,cacheBytes:region?.instanceCacheBytes??0,
    streamMs:region?region.step+region.upload:null,cullMs:region?.cull,
    visible:region?.visible??0,regions:c?.live??0,placements:c?.placements??0,blocked:c?.blocked??0,
    compute:!!stats.effects,particles:stats.effects?.particles??0,waves:Number(!!stats.effects?.waves),
    dispatches:stats.effects?.dispatches??0,layerBytes:region?.bytes??0
  };
}
