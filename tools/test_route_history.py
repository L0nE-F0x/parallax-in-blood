"""A streamed Valley road, one in-place edit, two save hosts and one undo.

Build bin/parallax, bin/play, bin/forge and bin/character. Node runs the shipped Wasm rules.
Set PARALLAX_ROUTE_PROOF to a fresh directory to keep the disposable library and reports.
Set PARALLAX_MCP_GL_TEST=1 to also play the matched desktop and browser frames.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import parallax_mcp as bridge
import project_mcp as project
import regions
import starter_games
import web_export
from test_project_mcp import request, tool

SDK = bridge.ROOT
GL = os.getenv("PARALLAX_MCP_GL_TEST") == "1"
NODE = shutil.which("node")

# The same read hook as play_check.mjs, using the actual folder export.
BROWSER = r"""
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {replay} from './browser/play/replay.mjs';
import {initPlay} from './browser/play/host.js';
import {openWorld} from './browser/play/world.js';
const [dir,planFile,resume,reject]=process.argv.slice(1);
const read=file=>new Uint8Array(readFileSync(join(dir,'web',file)));
const data=file=>JSON.parse(Buffer.from(read(file)));
const scene=data(data('parallax-web.json').scene);
const land=await openWorld(scene.land,{read});
await land.whole();
const open=initPlay(read(scene.wasm)),game=read(scene.payload),plan=JSON.parse(readFileSync(planFile));
const run=options=>replay(open,game,plan,{worlds:[land],seed:1,trace:1,...options});
const {saved,report}=run({saveAt:300});
assert.deepEqual(Buffer.from(saved),readFileSync(join(dir,'native.sav')));
writeFileSync(join(dir,'wasm.sav'),saved);
if(reject)assert.throws(()=>run({resume:readFileSync(reject)}),/does not belong/);
const continued=run({resume:readFileSync(resume)}).report;
assert.equal(continued.digest,report.digest);
assert.deepEqual(continued.trace,report.trace.filter(row=>row.tick>300));
console.log(JSON.stringify(report));
"""

CAMPAIGN = r"""
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {replay} from './browser/play/replay.mjs';
import {initPlay} from './browser/play/host.js';
import {openWorld} from './browser/play/world.js';
const [dir,planFile,at]=process.argv.slice(1);
const read=file=>new Uint8Array(readFileSync(join(dir,'web',file)));
const data=file=>JSON.parse(Buffer.from(read(file)));
const scene=data(data('parallax-web.json').scene);
const worlds=[];
for(const part of scene.levels){const land=await openWorld(part.land,{read});await land.whole();worlds.push(land);}
const open=initPlay(read(scene.wasm)),game=read(scene.payload),plan=JSON.parse(readFileSync(planFile));
const run=options=>replay(open,game,plan,{worlds,seed:1,...options});
const {saved,report}=run({saveAt:at,trace:1});
const native=new Uint8Array(readFileSync(join(dir,`native-${at}.sav`)));
assert.deepEqual(Buffer.from(saved),Buffer.from(native));
writeFileSync(join(dir,`wasm-${at}.sav`),saved);
assert.equal(run({resume:native}).report.digest,report.digest);
for(const spot of [60,200,400,native.length-9]){
  const bad=native.slice();bad[spot]^=0x55;
  assert.throws(()=>run({resume:bad}),'damaged at '+spot);
}
console.log(JSON.stringify(report));
"""


class Memory:
    """What a save holds about a large world: who is awake and where, and the rows about those that were left changed."""

    def __init__(self, data):
        world = len(data) - 14136               # the only system, at the end
        state = world - 4 - 41512
        who = struct.unpack_from("<128I", data, world + 48)
        self.awake = {}
        for i, one in enumerate(who):
            x, _, z, _, _, ident = struct.unpack_from("<5dI", data, state + 72 + 56 * i)
            if one:
                self.awake[ident] = (x, z)
        self.forgotten = struct.unpack_from("<I", data, len(data) - 256 * 40 - 1024 - 4)[0]
        rows = [struct.unpack_from("<IiII3d", data, len(data) - 40 * (256 - k)) for k in range(256)]
        self.left = {row[0] for row in rows if row[0]}
        self.important = sum(row[3] for row in rows)


@unittest.skipUnless(NODE and all((SDK / "bin" / (name + project.EXT)).is_file()
                                 for name in ("parallax", "forge", "play", "character")), "Needs Node, bin/parallax, bin/play, bin/forge and bin/character")
class StreamedCampaign(unittest.TestCase):
    """Two levels in one streamed world that remembers. Both hosts must agree on every tick and every byte of a save."""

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
        self.root = self.work / "library/Trail"
        self.call("create", template="game", world="grid")

    def call(self, name, /, **args):
        if name not in ("create", "inspect"):
            args.setdefault("revision", project.Project(self.root).revision)
        result = self.server.handle(tool(name, project="Trail", **args))["result"]
        self.assertFalse(result.get("isError"), result["content"][0]["text"][:600])
        return result["structuredContent"]

    def test_a_world_that_remembers_plays_alike_on_both_hosts(self):
        def add(x, z, height=1, **more):
            return {"op": "add", "x": x, "z": z, "height": height, "yaw": 0, **more}
        # Gems, foes and thorns along 300 m, and a tree that a rule takes away for good.
        kinds = [add(-9, 40), dict(op="component", id=-1, role="pickup", flags=["template"], value=5),
                 add(-7, 40, 2), dict(op="component", id=-2, role="enemy", flags=["template"], health=1, speed=20, range=60),
                 add(-5, 40), dict(op="component", id=-3, role="hazard", flags=["template"], value=1)]
        trail = [add(4 + 3 * i, 8 + (i % 3 - 1) * .5, acts=-1 if i < 68 else -2 - i % 2) for i in range(84)]
        tree = add(20, 20, 6)
        rules = [r["rule_id"] for r in self.call("inspect")["game"]["rules"]]
        start = len(rules)
        done = self.call("patch", operations=[
            *kinds, *trail, tree, dict(op="streaming", wake=32, keep=True),
            dict(op="game", bound_x=0, bound_z=0, health=99, win=[]),
            dict(op="rule", index=start, event="collected", subject=-5, count=1, action="remove_scenery", object=-88, square=[0, 0]),
            dict(op="rule", index=start + 1, event="time", count=600, action="win")], large_world=True)
        self.assertEqual(len(done["added_ids"]), 88)
        self.call("level", action="copy", level=1, name="Again")
        now = project.Project(self.root)
        self.assertEqual(len(now.levels), 2)
        self.assertEqual(*[path.with_suffix(".world").joinpath("index.pxr").read_bytes() for _, path, _ in now.levels])
        payload, issues = game_tools.pack(SDK, now, self.work)
        self.assertEqual(issues, [])
        plan = self.work / "plan.json"
        way = [dict(ticks=5400, x=100), dict(ticks=1900, x=-100)]
        plan.write_text(json.dumps({"levels": [{"steps": way}, {"steps": [dict(ticks=2400, x=100)]}]}))
        worlds = project.world_module().folders(now)
        def play(*options):
            return game_tools.play(SDK, "replay", payload, plan, "--seed", 1, *worlds, *options)
        native = play("--trace", 1)
        first, second = native["levels"]
        self.assertEqual(first["status"], "won")
        self.assertGreater(first["score"], 200, {k: v for k, v in first.items() if k != "trace"})
        # The world remembers: the same road has nothing left to collect.
        self.assertEqual(second["score"], 0, second)
        self.agree(now, payload, plan, native, ("1-2400", "2-900"))

    def test_more_things_change_than_a_world_remembers(self):
        """398 foes run from the player. On the way back the important one is where it was left, and the plain one at home."""
        def add(x, z, height=1, **more):
            return {"op": "add", "x": x, "z": z, "height": height, "yaw": 0, **more}
        shy = dict(op="component", role="enemy", motion="flee", health=1, speed=20, range=80)
        rules = self.call("inspect")["game"]["rules"]
        made = self.call("patch", operations=[
            add(-9, 40), {**shy, "id": -1, "flags": ["template", "important"]},
            add(-7, 40), {**shy, "id": -2, "flags": ["template"]},
            add(6, 4, acts=-1), add(6, 12, acts=-2),
            *[add(14 + 4 * (i // 6), 8 + 2 * (i % 3 + 1) * (1 if i % 6 < 3 else -1), acts=-2) for i in range(396)],
            dict(op="streaming", wake=24, keep=True), dict(op="game", bound_x=0, bound_z=0, health=99, win=[]),
            dict(op="rule", index=len(rules), event="time", count=1000, action="win")], large_world=True)["added_ids"]
        self.call("level", action="copy", level=1, name="Again")
        now = project.Project(self.root)
        payload, issues = game_tools.pack(SDK, now, self.work)
        self.assertEqual(issues, [])
        plan = self.work / "plan.json"
        plan.write_text(json.dumps({"levels": [{"steps": [dict(ticks=5800, x=100), dict(ticks=5400, x=-100), dict(ticks=800)]},
                                               {"steps": [dict(ticks=60)]}]}))
        native = game_tools.play(SDK, "replay", payload, plan, "--seed", 1, "--trace", 1, *project.world_module().folders(now))
        there, again = native["levels"]
        self.assertEqual(there["status"], "won")
        self.agree(now, payload, plan, native, ("1-5800", "1-11900", "2-1"))
        full, back, later = (Memory((self.work / f"native-{at}.sav").read_bytes()) for at in ("1-5800", "1-11900", "2-1"))
        first, second = made[2:4]
        # Far away the memory is full and holds the first foe, but not the second.
        self.assertEqual((len(full.left), full.important), (256, 1))
        for memory in (back, later):
            self.assertGreater(math.dist(memory.awake[first], (6, 4)), 1)
            self.assertLess(math.dist(memory.awake[second], (6, 12)), .1)
        self.assertGreaterEqual(full.forgotten, 1)
        self.assertEqual([there["forgotten"], again["forgotten"]], [back.forgotten, later.forgotten])
        self.assertEqual(game_tools.forgotten(there), {"forgotten": back.forgotten})

    def agree(self, now, payload, plan, native, moments):
        """The exported game plays this plan alike at every tick, and saves cross over both ways."""
        worlds = project.world_module().folders(now)

        def play(*options):
            return game_tools.play(SDK, "replay", payload, plan, "--seed", 1, *worlds, *options)
        web_export.build_game(SDK, now, payload, self.work / "web/index.html", "folder")
        for at in moments:
            play("--save-at", at, "--state", self.work / f"native-{at}.sav")
            answer = subprocess.run([NODE, "--no-addons", "--input-type=module", "-e", CAMPAIGN, self.work, plan, at],
                                    cwd=SDK, timeout=90, capture_output=True, text=True)
            self.assertEqual(answer.returncode, 0, answer.stderr[-1500:])
            report = json.loads(answer.stdout)
            for mine, theirs in zip(native["levels"], report["levels"], strict=True):
                for key in ("ticks", "score", "status", "at", "digest", "trace"):
                    self.assertEqual(theirs[key], mine[key], (at, key))
            back = play("--resume", self.work / f"wasm-{at}.sav")
            self.assertEqual(back["digest"], native["digest"])

    def test_the_test_player_wins_a_streamed_campaign(self):
        """Three of the gems that sleep behind a long wall end each level. They are gone in the second one."""
        def add(x, z, height=1, **more):
            return {"op": "add", "x": x, "z": z, "height": height, "yaw": 0, **more}
        rules = self.call("inspect")["game"]["rules"]
        spots = [(-40, 120), (0, 130), (45, 118), (110, 60), (150, 10), (170, -40), (90, 140)]
        wall = [add(4 * n - 60, 70, 4) for n in range(30)]
        self.call("patch", operations=[
            add(-9, 40), dict(op="component", id=-1, role="pickup", flags=["template"], value=5),
            *[add(x, z, acts=-1) for x, z in spots], *wall, dict(op="streaming", wake=24, keep=True),
            dict(op="game", bound_x=0, bound_z=0, health=99, win=[]),
            dict(op="rule", index=len(rules), event="collected", subject=-1, count=3, action="win")], large_world=True)
        self.call("level", action="copy", level=1, name="Again")
        now = project.Project(self.root)
        found = self.call("playtest", styles=["expert", "idle"], seeds=1)
        self.assertEqual([found["styles"][s]["win_rate"] for s in ("expert", "idle")], [100, 0], found)
        payload, issues = game_tools.pack(SDK, now, self.work)
        self.assertEqual(issues, [])
        plan = self.work / "plan.json"
        run = game_tools.pilot(SDK, now, payload, "careful", 3, 21600, plan)
        self.assertEqual([level["status"] for level in run["levels"]], ["won", "won"], run)
        # The seed also shakes the hands, so the plan is replayed with the one it was made with.
        steps = json.loads(plan.read_text())
        plan.write_text(json.dumps({"levels": steps["levels"]}))
        native = game_tools.play(SDK, "replay", payload, plan, "--seed", 1, "--trace", 1, *project.world_module().folders(now))
        self.assertEqual(native["status"], "won")
        self.agree(now, payload, plan, native, ("1-600", "2-600"))


class RouteHistory(unittest.TestCase):
    def call(self, name, /, *, stale=False, **args):
        result = self.server.handle(tool(name, project="Valley", **args))["result"]
        if stale:
            self.assertTrue(result["isError"])
            self.assertEqual(result["structuredContent"]["error"], "stale_revision")
            return
        self.assertFalse(result.get("isError"), result["content"][0]["text"][:500])
        return result["structuredContent"]

    def files(self):
        return {file.relative_to(self.root).as_posix(): file.read_bytes()
                for file in (self.root / "scene.pxs", self.root / "parallax.json", *(self.root / "scene.world").iterdir())}

    def roadblock(self, revision):
        return self.call("query", revision=revision, x=9, z=-5.75, radius=1, name="Roadblock")["matches"]

    def prepare(self, stage):
        folder = self.work / stage
        folder.mkdir()
        current = project.Project(self.root)
        payload, issues = game_tools.pack(SDK, current, folder)
        self.assertEqual(issues, [])

        def play(plan, *options):
            source = folder / "plan.json"
            source.write_text(json.dumps(plan))
            return game_tools.play(SDK, "replay", payload, source, "--seed", 1,
                                   *project.world_module().folders(current), *options)
        return current, payload, play

    def exercise(self, stage, expected, *, resume=None, reject=None):
        current, payload, play = self.prepare(stage)
        folder = payload.parent
        first = play(starter_games.walk(300))
        self.assertEqual((first["ticks"], first["score"]), (300, 10 if expected == "won" else 0))
        native = play(self.plan, "--trace", 1, "--save-at", 300, "--state", folder / "native.sav")
        self.assertEqual(native["status"], expected)
        self.assertEqual(native["trace"][300]["digest"], first["digest"])
        if reject:
            with self.assertRaisesRegex(ValueError, "another game"):
                play(self.plan, "--resume", self.work / reject / "wasm.sav")
        checkpoint = self.work / (resume or stage)
        web_export.build_game(SDK, current, payload, folder / "web/index.html", "folder")
        command = [NODE, "--no-addons", "--input-type=module", "-e", BROWSER, folder, folder / "plan.json",
                   checkpoint / "native.sav"]
        if reject:
            command.append(self.work / reject / "native.sav")
        report = json.loads(subprocess.check_output(command, cwd=SDK, timeout=90))
        for key in ("ticks", "score", "status", "at", "digest", "trace"):
            self.assertEqual(report[key], native[key], key)
        continued = play(self.plan, "--trace", 1, "--resume", checkpoint / "wasm.sav")
        self.assertEqual(continued["digest"], native["digest"])
        self.assertEqual(continued["trace"], native["trace"][301:])
        self.check_replay(current, native, folder)
        if GL:
            saved = (folder / "native.sav").read_bytes()
            checkpoint = {"tick": 300, "bytes": len(saved), "sha256": hashlib.sha256(saved).hexdigest()}
            for draw in (game_tools.native_frames, game_tools.browser_frames):
                moments = ["1", "120", "300", "end"]
                options = dict(checkpoint=checkpoint, truth=native) if draw is game_tools.browser_frames else {}
                frames = draw(SDK, current, payload, folder / "plan.json", 1, moments, (800, 450), folder, **options)
                self.assertEqual([row["at"] for row, _ in frames], moments)
                host = "chrome" if draw is game_tools.browser_frames else "desktop"
                for row, png in frames:
                    self.assertEqual(row["digest"], native["trace"][row["tick"]]["digest"])
                    shot = f"{host}-{row['at']}.png"
                    (folder / shot).write_bytes(png)
                    if resume:
                        self.assertEqual(hashlib.sha256(png).digest(), hashlib.sha256((self.work / resume / shot).read_bytes()).digest())
            check = checkpoint["browser"]
            self.assertEqual(check["before"], first["digest"])
            self.assertTrue(check["same_bytes"] and check["same_state"] and check["same_restart"], check)
        return native

    def check_replay(self, current, native, folder):
        args = dict(revision=current.revision, plan=self.plan, include_image=False, seed=1)
        result = self.call("replay", **args, host="both" if GL else "native", inspect=dict(resume_at=300, count=3))
        self.assertEqual(result["digest"], native["digest"])
        report = result["inspect"]
        self.assertEqual([r["tick"] for r in report["rows"]], [300, 301, 302])
        self.assertEqual(report["checkpoint"]["sha256"], hashlib.sha256((folder / "native.sav").read_bytes()).hexdigest())
        self.assertTrue(report["comparison"]["same_state"])
        self.assertEqual(report["comparison"]["through"], native["ticks"])
        if GL:
            browser = report["checkpoint"]["browser"]
            self.assertTrue(all(browser[k] for k in ("same_state", "same_restart", "same_bytes")))
        (folder / "replay.json").write_text(json.dumps(result, indent=2))
        # Keep the same first leg, then reverse the stick outside the inspected page.
        first = self.plan["steps"][0]
        compare = {"steps": [first, dict(ticks=120, x=-80)]}
        diff = self.call("replay", **args, host="both" if GL else "native",
                         inspect={"from": 1, "compare": compare})["inspect"]["comparison"]
        self.assertEqual(diff["first_input"]["tick"], first["ticks"] + 1)
        self.assertFalse(diff["same_state"])
        if GL:
            web = diff["browser"]
            self.assertTrue(web["matches_native"] and not web["limited"])
            self.assertEqual(web["first_input_tick"], first["ticks"] + 1)
            self.assertEqual(web["first_state"], diff["first_state"])
            self.assertNotIn("marks", diff)
        (folder / "comparison.json").write_text(json.dumps(diff, indent=2))

    def valley(self, suffix=""):
        if dest := os.getenv("PARALLAX_ROUTE_PROOF"):
            self.work = Path(dest + suffix).resolve()
            self.work.mkdir(mode=0o700)
        else:
            self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        library = self.work / "library"
        library.mkdir()
        self.root = library / "Valley"
        self.enterContext(patch.dict(os.environ, PARALLAX_PROJECTS=str(library)))
        if not GL:
            self.enterContext(patch.object(project, "render", return_value=None))
        self.server = bridge.Server()
        self.server.handle(request("initialize"))
        seen = self.call("create", template="wide", world="grid")
        # Plan once on the unobstructed road. Never steer around the test obstruction.
        _, _, play = self.prepare("plan")
        self.plan = starter_games.walk(play=play)
        return seen

    def test_authored_removal_survives_resume_without_editing_the_world(self):
        self.valley("-gameplay")
        seen = self.call("inspect")
        index = len(seen["game"]["rules"])
        placed = self.call("patch", revision=seen["revision"], operations=[
            dict(op="add", slot=12, x=13, z=-8.4, height=3.2, yaw=0, solid=True, shadow=True, name="Fallen rock")])
        rock, = placed["added_ids"]
        match, = self.call("query", revision=placed["revision"], x=13, z=-8, radius=1, name="Fallen rock")["matches"]
        self.assertEqual((match["id"], match["square"]), (rock, [0, 0]))
        _, _, play = self.prepare("obstructed")
        control = play(self.plan)
        self.assertEqual(control["score"], 20)
        before = self.files()
        operation = dict(op="rule", index=index, event="time", count=10, action="remove_scenery",
                         object=rock, square=match["square"])
        args = dict(revision=placed["revision"], operations=[operation])
        self.call("patch", **args, dry_run=True)
        self.assertEqual(self.files(), before)
        saved = self.call("patch", **args)
        rule_id = self.call("inspect")["game"]["rules"][index]["rule_id"]
        after = self.files()
        self.assertEqual([name for name in before if after[name] != before[name]], ["scene.pxs"])
        shared = self.call("show", revision=saved["revision"], plan=self.plan, seed=1, tick=120)
        comparison = self.call("history", revision=saved["revision"], snapshot=saved["snapshot"],
                               plan=self.plan, seed=1)["replay"]
        (self.work / "compare.json").write_text(json.dumps(comparison, indent=2))
        self.assertEqual(comparison["before"]["digest"], control["digest"])
        self.assertEqual(comparison["after"]["digest"], shared["digest"])
        self.assertEqual(comparison["first_action"]["tick"], 120)
        self.assertEqual(comparison["first_action"]["after"]["object_id"], rock)
        self.assertEqual(comparison["first_action"]["after"]["rule_id"], rule_id)
        self.assertEqual(comparison["first_outcome"], dict(tick=282, field="score", before=0, after=10))
        replay = dict(revision=saved["revision"], seed=1, plan=self.plan, host="both" if GL else "native")
        result = self.call("replay", **replay, include_image=False, inspect={"from": 119, "count": 3})
        self.assertEqual((result["status"], result["score"]), ("won", 40))
        rows = result["inspect"]["rows"]
        target = dict(rule=index, rule_id=rule_id, object_id=rock, square=[0, 0])
        self.assertEqual([r.get("removed_scenery", []) for r in rows], [[], [target], [target]])
        (self.work / "removal.json").write_text(json.dumps(result, indent=2))
        for tick in (119, 120, 300):
            proof = self.call("replay", **replay, include_image=False, inspect={"resume_at": tick, "count": 2})
            self.assertTrue(proof["inspect"]["comparison"]["same_state"])
            self.assertEqual(proof["digest"], result["digest"])
            if GL:
                check = proof["inspect"]["checkpoint"]["browser"]
                self.assertTrue(check["same_state"] and check["same_restart"] and check["same_bytes"])
            (self.work / f"resume-{tick}.json").write_text(json.dumps(proof, indent=2))
        if GL:
            options = dict(moments=["119", "120", "158"], visibility=rock)
            evidence = self.call("replay", **replay, **options)
            targets = [f["visibility"]["target"] for f in evidence["frames"] if f["host"] == "browser"]
            self.assertEqual(len(targets), 3)
            self.assertNotIn("removed", targets[0])
            for t in targets[1:]:
                self.assertEqual(t["removed"], dict(rule=index, rule_id=rule_id, square=[0, 0]))
            (self.work / "visibility.json").write_text(json.dumps(evidence, indent=2))
        self.assertEqual(self.files(), after)
        self.call("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        # Reverting keeps the next rule ID high so stale edits cannot bind a new action.
        restored = self.files()
        expected = before["scene.pxs"].splitlines()
        original = project.Project(self.root).scene.game
        self.assertEqual(original.next_rule_id, rule_id + 1)
        self.assertEqual(original.rule_ids, [r["rule_id"] for r in seen["game"]["rules"]])
        expected[2] += (" 0 " + str(rule_id + 1) + " " + " ".join(map(str, original.rule_ids))).encode()
        self.assertEqual(restored, {**before, "scene.pxs": b"\n".join(expected) + b"\n"})

    def test_campaign_replays_the_removed_square_only_on_its_own_crossing(self):
        seen = self.valley("-squares")
        pair = self.call("level", action="copy", level=1, name="Second crossing", revision=seen["revision"])
        # The first crossing leaves one heart. Heal early in the second so
        # the exact same walk wins there unless a square blocks the road.
        rules = self.call("inspect", level=2)["game"]["rules"]
        healed = self.call("patch", level=2, revision=pair["revision"], operations=[
            dict(op="rule", index=len(rules), event="time", count=2, action="heal", value=3)])
        route = dict(seed=1, plan={"levels": [self.plan, self.plan]})

        def run(revision):
            return self.call("replay", revision=revision, **route, host="native", include_image=False)

        revision = healed["revision"]
        for level in (2, 1):
            with self.subTest(level=level):
                placed = self.call("patch", level=level, revision=revision, operations=[
                    dict(op="add", slot=5, x=9, z=-5.75, height=7, yaw=0, solid=True, name="Roadblock")])
                ident, = placed["added_ids"]
                self.assertGreaterEqual(ident, regions.FIRST_ID)
                query = dict(x=9, z=-5.75, radius=1, name="Roadblock", revision=placed["revision"])
                obstacle, = self.call("query", level=level, **query)["matches"]
                self.assertEqual((obstacle["id"], obstacle["square"], obstacle["solid"]), (ident, [0, 0], True))
                self.assertEqual(self.call("query", level=3 - level, **query)["matches"], [])
                blocked = run(placed["revision"])
                self.assertEqual((blocked["level"], blocked["status"]), (level, "playing"))
                remove = dict(level=level, revision=placed["revision"], request_id=f"clear_lane_{level}",
                              operations=[dict(op="remove", id=ident)])
                opened = self.call("patch", **remove)
                again = self.call("patch", **remove)
                self.assertTrue(again["repeated"])
                self.assertEqual(again["snapshot"], opened["snapshot"])
                revision = opened["revision"]
                clear = run(revision)
                self.assertEqual((clear["level"], clear["status"], clear["score"]), (2, "won", 80))
                token = opened["snapshot"]
                self.assertTrue(token.endswith(".pxw"))
                scoped = self.call("history", level=level)
                self.assertEqual(scoped["level"], level)
                self.assertEqual(scoped["snapshots"][:2], [token, placed["snapshot"]])
                self.assertNotIn(token, self.call("history", level=3 - level)["snapshots"])
                self.assertEqual(self.call("history", level=level, before=token)["snapshots"][0], placed["snapshot"])
                scene = "scene.pxs" if level == 1 else "levels/second-crossing.pxs"
                saved = json.loads((self.root / ".mcp-history" / token).read_bytes())
                self.assertEqual(list(saved["files"]), [(Path(scene).with_suffix(".world") / "0_0.pxs").as_posix()])
                checks = dict(level=level, revision=revision, snapshot=token, id=ident)
                history = self.call("history", **checks)
                self.assertEqual((history["level"], history["scene"]), (level, scene))
                row, = history["rows"]
                self.assertEqual((row["field"], row["id"], row["from"], row["to"]), ("square", ident, 1, 0))
                controls = {"blocked": blocked, "clear": clear, "history": history}
                (self.work / f"reference-level-{level}.json").write_text(json.dumps(controls, indent=2))
                compared = self.call("history", **checks, **route)
                (self.work / f"compare-level-{level}.json").write_text(json.dumps(compared, indent=2))
                self.assertEqual(compared["rows"], history["rows"])
                replay = compared["replay"]
                self.assertTrue(replay["reached"])
                self.assertEqual(replay["split"], level == 1)
                # Only a shared victory advances both sides across a card.
                self.assertEqual(len(replay["levels"]), level)
                changed = replay["levels"][-1]
                self.assertEqual(changed["level"], level)
                self.assertEqual(changed["before"]["digest"], blocked["digest"])
                self.assertEqual(changed["after"]["score"], clear["levels"][level - 1]["score"])
                self.assertEqual((changed["before"]["status"], changed["after"]["status"]), ("playing", "won"))
                self.assertLess(changed["first_position"]["tick"], 282)
                self.assertEqual(changed["first_outcome"], dict(tick=282, field="score", before=0, after=10))
                if level == 2:
                    first = replay["levels"][0]
                    self.assertEqual(first["before"], first["after"])
                    self.assertEqual(first["before"]["status"], "won")
                    self.assertEqual(changed["entry"]["before"], changed["entry"]["after"])
                    self.assertEqual(changed["entry"]["after"]["health"], 1)
                    self.assertEqual(changed["after"]["digest"], clear["digest"])
                    self.assertEqual(changed["total_score"], dict(before=blocked["score"], after=clear["score"]))

    def test_remove_and_restore_a_streamed_solid_with_live_saves(self):
        seen = self.valley()
        placed = self.call("patch", revision=seen["revision"], operations=[
            dict(op="add", slot=5, x=9, z=-5.75, height=7, yaw=0, solid=True, name="Roadblock")])
        ident, = placed["added_ids"]
        self.assertGreaterEqual(ident, regions.FIRST_ID)
        obstacle, = self.roadblock(placed["revision"])
        self.assertEqual((obstacle["id"], obstacle["solid"]), (ident, True))
        before = self.files()
        blocked = self.exercise("blocked", "playing")
        args = dict(revision=placed["revision"], operations=[dict(op="remove", id=ident)])
        preview = self.call("patch", **args, dry_run=True)
        self.assertEqual(preview["world"]["removed"], 1)
        self.assertEqual(self.files(), before)
        opened = self.call("patch", **args)
        self.assertEqual(opened["world"], preview["world"])
        self.assertEqual(self.roadblock(opened["revision"]), [])
        after = self.files()
        self.assertEqual(after.keys(), before.keys())
        self.assertEqual({k for k in before if before[k] != after[k]}, {"scene.world/0_0.pxs", "scene.world/index.pxr"})
        token = opened["snapshot"]
        self.assertTrue(token.endswith(".pxw"))
        saved = json.loads((self.root / ".mcp-history" / token).read_bytes())
        self.assertEqual(saved["scene"].encode(), before["scene.pxs"])
        self.assertEqual(saved["files"], {"scene.world/0_0.pxs": before["scene.world/0_0.pxs"].decode()})
        self.call("patch", **args, stale=True)
        self.call("revert", revision=placed["revision"], snapshot=token, stale=True)
        self.assertEqual(self.files(), after)
        history = self.call("history", revision=opened["revision"], snapshot=token, id=ident)
        self.assertEqual(len(history["rows"]), 1)
        self.assertEqual(history["rows"][0]["field"], "square")
        self.assertEqual(history["rows"][0]["to"], 0)
        (self.work / "history.json").write_text(json.dumps(history, indent=2))
        if os.getenv("PARALLAX_ROUTE_PROOF"):
            shutil.copytree(self.root, self.work / "Opened")
        # A .pxw comparison needs both geometries. Identical scenes and
        # current models alone would give two open routes and hide the edit.
        checks = dict(revision=opened["revision"], snapshot=token, id=ident, plan=self.plan, seed=1)
        earlier = self.call("history", **checks)
        (self.work / "compare-squares.json").write_text(json.dumps(earlier, indent=2))
        self.assertEqual(earlier["rows"], history["rows"])
        comparison = earlier["replay"]
        self.assertEqual(comparison["before"]["digest"], blocked["digest"])
        self.assertEqual(comparison["first_outcome"], dict(tick=282, field="score", before=0, after=10))
        position = comparison["first_position"]
        self.assertLess(position["tick"], 282)
        self.assertNotEqual(position["before_mm"], position["after_mm"])
        receipt = self.root / ".mcp-history" / (token + ".world")
        proof = receipt.read_bytes()
        self.assertEqual(proof[195:], before["scene.world/index.pxr"])
        def refused(reason):
            result = self.server.handle(tool("history", project="Valley", **checks))["result"]
            self.assertTrue(result.get("isError"), result)
            self.assertIn(reason, result["content"][0]["text"])
        receipt.unlink()
        refused("No square receipt")
        self.assertEqual(self.call("history", revision=opened["revision"], snapshot=token, id=ident), history)
        for data in (proof[:-1], b"x" + proof[1:], proof[:130] + b"0" * 64 + proof[194:]):
            receipt.write_bytes(data)
            refused("Invalid square receipt")
        receipt.write_bytes(proof[:65] + proof[130:195] + proof[130:])
        refused("World changed")
        receipt.write_bytes(proof)
        real = subprocess.run
        def interrupt(*a, **kw):
            result = real(*a, **kw)
            if "--compare-play" in a[0]:
                receipt.write_bytes(proof[:-1])
            return result
        with patch.object(project.subprocess, "run", interrupt):
            refused("Invalid square receipt")
        receipt.write_bytes(proof)
        self.assertEqual(self.files(), after)
        clear = self.exercise("clear", "won", reject="blocked")
        self.assertEqual(comparison["after"]["digest"], clear["digest"])
        self.assertGreater(clear["score"], blocked["score"])
        undone = self.call("revert", revision=opened["revision"], snapshot=token)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.roadblock(undone["revision"]), [obstacle])
        restored = self.exercise("restored", "playing", resume="blocked", reject="clear")
        self.assertEqual(restored, blocked)
        reverse = self.call("history", revision=undone["revision"], snapshot=undone["snapshot"], plan=self.plan)["replay"]
        self.assertEqual(reverse["before"], comparison["after"])
        self.assertEqual(reverse["after"], comparison["before"])
        self.assertEqual(reverse["first_outcome"], dict(tick=282, field="score", before=10, after=0))
        checks["revision"] = undone["revision"]
        refused("World changed")
        self.assertEqual(self.call("history", revision=undone["revision"], snapshot=token)["total"], 0)
        for filename in ("native.sav", "wasm.sav"):
            self.assertEqual((self.work / "restored" / filename).read_bytes(), (self.work / "blocked" / filename).read_bytes())

        # Cross a card into a separately indexed copy of the same streamed road.
        again = self.call("patch", revision=undone["revision"], operations=args["operations"])
        pair = self.call("level", action="copy", level=1, name="Second crossing", revision=again["revision"])
        self.assertEqual((self.root / "scene.world/ground.png").read_bytes(),
                         (self.root / "levels/second-crossing.world/ground.png").read_bytes())

        def crossing(revision, name):
            result = self.call("replay", revision=revision, seed=1, plan={"levels": [self.plan, self.plan]},
                               host="both" if GL else "native", inspect={"card_after": 1}, include_image=False)
            (self.work / name).write_text(json.dumps(result, indent=2))
            proof = result["inspect"]
            self.assertTrue(proof["comparison"]["same_state"])
            self.assertEqual(proof["checkpoint"]["prior_ticks"], clear["ticks"])
            self.assertEqual(proof["checkpoint"]["entry"]["health"], 1)
            if GL:
                browser = proof["checkpoint"]["browser"]
                self.assertTrue(all(browser[k] for k in ("same_state", "same_restart", "same_bytes")))
            return result

        # The first lap leaves only one heart. The same input hits the
        # first slime again and the player has to respawn during lap two.
        hurt = crossing(pair["revision"], "carry.json")
        self.assertEqual(hurt["status"], "playing")
        self.assertTrue(hurt["levels"][1]["impacts"][0]["died"])
        rules = self.call("inspect", level=2)["game"]["rules"]
        heal = dict(op="rule", index=len(rules), event="time", count=2, action="heal", value=3)
        changed = self.call("patch", level=2, revision=pair["revision"], operations=[heal])
        history = self.call("history", level=2, revision=changed["revision"], snapshot=changed["snapshot"])
        self.assertTrue(any(row.get("rule_id") for row in history["rows"]))
        (self.work / "rule.json").write_text(json.dumps(history, indent=2))
        healed = crossing(changed["revision"], "card.json")
        self.assertEqual(healed["status"], "won")
        self.assertEqual(healed["score"], 2 * clear["score"])

        # Review level two in the context of the first crossing. Keep both
        # world folders and carry each run's own remaining heart across the card.
        route = {"levels": [self.plan, self.plan]}
        review = dict(revision=changed["revision"], plan=route, seed=1)
        invite = self.call("show", **review)
        self.assertEqual(invite["digest"], healed["digest"])
        comparison = self.call("history", level=2, snapshot=changed["snapshot"], **review)["replay"]
        (self.work / "campaign.json").write_text(json.dumps(comparison, indent=2))
        first, second = comparison["levels"]
        self.assertEqual(first["before"], first["after"])
        self.assertEqual(second["entry"]["before"]["health"], 1)
        self.assertEqual(second["entry"]["before"], second["entry"]["after"])
        self.assertEqual(second["before"]["digest"], hurt["digest"])
        self.assertEqual(second["after"]["digest"], healed["digest"])
        self.assertEqual(second["first_action"]["after"]["action"], "heal")
        self.assertEqual(second["first_outcome"], dict(tick=24, field="health", before=1, after=4))
        self.assertEqual(second["total_score"], dict(before=60, after=80))


if __name__ == "__main__":
    unittest.main()
