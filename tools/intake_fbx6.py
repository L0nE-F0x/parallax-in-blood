"""FBX 6 as programs before 2011 wrote it, turned into the tree that intake_fbx.py reads.

There a mesh is part of its Model, names take the place of numbers, lists of numbers are plain values, a texture hangs on the
Model with a layer that says which face wears it, and movements stand in Takes instead of objects of their own.
"""
from array import array
from math import isfinite
import re
import struct

WHOLE = {"PolygonVertexIndex", "UVIndex", "NormalsIndex", "NormalIndex", "ColorIndex", "Materials", "TextureId", "Indexes", "Edges", "Smoothing"}
ARRAYS = WHOLE | {"Vertices", "Normals", "UV", "Colors", "Weights", "Transform", "TransformLink", "Matrix", "Key"}
# Which layer of a mesh holds the pictures for what.
WORN = {"LayerElementTexture": "DiffuseColor", "LayerElementDiffuseTextures": "DiffuseColor", "LayerElementEmissiveTextures": "EmissiveColor", "LayerElementEmissive_Textures": "EmissiveColor",
        "LayerElementBumpTextures": "Bump", "LayerElementNormalMapTextures": "NormalMap", "LayerElementTransparentTextures": "TransparentColor",
        "LayerElementShininessTextures": "ShininessExponent"}
RUN = re.compile(r'[^:{}"]*')


def run_of(text, at):
    """(the words of a long row, where it ends) in a text file. It ends before the name of the next row."""
    m = RUN.match(text, at)
    stop = m.end()
    if text[stop:stop + 1] == ":":
        stop = text.rfind("\n", at, stop)
        stop = at if stop < 0 else stop
    return text[at:stop], stop


def words(body):
    out = []
    for word in body.split(","):
        word = word.strip()
        try:
            out.append(int(word))
        except ValueError:
            try:
                out.append(float(word))
            except ValueError:
                out.append(word)
    return out


def pack(row):
    """Long rows become arrays."""
    for kid in row.kids:
        if kid.name in ARRAYS and kid.name != "Key":
            values = [v for v in kid.values if isinstance(v, (int, float))]
            kid.values = [array("i", [min(max(int(v), -2 ** 31), 2 ** 31 - 1) if isfinite(v) else 0 for v in values]) if kid.name in WHOLE else array("d", values)]
        pack(kid)


def full(name):
    """Binary files write Name\\0\\1Class, text files Class::Name."""
    name = str(name)
    return "::".join(reversed(name.split("\0\1", 1))) if "\0\1" in name else name


