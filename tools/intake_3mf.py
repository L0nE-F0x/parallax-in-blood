"""Our own reader for 3MF, the files of 3D printing: objects, parts of parts, colours and pictures in their real size."""
from array import array
from math import isfinite
import io
import re

if __package__:
    from . import join_moves
    from .intake_dae import tree_of
    from .intake_files import Archive
    from .intake_mesh import Found, Material, Part, Thing, check, dull, inverse, linear, matrix, moved, times
else:
    import join_moves
    from intake_dae import tree_of
    from intake_files import Archive
    from intake_mesh import Found, Material, Part, Thing, check, dull, inverse, linear, matrix, moved, times

again = "Export or download it again."
UNITS = {"micron": 1e-6, "millimeter": 1e-3, "centimeter": 1e-2, "inch": .0254, "foot": .3048, "meter": 1.0}
MAIN = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"


def colour(text):
    """#RRGGBB or #RRGGBBAA as linear numbers."""
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?", text or ""):
        return (1.0, 1.0, 1.0, 1.0)
    row = [int(text[k:k + 2], 16) / 255 for k in range(1, len(text), 2)] + [1.0]
    return (*(linear(v) for v in row[:3]), row[3])


def placed(text):
    if not text:
        return None
    try:
        v = [float(x) for x in text.split()]
    except ValueError:
        v = []
    check(len(v) == 12 and all(map(isfinite, v)), f"A part of this 3MF file has a damaged place. {again}")
    return (*v[0:3], 0.0, *v[3:6], 0.0, *v[6:9], 0.0, *v[9:12], 1.0)


