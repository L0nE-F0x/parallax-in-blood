"""The shape of the land in a large world: the operation land of project_patch. See WORLD.md, "Land with a shape".

Heights stand every two metres in whole centimetres. An edit works on a grid over the whole world, so a height on the
edge of a square goes into every square that has it and no seam can open.
"""
import math
import struct
import zlib

if __package__:
    from . import project_mcp as pm, regions as rg
else:
    import project_mcp as pm
    import regions as rg

check = pm.check
# What each needs and may have beside x, z and radius, or points and width.
USES = {"raise": ({"height"}, {"falloff"}), "lower": ({"height"}, {"falloff"}), "level": (set(), {"height", "falloff"}),
        "smooth": (set(), {"size", "falloff"}), "noise": ({"height"}, {"size", "seed", "falloff"}),
        "picture": ({"file", "height"}, {"low", "falloff"}), "clear": (set(), {"falloff"}),
        "slope": (set(), {"falloff"}), "carve": ({"depth"}, {"falloff"})}
LINES = ("slope", "carve")
CELLS = rg.SIZE // rg.CELL            # in one square
LOW, HIGH = rg.FIRST * CELLS - CELLS // 2, rg.LAST * CELLS + CELLS // 2  # the first and last line of heights
STEEP = 1.2                           # play/terrain.blood: nobody walks up more than this
PIXELS = 2049


def verify(op):
    """What the published schema cannot say."""
    kind = op["do"]
    need, may = USES[kind]
    line = kind in LINES
    need = need | ({"points", "width"} if line else {"x", "z", "radius"})
    have = op.keys() - {"op", "do"}
    check(need <= have, f"land {kind} also needs {', '.join(sorted(need - have))}.")
    check(have <= need | may, f"land {kind} takes no {', '.join(sorted(have - need - may))}. It has {', '.join(sorted(need | may))}.")
    for at, point in enumerate(op.get("points", ())):
        check(all(type(v) in (int, float) and math.isfinite(v) for v in point) and max(map(abs, point[:2])) <= 4096,
              f"Point {at} must lie within 4096 m.")
        check(len(point) == 2 or -50 <= point[2] <= 200, f"Point {at} has a height outside -50 to 200 m.")


