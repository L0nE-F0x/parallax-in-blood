// Read any GLB 2.0 character the desktop reads, with the same limits, the same
// reasons for refusing one and the same samples. The twin is
// assets/character.blood. Change both together.
import {Mesh} from '../engine/scene.js';
import {bindMap,decodeImages,snapshotImages} from '../crew/glb.js';
import {matchClips,states} from './names.js';
import {bakeSkin,identity,product,trsMatrix} from './motion.js';

const JOINTS=256,LIMBS=1024,CLIPS=128,VERTICES=262144,CORNERS=1572864;
const fail=why=>{throw new Error(why);};
const dict=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const whole=n=>Number.isSafeInteger(n)&&n>=0;
const has=x=>x!==undefined;
const object=(x,what)=>dict(x)?x:fail('The GLB has a damaged '+what+'.');
const list=(x,what)=>x===undefined?[]:Array.isArray(x)?x:fail('The GLB has a damaged '+what+' list.');
const pick=(array,id,what)=>object(whole(id)?list(array,what)[id]:undefined,what);
const index=(x,fallback)=>x===undefined?fallback:whole(x)?x:fail('The GLB has a damaged number.');
function vector(x,n){
  if(!Array.isArray(x)||x.length!==n||!x.every(v=>Number.isFinite(v)&&Math.abs(v)<=1e8))fail('The GLB has a damaged vector.');
  return x;
}

function open(input){
  const bytes=input instanceof Uint8Array?input:new Uint8Array(input),view=new DataView(bytes.buffer,bytes.byteOffset,bytes.length);
  const u32=i=>view.getUint32(i,true);
  if(bytes.length<28||bytes.length>134217728||u32(0)!==0x46546c67||u32(4)!==2||u32(8)!==bytes.length)fail('Expected a binary glTF 2.0 file.');
  const size=u32(12),start=28+size;
  if(size>8388608||size%4||start>bytes.length||u32(16)!==0x4e4f534a||u32(24+size)!==0x4e4942||u32(20+size)+start!==bytes.length)fail('The GLB header is damaged.');
  let doc;
  try{doc=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(20,20+size)));}
  catch{fail('The GLB has damaged JSON.');}
  return {doc:object(doc,'document'),bin:new DataView(bytes.buffer,bytes.byteOffset+start,bytes.length-start)};
}
/** True when a file needs this reader instead of the static one. */
export function isCharacter(bytes){
  try{const {doc}=open(bytes);return !!(doc.animations?.length||doc.skins?.length);}catch{return false;}
}

// Every byte a later read touches is inside its buffer view.
const widths={5120:1,5121:1,5122:2,5123:2,5125:4,5126:4},shapes={SCALAR:1,VEC2:2,VEC3:3,VEC4:4,MAT4:16};
function lane(book,id,lanes,limit){
  const a=book.doc.accessors?.[id];
  if(!whole(id)||!dict(a))fail('An accessor index is out of range.');
  if(has(a.sparse)||has(a.extensions)||!has(a.bufferView))fail('Sparse or compressed accessors are not supported. Run tools/prepare_glb.py on the file.');
  const view=book.doc.bufferViews?.[a.bufferView],{count,componentType:kind}=a,width=widths[kind];
  if(shapes[a.type]!==lanes||!whole(count)||count===0||count>limit||!dict(view))fail('An accessor has the wrong type or too many elements.');
  if(!width)fail('An accessor has an unknown component type.');
  const offset=index(view.byteOffset,0),length=index(view.byteLength,-1),stride=index(view.byteStride,0),at=index(a.byteOffset,0);
  if(view.buffer!==0||length<=0||offset>book.limit||length>book.limit-offset||stride>252||has(view.extensions))fail('A buffer view is outside the file or compressed.');
  const size=width*lanes,step=stride||size;
  if(step<size||at>length||at%width||offset%width||(count-1)*step+size>length-at)fail('An accessor reads outside its buffer view.');
  return {at:at+offset,step,count,kind,width,lanes,norm:a.normalized===true};
}
function component(bin,a,i,k){
  const at=a.at+i*a.step+k*a.width;
  switch(a.kind){
    case 5126:return bin.getFloat32(at,true);
    case 5121:return a.norm?bin.getUint8(at)/255:bin.getUint8(at);
    case 5123:return a.norm?bin.getUint16(at,true)/65535:bin.getUint16(at,true);
    case 5120:return a.norm?Math.max(bin.getInt8(at)/127,-1):bin.getInt8(at);
    case 5122:return a.norm?Math.max(bin.getInt16(at,true)/32767,-1):bin.getInt16(at,true);
    default:return bin.getUint32(at,true);
  }
}
function floats(book,id,lanes,limit){
  const a=lane(book,id,lanes,limit),out=new Float64Array(a.count*lanes);
  if(a.kind!==5126&&!a.norm)fail('Expected float or normalized integer values.');
  for(let i=0,o=0;i<a.count;i++)for(let k=0;k<lanes;k++){
    const v=component(book.bin,a,i,k);
    if(!Number.isFinite(v)||Math.abs(v)>1e8)fail('The GLB contains a number that is not finite or is too large.');
    out[o++]=v;
  }
  return out;
}

