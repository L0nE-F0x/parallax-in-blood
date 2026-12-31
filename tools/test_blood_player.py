"""Draw the same recorded games with the C host and with the Blood player.

Both programs run the same rules and send the same calls. Every picture must
have equal bytes, and every digest must match. Set PARALLAX_KEEP to a folder
to look at the pictures of both.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import character
import game_starter
import project_review
import regions
from test_play_flow import SCENE, SHOP, SPIKES

ROOT = Path(__file__).resolve().parents[1]
C_HOST = ROOT / "bin/parallax"
PLAYER = ROOT / "bin/player"
RIGS, SKINS = ROOT / "tools/rigs", ROOT / "browser/skin"
KINDS = {
    "wolf": {"kind": "quadruped", "colors": {"main": "#e8743b"}, "features": {"pattern": "stripes"}},
    "bird": {"kind": "bird", "colors": {"main": "#3b8de8"}, "features": {"crest": "plume"}},
    "slime": {"kind": "blob", "colors": {"main": "#54d06a"}, "features": {"top": "antenna"}},
}
# Four models per scene: scenery, the player, a foe and something to find.
# They cover plain and skinned models, several parts, shared maps and a JPEG.
CASTS = {
    "minimal": ("lighthouse", "fox", "wolf", "gem"),
    "climb": ("block", "hero", "drone", "goal"),
    "rich": ("block", "wolf", "bird", "gem"),
    "runner": ("rowboat", "tinker", "ray", "star"),
    "slide": ("lookout", "keeper", "slime", "goal"),
    "waves": ("spikes", "keeper", "slime", "drone"),
}
FILES = {"lighthouse": ROOT / "models/lighthouse.glb", "lookout": ROOT / "models/lookout.glb",
         "rowboat": ROOT / "models/rowboat.glb", "star": ROOT / "browser/samples/star.glb",
         "fox": SKINS / "fox.glb", "keeper": SKINS / "keeper.glb", "tinker": RIGS / "tinker.glb", "ray": RIGS / "ray.glb"}
MANIFEST = {"schema": 1, "project": "parity", "engine_version": "0.1.0", "blood_toolchain": "0.0.24", "min_opengl": "4.1",
            "scene": "scene.pxs", "world": "grid", "play": "game", "sdk_packages": ["engine", "surface", "assets", "swarm"]}
MOMENTS = ",".join(["title", *(str(t) for t in range(0, 1761, 40)), "end"])


def plan():
    """Fifteen seconds of running, turning, jumping, dashing and hitting."""
    steps = []
    for i in range(30):
        x, z = ((90, 0), (60, 70), (0, 100), (-80, 30), (0, 0), (-40, -90))[i * 7 % 6]
        steps.append({"ticks": 57, "x": x, "z": z})
        steps.append({"ticks": 3, "x": x, "z": z, "jump": i % 2 == 0, "dash": i % 3 == 0, "action": i % 3 != 0})
    return {"steps": steps}


@unittest.skipUnless(PLAYER.is_file() and C_HOST.is_file(), "needs bin/parallax and bin/player (make parity)")
class BloodPlayer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="blood-player-")
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.models = {name.lower(): data for name, (data, _) in game_starter.built().items()}
        cls.models |= {name: character.make_character(**spec)[0] for name, spec in KINDS.items()}
        cls.models |= {name: path.read_bytes() for name, path in FILES.items()}
        (cls.work / "plan.json").write_text(json.dumps(plan()))

    def project(self, scene, cast=None, look="cinematic", text=None):
        folder = self.work / f"{scene}-{self._testMethodName}"
        (folder / "models").mkdir(parents=True)
        names = cast or CASTS[scene]
        keys = ("model", "second", "asset2", "asset3")
        for name in names:
            (folder / f"models/{name}.glb").write_bytes(self.models[name])
        manifest = MANIFEST | {"look": look} | {key: f"models/{name}.glb" for key, name in zip(keys, names)}
        (folder / "parallax.json").write_text(json.dumps(manifest))
        (folder / "scene.pxs").write_text(text or (ROOT / f"play/samples/{scene}.pxs").read_text())
        return folder

    def run_host(self, program, *args, **env):
        run = subprocess.run([program, *args], capture_output=True, text=True, timeout=300,
                             env=dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy", **env))
        self.assertEqual(run.returncode, 0, f"{program.name}: {run.stderr[-2000:]}")
        return run.stdout

    def same(self, folder, *more, frames=MOMENTS, plan="plan.json", **env):
        label = "-".join([folder.name, Path(plan).stem, *(m.strip("-") for m in map(str, more)), *env])
        reports, wrong = [], []
        for program in (C_HOST, PLAYER):
            out = self.work / f"{label}-{program.name}"
            out.mkdir()
            reports.append(json.loads(self.run_host(program, "--game-replay", folder, "--plan", self.work / plan,
                                                    "--frames", frames, "--out", out, *more, **env)))
        self.assertEqual(*reports, "the reports differ")
        for frame in reports[0]["frames"]:
            pair = [self.work / f"{label}-{p.name}" / frame["file"] for p in (C_HOST, PLAYER)]
            if pair[0].read_bytes() != pair[1].read_bytes():
                wrong.append(frame["file"])
            if keep := os.environ.get("PARALLAX_KEEP"):
                for path in pair:
                    target = Path(keep) / path.parent.name
                    target.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, target)
        self.assertEqual(wrong, [], f"{label}: these pictures differ")
        return reports[0], self.work / f"{label}-{C_HOST.name}"

    def test_objective_survives_the_intro_then_changes_at_the_exit(self):
        """Vary only the words. They must reach the screen, in the right phase, without changing the simulation."""
        lines = SCENE.splitlines()
        settings = lines[3].split()
        settings[14:20] = ["10", "150", "3", "450", "0", "3"]  # hearts, lives, clock, collect and reach the flag
        lines[3] = " ".join(settings)
        lines[2] = "3 3 0 3"
        lines[6] = "0 -12 2 0 0 3 Flag -"
        lines.insert(-1, "3 3 0 0 0 0 0 0 0 0 0 0 100 0 -1")
        steps = [{"ticks": 360}, {"ticks": 180, "z": -100}, {"ticks": 100}, {"ticks": 220, "z": -100}]
        (self.work / "north.json").write_text(json.dumps({"steps": steps}))

        def shot(name, goal, opened):
            text = "\n".join([*lines, f"1 {goal}", f"33 {opened}", ""])
            folder = self.project(name, cast=("goal", "hero"), text=text)
            result, out = self.same(folder, "--size", "800x450", frames="title,330,600", plan="north.json")
            self.assertEqual(result["status"], "won")
            self.assertEqual([r["score"] for r in result["frames"][1:]], [0, 1])
            return result, [project_review.rgb((out / r["file"]).read_bytes()) for r in result["frames"]]

        # Even the end of a 60-character word must be readable on a small screen.
        long = "W" * 58
        report, base = shot("baseline", long + "00", "Raise~the~flag")
        changed, first = shot("first", long + "XX", "Raise~the~flag")
        final, second = shot("second", long + "00", "Bring~the~gem~home")
        self.assertEqual(report, changed)
        self.assertEqual(report, final)
        self.assertTrue(base[:2] == second[:2], "Exit instructions appeared before the exit opened")
        self.assertTrue(base[2] == first[2], "Old instructions remained after the exit opened")
        self.assertTrue(base[0] != first[0], "The title screen clipped the objective")
        for before, after in ((base[1], first[1]), (base[2], second[2])):
            pixels = {i // 3 for i, (a, b) in enumerate(zip(before, after)) if a != b}
            self.assertGreater(len(pixels), 30, "The objective is missing or clipped")
            self.assertTrue(all(10 < p % 800 < 380 and 42 < p // 800 < 212 for p in pixels),
                            "The objective must stay below the hearts and clear of the clock and the player")

    def test_guide_points_to_the_last_pickup_on_either_side(self):
        """A moving camera and off-screen objective need a visible, correctly directed mark."""
        (self.work / "wait.json").write_text(json.dumps({"steps": [{"ticks": 420}]}))
        for side in (-1, 1):
            with self.subTest(side=side):
                scene = SCENE.replace("0 -4 1 0 1 2 Gem", f"{side * 19} 4 1 0 1 2 Gem")
                folder = self.project("bearing" + str(side), cast=("goal", "hero"), text=scene)
                report, out = self.same(folder, "--size", "800x450", frames="420", plan="wait.json")
                frame = report["frames"][0]
                self.assertEqual((frame["tick"], frame["score"]), (420, 0))
                rgb = project_review.rgb((out / frame["file"]).read_bytes())
                # The authored accent must appear on the side of the target.
                # Sample the middle height away from the meters and buttons.
                accent = int(scene.splitlines()[3].split()[34]).to_bytes(3, "big")

                def count(start):
                    return sum(rgb[3*i:3*i+3] == accent for y in range(170, 280)
                               for i in range(800*y + start, 800*y + start + 72))

                self.assertGreater(count(0 if side < 0 else 728), 24)
                self.assertEqual(count(728 if side < 0 else 0), 0)

    def test_a_recorded_purchase(self):
        """A potion, a map and a free gift by number. Both programs sell them at the same tick and draw the same stock."""
        folder = self.project("stall", cast=("goal", "hero"), text=SHOP)
        steps = [{"ticks": 60}, {"ticks": 1, "pick": 1}, {"ticks": 59}, {"ticks": 1, "pick": 2}, {"ticks": 1}, {"ticks": 58, "pick": 3}, {"ticks": 60, "x": 60}]
        for name, change in (("buys", {}), ("looks", {"pick": None})):
            rows = [{k: v for k, v in (step | change).items() if v is not None} for step in steps]
            (self.work / f"{name}.json").write_text(json.dumps({"steps": rows}))
        bought, _ = self.same(folder, "--size", "800x450", frames="60,61,120,121,122,123,end", plan="buys.json")
        looked, _ = self.same(folder, "--size", "800x450", frames="60,61,120,121,122,123,end", plan="looks.json")
        self.assertEqual([r["score"] for r in bought["frames"]], [0, 0, 0, 0, 0, 5, 5])
        same = [a["digest"] == b["digest"] for a, b in zip(bought["frames"], looked["frames"])]
        self.assertEqual(same, [True] + [False] * 6, "a purchase changes the game from its own tick on")

    def test_every_sample_scene(self):
        for scene in CASTS:
            with self.subTest(scene):
                self.same(self.project(scene))

    def test_a_crowd(self):
        """Two groups of figures share poses, change their gait and throw shadows. One has the model of the player."""
        lines = (ROOT / "play/samples/minimal.pxs").read_text().rstrip("\n").split("\n")
        settings = lines[3].split()
        settings[21:23] = ["0", "0"]
        lines[3] = " ".join(settings)
        lines[1] = lines[1].replace("0 3 2 4 ", "0 3 2 6 ", 1)  # the next free ID
        lines[2] = "5 5 0 0"
        lines[7:7] = ["-7 0 1 0 1 4 - -", "7 0 1 0 0 5 - -"]
        lines += ["4 15 0 0 0 0 0 0 0 0 0 0 100 0 -1", "5 15 0 0 0 0 0 0 0 0 0 0 100 0 -1", "@crowd 2",
                  "1 60 1 4 5 0 0 40 13 30 10 1 0 50 0 0", "4 40 0 4 5 0 0 60 14 20 20 0 1 40 0 0"]
        folder = self.project("minimal", cast=("fox", "hero", "wolf", "gem"), text="\n".join([*lines, ""]))
        self.same(folder, "--size", "1280x720", frames="title,30,120,200,300,420,540,700,900,end")

    def levels(self, folder):
        """Make it a game with three levels."""
        (folder / "levels").mkdir()
        (folder / "scene.pxs").write_text(SCENE)
        (folder / "levels/cave.pxs").write_text(SPIKES)
        (folder / "levels/roof.pxs").write_text(SCENE.replace("0 Garden", "0 Roof"))
        manifest = json.loads((folder / "parallax.json").read_text())
        manifest["levels"] = [{"scene": scene, "name": name} for scene, name in (
            ("scene.pxs", "The garden"), ("levels/cave.pxs", "Crystal cave"), ("levels/roof.pxs", "Roof"))]
        (folder / "parallax.json").write_text(json.dumps(manifest))
        return folder

    def test_levels(self):
        north, west = {"ticks": 400, "z": -100}, {"ticks": 400, "x": -100}
        for name, steps, frames in (
                ("won", (north, north, north), "title,1-0,1-60,1-card,2-0,2-60,2-card,3-30,end"),
                ("lost", (north, west), "1-card,2-30,end")):
            with self.subTest(name):
                shutil.rmtree(self.work / f"minimal-{self._testMethodName}", ignore_errors=True)
                folder = self.levels(self.project("minimal"))
                (self.work / f"{name}.json").write_text(json.dumps({"levels": [{"steps": [s]} for s in steps]}))
                self.same(folder, "--size", "1280x720" if name == "won" else "900x700", frames=frames, plan=f"{name}.json")

    def test_every_quality_and_look(self):
        for look, quality, size in (("classic", "high", "1000x700"), ("cinematic", "balanced", "800x450"),
                                    ("classic", "low", "1280x720")):
            with self.subTest(quality=quality, look=look):
                shutil.rmtree(self.work / f"waves-{self._testMethodName}", ignore_errors=True)
                self.same(self.project("waves", look=look), "--quality", quality, "--size", size, frames="title,30,400,end")

    def test_every_ground_and_light(self):
        """Grass, sand, snow and water, lit by day, dusk, night and lamps. Grass at each quality."""
        lines = (ROOT / "play/samples/minimal.pxs").read_text().split("\n")
        settings = lines[3].split()
        for style, light, quality in ((0, 3, "high"), (1, 2, "low"), (2, 0, "high"), (2, 1, "balanced"), (2, 2, "low"),
                                      (3, 1, "balanced"), (4, 0, "high"), (5, 2, "high"), (6, 1, "high"), (7, 0, "low")):
            with self.subTest(style=style, light=light, quality=quality):
                settings[33], settings[40] = str(style), str(light)
                shutil.rmtree(self.work / f"minimal-{self._testMethodName}", ignore_errors=True)
                folder = self.project("minimal", text="\n".join([*lines[:3], " ".join(settings), *lines[4:]]))
                folder = folder.rename(self.work / f"ground-{style}-{light}")
                self.same(folder, "--quality", quality, "--size", "800x450", frames="title,60,300")

    def test_a_camera_that_turns(self):
        """Look all around, up and down, while running, jumping and hitting."""
        steps = [step | {"turn": i * 217 % 4096, "tilt": (i * 97) % 700 - 480} for i, step in enumerate(plan()["steps"])]
        (self.work / "look.json").write_text(json.dumps({"steps": steps}))
        for scene, light in (("rich", 0), ("waves", 2)):
            with self.subTest(scene):
                lines = (ROOT / f"play/samples/{scene}.pxs").read_text().split("\n")
                settings = lines[3].split()
                for at, value in {26: 3, 27: 22, 28: 52, 30: 60, 40: light}.items():
                    settings[at] = str(value)
                folder = self.project(scene, text="\n".join([*lines[:3], " ".join(settings), *lines[4:]]))
                self.same(folder, plan="look.json", frames="title,30,120,200,300,420,540,700,900,end")

    def shining(self, path, settings, lamps):
        """Give things of a scene lights: id, colour, reach, strength, height, side, front, flicker, cone, tilt, turn."""
        lines = path.read_text().rstrip("\n").split("\n")
        self.assertEqual(len(lines[2].split()), 4, "the scene has lights already")
        lines[2] += f" {len(lamps)}"
        row = lines[3].split()
        for at, value in settings.items():
            row[at] = str(value)
        lines[3] = " ".join(row)
        path.write_text("\n".join([*lines, *(" ".join(map(str, lamp)) for lamp in lamps)]) + "\n")

    def ids(self, path):
        lines = path.read_text().split("\n")
        return sorted(int(line.split()[5]) for line in lines[4:4 + int(lines[2].split()[0])])

    def test_placed_lights(self):
        """More lights than shine at once, still and flickering, all round and in a cone, by day and in the dark."""
        for scene, light, dark, quality in (("rich", 2, 100, "high"), ("waves", 0, 0, "low"), ("climb", 1, 60, "balanced")):
            with self.subTest(scene):
                folder = self.project(scene)
                path = folder / "scene.pxs"
                lamps = [(ident, 0xff9040 if i % 3 else 0x60a0ff, 40 + 9 * i % 90, 60 + 17 * i % 240, 90, 10 * (i % 4), -10 * (i % 3),
                          40 * (i % 2), 70 * (i % 3 == 1), 60, 37 * i % 360) for i, ident in enumerate(self.ids(path)[:24])]
                self.assertGreater(len(lamps), 5)
                self.shining(path, {40: light, 43: dark}, lamps)
                self.same(folder, "--quality", quality, frames="title,0,60,200,420,700,1000,1400,end")

    @unittest.skipUnless((ROOT / "bin/forge").is_file(), "needs bin/forge")
    def test_a_large_world(self):
        """The starter with a world around its scene: loading, two rings of shadows, its ground map and the grass on it."""
        folder = self.work / "wide"
        subprocess.run([sys.executable, "-B", ROOT / "tools/px.py", "new", folder, "--name", "wide", "--world", "grid",
                        "--template", "wide"], check=True, stdout=subprocess.DEVNULL)
        world = regions.Regions(folder)
        world.plant({"op": "meadow", "name": "Tufts", "slots": [1], "density": .5, "height": [.3, .6]})
        self.assertEqual(world.problems(), [])
        scene = folder / "scene.pxs"
        lines = scene.read_text().split("\n")
        for name, light, camera, quality in (("follow", 0, 1, "high"), ("night", 2, 1, "low"), ("behind", 1, 3, "balanced")):
            with self.subTest(name):
                settings = lines[3].split()
                settings[40], settings[26] = str(light), str(camera)
                if camera == 3:
                    settings[27:29] = ["22", "52"]
                scene.write_text("\n".join([*lines[:3], " ".join(settings), *lines[4:]]))
                steps = [step | ({"turn": i * 217 % 4096, "tilt": -100} if camera == 3 else {}) for i, step in enumerate(plan()["steps"])]
                (self.work / f"{name}.json").write_text(json.dumps({"steps": steps}))
                if name == "night":  # The fox carries a lamp, and its light falls on houses and ground of the world.
                    self.shining(scene, {43: 70}, [(self.ids(scene)[0], 0xffc060, 200, 300, 120, 0, 0, 30, 0, 90, 0)])
                self.same(folder, "--quality", quality, "--size", "1280x720", plan=f"{name}.json", frames="title,1,120,400,800,end")
                scene.write_text("\n".join(lines))

    def test_opengl_41(self):
        self.same(self.project("runner"), frames="title,120,240,360,end", PARALLAX_GL41="1")

    def test_light_and_exposure(self):
        text = (ROOT / "play/samples/climb.pxs").read_text().split("\n", 2)
        numbers = text[1].split()
        numbers[:3] = ["7", "9", "4"]  # exposure, sun and cloud cover, each in tenths
        self.same(self.project("climb", text="\n".join([text[0], " ".join(numbers), text[2]])), frames="title,60,300,end")

    def test_a_grid_project_without_a_game(self):
        folder = self.work / "graybox"
        (folder / "models").mkdir(parents=True)
        for name in ("lighthouse", "hero", "rowboat"):
            (folder / f"models/{name}.glb").write_bytes(self.models[name])
        manifest = {k: v for k, v in MANIFEST.items() if k != "play"}
        manifest |= {"model": "models/lighthouse.glb", "second": "models/hero.glb", "asset2": "models/rowboat.glb"}
        (folder / "parallax.json").write_text(json.dumps(manifest))
        (folder / "scene.pxs").write_text(
            "PARALLAX 4\n0 6 0 5" + " -1" * 16 + "\n0 0 6 0 0 1\n-3 -3 2 0 1 2\n3 -3 3 15 2 3\n5 2 2 90 1 4\n")
        pictures = []
        for program in (C_HOST, PLAYER):
            path = self.work / f"graybox-{program.name}.png"
            self.run_host(program, "--play-project", folder, "--capture", path, "--size", "1280x720")
            pictures.append(path.read_bytes())
            if keep := os.environ.get("PARALLAX_KEEP"):
                Path(keep).mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, keep)
        self.assertTrue(pictures[0] == pictures[1], "the pictures of the grid differ")

    def test_window_benchmark_needs_the_full_host(self):
        run = subprocess.run(
            [PLAYER, "--islands", "--replay", "--present"],
            timeout=60, capture_output=True, text=True,
            env=dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy"),
        )
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("--present requires bin/parallax", run.stderr)
        self.assertNotIn("Present interval |", run.stderr)

    def test_it_says_what_it_does_not_have(self):
        picture = self.work / "never.png"
        for args, words in ((("--project", self.project("minimal")), "no Studio"), (("--scene", "harbor"), "grid projects only")):
            with self.subTest(args[0]):
                run = subprocess.run([PLAYER, *args, "--capture", picture, "--size", "800x450"], capture_output=True, text=True,
                                     timeout=60, env=dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy"))
                self.assertIn(run.returncode, (1, 2, 3), run.stderr)
                self.assertIn(words, run.stderr)
                self.assertFalse(picture.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
