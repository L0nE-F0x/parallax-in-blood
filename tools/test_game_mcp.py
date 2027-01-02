"""Game projects over MCP: scenes, merging, models, play and export. Needs bin/play."""
import base64
from concurrent.futures import ProcessPoolExecutor
import contextlib
import hashlib
import io
import json
import math
import os
import re
from pathlib import Path
import shutil
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
import zipfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_scene
import game_tools
import model_kit
import pack
import parallax_mcp as bridge
import project_mcp as project
from test_project_mcp import request, sample_png, tool, whole

try:
    import resource
    # A fault in a size check must end one test, never the machine. Programs started from here keep the limit too.
    resource.setrlimit(resource.RLIMIT_DATA, (2 << 30, resource.getrlimit(resource.RLIMIT_DATA)[1]))
except (ImportError, ValueError, OSError):
    pass  # Not every system has it.

SDK = bridge.ROOT
PLAY = SDK / "bin" / ("play" + project.EXT)
SAMPLES = SDK / "play/samples"
HERO, GEM, DRONE, GOAL = 1, 2, 5, 6


scaffold, MADE, REAL_RENDER = project.scaffold, {}, project.render


def scaffold_once(sdk, stage, args):
    """The starter's hero takes a second to make and is always the same. Build each project once, then copy it."""
    key = json.dumps(args, sort_keys=True)
    if key not in MADE:
        scaffold(sdk, stage, args)
        MADE[key] = tempfile.TemporaryDirectory()
        shutil.copytree(stage, MADE[key].name, dirs_exist_ok=True)
    else:
        shutil.copytree(MADE[key].name, stage)


def brightness(image, columns, rows, width=400, height=225, gap=6):
    """The mean of every picture on a contact sheet of a replay, one list for each column."""
    full = columns * (width + gap) - gap
    pixels = project.review.rgb(image, full, rows * (height + gap) - gap)
    return [[sum(sum(pixels[(y * full + column * (width + gap)) * 3:(y * full + column * (width + gap) + width) * 3])
                 for y in range(row * (height + gap), row * (height + gap) + height)) / (width * height * 3)
             for row in range(rows)] for column in range(columns)]


@unittest.skipUnless(PLAY.is_file() and os.name == "posix", "Build bin/play on a POSIX host")
class GameCase(unittest.TestCase):
    """A real starter game in a temporary library. Only the native renderer is replaced."""

    def setUp(self):
        self.library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "projects"
        self.library.mkdir()
        self.enterContext(patch.dict(os.environ, PARALLAX_PROJECTS=str(self.library)))
        self.enterContext(patch.object(project, "scaffold", scaffold_once))
        self.render = self.enterContext(patch.object(project, "render", return_value=sample_png()))
        self.drawn, invoke = [], project.invoke

        def draw(sdk, command, message, timeout=60):
            """Stands in for the native player, so that this suite needs no graphics."""
            if "--capture" not in command:
                return invoke(sdk, command, message, timeout)
            size = [int(n) for n in command[command.index("--size") + 1].split("x")]
            self.drawn.append((Path(command[command.index("--play-project") + 1]) / "scene.pxs").read_text().splitlines()[2:])
            shade = bytes([40 * len(self.drawn) % 256])
            Path(command[command.index("--capture") + 1]).write_bytes(project.review.pack(*size, shade * (size[0] * size[1] * 3)))
        self.enterContext(patch.object(project, "invoke", draw))
        self.server = bridge.Server()
        self.server.handle(request("initialize"))
        self.base = self.call("create", template="game")
        self.root = self.library / "test"
        self.scene, self.meta = self.root / "scene.pxs", self.root / "parallax.json"

    def call(self, name, /, *, error=False, **args):
        result = self.call_raw(name, **args)
        self.assertEqual(result.get("isError", False), error, result["content"][0])
        return result if error else whole(self.server, result["structuredContent"], args.get("project", "test"))

    def call_raw(self, name, /, **args):
        return self.server.handle(tool(name, **{"project": "test", **args} if name != "list" else args))["result"]

    def refuse(self, name, /, **args):
        """The call must fail and leave every file of the project alone. Returns its message."""
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        text = self.call(name, error=True, **args)["content"][0]["text"]
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        return text

    def patch(self, *operations, **args):
        return self.call("patch", revision=self.call("inspect")["revision"], operations=list(operations), **args)

    def part(self, ident, data=None):
        rows = (data or self.call("inspect"))["game"]["components"]
        return next((row for row in rows if row["id"] == ident), None)


