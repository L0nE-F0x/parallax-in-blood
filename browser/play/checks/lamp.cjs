// node browser/play/checks/lamp.cjs NEW_OUTPUT [--desktop|--timing|--solids|--weather]
// Offline moving light, a shutter that opens and a skinned player. Timing
// is opt-in and must run on a quiet machine, separate from capture.
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const assert=require('node:assert/strict');
const {readFileSync,mkdirSync,writeFileSync}=require('node:fs');
const {join}=require('node:path');
const {createHash}=require('node:crypto');
const [,,out,flag]=process.argv,timing=flag==='--timing',desktop=flag==='--desktop',solids=flag==='--solids';
const weather=flag==='--weather',cue={start:120,duration:240,light:2,rain:75,fog:45,dark:35,cover:8};
const moments=weather?[1,120,180,240,300,360,'end']:[1,120,160,240,320,365,'end'];
const args=process.env.PARALLAX_GPU_ARGS?.trim().split(/\s+/).filter(Boolean)||
  ['--enable-gpu','--ignore-gpu-blocklist','--use-angle=swiftshader','--use-vulkan=swiftshader',
    '--enable-features=Vulkan','--enable-unsafe-webgpu','--enable-unsafe-swiftshader'];
const origin='https://parallax.invalid/',viewport={width:960,height:540};
const lamp=16777217,door=5,seed=1;
const hash=data=>createHash('sha256').update(data).digest('hex');
const report={args,viewport,seed,lamp,timing,runs:[],passed:false};
async function fixture(file=join(__dirname,'../play.wasm')){
  const {page}=await import('./bundle.mjs'),{game,encode}=await import('./demo.mjs'),{readPayload}=await import('../host.js');
  const wasm=readFileSync(file);
  const meadow=game('meadow',wasm),pack=game('pack',wasm),night=game('night',wasm);
  const assets=[],extents=[];
  const take=({project,payload},id)=>{
    const source=readPayload(payload),index=source.placements.find(row=>row.id===id).slot;
    const slot=assets.length;
    assets.push({...project.assets[index],slot});
    extents.push(source.extents[index].map(x=>Math.round(x*10000)));
    return slot;
  };
  const fox=take(pack,1),gate=take(meadow,2),wall=take(meadow,3),post=take(night,night.project.placements.at(-1).id);
  const crate=take(meadow,26),portal=take(meadow,25);
  // The lamp shares its model with a second, ordinary post. A depth
  // submission must omit the bearer alone, including within this batch.
  const rows=[
    {id:1,role:'player',model:fox,x:-4,z:4,yaw:90,height:2},
    {id:lamp,role:'scenery',model:post,x:-2,z:-4,yaw:0,height:4,motion:'patrol',flags:1,angle:90,range:40,speed:20},
    {id:3,role:'wall',model:wall,x:-4,z:0,yaw:0,height:2},
    {id:4,role:'wall',model:wall,x:4,z:0,yaw:0,height:2},
    {id:door,role:'scenery',model:gate,x:0,z:0,yaw:0,height:3,flags:1},
    {id:6,role:'crate',model:crate,x:-6,z:3,yaw:25,height:1},
    {id:7,role:'crate',model:crate,x:5,z:4,yaw:20,height:1},
    {id:8,role:'goal',model:portal,x:0,z:-7,yaw:0,height:3},
    {id:9,role:'scenery',model:post,x:6,z:2,yaw:0,height:2}
  ];
  if(solids){
    rows.find(r=>r.id===door).role='door';
    rows.push(...[-1,1].map(x=>({id:12+x,role:'scenery',model:crate,x,z:1,yaw:0,height:1,scale:10,flags:8})));
  }
  rows.sort((a,b)=>a.id-b.id);
  const values={rows,settings:{win:2,camera:0,camera_height:95,camera_distance:115,camera_fov:50,ground:0x768398,
    ground_style:1,light:2,dark:45,bound_x:84,bound_z:84,sky_top:0x0d192d,sky_horizon:0x6a6f95},
    rules:[[9,0,12,4,door,0,0],[9,0,25,4,lamp,0,0],[9,0,29,3,lamp,0,0]]};
  if(weather)Object.assign(values.settings,{light:0,dark:0,fog:12,sky_top:0x3f8fe0,sky_horizon:0xd8f0ff});
  if(solids)values.settings.time_limit=100;
  if(solids)values.rules=[[9,0,10,34,11,2,0],[9,0,10,34,13,8,0],[9,0,12,1,door,0,0],
    [9,0,17,34,11,2,0],[9,0,17,34,13,8,0]];
  const {bytes,settings}=encode(values,assets.map(a=>a.slot),extents);
  const project={...meadow.project,name:'LampGate',settings,assets,placements:rows.map(({id,model:slot,height})=>({id,slot,height})),
    lamps:[[lamp,0xffc67e,148,680,90,0,0,0,100,32,0]],shadow_lamp:lamp,
    texts:['Last lantern','Reach the gate beyond the lantern','Cross when the shutters open','Across the yard','Try again','','',''],
    payload:'data:application/octet-stream;base64,'+Buffer.from(bytes).toString('base64'),
    replay:{seed,steps:[{ticks:180},{ticks:87,x:100},{ticks:100},{ticks:300,z:-100}]}};
  if(solids)Object.assign(project,{gpu_effects:true,gpu_contacts:true,ruleIds:[51,52,53,54,55]});
  if(weather)project.weather_transition=cue;
  if((desktop||solids||weather)&&file===join(__dirname,'../play.wasm'))nativeFixture(project,bytes);
  return page(project);
}
// Write the *same* placements, components, rules and GLBs as a v6 grid
// project. The desktop players repack it and must reach every same digest.
function nativeFixture(project,bytes){
  const folder=join(out,'project');
  mkdirSync(join(folder,'models'),{recursive:true});
  const header={schema:1,project:'lampgate',world:'grid',look:'cinematic',play:'game',scene:'scene.pxs',
    engine_version:'0.1.0',blood_toolchain:'0.0.26',min_opengl:'4.1',sdk_packages:[]};
  for(const {slot,uri} of project.assets){
    const name='models/model'+slot+'.glb';
    writeFileSync(join(folder,name),Buffer.from(uri.split(',')[1],'base64'));
    header[slot===0?'model':slot===1?'second':'asset'+slot]=name;
  }
  writeFileSync(join(folder,'parallax.json'),JSON.stringify(header));
  const payload=Buffer.from(bytes),n=payload.readInt32LE(8),c=payload.readInt32LE(12),r=payload.readInt32LE(16);
  const texts=project.texts.flatMap((text,i)=>text?[i+' '+text.replaceAll(' ','~')]:[]);
  let at=4*(54+2*project.assets.length);
  const take=count=>Array.from({length:count},()=>{const v=payload.readInt32LE(at);at+=4;return v;}).join(' ');
  const lines=['PARALLAX 6',[0,6,0,lamp+1,...Array(48).fill(-1)].join(' '),
    [n,c,r,texts.length,project.lamps.length,...(solids?[56,...project.ruleIds]:[])].join(' '),project.settings.join(' '),
    ...Array.from({length:n},()=>take(6)+' - -'),...Array.from({length:c},()=>take(15)),
    ...Array.from({length:r},()=>take(7)),...texts,...project.lamps.map(row=>row.join(' '))];
  assert.equal(at,payload.length);
  writeFileSync(join(folder,'scene.pxs'),lines.join('\n')+'\n');
  writeFileSync(join(out,'plan.json'),JSON.stringify({steps:project.replay.steps}));
}

