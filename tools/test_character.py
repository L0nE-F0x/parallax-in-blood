#!/usr/bin/env python3
"""Checks for tools/character.py. Run: python3 tools/test_character.py"""
import contextlib
import io
import json
from math import sqrt
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import character as maker
import prepare_glb
from character_mesh import TAU, Clay, Shape, add, cos, cross, dot, pi, sin, sub, turn

SAMPLES = [
    dict(kind="humanoid", name="Rowan", features={"hair": "spiky"}, accessories=["scarf", "sword"]),
    dict(kind="humanoid", mood="calm", features={"hair": "bob", "outfit": "robe"}, accessories=["wizard_hat", "staff"]),
    dict(kind="humanoid", mood="fierce", features={"hair": "none", "outfit": "armor", "ears": "horns"}, accessories=["helmet", "shield", "sword", "cape", "bow"], proportions={"width": 1.6, "legs": 1.6}),
    dict(kind="humanoid", mood="shy", features={"hair": "ponytail", "outfit": "overalls", "ears": "elf"}, accessories=["backpack", "lantern", "goggles", "bell", "flower"], proportions={"head": 0.6, "arms": 1.6}),
    dict(kind="humanoid", mood="sleepy", features={"hair": "mohawk", "ears": "cat", "tail": "thin"}, accessories=["glasses", "wings", "crown"], proportions={"head": 1.6, "legs": 0.6, "width": 0.6, "body": 0.6, "arms": 0.6}),
    dict(kind="humanoid", features={"hair": "none", "ears": "bunny", "tail": "stub"}, accessories=["cap"]),
    dict(kind="humanoid", features={"hair": "none", "ears": "fox", "tail": "fluffy"}),
    dict(kind="humanoid", features={"hair": "none", "ears": "floppy"}),
    dict(kind="humanoid", features={"hair": "short", "ears": "round"}),
    dict(kind="quadruped", features={"ears": "horns", "pattern": "belly"}, accessories=["crown"]),
    dict(kind="quadruped", features={"ears": "cat"}, accessories=["wizard_hat"]),
    dict(kind="quadruped", features={"ears": "bunny", "tail": "stub"}),
    dict(kind="quadruped", features={"ears": "elf"}, accessories=["flower", "goggles"]),
    dict(kind="quadruped", features={"pattern": "socks"}, accessories=["scarf", "cap", "glasses"]),
    dict(kind="quadruped", mood="fierce", features={"pattern": "stripes", "ears": "round", "tail": "thin"}, accessories=["cape"], proportions={"width": 1.6, "legs": 0.6}),
    dict(kind="quadruped", mood="shy", features={"pattern": "spots", "ears": "floppy", "tail": "stub", "muzzle": "long"}, accessories=["backpack", "bell"]),
    dict(kind="quadruped", mood="sleepy", features={"pattern": "plain", "ears": "none", "tail": "none"}, accessories=["wings", "bow"], proportions={"legs": 1.6, "arms": 1.6, "body": 1.6}),
    dict(kind="bird", accessories=["bow"]),
    dict(kind="bird", mood="calm", features={"beak": "hook", "pattern": "mask", "crest": "none"}, accessories=["glasses", "scarf", "wizard_hat"], proportions={"legs": 1.6}),
    dict(kind="bird", mood="fierce", features={"beak": "long", "crest": "plume", "pattern": "plain"}, accessories=["cape"], proportions={"head": 1.6, "arms": 1.6}),
    dict(kind="bird", features={"beak": "duck"}, accessories=["backpack", "goggles"]),
    dict(kind="blob"),
    dict(kind="blob", features={"top": "none"}, accessories=["crown", "bow"]),
    dict(kind="blob", mood="sleepy", features={"top": "mushroom", "shape": "round", "feet": "stubs"}),
    dict(kind="blob", mood="fierce", features={"top": "horns", "shape": "tall"}, accessories=["cape", "helmet"]),
    dict(kind="blob", features={"top": "antenna"}, accessories=["scarf", "glasses", "backpack"], proportions={"width": 1.6, "body": 0.6}),
]


