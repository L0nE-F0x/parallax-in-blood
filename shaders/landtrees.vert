#version 410 core
layout(location=0) in ivec4 tile;
uniform sampler2D atlas;
uniform mat3 basis;
uniform vec4 footprints[128];
uniform int propCount,biome,connected;
uniform vec3 eye,sun;
uniform float aspect,time,cover,worldEyeX;
out vec2 coord;
flat out vec4 tint;
flat out vec3 fog;
flat out float key;
flat out float crownLight;
flat out float fade;
uniform int cinematic;
uniform float storm,stormPulse;
uniform int village;
uniform vec4 street;

// Capsule in local island metres. Keep the street and its rounded ends
// clear of trees in all mesh, billboard, shadow and ground contact passes.
float streetDistance(vec2 p) {
    vec2 axis=street.zw-street.xy;
    float d=dot(axis,axis);
    if(d<=0.) return 1e6;
    vec2 q=p-street.xy;
    return length(q-axis*clamp(dot(axis,q)/d,0.,1.));
}

float hash(vec2 p) {
    vec3 t=fract(p.xyx*vec3(.1031,.11369,.13787));
    t+=dot(t,t.yzx+19.19);
    return fract((t.x+t.y)*t.z);
}
float noise(vec2 p) {
    vec2 i=floor(p), f=fract(p);
    f=f*f*(3.-2.*f);
    return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
               mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
}
float cloudShadow(vec2 worldXZ, float y, vec3 light, float cv, float tm) {
    float strength=smoothstep(.05,.38,cv);
    if(strength<=.001) return 1.;
    float deck=max(200.,2600.-y);
    vec2 p=(worldXZ+light.xz*(deck/max(light.y,.16)))*.00048+vec2(.008,.002)*tm;
    const mat2 rot=mat2(1.63,1.21,-1.21,1.63);
    float n=0.;
    float w=.54;
    for(int i=0;i<3;i++) {
        n+=w*noise(p);
        w*=.49;
        p=rot*p+vec2(35.13,19.78);
    }
    float density=smoothstep(.46,.76,n+.34*(cv-.8));
    return 1.-.42*strength*density;
}
float terrain(vec2 p,float lod) { return textureLod(atlas,.5+p/4098.,lod).r; }

vec3 horizonColor(float mu, float ice, float desert) {
    float m = max(0., mu);
    vec3 c = mix(vec3(.28, .41, .61), vec3(1.26, .47, .20), pow(m, 2.2))
           + vec3(1., .40, .10) * pow(m, 30.);
    vec3 warm = mix(vec3(.65, .45, .34), vec3(1.56, .60, .23), pow(m, 3.))
              + vec3(1., .46, .14) * pow(m, 28.) * .75;
    vec3 cold = mix(vec3(.086, .192, .312), vec3(.72, .43, .47), pow(m, 5.5))
              + vec3(.68, .42, .44) * pow(m, 24.) * .32;
    c = mix(c, warm, desert);
    return mix(c, cold, ice);
}

// Pass zero is the original distant canopy. Pass one complements the
// mesh transition. Passes two and three share exactly the same geometry.
uniform int treePass;
uniform mat3 treeBasis;
uniform vec3 treeOrigin;
flat out float meshWeight;
out vec3 treePoint, treeNormal;
out float edge;
noperspective out vec2 branchUV;
flat out int bark;

vec2 compass(float a) { return vec2(cos(a),sin(a)); }

