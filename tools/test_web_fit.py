"""The pictures and models of a browser export: python3 -I -B tools/test_web_fit.py -v

Every written picture is read back by stb (bin/picture) and, where it is installed, by the libjpeg of Pillow."""
import io
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pictures
import web_fit
try:
    from PIL import Image
except ImportError:
    Image = None
TOOL = ROOT / "bin/picture"


def paint(wide, high, ink):
    """RGBA rows of a function of the place."""
    return b"".join(bytes(max(0, min(255, round(v))) for v in ink(x, y)) for y in range(high) for x in range(wide))


def file(wide, high, pixels, lanes=4):
    if lanes == 3:
        pixels = b"".join(pixels[i:i + 3] for i in range(0, len(pixels), 4))
    step = wide * lanes
    return pictures.png(wide, high, lanes, b"".join(b"\0" + pixels[y * step:y * step + step] for y in range(high)))


def bark(x, y):
    return (120 + 60 * math.sin(x / 9 + y / 31) + (x * 7 + y * 13) % 11, 90 + 50 * math.sin(y / 7), 60 + 30 * math.cos((x + y) / 13), 255)


def bump(x, y):
    a, b = .6 * math.sin(x / 11), .6 * math.cos(y / 17)
    n = math.sqrt(1 + a * a + b * b)
    return (127.5 + 127.5 * a / n, 127.5 + 127.5 * b / n, 127.5 + 127.5 / n, 255)