def smoothstep(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def weight(away, reach, falloff):
    """1 in the middle, 0 at the edge."""
    if away >= reach:
        return 0.0
    return 1.0 if away <= reach * (1 - falloff) else smoothstep((reach - away) / (reach * falloff))


class Land:
    """Heights of a world by line numbers: line i lies at 2 * i metres. Values are centimetres."""

    def __init__(self, world):
        self.world = world
        self.models, self.rows = world.index() if world.exists() else (world.models(), {})
        self.squares, self.changed = {}, set()

    def square(self, key):
        if key not in self.squares:
            region = self.world.read(key)[0] if key in self.rows else rg.Region()
            self.squares[key] = region
        return self.squares[key]

    @staticmethod
    def homes(i, k):
        """The squares that hold this height, each with its place there."""
        xs, zs = ([(v, n) for v in {(line + CELLS // 2) // CELLS, (line + CELLS // 2 - 1) // CELLS}
                   for n in [line + CELLS // 2 - v * CELLS] if rg.FIRST <= v <= rg.LAST] for line in (i, k))
        return [((rx, rz), n * rg.SIDE + m) for rx, m in xs for rz, n in zs]

    def get(self, i, k):
        i, k = (min(max(v, LOW), HIGH) for v in (i, k))
        key = tuple(min((v + CELLS // 2) // CELLS, rg.LAST) for v in (i, k))
        ground = self.square(key).ground
        return ground[(k + CELLS // 2 - key[1] * CELLS) * rg.SIDE + i + CELLS // 2 - key[0] * CELLS] if ground else 0

    def set(self, i, k, value):
        value = math.floor(value + 0.5)
        if not (LOW <= i <= HIGH and LOW <= k <= HIGH) or value == self.get(i, k):
            return
        check(rg.LOWEST <= value <= rg.HIGHEST, f"The land at x {i * 2}, z {k * 2} would lie at {value / 100:g} m. "
              f"It can go from {rg.LOWEST // 100} to {rg.HIGHEST // 100} m.")
        for key, at in self.homes(i, k):
            region = self.square(key)
            if region.ground is None:
                region.ground = [0] * rg.SIDE ** 2
            region.ground[at] = value
            self.changed.add(key)

    def at(self, x, z):
        """Metres, by the rule that feet and picture have."""
        i, k = math.floor(x / 2), math.floor(z / 2)
        u, v = x / 2 - i, z / 2 - k
        a, b, c, d = self.get(i, k), self.get(i + 1, k), self.get(i, k + 1), self.get(i + 1, k + 1)
        return (a + u * (b - a) + v * (c - a) if u + v <= 1 else d + (1 - u) * (c - d) + (1 - v) * (b - d)) / 100

    def around(self, x, z, radius):
        """Every height in a circle with its distance."""
        for k in range(max(LOW, math.ceil((z - radius) / 2)), min(HIGH, math.floor((z + radius) / 2)) + 1):
            for i in range(max(LOW, math.ceil((x - radius) / 2)), min(HIGH, math.floor((x + radius) / 2)) + 1):
                away = math.hypot(i * 2 - x, k * 2 - z)
                if away < radius:
                    yield i, k, away

    def store(self):
        """Write the squares that changed. Land without a height, and nothing on it, needs none."""
        for key in self.changed:
            region = self.squares[key]
            if region.ground and not any(region.ground):
                region.ground = None
        touched = {key: self.squares[key] for key in self.changed}
        kept = {key: region for key, region in touched.items() if key in self.rows or not region.empty()}
        if kept:
            self.world.number(self.rows, [i["id"] for i in self.world.scene.instances])
            self.world.store(self.models, self.rows, kept)
        return sorted(kept)


def shape(world, operations, picture=None):
    """Apply operations land in order. Returns what the land is like where they worked."""
    land = Land(world)
    for op in operations:
        verify(op)
        {"slope": slope, "carve": carve, "smooth": smooth, "picture": image}.get(op["do"], hill)(land, op, picture)
    check(land.changed, "This changes nothing of the land.")
    low, high, steep, where = math.inf, -math.inf, 0.0, None
    for key in land.changed:
        ground = land.squares[key].ground
        for at, h in enumerate(ground):
            low, high = min(low, h), max(high, h)
            east = abs(ground[at + 1] - h) if at % rg.SIDE < rg.SIDE - 1 else 0
            south = abs(ground[at + rg.SIDE] - h) if at < rg.SIDE * (rg.SIDE - 1) else 0
            if east * east + south * south > steep:
                steep = east * east + south * south
                where = [(at % rg.SIDE) * 2 - rg.HALF + key[0] * rg.SIZE, at // rg.SIDE * 2 - rg.HALF + key[1] * rg.SIZE]
    squares = land.store()
    grade = math.sqrt(steep) / 200
    out = {"squares": len(squares), "low": low / 100, "high": high / 100, "steepest_degrees": round(math.degrees(math.atan(grade)))}
    if grade > STEEP:
        out["note"] = f"Around x {where[0]}, z {where[1]} the land is too steep to walk up (over 50 degrees). Use smooth or a wider radius if a way leads there."
    return out, squares


def hill(land, op, _):
    kind, (x, z, radius) = op["do"], (op[k] for k in ("x", "z", "radius"))
    falloff = op.get("falloff", 0.4 if kind in ("level", "clear", "noise") else 1)
    height = op.get("height", 0) * (-100 if kind == "lower" else 100)
    if kind == "level" and "height" not in op:
        height = land.at(x, z) * 100
    size, seed = op.get("size", 60), op.get("seed", 1)
    for i, k, away in land.around(x, z, radius):
        w, h = weight(away, radius, falloff), land.get(i, k)
        if kind in ("level", "clear"):
            h += (height - h) * w
        else:
            h += height * w * (rolling(i * 2, k * 2, size, seed) if kind == "noise" else 1)
        land.set(i, k, h)


def grain(i, k, seed):
    """-1 to 1 for a point of a grid."""
    n = (i * 374761393 + k * 668265263 + seed * 2147483647 + 1013904223) & 0xffffffff
    n = ((n ^ n >> 13) * 1274126177) & 0xffffffff
    n = ((n ^ n >> 16) * 2246822519) & 0xffffffff
    return ((n ^ n >> 13) & 0xffffff) / 0x7fffff - 1


def rolling(x, z, size, seed):
    """Smooth hills with smaller ones on them, about -1 to 1. Nothing is finer than four metres."""
    total, share, all_shares = 0.0, 1.0, 0.0
    for octave in range(5):
        if size < 4:
            break
        # Each layer is turned, or the hills would stand in rows.
        c, s = ((1, 0), (.8, .6), (.28, .96), (-.352, .936), (-.8432, .5376))[octave]
        u, v = (x * c - z * s) / size, (x * s + z * c) / size
        i, k = math.floor(u), math.floor(v)
        fu, fv = smoothstep(u - i), smoothstep(v - k)
        a, b, d, e = (grain(i + p, k + q, seed + octave * 101) for q in (0, 1) for p in (0, 1))
        total += share * ((a + (b - a) * fu) * (1 - fv) + (d + (e - d) * fu) * fv)
        all_shares += share
        size, share = size / 2.2, share * .42
    return total / all_shares * 1.4 if all_shares else 0.0


def smooth(land, op, _):
    """Mix each height with the mean around it, three times, which is close to a bell curve."""
    x, z, radius = op["x"], op["z"], op["radius"]
    reach = max(1, round(op.get("size", 12) / 4 / 1.5))
    inside = {(i, k): away for i, k, away in land.around(x, z, radius)}
    if not inside:
        return
    edge = 3 * reach
    i0, i1 = min(i for i, _ in inside) - edge, max(i for i, _ in inside) + edge
    k0, k1 = min(k for _, k in inside) - edge, max(k for _, k in inside) + edge
    rows = [[float(land.get(i, k)) for i in range(i0, i1 + 1)] for k in range(k0, k1 + 1)]

    def blur(row):
        last, out = len(row) - 1, []
        total = sum(row[min(max(n, 0), last)] for n in range(-reach, reach + 1))
        for n in range(last + 1):
            out.append(total / (2 * reach + 1))
            total += row[min(n + reach + 1, last)] - row[max(n - reach, 0)]
        return out

    for _ in range(3):
        rows = list(map(list, zip(*map(blur, map(list, zip(*map(blur, rows)))))))
    for (i, k), away in inside.items():
        h = land.get(i, k)
        land.set(i, k, h + (rows[k - k0][i - i0] - h) * weight(away, radius, op.get("falloff", .4)))


def along(op):
    """Every height near the line with its distance and how far along the line it is, once each."""
    points, half = op["points"], op["width"] / 2
    near, start = {}, 0.0
    for a, b in zip(points, points[1:]):
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dz)
        check(length > 0, "Two points of the line are the same.")
        for k in range(max(LOW, math.ceil((min(a[1], b[1]) - half) / 2)), min(HIGH, math.floor((max(a[1], b[1]) + half) / 2)) + 1):
            for i in range(max(LOW, math.ceil((min(a[0], b[0]) - half) / 2)), min(HIGH, math.floor((max(a[0], b[0]) + half) / 2)) + 1):
                t = min(max(((i * 2 - a[0]) * dx + (k * 2 - a[1]) * dz) / length, 0), length)
                away = math.hypot(i * 2 - a[0] - dx * t / length, k * 2 - a[1] - dz * t / length)
                if away < half and (away, start + t) < near.get((i, k), (math.inf, 0)):
                    near[i, k] = away, start + t
        start += length
    check(start <= 4000, "The line is longer than 4000 m. Split it.")
    return near, start


def profile(land, op):
    """Heights along the line each metre, in centimetres. Points with a height bind it, the others take the land there."""
    points, out = op["points"], []
    marks, start = [], 0.0
    for n, p in enumerate(points):
        start += math.hypot(p[0] - points[n - 1][0], p[1] - points[n - 1][1]) if n else 0
        marks.append((start, p))
    n = 0
    for s in range(math.floor(start) + 2):
        while n < len(marks) - 2 and s > marks[n + 1][0]:
            n += 1
        (s0, a), (s1, b) = marks[n], marks[n + 1]
        t = min(max((s - s0) / (s1 - s0), 0), 1)
        here = land.at(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        first, second = (p[2] if len(p) == 3 else None for p in (a, b))
        if first is not None and second is not None:
            here = first + (second - first) * t
        elif first is not None:
            here += (first - land.at(*a[:2])) * (1 - t)
        elif second is not None:
            here += (second - land.at(*b[:2])) * t
        out.append(here * 100)
    return out


def level_at(heights, s):
    n = min(int(s), len(heights) - 2)
    return heights[n] + (heights[n + 1] - heights[n]) * (s - n)


def slope(land, op, _):
    """A way over the land: level from side to side, and gentle along the line."""
    near, _length = along(op)
    heights = profile(land, op)
    if not all(len(p) == 3 for p in op["points"]):
        reach, last = max(1, round(op["width"])), len(heights) - 1
        for _ in range(2):
            sums = [0.0]
            for h in heights:
                sums.append(sums[-1] + h)
            heights = [(sums[b + 1] - sums[a]) / (b - a + 1) for n in range(last + 1) for r in [min(reach, n, last - n)] for a, b in [(n - r, n + r)]]
    half, falloff = op["width"] / 2, op.get("falloff", .4)
    for (i, k), (away, s) in near.items():
        h = land.get(i, k)
        land.set(i, k, h + (level_at(heights, s) - h) * weight(away, half, falloff))


def carve(land, op, _):
    """A bed for a brook or a sunken way. Its bottom only falls from the first point to the last, so water would run."""
    near, _length = along(op)
    bottom, least = [], math.inf
    for h in profile(land, op):
        least = min(least, h - op["depth"] * 100)
        bottom.append(least)
    half, falloff = op["width"] / 2, op.get("falloff", .7)
    old = {place: land.get(*place) for place in near}
    for place, (away, s) in near.items():
        h = old[place]
        land.set(*place, h + min(0, level_at(bottom, s) - h) * weight(away, half, falloff))


def image(land, op, read):
    """Black is low and white is height. The longer side is twice the radius. North is at the top."""
    check(read, "A picture of heights needs project_patch.")
    width, tall, pixels = decode(read(op["file"]))
    x, z, radius, falloff = op["x"], op["z"], op["radius"], op.get("falloff", .15)
    low, high = op.get("low", 0) * 100, op["height"] * 100
    step = 2 * radius / max(width, tall)
    half_x, half_z = step * width / 2, step * tall / 2
    for k in range(max(LOW, math.ceil((z - half_z) / 2)), min(HIGH, math.floor((z + half_z) / 2)) + 1):
        for i in range(max(LOW, math.ceil((x - half_x) / 2)), min(HIGH, math.floor((x + half_x) / 2)) + 1):
            u, v = (i * 2 - x + half_x) / step - .5, (k * 2 - z + half_z) / step - .5
            u, v = min(max(u, 0), width - 1), min(max(v, 0), tall - 1)
            a, b = min(int(u), max(width - 2, 0)), min(int(v), max(tall - 2, 0))
            fu, fv, right, below = u - a, v - b, min(a + 1, width - 1), min(b + 1, tall - 1) * width
            top, bottom = pixels[b * width + a], pixels[below + a]
            top += (pixels[b * width + right] - top) * fu
            bottom += (pixels[below + right] - bottom) * fu
            w = weight(abs(i * 2 - x), half_x, falloff) * weight(abs(k * 2 - z), half_z, falloff) if falloff else 1
            h = land.get(i, k)
            land.set(i, k, h + (low + (high - low) * (top + (bottom - top) * fv) - h) * w)


def decode(raw):
    """Brightness 0 to 1 of a PNG with 8 or 16 bits. Colours count by their mean, transparency does not count."""
    check(raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) > 33, "The picture of heights must be a PNG.")
    width, tall, depth, kind, _, _, woven = struct.unpack_from(">IIBBBBB", raw, 16)
    check(2 <= width <= PIXELS and 2 <= tall <= PIXELS, f"The picture of heights has {width} by {tall} pixels. Use 2 to {PIXELS}.")
    check(depth in (8, 16) and kind in (0, 2, 4, 6) and not woven,
          "Save the picture of heights as grey or RGB with 8 or 16 bits, without a palette and not interlaced.")
    channels, data, at = {0: 1, 2: 3, 4: 2, 6: 4}[kind], bytearray(), 8
    while at + 12 <= len(raw):
        size, name = struct.unpack_from(">I4s", raw, at)
        if name == b"IDAT":
            data += raw[at + 8:at + 8 + size]
        at += 12 + size
    pixel, wanted = channels * depth // 8, (width * channels * depth // 8 + 1) * tall
    try:
        data = zlib.decompressobj().decompress(bytes(data), wanted)
    except zlib.error:
        data = b""
    check(len(data) == wanted, "The picture of heights is damaged.")
    out, line, before = [], width * pixel, bytearray(width * pixel)
    colours, top = 3 if channels > 2 else 1, 65535 if depth == 16 else 255
    for y in range(tall):
        method, row = data[y * (line + 1)], bytearray(data[y * (line + 1) + 1:(y + 1) * (line + 1)])
        check(method <= 4, "The picture of heights is damaged.")
        if method == 1:
            for n in range(pixel, line):
                row[n] = row[n] + row[n - pixel] & 255
        elif method == 2:
            row = bytearray(a + b & 255 for a, b in zip(row, before))
        elif method == 3:
            for n in range(line):
                row[n] = row[n] + ((row[n - pixel] if n >= pixel else 0) + before[n]) // 2 & 255
        elif method == 4:
            for n in range(line):
                a, c = (row[n - pixel], before[n - pixel]) if n >= pixel else (0, 0)
                b = before[n]
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[n] = row[n] + (a if pa <= pb and pa <= pc else b if pb <= pc else c) & 255
        values = struct.unpack(f">{line // 2}H", row) if depth == 16 else row
        out += [sum(values[n:n + colours]) / colours / top for n in range(0, len(values), channels)]
        before = row
    return width, tall, out


def reach(world):
    """Lowest and highest land of a world and how many squares have a shape."""
    _, rows = world.index()
    if not world.land:
        return {}
    grounds = [g for key in rows if (g := world.read(key)[0].ground)]
    return {"land": {"squares": len(grounds), "low": min(map(min, grounds)) / 100, "high": max(map(max, grounds)) / 100}} if grounds else {}


def tilt(land, a, b):
    """How far the lower bank lies under the middle of a stream at most between two points, and where."""
    long, out = math.hypot(b[0] - a[0], b[1] - a[1]), (0, 0, 0)
    for n in range(int(long // 4) + 1):
        t = n * 4 / long
        x, z, half = (p + (q - p) * t for p, q in zip(a, b))
        side = [(b[1] - a[1]) / long * half * .6, (a[0] - b[0]) / long * half * .6]
        banks = [land.at(x + s * side[0], z + s * side[1]) for s in (-1, 1)]
        out = max(out, (land.at(x, z) - min(banks), x, z))
    return out


def foot(raw):
    """What a model stands on: the outermost low point in each of 16 directions, as parts of its height from its place."""
    points = []
    rg.model(raw, standing=False, points=points)
    low, high = ([f(p[k] for p in points) for k in range(3)] for f in (min, max))
    tall, out = high[1] - low[1], {}
    for p in points:
        x, y, z = (p[0] - (low[0] + high[0]) / 2) / tall, (p[1] - low[1]) / tall, (p[2] - (low[2] + high[2]) / 2) / tall
        if y < .05:
            side, away = round(math.atan2(z, x) / math.tau * 16) % 16, math.hypot(x, z)
            if away > math.hypot(*out.get(side, (0, 0, 0))[::2]):
                out[side] = x, y, z
    return list(out.values())


def settle(project, world, op):
    """Edits that let things stand in sloping land instead of over it, for the operation settle. Leaning and hung up things stay."""
    models, _ = world.index()
    if not world.land:
        return
    land, feet, paths, group = Land(world), {}, list(project.models()), op.get("group", "")
    for item in world.find(op["x"], op["z"], op["radius"]):
        tall, slot = item["height"], item["slot"]
        if op.get("slot", slot) != slot or group and not f"{item.get('group') or ''}/".startswith(group + "/"):
            continue
        if item["pitch"] or item["roll"] or not -.25 * tall <= item["y"] <= .05 * tall:
            continue
        if slot not in feet:
            feet[slot] = foot(pm.read(paths[slot], pm.MODEL_LIMIT))
        turn = math.radians(item["yaw"])
        c, s, here = math.cos(turn), math.sin(turn), land.at(item["x"], item["z"])
        gaps = [land.at(item["x"] + (c * x + s * z) * tall, item["z"] + (c * z - s * x) * tall) - here - y * tall for x, y, z in feet[slot]]
        y = round(max(-.2 * tall, min(0, *gaps, 0)), 2)
        if y != item["y"]:
            yield {"op": "edit", "id": item["id"], "y": y}


def warnings(project, world):
    """What stands badly on this land."""
    _, rows = world.index()
    if not world.land:
        return
    land = Land(world)
    parts = project.scene.game.components if project.scene.game else {}
    style = project.scene.game.settings.get("ground_style") if project.scene.game else None
    if style in ("none", 5):
        yield {"code": "land", "message": "The land has heights, but ground_style is none, so nobody stands on it. Choose another ground_style."}
        return
    for item in project.scene.instances:
        part = parts.get(item["id"])
        if not part or "template" in part["flags"] or part["role"] == "scenery":
            continue
        x, z = item["x"], item["z"]
        grade = math.hypot(land.at(x + 1, z) - land.at(x - 1, z), land.at(x, z + 1) - land.at(x, z - 1)) / 2
        if grade > STEEP:
            yield {"code": "land", "id": item["id"], "message": f"{part['role']} {item['id']} stands on land too steep to walk up "
                   f"({round(math.degrees(math.atan(grade)))} degrees) at x {x}, z {z}. Use land level or smooth there."}
    beds = project.scene.game.systems.get("beds", []) if project.scene.game else []
    for number in sorted({row["stream"] for row in beds}):
        line = [[row[k] / 10 for k in ("x", "z", "width")] for row in beds if row["stream"] == number]
        worst = max((tilt(land, a, b) for a, b in zip(line, line[1:])), default=(0, 0, 0))
        if worst[0] > .5:
            yield {"code": "land", "message": f"Stream {number} lies across a slope: around x {worst[1]:.0f}, z {worst[2]:.0f} one bank is {worst[0]:.1f} m "
                   f"lower than the water, which runs out there. Level its way with land slope, the same points and width {2 * max(p[2] for p in line):.0f} m."}
    told = 0
    for key in rows:
        region = world.read(key)[0]
        if not region.ground or told >= 8:
            continue
        for item in region.items:
            if not item["flags"] & 1 or item["pitch"] or item["roll"] or item["y"] < 0:
                continue
            # A tree stands on its trunk, not on its crown.
            model = land.models[item["slot"]]
            low = [min((part[n] for part in model["parts"]), default=-model[k]) for n, k in ((0, "half_x"), (2, "half_z"))]
            high = [max((part[n + 3] for part in model["parts"]), default=model[k]) for n, k in ((0, "half_x"), (2, "half_z"))]
            size = [max(-a, b) * item["height"] / 1000000 for a, b in zip(low, high)]
            if min(size) < 1:
                continue
            place = [item["x"] / 100 + key[0] * rg.SIZE, item["z"] / 100 + key[1] * rg.SIZE]
            here = land.at(*place)
            turn = math.radians(item["yaw"] / 10)
            c, s = math.cos(turn), math.sin(turn)
            corners = [land.at(place[0] + c * u * size[0] + s * v * size[1], place[1] - s * u * size[0] + c * v * size[1]) for u in (-1, 1) for v in (-1, 1)]
            gap = here + item["y"] / 100 - min(corners)
            if gap > .5:
                told += 1
                yield {"code": "land", "id": item["id"], "message": f"Thing {item['id']} at x {place[0]:g}, z {place[1]:g} hangs {gap:.1f} m over the "
                       "land at one corner. Use the operation settle there, or land level around it."}
                if told >= 8:
                    break
