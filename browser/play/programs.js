// GLSL for the play stage. Colours are linear until the last line of each
// fragment shader. The light, the ground and the tone curve are the same text
// the desktop compiles, see shaders/look.glsl.
import {base,shade,surface,open,cast,land,map,sky,ground,grass,blade,air,goal,gate,streak} from './light.js';
import {skinVertex} from '../skin/palette.js';
export const LIGHTS=6;
// Lights that objects carry, see shine() in play/lamps.blood: 3 rows each.
export const SHINING=16,LOOK_FLOATS=32+(12+LIGHTS*2)*4;
export const FRAME_FLOATS=LOOK_FLOATS+SHINING*12+4;
// One uniform block holds everything a frame shares.
const frame=`
layout(std140) uniform Frame{mat4 camera,sunSpace;vec4 look[24];vec4 shining[48];vec4 shiningCount;};
#define LIGHT shining
#define LIGHTS int(shiningCount.x)
${base}`;
const finish=`vec4 finish(vec3 c){return vec4(curve(c*EXPOSURE),1.);}`;
// LANDED is there for a game with a large world, whose scenery has shadows of its own.
const lighting=`${shade}
${cast}
#ifdef LANDED
${land}
#endif
float shadowAt(vec3 p,vec3 n){
#ifdef LANDED
  return min(castAt(p,n),landShade(p,n));
#else
  return castAt(p,n);
#endif
}`;

// `bend` moves skinned vertices. Everything else passes through it unchanged.
export const modelVertex=`#version 300 es
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec3 color;
layout(location=3) in vec2 uv;
layout(location=4) in vec4 rowX;
layout(location=5) in vec4 rowY;
layout(location=6) in vec4 rowZ;
layout(location=7) in vec4 tint;   // rgb, 1 when it opens in front of the player
layout(location=8) in vec4 effect; // flash, dissolve, glow, floor height
${frame}${skinVertex}
uniform bool casting;
#ifdef PX_SPOT_CAST
uniform bool castSpot;
uniform int bearer;
uniform mat4 spotSpace;
#endif
out vec3 at,facing,paint,local;
out vec2 coord;
flat out vec4 fx;
flat out float opens;
#ifdef PICK
flat out highp uint row;
#endif
void main(){
#ifdef PICK
  row=uint(gl_InstanceID);
#endif
  vec3 q=position,m=normal;
  bend(q,m);
  vec4 p=vec4(q,1.);
  at=vec3(dot(rowX,p),dot(rowY,p),dot(rowZ,p));
  vec3 a=vec3(rowX.x,rowY.x,rowZ.x),b=vec3(rowX.y,rowY.y,rowZ.y),c=vec3(rowX.z,rowY.z,rowZ.z);
  vec3 n=cross(b,c)*m.x+cross(c,a)*m.y+cross(a,b)*m.z;
  facing=n*inversesqrt(max(1e-18,dot(n,n)));
  paint=color*tint.rgb;coord=uv;fx=effect;opens=tint.a;local=q;
  gl_Position=(casting?sunSpace:camera)*vec4(at,1.);
#ifdef PX_SPOT_CAST
  if(castSpot)gl_Position=gl_InstanceID==bearer?vec4(2.,2.,2.,1.):spotSpace*vec4(at,1.);
#endif
}`;
export const depthFragment=`#version 300 es
precision highp float;
in vec3 local;
flat in vec4 fx;
void main(){if(fx.y>.35)discard;}`;
// Keep every visibility discard shared with the replay inspection pass.
const coverage=`
float coverage(vec2 point){
  float burn=0.;
  if(fx.y>0.){
    float n=value(at.xz*7.+at.y*5.)*.6+value(at.yx*13.+at.z*9.)*.4;
    if(n<fx.y)discard;
    burn=smoothstep(fx.y+.16,fx.y,n);
  }
  if(opens>.5&&opened(at,point,!gl_FrontFacing))discard;
  return burn;
}`;
const modelNormal=`// Use the deformed triangle and UV derivatives, like shaders/prop.frag.
// UV islands may be mirrored. Degenerate or absent UVs retain the normal.
vec3 bumped(vec3 normal,vec3 detail){
  vec3 dx=dFdx(at),dy=dFdy(at);
  vec2 u=dFdx(coord),v=dFdy(coord);
  float det=u.x*v.y-u.y*v.x;
  if(abs(det)<1e-13)return normal;
  vec3 tangent=(dx*v.y-dy*u.y)*sign(det);
  tangent-=normal*dot(tangent,normal);
  if(dot(tangent,tangent)<1e-18)return normal;
  tangent=normalize(tangent);
  vec3 bitangent=cross(normal,tangent);
  bitangent*=sign(dot(bitangent,(dy*u.x-dx*v.x)*sign(det)));
  vec3 n=mat3(tangent,bitangent,normal)*detail;
  return dot(n,n)<1e-18?normal:normalize(n);
}
vec3 modelNormal(){
  vec3 n=normalize(facing);
  if(!gl_FrontFacing)n=-n;
  if((textureMask&2)==0)return n;
  vec3 detail=texture(detailMap,coord).rgb*2.-1.;
  detail.xy*=mapFactors.x;
  return bumped(n,detail);
}`;
export const modelFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 at,facing,paint,local;
in vec2 coord;
flat in vec4 fx;
flat in float opens;
out vec4 pixel;
${frame}${finish}${lighting}${surface}${open}${goal}${coverage}
uniform vec3 base,emission;
uniform vec4 surface; // roughness, metallic, texture glow, unlit
uniform int textureMask;
uniform highp sampler2D albedo,detailMap,surfaceMap,emissionMap;
uniform vec4 mapFactors; // normal scale, packed AO strength, roughness and metal overrides

