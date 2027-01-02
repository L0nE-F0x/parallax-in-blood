// PXSAVE02: 8 bytes of magic, SHA-256 of payload and State, then State as it lies in
// memory. The desktop writes the same bytes to a file. Here they are base64.
// A game with levels writes PXSAVE03, which also says where the run is.
import {CARRY,Game,GAME_DUMP,KEPT,MAX_STATE,PLAYING,WON} from './host.js';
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
    unwrap(bytes,least=0,extra=0){
      if(!(bytes instanceof Uint8Array)||bytes.length<=HEAD+least||bytes.length>HEAD+least+extra+MAX_STATE)return null;
      for(let i=0;i<8;i++)if(bytes[i]!==magic.charCodeAt(i))return null;
      // A Node Buffer's slice aliases its parent, sometimes with a nonzero
      // offset. Own the validated bytes just as we do for a browser array.
      const rest=new Uint8Array(bytes.subarray(HEAD)),digest=seal(rest);
      for(let i=0;i<32;i++)if(bytes[8+i]!==digest[i])return null;
      return rest;
    }
  };
}
// One level packs the canonical dump, including the project’s own state when present.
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
// Compare actual inputs and digests of two isolated Wasm players. The
// desktop supplies a bounded digest prefix for both plans. Only the first
// differing tick leaves the page, as a normal validated PXSAVE02 snapshot.
// Field naming stays in Blood, including optional systems and signed zero.
export function verifyPair(open,payload,seed,leftPlan,rightPlan,leftInput,rightInput,marks,world){
  complete(world);
  const left=marks?.left,right=marks?.right;
  if(typeof left!=='string'||typeof right!=='string'||left.length!==right.length||
     left.length<16||left.length>4097*16||left.length%16||!/^[0-9a-f]+$/.test(left)||!/^[0-9a-f]+$/.test(right))
    throw new Error('Invalid comparison prefix. Rebuild bin/play and the browser tools together.');
  const lands=world?new Map([[payload,world]]):undefined;
  const a=new Game(open,payload,seed,null,lands);
  let b;
  try{
    b=new Game(open,payload,seed,null,lands);
    let firstInput=null;
    for(let t=0;t<left.length/16;t++){
      if(t){
        if(t>leftPlan.ticks||t>rightPlan.ticks||a.status!==PLAYING||b.status!==PLAYING)
          throw new Error('A browser recording stopped before the comparison tick.');
        const x=leftInput(t-1),y=rightInput(t-1);
        if(firstInput===null&&(x.x!==y.x||x.z!==y.z||x.buttons!==y.buttons))firstInput=t;
        replayTick(a,x);replayTick(b,y);
      }
      if(a.tick!==t||b.tick!==t)throw new Error('Unexpected browser comparison tick.');
      const l=a.digest(),r=b.digest(),start=t*16;
      const side=l!==left.slice(start,start+16)?'left':r!==right.slice(start,start+16)?'right':null;
      if(side||l!==r||start+16===left.length){
        const result={through:t,first_input_tick:firstInput,left_digest:l,right_digest:r};
        if(side)result.host_mismatch=side;
        if(side||l!==r)result.snapshot=single(payload).pack((side==='left'?a:b).save());
        return result;
      }
    }
  }finally{
    b?.dispose();
    a.dispose();
  }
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
  // PXSAVE04 is the same with what large worlds keep between the carried bytes and the State.
  // PXSAVE05 includes the previous Game immediately after CARRY and a
  // padded copy of the current Game after State, even on the first level.
  const plain=envelope('PXSAVE03',file),kept=envelope('PXSAVE04',file),custom=envelope('PXSAVE05',file),head=PLACE+CARRY;
  const worlds=KEPT*(count-1);
  return {
    pack({level,ticks,score,carried,state,code}){
      const more=carried.length-CARRY,rest=new Uint8Array(head+more+state.length),view=new DataView(rest.buffer);
      [level,ticks,score,more].forEach((v,i)=>view.setUint32(i*4,v,true));
      rest.set(carried,PLACE);rest.set(state,head+more);
      return (code?custom:more?kept:plain).wrap(rest);
    },
    unpack(bytes){
      const old=plain.unwrap(bytes,head),stock=old??kept.unwrap(bytes,head,worlds);
      const rest=stock??custom.unwrap(bytes,head+GAME_DUMP,worlds);
      if(!rest)return null;
      const view=new DataView(rest.buffer),[level,ticks,score,more]=[0,4,8,12].map(at=>view.getUint32(at,true));
      if(level<1||level>count||head+more>=rest.length||rest.length-head-more>MAX_STATE)return null;
      if(stock){
        if(old?more!==0:!more||more%KEPT||more>KEPT*(level-1))return null;
      }else{
        // The Blood reader checks both game's fields, level and type. Keep
        // allocations bounded even before a run is offered to that reader.
        const past=level>1?16+view.getUint32(head,true):0;
        if(past>GAME_DUMP||more<past||(more-past)%KEPT||more-past>KEPT*(level-1)||rest.length-head-more<=GAME_DUMP)return null;
        if(past&&(view.getUint32(head+4,true)!==level-1||
          [8,12].some(i=>view.getUint32(head+i,true)!==view.getUint32(rest.length-GAME_DUMP+i,true))))return null;
      }
      const run={level,ticks,score,carried:rest.slice(PLACE,head+more),state:rest.slice(head+more)};
      if(!stock)run.code=true;
      return possible(run,count)?run:null;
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
  const blank=()=>({best:0,wins:0,bestTime:0,muted:false});
  const stored=()=>attempt(s=>{
    // A missing or malformed profile can start fresh. A failed read could
    // hide a valid record from a different tab, so never write over it.
    const text=s.getItem(facts),out=blank();
    let saved;
    try{saved=JSON.parse(text);}catch{return out;}
    for(const k of ['best','wins','bestTime'])if(Number.isSafeInteger(saved?.[k])&&saved[k]>=0)out[k]=saved[k];
    if(typeof saved?.muted==='boolean')out.muted=saved.muted;
    return out;
  },null);
  // Another tab may play the same game. Its records join ours, and its wins are
  // added to ours. Sound is a choice of this tab until this tab changes it.
  const profile=stored()??blank();
  let known={...profile},recordWarning='',mutePending=false;
  const refresh=()=>{
    const now=stored(),faster=(a,b)=>a&&b?Math.min(a,b):a||b;
    if(!now)return null;
    // Keep local wins outside the confirmed total until setItem succeeds.
    // Repeated refreshes after a full disk must neither lose nor count them twice.
    const pending=profile.wins-known.wins;
    known.wins=Math.max(known.wins,now.wins);
    profile.wins=Math.min(Number.MAX_SAFE_INTEGER,known.wins+pending);
    profile.best=Math.max(profile.best,now.best);profile.bestTime=faster(profile.bestTime,now.bestTime);
    return now;
  };
  // The volumes belong to the person: every game of this site shares them, in
  // the text that the desktop player keeps, four numbers from 0 to 10.
  const loud='parallax.play.volumes',four=/^(?:(?:10|\d) ){3}(?:10|\d)$/;
  // A tab may still be playing or paused when another tab saves or
  // finishes. Only change the bytes we saw. null means an empty slot,
  // undefined means a failed read or conflict until the next title check.
  let seen=null,warning='';
  const get=s=>s.getItem(key)||null;
  const current=s=>{
    if(get(s)===seen)return true;
    seen=undefined;
    warning='The save changed elsewhere. Reopen this game for the latest run.';
    return false;
  };
  const update=(prepare,failure)=>{
    if(seen===undefined)return false;
    warning=failure;
    return attempt(s=>{
      if(!current(s))return false;
      const next=prepare(s);
      // A backup may have needed several storage calls.
      if(!current(s))return false;
      if(next===null)s.removeItem(key);else s.setItem(key,next);
      seen=next;warning='';
      return true;
    },false);
  };
  return {
    profile,refresh,
    get warning(){return warning;},
    volumes:attempt(s=>{const text=s.getItem(loud);return four.test(text)?text.split(' ').map(Number):null;},[10,10,10,10]),
    keepVolumes(values){attempt(s=>s.setItem(loud,values.join(' ')));},
    get recordWarning(){return recordWarning;},
    remember(){
      // Two toggles across a failed write can bring us back to the last
      // confirmed value. That is still an explicit choice in this tab.
      if(profile.muted!==known.muted)mutePending=true;
      const now=refresh();
      if(now&&attempt(s=>{
        const muted=mutePending?profile.muted:now.muted;
        s.setItem(facts,JSON.stringify({...profile,muted}));
        return true;
      },false)){
        known={...profile};recordWarning='';mutePending=false;return true;
      }
      recordWarning='Records not saved. Check site storage and return to the title to retry.';
      return false;
    },
    write(state){return update(()=>encode(form.pack(state)),'Progress not saved. Allow site storage or free space, then pause again.');},
    read(){
      seen=undefined;warning='Cannot read your save. Allow site storage and reopen this game.';
      return attempt(s=>{
        seen=get(s);warning='';
        return seen&&form.unpack(decode(seen));
      },null);
    },
    clear(){return update(()=>null,'Cannot clear the finished run. Check site storage.');},
    owns:name=>name===key,
    // Move only what read() just refused. Copy before clearing the slot.
    // On failure leave the original in place and stop writing over it.
    setAside(){
      if(!seen)return false;
      const moved=update(s=>{
        const spares=Array.from({length:SPARES},(_,i)=>key+'.kept.'+(i+1));
        const old=spares.map(k=>s.getItem(k));
        if(!old.includes(seen)){
          // Shift toward the oldest slot, overwriting only the oldest or
          // an entry already copied. A retry collapses any duplicate left
          // by an interrupted shift before deciding what to retire.
          const keep=[...new Set(old.filter(v=>v!==null)),seen].slice(-SPARES);
          keep.forEach((v,i)=>{if(old[i]!==v)s.setItem(spares[i],v);});
        }
        return null;
      },'Earlier save kept. Free site storage and reopen this game to save again.');
      if(seen===undefined)return false; // Another tab changed it.
      if(!moved)seen=undefined;
      return true;
    }
  };
}