// Capture desktop first, with no browser process competing for memory.
function nativeReplay(){
  const {execFileSync}=require('node:child_process');
  report.desktop=[];
  for(const player of ['player','parallax'])for(const tier of (weather?['high']:['high','low']))for(const id of [lamp,0]){
    const name=[player,tier,weather?(id?'storm':'clear'):id].join('-'),dest=join(out,name);
    mkdirSync(dest);
    const raw=execFileSync(join(__dirname,'../../../bin',player),['--game-replay',join(out,'project'),
      ...(weather?['--weather-transition',id?Object.values(cue).join(','):'off']:[]),
      '--shadow-lamp',String(weather?lamp:id),'--quality',tier,'--plan',join(out,'plan.json'),'--seed',String(seed),
      '--frames',moments.join(','),'--size','960x540','--out',dest],{timeout:120000,encoding:'utf8',
      env:{...process.env,SDL_VIDEODRIVER:'offscreen',SDL_AUDIO_DRIVER:'dummy'}});
    const {frames}=JSON.parse(raw);
    writeFileSync(join(dest,'frames.json'),raw);
    assert.equal(frames.length,moments.length);
    for(const [i,state] of frames.entries()){
      assert.equal(state.at,String(moments[i]));
      if(weather)checkWeather(state,i,!!id);
      else if(!id)assert.equal(state.shadow_lamp,undefined);
      else if(moments[i]===320)assert.equal(state.shadow_lamp.status,'inactive');
      else active(state,tier==='high'?1024:512);
    }
    report.desktop.push({name,frames});
  }
}
async function compareNative(browser,digests){
  const page=await browser.newPage({offline:true});
  for(const {name,frames} of report.desktop){
    assert.deepEqual(frames.map(state=>state.digest),digests,name);
    for(const state of frames){
      const image=readFileSync(join(out,name,state.at+'.png'));
      state.hash=hash(image);
      state.luma=await brightness(page,image);
    }
    console.log(name,'floor luminance on closure and opening',frames[1].luma,frames[2].luma,'win',frames.at(-1).tick);
  }
  for(let i=0;i<report.desktop.length;i+=2)compareGate(report.desktop[i].frames,report.desktop[i+1].frames);
  await page.close();
}
async function open(browser,body,backend,tier,id,extra="",reduced=false){
  const page=await browser.newPage({offline:true,viewport,reducedMotion:reduced?'reduce':'no-preference'});
  await page.route('**/*',route=>route.request().url().startsWith(origin+'index.html?')?
    route.fulfill({contentType:'text/html',body}):route.abort());
  page.on('pageerror',e=>console.error(e.message.slice(0,220)));
  page.on('console',m=>{if(m.type()==='error')console.error(m.text().slice(0,250));});
  await page.addInitScript(()=>{
    window.__pxObserve=({tick,stats,actors})=>{window.last={tick,actors,lamp:stats.shadow_lamp,effects:stats.effects};};
    if(window.GPUAdapter){
      const request=GPUAdapter.prototype.requestDevice;
      GPUAdapter.prototype.requestDevice=async function(...args){
        const device=await request.call(this,...args);window.drop=()=>device.destroy();return device;
      };
    }
  });
  // On WebGPU every near lamp throws shadows unless the page asks for the plain picture.
  await page.goto(origin+'index.html?backend='+backend+(backend==='webgpu'?'&light=plain':'')+'&tier='+tier+(timing?'&profile=1':'')+(id==null?'':'&shadow_lamp='+id)+extra);
  await page.waitForFunction(()=>window.parallaxPlay||document.body.dataset.mode==='error',null,{timeout:60000});
  const meta=await page.evaluate(()=>({...document.getElementById('view').dataset,
    error:document.body.dataset.mode==='error'?document.getElementById('load').textContent:null}));
  assert.equal(meta.error,null);assert.equal(meta.backend,backend,JSON.stringify(meta));
  if(backend==='webgpu'&&process.env.PARALLAX_GPU_PRESENT)assert.equal(meta.presentation,process.env.PARALLAX_GPU_PRESENT);
  return {page,meta};
}
const seek=(page,tick)=>page.evaluate(t=>window.parallaxPlay.seek(t),tick);
async function brightness(page,image){
  // Read a 10x10 patch of floor behind a closed slat, between the gaps
  // that still transmit light. Canvas sampling is outside any timing run.
  return page.evaluate(async bytes=>{
    const png=Uint8Array.from(atob(bytes),c=>c.charCodeAt(0));
    const bitmap=await createImageBitmap(new Blob([png],{type:'image/png'}));
    const g=new OffscreenCanvas(10,10).getContext('2d');
    g.drawImage(bitmap,495,338,10,10,0,0,10,10);bitmap.close();
    const data=g.getImageData(0,0,10,10).data;
    let sum=0;
    for(let i=0;i<data.length;i+=4)sum+=.2126*data[i]+.7152*data[i+1]+.0722*data[i+2];
    return Math.round(sum/100);
  },image.toString('base64'));
}

