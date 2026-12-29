"""Relay hard-surface kit. Run with Python 3 in an empty directory. Metres, Y up, +Z front."""
from math import cos, sin, tau, pi, hypot
from pathlib import Path
import json, struct, zlib

PALETTE = {
    "void":"091128", "ink":"121f42", "steel":"334d72", "chrome":"7899bb",
    "ice":"bdedff", "pearl":"f9ffff", "cobalt":"235da8", "sea":"018dc7",
    "pulse":"03f7ff", "spark":"9effff", "sun":"ffd444", "amber":"ff8320",
    "coal":"431528", "red":"dc1246", "coral":"ff433c", "flame":"ffed9a",
}
def u32(n): return struct.pack(">I",n)
def chunk(tag,data):
    return u32(len(data))+tag+data+u32(zlib.crc32(tag+data))
def atlas():
    rows=b""
    for y in range(256):
        row=b""
        for k in range(4):
            color=list(PALETTE.values())[4*(y//64)+k]
            row+=bytes.fromhex(color)*64
        rows+=b"\0"+row
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",u32(256)*2+bytes([8,2,0,0,0]))
            +chunk(b"IDAT",zlib.compress(rows,9))+chunk(b"IEND",b""))

def rotate(v,rx=0,rz=0):
    x,y,z=v
    y,z=y*cos(rx)-z*sin(rx),z*cos(rx)+y*sin(rx)
    return (x*cos(rz)-y*sin(rz),x*sin(rz)+y*cos(rz),z)

class Mesh:
    def __init__(self):
        self.p=[];self.n=[];self.uv=[];self.i=[]
    def face(self,xyz,paint):
        xyz=list(dict.fromkeys(xyz))
        if len(xyz)<3: return
        a,b,c=xyz[:3]
        x,y,z=(b[i]-a[i] for i in range(3))
        u,v,w=(c[i]-a[i] for i in range(3))
        n=(y*w-z*v,z*u-x*w,x*v-y*u)
        l=hypot(*n)
        if l<1e-10: return
        k=list(PALETTE).index(paint)
        start=len(self.p)
        self.p.extend(xyz)
        self.n.extend([tuple(q/l for q in n)]*len(xyz))
        self.uv.extend([((k%4+.5)/4,(k//4+.5)/4)]*len(xyz))
        for j in range(1,len(xyz)-1): self.i.extend((start,start+j,start+j+1))
    def strip(self,a,b,mat,closed=True):
        for j in range(len(a) if closed else len(a)-1):
            k=(j+1)%len(a)
            self.face([a[j],b[j],b[k],a[k]],mat[j%len(mat)] if type(mat)==list else mat)
    def prism(self,points,y0,y1,side,top):
        if sum(x*points[i-1][1]-z*points[i-1][0] for i,(x,z) in enumerate(points))>0:
            points=points[::-1]
        a=[(x,y0,z) for x,z in points];b=[(x,y1,z) for x,z in points]
        self.face(a,side);self.strip(a,b,side);self.face(b[::-1],top)
    def box(self,x,z,w,d,y0,y1,m,t=None,cut=.01):
        a=w*.5;b=d*.5;r=min(cut,.9*a,.9*b)
        self.prism([(x+i,z+j) for i,j in [(-a+r,-b),(a-r,-b),(a,-b+r),(a,b-r),
                   (a-r,b),(-a+r,b),(-a,b-r),(-a,-b+r)]],y0,y1,m,t or m)
    def spin(self,x,y,z,profile,count=24,rx=0,rz=0,start=0,span=tau):
        closed=span==tau
        for j,(r,h,mat) in enumerate(profile):
            points=[]
            for i in range(count+int(not closed)):
                a=start+i*span/count
                p,q,s=rotate((r*cos(a),h,r*sin(a)),rx,rz)
                points.append((x+p,y+q,z+s))
            if j:self.strip(last,points,mat,closed)
            last=points
    def save(self,path):
        data=bytearray()
        doc=dict(asset=dict(version="2.0",generator="Parallax Relay"),scene=0,scenes=[dict(nodes=[0])],
             nodes=[dict(mesh=0,name=Path(path).stem)],bufferViews=[],accessors=[],
             meshes=[dict(primitives=[dict(attributes=dict(POSITION=0,NORMAL=1,TEXCOORD_0=2),indices=3,material=0)])],
             materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0),roughnessFactor=.48,metallicFactor=.16))],
             textures=[dict(source=0)],images=[dict(bufferView=4,mimeType="image/png")])
        def add(raw):
            doc["bufferViews"].append(dict(buffer=0,byteOffset=len(data),byteLength=len(raw)))
            data.extend(raw);data.extend(bytes(-len(raw)%4))
        for idx,values in enumerate([self.p,self.n,self.uv,self.i]):
            raw=values if idx==3 else [s for row in values for s in row]
            ft="H" if idx==3 else "f"
            add(struct.pack("<"+str(len(raw))+ft,*raw))
            a=dict(bufferView=idx,count=len(values),componentType=5123 if idx==3 else 5126,
                   type=["VEC3","VEC3","VEC2","SCALAR"][idx])
            if idx==0:a.update(min=list(map(min,zip(*values))),max=list(map(max,zip(*values))))
            doc["accessors"].append(a)
        add(atlas());doc["buffers"]=[dict(byteLength=len(data))]
        meta=json.dumps(doc,separators=(",",":")).encode()
        meta+=b" "*(-len(meta)%4)
        Path(path).write_bytes(struct.pack("<4sIII4s",b"glTF",2,28+len(data)+len(meta),len(meta),b"JSON")+
                               meta+struct.pack("<I4s",len(data),b"BIN\0")+data)
        print(path,len(self.i)//3,doc["accessors"][0])

def paddle():
    m=Mesh()
    # Inset chassis, coolant lines and a layered leading edge.
    m.box(0,0,1.68,.45,.18,.63,"ink","steel",.10)
    m.box(0,0,1.86,.49,.31,.40,"sea","sea",.075)
    m.box(0,0,1.75,.515,.43,.53,"pulse","spark",.06)
    m.box(0,0,1.86,.56,.54,.75,"steel","ink",.075)
    m.box(0,-.015,1.78,.57,.75,.86,"ice","pearl",.12)
    m.box(0,-.29,1.47,.07,.59,.86,"pulse","spark",.03)
    m.box(0,.261,1.1,.054,.583,.718,"void",cut=.02)
    m.box(0,.291,.91,.016,.622,.678,"pulse",cut=.003)
    m.box(0,0,1.23,.457,.857,.88,"steel","ink",.1)
    m.box(0,0,1.18,.39,.878,.89,"void",cut=.08)
    m.box(0,0,.39,.392,.89,.92,"cobalt","steel",.10)
    for sign in (-1,1):
        # A pair of inward guiding brackets and an amber shoulder latch.
        for t in (0,.115):
            m.prism([(sign*(x+t),z) for x,z in [(.19,0),(.27,-.145),(.354,-.145),(.28,0)]],
                    .89,.91,"sea","pulse")
            m.prism([(sign*(x+t),-z) for x,z in [(.19,0),(.27,-.145),(.354,-.145),(.28,0)]],
                    .89,.91,"sea","pulse")
        m.box(.514*sign,.22,.094,.091,.855,.898,"amber","sun",.014)
        x=sign*.79
        # Segmented turbine cowling with dual illumination strips.
        m.spin(x,0,0,[(0,0,None),(.145,0,"ink"),(.185,.05,"steel"),(.185,.116,"ink"),
              (.2,.137,"pulse"),(.22,.18,"sea"),(.234,.31,"steel"),(.294,.4,"ice"),
              (.299,.465,"pearl"),(.298,.49,"cobalt"),(.308,.523,"pulse"),(.31,.574,"pulse"),
              (.31,.615,"void"),(.307,.76,"pearl"),(.31,.796,"steel"),(.31,.88,"ink"),
              (.304,.929,"ice"),(.292,.96,"pearl"),(.25,.974,"pearl"),(.232,.96,"chrome"),
              (.225,.963,"pulse"),(.202,.963,"spark"),(.193,.939,"sea"),(.193,.917,"void"),
              (0,.917,"ink")])
        for j in range(9):
            a=j*tau/9
            m.prism([(x+r*cos(a+sign*theta),r*sin(a+sign*theta)) for r,theta in
                     [(.073,.13),(.184,.39),(.168,.77),(.074,.64)]],.918,.945,"ink","sea")
        m.spin(x,0,0,[(.095,.919,None),(.09,.95,"ink"),(.075,.981,"pulse"),(.054,.991,"spark"),
                      (0,1,"pearl")],12)
        for j in range(3):
            m.box(sign*(.7+.09*j),.308,.05,.034,.656,.735,"cobalt","ice")
    m.spin(0,0,0,[(.166,.92,None),(.146,.954,"chrome"),(.134,.963,"ink"),(.08,.97,"pulse"),
                  (0,.97,"pearl")],6)
    m.save("paddle.glb")

def orb():
    m=Mesh()
    # Ivory pearl with three interlocked orbital bands.
    m.spin(0,.275,0,[(0 if i in (0,10) else .211*cos(a),.211*sin(a),
                 "amber" if i in (1,10) else "flame" if i in (2,9) else "pearl")
                      for i in range(11) for a in [(i-5)*pi/10]],16)
    for rx,rz in [(0,0),(pi/2,0),(0,pi/2)]:
        for k in range(4):
            start=k*pi/2+.265
            m.spin(0,.275,0,[(.211,-.037,None),(.249,-.037,"red"),(.261,-.029,"coral"),
                  (.268,-.017,"amber"),(.268,.017,"sun"),(.261,.029,"amber"),
                  (.249,.037,"coral"),(.211,.037,"red"),(.211,-.037,"coal")],
                  8,rx,rz,start,pi/2-.53)
    for rx,rz in [(0,0),(0,pi),(pi/2,0),(-pi/2,0),(0,pi/2),(0,-pi/2)]:
        m.spin(0,.275,0,[(.079,.185,None),(.093,.232,"red"),(.088,.245,"coral"),
               (.076,.254,"amber"),(.058,.26,"sun"),(.043,.261,"coal"),
               (.038,.268,"red"),(0,.275,"flame")],10,rx,rz)
    m.save("orb.glb")

if __name__=="__main__":
    paddle();orb()
