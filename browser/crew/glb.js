// Static GLB 2.0 for Parallax's WebGL host. Preserve authored metres. Bake
// node matrices into positions and inverse-transpose normals before upload.
import {Mesh,Node} from '../engine/scene.js';

function check(valid,reason) {
  if(!valid)throw new Error('GLB: '+reason);
}
const uint=n=>Number.isSafeInteger(n)&&n>=0;
const real=n=>Number.isFinite(n)&&Math.abs(n)<=1e8;
const valueOr=(value,fallback)=>value===undefined?fallback:value;
const unit=n=>Number.isFinite(n)&&n>=0&&n<=1;
const dict=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);

function at(array,id,field) {
  check(Array.isArray(array)&&uint(id)&&dict(array[id]),'invalid '+field+' reference');
  return array[id];
}
function values(a,n,test=real) {
  check(Array.isArray(a)&&a.length===n&&a.every(test),'invalid vector');
  return a;
}

function container(buffer) {
  const bytes=buffer instanceof Uint8Array?buffer:new Uint8Array(buffer);
  check(bytes.length>=28&&bytes.length<=134217728,'file size');
  const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.length);
  const u32=i=>view.getUint32(i,true);
  check(u32(0)===0x46546c67&&u32(4)===2&&u32(8)===bytes.length,'header');
  const len=u32(12),start=28+len;
  check(len<=1048576&&len%4===0&&start<=bytes.length&&u32(16)===0x4e4f534a,'JSON chunk');
  const binLength=u32(20+len);
  check(binLength%4===0&&binLength+start===bytes.length&&u32(24+len)===0x004e4942,'BIN chunk');
  let doc;
  try {doc=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(20,20+len)));}
  catch {throw new Error('GLB: invalid JSON');}
  check(doc?.asset?.version==='2.0','version');
  const b=at(doc.buffers,0,'buffer');
  check(doc.buffers.length===1&&b.uri===undefined&&uint(b.byteLength)&&
    b.byteLength<=binLength&&binLength-b.byteLength<=3,'expected a single embedded buffer');
  check(!doc.animations&&!doc.skins,'expected static geometry');
  for(const extensions of [doc.extensionsRequired,doc.extensionsUsed]){
    check(extensions===undefined||Array.isArray(extensions)&&extensions.every(
      name=>name==='KHR_materials_emissive_strength'||name==='KHR_materials_unlit'
    ),'unsupported extension');
  }
  return {doc,bin:new DataView(bytes.buffer,bytes.byteOffset+start,b.byteLength)};
}

function span(file,id) {
  const v=at(file.doc.bufferViews,id,'bufferView');
  const begin=v.byteOffset===undefined?0:v.byteOffset,length=v.byteLength,stride=v.byteStride;
  check(v.buffer===0&&!v.extensions&&uint(begin)&&uint(length)&&length>0&&
    begin+length<=file.bin.byteLength,'invalid bufferView range');
  check(stride===undefined||uint(stride)&&stride>=4&&stride<=252&&stride%4===0,'byteStride');
  return {begin,length,stride};
}

function accessor(file,id,shape) {
  const a=at(file.doc.accessors,id,'accessor');
  const {componentType:type,count}=a,scalar=shape==='SCALAR';
  check(!a.sparse&&!a.normalized&&!a.extensions&&a.type===shape,'unsupported accessor');
  check(scalar?[5121,5123,5125].includes(type):type===5126,'componentType');
  const width=type===5121?1:type===5123?2:4,components=scalar?1:shape==='VEC3'?3:2;
  const offset=a.byteOffset===undefined?0:a.byteOffset;
  const {begin,length,stride}=span(file,a.bufferView);
  const packed=components*width,step=stride??packed;
  check(uint(count)&&count>0&&count<=(scalar?3000000:1000000),'accessor count');
  check(!scalar||(stride===undefined&&count%3===0),'expected triangle indices');
  check(uint(offset)&&offset%width===0&&begin%width===0&&step>=packed&&
    offset+step*(count-1)+packed<=length,'accessor range');
  return {count,step,base:begin+offset,width};
}