class SceneTests(GameCase):
    def test_runtime_samples_round_trip_byte_for_byte(self):
        index = json.loads((SAMPLES / "index.json").read_text())["scenes"]
        self.assertGreater(len(index), 30)
        for name, report in index.items():
            raw = (SAMPLES / name).read_bytes()
            with self.subTest(name):
                if [i["code"] for i in report["issues"]] == ["format"]:
                    with self.assertRaises(ValueError):
                        project.Scene.parse(raw, 4)
                else:
                    self.assertEqual(project.Scene.parse(raw, 4).encode(), raw)

    def test_languages_preview_apply_reopen_retry_and_revert(self):
        before = self.call("inspect")
        original = self.scene.read_bytes()
        ops = [dict(op="text", index=49, value="English"),
               dict(op="text", index=49, alternate=True, value="Indonesia"),
               dict(op="text", index=41, value="At the river"),
               dict(op="text", index=41, alternate=True, value="Di sungai"),
               dict(op="text", index=47, alternate=True, value="Kurang # lagi"),
               dict(op="text", index=6, alternate=True, value="Naik perahu: Seberangi teluk")]
        inputs = dict(revision=before["revision"], operations=ops)
        self.call("patch", **inputs, dry_run=True)
        self.assertEqual(self.scene.read_bytes(), original)
        for index, value in [(50, "again"), (37, "m" * 11), (49, "m" * 17), (5, "a~b")]:
            self.refuse("patch", revision=before["revision"], operations=ops + [
                dict(op="text", index=index, alternate=True, value=value)])
        inputs["request_id"] = "river_menu_01"
        changed = self.call("patch", **inputs)
        self.assertTrue(self.call("patch", **inputs)["repeated"])
        self.refuse("patch", revision=before["revision"], operations=ops[:1])
        kept = project.Project(self.root).scene.game.texts
        self.assertEqual([kept[k] for k in (49, 99, 41, 91, 97, 56)], [op["value"] for op in ops])
        current = self.call("inspect")
        labels = {r["index"]: r["name"] for r in current["game"]["texts"]}
        self.assertEqual((labels[49], labels[99], labels[56]), ("language", "alternate_language", "alternate_message"))
        self.assertEqual(current["revision"], changed["revision"])
        self.call("revert", revision=changed["revision"], snapshot=changed["snapshot"])
        self.assertEqual(self.scene.read_bytes(), original)

    def test_offer_limits_cover_free_and_the_last_paid_price(self):
        row = dict(op="rule", index=0, event="buy_once_d", count=9999, action="score", value=1, text=6)
        changed = self.patch(dict(op="rules_clear"), dict(op="text", index=6, value="Last chance"), row)
        self.assertEqual(changed["game"]["rules"][0]["count"], 9999)
        for invalid in (dict(row, count=10000), dict(row, event="choose_once", count=1)):
            self.refuse("patch", revision=changed["revision"], operations=[invalid])
        free = self.patch(dict(row, event="choose_once", count=0))
        self.assertEqual(free["game"]["rules"][0].get("count", 0), 0)

    def test_every_field_survives_the_file_and_the_runtime_reads_it(self):
        t = game_scene.tables()

        def extreme(column, top):
            n = column.high if top else column.low
            if column.kind == "id":
                n = GOAL if top else 0
            return column.load(n)
        for top in (False, True):
            component = {c.name: extreme(c, top) for c in t.components}
            settings = {c.name: extreme(c, top) for c in t.settings}
            rule = {c.name: extreme(c, top) for c in t.rules}
            # Keep event-specific limits, then exercise the higher general limit separately.
            ceiling = rule["count"]
            if rule["event"] in game_scene.ITEM_EVENTS:
                rule["count"] = 9999
            if rule["event"] in game_scene.OFFER_EVENTS:
                rule.update(count=9999 if rule["event"] in game_scene.PAID_EVENTS else 0, subject=0)
            if rule["event"] == "footstep":
                rule.update(count=2, subject=0)
            if rule["event"] == "landing":
                rule.update(count=400, subject=0)
            amounts = []
            if rule["action"] == "particle_burst":
                amounts = [{"op": "rule", "index": 2, **rule, "action": "music"}]
                rule["value"] = len(t.bursts) - 1
            if ceiling != rule["count"]:
                amounts = [{"op": "rule", "index": 2, **rule, "event": "score", "count": ceiling}]
            if rule["action"] == "flash":
                # The last action has neither a duration nor a target. Retain
                # the duration, placement and streamed corner cases separately.
                added = self.patch(dict(op="add", x=3968, z=3968, height=2, yaw=0), large_world=True)
                amounts = [dict(op="rule", index=2, event="score", count=ceiling, action="light_danger", value=rule["value"]),
                           dict(op="rule", index=3, event="start", action="restore_scenery", square=[31, 31], object=added["added_ids"][0]),
                           dict(op="rule", index=4, event="start", action="show", object=rule["object"])]
                rule.update(object=0, value=0)
            wire = dict(rule)
            if rule["action"] in game_scene.WORLD_ACTIONS:
                # The highest action needs a real streamed ID. The highest
                # general amount belongs on an ordinary action, not a square.
                added = self.patch(dict(op="add", x=3968, z=3968, height=2, yaw=0), large_world=True)
                amounts = [{"op": "rule", "index": 2, **rule, "event": "score", "count": ceiling, "action": "music"}]
                rule.update(object=added["added_ids"][0], value=4095)
                wire = game_scene.rule_view(rule)
                self.assertEqual(wire["square"], [31, 31])
            texts = [{"op": "text", "index": i, "value": "x" * t.text_limit(i)}
                     for i in range(game_scene.TEXTS)]
            result = self.patch({"op": "component", "id": DRONE, **component}, {"op": "game", **settings},
                                {"op": "rule", "index": int(top), **wire}, *amounts, *texts)
            game = project.Project(self.root).scene.game
            self.assertEqual(game.components[DRONE], component)
            self.assertEqual(game.settings, settings)
            self.assertEqual(game.rules[int(top)], rule)
            if amounts:
                self.assertEqual(game.rules[2]["value"], amounts[0]["value"])
            if rule["action"] == "flash":
                self.assertEqual((game.rules[3]["object"], game.rules[3]["value"]), (amounts[1]["object"], 4095))
                self.assertEqual(game.rules[4]["object"], GOAL)
            names = [t["name"] for t in result["game"]["texts"]]
            self.assertEqual(names[31:50],
                             ["message", "counter", "goal_open", "touch_hint", "damage_tip", "time_tip",
                              "item_a", "item_b", "item_c", "item_d", "shop", "bag", "close", "chosen",
                              "sold", "free", "need", "unavailable", "language"])
            self.assertEqual(names[50:100], ["alternate_" + name for name in names[:50]])
            self.assertEqual(names[100:104], ["menu_start", "alternate_menu_start", "menu_continue", "alternate_menu_continue"])
            self.assertEqual(len(names), game_scene.TEXTS)
            self.assertNotIn("menu_words_left", result["game"])
            self.assertEqual(project.Project(self.root).scene.encode(), self.scene.read_bytes())
            codes = {i["code"] for i in self.call("check")["issues"]}
            self.assertNotIn("format", codes)

    def test_older_scenes_keep_their_version_and_bytes(self):
        self.call("create", project="plain")
        path = self.library / "plain/scene.pxs"
        self.assertTrue(path.read_bytes().startswith(b"PARALLAX 4\n"))
        rev = self.call("inspect", project="plain")["revision"]
        made = self.call("patch", project="plain", revision=rev, operations=[{"op": "add", "x": 1, "z": 2, "height": 3, "yaw": 4}])
        self.assertEqual(path.read_bytes(), b"PARALLAX 4\n0 6 0 2" + b" -1" * 16 + b"\n1 2 3 4 0 1\n")
        self.assertNotIn("game", made)
        text = self.call("patch", project="plain", revision=made["revision"], error=True,
                         operations=[{"op": "component", "id": 1, "role": "player"}])["content"][0]["text"]
        self.assertIn("project_make_game", text)
        made = self.call("make_game", project="plain", revision=made["revision"])
        self.assertTrue(path.read_bytes().startswith(b"PARALLAX 4\n"))
        self.assertEqual(made["game"]["components"], [])
        codes = [i["code"] for i in self.call("check", project="plain")["issues"]]
        self.assertIn("no_player", codes)
        self.call("patch", project="plain", revision=made["revision"],
                  operations=[{"op": "component", "id": 1, "role": "player"}])
        self.assertTrue(path.read_bytes().startswith(b"PARALLAX 6\n"))

    def test_negative_ids_name_additions_of_the_same_batch(self):
        made = self.patch({"op": "add", "name": "Door", "x": 3, "z": 3, "height": 2, "yaw": 0, "slot": 4},
                          {"op": "component", "id": -1, "role": "door"},
                          {"op": "add", "name": "Key", "x": 5, "z": 3, "height": 1, "yaw": 0, "slot": 1},
                          {"op": "component", "id": -2, "role": "key", "link": -1},
                          {"op": "rule", "index": 0, "event": "opened", "subject": -1, "action": "score", "value": 50},
                          {"op": "game", "shot": -2})
        self.assertEqual(made["added_ids"], [7, 8])
        self.assertEqual(self.part(8)["link"], 7)
        self.assertEqual(made["game"]["rules"][0]["subject"], 7)
        self.assertEqual(made["game"]["settings"]["shot"], 8)
        self.assertNotRegex(self.scene.read_text().split("\n", 4)[4], r"(?m)^-?\d+ \d+ \d+ -[2-9]")

    def test_removing_a_placement_cleans_its_references(self):
        self.patch({"op": "component", "id": DRONE, "link": GEM}, {"op": "game", "shot": GEM},
                   {"op": "rule", "index": 0, "event": "collected", "subject": GEM, "action": "score", "value": 5})
        text = self.refuse("patch", revision=self.call("inspect")["revision"], operations=[{"op": "remove", "id": GEM}])
        self.assertIn(f"Rule 0 still uses removed placement {GEM}", text)
        made = self.patch({"op": "remove", "id": GEM}, {"op": "rule_remove", "index": 0})
        self.assertIsNone(self.part(GEM, made))
        self.assertNotIn("link", self.part(DRONE, made))
        self.assertEqual(made["game"]["settings"]["shot"], 0)

    def test_refused_batches_name_the_entry_and_change_nothing(self):
        good = {"op": "component", "id": GEM, "value": 99}
        cases = [
            ({"op": "component", "id": 40, "role": "pickup"}, "Unknown placement ID 40"),
            ({"op": "component", "id": -1, "role": "pickup"}, "Put the add first"),
            ({"op": "component", "id": GEM}, "needs a changed field"),
            ({"op": "component", "id": GEM, "role": "boss"}, "Use one of scenery, player"),
            ({"op": "component", "id": GEM, "speed": 501}, "speed must be an integer in [0, 500]"),
            ({"op": "component", "id": GEM, "colour": 1}, "Unknown: colour"),
            ({"op": "component", "id": GEM, "tint": "red"}, "Invalid tint"),
            ({"op": "component", "id": GEM, "link": 77}, "link 77 is not a placement"),
            ({"op": "component_remove", "id": 77}, "Unknown placement ID 77"),
            ({"op": "game", "win": ["collect", "collect"]}, "win repeats a value"),
            ({"op": "game", "ground": "none"}, "Invalid ground"),
            ({"op": "rule", "index": 3, "event": "start", "action": "win"}, "Use index 0 to append"),
            ({"op": "rule", "index": 0, "event": "start"}, "needs an event and an action"),
            ({"op": "rule", "index": 0, "event": "collected", "subject": 70, "action": "win"}, "subject 70 is not"),
            ({"op": "rule_remove", "index": 0}, "There are 0 rules"),
            ({"op": "text", "index": 0, "value": "x" * 41}, "limited to 40 characters"),
            ({"op": "text", "index": 1, "value": "a~b"}, "Printable ASCII"),
            ({"op": "text", "index": 1, "value": " a"}, "no space at either end"),
            ({"op": "teleport"}, "Unknown operation. Use one of"),
        ]
        rev = self.base["revision"]
        for op, message in cases:
            with self.subTest(op):
                text = self.refuse("patch", revision=rev, operations=[good, op])
                self.assertIn(message, text)
                if "not a placement" not in message and "subject 70" not in message:
                    self.assertIn("operations[1]", text)
        self.assertIn("at least one placement", self.refuse(
            "patch", revision=rev, operations=[{"op": "remove", "id": i} for i in range(1, 7)]))

    def test_water_feedback_can_be_previewed_disabled_and_reset_without_changing_a_dry_game(self):
        initial = self.call("inspect")
        revision = initial["revision"]
        settings = initial["game"]["settings"]
        self.assertEqual((settings["wake_strength"], settings["impact_spray"]), ("Natural", "Natural"))
        change = {"op": "game", "ground_style": "water", "wake_strength": 0, "impact_spray": 130}
        self.patch(change, dry_run=True)
        self.assertEqual(self.call("inspect")["revision"], revision)
        for bad in (-2, -1, 201, 0.5, False, "auto", None):
            with self.subTest(bad=bad):
                self.refuse("patch", revision=revision, operations=[change, {"op": "game", "wake_strength": bad}])
        written = self.patch(change)
        self.assertNotEqual(written["revision"], revision)
        saved = project.Project(self.root).scene.game.settings
        self.assertEqual((saved["wake_strength"], saved["impact_spray"]), ("Off", 130))
        self.refuse("patch", revision=revision, operations=[{"op": "game", "impact_spray": "Off"}])
        self.patch({"op": "game", "wake_strength": 100, "impact_spray": "Off"})
        seen = self.call("inspect")["game"]["settings"]
        self.assertEqual((seen["wake_strength"], seen["impact_spray"]), (100, "Off"))
        self.refuse("patch", revision=self.call("inspect")["revision"], operations=[{"op": "game", "impact_spray": "Ripples"}])
        self.patch({"op": "game", "wake_strength": "Ripples"})
        self.assertEqual(project.Project(self.root).scene.game.settings["wake_strength"], "Ripples")
        self.patch({"op": "game", "ground_style": settings["ground_style"],
                    "wake_strength": "Natural", "impact_spray": "Natural"})
        self.assertEqual(self.call("inspect")["game"]["settings"], settings)

    def test_a_gameplay_change_names_only_the_fields_that_changed(self):
        result = self.server.handle(tool("patch", project="test", revision=self.call("inspect")["revision"],
                                         operations=[{"op": "component", "id": DRONE, "speed": 44}]))["result"]["structuredContent"]
        self.assertEqual(result["changes"], {"components": [{"id": DRONE, "fields": {"speed": [30, 44]}}]})
        self.assertEqual(result["counts"]["components"], len(self.base["game"]["components"]))
        self.assertNotIn("game", result)

    def test_the_instructions_name_the_keys_that_the_players_read(self):
        said = self.server.handle(request("initialize"))["result"]["instructions"]
        for part in ("WASD", "Space jumps", "Shift", "Esc", "Omitted fields keep their value"):
            self.assertIn(part, said)

    def test_a_dead_end_in_the_rules_is_followed_to_its_cause(self):
        """Three gems, a boat for five of them. Only the boat wins."""
        n = len(self.base["game"]["rules"])
        boat = [{"op": "game", "win": []}, {"op": "text", "index": 37, "value": "Gems"}, {"op": "text", "index": 6, "value": "Boat: sail home"},
                {"op": "rule", "index": n, "event": "start", "action": "add_a", "value": 3},
                {"op": "rule", "index": n + 1, "event": "buy_once_a", "count": 5, "text": 6, "action": "win"}]
        tried = self.call("check", operations=boat)
        self.assertEqual((tried["ok"], [i["code"] for i in tried["issues"]]), (False, ["unwinnable"]))
        self.assertEqual((tried["issues"][0]["index"], tried["issues"][0]["rule_id"]), (n + 1, n + 2))
        self.assertEqual(tried["issues"][0]["message"],
                         f"This level cannot be won. Only rule {n + 1} wins. Rule {n + 1} never happens: it needs 5 of A (Gems), and no more than 3 "
                         "can ever be had. Ask for 3 or less, or add more with action add_a.")
        boat[-1]["count"] = 3
        self.assertEqual(self.call("check", operations=boat)["issues"], [])
        # Where the level can still be won it is a warning, which stops nothing.
        boat[-1]["count"] = 5
        spare = self.call("check", operations=boat[1:])
        self.assertEqual((spare["ok"], [w["code"] for w in spare["warnings"]]), (True, ["never_happens"]))
        # Reordering the rules changes the position, never the repair target.
        moved = self.call("check", operations=boat + [dict(op="rule", index=n+1, rule_id=n+2, to=n)])
        self.assertEqual([(r["index"], r["rule_id"]) for r in moved["issues"]], [(n, n + 2)])
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    def test_two_purchases_that_one_purse_cannot_pay_are_named_together(self):
        """Winning takes the ticket and the oar. Each alone is cheap enough."""
        n = len(self.base["game"]["rules"])
        def trip(coins, oar=3, more=()):
            return [{"op": "game", "win": []}, {"op": "text", "index": 37, "value": "Coins"}, {"op": "text", "index": 6, "value": "Buy it"},
                    {"op": "rule", "index": n, "event": "start", "action": "add_a", "value": coins},
                    {"op": "rule", "index": n + 1, "event": "buy_once_a", "count": 3, "text": 6, "action": "add_b", "value": 1},
                    {"op": "rule", "index": n + 2, "event": "buy_once_a", "count": oar, "text": 6, "action": "add_b", "value": 1},
                    {"op": "rule", "index": n + 3, "event": "spend_b", "count": 2, "action": "win"}, *more]
        tried = self.call("check", operations=trip(5))
        self.assertEqual((tried["ok"], [i["code"] for i in tried["issues"]]), (False, ["unwinnable"]))
        self.assertEqual((tried["issues"][0]["index"], tried["issues"][0]["rule_id"]), (n + 1, n + 2))
        self.assertEqual(tried["issues"][0]["message"],
                         f"This level cannot be won. Winning needs rule {n + 1} for 3 and rule {n + 2} for 3 of A (Coins). That is 6 together, "
                         "and no more than 5 can ever be had. Lower a price, or add more with action add_a.")
        gift = {"op": "rule", "index": n + 4, "event": "choose_once", "count": 0, "text": 6, "action": "add_a", "value": 1}
        for way in (trip(6), trip(5, oar=2), trip(5, more=[gift])):
            self.assertEqual(self.call("check", operations=way)["issues"], [])

    def test_warnings_are_apart_from_issues_and_stop_nothing(self):
        clean = self.call("check")
        self.assertEqual((clean["ok"], clean["issues"], clean["warnings"]), (True, [], []))
        self.patch({"op": "edit", "id": HERO, "x": 60})
        seen = self.call("check")
        self.assertEqual((seen["ok"], seen["issues"]), (True, []))
        self.assertEqual([(w["code"], w["placement"]) for w in seen["warnings"]], [("outside_bounds", "Hero (1)")])
        with tempfile.TemporaryDirectory() as tmp:
            payload, blocking = game_tools.pack(SDK, project.Project(self.root), Path(tmp))
            self.assertTrue(payload.is_file())
        self.assertEqual(blocking, [])

    def test_a_mistyped_project_is_named(self):
        for name in ("inspect", "query", "check", "preview", "proposals", "playtest"):
            said = self.call(name, error=True, project="tset")["content"][0]["text"]
            self.assertIn("There is no project tset. Did you mean test?", said)
        self.assertNotIn("mean", self.call("inspect", error=True, project="elsewhere")["content"][0]["text"])

    def test_undoing_a_model_names_the_placement_that_still_uses_it(self):
        made = self.call("model", revision=self.base["revision"], models=[ModelTests.CRATE])
        placed = self.patch({"op": "add", "slot": 6, "x": 1, "z": 1, "height": 1, "yaw": 0, "name": "Box"})
        self.assertIn("Placement 7 Box still uses model slot 6, which that snapshot does not have",
                      self.refuse("revert", revision=placed["revision"], snapshot=made["snapshot"]))
        gone = self.patch({"op": "remove", "id": 7})
        undone = self.call("revert", revision=gone["revision"], snapshot=made["snapshot"])
        self.assertEqual(len(undone["assets"]), 6)
        # The other way round: a scene from before the undo needs the model back first.
        said = self.refuse("revert", revision=undone["revision"], snapshot=gone["snapshot"])
        self.assertIn("does not fit the 6 model slots of now", said)

    def test_a_picture_of_a_game_shows_the_game(self):
        """The editor view has daylight and a grid. An agent took it for the game."""
        self.enterContext(patch.object(project, "render", REAL_RENDER))
        asked = []

        def opening(sdk, candidate, folder):
            asked.append(candidate.revision)
            if not candidate.scene.game.components:
                raise ValueError("This game cannot start yet.")
            return sample_png()
        self.enterContext(patch.object(game_tools, "opening", opening))
        rev = self.base["revision"]
        for args, count in (({}, 1), ({"shot": "play"}, 1), ({"shot": "wide"}, 0), ({"focus_id": 1}, 0)):
            asked.clear()
            with patch.object(project, "screenshot", return_value=sample_png()):
                view = self.call("preview", **args)["view"]
            self.assertEqual((len(asked), view.startswith("The first moment of the game")), (count, bool(count)), args)
        said = self.call("preview", error=True, shot="play", focus_id=1)["content"][0]["text"]
        self.assertIn("Leave focus_id out", said)
        # Half a game still gets a picture and still saves. Asking for the game says why there is none.
        empty = [{"op": "component_remove", "id": row["id"]} for row in self.base["game"]["components"]]
        with patch.object(project, "screenshot", return_value=sample_png()):
            half = self.call("patch", revision=rev, operations=empty, dry_run=True, include_image=True)
        self.assertIn("not the game", half["view"])
        said = self.call("patch", error=True, revision=rev, dry_run=True, shot="play", operations=empty)["content"][0]["text"]
        self.assertIn("cannot start yet", said)

    def test_undo_and_redo_through_history(self):
        before = self.scene.read_bytes()
        made = self.patch({"op": "component", "id": DRONE, "speed": 60}, {"op": "game", "health": 5},
                          {"op": "rule", "index": 0, "event": "start", "action": "say", "text": 2},
                          {"op": "text", "index": 0, "value": "Changed"})
        after = self.scene.read_bytes()
        undone = self.call("revert", revision=made["revision"], snapshot=made["snapshot"])
        # The deleted rule's identity remains reserved across undo. Every
        # other byte of the scene must be unchanged.
        self.assertEqual(self.scene.read_bytes(), before.replace(b"\n6 6 0 5\n", b"\n6 6 0 5 0 2\n"))
        self.assertEqual(undone["game"], self.base["game"])
        self.call("revert", revision=undone["revision"], snapshot=undone["snapshot"])
        self.assertEqual(self.scene.read_bytes(), after)

    def test_rule_ids_survive_moves_duplicate_rows_reopen_and_revert(self):
        add = dict(op="rule", event="score", count=30, action="say", text=2)
        first = self.patch({**add, "index": 0}, {**add, "index": 1})
        self.assertEqual([r["rule_id"] for r in first["game"]["rules"]], [1, 2])
        before = self.scene.read_bytes()
        move = dict(op="rule", index=0, rule_id=1, to=1)
        self.patch(move, dry_run=True)
        self.assertEqual(self.scene.read_bytes(), before)
        moved = self.patch(move, dict(op="rule", index=1, rule_id=1, count=40))
        self.assertEqual([(r["rule_id"], r["count"]) for r in self.call("inspect")["game"]["rules"]], [(2, 30), (1, 40)])
        self.refuse("patch", revision=first["revision"], operations=[move])
        for bad in (move, {**move, "rule_id": 2, "to": 2}, dict(op="rule_remove", index=1, rule_id=2),
                    dict(op="rule", index=1, rule_id=1), dict(op="rule", index=2, rule_id=3, count=40)):
            self.refuse("patch", revision=moved["revision"], operations=[bad])
        self.call("revert", revision=moved["revision"], snapshot=moved["snapshot"])
        self.assertEqual(self.scene.read_bytes(), before)
        replaced = self.patch(dict(op="rule_remove", index=0, rule_id=1), {**add, "index": 1})
        self.assertEqual([r["rule_id"] for r in replaced["game"]["rules"]], [2, 3])
        line = self.scene.read_text().splitlines()[2]
        for bad in ("0 5 2", "0 5 2 2", "0 2 1 2", "0 3 1 2", "0 4 -1 3", "0 4 2 3 1", "0 2147483648 2 3"):
            with self.assertRaises(ValueError):
                project.Scene.parse(self.scene.read_bytes().replace(line.encode(), ("6 6 2 5 " + bad).encode()), 8)

    @unittest.skipUnless((SDK / "bin/parallax").is_file(), "make bin/parallax to compare asset bindings")
    def test_binding_history_uses_saved_dependencies_and_retains_revert(self):
        hero = next(item for item in self.base["instances"] if item["id"] == HERO)
        slot = hero["slot"]
        initial = self.meta.read_bytes()
        raw = (SDK / "models/rowboat.glb").read_bytes()
        (self.root / "imports").mkdir(exist_ok=True)
        (self.root / "imports/rowboat.glb").write_bytes(raw)
        changed = self.call("add_asset", slot=slot, asset="project_glb", file="rowboat.glb",
                            sha256=hashlib.sha256(raw).hexdigest(), revision=self.base["revision"])
        args = {k: changed[k] for k in ("revision", "snapshot")}
        view = self.call("history", **args)
        self.assertEqual(view["scope"], "manifest_and_saved_scene")
        self.assertNotIn("models/", json.dumps(view))
        self.assertEqual(view["rows"][0]["binding"], f"model:{slot}")
        self.assertEqual(view["rows"][0]["field"], "reference")
        self.assertIn("rowboat", view["rows"][0]["to"])
        picked = self.call("history", id=HERO, **args)
        self.assertEqual([(r["id"], r["field"], r["frame"]) for r in picked["rows"]], [(HERO, "uses_model", True)])
        self.refuse("history", **args, plan={"steps": [{"ticks": 1}]})
        self.refuse("history", **args, offset=view["total"] + 1)
        self.refuse("history", snapshot=args["snapshot"], revision=self.base["revision"])
        self.assertEqual(self.call("inspect")["revision"], changed["revision"])
        back = self.call("revert", **args)
        self.assertEqual(self.meta.read_bytes(), initial)
        after = self.call("history", snapshot=back["snapshot"], revision=back["revision"], id=HERO)
        self.assertEqual(after["rows"][0]["from"], picked["rows"][0]["to"])

    @unittest.skipUnless((SDK / "bin/parallax").is_file(), "make bin/parallax to compare asset bindings")
    def test_binding_history_rejects_bad_manifests_and_never_opens_old_files(self):
        path = self.root / ".mcp-history"
        path.mkdir()
        target = path / "1798506164896929871-aabb00000011.json"
        args = dict(snapshot=target.name, revision=self.base["revision"])
        target.symlink_to(self.meta)
        self.refuse("history", **args)
        target.unlink()
        for source in (b"{", b" " * 65537, b'{"model": "../outside.glb",' + self.meta.read_bytes().split(b"{", 1)[1]):
            target.write_bytes(source)
            self.refuse("history", **args)
        doc = json.loads(self.meta.read_bytes())
        doc["model"] = "../outside.glb"
        target.write_text(json.dumps(doc))
        self.refuse("history", **args)
        # A reference is safe to compare even when the old asset has been lost.
        doc["model"] = "models/not_here.glb"
        target.write_text(json.dumps(doc))
        found = self.call("history", **args)
        self.assertGreater(found["total"], 0)
        self.assertIn("not here", found["rows"][0]["from"])
        self.assertNotIn("models/", json.dumps(found))

    def replace_model(self):
        old = self.root / json.loads(self.meta.read_bytes())["second"]
        made = self.call("model", revision=self.base["revision"], models=[{**ModelTests.CRATE, "slot": 1}])
        point = self.root / ".mcp-history" / made["snapshot"]
        args = {key: made[key] for key in ("revision", "snapshot")}
        return old, point, point.with_suffix(".json.refs"), args

    @unittest.skipUnless((SDK / "bin/parallax").is_file(), "make bin/parallax to compare old binding snapshots")
    def test_historical_model_checks_old_bytes_and_reads_legacy_bindings(self):
        old, point, proof, args = self.replace_model()
        raw, manifest, receipt = old.read_bytes(), point.read_bytes(), proof.read_bytes()
        self.assertEqual(receipt.decode(), f"PARALLAX MODELS 1 {hashlib.sha256(manifest).hexdigest()}\n"
                         f"1 {hashlib.sha256(raw).hexdigest()}\n")
        # Same path, length, and GLB header. This file is no longer live.
        old.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        self.assertEqual(self.call("inspect")["revision"], args["revision"])
        self.assertIn("Historical model bytes", self.refuse("revert", **args))
        old.unlink()
        self.assertIn("model slot 1", self.refuse("revert", **args))
        old.symlink_to(point)
        self.refuse("revert", **args)
        old.unlink()
        old.write_bytes(raw)
        point.write_bytes(manifest + b" ")
        self.assertIn("Historical model bytes", self.refuse("revert", **args))
        point.write_bytes(manifest)
        proof.write_bytes(b"1" * (project.MODEL_HISTORY_LIMIT + 1))
        self.refuse("revert", **args)
        proof.unlink()
        proof.symlink_to(point)
        self.refuse("revert", **args)
        proof.unlink()
        # Without the new receipt, comparing is still safe. Rebinding is not.
        self.assertTrue(self.call("history", **args)["rows"])
        self.assertIn("project_add_asset", self.refuse("revert", **args))
        proof.write_bytes(receipt)
        self.call("revert", **args, dry_run=True)
        prior = self.call("revert", **args)
        self.assertEqual(self.meta.read_bytes(), manifest)
        self.call("revert", revision=prior["revision"], snapshot=prior["snapshot"])
        self.assertEqual(proof.read_bytes(), receipt)

    def test_revert_rechecks_inactive_files_after_the_preview(self):
        old, point, proof, args = self.replace_model()
        live = self.meta.read_bytes()
        for path in (old, point, proof):
            raw = path.read_bytes()
            self.render.side_effect = lambda *_: path.write_bytes(raw + b" ")
            result = self.call("revert", **args, error=True, dry_run=path == proof)
            self.assertIn("changed during preview", result["content"][0]["text"])
            self.assertEqual(self.meta.read_bytes(), live)
            self.assertEqual(self.call("history")["snapshots"], [point.name])
            path.write_bytes(raw)
        self.render.side_effect = None
        self.call("revert", **args)

    def test_guarded_history_budget_collision_and_interrupted_saves(self):
        args = dict(revision=self.base["revision"], models=[{**ModelTests.CRATE, "slot": 1}])
        with patch.dict(project.STORAGE_LIMITS, {".mcp-history": 1}):
            self.assertIn("snapshot and model receipt", self.refuse("model", **args))
        with patch.object(project, "MODEL_HISTORY_BYTES", 1):
            self.assertIn("Too much asset data", self.refuse("model", **args))
        folder = self.root / ".mcp-history"
        with patch.object(os, "replace", side_effect=OSError("interrupted")):
            self.refuse("model", **args)
        self.assertEqual(list(folder.iterdir()), [])
        point = folder / "1798506164896929871-0123456789ab.json"
        for path in (point, point.with_suffix(".json.refs")):
            path.write_bytes(b"other")
            with patch.object(project, "snapshot_name", return_value=point.name):
                self.refuse("model", **args)
            self.assertEqual(list(folder.iterdir()), [path])
            path.unlink()
        saved = self.call("model", **args)
        self.assertEqual(len(list(folder.iterdir())), 2)
        with patch.object(os, "replace", side_effect=OSError("interrupted")):
            self.refuse("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        self.assertEqual(self.call("history")["snapshots"], [saved["snapshot"]])

    @unittest.skipUnless((SDK / "bin/sound").is_file(), "Build bin/sound to verify retained audio")
    def test_restoring_audio_checks_imported_wav_and_original(self):
        import test_sounds
        source = self.root / "imports" / "deep.wav"
        source.parent.mkdir(exist_ok=True)
        source.write_bytes(test_sounds.wav(bytes(range(1, 250)) * 90, bits=24))
        added = self.call("sound", action="add", revision=self.base["revision"],
                          sounds=[{"file": source.name, "kind": "effect"}])
        row = added["sounds"][0]
        removed = self.call("sound", action="remove", revision=added["revision"], sounds=[{"id": row["id"]}])
        args = {key: removed[key] for key in ("revision", "snapshot")}
        for key in ("file", "original"):
            path = self.root / row[key]
            raw = path.read_bytes()
            path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            self.assertIn("changed", self.refuse("revert", **args))
            path.write_bytes(raw)
        # The inactive WAV is not part of the current project revision.
        wav = self.root / row["file"]
        raw = wav.read_bytes()
        self.render.side_effect = lambda *_: wav.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        changed = self.call("revert", error=True, **args)
        self.assertIn("changed during preview", changed["content"][0]["text"])
        wav.write_bytes(raw)
        self.render.side_effect = None
        # Originals are optional. The converted PCM is the playable asset.
        (self.root / row["original"]).unlink()
        restored = self.call("revert", **args)
        self.assertEqual(restored["changes"]["sounds"][0][1]["file"], row["file"])

    @unittest.skipUnless((SDK / "bin/parallax").is_file(), "Build bin/parallax for the shared History reader")
    def test_history_tracks_subject_threshold_and_target_after_a_move(self):
        self.patch(dict(op="rule", index=0, event="collected", subject=GEM, action="show", object=DRONE),
                   dict(op="rule", index=1, event="health", count=2, action="say", text=2))
        result = self.patch(dict(op="rule", index=0, rule_id=1, subject=0, to=1),
                            dict(op="rule", index=0, rule_id=2, count=1))
        args = dict(snapshot=result["snapshot"], revision=result["revision"])
        frame = self.call("history", id=GEM, **args)
        self.assertEqual(frame["rows"], self.call("history", id=DRONE, **args)["rows"])
        self.assertEqual([(r["rule_id"], r["field"], r["from"], r["to"]) for r in frame["rows"]],
                         [(1, "subject", GEM, 0), (1, "index", 0, 1)])
        self.assertEqual(frame["rows"][0]["related"], [DRONE, GEM])
        self.assertEqual(self.call("history", id=HERO, **args)["rows"][0]["detail"], "Health Player <=   2  to  1")
        self.assertEqual(self.call("history", **args)["total"], 4)

    def test_rule_ids_never_recycle_after_clear_or_undo(self):
        add = dict(op="rule", index=0, event="score", count=30, action="say", text=2)
        made = self.patch(add)
        self.call("revert", revision=made["revision"], snapshot=made["snapshot"])
        self.assertEqual(self.patch(add)["game"]["rules"][0]["rule_id"], 2)
        self.patch(dict(op="rules_clear"))
        self.assertEqual(self.patch(add)["game"]["rules"][0]["rule_id"], 3)

    def test_corrupt_gameplay_is_refused(self):
        text = self.scene.read_text()
        rows = text.split("\n")
        for bad in (text.replace("6 6 0 5\n", "6 7 0 5\n"), text.replace("6 6 0 5\n", "6 5 0 5\n"),
                    text.replace("\n3 2 7", "\n2 2 7"), text.replace("\n3 2 7", "\n9 2 7"),
                    text.replace("\n0 test", "\n0 " + "x" * 41), text + "0 0 0\n",
                    text.replace("\n" + rows[3], "\n" + rows[3].rsplit(" ", 1)[0] + " " + str(game_scene.tables().settings[-1].high + 1))):
            self.assertNotEqual(bad, text)
            self.scene.write_text(bad)
            self.call("inspect", error=True)


class MergeTests(GameCase):
    def baseline(self):
        return self.call("baseline", revision=self.call("inspect")["revision"])["baseline"]

    def merge(self, baseline, *operations, error=False, **args):
        return self.call("merge", baseline=baseline, revision=self.call("inspect")["revision"],
                         operations=list(operations), error=error, **args)

    def test_changing_a_light_cannot_silently_drop_another_editors_duration(self):
        self.patch(dict(op="rules_clear"), dict(op="rule", index=0, event="start", action="light_dawn", value=30))
        base = self.baseline()
        rule = self.call("inspect")["game"]["rules"][0]["rule_id"]
        self.patch(dict(op="rule", index=0, rule_id=rule, value=60))
        before = self.call("inspect")
        self.merge(base, dict(op="rule", index=0, rule_id=rule, action="flash"), error=True)
        self.assertEqual(self.call("inspect")["revision"], before["revision"])

    def test_guarded_rules_follow_identical_rows_through_reordering(self):
        add = dict(op="rule", event="score", count=30, action="say", text=2)
        self.patch({**add, "index": 0}, {**add, "index": 1})
        base = self.baseline()
        self.patch(dict(op="rule", index=0, rule_id=1, to=1))
        self.merge(base, dict(op="rule", index=0, count=20), error=True)
        merged = self.merge(base, dict(op="rule", index=0, rule_id=1, count=20))
        self.assertEqual([(r["rule_id"], r["count"]) for r in merged["game"]["rules"]], [(2, 30), (1, 20)])
        self.patch(dict(op="rule_remove", index=0, rule_id=2))
        self.merge(base, dict(op="rule", index=1, rule_id=2, count=20), error=True)

    def test_translations_merge_independently_and_conflict_on_the_same_slot(self):
        base = self.baseline()
        self.patch(dict(op="text", index=41, value="River crossing"))
        updated = self.merge(base, dict(op="text", index=41, alternate=True, value="Menyeberang"))
        words = {row["index"]: row["value"] for row in updated["game"]["texts"]}
        self.assertEqual((words[41], words[91]), ("River crossing", "Menyeberang"))
        for peer, mine in (({"index": 91}, {"index": 41, "alternate": True}),
                           ({"index": 41, "alternate": True}, {"index": 91})):
            base = self.baseline()
            earlier = self.call("inspect")["game"]["texts"]
            prior = next(row["value"] for row in earlier if row["index"] == 91)
            current = "Perahu" if prior == "Menyeberang" else "Muara"
            self.patch(dict(op="text", value=current, **peer))
            before = self.scene.read_bytes()
            reply = self.merge(base, dict(op="text", value="Sungai", **mine), error=True)
            self.assertEqual(reply["structuredContent"]["conflicts"], [
                dict(scope="text", index=91, field="value", base=prior, current=current, requested="Sungai")])
            self.assertEqual(self.scene.read_bytes(), before)

    def test_different_fields_of_one_component_merge(self):
        base = self.baseline()
        self.patch({"op": "component", "id": DRONE, "speed": 60}, {"op": "game", "health": 5},
                   {"op": "text", "index": 1, "value": "Peer goal"})
        merged = self.merge(base, {"op": "component", "id": DRONE, "range": 40, "tint": "#FF0000"},
                            {"op": "game", "lives": 2}, {"op": "text", "index": 2, "value": "My hint"})
        part = self.part(DRONE, merged)
        self.assertEqual((part["speed"], part["range"], part["tint"]), (60, 40, "#ff0000"))
        self.assertEqual((merged["game"]["settings"]["health"], merged["game"]["settings"]["lives"]), (5, 2))
        self.assertEqual([t["value"] for t in merged["game"]["texts"]][1:3], ["Peer goal", "My hint"])
        since = merged["changes_since_base"]
        self.assertEqual(since["components"], [{"id": DRONE, "fields": {"speed": [30, 60]}}])
        self.assertEqual(since["game"], {"health": [3, 5]})

    def test_one_field_changed_twice_conflicts_and_writes_nothing(self):
        base = self.baseline()
        self.patch({"op": "component", "id": DRONE, "speed": 60}, {"op": "game", "health": 5},
                   {"op": "text", "index": 1, "value": "Peer goal"})
        before = self.scene.read_bytes()
        result = self.merge(base, {"op": "component", "id": DRONE, "speed": 90}, {"op": "game", "health": 1},
                            {"op": "text", "index": 1, "value": "Mine"}, error=True)
        self.assertEqual(result["structuredContent"]["conflicts"], [
            {"scope": "component", "id": DRONE, "field": "speed", "base": 30, "current": 60, "requested": 90},
            {"scope": "game", "field": "health", "base": 3, "current": 5, "requested": 1},
            {"scope": "text", "index": 1, "field": "value", "base": self.base["game"]["texts"][1]["value"],
             "current": "Peer goal", "requested": "Mine"}])
        self.assertEqual(self.scene.read_bytes(), before)
        # Two agents that agree do not conflict.
        same = self.merge(base, {"op": "component", "id": DRONE, "speed": 60})
        self.assertTrue(same["unchanged"])

    def test_a_system_merges_by_field_and_a_removed_one_is_reported(self):
        self.patch({"op": "streaming", "wake": 30, "keep": False})
        base = self.baseline()
        self.patch({"op": "streaming", "wake": 40})
        merged = self.merge(base, {"op": "streaming", "keep": True})
        self.assertEqual(merged["game"]["systems"], {"streaming": {"wake": 40, "keep": True}})
        self.assertEqual([(s["system"], s["before"][0]["wake"], s["after"][0]["wake"]) for s in merged["changes_since_base"]["systems"]],
                         [("streaming", 30, 40)])
        before = self.scene.read_bytes()
        said = self.merge(base, {"op": "streaming", "wake": 50}, error=True)["structuredContent"]["conflicts"]
        self.assertEqual([(c["scope"], c["field"], c["base"], c["current"], c["requested"]) for c in said], [("streaming", "wake", 30, 40, 50)])
        self.merge(base, {"op": "streaming", "remove": True}, error=True)
        self.assertEqual(self.scene.read_bytes(), before)
        self.patch({"op": "streaming", "remove": True})
        said = self.merge(base, {"op": "streaming", "wake": 50}, error=True)["structuredContent"]["conflicts"]
        self.assertEqual([c["reason"] for c in said], ["removed_by_peer"])
        self.assertNotIn("systems", self.call("inspect")["game"])

    def test_negative_ids_follow_the_batch_after_a_rebase(self):
        base = self.baseline()
        self.patch({"op": "add", "name": "Peer", "x": 9, "z": 9, "height": 1, "yaw": 0, "slot": 1},
                   {"op": "component", "id": -1, "role": "pickup"})
        merged = self.merge(base, {"op": "add", "name": "Mine", "x": 8, "z": 8, "height": 1, "yaw": 0, "slot": 3},
                            {"op": "component", "id": -1, "role": "enemy", "link": -1})
        self.assertEqual(merged["added_ids"], [8])
        self.assertEqual(self.part(7, merged)["role"], "pickup")
        self.assertEqual((self.part(8, merged)["role"], self.part(8, merged)["link"]), ("enemy", 8))

    def test_peer_removals_are_reported(self):
        base = self.baseline()
        self.patch({"op": "remove", "id": GEM}, {"op": "component_remove", "id": GOAL})
        result = self.merge(base, {"op": "component", "id": GEM, "value": 5}, {"op": "component", "id": DRONE, "link": GEM},
                            {"op": "component", "id": GOAL, "lift": 5}, error=True)
        self.assertEqual([(c.get("id"), c["reason"]) for c in result["structuredContent"]["conflicts"]],
                         [(GEM, "removed_by_peer"), (DRONE, "removed_by_peer"), (GOAL, "component_removed_by_peer")])
        # The reverse: this batch removes something that a peer started to use.
        base = self.baseline()
        self.patch({"op": "component", "id": DRONE, "link": 3})
        result = self.merge(base, {"op": "remove", "id": 3}, error=True)
        self.assertEqual(result["structuredContent"]["conflicts"], [{"id": 3, "reason": "linked_by_peer", "by": [DRONE]}])

    def test_rules_keep_their_meaning_across_a_rebase(self):
        say = {"op": "rule", "event": "start", "action": "say"}
        self.patch({**say, "index": 0, "text": 1}, {**say, "index": 1, "text": 2})
        base = self.baseline()
        self.patch({**say, "index": 2, "text": 3}, {"op": "rule", "index": 0, "count": 4})
        merged = self.merge(base, {**say, "index": 2, "text": 4}, {"op": "rule", "index": 0, "value": 9},
                            {"op": "rule_remove", "index": 1})
        self.assertEqual([(r["text"], r.get("count", 0), r.get("value", 0)) for r in merged["game"]["rules"]],
                         [(1, 4, 9), (3, 0, 0), (4, 0, 0)])
        for peer, index, reason in (
                ([{"op": "rule_remove", "index": 0}], 2, "rules_reordered"),
                ([{"op": "rule", "index": 0, "event": "score", "count": 9}], 0, "edited_by_peer")):
            base = self.baseline()
            self.patch(*peer)
            result = self.merge(base, {"op": "rule", "index": index, "value": 5}, error=True)
            self.assertIn({"scope": "rule", "index": index, "reason": reason}, result["structuredContent"]["conflicts"])

    def test_all_rules_are_replaced_in_one_batch(self):
        say = {"op": "rule", "event": "start", "action": "say"}
        self.patch(*({**say, "index": i, "text": i} for i in range(5)))
        base = self.baseline()
        new = [{"op": "rules_clear"}, {**say, "index": 0, "text": 7}, {**say, "index": 1, "text": 8}]
        dry = self.patch(*new, dry_run=True)
        self.assertEqual(dry["counts"]["rules"], 2)
        self.patch({"op": "light", "sun": 3})
        merged = self.merge(base, *new)
        self.assertEqual([r["text"] for r in merged["game"]["rules"]], [7, 8])
        self.patch({"op": "rules_clear"})
        self.assertEqual(self.call("inspect")["game"]["rules"], [])
        # Rules of somebody else are not swept away unseen.
        base = self.baseline()
        self.patch({**say, "index": 0, "text": 1})
        result = self.merge(base, {"op": "rules_clear"}, error=True)
        self.assertEqual(result["structuredContent"]["conflicts"], [{"scope": "rule", "reason": "edited_by_peer"}])

    def test_a_proposal_carries_gameplay_through_review_and_approval(self):
        rev = self.base["revision"]
        token = self.call("propose", revision=rev, author="Worker 2", task="Faster drone", operations=[
            {"op": "add", "name": "Turret", "x": 4, "z": 4, "height": 1, "yaw": 0, "slot": 3},
            {"op": "component", "id": -1, "role": "turret", "link": GEM}])["token"]
        self.patch({"op": "add", "name": "Peer", "x": 9, "z": 9, "height": 1, "yaw": 0},
                   {"op": "component", "id": DRONE, "speed": 45})
        review = self.call("review", token=token)
        self.assertEqual(review["changes"]["components"], [
            {"id": 8, "fields": {"role": ["", "turret"], "link": ["", GEM]}}])
        from team import decide
        decide(SDK, self.root, token, review["revision"], True)
        self.assertEqual(self.part(8)["role"], "turret")
        self.assertEqual(self.part(DRONE)["speed"], 45)


@unittest.skipUnless(sys.platform == "linux" and shutil.which("bwrap"), "Needs Linux and bubblewrap")
class GltfTests(GameCase):
    def setUp(self):
        super().setUp()
        import test_adopt_glb
        self.path = test_adopt_glb.separate(self.root / "imports")
        self.args = dict(asset="project_gltf", file=self.path.name, sha256=hashlib.sha256(self.path.read_bytes()).hexdigest(),
                         revision=self.base["revision"])

    def test_preview_pin_apply_replace_and_undo(self):
        before, meta = self.scene.read_bytes(), self.meta.read_bytes()
        preview = self.call("add_asset", **self.args, dry_run=True, slot=1)
        self.assertEqual(preview["files"], 2)
        self.assertEqual(preview["replaced_slot"], 1)
        self.assertEqual(self.meta.read_bytes(), meta)
        self.assertFalse(list((self.root / "models").glob("*.zip")))
        self.args.update(source_hash=preview["source_hash"], slot=1)
        self.assertIn("changed", self.refuse("add_asset", **dict(self.args, source_hash="0"*64)))
        side = self.path.with_suffix(".bin")
        data = side.read_bytes()
        side.write_bytes(data[:-1])
        self.assertIn("byteLength", self.refuse("add_asset", **self.args))
        side.write_bytes(data)
        made = self.call("add_asset", **self.args)
        self.assertEqual(made["source_hash"], preview["source_hash"])
        self.assertRegex(made["assets"][1]["model"], r"^models/Sail_[0-9a-f]{16}\.glb$")
        self.assertEqual(made["assets"][1]["model"] + ".source.zip", made["original"])
        with zipfile.ZipFile(self.root / made["original"]) as kept:
            self.assertEqual([kept.read(f.name) for f in (self.path, side)], [self.path.read_bytes(), data])
        self.assertEqual(self.scene.read_bytes(), before)
        self.assertEqual(made["instances"], self.base["instances"])
        self.refuse("add_asset", **self.args)
        restored = self.call("revert", revision=made["revision"], snapshot=made["snapshot"])
        self.assertEqual(restored["assets"], self.base["assets"])
        self.assertEqual(self.meta.read_bytes(), meta)
        self.assertEqual(side.read_bytes(), data)

    def test_pin_includes_every_external_texture(self):
        import test_adopt_glb as model
        def tile(red):
            return model.adopt_glb.png(1, 1, bytes([red, 30, 70]))
        image = self.path.parent / "tile.png"
        image.write_bytes(tile(10))
        model.separate(self.path.parent, raw=model.quad([("image/png", tile(10))] * 3))
        doc = json.loads(self.path.read_bytes())
        doc["images"][0] = {"uri": image.name}
        self.path.write_text(json.dumps(doc))
        self.args["sha256"] = hashlib.sha256(self.path.read_bytes()).hexdigest()
        check = self.call("add_asset", **self.args, dry_run=True)
        image.write_bytes(tile(90))
        self.assertIn("changed", self.refuse("add_asset", **self.args, source_hash=check["source_hash"]))
        fresh = self.call("add_asset", **self.args, dry_run=True)
        self.assertNotEqual(check["source_hash"], fresh["source_hash"])
        self.assertEqual(self.call("add_asset", **self.args, source_hash=fresh["source_hash"])["files"], 3)

    def test_append_and_refuse_a_partial_save(self):
        original = project.write_new
        def stop(path, data):
            # The original download is a zip. Every file is written apart before one goes live.
            if bytes(data[:4]) == b"PK\x03\x04":
                stopped.append(path)
                raise OSError("Out of space")
            return original(path, data)
        before, stopped = sorted((self.root / "models").iterdir()), []
        with patch.object(project, "write_new", stop):
            self.refuse("add_asset", **self.args)
        self.assertTrue(stopped)
        self.assertEqual(sorted((self.root / "models").iterdir()), before)
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith((project.PARTIAL, project.CHANGE))], [])
        self.refuse("add_asset", **self.args, slot=23)
        self.refuse("add_asset", **dict(self.args, sha256="0"*64))
        made = self.call("add_asset", **self.args)
        self.assertEqual(made["added_slot"], len(self.base["assets"]))
        self.assertTrue((self.root / made["original"]).is_file())