function readLimbs(book){
  const {doc}=book,nodes=list(doc.nodes,'node');
  if(nodes.length>LIMBS)fail('The GLB has more than 1024 nodes.');
  book.limbs=nodes.map(raw=>{
    const node=object(raw,'node'),limb={parent:-2,matrix:null,trs:[0,0,0,0,0,0,1,1,1,1],mesh:node.mesh,skin:node.skin,unseen:/^collision/i.test(node.name??'')};
    if(has(node.matrix)){
      const m=vector(node.matrix,16);
      if(has(node.translation)||has(node.rotation)||has(node.scale)||m[3]||m[7]||m[11]||m[15]!==1)fail('A node matrix is not affine.');
      limb.matrix=m;
    }else for(const [key,at,n] of [['translation',0,3],['rotation',3,4],['scale',7,3]])
      if(has(node[key]))vector(node[key],n).forEach((v,k)=>{limb.trs[at+k]=v;});
    const [,,,x,y,z,w]=limb.trs;
    if(Math.abs(x*x+y*y+z*z+w*w-1)>.001)fail('A node rotation is not a unit quaternion.');
    return limb;
  });
  const scene=pick(doc.scenes,index(doc.scene,0),'scene'),stack=[...list(scene.nodes,'scene')].reverse().map(id=>[id,-1]);
  book.order=[];
  while(stack.length){
    const [id,parent]=stack.pop(),limb=whole(id)?book.limbs[id]:undefined;
    if(!limb||limb.parent!==-2)fail('The node tree has a cycle, a node with two parents or a missing node.');
    limb.parent=parent;book.order.push(id);
    // A collision shape and everything in it is not drawn.
    limb.unseen||=parent>=0&&book.limbs[parent].unseen;
    if(limb.unseen)limb.mesh=undefined;
    for(const child of [...list(nodes[id].children,'child')].reverse())stack.push([child,id]);
  }
}