def upgraded(tree, Record):
    ids, home, shapes, out, links, told = {"Model::Scene": 0}, {}, {}, [], [], {"unread": 0}
    count = iter(range(1000, 1 << 40))

    def add(kind, name, sub, kids):
        ident = next(count)
        row = Record(kind, [ident, name, sub])
        row.kids = kids
        out.append(row)
        return ident

    def link(kid, above, what=None):
        row = Record("C", ["OO", kid, above] if what is None else ["OP", kid, above, what])
        links.append(row)

    def settings(row):
        for kid in row.kids:
            if kid.name == "Properties60":
                kid.name = "Properties70"
                for p in kid.kids:
                    if p.name == "Property" and len(p.values) > 2:
                        p.name, p.values = "P", [p.values[0], p.values[1], "", *p.values[2:]]
            settings(kid)

    settings(tree)
    objects = tree.one("Objects") or Record("Objects", [])
    pack(objects)
    for row in objects.kids:
        if row.name == "GlobalSettings":
            tree.kids.append(row)
            continue
        if not row.values:
            continue
        name = full(row.values[0])
        sub = str(row.values[1]) if len(row.values) > 1 else ""
        if row.name == "Model" and row.one("Vertices"):
            shape = {"Properties70", "Version", "MultiLayer", "Culling", "Shading"}
            ident = add("Model", name, sub, [k for k in row.kids if k.name in shape])
            shapes[ident] = add("Geometry", "Geometry::" + name.split("::", 1)[-1], "Mesh", [k for k in row.kids if k.name not in shape])
            link(shapes[ident], ident)
            keys = [str(k.values[0]) for k in row.all("Shape") if k.values]
            if keys:
                above = add("Deformer", "Deformer::shapes", "BlendShape", [])
                link(above, shapes[ident])
                for key in keys:
                    link(add("Deformer", "SubDeformer::" + key, "BlendShapeChannel", []), above)
        else:
            if row.name == "Model" and sub in ("Light", "Camera") and not name.split("::")[-1].startswith(("Producer ", "Camera Switcher")):
                add("NodeAttribute", name, sub, [])
            ident = add(row.name, name, sub, row.kids)
        ids.setdefault(name, ident)
        home[ident] = row
    for row in out:
        if row.name == "Pose":
            for node in row.all("PoseNode"):
                spot = node.one("Node")
                if spot and spot.values:
                    spot.values = [ids.get(full(spot.values[0]), -1)]
    kinds, worn, wears = {row.values[0]: row for row in out}, {}, {}
    for row in (tree.one("Connections") or Record("", [])).kids:
        if len(row.values) < 3:
            continue
        kid, above = ids.get(full(row.values[1])), ids.get(full(row.values[2]))
        if kid is None or above is None or kid == 0:
            continue
        kind = kinds[kid].name
        if kind == "Texture" and above in kinds and kinds[above].name == "Model":
            worn.setdefault(above, []).append(kid)
            continue
        if kind == "Material" and above in shapes:
            wears.setdefault(above, []).append(kid)
        link(kid, shapes.get(above, above) if kind == "Deformer" else above, str(row.values[3]) if len(row.values) > 3 and row.values[0] == "OP" else None)
    done = set()
    for model, textures in worn.items():
        dress(kinds.get(shapes.get(model)), textures, wears.get(model, []), link, done)
    takes(tree, ids, add, link, Record, told)
    tree.kids = [k for k in tree.kids if k.name not in ("Objects", "Connections", "Takes", "Definitions")]
    for name, kids in (("Objects", out), ("Connections", links)):
        row = Record(name, [])
        row.kids = kids
        tree.kids.append(row)
    return told


def dress(shape, textures, materials, link, done):
    """A picture of the Model goes to the material whose faces wear it."""
    if shape is None or not materials:
        return
    layer = shape.one("LayerElementMaterial")
    which = layer.value("Materials") if layer else None
    every = layer is None or not isinstance(which, array) or str(layer.value("MappingInformationType", "")) != "ByPolygon"
    for title, what in WORN.items():
        layer = shape.one(title)
        ids = layer.value("TextureId") if layer else None
        if not isinstance(ids, array) or not len(ids):
            continue
        same = str(layer.value("MappingInformationType", "")) != "ByPolygon"
        for n, material in enumerate(materials):
            face = 0 if every else next((f for f, m in enumerate(which) if m == n), None)
            if face is None:
                continue
            pick = ids[0] if same else ids[face] if face < len(ids) else -1
            if 0 <= pick < len(textures) and (material, what) not in done:
                done.add((material, what))
                link(textures[pick], material, what)


