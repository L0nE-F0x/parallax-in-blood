"""project_code over MCP: own rules in Blood. Needs bin/play, Blood, clang and wasm-ld. Builds take a while."""
import json
import os
import re
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import code_tools
import game_code
import game_tools
import parallax_mcp as bridge
import project_mcp as project

SDK = Path(__file__).resolve().parents[1]
BONUS = """namespace game

/// Every second there is a point for being alive, and the clock is part of the save.
@derive(bind.Pack)
pub struct Game { pub seconds:i32 = 0 }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    if w.every(120) { g.seconds+=1; w.add_score(points(g.seconds)) }
}
"""
POINTS = """namespace game

pub fn points(second:i32) -> i32 { if second<=3 { 5 } else { 0 } }

test "three seconds give points" { assert points(3)==5 && points(4)==0 }
"""
STOPS = BONUS.replace("points(g.seconds)", "[5i32,5][g.seconds.to_u64()]")


def served(program, worlds, game, levels, seed=1, stack=4 << 20):
    """Play over the pipe of play/wire.blood like Studio does, one (ticks, x, z, buttons) per level.
    Every card saves the start of the next level and loads it: (level reached, digest)."""
    import resource
    most = resource.getrlimit(resource.RLIMIT_STACK)[1]
    child = subprocess.Popen([program, "serve", *worlds], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_STACK, (stack, most)))

    def ask(what, a=0, b=0, c=0, more=b""):
        child.stdin.write(struct.pack("<4I", what, a & 0xffffffff, len(more) if more else b & 0xffffffff, c) + more)
        child.stdin.flush()
        head = child.stdout.read(16)
        if len(head) < 16:
            raise AssertionError(f"The process ended: {child.wait(10)} {child.stderr.read(600)}")
        _, fine, size, _ = struct.unpack("<4I", head)
        body = child.stdout.read(size)
        if not fine:
            raise AssertionError(body.decode())
        return body

    try:
        state = ask(1, seed, c=1, more=game)
        for level, (ticks, x, z, buttons) in enumerate(levels, 1):
            for _ in range(ticks):
                state = ask(2, x, z, buttons)
                if struct.unpack_from("<I", state, 4)[0]:       # won or lost
                    break
            if struct.unpack_from("<I", state, 4)[0] != 1 or level == len(levels):
                break
            card = ask(5)
            ask(4, 1, more=card)                                # a look leaves the won game alone
            state = ask(4, more=card)
            assert ask(3) == card and ask(6, seed)[:-8] == state[:-8]
        return level, f"{struct.unpack('<Q', state[-8:])[0]:016x}"
    finally:
        child.stdin.close()
        child.stdout.close()
        child.stderr.close()
        child.kill()
        child.wait()