// An indexed tree has eight sides and six layers. Rime uses drooping
// branch whorls. Aster adds three crown lobes and five supporting limbs.
vec3 treeVertex(vec2 root,float size) {
    int ring=gl_VertexID/8, side=gl_VertexID%8;
    bool fork=ring>=38;
    bark=ring<2 || fork?1:0;
    int band=max(0,(ring-2)/4);
    int row=(ring-2)%4;
    if(fork) band=ring-37;
    float seed=hash(vec2(float(band),key*398.));
    float angle=.78539816*float(side)+key*6.28+.70*seed;
    if(fork) angle=1.5707963*float(side%4)+key*6.28;
    vec2 dir=compass(angle);
    float ragged=hash(vec2(float(side),seed*52.));
    vec2 tilt=compass(key*173.)*(.022+key*.056);
    float z,r,ny;
    edge=0.;
    vec2 center=vec2(0.);
    if(biome!=1 && band!=0)
        center=compass(float(band)*2.39996+key*47.)*(.15+.075*seed);
    if(fork) {
        if(side<4) center=vec2(0.);
        z=side<4?.24+.14*seed:.53+.163*seed;
        r=side<4?.014:.007;
        ny=.03;
    } else if(bark!=0) {
        z=ring==0?0.:.84;
        r=ring==0?.028:.009;
        ny=.03;
    } else if(biome==1) {
        float u=float(band)/5.;
        float extent=(.321-.217*u)*(.815+.41*ragged);
        z=.244+u*.56+.012*seed;
        if(row==0) { r=0.; z+=.024; ny=-1.; }
        else if(row==1) { r=extent; z+=.055*(ragged-.5); ny=.04; edge=1.; }
        else if(row==2) { r=extent*.62; z+=.047+.041*seed+.019*ragged; ny=.65-.29*u; edge=.67; }
        else { r=0.; z+=.179+.014*u; ny=.51; edge=.23; }
    } else {
        bool top=band>5;
        if(top) center=compass(float(band)*2.0944+key*33.)*.14;
        float extent=(band==0?.222:(top?.164:.223))*(.83+.34*ragged);
        z=band==0?.731:(top?.714+.067*seed:.53+.163*seed);
        if(row==0) { z-=.196; r=0.; ny=-2.6; edge=.48; }
        else if(row==1) { z-=.063+.064*ragged; r=extent*.93; ny=-.51; edge=1.; }
        else if(row==2) { z+=.049+.095*ragged; r=extent; ny=.45; edge=1.; }
        else { z+=band==0?.227:(top?.187:.201); r=0.; ny=2.; edge=.67; }
    }
    if(bark!=0) r*=fade;
    treeNormal=r==0.?vec3(0.,ny,0.):vec3(dir.x,ny,dir.y);
    treePoint=vec3(center.x+r*dir.x,z,center.y+r*dir.y);
    vec3 offset=treePoint*vec3(1.,1.28,1.)*size;
    offset.xz+=tilt*size*z*z;
    offset.x+=.19*sin(root.y+time)*z*z;
    return offset;
}

