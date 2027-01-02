#!/usr/bin/env python3
"""Large worlds: scenery in squares of 128 m beside a scene, with one index. See WORLD.md.

An edit rewrites the squares it touches and then the index. Each file is
replaced atomically, so a stopped edit is found by its hash.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import tempfile

if __package__:
    from . import game_scene, player, project_mcp as pm, px_release as release
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import game_scene
    import player
    import project_mcp as pm
    import px_release as release

check = pm.check
SDK = Path(__file__).resolve().parents[1]
SIZE, HALF, FIRST, LAST = 128, 64, -32, 31
PER_REGION, OVERHANG, SLOTS, PLACEMENTS = 512, 64, 512, 524288
PARTS, ALL_PARTS = 32, 4096  # solid parts of one model, of all models
INDEX, GROUND = "index.pxr", "ground.png"
INDEX_LIMIT, SCENE_LIMIT, GROUND_LIMIT = 2 << 20, 1 << 18, 8 << 20
NAME = re.compile(r"(0|-?[1-9][0-9]?)_(0|-?[1-9][0-9]?)\.pxs")
# New things in squares are numbered from here, so a scene can go on counting its own.
FIRST_ID = 1000001
ACTORS = 16384  # things that act, in one world
FLAGS = {"solid": 1, "shadow": 2, "hidden": 4}  # bit 2 means "casts no shadow"
# Columns of a square file with their range, and how many of a unit make a metre or a degree.
FIELDS = {"id": (1, 2147483646, 1), "slot": (0, SLOTS - 1, 1), "x": (-6400, 6399, 100), "y": (-5000, 50000, 100),
          "z": (-6400, 6399, 100), "height": (1, 20000, 100), "yaw": (0, 3599, 10), "pitch": (-1800, 1800, 10),
          "roll": (-1800, 1800, 10), "flags": (0, 7, 1)}
# Roles that a template for things in squares can have, as in play/roam.blood.
STREAMS = ("pickup", "power", "hazard", "enemy", "wall", "turret", "crate", "platform")
# Heights of the land: 65 rows of 65 numbers in a square, two metres apart, in centimetres. See WORLD.md.
SIDE, CELL, LOWEST, HIGHEST = 65, 2, -5000, 20000
LABEL = {"name": pm.LABELS["name"], "group": pm.LABELS["group"]}
EDITS = ("x", "y", "z", "height", "yaw", "pitch", "roll", "slot", "solid", "shadow", "hidden", "name", "group", "acts")


def region_of(units):
    """The square that owns a place in centimetres. Every place has exactly one."""
    return (units + HALF * 100) // (SIZE * 100)


def filename(key):
    return f"{key[0]}_{key[1]}.pxs"


def whole(value, low, high, what):
    check(type(value) is int and low <= value <= high, f"{what} must be a whole number from {low} to {high}.")
    return value


def units(value, field):
    """Metres or degrees as the file keeps them: centimetres and tenths of a degree."""
    low, high, scale = FIELDS[field]
    if field in "xz":
        low, high = (FIRST * SIZE - HALF) * 100, (LAST * SIZE + HALF) * 100 - 1
    check(type(value) in (int, float) and math.isfinite(value), f"{field} must be a number.")
    value = math.floor(value * scale + 0.5)
    if field == "yaw":
        value %= 3600
    check(low <= value <= high, f"{field} must be from {plain(low, scale)} to {plain(high, scale)}.")
    return value


def plain(value, scale):
    return value if scale == 1 else value // scale if value % scale == 0 else value / scale


def land_at(ground, x, z):
    """The height of the land in a square, in whole centimetres, at a place counted from its middle. The rule of regions.land_at."""
    if not ground:
        return 0
    i, k = (min(max((v + HALF * 100) // 200, 0), SIDE - 2) for v in (x, z))
    fx, fz, at = x + HALF * 100 - i * 200, z + HALF * 100 - k * 200, k * SIDE + i
    a, b, c, d = ground[at], ground[at + 1], ground[at + SIDE], ground[at + SIDE + 1]
    total = 200 * a + fx * (b - a) + fz * (c - a) if fx + fz <= 200 else 200 * d + (200 - fx) * (c - d) + (200 - fz) * (b - d)
    return (total + 100) // 200


class Region:
    """One square. Things are in local units, by ID, and count their height from the ground. No heights: flat."""

    def __init__(self, items=(), ground=None):
        self.items = list(items)
        self.ground = ground

    def empty(self):
        return not self.items and not self.ground

    @classmethod
    def parse(cls, raw, where="square"):
        try:
            check(0 < len(raw) <= SCENE_LIMIT, "the file is empty or larger than 256 KiB.")
            text = raw.decode("ascii")
            check(text.endswith("\n") and "\r" not in text, "use line feeds, with one at the end.")
            lines = text[:-1].split("\n")
            check(lines[0] == "PARALLAX SQUARE 1", "unknown version.")
            counts = numbers(lines[1], 3, "counts", 2)
            check(counts[2] in (0, SIDE), f"the land needs {SIDE} rows of {SIDE} heights.")
            check(0 <= counts[1] <= counts[0] <= PER_REGION and (counts[0] or counts[2]) and len(lines) == sum(counts) + 2,
                  f"a square holds 1 to {PER_REGION} things, as counted in line 2.")
            land, first = [], 0
            for at, line in enumerate(lines[2:2 + counts[2]], 3):
                here = first
                for n, step in enumerate(numbers(line, SIDE, "heights", at)):
                    here += step
                    check(LOWEST <= here <= HIGHEST, f"the land at line {at} must be from {LOWEST // 100} to {HIGHEST // 100} m.")
                    first = here if n == 0 else first
                    land.append(here)
            del lines[2:2 + counts[2]]
            items, last = [], 0
            for at, line in enumerate(lines[2:2 + counts[0]], 3 + counts[2]):
                parts = line.rsplit(" ", 2)
                check(len(parts) == 3, f"missing name or group at line {at}.")
                labels = {k: v.replace("~", " ") for k, v in zip(LABEL, parts[1:]) if v != "-"}
                pm.validate(labels, pm.obj(LABEL))
                item = dict(zip(FIELDS, numbers(parts[0], len(FIELDS), "thing", at)))
                for key, (low, high, scale) in FIELDS.items():
                    check(low <= item[key] <= high,
                          f"thing {item['id']}: {key} must be from {plain(low, scale)} to {plain(high, scale)}.")
                check(item["id"] > last, "IDs must be unique and in order.")
                last = item["id"]
                items.append({**item, **labels})
            by_id, last = {i["id"]: i for i in items}, 0
            for at, line in enumerate(lines[2 + counts[0]:], 3 + counts[0] + counts[2]):
                ident, template = numbers(line, 2, "acting thing", at)
                check(last < ident and ident in by_id and 0 < template <= FIELDS["id"][1],
                      f"line {at} needs the ID of a thing in this square, in order, and of its template.")
                by_id[ident]["acts"] = template
                last = ident
        except (ValueError, IndexError) as error:
            raise ValueError(f"{where}: {error}") from None
        return cls(items, land or None)

    def encode(self):
        check(len(self.items) <= PER_REGION and not self.empty(), f"A square holds 1 to {PER_REGION} things.")
        # Things, those of them that act and rows of heights. Those rows come first, each number as the
        # difference to its left neighbour, the first of a row to the first of the row before.
        ordered = sorted(self.items, key=lambda i: i["id"])
        acting = [f"{i['id']} {i['acts']}" for i in ordered if i.get("acts")]
        lines = ["PARALLAX SQUARE 1", f"{len(ordered)} {len(acting)} {SIDE if self.ground else 0}"]
        for k in range(0, len(self.ground or ()), SIDE):
            row = self.ground[k:k + SIDE]
            lines.append(" ".join(map(str, (row[0] - (self.ground[k - SIDE] if k else 0), *(b - a for a, b in zip(row, row[1:]))))))
        for item in ordered:
            lines.append(" ".join([*(str(item[k]) for k in FIELDS),
                                   *(item.get(k, "").replace(" ", "~") or "-" for k in LABEL)]))
        return ("\n".join(lines + acting) + "\n").encode("ascii")


def numbers(line, count, what, at):
    values = line.split(" ")
    check(len(values) == count and all(re.fullmatch(r"0|-?[1-9][0-9]{0,9}", v) for v in values),
          f"malformed {what} at line {at}.")
    return list(map(int, values))


def shape(m, item):
    """Bounds of a turned model around its place, in metres. The model stands on y 0."""
    a, b, c = (math.radians(item.get(k, 0) / 10) for k in ("yaw", "pitch", "roll"))
    (sa, ca), (sb, cb), (sc, cc) = ((math.sin(t), math.cos(t)) for t in (a, b, c))
    # Yaw, then pitch, then roll: Ry * Rx * Rz.
    turn = ((ca*cc + sa*sb*sc, sa*sb*cc - ca*sc, sa*cb), (cb*sc, cb*cc, -sb), (ca*sb*sc - sa*cc, sa*sc + ca*sb*cc, ca*cb))
    h = item["height"] / 100
    half = m["half_x"] * h / 10000, h / 2, m["half_z"] * h / 10000
    return [(row[1] * h / 2 - reach, row[1] * h / 2 + reach) for row in turn
            for reach in [sum(abs(v) * e for v, e in zip(row, half))]]


PICTURES = ("baseColorTexture", "metallicRoughnessTexture", "normalTexture", "emissiveTexture")


def model(raw, *, standing=True, pictures=PICTURES, points=None):
    """Half extents of a model scaled to one metre tall, its GPU size in KiB (shapes, then images), and its solid parts.

    A node whose name starts with "collision" is never drawn. Each mesh in it is one solid box, or an upright
    cylinder when the name contains "round". points, a list, takes every vertex that is drawn.
    """
    check(len(raw) >= 28 and raw[:4] == b"glTF", "Expected a GLB 2.0 model.")
    size, = struct.unpack_from("<I", raw, 12)
    doc, data = json.loads(raw[20:20 + size]), raw[28 + size:]
    low, high = [math.inf] * 3, [-math.inf] * 3
    vertices = indices = 0

    def multiply(a, b):
        return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]

    def local(node):
        if "matrix" in node:
            return node["matrix"]
        (tx, ty, tz), (sx, sy, sz) = node.get("translation", (0, 0, 0)), node.get("scale", (1, 1, 1))
        x, y, z, w = node.get("rotation", (0, 0, 0, 1))
        return [sx * (1 - 2*(y*y + z*z)), sx*2*(x*y + z*w), sx*2*(x*z - y*w), 0,
                sy*2*(x*y - z*w), sy * (1 - 2*(x*x + z*z)), sy*2*(y*z + x*w), 0,
                sz*2*(x*z + y*w), sz*2*(y*z - x*w), sz * (1 - 2*(x*x + y*y)), 0, tx, ty, tz, 1]

    parts = []
    pending = [(i, None, None) for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
    while pending:
        index, parent, kind = pending.pop(0)
        node = doc["nodes"][index]
        name = str(node.get("name", "")).lower()
        if kind is None and name.startswith("collision"):
            kind = 0
        if kind is not None and "round" in name:
            kind = 1
        world = local(node) if parent is None else multiply(parent, local(node))
        pending += [(child, world, kind) for child in node.get("children", ())]
        if kind is not None and "mesh" in node:
            parts.append(([math.inf] * 3, [-math.inf] * 3, kind))
        bottom, top = parts[-1][:2] if kind is not None and parts else (low, high)
        for part in doc["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ():
            accessor = doc["accessors"][part["attributes"]["POSITION"]]
            view = doc["bufferViews"][accessor["bufferView"]]
            start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
            step = view.get("byteStride", 12)
            for i in range(accessor["count"]):
                x, y, z = struct.unpack_from("<3f", data, start + i * step)
                if points is not None and kind is None:
                    points.append(tuple(world[k] * x + world[4 + k] * y + world[8 + k] * z + world[12 + k] for k in range(3)))
                for k in range(3):
                    v = world[k] * x + world[4 + k] * y + world[8 + k] * z + world[12 + k]
                    bottom[k], top[k] = min(bottom[k], v), max(top[k], v)
            if kind is not None:
                continue
            vertices += accessor["count"]
            indices += doc["accessors"][part["indices"]]["count"]
    height = high[1] - low[1]
    check(height > 0 and math.isfinite(height), "The model has no height.")
    # Three levels of detail need at most half again. Maps are RGBA with mipmaps,
    # halved until they fit into 1,024 pixels.
    memory, maps = (vertices * 32 + indices * 4) * 3 // 2 + 65536, 0
    # Materials share a picture, but not between two kinds of use.
    used = set()
    for material in doc.get("materials", ()):
        surface = {**material, **material.get("pbrMetallicRoughness", {})}
        used |= {(k, doc["textures"][surface[k]["index"]]["source"]) for k in pictures if k in surface}
    if pictures == PICTURES[:2]:
        used = {(0, source) for _, source in used}
    for image in (doc["images"][i] for _, i in sorted(used)):
        view = doc["bufferViews"][image["bufferView"]]
        width, tall = dimensions(data[view.get("byteOffset", 0):][:view["byteLength"]])
        while max(width, tall) > 1024:
            width, tall = max(1, width // 2), max(1, tall // 2)
        maps += width * tall * 16 // 3
    half = [max(1, round((high[k] - low[k]) / 2 / height * 10000)) for k in (0, 2)]
    if standing and (doc.get("skins") or doc.get("animations")):
        # The static mesh used by both streamers is the imported standing
        # pose. Feed the exact bounded bytes already read under the lock.
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "model.glb"
            path.write_bytes(raw)
            extent = pm.game_module().inspect_model(SDK, path).get("standing_half_xz")
        check(isinstance(extent, list) and len(extent) == 2 and
              all(type(v) in (int, float) and 0 <= v <= 100 for v in extent),
              "Expected standing extents from bin/character. Rebuild it with make bin/character.")
        half = [max(1, round(v*10000)) for v in extent]
    check(max(half) <= 1000000, f"The model reaches {max(half) / 10000:.0f} times its height to one side. The most is 100 times. "
          "Give it more height, for example with a small part that stands up, or cut it into pieces.")
    check(len(parts) <= PARTS, f"The model has {len(parts)} collision shapes. The most is {PARTS}.")
    middle, most = [(low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2], [half[0], 10000, half[1]]
    solid = []
    for bottom, top, kind in parts:
        # Nothing is solid outside the visible model.
        a, b = ([min(most[k], max(0 if k == 1 else -most[k], round((v[k] - middle[k]) / height * 10000))) for k in range(3)]
                for v in (bottom, top))
        check(all(x < y for x, y in zip(a, b)), "A collision shape has no size or lies outside the model.")
        solid.append((*a, *b, kind))
    return dict(half_x=half[0], half_z=half[1], kib=math.ceil(memory / 1024), maps=math.ceil(maps / 1024), parts=solid)


def dimensions(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack_from(">II", data, 16)
    at = 2
    while at + 9 < len(data):
        if data[at] == 255 and data[at + 1] in (0xc0, 0xc1, 0xc2):
            tall, width = struct.unpack_from(">HH", data, at + 5)
            return width, tall
        at += 1 if data[at + 1] == 255 else 2 + struct.unpack_from(">H", data, at + 2)[0]
    raise ValueError("Unsupported model image.")


def row(key, region, raw, models):
    """The index line for one square. Bounds are whole metres, rounded outwards. A micrometre does not count."""
    low, high, used = [math.inf] * 3, [-math.inf] * 3, set()
    if region.ground:
        low, high = ([-HALF, math.floor(min(region.ground) / 100) - 1, -HALF], [HALF, math.ceil(max(region.ground) / 100) + 1, HALF])
    for item in region.items:
        foot = land_at(region.ground, item["x"], item["z"])
        check(item["slot"] < len(models), f"{filename(key)}: thing {item['id']} uses model {item['slot']}, "
              f"but the project has {len(models)} models.")
        for axis, (a, b) in enumerate(shape(models[item["slot"]], item)):
            at = (item["xyz"[axis]] + (foot if axis == 1 else 0)) / 100
            low[axis] = min(low[axis], math.floor(at + a + 1e-6))
            high[axis] = max(high[axis], math.ceil(at + b - 1e-6))
        check(min(low[0], low[2]) >= -HALF - OVERHANG and max(high[0], high[2]) <= HALF + OVERHANG,
              f"{filename(key)}: thing {item['id']} reaches more than {OVERHANG} m past its square. "
              "Lower its height or move it towards the middle.")
        used.add(item["slot"])
    return (len(region.items), sum(1 for i in region.items if i.get("acts")), *low, *high, len(raw), hashlib.sha256(raw).hexdigest(), ",".join(map(str, sorted(used))) or "-")


MODEL = ("half_x", "half_z", "kib", "maps", "roughness", "metallic")


def slots_of(entry):
    """The models in a row of the index."""
    return {int(slot) for slot in entry[-1].split(",")} if entry[-1] != "-" else set()


MEADOWS = 8  # Like regions/meadow.blood.
HOLES = 16
AVOID = {"road": 1, "water": 2, "woods": 4}
MEADOW = {"seed": (0, 999999), "density": (.01, 4), "reach": (10, 120), "low": (.02, 10), "high": (.02, 10), "clump": (0, 100)}


def planted(meadow):
    """Places for plants on one tile of 8 by 8 m."""
    return math.ceil(math.sqrt(round(meadow["density"] * 100) * 64 / 100)) ** 2


def check_meadows(meadows, slots):
    check(len(meadows) <= MEADOWS, f"A world has at most {MEADOWS} meadows. Remove one, or give one more slots.")
    for m in meadows:
        lost = [s for s in m["slots"] if s >= slots]
        check(not lost, f"Meadow {m['name']} uses model {lost[0] if lost else 0}, but the project has {slots} models.")
    tile = sum(map(planted, meadows))
    check(tile <= 256, f"All meadows together plant up to {tile} things on 8 by 8 m. The most is 256, which is density 4 in one meadow. Lower a density.")
    # Fewer and fewer stand towards the reach, so about four in ten of the circle remain.
    seen = sum(m["density"] * m["reach"] ** 2 * math.pi * .4 for m in meadows)
    check(seen <= 30000, f"The meadows would show about {seen:.0f} things around the camera. The most is 30000. Lower density or reach.")


def meadow_line(m):
    flags = sum(bit for key, bit in AVOID.items() if key in m["keep_off"]) + (0 if m["wind"] else 8)
    area = m["area"] or (0, 0, 0)
    values = [m["seed"], round(m["density"] * 100), m["reach"], round(m["low"] * 100), round(m["high"] * 100), m["clump"], flags, *area,
              len(m["slots"]), *m["slots"], len(m["clear"]), *(v for hole in m["clear"] for v in (*hole, 0)[:4])]
    return f"meadow {m['name']} " + " ".join(map(str, values))


def read_meadow(line):
    word, name, *values = line.split(" ")
    v = list(map(int, values))
    check(word == "meadow" and re.fullmatch("[A-Za-z0-9_-]{1,24}", name) and len(v) > 11, "malformed meadow.")
    kinds = v[10]
    holes = v[12 + kinds:]
    check(len(holes) == 4 * v[11 + kinds], "malformed meadow.")
    return {"name": name, "slots": v[11:11 + kinds], "seed": v[0], "density": v[1] / 100, "reach": v[2], "low": v[3] / 100, "high": v[4] / 100,
            "clump": v[5], "keep_off": [key for key, bit in AVOID.items() if v[6] & bit], "wind": not v[6] & 8,
            "area": v[7:10] if v[9] else None, "clear": [holes[i:i + 4] if holes[i + 3] else holes[i:i + 3] for i in range(0, len(holes), 4)]}


def encode_index(models, rows, next_id, meadows=(), land=False):
    whole(next_id, 1, FIELDS["id"][1] + 1, "The next ID")
    check(len(models) <= SLOTS, f"A project has at most {SLOTS} models.")
    total = sum(r[0] for r in rows.values())
    check(total <= PLACEMENTS, f"A world holds at most {PLACEMENTS} things.")
    acting = sum(r[1] for r in rows.values())
    check(acting <= ACTORS, f"In one world at most {ACTORS} things can act.")
    lines = ["PARALLAX REGIONS 2", f"{SIZE} {len(rows)} {total} {acting} {len(models)} {SIDE if land else 0} {next_id}"]
    check(sum(len(m["parts"]) for m in models) <= ALL_PARTS, f"All models together have at most {ALL_PARTS} collision shapes.")
    for m in models:
        lines.append(" ".join(str(m[k]) for k in MODEL) + f" {len(m['parts'])}")
        lines += [" ".join(map(str, part)) for part in m["parts"]]
    lines += [" ".join(map(str, (*key, *rows[key]))) for key in sorted(rows, key=lambda k: (k[1], k[0]))]
    check_meadows(meadows, len(models))
    lines += map(meadow_line, meadows)
    raw = ("\n".join(lines) + "\n").encode("ascii")
    check(len(raw) <= INDEX_LIMIT, "The index is larger than 2 MiB. Use fewer different models in each square.")
    return raw


def decode_index(raw):
    """Read an index written by encode_index. Any other spelling is refused."""
    try:
        check(0 < len(raw) <= INDEX_LIMIT, "wrong size.")
        lines = raw.decode("ascii").split("\n")
        check(lines[0] != "PARALLAX REGIONS 1", "this world has the format of an early test version. Create it again.")
        check(lines[0] == "PARALLAX REGIONS 2", "unknown version.")
        size, count, _, _, slots, land, next_id = map(int, lines[1].split(" "))
        check(size == SIZE, f"the grid must be {SIZE} m.")
        models, rows, at = [], {}, 2
        for _ in range(slots):
            *values, parts = map(int, lines[at].split(" "))
            check(0 <= parts <= PARTS, "too many collision shapes.")
            models.append({**dict(zip(MODEL, values, strict=True)),
                           "parts": [tuple(map(int, line.split(" "))) for line in lines[at + 1:at + 1 + parts]]})
            check(all(len(p) == 7 for p in models[-1]["parts"]), "malformed collision shape.")
            at += 1 + parts
        for line in lines[at:at + count]:
            parts = line.split(" ")
            check(len(parts) == 13 and re.fullmatch("[0-9a-f]{64}", parts[11]) and re.fullmatch("[0-9,]+|-", parts[12]),
                  "malformed row.")
            rx, rz, *values = map(int, parts[:11])
            check(FIRST <= rx <= LAST and FIRST <= rz <= LAST, "square outside the grid.")
            rows[rx, rz] = (*values, *parts[11:])
        meadows = [read_meadow(line) for line in lines[at + count:-1]]
        check(encode_index(models, rows, next_id, meadows, land) == raw, "not in canonical form.")
    except (ValueError, IndexError) as error:
        raise ValueError(f"{INDEX}: {error} Run tools/regions.py index PROJECT.") from None
    return models, rows, next_id, meadows, bool(land)


class Regions:
    """The squares beside one scene of a project. Use inside pm.lock(root)."""

    def __init__(self, root, scene=None):
        self.root = pm.directory(Path(root).resolve())
        self.project = pm.Project(self.root)
        self.path = self.project.path
        if scene is not None:
            self.path = next((path for _, path, _ in self.project.levels
                              if path.relative_to(self.root).as_posix() == scene), None)
            check(self.path is not None, f"The project has no scene {scene}.")
        self.scene = next(scene for _, path, scene in self.project.levels if path == self.path)
        self.folder = self.path.with_suffix(".world")
        self.next_id = FIRST_ID
        self.land = False  # Does a square have heights?
        self.meadows = []

    def exists(self):
        return (self.folder / INDEX).is_file()

    def index(self):
        pm.directory(self.folder)
        models, rows, self.next_id, self.meadows, self.land = decode_index(pm.read(self.folder / INDEX, INDEX_LIMIT))
        return models, rows

    def models(self, previous=(), *, legacy_unused=(), pictures=PICTURES):
        """Measure the project's models. The look of the first 24 comes from the scene, the others keep theirs."""
        out = []
        for i, path in enumerate(self.project.models()):
            look = self.scene.materials[i] if i < len(self.scene.materials) else previous[i] if i < len(previous) else {}
            overrides = {k: look.get(k, -1) for k in ("roughness", "metallic")}
            raw = pm.read(path, pm.MODEL_LIMIT)
            if i in legacy_unused:
                legacy = {**model(raw, standing=False, pictures=pictures), **overrides}
                if legacy == previous[i]:
                    out.append(legacy)
                    continue
            out.append({**model(raw, pictures=pictures), **overrides})
        return out

    def read(self, key):
        raw = pm.read(self.folder / filename(key), SCENE_LIMIT)
        return Region.parse(raw, f"{self.folder.name}/{filename(key)}"), raw

    def files(self):
        keys = []
        for path in sorted(self.folder.iterdir()):
            match = NAME.fullmatch(path.name)
            if match:
                key = int(match[1]), int(match[2])
                check(FIRST <= min(key) and max(key) <= LAST,
                      f"{self.folder.name}/{path.name} is outside the grid, which runs from {FIRST} to {LAST}.")
                keys.append(key)
            else:
                check(path.name in (INDEX, GROUND), f"Unexpected file {self.folder.name}/{path.name}. "
                      "Squares are named X_Z.pxs.")
        return keys

    def number(self, rows, found):
        """The next free ID. An ID is never used twice, in the scene or in a square."""
        self.next_id = max(self.next_id, self.scene.next_id if self.scene.next_id > FIRST_ID else 0, max(found, default=0) + 1)

    def rebuild(self):
        """Measure everything again. Squares are read, never written."""
        models = self.models(self.index()[0] if self.exists() else [])
        rows, found = {}, {i["id"] for i in self.scene.instances}
        self.land = False
        for key in self.files():
            region, raw = self.read(key)
            self.land |= bool(region.ground)
            for item in region.items:
                check(item["id"] not in found, f"ID {item['id']} is used twice, once in {filename(key)}.")
                found.add(item["id"])
            rows[key] = row(key, region, raw, models)
        self.number(rows, found)
        write(self.folder / INDEX, encode_index(models, rows, self.next_id, self.meadows, self.land))
        return models, rows

    def problems(self):
        """Everything that would stop a host, as messages with a fix."""
        out, name = [], self.folder.name
        try:
            models, rows = self.index()
            # Older indexes measured animated slots in bind pose. A slot
            # absent from every square can keep that exact old record.
            # Each square's actual usage is checked against its row below.
            used = {slot for entry in rows.values() for slot in slots_of(entry)} | {s for m in self.meadows for s in m["slots"]}
            unused = set(range(len(models))) - used
            fresh, older = self.models(models, legacy_unused=unused), None
            for i, (now, then) in enumerate(zip(fresh, models)):
                # First Night and before did not count relief and glow. The
                # host corrects that when it loads the model.
                if now != then and older is None:
                    older = self.models(models, legacy_unused=unused, pictures=PICTURES[:2])
                if now != then != older[i]:
                    out.append(f"Model slot {i} changed since the index was built. Run tools/regions.py index PROJECT.")
            if len(models) != len(self.project.slots):
                out.append("The project's models do not match the index.")
            files, found, sides = self.files(), {i["id"] for i in self.scene.instances}, {}
            out += [f"{name}/{filename(k)} is missing." for k in rows if k not in files]
            for key in files:
                region, raw = self.read(key)
                if key not in rows:
                    out.append(f"{name}/{filename(key)} is not in the index.")
                elif row(key, region, raw, models) != rows[key]:
                    out.append(f"{name}/{filename(key)} does not match the index.")
                if region.ground:
                    check(self.land, f"{name}/{filename(key)} has heights, and the index says that the world is flat. Run tools/regions.py index PROJECT.")
                sides[key] = edges(region.ground)
                twice = found & {i["id"] for i in region.items}
                out += [f"ID {i} is used twice, once in {name}/{filename(key)}." for i in sorted(twice)]
                found |= {i["id"] for i in region.items}
            out += [f"The land has a step between {name}/{filename(key)} and the square at {x}_{z}. Put it right with the operation land, do=smooth."
                    for key in sides for x, z, mine, other in ((key[0] - 1, key[1], 0, 1), (key[0] + 1, key[1], 1, 0), (key[0], key[1] - 1, 2, 3), (key[0], key[1] + 1, 3, 2))
                    if FIRST <= min(x, z) and max(x, z) <= LAST and ((x, z) not in sides or key < (x, z)) and sides[key][mine] != sides.get((x, z), FLAT)[other]]
            if max(found, default=0) >= max(self.next_id, self.scene.next_id):
                out.append("The next ID in the index is too low.")
            if (self.folder / GROUND).exists():
                raw = pm.read(self.folder / GROUND, GROUND_LIMIT)
                ground(raw)
                ground_map().place_of(raw)
        except (ValueError, OSError) as error:
            out.append(str(error))
        return out

    def describe(self):
        models, rows = self.index()
        xs, zs = [k[0] for k in rows] or [0], [k[1] for k in rows] or [0]
        return {"scene": self.path.relative_to(self.root).as_posix(), "size": SIZE, "squares": len(rows),
                "things": sum(r[0] for r in rows.values()), "next_id": self.next_id, "meadows": self.meadows,
                "min": [min(xs) * SIZE - HALF, min(zs) * SIZE - HALF],
                "max": [max(xs) * SIZE + HALF, max(zs) * SIZE + HALF],
                "models": [{"slot": i, "model": name, "mib": round((m["kib"] + m["maps"]) / 1024, 1)}
                           for i, (name, m) in enumerate(zip(self.project.slots, models))]}

    def find(self, x, z, radius):
        """Things near a point, nearest first, in metres."""
        out = []
        _, rows = self.index()
        for rz in range(region_of(round((z - radius) * 100)), region_of(round((z + radius) * 100)) + 1):
            for rx in range(region_of(round((x - radius) * 100)), region_of(round((x + radius) * 100)) + 1):
                if (rx, rz) in rows:
                    out += [world(item, (rx, rz)) for item in self.read((rx, rz))[0].items]
        out = [(math.hypot(i["x"] - x, i["z"] - z), i["id"], i) for i in out]
        return [i for away, _, i in sorted(out, key=lambda o: o[:2]) if away <= radius]

    def where(self, ids, rows):
        """The squares that hold these IDs."""
        found, wanted = {}, set(ids)
        for key in rows:
            if len(found) == len(wanted):
                break
            raw = pm.read(self.folder / filename(key), SCENE_LIMIT)
            # The things come after the heights.
            lines = raw.split(b"\n")
            count, _, heights = map(int, lines[1].split())
            here = wanted & {int(line.split(b" ", 1)[0]) for line in lines[2 + heights:2 + heights + count]}
            found.update({i: key for i in here})
        missing = sorted(wanted - set(found))
        check(not missing, f"Unknown ID {missing[0] if missing else 0} in {self.folder.name}.")
        return found

    def apply(self, operations):
        """Edit in metres and degrees. All of them or none. Returns the ID of each added thing.

        {"op":"add","x":900.25,"z":-40,"height":8,"slot":2}   optional: y, yaw, pitch, roll, solid, shadow, hidden, name, group
        {"op":"edit","id":1000007,"height":9.5}               any of the fields above
        {"op":"remove","id":1000007}
        """
        check(isinstance(operations, list) and 1 <= len(operations) <= 4096, "Supply 1 to 4096 operations.")
        if self.exists():
            models, rows = self.index()
        else:
            models, rows = self.models(), {}
        self.number(rows, [i["id"] for i in self.scene.instances])
        for op in operations:
            check(isinstance(op, dict) and op.get("op") in ("add", "edit", "remove"), "Use the operations add, edit and remove.")
            check(op.keys() <= {"op", *(("id",) if op["op"] != "add" else ()), *(EDITS if op["op"] != "remove" else ())},
                  f"Unknown field for {op['op']}. Things in squares have {', '.join(EDITS)}.")
        # A removal never frees an ID. The index must still hold the next ID after every add.
        remaining = FIELDS["id"][1] + 1 - self.next_id
        check(sum(op["op"] == "add" for op in operations) <= remaining,
              f"Too few placement IDs left in this world ({remaining}). Add fewer things or start another world.")
        added, homes = [], {}
        old = {op.get("id") for op in operations if op["op"] != "add"}
        check(all(type(i) is int for i in old), "Name the thing by its ID.")
        homes.update(self.where({i for i in old if i < self.next_id}, rows) if old else {})
        touched = {}

        def region(key):
            if key not in touched:
                touched[key] = self.read(key)[0] if key in rows else Region()
            return touched[key].items

        def insert(item):
            key = region_of(item["x"]), region_of(item["z"])
            check(len(region(key)) < PER_REGION, f"The square around x {key[0] * SIZE}, z {key[1] * SIZE} is full. "
                  f"It holds {PER_REGION} things on 128 by 128 m. Join small things into one model.")
            region(key).append({**item, "x": item["x"] - key[0] * SIZE * 100, "z": item["z"] - key[1] * SIZE * 100})
            homes[item["id"]] = key

        def change(item, op):
            for key in FIELDS:
                if key in op and key != "slot":
                    item[key] = units(op[key], key)
            if "slot" in op:
                item["slot"] = whole(op["slot"], 0, len(models) - 1, "slot")
            for key, bit in FLAGS.items():
                if key in op:
                    check(type(op[key]) is bool, f"{key} must be true or false.")
                    # The file notes what is unusual, so a thing with shadow has no bit.
                    item["flags"] = item["flags"] | bit if op[key] != (key == "shadow") else item["flags"] & ~bit
            for key in LABEL:
                if key in op:
                    item[key] = op[key]
            pm.validate({k: item[k] for k in LABEL if k in item}, pm.obj(LABEL))
            if "acts" in op:
                item.pop("acts", None)
                if whole(op["acts"], 0, FIELDS["id"][1], "acts"):
                    # Asleep it must look like the copy that acts, so the template says how.
                    pattern = self.template(op["acts"])
                    item.update(acts=op["acts"], slot=pattern["slot"], height=round(pattern["height"] * 100), pitch=0, roll=0)
            return item

        for op in operations:
            if op["op"] == "add":
                check({"x", "z", "height"} <= op.keys(), "A new thing needs x, z and height.")
                item = change({"id": self.next_id, "slot": 0, **dict.fromkeys(("y", "yaw", "pitch", "roll"), 0), "flags": 1}, op)
                self.next_id += 1
                insert(item)
                added.append(item["id"])
                continue
            check(op.get("id") in homes, f"Unknown ID {op.get('id')} in {self.folder.name}.")
            key = homes.pop(op["id"])
            item = next(i for i in region(key) if i["id"] == op["id"])
            region(key).remove(item)
            if op["op"] == "edit":
                check(len(op) > 2, "An edit needs a changed field.")
                insert(change({**item, "x": item["x"] + key[0] * SIZE * 100, "z": item["z"] + key[1] * SIZE * 100}, op))
        self.store(models, rows, touched)
        return {"added": added, "squares": sorted(map(list, touched)), "things": sum(r[0] for r in rows.values())}

    def basins(self):
        """The water of the scene as shapes for clear: a box for a basin, circles along a stream. The ground picture does not know it."""
        systems = self.scene.game.describe().get("systems", {}) if self.scene.game else {}
        at = {i["id"]: i for i in self.scene.instances}
        # Widths are tenths of a metre.
        out = [[round(at[w["id"]]["x"]), round(at[w["id"]]["z"]), math.ceil(w["width"] / 20), math.ceil(w["length"] / 20)]
               for w in systems.get("water", []) if w["part"] == "basin" and w["id"] in at and not at[w["id"]].get("group", "").startswith("Stream/")][:HOLES]
        streams = {}
        for row in systems.get("beds", []):
            streams.setdefault(row["stream"], []).append([row[k] / 10 for k in ("x", "z", "width")])
        for n, points in enumerate(streams.values()):
            room = (HOLES - len(out)) // (len(streams) - n)
            if not room:
                break
            legs = [math.dist(a[:2], b[:2]) for a, b in zip(points, points[1:])]
            wide = max(p[2] for p in points)
            many = min(room, math.ceil(sum(legs) / max(wide / 2, 1)) + 1)
            step = sum(legs) / max(1, many - 1)
            for c in range(many):
                left, leg = step * c, 0
                while leg < len(legs) - 1 and left > legs[leg]:
                    left -= legs[leg]
                    leg += 1
                a, b = points[leg], points[min(leg + 1, len(points) - 1)]
                part = min(1, left / legs[leg]) if legs else 0
                x, z, width = (p + (q - p) * part for p, q in zip(a, b))
                # Banks wander, and between two circles the edge must stay bare too.
                out.append([round(x), round(z), math.ceil(math.hypot(width * .6, step / 2) + .5)])
        return out

    def plant(self, op):
        """Add a meadow, change the one with this name, or take it away. WORLD.md, "Meadows"."""
        models, rows = self.index() if self.exists() else (self.models(), {})
        self.number(rows, [i["id"] for i in self.scene.instances])
        check(re.fullmatch("[A-Za-z0-9_-]{1,24}", op["name"]), "Name a meadow with 1 to 24 letters, digits, _ or -.")
        old = next((m for m in self.meadows if m["name"] == op["name"]), None)
        names = ", ".join(m["name"] for m in self.meadows) or "none"
        if op["op"] == "meadow_remove":
            check(old, f"There is no meadow {op['name']}. Meadows here: {names}.")
            self.meadows.remove(old)
        else:
            check(old or op.get("slots"), f"A new meadow needs slots, the models that grow there. Meadows here: {names}.")
            new = {**(old or {"seed": 1, "density": .5, "reach": 60, "low": .3, "high": .6, "clump": 50, "keep_off": ["road", "water"], "wind": True,
                              "area": None, "clear": []}), **{k: v for k, v in op.items() if k not in ("op", "height")}}
            if "height" in op:
                new["low"], new["high"] = op["height"]
            check(len(set(new["slots"])) == len(new["slots"]), "slots names a model twice.")
            check(not new["area"] or len(new["area"]) == 3 and new["area"][2] >= 1, "area is [x, z, radius] in whole metres, with a radius of 1 or more.")
            check(all(len(c) in (3, 4) and all(1 <= size <= 1000 for size in c[2:]) for c in new["clear"]),
                  "In clear, a circle is [x, z, radius] and a box [x, z, half width, half length], in whole metres from 1 to 1000.")
            check(new["low"] <= new["high"], "height is [lowest, highest] in metres.")
            if not old and "clear" not in op and "water" in new["keep_off"]:
                new["clear"] = self.basins()
            new["keep_off"] = [k for k in AVOID if k in new["keep_off"]]
            new["area"] = new["area"] or None
            if old:
                self.meadows[self.meadows.index(old)] = new
            else:
                self.meadows.append(new)
        index = encode_index(models, rows, self.next_id, self.meadows, self.land)
        self.folder.mkdir(exist_ok=True)
        write(self.folder / INDEX, index)

    def template(self, ident):
        """The placement in the scene that things in squares can copy while they act."""
        part = self.scene.game.components.get(ident) if self.scene.game else None
        check(part and "template" in part["flags"] and part["role"] in STREAMS,
              f"acts names {ident}, which must be a template in this level's scene with one of the roles {', '.join(STREAMS)}.")
        item = next(i for i in self.scene.instances if i["id"] == ident)
        return {"slot": item["slot"], "height": item["height"] * part["scale"] / 100}

    def store(self, models, rows, touched):
        """Encode everything first, so a refused edit changes no file."""
        files = {}
        for key, value in touched.items():
            self.land |= bool(value.ground)
            files[key] = None if value.empty() else value.encode()
            if files[key]:
                rows[key] = row(key, value, files[key], models)
            else:
                rows.pop(key, None)
        index = encode_index(models, rows, self.next_id, self.meadows, self.land)
        self.folder.mkdir(exist_ok=True)
        if self.exists():
            ground_map().hold(self.folder, decode_index(pm.read(self.folder / INDEX, INDEX_LIMIT))[1], rows)
        for key, raw in files.items():
            if raw is not None:
                write(self.folder / filename(key), raw)
        write(self.folder / INDEX, index)
        for key, raw in files.items():
            if raw is None:
                (self.folder / filename(key)).unlink(missing_ok=True)

    def standing(self):
        """IDs in the scene that only stand there: no component, or a plain wall, and nothing names them."""
        game = self.scene.game
        if not game:
            return {i["id"]: False for i in self.scene.instances}
        plain = {**game_scene.tables().defaults("components"), "role": "wall"}
        # The world has no lamps, so what shines stays too.
        named = {c["link"] for c in game.components.values()} | {game.settings.get("shot", 0)} | set(game.lamps)
        for rule in game.rules:
            named |= {rule[f] for f in ("subject", "object") if game_scene.names_placement(rule, f)}
        out = {}
        for item in self.scene.instances:
            part = game.components.get(item["id"])
            if item["id"] not in named and (part is None or part == plain):
                out[item["id"]] = part is not None
        return out

    def grow(self):
        """Move what only stands there out of the scene into squares. The scene keeps all that acts, and its rules.

        The caller saves a snapshot first. A stopped run can be repeated: a thing that
        is already in its square is only taken out of the scene.
        """
        standing = self.standing()
        models, rows = self.index() if self.exists() else (self.models(), {})
        self.number(rows, [i["id"] for i in self.scene.instances])
        touched, kept = {}, []
        for item in self.scene.instances:
            if item["id"] not in standing or len(self.scene.instances) == len(standing) and not kept:
                kept.append(item)       # a scene is never empty
                continue
            key = region_of(item["x"] * 100), region_of(item["z"] * 100)
            if key not in touched:
                touched[key] = self.read(key)[0] if key in rows else Region()
            here = touched[key].items
            if any(i["id"] == item["id"] for i in here):
                continue
            check(len(here) < PER_REGION, f"The square around x {key[0] * SIZE}, z {key[1] * SIZE} is full.")
            here.append({"id": item["id"], "slot": item["slot"], "x": item["x"] * 100 - key[0] * SIZE * 100, "y": 0,
                         "z": item["z"] * 100 - key[1] * SIZE * 100, "height": item["height"] * 100, "yaw": item["yaw"] * 10,
                         "pitch": 0, "roll": 0, "flags": int(standing[item["id"]]),
                         **{k: item[k] for k in LABEL if item.get(k)}})
        moved = len(self.scene.instances) - len(kept)
        check(moved, "Everything in this scene acts or is named by a rule. Nothing can move into squares.")
        self.store(models, rows, touched)
        self.scene.instances = kept
        for ident in standing:
            if self.scene.game and ident not in {i["id"] for i in kept}:
                self.scene.game.components.pop(ident, None)
        write(self.path, self.scene.encode())
        return {"moved": moved, "kept": len(kept), "squares": len(rows),
                "message": f"The scene now has a world: {moved} things that only stand there moved into {self.folder.name}. "
                           f"{len(kept)} stayed in the scene."}


