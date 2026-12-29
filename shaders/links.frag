#version 410 core
in float hop;
out vec4 color;
uniform float front;
uniform bool points;
void main(){
    if(hop>front) discard;
    float k=exp(-3.*(front-hop));
    vec3 base=mix(vec3(.05,.9,.92),vec3(1.,.66,.12),k);
    float alpha=.46+.5*k;
    if(points) {
        float r=length(gl_PointCoord*2.-1.);
        if(hop==0.) {
            base=vec3(1.,.62,.09);
            alpha=exp(-7.*r)+.88*exp(-600.*(r-.68)*(r-.68));
        } else {
            alpha=exp(-4.*r*r);
        }
    }
    color=vec4(base,alpha);
}
