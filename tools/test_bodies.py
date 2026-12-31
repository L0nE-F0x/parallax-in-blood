"""Loose bodies and joints from MCP operations to both hosts: every tick, every byte of a save, and full tables.

Build bin/parallax, bin/play, bin/forge and browser/play/play.wasm. Node runs the shipped Wasm rules.
"""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import parallax_mcp as bridge
import project_mcp as project
import web_export
from test_project_mcp import tool
from test_route_history import CAMPAIGN

SDK = bridge.ROOT
NODE = shutil.which("node")


def box(name, size, color):
    return {"name": name, "parts": [{"shape": "box", "size": size, "color": color}]}


MODELS = [box("Block", [1, 1, 1], "#b8763c"), box("Plank", [.94, .2, 2], "#8a5a30"), box("Gate", [2, 2, .16], "#5b8fb0"),
          {"name": "Ball", "parts": [{"shape": "sphere", "size": [1, 1, 1], "color": "#d04838"}]},
          {"name": "Rope", "parts": [{"shape": "cylinder", "size": [.09, 1, .09], "color": "#d8c89a"}]},
          box("Stone", [1, 1, 2.4], "#7d858c"), box("Bridge", [2, 3, .2], "#94683a"), box("Ramp", [4, .1, 1.8], "#a87a48")]


class Yard:
    """Operations of one patch, with names instead of IDs."""

    def __init__(self, slots):
        self.slots, self.ids, self.ops, self.joints = slots, {}, [], []

    def add(self, key, model, x, z, height=1, **component):
        self.ids[key] = -len(self.ids) - 1
        self.ops += [dict(op="add", x=x, z=z, height=height, yaw=0, slot=self.slots[model]),
                     dict(op="component", id=self.ids[key], **component)]

    def body(self, key, model, x, z, height=1, role="scenery", lift=0, scale=100, **body):
        self.add(key, model, x, z, height, role=role, lift=lift, scale=scale)
        self.ops.append(dict(op="bodies", id=self.ids[key], **body))

    def joint(self, a, b=None, **fields):
        self.joints.append(dict(op="joints", index=len(self.joints), a=self.ids[a], b=self.ids[b] if b else 0, **fields))


def fill(y):
    """A tower and a ball that swings into it, a gate, a drawbridge behind a switch and a rope bridge."""
    y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
    y.ops.append(dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0, camera_height=120, camera_distance=130))
    y.add("rope", "rope", 20, 20, role="scenery", flags=["template"])
    for k in range(5):
        y.body(f"t{k}", "block", 6, -6, role="crate", lift=10 * k, mass=30)
    y.body("ball", "ball", 6, 1, lift=40, mass=120, shape="ball")
    y.joint("ball", kind="rope", y=100, to_x=600, to_y=800, to_z=-500, link=y.ids["rope"], links=6)
    y.add("post", "stone", -2, 4, 2, role="wall")
    y.body("gate", "gate", 0, 4, 2, mass=30)
    y.joint("gate", "post", kind="hinge", x=-100, axis="y", low=-100, high=100, force=20)
    y.add("latch", "block", 0, 0, role="wall", lift=40, scale=50)
    y.body("bridge", "bridge", 0, -3, 3, mass=90)
    y.joint("bridge", kind="hinge", z=-10, axis="x", low=-90, high=0, turn=-60, force=500)
    y.joint("bridge", "latch", kind="rope", y=290, link=y.ids["rope"], links=4)
    y.add("plate", "block", 0, 0, role="switch", scale=10)
    y.ops.append(dict(op="rule", index=0, event="pressed", subject=y.ids["plate"], count=1, action="hide", object=y.ids["latch"]))
    y.ops.append(dict(op="rule", index=1, event="time", count=800, action="win"))
    y.body("ramp", "ramp", -4, -3, scale=10, lift=11, mass=40, friction=90)
    y.add("near", "stone", -6, -3, role="wall")
    y.add("far", "stone", -16, -3, role="wall")
    for k in range(9):
        y.body(f"p{k}", "plank", -7 - k, -3, scale=20, lift=8, mass=20)
        if k:
            y.joint(f"p{k}", f"p{k - 1}", kind="hinge", x=50, y=10, axis="z")
    for side in (80, -80):
        for plank, bank, x in (("p0", "near", 50), ("p8", "far", -50)):
            y.joint(plank, bank, kind="rope", x=x, y=10, z=side, to_x=-x, to_y=90, to_z=side, length=35, link=y.ids["rope"], links=1)
    y.ops += [dict(op="text", index=0, value="Yard"), dict(op="text", index=1, value="Cross the bridge"), dict(op="text", index=2, value="")]


