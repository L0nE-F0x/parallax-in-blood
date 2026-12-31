// Compare the browser's character reader and poses with the desktop's.
// Usage: node browser/skin/test_character.mjs [folder with bin/character and bin/cast_view]
import assert from 'node:assert/strict';
import {execFileSync,spawnSync} from 'node:child_process';
import {mkdirSync,mkdtempSync,readFileSync,readdirSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {inspectCharacter,isCharacter,readCharacter} from './character.js';
import {inspectModel,loadModel} from './model.js';
import {loadSlot} from '../gallery/grid.js';
import {Cast,SHEET} from './cast.js';
import {matchClips,states} from './names.js';
import {loadSkin} from './skin.js';

const root=fileURLToPath(new URL('../../',import.meta.url)),bin=join(process.argv[2]??root,'bin');
const folder=mkdtempSync(join(tmpdir(),'character-'));
let checks=0;
const done=name=>{checks++;console.log('ok',name);};

function unpack(b){
  assert.equal(b.toString('latin1',0,4),'PXC1');
  const view=new DataView(b.buffer,b.byteOffset,b.length);let at=4;
  const take=(Type,n)=>{const out=new Type(b.buffer.slice(b.byteOffset+at,b.byteOffset+at+n*Type.BYTES_PER_ELEMENT));at+=n*Type.BYTES_PER_ELEMENT;return out;};
  const [vertices,indices,joints,shown,bind,binding,frames,parts]=take(Uint32Array,8);
  const out={joints,radius:take(Float32Array,1)[0],takes:take(Int32Array,36),strides:take(Float32Array,9),
    vertices:take(Float32Array,vertices),indices:take(Uint32Array,indices),bind:take(Float32Array,bind),binding:take(Uint8Array,binding),frames:take(Float32Array,frames),parts:[]};
  for(let i=0;i<parts;i++){
    const [first,count]=take(Uint32Array,2),factors=take(Float32Array,11);take(Int32Array,4);
    for(let k=0;k<4;k++){const n=view.getUint32(at,true);at+=4+(n+3&~3);}
    out.parts.push({first,count,factors});
  }
  return out;
}
const gap=(a,b)=>{assert.equal(a.length,b.length);let worst=0;for(let i=0;i<a.length;i++)worst=Math.max(worst,Math.abs(a[i]-b[i]));return worst;};

const specs={
  hero:{kind:'humanoid',accessories:['sword','cape'],features:{hair:'spiky'}},
  cub:{kind:'quadruped',features:{pattern:'stripes',tail:'thin'},proportions:{legs:1.3}},
  wren:{kind:'bird',accessories:['scarf']},
  slime:{kind:'blob',features:{top:'mushroom'}}
};
const files={};
for(const [name,spec] of Object.entries(specs)){
  const from=join(folder,name+'.json'),to=join(folder,name+'.glb');
  writeFileSync(from,JSON.stringify(spec));
  execFileSync('python3',['-B',join(root,'tools/character.py'),from,to],{stdio:'pipe'});
  files[name]=readFileSync(to);
}
for(const name of ['fox','keeper'])files[name]=readFileSync(new URL(name+'.glb',import.meta.url));
// Blender exports: centimetre bones, textures and a loose prop, then curved keys.
for(const name of ['tinker','ray'])files[name]=readFileSync(join(root,'tools/rigs',name+'.glb'));

function parts(bytes){const n=bytes.readUInt32LE(12);return [JSON.parse(bytes.subarray(20,20+n)),bytes.subarray(28+n)];}
function build(doc,data){
  let text=Buffer.from(JSON.stringify(doc));text=Buffer.concat([text,Buffer.alloc((4-text.length%4)%4,32)]);
  const head=Buffer.alloc(20),mid=Buffer.alloc(8);
  head.writeUInt32LE(0x46546c67,0);head.writeUInt32LE(2,4);head.writeUInt32LE(28+text.length+data.length,8);head.writeUInt32LE(text.length,12);head.writeUInt32LE(0x4e4f534a,16);
  mid.writeUInt32LE(data.length,0);mid.writeUInt32LE(0x4e4942,4);
  return Buffer.concat([head,text,mid,data]);
}
const change=(bytes,edit)=>{const [doc,data]=parts(bytes);return build(edit(doc)??doc,data);};
// Only some clips, so the importer has to make the other motions itself.
// Only a walk, named as Blender names the takes of other programs.
files.stroll=change(files.cub,d=>{d.animations=d.animations.filter(a=>a.name==='move');d.animations[0].name='Armature|walking_man|baselayer';delete d.asset.extras;});
files.few=change(files.cub,d=>{d.animations=d.animations.filter(a=>['idle','move'].includes(a.name));d.animations[1].name='Rig|Walk_Loop';delete d.asset.extras;});
files.still=change(files.hero,d=>{delete d.animations;delete d.asset.extras;});
// A collision shape says where a model is solid. Nobody draws it, nor what hangs below it.
files.solid=change(files.hero,d=>{
  const drawn=d.nodes.findIndex(n=>n.mesh!==undefined),{mesh}=d.nodes[drawn];
  d.nodes.push({name:'Collision_body',mesh,scale:[3,3,3],children:[d.nodes.length+1]},{mesh,translation:[9,0,0]});
  d.scenes[d.scene??0].nodes.push(d.nodes.length-2);
});
files.step=change(files.wren,d=>{for(const a of d.animations)for(const s of a.samplers)s.interpolation='STEP';d.asset.extras.parallax={yaw:35,stride:2};});

// Import costs include every uploaded colour space, even if two slots
// share a single decoded PNG. The original Tinker has four authored maps.
async function materialChecks(){
  const {tinker}=files,saved=globalThis.createImageBitmap;
  const shared=change(tinker,d=>{
    const m=d.materials[0];
    m.normalTexture={index:1,scale:-.5};
    m.pbrMetallicRoughness.metallicRoughnessTexture={index:1};
    m.occlusionTexture={index:1,strength:.75};
    m.emissiveTexture={index:1};m.emissiveFactor=[.25,.5,.125];
  });
  const budget=inspectModel(tinker),mixed=inspectModel(shared);
  assert.deepEqual([budget.images,budget.pixels],[4,128*128*2+64*64+32*32]);
  assert.deepEqual([mixed.images,mixed.pixels],[2,128*128*2+32*32]);
  const uri='assets/'+'0'.repeat(64)+'.glb';
  const response=async()=>({ok:true,arrayBuffer:async()=>shared});
  let decodes=0,closed=0;
  const mock=async(blob,options)=>{
    assert.equal(options.colorSpaceConversion,'none');
    const info=new DataView(await blob.arrayBuffer());decodes++;
    return {width:info.getUint32(16),height:info.getUint32(20),close(){closed++;}};
  };
  try{
    globalThis.createImageBitmap=mock;
    const full=await loadModel(tinker);
    const brass=full.children[0].material;
    assert.deepEqual([brass.map.width,brass.normalMap.map.width,brass.surfaceMap.map.width],[128,128,64]);
    assert.deepEqual([brass.normalMap.scale,brass.surfaceMap.roughness,brass.surfaceMap.metallic,brass.surfaceMap.occlusion],[1,1,1,0]);
    assert.equal(brass.surfaceMap.override,undefined);
    assert.equal(decodes,4);
    full.dispose();full.dispose();assert.equal(closed,4);
    for(const [roughness,metallic,expected] of [[7,0,[.7,0]],[-1,8,[-1,.8]],[2,-1,[.2,-1]],[-1,-1,undefined]]){
      const before=decodes;
      const model=await loadSlot({uri,roughness,metallic},response),m=model.children[0].material;
      assert.equal(decodes-before,2);
      assert.equal(m.normalMap.scale,-.5);assert.equal(m.surfaceMap.occlusion,.75);
      assert.deepEqual(m.surfaceMap.override,expected);
      assert.deepEqual(m.emissionMap.factor,[.25,.5,.125]);
      for(const slot of [m.normalMap,m.surfaceMap,m.emissionMap])assert.equal(slot.map,m.map);
      model.dispose();assert.equal(closed,decodes);
    }
    // The synthetic header claims 4096² pixels. A second GPU colour
    // space would exceed this model's limit, before any codec runs.
    const [doc,raw]=parts(shared),data=Buffer.from(raw);
    const view=doc.bufferViews[doc.images[1].bufferView];
    data.writeUInt32BE(4096,view.byteOffset+16);data.writeUInt32BE(4096,view.byteOffset+20);
    delete doc.materials[1].pbrMetallicRoughness.baseColorTexture;
    const over=build(doc,data),prior=decodes;
    assert.throws(()=>inspectModel(over),/image budget exceeded/);
    await assert.rejects(loadModel(over),/image budget exceeded/);
    assert.equal(decodes,prior);
    for(const index of [0,2]){
      const broken=change(tinker,d=>{d.images[index].uri='external.png';});
      await assert.rejects(loadModel(broken),/embedded/);
      assert.equal(decodes,prior);
    }
    // If one codec fails, the other pictures of the model are all released.
    let asked=0;
    globalThis.createImageBitmap=async(...args)=>{
      if(++asked===3)throw new Error('codec interrupted');
      return mock(...args);
    };
    await assert.rejects(loadModel(tinker),/codec interrupted/);
    assert.equal(asked,4);assert.equal(decodes,prior+3);assert.equal(closed,decodes);
  }finally{
    if(saved===undefined)delete globalThis.createImageBitmap;
    else globalThis.createImageBitmap=saved;
  }
  done('normal, surface, emission slots, shared image budget, material overrides and codec rollback');
}

try{
  await materialChecks();
  for(const [name,bytes] of Object.entries(files)){
    const path=join(folder,name+'.glb'),out=join(folder,name+'.pxc');
    writeFileSync(path,bytes);
    assert(isCharacter(bytes));
    const budget=inspectModel(bytes);
    const {ok,reason,radius,standing_half_xz,...said}=JSON.parse(execFileSync(join(bin,'character'),['inspect',path]));
    assert(ok,reason);
    const mine=inspectCharacter(bytes);
    for(const [state,row] of Object.entries(said.states)){
      const own=mine.states[state];
      assert.equal(own.clip,row.clip,name+' '+state);assert.equal(own.plays,row.plays);assert(Math.abs(own.seconds-row.seconds)<1e-9);
      if(row.stride!==undefined)assert(Math.abs(own.stride-row.stride)<2e-5,name+' '+state+' stride '+own.stride+' '+row.stride);
    }
    assert.equal(budget.triangles,said.triangles);assert.equal(budget.primitives,said.materials);assert(budget.bounds.max[1]-budget.bounds.min[1]>.5);
    // Only the tool says what it takes for legs and hands. figures.mjs compares the bones.
    delete said.states;delete mine.states;delete said.body;assert.deepEqual(mine,said);
    execFileSync(join(bin,'character'),['pack',path,out],{stdio:'pipe'});
    const native=unpack(readFileSync(out)),web=readCharacter(bytes);
    assert.deepEqual([...native.takes],web.motions.flatMap(m=>[m.first,m.steps,m.ticks,m.mode]),name);
    assert.deepEqual(native.indices,web.indices);assert.deepEqual(native.bind,web.bind);
    const count=web.bind.length/8,binding=new Uint8Array(count*20);
    for(let v=0;v<count;v++){
      binding.set(web.bones.subarray(v*4,v*4+4),v*20);
      binding.set(new Uint8Array(web.weights.buffer,v*8,8),v*20+4);binding.set(new Uint8Array(web.ink.buffer,v*8,8),v*20+12);
    }
    assert.deepEqual(native.binding,binding,name+' joints, weights and colours');
    const worst=[gap(native.vertices,web.vertices),gap(native.frames,web.frames),gap(native.strides,web.motions.map(m=>m.stride)),Math.abs(native.radius-web.radius)];
    assert(worst.every(v=>v<2e-5),name+' '+worst);
    native.parts.forEach((p,i)=>{assert.deepEqual([p.first,p.count],[web.parts[i].first,web.parts[i].count]);assert.deepEqual([...p.factors],web.parts[i].paint.factors);});
    done(`${name}: ${web.joints} joints, ${web.frames.length/12/web.joints} samples, largest difference ${Math.max(...worst).toExponential(1)}`);
  }

  const said=bytes=>JSON.stringify({...readCharacter(bytes),file:0});
  assert(said(files.solid)===said(files.hero)&&said(files.solid)!==said(files.few));
  done('collision shapes are not drawn');

  // Everything the generator offers: each choice alone, then random mixtures.
  // The desktop, the play stage and the older actors must all take the file.
  const all=join(folder,'all');mkdirSync(all);
  writeFileSync(join(folder,'all.py'),`
import json,random,sys
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0,sys.argv[1])
import character as c
def save(job):
    at,spec=job
    open(f'{sys.argv[2]}/{at:03}.glb','wb').write(c.make_character(**spec)[0]);open(f'{sys.argv[2]}/{at:03}.json','w').write(json.dumps(spec))
if __name__=='__main__':
    specs=[]
    for kind,rows in c.FEATURES.items():
        specs+=[dict(kind=kind,mood=m) for m in c.MOODS]
        specs+=[dict(kind=kind,features={k:v}) for k,vs in rows.items() for v in vs]
        specs+=[dict(kind=kind,accessories=[a]) for a,p in c.ACCESSORIES.items() if kind=='humanoid' or p not in c.HANDS]
        specs+=[dict(kind=kind,proportions={k:v}) for k in c.PROPORTIONS for v in (.6,1.6)]
    r=random.Random(7)
    for i in range(48):
        kind=r.choice(list(c.FEATURES));own={}
        for a,p in r.sample(list(c.ACCESSORIES.items()),len(c.ACCESSORIES)):
            if (kind=='humanoid' or p not in c.HANDS) and r.random()<.5: own.setdefault(p,a)
        specs.append(dict(kind=kind,mood=r.choice(c.MOODS),features={k:r.choice(v) for k,v in c.FEATURES[kind].items()},
            accessories=list(own.values())[:5],proportions={k:round(r.uniform(.6,1.6),2) for k in c.PROPORTIONS},
            colors={k:'#%06x'%r.randrange(1<<24) for k in ('main','second','accent','outfit','dark','hair','eyes')}))
    with ProcessPoolExecutor(4) as pool: list(pool.map(save,enumerate(specs),chunksize=4))
`);
  execFileSync('python3',['-B',join(folder,'all.py'),join(root,'tools'),all],{stdio:['ignore','inherit','inherit']});
  const failed=[],made=readdirSync(all).filter(f=>f.endsWith('.glb')).sort();let lit=0;
  for(const file of made){
    const bytes=readFileSync(join(all,file)),spec=readFileSync(join(all,file.replace('.glb','.json')),'utf8');
    const attempt=(who,read)=>{try{return read();}catch(e){failed.push(who+': '+spec+' '+e.message);}};
    const desktop=JSON.parse(spawnSync(join(bin,'character'),['inspect',join(all,file)],{encoding:'utf8'}).stdout);
    if(!desktop.ok)failed.push('desktop: '+spec+' '+desktop.reason);
    const mine=attempt('play stage',()=>inspectCharacter(bytes));
    if(mine&&desktop.ok)assert.deepEqual([mine.vertices,mine.triangles,mine.joints],[desktop.vertices,desktop.triangles,desktop.joints],spec);
    const actor=attempt('actor',()=>loadSkin(bytes));
    if(actor){
      // A glow in the file must reach the renderer.
      const glow=parts(bytes)[0].materials.map(m=>m.emissiveFactor??[0,0,0]).filter(v=>v.some(Boolean));
      const drawn=actor.parts.map(p=>p.material.emission??[0,0,0]).filter(v=>v.some(Boolean));
      assert.deepEqual(drawn,glow,spec);lit+=glow.length>0;actor.dispose();
    }
  }
  assert.deepEqual(failed,[]);assert(made.length>150&&lit>3);
  done(`${made.length} generated characters load in all three readers, ${lit} of them glow`);

  // The ray's back is inside out. Culled, its white belly shows from above.
  const open=bytes=>readCharacter(bytes).parts.map(p=>p.paint.open);
  assert.deepEqual(open(files.ray),[true,true,true]);
  assert.deepEqual(open(change(files.ray,d=>{delete d.materials[0].doubleSided;})),[false,true,true]);
  assert(open(files.hero).every(v=>!v));
  done('double-sided materials stay double-sided');

  // Five objects with fades, one-shots, gait changes, gaps and a late arrival.
  for(const name of ['hero','few','slime']){
    const rows=[],height=[1.7,1.7,.8,2.4,1.1];let state=9;
    const next=n=>{state=(state*48271)%2147483647;return state%n;};
    const now=height.map(()=>({clip:0,ticks:next(200),speed:0}));
    for(let t=0;t<900;t++){
      const tick=[];
      now.forEach((o,i)=>{
        o.ticks++;
        if(!next(70)){o.clip=next(8);o.ticks=0;}
        if(!next(40))o.speed=o.clip===1?next(9000):next(3)*30;
        if(!(i===4&&t<300)&&!(i===3&&t>500&&t<520)&&!(i===2&&t%50>46))tick.push([i*37+1,o.clip,o.ticks,o.speed,height[i]]);
      });
      rows.push(tick);
    }
    const script=join(folder,'script.txt'),out=join(folder,'poses.bin');
    writeFileSync(script,rows.map(r=>r.length+'\n'+r.map(x=>x.join(' ')).join('\n')).join('\n')+'\n');
    execFileSync(join(bin,'cast_view'),['poses',join(folder,name+'.pxc'),script,out],{stdio:'pipe'});
    const native=new Float32Array(readFileSync(out).buffer.slice(0)),web=readCharacter(files[name]),n=web.joints*12;
    const cast=new Cast().add(3,{joints:web.joints,frames:web.frames,takes:web.motions}),data=new Float32Array(n*8);
    let at=0,worst=0;
    for(const row of rows){
      for(const [id,clip,ticks,speed,h] of row)cast.pose(3,id,clip,ticks,speed,h);
      cast.end();
      assert.equal(cast.list.size,row.length);assert(cast.fill(data,n)<=5);
      assert.equal(new Set(row.map(([id])=>cast.row(id))).size,row.length);
      for(const [id] of row){worst=Math.max(worst,gap(native.subarray(at,at+n),data.subarray(cast.row(id)*n,cast.row(id)*n+n)));at+=n;}
    }
    assert.equal(at,native.length);assert(worst<3e-5,name+' '+worst);
    done(`${name}: ${at/n} poses match, largest difference ${worst.toExponential(1)}`);
    // The poses that a crowd shares, and the rows its people pick.
    execFileSync(join(bin,'cast_view'),['gaits',join(folder,name+'.pxc'),out],{stdio:'pipe'});
    const sheet=new Float32Array(readFileSync(out).buffer.slice(0)),crowd=new Cast(SHEET).add(3,{joints:web.joints,frames:web.frames,takes:web.motions});
    let filled=0,apart=0;
    for(let i=0;i<2000;i++){
      const row=crowd.gait(3,1+i%3,1+(i/3|0)%3,i%8*.125,i*.375,i%16*.0625,i*7.5);
      assert.equal(row,sheet[SHEET*n+i],name+' gait '+i);
    }
    crowd.fillSheets(new Set(),n,(first,poses)=>{filled++;assert.equal(first,SHEET);apart=gap(poses,sheet.subarray(0,SHEET*n));});
    assert.equal(filled,1);assert(apart<3e-5,name+' '+apart);
    const own=new Float32Array(SHEET*n).map((_,i)=>i%977);crowd.sheet(3,{rows:own,strides:Float32Array.of(1.25,2.75)});
    for(let i=0;i<2000;i++)assert.equal(crowd.gait(3,1+i%3,1+(i/3|0)%3,i%8*.125,i*.375,i%16*.0625,i*7.5),sheet[SHEET*n+2000+i],name+' own gait '+i);
    crowd.fillSheets(new Set(),n,(first,poses)=>assert.deepEqual(poses,own));
  }

  // Both readers refuse the same files for the same reason.
  const hero=files.hero,broken={
    morph:d=>{d.meshes[0].primitives[0].targets=[{POSITION:0}];},
    sparse:d=>{d.accessors[0].sparse={count:1};},
    lines:d=>{d.meshes[0].primitives[0].mode=1;},
    cycle:d=>{d.nodes[3].children=[1];},
    draco:d=>{d.extensionsRequired=['KHR_draco_mesh_compression'];},
    'texture transform':d=>{d.textures=[{source:0}];d.images=[{}];d.materials[0].pbrMetallicRoughness.baseColorTexture={index:0,extensions:{KHR_texture_transform:{}}};},
    'second UV set':d=>{d.textures=[{source:0}];d.images=[{}];d.materials[0].pbrMetallicRoughness.baseColorTexture={index:0,texCoord:1};},
    'no weights':d=>{delete d.meshes[0].primitives[0].attributes.WEIGHTS_0;},
    'no joints':d=>{delete d.meshes[0].primitives[0].attributes.JOINTS_0;},
    'missing skin':d=>{d.nodes.at(-1).skin=5;},
    'view outside':d=>{d.bufferViews[0].byteLength=1e9;},
    'accessor outside':d=>{d.accessors[0].count*=2;},
    'animated matrix':d=>{const n=d.nodes[3];delete n.translation;n.matrix=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];},
    'same node twice':d=>{d.animations[0].channels.push(d.animations[0].channels[0]);},
    interpolation:d=>{d.animations[0].samplers[0].interpolation='BEZIER';},
    'unknown state':d=>{d.asset.extras.parallax.clips.fly='idle';},
    'unknown clip':d=>{d.asset.extras.parallax.clips.idle='Idel';},
    stride:d=>{d.asset.extras.parallax.run_stride=-1;},
    roughness:d=>{d.materials[0].pbrMetallicRoughness.roughnessFactor=4;},
    version:d=>{d.asset.version='1.0';}
  };
  for(const [name,edit] of Object.entries(broken)){
    const bytes=change(hero,edit),path=join(folder,'broken.glb');
    writeFileSync(path,bytes);
    const run=spawnSync(join(bin,'character'),['inspect',path]),{ok,reason}=JSON.parse(run.stdout);
    assert(!ok&&run.status===1,name+' was accepted by the desktop');
    assert.throws(()=>readCharacter(bytes),error=>{assert.equal(error.message,reason,name);return true;});
  }
  for(const cut of [0,27,1000,hero.length-4])assert.throws(()=>readCharacter(hero.subarray(0,cut)));
  done(Object.keys(broken).length+' broken files are refused with the desktop\'s reasons');

  assert.deepEqual(matchClips(['Armature|walking_man|baselayer']),[-1,0,...Array(7).fill(-1)]);
  assert.deepEqual(matchClips(['Take 001']).map(i=>states[i]&&0),[0,...Array(8).fill(undefined)]);
  const rig=readCharacter(files.few),cast=new Cast().add(0,{joints:rig.joints,frames:rig.frames,takes:rig.motions});
  assert.throws(()=>cast.pose(1,1,0,0,0,1),/no character in slot 1/);
  for(const bad of [[9,0,0,1],[0,-1,0,1],[0,0,NaN,1],[0,0,0,0]])assert.throws(()=>cast.pose(0,1,...bad),RangeError);
  for(let id=1;id<=128;id++)cast.pose(0,id,0,0,0,1);
  assert.throws(()=>cast.pose(0,129,0,0,0,1),/More than 128/);
  done('bad calls are refused');
  console.log(checks+' checks passed');
}finally{rmSync(folder,{recursive:true});}
