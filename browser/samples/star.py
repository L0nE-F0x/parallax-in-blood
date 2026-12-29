"""Star Keeper. An original gilded star with a cut turquoise heart.
Run python3 -B star.py to regenerate star.glb beside this script.
The face points +Z and up. One material with embedded sRGB atlas.
"""
from math import cos, hypot, pi, radians, sin, tau
from pathlib import Path
import json
import struct
import zlib

PAINT = [
    '561c22','89301c','bc4413','e75c14','f58112','ffa820','ffca35','ffdc42',
    'ffef69','fff4a7','fff9cf','fffef1','093064','116ba0','05b9ce','43fcf8',
]
def atlas():
    def integer(n):
        return struct.pack('>I', n)
    def chunk(tag, data):
        return integer(len(data)) + tag + data + integer(zlib.crc32(tag + data))
    def tiles(row):
        return b''.join(bytes.fromhex(paint) * 64 for paint in PAINT[row*4:row*4+4])
    scan = b''.join((bytes(1) + tiles(i)) * 64 for i in range(4))
    ihdr = integer(256) * 2 + bytes([8, 2, 0, 0, 0])
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
            + chunk(b'IDAT', zlib.compress(scan, 9)) + chunk(b'IEND', b''))

def lerp(a,b,t):
    return tuple(p+(q-p)*t for p,q in zip(a,b))

def radial(i,n,r):
    t = pi/2+tau*i/n
    return (r*cos(t),r*sin(t))

def contour():
    # Rounded peaks soften the silhouette but preserve the long straight
    # edges of the five arms. The valleys are rounded in the opposite sense.
    corners = [radial(i,10,1 if i%2==0 else .502) for i in range(10)]
    out=[]
    for i,p in enumerate(corners):
        cut = .124 if i%2==0 else .135
        start = lerp(p,corners[i-1],cut)
        end = lerp(p,corners[(i+1)%10],cut)
        for t in (0,.25,.5,.75,1):
            out.append(lerp(lerp(start,p,t),lerp(p,end,t),t))
    return out

class Star:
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
            self.uv.append(((colour%4+.5)/4,(colour//4+.5)/4))
        for j in range(1,len(points)-1):
            self.indices.extend((start,start+j,start+j+1))
    def bands(self,shape,profile,reverse=False):
        last=None
        for r,z,colour in profile:
            current=[(x*r,y*r,z) for x,y in shape]
            if last:
                for i in range(len(last)):
                    j=(i+1)%len(last)
                    p=[last[i],last[j],current[j],current[i]]
                    paint=colour(i) if callable(colour) else colour
                    self.face(p[::-1] if reverse else p,paint)
            last=current
    def save(self,path,angle=50):
        # Tilt the casting toward the high game camera and normalise to
        # 70 cm standing height. Placement may apply another uniform scale.
        a=radians(angle)
        def turn(p):
            x,y,z=p
            return x,y*cos(a)+z*sin(a),z*cos(a)-y*sin(a)
        points=list(map(turn,self.points))
        low=list(map(min,zip(*points)))
        high=list(map(max,zip(*points)))
        unit=.7/(high[1]-low[1])
        offset=[(high[0]+low[0])/2,low[1],(high[2]+low[2])/2]
        points=[tuple((p[j]-offset[j])*unit for j in range(3)) for p in points]
        normals=list(map(turn,self.normals))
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
          scene=0,scenes=[dict(nodes=[0])],nodes=[dict(mesh=0,name='Gilded star')],
          meshes=[dict(primitives=[dict(attributes=dict(POSITION=0,NORMAL=1,TEXCOORD_0=2),indices=3,material=0)])],
          materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0),metallicFactor=.28,roughnessFactor=.36))],
          images=[dict(mimeType='image/png',bufferView=4)],textures=[dict(source=0)],
          accessors=accessors,bufferViews=views,buffers=[dict(byteLength=len(data))])
        meta=json.dumps(doc,separators=(',',':')).encode()
        meta+=b' '*(-len(meta)%4)
        encoded=(struct.pack('<4sIII4s',b'glTF',2,len(meta)+28+len(data),len(meta),b'JSON')+
                 meta+struct.pack('<I4s',len(data),b'BIN\0')+data)
        path.write_bytes(encoded)
        print(len(points),'vertices',len(self.indices)//3,'triangles',len(encoded),'bytes',accessors[0])

def build():
    medal=Star()
    outline=contour()
    # Gold edge and central groove, repeated on both faces of the medal.
    def plane(i):
        return int(((i+3)//5)%2)
    def facet(i):
        return [8,6,5,8,7,5,7,6,5,8][((i+3)//5)%10]
    for side in (1,-1):
        def relief(shape,profile):
            medal.bands(shape,[(r,side*z,c) for r,z,c in profile],reverse=side<0)
        relief(outline,[
          (.97,0,None),(.97,.018,1),(1,.034,4),(1,.11,lambda i:5 if plane(i) else 3),
          (.977,.147,6),(.922,.177,lambda i:10 if plane(i) else 7),
          (.885,.18,9),(.847,.16,4),(.813,.15,2),
          (.778,.169,6),(.731,.185,8),(0,.269,facet)
        ])
        bezel=[radial(i,20,1) for i in range(20)]
        relief(bezel,[
          (.274,.179,None),(.271,.244,1),(.251,.264,3),
          (.228,.271,lambda i:10 if i%5<3 else 8),
          (.204,.272,9),(.19,.257,1),(.18,.263,12)
        ])
        # Ten facets around a teal jewel. Ivory four-point star inset.
        relief([radial(i,10,1) for i in range(10)],[
          (.186,.257,None),(.189,.278,12),
          (.124,.328,lambda i:[15,14,13,12,13,15,14,12,14,15][i]),
          (.097,.344,14),(0,.345,15)
        ])
        relief([radial(i,8,(1 if i%2==0 else .36)) for i in range(8)],[
          (.118,.323,None),(.103,.348,14),(0,.364,11)
        ])
    return medal

if __name__=='__main__':
    build().save(Path(__file__).with_name('star.glb'))
