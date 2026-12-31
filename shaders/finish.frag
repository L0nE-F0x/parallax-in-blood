#version 410 core
uniform sampler2D image,accumulation;
uniform int hasHistory;
uniform float field; // Tangent of half the vertical field of view.
uniform int cinematic;
uniform int game; // A game has its own light. Nothing here may grade it.
uniform vec4 look[24];
uniform sampler2D hud;
uniform sampler2D previous;
uniform sampler2D sceneDepth;
uniform int quality;
uniform bool overlay,coast,restored;
uniform vec4 lens,camera;
uniform vec2 beam;
uniform float storm,stormTime,stormPulse;
uniform int village;
uniform vec3 squall; // Strength, game seconds and camera yaw.
uniform float exposure,transition,direction,islandWeight;
uniform sampler2D nearLight,blaze; // from near.frag
uniform int cinema;
in vec2 uv;
out vec4 color;
#include look.glsl airy
vec3 film(vec3 c) {
    return clamp((c*(2.51*c+.03))/(c*(2.43*c+.59)+.14),0.,1.);
}
// Follow high-contrast edges in the HDR buffer before drawing sharp UI text.
// Perceptual luminance keeps bright reflections from washing out nearby edges.
float luma(vec3 c) {
    float y=max(0.,dot(c,vec3(.2126,.7152,.0722)));
    return sqrt(y/(1.+y));
}
vec3 edgeFilter(vec2 at,vec3 center) {
    vec2 px=1./vec2(textureSize(image,0));
    float nw=luma(textureLod(image,at+px*vec2(-1.,1.),0.).rgb);
    float ne=luma(textureLod(image,at+px,0.).rgb);
    float sw=luma(textureLod(image,at-px,0.).rgb);
    float se=luma(textureLod(image,at+px*vec2(1.,-1.),0.).rgb);
    float mn=min(luma(center),min(min(nw,ne),min(sw,se)));
    float mx=max(luma(center),max(max(nw,ne),max(sw,se)));
    if(mx-mn<max(.044,.14*mx)) return center;
    vec2 tangent=vec2(nw+ne-sw-se,nw+sw-ne-se);
    float scale=min(abs(tangent.x),abs(tangent.y))+.03*(nw+ne+sw+se)+.006;
    vec2 stepUV=px*clamp(tangent/scale,-6.,6.);
    vec3 inside=.5*(textureLod(image,at+stepUV/6.,0.).rgb+textureLod(image,at-stepUV/6.,0.).rgb);
    vec3 full=inside*.5+.25*(textureLod(image,at+stepUV*.5,0.).rgb+textureLod(image,at-stepUV*.5,0.).rgb);
    float y=luma(full);
    return mix(center,(y<mn || y>mx)?inside:full,.81);
}