${modelNormal}
void main(){
  // Derivatives and mip selection must run before per-fragment discard.
  vec3 tex=(textureMask&1)!=0?texture(albedo,coord).rgb:vec3(1.);
  vec3 c=base*paint*tex,n=modelNormal();
  vec2 finishFactors=surface.xy;
  float cavity=1.;
  if((textureMask&4)!=0){
    vec3 orm=texture(surfaceMap,coord).rgb;
    cavity=mix(1.,orm.r,mapFactors.y);
    finishFactors*=orm.gb;
    if(mapFactors.z>=0.)finishFactors.x=mapFactors.z;
    if(mapFactors.w>=0.)finishFactors.y=mapFactors.w;
  }
  vec3 glow=emission;
  if((textureMask&8)!=0)glow*=texture(emissionMap,coord).rgb;
  float burn=coverage(gl_FragCoord.xy);
  vec3 color=c;
  if(surface.w<.5)color=surfaceLight(at,n,normalize(EYE-at),c,finishFactors.x,finishFactors.y,cavity,fx.w);
  if(opens>1.5)color=waitingGoal(color,glow+surface.z*tex*base)+c*fx.z;
  else color+=glow+surface.z*tex*base+c*fx.z;
  color=mix(color,mix(vec3(1.),vec3(1.,.24,.2),.45)*1.25,clamp(fx.x,0.,1.)*.82);
  color+=ACCENT*burn*2.4;
  pixel=finish(hazed(color,at));
}`;

export const pickModelFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 at;
flat in vec4 fx;
flat in float opens;
flat in uint row;
uniform uint firstRow,onlyRow;
uniform vec2 samplePoint;
out uvec4 result;
${frame}${open}${coverage}
void main(){
  if(onlyRow!=0u&&row+1u!=onlyRow)discard;
  coverage(samplePoint);
  result=uvec4(1u,firstRow+row,floatBitsToUint(gl_FragCoord.z),0u);
}`;

