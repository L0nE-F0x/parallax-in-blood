// Feet of drawn characters, measured from the corners of their soles in the
// real mesh, and the same poses in the native module and in the browser's.
// usage: node browser/play/checks/figures.mjs   (needs bin/play bin/character play-web)
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {dirname,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {readCharacter} from '../../skin/character.js';
import {Cast} from '../../skin/cast.js';
import {Game,initPlay} from '../host.js';

const root=join(dirname(fileURLToPath(import.meta.url)),'../../..'),dir=mkdtempSync(join(tmpdir(),'figures-'));
const tool=(name,...args)=>execFileSync(join(root,'bin',name),args,{encoding:'utf8',maxBuffer:1<<26});
const open=initPlay(readFileSync(join(root,'browser/play/play.wasm')));
const SETTINGS='60 180 22 150 14 250 0 0 160 120 30 1 9 150 1 0 0 0 0 0 0 0 0 0 0 180 120 0 46 10 2832970 0 3530960 1714773 9417944 20 0 100 0 0 0 0 0 0 0 0';

// A slab 4 m wide and long and 1 m high, as a GLB.
function slab(file){
  const p=[],n=[],t=[];
  for(const [axis,side] of [[0,1],[0,-1],[1,1],[1,-1],[2,1],[2,-1]]){
    const at=p.length/3,u=(axis+1)%3,v=(axis+2)%3;
    for(const [a,b] of [[-1,-1],[1,-1],[1,1],[-1,1]]){
      const c=[0,0,0],m=[0,0,0];c[axis]=side;c[u]=a;c[v]=b;m[axis]=side;
      p.push(c[0]*2,(c[1]+1)/2,c[2]*2);n.push(...m);
    }
    t.push(...(side>0?[0,1,2,0,2,3]:[0,2,1,0,3,2]).map(k=>at+k));
  }
  const bin=Buffer.concat([Buffer.from(new Float32Array(p).buffer),Buffer.from(new Float32Array(n).buffer),Buffer.from(new Uint16Array(t).buffer)]);
  const doc=Buffer.from(JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
    meshes:[{primitives:[{attributes:{POSITION:0,NORMAL:1},indices:2}]}],buffers:[{byteLength:bin.length}],
    bufferViews:[{buffer:0,byteLength:288},{buffer:0,byteOffset:288,byteLength:288},{buffer:0,byteOffset:576,byteLength:72}],
    accessors:[{bufferView:0,componentType:5126,count:24,type:'VEC3',min:[-2,0,-2],max:[2,1,2]},{bufferView:1,componentType:5126,count:24,type:'VEC3'},{bufferView:2,componentType:5123,count:36,type:'SCALAR'}]}));
  const pad=(b,c)=>Buffer.concat([b,Buffer.alloc(-b.length&3,c)]),a=pad(doc,32),b=pad(bin,0),h=Buffer.alloc(20),g=Buffer.alloc(8);
  h.write('glTF');h.writeUInt32LE(2,4);h.writeUInt32LE(28+a.length+b.length,8);h.writeUInt32LE(a.length,12);h.write('JSON',16);
  g.writeUInt32LE(b.length);g.write('BIN\0',4);writeFileSync(file,Buffer.concat([h,a,g,b]));
}

