"""Trees, bushes, hedges, grass, flowers and rocks for the finished games, as GLB files.

Everything is made here from numbers, so the kit holds no file for it. Leaves are small cards with a picture that has
holes. Both players cut them out, let the sun shine through them and thin them out far away. The normals of a crown point
away from its middle, which gives it soft light instead of the glitter of single cards.
"""
from functools import cache
import json
import math
import random
import struct
import zlib

TILE = 256
GOLDEN = math.pi * (3 - math.sqrt(5))
CUBE = [(a, b, c) for a, b, c in ((0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
                                  (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3))]


def unit(v):
    long = math.sqrt(sum(x * x for x in v)) or 1
    return tuple(x / long for x in v)


def cross(a, b):
    return a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0]


def rgb(colour):
    return [int(colour[i:i + 2], 16) for i in (1, 3, 5)]


def png(width, height, raw, channels):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    line = width * channels
    rows = b"".join(b"\0" + bytes(raw[y * line:(y + 1) * line]) for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6 if channels == 4 else 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


class Tile:
    """Light and holes of one picture. The colour comes later, so one drawing serves several greens."""

    def __init__(self):
        self.light, self.holes = bytearray(b"\x80" * TILE * TILE), bytearray(TILE * TILE)

    def leaf(self, x, y, angle, long, wide, light, rib=.16):
        """A pointed leaf from its stalk at x, y. It is brighter along the rib and on one half."""
        ca, sa = math.cos(angle), math.sin(angle)
        ends = [(x, y), (x + ca * long, y + sa * long)]
        x0, x1 = (int(f(e[0] for e in ends) + d) for f, d in ((min, -wide), (max, wide + 1)))
        y0, y1 = (int(f(e[1] for e in ends) + d) for f, d in ((min, -wide), (max, wide + 1)))
        for j in range(max(1, y0), min(TILE - 1, y1)):
            for i in range(max(1, x0), min(TILE - 1, x1)):
                u, v = ((i - x) * ca + (j - y) * sa) / long, (-(i - x) * sa + (j - y) * ca) / wide
                if not 0 < u < 1:
                    continue
                edge = 2.6 * u ** .7 * (1 - u) ** .85 * .62
                if abs(v) < edge:
                    k = light * (.8 + .28 * u + (.07 if v > 0 else -.07) + (rib if abs(v) * wide < 1.3 else 0))
                    at = j * TILE + i
                    self.light[at], self.holes[at] = max(0, min(255, round(k * 170))), 255


@cache
def clump():
    """Broad leaves around a middle, those behind darker."""
    tile, rng = Tile(), random.Random(4)
    for ring, (away, many, light) in enumerate(((.74, 25, .60), (.60, 23, .72), (.45, 19, .86), (.29, 14, 1.0), (.10, 8, 1.12))):
        for n in range(many):
            a = math.tau * (n + .5 * (ring % 2)) / many + rng.uniform(-.2, .2)
            r = TILE / 2 * away * rng.uniform(.84, 1.04)
            tile.leaf(TILE / 2 + math.cos(a) * r, TILE / 2 + math.sin(a) * r, a + rng.uniform(-.55, .55),
                      TILE * rng.uniform(.125, .16), TILE * .05, light * rng.uniform(.88, 1.1))
    return tile


@cache
def spray():
    """A twig of a fir, with its needles pointing outwards. The stalk is at the top of the picture."""
    tile, rng = Tile(), random.Random(9)
    for side, reach, top in ((-1, .46, .08), (1, .46, .08), (-1, .34, .3), (1, .34, .3), (-1, .24, .5), (1, .24, .5), (0, .9, .02)):
        x, y = TILE / 2, TILE * top
        way = math.pi / 2 - side * .82
        long = TILE * reach
        for n in range(int(long / 3.2)):
            t = n * 3.2 / long
            px, py = x + math.cos(way) * long * t, y + math.sin(way) * long * t
            for s in (-1, 1):
                tile.leaf(px, py, way + s * rng.uniform(.5, .85), TILE * .105 * (1.08 - .55 * t), TILE * .013,
                          (.72 + .42 * t) * rng.uniform(.85, 1.12), 0)
    return tile


@cache
def leaves(kind, colours):
    """Four greens side by side in a square, from shade to sun."""
    tile = {"clump": clump, "spray": spray}[kind]()
    side = 2 * TILE
    out = bytearray(side * side * 4)
    for n, colour in enumerate(colours):
        tables = [bytes(max(0, min(255, round(c * (k / 170) ** .9))) for k in range(256)) for c in rgb(colour)]
        parts = [tile.light.translate(table) for table in tables] + [tile.holes]
        for y in range(TILE):
            at = ((n // 2 * TILE + y) * side + n % 2 * TILE) * 4
            for c, part in enumerate(parts):
                out[at + c:at + TILE * 4:4] = part[y * TILE:(y + 1) * TILE]
    return png(side, side, out, 4)


@cache
def shades(colours, grain=0, dark=.34):
    """Narrow columns of colour that darken towards the bottom. grain gives bark and stone some life."""
    wide, tall = 16, 64
    rng, rows = random.Random(3), bytearray()
    width = wide * 4
    for y in range(tall):
        for n in range(4):
            c = rgb(colours[min(n, len(colours) - 1)])
            for _ in range(wide):
                k = 1.04 - dark * (y / (tall - 1)) ** 1.5 + rng.uniform(-grain, grain)
                rows += bytes(max(0, min(255, round(v * k))) for v in c)
    return png(width, tall, rows, 3)


class Mesh:
    def __init__(self, picture, rough=.9):
        self.picture, self.rough = picture, rough
        self.points, self.normals, self.spots, self.faces = [], [], [], []

    def vertex(self, p, n, uv):
        self.points.append(p)
        self.normals.append(unit(n))
        self.spots.append(uv)
        return len(self.points) - 1

    def card(self, middle, right, up, normal, tile, bow=0):
        """A square with a tile of the picture. right and up reach from its middle to its edges, bow bends its edges back."""
        u, v = tile % 2 / 2, tile // 2 / 2
        first = len(self.points)
        for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1)):
            p = tuple(middle[k] + right[k] * a + up[k] * b - (bow * normal[k]) for k in range(3))
            away = tuple(normal[k] + .35 * (right[k] * a + up[k] * b) / (math.hypot(*right) or 1) for k in range(3))
            self.vertex(p, away, (u + (.5 + a * .496) / 2, v + (.5 - b * .496) / 2))
        self.faces += [(first, first + 2, first + 1), (first, first + 3, first + 2)]

    def tube(self, path, sides=7, column=0):
        """A trunk or branch along (point, radius)."""
        rings = []
        for n, (p, r) in enumerate(path):
            a, b = path[max(0, n - 1)][0], path[min(len(path) - 1, n + 1)][0]
            way = unit(tuple(b[k] - a[k] for k in range(3)))
            side = unit(cross(way, (0, 0, 1) if abs(way[2]) < .9 else (1, 0, 0)))
            other = cross(way, side)
            ring = []
            for i in range(sides + 1):
                t = math.tau * i / sides
                n_ = tuple(side[k] * math.cos(t) + other[k] * math.sin(t) for k in range(3))
                ring.append(self.vertex(tuple(p[k] + n_[k] * r for k in range(3)), n_,
                                        ((column + .1 + .8 * i / sides) / 4, 1 - n / max(1, len(path) - 1))))
            rings.append(ring)
        for low, high in zip(rings, rings[1:]):
            for i in range(sides):
                self.faces += [(low[i], low[i + 1], high[i]), (low[i + 1], high[i + 1], high[i])]

    def ball(self, middle, size, column=0, rough=0, seed=1, fine=1, flat=False, lift=0):
        """An uneven ball, for the shade inside a crown and for stones."""
        t = (1 + math.sqrt(5)) / 2
        points = [unit(p) for p in ((-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t),
                                    (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1))]
        faces = [(0,11,5),(0,5,1),(0,1,7),(0,7,10),(0,10,11),(1,5,9),(5,11,4),(11,10,2),(10,7,6),(7,1,8),
                 (3,9,4),(3,4,2),(3,2,6),(3,6,8),(3,8,9),(4,9,5),(2,4,11),(6,2,10),(8,6,7),(9,8,1)]
        for _ in range(fine):
            seen, finer = {}, []

            def half(a, b):
                key = min(a, b), max(a, b)
                if key not in seen:
                    points.append(unit(tuple(points[a][k] + points[b][k] for k in range(3))))
                    seen[key] = len(points) - 1
                return seen[key]
            for a, b, c in faces:
                ab, bc, ca = half(a, b), half(b, c), half(c, a)
                finer += [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
            faces = finer
        rng = random.Random(seed)
        waves = [(unit([rng.uniform(-1, 1) for _ in "xyz"]), rng.uniform(1.6, 4.4), rng.uniform(0, 6)) for _ in range(5)]
        shape = []
        for p in points:
            k = 1 + rough * sum(math.sin(sum(a * b for a, b in zip(p, w)) * f + o) for w, f, o in waves) / 2.4
            foot = 1 + .18 * max(0, -p[1]) if lift else 1
            shape.append(tuple(middle[n] + (max(p[n], -.35) if lift and n == 1 else p[n] * (foot if n != 1 else 1)) * size[n] * k for n in range(3)))
        low, high = (f(p[1] for p in shape) for f in (min, max))

        def spot(p, n):
            # The upper faces of a stone take the second colour, which is moss.
            return (column + (.5 if n[1] < .72 or not lift else 1.5)) / 4, 1 - (p[1] - low) / (high - low)
        if flat:
            for f in faces:
                a, b, c = (shape[i] for i in f)
                n = unit(cross(tuple(b[k] - a[k] for k in range(3)), tuple(c[k] - a[k] for k in range(3))))
                self.faces.append(tuple(self.vertex(shape[i], tuple(.55 * n[k] + .45 * points[i][k] for k in range(3)), spot(shape[i], n)) for i in f))
        else:
            first = len(self.points)
            for p, n in zip(shape, points):
                self.vertex(p, unit(tuple(n[k] / size[k] for k in range(3))), spot(p, n))
            self.faces += [tuple(first + i for i in f) for f in faces]


def glb(name, meshes, solid=()):
    """Meshes to one file. solid lists (low corner, high corner, round), see WORLD.md, "Where a model is solid"."""
    data, views, accessors, primitives, materials, images = bytearray(), [], [], [], [], []

    def view(raw):
        while len(data) % 4:
            data.append(0)
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw)})
        data.extend(raw)
        return len(views) - 1

    def add(raw, count, kind, component, **extra):
        accessors.append({"bufferView": view(raw), "componentType": component, "count": count, "type": kind, **extra})
        return len(accessors) - 1

    for mesh in meshes:
        flat = [[struct.unpack("<f", struct.pack("<f", v))[0] for v in p] for p in mesh.points]
        low, high = ([f(p[k] for p in flat) for k in range(3)] for f in (min, max))
        count = len(flat)
        holes = mesh.picture[25] == 6
        if mesh.picture not in images:
            images.append(mesh.picture)
        primitives.append({"attributes": {
            "POSITION": add(struct.pack(f"<{count*3}f", *(v for p in flat for v in p)), count, "VEC3", 5126, min=low, max=high),
            "NORMAL": add(struct.pack(f"<{count*3}f", *(v for n in mesh.normals for v in n)), count, "VEC3", 5126),
            "TEXCOORD_0": add(struct.pack(f"<{count*2}f", *(v for uv in mesh.spots for v in uv)), count, "VEC2", 5126)},
            "indices": add(struct.pack(f"<{len(mesh.faces)*3}I", *(i for f in mesh.faces for i in f)), len(mesh.faces) * 3, "SCALAR", 5125),
            "material": len(materials)})
        materials.append({"pbrMetallicRoughness": {"baseColorTexture": {"index": images.index(mesh.picture)}, "roughnessFactor": mesh.rough,
                                                   "metallicFactor": 0},
                          **({"alphaMode": "MASK", "alphaCutoff": .4, "doubleSided": True} if holes else {})})
    nodes, shapes = [{"mesh": 0, "name": name}], [{"primitives": primitives}]
    for n, (low, high, round_) in enumerate(solid, 1):
        points = [[(low, high)[i >> k & 1][k] for k in range(3)] for i in range(8)]
        nodes.append({"mesh": n, "name": f"collision{'_round' if round_ else ''}_{n}"})
        shapes.append({"primitives": [{"attributes": {
            "POSITION": add(struct.pack("<24f", *(v for p in points for v in p)), 8, "VEC3", 5126, min=list(low), max=list(high))},
            "indices": add(struct.pack("<36I", *(v for t in CUBE for v in t)), 36, "SCALAR", 5125)}]})
    pictures = [{"bufferView": view(image), "mimeType": "image/png"} for image in images]
    doc = {"asset": {"version": "2.0", "generator": "Parallax greenery"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}],
           "nodes": nodes, "meshes": shapes, "materials": materials, "images": pictures,
           "textures": [{"source": i} for i in range(len(pictures))], "buffers": [{"byteLength": len(data)}],
           "bufferViews": views, "accessors": accessors}
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    data += b"\0" * (-len(data) % 4)
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + len(data), len(meta), b"JSON") + meta
            + struct.pack("<I4s", len(data), b"BIN\0") + data)


