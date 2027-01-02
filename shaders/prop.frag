#version 410 core
uniform sampler2D atlas;
uniform sampler2D albedoMap;
uniform sampler2D detailMap;
uniform sampler2D surfaceMap;
uniform sampler2D emissionMap;
uniform vec4 baseFactor,surfaceFactor;
uniform vec2 materialOverride;
uniform vec3 emission;
uniform vec3 eye,sun;
uniform float seconds,worldEyeX,cover;
uniform int kind,biome,connected,village;
uniform float storm,stormPulse;
uniform int staged;
uniform vec4 look[24];
in vec3 pos,n,local;
in vec2 tex;
flat in int activeProp;
flat in float foot;
flat in int opens;
flat in float hitFlash;
flat in int plank;
flat in vec3 tint;
in vec3 pigment;
uniform int rig;
out vec4 color;
flat in int surfaceTag;
uniform int cinematic;
float airColumn(float distanceM,float y0,float y1);
vec3 daylight(float elevation,float ice,float desert);
void atmoWeights(int connected, int biome, float worldEyeX, out float ice, out float desert);
vec3 horizonColor(float mu, float ice, float desert);
float cloudShadow(vec2 worldXZ, float y, vec3 light, float cover, float time);
float castShadow(vec3 pos);
vec3 stageVeil(vec3 c,float distanceM,float eyeY);
vec3 localLight(vec3 surface,vec3 n);
const float PI=3.14159265;
uniform int landOn;
#define PX_SPOT
#define PX_SHADES
#include look.glsl shade cast surface open land goal
float shadowAt(vec3 p,vec3 n) {
    vec3 q=p+vec3(0.,1.,0.);
    float k=castAt(q,n);
    return landOn!=0?min(k,landShade(q,n)):k;
}

