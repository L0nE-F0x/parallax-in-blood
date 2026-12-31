"""Our own reader for FBX 7 and 6, binary and text: meshes, materials, pictures, skeletons, weights and clips.

The file is a tree of records with typed values, a list of objects with numbers, and a list of what belongs to what.
Blender, Maya, 3ds Max, Unity, Unreal, Mixamo and Cinema 4D write it. Every length is checked before memory is taken.
"""
from array import array
from bisect import bisect_right
from math import acos, cos, hypot, isfinite, pi, sin, sqrt
import re
import struct
import sys
import zlib

if __package__:
    from . import intake_fbx6
    from . import join_moves
    from .intake_mesh import dull, Found, Material, Part, ROUGH, STILL, Thing, check, inverse, linear, times, triangles
else:
    import intake_fbx6
    import join_moves
    from intake_mesh import dull, Found, Material, Part, ROUGH, STILL, Thing, check, inverse, linear, times, triangles

MAGIC = b"Kaydara FBX Binary  \0"
ROOM = 512 << 20           # all arrays together
RECORDS = 2000000
SECOND = 46186158000       # ticks of the clock in the file
RATE = 30
TURN = pi / 180
again = "Export or download it again."


class Record:
    __slots__ = ("name", "values", "kids")

    def __init__(self, name, values):
        self.name, self.values, self.kids = name, values, []

    def one(self, name):
        return next((k for k in self.kids if k.name == name), None)

    def all(self, name):
        return [k for k in self.kids if k.name == name]

    def value(self, name, rest=None):
        row = self.one(name)
        return row.values[0] if row and row.values else rest


# ---- Binary --------------------------------------------------------------------

LANES = {b"f": "f", b"d": "d", b"l": "q", b"i": "i", b"b": "b", b"c": "b"}
SINGLE = {b"Y": "<h", b"C": "<b", b"B": "<b", b"I": "<i", b"F": "<f", b"D": "<d", b"L": "<q"}


class Binary:
    def __init__(self, data):
        self.data, self.room, self.count = data, ROOM, 0
        self.version, = struct.unpack_from("<I", data, 23)
        check(6000 <= self.version < 9000, f"This is FBX version {self.version / 1000:.1f}. Parallax reads 6.0 and newer. "
              "Save it as FBX 2013 or newer in your 3D program, or convert it with the free Autodesk FBX Converter.")
        self.wide = self.version >= 7500
        self.head, self.size = ("<QQQB", 25) if self.wide else ("<IIIB", 13)

    def tree(self):
        root, at = Record("", []), 27
        while at < len(self.data) - self.size:
            row, at = self.record(at, len(self.data), 0)
            if row is None:
                break
            root.kids.append(row)
        return root

    def record(self, at, limit, deep):
        data = self.data
        check(at + self.size <= limit, f"This FBX file is cut off. {again}")
        end, count, length, name_size = struct.unpack_from(self.head, data, at)
        if end == 0:
            return None, at + self.size
        self.count += 1
        check(self.count <= RECORDS and deep < 64, "This FBX file holds more than two million records. Export only what the game needs.")
        start = at + self.size
        stop = start + name_size + length
        check(start < end <= limit and stop <= end and count <= length, f"This FBX file is damaged or cut off. {again}")
        row = Record(data[start:start + name_size].decode("latin-1"), [])
        at = start + name_size
        for _ in range(count):
            value, at = self.value(at, stop)
            row.values.append(value)
        at = stop
        while at < end:
            kid, at = self.record(at, end, deep + 1)
            if kid is None:
                break
            row.kids.append(kid)
        return row, end

    def value(self, at, stop):
        data, kind = self.data, self.data[at:at + 1]
        at += 1
        if kind in SINGLE:
            size = struct.calcsize(SINGLE[kind])
            check(at + size <= stop, f"This FBX file is damaged. {again}")
            return struct.unpack_from(SINGLE[kind], data, at)[0], at + size
        if kind in (b"S", b"R"):
            check(at + 4 <= stop, f"This FBX file is damaged. {again}")
            size, = struct.unpack_from("<I", data, at)
            check(at + 4 + size <= stop, f"This FBX file is damaged. {again}")
            raw = data[at + 4:at + 4 + size]
            return (raw.decode("utf-8", "replace") if kind == b"S" else raw), at + 4 + size
        check(kind in LANES and at + 12 <= stop, f"This FBX file is damaged. {again}")
        count, packed, size = struct.unpack_from("<III", data, at)
        out = array(LANES[kind])
        want = count * out.itemsize
        self.room -= want
        check(self.room >= 0, "This FBX file unpacks to more than 512 MiB. Export only what the game needs.")
        check(at + 12 + size <= stop, f"This FBX file is damaged. {again}")
        raw = data[at + 12:at + 12 + size]
        if packed:
            try:
                tool = zlib.decompressobj()
                raw = tool.decompress(raw, want + 1)
            except zlib.error:
                raise ValueError(f"The packed data of this FBX file is damaged. {again}") from None
        check(len(raw) == want, f"This FBX file holds an array of the wrong length. {again}")
        out.frombytes(raw)
        if sys.byteorder == "big":
            out.byteswap()
        return out, at + 12 + size


# ---- Text ----------------------------------------------------------------------

TOKEN = re.compile(r'\s*(?:;[^\n]*\n\s*)*(?:("[^"]*")|([A-Za-z_][\w|]*):|([{},])|\*(\d+)|([^\s,{}"]+))')


