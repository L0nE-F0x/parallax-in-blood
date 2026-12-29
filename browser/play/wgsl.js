// Parallax Play, matching programs.js and shaders/look.glsl. Keep the first
// 324 frame floats in Blood's existing layout. Linear lighting, then tone
// mapping and explicit sRGB output to a non-sRGB canvas view.
export const playLighting=`
struct Frame {
  camera: mat4x4f,
  sunSpace: mat4x4f,
  look: array<vec4f,24>,
  shining: array<vec4f,48>,
  shiningCount: vec4f,
  basis: array<vec4f,3>,
  rays: array<vec4f,3>,
  weather: vec4f,
  weatherInk: vec4f,
  land: vec4f,
  landLights: array<mat4x4f,2>,
}
@group(0) @binding(0) var<uniform> frame: Frame;
@group(0) @binding(1) var<storage,read> joints: array<vec4f>;
@group(0) @binding(2) var shadowMap: texture_depth_2d;
@group(0) @binding(3) var compareDepth: sampler_comparison;
@group(0) @binding(4) var landShadow: texture_depth_2d;
@group(0) @binding(5) var groundMap: texture_2d<f32>;
@group(0) @binding(6) var groundSampler: sampler;
@group(0) @binding(7) var<storage,read> wake: array<vec4f>;

fn eye()->vec3f {return frame.look[0].xyz;}
fn time()->f32 {return frame.look[0].w;}
fn sunWay()->vec3f {return frame.look[1].xyz;}
fn sun()->vec3f {return frame.look[2].rgb;}
fn exposure()->f32 {return frame.look[2].w;}
fn above()->vec3f {return frame.look[3].rgb;}
fn below()->vec3f {return frame.look[4].rgb;}
fn fog()->f32 {return frame.look[4].w;}
fn horizon()->vec3f {return frame.look[5].rgb;}
fn zenith()->vec3f {return frame.look[6].rgb;}
fn clouds()->f32 {return frame.look[6].w;}
fn accent()->vec3f {return frame.look[7].rgb;}
fn groundStyle()->i32 {return i32(frame.look[7].w+.5);}
fn soil()->vec3f {return frame.look[8].rgb;}
fn reach()->f32 {return frame.look[8].w;}
fn focus()->vec3f {return frame.look[10].xyz;}
fn hero()->vec4f {return frame.look[11];}
fn heroTall()->f32 {return frame.look[18].w;}
fn rain()->f32 {return frame.look[23].w;}
fn lights()->i32 {return clamp(i32(frame.shiningCount.x),0,16);}

// OpenGL camera matrices, WebGPU depth range. The fragment origin is at
// the top here, while the reference dither pattern starts at the bottom.
fn clip(p:vec4f)->vec4f {return vec4f(p.xy,.5*(p.z+p.w),p.w);}
fn pixelXY(position:vec4f)->vec2f {return vec2f(position.x,frame.basis[0].w-position.y);}
fn corner(i:u32)->vec2f {return vec2f(vec2u(i&1u,i>>1u))*2.-1.;}

// Keep the integer lattice identical across targets, including negative cells.
fn hash(p:vec2f)->f32 {
  let q=vec2u(vec2i(floor(p))+32768)*vec2u(1597334673u,3812015801u);
  let n=(q.x^q.y)*1597334673u;
  return f32((n^(n>>15u))>>8u)/16777216.;
}
fn value(p:vec2f)->f32 {
  let i=floor(p);
  let a=p-i;
  let f=a*a*(3.-2.*a);
  return mix(mix(hash(i),hash(i+vec2f(1,0)),f.x),mix(hash(i+vec2f(0,1)),hash(i+vec2f(1,1)),f.x),f.y);
}
fn speckle(p:vec2f)->f32 {return fract(52.9829189*fract(dot(p,vec2f(.06711056,.00583715))));}
fn srgb(c:vec3f)->vec3f {
  return select(12.92*c,1.055*pow(max(c,vec3f(0)),vec3f(1./2.4))-.055,c>=vec3f(.0031308));
}
// Khronos PBR Neutral with a scene-controlled depth of black.
fn curve(linear:vec3f)->vec3f {
  var c=max(linear,vec3f(0));
  let x=min(c.r,min(c.g,c.b));
  c-=frame.look[19].w*select(.04,x-6.25*x*x,x<.08);
  let peak=max(c.r,max(c.g,c.b));
  if(peak>.76){
    let fresh=1.-.24*.24/(peak+.24-.76);
    c*=fresh/peak;
    c=mix(c,vec3f(fresh),1.-1./(.15*(peak-fresh)+1.));
  }
  return srgb(min(c,vec3f(1)));
}
fn finish(c:vec3f)->vec4f {return vec4f(curve(c*exposure()),1.);}
fn skyAt(d:vec3f)->vec3f {
  let c=mix(horizon(),zenith(),pow(clamp(d.y,0.,1.),.52));
  return c+sun()*(.16*pow(max(dot(d,sunWay()),0.),7.)*(1.-.6*clouds()));
}
fn mist(p:vec3f)->f32 {
  let k=1.-exp(-pow(max(0.,distance(eye(),p)-frame.look[5].w)*fog(),1.4));
  return max(k,smoothstep(.62,.98,length(p.xz-focus().xz)/reach()));
}
// Grid-only. Reuse the otherwise idle landscape map and first matrix.
// The ordinary pipeline specializes this out unless a lamp is requested.
override spotEnabled:bool=false;
fn spotTap(s:vec3f)->f32 {
  return textureSampleCompareLevel(landShadow,compareDepth,vec2f(s.x,1.-s.y),s.z);
}
fn spotlight(p:vec3f,n:vec3f,toLight:vec3f,edge:f32)->f32 {
  let side=f32(textureDimensions(landShadow).x);
  let m=frame.landLights[0];
  let forward=(m*vec4f(p,1.)).w;
  if(forward<=0.){return 1.;}
  let span=2.*min(2.,sqrt(max(0.,1.-edge*edge))/max(.01,edge))/side;
  let slope=1.-clamp(dot(toLight,n),0.,1.);
  let q=m*vec4f(p+n*(forward*span*(.15+.75*slope)),1.);
  if(q.w<=0.){return 1.;}
  var s=q.xyz/q.w*.5+.5;
  if(any(s<=vec3f(0))||any(s>=vec3f(1))){return 1.;}
  s.z-=max(.000001,(1.-s.z)*span*.35);
  if(side<1024.){return spotTap(s);}
  let d=vec3f(.55/side,.55/side,0.);
  let e=vec3f(-d.x,d.y,0.);
  return .25*(spotTap(s+d)+spotTap(s-d)+spotTap(s+e)+spotTap(s-e));
}
fn lamps(p:vec3f,n:vec3f)->vec3f {
  var c=vec3f(0);
  for(var i=0;i<6;i++){
    let lamp=frame.look[12+i];
    let d=lamp.xyz-p;
    let q=dot(d,d);
    if(lamp.w<=0.||q>lamp.w*lamp.w){continue;}
    let fall=1.-q/(lamp.w*lamp.w);
    c+=frame.look[18+i].rgb*fall*fall*(.25+.75*max(0.,dot(n,d)*inverseSqrt(q+1e-4)));
  }
  for(var i=0;i<lights();i++){
    let a=frame.shining[3*i];
    let b=frame.shining[3*i+1];
    let e=frame.shining[3*i+2];
    let d=a.xyz-p;
    let q=dot(d,d);
    if(q>=a.w*a.w){continue;}
    var fall=1.-q/(a.w*a.w);
    let near=inverseSqrt(q+1e-4);
    fall*=fall*(.2+.8*max(0.,dot(n,d)*near));
    if(b.w>-1.5){fall*=smoothstep(b.w,e.w,-dot(d,e.xyz)*near);}
    if(spotEnabled&&i+1==i32(frame.shiningCount.y)&&fall>0.){fall*=spotlight(p,n,d*near,b.w);}
    c+=b.rgb*fall;
  }
  return c;
}

// Integrate light only on the segment of the camera ray inside the cone,
// its sphere of influence and the first opaque surface.
fn beamPath(ray:vec3f,stop:f32,lamp:vec4f,edge:f32,axis:vec4f)->f32 {
  let toLamp=lamp.xyz-eye();
  let centre=dot(toLamp,ray);
  let offset=ray*centre-toLamp;
  let side=dot(offset,offset);
  let radius2=lamp.w*lamp.w;
  let h=dot(offset,axis.xyz);
  let s=dot(ray,axis.xyz);
  let a=s*s-edge*edge;
  let b=h*s;
  let disc=h*h+a*side;
  if(side>=radius2||(a<0.&&(h<=0.||disc<=0.))){return 0.;}
  let halfChord=sqrt(radius2-side);
  var lo=max(-halfChord,-centre);
  var hi=min(halfChord,stop-centre);
  if(abs(a)<1e-6){
    if(h<=1e-7){return 0.;}
    let root=-.5*(h*h-edge*edge*side)/b;
    if(s>0.){lo=max(lo,root);}else{hi=min(hi,root);}
  }else{
    let root=edge*sqrt(disc);
    if(a<0.||s>0.){lo=max(lo,(-b+root)/a);}
    if(a<0.||s<0.){hi=min(hi,(-b-root)/a);}
  }
  if(lo>=hi){return 0.;}
  let mid=.5*(lo+hi);
  let span=.5*(hi-lo);
  let t=mid+span*vec3f(-.77459667,0.,.77459667);
  let q=side+t*t;
  let fall=max(1.-q/radius2,vec3f(0));
  let cone=smoothstep(vec3f(edge),vec3f(axis.w),(h+s*t)*inverseSqrt(max(q,vec3f(1e-9))));
  return dot(cone*fall*fall,vec3f(5.,8.,5.)/9.)*span*exp(-fog()*(centre+mid));
}
fn shafts(ray:vec3f,stop:f32)->vec3f {
  if(lights()<=0||fog()<=.009||textureDimensions(shadowMap).x<2048u){return vec3f(0);}
  var light=vec3f(0);
  for(var i=0;i<lights();i++){
    let b=frame.shining[3*i+1];
    if(b.w>0.){light+=b.rgb*beamPath(ray,stop,frame.shining[3*i],b.w,frame.shining[3*i+2]);}
  }
  light*=fog()-.009;
  let peak=max(max(light.r,light.g),light.b);
  return light*inverseSqrt(1.+64.*peak*peak);
}
fn hazed(c:vec3f,p:vec3f)->vec3f {
  let d=p-eye();
  let far=length(d);
  return mix(c,skyAt(normalize(vec3f(d.x,max(0.,d.y)*.4,d.z))),mist(p))+shafts(d/max(far,1e-5),far);
}

// Comparison filtering, with offsets expressed in the light camera's
// original bottom-up convention. Flip only the final texture lookup.
fn castSample(uv:vec2f,z:f32)->f32 {
  return textureSampleCompareLevel(shadowMap,compareDepth,vec2f(uv.x,1.-uv.y),z);
}
fn tentAt(s:vec3f,size:f32)->f32 {
  let texel=s.xy*size-.5;
  let f=fract(texel);
  let centre=floor(texel)+.5;
  let low=3.-2.*f;
  let high=1.+2.*f;
  let a=(centre-(1.-f)/low)/size;
  let b=(centre+1.+f/high)/size;
  return (low.x*(low.y*castSample(a,s.z)+high.y*castSample(vec2f(a.x,b.y),s.z))+
         high.x*(low.y*castSample(vec2f(b.x,a.y),s.z)+high.y*castSample(b,s.z)))*.0625;
}
fn castRow(x:vec3f,y:f32,z:f32,weight:vec3f)->f32 {
  return dot(weight,vec3f(castSample(vec2f(x.x,y),z),castSample(vec2f(x.y,y),z),castSample(vec2f(x.z,y),z)));
}
fn overcastAt(s:vec3f,size:f32,k:f32)->f32 {
  if(k<=0.){return tentAt(s,size);}
  let texel=s.xy*size-.5;
  let f=fract(texel);
  let centre=floor(texel)+.5;
  let low=k+(1.+k)*(1.-f);
  let high=k+(1.+k)*f;
  let mid=3.+2.*k;
  let total=4.+5.*k;
  let a=(centre-1.-k*(1.-f)/low)/size;
  let b=(centre+(1.+k+f)/mid)/size;
  let c=(centre+2.+k*f/high)/size;
  let x=vec3f(a.x,b.x,c.x);
  let weight=vec3f(low.x,mid,high.x)/total;
  let rows=vec3f(castRow(x,a.y,s.z,weight),castRow(x,b.y,s.z,weight),castRow(x,c.y,s.z,weight));
  return dot(rows,vec3f(low.y,mid,high.y)/total);
}
fn castFilter(s:vec3f,size:f32,depth:f32)->f32 {
  if(size<2048.){return tentAt(s,size);}
  let k=clamp((clouds()-.35)/.65,0.,1.);
  let soft=overcastAt(s,size,k);
  if(soft<=.0001||soft>=.9999){return soft;}
  let farLit=overcastAt(vec3f(s.xy,s.z-.25*depth),size,k);
  let ratio=clamp((1.-farLit)/max(1.-soft,.001),0.,1.);
  return mix(castSample(s.xy,s.z),soft,.2+.8*ratio);
}
// Same comparison coordinates and visibility as shaders/look.glsl.
fn castPoint(p:vec3f,n:vec3f)->vec4f {
  let slope=dot(n,sunWay());
  if(slope<=0.){return vec4f(-1,0,0,0);}
  let m=frame.sunSpace;
  let size=f32(textureDimensions(shadowMap).x);
  let scale=size*length(vec3f(m[0].x,m[1].x,m[2].x));
  if(scale<=0.){return vec4f(-2,0,0,1);}
  let texel=2./scale;
  let origin=p+n*(texel*(.1+.8*(1.-slope)));
  var s=(m*vec4f(origin,1.)).xyz*.5+.5;
  if(any(s<=vec3f(0))||any(s>=vec3f(1))){return vec4f(-2,0,0,1);}
  let depth=.5*length(vec3f(m[0].z,m[1].z,m[2].z));
  s.z-=.30*texel*depth;
  let rim=max(abs(s.x-.5),abs(s.y-.5));
  return vec4f(s,mix(castFilter(s,size,depth),1.,smoothstep(.42,.5,rim)));
}
fn castAt(p:vec3f,n:vec3f)->f32 {return castPoint(p,n).w;}
fn landSample(uv:vec2f,z:f32)->f32 {
  return textureSampleCompareLevel(landShadow,compareDepth,vec2f(uv.x,1.-uv.y),z);
}
fn landTile(q:vec3f,which:f32,pixel:vec2f)->f32 {
  let uv=vec2f((clamp(q.x,.002,.998)+which)*.5,q.y);
  let texel=1./vec2f(textureDimensions(landShadow));
  let turn=6.2831853*speckle(pixel);
  let a=vec2f(cos(turn),sin(turn))*texel*1.3;
  let b=vec2f(-a.y,a.x);
  return .25*(landSample(uv+a,q.z)+landSample(uv-a,q.z)+landSample(uv+b,q.z)+landSample(uv-b,q.z));
}
fn landShade(p:vec3f,n:vec3f,pixel:vec2f)->f32 {
  var q=.5+.5*(frame.landLights[0]*vec4f(p+n*.07,1.)).xyz;
  var e=abs(q-.5);
  if(max(e.x,max(e.y,e.z))<.488){return landTile(q,0.,pixel);}
  q=.5+.5*(frame.landLights[1]*vec4f(p+n*.34,1.)).xyz;
  e=abs(q-.5);
  let edge=max(e.x,max(e.y,e.z));
  if(edge>=.49){return 1.;}
  return mix(landTile(q,1.,pixel),1.,smoothstep(.40,.49,edge));
}
fn sunlit(p:vec3f,n:vec3f,pixel:vec2f)->f32 {
  return sunMix(p,n,pixel,castAt(p,n));
}
fn sunMix(p:vec3f,n:vec3f,pixel:vec2f,map:f32)->f32 {
  var shade=map;
  if(frame.land.z>0.){shade=min(shade,landShade(p,n,pixel));}
  return mix(1.,shade,frame.look[1].w);
}

// Leave the lower rim of foreground occluders intact below the hero.
fn opened(p:vec3f,pixel:vec2f,inside:bool)->bool {
  if(heroTall()<=0.){return false;}
  let way=hero().xyz+vec3f(0.,.5*heroTall(),0.)-eye();
  let d=p-eye();
  let far=length(way);
  let along=dot(d,way)/far;
  if(along<=0.||(along>=far&&!inside)){return false;}
  let off=length(d-way*(along/far))*far/(along*heroTall());
  if(inside){return off<.95;}
  let cut=(1.-smoothstep(.48,.95,off))*smoothstep(.15,.5,(far-along)/heroTall())*smoothstep(.02,.2,(p.y-hero().y)/heroTall());
  return cut>speckle(pixel);
}

// For streamed scenery lighting is floor-relative, but the shadow cameras
// project from the physical height of the tile in the combined scene.
fn surfaceLight(at:vec3f,n:vec3f,v:vec3f,paint:vec3f,roughness:f32,metal:f32,cavity:f32,foot:f32,pixel:vec2f,landOffset:f32)->vec3f {
  let wet=abs(rain())*smoothstep(-.25,.86,n.y);
  let c=paint*(1.-.26*wet*(1.-metal));
  let rough=clamp(roughness*(1.-.55*wet),.09,1.);
  let nl=max(dot(n,sunWay()),0.);
  let nv=clamp(dot(n,v),.02,1.);
  var direct=0.;
  if(nl>0.){direct=nl*sunlit(at+vec3f(0.,landOffset,0.),n,pixel);}
  let settle=cavity*mix(.58,1.,smoothstep(0.,.55,at.y-foot));
  let ambient=mix(below(),above(),.5+.5*n.y)*settle;
  let glow=lamps(at,n);
  let h=normalize(v+sunWay());
  let a=rough*rough;
  let nh=max(dot(n,h),0.);
  let d=nh*nh*(a*a-1.)+1.;
  let lobe=a*a/(d*d*(.5+rough)*4.*max(.12,pow(max(dot(sunWay(),h),0.),2.)));
  let f0=mix(vec3f(.04),c,metal);
  let fresnel=f0+(max(vec3f(1.-rough),f0)-f0)*pow(1.-nv,5.);
  let r=reflect(-v,n);
  let mirror=mix(below()*.8,skyAt(vec3f(r.x,abs(r.y),r.z)),smoothstep(-.25,.2,r.y));
  var color=c*(1.-metal)*(ambient+sun()*direct+glow);
  color+=min(lobe,6.)*f0*sun()*direct+mirror*fresnel*settle*(1.-.45*rough);
  color+=c*metal*(ambient*.35+glow*.6);
  return color+above()*c*(.42*pow(1.-nv,3.)*(.4+.6*max(0.,n.y+.3)));
}
`;

