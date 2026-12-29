#version 410 core
in vec2 uv;
out vec4 color;
uniform sampler2D clouds;
uniform mat3 basis;
uniform float distanceToCore, time;
uniform vec2 resolution;
const float tanHalf = .4452286853; // vertical field of view 48 degrees
vec3 hash3(vec2 p) {
    vec3 q=fract(p.xyx*vec3(.1031,.1030,.0973));
    q+=dot(q,q.yzx+33.33);
    return fract((q.xxy+q.yzz)*q.zyx);
}
vec3 backdrop(vec3 ray,float scale) {
    // Project onto the dominant face of a cube so poles stay sharp.
    vec3 a=abs(ray);
    vec3 face = a.x>max(a.y,a.z) ? ray.yzx : (a.y>a.z ? ray.zxy : ray);
    vec2 p=face.xy/face.z*scale+vec2(1100,700)*sign(face.z);
    vec3 h=hash3(floor(p));
    vec2 d=(fract(p)-(.22+.56*h.xy))*resolution.y/(.89*scale);
    float a2=dot(d,d);
    float intensity=pow(h.z,64.);
    float spot=exp(-2.75*a2)+.025*exp(-.25*a2);
    if (h.z>.999 && scale<180.) {
        float crosslight=exp(-3.*min(abs(d.x),abs(d.y))-.55*sqrt(a2));
        spot+=1.15*crosslight+.19*exp(-a2*.17);
    }
    return mix(vec3(.48,.64,1.),vec3(1.,.78,.54),h.x)*spot*intensity*.51;
}
void main(){
    vec2 nd=(2.*uv-1.)*resolution/resolution.y;
    vec3 origin=basis[2]*distanceToCore;
    vec3 ray=normalize(basis*vec3(nd*tanHalf,-1.));
    vec3 space=vec3(.0012,.0022,.0055)+backdrop(ray,95.)+backdrop(ray,212.);
    float mid=-dot(origin,ray);
    vec3 closest=origin+mid*ray;
    float b=length(closest);
    vec3 corona=vec3(1.,.57,.23)*(.075*exp(-b*.050)+.62*exp(-b*.16));
    vec3 sum=vec3(0.);
    float trans=1.;
    // Clip the sight line against a thin slab around the disc.
    float dy=abs(ray.y)<1e-6 ? 1e-6:ray.y;
    float center=-origin.y/dy, span=2.5/abs(dy);
    float start=max(0.,max(mid-128.,center-span));
    float end=min(mid+128.,center+span);
    if(end>start){
        const int samples=24;
        float ds=(end-start)/float(samples);
        float jitter=hash3(gl_FragCoord.xy).x;
        for(int i=0;i<samples;++i){
            float t=start+ds*(float(i)+jitter);
            vec3 p=origin+t*ray;
            float r2=dot(p.xz,p.xz);
            float a=-20.*time*inversesqrt(25.+r2);
            vec2 q=mat2(cos(a),sin(a),-sin(a),cos(a))*p.xz;
            vec4 c=textureLod(clouds,q/256.+.5,0.);
            float h=p.y*p.y;
            float gas=exp(-h*4.65);
            // Dense dark filaments in front of the mid-plane.
            float height=abs(p.y)-.43;
            float dust=exp(-height*height*11.)*c.a;
            float bulge=exp(-.012*r2-.066*h);
            vec3 stars=c.rgb*gas*1.36+vec3(1.,.66,.34)*bulge*.48;
            stars+=vec3(1.,.84,.63)*exp(-.15*r2-.45*h)*3.3;
            vec3 emission=stars+vec3(.008,.003,.001)*dust;
            float opacity=exp(-ds*dust*1.38);
            sum+=emission*ds*trans*(.5+.5*opacity);
            trans*=opacity;
        }
    }
    color=vec4(sum+corona*(.05+.95*trans)+space*trans,1.);
}
