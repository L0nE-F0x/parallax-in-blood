"""The land of the finished game "valley": a valley between wooded hills, with a brook, a village and a beacon.

The heights are one function of the place, height() below. Paths, woods and meadows follow from the same few lists, so a
light that moves takes its clearing along. Plants come from tools/greenery.py and houses from the bundled Forge.
Everything is the same on every run.
"""
import json
import math
import os
import random
import subprocess

if __package__:
    from . import greenery, model_kit, region_world as rw, regions as rg
else:
    import greenery
    import model_kit
    import region_world as rw
    import regions as rg

SIDE = 8                      # squares of 128 m
START, VILLAGE, BRIDGE, BEACON = (3, 186), (0, 146), (8, 43), (0, -236)
# Where the six lights are: in the village, at the pond, under the old tree, between the stones, in the glade, on the ridge.
LIGHTS = ((-15, 139), (50, 62), (-45, 8), (44, -74), (-30, -126), (50, -178))
FIRES = ((15, 26), (-22, -114))
BROOK = ((-62, 37), (-44, 42), (-26, 37), (-8, 42), (8, 43), (26, 47), (44, 42), (62, 46))
PATHS = (((3, 200), (2, 176), (-3, 158), (2, 132), (6, 100), (3, 70), (8, 50), (8, 36), (4, 10), (14, -22), (28, -52), (44, -74)),
         ((3, 74), (22, 72), (40, 68), (50, 62)), ((6, 18), (-12, 12), (-28, 12), (-45, 8)),
         ((28, -52), (12, -80), (-10, -100), (-30, -126)), ((-30, -126), (-14, -152), (20, -164), (50, -178)),
         ((50, -178), (46, -206), (24, -224), (0, -225)))
HOUSES = (("cottage", -19, 158, 112), ("cottage", -27, 143, 82), ("chandlery", 21, 158, 248), ("cottage", 24, 142, 275),
          ("cottage", -18, 124, 48), ("cottage", 19, 125, 312))


def ease(t):
    t = min(max(t, 0), 1)
    return t * t * (3 - 2 * t)


def curve(points, step=2):
    """A smooth line through points, with a point about every step metres."""
    out = []
    for n in range(len(points) - 1):
        a, b, c, d = (points[min(max(k, 0), len(points) - 1)] for k in range(n - 1, n + 3))
        many = max(1, round(math.dist(b, c) / step))
        for i in range(many):
            t = i / many
            out.append(tuple(.5 * (2*b[k] + (c[k] - a[k])*t + (2*a[k] - 5*b[k] + 4*c[k] - d[k])*t*t + (3*b[k] - a[k] - 3*c[k] + d[k])*t**3) for k in (0, 1)))
    return [*out, tuple(points[-1])]