def rope_bridge(y):
    """Nine planks hang on four ropes between two banks, 3 m up. Who gets over steps on a plate that drops 900 kg on them."""
    y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
    y.ops += [dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0),
              dict(op="edit", id=1, x=0, z=0), dict(op="component", id=1, role="player", lift=30)]
    y.add("rope", "rope", 20, 20, role="scenery", flags=["template"])
    y.add("near", "stone", 0, 0, 3, role="wall")
    y.add("far", "stone", -12, 0, 3, role="wall")
    for k in range(9):
        y.body(f"p{k}", "plank", -2 - k, 0, scale=20, lift=28, mass=20)
        if k:
            y.joint(f"p{k}", f"p{k - 1}", kind="hinge", x=50, y=10, axis="z")
    for side in (80, -80):
        for plank, bank, x in (("p0", "near", 47), ("p8", "far", -47)):
            y.joint(plank, bank, kind="rope", x=x, y=20, z=side, to_x=-150 if x > 0 else 150, to_y=300, to_z=side, length=12,
                    breaks=20000, link=y.ids["rope"], links=1)
    y.add("latch", "block", -6, 0, role="wall", lift=110, scale=50)
    y.body("boulder", "ball", -6, 0, lift=90, mass=900, shape="ball")
    y.joint("boulder", "latch", kind="rope", y=100, link=y.ids["rope"], links=2)
    y.add("plate", "block", -12, 0, role="switch", scale=10, lift=30)
    y.ops.append(dict(op="rule", index=0, event="pressed", subject=y.ids["plate"], count=1, action="hide", object=y.ids["latch"]))
    y.ops.append(dict(op="rule", index=1, event="time", count=800, action="win"))


def tower(y):
    """Ten crates that all differ, and a crate that hangs 20 cm over a thin shelf, on which 900 kg fall from 41 m."""
    y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
    y.ops.append(dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0))
    lift = 0
    for k in range(10):
        high = (8, 5, 10, 6, 9, 4, 7, 5, 8, 6)[k]
        y.body(f"t{k}", "block", 8, -6, role="crate", scale=10 * high, lift=lift, mass=(40, 15, 60, 25, 10, 35, 20, 50, 12, 30)[k])
        lift += high
    y.add("shelf", "ramp", -12, -6, role="wall", scale=10, lift=30)
    y.body("light", "block", -12, -6, role="crate", scale=40, lift=33, mass=4)
    for side, x in (("left", -15), ("right", -9)):
        y.add(side, "block", x, -6, role="wall", lift=60, scale=20)
        y.joint("light", side, kind="rope", y=40)
    y.add("latch", "block", -12, -6, role="wall", lift=490, scale=50)
    y.body("boulder", "ball", -12, -6, lift=450, mass=900, shape="ball")
    y.joint("boulder", "latch", kind="rope", y=100)
    y.ops += [dict(op="rule", index=0, event="time", count=1, action="hide", object=y.ids["latch"]), dict(op="rule", index=1, event="time", count=800, action="win")]


class Save:
    """The bodies, joints and contacts of a save. They are its last two systems."""

    def __init__(self, data):
        ties = len(data) - (8 + 1280*4 + 448*4 + 64*4)
        loose = ties - (128*144 + 16 + 768*8 + 2304*4)
        count, spare = struct.unpack_from("<II", data, ties)
        assert count <= 64 and spare == 0
        self.torn = [j for j in range(count) if struct.unpack_from("<I", data, ties + 8 + 1280*4 + 448*4 + 4*j)[0] & 1]
        rows = [struct.unpack_from("<14d8I", data, loose + 144*i) for i in range(128)]
        self.at = [r[:3] for r in rows if r[17]]       # in the order of the scene
        self.asleep = [r[14] >= 60 for r in rows if r[17]]
        self.contacts = [(k >> 24, k & 0xffffff) for k in struct.unpack_from("<768I", data, loose + 128*144 + 16) if k]


WAY = [dict(ticks=60), dict(ticks=190, z=-100), dict(ticks=120), dict(ticks=62, z=-100), dict(ticks=420, x=-100), dict(ticks=348)]


@unittest.skipUnless(NODE and all((SDK / "bin" / (name + project.EXT)).is_file() for name in ("parallax", "forge", "play")),
                     "Needs Node, bin/parallax, bin/play and bin/forge")
