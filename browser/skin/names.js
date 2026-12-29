// Match a file's clip names to the runtime's animation states. The desktop
// does the same in assets/names.blood. Change both together.
export const states=['idle','move','dash','hurt','cheer','attack','jump','die','run'];
const RUN=8;
// Best word first.
const words=[
  'idle breathe breathing stand standing rest wait waiting float hover survey stay look',
  'walk walking move moving trot locomotion jog jogging run running fly flying swim swimming crawl hop march patrol',
  'dash dodge roll sprint charge slide boost burst evade',
  'hurt hit damage damaged flinch react reaction pain stagger recoil impact',
  'cheer victory win celebrate celebration celebrating dance dancing happy excited joy wave waving yes taunt',
  'attack punch slash swing bite strike melee lunge shoot shot kick stab cast headbutt claw peck throw fire',
  'jump jumping leap fall falling air',
  'die death dead dying defeat defeated knockout ko faint collapse',
  'run running gallop sprint jog jogging'
].map(list=>list.split(' '));
// Transitions, half poses and one-sided steps. Used only if nothing else fits.
const partial=new Set(('back backward backwards left right start stop end to turn strafe crouch crouched crouching sneak additive '+
  'upper lower land landing up in out tpose apose').split(' '));

// "Armature|WalkCycle_02" gives walk, cycle. Digits only number the variants.
// Blender ends some names with the layer, as in "Armature|walking_man|baselayer".
function tokens(name){
  name=name.replace(/\|base[ _]?layer$/i,'');
  const own=name.slice(Math.max(name.lastIndexOf('|'),name.lastIndexOf(':'))+1);
  return (own.replace(/([a-z])([A-Z])/g,'$1 $2').match(/[A-Za-z]+/g)??[]).map(w=>w.toLowerCase());
}
function rank(state,token){
  const list=words[state],exact=list.indexOf(token);
  if(exact>=0)return exact*4;
  const start=list.findIndex(w=>w.length>=4&&token.startsWith(w));
  return start<0?null:start*4+50;
}
// Lower is better. Null when no word of the name suits the state.
function score(state,list){
  let best=1000,extra=0;
  for(const token of list){
    const r=rank(state,token);
    if(r!==null){best=Math.min(best,r);continue;}
    extra++;
    if(partial.has(token)){extra+=40;continue;}
    for(let other=0;other<RUN;other++){
      if(other===state||state===RUN&&other===1)continue;
      const q=rank(other,token);
      if(q!==null&&q<50){extra+=60;break;}
    }
  }
  return best===1000?null:best+extra;
}
/** Clip index for each state, or -1. An absent state gets the importer's fallback. */
export function matchClips(names){
  const split=names.map(tokens);
  const out=states.map((_,state)=>{
    let best=160,found=-1;
    split.forEach((list,i)=>{const s=score(state,list);if(s!==null&&s<best){best=s;found=i;}});
    return found;
  });
  // A lone unnamed take ("mixamo.com", "Take 001") is what the character does.
  if(names.length===1&&out.every(i=>i<0))out[0]=0;
  return out;
}
