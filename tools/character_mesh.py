"""Geometry for tools/character.py: soft bodies, crisp details and the GLB file.

A body is a smooth union of balls and limbs. Each one belongs to a joint, so
the same blend that rounds a shoulder also gives it soft weights. Faces,
buttons and swords are ordinary meshes laid on top. Model space is Y up,
facing +Z, about one unit tall, with +X on the character's left.
"""
import json
import struct
from array import array
from math import acos, atan2, ceil, cos, exp, floor, log, pi, sin, sqrt

TAU = 2 * pi
MATTE, GLOSS, METAL, GLOW = range(4)
CELL = 1 / 58


def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def mix(a, b, t): return tuple(x + (y - x) * t for x, y in zip(a, b))


def unit(a):
    length = sqrt(dot(a, a))
    return mul(a, 1 / length) if length > 1e-12 else (0.0, 1.0, 0.0)


# Quaternions are x, y, z, w as in glTF.
def quat(x=0.0, y=0.0, z=0.0):
    """Degrees. Roll about Z first, then pitch about X, then yaw about Y."""
    a, b, c = (v * pi / 360 for v in (x, y, z))
    return qmul(qmul((0, sin(b), 0, cos(b)), (sin(a), 0, 0, cos(a))), (0, 0, sin(c), cos(c)))


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def qinv(q): return (-q[0], -q[1], -q[2], q[3])


def turn(q, v):
    u = q[:3]
    t = mul(cross(u, v), 2)
    return add(add(v, mul(t, q[3])), cross(u, t))


def between(a, b):
    """Shortest turn that takes direction a to direction b."""
    a, b = unit(a), unit(b)
    d = dot(a, b)
    if d < -0.999999:
        side = unit(cross(a, (1, 0, 0) if abs(a[0]) < 0.9 else (0, 1, 0)))
        return (*side, 0.0)
    c = cross(a, b)
    n = sqrt(dot(c, c) + (1 + d) ** 2)
    return (c[0] / n, c[1] / n, c[2] / n, (1 + d) / n)


