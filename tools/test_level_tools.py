#!/usr/bin/env python3
"""Games with several levels over MCP: PLAY.md section 14. Real scenes and the real bin/play, no graphics."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import project_mcp as project
import test_game_mcp
from test_game_mcp import DRONE, GameCase, GEM, GOAL, HERO

CAVE = "levels/crystal-cave.pxs"
# Three steps from the start, so that every run is short and won.
NEAR = {"op": "edit", "id": GOAL, "x": 0, "z": 3}


class LevelTests(GameCase):
    def now(self, **args):
        return self.answer("inspect", **args)

    def answer(self, name, /, **args):
        """What the tool said itself. The helpers of GameCase complete it with level 1."""
        result = self.call_raw(name, **args)
        self.assertNotIn("isError", {k: v for k, v in result.items() if v}, result["content"][0])
        return result["structuredContent"]

    def level(self, action, **args):
        return self.answer("level", revision=self.now()["revision"], action=action, **args)

    def edit(self, level, *operations):
        return self.answer("patch", revision=self.now()["revision"], level=level, operations=list(operations))

    def names(self):
        return [(row["name"], row["scene"]) for row in json.loads(self.meta.read_bytes()).get("levels", [])]

    def three(self):
        """The starter, a copy of it and a level made from its player."""
        self.level("copy", level=1, name="Crystal cave")
        self.level("add", name="The tower")

    def draft_from(self, *edits):
        if edits:
            self.edit(1, *edits)
        self.assertTrue(self.answer("check")["ok"])
        original = self.scene.read_bytes()
        revision = self.now()["revision"]
        plan = self.level("add", name="Next", dry_run=True)
        self.assertEqual(self.now()["revision"], revision)
        self.assertFalse((self.root / "levels").exists())
        done = self.level("add", name="Next")
        self.assertEqual(self.scene.read_bytes(), original)
        problems = {i["code"] for i in self.answer("check", level=2)["issues"]}
        self.assertEqual(problems, {"no_goal", "no_lose"})
        self.assertEqual([p["id"] for p in self.now(level=2)["instances"]], [HERO])
        self.assertEqual(done["levels"], plan["levels"])
        self.assertEqual(done["draft"], plan["draft"])
        self.assertEqual(done["draft"]["kept"], [HERO])
        self.assertIn(DRONE, done["draft"]["omitted"])
        self.level("copy", name="Full", level=1)
        self.assertEqual((self.root / "levels/full.pxs").read_bytes(), original)
        self.assertTrue(self.answer("check", level=3)["ok"])
        return project.Project(self.root).open(2).scene.game.systems, done["draft"]

    STOPPED = {"op": "component", "id": DRONE, "role": "hazard", "motion": "still", "lift": 0, "value": 1}

    def test_draft_from_starter(self):
        self.draft_from()

    def test_draft_with_stationary_hazard(self):
        self.draft_from(self.STOPPED)

    def test_draft_leaves_the_body_with_its_owner(self):
        systems, _ = self.draft_from(self.STOPPED, {"op": "bodies", "id": DRONE, "mass": 30, "shape": "box"})
        self.assertNotIn("bodies", systems)

    def test_draft_leaves_another_figures_tuning_with_its_owner(self):
        systems, _ = self.draft_from({"op": "figure", "id": GOAL, "stride": 125})
        self.assertNotIn("figure", systems)

    def test_draft_keeps_the_players_stride(self):
        systems, _ = self.draft_from({"op": "figure", "id": HERO, "stride": 125})
        self.assertEqual(systems["figure"][0]["stride"], 125)

    def test_draft_forgets_a_missing_gaze_target(self):
        systems, plan = self.draft_from({"op": "figure", "id": HERO, "look_at": DRONE})
        self.assertEqual(systems["figure"][0]["look_at"], 0)
        self.assertEqual(plan["cleared"], [{"id": HERO, "field": "figure.look_at", "was": DRONE}])

    def test_draft_can_request_the_same_goal_as_studio(self):
        self.edit(1, {"op": "figure", "id": HERO, "look_at": GOAL}, {"op": "figure", "id": GOAL, "stride": 125})
        made = self.level("add", name="Blank", layout="starter")
        self.assertEqual(made["draft"]["kept"], [HERO, GOAL])
        self.assertFalse(made["draft"]["cleared"])
        self.assertEqual([p["code"] for p in self.answer("check", level=2)["issues"]], ["no_lose"])
        rows = project.Project(self.root).open(2).scene.game.systems["figure"]
        self.assertEqual((rows[0]["look_at"], rows[1]["stride"]), (GOAL, 125))
        self.edit(2, {"op": "game", "time_limit": 500})
        self.assertTrue(self.answer("check")["ok"])
        self.assertTrue(self.answer("playtest", level=2, styles=["expert"])["winnable"])

    def test_draft_selects_a_source_before_inserting_and_rejects_ambiguous_requests(self):
        self.level("copy", level=1, name="Second")
        self.edit(2, {"op": "edit", "id": HERO, "name": "Ada"})
        self.level("add", level=2, to=1, name="New")
        self.assertEqual(self.now(level=1)["instances"][0]["name"], "Ada")
        revision = self.now()["revision"]
        for args in (dict(action="copy", name="Next", level=1, layout="player"),
                     dict(action="add", name="Bad", layout="other"),
                     dict(action="add", name="Bad", scene="missing.pxs", level=1),
                     dict(action="add", name="Next", layout="starter", scene="missing.pxs")):
            self.refuse("level", revision=revision, **args)
        self.assertEqual(self.now()["revision"], revision)

    def test_draft_is_reviewable_and_can_be_retried_after_a_lost_reply(self):
        request = dict(action="add", name="Next", layout="starter", request_id="level_0001", revision=self.now()["revision"])
        self.answer("level", **request, dry_run=True)
        self.assertFalse((self.root / ".mcp-requests").exists())
        saved = self.answer("level", **request)
        self.assertFalse(saved["repeated"])
        self.assertEqual(saved["base_revision"], request["revision"])
        self.assertTrue(saved["snapshot"].endswith(".json"))
        self.server = test_game_mcp.bridge.Server()
        self.server.handle(test_game_mcp.request("initialize"))
        again = self.answer("level", **dict(reversed(list(request.items()))))
        self.assertTrue(again["repeated"])
        for key in ("revision", "level", "levels", "snapshot", "request_id"):
            self.assertEqual(again[key], saved[key])
        for name, args in (("level", dict(request, name="Other")), ("patch", dict(revision=request["revision"],
                request_id=request["request_id"], operations=[{"op": "light", "sun": 2}]))):
            self.assertEqual(self.call_raw(name, **args)["structuredContent"]["error"], "request_conflict")
        other = self.edit(1, {"op": "edit", "id": HERO, "name": "Ada"})
        stale = self.call_raw("level", **request)["structuredContent"]
        self.assertEqual(stale["error"], "stale_revision")
        self.assertEqual(stale["applied_revision"], saved["revision"])
        self.assertEqual(stale["revision"], other["revision"])
        self.assertEqual(len(self.names()), 2)
        undo = self.answer("revert", revision=other["revision"], snapshot=saved["snapshot"])
        self.assertNotIn("levels", self.now())
        self.assertEqual(self.now()["instances"][0]["name"], "Ada")
        self.answer("revert", revision=undo["revision"], snapshot=undo["snapshot"])
        self.assertEqual(len(self.names()), 2)
        self.assertEqual(self.now(level=1)["instances"][0]["name"], "Ada")

    def test_the_list_changes_and_every_file_stays(self):
        first = self.scene.read_bytes()
        made = self.level("copy", level=1, name="Crystal cave")
        self.assertEqual(self.names(), [("Level 1", "scene.pxs"), ("Crystal cave", CAVE)])
        self.assertEqual((made["level"], [row["name"] for row in made["levels"]]), (2, ["Level 1", "Crystal cave"]))
        self.assertEqual((self.root / CAVE).read_bytes(), first)
        self.level("rename", level=1, name="Harbor")
        added = self.level("add", name="Crystal cave", to=1)  # The same name gets another file.
        self.assertEqual(added["level"], 1)
        self.assertIn("project_patch level=1", added["next"])
        self.assertEqual(self.names(), [("Crystal cave", "levels/crystal-cave-2.pxs"), ("Harbor", "scene.pxs"), ("Crystal cave", CAVE)])
        doc = json.loads(self.meta.read_bytes())
        self.assertEqual(doc["scene"], "levels/crystal-cave-2.pxs")  # Always that of level 1
        new = self.now(level=1)
        self.assertEqual([row["id"] for row in new["instances"]], [HERO])
        self.assertEqual((new["game"]["rules"], new["game"]["texts"]), ([], []))
        self.assertEqual(new["game"]["settings"], self.now(level=2)["game"]["settings"])
        self.level("move", level=3, to=2)
        self.assertEqual([name for name, _ in self.names()], ["Crystal cave", "Crystal cave", "Harbor"])
        gone = self.level("remove", level=1)["removed"]
        self.assertEqual(gone["scene"], "levels/crystal-cave-2.pxs")
        self.assertTrue((self.root / gone["scene"]).is_file())
        # Its name is free again, but its file is not.
        kept = (self.root / gone["scene"]).read_bytes()
        again = self.level("copy", level=2, name="Crystal cave")["levels"][-1]["scene"]
        self.assertEqual(((self.root / again).read_bytes(), (self.root / gone["scene"]).read_bytes()), (first, kept))
        self.level("remove", level=3)
        self.level("add", name="Back again", scene=gone["scene"])
        self.assertEqual(self.names()[-1], ("Back again", gone["scene"]))
        self.level("remove", level=3)
        self.level("remove", level=1)
        doc = json.loads(self.meta.read_bytes())  # One scene has no list.
        self.assertEqual((doc["scene"], "levels" in doc), ("scene.pxs", False))
        self.assertEqual(self.scene.read_bytes(), first)
        self.assertNotIn("levels", self.now())

    def test_a_level_is_opened_by_its_number_and_never_by_accident(self):
        self.three()
        first = self.scene.read_bytes()
        done = self.edit(2, {"op": "edit", "id": GEM, "x": 7})
        self.assertEqual((done["level"], list(done["changes"])), (2, ["edited"]))
        self.assertEqual(self.scene.read_bytes(), first)
        at = {n: next(r["x"] for r in self.now(level=n)["instances"] if r["id"] == GEM) for n in (1, 2)}
        self.assertEqual(at[2], 7)
        self.assertNotEqual(at[1], 7)
        shown = self.now()
        self.assertEqual((shown["level"], [row["placements"] for row in shown["levels"]][2]), (1, 1))
        self.assertEqual(self.answer("query", role="pickup", level=3)["count"], 0)
        revision = shown["revision"]
        text = self.refuse("patch", revision=revision, operations=[{"op": "light", "sun": 3}])
        self.assertIn("Say with level which one you mean: 1 Level 1, 2 Crystal cave, 3 The tower.", text)
        for name, args in (("check", {"operations": [{"op": "light", "sun": 3}]}),
                           ("baseline", {"revision": revision}), ("profile", {"revision": revision})):
            self.assertIn("Say with level", self.refuse(name, **args), name)
        self.assertIn("This game has 3 levels", self.refuse("patch", revision=revision, level=4, operations=[{"op": "light", "sun": 3}]))

    def test_a_change_in_any_level_makes_the_revision_old(self):
        self.three()
        before = self.now()["revision"]
        self.assertEqual(before, self.now(level=3)["revision"])
        self.edit(3, {"op": "light", "sun": 3})
        self.assertIn("Stale revision", self.refuse("patch", revision=before, level=1, operations=[{"op": "light", "sun": 4}]))
        self.assertIn("Stale revision", self.refuse("level", revision=before, action="remove", level=2))

    def test_wrong_calls_change_nothing_and_say_what_is_missing(self):
        revision = self.now()["revision"]

        def no(text, **args):
            self.assertIn(text, self.refuse("level", revision=revision, **args))
        no("add needs name", action="add")
        no("rename needs level and name.", action="rename", level=1)
        no("remove needs level.", action="remove", level=1, name="No")
        no("This game has one level", action="copy", level=2, name="No")
        no("at least one level", action="remove", level=1)
        no("There is no scene levels/none.pxs", action="add", name="No", scene="levels/none.pxs")
        no("scene.pxs is a level already", action="add", name="No", scene="scene.pxs")
        no("place 1 to 2", action="add", name="No", to=5)
        self.refuse("level", revision=revision, action="add", name="No", scene="levels/../../other.pxs")
        self.answer("level", revision=revision, action="add", name="Only a try", dry_run=True)
        self.assertEqual((self.now()["revision"], (self.root / "levels").exists()), (revision, False))
        for n in range(2, 13):
            revision = self.level("add", name=f"Level {n}")["revision"]
        no("at most 12 levels", action="add", name="Level 13")

    def test_history_uses_the_scene_across_moves_and_refuses_stale_or_ambiguous_comparisons(self):
        early = self.edit(1, {"op": "edit", "id": GEM, "x": 5})["snapshot"]
        self.three()
        older = self.edit(2, {"op": "edit", "id": GEM, "x": 7})
        self.level("move", level=2, to=1)
        token = older["snapshot"]
        revision = self.now()["revision"]
        args = dict(revision=revision, snapshot=token, id=GEM)
        diff = self.answer("history", **args)
        self.assertEqual((diff["level"], diff["scene"], diff["total"]), (1, CAVE, 1))
        self.assertIn("Position", diff["rows"][0]["detail"])
        self.assertIn("belongs to level 1", self.refuse("history", **args, level=2))
        self.assertIn("older than", self.refuse("history", revision=revision, snapshot=early))
        self.assertEqual(self.answer("history", revision=revision, snapshot=early, level=2)["level"], 2)
        self.edit(3, {"op": "light", "sun": 3})
        self.assertIn("Stale revision", self.refuse("history", **args))
        self.level("remove", level=1)
        self.assertIn("not in the list", self.refuse("history", revision=self.now()["revision"], snapshot=token))

    def test_a_snapshot_finds_its_scene_after_levels_changed_places(self):
        early = self.edit(1, {"op": "edit", "id": GEM, "x": 5})["snapshot"]
        self.three()
        was = (self.root / CAVE).read_bytes()
        token = self.edit(2, {"op": "edit", "id": GEM, "x": 7})["snapshot"]
        self.level("move", level=2, to=1)
        others = self.scene.read_bytes()
        revision = self.now()["revision"]
        self.assertIn("belongs to level 1", self.refuse("revert", revision=revision, snapshot=token, level=2))
        self.assertEqual(self.answer("revert", revision=revision, snapshot=token)["level"], 1)
        self.assertEqual(((self.root / CAVE).read_bytes(), self.scene.read_bytes()), (was, others))
        third = self.edit(3, {"op": "light", "sun": 3})["snapshot"]
        self.assertEqual(self.answer("revert", revision=self.now()["revision"], snapshot=third)["level"], 3)
        # One from the time of a single scene does not say which.
        revision = self.now()["revision"]
        self.assertIn("older than the list of levels", self.refuse("revert", revision=revision, snapshot=early))
        self.answer("revert", revision=revision, snapshot=early, level=2)
        self.assertNotEqual(self.scene.read_bytes(), others)
        self.assertIn("level 1, Crystal cave", self.answer("history")["scenes"].values())
        removed = self.level("remove", level=1)["snapshot"]
        revision = self.now()["revision"]
        self.assertIn("not in the list of levels now", self.refuse("revert", revision=revision, snapshot=token))
        self.answer("revert", revision=revision, snapshot=removed)
        self.assertEqual([name for name, _ in self.names()], ["Crystal cave", "Level 1", "The tower"])

    def test_filtered_history_never_guesses_an_unmarked_scene(self):
        early = self.edit(1, {"op": "edit", "id": GEM, "x": 5})["snapshot"]
        self.level("copy", level=1, name="Crystal cave")
        cave = self.edit(2, {"op": "edit", "id": GEM, "x": 7})["snapshot"]
        self.level("remove", level=1)
        self.assertEqual(self.answer("history", level=1)["snapshots"], [cave])
        self.assertIn(early, self.answer("history")["snapshots"])

    def test_undo_of_the_first_new_level_gives_the_old_project_back(self):
        before = self.meta.read_bytes()
        token = self.level("copy", level=1, name="Crystal cave")["snapshot"]
        self.answer("revert", revision=self.now()["revision"], snapshot=token)
        self.assertEqual(self.meta.read_bytes(), before)

    def test_list_restore_preserves_a_peers_sound_and_a_newer_scene_edit_after_restart(self):
        added = self.level("copy", level=1, name="Crystal cave")
        self.edit(2, {"op": "edit", "id": HERO, "name": "Ada"})
        changed = self.answer("sound", revision=self.now()["revision"], action="make",
                              sounds=[dict(id=5, name="Bell", preset="coin")])
        def restart():
            self.server = test_game_mcp.bridge.Server()
            self.server.handle(test_game_mcp.request("initialize"))
        restart()
        saved = self.meta.read_bytes()
        sounds = json.loads(saved)["sounds"]
        args = dict(revision=changed["revision"], snapshot=added["snapshot"])
        plan = self.answer("revert", **args, dry_run=True)
        self.assertEqual(self.meta.read_bytes(), saved)
        undo = self.answer("revert", **args)
        self.assertEqual(json.loads(self.meta.read_bytes()).get("sounds"), sounds)
        self.assertFalse(self.names())
        self.assertEqual(undo["levels"], plan["levels"])
        self.assertEqual(len(undo["levels"]), 1)
        restart()
        self.answer("revert", revision=self.now()["revision"], snapshot=undo["snapshot"])
        self.assertEqual(self.meta.read_bytes(), saved)
        self.assertEqual(self.now(level=2)["instances"][0]["name"], "Ada")

    def test_list_restore_refuses_an_overlapping_rename_or_a_missing_receipt(self):
        added = self.level("copy", level=1, name="Crystal cave")
        changed = self.level("rename", level=2, name="Another author")
        self.assertIn("level list", self.refuse("revert", revision=changed["revision"], snapshot=added["snapshot"]))
        path = self.root / ".mcp-history" / (changed["snapshot"] + ".refs")
        proof = path.read_bytes()
        path.unlink()
        for kind in ("missing", "damaged", "link"):
            if kind == "damaged":
                path.write_bytes(proof[:-1])
            if kind == "link":
                path.unlink()
                path.symlink_to(self.meta)
            self.assertIn("receipt", self.refuse("revert", revision=changed["revision"], snapshot=changed["snapshot"]))
        path.unlink()
        path.write_bytes(proof)
        self.answer("revert", revision=changed["revision"], snapshot=changed["snapshot"])
        self.assertEqual(self.names()[1], ("Crystal cave", CAVE))

    def test_legacy_level_snapshot_does_not_drop_others_and_remains_usable(self):
        # Beta 1 stored the entire prior manifest with no proof of what came after.
        before = self.meta.read_bytes()
        old = "1790000000000000000-a1a2a3a4a5a6.json"
        self.level("copy", level=1, name="Crystal cave")
        (self.root / ".mcp-history" / old).write_bytes(before)
        after = self.answer("sound", revision=self.now()["revision"], action="make", sounds=[dict(preset="wood")])
        self.assertIn("other settings", self.refuse("revert", revision=after["revision"], snapshot=old))
        self.answer("revert", revision=after["revision"], snapshot=after["snapshot"])
        self.answer("revert", revision=self.now()["revision"], snapshot=old)
        self.assertEqual(self.meta.read_bytes(), before)

    def test_level_history_needs_two_places_and_survives_an_interrupted_rename(self):
        self.level("copy", level=1, name="Crystal cave")
        before = self.now()["revision"]
        args = dict(revision=before, action="rename", level=2, name="Upper cave")
        with patch.dict(project.STORAGE_LIMITS, {".mcp-history": 3}):
            for action in ("rename", "remove"):
                attempt = dict(args, action=action)
                if action == "remove":
                    del attempt["name"]
                for dry in (True, False):
                    self.assertIn("receipt", self.refuse("level", **attempt, dry_run=dry))
        original = os.replace
        def fail(path, target):
            if Path(target) == self.meta:
                raise OSError("simulated no space during publish")
            return original(path, target)
        with patch.object(os, "replace", fail):
            self.refuse("level", **args)
            self.refuse("level", revision=before, action="remove", level=1)
        self.assertEqual(self.now()["revision"], before)
        saved = self.answer("level", **args)
        self.assertEqual(saved["levels"][1]["name"], "Upper cave")

    def test_level_undo_rechecks_the_receipt_and_a_concurrent_peer_after_render(self):
        done = self.level("copy", level=1, name="Crystal cave")
        path = self.root / ".mcp-history" / (done["snapshot"] + ".refs")
        proof = path.read_bytes()
        args = dict(revision=done["revision"], snapshot=done["snapshot"])
        self.render.side_effect = lambda *a, **kw: (path.write_bytes(proof[:-1]), b"x")[1]
        self.assertIn("receipt changed", self.call("revert", **args, error=True)["content"][0]["text"])
        path.write_bytes(proof)
        peer = self.scene.read_bytes().replace(b"Hero", b"Ada")
        if peer == self.scene.read_bytes():
            peer += b"\n"
        self.render.side_effect = lambda *a, **kw: (self.scene.write_bytes(peer), b"x")[1]
        self.assertIn("Stale revision", self.call("revert", **args, error=True)["content"][0]["text"])
        self.render.side_effect = None
        self.assertEqual(self.names()[1], ("Crystal cave", CAVE))
        self.assertEqual(self.scene.read_bytes(), peer)

    def test_check_covers_all_levels_or_one(self):
        self.three()
        whole = self.answer("check")
        self.assertFalse(whole["ok"])
        self.assertEqual({i["level"] for i in whole["issues"]}, {3})  # It has nothing to win with yet.
        self.assertEqual([(c["level"], c["placements"]) for c in whole["counts"]][2], (3, 1))
        self.assertTrue(self.answer("check", level=2)["ok"])
        one = self.answer("check", level=3)
        self.assertEqual((one["level"], one["ok"], one["counts"]["placements"]), (3, False, 1))
        # An ability that an earlier level gives is no fault of the later one.
        self.level("remove", level=3)
        self.edit(2, {"op": "component", "id": DRONE, "role": "enemy"}, {"op": "game", "win": ["defeat"], "attack": "none"})
        codes = [i["code"] for i in self.answer("check", level=2)["issues"]]
        self.assertIn("no_attack", codes)
        self.edit(1, {"op": "rule", "index": 0, "event": "start", "action": "set_attack", "value": 1})
        after = self.answer("check", level=2)
        self.assertNotIn("no_attack", [i["code"] for i in after["issues"]])
        tried = self.answer("check", level=2, operations=[{"op": "light", "sun": 3}])
        self.assertEqual((tried["level"], tried["proposed"]), (2, True))

    def test_goods_from_an_earlier_level_count_and_those_from_a_later_one_do_not(self):
        self.level("copy", name="Harbor", level=1)
        n = len(self.now()["game"]["rules"])
        ticket = [{"op": "game", "win": []}, {"op": "rule", "index": n, "event": "has_a", "count": 5, "action": "win"}]
        self.edit(2, *ticket)
        alone = self.answer("check")
        self.assertEqual([(i["level"], i["code"]) for i in alone["issues"]], [(2, "unwinnable")])
        self.assertIn("no rule adds any", alone["issues"][0]["message"])
        self.edit(1, {"op": "rule", "index": n, "event": "start", "action": "add_a", "value": 4})
        self.assertIn("no more than 4 can ever be had", self.answer("check")["issues"][0]["message"])
        self.edit(1, {"op": "rule", "index": n, "value": 5})
        self.assertEqual(self.answer("check")["issues"], [])
        self.level("move", level=2, to=1)
        self.assertEqual([(i["level"], i["code"]) for i in self.answer("check")["issues"]], [(1, "unwinnable")])

    def test_goods_add_up_over_the_levels_before_and_a_new_order_is_counted_again(self):
        for name in ("Harbor", "Island"):
            self.level("copy", name=name, level=1)
        n = len(self.now()["game"]["rules"])
        for level, coins in ((1, 2), (2, 2)):
            self.edit(level, {"op": "rule", "index": n, "event": "start", "action": "add_a", "value": coins})
        self.edit(3, {"op": "game", "win": []}, {"op": "rule", "index": n, "event": "has_a", "count": 4, "action": "win"})
        self.assertEqual(self.answer("check")["issues"], [])
        self.level("move", level=3, to=2)
        early = self.answer("check")
        self.assertEqual([(i["level"], i["code"]) for i in early["issues"]], [(2, "unwinnable")])
        self.assertIn("it needs 4 of A, and no more than 2 can ever be had", early["issues"][0]["message"])
        self.level("move", level=2, to=3)
        self.assertEqual(self.answer("check")["issues"], [])

    def test_playtest_plays_the_whole_game_or_one_level(self):
        self.level("copy", level=1, name="Crystal cave")
        for n in (1, 2):
            self.edit(n, NEAR, {"op": "game", "win": ["goal"]})
        whole = self.answer("playtest", styles=["expert", "idle"], seeds=1)
        self.assertTrue(whole["winnable"], whole)
        self.assertEqual([(r["level"], r["name"], r["reached"], r["won"]) for r in whole["levels"]],
                         [(1, "Level 1", 2, 1), (2, "Crystal cave", 1, 1)])
        self.assertEqual((whole["styles"]["expert"]["farthest_level"], whole["styles"]["idle"]["farthest_level"]), (2, 1))
        self.assertEqual(self.now()["playtest"]["wins"], {"expert": 100, "idle": 0})
        one = self.answer("playtest", level=2, styles=["expert"], seeds=1)
        self.assertEqual((one["level"], one["winnable"]), (2, True))
        self.assertIn("by itself", one["alone"])
        self.assertEqual(self.now()["playtest"]["wins"], {"expert": 100, "idle": 0})  # That was the whole game.
        # Nobody leaves level 1, so nobody saw level 2.
        self.edit(1, {"op": "component", "id": GOAL, "role": "scenery"}, {"op": "game", "win": ["score"], "target_score": 9999})
        stuck = self.answer("playtest", styles=["expert"], seeds=1, seconds=20)
        self.assertFalse(stuck["winnable"])
        self.assertIn("ended in level 1 of 2", stuck["advice"][0])
        self.assertIn("level=2", stuck["levels"][1]["advice"][-1])

    def test_a_replay_shows_one_level_by_itself(self):
        self.level("copy", level=1, name="Crystal cave")
        self.edit(1, {"op": "game", "win": ["score"], "target_score": 9999})  # Only level 2 can be won.
        self.edit(2, NEAR, {"op": "game", "win": ["goal"]})
        seen = self.answer("replay", level=2, pilot="expert", include_image=False)
        self.assertEqual((seen["level"], seen["status"]), (2, "won"))

    def test_supplies_cross_a_card_then_compete_in_order_on_an_authored_export(self):
        self.level("copy", level=1, name="Crossing")
        common = [NEAR, dict(op="game", win=["goal"]), dict(op="rules_clear"), dict(op="text", index=37, value="Nails")]
        self.edit(1, *common, dict(op="rule", index=0, event="start", action="add_a", value=3),
                  dict(op="rule", index=1, event="start", action="score", value=17))
        saved = self.edit(2, *common, dict(op="rule", index=0, event="spend_a", count=2, action="add_d"),
                          dict(op="rule", index=1, event="spend_a", count=2, action="lose"),
                          dict(op="rule", index=2, event="has_d", action="score", value=5))
        plan = {"levels": [{"steps": [{"ticks": 300, "z": -100}]}]*2}
        run = self.answer("replay", seed=1, plan=plan, inspect={"card_after": 1}, include_image=False)
        self.assertEqual(run["status"], "won")
        self.assertEqual(run["level"], 2)
        self.assertEqual(run["inspect"]["checkpoint"]["entry"]["inventory"], [3, 0, 0, 0])
        self.assertTrue(run["inspect"]["comparison"]["same_state"])
        self.assertEqual(run["score"], 22)
        gate = dict(plan, status="won", min_score=run["score"])
        rev = saved["revision"]
        before = self.now()["revision"]
        self.assertIn("score=22", self.refuse("export", revision=rev, replay=dict(gate, min_score=23)))
        self.assertEqual(before, self.now()["revision"])
        if os.getenv("PARALLAX_MCP_GL_TEST") == "1":
            replay = self.answer("replay", seed=1, plan=plan, host="both", inspect={"card_after": 1})
            self.assertTrue(replay["digests_match"])
            for key in ("same_bytes", "same_state", "same_restart"):
                self.assertTrue(replay["inspect"]["checkpoint"]["browser"][key])
            for target in (dict(target="browser", format="html"), dict(target="native"), dict(host="blood")):
                with self.subTest(**target):
                    checked = self.answer("export", revision=rev, replay=gate, **target)["checked"]
                    self.assertEqual(checked["levels"], 2)
                    for key in ("score", "status", "ticks", "digest", "health"):
                        self.assertEqual(checked[key], run[key])

    def test_card_reports_which_abilities_survive_a_change_in_defaults(self):
        self.level("copy", level=1, name="Crossing")
        self.edit(1, NEAR, {"op": "game", "win": ["goal"], "health": 5, "lives": 3},
                  {"op": "rules_clear"}, {"op": "rule", "index": 0, "event": "start",
                                          "action": "set_speed", "value": 92})
        self.edit(2, NEAR, {"op": "game", "win": ["goal"], "speed": 52, "health": 2, "lives": 1})
        result = self.answer("replay", pilot="expert", seed=5, inspect={"card_after": 1}, include_image=False)
        self.assertEqual(result["inspect"]["checkpoint"]["entry"],
                         {"health": 2, "lives": 3, "settings": {"speed": 92}})
        self.assertTrue(result["inspect"]["comparison"]["same_state"])

    def test_history_replays_the_rules_that_cross_a_card_and_checks_both_generations(self):
        self.level("copy", level=1, name="Crossing")
        self.edit(1, NEAR, {"op": "game", "win": ["goal"], "health": 5, "lives": 3},
                  {"op": "rules_clear"}, {"op": "rule", "index": 0, "event": "start",
                                          "action": "set_speed", "value": 92})
        self.edit(2, NEAR, {"op": "game", "win": ["goal"], "speed": 52, "health": 2, "lives": 1})
        route = {"levels": [{"steps": [{"ticks": 300, "z": -100}]}] * 2}
        before = self.answer("replay", plan=route, seed=27, include_image=False)
        self.assertEqual(before["status"], "won")
        edit = self.edit(1, {"op": "rule", "index": 0, "value": 52})
        after = self.answer("replay", plan=route, seed=27, include_image=False)
        args = dict(revision=edit["revision"], snapshot=edit["snapshot"], seed=27)
        diff = self.answer("history", **args, plan=route)["replay"]
        self.assertTrue(diff["reached"])
        self.assertFalse(diff["split"])
        first, second = diff["levels"]
        self.assertEqual(first["first_action"]["tick"], 1)
        self.assertEqual(first["first_action"]["before"]["value"], 92)
        self.assertEqual(first["first_action"]["after"]["value"], 52)
        for side, speed, run in (("before", 92, before), ("after", 52, after)):
            self.assertEqual(second["entry"][side], {"health": 2, "lives": 3, "settings": {"speed": speed}})
            self.assertEqual(second[side]["digest"], run["digest"])
            self.assertEqual(second["total_score"][side], run["score"])
        self.assertNotIn("first_action", second)
        self.assertEqual(second["first_outcome"]["field"], "status")
        for bad in ({"steps": [{"ticks": 1}]}, {**route, "steps": [{"ticks": 1}]},
                    {"levels": [{"steps": [{"ticks": 36001}]}]*2}, {"levels": route["levels"]*2}, {}):
            self.refuse("history", **args, plan=bad)
        invite = dict(revision=edit["revision"], seed=27, plan=route, digest=after["digest"])
        receipt = self.answer("show", **invite)
        self.assertEqual((receipt["kind"], receipt["level"]), ("history", 2))
        self.assertTrue(self.answer("show", **invite)["repeated"])
        self.refuse("show", **invite, tick=1)
        self.refuse("show", **dict(invite, seed=28, digest="0"*16))
        later = self.edit(2, {"op": "light", "sun": 1})
        self.refuse("history", **args, plan=route)
        self.refuse("show", **invite)
        changed = dict(revision=later["revision"], snapshot=later["snapshot"])
        unseen = self.answer("history", **changed, plan={"levels": [{"steps": []}]})["replay"]
        self.assertFalse(unseen["reached"])
        self.assertEqual(unseen["levels"][0]["through"], 0)
        reached = self.answer("history", **changed, plan=route)["replay"]
        self.assertTrue(reached["reached"])
        self.assertEqual(reached["levels"][1]["entry"]["after"]["settings"], {"speed": 52})
        blocked = self.edit(1, {"op": "game", "win": ["score"], "target_score": 9999})
        split = self.answer("history", revision=blocked["revision"], snapshot=blocked["snapshot"], plan=route)["replay"]
        self.assertTrue(split["split"])
        self.assertEqual(len(split["levels"]), 1)

    def test_a_checkpoint_can_keep_a_streamed_world_on_the_way_to_a_grid(self):
        self.level("copy", level=1, name="Return")
        for n in (1, 2):
            self.edit(n, NEAR, {"op": "game", "win": ["goal"]})
        plan = self.answer("replay", pilot="expert", seed=1, include_plan=True, include_image=False)["plan"]
        self.answer("patch", revision=self.now()["revision"], level=1, large_world=True, include_image=False,
                    operations=[dict(op="add", slot=0, x=92.5, z=127.3, yaw=0, height=2),
                                dict(op="streaming", wake=24, keep=True)])
        revision = self.now()["revision"]
        web = os.getenv("PARALLAX_MCP_GL_TEST") == "1"
        run = self.answer("replay", plan=plan, seed=1, revision=revision, include_image=False,
                          host="both" if web else "native", inspect={"card_after": 1})
        self.assertEqual((run["status"], run["level"]), ("won", 2))
        proof = run["inspect"]
        self.assertTrue(proof["comparison"]["same_state"])
        self.assertEqual(proof["checkpoint"]["format"], "PXSAVE04")
        if web:
            self.assertTrue(all(proof["checkpoint"]["browser"][k] for k in ("same_bytes", "same_state", "same_restart")))
        self.assertEqual(self.now()["revision"], revision)

    def test_replay_the_returned_plan_and_continue_from_each_card(self):
        self.level("copy", level=1, name="Green hill")
        self.level("copy", level=2, name="Snow")
        for n in (1, 2, 3):
            self.edit(n, NEAR, {"op": "game", "win": ["goal"]})
        start = self.now()["revision"]
        first = self.answer("replay", pilot="expert", seed=27, include_image=False, include_plan=True)
        self.assertEqual(first["status"], "won")
        args = dict(plan=first["plan"], seed=27, include_image=False)
        for n in (1, 2):
            run = self.answer("replay", **args, inspect={"card_after": n})
            self.assertEqual(first["digest"], run["digest"])
            proof = run["inspect"]
            self.assertTrue(proof["comparison"]["same_state"], proof)
            self.assertEqual(proof["checkpoint"]["level"], n + 1)
            self.assertEqual(proof["checkpoint"]["format"], "PXSAVE03")
            self.assertEqual(proof["checkpoint"]["prior_ticks"], sum(r["ticks"] for r in first["levels"][:n]))
        for option in ({"card_after": 3}, {"card_after": 1, "from": 5}, {"card_after": 1, "resume_at": 1}):
            self.refuse("replay", **args, inspect=option)
        self.refuse("replay", plan={"levels": [{"steps": []}]}, inspect={"card_after": 1})
        self.refuse("replay", plan={**first["plan"], "steps": [{"ticks": 1}]})
        self.refuse("replay", plan={"levels": [{"steps": [{"ticks": 72000}, {"ticks": 1}]}]})
        self.assertEqual(self.now()["revision"], start)

    @unittest.skipUnless(os.getenv("PARALLAX_MCP_GL_TEST") == "1", "needs desktop and Chrome")
    def test_card_restores_in_browser_and_matches_native_save(self):
        self.level("copy", level=1, name="Green hill")
        for n in (1, 2):
            self.edit(n, NEAR, {"op": "game", "win": ["goal"]})
        report = self.answer("replay", pilot="expert", host="both", seed=19, inspect={"card_after": 1})
        self.assertEqual(len(report["frames"]), 6)
        self.assertTrue(report["digests_match"], report)
        browser = report["inspect"]["checkpoint"]["browser"]
        for field in ("same_state", "same_restart", "same_bytes"):
            self.assertTrue(browser[field], report)

    def test_the_whole_game_is_replayed_with_the_card_between_its_levels(self):
        self.level("copy", level=1, name="Crystal cave")
        for n in (1, 2):
            self.edit(n, NEAR, {"op": "game", "win": ["goal"]}, {"op": "edit", "id": GEM, "x": 7 + n})
        shown = []

        def frames(sdk, project_, payload, plan, seed, moments, size, folder, *, player):
            self.assertIn(player, ("blood", "c"))
            """As the player answers. bin/play knows the true states."""
            truth = game_tools.play(sdk, "replay", payload, plan, "--seed", seed)["levels"]
            shown.append((payload.read_bytes()[:4], moments))
            rows = []
            for m in moments:
                n = 1 if m == "title" else len(truth) if m == "end" else int(m.split("-")[0])
                row = truth[n - 1]
                tick = 0 if m == "title" else row["ticks"] if m == "end" or m.endswith("card") else int(m.split("-")[-1])
                run = game_tools.play(sdk, "replay", payload, plan, "--seed", seed, "--trace", max(1, tick))["levels"][n - 1]
                digest = next((at["digest"] for at in run["trace"] if at["tick"] == tick), run["digest"])
                rows.append(({"at": m, "level": n, "tick": tick, "status": "won", "score": 0, "digest": digest},
                             project.review.pack(*size, bytes(size[0] * size[1] * 3))))
            return rows
        with patch.object(game_tools, "native_frames", frames):
            seen = self.answer("replay", pilot="expert")
            self.assertEqual((seen["status"], [r["name"] for r in seen["levels"]]), ("won", ["Level 1", "Crystal cave"]))
            self.assertTrue(seen["digests_match"], seen)
            first, second = (r["ticks"] // 2 for r in seen["levels"])
            self.assertEqual(shown[0], (b"PXL1", ["title", f"1-{first}", "1-card", f"2-{second}", "end"]))
            self.assertEqual([f["level"] for f in seen["frames"]], [1, 1, 1, 2, 2])
            self.answer("replay", pilot="expert", moments=["2-060", "2-60"])
            self.assertEqual(shown[1][1], ["2-60"])
            self.assertIn("such as 2-600", self.refuse("replay", pilot="expert", moments=["600"]))
            self.assertIn("plain ticks", self.refuse("replay", pilot="expert", level=2, moments=["2-600"]))
        self.assertIn("A plan is for one level", self.refuse("replay", plan={"steps": [{"ticks": 9}]}))

    def test_a_model_leaves_the_project_in_every_level(self):
        box = [{"name": "Box", "parts": [{"shape": "box", "size": [1, 1, 1]}]}]
        last = self.answer("model", revision=self.now()["revision"], models=box)["models"][0]["slot"]
        self.level("copy", level=1, name="Crystal cave")
        gems = {n: [r["id"] for r in self.now(level=n)["instances"] if r["slot"] == 1] for n in (1, 2)}
        self.assertTrue(gems[2])
        self.edit(1, *({"op": "edit", "id": i, "slot": 0} for i in gems[1]))
        text = self.refuse("model_remove", revision=self.now()["revision"], slot=1)
        self.assertIn(f"Gem 1 ({GEM}) in level 2", text)
        self.edit(2, *({"op": "edit", "id": i, "slot": last} for i in gems[2]))  # Only level 2 uses the last model.

        def models():
            slots = [a["model"] for a in self.now()["assets"]]
            return [{r["id"]: slots[r["slot"]] for r in self.now(level=n)["instances"]} for n in (1, 2)]
        before = models()
        done = self.answer("model_remove", revision=self.now()["revision"], slot=1)
        self.assertEqual((len(self.now()["assets"]), models()), (last, before))
        for token in done["undo"]:
            self.answer("revert", revision=self.now()["revision"], snapshot=token)
        self.assertEqual((len(self.now()["assets"]), models()), (last + 1, before))

    def test_a_proposal_stays_with_its_scene(self):
        self.level("copy", level=1, name="Crystal cave")
        said = {"author": "Reef", "task": "Move the gem", "operations": [{"op": "edit", "id": GEM, "x": 7}]}
        self.assertIn("Say with level", self.refuse("propose", revision=self.now()["revision"], **said))
        token = self.answer("propose", revision=self.now()["revision"], level=2, **said)
        self.assertEqual((token["level"], token["scene"]), (2, CAVE))
        self.level("rename", level=1, name="Harbor")
        first = self.scene.read_bytes()
        import team
        with self.assertRaises(project.Conflict):  # The project file changed, as with a new model.
            team.decide(test_game_mcp.SDK, self.root, token["token"], self.now()["revision"], True)
        token = self.answer("propose", revision=self.now()["revision"], level=2, **said)
        team.decide(test_game_mcp.SDK, self.root, token["token"], self.now()["revision"], True)
        self.assertEqual(self.scene.read_bytes(), first)
        self.assertEqual(next(r["x"] for r in self.now(level=2)["instances"] if r["id"] == GEM), 7)

    def test_a_baseline_belongs_to_one_level(self):
        self.level("copy", level=1, name="Crystal cave")
        token = self.answer("baseline", revision=self.now()["revision"], level=2, include_image=False)["baseline"]
        self.edit(2, {"op": "edit", "id": GEM, "x": 7})
        self.assertIn("shows another level", self.refuse("compare", baseline=token, level=1))
        found = self.answer("compare", baseline=token, level=2, include_image=False)
        self.assertEqual([r["id"] for r in found["changes"]["edited"]], [GEM])


if __name__ == "__main__":
    unittest.main()
