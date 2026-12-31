// Render the Parallax grid layout in engine metres. Preserve the native
// Y-up floor, model normalization, yaw and per-slot override conventions.
import {Node,Instances,rgb} from '../engine/scene.js';
import {loadModel} from '../skin/model.js';
import {unpack} from '../play/packed.js';

export const gridY=1;
const check=(ok,msg)=>{if(!ok)throw new Error(msg);};
const between=(n,lo,hi)=>Number.isInteger(n)&&n>=lo&&n<=hi;
const union=(a,b)=>a.map((value,i)=>Math.min(value,b[i]));
const mid=(a,b)=>a.map((v,k)=>(v+b[k])/2);
function extent(min,max){
  const center=mid(min,max);
  const radius=Math.hypot(...max.map((v,k)=>v-center[k]));
  return {min,max,center,radius};
}

export function placement(item,source,floor=gridY){
  const {x,z,height,yaw,tint}=item;
  check(between(x,-1850,1850)&&between(z,-1850,1850)&&between(height,1,100)&&between(yaw,0,359),
    'Invalid transform at object '+item.id);
  const {min,max,center}=source.bounds;
  const size=max[1]-min[1],angle=yaw*Math.PI/180;
  check(size>0,'Model must have nonzero height');
  const scale=height/size,c=Math.cos(angle),s=Math.sin(angle);
  const a=source.bounds.width*.5*scale,b=(max[2]-min[2])*.5*scale;
  check(Math.hypot(a,b)<=height*10000&&Number.isFinite(scale),'Model proportions exceed grid limits');
  const dx=Math.abs(c)*a+Math.abs(s)*b,dz=Math.abs(s)*a+Math.abs(c)*b;
  // Asset vertices stay immutable and can be shared by every instance.
  const node=new Node();
  node.position.set(x-scale*(c*center[0]+s*center[2]),floor-scale*min[1],z-scale*(c*center[2]-s*center[0]));
  node.rotation.y=angle;node.scale.setScalar(scale);
  check(tint==null||typeof tint==='string'&&/^#[0-9a-f]{6}$/i.test(tint),'Expected a six-digit color');
  const color=tint?rgb(parseInt(tint.slice(1),16)):[1,1,1];
  const bounds=extent([x-dx,floor,z-dz],[x+dx,floor+height,z+dz]);
  return {...item,bounds,node,color};
}

// Each slot owns one decoded model and its image handles. All placements
// for that slot share the same material overrides and immutable meshes.
export async function loadSlot(slot,load=fetch){
  const {uri,roughness=-1,metallic=-1}=slot;
  check(between(roughness,-1,10)&&between(metallic,-1,10),'Invalid material override');
  check(typeof uri==='string'&&uri.length<=178957020&&
    (/^data:model\/gltf-binary;base64,/i.test(uri)||/^assets\/[0-9a-f]{64}\.(glb|bin)$/.test(uri)),
    'Expected an embedded GLB or packaged asset in slot '+slot.slot);
  const response=await load(uri);
  check(response.ok,'Could not read the model in slot '+slot.slot);
  const source=await loadModel(await unpack(new Uint8Array(await response.arrayBuffer())));
  for(const {material} of source.children){
    if(roughness>=0)material.roughness=roughness/10;
    if(metallic>=0)material.metallic=metallic/10;
    // Overrides replace the sampled value, including explicit zero.
    if(material.surfaceMap&&(roughness>=0||metallic>=0))
      material.surfaceMap.override=[roughness<0?-1:material.roughness,metallic<0?-1:material.metallic];
  }
  return source;
}

export function lighting(settings={},bounds){
  const {exposure=0,sun=6,cover=0}=settings;
  check(between(exposure,-20,20)&&between(sun,0,10)&&between(cover,0,10),'Invalid light settings');
  const t=sun/10,cloud=cover/10,energy=2**(.1*exposure);
  const direct=energy*(1-.68*cloud),ambient=energy*(1+.18*cloud);
  return {
    direction:[.247,.025+.30*t+1.4*t*t*t,-1],
    sky:[2.08*ambient,2.23*ambient,2.65*ambient],
    ground:[.89*ambient,.83*ambient,.92*ambient],
    sun:[3.11*direct,(1.34+1.38*t)*direct,(.68+1.95*t)*direct],
    fog:rgb(0x0d1018),target:bounds.center,size:1.2*Math.max(2,bounds.radius)
  };
}

export async function buildGrid(project){
  check(project?.world==='grid','The Parallax scene viewer requires a grid project');
  const {instances,assets}=project;
  check(Array.isArray(instances)&&instances.length<=128&&Array.isArray(assets)&&assets.length<=24,
    'Expected at most 128 instances and 24 assets');
  const used=new Set(),ids=new Set(),slots=new Map(),scene=new Node(),loaded=[];
  const dispose=()=>{for(const source of loaded)source.dispose();loaded.length=0;};
  for(const item of instances){
    check(item&&Number.isSafeInteger(item.id)&&item.id>0&&!ids.has(item.id),'Invalid or repeated object ID');
    check(between(item.slot,0,23),'Invalid asset slot');ids.add(item.id);used.add(item.slot);
  }
  let min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity],triangles=0;
  const items=[];
  try{
    for(const slot of assets){
      check(slot&&between(slot.slot,0,23)&&!slots.has(slot.slot),'Invalid or repeated asset slot');
      slots.set(slot.slot,slot);
      if(!used.has(slot.slot))continue;
      const source=await loadSlot(slot);
      loaded.push(source);
      const group=instances.filter(item=>item.slot===slot.slot).map(item=>placement(item,source));
      for(const item of group){
        min=union(min,item.bounds.min);
        max=max.map((v,k)=>Math.max(v,item.bounds.max[k]));
        items.push(item);
      }
      for(const mesh of source.children){
        const batch=new Instances(mesh.geometry,mesh.material,group.length);
        batch.castShadow=batch.receiveShadow=true;
        group.forEach((item,i)=>batch.set(i,item.node,item.color));
        triangles+=mesh.geometry.i.length*group.length/3;
        scene.add(batch);
      }
    }
    check(items.length===instances.length,'The scene references a missing asset');
    if(!items.length){min=[-4,gridY,-4];max=[4,gridY,4];}
    items.sort((a,b)=>a.id-b.id);
    const bounds=extent(min,max);
    scene.clear=[13/255,16/255,24/255];
    scene.light=lighting(project.light,bounds);
    return {scene,items,bounds,triangles,dispose};
  } catch(error){
    dispose();
    throw error;
  }
}
