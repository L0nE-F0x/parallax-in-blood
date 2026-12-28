#version 410 core
in vec2 coord;
flat in vec4 tint;
flat in vec3 fog;
flat in float key;
flat in float crownLight;
flat in float fade;
uniform int biome,cinematic;
uniform float storm,stormPulse;
vec4 foliage(vec3 c) {
    if(storm>0.) c*=mix(vec3(1.),vec3(.31,.49,.63)+stormPulse*vec3(.15,.23,.29),storm);
    return vec4(mix(c,fog,tint.a),1.);
}
uniform mat3 basis;
uniform vec3 sun;
out vec4 color;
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
// Drooping branch whorls carry snow on their upper faces. Suppress fine
// needles and then branch tiers as the crown shrinks to a few pixels.
vec3 spruce(float footprint) {
    float u=.5-.5*coord.y;
    float x=coord.x-(key-.265)*.24*(1.-u);
    float r=abs(x);
    float trunkWidth=max(.011+.031*u,min(.064,footprint*.48))*fade;
    if(r>max(trunkWidth,.04+u*.96) || (u>.88 && r>trunkWidth)) discard;

    vec2 p=vec2(x,u)*vec2(6.,15.)+key*73.;
    float tuft=noise(p);
    float needles=1.-smoothstep(.012,.052,footprint);
    float knots=noise(vec2(p.x*1.9,p.y*.8)+3.7*tuft);
    float detail=(noise(p*3.9+1.7*tuft)-.5)*needles;
    float tiers=1.-smoothstep(.043,.17,footprint);
    float arc=u*(7.2+5.8*key)-(1.85+key)*r+.62*tuft+.38*detail+.33*knots;
    float spray=.5-.5*cos(6.28318*arc);
    float fringe=mix(.5,spray,tiers);
    float breadth=u*(.68+.50*key)+.035;
    float reach=r/breadth;
    float edge=.57+.25*fringe+.49*(tuft-.5)+.39*detail+.24*(knots-.5);
    float bottom=.786+.064*key+.041*tuft+.042*detail+.045*(fringe-.5);
    if(reach>edge*fade || u>bottom) {
        if(r>trunkWidth || u<.06) discard;
        float bark=.8+.28*tuft+.27*detail;
        return vec3(.028,.023,.021)*bark*(.65+.54*smoothstep(.82,.98,u));
    }
    vec3 L=normalize(sun)*basis;
    L.z=-L.z;
    vec3 N=normalize(vec3(x/breadth,.34+.42*fringe,sqrt(max(.06,.65-reach*reach))));
    float sunlit=crownLight*smoothstep(-.36,.94,dot(N,L));
    float lift=.71+.42*(1.-u)+.46*(tuft-.5)+.45*detail;
    float cap=.41+.20*tiers*sin(6.28318*arc)+.35*(tuft-.5)+.44*detail+.28*(knots-.5);
    float snow=smoothstep(.37,.77,cap+.16*reach+.08*(1.-u));
    vec3 fir=vec3(.009,.032,.039)+vec3(.038,.065,.072)*sunlit;
    vec3 ice=vec3(.094,.183,.286)+vec3(.23,.23,.25)*sunlit;
    return mix(fir,ice,snow)*lift*(.78+.32*fringe);
}

uniform int treePass;
flat in float meshWeight;
in vec3 treePoint, treeNormal;
in float edge;
noperspective in vec2 branchUV;
flat in int bark;

// Stagger by seed and erode the old LOD in bough-sized clusters.
// Both passes agree on which one owns the ray through the crown.
float transition() {
    vec2 p=branchUV*2.7+key*47.;
    return .63*noise(p)+.37*noise(p*3.1);
}

// Cubic interpolation between two seeded slices provides detail on
// every face of the crown, including views down through the canopy.
float volume(vec3 p) {
    vec2 i=floor(p.xy)+floor(p.z)*vec2(41.,17.);
    vec3 f=fract(p);
    f=f*f*(3.-2.*f);
    float a=mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
                mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
    i+=vec2(41.,17.);
    float b=mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
                mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
    return mix(a,b,f.z);
}

