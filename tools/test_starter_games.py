"""The finished games a new project can start from. Each one is created
the way the Hub does it, then played: a good player wins, a hasty one can lose
and nobody wins by doing nothing."""
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import starter_games  # noqa: E402

PLAY = ROOT / "bin/play"


def run(*command):
    done = subprocess.run([str(c) for c in command], cwd=ROOT, capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise AssertionError(done.stdout + done.stderr)
    return done.stdout


class StarterGames(unittest.TestCase):
    def test_each_game_opens_and_is_worth_playing(self):
        with tempfile.TemporaryDirectory() as tmp:
            for game in (g for g in starter_games.GAMES if g not in starter_games.LANDS):
                with self.subTest(game=game):
                    root = Path(tmp) / f"My_{game}"
                    run(sys.executable, "-I", "-B", "tools/px.py", "new", root, "--template", game, "--world", "grid")
                    doc = json.loads((root / "parallax.json").read_text())
                    self.assertEqual((doc["play"], doc["world"]), ("game", "grid"))
                    models = [root / doc[key] for key in ["model", "second", *(f"asset{i}" for i in range(2, 24))] if key in doc]
                    scene = root / "scene.pxs"
                    self.assertIn(f"\n0 My~{game}\n", scene.read_text())
                    self.assertEqual(json.loads(run(PLAY, "check", scene, *models)), {"ok": True, "issues": [], "warnings": []})
                    run(PLAY, "pack", scene, *models, "--out", root / "game.bin")

                    def play(style, seeds):
                        return json.loads(run(PLAY, "pilot", root / "game.bin", "--style", style, "--seeds", seeds))
                    good = play("careful", 5)
                    self.assertGreaterEqual(good["won"], 4, good)
                    self.assertEqual(good["warnings"], [])
                    self.assertLess(play("reckless", 5)["won"], 5, "nothing in this game can go wrong")
                    for style in ("idle", "stand"):
                        self.assertEqual(play(style, 1)["won"], 0, style)

    def test_the_large_world_can_be_won_along_its_road(self):
        """A plan walks from village to village, and the test player finds its own way there."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Wide"
            run(sys.executable, "-I", "-B", "tools/px.py", "new", root, "--template", "wide", "--world", "grid")
            doc, scene, world = json.loads((root / "parallax.json").read_text()), root / "scene.pxs", ("--world", f"1={root / 'scene.world'}")
            models = [root / doc[key] for key in ["model", "second", *(f"asset{i}" for i in range(2, 24))] if key in doc]
            self.assertEqual(json.loads(run(PLAY, "check", scene, *models, *world)), {"ok": True, "issues": [], "warnings": []})
            run(PLAY, "pack", scene, *models, *world, "--out", root / "game.bin")

            def play(plan):
                (root / "plan.json").write_text(json.dumps(plan))
                return json.loads(run(PLAY, "replay", root / "game.bin", root / "plan.json", *world))
            won = play(starter_games.walk(play=play))
            self.assertEqual(won["status"], "won")
            self.assertGreater(won["ticks"], 45 * 120)
            self.assertGreater(won["damage_taken"], 0, "the slimes on the road touch nobody who walks through them")
            self.assertEqual(play({"steps": [{"ticks": 7200}]})["status"], "playing")
            for style, wins in (("careful", 3), ("reckless", 3), ("idle", 0)):
                tried = json.loads(run(PLAY, "pilot", root / "game.bin", "--style", style, "--seeds", 3, *world))
                self.assertEqual((tried["won"], tried["of"]), (wins, 3), tried)

    def test_the_valley_is_a_whole_game(self):
        """Hills, brook, meadows, light and sound beds together, won by every hand and by nobody who stands still."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Beacon_Valley"
            run(sys.executable, "-I", "-B", "tools/px.py", "new", root, "--template", "valley", "--world", "grid")
            doc, scene, world = json.loads((root / "parallax.json").read_text()), root / "scene.pxs", ("--world", f"1={root / 'scene.world'}")
            models = [root / doc[key] for key in ["model", "second", *(f"asset{i}" for i in range(2, 24))] if key in doc]
            self.assertEqual(json.loads(run(PLAY, "check", scene, *models, *world)), {"ok": True, "issues": [], "warnings": []})
            run(PLAY, "pack", scene, *models, *world, "--out", root / "game.bin")
            self.assertEqual(json.loads(run(sys.executable, "-I", "-B", "tools/regions.py", "check", root))["problems"], [])
            land = json.loads(run(sys.executable, "-I", "-B", "tools/regions.py", "info", root))
            self.assertEqual({m["name"] for m in land["meadows"]}, {"Grass", "Flowers", "Woodland"})
            text = scene.read_text()
            for system in ("crowd", "water", "beds", "atmosphere", "room"):
                self.assertIn(f"\n@{system} ", text)
            for style in ("expert", "careful", "reckless"):
                for seed in (1, 2):
                    tried = json.loads(run(PLAY, "pilot", root / "game.bin", "--style", style, "--seed", seed, *world))
                    self.assertEqual((tried["status"], tried["collected"]), ("won", 6), (style, seed, tried))
                    # Someone who takes every risk also takes the shortest way.
                    self.assertGreater(tried["ticks"], (60 if style == "reckless" else 100) * 120)
            self.assertEqual(json.loads(run(PLAY, "pilot", root / "game.bin", "--style", "idle", *world))["status"], "playing")

    def test_plants_are_leaves_with_holes(self):
        import greenery
        import model_kit
        for make, holes in ((greenery.tree, 1), (greenery.fir, 1), (greenery.bush, 1), (greenery.hedge, 1), (greenery.fern, 1),
                            (greenery.grass, 0), (greenery.flower, 0), (greenery.reed, 0), (greenery.rock, 0), (greenery.menhir, 0)):
            with self.subTest(plant=make.__name__):
                raw = make()
                self.assertEqual(raw, make())
                doc = json.loads(raw[20:20 + int.from_bytes(raw[12:16], "little")])
                self.assertEqual(sum(m.get("alphaMode") == "MASK" for m in doc["materials"]), holes)
                self.assertLess(sum(doc["accessors"][p["indices"]]["count"] for p in doc["meshes"][0]["primitives"]) // 3, 4000)
                self.assertGreater(model_kit.placement(greenery.tall(raw))["scale"], 10)
                self.assertLess(len(raw), 200_000)

    def test_studio_and_px_offer_the_same_games(self):
        table = (ROOT / "graphics/welcome.h").read_text().split("starters[STARTERS]={", 1)[1].split("};", 1)[0]
        self.assertEqual(re.findall(r'\{"(\w+)"', table), list(starter_games.GAMES))
        import px
        self.assertEqual(px.GAMES[1:], tuple(starter_games.GAMES))
        import project_mcp
        self.assertEqual(project_mcp.GAME_TEMPLATES, px.GAMES)

    def test_every_game_has_its_picture_in_the_hub(self):
        # render_starters.py writes the games in their order. One that is missing moves all others and leaves the end black.
        raw = (ROOT / "shaders/starters.png").read_bytes()
        self.assertEqual(struct.unpack(">II", raw[16:24]), (1280, 1080))
        at, packed = 8, b""
        while at < len(raw):
            size, kind = struct.unpack(">I4s", raw[at:at + 8])
            packed += raw[at + 8:at + 8 + size] * (kind == b"IDAT")
            at += size + 12
        lines, wide = zlib.decompress(packed), 1280 * 3 + 1
        self.assertEqual({lines[y * wide] for y in range(1080)}, {1})
        for i, game in enumerate(starter_games.GAMES):
            part = b"".join(lines[y * wide + 1 + i % 2 * 1920:][:1920] for y in range(i // 2 * 360, i // 2 * 360 + 360))
            # Each byte is the step from its left neighbour, so an empty picture is nearly all zeros.
            self.assertLess(part.count(0), len(part) * 9 // 10, game)


if __name__ == "__main__":
    unittest.main()
