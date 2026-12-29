"""Bake the original Railrift Hachi materials into one native + browser GLB.

The input is pinned to the reviewed Blender export. This is an asset recipe,
not a general purpose glTF converter. No external image libraries required.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib

EXPECTED = "db67154fc11a3970c70fb1a96fda4c377d22544f7d4c69266b8178582298dc7f"
SIZE, ROWS = 1024, 128


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def display(linear):
    x = min(1, max(0, linear))
    return round(255 * (12.92*x if x <= .0031308 else 1.055*x**(1/2.4) - .055))


def palette_png(source, materials):
    # Keep all 1024 shell scanlines in their original order and filter modes.
    blocks = []
    pos = 8
    while pos < len(source):
        length = int.from_bytes(source[pos:pos+4], "big")
        if source[pos+4:pos+8] == b'IDAT':
            blocks.append(source[pos+8:pos+8+length])
        pos += length+12
    rows = zlib.decompress(b''.join(blocks))
    if len(rows) != SIZE*(SIZE*3+1):
        raise ValueError("Expected the 1024 px RGB8 shell")
    # Six wide swatches for the visor and thrusters. Sample in the center
    # of each swatch for stable mip filtering. Bake the LED emission to RGB.
    strip = bytearray([0])
    for x in range(SIZE):
        material = materials[x*6//SIZE]
        base = material['pbrMetallicRoughness']['baseColorFactor']
        glow = material.get('emissiveFactor', [0, 0, 0])
        strip.extend(display(base[k]+glow[k]) for k in range(3))
    header = struct.pack(">IIBBBBB", SIZE, SIZE+ROWS, 8, 2, 0, 0, 0)
    return (source[:8] + chunk(b'IHDR', header) +
            chunk(b'IDAT', zlib.compress(rows + strip*ROWS, 9)) + chunk(b'IEND', b''))


def bake(raw):
    if hashlib.sha256(raw).hexdigest() != EXPECTED:
        raise ValueError("Use the original polished Railrift Hachi GLB")
    n = struct.unpack_from("<I", raw, 12)[0]
    doc, blob = json.loads(raw[20:20+n]), raw[28+n:]

    def view(index):
        part = doc['bufferViews'][index]
        start = part.get('byteOffset', 0)
        return blob[start:start+part['byteLength']]

    def stream(index):
        return view(doc['accessors'][index]['bufferView'])

    image = palette_png(view(doc['images'][0]['bufferView']), doc['materials'])
    p, normals, uv, indices = [], [], [], []
    count = 0
    for mesh in doc['meshes']:
        for primitive in mesh['primitives']:
            attrs = primitive['attributes']
            points = stream(attrs['POSITION'])
            p.append(points)
            normals.append(stream(attrs['NORMAL']))
            vertices = len(points)//12
            indices.extend(count+i for (i,) in struct.iter_unpack('<H', stream(primitive['indices'])))
            if 'TEXCOORD_0' in attrs:
                uv.extend((u, v*SIZE/(SIZE+ROWS)) for u, v in
                          struct.iter_unpack('<ff', stream(attrs['TEXCOORD_0'])))
            else:
                uv.extend([((primitive['material']+.5)/6, (SIZE+.5*ROWS)/(SIZE+ROWS))]*vertices)
            count += vertices
    p = b''.join(p)
    axes = list(zip(*struct.iter_unpack('<fff', p)))
    data, views = bytearray(), []
    for payload in [p, b''.join(normals), b''.join(struct.pack('<ff', *t) for t in uv),
                    struct.pack('<%dH' % len(indices), *indices), image]:
        views.append(dict(buffer=0, byteOffset=len(data), byteLength=len(payload)))
        data.extend(payload)
        data.extend(bytes(-len(data)%4))
    scene = dict(
        asset=dict(version='2.0', generator='Parallax / Hachi atlas'), scene=0,
        scenes=[dict(nodes=[0])], nodes=[dict(mesh=0, name='Hachi')],
        meshes=[dict(primitives=[dict(attributes=dict(POSITION=0, NORMAL=1, TEXCOORD_0=2),
                                     indices=3, material=0)])],
        materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0),
                                                  metallicFactor=0, roughnessFactor=.75))],
        textures=[dict(source=0)], images=[dict(bufferView=4, mimeType='image/png')],
        buffers=[dict(byteLength=len(data))], bufferViews=views,
        accessors=[
            dict(bufferView=0, componentType=5126, count=count, type='VEC3',
                 min=list(map(min, axes)), max=list(map(max, axes))),
            dict(bufferView=1, componentType=5126, count=count, type='VEC3'),
            dict(bufferView=2, componentType=5126, count=count, type='VEC2'),
            dict(bufferView=3, componentType=5123, count=len(indices), type='SCALAR')])
    header = json.dumps(scene, separators=(',', ':')).encode('utf8')
    header += b' ' * (-len(header)%4)
    return (struct.pack('<4sIII4s', b'glTF', 2, 28+len(header)+len(data), len(header), b'JSON') +
            header + struct.pack('<I4s', len(data), b'BIN\0') + data)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('Usage: python3 -B convert_hachi.py ORIGINAL.glb NEW.glb')
    source, dest = map(Path, sys.argv[1:])
    if source.stat().st_size != 1182496:
        raise SystemExit('Expected the original Railrift Hachi export')
    output = bake(source.read_bytes())
    with dest.open('xb') as f:
        f.write(output)
    print(dest, len(output), hashlib.sha256(output).hexdigest())
