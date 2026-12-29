// The look of a game, once for both players: the desktop compiles this file
// into its own shaders, and `make play-look` copies it into browser/play/light.js.
// Only what GLSL 4.10 and GLSL ES 3.00 share. Metres, with the ground at y=0.
// Colours are linear until curve(). play/look.blood fills most of `look`.
//
// Lights that objects carry: 3 rows each, from shine() in play/lamps.blood. A
// host that keeps them elsewhere defines both names before this text.
#ifndef LIGHT
uniform vec4 LIGHT[48];
uniform int LIGHTS;
#endif
// The host declares `vec4 look[24]` before this text and defines shadowAt()
// after it: how much sun reaches a point, 0..1, from its own shadow map.
#define EYE look[0].xyz
#define TIME look[0].w
#define SUN_WAY look[1].xyz
#define SHADE look[1].w
#define SUN look[2].rgb
#define EXPOSURE look[2].w
#define ABOVE look[3].rgb
#define NIGHT look[3].w
#define BELOW look[4].rgb
#define FOG look[4].w
#define HORIZON look[5].rgb
#define FOG_START look[5].w
#define ZENITH look[6].rgb
#define CLOUDS look[6].w
#define ACCENT look[7].rgb
#define STYLE look[7].w
#define SOIL look[8].rgb
#define REACH look[8].w
#define BOUNDS look[9]
#define FOCUS look[10]
#define HERO look[11]
#define HERO_TALL look[18].w
#define DEPTH look[19].w
#define RAIN_TIME look[22].w
#define RAIN look[23].w
const int LAMPS=6; // xyz and radius from look[12], colours from look[18]

// Whole numbers, so every GPU draws the same patches and stars.
uint mixer(uvec2 q){q=q*uvec2(1597334673u,3812015801u);uint n=(q.x^q.y)*1597334673u;return n^(n>>15u);}
float hash(vec2 p){return float(mixer(uvec2(ivec2(floor(p))+32768))>>8u)/16777216.;}
float value(vec2 p){
  vec2 i=floor(p),f=p-i;f=f*f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);
}
float speckle(vec2 p){return fract(52.9829189*fract(dot(p,vec2(.06711056,.00583715))));}

// Khronos PBR Neutral: colours stay as they were picked and only highlights
// above .76 roll off. It takes a little white out of dark colours, which makes
// them deep and rich. All of it turns black holes into shadows, so DEPTH says
// how much, always below 1.
vec3 curve(vec3 c){
  c=max(c,vec3(0.));
  float x=min(c.r,min(c.g,c.b));
  c-=DEPTH*(x<.08?x-6.25*x*x:.04);
  float peak=max(c.r,max(c.g,c.b));
  if(peak>.76){
    float d=.24,fresh=1.-d*d/(peak+d-.76);
    c*=fresh/peak;
    c=mix(c,vec3(fresh),1.-1./(.15*(peak-fresh)+1.));
  }
  c=min(c,vec3(1.));
  return mix(12.92*c,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));
}
vec3 skyAt(vec3 d){
  vec3 c=mix(HORIZON,ZENITH,pow(clamp(d.y,0.,1.),.52));
  return c+SUN*(.16*pow(max(dot(d,SUN_WAY),0.),7.)*(1.-.6*CLOUDS));
}
float mist(vec3 p){
  float k=1.-exp(-pow(max(0.,distance(EYE,p)-FOG_START)*FOG,1.4));
  return max(k,smoothstep(.62,.98,length(p.xz-FOCUS.xz)/REACH));
}
#ifdef PX_SPOT
// One bounded perspective depth map, in an ordinary grid game.
// Convert a texel at this depth to metres before offsetting the receiver.
#ifdef GL_ES
uniform highp sampler2DShadow spotDepth;
#define SPOT_SLOT int(shiningCount.y)
#else
uniform sampler2DShadow spotDepth;
uniform int spotSlot;
#define SPOT_SLOT spotSlot
#endif
uniform mat4 spotSpace;
float spotlight(vec3 p,vec3 n,vec3 toLight,float edge){
  float side=float(textureSize(spotDepth,0).x);
  float forward=(spotSpace*vec4(p,1.)).w;
  if(forward<=0.)return 1.;
  float span=2.*min(2.,sqrt(max(0.,1.-edge*edge))/max(.01,edge))/side;
  float slope=1.-clamp(dot(toLight,n),0.,1.);
  vec4 q=spotSpace*vec4(p+n*(forward*span*(.15+.75*slope)),1.);
  if(q.w<=0.)return 1.;
  vec3 s=q.xyz/q.w*.5+.5;
  if(any(lessThanEqual(s,vec3(0.)))||any(greaterThanEqual(s,vec3(1.))))return 1.;
  s.z-=max(.000001,(1.-s.z)*span*.35);
  if(side<1024.)return textureLod(spotDepth,s,0.);
  vec3 d=vec3(.55/side,.55/side,0.);
  vec3 e=vec3(-d.x,d.y,0.);
  return .25*(textureLod(spotDepth,s+d,0.)+textureLod(spotDepth,s-d,0.)+
              textureLod(spotDepth,s+e,0.)+textureLod(spotDepth,s-e,0.));
}
#endif
vec3 lamps(vec3 p,vec3 n){
  vec3 c=vec3(0.);
  for(int i=0;i<LAMPS;i++){
    vec3 d=look[12+i].xyz-p;float r=look[12+i].w,q=dot(d,d);
    if(r<=0.||q>r*r)continue;
    float fall=1.-q/(r*r);
    c+=look[18+i].rgb*fall*fall*(.25+.75*max(0.,dot(n,d)*inversesqrt(q+1e-4)));
  }
  for(int i=0;i<LIGHTS;i++){
    vec4 a=LIGHT[3*i],b=LIGHT[3*i+1],e=LIGHT[3*i+2];
    vec3 d=a.xyz-p;float q=dot(d,d);
    if(q>=a.w*a.w)continue;
    float fall=1.-q/(a.w*a.w),near=inversesqrt(q+1e-4);
    fall*=fall*(.2+.8*max(0.,dot(n,d)*near));
    if(b.w>-1.5)fall*=smoothstep(b.w,e.w,-dot(d,e.xyz)*near);
#ifdef PX_SPOT
    if(i+1==SPOT_SLOT&&fall>0.)fall*=spotlight(p,n,d*near,b.w);
#endif
    c+=b.rgb*fall;
  }
  return c;
}

