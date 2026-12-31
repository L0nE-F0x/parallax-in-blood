"""FBX 6, COLLADA, VRM, 3MF and BVH: sizes, directions, materials, poses and clips of small files that say exactly what must come in."""
import json
from pathlib import Path
import random
import subprocess
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import adopt_glb  # noqa: E402
import intake  # noqa: E402
import intake_samples as samples  # noqa: E402
import origins  # noqa: E402
from test_intake import Case  # noqa: E402

L = samples.Letter


class More(Case):
    def spine(self, out, *when):
        """The upper joint at a frame of 120 a second: its place and which way its own x and y point."""
        path = self.put("rig.glb", out)
        rig = json.loads(subprocess.run([ROOT / "bin/character", "rig", path, *map(str, when)], capture_output=True).stdout)
        node = next(n for n in rig["nodes"] if n["name"].lower().endswith("spine"))
        size = node["scale"][0]
        return [round(v, 4) for v in node["position"]], [round(v / size, 3) + 0 for v in node["matrix"][:3]]

    def bends(self, out, clip="0"):
        """The upper joint stays where it is and turns a quarter around the axis towards the viewer: what pointed right points up."""
        rest, bent = self.spine(out), self.spine(out, clip, 60)
        self.assertEqual(rest[0], bent[0])
        self.assertEqual((rest[1], bent[1]), ([1, 0, 0], [0, 1, 0]))

    def paints(self):
        rows = {m["name"]: m["pbrMetallicRoughness"] for m in self.glb.doc["materials"]}
        self.assertEqual(rows["Paint"]["baseColorFactor"], [1, 0, 0, 1])
        self.assertEqual(rows["Paint"]["roughnessFactor"], .8)
        return rows


