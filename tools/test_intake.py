"""Files of other programs: what comes in, what is said about the rest, and that damaged files end in a sentence."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import adopt_glb  # noqa: E402
import intake  # noqa: E402
import intake_samples as samples  # noqa: E402
import pictures  # noqa: E402

READY = (ROOT / "bin/character").is_file() and (ROOT / "bin/picture").is_file()


@unittest.skipUnless(READY, "Needs bin/character and bin/picture")
class Case(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def put(self, name, data):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def open(self, name, data=None, **options):
        if data is not None:
            self.put(name, data)
        out, self.archive, self.note = intake.convert(self.home, name, **options)
        self.glb = adopt_glb.Glb(out)
        return out

    def refuse(self, name, data=None, **options):
        with self.assertRaises(ValueError) as caught:
            self.open(name, data, **options)
        said = str(caught.exception)
        self.assertRegex(said, r"^[A-Z0-9].*\.$")
        self.assertNotIn("Error)", said, "Unknown damage needs a sentence of its own")
        return said

    def inspect(self, out):
        path = self.home / "check.glb"
        path.write_bytes(out)
        return json.loads(subprocess.run([ROOT / "bin/character", "inspect", path], capture_output=True).stdout)

    def surface(self, glb=None):
        """Every triangle corner as (position, normal), and where the texture lies."""
        glb, out = glb or self.glb, []
        for mesh in glb.list("meshes"):
            for part in mesh["primitives"]:
                p, n, i = (glb.values(at)[0] for at in (part["attributes"]["POSITION"], part["attributes"]["NORMAL"], part["indices"]))
                out += [(tuple(round(v, 3) + 0 for v in p[k * 3:k * 3 + 3]), tuple(round(v, 3) + 0 for v in n[k * 3:k * 3 + 3])) for k in i]
        return out

    def assertBox(self, size=1):
        """The box of the samples stands upright, its faces look outwards and wind the right way."""
        rows = self.surface()
        self.assertEqual(len(rows), 36)
        self.assertEqual({(tuple(v * size for v in p), tuple(map(float, n))) for p, n in samples.corners_of()}, set(rows))
        for k in range(0, 36, 3):
            (a, n), (b, _), (c, _) = rows[k:k + 3]
            face = adopt_glb.cross([y - x for x, y in zip(a, b)], [y - x for x, y in zip(a, c)])
            self.assertGreater(sum(x * y for x, y in zip(face, n)), 0)


class Plain(Case):
    def test_obj_brings_its_materials_and_pictures(self):
        self.put("box.mtl", samples.MTL)
        self.put("textures/wood base.png", samples.png())
        self.put("textures/wood_normal.png", samples.png())
        self.open("box.obj", samples.obj())
        self.assertBox()
        wood, red = self.glb.doc["materials"]
        self.assertEqual((wood["name"], red["name"]), ("Wood", "Red Paint"))
        self.assertIn("normalTexture", wood)
        self.assertEqual(red["pbrMetallicRoughness"], {"roughnessFactor": .25, "metallicFactor": 1.0, "baseColorFactor": [1.0, 0.0, 0.0, 1.0]})
        self.assertAlmostEqual(wood["pbrMetallicRoughness"]["roughnessFactor"], .5)
        self.assertEqual(self.note["files"], 4)
        self.assertEqual(self.note["opened"]["materials"][0]["maps"], ["base colour", "normals"])
        with zipfile.ZipFile(io.BytesIO(self.archive)) as z:
            self.assertEqual(z.read("box.obj"), samples.obj())
            self.assertEqual(sorted(z.namelist()), ["box.mtl", "box.obj", "textures/wood base.png", "textures/wood_normal.png"])
        # The scale of the map in the MTL file moves into the coordinates.
        uv = self.glb.values(self.glb.doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"])[0]
        self.assertEqual((min(uv), max(uv)), (-1, 2))

    def test_what_is_missing_beside_an_obj_is_named(self):
        self.open("box.obj", samples.obj())
        self.assertRegex(" ".join(self.note["left_out"]), "materials: box.mtl is not beside")
        self.put("box.mtl", samples.MTL)
        self.open("box.obj")
        self.assertRegex(" ".join(self.note["left_out"]), r"2 pictures that the model names \(wood base.png, wood_normal.png\)")

    def test_odd_obj_files(self):
        self.open("a.obj", samples.obj("").replace(b"\n", b"\r\n") + b"l 1 2\nf 1 2\n")
        self.assertBox()
        self.assertIn("1 loose lines and points", " ".join(self.note["left_out"]))
        # Numbers from the end, long lines, no normals, an L with six corners, and colours in the points.
        self.open("b.obj", b"v 0 0 0 1 0 0\nv 2 0 0 1 0 0\nv 2 1 0 1 0 0\nv 1 1 0 0 0 1\nv 1 2 0 0 0 1\nv 0 2 0 0 0 1\nf -6 -5 -4 \\\n -3 -2 -1\n")
        rows = self.surface()
        area = sum(adopt_glb.cross([y - x for x, y in zip(rows[k][0], rows[k + 1][0])], [y - x for x, y in zip(rows[k][0], rows[k + 2][0])])[2] / 2 for k in range(0, len(rows), 3))
        self.assertAlmostEqual(area, 3)
        self.assertIn("Vertex colours are now a small picture.", self.note["changed"])
        self.assertIn("no faces", self.refuse("c.obj", b"v 0 0 0\nv 1 0 0\nv 0 1 0\n"))
        self.assertIn("Line 2", self.refuse("d.obj", b"v 0 0 0\nv 1 zero 0\nf 1 1 1\n"))
        self.assertIn("flat", self.refuse("e.obj", b"v 0 0 0\nv 1 0 0\nv 0 0 1\nf 1 2 3\n"))

    def test_maps_that_only_share_the_name(self):
        self.put("box_BaseColor.png", samples.png())
        self.put("box_Normal_DirectX.tga", samples.tga(samples.pixels(green=lambda x, y: 10)))
        self.put("box_Roughness.png", samples.png(samples.pixels(green=lambda x, y: 200)))
        self.put("other_BaseColor.png", samples.png())
        self.open("box.obj", samples.obj(""). replace(b"usemtl Wood", b"").replace(b"usemtl Red Paint", b""))
        self.assertIn("box_BaseColor.png, box_Normal_DirectX.tga, box_Roughness.png", " ".join(self.note["changed"]))
        image = self.glb.doc["images"][self.glb.doc["textures"][self.glb.doc["materials"][0]["normalTexture"]["index"]]["source"]]
        self.put("n.png", bytes(self.glb.view(image["bufferView"])))
        self.assertAlmostEqual(facts(self.home / "n.png")["mean"][1], 245 / 255, 2, "Green points the other way in DirectX")

    def test_stl(self):
        for name, data in (("a.stl", samples.stl()), ("b.stl", samples.stl(text=True))):
            self.open(name, data)
            self.assertBox()
        self.open("c.stl", samples.stl(colour=True))
        self.assertBox()
        self.assertEqual(len(self.glb.doc["images"]), 1)
        self.open("lying.stl", samples.stl(), up="y")
        self.assertIn(((0, -1, 0), (0, -1, 0)), self.surface())
        self.assertIn("names 12 triangles, and only 11", self.refuse("cut.stl", samples.stl()[:-4].replace(b"solid", b"thing")))
        self.open("cut2.stl", samples.stl(text=True)[:900])
        self.assertIn("stops in the middle", " ".join(self.note["left_out"]))

    def test_ply(self):
        for form in ("ascii", "binary_little_endian", "binary_big_endian"):
            self.open(form + ".ply", samples.ply(form))
            self.assertBox()
            self.assertEqual(len(self.glb.doc["images"]), 1)
            self.assertIn("cut off", self.refuse("cut.ply", samples.ply(form)[:-9]))
        cloud = samples.ply().replace(b"element face 6", b"element face 0")
        self.assertIn("points and no faces", self.refuse("cloud.ply", cloud[:cloud.rindex(b"4 0 1 5")]))
        self.assertIn("missing point", self.refuse("bad.ply", samples.ply().replace(b"4 0 1 5 4", b"4 0 1 5 9")))


def facts(path):
    return json.loads(subprocess.run([ROOT / "bin/picture", "facts", path], capture_output=True).stdout)


class Fbx(Case):
    def test_every_way_to_write_the_same_box(self):
        for options in (dict(), dict(version=7700), dict(text=True), dict(up=2), dict(up=2, text=True, version=7500)):
            with self.subTest(options):
                self.open("box.fbx", samples.fbx(**options))
                self.assertBox()
                self.assertEqual(self.note["opened"]["size_m"], [1, 1, 1])
                self.assertEqual([m["name"] for m in self.glb.doc["materials"]], ["Wood", "Paint"])
                self.assertEqual(self.glb.doc["materials"][1]["pbrMetallicRoughness"]["baseColorFactor"], [1, 0, 0, 1])
        self.open("metres.fbx", samples.fbx(unit=100.0))
        self.assertEqual(self.note["opened"]["size_m"], [100, 100, 100])

    def test_pictures_inside_and_beside(self):
        self.open("in.fbx", samples.fbx(picture=samples.png(), embedded=True))
        self.assertEqual(bytes(self.glb.view(self.glb.doc["images"][0]["bufferView"])), samples.png())
        self.assertEqual(self.note["files"], 1)
        self.open("out.fbx", samples.fbx(picture=samples.png()))
        self.assertIn("box_diffuse.png", " ".join(self.note["left_out"]))
        self.put("out.fbm/BOX_DIFFUSE.TGA", samples.tga())   # Converted since, and in capitals.
        self.open("out.fbx")
        self.assertEqual(self.note["files"], 2)
        said, = self.note["left_out"]
        self.assertTrue(said.startswith("No roughness in the file for Wood, Paint, set to 0.8."), said)

    def test_a_skeleton_with_clips_and_clips_alone(self):
        for options in (dict(), dict(up=2, text=True)):
            out = self.open("man.fbx", samples.fbx(skinned=True, clips=("Bend", "Nod"), **options))
            seen = self.inspect(out)
            self.assertEqual((seen["clips"], seen["joints"], seen["materials"]), (["Bend", "Nod"], 2, 1))   # The player keeps plain colours in the points.
            self.assertEqual(self.note["opened"]["size_m"], [1, 1, 1])
            path = self.put("man.glb", out)
            rest, bent = (json.loads(subprocess.run([ROOT / "bin/character", "rig", path, *when], capture_output=True).stdout) for when in ((), ("0", "60")))
            spine = [next(n for n in rig["nodes"] if n["name"] == "Spine") for rig in (rest, bent)]
            self.assertLess(max(abs(a - b) for a, b in zip(spine[0]["position"], spine[1]["position"])), 1e-5)
            # A quarter turn around the axis towards the viewer: what pointed right points up. With Z up, that axis points away.
            size = spine[1]["scale"][0]
            self.assertEqual([round(v / size, 3) + 0 for v in spine[1]["matrix"][:3]], [0, -1 if options else 1, 0])
            self.assertIn("only movements", self.refuse("moves.fbx", samples.fbx(mesh=False, clips=("Jump",), **options)))
            both, _, note = intake.convert(self.home, "moves.fbx", path, "--slot")
            self.assertTrue(note["joined"])
            self.assertEqual(self.inspect(both)["clips"], ["Bend", "Nod", "Jump"])

    def test_old_cut_and_random_files(self):
        self.assertIn("FBX Converter", self.refuse("old.fbx", samples.fbx(version=5800)))
        whole, text = samples.fbx(picture=samples.png(), embedded=True, skinned=True, clips=("A",)), samples.fbx(text=True)
        for size in (30, 200, 1200, len(whole) // 2, len(whole) - 400):
            self.refuse("cut.fbx", whole[:size])
        self.assertIn("cut off", self.refuse("cut.fbx", text[:len(text) // 2]))
        self.assertIn("no mesh", self.refuse("empty.fbx", samples.fbx(mesh=False)))

    def test_a_small_file_cannot_ask_for_much_memory(self):
        bomb = samples.fbx().replace(struct.pack("<III", 24, 1, 0)[:0] or b"\0nothing\0", b"")
        at = bomb.index(b"PolygonVertexIndex") + 18
        self.assertEqual(bomb[at:at + 1], b"i")
        bomb = bomb[:at + 1] + struct.pack("<I", 0x7fffffff) + bomb[at + 5:]
        self.assertIn("512 MiB", self.refuse("bomb.fbx", bomb))


class Imports(unittest.TestCase):
    """The servers import these modules as a part of tools, and the workers and Studio run them by themselves."""

    def test_every_module_loads_both_ways(self):
        names = sorted(p.stem for p in (ROOT / "tools").glob("*.py") if not p.stem.startswith("test_") and "import bpy" not in p.read_text())
        for path, before in ((ROOT, "tools."), (ROOT / "tools", "")):
            code = "import importlib, sys\nsys.path.insert(0, sys.argv[1])\nfor name in sys.argv[2:]:\n    try:\n        importlib.import_module(name)\n    except ImportError as error:\n        print(name, error)"
            run = subprocess.run([sys.executable, "-IB", "-c", code, path, *(before + name for name in names)], capture_output=True, text=True, timeout=60)
            self.assertEqual((run.stdout, run.returncode), ("", 0), run.stderr[-500:])

    def test_imports_inside_functions_have_both_forms(self):
        own = {p.stem for p in (ROOT / "tools").glob("*.py")}

        def loose(node, safe=False):
            for child in ast.iter_child_nodes(node):
                named = [a.name for a in child.names] if isinstance(child, ast.Import) else [child.module] if isinstance(child, ast.ImportFrom) and not child.level else []
                if not safe and own & set(named):
                    yield child.lineno
                yield from loose(child, safe or isinstance(child, ast.If) and "__package__" in ast.unparse(child.test))
        for path in (*sorted((ROOT / "tools").glob("intake*.py")), *(ROOT / "tools" / f"{name}.py" for name in ("adopt_glb", "origins", "pictures", "sounds", "sound_tools", "font_tools", "map_tools", "word_tools"))):
            self.assertEqual(list(loose(ast.parse(path.read_text()))), [], path.name)


class Pictures(Case):
    def test_every_kind_of_picture_gives_the_same_pixels(self):
        want = samples.pixels()
        shop = pictures.Shop(self.home, ROOT / "bin/picture")
        for name, data in {"tga": samples.tga(), "tga packed": samples.tga(packed=True), "tga from the top": samples.tga(top=True), "bmp": samples.bmp(), "psd": samples.psd(),
                           "dds": samples.dds(), "ktx2": samples.ktx2(), "ktx2 packed": samples.ktx2(packed=True), "png": samples.png(),
                           **{f"exr {k}": samples.exr(packing=k) for k in range(4)}}.items():
            with self.subTest(name):
                out, mime, seen = shop.ready(data, name, colour=False)
                self.assertEqual((seen["width"], seen["height"], mime), (8, 8, "image/png"))
                self.assertEqual(unpacked(out), [p[:3] for p in want[2]])
        for form in ("DXT1", "DXT5", "ATI2"):
            path, seen = shop.put(samples.dds(samples.pixels(red=lambda x, y: 255, green=lambda x, y: 0, blue=lambda x, y: 0), form=form))
            self.assertAlmostEqual(seen["mean"][0], 1, 2)
        self.assertEqual(shop.put(samples.hdr())[1]["kind"], "hdr")
        out = shop.ready(samples.WEBP)[0]
        self.assertEqual(unpacked(out), [(255, 0, 0)] * 32 + [(0, 0, 255)] * 32)
        self.assertEqual(shop.ready(samples.JPEG)[0], samples.JPEG)

    def test_a_picture_of_8192_pixels_shrinks(self):
        head = struct.pack(">IIBBBBB", 8192, 8192, 1, 0, 0, 0, 0)
        big = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + head + struct.pack(">I", zlib.crc32(b"IHDR" + head))
        rows = zlib.compress((b"\0" + b"\xff" * 512 + b"\0" * 512) * 8192)
        big += struct.pack(">I", len(rows)) + b"IDAT" + rows + struct.pack(">I", zlib.crc32(b"IDAT" + rows)) + struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
        import test_adopt_glb
        raw = test_adopt_glb.quad([("image/png", big)] * 3)
        for out, notes in (adopt_glb.adopt(raw), (self.open("a.glb", raw), self.note["changed"])):
            self.assertRegex(" ".join(notes), "4096")
            glb = adopt_glb.Glb(out)
            self.assertEqual(adopt_glb.plain_facts(glb.view(glb.doc["images"][0]["bufferView"]))[:2], (4096, 4096))
            self.assertTrue(self.inspect(out)["ok"])

    def test_large_photos_become_jpeg_and_keep_their_colours(self):
        import os
        noise = os.urandom(3 * 1200 * 1200)
        soft = bytearray()
        for y in range(1200):
            soft += bytes([0]) + bytes((v >> 4) + 40 * k + y // 12 for x in range(1200) for k, v in enumerate(noise[3 * (y * 1200 + x):3 * (y * 1200 + x) + 3]))
        shop = pictures.Shop(self.home, ROOT / "bin/picture")
        with unittest.mock.patch.object(pictures, "PHOTO", 1000):
            rows = shop.put(pictures.png(1200, 1200, 3, bytes(soft)))
            out = shop.bake([f"{rows[0]}:{k}:+" for k in range(3)])
        self.assertEqual(out[:3], b"\xff\xd8\xff")
        for a, b in zip(rows[1]["mean"], shop.put(out)[1]["mean"]):
            self.assertAlmostEqual(a, b, 2)
        by_ffmpeg = subprocess.run(["ffmpeg", "-v", "error", "-i", self.put("a.jpg", out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True) if shutil.which("ffmpeg") else None
        if by_ffmpeg:
            self.assertEqual((by_ffmpeg.stderr, len(by_ffmpeg.stdout)), (b"", 3 * 1200 * 1200))
            plain = b"".join(bytes(soft[y * 3601 + 1:(y + 1) * 3601]) for y in range(1200))
            self.assertLess(sum(abs(a - b) for a, b in zip(plain[::97], by_ffmpeg.stdout[::97])) / len(plain[::97]), 4)

    def test_damaged_pictures_say_so(self):
        shop = pictures.Shop(self.home, ROOT / "bin/picture")
        for name, data in {"png": samples.png()[:-20], "jpg": samples.JPEG[:-40], "tga": samples.tga()[:60], "dds": samples.dds()[:200], "exr": samples.exr()[:-20], "ktx2": samples.ktx2()[:200],
                           "psd": samples.psd()[:30], "webp": samples.WEBP[:-10], "bmp": samples.bmp()[:-9], "bc6h": samples.dds(form="ATI2")[:84] + b"DX10" + samples.dds()[88:128] + struct.pack("<5I", 95, 3, 0, 1, 0) + b"\0" * 64,
                           "wide": samples.ktx2()[:20] + struct.pack("<II", 70000, 70000) + samples.ktx2()[28:], "text": b"<html>not a picture at all</html>"}.items():
            with self.subTest(name), self.assertRaises(ValueError) as caught:
                shop.put(data, name)
            self.assertRegex(str(caught.exception), r"\.$")

    def test_names_of_maps(self):
        for name, want in {"rusty_iron_BaseColor.png": ("rusty_iron", "base", False), "Bark_nor_dx_2k.exr": ("bark", "normal", True), "Metal049A_2K_NormalGL.jpg": ("metal049a_2k", "normal", False),
                           "T_Rock_N.tga": ("t_rock", "normal", False), "T_Rock_ORM.tga": ("t_rock", "orm", False), "RustedIronBaseColor.png": ("rustediron", "base", False),
                           "wood.png": ("wood", None, False), "body_ambient_occlusion.png": ("body", "ao", False), "Wall_metallicRoughness.png": ("wall", "gltf", False)}.items():
            self.assertEqual(pictures.role(name), want, name)
        names = ["Bark_diff_2k.jpg", "Bark_nor_dx_2k.png", "Bark_nor_gl_2k.png", "Bark_rough_2k.png", "Moss_diff_2k.jpg", "Bark_disp_2k.png"]
        found, directx = pictures.family(names, "Bark_diff_2k.jpg")
        self.assertEqual(found, {"base": names[0], "normal": names[2], "rough": names[3], "height": names[5]})
        self.assertFalse(directx)


def unpacked(png):
    """RGB of a small PNG with all filters, by the reader of the players."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.png"
        path.write_bytes(png)
        rows = Path(folder) / "rows"
        said = json.loads(subprocess.run([ROOT / "bin/picture", "bake", rows, "map", "4096", *(f"{path}:{k}:+" for k in range(3))], capture_output=True).stdout)
        raw, wide, out = rows.read_bytes(), said["width"] * 3, []
        above = bytes(wide)
        for y in range(said["height"]):
            kind, line = raw[y * (wide + 1)], bytearray(raw[y * (wide + 1) + 1:(y + 1) * (wide + 1)])
            for i in range(wide):
                a, b, c = line[i - 3] if i > 2 else 0, above[i], above[i - 3] if i > 2 else 0
                p = a + b - c
                line[i] = line[i] + (0, a, b, (a + b) // 2, min((a, b, c), key=lambda v: abs(p - v)))[kind] & 255
            above = line
            out += [tuple(line[k:k + 3]) for k in range(0, wide, 3)]
        return out


class Other(Case):
    def test_content_decides_and_not_the_name(self):
        self.open("box.obj", samples.stl())
        self.assertEqual(self.note["opened"]["format"], "STL")
        self.open("model.dat", samples.fbx())
        self.assertBox()
        for name, data, word in (("a.fbx", b"<!DOCTYPE html><html>Sign in</html>", "web page"), ("a.glb", b"version https://git-lfs.github.com/spec/v1\noid sha256:1\n", "Git LFS"),
                                 ("a.max", b"\xd0\xcf\x11\xe0" + b"\0" * 80, "MAX"), ("a.xyz", b"\1\2\3\4" * 9, "does not know"), ("A.svg", b"<svg></svg>", "SVG"), ("a.mtl", samples.MTL, "OBJ")):
            self.assertIn(word, self.refuse(name, data))

    def test_archives(self):
        def packed(**files):
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
                for name, raw in files.items():
                    z.writestr(name.replace("__", "/"), raw)
            return data.getvalue()
        archive = packed(**{"source__box.obj": samples.obj(), "source__box.mtl": samples.MTL, "textures__wood base.png": samples.png(), "textures__wood_normal.png": samples.png(), "source__small.stl": samples.stl()})
        self.open("box.zip", archive)
        self.assertBox()
        self.assertEqual(self.note["left_out"], [])
        self.assertIn("It also holds source/small.stl", self.note["changed"][0])
        with zipfile.ZipFile(io.BytesIO(self.archive)) as z:
            self.assertEqual(z.read("box.zip"), archive)
        self.open("box.zip", inside="small.stl")
        self.assertEqual(self.note["opened"]["format"], "STL")
        self.assertIn("It has source/box.obj", self.refuse("box.zip", inside="nothing.fbx"))
        self.assertIn("no model", self.refuse("none.zip", packed(readme=b"Hello")))
        self.assertIn("cut off", self.refuse("cut.zip", archive[:-60]))
        self.assertIn("damaged", self.refuse("bad.zip", archive[:60] + b"\0" * 30 + archive[90:]))

    def test_gltf_with_occlusion_of_its_own_and_other_pictures(self):
        import test_adopt_glb
        png = samples.png(samples.pixels(red=lambda x, y: 100))
        glb = adopt_glb.Glb(test_adopt_glb.quad([("image/png", png)] * 3))
        glb.doc["images"].append({"mimeType": "image/x-tga", "bufferView": glb.add_view(samples.tga())})
        glb.doc["textures"].append({"source": 3})
        glb.doc["materials"][0]["occlusionTexture"] = {"index": 3, "strength": .5}
        raw = glb.pack()
        self.assertIn("ambient occlusion", " ".join(adopt_glb.adopt(raw)[1]))
        self.open("a.glb", raw)
        own = self.glb.doc["materials"][0]
        self.assertEqual(own["occlusionTexture"], {"index": own["pbrMetallicRoughness"]["metallicRoughnessTexture"]["index"], "strength": .5})
        self.assertIn("Ambient occlusion now shares", " ".join(self.note["changed"]))
        test_adopt_glb.separate(self.home, "Sail")
        self.open("Sail.gltf")
        self.assertEqual(self.note["files"], 2)
        (self.home / "Sail.bin").unlink()
        self.assertIn("Missing file Sail.bin", self.refuse("Sail.gltf"))

    def test_a_model_of_hundreds_of_pieces(self):
        """Programs write a node for every stone. The readers of the players take 64."""
        glb = adopt_glb.Glb(self.open("box.stl", samples.stl()))
        glb.doc["materials"] = [{"name": str(k), "pbrMetallicRoughness": {"baseColorFactor": [k / 39, 0, 0, 1], "metallicFactor": k % 2}} for k in range(40)]
        part = glb.doc["meshes"][0]["primitives"][0]
        glb.doc["meshes"] = [{"primitives": [{**part, "material": k}]} for k in range(40)]
        glb.doc["nodes"] = [{"mesh": k % 40, "translation": [k, 0, 0], "scale": [1, -1 if k % 2 else 1, 1]} for k in range(300)] + [{"name": "collision_box", "mesh": 0}]
        glb.doc["scenes"] = [{"nodes": list(range(301))}]
        out = self.open("many.glb", glb.pack())
        self.assertEqual(self.inspect(out)["triangles"], 3600)
        self.assertIn("300 parts are now one mesh", self.note["changed"][0])
        self.assertEqual(self.note["opened"]["size_m"], [300, 2, 1])
        self.assertEqual(self.glb.doc["nodes"][1]["name"], "collision_box")
        self.assertEqual(len(self.glb.doc["meshes"][0]["primitives"]), 2, "Metal and the rest")

    def test_random_damage_never_ends_in_a_crash(self):
        dice = random.Random(7)
        for name, data in {"a.obj": samples.obj(""), "a.stl": samples.stl(), "a.ply": samples.ply("binary_little_endian"), "a.fbx": samples.fbx(skinned=True, clips=("A",)),
                           "b.fbx": samples.fbx(text=True, skinned=True, clips=("A",))}.items():
            for turn in range(6):
                raw = bytearray(data)
                for _ in range(1 + turn * 3):
                    raw[dice.randrange(40, len(raw))] = dice.randrange(256)
                self.put(name, raw)
                try:
                    intake.convert(self.home, name)
                except ValueError as error:
                    self.assertNotIn("does not know (", str(error), f"{name}, turn {turn}")

    @unittest.skipUnless(shutil.which("blender") and shutil.which("bwrap"), "Needs Blender and bubblewrap")
    def test_a_blender_file_opens_without_its_scripts(self):
        samples.blender_files(self.home)
        ready = intake.blender_check()
        self.assertEqual((ready["ok"], ready["network"], ready["scripts"]), (True, False, False))
        self.assertRegex(ready["blender"], r"^\d+\.\d+\.\d+$")
        self.assertTrue(all(intake.LIBRARY.fullmatch(lib) for lib in ready["extra_libraries"]))
        self.open("cube.blend")
        self.assertEqual(self.note["opened"]["format"], "Blender")
        self.assertEqual(self.note["opened"]["size_m"], [1.0] * 3, "Startup text would add a nine-metre box")
        rig = self.inspect(self.open("swing.blend"))
        self.assertEqual((rig["triangles"], rig["joints"], rig["clips"]), (12, 1, ["Idle"]))
        self.assertEqual(len(self.glb.list("images")), 1)
        motion, = self.glb.list("animations")
        rotation, = [channel for channel in motion["channels"] if channel["target"]["path"] == "rotation"]
        keys = self.glb.values(motion["samplers"][rotation["sampler"]]["output"])[0]
        self.assertGreater(max(keys[::4]) - min(keys[::4]), .1)
        with zipfile.ZipFile(io.BytesIO(self.archive)) as kept:
            self.assertEqual(kept.read("swing.blend"), (self.home / "swing.blend").read_bytes())

    @unittest.skipUnless(shutil.which("blender") and shutil.which("bwrap"), "Needs Blender and bubblewrap")
    def test_blender_usd_units_and_up_axis(self):
        self.open("stone.usda", b"""#usda 1.0
(
    metersPerUnit = 0.01
    upAxis = "Z"
)
def Mesh "Stone" {
    point3f[] points = [(0,0,0), (100,0,0), (0,200,0), (0,0,300)]
    int[] faceVertexCounts = [3,3,3,3]
    int[] faceVertexIndices = [0,2,1, 0,1,3, 0,3,2, 1,2,3]
    uniform token subdivisionScheme = "none"
}
""")
        self.assertEqual(self.note["opened"]["format"], "USD")
        self.assertEqual(self.note["opened"]["size_m"], [1., 3., 2.])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux loader and file descriptors")
    def test_blender_refuses_links_pipes_and_large_files_before_startup(self):
        with unittest.mock.patch.object(intake, "export_by_blender") as converter:
            source = self.put("real.blend", b"BLENDER")
            (self.home / "linked.blend").symlink_to(source)
            os.mkfifo(self.home / "pipe.blend")
            (self.home / "alias").symlink_to(self.home)
            for name in ("linked.blend", "alias/real.blend", "pipe.blend", "../real.blend", str(source)):
                self.refuse(name)
            with source.open("ab") as f:
                f.truncate(intake.intake_files.ONE + 1)
            self.assertIn("134,217,728", self.refuse("real.blend"))
            converter.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("linux") and Path("/usr/bin/true").is_file(), "Linux loader")
    def test_blender_missing_library_is_named_without_mounting_the_import(self):
        # A user namespace can map root to 65534. Model only the converter's owner.
        program = Path("/usr/bin/true").resolve()
        info = unittest.mock.Mock(st_uid=0)
        real_stat = Path.stat

        def stat(path, **options):
            return info if path == program else real_stat(path, **options)

        def missing(cmd, **args):
            self.assertEqual(cmd[-2:], [str(program), "--version"])
            self.assertNotIn("/files", cmd)
            self.assertNotIn("/opt", cmd)
            args["stdout"].write(b"\tlibRigMissing.so.7 => not found\n")
            return subprocess.CompletedProcess(cmd, 0)

        with unittest.mock.patch.object(intake.shutil, "which", return_value=str(program)), \
             unittest.mock.patch.object(Path, "stat", stat), \
             unittest.mock.patch.object(intake, "library_cache", return_value={}) as cache, \
             unittest.mock.patch.object(intake.subprocess, "run", side_effect=missing) as probe:
            self.assertIn("libRigMissing.so.7", self.refuse("file.blend", b"BLENDER"))
            probe.assert_called_once()
            self.assertIn("LD_TRACE_LOADED_OBJECTS=1", probe.call_args.args[0])
            cache.assert_called_once_with()

            # The same output from a non-root binary must never select libraries.
            info.st_uid = 65534
            probe.reset_mock()
            cache.reset_mock()
            with tempfile.TemporaryDirectory() as work:
                self.assertEqual(intake.blender_runtime(work, "blend"), (str(program), [], []))
            probe.assert_called_once()
            self.assertNotIn("LD_TRACE_LOADED_OBJECTS", " ".join(map(str, probe.call_args.args[0])))
            cache.assert_not_called()
        self.assertIsNone(intake.trusted_library(self.put("libRigMissing.so.7", b"elf"), "libRigMissing.so.7"))
        self.assertIsNone(intake.trusted_library(Path("/opt/etc/config"), "../config"))

    def test_source_header_without_directory_descriptors(self):
        self.put("Folder/box.stl", samples.stl())
        with unittest.mock.patch.object(os, "supports_dir_fd", set()):
            with intake.intake_files.open_source(self.home, "Folder/box.stl") as (f, size):
                self.assertEqual((f.read(), size), (samples.stl(), len(samples.stl())))
            with self.assertRaises(ValueError):
                with intake.intake_files.open_source(self.home, "Folder/../box.stl"):
                    self.fail("The file must stay under its import folder")

    def test_blender_timeout_or_mid_conversion_change_returns_no_result(self):
        source = self.put("rig.blend", b"BLENDER")
        with unittest.mock.patch.object(intake, "blender_runtime", return_value=("/usr/bin/blender", [], [])), \
             unittest.mock.patch.object(intake.subprocess, "run", side_effect=subprocess.TimeoutExpired("blender", 180)):
            self.assertIn("three minutes", self.refuse(source.name))
        def resave(folder, files, name, form):
            source.write_bytes(samples.stl())
        with unittest.mock.patch.object(intake, "export_by_blender", resave):
            self.assertIn("changed during import", self.refuse(source.name))


