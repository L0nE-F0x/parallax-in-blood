#version 410 core
// Perspective drafting plane. Y=1 is the same dry surface used by picking,
// collisions and the authored placement pivots. Projection matches prop.vert.
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect;
uniform bool proof;
in vec2 uv;
out vec4 color;
float castShadow(vec3 p);
vec3 stageVeil(vec3 c,float distanceM,float eyeY);

// Evaluate in metres per screen pixel, fading out a scale before it aliases.
// Different axes recede at different rates in an oblique view.
float ruled(vec2 x,vec2 pixel,float spacing,float width) {
    vec2 d=abs(fract(x/spacing+.5)-.5)*spacing/pixel;
    vec2 coverage=(1.-smoothstep(vec2(width-.5),vec2(width+.5),d))
                  *(1.-smoothstep(vec2(.06),vec2(.22),pixel/spacing));
    return max(coverage.x,coverage.y);
}

void main() {
    vec3 ray=basis*vec3((uv*2.-1.)*vec2(aspect,1.)*.59,1.);
    float z=max(0.,eye.y-1.)/max(.00001,-ray.y);
    vec2 x=eye.xz+ray.xz*min(10000.,z);
    vec2 pixel=max(vec2(.00001),fwidth(x));
    const vec3 neutral=vec3(.182,.195,.214);
    vec3 backdrop=proof?vec3(1.56,1.30,1.16):neutral;
    // Keep the paper bright across the pane despite the final vignette.
    float paper=proof?1./(1.-.74*dot(uv-.5,uv-.5)):1.;
    if(ray.y>=0. || z<.100001 || z>=10000. || any(greaterThan(abs(x),vec2(2048.)))) {
        float up=smoothstep(0.,.85,normalize(ray).y);
        vec3 top=proof?vec3(1.38,1.18,1.06):vec3(.070,.079,.095);
        color=vec4(mix(backdrop,top,up)*paper,1.);
        gl_FragDepth=1.;
        return;
    }

    vec3 point=vec3(x.x,1.,x.y);
    float distanceM=length(ray)*z;
    vec3 floorColor=vec3(.091,.099,.111);
    float fine=ruled(x,pixel,.1,.40);
    float metre=ruled(x,pixel,1.,.56);
    float major=ruled(x,pixel,5.,.76);
    float coarse=ruled(x,pixel,25.,.87);
    float ink=max(max(.018*fine,.037*metre),max(.074*major,.090*coarse));
    if(eye.y>16.) {
        float wide=ruled(x,pixel,100.,.98);
        float distant=ruled(x,pixel,500.,1.17);
        ink=max(ink,smoothstep(16.,60.,eye.y)*max(.106*wide,.119*distant));
    }
    vec3 c=floorColor+vec3(ink);
    if(proof) c=vec3(1.20,1.04,.925)*exp(-17.*ink);
    vec2 axis=1.-smoothstep(vec2(.49),vec2(1.53),abs(x)/pixel);
    c=mix(c,vec3(.57,.144,.121),axis.y); // X
    c=mix(c,vec3(.094,.259,.655),axis.x); // Z
    c*=mix(.42,1.,castShadow(point));
    // Feather the outermost strip beyond the 1850 m placement limit.
    float edge=smoothstep(1920.,2048.,max(abs(x.x),abs(x.y)));
    // Translate the shared veil to the paper horizon only on the grid.
    vec3 offset=backdrop-neutral;
    vec3 veiled=stageVeil(c-offset,distanceM,eye.y)+offset;
    color=vec4(mix(veiled,backdrop,edge)*paper,1.);
    gl_FragDepth=clamp(1.00001-.1/z,0.,1.);
}
