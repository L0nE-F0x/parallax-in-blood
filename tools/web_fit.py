"""Make the models of a browser game small enough to travel. The project keeps its files.

Nearly all of a model is pictures. They are written again as JPEG by bin/picture, or as PNG with exact alpha where one
has holes. If that is not enough, the picture that is finest on its thing loses half its size first, then the next. Shapes stay
exact: only numbers that no reader uses are left out. The same project always gives the same files.
"""
import concurrent.futures
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile

if __package__:
    from . import pictures
else:
    import pictures

check = pictures.check
QUALITY = {"colour": "85h", "normal": "80", "map": "75"}   # Measured on scanned and generated models, see tools/test_web_fit.py.
SLACK = 2              # of 255, the most a colour beside a hole may be off
SMALL = 32 << 10       # A picture below this stays as it is. Palettes of flat colours are among them.
SIDE, FAR, LEAST = 4096, 2048, 64   # The page reads 4096 pixels, and the large world shows at most 2048.
# Pixels of one model, of a scene, and of a scene in a large world, which is not made for phones. tools/play_check.mjs checks them.
ONE, ALL, WIDE = 1 << 24, 1 << 25, 3 << 24
NEAR = 4               # The camera is about this much closer to the player than to other things.
WEIGHT = {"colour": 1, "normal": 1.4, "map": 2}
WIDTH = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
LANES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class Picture:
    """One picture of one model, at all sizes that it can have."""

    def __init__(self, raw, kind, most):
        self.raw, self.kind, self.most = raw, kind, most
        self.at, self.fine, self.steps = 0, 1.0, []

    def climb(self, tool, folder, number, quality=QUALITY):
        stem = folder / str(number)
        source = stem.with_suffix("." + (pictures.known(self.raw) or "png"))
        source.write_bytes(self.raw)
        run = subprocess.run([str(tool), "ladder", stem, self.kind, quality[self.kind], str(SLACK), str(self.most), str(LEAST), source],
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        try:
            said = json.loads(run.stdout)
        except ValueError:
            raise ValueError("A picture of a model needs more memory or time than there is.") from None
        check(said.pop("ok"), said.get("reason", "A picture of a model cannot be read."))
        width, height = pictures_size(self.raw)
        for n, (w, h, _) in enumerate(said["steps"]):
            part = stem.with_name(f"{stem.name}.{n}.{'rows' if said['holes'] else 'jpg'}")
            data = part.read_bytes()
            part.unlink()
            if said["holes"]:
                data = pictures.png(w, h, 4, data, 9)
            if (w, h) == (width, height) and (len(self.raw) <= SMALL or len(self.raw) <= len(data) * 1.2):
                data = self.raw
            self.steps.append((w, h, data))
        source.unlink()
        if not self.steps:
            self.steps.append((width, height, self.raw))

    @property
    def now(self):
        return self.steps[self.at]

    @property
    def pixels(self):
        return self.now[0] * self.now[1]

    @property
    def saving(self):
        """What the next half would save, or 0 for the last one."""
        return max(0, len(self.now[2]) - len(self.steps[self.at + 1][2])) if self.at + 1 < len(self.steps) else 0


def pictures_size(data):
    if data[:4] == b"\x89PNG":
        return struct.unpack_from(">II", data, 16)
    if __package__:
        from . import regions
    else:
        import regions
    return regions.dimensions(data)


def references(material):
    """(place of the texture index, what the picture is for) of a material."""
    surface = material.get("pbrMetallicRoughness", {})
    for holder, key, kind in ((surface, "baseColorTexture", "colour"), (surface, "metallicRoughnessTexture", "map"),
                              (material, "normalTexture", "normal"), (material, "occlusionTexture", "map"), (material, "emissiveTexture", "colour")):
        if key in holder:
            yield holder[key], kind


class Model:
    def __init__(self, row):
        self.__dict__.update(row)
        raw = self.raw
        check(len(raw) >= 28 and raw[:4] == b"glTF", f"{self.name} is not a GLB 2.0 model.")
        size, = struct.unpack_from("<I", raw, 12)
        self.doc, self.data = json.loads(raw[20:20 + size]), raw[28 + size:]
        self.pictures = {}
        kinds = {}
        for material in self.doc.get("materials", ()):
            for texture, kind in references(material):
                kinds.setdefault(self.doc["textures"][texture["index"]]["source"], []).append(kind)
        for source, found in sorted(kinds.items()):
            view = self.doc["bufferViews"][self.doc["images"][source]["bufferView"]]
            start = view.get("byteOffset", 0)
            # One picture for two purposes gets the most careful form.
            kind = next(k for k in ("normal", "map", "colour") if k in found)
            self.pictures[source] = Picture(self.data[start:start + view["byteLength"]], kind if set(found) <= {kind} else "map",
                                            SIDE if self.scene else FAR)

    def numbers(self, index):
        """The packed bytes of an accessor, or None when it is written in a way that only a reader understands."""
        a = self.doc["accessors"][index]
        if "sparse" in a or "bufferView" not in a or a["type"] not in LANES:
            return None
        view = self.doc["bufferViews"][a["bufferView"]]
        size = WIDTH[a["componentType"]] * LANES[a["type"]]
        step, start = view.get("byteStride", size), view.get("byteOffset", 0) + a.get("byteOffset", 0)
        if step == size:
            return self.data[start:start + size * a["count"]]
        return b"".join(self.data[start + i * step:start + i * step + size] for i in range(a["count"]))

    def measure(self):
        """How many dots of each picture lie on one metre of the thing. Some of the triangles are enough for that."""
        area = {}
        low, high = math.inf, -math.inf
        for mesh, matrix in standing(self.doc):
            for part in self.doc["meshes"][mesh]["primitives"]:
                got = [self.numbers(i) for i in (part["attributes"]["POSITION"], part["attributes"].get("TEXCOORD_0"), part.get("indices")) if i is not None]
                if len(got) < 3 or None in got or self.doc["accessors"][part["attributes"]["TEXCOORD_0"]]["componentType"] != 5126:
                    continue
                form = {1: "B", 2: "H", 4: "I"}[WIDTH[self.doc["accessors"][part["indices"]]["componentType"]]]
                count = len(got[2]) // struct.calcsize(form) // 3
                skip = max(1, count // 500)
                for t in range(0, count, skip):
                    at = struct.unpack_from("<3" + form, got[2], t * 3 * struct.calcsize(form))
                    p = [struct.unpack_from("<3f", got[0], i * 12) for i in at]
                    p = [[sum(matrix[r + 4 * c] * v[c] for c in range(3)) + matrix[12 + r] for r in range(3)] for v in p]
                    u = [struct.unpack_from("<2f", got[1], i * 8) for i in at]
                    a, b = ([p[k][i] - p[0][i] for i in range(3)] for k in (1, 2))
                    cross = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
                    sums = area.setdefault(part.get("material"), [0.0, 0.0])
                    sums[0] += math.sqrt(sum(v * v for v in cross)) * skip
                    sums[1] += abs((u[1][0] - u[0][0]) * (u[2][1] - u[0][1]) - (u[2][0] - u[0][0]) * (u[1][1] - u[0][1])) * skip
                    low, high = min(low, *(v[1] for v in p)), max(high, *(v[1] for v in p))
        metre = self.metres / (high - low) if high > low else 1
        for number, material in enumerate(self.doc.get("materials", ())):
            solid, flat = area.get(number, (0, 0))
            for texture, _ in references(material):
                picture = self.pictures[self.doc["textures"][texture["index"]]["source"]]
                w, h = pictures_size(picture.raw)
                if solid > 0 and flat > 0 and math.isfinite(solid) and math.isfinite(flat):
                    # Rounded, so that no computer comes to another order.
                    picture.fine = float(f"{math.sqrt(flat / solid) * math.sqrt(w * h) / metre / w:.6g}")

    def order(self, picture, saved):
        """Large where half the size saves much and shows little, because a dot covers little of the thing."""
        return saved * (picture.fine * picture.now[0] * WEIGHT[picture.kind] / (NEAR if self.hero else 1)) ** 2

    def write(self):
        """The model with its pictures as they are now, and without what no reader uses."""
        doc = json.loads(json.dumps(self.doc))
        skinned = bool(doc.get("skins") or doc.get("animations"))
        views, data = [], bytearray()

        def add(raw, **more):
            data.extend(b"\0" * (-len(data) % 4))
            views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw), **more})
            data.extend(raw)
            return len(views) - 1

        textured = {id(p) for p in self.pictures.values()}
        plain = [self.numbers(i) for i in range(len(doc.get("accessors", ())))]
        cache = doc["asset"].get("extras", {}) if isinstance(doc["asset"].get("extras"), dict) else {}
        if None in plain or "poseView" in cache:
            # Written in an unusual way. Its shapes stay as they are.
            pictured = {doc["images"][i]["bufferView"] for i in self.pictures}
            places = {i: add(self.data[v.get("byteOffset", 0):][:v["byteLength"]], **{k: v[k] for k in ("byteStride", "target") if k in v})
                      for i, v in enumerate(doc["bufferViews"]) if i not in pictured}
            for a in doc["accessors"]:
                for holder in (a, *(a["sparse"][k] for k in ("indices", "values") if "sparse" in a)):
                    if "bufferView" in holder:
                        holder["bufferView"] = places[holder["bufferView"]]
            if "poseView" in cache:
                cache["poseView"] = places[cache["poseView"]]
        else:
            used, order = {}, []

            def keep(index, wide=None):
                key = index, wide
                if key not in used:
                    a, raw = dict(doc["accessors"][index]), plain[index]
                    if wide is not None and wide <= 65535 and a["componentType"] == 5125:
                        raw = struct.pack(f"<{a['count']}H", *struct.unpack(f"<{a['count']}I", raw))
                        a["componentType"] = 5123
                    a.pop("byteOffset", None)
                    a["bufferView"] = add(raw)
                    used[key] = len(order)
                    order.append(a)
                return used[key]

            for mesh in doc.get("meshes", ()):
                for part in mesh["primitives"]:
                    names = part["attributes"]
                    if not skinned:
                        names = {k: v for k, v in names.items() if k in ("POSITION", "NORMAL") or k == "TEXCOORD_0" and textured}
                    count = doc["accessors"][names["POSITION"]]["count"]
                    part["attributes"] = {k: keep(v) for k, v in names.items()}
                    if "indices" in part:
                        part["indices"] = keep(part["indices"], count)
                    for target in part.get("targets", ()):
                        target.update({k: keep(v) for k, v in target.items()})
            for skin in doc.get("skins", ()):
                if "inverseBindMatrices" in skin:
                    skin["inverseBindMatrices"] = keep(skin["inverseBindMatrices"])
            for animation in doc.get("animations", ()):
                for sampler in animation["samplers"]:
                    sampler.update(input=keep(sampler["input"]), output=keep(sampler["output"]))
            doc["accessors"] = order
        if self.pictures:
            place = {source: n for n, source in enumerate(self.pictures)}
            images = []
            for source, picture in self.pictures.items():
                raw = picture.now[2]
                images.append({**{k: v for k, v in doc["images"][source].items() if k == "name"}, "mimeType": pictures.mime(raw), "bufferView": add(raw)})
            doc["images"] = images
            for texture in doc["textures"]:
                if texture.get("source") in place:
                    texture["source"] = place[texture["source"]]
                else:
                    texture["source"] = 0   # Nothing uses this texture.
        else:
            doc.pop("images", None)
            doc.pop("textures", None)
        data.extend(b"\0" * (-len(data) % 4))
        doc["bufferViews"], doc["buffers"] = views, [{"byteLength": len(data)}]
        text = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
        text += b" " * (-len(text) % 4)
        return struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + len(data), len(text), b"JSON") + text + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)