// One landing per world cell per cycle. The vertex and ground shaders see
// the same instant of impact. Negative age is time left in flight, in seconds.
const float rainCell=.56;
float landing(vec2 cell,out vec2 hit,out float strength){
  float t=RAIN_TIME*.74+hash(cell);
  vec2 key=cell+floor(t)*vec2(31.,7.);
  hit=(cell+.26+.48*vec2(hash(key+21.),hash(key+73.)))*rainCell;
  strength=smoothstep(0.,.1,RAIN-.9*hash(key-41.));
  return (fract(t)-.80)/.74;
}

//# shade
float shadowAt(vec3 p,vec3 n);
float sunlit(vec3 p,vec3 n){return mix(1.,shadowAt(p,n),SHADE);}

//# goal
// A closed goal can include an emissive marker in the model itself. Tone
// down its brightest materials without hiding the shape or changing assets.
vec3 waitingGoal(vec3 lit,vec3 glow){
  const vec3 luma=vec3(.2126,.7152,.0722);
  float dim=smoothstep(.21,.62,dot(glow,luma));
  vec3 quiet=vec3(.76,.85,1.)*min(.07,.11*dot(lit,luma)+.018);
  return mix(lit+glow*.025,quiet,dim);
}

//# surface
// A model at `at` in colour c. `foot` is the height it stands at, `cavity` 1
// or a baked occlusion.
vec3 surfaceLight(vec3 at,vec3 n,vec3 v,vec3 c,float rough,float metal,float cavity,float foot){
  // Water darkens porous materials and smooths the upper faces first.
  if(RAIN!=0.){
    float wet=abs(RAIN)*smoothstep(-.25,.86,n.y);
    c*=1.-.26*wet*(1.-metal);
    rough*=1.-.55*wet;
  }
  rough=clamp(rough,.09,1.);
  float nl=max(dot(n,SUN_WAY),0.),nv=max(dot(n,v),.02),sun=nl>0.?nl*sunlit(at,n):0.;
  // An object is darker at its foot, which seats it on the floor.
  float settle=cavity*mix(.58,1.,smoothstep(0.,.55,at.y-foot));
  vec3 ambient=mix(BELOW,ABOVE,.5+.5*n.y)*settle,glow=lamps(at,n);
  vec3 h=normalize(v+SUN_WAY);
  float a=rough*rough,nh=max(dot(n,h),0.),d=nh*nh*(a*a-1.)+1.;
  float lobe=a*a/(d*d*(.5+rough)*4.*max(.12,pow(max(dot(SUN_WAY,h),0.),2.)));
  vec3 f0=mix(vec3(.04),c,metal),fresnel=f0+(max(vec3(1.-rough),f0)-f0)*pow(1.-nv,5.);
  vec3 r=reflect(-v,n);
  vec3 mirror=mix(BELOW*.8,skyAt(vec3(r.x,abs(r.y),r.z)),smoothstep(-.25,.2,r.y));
  vec3 color=c*(1.-metal)*(ambient+SUN*sun+glow);
  color+=min(lobe,6.)*f0*SUN*sun+mirror*fresnel*settle*(1.-.45*rough);
  color+=c*metal*(ambient*.35+glow*.6);
  // A soft edge of sky light separates actors from a busy floor.
  return color+ABOVE*c*(.42*pow(1.-nv,3.)*(.4+.6*max(0.,n.y+.3)));
}

//# open
// True where a model must not be drawn, because it stands between the camera
// and the player. A round window opens around the player, as wide as they are
// tall and soft at its edge. Nothing at the height of their feet or below is
// ever cut, nothing beside or behind them, and shadows never look here.
// The inside of a model only shows through the window, so it goes as a whole.
bool opened(vec3 p,vec2 pixel,bool inside){
  if(HERO_TALL<=0.)return false;
  vec3 way=HERO.xyz+vec3(0.,.5*HERO_TALL,0.)-EYE,d=p-EYE;
  float far=length(way),along=dot(d,way)/far;
  if(along<=0.||(along>=far&&!inside))return false;
  // Distance from the line of sight as it looks at the player, in heights.
  float off=length(d-way*(along/far))*far/(along*HERO_TALL);
  if(inside)return off<.95;
  float cut=(1.-smoothstep(.48,.95,off))*smoothstep(.15,.5,(far-along)/HERO_TALL)*smoothstep(.02,.2,(p.y-HERO.y)/HERO_TALL);
  return cut>speckle(pixel);
}

//# cast
// Both players use orthographic light cameras, with different spans and depths.
// The position we receive is already in the host's shadow coordinate system.
#ifdef GL_ES
uniform highp sampler2DShadow shadowMap;
#else
uniform sampler2DShadow shadowMap;
uniform mat4 lightSpace;
#endif

