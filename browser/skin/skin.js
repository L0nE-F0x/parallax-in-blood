// One character in model metres. Linked parts share an animation clock,
// node transforms, decoded images and one palette per skin binding.
import {Mesh,Node,multiply} from '../engine/scene.js';
import {texture,snapshotImages,decodeImages} from '../crew/glb.js';

function check(ok,msg){if(!ok)throw new Error('Skin: '+msg);}
const uint=n=>Number.isSafeInteger(n)&&n>=0;
const index=(a,i)=>Array.isArray(a)&&uint(i)&&i<a.length;
const entry=(a,i)=>{
  check(index(a,i)&&a[i]&&typeof a[i]==='object'&&!Array.isArray(a[i]),'invalid table reference');
  return a[i];
};
const finite=x=>Number.isFinite(x)&&Math.abs(x)<=1e5;
const vector=(a,n)=>Array.isArray(a)&&a.length===n&&a.every(finite);

function file(bytes){
  check(bytes instanceof ArrayBuffer||bytes instanceof Uint8Array,'expected GLB bytes');
  const data=bytes instanceof ArrayBuffer?new Uint8Array(bytes):bytes;
  const view=new DataView(data.buffer,data.byteOffset,data.byteLength),u=i=>view.getUint32(i,true);
  check(data.length>=28&&data.length<=8*1024*1024&&u(0)===0x46546c67&&u(4)===2&&u(8)===data.length,'GLB header');
  const json=u(12),start=28+json;
  check(json<=1048576&&json%4===0&&start<=data.length&&u(16)===0x4e4f534a,'JSON chunk');
  const size=u(start-8);
  check(start+size===data.length&&size%4===0&&u(start-4)===0x004e4942,'BIN chunk');
  const doc=JSON.parse(new TextDecoder('utf8',{fatal:true}).decode(data.subarray(20,20+json)));
  check(doc?.asset?.version==='2.0'&&!doc.extensionsRequired?.length&&!doc.extensionsUsed?.length,'unsupported GLB');
  const b=entry(doc.buffers,0);
  check(b.uri===undefined&&doc.buffers.length===1&&uint(b.byteLength)&&b.byteLength<=size&&size-b.byteLength<=3,'embedded buffer required');
  // Return dense arrays with normalized channels decoded into linear floats.
  function read(id,type,allowed,maxCount,normalized=false){
    const a=entry(doc.accessors,id),v=entry(doc.bufferViews,a.bufferView);
    const t=a.componentType,integer=t!==5126,width=t===5121?1:t===5123?2:4;
    const channels={SCALAR:1,VEC2:2,VEC3:3,VEC4:4,MAT4:16}[type];
    check(a.type===type&&allowed.includes(t)&&!a.sparse&&!a.extensions&&!v.extensions&&
      (a.normalized??false)===(integer&&normalized),'unsupported accessor');
    const begin=v.byteOffset??0,offset=a.byteOffset??0,stride=v.byteStride??width*channels;
    check(v.buffer===0&&uint(v.byteLength)&&uint(begin)&&begin+v.byteLength<=b.byteLength&&
      uint(a.count)&&a.count>0&&a.count<=maxCount&&uint(offset)&&!(offset%width)&&!(begin%width)&&
      uint(stride)&&stride<=252&&stride>=channels*width&&
      (v.byteStride===undefined||(stride%4===0&&type!=='SCALAR'&&type!=='MAT4'))&&
      offset+(a.count-1)*stride+channels*width<=v.byteLength,'accessor range');
    const values=integer&&!normalized?new Uint32Array(a.count*channels):new Float32Array(a.count*channels);
    const divisor=a.normalized?(t===5121?255:65535):1;
    for(let j=0,k=0;j<a.count;j++){
      let base=start+begin+offset+j*stride;
      for(let c=0;c<channels;c++,base+=width){
        const x=t===5126?view.getFloat32(base,true):t===5125?u(base):width===2?view.getUint16(base,true):view.getUint8(base);
        check(integer||finite(x),'non-finite or oversized attribute');
        values[k++]=x/divisor;
      }
    }
    return values;
  }
  return {doc,read,bin:new DataView(data.buffer,data.byteOffset+start,b.byteLength)};
}

