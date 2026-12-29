"""Small, deterministic GLB 2.0 assets for an empty Parallax grid project."""
import json
import math
import struct


# Metres, Y up. Asset order is the initial A–E slot order. The editor uses
# the authored Y extent as the starter placement height after GLB normalization.
SHAPES = (
    ("cube", 1, 1, 1),
    ("wall", 4, 2, 0.25),
    ("pillar", 1, 3, 1),
    ("ramp", 2, 1, 3),
    ("slab", 4, 1, 4),
)


def _faces(name, width, height, depth):
    """Outward winding. The ramp rises from the -Z edge to the +Z edge."""
    x, z = width / 2, depth / 2
    if name == "pillar":
        a = x * (math.sqrt(2) - 1)
        ring = [(-a, -z), (a, -z), (x, -a), (x, a), (a, z), (-a, z), (-x, a), (-x, -a)]
    else:
        ring = [(-x, -z), (x, -z), (x, z), (-x, z)]
    floor = [(u, 0, v) for u, v in ring]
    top = [(u, 0 if name == "ramp" and v < 0 else height, v) for u, v in ring]
    yield floor
    yield top[::-1]
    for i in range(len(ring)):
        # A wedge has two triangular sides and no face at the low edge.
        side = list(dict.fromkeys((floor[i-1], top[i-1], top[i], floor[i])))
        if len(side) >= 3:
            yield side


def _model(name, width, height, depth):
    positions, normals, indices = [], [], []
    for face in _faces(name, width, height, depth):
        a, b, c = face[:3]
        x, y, z = (b[i] - a[i] for i in range(3))
        u, v, w = (c[i] - a[i] for i in range(3))
        n = (y*w - z*v, z*u - x*w, x*v - y*u)
        length = math.hypot(*n)
        first = len(positions) // 3
        for point in face:
            positions.extend(point)
            normals.extend(component / length for component in n)
        for i in range(1, len(face) - 1):
            indices.extend((first, first+i, first+i+1))

    count = len(positions) // 3
    size = len(positions) * 4
    data = struct.pack(f"<{len(positions)*2}f{len(indices)}H", *positions, *normals, *indices)
    doc = {
        "asset": {"version": "2.0", "generator": "Parallax"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": name}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {
            "baseColorFactor": [0.58, 0.62, 0.66, 1], "roughnessFactor": 0.85, "metallicFactor": 0,
        }}],
        "buffers": [{"byteLength": len(data)}],
        "bufferViews": [
            {"buffer": 0, "byteLength": size, "target": 34962},
            {"buffer": 0, "byteOffset": size, "byteLength": size, "target": 34962},
            {"buffer": 0, "byteOffset": 2*size, "byteLength": 2*len(indices), "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": count, "type": "VEC3",
             "min": [-width/2, 0, -depth/2], "max": [width/2, height, depth/2]},
            {"bufferView": 1, "componentType": 5126, "count": count, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5123, "count": len(indices), "type": "SCALAR"},
        ],
    }
    meta = json.dumps(doc, separators=(",", ":")).encode("ascii")
    meta += b" " * (-len(meta) % 4)
    data += bytes(-len(data) % 4)
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + len(data), len(meta), b"JSON")
            + meta + struct.pack("<I4s", len(data), b"BIN\0") + data)


def write_models(folder):
    """Write only inside the SDK's fresh staging area before atomic publication."""
    for shape in SHAPES:
        path = folder / (shape[0] + ".glb")
        with path.open("xb") as target:
            target.write(_model(*shape))
        yield "models/" + path.name