export const playWGSL=playLighting+`
struct Material {
  baseMask: vec4f,
  emission: vec4f,
  surface: vec4f,
  mapFactors: vec4f,
}
@group(1) @binding(0) var<uniform> material: Material;
@group(1) @binding(1) var albedo: texture_2d<f32>;
@group(1) @binding(2) var detailMap: texture_2d<f32>;
@group(1) @binding(3) var surfaceMap: texture_2d<f32>;
@group(1) @binding(4) var emissionMap: texture_2d<f32>;
@group(1) @binding(5) var tile: sampler;

struct Model {
  @location(0) position: vec3f,
  @location(1) normal: vec3f,
  @location(2) color: vec3f,
  @location(3) uv: vec2f,
  @location(4) rowX: vec4f,
  @location(5) rowY: vec4f,
  @location(6) rowZ: vec4f,
  @location(7) tint: vec4f,
  @location(8) effect: vec4f,
  @location(9) bones: vec4u,
  @location(10) weights: vec4f,
  @location(11) actor: f32,
}
struct Pose {point:vec3f, normal:vec3f}
fn safeNormal(n:vec3f)->vec3f {return n*inverseSqrt(max(1e-18,dot(n,n)));}
fn bend(v:Model)->Pose {
  if(v.actor<-.5){return Pose(v.position,v.normal);}
  // Three affine rows per joint. The row pitch is measured in vec4s.
  let row=u32(v.actor+.5)*u32(frame.basis[1].w);
  var a=vec4f(0);
  var b=vec4f(0);
  var c=vec4f(0);
  for(var k=0;k<4;k++){
    let w=v.weights[k];
    if(w<=0.){continue;}
    let x=row+v.bones[k]*3u;
    a+=w*joints[x];
    b+=w*joints[x+1u];
    c+=w*joints[x+2u];
  }
  let p=vec4f(v.position,1.);
  let n=v.normal;
  let normal=vec3f(dot(cross(b.xyz,c.xyz),n),dot(cross(c.xyz,a.xyz),n),dot(cross(a.xyz,b.xyz),n));
  return Pose(vec3f(dot(a,p),dot(b,p),dot(c,p)),safeNormal(normal));
}
fn worldPose(v:Model)->Pose {
  let pose=bend(v);
  let p=vec4f(pose.point,1.);
  let at=vec3f(dot(v.rowX,p),dot(v.rowY,p),dot(v.rowZ,p));
  let a=vec3f(v.rowX.x,v.rowY.x,v.rowZ.x);
  let b=vec3f(v.rowX.y,v.rowY.y,v.rowZ.y);
  let c=vec3f(v.rowX.z,v.rowY.z,v.rowZ.z);
  let n=cross(b,c)*pose.normal.x+cross(c,a)*pose.normal.y+cross(a,b)*pose.normal.z;
  return Pose(at,safeNormal(n));
}

struct DepthVarying {
  @builtin(position) position: vec4f,
  @location(0) @interpolate(flat) dissolve: f32,
}
@vertex fn depthVS(v:Model)->DepthVarying {
  return DepthVarying(clip(frame.sunSpace*vec4f(worldPose(v).point,1.)),v.effect.y);
}
@fragment fn depthFS(v:DepthVarying){
  if(v.dissolve>.35){discard;}
}
struct ModelVarying {
  @builtin(position) position: vec4f,
  @location(0) at: vec3f,
  @location(1) facing: vec3f,
  @location(2) paint: vec3f,
  @location(3) coord: vec2f,
  @location(4) @interpolate(flat) fx: vec4f,
  @location(5) @interpolate(flat) opens: f32,
}
@vertex fn modelVS(v:Model)->ModelVarying {
  let pose=worldPose(v);
  return ModelVarying(clip(frame.camera*vec4f(pose.point,1.)),pose.point,pose.normal,v.color*v.tint.rgb,v.uv,v.effect,v.tint.a);
}
fn bumped(at:vec3f,coord:vec2f,normal:vec3f,detail:vec3f)->vec3f {
  let dx=dpdx(at);
  let dy=dpdy(at);
  let u=dpdx(coord);
  let v=dpdy(coord);
  let det=u.x*v.y-u.y*v.x;
  if(abs(det)<1e-13){return normal;}
  var tangent=(dx*v.y-dy*u.y)*sign(det);
  tangent-=normal*dot(tangent,normal);
  if(dot(tangent,tangent)<1e-18){return normal;}
  tangent=normalize(tangent);
  var bitangent=cross(normal,tangent);
  bitangent*=sign(dot(bitangent,(dy*u.x-dx*v.x)*sign(det)));
  let n=mat3x3f(tangent,bitangent,normal)*detail;
  if(dot(n,n)<1e-18){return normal;}
  return normalize(n);
}
fn waitingGoal(lit:vec3f,glow:vec3f)->vec3f {
  let luma=vec3f(.2126,.7152,.0722);
  let dim=smoothstep(.21,.62,dot(glow,luma));
  let quiet=vec3f(.76,.85,1.)*min(.07,.11*dot(lit,luma)+.018);
  return mix(lit+glow*.025,quiet,dim);
}
fn coverage(at:vec3f,fx:vec4f,opens:f32,pixel:vec2f,front:bool)->f32 {
  var burn=0.;
  if(fx.y>0.){
    let noise=value(at.xz*7.+at.y*5.)*.6+value(at.yx*13.+at.z*9.)*.4;
    if(noise<fx.y){discard;}
    burn=1.-smoothstep(fx.y,fx.y+.16,noise);
  }
  if(opens>.5&&opened(at,pixel,!front)){discard;}
  return burn;
}
fn modelNormal(v:ModelVarying,front:bool)->vec3f {
  let n=normalize(select(-v.facing,v.facing,front));
  if((u32(material.baseMask.w)&2u)==0u){return n;}
  let detail=textureSample(detailMap,tile,v.coord).rgb*2.-1.;
  return bumped(v.at,v.coord,n,vec3f(detail.xy*material.mapFactors.x,detail.z));
}
@fragment fn modelFS(v:ModelVarying,@builtin(front_facing) front:bool)->@location(0) vec4f {
  let mask=u32(material.baseMask.w);
  let base=material.baseMask.rgb;
  let factors=material.mapFactors;
  let surface=material.surface;
  let at=v.at;
  let pixel=pixelXY(v.position);
  let fx=v.fx;
  // Only uniform texture masks branch before sampling and derivatives.
  var tex=vec3f(1);
  if((mask&1u)!=0u){tex=textureSample(albedo,tile,v.coord).rgb;}
  let c=base*v.paint*tex;
  let n=modelNormal(v,front);
  var finishFactors=surface.xy;
  var cavity=1.;
  if((mask&4u)!=0u){
    let orm=textureSample(surfaceMap,tile,v.coord).rgb;
    cavity=mix(1.,orm.r,factors.y);
    finishFactors=select(finishFactors*orm.gb,factors.zw,factors.zw>=vec2f(0));
  }
  var glow=material.emission.rgb;
  if((mask&8u)!=0u){glow*=textureSample(emissionMap,tile,v.coord).rgb;}
  let burn=coverage(at,fx,v.opens,pixel,front);
  var color=c;
  if(surface.w<.5){
    color=surfaceLight(at,n,normalize(eye()-at),c,finishFactors.x,finishFactors.y,cavity,fx.w,pixel,0.);
  }
  let emission=glow+surface.z*tex*base;
  if(v.opens>1.5){color=waitingGoal(color,emission);}else{color+=emission;}
  color+=c*fx.z;
  color=mix(color,mix(vec3f(1),vec3f(1.,.24,.2),.45)*1.25,clamp(fx.x,0.,1.)*.82);
  return finish(hazed(color+accent()*burn*2.4,at));
}

// The fullscreen triangle covers the viewport without an internal edge.
struct ViewRay {
  @builtin(position) position:vec4f,
  @location(0) ray:vec3f,
}
@vertex fn skyVS(@builtin(vertex_index) index:u32)->ViewRay {
  let q=vec2f(select(-1.,3.,index==1u),select(-1.,3.,index==2u));
  let ray=frame.rays[0].xyz*q.x+frame.rays[1].xyz*q.y-frame.rays[2].xyz;
  return ViewRay(vec4f(q,1.,1.),ray);
}
fn skyView(d:vec3f)->vec3f {
  var c=skyAt(d);
  let beam=shafts(d,reach());
  if(d.y<=0.){
    let bottom=select(horizon(),mix(horizon(),zenith(),.75)*.55,groundStyle()%16==5);
    return beam+mix(c,bottom,smoothstep(0.,.85,-d.y));
  }
  let s=dot(d,sunWay());
  let night=frame.look[3].w;
  c+=mix(vec3f(1.,.93,.78),vec3f(.75,.85,1.),night)*
      (smoothstep(.9991,.9995,s)*mix(2.2,1.,night)+.35*pow(max(s,0.),420.));
  if(night>.2){
    let g=vec2f(atan2(d.x,d.z)*46.,d.y*52.);
    let f=fract(g)-.5;
    let h=hash(g);
    c+=vec3f(.8,.88,1.)*step(.945,h)*(1.-smoothstep(.02,.16,length(f)))*
        (.4+.6*sin(time()*(1.+h*3.)+h*90.))*night*smoothstep(.02,.2,d.y);
  }
  let p=d.xz/(d.y+.16)*1.5+time()*.006;
  var cloud=value(p)*.5+value(p*2.1+3.)*.3+value(p*4.3+9.)*.2;
  cloud=smoothstep(.63-.3*clouds(),.92-.22*clouds(),cloud)*smoothstep(.02,.26,d.y);
  return beam+mix(c,mix(horizon()*1.05+sun()*.12,vec3f(dot(horizon(),vec3f(.33))),.3),cloud*mix(.7,.22,night));
}
@fragment fn skyFS(v:ViewRay)->@location(0) vec4f {
  let dither=(speckle(pixelXY(v.position))-.5)/255.;
  return finish(skyView(normalize(v.ray)))+vec4f(vec3f(dither),0.);
}

// Incoming rain and its ground impact use the same clock and cell hash.
const rainCell=.56;
struct Landing {hit:vec2f,strength:f32,age:f32}
fn landing(cell:vec2f)->Landing {
  let t=frame.look[22].w*.74+hash(cell);
  let key=cell+floor(t)*vec2f(31.,7.);
  let hit=(cell+.26+.48*vec2f(hash(key+21.),hash(key+73.)))*rainCell;
  let strength=smoothstep(0.,.1,rain()-.9*hash(key-41.));
  return Landing(hit,strength,(fract(t)-.80)/.74);
}
struct Air {
  @builtin(position) position:vec4f,
  @location(0) q:vec2f,
  @location(1) @interpolate(flat) color:vec4f,
  @location(2) @interpolate(flat) drop:u32,
}
fn streak(index:u32,instance:u32)->Air {
  // Ten quads per instance. Select lattice cells in a coprime order.
  let vertex=index%6u;
  let j=array<u32,6>(0,1,2,2,1,3)[vertex];
  let q=corner(j);
  let i=((instance*10u+index/6u)*1013u)%2600u;
  let low=floor(focus().xz/rainCell)-vec2f(26.,25.);
  let box=vec2f(52.,50.);
  let offset=vec2f(vec2u(i%52u,i/52u))-low;
  let cell=low+(offset-box*floor(offset/box));
  let drop=landing(cell);
  let hidden=Air(clip(frame.camera*vec4f(focus(),1.)),q,vec4f(0),1u);
  if(drop.strength==0.||drop.age>=0.){return hidden;}
  let speed=vec3f(1.7,-7.7-hash(cell+17.)*2.2,.48);
  let at=vec3f(drop.hit.x,0.,drop.hit.y)+speed*drop.age;
  let dist=length(at-eye());
  let behind=smoothstep(-4.,2.,dist-length(focus()-eye()));
  var a=drop.strength*smoothstep(2.5,7.,dist)*smoothstep(0.,.35,at.y);
  a*=(1.-smoothstep(8.,10.,at.y))*(1.-smoothstep(11.,13.7,length(drop.hit-focus().xz)));
  a*=mix(.10,.31,behind)*(.65+.35*hash(cell+211.));
  if(a<=.0001){return hidden;}
  let tint=vec3f(.54,.65,.80)+.08*sun()+.25*lamps(at,vec3f(0,1,0));
  let world=at+frame.basis[0].xyz*q.x*(.004+.00092*dist)+speed*q.y*mix(.008,.017,behind);
  return Air(clip(frame.camera*vec4f(world,1.)),q,vec4f(min(tint,vec3f(1)),a),1u);
}
@vertex fn airVS(@location(0) seed:vec4f,@builtin(vertex_index) index:u32,@builtin(instance_index) instance:u32)->Air {
  if(rain()>0.){return streak(index,instance);}
  let q=corner(index);
  let weather=frame.weather;
  let box=vec3f(34.,13.,34.);
  var p=seed.xyz*box;
  p.y-=time()*weather.x*(.6+.8*seed.w);
  p.x+=sin(time()*.5+seed.w*40.)*weather.y+weather.y*.4*time();
  p.z+=cos(time()*.37+seed.w*60.)*weather.y;
  let low=vec3f(focus().x,0.,focus().z)-box*vec3f(.5,0.,.5);
  p=low+((p-low)-box*floor((p-low)/box));
  let pulse=mix(1.,.5+.5*sin(time()*(1.4+seed.w*2.)+seed.w*90.),weather.w);
  let seen=(1.-smoothstep(.36,.5,max(abs(p.x-focus().x),abs(p.z-focus().z))/box.x))*
            pulse*smoothstep(0.,1.2,p.y)*(1.-smoothstep(10.,13.,p.y));
  let color=vec4f(frame.weatherInk.rgb,frame.weatherInk.a*seen);
  let world=p+(frame.basis[0].xyz*q.x+frame.basis[1].xyz*q.y)*(weather.z*(.5+seed.w));
  return Air(clip(frame.camera*vec4f(world,1.)),q,color,0u);
}
@fragment fn airFS(v:Air)->@location(0) vec4f {
  let q=v.q;
  if(v.drop==1u){
    let fade=v.color.a*(1.-q.x*q.x)*(1.-q.y*q.y);
    return vec4f(v.color.rgb*fade,fade);
  }
  let a=pow(max(0.,1.-length(q)),1.6)*v.color.a;
  return vec4f(v.color.rgb*a,a*.25);
}

// Streaks, badges, clouds, rings, beams and decals use premultiplied ink.
struct Sprite {
  @builtin(position) position:vec4f,
  @location(0) q:vec2f,
  @location(1) at:vec3f,
  @location(2) @interpolate(flat) color:vec4f,
  @location(3) @interpolate(flat) kind:vec2f,
  @location(4) @interpolate(flat) anchor:vec3f,
}
@vertex fn spriteVS(@location(0) place:vec4f,@location(1) ink:vec4f,@location(2) form:vec4f,
                    @builtin(vertex_index) index:u32)->Sprite {
  let q=corner(index);
  let c=cos(form.x);
  let s=sin(form.x);
  let r=vec2f(q.x*c-q.y*s,q.x*s+q.y*c)*place.w;
  var at=place.xyz;
  if(form.w<.5){at+=frame.basis[0].xyz*r.x+frame.basis[1].xyz*r.y;}
  else if(form.w<1.5){at+=vec3f(r.x,0.,-r.y);}
  else{at+=frame.basis[0].xyz*q.x*place.w+vec3f(0.,(q.y+1.)*form.x,0.);}
  return Sprite(clip(frame.camera*vec4f(at,1.)),q,at,ink,form.yz,place.xyz);
}
fn amberStreak(q:vec2f,ink:vec3f,px:f32)->vec4f {
  let t=.5+.5*q.y;
  let aa=clamp(.46*px,.025,.22);
  let span=(.045+.32*t)*(1.-smoothstep(.71,1.,t));
  let d=abs(q.x);
  let coverage=(1.-smoothstep(span-aa,span+aa,d))*smoothstep(0.,.15,t)*(1.-smoothstep(.86,1.,t));
  let core=(1.-smoothstep(.12*span,.44*span+aa,d))*smoothstep(.12,.64,t);
  return vec4f(mix(vec3f(.68,.080,.008),ink,core),coverage);
}
fn lockVisibility(at:vec3f)->f32 {
  if(heroTall()<=0.){return 1.;}
  let aim=hero().xyz+vec3f(0.,.5*heroTall(),0.)-eye();
  let distanceToHero=max(.001,length(aim));
  let d=at-eye();
  let t=max(0.,dot(aim,d))/(distanceToHero*distanceToHero);
  let radius=max(.38,max(.42*heroTall(),hero().w))*t;
  return smoothstep(radius+.05,radius+.30,length(d-aim*t));
}
fn gateMark(p:vec2f,locked:bool,px:vec2f)->vec4f {
  let aa=clamp(.7*max(px.x,px.y),.009,.22);
  var edge=0.;
  var hole=1.;
  var face=vec3f(0);
  if(locked){
    let d=abs(p+vec2f(0.,.28))-vec2f(.50,.33);
    let body=length(max(d,vec2f(0)))+min(max(d.x,d.y),0.)-.095;
    let shackle=abs(length(vec2f(p.x,max(0.,p.y-.33)))-.37)-.109;
    edge=min(body,max(shackle,-p.y));
    hole=min(length(p+vec2f(0.,.22))-.17,max(abs(p.x)-.084,abs(p.y+.41)-.14));
    face=vec3f(.61,.69,.74);
  }else{
    edge=max(abs(length(p)-.86)-.062,.37-abs(p.x));
    face=vec3f(.28,.35,.42);
  }
  let outline=select(.042,.105,locked);
  let a=1.-smoothstep(-aa,aa,edge-outline);
  let fill=1.-smoothstep(-aa,aa,max(edge,-hole));
  return vec4f(mix(vec3f(.005,.012,.028),face,fill),a);
}
@fragment fn spriteFS(v:Sprite)->@location(0) vec4f {
  let q=v.q;
  let px=fwidth(q);
  let r=length(q);
  let k=i32(v.kind.x+.5);
  var a=0.;
  if(k==12){
    let ink=amberStreak(q,v.color.rgb,px.x);
    a=ink.a*v.color.a*(1.-mist(v.at));
    return vec4f(curve(ink.rgb*exposure())*a,a);
  }
  if(k==10||k==11){
    var badge=gateMark(q,k==11,px);
    if(k==11){badge.a*=lockVisibility(v.anchor);}
    return vec4f(curve(badge.rgb*exposure())*badge.a,badge.a);
  }
  switch k {
    case 13:{
      let noise=value(q*2.6+v.at.xz)-.5;
      let tuft=1.-smoothstep(.25,1.,r+.5*noise);
      a=.86*tuft*(1.-smoothstep(.82,.99,r))*smoothstep(0.,.17,v.at.y);
    }
    case 0:{a=pow(max(0.,1.-r),2.2);}
    case 1:{a=1.-smoothstep(.8,1.,r);}
    case 2:{a=(1.-smoothstep(0.,.1,abs(r-.86)))+.16*smoothstep(.2,.86,r)*step(r,.86);}
    case 3:{a=1.-smoothstep(.55,1.,abs(q.x)*3.4+abs(q.y));}
    case 4:{let e=abs(q);a=max(0.,1.-r)*(.05/(e.x*e.y*6.+.05));}
    case 5:{a=(1.-smoothstep(.25,1.,r+.55*(value(q*2.6+v.at.xz)-.5)))*.8;}
    case 6:{a=step(max(abs(q.x)*1.5,abs(q.y)),.95);}
    case 7:{let y=q.y*.5+.5;a=pow(max(0.,1.-abs(q.x)),1.5)*(1.-y)*(1.-y);}
    case 8:{a=1.-smoothstep(.1,1.,r);}
    default:{
      let t=atan2(q.y,q.x);
      a=(1.-smoothstep(.02,.07,abs(r-.9)))*step(.32,fract(t*1.9098593))+(1.-smoothstep(.015,.05,abs(r-.74)))*.7;
    }
  }
  a*=v.color.a*(1.-mist(v.at));
  if(a<.004){discard;}
  var c=v.color.rgb*exposure();
  c=c/(1.+max(0.,max(c.r,max(c.g,c.b))-1.)*.6);
  return vec4f(srgb(c)*a,a*(1.-v.kind.y));
}

// Tufts follow the focus in a wrapping patch. Only their roots sample the
// land texture so a road, bank or tree canopy suppresses the whole tuft.
fn fertile(p:vec2f)->f32 {
  if(frame.land.z<=0.){return 1.;}
  let m=textureSampleLevel(groundMap,groundSampler,(p-frame.land.xy)/frame.land.z,0.);
  return smoothstep(3.2,5.,(1.-m.r)*32.)*step((m.b-.5)*64.,-7.)*(1.-smoothstep(.15,.5,m.a));
}
struct Grass {
  @builtin(position) position:vec4f,
  @location(0) at:vec3f,
  @location(1) paint:vec3f,
}
@vertex fn grassVS(@location(0) blade:vec3f,@location(1) tuft:vec4f)->Grass {
  return grassVertex(blade,tuft);
}
fn grassVertex(blade:vec3f,tuft:vec4f)->Grass {
  let patchSize=46.;
  let home=tuft.xy*patchSize;
  let p=home+patchSize*floor((focus().xz-home)/patchSize+.5);
  let away=distance(p,focus().xz)/patchSize*2.;
  let clump=smoothstep(.3,.62,value(p*.32));
  var grow=tuft.w*clump*(1.-smoothstep(.78,.98,away));
  if(smoothstep(.77,.86,value(p*.21+31.))>.3){grow=0.;}
  grow*=fertile(p);
  let c=cos(tuft.z);
  let s=sin(tuft.z);
  let sway=sin(time()*1.9+p.x*.6+p.y*.4)*.09+sin(time()*4.3+p.x*2.)*.025;
  var v=vec3f(blade.x*c-blade.z*s,blade.y,blade.x*s+blade.z*c)*grow*.42;
  v+=vec3f(sway,0.,sway*.6)*blade.y*blade.y*grow;
  let push=p-hero().xz;
  let near=1.-smoothstep(.2,1.05,length(push));
  if(hero().y<.6){
    let displacement=normalize(push+1e-3)*near*.34*blade.y;
    v+=vec3f(displacement.x,0.,displacement.y);
    v.y*=1.-.55*near;
  }
  let bloom=step(.93,fract(tuft.z*7.13))*step(.9,blade.y);
  let root=soil()*vec3f(.62,.76,.55);
  let tip=soil()*mix(vec3f(1.35,1.32,.8),vec3f(1.05,1.25,.95),fract(tuft.z*3.7));
  let flower=mix(vec3f(1.,.85,.35),vec3f(1.,.55,.7),step(.5,fract(tuft.z*31.)));
  let paint=mix(mix(root,tip,blade.y),flower,bloom);
  let at=select(vec3f(0.,-1.,0.),vec3f(p.x+v.x,v.y,p.y+v.z),grow>.02);
  return Grass(clip(frame.camera*vec4f(at,1.)),at,paint);
}
@fragment fn grassFS(v:Grass)->@location(0) vec4f {
  let up=vec3f(0,1,0);
  let direct=sunlit(v.at,up,pixelXY(v.position));
  return finish(hazed(v.paint*(above()+sun()*direct*max(.2,sunWay().y)+lamps(v.at,up)),v.at));
}

// Ground filtering operates in metres, with w the width of a pixel in XZ.
fn rule(p:vec2f,cell:f32,width:f32,w:vec2f)->f32 {
  let d=abs(fract(p/cell-.5)-.5)*cell;
  let k=1.-smoothstep(vec2f(width),vec2f(width)+w*1.2,d);
  return max(k.x,k.y)*clamp(1.6-max(w.x,w.y)*6./cell,0.,1.);
}
fn band(d:f32,width:f32,w:f32)->f32 {return 1.-smoothstep(width,width+w*1.3,abs(d));}

// Packed signed millimetres from play.water_tick. Interpolate both height
// and its gradient with the same Catmull-Rom spline across cell boundaries.
fn waveHeight(cell:vec2i)->f32 {
  let i=u32(clamp(cell.y,0,9)*10+clamp(cell.x,0,9));
  let word=u32(wake[1u+(i>>3u)][(i>>1u)&3u]);
  return (f32((word>>(8u*(i&1u)))&255u)-127.)*.001;
}
fn waveCurve(t:f32)->vec4f {
  return .5*vec4f(t*(-1.+t*(2.-t)),2.+t*t*(3.*t-5.),t*(1.+t*(4.-3.*t)),t*t*(t-1.));
}
fn waveTangent(t:f32)->vec4f {
  return .5*vec4f(-1.+t*(4.-3.*t),t*(9.*t-10.),1.+t*(8.-9.*t),t*(3.*t-2.));
}
struct Disturbance {slope:vec2f, foam:f32, hollow:f32}
fn rippleWater(p:vec2f,detail:f32)->Disturbance {
  let radius=length(p-hero().xz);
  if(radius>=3.){return Disturbance();}
  let cell=(p-wake[13].zw)/.75;
  let base=vec2i(floor(cell))-1;
  let f=fract(cell);
  let wx=waveCurve(f.x);
  let wz=waveCurve(f.y);
  let dx=waveTangent(f.x);
  var h:vec4f;
  var s:vec4f;
  for(var j=0;j<4;j++){
    let a=base+vec2i(0,j);
    let row=vec4f(waveHeight(a),waveHeight(a+vec2i(1,0)),waveHeight(a+vec2i(2,0)),waveHeight(a+vec2i(3,0)));
    h[j]=dot(wx,row);
    s[j]=dot(dx,row);
  }
  let y=dot(h,wz);
  let gradient=vec2f(dot(s,wz),dot(h,waveTangent(f.y)))/.75;
  let fade=detail*(1.-smoothstep(2.15,3.,radius));
  let grain=value(p*9.+vec2f(.53,-.46)*time());
  let crest=y+.085*length(gradient)+.007*(grain-.5);
  let ridge=1.-smoothstep(.003,.015,abs(crest-.025));
  let sheet=smoothstep(.015,.07,crest);
  let foam=fade*(.61*ridge+.46*sheet)*(.3+.7*smoothstep(.25,.72,grain));
  return Disturbance(-3.4*fade*gradient,foam,fade*smoothstep(.007,.08,-y));
}
// Find the nearest span of the boat's actual path, also at sharp turns.
fn pathWater(p:vec2f,px:f32,detail:f32)->Disturbance {
  var best=1e5;
  var delta=vec2f(0);
  var widthEnergy=vec2f(0);
  var cap=0.;
  for(var i=1;i<=12;i++){
    let a=wake[i];
    let b=wake[i+1];
    let ab=b.xy-a.xy;
    let chord=dot(ab,ab);
    if(chord<.000001||a.w+b.w<=.001){continue;}
    let t=dot(p-a.xy,ab)/chord;
    let u=clamp(t,0.,1.);
    let d=p-a.xy-u*ab;
    let q=dot(d,d);
    if(q<best){
      best=q;
      delta=d;
      widthEnergy=mix(a.zw,b.zw,u);
      cap=select(1.,1.-smoothstep(.02,.23,max(-t,0.)*sqrt(chord)),i==1);
    }
  }
  if(best>=3.25){return Disturbance();}
  let dist=sqrt(best+.000001);
  let width=widthEnergy.x;
  let broken=value(p*5.4+vec2f(time()*.47,-time()*.52));
  let drift=value(p*2.7+vec2f(-time()*.26,time()*.32));
  let crest=dist-width+(.052+.095*width)*(broken-.5)+.11*width*(drift-.5);
  let amp=cap*min(1.2,widthEnergy.y)*detail*smoothstep(.08,.43,length(p-hero().xz));
  let edge=.035+.85*px;
  let ridge=band(crest,edge,px+.038);
  let ribbon=band(crest+.147,.012,px+.046);
  let ripples=band(crest-.19,.013,px+.086);
  let glint=smoothstep(.24,.78,broken)*(.68+.32*drift);
  let froth=band(crest+.034,.08,px+.10)*smoothstep(.57,.78,value(p*18.+time()*.28));
  let foam=amp*(ridge*(.19+.72*glint)+.37*froth+.20*glint*ribbon+.17*ripples);
  let hollow=amp*band(crest+.088,.045,px+.07);
  let slope=(delta/dist)*amp*(.43*ridge-.30*ribbon-.16*ripples);
  return Disturbance(slope,foam,hollow);
}
struct Water {normal:vec3f, bed:vec3f, extra:vec3f}
fn disturbedWater(p:vec2f,px:f32,normal:vec3f,bed:vec3f)->Water {
  let detail=1.-smoothstep(.09,.25,px);
  if(detail<=0.||wake[0].x>=wake[0].z||any(p<wake[0].xy)||any(p>wake[0].zw)){
    return Water(normal,bed,vec3f(0));
  }
  var wave:Disturbance;
  if(wake[15].w>.5){wave=rippleWater(p,detail);}else{wave=pathWater(p,px,detail);}
  var extra=vec3f(0);
  // The arc facing the damage source shares the wake's coordinate space.
  if(wake[14].w>0.){
    let age=wake[14].z;
    let q=p-wake[14].xy;
    let d=sqrt(dot(q,q)+.000001);
    let facing=dot(q/d,wake[15].xy);
    let ring=d-.16-1.18*age*(1.65-age*.65);
    let pulse=detail*min(1.3,wake[14].w)*(1.-smoothstep(.16,1.,age))*smoothstep(-.58,.1,facing);
    let splash=band(ring,.035,px+.063)*pulse;
    wave.slope+=q/d*splash*.6;
    extra+=vec3f(1.,.65,.36)*splash*.70;
    wave.foam+=.45*splash;
  }
  let n=normalize(normal+vec3f(wave.slope.x,0.,wave.slope.y));
  return Water(n,bed*(1.-.52*wave.hollow),extra+vec3f(.59,.90,1.)*.68*wave.foam);
}
struct Film {n:vec3f, amount:f32}
fn filmAt(p:vec2f,px:f32,detail:bool,normal:vec3f)->Film {
  let film=smoothstep(.39,.67,.72*value(p*.47)+.28*value(p*2.3));
  var n=normal;
  if(detail&&px<.085){
    var wave=(vec2f(value(p*7.3),value(p*8.7+3.))-.5)*mix(.23,.085,film);
    if(rain()>0.){
      let drop=landing(floor(p/rainCell));
      let age=drop.age;
      if(age>0.&&age<.26){
        let d=p-drop.hit;
        let r=length(d);
        let delta=r-.5*age;
        let width=.013+px;
        let slope=delta/width*(1.-smoothstep(0.,1.6*width,abs(delta)));
        wave+=d/max(r,.001)*slope*.65*drop.strength*(1.-age/.26)*smoothstep(0.,.03,age);
      }
    }
    n=normalize(n+vec3f(wave.x,0.,wave.y)*abs(rain())*(1.-smoothstep(.022,.085,px)));
  }
  return Film(n,film);
}
fn lamplight(at:vec3f,ray:vec3f,film:f32)->vec3f {
  var shine=vec3f(0);
  for(var i=0;i<lights();i++){
    let lamp=frame.shining[3*i];
    let ink=frame.shining[3*i+1];
    let axis=frame.shining[3*i+2];
    let d=lamp.xyz-at;
    let q=dot(d,d);
    let rr=lamp.w*lamp.w;
    if(q>=rr||d.y<=0.){continue;}
    let l=d*inverseSqrt(q+1e-4);
    var fall=1.-q/rr;
    fall*=fall;
    if(ink.w>-1.5){fall*=smoothstep(ink.w,axis.w,-dot(l,axis.xyz));}
    if(spotEnabled&&i+1==i32(frame.shiningCount.y)&&fall>0.){fall*=spotlight(at,vec3f(0,1,0),l,ink.w);}
    let spread=(1.-dot(l,ray))*mix(25.,140.,film);
    shine+=ink.rgb*fall/(1.+spread*spread);
  }
  return shine*inverseSqrt(1.+dot(shine,shine)*.10);
}
fn footMark(color:vec3f,delta:vec2f,radius:f32,w:vec2f,px:f32,rim:f32,dry:f32)->vec3f {
  if(heroTall()<=0.||px>=.09||radius>.68||radius<.44||dry<=0.){return color;}
  let width=dot(abs(delta),w)/radius;
  let line=clamp((.012+.5*width-abs(radius-.558))/width,0.,min(1.,.024/width));
  var cover=(1.-smoothstep(.045,.09,px))*(1.-smoothstep(.02,.40,abs(hero().y)));
  cover*=smoothstep(0.,.2,heroTall())*(1.-smoothstep(-.35,-.14,rim))*dry;
  let tone=.34+.46*smoothstep(.03,.33,dot(color,vec3f(.213,.715,.072)));
  return mix(color,accent()*tone,.52*line*cover);
}

// Streams and ordinary water share the same drifting wave pattern. The
// result stores height, height at x+e, then height at z+e.
fn swell(p:vec2f)->vec3f {
  let t=time();
  let e=.22;
  let a=p*.42+vec2f(t*.13,t*.09);
  let b=p*.9-vec2f(t*.17,-t*.12);
  return vec3f(value(a)+.5*value(b),
               value(a+vec2f(e,0))+.5*value(b+vec2f(e*2.1,0)),
               value(a+vec2f(0,e))+.5*value(b+vec2f(0,e*2.1)));
}
fn waveNormal(h:vec3f,weight:f32)->vec3f {
  return vec3f((h.x-h.y)*.55*weight,1.,(h.x-h.z)*.55*weight);
}
struct MappedGround {color:vec3f,n:vec3f,gloss:f32}
fn mapped(color:vec3f,p:vec2f,w:vec2f,normal:vec3f,gloss:f32)->MappedGround {
  let m=textureSample(groundMap,groundSampler,(p-frame.land.xy)/frame.land.z);
  let mid=value(p*.31+9.);
  let fine=mix(value(p*2.7),.5,smoothstep(.12,.5,max(w.x,w.y)));
  var c=color*(.82+.36*m.g);
  let woods=smoothstep(.1,.62,m.a+.22*(mid-.5));
  c=mix(c,(dot(c,vec3f(.33))*vec3f(1.05,.8,.42)+c*.25)*(.62+.3*mid+.2*fine),woods);
  let road=(1.-m.r)*32.+(mid-.5)*1.3+(fine-.5)*.5;
  var earth=mix(vec3f(.30,.215,.13),vec3f(.40,.31,.20),fine)*(.74+.35*mid);
  earth=mix(earth,c,.35*(1.-smoothstep(.25,.95,road)));
  c=mix(earth,c,smoothstep(3.,4.3,road));
  let depth=(m.b-.5)*64.+(mid-.5)*2.2+(fine-.5)*.5;
  c=mix(c,vec3f(.46,.38,.25)*(.8+.35*fine),smoothstep(-6.5,-2.5,depth));
  let wet=smoothstep(-.6,.5,depth);
  if(wet<=0.){return MappedGround(c,normal,gloss);}
  let near=clamp(1.4-max(w.x,w.y)*1.6,0.,1.);
  let h=swell(p);
  c=mix(c,mix(vec3f(.10,.24,.22),vec3f(.02,.09,.14),smoothstep(0.,14.,depth))*mix(.8,1.2,h.x*.6),wet);
  let n=normalize(mix(normal,waveNormal(h,near),wet));
  return MappedGround(c,n,mix(gloss,.92,wet));
}

struct GroundLight {color:vec3f, map:vec4f}
fn groundLight(p:vec2f,w:vec2f,pixel:vec2f)->GroundLight {
  let px=max(w.x,w.y);
  let fine=clamp(1.4-px*9.,0.,1.);
  let mid=clamp(1.4-px*1.6,0.,1.);
  let harm=groundStyle()>=16;
  let style=groundStyle()&15;
  let at=vec3f(p.x,0.,p.y);
  var c=soil();
  var n=vec3f(0,1,0);
  var extra=vec3f(0);
  var gloss=0.;
  let wide=value(p*.045+7.)*.6+value(p*.13)*.4;
  let bounds=frame.look[9];
  let q=select(vec2f(-1e3),abs(p-bounds.xy)-bounds.zw,bounds.zw>vec2f(0));
  let rim=max(q.x,q.y);
  let arena=any(bounds.zw>vec2f(0));
  let t=time();
  switch style {
    case 0:{
      c*=.93+.14*wide;
      let g=abs(fract(p*.5)-.5)*2.;
      let plus=max(step(g.x,.018)*step(g.y,.09),step(g.y,.018)*step(g.x,.09));
      c=mix(c,c*1.5+.02,plus*.7*mid);
    }
    case 1:{
      let f=fract(p*.5);
      let each=hash(floor(p*.5));
      let grout=rule(p,2.,.03,w);
      c*=.88+.2*each+.05*(value(p*5.)-.5)*fine;
      let light=2.-smoothstep(.02,.07,f.x)-smoothstep(.02,.07,f.y);
      let dark=smoothstep(.93,.98,f.x)+smoothstep(.93,.98,f.y);
      c*=1.+(.13*light-.16*dark)*mid;
      c=mix(c,c*.52,grout*.85);
      gloss=.16+.12*each;
    }
    case 2:{
      let clump=value(p*.35);
      let blades=value(vec2f(p.x*9.+value(p*3.)*3.,p.y*3.2));
      c=mix(c*vec3f(.72,.84,.68),c*vec3f(1.16,1.1,.84),wide*.62+clump*.38);
      c*=1.+(.2*blades-.1)*fine;
      let dirt=smoothstep(.77,.86,value(p*.21+31.));
      c=mix(c,dot(c,vec3f(.33))*vec3f(1.7,1.13,.62)*(.8+.4*value(p*4.)),dirt*.45);
    }
    case 3:{
      c*=.9+.2*wide;
      c=mix(c,c*1.55+.012,rule(p,1.,.012,w)*.5*fine);
      c=mix(c,c*1.9+.02,rule(p,5.,.025,w)*.6*mid);
      let m=p-bounds.xy;
      let r=length(m);
      var ring=band(r-3.,.05,px)+band(r-.32,.05,px)*.8;
      if(arena){ring+=band(m.y,.035,px)*step(rim,0.)*step(3.,r)*step(abs(m.x),bounds.z);}
      extra+=accent()*ring*.4;
      gloss=.5;
    }
    case 4:{
      let h=swell(p);
      n=normalize(waveNormal(h,mid));
      c*=mix(.72,1.24,smoothstep(.35,1.15,h.x));
      let web=1.-smoothstep(0.,.07+px*.8,abs(value(p*1.05+t*.23)-value(p*1.05-t*.19+9.)));
      let patches=smoothstep(.25,.8,value(p*.19+t*.03));
      c+=(c*.9+.012)*web*(.25+.75*patches)*mid;
      if(harm){
        c=mix(c,vec3f(.72,.84,.87),web*patches*.55*mid);
      }else{
        let water=disturbedWater(p,px,n,c);
        n=water.normal;
        c=water.bed;
        extra+=water.extra;
      }
      gloss=.92;
    }
    case 6:{
      let bendAngle=value(p*.22)*5.;
      let phase=p.y*3.6+p.x*.7+bendAngle*2.6;
      n=normalize(vec3f(cos(phase)*.05*mid,1.,cos(phase)*.17*mid));
      c*=.9+.16*wide+.05*sin(phase)*mid+.09*(hash(p*42.)-.5)*fine;
    }
    case 7:{
      let drift=value(p*.3)*.65+value(p*.9)*.35;
      let dx=value((p+vec2f(.5,0))*.3)-value(p*.3);
      let dz=value((p+vec2f(0,.5))*.3)-value(p*.3);
      n=normalize(vec3f(-dx*1.1,1.,-dz*1.1));
      c*=.92+.13*drift;
      let spark=step(.9935,hash(p*21.))*fine;
      extra+=vec3f(1.)*spark*.55*max(0.,sin(t*1.7+hash(p*21.+9.)*40.));
      gloss=.12;
    }
    default:{}
  }
  if(harm&&style!=4){
    let g=p*.5+vec2f(value(p*.6+t*.06),value(p*.6-t*.05+3.))*.8;
    let f=value(g);
    let e=abs(f-.5)/max(fwidth(f)/px,.15);
    let heat=value(p*.25-t*.08);
    let seam=1.-smoothstep(.02,.16+.3*heat+px,e);
    let pulse=.75+.25*sin(t*1.6+value(p*.3)*9.);
    let hot=c/max(.05,max(c.r,max(c.g,c.b)));
    c=c*.2*(.7+.5*value(p*2.3));
    extra+=hot*hot*(seam*1.5+heat*heat*.22)*pulse;
    gloss=.1;
  }
  let landed=frame.land.z>0.;
  if(landed){
    let surface=mapped(c,p,w,n,gloss);
    c=surface.color;
    n=surface.n;
    gloss=surface.gloss;
  }
  if(arena){
    let beyond=smoothstep(-.02,.5,rim);
    c=mix(c,c*select(vec3f(.62,.66,.74),vec3f(.86,.9,.97),style==7),beyond*.75);
    let edge=band(rim,.07,px)*mid;
    if(style==3){extra+=accent()*(edge*1.5+.28*exp(-abs(rim)*1.7));}
    else{c=mix(c,select(c*1.5+.03,c*.8,style==7),edge*.55*(.45+.55*step(.35,fract((p.x+p.y)*.5))));}
  }
  let dry=select(1.-smoothstep(.2,.75,gloss),0.,harm||style==4);
  var wet=0.;
  var film=0.;
  let detail=textureDimensions(shadowMap).x>=2048u;
  if(rain()!=0.&&!harm&&style!=4&&gloss<.9){
    wet=abs(rain())*select(1.,.62,style==2);
    let coat=filmAt(p,px,detail,n);
    film=coat.amount;
    n=coat.n;
    c*=1.-wet*(.38+.31*film);
    gloss=mix(gloss,.42+.52*film,wet);
  }
  let receiver=vec3f(p.x,select(0.,frame.land.w,landed),p.y);
  let map=castPoint(receiver,n);
  let shadow=sunMix(receiver,n,pixel,map.w);
  let nl=max(dot(n,sunWay()),0.);
  let v=normalize(eye()-at);
  let pool=lamps(at,n);
  let radius=length(p-hero().xz);
  let under=radius/max(.2,hero().w*1.35);
  let drop=(1.-smoothstep(.15,1.,under))*.5*clamp(1.-hero().y*.16,.35,1.);
  var color=c*(mix(below(),above(),.94)+sun()*(nl*shadow)+pool)*(1.-drop);
  if(gloss>0.){
    let f=.03+.97*pow(1.-clamp(dot(n,v),0.,1.),5.);
    let r=reflect(-v,n);
    color+=skyAt(vec3f(r.x,abs(r.y),r.z))*f*gloss;
    color+=sun()*shadow*gloss*select(.35,1.4,style==4)*pow(max(dot(r,sunWay()),0.),select(26.,90.,style==4));
    color+=pool*gloss*.12*(1.-.74*wet);
    if(wet>0.&&detail&&lights()>0){
      color+=lamplight(at,r,film)*wet*(.28+1.25*film)*(.40+.60*f)*(1.-drop);
    }
  }
  return GroundLight(hazed(footMark(color,p-hero().xz,radius,w,px,rim,dry)+extra,at),map);
}
struct Ground {
  @builtin(position) position:vec4f,
  @location(0) world:vec2f,
}
@vertex fn groundVS(@builtin(vertex_index) index:u32)->Ground {
  return groundVertex(index);
}
fn groundVertex(index:u32)->Ground {
  let q=corner(index);
  let landed=frame.land.z>0.;
  let world=select(focus().xz+q*reach(),eye().xz+q*9000.,landed);
  let at=vec3f(world.x,select(0.,frame.land.w,landed),world.y);
  return Ground(clip(frame.camera*vec4f(at,1.)),world);
}
@fragment fn groundFS(v:Ground)->@location(0) vec4f {
  return finish(groundLight(v.world,max(fwidth(v.world),vec2f(1e-4)),pixelXY(v.position)).color);
}
`;