# Shade, half shade, light, sun.
GREENS = {
    "summer": ("#2f6b34", "#3f8a3b", "#5aa843", "#86c451"),
    "olive": ("#4a6b2c", "#668a33", "#8aa83d", "#b3c44f"),
    "gold": ("#a8602a", "#c98432", "#e2a63d", "#f3c959"),
    "fir": ("#33582b", "#436f35", "#58873f", "#7ea64b"),
    "hedge": ("#26602f", "#357a38", "#4a963f", "#6db04a"),
}
BARK = ("#6b4a34", "#7a573d", "#5c3f2d", "#8a6a4c")
INSIDE = ("#24482a", "#24482a", "#24482a", "#24482a")


def crown(mesh, blobs, rng, many, size):
    """Cards over the skin of some balls. A card inside another ball is left out, the lower ones lie in the shade."""
    low, high = min(b[0][1] - b[1][1] for b in blobs), max(b[0][1] + b[1][1] for b in blobs)
    middle = [sum(b[0][k] for b in blobs) / len(blobs) for k in range(3)]
    whole = sum(b[1][0] ** 2 for b in blobs)
    for at, half in blobs:
        count = max(8, round(many * half[0] ** 2 / whole))
        for n in range(count):
            y = 1 - 2 * (n + .5) / count
            a, r = GOLDEN * n + rng.uniform(-.3, .3), math.sqrt(1 - y * y)
            d = (r * math.cos(a), y, r * math.sin(a))
            p = tuple(at[k] + d[k] * half[k] * rng.uniform(.86, 1.04) for k in range(3))
            if any(o != at and sum(((p[k] - o[k]) / h[k]) ** 2 for k in range(3)) < .72 for o, h in blobs):
                continue
            face = unit(tuple(d[k] + rng.uniform(-.45, .45) for k in range(3)))
            side = unit(cross(face, (0, 1, 0) if abs(face[1]) < .95 else (1, 0, 0)))
            up, turn = cross(side, face), rng.uniform(0, math.tau)
            s = size * rng.uniform(.82, 1.2)
            right = tuple((side[k] * math.cos(turn) + up[k] * math.sin(turn)) * s for k in range(3))
            over = tuple((up[k] * math.cos(turn) - side[k] * math.sin(turn)) * s for k in range(3))
            soft = tuple(.55 * d[k] + .45 * (p[k] - middle[k]) / max(h[0] for _, h in blobs) + (.25 if k == 1 else 0) for k in range(3))
            sun = (p[1] - low) / (high - low) + .22 * d[1] + rng.uniform(-.16, .16)
            mesh.card(p, right, over, unit(soft), max(0, min(3, int(sun * 4))))


