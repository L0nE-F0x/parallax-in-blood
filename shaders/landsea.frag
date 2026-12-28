#version 410 core
uniform sampler2D atlas;
uniform mat3 basis;
uniform vec3 eye,sun;
uniform float aspect,time,cover,worldEyeX;
uniform int biome,connected,neighbor;
uniform sampler2DArray horizons;
uniform sampler2D nearby;
float origin,ice,desert;
float waterSlope=1.;
in vec2 uv;
out vec4 color;
uniform int cinematic;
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
const mat2 turn=mat2(1.63,1.21,-1.21,1.63);
float field(vec2 p) {
    float n=0.;
    float weight=.54;
    for(int i=0;i<6;i++) {
        n+=weight*noise(p);
        weight*=.49;
        p=turn*p+vec2(35.13,19.78);
    }
    return n;
}
// Position is local to the pilot's island. Sample the correct shoreline
// even when a reflection ray crosses the regional boundary.
float ground(vec2 p,float lod) {
    if(connected==0 || abs(p.x)<=2048.) return textureLod(atlas,.5+p/4098.,lod).r;
    int delta=p.x>0.?1:-1;
    int id=biome+delta;
    if(id<0 || id>2 || abs(p.x)>6144.) return -100.;
    p.x-=float(delta)*4096.;
    if(id==neighbor) return textureLod(nearby,.5+p/4098.,lod).r;
    return textureLod(horizons,vec3(.5+p/4112.,id),max(0.,lod-3.)).r;
}
// The curtains sit on the sky dome so they move with the world when
// the player turns. Vertical folds vary continuously across the pole.
vec3 aurora(vec3 ray) {
    vec2 p=ray.xz/(.24+max(0.,ray.y));
    vec2 grid=p*155.;
    float star=hash(floor(grid));
    vec3 glow=vec3(.7,.81,1.)*smoothstep(.988,1.,star)*(1.-smoothstep(.06,.28,length(fract(grid)-.5)));
    for(int k=0;k<3;k++) {
        float i=float(k);
        float u=dot(p,vec2(.74,.67))+i*14.+time*.026;
        float v=dot(p,vec2(-.67,.74))+.90-.47*i;
        v+=.39*sin(3.1*u+i)+.19*sin(5.9*u-.083*time)+.17*noise(vec2(7.*u,time*.1));
        float rays=.37+.38*noise(vec2(39.*u,i))+.25*noise(vec2(108.*u,i));
        float intensity=smoothstep(-.05,.038,v)*exp(-max(v,0.)*4.3);
        glow+=mix(vec3(.015,.78,.52),vec3(.36,.067,.55),smoothstep(.012,.36,v))*rays*intensity;
    }
    return glow*smoothstep(.05,.29,ray.y);
}
vec3 sky(vec3 ray,vec3 light) {
    float mu=max(0.,dot(ray,light));
    float h=max(ray.y,.0002);
    vec3 air=horizonColor(mu,ice,desert);
    vec3 tint=mix(air,vec3(.023,.139,.319),1.-exp(-6.4*h));
    tint=mix(tint,vec3(.018,.055,.178),smoothstep(.3,.98,h));
    if(desert>0.) tint=mix(tint,mix(air,vec3(.018,.145,.24),1.-exp(-4.6*h)),desert);
    if(ice>0.) tint=mix(tint,mix(air,vec3(.006,.013,.06),1.-exp(-9.*h))+aurora(ray),ice);
    if(cinematic!=0) {
        // Two cloud decks projected in continuous archipelago space. Lift
        // the deck near the horizon to avoid undersampled bands.
        float highSun=smoothstep(.08,.75,light.y);
        vec3 blue=mix(vec3(.018,.078,.145),vec3(.026,.161,.30),highSun);
        vec3 upper=mix(blue,vec3(.007,.021,.058),ice);
        tint=mix(air,upper,1.-exp(-h*5.1));
        if(ice>0.) tint+=aurora(ray)*ice;
        vec2 world=eye.xz+vec2(origin,0.);
        vec2 upperUV=(world+ray.xz*max(360.,4800.-eye.y)/(h+.12))*.00019+vec2(.006,-.003)*time;
        float veil=field(upperUV*vec2(.48,1.72)+1.25*field(upperUV));
        tint+=vec3(.32,.245,.22)*smoothstep(.47,.81,veil)*cover*(1.-.8*ice)*smoothstep(.02,.3,h);
        vec2 p=(world+ray.xz*max(200.,2600.-eye.y)/(h+.065))*.00048+vec2(.008,.002)*time;
        float body=field(p);
        float density=body+.16*(field(4.1*p+body)-.5)+.43*(cover-.8);
        float opaque=smoothstep(.42,.58,density)*smoothstep(.01,.18,h)*smoothstep(0.,.23,cover);
        float sunward=field(p+.21*light.xz);
        float rim=smoothstep(-.045,.16,body-sunward);
        vec3 base=mix(vec3(.15,.179,.24),vec3(.055,.086,.131),smoothstep(.48,.77,density));
        vec3 key=mix(vec3(1.55,.56,.24),vec3(1.13,.84,.59),highSun);
        float scatter=.15+.67*pow(mu,7.)+.63*rim;
        vec3 clouds=base+key*scatter*(1.-smoothstep(.39,.72,density));
        clouds+=key*.22*rim;
        clouds*=mix(vec3(1.),vec3(.29,.34,.50),ice);
        tint=mix(tint,clouds,opaque);
        float angle=length(ray-light);
        vec3 halo=key*(3.1*exp(-angle*29.)+.52*exp(-angle*6.));
        float disk=1.-smoothstep(.011,.0128,angle);
        return tint+(halo+vec3(15.,9.,4.)*disk)*(1.-.95*opaque);
    }
    // Cirrus streaks and a separate layer of towering, rim-lit cumulus.
    vec2 pos=eye.xz+vec2(origin,0.);
    vec2 high=(pos+ray.xz*(5300.-eye.y)/(h+.025))*.00024;
    high+=vec2(.005,-.003)*time;
    float silk=field(high*vec2(.26,2.4)+1.9*field(high*.65));
    tint+=min(1.,cover*1.25)*vec3(.66,.47,.41)*smoothstep(.48,.83,silk)*smoothstep(.04,.3,h);
    float deck=2600.-eye.y;
    vec2 cloud=(pos+ray.xz*deck/(h+.035))*.00048+vec2(.008,.002)*time;
    float body=field(cloud);
    float shape=body+.14*field(4.*cloud+body)+.42*(cover-.8);
    float cloudHeight=smoothstep(.53,.685,shape);
    float thick=field(cloud+light.xz*.24);
    float edge=smoothstep(.03,.23,body-thick);
    float opaque=smoothstep(0.,.28,cover)*cloudHeight*smoothstep(.012,.145,h);
    vec3 shade=mix(vec3(.245,.207,.296),vec3(.083,.094,.161),smoothstep(.5,.77,body));
    shade+=vec3(.96,.38,.155)*(.25*pow(mu,9.)+edge);
    vec3 rim=mix(vec3(.65,.585,.61),vec3(2.35,.956,.404),mu);
    vec3 cumulus=mix(rim,shade,smoothstep(.525,.66,shape));
    cumulus*=mix(vec3(1.),vec3(.33,.48,.72),ice);
    tint=mix(tint,cumulus,opaque);
    float angle=length(ray-light);
    float disk=1.-smoothstep(.015,.0168,angle);
    vec3 corona=vec3(1.,.54,.19)*(6.*exp(-angle*37.)+1.45*exp(-angle*8.));
    tint+=(corona+vec3(12.,8.,4.)*disk)*(1.-.88*opaque);
    return tint;
}
uniform sampler3D stormNoise;
uniform int stormQuality,hasStormNoise;
uniform float stormTime,storm,stormPulse;

