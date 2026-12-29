"""Guest tool tests. The end-to-end case requires the pinned compiler and wasm-ld."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


class Builder(unittest.TestCase):
    def setUp(self):
        # Keep scratch under this checkout when TMPDIR is not explicitly set.
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.getenv("TMPDIR") or ROOT)))
        self.source = self.tmp / "source"
        self.source.mkdir()
        self.output = self.tmp / "module.wasm"
        shutil.copyfile(ROOT / "relay/package.blood", self.source / "package.blood")

    def invoke(self, *args, error=None):
        result = subprocess.run([sys.executable, "-I", "-B", ROOT / "build.py", self.source,
                                 "--scratch", self.tmp, "--out", self.output, *args],
                                text=True, capture_output=True, timeout=200)
        if error is not None:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_trust_and_paths(self):
        self.invoke(error="--trust-source")
        self.output.write_bytes(b"unrelated")
        self.invoke("--trust-source", error="unused .wasm")
        self.assertEqual(self.output.read_bytes(), b"unrelated")
        self.output.unlink()
        (self.source / "game.blood").symlink_to(ROOT / "relay/game.blood")
        self.invoke("--trust-source", error="regular")
        self.assertFalse(self.output.exists())

    def test_bad_snapshots_leave_last_tick_and_restart_recovers(self):
        # Source supplied by this test. Each mode violates one output invariant.
        (self.source / "game.blood").write_text("""namespace guest
@repr(C) @derive(Copy)
pub struct Game { ready: u32 = 0 }
priv fn begin(mut s: State) -> bool {
    s.health = 1
    true
}
priv fn update(mut s: State, key: Controls) {
    s.objects[0].x += key.x
    if s.tick == 2 {
        if s.seed == 1 { s.count = 129 }
        if s.seed == 2 { s.event_count = 33 }
        if s.seed == 3 { s.status = 123 }
        if s.seed == 4 { s.objects[0].scale = 0.0 }
        if s.seed == 5 { s.objects[1].id = s.objects[0].id }
        if s.seed == 6 { s.objects[1].z = 200000.0 }
        if s.seed == 7 { s.tick = 0 }
        if s.seed == 8 {
            s.events[0].code = 256
            s.event_count = 1
        }
    }
}
""", encoding="utf8")
        report = self.invoke("--trust-source")
        self.assertEqual(report["abi"], 1)
        self.assertEqual(report["size"], self.output.stat().st_size)
        script = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {initGuest,Guest} from './host.js';
const module=initGuest(readFileSync(process.argv[1]));
const run=new Guest(module,[{id:1,x:0,z:1,kind:1},{id:2,x:1,z:1,kind:255}]);
for (let seed=1;seed<=8;seed++) {
  run.restart(seed);
  assert.throws(()=>run.step(1/30,{x:1}),/Parallax guest/);
  assert.equal(run.tick,1);
  assert.equal(run.objects[0].x,1);
  assert.equal(run.objects[1].kind,255);
  assert.throws(()=>run.step(1/120),/restart required/);
}
run.restart(0);
run.step(1/30,{x:-1});
assert.equal(run.tick,4);
assert.equal(run.objects[0].x,-4);
run.dispose();
"""
        subprocess.run(["node", "--no-addons", "--input-type=module", "-e", script, self.output],
                       cwd=ROOT, check=True, timeout=15)


if __name__ == "__main__":
    unittest.main()
