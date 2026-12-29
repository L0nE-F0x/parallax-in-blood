"""A large test world: villages, roads, lakes, orchards and forest on a flat plain.

Everything follows from the seed. The buildings come from the bundled Forge.
The trees and rocks are small meshes written here.
"""
import json
import math
import os
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import zlib

if __package__:
    from . import regions as rg
else:
    import regions as rg

HOUSE, HALL, LAMP, TOWER, BEACON, PINE, OAK, ROCK = range(8)
MODELS = ("cottage", "chandlery", "lamp", "lookout", "beacon", "pine", "oak", "rock")


CUBE = [(a, b, c) for a, b, c in ((0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
                                  (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3))]


def glb(name, parts, solid=()):
    """Untextured triangles by colour. Both hosts turn plain materials into a palette.

    solid lists collision shapes as (low corner, high corner, round). Nobody draws them, see WORLD.md.
    """
    data, views, accessors, primitives, materials = bytearray(), [], [], [], []

    def add(raw, count, kind, component, extra=None):
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw)})
        data.extend(raw)
        accessors.append({"bufferView": len(views) - 1, "componentType": component, "count": count, "type": kind,
                          **(extra or {})})
        return len(accessors) - 1

    for color, triangles in parts:
        points = [p for t in triangles for p in t[0]]
        normals = [n for t in triangles for n in t[1]]
        count = len(points)
        low, high = ([f(p[k] for p in points) for k in range(3)] for f in (min, max))
        primitives.append({"attributes": {
            "POSITION": add(struct.pack(f"<{count*3}f", *(v for p in points for v in p)), count, "VEC3", 5126,
                            {"min": low, "max": high}),
            "NORMAL": add(struct.pack(f"<{count*3}f", *(v for n in normals for v in n)), count, "VEC3", 5126)},
            "indices": add(struct.pack(f"<{count}I", *range(count)), count, "SCALAR", 5125),
            "material": len(materials)})
        materials.append({"pbrMetallicRoughness": {
            "baseColorFactor": [*color, 1], "roughnessFactor": 0.95, "metallicFactor": 0}})
    nodes, meshes = [{"mesh": 0, "name": name}], [{"primitives": primitives}]
    for n, (low, high, round_) in enumerate(solid, 1):
        points = [[(low, high)[i >> k & 1][k] for k in range(3)] for i in range(8)]
        nodes.append({"mesh": n, "name": f"collision{'_round' if round_ else ''}_{n}"})
        meshes.append({"primitives": [{"attributes": {
            "POSITION": add(struct.pack("<24f", *(v for p in points for v in p)), 8, "VEC3", 5126, {"min": low, "max": high})},
            "indices": add(struct.pack("<36I", *(v for t in CUBE for v in t)), 36, "SCALAR", 5125)}]})
    doc = {"asset": {"version": "2.0", "generator": "Parallax regions"}, "scene": 0,
           "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes, "materials": materials,
           "buffers": [{"byteLength": len(data)}], "bufferViews": views, "accessors": accessors}
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + len(data), len(meta), b"JSON") + meta
            + struct.pack("<I4s", len(data), b"BIN\0") + data)


def unit(v):
    length = math.sqrt(sum(x * x for x in v)) or 1
    return tuple(x / length for x in v)


def flat(a, b, c):
    u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
    n = unit((u[1]*v[2] - u[2]*v[1], u[2]*v[0] - u[0]*v[2], u[0]*v[1] - u[1]*v[0]))
    return (a, b, c), (n, n, n)


def cone(rng, y0, y1, r0, r1, sides, rough=0.0, droop=0.0):
    ring = [(math.tau * i / sides, 1 + rng.uniform(-rough, rough)) for i in range(sides)]
    low = [(r0*k*math.cos(a), y0 - droop*(i % 2), r0*k*math.sin(a)) for i, (a, k) in enumerate(ring)]
    high = [(r1*math.cos(a), y1, r1*math.sin(a)) for a, _ in ring]
    for i in range(sides):
        j = (i + 1) % sides
        yield flat(low[i], high[i], low[j])
        if r1 > 0:
            yield flat(low[j], high[i], high[j])
        yield flat((0, y0 + droop, 0), low[i], low[j])


