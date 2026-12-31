"""The creator's own pictures on the ground through the project tools: from imports/ to a layer, refused with a reason,
taken back, shipped with a web page, and never a part of the play."""
import base64
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake_samples as samples  # noqa: E402
import game_tools  # noqa: E402
import project_mcp as project  # noqa: E402
from test_game_mcp import GameCase  # noqa: E402

SDK = Path(__file__).resolve().parent.parent
BROWSER = """
import {readFileSync} from 'node:fs';
import {Game,initPlay} from './browser/play/host.js';
const game=new Game(initPlay(readFileSync('browser/play/play.wasm')),readFileSync(process.argv[1]));
console.log(JSON.stringify([...game.soils()]));
"""


class GroundTests(GameCase):
    def setUp(self):
        super().setUp()
        (self.root / "imports").mkdir(exist_ok=True)

    def bring(self, name="Moss.png", **more):
        (self.root / "imports" / name).write_bytes(samples.png(samples.pixels()))
        return self.call("add_asset", asset="project_file", file=name, how={"use": "ground"}, revision=self.revision, **more)

    @property
    def revision(self):
        return self.call("inspect")["revision"]

    def rows(self):
        return self.call("inspect")["game"].get("systems", {}).get("ground") or []

    def digest(self):
        plan = {"steps": [{"ticks": 120, "x": 100}, {"ticks": 60, "z": -100}]}
        return self.call("replay", revision=self.revision, plan=plan)["digest"]

    def test_a_picture_comes_in_and_a_layer_is_set_changed_removed_and_reverted(self):
        slot = self.bring()["added_slot"]
        before = self.scene.read_bytes()
        self.assertNotIn(b"@ground", before)
        plain = self.digest()
        self.patch({"op": "ground", "layer": "grass", "slot": slot}, {"op": "ground", "layer": "steep", "slot": slot, "size": 600, "vary": False})
        usual = {"slot": slot, "size": 200, "strength": 100, "tint": "#ffffff", "vary": True}
        self.assertEqual(self.rows(), [{"layer": "grass", **usual}, {"layer": "steep", **usual, "size": 600, "vary": False}])
        self.patch({"op": "ground", "layer": "grass", "tint": "#808080", "strength": 50})
        self.assertEqual(self.rows()[0], {"layer": "grass", **usual, "tint": "#808080", "strength": 50})
        self.assertEqual(self.digest(), plain)
        self.patch({"op": "ground", "layer": "grass", "remove": True})
        self.assertEqual([row["layer"] for row in self.rows()], ["steep"])
        self.patch({"op": "ground", "layer": "steep", "remove": True})
        self.assertEqual(self.scene.read_bytes(), before)
        again = self.patch({"op": "ground", "layer": "grass", "slot": slot})
        self.call("revert", snapshot=again["snapshot"], revision=self.revision)
        self.assertEqual(self.scene.read_bytes(), before)

    def test_what_cannot_be_shown_is_refused_with_a_reason(self):
        revision = self.revision
        for row in ({}, {"layer": "sand", "slot": 0}, {"layer": "grass"}, {"layer": "grass", "slot": 24}, {"layer": "grass", "slot": 0, "size": 5},
                    {"layer": "grass", "slot": 0, "strength": 101}, {"layer": "path", "remove": True}):
            self.refuse("patch", revision=revision, operations=[{"op": "ground", **row}])
        self.assertIn("slots 0 to", self.refuse("patch", revision=revision, operations=[{"op": "ground", "layer": "grass", "slot": 23}]))
        (self.root / "imports" / "Box.stl").write_bytes(samples.stl())
        box = self.call("add_asset", asset="project_file", file="Box.stl", revision=revision)
        said = self.refuse("patch", revision=box["revision"], operations=[{"op": "ground", "layer": "grass", "slot": box["added_slot"]}])
        self.assertIn("no picture of its colours", said)

    def test_a_model_on_the_ground_stays_and_keeps_its_place_in_the_row(self):
        first = self.bring("Moss.png")["added_slot"]
        second = self.bring("Sand.png")["added_slot"]
        self.patch({"op": "ground", "layer": "path", "slot": second})
        self.assertIn("ground", self.refuse("model_remove", revision=self.revision, slot=second))
        self.call("model_remove", revision=self.revision, slot=first)
        self.assertEqual(self.rows()[0]["slot"], first)    # the last one moved into the gap
        self.assertIn("Sand", self.call("inspect")["assets"][first]["model"])

    def test_the_web_page_brings_the_picture_and_reads_the_rows(self):
        slot = self.bring()["added_slot"]
        self.patch({"op": "ground", "layer": "grass", "slot": slot, "size": 250, "tint": "#ff0000"})
        now = project.Project(self.root)
        out = self.library.parent / "web"
        out.mkdir()
        payload = game_tools.pack(SDK, now, out)[0]
        run = subprocess.run(["node", "--input-type=module", "-e", BROWSER, payload], cwd=SDK, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        row = json.loads(run.stdout)
        self.assertEqual((row[:2], row[3:]), ([0, slot], [1, 1, 0, 0, 1]))
        self.assertAlmostEqual(row[2], .4, 6)
        import web_export
        web_export.build_game(SDK, now, payload, out / "index.html")
        page = (out / "index.html").read_text()
        data = json.loads(re.search(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>', page, re.S)[1])
        self.assertEqual(data["soils"], [slot])
        model = next(row for row in data["assets"] if row["slot"] == slot)
        self.assertEqual(base64.b64decode(model["uri"].partition(",")[2])[:4], b"glTF")


if __name__ == "__main__":
    unittest.main()
