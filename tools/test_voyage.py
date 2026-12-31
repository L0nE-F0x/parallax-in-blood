"""A boat from a pond through a sluice and down a brook into a bay, made with operations and played on both hosts.

Needs what tools/test_bodies.py needs. Every save counts its water: none may come or go but by spring and mouth.
"""
import json
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import project_mcp as project
import test_bodies
from test_bodies import SDK, Yard, box

Base = type("Base", (test_bodies.Bodies,), {name: None for name in dir(test_bodies.Bodies) if name.startswith("test_")})


class Water:
    """The water of a save: what it held at the start, what came and went, and what its columns hold."""

    def __init__(self, data, works):
        head = next(at for at in range(0, len(data) - 60000, 4) if struct.unpack_from("<2I", data, at) == (1, works)
                    and 0 < struct.unpack_from("<I", data, at + 8)[0] <= 2048 and struct.unpack_from("<I", data, at + 12)[0] <= 1
                    and struct.unpack_from("<d", data, at + 16)[0] > 1)
        self.used = struct.unpack_from("<I", data, head + 8)[0]
        self.began, self.added, self.drained = struct.unpack_from("<3d", data, head + 16)
        _, _, step, _ = struct.unpack_from("<4d", data, head + 40)
        cells = head + 40 + 8 * 48 + 56 * 32 + 3 * 128 * 8
        self.volume = sum(struct.unpack_from("<d", data, cells + 24 * k + 8)[0] for k in range(self.used)) * step * step

    def lost(self):
        return self.volume - (self.began + self.added - self.drained)


class Voyage(Base):
    def setUp(self):
        super().setUp()
        self.call("model", models=[box("Boat", [2, 1, 3], "#8a5a30"), box("Sluice", [1, 4, 8], "#5b6f80")])
        self.slots = {Path(a["model"]).name.split(".")[0].split("_")[0]: a["slot"] for a in self.call("inspect")["assets"]}

    def harbour(self, loose):
        y = Yard(self.slots)
        y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
        y.ops += [dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0), dict(op="edit", id=1, x=-30, z=14),
                  dict(op="rule", index=0, event="time", count=800, action="win")]
        y.add("high", "block", -24, 0, role="zone")
        y.add("spring", "block", -29, 0, 3, role="zone")
        y.add("mouth", "block", 29, 0, 3, role="zone")
        y.add("gate", "sluice", -14, 0, 4, role="door")
        y.ops += [dict(op="rule", index=1, event="time", count=30, action="open", object=y.ids["gate"])]
        if loose:
            y.body("boat", "boat", -24, 0, mass=2400)
        else:
            y.add("boat", "boat", -24, 0, role="platform")
        y.add("pillar", "stone", -4, 0, 2, role="wall")
        y.ops += [dict(op="stream", through=[[-24, 0, 140, 30], [-17, 0, 70, 25], [-6, 0, 60, 20], [6, 0, 60, 20], [20, 0, 260, 30]], rough=0, level=-10, flow=0),
                  dict(op="water", id=y.ids["high"], part="fill", level=-1),
                  dict(op="water", id=y.ids["spring"], part="source", level=-1, flow=50), dict(op="water", id=y.ids["mouth"], part="drain", level=-10, flow=80)]
        if not loose:
            y.ops.append(dict(op="water", id=y.ids["boat"], part="float", weight=40))
        self.call("patch", operations=y.ops)
        return self.call("inspect")["game"]["systems"]["water"]

    def look(self, way, at, works):
        payload, _ = game_tools.pack(SDK, project.Project(self.root), self.work)
        plan, file = self.work / "look.json", self.work / f"look-{at}.sav"
        plan.write_text(json.dumps(dict(steps=way)))
        game_tools.play(SDK, "replay", payload, plan, "--seed", 1, "--save-at", at, "--state", file)
        return Water(file.read_bytes(), works)

    def released(self, loose):
        """Saves just before the gate opens, while it opens, in the flood and long after it."""
        works, way = len(self.harbour(loose)) - 1, [dict(ticks=5400)]
        waters = [self.look(way, at, works) for at in (1, 359, 420, 600, 1200, 5399)]
        for w in waters:
            self.assertLess(abs(w.lost()), 1e-9 * (w.began + w.added), w.__dict__)
        native = self.alike(way, ("359", "420", "600", "1200", "5000"))
        self.assertEqual((native["ticks"], native["status"]), (5400, "playing"))
        w = waters[-1]
        self.assertTrue(w.added > 50 and w.drained > 1, w.__dict__)
        print("%s: began %.3f m3, in %.3f, out %.3f, lost at most %.1e" % (
            "loose boat" if loose else "raft", w.began, w.added, w.drained, max(abs(w.lost()) for w in waters)))

    def test_a_dam_breaks_under_a_raft_alike_on_both_hosts_and_after_saves(self):
        self.released(False)

    def test_a_dam_breaks_under_a_loose_boat_alike_on_both_hosts_and_after_saves(self):
        self.released(True)


if __name__ == "__main__":
    unittest.main()