@unittest.skipUnless((SDK / "bin" / ("play" + project.EXT)).is_file() and not game_code.missing_tools(), "Needs bin/play, Blood, clang and wasm-ld")
class CodeTests(unittest.TestCase):
    def test_the_page_finds_all_it_needs_in_the_module_with_own_code(self):
        sdk = Path(__file__).resolve().parents[1]
        page = (sdk / "browser/play/host.js").read_text()
        needed = set(re.findall(r"\['(px_[a-z_]+)',\d+\]", next(line for line in page.splitlines() if "names=[[" in line)))
        self.assertGreater(len(needed), 10)
        for module in ("playweb", "codeweb"):
            self.assertLessEqual(needed, set(re.findall(r'@export\("(px_[a-z_]+)"\)', (sdk / module / "exports.blood").read_text())), module)

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.library = Path(cls.folder.name) / "library"
        cls.library.mkdir()
        cls.env = patch.dict(os.environ, {"PARALLAX_PROJECTS": str(cls.library),
                                           # A build leaves a note here for the players. The real folder stays out of it.
                                           "XDG_DATA_HOME": str(Path(cls.folder.name) / "data")})
        cls.env.start()
        cls.drawn = patch.object(project, "render", lambda *a, **k: None)
        cls.drawn.start()
        cls.server = bridge.Server()
        cls.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})

    @classmethod
    def tearDownClass(cls):
        cls.drawn.stop()
        cls.env.stop()
        cls.folder.cleanup()

    def setUp(self):
        self.name = self.id().rsplit("_", 1)[1].title()
        self.called("create", template="game")
        self.root = self.library / self.name

    def said(self, tool, **args):
        if tool == "export":
            args["revision"] = project.Project(self.root).revision
        return self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": "project_" + tool, "arguments": {"project": self.name, **args}}})["result"]

    def called(self, tool, **args):
        result = self.said(tool, **args)
        self.assertFalse(result.get("isError"), result["content"][0].get("text", "")[:900])
        return result["structuredContent"]

    def refused(self, tool, **args):
        result = self.said(tool, **args)
        self.assertTrue(result.get("isError"), result)
        return result["content"][0]["text"]

    def write(self, code=None, **files):
        return self.called("code", action="write", files=[{"name": f"{k}.blood", **({"text": v} if v is not None else {})} for k, v in files.items()],
                           **({"code": code} if code else {}))

    def test_from_the_first_line_to_the_rules(self):
        first = self.called("code", action="read")
        self.assertEqual((first["code"], first["files"], first["built"]), (None, {}, False))
        self.assertIn("pub fn tick", first["message"])
        plain = self.called("replay", pilot="expert", include_image=False)
        self.assertNotIn("code", self.called("inspect"))

        # The compiler's answer names the place, and what was written stays, as in an editor.
        made = self.write(game=BONUS)
        self.assertFalse(made["ok"])
        self.assertEqual((made["errors"][0]["file"], made["errors"][0]["line"]), ("game/game.blood", 9))
        self.assertIn("game/game.blood:9", " ".join(i["message"] for i in self.called("check")["issues"]))
        made = self.write(made["code"], points=POINTS)
        self.assertEqual((made["ok"], made["built"], made["files"]), (True, False, {"game.blood": 10, "points.blood": 5}))
        meta = self.called("inspect")["code"]
        self.assertEqual(meta["hash"], made["code"])
        self.assertEqual(meta["save_format"], made["save_format"])
        self.assertEqual((meta["save_format"]["version"], meta["save_format"]["migrate"]), (0, False))
        self.assertEqual(meta["save_format"]["layout"] % 2, 1)

        # Nothing runs the code, and nothing leaves it out in silence, before it was built.
        check = self.called("check")
        self.assertTrue(check["ok"])
        self.assertIn("not built yet", " ".join(w["message"] for w in check["warnings"]))
        for tool, args in (("replay", {"pilot": "expert"}), ("playtest", {}), ("export", {"target": "browser"})):
            self.assertIn("action=build", self.refused(tool, **args))
        self.assertIn("not what you saw", self.refused("code", action="build", code="0" * 64))
        built = self.called("code", action="build", code=made["code"])
        self.assertEqual((built["ok"], built["built"], built["tests"]), (True, True, 1))

        # Three seconds give 15 points.
        own = self.called("replay", plan={"steps": [{"ticks": 600}]}, include_image=False)
        with patch.object(code_tools, "built", lambda *_: None):
            bare = self.called("replay", plan={"steps": [{"ticks": 600}]}, include_image=False)
        self.assertEqual(own["score"], bare["score"] + 15)
        self.assertNotEqual(own["digest"], bare["digest"])
        # Observe the actual game, including its private seconds counter, on either side of a save.
        plan = {"steps": [{"ticks": 600}]}
        page = self.called("replay", plan=plan, include_image=False,
                           inspect={"from": 119, "count": 3, "resume_at": 119})["inspect"]
        self.assertEqual(page["digest"], own["digest"])
        self.assertEqual([r["score"] for r in page["rows"]], [0, 5, 5])
        self.assertEqual(page["comparison"], {"mode": "resume", "from": 119, "through": 600, "same_state": True})
        self.assertGreater(page["checkpoint"]["bytes"], 65536)
        start = self.called("replay", plan=plan, include_image=False,
                            inspect={"from": 0, "compare": plan})["inspect"]
        self.assertEqual(start["comparison"], {"mode": "plan", "from": 0, "through": 600, "same_state": True})
        self.assertIsNone(start["rows"][0]["input"])
        self.assertEqual(start["rows"][0]["game_bytes"], 1)  # bind.Pack encodes zero in one byte
        self.assertNotIn("game_change", start["rows"][0])
        self.assertEqual(page["rows"][1]["game_change"]["field"], "game.bytes[0]")
        self.assertNotIn("game_change", page["rows"][2])
        self.assertEqual(plain["status"], self.called("replay", pilot="expert", include_image=False)["status"])
        played = self.called("playtest", styles=["expert"], seeds=1)
        self.assertIn("expert", played["styles"])

        # A desktop player that cannot run the code would show another game.
        self.enterContext(patch.object(code_tools, "DESKTOP", False))
        self.assertIn("target=browser", self.refused("export"))
        with patch.object(game_tools, "browser_frames", lambda *a: (_ for _ in ()).throw(ValueError("browser asked"))):
            self.assertIn("browser asked", self.refused("replay", plan={"steps": [{"ticks": 60}]}))

        # A change of one byte is other code.
        after = self.write(made["code"], points=POINTS.replace("<=3 { 5 }", "<=3 { 6 }"))
        self.assertTrue(after["ok"])
        self.assertIn("action=build", self.refused("replay", pilot="expert"))
        self.assertIn("action=build", self.refused("replay", plan=plan, inspect={"from": 1}, include_image=False))
        failed = self.called("code", action="build", code=after["code"])
        self.assertFalse(failed["ok"])
        self.assertEqual(failed["errors"][0]["file"], "game/points.blood")
        self.assertFalse(failed["built"])
        # Back to what was built: it runs at once.
        back = self.called("code", action="restore", code=after["code"], token=after["before"])
        self.assertEqual((back["code"], back["built"]), (made["code"], True))
        self.assertEqual(self.called("replay", plan={"steps": [{"ticks": 600}]}, include_image=False)["digest"], own["digest"])

    def test_a_game_with_its_own_code_gets_no_claims(self):
        n = len(self.called("inspect")["game"]["rules"])
        ticket = [{"op": "game", "win": []}, {"op": "rule", "index": n, "event": "has_a", "count": 5, "action": "win"}]
        self.assertEqual([i["code"] for i in self.called("check", operations=ticket)["issues"]], ["unwinnable"])
        self.assertTrue(self.write(game=BONUS, points=POINTS)["ok"])
        self.assertEqual(self.called("check", operations=ticket)["issues"], [])
        # Checking does not grant permission to run the files.
        ops = [dict(op="game", win=[]), dict(op="add", name="Door", x=3, z=3, height=2, yaw=0, slot=4),
               dict(op="component", id=-1, role="door")]
        report = self.called("check", operations=ops)
        self.assertEqual(report["issues"], [])
        advice = {r["code"]: r["message"] for r in report["warnings"] if r.get("verify_code")}
        self.assertIn("w.win()", advice["no_win"])
        self.assertIn("w.open(", advice["door_never_opens"])
        self.assertIn("action=build", self.refused("replay", operations=ops, plan={"steps": [{"ticks": 8}]}, include_image=False))
        self.assertFalse(self.called("code", action="read")["built"])

    def check_card(self, plan, after, want):
        who = "both" if os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT") else "native"
        page = self.called("replay", host=who, seed=1, plan=plan, include_image=False,
                           inspect={"card_after": after})["inspect"]
        save = page["checkpoint"]
        self.assertEqual((save["level"], save["tick"], save["format"]), (after + 1, 0, "PXSAVE05"))
        self.assertEqual(save["prior_ticks"], sum(row["ticks"] for row in want["levels"][:after]))
        self.assertEqual(save["prior_score"], sum(row["score"] for row in want["levels"][:after]))
        self.assertEqual(save["digest"], save["restored"])
        self.assertTrue(page["comparison"]["same_state"])
        self.assertEqual(page["comparison"]["after"], want["digest"])
        if who == "both":
            self.assertTrue(all(save["browser"][k] for k in ("same_bytes", "same_state", "same_restart")), page)

    def test_an_authored_route_uses_the_game_on_every_level(self):
        from test_game_code import COURSE
        # Only a player who holds action at the end of the count wins.
        text = COURSE.replace("{ w.win() }", "{ if keys.action { w.win() } else { w.lose() } }")
        for name in ("Valley", "Peak"):
            self.called("level", action="copy", level=1, name=name, revision=self.called("inspect")["revision"])
        made = self.write(game=text)
        self.assertTrue(made["ok"], made)
        self.assertTrue(self.called("code", action="build", code=made["code"])["built"])
        self.assertTrue(self.called("check")["ok"])
        good = {"levels": [{"steps": [{"ticks": 110, "action": True}]}]*3, "status": "won", "min_score": 6384}
        bad = {"levels": good["levels"][:1] + [{"steps": [{"ticks": 110}]}], "status": "lost"}
        def play(plan):
            return self.called("replay", plan=plan, seed=1, include_image=False)

        lost = play(bad)
        self.assertEqual((lost["level"], lost["status"], lost["as_planned"]), (2, "lost", True))
        want = play(good)
        for after in (1, 2):
            self.check_card(good, after, want)
        self.check_card(bad, 1, lost)
        self.assertIn("No card", self.refused("replay", plan=bad, inspect={"card_after": 2}, include_image=False))
        self.assertEqual((want["ticks"], want["score"], want["as_planned"]), (288, 6384, True))
        self.assertIn("status=lost", self.refused("export", target="browser", replay={**bad, "status": "won"}))
        targets = [dict(target="browser", format="folder")]
        if os.environ.get("PARALLAX_MCP_GL_TEST") == "1":
            targets += [dict(target="native", host=host) for host in ("c", "blood")]
        for args in targets:
            with self.subTest(**args):
                done = self.called("export", replay=good, **args)
                for key in ("score", "status", "ticks", "digest"):
                    self.assertEqual(done["checked"][key], want[key])
                self.assertEqual(done["checked"]["gate"], {"status": "won", "min_score": 6384})
        # Compile failure leaves the previously approved code recoverable.
        broken = self.write(made["code"], game=text.replace("w.step(keys)", "w.stpe(keys)"))
        self.assertFalse(broken["ok"])
        self.assertIn("build", self.refused("replay", plan=good, include_image=False))
        back = self.called("code", action="restore", code=broken["code"], token=broken["before"])
        self.assertEqual((back["code"], back["built"]), (made["code"], True))
        self.assertEqual(play(good)["digest"], want["digest"])

    def test_own_progress_waits_for_the_right_land_on_every_arrival(self):
        from test_game_code import COURSE
        # Level two is a plain scene. A missing, stale or double-applied
        # first tick would either lose immediately or change the score.
        text = COURSE.replace("    g.level=level.to_i32()", """    let p=w.player()
    let ground=w.ground(p.x,p.z)
    let height=if level==2 { 0.0 } else { level.to_f64() }
    if (ground-height).abs()>0.125 || (p.y-ground).abs()>1.0 { w.lose(); return }
    g.level=level.to_i32()""").replace("{ w.win() }", "{ if keys.action { w.win() } else { w.lose() } }")
        for name in ("Bridge", "Summit"):
            self.called("level", action="copy", level=1, name=name, revision=self.called("inspect")["revision"])
        for number in (1, 3):
            self.called("patch", revision=self.called("inspect")["revision"], level=number, large_world=True,
                        include_image=False, operations=[dict(op="land", do="level", x=0, z=0, radius=40, height=number, falloff=0),
                                                         dict(op="add", slot=0, x=92.5, z=127.3, yaw=0, height=2)])
        made = self.write(game=text)
        self.assertTrue(made["ok"], made)
        self.assertTrue(self.called("code", action="build", code=made["code"])["built"])
        plan = {"levels": [{"steps": [{"ticks": 110, "action": True}]}] * 3, "status": "won", "min_score": 6384}
        want = self.called("replay", plan=plan, seed=1, include_image=False)
        self.assertEqual((want["ticks"], want["score"], want["status"]), (288, 6384, "won"))
        self.check_card(plan, 1, want)
        self.check_card(plan, 2, want)
        targets = [dict(target="browser", format="folder")]
        if os.environ.get("PARALLAX_MCP_GL_TEST") == "1":
            targets.append(dict(target="native", host="blood"))
        for args in targets:
            with self.subTest(**args):
                done = self.called("export", replay=plan, **args)
                self.assertEqual(done["checked"]["digest"], want["digest"])
                if args["target"] == "browser" and os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT"):
                    subprocess.run(["node", SDK / "browser/play/checks/land-restart.cjs",
                                    (self.library / done["player"]).parent], check=True, timeout=100)
        # Studio and the desktop players ask a second process, which got its
        # crash here from copies on its stack. Half of a usual stack has to do.
        now = project.Project(self.root)
        with tempfile.TemporaryDirectory() as folder:
            payload, issues = game_tools.pack(SDK, now, Path(folder))
            self.assertEqual(issues, [])
            game = Path(payload).read_bytes()
        built = code_tools.built(SDK, now)
        got = served(built["play"], project.world_module().folders(now), game, [(110, 0, 0, 2)] * 3)
        self.assertEqual(got, (3, want["digest"]))

    def test_code_that_stops_the_game_says_where(self):
        made = self.write(game=STOPS)
        self.assertTrue(made["ok"], made)
        self.assertTrue(self.called("code", action="build", code=made["code"])["ok"])
        text = self.refused("replay", plan={"steps": [{"ticks": 600}]}, include_image=False)
        self.assertIn("The code in game/ stopped the game. game/game.blood:9: The code asked for item 2 of a list with 2 items", text)
        self.assertIn("tick 240", text)

    def test_a_file_with_a_fault_stops_the_game_but_not_the_work_on_the_scene(self):
        (self.root / "game").mkdir()
        (self.root / "game/Game.blood").write_text("namespace game\n")
        now = self.called("inspect")
        self.assertIn("small letters", now["code"]["problem"])
        self.called("patch", revision=now["revision"], operations=[{"op": "light", "sun": 3}])
        self.assertIn("small letters", " ".join(i["message"] for i in self.called("check")["issues"]))
        self.assertIn("small letters", self.refused("replay", pilot="expert"))
        (self.root / "game/Game.blood").unlink()
        os.symlink("/etc/hostname", self.root / "game/game.blood")
        self.assertIn("is a link", self.refused("replay", pilot="expert"))
        self.assertIn("is a link", self.refused("code", action="read"))
        self.assertIn("before the code in game/ runs", self.called("preview")["note"])

    def test_staging_keeps_rules_among_notes(self):
        folder = self.root / "game"
        folder.mkdir()
        # Non-code files used to count against the private copy's listing limit.
        for i in range(2 * game_code.FILES):
            (folder / f"{i}.txt").touch()
        rule = folder / "rules.blood"
        rule.write_text(BONUS)
        self.assertIn("action=build", self.refused("replay", pilot="expert", include_image=False))

    def test_oversized_rules_never_disappear(self):
        folder = self.root / "game"
        folder.mkdir()
        with (folder / "rules.blood").open("wb") as f:
            f.truncate(2 * game_code.BYTES + 1)
        problem = self.called("inspect")["code"]["problem"]
        self.assertIn("1 MB", problem)
        self.assertIn(problem, [i["message"] for i in self.called("check")["issues"]])
        self.assertIn(problem, self.refused("replay", pilot="expert", include_image=False))
        self.assertIn(problem, self.refused("export", target="browser"))
        self.assertFalse((self.root / "builds").exists())
        self.called("patch", revision=self.called("inspect")["revision"], operations=[{"op": "light", "sun": 3}])

    def test_restore_validates_the_whole_snapshot_before_writing(self):
        history = self.root / ".mcp-history"
        history.mkdir()
        before = self.called("inspect")["revision"]
        for data in ['[]', '{"rules.blood":2}', '{"notes.txt":"new notes"}', '{"rules.blood":"namespace game"}',
                     '{"a.blood":"namespace game","a.blood":"namespace game"}']:
            with self.subTest(data=data):
                file = history / ("1" * 19 + "-" + "2" * 12 + ".code")
                file.write_text(data)
                self.refused("code", action="restore", token=file.name)
                self.assertFalse((self.root / "game").exists())
                self.assertEqual(list(history.iterdir()), [file])
                self.assertEqual(self.called("inspect")["revision"], before)

    def test_changed_builds_are_never_approved_by_replay(self):
        made = self.write(game=BONUS, points=POINTS + "// recovery\n")
        self.assertTrue(self.called("code", action="build", code=made["code"])["built"])
        project_now = project.Project(self.root)
        built = code_tools.built(SDK, project_now)
        note = game_code.notes_folder() / made["code"]
        original = note.read_bytes()
        play = Path(built["play"])
        for path in (play, Path(built["wasm"]), play.with_name("report.json")):
            with self.subTest(file=path.name):
                content = path.read_bytes()
                try:
                    path.write_bytes(b"damaged")
                    with patch.object(game_code, "call", side_effect=AssertionError("must not run")):
                        self.assertIn("action=build", self.refused("replay", pilot="expert", include_image=False))
                    self.assertEqual(note.read_bytes(), original)
                    self.assertFalse(self.called("code", action="read")["built"])
                finally:
                    path.write_bytes(content)
        note.unlink()
        self.assertIn("action=build", self.refused("replay", pilot="expert", include_image=False))
        self.assertFalse(note.exists())
        play.write_bytes(b"damaged")
        self.assertTrue(self.called("code", action="build", code=made["code"])["built"])
        self.assertNotEqual(play.read_bytes(), b"damaged")
        self.assertEqual(game_code.built_program(self.root), play)

    def test_changing_rules_invalidates_the_playtest_and_old_revisions(self):
        self.called("playtest", styles=["expert"], seeds=1)
        before = self.called("inspect")
        self.assertFalse(before["playtest"]["out_of_date"])
        made = self.write(game=BONUS)
        now = self.called("inspect")
        self.assertTrue(now["playtest"]["out_of_date"])
        self.assertEqual(made["revision"], now["revision"])
        self.assertIn("Stale revision", self.refused("patch", revision=before["revision"], operations=[{"op": "light", "sun": 3}]))
        restored = self.called("code", action="restore", token=made["before"], code=made["code"])
        self.assertEqual(restored["revision"], self.called("inspect")["revision"])
        self.assertEqual(restored["revision"], before["revision"])

    def test_files_are_kept_and_nobody_is_overwritten(self):
        made = self.write(game=game_code.SIGNATURES.split("\n", 1)[1].join(("namespace game\n", "\n")))
        (self.root / "game/notes.txt").write_text("mine")
        self.assertIn("not what you saw", self.refused("code", action="write", files=[{"name": "game.blood", "text": BONUS}]))
        for name, text, words in (("game.blood", "namespace other\n", "one namespace"), ("a.blood", "namespace game\n// perf\n", "real time"),
                                  ("parallax.blood", "namespace game\n", "another name"), ("a.blood", "namespace game\n@export(\"malloc\") fn a() {}", "@export")):
            self.assertIn(words, self.refused("code", action="write", code=made["code"], files=[{"name": name, "text": text}]))
        for name in ("../a.blood", "A.blood", "a.py", "a/b.blood"):
            self.refused("code", action="write", code=made["code"], files=[{"name": name, "text": "namespace game\n"}])
        self.assertIn("no b.blood", self.refused("code", action="write", code=made["code"], files=[{"name": "b.blood"}]))
        self.assertEqual(self.called("code", action="read")["code"], made["code"])
        self.assertIn("takes", self.refused("code", action="read", code=made["code"]))
        # A write that fails half way leaves the old code: when the disk fills up, and when a file cannot be put in place.
        write_new, replace, count = project.write_new, os.replace, [0]

        def full(path, source):
            count[0] += Path(path).name.startswith("new-")
            if count[0] == 2:
                raise OSError("No space left on device")
            return write_new(path, source)

        def stuck(source, target):
            count[0] += Path(target).parent.name == "game"
            if count[0] == 2:
                raise OSError("interrupted")
            return replace(source, target)
        for where, name, fake in ((project, "write_new", full), (os, "replace", stuck)):
            count[0] = 0
            with patch.object(where, name, fake):
                self.refused("code", action="write", code=made["code"], files=[{"name": "game.blood", "text": BONUS}, {"name": "points.blood", "text": POINTS}])
            self.assertEqual(count[0], 2)
            self.assertEqual(sorted(p.name for p in (self.root / "game").iterdir()), ["game.blood", "notes.txt"])
            self.assertEqual(self.called("code", action="read")["code"], made["code"])
            self.assertEqual([p.name for p in self.root.glob(".mcp-[cs]*")], [])
        gone = self.write(made["code"], game=None)
        self.assertEqual((gone["code"], gone["files"]), (None, {}))
        self.assertEqual((self.root / "game/notes.txt").read_text(), "mine")
        self.assertEqual(self.called("code", action="read")["earlier"][0], gone["before"])
        self.assertEqual(self.called("code", action="restore", token=gone["before"])["code"], made["code"])
        self.assertEqual(self.called("code", action="read")["text"]["game.blood"], (self.root / "game/game.blood").read_text())


if __name__ == "__main__":
    unittest.main()