def read(glb):
    doc, tail = maker._chunks(glb)
    data = tail[8:]

    def rows(index):
        a = doc["accessors"][index]
        view = doc["bufferViews"][a["bufferView"]]
        width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        kind = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}[a["componentType"]]
        flat = struct.unpack_from(f"<{a['count'] * width}{kind}", data, view["byteOffset"])
        return [flat[i:i + width] for i in range(0, len(flat), width)]

    return doc, rows


def world(doc, rows, clip, frame, name):
    """Position of a joint, from the file alone."""
    parents = {c: i for i, n in enumerate(doc["nodes"]) for c in n.get("children", [])}
    tracks = {}
    for channel in clip["channels"]:
        values = rows(clip["samplers"][channel["sampler"]]["output"])
        t = channel["target"]
        tracks[t["node"], t["path"]] = values[min(frame, len(values) - 1)]
    node = next(i for i, n in enumerate(doc["nodes"]) if n["name"] == name)
    p = (0.0, 0.0, 0.0)
    while node is not None:
        row = doc["nodes"][node]
        scale = tracks.get((node, "scale"), (1, 1, 1))
        p = turn(tracks.get((node, "rotation"), (0, 0, 0, 1)), tuple(a * b for a, b in zip(p, scale)))
        p = add(p, tracks.get((node, "translation"), row.get("translation", (0, 0, 0))))
        node = parents.get(node)
    return p


