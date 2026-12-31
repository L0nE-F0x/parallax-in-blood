"""Twenty times from a room to a street, into a flight that turns back and home, in a large world on both hosts.

Needs what tools/test_bodies.py needs. The browser's rules get every square late, each after a time of its own, and must
end where the desktop ends with all squares at hand. The pictures need bin/player, an offscreen GPU and, for the page,
Chrome in PARALLAX_CHROME and PARALLAX_PLAYWRIGHT.
"""
import json
import os
import random
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import project_mcp as project
import test_bodies
import web_export
from test_bodies import NODE, SDK, Yard, box

Base = type("Base", (test_bodies.Bodies,), {name: None for name in dir(test_bodies.Bodies) if name.startswith("test_")})

RETURN = 840    # ticks of one way out and home
PAGE = os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT")
# In the far place, on the wing or below it, and at home, each a while after the jump there.
STOPS = [k * RETURN + at for k in range(20) for at in (400, 700, 839)]
# Some of them again, each in a player that starts there and has loaded nothing else before.
FRESH = [k * RETURN + at for k, at in ((0, 839), (5, 400), (7, 700), (11, 839), (16, 400), (18, 700), (19, 400), (19, 700), (19, 839))]
LATE = r"""
import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {initPlay} from './browser/play/host.js';
import {Run} from './browser/play/levels.js';
import {format} from './browser/play/save.js';
import {openWorld} from './browser/play/world.js';
import {player,readPlan} from './browser/play/plan.js';
const [dir,planFile,most,stop,keep]=process.argv.slice(1);
const read=file=>new Uint8Array(readFileSync(join(dir,'web',file))),data=file=>JSON.parse(Buffer.from(read(file)));
const scene=data(data('parallax-web.json').scene),part=scene.levels?.[0]??scene;
const land=await openWorld(part.land,{read}),region=land.region,sleep=ms=>new Promise(done=>setTimeout(done,ms));
let seed=77,reads=0;
land.region=async row=>{reads++;seed=(Math.imul(seed,1103515245)+12345)>>>0;await sleep((seed>>>8)%(Number(most)+1));return region(row);};
// A page keeps 96 squares for the rules. With only a few every way home has to read them again.
const real=initPlay(read(scene.wasm)),open=()=>{const api=real();return {...api,px_land_trim:(land,n)=>api.px_land_trim(land,Number(keep))};};
const game=read(scene.payload),run=new Run(open,game,1,[land]),plan=readPlan(JSON.parse(readFileSync(planFile)));
run.start(1);
const g=run.game,keys=player(plan),trace=[{tick:0,digest:g.digest()}];
let waits=0,longest=0,held=null;
while(g.tick<plan.ticks&&g.status===0){
  const c=keys(g.tick);let since=0;
  while(!g.advance(c.x,c.z,c.buttons)){
    // A save made while the rules wait is one of the tick before.
    if(!since){since=performance.now();waits++;if(waits===Number(stop))held=[g.tick,format(game,1).pack(run.record)];}
    await sleep(1);
  }
  if(since)longest=Math.max(longest,performance.now()-since);
  trace.push({tick:g.tick,digest:g.digest()});
}
if(held)writeFileSync(join(dir,'held.sav'),held[1]);
console.log(JSON.stringify({ticks:g.tick,digest:g.digest(),trace,waits,longest,reads,held:held?.[0]}));
"""