def tree(seed=1, green="summer", cards=300, tall=1.0):
    """A broad tree, 1 m high. One walks below its branches and bumps into the trunk."""
    rng = random.Random(seed)
    bark, dark, leaf = Mesh(shades(BARK, .10)), Mesh(shades(INSIDE)), Mesh(leaves("clump", GREENS[green]), .8)
    lean = rng.uniform(-.05, .05), rng.uniform(-.05, .05)
    fork = (lean[0], .40 * tall, lean[1])
    bark.tube([((0, -.01, 0), .062), ((lean[0] * .15, .035, lean[1] * .15), .040), ((lean[0] * .5, .2, lean[1] * .5), .031), (fork, .026),
               ((lean[0] * 1.2, .62, lean[1] * 1.2), .013)], 8)
    blobs = [((lean[0], .70, lean[1]), (.235, .20, .235))]
    start = rng.uniform(0, math.tau)
    for n in range(4):
        a, r = start + n * math.tau / 4 + rng.uniform(-.35, .35), rng.uniform(.15, .20)
        s = rng.uniform(.135, .175)
        at = (lean[0] + math.cos(a) * r, rng.uniform(.53, .66), lean[1] + math.sin(a) * r)
        blobs.append((at, (s, s * .82, s)))
        bark.tube([((lean[0] * .9, .33 + .03 * n, lean[1] * .9), .018), (tuple(.5 * (fork[k] + at[k]) for k in range(3)), .013), (at, .006)], 5, 1)
    blobs.append(((lean[0] + rng.uniform(-.05, .05), .845, lean[1] + rng.uniform(-.05, .05)), (.135, .115, .135)))
    for at, half in blobs:
        dark.ball(at, tuple(h * .66 for h in half), 0, .1, seed, 1)
    crown(leaf, blobs, rng, cards, .078)
    return glb("Tree", [bark, dark, leaf], [([-.04, 0, -.04], [.04, .5, .04], True)])