class Characters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.made = [maker.make_character(**spec) for spec in SAMPLES]

    def test_samples_use_every_choice(self):
        seen = {(r["spec"]["kind"], k, v) for _, r in self.made for k, v in r["spec"]["features"].items()}
        self.assertEqual({(kind, k, v) for kind, table in maker.FEATURES.items() for k, row in table.items() for v in row} - seen, set())
        self.assertEqual(set(maker.ACCESSORIES) - {a for _, r in self.made for a in r["spec"]["accessories"]}, set())
        self.assertEqual(set(maker.MOODS) - {r["spec"]["mood"] for _, r in self.made}, set())

    def test_same_description_same_bytes(self):
        self.assertEqual(maker.make_character(**SAMPLES[0])[0], self.made[0][0])

    def test_files_are_sound(self):
        for spec, (glb, report) in zip(SAMPLES, self.made):
            with self.subTest(spec):
                doc, rows = read(glb)
                self.assertEqual(maker.clip_names(glb), list(maker.STATES)[:8] + ["run"])
                self.assertEqual(report["bytes"], len(glb))
                self.assertLess(len(glb), 2_000_000)
                self.assertLess(report["vertices"], 40000)
                self.assertLessEqual(report["joints"], 64)
                self.assertTrue(0.3 < report["height"] < 2.2, report["height"])
                skin = doc["skins"][0]
                self.assertEqual(len(rows(skin["inverseBindMatrices"])), len(skin["joints"]))
                low = 9
                for part in doc["meshes"][0]["primitives"]:
                    a = part["attributes"]
                    points, normals = rows(a["POSITION"]), rows(a["NORMAL"])
                    low = min(low, min(p[1] for p in points))
                    self.assertTrue(all(sum(w) == 65535 for w in rows(a["WEIGHTS_0"])))
                    self.assertTrue(all(max(j) < len(skin["joints"]) for j in rows(a["JOINTS_0"])))
                    self.assertTrue(all(abs(dot(n, n) - 1) < 1e-3 for n in normals))
                    self.assertLess(max(i for i, in rows(part["indices"])), len(points))
                self.assertLess(abs(low), 0.03, "The character does not stand on the ground.")

    def test_loops_close(self):
        for spec, (glb, _) in zip(SAMPLES, self.made):
            doc, rows = read(glb)
            for clip in doc["animations"]:
                if clip["name"] not in ("idle", "move", "cheer", "run"):
                    continue
                for channel in clip["channels"]:
                    values = rows(clip["samplers"][channel["sampler"]]["output"])
                    a, b = values[0], values[-1]
                    if channel["target"]["path"] == "rotation" and dot4(a, b) < 0:
                        b = tuple(-v for v in b)
                    gap = max(abs(x - y) for x, y in zip(a, b))
                    self.assertLess(gap, 0.02, (spec["kind"], clip["name"], doc["nodes"][channel["target"]["node"]]["name"], channel["target"]["path"]))

    def test_standing_feet_move_at_the_stored_stride(self):
        feet = {"humanoid": "leg3L", "quadruped": "back3L", "bird": "leg3L", "blob": "body"}
        for spec, (glb, report) in zip(SAMPLES, self.made):
            doc, rows = read(glb)
            own = doc["asset"]["extras"]["parallax"]
            for name, stride in (("move", own["stride"]), ("run", own["run_stride"])):
                with self.subTest(kind=spec["kind"], clip=name, name=spec):
                    clip = next(c for c in doc["animations"] if c["name"] == name)
                    seconds = report["seconds"][name]
                    count = max(len(rows(s["output"])) for s in clip["samplers"]) - 1
                    # Every one of these feet stands for more than the first fifth of its cycle.
                    path = [world(doc, rows, clip, f, feet[spec["kind"]]) for f in range(max(3, count // 5) + 1)]
                    speeds = [(a[2] - b[2]) * count / seconds for a, b in zip(path, path[1:])]
                    for v in speeds:
                        self.assertAlmostEqual(v * seconds / stride, 1, delta=0.03)

    def test_soles_hang_on_their_feet_alone(self):
        """A sole that the shin pulls along slides and tilts under every step."""
        seen = 0
        for spec, (glb, _) in zip(SAMPLES, self.made):
            doc, rows = read(glb)
            names = [doc["nodes"][j]["name"] for j in doc["skins"][0]["joints"]]
            feet = {i for i, n in enumerate(names) if n[-2:] in ("3L", "3R")}
            for part in doc["meshes"][0]["primitives"]:
                a = part["attributes"]
                for p, joints, weights in zip(rows(a["POSITION"]), rows(a["JOINTS_0"]), rows(a["WEIGHTS_0"])):
                    share = sum(w for j, w in zip(joints, weights) if j in feet) / 65535
                    if p[1] < 0.004 and share > 0.3:
                        seen += 1
                        self.assertGreater(share, 0.95, (spec, p))
        self.assertGreater(seen, 1000)

    def test_no_foot_swings_through_its_hip(self):
        """Closer than a knee can fold, the whole leg whirls over the top."""
        for spec, (glb, _) in zip(SAMPLES, self.made):
            doc, rows = read(glb)
            names = [n.get("name", "") for n in doc["nodes"]]
            legs = [(n, n[:-1] + "2" + n[-1], n[:-1] + "3" + n[-1]) for n in ("legL", "legR", "frontL", "frontR", "backL", "backR") if n in names]
            for clip in doc["animations"]:
                if not legs or clip["name"] not in ("idle", "move", "run", "cheer"):
                    continue
                count = max(len(rows(s["output"])) for s in clip["samplers"])
                for hip, knee, ankle in legs:
                    long = sum(sqrt(dot(v, v)) for v in (doc["nodes"][names.index(j)]["translation"] for j in (knee, ankle)))
                    for f in range(0, count, 2):
                        way = sub(world(doc, rows, clip, f, ankle), world(doc, rows, clip, f, hip))
                        self.assertGreater(sqrt(dot(way, way)) / long, 0.38, (spec, clip["name"], hip, f))

    def test_shapes_face_outwards(self):
        white, soft = (1, 1, 1), Clay()
        soft.ball((0, 0, 0), 0.2, "j", white)
        soft.limb((0, 0, 0), (0, 0.3, 0), 0.1, 0.05, "j", white)
        ring = [(sin(TAU * i / 20), 0, cos(TAU * i / 20)) for i in range(20)]
        for make, least in (
                (lambda s: s.ball((1, 2, 3), 1, white, "j"), 3.9), (lambda s: s.tube([(0, 0, 0), (0, 0, 1), (0, 0.3, 2)], 0.3, white, "j"), 0.5),
                (lambda s: s.tube(ring, 0.2, white, "j", closed=True), 0.7), (lambda s: s.lathe([(0, 0), (1, 0), (1, 1), (0, 1)], (0, 0, 0), white, "j"), 3.0),
                (lambda s: s.slab([(1, -1), (1, 1), (-1, 1), (-1, -1)], 0.5, (0, 0, 0), (0, 0, 0, 1), white, "j"), 3.3), (lambda s: s.clay(soft), 4 / 3 * pi * 0.008)):
            shape = Shape()
            make(shape)
            volume = 0
            for f in sum(shape.faces.values(), []):
                a, b, c = (shape.points[i] for i in f)
                volume += dot(a, cross(b, c)) / 6
                self.assertGreaterEqual(dot(cross(sub(b, a), sub(c, a)), shape.normals[f[0]]), -1e-9)
            self.assertGreater(volume, least)

    def test_overalls_stay_off_the_head(self):
        for size in ({}, {"head": 1.6, "body": 0.6}, {"head": 0.6, "body": 1.6, "width": 1.6}, {"width": 0.6}):
            with self.subTest(size):
                doc, rows = read(maker.make_character(kind="humanoid", colors={"outfit": "#ff0000", "accent": "#00ff00"},
                                                      features={"outfit": "overalls", "hair": "none"}, proportions=size)[0])
                chin = world(doc, rows, {"channels": []}, 0, "head")[1]
                chest = world(doc, rows, {"channels": []}, 0, "chest")[1]
                red = [p for mesh in doc["meshes"] for part in mesh["primitives"]
                       for p, c in zip(rows(part["attributes"]["POSITION"]), rows(part["attributes"]["COLOR_0"]))
                       if c[0] > 60000 and c[1] < 3000 and c[2] < 3000]
                self.assertLess(max(p[1] for p in red), chin + .035)  # a strap lies on the shoulder
                self.assertGreater(max(p[1] for p in red), chest)  # over the shoulders, not only a bib

    def test_the_body_has_no_steps(self):
        # A step in the surface shows as a torn crease, as once in the armpits.
        clays, old = [], Shape.clay
        with mock.patch.object(Shape, "clay", lambda shape, clay, *a, **k: (clays.append(clay), old(shape, clay, *a, **k))[1]):
            for kind in ("humanoid", "quadruped", "bird", "blob"):
                maker.make_character(kind=kind)
        dice, near = random.Random(1), 0
        for clay in (c for c in clays if len({part[0] for part in c.parts}) > 2):
            for _ in range(7000):
                p = [dice.uniform(-.2, .2), dice.uniform(0, .5), dice.uniform(-.2, .2)]
                value = clay.at(*p)
                if abs(value) < .01:
                    near += 1
                    self.assertLess(abs(clay.at(*(c + dice.uniform(-1e-4, 1e-4) for c in p)) - value), 4e-4, p)
        self.assertGreater(near, 2000)

    def test_clothes_end_in_a_sharp_line(self):
        for outfit in ("tunic", "robe", "armor", "overalls"):
            doc, rows = read(maker.make_character(kind="humanoid", features={"outfit": outfit, "hair": "none"}, colors={
                "main": "#00ff00", "outfit": "#ff0000", "second": "#0000ff", "dark": "#000000", "accent": "#ffffff"})[0])
            for part in (p for mesh in doc["meshes"] for p in mesh["primitives"]):
                colors, index = rows(part["attributes"]["COLOR_0"]), [i[0] for i in rows(part["indices"])]
                top = max(max(c[:3]) for c in colors)
                skin, cloth = ({i for i, c in enumerate(colors) if c[k] > .7 * top and max(c[1 - k], c[2]) < .3 * top} for k in (1, 0))
                for t in zip(*[iter(index)] * 3):
                    self.assertFalse(skin.intersection(t) and cloth.intersection(t), f"{outfit}: skin runs into cloth")

    def test_bad_descriptions_say_what_to_change(self):
        for spec, words in (
                (dict(kind="dragon"), "kind must be one of humanoid"), (dict(kind="blob", name=""), "name must be"), (dict(kind="blob", name="a\nb"), "name must be"),
                (dict(kind="bird", mood="angry"), "mood must be one of"), (dict(kind="bird", colors={"main": "red"}), "colors.main must look like"),
                (dict(kind="bird", colors={"wing": "#ffffff"}), "colors has no 'wing'"), (dict(kind="bird", colors=["#ffffff"]), "colors must be an object"),
                (dict(kind="bird", features={"hair": "short"}), "features of a bird has no 'hair'"), (dict(kind="humanoid", features={"hair": "long"}), "features.hair of a humanoid must be one of none"),
                (dict(kind="humanoid", features={"hair": ["x"]}), "features.hair"), (dict(kind="humanoid", accessories="cap"), "accessories must be a list"),
                (dict(kind="humanoid", accessories=["cap", "crown"]), "'cap' and 'crown' both go on the head"), (dict(kind="humanoid", accessories=["jetpack"]), "no accessory 'jetpack'"),
                (dict(kind="blob", accessories=["sword"]), "A blob has no hands"), (dict(kind="blob", proportions={"head": 3}), "proportions.head must be a number"),
                (dict(kind="blob", proportions={"head": float("nan")}), "proportions.head"), (dict(kind="blob", proportions={"head": True}), "proportions.head"), (dict(kind=["blob"]), "kind must be one of")):
            with self.subTest(spec), self.assertRaises(maker.CharacterError) as caught:
                maker.check_character(**spec)
            self.assertIn(words, str(caught.exception))

    def test_binding_clips(self):
        glb = next(glb for glb, r in self.made if r["spec"]["kind"] == "blob")
        own = lambda data: read(data)[0]["asset"]["extras"]["parallax"]
        out = maker.bind_clips(glb, {"attack": "hurt", "die": None, "move": ""}, stride=2, yaw=-90)
        self.assertEqual((own(out)["clips"]["attack"], own(out)["clips"]["die"], own(out)["stride"], own(out)["yaw"]), ("hurt", None, 2, -90))
        self.assertNotIn("move", own(out)["clips"])
        self.assertEqual(own(out)["run_stride"], own(glb)["run_stride"])
        self.assertEqual(maker.bind_clips(out, {}), out)
        self.assertEqual(maker._chunks(out)[1], maker._chunks(glb)[1])
        self.assertEqual(maker.clip_names(out), maker.clip_names(glb))
        for args, words in (((glb, {"attack": "Bite"}), "no clip 'Bite'"), ((glb, {"fly": "idle"}), "clips has no 'fly'"), ((glb, None, -1), "stride"), ((glb, None, None, 400), "yaw"),
                            ((glb[:-1],), "damaged"), ((b"glTF",), "binary glTF"), ((glb, {"attack": ["idle"]}), "no clip")):
            with self.subTest(words), self.assertRaises(maker.CharacterError) as caught:
                maker.bind_clips(*args)
            self.assertIn(words, str(caught.exception))

    def test_it_also_works_as_a_package(self):
        # Other tools import it as tools.character, which has its own import lines.
        code = "from tools.character import make_character\nfor kind in ('humanoid', 'quadruped', 'bird', 'blob'): make_character(kind=kind)"
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-300:])

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            spec, out = Path(folder, "a.json"), Path(folder, "a.glb")
            spec.write_text(json.dumps({"kind": "blob"}))
            run = lambda *args: subprocess.run([sys.executable, "-B", str(ROOT / "tools/character.py"), *map(str, args)], capture_output=True, text=True)
            self.assertEqual(json.loads(run(spec, out).stdout)["bytes"], out.stat().st_size)
            again = run(spec, out)
            self.assertEqual(again.returncode, 1)
            self.assertIn("exists", again.stderr)
            spec.write_text('{"kind":"blob","wheels":4}')
            self.assertIn("any of kind, name", run(spec, Path(folder, "b.glb")).stderr)
            self.assertEqual(json.loads(run("--schema").stdout), maker.SCHEMA)

    @unittest.skipUnless((ROOT / "bin/character").exists(), "bin/character is not built")
    def test_the_engine_reads_them(self):
        with tempfile.TemporaryDirectory() as folder:
            for spec, (glb, report) in zip(SAMPLES, self.made):
                with self.subTest(spec):
                    path = Path(folder, "c.glb")
                    path.write_bytes(glb)
                    seen = json.loads(subprocess.run([str(ROOT / "bin/character"), "inspect", str(path)], capture_output=True, check=True).stdout)
                    self.assertEqual((seen["vertices"], seen["triangles"]), (report["vertices"], report["triangles"]))
                    # Joints without skin of their own are folded away.
                    self.assertLessEqual(report["joints"] - seen["joints"], 1)
                    self.assertEqual({k: v["clip"] for k, v in seen["states"].items()}, {k: k for k in maker.STATES})
                    own = read(glb)[0]["asset"]["extras"]["parallax"]
                    ratio = own["stride"] / own["run_stride"]
                    self.assertAlmostEqual(seen["states"]["move"]["stride"] / seen["states"]["run"]["stride"], ratio, places=3)

    def test_a_moved_part_is_noticed(self):
        doc = prepare_glb.read_doc(ROOT / "tools/rigs/tinker.glb")
        there = prepare_glb.loose_parts(doc)
        self.assertEqual(len(there), 1)
        self.assertTrue(prepare_glb.same_places(there, [[v + 1e-4 for v in there[0]]]))
        self.assertFalse(prepare_glb.same_places(there, [[there[0][0], there[0][1] + .1, there[0][2]]]))
        self.assertFalse(prepare_glb.same_places(there, []))
        self.assertFalse(prepare_glb.same_places([], there))

    @unittest.skipUnless((ROOT / "bin/character").exists() and shutil.which("blender"), "needs bin/character and Blender")
    def test_blender_keeps_a_character(self):
        """Centimetre bones, a loose part on a bone and stored choices survive."""
        see = lambda path: json.loads(subprocess.run([str(ROOT / "bin/character"), "inspect", str(path)], capture_output=True, check=True).stdout)
        with tempfile.TemporaryDirectory() as folder:
            source, home = Path(folder, "in.glb"), Path(folder, "imports")
            shutil.copy(ROOT / "tools/rigs/tinker.glb", source)
            prepare_glb.carry_choices(source, {"clips": {"jump": "Armature|Victory"}, "yaw": 90})
            old, argv = prepare_glb.IMPORTS, sys.argv
            prepare_glb.IMPORTS, sys.argv = home, ["prepare_glb.py", str(source), "--name", "out"]
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    prepare_glb.main()
            finally:
                prepare_glb.IMPORTS, sys.argv = old, argv
            before, after = see(source), see(home / "out.glb")
            self.assertEqual(after["states"]["jump"]["clip"], "Armature|Victory")
            self.assertEqual({k: v["clip"] for k, v in before["states"].items()}, {k: v["clip"] for k, v in after["states"].items()})
            self.assertAlmostEqual(before["radius"], after["radius"], places=3)
            for state in before["states"]:
                self.assertAlmostEqual(before["states"][state]["seconds"], after["states"][state]["seconds"], places=3)


def dot4(a, b): return sum(x * y for x, y in zip(a, b))


if __name__ == "__main__":
    unittest.main()
