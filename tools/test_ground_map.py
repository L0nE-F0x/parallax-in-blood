"""Painted ground over MCP: paths and woods, a world that grows, undo, what is refused. Needs bin/play."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ground_map
import test_land
import test_world_tools

Base, add = test_land.Base, test_world_tools.add


class GroundTests(Base):
    def paint(self, *operations, **more):
        return self.called("patch", operations=[{"op": "paint", **op} for op in operations], **more)

    def picture(self):
        raw = (self.root / "scene.world/ground.png").read_bytes()
        side, data = ground_map.unpack(raw)
        return ground_map.Picture(*(ground_map.place_of(raw) or (0, 0, 0)), side, data)

    def at(self, x, z, picture=None):
        p = picture or self.picture()
        n = (int((z - p.z) / p.pixel) * p.side + int((x - p.x) / p.pixel)) * 4
        return tuple(p.data[n:n + 4])

    def metres(self, x, z):
        """To the middle of a road of the usual width."""
        return (1 - self.at(x, z)[0] / 255) * 32

    def undo(self):
        self.called("revert", snapshot=self.called("history")["snapshots"][0])

    def test_a_path_is_as_wide_as_it_says_and_one_undo_takes_it_back(self):
        self.called("patch", operations=[add(300.5, 0)])
        before = self.files()
        done = self.paint({"kind": "path", "points": [[-30, 0], [30, 0]], "width": 3})
        self.assertLessEqual(done["ground"]["metres_per_pixel"], .25)
        self.assertAlmostEqual(self.metres(0, 1.5), ground_map.EDGE, delta=.3)
        self.assertAlmostEqual(self.metres(0, 6.5), ground_map.EDGE + 5, delta=.3)
        self.assertLess(self.metres(0, 0), 3)
        self.assertGreater(self.metres(0, 25), 20)
        self.assertEqual(self.called("inspect")["large_world"]["ground_picture"]["width"], done["ground"]["width"])
        self.undo()
        self.assertEqual(self.files(), before)

    def test_a_growing_picture_moves_nothing(self):
        self.called("patch", operations=[add(300.5, 0)])
        self.paint({"kind": "path", "points": [[-30, 0], [30, 5]], "width": 4}, {"kind": "forest", "points": [[0, 20]], "width": 12})
        old = self.picture()
        spots = [(x, z) for x in range(-32, 33, 8) for z in range(-8, 28, 6)]
        self.paint({"kind": "path", "points": [[110, -60], [120, -100]], "width": 4})
        new = self.picture()
        self.assertEqual(new.pixel, old.pixel)
        self.assertEqual([self.at(*s, new) for s in spots], [self.at(*s, old) for s in spots])
        self.paint({"kind": "path", "points": [[900, 900], [940, 900]], "width": 6})
        new = self.picture()
        self.assertLessEqual(new.side, ground_map.SIDE)
        self.assertGreater(self.at(0, 2.5, new)[0], 215)
        self.assertGreater(self.at(920, 900, new)[0], 225)

    def test_a_picture_by_hand_stays_where_it_lay_when_the_world_grows(self):
        self.called("patch", operations=[add(300.5, 0)])
        file = self.root / "scene.world/ground.png"
        raw = test_land.png(16, 16, lambda x, y: x / 15, depth=8, kind=6)
        file.write_bytes(raw)
        old = ground_map.bounds(self.world().index()[1])
        self.called("patch", operations=[add(-200.5, -300)])
        self.assertEqual(ground_map.place_of(file.read_bytes()), old)
        self.assertEqual(ground_map.unpack(file.read_bytes()), ground_map.unpack(raw))
        self.assertEqual(self.world().problems(), [])
        self.undo()
        self.assertEqual(file.read_bytes(), raw)

    def test_grass_takes_paths_and_woods_away(self):
        self.called("patch", operations=[add(300.5, 0)])
        self.paint({"kind": "path", "points": [[-30, 0], [30, 0]], "width": 3}, {"kind": "forest", "points": [[0, 0]], "width": 20},
                   {"kind": "grass", "points": [[0, 0]], "width": 16})
        self.assertGreater(self.metres(0, 0), 5)
        self.assertEqual(self.at(0, 0)[3], 20)
        self.assertLess(self.metres(20, 0), 3)

    def test_what_is_refused(self):
        self.called("patch", operations=[add(300.5, 0)])
        for op in ({"kind": "grass", "points": [[0, 0]], "width": 5}, {"kind": "path", "points": [], "width": 5},
                   {"kind": "path", "points": [[0, 0]]}, {"kind": "lava", "points": [[0, 0]], "width": 5}):
            self.refused("patch", operations=[{"op": "paint", **op}])
        self.assertFalse((self.root / "scene.world/ground.png").exists())


if __name__ == "__main__":
    unittest.main()