function unit(a,k){
  check(Math.abs(Math.hypot(a[k],a[k+1],a[k+2],a[k+3])-1)<.002,'non-unit quaternion');
}
function positive(a,k){
  check(a[k]>1e-5&&a[k+1]>1e-5&&a[k+2]>1e-5,'scale must be positive');
}
function hierarchy(doc){
  const nodes=doc.nodes,scene=entry(doc.scenes,doc.scene??0);
  check(Array.isArray(nodes)&&nodes.length>1&&nodes.length<=128&&Array.isArray(scene.nodes),'node count');
  const rest=new Float64Array(nodes.length*10),order=[],parent=new Int16Array(nodes.length).fill(-2);
  const meshes=new Set();
  function visit(i,p){
    const n=entry(nodes,i);
    check(parent[i]===-2&&!n.matrix&&!n.extensions&&!n.weights,'invalid tree or non-TRS node');
    parent[i]=p;
    order.push(i);
    const t=n.translation??[0,0,0],r=n.rotation??[0,0,0,1],s=n.scale??[1,1,1];
    check(vector(t,3)&&vector(r,4)&&vector(s,3),'invalid TRS node');
    unit(r,0);positive(s,0);
    rest.set([...t,...r,...s],i*10);
    if(n.mesh!==undefined||n.skin!==undefined){
      check(index(doc.meshes,n.mesh)&&index(doc.skins,n.skin)&&meshes.size<16,'expected skinned meshes');
      meshes.add(i);
    }
    if(n.children!==undefined){
      check(Array.isArray(n.children)&&n.children.length<=nodes.length,'invalid children');
      for(const child of n.children)visit(child,i);
    }
  }
  for(const id of scene.nodes)visit(id,-1);
  check(meshes.size&&order.length===nodes.length,'missing mesh or unreachable node');
  return {rest,order,parent,meshes};
}

function tracks(doc,read,tree){
  const list=doc.animations??[],clips=new Map();
  check(Array.isArray(list)&&list.length<=64,'clip count');
  let total=0;
  for(const animation of list){
    const {name,channels,samplers}=animation,keys=new Set();
    check(typeof name==='string'&&name.length&&name.length<=80&&!clips.has(name)&&Array.isArray(channels)&&
      channels.length&&channels.length<=tree.order.length*3,'invalid clip');
    let duration=0;
    const parts=[];
    for(const channel of channels){
      const s=entry(samplers,channel.sampler),mode=s.interpolation??'LINEAR';
      const {node,path}=channel.target??{},rot=path==='rotation';
      check(index(doc.nodes,node)&&!tree.meshes.has(node)&&['translation','rotation','scale'].includes(path)&&
        ['STEP','LINEAR'].includes(mode),'unsupported animation channel');
      const dst=node*10+(rot?3:path==='translation'?0:7);
      check(!keys.has(dst),'duplicate animation channel');keys.add(dst);
      const time=read(s.input,'SCALAR',[5126],4096);
      total+=time.length;
      check(total<=100000,'animation budget');
      const width=rot?4:3,data=read(s.output,rot?'VEC4':'VEC3',[5126],time.length);
      check(data.length===time.length*width,'mismatched key counts');
      for(let i=0;i<time.length;i++){
        check(time[i]>=0&&(!i||time[i]>time[i-1]),'key order');
        if(rot)unit(data,i*4);
        if(path==='scale')positive(data,i*3);
      }
      duration=Math.max(duration,time[time.length-1]);
      parts.push({time,data,dst,width,step:mode==='STEP'});
    }
    clips.set(name,{duration,parts});
  }
  return clips;
}

