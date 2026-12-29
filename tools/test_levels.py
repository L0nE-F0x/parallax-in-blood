"""Several levels in one game, played by bin/play: PLAY.md section 14."""
import json
import os
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import model_kit  # noqa: E402

PLAY = ROOT / "bin/play"
SAMPLES = ROOT / "play/samples"
SAVE = 41696
# The shapes the sample scenes were made for, in slot order.
SHAPES = {"cube": (1, 1, 1), "body": (.5, 1, .4), "slab": (4, 1, 4), "gem": (.7, 1, .7)}


def write_models(folder):
    out = []
    for name, size in SHAPES.items():
        raw, _ = model_kit.package(name, [{"shape": "box", "size": list(size), "at": [0, .5, 0]}])
        path = Path(folder) / f"{name}.glb"
        path.write_bytes(raw)
        out.append(path)
    return out


class Levels(unittest.TestCase):
    NAMES = ("climb.pxs", "rich.pxs", "waves.pxs")

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.dir = Path(cls.temp.name)
        cls.models = write_models(cls.dir)
        cls.scenes = [SAMPLES / n for n in cls.NAMES]
        cls.play("pack", *cls.scenes, *cls.models, "--out", "game.pxg")
        cls.whole = cls.play("pilot", "game.pxg", "--plan-out", "plan.json")

    @classmethod
    def raw(cls, *args):
        return subprocess.run([str(PLAY), *map(str, args)], cwd=cls.dir, capture_output=True, text=True, timeout=120)

    @classmethod
    def play(cls, *args):
        done = cls.raw(*args)
        if done.returncode:
            raise AssertionError(f"play {args[0]}: {done.stderr}")
        return json.loads(done.stdout)

    def refused(self, *args):
        done = self.raw(*args)
        self.assertEqual((done.returncode, done.stdout), (2, ""), done.stdout[:200])
        return done.stderr

    def test_the_payload_holds_each_level_unchanged(self):
        whole = (self.dir / "game.pxg").read_bytes()
        parts = []
        for n in self.scenes:
            self.play("pack", n, *self.models, "--out", "one.pxg")
            parts.append((self.dir / "one.pxg").read_bytes())
        self.assertEqual(whole, struct.pack("<6I", 0x314C5850, 1, 3, *map(len, parts)) + b"".join(parts))
        self.assertTrue(parts[0].startswith(b"PXG1") and whole.startswith(b"PXL1"))

    def test_a_run_goes_through_all_levels_and_a_replay_repeats_it(self):
        run = self.whole
        self.assertEqual((run["status"], run["level"], run["level_count"]), ("won", 3, 3))
        rows = run["levels"]
        self.assertEqual([r["level"] for r in rows], [1, 2, 3])
        self.assertEqual((run["ticks"], run["score"]), (sum(r["ticks"] for r in rows), sum(r["score"] for r in rows)))
        self.assertTrue(all(r["score"] > 0 for r in rows))
        self.assertEqual([run[k] for k in ("digest", "health", "lives")], [rows[2][k] for k in ("digest", "health", "lives")])
        # rich.pxs has 2 lives of its own. The 1 of the level before counts.
        self.assertEqual([r["lives"] for r in rows], [1, 1, 1])
        self.play("pack", self.scenes[1], *self.models, "--out", "one.pxg")
        self.assertEqual(self.play("pilot", "one.pxg")["lives"], 2)
        # Level 1 is the game it is without the others.
        self.play("pack", self.scenes[0], *self.models, "--out", "one.pxg")
        self.assertEqual(self.play("pilot", "one.pxg"), {k: v for k, v in rows[0].items() if k != "level"})
        again = self.play("replay", "game.pxg", "plan.json")
        self.assertEqual({k: v for k, v in again.items() if k != "levels"}, {k: v for k, v in run.items() if k != "levels"})
        self.assertEqual([r["digest"] for r in again["levels"]], [r["digest"] for r in rows])

    def test_a_save_in_any_level_goes_on_to_the_same_end(self):
        last = self.whole["levels"][0]["ticks"]
        for at, first in (("1-0", 1), ("1-300", 1), (f"1-{last}", 1), ("2-0", 2), ("2-600", 2), ("3-0", 3), ("3-900", 3)):
            with self.subTest(at):
                self.play("replay", "game.pxg", "plan.json", "--save-at", at, "--state", "at.sav")
                self.assertEqual((self.dir / "at.sav").stat().st_size, SAVE)
                back = self.play("replay", "game.pxg", "plan.json", "--resume", "at.sav")
                self.assertEqual([r["level"] for r in back["levels"]], list(range(first, 4)))
                self.assertEqual({k: v for k, v in back.items() if k != "levels"},
                                 {k: v for k, v in self.whole.items() if k != "levels"})

    def test_the_test_player_can_start_at_a_later_level(self):
        plan = json.loads((self.dir / "plan.json").read_text())
        # A plan for two of three levels waits at the start of the third.
        (self.dir / "two.json").write_text(json.dumps({"levels": plan["levels"][:2]}))
        two = self.play("replay", "game.pxg", "two.json", "--save-at", "3-0", "--state", "three.sav")
        self.assertEqual((two["status"], two["level"], two["levels"][2]["ticks"]), ("playing", 3, 0))
        alone = self.play("pilot", "game.pxg", "--resume", "three.sav")
        self.assertEqual(alone["levels"], self.whole["levels"][2:])
        self.assertEqual((alone["score"], alone["ticks"]), (self.whole["score"], self.whole["ticks"]))
        self.assertIn("without --resume", self.refused("pilot", "game.pxg", "--resume", "three.sav", "--plan-out", "no.json"))
        many = self.play("pilot", "game.pxg", "--resume", "three.sav", "--style", "careful", "--seeds", 3)
        self.assertEqual([(r["level"], r["reached"]) for r in many["levels"]], [(1, 0), (2, 0), (3, 3)])
        self.assertEqual(many["different"], 3)

    def test_a_lost_level_ends_the_run_there(self):
        # Standing still loses this one after some seconds.
        self.play("pack", self.scenes[2], self.scenes[0], *self.models, "--out", "lost.pxg")
        idle = self.play("pilot", "lost.pxg", "--style", "idle")
        self.assertEqual((idle["status"], idle["level"], len(idle["levels"])), ("lost", 1, 1))
        (self.dir / "still.json").write_text(json.dumps({"levels": [{"steps": [{"ticks": 9000}]}] * 2}))
        still = self.play("replay", "lost.pxg", "still.json")
        self.assertEqual((still["status"], still["level"], still["digest"]), ("lost", 1, idle["digest"]))
        many = self.play("pilot", "game.pxg", "--style", "random", "--seeds", 3, "--ticks", 1200)
        self.assertEqual((many["won"], many["of"], many["level_count"]), (0, 3, 3))
        self.assertTrue(all(r["level"] <= 2 for r in many["runs"]))

    def test_the_time_limit_is_for_each_level(self):
        rows = [r["ticks"] for r in self.whole["levels"]]
        most = max(rows) + 1
        self.assertGreater(sum(rows), most)
        self.assertEqual(self.play("pilot", "game.pxg", "--ticks", most)["status"], "won")
        short = self.play("pilot", "game.pxg", "--ticks", rows[1] - 1)
        self.assertEqual((short["status"], short["level"], short["levels"][1]["reason"]), ("playing", 2, "timeout"))

    def test_twelve_heavy_levels_and_eight_seeds_stay_bounded_and_say_what_was_left_out(self):
        self.play("pack", *[self.scenes[2]] * 12, *self.models, "--out", "heavy.pxg")
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        many = self.play("pilot", "heavy.pxg", "--style", "careful", "--seeds", 8)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        # 10 s on an idle desktop computer. Processor time, and room for a slower one.
        self.assertLess(after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime, 30)
        # The most of any program so far. With graphics that is the desktop player, which ran before.
        self.assertLess(after.ru_maxrss, max(200 * 1024, before.ru_maxrss + 1))
        rows, levels = many["runs"], many["levels"]
        self.assertTrue(1 <= many["of"] < 8 and len(rows) == many["of"], many["of"])
        self.assertEqual([w["code"] for w in many["warnings"]], ["stopped_early"])
        self.assertIn(f"--seed {many['of'] + 1}.", many["warnings"][0]["message"])
        self.assertEqual(levels[0]["reached"], many["of"])
        for row in levels:
            self.assertEqual("not_played" in [w["code"] for w in row["warnings"]], row["reached"] == 0, row)
        # A run on its own names the levels nobody saw.
        one = self.play("pilot", "heavy.pxg", "--style", "idle")
        self.assertEqual((one["status"], one["level"], one["not_played"]), ("lost", 1, list(range(2, 13))))
        self.assertNotIn("not_played", self.whole)

    def test_status_and_min_score_are_about_the_run(self):
        plan = json.loads((self.dir / "plan.json").read_text())
        for score, met in ((self.whole["score"], True), (self.whole["score"] + 1, False)):
            (self.dir / "aim.json").write_text(json.dumps({**plan, "status": "won", "min_score": score}))
            self.assertIs(self.play("replay", "game.pxg", "aim.json")["as_planned"], met)
        (self.dir / "aim.json").write_text(json.dumps({"levels": plan["levels"][:2], "status": "won"}))
        self.assertIs(self.play("replay", "game.pxg", "aim.json")["as_planned"], False)

    def test_wrong_plans_moments_and_saves_are_refused_with_a_reason(self):
        one = {"steps": [{"ticks": 5}]}
        for plan, word in ((one, "list named levels"), ({"levels": []}, "0 levels"), ({"levels": [one] * 4}, "4 levels"),
                           ({"levels": [one, {"steps": [{"ticks": 0}]}]}, "Level 2: Step 0"),
                           ({"levels": [{"steps": [], "name": "x"}]}, "unknown field name"), ({"levels": [[]]}, "Level 1"),
                           ({"levels": [{"steps": [{"ticks": 72000}, {"ticks": 1}]}]}, "Level 1: A plan holds at most 72000")):
            with self.subTest(word):
                (self.dir / "bad.json").write_text(json.dumps(plan))
                self.assertIn(word, self.refused("replay", "game.pxg", "bad.json"))
        self.play("pack", self.scenes[0], *self.models, "--out", "one.pxg")
        self.assertIn("has one level", self.refused("replay", "one.pxg", "plan.json"))
        for at in ("600", "0-5", "4-1", "2-", "2-x", "2-72001"):
            self.assertIn("such as 2-600", self.refused("replay", "game.pxg", "plan.json", "--save-at", at, "--state", "no.sav"))
        self.assertIn("did not reach 1-9000", self.refused("replay", "game.pxg", "plan.json", "--save-at", "1-9000", "--state", "no.sav"))
        self.assertFalse((self.dir / "no.sav").exists())
        self.play("replay", "game.pxg", "plan.json", "--save-at", "2-60", "--state", "two.sav")
        save = bytearray((self.dir / "two.sav").read_bytes())
        save[40] = 3
        (self.dir / "bent.sav").write_bytes(save)
        self.assertIn("damaged", self.refused("replay", "game.pxg", "plan.json", "--resume", "bent.sav"))
        # The same levels in another order are another game.
        self.play("pack", *self.scenes[::-1], *self.models, "--out", "other.pxg")
        self.assertIn("another game", self.refused("pilot", "other.pxg", "--resume", "two.sav"))

    def test_check_reports_each_level_and_their_order(self):
        report = self.play("check", *self.scenes, *self.models)
        self.assertEqual((report["ok"], len(report["levels"]), report["issues"]), (True, 3, []))
        self.assertEqual([(w["code"], w["level"]) for w in report["warnings"]], [("lives_ignored", 2)])
        # Each row is what check says about that scene alone.
        self.assertEqual(report["levels"], [self.play("check", s, *self.models) for s in self.scenes])
        bad = self.play("check", self.scenes[0], SAMPLES / "bad-no-goal.pxs", *self.models)
        self.assertEqual((bad["ok"], bad["levels"][0]["ok"], bad["levels"][1]["ok"]), (False, True, False))
        self.assertIn("nothing was written", self.refused("pack", self.scenes[0], SAMPLES / "bad-format-magic.pxs", *self.models, "--out", "no.pxg"))
        self.assertFalse((self.dir / "no.pxg").exists())
        self.assertIn("at most 12", self.refused("check", *[self.scenes[0]] * 13, *self.models))
        self.assertEqual(len(self.play("check", *[self.scenes[0]] * 12, *self.models)["levels"]), 12)

    def variant(self, name, rules=(), foe=False, bolt=False, **settings):
        """minimal.pxs with other settings and with start rules (action, value). foe: win by defeating
        an enemy. bolt: a shot template and a time limit instead of the hazard."""
        lines = (SAMPLES / "minimal.pxs").read_text().splitlines()
        row = lines[3].split()
        places = {"attack": 8, "shot": 9, "time_limit": 17, "win": 19}
        for key, value in {**({"win": 4} if foe else {}), **({"time_limit": 600} if bolt else {}), **settings}.items():
            row[places[key]] = str(value)
        lines[2], lines[3] = f"3 3 {len(rules)} 0", " ".join(row)
        if foe:
            lines[9] = "3 5 1 0 0 0 40 90 0 10 2 0 100 0 -1"
        if bolt:
            lines[9] = "3 16 0 0 0 0 0 0 0 0 0 16 40 5 -1"
        path = self.dir / f"{name}.pxs"
        path.write_text("\n".join(lines + [f"1 0 0 {a} 0 {v} 0" for a, v in rules]) + "\n")
        return path

    def test_what_an_earlier_level_gives_is_no_fault_of_a_later_one(self):
        def codes(*scenes):
            report = self.play("check", *scenes, *self.models)
            return report["ok"], [[[i["code"] for i in r[k]] for k in ("issues", "warnings")] for r in report["levels"]], \
                [(w["code"], w["level"]) for w in report["warnings"]]
        plain, sword = self.variant("plain"), self.variant("sword", rules=[(23, 3)])
        foes = self.variant("foes", foe=True)
        self.assertEqual(codes(plain, foes), (False, [[[], []], [["no_attack"], []]], []))
        self.assertEqual(codes(sword, foes), (True, [[[], []], [[], ["no_attack"]]], []))
        self.assertEqual(codes(sword, plain, foes)[1][2], [[], ["no_attack"]], "it holds beyond the next level")
        # What comes later does not help an earlier level, and the first has nobody before it.
        self.assertEqual(codes(foes, sword), (False, [[["no_attack"], []], [[], []]], []))
        # A gift that does not solve it: a longer range is no attack.
        ranged = self.variant("ranged", rules=[(25, 300)])
        self.assertEqual(codes(ranged, foes), (False, [[[], ["no_effect"]], [["no_attack"], []]], []))
        # A number of no use here counts when a later level can use it.
        shooter = self.variant("shooter", bolt=True, attack=2, shot=3)
        self.assertEqual(codes(ranged, plain, shooter)[1][0], [[], []])
        self.assertEqual(codes(shooter, ranged)[1][1], [[], ["no_effect"]])
        # Learned to shoot, and then there is nothing to shoot.
        learns = self.variant("learns", bolt=True, shot=3, rules=[(23, 2)])
        self.assertEqual(codes(learns, shooter)[2], [])
        self.assertEqual(codes(learns, shooter, plain)[2], [("no_shot", 3)])


