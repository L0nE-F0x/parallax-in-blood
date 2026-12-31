"""What a reader found in a model file, and the GLB that both players read.

The readers of tools/intake_*.py fill a Found. `build` turns it into a GLB. Things that stand still become one mesh with
one part for each material, however many objects the file had. Skeletons and clips keep their nodes.
"""
from array import array
from dataclasses import dataclass, field
from math import cos, hypot, isfinite, pi, sin, sqrt

if __package__:
    from . import adopt_glb, pictures
else:
    import adopt_glb
    import pictures

check = adopt_glb.check
CORNERS = 3000000       # The readers of the players take a million triangles and vertices of a prop,
VERTICES = 1000000
SKINNED = 262144        # and this many vertices of a character.
MATERIALS = 16
STILL = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)


@dataclass
class Material:
    name: str = ""
    colour: tuple = (1.0, 1.0, 1.0, 1.0)      # linear
    rough: float = 0.8                        # Dull, for a file that says nothing. A shine nobody asked for looks wrong.
    metal: float = 0.0
    glow: tuple = (0.0, 0.0, 0.0)
    maps: dict = field(default_factory=dict)  # role of tools/pictures.py: bytes
    names: dict = field(default_factory=dict)  # role: file name
    directx: bool = False
    place: tuple = ()                         # scale u, scale v, offset u, offset v



ROUGH = ("rough", "gloss", "orm", "rma", "mra", "gltf", "unity", "hdrp")


def dull(materials):
    """What to say about the names of materials whose file does not tell how rough they are."""
    if not materials:
        return []
    rest = f" and {len(materials) - 6} more" if len(materials) > 6 else ""
    return [f"No roughness in the file for {', '.join(materials[:6])}{rest}, set to 0.8. Put a roughness picture on it: import the picture with replace_model and how.material."]


@dataclass
class Part:
    p: array
    i: array
    n: array = None
    uv: array = None                          # v grows downwards, as in glTF
    c: array = None                           # RGBA, linear
    material: int = -1
    j: array = None
    w: array = None


@dataclass
class Thing:
    name: str = ""
    parent: int = -1
    t: tuple = (0.0, 0.0, 0.0)
    q: tuple = (0.0, 0.0, 0.0, 1.0)
    s: tuple = (1.0, 1.0, 1.0)
    parts: list = field(default_factory=list)
    skinned: bool = False


@dataclass
class Found:
    format: str = ""
    program: str = ""
    metres: float = 0                         # of one unit. 0 when the file does not say.
    materials: list = field(default_factory=list)
    things: list = field(default_factory=list)
    joints: list = field(default_factory=list)   # (thing, inverse bind matrix by columns)
    clips: list = field(default_factory=list)    # (name, [(thing, path, times, values)])
    notes: list = field(default_factory=list)
    lost: list = field(default_factory=list)     # Sentences about what did not come in, and what to do


# ---- Numbers -------------------------------------------------------------------

def times(a, b):
    return tuple(a[r] * b[c] + a[4 + r] * b[c + 1] + a[8 + r] * b[c + 2] + a[12 + r] * b[c + 3] for c in (0, 4, 8, 12) for r in range(4))


def matrix(t, q, s):
    x, y, z, w = q
    return ((1 - 2 * (y * y + z * z)) * s[0], 2 * (x * y + z * w) * s[0], 2 * (x * z - y * w) * s[0], 0.0,
            2 * (x * y - z * w) * s[1], (1 - 2 * (x * x + z * z)) * s[1], 2 * (y * z + x * w) * s[1], 0.0,
            2 * (x * z + y * w) * s[2], 2 * (y * z - x * w) * s[2], (1 - 2 * (x * x + y * y)) * s[2], 0.0, *map(float, t), 1.0)


def determinant(m):
    return (m[0] * (m[5] * m[10] - m[9] * m[6]) - m[4] * (m[1] * m[10] - m[9] * m[2]) + m[8] * (m[1] * m[6] - m[5] * m[2]))


