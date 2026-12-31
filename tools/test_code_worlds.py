"""Own game code in a large world with hills: bin/play, the module of a page and the desktop player play the same run,
while the code asks for land near and far, and a save goes on in each of them.
Needs bin/play, Blood, clang, wasm-ld and node. The desktop part needs bin/parallax. The first build takes a while."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_code
import game_tools
import project_mcp as project
import test_world_tools
import web_export

SDK = test_world_tools.SDK
NODE = shutil.which("node")
CODE = """namespace game

@derive(bind.Pack)
pub struct Game { pub start:f64 = 0.0, pub near:f64 = 0.0, pub far:f64 = 0.0, pub bodies:u32 = 0, pub gems:i32 = 0, pub guide:i32 = 0 }

/// The game stands on its hills already.
pub fn begin(mut w:play.World,mut g:Game,level:u32) {
    let p=w.player()
    g.start=w.ground(p.x,p.z)
    if (p.y-g.start).abs()>1.0 { w.lose() }
}

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    let was=w.player()
    g.near+=w.ground(was.x,was.z)
    w.step(keys)
    let p=w.player()
    for b in w.scenery(p.x,p.z,12.0) { g.bodies+=1; g.near+=b.y+b.tall }
    if w.every(40) {
        // Beyond everything that a host has loaded for our own rules.
        let (x,z)=play.along(w.seconds()*50.0,400.0)
        g.far+=w.ground(p.x+x,p.z+z)
        for b in w.scenery(p.x+x,p.z+z,30.0) { g.far+=b.radius }
    }
    for e in w.events() { if e.code==play.EVENT_COLLECT { g.gems+=1 } }
    for t in w.near(p.x,p.z,40.0) {
        if t.role==play.ENEMY && w.every(2) { let _=w.walk(t.id,p.x+3.0,p.z,2.0) }
    }
    if w.every(60) { w.add_score(1) }
}
"""
# The page asks for squares one by one, as they are missing. No square is there before.
PAGE = r"""
import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {replay} from './browser/play/replay.mjs';
import {initPlay} from './browser/play/host.js';
import {openWorld} from './browser/play/world.js';
const [dir,planFile,at]=process.argv.slice(1);
const read=file=>new Uint8Array(readFileSync(join(dir,'web',file)));
const data=file=>JSON.parse(Buffer.from(read(file)));
const scene=data(data('parallax-web.json').scene);
const land=await openWorld(scene.land,{read});await land.whole();
const game=read(scene.payload),plan=JSON.parse(readFileSync(planFile));
const run=options=>replay(initPlay(read(scene.wasm)),game,plan,{worlds:[land],seed:1,...options});
const {saved,report}=run({saveAt:at,trace:100});
writeFileSync(join(dir,'wasm.sav'),saved);
report.resumed=run({resume:new Uint8Array(readFileSync(join(dir,'native.sav')))}).report.digest;
console.log(JSON.stringify(report));
"""


@unittest.skipUnless(NODE and not game_code.missing_tools(), "Needs node, Blood, clang and wasm-ld")
class CodeInWorlds(unittest.TestCase):
    called, said = (getattr(test_world_tools.WorldTests, name) for name in ("called", "said"))

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.work = Path(folder.name)
        cls.library = cls.work / "library"
        cls.library.mkdir()
        cls.enterClassContext(mock.patch.object(project, "render", lambda *a, **k: None))
        cls.enterClassContext(mock.patch.dict(os.environ, PARALLAX_PROJECTS=str(cls.library), XDG_DATA_HOME=str(cls.work / "data")))
        cls.server = test_world_tools.bridge.Server()
        cls.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        self = cls()
        self.called("create", template="wide", world="grid")
        cls.root = cls.library / "Wide"
        self.called("patch", operations=[
            {"op": "land", "do": "noise", "x": 0, "z": 0, "radius": 500, "height": 7, "size": 90, "falloff": .3},
            {"op": "add", "slot": 0, "x": 0, "z": 700, "height": 1, "yaw": 0},
            {"op": "component", "id": -1, "role": "enemy", "flags": ["template"], "value": 1, "health": 3},
            {"op": "streaming", "wake": 40}])
        now = project.Project(cls.root)
        template = max(p["id"] for p in now.scene.instances if p["id"] < 100000)
        self.called("patch", operations=[{"op": "add", "slot": 0, "x": 12 * i - 60, "z": 15 * (i % 4) - 30, "height": 1, "yaw": 0,
                                          "acts": template} for i in range(12)])
        made = self.called("code", action="write", files=[{"name": "game.blood", "text": CODE}])
        cls.assertTrue(self, made["ok"], made)
        cls.assertTrue(self, self.called("code", action="build", code=made["code"])["built"])
        now = project.Project(cls.root)
        cls.payload, issues = game_tools.pack(SDK, now, cls.work)
        cls.assertEqual(self, issues, [])
        cls.worlds = project.world_module().folders(now)
        cls.built = project.code_module().built(SDK, now)
        cls.plan = cls.work / "plan.json"
        cls.plan.write_text(json.dumps({"steps": [
            {"ticks": 200}, {"ticks": 700, "x": 100}, {"ticks": 500, "z": -100}, {"ticks": 900, "x": -100, "z": -20}, {"ticks": 300, "x": 50, "z": 100}]}))

    def native(self, *options, program=None):
        done = subprocess.run([str(a) for a in (program or self.built["play"], "replay", *self.worlds, self.payload, self.plan, "--seed", 1, *options)],
                              capture_output=True, text=True, timeout=100)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        return json.loads(done.stdout)

    def test_the_page_waits_for_squares_and_plays_the_same_run(self):
        want = self.native("--trace", 100)
        self.assertEqual((want["status"], want["ticks"]), ("playing", 2600))
        self.native("--save-at", 1301, "--state", self.work / "native.sav")
        # The code has met land, bodies and what acts, near and far.
        start, near, far, bodies = struct.unpack_from("<dddI", (self.work / "native.sav").read_bytes()[-65536:])
        self.assertTrue(start and near and far and bodies > 1000, (start, near, far, bodies))
        web_export.build_game(SDK, project.Project(self.root), self.payload, self.work / "web/index.html", "folder")
        done = subprocess.run([NODE, "--no-addons", "--input-type=module", "-e", PAGE, self.work, self.plan, "1301"],
                              cwd=SDK, capture_output=True, text=True, timeout=100)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        page = json.loads(done.stdout)
        self.assertEqual(page["trace"], want["trace"])
        for key in ("status", "ticks", "score", "at", "digest"):
            self.assertEqual(page[key], want[key], key)
        self.assertEqual(page["resumed"], want["digest"])
        self.assertEqual((self.work / "wasm.sav").read_bytes(), (self.work / "native.sav").read_bytes())
        self.assertEqual(self.native("--resume", self.work / "wasm.sav")["digest"], want["digest"])

    def test_code_that_does_nothing_changes_nothing(self):
        """The rules with a land that is lent to code are the rules of a game without code."""
        folder = self.work / "quiet"
        (folder / "game").mkdir(parents=True)
        (folder / "game/game.blood").write_text("namespace game\n\n@derive(bind.Pack)\npub struct Game { pub nothing:bool = false }\n\n"
                                                "pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) { w.step(keys) }\n")
        made = game_code.build(SDK, folder, self.work / "quiet-cache")
        self.assertTrue(made["ok"], made["errors"])
        quiet, plain, own = self.native(program=made["play"]), self.native(program=SDK / "bin/play"), self.native()
        for report in (quiet, plain):       # a hit has its cause only without code, and the digest covers what code remembers
            report.pop("digest")
            report["hurt"] = [{k: hit[k] for k in ("tick", "id", "x", "y", "z")} for hit in report["hurt"]]
        self.assertEqual(quiet, plain)
        self.assertGreater(own["score"], plain["score"])

    @unittest.skipUnless((SDK / "bin/parallax").is_file(), "Needs bin/parallax")
    def test_a_replay_with_own_code_can_be_heard(self):
        """The preview compares its digest with the one of bin/play."""
        steps = json.loads(self.plan.read_text())["steps"]
        report = self.called("replay", plan={"steps": steps}, seed=1, audio={"from": 200, "ticks": 360}, moments=["end"])["audio"]
        self.assertEqual((report["run_ticks"], report["digest"]), (2600, self.native()["digest"]))
        self.assertNotIn("silence", report)

    @unittest.skipUnless(sys.platform.startswith("linux") and (SDK / "bin/parallax").is_file(), "Needs bin/parallax")
    def test_the_desktop_player_reads_squares_as_it_goes(self):
        want = self.native()
        out = Path(os.environ.get("PARALLAX_PICTURES", self.work / "film"))
        out.mkdir(exist_ok=True)
        env = {**os.environ, "SDL_VIDEODRIVER": "offscreen", "SDL_AUDIODRIVER": "dummy"}
        done = subprocess.run([str(a) for a in (SDK / "bin/parallax", "--game-replay", self.root, "--plan", self.plan, "--frames", "title,1200,end",
                               "--out", out, "--size", "800x450", "--seed", 1)], cwd=SDK, env=env, capture_output=True, text=True, timeout=170)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        got = json.loads(done.stdout)
        self.assertEqual([got[k] for k in ("status", "ticks", "score", "digest")], [want[k] for k in ("status", "ticks", "score", "digest")])


if __name__ == "__main__":
    unittest.main()
