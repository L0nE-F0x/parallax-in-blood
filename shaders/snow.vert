#version 410 core
uniform mat3 basis;
uniform vec3 eye;
uniform float time,aspect;
out float intensity;

// Flakes fall through a periodic volume in world space. The outer shell
// fades to zero before a point wraps to the opposite side of the viewer.
float rand1(uint v) {
    v=(v^(v>>16u))*0x7feb352du;
    v=(v^(v>>15u))*0x846ca68bu;
    return float(v^(v>>16u))*(1./4294967296.);
}
void main() {
    uint key=uint(gl_VertexID)*4u;
    float f=rand1(key+3u);
    vec3 p=vec3(rand1(key),rand1(key+1u),rand1(key+2u))*36.;
    p+=vec3(.64+.21*f,-.82-.92*f,.18)*time;
    p.x+=.32*sin(time*1.43+p.z)+.18*cos(time*.57+p.y);
    vec3 relative=mod(p-eye+18.,36.)-18.;
    vec3 view=relative*basis;
    float d=length(view);
    intensity=smoothstep(.55,1.9,d)*(1.-smoothstep(10.,18.,d))*(.42+.44*f)
              *(1.-smoothstep(1280.,1920.,abs(eye.x)));
    gl_Position=vec4(view.x/(aspect*.59),view.y/.59,view.z*1.00002-.20,view.z);
    gl_PointSize=clamp((23.+f*21.)/max(.2,d),1.3,11.);
}