const paths={translation:0,rotation:1,scale:2},modes={LINEAR:0,STEP:1,CUBICSPLINE:2};
function readClip(book,anim){
  const samplers=list(anim.samplers,'sampler'),clip={tracks:[],begin:1e20,end:0};
  if(samplers.length>LIMBS*3)fail('A clip has too many samplers.');
  if(!samplers.every(s=>dict(s)&&has(modes[s.interpolation??'LINEAR'])))fail('A clip uses an unknown interpolation.');
  let keys=0;
  for(const raw of list(anim.channels,'channel')){
    const channel=object(raw,'channel'),target=object(channel.target,'channel'),path=paths[target.path],limb=target.node;
    if(!has(path)||!has(limb))continue; // Morph weights have no mesh to act on here.
    const s=samplers[channel.sampler];
    if(!s||!book.limbs[limb])fail('A clip refers to a missing sampler or node.');
    if(book.limbs[limb].matrix)fail('A clip animates a node that has a matrix. Export it with translation, rotation and scale.');
    if(clip.tracks.some(t=>t.limb===limb&&t.path===path))fail('A clip animates the same node twice.');
    const mode=modes[s.interpolation??'LINEAR'],times=floats(book,s.input,1,65536),lanes=path===1?4:3,need=times.length*(mode===2?3:1);
    const values=floats(book,s.output,lanes,need);
    keys+=need;
    if(values.length!==need*lanes||keys>2000000)fail('A clip has mismatched keys or more than two million of them.');
    times.forEach((t,i)=>{if(t<0||t>3600||i&&t<=times[i-1])fail('Clip key times must increase from zero.');});
    clip.begin=Math.min(clip.begin,times[0]);clip.end=Math.max(clip.end,times.at(-1));
    clip.tracks.push({limb,path,mode,times,values});
  }
  if(!clip.tracks.length)clip.begin=0;
  return clip;
}

function paintMap(doc,info){
  if(!has(info))return -1;
  if(has(object(info,'texture').extensions?.KHR_texture_transform))fail('A material moves its texture with KHR_texture_transform. Bake the UVs before exporting.');
  if(index(info.texCoord,0)!==0)fail('Textures must use the first UV set.');
  const {source}=pick(doc.textures,info.index,'texture');
  return whole(source)?source:fail('A texture has no PNG or JPEG image.');
}
function factor(row,key,fallback,high=1){
  const v=row[key]??fallback;
  if(!Number.isFinite(v)||v<-high||v>high||high===1&&v<0)fail('A material factor is out of range.');
  return Math.fround(v);
}
// Optional material extensions refine a look the core material already gives.
function readPaint(doc,id){
  const paint={maps:[-1,-1,-1,-1],factors:[1,1,1,1,Math.fround(.7),0,1,0,0,0,0],tint:[1,1,1],refs:[],open:false};
  if(!has(id))return paint;
  const mat=pick(doc.materials,id,'material'),pbr=mat.pbrMetallicRoughness;
  paint.open=mat.doubleSided===true;
  if(has(pbr)){
    paint.maps[0]=paintMap(doc,object(pbr,'material').baseColorTexture);paint.maps[2]=paintMap(doc,pbr.metallicRoughnessTexture);
    paint.refs[0]=pbr.baseColorTexture;paint.refs[2]=pbr.metallicRoughnessTexture;
    if(has(pbr.baseColorFactor)){
      const rgba=vector(pbr.baseColorFactor,4);
      if(rgba.some(v=>v<0||v>1))fail('A material factor is out of range.');
      paint.tint=rgba.slice(0,3);paint.factors[3]=Math.fround(rgba[3]);
    }
    const mapped=paint.maps[2]>=0;
    paint.factors[4]=factor(pbr,'roughnessFactor',1);paint.factors[5]=factor(pbr,'metallicFactor',mapped?1:0);
  }
  paint.refs[1]=mat.normalTexture;paint.refs[3]=mat.emissiveTexture;
  if(has(mat.normalTexture)){paint.maps[1]=paintMap(doc,mat.normalTexture);paint.factors[6]=factor(mat.normalTexture,'scale',1,1e8);}
  if(has(mat.occlusionTexture)&&paint.maps[2]>=0&&paintMap(doc,mat.occlusionTexture)===paint.maps[2])paint.factors[7]=factor(mat.occlusionTexture,'strength',1);
  if(has(mat.emissiveFactor))vector(mat.emissiveFactor,3).forEach((v,k)=>{paint.factors[8+k]=Math.fround(Math.min(1,Math.max(0,v)));});
  if(has(mat.emissiveTexture))paint.maps[3]=paintMap(doc,mat.emissiveTexture);
  return paint;
}
const alike=(a,b)=>a.factors.every((v,k)=>v===b.factors[k])&&a.maps.every((v,k)=>v===b.maps[k]);
function paintSlot(flesh,paint){
  const found=flesh.paints.findIndex(p=>alike(p,paint));
  if(found>=0){flesh.paints[found].open||=paint.open;return found;}
  if(flesh.paints.length>=16)fail('The character needs more than 16 different materials. Share textures or surface values.');
  flesh.corners.push([]);
  return flesh.paints.push(paint)-1;
}
function jointIndex(flesh,limb,inverse){
  const found=flesh.joints.findIndex(j=>j.limb===limb&&j.inverse.every((v,k)=>v===inverse[k]));
  if(found>=0)return found;
  if(flesh.joints.length>=JOINTS)fail('The character moves with more than 256 joints. Export deform bones only.');
  return flesh.joints.push({limb,inverse})-1;
}
function smoothNormals(p,corners){
  const out=new Float64Array(p.length);
  for(let t=0;t<corners.length;t+=3){
    const [a,b,c]=[corners[t]*3,corners[t+1]*3,corners[t+2]*3];
    const u=[p[b]-p[a],p[b+1]-p[a+1],p[b+2]-p[a+2]],v=[p[c]-p[a],p[c+1]-p[a+1],p[c+2]-p[a+2]];
    const n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];
    for(const at of [a,b,c])for(let k=0;k<3;k++)out[at+k]+=n[k];
  }
  return out;
}
const unit=x=>Math.floor(Math.min(1,Math.max(0,x))*65535+.5);

