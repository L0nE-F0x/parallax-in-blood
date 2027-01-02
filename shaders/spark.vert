#version 410 core
// Game effects. Three vec4 per instance: centre and size, colour and
// strength, then kind, angle and stretch. Kinds: 0 light, 1 shard, 2 ground
// ring, 3 ground glow, 4 beam, 5 smoke, 6 droplet, 7 landing ripple,
// 10 broken ring, 11 padlock, 12 tapered spark, 13 shield, 14 shot trail.
uniform mat3 basis;
uniform vec3 eye;
uniform float aspect,lens;
uniform vec4 look[24];
uniform vec4 spark[576];
out vec2 at;
flat out vec4 ink;
flat out int kind;
flat out vec3 anchor;
uniform int landOn;
#include look.glsl hills
void main() {
    vec4 a=spark[3*gl_InstanceID],b=spark[3*gl_InstanceID+1],c=spark[3*gl_InstanceID+2];
    at=vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.;
    ink=b;
    anchor=a.xyz-vec3(0.,1.,0.);
    kind=int(c.x+.5);
    vec2 q=vec2(cos(c.y)*at.x-sin(c.y)*at.y,sin(c.y)*at.x+cos(c.y)*at.y);
    vec3 world=a.xyz;
    if(kind==2 || kind==3 || kind==7 || kind==10) {
        // A mark lies on the land as it is there.
        world+=vec3(at.x,0.,at.y)*a.w;
        if(landOn>1) world.y+=landHigh(world.xz)-landHigh(a.xz);
    }
    else if(kind==4) {
        vec3 side=normalize(vec3(basis[0].x,0.,basis[0].z)+vec3(1e-5,0.,0.));
        world+=side*at.x*a.w+vec3(0.,(at.y*.5+.5)*c.z,0.);
    } else world+=(basis[0]*q.x*c.z+basis[1]*q.y)*a.w;
    vec3 p=(world-eye)*basis;
    // Lights and smoke are flat pictures. They take the depth of their near
    // side, or the ground would cut them off in a straight line. Marks on the
    // ground take a depth 12 cm nearer, or a thin carpet or meadow in the same
    // place would make them flicker.
    float near=kind==0 || kind==5 || kind==13 || kind==14?a.w:kind==2 || kind==3 || kind==7 || kind==10?.12:0.;
    float pull=p.z>.5?p.z/max(p.z-near,.21):1.;
    gl_Position=vec4(p.x/(aspect*lens),p.y/lens,p.z*1.00002-.20*pull,p.z);
}
