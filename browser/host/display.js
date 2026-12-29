// A canvas cannot change context type. Keep the original available until
// WebGPU is ready and replace only the drawing surface after a device loss.
import {Renderer} from '../engine/renderer.js';
import {createGPU} from '../gpu/renderer.js';

export async function display(canvas, preference, hooks={}){
  let current,closed=false,paused=false;
  const requested=new URLSearchParams(location.search).get('backend');
  const mode=['webgpu','webgl2','auto'].includes(requested)?requested:preference;
  const lost=e=>{
    e.preventDefault();
    if(closed)return;
    paused=true;
    hooks.lost?.();
  };
  const restored=()=>{
    if(closed)return;
    try{
      current=new Renderer(canvas);
      paused=false;
      hooks.ready?.();
    }catch(e){hooks.fail?.(e);}
  };
  function useGL(reason){
    current=new Renderer(canvas);
    canvas.addEventListener('webglcontextlost',lost);
    canvas.addEventListener('webglcontextrestored',restored);
    if(reason)canvas.dataset.fallback=reason.message.slice(0,160);
  }
  function fallback(error){
    if(closed)return;
    hooks.lost?.();
    const old=canvas;
    canvas=old.cloneNode(false);
    try{
      useGL(error);
      old.replaceWith(canvas);
      canvas.dataset.backend=current.backend;
      hooks.change?.(canvas);
      hooks.ready?.();
    }catch(e){hooks.fail?.(e);}
  }
  if(mode==='webgpu'||mode==='auto'){
    try{
      const pending=canvas.cloneNode(false);
      current=await createGPU(pending,{onLost:fallback});
      canvas.replaceWith(pending);canvas=pending;
    }catch(error){useGL(error);}
  }else useGL();
  canvas.dataset.backend=current.backend;
  return {
    get canvas(){return canvas;},
    get gl(){return current.gl;},
    get device(){return current.device;},
    get backend(){return current.backend;},
    get label(){return current.backend==='webgpu'?'WebGPU':'WebGL 2';},
    resize(...args){if(!paused&&!closed)current.resize(...args);},
    // Stage unique resources in short batches before the scene is visible.
    // Geometry and base texture byte counts exclude driver copies and mips.
    async warm(scene,pulse){
      const target=current,meshes=new Set(),images=new Set();
      scene.traverse(({geometry,material})=>{
        if(geometry)meshes.add(geometry);
        if(material?.map)images.add(material.map);
      });
      const check=()=>{
        if(closed||paused||current!==target||current.disposed)
          throw new Error('Display changed during level preparation');
      };
      // Upload in typed elements or image rows. Drain one resource at a
      // time to avoid retaining packed copies of every immutable mesh.
      const jobs=[];
      function stage(count,stride,copy){
        const chunk=Math.floor(pulse.limit/stride);
        if(!(chunk>0))throw new RangeError('Image row exceeds the upload budget');
        for(let start=0;start<count;start+=chunk){
          const n=Math.min(chunk,count-start);
          jobs.push({bytes:n*stride,copy:()=>copy(start,n)});
        }
      }
      async function flush(){
        for(const job of jobs){
          await pulse(job.bytes);check();
          job.copy();
        }
        jobs.length=0;
      }
      for(const g of meshes){
        await pulse();check();target.geometry(g,stage);
        await flush();
      }
      for(const image of images){
        await pulse();check();target.texture(image,stage);
        await flush();
      }
      if(target.gl&&target.gl.getError()!==target.gl.NO_ERROR)
        throw new Error('Could not upload this level');
      await pulse();check();
    },
    render(...args){
      if(closed||paused||current.disposed)return;
      try{return current.render(...args);}
      catch(error){
        if(current.backend!=='webgpu')throw error;
        current.dispose();fallback(error);
      }
    },
    dispose(){
      closed=true;
      canvas.removeEventListener('webglcontextlost',lost);
      canvas.removeEventListener('webglcontextrestored',restored);
      current?.dispose();
    }
  };
}