function readPart(book,part,limb,bones,flesh){
  const {doc,bin}=book;
  if((part.mode??4)!==4)fail('Only triangle meshes are supported.');
  if(has(part.targets))fail('Morph targets (shape keys) are not supported. Apply or remove them before exporting.');
  if(has(part.extensions))fail('A mesh is compressed. Run tools/prepare_glb.py on the file.');
  const attrs=object(part.attributes,'mesh'),position=floats(book,attrs.POSITION,3,VERTICES),n=position.length/3;
  if(flesh.count+n>VERTICES)fail('The character has more than 262144 vertices. Reduce it first.');
  let corners;
  if(has(part.indices)){
    const a=lane(book,part.indices,1,CORNERS);
    if(a.kind===5126||a.norm)fail('Triangle indices must be plain integers.');
    corners=new Uint32Array(a.count);
    for(let i=0;i<a.count;i++){
      const v=component(bin,a,i,0);
      if(v<0||v>=n)fail('A triangle uses a missing vertex.');
      corners[i]=v;
    }
  }else corners=Uint32Array.from({length:n},(_,i)=>i);
  if(!corners.length||corners.length%3||flesh.total+corners.length>CORNERS)fail('The character has incomplete triangles or more than 524288 of them.');
  const normal=has(attrs.NORMAL)?floats(book,attrs.NORMAL,3,n):smoothNormals(position,corners);
  const uv=has(attrs.TEXCOORD_0)?floats(book,attrs.TEXCOORD_0,2,n):new Float64Array(n*2);
  const paint=readPaint(doc,part.material);
  let ink=null,lanes=0;
  if(has(attrs.COLOR_0)){lanes=doc.accessors?.[attrs.COLOR_0]?.type==='VEC4'?4:3;ink=floats(book,attrs.COLOR_0,lanes,n);}
  if(normal.length!==n*3||uv.length!==n*2||ink&&ink.length!==n*lanes)fail('Vertex attributes have different lengths.');
  // Up to eight influences. The strongest four move the vertex.
  const sets=[];
  if(bones)for(const k of [0,1]){
    if(!has(attrs['JOINTS_'+k]))continue;
    if(!has(attrs['WEIGHTS_'+k]))fail('A mesh has joints without weights.');
    const ids=lane(book,attrs['JOINTS_'+k],4,n),share=lane(book,attrs['WEIGHTS_'+k],4,n);
    if(![5121,5123].includes(ids.kind)||ids.norm||share.kind!==5126&&!(share.norm&&[5121,5123].includes(share.kind))||ids.count!==n||share.count!==n)
      fail('Joints must be u8 or u16, and weights float or normalized u8 or u16.');
    sets.push([ids,share]);
  }
  if(bones&&!sets.length)fail('A skinned mesh has no JOINTS_0 and WEIGHTS_0.');
  const map=new Map(),rigid=bones?0:jointIndex(flesh,limb,identity());
  const out={bind:new Float32Array(n*8),bones:new Uint8Array(n*4),weights:new Uint16Array(n*4),ink:new Uint16Array(n*4)};
  for(let i=0;i<n;i++){
    const len=Math.sqrt(normal[i*3]**2+normal[i*3+1]**2+normal[i*3+2]**2);
    for(let k=0;k<3;k++){
      out.bind[i*8+k]=position[i*3+k];
      out.bind[i*8+3+k]=len<1e-9?(k===1?1:0):normal[i*3+k]/len;
    }
    out.bind[i*8+6]=uv[i*2];out.bind[i*8+7]=uv[i*2+1];
    const ids=[rigid,0,0,0],shares=[bones?0:1,0,0,0];
    for(const [joints,weights] of sets)for(let k=0;k<4;k++){
      const w=component(bin,weights,i,k);
      if(w===0)continue;
      const j=component(bin,joints,i,k);
      if(!Number.isFinite(w)||w<0||w>1.01||j>=bones.length)fail('A vertex has an invalid joint or weight.');
      let low=0;
      for(let s=1;s<4;s++)if(shares[s]<shares[low])low=s;
      if(w<=shares[low])continue;
      shares[low]=w;ids[low]=j;
    }
    const sum=shares[0]+shares[1]+shares[2]+shares[3];
    if(sum<.001)fail('A vertex has no joint weights. Weight every vertex before exporting.');
    const packed=[0,0,0,0];
    let left=65535,top=0;
    for(let k=0;k<4;k++){
      if(!shares[k]){ids[k]=0;continue;}
      if(bones){
        if(!map.has(ids[k]))map.set(ids[k],jointIndex(flesh,bones[ids[k]].limb,bones[ids[k]].inverse));
        ids[k]=map.get(ids[k]);
      }
      packed[k]=Math.floor(shares[k]/sum*65535+.5);left-=packed[k];
      if(packed[k]>packed[top])top=k;
    }
    packed[top]+=left;
    out.bones.set(ids,i*4);out.weights.set(packed,i*4);
    for(let k=0;k<3;k++)out.ink[i*4+k]=unit(paint.tint[k]*(ink?Math.min(1,Math.max(0,ink[i*lanes+k])):1));
    out.ink[i*4+3]=unit(lanes===4?ink[i*4+3]:1);
  }
  const slot=paintSlot(flesh,paint);
  flesh.runs.push([flesh.count,slot,flesh.corners[slot].length,corners.length]);
  for(const c of corners)flesh.corners[slot].push(c+flesh.count);
  flesh.pieces.push(out);flesh.count+=n;flesh.total+=corners.length;
}

