// Several levels in one game, PLAY.md section 14. play/levels.blood has the
// same rules for the desktop and bin/play. The runtime knows one level only.
import {CARRY,Game,MAGIC,readPayload,WON} from './host.js';

export const MAX_LEVELS=12,MOST=4000000000;
const BOOK=0x314c5850;
function check(ok,message){if(!ok)throw new Error('Parallax play: '+message);}

// The payload of each level, in order. A plain payload is a game with one.
export function split(file){
  check(file instanceof Uint8Array&&file.length>=12&&file.length%4===0,'invalid payload size');
  const view=new DataView(file.buffer,file.byteOffset,file.length),word=i=>view.getUint32(i*4,true);
  if(word(0)===MAGIC)return [file];
  check(word(0)===BOOK&&word(1)===1,'payload is not a version 1 game');
  const count=word(2),out=[];
  check(count>=2&&count<=MAX_LEVELS&&file.length>=12+count*4,'payload is truncated or damaged');
  let at=12+count*4,models='';
  for(let i=0;i<count;i++){
    const size=word(3+i);
    check(size<=file.length-at,'payload is truncated or damaged');
    const bytes=file.subarray(at,at+=size);
    let info;
    try{info=readPayload(bytes);}catch(error){check(false,'level '+(i+1)+': '+error.message.replace('Parallax play: ',''));}
    const same=JSON.stringify(info.extents);
    check(!i||same===models,'level '+(i+1)+' was packed with other models than level 1');
    models=same;out.push(bytes);
  }
  check(at===file.length,'payload is truncated or damaged');
  return out;
}

// Where a run is. The level counts from 1, the sums are about the levels
// before it, and only the rules know what the carried bytes mean.
export const outset=()=>({level:1,ticks:0,score:0,carried:new Uint8Array(CARRY)});
const sum=(a,b)=>Math.min(a+b,MOST);
export const total=(at,game)=>({ticks:sum(at.ticks,game.tick),score:sum(at.score,game.score)});
export const onward=(at,game,carried)=>({level:at.level+1,...total(at,game),carried});

// Can a run have this place? `play.run_error` refuses the same ones.
export function possible({level,ticks,score,carried},count){
  if(![level,ticks,score].every(n=>Number.isInteger(n)&&n>=0)||!(carried instanceof Uint8Array)||carried.length<CARRY)return false;
  const fresh=carried.subarray(0,CARRY).every(b=>b===0);
  // Only level 1 begins with nothing, and before it there is nothing to add up.
  return level>=1&&level<=count&&ticks<=MOST&&score<=MOST&&fresh===(level===1)&&(level>1||!ticks&&!score);
}

// One run through all levels of a file. A file with one level plays as ever.
export class Run{
  #spare=null;#preparing=null;
  // `worlds` has the large world of each level or nothing, in order.
  constructor(open,file,seed=1,worlds=[]){
    this.parts=split(file);const lands=new Map(this.parts.map((part,i)=>[part,worlds[i]]).filter(([,w])=>w));this.count=this.parts.length;this.at=outset();
    this.several=this.count>1;
    this.game=new Game(open,this.parts[0],seed,this.several?this.at.carried:null,lands);
    // One level with points is enough to show a score in all of them.
    this.points=this.game.points;
    if(!this.several)return;
    // Find a level the rules refuse now, and not after an hour of play.
    this.#spare=new Game(open,this.parts[0],seed,this.at.carried,lands);
    this.parts.forEach((part,i)=>{
      if(this.game.ownCode){
        check(this.#spare.accepts(part),'the rules rejected level '+(i+1));
        return;
      }
      try{this.#spare.enter(part,this.at.carried,seed);}catch{check(false,'the rules rejected level '+(i+1));}
      this.points||=this.#spare.points;
    });
  }
  get total(){return total(this.at,this.game);}
  // The save of this moment.
  #record(at,game){
    // A trapped rules instance has no state to back up on the way to
    // a known-good checkpoint. Game.enter opens a fresh instance for it.
    if(!game.available||(game.ownCode&&game.waiting))return null;
    const record={...at,state:game.save()};
    if(this.several&&game.ownCode)record.code=true;
    return record;
  }
  get record(){return this.#record(this.at,this.game);}
  #go(seed=this.game.seed){
    this.#preparing=null;
    if(this.several)this.game.enter(this.parts[this.at.level-1],this.at.carried,seed,this.at.level);else this.game.restart(seed);
    return this;
  }
  start(seed){this.at=outset();return this.#go(seed);}
  // The current level again, as it was entered.
  again(){return this.#go();}
  #won(){
    check(this.game.status===WON&&this.at.level<this.count,'there is no next level yet');
    return onward(this.at,this.game,this.game.carry());
  }
  next(){this.at=this.#won();return this.#go();}
  // The save at the start of the next level, while the won one is still shown.
  ahead(){
    if(!this.#preparing){
      const at=this.#won();
      this.#spare.enter(this.parts[at.level-1],at.carried,this.game.seed,at.level);
      this.#preparing=at;
    }
    if(!this.#spare.stand())return null;
    return this.#record(this.#preparing,this.#spare);
  }
  // Go on from a save without executing begin or awarding entry points again.
  load(record){
    if(!record||!(record.state instanceof Uint8Array))return false;
    if(!this.several)return this.game.load(record.state);
    if(!!record.code!==this.game.ownCode||!possible(record,this.count))return false;
    const before=this.record,old=this.at;
    const open=({state,level,score,ticks,carried})=>{
      const success=this.game.enter(this.parts[level-1],carried,this.game.seed,level,state);
      if(success){this.at={level,score,ticks,carried:this.game.carried};this.#preparing=null;}
      return success;
    };
    try{if(open(record))return true;}catch{/* carried bytes the rules refuse */}
    if(before)open(before);else{this.at=old;this.#go();}
    return false;
  }
  dispose(){this.game.dispose();this.#spare?.dispose();}
}

// A moment inside a run: "2-600", "2-card", "title" or "end".
export function moment(at,count){
  if(at==='title'||at==='end')return {at};
  const [,level,rest]=/^([1-9]\d?)-(card|0|[1-9]\d{0,6})$/.exec(at)??[];
  if(!level)throw new Error('seek takes LEVEL-TICK such as "2-600", "2-card", "title" or "end"');
  if(level>count)throw new Error('There is no level '+level+'. This game has '+count);
  if(rest==='card'&&+level===count)throw new Error('Level '+count+' is the last one and has no card. Use "end"');
  return rest==='card'?{at,level:+level,card:true}:{at,level:+level,tick:+rest};
}