class OldFbx(More):
    def test_a_box_a_picture_and_who_wears_it(self):
        for text in (True, False):
            with self.subTest(text=text):
                self.open("box.fbx", samples.fbx6(text))
                self.assertBox()
                self.assertEqual((self.note["opened"]["size_m"], self.note["opened"]["format"]), ([1, 1, 1], "FBX 6.1" + (" (text)" if text else "")))
                self.paints()
                self.assertNotIn("box_diffuse", " ".join(self.note["left_out"]))
                self.assertIn("box_diffuse.png", " ".join(self.refuse_picture(text)))
                self.put("maps/box_diffuse.png", samples.png())
                self.open("box.fbx", samples.fbx6(text, picture=True))
                rows = self.paints()
                self.assertIn("baseColorTexture", rows["Wood"])
                self.assertNotIn("baseColorTexture", rows["Paint"], "Only the faces that wear the picture have it")
                (self.home / "maps/box_diffuse.png").unlink()

    def refuse_picture(self, text):
        self.open("box.fbx", samples.fbx6(text, picture=True))
        return self.note["left_out"]

    def test_a_skeleton_and_clips(self):
        for text in (True, False):
            with self.subTest(text=text):
                out = self.open("man.fbx", samples.fbx6(text, skinned=True, clips=("Bend", "Nod")))
                seen = self.inspect(out)
                self.assertEqual((seen["clips"], seen["joints"]), (["Bend", "Nod"], 2))
                self.assertIsNone(self.note["opened"]["body"], "Two bones are a thing, and the report says so")
                self.assertEqual(self.note["opened"]["size_m"], [1, 1, 1])
                self.bends(out)

    def test_every_way_between_two_keys(self):
        """Old files write a key as letters and numbers. Halfway from 0 to 90 degrees each way has its own place."""
        import intake_fbx
        import intake_fbx6
        second = intake_fbx.SECOND
        for name, way, middle in (("straight", [L("L")], 45), ("held", [L("C"), L("s")], 0), ("held for the next", [L("C"), L("n")], 90), ("slopes", [L("U"), L("s"), 0.0, 0.0, L("n")], 45),
                                  ("a steep start", [L("U"), L("s"), 270.0, 0.0, L("n")], 45 + 270 / 8), ("both handles", [L("U"), L("s"), 0.0, 0.0, L("a"), .9, .1], None),
                                  ("one handle", [L("U"), L("b"), 0.0, 0.0, L("l"), .333333], 45), ("smooth", [L("U"), L("a"), L("n")], 45), ("tension", [L("U"), L("t"), 0.0, 0.0, 0.0], 45)):
            for old in (True, False):
                values = [0, 0.0, *way, second, 90.0, L("L")]
                values = values if old else [ord(v) if isinstance(v, str) else v for v in values]
                rows, whole = intake_fbx6.keys_of(values)
                self.assertTrue(whole and len(rows) == 2, name)
                from array import array
                row = intake_fbx.Record("AnimationCurve", [])
                for title, value in (("KeyTime", array("q", [r[0] for r in rows])), ("KeyValueFloat", array("f", [r[1] for r in rows])), ("KeyAttrFlags", array("i", [r[2] for r in rows])),
                                     ("KeyAttrDataFloat", array("f", [v for r in rows for v in (r[3], r[4], intake_fbx6.reach(r[5], r[6]), 0.0)])), ("KeyAttrRefCount", array("i", [1, 1]))):
                    row.kids.append(intake_fbx.Record(title, [value]))
                got, = intake_fbx.Curve(row).at([second // 2])
                if middle is None:
                    self.assertLess(got, 20, name)     # A long first handle holds the start.
                else:
                    self.assertAlmostEqual(got, middle, 1, name)
        rows, whole = intake_fbx6.keys_of([0, 0.0, "L", 5, 1.0, "Q", 3])
        self.assertFalse(whole)
        self.assertEqual(len(rows), 2)

    def test_text_files_write_the_bits_of_their_slopes(self):
        """FBX 7 in text has -1027080192 where the binary file has -100.0."""
        from array import array
        import struct
        import intake_fbx
        for kind in ("bits", "numbers"):
            row = intake_fbx.Record("AnimationCurve", [])
            data = array("f", [0.0, -100.0, struct.unpack("<f", struct.pack("<I", 218434821))[0], 0.0])
            for title, value in (("KeyTime", array("q", [0, intake_fbx.SECOND])), ("KeyValueFloat", array("f", [0.0, 0.0])), ("KeyAttrFlags", array("i", [50332680])),
                                 ("KeyAttrDataFloat", data if kind == "numbers" else array("q", struct.unpack("<4i", data.tobytes()))), ("KeyAttrRefCount", array("i", [2]))):
                row.kids.append(intake_fbx.Record(title, [value]))
            self.assertAlmostEqual(intake_fbx.Curve(row).at([intake_fbx.SECOND // 2])[0], 12.5, 3)

    def test_the_metres_of_old_blender_files(self):
        self.open("box.fbx", samples.fbx6(program="Blender version 2.79 (sub 0)"))
        self.assertEqual(self.note["opened"]["size_m"], [100, 100, 100])
        self.assertIn("One unit of Blender counts as a metre", " ".join(self.note["changed"]))


class Collada(More):
    def test_directions_units_and_every_kind_of_face(self):
        for options in (dict(), dict(up="Z_UP"), dict(faces="polygons"), dict(faces="triangles"), dict(faces="trifans"), dict(up="Z_UP", program="Blender 4.5.1 commit date:2025-08-01")):
            with self.subTest(options):
                self.open("box.dae", samples.dae(**options))
                self.assertBox()
                self.assertEqual((self.note["opened"]["size_m"], self.note["opened"]["format"]), ([1, 1, 1], "COLLADA 1.4.1"))
                self.assertEqual(self.note["opened"]["program"], "Blender 4.5.1" if "program" in options else "Test Maker")
                # Blender writes light as it is, all others as a screen shows it.
                wood = self.paints()["Wood"]["baseColorFactor"][0]
                self.assertAlmostEqual(wood, .5 if "program" in options else .2140, 3)
        self.open("strips.dae", samples.dae(faces="tristrips"))
        self.assertEqual((self.note["opened"]["triangles"], self.note["opened"]["size_m"]), (12, [1, 1, 1]))
        self.assertEqual({p for p, _ in self.surface()}, {p for p, _ in samples.corners_of()})
        for metre, size in (("1", 100), ("0,01", 1), ("0.0254", 2.54), ("nothing", 100)):
            self.open("box.dae", samples.dae(metre=metre))
            self.assertEqual(self.note["opened"]["size_m"], [size] * 3, metre)

    def test_a_picture_by_the_path_of_another_computer(self):
        self.open("box.dae", samples.dae(picture=True))
        self.assertIn("wood base.png", " ".join(self.note["left_out"]))
        self.put("textures/Wood Base.png", samples.png())
        self.open("box.dae", samples.dae(picture=True))
        rows = self.paints()
        self.assertIn("baseColorTexture", rows["Wood"])
        self.assertNotIn("baseColorTexture", rows["Paint"])
        part = self.glb.doc["meshes"][0]["primitives"][rows and [m["name"] for m in self.glb.doc["materials"]].index("Wood")]
        places = self.glb.values(part["attributes"]["TEXCOORD_0"])[0]
        self.assertEqual({(round(places[k], 3), round(places[k + 1], 3)) for k in range(0, len(places), 2)}, {(0, 1), (1, 1), (1, 0), (0, 0)}, "The picture stands upright")

    def test_a_skeleton_and_a_named_clip(self):
        for options in (dict(), dict(up="Z_UP"), dict(way="BEZIER"), dict(way="STEP")):
            with self.subTest(options):
                out = self.open("man.dae", samples.dae(skinned=True, clip="Bend", **options))
                seen = self.inspect(out)
                self.assertEqual((seen["clips"], seen["joints"]), (["Bend"], 2))
                self.assertIsNone(self.note["opened"]["body"])
                self.assertEqual(self.note["opened"]["size_m"], [1, 1, 1])
                if "up" in options:
                    self.assertEqual(self.spine(out, 0, 60)[1], [0, -1, 0], "The axis of the file points away from the viewer")
                else:
                    self.bends(out)
        path = self.put("man.glb", out)
        self.assertIn("only movements", self.refuse("moves.dae", self.without_mesh(samples.dae(skinned=True, clip="Jump"))))
        both, _, note = intake.convert(self.home, "moves.dae", path, "--slot")
        self.assertTrue(note["joined"])
        self.assertEqual(self.inspect(both)["clips"], ["Bend", "Jump"])

    @staticmethod
    def without_mesh(data):
        text = data.decode()
        for name in ("library_geometries", "library_controllers"):
            text = text[:text.index(f"<{name}>")] + text[text.index(f"</{name}>") + len(name) + 3:]
        return text.encode()

    def test_other_letters_archives_and_what_is_refused(self):
        self.open("wide.dae", samples.dae().decode().replace("utf-8", "utf-16").encode("utf-16"))
        self.assertBox()
        with zipfile.ZipFile(self.home / "box.zae", "w") as z:
            z.writestr("inner/box.dae", samples.dae(picture=True))
            z.writestr("inner/images/wood base.png", samples.png())
        self.open("box.zae")
        self.assertBox()
        self.assertEqual(len(self.glb.doc["images"]), 1)
        whole = samples.dae(skinned=True, clip="A").decode()
        self.assertIn("cut off", self.refuse("a.dae", whole[:len(whole) // 2].encode()))
        self.assertIn("words of its own", self.refuse("a.dae", whole.replace("<COLLADA ", '<!DOCTYPE a [<!ENTITY b "bb"><!ENTITY c "&b;&b;">]>\n<COLLADA ', 1).encode()))
        self.assertIn("no number", self.refuse("a.dae", whole.replace("100 0 0", "100 x 0", 1).encode()))
        self.assertIn("do not exist", self.refuse("a.dae", whole.replace("<vcount>4 4 4</vcount><p>4 0 0", "<vcount>4 4 4</vcount><p>44 0 0", 1).encode()))
        self.assertIn("cut off", self.refuse("a.dae", whole.replace("<vcount>4 4 4<", "<vcount>4 4 9<", 1).encode()))
        self.assertIn("holds something else", self.refuse("b.dae", b"Hello"))

    def test_nodes_that_come_twice_and_nodes_inside_themselves(self):
        text = samples.dae().decode()
        inner = '<library_nodes><node id="far"><translate>200 0 0</translate><instance_geometry url="#box"/></node></library_nodes>'
        both = text.replace("<library_visual_scenes>", inner + "<library_visual_scenes>").replace("</visual_scene>", '<node id="more"><scale>1 2 1</scale><instance_node url="#far"/></node></visual_scene>')
        self.open("two.dae", both.encode())
        self.assertEqual((self.note["opened"]["triangles"], self.note["opened"]["size_m"]), (24, [3, 2, 1]))
        self.assertIn("inside themselves", self.refuse("loop.dae", both.replace("<translate>200 0 0</translate>", '<instance_node url="#far"/>').encode()))


class Printing(More):
    def test_units_parts_and_colours(self):
        for unit, size in (("centimeter", 1), ("millimeter", .1), ("inch", 2.54), ("micron", .0001), ("foot", 30.48), ("meter", 100)):
            out = samples.threemf(samples.printed(), '<item objectid="1"/>', unit)
            self.open("box.3mf", out)
            self.assertEqual(self.note["opened"]["size_m"], [round(size, 4)] * 3, unit)
        self.open("box.3mf", samples.threemf(samples.printed(), '<item objectid="1"/>'))
        self.assertBox()
        base = '<basematerials id="5"><base name="Wood" displaycolor="#808080"/><base name="Paint" displaycolor="#FF0000FF"/></basematerials>'
        self.open("box.3mf", samples.threemf(base + samples.printed(more='pid="5" pindex="0"', faces=[""] * 3 + ['pid="5" p1="1"'] * 3), '<item objectid="1"/>'))
        self.assertBox()
        self.assertAlmostEqual(self.paints()["Wood"]["baseColorFactor"][0], .2159, 3)
        tints = '<m:colorgroup id="6"><m:color color="#FF0000"/><m:color color="#00FF00"/><m:color color="#0000FF"/></m:colorgroup>'
        self.open("box.3mf", samples.threemf(tints + samples.printed(faces='pid="6" p1="0" p2="1" p3="2"'), '<item objectid="1"/>'))
        self.assertBox()
        import intake_3mf
        part, = intake_3mf.read_3mf((self.home / "box.3mf").read_bytes(), None).things[1].parts
        self.assertEqual({tuple(part.c[k:k + 4]) for k in range(0, len(part.c), 4)}, {(1, 0, 0, 1), (0, 1, 0, 1), (0, 0, 1, 1)})

    def test_a_picture_and_layers(self):
        paint = ('<m:texture2d id="7" path="/3D/Texture/wood.png" contenttype="image/png"/><m:texture2dgroup id="8" texid="7"><m:tex2coord u="0" v="0"/><m:tex2coord u="1" v="0"/><m:tex2coord u="1" v="1"/></m:texture2dgroup>'
                 '<basematerials id="5"><base name="Wood" displaycolor="#808080"/></basematerials><m:multiproperties id="9" pids="5 8"><m:multi pindices="0 0"/><m:multi pindices="0 1"/><m:multi pindices="0 2"/></m:multiproperties>')
        for ident in ("8", "9"):
            self.open("box.3mf", samples.threemf(paint + samples.printed(faces=f'pid="{ident}" p1="0" p2="1" p3="2"'), '<item objectid="1"/>', files={"3D/Texture/wood.png": samples.png()}))
            self.assertEqual(bytes(self.glb.view(self.glb.doc["images"][0]["bufferView"])), samples.png())
            at = self.glb.values(self.glb.doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"])[0]
            self.assertEqual({(round(at[k], 3), round(at[k + 1], 3)) for k in range(0, len(at), 2)}, {(0, 1), (1, 1), (1, 0)})
        self.assertIn("on top of each other", " ".join(self.note["left_out"]))

    def test_parts_of_parts_in_other_files(self):
        far = {"3D/Objects/a.model": samples.printed()}
        tree = '<object id="2"><components><component objectid="1" p:path="/3D/Objects/a.model"/><component objectid="1" p:path="/3D/Objects/a.model" transform="1 0 0 0 1 0 0 0 1 200 0 0"/></components></object>'
        words = '<metadata name="Title">Two boxes</metadata><metadata name="Designer">Mira</metadata><metadata name="LicenseTerms">CC BY 4.0</metadata>'
        data = samples.threemf(tree, '<item objectid="2" transform="0 1 0 -1 0 0 0 0 1 0 0 0"/>', files=far, words=words)
        self.open("two.3mf", data)
        self.assertEqual((self.note["opened"]["triangles"], self.note["opened"]["size_m"]), (24, [1, 1, 3]), "A quarter turn on the printing bed")
        self.assertEqual(origins.of_file("two.3mf", data), "Two boxes. Mira. CC BY 4.0")
        loop = '<object id="2"><components><component objectid="2"/></components></object>'
        self.assertIn("inside themselves", self.refuse("loop.3mf", samples.threemf(loop, '<item objectid="2"/>')))
        self.assertIn("does not hold it", self.refuse("gone.3mf", samples.threemf(tree, '<item objectid="3"/>', files=far)))
        self.assertIn("has no 3D/Objects/a.model", self.refuse("gone.3mf", samples.threemf(tree, '<item objectid="2"/>')).replace("/3D", "3D"))
        self.assertIn("lists no object", self.refuse("none.3mf", samples.threemf(samples.printed(), "")))
        self.assertIn("only a lattice of beams", self.refuse("beams.3mf", samples.threemf(
            '<object id="1"><mesh><vertices><vertex x="0" y="0" z="0"/></vertices><triangles/><beamlattice/></mesh></object>', '<item objectid="1"/>')))
        self.assertIn("a colour that does not exist", self.refuse("odd.3mf", samples.threemf(
            '<basematerials id="5"><base name="Wood" displaycolor="#808080"/></basematerials>' + samples.printed(faces='pid="5" p1="4"'), '<item objectid="1"/>')))


class Recording(More):
    def test_a_recording_bends_a_character_of_any_size(self):
        base = self.put("man.glb", self.open("man.fbx", samples.fbx(skinned=True, clips=("Stand",))))
        for name, data in (("dance.bvh", samples.bvh()), ("metres.bvh", samples.bvh(size=.01)), ("windows.bvh", samples.bvh().replace(b"\n", b"\r\n")), ("slow.bvh", samples.bvh(frames=31, pace=1 / 30))):
            with self.subTest(name):
                out, _, note = intake.convert(self.home, name if self.put(name, data) else name, base, "--slot")
                self.assertTrue(note["joined"])
                self.assertEqual(self.inspect(out)["clips"], ["Stand", Path(name).stem])
                self.assertAlmostEqual(self.length(out), 1, 3)
                self.bends(out, "1")
        self.assertIn("only movements", self.refuse("dance.bvh"))

    def length(self, out):
        glb = adopt_glb.Glb(out)
        return max(max(glb.values(s["input"])[0]) for s in glb.list("animations")[-1]["samplers"])

    def test_the_length_of_a_unit(self):
        import intake_bvh
        for size, unit in ((1, "centimetre"), (.01, "metre"), (1 / 2.54, "inch"), (10, "millimetre"), (.17, "CMU")):
            found = intake_bvh.read_bvh(samples.bvh(size=size), None)
            self.assertIn(unit, found.notes[0])
            self.assertEqual(found.clips[0][0], "Take 001")
            self.assertIn("m tall", found.notes[0])
        self.assertIn("no usual unit", intake_bvh.read_bvh(samples.bvh(size=500), None).notes[0])
        self.assertEqual(len(intake_bvh.read_bvh(samples.bvh(order="Yrotation Xrotation Zrotation"), None).clips), 1)

    def test_the_names_of_other_studios(self):
        import intake_bvh
        self.assertEqual(intake_bvh.usual(["hip", "abdomen", "lThigh", "rShldr", "rIndex2", "tail"]), ["Hips", "Spine", "LeftUpLeg", "RightArm", "RightHandIndex2", "tail"])
        self.assertEqual(intake_bvh.usual(["Hips", "Chest", "LeftShoulder", "LeftElbow", "LeftHip", "LeftKnee"]), ["Hips", "Spine", "LeftArm", "LeftForeArm", "LeftUpLeg", "LeftLeg"])
        self.assertIsNone(intake_bvh.usual(["Hips", "LeftUpLeg", "LeftShoulder", "LeftArm"]))

    def test_cut_and_damaged_recordings(self):
        whole = samples.bvh()
        for data, word in ((whole[:len(whole) // 2], "cut off"), (whole[:90], "cut off"), (whole.replace(b"OFFSET 0 85", b"OFFSET 0 a"), "damaged place"), (whole.replace(b"Frame Time: 0", b"Frame Time: -"), "no usable time"),
                           (whole.replace(b"JOINT", b"JOIN"), "damaged near"), (whole.replace(b" 45.", b" x45.", 1), "no number"), (whole.replace(b"CHANNELS 3", b"CHANNELS 9"), "damaged")):
            self.assertIn(word, self.refuse("bad.bvh", data))


class Person(More):
    def person(self, version):
        return samples.vrm(self.open("man.fbx", samples.fbx(skinned=True, clips=("Stand",))), version)

    def test_a_person_with_joints_that_clips_know_and_rights(self):
        for version, words in (("1.0", "Mira. By Ada, Ben. https://vrm.dev/licenses/1.0/. Commercial use: personal non profit. Passing it on: not allowed"),
                               ("0", "Mira. By Ada. CC_BY_NC. Commercial use: disallow")):
            with self.subTest(version):
                raw = self.person(version)
                out = self.open("Mira.vrm", raw)
                self.assertEqual(self.note["opened"]["format"], "VRM " + version)
                self.assertEqual({n["name"] for n in self.glb.list("nodes")} & {"Hips", "Spine", "J_Bip_C_Hips"}, {"Hips", "Spine"})
                self.assertIn("swinging of hair", " ".join(self.note["left_out"]))
                self.assertIn("faces (happy, aa, Wink)" if version == "1.0" else "faces (Joy)", " ".join(self.note["left_out"]))
                self.assertEqual(origins.of_file("Mira.vrm", raw), words)
                front = self.spine(out)[1]
                self.assertEqual(front, [1, 0, 0] if version == "1.0" else [-1, 0, 0], "Old ones look backwards in the file")
                base = self.put("Mira.glb", out)
                self.put("dance.bvh", samples.bvh())
                both, _, note = intake.convert(self.home, "dance.bvh", base, "--slot")
                self.assertTrue(note["joined"])
                self.assertEqual(len(self.inspect(both)["clips"]), 2)

    def test_studio_reads_a_person_in_the_same_way(self):
        source = self.put("Mira.vrm", self.person("0"))
        run = subprocess.run([sys.executable, "-B", ROOT / "tools/adopt_glb.py", source, self.home / "out.glb"], capture_output=True, text=True)
        said = json.loads(run.stdout)
        self.assertIn("looked backwards", " ".join(said["changed"]))
        self.assertEqual((self.home / "out.glb").read_bytes(), self.open("Mira.vrm"))
        self.assertIn("CC_BY_NC", json.loads(zipfile.ZipFile(self.home / "out.glb.source.zip").read(origins.NAME))["sources"][0]["rights"])


class Damage(More):
    def test_random_damage_never_ends_in_a_crash(self):
        dice, person = random.Random(9), Person.person(self, "0")
        printed = samples.threemf('<basematerials id="5"><base name="Wood" displaycolor="#808080"/></basematerials>' + samples.printed(more='pid="5" pindex="0"'), '<item objectid="1"/>')
        for name, data in {"a.fbx": samples.fbx6(True, skinned=True, clips=("A",)), "b.fbx": samples.fbx6(False, skinned=True, clips=("A",)), "a.dae": samples.dae(skinned=True, clip="A"),
                           "a.bvh": samples.bvh(frames=9), "a.3mf": printed, "a.vrm": person}.items():
            for turn in range(6):
                raw = bytearray(data)
                for _ in range(1 + turn * 3):
                    raw[dice.randrange(40, len(raw))] = dice.randrange(32, 127) if name in ("a.fbx", "a.dae", "a.bvh") else dice.randrange(256)
                self.put(name, raw)
                try:
                    intake.convert(self.home, name)
                except ValueError as error:
                    self.assertNotIn("does not know (", str(error), f"{name}, turn {turn}")


if __name__ == "__main__":
    unittest.main()