class ModelTests(GameCase):
    CRATE = {"name": "Crate", "parts": [{"shape": "rounded_box", "size": [1, 1, 1], "color": "#aa7744"}]}

    def test_build_replace_read_back_and_revert(self):
        made = self.call("model", revision=self.base["revision"], models=[
            self.CRATE, {"name": "Tall one", "slot": 1, "parts": [{"shape": "cone", "size": [1, 2.5, 1]}]}])
        self.assertEqual([m["slot"] for m in made["models"]], [6, 1])
        self.assertEqual(made["models"][1]["place"], {"height": 3, "scale": 83})
        self.assertEqual(len(made["assets"]), 7)
        self.assertTrue(self.call("check")["ok"])
        self.call("model_preview", models=[self.CRATE, {**self.CRATE, "slot": 1}])
        seen = self.call("model_preview", slots=[6])
        self.assertEqual(seen["models"][0]["parts"], self.CRATE["parts"])
        old = self.call("revert", revision=made["revision"], snapshot=made["snapshot"])
        self.assertEqual(old["assets"], self.base["assets"])

    def test_one_model_with_a_fault_does_not_cost_the_others(self):
        wreath = {"name": "Wreath", "parts": [{**self.CRATE["parts"][0], "around": 32}] * 9}
        before = len(self.call("inspect")["assets"])
        made = self.call("model", revision=self.base["revision"], models=[{**self.CRATE, "name": "One"}, wreath, {**self.CRATE, "name": "Two"}])
        self.assertEqual([m["name"] for m in made["models"]], ["One", "Two"])
        self.assertEqual([m["slot"] for m in made["models"]], [before, before + 1])
        self.assertEqual(made["not_built"][0]["model"], "Wreath")
        self.assertIn("models[1]", made["not_built"][0]["why"])
        self.assertIn("This model has 288", made["not_built"][0]["why"])
        self.assertIn("2 of 3 models are built", made["message"])
        self.assertEqual(len(self.call("inspect")["assets"]), before + 2)
        # None is good: nothing is saved.
        self.call("model", revision=made["revision"], models=[wreath], error=True)
        self.assertEqual(self.call("inspect")["revision"], made["revision"])

    def test_several_models_get_one_labelled_cell_each(self):
        tall, coin = [{"name": n, "parts": [{"shape": "box", "size": s}]} for n, s in (("Tall", [1, 4, 1]), ("Coin", [.3, .3, .1]))]
        result = self.call_raw("model_preview", models=[self.CRATE, tall, coin])
        self.assertEqual(result["structuredContent"]["image"], "One cell per model in this order, 3 to a row.")
        image = base64.b64decode(result["content"][1]["data"])
        self.assertEqual(struct.unpack(">II", image[16:24]), (1212, 400))
        pixels, row = project.review.rgb(image, 1212, 400), 1212 * 3
        for i in range(3):
            left = i * 406 * 3
            self.assertEqual(pixels[100 * row + left:][:3], bytes([40 * (i + 1)] * 3))
            strips = [bytes(pixels[y * row + left:][:1200]) for y in range(366, 400)]
            self.assertTrue(any(max(s) > 200 for s in strips), "No label under the picture")
        # Each one fills its own cell, whatever its size.
        self.assertEqual([len(rows) for rows in self.drawn], [1, 1, 1])
        self.assertEqual([rows[0].split()[2] for rows in self.drawn], ["12", "12", "12"])
        self.drawn.clear()
        one = self.call_raw("model_preview", slots=[1])
        self.assertNotIn("image", one["structuredContent"])
        self.assertEqual([len(rows) for rows in self.drawn], [2])
        self.assertEqual([game_tools.columns(n) for n in range(2, 9)], [2, 3, 2, 3, 3, 4, 4])

    def test_labels_are_cut_and_never_leave_their_strip(self):
        for text in ("", "W" * 200, "\u00e9\n~"):
            strip = game_tools.lettering(SDK, text, 400)
            self.assertEqual(len(strip), 400 * 34 * 3)
            for y in range(34):  # Both margins stay dark, so nothing ran over an edge.
                row = strip[y * 1200:][:1200]
                self.assertEqual(max(row[:24] + row[-24:]), 24)

    def test_all_slots_can_be_used_and_a_full_project_asks_for_a_slot(self):
        for _ in range(9):
            made = self.call("model", revision=self.call("inspect")["revision"], models=[self.CRATE] * 2)
        self.assertEqual(len(made["assets"]), 24)
        self.assertTrue(self.patch({"op": "add", "slot": 23, "x": 1, "z": 1, "height": 1, "yaw": 0},
                                   {"op": "material", "slot": 23, "roughness": 3}))
        self.assertIn("All 24 slots are used", self.refuse("model", revision=self.call("inspect")["revision"],
                                                           models=[self.CRATE]))

    def looks(self):
        """What a player sees: the model file and the material of every placement."""
        now = project.Project(self.root)
        return {p["id"]: (now.slots[p["slot"]], now.scene.materials[p["slot"]]) for p in now.scene.instances}

    def test_an_unused_model_leaves_and_comes_back(self):
        crates = [{**self.CRATE, "name": n} for n in ("Draft", "Old", "Kept")]
        self.call("model", revision=self.base["revision"], models=crates)
        self.patch({"op": "add", "slot": 8, "x": 1, "z": 1, "height": 1, "yaw": 0, "name": "Box"},
                   {"op": "material", "slot": 8, "roughness": 2}, {"op": "material", "slot": 6, "metallic": 9})
        files, looks, rev = (self.meta.read_bytes(), self.scene.read_bytes()), self.looks(), self.call("inspect")["revision"]
        self.assertIn("1 placements still use slot 8: Box (7)", self.refuse("model_remove", revision=rev, slot=8))
        self.assertIn("0 to 8", self.refuse("model_remove", revision=rev, slot=9))
        self.refuse("model_remove", revision="0" * 64, slot=6)
        before = {p for p in self.root.rglob("*")}
        dry = self.call("model_remove", revision=rev, slot=6, dry_run=True)
        self.assertEqual(before, {p for p in self.root.rglob("*")})
        self.assertEqual((self.meta.read_bytes(), self.scene.read_bytes()), files)
        gone = self.call("model_remove", revision=rev, slot=6)
        self.assertEqual({k: dry[k] for k in ("changes", "counts", "removed", "moved")},
                         {k: gone[k] for k in ("changes", "counts", "removed", "moved")})
        self.assertIn("draft", gone["removed"])
        self.assertEqual((gone["moved"]["from"], gone["moved"]["to"], len(gone["assets"])), (8, 6, 8))
        self.assertEqual(self.looks(), looks)
        self.assertNotIn(gone["removed"], json.dumps(gone["assets"]))
        self.assertTrue(self.call("check")["ok"])
        # The last one needs no move. Then undo everything, newest first.
        end = self.call("model_remove", revision=gone["revision"], slot=7)
        self.assertEqual((len(end["undo"]), "moved" in end, len(end["assets"])), (1, False, 7))
        now = end["revision"]
        for token in end["undo"] + gone["undo"]:
            now = self.call("revert", revision=now, snapshot=token)["revision"]
            self.assertEqual(self.looks(), looks)
        self.assertEqual((self.meta.read_bytes(), self.scene.read_bytes()), files)

    def test_a_stop_during_a_removal_changes_no_picture(self):
        self.call("model", revision=self.base["revision"], models=[{**self.CRATE, "name": n} for n in ("Draft", "Kept")])
        self.patch({"op": "add", "slot": 7, "x": 1, "z": 1, "height": 1, "yaw": 0}, {"op": "material", "slot": 7, "roughness": 2})
        looks, real = self.looks(), project.commit
        for stop in (1, 2, 2):  # Before each of the three steps. The third try finds the first step done.
            left = [stop]

            def commit(*args):
                left[0] -= 1
                if not left[0]:
                    raise OSError("the power went")
                return real(*args)
            with patch.object(project, "commit", commit):
                self.call("model_remove", error=True, revision=self.call("inspect")["revision"], slot=6)
            self.assertEqual(self.looks(), looks)
            self.assertTrue(self.call("check")["ok"])
        # The placement has moved to slot 6 by now, and slot 7 is the copy that nothing uses.
        self.assertIn("still use slot 6", self.refuse("model_remove", revision=self.call("inspect")["revision"], slot=6))
        self.assertEqual(len(self.call("model_remove", revision=self.call("inspect")["revision"], slot=7)["assets"]), 7)
        self.assertEqual(self.looks(), looks)

    def test_dropping_a_manifest_field_keeps_every_other_byte(self):
        for text, key, left in (('{"a": 1, "b" : [2, "}"] , "c":3 }\n', "b", '{"a": 1 , "c":3 }\n'),
                                ('{"a": 1, "b":2, "c": {"d": 1} }', "c", '{"a": 1, "b":2 }'), ('{ "a": 1, "b": 2}', "a", '{ "b": 2}'),
                                ('{"a": "{"}', "a", "{}")):
            self.assertEqual(game_tools.drop_field(text.encode(), key).decode(), left)

    def test_useful_errors(self):
        rev = self.base["revision"]
        for part, message in (
                ({"shape": "ball", "size": [1, 1, 1]}, "Use one of box, rounded_box"),
                ({"shape": "box", "size": [1, 1]}, "size must be a list of 3 to 3"),
                ({"shape": "box"}, "Missing: size"),
                ({"shape": "box", "size": [1, 1, 1], "tube": 0.1}, "tube does not apply to a box"),
                ({"shape": "capsule", "size": [2, 1, 1]}, "Rotate it to lay it down"),
                ({"shape": "torus", "size": [1, 0.9, 1]}, "too thick"),
                ({"shape": "polygon", "size": [1, 1, 1]}, "needs points"),
                ({"shape": "polygon", "size": [1, 1, 1], "points": [[0, 0], [1, 1], [1, 0], [0, 1]]}, "crosses itself"),
                ({"shape": "sphere", "size": [1, 1, 1], "segments": 64, "around": 32}, "passes 20000 triangles")):
            with self.subTest(message):
                text = self.refuse("model", revision=rev, models=[{"name": "Bad", "parts": [part]}])
                self.assertIn(message, text)
                self.assertRegex(text, r"models\[0\]")


    def test_triangles_are_counted_before_a_shape_is_built(self):
        ball = {"shape": "sphere", "size": [1, 1, 1]}
        fits, over = {**ball, "segments": 140}, {**ball, "segments": 144}
        self.assertLessEqual(model_kit.triangles(fits), model_kit.TRIANGLES)
        self.assertEqual(model_kit.triangles(over), 20448)
        with patch.object(model_kit, "solid", side_effect=AssertionError("built")):
            for parts in ([over], [{**ball, "segments": 40, "around": 14}], [{**ball, "segments": 64}] * 6):
                with self.assertRaisesRegex(ValueError, "passes 20000 triangles"):
                    model_kit.package("Ball", parts)
            with self.assertRaisesRegex(ValueError, "At most 256 parts after mirror and around. This model has 288"):
                model_kit.package("Dots", [{"shape": "box", "size": [1, 1, 1], "around": 32}] * 9)
        # The count has to agree with what is built, for every way a shape can close or stay open.
        size = {"size": [1, 2.5, 1.5]}
        for part in ({"shape": "box"}, {"shape": "box", "top": 0}, {"shape": "box", "bevel": 0.2}, {"shape": "box", "bevel": 0.5},
                     {"shape": "rounded_box"}, {"shape": "rounded_box", "bevel": 0}, {"shape": "rounded_box", "segments": 5},
                     {"shape": "cylinder"}, {"shape": "cylinder", "bevel": 0.1}, {"shape": "cylinder", "top": 0.02, "bevel": 0.4},
                     {"shape": "cone", "segments": 7}, {"shape": "cone", "bevel": 0.1}, {"shape": "sphere", "segments": 3},
                     {"shape": "sphere", "segments": 33}, {"shape": "capsule"}, {"shape": "capsule", "size": [1, 1, 1]},
                     {"shape": "torus", "tube": 0.2}, {"shape": "torus", "tube": 0.2, "segments": 5}, {"shape": "wedge"},
                     {"shape": "polygon", "points": [[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]]},
                     {"shape": "polygon", "points": [[0, 0], [1, 0], [0, 1]], "top": 0}):
            part = {**size, **part}
            with self.subTest(part):
                self.assertEqual(model_kit.triangles(part), len(model_kit.solid(part)[0].faces))

    def altered(self, change):
        """A kit model whose own description was changed, as a file from elsewhere could be."""
        raw, _ = model_kit.package("Crate", self.CRATE["parts"])
        size = int.from_bytes(raw[12:16], "little")
        doc = json.loads(raw[20:20 + size])
        change(doc["asset"])
        text = json.dumps(doc).encode()
        text += b" " * (-len(text) % 4)
        rest = raw[20 + size:]
        return b"glTF" + struct.pack("<III", 2, 20 + len(text) + len(rest), len(text)) + b"JSON" + text + rest

    @unittest.skipUnless((SDK / "bin" / ("character" + project.EXT)).is_file(), "Build bin/character")
    def test_parts_inside_a_file_are_checked_like_a_request(self):
        ball = {"shape": "sphere", "size": [1, 1, 1]}
        model = self.root / self.base["assets"][1]["model"]
        for name, parts in (("Crate", 5), ("Crate", [5]), ("Crate", [{**ball, "segments": 65}]), ("Crate", [ball] * 49),
                            ("Crate", [{**ball, "size": [10 ** 400, 1, 1]}]), (["x"], [ball]),
                            # Within the limits of a request, and still no surface that can be built.
                            ("Crate", [{"shape": "polygon", "size": [1, 1, 1], "points": [[0, 0], [1, 1], [1, 0], [0, 1]]}])):
            with self.subTest(str(parts)[:60]):
                model.write_bytes(self.altered(lambda asset: asset.update(extras={"name": name, "parts": parts})))
                seen = self.call("model_preview", slots=[1])["models"][0]
                self.assertNotIn("parts", seen)
                self.assertIn("radius", seen)
        for change in (lambda a: a.pop("extras"), lambda a: a.update(extras=[1]), lambda a: a.update(generator="Other")):
            model.write_bytes(self.altered(change))
            self.assertIn("radius", self.call("model_preview", slots=[1])["models"][0])


def build_character(spec):
    import character
    return character.make_character(**spec)


class CastTests(GameCase):
    """The real generator, importer and size limits."""

    @staticmethod
    def every_choice():
        """Few characters that together use each word the generator accepts. Bare ones first, because a hat can hide a feature."""
        import character

        def pick(values, i):
            return values[i % len(values)]
        for kind, features in character.FEATURES.items():
            for i in range(max(map(len, features.values()))):
                yield {"kind": kind, "name": f"{kind} {i}", "features": {name: pick(values, i) for name, values in features.items()}}
            worn = {}
            for item, place in character.ACCESSORIES.items():
                if kind == "humanoid" or place not in character.HANDS:
                    worn.setdefault(place, []).append(item)
            for i in range(7):
                # Five things at most, so a humanoid leaves another place empty each time.
                yield {"kind": kind, "name": f"{kind} dressed {i}", "mood": pick(character.MOODS, i),
                       "accessories": [pick(items, i) for n, items in enumerate(worn.values()) if len(worn) < 6 or n != i % 6],
                       "colors": {pick(sorted(character.DEFAULT_COLORS[kind]), i): "#336699"},
                       "proportions": {pick(character.PROPORTIONS, i): (0.6, 1.6)[i % 2]}}

    @unittest.skipUnless((SDK / "tools/character.py").is_file() and (SDK / "browser/play/replay.mjs").is_file(),
                         "Needs the character generator and the browser game player")
    def test_every_choice_of_the_generator_survives_a_browser_export(self):
        import character
        specs = list(self.every_choice())
        self.assertEqual({a for s in specs for a in s.get("accessories", ())}, set(character.ACCESSORIES))
        for kind, features in character.FEATURES.items():
            for name, values in features.items():
                self.assertEqual({s["features"][name] for s in specs if s["kind"] == kind and "features" in s}, set(values))
        with ProcessPoolExecutor(4) as pool:
            made = dict(zip((s["name"] for s in specs), pool.map(build_character, specs)))
        played = {"steps": [{"ticks": 30}]}
        self.enterContext(patch.object(character, "make_character", lambda **spec: made[spec["name"]]))
        self.enterContext(patch.object(game_tools, "pilot", lambda sdk, project, payload, style, seed, ticks, plan: (
            plan.write_text(json.dumps(played)), game_tools.play(sdk, "replay", payload, plan, "--seed", seed))[1]))
        for group in (specs[i:i + 14] for i in range(0, len(specs), 14)):
            with self.subTest([s["name"] for s in group]):
                seen, rows = self.call("inspect"), []
                rev = seen["revision"]
                for i, spec in enumerate(group):
                    # Slot 0 is the hero. The others stand around as company.
                    slot = {"slot": i} if i < len(seen["assets"]) else {}
                    done = self.call("character", revision=rev, character=spec, **slot)
                    rev = done["revision"]
                    rows.append({"op": "add", "slot": i, "x": 30 + 3 * i, "z": 30, "height": 2, "yaw": 0})
                self.patch(*rows)
                rev = self.call("inspect")["revision"]
                made_here = self.call("export", revision=rev, target="browser")
                self.assertTrue(made_here["checked"]["replayed"])
                self.assertGreaterEqual(made_here["models"], len(group))

    @unittest.skipUnless((SDK / "tools/character.py").is_file() and (SDK / "browser/play/replay.mjs").is_file(),
                         "Needs the character generator and the browser game player")
    def test_a_cast_counts_in_the_limits_and_the_size_report(self):
        rev = self.base["revision"]
        hero = self.call("character", revision=rev, slot=0, character={"kind": "humanoid", "name": "Mira", "mood": "fierce"})
        cat = self.call("character", revision=hero["revision"], character={"kind": "quadruped", "name": "Cat"})
        self.assertEqual(hero["place"], {"height": 2, "scale": 83})
        self.patch({"op": "edit", "id": DRONE, "slot": cat["slot"]})
        self.assertTrue(self.call("check")["ok"])
        seen = self.call("model_preview", slots=[cat["slot"]])["models"][0]
        self.assertEqual({k: v["clip"] for k, v in seen["states"].items()}, {k: k for k in seen["states"]})
        self.assertEqual(len(seen["states"]), 9)
        run = {"ticks": 90, "z": -100}
        import web_export
        with patch.object(game_tools, "pilot", lambda sdk, project, payload, style, seed, ticks, plan: (
                plan.write_text(json.dumps({"steps": [run]})), game_tools.play(sdk, "replay", payload, plan))[1]):
            rev = self.call("inspect")["revision"]
            made = self.call("export", revision=rev, target="browser")
            self.assertEqual([m["slot"] for m in made["largest_models"][:2]], [0, cat["slot"]])
            self.assertEqual(made["largest_models"][0], {"slot": 0, "model": hero["model"], "bytes": hero["bytes"]})
            self.assertGreater(made["model_bytes"], hero["bytes"] + cat["bytes"])
            self.assertGreater(made["triangles"], hero["triangles"] + cat["triangles"] - 100)
            self.assertNotIn("fitted", made)
            with patch.object(web_export, "TOTAL_BYTES", 1 << 19):
                text = self.refuse("export", revision=rev, target="browser")
            self.assertRegex(text, rf"even with the smallest pictures.*slot 0 {hero['model']} \(0\.\d MiB\)")


@unittest.skipUnless((SDK / "bin" / ("character" + project.EXT)).is_file(), "Build bin/character")
class RigTests(GameCase):
    """Exercise Blood on the actual GLB revisions stored by an MCP client."""

    def setUp(self):
        from rigs import step, relay
        super().setUp()
        self.plan = step.PLAN
        self.rev = self.base["revision"]
        for slot, raw in enumerate((step.build("Copper"), relay.build())):
            path = self.root / "imports" / f"actor{slot}.glb"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(raw)
            self.rev = self.call("add_asset", revision=self.rev, slot=slot, asset="project_glb",
                                 file=path.name, sha256=hashlib.sha256(raw).hexdigest())["revision"]

    def test_inspect_retarget_pin_and_restore(self):
        answer = self.call("model_preview", slots=[1], rig={"source_slot": 0})
        self.assertIsNone(answer["rig"]["clip"])
        pairs = answer["mapping"]["pairs"]
        mapped = {p["source"]: p["target"] for p in pairs}
        self.assertEqual(mapped[2], 9)
        detail = self.call("model_preview", slots=[0], rig={"node": 2, "clip": 1, "tick": 32})["rig"]
        hip, = [n for n in detail["nodes"] if "matrix" in n]
        self.assertEqual(hip["matrix"][12:15], hip["position"])
        self.assertEqual(len(hip["palette"][0]["inverse_bind"]), 16)
        next(p for p in pairs if p["source"] == 2)["translation_scale"] = .9
        transfer = dict(source_slot=0, schema=1, clip=1, state="attack", name="Rise", pairs=pairs)
        start = self.meta.read_bytes()
        original = {p: p.read_bytes() for p in (self.root / "models").iterdir()}
        args = dict(slot=1, revision=self.rev, retarget=transfer, pose_tick=120)
        trial = self.call("animation", dry_run=True, **args)
        self.assertEqual(start, self.meta.read_bytes())
        self.assertEqual(original, {p: p.read_bytes() for p in (self.root / "models").iterdir()})
        made = self.call("animation", **args)
        self.assertEqual((trial["motion_sha256"], trial["rig"]), (made["motion_sha256"], made["rig"]))
        self.assertEqual(made["retarget"]["target_clip"], 1)
        self.refuse("animation", **args)
        pin = dict(self.plan, contacts=[dict(c, chain=[mapped[i] for i in c["chain"]]) for c in self.plan["contacts"]])
        raw = self.call_raw("animation", slot=1, revision=made["revision"], pin=pin, pose_tick=120)
        self.assertFalse(raw.get("isError"), str(raw)[:500])
        image = next(x for x in raw["content"] if x["type"] == "image")
        self.assertTrue(base64.b64decode(image["data"]).startswith(b"\x89PNG"))
        pinned = whole(self.server, raw["structuredContent"], "test")
        self.assertLess(max(c["after_max_m"] for c in pinned["pin"]["contacts"]), .001)
        saved = self.call("model_preview", slots=[1], rig={"clip": 1, "tick": 120})
        self.assertEqual(saved["rig"], pinned["rig"])
        self.assertNotEqual(saved["rig"], made["rig"])
        self.assertEqual(saved["rig"]["diagram"], made["rig"]["diagram"])
        self.assertEqual(saved["rig"]["diagram"]["outside_ids"], [])
        self.assertEqual(saved["rig"]["root_ids"], [8])
        back = self.call("revert", revision=pinned["revision"], snapshot=pinned["snapshot"])
        self.call("revert", revision=back["revision"], snapshot=made["snapshot"])
        self.assertEqual(self.meta.read_bytes(), start)
        self.assertTrue(all(p.read_bytes() == data for p, data in original.items()))

    def test_bake_head_rotation_preserving_both_feet(self):
        seen = self.call("model_preview", slots=[0], rig={"clip": 0, "tick": 30})["rig"]
        channels = seen["channels"]
        self.assertEqual(len(channels), seen["channel_count"])
        moving = self.call("model_preview", slots=[0], rig={"clip": 1})["rig"]["channels"]
        self.assertEqual(self.call("model_preview", slots=[0], rig={"clip": 1, "channel_offset": 1})["rig"]["channels"],
                         moving[1:])
        self.refuse("model_preview", slots=[0], rig={"clip": 0, "channel_offset": len(channels)})
        self.assertIn(5, {r["node"] for r in channels if r["path"] == "rotation"})
        plan = dict(schema=1, base=1, clip=0, nodes=[5], state="attack", name="Look up",
                    protect=[10, 11], start=20, end=210, blend=10)
        args = dict(slot=0, revision=self.rev, pose_tick=60)
        for change in (dict(protect=[5]), dict(nodes=[]), dict(clip=1), dict(weight=0)):
            self.refuse("animation", layer={**plan, **change}, **args)
        self.refuse("animation", pin=self.plan, layer=plan, **args)
        original = self.meta.read_bytes()
        trial = self.call("animation", dry_run=True, layer=plan, **args)
        self.assertEqual(original, self.meta.read_bytes())
        self.assertTrue(trial["layer"]["dry_run"])
        made = self.call("animation", layer=plan, **args)
        self.assertFalse(made["layer"]["dry_run"])
        self.assertEqual(trial["motion_sha256"], made["motion_sha256"])
        self.assertTrue(all(r["max_matrix_delta"] == 0 for r in made["layer"]["protected"]))
        self.assertGreater(made["layer"]["tracks"][0]["peak_deg"], 10)
        reopened = self.call("model_preview", slots=[0], rig={"clip": made["layer"]["target_clip"], "tick": 60})
        self.assertEqual(made["rig"], reopened["rig"])
        self.call("revert", snapshot=made["snapshot"], revision=made["revision"])
        self.assertEqual(original, self.meta.read_bytes())

    def test_invalid_plan_and_pose_are_atomic(self):
        for rig in ({"source_slot": 0}, {"tick": 1}, {"clip": 1, "tick": 241}, {"clip": -1}, {"node": 9999}):
            self.refuse("model_preview", slots=[0], rig=rig)
        for extra in ({"pose_tick": 90}, {"pin": self.plan, "pose_tick": 241}, {"pin": self.plan, "stride": 1},
                      {"pin": dict(self.plan, extra=0)}, {"pin": dict(self.plan, contacts=[])},
                      {"pin": self.plan, "retarget": {}}, {"retarget": {"source_slot": True}},
                      {"retarget": {"source_slot": 1, "name": "x" * 16384}}):
            self.refuse("animation", slot=0, revision=self.rev, **extra)