vec3 forestColor() {
    vec3 point=treePoint;
    vec3 uv=point*vec3(19.,22.,19.)+key*23.;
    float width=length(fwidth(uv));
    float tuft=volume(uv);
    float fine=1.-smoothstep(.12,.88,width);
    float strands=(volume(uv*4.1+tuft)-.5)*fine;
    float bough=volume(uv*1.91+tuft);
    float grain=(noise(vec2(point.x-.78*point.z,point.y+.32*point.x)*192.+bough)-.5)*fine;
    if(bark==0) {
        // Irregular lobes and deep cutouts along branch rims.
        float cut=(biome==1?.57:.53)*edge+1.-fade;
        if(.52*tuft+.48*bough+.34*strands+.21*grain<cut) discard;
    }
    if(treePass==3) return vec3(0.);
    vec3 N=normalize(treeNormal+vec3(.74*strands,.7*(tuft-.5)+.84*(bough-.5),.85*grain));
    vec3 L=normalize(sun);
    float facing=smoothstep(-.29,1.,dot(N,L));
    float wrap=crownLight*(.09+.91*facing);
    float z=clamp(point.y,0.,1.);
    if(bark!=0) {
        float rings=noise(vec2(241.*(point.x+.82*point.z),13.*point.y)+key*19.);
        return vec3(.028,.019,.013)*(.46+.99*rings)*(.78+.89*wrap);
    }
    if(biome==1) {
        float lift=.70+.43*z+.44*(tuft-.5)+.48*strands;
        float snow=smoothstep(.04,.62,N.y+.37*(bough-.5)+.48*strands+.26*grain);
        vec3 fir=vec3(.013,.039,.046)+vec3(.039,.064,.075)*wrap;
        vec3 ice=vec3(.091,.177,.275)+vec3(.23,.23,.25)*wrap;
        return mix(fir,ice,snow)*lift;
    }
    float top=smoothstep(.29,.94,z);
    vec3 ambient=mix(vec3(.007,.032,.022),vec3(.019,.068,.033),key);
    vec3 gold=mix(vec3(.074,.119,.014),vec3(.221,.208,.048),key);
    float subsurface=max(0.,-dot(N,L))*.24;
    float direct=crownLight*(.07+facing*(.43+.65*top)+subsurface);
    vec3 c=ambient*(.34+.95*top)+gold*direct;
    return c*(.10+.84*tuft+.84*bough+.55*grain+.72*strands);
}