// Invert the island camera projection. Samples beyond a metre of the
// receiving surface have little influence, even at a silhouette.
vec3 eyePoint(vec2 at,vec2 size) {
    float z=.1/max(.00001,1.00001-textureLod(sceneDepth,at,0.).r);
    return z*vec3((at*2.-1.)*field*vec2(size.x/size.y,1.),1.);
}
float contact(vec2 at,int taps,float weight) {
    vec2 size=vec2(textureSize(sceneDepth,0));
    // Reconstruct a normal in depth-texel space. A pair of adjacent
    // presentation pixels can share one depth texel when upscaling.
    bool upscaled=quality==1;
    if(upscaled) at=(floor(at*size)+.5)/size;
    vec3 p=eyePoint(at,size);
    vec3 dx,dy;
    if(upscaled) {
        dx=eyePoint(at+vec2(1./size.x,0.),size)-p;
        dy=eyePoint(at+vec2(0.,1./size.y),size)-p;
    } else { dx=dFdx(p); dy=dFdy(p); }
    if(p.z>160. || max(length(dx),length(dy))>1.4) return 1.;
    vec3 n=normalize(cross(dy,dx));
    float ao=0.;
    float r=clamp(1.45*size.y/(2.*field*p.z),3.,56.);
    float seed=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
    float ang=6.2831853*seed;
    float jitter=fract(seed*1.6180339);
    vec2 dir=vec2(cos(ang),sin(ang));
    vec2 edge=.5/size;
    float invTaps=1./float(taps);
    for(int i=0;i<taps;i++) {
        dir=mat2(-.73737,.67549,-.67549,-.73737)*dir;
        float u=(float(i)+.35+.45*jitter)*invTaps;
        vec2 q=clamp(at+(dir*(1.+r*pow(u,1.55)))/size,edge,1.-edge);
        if(upscaled) q=(floor(q*size)+.5)/size;
        vec3 offset=eyePoint(q,size)-p;
        float d=max(.0001,length(offset));
        ao+=max(0.,dot(offset,n)/d-.13)*(1.-smoothstep(.1,1.7,d));
    }
    float norm=ao*(12.*invTaps);
    return 1.-min(.43,norm*.126*weight)*(1.-smoothstep(80.,160.,p.z));
}
// Integrate a narrow band of mist near the closest point of the view ray
// and the beacon axis. Opaque scene depth stops the beam at the hillside.
vec3 beacon(vec2 at) {
    vec3 v=eyePoint(at,vec2(textureSize(sceneDepth,0)));
    float limit=length(v);
    vec2 right=vec2(cos(camera.w),sin(camera.w));
    vec2 forward=vec2(right.y,-right.x);
    vec2 plane=v.x*right+forward*(v.z*cos(beam.x)-v.y*sin(beam.x));
    vec3 ray=normalize(vec3(plane.x,v.y*cos(beam.x)+v.z*sin(beam.x),plane.y));
    vec3 axis=normalize(vec3(cos(beam.y),-.075,sin(beam.y)));
    vec3 from=lens.xyz-camera.xyz;
    float k=dot(ray,axis);
    float reach=lens.w*6.;
    float depth=clamp((dot(ray,from)-k*dot(axis,from))/max(.0001,1.-k*k),0.,limit);
    vec3 diff=depth*ray-from;
    float along=dot(diff,axis);
    float width=lens.w*.023+max(0.,along)*.060;
    float fog=exp(-dot(diff-along*axis,diff-along*axis)/(width*width));
    fog*=smoothstep(0.,3.,along)*(1.-smoothstep(0.,reach,along));
    // Don't wash the screen in light when the beam sweeps across the camera.
    fog*=smoothstep(0.,lens.w*.90,depth)*(1.-.7*smoothstep(.95,1.,k));
    float core=length(from-dot(from,ray)*ray)/lens.w;
    float glow=dot(ray,from)>0. && length(from)<limit+lens.w*.14?exp(-core*16.):0.;
    return vec3(1.,.63,.24)*(fog*.73+glow*2.4);
}
// Two layers with different terminal velocities. Project the prevailing
// wind onto camera right. Stop the more distant streaks at foreground depth.
float streaks(vec2 q) {
    vec2 cell=floor(q);
    vec3 v=fract(cell.xyx*vec3(.1031,.11369,.13787));
    v+=dot(v,v.yzx+19.19);
    vec2 hash=fract((v.xx+v.yz)*v.zy);
    vec2 d=abs(fract(q)-(.12+.76*hash));
    return (1.-smoothstep(.003,.055,d.x))*(1.-smoothstep(.0,.12,d.y))*hash.y;
}
vec3 weather(vec3 c,vec2 at) {
    float t=squall.y;
    float z=.1/max(.00001,1.00001-textureLod(sceneDepth,at,0.).r);
    float fog=1.-exp(-.007*z);
    // Keep the sky brighter than the shore. Let the beacon cut through haze.
    vec3 mist=vec3(.17,.265,.37);
    vec3 dim=c*vec3(.32,.49,.66);
    vec3 wet=mix(dim,mist,.53*fog)+vec3(.008,.014,.023);
    vec2 p=(at-.5)*vec2(textureSize(image,0))/float(textureSize(image,0).y);
    p.x+=p.y*(.32+.07*sin(t*1.4))*cos(squall.z-.3);
    float drops=streaks(p*vec2(54.,6.)+vec2(0.,t*5.2))*smoothstep(.3,2.,z);
    drops+=.6*streaks(p*vec2(97.,12.)+vec2(17.,t*6.6))*smoothstep(2.,9.,z);
    return mix(c,wet+drops*vec3(.18,.26,.32),squall.x);
}
// Three near-field shells rotate with world-space wind, not with the
// camera. Evaluate after history so moving drops leave no temporal trails.
// Shell opacity fades across opaque geometry and the analytical sea plane.
vec3 rainfall(vec3 c,vec2 at) {
    float below=1.-smoothstep(690.,1290.,camera.y);
    if(below<=0.) return c;
    vec3 v=eyePoint(at,vec2(textureSize(sceneDepth,0)));
    vec2 right=vec2(cos(camera.w),sin(camera.w));
    vec2 forward=vec2(right.y,-right.x);
    vec2 plane=v.x*right+forward*(v.z*cos(beam.x)-v.y*sin(beam.x));
    vec3 ray=normalize(vec3(plane.x,v.y*cos(beam.x)+v.z*sin(beam.x),plane.y));
    float d=length(v);
    if(ray.y<-.001 && camera.y>0.) d=min(d,-camera.y/ray.y);
    vec3 up=normalize(vec3(.49,1.,.136));
    vec3 u=normalize(vec3(1.,-.49,0.));
    vec3 w=cross(up,u);
    float rise=dot(ray,up);
    if(abs(rise)>.997) return c;
    vec2 angle=vec2(atan(dot(ray,w),dot(ray,u)),asin(rise));
    float t=stormTime;
    float drops=streaks(angle*vec2(41.,6.8)+vec2(13.,t*11.))*smoothstep(.4,2.2,d);
    drops+=.69*streaks(angle*vec2(78.,9.3)+vec2(23.,t*9.1))*smoothstep(1.6,4.5,d);
    if(quality>0) drops+=.52*streaks(angle*vec2(109.,13.)+vec2(29.,t*7.2))*smoothstep(4.,8.,d);
    drops*=1.-smoothstep(1.05,1.49,abs(angle.y));
    vec3 tint=vec3(.098,.15,.20)+stormPulse*vec3(.105,.183,.25);
    return c+below*storm*drops*tint;
}

