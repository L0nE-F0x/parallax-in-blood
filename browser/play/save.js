// PXSAVE02: 8 bytes of magic, SHA-256 of payload and State, then State as it lies in
// memory. The desktop writes the same bytes to a file. Here they are base64.
// A game with levels writes PXSAVE03, which also says where the run is.
import {CARRY,Game,MAX_STATE,PLAYING,WON} from './host.js';
import {outset,possible,Run} from './levels.js';

const HEAD=40,PLACE=16;

// crypto.subtle is missing on plain http pages, so hash the payload here.
const K=[],H0=[];
for(let n=2;K.length<64;n++){
  let prime=true;
  for(let d=2;d*d<=n;d++)if(n%d===0){prime=false;break;}
  if(!prime)continue;
  const part=r=>Math.floor((r-Math.floor(r))*4294967296);
  if(H0.length<8)H0.push(part(Math.sqrt(n)));
  K.push(part(Math.cbrt(n)));
}
function mix(h,bytes,from,to){
  const w=new Uint32Array(64),view=new DataView(bytes.buffer,bytes.byteOffset,bytes.length);
  const turn=(x,n)=>x>>>n|x<<32-n;
  for(let at=from;at<to;at+=64){
    for(let i=0;i<16;i++)w[i]=view.getUint32(at+i*4);
    for(let i=16;i<64;i++){
      const a=w[i-15],b=w[i-2];
      w[i]=w[i-16]+(turn(a,7)^turn(a,18)^a>>>3)+w[i-7]+(turn(b,17)^turn(b,19)^b>>>10);
    }
    let [a,b,c,d,e,f,g,k]=h;
    for(let i=0;i<64;i++){
      const t=k+(turn(e,6)^turn(e,11)^turn(e,25))+(e&f^~e&g)+K[i]+w[i]|0;
      const u=(turn(a,2)^turn(a,13)^turn(a,22))+(a&b^a&c^b&c)|0;
      k=g;g=f;f=e;e=d+t|0;d=c;c=b;b=a;a=t+u|0;
    }
    [a,b,c,d,e,f,g,k].forEach((v,i)=>{h[i]+=v;});
  }
  return h;
}
// SHA-256 of `first` and then `last`. The payload is always first, never
// changes and can have 786 KB, so a save at a checkpoint must not hash it again.
export function hasher(first){
  const whole=first.length>>6<<6,begun=mix(Uint32Array.from(H0),first,0,whole),rest=first.slice(whole);
  return last=>{
    const length=first.length+last.length,size=(rest.length+last.length+72)>>6<<6;
    const data=new Uint8Array(size),view=new DataView(data.buffer);
    data.set(rest);data.set(last,rest.length);data[rest.length+last.length]=128;
    view.setUint32(size-8,Math.floor(length/536870912));view.setUint32(size-4,length<<3);
    const h=mix(begun.slice(),data,0,size),out=new Uint8Array(32),words=new DataView(out.buffer);
    h.forEach((v,i)=>words.setUint32(i*4,v));
    return out;
  };
}
export const sha256=bytes=>hasher(bytes)(new Uint8Array(0));