class CharacterTests(GameCase):
    """The generator has its own tests. This stand-in keeps its published interface."""

    def setUp(self):
        super().setUp()
        self.made = []

        def checked(kind, name="Character", mood="cheerful"):
            if kind not in ("humanoid", "blob"):
                raise ValueError("kind must be one of humanoid, blob.")
            return {"kind": kind, "name": name, "mood": mood}

        def make(**spec):
            self.made.append(spec)
            data, info = model_kit.package("Body", ModelTests.CRATE["parts"])
            return data, {"spec": checked(**spec), "bytes": len(data), "height": 1.6, "stride": 0.8}

        def bind(data, clips=None, stride=None, yaw=None):
            self.bound = clips, stride, yaw
            return data
        schema = {"type": "object", "additionalProperties": False, "required": ["kind"],
                  "properties": {"kind": {"enum": ["humanoid", "blob"]}, "name": {"type": "string"}, "mood": {"type": "string"}}}
        fake = SimpleNamespace(SCHEMA=schema, check_character=checked, make_character=make, bind_clips=bind)
        self.enterContext(patch.dict(sys.modules, character=fake))

    def test_make_dry_run_replace_and_undo(self):
        rev = self.base["revision"]
        plan = self.call("character", revision=rev, character={"kind": "blob"}, dry_run=True)
        self.assertEqual(plan["character"]["mood"], "cheerful")
        self.assertEqual((plan["revision"], self.made), (rev, []))
        # With a picture the character is built and drawn, but not saved.
        files = {p for p in self.root.rglob("*") if p.is_file()}
        shown = self.call_raw("character", revision=rev, character={"kind": "blob"}, dry_run=True, include_image=True)
        self.assertEqual([c["type"] for c in shown["content"]], ["text", "image"])
        self.assertTrue(shown["structuredContent"]["dry_run"])
        self.assertEqual(files, {p for p in self.root.rglob("*") if p.is_file()})
        self.assertEqual(self.call("inspect")["revision"], rev)
        made = self.call("character", revision=rev, slot=0, character={"kind": "humanoid", "name": "Sir Hops!"})
        self.assertRegex(made["model"], r"^models/sir-hops_[0-9a-f]{16}\.glb$")
        self.assertEqual(made["assets"][0]["model"], made["model"])
        self.assertEqual(made["place"], {"height": 4, "scale": 80})
        self.refuse("character", revision=rev, character={"kind": "blob"})
        undone = self.call("revert", revision=made["revision"], snapshot=made["snapshot"])
        self.assertEqual(undone["assets"], self.base["assets"])

    def test_descriptions_are_checked_by_the_generator(self):
        rev = self.base["revision"]
        for spec, message in (({}, "Missing: kind"), ({"kind": "blob", "hat": 1}, "Unknown: hat"),
                              ({"kind": "cat"}, "character: kind must be one of"), ([], "must be an object")):
            self.assertIn(message, self.refuse("character", revision=rev, character=spec))
        tools = {t["name"]: t["inputSchema"] for t in self.server.handle(request("tools/list"))["result"]["tools"]}
        self.assertEqual(tools["project_character"]["properties"]["character"]["properties"]["kind"], {"enum": ["humanoid", "blob"]})

    @unittest.skipUnless((SDK / "bin" / ("character" + project.EXT)).is_file(), "Build bin/character")
    def test_clips_of_an_imported_model(self):
        rev = self.base["revision"]
        made = self.call("animation", revision=rev, slot=3, clips={"attack": "Bite", "idle": ""}, own_motion=["hurt"], yaw=90)
        self.assertEqual(self.bound, ({"attack": "Bite", "idle": "", "hurt": None}, None, 90))
        self.assertIn("states", made["animation"])
        self.assertTrue(made["model"].startswith("models/drone_"))
        rev = made["revision"]
        self.assertIn("Give clips", self.refuse("animation", revision=rev, slot=3))
        self.assertIn("both", self.refuse("animation", revision=rev, slot=3, clips={"idle": "A"}, own_motion=["idle"]))
        self.assertIn("0 to 5", self.refuse("animation", revision=rev, slot=9, yaw=1))

    def test_an_sdk_without_the_generator_says_so(self):
        with patch.dict(sys.modules, character=None):
            text = self.refuse("character", revision=self.base["revision"], character={"kind": "blob"})
            self.assertIn("tools/character.py", text)
            self.assertIn("project_character", [t["name"] for t in self.server.handle(request("tools/list"))["result"]["tools"]])


def ran(status="won", ticks=1200, score=30, **extra):
    return {"status": status, "ticks": ticks, "score": score, "health": 3, "lives": 1, "collected": 3, "total": 3,
            "damage_taken": 0, "digest": "0123456789abcdef", "hurt": [], "left": [], **extra}


