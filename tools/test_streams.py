"""Streams and ponds, dug with one operation of the MCP server and played alike by both hosts.

Build bin/parallax, bin/play, bin/forge and bin/character. Node runs the shipped Wasm rules.
"""
import json
import os
from pathlib import Path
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
from test_water import NODE, SDK

BROOK = {"op": "stream", "through": [[-20, 0], [0, 4], [20, 0]]}
ACROSS = [dict(ticks=600), dict(ticks=700, z=-100)]
SAVES = (700, 900)
BROWSER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {replay} from './browser/play/replay.mjs';
import {initPlay,Game} from './browser/play/host.js';
const [dir,planFile,...saves]=process.argv.slice(1);
const read=file=>new Uint8Array(readFileSync(join(dir,'web',file)));
const data=file=>JSON.parse(Buffer.from(read(file)));
const scene=data(data('parallax-web.json').scene);
const open=initPlay(read(scene.wasm)),payload=read(scene.payload),plan=JSON.parse(readFileSync(planFile));
for(const at of saves.map(Number)){
  const {saved}=replay(open,payload,plan,{seed:1,saveAt:at});
  assert.deepEqual(Buffer.from(saved),readFileSync(join(dir,`native-${at}.sav`)),'save at '+at);
}
const game=new Game(open,payload,1),beds=game.beds(),pool=game.pool();
assert.ok(beds[0]>3&&beds[1]>1&&Math.abs(beds[8]+.2)<.02,'beds '+beds.slice(0,9));
// Every quad knows that it lies over a hollow.
for(let i=0;i<pool.count;i++)assert.ok(pool.rows[i*44+43]>=2);
console.log(JSON.stringify(replay(open,payload,plan,{seed:1,trace:1}).report));
"""


class Streams(unittest.TestCase):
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
        self.root = self.work / "library/Brook"
        self.call("create", template="game", world="grid")
        # The first game, without its things near the middle.
        self.call("patch", operations=[*({"op": "remove", "id": i} for i in (2, 3, 4, 5)), {"op": "edit", "id": 1, "x": 0, "z": 14},
                                       {"op": "game", "bound_x": 400, "bound_z": 400}])

    def call(self, name, /, **args):
        if name not in ("create", "inspect"):
            args.setdefault("revision", project.Project(self.root).revision)
        result = self.server.handle(tool(name, project="Brook", **args))["result"]
        if result.get("isError"):
            raise ValueError(result["content"][0]["text"][:600])
        return result["structuredContent"]

    def patch(self, *operations):
        return self.call("patch", operations=list(operations))

    def systems(self):
        return self.call("inspect")["game"].get("systems", {})

    def names(self):
        return [p.get("name", "") for p in project.Project(self.root).scene.instances]

    def test_a_stream_is_one_operation_with_water_that_runs(self):
        self.patch(BROOK)
        rows = self.systems()
        self.assertEqual([(r["stream"], r["x"], r["z"], r["width"], r["depth"]) for r in rows["beds"]],
                         [(0, -200, 0, 60, 12), (0, 0, 40, 60, 12), (0, 200, 0, 60, 12)])
        self.assertEqual([r["part"] for r in rows["water"]], ["basin", "source", "drain"])
        basin = rows["water"][0]
        self.assertLessEqual(basin["width"] // basin["grid"] * (basin["length"] // basin["grid"]), 2048)
        self.assertFalse([i for i in self.call("check")["issues"] if i["code"] in ("water", "beds")])

    def test_handles_after_a_stream_count_its_additions(self):
        self.patch(BROOK, {"op": "add", "slot": 0, "x": 6, "z": -12, "height": 1, "yaw": 0, "name": "Stone"}, {"op": "component", "id": -4, "role": "wall"})
        game = self.call("inspect")["game"]
        stone = next(p["id"] for p in project.Project(self.root).scene.instances if p.get("name") == "Stone")
        self.assertEqual(next(c["role"] for c in game["components"] if c["id"] == stone), "wall")

    def test_a_number_digs_again_or_fills_in(self):
        before = self.names()
        self.patch(BROOK)
        self.patch({"op": "stream", "through": [[30, 30]], "width": 100, "depth": 20})
        self.assertEqual([r["stream"] for r in self.systems()["beds"]], [0, 0, 0, 1])
        self.patch({**BROOK, "number": 0, "through": [[-20, 0], [20, 0, 90, 15]], "flow": 0})
        rows = self.systems()
        self.assertEqual([(r["stream"], r["width"]) for r in rows["beds"]], [(1, 100), (0, 60), (0, 90)])
        self.assertEqual([r["part"] for r in rows["water"]], ["basin", "basin"])
        self.assertEqual(sorted(self.names()), sorted([*before, "Stream 0", "Stream 1"]))
        self.patch({"op": "stream", "number": 0, "remove": True}, {"op": "stream", "number": 1, "remove": True})
        self.assertEqual((self.systems(), self.names()), ({}, before))

    def test_water_removed_in_the_same_call_leaves_its_cells(self):
        self.patch({"op": "stream", "through": [[-30, -25], [30, -25]], "width": 120})
        row = self.systems()["water"][0]
        self.assertGreater(row["width"] * row["length"] / row["grid"] ** 2, 1500)
        with self.assertRaisesRegex(ValueError, "cells"):
            self.patch({"op": "stream", "through": [[-20, 20], [20, 20]], "width": 30})
        self.patch({"op": "remove", "id": row["id"]}, {"op": "stream", "through": [[-20, 20], [20, 20]], "width": 30})
        self.assertEqual(len([r for r in self.systems()["water"] if r["part"] == "basin"]), 1)

    def test_what_cannot_be_dug_is_explained(self):
        for change, words in (({"through": [[0, 0], [0, 0]]}, "Two points in a row"), ({"through": [[0, 0, 60], [9, 0]]}, "[x,z] or [x,z,width,depth]"),
                              ({"depth": 3}, "a depth of 3 is too little"), ({"through": [[-900, 0], [900, 0]]}, "too long for one basin"),
                              ({"number": 3, "remove": True}, "There is no stream 3"), ({"through": [[3, 3]], "flow": 5}, "A pond has no flow"),
                              ({"through": [[-200, -100], [200, 100]], "width": 20}, "too coarse")):
            with self.subTest(change), self.assertRaises(ValueError) as said:
                self.patch({**BROOK, **change})
            self.assertIn(words, str(said.exception))
        self.assertEqual(self.systems(), {})
        self.patch({"op": "game", "ground_style": "none"}, BROOK)
        self.assertIn("no ground to dig", json.dumps(self.call("check")))

    def test_both_hosts_play_a_stream_alike(self):
        self.patch(BROOK)
        payload, _ = game_tools.pack(SDK, project.Project(self.root), self.work)
        plan = self.work / "plan.json"
        plan.write_text(json.dumps({"steps": ACROSS}))
        native = game_tools.play(SDK, "replay", payload, plan, "--seed", 1, "--trace", 1)
        web_export.build_game(SDK, project.Project(self.root), payload, self.work / "web/index.html", "folder")
        for at in SAVES:
            game_tools.play(SDK, "replay", payload, plan, "--seed", 1, "--save-at", at, "--state", self.work / f"native-{at}.sav")
        answer = subprocess.run([NODE, "--no-addons", "--input-type=module", "-e", BROWSER, self.work, plan, *map(str, SAVES)],
                                cwd=SDK, timeout=90, capture_output=True, text=True)
        self.assertEqual(answer.returncode, 0, answer.stderr[-1500:])
        report = json.loads(answer.stdout)
        for key in ("ticks", "digest", "trace"):
            self.assertEqual(report[key], native[key], key)


if __name__ == "__main__":
    unittest.main()
