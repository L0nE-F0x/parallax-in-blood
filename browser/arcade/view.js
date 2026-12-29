import {Node,Mesh,rgb} from '../engine/scene.js';
import {disk,sphere} from '../engine/forms.js';
import {display} from '../host/display.js';
import {loadGLB} from '../crew/glb.js';
import {createRunner} from '../crew/runners.js';
import {createWorld} from '../railway/world.js';
import {createObjects} from './collect.js';
import {createProps} from '../railway/props.js';

export async function makeView(canvas,{pause,fail}={}) {
  let renderer,model,props;
  const scene=new Node(),camera={};
  const world=createWorld(scene);
  const objects=createObjects(scene);
  const runners=[0,1,2].map(createRunner);
  for (const runner of runners)scene.add(runner.root);
  const ground=new Mesh(disk(1),{color:rgb(0x08102b),unlit:true,transparent:true,opacity:.54});
  ground.rotation.x=-Math.PI/2;scene.add(ground);
  const drone=new Node();
  const uri=window.parallax.companion;
  if(uri){
    model=await loadGLB(await (await fetch(uri)).arrayBuffer(),{textureGlow:.2});
    model.position.set(...model.bounds.center.map(x=>-x));
    model.traverse(n=>{if(n.geometry)n.castShadow=true;});
    drone.add(model);scene.add(drone);
  }
  const shield=new Mesh(sphere(),{transparent:true,unlit:true,rim:true,color:[.019,1,1]});
  scene.add(shield);
  const clamp=(x,a,b)=>Math.min(Math.max(x,a),b);
  let portrait=false,follow=0;
  function resize() {
    const w=Math.max(innerWidth,1),h=Math.max(innerHeight,1);
    portrait=w<=h;
    camera.aspect=w/h;
    renderer.resize(w,h,Math.min(devicePixelRatio,1.75,Math.sqrt(2450000/(w*h))));
  }
  try{
    props=await createProps(scene,window.parallax);
    renderer=await display(canvas,window.parallax.backend??'webgl2',{
      lost(){
        if(renderer?.gl)scene.disposeBackground(renderer.gl);
        pause?.();
      },
      ready:resize,fail
    });
    resize();
  }catch(error){renderer?.dispose();model?.dispose();props?.dispose();throw error;}
  window.addEventListener('resize',resize);
  function draw(mode,index,run,clock,dt,selectedAgo) {
    const menu=mode==='menu'||mode==='help'||mode==='records';
    const d=menu?35:run.distance,t=menu?clock:run.time;
    const stage=Math.floor(d/350)%3,blend=clamp((d%350-270)/80,0,1);
    world.update(d,t,stage,blend,menu);
    objects.update(run,menu);
    props.update(run,menu);
    const player=runners[index];
    for(const r of runners)r.root.visible=r===player;
    const pop=clamp(1-selectedAgo/.32,0,1);
    shield.visible=!menu&&run.shield>0;
    drone.visible=menu;
    if(menu){
      follow=0;
      const h=portrait?Math.max(4.38,2.09/camera.aspect):3.18;
      const x=portrait?0:camera.aspect*h*.21;
      const center=portrait?.96-h*.058:.855;
      camera.fov=40;
      camera.eye=[0,center+.32,h/Math.tan(Math.PI/9)/2];
      camera.target=[0,center,0];
      player.root.position.set(x,.018+.085*Math.sin(pop*Math.PI),0);
      player.root.rotation.y=Math.PI-.385+Math.sin(t*1.18)*.06+.74*pop*pop;
      player.pose(t,0,'menu');
      const side=portrait?Math.min(.74,h*camera.aspect*.36):Math.min(1.15,camera.aspect*.77);
      drone.position.set(x+side,1.46+.084*Math.sin(t*2.87),-.25);
      drone.rotation.set(.05+.04*Math.sin(t*1.5),-.4+.27*Math.sin(t*1.3),Math.sin(t*1.7)*.14);
      drone.scale.setScalar((portrait?.43:.65)/(model?.bounds.width||1));
    } else {
      const intensity=(run.speed-15)/21;
      follow+=(run.x-follow)*(1-Math.exp(-dt*13));
      if(run.time<.015)follow=0;
      const narrow=clamp((1.2-camera.aspect)/.8,0,1);
      camera.fov=58+intensity*8+narrow*12;
      camera.eye=[follow*(.38+.26*narrow),3.45+run.jump*.18+narrow*.48,5.45+narrow*2.15];
      camera.target=[follow*.23,1.04+run.jump*.08,-7];
      player.root.position.set(run.x,run.jump+.018,0);
      player.root.rotation.y=-run.lean*.23;
      player.pose(t,run.speed,run.dead?'crash':'run',run.jump,run.slide,run.lean);
      if(shield.visible){
        shield.position.set(run.x,run.jump+1-run.slide*.56,0);
        shield.scale.set(.92,1.15-run.slide*.6,1.14);
      }
    }
    const size=menu?1:1-run.jump*.16;
    ground.position.set(player.root.position.x,.025,0);
    ground.scale.set(.52*size,(menu?.37:.47)*size,1);
    return renderer.render(scene,camera);
  }
  return {draw, emit:objects.emit, renderer, drone, props,
    dispose(){
      window.removeEventListener('resize',resize);
      if(renderer.gl)scene.disposeBackground(renderer.gl);
      renderer.dispose();model?.dispose();props.dispose();
    }};
}
