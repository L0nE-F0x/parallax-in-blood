#version 410 core
// The world around a playing game: sky, ground and the edge of the play area.
// The floor is Y=1 here, like the studio stage, and y=0 in the shared look.
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect,lens;
uniform vec4 look[24];
in vec2 uv;
out vec4 color;
#define PX_SPOT
#define BEDS
#define PX_SHADES
#include look.glsl shade cast sky bed soil ground
float shadowAt(vec3 p,vec3 n) { return castAt(p+vec3(0.,1.,0.),n); }

void main() {
    vec3 ray=normalize(basis*vec3((uv*2.-1.)*vec2(aspect,1.)*lens,1.));
    float reach=(eye.y-1.)/max(.00001,-ray.y);
    float z=reach*dot(ray,basis[2]);
    // Derivatives must be taken before any pixel leaves the shader.
    vec2 p=eye.xz+ray.xz*min(reach,6000.);
    vec2 wide=max(fwidth(p),vec2(.0001));
#ifdef SOILS
    soilX=dFdx(p); soilY=dFdy(p);
#endif
    if((int(STYLE+.5)&15)==5 || ray.y>=-.0005 || z<.1 || length(p-FOCUS.xz)>REACH) {
        color=vec4(skyView(ray),1.);
        gl_FragDepth=1.;
        return;
    }
    color=vec4(groundLight(p,wide),1.);
    z=dot(bedHit+vec3(0.,1.,0.)-eye,basis[2]);
    gl_FragDepth=clamp(1.00001-.1/z,0.,1.);
}
