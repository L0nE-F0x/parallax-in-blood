#version 410 core
uniform sampler2D atlas;
uniform sampler2DArray horizons;
uniform float fidelity,worldEyeX,time,cover;
uniform bool localPort;
uniform vec3 eye,sun;
uniform int biome,connected;
in vec3 position;
out vec4 color;
uniform int cinematic,propCount;
uniform int treePass;
uniform sampler2DShadow treeShadow;
uniform mat3 treeBasis;
uniform vec3 treeOrigin;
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


float canopyVisibility(vec3 p,float d) {
    vec3 q=(p-treeOrigin)*treeBasis+.5;
    q.z-=.00045;
    vec3 dx=vec3(vec2(.64)/vec2(textureSize(treeShadow,0)),0.);
    vec3 dy=vec3(-dx.x,dx.y,0.);
    float v=texture(treeShadow,q+dx)+texture(treeShadow,q-dx)+
            texture(treeShadow,q+dy)+texture(treeShadow,q-dy);
    return mix(v*.25,1.,smoothstep(57.,89.,d));
}
uniform vec4 footprints[128];
float airColumn(float distanceM,float y0,float y1);
vec3 daylight(float elevation,float ice,float desert);
void atmoWeights(int connected, int biome, float worldEyeX, out float ice, out float desert);
vec3 horizonColor(float mu, float ice, float desert);
float cloudShadow(vec2 worldXZ, float y, vec3 light, float cover, float time);
float castShadow(vec3 pos);
vec3 localLight(vec3 surface,vec3 n);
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
float terrain(vec2 p,float lod) {
    if(fidelity>=1.) return textureLod(atlas,.5+p/4098.,lod).r;
    float h=textureLod(horizons,vec3(.5+p/4112.,biome),max(0.,lod-3.)).r;
    return fidelity<=0.?h:mix(h,textureLod(atlas,.5+p/4098.,lod).r,fidelity);
}
// World-space contact occlusion. Match the 24x24 seeded canopy lattice
// in landtrees.vert, including slope, shore and building exclusions. The two
// closest centres per axis cover max jitter (3.2 m) + radius (2.1 m).
float roots(vec2 p) {
    vec2 start=floor((p+2048.)*(24./128.)-.5);
    float shade=0.;
    for(int i=0;i<4;i++) {
        vec2 c=start+vec2(i%2,i/2);
        if(any(lessThan(c,vec2(0))) || any(greaterThanEqual(c,vec2(768)))) continue;
        vec2 tile=floor(c/24.);
        vec2 tree=tile*128.-2048.+(c-tile*24.+.5)*128./24.;
        float key=hash(tree);
        if(biome==1 && key>.53) continue;
        tree+=(vec2(key,hash(tree+29.))-.5)*6.4;
        vec2 delta=p-tree;
        float r2=dot(delta,delta);
        if(r2>4.41) continue;
        if(village!=0 && streetDistance(tree)<5.5) continue;
        float h=textureLod(atlas,.5+tree/4098.,0.).r;
        if(h<3.+key*7. || h>180.+key*211.) continue;
        if(biome==1 && (h>192. || distance(tree,vec2(-201.,1234.))<36.)) continue;
        float seed=hash(tree+17.);
        float radius=1.39+.70*seed;
        if(r2>radius*radius) continue;
        bool clear=false;
        if(localPort) for(int j=0;j<propCount;j++) {
            if(distance(footprints[j].xz,tree)<footprints[j].w+4.) { clear=true; break; }
        }
        if(clear) continue;
        vec2 t=.5+tree/4098.;
        vec2 e=vec2(1./4098.,0.);
        float sx=textureLod(atlas,t+e,0.).r-textureLod(atlas,t-e,0.).r;
        float sz=textureLod(atlas,t+e.yx,0.).r-textureLod(atlas,t-e.yx,0.).r;
        if(sx*sx+sz*sz>7.) continue;
        float high=smoothstep(1.7,4.7,eye.y-h);
        float over=max(0.,eye.y-h+1.-(4.7+6.2*seed)*1.28);
        float nearest=length(vec3(eye.xz-tree,over));
        float fade=smoothstep(mix(1.1,5.5,high),mix(2.6,10.,high),nearest);
        float r=sqrt(r2)/radius;
        shade=max(shade,fade*(1.-smoothstep(.1,1.,r))*(1.-.25*smoothstep(.02,.46,r)));
    }
    return shade;
}