// Two major scales of turbulence shape a low shelf. The smaller octaves
// erode its underside and move a little faster than its centre of mass.
float cloudBody(vec3 p) {
    float n=textureLod(stormNoise,p,0.).r;
    return .69*n+.31*textureLod(stormNoise,p.yzx*2.07+.3,0.).r;
}

vec3 rainDeck(vec3 ray,vec3 light,vec3 ordinary) {
    float h=max(.0001,ray.y);
    float mu=max(0.,dot(ray,light));
    vec3 horizon=horizonColor(mu,ice,desert);
    float forward=pow(mu,14.);
    vec3 incoming=mix(vec3(.105,.183,.227),vec3(.62,.34,.19),forward);
    vec3 upper=mix(horizon,incoming,1.-exp(-h*8.));
    vec3 start=eye+vec3(origin,0.,0.);
    float windTime=stormTime;
    vec2 wind=vec2(18.,5.)*windTime;
    float deck=630.-eye.y;
    vec2 plane=(start.xz+wind+ray.xz*max(75.,deck)/(h+.05))*.00083;
    float deckNoise=field(plane);
    float roughness=field(plane.yx*3.5+1.56*deckNoise);
    float tuft=smoothstep(.21,.74,deckNoise+.29*roughness-.1);
    vec3 key=vec3(1.33,.66,.31);
    vec3 shade=vec3(.016,.037,.063)+vec3(.036,.064,.081)*roughness;
    vec3 clouds=shade+(.11+forward)*key*(1.-tuft)*.41;
    float extinction=tuft;
    if(hasStormNoise!=0 && h>.02 && eye.y<1670.) {
        float begin=max(0.,(490.-eye.y)/h);
        float end=min(16400.,(1670.-eye.y)/h);
        // Shorter steps near the shelf hold the wispy, well-lit underside.
        if(end>begin) {
            float trans=1.;
            vec3 sum=vec3(0.);
            int count=stormQuality==2?14:8;
            float stride=(end-begin)/float(count);
            vec3 scale=vec3(.00104,.00146,.00104)/64.;
            vec3 sunOffset=light*scale*263.;
            for(int i=0;i<14;i++) {
                if(i>=count || trans<.016) break;
                float d=begin+stride*(float(i)+.5);
                vec3 pos=start+d*ray;
                vec3 p=(pos+vec3(wind.x,0.,wind.y))*scale;
                float body=cloudBody(p);
                float detail=textureLod(stormNoise,p.zxy*5.1+.07,0.).r;
                if(stormQuality==2) {
                    vec3 drift=vec3(.00094,.00053,0.)*windTime;
                    detail=.61*detail+.27*textureLod(stormNoise,p*13.12+drift,0.).r
                                      +.12*textureLod(stormNoise,p.yzx*31.4-drift,0.).r;
                }
                float thickness=smoothstep(480.,875.,pos.y)*(1.-smoothstep(1310.,1670.,pos.y));
                float density=smoothstep(.46,.72,body+.35*(detail-.5)+.29*(thickness-.55))*thickness;
                float opacity=1.-exp(-density*stride*.007);
                float sunward=cloudBody(p+sunOffset);
                float rim=clamp(.2+2.4*(body-sunward),0.,1.);
                float incident=exp(-2.4*sunward)*(.36+.64*rim);
                float edge=1.-smoothstep(.04,.58,density);
                vec3 scatter=mix(vec3(.011,.025,.05),vec3(.072,.127,.16),edge);
                scatter+=incident*(.20+forward*1.9)*key*(.32+.68*edge);
                sum+=trans*opacity*scatter;
                trans*=1.-opacity;
            }
            float fade=smoothstep(.025,.13,h)*(1.-smoothstep(1060.,1570.,eye.y));
            clouds=mix(clouds,sum+upper*trans,fade);
            extinction=mix(extinction,1.-trans,fade);
        }
    }
    // A patch of clear air along the receding front exposes a warm horizon.
    float rim=exp(-h*14.)*(.45+.55*deckNoise);
    clouds+=key*rim*pow(mu,6.)*.25;
    float veil=smoothstep(.005,.145,h);
    vec3 skyCol=mix(horizon,clouds,veil);
    skyCol+=key*pow(mu,164.)*.72*(1.-extinction);
    // Rain curtains below the shelf, inclined with the prevailing wind.
    vec2 slant=ray.xz-h*vec2(.34,.09);
    vec2 sampleXZ=(start.xz+wind)*.00073+slant*5.6;
    float curtains=field(sampleXZ);
    float filaments=noise(sampleXZ*18.);
    float rain=smoothstep(.52,.76,curtains)*(.55+.45*filaments)*(1.-smoothstep(.04,.28,h));
    skyCol=mix(skyCol,vec3(.038,.104,.132),.71*rain*veil);
    if(stormPulse>.0002) {
        float idx=floor(stormTime/12.);
        float bearing=.60+sin(idx*12.24)*.35;
        vec2 facing=vec2(sin(bearing),-cos(bearing));
        float ax=dot(ray.xz,facing);
        float px=dot(ray.xz,vec2(-facing.y,facing.x));
        float y=h-.185;
        float glow=exp(-8.*px*px-33.*y*y)*max(ax,0.);
        glow+=.44*exp(-7.*px*px-18.*y*y)*max(-ax,0.);
        float x=px+.055*(noise(vec2(h*19.,idx+31.))-.5)
                  +.024*(noise(vec2(h*71.,idx+73.))-.5)+.009*(noise(vec2(h*281.,idx))-.5);
        float spark=(1.-smoothstep(.09,.24,h))*smoothstep(.018,.066,h)*max(ax,0.);
        skyCol+=stormPulse*(vec3(.23,.42,.69)*glow
                 +spark*vec3(.86,1.08,1.58)*(.37*exp(-abs(x)*127.)+1.91*exp(-abs(x)*830.)));
    }
    float above=1.-smoothstep(920.,1690.,eye.y);
    return mix(ordinary,skyCol,storm*above);
}

