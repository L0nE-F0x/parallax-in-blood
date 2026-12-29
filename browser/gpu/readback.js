// Explicit diagnostic for a device whose offscreen texture works but whose
// compositor cannot show a WebGPU canvas. Read only an application-owned
// RGBA render target. One copy in flight, coalescing to the latest frame.
export function captureTarget(canvas,device,fail){
  const ctx=canvas.getContext('2d',{alpha:false});
  if(!ctx)throw Error('A 2D canvas is required to display diagnostic copies.');
  let texture,buffer,image,waiting=null,changed=false,closed=false,transfers=0;
  function getCurrentTexture(){
    const {width,height}=canvas;
    if(!texture||texture.width!==width||texture.height!==height){
      if(width*height>2100000)throw Error('Diagnostic copies are limited to 2.1 million pixels.');
      texture?.destroy();
      texture=device.createTexture({size:[width,height],format:'rgba8unorm',
        usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_SRC});
    }
    return texture;
  }
  async function transfer(){
    const source=texture,{width,height}=source;
    const row=width*4,pitch=Math.ceil(row/256)*256;
    if(buffer?.size!==height*pitch){
      buffer?.destroy();
      buffer=device.createBuffer({size:height*pitch,usage:GPUBufferUsage.COPY_DST|GPUBufferUsage.MAP_READ});
    }
    const encoder=device.createCommandEncoder();
    encoder.copyTextureToBuffer({texture:source},{buffer,bytesPerRow:pitch},[width,height]);
    device.queue.submit([encoder.finish()]);
    await buffer.mapAsync(GPUMapMode.READ);
    if(closed)return;
    try{
      if(source!==texture||width!==canvas.width||height!==canvas.height)return;
      if(image?.width!==width||image.height!==height)image=ctx.createImageData(width,height);
      const bytes=new Uint8Array(buffer.getMappedRange());
      if(row===pitch)image.data.set(bytes);
      else for(let i=0;i<height;i++)image.data.set(bytes.subarray(i*pitch,i*pitch+row),i*row);
      ctx.putImageData(image,0,0);transfers++;
    }finally{buffer.unmap();}
  }
  function present(){
    if(waiting){changed=true;return;}
    changed=false;
    waiting=transfer().catch(error=>{if(!closed)fail(error);}).finally(()=>{
      waiting=null;
      if(changed&&!closed)present();
    });
  }
  return {getCurrentTexture,present,
    get busy(){return !!waiting;},
    async flush(){while(waiting)await waiting;return transfers;},
    unconfigure(){closed=true;texture?.destroy();buffer?.destroy();}
  };
}
