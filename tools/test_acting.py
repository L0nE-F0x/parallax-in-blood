"""Two people of different size in one scene, on both hosts: one gives the other a basket, they talk, one falls and gets up.

Needs what tools/test_bodies.py needs. The same ticks give the same digests on the desktop and in the browser, a save that is
made while the basket is between two pairs of hands goes on from either host, and the drawn hands are at the basket.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import project_mcp as project
import test_bodies
from test_bodies import SDK, Yard, box

Base = type("Base", (test_bodies.Bodies,), {name: None for name in dir(test_bodies.Bodies) if name.startswith("test_")})

END = 2400
TALL = {"kind": "humanoid", "name": "Rowan", "mood": "calm", "features": {"hair": "short", "outfit": "tunic"},
        "proportions": {"legs": 1.5, "arms": 1.3, "head": 0.75, "body": 1.2}}
SMALL = {"kind": "humanoid", "name": "Pip", "mood": "cheerful", "features": {"hair": "bob", "outfit": "overalls"},
         "proportions": {"legs": 0.7, "arms": 0.8, "head": 1.25, "width": 1.2}, "colors": {"outfit": "#c4553d", "hair": "#e0a040"}}
BASKET = {"name": "Basket", "parts": [{"shape": "box", "size": [.34, .2, .24], "color": "#b07a3c"},
                                      {"shape": "box", "size": [.36, .04, .26], "at": [0, .19, 0], "color": "#8a5a2a"}]}
STICK = {"name": "Stick", "parts": [{"shape": "cylinder", "size": [.05, .9, .05], "color": "#7a4f2c"}]}
# who, tenths of a second, what, and with what
DEEDS = [("tall", 0, "hold", dict(thing="basket", hand="both")), ("tall", 6, "say", dict(to="small", text=6, long=24)),
         ("tall", 24, "give", dict(thing="basket", to="small")), ("small", 62, "say", dict(to="tall", text=7, long=26)),
         ("small", 88, "put", dict(thing="basket", to="table")), ("tall", 90, "hold", dict(thing="stick", hand="right")),
         ("tall", 128, "fall", {}), ("small", 136, "say", dict(to="tall", text=8, long=20)), ("tall", 158, "rise", {}),
         ("small", 170, "look", dict(to="tall", long=25))]


class Acting(Base):
    def scene(self, eye=(2, 5, 180), fov=50, tall=2):
        """The player only looks on. Nobody but the two moves."""
        self.call("character", character=TALL)
        self.call("character", character=SMALL)
        self.call("model", models=[BASKET, STICK, box("Table", [1.2, 1, .7], "#94683a")])
        slots = {Path(a["model"]).name.split(".")[0].split("_")[0].lower(): a["slot"] for a in self.call("inspect")["assets"]}
        y = Yard(slots)
        y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
        y.ops += [dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0, camera="first_person", control="walk", camera_fov=fov, music="none"),
                  dict(op="edit", id=1, x=eye[0], z=eye[1], yaw=eye[2], height=tall)]
        y.add("tall", "rowan", 0, 0, 2, role="scenery", scale=92)
        y.add("small", "pip", 3, 0, 2, role="scenery", scale=62)
        y.add("basket", "basket", 0, 1, 1, role="scenery", scale=22)
        y.add("stick", "stick", 1, 1, 1, role="scenery", scale=90)
        y.add("table", "table", 4, -1, 1, role="wall", scale=60)
        y.ops += [dict(op="text", index=i, value=t) for i, t in enumerate(("Two people", "", "", "", "", "", "Would you carry this basket for me, please?",
                                                                              "Of course! I will put it over there.", "Oh no, are you all right?"))]
        y.ops.append(dict(op="rule", index=0, event="time", count=220, action="win"))
        for n, (who, at, does, more) in enumerate(DEEDS):
            row = {k: y.ids[v] if k in ("thing", "to") else v for k, v in more.items()}
            y.ops.append(dict(op="acting", index=n, who=y.ids[who], at=at, does=does, **row))
        y.ids = dict(zip(y.ids, self.call("patch", operations=y.ops)["added_ids"]))
        return y

    def test_two_people_act_alike_on_both_hosts(self):
        self.scene()
        # Held out, between both pairs of hands, on the table, lying and halfway up.
        self.alike([dict(ticks=END)], ("380", "470", "1250", "1700", "2050"))

    def test_a_copied_scene_has_its_own_people_and_things(self):
        y = self.scene()
        rows = self.call("inspect")["game"]["systems"]["acting"]
        cast = [y.ids[k] for k in ("tall", "small", "basket", "stick", "table")]
        new = dict(zip(cast, self.call("patch", operations=[dict(op="copy", ids=cast, dx=0, dz=-6)])["added_ids"]))
        both = self.call("inspect")["game"]["systems"]["acting"]
        self.assertEqual(both[:len(rows)], rows)
        self.assertEqual(both[len(rows):], [{**r, **{k: new.get(r[k], r[k]) for k in ("who", "thing", "to")}} for r in rows])
        # Somebody who is copied alone goes on with the things and the people that were not.
        alone = self.call("patch", operations=[dict(op="copy", ids=[y.ids["small"]], dx=3, dz=3)])["added_ids"][0]
        more = self.call("inspect")["game"]["systems"]["acting"][len(both):]
        self.assertEqual({(r["thing"], r["to"]) for r in more if r["who"] == alone},
                         {(r["thing"], r["to"]) for r in rows if r["who"] == y.ids["small"]})
        # Without the one who acts, the rows are gone too.
        self.call("patch", operations=[dict(op="remove", id=alone)])
        self.assertEqual(self.call("inspect")["game"]["systems"]["acting"], both)


if __name__ == "__main__":
    unittest.main()