class Text:
    def __init__(self, data):
        self.text = data.decode("utf-8", "replace")
        found = re.search(r"FBXVersion:\s*(\d+)", self.text[:65536])
        check(found, f"This FBX text file does not name its version. {again}")
        self.version = int(found[1])
        check(6000 <= self.version < 9000, f"This is FBX version {self.version / 1000:.1f}. Parallax reads 6.0 and newer. "
              "Save it as FBX 2013 or newer in your 3D program, or convert it with the free Autodesk FBX Converter.")

    def tree(self):
        text, at, root, count = self.text, 0, Record("", []), 0
        stack, row, size, old = [root], None, len(text), self.version < 7000
        while at < size:
            m = TOKEN.match(text, at)
            if not m:
                check(not text[at:].strip(" \t\r\n\0") or text[at:].lstrip().startswith(";"), f"This FBX text file is damaged near character {at}. {again}")
                break
            at = m.end()
            quoted, name, mark, many, word = m.groups()
            if name is not None:
                if old and name in intake_fbx6.ARRAYS:
                    body, at = intake_fbx6.run_of(text, at)
                    stack[-1].kids.append(Record(name, intake_fbx6.words(body) if body.strip() else []))
                    row = None
                    continue
                if name == "a" and row is None and stack[-1].values and isinstance(stack[-1].values[-1], int) and len(stack) > 1 and stack[-1].name not in ("Properties70",):
                    # An array: one run of numbers to the closing brace.
                    stop = text.find("}", at)
                    check(stop > 0, f"This FBX text file is cut off. {again}")
                    body = text[at:stop]
                    numbers = body.replace("\n", "").replace("\r", "").replace("\t", "").replace(" ", "").split(",")
                    try:
                        whole = array("q", map(int, numbers)) if "." not in body and "e" not in body.lower() and "n" not in body.lower() else None
                    except (ValueError, OverflowError):
                        whole = None
                    try:
                        stack[-1].values = [whole if whole is not None else array("d", map(float, numbers))]
                    except ValueError:
                        raise ValueError(f"An array of this FBX text file holds something that is no number. {again}") from None
                    at = stop
                    continue
                count += 1
                check(count <= RECORDS, "This FBX file holds more than two million records. Export only what the game needs.")
                row = Record(name, [])
                stack[-1].kids.append(row)
            elif mark == "{":
                check(row is not None and len(stack) < 64, f"This FBX text file is damaged. {again}")
                stack.append(row)
                row = None
            elif mark == "}":
                check(len(stack) > 1, f"This FBX text file is damaged. {again}")
                stack.pop()
                row = None
            elif mark == "," or row is None:
                continue
            elif quoted is not None:
                row.values.append(quoted[1:-1].replace("&quot;", '"'))
            elif many is not None:
                row.values.append(int(many))
            else:
                try:
                    row.values.append(int(word))
                except ValueError:
                    try:
                        row.values.append(float(word))
                    except ValueError:
                        row.values.append(word)
        check(len(stack) == 1, f"This FBX text file is cut off: {len(stack) - 1} sections have no end. {again}")
        return root


# ---- Objects -------------------------------------------------------------------

class Thingy:
    """One object of the file with its settings and its links."""
    __slots__ = ("id", "kind", "name", "sub", "row", "props", "own", "kids", "parents")

    def __init__(self, row, defaults):
        self.row, self.kind = row, row.name
        self.id = row.values[0]
        name, self.sub = str(row.values[1]), str(row.values[2]) if len(row.values) > 2 else ""
        # Binary files write Name\0\1Class, text files Class::Name.
        self.name = name.split("\0\1")[0] if "\0\1" in name else name.split("::", 1)[-1]
        self.own = settings(row)
        self.props = {**defaults.get(self.kind, {}), **self.own}     # Files leave out what the template says already.
        self.kids, self.parents = [], []     # (object, property or "")

    def linked(self, kind, sub=None):
        return [k for k, _ in self.kids if k.kind == kind and (sub is None or k.sub == sub)]

    def get(self, name, rest):
        row = self.props.get(name)
        if row is None:
            return rest
        if isinstance(rest, tuple):
            return tuple(map(float, row[:3])) if len(row) >= 3 and all(isinstance(v, (int, float)) and isfinite(v) for v in row[:3]) else rest
        return row[0] if row and isinstance(row[0], (int, float)) and isfinite(row[0]) else rest


def settings(row):
    out, table = {}, row.one("Properties70")
    for p in table.kids if table else ():
        if p.name == "P" and len(p.values) > 4:
            out[str(p.values[0])] = p.values[4:]
    return out


def euler(v, order=0):
    """Degrees around the axes in one of the six orders of FBX, as a quaternion."""
    x, y, z = ((sin(a * TURN / 2), cos(a * TURN / 2)) for a in v)
    turn = {"X": (x[0], 0.0, 0.0, x[1]), "Y": (0.0, y[0], 0.0, y[1]), "Z": (0.0, 0.0, z[0], z[1])}
    first, second, third = ("XYZ", "XZY", "YZX", "YXZ", "ZXY", "ZYX", "XYZ")[order if 0 <= order < 6 else 0]
    return join_moves.times(join_moves.times(turn[third], turn[second]), turn[first])


ORIGIN, FULL = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)


class Place:
    """How a Model stands in its parent, with all pivots."""

    def __init__(self, thing):
        get = thing.get
        self.t, self.r, self.s = get("Lcl Translation", ORIGIN), get("Lcl Rotation", ORIGIN), get("Lcl Scaling", FULL)
        self.order = int(get("RotationOrder", 0))
        active = "RotationActive" not in thing.own or get("RotationActive", 1)
        self.before = euler(get("PreRotation", ORIGIN)) if active else (0.0, 0.0, 0.0, 1.0)
        self.after = join_moves.back(euler(get("PostRotation", ORIGIN))) if active else (0.0, 0.0, 0.0, 1.0)
        self.pivot, self.scaled = get("RotationPivot", ORIGIN), get("ScalingPivot", ORIGIN)
        self.shift = tuple(a + b for a, b in zip(get("RotationOffset", ORIGIN), self.pivot))
        self.inner = tuple(-a + b + c for a, b, c in zip(self.pivot, get("ScalingOffset", ORIGIN), self.scaled))
        self.simple = not any((*self.shift, *self.inner, *self.scaled))

    def at(self, t, r, s):
        q = join_moves.times(join_moves.times(self.before, euler(r, self.order if active_order(self) else 0)), self.after)
        s = tuple(v if abs(v) > 1e-9 else 1e-9 for v in s)      # Some programs hide a thing by a size of zero.
        if not self.simple:
            way = join_moves.turned(q, [a - b * c for a, b, c in zip(self.inner, s, self.scaled)])
            t = tuple(a + b + c for a, b, c in zip(t, self.shift, way))
        return tuple(t), q, s

    def rest(self):
        return self.at(self.t, self.r, self.s)