// Replay lighting uses the displayed map, normal maps, clipping and the
// same ground material function, including wake and rain derivatives.
const probe=`#version 300 es
precision highp float;
precision highp int;
in vec3 at;
out uvec4 result;
${frame}${cast}`;
export const probeModelFragment=probe+`
in vec3 facing;
in vec2 coord;
flat in vec4 fx;
flat in float opens;
flat in uint row;
uniform uint onlyRow;
uniform vec2 samplePoint;
uniform int textureMask;
uniform highp sampler2D detailMap;
uniform vec4 mapFactors;
uniform bool unlit;
${modelNormal}${open}${coverage}
void main(){
  vec3 n=modelNormal();
  if(onlyRow!=0u&&row+1u!=onlyRow)discard;
  coverage(samplePoint);
  result=floatBitsToUint(unlit?vec4(-3.,0.,0.,1.):castPoint(at,n));
}`;
export const probeGrassFragment=probe+`
void main(){result=floatBitsToUint(castPoint(at,vec3(0.,1.,0.)));}`;
export const probeGroundFragment=probe+`
${shade}
vec4 reading;
float shadowAt(vec3 p,vec3 n){reading=castPoint(p,n);return reading.w;}
${ground}
void main(){
  groundLight(at.xz,max(fwidth(at.xz),vec2(1e-4)));
  result=floatBitsToUint(reading);
}`;
export const probeCasterFragment=`#version 300 es
precision highp float;
precision highp int;
flat in vec4 fx;
flat in uint row;
uniform uint firstRow;
out uvec4 result;
void main(){
  if(fx.y>.35)discard;
  result=uvec4(1u,firstRow+row,floatBitsToUint(gl_FragCoord.z),0u);
}`;

export const pickSceneryFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 world;
in vec2 tex;
flat in vec3 mark;
flat in uint row;
uniform uint firstRow;
uniform vec2 samplePoint;
uniform highp sampler2D albedoMap;
uniform vec4 tint,land;
out uvec4 result;
${frame}${open}
void main(){
  float alpha=texture(albedoMap,tex).a*tint.a;
  float grain=speckle(floor(samplePoint));
  if(mark.x>=0.?grain>=mark.x:grain<mark.x+2.)discard;
  if(alpha<.4||opened(world-vec3(0.,land.w,0.),samplePoint,!gl_FrontFacing))discard;
  result=uvec4(4u,firstRow+row,floatBitsToUint(gl_FragCoord.z),0u);
}`;

export const groundVertex=`#version 300 es
${frame}
out vec3 at;
void main(){
  vec2 q=vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.;
  at=vec3(FOCUS.x+q.x*REACH,0.,FOCUS.z+q.y*REACH);
  gl_Position=camera*vec4(at,1.);
}`;
export const groundFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 at;
out vec4 pixel;
${frame}${finish}${lighting}${ground}
void main(){pixel=finish(groundLight(at.xz,max(fwidth(at.xz),vec2(1e-4))));}`;