def fir(seed=1, green="fir", rows=14):
    """A fir, 1 m high, in rows of hanging twigs."""
    rng = random.Random(seed)
    bark, leaf = Mesh(shades(BARK, .10)), Mesh(leaves("spray", GREENS[green]), .85)
    bark.tube([((0, -.01, 0), .034), ((0, .06, 0), .022), ((0, .55, 0), .012), ((0, .97, 0), .003)], 7, 2)
    for row in range(rows):
        t = row / (rows - 1)
        y, reach = .13 + .80 * t ** .95, .25 * (1 - t) ** .8 + .03
        many = max(4, round(10 * (1 - t) + 4))
        for n in range(many):
            a = math.tau * (n + .5 * (row % 2)) / many + rng.uniform(-.16, .16)
            out, long = (math.cos(a), 0, math.sin(a)), reach * rng.uniform(.88, 1.12)
            fall = .55 + .35 * (1 - t) + rng.uniform(-.08, .08)
            tip = unit((out[0], -fall, out[2]))
            side = (-out[2], 0, out[0])
            wide = max(.04, long * .56)
            middle = tuple((0, y, 0)[k] + tip[k] * long * .55 for k in range(3))
            normal = unit((out[0] * .8, .75, out[2] * .8))
            leaf.card(middle, tuple(s * wide for s in side), tuple(-tip[k] * long * .5 for k in range(3)), normal,
                      max(0, min(3, int(rng.uniform(.5, 1.7) + 2.0 * t))))
    leaf.card((0, .955, 0), (.028, 0, 0), (0, -.05, 0), (0, .6, 1), 3)
    leaf.card((0, .955, 0), (0, 0, .028), (0, -.05, 0), (1, .6, 0), 3)
    return glb("Fir", [bark, leaf], [([-.026, 0, -.026], [.026, .9, .026], True)])


