"""Large worlds in the real desktop program: real files, workers and drawing.

Needs a GPU. The rules themselves are tested without one, in regions/.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENV = {**os.environ, "SDL_VIDEODRIVER": "offscreen", "SDL_AUDIO_DRIVER": "dummy"}


class HostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="px-regions-")
        cls.world = Path(cls.temp.name) / "world"
        subprocess.run([sys.executable, "-I", "-B", ROOT / "tools/regions.py", "generate", cls.world, "--side", "16",
                        "--seed", "5"], check=True, stdout=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_world(self, *args):
        result = subprocess.run([ROOT / "bin/parallax", "--world", self.world, "--size", "800x450", *map(str, args)],
                                env=ENV, capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_a_walk_does_not_depend_on_the_disk(self):
        walks = {ms: self.run_world("--walk", 3, "--pace", 60, "--slow", ms) for ms in (0, 60, 500)}
        self.assertEqual(len({w["path"] for w in walks.values()}), 1, walks)
        # The first step waits for one read. Nothing waits after that.
        for ms, walk in walks.items():
            self.assertLessEqual(walk["waits"], ms * 60 // 1000 + 8, walk)
        self.assertGreater(walks[500]["waits"], 20)

    def test_a_slow_disk_never_shows_a_hole(self):
        fast, slow = (self.run_world("--flight", 10, "--stop", 4, "--slow", ms) for ms in (0, 60))
        for flight in (fast, slow):
            self.assertEqual(flight["blocked"], 0)
            self.assertEqual(flight["failures"], 0)
        self.assertLess(slow["first_view_ms"], 1500)

    def test_invalid_flights_fail_before_opening_a_window(self):
        for arguments, advice in [
                (["--flight", "7"], "Use --flight 8 or longer"),
                (["--flight", "3600", "--loops", "2"], "Reduce --loops")]:
            result = subprocess.run([ROOT / "bin/parallax", "--world", self.world, *arguments],
                                    env={**ENV, "SDL_VIDEODRIVER": "missing"}, capture_output=True,
                                    text=True, timeout=10)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(advice, result.stderr)

    def test_nothing_is_kept(self):
        cycles = self.run_world("--cycles", 5)
        self.assertEqual(cycles["loads"], cycles["drops"] + cycles["cancels"])
        gpu = [row[0] for row in cycles["gpu_kib_and_resident_kib"]]
        self.assertEqual(gpu[2:], gpu[2:3] * len(gpu[2:]))


if __name__ == "__main__":
    unittest.main()
