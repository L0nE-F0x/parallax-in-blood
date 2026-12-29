#version 410 core
// The scene projection uses a 0.1 m near plane and a vertical tangent of .59.
// Reproject before tonemapping, leaving display-space text and picking stable.
uniform sampler2D image,sceneDepth,accumulation,island;
uniform sampler2DShadow shadowMap,treeShadow;
uniform mat4 lightSpace;
uniform mat3 basis,prior_basis,tree_basis;
uniform vec3 eye,prior_eye,sun,tree_origin;
uniform vec2 jitter;
uniform sampler2D priorTransforms;
uniform bool trackObjects;
uniform float mist;
uniform int village,lampCount;
uniform vec3 lampCenters[8];
uniform sampler3D stormNoise;
uniform int hasStormNoise;
uniform float storm,stormTime,stormPulse;
uniform int steps,biome,trees;
in vec2 uv;
out vec4 color;

float lightAt(vec3 p,vec3 L) {
    vec3 proj=.5+.5*(lightSpace*vec4(p,1.)).xyz;
    float v=1.;
    if(all(lessThan(abs(proj-.5),vec3(.499))))
        v=textureLod(shadowMap,proj-vec3(0,0,.00017),0.);
    if(trees>0) {
        vec3 q=.5+(p-tree_origin)*tree_basis;
        if(all(lessThan(abs(q-.5),vec3(.499))))
            v*=mix(textureLod(treeShadow,q-vec3(0,0,.00045),0.),1.,smoothstep(60.,90.,distance(p,eye)));
    }
    // Coarse world-space terrain blocker samples, expressed in map metres.
    for(int k=0;k<3;k++) {
        float reach=k==0?28.:(k==1?115.:480.);
        vec3 s=p+L*reach;
        vec2 map=.5+s.xz/4098.;
        if(all(lessThan(abs(map-.5),vec2(.499)))) {
            float h=textureLod(island,map,float(k+1)).r;
            v*=smoothstep(-.12*reach,.045*reach,s.y-h);
        }
    }
    return v;
}

vec3 scatter(vec3 c,vec3 direction,float lengthM) {
    if(mist<=0. || lengthM<2.) return c;
    float dist=min(lengthM,320.);
    vec3 L=normalize(sun);
    float phase=pow(max(dot(direction,L),0.),6.);
    float seed=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715)))+jitter.x);
    float fog=0.,lit=0.;
    vec3 current=vec3(18.,0.,5.)*stormTime;
    vec3 column=L/max(L.y,.11);
    for(int i=0;i<8;i++) {
        float t=(float(i)+seed)*.125;
        vec3 p=eye+direction*(t*dist);
        float density=exp(-max(0.,p.y)*.010);
        fog+=density;
        float transmitted=lightAt(p,L);
        if(storm>0. && hasStormNoise!=0) {
            // Trace the light column to the moving lower shelf. Wisps of
            // rain below it soften the shadowed coastal rays.
            vec3 q=(p+current+column*max(0.,812.-p.y))*vec3(.00104,.00146,.00104)/64.;
            float deck=.69*textureLod(stormNoise,q,0.).r+
                       .31*textureLod(stormNoise,q.yzx*2.07+.3,0.).r;
            float gap=1.-smoothstep(.31,.57,deck);
            float wisps=textureLod(stormNoise,q.zxy*17.1,.0).r;
            transmitted*=mix(1.,.13+gap*(.45+.88*wisps),storm);
        }
        lit+=density*transmitted;
    }
    vec3 skylight=biome==1?vec3(.09,.17,.29):vec3(.26,.34,.42);
    vec3 direct=biome==1?vec3(1.37,.58,.44):mix(vec3(1.63,.74,.26),vec3(1.55,1.36,1.15),smoothstep(.07,.6,L.y));
    if(storm>0.) {
        skylight=mix(skylight,vec3(.053,.112,.15)+stormPulse*vec3(.072,.147,.27),storm);
        direct=mix(direct,vec3(.73,.312,.143),storm);
    }
    float optical=mist*dist*.00010;
    if(storm>0.) optical*=1.+.58*storm;
    vec3 source=skylight*fog+direct*lit*(.36+1.55*phase);
    return c*exp(-optical*fog)+source*optical;
}