export const skyVertex=`#version 300 es
uniform mat3 rays; // right, up and back scaled by the field of view
out vec3 ray;
void main(){
  vec2 q=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);
  ray=rays*vec3(q,-1.);
  gl_Position=vec4(q,1.,1.);
}`;
export const skyFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 ray;
out vec4 pixel;
${frame}${finish}
${cast}${sky}
void main(){pixel=finish(skyView(normalize(ray)))+vec4(vec3((speckle(gl_FragCoord.xy)-.5)/255.),0.);}`;

export const spriteVertex=`#version 300 es
layout(location=0) in vec4 place; // xyz, size
layout(location=1) in vec4 ink;   // rgb, alpha
layout(location=2) in vec4 form;  // rotation, shape, additive, mode
${frame}
uniform mat3 basis;
out vec2 q;
out vec3 at;
flat out vec4 color;
flat out vec2 kind;
flat out vec3 anchor;
void main(){
  q=vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.;
  float c=cos(form.x),s=sin(form.x);
  vec2 r=vec2(q.x*c-q.y*s,q.x*s+q.y*c)*place.w;
  if(form.w<.5)at=place.xyz+basis[0]*r.x+basis[1]*r.y;
  else if(form.w<1.5)at=place.xyz+vec3(r.x,0.,-r.y);
  else at=place.xyz+basis[0]*q.x*place.w+vec3(0.,(q.y+1.)*form.x,0.);
  color=ink;kind=form.yz;
  anchor=place.xyz;
  gl_Position=camera*vec4(at,1.);
}`;
export const spriteFragment=`#version 300 es
precision highp float;
precision highp int;
in vec2 q;
in vec3 at;
flat in vec4 color;
flat in vec2 kind;
flat in vec3 anchor;
out vec4 pixel;
${frame}${gate}${streak}
void main(){
  float r=length(q),a=0.;int k=int(kind.x+.5);
  if(k==12){
    vec4 sparkInk=amberStreak(q,color.rgb);
    a=sparkInk.a*color.a*(1.-mist(at));
    pixel=vec4(curve(sparkInk.rgb*EXPOSURE)*a,a);
    return;
  }
  if(k==10||k==11){
    vec4 badge=gateMark(q,k==11);
    if(k==11)badge.a*=lockVisibility(anchor);
    pixel=vec4(curve(badge.rgb*EXPOSURE)*badge.a,badge.a);return;
  }
  if(k==13){
    float noise=value(q*2.6+at.xz)-.5;
    float tuft=1.-smoothstep(.25,1.,r+.5*noise);
    // Web sprites intersect the floor at Y=0. Dissolve their lower rim
    // before depth testing would slice off the whole puff.
    a=.86*tuft*(1.-smoothstep(.82,.99,r))*smoothstep(.0,.17,at.y);
  }
  else if(k==0)a=pow(max(0.,1.-r),2.2);
  else if(k==1)a=1.-smoothstep(.8,1.,r);
  else if(k==2)a=(1.-smoothstep(.0,.1,abs(r-.86)))+.16*smoothstep(.2,.86,r)*step(r,.86);
  else if(k==3){float d=abs(q.x)*3.4+abs(q.y);a=1.-smoothstep(.55,1.,d);}
  else if(k==4){vec2 e=abs(q);a=max(0.,1.-r)*(.05/(e.x*e.y*6.+.05));}
  else if(k==5)a=smoothstep(1.,.25,r+.55*(value(q*2.6+at.xz)-.5))*.8;
  else if(k==6)a=step(max(abs(q.x)*1.5,abs(q.y)),.95);
  else if(k==7){float y=q.y*.5+.5;a=pow(max(0.,1.-abs(q.x)),1.5)*(1.-y)*(1.-y);}
  else if(k==8)a=1.-smoothstep(.1,1.,r);
  else{float t=atan(q.y,q.x);a=(1.-smoothstep(.02,.07,abs(r-.9)))*step(.32,fract(t*1.9098593))+(1.-smoothstep(.015,.05,abs(r-.74)))*.7;}
  a*=color.a*(1.-mist(at));
  if(a<.004)discard;
  vec3 c=color.rgb*EXPOSURE;
  // Keep bright ink bright, but never let a glow clip to flat white.
  c=c/(1.+max(0.,max(c.r,max(c.g,c.b))-1.)*.6);
  c=mix(12.92*c,1.055*pow(max(c,vec3(0.)),vec3(1./2.4))-.055,step(.0031308,c));
  pixel=vec4(c*a,a*(1.-kind.y));
}`;

export const grassVertex=`#version 300 es
layout(location=0) in vec3 blade;
layout(location=1) in vec4 tuft;
${frame}
#ifdef LANDED
#define GROUND_MAP
#define MAP_THERE land.z>0.
${map}
#endif
${grass}
out vec3 at,paint;
void main(){
  at=grassAt(blade,tuft,paint);
  gl_Position=camera*vec4(at,1.); // a tuft that does not grow is a point
}`;
export const grassFragment=`#version 300 es
precision highp float;
precision highp int;
in vec3 at,paint;
out vec4 pixel;
${frame}${finish}${lighting}${blade}
void main(){pixel=finish(grassLight(at,paint));}`;
export const airVertex=`#version 300 es
layout(location=0) in vec4 seed;
${frame}${air}
uniform mat3 basis;
uniform vec4 weather,ink;
out vec2 q;
flat out vec4 color;
flat out int drop;
void main(){
  drop=RAIN>0.?1:0;
  if(drop==1){gl_Position=camera*vec4(streak(basis[0],q,color),1.);return;}
  q=vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.;
  float seen;vec4 p=moteAt(seed,weather,seen);
  color=vec4(ink.rgb,ink.a*seen);
  gl_Position=camera*vec4(p.xyz+(basis[0]*q.x+basis[1]*q.y)*p.w,1.);
}`;
export const airFragment=`#version 300 es
precision highp float;
precision highp int;
in vec2 q;
flat in vec4 color;
flat in int drop;
out vec4 pixel;
void main(){
  if(drop==1){float fade=color.a*(1.-q.x*q.x)*(1.-q.y*q.y);pixel=vec4(color.rgb*fade,fade);return;}
  float a=pow(max(0.,1.-length(q)),1.6)*color.a;pixel=vec4(color.rgb*a,a*.25);
}`;