def inverse(m):
    """Of a matrix without perspective."""
    d = determinant(m)
    check(isfinite(d) and abs(d) > 1e-30, "An object of the model has no size in one direction. Apply its scale and export it again.")
    a = ((m[5] * m[10] - m[9] * m[6]) / d, (m[9] * m[2] - m[1] * m[10]) / d, (m[1] * m[6] - m[5] * m[2]) / d,
         (m[8] * m[6] - m[4] * m[10]) / d, (m[0] * m[10] - m[8] * m[2]) / d, (m[4] * m[2] - m[0] * m[6]) / d,
         (m[4] * m[9] - m[8] * m[5]) / d, (m[8] * m[1] - m[0] * m[9]) / d, (m[0] * m[5] - m[4] * m[1]) / d)
    x, y, z = m[12:15]
    return (*a[0:3], 0.0, *a[3:6], 0.0, *a[6:9], 0.0,
            -(a[0] * x + a[3] * y + a[6] * z), -(a[1] * x + a[4] * y + a[7] * z), -(a[2] * x + a[5] * y + a[8] * z), 1.0)


def worlds(things):
    out = []
    for i, thing in enumerate(things):
        check(thing.parent < i, "The objects of the model are not in order.")
        own = matrix(thing.t, thing.q, thing.s)
        out.append(own if thing.parent < 0 else times(out[thing.parent], own))
    return out


def linear(v):
    v = min(max(float(v), 0.0), 1.0)
    return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4


def moved(part, m):
    """The part where it stands. A mirrored one keeps its outside outside."""
    p, out = part.p, array("f", bytes(4 * len(part.p)))
    for k in range(3):
        a, b, c, d = m[k], m[4 + k], m[8 + k], m[12 + k]
        out[k::3] = array("f", [a * x + b * y + c * z + d for x, y, z in zip(p[0::3], p[1::3], p[2::3])])
    d, n, i = determinant(m), part.n, part.i
    if n is not None:
        co = (m[5] * m[10] - m[9] * m[6], m[8] * m[6] - m[4] * m[10], m[4] * m[9] - m[8] * m[5],
              m[9] * m[2] - m[1] * m[10], m[0] * m[10] - m[8] * m[2], m[8] * m[1] - m[0] * m[9],
              m[1] * m[6] - m[5] * m[2], m[4] * m[2] - m[0] * m[6], m[0] * m[5] - m[4] * m[1])
        side, done = -1 if d < 0 else 1, array("f")
        for x, y, z in zip(n[0::3], n[1::3], n[2::3]):
            a, b, c = co[0] * x + co[3] * y + co[6] * z, co[1] * x + co[4] * y + co[7] * z, co[2] * x + co[5] * y + co[8] * z
            size = side * hypot(a, b, c) or 1.0
            done.extend((a / size, b / size, c / size))
        n = done
    if d < 0:
        i = array("I", i)
        i[1::3], i[2::3] = part.i[2::3], part.i[1::3]
    return Part(out, i, n, part.uv, part.c, part.material, part.j, part.w)


# ---- Surfaces ------------------------------------------------------------------

