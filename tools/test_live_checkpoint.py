"""Campaign checkpoint saves in the two exported SDL players, with a controlled frame clock."""
import os
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_live as live
from test_play_flow import CHECKPOINT


def first_level(coins, terminal):
    # Put the flag at the start. The original gem to the north keeps the
    # level live even when 32 other pickups fill the first tick's events.
    head, light, _, settings, hero, gem, _, player, pickup, flag, title = CHECKPOINT.splitlines()
    ident = 3 + coins
    light = light.replace("0 3 2 4 ", f"0 3 2 {ident + 1} ", 1)
    placements = [f"0 4 1 0 2 {i} Coin -" for i in range(3, ident)]
    components = [f"{i} {pickup.split(' ', 1)[1]}" for i in range(3, ident)]
    # Lose on touching the flag, or on tick 12.
    lose = f"6 {ident} 0 10 0 0 0" if terminal else "9 0 1 10 0 0 0"
    return "\n".join([head, light, f"{ident} {ident} 1 1", settings, hero, gem, *placements,
                      f"0 4 1 0 0 {ident} Flag -", player, pickup, *components,
                      f"{ident} {flag.split(' ', 1)[1]}", lose, title, ""])


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux SDL offscreen integration")
class Checkpoints(unittest.TestCase):
    setUpClass = classmethod(live.Live.setUpClass.__func__)
    play, project = live.Live.play, live.Live.project

    def check_saves(self, host):
        project = live.parity.BloodPlayer.levels(self, self.project("minimal", cast=("block", "hero", "gem")))
        for coins, terminal in ((0, False), (32, False), (0, True)):
            (project / "scene.pxs").write_text(first_level(coins, terminal))
            label = f"{host}-{coins}-{terminal}"
            program = live.player.export(project, self.work / label, host)
            reference = None
            # A 144 Hz picture gets at most one tick. At 60 Hz it gets
            # two. A 100 ms stall on Enter puts ticks 1–12 in one picture.
            for hz, stall in ([(144, False), (60, False), (60, True)] if not coins and not terminal else [(144, False)]):
                with self.subTest(coins=coins, terminal=terminal, hz=hz, stall=stall):
                    steps = [*live.key("enter", 7, 9), (32, "quit")]
                    if stall:
                        steps.insert(0, (7, "stall", 100))
                    with patch.dict(os.environ, LIVE_HZ=str(hz)):
                        out = self.play(program, project, steps, f"{label}-{hz}-{stall}")
                    home = out / "home"
                    self.assertTrue(list(home.rglob("*.records")), "the attempt did not finish")
                    saves = list(home.rglob("*.pxsave"))
                    self.assertEqual(len(saves), 0 if terminal else 1)
                    if terminal:
                        continue
                    data = saves[0].read_bytes()
                    self.assertEqual(data[:8], b"PXSAVE03")
                    self.assertEqual(struct.unpack_from("<II", data, 184), (1, 0), "expected a playable tick 1")
                    self.assertEqual(struct.unpack_from("<I", data, 184 + 8264 + 8 * 4)[0], 3 + coins)
                    if coins:
                        self.assertEqual(struct.unpack_from("<I", data, 184 + 8 * 4)[0], 32)
                    if reference is None:
                        reference = data
                    self.assertTrue(data == reference, "checkpoint bytes depend on the display interval")

    @unittest.skipUnless(live.parity.C_HOST.is_file(), "Build bin/parallax")
    def test_parallax(self):
        self.check_saves("c")

    @unittest.skipUnless(live.parity.PLAYER.is_file(), "Build bin/player")
    def test_player(self):
        self.check_saves("blood")


if __name__ == "__main__":
    unittest.main()