function active(state,size){
  const s=state.shadow_lamp;
  assert.equal(s.id,lamp);assert.equal(s.status,'active',s.reason);assert.equal(s.size,size);
  assert.equal(s.depthBytes,4*size*size);assert.ok(s.draws>0&&s.draws<=24);
}

async function loss(page,backend,size){
  if(backend==='webgpu'){
    await page.evaluate(()=>window.drop());
    await page.waitForFunction(()=>document.querySelector('#view').dataset.backend==='webgl2');
  }else{
    await page.evaluate(()=>new Promise((resolve,reject)=>{
      const canvas=document.querySelector('#view'),ext=canvas.getContext('webgl2').getExtension('WEBGL_lose_context');
      if(!ext)return reject(Error('Need WEBGL_lose_context to check restoration.'));
      const timer=setTimeout(()=>reject(Error('Context not restored')),15000);
      canvas.addEventListener('webglcontextlost',()=>setTimeout(()=>ext.restoreContext(),100),{once:true});
      canvas.addEventListener('webglcontextrestored',()=>{clearTimeout(timer);resolve();},{once:true});
      ext.loseContext();
    }));
  }
  const state=await seek(page,120);active(state,size);
  const image=await page.screenshot({path:join(out,backend+'-restored.png')});
  assert.ok(await brightness(page,image)<115);
  return state;
}

