"""Play a small game in the real player and in Studio with offscreen SDL events."""

import hashlib
import json
import math
import os
import re
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
import wave
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import test_adopt_glb  # noqa: E402

flow = runpy.run_path(str(ROOT / "tools/test_studio_flow.py"))

# A player, a gem to the north and nothing in the way.
SCENE = """PARALLAX 6
0 3 2 4""" + " -1" * 48 + """
3 2 0 1
0 55 60 180 22 150 0 250 0 0 160 120 30 1 3 150 1 0 0 1 0 200 200 0 0 0 1 180 120 0 46 10 2832970 1 3530960 1714773 9417944 20 2 100 0 0 0 0 0 0 0 0
0 4 2 180 1 1 Hero -
0 -4 1 0 1 2 Gem -
6 0 1 0 0 3 Block -
1 1 0 0 0 0 0 0 0 0 0 0 100 0 -1
2 2 0 0 0 0 0 0 0 1 1 0 100 0 -1
0 Garden
"""

# The block to the east is a checkpoint.
CHECKPOINT = (SCENE.replace("\n3 2 0 1\n", "\n3 3 0 1\n").replace("\n6 0 1 0 0 3 Block", "\n5 4 1 0 0 3 Block")
              .replace("\n0 Garden", "\n3 10 0 0 0 0 0 0 0 0 0 0 100 0 -1\n0 Garden"))

# The second level of a game: a checkpoint to the east and spikes to the west.
SPIKES = (SCENE.replace("0 3 2 4", "0 3 2 5").replace("\n3 2 0 1\n", "\n4 4 0 1\n")
          .replace("\n6 0 1 0 0 3 Block -", "\n5 4 1 0 0 3 Block -\n-5 4 1 0 0 4 Spikes -")
          .replace("\n0 Garden", "\n3 10 0 0 0 0 0 0 0 0 0 0 100 0 -1\n4 4 0 0 0 0 0 0 0 9 0 0 100 0 -1\n0 Cave"))

# The rules used to refuse a scene without placements. This runs by itself as
# soon as they accept one.
NEEDS_AN_OBJECT = "placements (1..128)" in (ROOT / "play/parse.blood").read_text()

