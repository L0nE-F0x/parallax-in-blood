// Draw a character's clips side by side in Chrome, laid out like
// `cast_view sheet`, for comparing the two hosts by eye.
// usage: node browser/skin/sheet.cjs OUT_FOLDER MODEL.glb... [--turn DEGREES]
//        node browser/skin/sheet.cjs OUT_FOLDER MODEL.glb... [--recover] --strip [--stage] [--focus X Y Z FOV] STATE ANGLE EYE_Y TICK...
//        node browser/skin/sheet.cjs OUT_FOLDER --materials
// Set PARALLAX_CHROME and PARALLAX_PLAYWRIGHT when they are not in the usual place.
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.env.PARALLAX_PLAYWRIGHT||'playwright');
const root=path.join(__dirname,'..'),args=process.argv.slice(2),recover=args.indexOf('--recover');
if(recover>=0)args.splice(recover,1);
const materials=args.length===2&&args[1]==='--materials';
const flag=args.indexOf('--turn');
let strip=null;
const at=args.indexOf('--strip');
if(at>=0){
  const stage=args[at+1]==='--stage';
  const tail=args.splice(at).slice(stage?2:1);
  const focus=tail[0]==='--focus'?tail.splice(0,5).slice(1).map(Number):[0,.75,0,27];
  if(focus.length!==4||focus.some((v,i)=>!Number.isFinite(v)||(i<3?Math.abs(v)>3:v<8||v>75)))
    throw new Error('Use --focus X Y Z in -3 to 3 stage metres and vertical field of view in 8 to 75 degrees');
  const [state,angle,above,...moments]=tail;
  const clip=['idle','move','dash','hurt','cheer','attack','jump','die'].indexOf(state);
  const ticks=moments.map(Number);
  if(flag>=0||clip<0||!Number.isFinite(+angle)||Math.abs(+angle)>360||!(+above>=.01&&+above<=3)||
    !ticks.length||ticks.length>8||ticks.some((t,i)=>!Number.isInteger(t)||t<0||t>1200||(i&&t<=ticks[i-1])))
    throw new Error('Use --strip STATE ANGLE (-360..360) EYE_Y (.01..3) and 1 to 8 increasing ticks in 0..1200');
  strip={clip,stage,focus,angle:+angle*Math.PI/180,above:+above,ticks,recover:recover>=0};
}
if(recover>=0&&!strip)throw new Error('--recover needs --strip');
const turn=strip?0:flag<0?20:+args.splice(flag,2)[1],[out,...models]=args;
if(!out||!models.length||!Number.isFinite(turn))throw new Error('Usage: node sheet.cjs OUT_FOLDER MODEL.glb... [--turn DEGREES]');