def blob(rng, center, radius, rough, squash=1.0, smooth=True):
    t = (1 + math.sqrt(5)) / 2
    points = [unit(p) for p in ((-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t),
                                (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1))]
    faces = [(0,11,5),(0,5,1),(0,1,7),(0,7,10),(0,10,11),(1,5,9),(5,11,4),(11,10,2),(10,7,6),(7,1,8),
             (3,9,4),(3,4,2),(3,2,6),(3,6,8),(3,8,9),(4,9,5),(2,4,11),(6,2,10),(8,6,7),(9,8,1)]
    bump = {}

    def place(p):
        key = tuple(round(v, 6) for v in p)
        k = bump.setdefault(key, 1 + rng.uniform(-rough, rough))
        return tuple(center[i] + p[i] * radius * k * (squash if i == 1 else 1) for i in range(3))

    for a, b, c in faces:
        a, b, c = points[a], points[b], points[c]
        ab, bc, ca = (unit([x + y for x, y in zip(*pair)]) for pair in ((a, b), (b, c), (c, a)))
        for tri in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)):
            corners = tuple(map(place, tri))
            yield (corners, tri) if smooth else flat(*corners)


def nature(seed):
    rng = random.Random(seed)
    bark = (0.085, 0.052, 0.034)
    pine = [(bark, list(cone(rng, 0, 0.30, 0.030, 0.022, 6)))]
    for color, y0, y1, r in (((0.018, 0.070, 0.040), 0.13, 0.52, 0.245), ((0.026, 0.092, 0.048), 0.36, 0.76, 0.185),
                             ((0.040, 0.120, 0.058), 0.60, 1.0, 0.120)):
        pine.append((color, list(cone(rng, y0, y1, r, 0, 10, 0.10, 0.035))))
    oak = [(bark, list(cone(rng, 0, 0.46, 0.045, 0.030, 6)))]
    for color, center, radius in (((0.052, 0.125, 0.030), (0, 0.68, 0), 0.30),
                                  ((0.070, 0.155, 0.036), (0.20, 0.56, 0.07), 0.20),
                                  ((0.043, 0.105, 0.028), (-0.18, 0.60, -0.10), 0.21)):
        oak.append((color, list(blob(rng, center, radius, 0.09, 0.92))))
    rock = [((0.150, 0.150, 0.158), list(blob(rng, (0, 0.40, 0), 0.62, 0.17, 0.80, False)))]
    # One walks below the branches and bumps into the trunk.
    return {"pine": glb("pine", pine, [([-.03, 0, -.03], [.03, .9, .03], True)]),
            "oak": glb("oak", oak, [([-.045, 0, -.045], [.045, .6, .045], True)]), "rock": glb("rock", rock)}


class Noise:
    def __init__(self, rng, cell):
        self.cell, self.seed = cell, rng.randrange(1 << 30)

    def corner(self, x, z):
        h = (x * 374761393 + z * 668265263 + self.seed * 1274126177) & 0xffffffff
        h = ((h ^ h >> 13) * 1103515245) & 0xffffffff
        return (h ^ h >> 16 & 0xffff) / 0xffffffff

    def at(self, x, z):
        x, z = x / self.cell, z / self.cell
        i, j = math.floor(x), math.floor(z)
        u, v = x - i, z - j
        u, v = u*u*(3 - 2*u), v*v*(3 - 2*v)
        a, b = self.corner(i, j), self.corner(i + 1, j)
        c, d = self.corner(i, j + 1), self.corner(i + 1, j + 1)
        return (a + (b - a)*u) * (1 - v) + (c + (d - c)*u) * v


