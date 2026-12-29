// node browser/play/checks/compute.cjs [new-capture-directory]
// Uses a private offline file and a real multisampled WebGPU render pass.
// PARALLAX_GPU_ARGS replaces the default software adapter launch flags.
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {pathToFileURL}=require('node:url');
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||
  ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=swiftshader','--use-vulkan=swiftshader',
   '--enable-features=Vulkan','--enable-unsafe-webgpu','--enable-unsafe-swiftshader'];

// Optional private fixture. Replay this adapter's launch vectors through
// the portable Blood implementation without a GPU or the full workspace.
function writeParity(dir,{launch,samplesAt,boxes,opened,born}){
  const sdk=path.resolve(__dirname,'../../..'),root=path.join(dir,boxes?'parity-solids':'parity'),play=path.join(root,'play');
  const version=/toolchain:\s*"(\d+\.\d+\.\d+)"/.exec(fs.readFileSync(path.join(sdk,'workspace.blood'),'utf8'));
  if(!version||launch.length!==84||samplesAt.length!==6)throw Error('Unexpected particle fixture or toolchain');
  fs.mkdirSync(root);fs.mkdirSync(play);
  fs.writeFileSync(path.join(root,'workspace.blood'),'Workspace { members: ["play"], toolchain: "' + version[1] + '" }\n');
  for(const name of ['package.blood','particle_contact.blood'])
    fs.copyFileSync(path.join(sdk,'play',name),path.join(play,name));
  const literal=x=>{
    if(!Number.isFinite(x)||Math.abs(x)>100000)throw RangeError('Invalid fixture value');
    return x.toFixed(11)+'f32';
  };
  const ticks=samplesAt.map(s=>s.tick+'u32').join(','),lines=['namespace play'];
  if(boxes){
    const fields=['x','y','z','sin','half_x','half_y','half_z','cos'];
    const rows=boxes.map(b=>'ParticleBox { '+fields.map((name,j)=>name+': '+literal(b[j])).join(',')+',id:'+b[8]+' }');
    lines.push('priv const WALLS:[ParticleBox;4]=['+rows+']');
  }
  // Small independent tests localize errors and cap literal array sizes.
  for(let start=0;start<launch.length;start+=14){
    const rows=launch.slice(start,start+14);
    const starts=rows.map(p=>'SurfaceParticle { '+['x','y','z','vx','vy','vz'].map(k=>k+': '+literal(p[k])).join(',')+' }');
    const bounce=rows.map(p=>literal(p.response===1 ? .34 : 0));
    const data=samplesAt.flatMap(s=>s.sample.slice(start,start+14));
    const expected=data.flatMap(p=>p.slice(0,12)).map(literal);
    const ids=boxes?data.map(p=>p[12]+'u32'):[];
    lines.push('test "WebGPU landing parity '+start+' to '+(start+13)+'" {',
      '    let particles=['+starts.join(',')+']',
      '    let bounce=['+bounce.join(',')+']',
      '    let ticks=['+ticks+']',
      '    let expected=['+expected.join(',')+']',
      ...boxes?['    let ids=['+ids+']']:[],
      '    let tick='+(born??1)+'u32',
      '    for t in 0u64..6 {',
      (boxes?'        for k in tick..ticks[t] {':'        for _ in tick..ticks[t] {'),
      '            for i in 0u64..14 {',
      ...boxes?[
      '                if k+1<'+opened+' { assert box_step(mut particles[i],ParticlePlane { restitution:bounce[i] },WALLS) }',
      '                else { assert box_step(mut particles[i],ParticlePlane { restitution:bounce[i] },WALLS[2..3]) }']:
      ['                assert contact_step(mut particles[i],ParticlePlane { restitution:bounce[i] })'],
      '            }',
      '        }',
      '        tick=ticks[t]',
      '        for i in 0u64..14 {',
      '            let p=particles[i]',
      ...boxes?['            assert p.collider==ids[t*14+i]']:[],
      '            let actual=[p.x,p.y,p.z,p.vx,p.vy,p.vz,p.hits.to_f32(),p.since.to_f32(),p.impact'+
        (boxes?',p.normal[0],p.normal[1],p.normal[2]':'')+']',
      '            for j in 0u64..'+(boxes?12:9)+' {',
      '                assert (actual[j]-expected[(t*14+i)*'+(boxes?12:9)+'+j]).abs()<0.00005',
      '            }',
      '        }',
      '    }',
      '}');
  }
  fs.writeFileSync(path.join(play,'contacts_tests.blood'),lines.join('\n')+'\n');
}

