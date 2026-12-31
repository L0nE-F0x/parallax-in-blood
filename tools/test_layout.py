"""Native scene and asset integration checks. Use make integration."""
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "bin/parallax"
ENV = dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy")
DEFAULT = "PARALLAX 1\n0 3 8\n-218 1202 30 0\n"


class NativeScenes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT / "bin")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def capture(self, scene, *options, fails=False):
        path = self.tmp / "frame.png"
        path.unlink(missing_ok=True)
        result = subprocess.run(
            [BINARY, "--capture", path, "--scene", scene, *options],
            cwd=self.tmp, env=ENV, capture_output=True, timeout=60,
        )
        if fails:
            self.assertIn(result.returncode, (1, 2), result.stderr)
            self.assertFalse(path.exists())
            return None
        self.assertEqual(result.returncode, 0, result.stderr)
        data = path.read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack_from(">II", data, 16), (1600, 900))
        self.assertGreater(len(data), 100000)
        return data

    def test_window_replay_refuses_simulated_offscreen_swaps(self):
        result = subprocess.run(
            [BINARY, "--islands", "--replay", "--present", "--profile"],
            cwd=self.tmp, env={**ENV, "SDL_VIDEO_DRIVER": "offscreen"},
            capture_output=True, timeout=60,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"--replay without --present", result.stderr)
        self.assertNotIn(b"Present interval |", result.stderr)
        self.assertNotIn(b"Profile islands", result.stdout)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_editor_layout_and_default_asset_from_another_directory(self):
        original = self.capture("harbor")
        saved = self.tmp / "test.pxs"
        saved.write_text(DEFAULT)
        self.assertEqual(self.capture("harbor", "--layout", saved), original)
        saved.write_text(DEFAULT.replace("30 0", "24 90"))
        self.assertNotEqual(self.capture("harbor", "--layout", saved), original)
        self.assertNotEqual(self.capture("harbor", "--edit"), original)
        self.assertNotEqual(self.capture("harbor", "--model", ROOT / "models/lookout.glb"), original)
        self.capture("harbor", "--layout", ROOT / "layouts/twins.pxs")

    def test_reject_invalid_placement_model_and_input(self):
        path = self.tmp / "invalid.pxs"
        for text in (DEFAULT.replace("-218 1202", "0 1235"), "PARALLAX 99\n", "x" * 4097):
            path.write_text(text)
            self.capture("harbor", "--layout", path, fails=True)
        path = self.tmp / "truncated.glb"
        path.write_bytes(b"glTF" + bytes(32))
        self.capture("harbor", "--model", path, fails=True)
        self.capture("planet", "--traffic", "32769", fails=True)

    def test_quality_game_and_landing_chart(self):
        high = self.capture("harbor", "--quality", "high")
        mid = self.capture("harbor", "--quality", "balanced")
        low = self.capture("harbor", "--quality", "low")
        self.assertEqual(len({high, mid, low}), 3)
        self.assertNotEqual(self.capture("planet", "--hud"), self.capture("planet", "--chart"))
        self.capture("harbor", "--chart", fails=True)
        movie = self.tmp / "rescue.png"
        subprocess.run([BINARY, "--game", "--capture", movie], check=True,
                       env=ENV, cwd=self.tmp, timeout=40, capture_output=True)
        self.assertEqual(struct.unpack_from(">II", movie.read_bytes(), 16), (1600, 900))

    def test_secondary_assets_slot_integrity_and_backwards_compatibility(self):
        sample = ROOT / "layouts/harbor.pxs"
        mixed = self.capture("harbor", "--layout", sample)
        self.assertNotEqual(mixed, self.capture("harbor", "--layout", sample, "--second",
                                                ROOT / "models/lighthouse.glb"))
        wrong = self.tmp / "wrong.pxs"
        wrong.write_text(sample.read_text().rstrip()[:-1] + "2" + chr(10))
        self.capture("harbor", "--layout", wrong, fails=True)
        self.capture("harbor", "--second", self.tmp / "missing.glb", fails=True)

    def test_storm_has_its_own_model_and_finishes_the_distress_call(self):
        # A complete control-driven tour without the bandwidth of raw video.
        result = subprocess.run([BINARY, "--storm", "--ambience"], env=ENV,
                                capture_output=True, cwd=self.tmp, timeout=60, check=True)
        self.assertEqual(len(result.stdout), 60 * 24000 * 2 * 2)
        self.assertTrue(any(result.stdout))
        for mission in ("game", "storm"):
            subprocess.run([BINARY, "--" + mission, "--capture", self.tmp / (mission + ".png")],
                           env=ENV, capture_output=True, cwd=self.tmp, timeout=40, check=True)
        self.assertNotEqual((self.tmp / "storm.png").read_bytes(), (self.tmp / "game.png").read_bytes())

    def test_actor_motion_agent_lights_and_descent(self):
        self.assertNotEqual(self.capture("robot"), self.capture("robot", "--time", "1"))
        self.assertNotEqual(self.capture("planet", "--traffic", "0"),
                            self.capture("planet", "--traffic", "32768"))
        self.assertNotEqual(self.capture("descent", "--time", "4"),
                            self.capture("descent", "--time", "7"))

    def test_archipelago_runs_from_a_clean_directory(self):
        islands = ("aster", "rime", "ember")
        charts = [self.capture("planet", "--chart", "--island", name) for name in islands]
        self.assertEqual(len(set(charts)), 3)
        self.assertEqual(self.capture("flight"), self.capture("flight", "--island", "aster"))
        self.assertNotEqual(self.capture("flight", "--island", "rime"),
                            self.capture("flight", "--island", "ember"))
        for scene, seconds in (("--icebound", 70), ("--islands", 42), ("--crossing", 46)):
            result = subprocess.run([BINARY, scene, "--ambience"], env=ENV, cwd=self.tmp,
                                    capture_output=True, timeout=60, check=True)
            self.assertEqual(len(result.stdout), seconds * 24000 * 2 * 2)
            self.assertTrue(any(result.stdout))

    def test_forge_multi_node_station_imports_and_renders_in_harbor(self):
        station = self.tmp / "station.glb"
        subprocess.run([ROOT / "bin/forge", str(station), "--kind", "station", "--bays", "2", "--seed", "77"],
                       cwd=self.tmp, capture_output=True, timeout=30, check=True)
        self.assertTrue(station.is_file())
        original = self.capture("harbor")
        rendered = self.capture("harbor", "--model", station)
        self.assertNotEqual(rendered, original)


if __name__ == "__main__":
    unittest.main()
