// Menus and the heads-up display. Text only changes when its value changes,
// and every animated value comes from game ticks, so frames can be repeated.
import {rgb} from '../engine/scene.js';
import {abilities} from './input.js';
import {Shop} from './shop.js';
import {Captions,ControlsPage,ATTACK,BACK,BAG,DASHING,FORWARD,LEFT,MAIN,RIGHT} from './controls.js';
import {DEFAULTS,filled,ownWord} from './words.js';
import {HIDDEN,PLAYING,GATE_READY,GATE_COLLECT,GATE_NOTICE} from './host.js';

const $=id=>document.getElementById(id);
const padHere=()=>{try{return [...navigator.getGamepads()].some(p=>p?.connected);}catch{return false;}};
const touchGuidance=()=>document.body.dataset.touch==='1'&&!document.body.dataset.keyboard;
// During the brief impact animation the clock is already stopped. Only
// a message deliberately authored on that last tick is still current.
export function finalHint(g){
  return g.status!==PLAYING?(g.message&&g.messageTick===g.tick?'last':'clear'):'live';
}
export function openingHint(words,touch){return (touch&&words.touchHint)||words.hint;}
// Never infer controls from a creator's prose. Exports tag exact stock help only.
export function helpText(words,touch,control,actions){
  if(!touch||!words.starterControls)return words.how||words.goal||'Reach the goal.';
  const move=control===2?'Drag left or right to steer.':control===1?'Drag left or right to move.':'Drag the stick to move.';
  const names=actions.map(([,,label])=>label);
  return names.length?move+' Tap '+names.join(' or ')+'.':move;
}
// Only a short override of the objective. The authored text stays intact.
export function gateLabel(g,noun,open,say=(name,word)=>word){
  const shut=say('gate_closed','Gate closed'),free=say('gate_open','Gate open');
  if(!(g.gate>=GATE_NOTICE))return '';
  if(g.gate&GATE_READY)return open?free+' · '+open:free;
  if(!(g.gate&GATE_COLLECT))return shut;
  if(g.requiredLeft>1&&noun)return shut+' · '+filled(say('time_left','# left'),g.requiredLeft+' '+noun);
  return shut+' · '+g.collected+' of '+g.total;
}
const linear=c=>.2126*c[0]+.7152*c[1]+.0722*c[2];
const hex=n=>'#'+(n>>>0&0xffffff).toString(16).padStart(6,'0');
const channels=n=>[n>>16&255,n>>8&255,n&255];
const contrast=(a,b)=>(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
// The desktop player prints the same text: whole seconds left, rounded up, and
// on the result screen tenths, rounded down. Both count ticks, never real time.
const minutes=s=>Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
export const countdown=ticks=>minutes(Math.ceil(ticks/120));
const TOP=9;
// The streak before this frame's gains. At the top it no longer counts up.
export const streakBefore=(last,now,gains)=>now>=TOP?Math.max(now-gains,Math.min(last,TOP)):Math.max(0,now-gains);
export const result=ticks=>minutes(Math.floor(ticks/120))+'.'+Math.floor(ticks/12)%10;
// Projected points are in canvas fractions. Keep the feedback in CSS
// pixels so a render-resolution change cannot move it into the HUD.
export function gainPosition(q,age,w,h,width,height,avoid,calm){
  const x=q.x*w,y=q.y*h-Math.min(72,Math.max(36,h*.1));
  const scale=calm?1:1+.12*Math.max(0,1-age*8);
  const dx=width*scale*.5+8,dy=height*scale*.5+8;
  const visible=q.visible&&x>=dx&&y>=dy&&x+dx<=w&&y+dy<=h&&
    !avoid.some(r=>r.width&&r.height&&x+dx>r.left&&x-dx<r.right&&y+dy>r.top&&y-dy<r.bottom);
  return {x,y,scale,visible};
}
const number=n=>n.toLocaleString('en-US');
// Points earned after reaching the target are part of this level's score.
export const goalTally=(have,need,score)=>number(score?have:Math.min(have,need))+' / '+number(need);

// Panels take the hue of the sky but stay dark enough for white text.
function theme(settings){
  const root=document.documentElement.style,a=channels(settings.accent),sky=channels(settings.sky_top);
  const level=linear(rgb(settings.accent)),peak=Math.max(...sky,1),deep=sky.map(v=>Math.round(8+v/peak*24));
  root.setProperty('--accent',hex(settings.accent));
  root.setProperty('--on-accent',contrast(level,0)>contrast(level,1)?'#080b14':'#ffffff');
  root.setProperty('--deep',deep.join());
  // The accent as text on a dark panel, lightened until it is readable.
  let glow=a,k=0;
  while(contrast(linear(rgb(glow[0]<<16|glow[1]<<8|glow[2])),.012)<7&&k<1){k+=.08;glow=a.map(v=>Math.round(v+(255-v)*k));}
  root.setProperty('--glow','rgb('+glow.join()+')');
  document.querySelector('meta[name=theme-color]').content='rgb('+deep.join()+')';
}
// One line for a short title, two balanced lines for a longer one.
function headline(text){
  const words=text.split(/\s+/);let cut=0,best=1e9;
  for(let i=1;i<words.length;i++){const d=Math.max(words.slice(0,i).join(' ').length,words.slice(i).join(' ').length);if(d<best){best=d;cut=i;}}
  return cut?[words.slice(0,cut).join(' '),words.slice(cut).join(' ')]:[text];
}

// Words for a goal the author left out. The desktop says the same.
export function goals(s){
  return [s.win&1&&'Collect everything',s.win&4&&'Defeat every enemy',s.win&8&&'Score '+s.target_score,s.win&2&&'Reach the goal',
    s.time_wins&&s.time_limit&&'Survive'].filter(Boolean).join(', then ');
}

// Best score, wins and best time in the words of the desktop. `broken` names
// what this run has set. What does not exist yet is left out.
export function records({best,wins,bestTime},broken={},say=(name,word)=>word){
  return [best&&[(broken.best?say('new_best','New best'):say('best','Best'))+' '+number(best),broken.best],wins&&[number(wins)+' '+(wins===1?say('win','win'):say('wins','wins'))],
    bestTime&&[(broken.time?say('new_best_time','New best time'):say('best_time','Best time'))+' '+result(bestTime),broken.time]].filter(Boolean).map(([words,fresh])=>[words,!!fresh]);
}

// The title as large as the page allows.
function enlarge(lines){
  const w=innerWidth,h=innerHeight,tall=w<=h,longest=Math.max(...lines.map(l=>l.length));
  // Anton is about 0.46 em wide per capital. A font of the game brings its own width.
  const room=tall?w-36:Math.min(w*.46,640),wide=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--wide'))||.475,
    size=Math.min(room/(longest*wide),h*(tall?.115:h<480?.2:.19),150);
  document.documentElement.style.setProperty('--title',Math.max(30,size).toFixed(1)+'px');
}
// The name of the game, from its first level, on the title and the tab.
// Read a translated line when present. Untranslated lines keep the original.
const lineAt=(texts,i,other)=>((other&&texts?.[50+i]?.trim())||texts?.[i]?.trim()||'');
export function entitle(project,alternate=false){
  const name=lineAt((project.levels??[project])[0].texts,0,alternate)||project.name,lines=headline(name);
  document.title=name;
  $('title').replaceChildren(...lines.map(line=>{const e=document.createElement('span');e.textContent=line;return e;}));
  enlarge(lines);
  return {name,lines};
}

export class UI{
  constructor(project,game,points,actions){
    this.game=game;this.points=points;this.actions=actions;this.cache=new Map();this.mode='boot';this.popups=[];this.streak=0;this.told='';this.known=new Set();
    // The name of the game and its first goal come from level 1.
    this.stages=project.levels??[project];this.alternate=false;this.binding=actions.binding;
    this.saveNotice=$('lost').textContent;
    this.captions=new Captions($('captions'));
    Object.assign(this,entitle(project));this.level(1);
    for(let i=0;i<8;i++){const b=document.createElement('b');$('notes').append(b);this.popups.push({node:b,x:0,y:0,z:0,at:-1e9});}
    this.link={start:actions.start,continue:actions.resumeSave,how:actions.help,resume:actions.accept,again:actions.again,home:actions.home,pause:actions.pause,sound:actions.mute,enter:actions.enter,bag:actions.bag,titleControls:actions.controls,pauseControls:actions.controls};
    for(const id in this.link)$(id).addEventListener('click',()=>{$(id).blur();this.link[id]();});
    const translate=()=>{
      this.alternate=!this.alternate;
      Object.assign(this,entitle(project,this.alternate));
      this.level(this.number,this.base);
      if(this.mode==='shop')this.wares(this.choicePlace);
      else{
        this.#languages();
        if(this.mode==='paused')this.#card('paused',this.pausedFacts);
        if(this.recorded)this.record(...this.recorded);
        actions.tick();
      }
    };
    // A touch on a keyboard-guided card can shorten the hint list. Wait
    // until the click has reached its target before moving the controls.
    $('card').addEventListener('click',()=>{if(touchGuidance())this.guidance();});
    $('titleLanguage').addEventListener('click',translate);
    $('pauseLanguage').addEventListener('click',translate);
    this.controls=new ControlsPage($('controls'),this.binding,{say:(name,word)=>this.say(name,word),done:actions.settled,tick:actions.tick,
      rows:()=>this.#actions(),changed:()=>{this.captions.clear();this.#names();}});
    this.binding.learn().then(()=>{this.#names();if(this.mode==='controls')this.controls.show();else this.guidance();});
    this.shop=new Shop($('shop'),{take:actions.buy,close:actions.leave,tick:actions.tick,translate});
    // Centre the task in the available space on compact displays. The width
    // can change mid-game with the number of hearts, keys and score digits.
    const panels=new ResizeObserver(()=>{
      // Keep messages in the gap at the bottom of landscape touch screens.
      // Use the resting stick position so they don't chase a moving thumb.
      const stick=$('stick'),pads=$('pads').getBoundingClientRect(),toast=$('toast');
      if(!stick.dataset.held){
        const start=stick.getBoundingClientRect().right,room=Math.floor(pads.left-start-24);
        toast.classList.toggle('between',start>0&&room>=180);
        toast.style.setProperty('--gap',Math.max(0,room)+'px');
        toast.style.setProperty('--centre',(start+pads.left)*.5+'px');
      }
      const left=$('vitals').getBoundingClientRect(),right=$('figures').getBoundingClientRect();
      const corner=$('corner').getBoundingClientRect(),edge=right.width?right.left:corner.left;
      if(!left.height||!edge)return;
      // Leave the clock a gap even after earning another heart on a phone.
      $('vitals').style.setProperty('--room',Math.max(44,Math.floor(edge-left.left-6))+'px');
      const goal=$('objective'),gap=Math.floor(edge-left.right-24);
      goal.style.setProperty('--vitals',Math.ceil(Math.max(left.height,right.height,corner.height))+'px');
      goal.style.setProperty('--gap',Math.max(150,gap)+'px');
      goal.style.setProperty('--centre',(left.right+edge)*.5+'px');
      goal.classList.toggle('below',gap<150);
      goal.classList.toggle('compact',Math.min(innerWidth*.4,440)*.5+12>Math.min(innerWidth*.5-left.right,edge-innerWidth*.5));
    });
    for(const node of [document.body,$('vitals'),$('figures'),$('corner'),$('pads'),$('stick')])panels.observe(node);
    this.fit();
  }
  // A menu word of this level or of the first one, else the page's own.
  say(name,word=DEFAULTS[name]??''){return ownWord(this.stageTexts,this.stages[0].texts,name,this.alternate)||word;}
  // Words that stay on the page, and the keys on the buttons in play.
  #names(){
    const put=(id,name,word)=>{$(id).firstElementChild.textContent=this.say(name,word);};
    put('continue','continue','Continue');put('how','how_to_play','How to play');
    for(const id of ['titleControls','pauseControls'])$(id).textContent=this.say('controls','Controls');
    $('enter').firstElementChild.textContent=this.binding.label(ATTACK);
    $('bag').title=this.#traders[1]+' ('+this.binding.label(BAG)+')';
    $('pause').title=this.say('pause','Pause')+' (Esc)';$('pause').setAttribute('aria-label',this.say('pause','Pause'));
    $('sound').title=this.say('sound','Sound')+' (M)';
  }
  // The actions of this game for the page of the controls.
  #actions(){
    // A phone alone has no keys to choose, only the captions.
    if(touchGuidance()&&!padHere())return [];
    const {jump,dash,action}=this.can,line=this.settings.control!==0,say=(name,word)=>this.say(name,word);
    return [...line?[]:[[FORWARD,say('forward','Forward')],[BACK,say('back','Backward')]],[LEFT,say('left','Left')],[RIGHT,say('right','Right')],
      ...jump||dash||action?[[MAIN,jump?say('jump','Jump'):dash?say('dash','Dash'):say('attack','Attack')]]:[],
      ...jump&&dash?[[DASHING,say('dash','Dash')]]:[],
      ...action&&(jump||dash)||this.offers?[[ATTACK,action?say('attack','Attack'):say('use','Use')]]:[],...this.game.bag?[[BAG,this.#traders[1]]]:[]];
  }
  // Everything that belongs to one level. `base` is the score of those before.
  level(number,base=0){
    const {game}=this,stage=this.stages[number-1],s=game.settings,t=i=>lineAt(stage.texts,i,this.alternate);
    this.number=number;this.stageTexts=stage.texts??[];
    this.base=base;this.learn(s);$('aim').hidden=s.camera!==4;
    this.place=this.stages.length>1?filled(this.say('level','Level # of #'),number,this.stages.length):'';
    this.offers=[...game.info.components.values()].some(c=>c.role===15);this.called=(stage.name??'').trim();
    this.after=(this.stages[number]?.name??'').trim();
    this.words={title:this.name,goal:t(1)||goals(s),hint:t(2),touchHint:t(34),cheer:t(3),win:t(3)||'You win',lose:t(4)||'Game over',how:t(5),starterControls:stage.starterControls===true,open:t(33),say:Array.from({length:50},(_,i)=>t(i))};
    game.lines?.(this.words.say);
    if(number===1)$('tagline').textContent=game.guidance(this.words.goal)||'Ready when you are.';
    theme(s);
    // A game that never gives points has no score to show.
    $('score').hidden=!this.points;$('figures').hidden=!this.points&&!s.time_limit;
    this.main={collect:s.win&1,goal:s.win&2,defeat:s.win&4,score:s.win&8};
    // One bar for every goal that can be counted. The corner shows the points
    // of the whole run, so a bar about points says that it means this level.
    this.bars=[this.main.collect&&[this.say('collected','Collected'),()=>game.collected,()=>game.total],this.main.defeat&&[this.say('defeated','Defeated'),()=>game.defeated,()=>game.enemies],
      this.main.score&&[this.say('score',this.place?'This level':'Score'),()=>game.score,()=>s.target_score,true]].filter(Boolean);
    // Text 32 names the counters on screen in turn, with commas. An empty name keeps the word.
    const own=t(32).split(',').map(n=>n.trim());
    this.gateNoun=new TextEncoder().encode(own[0]).length<=18?own[0]:'';
    this.bars.forEach((bar,i)=>{bar[0]=own[i]||bar[0];});
    $('progress').classList.toggle('many',this.bars.length>1||!!t(32)||!!this.place&&!!this.main.score);
    $('progress').innerHTML=this.bars.map((_,i)=>'<div id="row'+i+'"><i id="bar'+i+'"></i><span></span><b id="tally'+i+'"></b></div>').join('');
    this.bars.forEach(([name],i)=>{$('row'+i).querySelector('span').textContent=name;});
    this.values=new Map();
    for(const c of game.info.components.values())if(c.value>0&&(c.role===2||c.role===5))this.values.set(c.id,c.value);
    // The page still shows the last level, so write every value again.
    this.cache.clear();$('clock').textContent='';
    this.itemLabels=Array.from({length:4},(_,i)=>t(37+i)||'ABCD'[i]);
    this.itemMask=0;$('inventory').replaceChildren();
    this.#traders=[t(41)||'Shop',t(42)||'Bag'];
    $('enter').lastElementChild.textContent=this.#traders[0];
    $('bag').setAttribute('aria-label',this.#traders[1]);this.#names();
  }
  // What the player can do now, as [icon, key, words].
  #moves(){
    const {attack}=this.settings,c=this.can,key=i=>this.binding.label(i);
    return [c.jump&&['#i-jump',key(MAIN),this.say('jump',attack===4?'Jump and stomp':'Jump')],
      c.dash&&['#i-dash',c.main===1?key(MAIN)+' or '+key(DASHING):key(DASHING),this.say('dash',attack===1?'Dash and attack':'Dash')],
      c.action&&['#i-act',(c.main===2?key(MAIN)+', ':'')+key(ATTACK)+' or click',this.say('attack',attack===2?'Fire':'Strike')]].filter(Boolean);
  }
  // Rules can change the player's numbers. With `news` it happened just now, so
  // show it: the button and the new hearts pop in, and a line names the key the
  // first time. `known` holds the words this run has seen.
  learn(s,news=false){
    const before=news?this.#moves():[],hearts=this.settings?.health??0;
    this.settings=s;this.can=abilities(s);
    const now=this.#moves(),pop=n=>{n.classList.remove('new');if(news){void n.getBoundingClientRect();n.classList.add('new');}};
    for(const [id,on,bit] of [['jump',this.can.jump,4],['dash',this.can.dash,1],['act',this.can.action,2]]){
      if(on&&($(id).hidden||!news))pop($(id));
      $(id).hidden=!on;$(id).classList.toggle('main',bit===this.can.main);
    }
    if(s.health!==hearts||!this.icons){
      this.hearts=s.health<=8;$('hearts').classList.toggle('count',!this.hearts);
      $('hearts').innerHTML=this.hearts?'<svg><use href="#i-heart"/></svg>'.repeat(s.health):'<svg><use href="#i-heart"/></svg><span></span>';
      this.icons=[...$('hearts').querySelectorAll('svg')];
      this.icons.slice(this.hearts?hearts:0).forEach(pop);
      this.cache.delete('health');
    }
    if(!news)this.lesson=null;
    else if(now.some(m=>!this.known.has(m[2]))){
      // Space may have moved to the new ability, so name every key that changed.
      const lines=now.filter(m=>!this.known.has(m[2])||before.some(b=>b[2]===m[2]&&b[1]!==m[1]));
      this.lesson={at:this.game.tick,lines};
    }
    for(const m of now)this.known.add(m[2]);
  }
  text(id,value){if(this.cache.get(id)!==value){this.cache.set(id,value);$(id).textContent=value;}}
  style(id,name,value){const k=id+name;if(this.cache.get(k)!==value){this.cache.set(k,value);$(id).style[name]=value;}}
  toggle(id,name,on){const k=id+'.'+name;if(this.cache.get(k)!==on){this.cache.set(k,on);$(id).classList.toggle(name,on);}}
  // Keep the focused action reachable after a resize or a change of scene.
  // Leave help at its first line so the player can read the instructions.
  #reveal(){
    if(this.mode!=='menu'&&this.mode!=='paused')return;
    const screen=$(this.mode==='menu'?'menu':'card'),on=document.activeElement;
    if(screen.scrollHeight>screen.clientHeight&&screen.contains(on))on.scrollIntoView({block:'nearest'});
  }
  fit(){enlarge(this.lines);this.#reveal();}
  // Replay only. Map the CSS boxes of the game's panels to pixel centres
  // in the draw buffer. A box can include a rounded or transparent corner.
  panelsAt(canvas,{x,y,width,height}){
    const frame=canvas.getBoundingClientRect(),boxes=[];
    if(!(frame.width>0&&frame.height>0))throw Error('The game view is hidden. Show it and seek again.');
    const bound=(v,start,span,n)=>Math.max(0,Math.min(n,Math.ceil((v-start)*n/span-.5)));
    const X=v=>bound(v,frame.left,frame.width,width),Y=v=>bound(v,frame.top,frame.height,height);
    const add=(key,id=key)=>{
      const node=$(key),r=node.getBoundingClientRect();
      const left=X(r.left),top=Y(r.top),right=X(r.right),bottom=Y(r.bottom);
      if(x<left||x>=right||y<top||y>=bottom)return;
      for(let el=node;el;el=el.parentElement){
        const s=getComputedStyle(el);
        if(s.visibility!=='visible'||Number(s.opacity)===0)return;
      }
      boxes.push({id,left,top,right,bottom});
    };
    add('vitals','health');add('objective','goal');add('inventory');
    add('figures','score_time');add('combo');add('aim');add('arrow');
    add('toast','message');add('lesson','hint');
    for(const key of ['bag','sound','pause','stick','act','dash','jump','enter','menu','card','shop'])add(key);
    return boxes;
  }
  // Use the very same destination label as an in-world choice. Drawing
  // the title or pause menu does not require a shop, a bag or a purchase.
  #languages(){
    const button=$(this.mode==='menu'?'titleLanguage':'pauseLanguage');
    const other=this.stageTexts.length>50?this.game.choicePage(0,this.stageTexts.slice(0,100),this.alternate)?.other:'';
    button.hidden=!other;
    button.textContent=other??'';
  }
  show(mode,facts){
    this.mode=mode;document.body.dataset.mode=mode;
    const menu=mode==='menu',card=['help','paused','won','lost','stopped','next','ask','broken'].includes(mode);
    $('menu').hidden=!menu;$('card').hidden=!card;$('shop').hidden=mode!=='shop';$('controls').hidden=mode!=='controls';
    if(mode==='controls'){this.controls.open();return;}
    if(mode==='shop'){
      this.choicePlace=facts.place;this.wares(facts.place,true);
      this.shop.restore(facts.focus);
      return;
    }
    this.pausedFacts=mode==='paused'?facts:undefined;
    $('pauseLanguage').hidden=true;$('pauseControls').hidden=mode!=='paused';
    if(menu||mode==='paused')this.#languages();
    if(card)this.#card(mode,facts);
    // Focus the main choice, so Enter, Space and a gamepad work at once.
    if(menu||card){
      $(menu?'menu':'card').scrollTop=0;
      (menu?($('continue').hidden?$('start'):$('continue')):$('resume')).focus({preventScroll:true});
      this.#reveal();
    }else document.activeElement?.blur?.();
  }
  // Back from the controls to the button that led there.
  returned(from){$(from==='paused'?'pauseControls':'titleControls').focus({preventScroll:true});this.#reveal();}
  // The offers as they stand, after opening and after every purchase.
  wares(place,open=false){
    const g=this.game,page=g.choicePage(place,this.stageTexts.slice(0,100),this.alternate);
    const offers=page?.offers??g.offers(place);
    if(open)this.shop.open(offers,page?.heading??this.#traders[place?0:1]);
    const counts=g.inventory,mask=g.inventoryMask;
    this.shop.show(offers,i=>g.guidance(this.words.say[i]??''),this.itemLabels,
      page?.purse??this.itemLabels.map((name,i)=>mask&1<<i?name+' '+counts[i]:'').filter(Boolean).join('   '),page);
  }
  // The title can be different for a free choice and a purchase.
  #traders=['Shop','Bag'];
  #trade(){
    const g=this.game,near=this.mode==='play'?g.shop:0,bag=g.bag;
    if(this.cache.get('near')!==near){
      this.cache.set('near',near);$('enter').hidden=!near;
      if(near)$('enter').lastElementChild.textContent=g.choicePage(near,this.stageTexts.slice(0,100),this.alternate)?.heading??this.#traders[0];
    }
    if(this.cache.get('bag')!==bag){this.cache.set('bag',bag);$('bag').hidden=!bag;}
  }
  #card(mode,facts={}){
    const w=this.words,line=(k,v,best)=>{const d=document.createElement('div'),a=document.createElement('dt'),b=document.createElement('dd');a.textContent=k;b.textContent=v;if(best)d.className='best';d.append(a,b);return d;};
    const set=(eyebrow,heading,copy,button,again)=>{$('eyebrow').textContent=eyebrow;$('heading').textContent=heading;$('copy').textContent=copy;$('copy').hidden=!copy;$('resume').firstElementChild.textContent=button;$('again').hidden=!again;$('again').firstElementChild.textContent=again;};
    const score=v=>this.points?[line(this.say('score','Score'),number(v))]:[];
    const restart=this.place?this.say('restart_level','Restart level'):this.say('restart','Restart'),here=this.place?[this.place,this.called].filter(Boolean).join(': '):'';
    $('facts').replaceChildren();$('keys').replaceChildren();$('mix').replaceChildren();$('home').hidden=mode==='stopped'||mode==='next'||mode==='help'&&!facts.back;
    $('home').firstElementChild.textContent=this.say('main_menu',this.place?'Main menu':'Title screen');$('next').textContent=mode==='next'&&this.after?filled(this.say('next','Next: #'),this.after):'';$('best').replaceChildren();
    if(mode==='help'){
      set(w.title,this.say('how_to_play','How to play'),this.#help(),facts.back?'Back':facts.saved?this.say('continue','Continue'):this.say('start','Play'),'');
      $('home').hidden=!!facts.back;
      this.#controls();
    }
    if(mode==='paused'){set(here||w.title,this.say('paused','Paused'),facts.note||this.game.guidance(w.goal),this.say('resume','Resume'),restart);this.#controls();this.#mix();}
    if(mode==='ask')set(w.title,'Start a new game?','Your run is in level '+facts.level+' of '+this.stages.length+'. A new one replaces it at its first checkpoint or in level 2.','Continue level '+facts.level,'New game');
    if(mode==='stopped')set(w.title,'The picture stopped','The browser took the graphics away. They usually return by themselves in a moment. If not, load the page again.','Load again','');
    if(mode==='broken')set(w.title,'The game stopped',(facts.overBudget?'The game code took too long.':'There is a mistake in '+(facts.own?'the code of this game':'the rules of this game')+'.')+(facts.saved?' Your last save is kept.':''),'Start again','');
    if(mode==='won')set(w.title,w.win,facts.warning||'',this.say('play_again','Play again'),'');
    if(mode==='next'){
      set(this.place,this.called||'Level complete',facts.warning||w.cheer,this.say('next_level','Next level'),'');
      $('facts').append(...score(facts.score),line(this.say('time','Time'),facts.time),...(this.points?[line(this.say('total','Total'),number(facts.total))]:[]));
    }
    // Continue goes back to a checkpoint. Without one, only the start is left.
    if(mode==='lost')set(here||w.title,w.lose,[facts.reason,facts.warning].filter(Boolean).join(' '),facts.go?this.say('continue','Continue')+(facts.left?', '+filled(this.say('time_left','# left'),facts.left):''):this.place?restart:this.say('try_again','Try again'),facts.go?restart:'');
    if(mode==='won'||mode==='lost'){
      $('facts').append(...score(facts.score),line(this.say('elapsed','Elapsed'),facts.time));
      $('best').append(...records(facts.profile,facts.broken,(name,word)=>this.say(name,word)).flatMap(([words,fresh],i)=>{
        const part=document.createElement(fresh?'b':'span');part.textContent=words;return i?[' / ',part]:[part];
      }));
    }
  }
  #help(){return helpText({...this.words,goal:this.game.guidance(this.words.goal)},touchGuidance(),this.settings.control,this.#moves());}
  guidance(){
    // Changing input on a hybrid device should not move focus or restart the menu.
    if(this.mode==='help')$('copy').textContent=this.#help();
    if(this.mode==='help'||this.mode==='paused')this.#controls();
  }
  #controls(){
    const s=this.settings,touch=touchGuidance(),rows=[];
    const add=(k,v)=>rows.push([k,v]);
    add(touch?'Left thumb':(s.control===0?this.binding.ways:this.binding.label(LEFT)+' '+this.binding.label(RIGHT))+' or arrows',this.say('move',s.control===0?'Move':s.control===1?'Move left and right':'Steer'));
    if(s.camera>2)add(touch?'Right side':'Mouse',this.say('look','Look around'));
    for(const [icon,key,words] of this.#moves())add(touch?icon:key,words);
    if(this.game.bag&&!touch)add(this.binding.label(BAG),this.#traders[1]);
    if(!touch){add('Esc',this.say('pause','Pause'));add('R',this.place?this.say('restart_level','Restart level'):this.say('restart','Restart'));}
    $('keys').replaceChildren(...rows.map(([k,v])=>{const li=document.createElement('li'),b=document.createElement('b'),t=document.createElement('span');if(k[0]==='#')b.innerHTML='<svg viewBox="0 0 24 24"><use href="'+k+'"/></svg>';else b.textContent=k;t.textContent=v;li.append(b,t);return li;}));
  }
  record(profile,saved,lost=false,warning=''){
    this.recorded=[profile,saved,lost,warning];
    $('lost').hidden=!lost&&!warning;
    $('lost').textContent=warning||this.saveNotice;
    $('record').textContent=records(profile,{},(name,word)=>this.say(name,word)).map(([words])=>words).join(' / ');
    $('continue').hidden=!saved;$('start').firstElementChild.textContent=saved?this.say('new_game','New game'):this.say('start','Play');
    if(saved)$('saved').textContent=saved;
  }
  sound(on){$('sound').setAttribute('aria-pressed',String(on));$('sound').setAttribute('aria-label',on?this.say('sound_on','Sound on'):this.say('sound_off','Sound off'));}
  // The volumes a game has a use for. Half way sounds half as loud.
  #mix(){
    const {volumes,parts,fade}=this.actions.mix;
    $('mix').replaceChildren(...['Music','Effects','Voices','Ambience'].map((word,i)=>this.say(['music','effects','voices','ambience'][i],word)).flatMap((name,i)=>{
      if(!parts[i])return [];
      const label=document.createElement('label'),words=document.createElement('span'),input=document.createElement('input'),out=document.createElement('output');
      words.textContent=name;Object.assign(input,{type:'range',min:0,max:10,step:1,value:volumes[i]});out.textContent=volumes[i]*10;
      input.addEventListener('input',()=>{volumes[i]=input.valueAsNumber;out.textContent=volumes[i]*10;fade(volumes);if(i===1)this.actions.tick();});
      label.append(words,input,out);return [label];
    }));
  }
  // `side` is a step to the left or right, which turns the volume that is chosen.
  move(delta,side=false){
    const on=document.activeElement;
    if(side&&on?.type==='range'){delta<0?on.stepDown():on.stepUp();on.dispatchEvent(new Event('input'));return;}
    const list=[...document.querySelectorAll('.screen:not([hidden]) :is(#mix input,nav button:not([hidden]))')];
    if(!list.length)return;
    const at=list.indexOf(document.activeElement);
    list[at<0?0:(at+delta+list.length)%list.length].focus();
    document.activeElement.scrollIntoView?.({block:'nearest'});
    this.actions.tick();
  }
  press(){
    const a=document.activeElement;
    if(a?.closest?.('.screen')&&a.tagName==='BUTTON')a.click();else this.actions.accept();
  }
  // Numbers that rise from where points were earned.
  #worth(e){
    if(e.code!==2&&e.code!==4)return 0;
    const row=this.game.find(e.id);
    return row<0?0:this.values.get(this.game.now.source[row])??0;
  }
  events(){
    const g=this.game;
    let gains=0,n=0;
    for(let i=0;i<g.eventCount;i++)if(this.#worth(g.events[i])>0)gains++;
    // The rules multiply each gain by the streak it reached.
    const from=streakBefore(this.streak,g.streak,gains);
    this.streak=g.streak;
    for(let i=0;i<g.eventCount;i++){
      const e=g.events[i],worth=this.#worth(e);
      if(!worth)continue;
      const value=worth>0&&this.settings.combo?worth*Math.min(TOP,from+ ++n):worth;
      let p=this.popups[0];for(const q of this.popups)if(q.at<p.at)p=q;
      p.at=g.tick;p.x=e.x;p.y=e.y+.5;p.z=e.z;p.node.textContent=(value>0?'+':'')+value;
    }
  }
  resetPopups(){this.streak=0;this.captions.clear();for(const p of this.popups){p.at=-1e9;p.node.style.opacity='0';p.on=false;}}
  // Only slots in this level's rules or carried from an earlier level
  // belong on screen. Preserve a visible zero after spending the last one.
  #items(){
    const g=this.game,mask=g.inventoryMask??0;
    if(mask!==this.itemMask){
      this.itemMask=mask;this.itemNodes=[];
      for(let i=0;i<4;i++)if(mask&(1<<i)){
        const row=document.createElement('span'),label=document.createElement('span'),value=document.createElement('b');
        row.setAttribute('role','listitem');row.dataset.slot='ABCD'[i];
        label.textContent=this.itemLabels[i];
        row.append(label,value);
        this.itemNodes.push({i,row,value});
      }
      $('inventory').replaceChildren(...this.itemNodes.map(item=>item.row));
    }
    if(!mask)return;
    const counts=g.inventory;
    for(const item of this.itemNodes){
      const n=counts[item.i];
      if(item.last===n)continue;
      item.last=n;item.value.textContent=n;item.row.classList.toggle('empty',n===0);
    }
  }
  update(view){
    const g=this.game,s=this.settings,w=innerWidth,h=innerHeight;
    this.#items();this.#trade();this.captions.draw(g.tick);
    if(this.hearts){
      if(this.cache.get('health')!==g.health){this.cache.set('health',g.health);this.icons.forEach((n,i)=>n.classList.toggle('lost',i>=g.health));$('hearts').setAttribute('aria-label','Health '+g.health+' of '+s.health);}
    }else if(this.cache.get('health')!==g.health){this.cache.set('health',g.health);$('hearts').lastElementChild.textContent=g.health;}
    this.toggle('hearts','low',g.health===1&&s.health>1);
    this.text('lives',s.lives>1?'× '+g.lives:'');
    if(this.cache.get('k')!==g.keys){this.cache.set('k',g.keys);$('carried').textContent=g.keys;$('key').setAttribute('aria-label','Keys '+g.keys);this.toggle('key','on',g.keys>0);}
    const shield=Math.ceil(g.shield/120),haste=Math.ceil(g.haste/120);
    if(this.cache.get('p')!==shield*1000+haste){this.cache.set('p',shield*1000+haste);$('powers').textContent=[shield&&this.say('shield','Shield')+' '+shield,haste&&this.say('haste','Haste')+' '+haste].filter(Boolean).join('  ');}
    if(this.cache.get('s')!==g.score){this.cache.set('s',g.score);$('score').textContent=number(this.base+g.score);}
    this.text('combo',s.combo&&g.streak>1?'×'+g.streak:'');
    if(s.time_limit){
      const left=Math.ceil(g.timeLeft/120);
      if(this.cache.get('t')!==left){this.cache.set('t',left);$('clock').textContent=countdown(g.timeLeft);}
      this.toggle('clock','late',left<=10&&!s.time_wins);
    }
    this.#objective();this.#toast();this.#teach();this.#arrow(view,w,h);
    this.style('danger','opacity',Math.min(.85,view.danger*.8).toFixed(2));
    if(this.can.dash){
      const full=Math.max(.01,(s.dash_cooldown||1)/120),k=Math.max(0,Math.min(1,g.cooldown/full));
      this.style('charge','transform','scaleY('+(Math.round(k*30)/30)+')');
    }
    // Read layout once for all live notes, only while points are visible.
    let avoid;
    for(const p of this.popups){
      const age=(g.tick-p.at)/120;
      if(age>.9||age<0){if(p.on){p.on=false;p.node.style.opacity='0';}continue;}
      if(!avoid){
        avoid=['vitals','objective','lesson','figures','corner','pads'].map(id=>$(id).getBoundingClientRect());
        if($('toast').classList.contains('show'))avoid.push($('toast').getBoundingClientRect());
      }
      const q=view.project(p.x,p.y+(view.calm?0:age*1.1),p.z);
      const {x,y,scale,visible}=gainPosition(q,age,w,h,p.node.offsetWidth,p.node.offsetHeight,avoid,view.calm);
      p.on=true;
      p.node.style.opacity=visible?String(Math.min(1,(1-age/.9)*2.2)):'0';
      p.node.style.transform='translate('+x.toFixed(1)+'px,'+y.toFixed(1)+'px) translate(-50%,-50%) scale('+scale.toFixed(2)+')';
    }
  }
  #objective(){
    const g=this.game,m=this.main;let label=g.guidance(this.words.goal),rows=0;
    if(m.goal&&g.goalOpen&&(this.words.open||this.bars.length))label=this.words.open||'Now get to the exit';
    if(this.mode==='play')label=gateLabel(g,this.gateNoun,this.words.open,(name,word)=>this.say(name,word))||label;
    this.text('goal',label);
    for(let i=0;i<this.bars.length;i++){
      const [,done,all,score]=this.bars[i],have=done(),need=all();
      this.style('row'+i,'display',need?'':'none');
      if(!need)continue;
      rows++;
      if(this.cache.get('o'+i)===have*4096+need)continue;
      this.cache.set('o'+i,have*4096+need);
      $('tally'+i).textContent=goalTally(have,need,score);
      $('bar'+i).style.transform='scaleX('+Math.min(1,have/need).toFixed(3)+')';
      $('row'+i).classList.toggle('done',have>=need);
    }
    this.style('progress','display',rows?'':'none');
    this.style('objective','display',label||rows||this.itemMask?'':'none');
  }
  // A sentence of the player itself for the start of a run.
  // Counted in ticks like every line, so a preview shows it at the same moment.
  #teach(){
    const {lesson}=this,on=lesson&&this.game.tick-lesson.at<480?lesson:null,box=$('lesson');
    if(this.cache.get('lesson')===on)return;
    this.cache.set('lesson',on);box.replaceChildren();
    const touch=touchGuidance();
    for(const [icon,key,words] of on?.lines??[]){
      const line=document.createElement('span'),cap=document.createElement('b');
      if(touch)cap.innerHTML='<svg viewBox="0 0 24 24"><use href="'+icon+'"/></svg>';else cap.textContent=key;
      line.append(cap,words);box.append(line);
    }
  }
  tell(words,until=360){this.told=words;this.toldUntil=until;}
  #toast(){
    const g=this.game,age=g.tick-g.messageTick;let words='';
    const hint=finalHint(g);
    if(hint==='clear'){
      this.text('toast','');
      this.toggle('toast','show',false);
      $('toast').hidden=true;
      return;
    }
    $('toast').hidden=false;
    if(hint==='live'&&this.told&&g.tick<this.toldUntil)words=this.told;
    else if(g.message&&age<420)words=g.guidance(this.words.say[g.message]??'');
    else{
      const offer=this.itemMask?g.inventoryShortage:0;
      if(offer)words=this.itemLabels[offer&3]+' · need '+(offer>>>2)+' more';
      else if(g.tick<560&&!g.message)words=openingHint(this.words,touchGuidance());
    }
    if(words)this.text('toast',words);
    this.toggle('toast','show',!!words);
  }
  // Point at the nearest thing that still matters when it is off screen.
  #arrow(view,w,h){
    const g=this.game,t=g.now,s=this.settings,m=this.main;let best=-1,near=1e9;
    if(g.guide!=null){
      if(s.camera!==0&&g.guide)for(let i=0;i<t.count;i++)if(t.id[i]===g.guide&&!(t.flags[i]&HIDDEN)){best=i;break;}
    }else if(s.camera!==0)for(let i=0;i<t.count;i++){
      // Older WebAssembly modules predate the shared Blood objective.
      if(t.flags[i]&HIDDEN)continue;
      const c=g.info.components.get(t.source[i]);
      if(!c||c.flags&24)continue;
      if(!(c.role===2&&m.collect||c.role===5&&m.defeat||c.role===3&&m.goal&&(g.goalOpen||!(m.collect||m.defeat||m.score))||c.role===8))continue;
      const d=(t.x[i]-view.px)**2+(t.z[i]-view.pz)**2;
      if(d<near){near=d;best=i;}
    }
    let alpha=0;
    if(best>=0){
      const q=view.project(t.x[best],t.y[best]+.6,t.z[best]);let x=q.x,y=q.y;
      if(!q.visible){x=1-x;y=1.6;}
      if(x<.03||x>.97||y<.05||y>.95){
        const dx=(x-.5)*w,dy=(y-.5)*h;
        let k=Math.min((w*.5-46)/Math.max(1,Math.abs(dx)),(h*.5-118)/Math.max(1,Math.abs(dy)));
        // A second row of carried items can reach the arrow in landscape.
        // Keep it on its bearing, with enough clearance for the arrowhead.
        if(this.itemMask&&dy<0){
          const r=$('objective').getBoundingClientRect(),cx=w*.5+dx*k;
          if(cx>r.left-20&&cx<r.right+20)k=Math.min(k,(h*.5-r.bottom-21)/-dy);
        }
        if(k>0){
          this.style('arrow','transform','translate('+(w*.5+dx*k).toFixed(0)+'px,'+(h*.5+dy*k).toFixed(0)+'px) rotate('+(Math.atan2(dy,dx)+Math.PI/2).toFixed(2)+'rad)');alpha=.95;
        }
      }
    }
    this.style('arrow','opacity',alpha?String(alpha):'0');
  }
}