def active_order(place):
    return place.order in range(1, 6)


def flat_layer(geometry, title, data_name, index_name, lanes, corners, ring):
    """The values of a layer for every corner, as (values, index per corner), or None."""
    layer = geometry.one(title)
    if layer is None:
        return None
    values = layer.value(data_name)
    if not isinstance(values, array) or len(values) < lanes:
        return None
    how, index = str(layer.value("MappingInformationType", "")), None
    if str(layer.value("ReferenceInformationType", "Direct")) != "Direct":
        index = layer.value(index_name)
        index = index if isinstance(index, array) else None
    if how == "ByPolygonVertex":
        at = range(len(corners))
    elif how in ("ByVertice", "ByVertex"):
        at = corners
    elif how == "ByPolygon":
        at = ring
    elif how == "AllSame":
        at = [0] * len(corners)
    else:
        return None
    try:
        at = [index[k] for k in at] if index is not None else list(at)
    except IndexError:
        return None
    most = len(values) // lanes
    if len(at) and (max(at) >= most or min(at) < -1):
        return None
    return values, at


SLOTS = [(r"normalmap|bump|normal_?map|tex_normal|norm_map|normalcamera", "normal"),
         (r"ambientocclusion|tex_ao|ao_map|occlusion", "ao"),
         (r"roughness|rough", "rough"), (r"shininess|gloss", "gloss"), (r"metal|reflectionfactor", "metal"),
         (r"emissive|emission|emit", "glow"), (r"transparen|opacity|cutout", "opacity"),
         (r"diffusefactor|specular|reflection|displacement|vectordisp|ambient$|ambientcolor|coat|sheen|trans_", ""),
         (r"diffuse|base_?color|albedo|color_map|colour", "base")]


