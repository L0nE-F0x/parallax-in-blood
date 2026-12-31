"""Our own reader for COLLADA 1.4 and 1.5: meshes, materials, pictures, skeletons, weights and clips.

Blender up to 4.5, Maya, 3ds Max, Cinema 4D and SketchUp write it. A file tells its unit and which way is up.
"""
from array import array
from bisect import bisect_right
from math import isfinite, pi, sin, cos, sqrt
from urllib.parse import unquote
import re
import xml.etree.ElementTree as ET

if __package__:
    from . import join_moves
    from .intake_mesh import Found, Material, Part, STILL, Thing, check, dull, linear, matrix, times, triangles
else:
    import join_moves
    from intake_mesh import Found, Material, Part, STILL, Thing, check, dull, linear, matrix, times, triangles

again = "Export or download it again."
ROOM = 40000000            # numbers of one file
RATE = 30


def tree_of(data, what):
    """The elements of an XML file without the names of their namespaces. No file may define words of its own that grow."""
    text = data
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace").encode()
        text = re.sub(rb'^\s*(<\?xml[^>]*?) encoding="[^"]*"', rb"\1", text)
    check(b"<!ENTITY" not in text and b"<!DOCTYPE" not in text[:65536], f"This {what} file defines words of its own. Parallax does not open such files.")
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError, LookupError) as error:
        raise ValueError(f"This {what} file is cut off or damaged ({str(error)[:80]}). {again}") from None
    todo = [(root, 0)]
    while todo:
        row, deep = todo.pop()
        check(deep < 200, f"This {what} file has elements inside each other too often. {again}")
        if isinstance(row.tag, str):
            row.tag = row.tag.rpartition("}")[2]
        for name in [k for k in row.keys() if k[:1] == "{"]:
            row.attrib.setdefault(name.rpartition("}")[2], row.get(name))
        todo += [(kid, deep + 1) for kid in row]
    return root


def numbers(text, kind="d"):
    text = text or ""
    if "," in text:
        text = text.replace(",", ".")      # Some programs write the comma of their country.
    try:
        return array(kind, map(float, text.split())) if kind != "i" else array("i", map(int, text.split()))
    except (ValueError, OverflowError):
        raise ValueError(f"This COLLADA file holds something that is no number where a number belongs. {again}") from None


def word(row, name, rest=""):
    found = row.find(name) if row is not None else None
    return (found.text or "").strip() if found is not None else rest


def by_columns(rows):
    """COLLADA writes a matrix by rows."""
    return tuple(rows[r * 4 + c] for c in range(4) for r in range(4))