// A 3x3 tent interpolated between texel centres. Pair adjacent comparison
// weights into four bilinear samples. The pattern is anchored in the map
// so panning the camera leaves a stationary edge alone.
float tentAt(vec3 s,float size){
  vec2 texel=s.xy*size-.5,f=fract(texel),centre=floor(texel)+.5;
  vec2 low=3.-2.*f,high=1.+2.*f;
  vec2 a=(centre-(1.-f)/low)/size,b=(centre+1.+f/high)/size;
  return (low.x*(low.y*textureLod(shadowMap,vec3(a,s.z),0.)+high.y*textureLod(shadowMap,vec3(a.x,b.y,s.z),0.))+
          high.x*(low.y*textureLod(shadowMap,vec3(b.x,a.y,s.z),0.)+high.y*textureLod(shadowMap,vec3(b,s.z),0.)))*.0625;
}
float castRow(vec3 x,float y,float depth,vec3 weight){
  return dot(weight,vec3(textureLod(shadowMap,vec3(x.x,y,depth),0.),
                         textureLod(shadowMap,vec3(x.y,y,depth),0.),
                         textureLod(shadowMap,vec3(x.z,y,depth),0.)));
}
// Heavy cloud spreads the light. Broaden the high tier tent smoothly to
// 5x5. Its separable weights are [k,1+k,2+k,1+k,k], so the clear limit
// exactly matches tentAt. Interpolation adds one texel on each axis.
float overcastAt(vec3 s,float size,float k){
  if(k<=0.)return tentAt(s,size);
  vec2 texel=s.xy*size-.5,f=fract(texel),centre=floor(texel)+.5;
  vec2 low=k+(1.+k)*(1.-f),high=k+(1.+k)*f;
  float mid=3.+2.*k,total=4.+5.*k;
  vec2 a=(centre-1.-k*(1.-f)/low)/size;
  vec2 b=(centre+(1.+k+f)/mid)/size;
  vec2 c=(centre+2.+k*f/high)/size;
  vec3 x=vec3(a.x,b.x,c.x),weight=vec3(low.x,mid,high.x)/total;
  vec3 rows=vec3(castRow(x,a.y,s.z,weight),castRow(x,b.y,s.z,weight),castRow(x,c.y,s.z,weight));
  return dot(rows,vec3(low.y,mid,high.y)/total);
}
// At a shadow edge, count how much shade remains 25 cm toward the sun.
// Near blockers sharpen contact. Distant ones keep the whole tent.
// Smaller maps stop after four comparisons everywhere.
float castFilter(vec3 s,float size,float depth){
  if(size<2048.)return tentAt(s,size);
  // Blood keeps at least 35% sky texture in daylight, even in clear weather.
  float k=clamp((CLOUDS-.35)/.65,0.,1.);
  float soft=overcastAt(s,size,k);
  if(soft<=.0001||soft>=.9999)return soft;
  float farLit=overcastAt(vec3(s.xy,s.z-.25*depth),size,k);
  float ratio=clamp((1.-farLit)/max(1.-soft,.001),0.,1.);
  return mix(textureLod(shadowMap,s,0.),soft,.2+.8*ratio);
}
// XYZ are the biased comparison coordinates, W the filtered visibility.
// A negative X marks a receiver facing away (-1) or beyond this map (-2).
vec4 castPoint(vec3 p,vec3 n){
  float slope=dot(n,SUN_WAY);
  if(slope<=0.)return vec4(-1.,0.,0.,0.);
#ifdef GL_ES
  mat4 frame=sunSpace;
#else
  mat4 frame=lightSpace;
#endif
  // Convert one texel to metres, then convert metres to depth buffer units.
  float size=float(textureSize(shadowMap,0).x);
  float scale=size*length(vec3(frame[0].x,frame[1].x,frame[2].x));
  // The standalone world viewer has a zero light basis and no game casters.
  if(scale<=0.)return vec4(-2.,0.,0.,1.);
  float texel=2./scale;
  vec3 from=p+n*(texel*(.1+.8*(1.-slope)));
  vec3 s=(frame*vec4(from,1.)).xyz*.5+.5;
  if(any(lessThanEqual(s,vec3(0.)))||any(greaterThanEqual(s,vec3(1.))))return vec4(-2.,0.,0.,1.);
  float depth=.5*length(vec3(frame[0].z,frame[1].z,frame[2].z));
  s.z-=.30*texel*depth;
  float rim=max(abs(s.x-.5),abs(s.y-.5));
  return vec4(s,mix(castFilter(s,size,depth),1.,smoothstep(.42,.5,rim)));
}
float castAt(vec3 p,vec3 n){return castPoint(p,n).w;}

// Integrate a spotlight only on the part of the viewing ray inside its
// sphere and cone, between the eye and the first visible surface. The beam
// shape and falloff are the same ones lamps() uses for direct lighting.
float beamPath(vec3 ray,float stop,vec4 lamp,float edge,vec4 axis){
  // Work in metres along the ray, relative to its closest point to the lamp.
  vec3 toLamp=lamp.xyz-EYE;
  float centre=dot(toLamp,ray);
  vec3 offset=ray*centre-toLamp;
  float side=dot(offset,offset),radius2=lamp.w*lamp.w;
  // At distance t from that point, the cone boundary satisfies
  // h + s*t = edge*sqrt(side+t*t). Keep only its forward half.
  float h=dot(offset,axis.xyz),s=dot(ray,axis.xyz);
  float a=s*s-edge*edge,b=h*s,disc=h*h+a*side;
  if(side>=radius2||(a<0.&&(h<=0.||disc<=0.)))return 0.;
  float halfChord=sqrt(radius2-side);
  float lo=max(-halfChord,-centre),hi=min(halfChord,stop-centre);
  if(abs(a)<1e-6){
    if(h<=1e-7)return 0.;
    float root=-.5*(h*h-edge*edge*side)/b;
    if(s>0.)lo=max(lo,root);else hi=min(hi,root);
  }else{
    float root=edge*sqrt(disc);
    if(a<0.||s>0.)lo=max(lo,(-b+root)/a);
    if(a<0.||s<0.)hi=min(hi,(-b-root)/a);
  }
  if(lo>=hi)return 0.;
  // Three Gauss points follow the clipped segment, even for a narrow beam.
  float mid=.5*(lo+hi),span=.5*(hi-lo);
  vec3 t=mid+span*vec3(-.77459667,0.,.77459667);
  vec3 q=side+t*t,fall=max(1.-q/radius2,vec3(0.));
  vec3 cone=smoothstep(edge,axis.w,(h+s*t)*inversesqrt(max(q,vec3(1e-9))));
  return dot(cone*fall*fall,vec3(5.,8.,5.)/9.)*span*exp(-FOG*(centre+mid));
}
vec3 shafts(vec3 ray,float stop){
  if(LIGHTS<=0||FOG<=.009||textureSize(shadowMap,0).x<2048)return vec3(0.);
  vec3 light=vec3(0.);
  for(int i=0;i<LIGHTS;i++){
    vec4 b=LIGHT[3*i+1];
    if(b.w>0.)light+=b.rgb*beamPath(ray,stop,LIGHT[3*i],b.w,LIGHT[3*i+2]);
  }
  light*=FOG-.009;
  // Roll off overlap as one colour so a bank of lamps leaves actors legible.
  float peak=max(max(light.r,light.g),light.b);
  return light*inversesqrt(1.+64.*peak*peak);
}
vec3 hazed(vec3 c,vec3 p){
  vec3 d=p-EYE;
  float far=length(d);
  return mix(c,skyAt(normalize(vec3(d.x,max(0.,d.y)*.4,d.z))),mist(p))+shafts(d/max(far,1e-5),far);
}

