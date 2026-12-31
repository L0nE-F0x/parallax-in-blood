"""Every optional system in one streamed world: living scenery, loose bodies on ropes, a crowd, live water and tuned
figures play alike on desktop and in the browser, tick by tick, and saves go both ways. Needs bin/play, play.wasm, node.
"""
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_route_history as base

SYSTEMS = ["atmosphere", "bodies", "crowd", "figure", "joints", "streaming", "water"]


class Together(unittest.TestCase):
    setUp = base.StreamedCampaign.setUp
    call = base.StreamedCampaign.call

    def test_all_systems_agree_on_both_hosts(self):
        ops, ids = [], {}

        def add(key, x, z, height=1, **component):
            ids[key] = -len(ids) - 1
            ops.append({"op": "add", "x": x, "z": z, "height": height, "yaw": 0})
            ops.append(dict(op="component", id=ids[key], **component))
        add("person", 0, -80, 2, role="scenery", flags=["template"], radius=3)
        add("tree", 4, -80, 1, role="pickup", flags=["template"], value=1)
        for key, x, z in (("basin", 0, -12), ("deep", -6, -12), ("spring", 6, -12), ("west", -30, 6), ("east", 30, 6)):
            add(key, x, z, role="zone")
        for k in range(6):  # in the water, light to heavy
            add(f"barrel{k}", -6 + 2 * k, -12, role="scenery", lift=40)
            ops.append(dict(op="bodies", id=ids[f"barrel{k}"], mass=60 + 260 * k, shape="ball" if k % 2 else "box"))
        for k in range(3):  # on land, in the way of the player
            add(f"crate{k}", 5, 2, role="crate", lift=10 * k)
            ops.append(dict(op="bodies", id=ids[f"crate{k}"], mass=20))
        ops += [
            dict(op="joints", index=0, a=ids["barrel0"], kind="rope", y=100, to_x=-600, to_y=600, to_z=-1200),
            dict(op="joints", index=1, a=ids["barrel3"], b=ids["barrel2"], kind="rope", length=300),
            dict(op="water", id=ids["basin"], part="basin", width=160, length=60, level=12),
            dict(op="water", id=ids["deep"], part="fill", level=22),
            dict(op="water", id=ids["spring"], part="source", flow=5, level=20),
            dict(op="crowd", index=0, figure=ids["person"], count=120, mood="commute", place=ids["west"], second=ids["east"],
                 area=80, through=True),
            dict(op="crowd", index=1, figure=ids["person"], count=80, place=ids["west"], second=ids["east"], area=120,
                 fears="player", distance=40),
            dict(op="figure", id=1, stride=115, lean=60), dict(op="streaming", wake=24),
            dict(op="atmosphere", sun_height=20, haze=200),
            dict(op="game", bound_x=0, bound_z=0, health=99, win=[], time_limit=150, time_wins=True)]
        ops += [{"op": "add", "x": 4 + 6 * i, "z": 3 * (i % 3) - 2, "height": 1, "yaw": 0, "acts": ids["tree"]} for i in range(9)]
        self.call("patch", operations=ops, large_world=True)
        self.assertEqual(sorted(k for k, rows in self.call("inspect")["game"]["systems"].items() if rows), SYSTEMS)
        self.call("level", action="copy", level=1, name="Again")
        now = base.project.Project(self.root)
        payload, issues = base.game_tools.pack(base.SDK, now, self.work)
        self.assertEqual(issues, [])
        plan, worlds = self.work / "plan.json", base.project.world_module().folders(now)
        way = [dict(ticks=120), dict(ticks=500, x=90, z=0), dict(ticks=300, x=-100, z=-20), dict(ticks=420, x=-10, z=-100),
               dict(ticks=300, x=60, z=30), dict(ticks=300)]
        plan.write_text(json.dumps({"levels": [{"steps": way}, {"steps": way[:4]}]}))

        def play(*options):
            return base.game_tools.play(base.SDK, "replay", payload, plan, "--seed", 1, *worlds, *options)
        native = play("--trace", 1)
        self.assertGreater(native["levels"][0]["score"], 0)  # the living scenery took part
        base.web_export.build_game(base.SDK, now, payload, self.work / "web/index.html", "folder")
        for at in ("1-1201", "2-303"):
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
