"""Models from other programs, brought into the form both players read."""
import base64
import hashlib
import io
import json
from math import acos, cos, degrees, radians, sin, sqrt
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import adopt_glb  # noqa: E402
import join_moves  # noqa: E402
import meshopt  # noqa: E402

try:
    from PIL import Image, features
    PILLOW = features.check("webp")
except ImportError:
    PILLOW = False
READER = ROOT / "bin/character"

# Packed with the official encoder of meshoptimizer 1.3. The last field is what its decoder makes of it: all
# bytes for the lossy filters, or the start of their SHA-256.
PACKED = [
    ("ATTRIBUTES", "NONE", 40, 12,
     "oB8ADUPbegPypMEMuS/tg6lkEeF9oy5vya441gxhZ7Vsds//AADbKE3pKU0XHwDeG1Ywc2Cnw9TyZBsY5wPPhYcgNsT6c7vwo61xjF42//8AAPFd9GgFN49RHwCW+JJOQC4cBgshM0NRr8q+JsB0SjwoFgITJTlHZ7s2//8AAIidulhGNiIQFTIAAAR84gAAEf7iAAAA/x8AWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWP//AABYWFhYWFhYWBUqrqrqBASuququBAQEq6oAAAQVKqqqqvqqqqo9QvqqAAB9ghTwAAAAennwAAAA9vUfAErejQaa0T1W6oESpsUxYvZ1HrK5JW79aSq+rRl68V3//wAANsqhDYblUUIVMDwPA3BvcG9wb8DwPA9wb3BvcG9wA8AAAG9wGgIjIjIjIjIjIjIjIjIjIjK66wAAAwMDAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAyAAH",
     "a9759f28d3feb316"),
    ("ATTRIBUTES", "NONE", 40, 12,
     "oVVVlQ8ADUPbegPypMEMuS/tg6lkEeF9oy5vya441gxhZ7Vsdv0A2yhN6SlNFw8A3htWMHNgp8PU8mQbGOcDz4WHIDbE+nO78KOtcYxeNv8A8V30aAU3j1EPAJb4kk5ALhwGCyEzQ1Gvyr4mwHRKPCgWAhMlOUdnuzb/AIidulhGNiIQFApAfAIB4gAAEf7iAAAA/w8AWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWP8AWFhYWFhYWFgVKq6q6gQErqrqrgQEBKuqAAAEFSqqqqr6qqqqPUL6qgAAfYIAAAADAHp5AwD29Q8ASt6NBprRPVbqgRKmxTFi9nUesrklbv1pKr6tGXrxXf8ANsqhDYblUUIAYoxwb3BvcG8xxnBvcG9wb3AYAG9wGgIjIjIjIjIjIjIjIjIjIjK66wAAAwMDAAAAAAAAAAAAAAAAAAAAAAAAyAAHAAAA",
     "a9759f28d3feb316"),
    ("ATTRIBUTES", "NONE", 40, 12,
     "oX8XlwDyQyR6A/JbwQxG0O18qZsR4X1cLpA2UcfW82FnSmx22/8osukpTRcA3xxVMHRep8TU82McGegD0IaIITbD+XO77qOscoteNvJd9GcEOJBSAJb4kk5ALhwGCyEzQ1GvNb4mwHRKPCgWAhMlOUdnu8l3YrpYRjYiEAACgHwBA4D+AgEDAP8BAFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWBUqqqqqqqqqqqqqAAAVKqqqqvqqqqrCvfqqAACCfRQDAHt7AwD39wBK3o0GmtE9VuqBEqbFMWL2dR6yuSVu/Wkqvq0ZevFdNsqhDYblUUIAYoxwb3BvcG8xxnBvcG9wb3AYAG9wGgIjIjIjIjIjIjIjIjIjIjK66wAAAwMDAAAAAAAAAAAAAAAAAAAAAAAAyAAHAQEA",
     "a9759f28d3feb316"),
    ("ATTRIBUTES", "OCTAHEDRAL", 8, 4, "oa8A3N0A3t3+3gBO6ZlS6ZZUAAAAAAAAAAAAAAAAAAAAAAAAAGe4fwAB",
     "W9ixALfIVwDmfPoAWtawALfKWADnfPkAWtWyALXLWAA="),
    ("ATTRIBUTES", "OCTAHEDRAL", 8, 8, "of+qAFsYKFEqDkkAEQIQEQIQEQDug3PrabPFAAQSFQQSFQYAAAAAAAAAAAAAAAAAAH8Gcvv/BwAAAAA=",
     "A1tV2DevAACxtunGCVgAAJHlG309+gAA2Vq61tavAADitYXIYlgAAJXnZn0l+AAApFo71WSwAAAYtSLKt1gAAA=="),
    ("ATTRIBUTES", "QUATERNION", 8, 8,
     "oX+/ADabLCqbOhwADAUFDAUFDABmzPQU/Oc/AQYYAAAAlmLJqGTbtgARBgwRBg4TAAQBAQQBAQQAAAAAAAAAAAAAAAAAANX8jPnVBPwHAAA=",
     "SVIk3PW2sTY2udLI+1RAIfLs+1nY+xanxlHc2sy3tjc9uDzKqVW0H2fuSFpM+iynP1Gf2a+4xThEt5vLP1YnHg=="),
    ("ATTRIBUTES", "EXPONENTIAL", 8, 4, "oV8Ac2ZP/khCYAC1AJaTEqQVARJIAAABGAEAAAAAAAAAAAAAAAAAAAAAAAAAAAA4MAD6AA==",
     "AOBAQwAIqMIAPCvDACQAQwDgJcMAUAHDADRHQwD0m0I="),
    ("ATTRIBUTES", "COLOR", 8, 4, "of8AKD8aJD0aJAAtOgstNAMtACjI6RzO5xYAKW5BL3I/MwAAAAAAAAAAAAAAAAAAAAAAAABxCda2AA==",
     "pEeSbI1vqUMmswiwokuQb49rqz8jswuwokyOcJJprDw="),
    ("TRIANGLES", "NONE", 120, 2,
     "4f8e//7/Bnhe/1r/DbVf/1b/ArNe/1X/Ar9f/+//A7T//2j/AsNe/1X/KgIM/zcCDP8BAf8HAgz/CwIMnwkOBJ8LDq8LDo8JDo8LDhEUjwsOB68DDv8JDgG/CQ6/Cw6fCw4AdodWZ3iphmWJaJgBaQAA",
     "63d8d2940423b29d"),
    ("INDICES", "NONE", 120, 4,
     "0VQEGBYcAmoEGB4cAg4EGBocAh4EGA4cAhIEGCYcAgIEGBocAiIEGAocAhIEGCocAgIEGBocAh4EGA4cAg4EGCocAgIEGBocAiIEGAocAhIEGCYcAgYEGBocAh4EGAocAhIEGCocAgIEGBocAh4EGA4cAhIEGCYcAgAAAAA=",
     "1e1242d0c776f799"),
]


def separate(folder, name="Sail", raw=None):
    """Split one real model into an external buffer and keep all of its indices."""
    glb = adopt_glb.Glb(raw or (ROOT / "models/rowboat.glb").read_bytes())
    folder.mkdir(exist_ok=True)
    path = folder / (name + ".gltf")
    data = path.with_suffix(".bin")
    data.write_bytes(glb.bin[:glb.doc["buffers"][0]["byteLength"]])
    glb.doc["buffers"][0]["uri"] = data.name
    path.write_text(json.dumps(glb.doc))
    return path


OFFLINE_GLTF = sys.platform == "linux" and shutil.which("bwrap") and READER.is_file()