//# land
// The shadows of the scenery in a large world: a near and a far tile in one
// picture. p is where the host drew it, with its own height of the floor.
uniform mat4 landLights[2];
uniform highp sampler2DShadow landShadow;
float landTile(vec3 q,float which){
  q.x=(clamp(q.x,.002,.998)+which)*.5;
  vec2 texel=1./vec2(textureSize(landShadow,0));
  float turn=6.2831853*speckle(gl_FragCoord.xy);
  vec2 a=vec2(cos(turn),sin(turn))*texel*1.3,b=vec2(-a.y,a.x);
  return .25*(texture(landShadow,vec3(q.xy+a,q.z))+texture(landShadow,vec3(q.xy-a,q.z))
             +texture(landShadow,vec3(q.xy+b,q.z))+texture(landShadow,vec3(q.xy-b,q.z)));
}
// Moving the receiver along its normal by a texel or two removes acne from
// slopes. The far tile has texels four times as wide.
float landShade(vec3 p,vec3 n){
  vec3 q=.5+.5*(landLights[0]*vec4(p+n*.07,1.)).xyz,e=abs(q-.5);
  if(max(e.x,max(e.y,e.z))<.488)return landTile(q,0.);
  q=.5+.5*(landLights[1]*vec4(p+n*.34,1.)).xyz;
  e=abs(q-.5);
  float edge=max(e.x,max(e.y,e.z));
  return edge>=.49?1.:mix(landTile(q,1.),1.,smoothstep(.40,.49,edge));
}

//# map
// The ground map of a large world: metres to the middle of a road (up to 32),
// tone of the meadow, metres into the water, and woods. `land` is its corner
// and width in metres, and the height of the floor.
uniform sampler2D groundMap;
uniform vec4 land;
#ifndef MAP_THERE
#define MAP_THERE true
#endif
// How well grass grows here.
float fertile(vec2 p){
  if(!(MAP_THERE))return 1.;
  vec4 m=textureLod(groundMap,(p-land.xy)/land.z,0.);
  return smoothstep(3.2,5.,(1.-m.r)*32.)*step((m.b-.5)*64.,-7.)*(1.-smoothstep(.15,.5,m.a));
}
vec3 mapped(vec3 c,vec2 p,vec2 w,inout vec3 n,inout float gloss){
  vec4 m=texture(groundMap,(p-land.xy)/land.z);
  float mid=value(p*.31+9.),fine=mix(value(p*2.7),.5,smoothstep(.12,.5,max(w.x,w.y)));
  c*=.82+.36*m.g;
  // Needles and old leaves under the trees.
  float woods=smoothstep(.1,.62,m.a+.22*(mid-.5));
  c=mix(c,(dot(c,vec3(.33))*vec3(1.05,.8,.42)+c*.25)*(.62+.3*mid+.2*fine),woods);
  float road=(1.-m.r)*32.+(mid-.5)*1.3+(fine-.5)*.5;
  vec3 earth=mix(vec3(.30,.215,.13),vec3(.40,.31,.20),fine)*(.74+.35*mid);
  earth=mix(earth,c,.35*(1.-smoothstep(.25,.95,road)));
  c=mix(earth,c,smoothstep(3.,4.3,road));
  float depth=(m.b-.5)*64.+(mid-.5)*2.2+(fine-.5)*.5;
  c=mix(c,vec3(.46,.38,.25)*(.8+.35*fine),smoothstep(-6.5,-2.5,depth));
  float wet=smoothstep(-.6,.5,depth);
  if(wet>0.){
    float t=TIME,e=.22,near=clamp(1.4-max(w.x,w.y)*1.6,0.,1.);
    vec2 a=p*.42+vec2(t*.13,t*.09),b=p*.9-vec2(t*.17,-t*.12);
    float h=value(a)+.5*value(b),hx=value(a+vec2(e,0))+.5*value(b+vec2(e*2.1,0)),hz=value(a+vec2(0,e))+.5*value(b+vec2(0,e*2.1));
    c=mix(c,mix(vec3(.10,.24,.22),vec3(.02,.09,.14),smoothstep(0.,14.,depth))*mix(.8,1.2,h*.6),wet);
    n=normalize(mix(n,vec3((h-hx)*.55*near,1.,(h-hz)*.55*near),wet));
    gloss=mix(gloss,.92,wet);
  }
  return c;
}

//# sky
// Everything above the horizon, and what a game without ground sees below it.
vec3 skyView(vec3 d){
  vec3 c=skyAt(d),beam=shafts(d,REACH);
  if(d.y<=0.)return beam+mix(c,int(STYLE+.5)%16==5?mix(HORIZON,ZENITH,.75)*.55:HORIZON,smoothstep(0.,-.85,d.y));
  float s=dot(d,SUN_WAY);
  c+=mix(vec3(1.,.93,.78),vec3(.75,.85,1.),NIGHT)*(smoothstep(.9991,.9995,s)*mix(2.2,1.,NIGHT)+.35*pow(max(s,0.),420.));
  if(NIGHT>.2){
    vec2 g=vec2(atan(d.x,d.z)*46.,d.y*52.),f=fract(g)-.5;
    float h=hash(g);
    c+=vec3(.8,.88,1.)*step(.945,h)*smoothstep(.16,.02,length(f))*(.4+.6*sin(TIME*(1.+h*3.)+h*90.))*NIGHT*smoothstep(.02,.2,d.y);
  }
  vec2 p=d.xz/(d.y+.16)*1.5+TIME*.006;
  float cloud=value(p)*.5+value(p*2.1+3.)*.3+value(p*4.3+9.)*.2;
  cloud=smoothstep(.63-.3*CLOUDS,.92-.22*CLOUDS,cloud)*smoothstep(.02,.26,d.y);
  return beam+mix(c,mix(HORIZON*1.05+SUN*.12,vec3(dot(HORIZON,vec3(.33))),.3),cloud*mix(.7,.22,NIGHT));
}

