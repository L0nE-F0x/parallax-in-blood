// Only SDK modules are imported. Project resources arrive as data on stdin.
import {readFileSync} from 'node:fs';
import {inspectModel} from '../skin/model.js';
import {Run,initRunner} from '../runner/sim.js';
import {validateProp} from '../railway/props.js';

function bytes(uri){
  if(/^assets\/[0-9a-f]{64}\.(glb|wasm)$/.test(uri)&&process.argv[2])return readFileSync(process.argv[2]+'/'+uri);
  if(!uri.startsWith('data:'))throw new Error('Unknown resource');
  return Buffer.from(uri.slice(uri.indexOf(',')+1),'base64');
}
try{
  const scene=JSON.parse(readFileSync(0,'utf8'));
  const resources=scene.assets.filter(a=>a.uri).map(a=>[a.slot,a.uri]);
  if(scene.companion)resources.push(['companion',scene.companion]);
  let triangles=0,pixels=0,drawn=0,vertices=0,primitives=0;
  for(const [slot,uri] of resources){
    try{
      const stats=inspectModel(bytes(uri));
      if(slot==='companion'&&stats.bounds.width<1e-5)throw new Error('empty companion width');
      if(stats.bounds.max[1]-stats.bounds.min[1]<1e-5)throw new Error('zero height');
      const {min,max,width}=stats.bounds;
      if(scene.mode!=='runner'&&Math.hypot(width,max[2]-min[2])*.5>(max[1]-min[1])*10000)
        throw new Error('Model proportions exceed grid limits');
      const placements=scene.instances.concat(scene.scenery??[]).filter(r=>r.slot===slot&&(scene.mode!=='runner'||r.anchor));
      if(scene.mode==='runner')for(const item of placements)validateProp(item,stats);
      // The runner exposes up to eight active rows including mirrored repeats.
      drawn+=stats.triangles*(slot==='companion'?1:placements.length*(scene.mode==='runner'?8:1));
      if(drawn>5000000)throw new Error('Instance triangle budget exceeded');
      triangles+=stats.triangles;pixels+=stats.pixels;
      vertices+=stats.vertices;primitives+=stats.primitives;
      if(triangles>1500000||pixels>33554432||vertices>1500000||primitives>2048)
        throw new Error('combined browser geometry or image limit exceeded');
    }catch(e){throw new Error('Model '+slot+': '+e.message);}
  }
  const result={models:resources.length,vertices,primitives,triangles,pixels,instanceTriangles:drawn};
  if(scene.mode==='vale'||scene.mode==='custom'){
    const {initGuest,Guest}=await import('../guest/host.js');
    const module=initGuest(bytes(scene.wasm));
    if(scene.validationReplay){
      const {replay}=await import('../guest/replay.js');
      result.replay=replay(module,scene.instances,scene.validationReplay);
    }
    if(scene.hero){
      const {createActor}=await import('../skin/actors.js');
      const {createFox}=await import('../skin/fox.js');
      const fox=scene.character?createActor(bytes(scene.hero),scene.character.clips):await createFox(bytes(scene.hero));
      try{
        if(fox.bounds.max[1]-fox.bounds.min[1]<1e-5)throw new Error('Zero character height');
        fox.pose(0,0,'idle');
        const stats=fox.stats;
        result.models++;result.vertices+=stats.vertices;result.primitives+=stats.primitives;
        // Conservative budget counts the editor proxy too.
        result.triangles+=stats.triangles;result.instanceTriangles+=stats.triangles;result.pixels+=stats.pixels;
        if(result.instanceTriangles>5000000||result.vertices>1500000||result.triangles>1500000||
           result.primitives>2048||result.pixels>33554432)
          throw new Error('Character exceeds combined geometry or image limits');
      }finally{fox.dispose();}
    }
    if(scene.mode==='vale'){
      const {pilot}=await import('../guest/pilot.js');
      result.pilot=pilot(module,scene.instances,1);
    }else{
      const probe=new Guest(module,scene.instances,1);
      try{
        const kinds=new Set(scene.assets.map(a=>a.kind));
        for(let i=0;i<=4;i++){
          if(i)probe.step(1/120,{x:0,z:0,dash:false,action:false});
          if(probe.objects.some(o=>!(o.flags&1)&&!kinds.has(o.kindId)))
            throw new Error('Guest returned an unbound model kind');
        }
        result.startupTicks=probe.tick;
      }
      finally{probe.dispose();}
    }
  }
  if(scene.mode==='runner'){
    initRunner(bytes(scene.wasm));
    const run=new Run(scene.instances,0);
    result.sections=run.patterns.size;
    result.rows=Array.from(run.patterns.values()).reduce((n,v)=>n+v.length,0);
    // Up to two minutes of real Blood collision and score logic, steered by
    // typed path data. An arbitrary course need not match the demo layout.
    let last;
    for(let i=0;i<3600;i++){
      const r=run.rows.find(row=>row.distance>run.distance-9);
      if(!r)throw new Error('No next route marker');
      if(r.lane!==run.lane)run.input(r.lane<run.lane?'left':'right');
      if(r.action&&last!==r&&(r.distance-run.distance)/run.speed<=.4){
        run.input(r.action);last=r;
      }
      run.step(1/30);
      if(run.dead||run.events.some(e=>e.type==='block'))throw new Error('Test pilot hit an obstacle near '+Math.floor(run.distance)+' m');
      run.events.length=0;
    }
    result.pilot={ticks:run.tick,metres:Math.floor(run.distance),score:run.score,coins:run.coins};
    run.dispose();
  }
  process.stdout.write(JSON.stringify(result));
}catch(e){console.error(e.message);process.exitCode=1;}
