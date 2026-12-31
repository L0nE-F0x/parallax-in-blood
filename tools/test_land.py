"""Land with a shape over MCP: every way to shape it, seams, undo, what is refused and what the game does on it. Needs bin/play."""
import json
import re
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import land
import project_mcp as project
import regions
import test_world_tools
import web_export

SDK = test_world_tools.SDK
# Its setup and calls, without its tests.
Base = type("Base", (test_world_tools.WorldTests,), {name: None for name in dir(test_world_tools.WorldTests) if name.startswith("test_")})


def png(width, tall, value, depth=16, kind=0):
    """A picture with value(x, y) from 0 to 1, filtered as programs do."""
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[kind]
    rows, before = b"", bytes(width * channels * depth // 8)
    for y in range(tall):
        top = 65535 if depth == 16 else 255
        row = b"".join(struct.pack(">H" if depth == 16 else "B", round(value(x, y) * top)) * channels for x in range(width))
        rows += (b"\2" + bytes(a - b & 255 for a, b in zip(row, before))) if y % 2 else b"\0" + row
        before = row
    chunk = lambda name, data: struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, tall, depth, kind, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class LandTests(Base):
    def shape(self, *operations, **more):
        return self.called("patch", operations=[{"op": "land", **op} for op in operations], **more)

    def heights(self, root=None):
        return land.Land(regions.Regions(root or self.root))

    def at(self, x, z):
        return self.heights().at(x, z)

    def test_a_hill_across_four_squares_has_no_seam_and_one_undo_takes_it_back(self):
        before = self.files()
        done = self.shape({"do": "raise", "x": 64, "z": 64, "radius": 60, "height": 12})
        self.assertEqual((done["land"]["squares"], done["land"]["high"]), (4, 12))
        self.assertEqual(self.world().problems(), [])
        self.assertEqual(self.at(64, 64), 12)
        self.assertEqual(self.at(64, 125), 0)
        self.assertTrue(5 < self.at(64, 94) < 7)
        # The edge of a square is stored twice and must agree. A damaged one is found.
        file = next(self.root.glob("scene.world/0_0.pxs"))
        region = regions.Region.parse(file.read_bytes())
        region.ground[64 * 65 + 10] += 5
        file.write_bytes(region.encode())
        self.assertTrue(self.world().problems())
        region.ground[64 * 65 + 10] -= 5
        file.write_bytes(region.encode())
        self.assertEqual(self.world().problems(), [])
        self.called("revert", snapshot=done["snapshot"])
        self.assertEqual({k: v for k, v in self.files().items() if not k.endswith("index.pxr")}, before)

    def test_a_meadow_grows_on_shaped_land_and_undo_keeps_the_heights(self):
        self.shape({"do": "raise", "x": 64, "z": 64, "radius": 60, "height": 12})
        moss = {"op": "meadow", "name": "Moss", "slots": [1]}
        grown = self.called("patch", operations=[moss])
        self.assertTrue(self.world_land())
        self.assertFalse(self.called("check")["issues"])
        gone = self.called("patch", operations=[{"op": "meadow_remove", "name": "Moss"}])
        self.assertTrue(self.world_land())
        self.called("revert", snapshot=gone["snapshot"])
        self.assertTrue(self.world_land())
        self.called("revert", snapshot=grown["snapshot"])
        self.assertTrue(self.world_land())
        self.assertFalse(self.called("check")["issues"])
        self.assertEqual(self.at(64, 64), 12)

    def test_the_browser_export_finds_the_things_behind_the_heights(self):
        self.called("patch", operations=[{"op": "add", "slot": 1, "x": 90, "z": 90, "height": 7, "yaw": 0}], large_world=True)
        self.shape({"do": "raise", "x": 64, "z": 64, "radius": 90, "height": 12})
        world = self.world()
        rows = world.index()[1]
        self.assertTrue(any(row[-1] == "-" for row in rows.values()))
        self.assertEqual(web_export.shown_in((regions, world, rows)).get(1), 700)

    def world_land(self):
        world = self.world()
        world.index()
        return world.land

    def test_each_way_to_shape_the_land(self):
        self.shape({"do": "raise", "x": 0, "z": 0, "radius": 40, "height": 10}, {"do": "lower", "x": 0, "z": 0, "radius": 40, "height": 4})
        self.assertEqual(self.at(0, 0), 6)
        self.shape({"do": "level", "x": 0, "z": 0, "radius": 20, "height": 3, "falloff": .5})
        self.assertEqual([self.at(0, 0), self.at(6, 0)], [3, 3])
        self.shape({"do": "clear", "x": 0, "z": 0, "radius": 60, "falloff": 0})
        self.assertEqual(self.heights().at(10, 4), 0)
        one = self.shape({"do": "noise", "x": 200, "z": 0, "radius": 100, "height": 8, "seed": 3})
        first = [self.at(200 + n * 7, n * 3) for n in range(-9, 10)]
        self.assertGreater(max(first) - min(first), 3)
        self.shape({"do": "smooth", "x": 200, "z": 0, "radius": 100, "size": 40})
        calm = [self.at(200 + n * 7, n * 3) for n in range(-9, 10)]
        self.assertLess(max(calm) - min(calm), max(first) - min(first))
        self.called("revert", snapshot=one["snapshot"])
        self.shape({"do": "noise", "x": 200, "z": 0, "radius": 100, "height": 8, "seed": 3})
        self.assertEqual([self.at(200 + n * 7, n * 3) for n in range(-9, 10)], first)  # The same seed, the same hills.
        # A way up: as wide as asked and level from side to side.
        self.shape({"do": "slope", "points": [[0, 200, 0], [60, 200, 12]], "width": 12, "falloff": .3})
        self.assertAlmostEqual(self.at(30, 200), 6, delta=.1)
        self.assertAlmostEqual(self.at(30, 202), self.at(30, 198), delta=.05)
        # Water would run: the bottom only falls.
        self.shape({"do": "carve", "points": [[140, 0], [200, 10], [260, 0]], "width": 14, "depth": 2})
        bottom = [self.at(140 + 6 * n, n) for n in range(11)]
        self.assertTrue(all(b <= a + .35 for a, b in zip(bottom, bottom[1:])), bottom)
        self.assertEqual(self.world().problems(), [])

    def test_a_picture_becomes_land(self):
        (self.root / "imports").mkdir(exist_ok=True)
        for depth, kind in ((16, 0), (8, 2), (8, 6)):
            (self.root / "imports/hills.png").write_bytes(png(33, 33, lambda x, y: x / 32, depth, kind))
            done = self.shape({"do": "picture", "file": "hills.png", "x": 0, "z": 0, "radius": 64, "height": 20, "low": 0, "falloff": 0})
            self.assertAlmostEqual(self.at(0, 0), 10, delta=.1)
            self.assertGreater(self.at(40, 0), self.at(-40, 0) + 10)
            self.called("revert", snapshot=done["snapshot"])
        (self.root / "imports/hills.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 60)
        self.assertIn("picture of heights", self.refused("patch", operations=[
            {"op": "land", "do": "picture", "file": "hills.png", "x": 0, "z": 0, "radius": 64, "height": 20}]))
        self.assertIn("none.png", self.refused("patch", operations=[
            {"op": "land", "do": "picture", "file": "none.png", "x": 0, "z": 0, "radius": 64, "height": 20}]))

    def test_things_keep_their_height_over_the_ground_and_query_tells_it(self):
        ident = self.called("patch", operations=[{"op": "add", "slot": 0, "x": 300, "z": 0, "height": 5, "yaw": 0}])["added_ids"][0]
        self.shape({"do": "raise", "x": 300, "z": 0, "radius": 50, "height": 9})
        found = self.called("query", x=300, z=0, radius=20)
        self.assertEqual((found["land"]["height"], found["land"]["high"]), (9, 9))
        self.assertEqual([(r["id"], r["ground_m"]) for r in found["matches"] if r["id"] == ident], [(ident, 9)])
        self.assertEqual(self.called("inspect")["large_world"]["land"]["high"], 9)

    def test_what_makes_no_sense_is_refused_in_one_sentence(self):
        for op, words in (({"do": "raise", "x": 0, "z": 0, "radius": 20}, "also needs height"),
                          ({"do": "raise", "x": 0, "z": 0, "radius": 20, "height": 3, "width": 4}, "takes no width"),
                          ({"do": "carve", "points": [[0, 0], [0, 0]], "width": 4, "depth": 1}, "are the same"),
                          ({"do": "carve", "width": 4, "depth": 1}, "also needs points"),
                          ({"do": "raise", "x": 0, "z": 0, "radius": 20, "height": 220}, "from -50 to 200 m"),
                          ({"do": "clear", "x": 0, "z": 0, "radius": 20}, "changes nothing")):
            self.assertIn(words, self.refused("patch", operations=[{"op": "land", **op}]))

    def test_a_world_with_heights_is_measured_for_the_browser(self):
        self.shape({"do": "raise", "x": 10, "z": 10, "radius": 60, "height": 3})
        self.called("patch", operations=[{"op": "add", "slot": 0, "x": 300, "z": 20, "height": 7, "yaw": 0}])
        rows = self.world().index()[1]
        things = [i for key in rows for i in self.world().read(key)[0].items]
        self.assertTrue(things)
        self.assertEqual(web_export.shown_in((regions, self.world(), rows)),
                         {slot: max(i["height"] for i in things if i["slot"] == slot) for slot in {i["slot"] for i in things}})

    def test_no_two_pictures_share_a_place_on_the_graphics_card(self):
        # Land heights once lay where the shadows of lamps are, and every lamp on a hill turned the ground black.
        root = Path(__file__).resolve().parents[1]
        for files in (("graphics/regions.h", "graphics/regions.c", "graphics/material.c"), ("host/regions.blood", "host/models.blood")):
            text = "".join((root / f).read_text() for f in files)
            units = re.findall(r"\b(LAND_SHADOW|LAND_MAP|LAND_HEIGHTS|GLOW_MAP|RELIEF_MAP|SHADE_UNIT|JOINT_UNIT)(?::\w+ )?=? ?=? ?(\d+)", text)
            self.assertEqual(len(units), 7, units)
            self.assertEqual(len({n for _, n in units}), 7, units)

    def test_a_stream_across_a_slope_is_named_and_a_level_way_holds_it(self):
        self.make("Brook", "wide")
        way, tilted = [[-40, -30], [40, -30]], {"op": "land", "do": "slope", "points": [[0, -60, 0], [0, 0, 9]], "width": 160}
        self.called("patch", project="Brook", operations=[tilted])
        self.called("patch", project="Brook", operations=[{"op": "stream", "through": way}])
        said = [w["message"] for w in self.called("check", project="Brook")["warnings"] if "Stream 0" in w["message"]]
        self.assertEqual(len(said), 1)
        self.assertIn("land slope", said[0])
        self.called("patch", project="Brook", operations=[{"op": "land", "do": "slope", "points": way, "width": 16}])
        self.assertNotIn("Stream 0", json.dumps(self.called("check", project="Brook")))

    def test_a_game_asks_before_it_becomes_a_world_and_warns_of_cliffs(self):
        root = self.make("Climb", "game")
        cliff = {"op": "land", "do": "raise", "x": 0, "z": 0, "radius": 14, "height": 30}
        self.assertIn("large_world", self.refused("patch", project="Climb", operations=[cliff]))
        done = self.called("patch", project="Climb", large_world=True, operations=[cliff])
        self.assertIn("too steep to walk up", done["land"]["note"])
        said = json.dumps(self.called("check", project="Climb"))
        self.assertIn("too steep to walk up", said)
        self.assertGreater(self.heights(root).at(0, 0), 29)

    def test_the_pilot_wins_on_hills_and_a_saved_run_goes_on_exactly(self):
        root = self.make("Hills", "wide")
        self.called("patch", project="Hills", operations=[
            {"op": "land", "do": "noise", "x": 0, "z": 0, "radius": 400, "height": 7, "size": 90, "falloff": .3}])
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            now = project.Project(root)
            payload, found = game_tools.pack(SDK, now, folder)
            self.assertEqual(found, [])
            worlds = project.world_module().folders(now)
            won = game_tools.play(SDK, "pilot", *worlds, payload, "--style", "expert", "--plan-out", folder / "plan.json", timeout=120)
            self.assertEqual((won["status"], won["deaths"]), ("won", 0))
            whole = game_tools.play(SDK, "replay", *worlds, payload, folder / "plan.json")
            self.assertEqual(whole["digest"], won["digest"])
            game_tools.play(SDK, "replay", *worlds, payload, folder / "plan.json", "--save-at", 900, "--state", folder / "state")
            rest = game_tools.play(SDK, "replay", *worlds, payload, folder / "plan.json", "--resume", folder / "state")
            self.assertEqual(rest["digest"], won["digest"])

    def test_the_sound_of_water_without_water_is_a_hint_and_no_fault(self):
        self.make("Room", "game")
        for water, told in ((40, True), (0, False)):
            self.called("patch", project="Room", operations=[{"op": "room", "water": water}])
            found = self.called("check", project="Room")
            self.assertEqual(found["issues"], [])
            self.assertEqual(any(w["code"] == "room" for w in found["warnings"]), told)

    def test_settle_puts_the_whole_foot_of_a_thing_in_a_slope(self):
        self.shape({"do": "raise", "x": 0, "z": 0, "radius": 60, "height": 14})
        done = self.called("patch", operations=[{"op": "add", "slot": 0, "x": 30.5, "z": 0, "height": 8, "yaw": 30},
                                                {"op": "add", "slot": 0, "x": 0.5, "z": 34, "height": 8, "yaw": 0, "pitch": 80},
                                                {"op": "add", "slot": 0, "x": 200.5, "z": 0, "height": 8, "yaw": 0},
                                                {"op": "settle", "x": 0, "z": 0, "radius": 300}])
        self.assertEqual(done["settled"], 1)
        slope, leaning, flat = (self.called("query", x=x, z=z, radius=0)["matches"][0] for x, z in ((30.5, 0), (.5, 34), (200.5, 0)))
        self.assertEqual((leaning["y"], flat["y"]), (0, 0))
        self.assertTrue(-1.6 <= slope["y"] < -.1, slope)
        before = self.files()
        self.assertEqual(self.called("patch", operations=[{"op": "settle", "x": 0, "z": 0, "radius": 300}], dry_run=True).get("settled"), 0)
        self.assertEqual(self.files(), before)
        self.refused("patch", operations=[{"op": "settle", "x": 0, "z": 0}])


if __name__ == "__main__":
    unittest.main()
