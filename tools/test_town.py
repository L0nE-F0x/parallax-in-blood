"""A town that goes on while the player is away: out of a shop, over a forest and back, on both hosts.

Needs what tools/test_travel.py needs. People keep a timetable, walk up and down the slope of the market, step aside for a
cart, and are where the clock has them when the player comes back. What was bought and taken stays so, also in a save that
goes from one host to the other in the middle of the flight.
"""
import json
import math
import random
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import project_mcp as project
import test_travel
import web_export
from test_bodies import NODE, SDK, Yard, box

Base = type("Base", (test_travel.Travel,), {name: None for name in dir(test_travel.Travel) if name.startswith("test_")})

SECOND = 120
# The day: 1 people come to the market, 2 they stroll and shop, 3 they are at home. Then again.
HOURS = {1: 30, 2: 15, 3: 20}
MARKET, HOMES, WING = (140, 0), (110, -30), (170, 90)
OUT, BACK, END = 24, 64, 110     # seconds: off with the wing, home again, the end
# Rows of people at some ticks, out of the browser's rules while squares come late.
LATE = test_travel.LATE.replace("  trace.push({tick:g.tick,digest:g.digest()});\n", """  trace.push({tick:g.tick,digest:g.digest()});
  if(g.tick%60===30){
    const {data,count}=g.rows?.now??{data:[],count:0},rows=[];
    for(let i=0;i<count;i++)if(data[i*12+9]<=-4000001)rows.push([...data.subarray(i*12,i*12+3),data[i*12+7],data[i*12+10]].map(v=>Math.round(v*1000)/1000));
    people.push([g.tick,rows]);
  }
""").replace("let waits=0,", "const people=[];let waits=0,").replace("held:held?.[0]}", "held:held?.[0],people,goods:g.inventory}")