@unittest.skipUnless(OFFLINE_GLTF, "Needs Linux, bubblewrap and bin/character")
class SeparateFiles(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = separate(self.home)
        self.doc = json.loads(self.source.read_bytes())
        self.buffer = self.source.with_suffix(".bin")

    def convert(self):
        self.source.write_text(json.dumps(self.doc))
        return adopt_glb.gltf_source.convert(self.source)

    def test_multiple_buffers_inline_data_external_png_and_alignment(self):
        png = adopt_glb.png(1, 1, bytes([10, 30, 70]))
        original = quad([("image/png", png)] * 3)
        model = adopt_glb.Glb(original)
        doc = self.doc = model.doc
        doc["bufferViews"] = doc["bufferViews"][:4]
        doc["buffers"] = []
        for i, view in enumerate(doc["bufferViews"]):
            start = view["byteOffset"]
            part = bytes(model.bin[start:start + view["byteLength"]])
            if i == 0:
                part += b"!"  # The following view must still be aligned.
            uri = "data:application/octet-stream;base64," + base64.b64encode(part).decode()
            if i == 1:
                self.buffer.write_bytes(part)
                uri = self.buffer.name
            doc["buffers"].append({"uri": uri, "byteLength": len(part)})
            view.update(buffer=i, byteOffset=0)
        (self.home / "maps").mkdir()
        picture = self.home / "maps/first map.png"
        picture.write_bytes(png)
        doc["images"] = [{"uri": "maps/first%20map.png", "name": "Local"},
                         {"uri": "data:image/png;base64," + base64.b64encode(png).decode()},
                         {"uri": "maps/first%20map.png", "mimeType": "image/png"}]
        result, archive, info = self.convert()
        self.assertEqual(inspect(result), inspect(original))
        self.assertEqual(adopt_glb.Glb(result).doc["images"][0]["name"], "Local")
        self.assertEqual(info["files"], 3)
        self.assertEqual(self.convert(), (result, archive, info))
        self.assertEqual(info["source_hash"], hashlib.sha256(archive).hexdigest())
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertEqual({k: z.read(k) for k in z.namelist()},
                             {str(p.relative_to(self.home)): p.read_bytes() for p in (self.source, self.buffer, picture)})

    def test_original_mesh_and_animated_character_keep_their_runtime_data(self):
        for raw in ((ROOT / "models/rowboat.glb").read_bytes(), figure("Take")):
            separate(self.home, raw=raw)
            result, _, _ = adopt_glb.gltf_source.convert(self.source)
            self.assertEqual(inspect(result), inspect(adopt_glb.adopt(raw, "Sail")[0]))

    def test_unsafe_missing_and_invalid_source(self):
        for name in ("../Sail.bin", "%2e%2e/Sail.bin", "file:///Sail.bin", "https://example.com/b.bin",
                     "/Sail.bin", "C:\\Sail.bin", "bad%00.bin", "Sail.zip", "sub%2FSail.bin", "bad%gh.bin",
                     "data:application/octet-stream;base64,@@@", "absent.bin"):
            self.doc["buffers"][0]["uri"] = name
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.convert()
        (self.home / "alias").symlink_to(self.home, target_is_directory=True)
        (self.home / "linked.bin").symlink_to(self.buffer)
        for name in ("alias/Sail.bin", "linked.bin"):
            self.doc["buffers"][0]["uri"] = name
            with self.assertRaisesRegex(ValueError, "linked"):
                self.convert()
        self.source.write_text('{"buffers":[],"buffers":[]}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            adopt_glb.gltf_source.convert(self.source)

    def test_view_cannot_cross_a_buffer_or_overflow_and_bounds_precede_loading(self):
        self.doc["buffers"].append(self.doc["buffers"][0].copy())
        for at in (self.buffer.stat().st_size - 1, 2**64 - 1, -1, True):
            self.doc["bufferViews"][0]["byteOffset"] = at
            with self.subTest(at=at), self.assertRaisesRegex(ValueError, "outside|integer"):
                self.convert()
        self.doc["buffers"][0]["byteLength"] += 1
        with self.assertRaisesRegex(ValueError, "byteLength"):
            self.convert()
        with self.assertRaisesRegex(ValueError, "size budget"):
            adopt_glb.gltf_source.resolve("data:application/octet-stream;base64,QUJDRA==", False, 3, {})


def quad(pictures, **more):
    """A square in full colour, roughness and normals. `pictures` are (mime type, bytes)."""
    doc = {"asset": {"version": "2.0", "extras": {"parallax": {"yaw": 90}}}, "scene": 0, "scenes": [{"nodes": [0]}],
           "nodes": [{"mesh": 0, "name": "Tür"}], "meshes": [{"primitives": [
               {"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}, "indices": 3, "material": 0}]}],
           "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 1}},
                          "normalTexture": {"index": 2}}], "accessors": [], "bufferViews": [], "images": [], "textures": [], **more}
    parts = []

    def view(data):
        doc["bufferViews"].append({"buffer": 0, "byteOffset": sum(map(len, parts)), "byteLength": len(data)})
        parts.append(data + b"\0" * (-len(data) % 4))
        return len(parts) - 1
    for kind, lanes, values in (("VEC3", 3, [0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0]), ("VEC3", 3, [0, 0, 1] * 4),
                                ("VEC2", 2, [0, 1, 1, 1, 1, 0, 0, 0])):
        doc["accessors"].append({"bufferView": view(struct.pack(f"<{len(values)}f", *values)), "componentType": 5126,
                                 "count": len(values) // lanes, "type": kind,
                                 **({"min": [0, 0, 0], "max": [1, 1, 0]} if len(doc["accessors"]) == 0 else {})})
    doc["accessors"].append({"bufferView": view(struct.pack("<6H", 0, 1, 2, 0, 2, 3)), "componentType": 5123, "count": 6, "type": "SCALAR"})
    for i, (mime, data) in enumerate(pictures):
        doc["images"].append({"bufferView": view(data), "mimeType": mime})
        doc["textures"].append({"extensions": {"EXT_texture_webp": {"source": i}}} if mime == "image/webp" else {"source": i})
    if any(mime == "image/webp" for mime, _ in pictures):
        doc["extensionsUsed"] = doc["extensionsRequired"] = ["EXT_texture_webp"]
    return pack(doc, b"".join(parts))


def pack(doc, data):
    doc["buffers"] = [{"byteLength": len(data)}]
    head = json.dumps(doc).encode()
    head += b" " * (-len(head) % 4)
    return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(head) + len(data), len(head), b"JSON") + head
            + struct.pack("<I4s", len(data), b"BIN\0") + data)


def picture(kind, **options):
    """Soft colours, so that what a change of format costs can be measured."""
    image = Image.new("RGBA" if options.pop("alpha", False) else "RGB", (64, 48))
    image.putdata([(4 * x, 5 * y, 255 - 2 * x - y) + ((4 * x,) if image.mode == "RGBA" else ()) for y in range(48) for x in range(64)])
    out = io.BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def pictures_of(raw):
    glb = adopt_glb.Glb(raw)
    return [(row["mimeType"], bytes(glb.view(row["bufferView"]))) for row in glb.doc["images"]]


@unittest.skipUnless(PILLOW, "Needs Pillow with WebP to make the pictures")
class Pictures(unittest.TestCase):
    def setUp(self):
        self.webp = [picture("WEBP", quality=90), picture("WEBP", lossless=True), picture("WEBP", quality=90, alpha=True)]
        self.raw = quad([("image/webp", data) for data in self.webp])

    def close(self, out, limit):
        for (mime, data), source, exact in zip(pictures_of(out), self.webp, (False, True, True)):
            self.assertEqual(mime, "image/png" if exact else "image/jpeg")
            with Image.open(io.BytesIO(data)) as now, Image.open(io.BytesIO(source)) as then:
                self.assertEqual((now.size, now.format), (then.size, "PNG" if exact else "JPEG"))
                a, b = now.convert("RGBA").tobytes(), then.convert("RGBA").tobytes()
                self.assertLessEqual(sum(abs(p - q) for p, q in zip(a, b)) / len(a), 0 if exact else limit)

    def test_webp_becomes_png_or_jpeg_and_nothing_else_changes(self):
        out, notes = adopt_glb.adopt(self.raw)
        self.assertEqual(notes, ["3 WebP pictures are now PNG or JPEG."])
        self.close(out, 1)
        old, new = adopt_glb.Glb(self.raw), adopt_glb.Glb(out)
        self.assertNotIn("extensionsUsed", new.doc)
        self.assertNotIn("extensionsRequired", new.doc)
        self.assertEqual([t["source"] for t in new.doc["textures"]], [0, 1, 2])
        for key in ("asset", "scenes", "nodes", "meshes", "materials", "accessors"):
            self.assertEqual(new.doc[key], old.doc[key])
        for i in range(4):
            self.assertEqual(new.view(i), old.view(i))
        # Once is enough.
        self.assertEqual(adopt_glb.adopt(out), (out, []))

    @unittest.skipUnless(READER.is_file(), "Needs bin/character")
    def test_the_importer_reads_the_result_and_not_the_source(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, raw, code in (("source", self.raw, 1), ("result", adopt_glb.adopt(self.raw)[0], 0)):
                path = Path(folder) / f"{name}.glb"
                path.write_bytes(raw)
                run = subprocess.run([READER, "inspect", path], capture_output=True, text=True, timeout=60)
                self.assertEqual(run.returncode, code, run.stdout)

    @unittest.skipUnless(shutil.which("blender"), "Needs Blender")
    def test_blender_does_it_where_pillow_is_missing(self):
        with patch.object(adopt_glb, "with_pillow", side_effect=ImportError), patch.object(adopt_glb, "with_own_reader", side_effect=ImportError):
            self.close(adopt_glb.adopt(self.raw)[0], 2)

    def test_without_a_reader_for_webp_the_message_says_what_helps(self):
        with patch.object(adopt_glb, "with_pillow", side_effect=ImportError), patch.object(adopt_glb, "with_own_reader", side_effect=ImportError), \
                patch.object(shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "Install Blender or the Python package Pillow"):
                adopt_glb.adopt(self.raw)

    def test_huge_moving_and_damaged_pictures_are_refused(self):
        wide = bytearray(self.webp[2])
        wide[24:27] = (20000).to_bytes(3, "little")
        moving = bytearray(self.webp[2])
        moving[20] |= 2
        for data, why in ((wide, "larger than 16384"), (moving, "animation"), (b"RIFF\0\0\0\0WEBP" + b"x" * 40, "damaged")):
            with self.assertRaisesRegex(ValueError, why):
                adopt_glb.adopt(quad([("image/webp", bytes(data))]))


def inspect(raw):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "model.glb"
        path.write_bytes(raw)
        return json.loads(subprocess.run([READER, "inspect", path], capture_output=True, text=True, timeout=60).stdout)


class Compressed(unittest.TestCase):
    def test_every_way_to_pack_gives_what_the_official_decoder_gives(self):
        for mode, kind, count, stride, data, want in PACKED:
            with self.subTest(mode=mode, filter=kind, stride=stride):
                out = meshopt.decode(base64.b64decode(data), count, stride, mode, kind)
                self.assertEqual(len(out), count * stride)
                if kind == "NONE":
                    self.assertEqual(hashlib.sha256(out).hexdigest()[:16], want)
                    continue
                form = {"EXPONENTIAL": "f", "COLOR": "B"}.get(kind, "b" if stride == 4 else "h")
                # The official one calculates with 32 bits, so the last digit may differ.
                for a, b in zip(meshopt.numbers(form, out), meshopt.numbers(form, base64.b64decode(want))):
                    self.assertAlmostEqual(a, b, delta=0 if form == "f" else 1)

    def test_damaged_data_is_refused(self):
        for mode, kind, count, stride, data, _ in PACKED:
            data = base64.b64decode(data)
            for wrong in (b"", data[:1], data[:-1], data[:len(data) // 2], b"\0" + data[1:], data + b"\0"):
                with self.assertRaises(ValueError):
                    meshopt.decode(wrong, count, stride, mode, kind)
            for wrong in ((count * 3000, stride), (count, 3), (count, 260), (0, stride), (-3, stride), (3.0, stride)):
                with self.assertRaises(ValueError):
                    meshopt.decode(data, *wrong, mode, kind)
            # A changed byte may give other numbers, but never another kind of error.
            for i in range(len(data)):
                try:
                    out = meshopt.decode(data[:i] + bytes([data[i] ^ 0xff]) + data[i + 1:], count, stride, mode, kind)
                    self.assertEqual(len(out), count * stride)
                except ValueError:
                    pass

    def packed_model(self):
        """A grid of 40 triangles. Its indices are packed and their own buffer does not exist, as gltfpack writes it."""
        spots = [(x / 5, y / 4, 0) for y in range(5) for x in range(6)]
        glb = adopt_glb.Glb(quad([]))
        doc, count, data = glb.doc, len(spots), base64.b64decode(PACKED[-2][4])
        rows = [struct.pack("<90f", *sum(spots, ())), struct.pack("<90f", *(0, 0, 1) * count),
                struct.pack("<60f", *sum((spot[:2] for spot in spots), ())), data]
        blob = b""
        for i, row in enumerate(rows):
            doc["bufferViews"][i] = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(row)}
            doc["accessors"][i]["count"] = count if i < 3 else PACKED[-2][2]
            blob += row + b"\0" * (-len(row) % 4)
        own = dict(doc["bufferViews"][3], count=PACKED[-2][2], byteStride=2, mode="TRIANGLES")
        doc["bufferViews"][3] = {"buffer": 1, "byteOffset": 0, "byteLength": 240, "extensions": {"EXT_meshopt_compression": own}}
        doc["extensionsUsed"] = doc["extensionsRequired"] = ["EXT_meshopt_compression"]
        doc["materials"] = [{}]
        raw = pack(doc, blob)
        head = json.dumps({**doc, "buffers": [{"byteLength": len(blob)}, {"byteLength": 240, "extensions": {
            "EXT_meshopt_compression": {"fallback": True}}}]}).encode()
        head += b" " * (-len(head) % 4)
        return struct.pack("<4sIII4s", b"glTF", 2, 28 + len(head) + len(blob), len(head), b"JSON") + head + raw[-8 - len(blob):]

    @unittest.skipUnless(READER.is_file(), "Needs bin/character")
    def test_a_packed_model_arrives(self):
        raw = self.packed_model()
        self.assertFalse(inspect(raw)["ok"])
        out, notes = adopt_glb.adopt(raw)
        self.assertEqual(notes, ["The compressed model data is now plain."])
        self.assertEqual(inspect(out)["triangles"], 40)
        self.assertEqual(adopt_glb.adopt(out), (out, []))

    @unittest.skipUnless(shutil.which("blender") and READER.is_file(), "Needs Blender")
    def test_a_model_that_blender_packed_with_draco_arrives(self):
        with tempfile.TemporaryDirectory() as folder:
            adopt_glb.blender_script("""
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_monkey_add()
for packed in (False, True):
    bpy.ops.export_scene.gltf(filepath=f"{sys.argv[-1]}/{packed}.glb", export_draco_mesh_compression_enable=packed,
                              export_draco_position_quantization=14)
""", folder, folder)
            plain, raw = ((Path(folder) / f"{packed}.glb").read_bytes() for packed in (False, True))
        self.assertLess(len(raw) * 3, len(plain))
        self.assertFalse(inspect(raw)["ok"])
        out, notes = adopt_glb.adopt(raw)
        self.assertEqual(notes, ["The model was packed with Draco and is now plain."])
        a, b = inspect(plain), inspect(out)
        self.assertEqual(a["triangles"], b["triangles"])
        self.assertAlmostEqual(a["radius"], b["radius"], delta=.001)
        with patch.object(shutil, "which", return_value=None), self.assertRaisesRegex(ValueError, "Install Blender"):
            adopt_glb.adopt(raw)


class Numbers(unittest.TestCase):
    def small(self, **material):
        """The square in whole numbers, with gaps between the elements."""
        glb = adopt_glb.Glb(quad([]))
        doc, blob = glb.doc, b""
        for i, (form, kind, rows) in enumerate((
                ("<3hxx", 5122, [(0, 0, 0), (32767, 0, 0), (32767, 32767, 0), (-32768, 32767, 0)]), ("<3bx", 5120, [(0, 0, 127)] * 4),
                ("<2H", 5123, [(0, 65535), (65535, 65535), (65535, 0), (0, 0)]), ("<H", 5123, [(v,) for v in (0, 1, 2, 0, 2, 3)]))):
            data = b"".join(struct.pack(form, *row) for row in rows)
            doc["bufferViews"][i] = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data),
                                     **({"byteStride": len(data) // 4} if i < 3 else {})}
            doc["accessors"][i].update(componentType=kind, **({"normalized": True} if i < 3 else {}))
            blob += data + b"\0" * (-len(data) % 4)
        doc["extensionsUsed"] = doc["extensionsRequired"] = ["KHR_mesh_quantization"]
        doc["materials"] = [material]
        return pack(doc, blob)

    def test_whole_numbers_become_full_numbers(self):
        out, notes = adopt_glb.adopt(self.small())
        self.assertEqual(notes, ["Small whole numbers are now full numbers."])
        glb = adopt_glb.Glb(out)
        self.assertEqual(list(glb.values(0)[0]), [0, 0, 0, 1, 0, 0, 1, 1, 0, -1, 1, 0])
        self.assertEqual((glb.doc["accessors"][0]["min"], glb.doc["accessors"][0]["max"]), ([-1, 0, 0], [1, 1, 0]))
        self.assertEqual(list(glb.values(1)[0]), [0, 0, 1] * 4)
        self.assertEqual(list(glb.values(2)[0]), [0, 1, 1, 1, 1, 0, 0, 0])
        if READER.is_file():
            self.assertFalse(inspect(self.small())["ok"])
            self.assertTrue(inspect(out)["ok"])

    def test_shape_keys_leave_their_resting_shape(self):
        glb = adopt_glb.Glb(quad([]))
        doc, blob, at = glb.doc, bytes(glb.bin), len(glb.bin)
        # The first key moves corner 2 up by 4 and turns its normal. The second one is off. Both name only what differs.
        for row in (struct.pack("<H", 2), struct.pack("<3f", 0, 4, 0), struct.pack("<3f", 1, 0, -1)):
            doc["bufferViews"].append({"buffer": 0, "byteOffset": at, "byteLength": len(row)})
            blob += row + b"\0" * (-len(row) % 4)
            at = len(blob)
        for view in (5, 6):
            doc["accessors"].append({"componentType": 5126, "type": "VEC3", "count": 4, "sparse": {
                "count": 1, "indices": {"bufferView": 4, "componentType": 5123}, "values": {"bufferView": view}}})
        mesh = doc["meshes"][0]
        mesh.update(weights=[.5, 0], extras={"targetNames": ["smile", "blink"]})
        mesh["primitives"][0]["targets"] = [{"POSITION": 4, "NORMAL": 5}, {"POSITION": 5}]
        doc["materials"] = [{}]
        doc["animations"] = [
            {"name": "talk", "samplers": [{"input": 0, "output": 0}], "channels": [{"sampler": 0, "target": {"node": 0, "path": "weights"}}]}]
        raw = pack(doc, blob)
        out, notes = adopt_glb.adopt(raw)
        self.assertEqual(notes, ["Left out: 2 shape keys (smile, blink). The model keeps its resting shape."])
        glb = adopt_glb.Glb(out)
        attributes = glb.doc["meshes"][0]["primitives"][0]["attributes"]
        self.assertEqual(list(glb.values(attributes["POSITION"])[0]), [0, 0, 0, 1, 0, 0, 1, 3, 0, 0, 1, 0])
        self.assertEqual(list(glb.values(attributes["NORMAL"])[0]), [0, 0, 1, 0, 0, 1, .5, 0, .5, 0, 0, 1])
        self.assertNotIn("animations", glb.doc)
        if READER.is_file():
            self.assertFalse(inspect(raw)["ok"])
            self.assertTrue(inspect(out)["ok"])

    def coloured(self, inks, **material):
        glb = adopt_glb.Glb(quad([]))
        data = b"".join(struct.pack("<4H", *ink, 65535) for ink in inks)
        glb.doc["bufferViews"].append({"buffer": 0, "byteOffset": len(glb.bin), "byteLength": len(data)})
        glb.doc["accessors"].append({"bufferView": 4, "componentType": 5123, "normalized": True, "count": 4, "type": "VEC4"})
        glb.doc["meshes"][0]["primitives"][0]["attributes"]["COLOR_0"] = 4
        glb.doc["materials"] = [material]
        return pack(glb.doc, bytes(glb.bin) + data)

    @unittest.skipUnless(PILLOW, "Needs Pillow to read the picture")
    def test_vertex_colours_become_a_picture(self):
        full, dark = 65535, 14028   # 14028 is 128 in a picture.
        red, green, grey = (full, 0, 0), (0, full, 0), (dark, dark, dark)

        def seen(raw):
            """The colour at each corner and at the middle of each triangle, blended in light as a player does."""
            out, notes = adopt_glb.adopt(raw)
            self.assertEqual(notes, ["Vertex colours are now a small picture."])
            glb = adopt_glb.Glb(out)
            part = glb.doc["meshes"][0]["primitives"][0]
            self.assertEqual(sorted(part["attributes"]), ["NORMAL", "POSITION", "TEXCOORD_0"])
            self.assertEqual(glb.doc["materials"][part["material"]]["pbrMetallicRoughness"]["roughnessFactor"], .3)
            (_, data), = pictures_of(out)
            image = Image.open(io.BytesIO(data)).convert("RGB")
            uv, corners = glb.values(part["attributes"]["TEXCOORD_0"])[0], glb.values(part["indices"])[0]
            light = lambda v: v / 255 / 12.92 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4

            def at(u, v):
                x, y = u * image.width - .5, v * image.height - .5
                left, top = int(x + 1e-4), int(y + 1e-4)
                ink = [0, 0, 0]
                for dx, dy, share in ((0, 0, (left + 1 - x) * (top + 1 - y)), (1, 0, (x - left) * (top + 1 - y)),
                                      (0, 1, (left + 1 - x) * (y - top)), (1, 1, (x - left) * (y - top))):
                    if abs(share) > 1e-3:
                        ink = [a + share * light(b) for a, b in zip(ink, image.getpixel((left + dx, top + dy)))]
                return ink
            rows = []
            for i in range(0, len(corners), 3):
                three = [uv[v * 2:v * 2 + 2] for v in corners[i:i + 3]]
                rows.append([at(*spot) for spot in three] + [at(*(sum(p) / 3 for p in zip(*three)))])
            return rows, len(uv) // 2
        surface = {"pbrMetallicRoughness": {"roughnessFactor": .3, "metallicFactor": 0}}
        rows, count = seen(self.coloured([grey] * 4, **surface))
        self.assertEqual(count, 4)
        for ink in sum(rows, []):
            self.assertAlmostEqual(ink[0], dark / full, delta=.004)
        rows, count = seen(self.coloured([red, green, grey, red], **surface))
        self.assertEqual(count, 6)
        for row, wants in zip(rows, ((red, green, grey), (red, grey, red))):
            for ink, want in zip(row, (*wants, [sum(v) / 3 for v in zip(*wants)])):
                for a, b in zip(ink, want):
                    # Exact at the corners. Between strong colours a player cannot go below black.
                    self.assertAlmostEqual(a, b / full, delta=.006 if want in wants else .03)
        # White says nothing, and over a picture there is no place for a second one.
        self.assertEqual(adopt_glb.adopt(self.coloured([(full, full, full)] * 4))[1], [])
        self.assertEqual(adopt_glb.adopt(self.coloured([red] * 4, normalTexture={"index": 0}))[1],
                         ["Left out: vertex colours over a picture in 1 part."])

    @unittest.skipUnless(PILLOW, "Needs Pillow to make the picture")
    def test_a_browser_takes_no_picture_wider_than_4096(self):
        out = io.BytesIO()
        Image.new("RGB", (5000, 8), (200, 100, 50)).save(out, "JPEG")
        out, notes = adopt_glb.adopt(quad([("image/jpeg", out.getvalue())] * 3))
        self.assertEqual(notes, ["3 pictures shrunk to 4096 pixels."])
        self.assertEqual({adopt_glb.plain_facts(data) for _, data in pictures_of(out)}, {(4096, 7, False)})

    def test_see_through_materials_are_solid_and_named(self):
        glb = adopt_glb.Glb(quad([]))
        glb.doc["materials"] = [{"alphaMode": "BLEND"}]
        out, notes = adopt_glb.adopt(pack(glb.doc, bytes(glb.bin)))
        self.assertEqual((adopt_glb.Glb(out).doc["materials"], notes),
                         ([{}], ["Left out: 1 material is see-through and drawn solid here."]))

    def test_a_moved_texture_moves_its_coordinates(self):
        info = {"index": 0, "extensions": {"KHR_texture_transform": {"offset": [.5, .25], "scale": [2, 4], "rotation": 0}}}
        raw = self.small(pbrMetallicRoughness={"baseColorTexture": info})
        out, notes = adopt_glb.adopt(raw)
        glb = adopt_glb.Glb(out)
        part = glb.doc["meshes"][0]["primitives"][0]
        self.assertEqual(list(glb.values(part["attributes"]["TEXCOORD_0"])[0]), [.5, 4.25, 2.5, 4.25, 2.5, .25, .5, .25])
        self.assertEqual(glb.doc["materials"], [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}])
        self.assertIn("Moved or second texture coordinates are now the only ones.", notes)
        # A quarter turn against the clock, as three.js and Blender read it.
        info["extensions"]["KHR_texture_transform"] = {"rotation": 1.5707963267948966}
        glb = adopt_glb.Glb(adopt_glb.adopt(self.small(pbrMetallicRoughness={"baseColorTexture": info}))[0])
        turned = glb.values(glb.doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"])[0]
        for a, b in zip(turned, [1, 0, 1, -1, 0, -1, 0, 0]):
            self.assertAlmostEqual(a, b, places=6)
        with self.assertRaisesRegex(ValueError, "different ways"):
            adopt_glb.adopt(self.small(pbrMetallicRoughness={"baseColorTexture": info}, normalTexture={"index": 0}))
        with self.assertRaisesRegex(ValueError, "does not have"):
            adopt_glb.adopt(self.small(normalTexture={"index": 0, "texCoord": 1}))

    def test_what_is_left_out_is_named(self):
        glb = adopt_glb.Glb(quad([]))
        glb.doc.update(extensionsUsed=["KHR_materials_transmission", "KHR_lights_punctual"],
                       extensions={"KHR_lights_punctual": {"lights": [{"type": "point"}]}},
                       materials=[{"emissiveFactor": [.5, .1, 0], "extensions": {"KHR_materials_transmission": {"transmissionFactor": 1},
                                                                                "KHR_materials_emissive_strength": {"emissiveStrength": 4}}}])
        glb.doc["nodes"][0]["extensions"] = {"KHR_lights_punctual": {"light": 0}}
        data = bytes(glb.bin)
        out, notes = adopt_glb.adopt(pack(glb.doc, data))
        self.assertEqual(notes, ["Objects with this model shine: it brings a lamp.", "Left out: see-through glass."])
        self.assertEqual(adopt_glb.Glb(out).doc["materials"], [{"emissiveFactor": [1, .4, 0]}])
        if READER.is_file():
            self.assertTrue(inspect(out)["ok"])
        with self.assertRaisesRegex(ValueError, "needs KHR_texture_basisu"):
            adopt_glb.adopt(pack({**glb.doc, "extensionsRequired": ["KHR_texture_basisu"]}, data))

    def test_a_lamp_of_the_model_comes_along(self):
        glb = adopt_glb.Glb(quad([]))
        # A post of 2 m in a file that turns it and makes it twice as big. The brighter lamp wins, and the sun stays out.
        glb.doc.update(extensionsUsed=["KHR_lights_punctual"], extensions={"KHR_lights_punctual": {"lights": [
            {"type": "point", "intensity": 10}, {"type": "spot", "color": [1, .5, 0], "intensity": 5435, "spot": {"outerConeAngle": .5236}},
            {"type": "directional"}]}})
        base = len(glb.doc["nodes"])
        glb.doc["materials"] = [{}]
        glb.doc["nodes"] += [{"translation": [0, .5, 0], "extensions": {"KHR_lights_punctual": {"light": i}}} for i in (0, 1, 2)]
        glb.doc["nodes"][base + 1]["rotation"] = [-.7071068, 0, 0, .7071068]
        glb.doc["nodes"].append({"scale": [2, 2, 2], "children": [*glb.doc["scenes"][0]["nodes"], base, base + 1, base + 2]})
        glb.doc["scenes"][0]["nodes"] = [base + 3]
        out, notes = adopt_glb.adopt(pack(glb.doc, bytes(glb.bin)))
        self.assertEqual(notes, ["Objects with this model shine: it brings a lamp.", "Left out: 2 lights."])
        lamp = adopt_glb.lamp_of(out)
        self.assertEqual((lamp["colour"], lamp["cone"], lamp["tilt"]), ("#ffbc00", 60, 90))
        p = adopt_glb.Glb(quad([])).values(0)[0]
        low, high = min(p[1::3]), max(p[1::3])
        self.assertEqual(lamp["height"], round((.5 - low) / (high - low) * 100))
        self.assertAlmostEqual(lamp["reach"] / 100 * 2 * (high - low), 7, delta=.1)
        self.assertEqual(adopt_glb.adopt(out), (out, []))
        self.assertIsNone(adopt_glb.lamp_of(quad([])))
        if READER.is_file():
            self.assertTrue(inspect(out)["ok"], inspect(out))

    def test_normals_that_point_nowhere_follow_their_faces(self):
        glb = adopt_glb.Glb(quad([]))
        glb.doc["materials"] = [{}]
        blob = bytearray(glb.bin)
        blob[48 + 12:48 + 24] = bytes(12)   # The normal of corner 1.
        raw = pack(glb.doc, bytes(blob))
        out, notes = adopt_glb.adopt(raw)
        self.assertEqual(notes, ["1 normals pointed nowhere and now follow their faces."])
        self.assertEqual(list(adopt_glb.Glb(out).values(1)[0]), [0, 0, 1] * 4)
        if READER.is_file():
            self.assertFalse(inspect(raw)["ok"])
            self.assertTrue(inspect(out)["ok"])

    def test_faces_without_normals_are_flat(self):
        glb = adopt_glb.Glb(quad([]))
        del glb.doc["meshes"][0]["primitives"][0]["attributes"]["NORMAL"]
        glb = adopt_glb.Glb(adopt_glb.adopt(pack(glb.doc, bytes(glb.bin)))[0])
        part = glb.doc["meshes"][0]["primitives"][0]
        self.assertEqual(list(glb.values(part["attributes"]["NORMAL"])[0]), [0, 0, 1] * 6)
        self.assertEqual(list(glb.values(part["attributes"]["TEXCOORD_0"])[0]), [0, 1, 1, 1, 1, 0, 0, 1, 1, 0, 0, 0])
        self.assertEqual(list(glb.values(part["indices"])[0]), [0, 1, 2, 3, 4, 5])


def figure(clip="Walk", size=1, mesh=True, turn=0, skin=True):
    """Five bones, one above the other, with one clip that bends each of them forward. `turn` twists every bone in its rest."""
    half = turn / 2
    twist, away = (0, sin(half), 0, cos(half)), (0, -sin(half), 0, cos(half))
    names = ["mixamorig:Hips", "mixamorig:Spine", "mixamorig:Neck", "mixamorig:Head", "mixamorig:HeadTop_End"]
    nodes = [{"name": name if mesh else name.replace("mixamorig:", ""), "translation": [0, size * .25 * (i > 0), 0]} for i, name in enumerate(names)]
    for i in range(4):
        nodes[i]["children"] = [i + 1]
    nodes[0]["rotation"] = twist   # The others stand still in it, so all of them are twisted.
    blob, views, rows = b"", [], []

    def add(form, data, shape, **more):
        nonlocal blob
        part = struct.pack(f"<{len(data)}{form}", *data)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(part)})
        blob += part + b"\0" * (-len(part) % 4)
        rows.append({"bufferView": len(views) - 1, "componentType": {"f": 5126, "H": 5123, "B": 5121}[form],
                     "count": len(data) // adopt_glb.LANES[shape], "type": shape, **more})
        return len(rows) - 1
    bend = (sin(.2), 0, 0, cos(.2))
    clock = add("f", [0, .5, 1], "SCALAR", min=[0], max=[1])
    channels, samplers = [], []
    for i in range(4):
        # In a twisted bone the same bend goes around another of its axes.
        own = join_moves.times(join_moves.times(away, bend), twist)
        still, moved = (twist, join_moves.times(twist, own)) if i == 0 else ((0, 0, 0, 1), own)
        samplers.append({"input": clock, "output": add("f", [*still, *moved, *still], "VEC4")})
        channels.append({"sampler": i, "target": {"node": i, "path": "rotation"}})
    samplers.append({"input": clock, "output": add("f", [0, 0, 0, 0, size * .1, size * .2, 0, 0, 0], "VEC3")})
    channels.append({"sampler": 4, "target": {"node": 0, "path": "translation"}})
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes,
           "animations": [{"name": clip, "samplers": samplers, "channels": channels}]}
    if mesh:
        spots = [(x, y * size * .25, z) for y in range(5) for x, z in ((-.1, 0), (.1, 0), (0, .1))]
        faces = [v for y in range(4) for k in range(3) for v in (
            3 * y + k, 3 * y + (k + 1) % 3, 3 * y + 3 + k, 3 * y + (k + 1) % 3, 3 * y + 3 + (k + 1) % 3, 3 * y + 3 + k)]
        attributes = {"POSITION": add("f", sum(spots, ()), "VEC3", min=[-.1, 0, 0], max=[.1, size, .1]),
                      "NORMAL": add("f", (0, 0, 1) * 15, "VEC3"),
                      "JOINTS_0": add("B", sum(((y, 0, 0, 0) for y in range(5) for _ in range(3)), ()), "VEC4"),
                      "WEIGHTS_0": add("f", (1, 0, 0, 0) * 15, "VEC4")}
        c, s = cos(turn), sin(turn)
        binds = add("f", sum(((c, 0, s, 0, 0, 1, 0, 0, -s, 0, c, 0, 0, -y * size * .25, 0, 1) for y in range(5)), ()), "MAT4")
        doc.update(meshes=[{"primitives": [{"attributes": attributes, "indices": add("H", faces, "SCALAR")}]}],
                   skins=[{"joints": list(range(5)), "inverseBindMatrices": binds}])
        doc["scenes"][0]["nodes"].append(5)
        nodes.append({"mesh": 0, "skin": 0, "name": "Head"})
    return pack({**doc, "bufferViews": views, "accessors": rows}, blob)


def walker(clip, size=1, arms=0, legs=0, extra=False):
    """The joints of a person, without a mesh, with a clip that bends all of them.

    At rest the arms hang by `arms` degrees and the legs stand apart by `legs` degrees. `extra` puts a joint more into the back.
    """
    nodes, at = [], {}

    def joint(name, above, place):
        at[name] = len(nodes)
        nodes.append({"name": name, "translation": [size * v for v in place]})
        if above:
            nodes[at[above]].setdefault("children", []).append(at[name])
    a, b = radians(arms), radians(legs)
    joint("Hips", None, (0, .1 + .8 * cos(b), 0))
    if extra:
        joint("LowerBack", "Hips", (0, .05, 0))
    joint("Spine", "LowerBack" if extra else "Hips", (0, .05 if extra else .1, 0))
    joint("Neck", "Spine", (0, .4, 0))
    for side, way in (("Left", 1), ("Right", -1)):
        joint(side + "Arm", "Spine", (.2 * way, .3, 0))
        joint(side + "ForeArm", side + "Arm", (.3 * way * cos(a), -.3 * sin(a), 0))
        joint(side + "Hand", side + "ForeArm", (.25 * way * cos(a), -.25 * sin(a), 0))
        joint(side + "UpLeg", "Hips", (.1 * way, 0, 0))
        joint(side + "Leg", side + "UpLeg", (.4 * way * sin(b), -.4 * cos(b), 0))
        joint(side + "Foot", side + "Leg", (.4 * way * sin(b), -.4 * cos(b), 0))
    blob, views, rows, samplers, channels = b"", [], [], [], []

    def add(data, shape):
        nonlocal blob
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": 4 * len(data)})
        blob += struct.pack(f"<{len(data)}f", *data)
        rows.append({"bufferView": len(views) - 1, "componentType": 5126, "count": len(data) // adopt_glb.LANES[shape], "type": shape,
                     **({"min": [min(data)], "max": [max(data)]} if shape == "SCALAR" else {})})
        return len(rows) - 1
    for i, node in enumerate(nodes):
        # The joint that only some have has keys at other moments.
        clock = [0, .5, 1] if node["name"] != "LowerBack" else [0, .8, 1]
        bend = .1 + .03 * (i % 4)
        samplers.append({"input": add(clock, "SCALAR"), "output": add([0, 0, 0, 1, sin(bend), 0, 0, cos(bend), 0, 0, 0, 1], "VEC4")})
        channels.append({"sampler": i, "target": {"node": i, "path": "rotation"}})
    x, y, z = nodes[0]["translation"]
    samplers.append({"input": add([0, .5, 1], "SCALAR"), "output": add([x, y, z, x, y - .1 * size, z + .2 * size, x, y, z], "VEC3")})
    channels.append({"sampler": len(nodes), "target": {"node": 0, "path": "translation"}})
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes, "bufferViews": views, "accessors": rows,
           "animations": [{"name": clip, "samplers": samplers, "channels": channels}]}
    return pack(doc, blob)


def head(raw, clip):
    """Where the top of the head is in the middle of a clip."""
    glb = adopt_glb.Glb(raw)
    skeleton = join_moves.Skeleton(glb)
    clip = next(c for c in glb.doc["animations"] if c["name"] == clip)
    rest = [list(row) for row in skeleton.rest]
    for c in clip["channels"]:
        values, lanes = glb.values(clip["samplers"][c["sampler"]]["output"])
        rest[c["target"]["node"]][("translation", "rotation", "scale").index(c["target"]["path"])] = values[lanes:2 * lanes]
    place, turn = (0, 0, 0), (0, 0, 0, 1)
    for i in range(5):
        place = [a + b for a, b in zip(place, join_moves.turned(turn, rest[i][0]))]
        turn = join_moves.times(turn, rest[i][1])
    return place


def stance(raw, clip, t):
    """World place and turn of every joint of a clip at `t` seconds, by name."""
    glb = adopt_glb.Glb(raw)
    skeleton = join_moves.Skeleton(glb)
    rest = [list(row) for row in skeleton.rest]
    for c in clip["channels"]:
        sampler = clip["samplers"][c["sampler"]]
        clock, (values, lanes) = glb.values(sampler["input"])[0], glb.values(sampler["output"])
        k = max(sum(v <= t for v in clock) - 1, 0)
        n = min(k + 1, len(clock) - 1)
        part = min(max((t - clock[k]) / (clock[n] - clock[k]), 0), 1) if n > k else 0
        a, b = values[k * lanes:(k + 1) * lanes], values[n * lanes:(n + 1) * lanes]
        if lanes == 4 and sum(x * y for x, y in zip(a, b)) < 0:
            b = [-v for v in b]
        value = [x + (y - x) * part for x, y in zip(a, b)]
        rest[c["target"]["node"]][("translation", "rotation", "scale").index(c["target"]["path"])] = join_moves.unit(value) if lanes == 4 else value
    world = {}

    def at(i):
        if i not in world:
            place, turn, size = at(skeleton.parent[i]) if skeleton.parent[i] != -1 else ((0, 0, 0), (0, 0, 0, 1), 1)
            p, q, s = rest[i]
            world[i] = [a + size * b for a, b in zip(place, join_moves.turned(turn, p))], join_moves.times(turn, q), size * sum(s) / 3
        return world[i]
    joints = {j for skin in glb.list("skins") for j in skin["joints"]} or range(len(skeleton.nodes))
    return {join_moves.plain(skeleton.nodes[i]["name"]): at(i)[:2] for i in joints}


def apart(one, other):
    """The largest angle in degrees between the same joints of two stances, and the largest distance."""
    turns = [2 * degrees(acos(min(1, abs(sum(a * b for a, b in zip(join_moves.unit(one[k][1]), join_moves.unit(other[k][1]))))))) for k in one]
    return max(turns), max(sqrt(sum((a - b) ** 2 for a, b in zip(one[k][0], other[k][0]))) for k in one)


def clip_of(raw, name):
    return next(c for c in adopt_glb.Glb(raw).list("animations") if c["name"].split("|")[-1] == name)


@unittest.skipUnless(READER.is_file(), "Needs bin/character")
class Moves(unittest.TestCase):
    def test_a_lone_clip_without_a_name_is_called_like_its_file(self):
        raw = figure("Armature|Take 001|BaseLayer")
        out, notes = adopt_glb.adopt(raw, "Lone_Wolf_Walking")
        self.assertEqual(notes, ["The only clip had no name of its own and is now called Lone_Wolf_Walking, like its file."])
        self.assertEqual([inspect(raw)["states"][s]["clip"] for s in ("idle", "move")], ["Armature|Take 001|BaseLayer", None])
        self.assertEqual([inspect(out)["states"][s]["clip"] for s in ("idle", "move")], [None, "Lone_Wolf_Walking"])
        # A name that says something stays, and so do several clips.
        for clip in ("Armature|walking_man|baselayer", "Spin"):
            self.assertEqual(adopt_glb.adopt(figure(clip), "Lone_Wolf")[1], [])
        self.assertEqual(inspect(figure("Armature|walking_man|baselayer"))["states"]["move"]["clip"], "Armature|walking_man|baselayer")

    def test_movements_join_by_the_names_of_the_joints(self):
        hero, moves = figure("Walk"), figure("Wave", size=2.5, mesh=False, turn=1.1)
        out, notes = adopt_glb.adopt_moves(hero, moves, "greet")
        self.assertEqual(notes, ["Added 1 movement: Wave.",
                                 "The movement was made for a skeleton of another size, so distances are 0.4 times as long."])
        seen = inspect(out)
        self.assertEqual(seen["clips"], ["Walk", "Wave"])
        self.assertEqual([seen["states"][s]["clip"] for s in ("move", "cheer")], ["Walk", "Wave"])
        # Both clips bend every bone the same way, whatever the size and the twist of the other bones.
        for a, b in zip(head(out, "Walk"), head(out, "Wave")):
            self.assertAlmostEqual(a, b, places=5)
        self.assertGreater(head(out, "Wave")[2], .3)
        # The same name again takes the place of the first.
        again, notes = adopt_glb.adopt_moves(out, moves, "greet")
        self.assertIn("1 with the same name replaced.", notes)
        self.assertEqual(inspect(again)["clips"], ["Walk", "Wave"])

    def test_movements_exported_in_a_pose_fit_the_same_skeleton(self):
        hero, moves = figure("Walk"), adopt_glb.Glb(figure("Wave", mesh=False))
        # The nodes stand bent, and one joint has no key, so that its pose is only there.
        bend = (sin(.4), 0, 0, cos(.4))
        for node in moves.doc["nodes"][:4]:
            node["rotation"] = list(bend)
        moves.doc["nodes"][0]["translation"] = [0, .1, .2]
        gone = next(c for c in moves.doc["animations"][0]["channels"] if c["target"]["node"] == 2)
        moves.doc["animations"][0]["channels"].remove(gone)
        out, notes = adopt_glb.adopt_moves(hero, moves.pack(), "greet")
        self.assertEqual(notes, ["Added 1 movement: Wave."])
        clip = clip_of(out, "Wave")
        held = next(c for c in clip["channels"] if c["target"] == {"node": 2, "path": "rotation"})
        self.assertEqual([round(v, 5) for v in adopt_glb.Glb(out).values(clip["samplers"][held["sampler"]]["output"])[0]],
                         [round(v, 5) for v in bend * 2])
        clip["channels"].remove(held)
        for t in (0, .25, .5, 1):
            walk = clip_of(hero, "Walk")
            walk["channels"] = [c for c in walk["channels"] if c["target"]["node"] != 2]
            turn, place = apart(stance(hero, walk, t), stance(out, clip, t))
            self.assertLess(turn, .05)
            self.assertLess(place, 1e-4)

    def test_arms_and_legs_that_rest_differently_and_a_joint_more(self):
        same = walker("Stand")
        for title, more in (("other rest", {"arms": 45, "legs": 20}), ("a joint more", {"extra": True}), ("both", {"arms": 45, "legs": 20, "extra": True})):
            with self.subTest(title):
                moves = walker("Walk", size=2, **more)
                out, notes, _ = join_moves.join(same, moves)
                self.assertEqual("The bends of LowerBack, which this character does not have, went into the next joints." in notes, "extra" in more)
                self.assertEqual("Arms or legs rest at another angle in the two files. That is evened out." in notes, "arms" in more)
                self.assertFalse(any("Look at the arms" in note for note in notes))
                for t in (0, .5, .8, 1):
                    ours, theirs = stance(out, clip_of(out, "Walk"), t), stance(moves, clip_of(moves, "Walk"), t)
                    for a, b in (("spine", "neck"), *((f"{side}{a}", f"{side}{b}") for side in ("left", "right") for a, b in (("arm", "forearm"), ("forearm", "hand"), ("upleg", "leg"), ("leg", "foot")))):
                        ways = [[x - y for x, y in zip(one[b][0], one[a][0])] for one in (ours, theirs)]
                        self.assertLess(join_moves.angle(*ways), .1, (t, a))
                    # The feet are as far from the floor, for a leg of this length.
                    self.assertAlmostEqual(ours["leftfoot"][0][1], theirs["leftfoot"][0][1] / 2, places=3)
        # A clip that leaves an arm alone does not line up that arm.
        still = adopt_glb.Glb(walker("Walk", arms=45))
        names = [n["name"] for n in still.doc["nodes"]]
        channels = still.doc["animations"][0]["channels"]
        channels[:] = [c for c in channels if not names[c["target"]["node"]].endswith(("Arm", "Hand"))]
        out, notes, _ = join_moves.join(same, still.pack())
        self.assertEqual(notes, ["Added 1 movement: Walk."])
        self.assertLess(apart(stance(same, clip_of(same, "Stand"), 0), stance(out, clip_of(out, "Walk"), 0))[0], .1)

    @unittest.skipUnless(shutil.which("blender") and shutil.which("bwrap"), "Needs Blender and bubblewrap")
    def test_moves_that_blender_wrote_at_rest_and_in_a_pose_are_those_of_the_original(self):
        import character
        import intake
        original = character.make_character("humanoid")[0]
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            (home / "original.glb").write_bytes(original)
            adopt_glb.blender_script("""
import bpy, sys
home = sys.argv[-1]
for posed in (True, False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=home + "/original.glb")
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    if posed:
        bpy.ops.export_scene.gltf(filepath=home + "/still.glb", export_animations=False)
    else:
        for track in list(rig.animation_data.nla_tracks):
            rig.animation_data.nla_tracks.remove(track)
        rig.animation_data.action = None
        for bone in rig.pose.bones:
            bone.matrix_basis.identity()
    for o in list(bpy.data.objects):
        if o.type == "MESH":
            bpy.data.objects.remove(o)
    bpy.ops.export_scene.fbx(filepath=home + ("/posed.fbx" if posed else "/rest.fbx"), bake_anim_use_nla_strips=posed, add_leaf_bones=False)
""", folder, folder)
            still = adopt_glb.adopt((home / "still.glb").read_bytes())[0]
            for name in ("posed", "rest"):
                out, notes, added = join_moves.join(still, intake.convert(home, name + ".fbx", None, "--moves")[0], name)
                self.assertEqual(len(notes), 1, notes)      # Neither another size nor another pose.
                worst = [0, 0]
                for title in added:
                    mine, own = clip_of(out, title.split("|")[-1]), clip_of(original, title.split("|")[-1])
                    glb = adopt_glb.Glb(original)
                    clocks = [glb.values(s["input"])[0] for s in own["samplers"]]
                    first, last = min(c[0] for c in clocks), max(c[-1] for c in clocks)
                    # Blender writes 24 frames a second, and the first key becomes the start.
                    for frame in range(int((last - first) * 24) + 1):
                        worst = [max(a, b) for a, b in zip(worst, apart(stance(original, own, first + frame / 24), stance(out, mine, frame / 24)))]
                print(f"{name}: {len(added)} movements, at most {worst[0]:.2f} degrees and {worst[1] * 1000:.1f} mm from the original")
                self.assertLess(worst[0], 2)
                self.assertLess(worst[1], .01)

    def test_movements_that_fit_nobody_are_refused(self):
        moves = figure("Wave", mesh=False)
        with self.assertRaisesRegex(ValueError, r"only movements \(Wave\).*project_animation"):
            adopt_glb.adopt(moves)
        with self.assertRaisesRegex(ValueError, "no skeleton"):
            adopt_glb.adopt_moves(quad([]).replace(b'"materials"', b'"unused_ma"'), moves)
        with self.assertRaisesRegex(ValueError, r"Only 0 of the 4 joints.*It has no Hips"):
            adopt_glb.adopt_moves(figure().replace(b"mixamorig:", b"elsewhere_"), moves)
        with self.assertRaisesRegex(ValueError, "holds no movements"):
            adopt_glb.adopt_moves(figure(), quad([]).replace(b'"materials"', b'"unused_ma"'))


class Files(unittest.TestCase):
    def test_a_model_that_fits_comes_back_byte_for_byte(self):
        for path in sorted((ROOT / "models").glob("*.glb"))[:6] + [ROOT / "browser/skin/fox.glb"]:
            raw = path.read_bytes()
            self.assertEqual(adopt_glb.adopt(raw), (raw, []), path.name)

    def test_damaged_files_are_refused_with_a_reason(self):
        good = quad([])
        doc = adopt_glb.Glb(good).doc
        cases = [b"", good[:60], b"X" + good[1:], good[:-4]]
        for change in ({"bufferViews": 3, "images": [{"bufferView": 0}]}, {"images": [{"bufferView": 99}]}, {"images": [{"bufferView": -1}]}, {"images": [3]},
                       {"images": [{"bufferView": 0}], "bufferViews": [{"buffer": 0, "byteOffset": 9, "byteLength": 1 << 40}]},
                       {"textures": [{"extensions": {"EXT_texture_webp": {"source": 7}}}]}, {"textures": [{"extensions": 4}]}):
            cases.append(pack({**doc, **change}, bytes(200)))
        for raw in cases:
            with self.assertRaises(ValueError):
                adopt_glb.adopt(raw)
        with self.assertRaisesRegex(ValueError, "cut off"):
            adopt_glb.adopt(good[:-4])

    def test_views_that_share_bytes_cannot_make_a_huge_file(self):
        doc = {"asset": {"version": "2.0"}, "bufferViews": [{"buffer": 0, "byteLength": 1 << 20}] * 200,
               "textures": [{"extensions": {"EXT_texture_webp": {"source": 0}}}], "images": [{"bufferView": i} for i in range(200)]}
        with self.assertRaisesRegex(ValueError, "128 MiB"):
            adopt_glb.adopt(pack(doc, bytes(1 << 20)))

    def test_the_command_never_replaces_a_file(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / "a.glb", Path(folder) / "b.glb"
            source.write_bytes(quad([]))
            command = [sys.executable, "-I", "-B", ROOT / "tools/adopt_glb.py", source, target]
            first = subprocess.run(command, capture_output=True, text=True, timeout=60)
            said = json.loads(first.stdout)
            self.assertEqual((first.returncode, said["ok"], said["joined"], said["archive"], said["changed"][0]), (0, True, False, True, adopt_glb.origin(source.read_bytes())[1]))
            self.assertEqual(target.read_bytes(), source.read_bytes())
            again = subprocess.run(command, capture_output=True, text=True, timeout=60)
            self.assertEqual((again.returncode, json.loads(again.stdout)["ok"]), (1, False))


if __name__ == "__main__":
    unittest.main()
