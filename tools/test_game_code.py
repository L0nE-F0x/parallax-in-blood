"""Projects with code of their own: refusals, builds, failures, saves and the browser."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_code

SDK = game_code.ROOT
SMALLEST = """namespace game
@derive(bind.Pack)
pub struct Game { pub n:i32 = 0 }
pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) { w.step(keys) }
"""
# One stamp per level. Both a fresh Game and repeating begin on resume
# change what the third level pays, even if every level was won.
COURSE = """namespace game
@derive(bind.Pack)
pub struct Game { pub total:i32 = 0, pub level:i32 = 0, pub stamps:Vec<i32> = [] }
pub fn begin(mut w:play.World,mut g:Game,level:u32) {
    g.level=level.to_i32()
    g.stamps.push(g.total)
    w.add_score(g.level*1000+g.total)
}
pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    if keys.x==97 { return }
    w.step(keys)
    g.total+=g.level
    if w.tick()==96 && g.stamps.len()==g.level.to_u64() { w.win() }
}
"""


def course_bytes(count=3):
    one = payload("minimal.pxs")
    return struct.pack(f"<{count + 3}I", 0x314C5850, 1, count, *([len(one)] * count)) + one * count


def upgraded_course(layout):
    older = """pub const SAVE_VERSION:u32 = 1
@derive(bind.Pack)
priv struct Earlier { total:i32 = 0, level:i32 = 0, stamps:Vec<i32> = [] }
pub fn migrate(version:u32,layout:u32,data:Vec<u8>) -> Option<Game> {
    if version!=0 || layout!=EXPECTED { return .None }
    let old=saved_as<Earlier>(data) ?? return .None
    if old.level<1 || old.level>3 || old.stamps.len()!=old.level.to_u64() { return .None }
    .Some(Game { total:old.total,level:old.level,stamps:old.stamps.clone(),tickets:8 })
}
"""
    return (COURSE.replace("namespace game\n", "namespace game\n" + older.replace("EXPECTED", str(layout)))
            .replace("pub stamps:Vec<i32> = []", "pub stamps:Vec<i32> = [], pub tickets:i32 = 8")
            .replace("g.total+=g.level", "if g.tickets!=8 { w.lose(); return }\n    g.total+=g.level"))


# x in the plan says what goes wrong in tick 300.
FAILS = """namespace game

@derive(bind.Pack)
pub struct Game { pub list:Vec<i32> = [], pub deep:i32 = 0 }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    if keys.x!=4 { w.step(keys) }
    if w.tick()<300 { return }
    match keys.x {
        1 => { g.deep=g.list[w.tick().to_u64()] }
        2 => { while g.deep<9 { g.deep=(g.deep+1)%7 } }
        3 => { g.deep=down(g.deep) }
        5 => { w.step(keys) }
        6 => { while g.list.len()>=0 { g.list.push(1) } }
        7 => { for i in 0i32..70000 { g.list.push(i) } }
        8 => { g.deep=2147483647; g.deep+=1 }
        9 => { let _=dbg(g.deep); assert g.deep==5 }
        10 => { let many=std.buf.filled<u64>(400000000,7); g.deep=many.len().to_i32() }
        11 => { let k=g.deep-3; g.deep=g.list[k.to_u64()] }
        _ => {}
    }
}

