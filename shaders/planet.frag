#version 410 core
in vec3 local,world,n;
in vec2 tex;
uniform vec3 eye;
uniform int kind;
uniform vec4 bodies[6];
uniform float seconds;
uniform float cloudCover;
uniform mat3 basis;
uniform bool landing;
uniform sampler2D island;
uniform int biome;
out vec4 color;
const vec3 warm=vec3(1.,.88,.74);
float hash(vec3 p){
    p=fract(p*.1031);
    p+=dot(p,p.yzx+33.33);
    return fract((p.x+p.y)*p.z);
}
float noise(vec3 p){
    vec3 i=floor(p), f=fract(p);
    f=f*f*(3.-2.*f);
    vec3 x=vec3(1,0,0), y=x.yxz, z=x.yzx;
    return mix(mix(mix(hash(i),hash(i+x),f.x),mix(hash(i+y),hash(i+x+y),f.x),f.y),
               mix(mix(hash(i+z),hash(i+x+z),f.x),mix(hash(i+y+z),hash(i+x+y+z),f.x),f.y),f.z);
}
float fbm(vec3 p){
    float k=.51, v=0.;
    for(int i=0;i<7;++i) {
        v+=k*noise(p);
        k*=.502;
        p=p.yzx*2.08+vec3(1.1,7.4,18.5);
    }
    return v;
}
mat2 rot(float a){return mat2(cos(a),sin(a),-sin(a),cos(a));}
float bands(float x){
    float fine=.55+.22*sin(314.*x)+.15*sin(884.*x)+.08*sin(119.*x);
    return (.35+fine*.55)*(1.-.96*smoothstep(.006,.011,.026-abs(x-.66)))*
           (.4+.6*smoothstep(0.,.19,x))*(1.-smoothstep(.94,1.,x));
}
// Angular penumbrae of the central star. Exclude a surface's own sphere.
float sunlight(vec3 point,vec3 l){
    float light=1.;
    for(int i=1;i<6;++i) {
        if(kind==i || (kind==8 && i==2)) continue;
        vec3 to=bodies[i].xyz-point;
        float along=dot(to,l);
        if(along<=0. || along>=length(point)) continue;
        float dist=length(to-along*l);
        float pen=.018+.33*along*bodies[0].w/length(point);
        light*=smoothstep(-pen,pen,dist-bodies[i].w);
    }
    if(kind==4){
        vec3 ringNormal=vec3(-.324,.946,0.);
        float d=dot(l,ringNormal);
        if(abs(d)>.0001) {
            float t=dot(bodies[4].xyz-point,ringNormal)/d;
            float r=length(point+t*l-bodies[4].xyz)/bodies[4].w;
            if(t>0. && r>1.26 && r<2.17) light*=1.-.94*bands((r-1.26)/.91);
        }
    }
    return light;
}
float craters(vec3 p){
    vec3 cell=floor(p);
    float h=0.;
    for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)for(int z=-1;z<=1;z++){
        vec3 c=cell+vec3(x,y,z);
        vec3 ctr=c+.22+.56*vec3(hash(c),hash(c+19.),hash(c-11.));
        float d=length(p-ctr)/(.14+.18*hash(c+86.));
        h+=.15*exp(-24.*(d-1.)*(d-1.))-.34*(1.-smoothstep(.32,1.,d));
    }
    return h;
}
void main(){
    vec3 norm=normalize(n),v=normalize(eye-world),p=normalize(local);
    if(kind==0){
        float flare=fbm(p*8.+seconds*.09);
        float cells=noise(p*125.+flare*6.);
        vec3 light=mix(vec3(2.,.46,.065),vec3(7.,4.,1.5),flare+.25*cells);
        color=vec4(light*(.55+.45*max(dot(norm,v),0.)),1.); return;
    }
    vec3 l=normalize(-world);
    float nv=max(0.,dot(norm,v)), edge=1.-nv;
    float nl=dot(norm,l);
    float lit=sunlight(world,l);
    float sun=max(0.,nl)*lit;
    float spec=pow(max(0.,dot(normalize(l+v),norm)),96.)*lit;
    vec3 base=vec3(0.), light=vec3(0.);
    if(kind==6){
        float k=bands(tex.x);
        vec3 dust=mix(vec3(.36,.22,.14),vec3(.96,.83,.63),tex.x);
        color=vec4(dust*(.11+lit*.78)*(.54+k*.7),k); return;
    }
    if(kind==7){
        float id=round(tex.x);
        base=id<.5?vec3(.82,.86,.95):id<1.5?vec3(.093,.11,.14):id<2.5?vec3(.025,.09,.36):vec3(.97,.53,.085);
        vec2 grid=fract(local.xz*vec2(11.,13.));
        if(id==2. && min(grid.x,grid.y)<.065) base=vec3(.34,.48,.6);
        light=base*(vec3(.20,.27,.41)+warm*sun*1.55)+spec*.78;
        if(id>3.5) light=vec3(.18,2.8,4.);
    }
    if(kind==8){
        // Transparent limb of the atmosphere. The solid planet occludes the far side.
        float thickness=pow(edge,3.)*smoothstep(0.,.205,nv);
        float scatter=smoothstep(-.46,.45,nl)*lit;
        color=vec4(vec3(.105,.49,1.)*thickness*(.1+scatter)*2.,1.); return;
    }
    if(kind==2){
        vec3 q=p*3.45+vec3(6.3,1.7,9.1);
        float hills=fbm(q*4.);
        float height=fbm(q+1.25*(hills-.5))+.098*(hills-.5);
        float rough=noise(p*490.);
        float land=smoothstep(.495,.502,height);
        float ice=smoothstep(.795,.96,abs(p.y)+.14*(hills-.4));
        vec3 water=mix(vec3(.003,.028,.105),vec3(.028,.42,.46),smoothstep(.446,.514,height));
        float ridges=abs(fbm(q*7.)-.51)*2.;
        float dry=smoothstep(.41,.72,fbm(q*1.7+13.)+.05*sin(p.y*17.));
        vec3 soil=mix(vec3(.033,.127,.043),vec3(.46,.29,.116),dry);
        soil=mix(soil,vec3(.44,.395,.33),smoothstep(.57,.73,height+ridges*.12));
        soil*=.56+.91*hills+.32*rough-.67*ridges;
        soil=mix(soil,vec3(.94,.82,.63),1.-smoothstep(.496,.507,height));
        base=mix(mix(water,soil,land),vec3(.87,.92,.98),ice);
        vec3 cloud=p;
        cloud.xz=rot(.021*seconds+sin(p.y*9.)*.17+.17*fbm(p*6.))*cloud.xz;
        float moisture=fbm(cloud*9.+.18*fbm(p*28.));
        float veil=smoothstep(.48,.708,moisture+.025*rough)*cloudCover;
        base=mix(base,vec3(.83,.91,1.)*(.52+.69*moisture),veil);
        if(landing){
            vec3 rel=world-bodies[2].xyz;
            vec2 loc=vec2(dot(rel,basis[0]),-dot(rel,basis[1]))*120000.;
            float h=textureLod(island,.5+loc/4098.,max(0.,log2(1.+length(eye-world)*35.))).r;
            float shore=smoothstep(-1.,2.,h);
            vec3 sea=mix(vec3(.008,.055,.14),vec3(.03,.42,.43),smoothstep(-70.,0.,h));
            vec3 coast=biome==1?vec3(.41,.60,.75):biome==2?vec3(.85,.39,.14):vec3(.13,.29,.08);
            vec3 crest=biome==1?vec3(.87,.90,.96):biome==2?vec3(.46,.10,.04):vec3(.42,.32,.23);
            vec3 islandColor=mix(sea,mix(coast,crest,smoothstep(90.,350.,h)),shore);
            float focus=(1.-smoothstep(.065,.35,length(eye-world)))*smoothstep(.96,.98,dot(rel,basis[2]));
            base=mix(base,islandColor,focus);
            land=mix(land,shore,focus);
            veil=max(veil,focus);
        }
        float city=step(.83,rough)*smoothstep(.59,.66,fbm(p*22.))*land*(1.-ice)*(1.-veil);
        light=base*(vec3(.010,.019,.042)+warm*sun*1.56);
        light+=vec3(1.,.46,.084)*city*.84*(1.-smoothstep(-.45,-.11,nl));
        light+=vec3(1.,.91,.8)*spec*1.7*(1.-land)*(1.-veil);
        float haze=smoothstep(-.31,.45,nl)*lit;
        light+=vec3(.058,.29,.93)*(.065+haze)*(.035+1.38*pow(edge,3.3));
        light+=vec3(.85,.21,.035)*pow(edge,4.)*exp(-80.*nl*nl);
    }
    if(kind==4){
        float turbulence=fbm(p*8.);
        float h=p.y+.045*(turbulence-.5)+.007*noise(p*75.);
        float t=sin(h*36.+3.*sin(h*14.)+turbulence)+.24*sin(h*163.);
        base=mix(vec3(.51,.185,.092),vec3(.99,.82,.57),.52+.36*t);
        base=mix(base,vec3(.11,.28,.39),smoothstep(.45,.88,abs(h)));
        base*=.71+.61*fbm(vec3(p.x*15.,h*400.,p.z*15.));
        light=base*(.043+warm*sun*1.32)+vec3(.38,.52,.7)*pow(edge,4.)*sun;
    }
    if(kind==1 || kind==3 || kind==5) {
        float relief=fbm(p*6.)+.22*fbm(37.*p)+.09*noise(167.*p);
        if(kind==3) relief+=craters(p*6.)+.43*craters(p*23.);
        vec3 tint=kind==1?vec3(.86,.22,.072):kind==3?vec3(.52,.52,.55):vec3(.46,.77,.95);
        base=tint*smoothstep(.15,1.04,relief);
        light=base*(vec3(.035,.043,.064)+warm*sun*1.44);
    }
    color=vec4(light,1.);
}