// Magic, hash and the rest. The hash covers the rest too, so one changed bit
// anywhere is found. `unwrap` gives the rest, or null for any other file.
function envelope(magic,payload){
  const seal=hasher(payload);
  return {
    wrap(rest){
      const out=new Uint8Array(HEAD+rest.length);
      for(let i=0;i<8;i++)out[i]=magic.charCodeAt(i);
      out.set(seal(rest),8);out.set(rest,HEAD);
      return out;
    },
    unwrap(bytes,least=0){
      if(!(bytes instanceof Uint8Array)||bytes.length<=HEAD+least||bytes.length>HEAD+least+MAX_STATE)return null;
      for(let i=0;i<8;i++)if(bytes[i]!==magic.charCodeAt(i))return null;
      const rest=bytes.slice(HEAD),digest=seal(rest);
      for(let i=0;i<32;i++)if(bytes[8+i]!==digest[i])return null;
      return rest;
    }
  };
}
// The save of a game with one level holds the State bytes and nothing else.
export function single(payload){
  const {wrap,unwrap}=envelope('PXSAVE02',payload);
  return {pack:wrap,unpack:bytes=>unwrap(bytes)};
}
// Exercise the real browser codec without touching the playing Game or storage.
// The caller owns a parsed, bounded input plan. Each game gets its own Wasm instance.
function complete(world){
  if(world&&!world.squares)throw new Error('Load the recording’s world squares before verifying a save.');
}
function replayTick(game,c){
  game.watch(c.buttons);
  if(!game.advance(c.x,c.z,c.buttons))throw new Error('A replay square was unavailable. Reload this export.');
  game.settle(true);game.learn();game.eventCount=0;
}
// Share only the verified, fully loaded recording bytes. Each instance
// builds its own land handle, residency requests, state and save data.
export function verifyResume(open,payload,seed,ticks,input,at,world){
  if(!Number.isInteger(at)||at<1||at>=ticks)throw new Error('Save before the last tick.');
  complete(world);
  const lands=world?new Map([[payload,world]]):undefined;
  const advance=(game,to)=>{
    while(game.tick<to&&game.status===PLAYING)replayTick(game,input(game.tick));
  };
  const original=new Game(open,payload,seed,null,lands);
  let resumed;
  try{
    if(original.ownCode)throw new Error('Use a single level with built-in rules.');
    const initial=original.digest(),codec=single(payload);
    advance(original,at);
    if(original.status!==PLAYING)throw new Error('Save before the game ends.');
    const before=original.digest(),bytes=codec.pack(original.save());
    advance(original,ticks);
    resumed=new Game(open,payload,seed,null,lands);
    if(!resumed.load(codec.unpack(bytes))||resumed.tick!==at)throw new Error('The browser could not restore the saved tick.');
    const restored=resumed.digest();
    advance(resumed,ticks);
    const after=resumed.digest(),through=resumed.tick;
    resumed.restart(seed);
    return {tick:at,bytes:bytes.length,sha256:Array.from(sha256(bytes),b=>b.toString(16).padStart(2,'0')).join(''),
      initial,before,restored,end:original.digest(),ticks:original.tick,after,through,restart:resumed.digest()};
  }finally{
    resumed?.dispose();
    original.dispose();
  }
}
// Exercise the live card path (ahead) before next() changes the visible scene.
// Private Wasm instances keep this proof out of both storage and the viewport.
export function verifyCard(open,file,seed,parts,controls,after,worlds=[]){
  worlds.forEach(complete);
  if(!Number.isInteger(after)||after<1||after>=parts.length)throw new Error('Choose a card before the last level.');
  const play=run=>{
    const i=run.at.level-1,g=run.game;
    while(g.tick<parts[i].ticks&&g.status===PLAYING){
      replayTick(g,controls[i](g.tick));
    }
  };
  const finish=run=>{
    for(;;){
      play(run);
      if(run.game.status!==WON||run.at.level===run.count)return;
      run.next();
    }
  };
  const original=new Run(open,file,seed,worlds);
  let resumed;
  try{
    const initial=original.game.digest(),store=format(file,original.count);
    while(original.at.level<after){play(original);original.next();}
    play(original);
    const bytes=store.pack(original.ahead());
    original.next();
    const before=original.game.digest(),level=original.at.level;
    finish(original);
    resumed=new Run(open,file,seed,worlds);
    const record=store.unpack(bytes);
    if(!record||!resumed.load(record)||resumed.at.level!==level||resumed.game.tick!==0)
      throw new Error('Could not restore the next level from the card.');
    const restored=resumed.game.digest();
    finish(resumed);
    const result={level,tick:0,initial,before,restored,end:original.game.digest(),after:resumed.game.digest(),
      ticks:original.total.ticks,through:resumed.total.ticks,score:original.total.score,after_score:resumed.total.score,
      last_level:original.at.level,after_level:resumed.at.level,bytes:bytes.length,
      sha256:Array.from(sha256(bytes),b=>b.toString(16).padStart(2,'0')).join('')};
    resumed.start(seed);
    return {...result,restart:resumed.game.digest()};
  }finally{resumed?.dispose();original.dispose();}
}
// With levels it holds a run: {level, ticks, score, carried, state}.
export function several(file,count){
  const {wrap,unwrap}=envelope('PXSAVE03',file),head=PLACE+CARRY;
  return {
    pack({level,ticks,score,carried,state}){
      const rest=new Uint8Array(head+state.length),view=new DataView(rest.buffer);
      [level,ticks,score,0].forEach((v,i)=>view.setUint32(i*4,v,true));
      rest.set(carried,PLACE);rest.set(state,head);
      return wrap(rest);
    },
    unpack(bytes){
      const rest=unwrap(bytes,head);
      if(!rest)return null;
      const view=new DataView(rest.buffer),[level,ticks,score,zero]=[0,4,8,12].map(at=>view.getUint32(at,true));
      const run={level,ticks,score,carried:rest.slice(PLACE,head),state:rest.slice(head)};
      return zero===0&&possible(run,count)?run:null;
    }
  };
}
// Either kind as records of a run, which is what the page stores.
export function format(file,count){
  if(count>1)return several(file,count);
  const {pack,unpack}=single(file);
  return {pack:run=>pack(run.state),unpack(bytes){const state=unpack(bytes);return state&&{...outset(),state};}};
}
export const pack=(payload,state)=>single(payload).pack(state);
export const unpack=(payload,bytes)=>single(payload).unpack(bytes);

