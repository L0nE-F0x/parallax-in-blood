"""Cuts between a wet street, a tunnel, a storm and a portrait: what matters stays readable, and the light neither pumps nor flickers.

A cut is a change of level here, each with its own camera, weather and light. Uses both desktop players and Chrome with WebGL 2 and WebGPU.
Build with make all bin/player play-web first.
"""

import io
import os
from pathlib import Path
import shutil
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_game_mcp as base
import test_workshop as shop

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:
    raise unittest.SkipTest("Needs Pillow")

GAP = 6
MODELS = [shop.box("House", [6, 7, 4], "#59657a"), shop.box("Side", [.3, 4, 24], "#6b625a"), shop.box("Roof", [6.6, .3, 24], "#4c4640"),
          {"name": "Lamp post", "parts": [{"shape": "cylinder", "size": [.14, 3.4, .14], "color": "#30343a"}, {"shape": "sphere", "size": [.5, .5, .5], "at": [0, 3.4, 0], "color": "#ffd9a0"}]}]
WALK = {"steps": [{"ticks": 60}, {"ticks": 900, "z": -100}]}
TICKS = [2, 4, 58, *range(120, 127), 200, 280]
HOSTS = {
    "blood": dict(host="native", native_player="blood"),
    "c": dict(host="native", native_player="c"),
    "webgl2": dict(host="browser", backend="webgl2"),
    "webgpu": dict(host="browser", backend="webgpu"),
}
# Left, top, right and bottom of the player in each shot.
PLACE = {"Wet street": (.475, .38, .525, .53), "Tunnel": (.45, .42, .55, .70), "Storm": (.475, .38, .525, .53), "Portrait": (.38, .32, .62, .8)}
LEVELS = ("Wet street", "Tunnel", "Storm", "Portrait")


@unittest.skipUnless(base.GL and base.PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")),
                     "Set PARALLAX_MCP_GL_TEST=1. Needs both desktop players, the web player and Chrome")