async function capture(browser,body,backend,tier,id){
  const {page,meta}=await open(browser,body,backend,tier,id);
  const name=[backend,tier,id??lamp].join('-'),record={name,meta,frames:[]};
  const size=tier==='high'?1024:512;
  for(const t of moments){
    const state=await seek(page,t),data=await page.evaluate(()=>window.last);
    assert.equal(data.tick,state.tick);assert.deepEqual(data.lamp,state.shadow_lamp);
    if(id===0)assert.equal(state.shadow_lamp,undefined);
    else if(t===320){assert.equal(data.lamp.status,'inactive');assert.equal(data.lamp.draws,0);}
    else active(state,size);
    const image=await page.screenshot({path:join(out,name+'-'+t+'.png')});
    const luma=await brightness(page,image);
    record.frames.push({state,hash:hash(image),luma,x:data.actors.find(row=>row.id===lamp).x});
  }
  assert.equal(record.frames.at(-1).state.status,'won');
  assert.ok(record.frames[0].x< -1.9&&record.frames[3].x>1.9);
  assert.deepEqual(await seek(page,120),record.frames[1].state);
  assert.equal(await brightness(page,await page.screenshot()),record.frames[1].luma);
  if(tier==='high'&&id!==0)record.restored=await loss(page,backend,size);
  report.runs.push(record);
  await page.close();
  console.log(name,'floor luminance on closure and opening',record.frames[1].luma,record.frames[2].luma,
    'win',record.frames.at(-1).state.tick);
  return record.frames;
}

async function unavailable(browser,body,id){
  const {page}=await open(browser,body,'webgl2','low',id);
  const state=await seek(page,120);
  const s=state.shadow_lamp;
  assert.equal(s.status,'unsupported');assert.equal(s.draws,0);assert.equal(s.depthBytes,0);
  assert.equal(state.digest,report.runs[0].frames[1].state.digest);
  assert.ok(await brightness(page,await page.screenshot())>145);
  await page.close();
  return s;
}

function compareGate(on,off){
  assert.ok(off[1].luma-on[1].luma>70,'The closed gate should block the beam.');
  assert.ok(on[2].luma-on[1].luma>70,'The floor should brighten when the gate opens.');
  assert.ok(Math.abs(on[2].luma-off[2].luma)<=3,'The open gate should transmit the same light.');
  assert.ok(Math.abs(on[4].luma-off[4].luma)<=1,'An invisible lamp left a shadow behind.');
}

async function proof(browser,body){
  let digests;
  for(const backend of ['webgl2','webgpu'])for(const tier of ['high','low']){
    const on=await capture(browser,body,backend,tier),off=await capture(browser,body,backend,tier,0);
    for(const row of [on,off]){
      const stamps=row.map(frame=>frame.state.digest);
      digests??=stamps;assert.deepEqual(stamps,digests);
    }
    compareGate(on,off);
  }
  if(desktop)await compareNative(browser,digests);
  report.missing=await unavailable(browser,body,99);
  if(process.env.PARALLAX_OLDER_PLAY)
    report.older=await unavailable(browser,await fixture(process.env.PARALLAX_OLDER_PLAY),lamp);
}

function checkWeather(state,i,on){
  const {tick,weather_transition:sky}=state;
  if(!on){assert.equal(sky,undefined);return;}
  const status=i===0?'before':i<5?'active':'complete';
  assert.deepEqual(sky,{status,tick,share:[0,0,156,500,844,1000,1000][i],rain:[0,0,12,38,63,75,75][i]});
}

