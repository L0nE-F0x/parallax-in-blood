// Small games that cover the cameras, ground styles, lights and roles.
// `game(name)` returns the project object and payload the exporter would write.
import {readFileSync} from 'node:fs';
import {inspectGLB} from '../../crew/glb.js';
import {readCharacter} from '../../skin/character.js';
import {MAGIC,ROLES,SETTINGS} from '../host.js';
import {shapes} from './shapes.mjs';

const MOTION=['still','patrol','orbit','chase','flee','wander','spin','bob','fall','scroll','track','follow'];
const defaults={speed:55,accel:60,dash_speed:180,dash_ticks:22,dash_cooldown:150,gravity:250,shot_speed:160,shot_range:120,
  shot_cooldown:30,shot_damage:1,health:3,invulnerable:150,lives:1,bound_x:200,bound_z:200,camera_height:180,camera_distance:120,
  camera_fov:46,camera_lag:10,ground:0x2b3a4a,accent:0x35e0d0,sky_top:0x1a2a55,sky_horizon:0x8fb4d8,fog:20,tempo:100};
const FLAG={solid:1,inactive:2,respawns:4,optional:8,template:16,once:32};

// Characters with a skeleton that ship with the browser player.
const rigs={fox:'fox.glb',keeper:'keeper.glb'};
function model(name){
  if(!rigs[name]){const file=shapes[name]();return {file,bounds:inspectGLB(new Uint8Array(file)).bounds};}
  const file=readFileSync(new URL('../../skin/'+rigs[name],import.meta.url)),{bounds:{min,max}}=readCharacter(new Uint8Array(file));
  return {file,bounds:{min,max}};
}
function rng(seed){return ()=>{seed=seed+0x6d2b79f5|0;let t=Math.imul(seed^seed>>>15,1|seed);t=t+Math.imul(t^t>>>7,61|t)^t;return ((t^t>>>14)>>>0)/4294967296;};}
function builder(){
  const rows=[];
  const put=(role,model,x,z,height=1,yaw=0,more={})=>{rows.push({id:rows.length+1,role,model,x,z,height,yaw,...more});return rows.length;};
  return {rows,put};
}
const games={
  meadow(){
    const {rows,put}=builder(),r=rng(5);
    put('player','hero',0,12,2);
    const door=put('door','door',0,-6,3);
    for(const x of [-7,-5,-3,3,5,7])put('wall','wall',x,-6,1);
    put('key','key',-9,2,1,0,{link:door});
    for(const [x,z] of [[-4,8],[4,8],[8,3],[-6,-1],[6,-2],[-3,-11],[3,-11],[0,2]])put('pickup','gem',x,z,1,0,{value:10});
    put('enemy','slime',-5,5,1,0,{motion:'patrol',range:80,angle:90,speed:22,value:25,health:1,flags:8});
    put('enemy','slime',4,-1,1,0,{motion:'chase',range:55,speed:26,value:25,health:1,flags:8});
    put('enemy','beetle',-4,-13,1,0,{motion:'patrol',range:80,angle:90,speed:40,value:50,health:2,flags:8});
    put('hazard','spikes',3,5,1,0,{value:1});put('hazard','spikes',4,5,1,0,{value:1});
    put('checkpoint','flag',2,-3,2);
    put('power','heart',9,9,1,0,{value:1});
    put('goal','portal',0,-16,3);
    put('crate','crate',-8,7,1);put('crate','crate',-7,8,1,20);
    for(let i=0;i<46;i++){const a=r()*6.283,d=18+r()*9;put('scenery',['tree','oak','rock'][i%5%3],Math.round(Math.cos(a)*d*1.05),Math.round(Math.sin(a)*d),1+Math.floor(r()*3)+(i%5%3===2?0:2),Math.floor(r()*360));}
    for(const [m,x,z,h] of [['rock',-9,-2,1],['oak',9,-9,4],['tree',-9,-10,4],['rock',7,7,1],['tree',-10,12,3],['oak',10,13,4]])put('scenery',m,x,z,h,40);
    return {rows,title:'Gem Hollow',texts:['Gem Hollow','Find every gem, then reach the portal','Dash through slimes to pop them','The hollow glows again','The slimes got you',
      'Collect the eight gems. The key opens the purple gate. Dash through a slime to pop it, but watch the spikes.','The gate is open','The portal is open'],
      settings:{win:3,attack:1,camera:1,camera_height:130,camera_distance:105,ground:0x5f9f4a,ground_style:2,accent:0x3ff0c8,sky_top:0x3f8fe0,sky_horizon:0xd8f0ff,music:2,bound_x:120,bound_z:180}};
  },
  // The meadow from behind the player, who turns the camera.
  behind(){
    const g=games.meadow();
    Object.assign(g.settings,{camera:3,camera_height:22,camera_distance:52,camera_fov:60});
    g.title=g.texts[0]='Gem Trail';
    // The look starts the way the player is turned.
    g.rows.find(o=>o.role==='player').yaw=180;
    return g;
  },
  // The night arena through the eyes of the player, with something in the hand.
  eyes(){
    const g=games.night(),n=g.rows.length+1;
    g.rows.push({id:n,role:'scenery',model:'lamp',x:0,z:0,height:1,yaw:0,flags:16,scale:45});
    g.rows.find(o=>o.role==='player').yaw=180;
    Object.assign(g.settings,{camera:4,camera_fov:70,held:n,time_limit:0});
    return g;
  },
  night(){
    const {rows,put}=builder();
    put('player','hero',0,4,2);
    const shot=put('shot','bolt',0,0,1,0,{flags:16,scale:45});
    for(const [x,z,m] of [[-8,-6,'ghost'],[0,-8,'ghost'],[8,-6,'ghost'],[-9,3,'beetle'],[9,3,'beetle'],[-4,-9,'ghost'],[4,-9,'ghost']])
      put('enemy',m,x,z,m==='ghost'?2:1,0,{motion:'chase',range:200,speed:m==='ghost'?13:18,value:50,health:2});
    put('turret','turret',-10,-9,2,45,{link:shot});put('turret','turret',10,-9,2,315,{link:shot});
    put('power','star',0,-2,1,0,{value:3,motion:'bob'});put('power','heart',-6,6,1,0,{value:1});
    for(const [x,z] of [[-5,-3],[5,-3],[-5,2],[5,2]])put('wall','crate',x,z,1,x*9);
    for(const [x,z] of [[-12,-10],[12,-10],[-12,8],[12,8]])put('scenery','lamp',x,z,3);
    return {rows,title:'Night Shift',texts:['Night Shift','Clear the yard before sunrise','Hold action to fire','The yard is quiet','They got through',
      'Seven spirits are loose in the yard. Fire at them and keep moving. You have ninety seconds.','','' ],
      settings:{win:4,attack:2,shot,camera:0,camera_height:175,camera_distance:115,time_limit:900,ground:0x232a4d,ground_style:3,accent:0xffa53d,sky_top:0x070a1f,sky_horizon:0x2b2f66,light:2,music:3,bound_x:115,bound_z:95,health:4,fog:35,dash_speed:0}};
  },
  cliff(){
    const {rows,put}=builder();
    put('player','hero',-14,0,2,90,{lift:10});
    for(const [x,l] of [[-14,-10],[-9,0],[-5,10],[0,20],[5,12],[9,24],[14,30],[19,18],[24,10]])put('platform','slab',x,0,1,0,{lift:Math.max(0,l),scale:l<0?100:100});
    for(const [x,l] of [[-9,14],[-5,24],[0,34],[5,26],[9,38],[14,44],[19,32]])put('pickup','coin',x,0,1,0,{lift:l,value:10,scale:80});
    put('hazard','saw',2,0,1,0,{lift:8,motion:'bob',value:1});put('hazard','saw',12,0,1,0,{lift:14,motion:'bob',value:1});
    put('enemy','slime',5,0,1,0,{lift:22,value:20,health:1,flags:8,scale:70});
    put('goal','portal',24,0,3,0,{lift:20});
    for(const [m,x,z,h] of [['rock',-20,-9,5],['rock',-6,-12,7],['rock',8,-14,9],['rock',22,-10,6],['tree',-17,-6,4],['oak',16,-7,5],['tree',3,-8,5]])put('scenery',m,x,z,h,x*7);
    return {rows,title:'Cloud Steps',texts:['Cloud Steps','Take every coin to the far gate','Jump on the slime','You made the crossing','The sea took you',
      'Run and jump across the islands. Stomp the slime. Do not touch the saws.','',''],
      settings:{control:1,win:3,attack:4,jump:32,dash_speed:0,camera:2,camera_height:40,camera_distance:170,camera_fov:40,ground:0x1d6f8f,ground_style:4,ground_hurts:1,accent:0xffc04d,sky_top:0x45326f,sky_horizon:0xffa27a,light:1,music:4,bound_x:0,bound_z:0,fog:30,lives:3}};
  },
  // Melee, two allies to lead home, orbiting saws and falling rocks.
  forge(){
    const {rows,put}=builder();
    put('player','hero',0,9,2);
    const rock=put('hazard','rock',11,-13,1,0,{motion:'fall',period:13,lift:80,flags:16,value:1});
    put('goal','portal',0,12,3);
    put('ally','ghost',-8,-9,2);put('ally','ghost',8,-9,2);
    for(const [x,z] of [[-5,-1],[5,-1]])put('hazard','saw',x,z,1,0,{motion:'orbit',range:25,speed:45,value:1});
    for(const [x,z] of [[-6,-8],[6,-8],[0,-5],[0,-11]])put('enemy','beetle',x,z,1,0,{motion:'chase',range:70,speed:34,value:30,health:2,flags:8});
    for(const [x,z] of [[-3,-7],[3,-7],[0,2]])put('spawner','plate',x,z,1,0,{link:rock,period:28,scale:40});
    for(const [x,z] of [[-11,-4],[-10,-4],[-9,-4],[9,-4],[10,-4],[11,-4]])put('wall','wall',x,z,1);
    for(const x of [-11,11])for(const z of [-12,0,11])put('scenery','lamp',x,z,3);
    return {rows,title:'The Forge',texts:['The Forge','Lead both spirits home','Swing at the beetles','Everyone is safe','The forge won','Touch a spirit and it follows you. Swing at beetles, watch for falling rocks.','',''],
      settings:{win:3,attack:3,shot_cooldown:42,camera:1,camera_height:150,camera_distance:105,ground:0x4a4550,ground_style:1,accent:0xff9a3d,sky_top:0x251c2c,sky_horizon:0x6b4b52,light:3,music:5,bound_x:120,bound_z:140,health:5,fog:25}};
  },
  // Shooting with rapid fire, a magnet, a shield and a combo score.
  storm(){
    const {rows,put}=builder();
    put('player','hero',0,6,2);
    const shot=put('shot','bolt',0,0,1,0,{flags:16,scale:45}),raider=put('enemy','beetle',10,-13,1,0,{motion:'follow',range:400,speed:26,value:10,health:1,flags:16});
    put('power','heart',0,2,1,0,{value:5});put('power','star',-6,0,1,0,{value:4});put('power','star',6,0,1,0,{value:2});
    for(let i=0;i<14;i++){const a=i*.9;put('pickup','coin',Math.round(Math.cos(a)*(3+i*.45)),Math.round(Math.sin(a)*(3+i*.45)),1,0,{value:5,flags:8});}
    for(const [x,z] of [[-9,-9],[9,-9],[0,-11]])put('spawner','plate',x,z,1,0,{link:raider,period:15,value:10,flags:8,scale:50});
    for(const [x,z] of [[-5,-5],[5,-5],[-6,5],[6,5]])put('wall','crate',x,z,2,x*5);
    return {rows,title:'Storm Yard',texts:['Storm Yard','Score three hundred','Keep the combo alive','The storm has passed','Swept away','Points come faster when you score them quickly.','',''],
      settings:{win:8,target_score:300,combo:240,attack:2,shot,shot_cooldown:26,camera:0,camera_height:190,camera_distance:120,dash_speed:180,ground:0x35506b,ground_style:3,accent:0xffe04a,sky_top:0x2b3f66,sky_horizon:0xd98f6a,light:1,music:3,tempo:110,bound_x:120,bound_z:110,health:5}};
  },
  // Stepping stones over ground that burns.
  ember(){
    const {rows,put}=builder();
    put('player','hero',0,8,2,0,{lift:10});
    for(const [x,z] of [[0,8],[0,4],[-3,1],[0,-2],[3,-5],[0,-8],[0,-12]])put('platform','slab',x,z,1);
    for(const [x,z] of [[-3,1],[3,-5],[0,-8]])put('pickup','gem',x,z,1,0,{lift:11,value:10});
    put('goal','portal',0,-12,2,0,{lift:10,scale:60});
    for(const [x,z,h] of [[-8,-6,3],[9,2,4],[-9,7,2],[7,-12,3],[-7,-14,4]])put('scenery','rock',x,z,h,x*9);
    return {rows,title:'Ember Steps',texts:['Ember Steps','Cross without touching the ground','Space to jump','Cool stone at last','Burned','','',''],
      settings:{win:3,jump:20,dash_speed:0,camera:1,camera_height:95,camera_distance:95,ground:0xc2410c,ground_style:0,ground_hurts:1,accent:0x5ce1ff,sky_top:0x2a1220,sky_horizon:0x7a2f22,light:1,music:3,bound_x:110,bound_z:150,fog:35,health:5}};
  },
  // Skinned characters, with more of them on screen than there are rigs.
  pack(){
    const {rows,put}=builder();
    put('player','fox',0,7,2);
    const keeper=put('enemy','keeper',11,-12,2,0,{motion:'chase',range:300,speed:20,value:10,health:2,flags:16});
    for(const x of [-7,0,7])put('spawner','plate',x,-9,1,0,{link:keeper,period:12,value:4,scale:40});
    for(const [x,z] of [[-9,-2],[9,-2],[-9,8],[9,8]])put('scenery','oak',x,z,4,x*9);
    return {rows,title:'Pack Run',texts:['Pack Run','Dash through every keeper','Shift to dash','The den is safe','Caught','','',''],
      settings:{win:4,attack:1,camera:1,camera_height:110,camera_distance:100,ground:0x6f9a55,ground_style:2,accent:0xffb347,sky_top:0x4f9be0,sky_horizon:0xfbe6c8,music:4,bound_x:110,bound_z:120,health:5}};
  },
  snow(){
    const {rows,put}=builder(),r=rng(9);
    put('player','hero',0,0,2);
    for(let i=1;i<18;i++){
      const lane=[-3,0,3][Math.floor(r()*3)],z=-i*9;
      put('pickup','star',lane,z,1,0,{value:10,flags:8});
      if(i%2)put('hazard',i%4===1?'rock':'crate',[-3,0,3][(lane/3+1+1+Math.floor(r()*2))%3],z-3,1,i*40,{value:1});
      put('scenery',i%3?'tree':'rock',-8-Math.floor(r()*4),z,2+Math.floor(r()*3),i*70);put('scenery',i%3?'tree':'oak',8+Math.floor(r()*4),z+3,2+Math.floor(r()*3),i*50);
    }
    put('goal','portal',0,-168,4);
    return {rows,title:'First Snow',texts:['First Snow','Reach the lodge','Jump the logs','Home before dark','Buried in snow','Steer left and right, jump over trouble and grab the stars.','',''],
      settings:{control:2,win:2,speed:95,jump:16,dash_speed:0,camera:1,camera_height:52,camera_distance:78,camera_fov:58,ground:0xdfe9f5,ground_style:7,accent:0xff5d73,sky_top:0x6fa6e0,sky_horizon:0xf4e6e8,light:0,music:1,bound_x:45,bound_z:0,fog:45,camera_lag:6}};
  }
};
games.boots=()=>{
  const {rows,put}=builder();
  put('player','hero',0,8,2);
  const boots=put('pickup','gem',0,5,1,0,{value:10}),heart=put('pickup','heart',0,2,1,0,{value:10}),blade=put('pickup','star',0,-1,1,0,{value:10}),curse=put('zone','crate',0,-5,1,0,{radius:10});
  put('goal','portal',0,-9,3);
  for(const [x,z] of [[-6,6],[6,4],[-7,-2],[7,-5],[-4,-10],[5,-11]])put('scenery','oak',x,z,4,x*25);
  return {rows,rules:[[2,boots,0,21,0,25,0],[2,boots,0,5,0,0,6],[2,heart,0,28,0,5,0],[2,heart,0,7,0,9,0],[2,blade,0,23,0,3,0],[6,curse,0,21,0,0,0]],
    title:'Old Boots',texts:Object.assign(Array(34).fill(''),['Old Boots','Collect the old things, then reach the portal','','The boots fit','','','The old boots still have some spring in them'],{32:'Old things',33:'Go home through the portal'}),
    settings:{win:3,dash_speed:0,time_limit:900,camera:1,camera_height:110,camera_distance:100,ground:0x5f9f4a,ground_style:2,accent:0xffc04a,sky_top:0x3f8fe0,sky_horizon:0xd8f0ff}};
};
// Nothing here gives points, so no score shows anywhere.
games.stroll=()=>{
  const {rows,put}=builder();
  put('player','hero',0,6,2);put('goal','portal',0,-2,3);put('hazard','spikes',5,2,1,0,{value:1});
  for(const [x,z] of [[-6,5],[7,5],[-7,-3],[6,-5],[-3,-9],[4,-10]])put('scenery','tree',x,z,4,x*17);
  return {rows,title:'Evening Stroll',texts:['Evening Stroll','Walk to the portal','','Home again'],
    settings:{win:2,dash_speed:0,camera:1,camera_height:110,camera_distance:100,ground:0x5f9f4a,ground_style:2,accent:0xffa07a,sky_top:0x4a4f9a,sky_horizon:0xffc9a0}};
};
export const names=Object.keys(games);

