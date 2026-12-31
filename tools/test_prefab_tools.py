"""Shared groups over the public transport, with the real Blood editor and packer."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prefab_tools
import project_mcp as pm
import studio_world
from test_game_mcp import GameCase, bridge, request, tool


class Linked(GameCase):
    def live(self):
        return pm.Project(self.root)

    def saved(self):
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def prepare(self, levels=3):
        self.edit(1, dict(op="game", bound_x=620))
        for number in range(2, levels + 1):
            self.call("level", revision=self.live().revision, action="copy", name=f"River {number}", level=1)
        self.call("sound", revision=self.live().revision, action="make",
                  sounds=[dict(id=5, name="Bell", preset="coin")])
        start = self.patch(
            dict(op="edit", id=3, x=0, z=4, height=3, slot=4, name="Sluice", group="Lock"),
            dict(op="component", id=3, role="door", motion="still", lift=0),
            dict(op="lamp", id=3, strength=145, colour="#32aaba"),
            dict(op="edit", id=2, x=0, z=6, name="Pad", group="Lock/Trigger"),
            dict(op="component", id=2, role="switch", motion="still", lift=0, link=3),
            dict(op="rule", index=0, event="pressed", subject=2, action="play", object=3, value=5),
            level=1)
        self.args = dict(name="Sluice", action="create", revision=start["revision"], level=1,
                         ids=[3, 2], rules=[1], request_id="install-doors",
                         copies=[dict(level=k, x=8 + n * 5, z=4) for k in range(1, levels + 1) for n in range(10)])
        return self.args

    def link(self, action, **kwargs):
        return self.call("prefab", name="Sluice", action=action, revision=self.live().revision, **kwargs)

    def edit(self, level, *ops):
        return self.call("patch", revision=self.live().revision, level=level, operations=list(ops))

    def revert(self, saved):
        return self.call("revert", revision=self.live().revision, snapshot=saved["snapshot"])

    def restart(self):
        self.server = bridge.Server()
        self.server.handle(request("initialize"))

    def test_thirty_places_light_sound_rule_and_exception_across_three_levels(self):
        args = self.prepare()
        original = self.saved()
        dry = self.call("prefab", **args, dry_run=True)
        self.assertEqual(self.saved(), original)
        made = self.call("prefab", **args)
        self.assertEqual(made["copies"], dry["copies"])
        self.assertEqual(made["levels_changed"], [1, 2, 3])
        self.assertEqual(made["remaining"], 30)
        self.assertEqual([item["slot"] for item in made["dependencies"]["models"]], [1, 4])
        self.assertEqual([item["id"] for item in made["dependencies"]["sounds"]], [5])
        self.assertGreater(made["dependencies"]["sounds"][0]["bytes"], 40)
        self.restart()
        durable = self.saved()
        retried = self.call("prefab", **args)
        self.assertEqual(retried["snapshot"], made["snapshot"])
        self.assertTrue(retried["repeated"])
        self.assertEqual(self.saved(), durable)
        game = self.live()
        self.assertTrue((found := self.call("check"))["ok"], found.get("issues", [])[:4])
        for row in made["copies"]:
            d = game.at(row["level"]).scene
            door, pad = row["ids"]
            rule = d.game.rules[d.game.rule_ids.index(row["rules"][0])]
            self.assertEqual((rule["action"], rule["object"], rule["value"], rule["subject"]), ("play", door, 5, pad))
            self.assertEqual(d.game.components[pad]["link"], door)
            self.assertEqual(d.game.lamps[door]["strength"], 145)
            self.assertEqual(next(p["group"] for p in d.instances if p["id"] == pad), f"Link{row['key']}/Lock/Trigger")
        special = made["copies"][16]
        self.assertEqual((special["key"], special["level"]), (17, 2))
        door, pad = special["ids"]
        self.edit(2, dict(op="edit", id=door, name="Reserve", height=6),
                  dict(op="component", id=pad, role="key"), dict(op="lamp", id=door, strength=175),
                  dict(op="rule", index=6, rule_id=special["rules"][0], event="collected"))
        before = self.live()
        update = dict(action="update", name="Sluice", revision=before.revision, request_id="all-taller",
                      operations=[dict(op="edit", id=3, height=4), dict(op="lamp", id=3, strength=190),
                                  dict(op="component", id=2, tint="#7cccee")])
        check = self.call("prefab", **update, dry_run=True)
        self.assertEqual(self.live().revision, before.revision)
        self.assertEqual(len(check["copies"]), 30)
        special_row, = [r for r in check["copies"] if r["overrides"]]
        self.assertEqual(special_row["key"], 17)
        self.assertEqual(set(special_row["overrides"]), {f"#{door}.name", f"#{door}.height",
                                                        f"#{pad}.component.role", f"#{door}.lamp.strength",
                                                        f"rule#{special['rules'][0]}.event"})
        updated = self.call("prefab", **update)
        self.assertEqual(updated["copies"], check["copies"])
        current = self.live()
        self.assertTrue((found := self.call("check"))["ok"], found.get("issues", [])[:4])
        for row in updated["copies"]:
            scene = current.at(row["level"]).scene
            a, b = row["ids"]
            placement = next(p for p in scene.instances if p["id"] == a)
            actual = placement["height"], scene.game.lamps[a]["strength"], scene.game.components[b]["role"]
            self.assertEqual(actual, (6, 175, "key") if row["key"] == 17 else (4, 190, "switch"))
            self.assertEqual(scene.game.components[b]["tint"], scene.game.components[2]["tint"] if row["level"] == 1
                             else current.at(1).scene.game.components[2]["tint"])
        self.restart()
        report = self.call("inspect", level=2)["prefabs"][0]
        self.assertEqual(report["count"], 30)
        self.assertEqual(next(m["overrides"] for m in report["here"] if m["key"] == 17), 5)
        undone = self.revert(updated)
        self.assertEqual((self.live().meta, self.live().raws), (before.meta, before.raws))
        self.restart()
        self.revert(undone)
        self.assertEqual((self.live().meta, self.live().raws), (current.meta, current.raws))
        reset = self.link("reset", key=17)
        self.assertEqual(reset["copies"][0]["overrides"], [])
        self.assertEqual(self.live().at(2).scene.game.components[pad]["role"], "switch")
        self.revert(reset)
        self.assertEqual(self.live().at(2).scene.game.components[pad]["role"], "key")


    def test_bad_pivots_missing_targets_and_overlapping_links_leave_all_scenes_unchanged(self):
        args = self.prepare()
        def refused(changes, part):
            for dry in (True, False):
                message = self.refuse("prefab", **{**args, **changes}, dry_run=dry)
                self.assertIn(part, message)
        refused(dict(copies=[dict(level=1, x=5, z=-4), dict(level=3, x=140, z=6)]), "Level 3 #")
        refused(dict(ids=[2]), "#2.component.link")
        refused(dict(ids=[3]), "Rule #1.subject")
        refused(dict(ids=[1]), "player")
        refused(dict(copies=[dict(level=1, x=1, z=1850)]), "outside")
        refused(dict(rules=[21]), "rule #21")
        refused(dict(copies=[dict(level=1, x=1, z=0)] * 62), "128")
        made = self.call("prefab", **args)
        refused(dict(name="Second", revision=made["revision"], request_id="duplicate-source"), "two linked groups")
        refused(dict(revision=made["revision"], request_id="new-copy-1"), "name is in use")
        self.assertIn("different arguments", self.refuse("prefab", **{**args, "copies": args["copies"][:1]}))
        self.assertIn("source IDs", self.refuse("prefab", name="Sluice", action="update", revision=made["revision"],
                                               operations=[dict(op="edit", id=6, height=20)]))
        self.assertIn("missing sound", self.refuse("prefab", name="Sluice", action="update", revision=made["revision"],
                                                   operations=[dict(op="rule", index=0, rule_id=1, value=41)]))

    def test_an_interruption_and_a_race_before_the_manifest_switch(self):
        args = self.prepare(2)
        old = self.saved()
        replace = os.replace
        def fail(src, dst):
            if Path(dst) == self.meta:
                self.assertEqual(self.live().revision, args["revision"])
                raise OSError("full")
            return replace(src, dst)
        with patch.object(os, "replace", fail), contextlib.redirect_stderr(io.StringIO()):
            self.call("prefab", error=True, **args)
        self.assertEqual({p: v for p, v in self.saved().items() if p.parent.name != ".mcp-requests"}, old)
        self.assertIn("Incomplete", self.refuse("prefab", **args))
        old_plan = prefab_tools.plan
        def race(*pos):
            answer = old_plan(*pos)
            self.edit(1, dict(op="edit", id=1, name="New name"))
            return answer
        args["request_id"] = "place-again"
        with patch.object(prefab_tools, "plan", race):
            response = self.call_raw("prefab", **args)
            self.assertTrue(response["isError"])
            self.assertEqual(response["structuredContent"]["error"], "stale_revision")
        self.assertEqual(self.live().scene.instances[0]["name"], "New name")
        self.assertEqual(json.loads(self.meta.read_bytes()), json.loads(old[self.meta]))
        self.assertNotIn("prefabs", self.call("inspect"))

    def test_undo_keeps_an_unrelated_scene_and_sound_but_refuses_changed_links(self):
        args = self.prepare()
        args["copies"] = [dict(level=2, x=8, z=4)]
        made = self.call("prefab", **args)
        self.edit(3, dict(op="edit", id=1, name="Scout"))
        self.call("sound", revision=self.live().revision, action="make", sounds=[dict(id=9, name="Metal", preset="coin")])
        self.restart()
        undo = self.revert(made)
        self.assertNotIn("prefabs", self.call("inspect"))
        self.assertEqual(self.live().at(3).scene.instances[0]["name"], "Scout")
        self.assertEqual([s["id"] for s in self.live().sounds], [5, 9])
        again = self.revert(undo)
        self.assertEqual(self.call("inspect")["prefabs"][0]["count"], 1)
        self.edit(2, dict(op="edit", id=1, name="Kept"))
        message = self.refuse("revert", snapshot=again["snapshot"], revision=self.live().revision)
        self.assertIn("linked scene", message)
        self.assertEqual(self.live().at(2).scene.instances[0]["name"], "Kept")

    def test_manual_source_edit_followed_by_update_move_release_and_reset(self):
        args = self.prepare(2)
        args["copies"] = [dict(level=2, x=8, z=4)]
        made = self.call("prefab", **args)
        self.call("level", action="move", revision=made["revision"], level=1, to=2)
        self.assertEqual(self.call("inspect")["prefabs"][0]["level"], 2)
        self.edit(2, dict(op="edit", id=3, height=6))
        self.assertIn("Preview update", self.refuse("prefab", name="Sluice", action="place", revision=self.live().revision,
                                                   copies=[dict(level=1, x=-8, z=4)]))
        first = self.link("update")
        self.assertEqual(first["levels_changed"], [1])
        self.assertEqual(first["copies"][0]["fields"], ["#7.height"])
        added = self.link("place", copies=[dict(level=1, x=-8, z=4)])
        self.assertEqual(added["copies"][0]["key"], 2)
        self.assertTrue(self.link("update")["unchanged"])
        released = self.link("release", key=1)
        self.assertEqual(released["levels_changed"], [])
        newer = self.link("update", operations=[dict(op="edit", id=3, height=4)])
        self.assertEqual(len(newer["copies"]), 1)
        heights = {p["id"]: p["height"] for p in self.live().scene.instances}
        self.assertEqual((heights[7], heights[9]), (6, 4))
        released = self.link("release")
        self.assertNotIn("prefabs", self.call("inspect"))
        self.revert(released)
        self.assertEqual(self.call("inspect")["prefabs"][0]["count"], 1)

    def test_nested_group_changes_once_and_respects_both_sets_of_local_edits(self):
        args = self.prepare()
        # Leave one of the three group path components for the outer group.
        change = self.edit(1, dict(op="edit", id=2, group="Pad"))
        args.update(copies=[dict(level=2, x=8, z=4)], revision=change["revision"])
        child = self.call("prefab", **args)["copies"][0]
        door, pad = child["ids"]
        edit = self.edit(2, dict(op="add", height=2, x=12, z=4, yaw=90, slot=4, name="Pillar"))
        pillar = edit["added_ids"][0]
        parent = dict(name="Booth", level=2, ids=[door, pad, pillar], action="create",
                      revision=self.live().revision, copies=[dict(level=3, x=14, z=2)])
        self.assertIn("Include rule", self.refuse("prefab", **parent))
        parent["rules"] = child["rules"]
        booth = self.call("prefab", **parent)["copies"][0]
        a, b, c = booth["ids"]
        self.edit(3, dict(op="edit", id=a, name="Copper"))
        base = self.live()
        operations = [dict(op="edit", id=3, name="Iron", height=5), dict(op="lamp", id=3, strength=200)]
        preview = self.link("update", operations=operations, dry_run=True)
        self.assertEqual(preview["levels_changed"], [1, 2, 3])
        self.assertEqual(self.live().meta, base.meta)
        new = self.link("update", operations=operations)
        self.assertEqual(new["nested"], preview["nested"])
        outer, = new["nested"]
        self.assertEqual((outer["name"], outer["copies"][0]["overrides"]), ("Booth", [f"#{a}.name"]))
        third = self.live().at(3).scene
        gate = next(p for p in third.instances if p["id"] == a)
        self.assertEqual((gate["name"], gate["height"], gate["group"]), ("Copper", 5, "Link2/Link1/Lock"))
        self.assertEqual(third.game.lamps[a]["strength"], 200)
        self.assertEqual(third.game.components[b]["link"], a)
        self.assertEqual(third.game.rules[0]["object"], a)
        self.revert(new)
        self.assertEqual((self.live().meta, self.live().raws), (base.meta, base.raws))
        self.edit(2, dict(op="edit", id=pillar, name="Stone"))
        problem = self.refuse("prefab", action="update", name="Sluice", revision=self.live().revision, operations=operations)
        self.assertIn("Booth", problem)
        self.assertIn("unpublished", problem)
        self.call("prefab", action="update", name="Booth", revision=self.live().revision)
        self.link("update", operations=operations)
        self.assertEqual(next(p["name"] for p in self.live().at(3).scene.instances if p["id"] == c), "Stone")

    def test_deleting_a_linked_rule_requires_release_and_undo_cannot_leave_it_missing(self):
        args = self.prepare(2)
        args["copies"] = [dict(level=2, x=8, z=4)]
        made = self.call("prefab", **args)
        remove = dict(op="rule_remove", index=0, rule_id=1)
        for level, where in [(1, "Sluice source"), (2, "Sluice copy 1")]:
            for dry in (True, False):
                reason = self.refuse("patch", revision=made["revision"], level=level,
                                     operations=[remove], dry_run=dry)
                self.assertIn(where, reason)
                self.assertIn("rule #1", reason)
        freed = self.link("release", key=1)
        deleted = self.edit(2, remove)
        self.assertIn("Sluice copy 1", self.refuse("revert", revision=deleted["revision"],
                                                   snapshot=freed["snapshot"]))
        self.revert(deleted)
        self.revert(freed)
        self.assertEqual(self.call("inspect")["prefabs"][0]["count"], 1)

    def test_restore_does_not_reattach_a_door_using_a_removed_sound(self):
        args = self.prepare(2)
        args["copies"] = [dict(level=2, x=8, z=4)]
        self.call("prefab", **args)
        self.call("sound", revision=self.live().revision, action="make",
                  sounds=[dict(id=6, name="Click", preset="coin")])
        changed = self.link("update", operations=[dict(op="rule", index=0, rule_id=1, value=6)])
        removed = self.call("sound", action="remove", revision=changed["revision"], sounds=[dict(id=5)])
        for dry in (True, False):
            reason = self.refuse("revert", revision=removed["revision"], snapshot=changed["snapshot"], dry_run=dry)
            self.assertIn("needs sound #5", reason)
        self.revert(removed)
        self.revert(changed)
        self.assertEqual(self.live().at(2).scene.game.rules[0]["value"], 5)

    def test_worker_can_inspect_but_cannot_publish_or_release(self):
        self.call("prefab", **self.prepare(1))
        with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1"):
            self.restart()
            names = {s["name"] for s in self.server.handle(request("tools/list"))["result"]["tools"]}
            self.assertNotIn("project_prefab", names)
            self.assertEqual(self.call("inspect")["prefabs"][0]["count"], 10)
            response = self.server.handle(tool("prefab", project="test", revision=self.live().revision,
                                               action="release", name="Sluice"))
            self.assertTrue("error" in response or response["result"].get("isError"))
            self.assertEqual(self.call("inspect")["prefabs"][0]["count"], 10)

    def test_studio_never_applies_a_stale_preview_or_arbitrary_operations(self):
        self.call("prefab", **self.prepare(2))
        self.edit(1, dict(op="edit", id=3, height=4))
        state = self.live()
        def send(wish):
            return studio_world.linked(self.root, state.files()[0], wish)
        args = dict(prefab="Sluice", manifest=hashlib.sha256(state.meta).hexdigest(),
                    scenes=[hashlib.sha256(b).hexdigest() for b in state.raws], revision="")
        before = self.saved()
        first = send(args)
        self.assertEqual(first["revision"], state.revision)
        self.assertIn("20 of 20", first["message"])
        with self.assertRaises(ValueError):
            send(dict(args, operations=[dict(op="remove", id=1)]))
        with self.assertRaises(ValueError):
            send(dict(args, revision="1" * 64))
        self.assertEqual(self.saved(), before)
        self.edit(2, dict(op="edit", id=1, name="Scout"))
        current = self.saved()
        with self.assertRaisesRegex(ValueError, "scene changed"):
            send(dict(args, revision=first["revision"]))
        self.assertEqual(self.saved(), current)
        self.assertEqual(self.live().at(2).scene.instances[0]["name"], "Scout")


if __name__ == "__main__":
    unittest.main()