def bush(seed=1, green="summer", cards=90, flowers=None):
    """A round bush, 1 m high, that nobody bumps into."""
    rng = random.Random(seed)
    dark, leaf = Mesh(shades(INSIDE)), Mesh(leaves("clump", GREENS[green]), .8)
    blobs = [((0, .45, 0), (.55, .46, .55)), ((.38, .30, .2), (.36, .32, .36)), ((-.36, .32, -.16), (.38, .34, .38)), ((-.05, .28, .42), (.34, .3, .34))]
    for at, half in blobs:
        dark.ball(at, tuple(h * .78 for h in half), 0, .1, seed, 1)
    crown(leaf, blobs, rng, cards, .20)
    meshes = [dark, leaf]
    if flowers:
        meshes.append(dots(rng, blobs, flowers, 14, .055))
    return glb("Bush", meshes)


def dots(rng, blobs, colour, many, size):
    """Small blossoms on the skin of some balls."""
    mesh = Mesh(shades((colour,)))
    for _ in range(many):
        at, half = rng.choice(blobs)
        d = unit((rng.uniform(-1, 1), rng.uniform(.1, 1), rng.uniform(-1, 1)))
        mesh.ball(tuple(at[k] + d[k] * half[k] * 1.12 for k in range(3)), (size, size * .7, size), 0, 0, 1, 0)
    return mesh