def ground_map():
    """Loaded late, because it needs this file."""
    if __package__:
        from . import ground_map as module
    else:
        import ground_map as module
    return module


FLAT = ([0] * SIDE,) * 4


def edges(ground):
    """West, east, north and south side of a square."""
    return (ground[::SIDE], ground[SIDE - 1::SIDE], ground[:SIDE], ground[-SIDE:]) if ground else FLAT


def world(item, key):
    """A thing in metres and degrees, as operations take it."""
    at = {"x": item["x"] + key[0] * SIZE * 100, "z": item["z"] + key[1] * SIZE * 100}
    out = {k: plain({**item, **at}[k], scale) for k, (_, _, scale) in FIELDS.items() if k != "flags"}
    return {**out, "solid": bool(item["flags"] & 1), "shadow": not item["flags"] & 2, "hidden": bool(item["flags"] & 4),
            **{k: item[k] for k in (*LABEL, "acts") if item.get(k)}}


def write(path, data):
    release.atomic_write_text(path, data.decode("ascii"))


def ground(raw):
    """The optional ground map: a square RGBA PNG, at most 1024 pixels wide."""
    check(raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) > 33, "ground.png must be a PNG.")
    width, height, depth, kind = struct.unpack_from(">IIBB", raw, 16)
    check(width == height and 16 <= width <= 1024 and depth == 8 and kind == 6,
          "ground.png must be a square 8-bit RGBA image, 16 to 1024 pixels wide.")
    return width