function readWishes(doc,names){
  const out={clips:states.map(()=>-1),stride:0,run_stride:0,yaw:0},own=dict(doc.asset?.extras)?doc.asset.extras.parallax:undefined;
  if(!has(own))return out;
  for(const [key,want] of Object.entries(object(own,'asset.extras.parallax record').clips??{})){
    const state=states.indexOf(key);
    if(state<0)fail(`asset.extras.parallax.clips has the unknown state '${key}'.`);
    if(want===null){out.clips[state]=-2;continue;}
    out.clips[state]=names.indexOf(want);
    if(out.clips[state]<0)fail(`There is no clip named '${want}' for the state '${key}'.`);
  }
  for(const key of ['stride','run_stride','yaw']){
    const v=own[key]??0;
    if(!Number.isFinite(v)||(key==='yaw'?Math.abs(v)>360:v<0||v>10000))fail('The stored stride or yaw is out of range.');
    out[key]=v;
  }
  return out;
}

const join=(Type,pieces,key)=>{
  const out=new Type(pieces.reduce((n,p)=>n+p[key].length,0));
  pieces.reduce((at,p)=>{out.set(p[key],at);return at+p[key].length;},0);
  return out;
};
// Names and parents for figures/skeleton.blood. A parent is the nearest joint
// above, and for a second skin on the same node the joint of the first one.
// A stiff part that hangs on a bone and never moves by itself is that bone,
// with its pivot and both names. A bone that no clip moves has a place of its
// own and nothing to draw. Of several parts on a bone only the largest is it.
function skeleton(book,parts,moves,points){
  const pivot=l=>!has(l.mesh)&&(l.matrix?l.matrix.slice(12,15):l.trs.slice(0,3)).reduce((n,v)=>n+v*v,0)>1e-12;
  const seat=j=>{
    let {limb,inverse}=j;
    while(!moves.has(limb)&&(limb===j.limb||!pivot(book.limbs[limb]))){
      const l=book.limbs[limb];
      if(!(l.parent>=0))return j;
      inverse=product(l.matrix??trsMatrix(l.trs),inverse);limb=l.parent;
      if(!inverse.every(Number.isFinite))return j;
    }
    return {limb,inverse};
  };
  const seats=parts.map(seat),loose=parts.map(p=>!moves.has(p.limb));
  const joints=seats.map((s,i)=>loose[i]&&seats.some((o,k)=>loose[k]&&o.limb===s.limb&&(points[k]>points[i]||points[k]===points[i]&&k<i))?parts[i]:s);
  const called=limb=>{const n=book.doc.nodes[limb].name;return typeof n==='string'?n.replace(/[\n\t]/g,' '):'';};
  const at=new Map(),names=[],parents=new Int32Array(joints.length),inverse=new Float32Array(joints.length*16);
  joints.forEach((j,i)=>{if(!at.has(j.limb))at.set(j.limb,i);});
  joints.forEach((j,i)=>{
    names.push(called(j.limb)+(parts[i].limb!==j.limb?'\t'+called(parts[i].limb):''));
    let up=at.get(j.limb)===i?book.limbs[j.limb].parent:j.limb;
    while(up>=0&&!at.has(up))up=book.limbs[up].parent;
    parents[i]=up>=0?at.get(up):-1;
    inverse.set(j.inverse,i*16);
  });
  return {names,parents,inverse};
}

