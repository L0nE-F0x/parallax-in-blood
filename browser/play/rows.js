// Rows of play/extras.blood: what systems draw beyond the 128 objects, and
// objects that do not stand upright. Host code reads them and never decides.
export const EXTRA=12,EXTRAS=2048;
const LIMIT=128,FLOATS=EXTRA*EXTRAS;
// The change of a figure from one gait to another takes this many ticks.
const TURN=18;
const side=()=>({tick:-1,count:0,data:new Float32Array(FLOATS),own:new Int32Array(LIMIT)});

export class Rows{
  constructor(){
    this.now=side();this.before=side();
    this.like=new Int32Array(EXTRAS); // whose model a row borrows, -1 for none and for an object itself
    // What the figure of each row does, did before, and since when.
    this.of=new Float32Array(EXTRAS);this.gait=new Uint8Array(EXTRAS);this.older=new Uint8Array(EXTRAS);this.since=new Int32Array(EXTRAS);
    this.out={x:0,y:0,z:0,qx:0,qy:0,qz:0,qw:1,size:1};
  }
  get count(){return this.now.count;}
  // An ID above 2^24 does not fit into a float, so -1-i means row i of the table.
  static #find(table,v){
    if(v<0)return -1-v<table.count?-1-v:-1;
    for(let i=0;i<table.count;i++)if(Math.fround(table.id[i])===v)return i;
    return -1;
  }
  // `rows` is a view of the runtime's memory, `table` the objects of this tick.
  take(rows,count,table){
    const t=this.before;
    this.before=this.now;this.now=t;
    t.tick=table.tick;t.count=count;t.data.set(rows.subarray(0,count*EXTRA));t.own.fill(0);
    const ticks=Math.max(0,Math.min(1000,table.tick-this.before.tick));
    for(let i=0;i<count;i++)this.#step(i,t.data[i*EXTRA+9],Math.min(3,Math.max(0,t.data[i*EXTRA+10]))|0,ticks);
    for(let i=0,last=-1,seen=NaN;i<count;i++){
      const d=t.data,at=i*EXTRA,own=Rows.#find(table,d[at+9]);
      if(own>=0){t.own[own]=i+1;this.like[i]=-1;continue;}
      if(d[at+8]!==seen){seen=d[at+8];last=Rows.#find(table,seen);}
      this.like[i]=last;
    }
  }
  // Who turns back in the middle of a change goes back the same way.
  #step(i,id,want,ticks){
    const now=this.gait[i];
    if(this.of[i]!==id||!now||!want){this.of[i]=id;this.gait[i]=this.older[i]=want;this.since[i]=TURN;return;}
    const since=Math.min(TURN,this.since[i]+ticks);
    if(want===now){this.since[i]=since;return;}
    this.since[i]=want===this.older[i]?TURN-since:0;
    this.older[i]=now;this.gait[i]=want;
  }
  // The pose of a figure in a crowd, `back` of a tick before the newest one.
  // Metres are mixed like the place, so the steps fit the way in every frame.
  figure(i,back,cast,slot,height){
    const now=this.gait[i];
    if(!now)return cast.rest(slot);
    const a=this.before,b=this.now,at=i*EXTRA;
    let far=b.data[at+11];
    if(i<a.count&&b.tick===a.tick+1&&a.data[at+9]===b.data[at+9]&&Math.abs(a.data[at+11]-far)<1)far+=(a.data[at+11]-far)*back;
    const n=-this.of[i]%4096*.61803398875;
    return cast.gait(slot,now,this.older[i],this.since[i]/TURN,far/height,Math.abs(n-Math.floor(n)),b.tick-back);
  }
  id(i){const v=this.now.data[i*EXTRA+9];return v>0?v:0;}
  // The row of object i of the table, or -1 when it stands upright.
  own(i){return this.now.own[i]-1;}
  // Place, rotation and size `back` of a tick before the newest one.
  pose(i,back,object=-1){
    const a=this.before,b=this.now,d=b.data,at=i*EXTRA,o=this.out;
    o.x=d[at];o.y=d[at+1];o.z=d[at+2];o.qx=d[at+3];o.qy=d[at+4];o.qz=d[at+5];o.qw=d[at+6];o.size=d[at+7];
    const old=object<0?i:a.own[object]-1,w=old*EXTRA,e=a.data;
    if(old<0||old>=a.count||b.tick!==a.tick+1||e[w+8]!==d[at+8]||e[w+9]!==d[at+9])return o;
    const x=e[w]-o.x,y=e[w+1]-o.y,z=e[w+2]-o.z;
    if(x*x+y*y+z*z>=4)return o; // it was put somewhere else
    const s=o.qx*e[w+3]+o.qy*e[w+4]+o.qz*e[w+5]+o.qw*e[w+6]<0?-1:1; // the short way round
    o.x+=x*back;o.y+=y*back;o.z+=z*back;o.size+=(e[w+7]-o.size)*back;
    o.qx+=(s*e[w+3]-o.qx)*back;o.qy+=(s*e[w+4]-o.qy)*back;o.qz+=(s*e[w+5]-o.qz)*back;o.qw+=(s*e[w+6]-o.qw)*back;
    const n=Math.hypot(o.qx,o.qy,o.qz,o.qw)||1;
    o.qx/=n;o.qy/=n;o.qz/=n;o.qw/=n;
    return o;
  }
}