float visibility(vec3 p,vec3 light) {
    float shade=1.;
    float t=3.;
    for(int j=0;j<24;j++) {
        vec3 samplePoint=p+t*light;
        float h=terrain(samplePoint.xz,max(0.,log2(t)-5.7));
        shade=min(shade,clamp(13.*(samplePoint.y+1.8-h)/t,0.,1.));
        if(shade<.015) break;
        t=t*1.29+1.8;
    }
    return shade;
}
// Gradient of smooth value noise, evaluated in metres on the surface.
// Distance filtering removes features smaller than the projected footprint.
vec2 relief(vec2 uv) {
    vec2 i=floor(uv),f=fract(uv),t=f*f*(3.-2.*f);
    float a=hash(i),b=hash(i+vec2(1,0)),c=hash(i+vec2(0,1)),d=hash(i+1.);
    return (vec2(b-a,c-a)+(d-c-b+a)*t.yx)*6.*f*(1.-f);
}

void main(){
    if(position.y<0.) discard;
    vec3 ray=position-eye;
    float d=length(ray);
    ray/=d;
    vec3 light=normalize(sun);
    vec2 p=position.xz;
    float h=position.y;
    float span=clamp(.0016*d,.88,4.0);
    float e=terrain(p+vec2(span,0),0.),w=terrain(p-vec2(span,0),0.);
    float n=terrain(p+vec2(0,span),0.),s=terrain(p-vec2(0,span),0.);
    vec3 normal=normalize(vec3(w-e,2.*span,s-n));
    float ridge=clamp((h-.25*(n+s+e+w))/span,-.5,.5);
    float a=noise(p*.047);
    float b=noise(p*.205+5.*a);
    float close=1.-smoothstep(55.,680.,d);
    float leaves=mix(.5,noise(p*1.19),.35+close*.65);
    float grit=mix(.5,noise(p*10.),1.-smoothstep(20.,180.,d));
    float bed=noise(p*.057+vec2(h*.19,h*.125)+1.55*b);
    float mineral=noise(p*.9+vec2(h*.63,h*.6)+bed*1.3);
    bed=mix(bed,mineral,.36+.3*close);

    // Triplanar vertical rock strata & cliff fracture detail, gated by slope & distance.
    float cliff=1.-smoothstep(.35,.78,normal.y);
    float cliffClose=cliff*(1.-smoothstep(45.,580.,d));
    float strata=.5;
    float fineStrata=.5;
    float cracks=.5;
    if(cliff>.02 || biome==2) {
        vec2 an=abs(normal.xz);
        float wx=an.x/max(1e-3,an.x+an.y);
        vec2 uvZ=vec2(p.x*.075,h*.175);
        vec2 uvX=vec2(p.y*.075,h*.175);
        strata=mix(noise(uvZ+vec2(0.,1.5*a)),noise(uvX+vec2(0.,1.5*a)),wx);
        if(d<620.) {
            float m=1.-smoothstep(180.,620.,d);
            fineStrata=mix(.5,mix(noise(uvZ*vec2(1.4,3.7)+2.1*strata),noise(uvX*vec2(1.4,3.7)+2.1*strata),wx),m);
            cracks=mix(.5,mix(noise(vec2(p.x*.33+.65*strata,h*.085)),noise(vec2(p.y*.33+.65*strata,h*.085)),wx),close);
        }
    }
    float cliffLedge=(fineStrata-.5)*.72+(cracks-.5)*.45;

    float vegetation=smoothstep(.34,.73,normal.y+.17*(a+b-1.)-.08*bed);
    vegetation*=1.-smoothstep(259.,537.,h-91.*a);
    vec3 stone=mix(vec3(.042,.038,.046),vec3(.265,.232,.194),clamp(.44*bed+.32*b+.24*fineStrata,0.,1.));
    stone*=.86+.28*strata*cliff;
    vec3 green=mix(vec3(.008,.035,.022),vec3(.105,.264,.063),.5*a+.34*b+.16*leaves);
    green=mix(green,vec3(.184,.281,.052),smoothstep(.7,.98,a)*.5);
    vec3 base=mix(stone,green,vegetation);
    float beach=1.-smoothstep(1.5,6.+3.*a,h);
    base=mix(base,vec3(.58,.405,.214)*(.86+.2*b),beach*smoothstep(.66,.9,normal.y));
    float snow=0.;
    if(biome==1) {
        // Physically motivated alpine snow: holds in gullies (-ridge) & cliff ledges,
        // scours cleanly off steep basalt faces and sharp windward ridges.
        float snowMask=normal.y+.18*(a+bed-1.)-.24*ridge+.13*(strata-.5)*cliff+.00020*h;
        snow=smoothstep(.53,.66,snowMask);
        vec3 basalt=mix(vec3(.034,.046,.070),vec3(.165,.202,.252),clamp(.40*bed+.36*fineStrata+.24*cracks,0.,1.));
        basalt*=.84+.34*strata;
        vec3 firn=mix(vec3(.24,.47,.63),vec3(.58,.78,.91),leaves);
        vec3 snowCol=mix(firn,vec3(.86,.92,.99),smoothstep(.15,.85,snow+.28*bed)*smoothstep(.35,1.8,h+.4*bed));
        base=mix(basalt,snowCol,snow);
        vegetation=0.;
    } else if(biome==2) {
        float layerCoord=h+3.4*a+1.8*sin(p.x*.033+p.y*.04)+.56*mineral+.45*(strata-.5);
        float strataTint=.55+.24*sin(.55*layerCoord)+.17*cos(2.6*layerCoord);
        vec3 iron=mix(vec3(.157,.021,.012),vec3(.64,.176,.045),strataTint);
        iron=mix(iron,vec3(.93,.43,.14),smoothstep(.79,.98,cos(.217*layerCoord+1.2))*.6);
        iron*=.85+.30*fineStrata;
        float dust=smoothstep(.72,.94,normal.y+.14*(b-.5)-.10*ridge);
        base=mix(iron,vec3(.87,.46,.16)*(.73+.38*a),dust);
        beach=max(beach,dust);
        vegetation=0.;
    }
    float fine=noise(p*71.+vec2(h*13.));
    base*=mix(.56+.42*leaves+.26*grit+.22*(mineral-.5),.88+.14*leaves+.10*grit,snow*.72);
    base*=1.+.34*(fine-.5)*(1.-smoothstep(5.,32.,d));

    // Distance-stable micro-normal perturbation with vertical cliff rock relief.
    vec3 jitter=vec3(leaves-.5,bed-.5,b-.5);
    vec3 roughness=jitter*(.24+.34*vegetation)+vec3(.36,0.,.24)*(grit-.5);
    float microScale=mix(biome==1?.26:biome==2?.54:.90,.16,snow);
    vec3 cliffPerturb=vec3((cracks-.5)*normal.z,cliffLedge*.85,(cracks-.5)*normal.x)*cliffClose*.42;
    normal=normalize(normal+roughness*microScale+cliffPerturb);

    // Fine ripples on exposed sand, wind-sculpted sastrugi on snow, and damp waterline.
    float sand=beach*smoothstep(.58,.9,normal.y)*(1.-snow);
    float wet=sand*(1.-smoothstep(.18,1.42,h+.23*b+.19*grit));
    float ripples=sin(p.x*12.+p.y*3.+5.2*noise(p*.53));
    float micro=(1.-smoothstep(9.,56.,d))*sand;
    normal=normalize(normal+vec3(.055,.0,.024)*micro*ripples);
    if(snow>.35 && d<180.) {
        float driftFade=(1.-smoothstep(18.,180.,d))*snow*smoothstep(.65,.95,normal.y);
        float sastrugi=sin(p.x*.52+p.y*.28+3.8*a+1.4*b);
        normal=normalize(normal+vec3(.042,0.,.024)*driftFade*sastrugi);
        base*=1.+.032*driftFade*sastrugi;
    }
    normal=normalize(mix(normal,vec3(0,1,0),wet*.26));
    base*=mix(1.,.55,wet)*(1.+.065*micro*ripples);

    if(cinematic!=0) {
        // Fissures on stone, grains in the sand and wind-combed firn.
        vec3 uvw=position+vec3(.17,.12,.32)*b;
        vec2 g=relief(uvw.xz*1.7)+.55*relief(uvw.xz*7.)*(1.-smoothstep(32.,105.,d));
        vec3 detail=vec3(g.x,0.,g.y);
        float scale=1.-smoothstep(180.,530.,d);
        if(cliff>.01) {
            vec2 gz=relief(uvw.xy*vec2(.71,1.39));
            vec2 gx=relief(uvw.zy*vec2(.71,1.39));
            vec3 stoneDetail=mix(vec3(gz,0.),vec3(0.,gx.yx),abs(normal.x));
            stoneDetail.y+=cliffLedge;
            detail=mix(detail,stoneDetail,cliff);
            float veins=smoothstep(.33,.47,abs(cracks-.5));
            base*=1.-cliff*scale*(.17*veins+.15*(1.-fineStrata));
        }
        float grain=mix(.29,.11,sand)*mix(1.,.24,snow);
        normal=normalize(normal+grain*scale*(detail-normal*dot(normal,detail)));
        base*=mix(vec3(1.),vec3(.58,.72,.89),vegetation*(1.-sand));
        base*=mix(vec3(1.),vec3(.78,.86,.91),sand);
        base*=1.-.25*(1.-smoothstep(.06,1.15,h+.35*(b-.5)))*(1.-snow);
        base*=1.+scale*(.30*(mineral-.5)+.22*(grit-.5))*(1.-.67*snow);
    }

    // Compacted gravel with staggered wheel ruts. Perturb only the
    // material here, keeping collision and authored foundations intact.
    if(village!=0) {
        float lane=streetDistance(p);
        if(lane<3.7) {
            float gritBand=noise(p*2.1);
            float uneven=.34*(gritBand-.5)+.76*(noise(p*.57)-.5);
            float edge=1.-smoothstep(1.46,2.72,lane+uneven);
            float rut=1.-smoothstep(.09,.36,abs((lane+.31*uneven)-.87));
            float scuff=edge*(.89+.11*rut);
            vec3 gravel=mix(vec3(.084,.065,.051),vec3(.29,.24,.18),gritBand);
            gravel*=.68+.62*grit+.45*(bed-.5);
            gravel*=1.-.35*rut;
            base=mix(base,gravel,scuff);
            vegetation*=1.-scuff;
            snow*=1.-scuff;
            wet=max(wet,storm*scuff*(.48+.52*rut));
        }
    }
    // Shadow raymarch early-out on deep back-facing slopes.
    float ndl=dot(light,normal);
    float direct=max(0.,ndl);
    float sunlit=0.;
    if(ndl>-.14) {
        sunlit=visibility(position,light)*(localPort?castShadow(position):1.);
        if(sunlit>.015) {
            vec2 worldXZ=p+vec2(connected!=0?float(biome-1)*4096.:0.,0.);
            sunlit*=cloudShadow(worldXZ,h,light,cover,time);
        }
    }
    float ice,desert;
    atmoWeights(connected,biome,worldEyeX,ice,desert);

    float ao=clamp(.72+.28*normal.y+ridge*.85,.22,1.);
    vec3 skyAmb=mix(mix(vec3(.34,.44,.52),vec3(.44,.38,.36),desert),vec3(.19,.28,.40),ice);
    skyAmb+=vec3(.014,.056,.050)*ice*smoothstep(.05,.9,normal.y);
    vec3 grdAmb=mix(mix(vec3(.125,.190,.265),vec3(.26,.17,.12),desert),vec3(.072,.108,.168),ice);
    vec3 ambient=mix(grdAmb,skyAmb,.5+.5*normal.y)*ao;
    vec3 sunTint=mix(mix(vec3(3.85,2.38,1.24),vec3(4.10,2.45,1.22),desert),vec3(2.05,1.62,1.78),ice);
    if(cinematic!=0) {
        // Concavity over two ground scales adds broad occlusion at the
        // bottom of slopes, including outside the current screen.
        float valley=0.;
        for(int i=0;i<2;i++) {
            float r=i==0?7.:31.;
            vec2 u=vec2(r,0.);
            float level=float(i)*2.;
            float banks=terrain(p+u,level)+terrain(p-u,level)+terrain(p+u.yx,level)+terrain(p-u.yx,level);
            valley+=clamp((banks*.25-h)/r,0.,.7);
        }
        ambient*=mix(vec3(.52,.72,.89),vec3(.76,.88,.98),snow)*exp(-.81*valley);
        ambient+=desert*vec3(.074,.049,.034)+ice*vec3(.022,.032,.043);
        sunTint=daylight(light.y,ice,desert);
        if(treePass!=0 && d<89.) {
            float visible=canopyVisibility(position,d);
            sunlit*=visible;
            ambient*=mix(.88,1.,visible);
        }
        if(fidelity==1. && biome!=2 && d<310. && h>1. && h<(biome==1?195.:394.)) {
            float contact=roots(p)*(1.-smoothstep(165.,310.,d));
            ambient*=1.-vec3(.76,.72,.63)*contact;
            sunlit*=1.-.86*contact;
        }
    }
    float gloss=0.;
    if(storm>0.) {
        sunlit*=1.-.86*storm;
        ambient*=mix(vec3(1.),vec3(.42,.58,.75)+stormPulse*vec3(.18,.24,.31),storm);
        // Fixed puddles sit in depressions on flatter rock and worn gravel.
        float pool=noise(p*.54)+.29*(bed-.5)+.14*(grit-.5);
        gloss=storm*smoothstep(.36,.84,pool)*smoothstep(.78,.98,normal.y)*(1.-.84*snow);
        gloss=max(gloss,storm*wet*.76);
        base*=1.-.35*gloss;
    }
    vec3 lit=base*(ambient+sunTint*direct*sunlit);
    // Subtle translucent foliage bounce and alpine snow wrap-scattering.
    lit+=vec3(.061,.04,.012)*vegetation*sunlit*smoothstep(-.14,.25,ndl);
    lit+=vec3(.38,.56,.78)*snow*smoothstep(-.14,.14,ndl)*sunlit*.16;

    vec3 halfVector=normalize(light-ray);
    float specPower=mix(mix(14.,28.,snow),93.,wet);
    float highlight=pow(max(dot(halfVector,normal),0.),specPower);
    float fresnel=pow(1.-clamp(dot(-ray,normal),0.,1.),5.);
    vec3 specColor=mix(vec3(1.9,1.28,.81),vec3(1.35,1.25,1.42),ice);
    lit+=sunlit*direct*highlight*specColor*(.045+.11*snow+.85*wet);
    lit+=vec3(.18,.31,.49)*wet*(.035+.6*fresnel)*(1.-.54*storm);
    lit+=vec3(.12,.22,.34)*snow*fresnel*.10*ao;
    if(gloss>0.) {
        vec3 bounced=reflect(ray,normal);
        vec3 fill=horizonColor(max(0.,dot(light,bounced)),ice,desert);
        lit+=fill*ao*gloss*(.035+.39*fresnel);
    }
    if(localPort) lit+=base*localLight(position,normal);

    float mu=max(dot(light,ray),0.);
    vec3 haze=horizonColor(mu,ice,desert);
    float thickness=exp(-max(0.,h)*.0024);
    float fogAmt=1.-exp(-d*(.000068+.000112*thickness));
    if(cinematic!=0) fogAmt=airColumn(d,eye.y,h);
    if(storm>0.) fogAmt=1.-(1.-fogAmt)*exp(-storm*d*.00062);
    color=vec4(mix(lit,haze,fogAmt),1.);
}