// Shortest-arc quaternion interpolation. The destination may alias either
// endpoint. Normalize the linear fallback as well as slightly rounded keys.
function slerp(out,d,a,i,b,j,t){
  let dot=0;
  for(let k=0;k<4;k++)dot+=a[i+k]*b[j+k];
  const sign=dot<0?-1:1;
  dot*=sign;
  let u=1-t,v=t;
  if(dot<.9995){
    const theta=Math.acos(dot),inv=1/Math.sin(theta);
    u=Math.sin(u*theta)*inv;v=Math.sin(v*theta)*inv;
  }
  let len=0;
  for(let k=0;k<4;k++){
    const x=u*a[i+k]+v*sign*b[j+k];
    out[d+k]=x;len+=x*x;
  }
  const scale=1/Math.sqrt(len);
  for(let k=0;k<4;k++)out[d+k]*=scale;
}
function sample(values,clip,seconds,loop){
  const {duration,parts}=clip;
  const t=loop&&duration?seconds%duration:seconds;
  for(const {time,data,dst,width,step} of parts){
    let lo=0,hi=time.length;
    while(lo+1<hi){
      const mid=(lo+hi)>>1;
      if(time[mid]<=t)lo=mid;else hi=mid;
    }
    const exact=step||t<=time[0]||hi===time.length;
    const mix=exact?0:(t-time[lo])/(time[hi]-time[lo]);
    const a=lo*width,b=exact?a:hi*width;
    if(width===4)slerp(values,dst,data,a,data,b,mix);
    else for(let k=0;k<3;k++)values[dst+k]=data[a+k]+(data[b+k]-data[a+k])*mix;
  }
}
function matrix(out,trs,i){
  const x=trs[i+3],y=trs[i+4],z=trs[i+5],w=trs[i+6],a=trs[i+7],b=trs[i+8],c=trs[i+9];
  const k=2/(x*x+y*y+z*z+w*w);
  out[0]=a*(1-k*(y*y+z*z));out[1]=a*k*(x*y+w*z);out[2]=a*k*(x*z-w*y);out[3]=0;
  out[4]=b*k*(x*y-w*z);out[5]=b*(1-k*(x*x+z*z));out[6]=b*k*(y*z+w*x);out[7]=0;
  out[8]=c*k*(x*z+w*y);out[9]=c*k*(y*z-w*x);out[10]=c*(1-k*(x*x+y*y));out[11]=0;
  out[12]=trs[i];out[13]=trs[i+1];out[14]=trs[i+2];out[15]=1;
}

// Per-joint inverse transpose for normals, including animated scales.
function normalMatrix(out,m){
  const [a,b,c,,d,e,f,,g,h,i]=m;
  out[0]=e*i-f*h;out[1]=f*g-d*i;out[2]=d*h-e*g;
  out[3]=h*c-i*b;out[4]=i*a-g*c;out[5]=g*b-h*a;
  out[6]=b*f-c*e;out[7]=c*d-a*f;out[8]=a*e-b*d;
  const det=a*out[0]+b*out[1]+c*out[2];
  check(Number.isFinite(det)&&det>1e-16&&det<1e16&&m.every(finite),'invalid joint matrix');
  for(let k=0;k<9;k++)out[k]/=det;
}

function paletteFor({doc,read},tree,id){
  const skin=entry(doc.skins,id);
  const joints=skin.joints;
  check(!skin.extensions&&Array.isArray(joints)&&joints.length&&joints.length<=96&&new Set(joints).size===joints.length&&
    joints.every(i=>index(doc.nodes,i)&&!tree.meshes.has(i)),'invalid skin');
  if(skin.skeleton!==undefined){
    check(index(doc.nodes,skin.skeleton)&&joints.every(i=>{
      for(;i>=0;i=tree.parent[i])if(i===skin.skeleton)return true;
      return false;
    }),'invalid skeleton root');
  }
  const ibm=read(skin.inverseBindMatrices,'MAT4',[5126],joints.length);
  check(ibm.length===joints.length*16,'inverse bind count');
  return joints.map((node,i)=>{
    const inverse=ibm.subarray(i*16,i*16+16);
    check(inverse[3]===0&&inverse[7]===0&&inverse[11]===0&&inverse[15]===1,'invalid inverse bind');
    return {node,inverse,m:new Float64Array(16),n:new Float64Array(9)};
  });
}

