// The keys a person has chosen, and the words that say what is heard. Both
// belong to the person: every game of this site shares them. The desktop
// players keep the same rules in play_controls.blood.
import {ACTION,DASH} from './host.js';

export const FORWARD=0,LEFT=1,BACK=2,RIGHT=3,MAIN=4,DASHING=5,ATTACK=6,BAG=7;
const USUAL=['KeyW','KeyA','KeyS','KeyD','Space','ShiftLeft','KeyE','KeyB'],PADS=[0,1,2,3];
const PAD_NAMES=['A','B','X','Y','LB','RB','LT','RT'];
// Escape, Enter, Tab and the arrows work the menus. P, M, R and F have their own work.
const FREE=/^(Key[A-EG-LNOQS-Z]|Digit\d|Numpad(\d|Add|Subtract|Multiply|Divide|Decimal)|Space|Shift(Left|Right)|Backquote|Minus|Equal|Bracket(Left|Right)|Semicolon|Quote|Backslash|IntlBackslash|IntlRo|IntlYen|Comma|Period|Slash|CapsLock)$/;
export const keyFree=code=>FREE.test(code);
export const padFree=button=>button>=0&&button<PAD_NAMES.length;
export const padName=button=>PAD_NAMES[button]??'';

const SHORT={Space:'Space',ShiftLeft:'Shift',ShiftRight:'Right Shift',CapsLock:'Caps Lock',Backquote:'`',Minus:'-',Equal:'=',BracketLeft:'[',BracketRight:']',
  Semicolon:';',Quote:"'",Backslash:'\\',IntlBackslash:'\\',Comma:',',Period:'.',Slash:'/'};
const STORE='parallax.play.controls';

// A text with eight keys, four pad buttons and whether sounds are written.
// Two actions on one key are no text of ours.
export function readControls(text){
  const parts=typeof text==='string'?text.split(' '):[];
  if(parts.length!==14||parts[0]!=='1')return null;
  const keys=parts.slice(1,9),pads=parts.slice(9,13).map(Number);
  if(!keys.every(keyFree)||new Set(keys).size!==8||!pads.every(b=>Number.isInteger(b)&&padFree(b))||new Set(pads).size!==4||!/^[01]$/.test(parts[13]))return null;
  return {keys,pads,captions:parts[13]==='1'};
}

export class Binding{
  constructor(storage=()=>globalThis.localStorage){
    this.storage=storage;this.keys=[...USUAL];this.pads=[...PADS];this.captions=false;this.layout=null;
    // A page may be forbidden to keep anything. The keys then hold until it closes.
    try{Object.assign(this,readControls(storage().getItem(STORE)));}catch{}
  }
  get line(){return ['1',...this.keys,...this.pads,this.captions?1:0].join(' ');}
  keep(){try{this.storage().setItem(STORE,this.line);}catch{}}
  // Who had the key gets the old one, so no action is ever without.
  takeKey(action,code){
    if(!(action in this.keys)||!keyFree(code))return false;
    const other=this.keys.indexOf(code);
    if(other>=0)this.keys[other]=this.keys[action];
    this.keys[action]=code;this.keep();return true;
  }
  takePad(action,button){
    const at=action-MAIN;
    if(!(at in this.pads)||!padFree(button))return false;
    const other=this.pads.indexOf(button);
    if(other>=0)this.pads[other]=this.pads[at];
    this.pads[at]=button;this.keep();return true;
  }
  usual(){this.keys=[...USUAL];this.pads=[...PADS];this.keep();}
  // Right Shift and J also work as long as nobody changed the key beside them or needs them elsewhere.
  second(action){
    const [usual,other]=action===DASHING?['ShiftLeft','ShiftRight']:['KeyE','KeyJ'];
    return this.keys[action]===usual&&!this.keys.includes(other)?other:'';
  }
  // The bit that a key means in play, 0 for none. `main` is what Space does in this game.
  bit(code,main){
    if(!code)return 0;
    return code===this.keys[MAIN]?main:code===this.keys[DASHING]||code===this.second(DASHING)?DASH:code===this.keys[ATTACK]||code===this.second(ATTACK)?ACTION:0;
  }
  // What this keyboard writes on the key. Not every browser tells.
  label(action){
    const code=this.keys[action];
    return SHORT[code]??(this.layout?.get(code)?.toUpperCase()||code.replace(/^(Key|Digit)/,'').replace(/^Numpad/,'Num '));
  }
  get ways(){
    const names=[FORWARD,LEFT,BACK,RIGHT].map(i=>this.label(i));
    return names.join(names.every(n=>n.length===1)?'':' ');
  }
  async learn(){try{this.layout=await navigator.keyboard?.getLayoutMap?.()??null;}catch{}}
}