async function check({source,skipTiming}){
  const {ComputeEffects}=await import('data:text/javascript;base64,'+source);
  const ok=(valid,message)=>{if(!valid)throw Error(message);};
  const near=(x,y,what)=>ok(Math.abs(x-y)<1e-6,what+' expected '+y+' got '+x);
  const adapter=await navigator.gpu?.requestAdapter({powerPreference:'high-performance'});
  ok(adapter,'No WebGPU adapter');
  const timing=!skipTiming&&adapter.features.has('timestamp-query');
  const d=await adapter.requestDevice({requiredFeatures:timing?['timestamp-query']:[]}),failures=[];
  d.onuncapturederror=e=>failures.push(e.error.message);
  d.pushErrorScope('validation');
  const W=384,H=288,format='rgba8unorm',samples=4;
  const fx=new ComputeEffects(d,format,samples),stats=fx.stats;
  for(const shader of fx.shaders){
    const {messages}=await shader.getCompilationInfo();
    for(const msg of messages)ok(msg.type!=='error',shader.label+' '+msg.lineNum+' '+msg.message);
  }
  const valid=async()=>{
    const error=await d.popErrorScope();
    if(error)throw Error(error.message);
    ok(!failures.length,failures.join('\n'));
  };
  await valid();
  d.pushErrorScope('validation');
  const tex=(format,sampleCount,usage=0)=>d.createTexture({size:[W,H],format,sampleCount,usage:GPUTextureUsage.RENDER_ATTACHMENT|usage});
  const color=tex(format,samples),dest=tex(format,1,GPUTextureUsage.COPY_SRC),depth=tex('depth24plus',samples);
  const read=size=>d.createBuffer({size,usage:GPUBufferUsage.COPY_DST|GPUBufferUsage.MAP_READ});
  const trace=read(stats.traceBytes),impact=read(stats.contactBytes),screen=read(W*H*4),shots={};
  let contacts;
  const map=async b=>{await b.mapAsync(GPUMapMode.READ);const t=b.getMappedRange().slice(0);b.unmap();return t;};
  const f=new Float32Array(128),w=new Float32Array(64),ink=new Float32Array(12);
  const stage={frame:f,wake:w,sprites:{data:ink,count:0},basis:new Float32Array([1,0,0,0,.8,-.6,0,.6,.8]),
    effectEpoch:0,options:{ground:true}};
  f[63]=4;f[79]=.6;
  f[0]=.25;f[5]=.8/3;f[9]=-.6/3;f[6]=-.6/16;f[10]=-.8/16;f[15]=1;
  const target=occlude=>({colorAttachments:[{view:color.createView(),resolveTarget:dest.createView(),
      clearValue:[0,0,0,1],loadOp:'clear',storeOp:'discard'}],depthStencilAttachment:{view:depth.createView(),
      depthLoadOp:'clear',depthClearValue:occlude?0:1,depthStoreOp:'discard'}});
  async function frame(tick,image,occlude=false){
    stage.effectTick=tick;
    const enc=d.createCommandEncoder();
    fx.step(enc,stage);
    if(image){
      const pass=enc.beginRenderPass(target(occlude));
      fx.draw(pass);pass.end();
      enc.copyTextureToBuffer({texture:dest},{buffer:screen,bytesPerRow:W*4},[W,H]);
    }
    fx.trace(enc,trace,impact);
    d.queue.submit([enc.finish()]);
    const values=new Float32Array(await map(trace));
    contacts=new Float32Array(await map(impact));
    ok(contacts.every(Number.isFinite),'Non-finite impact');
    ok(values.every(Number.isFinite),'Non-finite simulation');
    let active=0;
    for(let i=base+3;i<values.length;i+=12)active+=+(values[i]>0);
    ok(active===stats.particles,'GPU lifetime mismatch at '+tick+' '+active+' '+stats.particles);
    if(image){
      const rgba=new Uint8ClampedArray(await map(screen));
      let painted=0;
      for(let i=2;i<rgba.length;i+=4)if(rgba[i]>6)painted++;
      const canvas=document.createElement('canvas');
      canvas.width=W;canvas.height=H;
      canvas.getContext('2d').putImageData(new ImageData(rgba,W,H),0,0);
      shots[image]={painted,png:canvas.toDataURL().split(',')[1]};
    }
    return values;
  }
  const side=stats.side,base=4*side*side,mid=(side*side/2+side/2)*4;
  function sample(values){
    let energy=0,peak=0,radius=0;
    for(let i=0;i<base;i+=4){
      const h=values[i],u=values[i+1],v=values[i+2],foam=values[i+3];
      ok(Math.abs(h)<=.18001&&Math.abs(u)<=2&&Math.abs(v)<=2&&foam>=0&&foam<=1,'Out of bounds');
      const e=h*h+1.2/9.81*(u*u+v*v);
      const x=i/4%side-side/2,z=Math.floor(i/4/side)-side/2;
      radius+=e*Math.hypot(x,z)*stats.cell;
      energy+=e;peak=Math.max(peak,Math.abs(h));
    }
    return {energy,peak,radius:radius/Math.max(energy,1e-20)};
  }
  const exact=(a,b,why)=>ok(a.every((v,i)=>v===b[i]),why);
  const clear=v=>ok(v.every(x=>x===0),'Stale values');
  clear(await frame(0));
  w[59]=1;
  const first=await frame(1);
  ok(stats.particles===56&&stats.impulses===1,'Contact not received');
  w[59]=0;
  const second=await frame(2);
  const r=1/(2.6*2.6),k=1/(120*stats.cell);
  near(first[mid],.083,'Central height');
  near(first[mid+4],.083*(1-r)*Math.exp(-r),'Neighbour height');
  const flux=.986*9.81*k*(.083-first[mid+4]);
  near(second[mid],.997*(.083-4*1.2*k*flux),'Divergence');
  near(second[mid+1],flux,'Flow');
  near(second[base],first[base]+first[base+4]*.992/120,'Spray X');
  near(second[base+5],first[base+5]*.999-9.81/120,'Gravity');
  const later=await frame(25,'spray');
  ok(stats.draws===2&&shots.spray.painted>100,'Missing surface or spray');
  exact(await frame(25,'depth',true),later,'Pause advanced');
  ok(!stats.dispatches&&!shots.depth.painted,'Effects bypassed depth');
  // Independent two-pass, double precision solve for one contact in
  // still water. Evolve face velocities first, then integrate fluxes.
  function reference(tick){
    const n=side*side,h=new Float64Array(n),u=new Float64Array(n),v=new Float64Array(n);
    const mask=new Float64Array(n);
    for(let i=0;i<n;i++){
      const x=i%side,z=Math.floor(i/side);
      const square=((x-side/2)**2+(z-side/2)**2)/(2.6*2.6);
      h[i]=.083*(1-square)*Math.exp(-square);
      const a=Math.min(1,Math.min(x,z,side-1-x,side-1-z)/9);
      mask[i]=.76+.24*a*a*(3-2*a);
    }
    for(let t=1;t<tick;t++){
      for(let i=0;i<n;i++){
        u[i]=.986*(u[i]+9.81*k*(h[i]-(i%side===side-1?0:h[i+1])));
        v[i]=.986*(v[i]+9.81*k*(h[i]-(i>=n-side?0:h[i+side])));
      }
      for(let i=0;i<n;i++){
        const a=i%side?u[i-1]:-.986*9.81*k*h[i];
        const b=i>=side?v[i-side]:-.986*9.81*k*h[i];
        h[i]=.997*(h[i]+1.2*k*(a+b-u[i]-v[i]));
      }
      for(let i=0;i<n;i++){
        h[i]*=mask[i];u[i]*=mask[i];v[i]*=mask[i];
      }
    }
    return [h,u,v];
  }
  let maxError=0;
  const series=[sample(first),sample(later)];
  for(let t=55;t<=265;t+=30){
    const values=await frame(t,t===85?'rings':null);
    series.push(sample(values));
    if(t===85){
      ok(!stats.particles&&stats.draws===1&&shots.rings.painted>100,'Missing wave');
      reference(85).forEach((component,j)=>{
        for(let i=0;i<component.length;i++)maxError=Math.max(maxError,Math.abs(component[i]-values[4*i+j]));
      });
      ok(maxError<1e-5,'CPU mismatch '+maxError);
    }
  }
  ok(series[3].radius>series[0].radius+1,'No propagation');
  ok(series.at(-1).energy<series[0].energy*.15,'No damping');
  let boundary;
  for(let t=295;t<=505;t+=30){
    const values=await frame(t);
    if(t===415)boundary=sample(values);
  }
  ok(boundary.energy<series.at(-1).energy*.07,'Wave reflected back into field');
  ok(!stats.waves&&!stats.particles,'Dormant patch still active');
  w[59]=1;
  exact(first.subarray(0,base),(await frame(506)).subarray(0,base),'Stale water');
  clear(await frame(0));
  w[59]=1;await frame(1);w[59]=0;
  exact(await frame(25),later,'Batching changed tick results');
  stage.effectEpoch++;
  clear(await frame(25));
  w[59]=2;
  let crowded;
  for(let t=26;t<=41;t++)crowded=await frame(t);
  const saturation=sample(crowded);
  ok(stats.particles===stats.particleCapacity&&stats.overwrites===128,'Unbounded pool');
  w[59]=0;
  clear(await frame(72));
  w[63]=1;
  for(let t=73;t<=102;t++){
    f[76]+=.18;
    await frame(t);
  }
  ok(fx.gx>-side/2&&stats.waves&&stats.particles,'Moving trail did not follow');
  f[76]+=50;
  clear(await frame(103));
  f[63]=1;w[59]=2;
  clear(await frame(104));clear(await frame(105,'dry'));
  ok(!stats.dispatches&&!stats.draws&&!shots.dry.painted,'Dry work');
  stage.sprites.count=1;
  ink.set([0,.5,0,.2,1,.5,.25,1,0,12,1,0]);
  await frame(106);await frame(108,'spark');
  ok(stats.draws===1&&stats.particles===12&&!stats.waves&&shots.spark.painted>10,'Missing authored burst');
  stage.sprites.count=0;
  f[63]=20;
  clear(await frame(109));clear(await frame(110));
  f[63]=4;stage.land={};
  clear(await frame(111));
  stage.land=null;stage.options.ground=false;
  clear(await frame(112));
  stage.options.ground=true;
  w[56]=Infinity;
  clear(await frame(113));clear(await frame(114));
  // Three actual layers, including a seed that would lose precision as
  // f32. A water contact at their birth must leave all layers intact.
  stage.effectRuleIds=[101,45,92];
  stage.effectTriggers=[{event:1,subject:0},{event:2,subject:9},{event:1,subject:0}];
  const events=[
    [0,1,0,7,4294967295,-2.15,0,0,56],
    [1,1,4,9,456,0,0,0,88],
    [2,1,8,13,134,2.15,0,0,70]
  ];
  function authored(tick,image){
    const active=events.filter(e=>tick>=e[1]&&tick-e[1]<e[8]);
    const rows=stage.effectSources=new Float64Array(32);
    rows.set([tick,active.length,active.filter(e=>e[1]===tick).length,+(tick===1),+(tick>=1)]);
    active.forEach((e,i)=>rows.set(e,5+i*9));
    return frame(tick,image);
  }
  w.fill(0);f[76]=0;f[78]=0;
  clear(await authored(0));
  w[59]=1;await authored(1);
  ok(stats.particles===56+108&&stats.added===3&&stats.dropped===1&&stats.rejected===1,'Contact masked a layer');
  w[59]=0;
  const shared=await authored(25,'together');
  ok(stats.dropped===0&&stats.rejected===1&&stats.waves,'Lost rejection history');
  clear(await authored(0));
  stage.sprites.count=1;
  await authored(1);
  const isolated=await authored(25,'authored');
  ok(stats.particles===108&&!stats.waves&&shots.authored.painted>100,'Layer count or image');
  ok(stats.sources.map(e=>e.alive).join(',')==='36,24,48','Source ownership');
  ok(stats.sources.map(e=>e.ruleId).join(',')==='101,45,92'&&stats.sources[0].seed===4294967295&&
    stats.sources[2].age===24&&stats.sources[2].object===13,'Source identity');
  exact(isolated.subarray(base,base+108*12),shared.subarray(base+56*12),'Water changed authored particles');
  exact(await authored(25),isolated,'A repaint emitted twice');
  ok(!stats.dispatches&&stats.steps===0,'A repaint advanced a source');
  const sources=structuredClone(stats.sources);
  clear(await authored(0));
  for(let t=4;t<25;t+=4)await authored(t);
  exact(await authored(25),isolated,'Authored batching changed particles');
  stage.effectEpoch++;
  exact(await authored(25),isolated,'Cut did not recover live sources');
  ok(stats.steps===1&&stats.dispatches===1,'Cut replayed unrelated steps');
  await authored(55);await authored(57);
  ok(stats.sources[0].ruleId===45&&stats.sources[1].alive===48&&stats.particles===72,'Layer retirement');
  await authored(71);
  ok(stats.sources.length===1&&stats.particles===24,'Splash retirement');
  await authored(89);
  ok(stats.sources.length===0&&stats.particles===0&&stats.rejected===1,'Dust retirement');
  clear(await authored(0));
  stage.effectRuleIds=null;stage.sprites.count=0;
  events[1][1]=7;events[2][1]=14;
  const staggered=await authored(30);
  ok(stats.sources.every(e=>e.ruleId===null)&&stats.sources[2].age===16,'Missing sidecar or staggered birth');
  clear(await authored(0));
  for(const t of [1,6,7,13,14,19])await authored(t);
  exact(await authored(30),staggered,'Staggered birth ticks changed with frame rate');
  await authored(89);
  ok(stats.steps===1&&stats.particles===24&&stats.sources[0].age===82,'Long gap reconstruction');
  stage.effectEpoch++;stage.effectSources=null;
  clear(await frame(89));
  ok(!stats.sources.length&&!stats.rejected,'Stale sources after continue');
  for(const invalid of [new Float64Array(31),[89,4,...Array(30).fill(0)],[89,1,1,0,0,...events[0],...Array(18).fill(0)]]){
    let rejected=false;
    try{fx.sources({effectSources:invalid},89);}catch(e){rejected=e instanceof RangeError;}
    ok(rejected,'Malformed or expired layer accepted');
  }
  // Force ring reuse while the three authored records still exist. They
  // stay inspectable with zero live slots until their Blood lifetimes end.
  stage.effectEpoch++;
  for(const e of events)e[1]=1;
  clear(await authored(0));
  w[59]=1;
  for(let tick=1;tick<=17;tick++)await authored(tick);
  ok(stats.particles===stats.particleCapacity&&stats.sources.length===3&&
    stats.sources.every(e=>e.alive===0),'Overwritten slots still attributed');
  w[59]=0;
  for(let size=0;size<3;size++){
    clear(await authored(0));
    events.forEach((e,i)=>e[2]=i*3+size);
    await authored(1);
    const values=await authored(29);
    ok(stats.sources.every(e=>e.alive===[36,24,48][size]),'Preset scale');
    stage.effectEpoch++;
    exact(await authored(29),values,'Preset replay');
  }
  stage.effectSources=null;stage.effectEpoch++;
  clear(await frame(29));
  // Follow one dry plane down to impact and compare the flight with an
  // independent integration of play.contact_step from actual launch data.
  f[63]=1;
  events.forEach((e,i)=>e[2]=[0,4,8][i]);
  clear(await authored(0));
  const birth=await authored(1);
  const owners=stats.sources.flatMap(e=>Array(e.alive).fill(e));
  const referenceDrops=owners.map((e,i)=>{
    const j=base+i*12;
    return {x:birth[j],y:birth[j+1],z:birth[j+2],vx:birth[j+4],vy:birth[j+5],vz:birth[j+6],
      hits:0,since:0,impact:0,response:e.response};
  });
  const launch=structuredClone(referenceDrops);
  ok(stats.contacts&&stats.sources.map(e=>e.response).join(',')==='1,0,2','Plane response selection');
  ok(stats.sources[1].event===2&&stats.sources[1].subject===9,'Trigger metadata');
  function integrate(p){
    if(!p.response)return;
    if(p.hits){
      p.since++;
      if(p.y===.014&&!p.vx&&!p.vy&&!p.vz)return;
    }
    p.vx*=.992;p.vz*=.992;p.vy=p.vy*.999-9.81/120;
    const crossing=p.vy<0?(.014-p.y)/p.vy:Infinity;
    const delta=Math.min(1/120,crossing);
    p.x+=p.vx*delta;p.y+=p.vy*delta;p.z+=p.vz*delta;
    if(crossing<=1/120){
      p.y=.014;p.impact=-p.vy;p.since=0;p.hits++;
      if(p.response===1&&p.hits===1&&p.impact>=.35){
        p.vx*=.58;p.vz*=.58;p.vy=p.impact*.34;
        const rest=1/120-crossing;
        p.x+=p.vx*rest;p.y+=p.vy*rest;p.z+=p.vz*rest;
      }else p.vx=p.vy=p.vz=0;
    }
  }
  let last=1,contactError=0;
  const samplesAt=[];
  for(const tick of [15,31,39,45,50,55]){
    for(;last<tick;last++)referenceDrops.forEach(integrate);
    const values=await authored(tick,tick===45?'landing':null);
    let bounces=0,rings=0,resting=0;
    const sample=[];
    for(let i=0;i<owners.length;i++){
      const j=base+i*12,b=owners[i].bounds,p=referenceDrops[i],k=i*4;
      for(let axis=0;axis<3;axis++)ok(b.min[axis]<=values[j+axis]&&b.max[axis]>=values[j+axis],'Particle escaped bounds');
      if(!p.response){
        ok(contacts[k]===0&&contacts[k+1]===0,'Dust hit the ground');
        continue;
      }
      const actual=[...values.slice(j,j+3),...values.slice(j+4,j+7),...contacts.slice(k+1,k+4)];
      const expected=[p.x,p.y,p.z,p.vx,p.vy,p.vz,p.hits,p.since,p.impact];
      actual.forEach((v,n)=>contactError=Math.max(contactError,Math.abs(v-expected[n])));
      ok(values[j+1]>=.013999,'Plane penetration');
      if(p.response===1&&p.hits===1)bounces++;
      if(p.hits===2)resting++;
      if(p.response===2&&p.hits&&p.since<10)rings++;
      sample.push(actual);
    }
    samplesAt.push({tick,bounces,rings,resting,sample});
    if(tick===45){
      ok(bounces&&rings&&shots.landing.painted>100,'Missing bounce or impact');
      const hits=contacts.slice();
      stage.effectEpoch++;
      exact(await authored(tick),values,'Cut changed landing positions');
      exact(contacts,hits,'Cut changed landing state');
    }
  }
  ok(contactError<.00005,'Contact mismatch '+contactError);
  ok(samplesAt.at(-1).resting>0,'No spark came to rest');
  const contact={contactError,launch:launch.filter(p=>p.response),samplesAt};
  for(const mode of ['off','land','hidden','absent','harmful','unknown']){
    f[63]=mode==='absent'?5:mode==='harmful'?20:mode==='unknown'?8:1;
    stage.land=mode==='land'?{}:null;stage.options.ground=mode!=='hidden';
    stage.effectContacts=mode!=='off';
    await authored(45,mode==='off'?'airborne':null);
    ok(!stats.contacts&&stats.sources.every(e=>!e.response)&&contacts.every(x=>x===0),'Unwanted plane '+mode);
  }
  stage.effectContacts=true;stage.options.ground=true;stage.land=null;f[63]=1;
  events[0][6]= -2;
  await authored(45);
  ok(stats.contacts&&!stats.sources[0].response&&contacts[0]===0,'Moved an underground emitter to the floor');
  stage.effectSources=null;stage.effectEpoch++;
  clear(await frame(45));
  ok(contacts.every(x=>x===0),'Stale contacts on reset');
  const assertions=structuredClone(stats);
  // Optional GPU timestamps for this isolated effects-only workload.
  // Query resolution, readback, presentation and startup are excluded.
  let profile=null;
  if(timing){
    const count=32,warmup=8,bytes=count*4*8;
    const querySet=d.createQuerySet({type:'timestamp',count:count*4});
    const stamps=d.createBuffer({size:bytes,usage:GPUBufferUsage.QUERY_RESOLVE|GPUBufferUsage.COPY_SRC});
    const result=read(bytes);
    f[63]=4;f[76]=0;
    stage.sprites.count=0;
    w.fill(0);w[7]=1;
    await frame(0);
    w[59]=1;
    await frame(1);
    w[59]=0;
    const cpu=[];
    for(let i=0;i<count;i++){
      stage.effectTick=3+2*i;
      f[76]+=.08;
      const times=n=>({querySet,beginningOfPassWriteIndex:i*4+n,endOfPassWriteIndex:i*4+n+1});
      const start=performance.now();
      const enc=d.createCommandEncoder();
      fx.step({beginComputePass:opts=>enc.beginComputePass({...opts,timestampWrites:times(0)})},stage);
      const pass=enc.beginRenderPass({...target(false),timestampWrites:times(2)});
      fx.draw(pass);pass.end();
      ok(stats.dispatches===4&&stats.draws===2,'Changed profile workload');
      d.queue.submit([enc.finish()]);
      if(i>=warmup)cpu.push(performance.now()-start);
    }
    const enc=d.createCommandEncoder();
    enc.resolveQuerySet(querySet,0,count*4,stamps,0);
    enc.copyBufferToBuffer(stamps,0,result,0,bytes);
    d.queue.submit([enc.finish()]);
    const data=new BigUint64Array(await map(result)),compute=[],draw=[];
    for(let i=warmup*4;i<data.length;i+=4){
      compute.push(Number(data[i+1]-data[i])/1e6);
      draw.push(Number(data[i+3]-data[i+2])/1e6);
    }
    const distribution=a=>{
      a.sort((x,y)=>x-y);
      return {median:a[Math.floor(a.length/2)],p95:a[Math.ceil(.95*a.length)-1],worst:a.at(-1)};
    };
    profile={width:W,height:H,samples,warmup,frames:count-warmup,steps:2,
      encodeAndSubmitMs:distribution(cpu),computeMs:distribution(compute),drawMs:distribution(draw)};
    querySet.destroy();result.destroy();stamps.destroy();
  }
  await valid();
  // Wall contacts are a separate pipeline. No extra buffers or branches
  // should be needed above for a scene using just the floor.
  d.pushErrorScope('validation');
  const solid=new ComputeEffects(d,format,samples,true),info=solid.stats.solids;
  for(const shader of solid.shaders)for(const msg of (await shader.getCompilationInfo()).messages)
    ok(msg.type!=='error',shader.label+' '+msg.lineNum+' '+msg.message);
  await valid();
  d.pushErrorScope('validation');
  const mark=read(info.markBytes);
  const walls={launch:[],samplesAt:[],boxes:[
    [-2.15,.5,.72,0,1.35,.5,.001,1,16777218],
    [-2.15,.5,.72,0,1.35,.5,.001,1,16777217],
    [2.15,.5,.92,.6,1.3,.5,.045,.8,429],
    [2.15,.5,-.92,.6,1.3,.5,.045,.8,901]
  ],opened:101,born:76,ids:{}};
  const history=stage.effectBoxes={rows:new Float32Array(88*100),ticks:new Uint32Array(88)};
  f[63]=1;stage.effectContacts=true;
  events[0][6]=0;
  for(const e of events)e[1]=walls.born;
  async function hitFrame(tick,image){
    const rows=stage.effectSources=new Float64Array(32),k=tick%88;
    rows.set([tick,3,tick===walls.born?3:0,0,0]);
    events.forEach((e,i)=>rows.set(e,5+i*9));
    const first=history.ticks[k]===tick?tick:Math.max(walls.born,tick-87);
    for(let t=first;t<=tick;t++){
      const at=t%88*100,boxes=t<walls.opened?walls.boxes:walls.boxes.slice(2,3);
      history.rows.set([boxes.length,0,0,t%88],at);history.ticks[t%88]=t;
      boxes.forEach((b,i)=>{
        const id=b[8];
        history.rows.set([...b.slice(0,8),id&65535,id>>>16,0,0],at+4+i*12);
      });
    }
    stage.effectTick=tick;
    const enc=d.createCommandEncoder();
    solid.step(enc,stage);
    if(image){
      const pass=enc.beginRenderPass(target(false));
      solid.draw(pass);pass.end();
      enc.copyTextureToBuffer({texture:dest},{buffer:screen,bytesPerRow:W*4},[W,H]);
    }
    solid.trace(enc,trace,impact,mark);
    d.queue.submit([enc.finish()]);
    const values=new Float32Array(await map(trace)).slice(base);
    const hits=new Float32Array(await map(impact));
    const m=await map(mark),normals=new Float32Array(m),ids=new Uint32Array(m);
    if(image){
      const rgba=new Uint8ClampedArray(await map(screen));
      const canvas=document.createElement('canvas');canvas.width=W;canvas.height=H;
      canvas.getContext('2d').putImageData(new ImageData(rgba,W,H),0,0);
      shots[image]={png:canvas.toDataURL().split(',')[1]};
    }
    const particles=[];
    for(let i=0;i<108;i++){
      const j=i*12,b=i*4;
      if(!hits[b])continue;
      const id=ids[b+3];
      const list=[...values.slice(j,j+3),...values.slice(j+4,j+7),...hits.slice(b+1,b+4),
        ...normals.slice(b,b+3),id];
      ok(list.every(Number.isFinite),'Invalid obstacle hit');
      ok(id!==16777218,'Overlap resolved by list order');
      particles.push(list);
    }
    ok(particles.length===84&&info.uploaded<=35200,'Particle or transfer budget');
    return particles;
  }
  const start=await hitFrame(walls.born);
  for(const [i,q] of start.entries()){
    const [x,y,z,vx,vy,vz]=q;
    walls.launch.push({x,y,z,vx,vy,vz,response:i<36?1:2});
  }
  for(const tick of [82,90,99,106,120,130]){
    const sample=await hitFrame(tick,tick===99?'gate':tick===120?'opened':null);
    for(const p of sample)if(p[12])walls.ids[p[12]]=(walls.ids[p[12]]??0)+1;
    walls.samplesAt.push({tick,sample});
    ok(info.ids.length===(tick<walls.opened?4:1),'Wrong active obstacle count');
    ok(info.uploaded>0&&info.uploaded<=12000,'Live upload size');
    stage.effectEpoch++;
    const jump=await hitFrame(tick);
    ok(JSON.stringify(jump)===JSON.stringify(sample),'Cut changed wall contact at '+tick);
  }
  ok(walls.ids[16777217]>0&&walls.ids[429]>0&&walls.ids[901]>0,'No thin wall, tilted wall or opening contact');
  ok(walls.samplesAt[3].sample.some(p=>p[12]===901&&p[4]<0),'Removed door left a floating mark');
  const at=130%88*100;
  for(const [i,bad] of [[at,9],[at+3,-1],[at+4,NaN],[at+7,4],[at+8,0],[at+12,65536]]){
    const saved=history.rows[i];history.rows[i]=bad;
    let rejected=false;
    try{solid.obstacles(history,130,true);}catch(e){rejected=e instanceof RangeError;}
    ok(rejected&&info.uploaded===0,'Malformed obstacle crossed the device boundary');
    history.rows[i]=saved;
  }
  let rejected=false;
  try{solid.obstacles({ticks:history.ticks,rows:history.rows.subarray(1)},130,true);}catch(e){rejected=e instanceof RangeError;}
  ok(rejected,'Short history accepted');
  solid.dispose();mark.destroy();
  await valid();
  const {vendor,architecture,description,isFallbackAdapter}=adapter.info;
  fx.dispose();fx.dispose();
  for(const resource of [trace,impact,screen,color,dest,depth])resource.destroy();
  d.destroy();
  return {device:{vendor,architecture,description,isFallbackAdapter},stats:assertions,sources,contact,walls,series,maxError,boundary,saturation,shots,profile};
}