class Travel(Base):
    def setUp(self):
        super().setUp()
        self.call("model", models=[box("House", [5, 4, 5], "#a8674a"), box("Tower", [3, 12, 3], "#6b7a8c"), box("Wing", [6, 1, 6], "#d8b04a"), box("Panel", [1, 3, 8], "#c9b79c")])
        self.slots = {Path(a["model"]).name.split(".")[0].split("_")[0]: a["slot"] for a in self.call("inspect")["assets"]}

    def journey(self):
        """A room at the edge of a square, a street through three squares, a flight of 500 m and two places far away."""
        y = Yard(self.slots)
        y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
        y.ops += [dict(op="game", health=9, win=[], time_limit=2000, time_wins=False, bound_x=0, bound_z=0, speed=100, camera_distance=200, camera_height=150),
                  dict(op="edit", id=1, x=56, z=0)]
        # The room is open to the street on its right.
        y.add("left", "panel", 51, 0, 3, role="wall")
        y.ops += [dict(op="add", x=56, z=z, height=3, yaw=90, slot=self.slots["panel"]) for z in (-4, 4)]
        y.ids["_a"], y.ids["_b"] = -len(y.ids) - 1, -len(y.ids) - 2
        y.ops += [dict(op="component", id=y.ids[k], role="wall") for k in ("_a", "_b")]
        for key, x, z in (("home", 56, 0), ("street", 90, 0), ("north", -900, -1200), ("east", 1500, 700)):
            y.add(key, "block", x, z, role="zone")
        y.add("wing", "wing", 300, 62, role="platform", lift=80, motion="patrol", speed=500, range=5000, angle=0)
        rows = []
        for k in range(20):
            start = k * RETURN / 12
            rows.append((start + 15, ("street", "north", "street", "east")[k % 4]))
            rows.append((start + 35, "wing"))
            rows.append((start + 60, "home"))
        y.ops += [dict(op="rule", index=n, event="time", count=round(t), action="teleport", object=y.ids[to]) for n, (t, to) in enumerate(rows)]
        y.ops.append(dict(op="rule", index=len(rows), event="time", count=1900, action="win"))
        self.call("patch", operations=y.ops, large_world=True)
        rng, scenery = random.Random(5), []
        for k in range(18):
            scenery += [dict(op="add", x=74 + 9 * k, z=z, height=4, yaw=0, slot=self.slots["house"]) for z in (-9, 9)]
        for x, z in ((-900, -1200), (1500, 700)):
            scenery += [dict(op="add", x=x + a, z=z + b, height=4, yaw=rng.randrange(360), slot=self.slots["house"])
                        for a in range(-24, 25, 12) for b in range(-24, 25, 12) if a or b]
        scenery += [dict(op="add", x=rng.randrange(-1100, 1700), z=rng.randrange(-1400, 900), height=12, yaw=rng.randrange(360), slot=self.slots["tower"])
                    for _ in range(300)]
        # The wing flies between two rows of towers through five squares.
        scenery += [dict(op="add", x=x, z=50 + 20 * k, height=12, yaw=0, slot=self.slots["tower"]) for k in range(27) for x in (295.2, 304.8)]
        for k in range(0, len(scenery), 100):
            self.call("patch", operations=scenery[k:k + 100], large_world=True)
        # Into the walls of the room, out of the door and along the street, back again, round on the wing.
        way = []
        for k in range(20):
            side = 100 if k % 2 else -100
            way += [dict(ticks=60, x=-100, z=side), dict(ticks=60, z=-side), dict(ticks=60, x=100), dict(ticks=80, x=100, z=side // 2),
                    dict(ticks=80, x=-100, z=side // 4), dict(ticks=80, z=side, dash=True)]
            way += [dict(ticks=150, x=side), dict(ticks=150), dict(ticks=RETURN - 720, x=100)]
        return way

    def packed(self, way):
        now = project.Project(self.root)
        payload, issues = game_tools.pack(SDK, now, self.work)
        self.assertEqual(issues, [])
        plan = self.work / "plan.json"
        plan.write_text(json.dumps(dict(steps=way)))
        return now, payload, plan

    @unittest.skipUnless((SDK / "bin" / ("player" + project.EXT)).is_file(), "Needs bin/player and an offscreen GPU")
    def test_the_desktop_draws_nothing_stale_after_twenty_returns(self):
        now, payload, plan = self.packed(self.journey())
        shoot = lambda ticks: {row["at"]: data for row, data in
                               game_tools.native_frames(SDK, now, payload, plan, 1, [str(t) for t in ticks], (800, 450), self.work)}
        travelled = shoot(STOPS)
        self.assertEqual(len(travelled), 60)
        for at in FRESH:
            self.assertEqual(travelled[str(at)], shoot([at])[str(at)], at)

    def page(self, folder, most, *how):
        env = dict(os.environ, CHROME=os.environ["PARALLAX_CHROME"])
        run = subprocess.run([NODE, SDK / "browser/play/checks/travel.mjs", self.work / folder, str(most), *map(str, how)],
                             cwd=SDK, env=env, timeout=240, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        report = json.loads(run.stdout)
        self.assertEqual(report["errors"], [])
        return report

    @unittest.skipUnless(PAGE, "Needs Chrome and Playwright")
    def test_the_page_draws_nothing_stale_after_twenty_returns_with_late_squares(self):
        now, payload, plan = self.packed(self.journey())
        web_export.build_game(SDK, now, payload, self.work / "plan/index.html", "folder", {"seed": 1, **json.loads(plan.read_text())})

        def shoot(ticks, most):
            out = self.work / "shots"
            shutil.rmtree(out, ignore_errors=True)
            out.mkdir()
            report = self.page("plan", most, "seek", ",".join(map(str, ticks)), out)
            self.assertEqual([tick for tick, _ in report["rows"]], ticks)
            return {t: (out / f"{t}.png").read_bytes() for t in ticks}, report
        # One picture of every return, and all three of the last.
        travelled, report = shoot(sorted({*(STOPS[3 * k + k % 3] for k in range(20)), *STOPS[-3:]}), 60)
        self.assertGreater(report["reads"], 500)
        for at in STOPS[-3:]:
            self.assertEqual(travelled[at], shoot([at], 0)[0][at], at)

    @unittest.skipUnless(PAGE, "Needs Chrome and Playwright")
    def test_the_live_page_loses_no_tick_while_squares_are_late(self):
        # Nobody touches the keys. The rules carry the player to all places, and the wing carries it on.
        self.journey()
        now, payload, plan = self.packed([dict(ticks=20 * RETURN)])
        worlds = project.world_module().folders(now)
        native = game_tools.play(SDK, "replay", payload, plan, "--seed", 1, *worlds, "--trace", 1)
        want = {row["tick"]: row["digest"] for row in native["trace"]}
        web_export.build_game(SDK, now, payload, self.work / "live/index.html", "folder")
        report = self.page("live", 60, "live", 10400)
        rows = [row for row in report["rows"] if row[2] == "play"]
        self.assertGreaterEqual(rows[-1][0], 20 * RETURN)
        waits, last = set(), -1
        for tick, digest, *_ in rows:
            self.assertGreaterEqual(tick, last)
            if tick == last:
                waits.add(tick)
            last = tick
            if tick <= 20 * RETURN:
                self.assertEqual(digest, want[tick], tick)
        self.assertGreater(len(waits), 40)
        print(dict(frames=len(rows), waits=len(waits), reads=report["reads"], end=rows[-1][0]))

    def test_twenty_ways_out_and_home_end_alike_however_late_the_squares_come(self):
        now, payload, plan = self.packed(self.journey())
        worlds = project.world_module().folders(now)

        def play(*options):
            return game_tools.play(SDK, "replay", payload, plan, "--seed", 1, *worlds, *options)
        native = play("--trace", 1)
        self.assertEqual((native["ticks"], native["status"]), (20 * RETURN, "playing"))
        web_export.build_game(SDK, now, payload, self.work / "web/index.html", "folder")
        for most, stop, keep in ((0, 1, 96), (0, 30, 1), (40, 45, 1)):
            answer = subprocess.run([NODE, "--no-addons", "--input-type=module", "-e", LATE, self.work, plan, str(most), str(stop), str(keep)],
                                    cwd=SDK, timeout=240, capture_output=True, text=True)
            self.assertEqual(answer.returncode, 0, answer.stderr[-1500:])
            late = json.loads(answer.stdout)
            print({k: v for k, v in late.items() if k != "trace"})
            for a, b in zip(late["trace"], native["trace"], strict=True):
                self.assertEqual(a, b)
            self.assertEqual(late["digest"], native["digest"])
            # The desktop goes on from a save that the browser made while it waited.
            self.assertEqual(play("--resume", self.work / "held.sav")["digest"], native["digest"])


if __name__ == "__main__":
    unittest.main()
