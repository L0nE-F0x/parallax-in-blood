"""Tiled and LDtk maps and tables: the reader, and the way through project_add_asset into a level."""
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake  # noqa: E402
import intake_level  # noqa: E402
import intake_samples as samples  # noqa: E402
import map_tools  # noqa: E402
from test_game_mcp import GameCase  # noqa: E402


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home / "Town.tsx").write_bytes(samples.TILESET)

    def read(self, raw, name, wanted=("wall", "tree", "gem"), **more):
        (self.home / name).write_bytes(raw)
        kind, form = intake.sniff(raw[:4096], name, len(raw))
        self.assertIn(kind, ("level", "table"))
        return intake_level.work(self.home, {"name": name, "form": form, "wanted": wanted, **more})

    def places(self, said):
        return {(t["kind"], t["key"]): (t["x"], t["y"], t["turn"]) for t in said["things"]}

    def test_every_packing_of_tiled_gives_the_same_map(self):
        for packing in ("csv", "zlib", "gzip", "xml"):
            said = self.read(samples.tmx(packing), "a.tmx")
            self.assertEqual(self.places(said), {("wall", "Ground 1-1"): (1.5, 1.5, 0), ("wall", "Ground 2-1"): (2.5, 1.5, 0), ("tree", "Ground 4-2"): (4.5, 2.5, 90),
                                                 ("gem", "4"): (3.5, 1.5, 0), ("gem", "5"): (0, 0, 90)})
            self.assertEqual((said["size"], dict(map(tuple, said["kinds"]))["Town 0"], said["lost"]), ([6, 4], 15, {"outlines and lines": 1}))

    def test_json_with_chunks_groups_and_pictures_as_objects(self):
        said = self.read(samples.tmj(), "a.json")
        # A picture stands on its lower left corner, so its middle is half a tile higher.
        self.assertEqual(self.places(said), {("wall", "Ground -2-0"): (-1.5, .5, 0), ("wall", "Ground -1-1"): (-.5, 1.5, 0), ("wall", "Ground 0-0"): (.5, .5, 0), ("gem", "9"): (1.5, .5, 0)})
        self.assertIsNone(said["size"])

    def test_ldtk(self):
        said = self.read(samples.ldtk(), "a.ldtk")
        gem = next(t for t in said["things"] if t["kind"] == "gem")
        self.assertEqual((gem["x"], gem["y"], gem["props"]["value"], said["size"]), (1.5, 2, 40, [4, 3]))
        self.assertEqual(dict(map(tuple, said["kinds"])), {"Gem": 1, "wall": 4})
        both = self.read(samples.ldtk(2), "a.ldtk")
        self.assertEqual((len(both["things"]), both["size"]), (10, [8, 3]))
        self.assertEqual(len(self.read(samples.ldtk(2), "a.ldtk", inside="Level_1")["things"]), 5)
        with self.assertRaisesRegex(ValueError, "no level Cave. This file has Level_0, Level_1"):
            self.read(samples.ldtk(2), "a.ldtk", inside="Cave")

    def test_tables(self):
        want = [("oak", "2.5", "-4"), ("oak", "3", "1")]
        for raw, name in (("model,x,z\noak,2.5,-4\n\noak,3,1\n".encode(), "a.csv"), ("\ufeffModel;X;Z\r\nOak;2,5;-4\r\nOak;3;1\r\n".encode(), "b.csv"),
                          ("model\tx\tz\noak\t2.5\t-4\noak\t3\t1".encode("utf-16"), "c.tsv"), (b'{"trees": [{"model": "oak", "x": 2.5, "z": -4}, {"model": "oak", "x": 3, "z": 1}]}', "d.json")):
            rows = self.read(raw, name)["rows"]
            self.assertEqual([(r["kind"], str(r["x"]), str(r["z"])) for r in rows], want, name)
        for raw, words in ((b"model,model\na,b", "same title"), (b"model,x\noak,1,2", "Line 2 has 3 cells"), (b"", "empty")):
            with self.assertRaisesRegex(ValueError, words):
                self.read(raw, "a.csv")
        with self.assertRaisesRegex(ValueError, "no valid JSON at line 2"):
            self.read(b'[{"model": "oak",\n "x" 4}]', "a.json")

    def grid(self, view, marks="", rows=None):
        raw = samples.tmx(tiles=rows or [2] * 24).replace(b'orientation="orthogonal"', f'orientation="{view}" {marks}'.encode())
        said = self.read(raw, "a.tmx", wanted=("wall",))
        return [(t["x"], t["y"], t["turn"]) for t in said["things"] if t["kind"] == "wall"]

    def test_neighbours_on_hexagons_and_diamonds_are_one_tile_apart(self):
        for view, marks, inner in (("hexagonal", 'staggeraxis="y" staggerindex="odd" hexsidelength="8"', 6), ("hexagonal", 'staggeraxis="x" staggerindex="even" hexsidelength="6"', 6),
                                   ("hexagonal", 'staggeraxis="x" staggerindex="odd" hexsidelength="0"', 6), ("staggered", 'staggeraxis="y" staggerindex="odd"', 4),
                                   ("staggered", 'staggeraxis="x" staggerindex="even"', 4)):
            with self.subTest(marks, view=view):
                spots = [(x, z) for x, z, _ in self.grid(view, marks)]
                self.assertEqual((len(spots), len(set(spots))), (24, 24))
                near = [sum(abs(((a - x) ** 2 + (b - z) ** 2) ** .5 - 1) < .01 for a, b in spots) for x, z in spots]
                self.assertEqual(max(near), inner, "A tile in the middle touches all its neighbours")
                self.assertGreater(min(((a - x) ** 2 + (b - z) ** 2) ** .5 for a, b in spots for x, z in spots if (a, b) != (x, z)), .99)
                if view == "staggered":
                    self.assertEqual({v % 1 for spot in spots for v in spot}, {.5}, "Squares lie straight, their middles as on a square map")

    def test_hexagons_turn_in_steps_of_sixty_degrees(self):
        rows = [2 | flags << 28 for flags in (0, 2, 1, 12, 14, 13)] + [0] * 18
        turns = [turn % 360 for _, _, turn in self.grid("hexagonal", 'staggeraxis="y" staggerindex="odd" hexsidelength="8"', rows)]
        self.assertEqual(sorted(turns), [0, 60, 120, 180, 240, 300])
        with self.assertRaisesRegex(ValueError, "side of a hexagon is longer"):
            self.grid("hexagonal", 'staggeraxis="y" hexsidelength="16"')

    def test_messages(self):
        for raw, words in ((samples.tmx()[:700], "cut off or damaged"), (samples.tmx().replace(b"Town.tsx", b"../../Secret.tsx"), "outside the imports folder"),
                           (samples.tmx().replace(b"Town.tsx", b"Gone.tsx"), "needs Gone.tsx, and it is not there"), (samples.tmx().replace(b"orthogonal", b"oblique"), "oblique map"),
                           (samples.tmx().replace(b"<map", b'<!DOCTYPE m [<!ENTITY a "b">]><map'), "entities"), (samples.tmx().replace(b"1,1,1,1,1,1,1", b"1,1,1"), "as many tiles"),
                           (samples.tmx().replace(b'width="6" height="4">', b'width="60000" height="60000">'), "larger than"), (samples.tmx("zlib").replace(b"compression=\"zlib\"", b'compression="lzma"'), "packed with lzma")):
            with self.assertRaisesRegex(ValueError, words):
                self.read(raw, "a.tmx")

    def test_damage_is_a_sentence_and_never_a_crash(self):
        random.seed(53)
        refused = 0
        for good, name in ((samples.tmx("zlib"), "a.tmx"), (samples.tmj(), "a.tmj"), (samples.ldtk(2), "a.ldtk")):
            for _ in range(80):
                raw = bytearray(good)
                for _ in range(random.randint(1, 6)):
                    raw[random.randrange(20, len(raw))] = random.choice(b'0123456789"{}[]<>,x-')
                form = intake.sniff(good[:4096], name, len(good))[1]
                (self.home / name).write_bytes(raw)
                try:
                    intake_level.work(self.home, {"name": name, "form": form, "wanted": ["wall", "gem"]})
                except ValueError as error:
                    refused += 1
                    self.assertRegex(str(error), "[.]$")
        self.assertGreater(refused, 60)