class Reader:
    def __init__(self, data, beside):
        binary = data[:21] == MAGIC
        check(not binary or len(data) > 40, f"This FBX file is cut off. {again}")
        parsed = Binary(data) if binary else Text(data)
        self.beside, self.tree = beside, parsed.tree()
        del parsed.__dict__["data" if binary else "text"]
        self.old = parsed.version < 7000
        old = intake_fbx6.upgraded(self.tree, Record) if self.old else {}
        self.found = Found(f"FBX {parsed.version / 1000:.1f}" + ("" if binary else " (text)"))
        self.creator = str((self.tree.one("FBXHeaderExtension") or Record("", [])).value("Creator") or self.tree.value("Creator") or "")
        if self.old and "blender" in str(self.tree.value("Creator", "")).lower():
            self.creator = str(self.tree.value("Creator"))     # Its header names the program of Autodesk.
        info = (self.tree.one("FBXHeaderExtension") or Record("", [])).one("SceneInfo")
        own = settings(info) if info else {}
        said = own.get("LastSaved|ApplicationName") or own.get("Original|ApplicationName") or [""]
        version = own.get("LastSaved|ApplicationVersion") or own.get("Original|ApplicationVersion") or [""]
        program = f"{said[0]} {version[0]}".strip() or (re.search(r"(?i)(blender|mixamo|maya|3ds max|unity|unreal|houdini|cinema 4d|fbx sdk[^\d]*[\d.]*)", self.creator) or [""])[0]
        self.found.program = re.sub(r"[^ -~]+", " ", str(program))[:60].strip()
        rows = self.tree.one("Objects")
        check(rows, f"This FBX file holds no objects. {again}")
        defaults = {}
        for kind in (self.tree.one("Definitions") or Record("", [])).all("ObjectType"):
            template = kind.one("PropertyTemplate")
            if template is not None and kind.values:
                defaults[str(kind.values[0])] = settings(template)
        self.objects = {}
        for row in rows.kids:
            if len(row.values) >= 2 and isinstance(row.values[0], int):
                self.objects[row.values[0]] = Thingy(row, defaults)
        self.top = []
        for link in (self.tree.one("Connections") or Record("", [])).kids:
            if link.name in ("C", "Connect") and len(link.values) >= 3:
                kid, above = self.objects.get(link.values[1]), self.objects.get(link.values[2])
                what = str(link.values[3]) if len(link.values) > 3 and link.values[0] in ("OP", "PO", "PP") else ""
                if kid and above:
                    above.kids.append((kid, what))
                    kid.parents.append((above, what))
                elif kid and link.values[2] == 0:
                    self.top.append(kid)
        if old.get("unread"):
            self.found.lost.append(f"The end of {old['unread']} movements, written in a way that nobody describes. Bake the animation before the export.")
        self.of = lambda kind: [o for o in self.objects.values() if o.kind == kind]

    # ---- Where things stand ----

    def world(self):
        """The turn and the size that make the scene stand upright in metres."""
        own = settings(self.tree.one("GlobalSettings") or Record("", []))

        def whole(name, rest):
            v = own.get(name, [rest])
            return v[0] if v and isinstance(v[0], (int, float)) else rest
        axes = [int(whole(name, rest)) for name, rest in (("CoordAxis", 0), ("UpAxis", 1), ("FrontAxis", 2))]
        signs = [1 if whole(name + "Sign", 1) >= 0 else -1 for name in ("CoordAxis", "UpAxis", "FrontAxis")]
        if sorted(axes) != [0, 1, 2]:
            axes, signs = [0, 1, 2], [1, 1, 1]
        rows = [[signs[r] * (axes[r] == c) for c in range(3)] for r in range(3)]
        if (1 if axes in ([0, 1, 2], [1, 2, 0], [2, 0, 1]) else -1) * signs[0] * signs[1] * signs[2] < 0:
            rows[0] = [-v for v in rows[0]]      # A left-handed file. The front stays the front.
        turn = join_moves.parts_of({"matrix": [float(rows[r][c]) if r < 3 and c < 3 else float(r == c) for c in range(4) for r in range(4)]})[1]
        unit = float(whole("UnitScaleFactor", 1.0))
        unit = unit if isfinite(unit) and 1e-9 < unit < 1e9 else 1.0
        if self.old and unit == 1 and "blender" in (self.found.program + self.creator).lower():
            unit = 100.0     # Blender wrote its metres and called them centimetres until version 2.80.
            self.found.notes.append("Blender wrote FBX 6 files without their unit. One unit of Blender counts as a metre here.")
        self.found.metres = 1.0
        return turn, unit / 100

    def scene(self):
        turn, size = self.world()
        found = self.found
        found.things.append(Thing("Scene", -1, ORIGIN, turn, (size,) * 3))
        models = self.of("Model")
        check(len(models) <= 60000, "This FBX file holds more than 60,000 objects. Join them before exporting.")
        self.spot, self.place, self.models = {}, {}, []
        starts = [m for m in models if not any(p.kind == "Model" for p, _ in m.parents)]
        todo = [(m, 0) for m in reversed(starts)]
        while todo:
            model, above = todo.pop()
            if model.id in self.spot:
                continue
            place = self.place[model.id] = Place(model)
            t, q, s = place.rest()
            self.spot[model.id] = len(found.things)
            self.models.append(model)
            found.things.append(Thing(model.name, above, t, q, s))
            todo += [(k, self.spot[model.id]) for k in reversed(model.linked("Model"))]

    # ---- Meshes ----

    def mesh(self, geometry, materials):
        """Parts of a Geometry, and for each vertex the point of the file that it comes from."""
        row = geometry.row
        points, ring = row.value("Vertices"), row.value("PolygonVertexIndex")
        if not isinstance(points, array) or not isinstance(ring, array) or len(points) < 9 or len(ring) < 3:
            return []
        points = array("d", points) if points.typecode != "d" else points
        count = len(points) // 3
        check(all(map(isfinite, points)) and max(map(abs, points)) < 1e12, f"The mesh {geometry.name[:40]} holds points that are no numbers. {again}")
        corners, face, faces, start = array("i"), array("i"), [], 0
        for k, v in enumerate(ring):
            corners.append(v if v >= 0 else ~v)
            face.append(len(faces))
            if v < 0:
                if k - start >= 2:
                    faces.append((start, k + 1))
                else:
                    faces.append((start, start))
                start = k + 1
        check(max(corners) < count, f"The mesh {geometry.name[:40]} names points that do not exist. {again}")
        face = array("i", [min(f, max(len(faces) - 1, 0)) for f in face])
        normals = flat_layer(row, "LayerElementNormal", "Normals", "NormalsIndex", 3, corners, face)
        uvs = flat_layer(row, "LayerElementUV", "UV", "UVIndex", 2, corners, face)
        colours = flat_layer(row, "LayerElementColor", "Colors", "ColorIndex", 4, corners, face)
        layer, which = row.one("LayerElementMaterial"), None
        if layer is not None and str(layer.value("MappingInformationType", "")) == "ByPolygon" and isinstance(layer.value("Materials"), array):
            which = layer.value("Materials")
        elif layer is not None and isinstance(layer.value("Materials"), array) and len(layer.value("Materials")):
            which = [layer.value("Materials")[0]] * len(faces)
        if len(row.all("LayerElementUV")) > 1:
            self.several = True
        groups = {}
        nv = array("f", normals[0]) if normals else None
        tv = array("f", uvs[0]) if uvs else None
        if colours and all(v == 1 for v in colours[0]):
            colours = None
        for f, (a, b) in enumerate(faces):
            if a == b:
                continue
            m = which[f] if which is not None and f < len(which) else 0
            own = groups.get(m)
            if own is None:
                own = groups[m] = ({}, array("I"), array("i"), array("I"))
            made, order, source, out = own
            at = []
            for k in range(a, b):
                v = corners[k]
                key = (v, nv[normals[1][k] * 3:normals[1][k] * 3 + 3].tobytes() if nv and normals[1][k] >= 0 else 0,
                       tv[uvs[1][k] * 2:uvs[1][k] * 2 + 2].tobytes() if tv and uvs[1][k] >= 0 else 0, colours[1][k] if colours else 0)
                spot = made.get(key)
                if spot is None:
                    spot = made[key] = len(order)
                    order.append(k)
                    source.append(v)
                at.append(spot)
            for three in triangles(points, corners[a:b]):
                out.extend(at[k] for k in three)
        parts = []
        for m, (_, order, source, out) in groups.items():
            part = Part(array("f", [x for v in source for x in points[v * 3:v * 3 + 3]]), out, material=materials[m] if 0 <= m < len(materials) else materials[0] if len(materials) == 1 else -1)
            if nv and all(normals[1][k] >= 0 for k in order):
                part.n = array("f", [x for k in order for x in nv[normals[1][k] * 3:normals[1][k] * 3 + 3]])
                if not all(map(isfinite, part.n)):
                    part.n = None
            if tv:
                part.uv = array("f", [x for k in order for x in ((tv[uvs[1][k] * 2], 1 - tv[uvs[1][k] * 2 + 1]) if uvs[1][k] >= 0 else (0.0, 0.0))])
                if not all(map(isfinite, part.uv)):
                    part.uv = None
            if colours:
                table = {}
                part.c = array("f")
                for k in order:
                    c = colours[1][k]
                    if c not in table:
                        rgba = [float(v) if isfinite(v) else 1.0 for v in colours[0][c * 4:c * 4 + 4]] if c >= 0 else [1.0] * 4
                        table[c] = (*(min(max(v, 0.0), 1.0) if self.straight else linear(v) for v in rgba[:3]), min(max(rgba[3], 0.0), 1.0))
                    part.c.extend(table[c])
            parts.append((part, source))
        return parts

    # ---- Materials ----

    def picture(self, texture):
        """(bytes, name) of a Texture: inside the file, or beside it."""
        names = [str(texture.row.value(k) or "") for k in ("RelativeFilename", "FileName")]
        for video in texture.linked("Video"):
            content = video.row.value("Content")
            names += [str(video.row.value(k) or "") for k in ("RelativeFilename", "Filename", "FileName")]
            if isinstance(content, (bytes, bytearray)) and len(content) > 16:
                return bytes(content), next((re.split(r"[\\/]", n)[-1] for n in names if n), "a picture in the FBX file")
            if isinstance(content, str) and len(content) > 32:
                import base64
                try:
                    return base64.b64decode(content), next((re.split(r"[\\/]", n)[-1] for n in names if n), "a picture in the FBX file")
                except ValueError:
                    pass
        names = [n for n in names if n.strip()]
        for name in names:
            if spot := self.beside.find(name, ("png", "jpg", "jpeg", "webp", "tga")):
                return self.beside.get(spot), spot.rpartition("/")[2]
        return None, re.split(r"[\\/]", names[0])[-1] if names else texture.name

    def materials(self):
        out, self.clear, self.missing, self.untold = {}, [], [], []
        self.straight = "blender" in (self.found.program + self.creator).lower()
        for thing in self.of("Material"):
            own = Material(thing.name)
            tone = (lambda v: tuple(min(max(x, 0.0), 1.0) for x in v)) if self.straight else (lambda v: tuple(map(linear, v)))
            get = thing.get
            for names in (("Maya|baseColor", "3dsMax|Parameters|base_color", "3dsMax|main|basecolor", "DiffuseColor", "Diffuse"),):
                name = next((n for n in names if n in thing.props), None)
                if name:
                    own.colour = (*tone(tuple(v * (get("DiffuseFactor", 1.0) if name == "DiffuseColor" else 1.0) for v in get(name, FULL))), 1.0)
            strength = get("EmissiveFactor", 1.0)
            own.glow = tuple(min(v * strength, 1.0) for v in tone(get("Maya|emissive", get("EmissiveColor", ORIGIN))))
            shine = get("ShininessExponent", get("Shininess", None))
            rough = get("Maya|roughness", get("3dsMax|Parameters|roughness", get("3dsMax|main|roughness", None)))
            if rough is not None:
                own.rough = min(max(rough, 0.0), 1.0)
            elif shine is not None:
                # What Blender writes, 100 for a mirror. Others go up to 1000 and mean much the same below 100.
                own.rough = 1 - sqrt(min(max(shine, 0.0), 100.0)) / 10
                if not self.straight:
                    own.rough = max(own.rough, .35)
            untold = rough is None and (shine is None or any(abs(shine - usual) < .001 for usual in (20, 25)))
            metal = get("Maya|metallic", get("3dsMax|Parameters|metalness", get("3dsMax|main|metalness", None)))
            own.metal = metal if metal is not None else get("ReflectionFactor", 0.0) if self.straight else 0.0
            seen = get("Opacity", 1.0) if "Opacity" in thing.own else 1 - get("TransparencyFactor", 0.0) * max(get("TransparentColor", FULL))
            asked = []
            for kid, what in thing.kids:
                texture = kid
                if kid.kind == "LayeredTexture":
                    texture = next(iter(kid.linked("Texture")), None)
                if texture is None or texture.kind != "Texture":
                    continue
                plain = re.sub(r"[^a-z_]", "", what.lower().split("|")[-1])
                slot = next((slot for pattern, slot in SLOTS if re.search(pattern, plain)), None)
                if slot == "gloss" and self.straight:
                    slot = "rough"      # Blender keeps its roughness picture in this place.
                if slot:
                    asked.append((slot, texture))
            for slot, texture in asked:
                if slot in own.maps:
                    continue
                data, name = self.picture(texture)
                if data is None:
                    self.missing.append(name)
                    continue
                own.maps[slot], own.names[slot] = data, name
                move, grow = texture.get("Translation", texture.get("ModelUVTranslation", ORIGIN)), texture.get("Scaling", FULL)
                pair = texture.row.one("ModelUVScaling")
                if pair and len(pair.values) >= 2 and all(isinstance(v, (int, float)) for v in pair.values[:2]):
                    grow = (*map(float, pair.values[:2]), 1.0)
                if slot == "base" and ((grow[0], grow[1]) != (1, 1) or move[0] or move[1]) and all(isfinite(v) and 1e-6 < abs(v) < 1e6 for v in grow[:2]):
                    own.place = grow[0], grow[1], move[0], 1 - grow[1] - move[1]
            self.settle(own)
            # 25 and 20 are what Blender and other programs write when the roughness came from nodes or was never set.
            if untold and (shine is None or "base" in own.maps) and not any(key in own.maps for key in ROUGH):
                own.rough = Material.rough
                self.untold.append(own.name)
            if seen < .95 and "opacity" not in own.maps and "base" not in own.maps:
                self.clear.append(own.name)
            out[thing.id] = len(self.found.materials)
            self.found.materials.append(own)
        return out

    @staticmethod
    def settle(own):
        """One picture may stand in several slots: colour with transparency, or roughness and metal together."""
        if __package__:
            from . import pictures
        else:
            import pictures
        if own.maps.get("opacity") is not None and own.maps.get("opacity") == own.maps.get("base"):
            del own.maps["opacity"]
        for slot in ("rough", "metal", "ao", "gloss"):
            if slot in own.maps:
                said = pictures.role(own.names[slot])[1]
                if said in ("orm", "rma", "mra", "gltf", "unity", "hdrp"):
                    own.maps.setdefault(said, own.maps[slot])
                    own.names[said] = own.names[slot]
                    del own.maps[slot]
                elif said == "rough" and slot == "gloss":
                    own.maps["rough"] = own.maps.pop("gloss")
                    own.names["rough"] = own.names["gloss"]
        if "rough" in own.maps and own.maps.get("rough") is not None and own.maps["rough"] == own.maps.get("metal"):
            own.maps["gltf"], own.names["gltf"] = own.maps.pop("rough"), own.names["rough"]
            del own.maps["metal"]
        if "normal" in own.maps:
            own.directx = pictures.role(own.names["normal"])[2]
            if pictures.role(own.names["normal"])[1] == "height":
                del own.maps["normal"]   # A bump map holds heights and no directions.
                own.bump = True

    # ---- Skin ----

    def skins(self, geometry, spot, extra):
        """Joints and weights for each point of a Geometry, or None. `extra` is where a point without weights stays."""
        rows = [c for skin in geometry.linked("Deformer", "Skin") for c in skin.linked("Deformer", "Cluster")]
        if not rows:
            return None
        count = len(geometry.row.value("Vertices")) // 3
        held = [[] for _ in range(count)]
        for cluster in rows:
            bone = next(iter(cluster.linked("Model")), None)
            if bone is None or bone.id not in self.spot:
                continue
            index, weights = cluster.row.value("Indexes"), cluster.row.value("Weights")
            m = cluster.row.value("Transform")
            link = cluster.row.value("TransformLink")
            if not (isinstance(m, array) and len(m) == 16 and all(map(isfinite, m))):
                continue
            if isinstance(link, array) and len(link) == 16 and all(map(isfinite, link)):
                self.bind.setdefault(bone.id, tuple(map(float, link)))
            if not isinstance(index, array) or not isinstance(weights, array):
                continue
            joint = self.joint(self.spot[bone.id], times(tuple(map(float, m)), extra))
            for v, w in zip(index, weights):
                if 0 <= v < count and isfinite(w) and w > 0:
                    held[v].append((w, joint))
        own, loose = None, 0
        joints, weights = array("H"), array("f")
        for row in held:
            row.sort(reverse=True)
            row = row[:4]
            total = sum(w for w, _ in row)
            if total <= 0:
                loose += 1
                if own is None:
                    own = self.joint(spot, extra)
                row, total = [(1.0, own)], 1.0
            joints.extend([j for _, j in row] + [0] * (4 - len(row)))
            weights.extend([w / total for w, _ in row] + [0.0] * (4 - len(row)))
        self.loose += loose
        return joints, weights

    def joint(self, spot, m):
        key = spot, tuple(round(v, 5) for v in m)
        if key not in self.joints:
            check(len(self.joints) < 60000, "The skeleton has too many joints.")
            self.joints[key] = len(self.found.joints)
            self.found.joints.append((spot, m))
        return self.joints[key]

    def meshes(self):
        found, numbers = self.found, self.materials()
        self.bind, self.joints, self.loose, self.several = {}, {}, 0, False
        shapes, levels = [], 0
        named = {m.name.lower() for m in self.models if m.linked("Geometry")}
        for model in self.models:
            own = [numbers[m.id] for m in model.linked("Material") if m.id in numbers]
            low = re.search(r"(?i)^(.*?)_?lod_?([1-9])$", model.name)
            for geometry in model.linked("Geometry"):
                if geometry.sub not in ("Mesh", ""):
                    continue
                if low and any(low[1].lower() + end in named for end in ("_lod0", "lod0", "_lod_0", "")):
                    levels += 1
                    continue
                thing = found.things[self.spot[model.id]]
                shift, q, s = model.get("GeometricTranslation", ORIGIN), euler(model.get("GeometricRotation", ORIGIN)), model.get("GeometricScaling", FULL)
                extra = join_and(shift, q, s)
                parts = self.mesh(geometry, own)
                skin = self.skins(geometry, self.spot[model.id], extra) if parts else None
                for part, source in parts:
                    if skin:
                        part.j = array("H", [x for v in source for x in skin[0][v * 4:v * 4 + 4]])
                        part.w = array("f", [x for v in source for x in skin[1][v * 4:v * 4 + 4]])
                if not skin and extra != STILL:
                    if __package__:
                        from .intake_mesh import moved
                    else:
                        from intake_mesh import moved
                    parts = [(moved(part, extra), source) for part, source in parts]
                shapes += [s.name for d in geometry.linked("Deformer", "BlendShape") for s in d.linked("Deformer", "BlendShapeChannel")]
                if parts and skin:
                    # The players read a skinned mesh from a thing of its own. Its place does not count.
                    found.things.append(Thing(model.name + " mesh", 0, parts=[p for p, _ in parts], skinned=True))
                elif parts:
                    if re.match(r"(?i)u(cx|bx|sp|cp)_", thing.name):
                        thing.name = "collision_" + thing.name
                    thing.parts += [p for p, _ in parts]
        if levels:
            found.notes.append(f"{levels} simpler versions of the same object (LOD) stayed out. The finest came in.")
        if shapes:
            found.lost.append(f"{len(shapes)} shape keys ({', '.join(dict.fromkeys(shapes[:5]))}). The model keeps its resting shape. Apply another shape before the export if you want it.")
        if self.loose:
            found.notes.append(f"{self.loose} points without bone weights stay with their object.")
        if self.several:
            found.lost.append("A second set of texture coordinates. The first one is used.")
        found.lost += dull(self.untold)
        if self.clear:
            found.lost.append(f"See-through surfaces ({', '.join(self.clear[:3])}) are solid here. For holes with hard edges use a picture with transparency.")
        if any(getattr(m, "bump", False) for m in found.materials):
            found.lost.append("Bump maps that hold heights. Make a normal map from them, for example in Blender, and add it with project_add_asset.")
        if self.missing:
            names = list(dict.fromkeys(self.missing))
            found.missing = names
        kinds = {"Light": 0, "Camera": 0}
        for thing in self.of("NodeAttribute"):
            if thing.sub in kinds:
                kinds[thing.sub] += 1
        told = [f"{n} {k.lower()}{'s' if n > 1 else ''}" for k, n in kinds.items() if n]
        if told:
            found.lost.append(f"{' and '.join(told)}. Place lamps in the game with the operation lamp.")
        curves = [o for o in self.of("Geometry") if o.sub in ("NurbsCurve", "NurbsSurface", "Line", "TrimNurbsSurface", "Boundary")]
        if curves:
            found.lost.append(f"{len(curves)} curves or smooth surfaces. Convert them to meshes before the export.")

    # ---- Rest and movement ----

    def settle_rest(self):
        """The pose in which the skin was bound is the resting pose. The file may show the first frame of a dance instead."""
        for pose in self.of("Pose"):
            for node in pose.row.all("PoseNode"):
                ident, m = node.value("Node"), node.value("Matrix")
                if ident in self.spot and isinstance(m, array) and len(m) == 16 and all(map(isfinite, m)) and self.objects[ident].sub in ("LimbNode", "Root", "Null", "Limb"):
                    self.bind.setdefault(ident, tuple(map(float, m)))
        self.lcl = {i: (t.t, t.q, t.s) for i, t in enumerate(self.found.things)}
        if not self.bind:
            return
        whole = {0: STILL}
        for model in self.models:
            i = self.spot[model.id]
            thing = self.found.things[i]
            above = whole[thing.parent]
            own = self.bind.get(model.id)
            if own is not None and model.sub in ("LimbNode", "Root", "Limb", "Null"):
                try:
                    t, q, s = join_moves.parts_of({"matrix": list(times(inverse(above), own))})
                except ValueError:
                    own = None
                else:
                    thing.t, thing.q, thing.s = t, q, tuple(round(v, 6) for v in s)
                    whole[i] = own
            if own is None or i not in whole:
                if __package__:
                    from .intake_mesh import matrix
                else:
                    from intake_mesh import matrix
                whole[i] = times(above, matrix(thing.t, thing.q, thing.s))

    def clips(self):
        found = self.found
        stacks = self.of("AnimationStack")
        for stack in stacks[:128]:
            layers = stack.linked("AnimationLayer")
            tracks, seen, start, stop = {}, set(), None, None
            for layer in layers:
                for node in layer.linked("AnimationCurveNode"):
                    target = next(((p, what) for p, what in node.parents if p.kind == "Model" and p.id in self.spot), None)
                    if not target or target[1] not in ("Lcl Translation", "Lcl Rotation", "Lcl Scaling"):
                        continue
                    key = target[0].id, target[1]
                    curves = {what[-1]: Curve(kid.row) for kid, what in node.kids if kid.kind == "AnimationCurve" and what[-1:] in ("X", "Y", "Z")}
                    curves = {k: c for k, c in curves.items() if c.times}
                    if key in seen or not curves:
                        continue
                    seen.add(key)
                    tracks.setdefault(target[0].id, {})[target[1]] = curves, {k: node.get(f"d|{k}", None) for k in "XYZ"}
                    for curve in curves.values():
                        start = curve.times[0] if start is None else min(start, curve.times[0])
                        stop = curve.times[-1] if stop is None else max(stop, curve.times[-1])
            if not tracks or stop is None or stop <= start:
                continue
            check((stop - start) / SECOND < 1200, f"The clip {stack.name[:40]} is longer than 20 minutes. Export it in parts.")
            rows = self.sample(tracks, start, stop)
            if rows:
                found.clips.append((stack.name if stack.name and not re.fullmatch(r"(?i)take ?\d*", stack.name) else stack.name or "Clip", rows))
            if len(layers) > 1:
                found.lost.append(f"{len(layers) - 1} more layers of the clip {stack.name[:40]}. Bake the animation before the export.")
        if len(stacks) > 128:
            found.lost.append(f"{len(stacks) - 128} clips. A character takes 128.")

    def sample(self, tracks, start, stop):
        rows = []
        for ident, own in tracks.items():
            place, i = self.place[ident], self.spot[ident]
            stamps = {start, stop}
            for curves, _ in own.values():
                for curve in curves.values():
                    stamps.update(curve.times)
            # Baked clips keep their own frames. A few keys with curves between them are drawn 30 times a second.
            steps = max(int((stop - start) * RATE / SECOND + .5), 1)
            if len(stamps) < steps:
                stamps.update(start + (stop - start) * k // steps for k in range(steps + 1))
            stamps = sorted(stamps)
            kept = [stamps[0]]
            for v in stamps[1:]:
                if v - kept[-1] >= SECOND // 240:
                    kept.append(v)
            stamps = kept
            axes = []
            for name, rest in (("Lcl Translation", place.t), ("Lcl Rotation", place.r), ("Lcl Scaling", place.s)):
                curves, still = own.get(name, ({}, {}))
                axes.append([curves[k].at(stamps) if k in curves else [still.get(k) if still.get(k) is not None else rest[n]] * len(stamps) for n, k in enumerate("XYZ")])
            t, q, s, last = array("f"), array("f"), array("f"), None
            for k in range(len(stamps)):
                a, b, c = place.at(*(tuple(axis[k] for axis in three) for three in axes))
                if last and sum(x * y for x, y in zip(b, last)) < 0:
                    b = tuple(-x for x in b)
                last = b
                t.extend(a)
                q.extend(b)
                s.extend(c)
            when = array("f", [(v - start) / SECOND for v in stamps])
            thing = self.found.things[i]
            for path, values, lanes, rest in (("translation", t, 3, thing.t), ("rotation", q, 4, thing.q), ("scale", s, 3, thing.s)):
                check(all(map(isfinite, values)), f"A clip moves {thing.name[:40]} to a place that is no number. {again}")
                first = values[:lanes]
                room = 1e-4 * max(1.0, *(abs(v) for v in first)) if path == "translation" else 1e-5
                if all(abs(values[k + n] - first[n]) <= room for k in range(0, len(values), lanes) for n in range(lanes)):
                    near = max(abs(a - b) for a, b in zip(first, rest))
                    if near <= room or path == "rotation" and max(abs(a + b) for a, b in zip(first, rest)) <= room:
                        continue
                    rows.append((i, path, array("f", [0.0]), array("f", first)))
                else:
                    rows.append((i, path, *thin(when, values, lanes)))
        if not any(len(when) > 1 for _, _, when, _ in rows):
            return []
        # What stands still in this clip but rests elsewhere keeps the place that the file shows.
        for model in self.models:
            i = self.spot[model.id]
            if model.id in tracks or model.id not in self.bind:
                continue
            thing = self.found.things[i]
            for path, now, rest in zip(("translation", "rotation", "scale"), self.lcl[i], (thing.t, thing.q, thing.s)):
                if max(abs(a - b) for a, b in zip(now, rest)) > 1e-4 * max(1.0, *(abs(v) for v in rest)) and not (
                        path == "rotation" and max(abs(a + b) for a, b in zip(now, rest)) <= 1e-4):
                    rows.append((i, path, array("f", [0.0]), array("f", now)))
        return rows

    def read(self):
        self.scene()
        self.meshes()
        self.settle_rest()
        found = self.found
        self.clips()
        if not found.joints and any(t.parts for t in found.things):
            # A moving camera or lamp moves nothing that anybody sees.
            seen = set()
            for i, thing in enumerate(found.things):
                while thing.parts and i >= 0 and i not in seen:
                    seen.add(i)
                    i = found.things[i].parent
            clips = [(name, [row for row in rows if row[0] in seen]) for name, rows in found.clips]
            found.clips = [(name, rows) for name, rows in clips if any(len(row[2]) > 1 for row in rows)]
        if found.clips and not found.joints and any(t.parts for t in found.things):
            found.notes.append("The clips move whole objects. The model has no skeleton.")
        moves = bool(found.clips) and not any(t.parts for t in found.things)
        check(moves or any(t.parts for t in found.things), "This FBX file holds no mesh and no movement" + (
            f", only {len(self.models)} empty objects or bones. Export it again with the mesh or with animation." if self.models else ". Check what your program exported."))
        return found


def join_and(t, q, s):
    if __package__:
        from .intake_mesh import matrix
    else:
        from intake_mesh import matrix
    m = matrix(t, q, s)
    return STILL if max(abs(a - b) for a, b in zip(m, STILL)) < 1e-9 else m


def thin(when, values, lanes):
    """Leave out keys that lie on the line between their neighbours."""
    count = len(when)
    keep, last = [0], 0
    for k in range(1, count - 1):
        # A look at the two sides is enough: baked clips repeat a value or move evenly.
        a, b = when[k] - when[last], when[k + 1] - when[last]
        f = a / b if b else 0
        if any(abs(values[last * lanes + n] * (1 - f) + values[(k + 1) * lanes + n] * f - values[k * lanes + n]) > 2e-5 * max(1.0, abs(values[k * lanes + n])) for n in range(lanes)) or k - last >= 8:
            keep.append(k)
            last = k
    keep.append(count - 1)
    return array("f", [when[k] for k in keep]), array("f", [v for k in keep for v in values[k * lanes:k * lanes + lanes]])


class Curve:
    """One number over time, with constant, straight and curved ways between its keys."""

    def __init__(self, row):
        times_, values = row.value("KeyTime"), row.value("KeyValueFloat")
        self.times, self.values = [], []
        if not isinstance(times_, array) or not isinstance(values, array) or len(times_) != len(values) or len(times_) > 1000000:
            return
        flags, data, counts = row.value("KeyAttrFlags"), row.value("KeyAttrDataFloat"), row.value("KeyAttrRefCount")
        self.times, self.values = list(times_), [v if isfinite(v) else 0.0 for v in values]
        if any(b <= a for a, b in zip(self.times, self.times[1:])):
            pairs = sorted(dict(zip(self.times, self.values)).items())
            self.times, self.values = [a for a, _ in pairs], [b for _, b in pairs]
            counts = None
        self.ways = None
        if isinstance(flags, array) and isinstance(counts, array) and isinstance(data, array) and len(data) >= 4 * len(flags) and len(counts) == len(flags) and sum(counts) >= len(self.times):
            self.ways = []
            if data.typecode in "qi":
                # Text files write the bits of these numbers as whole numbers.
                data = array("f", struct.pack(f"<{len(data)}I", *(v & 0xffffffff for v in data)))
            for n, (flag, many) in enumerate(zip(flags, counts)):
                right, left = data[n * 4], data[n * 4 + 1]
                # How far the handles reach, as two small whole numbers in the room of the third. A third of the way is the usual.
                far = [w / 9999 for w in struct.unpack("<2H", struct.pack("<f", data[n * 4 + 2]))]
                reach = tuple(w if flag & bit and 0 < w <= 1 else 1 / 3 for w, bit in zip(far, (0x1000000, 0x2000000)))
                self.ways += [(flag, right if isfinite(right) else 0.0, left if isfinite(left) else 0.0, *reach)] * min(max(many, 0), len(self.times) - len(self.ways))

    def at(self, stamps):
        keys, values, out = self.times, self.values, []
        for t in stamps:
            k = bisect_right(keys, t) - 1
            if k < 0:
                out.append(values[0])
            elif k >= len(keys) - 1 or keys[k] == t:
                out.append(values[min(k, len(values) - 1)])
            else:
                a, b, span = values[k], values[k + 1], keys[k + 1] - keys[k]
                f = (t - keys[k]) / span
                flag, right, left, out_by, in_by = self.ways[k] if self.ways else (4, 0.0, 0.0, 0.0, 0.0)
                if flag & 2:
                    out.append(b if flag & 0x100 else a)
                elif flag & 8:
                    wide = span / SECOND
                    if abs(out_by - 1 / 3) > 1e-3 or abs(in_by - 1 / 3) > 1e-3:
                        out.append(handled(f, a, b, right * wide * out_by, left * wide * in_by, out_by, in_by))
                        continue
                    f2, f3 = f * f, f * f * f
                    out.append((2 * f3 - 3 * f2 + 1) * a + (f3 - 2 * f2 + f) * wide * right + (3 * f2 - 2 * f3) * b + (f3 - f2) * wide * left)
                else:
                    out.append(a + (b - a) * f)
        return out


def handled(f, a, b, up, down, out_by, in_by):
    """A curve whose handles reach further or less far than a third of the way."""
    low, high = 0.0, 1.0
    for _ in range(40):
        k = (low + high) / 2
        if 3 * (1 - k) ** 2 * k * out_by + 3 * (1 - k) * k * k * (1 - in_by) + k ** 3 < f:
            low = k
        else:
            high = k
    return (1 - k) ** 3 * a + 3 * (1 - k) ** 2 * k * (a + up) + 3 * (1 - k) * k * k * (b - down) + k ** 3 * b


def read_fbx(data, beside):
    return Reader(data, beside).read()
