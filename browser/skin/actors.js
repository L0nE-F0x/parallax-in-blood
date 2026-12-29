// Bind game actions to clip names. The guest owns position, yaw and scale.
// Unmapped actions continue ordinary locomotion, even with only an idle clip.
import {loadSkin} from './skin.js';

const clamp=x=>Math.max(0,Math.min(1,x));
const actions=['idle','move','dash','hurt','cheer'];
function bindBounds(parts){
  const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];
  for(const {geometry:{p}} of parts){
    for(let i=0;i<p.length;i+=3)for(let j=0;j<3;j++){
      min[j]=Math.min(min[j],p[i+j]);max[j]=Math.max(max[j],p[i+j]);
    }
  }
  const center=min.map((v,i)=>(v+max[i])/2);
  return {min,max,center,width:max[0]-min[0]};
}

export function createActor(bytes,animations){
  if(!animations||typeof animations!=='object'||Array.isArray(animations)||!Object.hasOwn(animations,'idle'))
    throw new Error('Actor requires an idle clip');
  const clips=Object.create(null);
  for(const action of Object.keys(animations)){
    const name=animations[action];
    if(!actions.includes(action)||typeof name!=='string'||!name.trim()||name.length>80)
      throw new Error('Invalid actor binding for '+action);
    clips[action]=name;
  }
  const skin=loadSkin(bytes),{root,parts,stats,prepareTextures}=skin;
  for(const name of Object.values(clips)){
    if(!skin.clips.has(name)){
      skin.dispose();
      throw new Error('Missing actor clip '+name);
    }
  }
  // Sample the bind pose once. Animated extents must never affect placement.
  const bounds=root.bounds=bindBounds(parts);
  const strideTime=skin.clips.get(clips.move);
  let previous,phase=0,prior,start=0,move=0,closed=false;
  function pose(time,speed=0,action=speed>0?'move':'idle'){
    if(closed)throw new Error('Actor is disposed');
    if(!Number.isFinite(time)||time<0||!Number.isFinite(speed)||speed<0||!actions.includes(action))
      throw new RangeError('Invalid actor pose');
    if(!clips[action])action=clips.move&&speed>0?'move':'idle';
    // Paused frames and high-refresh draws can share a simulation sample.
    if(time===previous&&action===prior)return;
    const reset=previous===undefined||time<previous;
    const dt=reset?0:Math.min(time-previous,.25);
    const gain=action==='idle'?0:clamp(speed/2);
    if(reset){
      phase=0;move=gain;
    }else{
      move+=(gain-move)*(1-Math.exp(-dt*21));
      if(action==='move')phase=(phase+Math.min(speed,5)*dt/1.35)%1;
    }
    if(reset||prior!==action)start=time;
    previous=time;prior=action;
    const layers=[{clip:clips.idle,time}];
    if(clips.move)layers.push({clip:clips.move,time:phase*strideTime,mix:move});
    if(action==='dash'||action==='hurt'||action==='cheer'){
      const clip=clips[action],duration=skin.clips.get(clip),t=time-start;
      const loop=action==='cheer';
      const mix=loop||duration===0?clamp(t/.12):
        clamp(t/Math.min(.036,duration/4))*clamp((duration-t)/Math.min(.05,duration/4));
      layers.push({clip,time:t,mix,loop});
    }
    skin.pose(layers);
  }
  return {root,parts,stats,bounds,pose,prepareTextures,dispose(){closed=true;skin.dispose();}};
}

// Browser entry point. Fail before publishing any partially decoded actor.
export async function loadActor(bytes,animations){
  const actor=createActor(bytes,animations);
  try{
    await actor.prepareTextures();
    return actor;
  }catch(error){actor.dispose();throw error;}
}
