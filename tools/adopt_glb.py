"""Bring a GLB from Blender, Tripo or another program into the form both players read.

Usage from the Parallax directory:
    python3 tools/adopt_glb.py MODEL.glb OUT.glb
    python3 tools/adopt_glb.py MODEL.fbx OUT.glb   # or any other file that tools/intake.py opens. Also keeps OUT.glb.source.zip
    python3 tools/adopt_glb.py MOVES.glb OUT.glb --onto CHARACTER.glb

--onto adds the movements of the first file to a character with the same
skeleton. Studio uses --slot, which does so only for a file without a model.

Prints one JSON object with what changed. The source is only read. A model that
needs nothing comes back byte for byte. Numbers, bones and clips are rewritten
in place, never baked again. Imports use this by themselves.
"""
from array import array
import io
import json
import math
from math import cos, isfinite, sin
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

if __package__:
    from . import meshopt, gltf_source
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import meshopt, gltf_source

LIMIT = 128 << 20   # of a file, before and after
WIDEST = 16384      # pixels on one side of a picture that can be read
ROOM = 4096         # and of one that a browser takes
WEBP = "EXT_texture_webp"
PACKED = ("EXT_meshopt_compression", "KHR_meshopt_compression")
DRACO = "KHR_draco_mesh_compression"
MOVED = "KHR_texture_transform"
KINDS = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
LANES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
MOST = 4 << 20      # elements of one accessor


def check(ok, message):
    if not ok:
        raise ValueError(message)


