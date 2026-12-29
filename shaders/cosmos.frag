#version 410 core
in vec2 uv;
uniform mat3 basis;
uniform vec2 resolution;
uniform vec3 eye;
uniform float starRadius;
uniform sampler2D galaxy;
out vec4 color;
vec3 hash3(vec2 p) {
    vec3 q=fract(p.xyx*vec3(.1031,.1030,.0973));
    q+=dot(q,q.yzx+33.33);
    return fract((q.xxy+q.yzz)*q.zyx);
}
vec3 stars(vec3 ray,float scale) {
    vec3 a=abs(ray);
    vec3 face=a.x>max(a.y,a.z)?ray.yzx:(a.y>a.z?ray.zxy:ray);
    vec2 p=face.xy/face.z*scale+vec2(274,53)*sign(face.z);
    vec3 h=hash3(floor(p));
    vec2 d=(fract(p)-(.22+.56*h.xy))*resolution.y/(.89*scale);
    float d2=dot(d,d);
    float k=pow(h.z,40.);
    float glow=exp(-1.9*d2)+.019*exp(-.1*d2);
    if(h.z>.997 && scale<110.) glow+=1.7*exp(-4.*min(abs(d.x),abs(d.y))-.48*sqrt(d2));
    return mix(vec3(.4,.63,1.),vec3(1.,.8,.53),h.y)*glow*k;
}
void main(){
    vec2 p=(uv*2.-1.)*resolution/resolution.y;
    vec3 rd=normalize(basis*vec3(p*.4452286853,-1.));
    float angle=abs(dot(rd,normalize(vec3(-.32,.88,.31))));
    vec2 coord=rd.xz*.34+vec2(.5,.54)+rd.y*.14;
    vec4 gas=texture(galaxy,coord);
    vec3 mist=mix(vec3(.007,.022,.045),vec3(.045,.022,.062),.5+.5*rd.x);
    vec3 c=vec3(.0007,.0018,.0048)+(mist+gas.rgb*.072)*exp(-5.*angle)/(1.+.6*gas.a);
    c+=stars(rd,86.)*.86+stars(rd,230.)*.37+stars(rd,408.)*(.055+.28*exp(-10.*angle));
    // Angular falloff keeps the corona attached to the actual emissive mesh.
    float d=length(eye);
    float b=length(cross(eye,rd))/starRadius;
    float glow=1.75*exp(-3.2*max(0.,b-1.))+.64/(1.+b*b*.21)+.08*exp(-.091*b);
    c+=vec3(1.,.48,.13)*glow*smoothstep(.15,.94,-dot(eye/d,rd));
    color=vec4(c,1.);
}