def linear(color):
    out = []
    for i in (1, 3, 5):
        s = int(color[i:i + 2], 16) / 255
        out.append(s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def shade(color, amount):
    """Darken below 0, lighten above."""
    return tuple(c * (1 + amount) if amount < 0 else c + (1 - c) * amount for c in color)


def smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


class Clay:
    """One smooth union. blend is how far neighbours melt into each other."""

    def __init__(self, blend=0.022, soft=0.03, kin=None, close=None):
        self.parts, self.paints, self.blend, self.soft = [], [], blend, soft
        self.kin, self.stars, self.known = kin or (lambda a, b: True), [], 0
        self.close = close or self.kin

    def only(self, wanted):
        """The parts whose joint passes wanted(name), as clay of their own."""
        part = Clay(self.blend, self.soft, self.kin, self.close)
        part.parts, part.paints = [p for p in self.parts if wanted(p[0])], self.paints
        return part

    def ball(self, center, radii, joint, color, rot=None):
        r = (radii,) * 3 if isinstance(radii, (int, float)) else radii
        self.parts.append((joint, color, max(r), center, None, r, qinv(rot) if rot else None))

    def limb(self, a, b, ra, rb, joint, color):
        d = sub(b, a)
        self.parts.append((joint, color, max(ra, rb), a, b, (d, 1 / max(1e-12, dot(d, d)), ra, rb - ra), None))

    def paint(self, center, radii, color, only=None, edge=0.5, rot=None):
        """Color the surface inside an ellipsoid. only names the joints it may touch."""
        self.paints.append((center, radii, color, only, edge, qinv(rot) if rot else None))

    def distances(self, x, y, z):
        out = []
        for _, _, _, a, b, shape, rot in self.parts:
            px, py, pz = x - a[0], y - a[1], z - a[2]
            if b is None:
                if rot:
                    px, py, pz = turn(rot, (px, py, pz))
                rx, ry, rz = shape
                px /= rx
                py /= ry
                pz /= rz
                k0 = sqrt(px * px + py * py + pz * pz)
                px /= rx
                py /= ry
                pz /= rz
                k1 = sqrt(px * px + py * py + pz * pz)
                out.append(k0 * (k0 - 1) / k1 if k1 > 1e-9 else -min(shape))
            else:
                d, inv, ra, grow = shape
                h = (px * d[0] + py * d[1] + pz * d[2]) * inv
                h = 0.0 if h < 0 else 1.0 if h > 1 else h
                px -= h * d[0]
                py -= h * d[1]
                pz -= h * d[2]
                out.append(sqrt(px * px + py * py + pz * pz) - ra - grow * h)
        return out

    def at(self, x, y, z):
        d = self.distances(x, y, z)
        if self.known != len(self.parts):
            self.gather()
        low, k = min(d), self.blend
        melt = [exp((low - v) / k) if low - v > -8 * k else 0.0 for v in d]
        # Only neighbours melt together. Two feet side by side stay apart. The
        # strongest neighbourhood counts, so the surface has no jump where the
        # nearest part changes, as from an arm to the belly.
        best = 1.0
        for middle, left, right in self.stars:
            total = sum([melt[j] for j in middle])
            if left or right:
                total += max(sum([melt[j] for j in left]), sum([melt[j] for j in right]))
            if total > best:
                best = total
        return low - k * log(best)

    def gather(self):
        """Around every joint: the parts that melt there. Left and right never melt."""
        self.stars, self.known = [], len(self.parts)
        names = [p[0] for p in self.parts]
        for name in dict.fromkeys(n for n in names if not callable(n)) or [None]:
            near = [j for j, n in enumerate(names) if name is None or callable(n) or self.kin(name, n)]
            side = {s: [j for j in near if not callable(names[j]) and names[j][-1] == s] for s in "LR"}
            self.stars.append(([j for j in near if j not in side["L"] + side["R"]], side["L"], side["R"]))

    def reach(self, origin, direction, limit=1.0):
        """Where a ray from inside first leaves the surface."""
        lo, hi = 0.0, 0.0
        while hi < limit:
            hi += 0.01
            if self.at(*add(origin, mul(direction, hi))) >= 0:
                break
            lo = hi
        for _ in range(12):
            m = (lo + hi) / 2
            if self.at(*add(origin, mul(direction, m))) < 0:
                lo = m
            else:
                hi = m
        return add(origin, mul(direction, lo))

    def normal(self, p, e=0.002):
        x, y, z = p
        a, b, c, d = self.at(x + e, y - e, z - e), self.at(x - e, y - e, z + e), self.at(x - e, y + e, z - e), self.at(x + e, y + e, z + e)
        return unit((a - b - c + d, -a - b + c + d, -a + b - c + d))

    def look(self, p, cell):
        """Color and joint weights of a surface point."""
        d = self.distances(*p)
        low = min(d)
        weights, color, total = {}, (0.0, 0.0, 0.0), 0.0
        lead = d.index(low)
        for part, v in zip(self.parts, d):
            w = exp((low - v) / self.soft) if low - v > -6 * self.soft else 0.0
            # Only neighbours share skin, so one leg never drags the other.
            if w > 0.004 and self.kin(self.parts[lead][0], part[0]):
                joints = part[0](p) if callable(part[0]) else {part[0]: 1.0}
                for joint, share in joints.items():
                    weights[joint] = weights.get(joint, 0.0) + w * share
            c = exp((low - v) / (cell * 0.06)) if low - v > -cell else 0.0
            if c:
                color = add(color, mul(part[1], c))
                total += c
        color = mul(color, 1 / total)
        for center, radii, dye, only, edge, rot in self.paints:
            if only and not (self.parts[lead][0] in only):
                continue
            q = sub(p, center)
            if rot:
                q = turn(rot, q)
            inside = (1 - sqrt(sum((v / r) ** 2 for v, r in zip(q, radii)))) * min(radii)
            color = mix(color, dye, smooth(0.5 + inside / (cell * edge * 2)))
        return color, weights


def even(skins, faces, close, rounds=4):
    """Spread joint weights over neighbours. Where an arm meets the belly they
    would jump from one vertex to the next, and the armpit folds into spikes."""
    lead, edges = [max(w, key=w.get) for w in skins], [set() for _ in skins]
    for a, b, c in faces:
        for i, j in ((a, b), (b, c), (c, a)):
            if close(lead[i], lead[j]):
                edges[i].add(j)
                edges[j].add(i)
    edges = [sorted(e) for e in edges]
    skins = [{j: v / sum(w.values()) for j, v in w.items()} for w in skins]
    for _ in range(rounds):
        out = []
        for w, ring in zip(skins, edges):
            new = dict(w)
            for i in ring:
                for j, v in skins[i].items():
                    new[j] = new.get(j, 0.0) + v / len(ring)
            out.append(new)
        # Tiny shares add nothing but cost one of the four places.
        skins = []
        for w in out:
            total = sum(w.values())
            kept = {j: v for j, v in w.items() if v > 0.01 * total}
            total = sum(kept.values())
            skins.append({j: v / total for j, v in kept.items()})
    return skins


class Shape:
    """Triangles with a color, a material and joint weights per vertex."""

    def __init__(self):
        self.points, self.normals, self.colors, self.weights, self.faces = [], [], [], [], {}

    def add(self, points, faces, color, joint, material=MATTE, crease=40, normals=None):
        """Append a mesh. Edges sharper than crease degrees stay sharp."""
        flat = []
        for f in faces:
            a, b, c = (points[i] for i in f)
            n = cross(sub(b, a), sub(c, a))
            flat.append(n)
        around = {}
        for i, f in enumerate(faces):
            for v in f:
                around.setdefault(v, []).append(i)
        limit, made, out = cos(crease * pi / 180), {}, self.faces.setdefault(material, [])
        for i, f in enumerate(faces):
            if dot(flat[i], flat[i]) < 1e-18:
                continue
            row, own = [], unit(flat[i])
            for v in f:
                if normals:
                    n = normals[v]
                    key = v
                else:
                    near = tuple(j for j in around[v] if dot(flat[j], flat[j]) > 1e-18 and dot(unit(flat[j]), own) >= limit)
                    key = (v, near)
                    n = None
                if key not in made:
                    if n is None:
                        n = (0.0, 0.0, 0.0)
                        for j in near:
                            n = add(n, flat[j])
                        n = unit(n)
                    made[key] = len(self.points)
                    self.points.append(points[v])
                    self.normals.append(n)
                    self.colors.append(color(points[v]) if callable(color) else color)
                    self.weights.append(joint(points[v]) if callable(joint) else {joint: 1.0})
                row.append(made[key])
            out.append(tuple(row))

    def clay(self, clay, material=MATTE, cell=CELL, lid=None):
        """Skin a smooth union with surface nets. Nothing above `lid`, a point
        and a normal, is kept, so hair stays inside a hat."""
        parts = clay.parts
        reach = max(p[2] for p in parts) + clay.blend * 3
        ends = [p[3] for p in parts] + [p[4] for p in parts if p[4]]
        low = [min(e[k] for e in ends) - reach for k in range(3)]
        high = [max(e[k] for e in ends) + reach for k in range(3)]
        side = 4
        size = [ceil((high[k] - low[k]) / (cell * side)) for k in range(3)]
        values = {}

        def corner(i, j, k):
            v = values.get((i, j, k))
            if v is None:
                v = values[(i, j, k)] = clay.at(low[0] + i * cell, low[1] + j * cell, low[2] + k * cell)
            return v

        # Only blocks near the surface are filled in. Squashed balls report
        # short distances, so the margin is generous.
        margin, cells, points = cell * side * 1.25, {}, []
        for bi in range(size[0]):
            for bj in range(size[1]):
                for bk in range(size[2]):
                    c = [low[k] + (b + 0.5) * cell * side for k, b in enumerate((bi, bj, bk))]
                    if abs(clay.at(*c)) > margin:
                        continue
                    for i in range(bi * side, bi * side + side):
                        for j in range(bj * side, bj * side + side):
                            for k in range(bk * side, bk * side + side):
                                v = [corner(i + (n & 1), j + (n >> 1 & 1), k + (n >> 2)) for n in range(8)]
                                if all(x > 0 for x in v) or all(x <= 0 for x in v):
                                    continue
                                s, count = [0.0, 0.0, 0.0], 0
                                for n in range(8):
                                    for axis in range(3):
                                        m = n | 1 << axis
                                        if m == n or (v[n] > 0) == (v[m] > 0):
                                            continue
                                        t = v[n] / (v[n] - v[m])
                                        for a in range(3):
                                            s[a] += (n >> a & 1) + (t if a == axis else 0.0)
                                        count += 1
                                cells[(i, j, k)] = len(points)
                                points.append((low[0] + (i + s[0] / count) * cell, low[1] + (j + s[1] / count) * cell, low[2] + (k + s[2] / count) * cell))
        faces = []
        for (i, j, k) in cells:
            here = corner(i, j, k)
            for axis, (u, w) in enumerate((((0, 1, 0), (0, 0, 1)), ((0, 0, 1), (1, 0, 0)), ((1, 0, 0), (0, 1, 0)))):
                there = corner(i + (axis == 0), j + (axis == 1), k + (axis == 2))
                if (here > 0) == (there > 0):
                    continue
                ring = [cells.get((i - a * u[0] - b * w[0], j - a * u[1] - b * w[1], k - a * u[2] - b * w[2])) for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
                if None in ring:
                    continue
                if here > 0:
                    ring.reverse()
                faces += [(ring[0], ring[1], ring[2]), (ring[0], ring[2], ring[3])]
        first, out, skins = len(self.points), self.faces.setdefault(material, []), []
        for p in points:
            # One step onto the true surface removes the grid's ripple.
            n, d = clay.normal(p), clay.at(*p)
            p = sub(p, mul(n, max(-cell, min(cell, d))))
            color, weights = clay.look(p, cell)
            self.points.append(p)
            self.normals.append(clay.normal(p))
            self.colors.append(color)
            skins.append(weights)
        self.weights += even(skins, faces, clay.close)
        if lid:
            hidden = [dot(sub(p, lid[0]), lid[1]) > 0 for p in self.points[first:]]
            faces = [f for f in faces if not all(hidden[v] for v in f)]
        out += [tuple(first + v for v in f) for f in faces]

    def ball(self, center, radii, color, joint, material=MATTE, rot=(0, 0, 0, 1), segments=18, rings=11, top=1.0):
        """An ellipsoid, or its cap when top is below 1 (a share of the height)."""
        r = (radii,) * 3 if isinstance(radii, (int, float)) else radii
        points, faces = [], []
        for i in range(rings + 1):
            a = acos(1 - 2 * top) * i / rings
            for j in range(segments):
                b = TAU * j / segments
                points.append(add(center, turn(rot, (r[0] * sin(a) * cos(b), r[1] * cos(a), r[2] * sin(a) * sin(b)))))
        for i in range(rings):
            for j in range(segments):
                k = (j + 1) % segments
                a, b, c, d = i * segments + j, i * segments + k, (i + 1) * segments + j, (i + 1) * segments + k
                if i:
                    faces.append((a, b, d))
                if i < rings - 1 or top < 1:
                    faces.append((a, d, c))
        self.add(points, faces, color, joint, material, 60)

    def tube(self, path, radius, color, joint, material=MATTE, segments=10, closed=False, flat=1.0, up=(0, 1, 0), crease=50):
        """Sweep a circle along points. flat squashes it along `up`. radius, flat and up may be lists, one per point."""
        n = len(path)
        sizes = [radius] * n if isinstance(radius, (int, float)) else list(radius)
        flats = [flat] * n if isinstance(flat, (int, float)) else list(flat)
        ups = list(up) if isinstance(up[0], (tuple, list)) else [up] * n
        points, faces = [], []
        for i, p in enumerate(path):
            a = path[(i - 1) % n] if closed or i else p
            b = path[(i + 1) % n] if closed or i < n - 1 else p
            along = unit(sub(b, a))
            side = cross(along, ups[i])
            side = unit(side) if dot(side, side) > 1e-6 else unit(cross(along, (0, 0, 1)))
            lift = cross(along, side)
            for j in range(segments):
                t = TAU * j / segments
                points.append(add(p, add(mul(side, sizes[i] * cos(t)), mul(lift, sizes[i] * flats[i] * sin(t)))))
        for i in range(n if closed else n - 1):
            for j in range(segments):
                k, m = (j + 1) % segments, (i + 1) % n
                a, b, c, d = i * segments + j, i * segments + k, m * segments + j, m * segments + k
                faces += [(a, b, d), (a, d, c)]
        if not closed:
            for row, flip in ((0, True), (n - 1, False)):
                points.append(path[row])
                for j in range(segments):
                    a, b = row * segments + j, row * segments + (j + 1) % segments
                    faces.append((len(points) - 1, b, a) if flip else (len(points) - 1, a, b))
        self.add(points, faces, color, joint, material, crease)

    def lathe(self, profile, center, color, joint, material=MATTE, rot=(0, 0, 0, 1), segments=20, squash=(1, 1), crease=35):
        """Turn (radius, height) points about an axis, from the bottom up."""
        points, faces = [], []
        for r, y in profile:
            for j in range(segments):
                b = TAU * j / segments
                points.append(add(center, turn(rot, (r * squash[0] * cos(b), y, r * squash[1] * sin(b)))))
        for i in range(len(profile) - 1):
            for j in range(segments):
                k = (j + 1) % segments
                a, b, c, d = i * segments + j, i * segments + k, (i + 1) * segments + j, (i + 1) * segments + k
                faces += [(a, d, b), (a, c, d)]
        self.add(points, faces, color, joint, material, crease)

    def slab(self, outline, depth, center, rot, color, joint, material=MATTE, bevel=0.25, dome=0.0):
        """A convex outline (counterclockwise from the front) with bevelled edges. dome bulges the front."""
        n, points, faces = len(outline), [], []
        mid = (sum(p[0] for p in outline) / n, sum(p[1] for p in outline) / n)
        for scale, z in ((1 - bevel, -depth), (1.0, -depth * 0.35), (1.0, depth * 0.35), (1 - bevel, depth + dome * 0.6)):
            for x, y in outline:
                points.append(add(center, turn(rot, (mid[0] + (x - mid[0]) * scale, mid[1] + (y - mid[1]) * scale, z))))
        for z in (-depth, depth + dome):
            points.append(add(center, turn(rot, (*mid, z))))
        for i in range(n):
            k = (i + 1) % n
            for row in range(3):
                a, b, c, d = row * n + i, row * n + k, (row + 1) * n + i, (row + 1) * n + k
                faces += [(a, b, d), (a, d, c)]
            faces += [(4 * n, k, i), (4 * n + 1, 3 * n + i, 3 * n + k)]
        self.add(points, faces, color, joint, material, 25)


def pack_glb(name, joints, shape, clips, glow, stride, run_stride):
    """joints: (name, parent index or -1, position). clips: name -> (seconds, {(joint, path): [values]})."""
    blob, views, accessors = bytearray(), [], []

    def put(raw, count, kind, form, target=None, normalized=False, bounds=None):
        while len(blob) % 4:
            blob.append(0)
        view = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)}
        if target:
            view["target"] = target
        views.append(view)
        blob.extend(raw)
        row = {"bufferView": len(views) - 1, "componentType": kind, "count": count, "type": form}
        if normalized:
            row["normalized"] = True
        if bounds:
            row["min"], row["max"] = bounds
        accessors.append(row)
        return len(accessors) - 1

    def floats(rows, form, target=None, bounded=False):
        flat = array("f", [v for row in rows for v in (row if isinstance(row, (tuple, list)) else (row,))])
        if struct.pack("=H", 1) != struct.pack("<H", 1):
            flat.byteswap()
        width = len(flat) // len(rows)
        lanes = [flat[i::width] for i in range(width)] if bounded else None
        return put(flat.tobytes(), len(rows), 5126, form, target, bounds=([min(v) for v in lanes], [max(v) for v in lanes]) if bounded else None)

    index = {j[0]: i for i, j in enumerate(joints)}
    surfaces = {MATTE: ("Body", 0.92, 0.0), GLOSS: ("Gloss", 0.2, 0.0), METAL: ("Metal", 0.34, 0.85), GLOW: ("Glow", 0.6, 0.0)}
    primitives, materials = [], []
    for kind in sorted(shape.faces):
        faces = shape.faces[kind]
        if not faces:
            continue
        used = sorted({v for f in faces for v in f})
        slot = {v: i for i, v in enumerate(used)}
        ink, bones, shares = bytearray(), bytearray(), bytearray()
        for v in used:
            ink += struct.pack("<4H", *(round(min(1.0, max(0.0, c)) * 65535) for c in shape.colors[v]), 65535)
            top = sorted(((w, index[j]) for j, w in shape.weights[v].items()), key=lambda x: (-x[0], x[1]))[:4]
            total = sum(w for w, _ in top)
            units = [round(w / total * 65535) for w, _ in top]
            units[0] += 65535 - sum(units)
            bones += bytes([j for _, j in top] + [0] * (4 - len(top)))
            shares += struct.pack("<4H", *units, *([0] * (4 - len(top))))
        flat = [slot[v] for f in faces for v in f]
        wide = len(used) > 65535
        attributes = {
            "POSITION": floats([shape.points[v] for v in used], "VEC3", 34962, True),
            "NORMAL": floats([shape.normals[v] for v in used], "VEC3", 34962),
            "COLOR_0": put(ink, len(used), 5123, "VEC4", 34962, True),
            "JOINTS_0": put(bones, len(used), 5121, "VEC4", 34962),
            "WEIGHTS_0": put(shares, len(used), 5123, "VEC4", 34962, True),
        }
        indices = put(struct.pack(f"<{len(flat)}{'I' if wide else 'H'}", *flat), len(flat), 5125 if wide else 5123, "SCALAR", 34963)
        label, rough, metal = surfaces[kind]
        row = {"name": label, "pbrMetallicRoughness": {"roughnessFactor": rough, "metallicFactor": metal}}
        if kind == GLOW:
            row["emissiveFactor"] = [round(c, 5) for c in glow]
        materials.append(row)
        primitives.append({"attributes": attributes, "indices": indices, "material": len(materials) - 1})

    binds = floats([(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -p[0], -p[1], -p[2], 1) for _, _, p in joints], "MAT4")
    nodes = [{"name": name, "children": [1, len(joints) + 1]}]
    for i, (label, parent, position) in enumerate(joints):
        base = joints[parent][2] if parent >= 0 else (0, 0, 0)
        node = {"name": label, "translation": [round(v, 6) for v in sub(position, base)]}
        children = [k + 1 for k, j in enumerate(joints) if j[1] == i]
        if children:
            node["children"] = children
        nodes.append(node)
    nodes.append({"name": "Mesh", "mesh": 0, "skin": 0})
    animations, times = [], {}
    for label, (seconds, tracks) in clips.items():
        channels, samplers = [], []
        for (joint, path), values in tracks.items():
            count = len(values)
            key = (seconds, count)
            if key not in times:
                times[key] = floats([seconds * i / (count - 1) for i in range(count)], "SCALAR", bounded=True)
            samplers.append({"input": times[key], "output": floats(values, "VEC4" if path == "rotation" else "VEC3")})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": index[joint] + 1, "path": path}})
        animations.append({"name": label, "channels": channels, "samplers": samplers})
    while len(blob) % 4:
        blob.append(0)
    doc = {
        "asset": {"version": "2.0", "generator": "Parallax Character 1",
                  "extras": {"parallax": {"clips": {c: c for c in clips}, "stride": round(stride, 5), "run_stride": round(run_stride, 5)}}},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes,
        "meshes": [{"name": name, "primitives": primitives}], "materials": materials,
        "skins": [{"joints": list(range(1, len(joints) + 1)), "skeleton": 1, "inverseBindMatrices": binds}],
        "animations": animations, "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}],
    }
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
    text += b" " * (-len(text) % 4)
    return b"".join((b"glTF\x02\0\0\0", (28 + len(text) + len(blob)).to_bytes(4, "little"), len(text).to_bytes(4, "little"),
                     b"JSON", text, len(blob).to_bytes(4, "little"), b"BIN\0", bytes(blob)))