class Near:
    """The nearest point of some lines, up to 32 m away."""

    def __init__(self, lines):
        self.cells = {}
        for line in lines:
            for n, p in enumerate(line):
                self.cells.setdefault((int(p[0] // 32), int(p[1] // 32)), []).append((*p, n / max(1, len(line) - 1)))

    def at(self, x, z):
        i, k, best, along = int(x // 32), int(z // 32), 32.0 ** 2, 0
        for a in (i - 1, i, i + 1):
            for b in (k - 1, k, k + 1):
                for u, v, t in self.cells.get((a, b), ()):
                    away = (u - x) ** 2 + (v - z) ** 2
                    if away < best:
                        best, along = away, t
        return math.sqrt(best), along


class Valley(rw.Land):
    """Takes the squares and the ground picture of the large world, with a plan of its own."""

    def __init__(self, seed=5):
        self.side, self.rng, self.versions, self.count = SIDE, random.Random(seed), 1, 0
        self.first = -(SIDE // 2)
        self.low, self.extent = self.first * rg.SIZE - rg.HALF, SIDE * rg.SIZE
        self.cells, self.taken, self.share = {}, {}, 1
        self.meadow, self.wild, self.broad, self.fine = (rw.Noise(self.rng, size) for size in (150, 60, 105, 34))
        self.paths, self.brook = Near([curve(p) for p in PATHS]), Near([curve(BROOK)])
        # Level places: x, z, radius, height above the land around them.
        self.level = [(*VILLAGE, 34, 0), *((*p, 6, 0) for p in LIGHTS), *((*p, 6, 0) for p in FIRES), (*BEACON, 12, 0)]
        self.floors = [self.rough(x, z) for x, z, *_ in self.level]

    def water(self, x, z):
        return -100.0             # Its brook is a stream of the scene, not a lake of the picture.

    def road(self, x, z):
        """A footpath is narrower than the roads that the ground picture knows."""
        return min(32, self.paths.at(x, z)[0] + 2.1)

    def rough(self, x, z):
        aside = abs(x - 14 * math.sin(z / 70))
        wall = ease((aside - 58) / 165)
        high = 50 * wall * (.62 + .76 * self.broad.at(x, z)) + 14 * ease((aside - 215) / 170)
        high += 26 * ease((z - 168) / 130) + 34 * ease((-z - 285) / 110)
        high += (5.2 * (self.wild.at(x, z) - .5) + 1.3 * (self.fine.at(x, z) - .5)) * (1 + wall)
        top = math.hypot(x - BEACON[0], z - BEACON[1])
        return high + 42 * ease(1 - (top - 14) / 105) * (1 - .8 * wall) + 2

    def height(self, x, z):
        high = self.rough(x, z)
        for (u, v, r, _), floor in zip(self.level, self.floors):
            away = math.hypot(x - u, z - v)
            if away < r * 2.6:
                high += (floor - high) * ease((r * 2.6 - away) / (r * 1.6))
        away, along = self.brook.at(x, z)
        if away < 32:
            high += (2.4 - 3.2 * along - high) * ease((30 - away) / 19)
        return high

    def forest(self, x, z):
        """How much wood stands here, 0 to 1."""
        for u, v, r in ((*VILLAGE, 52), (*BEACON, 26), *((*p, 15) for p in LIGHTS), *((*p, 11) for p in FIRES)):
            if math.hypot(x - u, z - v) < r:
                return 0
        aside = abs(x - 14 * math.sin(z / 70))
        hills = ease((aside - 74) / 46)
        north = ease((-z - 82) / 24) * ease((z + 220) / 22)
        south = ease((z - 196) / 20)
        thick = max(hills, .92 * north, south) * ease((self.wild.at(z, x) - .16) / .2)
        # From the first step the valley and the beacon lie open.
        if z > 172 and abs(x - 2) < 13 + .12 * (z - 172):
            thick = 0
        return (.92 * thick + .012) * self.share

    def ground(self, pixels=1024):
        # Moss and grass show between the needles.
        self.share = .47
        return super().ground(pixels)

    def build(self, slot):
        """slot names the models: a list for each kind."""
        rng = self.rng
        for kind, x, z, turn in HOUSES:
            self.put(x, z, 8 if kind == "chandlery" else 6.5, turn, slot[kind][0], 6, "Village")
        for x, z, turn in ((-31, 126, 20), (30, 127, -30), (-33, 160, 70), (34, 155, 100)):
            self.put(x, z, 2.2, turn, slot["hay"][0], 2.5, "Village")
        for a, b, c, d in ((-38, 118, -24, 112), (24, 112, 40, 118), (-40, 134, -38, 118), (42, 132, 40, 118)):
            many = max(1, round(math.dist((a, b), (c, d)) / 3.0))
            for n in range(many):
                self.put(a + (c - a) * (n + .5) / many, b + (d - b) * (n + .5) / many, 1.15, math.degrees(math.atan2(-(d - b), c - a)),
                         slot["fence"][0], .8, "Village")
        # The old tree, the ring of stones, and trees that frame the first view.
        self.put(LIGHTS[2][0] - 5, LIGHTS[2][1] - 5, 17, 40, slot["gold"][0], 5, "Places")
        for n in range(7):
            a = math.tau * n / 7 + .3
            self.put(LIGHTS[3][0] + 6.5 * math.cos(a), LIGHTS[3][1] + 6.5 * math.sin(a), rng.uniform(2.4, 3.8), math.degrees(-a) + 90, slot["stone"][0], 1, "Places")
        for x, z, tall, kind in ((-9, 176, 12, "oak"), (16, 178, 10, "olive"), (-41, 105, 11, "oak"), (33, 96, 12, "gold"), (-22, 80, 9, "olive"),
                                 (27, 12, 11, "oak"), (-30, -28, 10, "olive"), (22, -58, 12, "oak"), (80, -30, 11, "gold"), (-14, 64, 8, "oak"),
                                 (48, 32, 9, "olive"), (-52, 52, 10, "gold"), (94, 80, 10, "oak"), (88, 34, 9, "olive")):
            self.put(x, z, tall, rng.randrange(360), rng.choice(slot[kind]), 3, "Trees")
        # Reeds, stones and bushes along the brook, where no path crosses it.
        line = curve(BROOK, 1.5)
        for n, (x, z) in enumerate(line[1:-1], 1):
            dx, dz = line[n + 1][0] - line[n - 1][0], line[n + 1][1] - line[n - 1][1]
            long = math.hypot(dx, dz)
            for side in (-1, 1):
                off = side * rng.uniform(3.0, 4.6)
                at = x - dz / long * off, z + dx / long * off
                if self.paths.at(*at)[0] < 4:
                    continue
                kind = rng.random()
                if kind < .34:
                    self.put(*at, rng.uniform(1.0, 1.9), rng.randrange(360), slot["reed"][0], .4, "Brook")
                elif kind < .50:
                    self.put(*at, rng.uniform(.3, .9), rng.randrange(360), rng.choice(slot["rock"]), .8, "Brook")
                elif kind < .58:
                    self.put(x - dz / long * off * 1.6, z + dx / long * off * 1.6, rng.uniform(1, 1.8), rng.randrange(360), rng.choice(slot["bush"]), 1.2, "Brook")
        # A jittered grid keeps trunks apart. In the middle of the valley the wood is finer than on the far hills.
        spots = [(x, z) for x in range(self.low + 4, self.low + self.extent, 7) for z in range(self.low + 4, self.low + self.extent, 7)]
        rng.shuffle(spots)
        for x, z in spots:
            x, z = x + rng.uniform(-3, 3), z + rng.uniform(-3, 3)
            far = max(0, max(abs(x) - 170, -z - 330, z - 260)) / 100
            thick, path, brook = self.forest(x, z), self.paths.at(x, z)[0], self.brook.at(x, z)[0]
            if rng.random() > thick * (1 - .45 * min(1, far)) or path < 3.4 or brook < 7:
                continue
            high, kind = self.height(x, z), rng.random()
            fir = .30 + .5 * ease((high - 8) / 22)
            name = "fir" if kind < fir else "oak" if kind < fir + (1 - fir) * .55 else "olive" if kind < fir + (1 - fir) * .85 else "gold"
            self.put(x, z, rng.uniform(9, 17) if name == "fir" else rng.uniform(7.5, 13), rng.randrange(360), rng.choice(slot[name]), 1.9, "Wood")
        # Undergrowth where somebody walks.
        for _ in range(9000):
            x, z = rng.uniform(-125, 125), rng.uniform(-285, 205)
            thick, path, brook = self.forest(x, z), self.paths.at(x, z)[0], self.brook.at(x, z)[0]
            if path < 2.6 or brook < 6 or path > 30 and rng.random() < .6 or math.dist((x, z), VILLAGE) < 40 or math.dist((x, z), BEACON) < 13:
                continue
            kind = rng.random()
            if thick > .4:
                if kind < .40:
                    self.put(x, z, rng.uniform(.5, 1.05), rng.randrange(360), slot["fern"][0], .5, "Undergrowth")
                elif kind < .47:
                    self.put(x, z, rng.uniform(.8, 1.7), rng.randrange(360), rng.choice(slot["bush"]), 1.1, "Undergrowth")
                elif kind < .51:
                    self.put(x, z, rng.uniform(.4, 1.5), rng.randrange(360), rng.choice(slot["rock"]), 1.2, "Undergrowth")
            elif kind < .035:
                self.put(x, z, rng.uniform(.9, 1.9), rng.randrange(360), rng.choice(slot["bush"]), 1.2, "Undergrowth")
            elif kind < .055:
                self.put(x, z, rng.uniform(.3, 1.4), rng.randrange(360), rng.choice(slot["rock"]), 1.2, "Undergrowth")


def part(kind, size, at, color, **more):
    return {"shape": kind, "size": list(size), "at": list(at), "color": color, "roughness": .9, **more}


KIT = {
    "hay": [part("cylinder", (1.9, 1.6, 1.9), (0, .8, 0), "#d9b65c", bevel=.3), part("cone", (2.1, .9, 2.1), (0, 1.95, 0), "#c9a24a", segments=18),
            part("cylinder", (.1, .5, .1), (0, 2.5, 0), "#7a573d", segments=7)],
    "fence": [part("rounded_box", (.16, 1.15, .16), (1.45, .57, 0), "#8a6a4c", bevel=.04, mirror="x"),
              part("rounded_box", (3.1, .13, .07), (0, .86, .08), "#9a7856", bevel=.03, rotate=[0, 0, 1.5]),
              part("rounded_box", (3.1, .13, .07), (0, .46, .08), "#92704f", bevel=.03, rotate=[0, 0, -1.5])],
}


def models():
    """Name, GLB and kind of everything that stands in the squares, or None for a house of Forge."""
    yield from (("cottage", "cottage", None), ("chandlery", "chandlery", None))
    for n in (1, 5):
        yield f"oak{n}", "oak", greenery.tree(n)
    for n in (3, 8):
        yield f"olive{n}", "olive", greenery.tree(n, "olive")
    yield "goldtree", "gold", greenery.tree(7, "gold")
    for n in (1, 2):
        yield f"fir{n}", "fir", greenery.fir(n)
    yield "bush", "bush", greenery.bush(1, "summer", flowers="#ffe3f1")
    yield "goldbush", "bush", greenery.bush(3, "olive", flowers="#ffd35a")
    for n in (1, 2):
        yield f"rock{n}", "rock", greenery.rock(n)
    yield "stone", "stone", greenery.menhir()
    yield "reed", "reed", greenery.reed()
    yield "fern", "fern", greenery.fern()
    yield "grass", "grass", greenery.grass(1, dry=1)
    yield "tallgrass", "grass", greenery.grass(4, ("#a3bd55", "#b9c863"), 8, 4)
    yield "daisy", "flower", greenery.flower(1)
    yield "poppy", "flower", greenery.flower(2, "#e8503a", "#3a2030", 2, 5, .16)
    yield "bluebell", "flower", greenery.flower(3, "#7f8cf0", "#ffe08a", 4, 5, .10)
    for name, parts in KIT.items():
        yield name, name, model_kit.package(name, parts)[0]


def surround(sdk, root):
    """Lay the valley around the first scene of a project. Its models come after those of the project."""
    forge = sdk / "bin" / ("forge.exe" if os.name == "nt" else "forge")
    rg.check(forge.is_file() and not forge.is_symlink(), "The valley needs the native Forge. Build bin/forge first.")
    doc = json.loads((root / "parallax.json").read_text())
    first, slot = sum(k in doc for k in rg.pm.KEYS), {}
    valley = Valley()
    for item in rg.pm.Project(root).scene.instances:
        valley.taken.setdefault((item["x"] // 16, item["z"] // 16), []).append((item["x"], item["z"], 1.5))
    for n, (name, kind, raw) in enumerate(models(), first):
        path = f"models/{name}.glb"
        rg.check(not (root / path).exists(), f"The project already has {path}.")
        doc[rg.pm.KEYS[n]] = path
        slot.setdefault(kind, []).append(n)
        if raw is None:
            subprocess.run([forge, root / path, "--kind", name, "--seed", "21"], check=True, timeout=20, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        else:
            (root / path).write_bytes(raw)
    (root / "parallax.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    valley.build(slot)
    world = rg.Regions(root)
    world.folder.mkdir()
    lines = {}
    for x in range(SIDE):
        for z in range(SIDE):
            key = valley.first + x, valley.first + z
            heights = []
            for k in range(rg.SIDE):
                for i in range(rg.SIDE):
                    at = key[0] * rg.SIZE - rg.HALF + i * rg.CELL, key[1] * rg.SIZE - rg.HALF + k * rg.CELL
                    if at not in lines:
                        # The land goes down to flat ground at the edge of the world.
                        edge = min(at[0] - valley.low, valley.low + valley.extent - at[0], at[1] - valley.low, valley.low + valley.extent - at[1])
                        lines[at] = round(100 * valley.height(*at) * ease(edge / 60))
                    heights.append(lines[at])
            region = rg.Region(valley.cells.get(key, []))
            region.ground = heights
            (world.folder / rg.filename(key)).write_bytes(region.encode())
    (world.folder / rg.GROUND).write_bytes(valley.ground(1024))
    world.rebuild()
    grass, flowers = slot["grass"], slot["flower"]
    for op in ({"name": "Grass", "slots": grass, "density": 2.2, "height": [.24, .55], "reach": 46, "clump": 30, "keep_off": ["road", "water", "woods"]},
               {"name": "Flowers", "slots": flowers, "density": .6, "height": [.32, .62], "reach": 55, "clump": 80, "seed": 4, "keep_off": ["road", "water", "woods"]},
               {"name": "Woodland", "slots": [*slot["fern"], *grass], "density": .7, "height": [.2, .5], "reach": 42, "clump": 55, "seed": 8,
                "area": [0, -152, 84], "keep_off": ["road"]}):
        world.plant({"op": "meadow", **op})
    return world.describe()
