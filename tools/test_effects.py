"""Effects of the author's own: a shield hit, a hit and a miss each answer with their own, alike on both players."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SDK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SDK / "tools"))
import game_tools  # noqa: E402
import parallax_mcp as bridge  # noqa: E402
import project_mcp as project  # noqa: E402
from test_project_mcp import tool  # noqa: E402

NODE = shutil.which("node")

COUNTS = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {CARRY,Game,initPlay} from './browser/play/host.js';
import {player,readPlan} from './browser/play/plan.js';
const [file,plan,next]=process.argv.slice(1),bytes=new Uint8Array(readFileSync(file));
const open=initPlay(new Uint8Array(readFileSync('browser/play/play.wasm')));
const steps=readPlan(JSON.parse(readFileSync(plan,"utf8"))),controls=player(steps),out=[];
const carry=new Uint8Array(CARRY),game=new Game(open,bytes,1,carry);
const drawn=()=>{
  const rows=game.flights(false);
  if(!rows)return 0;
  assert.ok(rows.data.slice(0,rows.count*10).every(Number.isFinite));
  return rows.count;
};
while(game.tick<steps.ticks){
  const c=controls(game.tick);
  game.advance(c.x,c.z,c.buttons);
  out.push({tick:game.tick,...game.effectCounts(),drawn:drawn(),digest:game.digest()});
}
// Leaving in the middle of an effect: a save, a restart and another level take it out of the air.
const last=game.effectCounts(),saved=game.save(),same=game.digest();
assert.ok(last.particles>0);
assert.ok(game.load(saved));
assert.equal(game.digest(),same);
assert.deepEqual([game.effectCounts().cleared,game.effectCounts().particles,drawn()],[last.particles,0,0]);
game.restart();
assert.deepEqual([game.effectCounts().cleared,drawn()],[0,0]);
const again=player(steps);
while(game.effectCounts().particles===0){const c=again(game.tick);game.advance(c.x,c.z,c.buttons);}
const left=game.effectCounts().particles;
game.enter(new Uint8Array(readFileSync(next)),carry);
assert.deepEqual([game.effectCounts().cleared,drawn()],[left,0]);
game.dispose();
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE and all((SDK / "bin" / (name + project.EXT)).is_file() for name in ("parallax", "forge", "play", "character")),
                     "Needs Node, bin/parallax, bin/play, bin/forge and bin/character")
class Effects(unittest.TestCase):
    """The player stands at (0,0). A turret fires at them, an enemy waits to the east and a wall to the west."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        (self.work / "library").mkdir()
        for change in (patch.object(project, "render", lambda *a, **k: None),
                       patch.dict(os.environ, {"PARALLAX_PROJECTS": str(self.work / "library")})):
            change.start()
            self.addCleanup(change.stop)
        self.server = bridge.Server()
        self.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        self.root = self.work / "library/Range"
        self.call("create", template="game", world="grid")

    def call(self, name, /, **args):
        if name not in ("create", "inspect"):
            args.setdefault("revision", project.Project(self.root).revision)
        result = self.server.handle(tool(name, project="Range", **args))["result"]
        self.assertFalse(result.get("isError"), result["content"][0]["text"][:600])
        return result["structuredContent"]

    def refused(self, *operations):
        result = self.server.handle(tool("patch", project="Range", revision=project.Project(self.root).revision, operations=list(operations)))["result"]
        self.assertTrue(result.get("isError"))
        return result["content"][0]["text"]

    def build(self):
        first = len(self.call("inspect")["game"]["rules"])
        rules = [dict(op="rule", index=first + i, event=event, action="particle_burst", value=f"effect_{i + 1}")
                 for i, event in enumerate(("blocked", "struck", "missed"))]
        # A rule cannot start what no row describes.
        self.assertIn("effect 1", self.refused(rules[0]))
        ids = self.call("patch", operations=[
            {"op": "edit", "id": 1, "x": 0, "z": 0},
            dict(op="add", x=-9, z=40, height=1, yaw=0), dict(op="component", id=-1, role="shot", flags=["template"], value=1),
            dict(op="add", x=0, z=-12, height=2, yaw=0), dict(op="component", id=-2, role="turret", link=-1, range=300, period=10),
            dict(op="add", x=7, z=0, height=2, yaw=0), dict(op="component", id=-3, role="enemy", health=99),
            dict(op="add", x=-7, z=0, height=3, yaw=0), dict(op="component", id=-4, role="wall"),
            dict(op="add", x=0, z=0, height=1, yaw=0), dict(op="component", id=-5, role="power", value=2, flags=["respawns"], period=8),
            dict(op="game", attack="shoot", shot=-1, health=99, win=[], shot_cooldown=30),
            dict(op="effects", index=0, effect=1, material="glow", colour="#59c8ff", count=18, life=45, speed=60, spread=75, trail=2),
            dict(op="effects", index=1, effect=2, material="spark", colour="#ffb040", later="#ff3010", count=16, spread=50),
            dict(op="effects", index=2, effect=3, material="smoke", colour="#8a7a68", count=10, life=80, speed=12, gravity=-5, bright=60, seed=7),
            *rules, dict(op="rule", index=first + 3, event="time", count=600, action="win")])["added_ids"]
        return ids, first

    def pack(self):
        payload, issues = game_tools.pack(SDK, project.Project(self.root), self.work)
        self.assertEqual(issues, [])
        return payload

    def watch(self, payload, plan, ticks):
        """Every tick of a run, eight at a time as bin/play gives them."""
        def look(start):
            return game_tools.play(SDK, "inspect", payload, plan, "--from", start, "--count", min(8, ticks + 1 - start))["rows"]
        with ThreadPoolExecutor(3) as pool:
            return [row for rows in pool.map(look, range(1, ticks + 1, 8)) for row in rows]

    def test_a_shield_a_hit_and_a_miss_answer_with_their_own_effect(self):
        (_, turret, enemy, wall, _), first = self.build()
        # Standing still the player turns to the enemy. Walking to the wall they fire at the wall.
        steps = [dict(ticks=2, x=100), dict(ticks=420, action=True), dict(ticks=170, x=-20, action=True)]
        plan = self.work / "plan.json"
        plan.write_text(json.dumps({"steps": steps}))
        rows = self.watch(self.pack(), plan, 592)
        began = [{**e, "from_x": e["x"] - row["player"]["x"], "from_z": e["z"] - row["player"]["z"]}
                 for row in rows for e in row.get("effects", {}).get("active", []) if e["tick"] == row["tick"]]
        kinds = {kind: [e for e in began if e["blow"] == kind] for kind in ("blocked", "struck", "missed")}
        rule_ids = project.Project(self.root).scene.game.rule_ids
        for i, (kind, found) in enumerate(kinds.items()):
            self.assertGreaterEqual(len(found), 2, (kind, began))
            self.assertEqual({(e["rule"], e["effect"]) for e in found}, {(first + i, i + 1)}, kind)
            # An agent sees the same, with the lasting number of the rule.
            seen = self.call("replay", plan={"steps": steps}, include_image=False, inspect={"from": found[0]["tick"], "count": 1})
            effects = seen["inspect"]["rows"][0]["effects"]
            same = {k: v for k, v in found[0].items() if k[:5] != "from_"}
            self.assertIn({**same, "rule_id": rule_ids[first + i]}, effects["active"])
        # Each lies on the side from which the blow came: the turret stands to the north, the player between enemy and wall.
        self.assertTrue(all(e["from_z"] < -.2 and abs(e["from_x"]) < .6 for e in kinds["blocked"]), kinds["blocked"])
        self.assertTrue(all(e["object_id"] == enemy and 4 < e["x"] < 7 for e in kinds["struck"]), kinds["struck"])
        self.assertTrue(all(-7 < e["x"] < -4 for e in kinds["missed"]), kinds["missed"])
        # A fixed seed looks the same each time, seed 0 does not.
        self.assertEqual(len({e["seed"] for e in kinds["missed"]}), 1)
        self.assertGreater(len({e["seed"] for e in kinds["struck"]}), 1)
        self.assertTrue(all(row["effects"]["particles"] <= row["effects"]["budget"] == 96 for row in rows if "effects" in row))
        # The scene keeps names, and a row can change alone.
        self.assertEqual(self.call("inspect")["game"]["rules"][first]["value"], "effect_1")
        self.call("patch", operations=[dict(op="effects", index=0, count=20)])
        row = self.call("inspect")["game"]["systems"]["effects"][0]
        self.assertEqual((row["effect"], row["count"], row["material"], row["trail"]), (1, 20, "glow", 2), row)
        # What a rule still starts cannot go, and more than the budget is an issue to mend.
        self.assertIn("effect 3", self.refused(dict(op="effects", index=2, remove=True)))
        self.assertTrue(self.call("check")["ok"])
        heavy = self.call("check", operations=[dict(op="effects", index=0, count=32, trail=5)])
        self.assertEqual([i["code"] for i in heavy["issues"]], ["effect_budget"], heavy["issues"])

    @unittest.skipUnless(os.getenv("PARALLAX_MCP_GL_TEST") == "1" and (SDK / "bin" / ("player" + project.EXT)).is_file()
                         and (os.getenv("PARALLAX_CHROME") or shutil.which("google-chrome-stable")),
                         "Set PARALLAX_MCP_GL_TEST=1. Needs both desktop players and Chrome.")
    def test_shield_break_shot_direction_and_hit_read_across_four_renderers(self):
        try:
            from PIL import Image, ImageStat
        except ImportError:
            self.skipTest("Needs Pillow")
        self.build()
        plan = self.work / "plan.json"
        plan.write_text(json.dumps({"steps": [dict(ticks=2, x=100), dict(ticks=420, action=True)]}))
        # In this view the protected player stands in the middle. They hit
        # the eastern enemy at 47 and block the northern turret at 284.
        def frames(ticks):
            ref = None
            args = SDK, project.Project(self.root), self.pack(), plan, 1, list(map(str, ticks)), (960, 540), self.work
            for host in ("c", "blood", "webgl2", "webgpu"):
                if host.startswith("web"):
                    data = game_tools.browser_frames(*args, backend=host)
                else:
                    data = game_tools.native_frames(*args, player=host)
                shots, state = {}, []
                for row, raw in data:
                    if host.startswith("web"):
                        self.assertEqual(row["renderer"]["backend"], host)
                    state.append((row["tick"], row["digest"]))
                    with Image.open(io.BytesIO(raw)) as im:
                        shots[row["tick"]] = im.convert("RGB")
                self.assertEqual(list(shots), ticks, host)
                if ref is None:
                    ref = state
                self.assertEqual(state, ref, host)
                yield host, shots

        def pixels(frame, area, test):
            left, top, right, bottom = area
            rgb = frame.load()
            return sum(test(*rgb[x, y]) for y in range(top, bottom) for x in range(left, right))

        # Broad colour ranges and a patch of the helmet away from the shot.
        # Avoid the HUD, shadows and the pickup's temporary ground ring.
        for host, shots in frames([24, 48, 282, 285]):
            light = [ImageStat.Stat(shots[t].crop((761, 232, 787, 249))).mean[1] for t in (24, 48)]
            self.assertGreater(light[1] - light[0], 60, host)

            def rim(t):
                return pixels(shots[t], (423, 244, 440, 280), lambda r, g, b: b > 175 and b > r + 44 and b > g + 15)

            self.assertGreater(rim(282), 100, host)
            self.assertLess(rim(285), 30, host)
            self.assertGreater(pixels(shots[282], (601, 258, 673, 267),
                                      lambda r, g, b: r > 120 and g > 100 and b < r - 26), 110, host)

        self.call("patch", operations=[dict(op="game", camera="first_person")])
        for host, shots in frames([283, 284, 285, 289]):
            # The incoming projectile fills the lower edge. Its trail must
            # not paint the screen red after a block with no health loss.
            def red(t):
                return pixels(shots[t], (0, 535, 960, 536), lambda r, g, b: r > 190 and r > g + 32 and r > b + 30)

            self.assertGreater(red(283), 120, host)
            for tick in (284, 285, 289):
                self.assertLess(red(tick), 30, (host, tick))

    def test_repeated_hits_count_what_gives_way_and_both_players_agree(self):
        self.build()
        # Every shot asks for 60 particles, so the second one ends the first.
        self.call("patch", operations=[dict(op="effects", index=1, count=20, trail=2, life=100), dict(op="game", shot_cooldown=12)])
        payload, plan, after = self.pack(), self.work / "plan.json", self.work / "after.pxg"
        plan.write_text(json.dumps({"steps": [dict(ticks=2, x=100), dict(ticks=478, action=True)]}))
        after.write_bytes(payload.read_bytes())
        native = {row["tick"]: row for row in self.watch(payload, plan, 480)}
        answer = subprocess.run([NODE, "--no-addons", "--input-type=module", "-e", COUNTS, payload, plan, after],
                                cwd=SDK, timeout=90, capture_output=True, text=True)
        self.assertEqual(answer.returncode, 0, answer.stderr[-1500:])
        browser = json.loads(answer.stdout)
        self.assertEqual(len(browser), len(native))
        keys = ("added", "particles", "dropped", "asked_in_all", "dropped_in_all")
        for theirs in browser:
            mine = native[theirs["tick"]]
            if "effects" in mine:
                self.assertEqual({k: theirs[k] for k in keys}, {k: mine["effects"][k] for k in keys}, theirs["tick"])
                self.assertEqual(theirs["active"], len(mine["effects"]["active"]))
            else:
                self.assertEqual((theirs["particles"], theirs["dropped"]), (0, 0))
            self.assertLessEqual(theirs["drawn"], theirs["particles"])
        end = browser[-1]
        self.assertGreater(end["dropped_in_all"], 600, end)
        self.assertLess(end["dropped_in_all"], end["asked_in_all"])
        report = game_tools.play(SDK, "replay", payload, plan, "--seed", 1)
        self.assertEqual(report["digest"], end["digest"])


if __name__ == "__main__":
    unittest.main()
