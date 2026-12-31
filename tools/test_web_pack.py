"""Packed models of a web folder: python3 -I -B tools/test_web_pack.py -v"""
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pictures
import web_fit
import web_pack

NODE = """import {readFileSync} from 'node:fs';
const {unpack,complete}=await import(process.argv[1]),[first,...later]=process.argv.slice(2).map(f=>new Uint8Array(readFileSync(f)));
const glb=await unpack(first);
process.stdout.write(later.length?complete(glb,new Map(later.map((b,i)=>[i,b]))):glb);"""


def noise(wide, high):
    rows = b"".join(b"\0" + bytes((x * x * 7 + y * 13 * x + y * y * c) % 251 for x in range(wide) for c in (3, 5, 11)) for y in range(high))
    return pictures.png(wide, high, 3, rows)


def model(picture):
    """A bent sheet of 40 x 40 points with a picture."""
    n, data, views = 40, bytearray(), []

    def add(raw):
        data.extend(b"\0" * (-len(data) % 4))
        views.append(dict(buffer=0, byteOffset=len(data), byteLength=len(raw)))
        data.extend(raw)
        return len(views) - 1
    at = [(x / n, math.sin(x / 7) * math.cos(y / 9), -y / n) for y in range(n) for x in range(n)]
    turn = [(math.sin(x / 5), math.cos(x / 5), 0.0) for y in range(n) for x in range(n)]
    faces = [i for y in range(n - 1) for x in range(n - 1) for a in [y * n + x] for i in (a, a + 1, a + n, a + 1, a + n + 1, a + n)]
    for raw in (b"".join(struct.pack("<3f", *p) for p in at), b"".join(struct.pack("<3f", *p) for p in turn),
                b"".join(struct.pack("<2f", x / n, y / n) for y in range(n) for x in range(n)), struct.pack(f"<{len(faces)}H", *faces), picture):
        add(raw)
    data.extend(b"\0" * (-len(data) % 4))
    doc = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)], bufferViews=views, buffers=[dict(byteLength=len(data))],
               meshes=[dict(primitives=[dict(attributes=dict(POSITION=0, NORMAL=1, TEXCOORD_0=2), indices=3, material=0)])],
               materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))], textures=[dict(source=0)], images=[dict(bufferView=4, mimeType="image/png")],
               accessors=[dict(bufferView=0, componentType=5126, type="VEC3", count=n * n), dict(bufferView=1, componentType=5126, type="VEC3", count=n * n),
                          dict(bufferView=2, componentType=5126, type="VEC2", count=n * n), dict(bufferView=3, componentType=5123, type="SCALAR", count=len(faces))])
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    return struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + len(data), len(text), b"JSON") + text + struct.pack("<I4s", len(data), b"BIN\0") + bytes(data)


class Pack(unittest.TestCase):
    def page(self, *files):
        with tempfile.TemporaryDirectory() as folder:
            names = []
            for i, raw in enumerate(files):
                names.append(Path(folder) / str(i))
                names[-1].write_bytes(raw)
            run = subprocess.run([shutil.which("node"), "--input-type=module", "-e", NODE, (ROOT / "browser/play/packed.js").as_uri(), *map(str, names)],
                                 capture_output=True, timeout=60)
            return run.returncode, run.stdout, run.stderr.decode()

    def test_numbers_come_back(self):
        for width, lanes in ((1, 4), (2, 1), (2, 3), (4, 1), (4, 3), (4, 16)):
            raw = b"".join(struct.pack("<I", i * 2654435761 & 0xffffffff) for i in range(width * lanes * 12))
            self.assertEqual(web_pack.straight(web_pack.turned(raw, width, lanes), width, lanes), raw)

    def test_the_page_gets_the_same_file(self):
        raw = model(noise(16, 16))
        packed = web_pack.pack(raw)
        self.assertLess(len(packed), len(raw) * .7)
        self.assertEqual(web_pack.unpack(packed), raw)
        code, out, said = self.page(packed)
        self.assertEqual((code, out), (0, raw), said)
        self.assertEqual(self.page(raw)[1], raw)

    def test_damage_is_named(self):
        packed = web_pack.pack(model(noise(16, 16)))
        self.assertNotEqual(self.page(packed[:-40])[0], 0)
        self.assertNotEqual(self.page(packed[:4] + struct.pack("<I", 1 << 30) + packed[8:])[0], 0)

    @unittest.skipUnless((ROOT / "bin/picture").is_file(), "Needs make bin/picture")
    def test_large_pictures_come_twice(self):
        picture = noise(1024, 512)
        raw = model(picture)
        self.assertGreater(len(picture), web_pack.LARGE)
        first, later = web_pack.pack_all(ROOT, {3: raw})[3]
        self.assertEqual(later, [(0, picture)])
        self.assertLess(len(first), len(raw) / 2)
        glb = web_pack.unpack(first)
        self.assertTrue(web_pack.whole(glb, later, raw))
        self.assertFalse(web_pack.whole(glb, [(0, picture[:-1] + b"x")], raw))
        self.assertFalse(web_pack.whole(glb, [], raw))
        # What the page has in the end holds the same shapes and the real picture.
        code, out, said = self.page(first, picture)
        self.assertEqual(code, 0, said)
        self.assertTrue(web_fit.same_shape(raw, out))
        self.assertEqual([p.raw for p in web_fit.Model(dict(raw=out, name="", scene=True, hero=False, metres=1)).pictures.values()], [picture])

    def test_small_pictures_stay(self):
        raw = model(noise(16, 16))
        first, later = web_pack.pack_all(ROOT, {0: raw})[0]
        self.assertFalse(later)
        self.assertEqual(web_pack.unpack(first), raw)


if __name__ == "__main__":
    unittest.main()
