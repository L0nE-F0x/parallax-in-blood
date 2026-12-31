"""Own game code in the browser player: from project_code to what a player sees in Chrome.

Needs bin/play, Blood, clang, wasm-ld, Chrome and Playwright. The build takes a while."""
import base64
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_code_tools
import test_game_mcp
import test_web_replay_audio

SDK = Path(__file__).resolve().parents[1]
# Normal play and a late failure on two inputs the export gate never tries.
CODE = test_code_tools.BONUS.replace("points(g.seconds)", "if g.seconds<=3 { 5 } else { 0 }").rstrip()[:-1] + """    if w.tick()>120 && keys.x < -60 && keys.z>60 { w.add_score([5i32,5][g.seconds.to_u64()+2]) }
    if w.tick()>600 && keys.action && keys.x>60 && keys.z>60 {
        while g.seconds<99 { g.seconds=(g.seconds+1)%7 }
    }
}
"""


@unittest.skipUnless(os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT"), "Needs Chrome and Playwright")
class InThePage(unittest.TestCase):
    # The same projects and the same tools as in test_code_tools.py.
    setUpClass, tearDownClass = (classmethod(getattr(test_code_tools.CodeTests, name).__func__) for name in ("setUpClass", "tearDownClass"))
    setUp, said, called, write = (getattr(test_code_tools.CodeTests, name) for name in ("setUp", "said", "called", "write"))

    listen = test_web_replay_audio.Playback.listen

    @unittest.skipUnless(test_web_replay_audio.READY, "Build bin/play and bin/parallax")
    def test_its_story_has_the_same_light_and_thunder_in_both_players(self):
        made = self.write(game=test_code_tools.BONUS, points=test_code_tools.POINTS)
        self.assertTrue(self.called("code", action="build", code=made["code"])["built"])
        rule = dict(op="rule", index=0, event="start")
        self.called("patch", revision=self.called("inspect")["revision"], include_image=False, operations=[
            dict(op="game", music="none"), dict(op="rules_clear"), dict(rule, action="flash"),
            dict(rule, index=1, action="light_night", value=5),
            dict(op="rule", index=2, event="time", count=8, action="light_danger", value=2)])
        run = self.said("replay", host="both", size="800x450", plan={"steps": [{"ticks": 130}]}, moments=["1", "31", "80", "130"])
        seen = run["structuredContent"]
        self.assertTrue(seen["digests_match"])
        self.assertGreater(seen["score"], 0)    # its own rules ran
        native, page = ([(f["tick"], f["story_light"]) for f in seen["frames"] if f["host"] == host] for host in ("native", "browser"))
        self.assertEqual(native, page)
        self.assertEqual([(t, s["from"], s["to"], s["share"], s["flash"]) for t, s in page],
                         [(1, 0, 4, 0, 1000), (31, 0, 4, 500, 0), (80, 0, 4, 1000, 0), (130, 4, 6, 1000, 0)])
        for shown in test_game_mcp.brightness(base64.b64decode(run["content"][1]["data"]), 2, 4):
            self.assertGreater(shown[0], 1.3 * shown[1])
            self.assertGreater(shown[1], shown[2])
        done = self.called("export", target="browser")
        self.assertTrue(done["checked"]["replayed"])
        native, browser, report, _ = self.listen(self.library / done["player"], 130)
        self.assertEqual([(e["event"], e["tick"]) for e in report["events"]], [("thunder", 25)])
        self.assertAlmostEqual(browser.onset, native.onset, delta=.027)
        self.assertGreater(browser.loud(.22, .32), 300)

    def test_its_rules_its_memory_and_its_mistake(self):
        # Consume a rare input in game code. Nothing in the built-in State
        # changes, yet this input must be the first difference in both hosts.
        made = self.write(game=CODE.replace("    w.step(keys)", """    if w.tick()==4 && keys.x==17 {
        g.seconds+=1
        w.step(w.keys(0,0,0))
    } else { w.step(keys) }
    if w.tick()==7 && keys.x==23 { let _=w.hurt(w.player().id,1,0) }
    if w.tick()==7 && keys.x==31 {
        for door in w.things(play.DOOR) { if w.open(door.id,true) { w.win() } }
    }"""))
        self.assertTrue(made["ok"], made)
        self.assertTrue(self.called("code", action="build", code=made["code"])["built"])
        play = dict(host="both", seed=41, plan={"steps": [{"ticks": 250}]}, include_image=False)
        resume = self.called("replay", **play, inspect={"from": 119, "count": 3, "resume_at": 120})
        page = resume["inspect"]
        self.assertTrue(page["comparison"]["same_state"])
        self.assertTrue(all(page["checkpoint"]["browser"][k] for k in ("same_bytes", "same_state", "same_restart")))
        self.assertEqual([r["score"] for r in page["rows"]], [0, 5, 5])
        change = page["rows"][1]["game_change"]
        self.assertRegex(change["field"], r"^game\.bytes\[\d+\]$")
        alternate = {"steps": [dict(ticks=4), dict(ticks=1, x=17), dict(ticks=245)]}
        pair = self.called("replay", **play, inspect={"from": 5, "compare": alternate})["inspect"]["comparison"]
        self.assertEqual((pair["first_input"]["tick"], pair["first_state"]["tick"]), (5, 5))
        self.assertEqual({k: pair["first_state"][k] for k in change}, change)
        self.assertTrue(pair["browser"]["matches_native"])
        self.assertEqual(pair["browser"]["first_state"], pair["first_state"])
        self.assertNotIn("snapshot", pair["browser"])
        self.assertNotIn("marks", pair)
        hurt_run = self.called("replay", plan={"steps": [dict(ticks=8, x=23)]}, include_image=False,
                               inspect={"from": 7})
        self.assertEqual(hurt_run["impacts"][0]["cause"], "game")
        hit = hurt_run["inspect"]["rows"][0]
        hurts = [event for event in hit["events"] if event["event"] == "hit"]
        self.assertEqual([(h["cause"], h["damage"]) for h in hurts], [("game", 1)])
        done = self.called("export", target="browser")
        self.assertTrue(done["checked"]["replayed"])
        with tempfile.TemporaryDirectory() as out:
            out = os.environ.get("PARALLAX_PICTURES", out)
            run = subprocess.run(["node", SDK / "browser/play/checks/code.cjs", self.library / done["player"], out], capture_output=True, text=True, timeout=200)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])

        # This variation can only be won in the hook above. No scene rule opens its door.
        meta = self.called("inspect")
        ops = [dict(op="game", win=[]), dict(op="add", name="Exit", x=3, z=3, height=2, yaw=0, slot=4),
               dict(op="component", id=-1, role="door")]
        self.called("patch", revision=meta["revision"], operations=ops, include_image=False)
        checked = self.called("check")
        self.assertEqual(checked["issues"], [])
        self.assertEqual({w["code"] for w in checked["warnings"] if w.get("verify_code")},
                         {"door_never_opens", "no_win"})
        recorded = dict(steps=[dict(ticks=12, x=31)], status="won")
        won = self.called("replay", host="both", plan=recorded, include_image=False, inspect={"from": 7, "resume_at": 5})
        self.assertEqual((won["ticks"], won["status"]), (7, "won"))
        self.assertTrue(won["inspect"]["checkpoint"]["browser"]["same_state"])
        done = self.called("export", target="browser", replay=recorded)
        self.assertEqual(done["checked"]["digest"], won["digest"])


if __name__ == "__main__":
    unittest.main()