function primitive(file,part,palette,images,budget){
  const {doc,read}=file,attrs=part.attributes;
  check((part.mode??4)===4&&!part.targets&&!part.extensions&&attrs&&Object.keys(attrs).every(n=>
    ['POSITION','NORMAL','JOINTS_0','WEIGHTS_0','COLOR_0','TEXCOORD_0'].includes(n)),'expected skinned triangles');
  // Charge every node reference, including repeated accessors and meshes.
  const positions=read(attrs.POSITION,'VEC3',[5126],65535-budget.vertices);
  const count=positions.length/3,normals=read(attrs.NORMAL,'VEC3',[5126],count);
  const ids=read(attrs.JOINTS_0,'VEC4',[5121,5123],count),weights=read(attrs.WEIGHTS_0,'VEC4',[5121,5123,5126],count,true);
  const indexes=read(part.indices,'SCALAR',[5121,5123,5125],196608-budget.triangles*3);
  budget.vertices+=count;budget.triangles+=indexes.length/3;budget.primitives++;
  check(count>=3&&normals.length===count*3&&ids.length===count*4&&weights.length===count*4&&
    indexes.length%3===0&&indexes.every(i=>i<count),'attribute count or triangle index');
  for(let i=0;i<count;i++){
    let sum=0;
    for(let k=i*4;k<i*4+4;k++){
      check(ids[k]<palette.length&&weights[k]>=0&&weights[k]<=1,'joint index or weight');
      sum+=weights[k];
    }
    check(Math.abs(sum-1)<.01&&Math.hypot(normals[3*i],normals[3*i+1],normals[3*i+2])>1e-6,'skin weights or normal');
    for(let k=i*4;k<i*4+4;k++)weights[k]/=sum;
  }
  let c;
  if(attrs.COLOR_0!==undefined){
    const rgba=entry(doc.accessors,attrs.COLOR_0).type==='VEC4';
    c=read(attrs.COLOR_0,rgba?'VEC4':'VEC3',[5121,5123,5126],count,true);
    check(c.length===count*(rgba?4:3)&&c.every(x=>x>=0&&x<=1),'vertex colours');
    if(rgba)c=c.filter((_,i)=>i%4!==3); // OPAQUE ignores alpha.
  }
  const uv=attrs.TEXCOORD_0===undefined?undefined:read(attrs.TEXCOORD_0,'VEC2',[5121,5123,5126],count,true);
  check(!uv||uv.length===count*2,'texture coordinate count');
  const mat=part.material===undefined?{}:entry(doc.materials,part.material),pbr=mat.pbrMetallicRoughness??{};
  check(!mat.extensions&&!mat.normalTexture&&!mat.occlusionTexture&&!mat.emissiveTexture&&
    typeof pbr==='object'&&!Array.isArray(pbr)&&!pbr.extensions&&!pbr.metallicRoughnessTexture&&
    (mat.alphaMode??'OPAQUE')==='OPAQUE','expected opaque colour material');
  const color=pbr.baseColorFactor??[1,1,1,1],roughness=pbr.roughnessFactor??.8,metallic=pbr.metallicFactor??0,emission=mat.emissiveFactor??[0,0,0];
  check(vector(color,4)&&vector(emission,3)&&[...color,...emission,roughness,metallic].every(x=>Number.isFinite(x)&&x>=0&&x<=1),'invalid material');
  const geometry={p:new Float32Array(positions.length),n:new Float32Array(normals.length),
    c,uv,i:new Uint16Array(indexes),dynamic:true,version:0};
  const root=new Mesh(geometry,{color:color.slice(0,3),roughness,metallic,emission:[...emission],doubleSided:!!mat.doubleSided});
  if(pbr.baseColorTexture!==undefined){
    check(uv,'missing base color UVs');
    const image=texture(file,pbr.baseColorTexture,images,budget);
    check(images.size<=8&&budget.pixels<=8388608&&budget.encodedBytes<=8388608,'character image budget exceeded');
    (image.materials??=[]).push(root.material);
  }
  root.castShadow=root.receiveShadow=true;
  return {root,palette,positions,normals,weights,ids};
}

function skinData(file,tree){
  const palettes=new Map(),bindings=[],images=new Map();
  const budget={vertices:0,triangles:0,primitives:0,pixels:0,encodedBytes:0};
  for(const i of tree.meshes){
    const node=file.doc.nodes[i],mesh=entry(file.doc.meshes,node.mesh);
    check(!mesh.weights&&!mesh.extensions&&Array.isArray(mesh.primitives)&&mesh.primitives.length&&
      mesh.primitives.length+bindings.length<=32,'invalid mesh or primitive budget exceeded');
    if(!palettes.has(node.skin))palettes.set(node.skin,paletteFor(file,tree,node.skin));
    for(let k=0;k<mesh.primitives.length;k++){
      const part=primitive(file,entry(mesh.primitives,k),palettes.get(node.skin),images,budget);
      part.root.name=typeof node.name==='string'?node.name:'Node '+i;
      bindings.push(part);
    }
  }
  const parts=bindings.map(b=>b.root);
  const root=parts.length===1?parts[0]:new Node().add(...parts);
  snapshotImages(images);
  return {root,parts,bindings,images,palettes:[...palettes.values()],stats:{...budget,images:images.size}};
}

