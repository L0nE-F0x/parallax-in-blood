// A prop follows the authored guide ID of a Blood row. The same ID may
// appear several times in the active window, in either travel orientation.
import {Node,Instances} from '../engine/scene.js';
import {placement,loadSlot} from '../gallery/grid.js';

const rowLimit=8;
const check=(ok,msg)=>{if(!ok)throw new Error(msg);};
const validSlot=n=>Number.isInteger(n)&&n>=0&&n<8;
const validID=n=>Number.isSafeInteger(n)&&n>0&&n<=2147483646;

// Shared by offline preflight and runtime. Use rotated, height-normalized
// extents so even off-centre models stay outside the playable track.
export function validateProp(item,stats){
  const placed=placement(item,stats,0);
  const {min,max}=placed.bounds;
  const clear=item.x<0?-max[0]:min[0];
  check(Math.abs(item.x)<=12&&item.height<=10&&clear>=4.9&&(max[2]-min[2])<=12+1e-8,
    'Prop '+item.id+' must clear the track by 4.9 m from centre, with |X| ≤ 12, height ≤ 10 and depth ≤ 12 m');
  return placed;
}

export async function createProps(scene,project){
  const {instances,assets=[]}=project;
  check(Array.isArray(instances)&&instances.length<=128&&Array.isArray(assets)&&assets.length<=8,
    'Invalid trackside project size');
  const slots=new Map(),ids=new Set(),anchors=new Map(),sources=[];
  const root=new Node();
  root.name='Trackside';root.visible=false;
  let count=0,closed=false;
  function dispose(){
    if(closed)return;
    closed=true;count=0;
    scene.remove(root);
    for(const source of sources)source.dispose();
    sources.length=0;anchors.clear();
    while(root.children.length)root.remove(root.children.at(-1));
  }
  for(const asset of assets){
    check(asset&&validSlot(asset.slot)&&!slots.has(asset.slot),'Invalid or repeated prop slot');
    slots.set(asset.slot,{asset,items:[]});
  }
  for(const item of instances){
    if(item.anchor===undefined)continue;
    check(validID(item.id)&&!ids.has(item.id)&&validID(item.anchor),'Invalid prop ID or anchor');
    check(slots.has(item.slot),'Missing asset for prop '+item.id);
    ids.add(item.id);
    slots.get(item.slot).items.push(item);
  }
  try{
    for(const {asset,items} of slots.values()){
      if(!items.length)continue;
      const source=await loadSlot(asset);
      sources.push(source);
      const draws=source.children.map(mesh=>{
        const batch=new Instances(mesh.geometry,mesh.material,items.length*rowLimit);
        batch.castShadow=batch.receiveShadow=true;
        batch.count=0;
        root.add(batch);
        return batch;
      });
      for(const item of items){
        const {node,color}=validateProp(item,source);
        // Reflect X and yaw about the road, keeping the mesh right handed.
        // Authored Z selects the guide. Its runtime distance replaces Z.
        const reverse=placement({...item,x:-item.x,yaw:(360-item.yaw)%360},source,0).node;
        const normalZ=node.position.z-item.z,reverseZ=reverse.position.z-item.z;
        if(!anchors.has(item.anchor))anchors.set(item.anchor,[]);
        anchors.get(item.anchor).push({draws,node,reverse,normalZ,reverseZ,color});
      }
    }
    if(anchors.size)scene.add(root);
  }catch(error){
    dispose();
    throw error;
  }
  function update(run,menu){
    if(closed||!anchors.size)return;
    count=0;root.visible=false;
    for(const draw of root.children)draw.count=0;
    if(menu||!run)return;
    check(Array.isArray(run.rows)&&run.rows.length<=rowLimit&&Number.isFinite(run.distance),
      'Invalid active row window');
    for(const row of run.rows){
      const props=anchors.get(row.sourceId);
      if(!props)continue;
      const z=run.distance-row.distance,mirror=row.direction===-1;
      check(Number.isFinite(z)&&(mirror||row.direction===1),'Invalid prop row transform');
      for(const prop of props){
        const node=mirror?prop.reverse:prop.node;
        node.position.z=z+(mirror?prop.reverseZ:prop.normalZ);
        for(const draw of prop.draws)draw.set(draw.count++,node,prop.color);
        count++;
      }
    }
    root.visible=count>0;
  }
  return {update,dispose,get count(){return count;}};
}