class Glb:
    """The JSON of a GLB and its buffer views, which can be replaced one by one."""

    def __init__(self, raw):
        check(28 <= len(raw) <= LIMIT, "Expected a GLB file of at most 128 MiB.")
        magic, version, total, size, tag = struct.unpack_from("<4sIII4s", raw)
        check(magic != b"glTF" or total <= len(raw), f"This file is cut off: {len(raw):,} of its {total:,} bytes are there. Download or export it again.")
        check((magic, version, tag) == (b"glTF", 2, b"JSON") and total == len(raw) and size % 4 == 0 and size <= total - 28,
              "Expected a GLB 2.0 file with a JSON chunk.")
        self.doc = json.loads(raw[20:20 + size].decode("utf-8"))
        check(isinstance(self.doc, dict), "Expected a JSON object in the GLB file.")
        length, tag = struct.unpack_from("<I4s", raw, 20 + size)
        check(tag == b"BIN\0" and length + size + 28 == total, "Expected exactly one binary chunk.")
        self.bin = memoryview(raw)[28 + size:]
        self.new = {}

    def list(self, name):
        rows = self.doc.get(name, [])
        check(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), f"The list {name} is damaged.")
        return rows

    def view(self, at):
        """The bytes of a buffer view, as they are now."""
        views = self.list("bufferViews")
        check(type(at) is int and 0 <= at < len(views), "The model refers to a missing buffer view.")
        if at in self.new:
            return self.new[at]
        start, size = views[at].get("byteOffset", 0), views[at].get("byteLength")
        check(views[at].get("buffer") == 0, "The model keeps data in another file. Export it as one GLB.")
        return self.cut(start, size)

    def cut(self, start, size):
        check(type(start) is int and type(size) is int and start >= 0 and size > 0 and start + size <= len(self.bin),
              "A buffer view is outside the file.")
        return self.bin[start:start + size]

    def add_view(self, data):
        views = self.doc.setdefault("bufferViews", [])
        views.append({"buffer": 0, "byteLength": len(data)})
        self.new[len(views) - 1] = data
        return len(views) - 1

    def add_accessor(self, values, shape):
        rows = self.doc.setdefault("accessors", [])
        rows.append({"componentType": next(k for k, v in KINDS.items() if v == values.typecode), "type": shape})
        self.fill(len(rows) - 1, values)
        return len(rows) - 1

    def fill(self, at, values):
        """Give an accessor new numbers of its own, without gaps."""
        row = self.list("accessors")[at]
        lanes = LANES[row["type"]]
        for key in ("byteOffset", "normalized", "sparse", "min", "max"):
            row.pop(key, None)
        row.update(componentType=next(k for k, v in KINDS.items() if v == values.typecode), count=len(values) // lanes,
                   bufferView=self.add_view(meshopt.as_bytes(array(values.typecode, values))))
        if row["type"] == "VEC3" and values.typecode == "f":   # Positions must name their box.
            row["min"], row["max"] = ([edge(values[k::3]) for k in range(3)] for edge in (min, max))

    def values(self, at):
        """All numbers of an accessor in one row, and how many belong to one element."""
        rows = self.list("accessors")
        check(type(at) is int and 0 <= at < len(rows), "The model refers to a missing accessor.")
        row = rows[at]
        kind, lanes, count, start = KINDS.get(row.get("componentType")), LANES.get(row.get("type")), row.get("count"), row.get("byteOffset", 0)
        check(kind and lanes and type(count) is int and 0 < count <= MOST and type(start) is int and start >= 0,
              "An accessor of the model is damaged.")
        if "sparse" in row or "bufferView" not in row:
            return self.sparse(at, row, kind, lanes, count), lanes
        size, data = array(kind).itemsize * lanes, self.view(row["bufferView"])
        step = self.list("bufferViews")[row["bufferView"]].get("byteStride", size)
        check(type(step) is int and size <= step <= 252 and start + (count - 1) * step + size <= len(data),
              "An accessor reads outside its buffer view.")
        if step == size:
            data = bytes(data[start:start + count * size])
        else:
            data = b"".join([data[i:i + size] for i in range(start, start + count * step, step)])
        return meshopt.numbers(kind, data), lanes

    def forget(self, extension):
        for key in ("extensionsUsed", "extensionsRequired"):
            left = [name for name in self.doc.get(key, []) if name != extension]
            if left:
                self.doc[key] = left
            else:
                self.doc.pop(key, None)

    def sparse(self, at, row, kind, lanes, count):
        """Numbers of which only some differ from another row, or from zero."""
        rest, own = {k: v for k, v in row.items() if k != "sparse"}, row.get("sparse", {"count": 0})
        out = self.other(rest) if "bufferView" in row else array(kind, bytes(array(kind).itemsize * lanes * count))
        few = own["count"]
        check(type(few) is int and 0 <= few <= count, "An accessor of the model is damaged.")
        if few:
            where = self.other({**own["indices"], "count": few, "type": "SCALAR"})
            values = self.other({**own["values"], "componentType": row["componentType"], "count": few, "type": row["type"]})
            check(max(where) < count, "An accessor of the model is damaged.")
            for i, spot in enumerate(where):
                out[spot * lanes:spot * lanes + lanes] = values[i * lanes:i * lanes + lanes]
        return out

    def other(self, row):
        """The numbers that a row describes which is not in the list."""
        rows = self.doc["accessors"]
        rows.append(row)
        try:
            return self.values(len(rows) - 1)[0]
        finally:
            rows.pop()

    def drop_unused_accessors(self):
        rows, slots = self.list("accessors"), []
        for part in primitives(self):
            slots += [(part["attributes"], name) for name in part["attributes"]] + ([(part, "indices")] if "indices" in part else [])
            slots += [(target, name) for target in part.get("targets", []) for name in target]
        for clip in self.list("animations"):
            samplers = sorted({c["sampler"] for c in clip["channels"]})
            for c in clip["channels"]:
                c["sampler"] = samplers.index(c["sampler"])
            clip["samplers"] = [dict(clip["samplers"][i]) for i in samplers]
            slots += [(s, key) for s in clip["samplers"] for key in ("input", "output")]
        slots += [(skin, "inverseBindMatrices") for skin in self.list("skins") if "inverseBindMatrices" in skin]
        left = sorted({holder[key] for holder, key in slots})
        check(all(type(i) is int and 0 <= i < len(rows) for i in left), "The model refers to a missing accessor.")
        place = {old: new for new, old in enumerate(left)}
        self.doc["accessors"] = [rows[i] for i in left]
        for holder, key in slots:
            holder[key] = place[holder[key]]

    def drop_unused_views(self):
        used, holders = set(), []

        def walk(v):
            if isinstance(v, dict):
                if type(v.get("bufferView")) is int:
                    used.add(v["bufferView"])
                    holders.append(v)
                for key, inner in v.items():
                    if key != "extras":
                        walk(inner)
            elif isinstance(v, list):
                for inner in v:
                    walk(inner)
        walk(self.doc)
        views = self.list("bufferViews")
        check(all(0 <= i < len(views) for i in used), "The model refers to a missing buffer view.")
        left = sorted(used)
        data, place = [self.view(i) for i in left], {old: new for new, old in enumerate(left)}
        self.doc["bufferViews"] = [dict(views[i]) for i in left]
        self.new = dict(enumerate(data))
        for v in holders:
            v["bufferView"] = place[v["bufferView"]]

    def pack(self):
        self.drop_unused_accessors()
        self.drop_unused_views()
        views, parts, at = self.list("bufferViews"), [], 0
        # Views may overlap in the source, but not here. So add up first.
        data = [self.view(i) for i in range(len(views))]
        check(sum(len(d) + 3 for d in data) <= LIMIT, "The model would be larger than 128 MiB.")
        for view, part in zip(views, data):
            view["byteOffset"], view["byteLength"] = at, len(part)
            pad = -len(part) % 4
            parts += [part, b"\0" * pad]
            at += len(part) + pad
        self.doc["buffers"] = [{"byteLength": at}]
        head = json.dumps(self.doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        head += b" " * (-len(head) % 4)
        out = b"".join([struct.pack("<4sIII4s", b"glTF", 2, 28 + len(head) + at, len(head), b"JSON"), head,
                        struct.pack("<I4s", at, b"BIN\0"), *parts])
        check(len(out) <= LIMIT, "The model would be larger than 128 MiB.")
        return out


# ---- Pictures --------------------------------------------------------------

def webp_facts(data):
    """Width, height and whether a PNG is needed: for transparency, or because nothing was lost so far."""
    kind = bytes(data[12:16])
    if kind == b"VP8X":
        wide, high = 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        check(not data[20] & 2, "A picture of the model is a WebP animation.")
        return wide, high, bool(data[20] & 16) or b"VP8L" in bytes(data[30:4096])
    if kind == b"VP8L" and data[20] == 0x2f:
        bits = int.from_bytes(data[21:25], "little")
        return 1 + (bits & 16383), 1 + (bits >> 14 & 16383), True
    if kind == b"VP8 " and bytes(data[23:26]) == b"\x9d\x01\x2a":
        wide, high = struct.unpack_from("<HH", data, 26)
        return wide & 16383, high & 16383, False
    raise ValueError("A WebP picture of the model is damaged.")


def with_pillow(jobs):
    from PIL import Image, features
    if not features.check("webp"):
        raise ImportError("Pillow without WebP")
    out = []
    for data, exact in jobs:
        with Image.open(io.BytesIO(data), formats=["WEBP", "PNG", "JPEG"]) as picture:
            to = io.BytesIO()
            if max(picture.size) > ROOM:
                picture = picture.convert("RGBA" if exact else "RGB")
                picture.thumbnail((ROOM, ROOM))
            if exact:
                picture.save(to, "PNG")
            else:
                # Full colour resolution: roughness, metal and normals live in single channels.
                picture.convert("RGB").save(to, "JPEG", quality=95, subsampling=0)
            out.append(to.getvalue())
    return out


BLENDER = """
import bpy, sys
for row in sys.argv[sys.argv.index("--") + 1:]:
    source, kind = row.rsplit(":", 1)
    picture = bpy.data.images.load(source)
    len(picture.pixels)  # Blender reads the file only now.
    wide, high = picture.size
    if max(wide, high) > 4096:
        picture.scale(max(wide * 4096 // max(wide, high), 1), max(high * 4096 // max(wide, high), 1))
    picture.file_format = kind
    picture.filepath_raw = source + ".out"
    picture.save(quality=95) if kind == "JPEG" else picture.save()
"""


def with_blender(jobs):
    with tempfile.TemporaryDirectory() as scratch:
        rows = []
        for i, (data, exact) in enumerate(jobs):
            path = Path(scratch) / f"{i}.webp"
            path.write_bytes(data)
            rows.append(f"{path}:{'PNG' if exact else 'JPEG'}")
        blender_script(BLENDER, scratch, *rows)
        return [Path(row.rsplit(":", 1)[0] + ".out").read_bytes() for row in rows]


def with_own_reader(jobs):
    """bin/picture needs no other program. It takes up to 8192 x 8192 and writes at most 4096."""
    if __package__:
        from . import pictures
    else:
        import pictures
    tool = Path(__file__).resolve().parents[1] / "bin" / ("picture.exe" if os.name == "nt" else "picture")
    if not tool.is_file():
        raise ImportError("no bin/picture")
    with tempfile.TemporaryDirectory(prefix="px-pictures-") as folder:
        shop = pictures.Shop(folder, tool)
        try:
            return [shop.ready(data)[0] for data, _ in jobs]
        except ValueError as error:
            raise OSError(str(error)) from None


def decode(jobs):
    for tool in (with_pillow, with_own_reader, with_blender):
        try:
            return tool(jobs)
        except (ImportError, OSError, subprocess.SubprocessError, SyntaxError):
            continue
    raise ValueError("The pictures of this model are WebP or wider than 4096 pixels and could not be converted. Install Blender or "
                     "the Python package Pillow, or export the model with smaller PNG or JPEG pictures.")


def plain_facts(data):
    """Width, height and whether it is a PNG, for the two kinds that both players read. Nothing for the rest."""
    if bytes(data[:8]) == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        return *struct.unpack_from(">II", data, 16), True
    at = 2
    while bytes(data[:2]) == b"\xff\xd8" and at + 9 < len(data) and data[at] == 255:
        if data[at + 1] in (0xc0, 0xc1, 0xc2):
            high, wide = struct.unpack_from(">HH", data, at + 5)
            return wide, high, False
        at += 2 + int.from_bytes(data[at + 2:at + 4], "big") if data[at + 1] != 255 else 1
    return 0, 0, False


def adopt_pictures(glb):
    images, todo, wide_ones = glb.list("images"), {}, 0
    for image in images:
        if "bufferView" not in image:
            continue
        data = glb.view(image["bufferView"])
        if bytes(data[:4]) == b"RIFF" and bytes(data[8:12]) == b"WEBP" and len(data) > 30:
            wide, high, exact = webp_facts(data)
            check(0 < wide <= WIDEST and 0 < high <= WIDEST, f"A picture of the model is larger than {WIDEST} pixels.")
            todo[image["bufferView"]] = (bytes(data), exact)
        else:
            wide, high, exact = plain_facts(data)
            check(wide <= WIDEST and high <= WIDEST, f"A picture of the model is larger than {WIDEST} pixels.")
            if max(wide, high) <= ROOM:
                continue
            todo[image["bufferView"]] = (bytes(data), exact)
        wide_ones += max(wide, high) > ROOM
    for texture in glb.list("textures"):
        own = texture.get("extensions", {}).pop(WEBP, None)
        if own is not None and "source" not in texture:
            check(isinstance(own, dict) and type(own.get("source")) is int and 0 <= own["source"] < len(images),
                  "A texture refers to a missing picture.")
            texture["source"] = own["source"]
        if texture.get("extensions") == {}:
            del texture["extensions"]
    glb.forget(WEBP)
    if not todo:
        return []
    made = dict(zip(todo, decode(list(todo.values()))))
    glb.new.update(made)
    for image in images:
        if image.get("bufferView") in made:
            image["mimeType"] = "image/png" if made[image["bufferView"]][:4] == b"\x89PNG" else "image/jpeg"
    webp = sum(data[:4] == b"RIFF" for data, _ in todo.values())
    return ([f"{webp} WebP picture{'s are' if webp > 1 else ' is'} now PNG or JPEG."] if webp else []) + (
        [f"{wide_ones} picture{'s' if wide_ones > 1 else ''} shrunk to {ROOM} pixels."] if wide_ones else [])


# ---- Compressed data -------------------------------------------------------

def adopt_compressed(glb):
    found = total = 0
    for i, view in enumerate(glb.list("bufferViews")):
        name = next((n for n in PACKED if n in view.get("extensions", {})), None)
        if not name:
            continue
        how = view["extensions"].pop(name)
        if not view["extensions"]:
            del view["extensions"]
        count, stride = how.get("count"), how.get("byteStride")
        check(how.get("buffer") == 0 and type(count) is int and type(stride) is int and 0 < count <= MOST and 0 < stride <= 256,
              "The compressed data of the model is damaged.")
        total += count * stride
        check(total <= LIMIT, "The model would be larger than 128 MiB.")
        glb.new[i] = meshopt.decode(glb.cut(how.get("byteOffset", 0), how.get("byteLength")), count, stride,
                                    how.get("mode"), how.get("filter", "NONE"))
        view["buffer"] = 0
        found += 1
    for name in PACKED:
        glb.forget(name)
    return ["The compressed model data is now plain."] if found else []


# Blender brings the Draco library. It only unpacks here: nothing is imported.
UNDRACO = """
import json, sys
from ctypes import c_bool, c_char_p, c_size_t, c_uint32, c_void_p, cdll, create_string_buffer
from pathlib import Path
from io_scene_gltf2.io.com.library import dll_path
lib = cdll.LoadLibrary(str(dll_path("bf_intern_draco_bridge", "Draco").resolve()))
for name, result, takes in (
        ("Create", c_void_p, []), ("Release", None, [c_void_p]), ("Decode", c_bool, [c_void_p, c_void_p, c_size_t]),
        ("ReadAttribute", c_bool, [c_void_p, c_uint32, c_size_t, c_char_p]), ("GetVertexCount", c_uint32, [c_void_p]),
        ("GetIndexCount", c_uint32, [c_void_p]), ("GetAttributeByteLength", c_size_t, [c_void_p, c_uint32]),
        ("CopyAttribute", None, [c_void_p, c_uint32, c_void_p]), ("ReadIndices", c_bool, [c_void_p, c_size_t]),
        ("GetIndicesByteLength", c_size_t, [c_void_p]), ("CopyIndices", None, [c_void_p, c_void_p])):
    f = getattr(lib, "decoder" + name)
    f.restype, f.argtypes = result, takes
folder = Path(sys.argv[-1])
total = 0
for i, job in enumerate(json.loads((folder / "jobs.json").read_text())):
    data, decoder = (folder / f"{i}.drc").read_bytes(), lib.decoderCreate()
    assert lib.decoderDecode(decoder, data, len(data)), "damaged"
    assert lib.decoderGetVertexCount(decoder) <= job["most"] and lib.decoderGetIndexCount(decoder) <= job["most"], "too large"
    assert lib.decoderReadIndices(decoder, job["indices"]), "no triangles"
    size = lib.decoderGetIndicesByteLength(decoder)
    out = create_string_buffer(size)
    lib.decoderCopyIndices(decoder, out)
    (folder / f"{i}.indices").write_bytes(out.raw)
    for k, (own, kind, shape) in enumerate(job["attributes"]):
        assert lib.decoderReadAttribute(decoder, own, kind, shape.encode()), "missing attribute"
        size = lib.decoderGetAttributeByteLength(decoder, own)
        total += size
        assert total <= job["limit"], "too large"
        out = create_string_buffer(size)
        lib.decoderCopyAttribute(decoder, own, out)
        (folder / f"{i}.{k}").write_bytes(out.raw)
    lib.decoderRelease(decoder)
"""


def blender_script(text, folder, *more):
    """Run a script in Blender without a window, the settings of the user or the network."""
    blender = shutil.which("blender")
    if not blender:
        raise ImportError("no Blender")
    script = Path(folder) / "script.py"
    script.write_text(text)
    env = dict(os.environ, TMPDIR=str(folder), XDG_CACHE_HOME=str(folder), XDG_CONFIG_HOME=str(folder),
               BLENDER_USER_RESOURCES=str(folder), PYTHONDONTWRITEBYTECODE="1")
    subprocess.run([blender, "--background", "--factory-startup", "--disable-autoexec", "--offline-mode", "-t", "4",
                    "--python-exit-code", "1", "--python", script, "--", *map(str, more)],
                   check=True, env=env, timeout=120, stdin=subprocess.DEVNULL, capture_output=True)


def primitives(glb):
    for mesh in glb.list("meshes"):
        for part in mesh["primitives"]:
            check(isinstance(part, dict) and isinstance(part.get("attributes"), dict), "A mesh of the model is damaged.")
            yield part


def adopt_draco(glb):
    jobs, parts, rows = [], [], glb.list("accessors")

    def shape(at):
        check(type(at) is int and 0 <= at < len(rows) and rows[at].get("componentType") in KINDS and rows[at].get("type") in LANES,
              "The model refers to a missing accessor.")
        return rows[at]["componentType"], rows[at]["type"]
    for part in primitives(glb):
        how = part.get("extensions", {}).pop(DRACO, None)
        if part.get("extensions") == {}:
            del part["extensions"]
        # A file may hold the plain data as well.
        if how is None or "bufferView" in rows[part["attributes"]["POSITION"]]:
            continue
        names = [name for name in part["attributes"] if name in how["attributes"]]
        jobs.append({"indices": shape(part["indices"])[0], "most": MOST, "limit": LIMIT,
                     "attributes": [(how["attributes"][name], *shape(part["attributes"][name])) for name in names]})
        parts.append((part, names, bytes(glb.view(how["bufferView"]))))
    glb.forget(DRACO)
    if not jobs:
        return []
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        for i, (_, _, data) in enumerate(parts):
            (folder / f"{i}.drc").write_bytes(data)
        (folder / "jobs.json").write_text(json.dumps(jobs))
        try:
            blender_script(UNDRACO, folder, folder)
        except (ImportError, OSError):
            raise ValueError("This model is packed with Draco compression, and only Blender can unpack it here. Install Blender, "
                             "or export the model without compression.") from None
        except subprocess.SubprocessError:
            raise ValueError("The Draco data of this model could not be unpacked. Export it without compression.") from None
        for i, (part, names, _) in enumerate(parts):
            for at, file in [(part["indices"], f"{i}.indices"), *((part["attributes"][n], f"{i}.{k}") for k, n in enumerate(names))]:
                kind, _ = shape(at)
                normalized = rows[at].get("normalized")
                glb.fill(at, meshopt.numbers(KINDS[kind], (folder / file).read_bytes()))
                if normalized:
                    rows[at]["normalized"] = True
    return ["The model was packed with Draco and is now plain."]


# ---- Numbers ---------------------------------------------------------------

def as_floats(values, normalized):
    if values.typecode == "f":
        return values
    full = {"b": 127, "B": 255, "h": 32767, "H": 65535}.get(values.typecode) if normalized else 1
    check(full, "An accessor of the model is damaged.")
    if full == 1:
        return array("f", values)
    # The lowest value of a signed type stands for -1 as well.
    return array("f", [v / full if v > -full else -1.0 for v in values])


def adopt_numbers(glb):
    rows, small, bare, lost = glb.list("accessors"), set(), 0, 0
    # Neither player reads rows that name only their differences.
    for at, row in enumerate(rows):
        if "sparse" in row:
            normalized = row.get("normalized")
            glb.fill(at, glb.values(at)[0])
            if normalized:
                row["normalized"] = True
    skinned = bool(glb.list("skins") or glb.list("animations"))
    for part in primitives(glb):
        for name, at in part["attributes"].items():
            check(type(at) is int and 0 <= at < len(rows), "The model refers to a missing accessor.")
            if rows[at].get("componentType") != 5126 and name.split("_")[0] in ("POSITION", "NORMAL", "TANGENT", "TEXCOORD"):
                small.add(at)
    for at in sorted(small):
        normalized = rows[at].get("normalized", False)
        glb.fill(at, as_floats(glb.values(at)[0], normalized))
    glb.forget("KHR_mesh_quantization")
    # The reader for props asks for indices and normals. Characters may lack them.
    for part in () if skinned else primitives(glb):
        if part.get("mode", 4) != 4 or "POSITION" not in part["attributes"]:
            continue
        if "indices" not in part:
            count = len(glb.values(part["attributes"]["POSITION"])[0]) // 3
            part["indices"] = glb.add_accessor(array("I", range(count)), "SCALAR")
            bare += 1
        if "NORMAL" not in part["attributes"]:
            flat_normals(glb, part)
            bare += 1
        lost += mend_normals(glb, part)
    return (["Small whole numbers are now full numbers."] if small else []) + (
        ["Parts without normals or indices got them. Without normals every face is flat."] if bare else []) + (
        [f"{lost} normals pointed nowhere and now follow their faces."] if lost else [])


def mend_normals(glb, part):
    """A few faces without area leave normals of length zero. The reader for props refuses those."""
    normals = glb.values(part["attributes"]["NORMAL"])[0]
    if normals.typecode != "f":
        return 0
    bad = {i // 3 for i in range(0, len(normals) - 2, 3) if not 0 < normals[i] ** 2 + normals[i + 1] ** 2 + normals[i + 2] ** 2 < 1e24}
    if not bad:
        return 0
    corners, p, sums = glb.values(part["indices"])[0], glb.values(part["attributes"]["POSITION"])[0], {i: (0, 0, 0) for i in bad}
    for i in range(0, len(corners) - 2, 3):
        three = corners[i:i + 3]
        if bad.isdisjoint(three):
            continue
        a, b, c = (p[v * 3:v * 3 + 3] for v in three)
        face = cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)])
        for v in bad.intersection(three):
            sums[v] = tuple(x + y for x, y in zip(sums[v], face))
    for v, face in sums.items():
        normals[v * 3:v * 3 + 3] = array("f", unit(face))
    glb.fill(part["attributes"]["NORMAL"], normals)
    return len(bad)


def cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def unit(v):
    """The direction, or up where there is none."""
    size = sum(x * x for x in v) ** .5
    return tuple(x / size for x in v) if 1e-30 < size < 1e30 else (0, 1, 0)


def adopt_shapes(glb):
    """Put the resting mix of the shape keys into the mesh. The players cannot move them."""
    rows, names, count, moving = glb.list("accessors"), [], 0, 0
    for mesh in glb.list("meshes"):
        mix = mesh.pop("weights", [])
        told = mesh.get("extras").get("targetNames", []) if isinstance(mesh.get("extras"), dict) else []
        shaped = 0
        for part in mesh["primitives"]:
            targets = part.pop("targets", [])
            shaped = max(shaped, len(targets))
            for name in ("POSITION", "NORMAL"):
                used = [(w, t[name]) for w, t in zip(mix, targets) if w and name in t]
                check(all(isfinite(w) and abs(w) < 1000 for w, _ in used), "A shape key of the model is damaged.")
                if not used or name not in part["attributes"]:
                    continue
                at = part["attributes"][name]
                out = as_floats(glb.values(at)[0], rows[at].get("normalized"))
                for w, other in used:
                    add = as_floats(glb.values(other)[0], rows[other].get("normalized"))
                    check(len(add) == len(out), "A shape key of the model is damaged.")
                    out = array("f", [a + w * b for a, b in zip(out, add)])
                part["attributes"][name] = glb.add_accessor(out, "VEC3")
        count += shaped
        names += [n for n in told[:shaped] if isinstance(n, str)]
    for clip in glb.list("animations"):
        left = [c for c in clip["channels"] if c["target"].get("path") != "weights" and "node" in c["target"]]
        if len(left) < len(clip["channels"]):
            moving += 1
            clip["channels"] = left
    if moving:
        glb.doc["animations"] = [clip for clip in glb.doc["animations"] if clip["channels"]]
        if not glb.doc["animations"]:
            del glb.doc["animations"]
    if not count:
        return []
    glb.drop_unused_accessors()
    # A handful of names is enough to know what they were for.
    few = ", ".join(n[:24] for n in list(dict.fromkeys(names))[:5])
    more = " and more" if len(set(names)) > 5 else ""
    return [f"Left out: {count} shape key{'s' if count > 1 else ''}{f' ({few}{more})' if few else ''}. The model keeps its resting shape."]