class Reader:
    def __init__(self, data):
        self.zip = Archive(io.BytesIO(data))
        self.lower = {name.lower(): name for name in self.zip.sizes}
        self.found, self.files, self.materials = Found("3MF", metres=1.0), {}, {}
        self.odd, self.clear, self.left, self.spent = [], [], 256 << 20, 0

    def open(self, path):
        name = self.lower.get(path.replace("\\", "/").lstrip("/").lower())
        check(name, f"This 3MF file has no {re.sub('[^ -~]', '?', path)[-60:]}. {again}")
        self.left -= self.zip.sizes[name]
        check(self.left >= 0, "This 3MF file unpacks to more than 256 MiB. Export only what the game needs.")
        return self.zip.read(name, 128 << 20)

    def model(self, path):
        key = path.lstrip("/").lower()
        if key not in self.files:
            root = tree_of(self.open(path), "3MF")
            check(root.tag == "model", f"This 3MF file holds no model. {again}")
            own = {"path": key, "root": root, "size": UNITS.get(root.get("unit", "millimeter"), 1e-3), "objects": {}, "groups": {}}
            for row in root.iterfind("resources/*"):
                (own["objects"] if row.tag == "object" else own["groups"]).setdefault(row.get("id"), row)
            self.files[key] = own
        return self.files[key]

    def main(self):
        path = "3D/3dmodel.model"
        # The list of what is where counts as a hidden file, which archives leave out.
        list_ = next((r for r in self.zip.zip.infolist() if r.filename.lower() == "_rels/.rels" and 0 < r.file_size < 1 << 20), None)
        if list_ is not None:
            self.zip.rows[list_.filename] = list_
            for row in tree_of(self.zip.read(list_.filename, 1 << 20), "3MF"):
                if row.get("Type") == MAIN and row.get("Target"):
                    path = row.get("Target")
                    break
        return self.model(path)

    # ---- Materials ----

    def material(self, own, key, make):
        key = own["path"], *key
        if key not in self.materials:
            self.materials[key] = len(self.found.materials)
            self.found.materials.append(make())
        return self.materials[key]

    def group(self, own, ident):
        """('base', rows), ('colour', rows) or ('picture', rows, texture) for a list of properties."""
        cache = own.setdefault("read", {})
        if ident in cache:
            return cache[ident]
        row, out = own["groups"].get(ident), None
        if row is not None and row.tag == "basematerials":
            out = "base", [(k.get("name", "")[:60] or "Material", colour(k.get("displaycolor"))) for k in row.iterfind("base")]
        elif row is not None and row.tag == "colorgroup":
            out = "colour", [colour(k.get("color")) for k in row.iterfind("color")]
        elif row is not None and row.tag == "texture2dgroup":
            try:
                spots = [(float(k.get("u")), 1 - float(k.get("v"))) for k in row.iterfind("tex2coord")]
            except (TypeError, ValueError):
                raise ValueError(f"The picture places of this 3MF file are damaged. {again}") from None
            check(all(isfinite(v) for p in spots for v in p), f"The picture places of this 3MF file are damaged. {again}")
            out = "picture", spots, row.get("texid")
        elif row is not None and row.tag == "compositematerials":
            under = self.group(own, row.get("matid"))
            if under and under[0] == "base":
                rows, picks = [], [int(v) for v in row.get("matindices", "").split()]
                for k in row.iterfind("composite"):
                    parts = [float(v) for v in k.get("values", "").split()][:len(picks)]
                    total = sum(parts) or 1.0
                    rows.append(tuple(sum(p * under[1][m][1][c] for p, m in zip(parts, picks)) / total for c in range(4)))
                out = "colour", rows
        elif row is not None and row.tag == "multiproperties":
            out = "several", [k.get("pindices", "").split() for k in row.iterfind("multi")], row.get("pids", "").split()
        cache[ident] = out
        return out

    def painted(self, own, ident):
        def make():
            row = own["groups"].get(ident)
            out = Material("Picture " + str(ident))
            name = row.get("path", "") if row is not None and row.tag == "texture2d" else ""
            check(name, f"This 3MF file names a picture that it does not hold. {again}")
            out.maps["base"], out.names["base"] = self.open(name), name.rpartition("/")[2]
            return out
        return self.material(own, ("picture", ident), make)

    def surface(self, own, ident, picks):
        """(material, colours of three corners or None, picture places or None)"""
        kind = self.group(own, ident) if ident is not None else None
        if kind is None:
            if ident is not None:
                self.odd.append("materials of a kind that only printers know")
            return -1, None, None
        if kind[0] == "several":
            rows, best = kind[1], (-1, None, None)
            for n, below in enumerate(kind[2]):
                inner = [int(rows[p][n]) if p < len(rows) and n < len(rows[p]) else 0 for p in picks]
                got = self.surface(own, below, inner)
                # A picture counts more than a colour, and a colour more than the plain material.
                if best[2] is None and (got[2] is not None or got[1] is not None or best[0] < 0):
                    best = got
            if len(kind[2]) > 1:
                self.odd.append("several colours or pictures on top of each other. The one that shows most came in")
            return best
        check(all(0 <= p < len(kind[1]) for p in picks), f"A face of this 3MF file names a colour that does not exist. {again}")
        if kind[0] == "base":
            def make():
                name, tint = kind[1][picks[0]]
                if tint[3] < .95:
                    self.clear.append(name)
                return Material(name, (*tint[:3], 1.0))
            return self.material(own, ("base", ident, picks[0]), make), None, None
        if kind[0] == "colour":
            return -1, [kind[1][p] for p in picks], None
        return self.painted(own, kind[2]), None, [kind[1][p] for p in picks]

    # ---- Objects ----

    def mesh(self, own, row):
        """The parts of one object, one for each material."""
        cache, ident = own.setdefault("meshes", {}), row.get("id")
        if ident in cache:
            return cache[ident]
        mesh, points = row.find("mesh"), array("d")
        try:
            for v in mesh.iterfind("vertices/vertex"):
                points.extend((float(v.get("x")), float(v.get("y")), float(v.get("z"))))
            faces = [(tuple(int(t.get(k)) for k in ("v1", "v2", "v3")), t.get("pid"), t.get("p1"), t.get("p2"), t.get("p3")) for t in mesh.iterfind("triangles/triangle")]
            base = row.get("pid"), int(row.get("pindex") or 0)
            count = len(points) // 3
            check(len(faces) <= 1000000 and count <= 3000000, "This 3MF file has more than a million triangles. Reduce it first, in Blender with the modifier Decimate.")
            check(all(map(isfinite, points)) and all(0 <= v < count for f in faces for v in f[0]), f"The object {row.get('name') or ident} of this 3MF file names points that do not exist. {again}")
            groups = {}
            for corners, pid, *picks in faces:
                if len(set(corners)) < 3:
                    continue
                if pid is None and picks[0] is None:
                    pid, picks = base[0], [base[1]] * 3
                else:
                    pid = base[0] if pid is None else pid
                    picks = [int(picks[0] or 0)] + [int(p if p is not None else picks[0] or 0) for p in picks[1:]]
                material, tints, places = self.surface(own, pid, picks)
                key = material, tints is not None, places is not None
                made, order, out = groups.setdefault(key, ({}, [], array("I")))
                for n, v in enumerate(corners):
                    corner = v, tints[n] if tints else None, places[n] if places else None
                    spot = made.get(corner)
                    if spot is None:
                        spot = made[corner] = len(order)
                        order.append(corner)
                    out.append(spot)
        except (TypeError, ValueError) as error:
            raise error if str(error).startswith(("This ", "The ", "A ")) else ValueError(f"The object {row.get('name') or ident} of this 3MF file is damaged. {again}") from None
        parts = []
        for (material, tinted, wears), (_, order, out) in groups.items():
            part = Part(array("f", [x for v, _, _ in order for x in points[v * 3:v * 3 + 3]]), out, material=material)
            if tinted:
                part.c = array("f", [x for _, c, _ in order for x in (*c[:3], 1.0)])
                if any(c[3] < .95 for _, c, _ in order):
                    self.clear.append(row.get("name") or "colours")
            if wears:
                part.uv = array("f", [x for _, _, p in order for x in p])
            parts.append(part)
        for extra in mesh:
            if extra.tag not in ("vertices", "triangles", "trianglesets"):
                self.odd.append({"beamlattice": "a lattice of beams"}.get(extra.tag, "parts that only printers know"))
        cache[ident] = parts
        return parts

    def put(self, own, ident, above, m, deep, name=""):
        check(deep < 32 and len(self.found.things) < 20000, "This 3MF file holds more than 20,000 parts, or parts inside themselves.")
        row = own["objects"].get(ident)
        check(row is not None, f"This 3MF file names the object {ident}, and does not hold it. {again}")
        spot = len(self.found.things)
        name = row.get("name") or name or f"Object {ident}"
        whole, bake = times(above, m) if m else above, []
        self.found.things.append(Thing(name, 0))
        if row.find("mesh") is not None:
            parts = self.mesh(own, row)
            self.spent += sum(len(p.i) for p in parts)
            check(self.spent <= 9000000, "This 3MF file has more than 3 million triangles with all its copies. Export fewer of them.")
            bake = [moved(p, whole) for p in parts]
        elif row.find("components") is None:
            self.odd.append("a shape made of a formula")
        self.found.things[spot].parts = bake
        for kid in row.iterfind("components/component"):
            far = self.model(kid.get("path")) if kid.get("path") else own
            self.put(far, kid.get("objectid"), whole, placed(kid.get("transform")), deep + 1, name)

    def read(self):
        own, found = self.main(), self.found
        half = .5 ** .5
        found.things.append(Thing("Scene", -1, (0.0, 0.0, 0.0), (-half, 0.0, 0.0, half), (own["size"],) * 3))
        found.program = next((re.sub(r"[^ -~]+", " ", (k.text or ""))[:60].strip() for k in own["root"].iterfind("metadata") if k.get("name") == "Application"), "")
        self.words = [f"{k.get('name')}: {(k.text or '').strip()}" for k in own["root"].iterfind("metadata") if k.get("name") in ("Title", "Designer", "Copyright", "LicenseTerms") and (k.text or "").strip()]
        items = own["root"].findall("build/item")
        for item in items:
            far = self.model(item.get("path")) if item.get("path") else own
            size = far["size"] / own["size"]
            m = placed(item.get("transform"))
            if size != 1:
                m = times(m or matrix((0, 0, 0), (0, 0, 0, 1), (1, 1, 1)), matrix((0, 0, 0), (0, 0, 0, 1), (size,) * 3))
            self.put(far, item.get("objectid"), matrix((0, 0, 0), (0, 0, 0, 1), (1, 1, 1)), m, 0)
        check(items, f"This 3MF file prints nothing: it lists no object to build. {again}")
        odd = list(dict.fromkeys(self.odd))
        check(any(t.parts for t in found.things), f"This 3MF file holds no surface{', only ' + ' and '.join(odd) if odd else ''}. Turn it into a mesh in the program that made it, and export it again.")
        for what in odd:
            found.lost.append(f"{what[0].upper()}{what[1:]}.")
        if self.clear:
            found.lost.append(f"See-through surfaces ({', '.join(dict.fromkeys(self.clear[:3]))}) are solid here. For holes with hard edges use a picture with transparency.")
        found.lost += dull([m.name for m in found.materials])
        return found


def read_3mf(data, beside):
    return Reader(data).read()


def words_of(data):
    """What the file says about its maker."""
    try:
        own = Reader(data).main()
        rows = {k.get("name"): " ".join((k.text or "").split()) for k in own["root"].iterfind("metadata")}
    except (ValueError, KeyError, OSError):
        return ""
    if not any(rows.get(k) for k in ("Designer", "Copyright", "LicenseTerms")):
        return ""
    return ". ".join(rows[k].rstrip(".") for k in ("Title", "Designer", "Copyright", "LicenseTerms") if rows.get(k))
