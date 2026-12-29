#version 410 core
in vec3 tint;
in float size;
out vec4 color;
void main(){
    vec2 p=(gl_PointCoord-.5)*2.;
    float r2=dot(p,p);
    float k=smoothstep(3.,16.,size);
    float spike=exp(-43.*min(abs(p.x),abs(p.y))-3.*sqrt(r2));
    float g=exp(-r2*(4.+75.*k))+.075*exp(-r2*4.)+.32*k*spike;
    color=vec4(tint*g,0.);
}