/** Parse a file into plain arrays. Throws an Error that says what to change. */
export function readCharacter(bytes){
  const {doc,bin}=open(bytes);
  if(doc.asset?.version!=='2.0')fail('Expected glTF 2.0.');
  if(doc.extensionsRequired?.length)fail(`The file requires the extension ${doc.extensionsRequired[0]}. Run tools/prepare_glb.py to convert it.`);
  const buffer=pick(doc.buffers,0,'buffer');
  if(doc.buffers.length!==1||has(buffer.uri)||!whole(buffer.byteLength)||buffer.byteLength>bin.byteLength||bin.byteLength-buffer.byteLength>3)fail('All data must be embedded in one GLB buffer.');
  const book={doc,bin,limit:buffer.byteLength};
  readLimbs(book);
  const sources=list(doc.skins,'skin');
  if(sources.length>64)fail('The GLB has more than 64 skins.');
  const skins=sources.map(raw=>{
    const skin=object(raw,'skin'),ids=list(skin.joints,'joint'),inverse=has(skin.inverseBindMatrices)?floats(book,skin.inverseBindMatrices,16,LIMBS):null;
    if(!ids.length||inverse&&inverse.length<ids.length*16)fail('A skin has no joints or too few inverse bind matrices.');
    return ids.map((limb,i)=>{
      if(!whole(limb)||!(book.limbs[limb]?.parent>-2))fail('A skin uses a joint outside the scene.');
      const m=inverse?Array.from(inverse.subarray(i*16,i*16+16)):identity();
      // Exporters round the last row. It is always 0 0 0 1.
      if(Math.abs(m[3])+Math.abs(m[7])+Math.abs(m[11])+Math.abs(m[15]-1)>.001)fail('An inverse bind matrix is not affine.');
      m[3]=m[7]=m[11]=0;m[15]=1;
      return {limb,inverse:m};
    });
  });
  const animations=list(doc.animations,'animation');
  if(animations.length>CLIPS)fail('The GLB has more than 128 clips.');
  const names=animations.map((a,i)=>typeof a?.name==='string'&&a.name?a.name:'Clip '+(i+1)),wishes=readWishes(doc,names);
  const flesh={joints:[],paints:[],corners:[],runs:[],pieces:[],count:0,total:0};
  for(const id of book.order){
    const limb=book.limbs[id];
    if(!has(limb.mesh))continue;
    if(has(limb.skin)&&!skins[limb.skin])fail('A mesh uses a missing skin.');
    for(const part of list(pick(doc.meshes,limb.mesh,'mesh').primitives,'mesh')){
      if(flesh.runs.length>=512)fail('The character has more than 512 mesh parts.');
      readPart(book,object(part,'mesh'),id,has(limb.skin)?skins[limb.skin]:null,flesh);
    }
  }
  if(!flesh.count)fail('The scene has no mesh.');
  for(const [key,Type] of [['bind',Float32Array],['bones',Uint8Array],['weights',Uint16Array],['ink',Uint16Array]])flesh[key]=join(Type,flesh.pieces,key);
  // Only clips that a state uses are read in full.
  const matched=matchClips(names),clips=[],used=states.map((_,state)=>{
    const wish=wishes.clips[state],at=wish>=0?wish:wish===-1?matched[state]:-1;
    if(at>=0)clips[at]??=readClip(book,object(animations[at],'animation'));
    return at;
  });
  const {vertices,radius,frames,motions}=bakeSkin(book,flesh,clips,used,wishes,names);
  const {bind,bones,weights,ink,joints}=flesh,indices=new Uint32Array(flesh.total),parts=[];
  let first=0;
  flesh.paints.forEach((paint,i)=>{
    indices.set(flesh.corners[i],first);
    parts.push({first,count:flesh.corners[i].length,paint});first+=flesh.corners[i].length;
  });
  const moves=new Set([...skins.flat().map(j=>j.limb),...clips.flatMap(c=>c?c.tracks.map(t=>t.limb):[])]),points=joints.map(()=>0);
  for(let v=0;v<weights.length;v+=4)if(weights[v]===65535)points[bones[v]]++;
  const min=[1e9,1e9,1e9],max=[-1e9,-1e9,-1e9];
  for(let i=0;i<vertices.length;i+=8)for(let k=0;k<3;k++){min[k]=Math.min(min[k],vertices[i+k]);max[k]=Math.max(max[k],vertices[i+k]);}
  const bounds={min,max,center:min.map((v,k)=>(v+max[k])/2),width:max[0]-min[0],radius};
  return {file:{doc,bin:new DataView(bin.buffer,bin.byteOffset,book.limit)},vertices,indices,radius,bounds,bind,bones,weights,ink,frames,motions,parts,joints:joints.length,clips:names,skeleton:skeleton(book,joints,moves,points)};
}

