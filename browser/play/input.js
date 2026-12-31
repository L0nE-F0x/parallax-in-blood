// Keyboard, gamepad and touch for one player. `poll` fills x, z, held and
// tapped without allocating. Meanings follow PLAY.md "Controls and camera".
import {ACTION,DASH,JUMP,aim} from './host.js';
import {ATTACK,BACK,BAG,Binding,FORWARD,LEFT,RIGHT} from './controls.js';

export function abilities(g){
  const jump=g.jump>0,dash=g.dash_speed>0,action=g.attack===2||g.attack===3;
  return {jump,dash,action,main:jump?JUMP:dash?DASH:ACTION};
}

const REACH=52;
// Without a captured mouse a short click still acts, and a drag looks round.
const STILL=6,CLICK=300;
// A thumb has less room than a mouse: one sweep over half a phone is about half a turn.
const THUMB=3;
export class Input{
  constructor(settings,hooks){
    this.settings=settings;this.hooks=hooks;this.can=abilities(settings);
    this.x=this.z=this.held=this.tapped=0;
    this.keys=new Set();this.touch=0;this.mouse=false;this.ax=this.ay=0;this.finger=null;
    this.pad=false;this.padWas=0;this.rawWas=0;this.padMoved=0;this.padOld=0;this.axes={x:0,z:0};
    // For a camera that the player turns: the way since the last `look`, the
    // right stick, and the mouse button or finger that drags.
    this.way={x:0,y:0};this.gaze={dx:0,dy:0,x:0,y:0};this.lean={x:0,y:0};this.drag=null;this.locked=false;this.freed=-1e9;this.fixed=false;this.asked=-1e9;this.click=false;
    this.stop=new AbortController();
    const on=(node,name,fn,more)=>node.addEventListener(name,fn,{signal:this.stop.signal,...more});
    const playing=()=>hooks.mode()==='play',bind=this.bind=hooks.binding??new Binding(()=>null);
    on(window,'keydown',e=>{
      if(e.ctrlKey||e.altKey||e.metaKey)return;
      const {code}=e,inButton=e.target.closest?.('button,a');
      // The press that freed the mouse has paused already.
      if(code==='Escape'&&performance.now()-this.freed<200)return;
      // A key still down from the last screen must not press the button that
      // just appeared under it. Browsers do that with key repeats.
      if(e.repeat){if(code==='Space'||code==='Enter'||code.startsWith('Arrow'))e.preventDefault();return;}
      // A row of the controls that asks takes the key, whatever it does elsewhere.
      if(hooks.asks?.(code)){e.preventDefault();return;}
      if(!playing()&&code.startsWith('Arrow'))hooks.keyboard?.();
      if(code==='Space'||code.startsWith('Arrow'))if(playing()||!inButton||code!=='Space')e.preventDefault();
      // On the card between levels and at the question Escape leads to the title.
      if(code==='Escape'&&['next','ask','shop','controls'].includes(hooks.mode()))hooks.back();
      else if(code==='Escape'||code==='KeyP')hooks.pause();
      else if(code==='KeyM')hooks.mute();
      else if(code==='KeyR')hooks.restart();
      else if(code===bind.keys[BAG])hooks.bag();
      // The key that opened the shop also buys.
      else if(code===bind.keys[ATTACK]&&hooks.mode()==='shop'&&!(inButton&&code==='Space'))hooks.accept();
      else if(playing()){
        const bit=bind.bit(code,this.can.main);
        if(bit||bind.keys.includes(code)||/^Arrow(Left|Right|Up|Down)$/.test(code))hooks.keyboard?.();
        this.keys.add(code);
        this.tapped|=bit;
      }else if(code==='ArrowUp'||code==='ArrowLeft')hooks.move(-1,code==='ArrowLeft');
      else if(code==='ArrowDown'||code==='ArrowRight')hooks.move(1,code==='ArrowRight');
      else if(code==='Enter'&&!inButton)hooks.accept();
    });
    on(window,'keyup',e=>{this.keys.delete(e.code);});
    on(window,'blur',()=>{this.clear();hooks.away();});
    on(document,'visibilitychange',()=>{if(document.hidden){this.clear();hooks.away();}});
    // Browsers report a pad with its first press, and that press counts.
    on(window,'gamepadconnected',()=>{this.pad=true;this.padOld=0;});
    const view=hooks.surface;
    // After a touch the stick's zone lies over half the picture. A mouse still
    // attacks there.
    for(const node of [view,hooks.zone])on(node,'pointerdown',e=>{
      if(e.pointerType!=='mouse'||e.button!==0||!playing())return;
      if(this.#turns&&!this.locked)this.#hold(e);else{this.mouse=true;this.tapped|=ACTION;}
    });
    on(window,'pointerup',e=>{if(e.pointerType==='mouse')this.mouse=false;});
    on(window,'pointerdown',e=>{this.last=e.pointerType;});
    on(window,'contextmenu',e=>e.preventDefault());
    this.#look(on,view,playing);
    this.#stick(on,hooks.zone,hooks.stick,playing);
    for(const [name,bit] of [['jump',JUMP],['dash',DASH],['action',ACTION]]){
      const button=hooks.buttons[name];
      on(button,'pointerdown',e=>{e.preventDefault();button.setPointerCapture(e.pointerId);this.touch|=bit;this.tapped|=bit;button.dataset.down='1';});
      const up=()=>{this.touch&=~bit;delete button.dataset.down;};
      on(button,'lostpointercapture',up);on(button,'pointercancel',up);
      // Assistive technology clicks without a pointer.
      on(button,'click',e=>{if(e.detail===0)this.tapped|=bit;});
    }
  }
  // The stick appears under the thumb, anywhere in the left part of the screen.
  #stick(on,zone,stick,playing){
    const knob=stick.firstElementChild;let ox=0,oy=0;
    const move=e=>{
      const dx=e.clientX-ox,dy=e.clientY-oy,n=Math.hypot(dx,dy),k=n>REACH?REACH/n:1;
      const live=n<7?0:1;
      this.ax=live*dx*k/REACH;this.ay=live*dy*k/REACH;
      knob.style.transform='translate('+(dx*k).toFixed(1)+'px,'+(dy*k).toFixed(1)+'px)';
    };
    on(zone,'pointerdown',e=>{
      if(this.finger!==null||!playing()||e.pointerType==='mouse')return;
      e.preventDefault();this.finger=e.pointerId;zone.setPointerCapture(e.pointerId);ox=e.clientX;oy=e.clientY;
      stick.style.left=ox+'px';stick.style.top=oy+'px';stick.dataset.held='1';move(e);
    });
    on(zone,'pointermove',e=>{if(e.pointerId===this.finger)move(e);});
    const end=e=>{if(e.pointerId===this.finger)this.#release();};
    on(zone,'lostpointercapture',end);on(zone,'pointercancel',end);
    this.#release=()=>{this.finger=null;this.ax=this.ay=0;knob.style.transform='';stick.style.left=stick.style.top='';delete stick.dataset.held;};
  }
  // Mouse and fingers that turn the camera. The page gives raw ways only, the
  // speed and the limits are in play/camera.blood.
  #look(on,view,playing){
    on(document,'pointerlockchange',()=>{
      const had=this.locked;
      this.asked=-1e9;this.click=false;
      this.locked=document.pointerLockElement===view;
      if(this.locked){this.drag=null;if(!this.#turns)this.#free();}
      // The browser keeps the Escape that frees the mouse for itself.
      else if(had&&this.#turns&&playing()){this.freed=performance.now();this.hooks.away();}
    });
    on(document,'pointerlockerror',()=>{this.asked=-1e9;if(this.click&&playing())this.tapped|=ACTION;this.click=false;});
    // Many small moves arrive in one frame, and all of them count.
    on(document,'mousemove',e=>{if(this.locked&&this.#turns){this.way.x+=e.movementX;this.way.y+=e.movementY;}});
    // A finger on the right half that is on no button.
    on(window,'pointerdown',e=>{
      if(e.pointerType!=='mouse'&&this.#turns&&playing()&&!this.drag&&e.pointerId!==this.finger&&e.clientX>innerWidth/2&&!e.target.closest?.('button,a'))this.#hold(e);
    });
    on(window,'pointermove',e=>{
      const d=this.drag;
      if(!d||e.pointerId!==d.id)return;
      const far=d.mouse?1:THUMB;
      this.way.x+=(e.clientX-d.x)*far;this.way.y+=(e.clientY-d.y)*far;d.x=e.clientX;d.y=e.clientY;
      d.far=Math.max(d.far,Math.hypot(d.x-d.fromX,d.y-d.fromY));
    });
    on(window,'pointerup',e=>{
      const d=this.drag;
      if(!d||e.pointerId!==d.id)return;
      this.drag=null;
      if(!d.mouse||this.locked||d.far>=STILL||e.timeStamp-d.at>=CLICK||!playing())return;
      // The click that captures the mouse does nothing else, so wait for the answer.
      if(performance.now()-this.asked<500)this.click=true;else this.tapped|=ACTION;
    });
    on(window,'pointercancel',e=>{if(e.pointerId===this.drag?.id)this.drag=null;});
  }
  #hold(e){
    const mouse=e.pointerType==='mouse';
    this.drag={id:e.pointerId,mouse,x:e.clientX,y:e.clientY,fromX:e.clientX,fromY:e.clientY,far:0,at:e.timeStamp};
    try{this.hooks.surface.setPointerCapture(e.pointerId);}catch{}
    if(mouse)this.#take();
  }
  // Some pages may not capture the mouse, and Chrome refuses it for a second
  // after Escape. Dragging works all the same.
  #take(){
    const view=this.hooks.surface;
    if(this.fixed||document.pointerLockElement||!view.requestPointerLock)return;
    this.asked=performance.now();this.click=false;
    try{view.requestPointerLock()?.catch?.(e=>{if(e.name==='SecurityError')this.fixed=true;});}catch{this.asked=-1e9;}
  }
  #free(){if(document.pointerLockElement===this.hooks.surface)document.exitPointerLock();}
  // True while a level with such a camera is played.
  #turns=false;
  get turns(){return this.#turns;}
  set turns(on){
    if(on===this.#turns)return;
    this.#turns=on;this.drag=null;this.way.x=this.way.y=0;
    // Not after a touch: a phone has no mouse to capture.
    if(!on)this.#free();else if(this.last!=='touch')this.#take();
  }
  // Once per frame, right after `poll`: CSS pixels of the mouse or finger since
  // the last call, and the right stick. Right and down are positive.
  look(){
    const g=this.gaze,w=this.way;
    g.dx=w.x;g.dy=w.y;w.x=w.y=0;
    g.x=this.#turns?this.lean.x:0;g.y=this.#turns?this.lean.y:0;
    return g;
  }
  #release=()=>{};
  // Called whenever the screen changes. Whatever is down now belongs to the old
  // screen and counts again only after its release: keys need a new keydown,
  // fingers a new touch, and pad buttons are masked in poll.
  // What the player can do now. A button that went away is no longer held.
  learn(settings){
    const c=this.can=abilities(settings);this.settings=settings;
    this.touch&=(c.jump?JUMP:0)|(c.dash?DASH:0)|(c.action?ACTION:0);
  }
  clear(){this.padOld=-1;this.keys.clear();this.mouse=false;this.touch=this.held=this.tapped=this.x=this.z=0;this.drag=null;this.way.x=this.way.y=this.lean.x=this.lean.y=0;this.#release();}
  poll(){
    const k=this.keys,own=this.bind.keys,pads=this.bind.pads,has=c=>k.has(c)?1:0;
    let right=this.ax+has(own[RIGHT])-has(own[LEFT])+has('ArrowRight')-has('ArrowLeft'),back=this.ay+has(own[BACK])-has(own[FORWARD])+has('ArrowDown')-has('ArrowUp');
    let held=this.touch|(this.mouse?ACTION:0);
    for(const code of k)held|=this.bind.bit(code,this.can.main);
    this.lean.x=this.lean.y=0;
    if(this.pad){
      let pad=null;
      // An embedding page can forbid gamepads. The game has to keep running.
      try{for(const p of navigator.getGamepads())if(p?.connected){pad=p;break;}}catch{this.pad=false;}
      if(pad){
        let raw=0;for(let i=0;i<pad.buttons.length&&i<31;i++)if(pad.buttons[i].pressed)raw|=1<<i;
        this.padOld&=raw;raw&=~this.padOld;
        // The row that asks gets the button, and nothing else happens with it.
        const fresh=raw&~this.rawWas;this.rawWas=raw;
        for(let i=0;i<16;i++)if(fresh>>i&1&&this.hooks.asksPad?.(i)){this.padOld|=1<<i;raw&=~(1<<i);}
        const down=i=>raw>>i&1,axis=i=>{const v=pad.axes[i]??0;return Math.abs(v)>.18?v:0;};
        const h=axis(0)+down(15)-down(14),v=axis(1)+down(13)-down(12),menu=this.hooks.mode()!=='play';
        // In a menu A accepts and B goes back, whatever they do in play.
        const now=down(0)|down(1)<<1|down(9)<<2|(menu&&pads[3]<2?0:down(pads[3]))<<3;
        right+=h;back+=v;this.lean.x=axis(2);this.lean.y=axis(3);
        held|=(down(pads[0])?this.can.main:0)|(down(pads[2])?ACTION:0)|(down(pads[1])?DASH:0);
        const pressed=now&~this.padWas;this.padWas=now;
        const step=Math.abs(v)>.5?Math.sign(v):Math.abs(h)>.5?Math.sign(h):0;
        if(this.hooks.mode()!=='play'){
          if(step&&!this.padMoved)this.hooks.move(step,Math.abs(v)<=.5);
          if(pressed&1)this.hooks.accept();
          if(pressed&2)this.hooks.back();
          held=0;
        }
        this.padMoved=step;
        if(pressed&4)this.hooks.pause();
        if(pressed&8)this.hooks.bag();
      }
    }
    aim(right,back,this.settings,this.axes,this.yaw);
    this.x=this.axes.x;this.z=this.axes.z;this.held=held;
    return this;
  }
  dispose(){this.stop.abort();this.#free();}
}
