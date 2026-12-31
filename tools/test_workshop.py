"""From a dark workshop into the sun: which thing throws a wrong shadow, one change and its undo, and a steady light on the way.

Uses the real tools, both desktop players, WebGL 2 and WebGPU. Build with make all bin/player play-web first.
"""

import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_game_mcp as base

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:
    raise unittest.SkipTest("Needs Pillow")

SIZE = "800x450"
FRAMES = 16


def box(name, size, color, **more):
    return {"name": name, "parts": [{"shape": "box", "size": size, "color": color, **more}]}


MODELS = [box("Wall", [8, 3, .2], "#8d7a66"), box("Side", [.2, 3, 2.3], "#8d7a66"), box("Lintel", [.2, .8, 1.7], "#7a6653"), box("Roof", [8.4, .2, 6.4], "#5d5148"),
          box("Bench", [2, .9, .8], "#a8743c"), box("Plank", [.5, .12, 3], "#94683a"), box("Post", [.2, 4, .2], "#6d5a45")]
# The door is in the west wall. The day's sun stands in the west and shines in.
WAY = {"steps": [{"ticks": 30}, {"ticks": 200, "x": -100}, {"ticks": 40}]}


@unittest.skipUnless(base.GL and base.PLAYER and (shutil.which("google-chrome-stable") or os.getenv("PARALLAX_CHROME")), "Set PARALLAX_MCP_GL_TEST=1. Needs both desktop players, the web player and Chrome")
class Workshop(unittest.TestCase):
    call = base.DesktopTests.call

    def setUp(self):
        base.DesktopTests.setUp(self)
        made = self.call("model", revision=self.base["revision"], models=MODELS)
        kind = {m["name"]: m for m in made["models"]}
        ops, self.ids = [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)], {}
        ops.append(dict(op="game", win=[], time_limit=900, camera="first_person", camera_fov=65, bound_x=0, bound_z=0, ground="#8a8578", fog=5))
        ops.append(dict(op="edit", id=1, x=2, z=0, yaw=270))

        def add(name, model, x, z, **component):
            self.ids[name] = -len(self.ids) - 1
            place = kind[model]["place"]
            ops.extend([dict(op="add", x=x, z=z, height=place["height"], yaw=0, slot=kind[model]["slot"], name=name),
                        dict(op="component", id=self.ids[name], **dict(dict(role="wall", scale=place["scale"]), **component))])
        add("North wall", "Wall", 0, -3)
        add("South wall", "Wall", 0, 3)
        add("Left of the door", "Side", -4, 2)
        add("Right of the door", "Side", -4, -2)
        add("Back wall 1", "Side", 4, 2)
        add("Back wall 2", "Side", 4, -2)
        add("Back wall 3", "Side", 4, 0)
        add("Lintel", "Lintel", -4, 0, role="scenery", lift=22)
        add("Roof", "Roof", 0, 0, role="scenery", lift=30)
        add("Bench", "Bench", 0, 2)
        add("Forgotten plank", "Plank", -9, 2, role="scenery", lift=40)
        done = self.call("patch", revision=made["revision"], operations=ops)
        self.revision = done["revision"]
        self.plank = next(i["id"] for i in self.call("inspect")["instances"] if i.get("name") == "Forgotten plank")

    def shot(self, tick=120, host="browser", **args):
        got = self.call("replay", **dict(dict(revision=self.revision, host=host, plan=WAY, moments=[str(tick)], size=SIZE, seed=1), **args))
        return got["frames"][0], Image.open(io.BytesIO(self.image)).convert("RGB")

    def bar(self, dark, free):
        """Where the first picture is darker than the second one, below the horizon and left of the messages."""
        pixels = ImageChops.subtract(free, dark).convert("L").crop((0, 240, 540, 445)).point(lambda v: 255 * (v > 30))
        return pixels.getbbox(), pixels.histogram()[255]

    def test_a_wrong_shadow_names_its_thing_and_one_change_is_undone(self):
        scene = self.library / "test/scene.pxs"
        authored = scene.read_bytes()
        for backend in ("webgl2", "webgpu"):
            with self.subTest(backend=backend):
                _, with_bar = self.shot(backend=backend)
                frame, without = self.shot(backend=backend, operations=[dict(op="remove", id=self.plank)])
                self.assertIn("webgpu" if backend == "webgpu" else "webgl", str(frame["renderer"]).lower())
                (x0, y0, x1, y1), size = self.bar(with_bar, without)
                self.assertGreater(size, 1500)
                spot = [(x0 + x1) // 2, 240 + (y0 + y1) // 2]
                # The plank hangs out of view. The picture shows only a dark bar on the ground.
                frame, _ = self.shot(backend=backend, pick=spot, sun="high")
                seen = frame["pick"]
                self.assertEqual(seen["hit"]["kind"], "ground", seen)
                self.assertEqual((seen["shadow"]["caster"]["id"], seen["shadow"]["caster"]["name"]), (self.plank, "Forgotten plank"))
                self.assertLess(seen["shadow"]["visibility"], .2)
                # Beside the bar the ground is lit and nothing is in the way.
                frame, _ = self.shot(backend=backend, pick=[spot[0], spot[1] + 45], sun="high")
                self.assertIsNone(frame["pick"]["shadow"]["caster"])
                self.assertGreater(frame["pick"]["shadow"]["visibility"], .8)
        # One setting changes: the plank moves away from the yard.
        before = {host: self.shot(host=host)[1].tobytes() for host in ("native", "browser")}
        done = self.call("patch", revision=self.revision, operations=[dict(op="edit", id=self.plank, z=30)])
        self.revision, authored_again = done["revision"], done["snapshot"]
        for host, picture in before.items():
            box_, size = self.bar(Image.frombytes("RGB", (800, 450), picture), self.shot(host=host)[1])
            self.assertGreater(size, 1500, host)
        self.revision = self.call("revert", revision=self.revision, snapshot=authored_again)["revision"]
        self.assertEqual(scene.read_bytes(), authored)
        self.assertEqual({host: self.shot(host=host)[1].tobytes() for host in before}, before)

    def walk(self):
        """Every second tick of the way out, the largest change while standing still, and how steady one light stays."""
        out = Path(tempfile.mkdtemp(dir=self.library.parent, prefix="way-"))
        self.addCleanup(shutil.rmtree, out, True)
        (out / "plan.json").write_text(json.dumps(WAY))
        images, most, ticks = [], 0, list(range(2, 270, 2))
        for part in range(0, len(ticks), FRAMES):
            folder = out / str(part)
            folder.mkdir()
            with (out / "said.json").open("w+b") as said, (out / "errors").open("w+b") as errors:
                run = subprocess.Popen([base.HOST.parent / "player", "--game-replay", self.library / "test", "--plan", out / "plan.json", "--frames",
                                        ",".join(map(str, ticks[part:part + FRAMES])), "--out", folder, "--size", SIZE, "--seed", "1"], stdout=said, stderr=errors,
                                       env=dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy"))
                _, status, used = os.wait4(run.pid, 0)
                run.returncode = os.waitstatus_to_exitcode(status)
            self.assertEqual(run.returncode, 0, (out / "errors").read_text()[-600:])
            most = max(most, used.ru_maxrss)
            rows = json.loads((out / "said.json").read_bytes())["frames"]
            images += [Image.open(folder / f["file"]).convert("RGB").crop((0, 110, 800, 410)) for f in rows]
        still = max(max(high for _, high in ImageChops.difference(a, b).getextrema()) for a, b in zip(images[4:13], images[5:14]))
        light = [ImageStat.Stat(i.convert("L")).mean[0] for i in images]
        # The sky over the horizon is in sight through the door all the way. It must not grow brighter or darker.
        sky = [ImageStat.Stat(i.crop((380, 80, 420, 104)).convert("L")).mean[0] for i in images]
        return dict(still=still, sky=round(max(sky) - min(sky), 2), step=round(max(abs(a - b) for a, b in zip(sky, sky[1:])), 2), inside=round(light[5]), outside=round(light[-1]), megabytes=most // 1024)

    def test_the_way_into_the_sun_is_steady_and_costs_the_same_after_the_change(self):
        rows = []
        for change in (None, dict(op="edit", id=self.plank, z=30)):
            if change:
                self.revision = self.call("patch", revision=self.revision, operations=[change])["revision"]
            cost = self.call("profile", revision=self.revision, size="1280x720", frames=270)
            rows.append(dict(self.walk(), frame_p95=cost["frame_ms"]["p95"], gpu_p95=cost["gpu_ms"]["p95"]))
        print(*rows, sep="\n", file=sys.stderr)
        for row in rows:
            self.assertLessEqual(row["still"], 8)
            self.assertLess(row["sky"], 8)
            self.assertLess(row["step"], 1.5)
            self.assertGreater(row["outside"], row["inside"] * 2)
            self.assertLess(row["frame_p95"], 16.7)
        self.assertLess(abs(rows[0]["megabytes"] - rows[1]["megabytes"]), 24)


if __name__ == "__main__":
    unittest.main()
