"""Readers for OBJ with MTL, STL and PLY. They get untrusted bytes and check every count before they use it."""
from array import array
from math import isfinite, sqrt
import re
import struct
import sys

if __package__:
    from .intake_mesh import CORNERS, dull, Found, Material, Part, ROUGH, STILL, Thing, check, linear, triangles
else:
    from intake_mesh import CORNERS, dull, Found, Material, Part, ROUGH, STILL, Thing, check, linear, triangles

MOST = 6000000   # corners before a model is refused as too large
BIG = sys.byteorder == "big"


def tones(v):
    """A colour from 0 to 255 or 0 to 1, as light."""
    return tuple(linear(x) for x in v)


def turned(points, up):
    """Y up, from a file that has Z up."""
    if up == "z":
        y = array("f", points[2::3])
        z = array("f", [-v for v in points[1::3]])
        points[1::3], points[2::3] = y, z
    return points


# ---- OBJ -----------------------------------------------------------------------

MAPS = {"map_kd": "base", "map_ke": "glow", "map_d": "opacity", "map_bump": "normal", "bump": "normal", "norm": "normal", "map_kn": "normal", "map_pr": "rough",
        "map_pm": "metal", "map_ns": "gloss", "map_ao": "ao", "map_orm": "orm", "map_rma": "rma"}
TAKES = {"-blendu": 1, "-blendv": 1, "-boost": 1, "-mm": 2, "-o": 3, "-s": 3, "-t": 3, "-texres": 1, "-clamp": 1, "-bm": 1, "-imfchan": 1, "-type": 1, "-cc": 1}


def map_line(words):
    """The file name of a map and its scale and offset. Options come first, and names may hold spaces."""
    k, scale, offset = 0, [1.0, 1.0], [0.0, 0.0]
    while k < len(words) and words[k].lower() in TAKES:
        key, k, got = words[k].lower(), k + 1, []
        while k < len(words) - 1 and len(got) < TAKES[key] and (key in ("-imfchan", "-type", "-cc", "-clamp", "-blendu", "-blendv") or number(words[k]) is not None):
            got.append(words[k])
            k += 1
        if key in ("-s", "-o") and got:
            into = scale if key == "-s" else offset
            into[:len(got[:2])] = [number(v) or 0.0 for v in got[:2]]
    place = () if scale == [1, 1] and offset == [0, 0] else (scale[0], scale[1], offset[0], 1 - scale[1] - offset[1])
    return " ".join(words[k:]), place


def number(word):
    try:
        v = float(word)
    except ValueError:
        return None
    return v if isfinite(v) else None


def numbers(words, count, where):
    out = [number(w) for w in words[:count]]
    check(len(out) == count and None not in out, f"{where} holds something that is no number.")
    return out


def lines(data):
    text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace").lstrip("\ufeff")
    return re.sub(r"\\\r?\n", " ", text).splitlines()