class PlayTests(GameCase):
    """What the tools make of runtime reports. The players themselves are replaced."""

    def playtest(self, runs, same=False, **args):
        calls = []

        def pilot(sdk, project, payload, style, seed, ticks, plan):
            calls.append((style, seed, ticks))
            plan.write_text(f'{{"steps":[{{"ticks":{1 if same else seed}}}]}}')
            self.assertTrue(payload.read_bytes().startswith(b"PXG1"))
            return runs[style]
        with patch.object(game_tools, "pilot", pilot):
            return self.call("playtest", **args), sorted(calls)

    def test_playtest_says_where_and_why_players_fail(self):
        hit = {"tick": 240, "id": DRONE, "x": 41, "z": -87, "died": False}
        report, calls = self.playtest({
            "expert": ran("playing", 2400, left=[GEM, GOAL], reason="unreachable", unreachable=[GEM]),
            "reckless": ran("lost", 600, damage_taken=3, left=[GOAL], hurt=[hit, {**hit, "x": 45, "died": True},
                                                                         {**hit, "id": 0, "died": False}])},
            styles=["expert", "reckless"], seeds=2, seed=5, seconds=20)
        self.assertEqual(calls, [("expert", 5, 2400), ("expert", 6, 2400), ("reckless", 5, 2400), ("reckless", 6, 2400)])
        self.assertFalse(report["winnable"])
        self.assertEqual(report["trouble"][0], {"placement": "Drone (5)", "hits": 4, "deaths": 2,
                                                "near": {"x": 4.5, "z": -8.7}, "first_seconds": 2.0, "styles": ["reckless"]})
        self.assertEqual(report["trouble"][1]["placement"], "fall or time limit")
        self.assertEqual(report["left"], [{"placement": "Goal (6)", "runs": 4}, {"placement": "Gem 1 (2)", "runs": 2}])
        self.assertEqual(report["unreachable"], ["Gem 1 (2)"])
        self.assertEqual(report["styles"]["expert"]["ends"], {"unreachable": 2})
        self.assertEqual((report["styles"]["expert"]["runs"], report["styles"]["expert"]["different"]), (2, 2))
        self.assertIn("no way to Gem 1 (2)", report["advice"][0])
        self.assertIn("No skilled run won", report["advice"][1])

    def test_playtest_names_only_what_no_winning_run_used(self):
        runs = {"expert": ran(unused=[GEM, GOAL]), "careful": ran(unused=[GEM]), "reckless": ran("lost", unused=[])}
        report, _ = self.playtest(runs, styles=list(runs), seeds=1)
        self.assertEqual(report["unused"], ["Gem 1 (2)"])
        self.assertEqual([w["message"] for w in report["warnings"] if w["code"] == "unused"],
                         ["No winning pilot used Gem 1 (2). Test optional routes with a recorded plan before changing the layout."])
        self.assertFalse(self.call("inspect")["playtest"]["asks_nothing"])
        report, _ = self.playtest({"expert": ran("lost", unused=[GEM])}, styles=["expert"], seeds=1)
        self.assertEqual((report["unused"], report["warnings"]), ([], []))

    def test_playtest_explains_blocked_ways_and_lost_runs(self):
        jump = {"from": HERO, "to": GEM, "across": 62, "up": 5, "covers": 41, "possible": False}
        far = "The jump from the ground to 2 is out of reach: 6.2 m across and 0.5 m up. Setting jump is 0."
        hit = {"tick": 120, "id": DRONE, "x": 1, "z": 2, "died": False}
        report, _ = self.playtest({
            "expert": ran("playing", reason="unreachable", unreachable=[GEM, GOAL], at={"x": 15, "y": 0, "z": -32}, why=[
                {"id": GEM, "because": far}, {"id": GOAL, "because": "A closed door is in the way: 3, 4."}]),
            "careful": ran("lost", hurt=[hit, {**hit, "tick": 600, "id": 0, "z": 90, "died": True}], hardest_jump=jump,
                           why=[{"id": 0, "because": far}])}, styles=["expert", "careful"], seeds=1)
        self.assertEqual(list(report)[3:9], ["warnings", "winnable", "advice", "blocked", "hardest_jump", "last_hits"])
        self.assertEqual(report["blocked"], [
            {"placement": "Gem 1 (2)", "because": far.replace("to 2", "to Gem 1 (2)"), "runs": 1},
            {"placement": "Goal (6)", "because": "A closed door is in the way: Gem 2 (3), Gem 3 (4).", "runs": 1},
            {"placement": "fall", "because": far.replace("to 2", "to Gem 1 (2)"), "runs": 1}])
        self.assertEqual(report["hardest_jump"], {"from": "Hero (1)", "to": "Gem 1 (2)", "across_m": 6.2, "up_m": 0.5,
                                                  "covers_m": 4.1, "possible": False})
        self.assertEqual(report["last_hits"], [{"placement": "fall or time limit", "style": "careful", "seed": 1,
                                                "seconds": 5.0, "at": {"x": 0.1, "z": 9.0}}])
        self.assertEqual(report["runs"][0]["stopped_at"], {"x": 1.5, "z": -3.2})

    def test_equal_runs_count_once(self):
        hit = {"tick": 9, "id": DRONE, "x": 0, "z": 0, "died": True}
        report, calls = self.playtest({"expert": ran(), "careful": ran("lost", hurt=[hit])}, same=True,
                                      styles=["expert", "careful"], seeds=6)
        self.assertEqual(len(calls), 12)
        self.assertEqual({k: report["styles"]["expert"][k] for k in ("runs", "different", "win_rate", "ends")},
                         {"runs": 6, "different": 1, "win_rate": 100, "ends": {"won": 1}})
        self.assertEqual((report["trouble"][0]["hits"], len(report["runs"])), (1, 2))

    def test_the_style_list_comes_from_the_runtime(self):
        self.assertIn("stand", project.STYLE["enum"])
        usage = game_tools.subprocess.run([PLAY, "--help"], capture_output=True)
        self.assertIn(("--style " + "|".join(project.STYLE["enum"])).encode(), usage.stdout + usage.stderr)

    def test_playtest_warns_about_games_without_a_challenge(self):
        report, calls = self.playtest(dict.fromkeys(("expert", "careful", "reckless", "idle"), ran()))
        self.assertEqual(len(calls), 8)
        self.assertTrue(report["winnable"])
        self.assertIn("reckless", report["advice"][0])
        self.assertEqual(report["warnings"], [])
        lazy = ran(warnings=[{"code": "plays_itself", "message": "Doing nothing won 5 of 5 games."}])
        report, _ = self.playtest({"stand": lazy, "expert": lazy}, styles=["stand", "expert"])
        self.assertEqual(list(report)[3], "warnings")
        self.assertEqual(report["warnings"], [{"code": "plays_itself", "message": "Doing nothing won 5 of 5 games."}])
        self.assertTrue(self.call("inspect")["playtest"]["asks_nothing"])
        for code, flag in (("stand_and_attack", True), ("stopped_early", False), ("not_played", False)):
            run = ran(warnings=[{"code": code, "message": code}])
            self.playtest({"expert": run}, styles=["expert"], seeds=1)
            self.assertIs(self.call("inspect")["playtest"]["asks_nothing"], flag)
        # Reports of an older runtime have no lists. They still count.
        old = {k: v for k, v in ran().items() if k not in ("hurt", "left")}
        self.assertEqual(self.playtest({"expert": old}, styles=["expert"])[0]["trouble"], [])

    def test_unplayable_games_name_the_problem_before_any_run(self):
        made = self.patch({"op": "component", "id": HERO, "role": "scenery"})
        for name, args in (("playtest", {}), ("replay", {"pilot": "expert"}),
                           ("export", {"revision": made["revision"], "target": "browser"})):
            self.assertRegex(self.refuse(name, **args), "(?i)player")
        self.assertEqual(self.call("check")["issues"][0]["code"], "no_player")

    def test_proposed_operations_stay_private(self):
        before = self.scene.read_bytes()
        found = self.call("check", operations=[{"op": "component_remove", "id": GOAL}])
        self.assertFalse(found["ok"])
        self.assertTrue(found["proposed"])
        report, _ = self.playtest({"expert": ran()}, styles=["expert"],
                                  operations=[{"op": "component", "id": GEM, "value": 77}])
        self.assertTrue(report["proposed"])
        self.assertEqual(self.scene.read_bytes(), before)

    def test_a_scene_that_is_too_much_for_the_test_player_is_not_tried_again(self):
        for early in ({"reason": "stopped_early"}, {"warnings": [{"code": "stopped_early", "message": "Words that may change."}]}):
            runs = {"expert": ran("playing", 900, **early), "idle": ran("lost", 300)}
            report, calls = self.playtest(runs, styles=["expert", "idle"], seeds=3)
            self.assertEqual([c[:2] for c in calls], [("expert", 1), ("idle", 1), ("idle", 2), ("idle", 3)])
            said = [w["message"] for w in report["warnings"] if w["code"] == "stopped_early"]
            self.assertEqual(len(said), 1)
            self.assertIn("stopped early (expert). The other seeds were skipped there.", said[0])
            self.assertIn("do not show whether the game can be won", said[0])
            self.assertEqual((report["styles"]["expert"]["runs"], report["styles"]["idle"]["runs"]), (1, 3))
        self.assertFalse(report["winnable"])
        # It is no sign of a level that nobody can win.
        report, _ = self.playtest({"expert": ran("playing", 900, reason="stopped_early")}, styles=["expert"], seeds=1)
        self.assertFalse([a for a in report["advice"] if "No skilled run won" in a])
        self.assertNotIn("skipped", report["warnings"][0]["message"])
        # Other endings are tried with every seed, as before.
        report, calls = self.playtest({"expert": ran("playing", 900, reason="timeout")}, styles=["expert"], seeds=3)
        self.assertEqual(len(calls), 3)
        self.assertIn("No skilled run won. They ended with timeout.", report["advice"][-1])

    def replay(self, hosts, *, trace=(), error=False, **args):
        """hosts maps a host to the digest it reports per moment."""
        seen, real = [], game_tools.play

        def play(sdk, command, *rest, **_):
            if command in ("check", "pack"):
                return real(sdk, command, *rest)
            seen.append((command, rest))
            return {**ran(ticks=480), "trace": [{"tick": t, "digest": d} for t, d in trace]}

        def frames(host):
            def draw(sdk, candidate, payload, plan, seed, moments, size, folder, *, player=None):
                seen.append((host, json.loads(plan.read_text()), moments, size))
                black = project.review.pack(*size, bytes(size[0] * size[1] * 3))
                return [({"at": m, "tick": min(int(m), 480) if m.isdigit() else {"title": 0, "end": 480}[m],
                          "status": "playing", "score": 0, "digest": hosts[host].get(m, "0" * 16)}, black) for m in moments]
            return draw
        with patch.object(game_tools, "play", play), patch.object(game_tools, "native_frames", frames("native")), \
                patch.object(game_tools, "browser_frames", frames("browser")):
            result = self.server.handle(tool("replay", project="test", **args))["result"]
        self.assertEqual(result.get("isError", False), error, result["content"][0])
        return result, seen

    PLAN = {"steps": [{"ticks": 480, "x": 100, "z": -100}]}

    def test_player_choice_requires_a_desktop_picture(self):
        for args in (dict(host="browser"), dict(viewport="phone"), dict(include_image=False)):
            self.assertIn("desktop pictures", self.refuse("replay", native_player="blood", plan=self.PLAN, **args))
        with tempfile.TemporaryDirectory() as folder:
            sdk = Path(folder)
            self.assertEqual(game_tools.replay_player(sdk), "c")
            with self.assertRaisesRegex(ValueError, "Missing or non-executable"):
                game_tools.native_frames(sdk, None, None, None, 1, [], (), None, player="blood")
            self.assertEqual(game_tools.replay_player(sdk, "blood"), "blood")

    def test_replay_compares_every_frame_with_the_other_players(self):
        same = {"120": "a" * 16, "240": "b" * 16, "end": "0123456789abcdef"}
        args = dict(plan=self.PLAN, host="both", moments=["title", "120", "240", "end"],
                    trace=[(0, "0" * 16), (120, "a" * 16), (240, "b" * 16)])
        result, seen = self.replay({"native": same, "browser": same}, **args)
        data = result["structuredContent"]
        self.assertTrue(data["digests_match"])
        self.assertEqual([(f["host"], f["at"]) for f in data["frames"]][:3],
                         [("native", "title"), ("browser", "title"), ("native", "120")])
        self.assertIn("2 to a row", data["image"])
        self.assertEqual(seen[-1][1][-2:], ("--trace", 120))
        # One wrong digest, in either player or in both, must never pass.
        for hosts in ({"native": same, "browser": {**same, "240": "c" * 16}},
                      {"native": {**same, "240": "c" * 16}, "browser": {**same, "240": "c" * 16}}):
            data = self.replay(hosts, **args)[0]["structuredContent"]
            self.assertFalse(data["digests_match"])
            self.assertEqual([m["at"] for m in data["mismatches"]], ["240"])
            self.assertEqual(data["mismatches"][0]["digests"]["bin/play"], "b" * 16)
            self.assertIn("fault in the SDK build", data["warning"])

    def test_moments_that_do_not_fit_are_named_and_the_others_shown(self):
        same = {str(i * 60): "a" * 16 for i in range(8)}
        moments, trace = [str(i * 60) for i in range(8)], [(i * 60, "a" * 16) for i in range(8)]
        data = self.replay({"native": same, "browser": same}, plan=self.PLAN, host="both", moments=moments, trace=trace)[0]["structuredContent"]
        self.assertTrue(data["digests_match"])
        self.assertEqual([f["at"] for f in data["frames"][::2]], moments[:6])
        self.assertEqual(data["left_out"]["moments"], moments[6:])
        self.assertIn("6 moments", data["left_out"]["why"])
        data = self.replay({"native": same}, plan=self.PLAN, moments=moments, trace=trace)[0]["structuredContent"]
        self.assertEqual((len(data["frames"]), "left_out" in data), (8, False))

    def test_a_title_picture_alone_is_compared_too(self):
        for trace, fine in (([(0, "0" * 16)], True), ([(0, "1" * 16)], False), ([], False)):
            data = self.replay({"native": {}}, plan=self.PLAN, moments=["title"], trace=trace)[0]["structuredContent"]
            self.assertEqual(data["digests_match"], fine)
        # The real runtime starts its trace with the state before the first tick.
        data = self.call("replay", plan=self.PLAN, include_image=False)
        with tempfile.TemporaryDirectory() as tmp:
            payload, _ = game_tools.pack(SDK, project.Project(self.root), Path(tmp))
            (Path(tmp) / "plan.json").write_text(json.dumps(self.PLAN))
            trace = game_tools.play(SDK, "replay", payload, Path(tmp) / "plan.json", "--trace", 240)["trace"]
        self.assertEqual([row["tick"] for row in trace][:2], [0, 240])
        self.assertIn(data["digest"], [row["digest"] for row in trace])

    def test_replay_options(self):
        full = {"native": {"60": "a" * 16}}
        result, seen = self.replay(full, plan=self.PLAN, moments=["060"], trace=[(60, "a" * 16)])
        image = base64.b64decode(result["content"][1]["data"])
        self.assertEqual(struct.unpack(">II", image[16:24]), (960, 540))
        self.assertEqual(seen[1][1], {"steps": self.PLAN["steps"]})
        result, seen = self.replay(full, plan={**self.PLAN, "status": "lost", "min_score": 99}, include_image=False,
                                   include_plan=True)
        self.assertEqual([s[0] for s in seen], ["replay"])
        self.assertFalse(result["structuredContent"]["as_planned"])
        self.assertEqual(result["structuredContent"]["plan"], {"steps": self.PLAN["steps"]})
        self.assertEqual(len(result["content"]), 1)
        for args, message in (({}, "either a plan"), ({"plan": self.PLAN, "pilot": "idle"}, "either a plan"),
                              ({"plan": {"steps": [{"ticks": 72000}] * 2}}, "72000"),
                              ({"plan": self.PLAN, "moments": ["start"]}, 'Invalid moments[0]. Use "title"'),
                              ({"plan": self.PLAN, "moments": [30]}, 'Write it as text, "30".')):
            result, _ = self.replay(full, error=True, **args)
            self.assertIn(message, result["content"][0]["text"])

    def test_replay_size_and_quality_are_checked_before_anything_runs(self):
        full = {"native": {"60": "a" * 16}}
        for args, message in ((dict(size="1920x1080"), "name 1 to 4 moments"),
                              (dict(size="700x450", moments=["60"]), "800x450 to 2560x1440"),
                              (dict(size="3840x2160", moments=["60"]), "800x450 to 2560x1440"),
                              (dict(size="1921x1080", moments=["60"]), "even numbers"),
                              (dict(size="1920x1080", moments=["60"], viewport="phone"), "size of its own"),
                              (dict(size="1920x1080", moments=["60"], include_image=False), "are for pictures"),
                              (dict(quality="low", host="browser"), "desktop player")):
            result, seen = self.replay(full, error=True, plan=self.PLAN, **args)
            self.assertIn(message, result["content"][0]["text"])
            self.assertEqual(seen, [])

    def test_stick_is_opt_in_and_replays_the_returned_controls(self):
        aim = {"turn": 3021, "tilt": -17, "jump": True, "action": True, "dash": True}
        plan = {"steps": [{"ticks": 65}, {"ticks": 5, "x": -95, "z": -33, **aim},
                          {"ticks": 5, "x": 18, "z": 99}]}
        args = dict(include_image=False, include_plan=True, seed=17)
        raw = self.call("replay", plan=plan, **args)
        self.assertNotIn("stick", raw)
        self.assertEqual(raw["plan"], plan)
        self.assertEqual(self.call("replay", plan=plan, stick=False, **args)["digest"], raw["digest"])
        seen = self.call("replay", plan={**plan, "min_score": 9999, "status": "won"}, stick=True,
                         inspect={"from": 66, "compare": plan}, **args)
        self.assertFalse(seen["as_planned"])
        self.assertEqual(seen["stick"], {"changed_steps": 2, "first_changes": [
            {"level": 1, "step": 1, "tick": 66, "before": {"x": -95, "z": -33}, "after": {"x": -94, "z": -33}}]})
        self.assertEqual(seen["plan"]["steps"][1:], [{"ticks": 5, "x": -94, "z": -33, **aim},
                                                     {"ticks": 5, "x": 18, "z": 98}])
        self.assertEqual(seen["inspect"]["comparison"]["first_input"]["tick"], 66)
        self.assertEqual(seen["inspect"]["digest"], seen["digest"])
        self.assertNotEqual(raw["digest"], seen["digest"])
        self.assertEqual(self.call("replay", plan=seen["plan"], **args)["digest"], seen["digest"])
        twice = self.call("replay", plan=seen["plan"], stick=True, **args)
        self.assertEqual(twice["plan"], seen["plan"])
        self.assertEqual(twice["stick"], {"changed_steps": 0, "first_changes": []})
        self.refuse("replay", plan=plan, stick=1)
        self.refuse("replay", plan={"steps": [{"ticks": 1, "tilt": 4}]}, stick=True)
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    def test_spotlight_reports_stay_small_and_match_the_selected_light(self):
        report = dict(id=4, status="active", size=512, depthBytes=1048576, draws=4)
        def review(**changes):
            game_tools.check_shadow_lamp(dict(shadow_lamp=report | changes), 4)
        review()
        review(status="inactive", reason="Lamp hidden", draws=0)
        review(status="unsupported", reason="No map", size=0, depthBytes=0, draws=0)
        for changes in (dict(id=5), dict(status="ready"), dict(size=1024), dict(draws=False), dict(depthBytes=0),
                        dict(raw=[]), dict(status="inactive"), dict(status="unsupported", reason="x"*241, draws=0)):
            with self.assertRaises(ValueError):
                review(**changes)

    def test_spotlight_needs_a_visible_cone_before_rendering(self):
        params = dict(plan=dict(steps=[dict(ticks=20)]), host="browser", moments=["20"], shadow_lamp=GEM)
        for value in (0, True, -1, 2147483647, "2", GEM):
            self.refuse("replay", **(params | dict(shadow_lamp=value)))
        self.patch(dict(op="lamp", id=GEM))
        self.assertIn("cone", self.refuse("replay", **params))
        self.patch(dict(op="lamp", id=GEM, cone=42))
        self.refuse("replay", **params, include_image=False)
        self.refuse("replay", **(params | dict(host="native", shadow_lamp=9999)))
        self.patch(dict(op="component", id=GEM, flags=["template"]))
        self.assertIn("template", self.refuse("replay", **params))

    def test_pick_requires_a_bounded_browser_pixel_before_rendering(self):
        args = dict(host="browser", moments=["20"], plan={"steps": [{"ticks": 20}]}, pick=[5, 2])
        for opts in (dict(host="native"), dict(include_image=False), dict(pick=[0]), dict(pick=[0, 0, -1]),
                     dict(pick=[0, 540]), dict(pick=[960, 0]), dict(pick=[390, 0], viewport="phone"),
                     dict(pick=[False, 0]), dict(pick=[3, 2, 2147483647]), dict(pick=[1, 0, 3, 4]),
                     dict(moments=["10"] * 5), dict(moments=["1-card"]), dict(moments=["2-10"])):
            self.refuse("replay", **(args | opts))
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    def test_pick_checks_tick_position_depth_and_explains_occlusion(self):
        hit = dict(kind="object", id=12, source=12, depth=.2)
        target = dict(id=17, status="occluded", depth=.6)
        chosen = dict(x=8, y=3, width=960, height=540, tick=61, backend="webgpu",
                      supported=True, hit=hit, target=target, occluder=hit.copy())
        def review(data, pixel=(8, 3, 17), sun=None):
            row = dict(tick=61, renderer=dict(backend="webgpu"), pick=data)
            game_tools.check_pick(row, pixel, (960, 540), [dict(id=12, name="Shed"), dict(id=17, name="Gate")], sun)
        for change in (dict(tick=62), dict(width=800), dict(x=9), dict(backend="webgl2"), dict(supported=1),
                       dict(hit=hit | dict(depth=float("nan"))), dict(hit=hit | dict(id=-1)), dict(occluder=None),
                       dict(target=target | dict(id=21)), dict(target=target | dict(status="visible")),
                       dict(target=target | dict(depth=True)), dict(reason="unexpected")):
            with self.assertRaises(ValueError):
                review(chosen | change)
        # A visible solid and a panel on top of it are independent.
        panel = dict(id="health", left=8, top=3, right=60, bottom=40)
        for bad in ([panel, panel], [panel | dict(id="untrusted")], [panel | dict(top=True)], "health",
                    [panel | dict(left=9)], [panel | dict(bottom=3)], [panel | dict(right=961)],
                    [panel | dict(top=-1)], [panel | dict(text="not a field")], [None]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                review(chosen | dict(panels=bad))
        review(chosen | dict(hit=hit.copy(), occluder=hit.copy(), target=target.copy(), panels=[panel]))
        unsupported = chosen | dict(supported=False, reason="No pick attachment", hit=None, target=None, occluder=None)
        review(unsupported)
        with self.assertRaises(ValueError):
            review(unsupported | dict(reason=""))
        # Landscapes and gameplay actors use separate ID spaces.
        scenery = dict(kind="scenery", id=17, source=17, depth=.2)
        review(chosen | dict(hit=scenery, occluder=scenery.copy(), target=target.copy()))
        part = dict(supported=True, size=1024, texelMetres=.08, x=710, y=320, receiverDepth=.54,
                    visibility=.65, strength=.7, caster=dict(kind="object", id=17, source=17, depth=.41))
        for change in (dict(x=1024), dict(size=2048), dict(strength=True), dict(visibility=float("nan")),
                       dict(caster=hit | dict(kind="sky")), dict(texelMetres=0)):
            with self.assertRaises(ValueError):
                review(chosen | dict(shadow=part | change), sun="low")
        import copy
        sky = copy.deepcopy(chosen) | dict(shadow=part)
        review(sky, sun="low")
        self.assertEqual(sky["shadow"]["caster"]["name"], "Gate")
        review(chosen)
        self.assertEqual(chosen["target"]["name"], "Gate")
        self.assertEqual(chosen["occluder"]["name"], "Shed")

    def test_visibility_requires_a_stream_and_webgpu_is_explicit(self):
        args = dict(host="browser", moments=["20"], plan={"steps": [{"ticks": 20}]})
        for options in (dict(visibility=0), dict(visibility=True), dict(visibility=-1), dict(visibility=2147483647),
                        dict(gpu_cull=True), dict(gpu_cull=True, backend="webgpu")):
            self.refuse("replay", **args, **options)
        for target in ("native", "browser"):
            self.refuse("export", target=target, revision=self.base["revision"], backend="webgpu", gpu_cull=True)
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    def test_visibility_is_bound_to_one_tick_and_placement(self):
        row = dict(tick=30, visibility=dict(mode="gpu", tick=30, candidates=2, submitted=1, culled=1,
                  triangles=400, trianglesCulled=100, ids=[11], culledIds=[12], target=dict(id=12, status="culled")))
        game_tools.check_visibility(row, 12)
        with self.assertRaises(ValueError):
            game_tools.check_visibility(row, 11)
        for change in (dict(tick=31), dict(ids=list(range(1, 26))), dict(culled=0), dict(triangles=-1)):
            with self.assertRaises(ValueError):
                game_tools.check_visibility(dict(row, visibility=row["visibility"] | change), 12)

    def test_visibility_identifies_the_authored_rule_that_removed_a_world_target(self):
        game = game_scene.Game()
        game.rules = [dict(action="remove_scenery", object=2000048, value=2080)]
        game.rule_ids = [88]
        def query(**detail):
            target = dict(id=2000048, status="outside-candidates", instances=[], removed=detail)
            row = dict(tick=33, visibility=dict(mode="blood", tick=33, candidates=0, submitted=0, culled=0,
                       triangles=0, trianglesCulled=0, ids=[], culledIds=[], target=target))
            game_tools.check_visibility(row, 2000048, game)
            return detail
        self.assertEqual(query(rule=0, square=[0, 0])["rule_id"], 88)
        for index, at in [(1, [0, 0]), (0, [1, 0]), (False, [0, 0]), (0, [64, -1]), (0, [False, False])]:
            with self.assertRaises(ValueError):
                query(rule=index, square=at)

    def test_visibility_checks_both_shadow_tiles_and_cached_frames(self):
        tile = dict(submitted=1, culled=2, triangles=101, trianglesCulled=300)
        atlas = dict(mode="gpu", tick=14, candidates=3, cached=False, near=tile, far=tile)
        row = dict(tick=14, visibility=dict(mode="gpu", tick=14, candidates=0, submitted=0, culled=0,
                   triangles=0, trianglesCulled=0, ids=[], culledIds=[], shadows=atlas))
        game_tools.check_visibility(row, 0)
        # Backward seeks can legitimately reuse a map lit by the same matrices.
        row["visibility"]["shadows"] = atlas | dict(tick=25, cached=True)
        game_tools.check_visibility(row, 0)
        for change in (dict(cached=0), dict(tick=11), dict(near=None), dict(far=tile | dict(culled=0)),
                       dict(near=tile | dict(triangles=5)), dict(far=tile | dict(submitted=True))):
            row["visibility"]["shadows"] = atlas | change
            with self.assertRaises(ValueError):
                game_tools.check_visibility(row, 0)

    def test_motion_needs_one_reachable_browser_tick_and_has_a_frame_budget(self):
        args = dict(host="browser", moments=["60"], motion=15, plan={"steps": [{"ticks": 60}]})
        for override in (dict(host="native"), dict(include_image=False), dict(moments=["title"]),
                         dict(moments=["60", "62"]), dict(moments=["61"]), dict(moments=["29"]),
                         dict(motion=0), dict(motion=241), dict(motion=True), dict(gpu_effects=True)):
            self.refuse("replay", **(args | override))
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    def test_stick_accepts_a_pilot_and_counts_changes_by_level(self):
        args = dict(include_image=False, seed=3, stick=True)
        recorded = self.call("replay", pilot="expert", include_plan=True, seconds=10, **args)
        self.assertEqual(recorded["pilot"], "expert")
        replayed = self.call("replay", plan=recorded["plan"], include_image=False, seed=3)
        self.assertEqual(replayed["digest"], recorded["digest"])
        self.call("level", revision=self.base["revision"], action="copy", name="Green hill", level=1)
        first = {"steps": [{"ticks": 7, "x": 100, "z": 47}]}
        second = {"steps": [{"ticks": 3}, *first["steps"], *first["steps"]]}
        seen = self.call("replay", plan={"levels": [first, second]}, **args)
        self.assertNotIn("plan", seen)
        self.assertEqual(seen["stick"]["changed_steps"], 3)
        self.assertEqual([(row["level"], row["tick"], row["after"]) for row in seen["stick"]["first_changes"]],
                         [(1, 1, {"x": 90, "z": 43}), (2, 4, {"x": 90, "z": 43})])
        alone = self.call("replay", level=2, plan=second, **args)
        self.assertEqual(alone["stick"]["first_changes"], seen["stick"]["first_changes"][1:])

    @unittest.skipUnless((SDK / "bin" / ("parallax" + project.EXT)).is_file(), "make bin/parallax to test native audio")
    def test_thunder_in_recorded_audio_matches_the_inspection_tick(self):
        args = dict(revision=self.base["revision"], plan={"steps": [{"ticks": 144}]}, seed=33,
                    operations=[dict(op="rules_clear"),
                                dict(op="rule", index=0, event="start", action="flash"),
                                dict(op="rule", index=1, event="time", count=4, action="flash")])
        result = self.call_raw("replay", **args, inspect={"from": 25, "count": 1},
                               audio={"from": 0, "ticks": 144, "cue": "thunder"})
        self.assertEqual([e["type"] for e in result["content"]], ["text", "audio"], result["content"][0])
        entry, sound = result["structuredContent"], result["content"][1]
        self.assertTrue(entry["inspect"]["rows"][0]["story_light"]["thunder"])
        self.assertEqual(entry["audio"]["digest"], entry["inspect"]["digest"])
        self.assertGreater(entry["audio"]["peak_pcm"], 0)
        self.assertEqual([e["tick"] for e in entry["audio"]["events"]], [25])
        self.assertEqual(hashlib.sha256(base64.b64decode(sound["data"], validate=True)).hexdigest(), entry["audio"]["sha256"])

    @unittest.skipUnless((SDK / "bin" / ("parallax" + project.EXT)).is_file(), "make bin/parallax to test native audio")
    def test_replay_offers_wav_and_tick_evidence_without_an_audio_device(self):
        args = dict(revision=self.base["revision"], plan={"steps": [{"ticks": 120}]}, seed=33,
                    operations=[dict(op="edit", id=5, name="Thorns", x=0, z=8),
                                dict(op="component", id=5, role="hazard", motion="still", value=1, lift=0)])
        with patch.dict(os.environ, SDL_VIDEODRIVER="invalid", SDL_AUDIODRIVER="invalid"):
            result = self.call_raw("replay", **args, inspect={"from": 1}, audio={"from": 0, "ticks": 30, "cue": "hit"})
            self.assertEqual([e["type"] for e in result["content"]], ["text", "audio"], result["content"][0])
            entry, sound = result["structuredContent"], result["content"][1]
            self.assertTrue(entry["proposed"])
            self.assertEqual(entry["audio"]["digest"], entry["inspect"]["digest"])
            self.assertEqual(sound["mimeType"], "audio/wav")
            wav = base64.b64decode(sound["data"], validate=True)
            self.assertEqual(wav[:4], b"RIFF")
            self.assertEqual(hashlib.sha256(wav).hexdigest(), entry["audio"]["sha256"])
            hit = entry["audio"]["events"][0]
            self.assertEqual((hit["name"], hit["tick"], hit["id"]), ("Thorns", 1, 5))
            self.assertGreater(entry["audio"]["peak_pcm"], 0)
            for bad in ({"cue": "music"}, {"ticks": 361}, {"from": 121}, {"folder": "/"}):
                self.refuse("replay", **args, audio=bad)
            self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    def test_show_is_pinned_idempotent_and_protects_a_newer_invitation(self):
        rev = self.base["revision"]
        original = (self.meta.read_bytes(), self.scene.read_bytes())
        args = dict(revision=rev, tick=5, seed=4, plan={"steps": [{"ticks": 20, "x": 10}]})
        result = self.call("show", **args)
        self.assertFalse(result["repeated"] or result["dismissed"])
        file = self.root / ".parallax-review.json"
        stored = file.read_bytes()
        token = result["token"]
        self.assertEqual(hashlib.sha256(stored).hexdigest(), token)
        self.assertEqual(self.call("inspect")["agent_review"], {"token": token, "dismissed": False})
        self.assertEqual(json.loads(stored)["tick"], 5)
        (self.root / ".parallax-dismissed").write_text(token)
        repeated = self.call("show", **args)
        self.assertTrue(repeated["repeated"] and repeated["dismissed"])
        self.assertEqual(file.read_bytes(), stored)
        next_args = dict(args, tick=0)
        self.assertIn("replace", self.refuse("show", **next_args))
        conflict = self.call_raw("show", **next_args)["structuredContent"]
        self.assertEqual((conflict["error"], conflict["agent_review"]["token"]), ("invitation_changed", token))
        self.assertIn("digest", self.refuse("show", **next_args, replace=token, digest="0"*16))
        new = self.call("show", **next_args, replace=token)
        self.assertFalse(new["dismissed"])
        self.assertNotEqual(new["token"], token)
        self.assertIn("replace", self.refuse("show", **args))
        for changes in [{"operations": []}, {"plan": {"file": "path"}}, {"tick": 21}, {"revision": "0"*64}]:
            self.refuse("show", **{**args, **changes}, replace=new["token"])
        self.assertEqual(self.call("inspect")["revision"], rev)
        self.assertEqual(original, (self.meta.read_bytes(), self.scene.read_bytes()))

    def test_show_refuses_linked_slots_and_write_failure_leaves_the_old_moment(self):
        args = dict(revision=self.base["revision"], tick=1, plan={"steps": [{"ticks": 10}]})
        file = self.root / ".parallax-review.json"
        file.symlink_to(self.meta)
        self.assertIn("error", self.call("inspect")["agent_review"])
        self.refuse("show", **args)
        self.assertTrue(file.is_symlink())
        file.unlink()
        first = self.call("show", **args)
        replace = os.replace
        def fail(source, dest):
            if dest == file:
                raise OSError(5, "Interrupted")
            return replace(source, dest)
        with patch.object(os, "replace", side_effect=fail):
            self.refuse("show", **dict(args, tick=2), replace=first["token"])
        self.assertEqual(first["token"], self.call("inspect")["agent_review"]["token"])

    def test_particle_bursts_name_anchors_and_report_the_budget_without_editing(self):
        seen = self.call("inspect")
        rev, index = seen["revision"], len(seen["game"]["rules"])
        ops = [dict(op="rule", index=index+i, event="start", action="particle_burst", value=preset)
               for i, preset in enumerate(("sparks_small", "dust", "water_splash_large", "sparks"))]
        for fields in (dict(object=997), dict(action="score"), dict(value=9), dict(value="steam")):
            self.refuse("patch", revision=rev, operations=[{**ops[0], **fields}])
        report = self.call("replay", revision=rev, operations=ops, plan={"steps": [{"ticks": 25, "x": 100}]},
                           include_image=False, inspect={"from": 1, "count": 4})
        rows = report["inspect"]["rows"]
        emitted = rows[0]["particle_bursts"]
        self.assertEqual((emitted["added"], emitted["dropped"]), (3, 1))
        self.assertEqual([b["preset"] for b in emitted["active"]], [r["value"] for r in ops[:3]])
        self.assertEqual(rows[-1]["particle_bursts"]["active"], emitted["active"])
        self.assertEqual(rows[0]["player"]["id"], emitted["active"][0]["object_id"])
        self.assertEqual(self.call("inspect")["revision"], rev)
        saved = self.call("patch", revision=rev, operations=ops)
        self.assertEqual(self.call("inspect")["game"]["rules"][-1]["value"], "sparks")
        self.call("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        self.assertEqual(self.call("inspect")["game"]["rules"], seen["game"]["rules"])

    def test_walking_earns_alternating_footsteps_after_resume_and_undo(self):
        rev = self.base["revision"]
        rules = [dict(op="rules_clear"), dict(op="game", speed=60, accel=100),
                 dict(op="rule", index=0, event="footstep", count=1, action="add_a", value=1),
                 dict(op="rule", index=1, event="footstep", count=2, action="add_b", value=1)]
        args = dict(plan=dict(steps=[dict(ticks=20), dict(ticks=48, x=100)]), include_image=False)
        for fields in (dict(count=3), dict(subject=9999)):
            self.refuse("patch", revision=rev, operations=rules + [dict(op="rule", index=1, **fields)])
        seen = self.call("replay", revision=rev, operations=rules, inspect={"from": 20}, **args)
        self.assertEqual(seen["inspect"]["rows"][0]["inventory"], [0, 0, 0, 0])
        self.assertEqual(self.call("inspect")["revision"], rev)
        saved = self.patch(*rules)
        run = self.call("replay", revision=saved["revision"], inspect={"from": 68, "resume_at": 30}, **args)
        self.assertTrue(run["inspect"]["comparison"]["same_state"])
        self.assertEqual(seen["digest"], run["digest"])
        left, right, _, _ = run["inspect"]["rows"][0]["inventory"]
        self.assertGreaterEqual(right, 1)
        self.assertIn(left-right, (0, 1))
        step = self.call("replay", revision=saved["revision"], inspect={"from": 32, "count": 5}, **args)
        contacts = [r for r in step["inspect"]["rows"] if "footstep" in r]
        self.assertEqual([r["footstep"] for r in contacts], [dict(side="left", surface_id=0)])
        self.assertEqual(contacts[0]["actions"][0]["event"], "footstep")
        self.call("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        restored = self.call("inspect")["game"]
        self.assertEqual(restored["rules"], self.base["game"]["rules"])
        self.assertEqual(restored["settings"], self.base["game"]["settings"])
        zone = self.patch(*rules, dict(op="component", id=DRONE, role="zone"),
                          dict(op="rule", index=1, subject=DRONE))
        self.assertIn("still uses removed placement", self.refuse("patch", revision=zone["revision"],
            operations=[dict(op="remove", id=DRONE)]))
        changed = self.patch(dict(op="rule", index=1, event="time"))
        self.assertEqual(changed["game"]["rules"][1].get("subject", 0), 0)

    def test_landing_speed_filter_and_airborne_resume(self):
        rev = self.base["revision"]
        ops = [dict(op="game", jump=20, gravity=250), dict(op="rules_clear"),
               dict(op="rule", index=0, event="landing", count=85, action="add_a", value=1),
               dict(op="rule", index=1, event="landing", count=125, action="add_b", value=1)]
        for fields in (dict(count=401), dict(subject=100000)):
            self.refuse("patch", revision=rev, operations=ops + [dict(op="rule", index=1, **fields)])
        saved = self.patch(*ops)
        report = self.call("replay", plan={"steps": [dict(ticks=1), dict(ticks=118, jump=True)]},
                           inspect={"from": 95, "count": 8, "resume_at": 62}, include_image=False)
        self.assertTrue(report["inspect"]["comparison"]["same_state"])
        hit, = [row for row in report["inspect"]["rows"] if "landing" in row]
        self.assertIn(hit["landing"]["speed_tenths"], (100, 102))
        self.assertEqual(hit["landing"]["surface_id"], 0)
        self.assertEqual(hit["inventory"], [1, 0, 0, 0])
        self.assertEqual(hit["actions"][0]["event"], "landing")
        self.call("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        self.assertEqual(self.call("inspect")["game"]["rules"], self.base["game"]["rules"])

    def test_inventory_debits_and_zone_references_survive_inspection_and_undo(self):
        rev = self.base["revision"]
        rules = [dict(op="rules_clear"), dict(op="text", index=37, value="Cogs"),
                 dict(op="rule", index=0, event="start", action="add_a", value=2),
                 dict(op="rule", index=1, event="spend_a", action="add_b"),
                 dict(op="rule", index=2, event="has_b", action="add_c")]
        args = dict(revision=rev, plan=dict(steps=[dict(ticks=25)]), include_image=False)
        seen = self.call("replay", operations=rules, inspect={"from": 1, "count": 3}, **args)
        first, _, last = seen["inspect"]["rows"]
        self.assertEqual(first["inventory"], [1, 1, 1, 0])
        self.assertEqual(first["changes"]["item_b"], {"before": 0, "after": 1})
        self.assertEqual(first["inventory"], last["inventory"])
        self.assertEqual(self.call("inspect")["revision"], rev)
        for fields in (dict(count=0), dict(count=10000), dict(subject=9999)):
            self.refuse("patch", revision=rev, operations=rules + [dict(op="rule", index=1, **fields)])
        saved = self.patch(*rules, dict(op="component", id=DRONE, role="zone"),
                           dict(op="rule", index=1, subject=DRONE))
        self.assertIn("still uses removed placement", self.refuse("patch", revision=saved["revision"],
            operations=[dict(op="remove", id=DRONE)]))
        self.call("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        self.assertNotIn("item_a", [t["name"] for t in self.call("inspect")["game"]["texts"]])

    def test_guide_names_a_pending_target_without_changing_play(self):
        args = dict(plan=dict(steps=[dict(ticks=2)]), include_image=False)
        bare = self.call("replay", **args)
        seen = self.call("replay", **args, inspect={"from": 1, "count": 1})
        objective = seen["inspect"]["rows"][0]["objective"]
        guide = objective["guide"]
        self.assertEqual(guide["role"], "pickup")
        self.assertIn(guide["id"], objective["left"])
        self.assertEqual(guide["source"], guide["id"])
        self.assertTrue(guide["name"])
        self.assertEqual(bare["digest"], seen["digest"])

    def test_live_guidance_follows_stock_and_resume_without_changing_state(self):
        args = dict(plan={"steps": [dict(ticks=48)]}, include_image=False)
        rules = [dict(op="rules_clear"),
                 dict(op="rule", index=0, event="start", action="add_a", value=1),
                 dict(op="rule", index=1, event="start", action="say", text=6),
                 dict(op="rule", index=2, event="time", count=1, action="add_a", value=1),
                 dict(op="rule", index=3, event="time", count=2, action="add_a", value=-1)]
        base = self.patch(*rules)
        old = self.call("replay", revision=base["revision"], **args)
        text = [dict(op="text", index=1, value="[A>=2?Unlock the door|Find another cog]"),
                dict(op="text", index=6, value="[A>=2?Ready!|Short one.]")]
        preview = self.call("replay", revision=base["revision"], operations=text,
                            inspect=dict(**{"from": 11}, count=2), **args)
        before, after = preview["inspect"]["rows"]
        self.assertEqual(before["guidance"], dict(goal="Find another cog", message="Short one."))
        self.assertEqual(after["guidance"], dict(goal="Unlock the door", message="Ready!"))
        self.assertEqual(self.call("inspect")["revision"], base["revision"])
        saved = self.patch(*text)
        seen = self.call("replay", revision=saved["revision"], inspect={"from": 23, "count": 2, "resume_at": 12}, **args)
        paid, spent = seen["inspect"]["rows"]
        self.assertEqual(paid["guidance"], after["guidance"])
        self.assertEqual(spent["guidance"], before["guidance"])
        self.assertTrue(seen["inspect"]["comparison"]["same_state"])
        self.assertEqual(old["digest"], seen["digest"])
        self.call("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        self.assertNotIn("[A>=", self.scene.read_text())

    def test_loss_tips_keep_the_headline_and_payload(self):
        args = dict(revision=self.base["revision"], plan={"steps": [dict(ticks=120)]}, include_image=False)
        original = self.call("replay", **args)
        text = [dict(op="text", index=i, value=v) for i, v in
                [(4, "Not this time"), (35, "Mind the gap."), (36, "Take the shortcut.")]]
        private = self.call("replay", operations=text, **args)
        self.assertEqual(private["digest"], original["digest"])
        saved = self.call("patch", revision=args["revision"], operations=text)
        all_words = {item["name"]: item["value"] for item in self.call("inspect")["game"]["texts"]}
        self.assertEqual([all_words[k] for k in ("lose", "damage_tip", "time_tip")], [t["value"] for t in text])
        self.call("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        self.assertNotIn("time_tip", {t["name"] for t in self.call("inspect")["game"]["texts"]})

    def test_touch_hint_is_optional_and_keeps_messages_and_keyboard_hint_intact(self):
        rev = self.base["revision"]
        def words():
            return {item["index"]: item for item in self.call("inspect")["game"]["texts"]}
        initial = words()
        for index, value in ((game_scene.TEXTS, "too far"), (41, "x"*25), (42, "x"*25), (43, "x"*17), (99, "x"*17),
                             (37, "x"*11), (40, "x"*11), (35, "x"*57), (36, "x"*57), (34, "a"*81)):
            self.refuse("patch", revision=rev, operations=[dict(op="text", index=index, value=value)])
        touch = dict(op="text", index=34, value="Drag to steer")
        saved = self.call("patch", revision=rev, operations=[touch])
        self.assertEqual(words(), {**initial, 34: dict(name="touch_hint", index=34, value=touch["value"])})
        self.refuse("patch", revision=rev, operations=[{**touch, "value": ""}])
        self.call("patch", revision=saved["revision"], operations=[{**touch, "value": ""}])
        self.assertEqual(words(), initial)

    def test_resume_check_is_private_and_uses_the_proposed_game(self):
        args = dict(revision=self.base["revision"], seed=32, plan={"steps": [dict(ticks=100, x=20, z=38)]},
                    operations=[{"op": "game", "control": "slide"}], include_image=False, inspect={"resume_at": 45})
        seen = self.call("replay", **args)
        self.assertTrue(seen["proposed"])
        report = seen["inspect"]
        self.assertEqual(report["rows"][0]["tick"], 45)
        self.assertTrue(report["comparison"]["same_state"])
        self.assertEqual(report["comparison"]["through"], 100)
        self.assertEqual(report["checkpoint"], self.call("replay", **args)["inspect"]["checkpoint"])
        self.assertEqual(self.call("inspect")["revision"], args["revision"])
        for option in ({"resume_at": 100}, {"resume_at": "other.pxsave"}, {"resume_at": 44, "compare": args["plan"]}):
            self.refuse("replay", **{**args, "inspect": option})

    def test_offers_are_written_previewed_and_bought_by_number(self):
        ops = [dict(op="rules_clear"), dict(op="edit", id=HERO, x=0, z=8), dict(op="edit", id=DRONE, x=0, z=8, name="Stall"),
               dict(op="component", id=DRONE, role="zone", motion="still"), dict(op="text", index=37, value="Coins"),
               dict(op="text", index=6, value="Potion: heals one heart"), dict(op="text", index=7, value="Beg: five points"),
               dict(op="text", index=41, value="Fox stall"),
               dict(op="rule", index=0, event="start", action="add_a", value=4),
               dict(op="rule", index=1, event="buy_a", subject=DRONE, count=3, text=6, action="add_b"),
               dict(op="rule", index=2, event="choose_once", text=7, action="score", value=5)]
        base = self.patch(*ops)
        for wrong, words in ((dict(count=0), "1 to 9999"), (dict(text=0), "needs words"), (dict(event="choose", count=2), "free"),
                             (dict(subject=9999), "")):
            self.assertIn(words, self.refuse("patch", revision=base["revision"], operations=[dict(op="rule", index=1, **wrong)]))
        shop, beg = (row["rule_id"] for row in self.call("inspect")["game"]["rules"][1:])
        # Another good keeps the place, the price and the words.
        seen = self.call("replay", revision=base["revision"], plan={"steps": [{"ticks": 5}]}, include_image=False,
                         operations=[dict(op="rule", index=1, event="buy_once_b")], inspect={"from": 4, "count": 1})
        self.assertEqual({k: seen["inspect"]["rows"][0]["offers"][0][k] for k in ("slot", "price", "state", "subject_id")},
                         dict(slot="B", price=3, state="short", subject_id=DRONE))
        plan = {"steps": [{"ticks": 4}, {"ticks": 3, "pick": 1}, {"ticks": 1}, {"ticks": 1, "pick": 1}, {"ticks": 1, "pick": 2}]}
        report = self.call("replay", revision=base["revision"], plan=plan, include_image=False, inspect={"from": 4, "count": 7, "resume_at": 5})
        self.assertTrue(report["inspect"]["comparison"]["same_state"])
        rows = {row["tick"]: row for row in report["inspect"]["rows"]}
        self.assertEqual(rows[4]["offers"], [
            dict(pick=1, rule=1, rule_id=shop, subject_id=DRONE, subject_name="Stall", state="ready", slot="A", price=3, missing=0, label="Potion: heals one heart"),
            dict(pick=2, rule=2, rule_id=beg, subject_id=0, state="ready", label="Beg: five points")])
        # Held for three ticks it is bought once. The second try is short of coins.
        self.assertEqual([rows[t]["inventory"] for t in (4, 5, 7, 9)], [[4, 0, 0, 0]] + [[1, 1, 0, 0]] * 3)
        self.assertEqual(rows[5]["input"]["pick"], 1)
        bought = next(e for e in rows[5]["events"] if e["event"] == "buy")
        self.assertEqual((bought["rule_id"], bought["cue"]), (shop, "buy"))
        self.assertEqual((rows[8]["offers"][0]["state"], rows[8]["offers"][0]["missing"]), ("short", 2))
        self.assertEqual((report["score"], rows[10]["offers"][1]["state"]), (5, "taken"))
        self.assertIn("pick", self.refuse("replay", revision=base["revision"], plan={"steps": [{"ticks": 1, "pick": 32}]}, include_image=False))

    def test_unpaid_trade_names_the_waiting_zone_and_stable_rule_without_charging(self):
        self.patch(dict(op="rules_clear"), dict(op="edit", id=HERO, x=0, z=8),
                   dict(op="edit", id=DRONE, x=0, z=8, name="Exchange"),
                   dict(op="component", id=DRONE, role="zone", motion="still"),
                   dict(op="text", index=37, value="Pearls"),
                   dict(op="rule", index=0, event="start", action="add_a", value=1),
                   dict(op="rule", index=1, event="spend_a", subject=DRONE, count=2, action="add_b"))
        base = self.call("inspect")
        credit, shop = base["game"]["rules"]
        args = dict(revision=base["revision"], plan={"steps": [{"ticks": 30}]}, include_image=False,
                    inspect={"from": 1, "count": 2, "resume_at": 1})
        waiting = self.call("replay", **args)["inspect"]
        self.assertTrue(waiting["comparison"]["same_state"])
        for row in waiting["rows"]:
            self.assertEqual(row["inventory"], [1, 0, 0, 0])
            self.assertEqual(row["inventory_shortage"],
                             dict(rule=1, rule_id=shop["rule_id"], subject_id=DRONE, subject_name="Exchange",
                                  slot="A", label="Pearls", have=1, required=2, missing=1, spends=True))
        import observe
        game = project.Project(self.root).scene.game
        raw = {k: v for k, v in row["inventory_shortage"].items() if k not in ("rule_id", "subject_name", "label")}
        for wrong in (dict(missing=0), dict(rule=True), dict(slot="B"), dict(subject_id=HERO),
                      dict(spends=False), dict(required=4, missing=3), dict(have=0, missing=2)):
            with self.assertRaisesRegex(ValueError, "Invalid inventory"):
                observe._inventory_label(game, {**row, "inventory_shortage": raw | wrong})
        paid = self.call("replay", operations=[dict(op="rule", index=0, rule_id=credit["rule_id"], value=2)], **args)
        first, following = paid["inspect"]["rows"]
        self.assertEqual(first["actions"][-1]["rule_id"], shop["rule_id"])
        self.assertEqual(following["actions"], [])
        for row in (first, following):
            self.assertNotIn("inventory_shortage", row)
            self.assertEqual(row["inventory"], [0, 1, 0, 0])
        self.assertEqual(self.call("inspect")["revision"], base["revision"])

    def test_inspect_uses_the_replayed_revision_and_records_the_first_different_field(self):
        rev = self.base["revision"]
        plan = {"steps": [{"ticks": 25}]}
        args = dict(revision=rev, operations=[{"op": "game", "control": "slide"}], include_image=False, plan=plan)
        second = {"steps": [{"ticks": 3}, {"ticks": 7, "z": 50}, {"ticks": 15, "x": 50}]}
        report = self.call("replay", inspect={"from": 5, "count": 3, "compare": second}, **args)
        self.assertTrue(report["proposed"])
        seen = report["inspect"]
        self.assertEqual(seen["digest"], report["digest"])
        self.assertEqual([row["tick"] for row in seen["rows"]], [5, 6, 7])
        self.assertEqual(seen["next_tick"], 8)
        comparison = seen["comparison"]
        self.assertEqual(comparison["first_input"]["tick"], 4)
        first = comparison["first_state"]
        self.assertEqual((first["tick"], first["name"], first["field"]), (11, "Hero", "objects[0].x"))
        for bad in ({"from": 26}, {"count": 0}, {"count": 9}, {"compare": {"steps": []}},
                    {"compare": {"steps": [{"ticks": 1}], "file": "plan"}}, {"save": "game"}):
            self.refuse("replay", inspect=bad, **args)
        self.assertNotIn("inspect", self.call("replay", **args))
        self.assertEqual(self.call("inspect")["revision"], rev)

    def test_replay_names_a_real_hazard_and_keeps_the_first_seven_hits_and_latest(self):
        plan = {"steps": [{"ticks": 70}]}
        revision = self.base["revision"]
        ops = [{"op": "game", "health": 99, "invulnerable": 0}, {"op": "rules_clear"},
               {"op": "edit", "id": HERO, "x": 0, "z": 8},
               {"op": "edit", "id": DRONE, "x": 0, "z": 8, "name": "Cinder"},
               {"op": "component", "id": DRONE, "role": "hazard", "motion": "still", "value": 1}]

        def replay():
            return self.call("replay", revision=revision, operations=ops, plan=plan, include_image=False)
        data = replay()
        self.assertEqual(data["impacts_more"], 62)
        self.assertEqual([h["tick"] for h in data["impacts"]], [1, 2, 3, 4, 5, 6, 7, 70])
        self.assertEqual(data["impacts"][-1],
                         {"tick": 70, "moment": "70", "id": DRONE, "name": "Cinder", "role": "hazard", "cause": "hazard",
                          "at": {"x": 0, "y": 0, "z": 8}, "cue": "hit", "health_before": 30, "health_after": 29,
                          "damage": 1, "died": False})
        self.assertNotIn("loss_reason", data)
        ops[3]["x"] = 3
        self.assertEqual(replay()["impacts"], [])
        self.assertEqual(self.call("inspect")["revision"], revision)

    def test_replay_distinguishes_wounds_across_a_heal_and_the_final_reason(self):
        def replay(*actions):
            ops = [{"op": "rules_clear"}, {"op": "game", "health": 5, "time_limit": 2}]
            ops.extend({"op": "rule", "index": i, "event": "time", "count": 2, "action": action, "value": value}
                       for i, (action, value) in enumerate(actions))
            return self.call("replay", operations=ops, plan={"steps": [{"ticks": 60}]}, include_image=False)
        data = replay(("damage", 1), ("heal", 1), ("damage", 9))
        self.assertEqual((data["ticks"], data["loss_reason"]), (24, "damage"))
        self.assertEqual([(h["health_before"], h["health_after"], h["damage"], h["died"]) for h in data["impacts"]],
                         [(5, 4, 1, False), (5, 0, 5, True)])
        self.assertEqual([h["rule"] for h in data["impacts"]],
                         [{"index": n, "event": "time", "subject": 0, "count": 2} for n in (0, 2)])
        self.assertEqual([(t["placement"], t["deaths"]) for t in data["trouble"]], [("damage rule 2", 1), ("damage rule 0", 0)])
        timed = replay()
        self.assertEqual((timed["loss_reason"], timed["health"]), ("time", 5))
        self.assertEqual([(h["cause"], h["damage"], h["died"]) for h in timed["impacts"]], [("time_limit", 0, False)])
        scripted = replay(("lose", 0))
        self.assertEqual((scripted["loss_reason"], scripted["impacts"]), ("scripted", []))

    def test_older_or_partial_hits_never_invent_amounts_or_causes(self):
        game = project.Project(self.root)
        game.cues["hit"] = 0
        hit = {"tick": 75, "id": DRONE, "x": 19, "z": -3, "died": False}
        for partial in ({}, {"health_before": 3}, {"health_before": 3, "health_after": 2, "damage": 7},
                        {"cause": "new_kind", "contact_id": -1, "y": "?"}):
            data = game_tools.remains(game, ran(hurt=[{**hit, **partial}]), 2)
            self.assertEqual(data["impacts"], [{"tick": 75, "moment": "2-75", "id": DRONE, "name": "Drone", "role": "hazard",
                                                 "at": {"x": 1.9, "z": -0.3}, "died": False, "cue": "hit", "sound": 0}])
        for broken in (None, [None], [dict(hit, id=True)], [dict(hit, died=0)], [{}], [hit] * 65):
            with self.assertRaisesRegex(ValueError, "Invalid hit list"):
                game_tools.remains(game, ran(hurt=broken))
        self.assertEqual(game_tools.remains(game, ran(hurt_more=3))["impacts_more"], 3)

    def test_a_phone_view_uses_the_browser_whatever_the_host(self):
        same = {"browser": {"60": "a" * 16}}
        for host in (None, "native", "both", "browser"):
            result, seen = self.replay(same, plan=self.PLAN, moments=["60"], trace=[(60, "a" * 16)], viewport="phone",
                                       **({"host": host} if host else {}))
            self.assertEqual([s[0] for s in seen if s[0] in ("native", "browser")], ["browser"])
            self.assertEqual(seen[1][3], (390, 844))
            told = result["structuredContent"].get("host", "")
            self.assertEqual("only one with a phone view" in told, host != "browser")

    def test_a_game_is_measured_while_it_runs(self):
        """An exported game was once told that it has no running game."""
        spread = {"median": 1.5, "p95": 4.0, "max": 9.0}
        told = {"load_ms": 80, "frames": 270, "digest": "x", "rules_ms": {**spread, "median": .5, "p95": 1.0}, "draw_ms": spread, "gpu_ms": None}
        rev, seen = self.call("inspect")["revision"], []

        def run(command, **_):
            seen.append(command)
            return SimpleNamespace(returncode=0, stdout=json.dumps(told).encode(), stderr=b"GL 4.6 Test card\n")
        with patch.object(game_tools.subprocess, "run", run):
            for args in ({}, {"shot": "play"}, {"shot": "play", "size": "1920x1080", "budget_ms": 5}):
                result = self.call("profile", revision=rev, **args)
                self.assertEqual((result["frames"], result["frame_ms"], result["camera"]), (270, spread, {"shot": "play"}))
                self.assertEqual(result["renderer"], "GL 4.6 Test card")
                self.assertTrue(result["within_budget"])
                self.assertNotIn("idle_frames", result)  # Earlier report without a tick count or status.
            self.assertFalse(self.call("profile", revision=rev, budget_ms=4)["within_budget"])  # Rules and drawing together
            with patch.dict(told, ticks=120, status="lost"):
                old = self.call("profile", revision=rev, budget_ms=4)
                self.assertEqual((old["idle_frames"], old["within_budget"]), (240, False))
                self.assertIn("within_budget", old["budget_note"])
            # One game's two p95s add up to 5 but they occur in different frames.
            told.update(ticks=600, status="playing", combined_ms=dict(median=2, p95=4, p99=8, max=18), hitches_over_16_67_ms=1,
                        renderer=dict(triangles=1432, calls=4, full_triangles=3200))
            current = self.call("profile", revision=rev, budget_ms=4)
            self.assertTrue(current["within_budget"])
            self.assertEqual(current["combined_ms"], told["combined_ms"])
            self.assertEqual(current["hitches_over_16_67_ms"], 1)
            self.assertEqual(current["last_frame_models"], told["renderer"])
            self.assertFalse(self.call("profile", revision=rev, budget_ms=3)["within_budget"])
            self.assertEqual(current["idle_frames"], 0)
            self.assertNotIn("budget_note", current)
            for ticks, status, idle in ((1, "won", 270), (60, "lost", 270), (61, "won", 269),
                                        (598, "lost", 1), (599, "won", 0), (600, "lost", 0)):
                with patch.dict(told, ticks=ticks, status=status):
                    row = self.call("profile", revision=rev, budget_ms=4)
                    self.assertEqual((row["ticks"], row["status"], row["idle_frames"]), (ticks, status, idle))
                    self.assertEqual((row["frames"], row["within_budget"]), (270, True))
                    self.assertEqual("budget_note" in row, ticks < 600)
                    if ticks < 600:
                        self.assertIn("within_budget", row["budget_note"])
            for key, bad in (("draw_ms", None), ("combined_ms", {"p95": 4}), ("hitches_over_16_67_ms", 271),
                             ("ticks", True), ("ticks", -1), ("ticks", 601), ("ticks", 599), ("status", "unknown"),
                             ("renderer", {"triangles": 800, "calls": 3, "full_triangles": 799}),
                             ("frames", True), ("load_ms", float("inf")), ("gpu_ms", {**spread, "max": float("nan")}),
                             ("draw_ms", {**spread, "p99": 3}), ("load_ms", 10 ** 400),
                             ("renderer", {"triangles": -1, "calls": 0}), ("renderer", {"triangles": 2**32, "calls": 0})):
                with patch.dict(told, {key: bad}):
                    self.assertIn("could not measure", self.refuse("profile", revision=rev))
        self.assertEqual({c[1] for c in seen}, {"--game-report"})
        self.assertIn("1920x1080", seen[2])

    def test_the_level_from_above_is_the_games_own(self):
        real, shown = REAL_RENDER, []

        def opening(sdk, copy, folder, size):
            shown.append(copy)
            game_tools.pack(sdk, copy, folder)  # It must be a game that can start.
            # What the player draws near the rim is white here, and the level grey.
            row, rim = size[0] * 3, (size[1] - 450) // 2
            self.assertGreaterEqual(rim, 70)
            return project.review.pack(*size, b"\xff" * row * rim + b"\x80" * row * 450 + b"\xff" * row * rim)
        self.patch({"op": "game", "bound_x": 200, "bound_z": 420, "bound_cz": -30, "fog": 60, "light": "night", "camera": "follow"},
                   {"op": "text", "index": 9, "value": "Hello"},
                   {"op": "rule", "index": 0, "event": "start", "action": "say", "text": 9},
                   # The player would show how many are left to collect, below the hearts.
                   {"op": "rule", "index": 1, "event": "all_collected", "action": "score", "value": 5})
        before = self.scene.read_bytes()
        with patch.object(project, "render", real), patch.object(game_tools, "opening", opening):
            image = next(c for c in self.call_raw("preview", shot="plan")["content"] if c["type"] == "image")
            self.assertEqual(set(project.review.rgb(base64.b64decode(image["data"]))), {0x80})
            view = self.call("preview", shot="plan")["view"]
            self.assertIn("whole level from above", view)
            s = shown[0].scene.game.settings
            self.assertEqual((s["camera"], s["fog"], s["bound_cz"], s["light"]), ("fixed", 0, -30, "night"))
            self.assertEqual((s["win"], s["time_wins"]), ([], False))  # Their message would lie over the level.
            # 42 m to either side have to fit into the part of the picture that is kept.
            self.assertGreater(s["camera_height"] / 10 * math.tan(math.radians(s["camera_fov"] / 2)) * 450 / 600, 42)
            self.assertEqual((shown[0].scene.game.texts, [r["action"] for r in shown[0].scene.game.rules]), ({}, []))
            # An open level is framed by what stands in it.
            self.patch({"op": "game", "bound_x": 0, "bound_z": 0}, {"op": "edit", "id": GOAL, "x": 400, "z": 0})
            self.assertIn("whole level", self.call("preview", shot="plan")["view"])
            self.assertGreater(shown[-1].scene.game.settings["bound_cx"], 150)
            self.patch({"op": "edit", "id": GOAL, "x": 1800, "z": 1800})
            self.assertIn("too large for one picture", self.call("preview", shot="plan")["view"])
            # One object, or a game that cannot start yet, still gets the editor's picture.
            self.assertIn("editor", self.call("preview", shot="plan", focus_id=GOAL)["view"])
            self.patch({"op": "component_remove", "id": HERO})
            self.assertIn("editor", self.call("preview", shot="plan")["view"])
        self.assertNotEqual(self.scene.read_bytes(), before)

    def test_the_tools_say_that_games_save(self):
        """An agent once told its user that games cannot save, because no text mentioned it."""
        for text in (project.AUTHOR_LOOP, project.WORKER_LOOP, self.base["saving"]):
            for part in ("saves by itself", "Continue", "checkpoint", "It also keeps the best score"):
                self.assertIn(part, text)
        for text in (project.AUTHOR_LOOP, project.WORKER_LOOP):
            self.assertIn(project.LOSING, text)
            self.assertLess(len(text), 2000)  # Claude Code cuts the instructions of a server off at 2 KB.
        self.assertEqual(self.base["losing"], project.LOSING)
        self.assertNotIn("saving", self.call("create", project="grid", template="blank"))
        with patch.object(game_tools, "export_native", lambda sdk, candidate, built, *_: (
                built.joinpath("bin").mkdir(parents=True), ("test", {"size": 1}))[1]):
            self.assertIn("Continue", self.call("export", revision=self.base["revision"])["saving"])

    def test_the_rules_for_losing_are_as_the_tools_say(self):
        """The instructions promise this. An agent once had to find it out with projects of its own."""
        def run(*more, ticks=400, **settings):
            data = self.call("replay", operations=[
                {"op": "game", "health": 3, "lives": 2, "win": ["goal"], **settings},
                {"op": "add", "x": 0, "z": 4, "height": 1, "yaw": 0, "slot": 1}, {"op": "component", "id": -1, "role": "checkpoint"},
                {"op": "edit", "id": HERO, "x": 0, "z": 8}, {"op": "edit", "id": GEM, "x": 0, "z": 5}, *more],
                plan={"steps": [{"ticks": 170, "z": -100}, {"ticks": ticks}]}, include_image=False)
            return data["status"], data["health"], data["collected"], sum(t["deaths"] for t in data["trouble"])
        trap = [{"op": "add", "x": 0, "z": 0, "height": 1, "yaw": 0, "slot": 1}]
        deadly = [*trap, {"op": "component", "id": -2, "role": "hazard", "value": 3}]
        light = [*trap, {"op": "component", "id": -2, "role": "hazard", "value": 2, "flags": ["once"]}]
        self.assertEqual(run(*deadly), ("playing", 3, 1, 1))  # Back with full health, and the gem stays collected
        self.assertEqual(run(*deadly, lives=1), ("lost", 0, 1, 1))
        self.assertEqual(run(*light)[1], 1)  # 3 - 2

    def test_a_long_level_without_a_checkpoint_is_mentioned(self):
        def said():
            return [w["message"] for w in self.call("check")["warnings"] if w["code"] == "no_checkpoint"]
        self.assertEqual(said(), [])  # The starter is short.
        self.patch({"op": "edit", "id": GOAL, "x": 0, "z": -400}, {"op": "game", "bound_z": 5000})
        self.assertIn("about 1.", said()[0])
        self.assertIn("Now lives is 1", said()[0])
        self.assertTrue(self.call("check")["ok"] or self.call("check")["issues"])
        self.patch({"op": "game", "lives": 3})
        self.assertIn("or a lost life", said()[0])
        # The time of a real run counts more than the distance.
        run = {"expert": ran("won", 200 * 120)}
        self.playtest(run, styles=["expert"], seeds=1)
        self.assertEqual(self.call("inspect")["playtest"]["seconds"], 200)
        self.assertIn("about 3.3 minutes", said()[0])
        self.playtest({"expert": ran("won", 20 * 120)}, styles=["expert"], seeds=1)
        self.assertEqual(said(), [])
        self.playtest(run, styles=["expert"], seeds=1)
        self.patch({"op": "add", "slot": 0, "x": 0, "z": -200, "height": 1, "yaw": 0}, {"op": "component", "id": -1, "role": "checkpoint"})
        self.assertEqual(said(), [])

    def test_a_full_scene_says_what_to_do(self):
        # A scene that has room for a large world grows instead: test_world_tools.py.
        room = patch.object(project.world_module(), "GAMES", False)
        room.start()
        self.addCleanup(room.stop)
        count = len(self.base["instances"])
        one = {"op": "add", "slot": 0, "x": 5, "z": 5, "height": 1, "yaw": 0}
        made = self.patch(*[one] * (127 - count))
        self.assertEqual((made["counts"]["placements"], made["counts"]["placements_left"]), (127, 1))
        self.assertEqual(made["counts"]["models"] + made["counts"]["models_left"], 24)
        self.assertEqual(self.call("check")["counts"]["placements_left"], 1)
        text = self.refuse("patch", revision=made["revision"], operations=[one, one])
        for part in ("operations[1]", "has 128 placements", "128 is the most", "fewer, larger models", "remove the single pieces first"):
            self.assertIn(part, text)

    def test_sheet_and_scaling_keep_pixels_in_place(self):
        review = project.review
        cells = [bytes([v, 0, 255 - v]) * 16 for v in (10, 20, 30)]
        sheet = review.sheet(cells, 4, 4, 2)
        self.assertEqual(struct.unpack(">II", sheet[16:24]), (14, 14))
        pixels = review.rgb(sheet, 14, 14)
        at = [tuple(pixels[(y * 14 + x) * 3:(y * 14 + x) * 3 + 3]) for x, y in ((0, 0), (13, 0), (0, 13), (13, 13), (5, 0))]
        self.assertEqual(at, [(10, 0, 245), (20, 0, 235), (30, 0, 225), (24, 27, 33), (24, 27, 33)])
        self.assertEqual(review.halve(bytes([0, 4, 8, 4, 8, 12] + [8, 12, 16, 12, 16, 20]), 2, 2), bytes([6, 10, 14]))
        self.assertEqual(review.centre(bytes(range(48)), 4, 4, 2, 2), bytes([15, 16, 17, 18, 19, 20, 27, 28, 29, 30, 31, 32]))


PLAYER = (SDK / "browser/play/index.html").is_file() and (SDK / "browser/play/replay.mjs").is_file()


class ExportTests(GameCase):
    """Real packages and the real runtime. Only the choice of the recorded run is fixed."""

    def setUp(self):
        super().setUp()

        def pilot(sdk, project, payload, style, seed, ticks, plan):
            plan.write_text(json.dumps({"steps": [{"ticks": 90, "x": -80, "z": -100}, {"ticks": 200, "dash": True, "z": -100}]}))
            return game_tools.play(sdk, "replay", payload, plan, "--seed", seed)
        self.enterContext(patch.object(game_tools, "pilot", pilot))

    def export(self, **args):
        return self.call("export", revision=self.call("inspect")["revision"], target="browser", **args)

    @unittest.skipUnless(PLAYER, "Needs the browser game player")
    def test_both_browser_formats_ship_the_same_rules_and_replay_them(self):
        self.patch({"op": "component", "id": GEM, "tint": "#ABCDEF"}, {"op": "text", "index": 0, "value": "</script> & <b>"},
                   {"op": "text", "index": 7, "value": "Late text"})
        one, many = self.export(), self.export(format="folder")
        self.assertEqual(one["checked"]["digest"], many["checked"]["digest"])
        self.assertTrue(one["checked"]["replayed"])
        self.assertIn("no playtester run won", one["checked"]["warning"])
        page = (self.library / one["player"]).read_text()
        self.assertIn("<title>&lt;/script&gt; &amp; &lt;b&gt;</title>", page)
        data = json.loads(page.split('id="px-data">')[1].split("</script>")[0])
        folder = (self.library / many["player"]).parent
        scene = json.loads((folder / "parallax-web.json").read_text())["scene"]
        other = json.loads((folder / scene).read_text())
        for key in ("mode", "world", "name", "placements", "texts", "settings", "light", "backend"):
            self.assertEqual(data[key], other[key])
        self.assertEqual((data["mode"], data["name"], len(data["settings"])), ("play", "test", 48))
        self.assertEqual(data["placements"][1], {"id": GEM, "slot": 1, "height": 1, "tint": "#abcdef"})
        self.assertNotIn("tint", data["placements"][0])
        self.assertEqual([a["slot"] for a in data["assets"]], [0, 1, 2, 3])
        self.assertEqual((data["texts"][0], data["texts"][5:]), ("</script> & <b>", ["", "", "Late text"]))
        self.assertNotIn("replay", data)
        words = struct.unpack("<48i", (folder / other["payload"]).read_bytes()[24:216])
        self.assertEqual(list(words), data["settings"])
        import web_serve
        web_serve.snapshot(folder.resolve())

    @unittest.skipUnless(PLAYER, "Needs the browser game player")
    def test_spotlight_exports_opt_in_to_one_cone_without_touching_the_game(self):
        rev = self.patch(dict(op="lamp", id=GEM, cone=52))["revision"]
        for target, ident in (("native", 9999), ("browser", 9999)):
            self.refuse("export", revision=rev, target=target, shadow_lamp=ident)
        on = self.export(shadow_lamp=GEM, backend="webgpu")
        off = self.export()
        self.assertNotIn("shadow_lamp", off)
        self.assertEqual(on["shadow_lamp"], GEM)
        self.assertEqual(on["checked"]["digest"], off["checked"]["digest"])
        for build in (on, off):
            page = (self.library / build["player"]).read_text()
            data = json.loads(page.split('id="px-data">')[1].split("</script>")[0])
            self.assertEqual(data.get("shadow_lamp"), build.get("shadow_lamp"))
        self.assertEqual(self.call("inspect")["revision"], rev)

    def test_objects_carry_lamps(self):
        rev = self.base["revision"]
        ids = [p["id"] for p in self.call("inspect")["instances"]]
        made = self.call("patch", revision=rev, operations=[
            {"op": "lamp", "id": ids[0], "colour": "#ff9040", "flicker": 40}, {"op": "add", "slot": 1, "x": 3, "z": 9, "height": 2, "yaw": 0},
            {"op": "lamp", "id": -1, "reach": 90}, {"op": "game", "light": "night", "dark": 80}])
        new = made["added_ids"][0]
        seen = self.call("inspect")["game"]
        self.assertEqual(seen["lamps"], [{"id": ids[0], "colour": "#ff9040", "flicker": 40}, {"id": new, "colour": "#ffd08a", "reach": 90}])
        self.assertEqual(seen["settings"]["dark"], 80)
        copied = self.call("patch", revision=made["revision"], operations=[{"op": "copy", "ids": [new], "dx": 2}, {"op": "lamp_remove", "id": ids[0]}])
        again = copied["added_ids"][0]
        gone = self.call("patch", revision=copied["revision"], operations=[{"op": "remove", "id": new}])
        self.assertEqual(self.call("inspect")["game"]["lamps"], [{"id": again, "colour": "#ffd08a", "reach": 90}])
        rev = gone["revision"]
        self.assertIn("has no lamp", self.refuse("patch", revision=rev, operations=[{"op": "lamp_remove", "id": ids[0]}]))
        self.assertIn("reach", self.refuse("patch", revision=rev, operations=[{"op": "lamp", "id": again, "reach": 501}]))
        self.assertIn("Unknown placement", self.refuse("patch", revision=rev, operations=[{"op": "lamp", "id": 9999}]))
        self.assertTrue(self.call("check")["ok"])

    def test_what_shines_stays_when_the_scene_grows_into_a_world(self):
        one = {"op": "add", "slot": 0, "x": 5, "z": 5, "height": 1, "yaw": 0}
        made = self.call("patch", revision=self.base["revision"], operations=[one] * (127 - len(self.base["instances"])))
        old = made["added_ids"][0]
        made = self.call("patch", revision=made["revision"], operations=[{"op": "lamp", "id": old, "reach": 90}])
        made = self.call("patch", revision=made["revision"], large_world=True, operations=[one, one, one, {"op": "lamp", "id": -2, "reach": 70}])
        self.assertGreater(made["counts"]["in_the_world"], 100)
        seen = self.call("inspect")
        self.assertEqual([lamp["id"] for lamp in seen["game"]["lamps"]], [old, made["added_ids"][1]])
        self.assertLessEqual({old, made["added_ids"][1]}, {p["id"] for p in seen["instances"]})

    def test_a_model_brings_its_lamp(self):
        import test_adopt_glb
        glb = test_adopt_glb.adopt_glb.Glb(test_adopt_glb.quad([]))
        glb.doc.update(materials=[{}], extensionsUsed=["KHR_lights_punctual"],
                       extensions={"KHR_lights_punctual": {"lights": [{"type": "point", "color": [1, .5, 0], "intensity": 5435}]}})
        glb.doc["nodes"][0]["extensions"] = {"KHR_lights_punctual": {"light": 0}}
        raw = test_adopt_glb.pack(glb.doc, bytes(glb.bin))
        (self.root / "imports").mkdir()
        (self.root / "imports" / "lamp.glb").write_bytes(raw)
        added = self.call("add_asset", revision=self.base["revision"], asset="project_glb", file="lamp.glb", sha256=hashlib.sha256(raw).hexdigest())
        self.assertEqual(added["changed"][0], "Objects with this model shine: it brings a lamp.")
        self.assertEqual(added["origin"], {"x": .5, "y": 0, "z": 0, "height": 1})
        made = self.call("patch", revision=added["revision"], operations=[{"op": "add", "slot": added["added_slot"], "x": 5, "z": 5, "height": 2, "yaw": 0}])
        lamp, = self.call("inspect")["game"]["lamps"]
        self.assertEqual((lamp["id"], lamp["colour"], lamp["reach"]), (made["added_ids"][0], "#ffbc00", 140))

    def test_movements_of_a_second_file_join_a_character(self):
        import test_adopt_glb
        (self.root / "imports").mkdir()
        files = {"tin.glb": test_adopt_glb.figure("Walk"), "greet.glb": test_adopt_glb.figure("Take 001", mesh=False)}
        for name, raw in files.items():
            (self.root / "imports" / name).write_bytes(raw)
        pin = {name: {"file": name, "sha256": hashlib.sha256(raw).hexdigest()} for name, raw in files.items()}
        rev = self.base["revision"]
        self.assertIn("holds only movements (greet)", self.refuse("add_asset", revision=rev, asset="project_glb", **pin["greet.glb"]))
        added = self.call("add_asset", revision=rev, asset="project_glb", **pin["tin.glb"])
        made = self.call("animation", revision=added["revision"], slot=added["added_slot"], clips={"cheer": "greet"}, **pin["greet.glb"])
        self.assertEqual(made["changed"], ["Added 1 movement: greet."])
        self.assertEqual(made["animation"]["clips"], ["Walk", "greet"])
        self.assertEqual([made["animation"]["states"][s]["clip"] for s in ("move", "cheer")], ["Walk", "greet"])
        rev = made["revision"]
        self.assertIn("Give file", self.refuse("animation", revision=rev, slot=6, sha256="0" * 64))
        self.assertIn("changed", self.refuse("animation", revision=rev, slot=6, file="greet.glb", sha256="0" * 64))
        self.assertIn("no skeleton", self.refuse("animation", revision=rev, slot=1, **pin["greet.glb"]))

    @unittest.skipUnless(PLAYER, "Needs the browser game player")
    def test_a_model_with_a_skeleton_is_animated_in_the_page(self):
        fox = (SDK / "browser/skin/fox.glb").read_bytes()
        (self.root / "imports").mkdir()
        (self.root / "imports/fox.glb").write_bytes(fox)
        self.call("add_asset", revision=self.base["revision"], asset="project_glb", file="fox.glb",
                  sha256=hashlib.sha256(fox).hexdigest())
        seen = self.call("model_preview", slots=[6])["models"][0]
        self.assertEqual(seen["states"]["move"]["clip"], "move")
        self.patch({"op": "edit", "id": HERO, "slot": 6})
        data = json.loads((self.library / self.export()["player"]).read_text().split('id="px-data">')[1].split("</script>")[0])
        skins = {a["slot"]: a.get("skin") for a in data["assets"]}
        self.assertEqual(skins, {1: None, 2: None, 3: None, 6: {"clips": {a: a for a in ("idle", "move", "dash", "hurt", "cheer")}}})

    @unittest.skipUnless(PLAYER, "Needs the browser game player")
    def test_export_checks_the_same_actor_and_prop_maps_as_play(self):
        # Tinker has a skinned body and a rigid key. The old CPU actor
        # reader rejected the key even when Play had just shown it in Chrome.
        import test_adopt_glb
        rgb = ((192, 136, 40), (255, 100, 200), (128, 128, 255))
        sign = test_adopt_glb.quad([("image/png", test_adopt_glb.adopt_glb.png(1, 1, bytes(c))) for c in rgb])
        (self.root / "imports").mkdir()
        rev = self.base["revision"]
        for name, raw in [("tinker.glb", (SDK / "tools/rigs/tinker.glb").read_bytes()), ("sign.glb", sign)]:
            (self.root / "imports" / name).write_bytes(raw)
            rev = self.call("add_asset", revision=rev, asset="project_glb", file=name, sha256=hashlib.sha256(raw).hexdigest())["revision"]
        # A player sharing an existing slot isolates the other starter maps.
        self.patch({"op": "edit", "id": HERO, "slot": 1})
        other = self.export()["pixels"]
        self.patch({"op": "edit", "id": HERO, "slot": 6},
                   {"op": "add", "slot": 7, "x": 3, "z": 7, "height": 2, "yaw": 0})
        one, folder = self.export(), self.export(format="folder")
        self.assertEqual(one["checked"]["digest"], folder["checked"]["digest"])
        for package in [one, folder]:
            self.assertTrue(package["checked"]["replayed"])
            # Four Tinker images, then all three static maps.
            self.assertEqual(package["pixels"] - other, 128 * 128 * 2 + 64 * 64 + 32 * 32 + 3)

    def test_the_text_file_names_the_keys_that_this_game_uses(self):
        import player

        def keys(**settings):
            if settings:
                self.patch({"op": "game", **settings})
            return player.game_keys(self.scene)
        self.assertEqual(keys(), "WASD or the arrow keys move. Space dashes. Shift dashes.")
        self.assertEqual(keys(jump=20, attack="melee"), "WASD or the arrow keys move. Space jumps. Shift dashes. "
                                                        "E, J or the left mouse button attacks.")
        self.assertEqual(keys(jump=0, dash_speed=0, control="slide"), "A and D or the left and right arrow keys move. Space attacks. "
                                                                      "E, J or the left mouse button attacks.")
        self.assertEqual(keys(attack="stomp"), "A and D or the left and right arrow keys move.")
        if (SDK / "bin" / ("parallax" + project.EXT)).is_file():
            # The whole export, without the program that draws its first frame.
            with patch.object(player.subprocess, "run", return_value=SimpleNamespace(returncode=0, stderr=b"")):
                player.export(self.root, self.library / "out")
            text = (self.library / "out/PLAY.txt").read_text()
            self.assertIn("A and D or the left and right arrow keys move.\n", text)
            self.assertNotIn("ApexForge", text)  # The credit never goes into a game that somebody makes.

    def test_a_desktop_player_must_ship_and_play_the_same_game(self):
        """Only packaging and drawing are replaced. DesktopTests runs both for real."""
        import player
        shown = {}

        def package(sdk, candidate, out, change=lambda root: None):
            shutil.copytree(candidate.root, out / "project")
            change(out / "project")
            (out / "bin").mkdir()
            (out / "bin/game").write_bytes(b"")
            for name in ("bin/player.px", "IMAGE_LICENSE.txt", "FONT_LICENSE.txt", "THIRD_PARTY_LICENSES.md"):
                (out / name).write_text("-")
            (out / "REVIEW.json").write_text(json.dumps(player.inventory(out)))
            return "game"

        def film(sdk, command, plan, moments, size, seed, *_):
            run = game_tools.play(sdk, "replay", shown["payload"], plan, "--seed", seed)
            return [({"at": "end", "tick": run["ticks"], "digest": run["digest"], **shown.get("lie", {})}, b"")]
        proof = game_tools.proof

        def remember(*args):
            result = proof(*args)
            shown["payload"] = result[0]
            return result

        def export(change=None):
            with patch.object(project, "export", lambda sdk, candidate, out, host="c": package(sdk, candidate, out, *([change] if change else []))):
                return self.call_raw("export", revision=self.base["revision"])
        self.enterContext(patch.object(game_tools, "film", film))
        self.enterContext(patch.object(game_tools, "proof", remember))
        good = export()
        self.assertTrue(good.get("structuredContent", {}).get("checked", {}).get("replayed"), good)
        kept = sorted(self.root.glob("builds/*"))

        def moved(root):
            scene = root / "scene.pxs"
            text = scene.read_text()
            self.assertEqual(text.count("\n0 8 2 180 0 1 Hero "), 1)
            scene.write_text(text.replace("\n0 8 2 180 0 1 Hero ", "\n1 8 2 180 0 1 Hero "))

        def wider(root):
            wide, _ = model_kit.package("Wide", [{"shape": "box", "size": [6, 1, 6]}])
            (root / json.loads((root / "parallax.json").read_text())["model"]).write_bytes(wide)
        for change in (moved, wider):
            self.assertIn("scene or models differ", export(change)["content"][0]["text"])
        for lie in ({"digest": "0" * 16}, {"tick": 7}):
            shown["lie"] = lie
            self.assertIn("exported player plays differently", export()["content"][0]["text"])
        self.assertEqual(sorted(self.root.glob("builds/*")), kept)

    @unittest.skipUnless(PLAYER, "Needs the browser game player")
    def test_a_damaged_or_leaking_package_is_never_published(self):
        import web_export
        build = web_export.build_game

        def broken(change):
            def write(sdk, candidate, payload, page, *rest):
                report = build(sdk, candidate, payload, page, *rest)
                change(page.parent)
                return report
            return write

        def other_payload(folder):
            path = next(folder.glob("assets/*.bin"))
            data = bytearray(path.read_bytes())
            data[28] ^= 1
            path.write_bytes(data)

        def extra(text):
            return lambda folder: (folder / "note.txt").write_text(text)
        for change, message in ((other_payload, "digest mismatch"), (extra(f"made in {SDK}/tools"), "local path"),
                                (extra(str(self.library)), "local path")):
            with self.subTest(message), patch.object(web_export, "build_game", broken(change)):
                text = self.refuse("export", revision=self.base["revision"], target="browser", format="folder")
                self.assertIn(message, text)
                self.assertEqual(list(self.root.glob("builds/*")), [])
        # One file has no manifest of hashes. The rules inside are compared directly.
        def other_rules(folder):
            page = folder / "index.html"
            text = page.read_text()
            start = text.index("data:application/octet-stream;base64,") + 37
            raw = bytearray(base64.b64decode(text[start:text.index('"', start)]))
            raw[28] ^= 1
            page.write_text(text[:start] + base64.b64encode(raw).decode() + text[text.index('"', start):])
        with patch.object(web_export, "build_game", broken(other_rules)):
            self.assertIn("rules differ", self.refuse("export", revision=self.base["revision"], target="browser"))
        # A model from elsewhere can carry the path of the tool that made it. In one file it is base64.
        model = self.root / self.base["assets"][1]["model"]
        kept = model.read_bytes()
        doc = kept[20:20 + int.from_bytes(kept[12:16], "little")].rstrip()
        text = doc.replace(b'"asset":{', b'"asset":{"copyright":"%s/raw",' % str(self.library).encode(), 1)
        text += b" " * (-len(text) % 4)
        rest = kept[20 + int.from_bytes(kept[12:16], "little"):]
        model.write_bytes(b"glTF" + struct.pack("<II", 2, 20 + len(text) + len(rest)) + struct.pack("<I", len(text)) + b"JSON"
                          + text + rest)
        rev = self.call("inspect")["revision"]
        for output in ("html", "folder"):
            self.assertIn("local path", self.refuse("export", revision=rev, target="browser", format=output))
        model.write_bytes(kept)
        self.base = self.call("inspect")
        # Different rules in the page than in bin/play. The files are fine, the game is not the same.
        real = game_tools.play

        def drifted(sdk, command, *rest, **options):
            report = real(sdk, command, *rest, **options)
            return {**report, "digest": "0" * 16} if command == "replay" else report
        with patch.object(game_tools, "play", drifted):
            text = self.refuse("export", revision=self.base["revision"], target="browser")
            self.assertIn("plays differently", text)

    @unittest.skipUnless(PLAYER, "Needs the browser game player")
    def test_the_example_in_the_guide_works_as_written(self):
        text = (SDK / "tools/MCP.md").read_text(encoding="utf-8")
        steps = re.findall(r"^`(project_\w+)`|^```json game\n(.*?)^```", text, re.M | re.S)
        name, seen, rev = None, [], None
        for tool, body in steps:
            if tool:
                name = tool
                continue
            # project_check and project_playtest share one line.
            name = "project_playtest" if seen[-1:] == ["project_check"] else name
            args = json.loads(body)
            self.assertLessEqual(args.keys(), project.TOOLS[name][1]["properties"].keys())
            if "revision" in args:
                args["revision"] = rev
            if name in ("project_playtest", "project_replay") or args.get("revision") and name == "project_export" and "target" not in args:
                project.validate(args, project.TOOLS[name][1])  # These need a pilot or the desktop player.
            else:
                made = self.call(name.removeprefix("project_"), **args)
                rev = made.get("revision", rev)
                if name == "project_check":
                    self.assertTrue(made["ok"], made)
            seen.append(name)
        self.assertEqual(seen, ["project_create", "project_model", "project_patch", "project_check", "project_playtest",
                                "project_replay", "project_export", "project_export"])

    def test_the_server_teaches_the_loop_to_each_role(self):
        for limited, word in (("0", "project_export"), ("1", "project_propose")):
            with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY=limited):
                server = bridge.Server()
            text = server.handle(request("initialize", protocolVersion="2025-06-18"))["result"]["instructions"]
            self.assertIn(word, text)
            self.assertLessEqual({n for n in re.findall(r"project_\w+", text)}, set(server.tools))

    def test_the_proof_prefers_a_run_that_wins(self):
        def pilot(sdk, project, payload, style, seed, ticks, plan):
            plan.write_text(json.dumps({"steps": [{"ticks": 7 if seed == 2 else 5}]}))
            return ran("won" if seed == 2 else "lost")
        with tempfile.TemporaryDirectory() as tmp, patch.object(game_tools, "pilot", pilot):
            _, plan, run = game_tools.proof(SDK, project.Project(self.root), Path(tmp))
            self.assertEqual((run["status"], run["seed"], json.loads(plan.read_text())["steps"]), ("won", 2, [{"ticks": 7}]))

    def test_reasons_do_not_name_folders_of_this_machine(self):
        home = Path.home() / "My Games/lib"
        said = f"first\nCouldn't open {home}/.player-1/bin/../shaders/ground.frag: No such file".encode()
        self.assertEqual(project.reason(said, home), " Couldn't open ground.frag: No such file")
        self.assertEqual(project.reason(b"Speed is 1/2 m/s. See '/opt/a/b.txt'\x1b"), " Speed is 1/2 m/s. See 'b.txt'")
        self.assertEqual(project.reason(b""), "")

    def test_a_changed_model_makes_the_last_playtest_out_of_date(self):
        self.assertNotIn("playtest", self.base)
        result = self.call("playtest", styles=["expert", "idle"], seeds=1)
        self.assertEqual(result["revision"], self.base["revision"])
        fresh = {"winnable": result["winnable"], "asks_nothing": False, "wins": {s: result["styles"][s]["win_rate"] for s in ("expert", "idle")},
                 "out_of_date": False}
        self.assertEqual(self.call("inspect")["playtest"], fresh)
        self.assertEqual(self.call("check")["playtest"], fresh)
        # A private experiment is not a result of the saved game.
        self.call("playtest", styles=["idle"], seeds=1, operations=[{"op": "edit", "id": GEM, "x": 1}])
        self.assertEqual(self.call("inspect")["playtest"], fresh)
        # Through a tool, and behind its back.
        made = self.call("model", revision=self.base["revision"], models=[{**ModelTests.CRATE, "slot": 4}])
        self.assertTrue(made["playtest"]["out_of_date"])
        self.call("playtest", styles=["idle"], seeds=1)
        self.assertFalse(self.call("inspect")["playtest"]["out_of_date"])
        model = self.root / made["assets"][4]["model"]
        data = model.read_bytes()
        model.write_bytes(data)
        self.assertTrue(self.call("inspect")["playtest"]["out_of_date"])
        (self.root / project.PLAYTEST).write_text('{"winnable":1}')
        self.assertNotIn("playtest", self.call("inspect"))

    def test_the_size_of_the_real_model_reaches_every_player(self):
        """A wider model must change the packed game that check, playtest and export use."""
        def packed():
            with tempfile.TemporaryDirectory() as tmp:
                return game_tools.pack(SDK, project.Project(self.root), Path(tmp))[0].read_bytes()
        before = packed()
        wide = {"name": "Wide", "slot": 0, "parts": [{"shape": "box", "size": [6, 1, 6]}]}
        self.call("model", revision=self.base["revision"], models=[wide])
        self.assertNotEqual(before, packed())

    def test_settings_that_do_not_apply_are_refused(self):
        text = self.refuse("web", revision=self.base["revision"], web={"mode": "gallery"})
        self.assertIn("project_replay host=browser", text)
        for args in ({"web": {"mode": "gallery"}}, {"replay": {"steps": [{"ticks": 1}]}}):
            text = self.refuse("export", revision=self.base["revision"], target="browser", **args)
            self.assertIn("min_score" if "replay" in args else "Use format and backend", text)

    def test_the_release_lists_every_file_the_tools_load(self):
        self.assertEqual(pack.unreachable(SDK, pack.REQUIRED), [])
        # Build the last name in parts so this test itself cannot satisfy the
        # check for the SDK-relative path used by test_code_tools.py.
        for name in ("tools/game_scene.py", "tools/play_check.mjs", "tools/web_inspect.mjs", "browser/crew/glb.js",
                     "browser/arcade/index.html", "browser/guest/vale.wasm",
                     "browser/play/checks/" + "land-restart.cjs"):
            self.assertEqual(pack.unreachable(SDK, [n for n in pack.REQUIRED if n != name]), [name])

    def test_the_release_names_no_home_folder(self):
        self.assertEqual(pack.private(SDK, pack.REQUIRED), [])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "a.md").write_text("Use `/path/to/it` or `~/it`.\ncd /" + "home/someone/it\nopen /" + "Users/some.one/it\n")
            (root / "b.bin").write_bytes(b"\0/" + b"home/someone/")
            self.assertEqual(pack.private(root, ["a.md", "b.bin", "missing"]), ["a.md:2", "a.md:3"])


HOST = SDK / "bin" / ("parallax" + project.EXT)
GL = os.getenv("PARALLAX_MCP_GL_TEST") == "1" and HOST.is_file() and b"--game-replay" in HOST.read_bytes()


@unittest.skipUnless(GL, "Set PARALLAX_MCP_GL_TEST=1 with a desktop player that has --game-replay")
class DesktopTests(unittest.TestCase):
    """Nothing is replaced here: the real pilot, renderer, packager and browser."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = Path(tmp.name).resolve()
        self.enterContext(patch.dict(os.environ, PARALLAX_PROJECTS=str(self.library), PARALLAX_PROPOSALS_ONLY="0",
                                     PARALLAX_REVIEW_LEAD="0"))
        self.server = bridge.Server()
        self.server.handle(request("initialize"))
        self.base = self.call("create", template="game")

    def call(self, name, /, *, error=False, **args):
        result = self.server.handle(tool(name, project="test", **args))["result"]
        self.assertEqual(result.get("isError", False), error, result["content"][0])
        self.image = base64.b64decode(result["content"][1]["data"]) if len(result["content"]) > 1 else None
        return result["content"][0]["text"] if error else result["structuredContent"]

    @unittest.skipUnless((HOST.parent / ("player" + project.EXT)).is_file(), "Build bin/player")
    def test_pinned_blood_player_is_the_binary_replayed_and_shipped(self):
        rev = self.base["revision"]
        self.assertIn("native", self.call("export", revision=rev, host="blood", target="browser", error=True))
        self.assertEqual(self.call("export", revision=rev, host="c")["host"], "c")
        result = self.call("export", revision=rev)  # The player that draws the replays, without asking for it.
        self.assertEqual(result["host"], "blood")
        self.assertTrue(result["checked"]["replayed"])
        path = self.library / result["player"]
        self.assertEqual(path.read_bytes(), (HOST.parent / ("player" + project.EXT)).read_bytes())
        self.assertNotIn(b"Built by ApexForge", path.read_bytes())
        self.assertNotIn(b"ame-apexforge.org", path.read_bytes())
        self.assertTrue((path.parents[1] / "THIRD_PARTY_LICENSES.md").is_file())

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_webgpu_request_reports_the_actual_path_and_keeps_the_save(self):
        run = self.call("replay", host="both", backend="webgpu", seed=1, size="800x450",
                        moments=["60", "150", "270"], inspect={"resume_at": 160},
                        plan=dict(steps=[dict(ticks=60), dict(ticks=90, x=100), dict(ticks=20, x=-100, dash=True),
                                         dict(ticks=40, x=-100), dict(ticks=60)]))
        native = [r for r in run["frames"] if r["host"] == "native"]
        web = [r for r in run["frames"] if r["host"] == "browser"]
        self.assertEqual([r["tick"] for r in web], [60, 150, 270])
        self.assertEqual([r["digest"] for r in native], [r["digest"] for r in web])
        for row in web:
            display = row["renderer"]
            if display["backend"] == "webgl2":
                self.assertTrue(display["fallback"])
                self.assertEqual(display["presentation"], "direct")
            else:
                self.assertEqual(display["backend"], "webgpu")
                self.assertIsInstance(display["adapter"], dict)
                self.assertIn(display["presentation"], ("direct", "bitmap", "readback"))
                if display["presentation"] == "readback":
                    self.assertIn("copy", display["retry"])
        self.assertTrue(run["inspect"]["checkpoint"]["browser"]["same_bytes"])
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_browser_motion_compares_the_actual_last_frame(self):
        args = dict(host="both", seed=19, plan={"steps": [dict(ticks=36, x=62), dict(ticks=40, z=-100)]},
                    moments=["036"], motion=12, inspect={"resume_at": 20})
        seen = self.call("replay", **args)
        native, browser = seen["frames"]
        self.assertEqual((native["tick"], browser["tick"]), (36, 36))
        self.assertEqual(native["digest"], browser["digest"])
        self.assertNotIn("motion", native)
        motion = browser["motion"]
        self.assertEqual((motion["from"], motion["to"], motion["frames"]), (12, 36, 12))
        self.assertEqual(motion["costs"]["intervalMs"]["n"], 11)
        self.assertEqual(motion["costs"]["cpuMs"]["n"], 12)
        models = motion["models"]
        self.assertLessEqual(models["minTriangles"], browser["renderer"]["triangles"])
        self.assertGreaterEqual(models["peakTriangles"], browser["renderer"]["triangles"])
        slowest = motion["gpu"]["slowest"]
        if motion["gpu"]["samples"]:
            self.assertIn(slowest["tick"], range(14, 37, 2))
            self.assertEqual(slowest["sceneMs"], motion["costs"]["sceneMs"]["max"])
            self.assertLessEqual(models["minTriangles"], slowest["triangles"])
            self.assertLessEqual(slowest["triangles"], models["peakTriangles"])
            self.assertLessEqual(slowest["triangles"], slowest["full_triangles"])
            self.assertLessEqual(slowest["calls"], models["peakCalls"])
            self.assertGreater(slowest["stageBytes"], 0)
        else:
            self.assertIsNone(slowest)
        self.assertTrue(seen["inspect"]["checkpoint"]["browser"]["same_bytes"])
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_browser_finds_the_same_first_field_as_blood_even_when_scores_match(self):
        args = dict(host="both", seed=41, plan={"steps": [dict(ticks=100)]},
                    operations=[dict(op="game", control="slide")])
        compare = {"steps": [dict(ticks=3), dict(ticks=7, z=50), dict(ticks=90, x=50)]}
        args["inspect"] = {"from": 11, "compare": compare}
        seen = self.call("replay", include_image=False, **args)
        self.assertIsNone(self.image)
        self.assertNotIn("frames", seen)
        comp = seen["inspect"]["comparison"]
        web = comp["browser"]
        self.assertTrue(web["matches_native"] and not web["limited"])
        self.assertEqual((web["through"], web["first_input_tick"]), (11, 4))
        self.assertEqual(web["first_state"], comp["first_state"])
        self.assertEqual((web["first_state"]["id"], web["first_state"]["field"]), (1, "objects[0].x"))
        self.assertEqual(web["first_state"]["left_score"], web["first_state"]["right_score"])
        self.assertNotIn("marks", comp)
        self.assertNotIn("snapshot", web)
        with_frames = self.call("replay", **args)
        self.assertEqual(len(with_frames["frames"]), 2)
        self.assertTrue(with_frames["digests_match"])
        self.assertEqual(seen["inspect"], with_frames["inspect"])
        for steps, tick in [([dict(ticks=100)], 100), ([dict(ticks=22)], 22)]:
            args["inspect"] = {"compare": {"steps": steps}}
            comp = self.call("replay", include_image=False, **args)["inspect"]["comparison"]
            self.assertTrue(comp["browser"]["matches_native"])
            self.assertEqual(comp["browser"]["through"], tick)
            self.assertNotIn("first_state", comp["browser"])
            self.assertEqual("plan_end" in comp, tick == 22)
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_pick_reports_panels_independently_of_geometry_in_a_small_browser(self):
        args = dict(host="browser", size="640x480", moments=["title", "12"], seed=1,
                    plan=dict(steps=[dict(ticks=12)]), pick=[45, 24])
        inspected = self.call("replay", **args)
        title, playing = [frame["pick"] for frame in inspected["frames"]]
        self.assertEqual(title["panels"], [])
        self.assertEqual([p["id"] for p in playing["panels"]], ["health"])
        self.assertEqual((playing["tick"], playing["width"], playing["height"]), (12, 640, 480))
        self.assertIsNone(playing["occluder"])
        self.assertIn("kind", playing["hit"])
        # Both bounds and pixel validation use the individual frame size.
        for small in ("638x480", "640x358", "640x361"):
            self.assertIn("640x360", self.call("replay", **(args | dict(size=small)), error=True))
        self.assertIn("0..639", self.call("replay", **(args | dict(pick=[640, 0])), error=True))

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_short_window_score_leaves_the_drone_in_view(self):
        # The public replay of the live timing test. A score of 0 used to
        # cover the red drone while pick still reported a visible solid.
        plan = dict(steps=[dict(ticks=60), dict(ticks=90, x=100), dict(ticks=20, x=-100, dash=True),
                           dict(ticks=40, x=-100), dict(ticks=60)])
        args = dict(host="browser", size="640x480", moments=["end"], plan=plan, seed=1)
        drone = self.call("replay", **args, pick=[485, 44, 5])["frames"][0]["pick"]
        self.assertEqual((drone["tick"], drone["hit"]["id"], drone["target"]["status"]), (270, 5, "visible"))
        self.assertEqual(drone["panels"], [])
        score = self.call("replay", **args, pick=[485, 24])["frames"][0]["pick"]
        self.assertEqual([p["id"] for p in score["panels"]], ["score_time"])
        self.assertLessEqual(score["panels"][0]["bottom"], 44)

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_a_purchase_is_the_same_on_the_desktop_and_in_the_browser(self):
        from test_web_shop import TRADE
        revision = self.call("patch", revision=self.base["revision"], operations=TRADE)["revision"]
        plan = {"steps": [{"ticks": 40}, {"ticks": 1, "pick": 1}, {"ticks": 9}, {"ticks": 1, "pick": 2}, {"ticks": 1}, {"ticks": 8, "pick": 3}, {"ticks": 60, "x": 70}]}
        args = dict(revision=revision, host="both", seed=9, plan=plan)
        # A save between two purchases continues with the same stock, and both hosts agree on every picture.
        seen = self.call("replay", moments=["40", "41", "51", "53", "end"], inspect={"from": 40, "count": 8, "resume_at": 45}, **args)
        self.assertTrue(seen["digests_match"])
        frames = {(f["host"], f["tick"]): f["digest"] for f in seen["frames"]}
        for tick in (40, 41, 51, 53, 120):
            self.assertEqual(frames["native", tick], frames["browser", tick], tick)
        later = self.call("replay", include_image=False, inspect={"from": 50, "count": 4}, **args)
        rows = {row["tick"]: row for row in seen["inspect"]["rows"] + later["inspect"]["rows"]}
        self.assertEqual([rows[t]["inventory"] for t in (40, 41, 50, 51, 53)], [[8, 0, 0, 0], [5, 1, 0, 0], [5, 1, 0, 0], [0, 1, 1, 0], [0, 1, 1, 0]])
        self.assertTrue(seen["inspect"]["checkpoint"]["browser"]["same_bytes"])
        # Without the picks the input differs first, by that name, and then the stock.
        idle = {"steps": [{"ticks": 120}]}
        comp = self.call("replay", include_image=False, inspect={"from": 41, "compare": idle}, **args)["inspect"]["comparison"]
        self.assertEqual((comp["first_input"]["field"], comp["first_input"]["tick"], comp["first_state"]["tick"]), ("pick", 41, 41))
        self.assertTrue(comp["browser"]["matches_native"])

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_browser_reports_a_host_disagreement_and_a_partial_comparison(self):
        import web_inspect
        real = web_inspect.frames
        steps = [dict(ticks=18)]
        args = dict(host="both", seed=11, plan={"steps": steps}, include_image=False,
                    inspect={"from": 0, "compare": {"steps": steps}})
        # Fault injection at the handoff only. Both players and the browser
        # checkpoint are real. The agent requested equal recordings.
        def changed(*pos, **opts):
            pair = dict(opts["pair"], alternate={"steps": [dict(ticks=7), dict(ticks=11, x=80)]})
            return real(*pos, **{**opts, "pair": pair})
        with patch.object(web_inspect, "frames", changed):
            result = self.call("replay", **args)["inspect"]["comparison"]
        self.assertTrue(result["same_state"])
        drift = result["browser"]
        self.assertFalse(drift["matches_native"])
        self.assertEqual((drift["host_mismatch"], drift["through"], drift["first_input_tick"]), ("right", 8, 8))
        self.assertEqual((drift["first_state"]["id"], drift["first_state"]["field"]), (1, "objects[0].x"))
        self.assertIn("warning", drift)
        long = {"steps": [dict(ticks=4100)]}
        seen = self.call("replay", host="browser", include_image=False, plan=long,
                         operations=[dict(op="game", time_limit=0), dict(op="edit", id=5, x=24)],
                         inspect={"compare": long})["inspect"]["comparison"]
        self.assertTrue(seen["same_state"] and seen["browser"]["matches_native"] and seen["browser"]["limited"])
        self.assertEqual((seen["through"], seen["browser"]["through"]), (4100, 4096))

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_browser_checkpoints_do_not_require_frames(self):
        args = dict(host="both", seed=19, plan={"steps": [dict(ticks=36, x=62), dict(ticks=40, z=-100)]},
                    inspect={"resume_at": 36})
        seen = self.call("replay", include_image=False, **args)
        self.assertIsNone(self.image)
        self.assertNotIn("frames", seen)
        resume = seen["inspect"]["checkpoint"]["browser"]
        self.assertTrue(resume["same_bytes"] and resume["same_state"] and resume["same_restart"])
        self.assertEqual(resume["before"], seen["inspect"]["rows"][0]["digest"])
        with_frames = self.call("replay", **args)
        self.assertEqual(len(with_frames["frames"]), 2)
        self.assertEqual(seen["inspect"], with_frames["inspect"])
        self.assertEqual(self.call("inspect")["revision"], self.base["revision"])

    @unittest.skipUnless((HOST.parent / ("player" + project.EXT)).is_file(), "Build bin/player")
    def test_play_check_and_export_agree_about_a_win_without_an_attack(self):
        """Shots from a spawner have no direction, but they defeat an enemy on the same spot."""
        spot = dict(x=6, z=-6, height=1, yaw=0, slot=1)
        foe = self.call("patch", revision=self.base["revision"], operations=[
            dict(op="game", win=["defeat"], attack="none"), dict(op="component", id=DRONE, role="scenery"),
            dict(op="add", name="Foe", **spot), dict(op="component", id=-1, role="enemy", health=1)])
        plan = {"steps": [{"ticks": 240}]}
        codes = lambda kind: [i["code"] for i in self.call("check")[kind]]
        self.assertEqual(codes("issues"), ["no_attack"])
        refused = self.call("export", target="native", revision=foe["revision"], replay=dict(plan, status="won"), error=True)
        self.assertIn("Winning needs enemies defeated, but the player has no attack.", refused)
        self.assertNotEqual(self.call("replay", plan=plan, include_image=False)["status"], "won")
        made = self.call("patch", revision=foe["revision"], operations=[
            dict(op="add", name="Shot", **{**spot, "x": 9}), dict(op="component", id=-1, role="shot", flags=["template"])])
        shot = max(i["id"] for i in self.call("inspect")["instances"])
        made = self.call("patch", revision=made["revision"], operations=[
            dict(op="add", name="Maker", **spot), dict(op="component", id=-1, role="spawner", link=shot, lift=3, period=5)])
        self.assertEqual((codes("issues"), sorted(codes("warnings"))), ([], ["no_attack", "no_effect"]))
        self.assertEqual(self.call("replay", plan=plan, include_image=False)["status"], "won")
        built = self.call("export", target="native", revision=made["revision"], replay=dict(plan, status="won"))
        self.assertTrue((self.library / built["player"]).is_file())

    @unittest.skipUnless((HOST.parent / ("player" + project.EXT)).is_file(), "Build bin/player")
    def test_spotlight_selection_and_file_inventory_survive_a_desktop_export(self):
        rev = self.call("patch", revision=self.base["revision"], operations=[
            dict(op="lamp", id=1, cone=74, tilt=65, height=175)])["revision"]
        plan = {"steps": [{"ticks": 48, "x": 100}]}
        for host in ("c", "blood"):
            with self.subTest(host=host):
                seen = self.call("replay", host="native", native_player=host, moments=["24"],
                                 plan=plan, shadow_lamp=1, revision=rev)
                light = seen["frames"][0]["shadow_lamp"]
                self.assertEqual((light["id"], light["status"]), (1, "active"))
                exported = self.call("export", target="native", host=host, revision=rev,
                                     replay=dict(plan, min_score=0), shadow_lamp=1)
                binary = self.library / exported["player"]
                self.assertEqual(exported["shadow_lamp"], 1)
                marker = binary.with_name("shadow-lamp.px")
                self.assertEqual(marker.read_bytes(), b"1\n")
                review = json.loads((binary.parent.parent / "REVIEW.json").read_bytes())
                self.assertIn("bin/shadow-lamp.px", review["files"])
                self.assertEqual(exported["checked"]["digest"], seen["digest"])

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_story_light_is_authored_once_in_both_players_and_exports(self):
        rev = self.call("patch", revision=self.base["revision"], operations=[
            dict(op="rules_clear"),
            dict(op="rule", index=0, event="start", action="light_night", value=5),
            dict(op="rule", index=1, event="time", count=3, action="flash"),
            dict(op="rule", index=2, event="time", count=7, action="light_start", value=1)])["revision"]
        plan = {"steps": [{"ticks": 108, "x": 25}]}
        cue = dict(start=12, duration=24, light=1, rain=80, fog=45, dark=35, cover=8)
        seen = self.call("replay", host="both", moments=["1", "31", "61", "96"], plan=plan,
                         revision=rev, weather_transition=cue)
        self.assertTrue(seen["digests_match"])
        for host in ("native", "browser"):
            frames = [f for f in seen["frames"] if f["host"] == host]
            self.assertEqual([f["story_light"]["share"] for f in frames], [0, 500, 1000, 1000])
            self.assertEqual([f["story_light"]["target"] for f in frames], ["night", "night", "night", "start"])
            self.assertEqual(frames[-1]["weather_transition"]["rain"], 80)
        for target, options in (("native", {"host": "c"}), ("native", {"host": "blood"}), ("browser", {"format": "folder"})):
            build = self.call("export", target=target, revision=rev, replay=dict(plan, min_score=0), **options)
            self.assertEqual(build["checked"]["digest"], seen["digest"])

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_lightning_brightens_the_picture_itself_and_reduced_motion_keeps_it_soft(self):
        """The numbers once said flash while neither desktop player drew it. Only pixels can tell."""
        rev = self.call("patch", revision=self.base["revision"], operations=[
            dict(op="rules_clear"), dict(op="rule", index=0, event="start", action="flash")])["revision"]
        args = dict(revision=rev, host="both", size="800x450", moments=["1", "9", "31", "61"], plan={"steps": [{"ticks": 64}]})
        for player in ("c", "blood"):
            hard = self.call("replay", native_player=player, **args)
            full = brightness(self.image, 2, 4)
            soft = self.call("replay", native_player=player, reduced_motion=True, **args)
            calm = brightness(self.image, 2, 4)
            self.assertTrue(hard["digests_match"] and soft["digests_match"] and soft["reduced_motion"])
            self.assertEqual(hard["digest"], soft["digest"])
            self.assertNotIn("reduced_motion", hard)
            for host, a, b in zip(("native", "browser"), full, calm):
                with self.subTest(player=player, host=host, full=a, calm=b):
                    self.assertGreater(a[0], 1.3 * a[3])
                    self.assertGreater(a[1], 1.15 * a[3])
                    self.assertAlmostEqual(a[2], a[3], delta=1)
                    # Never a sudden step: nothing at first, then a swell far below the full flash.
                    self.assertAlmostEqual(b[0], b[3], delta=1)
                    self.assertGreater(b[2], 1.03 * b[3])
                    self.assertLess(b[2], 1.25 * b[3])
        self.assertIn("include_image", self.call("replay", revision=rev, include_image=False, reduced_motion=True,
                                                 plan=args["plan"], error=True))

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_bursts_items_scenery_and_light_share_one_scene(self):
        """Actions 34 to 48 in one game. Each keeps its own number, state and picture on every player."""
        rule = lambda index, count, action, **more: dict(op="rule", index=index, event="time" if count else "start",
                                                         **(dict(count=count) if count else {}), action=action, **more)
        made = self.call("patch", revision=self.base["revision"], large_world=True, include_image=False, operations=[
            dict(op="rules_clear"), dict(op="streaming", wake=48, keep=False),
            dict(op="add", name="Mast", slot=0, x=6.5, z=3.25, height=6, yaw=0),
            rule(0, 0, "particle_burst", value="sparks_large"), rule(1, 0, "add_a", value=2), rule(2, 0, "light_night", value=3),
            rule(3, 3, "remove_scenery", object=-1, square=[0, 0]), rule(4, 5, "flash"),
            rule(5, 8, "restore_scenery", object=-1, square=[0, 0]), rule(6, 10, "light_start", value=2)])
        mast = made["added_ids"][0]
        args = dict(revision=made["revision"], plan={"steps": [{"ticks": 150}]})
        for player in ("c", "blood"):
            seen = self.call("replay", host="both", native_player=player, size="800x450", moments=["20", "50", "60", "150"], **args)
            self.assertTrue(seen["digests_match"])
            rows = {host: [f["story_light"] for f in seen["frames"] if f["host"] == host] for host in ("native", "browser")}
            self.assertEqual(rows["native"], rows["browser"])
            self.assertEqual([(r["from"], r["to"], r["share"]) for r in rows["native"]], [(0, 4, 527), (0, 4, 1000), (0, 4, 1000), (4, 0, 1000)])
            for shown in brightness(self.image, 2, 4):
                self.assertGreater(shown[2], 1.3 * shown[1])     # lightning over the night
                self.assertGreater(shown[3], 1.2 * shown[1])     # and the light of the level again
        look = lambda tick: self.call("replay", include_image=False, inspect={"from": tick, "count": 1}, **args)["inspect"]["rows"][0]
        start, gone, back = look(1), look(40), look(100)
        self.assertEqual([b["preset"] for b in start["particle_bursts"]["active"]], ["sparks_large"])
        self.assertEqual([r["object_id"] for r in gone["removed_scenery"]], [mast])
        self.assertFalse(back.get("removed_scenery"))
        self.assertEqual([row["inventory"][0] for row in (start, gone, back)], [2, 2, 2])

    @unittest.skipUnless(PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                         "Needs the web player and Chrome")
    def test_weather_is_visible_in_replay_and_portable_in_both_exports(self):
        rev = self.call("patch", revision=self.base["revision"], operations=[
            dict(op="lamp", id=1, cone=74, tilt=65, height=175)])["revision"]
        plan = {"steps": [{"ticks": 48, "x": 100}]}
        cue = dict(start=12, duration=24, light=2, rain=80, fog=45, dark=35, cover=8)
        args = dict(revision=rev, shadow_lamp=1, weather_transition=cue)
        seen = self.call("replay", host="both", moments=["1", "12", "24", "36"], plan=plan, **args)
        self.assertTrue(seen["digests_match"])
        for host in ("native", "browser"):
            frames = [f["weather_transition"] for f in seen["frames"] if f["host"] == host]
            self.assertEqual([f["status"] for f in frames], ["before", "active", "active", "complete"])
            self.assertEqual([f["share"] for f in frames], [0, 0, 500, 1000])
            self.assertEqual(frames[-1]["rain"], 80)
        for host in ("c", "blood"):
            build = self.call("export", target="native", host=host, replay=dict(plan, min_score=0), **args)
            binary = self.library / build["player"]
            self.assertEqual(build["weather_transition"], cue)
            self.assertEqual(binary.with_name("weather-transition.px").read_bytes(), b"12,24,2,80,45,35,8\n")
            review = json.loads((binary.parent.parent / "REVIEW.json").read_bytes())
            self.assertIn("bin/weather-transition.px", review["files"])
            self.assertEqual(build["checked"]["digest"], seen["digest"])
        web = self.call("export", target="browser", format="folder", replay=dict(plan, min_score=0), **args)
        folder = (self.library / web["player"]).parent
        manifest = json.loads((folder / "parallax-web.json").read_bytes())
        scene = json.loads((folder / manifest["scene"]).read_bytes())
        self.assertEqual(web["weather_transition"], cue)
        self.assertEqual(scene["weather_transition"], cue)
        self.assertIn("include_image", self.call("replay", include_image=False, plan=plan, error=True, **args))
        for bad in (dict(duration=0), dict(start=-1), dict(light=4), dict(rain=101), dict(dark=True),
                    dict(fog=-1), dict(cover=11), dict(cloud=0)):
            self.call("export", target="browser", revision=rev, weather_transition={**cue, **bad}, error=True)

    def test_replay_selects_the_recorded_desktop_player(self):
        args = dict(plan={"steps": [dict(ticks=180, z=-100)]}, moments=["0", "70", "end"])
        expected = "blood" if sys.platform == "linux" else "c"
        auto = self.call("replay", **args)
        self.assertEqual(auto["native_player"], expected)
        png = self.image
        for player in ("c", "blood"):
            seen = self.call("replay", native_player=player, **args)
            self.assertEqual(seen["native_player"], player)
            self.assertEqual(seen["frames"], auto["frames"])
            self.assertTrue(png and png == self.image)

    def test_the_starter_is_fair_and_plays_the_same_everywhere(self):
        styles = self.call("playtest")["styles"]
        self.assertEqual((styles["expert"]["win_rate"], styles["idle"]["win_rate"]), (100, 0))
        browser = PLAYER and bool(shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME"))
        seen = self.call("replay", pilot="expert", moments=["title", "120", "end"], host="both" if browser else "native")
        self.assertTrue(seen["digests_match"])
        self.assertEqual(struct.unpack(">II", self.image[16:24])[0], 966 if browser else 960)
        speed = self.call("profile", revision=self.base["revision"], shot="play", size="800x450")
        self.assertGreater(speed["frame_ms"]["median"], 0)
        self.assertGreaterEqual(speed["frames"], 200)
        self.assertIn("own ground and light", self.call("preview", shot="plan")["view"])
        above = self.image
        self.assertIn("editor", self.call("preview", shot="plan", focus_id=self.base["instances"][0]["id"])["view"])
        self.assertNotEqual(above, self.image)
        run = self.call("export", revision=self.base["revision"])
        self.assertEqual((run["checked"]["digest"], run["checked"]["status"]), (seen["digest"], "won"))
        self.assertFalse(self.call("inspect")["playtest"]["out_of_date"])
        built = self.library / "test" / run["player"].split("/", 1)[1]
        self.assertTrue(os.access(built, os.X_OK))
        self.assertEqual({p.suffix for p in (built.parents[1] / "project").rglob("*") if p.is_file()}, {".json", ".pxs", ".glb"})

    def test_a_player_with_other_rules_is_not_published(self):
        def other(sdk, candidate, built, *host):
            name = publish(sdk, candidate, built, *host)
            scene = built / "project/scene.pxs"
            scene.write_bytes(scene.read_bytes().replace(b"\n6 6 0 5\n0 55 ", b"\n6 6 0 5\n0 56 "))
            return name
        publish = project.export
        with patch.object(project, "export", other):
            self.assertIn("mismatch", self.call("export", revision=self.base["revision"], error=True))
        self.assertFalse(list((self.library / "test").glob("builds/*")))


class ConnectionTests(GameCase):
    def talk(self, *messages):
        """The real loop over a real pipe of bytes."""
        lines = b"".join(json.dumps(m).encode() + b"\n" if isinstance(m, dict) else m for m in messages)
        out, log = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(log):
            bridge.serve(io.BytesIO(lines))
        return [json.loads(line) for line in out.getvalue().splitlines()], log.getvalue()

    def test_no_fault_in_a_tool_ends_the_connection(self):
        huge = [{"name": "Big", "parts": [{"shape": "box", "size": [10 ** 400, 1, 1]}]}]
        inspect = tool("inspect", project="test")
        replies, log = self.talk(request("initialize"), tool("model_preview", project="test", models=huge),
                                 b"[" * 5000 + b"\n", b"9" * 5000 + b"\n", inspect)
        self.assertIn("result", replies[1], replies)
        self.assertIn("size[0] must be a number in [0.01, 100]", replies[1]["result"]["content"][0]["text"])
        self.assertEqual([r["error"]["code"] for r in replies[2:4]], [-32700] * 2)
        self.assertEqual(replies[4]["result"]["structuredContent"]["revision"], self.base["revision"])
        self.assertEqual(log, "")
        for fault in (KeyError("x"), AttributeError(f"in {self.library}"), OverflowError(), MemoryError(), AssertionError(),
                      SystemExit(3), ZeroDivisionError()):
            with self.subTest(repr(fault)[:20]), patch.object(project, "call", side_effect=[fault, ({"fine": 1}, None)]):
                replies, log = self.talk(request("initialize"), inspect, inspect)
                self.assertTrue(replies[1]["result"]["isError"])
                self.assertNotIn(str(self.library), json.dumps(replies[1]))
                self.assertEqual(replies[2]["result"]["structuredContent"], {"fine": 1})
                self.assertIn("Traceback", log)
        with patch.object(bridge.Server, "handle", side_effect=[TypeError(), {"id": 2}]):
            replies, log = self.talk(inspect, inspect)
            self.assertEqual((replies[0]["error"]["code"], replies[1]), (-32603, {"id": 2}))

    def test_a_newer_client_falls_back_to_this_protocol(self):
        """Revision 2026-07-28 probes with server/discover. Any error that it does not know means an older server."""
        replies, _ = self.talk(request("server/discover"), request("initialize", protocolVersion="2025-11-25"))
        self.assertNotIn(replies[0]["error"]["code"], range(-32099, -32019))
        self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-11-25")

    def test_missing_or_old_runtime_leaves_the_other_tools_alive(self):
        self.call("create", project="plain")
        old = self.library.parent / "old-play"
        old.write_text("#!/bin/sh\necho 'The gameplay runtime is not linked.' >&2\nexit 2\n")
        old.chmod(0o700)
        for path, reason in ((self.library / "nothing", "missing from this SDK"), (old, "does not match these tools")):
            real = game_scene.connect
            with patch.object(game_scene, "connect", lambda *_: real(path)):
                server = bridge.Server()
                server.handle(request("initialize"))

                def call(name, **args):
                    return server.handle(tool(name, **args))["result"]
                rev = call("inspect", project="plain")["structuredContent"]["revision"]
                edit = [{"op": "add", "x": 1, "z": 1, "height": 1, "yaw": 0}]
                self.assertFalse(call("patch", project="plain", revision=rev, operations=edit).get("isError"))
                for name, args in (("check", {}), ("inspect", {}), ("make_game", {"project": "plain"}),
                                   ("create", {"project": "new", "template": "game"})):
                    if name == "make_game":
                        args["revision"] = call("inspect", project="plain")["structuredContent"]["revision"]
                    text = call(name, **{"project": "test", **args})["content"][0]["text"]
                    self.assertIn(reason, text, name)
                    self.assertIn("make bin/play", text)
                ops = project.listing(server.tools)["project_patch"][1]["properties"]["operations"]["items"]["oneOf"]
                self.assertNotIn("component", [o["properties"]["op"]["enum"][0] for o in ops])
        project.connect(SDK)

    def test_operation_help_is_scoped_current_and_uses_live_validator(self):
        initial = self.call("inspect")
        listing = self.call("inspect", operation="list")
        self.assertEqual(listing["operations"], list(project.OPS))
        self.assertEqual(listing["limit"], 512)
        for op in listing["operations"]:
            row = self.call("inspect", operation=op)
            self.assertEqual(row["revision"], initial["revision"])
            self.assertEqual(row["fields"], project.OPS[op]["properties"])
            self.assertEqual(row["required"], project.OPS[op]["required"])
            self.assertLess(len(json.dumps(row)), 10000)
            self.assertNotIn("placements", row)
        speed = self.call("inspect", operation="component.speed")
        self.assertEqual(list(speed["fields"]), ["speed"])
        self.assertIn("0.1 m/s", speed["fields"]["speed"]["description"])
        self.assertIn("speed", speed["change_one_of"])
        self.assertEqual(self.call("inspect", operation="copy")["nonzero_one_of"], ["dx", "dz"])
        for selector in ("component.dx", "component.speed.unit", "../", "list.speed", "missing", ""):
            self.refuse("inspect", operation=selector)
        bad = dict(op="component", id=2, motion="patrol", dx=5, height=4)
        msg = self.refuse("patch", revision=initial["revision"], operations=[bad], dry_run=True)
        self.assertIn('operation="component"', msg)
        self.assertEqual(self.call("inspect"), initial)

    def test_compare_distinguishes_added_missing_and_reordered_firings(self):
        def compare(op):
            result = self.patch(op)
            return self.call("history", revision=result["revision"], snapshot=result["snapshot"],
                             plan={"steps": [{"ticks": 4}]})["replay"]["first_action"]

        add = dict(op="rule", event="start", action="score", value=1)
        self.patch(dict(op="rules_clear"), dict(add, index=0), dict(add, index=1))
        a, b = [row["rule_id"] for row in self.call("inspect")["game"]["rules"]]
        missing = compare(dict(op="rule", index=0, rule_id=a, event="score", count=99))
        self.assertIsNone(missing["after"])
        self.assertEqual(missing["before"]["rule_id"], a)
        added = compare(dict(add, index=0, rule_id=a))
        self.assertIsNone(added["before"])
        self.assertEqual(added["after"]["rule_id"], a)
        moved = compare(dict(op="rule", index=0, rule_id=a, to=1))
        self.assertEqual([moved[k]["rule_id"] for k in ("before", "after")], [a, b])

    def test_compare_saved_actions_and_outcomes_under_the_same_inputs(self):
        plan = {"steps": [{"ticks": 80}]}
        self.patch({"op": "rules_clear"}, {"op": "rule", "index": 0, "event": "start", "action": "score", "value": 3})
        key = self.call("inspect")["game"]["rules"][0]["rule_id"]
        changed = self.patch({"op": "rule", "index": 0, "rule_id": key, "value": 8})
        args = {k: changed[k] for k in ("revision", "snapshot")}
        data = self.call("history", **args, plan=plan, seed=26)["replay"]
        self.assertEqual(data["first_outcome"], dict(tick=1, field="score", before=3, after=8))
        self.assertEqual(data["first_action"]["before"]["rule_id"], key)
        self.assertEqual(data["first_action"]["after"]["value"], 8)
        now = self.call("replay", plan=plan, seed=26, inspect={"from": 1}, include_image=False)
        self.assertEqual(now["inspect"]["rows"][0]["actions"][0]["rule_id"], key)
        self.assertEqual(now["digest"], data["after"]["digest"])
        self.refuse("history", **args, seed=3)
        self.refuse("history", **args, plan={"steps": [{"ticks": 72000}, {"ticks": 1}]})
        self.assertEqual(args["revision"], self.call("inspect")["revision"])
        tint = self.patch({"op": "lamp", "id": GEM, "colour": "#abcdef"})
        self.refuse("history", **args, plan=plan)
        same = self.call("history", revision=tint["revision"], snapshot=tint["snapshot"], plan=plan)["replay"]
        self.assertNotIn("first_action", same)
        self.assertNotIn("first_outcome", same)

    def test_published_schemas_carry_ranges_units_and_names_once(self):
        tools = self.server.handle(request("tools/list"))["result"]["tools"]
        by_name = {t["name"]: t["inputSchema"]["properties"] for t in tools}
        ops = {o["properties"]["op"]["enum"][0]: o["properties"]
               for o in by_name["project_patch"]["operations"]["items"]["oneOf"]}
        speed = ops["component"]["speed"]
        self.assertEqual((speed["minimum"], speed["maximum"]), (0, 500))
        self.assertIn("0.1 m/s", speed["description"])
        self.assertNotIn("default", ops["component"]["role"])
        self.assertNotIn("", ops["game"])
        self.assertIn("project_patch", by_name["project_merge"]["operations"]["description"])
        self.assertNotIn("oneOf", json.dumps(by_name["project_merge"]))
        self.assertIn("player", by_name["project_query"]["role"]["enum"])
        self.assertEqual(by_name["project_replay"]["native_player"]["enum"], ["blood", "c"])
        for tool in ("project_export", "project_replay"):
            self.assertEqual(by_name[tool]["backend"]["enum"], ["webgl2", "webgpu"])
            self.assertEqual((by_name[tool]["gpu_cull"], by_name[tool]["gpu_light"]), ({"type": "boolean"},) * 2)
        self.assertEqual(by_name["project_replay"]["visibility"]["minimum"], 0)
        self.assertEqual(by_name["project_export"]["gpu_effects"], {"type": "boolean"})
        self.assertEqual(by_name["project_replay"]["gpu_effects"], {"type": "boolean"})
        motion = by_name["project_replay"]["motion"]
        self.assertEqual((motion["minimum"], motion["maximum"]), (1, 240))
        self.assertLess(len(json.dumps(tools, separators=(",", ":"))), 70000)  # As the server sends it.
        # Optional systems are one text each, with every field and its range. Their rules in full stay with the server.
        joints, full = ops["joints"], project.OPS["joints"]["properties"]
        self.assertEqual(set(joints), {"op"})
        for field in full.keys() - {"op"}:
            self.assertRegex(joints["op"]["description"], rf"\b{field} (ID|-?\d+\.\.-?\d+|true\|false|\w+\|)")
        self.refuse("patch", revision=self.base["revision"], operations=[{"op": "joints", "index": 0, "nonsense": 1}])
        # Copied values are published without their pattern, and still refused when they are wrong.
        self.assertEqual((by_name["project_patch"]["revision"], by_name["project_patch"]["project"]), ({"type": "string"},) * 2)
        self.assertEqual(by_name["project_history"]["snapshot"], {"type": "string"})
        self.assertEqual(by_name["project_history"]["before"], {"type": "string"})
        self.assertEqual(by_name["project_history"]["offset"]["maximum"], 4096)
        self.assertIn("pattern", by_name["project_create"]["project"])
        self.assertIn("pattern", by_name["project_add_asset"]["sha256"])
        for fact in ("800x450", "2560x1440", "include_image=true"):
            self.assertIn(fact, by_name["project_replay"]["size"]["description"])
        self.assertTrue(all(row["op"]["enum"] == [tag] for tag, row in ops.items()))
        self.refuse("patch", revision="latest", operations=[{"op": "light", "sun": 3}])

    def test_each_role_gets_the_tools_it_can_be_trusted_with(self):
        look = {"project_check", "project_playtest", "project_replay", "project_model_preview", "project_inspect"}
        change = {"project_model", "project_character", "project_animation", "project_make_game", "project_create",
                  "project_patch", "project_show", "project_export"}
        for flags, has, lacks in (({"PARALLAX_PROPOSALS_ONLY": "1", "PARALLAX_REVIEW_LEAD": "1"},
                                   look | {"project_propose"}, change | {"project_decide"}),
                                  ({}, look | change | {"project_propose"}, {"project_decide"}),
                                  ({"PARALLAX_REVIEW_LEAD": "1"}, look | change | {"project_decide"}, set())):
            with patch.dict(os.environ, flags):
                server = bridge.Server()
            server.handle(request("initialize"))
            shown = {t["name"]: t["annotations"] for t in server.handle(request("tools/list"))["result"]["tools"]}
            self.assertLessEqual(has, shown.keys())
            self.assertFalse(lacks & shown.keys())
            row = {"1": "Worker", None: "Trusted author"}[flags.get("PARALLAX_PROPOSALS_ONLY")]
            if not flags or row == "Worker":
                count = re.search(rf"\| {row} \|.*?\| (\d+)", (SDK / "tools/MCP.md").read_text(encoding="utf-8"))
                self.assertEqual(int(count[1]), len(shown), "Update the tool count in MCP.md")
            self.assertTrue(all(shown[name]["readOnlyHint"] for name in look))
            self.assertFalse(any(shown[name]["readOnlyHint"] for name in change & shown.keys()))
            for name in lacks:
                reply = server.handle(tool(name.removeprefix("project_"), project="test", revision=self.base["revision"]))
                self.assertTrue("error" in reply or reply["result"].get("isError"), name)

    def test_query_by_game_role(self):
        found = self.call("query", role="pickup")["matches"]
        self.assertEqual([m["name"] for m in found], ["Gem 1", "Gem 2", "Gem 3"])


if __name__ == "__main__":
    unittest.main()
