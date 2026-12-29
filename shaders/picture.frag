#version 410 core
in vec3 n;
in vec2 tex;
in vec3 tint;
uniform sampler2D albedo;
uniform sampler2D emissive;
uniform vec4 base;
uniform vec3 emission;
out vec4 color;
void main() {
    vec4 c=texture(albedo,tex)*base;
    if(c.a<.4) discard;
    vec3 m=normalize(n);
    if(!gl_FrontFacing) m=-m;
    vec3 light=vec3(1.05,.98,.90)*max(dot(m,normalize(vec3(.45,.85,.75))),0.)
        +mix(vec3(.24,.21,.24),vec3(.50,.55,.66),.5+.5*m.y)
        +.22*pow(1.-max(dot(m,normalize(vec3(.55,.42,1.))),0.),3.);
    vec3 v=c.rgb*tint*light+texture(emissive,tex).rgb*emission;
    color=vec4(pow(v/(1.+.12*v),vec3(1./2.2)),1.);
}