def hedge(wide=2.0, high=1.15, deep=2.0, seed=1, flowers="#ffd9ec", cards=150):
    """A clipped hedge with its real size in metres. Pieces of it stand side by side without a gap."""
    rng = random.Random(seed)
    dark, leaf = Mesh(shades(INSIDE)), Mesh(leaves("clump", GREENS["hedge"]), .8)
    half = wide / 2, high / 2, deep / 2
    inner = [h - .09 for h in half]
    for axis in range(3):
        for sign in (-1, 1):
            n = [0.0, 0.0, 0.0]
            n[axis] = sign
            u, v = (axis + 1) % 3, (axis + 2) % 3
            first = len(dark.points)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0.0, 0.0, 0.0]
                p[axis], p[u], p[v] = sign * inner[axis], a * inner[u], b * inner[v]
                dark.vertex((p[0], p[1] + half[1], p[2]), n, (.125, .5))
            dark.faces += [(first, first + 1, first + 2), (first, first + 2, first + 3)] if sign > 0 else [(first, first + 2, first + 1), (first, first + 3, first + 2)]
    faces = [((0, 1, 0), wide * deep), ((1, 0, 0), high * deep), ((-1, 0, 0), high * deep), ((0, 0, 1), high * wide), ((0, 0, -1), high * wide)]
    area = sum(f[1] for f in faces)
    for n, size in faces:
        many = max(4, round(cards * size / area))
        axis = next(k for k in range(3) if n[k])
        u, v = (k for k in range(3) if k != axis)
        across = max(1, round(math.sqrt(many * half[u] / half[v])))
        down = max(1, round(many / across))
        for i in range(across):
            for j in range(down):
                p = [0.0, 0.0, 0.0]
                p[axis] = n[axis] * (half[axis] - .05 + rng.uniform(-.04, .04))
                p[u] = half[u] * (2 * (i + .5 + rng.uniform(-.3, .3)) / across - 1) * .97
                p[v] = half[v] * (2 * (j + .5 + rng.uniform(-.3, .3)) / down - 1) * .97
                face = unit(tuple(n[k] + rng.uniform(-.5, .5) for k in range(3)))
                side = unit(cross(face, (0, 1, 0) if abs(face[1]) < .9 else (1, 0, 0)))
                up, turn, s = cross(side, face), rng.uniform(0, math.tau), rng.uniform(.15, .21)
                right = tuple((side[k] * math.cos(turn) + up[k] * math.sin(turn)) * s for k in range(3))
                over = tuple((up[k] * math.cos(turn) - side[k] * math.sin(turn)) * s for k in range(3))
                soft = unit(tuple(n[k] + .35 * p[k] / half[k] + (.5 if k == 1 else 0) for k in range(3)))
                sun = .60 + .34 * p[1] / half[1] + rng.uniform(-.2, .2)
                leaf.card((p[0], p[1] + half[1], p[2]), right, over, soft, max(0, min(3, int(sun * 4))))
    meshes = [dark, leaf]
    if flowers:
        mesh = Mesh(shades((flowers,)))
        for _ in range(9):
            mesh.ball((rng.uniform(-half[0], half[0]) * .9, high + rng.uniform(-.01, .05), rng.uniform(-half[2], half[2]) * .9), (.045, .03, .045), 0, 0, 1, 0)
        meshes.append(mesh)
    return glb("Hedge", meshes)