// March from the sea-plane hit toward the reflected scene. Reconstruct
// metres from the same .1/10000 projection as the coast. Offscreen rays,
// missing depth and occluding foregrounds keep the atlas/sky fallback.
vec3 waterReturn(vec2 at,vec3 sea,float slope) {
    vec2 dim=vec2(textureSize(image,0));
    vec2 scale=field*vec2(dim.x/dim.y,1.);
    vec3 v=vec3((at*2.-1.)*scale,1.);
    vec3 up=vec3(0.,cos(beam.x),sin(beam.x));
    float h=-dot(v,up);
    if(h<.025 || camera.y<=0.) return sea;
    vec3 origin=v*(camera.y/h);
    if(origin.z>480.) return sea;
    vec3 view=normalize(v);
    float nv=clamp(-dot(view,up),0.,1.);
    vec3 reflected=reflect(view,normalize(up+slope*view));
    if(dot(reflected,up)<.015) return sea;
    float stride=max(.65,origin.z*.021);
    float t=0.;
    for(int i=0;i<16;i++) {
        t+=stride;
        vec3 p=origin+t*reflected;
        if(p.z<.5) break;
        vec2 q=.5+.5*(p.xy/p.z)/scale;
        vec2 edge=min(q,1.-q);
        if(min(edge.x,edge.y)<=0.) break;
        float z=eyePoint(q,dim).z;
        // A tower between the eye and this water pixel can cross the ray
        // on screen, but cannot reflect onto it from behind the ray origin.
        // Skip that foreground sample and keep tracing to the far bank.
        if(z<p.z && (reflected.z<0. || z>=origin.z)) {
            float inside=1.-smoothstep(.55,1.25,(p.z-z)/stride);
            float fade=smoothstep(0.,.08,min(edge.x,edge.y))*(1.-smoothstep(280.,480.,origin.z));
            float weight=(.07+.52*pow(1.-nv,3.))*inside*fade;
            vec3 bounce=textureLod(image,q,clamp(log2(2.+.12*t),1.6,4.)).rgb;
            return mix(sea,bounce*vec3(.64,.79,.86),weight);
        }
        stride*=1.33;
    }
    return sea;
}