class Town(Base):
    def setUp(self):
        super().setUp()
        self.call("model", models=[
            {"name": "Tree", "parts": [{"shape": "cylinder", "size": [.4, 2, .4], "color": "#6b4a2f"},
                                       {"shape": "cone", "size": [3, 6, 3], "color": "#3f7a45", "at": [0, 1.5, 0]}]},
            box("Cart", [2, 1.4, 3], "#94683a"), box("Stall", [3, 2.2, 1.4], "#c4553b")])
        self.slots = {Path(a["model"]).name.split(".")[0].split("_")[0]: a["slot"] for a in self.call("inspect")["assets"]}
        self.assertEqual({"house", "tree", "cart", "stall", "panel", "wing"} - set(self.slots), set())

    def town(self):
        y = Yard(self.slots)
        self.call("patch", large_world=True, operations=[
            dict(op="land", do="noise", x=250, z=300, radius=420, height=5, size=90, falloff=.3),
            dict(op="land", do="raise", x=MARKET[0], z=MARKET[1], radius=70, height=9),
            dict(op="land", do="level", x=60, z=0, radius=14, height=0, falloff=.4)])
        y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
        y.ops += [dict(op="game", health=9, win=[], time_limit=END * 10 + 100, time_wins=False, bound_x=0, bound_z=0, speed=80, camera_distance=170, camera_height=110),
                  dict(op="edit", id=1, x=56, z=0), dict(op="streaming", wake=40)]
        y.add("left", "panel", 51, 0, 3, role="wall")
        y.ops += [dict(op="add", x=56, z=z, height=3, yaw=90, slot=self.slots["panel"]) for z in (-4, 4)]
        y.ids["_a"], y.ids["_b"] = -len(y.ids) - 1, -len(y.ids) - 2
        y.ops += [dict(op="component", id=y.ids[k], role="wall") for k in ("_a", "_b")]
        for key, (x, z) in dict(shop=(56, 0), market=MARKET, homes=HOMES, gate=(100, 14)).items():
            y.add(key, "wing", x, z, 1, role="zone")
        y.add("wing", "wing", *WING, role="platform", lift=300, motion="patrol", speed=500, range=5000, angle=0)
        y.add("cart", "cart", MARKET[0] - 18, MARKET[1] + 3, 1, role="wall", motion="patrol", speed=25, range=360, angle=90)
        y.add("sign", "stall", 60, 6, 2, role="wall", flags=["inactive"])
        y.add("gem", "panel", 0, 300, 1, role="pickup", flags=["template"])
        # The figure of the players has a skeleton and walks.
        y.ids["person"] = -len(y.ids) - 1
        y.ops += [dict(op="add", x=0, z=310, height=2, yaw=0, slot=0), dict(op="component", id=y.ids["person"], role="scenery", flags=["template"])]
        crowd = lambda **k: dict(op="crowd", figure=y.ids["person"], **k)
        y.ops += [crowd(index=0, count=110, mood="wander", place=y.ids["homes"], second=y.ids["market"], area=130, speed=18),
                  crowd(index=1, count=50, mood="commute", place=y.ids["gate"], second=y.ids["market"], third=y.ids["homes"], area=60)]
        plan = [(0, 1, "gather", 2), (0, 2, "wander", 2), (0, 3, "leave", 1), (1, 3, "gather", 1)]
        y.ops += [dict(op="routine", index=n, crowd=c, phase=p, mood=m, place=k) for n, (c, p, m, k) in enumerate(plan)]
        rules = [dict(event="start", action="phase", value=1), dict(event="start", action="add_a", value=5)]
        rules += [dict(event="phase", subject=p, count=10 * HOURS[p], action="phase", value=p % 3 + 1) for p in HOURS]
        # Three coins buy the stall of the shop, and the old one in the market goes for good.
        rules += [dict(event="spend_a", subject=y.ids["market"], count=3, action="show", object=y.ids["sign"])]
        rules += [dict(event="time", count=10 * OUT, action="teleport", object=y.ids["wing"]), dict(event="time", count=10 * BACK, action="teleport", object=y.ids["shop"]),
                  dict(event="time", count=10 * END + 50, action="win")]
        y.ops += [dict(op="rule", index=n, **row) for n, row in enumerate(rules)]
        self.call("patch", operations=y.ops, large_world=True)
        gem = max(i["id"] for i in self.call("inspect")["instances"] if i["x"] == 0 and i["z"] == 300)
        things = [dict(op="add", x=90 + 9 * k, z=z, height=4, yaw=0, slot=self.slots["house"]) for k in range(9) for z in (-18, 20)]
        things += [dict(op="add", x=128 + 7 * k, z=-8, height=2, yaw=0, slot=self.slots["stall"]) for k in range(4)]
        things += [dict(op="add", x=112 + 4 * k, z=0, height=1, yaw=0, slot=self.slots["panel"], acts=gem) for k in range(6)]
        rng = random.Random(3)
        things += [dict(op="add", x=rng.uniform(60, 330), z=rng.uniform(70, 640), height=rng.randrange(5, 9), yaw=rng.randrange(360), slot=self.slots["tree"]) for _ in range(1400)]
        for k in range(0, len(things), 100):
            self.call("patch", operations=[{**t, "x": round(t["x"], 1), "z": round(t["z"], 1)} for t in things[k:k + 100]], large_world=True)
        # Out of the door, up to the market and through it. On the wing hands off, and the same way after the return.
        walk = [dict(ticks=60, x=-60), dict(ticks=12 * SECOND, x=100), dict(ticks=4 * SECOND, x=60, z=40), dict(ticks=OUT * SECOND - 60 - 16 * SECOND, x=-20)]
        return walk + [dict(ticks=(BACK - OUT) * SECOND), *walk, dict(ticks=(END - BACK - OUT) * SECOND, x=-10)]

    def late(self, plan, most, stop, keep):
        answer = subprocess.run([NODE, "--no-addons", "--input-type=module", "-e", LATE, self.work, plan, str(most), str(stop), str(keep)],
                                cwd=SDK, timeout=240, capture_output=True, text=True)
        self.assertEqual(answer.returncode, 0, answer.stderr[-1500:])
        return json.loads(answer.stdout)

    def test_the_town_goes_on_while_the_player_is_away(self):
        now, payload, plan = self.packed(self.town())
        worlds = project.world_module().folders(now)

        def play(*options):
            return game_tools.play(SDK, "replay", payload, plan, "--seed", 1, *worlds, *options)
        native = play("--trace", 1)
        self.assertEqual((native["ticks"], native["status"]), (END * SECOND, "playing"), native)
        web_export.build_game(SDK, now, payload, self.work / "web/index.html", "folder")
        # One spare square, so every way back reads again.
        late = self.late(plan, 30, 100, 1)
        self.assertGreater(late["waits"], 100)
        for a, b in zip(late["trace"], native["trace"], strict=True):
            self.assertEqual(a, b)
        # A save of the browser from the middle of a wait goes on alike on the desktop.
        self.assertTrue(OUT * SECOND < late["held"] < END * SECOND, late["held"])
        self.assertEqual(play("--resume", self.work / "held.sav")["digest"], native["digest"])
        # What was bought is paid once, and what was taken stays away.
        self.assertEqual((native["inventory"], late["goods"], native["events"]["collect"]), ([2, 0, 0, 0], [2, 0, 0, 0], 6))
        # All squares at hand, as in a page that shows them: the people stand on the slope.
        calm = self.late(plan, 0, 1, 96)
        self.assertEqual(calm["digest"], native["digest"])
        seen = {tick / SECOND: rows for tick, rows in calm["people"]}

        def count(second, spot):
            return sum(math.hypot(x - spot[0], z - spot[1]) < 18 for x, _, z, size, _ in seen[second + .25][:110] if size)
        there = {t: (count(t, MARKET), count(t, HOMES), sum(row[3] > 0 for row in seen[t + .25][:110])) for t in (22, 63, 64, 72, 107)}
        print(there)
        self.assertGreater(there[22][0], 80)             # noon: most have come
        self.assertEqual((there[63][2], there[64][2]), (0, 0))  # back in the evening: all are at home, and nobody was seen to go
        self.assertTrue(there[72][0] < 10 < 30 < there[72][1], there)     # the next morning they come out of their houses
        self.assertGreater(there[107][0], 95)
        heights = [y for _, y, _, size, _ in seen[107.25] if size]
        self.assertTrue(min(heights) > 5 and max(heights) < 13, (min(heights), max(heights)))
        # Nobody jumps while the player is near enough to see it. Whoever comes in or goes is small.
        for t in sorted(seen):
            if t < 23 or t > 65:
                for was, now_ in zip(seen.get(t - .5, ()), seen[t]):
                    if min(was[3], now_[3]) > .5:
                        self.assertLess(math.hypot(was[0] - now_[0], was[2] - now_[2]), 2.8, t)


if __name__ == "__main__":
    unittest.main()
