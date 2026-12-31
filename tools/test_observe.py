"""Headless inspection against the real packer, game and pinned payload."""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import observe
import project_mcp as pm
from test_game_mcp import SDK, GameCase


class ObserveTests(GameCase):
    def stage(self, steps, *operations, seed=1):
        # The caller already staged the level, possibly with dry-run edits.
        project = pm.Project(self.root)
        if operations:
            project.scene.apply(operations, len(project.slots))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        payload, _ = game_tools.pack(SDK, project, folder)
        path = folder / "inputs.json"
        path.write_text(json.dumps({"steps": steps}))
        truth = game_tools.act(SDK, project, "replay", payload, path, "--seed", seed)
        self.game, self.payload, self.path, self.seed, self.truth = project, payload, path, seed, truth

    def page(self, start=0, count=1, **more):
        return observe.inspect_replay(SDK, self.game, {"from": start, "count": count, **more},
                                      self.payload, self.path, self.seed, self.truth)

    def test_predict_light_on_a_later_page_without_editing_or_showing_a_window(self):
        before = self.call("inspect")
        changes = [dict(op="rules_clear"),
                   dict(op="rule", index=0, event="start", action="light_night", value=5),
                   dict(op="rule", index=1, event="start", action="flash"),
                   dict(op="rule", index=2, event="time", count=3, action="flash")]
        args = dict(plan={"steps": [{"ticks": 72}]}, include_image=False, inspect={"from": 24, "count": 8})
        result = self.call("replay", revision=before["revision"], operations=changes, **args)
        rows = result["inspect"]["rows"]
        self.assertEqual([row["tick"] for row in rows if row["story_light"]["thunder"]], [25])
        self.assertEqual(rows[-1]["story_light"], {"from": 0, "to": 4, "previous": "start", "target": "night",
                         "share": 500, "flash": 0, "calm_flash": 180, "thunder": False})
        self.assertEqual(self.call("inspect")["revision"], before["revision"])
        self.patch(*changes)
        game = self.call("inspect")
        again = self.call("replay", revision=game["revision"], **args)
        self.assertEqual(result["digest"], again["digest"])
        self.assertEqual(rows, again["inspect"]["rows"])
        for fields in (dict(value=-1), dict(action="flash", value=1), dict(object=1)):
            self.refuse("patch", revision=game["revision"], operations=[dict(op="rule", index=0, **fields)])
        rule = game["game"]["rules"][0]
        self.patch(dict(op="rule", index=0, rule_id=rule["rule_id"], action="flash"))
        changed = self.call("inspect")["game"]["rules"][0]
        self.assertEqual((changed["rule_id"], changed["action"], changed.get("value", 0)), (rule["rule_id"], "flash", 0))

    def test_burst_identity_follows_reorder_preview_commit_and_removal(self):
        self.patch(dict(op="rules_clear"),
                   dict(op="rule", index=0, event="start", action="particle_burst", value="dust"),
                   dict(op="rule", index=1, event="start", action="particle_burst", value="sparks_small"))
        before = self.call("inspect")
        first, second = [rule["rule_id"] for rule in before["game"]["rules"]]
        move = dict(op="rule", index=1, rule_id=second, to=0)

        def layers(*ops, start=1):
            args = {"operations": list(ops)} if ops else {}
            report = self.call("replay", revision=self.call("inspect")["revision"], include_image=False,
                               plan={"steps": [{"ticks": 100}]}, inspect={"from": start, "count": 2}, **args)
            rows = report["inspect"]["rows"]
            active = [row.get("particle_bursts", {}).get("active", []) for row in rows]
            self.assertEqual(active[0], active[1])
            return [(p["rule"], p["rule_id"], p["preset"]) for p in active[0]]

        self.assertEqual(layers(), [(0, first, "dust"), (1, second, "sparks_small")])
        reordered = [(0, second, "sparks_small"), (1, first, "dust")]
        self.assertEqual(layers(move), reordered)
        self.assertEqual(self.call("inspect")["revision"], before["revision"])
        self.patch(move)
        self.assertEqual(layers(start=8), reordered)
        self.assertEqual(layers(start=89), [])
        self.patch(dict(op="rule_remove", index=0, rule_id=second))
        self.assertEqual(layers(), [(0, first, "dust")])
        self.patch(dict(op="rules_clear"))
        self.assertEqual(layers(), [])

    def test_unknown_or_stale_particle_layers_do_not_claim_a_rule_identity(self):
        self.stage([dict(ticks=5)], dict(op="rule", index=0, event="start", action="particle_burst", value="dust"))
        page = self.page(1)
        layer, = page["rows"][0]["particle_bursts"]["active"]
        for active in ([layer] * 4, [None], [dict(layer, rule=True)], [dict(layer, rule=77)],
                       [dict(layer, preset="sparks")], [dict(layer, tick=2)]):
            row = {**page["rows"][0], "particle_bursts": {"active": active}}
            with patch.object(game_tools, "play", return_value={**page, "rows": [row]}), self.assertRaises(ValueError):
                self.page(1)

    def test_switch_opens_a_door_and_phase_rule_closes_it(self):
        saved = self.scene.read_bytes()
        self.stage([dict(ticks=8)],
                   dict(op="edit", id=2, x=0, z=8, name="Plate"),
                   dict(op="component", id=2, role="switch", motion="still", link=3, lift=0),
                   dict(op="edit", id=3, x=0, z=1, name="Sluice"),
                   dict(op="component", id=3, role="door", motion="still", lift=0),
                   dict(op="rule", index=0, event="pressed", subject=2, action="score", value=7),
                   dict(op="rule", index=1, event="opened", subject=3, action="phase", value=2),
                   dict(op="rule", index=2, event="phase", subject=2, action="close", object=3))
        report = self.page(0, 3)
        zero, press, shut = report["rows"]
        self.assertIsNone(zero["input"])
        self.assertEqual(zero["events"], [])
        self.assertEqual(zero["contacts"], [])
        self.assertEqual(report["next_tick"], 3)
        self.assertEqual([t["id"] for t in report["targets"]], sorted(press["objective"]["left"]))
        self.assertTrue(any(t.get("role") == "goal" for t in report["targets"]))
        self.assertEqual(press["contacts"][0]["name"], "Plate")
        self.assertEqual(press["contacts"][0]["link_name"], "Sluice")
        self.assertEqual([(a["rule"], a["subject_name"]) for a in press["actions"]], [(0,"Plate"), (1,"Sluice")])
        self.assertEqual([(e["event"], e["id"], e["cue"]) for e in press["events"]], [("press",2,"press"), ("open",3,"open")])
        self.assertEqual(press["changes"]["score"], {"before": 0, "after": 7})
        self.assertEqual(shut["actions"][0]["phase"], 2)
        self.assertNotIn("subject_name", shut["actions"][0])
        self.assertEqual(shut["actions"][0]["object_name"], "Sluice")
        self.assertFalse(shut["gate_changes"][0]["open"])
        self.assertEqual(shut["events"], [])
        self.assertEqual(self.scene.read_bytes(), saved)

    def test_door_contact_locates_the_actual_first_tick_and_names_the_link_and_rule(self):
        plan = [dict(ticks=110, z=-100)]
        ops = (dict(op="edit", id=3, x=0, z=4, height=3, name="Sluice", slot=4),
               dict(op="component", id=3, role="door", motion="still", lift=0),
               dict(op="edit", id=2, x=-4, z=6, name="Brass key"),
               dict(op="component", id=2, role="key", motion="still", lift=0, link=3),
               dict(op="rule", index=0, event="time", count=8, action="open", object=3))
        self.stage(plan, *ops)
        first = self.page()["first_gate"]
        self.assertEqual((first["id"], first["name"], first["role"]), (3, "Sluice", "door"))
        self.assertTrue(1 < first["tick"] < 95)
        prior, blocked = self.page(first["tick"] - 1, 2)["rows"]
        self.assertNotIn("collisions", prior)
        self.assertNotIn("trail", prior)
        trail = blocked["trail"]
        self.assertEqual((trail["kind"], trail["ready"], trail["linked"], trail["cue_events"]), ("door", 0, 1, []))
        self.assertEqual((trail["links"][0]["name"], trail["links"][0]["ready"]), ("Brass key", False))
        self.assertEqual(trail["rules"][0]["times"], 0)
        hit = blocked["collisions"][trail["collision"]]
        self.assertEqual((hit["name"], hit["role"], hit["id"]), ("Sluice", "door", 3))
        self.assertGreater(hit["push_z"], 0)
        self.assertLess(blocked["input"]["z"], 0)
        opened, moving = self.page(96, 2)["rows"]
        gate = opened["trail"]
        self.assertTrue(gate["open_after"] and gate["solid_after"])
        self.assertFalse(gate["open_at_contact"])
        self.assertEqual((gate["rules"][0]["times"], gate["rules"][0]["rule_id"]), (1, opened["actions"][0]["rule_id"]))
        self.assertEqual([opened["events"][i]["cue"] for i in gate["cue_events"]], ["open"])
        self.assertTrue(moving["trail"]["open_at_contact"])
        self.assertIn("moving", moving["trail"]["hint"])
        # Prove the labels survive a save and the invitation refers to this door.
        rev = self.patch(*ops)["revision"]
        offered = self.call("show", revision=rev, plan={"steps": plan}, tick=first["tick"])
        self.assertEqual((offered["kind"], offered["subject"], offered["before"], offered["after"]), ("door", 3, 0, 1))
        self.stage(plan, dict(op="edit", id=2, x=0, z=8))
        self.assertNotIn("first_gate", self.page())
        self.assertNotIn("trail", self.page(96)["rows"][0])

    def test_goal_contact_and_wall_have_distinct_evidence_and_bad_door_labels_are_refused(self):
        self.stage([dict(ticks=10)], dict(op="edit", id=6, x=0, z=8, name="Beacon"))
        page = self.page(1)
        row = page["rows"][0]
        self.assertEqual((page["first_gate"]["tick"], row["trail"]["kind"], row["trail"]["name"]), (1, "goal", "Beacon"))
        self.assertNotIn("collisions", row)
        self.assertFalse(row["trail"]["open_after"])
        # Damage a fresh raw reply. A labelled public page already includes
        # project names and cannot stand in for the output of bin/play.
        original = game_tools.play

        def wrong_gate(*args):
            raw = original(*args)
            raw["rows"][0]["trail"]["id"] = 5
            return raw

        def wrong_guide(*args):
            raw = original(*args)
            raw["rows"][0]["objective"]["guide"]["name"] = "Not from the scene"
            return raw

        with patch.object(game_tools, "play", wrong_gate), self.assertRaisesRegex(ValueError, "gate evidence"):
            self.page(1)
        with patch.object(game_tools, "play", wrong_guide), self.assertRaisesRegex(ValueError, "objective guide"):
            self.page(1)
        self.stage([dict(ticks=95, z=-100)], dict(op="edit", id=3, x=0, z=4, slot=4, height=3),
                   dict(op="component", id=3, role="wall", motion="still", lift=0))
        page = self.page(95)
        self.assertNotIn("first_gate", page)
        self.assertEqual(page["rows"][0]["trail"]["kind"], "solid")

    def test_contact_at_spawn_and_safe_overlap_have_different_evidence(self):
        self.stage([dict(ticks=4)],
                   dict(op="edit", id=5, x=0, z=8, name="Hedge"),
                   dict(op="component", id=5, role="hazard", motion="still", lift=0, value=1))
        self.game.cues["hit"] = 0  # An intentional silence in the candidate.
        report = self.page(1, 8)
        self.assertEqual(report["count"], 4)
        self.assertNotIn("next_tick", report)
        hit, safe = report["rows"][:2]
        self.assertEqual(hit["contacts"][0]["damage"], 1)
        self.assertTrue(hit["contacts"][0]["active"])
        self.assertEqual(hit["events"][0]["name"], "Hedge")
        self.assertEqual(hit["events"][0]["sound"], 0)
        self.assertEqual(hit["changes"]["health"], {"before": 3, "after": 2})
        self.assertEqual(safe["contacts"][0]["damage"], 0)
        self.assertTrue(safe["contacts"][0]["invulnerable"])
        self.assertEqual(safe["events"], [])
        self.assertEqual(report["rows"][-1]["digest"], self.truth["digest"])

    def test_find_first_different_input_and_state_even_if_scores_match(self):
        self.stage([dict(ticks=25)], dict(op="game", control="slide"))
        baseline = {"steps": [dict(ticks=10), dict(ticks=15)]}
        equal = self.page(10, compare=baseline)["comparison"]
        self.assertTrue(equal["same_state"])
        self.assertNotIn("first_input", equal)
        changed = {"steps": [dict(ticks=3), dict(ticks=7,z=50), dict(ticks=15,x=50)]}
        comp = self.page(20, compare=changed)["comparison"]
        self.assertFalse(comp["same_state"])
        self.assertEqual(comp["first_input"]["tick"], 4)
        diff = comp["first_state"]
        self.assertEqual((diff["tick"], diff["field"], diff["id"], diff["name"]), (11, "objects[0].x", 1, "Hero"))
        self.assertEqual(diff["left_score"], diff["right_score"])
        self.assertNotEqual(diff["left_digest"], diff["right_digest"])
        with patch.object(game_tools, "play", return_value={**self.page(), "comparison":{"mode":"plan"}}), self.assertRaises(ValueError):
            self.page(compare=changed)
        for ticks, side in ((12,"right"), (26,"left")):
            comp = self.page(1, compare={"steps": [dict(ticks=ticks)]})["comparison"]
            self.assertEqual(comp["plan_end"], {"tick": min(25,ticks)+1, "shorter": side})
            self.assertNotIn("first_state", comp)
            self.assertFalse(comp["same_state"])

    def test_browser_report_must_match_the_verified_prefix_and_a_real_save(self):
        self.stage([dict(ticks=12)], seed=21)
        options = {"compare": {"steps": [dict(ticks=12)]}}
        pair = {}
        report = observe.inspect_replay(SDK, self.game, options, self.payload, self.path,
                                        self.seed, self.truth, pair=pair)
        native = report["comparison"]
        value = self.truth["digest"]
        self.assertNotIn("marks", native)
        self.assertEqual(len(pair["marks"]["right"]), 13 * 16)
        last = dict(through=12, first_input_tick=None, left_digest=value, right_digest=value)
        def check(reply):
            result = dict(native)
            rows = observe.browser_pair(SDK, self.game, self.payload, self.path, self.seed,
                                        result, pair, reply)
            self.assertEqual(rows, [])
            return result["browser"]
        self.assertTrue(check(dict(pair=last, rows=[]))["matches_native"])
        controls = check(dict(pair=dict(last, first_input_tick=2), rows=[]))
        self.assertFalse(controls["matches_native"])
        self.assertIn("warning", controls)
        wrong = dict(last, right_digest="0" * 16, host_mismatch="right")
        for reply in (None, {}, dict(pair=last), dict(pair=None, rows=[]),
                      dict(pair=last, rows=[], snapshot=b""), dict(pair=wrong, rows=[]),
                      *(dict(pair=dict(last, **more), rows=[]) for more in (
                          dict(through=False), dict(through=13), dict(first_input_tick=0),
                          dict(through=0, left_digest=pair["marks"]["left"][:16],
                               right_digest=pair["marks"]["right"][:16]),
                          dict(left_digest="!" * 16), dict(host_mismatch="right"))),
                      *(dict(pair=wrong, rows=[], snapshot=data) for data in (
                          b"", b"PXSAVE02", b"PXSAVE03" + bytes(90),
                          b"PXSAVE02" + bytes(90), b"PXSAVE02" + bytes(1 << 20)))):
            with self.assertRaises(ValueError):
                check(reply)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir() if p.is_dir()), [])
        for marks in ({}, None, {"left": False}, dict(pair["marks"], right="ab"),
                      dict(pair["marks"], left="/" * 13 * 16)):
            bad = dict(report, comparison=dict(native, marks=marks))
            with patch.object(game_tools, "play", return_value=bad), self.assertRaises(ValueError):
                observe.inspect_replay(SDK, self.game, options, self.payload, self.path,
                                       self.seed, self.truth, pair={})

    def test_turn_then_tilt_can_change_without_changing_a_fixed_camera_game(self):
        self.stage([dict(ticks=4, turn=128)])
        for other, field in ((dict(turn=140), "turn"), (dict(turn=128, tilt=-1), "tilt")):
            comp = self.page(compare={"steps": [dict(ticks=4, **other)]})["comparison"]
            self.assertTrue(comp["same_state"])
            self.assertEqual(comp["first_input"]["field"], field)
            self.assertEqual(comp["first_input"]["tick"], 1)

    def test_resume_compares_the_loaded_tick_and_the_entire_continuation(self):
        self.stage([dict(ticks=120, z=-82)], seed=15)
        path = self.path.parent
        for changed in (False, True):
            source = self.path
            if changed:
                source = path / "detour.json"
                source.write_text(json.dumps({"steps":[dict(ticks=120,x=80)]}))
            checkpoint = path / ("changed.bin" if changed else "good.bin")
            game_tools.play(SDK, "replay", self.payload, source, "--seed", self.seed, "--save-at", 67, "--state", checkpoint)
            report = game_tools.play(SDK, "inspect", self.payload, self.path, "--from", 66, "--count", 4, "--resume", checkpoint)
            self.assertEqual(report["digest"], self.truth["digest"])
            self.assertEqual(report["rows"], game_tools.play(SDK, "inspect", self.payload, self.path,
                             "--from", 66, "--count", 4, "--seed", self.seed)["rows"])
            comp = report["comparison"]
            self.assertEqual(comp["from"], 67)
            self.assertEqual(comp["same_state"], not changed)
            if changed:
                self.assertEqual(comp["first_state"]["tick"], 67)
            else:
                self.assertEqual(comp["through"], 120)
        checkpoint.write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            game_tools.play(SDK, "inspect", self.payload, self.path, "--resume", checkpoint)

    def test_checkpoint_can_be_before_or_after_the_inspection_page(self):
        self.stage([dict(ticks=41, x=87), dict(ticks=20, z=-56)], seed=12)
        files = set(self.path.parent.iterdir())
        for at in (1, 41, 60):
            with self.subTest(at=at):
                report = self.page(15, resume_at=at)
                self.assertEqual(report["rows"], self.page(15)["rows"])
                self.assertEqual(report["comparison"], dict(mode="resume", same_state=True, **{"from": at}, through=61))
                self.assertEqual(report["checkpoint"]["tick"], at)
                self.assertRegex(report["checkpoint"]["sha256"], "^[0-9a-f]{64}$")
                self.assertEqual(files, set(self.path.parent.iterdir()))
        for bad in ({"resume_at": True}, {"resume_at": 0}, {"resume_at": 61}, {"resume_at": "file"},
                    {"resume_at": 30, "compare": {"steps": [{"ticks": 61}]}}):
            with self.subTest(options=bad), self.assertRaises(ValueError):
                self.page(**bad)

    def test_browser_report_rejects_invalid_data_and_preserves_disagreements(self):
        checkpoint = dict(tick=3, bytes=41552, sha256="1"*64)
        truth = dict(digest="0"*16, ticks=12)
        row = dict(**checkpoint, ticks=12, through=12, initial="1"*16, restart="2"*16, before="3"*16,
                   restored="4"*16, end=truth["digest"], after="5"*16)
        row.update(sha256="2"*64, unknown="not returned")
        game_tools.browser_checkpoint(checkpoint, truth, {"resume": row})
        result = checkpoint["browser"]
        for key in ("same_bytes", "same_state", "same_restart"):
            self.assertFalse(result[key])
        self.assertNotIn("unknown", result)
        for change in ({"bytes": True}, {"sha256": "wrong"}, {"tick": 1}, {"after": []}, {"through": 72001}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                game_tools.browser_checkpoint(checkpoint, truth, {"resume": {**row, **change}})

    def test_inputs_and_stale_or_incomplete_pages_are_refused(self):
        self.stage([dict(ticks=2)])
        for options in ({"start": -1}, {"start": 1 << 60}, {"count": 0}, {"count": True}, {"count": 9}, {"start": 3},
                        {"compare":{"steps":[]}}, {"resume":"outside.pxb"}, {"compare":{"steps":[dict(ticks=1)],"path":"other"}},
                        {"compare":{"steps":[dict(ticks=72000),dict(ticks=1)]}}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.page(**options)
        for args in (("--from",3), ("--count",0), ("--count",1 << 50), ("--seed",1 << 64), ("--seed",-1), ("--seed",4294967296),
                     ("--from",0,"--from",1), ("--count",9), ("--compare",self.path,"--resume",self.path),
                     ("--marks",1), ("--compare",self.path,"--marks",0), ("--compare",self.path,"--marks",4097)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                game_tools.play(SDK, "inspect", self.payload, self.path, *args)
        complete = self.page()
        for bad in ({"rows":[]}, {"seed":2}, {"count":3}, {"digest":"1234567890abcdef"},
                    {"rows":[{**complete["rows"][0], "events": [{}]*33}]}):
            with patch.object(game_tools, "play", return_value={**complete, **bad}), self.assertRaises(ValueError):
                self.page()


class StateNames(unittest.TestCase):
    def test_field_groups_follow_the_canonical_save_order(self):
        """When a save field moves, the exact-difference decoder moves with it."""
        save = (SDK / "play/save.blood").read_text().split("priv fn visit(",1)[1].split("\n}",1)[0]
        names = re.findall(r"t\.\w+\(mut s\.(\w+)", save)
        order = list(dict.fromkeys(names))
        walk = (SDK / "play/observation_diff.blood").read_text().split("priv fn state_field(",1)[1].split("\n}",1)[0]
        found = []
        for group, table in re.findall(r'm\.group\(\[([^]]+)\]|m\.rows\("(\w+)"', walk):
            found.extend([table] if table else re.findall(r'"(\w+)"', group))
        self.assertEqual(found, order)


if __name__ == "__main__":
    unittest.main()
