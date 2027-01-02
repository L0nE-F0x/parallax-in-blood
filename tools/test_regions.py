import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_scene
import project_mcp as pm
import region_world
import regions as rg

SDK = Path(__file__).resolve().parents[1]
TOOL = SDK / "tools/regions.py"


def digests(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}


class RegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="px-regions-")
        cls.base = Path(cls.temp.name) / "base"
        cls.run_tool(cls, "generate", cls.base, "--side", "4", "--seed", "3")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_tool(self, *args, text=None):
        return subprocess.run([sys.executable, "-I", "-B", TOOL, *map(str, args)], input=text,
                              capture_output=True, text=True)

    def setUp(self):
        self.root = Path(self.temp.name) / self._testMethodName
        shutil.copytree(self.base, self.root)
        self.folder = self.root / "scene.world"

    def world(self):
        return rg.Regions(self.root)

    def test_generator_is_deterministic_and_valid(self):
        again = Path(self.temp.name) / "again"
        self.assertEqual(self.run_tool("generate", again, "--side", "4", "--seed", "3").returncode, 0)
        self.assertEqual(digests(self.folder), digests(again / "scene.world"))
        self.assertEqual(self.world().problems(), [])
        self.assertNotEqual(self.run_tool("generate", again, "--side", "4").returncode, 0)

    def checkpoint(self, root, ident):
        path = root.with_suffix(".pxrm")
        result = subprocess.run([SDK / "bin/parallax", "--world", root, "--remove-placement", f"0,0,{ident}",
                                 "--save-changes", path], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return path

    def test_bake_fails_closed_and_never_replaces_a_destination(self):
        ident = self.world().read((0, 0))[0].items[0]["id"]
        checkpoint = self.checkpoint(self.root, ident)
        data = checkpoint.read_bytes()
        out = self.root.parent / "Refused"
        args = ("bake", self.root, checkpoint, "--out", out)
        before = digests(self.folder)
        for bad in (data[:30], data[:-1] + bytes([data[-1] ^ 1]), data + bytes(1100)):
            checkpoint.write_bytes(bad)
            self.assertEqual(self.run_tool(*args).returncode, 2)
            self.assertFalse(out.exists())
        checkpoint.write_bytes(data)
        self.assertEqual(self.run_tool(*args, "--revision", "0" * 64).returncode, 2)
        self.assertEqual(self.run_tool("bake", self.root, checkpoint, "--out", self.root / "Inside").returncode, 2)
        link = self.root / "foreign"
        link.symlink_to(self.base)
        self.assertEqual(self.run_tool(*args).returncode, 2)
        link.unlink()
        with patch.object(rg.player, "publish", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                rg.bake(self.world(), checkpoint, out)
        self.assertFalse(out.exists())
        self.assertFalse(list(out.parent.glob(".regions-bake-*")))
        out.mkdir()
        self.assertEqual(self.run_tool(*args).returncode, 2)
        self.assertFalse(list(out.iterdir()))
        out.rmdir()
        self.assertEqual(before, digests(self.folder))
        self.world().apply([{"op": "edit", "id": ident, "name": "Updated"}])
        self.assertIn("another world revision", self.run_tool(*args).stderr)
        self.assertFalse(out.exists())

    def test_bake_detects_a_new_import_even_outside_project_revision(self):
        ident = self.world().read((0, 0))[0].items[0]["id"]
        checkpoint = self.checkpoint(self.root, ident)
        out = self.root.parent / "Concurrent"
        original = rg.player.check_world

        def changed(*args):
            original(*args)
            (self.root / "notes.txt").write_text("An unrelated edit.")

        with patch.object(rg.player, "check_world", changed):
            with self.assertRaisesRegex(ValueError, "Source changed"):
                rg.bake(self.world(), checkpoint, out)
        self.assertFalse(out.exists())
        self.assertEqual((self.root / "notes.txt").read_text(), "An unrelated edit.")

    def test_baked_road_reopens_and_the_original_still_blocks_the_player(self):
        import game_tools
        import starter_games
        path, out = self.root.parent / "Road", self.root.parent / "Clear"
        subprocess.run([sys.executable, "-IB", SDK / "tools/px.py", "new", path, "--template", "wide", "--world", "grid"],
                       check=True, stdout=subprocess.DEVNULL, timeout=60)
        blocked = rg.Regions(path)
        ident = blocked.apply([{"op": "add", "slot": 5, "x": 9, "z": -5.75, "height": 7, "name": "Roadblock"}])["added"][0]
        checkpoint = self.checkpoint(path, ident)
        args = ("bake", path, checkpoint, "--out", out)
        before = digests(blocked.folder)
        dry = self.run_tool(*args, "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse(out.exists())
        preview = json.loads(dry.stdout)
        actual = self.run_tool(*args, "--revision", preview["base_revision"])
        self.assertEqual(actual.returncode, 0, actual.stderr)
        report = json.loads(actual.stdout)
        self.assertEqual(report["index"], preview["index"])
        self.assertEqual(report["removed"], [ident])
        self.assertEqual(report["revision"], pm.Project(out).revision)
        self.assertEqual(before, digests(blocked.folder))
        self.assertEqual((path / "parallax.json").read_bytes(), (out / "parallax.json").read_bytes())
        self.assertEqual((path / "scene.pxs").read_bytes(), (out / "scene.pxs").read_bytes())
        changed = digests(out / "scene.world")
        self.assertEqual({k for k in before if before[k] != changed.get(k)}, {"index.pxr", "0_0.pxs"})
        plan = self.root / "walk.json"
        plan.write_text(json.dumps(starter_games.walk(300)))

        def play(root):
            project = pm.Project(root)
            with tempfile.TemporaryDirectory(dir=self.root) as work:
                payload, issues = game_tools.pack(SDK, project, Path(work))
                self.assertFalse(issues)
                return game_tools.play(SDK, "replay", payload, plan, *pm.world_module().folders(project))

        self.assertEqual(play(path)["collected"], 0)
        released = play(out)
        self.assertEqual(released["collected"], 1)
        self.assertEqual(play(out)["digest"], released["digest"])

        # Two levels can start with identical worlds. Only the selected one changes.
        shutil.copytree(blocked.folder, path / "return.world")
        shutil.copyfile(path / "scene.pxs", path / "return.pxs")
        manifest = path / "parallax.json"
        doc = json.loads(manifest.read_bytes())
        doc["levels"] = [{"scene": "scene.pxs", "name": "First"}, {"scene": "return.pxs", "name": "Return"}]
        manifest.write_text(json.dumps(doc))
        several = self.root.parent / "Several"
        result = self.run_tool("bake", path, checkpoint, "--out", several, "--scene", "return.pxs")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((several / "parallax.json").read_bytes(), manifest.read_bytes())
        self.assertEqual(digests(several / "scene.world"), before)
        self.assertEqual(digests(several / "return.world"), changed)

    def test_an_edit_rewrites_one_square_and_the_index(self):
        before = digests(self.folder)
        post = {"x": 5.25, "y": 1.5, "z": 60.04, "height": 7.35, "yaw": 90.5, "pitch": -3, "roll": 2, "slot": 2,
                "solid": False, "shadow": False, "hidden": True, "name": "Post", "group": "Town"}
        result = self.world().apply([{"op": "add", **post}])
        self.assertEqual(result["squares"], [[0, 0]])
        changed = {n for n, h in digests(self.folder).items() if before.get(n) != h}
        self.assertEqual(changed, {"0_0.pxs", "index.pxr"})
        self.assertEqual(self.world().problems(), [])
        # What was written is what comes back, to the centimetre and a tenth of a degree.
        self.assertEqual(self.world().find(5, 60, 1)[0], {"id": result["added"][0], **post})

    def test_places_are_kept_to_the_centimetre(self):
        for value, field, units in ((1.006, "x", 101), (-0.004, "x", 0), (-7.126, "z", -713), (359.96, "yaw", 0), (-90, "yaw", 2700)):
            self.assertEqual(rg.units(value, field), units, (value, field))
        for value, field in ((float("nan"), "x"), (True, "x"), ("1", "x"), (0, "height"), (201, "height"), (181, "roll"), (4161, "x")):
            with self.assertRaises(ValueError):
                rg.units(value, field)

    def test_moving_across_an_edge_and_removing(self):
        world = self.world()
        ident = world.apply([{"op": "add", "x": 60, "z": 0, "height": 3, "slot": 7}])["added"][0]
        before = world.describe()["things"]
        self.assertEqual(world.apply([{"op": "edit", "id": ident, "height": 4}])["squares"], [[0, 0]])
        # The ID stays the same in the other square. Rules and saves can rely on it.
        self.assertEqual(self.world().apply([{"op": "edit", "id": ident, "x": 64}])["squares"], [[0, 0], [1, 0]])
        item = next(i for i in world.find(64, 0, 1) if i["id"] == ident)
        self.assertEqual((item["x"], item["height"], item["slot"]), (64, 4, 7))
        self.assertEqual(world.describe()["things"], before)
        world.apply([{"op": "remove", "id": ident}])
        self.assertEqual(world.describe()["things"], before - 1)
        self.assertEqual(self.world().apply([{"op": "add", "x": 0, "z": 0, "height": 1}])["added"], [ident + 1])
        self.assertEqual(world.problems(), [])

    def test_a_refused_edit_changes_nothing(self):
        before = digests(self.folder)
        good = {"op": "add", "x": 0, "z": 0, "height": 5, "slot": 0}
        for bad, message in (
                ({**good, "x": 5000}, "x must be"), ({**good, "slot": 8}, "slot must be"),
                ({**good, "x": 63, "yaw": 45, "height": 100}, "past its square"), ({**good, "colour": 1}, "Unknown field"),
                ({"op": "add", "x": 1, "z": 1}, "needs x, z and height"), ({**good, "solid": 1}, "true or false"),
                ({"op": "remove", "id": 99999}, "Unknown ID"), ({"op": "remove", "id": 1999999}, "Unknown ID"),
                ({"op": "remove"}, "by its ID"), ({"op": "edit", "id": 1000002}, "changed field"),
                ({**good, "name": "bad/name"}, "")):
            with self.assertRaisesRegex(ValueError, message):
                self.world().apply([good, bad])
        with self.assertRaisesRegex(ValueError, "full"):
            self.world().apply([{**good, "height": 1, "slot": 7}] * 513)
        self.assertEqual(before, digests(self.folder))

    def test_last_world_placement_id(self):
        # A hand-edited square can spend all but one ID without a large world.
        last = 2147483646
        path = self.folder / "0_0.pxs"
        square = rg.Region.parse(path.read_bytes())
        square.items[-1]["id"] = last - 1
        path.write_bytes(square.encode())
        self.world().rebuild()
        self.assertEqual(self.world().describe()["next_id"], last)

        add = {"op": "add", "x": 128, "z": 0, "height": 2, "slot": 7}
        before = digests(self.folder)
        with self.assertRaisesRegex(ValueError, "placement IDs"):
            self.world().apply([{"op": "remove", "id": last - 1}, add, add])
        self.assertEqual(digests(self.folder), before)
        self.assertEqual(self.world().apply([add])["added"], [last])
        self.assertEqual(self.world().describe()["next_id"], last + 1)

        self.world().apply([{"op": "edit", "id": last, "height": 3}])
        self.assertEqual(next(p["height"] for p in self.world().find(128, 0, 1) if p["id"] == last), 3)
        self.world().apply([{"op": "remove", "id": last}])
        before = digests(self.folder)
        with self.assertRaisesRegex(ValueError, "placement IDs"):
            self.world().apply([add])
        self.assertEqual(digests(self.folder), before)
        self.assertEqual(self.world().problems(), [])

    def test_check_names_each_kind_of_damage(self):
        def expect(message):
            self.assertTrue(any(message in p for p in self.world().problems()), self.world().problems())

        path = self.folder / "0_0.pxs"
        raw = path.read_bytes()
        region = rg.Region.parse(raw)
        region.items[0]["height"] += 1
        path.write_bytes(region.encode())
        expect("0_0.pxs does not match")
        path.unlink()
        expect("0_0.pxs is missing")
        path.write_bytes(raw)
        self.assertEqual(self.world().problems(), [])
        extra = self.folder / "9_9.pxs"
        extra.write_bytes(raw)
        expect("9_9.pxs is not in the index")
        expect("is used twice")
        with self.assertRaisesRegex(ValueError, "used twice"):
            self.world().rebuild()
        extra.unlink()
        for name in ("01_0.pxs", "-0_1.pxs", "40_0.pxs", "notes.txt"):
            (self.folder / name).write_bytes(raw)
            self.assertTrue(self.world().problems(), name)
            (self.folder / name).unlink()
        index = self.folder / "index.pxr"
        text = index.read_text()
        index.write_text(text.replace("128 ", "128  ", 1))
        expect("tools/regions.py index PROJECT")
        index.write_text(text.replace("REGIONS 2", "REGIONS 1"))
        expect("early test version")
        first, second, rest = text.split("\n", 2)
        index.write_text("\n".join((first, second.rsplit(" ", 1)[0] + " 1000001", rest)))
        expect("next ID in the index is too low")
        for invalid in (0, 2147483648):
            index.write_text("\n".join((first, second.rsplit(" ", 1)[0] + f" {invalid}", rest)))
            expect("next ID must be")
        index.write_text(text)
        (self.folder / "ground.png").write_bytes(b"not a picture")
        expect("must be a PNG")

    def test_index_repairs_hand_edits(self):
        path = self.folder / "0_0.pxs"
        region = rg.Region.parse(path.read_bytes())
        region.items.pop()
        path.write_bytes(region.encode())
        self.assertEqual(self.run_tool("check", self.root).returncode, 1)
        run = self.run_tool("index", self.root)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.run_tool("check", self.root).returncode, 0)

    def test_one_spelling_for_each_square(self):
        item = {"id": 1, "slot": 300, "x": 125, "y": -50, "z": 6399, "height": 20000, "yaw": 3599, "pitch": -1800, "roll": 1800, "flags": 7}
        raw = rg.Region([{**item, "id": 9, "name": "A b", "group": "Town/Old"}, item]).encode()
        self.assertEqual(raw, b"PARALLAX SQUARE 1\n2 0 0\n1 300 125 -50 6399 20000 3599 -1800 1800 7 - -\n"
                              b"9 300 125 -50 6399 20000 3599 -1800 1800 7 A~b Town/Old\n")
        self.assertEqual(rg.Region.parse(raw).encode(), raw)
        for old, new, message in (
                (b"SQUARE 1", b"SQUARE 2", "version"), (b"2 0 0", b"2 1 0", "counted"), (b"2 0 0", b"2 0 33", "65 rows of 65 heights"),
                (b"2 0 0", b"3 0 0", "counted"), (b"\n9 300", b"\n1 300", "in order"), (b"\n9 300", b"\n9 512", "slot must be"),
                (b" 7 -", b" 8 -", "flags"), (b"6399", b"6400", "z must be from -64 to 63.99"), (b" 125", b" +125", "malformed"), (b"\n", b"\r\n", "line feeds"),
                (b"Town/Old\n", b"Town/Old", "line feeds"), (b"A~b Town/Old", b"A~b", "")):
            with self.assertRaisesRegex(ValueError, message):
                rg.Region.parse(raw.replace(old, new))

    def test_a_model_says_where_it_is_solid(self):
        slab = [((0.1, 0.1, 0.1), [(((0, 0, 0), (4, 0, 0), (0, 2, 0)), ((0, 0, 1),) * 3), (((4, 2, 0), (4, 2, 6), (0, 0, 6)), ((0, 0, 1),) * 3)])]
        m = rg.model(region_world.glb("house", slab, [([0, 0, 0], [4, 2, .2], False), ([1, 0, 2], [2, 9, 3], True)]))
        plain = rg.model(region_world.glb("house", slab))
        # 4 m wide, 2 m tall and 6 m deep. The second shape is cut off at the roof.
        self.assertEqual(m["parts"], [(-10000, 0, -15000, 10000, 10000, -14000, 0), (-5000, 0, -5000, 0, 10000, 0, 1)])
        self.assertEqual({**m, "parts": []}, plain)
        models = [{**v, "roughness": -1, "metallic": 4} for v in (m, plain)]
        self.assertEqual(rg.decode_index(rg.encode_index(models, {}, 5))[0], models)
        with self.assertRaisesRegex(ValueError, "outside the model"):
            rg.model(region_world.glb("house", slab, [([9, 0, 0], [10, 2, .2], False)]))
        with self.assertRaisesRegex(ValueError, "33 collision shapes"):
            rg.model(region_world.glb("house", slab, [([0, 0, 0], [4, 2, .2], False)] * 33))

    @unittest.skipUnless((SDK / "bin" / ("character" + pm.EXT)).is_file(), "Build bin/character")
    def test_an_animated_slot_indexes_its_standing_pose_and_facing(self):
        import character
        hero, _ = character.make_character("humanoid")
        forward = rg.model(hero)
        turned = rg.model(character.bind_clips(hero, yaw=90))
        self.assertNotEqual(forward["half_x"], forward["half_z"])
        self.assertEqual((turned["half_x"], turned["half_z"]), (forward["half_z"], forward["half_x"]))

    @unittest.skipUnless((SDK / "bin" / ("character" + pm.EXT)).is_file(), "Build bin/character")
    def test_unused_legacy_bind_pose_requires_an_exact_match_and_reindex_on_use(self):
        import character
        hero, _ = character.make_character("humanoid")
        next(self.world().project.models()).write_bytes(hero)
        for path in self.folder.glob("*.pxs"):
            path.unlink()
        (self.folder / "0_0.pxs").write_bytes(b"PARALLAX SQUARE 1\n1 0 0\n1000001 1 0 0 0 100 0 0 0 1 - -\n")
        world = self.world()
        models, rows = world.rebuild()
        standing = models[0]
        legacy = {**standing, **rg.model(hero, standing=False)}
        self.assertNotEqual(legacy["half_x"], standing["half_x"])

        def replace(record):
            data = rg.encode_index([record, *models[1:]], rows, world.next_id)
            (self.folder / rg.INDEX).write_bytes(data)
            return data

        data = replace(legacy)
        self.assertEqual(world.problems(), [])
        self.assertEqual((self.folder / rg.INDEX).read_bytes(), data)
        for field in ("half_x", "kib", "maps", "roughness", "metallic"):
            with self.subTest(field=field):
                replace({**legacy, field: legacy[field]+1})
                self.assertIn("Model slot 0 changed", " ".join(world.problems()))
        replace(legacy)
        world.apply([dict(op="add", slot=0, x=7, z=8, height=2)])
        self.assertIn("tools/regions.py index PROJECT", " ".join(world.problems()))
        fixed = self.run_tool("index", self.root)
        self.assertEqual(fixed.returncode, 0, fixed.stderr)
        self.assertEqual(world.index()[0][0], standing)
        self.assertEqual(world.problems(), [])

    def test_every_picture_counts_and_an_older_index_stays_valid(self):
        path = next(self.world().project.models())
        raw = path.read_bytes()
        size, = struct.unpack_from("<I", raw, 12)
        doc, rest = json.loads(raw[20:20 + size]), raw[20 + size:]
        surface = doc["materials"][0]["pbrMetallicRoughness"]
        doc["materials"][0].update(normalTexture=surface["baseColorTexture"], emissiveTexture=surface["baseColorTexture"])
        text = json.dumps(doc).encode()
        text += b" " * (-len(text) % 4)
        raw = b"glTF" + struct.pack("<3I", 2, 20 + len(text) + len(rest), len(text)) + b"JSON" + text + rest
        path.write_bytes(raw)
        now, then = rg.model(raw), rg.model(raw, pictures=rg.PICTURES[:2])
        # The same image as relief, as colour and as glow lies on the GPU three times.
        self.assertGreater(now["maps"], then["maps"] * 3 // 2)
        world = self.world()
        models, rows = world.rebuild()
        self.assertEqual(models[0]["maps"], now["maps"])
        self.assertEqual(world.problems(), [])
        older = [{**m, "maps": rg.model(p.read_bytes(), pictures=rg.PICTURES[:2])["maps"]} for m, p in zip(models, world.project.models())]
        (self.folder / rg.INDEX).write_bytes(rg.encode_index(older, rows, world.next_id))
        self.assertEqual(world.problems(), [])

    def test_bounds_hold_a_leaning_thing(self):
        m = {"half_x": 5000, "half_z": 1000}
        for turn, want in (({}, [(-1, 1), (0, 2), (-.2, .2)]), ({"yaw": 900}, [(-.2, .2), (0, 2), (-1, 1)]),
                           ({"pitch": 900}, [(-1, 1), (-.2, .2), (0, 2)]), ({"roll": 900}, [(-2, 0), (-1, 1), (-.2, .2)])):
            for (a, b), (c, d) in zip(rg.shape(m, {"height": 200, **turn}), want):
                self.assertAlmostEqual(a, c)
                self.assertAlmostEqual(b, d)

    def garden(self):
        """A game with one of everything that decides whether a thing may leave the scene."""
        project = pm.Project(self.root)
        scene = pm.Scene.parse((SDK / "play/samples/minimal.pxs").read_bytes(), 8)
        at = max(i["id"] for i in scene.instances)
        plain = {**game_scene.tables().defaults("components"), "role": "wall"}
        for n, part in enumerate((None, plain, {**plain, "health": 3}, None, {**plain, "tint": "#0000ff"}, None), 1):
            scene.instances.append({"x": n * 40 - 100, "z": n, "height": 2, "yaw": 90, "slot": 0, "id": at + n, "name": f"Thing {n}"})
            if part:
                scene.game.components[at + n] = part
        scene.game.rules.append({**game_scene.tables().defaults("rules"), "event": "start", "action": "hide", "object": at + 4})
        scene.next_id = at + 7
        (self.root / "scene.pxs").write_bytes(scene.encode())
        shutil.rmtree(self.folder)
        (self.root / "parallax.json").write_text(json.dumps({**project.doc, "play": "game"}))
        return at

    def test_a_scene_grows_and_keeps_what_acts(self):
        at = self.garden()
        before = {i["id"]: i for i in self.world().scene.instances}
        run = self.run_tool("grow", self.root)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["moved"], 3)
        world = self.world()
        # The breakable wall, the coloured wall and the thing that a rule hides stay.
        self.assertEqual({i["id"] for i in world.scene.instances}, set(before) - {at + 1, at + 2, at + 6})
        self.assertEqual({at + 2, at + 3, at + 5} & set(world.scene.game.components), {at + 3, at + 5})
        self.assertEqual((world.scene.game.rules[-1]["object"], world.scene.next_id), (at + 4, at + 7))
        moved = {i["id"]: i for i in world.find(0, 0, 900)}
        self.assertEqual(set(moved), {at + 1, at + 2, at + 6})
        for ident, item in moved.items():
            self.assertEqual({k: item[k] for k in before[ident]}, before[ident])
            self.assertEqual(item["solid"], ident == at + 2)
        self.assertEqual(world.problems(), [])
        # New things never take a number that the scene can still give away.
        self.assertEqual(world.apply([{"op": "add", "x": 0, "z": 0, "height": 1}])["added"], [rg.FIRST_ID])
        with self.assertRaisesRegex(ValueError, "Nothing can move"):
            self.world().grow()

    def test_growing_again_after_a_stop_doubles_nothing(self):
        self.garden()
        scene = (self.root / "scene.pxs").read_bytes()
        self.world().grow()
        after = digests(self.folder), (self.root / "scene.pxs").read_bytes()
        # As if the run had ended before the scene was written.
        (self.root / "scene.pxs").write_bytes(scene)
        self.assertTrue(any("used twice" in p for p in self.world().problems()))
        self.world().grow()
        self.assertEqual((digests(self.folder), (self.root / "scene.pxs").read_bytes()), after)

    def test_more_than_24_models_leave_the_scene_as_it_is(self):
        doc = json.loads((self.root / "parallax.json").read_text())
        doc.update({f"asset{i}": doc["model"] for i in range(8, 30)})
        (self.root / "parallax.json").write_text(json.dumps(doc))
        scene = (self.root / "scene.pxs").read_bytes()
        self.assertEqual(self.run_tool("index", self.root).returncode, 0)
        ident = self.world().apply([{"op": "add", "x": 1, "z": 1, "height": 2, "slot": 29}])["added"][0]
        self.assertEqual(next(i for i in self.world().find(1, 1, 1) if i["id"] == ident)["slot"], 29)
        self.assertEqual((self.root / "scene.pxs").read_bytes(), scene)
        self.assertEqual(len(pm.Project(self.root).describe()["assets"]), 30)

    def test_links_are_refused(self):
        path = self.folder / "0_0.pxs"
        target = self.root / "elsewhere.pxs"
        path.rename(target)
        path.symlink_to(target)
        self.assertTrue(self.world().problems())

    def test_web_export_joins_regions_and_names_files_by_content(self):
        out = Path(self.temp.name) / "web"
        result = self.run_tool("web", self.root, "--out", out)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((out / "world/world.json").read_text())
        world = self.world()
        _, rows = world.index()
        joined = b"".join((out / "world" / manifest["sectors"][k]).read_bytes() for k in sorted(manifest["sectors"]))
        self.assertEqual(len(joined), sum(p.stat().st_size for p in self.folder.glob("*_*.pxs")))
        for key in rows:
            self.assertIn((self.folder / rg.filename(key)).read_bytes(), joined)
        for path in (out / "world").iterdir():
            if path.name != "world.json":
                self.assertIn("." + hashlib.sha256(path.read_bytes()).hexdigest()[:12] + ".", path.name)
        self.assertEqual((out / "world" / manifest["index"]).read_bytes(), (self.folder / "index.pxr").read_bytes())
        # An existing folder stays as it is, and a damaged world is not exported.
        before = digests(out / "world")
        self.assertNotEqual(self.run_tool("web", self.root, "--out", out).returncode, 0)
        self.assertEqual(digests(out / "world"), before)
        key = next(iter(rows))
        with (self.folder / rg.filename(key)).open("ab") as f:
            f.write(b"\n")
        other = Path(self.temp.name) / "web2"
        self.assertNotEqual(self.run_tool("web", self.root, "--out", other).returncode, 0)
        self.assertFalse(other.exists())


if __name__ == "__main__":
    unittest.main()