void main() {
    if(treePass>=2) {
        vec3 c=forestColor();
        if(treePass==2 && meshWeight<1. && transition()>=meshWeight) discard;
        if(treePass==2) color=foliage(max(c,vec3(0.)));
        return;
    }
    float footprint=length(fwidth(coord));
    float lod=length(fwidth(coord*4.7+key*79.));
    if(treePass==1 && meshWeight>0. && transition()<meshWeight) discard;
    if(cinematic!=0 && biome==1) {
        color=foliage(spruce(footprint));
        return;
    }
    // Conservative outer-quad discard skips 5 Perlin noise calls on empty sky pixels.
    bool inTrunkBand=coord.y<=0. && abs(coord.x)<=.025-.035*coord.y;
    if(!inTrunkBand) {
        if(biome==1) {
            float top0=(1.-coord.y)*.5;
            if(top0>.835 || abs(coord.x)>top0*.84) discard;
        } else {
            vec2 off0=(coord-vec2(0.,.27))*vec2(1.03,1.37);
            if(dot(off0,off0)>1.22) discard;
        }
    }
    vec2 p=coord*4.7+key*79.;
    float shape=noise(p)*.6+noise(p*3.)*.28+noise(p*9.)*.12;
    vec2 offset=(coord-vec2(0.,.27))*vec2(1.03,1.37);
    float clumps=noise(p*2.25+shape*1.35);
    float speckle=noise(cinematic!=0?p*29.:floor(p*15.)*.63);
    float detail=1.-smoothstep(.008,.085,cinematic!=0?4.7*footprint:lod);
    vec3 leaf=tint.rgb*(.64+coord.y*.58)*(.20+shape*1.68);
    leaf*=1.+(clumps-.5)*.68+(speckle-.5)*detail*.46;
    leaf+=vec3(.081,.095,.008)*smoothstep(.58,.88,clumps)*max(0.,coord.y);
    shape+=detail*.20*(speckle-.5);
    bool trunk=length(offset)>.58+.45*shape;
    if(biome==1) {
        float top=(1.-coord.y)*.5;
        float layer=fract(top*5.+.34*clumps);
        trunk=abs(coord.x)>top*(.26+.29*layer+.24*shape) || top>.83;
        leaf=mix(tint.rgb,vec3(.15,.24,.40),smoothstep(.65,.94,shape+.42*layer));
    }
    if(cinematic!=0 && biome!=1) {
        // A shaded, asymmetrical crown built from overlapping boughs.
        // Windward breaks use the tree's stable seed, never screen noise.
        float scale=.86+.32*key;
        float lean=(key-.5)*coord.y*.27;
        vec2 q=vec2((coord.x-lean)*scale,coord.y-.27);
        float centre=length(q*vec2(1.45,1.61));
        vec2 side=vec2(abs(q.x)-.36,q.y+.10+sin(key*18.)*.12*sign(q.x));
        float bough=length(side*vec2(2.48,2.38));
        float foliage=1.-smoothstep(.012,.039,footprint);
        float fronds=(noise(p*8.4+shape*.73)-.5)*foliage;
        fronds+=(speckle-.5)*.61*detail;
        float edge=min(centre,bough)+.44*(.55-shape)+.29*(.52-clumps)-.20*fronds;
        // Erode the boughs in canopy space to avoid screen-door noise.
        trunk=edge>.99-1.3*(1.-fade);
        side.x*=sign(q.x);
        vec2 face=mix(q*1.28,side*1.94,smoothstep(-.14,.14,centre-bough));
        vec3 N=normalize(vec3(face+vec2(clumps-.5,shape-.5),sqrt(max(.075,1.-dot(face,face)))));
        vec3 L=normalize(sun)*basis;
        L.z=-L.z;
        float wrap=smoothstep(-.39,.86,dot(L,N));
        float transmission=max(0.,-L.z)*smoothstep(.48,.94,edge);
        float crown=smoothstep(-.42,.63,coord.y);
        float sunlit=crownLight;
        float glitter=(speckle-.5)*detail;
        vec3 shadow=mix(vec3(.007,.032,.022),vec3(.019,.065,.033),key);
        vec3 gold=mix(vec3(.074,.119,.014),vec3(.221,.208,.048),key);
        float direct=sunlit*(wrap*(.29+.82*crown)+.42*transmission+.065);
        leaf=(shadow*(.33+.9*crown)+gold*direct)*(.25+.67*shape+.67*clumps+.28*glitter+.77*fronds);
        leaf+=vec3(.084,.075,.011)*smoothstep(.65,.91,clumps)*direct;
        if(trunk && coord.y<.035) {
            float fork=abs(abs(coord.x)-.58*(coord.y+.59));
            if(fork<(.013-.012*coord.y)*fade && coord.y>-.60) {
                trunk=false;
                leaf=vec3(.044,.029,.017);
            }
        }
    }
    if(trunk) {
        if(coord.y>0. || abs(coord.x)>(.024-.034*coord.y)*fade) discard;
        leaf=vec3(.052,.033,.014)*(.71+.55*noise(coord*vec2(183.,4.)+key));
    }
    if(cinematic!=0 && trunk) leaf*=.54;
    color=foliage(leaf);
}
