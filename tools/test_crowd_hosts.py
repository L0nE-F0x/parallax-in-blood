"""A crowd of 420 people in a streamed world plays alike on desktop and in the browser, tick by tick, and saves
go both ways. Needs bin/play, play.wasm and node.
"""
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_route_history as base


class CrowdOnBothHosts(unittest.TestCase):
    setUp = base.StreamedCampaign.setUp
    call = base.StreamedCampaign.call

    def test_people_walk_alike_and_saves_go_both_ways(self):
        def add(x, z, height=1, **more):
            return {"op": "add", "x": x, "z": z, "height": height, "yaw": 0, **more}
        zone = lambda n: dict(op="component", id=-n, role="zone")
        # Houses that are objects between the places, and trees of the streamed world around them.
        walls = [op for k in range(5) for op in (add(0, 9 * k - 30, 5), dict(op="component", id=-5 - k, role="wall"))]
        trees = [add(-20.5 + 5 * i, -34 + 7 * (i % 6), 5) for i in range(9)]
        done = self.call("patch", operations=[
            add(0, -80, 2), dict(op="component", id=-1, role="scenery", flags=["template"], radius=3),
            add(-32, -12), zone(2), add(32, -12), zone(3), add(0, 18), zone(4), *walls, *trees,
            dict(op="crowd", index=0, figure=-1, count=180, mood="commute", place=-2, second=-3, area=100, through=True),
            dict(op="crowd", index=1, figure=-1, count=150, place=-2, second=-3, area=140, fears="player", distance=40),
            dict(op="crowd", index=2, figure=-1, count=90, mood="gather", place=-4, area=80, phase=3, then="leave"),
            dict(op="rule", index=len(self.call("inspect")["game"]["rules"]), event="time", count=12, action="phase", value=3),
            dict(op="game", bound_x=0, bound_z=0, health=99, win=[], time_limit=250, time_wins=True)], large_world=True)
        self.assertTrue(done["added_ids"])
        self.assertEqual([r["count"] for r in self.call("inspect")["game"]["systems"]["crowd"]], [180, 150, 90])
        self.call("level", action="copy", level=1, name="Again")
        now = base.project.Project(self.root)
        self.assertTrue(self.root.joinpath("scene.world").is_dir())
        payload, issues = base.game_tools.pack(base.SDK, now, self.work)
        self.assertEqual(issues, [])
        plan = self.work / "plan.json"
        way = [dict(ticks=200), dict(ticks=700, z=-90), dict(ticks=700, x=80, z=-30), dict(ticks=700, x=-90, z=40),
               dict(ticks=800, x=10)]
        plan.write_text(json.dumps({"levels": [{"steps": way}, {"steps": way[:3]}]}))
        worlds = base.project.world_module().folders(now)

        def play(*options):
            return base.game_tools.play(base.SDK, "replay", payload, plan, "--seed", 1, *worlds, *options)
        native = play("--trace", 1)
        self.assertEqual([len(level["trace"]) for level in native["levels"]], [3001, 1601])  # tick 0 counts
        base.web_export.build_game(base.SDK, now, payload, self.work / "web/index.html", "folder")
        for at in ("1-1501", "2-703"):
            play("--save-at", at, "--state", self.work / f"native-{at}.sav")
            answer = subprocess.run([base.NODE, "--no-addons", "--input-type=module", "-e", base.CAMPAIGN, self.work, plan, at],
                                    cwd=base.SDK, timeout=90, capture_output=True, text=True)
            self.assertEqual(answer.returncode, 0, answer.stderr[-1500:])
            report = json.loads(answer.stdout)
            for mine, theirs in zip(native["levels"], report["levels"], strict=True):
                for key in ("ticks", "score", "status", "at", "digest", "trace"):
                    self.assertEqual(theirs[key], mine[key], (at, key))
            self.assertEqual((self.work / f"wasm-{at}.sav").read_bytes(), (self.work / f"native-{at}.sav").read_bytes())
            self.assertEqual(play("--resume", self.work / f"wasm-{at}.sav")["digest"], native["digest"])


if __name__ == "__main__":
    unittest.main()
