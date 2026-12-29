// Default environment for games using guest ABI v1. Coordinates in metres.
// Keep decorative geometry below the arena so it never occludes an actor.
import {Kit,randomStream} from '../railway/world-shapes.js';
import {Node,Instances,rgb} from '../engine/scene.js';
import {circle,glow} from '../engine/lights.js';

export function court(scene,decorate=true){
  const aqua=0x49ffeb,pink=0xff5eb5;
  scene.light={direction:[-4,6,1],sky:[1.42,1.54,2],ground:[.85,.83,1.0],sun:[2.03,1.92,1.86],
    fog:rgb(0x221444),near:28,far:74,target:[0,0,0],size:21};
  scene.clear=[.041,.048,.099];
  if(decorate)buildDeck(scene,aqua,pink);
  // Capped pool. The display never writes particles into gameplay state.
  const lights=[],trail=[],dot=new Kit(),temp=new Node();
  dot.glow().lump(0,0,0,1,1,1,0xffffff);
  const bead=dot.build('Sparks').children[0];
  const sparks=new Instances(bead.geometry,bead.material,160);
  scene.add(sparks);
  let time=0,index=0,advanced=false;
  const warm=rgb(0xffb335),cold=rgb(aqua);
  function begin(t,events){
    index=0;
    if(t<time)trail.length=0;
    advanced=t>time;time=t;
    for(const e of events)for(let i=0;i<18&&trail.length<sparks.capacity;i++){
      const a=i*2.4,v=(i%6+2)*.84;
      trail.push({x:e.x,y:e.y+.44,z:e.z,vx:v*Math.cos(a),vz:v*Math.sin(a),color:e.type==='hit'?rgb(pink):warm,t:time,life:.41});
    }
  }
  function pool(obj,heat){
    if(index>=8)return;
    if(!lights[index]){
      lights.push([glow(scene,0,0,0,1,0xffffff,.77,true),glow(scene,0,0,0,1,0xffffff,.41),
        circle(scene,0,0,0,.62,.035,0xffcf54)]);
    }
    const [floor,halo,marker]=lights[index++],hot=heat>.5;
    floor.visible=halo.visible=true;marker.visible=obj.y>.1;
    marker.position.set(obj.x,.019,obj.z);
    floor.position.set(obj.x,.01,obj.z);
    floor.scale.setScalar(hot?2.3:3.2);
    halo.position.set(obj.x,obj.y+.5*obj.scale,obj.z);
    halo.scale.setScalar(hot?1.12:2.4);
    floor.material.color=halo.material.color=hot?warm:cold;
    if(hot&&advanced&&trail.length<sparks.capacity)
      trail.push({x:obj.x,y:obj.y+.5*obj.scale,z:obj.z,vx:0,vz:0,color:warm,t:time,life:.15});
  }
  function finish(){
    for(let i=index;i<lights.length;i++)for(const light of lights[i])light.visible=false;
    sparks.count=0;let n=0;
    for(const m of trail){
      const d=time-m.t;
      if(d>=m.life||d<0)continue;
      trail[n++]=m;
      temp.position.set(m.x+m.vx*d,m.y+d*(1-4*d),m.z+m.vz*d);
      temp.scale.setScalar(.107*(1-d/m.life));
      sparks.set(sparks.count++,temp,m.color);
    }
    trail.length=n;
  }
  return {begin,pool,finish};
}

function buildDeck(scene,aqua,pink){
  const field=new Kit(),random=randomStream(771);
  field.box(0,-14,0,160,.4,160,0x191336);
  for(let i=-18;i<=18;i++)for(let j=-15;j<=15;j++){
    const x=i*2.12,z=j*2.12;
    if(Math.abs(x)<13&&Math.abs(z)<10)continue;
    const h=.6+random()*8.9,w=.64+random()*1.32,y=h-12;
    field.box(x,y-h/2,z,w,h,w,random()<.5?0x322450:0x1f244b);
    const col=[0x554589,0x2b4f9c,0x773e87,0x216c8d][Math.floor(random()*4)];
    for(let k=0;k<3;k++)field.glow().box(x,y-.12-k*.32,z+w*.5,w*.74,.09,.02,col);
    if(random()<.34)field.glow().box(x,y+.01,z,.08,.04,w*.72,col);
  }
  field.box(0,-.45,0,21.77,.75,15.77,0x1b2145);
  for(let n=-10;n<=10;n++){
    field.box(n,-.063,0,.017,.013,15,0x453e72);
    if(Math.abs(n)<8)field.box(0,-.063,n,21,.013,.017,0x453e72);
  }
  for(const r of [2.38,2.51,4.4])circle(scene,0,-.04,0,r,.018,0x70599c,.7);
  for(let i=-20;i<=20;i++)field.glow().box(i*.51,-.043,0,.23,.02,.045,0x846cb8);
  for(const s of [-1,1]){
    field.glow().box(10.5*s,-.04,0,.068,.064,15,aqua);
    field.glow().box(0,-.04,s*7.5,21,.064,.068,pink);
    field.glow().box(s*10.87,-.37,0,.03,.13,15.5,0x239aa8);
    field.glow().box(0,-.37,s*7.87,21.7,.13,.03,0xa82f97);
    for(let i=-14;i<=14;i++)field.glow().box(10.71*s,-.037,i*.5,i%4?.085:.24,.05,.043,aqua);
    for(let i=-20;i<=20;i++)field.glow().box(i*.5,-.037,7.71*s,.043,.05,i%4?.085:.24,pink);
    for(const k of [-1,1]){
      field.box(s*10.55,-.18,k*7.55,.86,.62,.86,0x32375c,0,.785);
      field.glow().box(s*10.55,.14,k*7.55,.46,.05,.46,0x9fefff,0,.785);
      glow(scene,10.55*s,.23,7.55*k,2.6,0x40dbff,.6,true);
    }
    glow(scene,9.9*s,-.02,0,9,0x007aac,.34,true);
    glow(scene,0,-.02,7.8*s,10,0xbe1482,.32,true);
  }
  scene.add(field.build('Court',false,true));
}
