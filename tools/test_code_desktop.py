"""Own game code in Studio, in the desktop player and in an exported game.
The code runs in a second process, and the run is the one of bin/play."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_code
import test_play_flow as flow

ROOT = flow.ROOT
# Points for time. Pushing down with E goes wrong in one of three ways, by the direction.
CODE = """namespace game

@derive(bind.Pack)
pub struct Game { pub seconds:i32 = 0, pub list:Vec<f64> = [] }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    if w.every(60) {
        g.seconds+=1
        w.add_score(3)
        g.list.push(w.random())
    }
    if !keys.action { return }
    if keys.z>50 { g.seconds=g.list[999].to_i32() }
    if keys.x>50 { while g.seconds>=0 { g.seconds=(g.seconds+1)%5 } }
    if keys.x< -50 { g.seconds=down(g.seconds) }
}

priv fn down(n:i32) -> i32 { down(n+1)+down(n+2) }
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux SDL offscreen integration")
class CodeOnTheDesktop(unittest.TestCase):
    setUpClass = classmethod(flow.PlayFlow.setUpClass.__func__)
    play, saves = flow.PlayFlow.play, flow.PlayFlow.saves

    def setUp(self):
        flow.PlayFlow.setUp(self)
        patch = mock.patch.dict(os.environ, XDG_DATA_HOME=str(self.scratch / "data"))
        patch.start()
        self.addCleanup(patch.stop)
        self.cache = Path(os.environ.get("PX_CODE_CACHE") or self.scratch / "code")
        self.write(CODE)

    def write(self, text):
        (self.project / "game").mkdir(exist_ok=True)
        (self.project / "game/game.blood").write_text(text)

    def build(self):
        out = game_code.build(ROOT, self.project, self.cache)
        self.assertTrue(out["ok"], out["errors"])
        return out

    def tool(self, *args, code=0):
        done = subprocess.run([str(a) for a in args], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, code, done.stderr[-2000:])
        return done.stderr if code else json.loads(done.stdout)

    def film(self, *player, steps, code=0, frames="title,120,end"):
        out = self.scratch / "film"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir()
        plan = self.scratch / "plan.json"
        plan.write_text(json.dumps({"steps": steps}))
        return self.tool(*player, "--plan", plan, "--frames", frames, "--out", out, "--size", "800x450", "--seed", 4, code=code)

    def test_the_run_is_the_same_everywhere(self):
        built = self.build()
        steps = [{"ticks": 200, "x": 40, "z": 30}, {"ticks": 150, "x": -80}, {"ticks": 300, "x": 20, "z": -100}]
        plan = self.scratch / "steps.json"
        plan.write_text(json.dumps({"steps": steps}))
        self.tool(built["play"], "pack", self.project / "scene.pxs", self.project / "models/lookout.glb",
                  self.project / "models/rowboat.glb", "--out", self.scratch / "game.pxg")
        want = self.tool(built["play"], "replay", self.scratch / "game.pxg", plan, "--seed", 4)
        self.assertGreater(want["score"], 14)
        plain = self.tool(ROOT / "bin/play", "replay", self.scratch / "game.pxg", plan, "--seed", 4)
        self.assertNotEqual(plain["digest"], want["digest"])
        for host in ("parallax", "player"):
            with self.subTest(host):
                got = self.film(ROOT / "bin" / host, "--game-replay", self.project, steps=steps)
                self.assertEqual([got[k] for k in ("status", "ticks", "score", "digest")],
                                 [want[k] for k in ("status", "ticks", "score", "digest")])
        out = self.scratch / "export"
        done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/player.py"), str(self.project), "--out", str(out)],
                              env=self.env, capture_output=True, text=True, timeout=180)
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        self.addCleanup(shutil.rmtree, out)
        # The export has the program and not the source, and it needs nothing of this computer.
        self.assertEqual((out / "bin/code").read_bytes(), Path(built["play"]).read_bytes())
        self.assertEqual([p for p in out.rglob("*") if p.name == "game" or p.suffix == ".blood"], [])
        shutil.rmtree(self.scratch / "data")
        game = next(p for p in (out / "bin").iterdir() if p.name not in ("code", "player.px"))
        got = self.film(game, "--game-replay", steps=steps)
        self.assertEqual((got["ticks"], got["digest"]), (want["ticks"], want["digest"]))

    def test_a_player_goes_on_after_a_save_and_after_a_mistake(self):
        self.build()
        self.play("--play-project", "wait 3\nexpect menu 1\nkey Return\nwait 100\nexpect score 9 12\nquit\nwait 3\n")
        self.assertEqual(self.saves()[0].stat().st_size, 40 + 41512 + 16 + 65536)
        self.play("--play-project", "wait 3\nexpect saved 1\nkey Return\nwait 2\nexpect menu 0\nexpect score 9 12\nwait 60\nexpect score 15 18\n"
                  "key R\nwait 40\nexpect score 3\nquit\nwait 3\n")
        self.play("--play-project", "wait 3\nexpect saved 1\nkey Down\nwait 1\nkey Return\nwait 40\nexpect menu 0\nexpect score 3\nquit\nwait 3\n")
        for key, words in (("S", "is not there"), ("D", "took too long"), ("A", "calls itself")):
            with self.subTest(words):
                log = self.play("--play-project", f"wait 3\nkey Down\nwait 1\nkey Return\nwait 40\ndown {key}\nwait 3\ndown E\nwait 60\n"
                                f"expect menu 1\nup E\nup {key}\nwait 2\nkey Return\nwait 40\nexpect menu 0\nquit\nwait 3\n")
                self.assertRegex(log, r"The game stopped at tick \d+\. .*" + words)
        self.assertEqual(self.left_over(), [])

    def test_studio_keeps_running_when_the_code_stops(self):
        script = "wait 5\nkey F5\nwait 3\nexpect playing "
        log = self.play("--project", script + "0\nquit\nwait 3\n")
        self.assertIn("not built on this computer yet", log)
        self.build()
        log = self.play("--project", script + "1\nwait 80\nexpect score 6 12\ndown S\nwait 3\ndown E\nwait 60\nexpect playing 0\nup E\nup S\nwait 3\n"
                        "key F5\nwait 60\nexpect playing 1\nexpect score 3 9\nclick 202\nwait 3\nexpect playing 0\nquit\nwait 3\n")
        self.assertIn("The code asked for a part of a list or text that is not there.", log)
        self.assertEqual(self.left_over(), [])
        # One more byte in the code, or a program that somebody replaced: not without a new build.
        self.write(CODE + "\n")
        self.assertIn("has changed since", self.play("--project", script + "0\nquit\nwait 3\n"))
        self.write(CODE)
        note, = (self.scratch / "data/Parallax/Games/code").iterdir()
        good = note.read_text()
        other = self.scratch / "other"
        shutil.copyfile(ROOT / "bin/play", other)
        other.chmod(0o755)
        for bad in (good.replace(good.splitlines()[1], str(other)), "", good * 2):
            note.write_text(bad)
            self.assertIn("not built on this computer yet", self.play("--project", script + "0\nquit\nwait 3\n"))
        note.write_text(good)
        self.play("--project", script + "1\nquit\nwait 3\n")

    def test_refusals_of_the_tools(self):
        steps = [{"ticks": 100}, {"ticks": 9, "z": 90, "action": True}]
        why = self.film(ROOT / "bin/parallax", "--game-replay", self.project, steps=steps, code=3)
        self.assertIn("not built on this computer yet", why)
        done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/player.py"), str(self.project)], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("was not built on this computer yet", done.stderr)
        self.build()
        why = self.film(ROOT / "bin/parallax", "--game-replay", self.project, steps=steps, code=3)
        self.assertRegex(why, r"stopped the game after tick 1\d\d\. .*is not there")
        flow.PlayFlow.three_levels(self)
        done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/player.py"), str(self.project)], env=self.env, capture_output=True, text=True)
        self.assertIn("one level so far", done.stderr)
        self.assertIn("one level so far", self.play("--project", "wait 5\nkey F5\nwait 3\nexpect playing 0\nquit\nwait 3\n"))

    manifest = flow.PlayFlow.manifest

    def left_over(self):
        """Programs of own code that nobody ended."""
        found = []
        for path in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                words = path.read_bytes().split(b"\0")
            except OSError:
                continue
            if b"serve" in words and str(self.scratch).encode() in words[0]:
                found.append(words)
        return found


if __name__ == "__main__":
    unittest.main()