// The same linking the exporter does, so a page needs no server.
function modules(start){
  const imports={},queue=[start],link=/\bfrom\s*['"](\.\.?\/[A-Za-z0-9_./-]+\.m?js)['"]/g;
  while(queue.length){
    const name=queue.pop();
    if(imports['px/'+name])continue;
    const text=fs.readFileSync(path.join(root,name),'utf8').replace(link,(_,to)=>{
      const next=path.posix.normalize(path.posix.join(path.posix.dirname(name),to));queue.push(next);return 'from "px/'+next+'"';});
    imports['px/'+name]='data:text/javascript;base64,'+Buffer.from(text).toString('base64');
  }
  return imports;
}
const page=()=>'<!doctype html><meta charset="utf-8"><body style="margin:0"><script type="importmap">'+
  JSON.stringify({imports:{...modules('play/stage.js'),...modules('play/look.js'),...modules('skin/model.js'),...modules('skin/cast.js'),
    ...(materials?modules('gallery/grid.js'):{})}})+
  '</script>';

async function draw(bytes,turn,strip){
  const [{Stage,Batch},{look,NONE},{loadModel},{Cast}]=await Promise.all(['play/stage.js','play/look.js','skin/model.js','skin/cast.js'].map(n=>import('px/'+n)));
  const W=strip?448:300,H=strip?512:320;
  const sheet=Object.assign(document.createElement('canvas'),{width:W*(strip?strip.ticks.length:8),height:H*(strip?1:4)});
  const ink=sheet.getContext('2d'),canvas=document.createElement('canvas');
  let model;
  if(strip?.slot){
    const {loadSlot}=await import('px/gallery/grid.js');
    model=await loadSlot({uri:'assets/'+'0'.repeat(64)+'.glb',...strip.slot},async()=>({ok:true,arrayBuffer:async()=>bytes}));
  }else model=await loadModel(bytes);
  if(!model.rig){model.dispose();throw new Error('The model has no skeleton or clips');}
  const cast=new Cast().add(0,model.rig),stage=new Stage(canvas,{cast}),batch=stage.add(new Batch(model.children,1)),f=stage.frame;
  stage.resize(W,H,1);
  // Match tools/cast_view.c's daylight rig. The native sheet turns the
  // camera and models by pi, so reverse the horizontal sun direction.
  const sun=strip?.stage?[-.854,1.12,.545]:[-.247,.025+.30*.55+1.4*.55**3,1],length=Math.hypot(...sun);
  const rows=new Float32Array(96);
  rows.set([...sun.map(v=>v/length),.72, 3,2.7,2.3,1, .50,.60,.78,0, .30,.26,.24,.002,
    .16,.20,.29,4, .10,.13,.20,.35, 0,0,0,NONE, .30,.33,.40,150],4);
  if(strip?.stage){
    rows.set([.82, 2.55,2.30,2.06,1, .25,.32,.41,0, .13,.09,.08,.29,
      .022,.029,.048,5.5, .013,.018,.03,0, 0,0,0,NONE, .026,.036,.062,18],7);
    rows.set([.34,1.74,-.78,2.18, .65,1.16,1.48,2.2],48);
    rows.set([.63,1.2,2.2,0, .86,.60,.36,0],72);
  }
  const l=look(rows,{ground_style:NONE});
  f.set(l.rows.subarray(4),36);
  f[111]=.75; // look[19].w, the tone curve depth from cast_view's shown()
  stage.options.ground=true;stage.options.air=false;
  const {min,max,center}=model.bounds,k=1.5/(max[1]-min[1]),c=Math.cos(turn)*k,s=Math.sin(turn)*k;
  const away=(strip?3.8:2.75)+Math.max(0,model.bounds.radius-.55)*1.6;
  const [x,y,z,fov]=strip?.focus??[0,.75,0,61.1];
  if(strip&&Math.abs(y-strip.above)>=away)throw new Error('Focus is too far above or below the eye');
  const pitch=strip?Math.asin((strip.above-y)/away):.17,angle=strip?.angle??.62;
  const eye=[x+Math.sin(angle)*Math.cos(pitch)*away,y+Math.sin(pitch)*away,z+Math.cos(angle)*Math.cos(pitch)*away];
  for(let clip=0;clip<8;clip++){
    if(strip&&clip!==strip.clip)continue;
    cast.clear();
    const {ticks:length,mode,stride}=model.rig.takes[clip],loop=mode===0||mode===3;
    const speed=clip===1||clip===2?Math.round((model.rig.takes[1].mode===3?model.rig.takes[1].stride*1.5*120/model.rig.takes[1].ticks:1.5)*1000):0;
    let tick=0;
    for(let r=0;r<(strip?strip.ticks.length:4);r++){
      const until=strip?strip.ticks[r]:loop?Math.floor(length*r/4):r===0?Math.floor(length/6):Math.floor(length*r/3)-(mode===2&&r===3?1+Math.floor(length/8):0);
      for(;tick<=until;tick++){cast.pose(0,2,clip,tick,speed,1.5);cast.end();}
      stage.aim(eye,[x,y,z],fov,.05,100,l.dir,Math.max(6,away));
      batch.data.set([c,0,s,-c*center[0]-s*center[2], 0,k,0,-k*min[1], -s,0,c,s*center[0]-c*center[2], 1,1,1,1, 0,0,0,0, cast.row(2)]);batch.count=1;
      const stats=stage.render();
      if(!stats?.triangles||stage.gl.getError()!==stage.gl.NO_ERROR)throw new Error(`Failed to draw clip ${clip}, tick ${until}`);
      ink.drawImage(canvas,(strip?r:clip)*W,strip?0:r*H);
    }
  }
  const gl=stage.gl,textures=stage.stats.textures;
  if(strip?.recover){
    const ext=gl.getExtension('WEBGL_lose_context');
    if(!ext)throw new Error('WEBGL_lose_context unavailable');
    const pixels=()=>{
      const data=new Uint8Array(W*H*4);
      gl.readPixels(0,0,W,H,gl.RGBA,gl.UNSIGNED_BYTE,data);
      if(gl.getError()!==gl.NO_ERROR)throw new Error('Frame readback failed');
      return data;
    };
    const original=pixels();
    await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(new Error('Timed out restoring WebGL')),8000);
      canvas.addEventListener('webglcontextlost',event=>{
        event.preventDefault();setTimeout(()=>ext.restoreContext(),0);
      },{once:true});
      canvas.addEventListener('webglcontextrestored',()=>{clearTimeout(timer);resolve();},{once:true});
      ext.loseContext();
    });
    stage.restore();
    const stats=stage.render(),restored=pixels();
    if(!stats?.triangles||stats.textures!==textures||restored.some((v,k)=>v!==original[k]))
      throw new Error('The last pose or texture count changed after context recovery');
  }
  const info=gl.getExtension('WEBGL_debug_renderer_info');
  const renderer=gl.getParameter(info?info.UNMASKED_RENDERER_WEBGL:gl.RENDERER);
  stage.dispose();model.dispose();
  return {png:sheet.toDataURL('image/png').slice(22),renderer,textures};
}

