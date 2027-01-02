// Short-lived visual effects. They read events and never touch the rules.
// Fixed arrays and a seeded generator keep every seek identical.
const POOL=720,TRAIL=2;
export const GLOW=0,DISC=1,RING=2,SPARK=3,FLARE=4,PUFF=5,FLAKE=6,BEAM=7,SHADE=8,SIGIL=9,ARCS=10,PADLOCK=11,STREAK=12,DUST=13;

export class Effects{
  constructor(){
    const f=()=>new Float32Array(POOL);
    Object.assign(this,{x:f(),y:f(),z:f(),vx:f(),vy:f(),vz:f(),age:f(),life:f(),from:f(),to:f(),r:f(),g:f(),b:f(),a:f(),
      pull:f(),drag:f(),turn:f(),spin:f(),shape:new Uint8Array(POOL),mode:new Uint8Array(POOL),light:f()});
    this.count=0;this.amount=1;this.reset();
  }
  reset(){this.count=0;this.state=0x2f6e2b1;this.shake=0;}
  random(){
    this.state=this.state+0x6d2b79f5|0;let t=Math.imul(this.state^this.state>>>15,1|this.state);
    t=t+Math.imul(t^t>>>7,61|t)^t;return ((t^t>>>14)>>>0)/4294967296;
  }
  // light is 1 for additive ink and 0 for smoke or paper.
  emit(x,y,z,vx,vy,vz,life,from,to,c,a,shape,light=1,mode=0,pull=0,drag=0,spin=0){
    if(this.count>=POOL)return;
    const i=this.count++;
    this.x[i]=x;this.y[i]=y;this.z[i]=z;this.vx[i]=vx;this.vy[i]=vy;this.vz[i]=vz;this.age[i]=0;this.life[i]=life;
    this.from[i]=from;this.to[i]=to;this.r[i]=c[0];this.g[i]=c[1];this.b[i]=c[2];this.a[i]=a;this.shape[i]=shape;this.light[i]=light;
    this.mode[i]=mode;this.pull[i]=pull;this.drag[i]=drag;this.turn[i]=mode===1?0:this.random()*6.283;this.spin[i]=spin;
  }
  #copy(to,from){
    for(const k of ['x','y','z','vx','vy','vz','age','life','from','to','r','g','b','a','pull','drag','turn','spin','shape','mode','light'])this[k][to]=this[k][from];
  }
  low(){return 0;} // height of the land, see Game.low
  advance(dt){
    this.shake=Math.max(0,this.shake-dt*2.6);
    for(let i=0;i<this.count;){
      const age=this.age[i]+=dt;
      if(age>=this.life[i]){this.count--;if(i<this.count)this.#copy(i,this.count);continue;}
      const k=Math.exp(-this.drag[i]*dt);
      this.vx[i]*=k;this.vz[i]*=k;this.vy[i]=this.vy[i]*k-this.pull[i]*dt;
      this.x[i]+=this.vx[i]*dt;this.y[i]+=this.vy[i]*dt;this.z[i]+=this.vz[i]*dt;this.turn[i]+=this.spin[i]*dt;
      if(this.pull[i]>0&&this.mode[i]===0&&this.y[i]<.03+this.low(this.x[i],this.z[i])){this.y[i]=.03+this.low(this.x[i],this.z[i]);this.vy[i]*=-.35;this.vx[i]*=.6;this.vz[i]*=.6;}
      i++;
    }
  }
  // Retain the same random draws in reduced motion. Filter only when drawing.
  trail(x,y,z,h,c){this.emit(x,y,z,0,0,0,.2,h*.55,h*.1,c,.5,GLOW,1,TRAIL);}
  draw(decals,sprites,eye=null,calm=false){
    for(let i=0;i<this.count;i++){
      const t=this.age[i]/this.life[i],ease=1-(1-t)*(1-t),size=this.from[i]+(this.to[i]-this.from[i])*ease;
      let alpha=this.a[i]*Math.min(1,(1-t)*(this.shape[i]===FLAKE?6:1.9)),mode=this.mode[i];
      if(mode===TRAIL){
        if(calm)continue;
        if(eye){
          // A blocked shot passing the lens must not read as a red damage flash.
          const d=Math.hypot(this.x[i]-eye[0],this.y[i]-eye[1],this.z[i]-eye[2]);
          const near=Math.max(1.5,6*this.from[i]);
          if(d<=near)continue;
          alpha*=Math.min(1,d/near-1);
        }
        mode=0;
      }
      (mode===1?decals:sprites).add(this.x[i],this.y[i],this.z[i],size,this.r[i],this.g[i],this.b[i],alpha,this.shape[i],this.light[i],mode,this.turn[i]);
    }
  }
  burst(x,y,z,n,c,{speed=3,up=2,life=.6,size=.12,shape=SPARK,pull=7,drag=1.4,light=1,spread=.1,alpha=1}={}){
    n=Math.max(1,Math.round(n*this.amount));
    for(let i=0;i<n;i++){
      const a=(i+this.random())/n*6.283,s=speed*(.35+.65*this.random());
      this.emit(x+Math.cos(a)*spread,y,z+Math.sin(a)*spread,Math.cos(a)*s,up*(.3+.9*this.random()),Math.sin(a)*s,life*(.6+.5*this.random()),
        size*(.7+.6*this.random()),size*.2,c,alpha,shape,light,0,pull,drag,(this.random()-.5)*8);
    }
  }
  dust(x,y,z,n,c,size=.3,speed=1.4){
    n=Math.max(1,Math.round(n*this.amount));
    for(let i=0;i<n;i++){
      const a=(i+this.random())/n*6.283,s=speed*(.5+.6*this.random());
      this.emit(x+Math.cos(a)*.15,y+.1,z+Math.sin(a)*.15,Math.cos(a)*s,.4+.5*this.random(),Math.sin(a)*s,.45+.25*this.random(),size*.5,size*1.5,c,.38,PUFF,0,0,0,3.4,(this.random()-.5)*2);
    }
  }
  ring(x,y,z,size,c,life=.5,alpha=.9){this.emit(x,y+.05,z,0,0,0,life,size*.25,size,c,alpha,RING,1,1);}
  flash(x,y,z,size,c,life=.18){this.emit(x,y,z,0,0,0,life,size,size*.5,c,.9,GLOW);this.emit(x,y,z,0,0,0,life,size*1.1,size*.3,c,.8,FLARE);}
  confetti(x,y,z,colors){
    const n=Math.round(90*this.amount);
    for(let i=0;i<n;i++){
      const a=this.random()*6.283,s=1+this.random()*3.6;
      this.emit(x+Math.cos(a)*.3,y,z+Math.sin(a)*.3,Math.cos(a)*s,5+this.random()*4.6,Math.sin(a)*s,1.7+this.random()*1.3,.1,.09,colors[i%colors.length],1,FLAKE,0,0,7.5,1.3,(this.random()-.5)*16);
    }
  }
}