// Items: x z height yaw slot. Parts: role motion speed range angle health scale lift. Deeds: rows of @acting.
function scene(speed,items,parts,deeds=[]){
  const lines=['PARALLAX 6',`0 2 2 ${items.length+1} ${Array(48).fill(-1).join(' ')}`,`${items.length} ${parts.length} 0 0`,`0 ${speed} ${SETTINGS}`];
  items.forEach((p,i)=>lines.push(`${p.join(' ')} ${i+1} - -`));
  parts.forEach(([role,motion,rate,range,angle,health,scale,lift],i)=>lines.push([i+1,role,motion,0,0,rate,range,angle,0,0,health,0,scale,lift,-1].join(' ')));
  if(deeds.length)lines.push('@acting '+deeds.length,...deeds.map(row=>row.join(' ')));
  return lines.join('\n')+'\n';
}
const man=[1,0,0,0,0,0,100,0],step=lift=>[17,0,0,0,0,0,30,lift];
const SCENES={
  flat:[25,[[0,0,2,0,0]],[man],[[60],[300,100],[120],[180,0,100],[180,-100,-60],[120]]],
  stairs:[18,[[0,0,2,0,0],...[0,1,2,3,4].map(k=>[4+k,0,1,0,1])],[man,...[0,1,2,3,4].map(k=>step(3*k))],[[30],[480,100],[120]]],
  platform:[18,[[0,0,2,0,0],[0,0,1,0,1]],[man,[17,1,15,60,90,0,30,0]],[[300],[60,60],[240],[60,-60],[240]]],
  mixed:[30,[[0,0,2,0,0],[5,2,2,0,0],[-3,1,2,0,0],[3,-4,1,0,1]],[man,[5,3,15,80,0,3,100,0],[18,0,30,80,0,0,100,0],step(0)],[[100,100],[2,0,0,4],[200,60,-80],[1,0,0,1],[200,-100]]],
  // The player has one crate from the start and takes another one from a friend, who fetched it.
  hands:[25,[[0,0,2,0,0],[3,0,2,0,0],[0,2,1,0,1],[4,1,1,0,1]],[man,[0,0,0,0,0,0,90,0],[0,0,0,0,0,0,12,0],[0,0,0,0,0,0,10,0]],[[200],[200,30,20],[500],[60,0,60]],
    [[1,0,0,0,3,0,2,0,0,0],[1,0,30,2,3,0,0,0,0,0],[2,0,10,0,4,0,0,0,0,0],[2,0,55,1,4,1,0,0,0,0]]],
};

// The same person as a machine of stiff parts: one mesh for each bone, hung on it by a node of its own, and no skin.
function stiff(from,to){
  const raw=readFileSync(from),n=raw.readUInt32LE(12),doc=JSON.parse(raw.subarray(20,20+n)),c=readCharacter(new Uint8Array(raw));
  const old=raw.subarray(28+n),pieces=[old],views=doc.bufferViews,joints=doc.skins[0].joints;let size=old.length;
  const put=(array,componentType,type,more={})=>{const b=Buffer.from(array.buffer);views.push({buffer:0,byteOffset:size,byteLength:b.length});pieces.push(b);size+=b.length;
    doc.accessors.push({bufferView:views.length-1,componentType,count:array.length/{SCALAR:1,VEC3:3}[type],type,...more});return doc.accessors.length-1;};
  const names=c.skeleton.names,holds=v=>[0,1,2,3].reduce((t,k)=>c.weights[v*4+k]>c.weights[v*4+t]?k:t,0);doc.meshes=[];
  for(const node of doc.nodes){delete node.mesh;delete node.skin;}
  names.forEach((name,j)=>{
    const inverse=c.skeleton.inverse.subarray(j*16,j*16+16),p=[],normal=[];
    for(let t=0;t<c.indices.length;t+=3){
      if(c.bones[c.indices[t]*4+holds(c.indices[t])]!==j)continue;
      for(let k=0;k<3;k++){const v=c.indices[t+k]*8,q=[0,1,2].map(r=>inverse[r]*c.bind[v]+inverse[4+r]*c.bind[v+1]+inverse[8+r]*c.bind[v+2]+inverse[12+r]);p.push(...q);normal.push(0,1,0);}
    }
    if(!p.length)return;
    const low=[0,1,2].map(k=>Math.min(...p.filter((_,i)=>i%3===k))),high=[0,1,2].map(k=>Math.max(...p.filter((_,i)=>i%3===k)));
    doc.meshes.push({primitives:[{attributes:{POSITION:put(new Float32Array(p),5126,'VEC3',{min:low.map(Math.fround),max:high.map(Math.fround)}),NORMAL:put(new Float32Array(normal),5126,'VEC3')}}]});
    const bone=doc.nodes[joints.find(i=>doc.nodes[i].name===name)];
    (bone.children??=[]).push(doc.nodes.length);doc.nodes.push({name:'Part '+j,mesh:doc.meshes.length-1});
  });
  delete doc.skins;delete doc.materials;delete doc.textures;delete doc.images;delete doc.samplers;doc.buffers=[{byteLength:size}];
  const text=Buffer.from(JSON.stringify(doc)),a=Buffer.concat([text,Buffer.alloc(-text.length&3,32)]),h=Buffer.alloc(20),g=Buffer.alloc(8);
  h.write('glTF');h.writeUInt32LE(2,4);h.writeUInt32LE(28+a.length+size,8);h.writeUInt32LE(a.length,12);h.write('JSON',16);g.writeUInt32LE(size);g.write('BIN\0',4);
  writeFileSync(to,Buffer.concat([h,a,g,...pieces]));
}

