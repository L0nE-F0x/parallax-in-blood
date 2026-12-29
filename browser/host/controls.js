// One input sample per frame. The guest consumes at a fixed 120 Hz.
export function input({toggle,accept,back,mute,playing}){
  const keys=new Set(),stick=document.getElementById('joystick'),button=document.getElementById('dash');
  let pointer,ax=0,az=0,padDisabled=false,lastStart=false,held=false,tap=false;
  const listeners=new AbortController(),on=(node,name,fn)=>node.addEventListener(name,fn,{signal:listeners.signal});
  function center(){
    pointer=null;ax=az=0;stick.firstElementChild.style.transform='';
  }
  function clear(){keys.clear();held=tap=false;center();}
  function read(e){
    const box=stick.getBoundingClientRect();
    const x=e.clientX-box.x-box.width/2,z=e.clientY-box.y-box.height/2;
    const n=Math.max(27,Math.hypot(x,z));
    ax=x/n;az=z/n;
    stick.firstElementChild.style.transform='translate('+ax*27+'px,'+az*27+'px)';
  }
  on(stick,'pointerdown',e=>{
    if(pointer!==null)return;
    stick.setPointerCapture(e.pointerId);pointer=e.pointerId;read(e);
  });
  on(stick,'pointermove',e=>{if(e.pointerId===pointer)read(e);});
  on(stick,'lostpointercapture',e=>{if(e.pointerId===pointer)center();});
  on(button,'pointerdown',e=>{button.setPointerCapture(e.pointerId);held=tap=true;});
  on(button,'lostpointercapture',()=>{held=false;});
  on(button,'click',e=>{if(e.detail===0)tap=true;});
  on(window,'keydown',e=>{
    if(e.ctrlKey||e.altKey||e.metaKey)return;
    if(['Space','Enter'].includes(e.code)&&e.target.closest('a,button'))return;
    if(e.code==='Space'||e.code.startsWith('Arrow'))e.preventDefault();
    if(e.repeat)return;
    keys.add(e.code);
    if(e.code==='Escape')back();
    if(e.code==='Enter')accept();
    if(e.code==='KeyP')toggle();
    if(e.code==='KeyM')mute();
    if(e.code==='Space')tap=true;
  });
  on(window,'keyup',e=>keys.delete(e.code));
  on(window,'blur',()=>{clear();if(playing())toggle();});
  on(document,'visibilitychange',()=>{if(document.hidden){clear();if(playing())toggle();}});
  const heldKey=(...codes)=>codes.some(k=>keys.has(k));
  const clamp=n=>Math.min(1,Math.max(-1,n));
  function poll(){
    let pad;
    if(!padDisabled)try{pad=navigator.getGamepads?.()?.[0];}catch{padDisabled=true;}
    const axis=i=>Math.abs(pad?.axes[i]??0)>.19?pad.axes[i]:0;
    const press=i=>!!pad?.buttons[i]?.pressed;
    const start=press(9);
    if(start&&!lastStart){if(playing())toggle();else accept();}
    lastStart=start;
    const x=ax+axis(0)+heldKey('KeyD','ArrowRight')-heldKey('KeyA','ArrowLeft')+press(15)-press(14);
    const z=az+axis(1)+heldKey('KeyS','ArrowDown')-heldKey('KeyW','ArrowUp')+press(13)-press(12);
    const dash=held||tap||press(0)||heldKey('Space','ShiftLeft','ShiftRight');
    tap=false;
    return {x:clamp(x),z:clamp(z),dash,action:heldKey('KeyE')||press(1)};
  }
  return {poll,clear,dispose(){listeners.abort();}};
}