function local(node) {
  if(node.matrix!==undefined) {
    const m=values(node.matrix,16);
    check(!('rotation'in node||'scale'in node||'translation'in node)&&
      m[3]===0&&m[7]===0&&m[11]===0&&m[15]===1,'expected affine matrix without TRS');
    return m;
  }
  const [tx,ty,tz]=values(node.translation??[0,0,0],3);
  const [sx,sy,sz]=values(node.scale??[1,1,1],3);
  const [x,y,z,w]=values(node.rotation??[0,0,0,1],4);
  const d=x*x+y*y+z*z+w*w,k=2/d;
  check(Math.abs(d-1)<.001,'expected unit quaternion');
  return [
    sx*(1-k*(y*y+z*z)),sx*k*(x*y+w*z),sx*k*(x*z-w*y),0,
    sy*k*(x*y-w*z),sy*(1-k*(x*x+z*z)),sy*k*(y*z+w*x),0,
    sz*k*(x*z+w*y),sz*k*(y*z-w*x),sz*(1-k*(x*x+y*y)),0,
    tx,ty,tz,1
  ];
}
function multiply(a,b) {
  if(!a)return b;
  const world=[];
  for(let col=0;col<16;col+=4)for(let r=0;r<4;r++){
    const v=a[r]*b[col]+a[4+r]*b[col+1]+a[8+r]*b[col+2]+a[12+r]*b[col+3];
    check(Number.isFinite(v)&&Math.abs(v)<=1e12,'world transform out of bounds');
    world.push(v);
  }
  return world;
}

function geometry(file,primitive,m,budget,bounds) {
  check(dict(primitive)&&(primitive.mode===undefined||primitive.mode===4)&&
    !primitive.targets&&!primitive.extensions,'expected static triangle primitive');
  const attr=primitive.attributes;
  check(dict(attr)&&Object.keys(attr).every(name=>
    ['POSITION','NORMAL','TEXCOORD_0','TANGENT'].includes(name)),'unsupported attributes');
  const pos=accessor(file,attr.POSITION,'VEC3');
  const norm=accessor(file,attr.NORMAL,'VEC3');
  const tex=attr.TEXCOORD_0===undefined?null:accessor(file,attr.TEXCOORD_0,'VEC2');
  const tris=accessor(file,primitive.indices,'SCALAR');
  check(pos.count>=3&&norm.count===pos.count&&(!tex||tex.count===pos.count),'invalid vertex count');
  budget.vertices+=pos.count;budget.indices+=tris.count;budget.primitives++;
  check(budget.vertices<=1000000&&budget.indices<=3000000&&budget.primitives<=1024,'geometry budget exceeded');

  // Cofactor matrix is det(M) * inverse-transpose(M). A negative determinant
  // also reverses triangle winding, which must be corrected for face culling.
  const [a,b,c,,d,e,f,,g,h,i]=m;
  const co=[e*i-f*h,f*g-d*i,d*h-e*g,h*c-i*b,i*a-g*c,g*b-h*a,b*f-c*e,c*d-a*f,a*e-b*d];
  const det=a*co[0]+b*co[1]+c*co[2];
  check(det!==0&&Number.isFinite(det),'singular transform');
  const bin=file.bin;
  const indices=pos.count<65536?new Uint16Array(tris.count):new Uint32Array(tris.count);
  for(let j=0,off=tris.base;j<tris.count;j++,off+=tris.width) {
    const index=tris.width===4?bin.getUint32(off,true):tris.width===2?bin.getUint16(off,true):bin.getUint8(off);
    check(index<pos.count,'index outside vertex range');
    indices[j]=index;
    if(det<0&&j%3===2){indices[j]=indices[j-1];indices[j-1]=index;}
  }
  function float(offset) {
    const v=bin.getFloat32(offset,true);
    check(real(v),'out of range float');
    return v;
  }
  const p=new Float32Array(3*pos.count),n=new Float32Array(p.length);
  const uv=tex?new Float32Array(2*pos.count):undefined;
  for(let j=0;j<pos.count;j++) {
    const at=pos.base+j*pos.step,t=norm.base+j*norm.step;
    const x=float(at),y=float(at+4),z=float(at+8);
    for(let k=0;k<3;k++){
      const v=m[k]*x+m[k+4]*y+m[k+8]*z+m[k+12];
      check(Math.abs(v)<=1e12,'position outside world range');
      p[3*j+k]=v;
      bounds.min[k]=Math.min(bounds.min[k],v);bounds.max[k]=Math.max(bounds.max[k],v);
    }
    const u=float(t),v=float(t+4),w=float(t+8);
    const nx=u*co[0]+v*co[3]+w*co[6],ny=u*co[1]+v*co[4]+w*co[7],nz=u*co[2]+v*co[5]+w*co[8];
    const length=Math.hypot(nx,ny,nz);
    check(length>0&&Number.isFinite(length),'invalid normal');
    const scale=Math.sign(det)/length;
    n[3*j]=nx*scale;n[3*j+1]=ny*scale;n[3*j+2]=nz*scale;
    if(tex){
      const s=tex.base+j*tex.step;
      uv[2*j]=float(s);uv[2*j+1]=float(s+4);
    }
  }
  return {p,n,uv,i:indices};
}