SECTOR = 8
PAGE = ("index.html", "view.js", "layer.js", "sway.js", "source.js", "models.js", "worker.js", "rules.js", "shader.js", "regions.wasm")


def sectors_of(regions, rows):
    """The squares of a world, eight by eight in one piece, in the order of the index."""
    sectors = {}
    for key in sorted(rows, key=lambda k: (k[1], k[0])):
        raw = pm.read(regions.folder / filename(key), SCENE_LIMIT)
        sectors.setdefault(f"{(key[0] - FIRST) // SECTOR}_{(key[1] - FIRST) // SECTOR}", bytearray()).extend(raw)
    return sectors


def saved_files(root):
    """Like copy-project, omit builds and private top-level state. Bound the saved tree before copying."""
    pending, files, total = [root], {}, 0
    while pending:
        folder = pm.directory(pending.pop())
        with os.scandir(folder) as entries:
            for entry in entries:
                name = entry.name
                private = name.startswith(".") and name != ".parallax-picture.png"
                if name == "__pycache__" or folder == root and (name == "builds" or private):
                    continue
                path = Path(entry.path)
                relative = path.relative_to(root)
                check(len(files) < 65536 and len(relative.parts) <= 32, "Bake accepts at most 65,536 entries and 32 levels of folders.")
                info = entry.stat(follow_symlinks=False)
                directory = stat.S_ISDIR(info.st_mode)
                if directory:
                    pending.append(path)
                else:
                    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"Remove links and special files before baking: {relative}")
                    total += info.st_size
                    check(info.st_size <= 128 << 20 and total <= 2 << 30, "Bake accepts 128 MiB per file and 2 GiB in total.")
                files[relative] = directory, info.st_size, player.generation(info)
    return files


