"""Play a small game in the real player and in Studio with offscreen SDL events."""

import hashlib
import json
import math
import os
import re
from pathlib import Path
import resource
import runpy
import shutil
import signal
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
import intake_samples  # noqa: E402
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

# The start lies in a stall. Eight coins buy a potion for three and one map for
# five. The bag has one free choice worth five points.
_stall = SCENE.replace("\n6 0 1 0 0 3 Block -", "\n0 4 1 0 0 3 Stall -").splitlines()
_stall[2] = "3 3 4 6"
SHOP = "\n".join([*_stall[:-1], "3 15 0 0 30 0 0 0 0 0 0 0 100 0 -1", "1 0 0 35 0 8 0", "24 3 3 36 0 1 6", "28 3 5 37 0 1 7", "33 0 0 6 0 5 8",
                  "0 Garden", "6 Potion:~heals~one~heart", "7 Old~map", "8 Beg:~five~points,~once", "37 Coins", "41 Fox~stall", ""])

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

    def _fresh_hub(self, name, *tools):
        """A new library and preferences, and only the helpers this journey needs."""
        for item in ("bin/play", "bin/character", *tools):
            target = self.app / item
            if not target.exists():
                if item.startswith("bin/") and not (ROOT / item).is_file():
                    self.skipTest(f"Run make {item} first")
                shutil.copy2(ROOT / item, target)
                self.addCleanup(target.unlink)
        library, home = self.scratch / (name + " games"), self.scratch / (name + " preferences")
        library.mkdir()
        home.mkdir()
        self.project = library / name
        self.env = dict(self.env, PARALLAX_PROJECTS=str(library), PARALLAX_HOME=str(home),
                        PARALLAX_PYTHON=sys.executable, PARALLAX_THEME="ink")

    def test_hub_wide_valley_one_click_and_first_steps(self):
        # The last starter used to share the dismiss button's action number.
        self._fresh_hub("Wide_Valley", "bin/forge")
        self.play("--hub", "wait 6\nexpect kind 1\nexpect faults 0\ntap 3096\nuntil kind 2\nwait 12\n"
                  "expect faults 0\nexpect dirty 0\nnone 3098\nshot wide-created\n"
                  "key F5\nwait 14\nexpect playing 1\nshot wide-play\nclick 202\nwait 4\n"
                  "expect playing 0\nexpect faults 0\nshot wide-stopped\nclick 3098\nwait 4\nexpect picked 1\n"
                  "click 3097\nwait 3\nnone 3097\nexpect dirty 0\nquit\nwait 4\n")
        self.assertTrue((self.project / "scene.world/index.pxr").is_file())
        self.assertIn(b"\n0 Wide~Valley\n", (self.project / "scene.pxs").read_bytes())

    def test_studio_creation_edit_play_and_desktop_export_retry(self):
        import player
        self._fresh_hub("Orchard_Run", "bin/parallax", "graphics/ui_font_license.txt", "THIRD_PARTY_LICENSES.md")
        # Choose Fox Garden, move the fox one metre up the path and try the unsaved game.
        find = "ctrl F\nwait 2\ntype Fox\nwait 2\nkey Return\nwait 5\nexpect picked 1\n"
        desktop = "tap 3301\nwait 3\ntap 205\nwait 2\nuntil task 0\nwait 2\n"
        log = self.play("--hub",
                        "wait 5\nexpect kind 1\nkey N\nwait 3\nkey Down\nkey Down\ntype Orchard_Run\nwait 3\n"
                        "expect faults 0\nshot orchard-create\nkey Return\nuntil kind 2\nwait 10\n"
                        "expect dirty 0\nexpect faults 0\nshot orchard-scene\n" + find +
                        "expect z 11\nkey Up\nwait 4\nexpect z 10\nexpect undo 1\nexpect draft 1\nshot orchard-edit\n"
                        "key F5\nwait 4\nexpect playing 1\ndown W\nwait 12\nup W\nshot orchard-play\n"
                        "key Escape\nwait 14\nexpect menu 2\nshot orchard-pause\nkey F5\nwait 5\nexpect menu 0\n"
                        "key Escape\nwait 4\nexpect menu 2\nclick 202\nwait 5\n"
                        "expect playing 0\nexpect picked 1\nexpect z 10\nexpect dirty 1\nshot orchard-stop\n"
                        "ctrl Z\nwait 4\nexpect z 11\nexpect dirty 0\nctrl Y\nwait 4\nexpect z 10\nexpect dirty 1\n" +
                        desktop + "expect dirty 1\nexpect draft 1\nshot orchard-save-first\n"
                        "ctrl S\nwait 5\nexpect dirty 0\nexpect draft 0\nshot orchard-saved\n"
                        "key Escape\nuntil kind 1\nwait 6\ntap 600\nuntil kind 2\nwait 5\n" + find +
                        "expect z 10\nexpect dirty 0\nexpect undo 0\nquit\nwait 5\n")
        self.assertIn("Studio | Save your scene before building.", log)
        self.assertEqual(self.saves(), [])
        scene, builds = self.project / "scene.pxs", self.project / "builds"
        saved = scene.read_bytes()
        self.assertRegex(saved, rb"\n0 10 \d+ 180 0 \d+ Fox -\n")
        self.assertFalse(builds.exists())

        # An ordinary file blocks the output directory. A failed export must
        # keep it intact and release the lock so the editor can still save.
        builds.write_bytes(b"keep this file")
        self.env["PARALLAX_THEME"] = "proof"
        failed = self.play("--project", "wait 5\n" + desktop + "shot orchard-blocked\n"
                           "ctrl S\nwait 4\nexpect dirty 0\nquit\nwait 4\n", size="1280x720")
        self.assertIn("Studio | Desktop export failed", failed)
        self.assertNotIn("Studio | Exported builds/", failed)
        self.assertIn("Studio | Saved scene", failed)
        self.assertEqual(builds.read_bytes(), b"keep this file")
        self.assertEqual(scene.read_bytes(), saved)
        builds.unlink()
        done = self.play("--project", "wait 5\ntap 3301\nwait 3\nkey Down\nwait 3\nshot orchard-export\n"
                         "key Return\nwait 2\nuntil task 0\nwait 3\nexpect dirty 0\nexpect faults 0\n"
                         "shot orchard-done\nquit\nwait 4\n", size="1280x720")
        folder, = builds.iterdir()
        self.assertIn("Studio | Exported builds/" + folder.name, done)
        self.assertEqual(scene.read_bytes(), saved)
        self.assertEqual((folder / "project/scene.pxs").read_bytes(), saved)
        self.assertFalse((folder / "project/.mcp-history").exists())
        self.assertFalse((folder / "project/.parallax-draft").exists())
        self.assertEqual((folder / "bin/orchard_run").read_bytes(), (ROOT / "bin/parallax").read_bytes())
        player.verify(folder)  # Every file and receipt in this build, including the licences.

    def saves(self):
        return sorted((self.scratch / "data").rglob("*.pxsave"))

    def test_player_wins_restarts_pauses_and_mutes(self):
        self.play("--play-project", "wait 3\nexpect menu 1\nexpect saved 0\nkey Return\nwait 2\nexpect menu 0\n"
                  "down W\nuntil got 1\nup W\nuntil menu 3\nkey R\nwait 2\nexpect menu 0\nexpect score 0\n"
                  "key Escape\nwait 2\nexpect menu 2\nkey Escape\nwait 2\nexpect menu 0\n"
                  "key M\nwait 2\nexpect muted 1\nkey Escape\nwait 2\nkey Down\nwait 1\nkey Down\nwait 1\nkey Return\nwait 2\n")
        self.assertEqual(len(self.saves()), 1, "leaving a running game keeps it")

    def test_a_gamepad_plays_the_whole_game(self):
        # South starts, the stick walks, Start pauses and unplugging pauses too.
        self.play("--play-project", "wait 3\nexpect menu 1\npad on\nwait 3\nbutton a 1\nwait 2\nbutton a 0\nwait 2\n"
                  "expect menu 0\nstick 0 -12\nwait 30\nexpect got 0\nstick 0 0\nwait 2\nbutton start 1\nwait 2\nbutton start 0\n"
                  "wait 2\nexpect menu 2\nbutton b 1\nwait 2\nbutton b 0\nwait 2\nexpect menu 0\n"
                  "pad off\nwait 3\nexpect menu 2\npad on\nwait 3\nbutton b 1\nwait 2\nbutton b 0\nwait 2\nexpect menu 0\n"
                  "stick 0 -100\nuntil menu 3\nstick 0 0\nexpect got 1\nkey Escape\nwait 3\n")

    def test_a_shop_and_the_bag_with_keys_a_gamepad_and_the_mouse(self):
        (self.project / "scene.pxs").write_text(SHOP)
        begin = "wait 3\nkey Return\nwait 30\nexpect menu 0\nexpect near 1\nexpect stock 800\nshot shop-prompt\n"
        # E opens without acting. The same press buys nothing, the next ones do.
        self.play("--play-project", begin + "down E\nwait 40\nexpect menu 6\nexpect wares 2\nexpect choice 0\nexpect stock 800\nup E\nwait 2\n"
                  "shot shop-open\nkey E\nwait 3\nexpect stock 510\nkey Down\nwait 2\nkey Return\nwait 3\nexpect stock 11\nshot shop-sold\n"
                  "key Return\nwait 3\nkey Up\nwait 2\nkey Return\nwait 3\nexpect stock 11\n"
                  # R restarts nowhere by accident. Escape leaves, and the held game goes on.
                  "key R\nwait 2\nexpect menu 6\nkey Escape\nwait 2\nexpect menu 0\nexpect pressed 0\n"
                  "key B\nwait 20\nexpect menu 6\nexpect wares 1\nshot shop-bag\nkey Return\nwait 3\nexpect score 5\nkey B\nwait 2\nexpect menu 0\n"
                  "down W\nuntil got 1\nup W\nuntil menu 3\nkey Escape\nwait 3\n")
        shutil.rmtree(self.scratch / "data", ignore_errors=True)
        press = "button {0} 1\nwait 2\nbutton {0} 0\nwait 20\n".format
        self.play("--play-project", "wait 3\npad on\nwait 3\n" + begin + press("x") + "expect menu 6\n" + press("a") + "expect stock 510\n"
                  + press("dpdown") + "expect choice 1\n" + press("a") + "expect stock 11\nshot shop-pad\n" + press("b") + "expect menu 0\n"
                  + press("y") + "expect menu 6\nexpect wares 1\n" + press("a") + "expect score 5\n" + press("y") + "expect menu 0\nkey Escape\nwait 2\nquit\nwait 3\n")
        shutil.rmtree(self.scratch / "data", ignore_errors=True)
        # The gap between two rows buys nothing. Hit the centres of each
        # row and of Close on the two-row, 348-unit page at 1600 x 900.
        self.play("--play-project", begin + "key E\nwait 30\nhold 800 455\nwait 2\nlift 800 455\nwait 2\nexpect stock 800\n"
                  "motion 800 503\nwait 2\nexpect choice 1\nhold 800 503\nwait 2\nlift 800 503\nwait 2\n"
                  "expect stock 301\nhold 800 411\nwait 2\nlift 800 411\nwait 2\nexpect stock 11\n"
                  "hold 728 612\nwait 2\nlift 728 612\nwait 2\nexpect menu 0\nquit\nwait 3\n")

    # Lines of px_play_words: 70 words, then labels, captions and three for each row of the controls.
    MOVES, ROW = 70, 83

    def test_keys_are_chosen_kept_and_used_with_a_keyboard_a_gamepad_and_the_mouse(self):
        (self.project / "scene.pxs").write_text(SHOP)
        moves, row = self.MOVES, self.ROW
        # The last button of the title. Four ways, dash, action, bag, then captions, standard keys and Done.
        title = "wait 3\nexpect menu 1\nkey Up\nwait 2\nkey Return\nwait 3\nexpect menu 7\nexpect choice 0\n"
        self.play("--play-project", title + "expect keys 10\nexpect asks -1\nshot controls\n"
                  f"line {row} Forward\nline {row+1} W\nline {row+12} Dash\nline {row+13} Space\nline {row+15} Use\nline {row+16} E\nline {row+17} X\nline {row+18} Bag\n"
                  # Forward on T. P, the arrows' menu keys and Escape are no answer.
                  "key Return\nwait 2\nexpect asks 0\nshot controls-asks\nkey P\nwait 2\nexpect asks 0\nkey Escape\nwait 2\nexpect asks -1\nexpect menu 7\n"
                  f"key Return\nwait 2\nkey T\nwait 2\nexpect asks -1\nline {row+1} T\nline {moves} TASD\n"
                  # The bag on E: the action key gets B.
                  + "key Down\nwait 2\n" * 6 + f"expect choice 6\nkey Return\nwait 2\nkey E\nwait 2\nline {row+19} E\nline {row+16} B\n"
                  "key Down\nwait 2\nkey Return\nwait 2\n" + f"line {row+22} On\nkey Up\nkey Down\nkey Down\nkey Down\nwait 2\nexpect choice 9\nkey Return\nwait 3\n"
                  "expect menu 1\nexpect choice 2\nkey Down\nwait 2\nkey Return\nwait 30\nexpect menu 0\nexpect near 1\nshot controls-prompt\n"
                  # B opens the shop now and E the bag, W is no way and T is one.
                  "key B\nwait 30\nexpect menu 6\nexpect wares 2\nkey Escape\nwait 3\nexpect menu 0\nkey E\nwait 30\nexpect menu 6\nexpect wares 1\nkey E\nwait 3\nexpect menu 0\n"
                  "down W\nwait 150\nexpect got 0\nup W\ndown T\nuntil got 1\nup T\nuntil menu 3\nkey Escape\nwait 3\n")
        kept = next((self.scratch / "data").rglob("controls.txt"))
        self.assertEqual(kept.read_text(), "1 23 4 22 7 44 225 5 8 0 1 2 3 1\n")
        # The next start has them. The mouse sets the standard keys back, and captions stay.
        self.play("--play-project", title + f"line {row+1} T\n" + "key Down\nwait 2\n" * 8 + f"key Return\nwait 3\nline {row+1} W\nline {row+19} B\nkey Escape\nwait 3\nexpect menu 1\nquit\nwait 3\n")
        self.assertEqual(kept.read_text(), "1 26 4 22 7 44 225 8 5 0 1 2 3 1\n")
        # A pad: attack and bag change places from the pause menu, and both work.
        press = "button {0} 1\nwait 2\nbutton {0} 0\nwait 20\n".format
        self.play("--play-project", "wait 3\npad on\nwait 3\n" + press("a") + "expect menu 0\n" + press("start") + "expect menu 2\n"
                  + press("dpup") + press("a") + "expect menu 7\n" + press("dpdown") * 5 + press("a") + "expect asks 5\n" + press("y")
                  + f"expect asks -1\nline {row+17} Y\nline {row+20} X\nshot controls-pad\n" + press("b") + "expect menu 2\n" + press("b") + "expect menu 0\n"
                  + press("x") + "expect menu 6\nexpect wares 1\n" + press("x") + "expect menu 0\n" + press("y") + "expect menu 6\nexpect wares 2\n"
                  + press("a") + "expect stock 510\nkey Escape\nwait 3\nquit\nwait 3\n")
        self.assertEqual(kept.read_text(), "1 26 4 22 7 44 225 8 5 0 1 3 2 1\n")
        # A damaged file counts as none.
        kept.write_text("1 26 26\n")
        self.play("--play-project", title + f"line {row+1} W\nline {row+17} X\nquit\nwait 3\n")

    def test_captions_and_translated_menus_from_the_title_to_the_end(self):
        names = re.findall('"([a-z_]+)"', re.search(r"MENU_NAMES:\[str;\d+\] = \[(.*?)\]", (ROOT / "play/menu_words.blood").read_text(), re.S)[1])
        said = dict(start=("Los", "Mulai"), paused=("Pausiert", "Jeda"), resume=("Weiter", "Lanjut"), play_again=("Nochmal", "Main lagi"), score=("Punkte", "Skor"),
                    controls=("Tasten", "Kendali"), move=("Laufen", "Gerak"), done=("Fertig", "Selesai"), heard_hit=("Treffer", "Kena"))
        words = {100+2*names.index(name)+i: word for name, pair in said.items() for i, word in enumerate(pair)}
        lines = SCENE.splitlines()
        lines[2] = f"3 2 2 {3+len(words)}"
        scene = [*lines[:-1], "1 0 0 6 0 5 0", "9 0 10 8 0 1 0", "0 Garden", "49 Deutsch", "99 Indonesia", *(f"{i} {w.replace(' ', '~')}" for i, w in sorted(words.items())), ""]
        (self.project / "scene.pxs").write_text("\n".join(scene))
        row = self.ROW
        self.play("--play-project", "wait 3\nline 0 Los\nline 5 Pausiert\nline 9 Main menu\nshot words-title\nkey Up\nwait 2\nkey Up\nwait 2\nexpect choice 2\nkey Return\nwait 3\n"
                  "line 0 Mulai\nline 5 Jeda\nshot words-other\nkey Down\nwait 2\nkey Return\nwait 3\nexpect menu 7\n"
                  f"line {row+15} Captions\nkey Up\nkey Up\nkey Up\nwait 2\nkey Return\nwait 2\nline {row+16} On\nshot words-controls\nkey Escape\nwait 3\n"
                  "key Down\nwait 2\nkey Return\nwait 20\nexpect menu 0\nexpect captions 0\nuntil captions 1\n" + f"line {row-3} =Kena\nshot words-heard\nkey Escape\nwait 30\nexpect captions 0\nexpect menu 2\nshot words-pause\nkey Return\nwait 3\n"
                  "down W\nuntil got 1\nup W\nuntil menu 3\nwait 40\nshot words-won\nkey Escape\nwait 3\n")

    def test_words_of_a_po_file_are_on_the_title_and_in_the_menus(self):
        import test_web_shop
        case = test_web_shop.games.DesktopTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        base = case.call("patch", revision=case.base["revision"], operations=[{"op": "text", "index": 1, "value": "Find the fruit"}, {"op": "text", "index": 49, "value": "English"}])
        self.project = case.library / "test"
        (self.project / "imports").mkdir(exist_ok=True)
        (self.project / "imports/id.po").write_text('msgid ""\nmsgstr "Language: id\\n"\n\n' + "\n".join(
            f'msgid "{old}"\nmsgstr "{new}"\n' for old, new in (("Find the fruit", "Cari buah"), ("Start", "Mulai"), ("Paused", "Jeda"), ("Resume", "Lanjut"))))
        self.assertEqual(case.call("add_asset", asset="project_file", file="id.po", revision=base["revision"])["words"]["written"], 4)
        self.env = dict(self.env, PARALLAX_PROJECTS=str(self.project.parent))
        self.play("--play-project", "wait 3\nline 0 Start\nline 5 Paused\nshot po-title\nkey Up\nwait 2\nkey Up\nwait 2\nexpect choice 2\nkey Return\nwait 3\n"
                  "line 0 Mulai\nline 5 Jeda\nline 6 Lanjut\nshot po-other\nquit\nwait 3\n")

    def test_choosing_a_route_leaves_the_menu_at_each_frame_limit(self):
        import test_web_shop
        self.project = test_web_shop.make_project(self, test_web_shop.ROUTES)
        self.env = dict(self.env, PARALLAX_PROJECTS=str(self.project.parent))
        for fps, direction, score in (("30", "", 10), ("60", "key Down\nwait 3\n", 20), ("0", "", 10)):
            with self.subTest(fps=fps):
                self.play("--play-project", "wait 4\nkey Return\nuntil near 1\nexpect stock 800\nkey E\nuntil choice_ready 1\n"
                          "expect menu 6\nexpect wares 2\nexpect choice 0\nkey Up\nwait 4\nkey Return\nwait 4\nexpect choice 0\n"
                          + direction + f"shot decision-{fps}\nkey Return\nuntil menu 0\nexpect stock 800\n"
                          f"expect near 0\nexpect score {score}\nquit\nwait 3\n", rate=fps)
                shutil.rmtree(self.scratch / "data", ignore_errors=True)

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

    @unittest.skipUnless((ROOT / "bin/parallax").is_file(), "make all for the export")
    def test_a_game_that_was_handed_out_and_moved_goes_on_and_survives_a_damaged_save(self):
        import player
        made = player.export(self.project, self.scratch / "made").parents[1]
        away = self.scratch / "Somebody else/My games/Garden"
        away.parent.mkdir(parents=True)
        made.rename(away)
        shutil.rmtree(self.project)
        program = next(p for p in (away / "bin").iterdir() if p.name.startswith("garden"))
        self.assertEqual(program.read_bytes(), (ROOT / "bin/parallax").read_bytes())
        shutil.copy2(self.binary, program)  # The same program with a script for its keys.
        env = {k: v for k, v in self.env.items() if k not in ("PATH", "BLOOD", "PARALLAX_PROJECTS", "PARALLAX_HOME", "PYTHONPATH")}

        def play(script):
            path = self.scratch / "script.txt"
            path.write_text(script)
            run = subprocess.run([program, "--fps", "60"], cwd=self.scratch, timeout=120, capture_output=True, text=True,
                                 env=dict(env, PATH="/nowhere", PX_PLAY_SCRIPT=str(path), PX_PLAY_PROJECT=str(away / "project"), PX_PLAY_SIZE="1600x900"))
            self.assertEqual(run.returncode, 0, run.stderr[-3000:])
        play("wait 3\nexpect menu 1\nexpect saved 0\nkey Return\nwait 90\nquit\nwait 3\n")
        save, = self.saves()
        good = save.read_bytes()
        play("wait 3\nexpect saved 1\nkey Return\nwait 2\nexpect menu 0\nexpect elapsed 10 99\nquit\nwait 3\n")
        damaged = good[:200] + b"x" + good[201:]
        save.write_bytes(damaged)
        play("wait 3\nexpect menu 1\nexpect saved 0\nkey Return\nwait 30\nquit\nwait 3\n")
        self.assertEqual(Path(f"{save}.old-1").read_bytes(), damaged)
        save.write_bytes(good)
        play("wait 3\nexpect saved 1\nkey Return\nwait 1\ndown W\nuntil menu 3\nup W\nquit\nwait 3\n")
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

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "Build the project tools")
    def test_restore_linked_groups_with_thirty_doors_and_a_local_key(self):
        from test_project_mcp import Stdio
        import project_mcp as pm
        client = Stdio(self, self.scratch)
        def call(name, /, **args):
            result = client.call(name, project="garden", revision=pm.Project(self.project).revision, **args)
            self.assertFalse(result.get("isError"), str(result)[:500])
            return result["structuredContent"]
        def edit(level, *ops):
            return call("patch", level=level, operations=list(ops), include_image=False)
        edit(1, dict(op="game", bound_x=720))
        for title in ("Lower", "Meadow"):
            call("level", action="copy", level=1, name=title)
        call("sound", action="make", sounds=[dict(id=5, name="Bell", preset="coin")])
        edit(1, dict(op="edit", id=3, x=-6, z=2, name="Sluice", group="Lock"),
             dict(op="component", id=3, role="door"), dict(op="lamp", id=3, strength=120),
             dict(op="add", name="Pad", group="Lock/Trigger", x=-6, z=6, yaw=0, height=1, slot=1),
             dict(op="component", id=-1, role="switch", link=3),
             dict(op="rule", index=0, event="pressed", subject=-1, action="play", object=3, value=5))
        rows = [dict(level=level, x=7+i*6, z=2) for level in range(1, 4) for i in range(10)]
        made = call("prefab", action="create", name="Lock", level=1, ids=[3, 4], rules=[1], copies=rows)
        local = made["copies"][16]
        door, pad = local["ids"]
        edit(2, dict(op="edit", id=door, height=6), dict(op="component", id=pad, role="key"),
             dict(op="rule", index=6, rule_id=local["rules"][0], event="collected"))
        prior = pm.Project(self.project)
        update = call("prefab", action="update", name="Lock",
                      operations=[dict(op="edit", id=3, height=3), dict(op="lamp", id=3, strength=185)])
        self.assertEqual(len(update["copies"]), 30)
        self.assertEqual([m["key"] for m in update["copies"] if m["overrides"]], [17])
        after = pm.Project(self.project)
        self.assertEqual(after.at(2).scene.game.components[pad]["role"], "key")
        menu = "wait 6\nclick 3310\nwait 2\nclick 3332\nwait 4\nexpect listed 3\n"
        restore = "press Restore previous list\nwait 3\nexpect asked 1\n"
        confirm = "click 3341\nwait 5\nexpect listed 3\nexpect faults 0\n"
        self.play("--project", menu + "shot linked-levels\n" + restore + "shot linked-undo\nkey Return\nwait 3\nquit\nwait 3\n")
        self.assertEqual(pm.Project(self.project).meta, after.meta)
        self.play("--project", menu + restore + confirm + "shot linked-return\nquit\nwait 3\n")
        old = pm.Project(self.project)
        self.assertEqual((old.meta, old.raws), (prior.meta, prior.raws))
        self.assertEqual(old.at(2).scene.game.components[pad]["role"], "key")
        self.play("--project", menu + restore + confirm + "shot linked-redo\nquit\nwait 3\n")
        new = pm.Project(self.project)
        self.assertEqual((new.meta, new.raws), (after.meta, after.raws))
        latest = sorted((self.project / ".mcp-history").glob("*-1e7e1570.json"))[-1]
        call("revert", snapshot=latest.name)
        self.assertEqual(pm.Project(self.project).raws, prior.raws)
        # A normal source edit can be handed to the human in Studio.
        # The dry run and confirmation share the public author transaction.
        self.checker()
        edit(1, dict(op="edit", id=3, height=4))
        ready = pm.Project(self.project)
        ask = "press Update Lock\nwait 5\nexpect asked 1\n"
        self.play("--project", menu + ask + "shot linked-preview\nkey Return\nwait 3\nquit\nwait 3\n")
        self.assertEqual(pm.Project(self.project).revision, ready.revision)
        self.play("--project", menu + ask + confirm + "shot linked-updated\nquit\nwait 3\n")
        synced = pm.Project(self.project)
        self.assertNotEqual(synced.revision, ready.revision)
        for row in made["copies"]:
            level = synced.at(row["level"]).scene
            height = next(p["height"] for p in level.instances if p["id"] == row["ids"][0])
            self.assertEqual(height, 6 if row["key"] == 17 else 4)
        self.play("--project", menu + restore + confirm + "quit\nwait 3\n")
        self.assertEqual(pm.Project(self.project).raws, ready.raws)

    def test_level_list_recovery_across_studio_restarts_and_an_agent_save(self):
        from test_project_mcp import Stdio
        client = Stdio(self, self.scratch)
        def call(name, /, **args):
            result = client.call(name, project="garden", **args)
            self.assertFalse(result.get("isError"), str(result)[:450])
            return result["structuredContent"]
        def restore(end):
            self.play("--project", menu + "press Restore previous list\nwait 3\nexpect asked 1\n" + end + "\nquit\nwait 3\n")
        menu = "wait 6\nclick 3310\nwait 2\nclick 3332\nwait 3\n"
        copied = call("level", action="copy", level=1, name="Cove", revision=call("inspect")["revision"])
        call("patch", revision=copied["revision"], level=1, include_image=False, operations=[dict(op="edit", id=1, name="Ada")])
        hero = (self.project / "scene.pxs").read_bytes()
        saved = self.manifest()
        saved["note"] = {"editor": "Keep this"}
        (self.project / "parallax.json").write_text(json.dumps(saved))
        restore("shot list-recovery\nkey Return\nwait 3\nexpect listed 2")
        self.assertEqual(self.manifest(), saved)
        restore("click 3341\nwait 5\nexpect listed 0\nexpect faults 0")
        self.assertEqual(self.manifest(), {k: v for k, v in saved.items() if k != "levels"})
        self.assertEqual((self.project / "scene.pxs").read_bytes(), hero)
        self.assertTrue((self.project / "levels/cove.pxs").is_file())
        restore("click 3341\nwait 5\nexpect listed 2\nexpect faults 0\nshot list-back")
        self.assertEqual(self.manifest(), saved)
        latest = call("history")["snapshots"][0]
        restored = call("revert", revision=call("inspect")["revision"], snapshot=latest)
        self.assertEqual(len(restored["levels"]), 1)
        self.assertEqual(self.manifest()["note"], saved["note"])
        self.assertEqual((self.project / "scene.pxs").read_bytes(), hero)

    def test_level_restore_after_removing_the_open_scene(self):
        menu = "wait 6\nclick 3310\nwait 2\nclick 3332\nwait 3\n"
        self.play("--project", menu + "press + Copy of the open level\nwait 6\nexpect listed 2\nexpect open 2\n"
                  "press Restore previous list\nwait 3\nclick 3341\nwait 5\nexpect listed 0\nexpect open 1\n"
                  "press Restore previous list\nwait 3\nclick 3341\nwait 5\nexpect listed 2\nexpect open 1\nexpect faults 0\nquit\nwait 3\n")
        self.assertEqual(self.manifest()["levels"][1]["scene"], "levels/level-2.pxs")
        self.assertEqual((self.project / "levels/level-2.pxs").read_bytes(), (self.project / "scene.pxs").read_bytes())

    @unittest.skipUnless(all((ROOT / "bin" / b).is_file() for b in ("forge", "parallax", "play")), "Build project tools")
    def test_level_draft_matrix_matches_the_public_tools(self):
        """The six original level regressions through both interfaces with actual rendering."""
        from test_project_mcp import Stdio
        client = Stdio(self, self.scratch)
        def call(name, /, **args):
            result = client.call(name, project="start", **args)
            self.assertFalse(result.get("isError"), str(result)[:600])
            return result["structuredContent"]
        call("create", template="game")
        start = self.scratch / "start"
        source = start / "scene.pxs"
        first = source.read_bytes()
        stop = dict(op="component", id=5, role="hazard", motion="still", lift=0, value=1)
        for label, operations in (("plain", []), ("hazard", [stop]), ("body", [stop, dict(op="bodies", id=5, mass=30, shape="box")]),
                                  ("goal", [dict(op="figure", id=6, stride=125)]), ("hero", [dict(op="figure", id=1, stride=125)]),
                                  ("target", [dict(op="figure", id=1, look_at=5)])):
            with self.subTest(sample=label):
                source.write_bytes(first)
                revision = call("inspect")["revision"]
                if operations:
                    revision = call("patch", revision=revision, operations=operations, include_image=False)["revision"]
                shutil.rmtree(self.project)
                shutil.copytree(start, self.project)
                args = dict(revision=revision, action="add", name="New")
                preview = call("level", **args, dry_run=True)
                made = call("level", **args)
                self.assertEqual(preview["draft"], made["draft"])
                confirm = "expect asked 1\nclick 3341\nwait 5\n" if preview["draft"]["cleared"] else ""
                self.play("--project", "wait 6\nclick 3310\nwait 2\nclick 3332\nwait 3\npress + Player draft\nwait 5\n"
                          + confirm + f"expect listed 2\nexpect open 2\nexpect faults 0\nshot matrix-{label}\nquit\nwait 3\n")
                self.assertEqual((self.project / "levels/level-2.pxs").read_bytes(), (start / "levels/new.pxs").read_bytes())
                self.assertEqual((self.project / "scene.pxs").read_bytes(), source.read_bytes())
                call("revert", revision=made["revision"], snapshot=made["snapshot"])
                (start / "levels/new.pxs").unlink()

    def test_invalid_place_and_name_stay_open_before_save_or_play(self):
        self.play("--project", "wait 5\nclick 301\nwait 2\nkey Right\nwait 3\nexpect dirty 1\nexpect x 1\n"
                  "ctrl T\nwait 2\ntype 1999\nctrl S\nwait 4\nexpect typing 1\nexpect dirty 1\nexpect draft 1\n"
                  "key F5\nwait 3\nexpect typing 1\nexpect playing 0\nexpect x 1\nexpect faults 0\nshot fix-position\n"
                  "ctrl A\ntype 9\nctrl S\nwait 5\nexpect typing 0\nexpect dirty 0\nexpect x 9\n"
                  "click 1020\nwait 2\ntype Red/\nkey F5\nwait 4\nexpect playing 0\nexpect typing 1\n"
                  "ctrl S\nwait 4\nexpect typing 1\nexpect faults 0\nshot fix-name\n"
                  "key Backspace\ntype Gem\nctrl S\nwait 5\nexpect typing 0\nexpect dirty 0\nquit\nwait 4\n")
        self.assertIn("\n9 -4 1 0 1 2 RedGem -\n", (self.project / "scene.pxs").read_text())

    def test_settings_keeps_scale_shortcuts_separate_from_camera_speed(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.scratch)))
        self.enterContext(unittest.mock.patch.dict(self.env, PARALLAX_HOME=str(home)))
        # Resize on General, Updates and About. Shift+Tab goes back a page.
        self.play("--project", "wait 5\nctrl ,\nwait 3\nctrl =\nwait 4\nexpect size 110\nshot settings-larger\n"
                  "shift Tab\nwait 3\ntap 806\nwait 3\nctrl -\nwait 4\nexpect size 100\n"
                  "shift Tab\nwait 3\nctrl =\nwait 4\nexpect size 110\nctrl 0\nwait 4\nexpect size 100\n"
                  "shift /\nwait 3\nexpect faults 0\nshot settings-keys\ntap 3104\nwait 3\nkey Escape\nwait 3\n"
                  "ctrl ,\nwait 3\ntap 3100\nwait 3\ntap 3104\nwait 3\nkey Escape\nwait 3\nexpect dirty 0\nquit\nwait 4\n",
                  size="1920x1080")
        self.assertIn("\nspeed 4\n", (home / "studio-settings.txt").read_text())
        # Reassigned shortcuts also work. The old size binding cannot move the camera setting.
        (home / "studio-keys.txt").write_text("PARALLAX KEYS 1\nkeys Ctrl+J\nsize-up Ctrl+U\n")
        self.play("--project", "wait 5\nctrl ,\nwait 3\nctrl =\nwait 4\nexpect size 100\nctrl U\nwait 4\nexpect size 110\n"
                  "ctrl J\nwait 3\ntap 3104\nwait 3\nkey Escape\nwait 3\nquit\nwait 4\n", size="1920x1080")
        self.assertIn("\nspeed 4\n", (home / "studio-settings.txt").read_text())

    def test_keyboard_menu_keeps_focus_and_leaves_the_scene_alone(self):
        private = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.scratch)))
        (private / "home").mkdir()
        self.enterContext(unittest.mock.patch.dict(self.env, PARALLAX_HOME=str(private / "home"),
                                                   PARALLAX_PROJECTS=str(private / "games")))
        (private / "games").mkdir()
        # Leave the pointer over the third project command before opening by keyboard.
        # Three Tabs must still reach Follow, with the same object selected and unmoved.
        self.play("--project", "wait 5\nclick 301\nwait 3\nmotion 360 170\nback 3300\nkey Return\nwait 3\n"
                  "key Tab\nkey Tab\nkey Tab\nwait 3\nshot project-menu-keys\nkey Return\nwait 3\nexpect following 1\n"
                  "tab 3300\nkey Return\nwait 3\nkey Down\nkey Right\nkey Right\nkey Space\nwait 3\nexpect following 0\n"
                  "expect selected 1\nexpect x 0\nexpect dirty 0\nexpect undo 0\n"
                  "tab 3302\nkey Return\nwait 3\nkey End\nshift Tab\nshift Tab\nkey Space\nwait 3\nexpect dressed 0\n"
                  "tab 3302\nkey Return\nwait 3\nkey Home\nwait 3\nexpect faults 0\nshot view-menu-keys\n"
                  "key Escape\nwait 3\nexpect focused 3302\nctrl M\nwait 3\nexpect focused 501\nkey M\nwait 3\n"
                  "key Down\nkey Escape\nwait 3\nexpect focused 501\nkey Escape\nwait 3\nexpect focused 0\nquit\nwait 4\n")
        shutil.copytree(self.project, private / "games/Garden")
        self.play("--hub", "wait 8\nmotion 10 10\ntab 3430\nkey Return\nwait 3\nkey Home\nwait 3\n"
                  "expect faults 0\nshot hub-menu-keys\nkey Escape\nwait 3\nexpect focused 3430\nquit\nwait 4\n")

    def test_place_steps_repeat_and_return_to_the_value_at_small_size(self):
        self.play("--project", "wait 5\nkey Tab\nwait 3\nexpect picked 1\nresize 800 450\nwait 8\ntab 128\n"
                  "key Tab\nwait 2\nexpect focused 1010\nkey Tab\nwait 2\nexpect focused 129\n"
                  "key Return\nwait 3\nexpect focused 129\nkey Space\nwait 3\nexpect x 2\nexpect undo 2\n"
                  "expect focused 129\nexpect faults 0\nshot place-step\nshift Tab\nkey Return\nwait 3\n"
                  "expect typing 1\ntype -5\nkey Return\nwait 4\nexpect x -5\nexpect focused 1010\nshot place-value\n"
                  "key Return\nwait 2\nkey Escape\nwait 3\nexpect focused 1010\nkey Escape\nwait 2\nexpect focused 0\n"
                  "ctrl Z\nwait 3\nexpect x 2\nctrl Z\nwait 3\nctrl Z\nwait 3\nexpect dirty 0\nquit\nwait 4\n")
        self.assertEqual((self.project / "scene.pxs").read_text(), SCENE)

    def test_level_copy_keeps_streamed_squares_and_ground_or_rolls_back(self):
        import regions
        self.checker()
        self.enterContext(unittest.mock.patch.dict(regions.game_scene._state))
        self.assertIsNone(regions.game_scene.connect(self.app / "bin/play"))
        with regions.pm.lock(self.project, write=True):
            world = regions.Regions(self.project)
            world.apply([dict(op="add", slot=0, x=x, z=6, height=2, name="Grove") for x in (5, 260)])
        shutil.copyfile(ROOT / "shaders/studio-mark.png", world.folder / "ground.png")
        before = {f.name: f.read_bytes() for f in world.folder.iterdir()}
        menu = "wait 6\nclick 3310\nwait 2\nclick 3332\nwait 3\npress + Copy of the open level\nwait 8\n"
        # A damaged square must not make the copy lose its world or appear in the list.
        bad = world.folder / "2_0.pxs"
        bad.write_bytes(before[bad.name] + b"\n")
        self.play("--project", menu + "expect listed 0\nexpect faults 0\nquit\nwait 3\n")
        self.assertFalse(list((self.project / "levels").glob("*")))
        bad.write_bytes(before[bad.name])
        self.play("--project", menu + "expect listed 2\nexpect open 2\nexpect faults 0\nshot level-world-copy\nquit\nwait 3\n")
        target = self.project / "levels/level-2.world"
        self.assertEqual({f.name: f.read_bytes() for f in target.iterdir()}, before)
        (target / "2_0.pxs").write_bytes(b"edited")
        self.assertEqual({f.name: f.read_bytes() for f in world.folder.iterdir()}, before)

    def test_level_draft_matches_headless_and_asks_before_clearing_a_target(self):
        self.checker()
        source = self.project / "scene.pxs"
        original = SCENE + "@figure 1\n1 1 100 45 125 100 100 100 100 60 2\n"
        source.write_text(original)
        menu = "wait 5\nclick 3310\nwait 2\nclick 3332\nwait 3\n"
        self.play("--project", menu + "shot drafts\npress + Blank level\nwait 3\nexpect asked 1\nshot draft-review\n"
                  "key Escape\nwait 3\nexpect asked 0\nexpect listed 0\nquit\nwait 3\n")
        self.assertEqual(source.read_text(), original)
        self.assertFalse((self.project / "levels").exists())
        for index, (name, layout) in enumerate((("Blank level", "starter"), ("Player draft", "player")), 2):
            models = [self.project / "models" / n for n in ("lookout.glb", "rowboat.glb")] if index == 2 else []
            raw = subprocess.check_output([self.app / "bin/play", "draft", layout, source, *models], env=self.env)
            report = json.loads(raw)
            self.assertEqual(report["cleared"], [{"id": 1, "field": "figure.look_at", "was": 2}])
            self.play("--project", menu + f"press + {name}\nwait 3\nexpect asked 1\nclick 3341\nwait 6\n"
                      f"expect asked 0\nexpect listed {index}\nexpect open {index}\nshot draft-{layout}\nquit\nwait 3\n")
            self.assertEqual(source.read_text(), original)
            self.assertEqual((self.project / f"levels/level-{index}.pxs").read_text(), report["text"])

    def test_keyboard_reloads_or_leaves_without_an_accidental_discard(self):
        scene = self.project / "scene.pxs"
        original = scene.read_bytes()
        edit = "wait 5\nclick 301\nwait 2\nkey Left\nwait 4\nexpect dirty 1\nexpect draft 1\n"
        for size in ("800x450", "1440x864"):
            with self.subTest(size=size):
                self.play("--project", edit +
                          "ctrl O\nwait 3\nexpect choice_action 236\nexpect faults 0\nkey Tab\nwait 2\nexpect choice_action 232\n"
                          "shift Tab\nwait 2\nexpect choice_action 236\nkey Left\nwait 2\nexpect choice_action 231\n"
                          "key Return\nwait 2\nexpect choice_action 0\nexpect dirty 1\nexpect draft 1\n"
                          "key Escape\nwait 3\nexpect choice_action 231\nkey Return\nwait 3\nexpect kind 2\nexpect dirty 1\n"
                          "quit\nwait 3\nexpect choice_action 231\nexpect faults 0\nkey Right\nwait 2\nexpect choice_action 232\n"
                          "refocus\nwait 3\nexpect choice_action 231\nkey Tab\nwait 2\nkey Escape\nwait 2\nexpect choice_action 0\n"
                          "expect dirty 1\nexpect draft 1\nquit\nwait 3\nexpect choice_action 231\nshift Tab\nwait 2\n"
                          "expect choice_action 232\nkey Return\nwait 4\n", size=size)
                self.assertEqual(scene.read_bytes(), original)
                self.assertFalse(self.draft())

        self.three_levels()
        self.play("--project", edit + "click 3310\nwait 2\nclick 3321\nwait 3\nexpect choice_action 3341\n"
                  "shift Tab\nwait 3\nexpect choice_action 3343\nkey Return\nwait 4\nexpect open 1\nexpect dirty 1\n"
                  "click 3310\nwait 2\nclick 3321\nwait 3\nexpect choice_action 3341\nkey Tab\nwait 3\n"
                  "expect choice_action 3342\nkey Return\nwait 5\nexpect open 2\nexpect dirty 0\nquit\nwait 4\n")
        self.assertEqual(scene.read_bytes(), original)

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
        log = self.play("--project", "wait 5\nexpect open 1\nexpect recoverable 0\nkey F10\nwait 3\nexpect dirty 0\nclick 3310\nwait 2\nclick 3321\nwait 5\n"
                        "expect recoverable 1\nkey F10\nwait 3\nexpect dirty 1\nexpect recoverable 0\nexpect picked 1\nexpect selected 1\nexpect x -1\n"
                        "ctrl S\nwait 5\nexpect draft 0\nexpect recoverable 0\nquit\nwait 3\n")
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

    def cut_off(self, **args):
        """An agent changes the levels and is killed when all is ready and nothing is in place. What it leaves behind."""
        import parallax_mcp
        import project_mcp
        revision = project_mcp.Project(self.project).revision
        child = os.fork()
        if child == 0:
            try:
                ready = []
                def saw(event, seen):
                    if event == "os.rename":
                        if ready:
                            os.kill(os.getpid(), signal.SIGKILL)
                        ready.extend([1] if os.path.basename(seen[1]) == project_mcp.CHANGE else [])
                os.environ["PARALLAX_PROJECTS"] = str(self.scratch)
                server = parallax_mcp.Server()
                server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
                sys.addaudithook(saw)
                print(server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "project_level", "arguments": {
                    "project": "garden", "revision": revision, **args}}}), file=sys.stderr)
            finally:
                os._exit(3)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), -signal.SIGKILL)
        self.assertEqual(project_mcp.regular(self.project / "parallax.json", 1 << 16).st_nlink, 1)
        return self.project / project_mcp.CHANGE

    @unittest.skipUnless((ROOT / "bin/play").is_file(), "Build project tools")
    def test_an_agent_that_was_cut_off_loses_nothing_in_studio(self):
        self.three_levels()
        left = self.cut_off(action="remove", level=2)
        names = [row["name"] for row in self.manifest()["levels"]]
        self.assertEqual(names, ["The garden", "Crystal cave", "Roof"], "nothing is in place yet")
        # Studio opens it: the change is complete, and nothing of it is left over.
        self.play("--project", "wait 5\nexpect listed 2\nexpect dirty 0\nquit\nwait 3\n")
        self.assertFalse(left.exists())
        self.assertEqual([row["name"] for row in self.manifest()["levels"]], ["The garden", "Roof"])
        # Another one is cut off while Studio has edits that are not saved.
        left = self.cut_off(action="rename", level=2, name="High roof")
        left.rename(self.scratch / "staged")
        before = (self.project / "scene.pxs").read_bytes()
        self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect dirty 1\nswap .mcp-change\nwait 3\nctrl S\nwait 90\n"
                  "expect listed 2\nexpect dirty 0\nexpect draft 0\nshot cut-off-agent\nquit\nwait 3\n")
        self.assertFalse(left.exists())
        self.assertEqual([row["name"] for row in self.manifest()["levels"]], ["The garden", "High roof"], "what the agent did")
        self.assertNotEqual((self.project / "scene.pxs").read_bytes(), before, "what was done in Studio")
        self.play("--project", "wait 5\nexpect listed 2\nexpect dirty 0\nexpect faults 0\nquit\nwait 3\n")
        self.assertEqual([p.name for p in self.project.iterdir() if p.name.startswith((".mcp-save", ".mcp-change"))], [])

    def test_studio_keeps_the_edits_when_the_disk_is_full(self):
        """The system stops every write after some bytes. There is room again while Studio still runs."""
        scene = self.project / "scene.pxs"
        before = scene.read_bytes()
        path = self.scratch / "script.txt"
        path.write_text("wait 5\nclick 301\nwait 2\nkey Left\nwait 3\nexpect dirty 1\nctrl S\nwait 5\nexpect dirty 1\nshot full-disk\ntell dirty\n"
                        "wait 240\nctrl S\nwait 5\nexpect dirty 0\nexpect draft 0\nquit\nwait 3\n")
        small = 100
        self.assertLess(small, len(before))
        old = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        self.addCleanup(signal.signal, signal.SIGXFSZ, old)
        run = subprocess.Popen(
            [self.binary, "--project", self.project, "--fps", "60"], cwd=self.app, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True,
            restore_signals=False, env=dict(self.env, PX_PLAY_SCRIPT=str(path), PX_PLAY_PROJECT=str(self.project), PX_PLAY_SIZE="1600x900"))
        hard = resource.prlimit(run.pid, resource.RLIMIT_FSIZE)[1]
        resource.prlimit(run.pid, resource.RLIMIT_FSIZE, (small, hard))
        log = []
        for line in run.stderr:
            log.append(line)
            if line.startswith("dirty is 1"):
                self.assertEqual(scene.read_bytes(), before, "the old scene stays whole")
                self.assertEqual([p.name for p in self.project.iterdir() if "tmp" in p.name], [])
                resource.prlimit(run.pid, resource.RLIMIT_FSIZE, (hard, hard))
        run.stderr.close()
        self.assertEqual(run.wait(timeout=60), 0, "".join(log)[-3000:])
        self.assertIn("dirty is 1\n", log)
        self.assertNotEqual(scene.read_bytes(), before)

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
    @unittest.skipUnless(shutil.which("blender") and shutil.which("bwrap"), "Needs Blender and bubblewrap")
    def test_drop_blender_rig_preserves_the_original_and_a_bad_drop_loses_nothing(self):
        for name in ("character", "picture"):
            shutil.copy2(ROOT / "bin" / name, self.app / "bin" / name)
        imports = self.scratch / "blender"
        imports.mkdir()
        intake_samples.blender_files(imports)
        source = imports / "cube.blend"
        def drop(shot):
            return self.play("--project", f"wait 5\ndrop {source}\nwait 5\nkey Return\nwait 20\nshot {shot}\nquit\nwait 3\n")
        self.assertIn("in the tray now", drop("blender-cube"))
        cube, = [self.project / p for p in self.manifest().values() if "cube" in str(p).lower()]
        self.assertEqual(test_adopt_glb.inspect(cube.read_bytes())["triangles"], 12)
        source = imports / "swing.blend"
        self.assertIn("in the tray now", drop("blender-drop"))
        model, = [self.project / p for p in self.manifest().values() if "swing" in str(p).lower()]
        data = model.read_bytes()
        info = test_adopt_glb.inspect(data)
        self.assertEqual((info["joints"], info["clips"], len(test_adopt_glb.pictures_of(data))), (1, ["Idle"], 1))
        with zipfile.ZipFile(str(model) + ".source.zip") as archive:
            self.assertEqual(archive.read(source.name), source.read_bytes())
        files = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        source.write_bytes(b"BLENDER-v303damaged")
        self.assertIn("Blender could not convert", drop("blender-failed"))
        self.assertEqual(files, {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()})

    def test_a_new_file_for_a_model_keeps_the_game_and_a_damaged_one_changes_nothing(self):
        """Replace, undo, redo, reopen and play. The record beside the model says whose it is and what it takes."""
        import origins
        for name in ("character", "picture"):
            shutil.copy2(ROOT / "bin" / name, self.app / "bin" / name)
        source, scene, before = self.scratch / "Jewel.fbx", self.project / "scene.pxs", self.manifest()
        source.write_bytes(intake_samples.fbx(picture=intake_samples.png(), embedded=True))
        (self.scratch / "Jewel-LICENSE.txt").write_text("Jewel by Mira. CC BY 4.0")
        placed = scene.read_bytes()
        files = lambda: {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file() and ".mcp-history" not in p.parts}
        drop = f"wait 5\nclick 301\nwait 2\ndrop {source}\nwait 5\nclick 3342\nwait 20\n"  # 3342 is Replace.
        # Undo binds the old file again, and redo the new one.
        log = self.play("--project", drop + "shot replaced\nctrl Z\nwait 6\nquit\nwait 3\n")
        self.assertIn("has a new model.", log)
        self.assertEqual((self.manifest(), scene.read_bytes()), (before, placed))
        self.play("--project", drop + "ctrl Z\nwait 6\nctrl Y\nwait 6\nquit\nwait 3\n")
        now = self.manifest()
        (key,), = [[k for k in now if now[k] != before.get(k)]]
        model = self.project / now[key]
        self.assertEqual((set(now), scene.read_bytes(), test_adopt_glb.inspect(model.read_bytes())["triangles"]), (set(before), placed, 12))
        record = origins.read(model)
        self.assertEqual([(r["file"], r["rights"], r["rights_from"]) for r in record["sources"]], [("Jewel.fbx", "Jewel by Mira. CC BY 4.0", "Jewel-LICENSE.txt")])
        self.assertEqual(record["cost"], origins.cost(model.read_bytes()))
        whole, kept = source.read_bytes(), files()
        for data, word in ((whole[:len(whole) // 2], "damaged or cut off"), (b"<!DOCTYPE html><html>Sign in</html>", "This is a web page"), (b"", "Not imported")):
            source.write_bytes(data)
            self.assertIn(word, self.play("--project", drop + "quit\nwait 3\n"))
            self.assertEqual(files(), kept)
        self.play("--play-project", "wait 3\nkey Return\nwait 2\nexpect menu 0\ndown W\nuntil got 1\nup W\nuntil menu 3\nkey Escape\nwait 2\n")

    def test_drop_separate_gltf_keeps_originals_and_refuses_missing_file(self):
        for name in ("character", "picture"):
            shutil.copy2(ROOT / "bin" / name, self.app / "bin" / name)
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
        # FBX comes in the same way, with its picture, and is called like its file.
        fbx = self.scratch / "Old Barn.v2.fbx"
        fbx.write_bytes(intake_samples.fbx(picture=intake_samples.png(), embedded=True))
        log = self.play("--project", f"wait 5\ndrop {fbx}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
        self.assertIn("in the tray now", log)
        barn, = [self.project / p for p in self.manifest().values() if "Barn" in str(p)]
        self.assertEqual((barn.name, len(test_adopt_glb.pictures_of(barn.read_bytes()))), ("Old Barn.v2.glb", 1))
        with zipfile.ZipFile(str(barn) + ".source.zip") as z:
            self.assertEqual(z.read(fbx.name), fbx.read_bytes())
        fbx.write_bytes(b"<!DOCTYPE html><html>Sign in</html>")
        self.assertIn("This is a web page", self.play("--project", f"wait 5\ndrop {fbx}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n"))
        side.unlink()
        listing = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        self.assertIn("Missing file Sail.bin", drop())
        self.assertEqual(listing, {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()})

    def test_drop_collada_with_its_texture_imports_one_model(self):
        import intake
        for name in ("character", "picture"):
            shutil.copy2(ROOT / "bin" / name, self.app / "bin" / name)
        folder = self.scratch / "Collada pair"
        folder.mkdir()
        source, texture = folder / "Wood Shed.dae", folder / "wood base.png"
        model_bytes, picture_bytes = intake_samples.dae(picture=True), intake_samples.png()
        source.write_bytes(model_bytes)
        texture.write_bytes(picture_bytes)

        def tray():
            return {self.project / v for v in self.manifest().values() if isinstance(v, str) and v.endswith(".glb")}

        before = tray()
        log = self.play("--project", f"wait 5\ndrop-pair {source}\t{texture}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
        after = tray()
        self.assertEqual(sorted(p.name for p in after - before), ["Wood Shed.glb"], log[-1500:])
        self.assertTrue(before <= after)
        self.assertIn("in the tray now", log)
        made, = after - before
        raw = made.read_bytes()
        self.assertEqual(test_adopt_glb.inspect(raw)["triangles"], 12)
        doc = intake.adopt_glb.Glb(raw).doc
        wood, = [m for m in doc["materials"] if m["name"] == "Wood"]
        index = wood["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        self.assertEqual(doc["textures"][index]["source"], 0)
        self.assertEqual(test_adopt_glb.pictures_of(raw), [("image/png", picture_bytes)])
        with zipfile.ZipFile(str(made) + ".source.zip") as z:
            self.assertEqual(z.read(source.name), model_bytes)
            self.assertEqual(z.read(texture.name), picture_bytes)

    def test_dropped_collada_3mf_and_old_fbx_arrive_and_a_recording_joins_a_person(self):
        import intake
        for name in ("character", "picture"):
            shutil.copy2(ROOT / "bin" / name, self.app / "bin" / name)
        (self.scratch / "wood base.png").write_bytes(intake_samples.png())
        for name, data, pictures in (("Barn.dae", intake_samples.dae(picture=True), 1), ("Old Crate.fbx", intake_samples.fbx6(picture=True), 1),
                                     ("Cup.3mf", intake_samples.threemf(intake_samples.printed(), '<item objectid="1"/>'), 0)):
            (self.scratch / name).write_bytes(data)
            log = self.play("--project", f"wait 5\ndrop {self.scratch / name}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
            self.assertIn("in the tray now", log)
            made, = [self.project / path for path in self.manifest().values() if Path(name).stem in str(path)]
            self.assertEqual((test_adopt_glb.inspect(made.read_bytes())["triangles"], len(intake.adopt_glb.Glb(made.read_bytes()).list("images"))), (12, pictures))
            with zipfile.ZipFile(str(made) + ".source.zip") as z:
                self.assertEqual(z.read(name), data)
        # A person takes the place of the hero, and then a recording gives it a movement.
        (self.scratch / "man.fbx").write_bytes(intake_samples.fbx(skinned=True, clips=("Stand",)))
        person, dance = self.scratch / "Mira.vrm", self.scratch / "Dance.bvh"
        person.write_bytes(intake_samples.vrm(intake.convert(self.scratch.resolve(), "man.fbx")[0]))
        dance.write_bytes(intake_samples.bvh())
        for file in (person, dance):
            before = self.manifest()
            self.assertIn("has a new model.", self.play("--project", f"wait 5\nclick 301\nwait 2\ndrop {file}\nwait 5\nclick 3342\nwait 20\nquit\nwait 3\n"))
        now = self.manifest()
        made, = [self.project / now[key] for key in now if now[key] != before.get(key)]
        self.assertEqual(test_adopt_glb.inspect(made.read_bytes())["clips"], ["Stand", "Dance"])

    def test_a_dropped_sprite_and_a_drawing_arrive(self):
        for name in ("character", "picture"):
            shutil.copy2(ROOT / "bin" / name, self.app / "bin" / name)
        drawing = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><rect width="40" height="20" fill="red"/></svg>'
        for name, data, clips in (("Runner.aseprite", intake_samples.ase(), ["idle", "walk"]), ("Sign.svg", drawing, [])):
            (self.scratch / name).write_bytes(data)
            self.assertIn("in the tray now", self.play("--project", f"wait 5\ndrop {self.scratch / name}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n"))
            made, = [self.project / path for path in self.manifest().values() if Path(name).stem in str(path)]
            self.assertEqual(test_adopt_glb.inspect(made.read_bytes())["clips"], clips)
        # A sprite takes the place of the hero.
        self.assertIn("has a new model.", self.play("--project", f"wait 5\nclick 301\nwait 2\ndrop {self.scratch / 'Runner.aseprite'}\nwait 5\nclick 3342\nwait 20\nquit\nwait 3\n"))

    @unittest.skipUnless(test_adopt_glb.PILLOW, "Needs Pillow with WebP to make the picture")
    def test_a_dropped_model_with_webp_pictures_arrives(self):
        source, before = self.scratch / "door.glb", set((self.project / "models").iterdir())
        raw = test_adopt_glb.quad([("image/webp", test_adopt_glb.picture("WEBP", quality=90))] * 3)
        source.write_bytes(raw)
        log = self.play("--project", f"wait 5\ndrop {source}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
        self.assertIn("Door is in the tray now. 3 WebP pictures are now PNG or JPEG.", log)
        self.assertEqual(source.read_bytes(), raw)
        made, kept = sorted(set((self.project / "models").iterdir()) - before)
        with zipfile.ZipFile(kept) as z:
            self.assertEqual(z.read(source.name), raw)
        self.assertEqual({mime for mime, _ in test_adopt_glb.pictures_of(made.read_bytes())}, {"image/jpeg"})
        self.assertIn(f"models/{made.name}", self.manifest().values())
        # An only clip is called like its file. Movements alone are no model, and Studio says where they go.
        for name, model in (("Tin_Walking.glb", test_adopt_glb.figure("Rig|Take 001")), ("greet.glb", test_adopt_glb.figure("Wave", mesh=False))):
            (self.scratch / name).write_bytes(model)
            log = self.play("--project", f"wait 5\ndrop {self.scratch / name}\nwait 5\nkey Return\nwait 20\nquit\nwait 3\n")
            self.assertIn("is now called Tin_Walking, like its file." if "Tin" in name else "holds only movements (Wave)", log)
            used, = [path for path in self.manifest().values() if "Tin_Walking" in str(path)]
        self.assertEqual(test_adopt_glb.inspect((self.project / used).read_bytes())["clips"], ["Tin_Walking"])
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

    def test_studio_saves_a_scenery_rule_together_with_a_moved_tree(self):
        """One save checks the rule against the world, writes the scene and then the squares. Copies of the world's
        index in every step once took more stack than a process has, and Studio ended in the middle of it."""
        import regions
        self.checker()
        self.enterContext(unittest.mock.patch.dict(regions.game_scene._state))
        self.assertIsNone(regions.game_scene.connect(self.app / "bin/play"))
        with regions.pm.lock(self.project, write=True):
            world = regions.Regions(self.project)
            gate, tree = world.apply([dict(op="add", slot=0, x=2, z=2, height=3, name="Gate"),
                                      dict(op="add", slot=1, x=20, z=6, height=2, name="Boat")])["added"]
        square = world.folder / "0_0.pxs"
        before = square.read_bytes()
        self.play("--project", "wait 40\nctrl F\nwait 3\ntype rowboat\nwait 6\nkey Down\nwait 2\nkey Down\nwait 2\nkey Return\nwait 12\n"
                  f"expect far {tree}\nkey Right\nwait 4\nexpect undo 1\nctrl 3\nwait 3\npress Rules\nwait 3\n"
                  "press + Add a rule\nwait 3\nchip Remove scenery\nwait 4\npress Square (0, 0)\nwait 4\n"
                  f"press #{gate}\nwait 4\nexpect undo 2\nshot rule-and-tree\nctrl S\nwait 60\n"
                  "expect dirty 0\nexpect faults 0\nquit\nwait 4\n")
        self.assertIn(f"\n1 0 0 39 {gate} 2080 0\n", (self.project / "scene.pxs").read_text())
        self.assertNotEqual(square.read_bytes(), before)
        with regions.pm.lock(self.project):
            now = regions.Regions(self.project)
            self.assertEqual(sorted(now.describe().items()), sorted(world.describe().items()))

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

    def test_a_shop_is_made_with_clicks_saved_and_used_in_play(self):
        scene = self.project / "scene.pxs"
        lines = SCENE.replace("\n6 0 1 0 0 3 Block -", "\n0 4 1 0 0 3 Stall -").splitlines()
        lines[2] = "3 3 0 1"
        scene.write_text("\n".join([*lines[:-1], "3 15 0 0 30 0 0 0 0 0 0 0 100 0 -1", lines[-1], ""]))
        self.play("--project", "wait 5\nctrl 3\nwait 4\npress Words\nwait 3\nfield Item A\nwait 2\ntype Coins\nkey Return\nwait 3\n"
                  "field Shop or choice title\nwait 2\ntype Fox stall\nkey Return\nwait 3\npress Rules\nwait 3\n"
                  "press + Add a rule\nwait 3\nchip Add A\nwait 3\nfield Amount\nwait 2\ntype 8\nkey Return\nwait 3\n"
                  "press + Add a rule\nwait 3\nchip Add B\nwait 3\npress When\nwait 3\nshot studio-shop-when\nchip Buy with A\nwait 3\n"
                  "field Price\nwait 2\ntype 3\nkey Return\nwait 3\nfield Message 1\nwait 2\ntype Potion: heals one heart\nkey Return\nwait 3\n"
                  "said In the bag\npress Shop zone\nwait 3\nchip #3\nwait 3\nsaid 3 Coins for\nsaid At \nexpect faults 0\nshot studio-shop-rule\n"
                  "ctrl Z\nwait 3\nsaid In the bag\nctrl Y\nwait 3\nctrl S\nwait 4\nexpect dirty 0\nexpect draft 0\nquit\nwait 4\n", size="1280x760")
        saved = scene.read_text()
        for row in ("\n1 0 0 35 0 8 0\n24 3 3 36 0 1 6\n", "\n6 Potion:~heals~one~heart\n", "\n37 Coins\n41 Fox~stall\n"):
            self.assertIn(row, saved)
        self.play("--project", "wait 5\nkey F5\nwait 40\nexpect playing 1\nexpect near 1\nexpect stock 800\nkey E\nwait 30\nexpect menu 6\nexpect wares 1\n"
                  "shot studio-shop-play\nkey Return\nwait 3\nexpect stock 510\nkey Escape\nwait 3\nexpect menu 0\nclick 202\nwait 4\n"
                  "expect dirty 0\nexpect undo 0\nexpect faults 0\nquit\nwait 4\n", size="1280x760")
        self.assertEqual(scene.read_text(), saved, "playing changes nothing in the project")

    def test_check_leads_from_a_level_nobody_can_win_to_the_rule_to_mend(self):
        scene = self.project / "scene.pxs"
        lines = SCENE.replace("\n6 0 1 0 0 3 Block -", "\n0 4 1 0 0 3 Stall -").splitlines()
        lines[2] = "3 3 3 3"
        settings = lines[3].split()
        settings[17], settings[19] = "600", "0"  # Only a rule can win, and only the clock can lose.
        lines[3] = " ".join(settings)
        scene.write_text("\n".join([*lines[:-1], "3 15 0 0 30 0 0 0 0 0 0 0 100 0 -1", "1 0 0 35 0 3 0", "24 3 5 36 0 1 6", "15 0 1 9 0 0 0",
                                    lines[-1], "6 Ticket:~sail~home", "37 Coins", ""]))
        self.play("--project", "wait 5\nctrl 3\nwait 4\npress Check\nwait 4\nsaid This level cannot be won.\n"
                  "said Rule R2 never happens: it needs 5 of A (Coins), and no more than 3 can ever be had.\nshot studio-unwinnable\n"
                  "press This level cannot be won.\nwait 4\nsaid 5 Coins for\nshot studio-unwinnable-rule\n"
                  "field Price\nwait 2\ntype 3\nkey Return\nwait 3\npress Check\nwait 4\nsaid Everything fits together.\n"
                  "ctrl Z\nwait 3\nsaid This level cannot be won.\nctrl Y\nwait 3\nsaid Everything fits together.\nctrl S\nwait 4\n"
                  "expect dirty 0\nexpect faults 0\nquit\nwait 4\n", size="1280x760")
        self.assertIn("\n24 3 3 36 0 1 6\n", scene.read_text())

    def test_two_purchases_one_purse_cannot_pay_are_found_mended_and_won(self):
        """Ticket and oar cost 3 each, there are 5 coins, and only both together win."""
        scene = self.project / "scene.pxs"
        lines = SCENE.replace("\n6 0 1 0 0 3 Block -", "\n0 4 1 0 0 3 Stall -").splitlines()
        lines[2] = "3 3 5 4"
        settings = lines[3].split()
        settings[17], settings[19] = "600", "0"
        lines[3] = " ".join(settings)
        scene.write_text("\n".join([*lines[:-1], "3 15 0 0 30 0 0 0 0 0 0 0 100 0 -1", "1 0 0 35 0 5 0", "24 3 3 36 0 1 6", "24 3 3 36 0 1 7", "19 0 2 9 0 0 0",
                                    "15 0 1 6 0 1 0", lines[-1], "6 Ticket:~sail~home", "7 Oar:~row~the~boat", "37 Coins", ""]))
        self.play("--project", "wait 5\nctrl 3\nwait 4\npress Check\nwait 4\nsaid This level cannot be won.\n"
                  "said Winning needs rule R2 for 3 and rule R3 for 3 of A (Coins).\nsaid That is 6 together, and no more than 5 can ever be had.\nshot studio-purse\n"
                  "press This level cannot be won.\nwait 4\nsaid 3 Coins for\n"
                  "field Price\nwait 2\ntype 2\nkey Return\nwait 3\npress Check\nwait 4\nsaid Everything fits together.\nshot studio-purse-mended\n"
                  "ctrl Z\nwait 3\nsaid This level cannot be won.\nctrl Y\nwait 3\nsaid Everything fits together.\nctrl S\nwait 4\nexpect dirty 0\nexpect faults 0\n"
                  "key F5\nwait 40\nexpect playing 1\nexpect near 1\nkey E\nwait 30\nexpect wares 2\nkey Return\nwait 10\nkey Down\nwait 4\nkey Return\nwait 30\n"
                  "key Escape\nwait 60\nexpect menu 3\nshot studio-purse-won\nquit\nwait 4\n", size="1280x760")
        self.assertIn("\n24 3 2 36 0 1 6\n24 3 3 36 0 1 7\n", scene.read_text())

    def test_translate_choices_in_studio_then_reopen_and_play(self):
        scene = self.project / "scene.pxs"
        scene.write_text(SHOP)
        words = "wait 5\nctrl 3\nwait 4\npress Words\nwait 3\n"
        self.play("--project", words + "field Language name\nwait 2\ntype English\nkey Return\nwait 3\n"
                  "press Edit translation\nwait 3\nfield Language name\nwait 2\ntype Indonesia\nkey Return\nwait 3\n"
                  "field Message 1\nwait 2\ntype Ramuan: isi satu hati\nkey Return\nwait 3\n"
                  "field Item A\nwait 2\ntype Koin\nkey Return\nwait 3\nfield Close\nwait 2\ntype Tutup\nkey Return\nwait 3\n"
                  "field Shop or choice title\nwait 2\ntype Kios rubah\nkey Return\nwait 3\nsaid Kios rubah\n"
                  "ctrl Z\nwait 3\nsaid Fox stall\nctrl Y\nwait 3\nsaid Kios rubah\nshot words-translated\n"
                  "press Edit original\nwait 3\nsaid Fox stall\nsaid Potion: heals one heart\n"
                  "ctrl S\nwait 4\nexpect dirty 0\nexpect draft 0\nexpect faults 0\nquit\nwait 4\n", size="1280x760")
        saved = scene.read_text()
        for row in ("41 Fox~stall", "49 English", "56 Ramuan:~isi~satu~hati", "87 Koin", "91 Kios~rubah", "93 Tutup", "99 Indonesia"):
            self.assertIn(row, saved.splitlines())
        self.play("--project", words + "press Edit translation\nwait 3\nsaid Kios rubah\nsaid Ramuan: isi satu hati\n"
                  "key F5\nwait 40\nexpect playing 1\nexpect near 1\nexpect stock 800\nkey E\nwait 30\nexpect menu 6\n"
                  "key Up\nwait 3\nkey Return\nwait 6\nshot studio-translated\n"
                  "key Return\nwait 5\nexpect stock 510\nkey Escape\nwait 3\nexpect menu 0\nclick 202\nwait 4\n"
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

    def test_a_light_rule_is_chosen_timed_undone_redone_saved_and_played(self):
        scene = self.project / "scene.pxs"
        rules = "wait 5\nctrl 3\nwait 3\npress Rules\nwait 3\n"
        self.play("--project", rules + "press + Add a rule\nwait 3\nchip Light   Danger red\nwait 3\nsaid change the light to danger red\n"
                  "field Fade duration\nwait 2\ntype 0.5\nkey Return\nwait 4\nsaid fade to danger red over 0.5 s\nshot light-rule\n"
                  "ctrl Z\nwait 3\nsaid change the light to danger red\nunsaid over 0.5 s\nctrl Y\nwait 3\nsaid fade to danger red over 0.5 s\n"
                  "press + Add a rule\nwait 3\nchip Lightning and thunder\nwait 3\nsaid flash lightning and play thunder\n"
                  "ctrl Z\nwait 3\nctrl Y\nwait 3\nsaid flash lightning and play thunder\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 5\n")
        text = scene.read_text()
        for row in ("\n1 0 0 47 0 5 0\n", "\n1 0 0 48 0 0 0\n"):
            self.assertIn(row, text)
        # A second start of Studio reads both rows, plays them and leaves the file alone.
        self.play("--project", rules + "said fade to danger red over 0.5 s\nsaid flash lightning and play thunder\nshot light-before\n"
                  "key F5\nwait 60\nexpect playing 1\nshot light-played\nclick 202\nwait 5\nexpect playing 0\nshot light-after\n"
                  "expect dirty 0\nquit\nwait 5\n")
        self.assertEqual(scene.read_text(), text)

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
        self.assertIn("Missing file Spire.bin", log)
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

    def test_a_whole_edit_with_the_keyboard_alone_on_small_and_dense_screens(self):
        """Select, search a group, edit, resize, compare with an earlier save, crash and go on. No mouse in any of it."""
        for size, display, then in (("1280x720", "1", "800 450"), ("1280x760", "2", "960 540"), ("2560x1440", "2", "1100 640")):
            with self.subTest(size=size, display=display, then=then), unittest.mock.patch.dict(self.env, PX_PLAY_DISPLAY=display):
                self.setUp()
                self.full_level()
                path = self.project / "scene.pxs"
                path.write_text(path.read_text().replace(" Box -", " Box Yard/Boxes").replace(" Gem -", " Gem Yard"))
                before, name = path.read_bytes(), then.split()[0]
                log = self.play("--project",
                                # A group by its name takes all that is in it. Ctrl+Enter adds one more.
                                f"wait 5\nexpect faults 0\nctrl F\nwait 3\ntype boxes\nwait 3\nexpect faults 0\nshot small-{name}-find\nkey Return\nwait 5\nexpect picked 57\n"
                                "ctrl F\nwait 3\ntype hero\nwait 2\nkey Return\nwait 5\nexpect picked 1\nctrl F\nwait 3\ntype gem\nwait 2\nkey Down\nctrl Return\nwait 5\nexpect picked 2\n"
                                f"key Left\nwait 3\nexpect undo 1\nresize {then}\nwait 8\nexpect faults 0\nexpect picked 2\nctrl Z\nwait 3\nexpect dirty 0\n"
                                # The words of the menus are far below the edge of the page. Tab goes there and brings each row into view.
                                "ctrl 3\nwait 4\ntabrow Words\nkey Return\nwait 4\ntabrow Edit the menu words\nkey Return\nwait 4\ntabfield Thunder\n"
                                f"expect faults 0\nshot small-{name}-far\nkey Return\nwait 3\nexpect typing 1\ntype Donner\nkey Return\nwait 4\nexpect typing 0\nexpect undo 1\nexpect focused 4000 6999\n"
                                # The place is still there: Tab, and the next field takes the word. Shift+Tab goes back.
                                "shift Tab\nwait 2\nkey Return\nwait 3\nexpect typing 1\nkey Escape\nwait 3\nexpect undo 1\nexpect focused 4000 6999\n"
                                # Every step of a number is one press of Enter.
                                "key Home\nwait 2\ntabrow Goal\nkey Return\nwait 4\ntabmore Health\nkey Return\nwait 3\nkey Return\nwait 3\nexpect undo 3\nresize 1200 680\nwait 8\nexpect focused 4000 6999\nkey Return\nwait 3\nexpect undo 4\n"
                                "ctrl S\nwait 5\nexpect dirty 0\n"
                                # Changes: the save before this one, what is different, and take it as a draft.
                                f"tab 1031\nkey Return\nwait 4\ntab 1050\nkey Return\nwait 5\nexpect changes 1 9\nexpect faults 0\nshot small-{name}-changes\ntab 1057\nkey Return\nwait 5\nexpect dirty 1\nexpect draft 1\ndie\n",
                                size=size, dies=True, limit=240)
                self.assertGreater(max(int(n) for n in re.findall(r"^(\d+) tabs to", log, re.M)), 60)
                saved = path.read_text()
                self.assertIn("Donner", saved)
                self.play("--project", "wait 6\nkey F10\nwait 5\nexpect dirty 1\nexpect count 60\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 4\n", size=size)
                self.assertEqual(path.read_bytes(), before)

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
    def test_follow_agent_door_rechecks_the_contact_and_link_count(self):
        from test_project_mcp import Stdio
        agent = Stdio(self, self.scratch)
        def call(name, **args):
            reply = agent.call(name, project="garden", **args)
            self.assertFalse(reply.get("isError"), reply)
            return reply["structuredContent"]

        rev = call("inspect")["revision"]
        made = call("patch", revision=rev, include_image=False, operations=[
            dict(op="add", name="Sluice", x=0, z=0, height=3, yaw=0, slot=0),
            dict(op="component", id=-1, role="door"),
            dict(op="add", name="Brass key", x=8, z=5, height=1, yaw=0, slot=1),
            dict(op="component", id=-2, role="key", link=-1)])
        args = dict(revision=made["revision"], plan={"steps": [{"ticks": 180, "z": -100}]})
        page = call("replay", **args, include_image=False, inspect={"from": 0})["inspect"]
        tick = page["first_gate"]["tick"]
        posted = call("show", **args, tick=tick)
        self.assertEqual((posted["kind"], posted["subject"], posted["before"], posted["after"]), ("door", 4, 0, 1))
        enable = "wait 6\nclick 3300\nwait 3\nclick 1030\nwait 5\nclick 1037\nwait 3\nexpect invitation 1\nclick 1038\n"
        self.play("--project", enable + f"until review 3\nexpect shown {tick}\nshot door-trail\nkey Escape\nwait 4\n"
                  "expect dirty 0\nquit\nwait 3\n", size="1280x760")
        # A stale or forged explanation must never be shown as verified.
        invitation = self.project / ".parallax-review.json"
        invitation.write_text(json.dumps({**json.loads(invitation.read_text()), "before": 1}))
        self.play("--project", enable + "until review 4\nshot door-conflict\nkey Escape\nwait 4\nquit\nwait 3\n")
        self.assertEqual(call("inspect")["revision"], made["revision"])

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

    def test_the_next_edit_retires_snapshot_advice_with_a_full_undo_stack(self):
        history = self.project / ".mcp-history"
        history.mkdir()
        (history / "1798506164896929871-da39805f3f1c.pxs").write_text(
            SCENE.replace("0 -4 1 0 1 2 Gem", "-1 -4 1 0 1 2 Gem"))
        # Return to the saved positions without rewinding the 64 edits.
        moves = "key Left\nwait 2\nkey Right\nwait 2\n" * 32
        self.play("--project", "wait 5\nclick 301\nwait 3\n" + moves +
                  "expect dirty 0\nexpect undo 64\nclick 1031\nwait 3\nclick 1050\nwait 3\n"
                  "click 1055\nwait 3\nclick 1055\nwait 3\nclick 1057\nwait 4\n"
                  "expect dirty 1\nexpect undo 64\nexpect notice 1\nexpect x -1\n"
                  "key Left\nwait 3\nexpect x -2\nexpect undo 64\nexpect notice 0\n"
                  "ctrl Z\nwait 3\nexpect x -1\nctrl Z\nwait 3\nexpect x 0\nexpect dirty 0\nquit\nwait 3\n",
                  size="1280x760")

    def test_undo_retires_draft_advice_without_erasing_a_later_warning(self):
        edit = "wait 5\nclick 301\nwait 2\nkey Left\nwait 4\nexpect draft 1\ndie\n"
        self.play("--project", edit, dies=True)
        recover = "wait 5\nkey F10\nwait 4\nexpect dirty 1\nexpect notice 1\n"
        log = self.play("--project", recover + "ctrl Z\nwait 3\nexpect dirty 0\nexpect notice 0\nshot draft-undone\n"
                        "ctrl Y\nwait 3\nexpect dirty 1\nexpect notice 0\nshot draft-redone\ndie\n", dies=True, size="854x480")
        self.assertIn("Recovered unsaved edits", log)
        # Repeated F10 is refused with edits in progress. That warning has its own lifetime.
        log = self.play("--project", recover + "key F10\nwait 3\nexpect notice 1\nctrl Z\nwait 3\n"
                        "expect dirty 0\nexpect notice 1\nexpect draft 0\nquit\nwait 3\n")
        self.assertIn("Recovery refused", log)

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

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all for recorded History")
    def test_a_project_goes_from_an_agent_to_a_person_and_back_and_keeps_the_work_of_both(self):
        import threading
        from test_project_mcp import Stdio
        library = self.scratch / "handover"
        shutil.rmtree(library, ignore_errors=True)
        library.mkdir()

        class Agent(Stdio):
            """A new process every time, so it knows only what is on disk."""
            def ok(self, name, /, **args):
                result = self.call(name, project="meadow", **args)
                assert not result.get("isError"), result["content"][0]["text"]
                return result["structuredContent"]

            def things(self):
                return {i["name"]: (i["x"], i["z"], i["height"]) for i in self.ok("inspect")["instances"] if i.get("name")}

        scene = library / "meadow/scene.pxs"
        # The agent begins a new game in a new library.
        agent = Agent(self, library)
        agent.ok("create", template="game", include_image=False)
        first = agent.ok("patch", revision=agent.ok("inspect")["revision"], operations=[
            {"op": "text", "index": 0, "value": "Agent Meadow"}, {"op": "add", "name": "Crate", "slot": 3, "x": 9, "z": 8, "height": 1, "yaw": 0},
            {"op": "add", "name": "Bell", "slot": 3, "x": 11, "z": 8, "height": 1, "yaw": 0}])
        by_agent = scene.read_bytes()
        self.project, find = library / "meadow", "ctrl F\nwait 3\ntype {}\nwait 2\nkey Return\nwait 5\nexpect picked 1\n".format
        # A person moves the crate, takes it back, does it again and saves.
        self.play("--project", "wait 6\n" + find("Crate") + "expect x 9\nkey Left\nwait 3\nexpect x 8\nexpect undo 1\nctrl Z\nwait 3\nexpect x 9\nexpect dirty 0\n"
                  "ctrl Y\nwait 3\nexpect x 8\nexpect dirty 1\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 4\n")
        by_person = scene.read_bytes()
        self.assertNotEqual(by_person, by_agent)
        # The agent's old revision is stale and changes nothing. With a fresh look it adds to what the person did.
        agent = Agent(self, library)
        late = agent.call("patch", project="meadow", revision=first["revision"], operations=[{"op": "text", "index": 1, "value": "Too late"}])
        self.assertTrue(late.get("isError"))
        self.assertEqual(scene.read_bytes(), by_person)
        seen = agent.ok("inspect")
        self.assertEqual(agent.things()["Crate"], (8, 8, 1))
        bell = next(i["id"] for i in seen["instances"] if i.get("name") == "Bell")
        agent.ok("patch", revision=seen["revision"], operations=[{"op": "edit", "id": bell, "height": 3}])
        # The person opens it again, sees both, and moves the bell. The agent adds a lamp meanwhile. Combine keeps both, a crash loses nothing.
        done = []

        def meanwhile():
            end = time.time() + 60
            while time.time() < end and not list((library / "meadow").glob(".parallax-draft*")):
                time.sleep(.05)
            other = Agent(self, library)
            done.append(other.ok("patch", revision=other.ok("inspect")["revision"],
                                 operations=[{"op": "add", "name": "Lamp", "slot": 3, "x": 13, "z": 8, "height": 1, "yaw": 0}]))
        busy = threading.Thread(target=meanwhile)
        busy.start()
        log = self.play("--project", "wait 6\nexpect undo 0\ntell count\n" + find("Crate") + "expect x 8\n" + find("Bell") + "expect x 11\nexpect tall 3\nkey Left\nwait 3\nexpect x 10\nexpect draft 1\n"
                        "until external 1\nctrl O\nwait 4\nkey Return\nwait 6\nexpect external 0\nexpect dirty 1\ntell count\n" + find("Lamp") + find("Bell") + "expect x 10\ndie\n", dies=True)
        busy.join()
        self.assertTrue(done)
        [(before, after)] = [re.findall(r"^count is (\d+)$", log, re.M)]
        self.assertEqual(int(after), int(before) + 1)
        self.play("--project", "wait 6\nkey F10\nwait 5\nexpect dirty 1\n" + find("Bell") + "expect x 10\nctrl S\nwait 5\nexpect dirty 0\nquit\nwait 4\n")
        # Back to the agent: the work of both is there.
        agent = Agent(self, library)
        both, now = scene.read_bytes(), agent.ok("inspect")
        things = agent.things()
        self.assertEqual([things[n] for n in ("Crate", "Bell", "Lamp")], [(8, 8, 1), (10, 8, 3), (13, 8, 1)])
        self.assertIn(b"Agent~Meadow", both)
        self.assertEqual([i for i in agent.ok("check")["issues"] if i["severity"] == "error"], [])
        # Restore what the person first saved and come back to the last save the same way.
        snapshots = [s for s in agent.ok("history")["snapshots"] if (library / "meadow/.mcp-history" / s).read_bytes() == by_person]
        self.assertEqual(len(snapshots), 1)
        agent.ok("revert", revision=now["revision"], snapshot=snapshots[0])

        def without_next_id(data):  # The number of the lamp is never given to something else.
            lines = data.split(b"\n")
            return [lines[0], lines[1].split()[:3] + lines[1].split()[4:], *lines[2:]]
        self.assertEqual(without_next_id(scene.read_bytes()), without_next_id(by_person))
        self.play("--project", "wait 6\n" + find("Crate") + "expect x 8\n" + find("Bell") + "expect x 11\nexpect dirty 0\nquit\nwait 4\n")
        agent = Agent(self, library)
        agent.ok("revert", revision=agent.ok("inspect")["revision"], snapshot=agent.ok("history")["snapshots"][0])
        self.assertEqual(scene.read_bytes(), both)
        # And it is still a game that can be won.
        self.assertIn('"won"', json.dumps(agent.ok("playtest", styles=["expert"], seeds=2)))

    def test_recovery_selects_the_moved_fox(self):
        import project_mcp as pm
        self._fresh_hub("Garden")
        self.play("--hub", "wait 5\nkey N\nwait 3\nkey Down\nkey Down\ntype Garden\nwait 3\nkey Return\nuntil kind 2\nwait 10\n"
                  "ctrl F\nwait 2\ntype Fox\nwait 2\nkey Return\nwait 5\nexpect picked 1\nexpect z 11\n"
                  "key Up\nwait 5\nexpect z 10\nexpect draft 1\nshot fox-edit\ndie\n", size="854x480", dies=True)
        saved = pm.Project(self.project)
        places = saved.scene.instances
        fox, = [i for i, p in enumerate(places) if p.get("name") == "Fox"]
        self.assertEqual(places[fox]["z"], 11)
        self.assertGreater(fox, 0)
        # No search after F10. The next edit would affect exactly what the Inspector shows.
        recovered = f"expect picked 1\nexpect selected {fox}\nexpect z 10\nexpect dirty 1\nexpect undo 1\n"
        self.play("--project", "wait 6\nexpect picked 0\nexpect recoverable 1\nkey F10\nwait 5\nshot fox-recovered\n" + recovered +
                  "ctrl Z\nwait 5\nexpect picked 0\nexpect dirty 0\nexpect draft 0\nctrl Y\nwait 5\nshot fox-redone\n" + recovered +
                  "ctrl S\nwait 5\nexpect dirty 0\nexpect draft 0\nexpect faults 0\nquit\nwait 4\n", size="854x480")
        places[fox]["z"] = 10
        self.assertEqual(pm.Project(self.project).scene.instances, places)

    def test_recovery_after_delete_leaves_no_object_selected(self):
        self.play("--project", "wait 5\nclick 302\nwait 2\nkey Delete\nwait 4\nexpect count 2\nexpect draft 1\ndie\n", dies=True)
        # A local edit blocks recovery. Undo it before retrying with the gem selected.
        log = self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 4\nkey F10\nwait 4\n"
                        "expect count 3\nexpect selected 1\nexpect x -1\nexpect dirty 1\nexpect undo 1\nctrl Z\nwait 4\n"
                        "expect x 0\nexpect dirty 0\nexpect draft 1\nkey F10\nwait 5\nexpect count 2\nexpect picked 0\n"
                        "ctrl Z\nwait 4\nexpect count 3\nexpect picked 1\nexpect selected 1\nexpect dirty 0\n"
                        "ctrl Y\nwait 4\nexpect picked 0\nkey Left\nwait 3\nexpect undo 1\nctrl S\nwait 5\nexpect draft 0\nquit\nwait 4\n")
        self.assertIn("Recovery refused", log)
        expected = SCENE.replace("\n3 2 0 1\n", "\n2 2 0 1\n").replace("6 0 1 0 0 3 Block -\n", "")
        self.assertEqual((self.project / "scene.pxs").read_text(), expected)

    @unittest.skipUnless((ROOT / "bin/play").is_file() and (ROOT / "bin/parallax").is_file(), "make all for MCP edits")
    def test_recovery_keeps_ids_for_the_next_agent_edit(self):
        from test_project_mcp import Stdio
        self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 4\nexpect draft 1\ndie\n", dies=True)
        # Spend object 4 and rule 1 before recovering the move. Interrupt again
        # before Save to verify that the regular draft sync carried both IDs.
        self.play("--project", "wait 6\nclick 302\nwait 2\nkey N\nwait 4\nexpect count 4\nctrl 3\nwait 3\npress Rules\nwait 3\n"
                  "press + Add a rule\nwait 3\nchip Lightning and thunder\nwait 4\nexpect undo 2\nctrl Z\nwait 3\nctrl Z\nwait 4\n"
                  "ctrl 1\nwait 3\nexpect count 3\nexpect dirty 0\nkey F10\nwait 5\nexpect selected 1\nexpect x -1\nexpect draft 1\ndie\n", dies=True)
        self.assertEqual((self.project / "scene.pxs").read_text(), SCENE)
        self.play("--project", "wait 5\nkey F10\nwait 5\nexpect x -1\nctrl S\nwait 5\nexpect dirty 0\nexpect draft 0\nquit\nwait 3\n")
        agent = Stdio(self, self.scratch)
        rev = agent.call("inspect", project="garden")["structuredContent"]["revision"]
        reply = agent.call("patch", project="garden", revision=rev, operations=[
            dict(op="add", name="Beacon", x=9, z=7, height=2, yaw=0, slot=0),
            dict(op="rule", index=0, event="start", action="flash")])
        self.assertFalse(reply.get("isError"), reply)
        saved = agent.call("inspect", project="garden")["structuredContent"]
        self.assertEqual([p["id"] for p in saved["instances"]], [1, 2, 3, 5])
        self.assertEqual(saved["instances"][1]["x"], -1)
        self.assertEqual([r["rule_id"] for r in saved["game"]["rules"]], [2])
        self.play("--project", "wait 5\nctrl F\nwait 3\ntype #5\nwait 2\nkey Return\nwait 4\nexpect picked 1\nexpect x 9\n"
                  "ctrl 3\nwait 3\npress Rules\nwait 3\nsaid flash lightning and play thunder\nshot recovered-agent\nquit\nwait 4\n")

    def test_recovery_is_visible_for_the_current_scene_until_resolved(self):
        scene = self.project / "scene.pxs"
        begin = "wait 6\nexpect recoverable 0\nclick 301\nwait 2\nkey Left\nwait 5\nexpect draft 1\nexpect recoverable 0\ndie\n"
        self.play("--project", begin, dies=True)
        prior = self.draft()
        draft = self.project / ".parallax-draft"
        saved = self.project / "saved-draft"
        draft.rename(saved)
        draft.symlink_to(saved)
        self.play("--project", "wait 5\nexpect recoverable 0\nclick 3300\nwait 3\nnone 208\nnone 237\nkey Escape\nwait 3\nquit\nwait 3\n")
        self.assertEqual(saved.read_text(), prior)
        draft.unlink()
        saved.rename(draft)
        # A second writer can retire the draft while Enter points at it.
        self.play("--project", "wait 6\nexpect recoverable 1\nclick 3300\nwait 3\nkey Up\nwait 3\n"
                  "lose .parallax-draft\nuntil recoverable 0\nwait 4\nnone 208\nnone 237\nkey Return\nwait 5\n"
                  "expect kind 2\nexpect dirty 0\nkey Escape\nwait 3\nquit\nwait 4\n")
        draft.write_text(prior)
        self.play("--project", "wait 6\nexpect recoverable 1\nctrl K\nwait 3\ntype recover draft\nwait 3\n"
                  "lose .parallax-draft\nuntil recoverable 0\nwait 4\nnone 1500\nkey Escape\nwait 3\nquit\nwait 4\n")
        draft.write_text(prior)
        self.play("--project", "wait 290\nexpect recoverable 1\nshot draft-idle\nclick 3300\nwait 3\nexpect faults 0\nshot draft-menu\n"
                  "click 208\nwait 4\nexpect recoverable 0\nexpect dirty 1\nexpect undo 1\nctrl S\nwait 6\n"
                  "expect dirty 0\nexpect draft 0\nexpect recoverable 0\nclick 3300\nwait 3\nnone 208\nnone 237\n"
                  "key Escape\nwait 3\nquit\nwait 3\n", size="1280x720")
        self.assertIn("-1 -4 1 0 1 2 Gem", scene.read_text())
        self.play("--project", begin, dies=True)
        scene.write_text(scene.read_text().replace("Gem", "Ruby"))
        self.play("--project", "wait 6\nexpect recoverable 1\nctrl K\nwait 2\ntype combine draft\nwait 3\n"
                  "shot draft-search\nkey Return\nwait 5\nexpect dirty 1\nexpect recoverable 0\nexpect undo 1\n"
                  "ctrl S\nwait 4\nexpect dirty 0\nexpect draft 0\nquit\nwait 3\n")
        self.assertIn("-2 -4 1 0 1 2 Ruby", scene.read_text())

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
                        "expect picked 1\nexpect selected 1\nexpect x -1\nshot recovered-rename\nctrl Z\nwait 4\nexpect dirty 0\n"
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
        # px new checks each game with this tool before it writes a project. The first one, Beacon Valley, also makes its land and models.
        self.checker()
        for helper in ("forge", "character"):
            shutil.copy2(ROOT / "bin" / helper, self.app / "bin" / helper)
        library = self.scratch / "library"
        self.play("--hub", "wait 10\nexpect kind 1\nexpect faults 0\nclick 3091\nuntil kind 2\nwait 20\nexpect faults 0\n"
                  "expect dirty 0\nkey F5\nwait 5\nexpect playing 1\nclick 202\nwait 3\nexpect playing 0\nquit\nwait 5\n")
        # The arrows choose a game in New project. A second Beacon Valley gets its own name.
        self.play("--hub", "wait 10\nkey N\nwait 3\nexpect faults 0\nkey Down\nwait 2\nkey Down\nwait 2\ntype My_Yard\nwait 2\n"
                  "key Return\nuntil kind 2\nwait 5\nquit\nwait 5\n")
        self.play("--hub", "wait 10\nclick 3091\nuntil kind 2\nwait 5\nquit\nwait 5\n")
        self.assertEqual({"Beacon_Valley", "Beacon_Valley_2", "My_Yard"}, {p.name for p in library.iterdir()} & {"Beacon_Valley", "Beacon_Valley_2", "Beacon_Valley_3", "My_Yard"})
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

    @unittest.skipUnless(all((ROOT / "bin" / name).is_file() for name in ("play", "forge")), "Build project tools")
    def test_recovery_of_large_world_placements_with_another_writer(self):
        # Use the same live event injector as the rest of PlayFlow. The
        # agent and Studio have their own fresh profile and game library.
        import test_studio_far
        with tempfile.TemporaryDirectory(prefix="world-", dir=self.scratch) as root:
            pictures = os.environ.get("PX_PLAY_SHOTS")
            out = Path(pictures).resolve() / "world-recovery" if pictures else Path(root) / "shots"
            test_studio_far.run(ROOT, Path(root), out, app=self.app)


if __name__ == "__main__":
    unittest.main()
