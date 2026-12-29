#version 410 core
in float intensity;
out vec4 color;
void main() {
    float radius=length(gl_PointCoord-.5);
    color=vec4(.73,.89,1.,intensity*(1.-smoothstep(.06,.5,radius)));
}
