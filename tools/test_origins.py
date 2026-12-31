import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake_samples as samples
import origins
import test_adopt_glb
from test_intake_tools import FileTests as Files

ROOT = Path(__file__).resolve().parents[1]


def signed(raw, **asset):
    """The same GLB with words about its maker."""
    glb = test_adopt_glb.adopt_glb.Glb(raw)
    glb.doc["asset"].update(asset)
    return glb.pack()


def crate(**asset):
    return signed(test_adopt_glb.quad([("image/png", samples.png())] * 3), **asset)


class Rights(unittest.TestCase):
    def test_words_in_the_file(self):
        self.assertEqual(origins.of_file("a.glb", crate(copyright="2026 (c) Mira. CC BY 4.0")), "2026 (c) Mira. CC BY 4.0")
        shop = {"author": "Mira (https://example.org/mira)", "license": "CC-BY-4.0 (http://creativecommons.org/licenses/by/4.0/)", "title": "Old Crate", "source": "https://example.org/1"}
        self.assertEqual(origins.of_file("a.glb", crate(extras=shop)), "Old Crate. Mira (https://example.org/mira). CC-BY-4.0 (http://creativecommons.org/licenses/by/4.0/). https://example.org/1")
        for asset in ({}, {"copyright": 7}, {"copyright": " \n"}, {"extras": ["CC0"]}, {"extras": {"author": {"a": 1}}}):
            self.assertEqual(origins.of_file("a.glb", crate(**asset)), "")
        self.assertEqual(origins.of_file("a.gltf", b'{"asset":{"copyright":"CC0\\u0007 by\\tMira"}}'), "CC0 by Mira")
        self.assertEqual([origins.of_file("a.glb", d) for d in (b"glTF", b"glTF" + b"\0" * 40, b"glTF" + b"\xff" * 60)], [""] * 3)

    def test_pictures_and_points(self):
        self.assertEqual(origins.size_of(samples.png()), (8, 8))
        for kind in ("JPEG", "WEBP") if test_adopt_glb.PILLOW else ():
            with self.subTest(kind):
                self.assertEqual(tuple(origins.size_of(test_adopt_glb.picture(kind))), tuple(origins.size_of(test_adopt_glb.picture("PNG"))))
        self.assertEqual([tuple(origins.size_of(d)) for d in (b"", b"\xff\xd8", b"\xff\xd8\xff\xe0\x00\x00" * 3, b"nothing")], [(0, 0)] * 4)
        for name in ("lighthouse", "rowboat", "lookout"):
            path = ROOT / "models" / f"{name}.glb"
            said, seen = origins.cost(path.read_bytes()), json.loads(subprocess.run([ROOT / "bin/character", "inspect", path], stdout=subprocess.PIPE).stdout)
            self.assertEqual((said["points"], said["triangles"]), (seen["vertices"], seen["triangles"]))
        self.assertEqual(origins.cost(crate())["unpacked_bytes"], 4 * 44 + 6 * 4 + sum(p["size"][0] * p["size"][1] * 16 // 3 for p in origins.cost(crate())["pictures"]))

    def test_a_damaged_record_counts_as_none(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "a.glb"
            kept = Path(folder) / "a.glb.source.zip"
            self.assertIsNone(origins.read(model))
            for data in (b"", b"PK\3\4 no", origins.pack("a.obj", b"v 0 0 0"), origins.pack(origins.NAME, b"[1]"), origins.pack(origins.NAME, b'{"sources":7}'),
                         origins.pack(origins.NAME, b'{"sources":[7]}'), origins.pack(origins.NAME, b" " * 300000)):
                kept.write_bytes(data)
                self.assertIsNone(origins.read(model))
            kept.write_bytes(origins.pack(origins.NAME, b'{"sources":[]}'))
            self.assertEqual(origins.read(model), {"sources": []})


class Records(Files):
    def rows(self):
        return self.call("inspect", operation="models")

    def record(self, made):
        return origins.read(self.root / made["model"] if "model" in made else self.root / made["original"].removesuffix(".source.zip"))

    def test_who_says_what(self):
        """The author first, then the file, then a text that belongs to it. A stranger's licence is never taken."""
        self.put("LICENSE.txt", b"Another file is CC0")
        self.put("Oak.obj", samples.obj(""))
        made = self.add("Oak.obj")
        self.assertEqual(made["rights"], "")
        self.assertIn("Nothing says who owns this file", " ".join(made["left_out"]))
        self.assertIn(made["added_slot"], self.rows()["unclear_rights"])
        self.put("Oak-License.txt", b"Oak by Mira\nCC BY 4.0")
        beside = self.add("Oak.obj", made["revision"], replace_model="Oak")
        self.assertEqual((beside["rights"], self.record(beside)["sources"][0]["rights_from"]), ("Oak by Mira CC BY 4.0", "Oak-License.txt"))
        given = self.add("Oak.obj", beside["revision"], replace_model="Oak", how={"rights": "Bought from Mira, order 7"})
        self.assertEqual((given["rights"], self.record(given)["sources"][0]["rights_from"]), ("Bought from Mira, order 7", "the author"))
        self.assertNotIn(made["added_slot"], self.rows()["unclear_rights"])
        self.put("Oak 2.stl", samples.stl())
        self.assertIn("About the model before it: Bought from Mira", " ".join(self.add("Oak 2.stl", given["revision"], replace_model="Oak")["left_out"]))
        self.put("rock/Rock.stl", samples.stl())
        self.put("rock/LICENSE.txt", b"CC0")
        self.assertEqual(self.add("rock/Rock.stl", self.call("inspect")["revision"])["rights"], "CC0")
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("fern/Fern.stl", samples.stl())
            z.writestr("fern/license.txt", "Fern by Noor. CC0")
        self.put("fern.zip", packed.getvalue())
        self.assertEqual(self.add("fern.zip", self.call("inspect")["revision"])["rights"], "Fern by Noor. CC0")

    def test_a_plain_glb_has_a_record_and_keeps_its_original(self):
        raw = crate(copyright="CC0")
        self.put("Crate.glb", raw)
        pin = hashlib.sha256(raw).hexdigest()
        for asset in ("project_glb", "project_file"):
            with self.subTest(asset):
                made = self.call("add_asset", asset=asset, file="Crate.glb", sha256=pin, revision=self.call("inspect")["revision"])
                self.assertEqual((made["rights"], made["cost"]["triangles"]), ("CC0", 2))
                self.assertIn("Rights, by Crate.glb: CC0", made["changed"])
                with zipfile.ZipFile(self.root / made["original"]) as z:
                    self.assertIn(origins.NAME, z.namelist())
                    if "Crate.glb" in z.namelist():
                        self.assertEqual(z.read("Crate.glb"), raw)
                    else:
                        self.assertEqual((self.root / made["original"].removesuffix(".source.zip")).read_bytes(), raw)

    def test_settings_come_back_with_a_new_version(self):
        self.put("Post.stl", samples.stl())
        first = self.add("Post.stl", how={"up": "y", "rights": "Mine"})
        tall = first["opened"]["size_units" if "size_units" in first["opened"] else "size_m"]
        self.assertEqual(self.record(first)["sources"][0]["settings"], {"up": "y"})
        self.put("Post v2.stl", samples.stl())
        second = self.add("Post v2.stl", first["revision"], replace_model="Post")
        self.assertIn("Used the settings of the import before again: up=y. Give how to change them.", second["changed"])
        self.assertEqual(second["opened"].get("size_units", second["opened"].get("size_m")), tall)
        third = self.add("Post v2.stl", second["revision"], replace_model="Post", how={"up": "z"})
        self.assertEqual((self.record(third)["sources"][0]["settings"], "Used the settings" in " ".join(third["changed"])), ({"up": "z"}, False))
        # Pictures that were put onto a model belong to its record, and a new file loses them with a word.
        self.put("planks_albedo.png", samples.png())
        worn = self.add("planks_albedo.png", third["revision"], replace_model="Post", how={"repeat": 2})
        self.assertEqual([(s["file"], s["settings"]) for s in self.record(worn)["sources"]], [("Post v2.stl", {"up": "z"}), ("planks_albedo.png", {"repeat": 2})])
        self.put("planks_albedo.png", samples.png(samples.pixels(red=lambda x, y: 20)))
        again = self.add("planks_albedo.png", worn["revision"], replace_model="Post")
        self.assertEqual([(s["file"], s["settings"]) for s in self.record(again)["sources"]], [("Post v2.stl", {"up": "z"}), ("planks_albedo.png", {"repeat": 2})])
        self.assertIn("planks_albedo.png had been put onto the file before", " ".join(self.add("Post v2.stl", again["revision"], replace_model="Post")["left_out"]))

    def test_what_a_new_character_lacks(self):
        self.put("Knight.fbx", samples.fbx(skinned=True, clips=("Walk", "Wave")))
        self.put("Knight 2.fbx", samples.fbx(skinned=True, clips=("Walk",)))
        self.put("Statue.stl", samples.stl())
        made = self.add("Knight.fbx")
        self.assertEqual(made["opened"]["clips"], ["Walk", "Wave"])
        less = self.add("Knight 2.fbx", made["revision"], replace_model="Knight")
        self.assertIn("also had the movements Wave.", " ".join(less["left_out"]))
        self.assertIn("this one has none", " ".join(self.add("Statue.stl", less["revision"], replace_model="Knight")["left_out"]))

    def test_replacing_keeps_the_game_and_a_damaged_file_changes_nothing(self):
        self.put("Oak.fbx", samples.fbx(picture=samples.png(), embedded=True))
        made = self.add("Oak.fbx", how={"rights": "CC0"})
        slot, model = made["added_slot"], origins.read
        scene = self.scene.read_bytes()
        used = self.call("patch", revision=made["revision"], operations=[{"op": "add", "slot": slot, "x": 6, "z": 6, "height": 2, "yaw": 0, "name": "Old oak"}])
        ident = max(i["id"] for i in used["instances"])
        used = self.call("patch", revision=used["revision"], operations=[{"op": "component", "id": ident, "role": "pickup", "value": 25}])
        self.assertNotEqual(self.scene.read_bytes(), scene)
        plan = {"steps": [{"ticks": 240, "x": 100}]}
        played = self.call("replay", revision=used["revision"], plan=plan)["digest"]
        kept = self.scene.read_bytes()
        whole = samples.fbx(picture=samples.png(), embedded=True)
        for name, data, word in (("cut.fbx", whole[:len(whole) // 2], "."), ("page.fbx", b"<!DOCTYPE html><html>Sign in</html>", "web page"), ("Oak.glb", crate()[:-40], "."),
                                 ("empty.stl", samples.stl()[:84], "."), ("noise.obj", b"v nan 1 1\nf 1 2 3\n", ".")):
            with self.subTest(name):
                self.put(name, data)
                self.assertIn(word, self.refuse("add_asset", asset="project_file", file=name, replace_model="Oak", revision=used["revision"]))
                self.assertEqual(self.call("replay", revision=used["revision"], plan=plan)["digest"], played)
        self.put("Oak final.obj", samples.obj(""))
        new = self.add("Oak final.obj", used["revision"], replace_model="Oak")
        self.assertEqual((new["replaced_slot"], self.scene.read_bytes()), (slot, kept))
        self.assertEqual(self.part(ident)["value"], 25)
        self.assertEqual(self.call("replay", revision=new["revision"], plan=plan)["status"], "playing")
        back = self.call("revert", revision=new["revision"], snapshot=new["snapshot"])
        self.assertEqual((back["assets"][slot]["model"], self.scene.read_bytes()), (made["model"], kept))
        self.assertEqual(self.call("replay", revision=back["revision"], plan=plan)["digest"], played)
        row = self.rows()["models"][slot]
        self.assertEqual((row["model"], row["sources"][0]["file"], row["sources"][0]["rights"]), (made["model"], "Oak.fbx", "CC0"))

    def test_the_list_of_models(self):
        said = self.rows()
        self.assertEqual([r["slot"] for r in said["models"]], list(range(len(self.base["assets"]))))
        self.assertEqual(said["unpacked_bytes"], sum(r["unpacked_bytes"] for r in said["models"]))
        self.assertEqual({r["sources"] for r in said["models"]}, {"Not recorded"})

    def test_studio_writes_the_same_record(self):
        self.put("Post.stl", samples.stl())
        made = self.add("Post.stl", how={"up": "y", "rights": "Mine"})
        old, scratch = self.root / made["original"].removesuffix(".source.zip"), self.library / "studio"
        scratch.mkdir()
        (scratch / "Post v2.stl").write_bytes(samples.stl())
        (scratch / "LICENSE.txt").write_text("Of another download")
        out = scratch / "copy.tmp"
        def adopt(source):
            out.unlink(missing_ok=True)
            Path(str(out) + ".source.zip").unlink(missing_ok=True)
            run = subprocess.run([sys.executable, "-I", "-B", ROOT / "tools/adopt_glb.py", source, out, "--slot", old], stdout=subprocess.PIPE)
            self.assertLessEqual(len(run.stdout), 4096)
            return json.loads(run.stdout)
        said = adopt(scratch / "Post v2.stl")
        self.assertTrue(said["ok"] and said["archive"])
        record = origins.read(out)
        self.assertEqual((record["sources"][0]["file"], record["sources"][0]["rights"], record["sources"][0]["settings"]), ("Post v2.stl", "", {"up": "y"}))
        self.assertIn("About the model before it: Mine", " ".join(said["changed"]))
        self.assertIn("when it is unpacked", " ".join(said["changed"]))
        raw = crate(copyright="\u00e4" * 3000)
        (scratch / "Crate.glb").write_bytes(raw)
        self.assertTrue(adopt(scratch / "Crate.glb")["ok"])
        self.assertEqual((len(origins.read(out)["sources"][0]["rights"]), out.read_bytes()), (400, raw))


del Files


if __name__ == "__main__":
    unittest.main()