const plays=['loop','hold','once','stride'];
/** What an agent wants to know about a file. The same facts as `bin/character inspect`. */
export function inspectCharacter(bytes){
  const c=readCharacter(bytes);
  return {vertices:c.vertices.length/8,triangles:c.indices.length/3,materials:c.parts.length,joints:c.joints,clips:c.clips,
    states:Object.fromEntries(c.motions.map((m,i)=>[states[i],{clip:m.source||null,seconds:m.ticks/120,plays:plays[m.mode],...m.mode===3&&{stride:m.stride}}]))};
}

// One mesh per material, with its own vertices. p and n are the standing pose,
// for hosts that do not pose. skin holds the bind pose the GPU bends.
function split(c,{first,count}){
  const remap=new Map(),i=new Uint32Array(count);
  for(let k=0;k<count;k++){
    const v=c.indices[first+k];
    if(!remap.has(v))remap.set(v,remap.size);
    i[k]=remap.get(v);
  }
  const n=remap.size,g={p:new Float32Array(n*3),n:new Float32Array(n*3),c:new Float32Array(n*3),uv:new Float32Array(n*2),i,
    skin:{p:new Float32Array(n*3),n:new Float32Array(n*3),bones:new Uint8Array(n*4),weights:new Uint16Array(n*4)}};
  for(const [v,at] of remap){
    for(let k=0;k<3;k++){
      g.p[at*3+k]=c.vertices[v*8+k];g.n[at*3+k]=c.vertices[v*8+3+k];g.c[at*3+k]=c.ink[v*4+k]/65535;
      g.skin.p[at*3+k]=c.bind[v*8+k];g.skin.n[at*3+k]=c.bind[v*8+3+k];
    }
    g.uv.set(c.bind.subarray(v*8+6,v*8+8),at*2);
    g.skin.bones.set(c.bones.subarray(v*4,v*4+4),at*4);g.skin.weights.set(c.weights.subarray(v*4,v*4+4),at*4);
  }
  return g;
}