// Same seed, project, controls and tick. Compare the middle of the frame
// without title or goal text, including a reverse seek and a device change.
async function forecast(browser,body){
  const probe=await browser.newPage({offline:true});
  async function measureSky(data){
    return probe.evaluate(async image=>{
      const bytes=Uint8Array.from(atob(image),c=>c.charCodeAt(0));
      const bitmap=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
      const ctx=new OffscreenCanvas(160,72).getContext('2d');
      ctx.drawImage(bitmap,80,90,800,360,0,0,160,72);bitmap.close();
      const pixels=ctx.getImageData(0,0,160,72).data;
      let sum=0;
      for(let i=0;i<pixels.length;i+=4)sum+=.2126*pixels[i]+.7152*pixels[i+1]+.0722*pixels[i+2];
      return Math.round(4*sum/pixels.length);
    },data.toString('base64'));
  }
  const expected=report.desktop[0].frames.map(r=>r.digest);
  for(const {name,frames} of report.desktop)for(const row of frames){
    const png=readFileSync(join(out,name,row.file));
    row.hash=hash(png);row.luma=await measureSky(png);
  }
  for(const backend of ['webgl2','webgpu'])for(const on of [true,false]){
    const {page,meta}=await open(browser,body,backend,'high',null,on?'':'&weather_transition=off');
    const name=backend+(on?'-storm':'-clear'),frames=[];
    report.runs.push({name,meta,frames});
    for(const [i,t] of moments.entries()){
      const row=await seek(page,t);
      checkWeather(row,i,on);
      const image=await page.screenshot({path:join(out,name+'-'+t+'.png')});
      frames.push({...row,hash:hash(image),luma:await measureSky(image)});
    }
    assert.deepEqual((await seek(page,240)).weather_transition,frames[3].weather_transition);
    assert.equal(hash(await page.screenshot()),frames[3].hash,'Midpoint changed after a reverse seek');
    if(on&&backend==='webgpu'){
      await page.evaluate(()=>window.drop());
      await page.waitForFunction(()=>document.querySelector('#view').dataset.backend==='webgl2');
      const restored=await seek(page,300);
      checkWeather(restored,4,true);assert.equal(restored.digest,expected[4]);
      report.recovered=restored;
    }
    await page.close();
  }
  const pairs=[...report.desktop,...report.runs];
  for(let i=0;i<pairs.length;i+=2){
    const {name,frames:storm}=pairs[i],clear=pairs[i+1].frames;
    assert.deepEqual(storm.map(r=>r.digest),expected);
    assert.deepEqual(clear.map(r=>r.digest),expected);
    assert.equal(storm.at(-1).status,'won');
    assert.equal(storm[0].hash,clear[0].hash);
    assert.equal(storm[1].hash,clear[1].hash);
    const delta=clear.map((row,j)=>row.luma-storm[j].luma);
    console.log(name,'clear minus storm luma',delta.join(','),'win',storm.at(-1).tick,expected.at(-1));
    assert.ok(delta[3]>5&&delta[5]>delta[3],name+' mid-blend and final picture must darken');
  }
  await probe.close();
  for(const raw of ['1,0,2,75,45,35,8','1,2,3,4,5,6,7']){
    const {page}=await open(browser,body,'webgl2','low',null,'&weather_transition='+raw,true);
    const state=await seek(page,240);
    assert.equal(state.digest,expected[3]);
    if(raw.startsWith('1,0,'))assert.equal(state.weather_transition.status,'unsupported');
    else assert.deepEqual(state.weather_transition,{status:'complete',tick:240,rain:4,share:1000});
    await page.close();
  }
}