def leaf(x, y):
    return (70 + x % 19, 140 + y % 23, 40, 255 if (x // 16 + y // 16) % 2 else 0)


def plain(rows, wide, lanes):
    """The pixels of PNG rows, by the five filters of the standard."""
    step, out, before = wide * lanes, bytearray(), bytes(wide * lanes)
    for at in range(0, len(rows), step + 1):
        way, line = rows[at], bytearray(rows[at + 1:at + 1 + step])
        for i in range(step):
            a, b, c = line[i - lanes] if i >= lanes else 0, before[i], before[i - lanes] if i >= lanes else 0
            p = a + b - c
            near = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            line[i] = line[i] + (0, a, b, (a + b) // 2, near)[way] & 255
        out += line
        before = line
    return bytes(out)


def off(a, b, lanes):
    """(PSNR, largest difference) of two pictures, RGB only. a has four channels."""
    gaps = [abs(a[i * 4 + k] - b[i * lanes + k]) for i in range(len(a) // 4) for k in range(3)]
    return 10 * math.log10(65025 / max(1e-9, sum(v * v for v in gaps) / len(gaps))), max(gaps)


def model(images, metres=1.0, count=4, wide=True, extra=False):
    """A square of so many metres with its pictures as colour, normal and surface map."""
    views, data, accessors = [], bytearray(), []

    def add(raw):
        data.extend(b"\0" * (-len(data) % 4))
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw)})
        data.extend(raw)
        return len(views) - 1

    def numbers(kind, component, form, values, **more):
        accessors.append({"bufferView": add(struct.pack(f"<{len(values)}{form}", *values)), "componentType": component, "type": kind,
                          "count": len(values) // web_fit.LANES[kind], **more})
        return len(accessors) - 1
    s = metres
    corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
    attributes = {"POSITION": numbers("VEC3", 5126, "f", [v for x, y in corners for v in (x * s, y * s, 0)], min=[0, 0, 0], max=[s, s, 0]),
                  "NORMAL": numbers("VEC3", 5126, "f", [0, 0, 1] * 4), "TEXCOORD_0": numbers("VEC2", 5126, "f", [float(v) for c in corners for v in c])}
    if extra:
        attributes["TEXCOORD_1"] = numbers("VEC2", 5126, "f", [.5] * 8)
        attributes["COLOR_0"] = numbers("VEC4", 5126, "f", [1.0] * 16)
    index = numbers("SCALAR", 5125 if wide else 5123, "I" if wide else "H", [0, 1, 2, 0, 2, 3])
    material = {"pbrMetallicRoughness": {}}
    places = {"colour": (material["pbrMetallicRoughness"], "baseColorTexture"), "normal": (material, "normalTexture"),
              "map": (material["pbrMetallicRoughness"], "metallicRoughnessTexture")}
    pics = []
    for n, (kind, raw) in enumerate(images.items()):
        holder, key = places[kind]
        holder[key] = {"index": n}
        pics.append({"mimeType": pictures.mime(raw), "bufferView": add(raw)})
    data.extend(b"\0" * (-len(data) % 4))
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
           "meshes": [{"primitives": [{"attributes": attributes, "indices": index, "material": 0}]}], "materials": [material], "images": pics,
           "textures": [{"source": n} for n in range(len(pics))], "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(data)}]}
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    return struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + len(data), len(text), b"JSON") + text + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)


def row(slot, raw, **more):
    return {"slot": slot, "name": f"models/thing{slot}.glb", "raw": raw, "metres": 1, "hero": False, "scene": True, **more}


def inside(raw):
    """The pictures of a GLB, in the order of its images."""
    size, = struct.unpack_from("<I", raw, 12)
    doc, data = json.loads(raw[20:20 + size]), raw[28 + size:]
    return doc, [data[v["byteOffset"]:v["byteOffset"] + v["byteLength"]] for v in (doc["bufferViews"][i["bufferView"]] for i in doc["images"])]


@unittest.skipUnless(TOOL.is_file(), "Build bin/picture")
class TestPictures(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def ladder(self, raw, kind, quality, slack=2, most=4096, least=4096):
        source = self.folder / "in.png"
        source.write_bytes(raw)
        for old in self.folder.glob("out.*"):
            old.unlink()
        run = subprocess.run([TOOL, "ladder", self.folder / "out", kind, quality, str(slack), str(most), str(least), source], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        said = json.loads(run.stdout)
        return said, [(self.folder / f"out.{n}.{'rows' if said['holes'] else 'jpg'}").read_bytes() for n in range(len(said["steps"]))]

    def read(self, raw):
        """{reader: RGB pixels} of a JPEG."""
        path, rows = self.folder / "back.jpg", self.folder / "back.rows"
        path.write_bytes(raw)
        rows.unlink(missing_ok=True)
        said = json.loads(subprocess.run([TOOL, "bake", rows, "map", "4096", *(f"{path}:{i}:+" for i in range(3))], capture_output=True).stdout)
        self.assertEqual(said["channels"], 3)
        out = {"stb": plain(rows.read_bytes(), said["width"], 3)}
        if Image:
            picture = Image.open(io.BytesIO(raw))
            self.assertEqual(picture.mode, "RGB")
            out["libjpeg"] = picture.tobytes()
        return out

    def test_two_readers_agree_with_the_original(self):
        for kind, ink, quality, least, worst in (("colour", bark, "85", 38, 24), ("colour", bark, "85h", 36, 28), ("normal", bump, "80", 42, 12), ("map", bark, "75", 34, 30)):
            for wide, high in ((96, 80), (61, 45)):
                pixels = paint(wide, high, ink)
                _, (raw,) = self.ladder(file(wide, high, pixels, 3), kind, quality, least=wide)
                got = self.read(raw)
                for reader, back in got.items():
                    with self.subTest(kind=kind, quality=quality, wide=wide, reader=reader):
                        self.assertEqual(len(back), wide * high * 3)
                        noise, most = off(pixels, back, 3)
                        self.assertGreater(noise, least)
                        self.assertLess(most, worst)

    @unittest.skipUnless(Image, "The second reader is Pillow")
    def test_maps_keep_their_channels_apart(self):
        # As tints of one colour, sharp edges in the blue channel would bleed into roughness.
        pixels = paint(64, 64, lambda x, y: (255, 128, 255 if x // 8 % 2 else 0, 255))
        _, (raw,) = self.ladder(file(64, 64, pixels, 3), "map", "75", least=64)
        self.assertEqual(Image.open(io.BytesIO(raw)).info.get("adobe_transform"), 0)
        for back in self.read(raw).values():
            self.assertTrue(all(abs(v - 128) <= 1 for v in back[1::3]))
            self.assertTrue(all(v >= 254 for v in back[0::3]))

    def test_holes_are_exact(self):
        pixels = paint(80, 64, leaf)
        said, (rows,) = self.ladder(file(80, 64, pixels), "colour", "85h", slack=2, least=80)
        self.assertTrue(said["holes"])
        back = plain(rows, 80, 4)
        self.assertEqual(back[3::4], pixels[3::4])
        seen = [i for i in range(80 * 64) if pixels[i * 4 + 3]]
        self.assertLessEqual(max(abs(back[i * 4 + k] - pixels[i * 4 + k]) for i in seen for k in range(3)), 2)
        # An alpha channel without holes is no reason for a PNG, and a map has none.
        self.assertFalse(self.ladder(file(80, 64, paint(80, 64, bark)), "colour", "85", least=80)[0]["holes"])
        self.assertFalse(self.ladder(file(80, 64, pixels), "normal", "85", least=80)[0]["holes"])

    def test_every_half_size_and_the_same_bytes_again(self):
        raw = file(128, 64, paint(128, 64, bark), 3)
        said, first = self.ladder(raw, "colour", "85h", most=64, least=16)
        self.assertEqual([s[:2] for s in said["steps"]], [[64, 32], [32, 16], [16, 8]])
        self.assertEqual([s[2] for s in said["steps"]], [len(f) for f in first])
        self.assertEqual(self.ladder(raw, "colour", "85h", most=64, least=16)[1], first)
        flat = self.ladder(file(64, 64, paint(64, 64, lambda x, y: (200, 40, 90, 255)), 3), "colour", "85h", least=16)[1]
        for back in self.read(flat[-1]).values():
            self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(back, bytes((200, 40, 90)) * (len(back) // 3))))

    def test_damaged_pictures_are_refused(self):
        for raw in (b"", b"\x89PNG\r\n\x1a\n" + bytes(40), file(16, 16, paint(16, 16, bark))[:90]):
            path = self.folder / "bad.png"
            path.write_bytes(raw)
            run = subprocess.run([TOOL, "ladder", self.folder / "bad", "colour", "85", "2", "4096", "8", path], capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(list(self.folder.glob("bad.*.jpg")))


@unittest.skipUnless(TOOL.is_file(), "Build bin/picture")
class TestFit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.colour = file(256, 256, paint(256, 256, bark), 3)
        cls.normal = file(256, 256, paint(256, 256, bump), 3)
        cls.leaves = file(256, 256, paint(256, 256, leaf))
        cls.rows = [row(0, model({"colour": cls.colour, "normal": cls.normal}, extra=True), hero=True), row(3, model({"colour": cls.colour})),
                    row(7, model({"colour": cls.leaves}, 4.0), metres=4)]
        cls.size = sum(len(r["raw"]) for r in cls.rows)

    def fit(self, wanted=None, most=48 << 20, rows=None, **more):
        with patch.object(web_fit, "SMALL", 0):
            return web_fit.fit(ROOT, rows or self.rows, wanted, most, **more)

    def test_what_fits_stays(self):
        out, report = self.fit()
        self.assertIsNone(report)
        self.assertEqual(out, {r["slot"]: r["raw"] for r in self.rows})

    def test_full_size_first_with_equal_shapes_and_exact_alpha(self):
        out, report = self.fit(self.size - 1)
        self.assertEqual(report["smaller_pictures"], [])
        self.assertEqual((report["from_bytes"], report["to_bytes"]), (self.size, sum(map(len, out.values()))))
        self.assertLess(report["to_bytes"], self.size * .7)
        for r in self.rows:
            self.assertTrue(web_fit.same_shape(r["raw"], out[r["slot"]]))
            self.assertEqual([web_fit.pictures_size(p) for p in inside(out[r["slot"]])[1]], [(256, 256)] * len(inside(r["raw"])[1]))
        doc, _ = inside(out[0])
        part = doc["meshes"][0]["primitives"][0]
        self.assertEqual(set(part["attributes"]), {"POSITION", "NORMAL", "TEXCOORD_0"})
        self.assertEqual(doc["accessors"][part["indices"]]["componentType"], 5123)
        doc, (leaves,) = inside(out[7])
        self.assertEqual(leaves[:4], b"\x89PNG")
        size, = struct.unpack_from(">I", leaves, 33)
        self.assertEqual(plain(zlib.decompress(leaves[41:41 + size]), 256, 4)[3::4], paint(256, 256, leaf)[3::4])

    def test_the_same_files_every_time_and_the_player_last(self):
        full, _ = self.fit(self.size - 1)
        goal = int(sum(map(len, full.values())) * .8)
        out, report = self.fit(goal)
        self.assertEqual((out, report), self.fit(goal))
        self.assertLessEqual(report["to_bytes"], goal)
        self.assertTrue(report["smaller_pictures"])
        # The bark of the player is the same picture as that of slot 3, but the camera is nearer to it.
        smaller = {r["slot"]: r["pixels"] for r in report["smaller_pictures"]}
        self.assertIn("colour", smaller[3])
        self.assertNotIn("colour", smaller.get(0, ""))
        # The order of the models in the project does not matter.
        self.assertEqual(self.fit(goal, rows=self.rows[::-1])[0], out)

    def test_pixels_have_a_limit_too(self):
        out, report = self.fit(pixels=3 * 256 * 256)
        self.assertLessEqual(sum(math.prod(web_fit.pictures_size(p)) for raw in out.values() for p in inside(raw)[1]), 3 * 256 * 256)
        self.assertTrue(report["smaller_pictures"])
        # Models that only stand in the large world do not count.
        self.assertIsNone(self.fit(pixels=3 * 256 * 256, rows=[{**r, "scene": r["slot"] == 0} for r in self.rows])[1])
        with patch.object(web_fit, "ONE", 256 * 256):
            out, report = self.fit()
        self.assertEqual([r["slot"] for r in report["smaller_pictures"]], [0])

    def test_shapes_that_do_not_fit_are_named(self):
        with self.assertRaisesRegex(ValueError, r"even with the smallest pictures.*wanted.*slot \d models/thing\d.glb \(0.0 MiB\).*fewer triangles"):
            self.fit(2000)

    def test_a_change_of_shape_is_noticed(self):
        raw = self.rows[1]["raw"]
        size, = struct.unpack_from("<I", raw, 12)
        other = bytearray(raw)
        struct.pack_into("<f", other, 28 + size, .25)
        self.assertFalse(web_fit.same_shape(raw, bytes(other)))
        self.assertTrue(web_fit.same_shape(raw, raw))


if __name__ == "__main__":
    unittest.main()
