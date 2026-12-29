"""The finished games a new project can start from. Each one is created
the way the Hub does it, then played: a good player wins, a hasty one can lose
and nobody wins by doing nothing."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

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
            for game in (g for g in starter_games.GAMES if g != "wide"):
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
        """The pilot does not play in large worlds yet, so a plan walks from village to village."""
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

    def test_studio_and_px_offer_the_same_games(self):
        table = (ROOT / "graphics/welcome.h").read_text().split("starters[STARTERS]={", 1)[1].split("};", 1)[0]
        self.assertEqual(re.findall(r'\{"(\w+)"', table), list(starter_games.GAMES))
        import px
        self.assertEqual(px.GAMES[1:], tuple(starter_games.GAMES))
        import project_mcp
        self.assertEqual(project_mcp.GAME_TEMPLATES, px.GAMES)


if __name__ == "__main__":
    unittest.main()