// Reject oversized image headers before allocating a decoded image.
function dimensions(data,mime) {
  if(mime==='image/png'){
    check(data.byteLength>=45&&data.getUint32(0)===0x89504e47&&data.getUint32(4)===0x0d0a1a0a&&
      data.getUint32(8)===13&&data.getUint32(12)===0x49484452,'PNG header');
    return [data.getUint32(16),data.getUint32(20)];
  }
  check(mime==='image/jpeg'&&data.byteLength>=16&&data.getUint16(0)===0xffd8,'JPEG header');
  let at=2;
  while(at+4<=data.byteLength) {
    check(data.getUint8(at++)===255,'JPEG marker');
    const tag=data.getUint8(at++);
    if(tag===255){at--;continue;}
    const size=data.getUint16(at);
    check(size>=2&&at+size<=data.byteLength,'JPEG segment length');
    if(tag===0xc0||tag===0xc1||tag===0xc2){
      check(size>=8,'JPEG frame');
      return [data.getUint16(at+5),data.getUint16(at+3)];
    }
    check(tag!==0xda&&tag!==0xd9,'JPEG frame missing');
    at+=size;
  }
  throw new Error('GLB: no supported JPEG frame');
}
// Static meshes and animated rigs share the same embedded-image validation
// and decoding policy. Images referenced by multiple materials decode once.
function textureRef(file,info) {
  check(dict(info)&&!info.extensions&&(info.texCoord===undefined||info.texCoord===0),'expected UV set zero');
  const tex=at(file.doc.textures,info.index,'texture');
  check(!tex.extensions,'unsupported texture extension');
  if(tex.sampler!==undefined)at(file.doc.samplers,tex.sampler,'sampler');
  return tex;
}
export function texture(file,info,images,budget,linear=false) {
  const tex=textureRef(file,info),source=at(file.doc.images,tex.source,'image');
  // Decode a shared image once. An image serving as both colour and
  // data needs two GPU uploads, so charge the pixel budget for both.
  const format=linear?2:1;
  if(images.has(tex.source)){
    const item=images.get(tex.source);
    if(!(item.formats&format)){
      budget.pixels+=item.width*item.height;
      check(budget.pixels<=16777216,'image budget exceeded');
      item.formats|=format;
    }
    return item;
  }
  const {begin,length,stride}=span(file,source.bufferView);
  check(!stride&&!source.extensions&&source.uri===undefined&&length<=33554432,'expected an embedded PNG or JPEG');
  const data=new DataView(file.bin.buffer,file.bin.byteOffset+begin,length);
  const [width,height]=dimensions(data,source.mimeType);
  budget.pixels+=width*height;
  budget.encodedBytes+=length;
  check(budget.encodedBytes<=134217728&&width>0&&height>0&&width<=4096&&height<=4096&&budget.pixels<=16777216&&images.size<32,
    'image budget exceeded');
  // Only a PNG with a palette, or with alpha, can have holes. Its byte 25 says so.
  const holes=source.mimeType==='image/png'&&data.getUint8(25)>2;
  const item={data,width,height,mime:source.mimeType,formats:format,holes};
  images.set(tex.source,item);
  return item;
}