//# ground
// Antialiased line around multiples of a cell size.
float rule(vec2 p,float cell,float width,vec2 w){
  vec2 d=abs(fract(p/cell-.5)-.5)*cell;
  vec2 k=1.-smoothstep(vec2(width),vec2(width)+w*1.2,d);
  return max(k.x,k.y)*clamp(1.6-max(w.x,w.y)*6./cell,0.,1.);
}
float band(float d,float width,float w){return 1.-smoothstep(width,width+w*1.3,abs(d));}
// The camera can see metres or kilometres. Only fragments above a live patch
// visit the path. Its knots are time samples, never a line to a target.
uniform vec4 wake[16];
// Ripples reuses the strip block. Two millimetre heights per exact integer,
// X then Z, on the same 0.75 m grid as play.water_tick.
float waveHeight(ivec2 cell){
  int i=clamp(cell.y,0,9)*10+clamp(cell.x,0,9);
  int word=int(wake[1+(i>>3)][(i>>1)&3]);
  return (float((word>>(8*(i&1)))&255)-127.)*.001;
}
// Catmull-Rom interpolation and its derivative keep normals continuous
// through cell boundaries, even at a low viewing angle.
vec4 waveCurve(float t){
  return .5*vec4(t*(-1.+t*(2.-t)),2.+t*t*(3.*t-5.),t*(1.+t*(4.-3.*t)),t*t*(t-1.));
}
vec4 waveTangent(float t){
  return .5*vec4(-1.+t*(4.-3.*t),t*(9.*t-10.),1.+t*(8.-9.*t),t*(3.*t-2.));
}
void rippleWater(vec2 p,float detail,inout vec2 slope,inout float foam,inout float hollow){
  float radius=length(p-HERO.xz);
  if(radius>=3.)return;
  vec2 cell=(p-wake[13].zw)/.75;
  ivec2 base=ivec2(floor(cell))-1;
  vec2 f=fract(cell);
  vec4 wx=waveCurve(f.x),wz=waveCurve(f.y),dx=waveTangent(f.x);
  vec4 h,s;
  for(int j=0;j<4;j++){
    ivec2 a=base+ivec2(0,j);
    vec4 row=vec4(waveHeight(a),waveHeight(a+ivec2(1,0)),waveHeight(a+ivec2(2,0)),waveHeight(a+ivec2(3,0)));
    h[j]=dot(wx,row);
    s[j]=dot(dx,row);
  }
  float y=dot(h,wz);
  vec2 gradient=vec2(dot(s,wz),dot(h,waveTangent(f.y)))/.75;
  float fade=detail*(1.-smoothstep(2.15,3.,radius));
  slope=-3.4*fade*gradient;
  // Broken highlights gather on steep crests, fading as the pool settles.
  float grain=value(p*9.+vec2(.53,-.46)*TIME);
  float crest=y+.085*length(gradient)+.007*(grain-.5);
  float ridge=1.-smoothstep(.003,.015,abs(crest-.025));
  float sheet=smoothstep(.015,.07,crest);
  foam=fade*(.61*ridge+.46*sheet)*(.3+.7*smoothstep(.25,.72,grain));
  hollow=fade*smoothstep(.007,.08,-y);
}
void pathWater(vec2 p,float px,float detail,inout vec2 slope,inout float foam,inout float hollow){
  float best=1e5;
  vec2 delta=vec2(0.),widthEnergy=vec2(0.);
  float cap=0.;
  // Project onto the curved centreline, retaining the nearest span at turns.
  for(int i=1;i<=12;i++){
    vec4 a=wake[i],b=wake[i+1];
    vec2 ab=b.xy-a.xy;
    float chord=dot(ab,ab);
    if(chord<.000001||a.w+b.w<=.001)continue;
    float t=dot(p-a.xy,ab)/chord;
    float u=clamp(t,0.,1.);
    vec2 d=p-a.xy-u*ab;
    float q=dot(d,d);
    if(q<best){
      best=q;
      delta=d;
      widthEnergy=mix(a.zw,b.zw,u);
      // Round the outside of a bend. Clipping each interior span to a
      // straight end leaves a gap as the stern changes direction.
      cap=i==1?1.-smoothstep(.02,.23,max(-t,0.)*sqrt(chord)):1.;
    }
  }
  if(best<3.25){
    float dist=sqrt(best+.000001),width=widthEnergy.x;
    float broken=value(p*5.4+vec2(TIME*.47,-TIME*.52));
    float drift=value(p*2.7+vec2(-TIME*.26,TIME*.32));
    float crest=dist-width+(.052+.095*width)*(broken-.5)+.11*width*(drift-.5);
    float amp=cap*min(1.2,widthEnergy.y)*detail*smoothstep(.08,.43,length(p-HERO.xz));
    float edge=.035+.85*px;
    float ridge=band(crest,edge,px+.038);
    float ribbon=band(crest+.147,.012,px+.046);
    float ripples=band(crest-.19,.013,px+.086);
    float glint=smoothstep(.24,.78,broken)*(.68+.32*drift);
    float froth=band(crest+.034,.08,px+.10)*smoothstep(.57,.78,value(p*18.+TIME*.28));
    foam=amp*(ridge*(.19+.72*glint)+.37*froth+.20*glint*ribbon+.17*ripples);
    hollow=amp*band(crest+.088,.045,px+.07);
    slope=(delta/dist)*amp*(.43*ridge-.30*ribbon-.16*ripples);
  }
}
void disturbedWater(vec2 p,float px,inout vec3 normal,inout vec3 bed,inout vec3 extra){
  if(wake[0].x>=wake[0].z||any(lessThan(p,wake[0].xy))||any(greaterThan(p,wake[0].zw)))return;
  float detail=1.-smoothstep(.09,.25,px);
  if(detail<=0.)return;
  vec2 slope=vec2(0.);
  float foam=0.,hollow=0.;
  if(wake[15].w>.5)rippleWater(p,detail,slope,foam,hollow);
  else pathWater(p,px,detail,slope,foam,hollow);
  // The short arc sits outside the hull, towards a source of real damage.
  if(wake[14].w>0.){
    float age=wake[14].z;
    vec2 q=p-wake[14].xy;
    float d=sqrt(dot(q,q)+.000001),facing=dot(q/d,wake[15].xy);
    float ring=d-.16-1.18*age*(1.65-age*.65);
    float pulse=detail*min(1.3,wake[14].w)*(1.-smoothstep(.16,1.,age))*smoothstep(-.58,.1,facing);
    float splash=band(ring,.035,px+.063)*pulse;
    slope+=q/d*splash*.6;
    extra+=vec3(1.,.65,.36)*splash*.70;
    foam+=.45*splash;
  }
  normal=normalize(normal+vec3(slope.x,0.,slope.y));
  bed*=1.-.52*hollow;
  extra+=vec3(.59,.90,1.)*.68*foam;
}