// The rows of a model as a page hands them to the game, and its lowest sole corners.
function character(file){
  const c=readCharacter(new Uint8Array(readFileSync(file))),feet=new Map();
  for(let v=0;v<c.bones.length/4;v++){
    let k=0;for(let i=1;i<4;i++)if(c.weights[v*4+i]>c.weights[v*4+k])k=i;
    const j=c.bones[v*4+k];
    // What also hangs on the shin bends with it, whatever the foot does.
    if(c.weights[v*4+k]<60000||!/foot|(leg|front|back)3/i.test(c.skeleton.names[j]))continue;
    if(!feet.has(j))feet.set(j,[]);feet.get(j).push(v);
  }
  c.soles=[...feet.values()].map(vs=>{const low=Math.min(...vs.map(v=>c.vertices[v*8+1]));return vs.filter(v=>c.vertices[v*8+1]<low+.012);});
  return {...c,takes:c.motions};
}
function corner(c,rows,v,at,tall){
  const p=[0,0,0],b=c.bind;
  for(let k=0;k<4;k++){const w=c.weights[v*4+k]/65535,m=c.bones[v*4+k]*12;if(w)for(let r=0;r<3;r++)p[r]+=w*(rows[m+r*4]*b[v*8]+rows[m+r*4+1]*b[v*8+1]+rows[m+r*4+2]*b[v*8+2]+rows[m+r*4+3]);}
  const s=Math.sin(at.yaw),k=Math.cos(at.yaw);
  return [at.x+(p[0]*k+p[2]*s)*tall,at.y+p[1]*tall,at.z+(p[2]*k-p[0]*s)*tall];
}
const objects=g=>Array.from({length:g.now.count},(_,i)=>({x:g.now.x[i],y:g.now.y[i],z:g.now.z[i],yaw:g.now.yaw[i],scale:g.now.scale[i],id:g.now.id[i],flags:g.now.flags[i]}));

// Slip over the ground and depth under it of what touches it, tick by tick.
class Measure{
  slip=0;walked=0;deep=0;touch=0;#last=[];
  add(c,rows,all,items,before){
    const me=all[0],tall=items[0][2]*me.scale;
    const boxes=all.slice(1).filter(o=>items[o.id-1][4]===1).map(o=>({x:o.x,z:o.z,y:o.y+o.scale*items[o.id-1][2],h:2*o.scale*items[o.id-1][2]}));
    if(before)this.walked+=Math.hypot(me.x-before.x,me.z-before.z);
    c.soles.forEach((vs,i)=>{
      let best=null;
      for(const v of vs){
        const p=corner(c,rows,v,me,tall);let y=0,on=-1;
        boxes.forEach((b,k)=>{if(Math.abs(p[0]-b.x)<b.h&&Math.abs(p[2]-b.z)<b.h&&b.y<me.y+.45&&b.y>y){y=b.y;on=k;}});
        // How far inside: down from the top, or in from the nearest side.
        const b=boxes[on],side=b?Math.min(b.h-Math.abs(p[0]-b.x),b.h-Math.abs(p[2]-b.z)):1;
        this.deep=Math.max(this.deep,Math.min(y-p[1],side));
        if(!best||p[1]-y<best.gap)best={v,p,gap:p[1]-y,on,box:boxes[on]};
      }
      const old=this.#last[i];
      if(old&&old.gap<.005&&best.gap<.005){
        const p=corner(c,rows,old.v,me,tall),b=old.on>=0?boxes[old.on]:null;
        this.slip+=Math.hypot(p[0]-old.p[0]-(b?b.x-old.box.x:0),p[2]-old.p[2]-(b?b.z-old.box.z:0));this.touch++;
      }
      this.#last[i]=best;
    });
  }
}