priv fn down(n:i32) -> i32 { down(n+1)+down(n+2) }
"""
WANTED = {
    1: (10, "item 300 of a list with 0 items"), 2: (11, "too long"), 3: (0, "calls itself without end"),
    4: (0, "did not call w.step(keys) in tick 1."), 5: (0, "more than once in tick 300"), 6: (14, "too long"),
    7: (0, "in tick 300. It can keep 65536"), 8: (16, "too large or too small"), 9: (17, "assert did not hold"),
    10: (18, "more memory than there is"), 11: (19, "item -3 of a list")}


def payload(name):
    """A sample of play/ as a payload, without models."""
    folder = SDK / "play/samples"
    rows = [r.split() for r in (folder / name).read_text().splitlines()]
    extents = json.loads((folder / "index.json").read_text())["extents"]
    items, parts, rules = map(int, rows[2][:3])
    words = [0x31475850, 1, items, parts, rules, len(extents) // 2, *rows[3], *extents]
    for row in rows[4:4 + items]:
        words += row[:6]
    for row in rows[4 + items:4 + items + parts + rules]:
        words += row
    return struct.pack(f"<{len(words)}i", *map(int, words))


class GameCode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="px-code-"))
        # Builds leave a note for Studio, which must not land in the folder of whoever runs this.
        cls.enterClassContext(mock.patch.dict(os.environ, XDG_DATA_HOME=str(cls.root / "data"), APPDATA=str(cls.root / "data")))
        cls.cache = Path(os.environ.get("PX_CODE_CACHE") or cls.root / "cache")
        cls.scenes = []
        for name in ("rich", "minimal"):
            path = cls.root / f"{name}.bin"
            path.write_bytes(payload(name + ".pxs"))
            cls.scenes.append(path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root)

    def project(self, **files):
        folder = Path(tempfile.mkdtemp(dir=self.root))
        (folder / "game").mkdir()
        for name, text in files.items():
            (folder / "game" / f"{name}.blood").write_text(text)
        return folder

    def refused(self, folder):
        out = game_code.check(SDK, folder, self.cache)
        self.assertFalse(out["ok"])
        return out["errors"]

    def built(self, folder):
        out = game_code.build(SDK, folder, self.cache)
        self.assertTrue(out["ok"], out["errors"])
        self.assertEqual(out["errors"], [])
        return out

    def test_mistakes_have_a_place(self):
        for text, line, words in (
                ("    w.stp(keys)", 5, "stp"),
                ("    let n:i32 = \"a\"\n    w.step(keys)", 5, "expected `i32`"),
                ("    w.step(keys", 5, "missing `)`"),
                ("    let _=std.sys.Fs.read_text(\"/etc/passwd\") ?? \"\"\n    w.step(keys)", 5, "Fs"),
                ("    w.s.tick=5\n    w.step(keys)", 5, "")):
            found = self.refused(self.project(game=SMALLEST.replace("{ w.step(keys) }", "{\n" + text + "\n}")))
            self.assertEqual((found[0]["file"], found[0]["line"]), ("game/game.blood", line), found)
            self.assertIn(words, found[0]["message"])

    def test_a_missing_part_is_named(self):
        self.assertIn("no code yet", self.refused(self.project())[0]["message"])
        for text in (SMALLEST.replace("fn tick", "fn tock"), SMALLEST.replace("struct Game", "struct Gone").replace("g:Game", "g:Gone"),
                     SMALLEST.replace("mut w:play.World,", "").replace("w.step(keys)", "")):
            found = self.refused(self.project(game=text))[0]
            self.assertIn("pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys)", found["message"], found)
            self.assertEqual(found["file"], "game/game.blood")

    def test_code_has_no_way_out(self):
        """Also a test of the project would run on the user's computer."""
        for body, needs in (("std.sys.Fs.read_text(\"/etc/hostname\")?", "std.sys.Fs"), ("std.os.args()", "std.sys.Env"),
                            ("std.sys.Clock.now()", "std.sys.Clock"), ("std.sys.Stdio.eprintln(\"a\")", "std.sys.Stdio")):
            out = f"\npriv fn out() needs {{ {needs} }} fails {{ std.sys.IoError, std.Malformed }} {{ let _={body} }}\n"
            for text in (SMALLEST + f"\ntest \"out\" {{ let _={body} }}\n",
                         SMALLEST + f"\ntest \"out\" {{ provide {{ std.sys.Host }} {{ let _={body} }} }}\n",
                         # Such a function may exist, but nobody in the game can call it.
                         SMALLEST + out + "\ntest \"out\" { out()? }\n",
                         SMALLEST.replace("w.step(keys)", "w.step(keys); try { out()? } catch { _ => {} }") + out,
                         SMALLEST.replace("play.Keys) {", f"play.Keys) needs {{ {needs} }} {{"),
                         SMALLEST + f"\npub fn begin(mut w:play.World,mut g:Game,level:u32) needs {{ {needs} }} {{}}\n"):
                self.refused(self.project(game=text))
        for text in ("\npriv extern service Out { fn getpid() -> i32 = \"getpid\" }\ntest \"c\" { provide { Out } { let _=Out.getpid() } }\n",
                     "\ntest \"c\" { provide { std.Unsafe } { let _=1i32 } }\n",
                     "\ntest \"c\" { provide { std.os.Libc } { let _=std.os.Libc.getpid() } }\n"):
            self.refused(self.project(game=SMALLEST + text))
        for text, words in (("priv fn now() -> u64 { std . perf.now_ns() }", "w.tick()"), ("priv fn now() -> u64 { std.r#perf.now_ns() }", "w.tick()"),
                            ('@export("malloc")', "@export is not"), (' @ export("malloc")', "@ is not"), ('@inline @c_fn("free")', "@c_fn is not"),
                            ("namespace play", "namespace game"), ("namespace game.boss", "namespace game"), ("  namespace std.sys", "namespace game")):
            found = self.refused(self.project(game=SMALLEST + "\n" + text + "\npub fn more(n:u64) -> u64 { n }\n"))[0]
            self.assertEqual((found["file"], found["line"]), ("game/game.blood", 6), text)
            self.assertIn(words, found["message"])
        self.assertIn("begin with", self.refused(self.project(game=SMALLEST, more="pub fn more() {}\n"))[0]["message"])
        self.built(self.project(game=SMALLEST + "\n@overflow(wrap) @inline\npub fn more(n:u64) -> u64 { n }\n// mail@home\n"))

    def test_only_plain_files_get_in(self):
        folder = self.project(game=SMALLEST)
        code = game_code.code_hash(game_code.sources(folder))
        (folder / "game/notes.txt").write_text("ignored")
        self.assertEqual(game_code.code_hash(game_code.sources(folder)), code)
        (folder / "game/other.blood").symlink_to("/etc/hostname")
        self.assertIn("is a link", self.refused(folder)[0]["message"])
        (folder / "game/other.blood").unlink()
        os.mkfifo(folder / "game/other.blood")
        self.assertIn("not a normal file", self.refused(folder)[0]["message"])
        for name in ("package.blood", "parallax.blood", "workspace.blood", "Big.blood", "a-b.blood"):
            with self.subTest(name):
                other = self.project(game=SMALLEST)
                (other / "game" / name).write_text("namespace game\n")
                self.assertEqual(self.refused(other)[0]["file"], f"game/{name}")
        other = self.project(game=SMALLEST)
        (other / "game/large.blood").write_text("namespace game\n//" + "x" * game_code.BYTES)
        self.assertIn("1 MB", self.refused(other)[0]["message"])
        (other / "game/large.blood").write_text("namespace game\n")
        (other / "game/sub").mkdir()
        self.assertIn("is a folder", self.refused(other)[0]["message"])
        linked = Path(tempfile.mkdtemp(dir=self.root))
        (linked / "game").symlink_to(folder / "game")
        self.assertIn("not a link", self.refused(linked)[0]["message"])
        self.assertNotEqual(code, game_code.code_hash(game_code.sources(self.project(game=SMALLEST, extra="namespace game\n"))))

    def test_games_without_code_pay_nothing(self):
        """One @budget in reach of play.step made every game ten times slower."""
        for package in game_code.RUNTIME + ("game",):
            for path in (SDK / package).glob("*.blood"):
                self.assertNotRegex(path.read_text(), r"(?m)^\s*@budget", path)
        files = {"game.blood": SMALLEST.encode()}
        for purpose in ("play", "check", "trace", "wasm"):
            staged = game_code.staged(SDK, files, purpose)
            # These are the only native calls into the project's own functions.
            # The page uses the module counter instead. Stock games use neither.
            gated = [name for f, data in staged.items() if f.startswith("gamerun/") for name in
                     re.findall(rb"\n@budget\(max_steps: \d+\)\n(?:pub|priv) fn (\w+)", data)]
            self.assertCountEqual(gated, [] if purpose == "wasm" else [b"opening", b"turn", b"likeness", b"upgrade"])

    def test_the_limit_is_checked(self):
        for n, ok in ((1, True), (1000, True), (0, False), (1001, False)):
            files = {"game.blood": (SMALLEST + f"\npub const TICK_LIMIT:u32 = {n}\n").encode()}
            if ok:
                self.assertEqual(game_code.tick_limit(files), n)
            else:
                self.assertRaises(game_code.CodeError, game_code.tick_limit, files)
        self.assertEqual(game_code.tick_limit({"game.blood": SMALLEST.encode()}), 20)

    def test_failures_say_what_and_where(self):
        folder = self.project(game=FAILS)
        built = self.built(folder)
        plan = self.root / "plan.json"
        for x in range(12):
            with self.subTest(x):
                plan.write_text(json.dumps({"steps": [{"ticks": 400, "x": x}]}))
                report, what = game_code.run(SDK, folder, self.cache, built, ["replay", self.scenes[0], plan])
                if x == 0:
                    self.assertEqual((report["status"], report["ticks"], what), ("playing", 400, None))
                    continue
                line, words = WANTED[x]
                self.assertIsNone(report)
                # For work without end the compiler names the loop or the function around it.
                near = (line, 6) if "too long" in words else (line,)
                self.assertEqual((what["file"], what["line"] in near), ("game/game.blood" if line else "", True), what)
                self.assertIn(words, what["message"])
                self.assertEqual(what["tick"], 1 if x == 4 else 300)
                self.assertEqual(what["said"], ["game/game.blood:17: 0"] if x == 9 else [])
        with self.assertRaises(game_code.CodeError):
            game_code.run(SDK, folder, self.cache, built, ["replay", self.scenes[0], self.root / "nothing.json"])

    def test_the_projects_own_tests_run(self):
        good = '\ntest "adds up" { let n=2u32; assert n+1==3 }\n'
        self.assertEqual(self.built(self.project(game=SMALLEST + good))["tests"], 1)
        out = game_code.build(SDK, self.project(game=SMALLEST + good.replace("==3", "==4")), self.cache)
        self.assertEqual((out["ok"], out["play"], out["errors"][0]["line"]), (False, None, 6))
        self.assertIn('Test "adds up" failed: An assert did not hold: 3 != 4.', out["errors"][0]["message"])

    def test_the_browser_plays_the_same_game(self):
        built = self.built(self.project(game="""namespace game

@derive(bind.Pack)
pub struct Trail { x:f64, z:f64, at:u32 }

@derive(bind.Pack)
pub struct Game { pub hits:i32 = 0, pub trail:Vec<Trail> = [], pub names:Map<i32,f64> = Map.new() }

pub fn begin(mut w:play.World,mut g:Game,level:u32) { g.hits=level.to_i32()*100; w.add_score(7) }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    if w.happened(play.EVENT_HIT,0) { g.hits+=1 }
    let p=w.player()
    if w.every(30) { g.trail.push(Trail { x:p.x,z:p.z,at:w.tick() }) }
    for t in w.near(p.x,p.z,6.0) {
        g.names.insert(t.id,(t.x*w.random()).sin()+t.z.exp().ln())
        if t.role==play.ENEMY && w.every(4) { let _=w.walk(t.id,p.x,p.z,3.0) }
    }
    if g.trail.len()>40 { let _=g.trail.remove(0) ?? return }
}
"""))
        out = subprocess.run(["node", SDK / "browser/play/test_code.mjs", built["play"], built["wasm"], *self.scenes],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr[-3000:])
        report = json.loads(out.stdout)
        self.assertGreater(report["own_bytes"], 500)
        # Of these 190,000 move the characters, 290,000 are water, streams, bodies, crowds and steps, 45,000 are rooms and
        # beds of sound, and 5,000 are ground pictures and wind. The shop and the bag added 8,000, arrows to the objective and
        # picking 22,000, light and thunder of a story 8,000, and firm walls, ropes and what a world remembers 6,000.
        # Effects of an author's own, with a hit, a shield and a miss told apart, added 27,600: 1,171,300 on 31 December 2026.
        # Two people who act, with hands, mouths and a way back onto their feet, added 115,000. That was the time to build with
        # --opt 2 instead of 3: 168,000 less, the same digests and poses, and the same speed but for 4 µs in a crowd of 300.
        # A server sends about 40 % of it, zipped. Look for a cause before this number goes up again.
        self.assertLess(report["module"], 1_200_000)

    def test_a_page_finds_the_same_names(self):
        """Project code owns its tick. Both hosts carry the player's progress."""
        # In particular, calling the usual observer would bypass the project's
        # tick and omit its state changes. The host falls back to px_tick.
        names = [set(re.findall(r'@export\("(\w+)"\)', (SDK / p / "exports.blood").read_text())) for p in ("playweb", "codeweb")]
        self.assertEqual(names[0] - names[1], {"px_observe"})
        self.assertEqual(names[1] - names[0], {"px_level_ok"})
        lands = [set(re.findall(r'@export\("(\w+)"\)', (SDK / p / "land.blood").read_text())) for p in ("playweb", "codeweb")]
        self.assertEqual(lands[0], lands[1])
        # The camera is the same text in both, only the State comes from another place.
        usual, own = ((SDK / p / "exports.blood").read_text() for p in ("playweb", "codeweb"))
        part = usual[usual.index("/// A camera that the player turns"):usual.index("/// Which music and loops")]
        for here, there in (("s:play.State,", "p:Page,"), ("(mut b,s,a", "(mut b,p.w.state(),a"),
                            ("room_of(s,land", "room_of(p.w.state(),land"),
                            ("play.facing(s)", "play.facing(p.w.state())"),
                            ("title_portrait(s,", "title_portrait(p.w.state(),"), ("v.tilt },s,part)", "v.tilt },p.w.state(),part)")):
            part = part.replace(here, there)
        self.assertIn(part, own)

    def test_a_custom_course_keeps_both_sides_of_each_transition(self):
        made = self.built(self.project(game=COURSE))
        book, plan, save = (self.root / n for n in ("levels.pxg", "path.json", "place.save"))
        book.write_bytes(course_bytes())
        plan.write_text(json.dumps({"levels": [{"steps": [{"ticks": 110}]}] * 3, "status": "won"}))

        def play(command, *args, bad=False):
            out = subprocess.run([made["play"], command, book, *args], capture_output=True, text=True, timeout=20)
            self.assertEqual(out.returncode, 2 if bad else 0, out.stderr)
            return out.stderr if bad else json.loads(out.stdout)

        whole = play("replay", plan, "--trace", "8")
        self.assertEqual((whole["status"], whole["ticks"], whole["score"]), ("won", 288, 6384))
        self.assertEqual([r["score"] for r in whole["levels"]], [1000, 2096, 3288])
        self.assertEqual(whole["digest"], whole["levels"][-1]["digest"])
        for where in ("1-0", "1-96", "2-0", "2-55", "2-96", "3-0", "3-95"):
            with self.subTest(where=where):
                play("replay", plan, "--save-at", where, "--state", save)
                self.assertEqual(save.read_bytes()[:8], b"PXSAVE05")
                again = play("replay", plan, "--resume", save)
                for field in ("digest", "ticks", "score", "level", "status"):
                    self.assertEqual(again[field], whole[field])
        for resume in ([], ["--resume", save]):
            pilot = play("pilot", "--style", "idle", "--ticks", "144", *resume)
            self.assertEqual(pilot["digest"], whole["digest"])
        series = play("pilot", "--style", "idle", "--ticks", "144", "--seeds", "3")
        self.assertEqual((series["of"], series["won"]), (3, 3))
        for row in series["levels"]:
            self.assertIn("plays_itself", {w["code"] for w in row["warnings"]})
        # Damage either copy of Game, recomputing the envelope to exercise its reader.
        raw = save.read_bytes()
        for off in (184, 188, 192, 196, len(raw)-65552, len(raw)-65548, len(raw)-65544, len(raw)-1):
            wrong = bytearray(raw)
            wrong[off] ^= 1
            wrong[8:40] = hashlib.sha256(book.read_bytes()+wrong[40:]).digest()
            save.write_bytes(wrong)
            self.assertIn("save", play("replay", plan, "--resume", save, bad=True).lower())

    def test_a_custom_course_in_the_browser_matches_native_saves(self):
        made = self.built(self.project(game=COURSE))
        book, plan, save = (self.root / n for n in ("pair.pxg", "pair.json", "pair.save"))
        book.write_bytes(course_bytes())
        plan.write_text(json.dumps({"levels": [{"steps": [{"ticks": 110}]}] * 3}))
        out = subprocess.run(["node", SDK / "browser/play/test_code_levels.mjs", made["play"], made["wasm"],
                              book, plan, save], capture_output=True, text=True, timeout=50)
        self.assertEqual(out.returncode, 0, out.stderr[-2500:])

    def test_save_format_follows_the_type_and_never_a_following_function(self):
        def schema(source):
            return game_code.save_format({"game.blood": source.encode()})

        old = schema(COURSE)
        self.assertEqual((old["version"], old["migrate"]), (0, False))
        self.assertEqual(old["layout"], schema(COURSE.replace("g.level*1000", "g.level*500"))["layout"])
        self.assertEqual(old["layout"], schema(COURSE.replace("pub fn begin", '// @derive(bind.Pack) pub struct Other {}\npub fn begin'))["layout"])
        self.assertNotEqual(old["layout"], schema(COURSE.replace("level:i32", "level:i64"))["layout"])
        self.assertNotEqual(game_code.previous_layout(COURSE), old["layout"])
        now = schema(upgraded_course(old["layout"]))
        self.assertEqual((now["version"], now["migrate"]), (1, True))
        for bad in ("0", "-1", "_", "4294967296", "1+2", "1\npub const SAVE_VERSION:u32 = 2"):
            with self.subTest(bad=bad), self.assertRaisesRegex(game_code.CodeError, "game/game.blood:.*SAVE_VERSION"):
                schema(COURSE + "pub const SAVE_VERSION:u32 = " + bad)

    def test_upgrading_a_save_also_upgrades_retry_and_browser_continuation(self):
        old = self.built(self.project(game=COURSE))
        layout = game_code.save_format({"game.blood": COURSE.encode()})["layout"]
        change = upgraded_course(layout)
        current = self.built(self.project(game=change))
        shape = game_code.save_format({"game.blood": change.encode()})["layout"]
        book, plan = self.root / "upgrade.pxg", self.root / "upgrade.json"
        before, fresh, after = (self.root / n for n in ("before.save", "fresh.save", "after.save"))

        def play(made, *args, bad=False):
            out = subprocess.run([made["play"], "replay", book, plan, "--seed", "23", *args],
                                 capture_output=True, text=True, timeout=20)
            self.assertEqual(out.returncode, 2 if bad else 0, out.stderr)
            if bad:
                self.assertIn("save", out.stderr.lower())
            else:
                return json.loads(out.stdout)

        for count, at in ((1, "55"), (3, "2-55")):
            book.write_bytes(course_bytes() if count > 1 else payload("minimal.pxs"))
            steps = {"steps": [{"ticks": 110}]}
            plan.write_text(json.dumps({"levels": [steps] * count} if count > 1 else steps))
            play(old, "--save-at", at, "--state", before)
            original = before.read_bytes()
            pristine = play(current, "--save-at", at, "--state", fresh)
            resumed = play(current, "--resume", before, "--save-at", at, "--state", after)
            self.assertEqual(after.read_bytes(), fresh.read_bytes())
            self.assertEqual(pristine["status"], "won")
            self.assertEqual(resumed["digest"], pristine["digest"])
            self.assertEqual(play(current, "--resume", after)["digest"], pristine["digest"])
            play(old, "--resume", after, bad=True)
            self.assertEqual(before.read_bytes(), original)
            damaged = self.root / "damaged.save"
            offsets = [184, -65552] if count > 1 else [-65552]
            for off in offsets:
                self.assertEqual(struct.unpack_from("<4I", after.read_bytes(), off)[2:], (shape, 1))
                for field in (4, 8, 12):
                    bad = bytearray(original)
                    bad[off + field] ^= 2
                    bad[8:40] = hashlib.sha256(book.read_bytes() + bad[40:]).digest()
                    damaged.write_bytes(bad)
                    play(current, "--resume", damaged, bad=True)
            out = subprocess.run(["node", SDK / "browser/play/test_code_levels.mjs", current["play"], current["wasm"],
                                  book, plan, after, before, fresh], capture_output=True, text=True, timeout=50)
            self.assertEqual(out.returncode, 0, out.stderr[-2500:])

    def test_the_desktop_process_keeps_the_visible_level_until_continue(self):
        made = self.built(self.project(game=COURSE))
        book, plan, save = (self.root / n for n in ("cards.pxg", "cards.json", "cards.save"))
        book.write_bytes(course_bytes())
        plan.write_text(json.dumps({"levels": [{"steps": [{"ticks": 110}]}] * 3}))
        with subprocess.Popen([made["play"], "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
            def ask(op, a=0, body=b"", c=0, good=True):
                server.stdin.write(struct.pack("<4I", op, a, len(body), c) + body)
                server.stdin.flush()
                magic, ok, n, _ = struct.unpack("<4I", server.stdout.read(16))
                self.assertEqual(magic, 0x31435850)
                self.assertLessEqual(n, 524288)
                answer = server.stdout.read(n)
                self.assertEqual(ok, int(good), answer[:160])
                return answer

            first = ask(1, 13, book.read_bytes(), 1)
            self.assertIn(b"next level", ask(5, good=False))
            for level in (1, 2, 3):
                opening = ask(3)
                self.assertEqual(opening[:8], b"PXSAVE05")
                for _ in range(55):
                    ask(2)
                middle = ask(3)
                self.assertEqual(ask(4, 1, opening), first)
                ask(4, 0, middle[:-1], good=False)
                self.assertEqual(ask(3), middle)
                self.assertEqual(ask(6, 13), first)
                self.assertEqual(ask(3), opening)
                ask(4, 0, middle)
                for _ in range(41):
                    ask(2)
                won = ask(3)
                if level == 3:
                    self.assertIn(b"next level", ask(5, good=False))
                    break
                ahead = ask(5)
                self.assertEqual(ask(3), won)
                self.assertEqual(ask(5), ahead)
                subprocess.run([made["play"], "replay", book, plan, "--seed", "13", "--save-at", f"{level + 1}-0",
                                "--state", save], check=True, capture_output=True, timeout=20)
                self.assertEqual(ahead, save.read_bytes())
                first = ask(4, 0, ahead)
            # Studio's isolated preview of a later level has a fresh Game.
            ask(1, 13, book.read_bytes(), 3)
            self.assertEqual(struct.unpack_from("<I", ask(3), 40)[0], 3)
            server.stdin.close()
            self.assertEqual(server.wait(timeout=5), 0)

    def test_an_old_save_needs_the_same_types(self):
        plan, save = self.root / "short.json", self.root / "old.save"
        plan.write_text('{"steps":[{"ticks":300,"x":50}]}')
        first = self.built(self.project(game=SMALLEST))
        subprocess.run([first["play"], "replay", self.scenes[0], plan, "--save-at", "100", "--state", save], check=True, capture_output=True)
        for text, fits in ((SMALLEST.replace("{ w.step", "{ g.n+=1; w.step"), True), (SMALLEST.replace("n:i32", "n:u32"), False)):
            other = self.built(self.project(game=text))
            out = subprocess.run([other["play"], "replay", self.scenes[0], plan, "--resume", save], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0 if fits else 2, out.stderr)
            self.assertIn("" if fits else "earlier version of this game", out.stderr)
        plain = SDK / "bin/play"
        if plain.is_file():
            out = subprocess.run([plain, "replay", self.scenes[0], plan, "--resume", save], capture_output=True, text=True)
            self.assertEqual(out.returncode, 2)

    def test_a_build_is_made_once(self):
        folder = self.project(game=SMALLEST)
        built = self.built(folder)
        stamp = Path(built["play"]).stat().st_mtime_ns
        self.assertEqual(self.built(folder), built)
        self.assertEqual(Path(built["play"]).stat().st_mtime_ns, stamp)
        self.assertEqual(game_code.built_program(folder), Path(built["play"]))
        (folder / "game/game.blood").write_text(SMALLEST.replace("0 }", "1 }"))
        with self.assertRaisesRegex(game_code.CodeError, "not built on this computer yet, or changed"):
            game_code.built_program(folder)
        self.assertNotEqual(self.built(folder)["play"], built["play"])
        self.assertIsNone(game_code.built_program(self.project()))


if __name__ == "__main__":
    unittest.main()