def takes(tree, ids, add, link, Record, told):
    for take in (tree.one("Takes") or Record("", [])).all("Take"):
        stack = layer = None
        for row in take.all("Model"):
            model = ids.get(full(row.values[0])) if row.values else None
            channel = next((c for c in row.all("Channel") if c.values and c.values[0] == "Transform"), None)
            if not model or channel is None:
                continue
            for part in channel.all("Channel"):
                what = {"T": "Lcl Translation", "R": "Lcl Rotation", "S": "Lcl Scaling"}.get(str(part.values[0]) if part.values else "")
                if not what:
                    continue
                still, curves = [], []
                for axis in part.all("Channel"):
                    letter = str(axis.values[0]) if axis.values else ""
                    if letter not in ("X", "Y", "Z"):
                        continue
                    rest = axis.value("Default")
                    if isinstance(rest, (int, float)) and isfinite(rest):
                        still.append(Record("P", ["d|" + letter, "Number", "", "A", float(rest)]))
                    key = axis.one("Key")
                    if key and key.values:
                        rows, whole = keys_of(key.values)
                        told["unread"] += not whole
                        if rows:
                            curves.append((letter, rows))
                if not curves:
                    continue
                if stack is None:
                    stack = add("AnimationStack", "AnimStack::" + (str(take.values[0]) if take.values else "Take"), "", [])
                    layer = add("AnimationLayer", "AnimLayer::Base", "", [])
                    link(layer, stack)
                table = Record("Properties70", [])
                table.kids = still
                node = add("AnimationCurveNode", "AnimCurveNode::" + str(part.values[0]), "", [table])
                link(node, layer)
                link(node, model, what)
                for letter, rows in curves:
                    data = {"KeyTime": array("q", [r[0] for r in rows]), "KeyValueFloat": array("f", [r[1] for r in rows]), "KeyAttrFlags": array("i", [r[2] for r in rows]),
                            "KeyAttrDataFloat": array("f", [v for r in rows for v in (r[3], r[4], reach(r[5], r[6]), 0.0)]), "KeyAttrRefCount": array("i", [1] * len(rows))}
                    link(add("AnimationCurve", "AnimCurve::", "", [Record(name, [value]) for name, value in data.items()]), node, "d|" + letter)


HELD, NEXT, LINE, CURVED = 2, 0x102, 4, 8 | 0x3000000


def reach(out_by, in_by):
    return struct.unpack("<f", struct.pack("<2H", *(min(max(int(v * 9999 + .5), 1), 9999) for v in (out_by, in_by))))[0]


def keys_of(values):
    """([time, value, way, slope behind it, slope before the next, reach of both handles]), and whether all of them were read. Slopes are per second."""
    letter = lambda k: (chr(values[k]) if isinstance(values[k], int) and 0 < values[k] < 128 else str(values[k])) if k < len(values) else ""
    number = lambda k: float(values[k]) if k < len(values) and isinstance(values[k], (int, float)) and isfinite(values[k]) else None
    rows, at, whole, own = [], 0, True, []
    while at + 2 < len(values):
        when, value, way = number(at), number(at + 1), letter(at + 2)
        if when is None or value is None or abs(when) > 2 ** 62:
            whole = False
            break
        row, at = [int(when), value, LINE, 0.0, 0.0, 1 / 3, 1 / 3], at + 3
        rows.append(row)
        if way == "C":
            row[2], at = (NEXT if letter(at) == "n" else HELD), at + 1
        elif way == "U":
            kind, at, sides = letter(at), at + 1, 1
            row[2] = CURVED
            if kind in ("s", "b"):
                row[3], row[4], at = number(at) or 0.0, number(at + 1) or 0.0, at + 2
            elif kind == "a":
                own.append(len(rows) - 1)
            elif kind == "p":
                own.append(len(rows) - 1)
                at, sides = at + 2, 2
            elif kind == "t":
                own.append(len(rows) - 1)
                at, sides = at + 3, 0
            else:
                whole = False
                break
            for _ in range(sides):
                side, at = letter(at), at + 1
                for n in {"a": (5, 6), "l": (6,), "r": (5,)}.get(side, ()):
                    row[n], at = number(at) or 1 / 3, at + 1
                if side not in ("n", "a", "l", "r", "c"):
                    whole = False
            if not whole:
                break
        elif way != "L":
            whole = False
            break
    rows = [r for k, r in enumerate(rows) if not k or r[0] > rows[k - 1][0]]
    for k in own:
        if k + 1 < len(rows):
            rows[k][3], rows[k][4] = smooth(rows, k), smooth(rows, k + 1)
    return rows, whole


def smooth(rows, k):
    """The slope through a key that has none of its own: that of its neighbours, and flat at a turning point."""
    if not 0 < k < len(rows) - 1 or (rows[k][1] - rows[k - 1][1]) * (rows[k + 1][1] - rows[k][1]) <= 0:
        return 0.0
    return (rows[k + 1][1] - rows[k - 1][1]) / ((rows[k + 1][0] - rows[k - 1][0]) / 46186158000)
