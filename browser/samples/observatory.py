"""Meridian, an original orrery for Star Keeper. python3 -B observatory.py
Requires pycairo and Pillow. One embedded sRGB atlas, a single opaque mesh.
Center at 0,0 with height 5 m and yaw 0. The playable floor is at Y = 8 mm to clear the grid.
"""
import cairo, io, json, random, struct
from pathlib import Path
from math import pi,tau,hypot,cos,sin
from PIL import Image

palette=[
'090f26','101939','172648','1b3054','254668','28627d','428ca3','589eb6',
'251832','523039','83452b','ad682d','d09240','e4ab4d','f9c972','ffefa6',
'0b2337','0c445d','117391','00a4b4','0ee5df','6ffff1','c9fff7','ffffff',
'2b2450','393670','514ea8','857edf','5bd1f6','dad4ff','c0777b','ff9c74']
W,H=1856,1856
def atlas():
    rng=random.Random(71)
    surface=cairo.ImageSurface(cairo.FORMAT_RGB24,W,H)
    c=cairo.Context(surface)
    def colour(s,a=1):return (*[v/255 for v in bytes.fromhex(s)],a)
    def ink(s,a=1):c.set_source_rgba(*colour(s,a))
    def spot(x,y,r,s,a):
        g=cairo.RadialGradient(x,y,0,x,y,r)
        for d,k in [(0,1),(.35,.42),(.7,.12),(1,0)]:g.add_color_stop_rgba(d,*colour(s,k*a))
        c.set_source(g);c.rectangle(x-r,y-r,2*r,2*r);c.fill()
    def path(points,s,w=0,a=1):
        c.move_to(*points[0])
        for p in points[1:]:c.line_to(*p)
        ink(s,a)
        if w:c.set_line_width(w);c.stroke()
        else:c.fill()
    def dot(x,y,r,s,a=1):
        ink(s,a);c.arc(x,y,r,0,tau);c.fill()
    def polar(t,r):return r*cos(t),r*sin(t)
    def arc(x,y,r,w,s,a=1,t=0,b=tau):
        ink(s,a);c.arc(x,y,r,t,b);c.set_line_width(w);c.stroke()
    def gem(x,y,r,s):
        path([(x+r,y),(x,y+r),(x-r,y),(x,y-r)],s)
    def sparkle(x,y,r,s):
        for j in range(4):
            c.save();c.translate(x,y);c.rotate(j*pi/2)
            path([(0,r),(-.21*r,.21*r),(0,0),(.21*r,.21*r)],s);c.restore()
    ink('04071b');c.paint()
    # Starfield and blue nebula beyond the floor.
    c.save();c.translate(928,1504);c.scale(35,19)
    c.rectangle(-26,-16,52,32);c.clip()
    for k in [-1,1]:
        spot(14*k,-6,10,'2d2077',.75);spot(16*k,2,9,'103d6d',.63)
        for x,z in [(13.88,0),(11.68,-6.8),(11.68,6.8)]:spot(k*x,z,4.4,'1ea2dd',.52)
    for i in range(2400):
        x,y=rng.uniform(-26,26),rng.uniform(-16,16)
        r=.009+.036*rng.random()**4
        dot(x,y,r,rng.choice(['68ffff','77befe','eadeff','ffa974']),rng.uniform(.32,.95))
        if i%28==0:
            sparkle(x,y,.11,'dbffff');spot(x,y,.34,'00c4fb',.6)
    c.restore()
    for i,s in enumerate(palette):
        ink(s);c.rectangle(58*i,1816,58,40);c.fill()
    c.save();c.translate(928,575);c.scale(74,74)
    c.rectangle(-10.64,-7.64,21.28,15.28);c.clip()
    ink('0f1b34');c.paint()
    spot(-3,-4,13,'1a547c',.67);spot(6,4,12,'3c2d7a',.52)
    for i in range(160):
        spot(rng.uniform(-11,11),rng.uniform(-8,8),rng.uniform(.2,2.6),rng.choice(['2891bc','8d6dec','111324']),.058)
    # Individual flamed stone voussoirs follow the great dial.
    for j,(r,b,n) in enumerate([(0,1.68,8),(1.68,3.55,16),(3.55,5.62,24),(5.62,7.32,32),(7.32,9.15,32),(9.15,11.45,32),(11.45,13.6,32)]):
        for i in range(n):
            t=(i+(j%2)*.5)*tau/n
            c.arc(0,0,b,t,t+tau/n);c.arc_negative(0,0,r,t+tau/n,t);c.close_path()
            ink(rng.choice(['8cc1ea','030821','030821']),rng.uniform(.008,.06))
            c.fill_preserve();ink('0a122e',.75);c.set_line_width(.021);c.stroke()
            arc(0,0,b-.034,.016,'5f9cbb',.54,t+.006,t+tau/n-.006)
    # Spandrels. Brass orbits and tiny pearl stars in the corner panels.
    for side in [-1,1]:
        for face in [-1,1]:
            c.save();c.scale(side,face);c.rectangle(0,0,10.6,7.6);c.clip()
            for i,(x,y,r) in enumerate([(5.2,7.15,4.76),(5.2,7.15,4.66),(10.2,7.1,3.58),(10.2,7.1,3.42)]):
                arc(x,y,r,.028 if i%2 else .018,'aa8660',.70)
            c.translate(10.22,7.22)
            for i in range(21):
                t=i*pi/40+pi
                path([polar(t,.08),polar(t,1.6 if i%2 else 2.16)],'b9985c',.036,.62)
            for r in [.87,1.59,2.16,2.28]:arc(0,0,r,.042,'b99150',.85)
            for i in range(1,10):
                x,y=polar(pi+i*pi/20,1.61);dot(x,y,.044,'edb578')
            c.restore()
        for z in [-2.65,2.65]:
            c.save();c.translate(side*8.47,z);sparkle(0,0,.23,'e1b060');dot(0,0,.065,'74dccc');c.restore()
        for x,z in [(10.18,0),(10.18,-5.4),(10.18,5.4),(6.36,7.34),(6.36,-7.34)]:
            spot(x*side,z,2.1,'00a8ea',.36)
        # Crescent disks at the east and west poles.
        dot(8.48*side,0,1.06,'0c1732')
        for r in [1.06,.94]:arc(8.48*side,0,r,.035,'ba8f59')
        dot(8.48*side,0,.64,'af8a55');dot(8.27*side,-.13,.63,'0c1834')
        sparkle(8.23*side,-.11,.26,'5bdccf')
    for r,w,col in [(1.72,.034,'b49161'),(1.58,.014,'97c2b4'),(3.55,.014,'648794'),
                    (5.6,.034,'866f59'),(5.74,.018,'bc966a'),(6.26,.034,'a07b55'),(6.37,.018,'57aaa5')]:
        arc(0,0,r,w,col,.8)
    for j in range(144):
        t=j*tau/144
        path([polar(t,6.19),polar(t,5.82 if not j%6 else 6.03)],'b99568',.046 if not j%6 else .023,.72)
        if j%12==0:
            x,y=polar(t,6);gem(x,y,.17,'856c57');gem(x,y,.087,'57b7bd')
    # Compass rose, kept dark behind the animated stars.
    for i in range(16):
        t=i*tau/16
        r=[5.12,2.94,4.14,2.94][i%4]
        for side in [-1,1]:
            path([polar(t,1),polar(t+side*pi/16,1.34),polar(t,r)],'476783' if side==1 else '21365b',a=.8)
            path([polar(t+side*pi/16,1.34),polar(t,r)],'7096ad',.016,.76)
    dot(0,0,1.06,'112541');arc(0,0,1.05,.03,'9f865d')
    for i in range(8):
        t=i*pi/4
        path([polar(t-.38,.24),polar(t,.87 if i%2==0 else .55),polar(t+.38,.24), (0,0)],'917553')
    dot(0,0,.19,'16445b');gem(0,0,.13,'4ac8cd')
    for i in range(240):
        x=rng.uniform(-10,10);y=rng.uniform(-7,7)
        if i%9:s=rng.uniform(.008,.022);dot(x,y,s,'78b8e7',.8)
        else:sparkle(x,y,.086,'81bcb7')
    for d,s,w in [(.13,'09142b',.40),(.25,'af8d4d',.038),(.16,'1c8f9e',.063),(.006,'efc770',.067)]:
        x=10.5-d;y=7.5-d
        path([(-x,-y),(x,-y),(x,y),(-x,y),(-x,-y)],s,w)
    c.restore()
    out=io.BytesIO();surface.write_to_png(out);out.seek(0)
    img=Image.open(out).convert('RGB').quantize(256,dither=0)
    out=io.BytesIO();img.save(out,'PNG',compress_level=7)
    return out.getvalue()

