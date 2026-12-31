// The rest of the cinematic look with WebGL 2: sun in the haze, corners, bloom
// and the shadows of lamps. The scene is drawn in linear light. A pass at half
// width looks at it, and one last pass puts both together and applies the tone
// curve. The shader text is that of the desktop, see near and airy in
// shaders/look.glsl. Without half-float pictures a game keeps the plain path.
import {choose,near,boxOf,sideMatrix,LAYERS,NEAR} from './lampshade.js';

const SIDES=6;
const texture=(gl,unit,levels,format,w,h,settings)=>{
  const t=gl.createTexture();
  gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D,t);
  gl.texStorage2D(gl.TEXTURE_2D,levels,format,w,h);
  for(const [k,v] of [[gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE],[gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE],...settings])gl.texParameteri(gl.TEXTURE_2D,k,v);
  return t;
};
const plain=gl=>[[gl.TEXTURE_MIN_FILTER,gl.NEAREST],[gl.TEXTURE_MAG_FILTER,gl.NEAREST]];
const compared=gl=>[[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR],
  [gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE],[gl.TEXTURE_COMPARE_FUNC,gl.LEQUAL]];

// Six sides of a cube for each lamp, a row to a lamp, as lampSide() in
// look.glsl reads them. A side is drawn again only when something in it moved.
class Lamps{
  constructor(gl){
    this.gl=gl;this.side=0;this.map=this.target=null;
    this.slots=new Float32Array(LAYERS*4);
    this.block=gl.createBuffer();
    gl.bindBuffer(gl.UNIFORM_BUFFER,this.block);gl.bufferData(gl.UNIFORM_BUFFER,this.slots,gl.DYNAMIC_DRAW);
    gl.bindBufferBase(gl.UNIFORM_BUFFER,1,this.block);
    this.matrix=new Float32Array(16);this.real=new Float32Array(1);this.words=new Int32Array(this.real.buffer);
    this.rows=Array.from({length:LAYERS},()=>({key:'',lamp:null,used:false,sums:new Int32Array(SIDES),still:new Uint8Array(SIDES)}));
    this.runs=[];this.empty=true;
    // Programs that know of the map need one, also in a game without a lamp.
    this.none=texture(gl,10,1,gl.DEPTH_COMPONENT24,1,1,compared(gl));
    gl.activeTexture(gl.TEXTURE0);
  }
  #make(side){
    const gl=this.gl;
    this.#drop();
    this.map=texture(gl,10,1,gl.DEPTH_COMPONENT24,side*SIDES,side*LAYERS,compared(gl));
    this.target=gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER,this.target);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,this.map,0);
    gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
    this.side=side;
    for(const row of this.rows)row.key='';
    if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)===gl.FRAMEBUFFER_COMPLETE)return true;
    this.#drop();gl.bindTexture(gl.TEXTURE_2D,this.none);
    return false;
  }
  #drop(){if(this.map){this.gl.deleteTexture(this.map);this.gl.deleteFramebuffer(this.target);}this.map=this.target=null;}
  // What a side shows: everything near that stands in it.
  #sum(batches,stride){
    const {real,words}=this;
    let h=0x811c9dc5|0;
    for(let k=0;k<batches.length;k++){
      const {data}=batches[k],runs=this.runs[k];
      for(let r=0;r<runs.length;r+=2)for(let i=runs[r]*stride,end=i+runs[r+1]*stride;i<end;i++){
        const at=i%stride;
        // Tints and glow change no shadow. The pose of a figure in a crowd does.
        if(at>11&&at!==17&&at!==20)continue;
        real[0]=data[i];h=Math.imul(h^words[0],0x01000193);h^=h>>>15;
      }
      h=Math.imul(h^runs.length^k<<8,0x01000193);
    }
    return h;
  }
  cast(stage,most,side,stride){
    const {gl,slots}=this,{batches}=stage;
    const lamps=most?choose(stage.frame,(x,y,z,r)=>stage.sees(x,y,z,r),most):[];
    if(!lamps.length&&this.empty)return;
    slots.fill(0);this.empty=!lamps.length;
    if(lamps.length&&(side===this.side||this.#make(side))&&this.map){
      for(const row of this.rows)row.used=false;
      const waiting=[];
      for(const lamp of lamps){
        lamp.key=[lamp.x,lamp.y,lamp.z,lamp.reach,lamp.edge,...lamp.way].join(' ');
        const row=this.rows.find(l=>!l.used&&l.key===lamp.key);
        if(row){row.used=true;row.lamp=lamp;}else waiting.push(lamp);
      }
      for(const lamp of waiting){
        const row=this.rows.find(l=>!l.used&&!l.key)??this.rows.find(l=>!l.used);
        row.used=true;row.lamp=lamp;row.key='';
      }
      while(this.runs.length<batches.length)this.runs.push([]);
      let open=null;
      this.rows.forEach((row,i)=>{
        if(!row.used)return;
        const {lamp}=row,known=row.key===lamp.key;
        slots.set([lamp.index+1,lamp.weight,lamp.reach*NEAR,lamp.reach],i*4);
        for(let k=0;k<SIDES;k++){
          let moving=false;
          batches.forEach((b,n)=>{
            this.runs[n].length=0;
            if(b.count&&near(b,stride,lamp,this.runs[n],k).length&&b.posed&&stage.moved)moving=true;
          });
          const sum=this.#sum(batches,stride);
          if(known&&!moving&&row.still[k]&&row.sums[k]===sum)continue;
          row.sums[k]=sum;row.still[k]=moving?0:1;
          open??=this.#begin(stage);
          gl.viewport(k*side,i*side,side,side);gl.scissor(k*side,i*side,side,side);
          gl.clear(gl.DEPTH_BUFFER_BIT);
          sideMatrix(this.matrix,0,lamp,k);gl.uniformMatrix4fv(open.lampSpace,false,this.matrix);
          batches.forEach((b,n)=>{if(this.runs[n].length)stage.castRuns(b,this.runs[n],open);});
        }
        row.key=lamp.key;
      });
      if(open){gl.disable(gl.SCISSOR_TEST);gl.bindFramebuffer(gl.FRAMEBUFFER,null);}
    }
    gl.bindBuffer(gl.UNIFORM_BUFFER,this.block);gl.bufferSubData(gl.UNIFORM_BUFFER,0,slots);
    stage.stats.upload+=slots.byteLength;
  }
  #begin(stage){
    const {gl}=this,{p,u}=stage.lamp;
    gl.bindFramebuffer(gl.FRAMEBUFFER,this.target);gl.enable(gl.SCISSOR_TEST);
    gl.useProgram(p);
    return u;
  }
}