void main() {
    const vec2 corner[6]=vec2[](vec2(-1,-1),vec2(-1,1),vec2(1,-1),
                                 vec2(1,-1),vec2(-1,1),vec2(1,1));
    int i=gl_VertexID/6;
    vec2 cell=vec2(i%24,i/24);
    vec2 p=vec2(tile.xy)*2.-2048.+(cell+.5)*128./24.;
    gl_Position=vec4(-2.,-2.,0.,1.);
    if(treePass>=2) {
        // Same arithmetic as the tiled seed, even across a tile boundary.
        vec2 c=floor((eye.xz+2048.)*(24./128.))+vec2(gl_InstanceID%40,gl_InstanceID/40)-20.;
        if(any(lessThan(c,vec2(0))) || any(greaterThanEqual(c,vec2(768)))) return;
        vec2 patchID=floor(c/24.);
        p=patchID*128.-2048.+(c-patchID*24.+.5)*128./24.;
        if(distance(p,eye.xz)>101.) return;
    }
    key=hash(p);
    p+=(vec2(key,hash(p+29.))-.5)*6.4;
    if(village!=0 && streetDistance(p)<5.5) return;
    float h=terrain(p,0.);
    float d=length(eye-vec3(p.x,h,p.y));
    meshWeight=1.-smoothstep(54.,72.,d-key*17.);
    if((treePass==1 && meshWeight>=1.) || (treePass==2 && meshWeight<=0.) ||
       (treePass==3 && d>96.)) return;
    if(h<3.+key*7. || h>180.+key*211. || d>1480.)return;
    if(biome==1 && (key>.53 || h>192. || distance(p,vec2(-201.,1234.))<36.))return;
    float size=(4.7+6.2*hash(p+17.))*(1.-smoothstep(1020.,1480.,d));
    // Stable per-tree camera clearance. Keep trees longer on foot than
    // when flying directly through the upper canopy.
    fade=1.;
    if(cinematic!=0) {
        float high=smoothstep(1.7,4.7,eye.y-h);
        float over=max(0.,eye.y-h+1.-size*1.28);
        float nearest=length(vec3(eye.xz-p,over));
        fade=smoothstep(mix(1.1,5.5,high),mix(2.6,10.,high),nearest);
        if(fade<=0.) return;
    }
    // Early clip-space frustum rejection before slope fetches & 9-tap shadow march.
    vec3 centerClip=(vec3(p.x,h+size*.55,p.y)-eye)*basis;
    float cz=max(0.,centerClip.z);
    if(treePass!=3 && (centerClip.z+size<=0. || abs(centerClip.x)>cz*aspect*.59+size*1.35 ||
       abs(centerClip.y)>cz*.59+size*1.55)) return;
    for(int j=0;j<propCount;j++) if(distance(footprints[j].xz,p)<footprints[j].w+4.)return;
    float sx=terrain(p+vec2(1,0),0.)-terrain(p-vec2(1,0),0.);
    float sz=terrain(p+vec2(0,1),0.)-terrain(p-vec2(0,1),0.);
    if(dot(vec2(sx,sz),vec2(sx,sz))>7.)return;
    coord=corner[gl_VertexID%6];
    vec3 pos=vec3(p.x,h-1.,p.y)+basis[0]*(coord.x*size*.55);
    pos.y+=(coord.y+1.)*size*.64;
    pos.x+=.19*sin(p.y+time)*max(0.,coord.y);
    if(treePass>=2) {
        if(treePass==3) fade*=1.-smoothstep(81.,96.,d);
        pos=vec3(p.x,h-1.,p.y)+treeVertex(p,size);
        if(treePass==3) {
            gl_Position=vec4(2.*((pos-treeOrigin)*treeBasis),1.);
            return;
        }
    }
    vec3 light=normalize(sun);
    float shade=1.;
    for(int j=0;j<9;j++){
        float t=14.*exp2(float(j)*.89);
        float shadow=terrain(p+light.xz*t,max(0.,log2(t)-4.7));
        if(shadow>h+size*.83+t*light.y) { shade=0.; break; }
    }
    if(shade>0.) {
        vec2 worldXZ=p+vec2(connected!=0?float(biome-1)*4096.:0.,0.);
        shade*=cloudShadow(worldXZ,h,light,cover,time);
    }
    crownLight=shade;
    vec3 ray=normalize(vec3(p.x,h,p.y)-eye);
    float mu=max(dot(ray,light),0.);
    float rim=pow(mu,4.)*shade;
    float ice=connected!=0?(1.-smoothstep(1398.,2698.,abs(worldEyeX))):float(biome==1);
    float desert=connected!=0?smoothstep(900.,2700.,worldEyeX):float(biome==2);
    fog=horizonColor(mu,ice,desert);
    float air=1.-exp(-d*(.000068+.000112*exp(-h*.0024)));
    vec3 leaf=mix(vec3(.004,.027,.012),vec3(.044,.119,.024),key);
    tint=vec4(leaf+vec3(.083,.082,.008)*shade+vec3(.045,.052,.006)*rim,air);
    if(biome==1) {
        tint=vec4(vec3(.015,.044,.052)+vec3(.045,.056,.074)*shade+vec3(.025,.038,.052)*rim,air);
    }
    if(storm>0.) {
        vec3 cold=mix(vec3(.102,.204,.264),vec3(.059,.114,.186),ice);
        vec3 warm=mix(vec3(.72,.395,.224),vec3(.42,.233,.19),ice);
        vec3 front=mix(cold,warm,pow(mu,6.));
        fog=mix(fog,front+stormPulse*vec3(.027,.061,.091),storm);
        tint.a=1.-(1.-tint.a)*exp(-storm*d*.00062);
    }
    vec3 clip=(pos-eye)*basis;
    // Both LODs project onto the same plane through the crown. Anchoring
    // the dissolve in metres avoids a pattern glued to the viewport.
    if(treePass!=0 && meshWeight>0. && meshWeight<1.)
        branchUV=clip.xy*(centerClip.z/max(.01,clip.z))-centerClip.xy;
    gl_Position=vec4(clip.x/(aspect*.59),clip.y/.59,clip.z*1.00002-.20,clip.z);
}