def triangles(points, corners):
    """Cut a face with more than three corners into triangles, also one that bends inwards. Gives places in `corners`."""
    count = len(corners)
    if count == 3:
        return ((0, 1, 2),)
    ring = [points[v * 3:v * 3 + 3] for v in corners]
    nx = ny = nz = 0.0
    for k in range(count):
        (ax, ay, az), (bx, by, bz) = ring[k], ring[(k + 1) % count]
        nx += (ay - by) * (az + bz)
        ny += (az - bz) * (ax + bx)
        nz += (ax - bx) * (ay + by)
    # Look along the largest side of the normal, so that the face is flat.
    if abs(nx) >= abs(ny) and abs(nx) >= abs(nz):
        flat, side = [(v[1], v[2]) for v in ring], nx
    elif abs(ny) >= abs(nz):
        flat, side = [(v[2], v[0]) for v in ring], ny
    else:
        flat, side = [(v[0], v[1]) for v in ring], nz

    def turn(a, b, c):
        return ((flat[b][0] - flat[a][0]) * (flat[c][1] - flat[a][1]) - (flat[b][1] - flat[a][1]) * (flat[c][0] - flat[a][0])) * (1 if side >= 0 else -1)
    if count == 4:
        return ((0, 1, 2), (0, 2, 3)) if turn(0, 1, 2) >= 0 and turn(0, 2, 3) >= 0 else ((1, 2, 3), (1, 3, 0))
    if all(turn(0, k, k + 1) >= 0 for k in range(1, count - 1)) and all(turn(k - 1, k, (k + 1) % count) >= 0 for k in range(1, count)):
        return tuple((0, k, k + 1) for k in range(1, count - 1))
    left, out = list(range(count)), []
    while len(left) > 3 and count <= 512:
        for k in range(len(left)):
            a, b, c = left[k - 1], left[k], left[(k + 1) % len(left)]
            if turn(a, b, c) <= 0:
                continue
            if any(turn(a, b, o) >= 0 and turn(b, c, o) >= 0 and turn(c, a, o) >= 0 for o in left if o not in (a, b, c) and flat[o] not in (flat[a], flat[b], flat[c])):
                continue
            out.append((a, b, c))
            del left[k]
            break
        else:
            break
    return tuple(out) + tuple((left[0], left[k], left[k + 1]) for k in range(1, len(left) - 1))


def with_normals(part, angle=40):
    """Give a part normals: round where neighbouring faces turn by less than `angle` degrees, sharp elsewhere."""
    p, i, near = part.p, part.i, cos(angle * pi / 180)
    raw, spots, weld = p.tobytes(), {}, array("I")
    for k in range(0, len(raw), 12):
        weld.append(spots.setdefault(raw[k:k + 12], len(spots)))
    around, faces, units = [[] for _ in range(len(spots))], [], []
    for f in range(0, len(i) - 2, 3):
        a, b, c = i[f] * 3, i[f + 1] * 3, i[f + 2] * 3
        ax, ay, az = p[a], p[a + 1], p[a + 2]
        ux, uy, uz, vx, vy, vz = p[b] - ax, p[b + 1] - ay, p[b + 2] - az, p[c] - ax, p[c + 1] - ay, p[c + 2] - az
        x, y, z = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        size = hypot(x, y, z)
        units.append((x / size, y / size, z / size) if size > 1e-30 else None)
        faces.append((x, y, z))
        for v in i[f:f + 3]:
            around[weld[v]].append(f // 3)
    whole = [None] * len(spots)
    for v, ring in enumerate(around):
        first = next((units[f] for f in ring if units[f]), None)
        if first and all(units[f] is None or units[f][0] * first[0] + units[f][1] * first[1] + units[f][2] * first[2] > cos(angle * pi / 360) for f in ring):
            whole[v] = tuple(map(sum, zip(*(faces[f] for f in ring))))
    made, order, normals, corners = {}, array("I"), array("f"), array("I")
    for k, v in enumerate(i):
        spot, own = weld[v], units[k // 3]
        total = whole[spot]
        if total is None:
            if own is None:
                total = next((faces[f] for f in around[spot] if units[f]), (0, 1, 0))
            else:
                x = y = z = 0.0
                for f in around[spot]:
                    u = units[f]
                    if u and u[0] * own[0] + u[1] * own[1] + u[2] * own[2] > near:
                        x, y, z = x + faces[f][0], y + faces[f][1], z + faces[f][2]
                total = x, y, z
        size = hypot(*total)
        normal = tuple(round(a / size, 4) for a in total) if size > 1e-30 else own or (0.0, 1.0, 0.0)
        key = v, normal
        at = made.get(key)
        if at is None:
            at = made[key] = len(order)
            order.append(v)
            normals.extend(normal)
        corners.append(at)

    def pick(values, lanes):
        return None if values is None else array(values.typecode, [x for v in order for x in values[v * lanes:v * lanes + lanes]])
    return Part(pick(p, 3), corners, normals, pick(part.uv, 2), pick(part.c, 4), part.material, pick(part.j, 4), pick(part.w, 4))


def box_order(p, i, size):
    """Which point each new point repeats, its texture coordinates and the triangles, seen straight along the main direction of each face."""
    made, order, uv, corners = {}, array("I"), array("f"), array("I")
    for f in range(0, len(i) - 2, 3):
        three = i[f:f + 3]
        a, b, c = (p[v * 3:v * 3 + 3] for v in three)
        n = adopt_glb.cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)])
        way = max(range(3), key=lambda k: abs(n[k]))
        side = way + (3 if n[way] < 0 else 0)
        for v in three:
            at = made.get((v, side))
            if at is None:
                at = made[v, side] = len(order)
                order.append(v)
                x, y, z = p[v * 3:v * 3 + 3]
                uv.extend({0: (-z / size, -y / size), 3: (z / size, -y / size), 1: (x / size, z / size), 4: (x / size, -z / size),
                           2: (x / size, -y / size), 5: (-x / size, -y / size)}[side])
            corners.append(at)
    return order, uv, corners


