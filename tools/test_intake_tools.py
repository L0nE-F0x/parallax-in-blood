"""Files of other programs through the public tools: add, replace by name, undo, and movements for a character."""
import hashlib
import json
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake_samples as samples  # noqa: E402
import intake_tools  # noqa: E402
from test_game_mcp import GameCase  # noqa: E402


class FileTests(GameCase):
    def setUp(self):
        super().setUp()
        self.imports = self.root / "imports"
        self.imports.mkdir(exist_ok=True)

    def put(self, name, data):
        path = self.imports / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def add(self, file, revision=None, **more):
        return self.call("add_asset", asset="project_file", file=file, revision=revision or self.base["revision"], **more)

    @unittest.skipUnless(shutil.which("blender") and shutil.which("bwrap"), "Needs Blender and bubblewrap")
    def test_blender_preview_commit_and_bad_replacement(self):
        samples.blender_files(self.imports)
        cube = self.add("cube.blend")
        self.assertEqual(cube["opened"]["size_m"], [1.] * 3)
        meta = self.meta.read_bytes()
        seen = self.add("swing.blend", cube["revision"], dry_run=True)
        self.assertEqual((seen["opened"]["clips"], self.meta.read_bytes()), (["Idle"], meta))
        made = self.add("swing.blend", cube["revision"], source_hash=seen["source_hash"])
        self.assertEqual(made["opened"], seen["opened"])
        paths = [self.meta, self.root / made["model"], self.root / made["original"]]
        before = [p.read_bytes() for p in paths]
        self.put("swing.blend", b"BLENDER-v303damaged")
        reason = self.refuse("add_asset", asset="project_file", file="swing.blend", replace_model="swing", revision=made["revision"])
        self.assertIn("Blender could not convert", reason)
        self.assertEqual([p.read_bytes() for p in paths], before)

    def test_preview_add_and_replace_by_name(self):
        self.put("Oak Far 2.obj", samples.obj("Oak.mtl"))
        self.put("Oak.mtl", samples.MTL)
        before = self.meta.read_bytes()
        seen = self.add("Oak Far 2.obj", dry_run=True)
        self.assertEqual((seen["files"], seen["opened"]["format"], self.meta.read_bytes()), (2, "OBJ", before))
        self.assertIn("wood base.png", " ".join(seen["left_out"]))
        self.assertEqual(seen["place"], {"height": 1, "scale": 100})
        self.put("Oak.mtl", samples.MTL + b"# Changed\n")
        said = self.refuse("add_asset", asset="project_file", file="Oak Far 2.obj", revision=self.base["revision"], source_hash=seen["source_hash"])
        self.assertIn("One of the files changed", said)
        made = self.add("Oak Far 2.obj")
        slot = len(self.base["assets"])
        self.assertEqual(made["added_slot"], slot)
        self.assertRegex(made["model"], r"^models/Oak_Far_2_[0-9a-f]{16}\.glb$")
        self.assertTrue((self.root / made["original"]).is_file())
        # A new version from another program takes the same slot and keeps the name.
        self.put("export (3).stl", samples.stl())
        again = self.add("export (3).stl", made["revision"], replace_model="oak_far_2")
        self.assertEqual((again["replaced_slot"], len(again["assets"])), (slot, slot + 1))
        self.assertRegex(again["model"], r"^models/Oak_Far_2_[0-9a-f]{16}\.glb$")
        self.assertEqual([a["model"] for a in again["assets"]][:slot], [a["model"] for a in self.base["assets"]])
        back = self.call("revert", revision=again["revision"], snapshot=again["snapshot"])
        self.assertEqual(back["assets"][slot]["model"], made["model"])
        said = self.refuse("add_asset", asset="project_file", file="export (3).stl", revision=back["revision"], replace_model="oak_far")
        self.assertRegex(said, "no model called oak_far. This project has .*Oak_Far_2")
        self.refuse("add_asset", asset="project_file", file="export (3).stl", revision=back["revision"], replace_model="Oak_Far_2", slot=slot)

    def test_models_of_one_name_get_names_of_their_own(self):
        self.put("Rock.stl", samples.stl())
        self.put("more/rock.obj", samples.obj(""))
        first = self.add("Rock.stl")
        second = self.add("more/rock.obj", first["revision"])
        third = self.add("Rock.stl", second["revision"])
        self.assertRegex(second["model"], r"^models/rock_2_[0-9a-f]{16}\.glb$")
        self.assertRegex(third["model"], r"^models/Rock_3_[0-9a-f]{16}\.glb$")
        self.assertIn("called rock already, so this one is called rock_2", second["changed"][0])
        exact = self.add("Rock.stl", third["revision"], replace_model="rock_2")
        self.assertEqual(exact["replaced_slot"], second["added_slot"])
        self.assertRegex(exact["model"], r"^models/rock_2_")
        # Projects from before may have the same name twice.
        path = self.root / "parallax.json"
        old, new = exact["model"], "models/Rock_" + "0" * 16 + ".glb"
        (self.root / new).write_bytes((self.root / old).read_bytes())
        path.write_text(path.read_text().replace(old, new))
        said = self.refuse("add_asset", asset="project_file", file="Rock.stl", revision=self.call("inspect")["revision"], replace_model="Rock")
        self.assertIn(f"slots {first['added_slot']}, {second['added_slot']}", said)

    def test_glb_and_gltf_replace_by_name_too(self):
        import test_adopt_glb
        self.put("Crate.glb", test_adopt_glb.quad([("image/png", samples.png())] * 3))
        pin = hashlib.sha256((self.imports / "Crate.glb").read_bytes()).hexdigest()
        made = self.add("Crate.glb", sha256=pin)
        self.put("crate_final_v7.glb", (self.imports / "Crate.glb").read_bytes())
        again = self.call("add_asset", asset="project_glb", file="crate_final_v7.glb", sha256=pin, replace_model="crate", revision=made["revision"])
        self.assertEqual(again["replaced_slot"], made["added_slot"])
        self.assertRegex(again["assets"][made["added_slot"]]["model"], r"^models/Crate_")

    def test_a_picture_goes_onto_a_model_by_its_name(self):
        self.put("Crate.obj", samples.obj(""))
        self.put("maps/planks_albedo.png", samples.png())
        self.put("maps/planks_normal.png", samples.png())
        made = self.add("Crate.obj")
        worn = self.add("maps/planks_albedo.png", made["revision"], replace_model="Crate", how={"repeat": 2, "normal": "directx"})
        self.assertEqual((worn["replaced_slot"], worn["files"]), (made["added_slot"], 2))
        self.assertRegex(worn["model"], r"^models/Crate_[0-9a-f]{16}\.glb$")
        self.assertEqual(self.call("revert", revision=worn["revision"], snapshot=worn["snapshot"])["assets"][made["added_slot"]]["model"], made["model"])
        said = self.refuse("add_asset", asset="project_file", file="Crate.obj", revision=self.call("inspect")["revision"], how={"colour": "red"})
        self.assertRegex(said, "how: .*Unknown: colour")

    def test_what_is_refused_says_what_to_do(self):
        self.put("textures.txt", b"nothing")
        self.put("box.stl", samples.stl())
        for args, word in (({"file": "bax.stl"}, "It has box.stl"), ({"file": "box.stl", "slot": 40}, "Replace an existing slot"), ({"file": "textures.txt"}, "does not know"),
                           ({"file": "box.stl", "sha256": "0" * 64}, "changed since"), ({}, "Give file")):
            self.assertIn(word, self.refuse("add_asset", asset="project_file", revision=self.base["revision"], **args))
        for name in ("../parallax.json", "/etc/passwd", "a/../../b.obj", ".hidden.obj"):
            self.refuse("add_asset", asset="project_file", revision=self.base["revision"], file=name)
        (self.imports / "link.stl").symlink_to(self.imports / "box.stl")
        self.refuse("add_asset", asset="project_file", revision=self.base["revision"], file="link.stl")
        self.assertIn("Only project_file", self.refuse("add_asset", asset="project_glb", file="box.glb", sha256="0" * 64, how={"up": "z"}, revision=self.base["revision"]))

    def test_movements_in_a_file_of_their_own(self):
        self.put("Hero.fbx", samples.fbx(skinned=True, clips=("Walk",)))
        self.put("moves/Wave.fbx", samples.fbx(mesh=False, clips=("Wave",), text=True))
        made = self.add("Hero.fbx")
        self.assertEqual(made["opened"]["clips"], ["Walk"])
        both = self.call("animation", revision=made["revision"], slot=made["added_slot"], file="moves/Wave.fbx", clips={"cheer": "Wave"})
        self.assertEqual(both["animation"]["clips"], ["Walk", "Wave"])
        # The same through the ordinary import: a file without a mesh adds to the character in that slot.
        third = self.add("moves/Wave.fbx", made["revision"], replace_model="Hero") if both["revision"] == made["revision"] else \
            self.add("moves/Wave.fbx", both["revision"], replace_model="Hero")
        self.assertTrue(third["joined"])
        self.assertRegex(third["model"], "^models/hero_")
        self.assertIn("only movements", self.refuse("add_asset", asset="project_file", file="moves/Wave.fbx", revision=third["revision"]))

    def test_a_sound_comes_in_by_the_same_door(self):
        from test_sounds import tone, wav
        self.put("fx/Gate open.wav", wav(tone()))
        made = self.add("fx/Gate open.wav")
        self.assertEqual((made["sound"]["name"], made["sound"]["kind"], made["sounds"][0]["id"]), ("Gate open", "effect", 1))
        self.assertTrue((self.root / made["sound"]["file"]).is_file())
        self.put("Long.wav", wav(tone(31)))
        long = self.add("Long.wav", made["revision"])
        self.assertEqual(long["sound"]["kind"], "music")
        self.assertIn("takes no slot", self.refuse("add_asset", asset="project_file", file="Long.wav", revision=long["revision"], slot=0))
        self.assertIn("for fonts, sounds and pictures of the ground", self.refuse("add_asset", asset="project_file", file=self.box(), revision=long["revision"], how={"use": "music"}))
        # Who made it: from a text beside the file, or from the author. The project keeps the words beside the sound.
        self.assertNotIn("rights", long["sound"])
        self.put("Bell.wav", wav(tone(.4)))
        self.put("Bell-LICENSE.txt", b"Bell by Mira, CC0")
        bell = self.add("Bell.wav", long["revision"])
        self.assertEqual(bell["sound"]["rights"], "Bell by Mira, CC0")
        kept = json.loads((self.root / (bell["sound"]["file"] + ".rights.json")).read_text())
        self.assertEqual((kept["rights"], kept["said_by"], kept["file"]), ("Bell by Mira, CC0", "Bell-LICENSE.txt", "Bell.wav"))
        self.assertIn("keeps other rights", self.refuse("add_asset", asset="project_file", file="Bell.wav", revision=bell["revision"], how={"rights": "Bell by Sari"}))
        self.put("Horn.wav", wav(tone(.6)))
        self.assertEqual(self.add("Horn.wav", bell["revision"], how={"rights": "Horn by Sari, CC BY 4.0"})["sound"]["rights"], "Horn by Sari, CC BY 4.0")

    def box(self):
        self.put("Box.stl", samples.stl())
        return "Box.stl"

    def test_names(self):
        self.assertEqual([intake_tools.title(p) for p in ("models/oak_far2_0123456789abcdef.glb", "models/Sail-1767052800123456.glb", "models/crate-2.glb")], ["oak_far2", "Sail", "crate-2"])


if __name__ == "__main__":
    unittest.main()
