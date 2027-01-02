"""Large worlds over MCP: growing, edits, queries, undo and the browser folder. Needs bin/play and bin/parallax."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parallax_mcp as bridge
import project_mcp as project
import regions
import studio_world
import world_tools

SDK = Path(__file__).resolve().parents[1]


def add(x, z, **more):
    return {"op": "add", "x": x, "z": z, "height": 5, "yaw": 0, **more}


@unittest.skipUnless((SDK / "bin" / ("play" + project.EXT)).is_file(), "Build bin/play")
class WorldTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Path(folder.name) / "library"
        self.library.mkdir()
        # The pictures are for people. Here the saved files count, so nothing is drawn.
        drawn = patch.object(project, "render", lambda *a, **k: None)
        drawn.start()
        self.addCleanup(drawn.stop)
        self.env = patch.dict(os.environ, {"PARALLAX_PROJECTS": str(self.library)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.server = bridge.Server()
        self.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        self.root = self.make("Wide", "blank")

    def make(self, name, template):
        self.called("create", project=name, template=template, world="grid")
        return self.library / name

    def said(self, tool, **args):
        args = {"project": "Wide", **args}
        if tool in ("patch", "revert", "export", "check", "query"):
            args.setdefault("revision", project.Project(self.library / args["project"]).revision)
        return self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": "project_" + tool, "arguments": args}})["result"]

    def called(self, tool, **args):
        result = self.said(tool, **args)
        self.assertFalse(result.get("isError"), result["content"][0].get("text", "")[:600])
        return result["structuredContent"]

    def things(self):
        root = project.Project(self.root).open(1)
        world = world_tools.squares(root)
        return {i["id"]: i for key in world.files() for i in world.read(key)[0].items}

    def test_what_studio_saves(self):
        one, two = self.called("patch", large_world=True, include_image=False, operations=[
            add(5, 5, slot=0, name="Old fir", group="wood"), add(9, 5, slot=0)])["added_ids"]
        seal = studio_world.seal(project.Project(self.root).open(1))
        # Another program took one thing out. The rest of the changes still counts, and a copy keeps the name.
        answer = studio_world.change(self.root, "scene.pxs", [
            {"op": "edit", "id": one, "x": 6.25}, {"op": "remove", "id": 4000000}, {"op": "edit", "id": 4000001, "x": 1},
            add(20, 5, slot=0, like=one)])
        self.assertTrue(answer["ok"])
        self.assertEqual((answer["missing"], answer["before"], len(answer["added"])), ([4000000, 4000001], seal, 1))
        things = self.things()
        self.assertEqual((things[one]["x"], things[answer["added"][0]]["name"], things[answer["added"][0]]["group"]), (625, "Old fir", "wood"))
        self.assertIn(two, things)
        # Nothing is left to do.
        revision = project.Project(self.root).revision
        answer = studio_world.change(self.root, "scene.pxs", [{"op": "remove", "id": 4000000}])
        self.assertEqual((answer["added"], answer["missing"], project.Project(self.root).revision), ([], [4000000], revision))
        # All or nothing.
        with self.assertRaises(ValueError):
            studio_world.change(self.root, "scene.pxs", [{"op": "edit", "id": one, "x": 1}, add(20, 5, slot=99)])
        with self.assertRaises(ValueError):
            studio_world.change(self.root, "other.pxs", [{"op": "edit", "id": one, "x": 1}])
        self.assertEqual(project.Project(self.root).revision, revision)

    def test_an_agent_restores_a_missing_id_while_studio_saves(self):
        one, two = self.called("patch", large_world=True, include_image=False,
                               operations=[add(5, 5, slot=0), add(9, 5, slot=0)])["added_ids"]
        gone = self.called("patch", large_world=True, include_image=False, operations=[dict(op="remove", id=one)])
        prepare, attempts = studio_world.prepared, []

        def restore(staged, operations):
            edits, missing = prepare(staged, operations)
            attempts.append(missing)
            if len(attempts) == 1:
                # The agent restores the tree in another square after Studio looked for it.
                self.assertEqual((edits, missing), ([], [one]))
                self.called("revert", snapshot=gone["snapshot"])
                self.called("patch", large_world=True, include_image=False, operations=[dict(op="edit", id=one, x=256)])
            return edits, missing

        with patch.object(studio_world, "prepared", restore):
            answer = studio_world.change(self.root, "scene.pxs", [dict(op="edit", id=one, height=7)])
        self.assertEqual(answer["missing"], [])
        self.assertEqual(attempts, [[one], []])
        # A square stores local centimetres. Query in world metres and count duplicates too.
        rows = [r for r in self.called("query", x=128, z=5, radius=150)["matches"] if "square" in r]
        self.assertCountEqual([r["id"] for r in rows], [one, two])
        tree, = (r for r in rows if r["id"] == one)
        self.assertEqual((tree["square"], tree["x"], tree["height"]), ([2, 0], 256, 7))

    def test_an_agent_saves_while_studio_does(self):
        one, two = self.called("patch", large_world=True, include_image=False, operations=[add(5, 5, slot=0), add(9, 5, slot=0)])["added_ids"]
        apply, times = world_tools.apply, []

        def slow(*args):
            if len(times) < often:
                times.append(1)
                with patch.object(world_tools, "apply", apply):
                    self.called("patch", large_world=True, include_image=False, operations=[{"op": "edit", "id": two, "height": 5 + len(times)}])
            return apply(*args)

        often = 2
        with patch.object(world_tools, "apply", slow):
            self.assertTrue(studio_world.change(self.root, "scene.pxs", [{"op": "edit", "id": one, "x": 7}])["ok"])
        things = self.things()
        self.assertEqual((things[one]["x"], things[two]["height"], len(times)), (700, 700, 2))
        often, times[:] = 9, []
        with patch.object(world_tools, "apply", slow), self.assertRaisesRegex(ValueError, "Try Save again"):
            studio_world.change(self.root, "scene.pxs", [{"op": "edit", "id": one, "x": 8}])
        self.assertEqual(self.things()[one]["x"], 700)

    def refused(self, tool, **args):
        root = self.library / args.get("project", "Wide")
        before = self.files(root)
        result = self.said(tool, **args)
        self.assertTrue(result.get("isError"), result)
        self.assertEqual(self.files(root), before)
        return result["content"][0]["text"]

    def files(self, root=None):
        """Every file of the scene and its world."""
        root = root or self.root
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "scene.pxs", *root.glob("scene.world/*"))}

    def state_of(self, root):
        now = project.Project(root)
        return ({p["id"]: p for p in now.scene.instances}, now.scene.game.describe(),
                sorted(f.name for f in root.glob("scene.world/*")))

    def state(self):
        """What stands where. An ID that was used once is never given out again, so the next one may differ."""
        project_now = project.Project(self.root)
        return (project_now.scene.instances, project_now.scene.light,
                {k: v for k, v in self.files().items() if k.startswith("scene.world/") and not k.endswith("index.pxr")})

    def world(self):
        return regions.Regions(self.root)

    def fill(self, count=128):
        return self.called("patch", operations=[add(i % 16 * 8, i // 16 * 8, slot=i % 2) for i in range(count)])["added_ids"]

    def test_the_129th_thing_grows_the_scene_and_one_undo_takes_it_back(self):
        ids = self.fill()
        self.assertFalse((self.root / "scene.world").exists())
        full, before = self.called("inspect"), self.state()
        done = self.called("patch", operations=[add(3, 5, name="Late")])
        self.assertIn("127 things that only stand there moved into scene.world", done["message"])
        self.assertEqual(done["added_ids"], [regions.FIRST_ID])
        self.assertNotIn("removed", done["changes"])  # Moved is not gone.
        self.assertNotIn("moved", done)
        self.assertEqual((done["counts"]["placements"], done["counts"]["in_the_world"]), (1, 128))
        self.assertEqual(self.world().problems(), [])
        # Nothing moved for the person: same IDs, places and models, found by the same call.
        self.assertEqual(self.called("query", x=60, z=28, radius=200)["count"], 129)
        rows = {r["id"]: r for x in (0, 120) for r in self.called("query", x=x, z=28, radius=80)["matches"]}
        self.assertEqual(rows.keys(), {*ids, regions.FIRST_ID})
        for old in full["instances"]:
            self.assertEqual({k: rows[old["id"]][k] for k in old}, old)
        token = done["snapshot"]
        self.assertTrue(token.endswith(".pxw"))
        self.assertEqual(self.called("history")["snapshots"][0], token)
        self.called("revert", snapshot=token)
        self.assertEqual(self.state(), before)
        self.assertFalse((self.root / "scene.world").exists())

    def test_things_go_where_they_fit_and_edits_find_them(self):
        lamp = self.called("patch", operations=[add(2, 2), add(900.25, -40, height=8.5, yaw=12.5, y=2, pitch=-3, roll=4.5, solid=False,
                                                                 shadow=False, hidden=True, slot=1, name="Lamp", group="Town/East")])
        near, far = lamp["added_ids"]
        self.assertGreaterEqual(near, regions.FIRST_ID)  # Once there is a world, what only stands there goes into it.
        row = self.called("query", x=900, z=-40, radius=1)["matches"][0]
        self.assertEqual({k: row[k] for k in ("x", "z", "height", "yaw", "y", "pitch", "roll", "solid", "shadow", "hidden", "slot", "name", "group")},
                         {"x": 900.25, "z": -40, "height": 8.5, "yaw": 12.5, "y": 2, "pitch": -3, "roll": 4.5, "solid": False, "shadow": False,
                          "hidden": True, "slot": 1, "name": "Lamp", "group": "Town/East"})
        for args, count in (({"name": "lam"}, 1), ({"name": "tree"}, 0), ({"group": "Town"}, 1), ({"group": "Tow"}, 0), ({"slot": 1}, 1),
                            ({"slot": 0}, 0), ({"role": "scenery"}, 1), ({"model": "none"}, 0)):
            self.assertEqual(self.called("query", x=900, z=-40, radius=1, **args)["count"], count, args)
        done = self.called("patch", operations=[{"op": "edit", "id": far, "x": 1300, "name": ""}, {"op": "remove", "id": near}])
        self.assertEqual((done["world"]["changed"], done["world"]["removed"]), (1, 1))
        found = self.called("query", near_id=far, radius=5)
        self.assertEqual(found["count"], 0)
        self.assertEqual([r["id"] for r in self.called("query", x=1300, z=-40, radius=0)["matches"]], [far])
        # A quarter turn around a thing, across the edge of a square, and with half metres.
        a, b = self.called("patch", operations=[add(60, 0), add(70.5, 0, yaw=10)])["added_ids"]
        self.called("patch", operations=[{"op": "transform", "ids": [a, b], "turns": 1, "dx": 0.25}])
        rows = {r["id"]: r for r in self.called("query", x=60, z=0, radius=20)["matches"]}
        self.assertEqual([(rows[i]["x"], rows[i]["z"], rows[i]["yaw"]) for i in (a, b)], [(60.25, 0, 90), (60.25, -10.5, 100)])

    def test_copies_stand_as_the_originals_do_wherever_those_are(self):
        # In a scene without a world they stay in it.
        a, b = self.called("patch", operations=[add(0, 0, name="Gate", group="Town", yaw=90, slot=1), add(4, 3)])["added_ids"]
        c, d = self.called("patch", operations=[{"op": "copy", "ids": [b, a], "dx": 20, "dz": -5}])["added_ids"]
        rows = {p["id"]: p for p in self.called("inspect")["instances"]}
        self.assertEqual(rows[d], {**rows[a], "id": d, "x": 20, "z": -5})
        self.assertEqual(rows[c], {**rows[b], "id": c, "x": 24, "z": -2})
        self.assertFalse((self.root / "scene.world").exists())
        # From the scene and from squares together, over the edge of a square, in the order of the IDs.
        lamp = self.called("patch", operations=[add(60.5, 1, y=2, solid=False, hidden=True, name="Lamp")])["added_ids"][0]
        done = self.called("patch", operations=[add(1, 1), {"op": "copy", "ids": [lamp, a, c], "dx": 10.25}, add(2, 2)])
        self.assertEqual((len(done["added_ids"]), done["world"]["added"]), (5, 5))
        self.assertEqual(len(self.called("inspect")["instances"]), 4)
        every = {p.pop("id"): p for p in self.called("query", x=0, z=0, radius=500)["matches"] if p.pop("distance_m") >= 0}
        first, x, y, z, last = (every[i] for i in done["added_ids"])
        self.assertEqual((first["x"], last["x"]), (1, 2))
        self.assertEqual(every[lamp]["square"], [0, 0])
        self.assertEqual(x, {**every[lamp], "x": 70.75, "square": [1, 0]})
        for copy, old in ((y, a), (z, c)):
            self.assertEqual({k: copy[k] for k in every[old]}, {**every[old], "x": every[old]["x"] + 10.25})
        # A thing that was moved before in the same call is copied from its new place.
        done = self.called("patch", operations=[{"op": "edit", "id": lamp, "x": 300}, {"op": "edit", "id": a, "x": 40},
                                                {"op": "copy", "ids": [lamp, a], "dx": 1}])
        every = {p["id"]: p for p in self.called("query", x=100, z=0, radius=500)["matches"]}
        self.assertEqual([every[i]["x"] for i in done["added_ids"]], [301, 41])
        for operation, words in (({"op": "copy", "ids": [a]}, "nonzero"), ({"op": "copy", "ids": [a, 88], "dx": 1}, "88"),
                                 ({"op": "copy", "ids": [lamp], "dx": 8000}, "4")):
            self.assertIn(words, self.refused("patch", operations=[operation]))
        many = self.called("patch", operations=[add(i % 16 * 4, 200 + i // 16 * 4) for i in range(128)])["added_ids"]
        self.assertIn("2048", self.refused("patch", operations=[{"op": "copy", "ids": many, "dx": 70 * n} for n in range(1, 18)]))

    def test_the_129th_copy_grows_the_scene_too(self):
        ids = self.fill(100)
        done = self.called("patch", operations=[{"op": "copy", "ids": ids[:40], "dz": 100}])
        self.assertEqual((done["counts"]["placements"], done["counts"]["in_the_world"]), (40, 100))
        self.assertEqual(self.world().problems(), [])

    def test_a_refusal_or_a_trial_changes_no_file(self):
        self.called("patch", operations=[add(500, 0), add(500, 9.5)])
        plan = self.called("patch", dry_run=True, operations=[add(500, 20)])
        before = self.files()
        self.assertEqual((plan["dry_run"], plan["world"]["added"]), (True, 1))
        self.assertEqual(self.files(), before)
        for operation, words in (({"op": "edit", "id": 77, "height": 3}, "77"), ({"op": "remove", "id": 1000099}, "1000099"),
                                 (add(1, 1, slot=300), "slot"), ({"op": "transform", "ids": [1000001, 5], "turns": 1}, "5"),
                                 (add(1, 1, height=0), "height"), (add(5000, 1), "x")):
            self.assertIn(words, self.refused("patch", operations=[add(2, 2), operation]))

    def test_square_history_reports_local_footprint_and_refuses_damaged_input(self):
        added = self.called("patch", operations=[add(200.5, 5, solid=True), add(202.5, 5)])
        a, b = added["added_ids"]
        removed = self.called("patch", operations=[{"op": "remove", "id": a}])
        token = removed["snapshot"]
        args = {"snapshot": token, "revision": removed["revision"]}
        result = self.called("history", **args, id=a)
        self.assertEqual(result["scope"], "scene_and_recorded_squares")
        self.assertEqual(result["total"], 1)
        row = result["rows"][0]
        self.assertEqual((row["field"], row["id"], row["from"], row["to"], row["frame"]),
                         ("square", a, 1, 0, False))
        self.assertEqual(self.called("history", **args, id=b)["total"], 0)
        self.assertEqual(self.called("history", **args, offset=1)["rows"], [])
        self.refused("history", **args, offset=2)
        current = self.root / "scene.world/2_0.pxs"
        raw = current.read_bytes()
        current.write_bytes(raw + b" ")
        self.refused("history", **args)
        current.write_bytes(raw)
        history = self.root / ".mcp-history" / token
        original = history.read_bytes()
        for files in ({"other.world/2_0.pxs": None}, {"scene.world/../2_0.pxs": None},
                      {"scene.world/2_0.pxs": "bad"}, {f"scene.world/{i}_0.pxs": None for i in range(-16, 17)}):
            history.write_text(json.dumps({**json.loads(original), "files": files}))
            self.refused("history", **args)
        history.write_bytes(original)
        undone = self.called("revert", snapshot=token)
        self.refused("history", **args)
        self.assertEqual(self.called("history", snapshot=token, revision=undone["revision"])["total"], 0)
        again = self.called("history", snapshot=undone["snapshot"], revision=undone["revision"], id=a)
        self.assertEqual((again["rows"][0]["from"], again["rows"][0]["to"]), (0, 1))

    def test_going_back_is_exact_whatever_happened_in_between(self):
        states, tokens = [], []
        for operations in ([add(1, 1)], [add(200.5, 0)], [{"op": "light", "sun": 3}], [add(200.5, 8), add(-900, 30)],
                           [{"op": "edit", "id": regions.FIRST_ID, "x": 400}], [{"op": "remove", "id": regions.FIRST_ID + 1}]):
            states.append(self.state())
            tokens.append(self.called("patch", operations=operations)["snapshot"])
        self.assertEqual([t[-3:] for t in tokens], ["pxs", "pxw", "pxs", "pxw", "pxw", "pxw"])
        last = self.state()
        for token, state in reversed(list(zip(tokens, states))):
            here = self.state()
            self.called("revert", snapshot=token)
            self.assertEqual(self.state(), state)
            self.assertEqual(self.world().problems() if self.world().exists() else [], [])
            # And forward again, to the state before this revert.
            self.called("revert", snapshot=self.called("history")["snapshots"][0])
            self.assertEqual(self.state(), here)
        self.assertEqual(self.state(), last)

    def test_a_failed_write_leaves_everything_as_it_was(self):
        self.called("patch", operations=[add(0, 0.5), add(300, 0)])
        before, snapshots = self.files(), self.called("history")["snapshots"]
        change = [add(0, 3), add(300, 3), {"op": "light", "sun": 2}]
        # Everything is written apart first, then renamed. The disk is full at every single write and rename in turn.
        for where, name in ((project, "write_new"), (project.os, "replace")):
            real, failed = getattr(where, name), 0
            while True:
                count = [0]

                def full(source, target, *more):
                    place = Path(source if name == "write_new" else target)
                    if place.is_relative_to(self.root):
                        count[0] += 1
                        if count[0] == failed + 1:
                            raise OSError("No space left on device")
                    return real(source, target, *more)
                with patch.object(where, name, full):
                    result = self.said("patch", operations=change)
                if count[0] <= failed:
                    break
                failed += 1
                self.assertTrue(result.get("isError"), (name, failed, result))
                self.assertEqual((self.files(), self.called("history")["snapshots"]), (before, snapshots), (name, failed))
            self.assertGreater(failed, 3, name)
            self.assertFalse(result.get("isError"), result)
            self.called("revert", snapshot=self.called("history")["snapshots"][0])
            before, snapshots = self.files(), self.called("history")["snapshots"]
        # Squares come before the index that names their hashes.
        order, real = [], os.replace
        with patch.object(project.os, "replace", lambda source, target: (order.append(Path(target)), real(source, target))):
            self.called("patch", operations=[add(0, 3), add(300, 3)])
        names = [p.name for p in order if p.parent == self.root / "scene.world"]
        self.assertEqual((names[-1], names.count("index.pxr"), len(names)), ("index.pxr", 1, 3))

    def test_refusal_at_the_last_world_id_preserves_the_public_revision(self):
        # Start with one real placement, then reindex after a hand edit.
        # The number of rows stays small even at the counter boundary.
        placed, = self.called("patch", large_world=True, include_image=False,
                              operations=[add(5, 5, slot=0, name="Marker")])["added_ids"]
        last = 2_147_483_646
        with project.lock(self.root, write=True):
            world = self.world()
            region, _ = world.read((0, 0))
            item, = (item for item in region.items if item["id"] == placed)
            item["id"] = last - 1
            regions.write(world.folder / "0_0.pxs", region.encode())
            world.rebuild()
        base = self.called("inspect")["revision"]
        batch = [dict(op="edit", id=last-1, height=3), add(12, 5, slot=0), add(19, 5, slot=0)]
        for trial in (True, False):
            reason = self.refused("patch", revision=base, dry_run=trial, large_world=True,
                                  include_image=False, operations=batch)
            self.assertIn("placement IDs", reason)
            self.assertEqual(self.called("inspect")["revision"], base)
        accepted = self.called("patch", revision=base, large_world=True, include_image=False, operations=batch[:2])
        self.assertEqual(accepted["added_ids"], [last])
        self.assertEqual(self.things()[last - 1]["height"], 300)
        self.assertIn("placement IDs", self.refused("patch", large_world=True, operations=[batch[2]]))
        self.called("patch", large_world=True, include_image=False, operations=[dict(op="edit", id=last, height=4)])
        self.assertEqual(self.things()[last]["height"], 400)

    def test_somebody_elses_change_of_a_square_is_a_new_revision(self):
        self.called("patch", operations=[add(300.5, 0)])
        seen = project.Project(self.root).revision
        self.world().apply([{"op": "edit", "id": regions.FIRST_ID, "height": 9}])
        self.assertNotEqual(project.Project(self.root).revision, seen)
        self.assertIn("revision", self.refused("patch", revision=seen, operations=[add(1, 1)]).lower())

    def test_a_game_moves_into_a_world_only_when_told_to(self):
        self.make("Play", "game")
        room = 128 - len(self.called("inspect", project="Play")["instances"])
        self.called("patch", project="Play", operations=[add(i, -40) for i in range(room)])
        for operation, words in ((add(3, 3), "The scene is full"), (add(0.5, 0), "need a large world"), (add(1, 1, y=3), "need a large world")):
            for able, more in ((("native",), "runs only in the desktop player"), (("native", "browser"), "send the call again with large_world=true."), ((), "")):
                with patch.object(world_tools, "GAMES", able):
                    said = self.refused("patch", project="Play", operations=[operation], **({} if able else {"large_world": True}))
                self.assertIn(words, said)
                self.assertIn(more, said)
                self.assertEqual("large_world=true" in said, bool(able))
        self.assertFalse((self.library / "Play/scene.world").exists())
        with patch.object(world_tools, "GAMES", ("native",)):
            done = self.called("patch", project="Play", operations=[add(3.5, 3)], large_world=True)
            self.assertEqual(done["world"]["added"], 1)
            # From then on it needs no word.
            self.called("patch", project="Play", operations=[add(4.5, 3)])
            tried = self.called("playtest", project="Play", styles=["expert", "idle"], seeds=1)
            self.assertEqual([tried["styles"][s]["win_rate"] for s in ("expert", "idle")], [100, 0], tried)
            self.assertIn("target=native", self.refused("export", project="Play", target="browser"))
            self.assertIn("host=native", self.refused("replay", project="Play", plan={"steps": [{"ticks": 60}]}, host="browser"))
            ran = self.called("replay", project="Play", plan={"steps": [{"ticks": 60}]}, include_image=False)
            self.assertEqual((ran["status"], ran["ticks"]), ("playing", 60))
            self.assertIn("phones", " ".join(w["message"] for w in self.called("check", project="Play")["warnings"]))

    def test_the_things_that_act_stay_and_find_room(self):
        """With the switch on, as it will be when games run inside a world."""
        root = self.make("Play", "game")
        have = {p["id"] for p in self.called("inspect", project="Play")["instances"]}
        with patch.object(world_tools, "GAMES", ("native", "browser")):
            plants = self.called("patch", project="Play", operations=[add(i, -40) for i in range(128 - len(have))])["added_ids"]
            done = self.called("patch", project="Play", operations=[
                add(5, 5), add(6, 6), {"op": "component", "id": -2, "role": "pickup", "value": 3}, add(7, 7),
                {"op": "component", "id": plants[0], "role": "pickup"}], large_world=True)  # Named, so it stays in the scene.
            self.assertEqual([i >= regions.FIRST_ID for i in done["added_ids"]], [True, False, True])
            now = self.called("inspect", project="Play")
            acts = {c["id"] for c in now["game"]["components"]}
            self.assertLessEqual(acts, {p["id"] for p in now["instances"]})
            gem = next(c for c in now["game"]["components"] if c["id"] == done["added_ids"][1])
            self.assertEqual((gem["role"], gem["value"]), ("pickup", 3))
            self.assertIn(plants[0], {p["id"] for p in now["instances"]})
            for plant in plants[1:]:
                self.assertNotIn(plant, {p["id"] for p in now["instances"]})
            # Copies of what acts act too, and lead to each other. The scenery beside them goes into the world.
            tree = done["added_ids"][0]
            door, key = self.called("patch", project="Play", operations=[
                add(8, 1), add(9, 1), {"op": "component", "id": -1, "role": "door"},
                {"op": "component", "id": -2, "role": "key", "link": -1}])["added_ids"]
            twin = self.called("patch", project="Play", operations=[
                {"op": "copy", "ids": [tree, key, plants[1], door], "dx": 30}, {"op": "component", "id": -2, "value": 9}])["added_ids"]
            self.assertEqual([i >= regions.FIRST_ID for i in twin], [True, False, True, False])
            rows = {c["id"]: c for c in self.called("inspect", project="Play")["game"]["components"]}
            self.assertEqual((rows[twin[1]]["role"], rows[twin[1]]["link"], rows[twin[1]]["value"]), ("key", twin[3], 9))
            self.assertEqual((rows[twin[3]]["role"], rows[key]["link"]), ("door", door))
            # A plain thing from the world can act in its copy.
            pick = self.called("patch", project="Play", operations=[
                {"op": "copy", "ids": [tree], "dx": 2}, {"op": "component", "id": -1, "role": "pickup"}])["added_ids"][0]
            self.assertLess(pick, regions.FIRST_ID)
            self.assertRegex(self.refused("patch", project="Play", operations=[{"op": "copy", "ids": [key], "dx": 0.5}]),
                             "Things that act stand on whole metres.* New thing 1 of this call acts, but x is [0-9.-]+, which is no whole number")
            for wrong, words in ((dict(slot=30), "slot 30 is only for scenery"), (dict(y=1, solid=False), "y, solid are only for scenery"),
                                 (dict(x=2000), "x is 2000, and the scene goes from -1850 to 1850")):
                self.assertIn(words, self.refused("patch", project="Play", operations=[
                    add(**{"x": 1, "z": 1, **wrong}), {"op": "component", "id": -1, "role": "pickup"}]))
            # What stands in the world cannot act there, and nothing that acts can stand on half metres.
            self.assertIn("cannot act there", self.refused("patch", project="Play", operations=[
                {"op": "component", "id": done["added_ids"][0], "role": "pickup"}]))
            self.assertIn("Things that act stand on whole metres", self.refused("patch", project="Play", operations=[
                add(1.5, 1), {"op": "component", "id": -1, "role": "pickup"}]))
        self.assertTrue((root / "scene.world/index.pxr").is_file())
        with patch.object(world_tools, "GAMES", ()):
            found = self.called("check", project="Play")
        self.assertIn("The game does not show it", found["issues"][-1]["message"])

    def test_stream_rule_targets_belong_to_named_squares_and_follow_history(self):
        root = self.make("Grove", "game")
        name = {"project": root.name}
        def patch(*ops, **args):
            return self.called("patch", **name, operations=list(ops), large_world=True, **args)
        def reject(*ops):
            return self.refused("patch", **name, operations=list(ops), large_world=True)
        def rules():
            return self.called("inspect", **name)["game"]["rules"]
        start = len(rules())
        rule = dict(op="rule", index=start, event="start", action="remove_scenery", object=-2, square=[1, -1])
        batch = [add(3, 5), add(65, -67), {"op": "component", "id": -1, "role": "pickup"}, rule]
        before = self.files(root)
        trial = patch(*batch, dry_run=True)
        self.assertEqual(before, self.files(root))
        done = patch(*batch)
        here, tree = done["added_ids"]
        self.assertEqual(trial["added_ids"], [here, tree])
        self.assertLess(here, regions.FIRST_ID)
        self.assertGreaterEqual(tree, regions.FIRST_ID)
        item = self.called("query", **name, x=65, z=-67, radius=1)["matches"][0]
        self.assertEqual((item["id"], item["square"]), (tree, [1, -1]))
        row = rules()[start]
        self.assertEqual((row["object"], row["square"]), (tree, [1, -1]))
        self.assertNotIn("value", row)
        edit = dict(op="rule", index=start, rule_id=row["rule_id"])
        for fields in (dict(square=[0, 0]), dict(object=here), dict(object=0), dict(value=2),
                       dict(square=[1, -1], value=3), dict(square=[-33, 1]), dict(action="win", square=[1, -1])):
            reject(dict(edit, **fields))
        move = dict(op="edit", id=tree, x=-65)
        erase = dict(op="remove", id=tree)
        self.assertIn("square", reject(move))
        self.assertIn("square", reject(erase))
        moved = patch(move, dict(edit, square=[-1, -1]))
        self.assertEqual(rules()[start]["square"], [-1, -1])
        self.called("revert", **name, snapshot=moved["snapshot"])
        self.assertEqual(rules()[start], row)
        self.assertEqual(self.called("query", **name, x=65, z=-67, radius=1)["matches"][0], item)
        patch(erase, dict(edit, action="win"))
        self.assertFalse({"object", "square", "value"} & rules()[start].keys())

    def test_actors_in_squares_play_and_follow_history(self):
        root = self.make("Grove", "game")
        name = {"project": root.name}
        def patch(*ops, **args):
            return self.called("patch", **name, operations=list(ops), large_world=True, **args)
        def game():
            return self.called("inspect", **name)["game"]
        def replay(ticks=360, x=100):
            return self.called("replay", **name, revision=project.Project(root).revision, plan=dict(steps=[dict(ticks=ticks, x=x)]))
        start = len(game()["rules"])
        before = self.state_of(root)
        gem = [add(0, 40), dict(op="component", id=-1, role="pickup", flags=["template"], value=5)]
        wait = dict(op="rule", index=start, event="collected", subject=-2, count=1, action="score", value=100)
        done = patch(*gem, add(4, 8, acts=-1), add(9, 8, acts=-1), add(700.5, 3.25, acts=-1), wait)
        template, near, second, far = done["added_ids"]
        self.assertLess(template, regions.FIRST_ID)
        self.assertGreaterEqual(near, regions.FIRST_ID)
        self.assertEqual(game()["systems"], {"streaming": {"wake": 48, "keep": False}})
        row = self.called("query", **name, x=700.5, z=3.25, radius=1)["matches"][0]
        self.assertEqual((row["id"], row["acts"]), (far, template))
        self.assertEqual(game()["rules"][start]["subject"], near)
        found = self.called("check", **name)
        self.assertTrue(found["ok"], found)
        # Both near gems, and the rule about the first one alone.
        ran = replay()
        self.assertEqual(ran["score"], 110, ran)
        # Without its template or its place in the world nothing may stay behind.
        self.assertIn("acts", self.refused("patch", **name, operations=[dict(op="edit", id=near, acts=0)], large_world=True))
        self.assertIn("template", self.refused("patch", **name, operations=[add(3, 3, acts=1)], large_world=True))
        self.refused("patch", **name, operations=[dict(op="remove", id=near)], large_world=True)
        plain = patch(dict(op="edit", id=second, acts=0))
        self.assertEqual(replay()["score"], 105)
        self.called("revert", **name, snapshot=plain["snapshot"])
        self.assertEqual(replay()["score"], 110)
        changed = patch(dict(op="streaming", wake=16, keep=True))
        self.assertEqual(game()["systems"], {"streaming": {"wake": 16, "keep": True}})
        self.called("revert", **name, snapshot=changed["snapshot"])
        self.called("revert", **name, snapshot=done["snapshot"])
        self.assertEqual(self.state_of(root), before)

    def test_recorded_scene_and_world_receipt_are_published_together(self):
        root = self.make("Grove", "game")
        name = {"project": root.name}
        added = self.called("patch", **name, operations=[add(6.5, 0)], large_world=True)
        tree = added["added_ids"][0]
        index = len(self.called("inspect", **name)["game"]["rules"])
        edit = dict(operations=[dict(op="rule", index=index, event="time", count=10,
                                    action="remove_scenery", object=tree, square=[0, 0])])
        folder = root / ".mcp-history"
        recorded = set(folder.iterdir())
        with patch.dict(project.STORAGE_LIMITS, {".mcp-history": len(recorded) + 1}):
            self.assertIn("world receipt", self.refused("patch", **name, **edit))
        with patch.object(os, "replace", side_effect=OSError("interrupted")):
            self.refused("patch", **name, **edit)
        self.assertEqual(set(folder.iterdir()), recorded)
        taken = folder / "1798506164896929871-0123456789ab.pxs.world"
        taken.write_bytes(b"reserved")
        with patch.object(project, "snapshot_name", return_value=taken.name[:-6]):
            self.refused("patch", **name, **edit)
        self.assertEqual(taken.read_bytes(), b"reserved")
        self.assertEqual(set(folder.iterdir()), recorded | {taken})
        taken.unlink()
        done = self.called("patch", **name, **edit)
        scene = folder / done["snapshot"]
        proof = scene.with_suffix(".pxs.world")
        self.assertEqual(set(folder.iterdir()), recorded | {scene, proof})
        self.assertEqual(self.called("history", **name)["snapshots"][0], scene.name)
        stamp = (hashlib.sha256((root / "scene.world/index.pxr").read_bytes()).hexdigest() + "\n").encode()
        self.assertEqual(proof.read_bytes(), stamp)
        plan = dict(steps=[dict(ticks=150)])
        args = dict(**name, revision=done["revision"])
        invitation = self.called("show", **args, tick=120, plan=plan)
        self.assertEqual(invitation["tick"], 120)
        self.assertTrue(self.called("show", **args, tick=120, plan=plan)["repeated"])
        self.refused("show", **args, tick=120, plan=plan, digest="0" * 16)
        proof.unlink()
        self.assertIn("receipt", self.refused("history", **args, snapshot=scene.name, plan=plan))
        for wrong in (stamp[:-1], b"1" * 64 + b"\n", stamp + b"x"):
            proof.write_bytes(wrong)
            self.refused("history", **args, snapshot=scene.name, plan=plan)
        proof.unlink()
        proof.symlink_to(scene.name)
        self.refused("history", **args, snapshot=scene.name, plan=plan)
        proof.unlink()
        proof.write_bytes(stamp)
        changed = self.called("patch", **name, operations=[dict(op="edit", id=tree, height=3)])
        self.assertIn("world changed", self.refused("history", **name, revision=changed["revision"],
                                                   snapshot=scene.name, plan=plan))
        self.assertEqual(proof.read_bytes(), stamp)

    def test_stream_rule_requires_a_verified_world_and_a_unique_added_target(self):
        root = self.make("Fell", "game")
        name = {"project": root.name}
        start = len(self.called("inspect", **name)["game"]["rules"])
        rule = dict(op="rule", index=start, event="start", action="remove_scenery", object=-1, square=[0, 0])
        def reject(*ops):
            return self.refused("patch", **name, operations=list(ops), large_world=True)
        self.assertIn("before", reject(rule, add(4, 1)))
        self.assertIn("world", reject(dict(rule, object=1)))
        self.assertIn("actor", reject(add(4, 1), dict(op="component", id=-1, role="zone"), rule))
        self.assertIn("square", reject(add(4, 1), {k: v for k, v in rule.items() if k != "square"}))
        tree, other = self.called("patch", **name, operations=[add(4, 1), add(7, 1), rule], large_world=True)["added_ids"]
        self.called("patch", **name, operations=[dict(op="rule", index=start, object=other)])
        self.assertEqual(self.called("inspect", **name)["game"]["rules"][start]["object"], other)
        square = world_tools.folder(project.Project(root)) / "0_0.pxs"
        data = square.read_bytes()
        square.write_bytes(data + b"\n")
        self.assertIn("0", reject(dict(rule, object=tree)))
        square.write_bytes(data)
        self.called("patch", **name, operations=[dict(op="rule_remove", index=start), dict(op="remove", id=other)])

    def test_a_copied_level_has_a_world_of_its_own(self):
        root = self.make("Play", "game")
        with patch.object(world_tools, "GAMES", ("native", "browser")):
            self.called("patch", project="Play", operations=[add(300.5, 0)], large_world=True)
            self.called("level", project="Play", revision=project.Project(root).revision, action="copy", level=1, name="Twin")
            self.called("patch", project="Play", level=2, operations=[{"op": "edit", "id": regions.FIRST_ID, "height": 9}])
            heights = [self.called("query", project="Play", level=n, x=300, z=0, radius=2)["matches"][0]["height"] for n in (1, 2)]
            self.assertEqual(heights, [5, 9])
            before = self.called("history", project="Play")["snapshots"][0]
            self.called("revert", project="Play", snapshot=before)
            self.assertEqual(self.called("query", project="Play", level=2, x=300, z=0, radius=2)["matches"][0]["height"], 5)

    def test_level_undo_reattaches_existing_world_and_refuses_detached_edits_during_preview(self):
        root = self.make("Play", "game")
        def level(action, **args):
            return self.called("level", project="Play", revision=project.Project(root).revision, action=action, **args)
        self.called("patch", project="Play", operations=[add(300.5, 0)], large_world=True)
        added = level("copy", level=1, name="Twin")
        gone = level("remove", level=2)
        folder = root / "levels/twin.world"
        ground = folder / "ground.png"
        shutil.copyfile(SDK / "shaders/studio-mark.png", ground)
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        detached = root / "levels/twin.pxs"
        raw = detached.read_bytes()
        manifest = (root / "parallax.json").read_bytes()
        for file in (detached, ground):
            saved = file.read_bytes()
            with patch.object(project, "render", lambda *a, **k: file.write_bytes(saved + b"\n")):
                result = self.said("revert", project="Play", snapshot=gone["snapshot"])
            self.assertTrue(result.get("isError"), str(result)[:240])
            self.assertIn("changed during preview", result["content"][0]["text"])
            self.assertEqual((root / "parallax.json").read_bytes(), manifest)
            file.write_bytes(saved)
        self.called("revert", project="Play", snapshot=gone["snapshot"])
        self.assertEqual(self.called("query", project="Play", level=2, x=300, z=0, radius=2)["matches"][0]["height"], 5)
        self.called("revert", project="Play", snapshot=added["snapshot"])
        level("add", scene="levels/twin.pxs", name="New name")
        self.assertEqual(detached.read_bytes(), raw)
        self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)

    def test_copy_with_ground_rolls_back_then_preserves_the_binary(self):
        root = self.make("Play", "game")
        self.called("patch", project="Play", operations=[add(300.5, 0)], large_world=True)
        source = root / "scene.world/ground.png"
        shutil.copyfile(SDK / "shaders/studio-mark.png", source)
        # An unrelated world must not be claimed by a new scene of that name.
        occupied = root / "levels/twin.world"
        occupied.mkdir(parents=True)
        (occupied / "keep").write_bytes(b"keep")
        def state():
            return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        before = state()
        replace, attempted = os.replace, []
        def interrupted(made, target):
            replace(made, target)
            if Path(target) == root / "levels/twin-2.world/ground.png":
                attempted.append(target)
                self.assertEqual(Path(target).read_bytes(), source.read_bytes())
                raise OSError("Interrupted before manifest switch")
        args = dict(project="Play", revision=project.Project(root).revision, action="copy", level=1, name="Twin")
        with patch.object(project.os, "replace", interrupted):
            self.refused("level", **args)
        self.assertEqual(len(attempted), 1)
        self.assertEqual(state(), before)
        self.assertFalse((root / "levels/twin-2.world").exists())
        self.called("level", **args)
        copied = root / "levels/twin-2.world/ground.png"
        self.assertEqual(copied.read_bytes(), source.read_bytes())
        self.assertFalse(copied.samefile(source))
        self.assertEqual((occupied / "keep").read_bytes(), b"keep")

    def test_failed_world_index_update_preserves_manifest_models_and_scene(self):
        self.called("patch", operations=[add(300.5, 0)])
        def state():
            return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = state()
        # Every file is written apart first. The write is lost right after the new index is in place.
        replace, seen = os.replace, []
        def interrupted(source, target):
            replace(source, target)
            if Path(target).resolve().parent == (self.root / "scene.world").resolve() and not seen:
                seen.append(target)
                raise OSError("Lost the write after updating the world index")
        with patch.object(project.os, "replace", interrupted):
            result = self.said("add_asset", revision=project.Project(self.root).revision, asset="rowboat")
        self.assertTrue(result.get("isError"))
        self.assertTrue(seen)
        after = state()
        self.assertEqual(sorted(before), sorted(after))
        self.assertEqual({p for p in before if before[p] != after[p]}, set())
        self.assertEqual(self.world().problems(), [])

    def test_a_25th_model_is_for_the_world_and_the_index_follows_the_models(self):
        self.called("patch", operations=[add(300.5, 0)])
        slots = len(self.called("inspect")["assets"])
        while slots < 25:
            self.called("add_asset", revision=project.Project(self.root).revision, asset="rowboat")
            slots += 1
        self.assertEqual(self.world().problems(), [])
        boat = self.called("patch", operations=[add(10, 10, slot=24)])["added_ids"][0]
        self.assertEqual(self.called("query", x=10, z=10, radius=0)["matches"][0]["id"], boat)
        self.assertEqual(self.called("check")["issues"], [])
        path = next((self.root / "scene.world").glob("2_0.pxs"))
        path.write_bytes(path.read_bytes().replace(b" 500 ", b" 501 "))
        self.assertIn("does not match", self.called("check")["issues"][0]["message"])

    def shown(self):
        """What a player sees in all levels, in the scene and beside it."""
        now, out = project.Project(self.root), {}
        for n in range(1, len(now.levels) + 1):
            level = now.at(n)
            out.update({(n, i["id"]): (now.slots[i["slot"]], level.scene.materials[i["slot"]]) for i in level.scene.instances})
            if world_tools.exists(level):
                world = world_tools.squares(level)
                models, rows = world.index()
                out.update({(n, i["id"]): (now.slots[i["slot"]], models[i["slot"]]["half_x"]) for key in rows for i in world.read(key)[0].items})
        return out

    def everything(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_removing_a_model_knows_the_large_world_and_slots_beyond_the_scene(self):
        self.called("patch", operations=[add(300.5, 0), add(301.5, 200, slot=1)])
        while len(self.called("inspect")["assets"]) < 27:
            self.called("add_asset", revision=project.Project(self.root).revision, asset="rowboat" if len(self.called("inspect")["assets"]) % 2 else "lighthouse")
        last = self.called("patch", operations=[add(10, 10, slot=26), add(310.5, 3, slot=26), add(20, 20, slot=5)])["added_ids"]
        before, seen = self.everything(), self.shown()

        def remove(slot, **more):
            return self.called("model_remove", revision=project.Project(self.root).revision, slot=slot, **more)
        # In use only beside the scene: refused, and nothing changed.
        self.assertIn(f"thing {last[2]} of the large world", self.refused("model_remove", revision=project.Project(self.root).revision, slot=5))
        self.assertEqual(self.everything(), before)
        self.assertEqual(remove(6, dry_run=True)["moved"]["from"], 26)
        self.assertEqual(self.everything(), before)
        done = remove(6)
        self.assertEqual((done["moved"]["from"], done["moved"]["to"], len(self.called("inspect")["assets"])), (26, 6, 26))
        self.assertEqual(self.shown(), seen)
        self.assertEqual((self.called("check")["issues"], self.world().problems()), ([], []))
        # A slot that no scene can use, and then all the way back.
        beyond = remove(24)
        self.assertEqual(self.shown(), seen)
        self.assertEqual(self.world().problems(), [])
        early = [t for t in done["undo"] if t.endswith(".json")][-1]
        self.assertIn(next(t for t in beyond["undo"] if t.endswith(".json")), self.refused("revert", snapshot=early))
        for token in beyond["undo"]:
            self.called("revert", snapshot=token)
            self.assertEqual(self.shown(), seen)
        # Only the bindings back, without the change of the world between them: another model would appear. The answer names
        # every snapshot between, and following it leads home.
        self.called("revert", snapshot=done["undo"][0])
        said = self.refused("revert", snapshot=done["undo"][-1])
        self.assertIn("would show another model", said)
        for token in done["undo"][1:-1]:
            self.assertIn(token, said)
        self.assertEqual(self.shown(), seen)
        for token in done["undo"][1:]:
            self.called("revert", snapshot=token)
            self.assertEqual(self.shown(), seen)
        now = self.everything()
        self.assertEqual({k: v for k, v in now.items() if not k.startswith(".")}, {k: v for k, v in before.items() if not k.startswith(".")})

    def test_a_character_gets_a_slot_that_can_act_and_scenery_makes_room(self):
        """A large world has more models than slots that act. The model that moves shows the same everywhere."""
        while (n := len(self.called("inspect")["assets"])) < 25:
            self.called("add_asset", revision=project.Project(self.root).revision, asset="rowboat" if n % 2 else "lighthouse")
        # The scene uses all slots that act but 7, and 7 shows in the world.
        self.called("patch", operations=[add(n * 4, 10, slot=n) for n in range(24) if n != 7])
        self.called("patch", operations=[add(300.5, 9, slot=7), add(9.5, 3, slot=24)])
        before, seen = self.everything(), self.shown()
        # `character` calls with the revision of now, as an agent does after inspect.
        character = lambda **more: self.called("character", revision=project.Project(self.root).revision, character={"kind": "quadruped", "name": "Scout"}, **more)
        dry = character(dry_run=True)
        self.assertEqual((dry["made_room"]["from"], dry["made_room"]["to"]), (7, 25))
        self.assertEqual(self.everything(), before)
        done = character()
        self.assertEqual((done["slot"], done["made_room"]["to"], len(self.called("inspect")["assets"])), (7, 25, 26))
        self.assertIn("component", done["next"])
        self.assertEqual(self.shown(), seen)
        self.assertEqual(self.world().problems(), [])
        # Nobody has placed the first one yet, and it keeps its slot. The next one is scenery, and says so.
        still = character()
        self.assertEqual((still["slot"], "made_room" in still), (26, False))
        self.assertIn("Slot 26 is only for scenery", still["next"])
        moved = self.called("animation", revision=project.Project(self.root).revision, slot=26, clips={"cheer": "idle"})
        self.assertIn("Slot 26 is only for scenery", moved["note"])
        self.assertNotIn("note", self.called("animation", revision=project.Project(self.root).revision, slot=7, clips={"cheer": "idle"}))
        placed = self.called("patch", operations=[add(320.5, 4, slot=26)])
        self.assertEqual(placed["world"]["added"], 1)
        self.assertEqual((self.called("check")["issues"], self.world().problems()), ([], []))
        self.assertIn("Use an active model slot, 0 to 26", self.refused("animation", revision=project.Project(self.root).revision, slot=40, clips={"cheer": "idle"}))

    def test_undo_after_a_character_made_room(self):
        while (n := len(self.called("inspect")["assets"])) < 24:
            self.called("add_asset", revision=project.Project(self.root).revision, asset="rowboat" if n % 2 else "lighthouse")
        self.called("patch", operations=[add(300.5, n, slot=n) for n in range(24)])
        before, seen = self.everything(), self.shown()
        done = self.called("character", revision=project.Project(self.root).revision, character={"kind": "quadruped", "name": "Scout"})
        self.assertEqual((done["slot"], done["made_room"]["to"], self.shown()), (23, 24, seen))
        for token in done["undo"]:
            self.called("revert", snapshot=token)
            self.assertEqual(self.shown(), seen)
        now = self.everything()
        self.assertEqual({k: v for k, v in now.items() if not k.startswith((".", "models/"))}, {k: v for k, v in before.items() if not k.startswith((".", "models/"))})

    def test_clear_takes_an_area_and_one_undo_brings_it_back(self):
        self.called("patch", operations=[add(300.5 + n, 0, group="Wood/Oak" if n % 2 else "Woodland", slot=n % 2) for n in range(10)]
                    + [add(340.5, 0, group="Wood")])
        seen = self.state()
        self.assertIn("Nothing of the large world", self.refused("patch", operations=[dict(op="clear", x=0, z=900, radius=5)]))
        self.assertIn("unknown", self.refused("patch", operations=[dict(op="clear", x=0, z=0, radius=5, height=3)]).lower())
        # A group with those inside it, and never one whose name only begins the same.
        done = self.called("patch", operations=[dict(op="clear", x=305, z=0, radius=50, group="Wood")])
        self.assertEqual(done["world"]["removed"], 6)
        self.called("revert", snapshot=done["snapshot"])
        self.assertEqual(self.state(), seen)
        self.assertEqual(self.called("patch", operations=[dict(op="clear", x=300.5, z=0, radius=4.1, slot=0)])["world"]["removed"], 3)
        rest = self.called("patch", operations=[dict(op="clear", x=305, z=0, radius=50), dict(op="clear", x=305, z=0, radius=20), add(305.5, 0)])
        self.assertEqual(rest["world"], {"added": 1, "removed": 8, "squares": [[2, 0], [3, 0]]})
        self.assertEqual(self.world().problems(), [])

    def test_a_meadow_grows_changes_and_comes_back(self):
        lines = lambda: [line for line in (self.root / "scene.world/index.pxr").read_text().split("\n") if line.startswith("meadow")]
        grass = {"op": "meadow", "name": "Grass", "slots": [1]}
        self.called("patch", operations=[add(300.5, 0)])
        bare = self.files()
        for wrong, said in (({"name": "Grass"}, "needs slots"), ({"slots": [99]}, "uses model 99"), ({"height": [2, 1]}, "[lowest, highest]"),
                            ({"density": 4, "reach": 120}, "at most|The most is"), ({"area": [1, 2]}, "[x, z, radius]"), ({"density": 9}, "density"),
                            ({"clear": [[0, 0, 0]]}, "In clear, a circle"),
                            ({"name": "Tall grass"}, "1 to 24 letters"), ({"slots": [1, 1]}, "twice"), ({"area": [5000, 0, 9]}, "4096")):
            op = {k: v for k, v in {**grass, **wrong}.items() if wrong != {"name": "Grass"} or k != "slots"}
            text = self.refused("patch", operations=[op])
            self.assertTrue(any(part in text for part in said.split("|")), text)
        self.assertIn("no meadow Reed. Meadows here: none", self.refused("patch", operations=[{"op": "meadow_remove", "name": "Reed"}]))
        first = self.called("patch", operations=[grass, {**grass, "name": "Flowers", "slots": [0, 1], "density": .25, "area": [10, -20, 30],
                                                                "clear": [[0, 0, 4], [9, -9, 48, 4]], "keep_off": [], "wind": False}])
        self.assertEqual(first["world"]["meadows"], ["Grass", "Flowers"])
        self.assertEqual(lines(), ["meadow Grass 1 50 60 30 60 50 3 0 0 0 1 1 0", "meadow Flowers 1 25 60 30 60 50 8 10 -20 30 2 0 1 2 0 0 4 0 9 -9 48 4"])
        # The same name changes only what it says, together with things of the squares.
        second = self.called("patch", operations=[{"op": "meadow", "name": "Grass", "density": 1.5, "height": [.1, .2]}, add(301.5, 0)])
        self.assertNotEqual(first["revision"], second["revision"])
        self.assertEqual(lines()[0], "meadow Grass 1 150 60 10 20 50 3 0 0 0 1 1 0")
        self.assertEqual(self.called("inspect")["large_world"]["meadows"][0]["density"], 1.5)
        self.assertEqual(self.world().problems(), [])
        # Other edits, a new measurement and one more model leave them alone.
        self.called("patch", operations=[dict(op="clear", x=301.5, z=0, radius=.6)])
        self.called("add_asset", revision=project.Project(self.root).revision, asset="rowboat")
        self.world().rebuild()
        self.assertEqual(lines()[0], "meadow Grass 1 150 60 10 20 50 3 0 0 0 1 1 0")
        self.called("patch", operations=[{"op": "meadow_remove", "name": "Flowers"}])
        self.assertEqual(len(lines()), 1)
        self.called("revert", snapshot=second["snapshot"])
        self.assertEqual(lines(), ["meadow Grass 1 50 60 30 60 50 3 0 0 0 1 1 0", "meadow Flowers 1 25 60 30 60 50 8 10 -20 30 2 0 1 2 0 0 4 0 9 -9 48 4"])
        self.called("revert", snapshot=first["snapshot"])
        self.assertEqual(lines(), [])
        self.assertEqual({k: v for k, v in self.files().items() if "index" not in k}, {k: v for k, v in bare.items() if "index" not in k})

    def test_a_meadow_alone_makes_a_world_and_holds_its_model(self):
        self.make("Play", "game")
        root = self.library / "Play"
        op = {"op": "meadow", "name": "Moss", "slots": [1]}
        with patch.object(world_tools, "GAMES", ("native", "browser")):
            self.assertIn("large_world=true", self.refused("patch", project="Play", operations=[op]))
            slot = len(self.called("inspect", project="Play")["assets"])
            for _ in range(2):
                self.called("add_asset", project="Play", revision=project.Project(root).revision, asset="rowboat")
            made = self.called("patch", project="Play", operations=[{**op, "slots": [slot + 1]}], large_world=True)
            text = self.refused("model_remove", project="Play", revision=made["revision"], slot=slot + 1)
            self.assertIn("meadow Moss", text)
            gone = self.called("model_remove", project="Play", revision=made["revision"], slot=slot)
            self.assertEqual([m["slots"] for m in world_tools.meadows(project.Project(root))], [[slot]])
            for token in gone["undo"]:
                self.called("revert", project="Play", snapshot=token)
            self.assertEqual([m["slots"] for m in world_tools.meadows(project.Project(root))], [[slot + 1]])
            self.called("revert", project="Play", snapshot=made["snapshot"])
            self.assertFalse((root / "scene.world").exists())

    def test_a_new_meadow_leaves_the_water_of_the_scene_bare(self):
        self.make("Play", "game")
        root, op = self.library / "Play", {"op": "meadow", "name": "Moss", "slots": [1]}
        with patch.object(world_tools, "GAMES", ("native", "browser")):
            self.called("patch", project="Play", operations=[{"op": "stream", "through": [[-28, -6], [-10, 3], [6, -2], [28, 5]]}, op], large_world=True)
            clear = world_tools.meadows(project.Project(root))[0]["clear"]
            self.assertTrue(3 < len(clear) <= 16)
            for x, z in ((-28, -6), (-19, -1.5), (-10, 3), (6, -2), (17, 1.5), (28, 5)):
                for side in (-3, 3):
                    self.assertTrue(any((x - c[0]) ** 2 + (z + side - c[1]) ** 2 < c[2] ** 2 for c in clear), (x, z, clear))
            self.assertFalse(any((c[0]) ** 2 + (12 - c[1]) ** 2 < c[2] ** 2 for c in clear))

    def test_check_names_models_that_nothing_shows(self):
        self.make("Play", "game")
        def idle():
            return [w["message"] for w in self.called("check", project="Play")["warnings"] if w["code"] == "unused_model"]
        self.assertEqual(idle(), [])
        self.enterContext(patch.object(world_tools, "IDLE", 0))
        slot = len(self.called("inspect", project="Play")["assets"])
        root = self.library / "Play"
        self.called("add_asset", project="Play", revision=project.Project(root).revision, asset="rowboat")
        self.assertRegex(idle()[0], f"Nothing shows .* slots .*{slot}[.] project_model_remove")
        with patch.object(world_tools, "GAMES", ("native", "browser")):
            self.called("patch", project="Play", operations=[add(300.5, 5, slot=slot)], large_world=True)
            self.assertNotRegex(idle()[0], f"slots .*{slot}[.] project_model_remove")

    def test_the_answer_says_where_new_things_went(self):
        self.make("Play", "game")
        with patch.object(world_tools, "GAMES", ("native", "browser")):
            self.assertNotIn("added_to", self.called("patch", project="Play", operations=[add(3, 3)]))
            done = self.called("patch", project="Play", operations=[add(5, 5)], large_world=True)
            self.assertEqual(done["added_to"], {"large_world": 1})

    def test_the_browser_gets_a_folder_and_nothing_is_left_out_in_silence(self):
        self.called("patch", operations=[add(300.5, 0)])
        done = self.called("export", target="browser", format="folder")
        out = (self.library / done["player"]).parent
        self.assertTrue((out / "world/world.json").is_file())
        self.assertIn("format=folder", self.refused("export", target="browser"))
        self.assertIn("no desktop export yet", self.refused("export"))


if __name__ == "__main__":
    unittest.main()