def together(parts):
    """Parts of one material as one."""
    if len(parts) == 1:
        return parts[0]
    out = Part(array("f"), array("I"), array("f"), array("f") if any(x.uv for x in parts) else None,
               array("f") if any(x.c for x in parts) else None, parts[0].material)
    for part in parts:
        base, count = len(out.p) // 3, len(part.p) // 3
        out.i.extend(part.i if not base else [v + base for v in part.i])
        out.p.extend(part.p)
        out.n.extend(part.n)
        if out.uv is not None:
            out.uv.extend(part.uv if part.uv else array("f", bytes(8 * count)))
        if out.c is not None:
            out.c.extend(part.c if part.c else array("f", [1.0]) * (4 * count))
    return out


# ---- The GLB -------------------------------------------------------------------

def blank():
    glb = adopt_glb.Glb.__new__(adopt_glb.Glb)
    glb.doc, glb.bin, glb.new = {"asset": {"version": "2.0", "generator": "Parallax import"}, "scene": 0, "scenes": [{"nodes": [0]}],
                                 "nodes": [], "meshes": []}, memoryview(b""), {}
    return glb


class Painter:
    """Writes materials and holds each picture once."""

    def __init__(self, glb, shop):
        self.glb, self.shop, self.textures, self.done, self.shown = glb, shop, {}, {}, []

    def texture(self, data, mime):
        if data not in self.textures:
            doc = self.glb.doc
            doc.setdefault("images", []).append({"mimeType": mime, "bufferView": self.glb.add_view(data)})
            doc.setdefault("textures", []).append({"source": len(doc["images"]) - 1})
            self.textures[data] = len(doc["textures"]) - 1
        return self.textures[data]

    def baked(self, material):
        key = (material.directx, *sorted((role, id(data)) for role, data in material.maps.items()))
        if key not in self.done:
            self.done[key] = pictures.surface(self.shop, material.maps, material.directx,
                                              lambda role: material.names.get(role) or pictures.CALLED.get(role, role))
        return self.done[key]

    def write(self, material):
        slots, used, have = self.baked(material) if material.maps else ({}, [], {"rough": False, "metal": False, "ao": False})
        surface = {"roughnessFactor": 1.0 if have["rough"] else min(max(material.rough, 0.0), 1.0),
                   "metallicFactor": 1.0 if have["metal"] else 0.0 if have["rough"] or have["ao"] else min(max(material.metal, 0.0), 1.0)}
        out = {"name": material.name[:80], "pbrMetallicRoughness": surface}
        if "base" in slots:
            surface["baseColorTexture"] = {"index": self.texture(*slots["base"])}
            # Through a hole one sees the other sides from behind. Without this only the desktop player draws them.
            if slots["base"][1] == "image/png" and self.shop.put(slots["base"][0])[1]["alpha"]:
                out["doubleSided"] = True
        elif min(material.colour[:3]) < 1:
            surface["baseColorFactor"] = [*(min(max(v, 0.0), 1.0) for v in material.colour[:3]), 1.0]
        if "orm" in slots:
            surface["metallicRoughnessTexture"] = {"index": self.texture(*slots["orm"])}
            if have["ao"]:
                out["occlusionTexture"] = dict(surface["metallicRoughnessTexture"])
        if "normal" in slots:
            out["normalTexture"] = {"index": self.texture(*slots["normal"])}
        if "glow" in slots:
            out["emissiveTexture"] = {"index": self.texture(*slots["glow"])}
            out["emissiveFactor"] = [1.0, 1.0, 1.0]
        elif max(material.glow) > 0:
            out["emissiveFactor"] = [min(max(v, 0.0), 1.0) for v in material.glow]
        if material.place and slots:
            wide, high, u, v = material.place
            move = {"KHR_texture_transform": {"scale": [wide, high], "offset": [u, v]}}
            for info in adopt_glb.pictures_in(out):
                info["extensions"] = move
        self.shown.append({"name": material.name[:80] or "without a name", **({"maps": [pictures.CALLED[r] for r in used]} if used else {})})
        return out


