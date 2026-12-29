#version 410 core
// Linked into the terrain, water and prop programs. Shared shadow receiver,
// continuous archipelago atmosphere, luminous pickups and a revolving beacon.
uniform sampler2DShadow shadowMap;
uniform mat4 lightSpace;
uniform vec4 bulbs[3];
uniform int bulbCount;
uniform int village,lampCount;
uniform vec3 lampCenters[8];
uniform vec3 sweep;
uniform int cinematic;
uniform vec3 sun;
uniform float storm,stormPulse;

// Integrate two exponential layers along the sightline. Near sea level
// the denser spray layer separates headlands without bleaching the peaks.
float airColumn(float distanceM,float y0,float y1) {
    vec2 k=vec2(.0025,.013);
    vec2 delta=max(vec2(.0001),k*abs(y0-y1));
    vec2 column=exp(-k*max(0.,min(y0,y1)))*(1.-exp(-delta))/delta;
    return 1.-exp(-distanceM*(.000069+dot(column,vec2(.000076,.000102))));
}

// Direct irradiance in units of pi. The low sun loses blue first.
vec3 daylight(float elevation,float ice,float desert) {
    float noon=smoothstep(.035,.72,elevation);
    vec3 key=mix(vec3(3.35,1.28,.43),vec3(3.28,2.94,2.49),sqrt(noon));
    key*=mix(vec3(1.),vec3(1.07,.94,.83),desert);
    return mix(key,vec3(1.78,1.33,1.48),ice);
}

void atmoWeights(int connected, int biome, float worldEyeX, out float ice, out float desert) {
    if (connected != 0) {
        ice = 1. - smoothstep(1398., 2698., abs(worldEyeX));
        desert = smoothstep(900., 2700., worldEyeX);
    } else {
        ice = float(biome == 1);
        desert = float(biome == 2);
    }
}

vec3 clearHorizon(float mu, float ice, float desert) {
    float m = max(0., mu);
    if(cinematic!=0) {
        float high=smoothstep(.09,.63,normalize(sun).y);
        vec3 marine=mix(vec3(.22,.32,.45),vec3(.33,.54,.65),high);
        vec3 warm=mix(vec3(1.46,.49,.19),vec3(1.12,.84,.60),high);
        marine=mix(marine,vec3(.58,.35,.29),desert);
        vec3 fog=mix(marine,warm,pow(m,3.2))+vec3(.92,.41,.13)*pow(m,28.);
        return mix(fog,mix(vec3(.063,.14,.25),vec3(.80,.41,.43),pow(m,6.)),ice);
    }
    vec3 c = mix(vec3(.28, .41, .61), vec3(1.26, .47, .20), pow(m, 2.2))
           + vec3(1., .40, .10) * pow(m, 30.);
    vec3 warm = mix(vec3(.65, .45, .34), vec3(1.56, .60, .23), pow(m, 3.))
              + vec3(1., .46, .14) * pow(m, 28.) * .75;
    vec3 cold = mix(vec3(.086, .192, .312), vec3(.72, .43, .47), pow(m, 5.5))
              + vec3(.68, .42, .44) * pow(m, 24.) * .32;
    c = mix(c, warm, desert);
    return mix(c, cold, ice);
}

vec3 horizonColor(float mu,float ice,float desert) {
    vec3 clear=clearHorizon(mu,ice,desert);
    if(storm<=0.) return clear;
    vec3 cold=mix(vec3(.102,.204,.264),vec3(.059,.114,.186),ice);
    vec3 warm=mix(vec3(.72,.395,.224),vec3(.42,.233,.19),ice);
    vec3 front=mix(cold,warm,pow(max(0.,mu),6.));
    return mix(clear,front+stormPulse*vec3(.027,.061,.091),storm);
}

float cloudHash(vec2 p) {
    vec3 t=fract(p.xyx*vec3(.1031,.11369,.13787));
    t+=dot(t,t.yzx+19.19);
    return fract((t.x+t.y)*t.z);
}

