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
#define SUN (CINEMA?look[2].rgb*1.3:look[2].rgb)
#define EXPOSURE look[2].w
#define ABOVE (CINEMA?look[3].rgb*.8:look[3].rgb)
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
// The cinematic look. SATURATION is 0 in the classic look and 1 is as picked.
// SHAFTS and BLOOM are shares of the usual strength.
#define SATURATION look[10].w
#ifdef CLASSIC
#define CINEMA false
#else
#define CINEMA (SATURATION>0.)
#endif
#define SHAFTS look[20].w
#define BLOOM look[21].w
const int LAMPS=6; // xyz and radius from look[12], colours from look[18]

// Whole numbers, so every GPU draws the same patches and stars.
uint mixer(uvec2 q){q=q*uvec2(1597334673u,3812015801u);uint n=(q.x^q.y)*1597334673u;return n^(n>>15u);}
float hash(vec2 p){return float(mixer(uvec2(ivec2(floor(p))+32768))>>8u)/16777216.;}
float value(vec2 p){
  vec2 i=floor(p),f=p-i;f=f*f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);
}
float speckle(vec2 p){return fract(52.9829189*fract(dot(p,vec2(.06711056,.00583715))));}
// Loose stones, one to a cell and wholly inside it, so no neighbour is asked.
// Slope in xy, tone in z, cover in w. `share` of the cells have one, `px` is a
// pixel in cells. They fade out where they would be smaller than a few pixels.
vec4 stones(vec2 p,float share,float px){
  float seen=1.-smoothstep(.12,.3,px);
  vec2 i=floor(p),f=p-i;
  if(seen<=0.||hash(i+91.)>share)return vec4(0.);
  float size=mix(.16,.44,hash(i+57.)),turn=hash(i+23.)*6.283;
  vec2 d=(f-mix(vec2(size),vec2(1.-size),vec2(hash(i+13.),hash(i+29.))))/size;
  float c=cos(turn),s=sin(turn);
  vec2 e=vec2(c*d.x-s*d.y,(s*d.x+c*d.y)*1.35);
  float r=sqrt(length(e*e)),edge=px/size+.12; // rounder than a square, flatter than a ball
  return vec4(d*r*r,hash(i+71.),1.-smoothstep(1.-edge,1.,r))*seen;
}
// Gravel in bare earth, as relief for the sun and lamps and as a change of tone.
vec3 gravel(vec3 c,vec2 p,float px,float share,inout vec3 n){
  vec2 q=mat2(.8,.6,-.6,.8)*p;
  // Clods between the stones.
  float near=(1.-smoothstep(.012,.06,px))*min(1.,share*2.2);
  if(near>0.){
    vec2 e=q*11.;
    float a=value(e),x=value(e+vec2(.35,0.))-a,z=value(e+vec2(0.,.35))-a;
    n.xz-=vec2(.8*x+.6*z,-.6*x+.8*z)*.9*near;c*=1.+.5*(a-.5)*near;
  }
  vec4 grit=stones(p*17.+3.,min(1.,share*1.5),px*17.),big=stones(q*4.6,share*.75,px*4.6);
  vec3 grey=vec3(dot(c,vec3(.33)))*vec3(1.08,1.,.9);
  c=mix(c,mix(c,grey,.6)*(.68+.7*grit.z),.75*grit.w);
  c=mix(c,mix(c,grey,.75)*(.68+.6*big.z),big.w);
  n.xz+=grit.xy*grit.w*.8+vec2(.8*big.x+.6*big.y,-.6*big.x+.8*big.y)*big.w*1.1;
  n=normalize(n);
  return c;
}

// Bare earth in a meadow, 0 to 1. It is rare, has bays and tongues instead of a
// round outline, and comes more often where the land leans. Ground and grass ask alike.
float bareAt(vec2 p,float lean){
  float more=.34*smoothstep(.03,.2,lean);
  float place=value(p*.13+31.);
  if(place+more<.6)return 0.;
  vec2 q=p+3.4*vec2(value(p*.43+3.),value(p*.43+57.));
  return smoothstep(.69,.93,.62*place+.38*value(q*.8)+more);
}