async function walls(browser,body){
  let expected;
  const runs=[['solids','webgpu',''],['plane','webgpu','&contacts=plane'],
    ['reduced','webgpu','',true],['base','webgl2','']];
  for(const [name,backend,query,reduced] of runs){
    const {page,meta}=await open(browser,body,backend,'high',null,query,reduced);
    const frames=[];
    for(const t of [130,144,156,168,227,'end']){
      const state=await seek(page,t),{tick,effects}=await page.evaluate(()=>window.last);
      assert.equal(tick,state.tick);
      if(reduced||backend==='webgl2')assert.ok(!effects);
      else if(t!=='end'){
        assert.equal(effects.contacts,true);
        assert.deepEqual(effects.sources.map(e=>e.ruleId),t===227?[54,55]:[51,52]);
        if(name==='solids'){
          const boxes=effects.solids;
          assert.deepEqual(boxes.ids,t<=156?[3,4,door]:[3,4]);
          assert.equal(boxes.skipped+boxes.overflow,0);
          assert.ok(boxes.uploaded<=35200);
        }else assert.equal(effects.solids,undefined);
      }
      const image=await page.screenshot({path:join(out,name+'-'+t+'.png')});
      frames.push({state,effects,hash:hash(image)});
    }
    assert.equal(frames.at(-1).state.status,'won');
    const digests=frames.map(row=>row.state.digest);
    expected??=digests;assert.deepEqual(digests,expected);
    if(name==='solids'){
      await seek(page,144);
      assert.equal(hash(await page.screenshot()),frames[1].hash,'Seeking back changed the closed door');
    }
    console.log(name,frames.at(-1).state.status,frames.at(-1).state.tick,expected.at(-1));
    report.runs.push({name,meta,frames});
    await page.close();
  }
  if(process.env.PARALLAX_OLDER_PLAY){
    const old=await fixture(process.env.PARALLAX_OLDER_PLAY);
    const {page}=await open(browser,old,'webgpu','low');
    const state=await seek(page,144);
    assert.equal(state.digest,expected[1]);
    const legacy=await page.evaluate(()=>window.last.effects);
    assert.equal(legacy.contacts,true);
    assert.ok(legacy.solids.unsupported);
    report.legacy=legacy.solids;
    await page.close();
  }
  // The side walls still catch particles after the gate is gone. Count
  // changes through the actual opening and along its flanks separately.
  const probe=await browser.newPage({offline:true});
  report.pixels=[];
  for(const t of [130,144,156,168,227]){
    const input=['solids','plane'].map(mode=>readFileSync(join(out,mode+'-'+t+'.png')).toString('base64'));
    const pixels=await probe.evaluate(async input=>{
      const images=[];
      for(const encoded of input){
        const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
        const png=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
        const ctx=new OffscreenCanvas(960,540).getContext('2d');
        ctx.drawImage(png,0,0);png.close();
        images.push(ctx.getImageData(0,0,960,540).data);
      }
      const [a,b]=images;
      let gate=0,other=0;
      for(let k=0;k<a.length;k+=4){
        if(Math.max(Math.abs(a[k]-b[k]),Math.abs(a[k+1]-b[k+1]),Math.abs(a[k+2]-b[k+2]))<=4)continue;
        const x=k/4%960,y=Math.floor(k/3840);
        if(x>416&&x<544&&y>144&&y<340)gate++;else other++;
      }
      return {gate,other};
    },input);
    report.pixels.push({tick:t,...pixels});
  }
  await probe.close();
  assert.ok(report.pixels[0].gate>100,'No visible contact on the closed door');
  assert.ok(report.pixels.at(-1).gate<=3,'Open gate caught a particle');
  assert.ok(report.pixels.at(-1).other>5,'Side walls stopped catching particles');
}

async function measure(browser,body){
  const rounds=Number(process.env.PARALLAX_LAMP_REPEAT??2);
  assert.ok(Number.isInteger(rounds)&&rounds>=1&&rounds<=6);
  let digest;
  for(let i=0;i<rounds;i++)for(const backend of ['webgl2','webgpu'])for(const tier of ['high','low']){
    for(const id of (i%2?[lamp,0]:[0,lamp])){
      const {page,meta}=await open(browser,body,backend,tier,id);
      const stage=await seek(page,60);
      if(id)active(stage,tier==='high'?1024:512);
      const result=await page.evaluate(()=>window.parallaxPlay.motion(240,90));
      digest??=result.digest;
      assert.equal(result.digest,digest);assert.equal(result.tick,240);
      assert.equal(result.motion.frames,90);assert.equal(result.motion.tier,tier==='high'?0:2);
      assert.equal(await page.evaluate(()=>document.querySelector('#view').dataset.backend),backend);
      const last=await page.evaluate(()=>window.last.lamp);
      if(id)active({shadow_lamp:last},tier==='high'?1024:512);
      const name=[i,backend,tier,id].join('-');
      const image=await page.screenshot({path:join(out,name+'.png')});
      report.runs.push({name,meta,stage,result,last,hash:hash(image)});
      console.log(name,'completed 90 frames at tick',result.tick);
      await page.close();
    }
  }
}

(async()=>{
  assert.ok(out&&(!flag||timing||desktop||solids||weather));
  mkdirSync(out);
  const body=await fixture();
  report.fixture=hash(body);
  writeFileSync(join(out,'replay.html'),body);
  if(desktop||weather)nativeReplay();
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME,headless:true,args});
  try{
    report.chrome=browser.version();
    if(weather)await forecast(browser,body);
    else if(solids)await walls(browser,body);
    else if(timing)await measure(browser,body);
    else await proof(browser,body);
    report.passed=true;
  }finally{
    await browser.close();
    writeFileSync(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');
  }
})().catch(e=>{console.error(e.stack?.slice(0,1800));process.exitCode=1;});