def bake(regions, changes, out, dry_run=False):
    """Materialize the verified removal set in a new editable project. Caller holds the source lock."""
    root = regions.root
    out = Path(out)
    check(re.fullmatch(pm.NAME, out.name), "Choose a project name starting with a letter.")
    out = pm.directory(out.parent.resolve(strict=True)) / out.name
    check(not out.is_relative_to(root), "Choose a new folder outside the source project.")
    check(not os.path.lexists(out), "The destination already exists. Choose an unused project name.")
    parent_id, source_id = out.parent.stat(), root.stat()
    check(regions.exists(), "This scene has no indexed world.")
    data = pm.read(Path(changes), 1100)
    check(len(data) >= 76 and data.startswith(b"PXRMOV01"), "Choose a PXRMOV01 removal checkpoint.")
    # Avoid copying a large project for a checkpoint that clearly belongs to
    # another world. Blood verifies the complete checkpoint on the staged copy.
    digest = hashlib.sha256(pm.read(regions.folder / INDEX, INDEX_LIMIT)).digest()
    check(data[8:40] == digest, "The checkpoint belongs to another world revision. Reopen the original project.")
    scene = regions.path.relative_to(root).as_posix()
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".regions-bake-") as folder:
        work = Path(folder)
        staged = work / "project"
        staged.mkdir()
        snapshot = saved_files(root)
        for relative, (directory, size, version) in snapshot.items():
            target = staged / relative
            if directory:
                target.mkdir()
            elif size == 0:
                target.touch(exist_ok=False)
            else:
                token, _ = player.read_source(root, relative.as_posix(), "", 128 << 20, target=target)
                check(token[0] == version, f"Source changed during bake: {relative}")
        stage = Regions(staged, scene)
        player.check_world(staged, scene)
        # The headless verifier in Blood always opens the first scene. Select
        # this level only on the private copy and restore the manifest exactly.
        manifest = staged / "parallax.json"
        select = stage.path != stage.project.path
        if select:
            single = dict(stage.project.doc, scene=scene)
            single.pop("levels", None)
            manifest.write_bytes(json.dumps(single, ensure_ascii=False, separators=(",", ":")).encode())
        source, verified = work / "request.pxrm", work / "verified.pxrm"
        source.write_bytes(data)
        try:
            pm.invoke(SDK, [SDK / "bin" / ("parallax" + pm.EXT), "--world", staged, "--changes", source,
                            "--save-changes", verified], "Cannot apply the removal checkpoint. ")
        except subprocess.TimeoutExpired:
            raise ValueError("The checkpoint verifier timed out. No project was published.") from None
        if select:
            manifest.write_bytes(stage.project.meta)
        check(pm.read(verified, 1100) == data, "Unexpected checkpoint format.")
        ids = [ident for ident, _ in struct.iter_unpack("<II", data[44:-32])]
        check(ids, "The checkpoint has no removals to bake.")
        result = stage.apply([{"op": "remove", "id": ident} for ident in ids])
        project = pm.Project(staged)
        for path in project.files():
            if os.path.lexists((staged / path).with_suffix(".world")):
                player.check_world(staged, path)
        if project.doc.get("play") == "game":
            _, issues = pm.game_module().pack(SDK, project, work)
            check(not issues, pm.game_module().told(issues))
        check(os.path.samestat(source_id, root.lstat()) and saved_files(root) == snapshot
              and pm.Project(root).revision == regions.project.revision,
              "Source changed during bake. Retry with the current project and checkpoint.")
        check(os.path.samestat(parent_id, out.parent.lstat()), "Destination folder moved during bake.")
        result.update(project=out.name, scene=scene, removed=ids, dry_run=dry_run,
                      base_revision=regions.project.revision, base_index=data[8:40].hex(),
                      index=release.sha256_file(stage.folder / INDEX))
        if not dry_run:
            player.publish(staged, out)
            result["revision"] = project.revision
        return result