// Khronos PBR Neutral: colours stay as they were picked and only highlights
// above .76 roll off. It takes a little white out of dark colours, which makes
// them deep and rich. All of it turns black holes into shadows, so DEPTH says
// how much, always below 1.
// The cinematic look first adds a little contrast around middle grey and cools
// the shadows. Hues stay where they were picked.
vec3 graded(vec3 c){
  float y=max(1e-4,dot(c,vec3(.2126,.7152,.0722)));
  c=max(vec3(0.),mix(vec3(y),c,SATURATION*1.05));
  c*=clamp(pow(y/.3,.16),.7,1.07);
  return c*mix(vec3(.985,.998,1.03),vec3(1.012,1.,.98),smoothstep(.02,.3,y));
}
vec3 curve(vec3 c){
  c=max(c,vec3(0.));
  if(CINEMA)c=graded(c);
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
#ifdef PX_SHADES
// Six sides of a cube around up to four lamps, one lamp to a row. The hosts
// draw them for the cinematic look, play/shades.blood chooses.
#ifdef GL_ES
uniform highp sampler2DShadow lampDepth;
layout(std140) uniform Shades{vec4 shades[4];};
#else
uniform sampler2DShadow lampDepth;
uniform vec4 shades[4]; // light from 1, weight, near, reach
#endif
vec4 lampSide(vec3 q){ // across, up, forward and the number of the side
  vec3 a=abs(q);
  if(a.x>=a.y&&a.x>=a.z)return q.x>0.?vec4(q.z,q.y,a.x,0.):vec4(-q.z,q.y,a.x,1.);
  if(a.y>=a.z)return q.y>0.?vec4(q.x,q.z,a.y,2.):vec4(-q.x,q.z,a.y,3.);
  return q.z>0.?vec4(-q.x,q.y,a.z,4.):vec4(q.x,q.y,a.z,5.);
}
float lampShade(int i,vec3 n,vec3 toLight){
  if(!CINEMA)return 1.;
  for(int row=0;row<4;row++){
    vec4 s=shades[row];
    if(int(s.x)!=i+1)continue;
    float size=float(textureSize(lampDepth,0).y)*.25,k=1.-8./512.;
    float far=max(abs(toLight.x),max(abs(toLight.y),abs(toLight.z))),texel=2.*far/(size*k);
    float slope=1.-clamp(dot(n,toLight)*inversesqrt(dot(toLight,toLight)+1e-6),0.,1.);
    vec4 side=lampSide(n*texel*(.7+1.6*slope)-toLight);
    if(side.z<=s.z||side.z>=s.w)return 1.;
    vec2 at=side.xy/side.z*k*.5+.5;
    float level=(s.w-s.z*s.w/side.z)/(s.w-s.z)-.0004,e=1./size,seen=0.;
    // Eight filtered reads on a spiral, held inside this side.
    vec2 way=vec2(1.,0.);
    for(int j=0;j<8;j++){
      vec2 q=clamp(at+way*(2.2*e*sqrt((float(j)+.5)/8.)),vec2(.75*e),vec2(1.-.75*e));
      way=mat2(-.7373688,.6754903,-.6754903,-.7373688)*way;
      seen+=.125*textureLod(lampDepth,vec3((q+vec2(side.w,float(row)))*vec2(1./6.,.25),level),0.);
    }
    return mix(1.,seen,s.y);
  }
  return 1.;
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
#ifdef PX_SHADES
    if(fall>.001)fall*=lampShade(i,n,d);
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
float sunlit(vec3 p,vec3 n){return mix(1.,shadowAt(p,n),CINEMA?.4+.6*SHADE:SHADE);}

// Light from everywhere. The ground gives back the colour it has where the sun
// reaches it, most to what is low and faces down.
vec3 around(vec3 n,float high){
  if(!CINEMA)return mix(BELOW,ABOVE,.5+.5*n.y);
  vec3 soil=SOIL*(ABOVE*.8+SUN*(.62*max(0.,SUN_WAY.y)));
  vec3 low=mix(BELOW*.66,soil,.42/(1.+.3*max(0.,high)));
  float side=1.-abs(n.y);
  return mix(low,ABOVE*1.04,.5+.5*n.y)+HORIZON*(.04*side*side)*(1.-.6*NIGHT);
}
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
// How much light comes through from the other side, 0..1. A shader with leaves
// sets it before it asks for the light.
float thin=0.;
vec3 surfaceLight(vec3 at,vec3 n,vec3 v,vec3 c,float rough,float metal,float cavity,float foot){
  // Water darkens porous materials and smooths the upper faces first.
  if(RAIN!=0.){
    float wet=abs(RAIN)*smoothstep(-.25,.86,n.y);
    c*=1.-.26*wet*(1.-metal);
    rough*=1.-.55*wet;
  }
  rough=clamp(rough,.09,1.);
  float nl=max(dot(n,SUN_WAY),0.),nv=max(dot(n,v),.02);
#ifdef CLASSIC
  float sun=nl>0.?nl*sunlit(at,n):0.;
#else
  // One look at the shadow serves the lit face and what shines through a leaf.
  float side=dot(n,SUN_WAY),lit=side>0.||(thin>0.&&CINEMA)?sunlit(at,side>0.?n:-n):0.,sun=nl*lit;
#endif
  // An object is darker at its foot, which seats it on the floor.
  float settle=cavity*mix(.58,1.,smoothstep(0.,.55,at.y-foot));
  vec3 ambient=around(n,at.y)*settle,glow=lamps(at,n);
  vec3 h=normalize(v+SUN_WAY);
  float a=rough*rough,nh=max(dot(n,h),0.),d=nh*nh*(a*a-1.)+1.;
  float lobe=a*a/(d*d*(.5+rough)*4.*max(.12,pow(max(dot(SUN_WAY,h),0.),2.)));
  vec3 f0=mix(vec3(.04),c,metal),fresnel=f0+(max(vec3(1.-rough),f0)-f0)*pow(1.-nv,5.);
  vec3 r=reflect(-v,n);
  vec3 mirror=mix(BELOW*.8,skyAt(vec3(r.x,abs(r.y),r.z)),smoothstep(-.25,.2,r.y));
  vec3 color=c*(1.-metal)*(ambient+SUN*sun+glow);
  color+=min(lobe,6.)*f0*SUN*sun+mirror*fresnel*settle*(1.-.45*rough);
  color+=c*metal*(ambient*.35+glow*.6);
#ifndef CLASSIC
  // The sun behind a leaf shines through it, yellower and brightest towards it.
  if(CINEMA&&thin>0.&&side<0.){
    float glare=pow(max(0.,dot(-v,SUN_WAY)),6.);
    color+=thin*c*vec3(1.12,1.1,.62)*SUN*(lit*(.7*glare*sqrt(-side)-.5*side));
  }
#endif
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

// The same for something that covers the view as a whole. A tag holds what a
// model does in front of the player (1 opens, 2 is a closed goal) plus 4 for
// each of 31 steps in which it goes away.
bool veiled(int tag,vec2 pixel){return float(tag>>2)>speckle(pixel)*31.;}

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
// The cinematic sun: sharp where a thing touches the ground, softer the farther
// away it is. One fixed spiral of samples, so there is no grain, and an edge
// stays where it is while the camera moves. `slope` is how the depth of the
// receiving plane changes for one texel, `metre` one metre of depth, and `wide`
// the texels in a metre.
float softSun(highp sampler2DShadow map,vec3 s,vec2 texel,vec4 area,vec2 slope,float metre,float wide){
  const mat2 turn=mat2(-.7373688,.6754903,-.6754903,-.7373688);
  float reach=min(20.,.30*wide),near=0.,mid=0.,far=0.;
  vec2 way=vec2(1.,0.);
  for(int i=0;i<8;i++){
    vec2 o=way*(reach*(float(i)+.3)/8.);way=turn*way;
    near+=1.-textureLod(map,vec3(clamp(s.xy+o*texel,area.xy,area.zw),s.z+dot(slope,o)),0.);
  }
  if(near<=0.)return 1.;
  way=vec2(1.,0.);
  for(int i=0;i<4;i++){
    vec2 o=way*(reach*(float(i)+.3)/4.);way=turn*way;
    vec3 q=vec3(clamp(s.xy+o*texel,area.xy,area.zw),s.z+dot(slope,o));
    mid+=1.-textureLod(map,q-vec3(0.,0.,.5*metre),0.);
    far+=1.-textureLod(map,q-vec3(0.,0.,2.5*metre),0.);
  }
  // From the shares of near and far blockers to a mean distance in metres.
  float away=.12+min(6.,2.*(.9*mid+5.*far)/near);
  float r=clamp(away*(.028+.03*max(0.,CLOUDS-.35))*wide,1.1,reach),lit=0.;
  for(int i=0;i<16;i++){
    vec2 o=way*(r*sqrt((float(i)+.5)/16.));way=turn*way;
    lit+=textureLod(map,vec3(clamp(s.xy+o*texel,area.xy,area.zw),s.z+dot(slope,o)),0.);
  }
  return lit*.0625;
}
// Depth of a plane with this normal for one texel to the right and up.
vec2 planeSlope(mat4 frame,vec3 n,float texel){
  vec3 x=vec3(frame[0].x,frame[1].x,frame[2].x),y=vec3(frame[0].y,frame[1].y,frame[2].y),z=vec3(frame[0].z,frame[1].z,frame[2].z);
  float span=length(z),into=dot(n,z)/span;
  if(abs(into)<.15)into=into<0.?-.15:.15;
  return -vec2(dot(n,x)/length(x),dot(n,y)/length(y))/into*(texel*.5*span);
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
  float seen=CINEMA&&size>=1536.?softSun(shadowMap,s,vec2(1./size),vec4(0.,0.,1.,1.),planeSlope(frame,n,texel),depth,1./texel):castFilter(s,size,depth);
  return vec4(s,mix(seen,1.,smoothstep(.42,.5,rim)));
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
float landSoft(vec3 q,float which,vec3 n){
  mat4 frame=landLights[int(which)];
  vec2 texel=1./vec2(textureSize(landShadow,0));
  float m=2./(length(vec3(frame[0].x,frame[1].x,frame[2].x))*float(textureSize(landShadow,0).y));
  float metre=.5*length(vec3(frame[0].z,frame[1].z,frame[2].z));
  q.x=(q.x+which)*.5;
  return softSun(landShadow,q,texel,vec4(.5*which+texel.x,0.,.5*which+.5-texel.x,1.),planeSlope(frame,n,m),metre,1./m);
}
#ifdef CLASSIC
float landShade(vec3 p,vec3 n){
  vec3 q=.5+.5*(landLights[0]*vec4(p+n*.07,1.)).xyz,e=abs(q-.5);
  if(max(e.x,max(e.y,e.z))<.488)return landTile(q,0.);
  q=.5+.5*(landLights[1]*vec4(p+n*.34,1.)).xyz;
  e=abs(q-.5);
  float edge=max(e.x,max(e.y,e.z));
  return edge>=.49?1.:mix(landTile(q,1.),1.,smoothstep(.40,.49,edge));
}
#else
float landShade(vec3 p,vec3 n){
  float which=0.;
  vec3 q=.5+.5*(landLights[0]*vec4(p+n*.07,1.)).xyz,e=abs(q-.5);
  if(max(e.x,max(e.y,e.z))>=.488){
    which=1.;
    q=.5+.5*(landLights[1]*vec4(p+n*.34,1.)).xyz;
    e=abs(q-.5);
  }
  float edge=max(e.x,max(e.y,e.z));
  if(which>0.&&edge>=.49)return 1.;
  float seen=CINEMA&&textureSize(landShadow,0).y>=1536?landSoft(q,which,n):landTile(q,which);
  return which>0.?mix(seen,1.,smoothstep(.40,.49,edge)):seen;
}
#endif

//# hills
// Land with a shape. One texel holds the height of each line of heights in
// whole centimetres, wrapped around every 2048 m. A program defines HILLS
// before it takes in this file, and one without it draws flat ground at y 0.
uniform highp isampler2D heightMap;
float landLine(ivec2 c){return float(texelFetch(heightMap,(c+32)&1023,0).r)*.01;}
// The two triangles of play/terrain.blood.
float landHigh(vec2 p){
  vec2 c=floor(p*.5),f=p*.5-c;
  ivec2 i=ivec2(c);
  float b=landLine(i+ivec2(1,0)),d=landLine(i+ivec2(0,1));
  if(f.x+f.y<=1.){float a=landLine(i);return a+f.x*(b-a)+f.y*(d-a);}
  float e=landLine(i+ivec2(1,1));
  return e+(1.-f.x)*(d-e)+(1.-f.y)*(b-e);
}
// 1 less the height of the normal, over four metres.
float landLean(vec2 p){
  vec2 s=vec2(landHigh(p+vec2(2.,0.))-landHigh(p-vec2(2.,0.)),landHigh(p+vec2(0.,2.))-landHigh(p-vec2(0.,2.)))*.25;
  return 1.-inversesqrt(1.+dot(s,s));
}

//# soil
// The creator's own pictures on the ground, see play/soils.blood. A program
// takes this part in before `map` and `ground`, and pays nothing until it
// defines SOILS. One layer of the three pictures for each surface:
// colour, relief, and occlusion with roughness.
#ifdef SOILS
uniform highp sampler2DArray soilColour,soilRelief,soilMatter;
// Two rows for grass, woods, path and steep: tiles per metre, strength, relief
// or 0, 1 with a picture of the matter and 2 more to hide the repeat. Then the
// tint and the layer.
uniform vec4 soils[8];
// How the ground and its height change from one pixel to the next.
vec2 soilX=vec2(0.),soilY=vec2(0.),soilRise=vec2(0.);
float soilOn(int which){return soils[which*2].y;}
// The colour of a surface at p metres. n gets its relief along x and up the
// picture, matter its occlusion and roughness.
vec3 soilAt(int which,vec2 p,vec2 dx,vec2 dy,out vec2 n,out vec2 matter){
  vec4 a=soils[which*2],b=soils[which*2+1];
  vec2 q=p*a.x;dx*=a.x;dy*=a.x;
  n=vec2(0.);matter=vec2(1.,.9);
  float layer=b.w,k=0.;
  vec2 o=vec2(0.),t=vec2(0.);
  bool roam=a.w>1.5;
  // Two copies of the picture from different places, and between them the one
  // that is more of a colour. No eye finds the step from one tile to the next.
  if(roam){
    float at=value(q*.62+layer*17.)*5.+value(q*.21+3.)*4.;
    float i=floor(at);
    k=at-i;
    o=vec2(hash(vec2(i,layer)),hash(vec2(i+31.,layer)));
    t=vec2(hash(vec2(i+1.,layer)),hash(vec2(i+32.,layer)));
  }
  vec3 c=textureGrad(soilColour,vec3(q+o,layer),dx,dy).rgb;
  if(roam){
    vec3 e=textureGrad(soilColour,vec3(q+t,layer),dx,dy).rgb;
    k=smoothstep(.25,.75,k+.35*dot(e-c,vec3(1.)));
    c=mix(c,e,k);
  }
  if(a.z>0.){
    vec2 r=textureGrad(soilRelief,vec3(q+o,layer),dx,dy).xy;
    if(roam)r=mix(r,textureGrad(soilRelief,vec3(q+t,layer),dx,dy).xy,k);
    n=(r*2.-1.)*a.z;
  }
  if(mod(a.w,2.)>.5){
    matter=textureGrad(soilMatter,vec3(q+o,layer),dx,dy).rg;
    if(roam)matter=mix(matter,textureGrad(soilMatter,vec3(q+t,layer),dx,dy).rg,k);
  }
  return c*b.rgb*matter.x;
}
float soilGloss(float rough){return .5*(1.-rough)*(1.-rough);}
// A surface that lies flat over c. `share` is how much of it is here.
vec3 soilOver(int which,vec3 c,vec2 p,float share,inout vec3 n,inout float gloss){
  share*=soilOn(which);
  if(share<=.002)return c;
  vec2 r,matter;
  vec3 e=soilAt(which,p,soilX,soilY,r,matter);
  n=normalize(mix(n,vec3(r.x,1.,-r.y),share));
  gloss=mix(gloss,soilGloss(matter.y),share);
  return mix(c,e,share);
}
// The same on a wall of land with the normal m, seen from the side.
vec3 soilWall(vec3 c,vec3 at,vec3 m,float share,inout vec3 n,inout float gloss){
  share*=soilOn(3);
  if(share<=.002)return c;
  float side=smoothstep(.35,.65,abs(m.x)/max(1e-4,abs(m.x)+abs(m.z)));
  vec3 e=vec3(0.),bump=vec3(0.);
  float rough=0.;
  vec2 r,matter;
  if(side<.999){
    e+=(1.-side)*soilAt(3,vec2(at.x,-at.y),vec2(soilX.x,-soilRise.x),vec2(soilY.x,-soilRise.y),r,matter);
    bump+=(1.-side)*vec3(r.x,r.y,0.);rough+=(1.-side)*matter.y;
  }
  if(side>.001){
    e+=side*soilAt(3,vec2(at.z,-at.y),vec2(soilX.y,-soilRise.x),vec2(soilY.y,-soilRise.y),r,matter);
    bump+=side*vec3(0.,r.y,r.x);rough+=side*matter.y;
  }
  n=normalize(n+bump*share);
  gloss=mix(gloss,soilGloss(rough),share);
  return mix(c,e,share);
}
#endif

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
// Roads and water go on for as far as they are known, and not along the edge of the picture.
vec4 ended(vec4 m,vec2 p){
  float away=length(max(max(land.xy-p,p-land.xy-land.z),0.));
  return m-vec4(away/32.,0.,away/64.,0.);
}
float fertile(vec2 p){
  if(!(MAP_THERE))return 1.;
  vec4 m=ended(textureLod(groundMap,(p-land.xy)/land.z,0.),p);
  return smoothstep(3.2,5.,(1.-m.r)*32.)*step((m.b-.5)*64.,-7.)*(1.-smoothstep(.15,.5,m.a));
}
vec3 mapped(vec3 c,vec2 p,vec2 w,inout vec3 n,inout float gloss){
  vec4 m=ended(texture(groundMap,(p-land.xy)/land.z),p);
  float mid=value(p*.31+9.),fine=mix(value(p*2.7),.5,smoothstep(.12,.5,max(w.x,w.y)));
  c*=.82+.36*m.g;
  // Needles and old leaves under the trees.
  float woods=smoothstep(.1,.62,m.a+.22*(mid-.5));
#ifdef SOILS
  vec3 litter=(dot(c,vec3(.33))*vec3(1.05,.8,.42)+c*.25)*(.62+.3*mid+.2*fine);
  c=mix(c,litter,woods*(1.-soilOn(1)));
  c=soilOver(1,c,p,woods,n,gloss);
#else
  c=mix(c,(dot(c,vec3(.33))*vec3(1.05,.8,.42)+c*.25)*(.62+.3*mid+.2*fine),woods);
#endif
  float road=(1.-m.r)*32.+(mid-.5)*1.3+(fine-.5)*.5;
  float px=max(w.x,w.y),middle=(1.-m.r)*32.;
  vec3 earth=mix(vec3(.30,.215,.13),vec3(.40,.31,.20),fine)*(.74+.35*mid);
  float bare=1.-smoothstep(3.,4.3,road);
  if(bare>0.){
    // Wheels press two tracks and push the gravel to the sides.
    float track=(1.-smoothstep(.2,.75,abs(middle-1.05-.3*(mid-.5))))*(1.-smoothstep(.3,1.2,px));
    earth*=1.-.17*track;
#ifdef SOILS
    float own=soilOn(2);
    if(own<1.)earth=gravel(earth,p,px,bare*mix(.62,.12,track)*(1.-own),n);
    earth=soilOver(2,earth,p,1.,n,gloss)*(1.-.12*track*own);
#else
    earth=gravel(earth,p,px,bare*mix(.62,.12,track),n);
#endif
  }
  earth=mix(earth,c,.35*(1.-smoothstep(.25,.95,road)));
  // The edge is not a blur: one tuft after another stands in the earth, and shades it.
  float tufts=mix(.55*value(p*6.3+7.)+.45*value(p*17.),.5,smoothstep(.03,.15,px)),soft=.08+2.*px;
  float open=bare*1.1-.05-tufts;
  earth*=1.-.35*(1.-smoothstep(0.,.3,open))*(1.-smoothstep(.02,.1,px));
  c=mix(c,earth,bare>0.?smoothstep(-soft,soft,open):0.);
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

//# bed
#ifdef HILLS
// What the ground pass knows about the land at its pixel. Hollows and all that
// is drawn on the ground count from there.
float landY=0.;
vec3 landN=vec3(0.,1.,0.);
#endif
// Hollows in the ground for streams and ponds. bedDeep() is hollow() of
// play/beds.blood, line for line, so a picture and the rules agree. The rows are
// from bed_rows() there. A program without this part draws flat ground.
uniform vec4 beds[50];
int bedRow[12];         // the pieces of a curve that dig here, and how deep they may
float bedMost[12];
int bedCount=0;
vec3 bedHit=vec3(0.);   // the ground that the eye sees, not bent by water
float bedHash(ivec2 c){
  uint h=uint(c.x)*374761393u+uint(c.y)*668265263u;
  h=(h^(h>>13u))*1274126177u;
  return float((h^(h>>16u))&65535u)/65535.;
}
float bedNoise(vec2 p){
  vec2 i=floor(p),f=p-i;
  ivec2 c=ivec2(i);
  f=f*f*(3.-2.*f);
  return mix(mix(bedHash(c),bedHash(c+ivec2(1,0)),f.x),mix(bedHash(c+ivec2(0,1)),bedHash(c+ivec2(1,1)),f.x),f.y);
}
// The piece that ends at row i: where it begins, or -1 when none ends here.
int bedStart(int i,int count){
  if(beds[4+i].z>=0.)return i-1;
  return i+1>=count||beds[5+i].z<0.?i:-1;
}
float bedAlong(vec2 p,vec2 a,vec2 e){
  float l=dot(e,e);
  return l>1e-6?clamp(dot(p-a,e)/l,0.,1.):0.;
}
// Collects what lies within `far` metres. Call it before bedDeep. In a wide pond
// more pieces reach a place than there is room for: those that may dig deepest stay.
void bedNear(vec2 p,float far){
  bedCount=0;
  int count=int(beds[0].x);
  if(count==0||any(lessThan(p+far,beds[1].xy))||any(greaterThan(p-far,beds[1].zw)))return;
  for(int i=0;i<count;i++){
    int j=bedStart(i,count),k=bedCount;
    if(j<0)continue;
    vec4 a=beds[4+j],b=beds[4+i];
    vec2 e=b.xy-a.xy;
    float t=bedAlong(p,a.xy,e),wide=far+1.5*max(abs(a.z),abs(b.z));
    vec2 d=p-a.xy-e*t;
    float off=dot(d,d);
    if(off>=wide*wide)continue;
    wide=far+mix(abs(a.z),abs(b.z),t);
    float side=1.-off/(wide*wide),most=side>0.?mix(mod(a.w,8.),mod(b.w,8.),t)*side*side*(3.-2.*side):side;
    if(k<12)bedCount++;
    else{
      k=0;
      for(int q=1;q<12;q++)if(bedMost[q]<bedMost[k])k=q;
      if(bedMost[k]>=most)continue;
    }
    bedRow[k]=i;bedMost[k]=most;
  }
}
float bedDeep(vec2 p){
  if(bedCount==0)return 0.;
  int count=int(beds[0].x);
  float fine=bedNoise(vec2(p.x*1.1+40.,p.y*1.1)),wander=.65*bedNoise(p*.37)+.35*fine-.5,deep=0.;
  for(int k=0;k<bedCount;k++){
    int i=bedRow[k];
    vec4 a=beds[4+bedStart(i,count)],b=beds[4+i];
    vec2 e=b.xy-a.xy;
    float t=bedAlong(p,a.xy,e),ra=floor(a.w/8.),rb=floor(b.w/8.),rough=mix(ra,rb,t)*.01;
    vec2 d=p-a.xy-e*t;
    float wide=mix(abs(a.z),abs(b.z),t)*(1.+rough*.9*wander),side=1.-dot(d,d)/(wide*wide);
    if(side>0.)deep=max(deep,mix(a.w-8.*ra,b.w-8.*rb,t)*(1.-.3*rough*fine)*side*side*(3.-2.*side));
  }
  return deep;
}
// The water level of the stream that digs deepest where bedNear looked, or -99.
float bedLevel(){
  int line=0,k=0;
  for(int q=1;q<bedCount;q++)if(bedMost[q]>bedMost[k])k=q;
  int last=bedRow[k];
  for(int i=1;i<=last;i++)if(beds[4+i].z<0.)line++;
  return beds[2+(line>>2)][line&3];
}
// What the eye sees through the point p of the plane y=0: the place on the
// ground whose colour it gets, bent where the ray enters water.
vec3 bedSeen(vec2 p,out float level){
  level=-99.;
  bedHit=vec3(p.x,0.,p.y);
#ifdef HILLS
  vec3 ray=normalize(bedHit-EYE+vec3(0.,landY,0.));
  // Down is away from the land, which may lean.
  ray.y+=dot(landN.xz,ray.xz)/landN.y;
#else
  vec3 ray=normalize(bedHit-EYE);
#endif
  if(int(beds[0].x)==0||ray.y>-.004)return bedHit;
  bedNear(p,0.);
  float gap=bedDeep(p),was=0.,y=0.,most=beds[0].y;
  if(gap<=0.)return bedHit;
  vec2 run=ray.xz/-ray.y;
  float reach=min(most*length(run),30.)*.5;
  bedNear(p+normalize(run+1e-6)*reach,reach);
  // Short steps first: a flat ray leaves through the near side of the bank.
  for(int i=1;i<=10;i++){
    float t=float(i)*.1;
    y=most*t*mix(t,1.,.45);
    float next=bedDeep(p+run*y)-y;
    if(next<=0.){
      y=mix(was,y,gap/(gap-next));
      break;
    }
    gap=next;was=y;
  }
  bedHit=vec3(p.x+run.x*y,-y,p.y+run.y*y);
  level=bedLevel();
  if(level<=-y)return bedHit;
  float air=max(-level,0.),t=TIME;
  vec2 q=p+run*air;
  vec2 stir=(vec2(value(q*2.3+vec2(t*.5,t*.2)),value(q*2.3+vec2(9.-t*.3,t*.4)))-.5)*.16;
  vec3 bent=refract(ray,normalize(vec3(stir.x,1.,stir.y)),.75);
  run=bent.xz/max(-bent.y,.2);
  float under=y-air;
  for(int i=0;i<3;i++)under=max(0.,mix(under,bedDeep(q+run*under)-air,.75));
  q+=run*under;
  return vec3(q.x,-bedDeep(q),q.y);
}
vec3 bedNormal(vec2 p,float deep){
  const float e=.07;
  return normalize(vec3(bedDeep(p+vec2(e,0.))-deep,e,bedDeep(p+vec2(0.,e))-deep));
}
// Mud, sand and pebbles instead of what grows on the flat, wet up to a hand
// above the water, with drifting light below it.
void bedPaint(vec3 at,float level,float px,vec3 slope,inout vec3 c,inout vec3 n,inout float gloss){
  vec2 p=at.xz;
  float deep=-at.y,under=level-at.y,patches=value(p*.83+3.),fine=mix(value(p*5.3),.5,smoothstep(.08,.3,px));
  float bare=smoothstep(.02,.2,deep+.16*(patches-.5));
  vec3 up=vec3(0.,1.,0.),earth=mix(vec3(.21,.155,.095),vec3(.40,.33,.22),.6*patches+.4*fine);
  vec3 bump=up;
  earth=gravel(earth,p,px,.25+.5*smoothstep(.35,.7,patches),bump);
  c=mix(c,earth,bare);
  n=normalize(slope+(mix(n,bump,bare)-up));
  float damp=level<-90.?0.:1.-smoothstep(.04,.2,-under+.1*(fine-.5));
  c*=mix(1.,.5,damp);
  gloss=mix(gloss,under>0.?0.:.5,damp*bare);
  if(under<=0.)return;
  // Light gathers in a net of thin lines, here more and there less.
  float t=TIME;
  vec2 bend=p+.22*vec2(value(p*2.9+t*.4),value(p*2.9+vec2(7.,-t*.4)));
  float net=1.-smoothstep(0.,.2+px,abs(value(bend*2.7+t*.33)-value(bend*2.7-t*.29+9.)));
  net=.25*net+net*net*net;
  c*=1.+1.1*net*smoothstep(.25,.7,value(p*.7-t*.1))*exp(-under*.8)*smoothstep(0.,.15,under)*clamp(1.4-px*6.,0.,1.);
  // Red light is gone first.
  c*=exp(-under*vec3(.62,.24,.2));
}

//# ground
// How far the land leans, 0 on the flat.
#ifndef LEAN
#ifdef HILLS
#define LEAN(p) (1.-landN.y)
#else
#define LEAN(p) 0.
#endif
#endif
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
#ifdef PX_SHADES
    if(fall>.001)fall*=lampShade(i,vec3(0,1,0),d);
#endif
    float spread=(1.-dot(l,ray))*mix(25.,140.,film);
    shine+=ink.rgb*fall/(1.+spread*spread);
  }
  return shine*inversesqrt(1.+dot(shine,shine)*.10);
}
// One thin stroke in the floor itself, so the feet, steps and walls occlude
// it. HERO_TALL is zero for title, first person and non-playing views.
vec3 footMark(vec3 color,vec2 delta,float radius,vec2 w,float px,float rim,float dry,float high){
  if(HERO_TALL<=0.||px>=.09||radius>.68||radius<.44||dry<=0.)return color;
  // Project the pixel footprint onto the radius. Integrate the 24 mm line
  // over that width and fade it away as the ground recedes.
  float width=dot(abs(delta),w)/radius;
  float line=clamp((.012+.5*width-abs(radius-.558))/width,0.,min(1.,.024/width));
  float cover=(1.-smoothstep(.045,.09,px))*(1.-smoothstep(.02,.40,abs(high)));
  cover*=smoothstep(0.,.2,HERO_TALL)*(1.-smoothstep(-.35,-.14,rim))*dry;
  float tone=.34+.46*smoothstep(.03,.33,dot(color,vec3(.213,.715,.072)));
  return mix(color,ACCENT*tone,.52*line*cover);
}

// Drifting water of one colour, for ground style 4 and for the basins of
// `pool`. Returns how much of it a bright web covers.
float waterSkin(vec2 p,float px,float mid,inout vec3 c,out vec3 n){
  float t=TIME,e=.22;
  vec2 a=p*.42+vec2(t*.13,t*.09),b=p*.9-vec2(t*.17,-t*.12);
  float h=value(a)+.5*value(b),hx=value(a+vec2(e,0))+.5*value(b+vec2(e*2.1,0)),hz=value(a+vec2(0,e))+.5*value(b+vec2(0,e*2.1));
  n=normalize(vec3((h-hx)*.55*mid,1.,(h-hz)*.55*mid));
  c*=mix(.72,1.24,smoothstep(.35,1.15,h));
  // Light gathers in a drifting web, brighter in patches. Rough water foams.
  float web=1.-smoothstep(0.,.07+px*.8,abs(value(p*1.05+t*.23)-value(p*1.05-t*.19+9.)));
  float patches=smoothstep(.25,.8,value(p*.19+t*.03));
  c+=(c*.9+.012)*web*(.25+.75*patches)*mid;
  return web*patches;
}

// The ground at p, which is `w` metres wide on a pixel. PLAY.md names the styles.
vec3 groundLight(vec2 p,vec2 w){
  float px=max(w.x,w.y),fine=clamp(1.4-px*9.,0.,1.),mid=clamp(1.4-px*1.6,0.,1.);
  int style=int(STYLE+.5);
  bool harm=style>=16;style&=15;
#ifdef BEDS
  float level;
  vec3 at=bedSeen(p,level),slope=at.y<0.?bedNormal(at.xz,-at.y):vec3(0.,1.,0.);
  p=at.xz;
#else
  vec3 at=vec3(p.x,0.,p.y);
#endif
  vec3 c=SOIL,n=vec3(0,1,0),extra=vec3(0.);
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
    // Strands of short grass, dark at the root, where a pixel can hold them.
    float strands=1.-smoothstep(.011,.03,px);
    if(strands>0.){
      vec2 e=vec2(p.x*.92+p.y*.39,p.y*.92-p.x*.39);
      float turf=.55*value(vec2(p.x*22.+blades*4.,p.y*6.))+.45*value(vec2(e.x*30.-clump*9.,e.y*8.+blades*3.));
      c*=1.+strands*(mix(-.16,.11,smoothstep(.22,.72,turf)));
      // Single blades up close: the higher of two crossing layers, with lighter tips.
      float hair=1.-smoothstep(.005,.013,px);
      if(hair>0.){
        vec2 o=vec2(p.x*.88-p.y*.47,p.y*.88+p.x*.47);
        float tip=smoothstep(.34,.86,max(value(vec2(e.x*58.+blades*5.,e.y*13.)),value(vec2(o.x*51.-blades*4.,o.y*12.)+37.)));
        c*=1.+hair*(mix(vec3(-.34,-.30,-.30),vec3(.34,.24,.06),tip));
      }
    }
#ifdef SOILS
    c=soilOver(0,c,p,1.,n,gloss)*mix(1.,.9+.2*wide,soilOn(0));
#endif
    float bare=bareAt(p,LEAN(p));
#ifdef SOILS
    bare*=1.-soilOn(0);    // a picture has its own bare spots
#endif
    if(bare>0.){
      // Towards the middle one tuft after another is missing.
      float tufts=mix(.55*value(p*6.3+blades)+.45*value(p*17.),.5,smoothstep(.03,.15,px)),soft=.08+2.*px;
      float open=bare*1.25-tufts,dirt=smoothstep(-soft,soft,open);
      // Earth is as bright as the grass around it, day or night.
      vec3 bump=n,earth=dot(c,vec3(.33))*vec3(1.62,1.12,.68)*(.78+.4*value(p*2.3));
      earth=gravel(earth,p,px,.45*bare,bump);
      // It lies a little lower, in the shade of the blades around it.
      earth*=1.-.4*(1.-smoothstep(.0,.3,open))*(1.-smoothstep(.02,.1,px));
      c=mix(c,earth,dirt*.92);
      n=mix(n,bump,dirt);
    }
  }else if(style==3){
    c*=.9+.2*wide;
    c=mix(c,c*1.55+.012,rule(p,1.,.012,w)*.5*fine);
    c=mix(c,c*1.9+.02,rule(p,5.,.025,w)*.6*mid);
    vec2 m=p-BOUNDS.xy;float r=length(m),ring=band(r-3.,.05,px)+band(r-.32,.05,px)*.8;
    if(arena>.5)ring+=band(m.y,.035,px)*step(rim,0.)*step(3.,r)*step(abs(m.x),BOUNDS.z);
    extra+=ACCENT*ring*.4;gloss=.5;
  }else if(style==4){
    float web=waterSkin(p,px,mid,c,n);
    if(harm)c=mix(c,vec3(.72,.84,.87),web*.55*mid);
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
#ifdef SOILS
  if(style!=2&&style!=4)c=soilOver(0,c,p,1.,n,gloss);
#endif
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
#ifdef BEDS
  if(at.y<0.)bedPaint(at,level,px,slope,c,n,gloss);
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
  float high=HERO.y;
#ifdef HILLS
  // What grows holds on to a slope up to here. Steeper ones show earth and rock.
  float steep=smoothstep(.80,.60,landN.y+.09*(wide-.5))*(style==2||style==7||style==6?1.:0.);
  if(steep>0.&&at.y>-.01){
    float layer=value(vec2((p.x+p.y)*.23,landY*1.7+wide*3.)),chip=mix(value(p*1.9+landY),.5,smoothstep(.2,.7,px));
    vec3 rock=mix(vec3(.21,.185,.155),vec3(.40,.37,.33),.55*layer+.45*chip);
#ifdef SOILS
    c=mix(c,rock,steep*(1.-soilOn(3)));
    n=normalize(n+vec3(chip-.5,0.,layer-.5)*.7*steep*(1.-soilOn(3))*mid);
    c=soilWall(c,vec3(p.x,landY,p.y),landN,steep,n,gloss);
#else
    c=mix(c,rock,steep);
    n=normalize(n+vec3(chip-.5,0.,layer-.5)*.7*steep*mid);
#endif
  }
  n=normalize(vec3(n.x+landN.x,n.y*landN.y,n.z+landN.z));
  at.y+=at.y<0.?landHigh(p):landY;
  high=length(p-HERO.xz)<3.?HERO.y-landHigh(HERO.xz):9.;
#endif
  float shadow=sunlit(at,n),nl=max(dot(n,SUN_WAY),0.);
  vec3 v=normalize(EYE-at),pool=lamps(at,n);
  // Contact darkening under the player keeps jumps readable.
  float radius=length(p-HERO.xz);
  float under=radius/max(.2,HERO.w*1.35),drop=(1.-smoothstep(.15,1.,under))*.5*clamp(1.-high*.16,.35,1.);
  vec3 color=c*((CINEMA?around(n,9.):mix(BELOW,ABOVE,.94))+SUN*(nl*shadow)+pool)*(1.-drop);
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
  return hazed(footMark(color,p-HERO.xz,radius,w,px,rim,dry,high)+extra,at);
}

//# pool
// The surface of a basin, from play/pool_mesh.blood. `w` is the pixel in
// metres, `run` the flow in m/s, `shore` the metres to a wall, below zero on
// falling water. rgb is light before the tone curve, a how much it covers.
float foamGrain(vec2 p){return .6*value(p*3.1+TIME*.21)+.4*value(p*7.7-TIME*.17);}
vec4 poolLight(vec3 at,vec2 w,float depth,vec2 run,float foam,float shore,vec4 ink,vec2 slope){
  // Without a colour of its own it is like the water around the scene.
  bool falling=shore<-.5,dug=ink.a>1.5&&!falling;
  vec3 tint=fract(ink.a*.5)>.2&&int(STYLE+.5)==4?SOIL:ink.rgb;
  float px=max(w.x,w.y),mid=clamp(1.4-px*1.6,0.,1.);
#ifdef BEDS
  // Over a hollow the depth is exact at every pixel, and so is the shore.
  if(dug){bedNear(at.xz,0.);depth=at.y+bedDeep(at.xz);}
#ifdef LAND_UNDER
  if(dug)depth-=LAND_UNDER(at.xz);
#endif
#endif
  // Falling water runs down its sheet.
  vec2 p=falling?vec2((at.x+at.z)*2.6,at.y*.7+TIME*2.6):at.xz;
  if(falling)run=vec2(0.);
  // The pattern goes with the flow for a while and starts again under a second
  // one, so it never stretches. Patches start at different times.
  float turn=TIME*.45+value(at.xz*.21)*2.,a=fract(turn),b=fract(turn+.5),k=abs(1.-2.*a);
  vec2 pa=p-run*(a-.5)/.45,pb=p-run*(b-.5)/.45;
  vec3 c=tint,n;
  waterSkin(pa,px,mid,c,n);
  if(dug)c=mix(tint,c,.45);
  float grain=foamGrain(pa);
  if(dot(run,run)>.0001){
    vec3 cb=tint,nb;
    waterSkin(pb,px,mid,cb,nb);
    c=mix(c,cb,k);n=mix(n,nb,k);
    grain=mix(grain,foamGrain(pb),k);
  }
  n=normalize(n+vec3(slope.x,0.,slope.y)*.8);
  // Water laps at walls and around whoever stands in it.
  float lap=.035+.05*value(at.xz*1.9+vec2(TIME*.31,-TIME*.23));
  float line=falling?0.:1.-smoothstep(lap,lap+.05+px,shore);
  // On a bank the water only leaves flecks behind.
  if(dug)line=max(line,.55*(1.-smoothstep(lap*.3,lap*.6+.03,depth))*smoothstep(.42,.68,value(at.xz*5.3+vec2(TIME*.2,0.))));
  if(HERO_TALL>0.&&at.y>HERO.y+.05&&at.y<HERO.y+HERO_TALL){
    float ring=distance(at.xz,HERO.xz)-HERO.w;
    line=max(line,(1.-smoothstep(lap,lap+.07+px,abs(ring)))*.8);
  }
  float white=max(smoothstep(1.02-foam,1.42-foam,grain+.35)*min(1.,foam*1.6),line*(.35+.65*grain));
  // Dense foam still has light and dark in it.
  white*=.62+.55*grain;
  c=mix(c,vec3(.72,.84,.87),min(1.,white)*.85);
  float shadow=sunlit(at,n),nl=max(dot(n,SUN_WAY),0.);
  vec3 v=normalize(EYE-at),near=lamps(at,n),r=reflect(-v,n);
  float f=.03+.97*pow(1.-clamp(dot(n,v),0.,1.),5.);
  vec3 color=c*(mix(BELOW,ABOVE,.94)+SUN*(nl*shadow)+near);
  color+=skyAt(vec3(r.x,abs(r.y),r.z))*f*.92+near*.11;
  color+=SUN*shadow*1.29*pow(max(dot(r,SUN_WAY),0.),90.);
  // Shallow water shows its floor, deep water its own colour.
  float body=falling?.45:mix(.42,.94,1.-exp(-depth*1.1));
  if(dug)body=mix(.06,.9,1.-exp(-depth*.85));
  return vec4(hazed(color,at),max(max(body,f),min(1.,white)*.92)*smoothstep(0.,dug?.035:.07,depth));
}

//# grass
#ifndef LEAN
#define LEAN(p) 0.
#endif
// How high the player is above the ground.
#ifndef HERO_UP
#define HERO_UP HERO.y
#endif
// Tufts wrap around the focus, so a fixed number covers a level of any size.
// `blade` is across, height and bend, `tuft` x z in 0..1, turn and size.
// The height of the result is below zero where nothing grows.
vec3 grassAt(vec3 blade,vec4 tuft,out vec3 paint){
  const float patchSize=46.;
  vec2 home=tuft.xy*patchSize,p=home+patchSize*floor((FOCUS.xz-home)/patchSize+.5);
  float away=distance(p,FOCUS.xz)/patchSize*2.,clump=smoothstep(.3,.62,value(p*.32));
  float grow=tuft.w*clump*(1.-smoothstep(.78,.98,away));
  grow*=1.-smoothstep(.25,.6,bareAt(p,LEAN(p)));
#ifdef BEDS
  // The banks are bare.
  bedNear(p,0.);
  grow*=1.-smoothstep(.0,.04,bedDeep(p));
#endif
#ifdef GROUND_MAP
  grow*=fertile(p);
#endif
  float c=cos(tuft.z),s=sin(tuft.z),sway=sin(TIME*1.9+p.x*.6+p.y*.4)*.09+sin(TIME*4.3+p.x*2.)*.025;
  vec3 v=vec3(blade.x*c-blade.z*s,blade.y,blade.x*s+blade.z*c)*grow*.42;
  v.xz+=vec2(sway,sway*.6)*blade.y*blade.y*grow;
  vec2 push=p-HERO.xz;float near=1.-smoothstep(.2,1.05,length(push));
  if(HERO_UP<.6){v.xz+=normalize(push+1e-3)*near*.34*blade.y;v.y*=1.-.55*near;}
  float bloom=step(.93,fract(tuft.z*7.13))*step(.9,blade.y);
  vec3 dirt=SOIL;
#ifdef SOILS
  // Blades in the mean colour of the picture they grow from.
  vec4 sod=soils[1];
  if(soilOn(0)>0.)dirt=mix(dirt,textureLod(soilColour,vec3(.5,.5,sod.w),16.).rgb*sod.rgb,soilOn(0));
#endif
  vec3 root=dirt*vec3(.62,.76,.55),tip=dirt*mix(vec3(1.35,1.32,.8),vec3(1.05,1.25,.95),fract(tuft.z*3.7));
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

//# near
// The half-width pass between the scene and the finish of a cinematic game: how
// open each point is to its surroundings, the sun in the haze before it, and what
// outshines white. The host declares the picture, its depth and its lens, see
// shaders/near.frag. The browser has its own depth range and its floor at y=0.
#ifdef GL_ES
#define SUN_SPACE sunSpace
#else
#define SUN_SPACE lightSpace
#endif
#ifndef FLOOR_Y
#define FLOOR_Y 1.
#endif
#ifndef AHEAD
#define AHEAD(d) (.1/max(1e-5,1.00001-(d)))
#endif
#ifndef NEAR_TAPS
#define NEAR_TAPS 8
#define NEAR_SHUT .36
#define NEAR_STEPS 20
#endif
// Every 4 x 4 block holds sixteen turns and sixteen offsets, each once. The
// finish averages exactly one block, so no grain is left over.
const int turns[16]=int[](0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5);
const int pushes[16]=int[](5,14,3,9,11,0,13,6,2,8,15,4,12,7,1,10);
float ahead(vec2 at){return AHEAD(textureLod(sceneDepth,at,0.).r);}
vec3 viewed(vec2 at){return ahead(at)*vec3((at*2.-1.)*lens*vec2(aspect,1.),1.);}

// Blades of the lawn mark themselves with this alpha. They are too thin to
// count here and would leave dark specks.
bool blade(vec2 at){return abs(textureLod(image,at,0.).a-.5)<.02;}
float open(vec2 at,vec2 size,float grain,float push) {
    if(blade(at)) return 1.;
    vec3 p=viewed(at);
    vec2 e=1./size;
    // The nearer neighbour on each axis lies on the same surface.
    vec3 r=viewed(at+vec2(e.x,0.))-p,l=p-viewed(at-vec2(e.x,0.));
    vec3 u=viewed(at+vec2(0.,e.y))-p,d=p-viewed(at-vec2(0.,e.y));
    vec3 n=normalize(cross(abs(u.z)<abs(d.z)?u:d,abs(r.z)<abs(l.z)?r:l));
    const float reach=1.3;
    float wide=min(.5*size.y*reach/(lens*p.z),.16*size.y);
    if(wide<2.) return 1.;
    float shut=0.;
    for(int i=0;i<NEAR_TAPS;i++) {
        float a=6.2831853*(grain+float(i)*.38196601),t=(float(i)+push)/float(NEAR_TAPS);
        vec2 q=at+vec2(cos(a),sin(a))*(1.5+wide*t*t)*e;
        if(any(lessThan(q,e))||any(greaterThan(q,1.-e))) continue;
        q=(floor(q*size)+.5)*e;
        if(blade(q)) continue;
        vec3 gap=viewed(q)-p;
        float far=length(gap);
        shut+=max(0.,dot(gap,n)/max(far,1e-4)-.09)*(1.-smoothstep(.25*reach,reach,far));
    }
    return 1.-min(.8,shut*NEAR_SHUT)*smoothstep(2.,8.,wide);
}
float sunIn(vec3 p) {
    vec3 s=(SUN_SPACE*vec4(p,1.)).xyz*.5+.5;
    float seen=1.;
    if(all(greaterThan(s,vec3(0.)))&&all(lessThan(s,vec3(1.)))) seen=textureLod(shadowMap,s,0.);
#if !defined(GL_ES) || defined(LANDED)
    if(landOn==0) return seen;
    for(int i=0;i<2;i++) {
        vec3 q=.5+.5*(landLights[i]*vec4(p,1.)).xyz,e=abs(q-.5);
        if(max(e.x,max(e.y,e.z))<.49) return min(seen,textureLod(landShadow,vec3((q.x+float(i))*.5,q.yz),0.));
    }
#endif
    return seen;
}
// The haze of the scene carries the light, so clear air shows none. Its colour
// already holds the usual share of sun, so air in the shade takes some away.
float sunbeams(vec3 ray,float far,float push) {
    if(FOG<=0.||SHAFTS<=0.||SUN_WAY.y<=.02) return 0.;
    float stop=min(far,55.),sum=0.;
    const int steps=NEAR_STEPS;
    for(int i=0;i<steps;i++) {
        // Close steps near the eye, where a beam is wide on the screen.
        float a=(float(i)+push)/float(steps),t=stop*a*(.35+.65*a);
        vec3 p=eye+ray*t;
        if(p.y<FLOOR_Y) break;
        sum+=(sunIn(p)-.7)*(.35+1.3*a)*exp(-FOG*t);
    }
    float toward=max(0.,dot(ray,SUN_WAY));
    sum*=SHAFTS*FOG*stop/float(steps);
    return sum>0.?sum*(.5+1.6*pow(toward,4.)):sum;
}
vec4 hot(vec2 at) {
    vec3 c=min(textureLod(image,at,0.).rgb*EXPOSURE,vec3(12.));
    float peak=max(c.r,max(c.g,c.b)),over=max(0.,peak-1.02)/max(peak,.001);
    // Weighing by brightness keeps one hot pixel from flickering.
    return vec4(c*over,1.)/(1.+peak*over);
}
void nearLight(out vec4 near,out vec4 blaze) {
    vec2 size=vec2(textureSize(sceneDepth,0));
    ivec2 cell=ivec2(gl_FragCoord.xy)&3;
    int k=cell.x+4*cell.y;
    float grain=(float(turns[k])+.5)/16.,push=(float(pushes[k])+.5)/16.;
    vec2 at=(floor(gl_FragCoord.xy)*2.+.5)/size;
    float depth=textureLod(sceneDepth,at,0.).r,z=ahead(at);
    vec3 ray=basis*vec3((at*2.-1.)*lens*vec2(aspect,1.),1.);
    float far=length(ray);
    near=vec4(sunbeams(ray/far,depth>=1.?1000.:z*far,push),depth>=1.?1.:mix(open(at,size,grain,push),1.,mist(eye-vec3(0.,FLOOR_Y,0.)+ray*z)),min(z,60000.),0.);
    vec2 e=1./size;
    vec4 c=hot(at+e*.5)+hot(at+e*vec2(-1.5,.5))+hot(at+e*vec2(.5,-1.5))+hot(at+e*vec2(-1.5,-1.5));
    blaze=vec4(BLOOM>0.?c.rgb/c.w:vec3(0.),1.);
}

//# airy
// Puts what the part near found into the finished picture.
#ifndef AHEAD
#define AHEAD(d) (.1/max(1e-5,1.00001-(d)))
#endif
// Sun in the haze, open share. The average of one 4 x 4 block of the small
// picture, from what lies at the same depth.
vec2 nearAt(vec2 at) {
    vec2 size=vec2(textureSize(nearLight,0)),full=vec2(textureSize(sceneDepth,0));
    float z=AHEAD(textureLod(sceneDepth,at,0.).r);
    ivec2 low=ivec2(floor(at*full*.5-1.5)),most=ivec2(size)-1;
    vec2 sum=vec2(0.),any=vec2(0.);
    float total=0.;
    for(int i=0;i<16;i++) {
        vec4 v=texelFetch(nearLight,clamp(low+ivec2(i&3,i>>2),ivec2(0),most),0);
        float off=(v.z-z)/(.035*z+.02),w=1./(1.+off*off*off*off);
        sum+=w*v.xy; total+=w; any+=v.xy;
    }
    return total>.05?sum/total:any/16.;
}
// A wide tent hides the squares of the small levels.
vec3 glowAt(vec2 at,float level) {
    vec2 e=.75*exp2(level)/vec2(textureSize(blaze,0));
    return .25*(textureLod(blaze,at+e,level).rgb+textureLod(blaze,at-e,level).rgb
               +textureLod(blaze,at+vec2(e.x,-e.y),level).rgb+textureLod(blaze,at-vec2(e.x,-e.y),level).rgb);
}
vec3 aired(vec3 c,vec2 at) {
    vec2 near=nearAt(at);
    // What shines or stands in full sun needs its corners less.
    float bright=smoothstep(.35,1.3,dot(c,vec3(.2126,.7152,.0722))*EXPOSURE);
    c*=mix(near.y,1.,.55*bright);
    // Roll off, so that a bank of beams never burns out the ground.
    float beam=near.x>0.?near.x/(1.+1.5*near.x):0.;
    c=c*(near.x<0.?max(.72,1.+.9*near.x):1.-.3*beam)+SUN*(beam*(1.-.6*bright));
    vec3 halo=.30*glowAt(at,1.)+.28*glowAt(at,2.)+.24*glowAt(at,3.)+.18*glowAt(at,4.5);
    c+=halo*(.55*BLOOM/EXPOSURE);
    return c;
}