// Approximate forward scattering from a lantern as a compact Gaussian
// along the view ray. Truncate the halo at opaque geometry and water.
vec3 lamplight(vec3 ray,float d) {
    float sum=0.;
    for(int i=0;i<lampCount;i++) {
        vec3 lamp=lampCenters[i]-eye;
        float t=dot(lamp,ray);
        if(t<0. || t>d+.55) continue;
        vec3 offset=lamp-t*ray;
        float r2=dot(offset,offset);
        if(r2>10.) continue;
        float falloff=.11*exp(-r2*.69)+.47*exp(-r2*8.);
        sum+=falloff*smoothstep(-.55,.22,d-t)*smoothstep(0.,1.,t);
    }
    return vec3(1.,.37,.093)*sum*mist*(.71+storm*1.7);
}

void main() {
    vec2 dim=vec2(textureSize(image,0));
    vec2 scale=vec2(dim.x/dim.y,1.)*.59;
    vec2 rayUV=uv-jitter/dim;
    vec3 ray=basis*vec3((rayUV*2.-1.)*scale,1.);
    float depth=textureLod(sceneDepth,uv,0.).r;
    float z=.1/max(1e-5,1.00001-depth);
    // Water is shaded by the sky pass without writing depth.
    if(depth>=1. && ray.y<-.0001 && eye.y>0.) z=min(z,-eye.y/ray.y);
    vec4 raw=textureLod(image,uv,0.);
    vec3 c=scatter(raw.rgb,normalize(ray),length(ray)*z);
    if(village!=0 && lampCount>0 && mist>0.) c+=lamplight(normalize(ray),length(ray)*z);
    // Half floats encode 8+3*instance exactly, up to 1541. Each of the
    // two gates can add 2 without aliasing any instance. Signed depth
    // distinguishes a newly uncovered surface even at a stationary camera.
    float tag=trackObjects?texelFetch(image,ivec2(gl_FragCoord.xy),0).a:1.;
    bool moving=tag>=2.;
    color=vec4(c,moving?-z:z);
    if(steps<1) return;
    vec3 point=eye+ray*z;
    if(moving) {
        int id=int(tag)-8;
        if(id<0 || id>1533 || id%3!=0) return;
        int row=id/3;
        vec4 a=texelFetch(priorTransforms,ivec2(0,row),0);
        if(dot(a.xyz,a.xyz)==0.) return;
        vec4 b=texelFetch(priorTransforms,ivec2(1,row),0);
        vec4 d=texelFetch(priorTransforms,ivec2(2,row),0);
        vec4 p=vec4(point,1.);
        point=vec3(dot(a,p),dot(b,p),dot(d,p));
    }
    vec3 past=(moving?point-prior_eye:eye-prior_eye+ray*z)*prior_basis;
    if(past.z<.1) return;
    vec2 oldUV=(.5+.5*past.xy/(past.z*scale))+jitter/dim;
    if(any(greaterThan(abs(oldUV-.5),vec2(.4999)))) return;
    vec4 previous=textureLod(accumulation,oldUV,0.);
    float motion=length((oldUV-uv)*dim);
    // A far background dominates a bilinear depth sample at a blade tip.
    // Test the nearest surface before mixing any filtered history.
    if(trackObjects && (texelFetch(accumulation,ivec2(oldUV*dim),0).a<0.)!=moving) return;
    float dz=abs(abs(previous.a)-past.z)/max(1.,past.z);
    // Newly exposed geometry loses its old sample. Preserve alternating
    // silhouette coverage when the camera itself has barely moved.
    float reject=smoothstep(.015,.075,dz)*(moving?1.:smoothstep(.02,.8,motion));
    vec3 lo=raw.rgb,hi=raw.rgb;
    for(int i=-1;i<=1;i++) for(int j=-1;j<=1;j++) {
        vec3 tap=textureLod(image,uv+vec2(i,j)/dim,0.).rgb;
        lo=min(lo,tap); hi=max(hi,tap);
    }
    vec3 pad=abs(c-raw.rgb)+.006;
    vec3 history=clamp(previous.rgb,max(vec3(0.),lo-pad),hi+pad);
    float weight=min(.875,float(steps)/float(steps+1));
    weight*=1.-reject;
    weight*=mix(1.,.48,smoothstep(.15,8.,motion));
    // Protect rapidly moving emissive UI markers and sea highlights.
    float peak=max(c.r,max(c.g,c.b));
    weight*=1.-.58*smoothstep(1.6,4.,peak);
    color.rgb=mix(c,history,weight);
}