// Rain gathers in low patches. Displace the normal of the film at each
// landing, fading rings smaller than a pixel. Lower tiers retain the sheen.
float filmAt(vec2 p,float px,bool detail,inout vec3 n){
  float film=smoothstep(.39,.67,.72*value(p*.47)+.28*value(p*2.3));
  if(detail&&px<.085){
    vec2 wave=(vec2(value(p*7.3),value(p*8.7+3.))-.5)*mix(.23,.085,film);
    if(RAIN>0.){
      vec2 hit;float strength,age=landing(floor(p/rainCell),hit,strength);
      if(age>0.&&age<.26){
        vec2 d=p-hit;
        float r=length(d),radius=.5*age,delta=r-radius;
        float width=.013+px;
        float slope=delta/width*(1.-smoothstep(.0,1.6*width,abs(delta)));
        wave+=d/max(r,.001)*slope*.65*strength*(1.-age/.26)*smoothstep(0.,.03,age);
      }
    }
    n=normalize(n+vec3(wave.x,0.,wave.y)*abs(RAIN)*(1.-smoothstep(.022,.085,px)));
  }
  return film;
}
// Reflect an authored lamp only within its reach and cone. Rough patches
// spread the highlight. Cap the sum where several lamps cross.
vec3 lamplight(vec3 at,vec3 ray,float film){
  vec3 shine=vec3(0.);
  for(int i=0;i<LIGHTS;i++){
    vec4 lamp=LIGHT[3*i],ink=LIGHT[3*i+1],axis=LIGHT[3*i+2];
    vec3 d=lamp.xyz-at;
    float q=dot(d,d),rr=lamp.w*lamp.w;
    if(q>=rr||d.y<=0.)continue;
    vec3 l=d*inversesqrt(q+1e-4);
    float fall=1.-q/rr;
    fall*=fall;
    if(ink.w>-1.5)fall*=smoothstep(ink.w,axis.w,-dot(l,axis.xyz));
#ifdef PX_SPOT
    if(i+1==SPOT_SLOT&&fall>0.)fall*=spotlight(at,vec3(0,1,0),l,ink.w);
#endif
    float spread=(1.-dot(l,ray))*mix(25.,140.,film);
    shine+=ink.rgb*fall/(1.+spread*spread);
  }
  return shine*inversesqrt(1.+dot(shine,shine)*.10);
}
// One thin stroke in the floor itself, so the feet, steps and walls occlude
// it. HERO_TALL is zero for title, first person and non-playing views.
vec3 footMark(vec3 color,vec2 delta,float radius,vec2 w,float px,float rim,float dry){
  if(HERO_TALL<=0.||px>=.09||radius>.68||radius<.44||dry<=0.)return color;
  // Project the pixel footprint onto the radius. Integrate the 24 mm line
  // over that width and fade it away as the ground recedes.
  float width=dot(abs(delta),w)/radius;
  float line=clamp((.012+.5*width-abs(radius-.558))/width,0.,min(1.,.024/width));
  float cover=(1.-smoothstep(.045,.09,px))*(1.-smoothstep(.02,.40,abs(HERO.y)));
  cover*=smoothstep(0.,.2,HERO_TALL)*(1.-smoothstep(-.35,-.14,rim))*dry;
  float tone=.34+.46*smoothstep(.03,.33,dot(color,vec3(.213,.715,.072)));
  return mix(color,ACCENT*tone,.52*line*cover);
}

