"""A canal lock, made through the MCP server and won by the same plan on both hosts.

A lever opens a gate, two levels meet, and a raft lifts the player to a quay that no jump reaches.
Build bin/parallax, bin/play, bin/forge and bin/character. Node runs the shipped Wasm rules.
Set PARALLAX_WATER_PROOF to a fresh directory to keep the library and the reports.
"""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import parallax_mcp as bridge
import project_mcp as project
import web_export
from test_project_mcp import tool

SDK = bridge.ROOT
NODE = shutil.which("node")
WALK = [dict(ticks=75, z=100), dict(ticks=40), dict(ticks=80, x=100, z=-60), dict(ticks=1300), dict(ticks=200, x=100)]
SAVES = (100, 130, 220, 700, 1400)

# The browser's own host plays the exported files, tick by tick.
BROWSER = r"""
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {replay} from './browser/play/replay.mjs';
import {initPlay,Game} from './browser/play/host.js';
const [dir,planFile,...saves]=process.argv.slice(1);
const read=file=>new Uint8Array(readFileSync(join(dir,'web',file)));
const data=file=>JSON.parse(Buffer.from(read(file)));
const scene=data(data('parallax-web.json').scene);
const open=initPlay(read(scene.wasm)),payload=read(scene.payload),plan=JSON.parse(readFileSync(planFile));
const run=options=>replay(open,payload,plan,{seed:1,trace:1,...options});
let report;
for(const at of saves.map(Number)){
  const {saved,report:whole}=run({saveAt:at});
  report??=whole;
  const native=new Uint8Array(readFileSync(join(dir,`native-${at}.sav`)));
  assert.deepEqual(Buffer.from(saved),Buffer.from(native),'save at '+at);
  writeFileSync(join(dir,`wasm-${at}.sav`),saved);
  const on=run({resume:native}).report;
  assert.equal(on.digest,whole.digest);
  assert.deepEqual(on.trace,whole.trace.filter(row=>row.tick>at));
  // Water that is more, faster or elsewhere than the game allows.
  for(const back of [9,24*1000,24*2000]){
    const bad=native.slice();bad[bad.length-back]^=0x41;
    assert.throws(()=>run({resume:bad}),'damaged '+back+' from the end');
  }
}
// The surface that the page draws, straight from the module.
const game=new Game(open,payload,1),pool=game.pool(),heights=new Set();
assert.ok(pool.count>300&&pool.rows.every(Number.isFinite));
for(let q=0;q<pool.count;q++)for(let c=0;c<4;c++)heights.add(pool.rows[q*44+c*8+1].toFixed(3));
assert.deepEqual([...heights].sort(),['0.700','2.600']);
const before=game.digest();
game.pool();
assert.equal(game.digest(),before);
game.dispose();
console.log(JSON.stringify(report));
"""


def box(name, x, y, z, color):
    return {"name": name, "parts": [{"shape": "box", "size": [x, y, z], "at": [0, y / 2, 0], "color": color}]}


@unittest.skipUnless(NODE and all((SDK / "bin" / (name + project.EXT)).is_file()
                                 for name in ("parallax", "forge", "play", "character")), "Needs Node, bin/parallax, bin/play, bin/forge and bin/character")
