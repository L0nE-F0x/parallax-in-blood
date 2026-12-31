"""Sites and ways in games on the grid: steep, flooded and blocked ones are refused, and a free one is found."""
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SDK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SDK / "tools"))
import parallax_mcp as bridge  # noqa: E402
import project_mcp as project  # noqa: E402
from test_project_mcp import tool  # noqa: E402


@unittest.skipUnless(all((SDK / "bin" / (name + project.EXT)).is_file() for name in ("forge", "play")), "Needs bin/play and bin/forge")
class Sites(unittest.TestCase):
    """The starter game has a wall model in slot 1. HOUSE is one of them, 4 m high, with nothing within 20 m."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        library = Path(folder.name) / "library"
        library.mkdir()
        for change in (patch.object(project, "render", lambda *a, **k: None), patch.dict(os.environ, {"PARALLAX_PROJECTS": str(library)})):
            change.start()
            self.addCleanup(change.stop)
        self.server, self.root = bridge.Server(), library / "Site"
        self.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})

    def call(self, name, /, *, error=False, **args):
        if name not in ("create", "inspect", "audit_site"):
            args.setdefault("revision", project.Project(self.root).revision)
        result = self.server.handle(tool(name, project="Site", **args))["result"]
        self.assertEqual(bool(result.get("isError")), error, result["content"][0]["text"][:600])
        return result["content"][0]["text"] if error else result["structuredContent"]

    def game(self, *more, large=False):
        self.call("create", template="game", world="grid")
        added = self.call("patch", large_world=large, operations=[
            {"op": "add", "slot": 1, "x": 60, "z": 60, "height": 4, "yaw": 0}, {"op": "component", "id": -1, "role": "wall"},
            {"op": "game", "bound_x": 0, "bound_z": 0},
            *([{"op": "land", "do": "raise", "x": -300, "z": -300, "radius": 10, "height": 1}] if large else []), *more])["added_ids"]
        return added

    def test_a_house_is_refused_on_a_slope_in_water_and_where_something_stands(self):
        house = self.game(large=True)[0]
        base = self.call("audit_site", id=house)
        self.assertTrue(base["footprint"]["clear"] and base["approach"]["clear"], base)
        half_x, half_z = base["half_x"], base["half_z"]
        saved = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        def look(*operations, **args):
            return self.call("audit_site", id=house, operations=list(operations), **args)

        # A hill of 12 m over 20 m.
        steep = look({"op": "land", "do": "raise", "x": 80, "z": 60, "radius": 20, "height": 12})
        self.assertEqual((steep["footprint"]["steep"], steep["footprint"]["clear"]), (False, True), steep)
        steep = look({"op": "land", "do": "raise", "x": 72, "z": 60, "radius": 20, "height": 12})
        self.assertEqual((steep["footprint"]["steep"], steep["footprint"]["clear"], steep["footprint"]["blocker"]), (True, False, 0), steep)
        self.assertGreater(steep["footprint"]["high"] - steep["footprint"]["low"], .5)
        # A brook under the house, then one before its door only.
        wet = look({"op": "stream", "through": [[40, 60], [80, 60]], "width": 40, "depth": 12})
        self.assertTrue(wet["footprint"]["flooded"] and wet["footprint"]["deep"] > .5 and not wet["footprint"]["clear"], wet)
        gap = 60 + half_z + 4
        door = look({"op": "stream", "through": [[40, gap], [80, gap]], "width": 40, "depth": 12})
        self.assertTrue(door["approach"]["flooded"] and not door["footprint"]["flooded"] and door["footprint"]["clear"], door)
        # Something of the scene, and something of the large world, both turned.
        for more, large in (({"height": 2}, False), ({"height": 2.5}, True)):
            for away, hit in ((half_x + .2, True), (half_x + 6, False)):
                other = {"op": "add", "slot": 1, "x": 60 + (away if large else math.ceil(away)), "z": 60, "yaw": 45, **more}
                seen = look(other, **({"revision": project.Project(self.root).revision}))["footprint"]
                if large or not hit:
                    self.assertEqual((bool(seen["blocker"]), seen["clear"]), (hit, not hit), (other, seen))
        # Turned by a quarter the door looks along +X.
        post = {"op": "add", "slot": 1, "x": 66, "z": 60, "height": 2, "yaw": 0}
        self.assertEqual(look(post)["approach"]["blocker"], 0)
        self.assertGreater(look({"op": "edit", "id": house, "yaw": 90}, post)["approach"]["blocker"], 0)
        # Asking changes nothing.
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, saved)

    def test_free_places_near_a_bad_one_hold_when_they_are_used(self):
        house = self.game({"op": "stream", "through": [[30, 62], [60, 58], [90, 62]], "width": 60, "depth": 12},
                          {"op": "add", "slot": 1, "x": 60, "z": 70, "height": 3, "yaw": 20}, large=True)[0]
        found = self.call("audit_site", id=house, near=25)
        self.assertFalse(found["footprint"]["clear"])
        self.assertGreaterEqual(len(found["free"]), 3, found)
        self.assertEqual([f["distance"] for f in found["free"]], sorted(f["distance"] for f in found["free"]))
        for spot in found["free"]:
            again = self.call("audit_site", id=house, operations=[{"op": "edit", "id": house, "x": spot["x"], "z": spot["z"]}])
            self.assertTrue(again["footprint"]["clear"] and again["approach"]["clear"], (spot, again))

    def test_a_way_names_every_stretch_that_is_no_good(self):
        house = self.game({"op": "land", "do": "raise", "x": 160, "z": 0, "radius": 30, "height": 20},
                          {"op": "stream", "through": [[100, -30], [100, 30]], "width": 60, "depth": 12}, large=True)[0]
        free = self.call("audit_site", through=[[40, 40], [60, 45], [80, 40]], width=3)["way"]
        self.assertTrue(free["clear"] and "trouble" not in free, free)
        self.assertGreater(free["length"], 41)
        bad = self.call("audit_site", through=[[60, 40], [60, 80]], width=3)["way"]
        self.assertEqual([(t["why"], t["blocker"]) for t in bad["trouble"]], [(["blocked"], house)])
        # Through the house, across the brook and over the hill.
        far = self.call("audit_site", through=[[70, 0], [130, 0], [190, 0]], width=3)["way"]
        self.assertFalse(far["clear"])
        flooded, steep = ([t for t in far["trouble"] if word in t["why"]] for word in ("flooded", "steep"))
        self.assertTrue(flooded and all(26 <= t["from"] and t["to"] <= 36 for t in flooded), far)
        self.assertTrue(any(t["from"] > 55 for t in steep), far)
        self.assertGreater(far["deep"], .8)
        self.assertGreater(far["high"], 15)
        # Along the brook itself every piece is wet: the water follows the same curve as the check.
        bends = [[-40, 60], [-28, 70], [-16, 58], [-4, 68]]
        self.call("patch", operations=[{"op": "stream", "through": [[100, -30], [100, 30]], "number": 0, "remove": True},
                                       {"op": "stream", "through": bends, "width": 60, "depth": 12, "rough": 0}])
        brook = self.call("audit_site", through=bends, width=1)["way"]
        wet = sum(t["to"] - t["from"] for t in brook["trouble"] if "flooded" in t["why"])
        self.assertGreater(wet, brook["length"] - 6, brook)

    def test_what_cannot_be_asked_says_why(self):
        house = self.game()[0]
        self.assertIn("Give id", self.call("audit_site", error=True))
        self.assertIn("Give id", self.call("audit_site", id=house, through=[[0, 0], [9, 9]], error=True))
        self.assertIn("same", self.call("audit_site", through=[[0, 0], [0, 0]], error=True))
        self.assertIn("way takes", self.call("audit_site", through=[[0, 0], [9, 0]], near=9, error=True))
        self.assertIn("Unknown", self.call("audit_site", id=9999, error=True))
        self.assertIn("ground", self.call("audit_site", id=house, operations=[{"op": "game", "ground_style": "none"}], error=True))
        # The edge of the play area.
        out = self.call("audit_site", id=house, operations=[{"op": "game", "bound_x": 610, "bound_z": 900}])["footprint"]
        self.assertTrue(out["outside"] and not out["clear"])

    def test_a_scene_without_a_game_can_be_asked_as_well(self):
        self.call("create", template="blank", world="grid")
        first = self.call("patch", operations=[{"op": "add", "slot": 1, "x": 4, "z": 4, "height": 3, "yaw": 0}, {"op": "add", "slot": 1, "x": 5, "z": 4, "height": 3, "yaw": 0}])["added_ids"]
        meta = (self.root / "parallax.json").read_bytes()
        seen = self.call("audit_site", id=first[0])
        self.assertEqual(seen["footprint"]["blocker"], first[1], seen)
        # Each keeps its own size, a wall of 6 by 0.375 m. None of them counts as the player, who is slim.
        other = self.call("audit_site", id=first[1])
        self.assertEqual(other["footprint"]["blocker"], first[0], other)
        self.assertEqual([(r["seed"], r["half_x"], r["half_z"]) for r in (seen, other)], [(0, 3, 0.1875)] * 2)
        self.assertEqual((self.root / "parallax.json").read_bytes(), meta)


if __name__ == "__main__":
    unittest.main()