class Source:
    """Numbers or names with the way they are laid out."""

    def __init__(self, row, budget):
        self.names, self.values, self.wide, self.at, self.lanes = None, array("d"), 1, 0, [0]
        many = next((k for k in row if k.tag in ("Name_array", "IDREF_array", "SIDREF_array")), None)
        if many is not None:
            self.names = (many.text or "").split()
            self.values = self.names
        else:
            held = next((k for k in row if k.tag in ("float_array", "int_array")), None)
            if held is not None:
                self.values = numbers(held.text)
                budget[0] -= len(self.values)
                check(budget[0] >= 0, "This COLLADA file holds more than 40 million numbers. Export only what the game needs.")
        way = row.find("technique_common/accessor")
        if way is not None:
            self.wide = max(int(way.get("stride", "1") or 1), 1)
            self.at = max(int(way.get("offset", "0") or 0), 0)
            rows = way.findall("param")
            # A lane without a name is not meant to be read.
            self.lanes = [k for k, p in enumerate(rows) if p.get("name") or len(rows) == 1 or p.get("type", "").startswith("float4x4")] or list(range(self.wide))
            if len(rows) == 1 and self.wide > 1:
                self.lanes = list(range(self.wide))
        self.count = max((len(self.values) - self.at) // self.wide, 0)

    def flat(self, lanes):
        """The first lanes of every row, one after another. What is missing is 0."""
        out = array("d", bytes(8 * lanes * self.count))
        for n, lane in enumerate(self.lanes[:lanes]):
            row = self.values[self.at + lane:self.at + self.count * self.wide:self.wide]
            out[n::lanes] = array("d", row) if len(row) == self.count else array("d", [*row, *[0.0] * (self.count - len(row))])
        return out


# ---- How a node stands ---------------------------------------------------------

class Steps:
    """The moves, turns and sizes of a node in the order of the file."""

    def __init__(self, node):
        self.rows = []         # [kind, sid, values]
        for row in node:
            if row.tag in ("translate", "rotate", "scale", "matrix", "lookat", "skew"):
                values = numbers(row.text)
                want = {"translate": 3, "rotate": 4, "scale": 3, "matrix": 16, "lookat": 9, "skew": 7}[row.tag]
                check(len(values) == want and all(map(isfinite, values)), f"The node {node.get('name', '')[:40]} of this COLLADA file is damaged. {again}")
                self.rows.append([row.tag, row.get("sid", ""), values])

    @staticmethod
    def one(kind, v):
        if kind == "translate":
            return matrix(v, (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0))
        if kind == "scale":
            return matrix((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), [x if abs(x) > 1e-9 else 1e-9 for x in v])
        if kind == "rotate":
            long = sqrt(sum(x * x for x in v[:3]))
            if long < 1e-12:
                return STILL
            half = v[3] * pi / 360
            return matrix((0.0, 0.0, 0.0), (*(x / long * sin(half) for x in v[:3]), cos(half)), (1.0, 1.0, 1.0))
        return by_columns(v) if kind == "matrix" else STILL

    def whole(self, values=None):
        out = STILL
        for (kind, _, still), now in zip(self.rows, values or [None] * len(self.rows)):
            out = times(out, self.one(kind, still if now is None else now))
        return out


def stand(m, name):
    """(place, turn, size, whether it leans in a way that these cannot say)"""
    size = [sqrt(sum(m[c + r] ** 2 for r in range(3))) for c in (0, 4, 8)]
    big = max(size)
    if big <= 0 or min(size) < 1e-9 * big or not all(map(isfinite, m)):
        # Something without size in a direction, as programs hide it. It stays there and tiny.
        keep = m if all(map(isfinite, m)) else STILL
        return tuple(keep[12:15]), (0.0, 0.0, 0.0, 1.0), tuple(max(s, 1e-9) for s in size) if all(map(isfinite, size)) else (1e-9,) * 3, False
    t, q, s = join_moves.parts_of({"matrix": list(m)})
    back = matrix(t, q, s)
    return t, q, s, max(abs(a - b) for a, b in zip(back[:12], m[:12])) > 1e-3 * big


# ---- Movement ------------------------------------------------------------------

class Track:
    """One sampler: values over time."""

    def __init__(self, times_, values, lanes, ways, into, out_of):
        self.times, self.lanes, self.ways = list(times_), lanes, ways
        self.values = [values[k * lanes:k * lanes + lanes] for k in range(len(self.times))]
        self.into, self.out_of = into, out_of
        if any(b <= a for a, b in zip(self.times, self.times[1:])):
            order = sorted(range(len(self.times)), key=lambda k: self.times[k])
            keep = [k for n, k in enumerate(order) if n + 1 == len(order) or self.times[order[n + 1]] > self.times[k]]
            self.times, self.values = [self.times[k] for k in keep], [self.values[k] for k in keep]
            self.ways, self.into, self.out_of = ["LINEAR"] * len(keep), None, None
        self.curved = any(w in ("BEZIER", "HERMITE") for w in self.ways)

    def at(self, t):
        keys = self.times
        k = bisect_right(keys, t) - 1
        if k < 0:
            return self.values[0]
        if k >= len(keys) - 1 or keys[k] == t:
            return self.values[min(k, len(keys) - 1)]
        a, b, span, way = self.values[k], self.values[k + 1], keys[k + 1] - keys[k], self.ways[k]
        f = (t - keys[k]) / span
        if way == "STEP":
            return a
        if way in ("BEZIER", "HERMITE") and self.out_of and self.into:
            return [self.bend(f, k, lane, a[lane], b[lane], span, way) for lane in range(self.lanes)]
        return [x + (y - x) * f for x, y in zip(a, b)]

    def bend(self, f, k, lane, a, b, span, way):
        """The curve of one lane. Its handles hold time and value, or in old files only the value."""
        wide = len(self.out_of) // max(len(self.times), 1)
        if way == "HERMITE" or wide not in (2 * self.lanes, self.lanes, self.lanes + 1):
            pair = wide == 2 * self.lanes
            up = self.out_of[k * wide + (lane * 2 + 1 if pair else lane)] if wide in (self.lanes, 2 * self.lanes) else 0.0
            down = self.into[(k + 1) * wide + (lane * 2 + 1 if pair else lane)] if wide in (self.lanes, 2 * self.lanes) else 0.0
            f2, f3 = f * f, f * f * f
            return (2 * f3 - 3 * f2 + 1) * a + (f3 - 2 * f2 + f) * up + (3 * f2 - 2 * f3) * b + (f3 - f2) * down
        if wide == 2 * self.lanes:
            x1, y1 = (self.out_of[k * wide + lane * 2] - self.times[k]) / span, self.out_of[k * wide + lane * 2 + 1]
            x2, y2 = (self.into[(k + 1) * wide + lane * 2] - self.times[k]) / span, self.into[(k + 1) * wide + lane * 2 + 1]
        elif wide == self.lanes + 1 and self.lanes > 1:
            x1, y1 = (self.out_of[k * wide] - self.times[k]) / span, self.out_of[k * wide + 1 + lane]
            x2, y2 = (self.into[(k + 1) * wide] - self.times[k]) / span, self.into[(k + 1) * wide + 1 + lane]
        else:
            x1, y1, x2, y2 = 1 / 3, self.out_of[k * wide + lane], 2 / 3, self.into[(k + 1) * wide + lane]
        x1, x2, low, high, u = min(max(x1, 0.0), 1.0), min(max(x2, 0.0), 1.0), 0.0, 1.0, f
        for _ in range(40):
            u = (low + high) / 2
            if 3 * (1 - u) ** 2 * u * x1 + 3 * (1 - u) * u * u * x2 + u ** 3 < f:
                low = u
            else:
                high = u
        return (1 - u) ** 3 * a + 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u * u * y2 + u ** 3 * b


PARTS = {"X": 0, "Y": 1, "Z": 2, "ANGLE": 3, "R": 0, "G": 1, "B": 2}


class Reader:
    def __init__(self, data, beside):
        self.root, self.beside = tree_of(data, "COLLADA"), beside
        check(self.root.tag == "COLLADA", f"This is no COLLADA file. {again}")
        asset = self.root.find("asset")
        self.found = Found(f"COLLADA {self.root.get('version', '')[:8]}".strip())
        tool = word(asset, "contributor/authoring_tool") or word(asset, "contributor/author")
        self.found.program = re.sub(r"[^ -~]+", " ", re.split(r"\||;| commit ", tool)[0])[:60].strip()
        unit = asset.find("unit") if asset is not None else None
        try:
            self.unit = float((unit.get("meter") or "1").replace(",", ".")) if unit is not None else 1.0
        except ValueError:
            self.unit = 1.0
        self.unit = self.unit if isfinite(self.unit) and 1e-9 < self.unit < 1e9 else 1.0
        self.up = (word(asset, "up_axis") or "Y_UP").upper()
        self.ids, self.budget, self.sources = {}, [ROOM], {}
        self.above = {}
        for row in self.root.iter():
            if (own := row.get("id")) is not None:
                self.ids.setdefault(own, row)
                self.ids.setdefault((row.tag, own), row)      # Some programs give one name to things of two kinds.
        self.bumps = self.several = self.lines = False
        self.missing, self.untold, self.clear, self.shapes = [], [], [], 0

    def to(self, link, *kinds):
        """What a link such as #name means. A link to another file means nothing here."""
        link = unquote(link or "")
        link = link[1:] if link.startswith("#") else link
        return next((self.ids[k, link] for k in kinds if (k, link) in self.ids), self.ids.get(link))

    def source(self, link):
        key = (link or "").lstrip("#")
        if key not in self.sources:
            row = self.to(link, "source")
            check(row is not None and row.tag == "source", f"This COLLADA file names numbers that it does not hold. {again}")
            self.sources[key] = Source(row, self.budget)
        return self.sources[key]

    # ---- Materials ----

    def picture(self, name, params, images):
        """(bytes, file name) behind the name of a sampler."""
        for _ in range(4):
            row = params.get(name)
            if row is None:
                break
            sampler, surface = row.find("sampler2D"), row.find("surface")
            if sampler is not None:
                near = sampler.find("instance_image")
                name = (near.get("url", "").lstrip("#") if near is not None else word(sampler, "source")) or name
                if near is not None:
                    break
            elif surface is not None:
                name = word(surface, "init_from") or word(surface, "init_from/ref") or name
                break
            else:
                break
        image = images.get(name)
        if image is None:
            image = self.to("#" + name, "image")
        if image is None or image.tag != "image":
            return None, name
        path = word(image, "init_from/ref") or word(image, "init_from")
        path = unquote(path).replace("\\", "/")
        leaf = path.rpartition("/")[2] or name
        spot = self.beside.find(re.sub(r"^file:/*", "/", path), ("png", "jpg", "jpeg", "webp", "tga")) if path else None
        return (self.beside.get(spot), spot.rpartition("/")[2]) if spot else (None, leaf)

    def materials(self):
        found, images = self.found, {}
        for row in self.root.iter("image"):
            for key in (row.get("id"), row.get("name"), row.get("sid")):
                if key:
                    images.setdefault(key, row)
        straight = "blender" in found.program.lower()
        tone = lambda v: tuple(min(max(x, 0.0), 1.0) if straight else linear(x) for x in v)
        self.numbers, self.sets = {}, {}
        for row in self.root.iterfind("library_materials/material"):
            own = Material((row.get("name") or row.get("id") or "Material")[:60])
            effect = row.find("instance_effect")
            effect = self.to(effect.get("url"), "effect") if effect is not None else None
            common = effect.find("profile_COMMON") if effect is not None else None
            if row.get("id") in self.numbers:
                continue
            self.numbers[row.get("id")] = len(found.materials)
            found.materials.append(own)
            if common is None:
                self.untold.append(own.name)
                continue
            params = {p.get("sid"): p for p in common.iter("newparam")}
            look = next((k for t in common.iter("technique") for k in t if k.tag in ("phong", "blinn", "lambert", "constant")), None)
            if look is None:
                self.untold.append(own.name)
                continue

            def tint(name):
                near = look.find(name)
                if near is None:
                    return None
                values = near.find("color")
                if values is None and near.find("param") is not None:
                    held = params.get(near.find("param").get("ref"))
                    values = next((k for k in held if k.tag.startswith("float")), None) if held is not None else None
                values = numbers(values.text) if values is not None else None
                return [v if isfinite(v) else 0.0 for v in values] if values is not None and len(values) >= 3 else None

            def amount(name):
                near = look.find(f"{name}/float")
                try:
                    return float((near.text or "").replace(",", ".")) if near is not None else None
                except ValueError:
                    return None

            def wear(role, row):
                texture = row.find("texture") if row is not None and row.tag != "texture" else row
                if texture is None or role in own.maps:
                    return
                self.sets.setdefault(len(found.materials) - 1, texture.get("texcoord", ""))
                data, name = self.picture(texture.get("texture", ""), params, images)
                if data is None:
                    self.missing.append(name)
                else:
                    own.maps[role], own.names[role] = data, name
                    near = next((t for t in texture.iter("technique") if t.find("repeatU") is not None), None)
                    if role == "base" and near is not None:
                        try:
                            u, v, x, y = (float(word(near, key, rest) or rest) for key, rest in (("repeatU", "1"), ("repeatV", "1"), ("offsetU", "0"), ("offsetV", "0")))
                        except ValueError:
                            return
                        if (u, v, x, y) != (1, 1, 0, 0) and all(map(isfinite, (u, v, x, y))) and min(abs(u), abs(v)) > 1e-6:
                            own.place = u, v, x, 1 - v - y
            if (base := tint("diffuse")) is not None:
                own.colour = (*tone(base[:3]), 1.0)
            elif look.tag == "constant" and (base := tint("emission")) is not None:
                own.colour = (*tone(base[:3]), 1.0)
            wear("base", look.find("diffuse"))
            if look.tag == "constant" and not own.maps:
                wear("base", look.find("emission"))
            if look.tag != "constant" and (glow := tint("emission")) is not None:
                own.glow = tone(glow[:3])
            if look.tag != "constant":
                wear("glow", look.find("emission"))
            for near in common.iter():
                if near.tag in ("bump", "normal") and near.find("texture") is not None:
                    wear("normal", near)
            if "normal" in own.maps:
                if __package__:
                    from . import pictures
                else:
                    import pictures
                said = pictures.role(own.names["normal"])
                own.directx = said[2]
                if said[1] != "normal":
                    del own.maps["normal"]      # A bump map holds heights and no directions.
                    self.bumps = True
            self.see(own, look, tint, amount)
            self.untold.append(own.name)       # COLLADA knows a shine of old lamps and no roughness.
        found.lost += dull([name for k, name in enumerate(self.untold)])

    def see(self, own, look, tint, amount):
        """How much shows through: a number, a tint, and which of them means solid."""
        near = look.find("transparent")
        how = near.get("opaque", "A_ONE") if near is not None else "A_ONE"
        much, through = amount("transparency"), tint("transparent")
        much = 1.0 if much is None else much
        if near is not None and near.find("texture") is not None:
            base = look.find("diffuse/texture")
            if base is None or base.get("texture") != near.find("texture").get("texture"):
                self.clear.append(own.name)
            return
        if through is None and look.find("transparency") is None:
            return
        through = through or [1.0, 1.0, 1.0, 1.0]
        solid = {"A_ONE": (through[3] if len(through) > 3 else 1.0) * much, "A_ZERO": 1 - (through[3] if len(through) > 3 else 1.0) * much,
                 "RGB_ZERO": 1 - sum(through[:3]) / 3 * much, "RGB_ONE": sum(through[:3]) / 3 * much}.get(how, 1.0)
        # Many programs write 0 where they mean solid.
        if .02 < solid < .95:
            self.clear.append(own.name)

    # ---- Meshes ----

    def geometry(self, row, bound, wanted):
        """[(Part, the point of the file for each vertex)] of a geometry."""
        mesh = row.find("mesh")
        name = (row.get("name") or row.get("id") or "")[:40]
        if mesh is None:
            self.lines |= row.find("spline") is not None or row.find("convex_mesh") is not None
            return []
        points, near = None, {}
        for want in mesh.iterfind("vertices/input"):
            near[want.get("semantic")] = want.get("source")
        if "POSITION" not in near:
            return []
        points = self.source(near["POSITION"]).flat(3)
        check(all(map(isfinite, points)) and (not points or max(map(abs, points)) < 1e12), f"The mesh {name} holds points that are no numbers. {again}")
        parts = []
        for prim in mesh:
            if prim.tag in ("lines", "linestrips"):
                self.lines = True
            if prim.tag not in ("triangles", "polylist", "polygons", "tristrips", "trifans"):
                continue
            # A mesh that names no material wears the only one of its place in the scene.
            material = bound.get(prim.get("material", ""), next(iter(bound.values())) if "material" not in prim.attrib and len(bound) == 1 else -1)
            inputs, wide = {}, 1
            for want in prim.iterfind("input"):
                at = int(want.get("offset", "0"))
                check(0 <= at < 64, f"The mesh {name} is damaged. {again}")
                wide = max(wide, at + 1)
                inputs.setdefault(want.get("semantic"), []).append((int(want.get("set") or 0), at, want.get("source")))
            if "VERTEX" not in inputs:
                continue
            spot = inputs["VERTEX"][0][1]
            for what in ("NORMAL", "TEXCOORD", "COLOR"):
                if what in near and what not in inputs:
                    inputs[what] = [(0, spot, near[what])]
            uvs = sorted(inputs.get("TEXCOORD", []))
            self.several |= len(uvs) > 1
            chosen = next((u for u in uvs if u[0] == wanted.get(prim.get("material", ""))), uvs[0] if uvs else None)
            lanes = [(inputs["NORMAL"][0][1], self.source(inputs["NORMAL"][0][2]), 3)] if "NORMAL" in inputs else [None]
            lanes.append((chosen[1], self.source(chosen[2]), 2) if chosen else None)
            lanes.append((inputs["COLOR"][0][1], self.source(inputs["COLOR"][0][2]), 4) if "COLOR" in inputs else None)
            rings, holes = self.rings(prim, wide, name)
            part = self.part(points, rings, wide, spot, lanes, name)
            if holes:
                self.found.notes.append(f"{holes} faces with holes in {name} are closed. Cut faces into triangles before the export to keep the holes.")
            if part:
                part[0].material = material
                parts.append(part)
        return parts

    def rings(self, prim, wide, name):
        """The corners of every face, as rows of numbers, `wide` for a corner."""
        out, holes = [], 0
        lists = [numbers(p.text, "i") for p in prim.iterfind("p")]
        self.budget[0] -= sum(map(len, lists))
        check(self.budget[0] >= 0, "This COLLADA file holds more than 40 million numbers. Export only what the game needs.")
        if prim.tag == "triangles":
            for row in lists:
                out += [row[k:k + 3 * wide] for k in range(0, len(row) - 3 * wide + 1, 3 * wide)]
        elif prim.tag == "polylist":
            row, at = lists[0] if lists else array("i"), 0
            for many in numbers(word(prim, "vcount"), "i"):
                check(0 <= many and at + many * wide <= len(row), f"The faces of the mesh {name} are cut off. {again}")
                if many > 2:
                    out.append(row[at:at + many * wide])
                at += many * wide
        elif prim.tag == "polygons":
            for ph in prim.iterfind("ph"):
                lists.append(numbers(word(ph, "p"), "i"))
                holes += len(ph.findall("h"))
            out = [row for row in lists if len(row) >= 3 * wide]
        else:
            for row in lists:
                corners = [row[k:k + wide] for k in range(0, len(row) - wide + 1, wide)]
                for k in range(len(corners) - 2):
                    three = (corners[0], corners[k + 1], corners[k + 2]) if prim.tag == "trifans" else (
                        corners[k + k % 2], corners[k + 1 - k % 2], corners[k + 2])
                    out.append(three[0] + three[1] + three[2])
        return out, holes

    def part(self, points, rings, wide, spot, lanes, name):
        count, made, order, out = len(points) // 3, {}, [], array("I")
        tables = [None if lane is None else (lane[0], lane[1].flat(lane[2]), lane[2], lane[1]) for lane in lanes]
        for ring in rings:
            at, corners = [], ring[spot::wide]
            check(min(corners) >= 0 and max(corners) < count, f"The mesh {name} names points that do not exist. {again}")
            for k, v in enumerate(corners):
                key = (v, *(-1 if t is None else ring[k * wide + t[0]] for t in tables))
                own = made.get(key)
                if own is None:
                    own = made[key] = len(order)
                    order.append(key)
                at.append(own)
            for three in ((0, 1, 2),) if len(at) == 3 else triangles(points, corners):
                out.extend(at[k] for k in three)
        if not out:
            return None
        part = Part(array("f", [x for key in order for x in points[key[0] * 3:key[0] * 3 + 3]]), out)
        for n, table in enumerate(tables):
            if table is None:
                continue
            _, values, lane, source = table
            most = len(values) // lane
            check(all(0 <= key[n + 1] < most for key in order), f"The mesh {name} names values that do not exist. {again}")
            row = array("f", [x for key in order for x in values[key[n + 1] * lane:key[n + 1] * lane + lane]])
            if not all(map(isfinite, row)):
                continue
            if n == 0 and any(row):
                part.n = row
            elif n == 1:
                row[1::2] = array("f", [1 - v for v in row[1::2]])
                part.uv = row
            elif n == 2:
                if len(source.lanes) < 4:
                    row[3::4] = array("f", [1.0]) * len(order)
                straight = "blender" in self.found.program.lower()
                for lane in range(3):
                    row[lane::4] = array("f", [min(max(v, 0.0), 1.0) if straight else linear(v) for v in row[lane::4]])
                row[3::4] = array("f", [min(max(v, 0.0), 1.0) for v in row[3::4]])
                if any(v < .999 for v in row):
                    part.c = row
        return part, [key[0] for key in order]

    # ---- The scene ----

    def bound(self, row):
        """Which material each part of a geometry wears here, and which set of texture coordinates."""
        out, wanted = {}, {}
        for own in row.iterfind("bind_material/technique_common/instance_material"):
            number = self.numbers.get((own.get("target") or "").lstrip("#"), -1)
            out[own.get("symbol", "")] = number
            asked = self.sets.get(number)
            for near in own.iterfind("bind_vertex_input"):
                if near.get("semantic") == asked and near.get("input_set"):
                    wanted[own.get("symbol", "")] = int(near.get("input_set"))
        if not out and len(self.numbers) > 0:
            # Some programs name the material on the mesh itself.
            out = {key: n for key, n in self.numbers.items()} | {m.get("name", ""): self.numbers[m.get("id")] for m in self.root.iterfind("library_materials/material")}
        return out, wanted

    def scene(self):
        found = self.found
        q = {"Z_UP": (-sqrt(.5), 0.0, 0.0, sqrt(.5)), "X_UP": (0.0, 0.0, sqrt(.5), sqrt(.5))}.get(self.up, (0.0, 0.0, 0.0, 1.0))
        found.things.append(Thing("Scene", -1, (0.0, 0.0, 0.0), q, (self.unit,) * 3))
        found.metres = 1.0
        asked = self.root.find("scene/instance_visual_scene")
        scene = self.to(asked.get("url"), "visual_scene") if asked is not None else None
        scene = scene if scene is not None else self.root.find("library_visual_scenes/visual_scene")
        check(scene is not None, f"This COLLADA file holds no scene. {again}")
        self.spots, self.steps, self.hangs, self.leans = {}, {}, [], []
        self.sids, kinds = {}, {"light": 0, "camera": 0}
        todo = [(kid, 0, 0, ()) for kid in reversed(list(scene.iterfind("node")))]
        while todo:
            node, above, deep, path = todo.pop()
            check(deep < 200 and len(found.things) < 60000 and node not in path, "This COLLADA file holds more than 60,000 objects, or objects inside themselves. Join them before exporting.")
            steps = Steps(node)
            t, q, s, leans = stand(steps.whole(), node.get("name", ""))
            spot = len(found.things)
            name = node.get("name") or node.get("id") or "Node"
            if leans:
                self.leans.append(name)
            found.things.append(Thing(name, above, t, q, s))
            self.steps[spot] = steps
            for key in (node.get("id"), node.get("sid"), node.get("name")):
                if key:
                    self.spots.setdefault(key, []).append(spot)
            for key in (node.get("sid"),):
                if key:
                    self.sids.setdefault(key, []).append(spot)
            for kid in node:
                if kid.tag in ("instance_geometry", "instance_controller"):
                    self.hangs.append((spot, kid, name))
                elif kid.tag in ("instance_light", "instance_camera"):
                    kinds[kid.tag[9:]] += 1
            kids = list(node.iterfind("node"))
            for kid in node.iterfind("instance_node"):
                if (far := self.to(kid.get("url"), "node")) is not None and far.tag == "node":
                    kids.append(far)
            todo += [(kid, spot, deep + 1, (*path, node)) for kid in reversed(kids)]
        told = [f"{n} {k}{'s' if n > 1 else ''}" for k, n in kinds.items() if n]
        if told:
            found.lost.append(f"{' and '.join(told)}. Place lamps in the game with the operation lamp.")
        if self.leans:
            found.lost.append(f"The slant of {', '.join(self.leans[:4])}. A game turns, moves and sizes things but does not slant them. Apply the transforms before the export.")

    def meshes(self):
        found, made = self.found, {}
        self.joints, loose, crowded = {}, 0, 0
        for spot, row, name in self.hangs:
            bound, wanted = self.bound(row)
            own = self.to(row.get("url"), "controller", "geometry") if row.tag == "instance_controller" else self.to(row.get("url"), "geometry")
            skin = None
            for _ in range(4):
                if own is None or own.tag != "controller":
                    break
                inner = own.find("skin")
                if inner is not None:
                    skin = skin if skin is not None else inner
                else:
                    inner = own.find("morph")
                    if inner is None:
                        break
                    self.shapes += max(sum(self.source(k.get("source")).count for k in inner.iterfind("targets/input") if k.get("semantic") == "MORPH_TARGET"), 1)
                own = self.to(inner.get("source"), "geometry", "controller")
            if own is None or own.tag != "geometry":
                continue
            key = own.get("id"), tuple(sorted(bound.items())), tuple(sorted(wanted.items()))
            if key not in made:
                made[key] = self.geometry(own, bound, wanted)
            parts = made[key]
            if not parts:
                continue
            if skin is None:
                found.things[spot].parts += [Part(p.p, p.i, p.n, p.uv, p.c, p.material) for p, _ in parts]
                continue
            held, more, many = self.skin(skin, row, spot, max(max(source) for _, source in parts) + 1)
            loose += more
            crowded += many
            out = []
            for p, source in parts:
                out.append(Part(p.p, p.i, p.n, p.uv, p.c, p.material, array("H", [x for v in source for x in held[v][0]]), array("f", [x for v in source for x in held[v][1]])))
            # The players read a skinned mesh from a thing of its own. Its place does not count.
            found.things.append(Thing(name + " mesh", 0, parts=out, skinned=True))
        if self.shapes:
            found.lost.append(f"{self.shapes} shape keys. The model keeps its resting shape. Apply another shape before the export if you want it.")
        if loose:
            found.notes.append(f"{loose} points without bone weights stay with their object.")
        if crowded:
            found.notes.append(f"{crowded} points follow more than four bones. They keep the four strongest.")
        if self.several:
            found.lost.append("A second set of texture coordinates. The first one is used.")
        if self.lines:
            found.lost.append("Lines and curves. Convert them to meshes before the export.")
        if self.bumps:
            found.lost.append("Bump maps that hold heights. Make a normal map from them, for example in Blender, and add it with project_add_asset.")
        if self.clear:
            found.lost.append(f"See-through surfaces ({', '.join(dict.fromkeys(self.clear[:3]))}) are solid here. For holes with hard edges use a picture with transparency.")
        found.missing = list(dict.fromkeys(self.missing))

    def skin(self, skin, row, spot, count):
        """[(four joints, four weights)] for each point of the mesh."""
        shape = numbers(word(skin, "bind_shape_matrix")) if skin.find("bind_shape_matrix") is not None else array("d")
        shape = by_columns(shape) if len(shape) == 16 else STILL
        links = {k.get("semantic"): k.get("source") for k in skin.iterfind("joints/input")}
        check("JOINT" in links and "INV_BIND_MATRIX" in links, f"A skeleton of this COLLADA file is damaged. {again}")
        names, binds = self.source(links["JOINT"]).names or [], self.source(links["INV_BIND_MATRIX"]).values
        check(len(binds) >= 16 * len(names), f"A skeleton of this COLLADA file is damaged. {again}")
        below = [s for k in row.iterfind("skeleton") for s in self.spots.get(unquote((k.text or "").strip()).lstrip("#"), [])]
        numbers_of, lost = [], []
        for n, name in enumerate(names):
            choice = self.sids.get(name) or self.spots.get(name) or []
            at = next((s for s in choice if not below or any(self.under(s, b) for b in below)), choice[0] if choice else None)
            if at is None:
                lost.append(name)
                numbers_of.append(None)
                continue
            numbers_of.append(self.joint(at, times(by_columns(binds[n * 16:n * 16 + 16]), shape)))
        if lost:
            self.found.lost.append(f"The bones {', '.join(lost[:4])}. The mesh names them, and the scene does not hold them.")
        inputs = {k.get("semantic"): (int(k.get("offset", "0")), k.get("source")) for k in skin.iterfind("vertex_weights/input")}
        check("JOINT" in inputs and "WEIGHT" in inputs, f"A skeleton of this COLLADA file is damaged. {again}")
        weights, many = self.source(inputs["WEIGHT"][1]).flat(1), numbers(word(skin, "vertex_weights/vcount"), "i")
        rows, wide = numbers(word(skin, "vertex_weights/v"), "i"), max(at for at, _ in inputs.values()) + 1
        self.budget[0] -= len(rows)
        out, at, own, loose, crowded = [], 0, None, 0, 0
        for v in range(count):
            held, n = [], many[v] if v < len(many) else 0
            check(n >= 0 and at + n * wide <= len(rows), f"The weights of this COLLADA file are cut off. {again}")
            for k in range(at, at + n * wide, wide):
                joint, weight = rows[k + inputs["JOINT"][0]], rows[k + inputs["WEIGHT"][0]]
                check(-1 <= joint < len(numbers_of) and 0 <= weight < len(weights), f"The weights of this COLLADA file are damaged. {again}")
                if joint >= 0 and numbers_of[joint] is not None and isfinite(weights[weight]) and weights[weight] > 0:
                    held.append((weights[weight], numbers_of[joint]))
            at += n * wide
            held.sort(reverse=True)
            crowded += len(held) > 4 and held[4][0] > .01
            held = held[:4]
            total = sum(w for w, _ in held)
            if total <= 0:
                loose += 1
                own = self.joint(spot, STILL) if own is None else own
                held, total = [(1.0, own)], 1.0
            out.append(([j for _, j in held] + [0] * (4 - len(held)), [w / total for w, _ in held] + [0.0] * (4 - len(held))))
        return out, loose, crowded

    def under(self, spot, root):
        while spot > root:
            spot = self.found.things[spot].parent
        return spot == root

    def joint(self, spot, m):
        key = spot, tuple(round(v, 6) for v in m)
        if key not in self.joints:
            check(len(self.joints) < 60000, "The skeleton has too many joints.")
            self.joints[key] = len(self.found.joints)
            self.found.joints.append((spot, m))
        return self.joints[key]

    # ---- Clips ----

    def track(self, animation, link):
        sampler = self.to(link, "sampler")
        if sampler is None or sampler.tag != "sampler":
            return None
        links = {k.get("semantic"): k.get("source") for k in sampler.iterfind("input")}
        if "INPUT" not in links or "OUTPUT" not in links:
            return None
        when, values = self.source(links["INPUT"]), self.source(links["OUTPUT"])
        stamps, count = when.flat(1), min(when.count, values.count)
        check(all(map(isfinite, stamps)) and values.names is None and all(map(isfinite, values.values)), f"A clip of this COLLADA file holds something that is no number. {again}")
        if not count or count > 1000000:
            return None
        lanes = values.wide
        ways = self.source(links["INTERPOLATION"]).names if "INTERPOLATION" in links else None
        ways = ways if ways and len(ways) >= count else ["LINEAR"] * count
        sides = [self.source(links[k]).values if k in links else None for k in ("IN_TANGENT", "OUT_TANGENT")]
        return Track(stamps[:count], values.values[values.at:values.at + count * lanes], lanes, ways, *sides)

    def clips(self):
        found = self.found
        rows = []             # (animation element with its parents, spot, step, lane or None, Track)
        for channel, chain in self.channels():
            target, _, rest = unquote(channel.get("target", "")).partition("/")
            sid, lane = re.match(r"([^.(]*)(.*)", rest).groups()
            spot = next((s for s in self.spots.get(target, []) if self.steps.get(s)), None)
            if spot is None:
                continue
            step = next((n for n, (_, own, _) in enumerate(self.steps[spot].rows) if own == sid), None)
            if step is None and sid == "transform":
                step = next((n for n, (kind, _, _) in enumerate(self.steps[spot].rows) if kind == "matrix"), None)
            if step is None:
                continue
            track = self.track(chain[-1], channel.get("source"))
            if track is None:
                continue
            many = len(self.steps[spot].rows[step][2])
            if lane.startswith("."):
                pick = PARTS.get(lane[1:].upper())
            elif lane:
                spots = [int(v) for v in re.findall(r"\((\d+)\)", lane)]
                pick = spots[0] * 4 + spots[1] if len(spots) == 2 else spots[0] if spots else None
            else:
                pick = None
                if track.lanes != many:
                    continue
            if lane and (pick is None or pick >= many):
                continue
            rows.append((chain, spot, step, pick, track))
        if not rows:
            return
        asked = []
        for clip in self.root.iterfind("library_animation_clips/animation_clip"):
            wanted = {(k.get("url") or "").lstrip("#") for k in clip.iterfind("instance_animation")}
            own = [r for r in rows if any(a.get("id") in wanted for a in r[0])]
            try:
                start, stop = float(clip.get("start") or 0), float(clip.get("end") or 0)
            except ValueError:
                continue
            if own and stop > start:
                asked.append(((clip.get("name") or clip.get("id") or "Clip"), own, start, stop))
        if not asked:
            asked = [("Take 001", rows, min(r[4].times[0] for r in rows), max(r[4].times[-1] for r in rows))]
        for name, own, start, stop in asked[:128]:
            check(stop - start < 1200, f"The clip {name[:40]} is longer than 20 minutes. Export it in parts.")
            if stop > start and (out := self.sample(own, start, stop)):
                found.clips.append((name, out))
        if len(asked) > 128:
            found.lost.append(f"{len(asked) - 128} clips. A character takes 128.")

    def channels(self):
        todo = [(row, (row,)) for row in reversed(list(self.root.iterfind("library_animations/animation")))]
        while todo:
            row, chain = todo.pop()
            for channel in row.iterfind("channel"):
                yield channel, chain
            todo += [(kid, (*chain, kid)) for kid in reversed(list(row.iterfind("animation")))]

    def sample(self, rows, start, stop):
        if __package__:
            from .intake_fbx import thin
        else:
            from intake_fbx import thin
        things, own = {}, []
        for _, spot, step, lane, track in rows:
            things.setdefault(spot, []).append((step, lane, track))
        for spot, tracks in things.items():
            stamps = {start, stop}
            for _, _, track in tracks:
                stamps.update(t for t in track.times if start < t < stop)
            only = all(self.steps[spot].rows[step][0] == "matrix" and lane is None for step, lane, _ in tracks)
            steps = max(int((stop - start) * RATE + .5), 1)
            # A list of whole matrices is a baked clip and keeps its frames. Anything else is drawn 30 times a second.
            if len(stamps) < steps and not only:
                stamps.update(start + (stop - start) * k / steps for k in range(steps + 1))
            kept = []
            for t in sorted(stamps):
                if not kept or t - kept[-1] >= 1 / 240:
                    kept.append(t)
            t, q, s, last = array("f"), array("f"), array("f"), None
            for when in kept:
                values = [None] * len(self.steps[spot].rows)
                for step, lane, track in tracks:
                    now = track.at(when)
                    if lane is None:
                        values[step] = now
                    else:
                        values[step] = list(self.steps[spot].rows[step][2]) if values[step] is None else values[step]
                        values[step][lane] = now[0]
                a, b, c, _ = stand(self.steps[spot].whole(values), "")
                if last and sum(x * y for x, y in zip(b, last)) < 0:
                    b = tuple(-x for x in b)
                last = b
                t.extend(a)
                q.extend(b)
                s.extend(c)
            thing, stamps = self.found.things[spot], array("f", [v - start for v in kept])
            for path, values, lanes, rest in (("translation", t, 3, thing.t), ("rotation", q, 4, thing.q), ("scale", s, 3, thing.s)):
                first = values[:lanes]
                room = 1e-4 * max(1.0, *(abs(v) for v in first)) if path == "translation" else 1e-5
                if any(abs(values[k + n] - first[n]) > room for k in range(0, len(values), lanes) for n in range(lanes)):
                    own.append((spot, path, *thin(stamps, values, lanes)))
                elif min(max(abs(a - b * side) for a, b in zip(first, rest)) for side in ((1, -1) if path == "rotation" else (1,))) > room:
                    own.append((spot, path, array("f", [0.0]), array("f", first)))
        return own if any(len(when) > 1 for _, _, when, _ in own) else []

    def read(self):
        found = self.found
        self.materials()
        self.scene()
        self.meshes()
        self.clips()
        drawn = any(t.parts for t in found.things)
        if drawn and not found.joints:
            # A moving camera or lamp moves nothing that anybody sees.
            seen = set()
            for i, thing in enumerate(found.things):
                while thing.parts and i >= 0 and i not in seen:
                    seen.add(i)
                    i = found.things[i].parent
            clips = [(name, [row for row in rows if row[0] in seen]) for name, rows in found.clips]
            found.clips = [(name, rows) for name, rows in clips if any(len(row[2]) > 1 for row in rows)]
            if found.clips:
                found.notes.append("The clips move whole objects. The model has no skeleton.")
        check(drawn or found.clips, "This COLLADA file holds no mesh and no movement. Check what your program exported.")
        return found


def read_dae(data, beside):
    return Reader(data, beside).read()