class Bodies(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        (self.work / "library").mkdir()
        for change in (patch.object(project, "render", lambda *a, **k: None),
                       patch.dict(os.environ, {"PARALLAX_PROJECTS": str(self.work / "library")})):
            change.start()
            self.addCleanup(change.stop)
        self.server = bridge.Server()
        self.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        self.root = self.work / "library/Yard"
        self.call("create", template="game", world="grid")
        self.call("model", models=MODELS)
        assets = self.call("inspect")["assets"]
        self.slots = {Path(a["model"]).name.split(".")[0].split("_")[0]: a["slot"] for a in assets}

    def call(self, name, /, **args):
        if name not in ("create", "inspect"):
            args.setdefault("revision", project.Project(self.root).revision)
        result = self.server.handle(tool(name, project="Yard", **args))["result"]
        self.assertFalse(result.get("isError"), result["content"][0]["text"][:600])
        return result["structuredContent"]

    def alike(self, way, moments):
        """The same ticks and the same saves on both hosts, and each goes on from the other's."""
        now = project.Project(self.root)
        payload, issues = game_tools.pack(SDK, now, self.work)
        self.assertEqual(issues, [])
        plan = self.work / "plan.json"
        plan.write_text(json.dumps(dict(steps=way)))
        worlds = project.world_module().folders(now)

        def play(*options):
            return game_tools.play(SDK, "replay", payload, plan, "--seed", 1, *worlds, *options)
        native = play("--trace", 1)
        web_export.build_game(SDK, now, payload, self.work / "web/index.html", "folder")
        for at in moments:
            play("--save-at", at, "--state", self.work / f"native-{at}.sav")
            answer = subprocess.run([NODE, "--no-addons", "--input-type=module", "-e", CAMPAIGN.replace(
                "for(const part of scene.levels)", "for(const part of (scene.levels??[scene]).filter(l=>l.land))"), self.work, plan, at],
                cwd=SDK, timeout=90, capture_output=True, text=True)
            self.assertEqual(answer.returncode, 0, answer.stderr[-1500:])
            report = json.loads(answer.stdout)
            for key in ("ticks", "status", "digest", "trace"):
                self.assertEqual(report[key], native[key], (at, key))
            self.assertEqual(play("--resume", self.work / f"wasm-{at}.sav")["digest"], native["digest"])
        return native

    def test_a_yard_of_loose_things_plays_alike_on_both_hosts(self):
        y = Yard(self.slots)
        fill(y)
        done = self.call("patch", operations=y.ops + y.joints)
        self.assertEqual(len(done["added_ids"]), len(y.ids))
        game = self.call("inspect")["game"]
        self.assertEqual((len(game["systems"]["bodies"]), len(game["systems"]["joints"])), (18, 16))
        native = self.alike(WAY, ("95", "300", "700"))
        self.assertEqual((native["ticks"], len(native["trace"])), (1200, 1201))

    def saved(self, way, at):
        """What the desktop player has at one tick."""
        payload, _ = game_tools.pack(SDK, project.Project(self.root), self.work)
        plan = self.work / "look.json"
        plan.write_text(json.dumps(dict(steps=way)))
        file = self.work / f"look-{at}.sav"
        game_tools.play(SDK, "replay", payload, plan, "--seed", 1, "--save-at", at, "--state", file)
        return Save(file.read_bytes())

    def test_a_rope_bridge_is_crossed_and_broken_alike_on_both_hosts(self):
        y = Yard(self.slots)
        rope_bridge(y)
        self.call("patch", operations=y.ops + y.joints)
        way = [dict(ticks=30), dict(ticks=270, x=-100), dict(ticks=700)]
        # The bridge carries the player and holds while the boulder falls.
        low, high = 300, 600
        self.assertEqual(self.saved(way, low).torn, [])
        self.assertEqual(len(self.saved(way, high).torn), 4)
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (low, middle) if self.saved(way, middle).torn else (middle, high)
        falling, rubble = self.saved(way, high + 40), self.saved(way, 900)
        self.assertGreater(min(p[1] for p in self.saved(way, high - 1).at[:9]), 1.0)
        self.assertLess(max(p[1] for p in rubble.at[:9]), 2.0)
        self.assertGreater(len(rubble.contacts), 5)
        # Saved on the bridge, as the first rope tears, in mid fall and in the rubble.
        native = self.alike(way, ("180", str(high), str(high + 40), "900"))
        self.assertGreater(native["at"]["y"], 25)
        print(f"bridge: first rope tears at {high}, all alike on both hosts, contacts {len(falling.contacts)} in the fall, {len(rubble.contacts)} in the rubble")

    def test_a_tower_stands_for_a_minute_and_a_fast_blow_stays_above_a_shelf(self):
        y = Yard(self.slots)
        tower(y)
        self.call("patch", operations=y.ops + y.joints)
        way = [dict(ticks=7200)]
        start, end = self.saved(way, 1), self.saved(way, 7199)
        drift = max(abs(a - b) for p, q in zip(start.at[:10], end.at[:10]) for a, b in zip(p, q))
        self.assertLess(drift, .01)
        # 900 kg at 45 m/s meet 4 kg over a shelf of 10 cm: no middle gets into the shelf, and nothing flies back up.
        for at in (232, 234, 235, 236, 237, 238, 240, 244, 250, 260, 270, 285, 300):
            crate, ball = self.saved(way, at).at[10:]
            for x, h, z in (crate, ball):
                self.assertFalse(abs(x + 12) < 2 and abs(z + 6) < .9 and h < 3.1, (at, x, h, z))
            self.assertLess(ball[1], 4.8 if at < 234 else 4.1, at)
        self.alike(way, ("236", "7000"))
        print(f"tower: {drift * 1000:.2f} mm in a minute, alike on both hosts")

    def test_loose_things_in_a_lock_float_alike_on_both_hosts(self):
        # A gate holds 3 m of water back and opens after a second: logs, a ball, a leaf, a tied raft, a sunk stone, a buoy on a rope.
        y = Yard(self.slots)
        y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
        y.ops += [dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0),
                  dict(op="rule", index=0, event="time", count=800, action="win")]
        y.add("basin", "block", 0, -6, role="zone")
        y.add("high", "block", -5, -6, role="zone")
        for k in range(3):
            y.add(f"gate{k}", "stone", 0, -8 + 2 * k, 4, role="door")
            y.ops.append(dict(op="rule", index=1 + k, event="time", count=1, action="open", object=y.ids[f"gate{k}"]))
        for k in range(4):
            y.body(f"log{k}", "block", -2 - k, -8 + k % 2, role="crate", lift=28, scale=60, mass=40 + 30 * k)
        y.body("ball", "ball", -3, -5, lift=28, mass=60, shape="ball")
        y.body("leaf", "block", -5, -4, lift=30, scale=80, mass=1)
        y.body("stone", "block", 3, -5, role="crate", mass=2600)
        y.body("buoy", "ball", 5, -8, scale=60, mass=20, shape="ball")
        y.joint("buoy", kind="rope", to_x=500, to_y=0, to_z=-800, length=80)
        for k in range(3):
            y.body(f"raft{k}", "plank", 2 + k, -4, lift=10, mass=60)
            if k:
                y.joint(f"raft{k}", f"raft{k - 1}", kind="hinge", x=-50, y=10, axis="z")
        y.ops += [dict(op="water", id=y.ids["basin"], part="basin", width=160, length=60, level=10),
                  dict(op="water", id=y.ids["high"], part="fill", level=30)]
        self.call("patch", operations=y.ops + y.joints)
        systems = self.call("inspect")["game"]["systems"]
        self.assertEqual((len(systems["bodies"]), len(systems["joints"]), len(systems["water"])), (11, 3, 2))
        native = self.alike([dict(ticks=400), dict(ticks=500, z=-100), dict(ticks=300)], ("170", "600"))
        self.assertEqual(native["ticks"], 1200)

    def test_rows_follow_copies_and_removed_placements(self):
        y = Yard(self.slots)
        fill(y)
        ids = dict(zip(y.ids, self.call("patch", operations=y.ops + y.joints)["added_ids"]))
        copied = self.call("patch", operations=[dict(op="copy", ids=[ids["gate"], ids["post"]], dx=12, dz=0)])["added_ids"]
        systems = self.call("inspect")["game"]["systems"]
        self.assertEqual((systems["joints"][-1]["a"], systems["joints"][-1]["b"]), tuple(copied))
        self.assertIn(copied[0], [r["id"] for r in systems["bodies"]])
        self.call("patch", operations=[dict(op="remove", id=ids["p4"])])
        systems = self.call("inspect")["game"]["systems"]
        self.assertEqual((len(systems["bodies"]), len(systems["joints"])), (18, 15))
        self.assertNotIn(ids["p4"], [r[k] for r in systems["joints"] for k in ("a", "b")])

    def test_full_tables_in_a_large_world_fit_the_browser(self):
        # 124 bodies and 64 joints, with scenery of squares below and between them: the deepest call and the largest save.
        y = Yard(self.slots)
        y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
        y.ops.append(dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0))
        y.ops.append(dict(op="rule", index=0, event="time", count=800, action="win"))
        for k in range(124):
            y.body(f"b{k}", "block" if k % 5 else "ball", k % 6 * 2 - 5, -4 - k // 6 % 5 * 2, lift=k // 30 * 11,
                   mass=10 + k % 40, shape="box" if k % 5 else "ball")
        for k in range(64):
            y.joint(f"b{k + 30}", f"b{k}", kind=("pin", "rope", "spring", "hinge")[k % 4], length=0, stiffness=4000, damping=60)
        for k in range(12):
            y.ops.append(dict(op="add", x=k * 1.7 - 9.5, z=-6.5 - k % 3, height=1, yaw=15 * k, slot=self.slots["stone"]))
        y.ops.append(dict(op="streaming", wake=32))
        self.call("patch", operations=y.ops + y.joints, large_world=True)
        native = self.alike([dict(ticks=100), dict(ticks=300, z=-100), dict(ticks=100, x=100, dash=True)], ("40", "333"))
        self.assertEqual(native["status"], "playing")


if __name__ == "__main__":
    unittest.main()