// Each slot holds its own factors. decodeImages publishes slot.map
// only after every referenced image has passed the codec checks.
export function bindMap(file,info,images,budget,slot,linear=false){
  const image=texture(file,info,images,budget,linear);
  (image.materials??=[]).push(slot);
  return slot;
}

function material(file,id,geo,images,budget,glow,surfaceMaps) {
  const m=id===undefined?{}:at(file.doc.materials,id,'material');
  const p=m.pbrMetallicRoughness??{},ext=m.extensions??{};
  check(dict(p)&&dict(ext)&&Object.keys(ext).every(k=>k==='KHR_materials_emissive_strength'||k==='KHR_materials_unlit'),
    'unsupported material extension');
  check(!m.alphaMode||m.alphaMode==='OPAQUE','expected an opaque material');
  // Retain flat values for older hosts. An emissive image fallback
  // must not light the whole model. Play reads factors with each map.
  const maps=[m.normalTexture,m.occlusionTexture,m.emissiveTexture,p.metallicRoughnessTexture];
  for(const map of maps)if(map!==undefined)at(file.doc.textures,dict(map)?map.index:-1,'texture');
  const glowing=!maps[2],finished=!maps[3];
  const color=values(p.baseColorFactor??[1,1,1,1],4,unit).slice(0,3);
  const roughness=finished?p.roughnessFactor??1:.7,metallic=finished?p.metallicFactor??0:0;
  const strength=ext.KHR_materials_emissive_strength?.emissiveStrength??1;
  check(unit(roughness)&&unit(metallic)&&real(strength)&&strength>=0,'invalid material factor');
  const factor=values(m.emissiveFactor??[0,0,0],3,unit).map(v=>v*strength);
  const emission=glowing?factor:[0,0,0];
  const mat={color,roughness,metallic,emission,doubleSided:m.doubleSided===true,unlit:!!ext.KHR_materials_unlit};
  if(p.baseColorTexture!==undefined) {
    check(geo.uv,'missing base color UVs');
    bindMap(file,p.baseColorTexture,images,budget,mat);
    mat.textureGlow=glow;
  }
  if(!surfaceMaps)return mat;
  // Match assets/glb.blood. The two texture indices can differ when
  // they reference the same packed image. No separate AO sampler.
  const {normalTexture:normal,occlusionTexture:ao,emissiveTexture:glowMap}=m;
  const surface=p.metallicRoughnessTexture;
  if(normal){
    const scale=valueOr(normal.scale,1);
    check(real(scale),'normal scale must be a number between -1e8 and 1e8');
    mat.normalMap=bindMap(file,normal,images,budget,{scale},true);
  }
  if(ao)check(surface&&textureRef(file,ao).source===textureRef(file,surface).source,
    'pack occlusion into the red channel of the metallic roughness image and reference that same image');
  if(surface){
    const roughness=valueOr(p.roughnessFactor,1),metallic=valueOr(p.metallicFactor,1);
    const occlusion=ao?valueOr(ao.strength,1):0;
    check(unit(roughness)&&unit(metallic)&&unit(occlusion),'packed roughness, metal and occlusion factors must be numbers in 0 to 1');
    mat.surfaceMap=bindMap(file,surface,images,budget,{roughness,metallic,occlusion},true);
  }
  if(glowMap)mat.emissionMap=bindMap(file,glowMap,images,budget,{factor});
  return mat;
}