export function encode({rows,settings,rules=[]},models,extents){
  const words=[MAGIC,1,rows.length,0,rules.length,models.length],s={...defaults,...settings};
  words.push(...Array.from({length:48},(_,i)=>s[SETTINGS[i]]??0));
  for(const e of extents)words.push(...e);
  for(const o of rows)words.push(o.x,o.z,o.height,((o.yaw%360)+360)%360|0,models.indexOf(o.model),o.id);
  const parts=rows.filter(o=>o.role!=='scenery'||o.flags);
  words[3]=parts.length;
  for(const o of parts)words.push(o.id,ROLES.indexOf(o.role),MOTION.indexOf(o.motion??'still'),o.link??0,o.radius??0,o.speed??0,o.range??0,o.angle??0,
    o.period??0,o.value??0,o.health??0,o.flags??0,o.scale??100,o.lift??0,o.tint??-1);
  words.push(...rules.flat());
  const bytes=new Uint8Array(words.length*4),view=new DataView(bytes.buffer);
  words.forEach((w,i)=>view.setInt32(i*4,w,true));
  return {bytes,settings:words.slice(6,54)};
}

// Several level files as one, the way bin/play writes them.
export function bind(list,{magic=0x314c5850,version=1,count=list.length,lengths=list.map(l=>l.length)}={}){
  const head=Buffer.alloc(12+4*lengths.length);
  [magic,version,count,...lengths].forEach((v,i)=>head.writeUInt32LE(v,i*4));
  return new Uint8Array(Buffer.concat([head,...list]));
}

