// Parallax WebGL 2 backend. Scene data is independent of the context.
// A renderer owns its GL allocations. Recreate on restore, dispose on unload.
import {vertex,fragment,depth} from './programs.js';
import {lookAt,perspective,multiply,normalize,transform,vertexData} from './scene.js';

// Asking for the result of a shader waits for it. Whoever needs several
// programs starts them all first, and the driver works on them side by side.
const early=new WeakMap();
function begin(gl,vs,fs){
  const id=gl.createProgram(),parts=[[gl.VERTEX_SHADER,vs],[gl.FRAGMENT_SHADER,fs]].map(([stage,text])=>{
    const s=gl.createShader(stage);
    gl.shaderSource(s,text);gl.compileShader(s);gl.attachShader(id,s);
    return s;
  });
  gl.linkProgram(id);
  return {id,parts};
}
// Start programs that program() will ask for with the same texts.
export function ahead(gl,pairs){
  const started=early.get(gl)??new Map();early.set(gl,started);
  for(const [vs,fs] of pairs){
    const key=vs+'\0'+fs;
    if(!started.has(key))started.set(key,begin(gl,vs,fs));
  }
}
// Forget what nobody asked for, and everything of a context that was lost.
export function tidy(gl){
  for(const {id,parts} of early.get(gl)?.values()??[]){for(const s of parts)gl.deleteShader(s);gl.deleteProgram(id);}
  early.delete(gl);
}
export function program(gl,vs,fs){
  const started=early.get(gl),key=vs+'\0'+fs,{id,parts}=started?.get(key)??begin(gl,vs,fs);
  started?.delete(key);
  try{
    if(!gl.getProgramParameter(id,gl.LINK_STATUS)){
      const broken=parts.find(s=>!gl.getShaderParameter(s,gl.COMPILE_STATUS));
      throw new Error(broken?gl.getShaderInfoLog(broken):gl.getProgramInfoLog(id));
    }
    return id;
  }catch(error){gl.deleteProgram(id);throw error;}
  finally{for(const s of parts)gl.deleteShader(s);}
}
const white=[1,1,1], black=[0,0,0];
const daylight={sky:[1.91,2.01,2.16],ground:[.78,.81,1.1],sun:[2.5,2.22,1.82],fog:[.47,.76,.96],near:14,far:130};
const offsets=[0,3,6,9];
function uniforms(gl,p){
  const out={};
  for(let i=0;i<gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i++){
    const name=gl.getActiveUniform(p,i).name;
    out[name]=gl.getUniformLocation(p,name);
  }
  return out;
}