class ToolTests(GameCase):
    def setUp(self):
        super().setUp()
        self.imports = self.root / "imports"
        self.imports.mkdir(exist_ok=True)
        (self.imports / "Town.tsx").write_bytes(samples.TILESET)
        self.gem = map_tools.pm.intake_module().title(self.base["assets"][1]["model"])

    def add(self, name, raw, revision=None, **more):
        (self.imports / name).write_bytes(raw)
        return self.call("add_asset", asset="project_file", file=name, revision=revision or self.call("inspect")["revision"], **more)

    def named(self, data=None):
        return {p.get("name"): p for p in (data or self.call("inspect"))["instances"]}

    def test_a_map_comes_in_and_a_new_version_changes_only_what_changed(self):
        how = {"models": {"wall": "block", "gem": self.gem}, "tile": 2, "z": -10}
        seen = self.add("Village.tmx", samples.tmx(), how=how, dry_run=True)
        self.assertEqual((seen["placed"]["added"], seen["map_metres"]), (4, [12, 8]))
        self.assertIn("tree (1)", " ".join(seen["left_out"]))
        self.assertIn("no field called secret", " ".join(seen["left_out"]))
        first = self.add("Village.tmx", samples.tmx(), how=how)
        there = self.named(first)
        wall, gem = there["Ground 1-1"], there["Red gem"]
        self.assertEqual((wall["x"], wall["z"], there["Ground 2-1"]["x"], wall["group"]), (-3, -11, -1, "Village"))
        self.assertEqual((self.part(wall["id"], first)["role"], self.part(gem["id"], first)["value"]), ("wall", 25))
        self.patch({"op": "rule", "index": 0, "event": "collected", "subject": gem["id"], "action": "score", "value": 5})
        self.assertIn("Nothing changed", self.refuse("add_asset", asset="project_file", file="Village.tmx", revision=self.call("inspect")["revision"], how=how))
        moved = self.add("Village.tmx", samples.tmx(x=16, extra='<object id="7" type="gem" name="New gem" x="80" y="0" width="16" height="16"/>',
                                                   tiles=[1] * 7 + [2] + [1] * 8 + [0] * 8), how=how)
        self.assertEqual(moved["placed"], {"added": 1, "changed": 1, "same": 2, "removed": 1, "with_values": 2})
        after = self.named(moved)
        self.assertEqual((after["Red gem"]["id"], after["Red gem"]["x"]), (gem["id"], gem["x"] - 4))
        self.assertEqual((after["Ground 1-1"], "Ground 2-1" in after), (wall, False))
        self.assertEqual(moved["game"]["rules"][0]["subject"], gem["id"])
        back = self.call("revert", revision=moved["revision"], snapshot=moved["snapshot"])
        self.assertEqual(self.named(back)["Red gem"]["x"], gem["x"])

    def test_a_table_adds_things_and_changes_values(self):
        player = next(p for p in self.base["instances"] if self.part(p["id"], self.base)["role"] == "player")
        made = self.add("Items.csv", f"model;name;x;z;role;value;colour\n{self.gem};Ruby;3;6;pickup;15;red\n{self.gem};Opal;5;6;pickup;50;blue\n".encode())
        there = self.named(made)
        self.assertEqual([self.part(there[n]["id"], made)["value"] for n in ("Ruby", "Opal")], [15, 50])
        self.assertIn("no field called colour", " ".join(made["left_out"]))
        new = self.add("Balance.csv", f"id,name,value,speed,x\n,Ruby,99,,4\n{player['id']},,,71,\n".encode())
        self.assertEqual((self.part(there["Ruby"]["id"], new)["value"], self.part(player["id"], new)["speed"], self.named(new)["Ruby"]["x"]), (99, 71, 4))
        for raw, words in ((b"id,value\n9999,1", "no placement 9999"), (b"name,value\nNobody,1", "no placement called Nobody"), (b"name,value\nRuby,many", "must be a number"),
                           (b"name,role\nRuby,king", "It takes scenery, player"), (b"value\n4", "names nothing")):
            (self.imports / "Bad.csv").write_bytes(raw)
            self.assertIn(words, self.refuse("add_asset", asset="project_file", file="Bad.csv", revision=new["revision"]))

    def test_nothing_fits_says_which_words_and_models_there_are(self):
        (self.imports / "Cave.ldtk").write_bytes(samples.ldtk().replace(b'"Gem"', b'"Bat"'))
        said = self.refuse("add_asset", asset="project_file", file="Cave.ldtk", revision=self.base["revision"], how={"models": {"rock": 0}})
        self.assertRegex(said, r"wall \(4\), Bat \(1\), and no model.*Say which model shows what.*This project has hero, gem")
        said = self.refuse("add_asset", asset="project_file", file="Cave.ldtk", revision=self.base["revision"], how={"models": {"wall": "castle"}})
        self.assertIn("no model called castle", said)
        self.assertIn("takes no slot", self.refuse("add_asset", asset="project_file", file="Cave.ldtk", revision=self.base["revision"], slot=0))

    def test_a_large_world_keeps_exact_places(self):
        said = self.add("Village.tmx", samples.tmx(), how={"models": {"tree": self.gem}, "tile": .7, "large_world": True})
        self.assertEqual(said["placed"]["added"], 3)
        again = self.refuse("add_asset", asset="project_file", file="Village.tmx", revision=said["revision"], how={"models": {"tree": self.gem}, "tile": .7, "large_world": True})
        self.assertIn("Nothing changed", again)

    def test_names(self):
        self.assertEqual((map_tools.label("  Über Baum!! "), map_tools.numbered("tree", 12)), ("ber Baum", "tree 12"))
        self.assertLessEqual(len(map_tools.numbered("a very long name of a thing", "a1b2c3d4-0000-11ee-9999")), 24)


if __name__ == "__main__":
    unittest.main()