def blades(mesh, rng, many, spread, wide, column=0, bend=.5, low=.55):
    """Thin leaves from one foot, brighter towards the tip, with normals that look up as the ground does."""
    for n in range(many):
        a, away = math.tau * n / many + rng.uniform(-.4, .4), spread * math.sqrt(rng.random())
        foot = math.cos(a) * away, math.sin(a) * away
        tall, lean = rng.uniform(low, 1), bend * rng.uniform(.4, 1)
        out = math.cos(a + rng.uniform(-.7, .7)), math.sin(a + rng.uniform(-.7, .7))
        side = -out[1], out[0]
        last = None
        for t, w in ((0, 1), (.38, .92), (.72, .6), (1, 0)):
            x, z, y = foot[0] + out[0] * lean * t * t * tall, foot[1] + out[1] * lean * t * t * tall, tall * (t - .16 * lean * t * t)
            normal = (out[0] * .25, 1, out[1] * .25)
            spot = (column + .5) / 4, .97 - .94 * t
            now = [mesh.vertex((x + side[0] * wide * w * s, y, z + side[1] * wide * w * s), normal, spot) for s in ((-1, 1) if w else (0,))]
            if last:
                mesh.faces += [(last[0], last[1], now[0])] + ([(last[1], now[1], now[0])] if w else [])
                # Seen from behind too.
                mesh.faces += [(last[0], now[0], last[1])] + ([(last[1], now[0], now[1])] if w else [])
            last = now