(async()=>{
  const temp=fs.mkdtempSync(path.join(os.tmpdir(),'px-flow-')),file=path.join(temp,'probe.html');
  let browser;
  try{
    fs.writeFileSync(file,'<!doctype html><title>Play compute probe</title>');
    browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME,args});
    const page=await browser.newPage({offline:true});
    await page.goto(pathToFileURL(file).href);
    const report=await page.evaluate(check,{source:fs.readFileSync(path.join(__dirname,'../compute.js')).toString('base64'),
      skipTiming:process.env.PARALLAX_NO_TIMING==='1'});
    const dir=process.argv[2];
    if(dir)fs.mkdirSync(dir);
    for(const [name,shot] of Object.entries(report.shots)){
      if(dir)fs.writeFileSync(path.join(dir,name+'.png'),Buffer.from(shot.png,'base64'));
      delete shot.png;
    }
    if(dir)fs.writeFileSync(path.join(dir,'contacts.json'),JSON.stringify(report.contact)+'\n');
    if(process.env.PARALLAX_CONTACT_PARITY==='1'){
      if(!dir)throw Error('Choose a new output directory for the Blood contact fixture');
      writeParity(dir,report.contact);
      writeParity(dir,report.walls);
    }
    if(dir)fs.writeFileSync(path.join(dir,'walls.json'),JSON.stringify(report.walls)+'\n');
    delete report.walls.launch;
    for(const row of report.walls.samplesAt)delete row.sample;
    delete report.contact.launch;
    for(const row of report.contact.samplesAt)delete row.sample;
    console.log(JSON.stringify(report));
    if(dir)fs.writeFileSync(path.join(dir,'report.json'),JSON.stringify(report,null,2)+'\n');
  }finally{
    await browser?.close();
    fs.rmSync(temp,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e.message.slice(0,1500));process.exitCode=1;});