vec3 water(vec3 ray,vec3 light,vec3 at,float d) {
    vec2 p=eye.xz+vec2(origin,0.)+ray.xz*d;
    vec2 drift=vec2(.76,.33)*time;
    // Distance-filtered shoreline bathymetry prevents 2 m texel stair-stepping.
    float shoreLod=clamp(log2(1.+d*.024),.45,3.5);
    float depth=max(0.,-ground(at.xz,shoreLod));
    float slope=0.;
    float side=0.;
    float scale=.34;
    float footprint=max(d*.0013,.0001);
    vec2 warp=p+6.*field(p*.026)+1.2*field(p*.31);
    for(int i=0;i<6;i++) {
        float t=float(i);
        vec2 dir=normalize(vec2(sin(2.3*t+.4),cos(3.7*t)));
        float distort=noise(warp*scale*.29+drift*.12);
        float phase=dot(dir,warp)*scale+6.*distort-time*sqrt(9.81*scale);
        float amp=(.036+.046*distort)*inversesqrt(t+1.)*(1.-smoothstep(.45,3.,scale*footprint));
        side+=cos(phase)*amp*dir.x;
        slope+=cos(phase)*amp*dir.y;
        scale*=2.29;
    }
    float chop=noise(vec2(p.x*.68,p.y*2.)-drift*.6)-.5;
    chop+=.75*(noise(warp*vec2(2.1,5.8)+drift*1.15)-.5)*(1.-smoothstep(50.,155.,d));
    vec3 n=normalize(vec3(side+.068*chop,1.,slope+.12*chop));
    if(cinematic!=0) {
        // Capillary waves travel across the longer swells. Suppress short
        // wavelengths past the sampling limit and flatten in the shallows.
        float fade=1.-smoothstep(50.,230.,d);
        vec2 gust=vec2(noise(.054*p-drift*.08),noise(.092*p+drift*.19));
        vec2 breeze=vec2(noise(1.95*p+gust-drift*.25),noise(3.75*p.yx-gust+drift*.76))-.5;
        vec2 slopeXZ=n.xz*(.58+.37*gust.x)+.088*fade*breeze;
        slopeXZ*=.42+.58*smoothstep(.12,4.,depth);
        n=normalize(vec3(slopeXZ.x,1.,slopeXZ.y));
        // HDR alpha carries vertical wave tilt to the reflection pass.
        waterSlope=clamp(.4+2.*dot(n.xz,ray.xz),0.,.8);
    }
    float whitecaps=0.;
    if(storm>0.) {
        vec2 current=p+vec2(5.,1.35)*stormTime;
        float windward=dot(p,vec2(.15,.054))+stormTime*1.23;
        float secondary=dot(warp,vec2(.17,-.12))+stormTime*1.42
                       +noise(current*.048)*4.9;
        float wave=windward+field(current*.037)*5.8+noise(current*.105)*1.1;
        float crests=sin(wave)+.42*sin(secondary)+.63*chop;
        float deep=smoothstep(.12,6.,depth);
        vec2 swell=cos(wave)*vec2(.136,.038)+cos(secondary)*vec2(.053,-.04);
        vec2 tilt=n.xz*(1.+.73*storm)+swell*storm*deep;
        n=normalize(vec3(tilt.x,1.,tilt.y));
        if(cinematic!=0) waterSlope=clamp(.4+2.*dot(n.xz,ray.xz),0.,.8);
        float beach=sin(depth*2.8+stormTime*1.9+noise(warp*.083)*3.);
        whitecaps=(smoothstep(.96,1.56,crests)*.73*deep
                  +smoothstep(.41,.96,beach)*(1.-smoothstep(1.4,4.9,depth))*.72)
                  *(1.-smoothstep(360.,1770.,d));
    }
    vec3 r=reflect(ray,n);
    float glint=max(dot(r,light),0.);
    float mu=max(dot(ray,light),0.);
    float sunward=max(dot(ray.xz,normalize(light.xz)),0.);
    float fresnel=.045+.955*pow(1.-max(0.,dot(-ray,n)),4.2);
    vec3 skyZenith=mix(mix(vec3(.028,.125,.255),vec3(.024,.145,.24),desert),vec3(.012,.038,.105),ice);
    vec3 reflection=mix(horizonColor(max(0.,dot(r,light)),ice,desert),skyZenith,smoothstep(-.04,.55,r.y));
    if(ice>.05 && r.y>.04) {
        // Subtle green-violet aurora shimmer reflected in fjord water.
        float aurBand=.5+.5*sin(r.x*7.5+r.z*5.2+time*.22);
        reflection+=mix(vec3(.014,.24,.18),vec3(.12,.03,.20),aurBand)*ice*smoothstep(.04,.32,r.y)*.42;
    }
    // Trace the reflected light against coarser levels of the same terrain
    // atlas. This keeps the reflection anchored as the camera travels.
    float trace=4.;
    float land=0.;
    for(int j=0;j<19;j++) {
        vec3 test=at+r*trace;
        float h=ground(test.xz,max(0.,log2(trace)-5.));
        if(h>0. && test.y<h){
            land=exp(-.00056*trace)*smoothstep(0.,.14,r.y);
            break;
        }
        trace=trace*1.36+2.;
    }
    vec3 reflRock=mix(vec3(.018,.062,.075),vec3(.026,.042,.076),ice);
    reflection=mix(reflection,reflRock,land);
    float shoals=exp(-.095*depth);
    float reef=field(p*.056);
    vec3 waterCol=mix(vec3(.002,.058,.098),vec3(.014,.42,.34),shoals*(.5+reef));
    if(desert>0.) waterCol=mix(waterCol,mix(vec3(.003,.072,.092),vec3(.08,.60,.45),shoals*(.54+reef)),desert);
    if(ice>0.) waterCol=mix(waterCol,mix(vec3(.004,.024,.076),vec3(.018,.155,.255),shoals*(.42+.45*reef)),ice);
    vec3 sea=mix(waterCol,reflection,.68*fresnel);
    // Smooth distance-attenuated coastal surf/brash edge.
    float coast=depth+.30*sin(2.5*depth-1.5*time+reef*11.)+.65*(field(p*.38-drift*.15)-.5);
    float bubbles=field(p*3.2+reef*2.8+drift*.14);
    float foamFade=1.-smoothstep(450.,2400.,d);
    float foamStrength=mix(1.,.55,ice)*foamFade*(.30+.70*smoothstep(.30,.68,bubbles))*(1.-smoothstep(.08,.72,coast));
    vec3 foamTint=mix(vec3(.92,.91,.74),vec3(.74,.86,.95),ice);
    if(cinematic!=0) {
        float nv=clamp(dot(-ray,n),.01,1.);
        float path=depth*inversesqrt(.4375+.5625*nv*nv);
        vec3 trans=exp(-path*vec3(.61,.149,.128));
        vec3 deep=mix(vec3(.002,.031,.065),vec3(.004,.019,.052),ice);
        vec3 lagoon=mix(vec3(.011,.311,.263),vec3(.015,.082,.159),ice);
        vec3 sand=mix(vec3(.43,.48,.36),vec3(.23,.36,.42),ice);
        vec3 scatter=mix(deep,lagoon,exp(-.081*path)*(.62+.63*reef));
        vec2 rip=p*.63+warp*.16+drift*.15;
        float focus=abs(noise(rip+reef+drift*.21)-noise(rip.yx-drift*.23));
        float caustic=pow(1.-min(1.,focus*4.),3.)*(1.-smoothstep(30.,145.,d));
        vec3 bed=sand*(.46+.35*reef+.17*caustic+.29*bubbles);
        sea=mix(scatter,bed,trans);
        float fres=.025+.975*pow(1.-nv,5.);
        sea=mix(sea,reflection,.88*fres);
        // Broken, shore-parallel bands advance along the depth contours.
        float swell=sin(4.5*depth+time*1.63+reef*5.);
        float breaker=smoothstep(.56,.98,swell)*(1.-smoothstep(.24,2.25,depth));
        float lace=smoothstep(.37,.77,bubbles+.26*(reef-.5));
        foamStrength=foamFade*mix(1.,.42,ice)*clamp(
            (1.-smoothstep(.03,.45,coast))*(.16+lace)+breaker*lace*.75,0.,1.);
        foamTint=mix(vec3(.78,.91,.91),vec3(.42,.63,.81),ice);
    }
    if(storm>0.) {
        sea*=mix(vec3(1.),vec3(.47,.64,.69),storm);
        foamStrength=max(foamStrength,storm*whitecaps*smoothstep(.28,.74,bubbles));
        foamTint=mix(foamTint,vec3(.42,.58,.61),storm);
    }
    sea=mix(sea,foamTint,foamStrength);
    float shadow=1.;
    for(int i=0;i<12;i++) {
        float dst=6.*exp2(float(i)*.74);
        shadow=min(shadow,smoothstep(-.04,.08,light.y-ground(at.xz+dst*light.xz,0.)/dst));
        if(shadow<=.015) break;
    }
    if(shadow>.015) shadow=min(shadow,castShadow(at))*cloudShadow(p,0.,light,cover,time);
    float flashes=pow(glint,1550.)*14.+pow(glint,86.)*.38;
    vec3 specTint=mix(vec3(1.85,.73,.26),vec3(1.15,.85,1.02),ice);
    if(cinematic!=0) {
        float width=mix(900.,190.,smoothstep(130.,1050.,d));
        flashes=pow(glint,width)*width*.009+pow(glint,64.)*.34;
        specTint=daylight(light.y,ice,desert)*.54;
        sea*=.70+.30*shadow;
    }
    if(storm>0.) {
        specTint*=1.-.8*storm;
        sea+=vec3(.038,.082,.154)*storm*stormPulse*(.46+.54*fresnel);
    }
    sea+=shadow*(1.-land)*specTint*(flashes+.14*pow(sunward,48.));
    sea*=.65+.35*shadow;
    sea+=.18*localLight(at,n);
    // Converge smoothly to exact sky horizonColor(mu) as ray.y -> 0-.
    float distFog=1.-exp(-d*.000125);
    if(cinematic!=0) distFog=airColumn(d,eye.y,0.);
    if(storm>0.) distFog=1.-(1.-distFog)*exp(-storm*d*.00054);
    float horizBlend=smoothstep(-.008,0.,ray.y);
    return mix(sea,horizonColor(mu,ice,desert),max(distFog,horizBlend));
}
void main() {
    origin=connected!=0?float(biome-1)*4096.:0.;
    atmoWeights(connected,biome,worldEyeX,ice,desert);
    vec3 ray=normalize(basis*vec3((uv*2.-1.)*vec2(aspect,1.)*.59,1.));
    vec3 light=normalize(sun);
    vec3 c;
    if(ray.y<0.) {
        float d=eye.y/max(1e-5,-ray.y);
        c=water(ray,light,eye+d*ray,d);
    } else {
        c=sky(ray,light);
        if(storm>0.) c=rainDeck(ray,light,c);
        vec3 hcol=horizonColor(max(dot(ray,light),0.),ice,desert);
        // Subtle atmospheric distant ranges beyond the playable chart.
        for(int i=0;i<3;i++){
            float tier=float(i);
            float ridge=field(ray.xz*(8.+tier*4.)+41.33*tier);
            float h=max(0.,(ridge-.33-.04*tier)*(.155-.019*tier)-eye.y*(.000029+.00002*tier));
            vec3 far=mix(vec3(.075,.112,.185),hcol,.68-.10*tier);
            float sil=(1.-smoothstep(h-.004,h+.009,ray.y))*smoothstep(.0005,.014,ray.y);
            c=mix(c,far,.58*sil);
        }
    }
    color=vec4(c,waterSlope);
}