// Three short levels that a test can win, lose and leave with a few keys.
const trail=[
  ()=>{
    const {rows,put}=builder();
    put('player','hero',0,6,2);const gem=put('pickup','gem',0,3,1,0,{value:10});put('goal','portal',0,-1,3);
    for(const [x,z] of [[-6,4],[6,2],[-7,-3],[7,-4],[-3,-8],[4,-9]])put('scenery','tree',x,z,3,x*20);
    // The gem teaches a jump and gives a heart. Both go along into level 2.
    return {name:'Forest edge',rows,rules:[[2,gem,0,21,0,20,0],[2,gem,0,28,0,4,0]],texts:['Gem Trail','Reach the portal','','Out of the woods','','Three short levels. Gems count for the whole run.','',''],
      settings:{win:2,camera:1,camera_height:110,camera_distance:100,ground:0x5f9f4a,ground_style:2,accent:0x3ff0c8,sky_top:0x3f8fe0,sky_horizon:0xd8f0ff,music:2}};
  },
  ()=>{
    const {rows,put}=builder();
    put('player','hero',0,6,2);put('checkpoint','flag',0,2,2);put('pickup','star',0,0,1,0,{value:25});
    put('hazard','spikes',4,2,1,0,{value:3});put('goal','portal',0,-4,3);
    for(const [x,z] of [[-6,5],[-7,-2],[8,-5],[3,-9]])put('scenery','rock',x,z,2,x*30);
    return {name:'Crystal cave',rows,texts:['','Cross the cave before the light fades','','','The cave went dark','','',''],
      settings:{win:2,health:2,time_limit:240,attack:1,camera:1,camera_height:110,camera_distance:100,ground:0x4b4468,ground_style:3,accent:0xc08cff,sky_top:0x120e28,sky_horizon:0x4a3a78,light:1,music:4}};
  },
  ()=>{
    const {rows,put}=builder();
    put('player','hero',0,6,2);for(const z of [3,0,-3])put('pickup','coin',0,z,1,0,{value:10});
    for(const [x,z] of [[-6,5],[6,5],[-7,-3],[7,-3]])put('scenery','oak',x,z,4,x*15);
    return {name:'The summit',rows,texts:['','Collect 30 points','','You reached the top','','','',''],
      settings:{win:8,target_score:30,camera:1,camera_height:110,camera_distance:100,ground:0xdfe9f5,ground_style:7,accent:0xffb347,sky_top:0x6fa6e0,sky_horizon:0xf4e6e8,music:1}};
  },
];