// The ground at p, which is `w` metres wide on a pixel. PLAY.md names the styles.
vec3 groundLight(vec2 p,vec2 w){
  float px=max(w.x,w.y),fine=clamp(1.4-px*9.,0.,1.),mid=clamp(1.4-px*1.6,0.,1.);
  int style=int(STYLE+.5);
  bool harm=style>=16;style&=15;
  vec3 at=vec3(p.x,0.,p.y),c=SOIL,n=vec3(0,1,0),extra=vec3(0.);
  float gloss=0.,wide=value(p*.045+7.)*.6+value(p*.13)*.4;
  vec2 q=abs(p-BOUNDS.xy)-BOUNDS.zw;
  // A side with no limit never draws an edge.
  if(BOUNDS.z<=0.)q.x=-1e3;
  if(BOUNDS.w<=0.)q.y=-1e3;
  float rim=max(q.x,q.y),arena=BOUNDS.z>0.||BOUNDS.w>0.?1.:0.;
  float beyond=arena*smoothstep(-.02,.5,rim);
  if(style==0){
    c*=.93+.14*wide;
    vec2 g=abs(fract(p*.5)-.5)*2.;
    float plus=max(step(g.x,.018)*step(g.y,.09),step(g.y,.018)*step(g.x,.09));
    c=mix(c,c*1.5+.02,plus*.7*mid);
  }else if(style==1){
    vec2 cell=floor(p*.5),f=fract(p*.5);
    float each=hash(cell),grout=rule(p,2.,.03,w);
    c*=.88+.2*each+.05*(value(p*5.)-.5)*fine;
    float light=smoothstep(.07,.02,f.x)+smoothstep(.07,.02,f.y),dark=smoothstep(.93,.98,f.x)+smoothstep(.93,.98,f.y);
    c*=1.+(.13*light-.16*dark)*mid;
    c=mix(c,c*.52,grout*.85);gloss=.16+.12*each;
  }else if(style==2){
    float clump=value(p*.35),blades=value(vec2(p.x*9.+value(p*3.)*3.,p.y*3.2));
    c=mix(c*vec3(.72,.84,.68),c*vec3(1.16,1.1,.84),wide*.62+clump*.38);
    c*=1.+(.2*blades-.1)*fine;
    // Bare earth is as bright as the grass around it, day or night.
    float dirt=smoothstep(.77,.86,value(p*.21+31.));
    c=mix(c,dot(c,vec3(.33))*vec3(1.7,1.13,.62)*(.8+.4*value(p*4.)),dirt*.45);
  }else if(style==3){
    c*=.9+.2*wide;
    c=mix(c,c*1.55+.012,rule(p,1.,.012,w)*.5*fine);
    c=mix(c,c*1.9+.02,rule(p,5.,.025,w)*.6*mid);
    vec2 m=p-BOUNDS.xy;float r=length(m),ring=band(r-3.,.05,px)+band(r-.32,.05,px)*.8;
    if(arena>.5)ring+=band(m.y,.035,px)*step(rim,0.)*step(3.,r)*step(abs(m.x),BOUNDS.z);
    extra+=ACCENT*ring*.4;gloss=.5;
  }else if(style==4){
    float t=TIME,e=.22;
    vec2 a=p*.42+vec2(t*.13,t*.09),b=p*.9-vec2(t*.17,-t*.12);
    float h=value(a)+.5*value(b),hx=value(a+vec2(e,0))+.5*value(b+vec2(e*2.1,0)),hz=value(a+vec2(0,e))+.5*value(b+vec2(0,e*2.1));
    n=normalize(vec3((h-hx)*.55*mid,1.,(h-hz)*.55*mid));
    c*=mix(.72,1.24,smoothstep(.35,1.15,h));
    // Light gathers in a drifting web, brighter in patches. Rough water foams.
    float web=1.-smoothstep(0.,.07+px*.8,abs(value(p*1.05+t*.23)-value(p*1.05-t*.19+9.)));
    float patches=smoothstep(.25,.8,value(p*.19+t*.03));
    c+=(c*.9+.012)*web*(.25+.75*patches)*mid;
    if(harm)c=mix(c,vec3(.72,.84,.87),web*patches*.55*mid);
    if(!harm)disturbedWater(p,px,n,c,extra);
    gloss=.92;
  }else if(style==6){
    float bend=value(p*.22)*5.,wave=sin(p.y*3.6+p.x*.7+bend*2.6);
    n=normalize(vec3(cos(p.x*.7+p.y*3.6+bend*2.6)*.05*mid,1.,cos(p.y*3.6+p.x*.7+bend*2.6)*.17*mid));
    c*=.9+.16*wide+.05*wave*mid+.09*(hash(p*42.)-.5)*fine;
  }else if(style==7){
    float drift=value(p*.3)*.65+value(p*.9)*.35,dx=value((p+vec2(.5,0))*.3)-value(p*.3),dz=value((p+vec2(0,.5))*.3)-value(p*.3);
    n=normalize(vec3(-dx*1.1,1.,-dz*1.1));
    c*=.92+.13*drift;
    float spark=step(.9935,hash(p*21.))*fine;
    extra+=vec3(1.)*spark*.55*max(0.,sin(TIME*1.7+hash(p*21.+9.)*40.));gloss=.12;
  }
  if(harm&&style!=4){
    // Dark crust over a glow in the ground's own colour.
    float t=TIME;
    vec2 g=p*.5+vec2(value(p*.6+t*.06),value(p*.6-t*.05+3.))*.8;
    float f=value(g),e=abs(f-.5)/max(fwidth(f)/px,.15),heat=value(p*.25-t*.08);
    float seam=1.-smoothstep(.02,.16+.3*heat+px,e),pulse=.75+.25*sin(t*1.6+value(p*.3)*9.);
    vec3 hot=c/max(.05,max(c.r,max(c.g,c.b)));
    c=c*.2*(.7+.5*value(p*2.3));
    extra+=hot*hot*(seam*1.5+heat*heat*.22)*pulse;gloss=.1;
  }
#ifdef GROUND_MAP
  c=mapped(c,p,w,n,gloss);
#endif
  if(arena>.5){
    c=mix(c,c*(style==7?vec3(.86,.9,.97):vec3(.62,.66,.74)),beyond*.75);
    float edge=band(rim,.07,px)*mid;
    if(style==3)extra+=ACCENT*(edge*1.5+.28*exp(-abs(rim)*1.7));
    else c=mix(c,style==7?c*.8:c*1.5+.03,edge*.55*(.45+.55*step(.35,fract((p.x+p.y)*.5))));
  }
  // Keep authored water, hot ground and mapped rivers intact.
  float dry=harm||style==4?0.:1.-smoothstep(.2,.75,gloss);
  float wet=0.,film=0.;
  bool detail=textureSize(shadowMap,0).x>=2048;
  if(RAIN!=0.&&!harm&&style!=4&&gloss<.9){
    wet=abs(RAIN)*(style==2?.62:1.);
    film=filmAt(p,px,detail,n);
    c*=1.-wet*(.38+.31*film);
    gloss=mix(gloss,.42+.52*film,wet);
  }
  float shadow=sunlit(at,n),nl=max(dot(n,SUN_WAY),0.);
  vec3 v=normalize(EYE-at),pool=lamps(at,n);
  // Contact darkening under the player keeps jumps readable.
  float radius=length(p-HERO.xz);
  float under=radius/max(.2,HERO.w*1.35),drop=(1.-smoothstep(.15,1.,under))*.5*clamp(1.-HERO.y*.16,.35,1.);
  vec3 color=c*(mix(BELOW,ABOVE,.94)+SUN*(nl*shadow)+pool)*(1.-drop);
  if(gloss>0.){
    float f=.03+.97*pow(1.-max(dot(n,v),0.),5.);
    vec3 r=reflect(-v,n);
    color+=skyAt(vec3(r.x,abs(r.y),r.z))*f*gloss;
    color+=SUN*shadow*gloss*(style==4?1.4:.35)*pow(max(dot(r,SUN_WAY),0.),style==4?90.:26.);
    color+=pool*gloss*.12*(1.-.74*wet);
    if(wet>0.&&detail&&LIGHTS>0){
      color+=lamplight(at,r,film)*wet*(.28+1.25*film)*(.40+.60*f)*(1.-drop);
    }
  }
  return hazed(footMark(color,p-HERO.xz,radius,w,px,rim,dry)+extra,at);
}

//# grass
// Tufts wrap around the focus, so a fixed number covers a level of any size.
// `blade` is across, height and bend, `tuft` x z in 0..1, turn and size.
// The height of the result is below zero where nothing grows.
vec3 grassAt(vec3 blade,vec4 tuft,out vec3 paint){
  const float patchSize=46.;
  vec2 home=tuft.xy*patchSize,p=home+patchSize*floor((FOCUS.xz-home)/patchSize+.5);
  float away=distance(p,FOCUS.xz)/patchSize*2.,clump=smoothstep(.3,.62,value(p*.32));
  float grow=tuft.w*clump*(1.-smoothstep(.78,.98,away));
  if(smoothstep(.77,.86,value(p*.21+31.))>.3)grow=0.;
#ifdef GROUND_MAP
  grow*=fertile(p);
#endif
  float c=cos(tuft.z),s=sin(tuft.z),sway=sin(TIME*1.9+p.x*.6+p.y*.4)*.09+sin(TIME*4.3+p.x*2.)*.025;
  vec3 v=vec3(blade.x*c-blade.z*s,blade.y,blade.x*s+blade.z*c)*grow*.42;
  v.xz+=vec2(sway,sway*.6)*blade.y*blade.y*grow;
  vec2 push=p-HERO.xz;float near=1.-smoothstep(.2,1.05,length(push));
  if(HERO.y<.6){v.xz+=normalize(push+1e-3)*near*.34*blade.y;v.y*=1.-.55*near;}
  float bloom=step(.93,fract(tuft.z*7.13))*step(.9,blade.y);
  vec3 root=SOIL*vec3(.62,.76,.55),tip=SOIL*mix(vec3(1.35,1.32,.8),vec3(1.05,1.25,.95),fract(tuft.z*3.7));
  paint=mix(mix(root,tip,blade.y),mix(vec3(1.,.85,.35),vec3(1.,.55,.7),step(.5,fract(tuft.z*31.))),bloom);
  return grow>.02?vec3(p.x+v.x,v.y,p.y+v.z):vec3(0.,-1.,0.);
}

