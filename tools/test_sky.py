"""Equal-input offscreen regression of the two coastal draw orders."""
import os
import re
from pathlib import Path
import subprocess
import tempfile
import unittest


class CoastalSky(unittest.TestCase):
    def test_delayed_stage_queries(self):
        root = Path(__file__).resolve().parents[1]
        env = dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy",
                   PARALLAX_PASSES="1")
        result = subprocess.run([root / "bin/parallax", "--scene", "walk", "--quality", "low",
                                 "--bench", "40"], cwd=root, check=True,
                                env=env, timeout=60, capture_output=True, text=True)
        if "GPU stages unavailable" in result.stderr:
            self.skipTest("driver has no usable GL timestamps")
        counts = re.search(r"GPU stages [|] (\d+) samples [|] warmup 24", result.stderr)
        self.assertIsNotNone(counts, result.stderr)
        # 24 pre-roll draws, 40 timed, 8 late queries still in flight.
        self.assertIn(int(counts[1]), range(1, 33))
        self.assertEqual(re.findall(r"GPU stage (\w+) [|]", result.stderr),
                         ["shadow", "terrain_sky", "actors_snow", "history_mist",
                          "mips", "finish", "interface"])

    def test_same_image(self):
        root = Path(__file__).resolve().parents[1]
        env = dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy")
        with tempfile.TemporaryDirectory(dir=root / "bin") as tmp:
            for scene, quality, gl41 in [
                (["--scene", "walk"], "balanced", "0"),
                (["--scene", "flight"], "low", "1"),
                (["--icebound"], "high", "0"),
                (["--crossing"], "high", "1"),
            ]:
                with self.subTest(scene=scene, quality=quality, gl41=gl41):
                    shots = []
                    for order in ("1", "0"):
                        frame = Path(tmp) / f"sky-{order}.png"
                        subprocess.run([root / "bin/parallax", *scene, "--quality", quality,
                                        "--size", "800x450", "--capture", frame], cwd=root, check=True,
                                       env=dict(env, PARALLAX_GL41=gl41, PARALLAX_SKY_FIRST=order),
                                       timeout=60)
                        data = frame.read_bytes()
                        self.assertTrue(data.startswith(bytes.fromhex("89504e470d0a1a0a")) and len(data) > 1024)
                        shots.append(data)
                    self.assertTrue(shots[0] == shots[1], "sky ordering changed the rendered PNG")


if __name__ == "__main__":
    unittest.main()
