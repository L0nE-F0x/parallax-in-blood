"""Build a self-contained GLB from a short list of simple shapes.

This is how an agent makes art without files, a modeller or a compiler. A part
names a shape, its full size in metres and where its centre sits. The result is
one mesh with a small colour atlas and one primitive for each distinct finish,
which is the subset that both the native and the browser importer read.
"""
import json
import math
import struct
import zlib

if __package__:
    from .spec import BOOL, array, check, choice, integer, nested, number, obj, pattern, validate
else:
    from spec import BOOL, array, check, choice, integer, nested, number, obj, pattern, validate

SHAPES = ("box", "rounded_box", "cylinder", "cone", "sphere", "capsule", "torus", "wedge", "polygon")
PARTS, COPIES, TRIANGLES, FINISHES = 48, 256, 20000, 16
GENERATOR = "Parallax Kit 1"
VECTOR = array(number(-100, 100), 3, 3)
PART = obj({
    "shape": choice(*SHAPES),
    "size": array(number(0.01, 100), 3, 3, description="Full width X, height Y and depth Z in metres, before rotation"),
    "at": {**VECTOR, "description": "Centre in metres. +Y is up and the front faces +Z. Default 0,0,0"},
    "rotate": array(number(-360, 360), 3, 3, description="Degrees about X, then Y, then Z, around the part's centre"),
    "color": {**pattern("#[0-9a-fA-F]{6}"), "description": "#RRGGBB"},
    "roughness": {**number(0, 1), "description": "0 is a mirror, 1 is chalk. Default 0.6"},
    "metallic": {**number(0, 1), "description": "Default 0"},
    "glow": {**number(0, 1), "description": "Light given off in the part's own colour. Default 0"},
    "bevel": {**number(0, 50), "description": "Edge radius in metres for box, rounded_box, cylinder and cone"},
    "top": {**number(0, 1), "description": "Upper end as a share of the base, for box, cylinder, cone and polygon. "
                                           "A box with top 0 is a pyramid"},
    "tube": {**number(0.01, 100), "description": "Thickness of a torus ring in metres. Default its height"},
    "segments": {**integer(3, 64), "description": "Sides of a round shape. Default 24. Below 10 it shades flat"},
    "smooth": {**BOOL, "description": "Override the shading. false gives crisp facets"},
    "points": array(array(number(-100, 100), 2, 2), 3, 64,
                    description="Outline [x, y] of a polygon seen from the front, scaled to size and extruded along Z"),
    "mirror": {**choice("x", "z"), "description": "Add a mirrored copy across this axis, for arms, legs or eyes"},
    "around": {**integer(2, 32), "description": "Copies spaced evenly around the Y axis, for petals, spokes or posts"},
}, "shape", "size")
MODEL_NAME = {**pattern(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,31}"), "description": "Short name, such as Coin or Stone wall"}
PART_LIST = array(PART, 1, PARTS, description="Shapes that make up the model")
ROUND = {"cylinder", "cone", "sphere", "capsule", "torus"}
OPTIONS = {"bevel": {"box", "rounded_box", "cylinder", "cone"}, "top": {"box", "cylinder", "cone", "polygon"},
           "tube": {"torus"}, "segments": ROUND | {"rounded_box"}, "points": {"polygon"}}


class Surface:
    """Indexed triangles. Rows of (position, normal) keep the authored winding outward."""

    def __init__(self):
        self.points, self.normals, self.faces = [], [], []

    def vertex(self, point, normal):
        self.points.append(point)
        self.normals.append(normal)
        return len(self.points) - 1

    def triangle(self, a, b, c):
        # Poles, tips and merged corners collapse some quads. Skip what has no area.
        n = normal_of(*(self.points[i] for i in (a, b, c)))
        if n:
            self.faces.append((a, b, c))

    def quad(self, a, b, c, d):
        self.triangle(a, b, c)
        self.triangle(a, c, d)

    def flat(self, corners):
        """One planar convex face with its own normal, counter-clockwise from outside."""
        n = next((n for i in range(1, len(corners) - 1) if (n := normal_of(corners[0], corners[i], corners[i + 1]))), None)
        if n:
            ids = [self.vertex(p, n) for p in corners]
            for i in range(1, len(ids) - 1):
                self.triangle(ids[0], ids[i], ids[i + 1])

    def grid(self, rows):
        """Join rows of (point, normal) that run from the bottom up and turn from +X toward +Z."""
        ids = [[self.vertex(*v) for v in row] for row in rows]
        for low, high in zip(ids, ids[1:]):
            for i in range(len(low) - 1):
                self.quad(low[i], high[i], high[i + 1], low[i + 1])


def normal_of(a, b, c):
    u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    length = math.hypot(*n)
    reach = max(map(abs, (*u, *v)), default=0)
    return tuple(k / length for k in n) if length > 1e-9 * reach * reach and length > 1e-14 else None


def unit(v):
    length = math.hypot(*v)
    return tuple(k / length for k in v) if length > 1e-12 else (0.0, 1.0, 0.0)


def turn(n):
    """Exact values on the axes keep opposite sides of a model symmetrical."""
    return [(1, 0), (0, 1), (-1, 0), (0, -1)][n % 4]


def ring(segments):
    steps = []
    for i in range(segments):
        quarter, rest = divmod(4 * i, segments)
        steps.append(turn(quarter) if not rest else (math.cos(math.tau * i / segments), math.sin(math.tau * i / segments)))
    return steps + steps[:1]


def rounded(half, radius, segments):
    """A ball pulled apart by a box: spheres, capsules and rounded boxes are the same surface."""
    s = Surface()
    inner = [max(0.0, h - radius) for h in half]
    n = max(1, round(segments / 4))
    arc = [turn(0), *((math.cos(math.pi / 2 * i / n), math.sin(math.pi / 2 * i / n)) for i in range(1, n)), turn(1)]
    circle = []
    for quarter in range(4):
        # Turn each quarter exactly, so that its two ends meet the next one.
        cos, sin = turn(quarter)
        for c, d in arc:
            x, z = c * cos - d * sin, c * sin + d * cos
            circle.append((x, z, 1 if quarter in (0, 3) else -1, 1 if quarter < 2 else -1))
    circle.append(circle[0])
    levels = [(c, -d, -1) for c, d in reversed(arc)] + [(c, d, 1) for c, d in arc]
    if not inner[1]:
        del levels[n]
    s.grid([[((sx * inner[0] + radius * c * x, sy * inner[1] + radius * y, sz * inner[2] + radius * c * z), (c * x, y, c * z))
             for x, z, sx, sz in circle] for c, y, sy in levels])
    x, z = inner[0], inner[2]
    if x and z:
        for y, corners in ((half[1], [(x, z), (x, -z), (-x, -z), (-x, z)]), (-half[1], [(x, z), (-x, z), (-x, -z), (x, -z)])):
            s.flat([(u, y, v) for u, v in corners])
    return s


def lathe(profile, segments):
    """Turn (radius, y, normal radius, normal y) points around Y, bottom up, and close both ends."""
    s = Surface()
    circle = ring(segments)
    s.grid([[((r * c, y, r * d), (nr * c, ny, nr * d)) for c, d in circle] for r, y, nr, ny in profile])
    for (r, y, *_), up, order in ((profile[-1], 1.0, reversed(circle)), (profile[0], -1.0, circle)):
        if r > 1e-9:
            rim = [s.vertex((r * c, y, r * d), (0.0, up, 0.0)) for c, d in order]
            centre = s.vertex((0.0, y, 0.0), (0.0, up, 0.0))
            for a, b in zip(rim, rim[1:]):
                s.triangle(centre, a, b)
    return s


def profile_of(radius, top, height, bevel):
    """The side of a cylinder or cone, bottom up. A bevel rounds both rims with an arc tangent to the side and the cap."""
    h, slope = height / 2, unit((height, radius - top))
    limit = min(height / 2, radius, top if top else radius) * 0.98
    b = min(bevel, limit)
    if b <= 0:
        return [(radius, -h, *slope), (top, h, *slope)]
    nr, ny = slope
    side = nr * radius - ny * h
    profile = []
    for sign, steps in ((-1, range(4, -1, -1)), (1, range(5))):
        y = sign * (h - b)
        centre = (side - b - ny * y) / nr
        if sign > 0 and (centre < 0 or not top):
            # A tip stays sharp. Rounding it would shorten the cone.
            profile.append((top, h, *slope))
            continue
        edge, cap = math.atan2(ny, nr), sign * math.pi / 2
        for i in steps:
            angle = edge + (cap - edge) * i / 4
            c, d = (0.0, float(sign)) if i == 4 else (math.cos(angle), math.sin(angle))
            profile.append((max(0.0, centre) + b * c, y + b * d, c, d))
    return profile


def torus(radius, tube, segments):
    s = Surface()
    sides = max(6, segments // 2)
    # Counter-clockwise in (outward, up) so the shared grid winding faces out.
    s.grid([[(((radius + tube * c) * a, tube * d, (radius + tube * c) * b), (c * a, d, c * b)) for a, b in ring(segments)]
            for c, d in ring(sides)])
    return s


def prism(low, high, height, smooth):
    """Join a bottom and a top outline, both counter-clockwise seen from above in (x, -z)."""
    s = Surface()
    h = height / 2
    n = len(low)
    sides = [unit((low[(i + 1) % n][1] - low[i][1], 0, low[i][0] - low[(i + 1) % n][0])) for i in range(n)]
    for i in range(n):
        j = (i + 1) % n
        face = [(low[i][0], -h, low[i][1]), (low[j][0], -h, low[j][1]), (high[j][0], h, high[j][1]), (high[i][0], h, high[i][1])]
        flat = next((v for a, b, c in ((0, 1, 2), (0, 2, 3)) if (v := normal_of(face[a], face[b], face[c]))), None)
        if not flat:
            continue
        # Blend gentle bends of a curved outline and keep real corners sharp.
        ends = []
        for other in ((i - 1) % n, j):
            blend = smooth and sum(p * q for p, q in zip(sides[i], sides[other])) > 0.8
            ends.append(unit(tuple(f + q - p for f, p, q in zip(flat, sides[i], [(p + q) / 2 for p, q in zip(sides[i], sides[other])])))
                        if blend else flat)
        s.quad(*(s.vertex(p, ends[k]) for p, k in zip(face, (0, 1, 1, 0))))
    for outline, y, up in ((high, h, 1.0), (low, -h, -1.0)):
        ids = [s.vertex((x, y, z), (0.0, up, 0.0)) for x, z in outline]
        for a, b, c in ears(outline):
            s.triangle(*(ids[k] for k in ((a, b, c) if up > 0 else (a, c, b))))
    return s


def area(outline):
    """Positive when the outline runs counter-clockwise seen from above, where +Z points down the page."""
    return sum(a[1] * b[0] - a[0] * b[1] for a, b in zip(outline, outline[1:] + outline[:1])) / 2


def ears(outline):
    """Triangulate one simple outline. Its size is bounded, so the plain method is fine."""
    left = list(range(len(outline)))

    def cross(a, b, c):
        (ax, az), (bx, bz), (cx, cz) = (outline[k] for k in (a, b, c))
        return (bz - az) * (cx - ax) - (bx - ax) * (cz - az)
    while len(left) > 3:
        for i in range(len(left)):
            a, b, c = left[i - 1], left[i], left[(i + 1) % len(left)]
            if cross(a, b, c) > 1e-12 and not any(
                    min(cross(a, b, p), cross(b, c, p), cross(c, a, p)) >= 0 and outline[p] not in (outline[a], outline[b], outline[c])
                    for p in left if p not in (a, b, c)):
                yield a, b, c
                del left[i]
                break
        else:
            # Only points on a straight line remain around some corner. They add no area.
            i = next((i for i in range(len(left)) if abs(cross(left[i - 1], left[i], left[(i + 1) % len(left)])) <= 1e-12), None)
            check(i is not None, "The outline crosses itself. List the points in order around the shape.")
            del left[i]
    if len(left) == 3 and cross(*left) > 0:
        yield tuple(left)


def crossing(outline):
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    n = len(outline)
    for i in range(n):
        a, b = outline[i], outline[(i + 1) % n]
        for j in range(i + 2, n - (i == 0)):
            c, d = outline[j], outline[(j + 1) % n]
            if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
                return True
    return False


def side(part):
    w, h, _ = part["size"]
    top = part.get("top", 0 if part["shape"] == "cone" else 1)
    return profile_of(w / 2, w / 2 * top, h, part.get("bevel", 0))


def triangles(part):
    """How many triangles solid() will make, worked out before anything is built. Never too few."""
    shape, (w, h, d), segments = part["shape"], part["size"], part.get("segments", 24)
    bevel = part.get("bevel", min(w, h, d) * 0.2 if shape == "rounded_box" else 0)
    if shape == "wedge":
        return 8
    if shape == "torus":
        return 2 * segments * max(6, segments // 2)
    if shape in ("cylinder", "cone"):
        rows = [r for r, *_ in side(part)]
        # A row that shrinks to a point leaves one triangle of each quad. Both ends get a lid.
        return segments * (sum(2 - (a == 0) - (b == 0) for a, b in zip(rows, rows[1:])) + sum(r > 1e-9 for r in (rows[0], rows[-1])))
    if shape == "polygon" or shape in ("box", "rounded_box") and not bevel:
        corners, tip = len(part.get("points", ())) if shape == "polygon" else 4, not part.get("top", 1)
        return (corners if tip else 2 * corners) + (corners - 2) * (1 if tip else 2)
    # The rounded shapes: four quarter turns, joined by flat strips where the box inside has a width.
    if shape in ("sphere", "capsule"):
        x, y, z = False, shape == "capsule" and h > w, False
        segments = max(8, segments)
    else:
        x, y, z = (s / 2 - bevel > 0 for s in (w, h, d))
        segments = part.get("segments", 12)
    n = max(1, round(segments / 4))
    rows = 2 * n + y
    return 4 * n * (2 * rows - 2) + 2 * (x + z) * 2 * rows + 4 * (x and z)


def solid(part):
    """The shape at its final size, centred on the origin."""
    shape = part["shape"]
    for option, shapes in OPTIONS.items():
        check(option not in part or shape in shapes, f"{option} does not apply to a {shape}. Use it with {', '.join(sorted(shapes))}.")
    w, h, d = part["size"]
    segments = part.get("segments", 24)
    smooth = part.get("smooth", segments >= 10)
    if shape in ("box", "rounded_box"):
        bevel = part.get("bevel", min(w, h, d) * 0.2 if shape == "rounded_box" else 0)
        top = part.get("top", 1)
        check(not bevel or top == 1, "A box takes either bevel or top.")
        check(bevel <= min(w, h, d) / 2 + 1e-9, f"bevel is at most half of the smallest side, {min(w, h, d) / 2:g} here.")
        if bevel:
            return rounded((w / 2, h / 2, d / 2), bevel, part.get("segments", 12)), part.get("smooth", True)
        low = [(-w / 2, d / 2), (w / 2, d / 2), (w / 2, -d / 2), (-w / 2, -d / 2)]
        return prism(low, [(x * top, z * top) for x, z in low], h, False), True
    if shape == "wedge":
        s, x, y, z = Surface(), w / 2, h / 2, d / 2
        # Rises from the -Z edge to the +Z edge, like the starter ramp.
        s.flat([(-x, -y, -z), (x, -y, -z), (x, -y, z), (-x, -y, z)])
        s.flat([(-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)])
        s.flat([(-x, -y, -z), (-x, y, z), (x, y, z), (x, -y, -z)])
        s.flat([(-x, -y, -z), (-x, -y, z), (-x, y, z)])
        s.flat([(x, -y, -z), (x, y, z), (x, -y, z)])
        return s, True
    if shape == "polygon":
        check("points" in part, "A polygon needs points, its outline seen from the front.")
        points = [tuple(p) for p in part["points"]]
        check(len(set(points)) == len(points), "The outline repeats a point. Leave out the closing point.")
        spans = [(min(p[i] for p in points), max(p[i] for p in points)) for i in (0, 1)]
        check(all(hi - lo > 1e-6 for lo, hi in spans), "The outline has no area.")
        # Build it lying down with the front on top, then stand it up.
        flat = [tuple(((p[i] - (lo + hi) / 2) / (hi - lo)) * full * sign for i, ((lo, hi), full, sign)
                      in enumerate(zip(spans, (w, h), (1, -1)))) for p in points]
        if area(flat) < 0:
            flat.reverse()
        check(abs(area(flat)) > 1e-9 and not crossing(flat), "The outline crosses itself. List the points in order around the shape.")
        top = part.get("top", 1)
        s = prism(flat, [(x * top, z * top) for x, z in flat], d, part.get("smooth", True))
        s.points = [(x, -z, y) for x, y, z in s.points]
        s.normals = [(x, -z, y) for x, y, z in s.normals]
        return s, True
    # Round shapes are made with a circular section and then stretched along Z.
    if shape == "sphere":
        s, stretch = rounded((0.5, 0.5, 0.5), 0.5, max(8, segments)), (w, h, d)
    elif shape == "capsule":
        check(h >= w, "A capsule stands along Y, so its height must be at least its width. Rotate it to lay it down.")
        s, stretch = rounded((w / 2, h / 2, w / 2), w / 2, max(8, segments)), (1, 1, d / w)
    elif shape == "torus":
        tube = part.get("tube", h)
        check(tube < w / 2, f"The ring is too thick. Keep tube below half the width, {w / 2:g} here.")
        s, stretch = torus(w / 2 - tube / 2, tube / 2, segments), (1, h / tube, d / w)
    else:
        s, stretch = lathe(side(part), segments), (1, 1, d / w)
    s.points = [tuple(p * k for p, k in zip(v, stretch)) for v in s.points]
    s.normals = [unit(tuple(n / k for n, k in zip(v, stretch))) for v in s.normals]
    return s, smooth


def rotation(degrees):
    """Row-major matrix for turns about X, then Y, then Z."""
    (cx, sx), (cy, sy), (cz, sz) = ((math.cos(a), math.sin(a)) if a % 90 else turn(int(a // 90) % 4)
                                    for a in (math.radians(v) if v % 90 else v for v in degrees))
    return ((cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx),
            (sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx),
            (-sy, cy * sx, cy * cx))


def copies(part):
    """Every placement of a part: a rotation, its offset and whether it is mirrored."""
    base = rotation(part.get("rotate", (0, 0, 0)))
    at = part.get("at", (0, 0, 0))
    for k in range(part.get("around", 1)):
        spin = rotation((0, 360 * k / part.get("around", 1), 0))
        basis = tuple(tuple(sum(spin[r][i] * base[i][c] for i in range(3)) for c in range(3)) for r in range(3))
        offset = tuple(sum(spin[r][i] * at[i] for i in range(3)) for r in range(3))
        yield basis, offset, None
        if "mirror" in part:
            yield basis, offset, "xyz".index(part["mirror"])


def facets(s):
    """Give every triangle its own flat normal."""
    out = Surface()
    for face in s.faces:
        out.flat([s.points[i] for i in face])
    return out


def assemble(parts):
    """Join all parts. Each vertex remembers its colour column, and each finish keeps its own faces."""
    points, normals, columns, groups, colours = [], [], [], {}, []
    total = 0
    # Count first. A few numbers can describe more triangles than the machine has memory for.
    each = [part.get("around", 1) * (2 if "mirror" in part else 1) for part in parts]
    check(sum(each) <= COPIES, f"At most {COPIES} parts after mirror and around. This model has {sum(each)}.")
    for index, part in enumerate(parts):
        total += each[index] * triangles(part)
        check(total <= TRIANGLES,
              f"parts[{index}] ({part['shape']}): The model passes {TRIANGLES} triangles. Lower segments or use fewer copies.")
    for index, part in enumerate(parts):
        s, smooth = nested(f"parts[{index}] ({part['shape']})", solid, part)
        if not smooth:
            s = facets(s)
        check(s.faces, f"parts[{index}] ({part['shape']}): It has no surface. Make it larger.")
        colour, glow = part.get("color", "#c8ccd0").lower(), round(part.get("glow", 0), 2)
        if (colour, glow) not in colours:
            colours.append((colour, glow))
        # Only glowing parts need a finish per colour. Emission is a plain factor.
        faces = groups.setdefault((round(part.get("roughness", 0.6), 2), round(part.get("metallic", 0), 2),
                                   glow and (colour, glow)), [])
        check(len(groups) <= FINISHES, f"parts[{index}] ({part['shape']}): Use at most {FINISHES} different combinations "
                                       "of roughness, metallic and glow in one model.")
        for basis, offset, mirror in copies(part):
            first = len(points)
            for source, target, shift in ((s.points, points, offset), (s.normals, normals, (0, 0, 0))):
                for v in source:
                    p = [sum(basis[r][i] * v[i] for i in range(3)) + shift[r] for r in range(3)]
                    if mirror is not None:
                        p[mirror] = -p[mirror]
                    target.append(tuple(p))
            columns.extend([colours.index((colour, glow))] * len(s.points))
            faces.extend((first + a, first + c, first + b) if mirror is not None else (first + a, first + b, first + c)
                         for a, b, c in s.faces)
    return points, normals, columns, groups, colours


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width, rows):
    header = struct.pack(">IIBBBBB", width, len(rows), 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + row for row in rows), 9)) + chunk(b"IEND", b""))


def linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


CELL, SHADE_ROWS = 16, 64


def rgb(colour):
    return [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def atlas(colours):
    """One wide column per colour. It darkens gently toward the floor, which grounds the model.

    Columns are 16 texels wide and sampled at their centre, so distant mips
    hardly mix two colours. Glowing parts keep an even colour.
    """
    width = CELL
    while width < CELL * len(colours):
        width *= 2
    rows = []
    for y in range(SHADE_ROWS):
        t = y / (SHADE_ROWS - 1)
        cells = [bytes(round(255 * srgb(linear(c) * (1 - 0.42 * t * t * (1 - glow)))) for c in rgb(colour)) * CELL
                 for colour, glow in colours]
        rows.append(b"".join(cells) + cells[-1][:3] * (width - CELL * len(cells)))
    return width, png(width, rows)


def package(name, parts):
    """Return the GLB bytes and what an agent needs to place the model at its authored size."""
    points, normals, columns, groups, colours = assemble(parts)
    faces = [f for group in groups.values() for f in group]
    low, high = ([f(p[i] for p in points) for i in range(3)] for f in (min, max))
    size = [hi - lo for lo, hi in zip(low, high)]
    check(size[1] >= 0.01, "The model is flat. Give it at least 0.01 m of height.")
    check(max(size[0], size[2]) >= 0.01, "The model has no width.")
    check(max(size) <= 200 and max(size[0], size[2]) <= 200 * size[1],
          "The model is too large or too thin. Stay within 200 m, and within 200 times its height.")
    width, image = atlas(colours)
    uvs = [((c + 0.5) * CELL / width, 0.5 / SHADE_ROWS + (1 - 1 / SHADE_ROWS) * (high[1] - p[1]) / size[1])
           for c, p in zip(columns, points)]
    wide = len(points) > 65535
    streams = [struct.pack(f"<{len(points) * n}f", *(v for item in data for v in item))
               for n, data in ((3, points), (3, normals), (2, uvs))]
    streams.append(struct.pack(f"<{len(faces) * 3}{'I' if wide else 'H'}", *(i for f in faces for i in f)))
    streams.append(image)
    views, data = [], bytearray()
    for i, stream in enumerate(streams):
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(stream),
                      **({"target": 34963 if i == 3 else 34962} if i < 4 else {})})
        data += stream + bytes(-len(stream) % 4)
    positions = struct.unpack(f"<{len(points) * 3}f", streams[0])
    index, first, primitives, materials = 5125 if wide else 5123, 0, [], []
    accessors = [{"bufferView": 0, "componentType": 5126, "count": len(points), "type": "VEC3",
                  "min": [min(positions[i::3]) for i in range(3)], "max": [max(positions[i::3]) for i in range(3)]},
                 {"bufferView": 1, "componentType": 5126, "count": len(points), "type": "VEC3"},
                 {"bufferView": 2, "componentType": 5126, "count": len(points), "type": "VEC2"}]
    for (roughness, metallic, glow), group in groups.items():
        primitives.append({"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                           "indices": len(accessors), "material": len(materials)})
        accessors.append({"bufferView": 3, "byteOffset": first, "componentType": index,
                          "count": len(group) * 3, "type": "SCALAR"})
        first += len(group) * (12 if wide else 6)
        materials.append({"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "roughnessFactor": roughness,
                                                   "metallicFactor": metallic},
                          **({"emissiveFactor": [round(linear(c) * glow[1], 4) for c in rgb(glow[0])]} if glow else {})})
    doc = {
        # The parts travel with the model, so that a later agent can edit it.
        "asset": {"version": "2.0", "generator": GENERATOR, "extras": {"name": name, "parts": parts}},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": name}],
        "meshes": [{"primitives": primitives}], "materials": materials,
        "textures": [{"source": 0, "sampler": 0}],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
        "images": [{"bufferView": 4, "mimeType": "image/png"}],
        "buffers": [{"byteLength": len(data)}], "bufferViews": views, "accessors": accessors,
    }
    meta = json.dumps(doc, separators=(",", ":")).encode("ascii")
    meta += b" " * (-len(meta) % 4)
    raw = (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + len(data), len(meta), b"JSON") + meta
           + struct.pack("<I4s", len(data), b"BIN\0") + data)
    return raw, {"name": name, "triangles": len(faces), "vertices": len(points), "bytes": len(raw),
                 "size_m": [round(v, 3) for v in size], "place": placement(size[1])}


def placement(height):
    """Placement heights are whole metres. The component scale makes up the difference."""
    whole = max(1, math.ceil(height - 1e-6))
    scale = round(100 * height / whole)
    note = {}
    if scale < 10:
        note = {"note": f"The model is only {height:.2f} m tall and the smallest size is 0.1 m, so it will appear "
                        f"{0.1 / height:.1f} times larger. Make it taller, or author it at least 0.1 m high."}
    return {"height": whole, "scale": max(10, scale), **note}


def source(raw):
    """The parts a kit model was built from, or None. The file may come from anywhere, so check them as a request is."""
    try:
        length, = struct.unpack_from("<I", raw, 12)
        asset = json.loads(raw[20:20 + length])["asset"]
        if asset["generator"] != GENERATOR:
            return None
        found = {"name": asset["extras"]["name"], "parts": asset["extras"]["parts"]}
        validate(found, obj({"name": MODEL_NAME, "parts": PART_LIST}, "name", "parts"))
        return found
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, struct.error):
        return None