function run(name,c,file){
  const [speed,items,parts,plan,deeds]=SCENES[name],path=join(dir,name);
  writeFileSync(path+'.pxs',scene(speed,items,parts,deeds));
  tool('play','pack',path+'.pxs',file,join(dir,'slab.glb'),'--out',path+'.bin');
  writeFileSync(path+'.json',JSON.stringify({steps:plan.map(([ticks,x=0,z=0,b=0])=>({ticks,x,z,...(b&1?{dash:true}:{}),...(b&4?{jump:true}:{})}))}));
  const native=JSON.parse(tool('play','figures',path+'.bin',path+'.json',file,join(dir,'slab.glb')));
  const g=new Game(open,new Uint8Array(readFileSync(path+'.bin')));
  g.cast(new Map([[0,c]]));
  const old=new Cast().add(0,{joints:c.joints,frames:c.frames,takes:c.motions}),room=new Float32Array(256*12);
  const [clips,own]=[new Measure(),new Measure()],trace=[];
  let before=null,clip=-1,since=0,held=0;
  const look=()=>{
    const all=objects(g),hash=createHash('sha256'),me=all[0];
    // Drawn turned and smaller, as before a game begins. What it holds goes along on both hosts.
    g.draws(me.id,me.x,me.y,me.z,me.yaw+.75,.875*items[0][2]*me.scale);
    for(const o of all)for(const part of [.5,1]){
      const rows=g.figure(o.id,o.x,o.y,o.z,o.yaw,items[o.id-1][2]*o.scale,part);
      if(rows)hash.update(new Uint8Array(rows.buffer,rows.byteOffset,rows.byteLength));
      if(rows&&part===1&&o===all[0])own.add(c,rows,all,items,before);
      const hand=g.held(o.id,part);
      if(hand){hash.update(new Uint8Array(new Float32Array(hand).buffer));held++;}
    }
    trace.push(hash.digest('hex').slice(0,16));
    const now=me.flags>>8&15;since=now===clip?since+1:0;clip=now;
    old.pose(0,me.id,now,since,before?Math.round(Math.hypot(me.x-before.x,me.z-before.z)*120000):0,items[0][2]*me.scale);old.end();old.fill(room);
    clips.add(c,room,all,items,before);before=me;
  };
  look();
  for(const [ticks,x=0,z=0,buttons=0] of plan)for(let i=0;i<ticks;i++){assert(g.advance(x,z,buttons));look();}
  assert.deepEqual(trace,native.trace,name+': the native module and the browser draw different joints');
  return {native,clips,own,held,ticks:g.tick,digest:g.digest()};
}