export class Cinema{
  // Null where the browser cannot draw into half-float pictures.
  static open(stage){
    const {gl}=stage;
    if(!gl.getExtension('EXT_color_buffer_float')&&!gl.getExtension('EXT_color_buffer_half_float'))return null;
    const samples=gl.getInternalformatParameter(gl.RENDERBUFFER,gl.RGBA16F,gl.SAMPLES);
    return samples?.length?new Cinema(gl,Math.min(4,samples[0])):null;
  }
  constructor(gl,samples){
    this.gl=gl;this.samples=samples;this.w=this.h=0;this.parts=[];this.textures=[];this.frames=[];
    this.basis=new Float32Array(9);this.bytes=0;
  }
  // False when this size does not fit. The stage then draws the plain picture.
  resize(w,h){
    if(w===this.w&&h===this.h)return true;
    this.forget();
    const gl=this.gl,hw=w+1>>1,hh=h+1>>1,bind=()=>{const f=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,f);this.frames.push(f);return f;};
    const fine=()=>gl.checkFramebufferStatus(gl.FRAMEBUFFER)===gl.FRAMEBUFFER_COMPLETE;
    this.scene=bind();
    for(const [format,at] of [[gl.RGBA16F,gl.COLOR_ATTACHMENT0],[gl.DEPTH_COMPONENT24,gl.DEPTH_ATTACHMENT]]){
      const part=gl.createRenderbuffer();this.parts.push(part);
      gl.bindRenderbuffer(gl.RENDERBUFFER,part);gl.renderbufferStorageMultisample(gl.RENDERBUFFER,this.samples,format,w,h);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER,at,gl.RENDERBUFFER,part);
    }
    let ok=fine();
    const make=(...a)=>{const t=texture(gl,...a);this.textures.push(t);return t;},smooth=[[gl.TEXTURE_MIN_FILTER,gl.LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR]];
    this.whole=bind();
    this.image=make(0,1,gl.RGBA16F,w,h,smooth);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,this.image,0);
    this.depth=make(11,1,gl.DEPTH_COMPONENT24,w,h,plain(gl));
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,this.depth,0);
    ok&&=fine();
    this.small=bind();
    this.light=make(12,1,gl.RGBA16F,hw,hh,plain(gl));
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,this.light,0);
    this.levels=Math.min(7,1+Math.floor(Math.log2(Math.max(hw,hh))));
    this.blaze=make(13,this.levels,gl.RGBA16F,hw,hh,[[gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR],[gl.TEXTURE_MAG_FILTER,gl.LINEAR]]);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT1,gl.TEXTURE_2D,this.blaze,0);
    gl.drawBuffers([gl.COLOR_ATTACHMENT0,gl.COLOR_ATTACHMENT1]);
    ok&&=fine();
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.activeTexture(gl.TEXTURE0);
    if(!ok){this.forget();return gl.isContextLost();}
    Object.assign(this,{w,h,hw,hh});
    return true;
  }
  // From the finished scene to the canvas.
  finish(stage,near,final){
    const {gl,w,h}=this,p=stage.projection,b=stage.basis,s=stage.stats;
    gl.bindFramebuffer(gl.READ_FRAMEBUFFER,this.scene);gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,this.whole);
    gl.blitFramebuffer(0,0,w,h,0,0,w,h,gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT,gl.NEAREST);
    gl.invalidateFramebuffer(gl.READ_FRAMEBUFFER,stage.spent);
    gl.disable(gl.BLEND);gl.disable(gl.DEPTH_TEST);gl.disable(gl.CULL_FACE);
    gl.bindVertexArray(stage.blank);
    [this.image,this.depth,this.light,this.blaze].forEach((t,i)=>{gl.activeTexture(gl.TEXTURE0+(i&&10+i));gl.bindTexture(gl.TEXTURE_2D,t);});
    const reach=-.5*p[14],end=.5-.5*p[10];
    gl.bindFramebuffer(gl.FRAMEBUFFER,this.small);gl.viewport(0,0,this.hw,this.hh);
    gl.useProgram(near.p);
    this.basis.set(b);for(let i=6;i<9;i++)this.basis[i]=-b[i];
    gl.uniformMatrix3fv(near.u.basis,false,this.basis);
    gl.uniform1f(near.u.lens,1/p[5]);gl.uniform1f(near.u.aspect,p[5]/p[0]);gl.uniform2f(near.u.span,reach,end);
    if(near.u.landOn)gl.uniform1i(near.u.landOn,stage.land?.lights?1:0);
    if(near.u['landLights[0]']&&stage.land?.lights)gl.uniformMatrix4fv(near.u['landLights[0]'],false,stage.land.lights);
    gl.drawArrays(gl.TRIANGLES,0,3);
    gl.generateMipmap(gl.TEXTURE_2D); // the blaze is the last one bound
    gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,0,w,h);
    gl.useProgram(final.p);gl.uniform2f(final.u.span,reach,end);
    gl.drawArrays(gl.TRIANGLES,0,3);
    gl.activeTexture(gl.TEXTURE0);
    s.calls+=2;
  }
  forget(){
    const gl=this.gl;
    for(const f of this.frames)gl.deleteFramebuffer(f);
    for(const p of this.parts)gl.deleteRenderbuffer(p);
    for(const t of this.textures)gl.deleteTexture(t);
    this.frames.length=this.parts.length=this.textures.length=0;this.w=this.h=0;
  }
}
export {Lamps,boxOf};