class Model:
    def __init__(self):
        self.points=[]
        self.indices=[]
        self.normals=[]
        self.uv=[]
    def face(self,points,colour):
        points=list(dict.fromkeys(points))
        a,b,c=points[:3]
        u,v,w=[b[i]-a[i] for i in range(3)]
        x,y,z=[c[i]-a[i] for i in range(3)]
        normal=(v*z-w*y,w*x-u*z,u*y-v*x)
        length=hypot(*normal)
        assert length>1e-10
        start=len(self.points)
        for p in points:
            self.points.append(p)
            self.normals.append(tuple(q/length for q in normal))
            self.uv.append(colour(p) if callable(colour) else ((colour+.5)/32,1836/H))
        for j in range(1,len(points)-1):
            self.indices.extend((start,start+j,start+j+1))
    def save(self,path):
        points,normals=self.points,self.normals
        assert len(points)<=65535
        assert min(p[1] for p in points)==0
        assert max(p[1] for p in points)==5
        assert all(abs(p[0])>10 or abs(p[2])>7 or p[1]<=.008 for p in points)
        views=[];accessors=[];data=bytearray()
        def append(raw):
            views.append(dict(buffer=0,byteOffset=len(data),byteLength=len(raw)))
            data.extend(raw)
            data.extend(bytes(-len(raw)%4))
        for i,items in enumerate([points,normals,self.uv,self.indices]):
            kind=['VEC3','VEC3','VEC2','SCALAR'][i]
            values=items if i==3 else [n for row in items for n in row]
            append(struct.pack('<'+str(len(values))+('H' if i==3 else 'f'),*values))
            accessor=dict(bufferView=i,componentType=5123 if i==3 else 5126,count=len(items),type=kind)
            if i==0:accessor.update(min=list(map(min,zip(*points))),max=list(map(max,zip(*points))))
            accessors.append(accessor)
        append(atlas())
        doc=dict(asset=dict(version='2.0',generator='Parallax Star Keeper'),
          scene=0,scenes=[dict(nodes=[0])],nodes=[dict(mesh=0,name='Meridian observatory')],
          meshes=[dict(primitives=[dict(attributes=dict(POSITION=0,NORMAL=1,TEXCOORD_0=2),indices=3,material=0)])],
          materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0),metallicFactor=.2,roughnessFactor=.95))],
          images=[dict(mimeType='image/png',bufferView=4)],textures=[dict(source=0)],
          accessors=accessors,bufferViews=views,buffers=[dict(byteLength=len(data))])
        meta=json.dumps(doc,separators=(',',':')).encode()
        meta+=b' '*(-len(meta)%4)
        encoded=(struct.pack('<4sIII4s',b'glTF',2,len(meta)+28+len(data),len(meta),b'JSON')+
                 meta+struct.pack('<I4s',len(data),b'BIN\0')+data)
        path.write_bytes(encoded)
        print(len(points),'vertices',len(self.indices)//3,'triangles',len(encoded),'bytes',accessors[0])


m=Model()
def face(verts,colour):m.face(verts,colour)
def floor(x,z,w,h,paint):
    # Eight millimetres above the editor construction plane, below the shadow decals.
    base=.008
    face([(x,base,z),(x,base,z+h),(x+w,base,z+h),(x+w,base,z)],paint)
def deck():
    def sky(p):return ((928+35*p[0])/W,(1504+19*p[2])/H)
    floor(-10.5,-7.5,21,15,lambda p:((928+74*p[0])/W,(575+74*p[2])/H))
    floor(-25,-16,50,8.5,sky)
    floor(-25,7.5,50,8.5,sky)
    for x in [-25,10.5]:floor(x,-7.5,14.5,15,sky)

def cylinder(x,z,profile,n=12,angle=0):
    # Rise in profile order: height, radius, connecting face's paint.
    last=None
    for y,r,col in profile:
        ring=[(x+r*cos(tau*i/n+angle),y,z+r*sin(tau*i/n+angle)) for i in range(n)]
        if last:
            for i in range(n):
                j=(i+1)%n
                face([last[i],ring[i],ring[j],last[j]],col if type(col)==int else col[i%len(col)])
        last=ring

def block(x,y,z,w,h,d,col,turn=0):
    c,s=cos(turn),sin(turn)
    def ring(y):
        return [(x+i*w/2*c-j*d/2*s,y,z+i*w/2*s+j*d/2*c) for i,j in [(-1,-1),(-1,1),(1,1),(1,-1)]]
    top=ring(y+h);low=ring(y)
    face(top,col)
    for i in range(4):face([low[i-1],low[i],top[i],top[i-1]],col)
    face(low[::-1],col)

def hoop(x,y,z,r,thick,tilt,yaw,col=13,n=48):
    def point(t,u):
        a=r+thick*cos(u)
        px,pz,py=a*cos(t),a*sin(t),thick*sin(u)
        yy=cos(tilt)*py+sin(tilt)*pz
        zz=cos(tilt)*pz-sin(tilt)*py
        return x+px*cos(yaw)-zz*sin(yaw),y+yy,z+px*sin(yaw)+zz*cos(yaw)
    for i in range(n):
        a,b=i*tau/n,(i+1)*tau/n
        for j in range(4):
            t,v=(j+.5)*tau/4,(j+1.5)*tau/4
            face([point(a,t),point(a,v),point(b,v),point(b,t)],[col+1,col,col-2,col][j])
def planet(x,y,z,r,n=12):
    # Jewel with a luminous cyan seam on its equator.
    cylinder(x,z,[(y+r*a,r*b,c) for a,b,c in [
        (-1,0,None),(-.74,.72,16),(-.3,.93,[17,17,18]),(0,1,18),
        (.41,.9,[19,19,18]),(.73,.7,[19,20]),(.94,.34,20),(1,0,21)]],n)
def armillary(x,z,side):
    cylinder(x,z,[(0,2.31,None),(.26,2.31,0),(.31,2.29,4),(.37,2.18,1),(.44,2.16,12),
        (.45,1.95,10),(.5,1.89,4),(.54,1.88,1),(.57,1.72,18),(.62,1.65,3),
        (1.15,1.48,[3,2]),(1.3,1.21,10),(1.33,1,14),(1.36,.78,3),
        (1.51,.65,4),(1.58,.54,14),(1.64,.13,20),(1.66,0,21)],24)
    for i in range(16):
        a=tau*i/16
        block(x+1.7*cos(a),.61,z+1.7*sin(a),.48,.075,.18,12 if i%4==0 else 4,a)
    planet(x,2.97,z,.97,18)
    for i,(r,t,a,col) in enumerate([(1.05,.33,.4,20),(1.24,.39,-.93,13),
                                     (1.51,1.31,-.57,12),(1.81,.66,.38,13),(1.94,1.19,1.28,11)]):
        hoop(x,2.97,z,r,.038 if i==0 else .068,t,side*a,col)
    for i in range(6):
        a=tau*i/6
        r=2.15
        cylinder(x+r*cos(a),z+r*sin(a),[(.27,.147,None),(.72,.147,3),(.79,.127,13),(.94,0,21)],6)

def cupola(x,z,scale=1):
    # Copper cap, lantern windows, raised finial at y=5.
    def pos(dx,dz):return x+dx*scale,z+dz*scale
    cylinder(x,z,[(a*scale,b*scale,k) for a,b,k in [
       (0,1.23,None),(.23,1.23,1),(.27,1.21,12),(.29,1,2),(.41,.97,3),
       (.72,.92,3),(.8,.94,11),(.9,1,13),(1,.77,3),(1.29,.68,5),
       (1.34,.81,12),(1.43,.76,10),(1.48,.62,16),(2.16,.62,19),
       (2.25,.84,11),(2.31,.85,13),(2.36,.82,17),
       (2.8,.71,[18,17]),(3.16,.48,[17,18]),(3.37,.19,[19,18]),(3.41,.11,11),
       (3.52,.14,13),(3.65,.05,13),(3.86,.05,12),(4.12,.21,20),
       (4.46,.052,21),(5,0,14)]],12)
    for i in range(8):
        t=i*pi/4
        u,v=pos(.646*cos(t),.646*sin(t))
        block(u,1.36*scale,v,.13*scale,.96*scale,.145*scale,3,t)
        u,v=pos(.896*cos(t),.896*sin(t))
        block(u,.26*scale,v,.246*scale,.49*scale,.23*scale,4,t)
    hoop(x,scale*2.47,z,scale*.817,scale*.03,0,0,13,20)

def parapet(x,z,n,angle):
    c,s=cos(angle),sin(angle)
    def bar(a,d,y,w,depth,h,cid):
        block(x+a*c-d*s,y,z+d*c+a*s,w,h,depth,cid,angle)
    bar(0,0,.001,n,.30,.116,1)
    bar(0,-.126,.112,n,.047,.054,13)
    bar(0,.073,.115,n,.064,.022,18)
    for i in range(n):
        a=i-n/2+.5
        bar(a,0,.118,.83,.135,.058,3)
        bar(a,.015,.172,.61,.057,.014,20)
        bar(a-.5,0,.14,.126,.248,.072,11)
    for side in [-1,1]:
        a=side*.43*n
        u=x+a*c;v=z+a*s
        cylinder(u,v,[(.02,.32,None),(.22,.32,3),(.28,.27,14),
                     (.32,.245,10),(.34,.193,5),(.46,.14,19),(.65,0,21)],8)

def build():
    deck()
    for side in [-1,1]:
        armillary(13.88*side,0,side)
        parapet(10.45*side,0,15,side*pi/2)
        parapet(0,7.45*side,21,pi if side<0 else 0)
        for face in [-1,1]:
            cupola(11.68*side,6.8*face)
            cupola(15.5*side,5.12*face,.63)
            cupola(8.77*side,9.85*face,.62 if face==-1 else .38)
            # Stepped outriggers.
            for i in range(6):
                t=i*.41
                block((11.19+t)*side,0,4.66*face,.39,.65-.08*i,1.15,3 if i%2 else 2)
                block((11.19+t)*side,.65-.08*i,4.66*face,.055,.028,1.15,11)
        for pos in [0,1,-1]:
            x=side*(5.2+pos*1.91)
            cylinder(x,-8.54,[(0,.52,None),(.58,.52,2),(.62,.48,12),(.74,.41,4),(.95,.2,18),(1.33,0,20)],8)
    # Suspended celestial orbits connecting the towers.
    for i,r in enumerate([13.32,13.61,15.43,17.86,17.97]):
        hoop(0,.15,0,r,.033 if i else .074,0,0,[10,12,8,16,18][i],128)
    for i in range(128):
        a=tau*i/128
        r=13.92
        block(r*cos(a),.105,r*sin(a),.48 if i%4==0 else .24,.094,.048,11 if i%2==0 else 4,a)
    m.save(Path(__file__).with_name('meridian.glb'))

if __name__=='__main__':build()