def web(sdk, root, out):
    """Export a world for a static host. Eight by eight squares share a file."""
    out = Path(out).absolute()
    check(not out.exists(), "Choose an unused folder for the export.")
    regions = Regions(root)
    problems = regions.problems()
    check(not problems, problems[0] if problems else "")
    models, rows = regions.index()
    files = {name: pm.read(sdk / "browser/regions" / name, 8 << 20) for name in PAGE}

    def add(stem, suffix, data):
        # The name carries the content, so a host may cache it for ever.
        name = f"{stem}.{hashlib.sha256(data).hexdigest()[:12]}{suffix}"
        files["world/" + name] = data
        return name

    sectors = sectors_of(regions, rows)
    manifest = {"schema": 2, "name": regions.project.doc["project"],
                "index": add("index", ".pxr", pm.read(regions.folder / INDEX, INDEX_LIMIT)),
                "sectors": {name: add("s" + name, ".pxw", bytes(data)) for name, data in sectors.items()},
                "models": []}
    for i, path in enumerate(regions.project.models()):
        data = pm.read(path, pm.MODEL_LIMIT)
        manifest["models"].append({"file": add(f"m{i}", ".glb", data), "sha256": hashlib.sha256(data).hexdigest()})
    if (regions.folder / GROUND).exists():
        manifest["ground"] = add("ground", ".png", pm.read(regions.folder / GROUND, GROUND_LIMIT))
    files["world/world.json"] = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".regions-web-") as temp:
        staged = Path(temp) / "web"
        for name, data in files.items():
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        staged.rename(out)
    return {"web": str(out), "files": len(files), "bytes": sum(map(len, files.values())), "sectors": len(sectors)}