class Maps(Case):
    """Pictures as files of their own go onto a model of the project."""

    def setUp(self):
        super().setUp()
        flat = lambda x, y: 100
        self.put("Bark_BaseColor.tga", samples.tga())
        self.put("Bark_Normal_DX.png", samples.png(samples.pixels(green=lambda x, y: 10)))
        self.put("Bark_Roughness.png", samples.png(samples.pixels(red=flat, green=flat, blue=flat)))
        self.put("Bark_Height.png", samples.png())
        self.put("Moss_BaseColor.png", samples.png())

    def base(self, raw):
        return self.put("base.glb", raw)

    def picture(self, info):
        return bytes(self.glb.view(self.glb.doc["images"][self.glb.doc["textures"][info["index"]]["source"]]["bufferView"]))

    def test_a_picture_with_any_name_is_a_board(self):
        for name in ("Sign.png", "Photo 12.png", "Glow.png"):
            self.put(name, samples.png())
            self.open(name)
            self.assertEqual((self.note["opened"]["maps"], self.note["opened"]["size_m"][1]), ({"base colour": name}, 1))
        self.put("Noise.png", b"\x89PNG\r\n\x1a\n" + bytes(500))
        with self.assertRaisesRegex(ValueError, "Noise.png: "):
            self.open("Noise.png")

    def test_a_zip_with_paths_out_of_it(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as pack:
            pack.writestr("../../escape.obj", samples.obj())
        said = self.refuse("a.zip", out.getvalue())
        self.assertIn("../../escape.obj leads out of the archive", said)
        with zipfile.ZipFile(out, "a") as pack:
            pack.writestr("box.stl", samples.stl())
        self.open("a.zip", out.getvalue())
        self.assertIn("lead out of it were not opened: 1", " ".join(self.note["changed"]))

    def test_a_file_that_says_nothing_of_roughness_comes_in_dull(self):
        mtl = b"newmtl Wood\nKd 1 1 1\nmap_Kd wood.png\n"
        self.put("wood.png", samples.png())
        self.put("box.mtl", mtl)
        self.open("box.obj", samples.obj())
        self.assertIn("No roughness in the file for Wood, set to 0.8.", " ".join(self.note["left_out"]))
        self.assertAlmostEqual(self.glb.doc["materials"][0]["pbrMetallicRoughness"]["roughnessFactor"], .8)
        self.put("box.mtl", mtl + b"Pr 0.25\n")
        self.open("box.obj", samples.obj())
        self.assertNotIn("No roughness", " ".join(self.note["left_out"]))

    def test_a_zip_that_shows_the_model_inside(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as pack:
            pack.writestr("a/box.fbx", samples.fbx())
        self.assertEqual(intake.sniff(out.getvalue()[:4096], "a.zip", 9999), ("archive", "zip"))
        self.put("a.zip", out.getvalue())
        self.open("a.zip")
        self.assertEqual(self.note["opened"]["format"], "FBX 7.4")

    def test_a_set_of_maps_onto_a_model_without_coordinates(self):
        onto = self.base(self.open("box.stl", samples.stl()))
        out = self.open("Bark_BaseColor.tga", onto=onto, join="--slot", repeat=2)
        self.assertBox()
        own, = self.glb.doc["materials"]
        self.assertEqual(self.note["opened"]["maps"], {"base colour": "Bark_BaseColor.tga", "normals": "Bark_Normal_DX.png", "roughness": "Bark_Roughness.png"})
        self.assertEqual(unpacked(self.picture(own["pbrMetallicRoughness"]["baseColorTexture"])), [p[:3] for p in samples.pixels()[2]])
        self.assertEqual({p[1] for p in unpacked(self.picture(own["normalTexture"]))}, {245})
        self.assertEqual(set(unpacked(self.picture(own["pbrMetallicRoughness"]["metallicRoughnessTexture"]))), {(255, 100, 0)})
        uv = self.glb.values(self.glb.doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"])[0]
        self.assertEqual(max(uv) - min(uv), 4, "Twice in one metre, in both directions of each axis")
        self.assertIn("Bark_Height.png", self.note["left_out"][0])
        self.assertTrue(self.note["joined"] and self.inspect(out)["ok"])
        self.open("Bark_BaseColor.tga", onto=onto, join="--slot", normal="opengl")
        self.assertEqual({p[1] for p in unpacked(self.picture(self.glb.doc["materials"][0]["normalTexture"]))}, {10})

    def test_one_material_of_several(self):
        onto = self.base(self.open("box.fbx", samples.fbx(skinned=True, clips=("A",))))
        out = self.open("Moss_BaseColor.png", onto=onto, join="--slot", material="paint")
        wood, paint = self.glb.doc["materials"]
        self.assertNotIn("baseColorTexture", wood["pbrMetallicRoughness"])
        self.assertEqual(self.picture(paint["pbrMetallicRoughness"]["baseColorTexture"]), samples.png())
        self.assertEqual(self.inspect(out)["clips"], ["A"])
        self.assertIn("It has Wood, Paint.", self.refuse("Moss_BaseColor.png", onto=onto, join="--slot", material="Glass"))
        self.open("Moss_BaseColor.png", onto=onto, join="--slot")
        self.assertIn("all 2 materials: Wood, Paint", self.note["changed"][0])

    def test_a_picture_alone_is_a_board_and_a_zip_of_maps_works(self):
        out = self.open("Moss_BaseColor.png", b"\x89PNG" + samples.png((8, 4, samples.pixels(8, 4)[2]))[4:])
        self.assertEqual(self.note["opened"]["size_m"], [2, 1, 0])
        self.assertEqual(self.inspect(out)["triangles"], 4)
        self.assertIn("Name the model", self.refuse("Bark_Roughness.png", samples.png()) if not (self.home / "Bark_BaseColor.tga").unlink() else "")
        self.assertIn("do not use these", self.refuse("Rock_Height.png", samples.png()))
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            for name in ("Tile_NormalGL.png", "Tile_Color.png", "Tile_Displacement.png"):
                z.writestr("Tile/" + name, samples.png())
        onto = self.base(self.open("box.obj", samples.obj("")))
        self.open("Tile_2K.zip", data.getvalue(), onto=onto, join="--slot")
        self.assertEqual(set(self.note["opened"]["maps"]), {"base colour", "normals"})
        self.assertIn("normal belongs to pictures", self.refuse("box.obj", normal="directx"))


class Origin(Case):
    def test_every_import_says_where_the_file_had_the_model(self):
        """The players put the middle of the foot on a place. A path network moved by metres because nobody said so."""
        moved = b"\n".join(b"v %g %g %g" % (float(r[1]) + 10, float(r[2]) * 2 + 1, float(r[3]) - 5) if r[:1] == [b"v"] else b" ".join(r)
                            for r in (line.split() for line in samples.obj("").splitlines()))
        self.open("path.obj", moved)
        self.assertEqual(self.note["origin"], {"x": 10.5, "y": 1, "z": -4.5, "height": 2})
        said = [n for n in self.note["changed"] if "foot" in n]
        self.assertEqual(said, ["The model now stands on the middle of its foot. In the file that point is x 10.5, y 1, z -4.5 units away from the origin. "
                                "At height 2, add 10.5 to x and -4.5 to z of a placement to have it where the file had it. Another height scales these numbers."])
        # The same for a GLB with a turned node, through the command that Studio uses.
        glb = adopt_glb.Glb(self.open("a.stl", samples.stl()))
        glb.doc["nodes"][0].update(translation=[3, 0, 0], rotation=[0, .3826834, 0, .9238795])
        fields, text = adopt_glb.origin(glb.pack())
        self.assertAlmostEqual(fields["x"], 3 + .5 ** .5, 3)
        self.assertNotIn("about", text)
        source, target = self.put("turned.glb", glb.pack()), self.home / "out.glb"
        run = subprocess.run([sys.executable, ROOT / "tools/adopt_glb.py", source, target], capture_output=True)
        self.assertIn(text, json.loads(run.stdout)["changed"])
        glb.doc["nodes"][0].update(translation=[-.52, .01, -.5], rotation=[0, 0, 0, 1])
        self.assertIsNone(adopt_glb.origin(glb.pack()), "Nobody wants to read about two centimetres")
        self.open("man.fbx", samples.fbx(skinned=True, clips=("A",)))
        self.assertEqual(self.note["origin"], {"x": .5, "y": 0, "z": .5, "height": 1})
        self.assertIn("about x 0.5", " ".join(self.note["changed"]))


class Command(Case):
    def test_the_command_keeps_the_original_and_never_replaces(self):
        source = self.put("box.fbx", samples.fbx())
        target = self.home / "box.glb"
        run = subprocess.run([sys.executable, ROOT / "tools/intake.py", source, target], capture_output=True)
        self.assertTrue(json.loads(run.stdout)["ok"])
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), json.loads(run.stdout)["sha256"])
        self.assertTrue(Path(str(target) + ".source.zip").is_file())
        run = subprocess.run([sys.executable, ROOT / "tools/intake.py", source, target], capture_output=True)
        self.assertEqual((run.returncode, json.loads(run.stdout)["ok"]), (1, False))


if __name__ == "__main__":
    unittest.main()