float cloudNoise(vec2 p) {
    vec2 i=floor(p), f=fract(p);
    f=f*f*(3.-2.*f);
    return mix(mix(cloudHash(i),cloudHash(i+vec2(1,0)),f.x),
               mix(cloudHash(i+vec2(0,1)),cloudHash(i+1.),f.x),f.y);
}

// Rebase-invariant drifting cloud deck shadows projected along the sun ray
// from the 2600 m cumulus layer onto terrain, ocean and structures.
float cloudShadow(vec2 worldXZ, float y, vec3 light, float cover, float time) {
    float strength=smoothstep(.05,.38,cover);
    if(strength<=.001) return 1.;
    float deck=max(200.,2600.-y);
    vec2 p=(worldXZ+light.xz*(deck/max(light.y,.16)))*.00048+vec2(.008,.002)*time;
    const mat2 rot=mat2(1.63,1.21,-1.21,1.63);
    float n=0.;
    float w=.54;
    for(int i=0;i<3;i++) {
        n+=w*cloudNoise(p);
        w*=.49;
        p=rot*p+vec2(35.13,19.78);
    }
    float density=smoothstep(.46,.76,n+.34*(cover-.8));
    return 1.-.42*strength*density;
}

float castShadow(vec3 pos) {
    vec3 q=.5+.5*(lightSpace*vec4(pos,1.)).xyz;
    if(any(lessThan(q,vec3(.001))) || any(greaterThan(q,vec3(.999)))) return 1.;
    float texel=1./float(textureSize(shadowMap,0).x);
    q.z-=.18*texel;
    float ang=6.2831853*fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
    float f=0.;
    for(int i=0;i<8;i++) {
        float r=sqrt((float(i)+.5)/8.)*1.45*texel;
        float th=float(i)*2.39996323+ang;
        f+=texture(shadowMap,q+vec3(cos(th)*r,sin(th)*r,0.));
    }
    return f*.125;
}

vec3 localLight(vec3 surface,vec3 n) {
    vec3 sum=vec3(0.);
    for(int k=0;k<bulbCount;k++) {
        vec4 source=bulbs[k];
        vec3 d=source.xyz-surface;
        float r2=max(.015,dot(d,d));
        vec3 direction=d*inversesqrt(r2);
        float diffuse=max(0.,dot(n,direction));
        if(source.w<1.5) {
            sum+=vec3(.024,1.36,1.85)*diffuse*(1.-smoothstep(1.,12.,r2))/(.4+r2);
        } else {
            float scale=source.w/30.;
            float dist=r2/(scale*scale);
            float spot=smoothstep(.968,.996,dot(-direction,sweep));
            float lens=1.-smoothstep(4.7,9.5,dist);
            sum+=vec3(1.,.56,.185)*(lens*8.+(120.+3550.*spot)*diffuse/(dist+7.));
        }
    }
    if(village!=0) for(int i=0;i<lampCount;i++) {
        vec3 lamp=lampCenters[i]-surface;
        float r2=dot(lamp,lamp);
        if(r2>92.) continue;
        vec3 dir=lamp*inversesqrt(max(.01,r2));
        float cone=smoothstep(.08,.61,dir.y);
        float visibility=(.11+.89*cone)*(1.-smoothstep(42.,92.,r2));
        sum+=vec3(35.,12.1,2.83)*visibility*max(0.,dot(n,dir))/(2.6+r2);
    }
    return sum;
}

// Pull the veil back as the camera climbs so that a kilometre-wide layout
// stays readable in the same overview used for a single building.
vec3 stageVeil(vec3 c,float distanceM,float eyeY) {
    float scale=max(1.,(eyeY-1.)/16.);
    float t=max(0.,distanceM/scale-15.)*.007;
    return mix(c,vec3(.182,.195,.214),1.-exp(-t));
}