const encode=bytes=>{
  let s='';
  for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(s);
};
const decode=text=>Uint8Array.from(atob(text),c=>c.charCodeAt(0));

// Starting over may be a slip of the finger, so the old run stays. A new one
// replaces it once it reaches a checkpoint, or once it has gone on for longer
// than an old one that never reached any. The desktop has the same rule.
export const ripe=(run,past)=>run.checkpoint!==0||past.checkpoint===0&&run.tick>past.tick;

const SPARES=5;
// Storage can be missing, full or blocked. None of that may stop a new game.
// `form` is `single` or `several` for this game.
export function vault(name,form,storage=()=>globalThis.localStorage){
  const key='parallax.play.'+name+'.save',facts='parallax.play.'+name+'.profile';
  const attempt=(fn,otherwise)=>{try{return fn(storage())??otherwise;}catch{return otherwise;}};
  const stored=()=>{
    const out={best:0,wins:0,bestTime:0,muted:false};
    attempt(s=>{
      const saved=JSON.parse(s.getItem(facts));
      for(const k of ['best','wins','bestTime'])if(Number.isSafeInteger(saved?.[k])&&saved[k]>=0)out[k]=saved[k];
      if(typeof saved?.muted==='boolean')out.muted=saved.muted;
    });
    return out;
  };
  // Another tab may play the same game. Its records join ours, and its wins are
  // added to ours. Sound is a choice of this tab until this tab changes it.
  const profile=stored();
  let known={...profile};
  const refresh=()=>{
    const now=stored(),faster=(a,b)=>a&&b?Math.min(a,b):a||b;
    profile.wins=Math.max(profile.wins,now.wins+profile.wins-known.wins);
    profile.best=Math.max(profile.best,now.best);profile.bestTime=faster(profile.bestTime,now.bestTime);
    known={...known,wins:profile.wins};
    return now;
  };
  let locked=false;
  return {
    profile,refresh,
    remember(){
      const now=refresh(),muted=profile.muted===known.muted?now.muted:profile.muted;
      attempt(s=>s.setItem(facts,JSON.stringify({...profile,muted})));known={...profile};
    },
    write(state){return !locked&&attempt(s=>{s.setItem(key,encode(form.pack(state)));return true;},false);},
    read(){return attempt(s=>{const text=s.getItem(key);return text&&form.unpack(decode(text));},null);},
    clear(){if(!locked)attempt(s=>s.removeItem(key));},
    owns:name=>name===key,
    // Put a save nobody could open where no later save reaches it. True when
    // there was one. Storage may be full, so the text moves instead of being
    // copied, and if even that fails this visit saves nothing at all.
    setAside(){
      return attempt(s=>{
        const text=s.getItem(key);
        if(!text)return false;
        const spares=Array.from({length:SPARES},(_,i)=>key+'.kept.'+(i+1));
        if(spares.some(k=>s.getItem(k)===text)){s.removeItem(key);return true;}
        locked=true;
        let free=spares.findIndex(k=>s.getItem(k)===null);
        if(free<0){
          // Every update of a game can leave one behind. The oldest goes.
          const rest=spares.slice(1).map(k=>s.getItem(k));
          for(const k of spares)s.removeItem(k);
          rest.forEach((t,i)=>s.setItem(spares[i],t));free=SPARES-1;
        }
        s.removeItem(key);
        try{s.setItem(spares[free],text);locked=false;}catch{s.setItem(key,text);}
        return true;
      },false);
    }
  };
}