def standing(doc):
    """(mesh, matrix) of everything in the scene. Rotations are unit quaternions, as the readers demand."""
    def local(node):
        if "matrix" in node:
            return node["matrix"]
        x, y, z, w = node.get("rotation", (0, 0, 0, 1))
        turn = (1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w), 2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w),
                2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y))
        s = node.get("scale", (1, 1, 1))
        return [turn[0] * s[0], turn[1] * s[0], turn[2] * s[0], 0, turn[3] * s[1], turn[4] * s[1], turn[5] * s[1], 0,
                turn[6] * s[2], turn[7] * s[2], turn[8] * s[2], 0, *node.get("translation", (0, 0, 0)), 1]

    def walk(ids, above, depth):
        for i in ids if depth < 64 else ():
            node = doc["nodes"][i]
            if node.get("name", "").lower().startswith("collision"):
                continue
            here = local(node)
            here = [sum(above[r + 4 * k] * here[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)] if above else here
            if "mesh" in node:
                yield node["mesh"], here
            yield from walk(node.get("children", ()), here, depth + 1)
    yield from walk(doc["scenes"][doc.get("scene", 0)]["nodes"], None, 0)


def same_shape(before, after):
    """Do two GLB files hold the same shapes, motions and materials? Pictures and unread numbers may differ."""
    def told(raw):
        m = Model(dict(raw=raw, name="", scene=True, hero=False, metres=1))
        doc = m.doc

        def values(index):
            a, raw = doc["accessors"][index], m.numbers(index)
            if raw is not None and a["type"] == "SCALAR" and a["componentType"] in (5121, 5123, 5125):
                raw = struct.pack(f"<{a['count']}I", *struct.unpack(f"<{a['count']}" + {5121: "B", 5123: "H", 5125: "I"}[a["componentType"]], raw))
            return a["count"], a["type"], raw
        out = [[(p.get("material"), sorted((k, values(v)) for k, v in p["attributes"].items() if k in ("POSITION", "NORMAL") or doc.get("skins") or doc.get("animations") or m.pictures and k == "TEXCOORD_0"),
                 values(p["indices"]) if "indices" in p else None) for p in mesh["primitives"]] for mesh in doc.get("meshes", ())]
        out.append([values(s["inverseBindMatrices"]) for s in doc.get("skins", ()) if "inverseBindMatrices" in s])
        out.append([(values(s["input"]), values(s["output"]), s.get("interpolation")) for a in doc.get("animations", ()) for s in a["samplers"]])
        surface = json.loads(json.dumps(doc.get("materials", ())))
        for material in surface:
            for texture, kind in references(material):
                texture["index"] = kind
        return out, surface, doc.get("nodes"), doc.get("scenes"), doc.get("scene", 0)
    return told(before) == told(after)


def fit(sdk, rows, wanted, most, pixels=ALL):
    """({slot: bytes}, report). rows are dicts with slot, name, raw, metres, hero and scene. No report means nothing changed.

    `wanted` bytes is what the creator asks for, or None. Then models that fit into `most` stay untouched."""
    before = sum(len(r["raw"]) for r in rows)
    models = [Model(r) for r in rows]
    if wanted is None and before <= most and not crowded(models, pixels):
        return {r["slot"]: r["raw"] for r in rows}, None
    goal = min(wanted or most, most)
    tool = Path(sdk) / "bin" / ("picture.exe" if os.name == "nt" else "picture")
    check(tool.is_file(), "Making the models smaller for the browser needs bin/picture. Build it with make bin/picture.")
    shared, jobs = {}, []
    for m in models:
        for source, p in m.pictures.items():
            # The same picture in two models is computed once.
            key = hashlib.sha256(p.raw).digest(), p.kind, p.most
            if key not in shared:
                shared[key] = p
                jobs.append(p)
    with tempfile.TemporaryDirectory(prefix="parallax-fit-") as folder:
        # Each takes up to 300 MB for a moment.
        with concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            list(pool.map(lambda job: job[1].climb(tool, Path(folder), job[0]), enumerate(jobs)))
    for m in models:
        for p in m.pictures.values():
            p.steps = shared[hashlib.sha256(p.raw).digest(), p.kind, p.most].steps
        m.measure()
        m.first = {source: pictures_size(p.raw) for source, p in m.pictures.items()}
    sizes = {id(m): len(m.write()) for m in models}
    reduced = set()

    def halve(choices, worth):
        m, p = max(choices, key=lambda c: (c[0].order(c[1], worth(c[1])), -c[0].slot))
        sizes[id(m)] -= (len(p.now[2]) + 3) // 4 * 4 - (len(p.steps[p.at + 1][2]) + 3) // 4 * 4
        p.at += 1
        reduced.add(id(m))

    while True:
        tight = crowded(models, pixels)
        choices = [(m, p) for m in tight for p in m.pictures.values() if p.at + 1 < len(p.steps)]
        if not choices:
            break
        halve(choices, lambda p: p.pixels)
    while sum(sizes.values()) > goal:
        choices = [(m, p) for m in models for p in m.pictures.values() if p.saving]
        if not choices:
            break
        halve(choices, lambda p: p.saving)
    out = {m.slot: m.write() for m in models}
    # A model that did not win anything stays byte for byte.
    out = {m.slot: m.raw if len(out[m.slot]) >= len(m.raw) and id(m) not in reduced else out[m.slot] for m in models}
    after = sum(map(len, out.values()))
    if after > goal:
        top = sorted(models, key=lambda m: (-len(out[m.slot]), m.slot))[:4]
        raise ValueError(f"The models take {after / 2**20:.1f} MiB even with the smallest pictures, and {goal / 2**20:.0f} MiB are "
                         f"{'wanted' if wanted else 'possible'}. The largest are " + ", ".join(f"slot {m.slot} {m.name} ({len(out[m.slot]) / 2**20:.1f} MiB)" for m in top)
                         + ". What is left are shapes. Use models with fewer triangles, or one model for several placements.")
    told = []
    for m in sorted(models, key=lambda m: (len(out[m.slot]) - len(m.raw), m.slot)):
        smaller = [f"{p.kind} {max(m.first[s])}→{max(p.now[:2])}" for s, p in m.pictures.items() if max(p.now[:2]) < max(m.first[s])]
        if smaller:
            told.append({"slot": m.slot, "model": m.name, "from": len(m.raw), "to": len(out[m.slot]), "pixels": ", ".join(smaller)})
    jpeg = sum(p.now[2] is not p.raw for m in models for p in m.pictures.values())
    report = {"from_bytes": before, "to_bytes": after, "limit_bytes": goal, "pictures_rewritten": jpeg,
              "smaller_pictures": told[:12], **({"more_smaller": len(told) - 12} if len(told) > 12 else {}),
              "note": "Only this export changed. The project keeps its models. model_mb sets another size, 1 to 48."}
    return out, report


def crowded(models, most=ALL):
    """Models of the scene whose pictures have more pixels than the page takes."""
    scene = [m for m in models if m.scene]
    count = {id(m): sum(p.pixels if p.steps else math.prod(pictures_size(p.raw)) for p in m.pictures.values()) for m in scene}
    alone = [m for m in scene if count[id(m)] > ONE]
    return alone or (scene if sum(count.values()) > most else [])