def grass(seed=1, colours=("#8fbf4d", "#a2cc58"), many=10, dry=0):
    rng, mesh = random.Random(seed), Mesh(shades((*colours, "#d6c675", "#d6c675"), 0, .12), .85)
    blades(mesh, rng, many, .20, .026, 0, .6)
    blades(mesh, rng, many // 2, .20, .020, 1, .8, .35)
    if dry:
        blades(mesh, rng, dry, .12, .009, 2, .3, .85)
    return glb("Grass", [mesh])


def flower(seed=1, colour="#f4f0ff", middle="#ffcf4a", heads=3, petals=6, size=.13):
    """Some blossoms on thin stalks over a few leaves."""
    rng = random.Random(seed)
    green, bloom = Mesh(shades(("#83b248", "#94c052"), 0, .12), .85), Mesh(shades((colour, middle)), .7)
    blades(green, rng, 5, .10, .024, 0, .7, .3)
    for n in range(heads):
        a = math.tau * n / heads + rng.uniform(-.4, .4)
        r, top = rng.uniform(.06, .2) if heads > 1 else 0, 1 - .22 * n * rng.uniform(.6, 1)
        at = (math.cos(a) * r, top, math.sin(a) * r)
        green.tube([((at[0] * .3, 0, at[2] * .3), .009), (at, .006)], 3, 1)
        tilt = unit((math.cos(a) * .4, 1, math.sin(a) * .4 + .15))
        side = unit(cross(tilt, (0, 0, 1)))
        other = cross(tilt, side)
        hub = bloom.vertex(tuple(at[k] + tilt[k] * .004 for k in range(3)), tilt, (.125, .75))
        for p in range(petals):
            for i, face in ((0, 1), (1, -1)):
                b = math.tau * p / petals
                ring = [bloom.vertex(tuple(at[k] + (side[k] * math.cos(b + d) + other[k] * math.sin(b + d)) * size * w + tilt[k] * lift for k in range(3)), tilt, (.125, v))
                        for d, w, lift, v in ((-2.2 / petals, .72, .03, .3), (0, 1, .045, .05), (2.2 / petals, .72, .03, .3))]
                bloom.faces += [(hub, ring[1], ring[0]), (hub, ring[2], ring[1])] if face > 0 else [(hub, ring[0], ring[1]), (hub, ring[1], ring[2])]
        bloom.ball(tuple(at[k] + tilt[k] * .02 for k in range(3)), (size * .3, size * .22, size * .3), 1, 0, 1, 0)
    return glb("Flower", [green, bloom])


def reed(seed=1):
    rng, mesh = random.Random(seed), Mesh(shades(("#6f9142", "#84a34a", "#6b4428", "#6b4428")), .85)
    blades(mesh, rng, 9, .16, .016, 0, .35, .6)
    for n in range(3):
        a = math.tau * n / 3 + .4
        x, z, y = math.cos(a) * .09, math.sin(a) * .09, rng.uniform(.8, .95)
        mesh.tube([((x, 0, z), .007), ((x * 1.3, y, z * 1.3), .005)], 3, 1)
        mesh.tube([((x * 1.3, y - .15, z * 1.3), .004), ((x * 1.3, y - .13, z * 1.3), .02), ((x * 1.3, y - .02, z * 1.3), .02), ((x * 1.3, y, z * 1.3), .004)], 6, 2)
    return glb("Reed", [mesh])


def fern(seed=1, green="summer"):
    """Long leaves in a ring, each a twig of the picture."""
    rng, leaf = random.Random(seed), Mesh(leaves("spray", GREENS[green]), .85)
    for n in range(8):
        a = math.tau * n / 8 + rng.uniform(-.2, .2)
        out, long = (math.cos(a), 0, math.sin(a)), rng.uniform(.8, 1.05)
        rise = rng.uniform(.5, .8)
        tip = unit((out[0], rise, out[2]))
        side = (-out[2] * .3, 0, out[0] * .3)
        leaf.card(tuple(tip[k] * long * .5 for k in range(3)), side, tuple(-tip[k] * long * .5 for k in range(3)), unit((out[0] * .3, 1, out[2] * .3)), 1 + n % 3)
    return glb("Fern", [leaf])


def rock(seed=1, colour="#8d8f92", moss="#7d9a4c"):
    """A stone with moss on its upper side, 1 m high."""
    mesh = Mesh(shades((colour, moss), .05), .95)
    mesh.ball((0, .20, 0), (.80, .78, .66), 0, .24, seed, 2, True, 1)
    if seed % 2:
        mesh.ball((.72, .08, .30), (.36, .36, .32), 0, .24, seed + 5, 1, True, 1)
    return glb("Rock", [mesh], [([-.6, 0, -.5], [.6, .85, .5], True)])


def menhir(seed=4, colour="#9a9a98", moss="#7d9a4c"):
    """A stone that somebody set up long ago, 1 m high."""
    mesh = Mesh(shades((colour, moss), .05), .95)
    mesh.ball((0, .42, 0), (.20, .60, .13), 0, .13, seed, 2, True, 1)
    return glb("Stone", [mesh], [([-.17, 0, -.11], [.17, .95, .11], False)])


def tall(raw):
    """The height of a model of this file in metres."""
    doc = json.loads(raw[20:20 + struct.unpack_from("<I", raw, 12)[0]])
    spans = [doc["accessors"][p["attributes"]["POSITION"]] for p in doc["meshes"][0]["primitives"]]
    return max(s["max"][1] for s in spans) - min(s["min"][1] for s in spans)
