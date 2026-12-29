// Optional live diagnostics. The counters are submitted draws, not GPU time.
export function diagnostics(element, label){
  let last=0,frames=0,seen=0;
  const toggle=e=>{
    if(e.code!=='F3'||e.repeat||e.metaKey||e.altKey||e.ctrlKey)return;
    e.preventDefault();
    element.hidden=!element.hidden;
    last=frames=0;
  };
  window.addEventListener('keydown',toggle);
  return {
    frame(now,stats,tick,backend='WebGL 2',detail=''){
      if(element.hidden)return;
      frames++;
      if(last&&now-last<500)return;
      if(last)seen=Math.round(frames*1000/(now-last));
      element.textContent=[
        label+'   /   '+backend,
        (seen||'…')+' frames/s   ·   tick '+tick,
        stats.calls+' color   +   '+stats.shadowCalls+' shadow calls',
        stats.triangles.toLocaleString('en-US')+(stats.cullMode==='gpu'?' color triangles before GPU culling':' color triangles'),
        stats.geometries+' meshes   ·   '+stats.textures+' textures',
        detail,
      ].filter(Boolean).join('\n');
      last=now;frames=0;
    },
    dispose(){window.removeEventListener('keydown',toggle);}
  };
}

export function screen(name){
  document.body.dataset.mode=name;
  document.activeElement?.blur();
}
export function text(id,value){
  const element=document.getElementById(id);
  if(element.textContent!==value)element.textContent=value;
}
export function progressStore(key,defaults){
  const profile={...defaults};
  try{
    const saved=JSON.parse(localStorage.getItem(key));
    for(const k in defaults){
      const v=saved?.[k];
      if(typeof defaults[k]==='boolean'&&typeof v==='boolean')profile[k]=v;
      if(typeof defaults[k]==='number'&&Number.isSafeInteger(v)&&v>=0)profile[k]=v;
    }
  }catch{}
  return {profile,save(){try{localStorage.setItem(key,JSON.stringify(profile));}catch{}}};
}
