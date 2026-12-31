"""The picture of the ground of a large world, ground.png: the operation paint of project_patch. See WORLD.md, "Paths and woods".

Red is nearness to the middle of a road, 32 m to a full range. Green is the tone of the meadow, blue the metres into water
and alpha the woods. A private chunk behind the header says where the picture lies, so it stays there when the world grows.
A picture without one, made by hand or by an older version, covers the squares of the index.
"""
import math
import struct
import zlib

if __package__:
    from . import project_mcp as pm, px_release as release, regions as rg
else:
    import project_mcp as pm
    import px_release as release
    import regions as rg

check = pm.check
CHUNK, SIDE = b"pxPl", 1024
BARE = bytes((0, 128, 0, 20))      # what hosts show without a picture
EDGE = 3.65                        # look.glsl: this far from the middle of a road the earth is half gone
REACH, FADE = 14.0, 4.0            # a road is known this far beyond its edge, and then forgotten over so many metres
SHADE = 2.0                        # woods begin and end over this many metres
STEPS = 8                          # pieces of the curve between two points


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def place_of(raw):
    """West side, north side and width in metres, or None."""
    if len(raw) < 57 or raw[33:41] != struct.pack(">I", 12) + CHUNK:
        return None
    x, z, width = struct.unpack_from(">iii", raw, 41)
    check(width > 0, "ground.png has a wrong place.")
    return x / 1000, z / 1000, width / 1000


def bounds(rows):
    """Where a picture without a place lies."""
    xs, zs = [k[0] for k in rows] or [0], [k[1] for k in rows] or [0]
    return min(xs) * rg.SIZE - rg.HALF, min(zs) * rg.SIZE - rg.HALF, (max(xs) - min(xs) + 1) * rg.SIZE


def stamped(raw, place):
    """The same picture, held where it lies."""
    return raw[:33] + chunk(CHUNK, struct.pack(">iii", *(round(v * 1000) for v in place))) + raw[33:]


def hold(folder, before, after):
    """The world grows or shrinks: a picture without a place keeps the one it had. True when that needed a change."""
    file = folder / rg.GROUND
    if not file.is_file() or bounds(before) == bounds(after):
        return False
    raw = pm.read(file, rg.GROUND_LIMIT)
    rg.ground(raw)
    if place_of(raw):
        return False
    release.atomic_write_bytes(file, stamped(raw, bounds(before)))
    return True


def unpack(raw):
    """The four channels of a picture that rg.ground accepts."""
    side = rg.ground(raw)
    check(not raw[28], "Save ground.png without interlacing.")
    data, at = bytearray(), 8
    while at + 12 <= len(raw):
        size, name = struct.unpack_from(">I4s", raw, at)
        if name == b"IDAT":
            data += raw[at + 8:at + 8 + size]
        at += 12 + size
    line = side * 4
    try:
        data = zlib.decompressobj().decompress(bytes(data), (line + 1) * side)
    except zlib.error:
        data = b""
    check(len(data) == (line + 1) * side, "ground.png is damaged.")
    out, before = bytearray(), bytes(line)
    for y in range(side):
        method, row = data[y * (line + 1)], bytearray(data[y * (line + 1) + 1:(y + 1) * (line + 1)])
        check(method <= 4, "ground.png is damaged.")
        if method == 2:
            row = bytearray(a + b & 255 for a, b in zip(row, before))
        elif method:
            for n in range(line):
                a, c = (row[n - 4], before[n - 4]) if n >= 4 else (0, 0)
                b = before[n]
                if method == 1:
                    add = a
                elif method == 3:
                    add = (a + b) // 2
                else:
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    add = a if pa <= pb and pa <= pc else b if pb <= pc else c
                row[n] = row[n] + add & 255
        out += row
        before = row
    return side, out


