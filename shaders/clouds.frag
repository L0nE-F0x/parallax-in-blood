#version 410 core
// An optical map of the disc at rest. RGB holds emission. A is extinction.
// Bake once so the per-frame volume pass can sample the filaments directly.
in vec2 uv;
out vec4 layer;
float hash(vec2 p) {
    vec3 h=fract(p.xyx*vec3(.1031,.1030,.0973));
    h+=dot(h,h.yzx+33.33);
    return fract((h.x+h.y)*h.z);
}
float noise(vec2 p) {
    vec2 q=floor(p), f=fract(p);
    f=f*f*(3.-2.*f);
    return mix(mix(hash(q),hash(q+vec2(1,0)),f.x),
               mix(hash(q+vec2(0,1)),hash(q+1.),f.x),f.y);
}
float fbm(vec2 p) {
    float a=.51, n=0.;
    for(int i=0;i<7;++i){
        n+=a*noise(p);
        p=mat2(1.74,-1.07,1.07,1.74)*p+21.6;
        a*=.51;
    }
    return n;
}
mat2 rot(float a) { return mat2(cos(a),sin(a),-sin(a),cos(a)); }
void main() {
    vec2 p=(uv-.5)*2.56;
    float r=max(.001,length(p));
    float wind=2.01575946*log(r+.006);
    vec2 q=rot(-wind)*p;
    float twist=atan(q.y,q.x);
    vec2 flow=rot(-.58*wind)*p;
    vec2 warp=vec2(fbm(p*10.),fbm(p*11.+53.))-.5;
    float n=fbm(flow*15.+warp*2.6);
    float cloud=fbm(flow*37.+warp*4.5);
    float flecks=fbm(p*127.+warp*5.);
    float g=twist+(n-.5)*1.2+(cloud-.5)*.33+.15*sin(9.*r);
    float arm=exp(-6.8*pow(abs(sin(g)),2.));
    float strand=exp(-23.*pow(abs(sin(g+.36)),2.));
    float lane=exp(-36.*pow(abs(sin(g-.23+warp.x*.32)),2.));
    float mask=(1.-smoothstep(.68,1.19,r))*smoothstep(.012,.12,r);
    float base=exp(-2.45*r)*mask;
    float star=exp((n-.5)*3.9+(cloud-.5)*5.8+(flecks-.5)*4.);
    vec3 blue=mix(vec3(.99,.73,.54),vec3(.15,.44,1.),smoothstep(.10,.52,r));
    vec3 light=blue*(.032+arm*.72+strand*.22)*(.16+star)*base;
    float hydrogen=pow(max(0.,fbm(p*40.+9.)-.55)*3.,3.)*(arm+strand)*star;
    light+=vec3(1.,.063,.16)*hydrogen*base*1.55;
    float gold=exp(-6.*r);
    light+=vec3(1.,.58,.31)*gold*(.35+star*.22);
    float dust=(.155+.50*arm+lane*4.2)*exp((cloud-.5)*7.+(n-.5)*4.+(flecks-.5)*4.);
    layer=vec4(light, dust*mask*(1.-smoothstep(.3,1.1,r)));
}