class Cuts(unittest.TestCase):
    call = base.DesktopTests.call

    def setUp(self):
        base.DesktopTests.setUp(self)
        made = self.call("model", revision=self.base["revision"], models=MODELS)
        self.kind = {m["name"]: m for m in made["models"]}
        self.revision = self.call("patch", revision=made["revision"], operations=[
            *(dict(op="remove", id=i) for i in (2, 3, 4, 5)), dict(op="edit", id=6, x=0, z=-7),
            dict(op="game", win=["goal"], bound_x=0, bound_z=0, ground="#5d6672", time_limit=0)])["revision"]
        for name in LEVELS[1:]:
            self.revision = self.call("level", revision=self.revision, action="copy", level=1, name=name)["revision"]
        lamp = dict(colour="#ffc98a", reach=90, height=95)
        self.level(1, [dict(op="game", light="night", rain=70, camera="follow", camera_height=70, camera_distance=100, fog=25)],
                   [("House", x, z) for x in (-7, 7) for z in (4, -2, -8)], [("Lamp post", x, z, lamp) for x, z in ((-3, 3), (3, -3), (-3, -8))])
        self.level(2, [dict(op="game", light="indoor", dark=45, camera="third_person", camera_height=24, camera_distance=45, fog=10)],
                   [("Side", -3, 0), ("Side", 3, 0), ("Roof", 0, 0, 40)], [("Lamp post", x, z, lamp) for x, z in ((-2, 3), (2, -3), (-2, -8))])
        self.level(3, [dict(op="game", light="day", rain=100, camera="follow", camera_height=80, camera_distance=110, fog=35),
                       dict(op="rule", index=0, event="start", action="light_storm", value=5)], [("House", 8, -4), ("House", -8, 2)], [])
        self.level(4, [dict(op="game", light="dusk", camera="follow", camera_yaw=180, camera_height=14, camera_distance=26, camera_fov=30, fog=15)], [("House", -9, -10)], [])

    def level(self, number, ops, things, lamps):
        new = 0
        for name, x, z, *more in (*things, *lamps):
            new -= 1
            place = self.kind[name]["place"]
            ops += [dict(op="add", x=x, z=z, height=place["height"], yaw=0, slot=self.kind[name]["slot"], name=f"{name} {-new}"),
                    dict(op="component", id=new, role="scenery", scale=place["scale"], **({"lift": more[0]} if more and type(more[0]) is int else {}))]
            if more and type(more[0]) is dict:
                ops.append(dict(op="lamp", id=new, **more[0]))
        self.revision = self.call("patch", level=number, revision=self.revision, operations=ops)["revision"]

    def film(self, moments, **args):
        """Twelve moments of one player, three beside each other."""
        got = self.call("replay", **dict(dict(revision=self.revision, plan={"levels": [WALK] * 4}, moments=moments, seed=1), **args))
        sheet = Image.open(io.BytesIO(self.image)).convert("RGB")
        w, h = (sheet.width + GAP) // 3 - GAP, (sheet.height + GAP) // 4 - GAP
        self.assertEqual((len(moments), w * 9), (12, h * 16))
        return got, [sheet.crop((c * (w + GAP), r * (h + GAP), c * (w + GAP) + w, r * (h + GAP) + h)) for r in range(4) for c in range(3)]

    def test_every_shot_stays_readable_and_steady_on_every_player(self):
        films = {}
        for player, host in HOSTS.items():
            for level, name in enumerate(LEVELS, 1):
                got, frames = self.film([f"{level}-{t}" for t in TICKS], **host)
                if "backend" in host:
                    self.assertEqual({row["renderer"]["backend"] for row in got["frames"]}, {player})
                else:
                    self.assertEqual(got["native_player"], player)
                if os.getenv("PX_CUTS"):
                    Path(f"{os.environ['PX_CUTS']}-{level}-{player}.png").write_bytes(self.image)
                films[name, player] = got["digest"], frames
        self.assertEqual(len({digest for digest, _ in films.values()}), 1)
        rows = {}
        for (name, host), (_, frames) in films.items():
            # Between the words at the top and the message at the bottom.
            w, h = frames[0].size
            light = [ImageStat.Stat(f.crop((0, h * 3 // 10, w, h * 8 // 10)).convert("L")).mean[0] for f in frames]
            # A walking body changes the whole picture, and joints in the ground slide by. The middle grey of the left edge changes only with the light.
            run = [ImageStat.Stat(f.crop((0, h * 3 // 10, w // 5, h * 8 // 10)).convert("L")).median[0] for f in frames[3:10]]
            rows[name, host] = dict(light=[round(v, 1) for v in light], cut=round(abs(light[0] - light[2]), 2), step=round(max(abs(a - b) for a, b in zip(run, run[1:])), 2),
                                    shows=self.shows(name, frames[2]), walking=self.shows(name, frames[3]))
        for (name, host), row in rows.items():
            print(name, host, row, file=sys.stderr)
            with self.subTest(shot=name, host=host):
                # All players are equally bright at every moment.
                for desktop in ("blood", "c"):
                    reference = rows[name, desktop]["light"]
                    self.assertLess(max(abs(a - b) for a, b in zip(row["light"], reference, strict=True)), 2, desktop)
                # The first picture after a cut is as bright as the one half a second later. Only the storm grows dark, as its rule says.
                if name == "Storm":
                    self.assertTrue(5 < row["light"][0] - row["light"][2] < 15, row)
                else:
                    self.assertLess(row["cut"], 1)
                self.assertLessEqual(row["step"], 1)
                self.assertGreater(min(row["shows"], row["walking"]), .3)
        # The measure notices a player who is lost in the dark.
        _, frames = self.film([str(t) for t in TICKS], host="native", native_player="blood", level=2, plan=WALK, operations=[dict(op="game", dark=100, light="night")])
        lost = self.shows("Tunnel", frames[2])
        print("Tunnel without light", lost, file=sys.stderr)
        self.assertLess(lost, rows["Tunnel", "blood"]["shows"] / 2)

    def shows(self, name, frame):
        """Which share of the place where the player stands differs clearly from the ground around it."""
        w, h = frame.size
        x0, y0, x1, y1 = (round(v * s) for v, s in zip(PLACE[name], (w, h, w, h)))
        around = frame.crop((max(0, x0 - w // 8), y0, x0, y1))
        ground = [sorted(band.tobytes())[band.width * band.height // 2] for band in around.split()]
        here = frame.crop((x0, y0, x1, y1))
        far = ImageChops.difference(here, Image.new("RGB", here.size, tuple(ground)))
        strong = [max(p) > 40 for p in zip(*(b.tobytes() for b in far.split()))]
        return round(sum(strong) / len(strong), 2)


if __name__ == "__main__":
    unittest.main()