class Picture:
    def __init__(self, x, z, width, side, data=None):
        self.x, self.z, self.width, self.side = x, z, width, side
        self.data = data if data is not None else bytearray(BARE * (side * side))

    @property
    def pixel(self):
        return self.width / self.side

    def encode(self):
        line = self.side * 4
        rows, before = bytearray(), bytes(line)
        for y in range(self.side):
            row = bytes(self.data[y * line:(y + 1) * line])
            if row == before:
                rows += b"\2" + bytes(line)
            else:
                rows += b"\0" + row
            before = row
        header = struct.pack(">IIBBBBB", self.side, self.side, 8, 6, 0, 0, 0)
        raw = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b"")
        return stamped(raw, (self.x, self.z, self.width))

    def halved(self):
        """Half as many pixels for the same land."""
        side, data = self.side // 2, bytearray()
        for y in range(side):
            a, b = (self.data[(y * 2 + k) * self.side * 4:(y * 2 + k + 1) * self.side * 4] for k in (0, 1))
            row = bytearray(side * 4)
            for c in range(4):
                row[c::4] = bytes((p + q + r + s + 2) >> 2 for p, q, r, s in zip(a[c::8], a[c + 4::8], b[c::8], b[c + 4::8]))
            data += row
        return Picture(self.x, self.z, self.width, side, data)

    def covering(self, low_x, low_z, high_x, high_z):
        """This picture, wide enough for more land. Nothing in it moves, and it gets coarser only when it would be too large."""
        if low_x >= self.x and low_z >= self.z and high_x <= self.x + self.width and high_z <= self.z + self.width:
            return self
        old = self
        while True:
            pixel = old.pixel
            left, top = (max(0, math.ceil((at - low) / pixel)) for at, low in ((old.x, low_x), (old.z, low_z)))
            wide = max(left + old.side + max(0, math.ceil((high_x - old.x - old.width) / pixel)),
                       top + old.side + max(0, math.ceil((high_z - old.z - old.width) / pixel)))
            if wide <= SIDE:
                break
            if old.side % 2:       # An odd line at the far edges would be lost.
                old = old.wider(old.side + 1, 0, 0)
            old = old.halved()
            check(old.side >= 16, "This lies too far from the rest of the ground picture.")
        return old.wider(wide, left, top)

    def wider(self, side, left, top):
        new = Picture(self.x - left * self.pixel, self.z - top * self.pixel, side * self.pixel, side)
        for y in range(self.side):
            to = ((top + y) * side + left) * 4
            new.data[to:to + self.side * 4] = self.data[y * self.side * 4:(y + 1) * self.side * 4]
        return new

    def paint(self, kind, line, half):
        """Along the line, half metres to each side."""
        far = half + (REACH + FADE if kind == "path" else EDGE + SHADE if kind == "grass" else SHADE)
        near, pixel, side = {}, self.pixel, self.side
        for (ax, az), (bx, bz) in zip(line, line[1:] or line):
            dx, dz = bx - ax, bz - az
            long = dx * dx + dz * dz
            first, last = (min(max(math.floor((v - self.x) / pixel), 0), side - 1) for v in (min(ax, bx) - far, max(ax, bx) + far))
            for v in range(max(math.floor((min(az, bz) - far - self.z) / pixel), 0), min(math.floor((max(az, bz) + far - self.z) / pixel), side - 1) + 1):
                z = self.z + (v + .5) * pixel - az
                for u in range(first, last + 1):
                    x = self.x + (u + .5) * pixel - ax
                    t = (x * dx + z * dz) / long if long else 0
                    t = 0 if t < 0 else 1 if t > 1 else t
                    away, at = (x - t * dx) ** 2 + (z - t * dz) ** 2, v * side + u
                    if away < near.get(at, far * far):
                        near[at] = away
        data = self.data
        for at, away in near.items():
            out, at = math.sqrt(away) - half, at * 4      # metres beyond the edge
            if kind == "path":
                road = max(0, out + EDGE)
                value = round((1 - road / 32) * 255 * min(1, (REACH + FADE - out) / FADE))
                data[at] = max(data[at], value)
            elif kind == "forest":
                data[at + 3] = max(data[at + 3], round(BARE[3] + (255 - BARE[3]) * min(1, max(0, (SHADE - out) / (2 * SHADE)))))
            else:
                # As far from every road as the edge of this place is.
                data[at] = min(data[at], max(0, round((1 - max(0, EDGE + SHADE - out) / 32) * 255)))
                part = min(1, max(0, (SHADE - out) / (2 * SHADE)))
                data[at + 3] = round(data[at + 3] + (min(data[at + 3], BARE[3]) - data[at + 3]) * part)


def curve(points):
    """A smooth line through the points."""
    if len(points) < 3:
        return points
    out = [points[0]]
    for i in range(len(points) - 1):
        a, b, c, d = points[max(i - 1, 0)], points[i], points[i + 1], points[min(i + 2, len(points) - 1)]
        for n in range(1, STEPS + 1):
            t = n / STEPS
            out.append(tuple(((2 * q) + (r - p) * t + (2 * p - 5 * q + 4 * r - s) * t * t + (3 * q - p - 3 * r + s) * t ** 3) / 2
                             for p, q, r, s in zip(a, b, c, d)))
    return out


def load(world, rows):
    file = world.folder / rg.GROUND
    if not file.is_file():
        return None
    raw = pm.read(file, rg.GROUND_LIMIT)
    side, data = unpack(raw)
    return Picture(*(place_of(raw) or bounds(rows)), side, data)


def paint(world, operations):
    """Apply operations paint in order. Returns what the picture covers now."""
    if world.exists():
        rows = world.index()[1]
    else:
        models, rows = world.models(), {}
        world.number(rows, [i["id"] for i in world.scene.instances])
        world.folder.mkdir(exist_ok=True)
        rg.write(world.folder / rg.INDEX, rg.encode_index(models, rows, world.next_id))
    picture, finest = load(world, rows), 200
    for op in operations:
        half = op["width"] / 2
        line = curve([tuple(p) for p in op["points"]])
        margin = half + REACH + FADE
        low, high = ([f(p[k] for p in line) for k in (0, 1)] for f in (min, max))
        area = (low[0] - margin, low[1] - margin, high[0] + margin, high[1] + margin)
        if picture is None:
            check(op["kind"] != "grass", "grass takes paths and forest floor away, and this level has none yet.")
            x, z = (math.floor(v / 16) * 16 for v in area[:2])
            width = max(math.ceil((area[2] - x) / 16), math.ceil((area[3] - z) / 16)) * 16
            fine = next(s for s in (4, 2, 1, .5, .25, .125) if width * s <= SIDE)
            picture = Picture(x, z, width, int(width * fine))
        elif op["kind"] != "grass":
            picture = picture.covering(*area)
        picture.paint(op["kind"], line, half)
        finest = min(finest, op["width"] if op["kind"] == "path" else 200)
    release.atomic_write_bytes(world.folder / rg.GROUND, picture.encode())
    out = {"x": picture.x, "z": picture.z, "width": picture.width, "metres_per_pixel": round(picture.pixel, 3)}
    if picture.pixel > finest * .75:
        out["note"] = (f"The picture of the ground has {out['metres_per_pixel']:g} m to a pixel, so a path of {finest:g} m looks blurred. "
                       "It is sharper in a smaller area, or with a wider path.")
    return out