export class Renderer {
  constructor(canvas,{shadows=true}={}){
    const gl=canvas.getContext('webgl2',{antialias:true,alpha:false,powerPreference:'high-performance'});
    if(!gl)throw new Error('Parallax needs WebGL 2. Enable hardware acceleration in the browser.');
    this.gl=gl;this.canvas=canvas;this.shadows=shadows;this.backend='webgl2';
    this.stats={calls:0,triangles:0,shadowCalls:0,geometries:0,textures:0};
    this.textureCache=new Map();this.geometryCache=new Map();this.batches=new Map();
    this.opaque=[];this.transparent=[];this.disposed=false;
    this.vp=new Float32Array(16);this.sunVP=new Float32Array(16);
    this.cleanup=[];
    try{
      this.surface=program(gl,vertex,fragment);
      this.cleanup.push(()=>gl.deleteProgram(this.surface));
      this.shadow=program(gl,vertex,depth);
      this.cleanup.push(()=>gl.deleteProgram(this.shadow));
      this.colorU=uniforms(gl,this.surface);this.depthU=uniforms(gl,this.shadow);
      const depthTex=this.depthTex=this.make('Texture');
      gl.bindTexture(gl.TEXTURE_2D,depthTex);
      const width=this.shadowSize=shadows?1024:1;
      gl.texStorage2D(gl.TEXTURE_2D,1,gl.DEPTH_COMPONENT24,width,width);
      for(const [key,val] of [[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],
        [gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],
        [gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE],[gl.TEXTURE_COMPARE_FUNC,gl.LEQUAL]])
        gl.texParameteri(gl.TEXTURE_2D,key,val);
      this.target=this.make('Framebuffer');
      gl.bindFramebuffer(gl.FRAMEBUFFER,this.target);
      gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,depthTex,0);
      gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
      if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw new Error('Shadow target incomplete');
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);
      gl.bindTexture(gl.TEXTURE_2D,null);
    }catch(error){this.dispose();throw error;}
  }
  make(type){
    const resource=this.gl['create'+type]();
    if(!resource)throw new Error('Unable to allocate WebGL '+type);
    this.cleanup.push(()=>this.gl['delete'+type](resource));
    return resource;
  }
  resize(w,h,ratio=1){
    const width=Math.max(1,Math.round(w*ratio)),height=Math.max(1,Math.round(h*ratio));
    if(this.canvas.width!==width)this.canvas.width=width;
    if(this.canvas.height!==height)this.canvas.height=height;
  }
  texture(image,stage){
    const gl=this.gl;
    if(this.textureCache.has(image))return this.textureCache.get(image);
    const tex=this.make('Texture');
    gl.bindTexture(gl.TEXTURE_2D,tex);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    if(stage){
      const {width:w,height:h}=image;
      gl.texStorage2D(gl.TEXTURE_2D,1+Math.floor(Math.log2(Math.max(w,h))),gl.SRGB8_ALPHA8,w,h);
      stage(h,w*4,(y,rows)=>{
        gl.bindTexture(gl.TEXTURE_2D,tex);
        gl.pixelStorei(gl.UNPACK_SKIP_ROWS,y);
        try{
          gl.texSubImage2D(gl.TEXTURE_2D,0,0,y,w,rows,gl.RGBA,gl.UNSIGNED_BYTE,image);
        }finally{gl.pixelStorei(gl.UNPACK_SKIP_ROWS,0);}
        if(y+rows===h)gl.generateMipmap(gl.TEXTURE_2D);
      });
    }else{
      gl.texImage2D(gl.TEXTURE_2D,0,gl.SRGB8_ALPHA8,gl.RGBA,gl.UNSIGNED_BYTE,image);
      gl.generateMipmap(gl.TEXTURE_2D);
    }
    this.textureCache.set(image,tex);this.stats.textures++;
    return tex;
  }
  geometry(g,stage){
    const cached=this.geometryCache.get(g);
    if(cached){
      if(g.dynamic&&cached.version!==g.version){
        // Poses may change once per simulation sample. Upload once for both passes.
        const {vertices}=cached;
        if(!vertices||!Number.isSafeInteger(g.version)||!g.n||g.p.length!==g.n.length||
           g.p.length*11!==vertices.length*3)throw new RangeError('Invalid pose buffer');
        for(let a=0,b=0;a<g.p.length;a+=3,b+=11){
          for(let k=0;k<3;k++){
            vertices[b+k]=g.p[a+k];vertices[b+3+k]=g.n[a+k];
            if(!Number.isFinite(vertices[b+k])||!Number.isFinite(vertices[b+3+k]))throw new RangeError('Invalid pose');
          }
        }
        this.gl.bindBuffer(this.gl.ARRAY_BUFFER,cached.buffer);
        this.gl.bufferSubData(this.gl.ARRAY_BUFFER,0,vertices);
        cached.version=g.version;
      }
      return cached;
    }
    if(g.dynamic&&(!Number.isSafeInteger(g.version)||!g.n))throw new RangeError('Invalid dynamic geometry');
    const gl=this.gl,{vertices,indices}=vertexData(g);
    const vao=this.make('VertexArray');
    gl.bindVertexArray(vao);
    const allocate=(target,data,usage)=>{
      const resource=this.make('Buffer');
      gl.bindBuffer(target,resource);
      gl.bufferData(target,stage?data.byteLength:data,usage);
      if(stage)stage(data.length,data.BYTES_PER_ELEMENT,(start,n)=>{
        gl.bindVertexArray(vao);gl.bindBuffer(target,resource);
        gl.bufferSubData(target,start*data.BYTES_PER_ELEMENT,data,start,n);
      });
      return resource;
    };
    const buffer=allocate(gl.ARRAY_BUFFER,vertices,g.dynamic?gl.DYNAMIC_DRAW:gl.STATIC_DRAW);
    for(let j=0;j<4;j++){
      gl.enableVertexAttribArray(j);
      gl.vertexAttribPointer(j,j===3?2:3,gl.FLOAT,false,44,offsets[j]*4);
    }
    allocate(gl.ELEMENT_ARRAY_BUFFER,indices,gl.STATIC_DRAW);
    const state={vao,count:indices.length,type:indices.BYTES_PER_ELEMENT===2?gl.UNSIGNED_SHORT:gl.UNSIGNED_INT};
    if(g.dynamic)Object.assign(state,{vertices,buffer,version:g.version});
    this.geometryCache.set(g,state);this.stats.geometries++;
    return state;
  }
  batch(node){
    const gl=this.gl;
    let buf=this.batches.get(node);
    if(!buf){
      buf=this.make('Buffer');this.batches.set(node,buf);
      gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,node.data.byteLength,gl.DYNAMIC_DRAW);
    }else gl.bindBuffer(gl.ARRAY_BUFFER,buf);
    gl.bufferSubData(gl.ARRAY_BUFFER,0,node.data,0,node.count*19);
    for(let j=0;j<5;j++){
      gl.enableVertexAttribArray(j+4);
      gl.vertexAttribPointer(j+4,j===4?3:4,gl.FLOAT,false,76,j*16);
      gl.vertexAttribDivisor(j+4,1);
    }
  }
  gather(node,parent){
    if(!node.visible)return;
    transform(node.local,node);
    if(parent)multiply(node.world,parent,node.local);else node.world.set(node.local);
    if(node.geometry){
      if(node.data&&(!Number.isInteger(node.count)||node.count<0||node.count>node.capacity))throw new RangeError('Invalid batch length');
      if(!node.data||node.count)(node.material.transparent?this.transparent:this.opaque).push(node);
    }
    for(const child of node.children)this.gather(child,node.world);
  }
  draw(node,u,shadow){
    const gl=this.gl,m=node.material;
    if(m.doubleSided)gl.disable(gl.CULL_FACE);else gl.enable(gl.CULL_FACE);
    gl.uniformMatrix4fv(u.model,false,node.world);
    gl.uniform1i(u.batched,!!node.data);
    if(!shadow){
      gl.uniform1i(u.lit,!m.unlit);
      gl.uniform1i(u.receive,this.shadows&&node.receiveShadow);
      gl.uniform1i(u.rim,!!m.rim);
      gl.uniform1f(u.roughness,m.roughness??1);
      gl.uniform1f(u.metallic,m.metallic??0);
      gl.uniform1f(u.opacity,m.opacity??1);
      gl.uniform1f(u.cutoff,m.cutoff??0);
      gl.uniform1f(u.glow,m.textureGlow??0);
      gl.uniform3fv(u.emission,m.emission??black);
      gl.uniform3fv(u.tintBase,m.color??white);
      gl.uniform1i(u.textured,!!m.map);
      if(m.map)gl.bindTexture(gl.TEXTURE_2D,this.texture(m.map));
      if(m.transparent)gl.blendFunc(gl.SRC_ALPHA,m.additive?gl.ONE:gl.ONE_MINUS_SRC_ALPHA);
    }
    const geo=this.geometry(node.geometry);
    gl.bindVertexArray(geo.vao);
    if(node.data){
      this.batch(node);
      gl.drawElementsInstanced(gl.TRIANGLES,geo.count,geo.type,0,node.count);
      for(let j=4;j<=8;j++)gl.disableVertexAttribArray(j);
    }else gl.drawElements(gl.TRIANGLES,geo.count,geo.type,0);
    if(shadow)this.stats.shadowCalls++;
    else{this.stats.calls++;this.stats.triangles+=geo.count/3*(node.data?node.count:1);}
  }
  render(scene,camera){
    if(this.disposed)throw new Error('Disposed renderer');
    const gl=this.gl;
    if(gl.isContextLost())return;
    const {width:w,height:h}=this.canvas;
    const {eye,target,fov,near,far}=camera;
    const view=lookAt(eye,target),projection=perspective(fov,w/h,near,far);
    multiply(this.vp,projection,view);
    const light=scene.light??daylight,dir=normalize(light.direction??[-14,24,11]);
    const focus=light.target??[0,0,-6],z=light.size??14;
    const lightView=lookAt(dir.map((v,k)=>v*z*2.3+focus[k]),focus);
    multiply(this.sunVP,[1/z,0,0,0,0,1/z,0,0,0,0,-1/(2.25*z),0,0,0,-2.3/2.25,1],lightView);
    this.stats.calls=this.stats.triangles=this.stats.shadowCalls=0;
    this.opaque.length=this.transparent.length=0;
    this.gather(scene,null);
    gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.depthMask(true);gl.disable(gl.BLEND);
    gl.cullFace(gl.BACK);
    if(this.shadows){
      gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,null);
      gl.bindFramebuffer(gl.FRAMEBUFFER,this.target);
      gl.viewport(0,0,this.shadowSize,this.shadowSize);
      gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.useProgram(this.shadow);
      gl.uniformMatrix4fv(this.depthU.camera,false,this.sunVP);
      for(const node of this.opaque)if(node.castShadow)this.draw(node,this.depthU,true);
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);
    }
    gl.activeTexture(gl.TEXTURE0);
    gl.viewport(0,0,w,h);
    gl.clearColor(...(scene.clear??[.46,.67,.84]),1);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    if(scene.background){
      gl.disable(gl.CULL_FACE);gl.disable(gl.DEPTH_TEST);gl.depthMask(false);gl.bindVertexArray(null);
      scene.background(gl,view,projection);
      gl.enable(gl.DEPTH_TEST);gl.depthMask(true);
    }
    gl.useProgram(this.surface);
    const u=this.colorU;
    gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,this.depthTex);gl.uniform1i(u.depthMap,1);
    gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,null);gl.uniform1i(u.albedo,0);
    gl.uniformMatrix4fv(u.camera,false,this.vp);gl.uniformMatrix4fv(u.lightSpace,false,this.sunVP);
    gl.uniform3fv(u.eye,eye);gl.uniform3fv(u.sunDir,dir);
    for(const key of ['sky','ground','sun','fog'])gl.uniform3fv(u[key],light[key]);
    gl.uniform2f(u.rangeFog,light.near,light.far);
    for(const node of this.opaque)this.draw(node,u,false);
    gl.enable(gl.BLEND);gl.depthMask(false);
    const depthOf=n=>view[2]*n.world[12]+view[6]*n.world[13]+view[10]*n.world[14];
    this.transparent.sort((a,b)=>depthOf(a)-depthOf(b));
    for(const node of this.transparent)this.draw(node,u,false);
    gl.depthMask(true);gl.disable(gl.BLEND);gl.bindVertexArray(null);
    return this.stats;
  }
  dispose(){
    if(this.disposed)return;
    this.disposed=true;
    for(const fn of this.cleanup.reverse())fn();
    this.cleanup.length=0;
    this.geometryCache.clear();this.textureCache.clear();this.batches.clear();
    this.opaque.length=this.transparent.length=0;
  }
}
