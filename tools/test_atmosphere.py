"""Sun, haze and tone of a level through the project tools: they come back, are refused by range and never change the play."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_game_mcp import GameCase  # noqa: E402
import game_tools  # noqa: E402
import project_mcp as project  # noqa: E402

SDK = Path(__file__).resolve().parent.parent
BROWSER = """
import {readFileSync} from 'node:fs';
import {Game,initPlay} from './browser/play/host.js';
const game=new Game(initPlay(readFileSync('browser/play/play.wasm')),readFileSync(process.argv[1]));
console.log(JSON.stringify([...game.look({})]));
"""


class AtmosphereTests(GameCase):
    def rows(self):
        return self.call("inspect")["game"].get("systems", {}).get("atmosphere")

    def payload(self):
        out = self.library.parent / "payload"
        out.mkdir(exist_ok=True)
        return game_tools.pack(SDK, project.Project(self.root), out)[0]

    def browser(self):
        run = subprocess.run(["node", "--input-type=module", "-e", BROWSER, self.payload()], cwd=SDK, capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_a_row_is_set_changed_removed_and_reverted(self):
        before = self.scene.read_bytes()
        self.assertNotIn(b"@atmosphere", before)
        self.patch({"op": "atmosphere", "sun_height": 20, "haze": 200})
        row = self.rows()
        self.assertEqual((row["sun_turn"], row["sun_height"], row["haze"], row["shafts"], row["exposure"]), (0, 20, 200, 100, 100))
        self.patch({"op": "atmosphere", "shafts": 150})
        row = self.rows()
        self.assertEqual((row["sun_height"], row["haze"], row["shafts"]), (20, 200, 150))
        self.patch({"op": "atmosphere", "remove": True})
        self.assertFalse(self.rows())
        self.assertNotIn(b"@atmosphere", self.scene.read_bytes())
        self.assertEqual(self.scene.read_bytes(), before)
        again = self.patch({"op": "atmosphere", "warmth": 40})
        self.call("revert", snapshot=again["snapshot"], revision=self.call("inspect")["revision"])
        self.assertEqual(self.scene.read_bytes(), before)

    def test_what_is_out_of_range_is_refused(self):
        revision = self.call("inspect")["revision"]
        for row in ({"sun_height": 90}, {"sun_turn": 181}, {"exposure": 0}, {"haze": -1}, {"shafts": 301}, {"mist": 5}):
            self.refuse("patch", revision=revision, operations=[{"op": "atmosphere", **row}])

    def test_the_play_stays_and_the_browser_reads_the_row(self):
        plan = {"steps": [{"ticks": 120, "x": 100}, {"ticks": 60, "z": -100}]}

        def digest():
            return self.call("replay", revision=self.call("inspect")["revision"], plan=plan)["digest"]
        plain, usual = digest(), self.browser()
        self.patch({"op": "atmosphere", "sun_height": 20, "exposure": 200, "saturation": 50})
        self.assertEqual(digest(), plain)
        lit = self.browser()
        self.assertAlmostEqual(lit[5], .34202, 4)  # the sine of 20 degrees
        self.assertAlmostEqual(lit[11] / usual[11], 2, 4)
        self.assertAlmostEqual(lit[57] / usual[57], .5, 4)


if __name__ == "__main__":
    unittest.main()
