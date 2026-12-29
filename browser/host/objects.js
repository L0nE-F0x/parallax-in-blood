// Generic guest presentation. The guest controls object identity, transformation,
// visibility and lifetime. No JavaScript game logic is loaded from the project.
import {Node,Instances,rgb} from '../engine/scene.js';
import {loadSlot,placement} from '../gallery/grid.js';
import {loadActor} from '../skin/actors.js';
import {court} from './court.js';

export async function objects(project,load){
  const scene=new Node(),library=new Map(),styles=new Map(project.instances.map(o=>[o.id,o]));
  const field=court(scene,project.stage!=='scene'),temp=new Node(),camera=project.camera??{};
  let fixedTriangles=0,focusX,focusZ;
  let actor,last,finish=0,hurt=0,previousTick=0;
  function dispose(){
    actor?.dispose();
    for(const item of library.values())item.source.dispose();
    library.clear();
  }
  try{
    if(project.character){
      const response=await (load??fetch)(project.hero);
      if(!response.ok)throw new Error('Missing character model');
      actor=await loadActor(new Uint8Array(await response.arrayBuffer()),project.character.clips);
      const row=styles.get(project.character.id);
      if(row?.tint){
        const dye=rgb(parseInt(row.tint.slice(1),16));
        for(const {material} of actor.parts)material.color=material.color.map((v,i)=>v*dye[i]);
      }
      scene.add(actor.root);
    }
    for(const slot of project.assets){
      if(!slot.uri)continue;
      const source=await loadSlot(slot,load);
      // Static placements stay outside Wasm, with the exact grid yaw, height and tint.
      if(!slot.kind){
        try{
          const poses=project.scenery.filter(o=>o.slot===slot.slot).map(o=>placement(o,source,0));
          if(!poses.length){source.dispose();continue;}
          for(const part of source.children){
            fixedTriangles+=part.geometry.i.length/3*poses.length;
            part.material.textureGlow=slot.textureGlow;
            const node=new Instances(part.geometry,part.material,poses.length);
            node.castShadow=node.receiveShadow=true;
            poses.forEach((pose,i)=>node.set(i,pose.node,pose.color));
            scene.add(node);
          }
          library.set(-1-slot.slot,{source,batches:[]});
        }catch(error){source.dispose();throw error;}
        continue;
      }
      const value={source,batches:[],triangles:0,heat:slot.textureGlow};
      library.set(slot.kind,value);
      for(const part of source.children){
        part.material.textureGlow=slot.textureGlow;
        value.triangles+=part.geometry.i.length/3;
        const node=new Instances(part.geometry,part.material,128);
        node.castShadow=node.receiveShadow=true;
        scene.add(node);value.batches.push(node);
      }
    }
  }catch(e){dispose();throw e;}

  function draw(mode,clock,dt,aspect,events,game){
    const preview=mode==='menu',won=mode==='won';
    if(won)finish+=dt;
    else finish=0;
    if(preview||game.time<last?.time){last=undefined;hurt=0;}
    if(events.some(e=>e.type==='hit'))hurt=game.time+.33;
    if(actor)actor.root.visible=false;
    for(const {batches} of library.values())for(const node of batches)node.count=0;
    field.begin(game.time+finish,events);
    let drawn=fixedTriangles;
    for(const obj of game.objects){
      if(obj.flags&1)continue;
      const row=styles.get(obj.id);
      const value=library.get(obj.kindId);
      if(!value)throw new Error('Guest kind '+obj.kindId+' has no corresponding model slot');
      const rig=actor&&obj.id===project.character.id;
      drawn+=rig?actor.stats.triangles:value.triangles;
      if(drawn>5000000)throw new Error('Instance triangle budget exceeded');
      const {center,min,max}=(rig?actor:value.source).bounds;
      const scale=(row?.height??1)*obj.scale/(max[1]-min[1]);
      const a=obj.yaw,c=Math.cos(a),s=Math.sin(a);
      temp.position.set(obj.x-scale*(c*center[0]+s*center[2]),obj.y-scale*min[1],obj.z-scale*(c*center[2]-s*center[0]));
      temp.rotation.y=a;temp.scale.setScalar(scale);
      if(rig){
        const root=actor.root;
        root.visible=true;root.position.copy(temp.position);root.rotation.y=a;root.scale.setScalar(scale);
        if(mode!=='paused'&&(preview||won||game.time!==last?.time)){
          const speed=last&&game.time>last.time?Math.hypot(obj.x-last.x,obj.z-last.z)/(game.time-last.time):0;
          const action=won?'cheer':game.dash?'dash':hurt>game.time?'hurt':speed>.12?'move':'idle';
          actor.pose(preview?clock:game.time+finish,speed,action);
          last={x:obj.x,z:obj.z,time:game.time};
        }
      }else{
        for(const node of value.batches)node.set(node.count++,temp,row?.tint?rgb(parseInt(row.tint.slice(1),16)):undefined);
      }
      if(value.heat>0)field.pool(obj,value.heat);
    }
    field.finish();
    const size=Math.max(1,1.34/aspect);
    const subject=camera.follow?game.objects.find(o=>o.id===camera.follow):null;
    const x=(camera.x??0)+(subject?.x??0),z=(camera.z??0)+(subject?.z??0);
    const k=1-Math.exp(-dt*10);
    if(preview||!game.tick||focusX==null||game.tick<previousTick){focusX=x;focusZ=z;}
    else if(mode!=='paused'&&(!camera.follow||subject)){focusX+=(x-focusX)*k;focusZ+=(z-focusZ)*k;}
    previousTick=game.tick;
    const h=(camera.height??22)*size,d=(camera.distance??10)*size;
    const distance=Math.hypot(h,d);
    scene.light.near=Math.max(28,distance+4);
    scene.light.far=scene.light.near+46;
    scene.light.target=[focusX,0,focusZ];
    if(preview&&aspect>=.9){
      const focus=project.instances.find(o=>o.id===project.character?.id)??project.instances[0];
      if(focus){
        const x=focus.x-.91*aspect,z=focus.z;
        return {eye:[x+1.31+Math.sin(clock*.55)*.23,3.36,z+4.83],target:[x,.76,z],fov:39,near:.1,far:210};
      }
    }
    return {eye:[focusX,h,focusZ+Math.max(.01,d)],target:[focusX,0,focusZ],
      fov:46,near:.1,far:Math.max(220,distance+110)};
  }
  return {scene,draw,dispose};
}