void main() {
    vec2 p=uv-.5;
    float t=smoothstep(0.,1.,transition);
    vec2 at=direction<0. && t<1. ? .5+p*(.49+.51*t) : uv;
    vec3 c=textureLod(image,at,0.).rgb;
    if(hasHistory==2) {
        vec4 resolved=textureLod(accumulation,at,0.);
        // Fast moving edges often have no usable samples from last frame.
        // Restore partial coverage locally without blurring static terrain.
        if(resolved.a<0.) resolved.rgb=max(vec3(0.),resolved.rgb+.72*(edgeFilter(at,c)-c));
        c=resolved.rgb;
    }
    else if(quality>0) {
        vec3 spatial=edgeFilter(at,c);
        c=hasHistory==1?max(vec3(0.),spatial+textureLod(accumulation,at,0.).rgb-c):spatial;
    }
    if(CINEMA && cinema!=0) c=aired(c,at);
    bool graded=cinematic!=0 && coast && quality>0 && game==0;
    if(graded) {
        float tilt=textureLod(image,at,0.).a;
        // Each additive gate may add 2. Keep the water normal below it.
        if(tilt>=2. && tilt<6.) tilt=mod(tilt,2.);
        if(tilt<.81 && textureLod(sceneDepth,at,0.).r==1.)
            c=waterReturn(at,c,(tilt-.4)*.5);
        c*=contact(at,quality==2?18:9,1.35);
    } else if(coast && quality>0 && game==0) c*=contact(at,quality==2?12:6,quality==2?1.:.65);
    if(squall.x>0.) c=weather(c,at);
    if(coast && storm>0.) c=rainfall(c,at);
    if(coast && village!=0) {
        // Soft light bleeding into sea spray around warm lantern glass.
        vec3 panes=textureLod(image,at,3.4).rgb;
        float amber=max(0.,panes.r-max(panes.b*2.2,.17));
        c+=vec3(.13,.064,.019)*amber;
    }
    if(coast && restored) c+=beacon(at);
    if(graded) {
        vec3 bloom=.55*textureLod(image,at,3.).rgb+.45*textureLod(image,at,5.8).rgb;
        c+=.11*max(bloom-.31,vec3(0.));
        // Compress bright paint and water highlights before the film curve.
        c/=1.+.105*c;
    } else if(game==0) c+=.10*textureLod(image,at,2.5).rgb+.055*textureLod(image,at,4.6).rgb
       +.055*textureLod(image,at,6.).rgb;
    if(transition<1.) {
        vec2 screen=direction>0. ? .5+p*(1.-.51*t) : uv;
        vec3 old=texture(previous,screen).rgb;
        c=mix(old,c,t);
    }
    if(islandWeight>0. && islandWeight<1.) {
        vec3 distant=texture(previous,uv).rgb;
        c=mix(distant*1.21,c,islandWeight);
        c=mix(c,vec3(.52,.67,.83),1.25*islandWeight*(1.-islandWeight));
    }
    if(game==0) c*=1.-.95*dot(p,p);
    vec3 display=game!=0?curve(c*exposure):pow(film(c*.92*exposure),vec3(.454545));
    if(graded) {
        // Gentle split tone in display space. Keep highlights close to
        // neutral so coloured authored materials stay recognizable.
        float y=dot(display,vec3(.2126,.7152,.0722));
        display=mix(vec3(y),display,.91);
        display+=vec3(-.006,.011,.025)*(1.-smoothstep(.13,.7,y));
        display+=vec3(.023,.006,-.023)*smoothstep(.50,.96,y);
    }
    float grain=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711,.005837))));
    display+=(grain-.5)*(game!=0?.004:.013);
    if(overlay){
        float vy=1.-uv.y;
        float af=vy<.21 ? .84*(1.-vy/.21) : (vy>.76 ? .90*(vy-.76)/.24 : 0.);
        display=display*(1.-af)+vec3(.005,.014,.035)*af;
        vec4 ui=texture(hud,vec2(uv.x,vy));
        display=display*(1.-ui.a)+ui.rgb;
    }
    color=vec4(display,1.);
}
