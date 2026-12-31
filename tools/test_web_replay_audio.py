"""Compare the SDK mix with the Web Audio graph of an ordinary exported game."""
import array
import base64
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import project_mcp
import replay_audio
import test_web_sounds

SDK = test_web_sounds.SDK
READY = (os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT")
         and all((SDK / "bin" / (name + project_mcp.EXT)).is_file() for name in ("play", "parallax")))


class Clip:
    def __init__(self, rate, pcm):
        self.rate = rate
        data = array.array("h", pcm)
        if sys.byteorder == "big":
            data.byteswap()
        self.channels = data[::2], data[1::2]
        self.onset = next((i // 2 / rate for i, sample in enumerate(data) if abs(sample) > 33), None)
        self.peak = max(map(abs, data))

    def loud(self, a, b):
        """The quieter of both channels, root mean square."""
        parts = [side[round(self.rate * a):round(self.rate * b)] for side in self.channels]
        return min(math.sqrt(sum(v * v for v in part) / len(part)) for part in parts)

    def level(self, hz, a, b):
        """Amplitude in each channel. Every test window contains whole cycles."""
        w = math.tau * hz / self.rate
        def read(side):
            samples = side[round(self.rate * a):round(self.rate * b)]
            x = sum(v * math.cos(w * i) for i, v in enumerate(samples))
            y = sum(v * math.sin(w * i) for i, v in enumerate(samples))
            return 2 * math.hypot(x, y) / len(samples)
        return tuple(map(read, self.channels))


@unittest.skipUnless(READY, "Build bin/play and bin/parallax and set PARALLAX_CHROME and PARALLAX_PLAYWRIGHT")
class Playback(unittest.TestCase):
    # Reuse the real imports and temporary MCP library of test_web_sounds.
    setUp, request, answer, now, sound, bring = (
        getattr(test_web_sounds.Heard, name) for name in ("setUp", "request", "answer", "now", "sound", "bring"))

    def patch(self, *ops):
        self.answer("patch", revision=self.now()["revision"], operations=[dict(op="game", music="none"), *ops])

    def export(self):
        exported = self.answer("export", revision=self.now()["revision"], target="browser")
        self.assertTrue(exported["checked"]["replayed"])
        return self.library / exported["player"]

    def listen(self, page, ticks, x=0, z=0):
        run = subprocess.run(["node", SDK / "browser/play/checks/replay-audio.cjs", page, str(ticks), str(x), str(z)],
                             capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        web = json.loads(run.stdout)
        browser = Clip(web["rate"], base64.b64decode(web.pop("pcm"), validate=True))
        project = project_mcp.Project(self.root)
        with tempfile.TemporaryDirectory() as folder:
            payload, _ = game_tools.pack(SDK, project, Path(folder))
            plan = Path(folder) / "plan.json"
            plan.write_text(json.dumps({"steps": [dict(ticks=ticks, x=x, z=z)]}))
            truth = game_tools.act(SDK, project, "replay", payload, plan, "--seed", 1)
            report, wav = replay_audio.preview(SDK, project, dict(ticks=ticks), payload, plan, 1, truth)
        native = Clip(48000, wav[44:])
        self.assertEqual(web["status"], truth["status"])
        self.assertEqual((web["tick"], web["digest"]), (report["run_ticks"], report["digest"]))
        self.assertEqual(native.peak == 0, browser.peak == 0, web)
        for clip in (native, browser):
            self.assertEqual(len(clip.channels[0]), ticks * clip.rate // 120)
            self.assertLess(clip.peak, 32767)
        return native, browser, report, web

    def test_footsteps_alternate_and_change_sound_over_a_wet_strip(self):
        batch = self.sound("make", sounds=[dict(name=name, preset=preset, ms=75, seed=seed)
                            for seed, name, preset in [(4, "Boot L", "wood"), (5, "Boot R", "wood"),
                                                       (7, "Puddle", "splash")]])
        left, right, wet = [s["id"] for s in batch["sounds"]]
        self.patch(dict(op="game", speed=60, accel=100, time_limit=300), dict(op="rules_clear"),
                   dict(op="edit", id=5, name="Puddle", x=3, z=8),
                   dict(op="component", id=5, role="zone", motion="still", lift=0),
                   dict(op="rule", index=0, event="footstep", count=1, action="play", value=left, object=1),
                   dict(op="rule", index=1, event="footstep", count=2, action="play", value=right, object=1),
                   dict(op="rule", index=2, event="footstep", subject=5, action="play", value=wet, object=1))
        page = self.export()
        native, browser, report, web = self.listen(page, 128, x=100)
        hits = [(e["tick"], e["sound"]) for e in report["events"] if e["event"] == "play_at"]
        js = [(e["tick"], s) for e in web["changes"] for s in e["sound"]["shots"]]
        # A display update observes both 120 Hz simulation ticks on each 60 Hz frame.
        self.assertEqual(js, [(tick + tick % 2, sound) for tick, sound in hits])
        self.assertIn(wet, [s for _, s in hits])
        self.assertNotEqual(hits[-1][1], wet)
        for i, (tick, sound) in enumerate(hits):
            if sound != wet:
                self.assertEqual(sound, (left, right)[i % 2])
            self.assertGreater(tick, 0)
        self.assertAlmostEqual(native.onset, hits[0][0] / 120, delta=.015)
        self.assertAlmostEqual(browser.onset, native.onset, delta=.027)
        native, browser, report, _ = self.listen(page, 128)
        self.assertEqual((native.peak, browser.peak, report["requests"]), (0, 0, 0))

    def test_first_impact_can_be_heard_replaced_and_muted(self):
        self.patch(dict(op="edit", id=5, name="Silt", x=0, z=8),
                   dict(op="component", id=5, role="hazard", motion="still", lift=0, value=1))
        native, browser, report, _ = self.listen(self.export(), 60, x=100)
        self.assertEqual((report["events"][0]["event"], report["events"][0]["tick"]), ("hit", 1))
        for clip in (native, browser):
            self.assertGreater(clip.peak, 1000)
        # One video frame plus a render quantum and the browser compressor.
        self.assertAlmostEqual(browser.onset, native.onset, delta=.026)
        impact = self.bring("effect", "Knock", 1600, .2)
        self.sound("cues", cues=[dict(cue="hit", id=impact)])
        native, browser, report, web = self.listen(self.export(), 60, x=100)
        self.assertEqual(web["changes"][1]["sound"]["shots"], [impact])
        self.assertAlmostEqual(browser.onset, native.onset, delta=.021)
        for clip in (native, browser):
            # Pan follows each player's camera. Check channel mean and both sides.
            levels = clip.level(1600, .06, .16)
            self.assertGreater(min(levels), 400)
            self.assertAlmostEqual(sum(levels) / 2, 16000 * .35, delta=160)
        self.sound("cues", cues=[dict(cue="hit", id=0)])
        native, browser, muted, _ = self.listen(self.export(), 60, x=100)
        self.assertEqual((native.peak, browser.peak, muted["muted"]), (0, 0, 1))
        self.assertEqual(report["digest"], muted["digest"])

    def test_thunder_follows_its_flash_and_never_doubles_within_a_second(self):
        self.patch(dict(op="rules_clear"), dict(op="rule", index=0, event="start", action="flash"),
                   dict(op="rule", index=1, event="time", count=4, action="flash"),
                   dict(op="rule", index=2, event="time", count=12, action="flash"))
        native, browser, report, _ = self.listen(self.export(), 240)
        self.assertEqual([(e["event"], e["tick"]) for e in report["events"]], [("thunder", 25), ("thunder", 168)])
        for clip in (native, browser):
            # The second flash came too soon, so nothing rolls between the two claps.
            self.assertAlmostEqual(clip.onset, 25 / 120, delta=.03)
            for quiet, clap in ((0, .22), (1.27, 1.41)):
                self.assertLess(clip.loud(quiet, quiet + .1), 12)
                self.assertGreater(clip.loud(clap, clap + .1), 300)
        self.assertAlmostEqual(browser.onset, native.onset, delta=.027)

    def test_left_loop_two_interrupting_voices_and_stop(self):
        loop = self.bring("effect", "Beacon", 1600, .06)
        first = self.bring("voice", "Call", 500, 1)
        second = self.bring("voice", "Answer", 900, 1)
        # In Relay the two beacons look alike. Follow the looping one.
        self.patch(dict(op="game", win=[], speed=90, accel=100),
                   dict(op="text", index=0, value="Relay"),
                   dict(op="text", index=1, value="Reach the beacon you hear"),
                   dict(op="text", index=2, value="The other beacon breaks the link"),
                   dict(op="text", index=3, value="Signal restored"),
                   dict(op="text", index=4, value="Link lost. Follow the pulse."),
                   dict(op="edit", id=2, name="West beacon"),
                   dict(op="edit", id=3, name="East beacon", x=6, z=3),
                   *(dict(op="remove", id=i) for i in (4, 5, 6)),
                   dict(op="rule", index=0, event="start", action="loop", value=loop, object=2),
                   dict(op="rule", index=1, event="time", count=2, action="play", value=first),
                   dict(op="rule", index=2, event="time", count=4, action="play", value=second),
                   dict(op="rule", index=3, event="time", count=7, action="stop", value=second),
                   dict(op="rule", index=4, event="time", count=9, action="stop", value=loop),
                   dict(op="rule", index=5, event="collected", subject=2, action="win"),
                   dict(op="rule", index=6, event="collected", subject=3, action="lose"),
                   dict(op="rule", index=7, event="time", count=12, action="lose"))
        page = self.export()
        native, browser, report, web = self.listen(page, 144)
        self.assertEqual((web["status"], web["tick"]), ("lost", 144))
        self.assertEqual(report["voices_interrupted"], 1)
        self.assertEqual([(r["tick"], r["sound"]["shots"]) for r in web["changes"] if r["sound"]["shots"]],
                         [(24, [first]), (48, [second])])
        # The first request prepares a gapless loop. Allow a second video frame.
        self.assertAlmostEqual(browser.onset, native.onset, delta=.037)
        for clip in (native, browser):
            # Several turns of the 60 ms loop, then the voice ducks it.
            early = clip.level(1600, .08, .16)
            low = clip.level(1600, .55, .65)
            self.assertGreater(early[0], early[1] * 1.3)
            self.assertGreater(low[0], 900)
            self.assertAlmostEqual(sum(low) / sum(early), .35, delta=.05)
            for hz, a, b in ((500, .30, .38), (900, .55, .65)):
                for channel in clip.level(hz, a, b):
                    self.assertAlmostEqual(channel, 16000 * .35, delta=100)
                self.assertLess(max(clip.level(1400 - hz, a, b)), 100)
            self.assertLess(max(clip.level(900, .78, .86)), 100)
            self.assertGreater(min(clip.level(1600, .78, .86)), 300)
            self.assertLess(max(clip.level(1600, .97, 1.06)), 100)
        # Reach the source on the left or the decoy on the right before time.
        for x, status in ((-77, "won"), (77, "lost")):
            _, _, _, web = self.listen(page, 144, x=x, z=-64)
            self.assertEqual(web["status"], status)
            self.assertLess(web["tick"], 108)
            self.assertEqual(web["changes"][-1]["sound"]["loops"], [] if x < 0 else [f"{loop} 2"])


if __name__ == "__main__":
    unittest.main()