// Fail a second batch after it has reused a colour texture and begun
// a linear upload. All pixel data here fits in a single 1 × 1 bitmap.
async function checkUpload(){
  const {Stage,Batch}=await import('px/play/stage.js');
  const stage=new Stage(document.createElement('canvas')),{gl}=stage;
  const map=await createImageBitmap(new ImageData(1,1));
  const geometry={p:new Float32Array([0,0,0,1,0,0,0,1,0]),n:new Float32Array([0,0,1,0,0,1,0,0,1]),i:new Uint16Array([0,1,2])};
  const add=material=>stage.add(new Batch([{geometry,material}],1));
  try{
    add({map});
    const shared=stage.textures.get(map),detail={map,normalMap:{map,scale:1}};
    const make=gl.createTexture.bind(gl),made=[];
    gl.createTexture=()=>{const t=make();made.push(t);return t;};
    function refuse(material,reason){
      let message='';
      try{add(material);}catch(e){message=e.message;}
      if(!message.includes(reason)||stage.batches.length!==1||stage.stats.textures!==1||stage.linearTextures.size||
        !gl.isTexture(shared)||stage.textures.get(map)!==shared||made.some(t=>gl.isTexture(t)))
        throw new Error('Partial texture upload leaked or lost a shared map. '+message);
    }
    const width=gl.getParameter(gl.MAX_TEXTURE_SIZE)+1;
    refuse({...detail,surfaceMap:{map:{width,height:1}}},'pixels per side');
    // Simulate a driver refusal without exhausting the GPU.
    gl.getError=()=>gl.OUT_OF_MEMORY;
    try{refuse(detail,'WebGL error '+gl.OUT_OF_MEMORY);}finally{delete gl.getError;}
    add(detail);
    if(stage.stats.textures!==2||gl.getError()!==gl.NO_ERROR)throw new Error('Texture retry failed');
  }finally{map.close();stage.dispose();}
}

// Render the same Tinker punch with and without each map, through the
// project's actual slot loader. Keep both original and binary chunk intact.
async function checkMaterials(shoot){
  const original=fs.readFileSync(path.join(root,'../tools/rigs/tinker.glb'));
  function without(key){
    const bytes=Buffer.from(original),end=20+bytes.readUInt32LE(12);
    const doc=JSON.parse(bytes.subarray(20,end)),m=doc.materials.find(m=>m.name==='Brass');
    if(key==='normal')delete m.normalTexture;
    else delete m.pbrMetallicRoughness.metallicRoughnessTexture;
    const json=Buffer.from(JSON.stringify(doc));
    if(json.length>end-20)throw new Error('Tinker fixture changed');
    bytes.fill(32,20,end);bytes.set(json,20);
    return bytes;
  }
  const base={stage:true,focus:[0,.96,0,11],angle:20*Math.PI/180,above:1.09,clip:5,ticks:[0,24,48,73]};
  async function sample(file,name,roughness=-1,metallic=-1){
    const {png,textures}=await shoot(file,name,{...base,slot:{roughness,metallic},recover:name==='tinker'});
    if(textures!==(file===original?4:3))throw new Error(name+' has the wrong texture count');
    return png;
  }
  const full=await sample(original,'tinker');
  if(full===await sample(without('normal'),'flat'))throw new Error('The normal map has no visible effect');
  const plain=without('surface');
  for(const [name,r,m] of [['source',-1,-1],['rough',7,-1],['metal',-1,0],['both',7,0]]){
    const mapped=name==='source'?full:await sample(original,name,r,m);
    const same=mapped===await sample(plain,name+'-no-surface',r,m);
    if(same!==(name==='both'))throw new Error('Unexpected surface result for '+name);
  }
  console.log('PASS Tinker normal, roughness, metal, slot overrides, failed upload rollback and WebGL recovery');
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.PARALLAX_CHROME||'/usr/bin/google-chrome-stable',
    args:['--mute-audio','--use-angle=gl','--ignore-gpu-blocklist','--disable-background-networking','--no-first-run']});
  try{
    fs.mkdirSync(out,{recursive:true});
    console.log('Chrome',browser.version());
    const tab=await browser.newPage(),bad=[];
    tab.on('pageerror',e=>bad.push(e.stack));tab.on('console',m=>{if(['error','warning'].includes(m.type()))bad.push(m.text());});
    await tab.setContent(page());
    const shoot=async(bytes,name,pose)=>{
      const data=JSON.stringify(bytes.toString('base64')),angle=materials?0:turn*Math.PI/180;
      const {png,renderer,textures}=await tab.evaluate(`(${draw})(Uint8Array.from(atob(${data}),c=>c.charCodeAt(0)),${angle},${JSON.stringify(pose)})`);
      console.log(renderer,textures,'material textures',pose?.recover?'| restored identical pixels':'');
      const to=path.join(out,name+(pose?'-strip':'')+'-chrome.png');
      fs.writeFileSync(to,Buffer.from(png,'base64'));console.log(to);
      return {png,textures};
    };
    if(materials){await tab.evaluate(checkUpload);await checkMaterials(shoot);}
    else for(const model of models)await shoot(fs.readFileSync(model),path.basename(model,'.glb'),strip);
    if(bad.length)throw new Error(bad.join('\n'));
  }finally{await browser.close();}
})().catch(e=>{console.error(e.message);process.exit(1);});