def read_mtl(data, found, beside, linear_colours):
    own, out = None, {}
    for n, line in enumerate(lines(data), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        key, rest = words[0].lower(), words[1:]
        if key == "newmtl":
            own = Material(" ".join(rest) or "Material")
            own.asked, own.told = {}, False
            out[own.name] = own
            check(len(out) <= 4096, "The MTL file has more than 4096 materials.")
        elif own is None or not rest:
            continue
        elif key in ("kd", "ke"):
            v = [number(w) for w in rest[:3]]
            v = v * 3 if len(v) == 1 else v
            if len(v) == 3 and None not in v:
                v = tuple(min(max(x, 0.0), 1.0) for x in v) if linear_colours else tones(v)
                if key == "kd":
                    own.colour = (*v, 1.0)
                else:
                    own.glow = v
        elif key in ("ns", "pr", "pm", "d", "tr") and (v := number(rest[-1])) is not None:
            own.told = own.told or key in ("ns", "pr")
            if key == "ns":
                own.rough = 1 - sqrt(min(max(v, 0.0), 1000.0) / 1000)
            elif key == "pr":
                own.rough = v
            elif key == "pm":
                own.metal = v
            elif (v if key == "d" else 1 - v) < .95:
                own.clear = True
        elif key in MAPS:
            name, place = map_line(rest)
            own.asked[MAPS[key]] = name
            own.place = place or own.place
    return out


def read_obj(data, beside, up="y"):
    found = Found("OBJ")
    v, vt, vn, tint, groups, mtl = array("f"), array("f"), array("f"), {}, {}, {}
    own = groups.setdefault(("", ""), {"key": {}, "order": [], "i": array("I"), "bad": 0})
    name = material = ""
    strange, loose, total, hidden = 0, 0, 0, {}
    program = re.search(rb"(?im)^#.*?(blender[^\r\n]{0,20}|zbrush|3ds max[^\r\n]{0,20}|maya|meshlab|wavefront obj file created by [^\r\n]{0,30})", data[:4096])
    found.program = program[1].decode("ascii", "replace").strip() if program else ""
    libraries = []
    for n, line in enumerate(lines(data), 1):
        words = line.split()
        if not words:
            continue
        key = words[0]
        if key == "v":
            row = numbers(words[1:], 3, f"Line {n}")
            if len(words) in (7, 8) and None not in (rgb := [number(w) for w in words[-3:]]):
                tint[len(v) // 3] = rgb
            v.extend(row)
        elif key == "vt":
            row = numbers(words[1:] + ["0"], 2, f"Line {n}")
            vt.extend((row[0], 1 - row[1]))
        elif key == "vn":
            vn.extend(numbers(words[1:], 3, f"Line {n}"))
        elif key == "f":
            ring, sizes = [], (len(v) // 3, len(vt) // 2, len(vn) // 3)
            for word in words[1:]:
                row = []
                for k, ref in enumerate(word.split("/")[:3]):
                    try:
                        at = int(ref) if ref else 0
                    except ValueError:
                        at = 0
                        check(k, f"Line {n} holds a face with something that is no number.")
                    at = at - 1 if at > 0 else sizes[k] + at if at < 0 else -1
                    if not 0 <= at < sizes[k]:
                        # A bad texture or normal number costs that number. A bad corner costs the face.
                        check(k or ref, f"Line {n} holds a face without corners.")
                        strange += bool(ref)
                        at = -1
                    row.append(at)
                ring.append((*row, -1, -1)[:3])
            if len(ring) < 3 or any(c[0] < 0 for c in ring):
                own["bad"] += 1
                continue
            total += 3 * (len(ring) - 2)
            check(total <= MOST, f"The model has more than {MOST // 3:,} triangles. The most is {CORNERS // 3:,}. Reduce it first, in Blender with the modifier Decimate.")
            keys, order = own["key"], own["order"]
            at = []
            for corner in ring:
                spot = keys.get(corner)
                if spot is None:
                    spot = keys[corner] = len(order)
                    order.append(corner)
                at.append(spot)
            for three in triangles(v, [c[0] for c in ring]):
                own["i"].extend(at[k] for k in three)
        elif key in ("usemtl", "o", "g"):
            if key == "usemtl":
                material = " ".join(words[1:])
            else:
                name = " ".join(words[1:])
            solid = name if name.lower().startswith(("collision", "ucx_", "ubx_", "usp_", "ucp_")) else ""
            own = groups.setdefault((solid, material), {"key": {}, "order": [], "i": array("I"), "bad": 0})
            check(len(groups) <= 8192, "The model has more than 8192 materials and objects.")
        elif key == "mtllib":
            libraries.append(" ".join(words[1:]))
        elif key in ("l", "p"):
            loose += 1
        elif key in ("curv", "surf", "cstype"):
            hidden["curves"] = 1
    check(total or not hidden, "This OBJ holds curved surfaces and no triangles. Convert it to a mesh in your 3D program and export it again.")
    check(total, "This OBJ holds no faces." + (" A corner of every face is missing, so the file is cut off." if own["bad"] else " Check what your program exported."))
    for library in libraries[:16]:
        spots = [p for p in [beside.find(library)] if p] or [p for p in map(beside.find, library.split()) if p]
        for spot in spots:
            mtl.update(read_mtl(beside.get(spot), found, beside, "blender" in found.program.lower()))
        if not spots:
            found.lost.append(f"The materials: {library[:80]} is not beside the model. Put it there and import again.")
    named, clear = {}, []
    for (solid, material), group in groups.items():
        if not len(group["i"]):
            continue
        if material not in named:
            own = mtl.get(material) or Material(material or "Plain")
            named[material] = len(found.materials)
            found.materials.append(own)
            if getattr(own, "clear", False):
                clear.append(own.name)
        order = group["order"]
        part = Part(array("f", [x for c in order for x in v[c[0] * 3:c[0] * 3 + 3]]), group["i"], material=named[material])
        if len(vt) and any(c[1] >= 0 for c in order):
            part.uv = array("f", [x for c in order for x in (vt[c[1] * 2:c[1] * 2 + 2] if c[1] >= 0 else (0, 0))])
        if len(vn) and all(c[2] >= 0 for c in order):
            part.n = array("f", [x for c in order for x in vn[c[2] * 3:c[2] * 3 + 3]])
        if tint:
            top = 255 if max(max(t) for t in tint.values()) > 1 else 1
            part.c = array("f", [x for c in order for x in (*tones([t / top for t in tint.get(c[0], (top,) * 3)]), 1)])
        turned(part.p, up)
        if part.n is not None:
            turned(part.n, up)
        found.things.append(Thing(f"collision_{solid}" if solid else "", parts=[part]))
    bad = sum(g["bad"] for g in groups.values())
    if bad:
        found.lost.append(f"{bad} faces name points that do not exist. The file may be cut off. Export it again if something is missing.")
    if strange > bad:
        found.notes.append("Some faces name texture coordinates or normals that do not exist. They got new ones.")
    if loose:
        found.lost.append(f"{loose} loose lines and points. Only surfaces are drawn.")
    found.lost += dull([m.name for m in found.materials if getattr(m, "told", None) is False and "base" in m.asked and not any(key in m.asked for key in ROUGH)])
    if clear:
        found.lost.append(f"See-through surfaces ({', '.join(clear[:3])}) are solid here. For holes with hard edges use a picture with transparency.")
    return found


# ---- STL -----------------------------------------------------------------------

def read_stl(data, up="z"):
    found = Found("STL")
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else 0
    points, colours = array("f"), None
    if len(data) >= 84 + 50 * count and count and not (data[:5].lower() == b"solid" and len(data) != 84 + 50 * count and b"facet" in data[:1024]):
        check(count * 3 <= MOST, f"The model has {count:,} triangles. The most is {CORNERS // 3:,}. Reduce it first, in Blender with the modifier Decimate.")
        body = memoryview(data)[84:84 + 50 * count]
        points = array("f", bytes(36 * count))
        view, step = memoryview(points).cast("B"), 50
        for f in range(count):
            view[f * 36:f * 36 + 36] = body[f * step + 12:f * step + 48]
        if BIG:
            points.byteswap()
        if any(body[k * 50 + 49] & 128 for k in range(0, count, max(count // 64, 1))):
            # The way of VisCAM and most others: 5 bits for each colour.
            colours = array("f")
            for f in range(count):
                w = body[f * 50 + 48] | body[f * 50 + 49] << 8
                rgb = tones(((w >> 10 & 31) / 31, (w >> 5 & 31) / 31, (w & 31) / 31)) if w >> 15 else (1.0, 1.0, 1.0)
                colours.extend((*rgb, 1.0) * 3)
    else:
        check(data[:5].lower() == b"solid" or b"vertex" in data[:4096], f"This STL is cut off: its head names {count:,} triangles, and only {max(len(data) - 84, 0) // 50:,} are there. Export or download it again.")
        found.format = "STL (text)"
        for row in re.finditer(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data):
            points.extend(numbers([w.decode("ascii", "replace") for w in row.groups()], 3, "A corner of this STL"))
            check(len(points) <= MOST * 3, f"The model has more than {MOST // 3:,} triangles. Reduce it first.")
        cut = len(points) % 9
        if cut or b"endsolid" not in data[-400:].lower():
            check(len(points) >= 9, "This STL holds no complete triangle. Export or download it again.")
            found.lost.append("The end of the file: it stops in the middle. Export or download it again if something is missing.")
            points = points[:len(points) - cut]
    check(len(points), "This STL holds no triangles. Check what your program exported.")
    check(all(map(isfinite, points)), "This STL holds points that are no numbers, so it is damaged. Export or download it again.")
    # Corners at the same place are one vertex. Every colour keeps its own.
    raw, made, order, i = points.tobytes(), {}, array("I"), array("I")
    for k in range(len(points) // 3):
        key = raw[k * 12:k * 12 + 12] if colours is None else (raw[k * 12:k * 12 + 12], colours[k * 4], colours[k * 4 + 1], colours[k * 4 + 2])
        at = made.get(key)
        if at is None:
            at = made[key] = len(order)
            order.append(k)
        i.append(at)
    part = Part(turned(array("f", [x for k in order for x in points[k * 3:k * 3 + 3]]), up), i)
    if colours is not None:
        part.c = array("f", [x for k in order for x in colours[k * 4:k * 4 + 4]])
    found.things.append(Thing(parts=[part]))
    found.notes.append("STL has no materials and no unit." + (" It was read with Z up. Give up=y if it lies on its side." if up == "z" else ""))
    return found


# ---- PLY -----------------------------------------------------------------------

KINDS = {"char": "b", "int8": "b", "uchar": "B", "uint8": "B", "short": "h", "int16": "h", "ushort": "H", "uint16": "H", "int": "i", "int32": "i",
         "uint": "I", "uint32": "I", "float": "f", "float32": "f", "double": "d", "float64": "d"}


def read_ply(data, beside, up="z"):
    found, stop = Found("PLY"), data.find(b"end_header", 0, 1 << 20)
    check(stop > 0, "The head of this PLY file has no end. Export or download it again.")
    head, body = data[:stop].decode("latin-1").split("\n"), data.find(b"\n", stop) + 1
    if not body:
        body = stop + 11
    form, elements, pictures_named = "", [], []
    for line in head:
        words = line.split()
        if words[:1] == ["format"]:
            form = words[1] if len(words) > 1 else ""
        elif words[:1] == ["comment"] and len(words) > 2 and words[1].lower() == "texturefile":
            pictures_named.append(" ".join(words[2:]))
        elif words[:1] in (["comment"], ["obj_info"]) and "blender" in line.lower():
            found.program = "Blender"
        elif words[:1] == ["element"]:
            check(len(words) == 3 and words[2].isdigit() and int(words[2]) <= MOST, "This PLY file has a damaged head or too many points.")
            elements.append((words[1], int(words[2]), []))
        elif words[:1] == ["property"] and elements:
            check(len(elements[-1][2]) < 200 and (len(words) == 3 and words[1] in KINDS or len(words) == 5 and words[1] == "list" and {words[2], words[3]} <= KINDS.keys()),
                  f"This PLY file has an unknown property: {line.strip()[:60]}.")
            elements[-1][2].append((words[-1].lower(), KINDS[words[1]] if len(words) == 3 else (KINDS[words[2]], KINDS[words[3]])))
    check(form in ("ascii", "binary_little_endian", "binary_big_endian"), "This PLY file does not say how it is written. Export it again.")
    order = ">" if form == "binary_big_endian" else "<"
    found.format = "PLY (text)" if form == "ascii" else "PLY"
    short = "This PLY file is cut off. Its head names more points or faces than there are. Export or download it again."
    at, columns, faces, strips, forms, coordinates = body, {}, [], None, {}, None
    text = iter(data[body:].split()) if form == "ascii" else None
    for title, count, rows in elements:
        lists = any(isinstance(kind, tuple) for _, kind in rows)
        if not rows:
            continue
        if text is not None:
            table = {name: [] for name, _ in rows}
            try:
                for _ in range(count):
                    for name, kind in rows:
                        if isinstance(kind, tuple):
                            most = int(next(text))
                            check(0 <= most <= 4096, "A face of this PLY file has too many corners.")
                            table[name].append([float(next(text)) for _ in range(most)])
                        else:
                            table[name].append(float(next(text)))
            except StopIteration:
                raise ValueError(short) from None
            except ValueError as error:
                raise error if "PLY" in str(error) else ValueError("This PLY file holds something that is no number. Export it again.") from None
        elif not lists:
            row = struct.Struct(order + "".join(kind for _, kind in rows))
            check(at + row.size * count <= len(data), short)
            packed = list(zip(*row.iter_unpack(memoryview(data)[at:at + row.size * count]))) if count else [()] * len(rows)
            table = {name: values for (name, _), values in zip(rows, packed)}
            at += row.size * count
        else:
            table = {name: [] for name, _ in rows}
            steps = [(table[name], *( (struct.Struct(order + kind[0]), kind[1], struct.calcsize(kind[1])) if isinstance(kind, tuple) else (struct.Struct(order + kind), None, 0)))
                     for name, kind in rows]
            try:
                for _ in range(count):
                    for into, head_row, kind, wide in steps:
                        value, = head_row.unpack_from(data, at)
                        at += head_row.size
                        if kind is None:
                            into.append(value)
                            continue
                        check(0 <= value <= 4096 or title == "tristrips" and 0 <= value <= MOST, "A face of this PLY file has too many corners.")
                        into.append(struct.unpack_from(f"{order}{int(value)}{kind}", data, at))
                        at += wide * int(value)
            except struct.error:
                raise ValueError(short) from None
        if title == "vertex":
            columns, forms = table, dict(rows)
        elif title == "face":
            faces = next((table[name] for name in ("vertex_indices", "vertex_index", "vertex_indexes") if name in table), [])
            coordinates = table.get("texcoord")
        elif title == "tristrips":
            strips = next(iter(table.values()), [])
    check({"x", "y", "z"} <= columns.keys(), "This PLY file has no points with x, y and z.")
    count = len(columns["x"])
    if strips:
        for strip in strips:
            ring = []
            for v in map(int, strip):
                ring = [] if v < 0 else [*ring, v]
                if len(ring) >= 3:
                    a, b, c = ring[-3:]
                    faces.append((a, b, c) if len(ring) % 2 else (b, a, c))
    check(faces, f"This PLY holds {count:,} points and no faces, as a scanner writes it. Make a surface from them first, for example with MeshLab, and import that.")
    p = array("f", bytes(12 * count))
    try:
        for k, axis in enumerate("xyz"):
            p[k::3] = array("f", columns[axis])
        i = array("I")
        for ring in faces:
            corners = [int(v) for v in ring]
            check(len(corners) >= 3 and min(corners) >= 0 and max(corners) < count if corners else True, "A face of this PLY file names a missing point. The file is damaged. Export it again.")
            if corners:
                i.extend(corners[k] for three in triangles(p, corners) for k in three)
            check(len(i) <= MOST, f"The model has more than {MOST // 3:,} triangles. Reduce it first.")
    except (OverflowError, ValueError) as error:
        raise error if "PLY" in str(error) or "model" in str(error) else ValueError("This PLY file holds numbers that are out of range. Export it again.") from None
    check(all(map(isfinite, p)), "This PLY file holds points that are no numbers. Export it again.")

    def lanes(*names, last=None):
        if not set(names) <= columns.keys():
            return None
        out = array("f", bytes(4 * count * (len(names) + (last is not None))))
        for k, name in enumerate(names):
            out[k::len(names) + (last is not None)] = array("f", columns[name])
        if last is not None:
            out[len(names)::len(names) + 1] = array("f", [last]) * count
        return out
    part = Part(p, i, lanes("nx", "ny", "nz"))
    if part.n is not None and not all(map(isfinite, part.n)):
        part.n = None
    for u, w in (("s", "t"), ("u", "v"), ("texture_u", "texture_v"), ("texture_s", "texture_t")):
        if part.uv is None and {u, w} <= columns.keys():
            part.uv = lanes(u, w)
            part.uv[1::2] = array("f", [1 - v for v in part.uv[1::2]])
    if part.uv is None and faces and coordinates and all(len(t) == 2 * len(f) for t, f in zip(coordinates, faces)):
        # MeshLab writes a pair for every corner of a face.
        made, order_, uv, i2 = {}, [], array("f"), array("I")
        for ring, t in zip(faces, coordinates):
            own = []
            for k, v in enumerate(ring):
                key = int(v), t[2 * k], t[2 * k + 1]
                if key not in made:
                    made[key] = len(order_)
                    order_.append(int(v))
                    uv.extend((key[1], 1 - key[2]))
                own.append(made[key])
            i2.extend(own[k] for three in triangles(p, [int(v) for v in ring]) for k in three)
        part = Part(array("f", [x for v in order_ for x in p[v * 3:v * 3 + 3]]), i2, None if part.n is None else array("f", [x for v in order_ for x in part.n[v * 3:v * 3 + 3]]), uv)
        columns = {k: [columns[k][v] for v in order_] for k in ("red", "green", "blue") if k in columns}
        count = len(order_)
    if {"red", "green", "blue"} <= columns.keys():
        top = {"f": 1.0, "d": 1.0, "H": 65535.0}.get(forms.get("red"), 255.0)
        table = {}
        part.c = array("f", [x for rgb in zip(columns["red"], columns["green"], columns["blue"])
                             for x in (table.get(rgb) or table.setdefault(rgb, (*tones([v / top for v in rgb]), 1.0)))])
    turned(part.p, up)
    if part.n is not None:
        turned(part.n, up)
    if pictures_named and part.uv is not None:
        own = Material("Picture")
        own.asked = {"base": pictures_named[0]}
        found.materials.append(own)
        part.material = 0
    found.things.append(Thing(parts=[part]))
    if up == "z":
        found.notes.append("PLY names no direction. It was read with Z up. Give up=y if it lies on its side.")
    return found
