"""Wind in trees: one operation for one model, the same game with and without it, and the same trees move in all three
players. The pictures need a GPU and Chrome.

    PARALLAX_MCP_GL_TEST=1 python3 -B tools/test_wind.py -v
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import game_tools  # noqa: E402
import project_mcp  # noqa: E402
from test_game_mcp import GameCase, GL  # noqa: E402

SIZE = (960, 540)
# Of the start of Beacon Valley: the crown at the right, the shadow of the house, sunny grass, and the roof of that house.
CROWN, SHADE, SUN, ROOF = (890, 50, 955, 68), (610, 212, 690, 232), (90, 300, 200, 340), (725, 95, 790, 120)


def middle(rows, box):
    """Mean brightness of a box of the picture."""
    left, top, right, low = box
    return sum(sum(rows[(y * SIZE[0] + left) * 3:(y * SIZE[0] + right) * 3]) for y in range(top, low)) / 3 / (right - left) / (low - top)


def apart(a, b, box):
    """Mean difference of two pictures in a box."""
    left, top, right, low = box
    rows = (slice((y * SIZE[0] + left) * 3, (y * SIZE[0] + right) * 3) for y in range(top, low))
    return sum(abs(p - q) for row in rows for p, q in zip(a[row], b[row])) / 3 / (right - left) / (low - top)


class Wind(GameCase):
    def test_one_operation_decides_for_a_model(self):
        rev = self.base["revision"]
        done = self.call("patch", revision=rev, operations=[dict(op="sway", index=0, slot=0, amount=0)])
        self.assertEqual(self.call("inspect")["game"]["systems"]["sway"], [dict(slot=0, amount=0)])
        for wrong in (dict(slot=0, amount=301), dict(slot=-1), dict(slot=0, amount=-1)):
            self.refuse("patch", revision=done["revision"], operations=[dict(op="sway", index=0, **wrong)])
        self.assertIn("sway", json.dumps(self.call("inspect", operation="sway")))

    @unittest.skipUnless(GL, "Set PARALLAX_MCP_GL_TEST=1")
    def test_the_trees_of_the_valley_move_in_every_player(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Beacon_Valley"
            subprocess.run([sys.executable, "-I", "-B", "tools/px.py", "new", root, "--template", "valley", "--world", "grid"],
                           cwd=ROOT, check=True, capture_output=True, timeout=120)
            project, plan = project_mcp.Project(root.resolve()), Path(tmp) / "plan.json"
            plan.write_text(json.dumps({"steps": [{"ticks": 400}]}))
            payload, found = game_tools.pack(ROOT, project, Path(tmp))
            self.assertEqual(found, [])
            digests, house = set(), {}
            for host in ("native", "webgl2", "webgpu"):
                if host == "native":
                    shots = game_tools.native_frames(ROOT, project, payload, plan, 1, ["300", "330"], SIZE, Path(tmp))
                else:
                    shots = game_tools.browser_frames(ROOT, project, payload, plan, 1, ["300", "330"], SIZE, Path(tmp), backend=host)
                digests.add(tuple(row["digest"] for row, _ in shots))
                a, b = (project_mcp.review.rgb(image, *SIZE) for _, image in shots)
                with self.subTest(host=host):
                    self.assertGreater(apart(a, b, CROWN), 3 * apart(a, b, ROOF) + 1, "the crown stands still")
                    house[host] = middle(a, SHADE) / middle(a, SUN)
                    self.assertLess(house[host], .85, "the house casts no shadow")
            self.assertEqual(len(digests), 1)
            self.assertLess(max(house.values()) - min(house.values()), .12, house)


if __name__ == "__main__":
    unittest.main()
