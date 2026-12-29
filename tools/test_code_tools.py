"""project_code over MCP: own rules in Blood. Needs bin/play, Blood, clang and wasm-ld. Builds take a while."""
import json
import os
import re
from pathlib import Path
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
        self.assertEqual(self.called("inspect")["code"]["hash"], made["code"])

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
        failed = self.called("code", action="build", code=after["code"])
        self.assertFalse(failed["ok"])
        self.assertEqual(failed["errors"][0]["file"], "game/points.blood")
        self.assertFalse(failed["built"])
        # Back to what was built: it runs at once.
        back = self.called("code", action="restore", code=after["code"], token=after["before"])
        self.assertEqual((back["code"], back["built"]), (made["code"], True))
        self.assertEqual(self.called("replay", plan={"steps": [{"ticks": 600}]}, include_image=False)["digest"], own["digest"])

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
        # A write that fails half way leaves the old code.
        real, count = code_tools.release.atomic_write_text, [0]

        def full(path, text):
            count[0] += Path(path).parent.name == "game"
            if count[0] == 2:
                raise OSError("No space left on device")
            return real(path, text)
        with patch.object(code_tools.release, "atomic_write_text", full):
            self.refused("code", action="write", code=made["code"], files=[{"name": "game.blood", "text": BONUS}, {"name": "points.blood", "text": POINTS}])
        self.assertEqual(sorted(p.name for p in (self.root / "game").iterdir()), ["game.blood", "notes.txt"])
        self.assertEqual(self.called("code", action="read")["code"], made["code"])
        gone = self.write(made["code"], game=None)
        self.assertEqual((gone["code"], gone["files"]), (None, {}))
        self.assertEqual((self.root / "game/notes.txt").read_text(), "mine")
        self.assertEqual(self.called("code", action="read")["earlier"][0], gone["before"])
        self.assertEqual(self.called("code", action="restore", token=gone["before"])["code"], made["code"])
        self.assertEqual(self.called("code", action="read")["text"]["game.blood"], (self.root / "game/game.blood").read_text())


if __name__ == "__main__":
    unittest.main()