function deform({root,palette,positions,normals,weights,ids}){
  const g=root.geometry;
  for(let i=0,w=0;i<positions.length;i+=3,w+=4){
    const x=positions[i],y=positions[i+1],z=positions[i+2],a=normals[i],b=normals[i+1],c=normals[i+2];
    let px=0,py=0,pz=0,nx=0,ny=0,nz=0;
    for(let j=w;j<w+4;j++){
      const v=weights[j];
      if(!v)continue;
      const {m,n}=palette[ids[j]];
      px+=v*(m[0]*x+m[4]*y+m[8]*z+m[12]);
      py+=v*(m[1]*x+m[5]*y+m[9]*z+m[13]);
      pz+=v*(m[2]*x+m[6]*y+m[10]*z+m[14]);
      nx+=v*(n[0]*a+n[3]*b+n[6]*c);
      ny+=v*(n[1]*a+n[4]*b+n[7]*c);
      nz+=v*(n[2]*a+n[5]*b+n[8]*c);
    }
    // Opposing rotations can cancel a blended normal. Keep a unit-length
    // fallback even for that collapsed surface.
    if(nx*nx+ny*ny+nz*nz<1e-24){nx=a;ny=b;nz=c;}
    const length=Math.sqrt(nx*nx+ny*ny+nz*nz);
    g.p[i]=px;g.p[i+1]=py;g.p[i+2]=pz;
    g.n[i]=nx/length;g.n[i+1]=ny/length;g.n[i+2]=nz/length;
  }
  g.version++;
}

// Layers are applied in sequence. Each clip starts at bind TRS, then mixes
// into the previous pose per local joint before evaluating the hierarchy.
export function loadSkin(bytes){
  const parsed=file(bytes),{doc,read}=parsed,tree=hierarchy(doc);
  const clips=tracks(doc,read,tree),skin=skinData(parsed,tree);
  const {rest,order,parent}=tree,poseData=rest.slice(),scratch=rest.slice(),local=new Float64Array(16);
  const global=order.map(()=>new Float64Array(16));
  let closed=false,loading,release;
  // Sync construction is usable by preflight and pose bakers without DOM
  // codecs. A renderer must call this before displaying textured parts.
  function prepareTextures(){
    check(!closed,'disposed skin');
    return loading??=decodeImages(skin.images).then(close=>{
      if(closed){close();throw new Error('Skin: disposed during decode');}
      release=close;
    }).finally(()=>skin.images.clear());
  }
  function pose(layers=[]){
    check(!closed&&Array.isArray(layers)&&layers.length<=8,'invalid pose or disposed skin');
    poseData.set(rest);
    for(const {clip,time=0,mix=1,loop=true} of layers){
      check(clips.has(clip)&&Number.isFinite(time)&&time>=0&&Number.isFinite(mix)&&mix>=0&&mix<=1,'clip or time');
      if(mix===0)continue;
      const target=mix===1?poseData:scratch;
      target.set(rest);
      sample(target,clips.get(clip),time,loop);
      if(mix<1){
        for(let i=0;i<poseData.length;i+=10){
          for(let k=i;k<i+3;k++){
            poseData[k]+=(target[k]-poseData[k])*mix;
            poseData[k+7]+=(target[k+7]-poseData[k+7])*mix;
          }
          slerp(poseData,i+3,poseData,i+3,target,i+3,mix);
        }
      }
    }
    for(const i of order){
      matrix(local,poseData,i*10);
      if(parent[i]<0)global[i].set(local);
      else multiply(global[i],global[parent[i]],local);
    }
    // Validate all palettes before modifying any visible vertices.
    for(const palette of skin.palettes)for(const joint of palette){
      multiply(joint.m,global[joint.node],joint.inverse);
      normalMatrix(joint.n,joint.m);
    }
    for(const binding of skin.bindings)deform(binding);
  }
  pose();
  const {root,parts,bindings,stats}=skin;
  return {root,parts,bindings,stats,prepareTextures,clips:new Map([...clips].map(([name,c])=>[name,c.duration])),pose,
    dispose(){closed=true;root.parent?.remove(root);clips.clear();skin.images.clear();release?.();}};
}