const uri=(mime,data)=>'data:'+mime+';base64,'+Buffer.from(data).toString('base64');
export const game=(name,wasm)=>make([games[name]()],wasm,([only])=>({name:'Check'+name,...only}));
export function levels(wasm,edit){
  const stages=trail.map(t=>t());
  edit?.(stages);
  return make(stages,wasm,parts=>({name:'Checktrail',levels:parts}));
}
function make(demos,wasm=Buffer.alloc(0),rest){
  const models=[...new Set(demos.flatMap(d=>d.rows.map(o=>o.model)))],found=models.map(model);
  const extents=found.map(({bounds:{min,max}})=>{const h=max[1]-min[1];return [0,2].map(i=>Math.round((max[i]-min[i])/2/h*10000));});
  const packed=demos.map(d=>encode(d,models,extents)),payload=demos.length>1?bind(packed.map(p=>p.bytes)):packed[0].bytes;
  const parts=demos.map(({name,rows,texts},i)=>({...(name?{name}:{}),
    placements:rows.map(({id,model,height,tint})=>({id,slot:models.indexOf(model),height,...(tint==null?{}:{tint})})),
    texts,settings:packed[i].settings,light:{exposure:0,sun:6,cover:0}}));
  return {payload,project:{
    mode:'play',world:'grid',wasm:uri('application/wasm',wasm),payload:uri('application/octet-stream',payload),
    assets:found.map(({file},slot)=>({slot,uri:uri('model/gltf-binary',file),roughness:-1,metallic:-1,glow:0})),
    backend:'webgl2',...rest(parts)}};
}