def split_corners(glb, part):
    """Give every triangle three vertices of its own."""
    corners = glb.values(part["indices"])[0]
    for name, at in part["attributes"].items():
        values, lanes = glb.values(at)
        check(len(values) // lanes > max(corners), "A triangle uses a missing vertex.")
        spread = array(values.typecode)
        for i in corners:
            spread.extend(values[i * lanes:i * lanes + lanes])
        normalized = glb.list("accessors")[at].get("normalized")
        part["attributes"][name] = glb.add_accessor(spread, glb.list("accessors")[at]["type"])
        if normalized:
            glb.list("accessors")[-1]["normalized"] = True
    part["indices"] = glb.add_accessor(array("I", range(len(corners))), "SCALAR")


def flat_normals(glb, part):
    split_corners(glb, part)
    p, normals = glb.values(part["attributes"]["POSITION"])[0], array("f")
    for i in range(0, len(p) - 8, 9):
        normals.extend(unit(cross([p[i + 3 + k] - p[i + k] for k in range(3)], [p[i + 6 + k] - p[i + k] for k in range(3)])) * 3)
    part["attributes"]["NORMAL"] = glb.add_accessor(normals, "VEC3")


# ---- Materials -------------------------------------------------------------

def pictures_in(material):
    surface = material.get("pbrMetallicRoughness", {})
    for holder, key in ((surface, "baseColorTexture"), (surface, "metallicRoughnessTexture"), (material, "normalTexture"),
                        (material, "occlusionTexture"), (material, "emissiveTexture")):
        if key in holder:
            check(isinstance(holder[key], dict), "A material of the model is damaged.")
            yield holder[key]


def placement(info):
    move = info.get("extensions", {}).get(MOVED, {})
    out = (move.get("texCoord", info.get("texCoord", 0)), *move.get("offset", (0, 0)), move.get("rotation", 0), *move.get("scale", (1, 1)))
    check(len(out) == 6 and type(out[0]) is int and 0 <= out[0] < 8 and all(isfinite(v) and abs(v) < 1e6 for v in out[1:]),
          "A material of the model is damaged.")
    return out


def adopt_coordinates(glb):
    """Both players read one set of texture coordinates and do not move it."""
    materials, moves, done = glb.list("materials"), {}, {}
    for i, material in enumerate(materials):
        places = {placement(info) for info in pictures_in(material)}
        if places - {(0, 0, 0, 0, 1, 1)}:
            check(len(places) == 1, "A material places its pictures in different ways. Bake them to one set of texture coordinates.")
            moves[i] = places.pop()
    for part in primitives(glb):
        move = moves.get(part.get("material"))
        if not move:
            continue
        at = part["attributes"].get(f"TEXCOORD_{move[0]}")
        check(at is not None, "A material uses texture coordinates that its mesh does not have.")
        if (at, move) not in done:
            uv, (_, x, y, turn, wide, high) = glb.values(at)[0], move
            uv = as_floats(uv, glb.list("accessors")[at].get("normalized"))
            c, s = cos(turn), sin(turn)
            done[at, move] = glb.add_accessor(array("f", [v for i in range(0, len(uv) - 1, 2) for v in (
                c * wide * uv[i] + s * high * uv[i + 1] + x, c * high * uv[i + 1] - s * wide * uv[i] + y)]), "VEC2")
        part["attributes"]["TEXCOORD_0"] = done[at, move]
    for i in moves:
        for info in pictures_in(materials[i]):
            info.pop("texCoord", None)
            info.get("extensions", {}).pop(MOVED, None)
    glb.forget(MOVED)
    if not (glb.list("skins") or glb.list("animations")):
        for part in primitives(glb):
            for name in [n for n in part["attributes"] if n.startswith("TEXCOORD_") and n != "TEXCOORD_0"]:
                del part["attributes"][name]
    return ["Moved or second texture coordinates are now the only ones."] if done else []


def screen(v):
    """A colour value as a picture stores it."""
    v = min(max(v, 0.0), 1.0)
    return int((v * 12.92 if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055) * 255 + .5)


def png(wide, high, pixels):
    rows = b"".join([b"\0" + pixels[y * wide * 3:(y + 1) * wide * 3] for y in range(high)])

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def adopt_colours(glb):
    """Props have no colours in their vertices. A small picture shows the same.

    A triangle of one colour points at one pixel. One that blends gets two by two pixels of its own: between their centres
    a player blends the same way as between the corners."""
    if glb.list("skins") or glb.list("animations"):
        return []
    materials, painted, lost = glb.doc.setdefault("materials", []), [], 0
    for part in primitives(glb):
        at = part["attributes"].pop("COLOR_0", None)
        for name in [n for n in part["attributes"] if n not in ("POSITION", "NORMAL", "TANGENT", "TEXCOORD_0")]:
            if not name.startswith("TEXCOORD_"):   # A material may still ask for those.
                del part["attributes"][name]
        if at is None:
            continue
        colours, lanes = glb.values(at)
        colours = as_floats(colours, glb.list("accessors")[at].get("normalized"))
        check(lanes in (3, 4), "The vertex colours of the model are damaged.")
        inks = [tuple(map(screen, colours[i:i + 3])) for i in range(0, len(colours), lanes)]
        if all(min(ink) > 253 for ink in set(inks)):
            continue
        id = part.get("material")
        check(id is None or type(id) is int and 0 <= id < len(materials), "A part uses a missing material.")
        corners = glb.values(part["indices"])[0]
        if id is not None and any(True for _ in pictures_in(materials[id])) or len(corners) > 900000:
            lost += 1
            continue
        check(max(corners) < len(inks), "A triangle uses a missing vertex.")
        painted.append((part, corners, inks))
    if not materials:
        del glb.doc["materials"]
    if painted:
        flat, blends = {}, []
        for part, corners, inks in painted:
            for i in range(0, len(corners) - 2, 3):
                three = inks[corners[i]], inks[corners[i + 1]], inks[corners[i + 2]]
                if three[0] == three[1] == three[2]:
                    flat.setdefault(three[0], len(flat))
                else:
                    blends.append(three)
        wide = 4
        while wide * wide < len(blends) * 4 + len(flat) + 2 * wide:
            wide *= 2
        check(wide <= ROOM, "The model has too many blended vertex colours.")
        first = (len(blends) + wide // 2 - 1) // (wide // 2) * 2   # The row where the single colours start.
        high = first + (len(flat) + wide - 1) // wide
        pixels = bytearray(wide * high * 3)

        def put(x, y, ink):
            pixels[(y * wide + x) * 3:(y * wide + x) * 3 + 3] = bytes(ink)
        light = [v / 255 / 12.92 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4 for v in range(256)]
        turns = []
        for i, three in enumerate(blends):
            # The fourth pixel may need more or less light than there is. Start at the corner where that matters least.
            turn = min(range(3), key=lambda k: max(abs(v - .5) for v in (
                light[q] + light[r] - light[p] for p, q, r in zip(*three[k:], *three[:k]))))
            turns.append(turn)
            a, b, c = *three[turn:], *three[:turn]
            x, y = i % (wide // 2) * 2, i // (wide // 2) * 2
            for dx, dy, ink in ((0, 0, a), (1, 0, b), (0, 1, c),
                                (1, 1, [screen(light[q] + light[r] - light[p]) for p, q, r in zip(a, b, c)])):
                put(x + dx, y + dy, ink)
        for ink, i in flat.items():
            put(i % wide, first + i // wide, ink)
        glb.doc.setdefault("images", []).append({"mimeType": "image/png", "bufferView": glb.add_view(png(wide, high, pixels))})
        glb.doc.setdefault("samplers", []).append({"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071})
        glb.doc.setdefault("textures", []).append({"source": len(glb.doc["images"]) - 1, "sampler": len(glb.doc["samplers"]) - 1})
        copies, block = {}, 0
        for part, corners, inks in painted:
            place, blended = array("f"), False
            spots = {ink: ((i % wide + .5) / wide, (first + i // wide + .5) / high) for ink, i in flat.items()}
            for i in range(0, len(corners) - 2, 3):
                three = inks[corners[i]], inks[corners[i + 1]], inks[corners[i + 2]]
                if three[0] == three[1] == three[2]:
                    place.extend(spots[three[0]] * 3)
                    continue
                x, y, blended = block % (wide // 2) * 2 + .5, block // (wide // 2) * 2 + .5, True
                own = ((x / wide, y / high), ((x + 1) / wide, y / high), (x / wide, (y + 1) / high))
                place.extend(sum((own[(k - turns[block]) % 3] for k in range(3)), ()))
                block += 1
            part["attributes"].pop("TANGENT", None)
            for name in [n for n in part["attributes"] if n.startswith("TEXCOORD_")]:
                del part["attributes"][name]
            if blended:
                split_corners(glb, part)
            else:
                # Every corner of a vertex has its colour, so the vertices can stay shared.
                own = array("f", bytes(8 * len(inks)))
                for k, v in enumerate(corners):
                    own[v * 2:v * 2 + 2] = place[k * 2:k * 2 + 2]
                place = own
            part["attributes"]["TEXCOORD_0"] = glb.add_accessor(place, "VEC2")
            id = part.get("material")
            if id not in copies:
                copy = json.loads(json.dumps(glb.doc["materials"][id])) if id is not None else {}
                surface = copy.setdefault("pbrMetallicRoughness", {})
                surface["baseColorTexture"] = {"index": len(glb.doc["textures"]) - 1}
                glb.doc.setdefault("materials", []).append(copy)
                copies[id] = len(glb.doc["materials"]) - 1
            part["material"] = copies[id]
    return (["Vertex colours are now a small picture."] if painted else []) + (
        [f"Left out: vertex colours over a picture in {lost} part{'s' if lost > 1 else ''}."] if lost else [])


def adopt_pieces(glb):
    """The readers of the players take 64 nodes and 16 materials of a prop. Programs write thousands."""
    if __package__:
        from . import intake_mesh
    else:
        import intake_mesh
    return intake_mesh.join_pieces(glb)


def adopt_occlusion(glb):
    """The players read soft shadows only from the picture that also holds roughness and metal. tools/intake.py joins the two."""
    lost = 0
    for material in glb.list("materials"):
        own, other = material.get("occlusionTexture"), material.get("pbrMetallicRoughness", {}).get("metallicRoughnessTexture")
        if own is not None and (other is None or glb.list("textures")[own["index"]].get("source") != glb.list("textures")[other["index"]].get("source")):
            del material["occlusionTexture"]
            lost += 1
    return [f"Left out: the ambient occlusion of {lost} material{'s' if lost > 1 else ''}."] if lost else []


def adopt_edges(glb):
    """Both players draw solid surfaces only."""
    if glb.list("skins") or glb.list("animations"):
        return []
    clear = 0
    for material in glb.list("materials"):
        if material.get("alphaMode", "OPAQUE") != "OPAQUE":
            clear += 1
            material.pop("alphaMode")
            material.pop("alphaCutoff", None)
    return [f"Left out: {clear} material{'s are' if clear > 1 else ' is'} see-through and drawn solid here."] if clear else []


# What a look loses without its extension, in the words of the notes.
LOOKS = {"transmission": "see-through glass", "volume": "coloured glass", "clearcoat": "a clear coat", "sheen": "sheen", "ior": "",
         "iridescence": "iridescence", "anisotropy": "brushed metal", "specular": "tinted highlights", "unlit": "colours without light",
         "dispersion": "split light", "emissive_strength": "", "diffuse_transmission": "light through leaves"}


def standing(glb):
    """Node index to its matrix in the scene, column by column."""
    nodes, out = glb.list("nodes"), {}
    scenes = glb.list("scenes")
    todo = [(i, (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)) for i in (scenes[glb.doc.get("scene", 0)].get("nodes", []) if scenes else [])]
    while todo:
        i, above = todo.pop()
        check(type(i) is int and 0 <= i < len(nodes) and i not in out, "The model has a damaged node.")
        node = nodes[i]
        own = node.get("matrix")
        if own is None:
            (x, y, z, w), s = node.get("rotation", (0, 0, 0, 1)), node.get("scale", (1, 1, 1))
            own = [(1 - 2 * (y * y + z * z)) * s[0], 2 * (x * y + z * w) * s[0], 2 * (x * z - y * w) * s[0], 0,
                   2 * (x * y - z * w) * s[1], (1 - 2 * (x * x + z * z)) * s[1], 2 * (y * z + x * w) * s[1], 0,
                   2 * (x * z + y * w) * s[2], 2 * (y * z - x * w) * s[2], (1 - 2 * (x * x + y * y)) * s[2], 0,
                   *node.get("translation", (0, 0, 0)), 1]
        out[i] = tuple(sum(above[k * 4 + r] * own[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4))
        todo += [(child, out[i]) for child in node.get("children", [])]
    return out


def bounds(glb):
    """Lowest and highest corner of what anybody sees, as the file has it, and whether that is exact. Or None."""
    low, high, exact = [math.inf] * 3, [-math.inf] * 3, True
    nodes, place = glb.list("nodes"), standing(glb)
    solid = {i for i in place if str(nodes[i].get("name", "")).lower().startswith("collision")}
    todo = list(solid)
    while todo:
        kids = nodes[todo.pop()].get("children", [])
        solid.update(kids)
        todo += kids
    for i, m in place.items():
        if "mesh" not in nodes[i] or i in solid:
            continue
        skin = nodes[i].get("skin")
        if skin is not None:
            # In the pose at rest every bone moves the skin in the same way. Poses that differ from it make this "about".
            own, exact = glb.list("skins")[skin], False
            if "inverseBindMatrices" in own and own["joints"][0] in place:
                back, m = glb.values(own["inverseBindMatrices"])[0][:16], place[own["joints"][0]]
                m = tuple(sum(m[k * 4 + r] * back[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4))
        straight = all(sum(abs(m[c * 4 + r]) > 1e-6 * max(map(abs, m[:11])) for c in range(3)) <= 1 for r in range(3))
        for part in glb.list("meshes")[nodes[i]["mesh"]]["primitives"]:
            row = glb.list("accessors")[part["attributes"]["POSITION"]]
            if not straight and skin is None and row["count"] <= 200_000 or len(row.get("min", [])) != 3 or len(row.get("max", [])) != 3:
                p = glb.values(part["attributes"]["POSITION"])[0]
                axes = p[0::3], p[1::3], p[2::3]
                for a in range(3):
                    along = [m[a] * x + m[4 + a] * y + m[8 + a] * z for x, y, z in zip(*axes)]
                    low[a], high[a] = min(low[a], min(along) + m[12 + a]), max(high[a], max(along) + m[12 + a])
                continue
            exact = exact and straight
            for corner in range(8):
                v = [(row["max"] if corner >> k & 1 else row["min"])[k] for k in range(3)]
                for a in range(3):
                    at = m[a] * v[0] + m[4 + a] * v[1] + m[8 + a] * v[2] + m[12 + a]
                    low[a], high[a] = min(low[a], at), max(high[a], at)
    return (low, high, exact) if all(isfinite(v) for v in low + high) and high[1] > low[1] else None


def origin(raw, unit="m"):
    """The players put the middle of the foot of a model on its place. Where the file had it: (fields, sentence), or None where that is the same."""
    try:
        found = bounds(Glb(raw))
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, struct.error):
        return None
    if not found:
        return None
    low, high, exact = found
    x, y, z = (low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2
    if math.hypot(x, y, z) <= .05 * max(b - a for a, b in zip(low, high)):
        return None
    x, y, z, tall = (round(v, 3) + 0.0 for v in (x, y, z, high[1] - low[1]))
    return {"x": x, "y": y, "z": z, "height": tall}, (
        f"The model now stands on the middle of its foot. In the file that point is {'' if exact else 'about '}x {x:g}, y {y:g}, z {z:g} {unit} away from the origin. "
        f"At height {tall:g}, add {x:g} to x and {z:g} to z of a placement to have it where the file had it. Another height scales these numbers.")


def adopt_lamps(glb):
    """A prop brings the brightest of its lamps along. asset.extras.lamp has the fields of the operation `lamp`."""
    rows = glb.doc.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", [])
    if not rows or glb.list("skins") or glb.list("animations"):
        return []
    places, found, low, high = standing(glb), [], [float("inf")] * 3, [float("-inf")] * 3
    for i, m in places.items():
        node = glb.list("nodes")[i]
        at = node.get("extensions", {}).get("KHR_lights_punctual", {}).get("light")
        if at is not None and rows[at].get("type") in ("point", "spot"):
            found.append((float(rows[at].get("intensity", 1)), rows[at], m))
        if "mesh" in node:
            for part in glb.list("meshes")[node["mesh"]]["primitives"]:
                p, _ = glb.values(part["attributes"]["POSITION"])
                for a in range(3):
                    line = [m[a] * x + m[4 + a] * y + m[8 + a] * z + m[12 + a] for x, y, z in zip(p[::3], p[1::3], p[2::3])]
                    low[a], high[a] = min(low[a], *line), max(high[a], *line)
    tall = high[1] - low[1]
    if not found or not tall > 0:
        return []
    bright, light, m = max(found, key=lambda f: f[0])

    def whole(v, least, most):
        return min(max(round(v), least), most)
    # Candela, where Blender writes 54 for each watt. The light ends where a hundredth of a sunny day is left.
    reach = float(light.get("range", 0)) or max(bright, 0) ** .5 / 10.5
    lamp = {"colour": "#" + "".join(f"{screen(v):02x}" for v in light.get("color", (1, 1, 1))),
            "reach": whole(max(reach, .3 * tall) / tall * 100, 1, 100000), "strength": 70, "height": whole((m[13] - low[1]) / tall * 100, 0, 1000),
            "side": whole((m[12] - (low[0] + high[0]) / 2) / tall * 100, -1000, 1000),
            "front": whole((m[14] - (low[2] + high[2]) / 2) / tall * 100, -1000, 1000)}
    if light["type"] == "spot":
        x, y, z = (-m[8 + a] for a in range(3))
        size = math.sqrt(x * x + y * y + z * z) or 1
        lamp.update(cone=whole(math.degrees(2 * light.get("spot", {}).get("outerConeAngle", math.pi / 4)), 1, 170),
                    tilt=whole(math.degrees(math.asin(min(max(-y / size, -1), 1))), -90, 90), turn=round(math.degrees(math.atan2(x, z))) % 360)
    glb.doc["asset"].setdefault("extras", {})["lamp"] = lamp
    rows.remove(light)
    return ["Objects with this model shine: it brings a lamp."]


def lamp_of(raw):
    """The lamp that a model brings, or None. Its reach is in percent of the height of the model."""
    if b'"lamp"' not in raw[20:20 + int.from_bytes(raw[12:16], "little")]:
        return None
    extras = Glb(raw).doc["asset"].get("extras")
    lamp = extras.get("lamp") if isinstance(extras, dict) else None
    return lamp if isinstance(lamp, dict) else None


def adopt_extensions(glb):
    """Everything that is left is optional or cannot be read."""
    lost = []
    for material in glb.list("materials"):
        own = material.get("extensions", {})
        strength = own.get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1)
        if strength != 1 and "emissiveFactor" in material:
            material["emissiveFactor"] = [min(max(v * strength, 0), 1) for v in material["emissiveFactor"]]
        lost += [LOOKS[name[14:]] for name in own if name.startswith("KHR_materials_") and LOOKS.get(name[14:])]
    lamps = glb.doc.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", [])
    if lamps:
        lost.append(f"{len(lamps)} light{'s' if len(lamps) > 1 else ''}")
    for name in glb.doc.pop("extensionsRequired", []):
        check(isinstance(name, str) and (name.startswith("KHR_materials_") and name[14:] in LOOKS or name == "KHR_lights_punctual"),
              f"The model needs {str(name)[:60]}, which Parallax cannot read. Export it without that.")
    glb.doc.pop("extensionsUsed", None)

    def strip(v):
        if isinstance(v, dict):
            v.pop("extensions", None)
            for key, inner in v.items():
                if key != "extras":
                    strip(inner)
        elif isinstance(v, list):
            for inner in v:
                strip(inner)
    strip(glb.doc)
    return [f"Left out: {', '.join(dict.fromkeys(lost))}."] if lost else []


# ---- Clips -----------------------------------------------------------------

# Words that say nothing about a movement.
EMPTY = set("take clip anim animation animations action actions mixamo com unreal armature baselayer base layer scene default nla track "
            "nlatrack rig untitled".split())


def name_lone_clip(glb, name):
    """Many programs name an only clip "Take 001" and the file "Walking"."""
    clips = glb.list("animations")
    if len(clips) != 1 or not re.search("[A-Za-z]", name):
        return []
    words = re.findall("[A-Za-z][a-z]*", str(clips[0].get("name", "")))
    if any(word.lower() not in EMPTY for word in words):
        return []
    clips[0]["name"] = re.sub("[^ -~]", "", name)[:80]
    return [f"The only clip had no name of its own and is now called {clips[0]['name']}, like its file."]


def adopt_empty(glb):
    """Loose points and edges and parts without a triangle are not drawn."""
    rows, lost = glb.list("accessors"), 0
    for mesh in glb.list("meshes"):
        left = []
        for part in mesh["primitives"]:
            counts = [rows[part[key]].get("count") for key in ("indices",) if key in part] + [
                rows[at].get("count") for name, at in part["attributes"].items() if name == "POSITION"]
            if part.get("mode", 4) >= 4 and counts and min(counts) > 0:
                left.append(part)
        lost += len(mesh["primitives"]) - len(left)
        mesh["primitives"] = left
    if not lost:
        return []
    for node in glb.list("nodes"):
        if "mesh" in node and not glb.doc["meshes"][node["mesh"]]["primitives"]:
            node.pop("mesh")
            node.pop("skin", None)
    check(any("mesh" in node for node in glb.list("nodes")), "The model has no triangles.")
    return [f"Left out: {lost} part{'s' if lost > 1 else ''} without triangles."]


# ---- All of it -------------------------------------------------------------

def adopt(raw, name="", moves=False):
    """The model as both players read it, and one sentence for each thing that changed.

    `name` is that of the file. `moves` allows a file that holds only movements."""
    try:
        glb = Glb(raw)
        before = json.dumps(glb.doc)
        notes = name_lone_clip(glb, name)
        clips = [str(clip.get("name", "Clip")) for clip in glb.list("animations")]
        check(moves or glb.list("meshes") or not clips,
              f"This file holds only movements ({', '.join(clips[:4])}). Add them to a character with the same skeleton: "
              "project_animation takes this file, and in Studio choose Replace file under the character.")
        for step in (adopt_empty, adopt_compressed, adopt_draco, adopt_pictures, adopt_shapes, adopt_numbers, adopt_colours, adopt_occlusion, adopt_coordinates, adopt_pieces,
                     adopt_edges, adopt_lamps, adopt_extensions):
            notes += step(glb)
        return (glb.pack() if notes or json.dumps(glb.doc) != before else raw), notes
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, struct.error, UnicodeDecodeError, json.JSONDecodeError,
            RecursionError):
        raise ValueError("The GLB is missing a required field or has damaged JSON.") from None


def only_moves(raw):
    doc = Glb(raw).doc
    return bool(doc.get("animations")) and not doc.get("meshes")


def adopt_moves(raw, moves, name=""):
    """A character with the movements of another file."""
    if __package__:
        from . import join_moves
    else:
        import join_moves
    raw, notes = adopt(raw)
    out, more, _ = join_moves.join(raw, adopt(moves, name, moves=True)[0], name)
    return out, notes + more


def other_file(source, onto, join, how):
    """FBX, OBJ and all the others for Studio. Its answer has 4096 bytes."""
    if __package__:
        from . import intake
    else:
        import intake
    out, originals, report = intake.convert(source.absolute().parent.resolve(), source.name, onto, join, **how)
    notes, room = [], 2600
    packed = [f"Packed {report['opened']['format']} from {report['files']} local files."] if report["files"] > 1 else []
    for note in [*report["left_out"], *packed, *report["changed"]]:
        room -= len(json.dumps(note))
        if room < 0:
            notes.append("More is in the source archive.")
            break
        notes.append(note)
    return out, originals, {"ok": True, "archive": bool(originals), "joined": report["joined"], "changed": notes}


def records():
    if __package__:
        from . import origins
    else:
        import origins
    return origins


def remember(source, out, originals, before, how, same, report):
    """Studio keeps the same record of an import as the agent tools: rights, settings and cost. See origins.py."""
    origins = records()
    raw = None if originals else source.read_bytes()
    originals, _, told, unknown = origins.keep(originals or (None if raw == out else origins.pack(source.name, raw)), out, source.name, how, report,
                                               source.absolute().parent, before, report["joined"])
    room, notes = 3400, []
    for note in [*report["changed"], *same, *told, *unknown]:
        room -= len(json.dumps(note)) + 2
        if room < 0:
            break
        notes.append(note)
    report.update(archive=True, changed=notes)
    return originals


def person(source):
    """Whether a GLB is a VRM, whose joints and direction need the reader of tools/intake.py."""
    with source.open("rb") as f:
        head = f.read(20)
        return b'"VRM' in f.read(min(int.from_bytes(head[12:16], "little"), 64 << 20))


def main():
    if len(sys.argv) != 3 and not (len(sys.argv) == 5 and sys.argv[3] in ("--onto", "--slot")):
        sys.exit(__doc__.strip())
    source, target, *onto = (Path(arg) for i, arg in enumerate(sys.argv[1:]) if i != 2)
    try:
        for path in (source, *onto):
            check(path.is_file() and path.stat().st_size <= LIMIT, "Expected a file of at most 128 MiB.")
        with source.open("rb") as f:
            head = f.read(4096)
        plain = head[:4] == b"glTF" and not person(source)
        before = records().read(onto[0]) if onto else None
        how, same = {}, []
        if plain:
            raw = source.read_bytes()
            joined = bool(onto) and (sys.argv[3] == "--onto" or only_moves(raw))
            try:
                if joined:
                    out, notes = adopt_moves(onto[0].read_bytes(), raw, source.stem)
                else:
                    out, notes = adopt(raw, source.stem)
                plain = joined or not any(note.startswith("Left out") for note in notes)
            except ValueError:
                if joined or not (Path(__file__).resolve().parents[1] / "bin/picture").is_file():
                    raise
                plain = False
        if plain:
            place = None if joined else origin(out)
            originals, report = None, {"ok": True, "changed": notes + ([place[1]] if place else []), "joined": joined}
        else:
            # Everything else has a reader of its own, in a process of its own.
            how, same = records().again({}, before, source.name, head, source.stat().st_size)
            out, originals, report = other_file(source, onto[0] if onto else None, sys.argv[3] if onto else "", how)
        originals = remember(source, out, originals, before, how, same, report)
        with target.open("xb") as f:
            try:
                f.write(out)
                f.flush()
                if originals:
                    archive = Path(str(target) + ".source.zip")
                    with archive.open("xb") as a:
                        try:
                            a.write(originals)
                            a.flush()
                        except OSError:
                            archive.unlink()
                            raise
            except OSError:
                target.unlink()
                raise
    except (OSError, ValueError) as error:
        print(json.dumps({"ok": False, "reason": str(error)}))
        sys.exit(1)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