def serve(folder, port, host, slow=0):
    """A small static server with the types that modules and Wasm need."""
    import time
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    class Handler(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".wasm": "application/wasm",
                          ".pxw": "application/octet-stream", ".pxr": "application/octet-stream", ".glb": "model/gltf-binary"}

        def do_GET(self):
            time.sleep(slow / 1000)  # stands in for a distant host
            super().do_GET()

        def end_headers(self):
            hashed = re.search(r"/world/.+\.[0-9a-f]{12}\.[a-z]+$", self.path)
            self.send_header("Cache-Control", "public, max-age=31536000, immutable" if hashed else "no-cache")
            super().end_headers()

        def list_directory(self, path):
            self.send_error(404)

        def log_message(self, *args):
            pass

    check((folder / "world/world.json").is_file(), "Choose a folder made by tools/regions.py web.")
    server = ThreadingHTTPServer((host, port), lambda *a: Handler(*a, directory=str(folder)))
    print(f"http://{host}:{server.server_port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("info", "Describe the world."), ("check", "Report every problem."),
                       ("index", "Measure all squares again after changing files or models by hand."),
                       ("grow", "Move what only stands there out of the scene into squares.")):
        commands.add_parser(name, help=text).add_argument("project", type=Path)
    edit = commands.add_parser("apply", help="Apply a JSON list of operations from standard input.")
    edit.add_argument("project", type=Path)
    find = commands.add_parser("find", help="List things near a point.")
    find.add_argument("project", type=Path)
    for name in ("x", "z", "radius"):
        find.add_argument(name, type=float)
    copy = commands.add_parser("bake", help="Apply a removal checkpoint to a new editable project.")
    copy.add_argument("project", type=Path)
    copy.add_argument("changes", type=Path)
    copy.add_argument("--out", type=Path, required=True)
    copy.add_argument("--revision", help="Require the base_revision returned by a preview.")
    copy.add_argument("--dry-run", action="store_true", help="Check the copy and report IDs without publishing.")
    for name in ("info", "check", "index", "grow", "apply", "find", "bake"):
        commands.choices[name].add_argument("--scene", help="A level of the game, such as level2.pxs (default: the first scene)")
    make = commands.add_parser("generate", help="Create a large test world as a new project.")
    make.add_argument("out", type=Path)
    make.add_argument("--side", type=int, default=32, help="Squares along one side, 2 to 64 (default 32, 4096 m)")
    make.add_argument("--seed", type=int, default=7)
    make.add_argument("--dense", action="store_true", help="Fill nearly every square, to test the limits")
    make.add_argument("--models", type=int, default=8, help="8 to 512, in steps of 8 (default 8)")
    export = commands.add_parser("web", help="Export a browser version for a static host.")
    export.add_argument("project", type=Path)
    export.add_argument("--out", type=Path, required=True)
    host = commands.add_parser("serve", help="Serve an exported world.")
    host.add_argument("web", type=Path)
    host.add_argument("--port", type=int, default=0)
    host.add_argument("--slow", type=int, choices=range(0, 5001), default=0, metavar="MS", help="Delay every answer")
    host.add_argument("--host", default="127.0.0.1", help="Use 0.0.0.0 only to test on a phone in your own network")
    args = parser.parse_args()
    try:
        if args.command == "serve":
            serve(args.web.resolve(), args.port, args.host, args.slow)
            return 0
        if args.command == "generate":
            if __package__:
                from . import region_world
            else:
                import region_world
            result = region_world.generate(SDK, args.out, args.side, args.seed, args.dense, args.models)
        else:
            root = args.project.resolve()
            with pm.lock(root, write=args.command in ("index", "apply", "grow")):
                regions = Regions(root, getattr(args, "scene", None))
                if args.command == "check":
                    result = {"ok": not (problems := regions.problems()), "problems": problems}
                elif args.command == "find":
                    check(0 < args.radius <= 1000, "Use a radius from 1 to 1000 m.")
                    result = regions.find(args.x, args.z, args.radius)
                elif args.command == "web":
                    result = web(SDK, root, args.out)
                elif args.command == "apply":
                    result = regions.apply(json.load(sys.stdin))
                elif args.command == "bake":
                    regions.project.expect(args.revision)
                    result = bake(regions, args.changes, args.out, args.dry_run)
                elif args.command == "grow":
                    result = regions.grow()
                else:
                    if args.command == "index":
                        regions.rebuild()
                    result = regions.describe()
        print(json.dumps(result, indent=1))
        return 0 if args.command != "check" or result["ok"] else 1
    except (ValueError, OSError, KeyError, struct.error) as error:
        print(f"regions: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