try{
  slab(join(dir,'slab.glb'));
  const made=join(dir,'man.glb');
  execFileSync('python3',['-B','-c',`import sys;sys.path.insert(0,${JSON.stringify(join(root,'tools'))});from character import make_character;open(sys.argv[1],'wb').write(make_character(kind='humanoid',features={'outfit':'overalls'})[0])`,made]);
  const c=character(made);
  for(const [name,limit] of [['flat',.03],['stairs',.06],['platform',.03]]){
    const {native,clips,own,ticks}=run(name,c,made),rate=m=>m.slip/Math.max(1,m.walked);
    assert.equal(native.legs[0],2);assert.equal(native.legs[1],0);assert.equal(native.ticks,ticks);
    console.log(`${name}: slides ${(rate(clips)*1000).toFixed(0)} -> ${(rate(own)*1000).toFixed(0)} mm a metre, sinks ${(clips.deep*1000).toFixed(1)} -> ${(own.deep*1000).toFixed(1)} mm, ${ticks} ticks equal on both hosts`);
    assert(rate(own)<limit&&rate(own)<rate(clips)*.4&&own.deep<.006&&own.touch>300,`${name}: ${own.touch} touches`);
  }
  run('mixed',c,made);
  {
    const {held,ticks}=run('hands',c,made);
    console.log(`hands: ${held/2} places of things in hands in ${ticks} ticks, equal on both hosts`);
    assert(held>600);
    // A player that is drawn turned, as on the title, turns with what it holds: palm and crate stay together.
    const g=new Game(open,new Uint8Array(readFileSync(join(dir,'hands.bin'))));g.cast(new Map([[0,c]]));
    for(let i=0;i<100;i++)g.advance(0,0,0);
    const me=objects(g)[0],hand=c.skeleton.names.indexOf('handL'),on=v=>[0,1,2,3].reduce((w,k)=>w+(c.bones[v*4+k]===hand?c.weights[v*4+k]:0),0);
    let v=0;for(let i=1;i<c.bones.length/4;i++)if(on(i)>on(v))v=i;
    assert(hand>=0&&on(v)>20000);
    const gap=(yaw,tall)=>{
      const at={...me,yaw};g.draws(me.id,me.x,me.y,me.z,yaw,tall);
      const p=corner(c,g.figure(me.id,me.x,me.y,me.z,yaw,tall),v,at,tall),h=g.held(3);
      return Math.hypot(p[0]-h[0],p[1]-h[1],p[2]-h[2])/tall;
    };
    const near=gap(me.yaw,2);
    for(const [yaw,tall] of [[1.5,2],[-2.6,2],[.8,1.2]])assert(Math.abs(gap(me.yaw+yaw,tall)-near)<.002,`a crate leaves the hands of a player drawn turned by ${yaw}: ${gap(me.yaw+yaw,tall)} instead of ${near}`);
  }
  // Bones that no vertex names still carry its parts, so it stands on its feet like the one of skin.
  const machine=join(dir,'machine.glb');stiff(made,machine);
  if(process.argv[2])writeFileSync(process.argv[2],readFileSync(machine));
  const body=file=>JSON.parse(tool('character','inspect',file)).body,m=character(machine);
  assert.deepEqual({...body(machine),finger_joints:0},{...body(made),finger_joints:0});
  assert(m.skeleton.names.some(n=>/^leg3L\tPart \d+$/.test(n)));
  {
    const {native,clips,own}=run('flat',m,machine),rate=m=>m.slip/Math.max(1,m.walked);
    assert.equal(native.legs[0],2);
    console.log(`stiff parts: slide ${(rate(clips)*1000).toFixed(0)} -> ${(rate(own)*1000).toFixed(0)} mm a metre`);
    assert(rate(own)<.03&&own.touch>300);
  }
  // A game that never heard of figures plays the same, and so does an old module.
  const bytes=new Uint8Array(readFileSync(join(dir,'mixed.bin'))),plain=new Game(open,bytes),watched=new Game(open,bytes);
  watched.cast(new Map([[0,c]]));
  const older=new Game(()=>{const {px_figure_open,...rest}=open();return rest;},bytes);
  older.cast(new Map([[0,c]]));
  assert.equal(older.figure(1,0,0,0,0,2),null);
  for(let i=0;i<300;i++){for(const g of [plain,watched,older])g.advance(100,i%50,0);watched.rest(3);}
  assert.equal(plain.digest(),watched.digest());assert.equal(plain.digest(),older.digest());
  assert.deepEqual(plain.save(),watched.save());
  // A thing without legs keeps the very matrices of its clips.
  const cast=new Cast().add(0,{joints:c.joints,frames:c.frames,takes:c.motions}),[a,b]=[new Float32Array(256*12),new Float32Array(256*12)];
  cast.pose(0,1,1,30,1500,2);cast.end();cast.fill(a);cast.take(1,a.map(v=>v+1).subarray(0,c.joints*12));cast.fill(b);assert.notDeepEqual(a,b);
  cast.take(1,null);cast.fill(b);assert.deepEqual(a,b);
  console.log('ok: feet hold on both hosts');
}finally{rmSync(dir,{recursive:true,force:true});}
