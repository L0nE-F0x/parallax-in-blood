"""Own game code in the browser player: from project_code to what a player sees in Chrome.

Needs bin/play, Blood, clang, wasm-ld, Chrome and Playwright. The build takes a while."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_code_tools

SDK = Path(__file__).resolve().parents[1]
# Points for the first three seconds, and a mistake for who walks back and to the left.
CODE = test_code_tools.BONUS.replace("points(g.seconds)", "if g.seconds<=3 { 5 } else { 0 }").rstrip()[:-1] + """    if w.tick()>120 && keys.x < -60 && keys.z>60 { w.add_score([5i32,5][g.seconds.to_u64()+2]) }
}
"""


@unittest.skipUnless(os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT"), "Needs Chrome and Playwright")
class InThePage(unittest.TestCase):
    # The same projects and the same tools as in test_code_tools.py.
    setUpClass, tearDownClass = (classmethod(getattr(test_code_tools.CodeTests, name).__func__) for name in ("setUpClass", "tearDownClass"))
    setUp, said, called, write = (getattr(test_code_tools.CodeTests, name) for name in ("setUp", "said", "called", "write"))

    def test_its_rules_its_memory_and_its_mistake(self):
        made = self.write(game=CODE)
        self.assertTrue(made["ok"], made)
        self.assertTrue(self.called("code", action="build", code=made["code"])["built"])
        done = self.called("export", target="browser")
        self.assertTrue(done["checked"]["replayed"])
        with tempfile.TemporaryDirectory() as out:
            out = os.environ.get("PARALLAX_PICTURES", out)
            run = subprocess.run(["node", SDK / "browser/play/checks/code.cjs", self.library / done["player"], out], capture_output=True, text=True, timeout=200)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