// Derive the glTF tangent frame on each triangle, including mirrored UVs.
vec3 bumped(vec3 normal,vec3 detail) {
    vec3 dx=dFdx(pos),dy=dFdy(pos);
    vec2 u=dFdx(tex),v=dFdy(tex);
    float det=u.x*v.y-u.y*v.x;
    if(abs(det)<1e-13) return normal;
    vec3 tangent=(dx*v.y-dy*u.y)*sign(det);
    tangent-=normal*dot(tangent,normal);
    if(dot(tangent,tangent)<1e-18) return normal;
    tangent=normalize(tangent);
    vec3 bitangent=cross(normal,tangent);
    bitangent*=sign(dot(bitangent,(dy*u.x-dx*v.x)*sign(det)));
    return normalize(mat3(tangent,bitangent,normal)*detail);
}
float shadow(vec3 p,vec3 l) {
    float t=2.,shade=1.;
    for(int j=0;j<21;j++) {
        vec3 at=p+t*l;
        float h=textureLod(atlas,.5+at.xz/4098.,max(0.,log2(t)-5.7)).r;
        shade=min(shade,clamp(13.*(at.y+1.8-h)/t,0.,1.));
        t=t*1.32+1.8;
    }
    return shade;
}
void main() {
    vec4 base=texture(albedoMap,tex)*baseFactor*vec4(tint*pigment,1.);
    vec3 maps=texture(surfaceMap,tex).rgb;
    maps.gb*=surfaceFactor.xy;
    if(materialOverride.x>=0.) maps.g=materialOverride.x;
    if(materialOverride.y>=0.) maps.b=materialOverride.y;
    vec3 bump=texture(detailMap,tex).xyz*2.-1.;
    bump.xy*=surfaceFactor.z;
    // The inside of a double-sided character is lit from its own side.
    // So is that of a leaf card or an open shell in the cinematic look.
    bool inside=!gl_FrontFacing && (rig>=0 || CINEMA && biome==3 && dot(n,eye-pos)<0.);
    vec3 N=bumped(normalize(inside?-n:n),bump);
    float cavity=mix(1.,maps.r,surfaceFactor.w);
    vec3 glow=texture(emissionMap,tex).rgb*emission;
    if(kind!=0) {
        if(pos.y<0.) discard;
        N=normalize(n);
        cavity=1.; glow=vec3(0.);
        vec3 a=abs(local);
        vec2 uv=a.x>max(a.y,a.z)?local.zy:a.y>a.z?local.xz:local.xy;
        float l=max(abs(uv.x),abs(uv.y));
        vec3 paint[6]=vec3[](vec3(.51,.18,.052),vec3(.88,.82,.66),vec3(.97,.22,.028),
                              vec3(.046,.052,.067),vec3(.10,.8,1.0),vec3(.022,.11,.17));
        vec3 dye=paint[kind-1];
        if(kind==6) {
            // A luminous gauge under the aluminium battery frame.
            vec2 grid=abs(uv);
            float crossMark=min(max(grid.x-.065,grid.y-.212),max(grid.y-.058,grid.x-.242));
            float mark=1.-smoothstep(-.012,.012,crossMark);
            float border=smoothstep(.34,.42,l);
            float edge=1.-smoothstep(.435,.46,l);
            glow=vec3(.02,1.35,1.9)*(.16+.92*border)*edge+mark*vec3(2.,3.2,3.6);
            dye=mix(dye,vec3(.056,.079,.098),1.-edge);
        } else if(kind==1 && plank>=0) {
            // Saw-cut sides, exposed pale grain and pieces of the binding strap.
            float seed=float(plank)*1.83;
            float rings=uv.y*36.+1.2*sin(uv.x*4.+seed)+seed;
            float grain=.9+.09*sin(rings)+.065*sin(4.*rings+.75*cos(uv.x*9.));
            dye=mix(vec3(.37,.105,.027),vec3(.81,.44,.17),.55+.4*sin(seed))*grain;
            if(a.x<.499) dye=vec3(.89,.57,.28)*grain;
            else if(plank%3==0 && abs(uv.x-.24)<.079) dye=vec3(.08,.093,.12);
        } else if(kind==1) {
            float board=sin(uv.y*42.+sin(uv.x*4.)*.3);
            dye*=.91+.08*board+.045*cos(uv.y*241.+sin(uv.x*8.)*.76);
            if(l>.418 || abs(abs(uv.x)-abs(uv.y))<.048) dye=vec3(.24,.082,.022);
            if(abs(abs(uv.x)-.30)<.043) dye=vec3(.074,.091,.12);
            if(l<.11) dye=vec3(.99,.74,.28);
        }
        base=vec4(dye*(1.-.22*smoothstep(.46,.5,l)),1.);
        maps=vec3(1.,kind==1?.82:.41,kind==4?.80:.11);
    }
    if(base.a<.4) discard;
    if(opens!=0 && staged!=0 && (veiled(opens,gl_FragCoord.xy) || opened(pos-vec3(0.,1.,0.),gl_FragCoord.xy,!gl_FrontFacing))) discard;
    vec3 V=normalize(eye-pos),L=normalize(sun),H=normalize(V+L);
    // Forge atlas tile 9 is the glowing pane, scoped to the authored
    // village. UVs are padded inside each of the four rows and columns.
    if(village!=0 && kind==0 && all(equal(textureSize(albedoMap,0),ivec2(256))) &&
       all(equal(textureSize(surfaceMap,0),ivec2(32))) &&
       all(equal(ivec2(floor(tex*4.)),ivec2(1,2))))
        glow+=vec3(3.8,1.45,.26);
    float r=clamp(maps.g,.105,1.),m=maps.b;
    if(storm>0.) {
        float rain=storm*smoothstep(-.43,.88,N.y);
        r=max(.105,r*(1.-.45*rain));
        base.rgb*=1.-.24*rain;
    }
    float nv=max(.001,dot(N,V)),nl=max(0.,dot(N,L)),nh=max(.0,dot(N,H));
    float a2=r*r*r*r, d=nh*nh*(a2-1.)+1.;
    float D=a2/(PI*d*d);
    float k=(1.+r)*(1.+r)/8.;
    float vis=.25/(mix(nv,1.,k)*mix(nl,1.,k));
    vec3 f0=mix(vec3(.04),base.rgb,m);
    vec3 F=f0+(1.-f0)*pow(1.-clamp(dot(H,V),0.,1.),5.);
    vec3 direct=((1.-F)*(1.-m)*base.rgb/PI+D*vis*F)*nl;
    if(biome==3 && staged!=0) {
        // A game's own light, the same as in the browser.
        // What glows outshines white, so that it can bloom.
        if(CINEMA) glow*=1.8;
        // A cut-out picture nearby means a leaf. Its middle levels say so.
        if(CINEMA && kind==0) thin=.8*smoothstep(.02,.3,1.-textureLod(albedoMap,tex,log2(float(textureSize(albedoMap,0).x))-5.).a);
        vec3 up=vec3(0.,1.,0.),c=surfaceLight(pos-up,N,V,base.rgb,maps.g,m,cavity,foot-1.);
        c=(opens&3)==2?waitingGoal(c,glow):c+glow;
        // A hit stays visible on dark paint and in shadow. Match the web player.
        if(hitFlash>0.) c=mix(c,mix(vec3(1.),vec3(1.,.24,.2),.45)*1.25,clamp(hitFlash,0.,1.)*.82);
        if(activeProp!=0) c+=vec3(.03,.54,.46)*(.08+pow(1.-nv,3.)*.67);
        color=vec4(hazed(c,pos-up),float(surfaceTag));
        return;
    }
    if(biome==3) {
        // Studio key uses the actual shadow camera. Softboxes keep both
        // sides legible without sampling any island atlas or outdoor light.
        vec3 R=reflect(-V,N);
        float side=dot(N,normalize(vec3(-.75,.4,.65)));
        float gap=max(0.,pos.y-1.);
        float ao=mix(.44,1.,smoothstep(0.,.58,gap));
        vec3 fill=mix(vec3(.16,.16,.17),vec3(.59,.63,.69),.5+.5*N.y);
        fill+=vec3(.32,.33,.35)*max(0.,side);
        vec3 box=vec3(.20,.235,.27)+vec3(1.42)*smoothstep(.25,.88,R.y);
        box+=vec3(.84)*smoothstep(.73,.94,abs(R.x));
        vec3 spec=box*(f0+(max(vec3(1.-r),f0)-f0)*pow(1.-nv,5.))*(1.-r*.68);
        vec3 c=glow+cavity*ao*(base.rgb*(1.-m)*fill+spec);
        if(nl>0.) c+=direct*vec3(4.8,4.63,4.42)*castShadow(pos);
        if(activeProp!=0) c+=vec3(.03,.54,.46)*(.08+pow(1.-nv,3.)*.67);
        color=vec4(stageVeil(c,length(eye-pos),eye.y),float(surfaceTag));
        return;
    }
    float sunVis=0.;
    if(nl>0.) {
        vec2 worldXZ=pos.xz+vec2(connected!=0?float(biome-1)*4096.:0.,0.);
        sunVis=shadow(pos,L)*castShadow(pos)*cloudShadow(worldXZ,pos.y,L,cover,seconds);
    }
    float ice,desert;
    atmoWeights(connected,biome,worldEyeX,ice,desert);
    vec3 sunCol=mix(vec3(11.6,7.52,4.3),vec3(6.6,5.2,5.9),ice);
    if(cinematic!=0) sunCol=PI*daylight(L.y,ice,desert);
    if(storm>0.) sunVis*=1.-.86*storm;
    vec3 c=direct*sunCol*sunVis;
    vec3 R=reflect(-V,N);
    vec3 air=mix(vec3(.085,.19,.15),vec3(.34,.51,.8),smoothstep(-.14,.3,R.y));
    air+=vec3(1.25,.55,.19)*pow(max(0.,dot(R,L)),mix(64.,3.,r));
    vec3 fill=mix(vec3(.3,.25,.22),vec3(.6,.72,.89),.5+.5*N.y);
    float floorGap=max(0.,pos.y-textureLod(atlas,.5+pos.xz/4098.,0.).r);
    float ambientVisibility=mix(.53,1.,smoothstep(0.,1.55,floorGap));
    vec3 bounce=vec3(.17,.114,.052)*(1.-smoothstep(0.,3.,floorGap));
    if(cinematic!=0) {
        // Directional sky and ground reflection, broadened by roughness.
        float edge=smoothstep(-.035-.38*r,.035+.38*r,R.y);
        vec3 horizon=horizonColor(max(0.,dot(R,L)),ice,desert);
        vec3 sky=mix(horizon,vec3(.07,.24,.42),smoothstep(.025,.85,R.y));
        air=mix(vec3(.062,.10,.082),sky,edge);
        air+=sunCol*sunVis*pow(max(0.,dot(R,L)),mix(105.,5.,r))*.16;
        fill=mix(vec3(.19,.14,.10),vec3(.39,.60,.79),.5+.5*N.y);
        ambientVisibility=mix(.28,1.,smoothstep(0.,2.6,floorGap));
        bounce*=.56;
    }
    if(storm>0.) {
        vec3 dim=mix(vec3(1.),vec3(.48,.62,.79)+stormPulse*vec3(.17,.23,.31),storm);
        fill*=dim;
        air*=dim;
        bounce*=1.-.64*storm;
    }
    vec3 env=air*(f0+(max(vec3(1.-r),f0)-f0)*pow(1.-nv,5.))*(1.-r*.68);
    c+=glow+cavity*ambientVisibility*(base.rgb*(1.-m)*(fill+bounce)+env);
    c+=base.rgb*localLight(pos,N);
    if(kind==5) {
        // Emissive cyan lenses stay legible even against the sunset.
        float face=clamp(dot(N,V),0.,1.);
        c+=vec3(.025,1.9,3.4)*(.45+.55*face*face);
    }
    if(activeProp!=0) c+=vec3(.04,.63,.51)*(.12+pow(1.-nv,3.)*.8)*(.83+.17*sin(seconds*3.));
    float mu=max(0.,dot(-V,L));
    vec3 haze=horizonColor(mu,ice,desert);
    float fog=1.-exp(-length(eye-pos)*.00019);
    if(cinematic!=0) fog=airColumn(length(eye-pos),eye.y,pos.y);
    if(storm>0.) fog=1.-(1.-fog)*exp(-storm*length(eye-pos)*.00062);
    color=vec4(mix(c,haze,fog),float(surfaceTag));
}