//# blade
vec3 grassLight(vec3 at,vec3 paint){
  vec3 up=vec3(0.,1.,0.);
  return hazed(paint*(ABOVE+SUN*sunlit(at,up)*max(.2,SUN_WAY.y)+lamps(at,up)),at);
}

//# air
// The first 260 instances cover a 52 by 50 lattice. Shuffle indices with a
// coprime multiplier so smaller tiers still cover the entire field.
vec3 streak(vec3 right,out vec2 corner,out vec4 paint){
  int vertex=gl_VertexID%6;
  int j=vertex<3?vertex:vertex==3?2:vertex==4?1:3;
  corner=vec2(j&1,j>>1)*2.-1.;
  int i=((gl_InstanceID*10+gl_VertexID/6)*1013)%2600;
  // Wrap only at the edge of the field. Even a sparse subset must stay
  // anchored as the camera walks across a cell boundary.
  vec2 low=floor(FOCUS.xz/rainCell)-vec2(26.,25.);
  vec2 cell=low+mod(vec2(i%52,i/52)-low,vec2(52.,50.));
  vec2 hit;float strength,age=landing(cell,hit,strength);
  if(strength==0.||age>=0.){paint=vec4(0.);return FOCUS.xyz;}
  vec3 speed=vec3(1.7,-7.7-hash(cell+17.)*2.2,.48);
  vec3 at=vec3(hit.x,0.,hit.y)+speed*age;
  vec3 from=at-EYE;
  float dist=length(from);
  // Short, dim streaks in front of the player. Suppress near-camera drops.
  float behind=smoothstep(-4.,2.,dist-length(FOCUS.xyz-EYE));
  float a=strength*smoothstep(2.5,7.,dist)*smoothstep(0.,.35,at.y);
  a*=(1.-smoothstep(8.,10.,at.y))*(1.-smoothstep(11.,13.7,length(hit-FOCUS.xz)));
  a*=mix(.10,.31,behind)*(.65+.35*hash(cell+211.));
  if(a<=.0001){paint=vec4(0.);return FOCUS.xyz;}
  vec3 tint=vec3(.54,.65,.80)+.08*SUN+.25*lamps(at,vec3(0.,1.,0.));
  paint=vec4(min(tint,vec3(1.)),a);
  return at+right*corner.x*(.004+.00092*dist)+speed*corner.y*mix(.008,.017,behind);
}

// Where a mote is. `weather` is fall speed, drift, size and twinkle.
vec4 moteAt(vec4 seed,vec4 weather,out float seen){
  vec3 box=vec3(34.,13.,34.),p=seed.xyz*box;
  p.y-=TIME*weather.x*(.6+.8*seed.w);
  p.xz+=vec2(sin(TIME*.5+seed.w*40.),cos(TIME*.37+seed.w*60.))*weather.y+vec2(weather.y*.4*TIME,0.);
  vec3 low=vec3(FOCUS.x,0.,FOCUS.z)-box*vec3(.5,0.,.5);
  p=low+mod(p-low,box);
  float pulse=mix(1.,.5+.5*sin(TIME*(1.4+seed.w*2.)+seed.w*90.),weather.w);
  seen=(1.-smoothstep(.36,.5,max(abs(p.x-FOCUS.x),abs(p.z-FOCUS.z))/box.x))*pulse*smoothstep(0.,1.2,p.y)*smoothstep(13.,10.,p.y);
  return vec4(p,weather.z*(.5+seed.w));
}

//# streak
// Pigmented edge for light backgrounds, hot centre on dark ground. The
// trailing end narrows in the direction opposite the launch velocity.
vec4 amberStreak(vec2 q,vec3 ink) {
  float t=.5+.5*q.y,aa=clamp(.46*fwidth(q.x),.025,.22);
  float span=(.045+.32*t)*(1.-smoothstep(.71,1.,t));
  float d=abs(q.x);
  float coverage=(1.-smoothstep(span-aa,span+aa,d))*smoothstep(0.,.15,t)*(1.-smoothstep(.86,1.,t));
  float core=(1.-smoothstep(.12*span,.44*span+aa,d))*smoothstep(.12,.64,t);
  return vec4(mix(vec3(.68,.080,.008),ink,core),coverage);
}
//# gate
// Keep the whole silhouette off the player, even as they pass behind it.
float lockVisibility(vec3 at){
  if(HERO_TALL<=0.)return 1.;
  vec3 aim=HERO.xyz+vec3(0.,.5*HERO_TALL,0.)-EYE;
  float distanceToHero=max(.001,length(aim));
  vec3 d=at-EYE;
  float t=max(0.,dot(aim,d))/(distanceToHero*distanceToHero);
  float radius=max(.38,max(.42*HERO_TALL,HERO.w))*t;
  return smoothstep(radius+.05,radius+.30,length(d-aim*t));
}
// A muted split ring in the ground plane and a camera-facing lock.
// Linear RGB and coverage. The keyhole is opaque against a bright lamp.
vec4 gateMark(vec2 p,bool lock){
  float aa=clamp(.7*max(fwidth(p.x),fwidth(p.y)),.009,.22);
  float edge,hole=1.;
  vec3 face;
  if(lock){
    vec2 d=abs(p+vec2(0.,.28))-vec2(.50,.33);
    float body=length(max(d,vec2(0.)))+min(max(d.x,d.y),0.)-.095;
    float shackle=abs(length(vec2(p.x,max(0.,p.y-.33)))-.37)-.109;
    edge=min(body,max(shackle,-p.y));
    hole=min(length(p+vec2(0.,.22))-.17,max(abs(p.x)-.084,abs(p.y+.41)-.14));
    face=vec3(.61,.69,.74);
  }else{
    edge=max(abs(length(p)-.86)-.062,.37-abs(p.x));
    face=vec3(.28,.35,.42);
  }
  float outline=lock?.105:.042;
  float a=1.-smoothstep(-aa,aa,edge-outline);
  float fill=1.-smoothstep(-aa,aa,max(edge,-hole));
  return vec4(mix(vec3(.005,.012,.028),face,fill),a);
}