@unittest.skipUnless(os.environ.get("PARALLAX_MCP_GL_TEST") and (ROOT / "bin/parallax").is_file(), "Needs bin/parallax and an OpenGL display")
class Desktop(unittest.TestCase):
    """The same run through three levels in the desktop player and in its export."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.dir = Path(cls.temp.name).resolve()
        cls.project = cls.dir / "three"
        (cls.project / "models").mkdir(parents=True)
        (cls.project / "levels").mkdir()
        cls.models = write_models(cls.project / "models")
        scenes = {"scene.pxs": "climb.pxs", "levels/two.pxs": "rich.pxs", "levels/three.pxs": "waves.pxs"}
        for path, sample in scenes.items():
            shutil.copyfile(SAMPLES / sample, cls.project / path)
        slots = dict(zip(("model", "second", "asset2", "asset3"), (f"models/{p.name}" for p in cls.models)))
        cls.manifest = {"schema": 1, "project": "Three", "engine_version": "0.1.0", "blood_toolchain": "0.0.24", "scene": "scene.pxs", **slots,
                        "world": "grid", "play": "game", "levels": [{"scene": s, "name": f"Level {n}"} for n, s in zip("ABC", scenes)]}
        cls.write(cls.manifest)
        cls.env = dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy")
        cls.run_ok(PLAY, "pack", *[cls.project / s for s in scenes], *cls.models, "--out", cls.dir / "game.pxg")
        cls.run_ok(PLAY, "pilot", cls.dir / "game.pxg", "--seed", 4, "--plan-out", cls.dir / "plan.json")
        cls.want = cls.run_ok(PLAY, "replay", cls.dir / "game.pxg", cls.dir / "plan.json", "--seed", 4, "--trace", 100)

    @classmethod
    def write(cls, manifest):
        (cls.project / "parallax.json").write_text(json.dumps(manifest))

    @classmethod
    def raw(cls, *args):
        return subprocess.run([str(a) for a in args], cwd=ROOT, env=cls.env, capture_output=True, text=True, timeout=180)

    @classmethod
    def run_ok(cls, *args):
        done = cls.raw(*args)
        if done.returncode:
            raise AssertionError(f"{args[1]}: {done.stderr[-800:]}")
        return json.loads(done.stdout)

    def frames(self, moments, *player):
        out = Path(tempfile.mkdtemp(dir=self.dir))
        player = player or (ROOT / "bin/parallax", "--game-replay", self.project)
        return out, (*player, "--plan", self.dir / "plan.json", "--frames", moments, "--out", out, "--size", "800x450", "--seed", 4)

    def same_run(self, got):
        self.assertEqual([got[k] for k in ("status", "level", "ticks", "score", "digest")],
                         [self.want[k] for k in ("status", "level", "ticks", "score", "digest")])
        self.assertEqual([[r[k] for k in ("level", "status", "ticks", "score", "digest")] for r in got["levels"]],
                         [[r[k] for k in ("level", "status", "ticks", "score", "digest")] for r in self.want["levels"]])

    def test_moments_show_the_states_of_bin_play(self):
        out, call = self.frames("title,1-100,1-card,2-0,2-600,2-99999,3-400,end")
        got = self.run_ok(*call)
        self.same_run(got)
        trace = {(r["level"], t["tick"]): t["digest"] for r in self.want["levels"] for t in r["trace"]}
        rows = {f["at"]: f for f in got["frames"]}
        for at, level, tick in (("title", 1, 0), ("1-100", 1, 100), ("2-0", 2, 0), ("2-600", 2, 600), ("3-400", 3, 400)):
            self.assertEqual((rows[at]["level"], rows[at]["tick"], rows[at]["digest"]), (level, tick, trace[level, tick]), at)
        for at, level in (("1-card", 1), ("2-99999", 2), ("end", 3)):
            self.assertEqual((rows[at]["digest"], rows[at]["status"]), (self.want["levels"][level - 1]["digest"], "won"), at)
        self.assertEqual(rows["2-0"]["score"], self.want["levels"][0]["score"], "score is the total")
        self.assertEqual(sorted(p.name for p in out.iterdir()), sorted(f["file"] for f in got["frames"]))
        self.assertNotEqual((out / "1-card.png").read_bytes(), (out / "2-0.png").read_bytes())

    def test_moments_that_do_not_exist_are_refused_without_a_picture(self):
        for moment, why in (("3-card", "Use end"), ("600", "such as 2-600"), ("4-1", "such as 2-600")):
            out, call = self.frames(moment)
            done = self.raw(*call)
            self.assertEqual((done.returncode, list(out.iterdir())), (2, []))
            self.assertIn(why, done.stderr)

    def test_the_export_holds_every_level_and_plays_the_same(self):
        out = self.dir / "export"
        built = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/player.py"), str(self.project), "--out", str(out)],
                               env=self.env, capture_output=True, text=True, timeout=180)
        self.assertEqual(built.returncode, 0, built.stderr[-800:])
        self.assertEqual(json.loads((out / "project/parallax.json").read_text())["levels"], self.manifest["levels"])
        self.assertIn("R restarts the level", (out / "PLAY.txt").read_text())
        self.same_run(self.run_ok(*self.frames("2-600", next(p for p in (out / "bin").iterdir() if p.suffix != ".px"), "--game-replay")[1]))

    def pages(self):
        """planned.html plays the recorded run, live.html is the game as it is exported."""
        import project_mcp
        import web_export
        plan = json.loads((self.dir / "plan.json").read_text())
        for name, replay in (("planned", {"seed": 4, "levels": plan["levels"]}), ("live", None)):
            web_export.build_game(ROOT, project_mcp.Project(self.project), self.dir / "game.pxg", self.dir / f"{name}.html", replay=replay)

    @unittest.skipUnless(os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT"), "Needs Chrome and Playwright")
    def test_chrome_plays_the_same_run_and_goes_on_from_the_same_save(self):
        self.pages()
        replay = PLAY, "replay", self.dir / "game.pxg"
        self.run_ok(*replay, self.dir / "plan.json", "--seed", 4, "--save-at", "2-500", "--state", self.dir / "native.sav")
        shots = os.environ.get("PX_PLAY_SHOTS") or self.dir
        got = self.run_ok("node", ROOT / "tools/levels_chrome.cjs", self.dir / "planned.html", self.dir / "live.html",
                          self.dir / "native.sav", "1-100,1-card,2-500,3-400,end", shots)
        self.assertEqual(got["faults"], [])
        self.assertIn("evel 2 of 3", got["offer"])
        trace = {(r["level"], t["tick"]): t["digest"] for r in self.want["levels"] for t in r["trace"]}
        rows = {r["at"]: r for r in got["rows"]}
        for at, level, tick in (("1-100", 1, 100), ("2-500", 2, 500), ("3-400", 3, 400)):
            self.assertEqual((rows[at]["level"], rows[at]["tick"], rows[at]["digest"]), (level, tick, trace[level, tick]), at)
        self.assertEqual(rows["1-card"]["digest"], self.want["levels"][0]["digest"])
        self.assertEqual([rows["end"][k] for k in ("status", "level", "score", "digest")], [self.want[k] for k in ("status", "level", "score", "digest")])
        # What Chrome saved after it went on is, byte for byte, what bin/play saves there.
        chrome = (Path(shots) / "chrome.sav").read_bytes()
        tick = int.from_bytes(chrome[184:188], "little")
        self.assertGreater(tick, 500)
        idle = self.dir / "idle.json"
        idle.write_text(json.dumps({"levels": [{"steps": []}, {"steps": [{"ticks": tick}]}]}))
        self.run_ok(*replay, idle, "--resume", self.dir / "native.sav", "--save-at", f"2-{tick}", "--state", self.dir / "again.sav")
        self.assertEqual((self.dir / "again.sav").read_bytes(), chrome)

    def test_a_level_that_cannot_run_is_named(self):
        self.addCleanup(self.write, self.manifest)
        levels = self.manifest["levels"]
        for broken, why in (([levels[0], {"scene": "levels/none.pxs", "name": "B"}], "Level 2: levels/none.pxs is missing"),
                            ([levels[0]], "2 to 12 entries"), ([levels[1], levels[0]], "Level 1 must be the scene of the project")):
            self.write({**self.manifest, "levels": broken})
            done = self.raw(ROOT / "bin/parallax", "--game-report", self.project)
            self.assertEqual(done.returncode, 3)
            self.assertIn(why, done.stderr)


if __name__ == "__main__":
    unittest.main()