class CanalLock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        keep = os.getenv("PARALLAX_WATER_PROOF")
        if keep:
            cls.work = Path(keep)
            cls.work.mkdir(parents=True)
        else:
            folder = tempfile.TemporaryDirectory()
            cls.addClassCleanup(folder.cleanup)
            cls.work = Path(folder.name)
        (cls.work / "library").mkdir()
        for change in (patch.object(project, "render", lambda *a, **k: None),
                       patch.dict(os.environ, {"PARALLAX_PROJECTS": str(cls.work / "library")})):
            change.start()
            cls.addClassCleanup(change.stop)
        cls.server = bridge.Server()
        cls.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        cls.root = cls.work / "library/Lock"
        cls.call("create", template="game", world="grid")
        models = [box("Long wall", 26, 3, 1, "#8d8578"), box("End wall", 1, 3, 8, "#8d8578"), box("Low quay", 3, 1, 6, "#6d675d"),
                  box("High quay", 5, 2, 6, "#6d675d"), box("Raft", 4.9, .4, 3.6, "#9a6a3a"), box("Gate", .5, 3.4, 6, "#4d5a3c"),
                  box("Lever", 1.2, .12, 1.2, "#d9b03a"), box("Crate", .8, .8, .8, "#b5803f")]
        slots = {m["name"]: m["slot"] for m in cls.call("model", models=models)["models"]}
        ops = [{"op": "remove", "id": i} for i in (2, 3, 4, 5)]
        made = 0

        def add(name, x, z, tall, lift=0, **fields):
            nonlocal made
            made -= 1
            whole = math.ceil(tall)
            ops.extend([{"op": "add", "x": x, "z": z, "height": whole, "yaw": 0, "slot": slots[name]},
                        {"op": "component", "id": made, "scale": round(100 * tall / whole), "lift": lift, **fields}])
            return made
        for z in (-4, 4):
            add("Long wall", 0, z, 3, role="wall")
        for x in (-13, 13):
            add("End wall", x, 0, 3, role="wall")
        add("High quay", 11, 0, 2, role="wall")
        add("Low quay", 2, 0, 1, role="wall")
        gate = add("Gate", 0, 0, 3.4, role="door")
        raft = add("Raft", 6, 0, .4, role="platform")
        lever = add("Lever", 2, 2, .12, lift=10, role="switch")
        for x, z in ((-6, 1), (-9, -1)):
            add("Crate", x, z, .8, role="crate")
        basin = add("Lever", 0, 0, .12, role="zone")
        upper = add("Lever", -6, 0, .12, role="zone")
        ops += [{"op": "water", "id": basin, "part": "basin", "width": 240, "length": 60, "level": 7},
                {"op": "water", "id": upper, "part": "fill", "level": 26},
                {"op": "water", "id": raft, "part": "float", "moored": True},
                {"op": "edit", "id": 1, "x": 2, "z": -1, "height": 2, "yaw": 90}, {"op": "component", "id": 1, "lift": 10},
                {"op": "edit", "id": 6, "x": 11, "z": 0, "height": 2, "yaw": 0}, {"op": "component", "id": 6, "lift": 20},
                {"op": "game", "win": ["goal"], "jump": 0, "bound_x": 200, "bound_z": 200},
                {"op": "rule", "index": 0, "event": "pressed", "subject": lever, "action": "open", "object": gate}]
        cls.call("patch", operations=ops)
        cls.payload, cls.issues = game_tools.pack(SDK, project.Project(cls.root), cls.work)

    @classmethod
    def call(cls, name, /, **args):
        if name not in ("create", "inspect"):
            args.setdefault("revision", project.Project(cls.root).revision)
        result = cls.server.handle(tool(name, project="Lock", **args))["result"]
        if result.get("isError"):
            raise AssertionError(result["content"][0]["text"][:600])
        return result["structuredContent"]

    def play(self, steps, *options):
        plan = self.work / "plan.json"
        plan.write_text(json.dumps({"steps": steps}))
        return game_tools.play(SDK, "replay", self.payload, plan, "--seed", 1, *options)

    def test_1_the_water_wins_the_game_and_nothing_else_does(self):
        self.assertEqual([i for i in self.issues if i["code"].startswith("water")], [])
        won = self.play(WALK)
        self.assertEqual(won["status"], "won", won)
        # The same walk past the lever, and a rush over the raft before it has risen.
        dry = [dict(ticks=40), dict(ticks=80, x=100), dict(ticks=1300), dict(ticks=300, x=100)]
        self.assertEqual(self.play(dry)["status"], "playing")
        rush = [*WALK[:3], dict(ticks=300, x=100)]
        self.assertEqual(self.play(rush)["status"], "playing")

    def test_2_both_hosts_agree_on_every_tick_and_every_save(self):
        native = self.play(WALK, "--trace", 1)
        self.assertEqual(len(native["trace"]), native["ticks"] + 1)
        web_export.build_game(SDK, project.Project(self.root), self.payload, self.work / "web/index.html", "folder")
        for at in SAVES:
            self.play(WALK, "--save-at", at, "--state", self.work / f"native-{at}.sav")
        answer = subprocess.run([NODE, "--no-addons", "--input-type=module", "-e", BROWSER, self.work, self.work / "plan.json", *map(str, SAVES)],
                                cwd=SDK, timeout=90, capture_output=True, text=True)
        self.assertEqual(answer.returncode, 0, answer.stderr[-1500:])
        report = json.loads(answer.stdout)
        for key in ("ticks", "status", "at", "digest", "trace"):
            self.assertEqual(report[key], native[key], key)
        for at in SAVES:
            back = self.play(WALK, "--resume", self.work / f"wasm-{at}.sav")
            self.assertEqual(back["digest"], native["digest"], at)

    def test_3_water_that_cannot_work_is_explained(self):
        rows = self.call("inspect")["game"]["systems"]["water"]
        self.assertEqual({r["part"] for r in rows}, {"basin", "fill", "float"})
        basin = next(r["id"] for r in rows if r["part"] == "basin")
        before = [r for r in rows if r["id"] == basin]
        for change, word in (({"id": basin, "width": 243}, "whole number of cells"), ({"id": 6, "part": "pipe"}, "other end")):
            self.call("patch", operations=[{"op": "water", **change}])
            said = json.dumps(self.call("check"))
            self.assertIn(word, said)
            self.call("patch", operations=[{"op": "water", "id": basin, "width": 240}] if change["id"] == basin
                      else [{"op": "water", "id": 6, "remove": True}])
        self.assertEqual([r for r in self.call("inspect")["game"]["systems"]["water"] if r["id"] == basin], before)
        self.assertNotIn("whole number", json.dumps(self.call("check")))


if __name__ == "__main__":
    unittest.main()
