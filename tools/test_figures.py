"""Tuning of a character with legs through the project tools: rows follow their placement and leave no trace behind."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_game_mcp import GameCase  # noqa: E402


class FigureTests(GameCase):
    def rows(self):
        return self.call("inspect")["game"].get("systems", {}).get("figure", [])

    def test_rows_follow_copies_removal_and_revert(self):
        before = self.scene.read_bytes()
        self.assertNotIn(b"@figure", before)
        first = self.patch({"op": "add", "slot": 0, "x": 3, "z": 0, "yaw": 0, "height": 2},
                           {"op": "figure", "id": -1, "stride": 130, "look_at": -1})
        one = first["added_ids"][0]
        row, = self.rows()
        self.assertEqual((row["id"], row["stride"], row["look_at"], row["on"], row["hips"]), (one, 130, one, True, 45))
        two = self.patch({"op": "copy", "ids": [one], "dx": 2})["added_ids"][0]
        self.assertEqual([(r["id"], r["stride"], r["look_at"]) for r in self.rows()], [(one, 130, one), (two, 130, two)])
        self.patch({"op": "figure", "id": two, "on": False})
        self.assertEqual([(r["on"], r["stride"]) for r in self.rows()], [(True, 130), (False, 130)])
        self.patch({"op": "remove", "id": one})
        self.assertEqual([r["id"] for r in self.rows()], [two])
        self.patch({"op": "figure", "id": two, "remove": True})
        self.assertEqual(self.rows(), [])
        self.assertNotIn(b"@figure", self.scene.read_bytes())
        self.call("revert", snapshot=first["snapshot"], revision=self.call("inspect")["revision"])
        # All but the next free ID, which never goes back.
        self.assertEqual(self.scene.read_bytes().splitlines()[2:], before.splitlines()[2:])

    def test_a_row_of_an_older_version_gets_the_later_fields(self):
        self.patch({"op": "figure", "id": 1, "stride": 130, "life": 30, "blink": False, "springs": 200, "blend": 0, "layers": False})
        row, = self.rows()
        self.assertEqual([row[k] for k in ("life", "blink", "springs", "blend", "layers")], [30, False, 200, 0, False])
        lines = self.scene.read_text().split("\n")
        at = next(i for i, line in enumerate(lines) if line.startswith("@figure")) + 1
        lines[at] = " ".join(lines[at].split(" ")[:11])
        self.scene.write_text("\n".join(lines))
        row, = self.rows()
        self.assertEqual([row[k] for k in ("stride", "life", "blink", "springs", "blend", "layers")], [130, 100, True, 100, 100, True])
        self.patch({"op": "figure", "id": 1, "lean": 50})
        self.assertEqual((self.rows()[0]["lean"], self.rows()[0]["springs"]), (50, 100))

    def test_what_cannot_be_tuned_is_refused(self):
        revision = self.call("inspect")["revision"]
        for row in ({"id": 9999}, {"id": 1, "stride": 20}, {"id": 1, "hips": 90}, {"id": 1, "knees": 1}):
            self.refuse("patch", revision=revision, operations=[{"op": "figure", **row}])

    def test_tuning_never_changes_the_play(self):
        plan = {"steps": [{"ticks": 120, "x": 100}, {"ticks": 60, "z": -100}]}

        def digest():
            return self.call("replay", revision=self.call("inspect")["revision"], plan=plan)["digest"]
        ident = self.call("inspect")["game"]["components"][0]["id"]
        plain = digest()
        self.patch({"op": "figure", "id": ident, "stride": 60, "lean": 300, "landing": 300})
        self.assertEqual(digest(), plain)


if __name__ == "__main__":
    unittest.main()
