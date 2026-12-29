#version 410 core
in vec2 q;
flat in vec4 ink;
flat in int drop;
out vec4 color;
// The browser adds motes after the tone curve. This is the light that looks alike.
void main() {
    if(drop==1){
        float fade=ink.a*(1.-q.x*q.x)*(1.-q.y*q.y);
        color=vec4(pow(ink.rgb,vec3(2.2))*fade,fade);
        return;
    }
    float a=pow(max(0.,1.-length(q)),1.6)*ink.a;
    color=vec4(pow(ink.rgb*a,vec3(2.2)),a*.25);
}