// Resolve the selected scene and validate resources before any asynchronous
// decoding. Repeated nodes are invalid, repeated mesh references are allowed.
function parse(bytes,textureGlow,surfaceMaps) {
  check(bytes instanceof Uint8Array||bytes instanceof ArrayBuffer,'expected ArrayBuffer or Uint8Array');
  check(real(textureGlow)&&textureGlow>=0,'invalid texture glow');
  const file=container(bytes),doc=file.doc;
  const scene=at(doc.scenes,doc.scene??0,'scene');
  const used=new Set(),images=new Map(),root=new Node();
  const bounds={min:[Infinity,Infinity,Infinity],max:[-Infinity,-Infinity,-Infinity]};
  const budget={vertices:0,indices:0,primitives:0,pixels:0,encodedBytes:0};
  function walk(ids,world,depth){
    check(depth<=64&&Array.isArray(ids)&&ids.length<=4096,'node hierarchy');
    for(const id of ids){
      const node=at(doc.nodes,id,'node');
      check(!used.has(id)&&used.size<4096,'node cycle, duplicate or excessive count');
      used.add(id);
      check(node.skin===undefined&&!node.extensions,'unsupported skin or node extension');
      // Says where the model is solid. Nobody draws it, see WORLD.md.
      if(/^collision/i.test(node.name??''))continue;
      const transform=multiply(world,local(node));
      if(node.mesh!==undefined) {
        const mesh=at(doc.meshes,node.mesh,'mesh');
        check(Array.isArray(mesh.primitives)&&mesh.primitives.length>0,'mesh primitives');
        for(const primitive of mesh.primitives) {
          const geo=geometry(file,primitive,transform,budget,bounds);
          const mat=material(file,primitive.material,geo,images,budget,textureGlow,surfaceMaps);
          const part=new Mesh(geo,mat);
          part.name=typeof node.name==='string'?node.name:'Node '+id;
          part.castShadow=part.receiveShadow=true;
          root.add(part);
        }
      }
      if(node.children!==undefined)walk(node.children,transform,depth+1);
    }
  }
  walk(scene.nodes,null,0);
  check(root.children.length,'empty scene');
  bounds.center=bounds.min.map((v,i)=>(v+bounds.max[i])*.5);
  bounds.width=bounds.max[0]-bounds.min[0];
  root.bounds=bounds;
  return {root,images,budget};
}

// Headless preflight shares the browser path until the image-codec boundary.
// It checks dimensions and byte budgets, not compressed pixel integrity.
export function inspectGLB(bytes,{surfaceMaps=false}={}) {
  const {root,images,budget}=parse(bytes,0,surfaceMaps);
  return {...budget,triangles:budget.indices/3,images:images.size,bounds:root.bounds};
}

// Keep caller-owned data out of a deferred decode, including later images.
export function snapshotImages(images){
  for(const image of images.values()){
    image.blob=new Blob([image.data],{type:image.mime});
    delete image.data;
  }
  return images;
}

export async function decodeImages(images) {
  const owned=[];
  const dispose=()=>{for(const map of owned)map.close();owned.length=0;};
  try{
    // The browser decodes on several threads. Wait for all of them, also after
    // a failure, so that every picture is owned and can be closed.
    const list=[...images.values()];
    const maps=await Promise.allSettled(list.map(async image=>createImageBitmap(image.blob,
      {premultiplyAlpha:'none',colorSpaceConversion:'none',imageOrientation:'none'})));
    for(const {value} of maps)if(value)owned.push(value);
    for(const [i,{reason,value}] of maps.entries()){
      if(!value)throw reason;
      check(value.width===list[i].width&&value.height===list[i].height,'image dimensions changed on decode');
    }
    // Do not publish a half-decoded set on codec failure.
    let i=0;
    for(const image of images.values()){
      for(const mat of image.materials){mat.map=owned[i];if(image.holes)mat.holes=true;}
      i++;
    }
  } catch(error) {
    dispose();
    throw new Error('GLB: image decode failed ('+error.message+')');
  }
  // Another picture for the same image, once it is here. Gives back the one before.
  dispose.swap=(source,map)=>{
    const {materials}=images.get(source),old=materials[0].map;
    for(const mat of materials)mat.map=map;
    owned[owned.indexOf(old)]=map;
    return old;
  };
  return dispose;
}

export async function loadGLB(bytes,{textureGlow=0,surfaceMaps=false}={}) {
  const {root,images}=parse(bytes,textureGlow,surfaceMaps);
  root.dispose=await decodeImages(snapshotImages(images));
  return root;
}