# One object of every kind that brings its own controls. It need not be a
# game that can be won: unfinished scenes are edited and saved too.
MANY = SCENE.split("\n0 4 2")[0].rsplit("\n", 2)[0].replace("0 3 2 4", "0 3 2 13") + "\n12 11 3 7\n" + SCENE.split("\n")[3] + """
0 4 2 180 1 1 Hero -
0 -4 1 0 1 2 Gem -
6 0 1 0 0 3 Block Yard
4 -6 1 0 1 4 Beetle Yard
-4 -2 2 0 0 5 Gate Yard/Doors
-4 2 1 0 0 6 Plate -
9 9 1 0 0 7 Bolt -
-8 -8 2 0 0 8 Cannon -
8 -8 2 0 0 9 Nest -
9 7 1 0 1 10 Ghost -
0 0 1 0 0 11 Hall -
-8 0 1 0 0 12 Raft -
1 1 0 0 0 0 0 0 0 0 0 0 100 0 -1
2 2 0 0 0 0 0 0 0 1 1 0 100 0 -1
4 5 1 0 0 0 40 90 0 10 2 0 100 0 15883854
5 7 0 0 0 0 0 0 0 0 0 0 100 0 -1
6 9 0 5 0 0 0 0 0 0 0 0 100 0 -1
7 16 0 0 0 0 0 0 0 0 0 16 40 5 -1
8 12 10 7 0 0 120 0 20 0 3 0 100 0 -1
9 11 0 10 0 0 0 0 50 3 0 0 100 0 -1
10 5 3 0 0 0 80 0 0 5 1 16 100 0 -1
11 15 0 0 0 0 0 0 0 0 0 0 100 0 -1
12 17 1 0 0 10 40 0 0 0 0 0 100 0 -1
1 0 0 5 0 0 6
3 5 0 6 0 25 0
5 0 2 1 5 0 0
0 Garden
1 Bring~the~gem~home.
2 Mind~the~beetle.
3 Home.
4 Again?
5 Walk.
6 The~gate~needs~a~plate.
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux SDL offscreen integration")
class PlayFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix=".play-flow-", dir=os.environ.get("TMPDIR") or ROOT)
        cls.addClassCleanup(tmp.cleanup)
        cls.scratch = scratch = Path(tmp.name).resolve()
        cls.app = app = scratch / "parallax"
        flow["copy_runtime"](app)
        shutil.copyfile(ROOT / "tools/test_play_flow.c", app / "tools/test_play_flow.c")
        package = app / "package.blood"
        package.write_text(package.read_text().replace("tools/test_studio_flow.c", "tools/test_play_flow.c"))
        (app / "bin").mkdir()
        cls.binary = app / "bin/flow"
        cls.env = dict(
            os.environ, HOME=str(scratch), TMPDIR=str(scratch), XDG_DATA_HOME=str(scratch / "data"),
            BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1", BLOOD_NO_VERDICT_CACHE="1",
            BLOOD_CACHE_DIR=str(scratch / "blood"), XDG_CACHE_HOME=str(scratch / "cache"),
            __GL_SHADER_DISK_CACHE_PATH=str(scratch), SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy",
            PARALLAX_HOME=str(scratch / "home"), PARALLAX_PROJECTS=str(scratch / "library"), PARALLAX_SKIP_WELCOME="1")
        (scratch / "library").mkdir()
        subprocess.run([flow["BLOOD"], "build", "--release", "parallax.main", "-o", cls.binary],
                       cwd=app, env=cls.env, timeout=300, check=True)

    def setUp(self):
        self.project = self.scratch / "garden"
        shutil.rmtree(self.project, ignore_errors=True)
        shutil.rmtree(self.scratch / "data", ignore_errors=True)
        (self.project / "models").mkdir(parents=True)
        for name in ("lookout.glb", "rowboat.glb"):
            shutil.copyfile(ROOT / "models" / name, self.project / "models" / name)
        (self.project / "scene.pxs").write_text(SCENE)
        (self.project / "parallax.json").write_text(json.dumps({
            "schema": 1, "project": "garden", "engine_version": "0.1.0", "blood_toolchain": "0.0.24",
            "scene": "scene.pxs", "model": "models/lookout.glb", "second": "models/rowboat.glb",
            "world": "grid", "play": "game"}))

    def checker(self):
        """The tools that write a project check the game with bin/play."""
        if not (self.app / "bin/play").exists():
            subprocess.run([flow["BLOOD"], "build", "--release", "playtest.main", "-o", self.app / "bin/play"],
                           cwd=self.app, env=self.env, timeout=300, check=True)

    def play(self, mode, script, rate="60", limit=120, dies=False, size="1600x900"):
        path = self.scratch / "script.txt"
        path.write_text(script)
        where = [mode] if mode == "--hub" else [mode, self.project]
        run = subprocess.run([self.binary, *where, "--fps", rate], cwd=self.app, timeout=limit,
                             env=dict(self.env, PX_PLAY_SCRIPT=str(path), PX_PLAY_PROJECT=str(self.project), PX_PLAY_SIZE=size), capture_output=True, text=True)
        # die ends the process at once, without a chance to save or to ask.
        self.assertEqual(run.returncode, 9 if dies else 0, run.stderr[-3000:])
        return run.stderr

    def saves(self):
        return sorted((self.scratch / "data").rglob("*.pxsave"))

    def test_player_wins_restarts_pauses_and_mutes(self):
        self.play("--play-project", "wait 3\nexpect menu 1\nexpect saved 0\nkey Return\nwait 2\nexpect menu 0\n"
                  "down W\nuntil got 1\nup W\nuntil menu 3\nkey R\nwait 2\nexpect menu 0\nexpect score 0\n"
                  "key Escape\nwait 2\nexpect menu 2\nkey Escape\nwait 2\nexpect menu 0\n"
                  "key M\nwait 2\nexpect muted 1\nkey Escape\nwait 2\nkey Up\nwait 1\nkey Return\nwait 2\n")
        self.assertEqual(len(self.saves()), 1, "leaving a running game keeps it")

    def test_a_gamepad_plays_the_whole_game(self):
        # South starts, the stick walks, Start pauses and unplugging pauses too.
        self.play("--play-project", "wait 3\nexpect menu 1\npad on\nwait 3\nbutton a 1\nwait 2\nbutton a 0\nwait 2\n"
                  "expect menu 0\nstick 0 -12\nwait 30\nexpect got 0\nstick 0 0\nwait 2\nbutton start 1\nwait 2\nbutton start 0\n"
                  "wait 2\nexpect menu 2\nbutton b 1\nwait 2\nbutton b 0\nwait 2\nexpect menu 0\n"
                  "pad off\nwait 3\nexpect menu 2\npad on\nwait 3\nbutton b 1\nwait 2\nbutton b 0\nwait 2\nexpect menu 0\n"
                  "stick 0 -100\nuntil menu 3\nstick 0 0\nexpect got 1\nkey Escape\nwait 3\n")

    def test_a_key_that_closes_a_menu_plays_no_move(self):
        # Hold the key over the start: nothing. Let go and press again: it works.
        def around_menu(down, up, move, again=None, before="expect menu 1\n"):
            # A kept run would start with its dash already used.
            shutil.rmtree(self.scratch / "data", ignore_errors=True)
            return (f"{before}{down}\nwait 30\nexpect menu 0\nexpect pressed 0\nexpect dash 100\nexpect got 0\n"
                    f"{up}\nwait 3\nexpect pressed 0\n"
                    f"{again or down}\nwait 3\nexpect pressed {move}\n{up}\nwait 3\nexpect pressed 0\n")
        start, resume = "237 475", "800 448"
        paused = "key Escape\nwait 3\nexpect menu 2\n"
        for name, down, up, move, again in (
                ("A", "button a 1", "button a 0", 1, None), ("Space", "down Space", "up Space", 1, None),
                ("E", "down E", "up E", 2, None), ("Return", "down Return", "up Return\nup Space", 1, "down Space"),
                ("click", f"hold {start}", f"lift {start}", 2, None), ("finger", f"touch {start}", f"lift {start}", 2, None)):
            with self.subTest(start=name):
                self.play("--play-project", "wait 3\npad on\nwait 3\n" + around_menu(down, up, move, again) + "quit\nwait 3\n")
        for name, down, up, move in (
                ("B", "button b 1", "button b 0", 1), ("A", "button a 1", "button a 0", 1), ("Space", "down Space", "up Space", 1),
                ("click", f"hold {resume}", f"lift {resume}", 2)):
            with self.subTest(resume=name):
                self.play("--play-project", "wait 3\npad on\nwait 3\nkey Return\nwait 3\n" +
                          around_menu(down, up, move, before=paused) + "quit\nwait 3\n")
        # The result screen: Space starts the next run and nothing else.
        self.play("--play-project", "wait 3\nkey Return\nwait 2\ndown W\nuntil menu 3\nup W\nwait 5\n" +
                  around_menu("down Space", "up Space", 1, before="") + "quit\nwait 3\n")

    def test_continue_and_damaged_saves(self):
        self.play("--play-project", "wait 3\nkey Return\nwait 90\nquit\nwait 3\n")
        save, = self.saves()
        self.assertEqual(save.read_bytes()[:8], b"PXSAVE02")
        good = save.read_bytes()
        again = "wait 3\nexpect saved 1\nkey Return\nwait 2\nexpect menu 0\nexpect elapsed 10 99\nquit\nwait 3\n"
        self.play("--play-project", again)
        # A file that cannot be used stays, under another name. The new run is
        # saved next to it and never over it.
        refused = "wait 3\nexpect menu 1\nexpect saved 0\nkey Return\nwait 30\nquit\nwait 3\n"
        for k, damaged in enumerate((good[:-1], good[:4], b"", good[:8] + bytes(len(good) - 8),
                                     b"PXSAVE01" + good[8:], good + b"x"), 1):
            save.write_bytes(damaged)
            self.play("--play-project", refused)
            self.assertEqual(Path(f"{save}.old-{k}").read_bytes(), damaged)
            self.assertEqual(save.read_bytes()[:6], b"PXSAVE")
        save.unlink()
        # A link in the save folder is never followed.
        other = self.scratch / "other"
        other.write_bytes(good)
        save.symlink_to(other)
        self.play("--play-project", refused)
        self.assertTrue(Path(f"{save}.old-{k + 1}").is_symlink())
        self.assertEqual(other.read_bytes(), good)
        # Nowhere to put it: the file stays and the new run is not saved.
        save.write_bytes(b"kept")
        for k in range(1, 100):
            Path(f"{save}.old-{k}").touch()
        self.play("--play-project", refused)
        self.assertEqual(save.read_bytes(), b"kept")
        # A win has nothing to continue.
        save.write_bytes(good)
        self.play("--play-project", "wait 3\nkey Return\nwait 1\ndown W\nuntil menu 3\nup W\nquit\nwait 3\n")
        self.assertEqual(self.saves(), [])

    def test_starting_over_keeps_the_last_run(self):
        def elapsed(low, high):
            self.play("--play-project", f"wait 3\nexpect saved 1\nkey Return\nwait 2\nexpect elapsed {low} {high}\nkey Escape\nwait 2\n"
                      "die\n", dies=True)
        # R by mistake, then the window is closed.
        self.play("--play-project", "wait 3\nkey Return\nwait 120\nkey R\nwait 20\nexpect elapsed 0 9\nquit\nwait 3\n")
        elapsed(15, 40)
        # So is New game next to Continue.
        self.play("--play-project", "wait 3\nexpect saved 1\nkey Down\nwait 1\nkey Return\nwait 20\nexpect elapsed 0 9\nquit\nwait 3\n")
        elapsed(15, 40)
        # Without a checkpoint the longer run wins.
        self.play("--play-project", "wait 3\nkey Down\nwait 1\nkey Return\nwait 360\nquit\nwait 3\n")
        elapsed(50, 90)
        # Going on after a mistake: the checkpoint makes the new run the kept one.
        (self.project / "scene.pxs").write_text(CHECKPOINT)
        self.play("--play-project", "wait 3\nexpect saved 0\nkey Return\nwait 2\ndown D\nwait 90\nup D\nkey R\nwait 300\nquit\nwait 3\n")
        elapsed(10, 30)
        self.play("--play-project", "wait 3\nkey Return\nwait 300\nkey R\nwait 2\ndown D\nwait 90\nup D\nquit\nwait 3\n")
        elapsed(10, 30)

    def three_levels(self):
        (self.project / "levels").mkdir()
        (self.project / "levels/cave.pxs").write_text(SPIKES)
        (self.project / "levels/roof.pxs").write_text(SCENE.replace("0 Garden", "0 Roof"))
        names = (("scene.pxs", "The garden"), ("levels/cave.pxs", "Crystal cave"), ("levels/roof.pxs", "Roof"))
        (self.project / "parallax.json").write_text(json.dumps(
            {**self.manifest(), "levels": [{"scene": s, "name": n} for s, n in names]}))

    # From the title through level 1 to the card, and into level 2.
    TO_CARD = "wait 3\nexpect menu 1\nexpect levels 3\nkey Return\nwait 2\ndown W\nuntil menu 5\nup W\n"
    TO_CAVE = TO_CARD + "wait 40\nkey Return\nwait 3\nexpect menu 0\nexpect level 2\n"
    TO_CHECKPOINT = "down D\nwait 90\nup D\nwait 2\n"
    INTO_SPIKES = "down A\nuntil menu 4\nup A\nwait 2\n"

    def test_levels_lead_over_a_card_to_the_end(self):
        self.three_levels()
        # A press in the moment the card appears does nothing. The next one goes on.
        self.play("--play-project", self.TO_CARD + "expect level 1\nexpect score 1\nexpect sum 1\nkey Return\nwait 3\nexpect menu 5\n"
                  "key R\nwait 3\nexpect menu 5\nwait 40\nkey Return\nwait 3\nexpect menu 0\nexpect level 2\nexpect score 0\nexpect sum 1\n"
                  "down W\nuntil menu 5\nup W\nexpect sum 2\nwait 40\nkey Space\nwait 3\nexpect level 3\nexpect menu 0\n"
                  "down W\nuntil menu 3\nup W\nexpect sum 3\nexpect level 3\nquit\nwait 3\n")
        self.assertEqual(self.saves(), [], "a finished run has nothing to continue")

    def test_closing_at_the_card_loses_nothing(self):
        self.three_levels()
        self.play("--play-project", self.TO_CARD + "wait 3\ndie\n", dies=True)
        save, = self.saves()
        self.assertEqual((save.read_bytes()[:8], save.read_bytes()[40], save.stat().st_size), (b"PXSAVE03", 2, 41696))
        self.play("--play-project", "wait 3\nexpect saved 1\nkey Return\nwait 2\nexpect menu 0\nexpect level 2\nexpect sum 1\nexpect score 0\nquit\nwait 3\n")
        # Escape at the card leads to the title, which offers the same place.
        shutil.rmtree(self.scratch / "data")
        self.play("--play-project", self.TO_CARD + "wait 3\nkey Escape\nwait 3\nexpect menu 1\nexpect saved 1\nexpect level 1\n"
                  "key Return\nwait 3\nexpect menu 0\nexpect level 2\nexpect sum 1\nquit\nwait 3\n")

    def test_a_loss_goes_back_to_the_checkpoint_in_the_right_level(self):
        self.three_levels()
        # Without a checkpoint there is only the level again or the title.
        self.play("--play-project", self.TO_CAVE + self.INTO_SPIKES + "expect back -2\nkey Return\nwait 3\nexpect menu 0\nexpect level 2\nexpect sum 1\n"
                  + self.TO_CHECKPOINT + self.INTO_SPIKES + "expect back -1\nkey Return\nwait 3\nexpect menu 0\nexpect level 2\nexpect health 3\n"
                  # Restart level keeps the checkpoint for later, on the screen and on disk.
                  "key R\nwait 3\nexpect menu 0\nexpect level 2\n" + self.INTO_SPIKES + "expect back -1\nquit\nwait 3\n")
        save, = self.saves()
        tick = int.from_bytes(save.read_bytes()[184:188], "little")
        self.assertGreater(tick, 0)
        lost = "wait 3\nexpect saved 1\nkey Return\nwait 3\nexpect level 2\n" + self.INTO_SPIKES + "key Escape\nwait 3\nexpect menu 1\nexpect saved 1\ndie\n"
        self.play("--play-project", lost, dies=True)
        self.assertEqual(int.from_bytes(save.read_bytes()[184:188], "little"), tick, "a loss leaves the checkpoint alone")

    def records(self):
        path, = (self.scratch / "data").rglob("*.records")
        return path

    @unittest.skipUnless((ROOT / "bin/play").is_file(), "Needs bin/play")
    def test_a_save_moves_between_bin_play_and_the_window(self):
        self.three_levels()
        play, game = ROOT / "bin/play", self.scratch / "game.pxg"

        def tool(*args):
            done = subprocess.run([str(a) for a in (play, *args)], cwd=self.scratch, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)

        def onward(source, tick, target):
            """The same save after standing still up to this tick of level 2."""
            (self.scratch / "idle.json").write_text(json.dumps({"levels": [{"steps": []}, {"steps": [{"ticks": tick}]}]}))
            tool("replay", game, "idle.json", "--resume", source, "--save-at", f"2-{tick}", "--state", target)

        tool("pack", *(self.project / s for s in ("scene.pxs", "levels/cave.pxs", "levels/roof.pxs")),
             *(self.project / "models" / m for m in ("lookout.glb", "rowboat.glb")), "--out", game)
        self.play("--play-project", self.TO_CAVE + "wait 30\nquit\nwait 3\n")
        save, = self.saves()
        first, moved, again = self.scratch / "window.sav", self.scratch / "moved.sav", self.scratch / "again.sav"
        shutil.copyfile(save, first)
        tick = int.from_bytes(first.read_bytes()[184:188], "little")
        self.assertGreater(tick, 0)
        onward(first, tick + 500, moved)
        shutil.copyfile(moved, save)
        self.play("--play-project", "wait 3\nexpect saved 1\nkey Return\nwait 30\nexpect level 2\nexpect sum 1\nquit\nwait 3\n")
        later = int.from_bytes(save.read_bytes()[184:188], "little")
        self.assertGreater(later, tick + 500)
        onward(moved, later, again)
        self.assertEqual(again.read_bytes(), save.read_bytes())

    def test_records_get_better_and_survive_an_update_of_the_game(self):
        win = "wait 3\nkey Return\nwait 2\ndown W\nuntil menu 3\nup W\n"
        self.play("--play-project", "wait 3\nexpect best 0\nexpect wins 0\n" + win[7:] + "expect best 1\nexpect wins 1\nexpect new 3\nshot first\n"
                  # The second run waits, so its time is worse and nothing is new.
                  "wait 5\nkey Return\nwait 60\ndown W\nuntil menu 3\nup W\nexpect wins 2\nexpect new 0\nquit\nwait 3\n")
        path = self.records()
        kept = json.loads(path.read_text())
        self.assertEqual((kept["best"], kept["wins"]), (1, 2))
        self.assertGreater(kept["bestTime"], 60)
        # The same name with other rules: the save is another one, the records stay.
        (self.project / "scene.pxs").write_text(SCENE.replace("0 1 1 0 100 0 -1\n0 Garden", "0 7 1 0 100 0 -1\n0 Garden"))
        self.play("--play-project", win.replace("wait 3\n", "wait 3\nexpect wins 2\nexpect best 1\n", 1) + "expect best 7\nexpect wins 3\nexpect new 1 3\nquit\nwait 3\n")
        # A damaged file is kept under another name, and counting starts again.
        path.write_text('{"best":')
        self.play("--play-project", win.replace("wait 3\n", "wait 3\nexpect wins 0\nexpect best 0\n", 1) + "expect wins 1\nquit\nwait 3\n")
        self.assertEqual(Path(f"{path}.old-1").read_text(), '{"best":')
        self.assertEqual(json.loads(path.read_text())["wins"], 1)
        # A link is never followed.
        other = self.scratch / "elsewhere"
        other.write_text('{"best":1,"wins":1,"bestTime":1}')
        path.unlink()
        path.symlink_to(other)
        self.play("--play-project", win + "expect wins 1\nquit\nwait 3\n")
        self.assertEqual(other.read_text(), '{"best":1,"wins":1,"bestTime":1}')
        self.assertFalse(path.is_symlink())

    def test_a_game_without_points_shows_no_score(self):
        (self.project / "scene.pxs").write_text(SCENE.replace("0 1 1 0 100 0 -1\n0 Garden", "0 0 1 0 100 0 -1\n0 Garden"))
        self.play("--play-project", "wait 3\nexpect points 0\nkey Return\nwait 60\nshot plain\ndown W\nuntil menu 3\nup W\nwait 60\n"
                  "shot plain-end\nexpect points 0\nexpect wins 1\nquit\nwait 3\n")

    def test_records_of_a_game_with_levels_count_the_whole_run(self):
        self.three_levels()
        self.play("--play-project", self.TO_CARD + "expect wins 0\nexpect best 0\nwait 40\nkey Return\nwait 3\ndown W\nuntil menu 5\nup W\nwait 40\nkey Return\nwait 3\n"
                  "expect wins 0\ndown W\nuntil menu 3\nup W\nexpect best 3\nexpect wins 1\nexpect new 3\nshot levels\nquit\nwait 3\n")
        kept = json.loads(self.records().read_text())
        self.assertEqual((kept["best"], kept["wins"]), (3, 1))

    def test_a_new_game_asks_before_a_run_in_a_later_level(self):
        self.three_levels()
        self.play("--play-project", self.TO_CAVE + "wait 30\nquit\nwait 3\n")
        save, = self.saves()
        before = save.read_bytes()
        self.play("--play-project", "wait 3\nkey Down\nwait 1\nkey Return\nwait 3\nexpect menu 1\nexpect saved 2\nkey Return\nwait 3\n"
                  "expect menu 0\nexpect level 1\nwait 600\nquit\nwait 3\n")
        self.assertEqual(save.read_bytes(), before, "ten seconds in level 1 are no match for level 2")
        self.play("--play-project", "wait 3\nkey Down\nwait 1\nkey Return\nwait 3\nkey Return\nwait 3\ndown W\nuntil menu 5\nup W\nwait 2\nquit\nwait 3\n")
        self.assertNotEqual(save.read_bytes(), before)

    def files(self):
        return {p.relative_to(self.project).as_posix(): p.read_bytes() for p in self.project.rglob("*.pxs")}

    def test_studio_plays_on_into_the_next_level_and_saves_the_open_one(self):
        self.three_levels()
        # What Save writes for level 1 when nothing was played.
        self.play("--project", "wait 5\nexpect listed 3\nexpect open 1\nctrl S\nwait 5\nquit\nwait 3\n")
        before = self.files()
        self.play("--project", "wait 5\nkey F5\nwait 3\nexpect playing 1\nexpect level 1\nexpect levels 3\ndown W\nuntil menu 5\nup W\n"
                  "wait 40\nkey Return\nwait 3\nexpect level 2\nexpect menu 0\nwait 20\nclick 202\nwait 3\nexpect playing 0\n"
                  "expect open 1\nexpect dirty 0\nexpect count 3\nctrl S\nwait 5\nquit\nwait 3\n")
        self.assertEqual(self.files(), before, "Stop brings back level 1, and Save writes nothing else")
        self.assertEqual(self.saves(), [], "Studio never writes player saves")

    def test_play_starts_here_or_at_the_first_level(self):
        self.three_levels()
        before = self.files()
        # An edit that is not saved is played, and Stop keeps it.
        self.play("--project", "wait 5\nclick 3310\nwait 2\nclick 3321\nwait 5\nexpect open 2\nexpect faults 0\nclick 301\nwait 2\nkey Left\nwait 3\nexpect dirty 1\n"
                  "key F5\nwait 3\nexpect level 2\nclick 202\nwait 3\nexpect open 2\nexpect dirty 1\n"
                  "ctrl F5\nwait 3\nexpect level 1\nclick 202\nwait 3\nexpect open 2\nexpect dirty 1\n"
                  "ctrl Z\nwait 3\nexpect dirty 0\nquit\nwait 3\n")
        self.assertEqual(self.files(), before)

    def test_a_level_that_is_not_ready_does_not_stop_the_open_one(self):
        self.three_levels()
        roof = self.project / "levels/roof.pxs"
        roof.write_text(roof.read_text().replace("\n1 1 0 0", "\n1 3 0 0"))
        log = self.play("--project", "wait 5\nkey F5\nwait 3\nexpect playing 1\nexpect levels 0\nclick 202\nwait 3\n"
                        "ctrl F5\nwait 3\nexpect playing 0\nsaid LEVEL 3: ROOF\nsaid Nothing has the player role.\nexpect faults 0\n"
                        "press Nothing has the player role.\nwait 5\nexpect open 3\nquit\nwait 3\n")
        self.assertIn("Playing this level alone. Level 3: ", log)
        self.assertIn("Not ready to play. Level 3: ", log)

    def test_levels_are_added_arranged_and_taken_out(self):
        scene = (self.project / "scene.pxs").read_bytes()
        self.play("--project", "wait 5\nexpect listed 0\nclick 3310\nwait 2\nexpect faults 0\nclick 3332\nwait 3\nsaid This game has one level\nexpect faults 0\n"
                  "press + Copy of the open level\nwait 6\nexpect listed 2\nexpect open 2\npress + Blank level\nwait 6\nexpect listed 3\nexpect open 3\nexpect faults 0\n"
                  "field Name\nwait 1\ntype Night garden\nkey Return\nwait 4\nsaid 3. Night garden\npress Earlier\nwait 4\nsaid 2. Night garden\nexpect open 2\n"
                  # Escape and Enter both keep the level. Only the button takes it out.
                  "press Take it out\nwait 3\nexpect asked 1\nexpect faults 0\nkey Escape\nwait 3\nexpect asked 0\nexpect listed 3\n"
                  "press Take it out\nwait 3\nkey Return\nwait 3\nexpect asked 0\nexpect listed 3\n"
                  "press Take it out\nwait 3\nclick 3341\nwait 5\nexpect listed 2\nexpect open 2\nexpect dirty 0\nquit\nwait 3\n")
        manifest = self.manifest()
        self.assertEqual([(l["scene"], l["name"]) for l in manifest["levels"]], [("scene.pxs", "Level 1"), ("levels/level-2.pxs", "Copy of Level 1")])
        self.assertEqual(manifest["scene"], "scene.pxs")
        self.assertEqual((self.project / "scene.pxs").read_bytes(), scene)
        self.assertIn("levels/level-3.pxs", self.files(), "the file of a level taken out stays")

    def test_unsaved_edits_ask_before_another_level_opens(self):
        self.three_levels()
        before = self.files()
        edit = "wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect dirty 1\nexpect draft 1\nclick 3310\nwait 2\nclick 3321\nwait 3\nexpect asked 1\nexpect open 1\nexpect faults 0\n"
        self.play("--project", edit + "key Escape\nwait 3\nexpect asked 0\nexpect open 1\nexpect dirty 1\nexpect draft 1\n"
                  "click 3310\nwait 2\nclick 3321\nwait 3\nclick 3342\nwait 5\nexpect open 2\nexpect dirty 0\nexpect draft 0\nexpect undo 0\nquit\nwait 3\n")
        self.assertEqual(self.files(), before, "dropped edits reach no file")
        self.play("--project", edit + "key Return\nwait 5\nexpect open 2\nexpect dirty 0\nexpect draft 0\nquit\nwait 3\n")
        after = self.files()
        added = after.keys() - before.keys()
        self.assertEqual(len(added), 1, "Save keeps one recovery point for the edited level")
        snapshot = added.pop()
        marker = hashlib.sha256(b"scene.pxs").hexdigest()[:8]
        self.assertRegex(snapshot, rf"^\.mcp-history/[0-9]{{19}}-[0-9a-f]{{12}}-{marker}\.pxs$")
        self.assertEqual(after.pop(snapshot), before["scene.pxs"])
        changed = before["scene.pxs"].replace(b"0 -4 1 0 1 2 Gem", b"-1 -4 1 0 1 2 Gem")
        self.assertNotEqual(changed, before["scene.pxs"])
        self.assertEqual(after, {**before, "scene.pxs": changed}, "Only the open level should move the gem")

    def test_a_crash_keeps_the_edits_of_the_level_they_belong_to(self):
        self.three_levels()
        self.play("--project", "wait 5\nclick 3310\nwait 2\nclick 3321\nwait 5\nclick 301\nwait 2\nkey Left\nwait 5\nexpect draft 1\ndie\n", dies=True)
        log = self.play("--project", "wait 5\nexpect open 1\nkey F10\nwait 3\nexpect dirty 0\nclick 3310\nwait 2\nclick 3321\nwait 5\n"
                        "key F10\nwait 3\nexpect dirty 1\nctrl S\nwait 5\nexpect draft 0\nquit\nwait 3\n")
        self.assertLess(log.index("Recovery refused"), log.index("Local draft found"), "level 1 has nothing to restore, level 2 says that it has")
        self.assertIn("Recovered unsaved edits", log)

    def test_a_broken_list_is_named_and_the_level_still_plays(self):
        self.three_levels()
        manifest = self.manifest()
        manifest["levels"][1]["name"] = ""
        (self.project / "parallax.json").write_text(json.dumps(manifest))
        log = self.play("--project", "wait 5\nexpect listed 0\nclick 3310\nwait 2\nclick 3332\nwait 3\nsaid Level 2 needs a name\nexpect faults 0\nkey F5\nwait 3\nexpect playing 1\nclick 202\nwait 3\nquit\nwait 3\n")
        self.assertIn("The levels cannot be used. Level 2 needs a name", log)
        self.assertEqual(self.manifest(), manifest)

    def test_the_questions_have_room_for_the_longest_names(self):
        self.three_levels()
        manifest = self.manifest()
        (self.project / "levels/cave.pxs").rename(self.project / f"levels/{'c' * 60}.pxs")
        for level, scene in zip(manifest["levels"], ("scene.pxs", f"levels/{'c' * 60}.pxs", "levels/roof.pxs")):
            level.update(scene=scene, name="W" * 40)
        (self.project / "parallax.json").write_text(json.dumps(manifest))
        self.play("--project", "wait 5\nexpect listed 3\nexpect faults 0\nclick 3310\nwait 2\nexpect faults 0\nclick 3332\nwait 3\npress 2. W\nwait 3\nexpect faults 0\n"
                  "press Take it out\nwait 3\nexpect asked 1\nexpect faults 0\nshot long-out\nkey Escape\nwait 3\nclick 301\nwait 2\nkey Left\nwait 3\n"
                  "click 7002\nwait 2\npress Open this level\nwait 3\nexpect asked 1\nexpect faults 0\nshot long-open\nkey Escape\nwait 3\nctrl Z\nwait 3\nquit\nwait 3\n", size="1280x720")

    def test_an_agent_changes_the_list_while_a_level_has_edits(self):
        self.three_levels()
        (self.project / "levels/new.pxs").write_text(SCENE)
        manifest = self.manifest()
        manifest["levels"].insert(0, {"scene": "levels/new.pxs", "name": "Prologue"})
        (self.scratch / "staged").write_text(json.dumps({**manifest, "scene": "levels/new.pxs"}))
        log = self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect dirty 1\nswap parallax.json\nwait 90\n"
                        "expect listed 4\nexpect open 2\nexpect dirty 1\nexpect draft 1\nctrl S\nwait 5\nexpect dirty 0\nexpect draft 0\n"
                        "ctrl O\nwait 20\nexpect open 2\nexpect listed 4\nquit\nwait 3\n")
        self.assertIn("Another program changed the list of levels", log)
        self.assertEqual(self.manifest()["levels"][0]["name"], "Prologue")

    def test_only_escape_and_b_leave_the_game(self):
        self.play("--play-project", "wait 3\npad on\nwait 3\nkey P\nwait 3\nexpect menu 1\nbutton start 1\nwait 2\nbutton start 0\nwait 3\n"
                  "expect menu 1\nkey Return\nwait 3\nkey P\nwait 3\nexpect menu 2\nkey P\nwait 3\nexpect menu 0\n"
                  "down W\nuntil menu 3\nup W\nkey P\nwait 3\nexpect menu 3\nbutton start 1\nwait 2\nbutton start 0\nwait 3\n"
                  "expect menu 3\nbutton b 1\nwait 3\n")

    def test_studio_play_and_stop_leave_the_scene_alone(self):
        scene = self.project / "scene.pxs"
        before = scene.read_bytes()
        self.play("--project", "wait 5\nexpect playing 0\nclick 200\nwait 2\nexpect playing 1\nexpect menu 0\n"
                  "down W\nuntil got 1\nup W\nclick 202\nwait 2\nexpect playing 0\nexpect count 3\n"
                  "click 200\nwait 5\nnone 3302\nkey Escape\nwait 2\nexpect menu 2\nnone 3302\nclick 200\nwait 2\nexpect menu 0\n"
                  "none 3302\nclick 202\nwait 2\nexpect playing 0\nclick 3302\nwait 2\nkey Escape\nwait 2\nkey Escape\nwait 3\nquit\nwait 3\n")
        self.assertEqual(scene.read_bytes(), before)
        self.assertEqual(self.saves(), [], "Studio never writes player saves")

    @unittest.skipUnless(test_adopt_glb.OFFLINE_GLTF, "Needs Linux, bubblewrap and bin/character")
    def test_drop_separate_gltf_keeps_originals_and_refuses_missing_file(self):
        shutil.copy2(ROOT / "bin/character", self.app / "bin/character")
        source = test_adopt_glb.separate(self.scratch)
        side = source.with_suffix(".bin")
        def drop():
            return self.play("--project", f"wait 5\ndrop {source}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
        self.assertIn("Packed glTF from 2 local files", drop())
        model, = [self.project / p for p in self.manifest().values() if "Sail" in str(p)]
        self.assertEqual(test_adopt_glb.inspect(model.read_bytes()), test_adopt_glb.inspect((ROOT / "models/rowboat.glb").read_bytes()))
        with zipfile.ZipFile(str(model) + ".source.zip") as z:
            for f in (source, side):
                self.assertEqual(z.read(f.name), f.read_bytes())
        side.unlink()
        listing = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        self.assertIn("Missing or linked file Sail.bin", drop())
        self.assertEqual(listing, {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()})

    @unittest.skipUnless(test_adopt_glb.PILLOW, "Needs Pillow with WebP to make the picture")
    def test_a_dropped_model_with_webp_pictures_arrives(self):
        source, before = self.scratch / "door.glb", set((self.project / "models").iterdir())
        raw = test_adopt_glb.quad([("image/webp", test_adopt_glb.picture("WEBP", quality=90))] * 3)
        source.write_bytes(raw)
        log = self.play("--project", f"wait 5\ndrop {source}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
        self.assertIn("Imported model and saved. 3 WebP pictures are now PNG or JPEG.", log)
        self.assertEqual(source.read_bytes(), raw)
        made, = set((self.project / "models").iterdir()) - before
        self.assertEqual({mime for mime, _ in test_adopt_glb.pictures_of(made.read_bytes())}, {"image/jpeg"})
        self.assertIn(f"models/{made.name}", self.manifest().values())
        # An only clip is called like its file. Movements dropped on a character join it, and it keeps its name.
        for name, model in (("Tin_Walking.glb", test_adopt_glb.figure("Rig|Take 001")), ("greet.glb", test_adopt_glb.figure("Wave", mesh=False))):
            (self.scratch / name).write_bytes(model)
            log = self.play("--project", f"wait 5\ndrop {self.scratch / name}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
            self.assertIn("is now called Tin_Walking, like its file." if "Tin" in name else "saved. Added 1 movement: Wave.", log)
            used, = [path for path in self.manifest().values() if "Tin_Walking" in str(path)]
        self.assertEqual(test_adopt_glb.inspect((self.project / used).read_bytes())["clips"], ["Tin_Walking", "Wave"])
        # A model that nobody can read says why, and nothing stays behind.
        source.write_bytes(raw[:-4])
        listing = sorted(self.project.rglob("*"))
        log = self.play("--project", f"wait 5\ndrop {source}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
        self.assertIn("Not imported. ", log)
        self.assertEqual(sorted(self.project.rglob("*")), listing)

    def manifest(self):
        return json.loads((self.project / "parallax.json").read_text())

    def test_studio_streamed_scenery_picker_and_reopen(self):
        import regions
        self.checker()
        self.enterContext(unittest.mock.patch.dict(regions.game_scene._state))
        self.assertIsNone(regions.game_scene.connect(self.app / "bin/play"))
        scene = self.project / "scene.pxs"
        # Two squares. Exercise both an occupied first page and the second
        # page of a square that contains more than eight placements.
        with regions.pm.lock(self.project, write=True):
            world = regions.Regions(self.project)
            ids = world.apply([
                dict(op="add", slot=0, x=128 * -3, z=128, height=2, name="Grove"),
                *(dict(op="add", slot=0, x=9 + k * 2, z=6, height=2, name=f"Tree {k}") for k in range(8)),
                dict(op="add", slot=0, x=0, z=0, height=3, solid=True, name="Gate")
            ])["added"]
        gate, grove = ids[-1], ids[0]
        before = {f: f.read_bytes() for f in world.folder.iterdir()}
        open_rules = "wait 5\nctrl 3\nwait 3\npress Rules\nwait 3\n"
        choose = "press + Add a rule\nwait 3\nchip Remove scenery\nwait 4\n"
        target = "press Square (0, 0)\nwait 4\nsaid PAGE 1 OF 2\nchip Next\nwait 3\n"
        # Matched input, camera and frame. The solid gate blocks this route.
        self.play("--project", open_rules + "key F5\nwait 9\nexpect playing 1\nshot scenery-before\n"
                  "down W\nwait 110\nup W\nexpect got 0\nshot scenery-blocked\n"
                  "click 202\nwait 4\nexpect dirty 0\nquit\nwait 4\n", size="1280x760")
        # Another author's independent change must survive Save + Combine.
        (self.scratch / "staged").write_text(SCENE.replace("Gem", "Ruby"))
        self.play("--project", open_rules + choose +
                  "shot scenery-squares\nsaid Square (-3, 1)\nfield Find square\nwait 3\ntype -3, 1\nkey Return\nwait 4\n"
                  f"said #{grove}\nkey Escape\nwait 3\nexpect dirty 0\nexpect undo 0\n" + choose + target +
                  f"shot scenery-placements\npress #{gate}\nwait 5\nsaid remove scenery #{gate} in square (0, 0)\n"
                  "expect dirty 1\nexpect undo 1\nexpect faults 0\nshot scenery-rule\nctrl Z\nwait 3\nexpect dirty 0\n"
                  "ctrl Y\nwait 4\nswap scene.pxs\nctrl S\nwait 4\nexpect dirty 1\nexpect draft 1\n"
                  "ctrl O\nwait 3\nkey Return\nwait 4\nexpect undo 1\nctrl Z\nwait 3\nexpect dirty 0\n"
                  "ctrl Y\nwait 3\nctrl S\nwait 4\nexpect dirty 0\nexpect draft 0\nquit\nwait 4\n", size="1280x760")
        saved = scene.read_text()
        self.assertIn("2 Ruby -\n", saved)
        self.assertIn(f"\n1 0 0 39 {gate} 2080 0\n", saved)
        self.play("--project", open_rules +
                  f"said remove scenery #{gate}\nkey F5\nwait 9\nexpect playing 1\nshot scenery-play\n"
                  "down W\nwait 110\nup W\nexpect got 1\nshot scenery-through\nclick 202\nwait 4\n"
                  "expect dirty 0\nexpect undo 0\nexpect faults 0\nquit\nwait 4\n", size="1280x760")
        self.assertEqual(scene.read_text(), saved)
        self.assertEqual({f: f.read_bytes() for f in world.folder.iterdir()}, before)

        # A valid external edit removes the saved target. Check points to
        # the existing rule, Play refuses it, and repairing keeps its ID.
        with regions.pm.lock(self.project, write=True):
            world = regions.Regions(self.project)
            world.apply([dict(op="remove", id=gate)])
        self.play("--project", open_rules + "press Check\nwait 4\nsaid That ID is absent\nshot scenery-missing\n"
                  "key F5\nwait 6\nexpect playing 0\nexpect dirty 0\npress Rule R1\nwait 3\n"
                  "press Scenery\nwait 4\npress All squares\nwait 4\npress Square (-3, 1)\nwait 4\n"
                  f"press #{grove}\nwait 4\nsaid remove scenery #{grove}\nsaid R1\nexpect undo 1\n"
                  "ctrl S\nwait 4\nexpect dirty 0\nexpect faults 0\nquit\nwait 4\n", size="1280x760")
        self.assertEqual(scene.read_text(), saved.replace(f"39 {gate} 2080 0", f"39 {grove} 2141 0"))

    def test_studio_streamed_scenery_rejects_stale_target(self):
        import regions
        self.checker()
        self.enterContext(unittest.mock.patch.dict(regions.game_scene._state))
        self.assertIsNone(regions.game_scene.connect(self.app / "bin/play"))
        scene = self.project / "scene.pxs"
        with regions.pm.lock(self.project, write=True):
            world = regions.Regions(self.project)
            gate, = world.apply([dict(op="add", slot=0, x=2, z=2, height=3, name="Gate")])["added"]
        target = ("wait 5\nctrl 3\nwait 3\npress Rules\nwait 3\npress + Add a rule\nwait 3\n"
                  "chip Remove scenery\nwait 4\npress Square (0, 0)\nwait 4\n")
        square = world.folder / "0_0.pxs"
        original = square.read_bytes()
        # A second writer replaced the square after the placement was
        # displayed. Neither click nor Save may adopt those new bytes.
        staged = self.project.parent / "staged"
        staged.write_bytes(original.replace(b"Gate", b"Door"))
        self.play("--project", target + f"swap scene.world/0_0.pxs\npress #{gate}\nwait 4\n"
                  "expect dirty 0\nexpect undo 0\nshot scenery-stale\nkey Escape\nwait 3\nquit\nwait 3\n")
        self.assertEqual(scene.read_text(), SCENE)
        square.write_bytes(original)
        staged.write_bytes(original.replace(b"Gate", b"Door"))
        self.play("--project", target + f"press #{gate}\nwait 4\nexpect dirty 1\nswap scene.world/0_0.pxs\n"
                  "ctrl S\nwait 5\nexpect dirty 1\nexpect undo 1\nexpect draft 1\nctrl Z\nwait 3\nquit\nwait 3\n")
        self.assertEqual(scene.read_text(), SCENE)

        # Drafts carry the intended ID and square, never a stale approval.
        # Reconfirming the same item should enable Save without a second edit.
        square.write_bytes(original)
        self.play("--project", target + f"press #{gate}\nwait 5\nexpect draft 1\ndie\n", dies=True)
        self.play("--project", "wait 5\nkey F10\nwait 4\nexpect dirty 1\nctrl S\nwait 4\nexpect dirty 1\n"
                  "expect draft 1\nshot scenery-recover\nctrl 3\nwait 3\npress Rules\nwait 3\npress At the start\nwait 3\n"
                  f"press Scenery\nwait 3\npress #{gate}\nwait 4\nctrl S\nwait 4\nexpect dirty 0\n"
                  "expect draft 0\nexpect faults 0\nquit\nwait 3\n")
        self.assertIn(f"\n1 0 0 39 {gate} 2080 0\n", scene.read_text())

    def test_studio_inventory_labels_zone_trade_and_reopen(self):
        scene = self.project / "scene.pxs"
        # Use placement 3 as a trade zone and give the player a minute to win.
        lines = SCENE.splitlines()
        lines[2] = "3 3 0 1"
        settings = lines[3].split()
        settings[17] = "600"
        lines[3] = " ".join(settings)
        scene.write_text(("\n".join(lines) + "\n").replace(
            "0 Garden\n", "3 15 0 0 0 0 0 0 0 0 0 0 100 0 -1\n0 Garden\n"))
        self.play("--project", "wait 5\nctrl 3\nwait 4\npress Words\nwait 3\n"
                  "field Item A\nwait 2\ntype Pearls\nkey Return\nwait 3\nfield Item D\nwait 2\ntype Sea glass\nkey Return\n"
                  "wait 3\nexpect dirty 1\nexpect faults 0\nshot inventory-words\npress Rules\nwait 3\n"
                  "press + Add a rule\nwait 3\nchip Add A\nwait 3\nfield Amount\nwait 2\ntype 3\nkey Return\nwait 3\n"
                  "said add 3 Pearls\npress + Add a rule\nwait 3\nchip Add D\nwait 3\n"
                  "press When\nwait 3\nchip Spend A\nwait 3\nfield Cost\nwait 2\ntype 2\nkey Return\nwait 3\n"
                  "press In zone\nwait 3\nchip #3\nwait 3\nsaid Spend 2 Pearls\nsaid add 1 Sea glass\n"
                  "expect faults 0\nshot inventory-rule\nctrl Z\nwait 3\nsaid Anywhere\nctrl Y\nwait 3\nctrl S\n"
                  "wait 4\nexpect dirty 0\nexpect draft 0\nquit\nwait 4\n", size="1280x760")
        saved = scene.read_text()
        self.assertIn("\n1 0 0 35 0 3 0\n18 3 2 38 0 1 0\n", saved)
        self.assertIn("\n37 Pearls\n40 Sea~glass\n", saved)
        self.play("--project", "wait 5\nctrl 3\nwait 3\npress Rules\nwait 3\nsaid Spend 2 Pearls\n"
                  "key F5\nwait 6\nexpect playing 1\nshot inventory-play\nclick 202\nwait 4\n"
                  "expect dirty 0\nexpect undo 0\nexpect faults 0\nquit\nwait 4\n", size="1280x760")
        self.assertEqual(scene.read_text(), saved)

    def test_touch_hint_placeholder_is_not_a_saved_message(self):
        scene = self.project / "scene.pxs"
        before = scene.read_bytes()
        words = "wait 5\nctrl 3\nwait 4\npress Words\nwait 3\n"
        self.play("--project", words + "said Uses Hint\nfield Touch hint\nwait 2\nkey Return\nwait 3\n"
                  "expect dirty 0\nexpect undo 0\nfield Touch hint\nwait 2\ntype Drag to steer\nkey Return\n"
                  "wait 4\nctrl Z\nwait 4\nsaid Uses Hint\nctrl Y\nwait 4\nsaid Drag to steer\nctrl S\nwait 5\nquit\nwait 4\n")
        self.assertIn("\n34 Drag~to~steer\n", scene.read_text())
        self.assertNotIn("Uses~Hint", scene.read_text())
        self.play("--project", words + "said Drag to steer\nfield Touch hint\nwait 2\nkey Backspace\nkey Return\n"
                  "wait 4\nsaid Uses Hint\nctrl S\nwait 5\nquit\nwait 4\n")
        self.assertEqual(scene.read_bytes(), before)

    def test_object_light_survives_edit_undo_save_and_reopen(self):
        scene = self.project / "scene.pxs"
        select = "wait 5\nclick 301\nwait 2\nctrl 2\nwait 4\n"
        self.play("--project", select + "press Add light\nwait 4\npress Light colour\nwait 3\n"
                  "field Or type a hex colour\nwait 2\ntype #49BBFF\nkey Return\nwait 4\nsaid #49BBFF\n"
                  "expect undo 2\nctrl Z\nwait 3\nsaid #FFD08A\nctrl Y\nwait 3\nctrl S\nwait 5\n"
                  "expect dirty 0\nquit\nwait 4\n")
        saved = scene.read_bytes()
        self.assertIn(f"\n2 {0x49bbff} 60 100 80 0 0 0 0 90 0\n".encode(), saved)
        self.play("--project", select + "press Edit light\nwait 3\nsaid #49BBFF\npress Remove light\n"
                  "wait 4\nsaid Add light\nctrl Z\nwait 3\nsaid #49BBFF\nexpect dirty 0\nquit\nwait 4\n")
        self.assertEqual(scene.read_bytes(), saved)

    def test_long_loss_tip_scrolls_and_commits_as_one_edit(self):
        scene = self.project / "scene.pxs"
        tip = "Too late. Try the upper line and turn at the brown sign!"
        self.assertEqual(len(tip), 56)
        field = "wait 5\nctrl 3\nwait 4\npress Words\nwait 3\nfield Out of time\nwait 3\n"
        self.play("--project", field + f"type {tip}\nwait 3\nkey Home\nctrl Right\nkey Delete\ntype L\nkey End\nwait 2\n"
                  "shift Left\ntype .\nkey Return\nwait 4\nexpect undo 1\nsaid Too Late\nctrl Z\nwait 4\n"
                  "unsaid Too Late\nctrl Y\nwait 4\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 3\n")
        self.assertIn("\n36 Too~L" + tip[5:-1].replace(" ", "~") + ".\n", scene.read_text())
        before = scene.read_bytes()
        self.play("--project", field + "key Home\nctrl Delete\nkey End\nkey Escape\nwait 4\n"
                  "expect dirty 0\nexpect undo 0\nquit\nwait 4\n")
        self.assertEqual(scene.read_bytes(), before)

    def test_behavior_and_rules_are_edited_with_clicks_and_typing(self):
        scene = self.project / "scene.pxs"
        before = scene.read_bytes()
        self.play("--project", "wait 5\nclick 301\nwait 2\nctrl 2\nwait 3\nsaid Collected by touching it\n"
                  "field Points\nwait 1\ntype 35\nkey Return\nwait 3\nsaid 35\n"
                  "field Points\nwait 1\ntype 99999999\nkey Return\nwait 3\nsaid 35\n"
                  "field Points\nwait 1\ntype 7\nkey Escape\nwait 3\nsaid 35\n"
                  "ctrl 3\nwait 3\npress Words\nwait 3\nfield Title\nwait 1\ntype Moon Yard\nkey Tab\nwait 3\n"
                  "ctrl Z\nwait 3\nsaid Garden\nunsaid Moon Yard\nctrl Y\nwait 3\nsaid Moon Yard\n"
                  "press Rules\nwait 3\npress + Add a rule\nwait 3\nsaid CHOOSE AN ACTION\nkey Escape\nwait 3\n"
                  "unsaid CHOOSE AN ACTION\npress + Add a rule\nwait 3\nchip Particle burst\nwait 3\n"
                  "said Sparks at Player\nchip Small\nwait 3\nchip Dust\nwait 3\nsaid Dust at Player · Small\n"
                  "ctrl Z\nwait 3\nctrl Z\nwait 3\nctrl Z\nwait 3\nunsaid Sparks at Player\n"
                  "press + Add a rule\nwait 3\nchip Say\nwait 3\nsaid At the start, say\n"
                  "ctrl S\nwait 5\nquit\nwait 5\n")
        text = scene.read_text()
        self.assertNotEqual(scene.read_bytes(), before)
        self.assertIn("\n2 2 0 0 0 0 0 0 0 35 1 0 100 0 -1\n", text)
        self.assertIn("\n0 Moon~Yard\n", text)
        self.assertIn("\n1 0 0 5 0 0 6\n", text)

    def draft(self):
        path = self.project / ".parallax-draft"
        return path.read_text() if path.exists() else ""

    def test_panel_edits_reach_the_recovery_draft(self):
        scene = self.project / "scene.pxs"
        before = scene.read_bytes()
        self.play("--project", "wait 5\nclick 301\nwait 2\nctrl 2\nwait 3\nfield Points\nwait 1\ntype 35\nkey Return\nwait 3\n"
                  "ctrl 3\nwait 3\npress Words\nwait 3\nfield Title\nwait 1\ntype Moon Yard\nkey Tab\nwait 3\ndie\n", dies=True)
        self.assertEqual(scene.read_bytes(), before)
        self.assertIn("\n2 2 0 0 0 0 0 0 0 35 1 0 100 0 -1\n", self.draft())
        self.assertIn("\n0 Moon~Yard\n", self.draft())
        self.play("--project", "wait 5\nkey F10\nwait 5\nexpect dirty 1\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 5\n")
        self.assertIn("\n0 Moon~Yard\n", scene.read_text())
        self.assertEqual(self.draft(), "")

    def test_typed_text_counts_before_a_shortcut_or_closing(self):
        scene = self.project / "scene.pxs"
        title = "wait 5\nctrl 3\nwait 3\npress Words\nwait 3\nfield Title\nwait 1\ntype Moon Yard\nwait 1\nexpect typing 1\n"
        saved = "\n0 Moon~Yard\n"
        self.play("--project", title + "ctrl S\nwait 5\nexpect typing 0\nexpect dirty 0\nquit\nwait 5\n")
        self.assertIn(saved, scene.read_text())
        scene.write_text(SCENE)
        # Closing asks about the words, as about any other edit.
        self.play("--project", title + "quit\nwait 5\nexpect dirty 1\nclick 232\nwait 5\n")
        self.assertEqual(scene.read_text(), SCENE)
        self.play("--project", title + "key F5\nwait 5\nexpect playing 1\nclick 202\nwait 5\nexpect dirty 1\nsaid Moon Yard\n"
                  "field Title\nwait 1\ntype Sun Yard\nctrl Z\nwait 5\nsaid Moon Yard\nctrl Y\nwait 5\nsaid Sun Yard\n"
                  "field Title\nwait 1\ntype Third Yard\ntap 203\nwait 5\nexpect dirty 0\nquit\nwait 5\n")
        self.assertIn("\n0 Third~Yard\n", scene.read_text())
        # A number out of range is explained, and the shortcut waits for a good one.
        scene.write_text(SCENE)
        self.play("--project", "wait 5\nclick 301\nwait 2\nctrl 2\nwait 3\nfield Points\nwait 1\ntype 99999999\nkey F5\nwait 5\n"
                  "expect playing 0\nexpect dirty 0\nkey F5\nwait 5\nexpect playing 1\nclick 202\nwait 5\nquit\nwait 5\n")
        # The two dialogs with a field follow the same rule.
        self.play("--project", "wait 5\nclick 301\nwait 2\nctrl T\nwait 2\ntype 9\nctrl S\nwait 5\nexpect dirty 0\n"
                  "click 1020\nwait 2\ntype Ruby\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 5\n")
        self.assertIn("\n9 -4 1 0 1 2 Ruby -\n", scene.read_text())

    @unittest.skipIf(NEEDS_AN_OBJECT, "waits for play.parse to accept a game without objects")
    def test_a_game_without_objects_is_saved(self):
        scene = self.project / "scene.pxs"
        empty = "wait 5\nclick 300\nwait 2\nkey Delete\nwait 3\nkey Delete\nwait 3\nkey Delete\nwait 3\nexpect count 0\n"
        words = "ctrl 3\nwait 3\npress Words\nwait 3\nfield Title\nwait 1\ntype Moon Yard\nkey Tab\nwait 3\nexpect dirty 1\nexpect draft 1\n"
        self.play("--project", empty + words + "die\n", dies=True)
        self.play("--project", "wait 5\nkey F10\nwait 5\nexpect count 0\nexpect dirty 1\nctrl S\nwait 5\nexpect dirty 0\nexpect draft 0\nquit\nwait 5\n")
        self.assertTrue(scene.read_text().startswith("PARALLAX 6\n"))
        self.assertIn("\n0 Moon~Yard\n", scene.read_text())
        # It opens again, grows again and is saved again.
        self.play("--project", "wait 5\nexpect count 0\nclick 500\nwait 3\nexpect count 1\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 5\n")

    def test_the_shelf_fits_any_number_of_models(self):
        manifest = self.project / "parallax.json"
        for count in (1, 8, 24):
            slots = {("model", "second")[i] if i < 2 else f"asset{i}": f"models/{'lookout' if i % 2 else 'rowboat'}.glb"
                     for i in range(max(2, count))}
            manifest.write_text(json.dumps({**json.loads(manifest.read_text()), **slots}))
            (self.project / "scene.pxs").write_text(SCENE)
            for size in ("1280x760", "1280x720", "1600x900", "2560x1440"):
                with self.subTest(models=count, size=size):
                    last = 500 + max(2, count) - 1
                    # Every model can be reached with the arrows and placed.
                    script = "wait 5\nexpect faults 0\nclick 300\nwait 3\nexpect faults 0\n"
                    script += f"none {last}\n" if count == 24 else ""
                    self.play("--project", script + f"reach {last} 256\nexpect faults 0\nclick {last}\nwait 3\nexpect count 4\nexpect faults 0\nctrl Z\nwait 3\nquit\nwait 3\n",
                              size=size)

    def test_keyboard_browses_a_full_shelf_and_assigns_one_model(self):
        self.full_level()
        scene = self.project / "scene.pxs"
        original = scene.read_text()
        for size in ("1280x720", "1920x1080"):
            with self.subTest(size=size):
                scene.write_text(original)
                self.play("--project", "wait 5\nclick 300\nwait 3\nkey F11\nwait 3\nctrl M\nwait 3\nexpect focused 501\n"
                          "key End\nwait 3\nexpect focused 523\nnone 500\nexpect faults 0\nshot last-model\n"
                          "key Left\nwait 2\nexpect focused 522\nkey Home\nwait 3\nexpect first 0\nexpect focused 500\n"
                          "key End\nwait 3\nkey Return\nwait 4\nexpect count 61\nexpect undo 1\nctrl Z\nwait 4\nexpect count 60\n"
                          "click 300\nwait 3\nctrl M\nwait 3\nkey End\nwait 3\nkey M\nwait 2\nexpect faults 0\nshot action-menu\n"
                          "key Down\nwait 2\nkey Down\nwait 2\nkey Return\nwait 4\nexpect count 60\nexpect undo 1\n"
                          "ctrl S\nwait 5\nexpect dirty 0\nquit\nwait 4\n", size=size)
                after = scene.read_text().splitlines()
                self.assertEqual(after[4].split()[4], "23")
                self.assertEqual(after[5:64], original.splitlines()[5:64])
                self.play("--project", "wait 4\nclick 300\nwait 3\nctrl M\nwait 3\nexpect focused 523\nkey Escape\n"
                          "wait 2\nexpect focused 0\nexpect count 60\nexpect dirty 0\nquit\nwait 4\n", size=size)

    def test_keyboard_replacement_failure_retains_the_slot_and_all_placements(self):
        shutil.copy2(ROOT / "bin/character", self.app / "bin/character")
        source = test_adopt_glb.separate(self.scratch, "Spire", (ROOT / "models/lookout.glb").read_bytes())
        side = source.with_suffix(".bin")
        binary = side.read_bytes()
        side.unlink()
        self.enterContext(unittest.mock.patch.dict(self.env, PX_PLAY_FILE=str(source)))
        scene = self.project / "scene.pxs"
        before = self.manifest()
        def snapshot():
            return {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        saved = snapshot()
        # Both Hero and Gem use model 1. Up selects the last available row.
        prompt = ("wait 5\nclick 300\nwait 3\nctrl M\nwait 3\nexpect focused 501\nshift F10\nwait 3\n"
                  "key Up\nwait 2\nkey Return\nwait 5\nexpect faults 0\nshot replace-confirm\n")
        self.play("--project", prompt + "key Escape\nwait 3\nexpect dirty 0\nquit\nwait 4\n")
        self.assertEqual(saved, snapshot())
        confirm = prompt + "key Return\nwait 20\nexpect count 3\nexpect faults 0\n"
        log = self.play("--project", confirm + "shape 1 Rowboat\nexpect dirty 0\nexpect undo 0\nshot kept-model\n"
                        "ctrl M\nwait 3\nkey Return\nwait 3\nexpect count 4\nctrl Z\nwait 3\nquit\nwait 4\n")
        self.assertIn("Missing or linked file Spire.bin", log)
        self.assertEqual(saved, snapshot())
        side.write_bytes(binary)
        log = self.play("--project", confirm + "shape 1 Spire\nshot changed-model\nquit\nwait 4\n")
        self.assertIn("Packed glTF from 2 local files", log)
        self.assertEqual(self.manifest(), {**before, "second": "models/Spire.glb"})
        prior, = (self.project / ".mcp-history").glob("*.json")
        self.assertEqual(prior.read_bytes(), saved[self.project / "parallax.json"])
        receipt = prior.with_suffix(".json.refs")
        model_sha = hashlib.sha256(saved[self.project / before["second"]]).hexdigest()
        self.assertEqual(receipt.read_text(), f"PARALLAX MODELS 1 {hashlib.sha256(prior.read_bytes()).hexdigest()}\n1 {model_sha}\n")
        self.assertEqual(scene.read_bytes(), saved[scene])
        self.assertEqual((self.project / before["second"]).read_bytes(), saved[self.project / before["second"]])
        with zipfile.ZipFile(self.project / "models/Spire.glb.source.zip") as archive:
            self.assertEqual(archive.read(side.name), binary)
            self.assertEqual(archive.read(source.name), source.read_bytes())
        self.play("--project", "wait 5\nshape 1 Spire\nexpect count 3\nexpect dirty 0\nquit\nwait 4\n")

    def test_a_shape_in_the_tray_has_a_menu(self):
        # Row 5 of a thing is its shape. The first thing in the scene gets the second shape.
        shapes = lambda: [line.split()[4] for line in (self.project / "scene.pxs").read_text().splitlines()[4:7]]
        before = shapes()
        other = 1 - int(before[0])
        for size in ("1280x720", "1600x900"):
            with self.subTest(size=size):
                self.play("--project", "wait 5\n"
                          # Without a selection it cannot be used on anything, but added.
                          f"tap {500 + other} right\nwait 3\nexpect faults 0\nnone {3000 + other}\ntap {500 + other}\nwait 3\nexpect count 4\nctrl Z\nwait 3\nexpect count 3\n"
                          f"click 300\nwait 3\ntap {3360 + other}\nwait 3\nexpect faults 0\ntap {3000 + other}\nwait 3\nexpect count 3\nexpect undo 1\n"
                          # The model it has already is not offered.
                          f"tap {3360 + other}\nwait 3\nnone {3000 + other}\nkey Escape\nwait 3\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 4\n", size=size)
                self.assertEqual(shapes(), [str(other), *before[1:]])
            other, before = 1 - other, shapes()

    def full_level(self):
        """60 objects and 24 shapes."""
        slots = {("model", "second")[i] if i < 2 else f"asset{i}": f"models/{'lookout' if i % 2 else 'rowboat'}.glb" for i in range(24)}
        manifest = self.project / "parallax.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), **slots}))
        head, settings, rest = SCENE.split("\n", 2)[0], SCENE.split("\n")[1:4], SCENE.split("\n")[4:]
        counts = settings[1].split()
        extra = [f"{i % 12 - 6} {-6 - i // 12} 1 0 {i % 24} {i + 4} Box - " .rstrip() for i in range(57)]
        settings[1] = " ".join([str(3 + len(extra)), *counts[1:]])
        first = settings[0].split()
        first[3] = str(4 + len(extra))
        settings[0] = " ".join(first)
        (self.project / "scene.pxs").write_text("\n".join([head, *settings, *rest[:3], *extra, *rest[3:]]))

    def told(self, log, *names):
        return [[int(v) for v in re.findall(rf"^{name} is (-?\d+)$", log, re.M)] for name in names]

    def test_the_handles_turn_resize_and_move(self):
        look = "tell x\ntell z\ntell tall\ntell yaw\n"
        # The hero stands at 0 4, is 2 m tall and faces 180 degrees.
        log = self.play("--project", f"click 300\nkey B\nwait 90\nexpect faults 0\nshot handles\nexpect undo 0\n{look}"
                        f"drag 763 70 50\nwait 6\nexpect undo 1\nexpect faults 0\nshot turned\n{look}ctrl Z\nwait 4\nexpect yaw 180\nexpect undo 0\n"
                        f"mods shift\ndrag 763 70 50\nwait 6\nmods none\nexpect undo 1\n{look}ctrl Z\nwait 4\n"
                        f"drag 761 0 -90\nwait 6\nexpect undo 1\n{look}ctrl Z\nwait 4\nexpect tall 2\n"
                        f"drag 760 60 20\nwait 6\nexpect undo 1\n{look}ctrl Z\nwait 4\nexpect x 0\n"
                        # Two objects turn around the first one by quarters. They have no size handle.
                        f"mods ctrl\nclick 301\nmods none\nwait 4\nexpect picked 2\nnone 761\ndrag 763 70 50\nwait 6\nexpect undo 1\nexpect faults 0\nctrl S\nwait 6\nexpect dirty 0\n{look}quit\nwait 4\n",
                        size="1600x1000")
        rows = list(zip(*self.told(log, "x", "z", "tall", "yaw")))
        start, turned, coarse, taller, moved, pair = rows
        self.assertEqual(start, (0, 4, 2, 180))
        self.assertEqual((turned[:3], turned[3] % 5), (start[:3], 0))
        self.assertNotEqual(turned[3], 180)
        self.assertEqual((coarse[:3], coarse[3] % 45), (start[:3], 0))
        self.assertNotEqual(coarse[3], 180)
        self.assertGreater(taller[2], 2)
        self.assertEqual((taller[:2], taller[3]), (start[:2], 180))
        self.assertNotEqual(moved[0], 0)
        self.assertEqual(moved[1:], start[1:])
        self.assertEqual(pair[:3], start[:3])
        self.assertIn(pair[3], (0, 90, 270))
        # The same turn takes the other one, 8 m away, around the first.
        gem = next(line.split() for line in (self.project / "scene.pxs").read_text().splitlines() if " Gem " in line)
        self.assertEqual((int(gem[0]), int(gem[1])), {270: (-8, 4), 0: (0, 12), 90: (8, 4)}[pair[3]])

    def test_copy_paste_and_duplicate_one_object_or_several(self):
        mine = self.scratch / "home/studio-keys.txt"
        mine.parent.mkdir(exist_ok=True)
        mine.unlink(missing_ok=True)
        # Nothing to paste yet. Then a copy lands below the mouse, or beside
        # the original when the mouse is over a panel.
        log = self.play("--project", "wait 5\nmotion 700 400\nctrl V\nwait 3\nexpect count 3\nexpect dirty 0\n"
                  "click 301\nwait 2\nctrl C\nwait 3\nexpect count 3\nexpect dirty 0\nmotion 700 400\nctrl V\nwait 4\nexpect count 4\nexpect picked 1\nexpect undo 1\n"
                  "ctrl V\nwait 4\nexpect count 4\n"
                  "motion 60 700\nctrl V\nwait 4\nexpect count 5\nexpect faults 0\n"
                  # Ctrl+D and N, for one object and for all of them.
                  "ctrl D\nwait 4\nexpect count 6\nkey N\nwait 4\nexpect count 7\nctrl A\nwait 3\nexpect picked 7\nctrl D\nwait 4\nexpect count 14\nexpect picked 7\n"
                  "expect undo 5\nkey Delete\nwait 4\nexpect count 7\nexpect picked 0\nctrl Z\nwait 4\nexpect count 14\nctrl Z\nwait 4\nexpect count 7\n"
                  "ctrl S\nwait 6\nexpect dirty 0\nexpect faults 0\nquit\nwait 4\n")
        for said in ("Copy an object first.", "The same object stands there already.", "Copied 7 objects beside the others.", "Removed 7 objects."):
            self.assertIn(said, log)
        rows = (self.project / "scene.pxs").read_text().splitlines()
        self.assertEqual(sum(" Gem " in row for row in rows), 5)
        # Each gem still is one to collect: five rows of behaviour like the first.
        self.assertEqual(sum(bool(re.fullmatch(r"\d+ 2 0 0 0 0 0 0 0 1 1 0 100 0 -1", row)) for row in rows), 5)
        # In a text field these keys belong to the text.
        self.play("--project", "wait 5\nclick 301\nwait 2\nctrl C\nwait 2\nclick 1020\nwait 3\nexpect typing 1\nctrl V\nwait 3\nexpect count 7\nkey Escape\nwait 2\nquit\nwait 4\n")
        # Somebody gave Ctrl+D, Ctrl+V and Ctrl+0 another job before Studio did.
        chosen = "PARALLAX KEYS 1\nsave Ctrl+D\nturn-left Ctrl+V\nlook-reset Ctrl+0\n"
        mine.write_text(chosen)
        self.play("--project", "wait 5\nclick 301\nwait 2\nctrl V\nwait 3\nexpect count 7\nexpect undo 1\nctrl D\nwait 5\nexpect dirty 0\nexpect count 7\n"
                  "key N\nwait 3\nexpect count 8\nctrl C\nwait 2\nshift /\nwait 3\nexpect faults 0\nkey Escape\nwait 2\nctrl Z\nwait 3\nctrl D\nwait 5\nquit\nwait 4\n")
        self.assertEqual(mine.read_text(), chosen)
        mine.unlink()

    def test_a_right_click_opens_a_menu_and_a_box_selects(self):
        look = "tell x\ntell z\ntell picked\n"
        log = self.play("--project", f"wait 5\nkey F8\nwait 90\nexpect picked 0\n"
                        # On the ground with nothing selected there is nothing to move or paste.
                        "right 700 180\nwait 3\nexpect faults 0\nshot menu-none\nnone 132\nnone 3352\ntap 1460\nwait 3\nexpect picked 3\nkey Escape\nwait 2\n"
                        # The first line moves what is selected. That is one step.
                        f"click 302\nwait 2\nexpect undo 0\n{look}right 700 180\nwait 3\nexpect faults 0\nshot menu-ground\nexpect undo 0\ntap 132\nwait 4\nexpect undo 1\n{look}"
                        "right 740 230\nwait 3\ntap 3350\nwait 3\nright 520 200\nwait 3\ntap 3352\nwait 4\nexpect count 4\nexpect undo 2\n" + look +
                        # A drag with the right button turns the camera and opens nothing.
                        "turn 700 180 60 0\nwait 4\nnone 132\nnone 3350\nexpect undo 2\nkey F8\nwait 90\n"
                        # In the Outliner the menu has no place to move to.
                        "tap 301 right\nwait 3\nexpect faults 0\nshot menu-row\nexpect picked 1\nnone 132\nnone 3352\ntap 120\nwait 4\nexpect count 3\nctrl Z\nwait 3\nexpect count 4\n"
                        # A drag in the Outliner heading must never reach the scene.
                        "mods shift\nstretch 100 90 8 8\nwait 3\nexpect picked 1\n"
                        # Begin in the gap outside the palettes. An empty box clears, then a full box selects.
                        "stretch 12 68 8 8\nwait 3\nexpect picked 0\nmods none\nkey B\nwait 90\nmods shift\nstretch 12 68 1576 790\nwait 3\nexpect picked 4\nmods none\n"
                        "click 300\nwait 2\nmods both\nstretch 12 68 1576 790\nwait 3\nmods none\nexpect picked 4\n" + look +
                        "expect dirty 1\nctrl S\nwait 6\nquit\nwait 4\n")
        x, z, picked = self.told(log, "x", "z", "picked")
        self.assertEqual((x[0], z[0], picked[0]), (6, 0, 1))
        self.assertNotEqual((x[1], z[1]), (6, 0))
        self.assertNotEqual((x[2], z[2]), (x[1], z[1]))
        # The object that was selected stays the pivot when a box adds others.
        self.assertEqual((x[3], z[3], picked[3]), (0, 4, 4))

    def test_the_outliner_closes_large_groups_and_hides_and_locks(self):
        self.full_level()
        path = self.project / "scene.pxs"
        path.write_text(path.read_text().replace(" Box -", " Box Yard/Boxes").replace(" Gem -", " Gem Yard"))
        before = path.read_bytes()
        # 57 boxes start closed, the group around them does not.
        log = self.play("--project", "wait 5\nexpect faults 0\nnone 303\nclick 301\nwait 3\nnone 303\n"
                        # A group chosen as a whole stays closed, and so do its marks.
                        "motion 120 301\nwait 3\nexpect faults 0\nclick 1701\nwait 3\nexpect picked 57\nnone 304\n"
                        # Lock: nothing moves, removes or replaces them.
                        "motion 120 301\nwait 3\ntap 7801\nwait 3\nexpect faults 0\nkey Left\nwait 3\nkey Delete\nwait 3\nexpect undo 0\nexpect count 60\n"
                        # Hide: they leave the selection, and Play has them all.
                        "motion 120 301\nwait 3\ntap 7401\nwait 3\nkey F5\nwait 9\nexpect playing 1\nclick 202\nwait 5\nexpect undo 0\nexpect dirty 0\n"
                        "ctrl A\nwait 3\nexpect picked 3\n"
                        # Open, a single one is free again and can be changed.
                        "tap 2101\nwait 3\nclick 303\nwait 3\nkey Left\nwait 3\nexpect undo 0\nmotion 120 330\nwait 3\nexpect faults 0\ntap 7231\nwait 3\nkey Left\nwait 3\nexpect undo 1\nctrl Z\nwait 3\nexpect dirty 0\nquit\nwait 4\n",
                        size="1600x1000")
        for text in ("57 objects are locked", "It is locked. Unlock it", "57 objects are hidden here", "It can be changed again"):
            self.assertIn(text, log)
        self.assertEqual(before, path.read_bytes())

    def test_a_larger_window_shows_more(self):
        self.full_level()
        prefs = self.scratch / "home/studio-settings.txt"
        prefs.parent.mkdir(exist_ok=True)
        prefs.unlink(missing_ok=True)
        # Every page fits at every size: the panels, the menus and the dialogs.
        pages = ["click 300", "click 7001", "click 7002", *(f"press {p}" for p in ("Levels", "Goal", "World", "Rules", "Words", "Check")),
                 "click 7000", "click 216", "click 217", "click 1025", "click 215", "click 3302", "key Escape", "click 3301", "key Escape",
                 "click 780", "key Escape", "click 3100", "key Escape", "key F1", "key Escape", "key F2", "key Escape", "click 206", "until kind 1"]
        tour = "".join(f"{page}\nwait 4\nexpect faults 0\n" for page in pages)
        seen = []
        for size in ("1280x720", "1920x1080", "2560x1440", "3840x2160"):
            log = self.play("--project", f"wait 5\nexpect faults 0\nexpect panel 232\ntell rows\ntell shapes\ntell room\ntell size\n{tour}quit\nwait 4\n",
                            size=size, limit=300)
            seen.append([int(re.search(rf"^{name} is (\d+)$", log, re.M)[1]) for name in ("rows", "shapes", "room", "size")])
        rows, shapes, room, scale = zip(*seen)
        self.assertEqual(scale, (95, 100, 100, 125))
        for name, values in (("objects", rows), ("shapes", shapes), ("the scene", room)):
            self.assertEqual(sorted(set(values)), list(values), f"a larger window shows no more of {name}: {values}")
        self.assertGreater(room[2], 55)

    def test_the_interface_has_the_size_of_the_display_and_a_setting(self):
        prefs = self.scratch / "home/studio-settings.txt"
        prefs.parent.mkdir(exist_ok=True)
        prefs.unlink(missing_ok=True)
        displays = ("2560 1440 1440 1 100 100", "2560 1440 1440 1.25 100 125", "3840 2160 2160 2 100 200", "3840 2160 2160 1 100 125",
                    "3840 2160 2160 1 200 250", "5120 2880 2880 1 100 150", "1920 1080 2160 1 100 125", "2560 1440 1440 1 75 75",
                    # Panels never leave the window, whatever the setting says.
                    "1920 1080 1080 1 200 142", "1280 760 1440 2 200 100", "800 450 1080 1 100 59", "2560 1440 1440 0 100 100")
        measures = "".join(f"measure {m}\n" for m in displays)
        self.play("--project", f"wait 5\n{measures}expect size 100\nctrl =\nwait 3\nexpect size 110\nexpect faults 0\nctrl =\nwait 3\nexpect size 125\n"
                  "ctrl -\nwait 3\nexpect size 110\nexpect dirty 0\nquit\nwait 4\n", size="2560x1440")
        self.assertTrue(prefs.read_text().endswith("\nsize 110\n"), prefs.read_text())
        # It is remembered, holds while playing, and the settings page has it too.
        self.play("--project", "wait 5\nexpect size 110\nexpect panel 232\nkey F5\nwait 5\nexpect playing 1\nctrl 0\nwait 3\nexpect size 100\nexpect playing 1\n"
                  "click 202\nwait 3\nclick 780\nwait 3\nclick 810\nwait 3\nexpect size 90\nexpect faults 0\nclick 811\nwait 3\nexpect size 100\n"
                  "quit\nwait 4\n", size="2560x1440")
        self.assertNotIn("size", prefs.read_text())
        # A full window stays as it is, and a damaged line is not used.
        self.play("--project", "wait 5\nexpect size 100\nctrl =\nwait 3\nexpect size 100\nexpect faults 0\nquit\nwait 4\n", size="1280x760")
        prefs.write_text(prefs.read_text().replace("size 110", "size 113"))
        self.play("--project", "wait 5\nexpect size 100\nquit\nwait 4\n", size="2560x1440")

    def test_a_shape_is_called_by_its_name_and_not_by_the_code_of_its_file(self):
        files = {
            "mail-coach_3d5da302324feae1": "Mail coach", "signal_box_ec734de4a1b2c3d4": "Signal box",
            # Two files of one name need the end of the code, or all of it.
            "engine_55c9186068e169b3": "Engine 69b3", "engine_ae2c602ce1a20c54": "Engine 0c54", "engine": "Engine",
            "lamp_082b8e25ada87e47": "Lamp 082b8e25ada87e47", "lamp_1111111111117e47": "Lamp 1111111111117e47",
            # What an import in Studio adds, and names that only look like codes.
            "gate-174512345678901": "Gate", "wall_2024": "Wall 2024", "tower-20241229": "Tower 20241229",
            "deadbeefdeadbeef": "Deadbeefdeadbeef", "rock_0123456789abcde": "Rock 0123456789abcde"}
        slots = {}
        for i, name in enumerate(files):
            shutil.copyfile(ROOT / "models/rowboat.glb", self.project / f"models/{name}.glb")
            slots[("model", "second")[i] if i < 2 else f"asset{i}"] = f"models/{name}.glb"
        manifest = self.project / "parallax.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), **slots}))
        names = "".join(f"shape {i} {title}\n" for i, title in enumerate(files.values()))
        # The code still finds the object, for people who read it in a file.
        self.play("--project", f"wait 5\n{names}expect faults 0\nctrl F\nwait 3\ntype 3d5da302\nwait 2\nkey Return\nwait 5\nexpect picked 1\n{names}quit\nwait 3\n")
        self.assertEqual({p.stem for p in (self.project / "models").iterdir()}, {*files, "lookout", "rowboat"})

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all for recorded History")
    def test_studio_saves_are_reversible_from_mcp_and_noop_saves_leave_no_entries(self):
        from test_project_mcp import Stdio
        client = Stdio(self, self.scratch)
        scene = self.project / "scene.pxs"
        saved = scene.read_bytes()
        self.play("--project", "wait 5\nclick 301\nwait 3\nkey Left\nwait 3\nctrl S\nwait 4\n"
                  "expect dirty 0\nctrl S\nwait 3\nexpect dirty 0\nquit\nwait 3\n")
        self.assertNotEqual(scene.read_bytes(), saved)
        reply = client.call("history", project="garden")["structuredContent"]
        [snapshot] = reply["snapshots"]
        self.assertTrue(snapshot.endswith(".pxs"))
        self.assertEqual((self.project / ".mcp-history" / snapshot).read_bytes(), saved)
        args = dict(project="garden", revision=reply["revision"], snapshot=snapshot)
        view = client.call("history", id=2, **args)["structuredContent"]
        self.assertEqual(view["total"], 1)
        self.assertIn("Position X/Z", view["rows"][0]["detail"])
        client.call("revert", **args)["structuredContent"]
        self.assertEqual(scene.read_bytes(), saved)
        self.play("--project", "wait 6\nclick 1031\nwait 3\nclick 1050\nwait 3\nexpect changes 1\n"
                  "click 1034\nwait 3\nexpect selected 1\nexpect dirty 0\nexpect faults 0\nquit\nwait 3\n")

    def test_history_use_as_draft_keyboard_undo_redo_and_recovery(self):
        for theme, size in (("ink", "1280x760"), ("proof", "1920x1080")):
            with self.subTest(theme=theme, size=size), unittest.mock.patch.dict(self.env, PARALLAX_THEME=theme):
                self.setUp()
                history = self.project / ".mcp-history"
                history.mkdir()
                moved = SCENE.replace("0 -4 1 0 1 2 Gem", "-1 -4 1 0 1 2 Gem")
                point = history / "1798506164896929871-da39805f3f1c.pxs"
                point.write_text(moved)
                scene = self.project / "scene.pxs"
                log = self.play("--project", "wait 5\nclick 301\nwait 3\nclick 1031\nwait 3\nclick 1050\nwait 3\n"
                                "click 1055\nwait 3\nnone 1057\nclick 1055\nwait 3\nexpect changes 1\n"
                                "ctrl Tab\nwait 3\n" + "shift Tab\nwait 2\n" * 6 +
                                f"expect focused 1057\nshot use-{theme}\nkey Return\nwait 4\nexpect focused 0\n"
                                "expect dirty 1\nexpect draft 1\nexpect undo 1\nexpect x -1\nnone 1057\n"
                                f"expect faults 0\nshot draft-{theme}\nctrl Z\nwait 4\nexpect dirty 0\nexpect x 0\n"
                                "expect draft 0\nctrl Y\nwait 3\nexpect draft 1\nexpect x -1\ndie\n", size=size, dies=True)
                self.assertIn("Whole scene loaded as a draft", log)
                self.assertEqual(scene.read_text(), SCENE)
                self.assertEqual(list(history.iterdir()), [point])
                self.assertTrue(self.draft().endswith(SCENE + moved))
                self.play("--project", "wait 6\nkey F10\nwait 5\nexpect dirty 1\nctrl S\nwait 4\nexpect dirty 0\n"
                          "expect draft 0\nquit\nwait 4\n", size=size)
                self.assertEqual(scene.read_text(), moved)
                self.assertEqual(sorted(r.read_text() for r in history.iterdir()), sorted((moved, SCENE)))

    def test_history_refuses_newer_saves_and_combines_after_draft(self):
        history = self.project / ".mcp-history"
        history.mkdir()
        point = history / "1798506164896929871-da39805f3f1c.pxs"
        point.write_text(SCENE.replace("0 -4 1 0 1 2 Gem", "-1 -4 1 0 1 2 Gem"))
        scene = self.project / "scene.pxs"
        remote = SCENE.replace("Gem", "Ruby")
        begin = "wait 5\nclick 301\nwait 2\nclick 1031\nwait 3\nclick 1050\nwait 3\nexpect changes 1\n"
        (self.scratch / "staged").write_text(remote)
        self.play("--project", begin + "swap scene.pxs\nuntil external 1\nnone 1057\nexpect undo 0\n"
                  "expect dirty 0\nexpect draft 0\nquit\nwait 4\n")
        self.assertEqual(scene.read_text(), remote)
        scene.write_text(SCENE)
        (self.scratch / "staged").write_text(remote)
        log = self.play("--project", begin + "click 1057\nwait 3\nexpect draft 1\nswap scene.pxs\nctrl S\nwait 3\n"
                        "expect dirty 1\nexpect x -1\nctrl O\nwait 3\nkey Return\nwait 4\nexpect draft 1\n"
                        "expect dirty 1\nexpect undo 1\nctrl Z\nwait 3\nexpect x 0\nexpect dirty 0\nctrl Y\nwait 3\n"
                        "expect x -1\nctrl S\nwait 4\nexpect dirty 0\nexpect draft 0\nexpect faults 0\nquit\nwait 3\n")
        self.assertIn("Combined edits", log)
        self.assertEqual(scene.read_text(), remote.replace("0 -4 1 0 1 2 Ruby", "-1 -4 1 0 1 2 Ruby"))
        self.assertEqual([p.read_text() for p in history.iterdir() if p != point], [remote])

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all for MCP snapshots")
    def test_use_an_mcp_rule_and_placement_snapshot_only_in_the_open_level(self):
        from test_project_mcp import Stdio
        self.three_levels()
        others = [self.project / name for name in ("parallax.json", "scene.pxs", "levels/roof.pxs")]
        initial = [file.read_bytes() for file in others]
        cave = self.project / "levels/cave.pxs"
        client = Stdio(self, self.scratch)

        def call(name, **args):
            result = client.call(name, project="garden", level=2, **args)
            self.assertFalse(result.get("isError"), result["content"][0])
            return result["structuredContent"]

        changed = call("patch", revision=call("inspect")["revision"], operations=[
            dict(op="edit", id=2, x=3), dict(op="rule", index=0, event="start", action="show", object=2),
            dict(op="add", slot=1, name="Boat", x=1, z=1, height=1, yaw=0)])
        newer = cave.read_bytes()
        self.assertEqual(changed["added_ids"], [5])
        self.play("--project", "wait 5\nclick 3310\nwait 2\nclick 3321\nwait 5\nexpect open 2\n"
                  "click 301\nwait 3\nexpect x 3\nclick 1031\nwait 3\nclick 1050\nwait 3\n"
                  "click 1057\nwait 3\nexpect draft 1\nexpect undo 1\nexpect count 4\nexpect x 0\n"
                  "key F5\nwait 4\nexpect level 2\nclick 202\nwait 4\nexpect dirty 1\nctrl Z\nwait 3\n"
                  "expect count 5\nexpect x 3\nctrl Y\nwait 3\nexpect count 4\nexpect x 0\n"
                  "ctrl S\nwait 4\nexpect draft 0\nexpect dirty 0\nexpect faults 0\nquit\nwait 3\n")
        self.assertEqual([file.read_bytes() for file in others], initial)
        self.assertEqual(cave.read_text(), SPIKES.replace("0 3 2 5", "0 3 2 6").replace("\n4 4 0 1\n", "\n4 4 0 1 0 2\n"))
        points = client.call("history", project="garden")["structuredContent"]
        undo, original = points["snapshots"]
        self.assertEqual(original, changed["snapshot"])
        self.assertEqual((self.project / ".mcp-history" / undo).read_bytes(), newer)
        result = call("revert", revision=points["revision"], snapshot=undo)
        reopened = call("inspect")
        self.assertEqual(reopened["revision"], result["revision"])
        self.assertEqual(reopened["game"]["rules"][0]["rule_id"], 1)
        self.assertEqual(cave.read_bytes(), newer)
        self.assertEqual([file.read_bytes() for file in others], initial)

    def test_history_rejects_full_or_redirected_directory_and_preserves_edits(self):
        folder = self.project / ".mcp-history"
        elsewhere = self.scratch / "somewhere"
        elsewhere.mkdir()
        folder.symlink_to(elsewhere)
        edit = "wait 5\nclick 301\nwait 3\nkey Left\nwait 3\nctrl S\nwait 5\nexpect dirty 1\nquit\nwait 4\nclick 232\nwait 4\n"
        self.assertIn("Cannot save recovery point", self.play("--project", edit))
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertEqual((self.project / "scene.pxs").read_text(), SCENE)
        folder.unlink()
        folder.mkdir()
        for i in range(2048):
            (folder / f"ignored-{i}").touch()
        self.assertIn("Cannot save recovery point", self.play("--project", edit))
        self.assertEqual((self.project / "scene.pxs").read_text(), SCENE)
        self.assertEqual(len(list(folder.iterdir())), 2048)

    def test_saved_model_binding_filters_users_and_hides_compare_play(self):
        folder = self.project / ".mcp-history"
        folder.mkdir()
        meta = self.manifest()
        old = dict(meta, second="models/away.glb")
        (folder / "1798506164896929871-da39805f3f1c.json").write_text(json.dumps(old))
        self.play("--project",
                  "wait 6\nclick 301\nwait 3\nclick 1031\nwait 3\nclick 1050\nwait 3\n"
                  "expect changes 3\nnone 1056\nshot binding-users\nclick 1055\nwait 3\nexpect changes 1\n"
                  "click 1034\nwait 3\nexpect selected 1\nexpect dirty 0\nexpect faults 0\nquit\nwait 3\n")
        self.assertEqual(self.manifest(), meta)
        self.assertEqual((self.project / "scene.pxs").read_text(), SCENE)

    def test_a_refused_save_says_why(self):
        scene, manifest = self.project / "scene.pxs", self.project / "parallax.json"
        edit = "wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect dirty 1\nhook\nctrl S\nwait 5\nexpect dirty 1\nquit\nwait 5\nclick 232\nwait 5\n"
        for path, change, why in ((scene, SCENE.replace("Gem", "Gum"), "scene.pxs was changed by another program"),
                                  (manifest, manifest.read_text() + " ", "parallax.json was changed or removed by another program"),
                                  (scene, None, "scene.pxs is missing or cannot be read")):
            with self.subTest(why=why):
                self.setUp()
                staged = self.scratch / "staged"
                staged.write_text(change or "")
                log = self.play("--project", edit.replace("hook", f"{'swap' if change else 'lose'} {path.name}"))
                self.assertIn("Save refused. " + why, log)

    def test_a_rule_keeps_its_identity_through_studio_reorder_save_and_reopen(self):
        folder = self.project / ".mcp-history"
        folder.mkdir()
        (folder / "1798506164896929871-da39805f3f1c.pxs").write_text(MANY)
        scene = self.project / "scene.pxs"
        scene.write_text(MANY)
        self.play("--project", "wait 5\nclick 7002\nwait 3\npress Rules\nwait 3\npress When #5\nwait 3\n"
                  "press Earlier\nwait 3\nexpect dirty 1\nctrl Z\nwait 3\nexpect dirty 0\n"
                  "ctrl Y\nwait 3\nexpect dirty 1\nctrl S\nwait 4\nexpect dirty 0\nquit\nwait 3\n")
        saved = scene.read_text()
        self.assertEqual(saved.splitlines()[2], "12 11 3 7 0 4 2 1 3")
        self.play("--project", "wait 5\nclick 304\nwait 3\nclick 1031\nwait 3\nclick 1050\nwait 3\n"
                  "expect changes 2\nclick 1055\nwait 3\nexpect changes 1\nclick 1034\nwait 3\n"
                  "expect selected 4\nexpect dirty 0\nexpect faults 0\nquit\nwait 3\n")
        self.assertEqual(scene.read_text(), saved)

    def test_changes_after_a_headless_session_without_follow(self):
        # A durable scene saved before an agent renamed a gem, then removed a block.
        folder = self.project / ".mcp-history"
        folder.mkdir()
        (folder / "1798506164896929871-da39805f3f1c.pxs").write_text(SCENE)
        new = SCENE.replace("2 Gem -", "2 Ruby -")
        (folder / "1798506164896929872-da39805f3f1c.pxs").write_text(new)
        saved = new.replace("3 2 0 1\n", "2 2 0 1\n").replace("6 0 1 0 0 3 Block -\n", "")
        scene = self.project / "scene.pxs"
        scene.write_text(saved)
        self.play("--project",
                  "wait 6\nclick 301\nwait 3\nexpect selected 1\nclick 1031\nwait 4\nexpect tray 5\nexpect following 0\n"
                  "click 1050\nwait 3\nexpect changes 1\nclick 1051\nwait 3\nexpect changes 2\nexpect selected 1\n"
                  "click 1055\nwait 3\nexpect changes 1\nclick 1052\nwait 3\nexpect changes 0\n"
                  "click 1055\nwait 3\nexpect changes 1\nkey Escape\nwait 3\nexpect tray 5\nexpect changes 0\n"
                  "expect selected 1\nexpect undo 0\nexpect dirty 0\nexpect faults 0\nquit\nwait 2\n", size="1280x760")
        self.assertEqual(scene.read_text(), saved)

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all for recorded History")
    def test_history_compares_one_shared_recording_without_changing_the_saved_scene(self):
        from test_project_mcp import Stdio
        client = Stdio(self, self.scratch)
        path = self.project / "scene.pxs"
        saved = path.read_bytes()
        folder = self.project / ".mcp-history"
        folder.mkdir()
        (folder / "1798506164896929871-da39805f3f1c.pxs").write_bytes(saved)
        revision = client.call("inspect", project="garden")["structuredContent"]["revision"]
        shown = client.call("show", project="garden", revision=revision, plan={"steps": [{"ticks": 60}]}, tick=7)
        self.assertFalse(shown.get("isError"), shown)
        self.play("--project", "wait 6\nclick 1031\nwait 3\nclick 1050\nwait 3\nexpect changes 0\n"
                  "click 1056\nwait 6\nexpect changes 1\nclick 1056\nwait 6\nexpect changes 1\n"
                  "expect dirty 0\nexpect undo 0\nexpect faults 0\nquit\nwait 3\n", size="1280x760")
        self.assertEqual(path.read_bytes(), saved)

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all for recorded History")
    def test_shared_level_recording_compares_a_carried_ability_after_reopen(self):
        from test_project_mcp import Stdio
        client = Stdio(self, self.scratch)
        def call(name, /, **args):
            result = client.call(name, project="garden", **args)
            self.assertFalse(result.get("isError"), str(result)[:300])
            return result["structuredContent"]
        revision = call("inspect")["revision"]
        copied = call("level", action="copy", name="Next", level=1, revision=revision)
        change = call("patch", revision=copied["revision"], level=1, include_image=False,
                      operations=[dict(op="rule", event="start", index=0, action="set_dash_speed", value=75)])
        route = {"levels": [{"steps": [{"ticks": 240, "z": -100}]}] * 2}
        details = call("history", revision=change["revision"], snapshot=change["snapshot"], plan=route)
        self.assertEqual(details["replay"]["levels"][1]["entry"]["after"]["settings"], {"dash_speed": 75})
        call("show", revision=change["revision"], plan=route)
        # One edit, one first action, an inherited change and unchanged outcomes on level two.
        self.play("--project", "wait 6\nclick 1031\nwait 3\nclick 1050\nwait 3\nexpect changes 1\n"
                  "click 1056\nwait 25\nexpect changes 4\nclick 1056\nwait 25\nexpect changes 4\n"
                  "expect dirty 0\nexpect faults 0\nquit\nwait 3\n", size="1280x760")
        self.assertEqual(call("inspect")["revision"], change["revision"])

    def test_follow_is_opt_in_from_the_project_menu(self):
        (self.scratch / "staged").write_text(SCENE.replace("0 -4 1 0 1 2 Gem", "5 -4 1 0 1 2 Gem"))
        self.play("--project", "wait 6\nclick 301\nwait 3\nexpect following 0\nswap scene.pxs\n"
                  "until external 1\nexpect x 0\nclick 3300\nwait 3\nclick 1030\nwait 3\nexpect following 1\n"
                  "until x 5\nexpect external 0\nclick 3300\nwait 3\nclick 1030\nwait 3\nexpect following 0\nquit\nwait 2\n")

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all to check live MCP changes")
    def test_follow_agent_moment_pinned_across_writers_and_reopen(self):
        from test_project_mcp import Stdio
        a, b = Stdio(self, self.scratch), Stdio(self, self.scratch)
        scene = self.project / "scene.pxs"
        revision = a.call("inspect", project="garden")["structuredContent"]["revision"]
        plan = {"steps": [{"ticks": 60, "z": -100}]}
        def share(client, tick, **opts):
            result = client.call("show", project="garden", revision=revision, plan=plan, tick=tick, **opts)
            self.assertFalse(result.get("isError"), result)
            return result["structuredContent"]

        first = share(a, 15)
        shots = self.scratch / "invitations"
        shots.mkdir()
        with subprocess.Popen([self.binary, "--project", self.project, "--follow", "--fps", "60"], cwd=self.app,
                              env=dict(self.env, PX_PLAY_SCRIPT="/dev/stdin", PX_PLAY_PROJECT=str(self.project),
                                       PX_PLAY_SHOTS=str(shots), PX_PLAY_SIZE="1280x760"),
                              text=True, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as window:
            def show(tag, script):
                print(script + "\nshot " + tag, file=window.stdin, flush=True)
                deadline = time.monotonic() + 22
                while not (shots / (tag + ".png")).exists():
                    if window.poll() is not None or time.monotonic() > deadline:
                        window.kill()
                        self.fail(tag + " " + window.communicate(timeout=5)[1][-3000:])
                    time.sleep(.02)
            try:
                show("opened", "until invitation 1\nexpect tray 0\nclick 301\nwait 3\nclick 1037\nwait 2\n"
                     "expect faults 0\nclick 1038\nuntil review 3\nexpect shown 15\nexpect clip 0\n"
                     "ctrl Space\nwait 2\nexpect clip 0\nclick 1046\nwait 3\nexpect clip 1\n"
                     "key Space\nwait 4\nexpect clip 2\nkey Space\nwait 3\nuntil clip 0\nexpect shown 60\n"
                     "key Left\nwait 3\nexpect shown 14")
                second = share(b, 29, replace=first["token"])
                show("offered", "wait 60\nexpect shown 14\nkey Escape\nwait 6\nexpect selected 1\nexpect tray 6\n"
                     "expect dirty 0\nclick 1038\nuntil review 3\nexpect shown 29\nexpect faults 0\nclick 202\n"
                     "wait 6\nexpect selected 1\nclick 1039\nuntil invitation 0\nnone 1038")
                again = share(b, 29, replace=first["token"])
                self.assertTrue(again["repeated"] and again["dismissed"])
                self.assertEqual(again["token"], second["token"])
                _, log = window.communicate("quit\nwait 3\n", timeout=10)
                self.assertEqual(window.returncode, 0, log[-3000:])
            finally:
                if window.poll() is None:
                    window.kill()
        enable = "wait 6\nexpect following 0\nnone 1037\nclick 3300\nwait 3\nclick 1030\nwait 5\nclick 1037\nwait 3\n"
        self.play("--project", enable + "expect invitation 0\nnone 1038\nquit\nwait 3\n")
        share(a, 0, replace=second["token"])
        self.play("--project", enable + "expect invitation 1\nclick 1038\nuntil review 3\nexpect shown 0\n"
                  "none 1043\nkey Escape\nwait 4\nquit\nwait 3\n")
        self.assertEqual(scene.read_text(), SCENE)
        # Restoring identical bytes still invalidates a pinned recording.
        scene.write_text(SCENE)
        self.play("--project", enable + "expect invitation 2\nnone 1038\nclick 1039\nuntil invitation 0\nquit\nwait 3\n")
        revision = b.call("inspect", project="garden")["structuredContent"]["revision"]
        token = b.call("inspect", project="garden")["structuredContent"]["agent_review"]["token"]
        share(b, 30, replace=token)
        self.play("--project", enable + "click 301\nwait 3\nkey Left\nuntil invitation 3\nexpect dirty 1\n"
                  "none 1038\nexpect selected 1\nexpect x -1\nclick 1039\nuntil invitation 0\nexpect undo 1\n"
                  "ctrl Z\nwait 4\nexpect dirty 0\nquit\nwait 3\n")
        self.assertEqual(scene.read_text(), SCENE)
        self.assertEqual(self.saves(), [])

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all to check live MCP changes")
    def test_follow_committed_edits_and_protect_the_author(self):
        from test_project_mcp import Stdio
        client = Stdio(self, self.scratch)
        shots = self.scratch / "follow"
        shots.mkdir(exist_ok=True)

        def agent(name, **args):
            reply = client.call(name, project="garden", **args)
            self.assertFalse(reply.get("isError"), reply)
            return reply["structuredContent"]

        rev = agent("inspect")["revision"]
        scene = self.project / "scene.pxs"
        with subprocess.Popen([self.binary, "--project", self.project, "--follow", "--fps", "60"], cwd=self.app,
                              env=dict(self.env, PX_PLAY_SCRIPT="/dev/stdin", PX_PLAY_PROJECT=str(self.project),
                                       PX_PLAY_SHOTS=str(shots), PX_PLAY_SIZE="1600x900"),
                              text=True, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as window:
            def show(tag, script):
                # Each frame is a barrier between two independent processes.
                frame = shots / (tag + ".png")
                frame.unlink(missing_ok=True)
                print(script + "\nshot " + tag, file=window.stdin, flush=True)
                deadline = time.monotonic() + 22
                while not frame.exists():
                    if window.poll() is not None or time.monotonic() > deadline:
                        window.kill()
                        self.fail(tag + " " + window.communicate(timeout=5)[1][-3000:])
                    time.sleep(.02)

            try:
                show("watch-start", "wait 6\nclick 301\nwait 3\nuntil following 1\nexpect x 0")
                ops = [dict(op="edit", id=2, x=3, name="Ruby"),
                       dict(op="add", x=-4, z=-1, height=2, yaw=0, name="Arch")]
                agent("patch", revision=rev, operations=ops, dry_run=True)
                show("watch-preview", "wait 52\nexpect changes 0\nexpect x 0\nexpect count 3\nexpect external 0")
                rev = agent("patch", revision=rev, operations=ops)["revision"]
                show("watch-added", "until count 4\nexpect x 3\nexpect dirty 0\nexpect undo 0\nexpect external 0")
                show("watch-review", "expect changes 3\nclick 1031\nwait 4\nexpect tray 5\nexpect faults 0")
                show("watch-frame", "click 1036\nwait 3\nexpect x -4\nexpect dirty 0\nclick 1034\nwait 3\nexpect x 3")
                source = self.project / "imports/Spire.glb"
                source.parent.mkdir(exist_ok=True)
                shutil.copyfile(ROOT / "models/lookout.glb", source)
                rev = agent("add_asset", revision=rev, asset="project_glb", slot=1, file=source.name,
                            sha256=hashlib.sha256(source.read_bytes()).hexdigest())["revision"]
                show("watch-model", "wait 60\nshape 1 Spire\nexpect x 3\nexpect external 0\nexpect following 1")
                show("watch-earlier", "expect changes 4\nclick 1032\nwait 4\nexpect change_first 3\nexpect faults 0")
                show("watch-newer", "click 1033\nwait 4\nexpect change_first 0\nexpect x 3")
                original = scene.read_bytes()
                scene.write_text("unfinished")
                show("watch-rejected", "until following 3\nexpect changes 4\nexpect count 4\nexpect x 3\nexpect external 1")
                scene.write_bytes(original)
                show("watch-repaired", "until following 1\nexpect external 0\nexpect x 3")
                # Even identical restored bytes have a new file generation.
                stale = client.call("patch", project="garden", revision=rev, operations=[dict(op="edit", id=2, x=6)])
                self.assertEqual(stale["structuredContent"]["error"], "stale_revision")
                rev = agent("inspect")["revision"]
                show("watch-local", "key Left\nwait 4\nexpect x 2\nexpect dirty 1\nexpect draft 1")
                rev = agent("patch", revision=rev, operations=[dict(op="edit", id=2, name="Emerald")])["revision"]
                show("watch-paused", "until external 1\nexpect following 2\nexpect x 2\nexpect draft 1")
                _, log = window.communicate("ctrl O\nwait 3\nkey Return\nwait 5\nexpect dirty 1\nexpect x 2\n"
                                            "ctrl S\nwait 5\nexpect draft 0\nexpect dirty 0\nwait 51\n"
                                            "expect following 2\nexpect undo 1\nquit\nwait 3\n", timeout=30)
                self.assertEqual(window.returncode, 0, log[-3000:])
                self.assertIn("Combined edits", log)
                self.assertIn("#2   Ruby", log)
                self.assertIn("(0, -4)  to  (3, -4) m", log)
            finally:
                if window.poll() is None:
                    window.kill()
        saved = agent("inspect")
        self.assertNotEqual(rev, saved["revision"])
        gem = next(item for item in saved["instances"] if item["id"] == 2)
        self.assertEqual((gem["name"], gem["x"]), ("Emerald", 2))
        if os.getenv("PX_PLAY_SHOTS"):
            shutil.copytree(shots, os.environ["PX_PLAY_SHOTS"], dirs_exist_ok=True)

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all to check live MCP changes")
    def test_combine_live_mcp_patch_and_studio_edit(self):
        self.combine_live([], 3)

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all to check live MCP changes")
    def test_combine_live_mcp_additions_and_removal(self):
        saved = self.combine_live([
            dict(op="remove", id=3),
            dict(op="add", name="Gate", x=9, z=7, height=3, yaw=0, slot=0),
            dict(op="component", id=-1, role="door"),
            dict(op="add", name="Key", x=-8, z=6, height=1, yaw=0, slot=1),
            dict(op="component", id=-2, role="key", link=-1),
        ], 4)
        self.assertEqual([(i["id"], i["name"]) for i in saved["instances"]], [(1, "Hero"), (2, "Ruby"), (4, "Gate"), (5, "Key")])
        key = next(item for item in saved["game"]["components"] if item["id"] == 5)
        self.assertEqual((key["role"], key["link"]), ("key", 4))
        self.play("--project", "wait 5\nexpect count 4\nclick 301\nwait 2\nexpect x -1\nexpect dirty 0\n"
                  "key F5\nwait 4\nexpect playing 1\nclick 202\nwait 3\nquit\nwait 3\n")

    def combine_live(self, operations, count):
        from test_project_mcp import Stdio
        client = Stdio(self, self.scratch)

        def agent(name, **args):
            reply = client.call(name, project="garden", **args)
            self.assertFalse(reply.get("isError"), reply)
            return reply["structuredContent"]

        rev = agent("inspect")["revision"]
        # The pipe lets Studio stop for input while a separate MCP process
        # patches this same project. Wait for proof of the unsaved edit.
        with subprocess.Popen([self.binary, "--project", self.project, "--fps", "60"], cwd=self.app,
                              env=dict(self.env, PX_PLAY_SCRIPT="/dev/stdin", PX_PLAY_PROJECT=str(self.project),
                                       PX_PLAY_SIZE="1600x900"), text=True, stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as window:
            try:
                print("wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect dirty 1\nexpect draft 1", file=window.stdin, flush=True)
                end = time.monotonic() + 20
                while not self.draft() and time.monotonic() < end and window.poll() is None:
                    time.sleep(0.02)
                self.assertIn("-1 -4 1 0 1 2 Gem", self.draft())
                changed = agent("patch", revision=rev, operations=[dict(op="edit", id=2, name="Ruby"), *operations])
                self.assertNotEqual(rev, changed["revision"])
                _, log = window.communicate(f"ctrl O\nwait 3\nkey Return\nwait 5\nexpect dirty 1\nexpect x -1\nshot combine-{count}\n"
                                            f"expect count {count}\nctrl Z\nwait 3\nexpect dirty 0\nexpect x 0\nexpect count {count}\n"
                                            f"ctrl Y\nwait 3\nexpect x -1\nexpect count {count}\n"
                                            "ctrl S\nwait 4\nexpect dirty 0\nexpect draft 0\nquit\nwait 3\n", timeout=30)
                self.assertEqual(window.returncode, 0, log[-3000:])
                self.assertIn("Combined edits", log)
            finally:
                if window.poll() is None:
                    window.kill()
        saved = agent("inspect")
        self.assertNotEqual(changed["revision"], saved["revision"])
        gem = next(item for item in saved["instances"] if item["id"] == 2)
        self.assertEqual((gem["name"], gem["x"]), ("Ruby", -1))
        stale = client.call("patch", project="garden", revision=changed["revision"], operations=[dict(op="edit", id=2, x=10)])
        self.assertTrue(stale.get("isError"), stale)
        self.assertEqual(agent("inspect")["revision"], saved["revision"])
        return saved

    def test_combine_interrupted_draft_with_newer_scene(self):
        # The writer changed the object name after our local move. The
        # editor died before it could combine either author's edits.
        self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 4\nexpect draft 1\ndie\n", dies=True)
        scene = self.project / "scene.pxs"
        prior = self.draft()
        disk = SCENE.replace("Gem", "Ruby")
        scene.write_text(disk)
        refused = self.play("--project", "wait 5\nkey F10\nwait 3\nexpect dirty 0\nexpect draft 1\nquit\nwait 3\n")
        self.assertIn("Draft base differs", refused)
        self.assertEqual(self.draft(), prior)
        log = self.play("--project", "wait 5\nctrl F10\nwait 4\nexpect dirty 1\nexpect undo 1\nexpect draft 1\n"
                        "click 301\nwait 3\nexpect x -1\nshot recovered-rename\nctrl Z\nwait 4\nexpect dirty 0\n"
                        "expect draft 0\nctrl Y\nwait 4\nexpect dirty 1\nexpect draft 1\ndie\n", dies=True)
        self.assertIn("Draft combined", log)
        old, = self.project.glob(".parallax-prior-*")
        self.assertEqual(old.read_text(), prior)
        self.assertEqual(scene.read_text(), disk)
        expected = disk.replace("0 -4 1 0 1 2 Ruby", "-1 -4 1 0 1 2 Ruby")
        self.assertTrue(self.draft().endswith(disk + expected))
        self.play("--project", "wait 5\nkey F10\nwait 3\nexpect dirty 1\nctrl S\nwait 3\nexpect dirty 0\nquit\nwait 3\n")
        self.assertEqual(scene.read_text(), expected)
        self.assertEqual(old.read_text(), prior)

    def test_combine_draft_restores_only_the_open_level(self):
        self.three_levels()
        open_level = "wait 6\nclick 3310\nwait 2\nclick 3321\nwait 5\nexpect open 2\n"
        self.play("--project", open_level + "click 301\nwait 3\nkey Left\nwait 4\nexpect draft 1\ndie\n", dies=True)
        other = [self.project / name for name in ("parallax.json", "scene.pxs", "levels/roof.pxs")]
        before = [p.read_bytes() for p in other]
        cave = self.project / "levels/cave.pxs"
        remote = SPIKES.replace("0 Cave", "0 Ruby~Cave")
        cave.write_text(remote)
        log = self.play("--project", open_level + "ctrl F10\nwait 6\nexpect dirty 1\nexpect undo 1\nctrl S\nwait 5\nexpect draft 0\nquit\nwait 4\n")
        self.assertIn("Draft combined", log)
        self.assertNotEqual(cave.read_text(), remote)
        self.assertIn("Ruby~Cave", cave.read_text())
        self.assertEqual([p.read_bytes() for p in other], before)

    def test_combine_interrupted_draft_refuses_conflicts_and_damage(self):
        self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 4\nexpect draft 1\ndie\n", dies=True)
        scene = self.project / "scene.pxs"
        original = self.draft()
        path = self.project / ".parallax-draft"
        for data, expected in ((original, "two changes to its position"),
                               (original.replace("PARALLAX DRAFT 1\n", "PARALLAX DRAFT 1\n9 18446744073709551615\n"), "Check the draft"),
                               (original[:45], "Check the draft")):
            disk = SCENE.replace("0 -4 1 0 1 2 Gem", "2 -4 1 0 1 2 Gem")
            scene.write_text(disk)
            path.write_text(data)
            log = self.play("--project", "wait 5\nctrl F10\nwait 4\nexpect dirty 0\nexpect draft 1\nexpect undo 0\nquit\nwait 3\n")
            self.assertIn(expected, log)
            if data == original:
                self.assertNotIn("Undo one change", log)
                self.assertIn("Resolve the conflict in a copy", log)
            self.assertEqual(path.read_text(), data)
            self.assertEqual(scene.read_text(), disk)
            self.assertFalse(list(self.project.glob(".parallax-prior-*")))

    def test_combine_after_removal_and_reorder_survives_a_crash(self):
        lines = SCENE.splitlines()
        lines[2] = "2 2 0 1"
        lines[4:7] = [lines[5], lines[4]]  # Gem now comes first. Block was removed.
        disk = "\n".join(lines) + "\n"
        (self.scratch / "staged").write_text(disk)
        self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect draft 1\nswap scene.pxs\n"
                  "ctrl O\nwait 3\nkey Return\nwait 4\nexpect count 2\nexpect picked 1\nexpect x -1\nexpect z -4\nshot combined-reordered\n"
                  "ctrl Z\nwait 3\nexpect count 2\nexpect x 0\nexpect z -4\nexpect dirty 0\nctrl Y\nwait 3\nexpect x -1\nexpect draft 1\ndie\n", dies=True)
        scene = self.project / "scene.pxs"
        combined = disk.replace("0 -4 1 0 1 2 Gem", "-1 -4 1 0 1 2 Gem")
        self.assertEqual(scene.read_text(), disk)
        draft = self.draft()
        self.assertTrue(draft.endswith(disk + combined))
        # A further change after the crash must make this draft stale.
        scene.write_text(disk.replace("Gem", "Jewel"))
        log = self.play("--project", "wait 5\nkey F10\nwait 4\nexpect dirty 0\nexpect draft 1\nquit\nwait 3\n")
        self.assertIn("Recovery refused", log)
        self.assertEqual(self.draft(), draft)
        scene.write_text(disk)
        self.play("--project", "wait 5\nkey F10\nwait 4\nexpect dirty 1\nctrl S\nwait 4\nexpect draft 0\nquit\nwait 3\n")
        self.assertEqual(scene.read_text(), combined)
        self.play("--project", "wait 5\nexpect count 2\nclick 300\nwait 2\nexpect x -1\nexpect z -4\nexpect dirty 0\nquit\nwait 3\n")

    def test_combine_refuses_an_edited_deletion_or_a_dangling_rule(self):
        disk = SCENE.replace("\n3 2 0 1\n", "\n2 2 0 1\n").replace("6 0 1 0 0 3 Block -\n", "")
        broken = disk.replace("\n2 2 0 1\n", "\n2 2 1 1\n").replace("0 Garden\n", "1 0 0 3 3 0 0\n0 Garden\n")
        for scene, row, x, why in ((disk, 302, 5, "Object #3 was removed on disk and edited here"),
                                   (broken, 301, -1, "Gameplay still refers to removed object #3")):
            with self.subTest(why=why):
                self.setUp()
                (self.scratch / "staged").write_text(scene)
                log = self.play("--project", f"wait 5\nclick {row}\nwait 2\nkey Left\nwait 3\nexpect draft 1\nswap scene.pxs\n"
                                f"ctrl O\nwait 3\nkey Return\nwait 4\nexpect count 3\nexpect dirty 1\nexpect x {x}\nexpect undo 1\n"
                                "expect draft 1\ndie\n", dies=True)
                self.assertIn("Cannot combine. " + why, log)
                self.assertEqual((self.project / "scene.pxs").read_text(), scene)
                moved = SCENE.replace("6 0 1 0 0 3 Block", "5 0 1 0 0 3 Block") if row == 302 else SCENE.replace("0 -4 1 0 1 2 Gem", "-1 -4 1 0 1 2 Gem")
                self.assertTrue(self.draft().endswith(SCENE + moved))

    def test_combine_keeps_a_local_move_and_an_external_rename(self):
        disk = SCENE.replace("Gem", "Ruby")
        (self.scratch / "staged").write_text(disk)
        log = self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect dirty 1\nexpect draft 1\nswap scene.pxs\n"
                        "ctrl S\nwait 5\nexpect dirty 1\nctrl O\nwait 4\nexpect faults 0\nshot combine\nkey Escape\nwait 3\nexpect x -1\n"
                        "ctrl O\nwait 3\ntap 236\nwait 4\nexpect dirty 1\nexpect draft 1\nexpect undo 1\nexpect x -1\nshot combined\n"
                        "ctrl Z\nwait 3\nexpect dirty 0\nexpect x 0\nexpect draft 0\nctrl Y\nwait 3\nexpect dirty 1\nexpect x -1\n"
                        "expect draft 1\ndie\n", dies=True)
        self.assertIn("Combined edits", log)
        path = self.project / "scene.pxs"
        self.assertEqual(path.read_text(), disk)
        combined = disk.replace("0 -4 1 0 1 2 Ruby", "-1 -4 1 0 1 2 Ruby")
        self.assertTrue(self.draft().endswith(disk + combined))
        self.play("--project", "wait 5\nkey F10\nwait 4\nexpect dirty 1\nctrl S\nwait 4\nexpect draft 0\nexpect dirty 0\nquit\nwait 3\n")
        self.assertEqual(path.read_text(), combined)
        self.play("--project", "wait 5\nclick 301\nwait 2\nexpect x -1\nexpect dirty 0\nkey F5\nwait 4\nexpect playing 1\nclick 202\nwait 3\nquit\nwait 3\n")

    def test_combine_updates_only_the_open_level(self):
        self.three_levels()
        other = [self.project / name for name in ("parallax.json", "scene.pxs", "levels/roof.pxs")]
        before = [p.read_bytes() for p in other]
        cave = self.project / "levels/cave.pxs"
        remote = SPIKES.replace("0 Cave", "0 Ruby~Cave")
        (self.scratch / "staged").write_text(remote)
        self.play("--project", "wait 5\nclick 3310\nwait 2\nclick 3321\nwait 5\nexpect open 2\nclick 301\nwait 2\nkey Left\nwait 4\n"
                  "swap levels/cave.pxs\nctrl O\nwait 4\nkey Return\nwait 4\nexpect dirty 1\nexpect draft 1\nexpect open 2\n"
                  "key F5\nwait 4\nexpect level 2\nclick 202\nwait 3\nexpect open 2\nexpect x -1\n"
                  "ctrl S\nwait 4\nexpect dirty 0\nexpect draft 0\nquit\nwait 3\n")
        self.assertEqual(cave.read_text(), remote.replace("0 -4 1 0 1 2 Gem", "-1 -4 1 0 1 2 Gem"))
        self.assertEqual([p.read_bytes() for p in other], before)

    def test_combine_refuses_two_moves_and_keeps_both_sides(self):
        disk = SCENE.replace("0 -4 1 0 1 2 Gem", "0 -6 1 0 1 2 Gem")
        (self.scratch / "staged").write_text(disk)
        log = self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect draft 1\nswap scene.pxs\n"
                        "ctrl O\nwait 4\nexpect faults 0\nkey Return\nwait 5\nexpect dirty 1\nexpect draft 1\nexpect undo 1\nexpect x -1\n"
                        "expect z -4\nshot combine-refused\ndie\n", dies=True, size="1280x720")
        self.assertIn("Cannot combine. Object #2 has two changes to its position", log)
        self.assertEqual((self.project / "scene.pxs").read_text(), disk)
        self.assertTrue(self.draft().endswith(SCENE + SCENE.replace("0 -4 1 0 1 2 Gem", "-1 -4 1 0 1 2 Gem")))

    def test_every_edit_is_unsaved_work_in_the_draft_and_one_undo(self):
        (self.project / "scene.pxs").write_text(MANY)
        lines = ["wait 5"]
        # The window is tall enough for all 14 rows of the Outliner, or the last
        # one is only there when the step before left the list scrolled.
        # Keys, then the whole screen with an object, with two and with none.
        lines += ["sweep keys click 303 | click 7000", "sweep screen click 303 | click 7000",
                  "sweep screen click 303 | ctrl A | click 7000", "sweep keys click 303 | ctrl A | click 7000"]
        lines += [f"sweep sheet click {300 + i} | click 7001" for i in range(12)]
        # The open lists. Role and motion are boxes that show their value.
        for name in ("Enemy", "Patrol", "Colour"):
            lines.append(f"sweep sheet click 303 | click 7001 | press {name}")
        for page in ("Goal", "Player", "Attack", "Camera", "World", "Sound", "Rules", "Words", "Check"):
            lines.append(f"sweep sheet click 7002 | press {page}")
        for rule in ("At the start", "When #5", "When 2"):
            lines.append(f"sweep sheet click 7002 | press Rules | press {rule}")
        # Edits with the mouse in the view. The steps above also moved the camera,
        # so go to the object first: a handle outside the view cannot be dragged.
        lines += ["click 303", "key B", "wait 90", "edit drag 760 60 20", "right 760 430", "wait 3", "edit tap 132",
                  "click 303", "click 215", "wait 3", "tap 3360", "wait 3", "edit tap 3000", "quit", "wait 5"]
        log = self.play("--project", "\n".join(lines) + "\n", rate="0", limit=600, size="1600x1000")
        swept = [int(line.split("|")[1].split()[0]) for line in log.splitlines() if line.startswith("swept")]
        self.assertGreater(sum(swept), 300, "the sweep found too few edits to mean anything")

    def test_the_hub_makes_a_finished_game_with_one_click(self):
        # px new checks each game with this tool before it writes a project.
        self.checker()
        library = self.scratch / "library"
        self.play("--hub", "wait 10\nexpect kind 1\nexpect faults 0\nclick 3091\nuntil kind 2\nwait 20\nexpect faults 0\n"
                  "expect dirty 0\nkey F5\nwait 5\nexpect playing 1\nclick 202\nwait 3\nexpect playing 0\nquit\nwait 5\n")
        # The arrows choose a game in New project. A second Fox Garden gets its own name.
        self.play("--hub", "wait 10\nkey N\nwait 3\nexpect faults 0\nkey Down\nwait 2\nkey Down\nwait 2\ntype My_Yard\nwait 2\n"
                  "key Return\nuntil kind 2\nwait 5\nquit\nwait 5\n")
        self.play("--hub", "wait 10\nclick 3091\nuntil kind 2\nwait 5\nquit\nwait 5\n")
        self.assertEqual({"Fox_Garden", "Fox_Garden_2", "My_Yard"}, {p.name for p in library.iterdir()} & {"Fox_Garden", "Fox_Garden_2", "Fox_Garden_3", "My_Yard"})
        self.assertIn("\n0 My~Yard\n", (library / "My_Yard/scene.pxs").read_text())

    def test_sound_files_are_added_named_and_used_by_name(self):
        """Game > Sound: a file from the disk, its name, a cue, a rule, and no way to take out what is used."""
        self.checker()
        file = self.scratch / "Old gate.wav"
        with wave.open(str(file), "wb") as out:
            out.setnchannels(1), out.setsampwidth(2), out.setframerate(44100)
            out.writeframes(b"".join(int(9000 * math.sin(i / 9)).to_bytes(2, "little", signed=True) for i in range(22050)))
        self.enterContext(unittest.mock.patch.dict(self.env, PX_PLAY_FILE=str(file)))
        manifest = lambda: json.loads((self.project / "parallax.json").read_text())
        log = self.play("--project", "wait 5\nclick 7002\nwait 3\npress Sound\nwait 3\nsaid WHEN SOMETHING HAPPENS\nexpect faults 0\n"
                        "press + Effect\nwait 260\nsaid Old gate\nexpect dirty 0\npress Old gate\nwait 3\n"
                        "field Name\nwait 2\nwipe 20\ntype Creak\nkey Return\nwait 4\nsaid Creak\nless Volume\nwait 4\n"
                        "press Door opens\nwait 3\nchip Creak\nwait 4\nexpect faults 0\nexpect dirty 0\n"
                        "press Take it out\nwait 4\nsaid Creak\nexpect dirty 0\nquit\nwait 5\n")
        self.assertIn("is still used by", log)
        doc = manifest()
        [row] = doc["sounds"]
        self.assertEqual((row["id"], row["name"], row["kind"], doc["cues"]), (1, "Creak", "effect", {"open": 1}))
        self.assertLess(row["volume"], 100)
        self.assertTrue((self.project / row["file"]).is_file())

    def test_the_hub_keeps_your_own_games(self):
        """Picture, rename, copy and the trash of the system, and a name that is taken."""
        library = self.scratch / "library"
        for old in library.iterdir():
            shutil.rmtree(old)
        for name, age in (("Night_Mail", 100), ("Old_Harbor", 200000)):
            shutil.copytree(self.project, library / name)
            (library / name / "builds").mkdir()
            (library / name / ".mcp-history").mkdir()
            for path in library.glob(f"{name}/*.*"):
                os.utime(path, (time.time() - age,) * 2)
        scene = (library / "Night_Mail/scene.pxs").read_bytes()
        gone = "".join("key Backspace\n" for _ in range(36))
        # The newest game is first. Opening it takes the picture.
        log = self.play("--hub", "wait 10\nexpect kind 1\nclick 600\nuntil kind 2\nwait 70\nexpect faults 0\nkey Escape\nuntil kind 1\nwait 10\n"
                        "click 3430\nwait 3\nclick 3560\nwait 3\n" + gone + "type Old Harbor\nwait 2\nkey Return\nwait 5\n"  # taken
                        + gone + "type Night Van\nwait 2\nkey Return\nwait 10\nexpect faults 0\n"
                        "click 3430\nwait 3\nclick 3561\nwait 3\nkey Return\nwait 150\nexpect faults 0\nkey Escape\nwait 5\n")
        self.assertIn("There is already a game with this name.", log)
        self.assertEqual(sorted(p.name for p in library.iterdir()), ["Night_Van", "Night_Van_copy", "Old_Harbor"])
        for name in ("Night_Van", "Night_Van_copy"):
            self.assertEqual((library / name / "scene.pxs").read_bytes(), scene)
            self.assertEqual((library / name / ".parallax-picture.png").read_bytes()[:4], b"\x89PNG")
        self.assertFalse((library / "Night_Van_copy/builds").exists() or (library / "Night_Van_copy/.mcp-history").exists())
        self.assertFalse((library / "Old_Harbor/.parallax-picture.png").exists())
        if shutil.which("gio"):
            # Cancel first. Then the last game goes, and the trash has it.
            self.play("--hub", "wait 10\nclick 3432\nwait 3\nclick 3562\nwait 3\nkey Escape\nwait 5\nexpect kind 1\n"
                      "click 3432\nwait 3\nclick 3562\nwait 3\nkey Return\nwait 100\nexpect faults 0\nkey Escape\nwait 5\n")
            self.assertEqual(sorted(p.name for p in library.iterdir()), ["Night_Van", "Night_Van_copy"])
            self.assertTrue((self.scratch / "data/Trash/files/Old_Harbor/scene.pxs").is_file())

    @unittest.skipUnless((ROOT / "bin/parallax").is_file(), "needs bin/parallax from make")
    def test_the_hub_draws_a_picture_of_a_game_that_only_agents_touched(self):
        library, player = self.scratch / "library", self.app / "bin/parallax"
        for old in library.iterdir():
            shutil.rmtree(old)
        shutil.copyfile(ROOT / "bin/parallax", player)
        player.chmod(0o755)
        self.addCleanup(player.unlink)
        for name in ("Good", "Broken"):
            shutil.copytree(self.project, library / name)
        (library / "Broken/scene.pxs").write_text("PARALLAX 6\nnothing\n")
        self.play("--hub", "wait 400\nexpect kind 1\nexpect faults 0\nkey Escape\nwait 5\n")
        self.assertEqual((library / "Good/.parallax-picture.png").read_bytes()[16:24], struct.pack(">II", 872, 560))
        self.assertEqual([p.name for p in (library / "Broken").glob(".parallax*")], [])

    def test_a_game_opens_in_its_own_world_with_nothing_selected(self):
        prefs = self.scratch / "home/studio-settings.txt"
        prefs.parent.mkdir(exist_ok=True)
        prefs.unlink(missing_ok=True)
        # No key for an object does anything until one is picked. Ctrl+G is
        # not G. Tab begins with the first object.
        self.play("--project", "wait 5\nexpect picked 0\nexpect dressed 1\nexpect faults 0\n"
                  "key N\nwait 2\nkey Delete\nwait 2\nkey 1\nwait 2\nkey Right\nwait 2\nctrl G\nwait 2\nctrl T\nwait 2\nexpect typing 0\n"
                  "expect count 3\nexpect undo 0\nexpect dirty 0\nexpect dressed 1\n"
                  "ctrl 2\nwait 3\nsaid Click an object in the view or in the Outliner. Then choose here what it does in the game.\nctrl 1\nwait 2\n"
                  "key Tab\nwait 3\nexpect picked 1\nkey Right\nwait 3\nexpect undo 1\nctrl Z\nwait 3\nctrl A\nwait 3\nexpect picked 3\n"
                  "key G\nwait 3\nexpect dressed 0\nexpect dirty 0\nquit\nwait 5\n")
        # The grid stays on for the next start, until G is pressed again.
        self.assertIn("\ngrid 1\n", prefs.read_text())
        self.play("--project", "wait 5\nexpect dressed 0\nkey G\nwait 3\nexpect dressed 1\nkey F5\nwait 5\nexpect playing 1\n"
                  "click 202\nwait 3\nexpect picked 0\nexpect dressed 1\nquit\nwait 5\n")
        self.assertNotIn("grid", prefs.read_text())

    def test_every_shortcut_is_on_one_page_and_can_change(self):
        table = re.findall(r'^    \{"([a-z0-9-]+)","', (ROOT / "graphics/studio_keys.h").read_text(), re.M)
        row = {name: 3110 + i for i, name in enumerate(table)}
        home = self.scratch / "home"
        home.mkdir(exist_ok=True)
        mine = home / "studio-keys.txt"
        mine.unlink(missing_ok=True)
        scene = self.project / "scene.pxs"
        # Save moves to Ctrl+E. W belongs to the camera, so it is refused.
        self.play("--project", f"wait 5\nshift /\nwait 3\nexpect faults 0\ntype save\nwait 2\nexpect faults 0\nclick {row['save']}\nwait 2\n"
                  f"key W\nwait 2\nctrl E\nwait 2\nkey Escape\nwait 2\nclick 300\nwait 2\nkey Right\nwait 3\nexpect dirty 1\n"
                  "ctrl S\nwait 3\nexpect dirty 1\nctrl E\nwait 3\nexpect dirty 0\nquit\nwait 5\n")
        self.assertEqual(mine.read_text(), "PARALLAX KEYS 1\nsave Ctrl+E\n")
        # It is remembered. Duplicate takes X from Remove, which keeps Delete.
        # Nothing changes before Enter answers the warning.
        self.play("--project", f"wait 5\nshift /\nwait 3\nclick {row['duplicate']}\nwait 2\nkey X\nwait 2\nkey Escape\nwait 2\nkey Escape\nwait 2\n"
                  "click 300\nwait 2\nexpect count 3\nkey N\nwait 3\nexpect count 4\nctrl Z\nwait 3\nexpect count 3\n"
                  f"shift /\nwait 3\nclick {row['duplicate']}\nwait 2\nkey X\nwait 2\nkey Return\nwait 2\nkey Escape\nwait 2\n"
                  "key X\nwait 3\nexpect count 4\nkey Delete\nwait 3\nexpect count 3\nctrl E\nwait 3\nexpect dirty 0\nquit\nwait 5\n")
        self.assertEqual(mine.read_text(), "PARALLAX KEYS 1\nsave Ctrl+E\nduplicate X\nremove Delete\n")
        # One button brings every usual key back.
        self.play("--project", "wait 5\nshift /\nwait 3\nclick 3101\nwait 2\nkey Escape\nwait 2\nclick 300\nwait 2\nkey Right\nwait 3\nctrl S\nwait 3\nexpect dirty 0\nquit\nwait 5\n")
        self.assertEqual(mine.read_text(), "PARALLAX KEYS 1\n")
        # A file with one key for two actions counts as no file at all, and stays.
        for broken in ("PARALLAX KEYS 1\nsave Ctrl+O\n", "PARALLAX KEYS 1\nsave W\n", "PARALLAX KEYS 2\n", "x" * 9000):
            mine.write_text(broken)
            self.play("--project", "wait 5\nclick 300\nwait 2\nkey Right\nwait 3\nctrl S\nwait 3\nexpect dirty 0\nquit\nwait 5\n")
            self.assertEqual(mine.read_text(), broken)
        # On a French keyboard "!" is a key of its own. It is read back as itself.
        mine.write_text("PARALLAX KEYS 1\nremove !\n")
        self.play("--project", f"wait 5\nshift /\nwait 3\nclick {row['save']}\nwait 2\nctrl E\nwait 2\nkey Escape\nwait 2\nquit\nwait 5\n")
        self.assertEqual(mine.read_text(), "PARALLAX KEYS 1\nsave Ctrl+E\nremove !\n")
        mine.unlink()
        self.assertTrue(scene.read_text().startswith("PARALLAX 6"))

    def test_no_text_in_studio_names_a_key_by_hand(self):
        # A shortcut in a sentence is written {save}, so it follows the table.
        sources = sorted((ROOT / "graphics").glob("studio*")) + [ROOT / name for name in (
            "graphics/welcome.h", "graphics/team.h", "studio.blood", "studio_sheet.blood")]
        for path in sources:
            for number, line in enumerate(path.read_text().splitlines(), 1):
                for text in re.findall(r'"((?:[^"\\\\]|\\\\.)*)"', line.split("//")[0]):
                    if "such as Ctrl" in text or text.startswith("Cycle saved settings"):
                        continue
                    self.assertIsNone(re.search(r"\bCtrl ?\+ ?(?:[A-Z0-9,]\b|Shift)|\bShift\+F?\d|\bF\d{1,2}\b", text), f"{path.name}:{number} {text}")
        names = set(re.findall(r'^    \{"([a-z0-9-]+)","', (ROOT / "graphics/studio_keys.h").read_text(), re.M))
        for path in [path for path in sources if path.suffix != ".blood"]:
            for name in re.findall(r'"[^"\n]*?\{([a-z][a-z0-9-]+)\}', path.read_text()):
                self.assertIn(name, names, path.name)

    def test_play_without_a_player_shows_what_is_missing(self):
        self.play("--project", "wait 5\nclick 300\nwait 2\nctrl 2\nwait 3\npress Remove behavior\nwait 3\n"
                  "key F5\nwait 3\nexpect playing 0\nsaid IS IT READY TO PLAY\nsaid Nothing has the player role\n"
                  "ctrl Z\nwait 3\nunsaid Nothing has the player role\nkey F5\nwait 3\nexpect playing 1\n"
                  "click 202\nwait 3\nexpect playing 0\nquit\nwait 5\n")

    def test_a_plain_grid_project_becomes_a_game(self):
        manifest = self.manifest()
        del manifest["play"]
        (self.project / "parallax.json").write_text(json.dumps(manifest))
        plain = "PARALLAX 4\n0 3 2 4" + " -1" * 16 + "\n0 4 2 180 1 1\n0 -4 1 0 1 2\n"
        (self.project / "scene.pxs").write_text(plain)
        self.play("--project", "wait 5\nnone 7001\nclick 7011\nwait 4\nsaid What should it be\nnone 7011\n"
                  "press Player\nwait 3\nclick 7000\nwait 3\nquit\nwait 5\nclick 232\nwait 5\n")
        self.assertEqual(self.manifest()["play"], "game")
        self.assertEqual((self.project / "scene.pxs").read_text(), plain, "an unsaved role stays out of the file")


if __name__ == "__main__":
    unittest.main()