class Land:
    def __init__(self, side, seed, dense=False, versions=1):
        self.side, self.rng, self.dense = side, random.Random(seed), dense
        self.versions, self.count = versions, 0
        self.first = max(rg.FIRST, -(side // 2))
        self.low = self.first * rg.SIZE - rg.HALF
        self.extent = side * rg.SIZE
        self.cells, self.taken = {}, {}
        self.woods, self.wild, self.meadow = Noise(self.rng, 420), Noise(self.rng, 95), Noise(self.rng, 260)
        scale = (side / 32) ** 2
        self.lakes, self.villages, self.roads, self.fields = [], [], [], []
        # The middle stays dry, since a project starts at the origin.
        for _ in range(max(1, round(11 * scale))):
            r = self.rng.uniform(70, 190)
            p = self.spot(lambda x, z: math.hypot(x, z) > r + 230 and all(
                math.hypot(x - l[0], z - l[1]) > r + l[2] + 160 for l in self.lakes), r + 40)
            if p:
                self.lakes.append((*p, r, [self.rng.uniform(-0.09, 0.09) for _ in range(6)], self.rng.uniform(0, 6)))
        self.villages.append((0, 0, 0.35))
        for _ in range(max(1, round(26 * scale))):
            p = self.spot(lambda x, z: self.water(x, z) < -130 and all(
                math.hypot(x - v[0], z - v[1]) > 470 for v in self.villages), 170)
            if p:
                self.villages.append((*p, self.rng.uniform(0, math.pi)))
        self.link()

    def spot(self, fits, margin):
        for _ in range(300):
            x, z = (round(self.rng.uniform(self.low + margin, self.low + self.extent - margin)) for _ in "xz")
            if fits(x, z):
                return x, z
        return None

    def water(self, x, z):
        """Metres inside the nearest lake, negative on land."""
        best = -1e9
        for lx, lz, r, wobble, phase in self.lakes:
            d = math.hypot(x - lx, z - lz)
            if d < r * 1.7 + 60:
                a = math.atan2(z - lz, x - lx)
                edge = r * (1 + sum(w * math.sin((k + 2) * a + phase * k) for k, w in enumerate(wobble)))
                best = max(best, edge - d)
            else:
                best = max(best, r - d)
        return best

    def link(self):
        for i, (x, z, turn) in enumerate(self.villages):
            half = 105
            self.roads.append([(x - math.cos(turn)*half, z - math.sin(turn)*half),
                               (x + math.cos(turn)*half, z + math.sin(turn)*half)])
            near = sorted(range(len(self.villages)), key=lambda j: math.hypot(self.villages[j][0]-x, self.villages[j][1]-z))
            for j in near[1:4]:
                if j < i and i in sorted(range(len(self.villages)), key=lambda k: math.hypot(
                        self.villages[k][0]-self.villages[j][0], self.villages[k][1]-self.villages[j][1]))[1:4]:
                    continue
                u, v, _ = self.villages[j]
                length = math.hypot(u - x, v - z)
                for bend in (self.rng.uniform(-0.2, 0.2), 0.45, -0.45):
                    mx, mz = (x + u)/2 - (v - z)*bend, (z + v)/2 + (u - x)*bend
                    steps = max(8, int(length / 8))
                    path = [((1-t)**2*x + 2*t*(1-t)*mx + t*t*u, (1-t)**2*z + 2*t*(1-t)*mz + t*t*v)
                            for t in (k / steps for k in range(steps + 1))]
                    if all(self.water(*p) < -14 and self.inside(*p, 30) for p in path):
                        self.roads.append(path)
                        break
        self.near_road = {}
        for path in self.roads:
            for (a, b), (c, d) in zip(path, path[1:]):
                steps = max(1, int(math.hypot(c - a, d - b) / 3))
                for k in range(steps + 1):
                    p = a + (c - a)*k/steps, b + (d - b)*k/steps
                    self.near_road.setdefault((int(p[0] // 32), int(p[1] // 32)), []).append(p)

    def road(self, x, z):
        """Metres to the middle of the nearest road, up to 32."""
        i, j, best = int(x // 32), int(z // 32), 32 * 32
        for a in range(i - 1, i + 2):
            for b in range(j - 1, j + 2):
                for u, v in self.near_road.get((a, b), ()):
                    best = min(best, (u - x)**2 + (v - z)**2)
        return math.sqrt(best)

    def inside(self, x, z, margin=0):
        return all(self.low + margin <= v < self.low + self.extent - margin for v in (x, z))

    def put(self, x, z, height, yaw, slot, room, group=None):
        x, z = round(x, 2), round(z, 2)
        if not self.inside(x, z, 6):
            return False
        i, j = int(x // 16), int(z // 16)
        for a in range(i - 1, i + 2):
            for b in range(j - 1, j + 2):
                for u, v, r in self.taken.get((a, b), ()):
                    if (u - x)**2 + (v - z)**2 < (r + room)**2:
                        return False
        x, z = round(x * 100), round(z * 100)
        key = rg.region_of(x), rg.region_of(z)
        items = self.cells.setdefault(key, [])
        if len(items) >= rg.PER_REGION:
            return False
        self.taken.setdefault((i, j), []).append((x / 100, z / 100, room))
        # Every base model has as many versions, one after the other.
        self.count += 1
        items.append({"id": rg.FIRST_ID + self.count, "slot": slot + len(MODELS) * (self.count * 7919 % self.versions),
                      "x": x - key[0]*rg.SIZE*100, "y": 0, "z": z - key[1]*rg.SIZE*100, "height": round(height * 100),
                      "yaw": round(yaw * 10) % 3600, "pitch": 0, "roll": 0, "flags": 1, **({"group": group} if group else {})})
        return True

    def build(self):
        rng = self.rng
        for n, (x, z, turn) in enumerate(self.villages):
            along, across = (math.cos(turn), math.sin(turn)), (-math.sin(turn), math.cos(turn))

            def at(a, b):
                return x + along[0]*a + across[0]*b, z + along[1]*a + across[1]*b

            for side in (-1, 1):
                facing = math.degrees(math.atan2(-across[0]*side, -across[1]*side))
                a = -100 + rng.uniform(0, 8)
                while a < 100:
                    hall = rng.random() < 0.28
                    self.put(*at(a, side*rng.uniform(13, 16)), 8 if hall else rng.choice((6, 7, 7)), facing + rng.uniform(-4, 4),
                             HALL if hall else HOUSE, 7, "Village")
                    if rng.random() < 0.55:
                        self.put(*at(a + rng.uniform(-6, 6), side*rng.uniform(27, 40)), rng.uniform(6, 10),
                                 rng.randrange(360), OAK, 4)
                    a += rng.uniform(17, 23)
                for k in range(-4, 5):
                    self.put(*at(k*24 + side*6, side*6), 4, facing + 180, LAMP, 1.5, "Village")
            self.put(*at(118 * rng.choice((-1, 1)), rng.uniform(-24, 24)), rng.randint(13, 16), rng.randrange(360), TOWER, 7)
            # Orchards in rows beside the village.
            for _ in range(rng.randint(1, 3)):
                a, b, side = rng.uniform(-80, 80), rng.uniform(70, 125), rng.choice((-1, 1))
                w, d = rng.randint(3, 6), rng.randint(3, 5)
                corners = [at(a + i*13, side*(b + j*13)) for i in (-0.8, w - 0.2) for j in (-0.8, d - 0.2)]
                if all(self.water(*p) < -10 and self.road(*p) > 9 for p in corners):
                    self.fields.append((at(a + (w-1)*6.5, side*(b + (d-1)*6.5)), along, (w*6.5 + 3, d*6.5 + 3)))
                    for i in range(w):
                        for j in range(d):
                            self.put(*at(a + i*13, side*(b + j*13)), 5, rng.randrange(360), OAK, 3, "Orchard")
        for lx, lz, r, *_ in self.lakes:
            a = rng.uniform(0, math.tau)
            for step in range(60):
                p = lx + math.cos(a)*(r*0.6 + step*4), lz + math.sin(a)*(r*0.6 + step*4)
                if self.water(*p) < -9:
                    self.put(*p, rng.randint(22, 30), rng.randrange(360), BEACON, 9)
                    break
            for _ in range(int(r / 2.4)):
                a, d = rng.uniform(0, math.tau), r * rng.uniform(0.7, 1.5)
                p = lx + math.cos(a)*d, lz + math.sin(a)*d
                if -9 < self.water(*p) < 2 and self.road(*p) > 7:
                    self.put(*p, rng.randint(1, 3), rng.randrange(360), ROCK, 2)
        # Forest and open country. A jittered grid keeps trunks apart.
        step = 6 if self.dense else 10
        spots = [(x, z) for x in range(self.low + 5, self.low + self.extent, step)
                 for z in range(self.low + 5, self.low + self.extent, step)]
        rng.shuffle(spots)
        for x, z in spots:
            x, z = x + rng.uniform(-4, 4), z + rng.uniform(-4, 4)
            density = max(0.97, self.forest(x, z)) if self.dense else self.forest(x, z)
            if rng.random() > density or self.water(x, z) > -5 or self.road(x, z) < 8:
                continue
            kind = rng.random()
            if density < 0.12:
                slot = OAK if kind < 0.6 else ROCK if kind < 0.85 else PINE
            else:
                slot = PINE if kind < 0.80 else OAK if kind < 0.95 else ROCK
            height = {PINE: rng.uniform(8, 17), OAK: rng.uniform(7, 12), ROCK: rng.uniform(0.6, 3)}[slot]
            self.put(x, z, height, rng.randrange(360), slot, 2.4)

    def forest(self, x, z):
        if any((x - v[0])**2 + (z - v[1])**2 < 150**2 for v in self.villages):
            return 0.03
        n = self.woods.at(x, z)*0.72 + self.wild.at(x, z)*0.28
        return 0.065 + 0.85 * min(1, max(0, (n - 0.44) * 5.5))

    def ground(self, pixels=1024):
        """Distance to roads and shores, meadow tone and forest floor, 8 bits each."""
        step = self.extent / pixels
        road, tone, water, floor = (bytearray(pixels * pixels) for _ in range(4))
        for j in range(pixels):
            z = self.low + (j + 0.5) * step
            for i in range(pixels):
                x, at = self.low + (i + 0.5) * step, j * pixels + i
                road[at] = round(255 * (1 - self.road(x, z) / 32))
                water[at] = round(min(1, max(0, 0.5 + self.water(x, z) / 64)) * 255)
        coarse = 4
        for j in range(0, pixels, coarse):
            for i in range(0, pixels, coarse):
                x, z = self.low + (i + 2)*step, self.low + (j + 2)*step
                t = round(255 * (0.75*self.meadow.at(x, z) + 0.25*self.wild.at(z, x)))
                f = round(255 * min(1, self.forest(x, z)))
                for k in range(coarse):
                    at = (j + k) * pixels + i
                    tone[at:at + coarse] = bytes((t,)) * coarse
                    floor[at:at + coarse] = bytes((f,)) * coarse
        out = bytearray(pixels * pixels * 4)
        out[0::4], out[1::4], out[2::4], out[3::4] = road, tone, water, floor
        return png(pixels, bytes(out))


def png(side, rgba):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    # The "up" filter makes smooth fields compress well.
    rows, previous = bytearray(), bytes(side * 4)
    for j in range(side):
        line = rgba[j*side*4:(j + 1)*side*4]
        rows += b"\2" + bytes((a - b) & 255 for a, b in zip(line, previous))
        previous = line
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def surround(sdk, root, side=32, seed=7, dense=False, models=8):
    """Lay a generated world around the first scene of a project. Its models come after those of the project.

    Nothing grows within 4 m of what the scene has.
    """
    rg.check(8 <= models <= rg.SLOTS and models % 8 == 0, "Choose 8 to 512 models, in steps of 8.")
    rg.check(2 <= side <= 64 and side % 2 == 0, "Choose an even side from 2 to 64 regions.")
    forge = sdk / "bin" / ("forge.exe" if os.name == "nt" else "forge")
    rg.check(forge.is_file() and not forge.is_symlink(), "A generated world needs the native Forge. Build bin/forge first.")
    doc = json.loads((root / "parallax.json").read_text())
    first = sum(k in doc for k in rg.pm.KEYS)
    rg.check(first + models <= rg.SLOTS, f"A project has room for {rg.SLOTS} models.")
    land = Land(side, seed, dense, models // 8)
    # generate() comes without any models, and so without a scene to look at.
    for item in rg.pm.Project(root).scene.instances if first else ():
        land.taken.setdefault((item["x"] // 16, item["z"] // 16), []).append((item["x"], item["z"], 4))
    land.build()
    for n in range(models):
        name, version = MODELS[n % 8], n // 8
        if n % 8 == 0:
            wild = nature(seed + version)
        path = f"models/{name}{version or ''}.glb"
        rg.check(not (root / path).exists(), f"The project already has {path}.")
        doc[rg.pm.KEYS[first + n]] = path
        if name in wild:
            (root / path).write_bytes(wild[name])
        else:
            subprocess.run([forge, root / path, "--kind", name, "--seed", str(seed + n)],
                           check=True, timeout=20, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    (root / "parallax.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    world = rg.Regions(root)
    world.folder.mkdir()
    for key, items in land.cells.items():
        for item in items:
            item["slot"] += first
        (world.folder / rg.filename(key)).write_bytes(rg.Region(items).encode())
    (world.folder / rg.GROUND).write_bytes(land.ground(min(1024, side * 32)))
    world.rebuild()
    return {"seed": seed, "villages": len(land.villages), "lakes": len(land.lakes), **world.describe()}


def generate(sdk, out, side=32, seed=7, dense=False, models=8):
    """Write a complete grid project with side * side squares. dense fills nearly every square."""
    out = Path(out).absolute()
    rg.check(not out.exists(), "Choose an unused folder.")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".regions-") as temp:
        root = Path(temp) / "world"
        subprocess.run([sys.executable, "-I", "-B", sdk / "tools/px.py", "new", root, "--name", "wideland",
                        "--world", "grid"], check=True, stdout=subprocess.DEVNULL)
        doc = json.loads((root / "parallax.json").read_text())
        for key in [k for k in doc if k in rg.pm.KEYS]:
            (root / doc.pop(key)).unlink()
        (root / "parallax.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
        result = surround(sdk, root, side, seed, dense, models)
        root.rename(out)
    return {"project": str(out), **result}