function build(bytes){
  const c=readCharacter(bytes),images=new Map(),budget={pixels:0,encodedBytes:0};
  const children=c.parts.map(part=>{
    const {maps,factors,refs,open}=part.paint;
    // Preserve the flat material for viewers that sample only base colour.
    // Play takes the actual factors with each additional texture.
    const mapped=maps[2]>=0;
    const material={color:[1,1,1],roughness:mapped?.7:factors[4],metallic:mapped?0:factors[5],emission:maps[3]>=0?[0,0,0]:factors.slice(8),doubleSided:open};
    const bind=(i,slot,linear=false)=>bindMap(c.file,{index:refs[i].index},images,budget,slot,linear);
    if(maps[0]>=0)bind(0,material);
    if(maps[1]>=0)material.normalMap=bind(1,{scale:factors[6]},true);
    if(mapped)material.surfaceMap=bind(2,{roughness:factors[4],metallic:factors[5],occlusion:factors[7]},true);
    if(maps[3]>=0)material.emissionMap=bind(3,{factor:factors.slice(8)});
    const mesh=new Mesh(split(c,part),material);
    mesh.castShadow=mesh.receiveShadow=true;
    return mesh;
  });
  return {c,children,images,budget};
}
/** Load a character for drawing. Give rig to a Cast. */
export async function loadCharacter(bytes){
  const {c,children,images}=build(bytes),dispose=await decodeImages(snapshotImages(images));
  return {rig:{joints:c.joints,frames:c.frames,takes:c.motions,skeleton:c.skeleton,bind:c.bind,bones:c.bones,weights:c.weights},children,bounds:c.bounds,clips:c.clips,dispose};
}
/** The same fields as inspectGLB in crew/glb.js. */
export function measureCharacter(bytes){
  const {c,children,images,budget}=build(bytes),indices=c.indices.length;
  return {vertices:c.vertices.length/8,indices,primitives:children.length,...budget,triangles:indices/3,images:images.size,bounds:c.bounds};
}
