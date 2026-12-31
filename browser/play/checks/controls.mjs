// The keys a person chooses, the words of the menus and the captions, without a page.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {ACTION,DASH,JUMP} from '../host.js';
import {ATTACK,BACK,BAG,Binding,Captions,DASHING,FORWARD,LEFT,MAIN,cueWord,keyFree,padName,readControls,soundWords} from '../controls.js';
import {DEFAULTS,WORDS,filled,ownWord} from '../words.js';

const store=(text)=>{const all=new Map(text===undefined?[]:[['parallax.play.controls',text]]);return {all,getItem:k=>all.get(k)??null,setItem:(k,v)=>all.set(k,v)};};
{
  const kept=store(),b=new Binding(()=>kept);
  assert.equal(b.line,'1 KeyW KeyA KeyS KeyD Space ShiftLeft KeyE KeyB 0 1 2 3 0');
  assert.equal(b.ways,'WASD');assert.equal(b.label(MAIN),'Space');assert.equal(b.label(DASHING),'Shift');
  assert.equal(b.bit('Space',JUMP),JUMP);assert.equal(b.bit('ShiftRight',JUMP),DASH);assert.equal(b.bit('KeyJ',JUMP),ACTION);assert.equal(b.bit('KeyW',JUMP),0);
  // Attack takes the key of jump, and jump gets E. J no longer attacks.
  assert.ok(b.takeKey(ATTACK,'Space'));assert.equal(b.keys[MAIN],'KeyE');
  assert.equal(b.bit('Space',JUMP),ACTION);assert.equal(b.bit('KeyE',JUMP),JUMP);assert.equal(b.bit('KeyJ',JUMP),0);
  for(const code of ['Escape','Enter','Tab','ArrowUp','KeyP','KeyM','KeyR','KeyF','F5','ControlLeft','MetaLeft','','Unidentified']){assert.equal(keyFree(code),false,code);assert.equal(b.takeKey(MAIN,code),false,code);}
  assert.ok(b.takePad(MAIN,2));assert.deepEqual(b.pads,[2,1,0,3]);assert.equal(b.takePad(FORWARD,2),false);assert.equal(b.takePad(BAG,9),false);assert.equal(padName(4),'LB');
  // Another page reads what was kept.
  const again=new Binding(()=>kept);
  assert.equal(again.line,b.line);again.layout=new Map([['KeyW','z']]);assert.equal(again.ways,'ZASD');
  assert.ok(again.takeKey(FORWARD,'ArrowUp')===false&&again.takeKey(FORWARD,'Numpad8'));assert.equal(again.ways,'Num 8 A S D');
  again.usual();assert.equal(again.line,new Binding(()=>store()).line);
}
// A strange text or a page without storage changes nothing.
for(const text of ['','1','x','1 KeyW KeyA KeyS KeyD Space ShiftLeft KeyE KeyE 0 1 2 3 0','1 KeyW KeyA KeyS KeyD Escape ShiftLeft KeyE KeyB 0 1 2 3 0','1 KeyW KeyA KeyS KeyD Space ShiftLeft KeyE KeyB 0 1 2 2 0','1 KeyW KeyA KeyS KeyD Space ShiftLeft KeyE KeyB 0 1 2 9 0','1 KeyW KeyA KeyS KeyD Space ShiftLeft KeyE KeyB 0 1 2 3 2']){
  assert.equal(readControls(text),null,text);assert.equal(new Binding(()=>store(text)).keys[0],'KeyW');
}
{const b=new Binding(()=>{throw Error('forbidden');});assert.ok(b.takeKey(LEFT,'KeyQ'));assert.equal(b.keys[LEFT],'KeyQ');assert.equal(b.keys[BACK],'KeyS');}

// Words: the same list as in Blood, in the same order, and the same rule for blanks.
{
  const blood=readFileSync(new URL('../../../play/menu_words.blood',import.meta.url),'utf8');
  const list=name=>[...blood.match(new RegExp(name+':\\[str;\\d+\\] = \\[([^\\]]*)\\]'))[1].matchAll(/"([^"]*)"/g)].map(m=>m[1]);
  assert.deepEqual(WORDS,list('MENU_NAMES'));const english=list('MENU_DEFAULTS');
  for(const [name,word] of Object.entries(DEFAULTS))assert.equal(word,english[WORDS.indexOf(name)],name);
  const texts=pairs=>{const t=[];for(const [i,w] of pairs)t[i]=w;return t;};
  const first=texts([[100,'Los'],[101,'Mulai'],[102,'Weiter']]),level=texts([[100,' Auf ']]);
  assert.equal(ownWord(level,first,'start',false),'Auf');assert.equal(ownWord(level,first,'start',true),'Auf');assert.equal(ownWord([],first,'start',true),'Mulai');
  assert.equal(ownWord(undefined,first,'continue',true),'Weiter');assert.equal(ownWord([],[],'paused',true),'');
  assert.equal(filled('Level # of #',2,7),'Level 2 of 7');assert.equal(filled('Noch',3),'Noch 3');assert.equal(filled('Level #',2,7),'Level 2');
}

// Captions: three at most, the same again only stays, and all go after 300 ticks.
{
  const node={children:[],replaceChildren(...n){this.children=n;}};
  globalThis.document={createElement:()=>({textContent:'',className:''})};
  const c=new Captions(node),lines=()=>node.children.map(n=>(n.className||'-')+' '+n.textContent).join();
  c.hear('Door',0,10);c.hear('Hit',.5,20);c.draw(20);assert.equal(lines(),'- Door,right Hit');
  c.hear('Hit',-.5,100);c.hear('Key',0,110);c.hear('Push',0,120);c.hear('',0,120);c.draw(120);assert.equal(lines(),'left Hit,- Key,- Push');
  c.draw(399);assert.equal(lines(),'left Hit,- Key,- Push');c.draw(400);assert.equal(lines(),'- Key,- Push');
  c.draw(5);assert.equal(lines(),'','an earlier tick is another run');
  assert.equal(cueWord(3,false),'');assert.equal(cueWord(3,true),'heard_hit');assert.equal(cueWord(8,true),'');assert.equal(cueWord(25,false),'heard_thunder');assert.equal(cueWord(20,false),'');
  assert.equal(soundWords('sounds/Old_bell-2.wav'),'Old bell 2');assert.equal(soundWords(undefined),'');
  assert.equal(soundWords('sounds/old_door_0123456789abcdef.wav'),'old door');assert.equal(soundWords('sounds/facade_deed.wav'),'facade deed');
}
console.log('PASS chosen keys, menu words and captions');