def write_mesh(glb, parts, name):
    rows = []
    for part in parts:
        own = {"POSITION": glb.add_accessor(part.p, "VEC3"), "NORMAL": glb.add_accessor(part.n, "VEC3")}
        if part.uv is not None:
            own["TEXCOORD_0"] = glb.add_accessor(part.uv, "VEC2")
        if part.c is not None:
            own["COLOR_0"] = glb.add_accessor(part.c, "VEC4")
        if part.j is not None:
            own["JOINTS_0"], own["WEIGHTS_0"] = glb.add_accessor(part.j, "VEC4"), glb.add_accessor(part.w, "VEC4")
        rows.append({"attributes": own, "indices": glb.add_accessor(part.i, "SCALAR"), **({"material": part.material} if part.material >= 0 else {})})
    glb.doc["meshes"].append({"name": name[:80], "primitives": rows})
    return len(glb.doc["meshes"]) - 1


def fewer_materials(found, parts, shop):
    """Props have at most 16 materials. Plain colours can share one: they move into the vertices."""
    used = sorted({x.material for x in parts})
    if len(used) <= MATERIALS:
        return
    count = {m: sum(len(x.i) for x in parts if x.material == m) for m in used}
    drawn = sorted((m for m in used if m >= 0 and found.materials[m].maps), key=lambda m: -count[m])
    few = drawn[MATERIALS - 2:]
    for m in few:
        # The mean colour stands for the picture of a small material.
        own = found.materials[m]
        if "base" in own.maps:
            own.colour = (*(linear(v) for v in shop.put(own.maps["base"])[1]["mean"][:3]), 1.0)
        own.maps = {}
    if few:
        found.lost.append(f"The pictures of {len(few)} small materials ({', '.join(found.materials[m].name[:24] for m in few[:3])}): a model has at most "
                          f"{MATERIALS}. They show one colour. Join materials in your 3D program to keep them.")
    plain = [m for m in used if m not in drawn[:MATERIALS - 2]]
    homes = {}
    for metal in (False, True):
        group = [m for m in plain if (m >= 0 and found.materials[m].metal > .5) == metal]
        if group:
            whole = sum(count[m] for m in group)
            rough = sum((found.materials[m].rough if m >= 0 else .8) * count[m] for m in group) / whole
            found.materials.append(Material("Colours", rough=rough, metal=float(metal)))
            homes.update(dict.fromkeys(group, len(found.materials) - 1))
    for part in parts:
        if part.material in homes:
            colour = (*found.materials[part.material].colour[:3], 1.0) if part.material >= 0 else (1.0, 1.0, 1.0, 1.0)
            if part.c is None:
                part.c = array("f", colour) * (len(part.p) // 3)
            else:
                for k in range(3):
                    part.c[k::4] = array("f", [v * colour[k] for v in part.c[k::4]])
            part.uv, part.material = None, homes[part.material]
    found.notes.append(f"{len(plain)} materials of one colour share one now.")


def extent(points):
    return [(min(points[k::3]), max(points[k::3])) for k in range(3)]


def build(found, shop, name):
    """(GLB, facts for the answer). Notes and losses stay in `found`."""
    things, place = found.things, worlds(found.things)
    corners = sum(len(p.i) for t in things for p in t.parts)
    vertices = sum(len(p.p) for t in things for p in t.parts) // 3
    moving = bool(found.joints or found.clips)
    check(corners or found.clips, "This file holds no surface and no movement. Check what your program exported.")
    check(corners <= CORNERS and vertices <= VERTICES,
          f"The model has {corners // 3:,} triangles and {vertices:,} vertices. The most is 1,000,000 of each. Reduce it first, in Blender with the modifier Decimate.")
    for thing in things:
        bare = [x for x in thing.parts if x.n is None]
        if bare:
            thing.parts = [with_normals(x) if x.n is None else x for x in thing.parts]
            if (told := "Faces without normals got them: round up to 40 degrees, sharp above.") not in found.notes:
                found.notes.append(told)
    glb, box, metres = blank(), None, found.metres or 1.0
    painter = Painter(glb, shop)
    if not moving:
        drawn, solid = [], []
        for i, thing in enumerate(things):
            spot = [moved(x, place[i]) for x in thing.parts if len(x.i)]
            (solid if thing.name.lower().startswith("collision") else drawn).extend((thing.name, x) for x in spot)
        check(drawn, "This file holds only collision shapes. Export the visible model with them.")
        parts = [x for _, x in drawn]
        fewer_materials(found, parts, shop)
        groups = {}
        for part in parts:
            groups.setdefault(part.material, []).append(part)
        parts = [together(group) for group in groups.values()]
        order = [part.material for part in parts]
        for n, part in enumerate(parts):
            part.material = n if order[n] >= 0 else -1
        names = [found.materials[m] if m >= 0 else None for m in order]
        if any(names):
            glb.doc["materials"] = [painter.write(m or Material("Plain")) for m in names]
            for n, part in enumerate(parts):
                part.material = n
        glb.doc["nodes"].append({"name": name, "mesh": write_mesh(glb, parts, name), "children": list(range(1, 1 + len(solid[:48])))})
        if not solid:
            del glb.doc["nodes"][0]["children"]
        for title, part in solid[:48]:
            part.material = -1
            glb.doc["nodes"].append({"name": title[:80], "mesh": write_mesh(glb, [part], title)})
        box = [extent(part.p) for part in parts]
        if solid:
            found.notes.append(f"{len(solid)} collision shape{'s' if len(solid) > 1 else ''} came along. Nobody sees them, and large worlds use them.")
    else:
        check(vertices <= SKINNED, f"The character has {vertices:,} vertices. The most is {SKINNED:,}. Reduce it first, in Blender with the modifier Decimate.")
        used = sorted({x.material for t in things for x in t.parts if x.material >= 0})
        if used:
            glb.doc["materials"] = [painter.write(found.materials[m]) for m in used]
        if found.joints:
            inverse_at = glb.add_accessor(array("f", [v for _, m in found.joints for v in m]), "MAT4")
            glb.doc["skins"] = [{"joints": [i for i, _ in found.joints], "inverseBindMatrices": inverse_at}]
        roots, box, pull = [], [], [times(place[i], m) for i, m in found.joints]
        for i, thing in enumerate(things):
            node = {"name": thing.name[:80]}
            for key, value, rest in (("translation", thing.t, (0, 0, 0)), ("rotation", thing.q, (0, 0, 0, 1)), ("scale", thing.s, (1, 1, 1))):
                if tuple(value) != rest:
                    node[key] = [float(v) for v in value]
            glb.doc["nodes"].append(node)
            if thing.parent < 0:
                roots.append(i)
            else:
                glb.doc["nodes"][thing.parent].setdefault("children", []).append(i)
            parts = [x for x in thing.parts if len(x.i)]
            if parts:
                for part in parts:
                    part.material = used.index(part.material) if part.material >= 0 else -1
                    if thing.skinned:
                        spots = array("f")
                        for v in range(0, len(part.p) // 3):
                            m, (x, y, z) = pull[part.j[v * 4]], part.p[v * 3:v * 3 + 3]
                            spots.extend((m[0] * x + m[4] * y + m[8] * z + m[12], m[1] * x + m[5] * y + m[9] * z + m[13], m[2] * x + m[6] * y + m[10] * z + m[14]))
                        box.append(extent(spots))
                    else:
                        box.append(extent(moved(part, place[i]).p))
                node["mesh"] = write_mesh(glb, parts, thing.name)
                if thing.skinned:
                    node["skin"] = 0
        glb.doc["scenes"] = [{"nodes": roots}]
        if not glb.doc["meshes"]:
            del glb.doc["meshes"]
        for title, tracks in found.clips:
            clip, clocks = {"name": title[:80], "samplers": [], "channels": []}, {}
            for thing, path, when, values in tracks:
                key = when.tobytes()
                if key not in clocks:
                    clocks[key] = glb.add_accessor(when, "SCALAR")
                    glb.doc["accessors"][clocks[key]].update(min=[when[0]], max=[when[-1]])
                clip["samplers"].append({"input": clocks[key], "output": glb.add_accessor(values, "VEC4" if path == "rotation" else "VEC3"), "interpolation": "LINEAR"})
                clip["channels"].append({"sampler": len(clip["samplers"]) - 1, "target": {"node": thing, "path": path}})
            glb.doc.setdefault("animations", []).append(clip)
    facts = {"triangles": corners // 3}
    if box:
        low, high = [min(b[k][0] for b in box) for k in range(3)], [max(b[k][1] for b in box) for k in range(3)]
        size = [b - a for a, b in zip(low, high)]
        check(all(isfinite(v) and v < 1e12 for v in size), "The model has points at infinity. Export it again.")
        check(size[1] > 1e-9 * max(size) or moving, "The model is flat and lies on the ground, so it has no height. Turn it upright, or give up=z or up=y to turn it here, or add thickness.")
        # The players know a model by its height. An author needs the real size to place it.
        facts["size_m" if found.metres else "size_units"] = [round(v * metres, 4) for v in size]
    facts["materials"] = painter.shown
    if found.joints:
        facts["bones"] = len({i for i, _ in found.joints})
    if found.clips:
        facts["clips"] = [title for title, _ in found.clips][:40]
    found.notes += shop.notes
    return glb.pack() if moving or corners else None, facts


# ---- A GLB with too many pieces -------------------------------------------------

def join_pieces(glb):
    """A still GLB with more nodes, parts or materials than the players take, as one mesh. Runs inside adopt_glb.adopt."""
    if glb.list("skins") or glb.list("animations") or not glb.list("meshes"):
        return []
    nodes, meshes, materials = glb.list("nodes"), glb.list("meshes"), glb.list("materials")
    scenes = glb.list("scenes")
    place = adopt_glb.standing(glb) if scenes else {}
    drawn = [i for i in place if "mesh" in nodes[i]]
    parts = [(i, part) for i in drawn for part in meshes[nodes[i]["mesh"]]["primitives"]]
    used = {part.get("material") for _, part in parts}

    def deep(i, above=0):
        return max([above] + [deep(k, above + 1) for k in nodes[i].get("children", [])]) if above < 40 else above
    roots = scenes[glb.doc.get("scene", 0)].get("nodes", []) if scenes else []
    if len(place) <= 64 and len(parts) <= 64 and len(used) <= MATERIALS and all(len(m["primitives"]) <= 32 for m in meshes) and max(map(deep, roots), default=0) <= 16:
        return []
    solid = set()
    todo = [(i, False) for i in roots]
    while todo:
        i, inside = todo.pop()
        inside = inside or str(nodes[i].get("name", "")).lower().startswith("collision")
        if inside:
            solid.add(i)
        todo += [(k, inside) for k in nodes[i].get("children", [])]
    visible = {part.get("material") for i, part in parts if i not in solid}
    count = {}
    for i, part in parts:
        if i not in solid:
            count[part.get("material")] = count.get(part.get("material"), 0) + glb.list("accessors")[part["indices"]]["count"]
    check(sum(count.values()) <= CORNERS, f"The model has {sum(count.values()) // 3:,} triangles. The most is 1,000,000. Reduce it first, in Blender with the modifier Decimate.")
    said, told, homes = [], [], {}
    if len(visible) > MATERIALS:
        with_picture = sorted((m for m in visible if m is not None and any(True for _ in adopt_glb.pictures_in(materials[m]))), key=lambda m: -count[m])
        few = with_picture[MATERIALS - 2:]
        if few:
            told.append(f"Left out: the pictures of {len(few)} small materials, because a model has at most {MATERIALS}. Join materials in your 3D program to keep them.")
        plain = [m for m in visible if m not in with_picture[:MATERIALS - 2]]
        for metal in (0.0, 1.0):
            group = [m for m in plain if ((materials[m].get("pbrMetallicRoughness", {}).get("metallicFactor", 1.0) > .5) if m is not None else False) == bool(metal)]
            if group:
                rough = sum((materials[m].get("pbrMetallicRoughness", {}).get("roughnessFactor", 1.0) if m is not None else .8) * count[m] for m in group) / sum(count[m] for m in group)
                materials.append({"name": "Colours", "pbrMetallicRoughness": {"metallicFactor": metal, "roughnessFactor": rough}})
                homes.update(dict.fromkeys(group, len(materials) - 1))
        said.append(f"{len(plain)} materials of one colour share one now.")
    groups, shapes = {}, []
    for i, part in parts:
        row, own = part["attributes"], part.get("material")
        one = Part(glb.values(row["POSITION"])[0], array("I", glb.values(part["indices"])[0]), glb.values(row["NORMAL"])[0],
                   glb.values(row["TEXCOORD_0"])[0] if "TEXCOORD_0" in row else None, None, -1 if own is None else own)
        check(max(one.i) < len(one.p) // 3, "A triangle uses a missing vertex.")
        if i in solid:
            shapes.append((str(nodes[i].get("name", ""))[:60], moved(one, place[i])))
            continue
        if own in homes:
            colour = materials[own].get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])[:3] if own is not None else [1, 1, 1]
            one.c, one.uv, one.material = array("f", [*colour, 1.0]) * (len(one.p) // 3), None, homes[own]
        groups.setdefault(one.material, []).append(moved(one, place[i]))
    check(groups, "The model has nothing that anybody sees.")
    pieces = len(parts) - len(shapes)
    glb.doc.update(meshes=[], nodes=[], scenes=[{"nodes": [0]}], scene=0)
    glb.doc["nodes"].append({"name": "Model", "mesh": write_mesh(glb, [together(g) for g in groups.values()], "Model")})
    for title, part in shapes[:48]:
        part.material = -1
        title = title if title.lower().startswith("collision") else "collision_" + title
        glb.doc["nodes"].append({"name": title, "mesh": write_mesh(glb, [part], title)})
    if len(shapes):
        glb.doc["nodes"][0]["children"] = list(range(1, len(glb.doc["nodes"])))
    if homes:
        adopt_glb.adopt_colours(glb)
    return [f"{pieces} parts are now one mesh, which players draw faster.", *said, *told]
