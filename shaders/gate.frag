#version 410 core
in vec2 local;
flat in int preview;
uniform float seconds;
uniform bool reactive;
out vec4 color;
void main() {
    float r=length(local), d=abs(r-1.);
    float aa=clamp(fwidth(r),.001,.035);
    float angle=atan(local.y,local.x);
    float line=1.-smoothstep(.009,.009+aa,d);
    float rim=1.-smoothstep(.003,.003+aa,abs(r-.957));
    float phase=angle*4.+seconds*1.8;
    float fins=smoothstep(.82,.94,cos(angle*12.))*(1.-smoothstep(.024,.024+aa,abs(r-1.056)));
    float ticks=smoothstep(.4,.7,cos(angle*64.))*(1.-smoothstep(.007,.007+aa,abs(r-1.094)));
    float hot=pow(max(0.,cos(phase)),9.);
    float glow=exp(-d*18.);
    vec3 cyan=vec3(.04,1.0,.79), gold=vec3(1.,.52,.10);
    vec3 light=cyan*(glow*.34+line*1.7+rim*.42+ticks*.47)+gold*fins*2.2;
    light+=(vec3(.72,1.,1.)*line+cyan*glow)*hot*2.;
    if(preview==1) light=(line+.16*glow)*vec3(.16,.32,.42);
    // Additive and depth-tested, but no depth write. Do not reproject the
    // moving rim using the stationary landscape behind it.
    color=vec4(light,reactive && max(light.g,light.r)>.045?2.:0.);
}