// ---- Words for sounds -------------------------------------------------------
const TICKS=300,MOST=3;
const HEARD={3:'hit',4:'defeat',5:'switch',8:'shot',11:'door',12:'checkpoint',13:'key',14:'power',15:'spawn',18:'push',25:'thunder'};
// The word for a built-in sound. One's own steps, shots and swings are no news.
export function cueWord(code,own){
  if(code===3&&!own||code===8&&own)return '';
  return HEARD[code]?'heard_'+HEARD[code]:'';
}
// "sounds/Old_bell.wav" is "Old bell".
// An imported file ends in _ and 16 digits of its content, which nobody wants to read.
export const soundWords=path=>(path??'').split('/').pop().replace(/\.[^.]*$/,'').replace(/_[0-9a-f]{16}$/,'').replace(/[_-]/g,' ').trim();

export class Captions{
  constructor(node){this.node=node;this.lines=[];this.shown='';}
  clear(){this.lines=[];this.draw(0);}
  hear(text,pan,tick){
    if(!text)return;
    const side=pan<-.2?-1:pan>.2?1:0,same=this.lines.find(l=>l.text===text);
    if(same){same.side=side;same.tick=tick;return;}
    this.lines.push({text,side,tick});
    if(this.lines.length>MOST)this.lines.shift();
  }
  draw(tick){
    this.lines=this.lines.filter(l=>tick>=l.tick&&tick-l.tick<TICKS);
    const now=this.lines.map(l=>l.side+l.text).join('\n');
    if(now===this.shown)return;
    this.shown=now;
    this.node.replaceChildren(...this.lines.map(l=>{
      const line=document.createElement('span');line.textContent=l.text;
      if(l.side)line.className=l.side<0?'left':'right';
      return line;
    }));
  }
}

// ---- The page ----------------------------------------------------------------
export class ControlsPage{
  // `rows()` gives [action, words] of this game, `say` a menu word.
  constructor(root,binding,{rows,say,done,tick,changed}){
    const part=name=>root.querySelector('#'+name);
    Object.assign(this,{root,binding,rows,say,done,tick,changed,list:part('binds'),caption:part('bindCaptions'),standard:part('bindStandard'),leave:part('bindDone'),asked:-1,nodes:[]});
    this.caption.addEventListener('click',()=>{binding.captions=!binding.captions;binding.keep();this.ask(-1);this.changed();this.tick();});
    this.standard.addEventListener('click',()=>{binding.usual();this.ask(-1);this.changed();this.tick();});
    this.leave.addEventListener('click',()=>{this.ask(-1);this.done();});
    root.addEventListener('keydown',e=>{
      if(e.key!=='Tab')return;
      const all=[...this.nodes.map(n=>n.node),this.caption,this.standard,this.leave].filter(n=>!n.hidden),last=all.at(-1);
      if(e.shiftKey&&e.target===all[0]){e.preventDefault();last.focus();}
      else if(!e.shiftKey&&e.target===last){e.preventDefault();all[0].focus();}
    });
  }
  open(){
    this.asked=-1;
    this.nodes=this.rows().map(([action])=>{
      const node=document.createElement('button'),parts=['b','strong','em'].map(tag=>document.createElement(tag));
      node.className='bind';node.append(...parts);
      node.addEventListener('click',()=>{this.ask(this.asked===action?-1:action);this.tick();});
      return {action,node,parts};
    });
    this.list.replaceChildren(...this.nodes.map(n=>n.node));this.list.scrollTop=0;this.standard.hidden=!this.nodes.length;
    this.show();
    (this.nodes[0]?.node??this.caption).focus({preventScroll:true});
  }
  ask(action){this.asked=action;this.show();}
  show(){
    const {binding,say}=this,words=new Map(this.rows());
    this.root.querySelector('h2').textContent=say('controls','Controls');
    for(const {action,node,parts} of this.nodes){
      const asks=action===this.asked;
      parts[0].textContent=words.get(action)??'';
      parts[1].textContent=asks?say('press_key','Press a key'):binding.label(action);
      parts[2].textContent=asks||action<MAIN?'':padName(binding.pads[action-MAIN]);
      node.classList.toggle('asks',asks);
    }
    this.caption.textContent=say('captions','Captions')+': '+(binding.captions?say('on','On'):say('off','Off'));
    this.caption.setAttribute('aria-pressed',String(binding.captions));
    this.standard.textContent=say('standard_keys','Standard keys');
    this.leave.textContent=say('done','Done');
  }
  // A key or pad button for the row that asks. True when it was meant for it.
  key(code){
    if(this.asked<0)return false;
    if(code==='Escape'){this.ask(-1);return true;}
    // Some browsers press the button in focus when the Space bar goes up again.
    if(code==='Space')addEventListener('keyup',e=>{if(e.code==='Space')e.preventDefault();},{once:true,capture:true});
    // What cannot be taken leaves the question open. Tab and the arrows still move on.
    if(code==='Tab'||code.startsWith('Arrow')){this.ask(-1);return false;}
    if(this.binding.takeKey(this.asked,code)){this.ask(-1);this.changed();this.tick();}
    return true;
  }
  pad(button){
    if(this.asked<0)return false;
    if(button===9)this.ask(-1);
    else if(this.binding.takePad(this.asked,button)){this.ask(-1);this.changed();this.tick();}
    return true;
  }
}
