"""Play exported games with a gamepad, a keyboard and a mouse in both desktop programs.

test_live.c is preloaded into the shipped C and Blood players. It attaches a
virtual SDL gamepad, sends the same input at the same frames and records every
frame and every sound sample. Both programs must leave equal files. Exact
frame comparisons use one Blood worker because the scripted clock cannot
schedule a background mesh upload. A separate live comparison uses both
schedules. Set PARALLAX_KEEP to inspect pictures and sound.
"""
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import player
import sound_tools
import sounds
import test_blood_player as parity

ROOT = parity.ROOT
KEY = {"enter": (40, 13), "esc": (41, 27), "space": (44, 32), "shift": (225, 0x400000e1), "a": (4, 97), "d": (7, 100),
       "e": (8, 101), "m": (16, 109), "p": (19, 112), "r": (21, 114), "s": (22, 115), "w": (26, 119), "down": (81, 0x40000051),
       "up": (82, 0x40000052), "b": (5, 98), "t": (23, 116)}
SOUTH, EAST, WEST, NORTH, START, UP, DOWN, LEFT, RIGHT = 0, 1, 2, 3, 6, 11, 12, 13, 14


def hold(verb, first, last, *what):
    """Press at one frame, let go at another."""
    return [(first, verb, *what, 1), (last, verb, *what, 0)]


def key(name, first, last):
    return hold("key", first, last, *KEY[name])


# One trip out and back. A 700 ms display stall between the two legs
# contributes only the allowed 30 simulation ticks. The other intervals
# are whole sixths of a second at all three refresh rates.
RATES = (30, 60, 144)
TRIP = [(60, ()), (60, ("d",)), ("stall", 700), (20, ("a", "space")), (40, ("a",)), (60, ())]


def cadence(hz):
    """The same time intervals and button edges for SDL and Chrome."""
    first = hz // 2 + 1
    script = [*key("enter", first, first + 1)]
    intervals = []
    keys = ()
    for ticks, change in TRIP:
        at = first + len(intervals)
        if ticks == "stall":
            script += [(at - 1, "shot"), (at, "stall", change)]
            intervals.append([change, list(keys)])
            continue
        for name in keys:
            if name not in change:
                script.append((at, "key", *KEY[name], 0))
        for name in change:
            if name not in keys:
                script.append((at, "key", *KEY[name], 1))
        keys = change
        count, remainder = divmod(ticks * hz, 120)
        assert not remainder
        intervals.extend([[1000 / hz, list(keys)]] * count)
    end = first + len(intervals)
    script += [(end - 1, "shot"), (end, "quit")]
    return script, intervals


def gamepad():
    """Title, stick at several strengths, the cross, all three actions, pause, a lost pad."""
    steps = [(5, "pad", 1), (20, "shot"), *hold("button", 30, 34, SOUTH)]
    for frame, x, y in ((50, 32767, 0), (110, 9000, 12000), (170, -4000, 3000), (200, -15000, -21000), (260, 0, 0),
                        (400, 0, -32768), (412, 6900, 0), (424, 0, 6000)):   # just past and just inside the dead zone
        steps += [(frame, "axis", 0, x), (frame, "axis", 1, y)]
    steps += [*hold("button", 70, 72, SOUTH), *hold("button", 120, 130, EAST), *hold("button", 215, 216, WEST), (240, "shot"),
              *hold("button", 270, 300, RIGHT), *hold("button", 285, 310, UP), *hold("button", 320, 322, START), (340, "shot"),
              *hold("button", 345, 347, DOWN), *hold("button", 352, 354, UP), *hold("button", 360, 380, SOUTH),
              *hold("button", 390, 392, SOUTH), (450, "pad", 0), (460, "shot")]
    return sorted(steps, key=lambda s: s[0]) + [(480, "quit")]


def keyboard():
    """Keys, taps shorter than a tick, sound off and on, the mouse on a menu and as an attack."""
    steps = [(20, "shot"), *key("enter", 30, 33), *key("d", 45, 140), *key("space", 60, 62), *key("s", 90, 200),
             *key("shift", 100, 104), *key("e", 130, 131), *hold("mouse", 150, 170, 400, 200), *key("a", 180, 260),
             *key("m", 210, 212), *key("m", 235, 237), (250, "shot"), *key("esc", 270, 272), (280, "move", 480, 300),
             (284, "move", 481, 330), (290, "shot"), *key("down", 294, 296), *key("p", 310, 312), *key("w", 320, 360),
             (340, "focus", 0), (350, "shot"), (355, "focus", 1), *key("enter", 365, 367), *key("r", 390, 392), (420, "shot")]
    return sorted(steps, key=lambda s: s[0]) + [(440, "quit")]


def camera():
    """A camera behind the player: mouse and right stick, an attack, then pause and a lost window, which free the mouse."""
    steps = [(5, "pad", 1), *key("enter", 30, 33), *((f, "turn", 25, -4) for f in range(45, 85)), (90, "shot"), *key("w", 60, 125),
             (130, "axis", 2, 21000), (130, "axis", 3, 9000), (165, "axis", 2, 0), (165, "axis", 3, 0), (170, "shot"),
             *hold("mouse", 175, 180, 400, 200), *key("esc", 200, 202), *((f, "turn", 40, 30) for f in range(206, 216)), (218, "shot"),
             *key("p", 220, 222), (232, "shot"), (240, "focus", 0), (246, "focus", 1), *key("enter", 260, 262),
             *((f, "turn", -30, 0) for f in range(270, 300)), *key("d", 280, 330), (335, "shot")]
    return sorted(steps, key=lambda s: s[0]) + [(420, "quit")]


def levels():
    """Win level 1, the card, pause in level 2, a checkpoint, two losses, continue, the title with a saved run."""
    steps = [(20, "shot"), *key("enter", 30, 33), *key("w", 40, 150), (240, "shot"), *key("enter", 250, 252),
             *key("esc", 270, 272), (290, "shot"), *key("p", 294, 296), *key("d", 300, 392), *key("a", 400, 540), (680, "shot"),
             *key("enter", 690, 692), (720, "shot"), *key("a", 730, 870), (1000, "shot"), *key("down", 1010, 1012),
             *key("s", 1020, 1022), (1026, "shot"), *key("enter", 1030, 1032), (1060, "shot"), *key("down", 1070, 1072),
             *key("enter", 1080, 1082), (1100, "shot")]
    return sorted(steps, key=lambda s: s[0]) + [(1110, "quit")]


def shop():
    """Buy with keys, sold out, leave, then a free choice from the bag with the gamepad and once more with B."""
    steps = [(5, "pad", 1), *key("enter", 30, 33), (60, "shot"), *key("e", 70, 72), (100, "shot"), *key("enter", 110, 112), (125, "shot"),
             *key("down", 130, 132), *key("e", 140, 142), (155, "shot"), *key("esc", 165, 167), *key("d", 180, 330),
             *hold("button", 340, 342, NORTH), (370, "shot"), *hold("button", 380, 382, SOUTH), (395, "shot"), *hold("button", 400, 402, EAST),
             *key("a", 410, 560), *key("b", 570, 572), (600, "shot"), *key("b", 610, 612), *key("s", 620, 740), (750, "shot")]
    return sorted(steps, key=lambda s: s[0]) + [(760, "quit")]


def choices():
    """Use both switches, pause on the eighth row and buy from the first."""
    steps = [*key("enter", 30, 32), *key("e", 70, 72), (100, "shot"),
             *key("up", 110, 112), *key("enter", 120, 122), (130, "shot"),
             *key("up", 140, 142), *key("up", 150, 152), *key("enter", 160, 162), (170, "shot")]
    for i in range(7):
        steps.extend(key("down", 180+i*6, 182+i*6))
    steps += [(230, "shot"), *key("p", 240, 242), (262, "shot"), *key("p", 280, 282), (310, "shot")]
    for i in range(7):
        steps.extend(key("up", 320+i*6, 322+i*6))
    steps += [*key("enter", 380, 382), (400, "shot"), *key("esc", 410, 412), *key("d", 430, 600),
              *key("a", 610, 780), (790, "shot"), (800, "quit")]
    return steps


@unittest.skipUnless(sys.platform.startswith("linux") and parity.PLAYER.is_file() and parity.C_HOST.is_file(),
                     "needs Linux, bin/parallax and bin/player (make parity)")
class Live(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(parity.BloodPlayer.doClassCleanups)
        parity.BloodPlayer.setUpClass()
        cls.work = parity.BloodPlayer.work
        cls.hook = cls.work / "live.so"
        subprocess.run([os.environ.get("CC", "clang"), "-O1", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        ROOT / "tools/test_live.c", "-o", cls.hook, "-lSDL3", "-ldl"], check=True)

    def play(self, program, folder, script, name, *more):
        out = self.work / f"{folder.name}-{name}"
        (out / "home").mkdir(parents=True)
        text = "".join(" ".join(map(str, step)) + "\n" for step in script)
        (out / "script.txt").write_text(text)
        env = dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy", SDL_JOYSTICK_HIDAPI="0", LD_PRELOAD=str(self.hook),
                   XDG_DATA_HOME=str(out / "home"), LIVE_SCRIPT=str(out / "script.txt"), LIVE_OUT=str(out))
        run = subprocess.run([program, *more], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, f"{name}: {run.stderr[-1500:]}")
        if keep := os.environ.get("PARALLAX_KEEP"):
            shutil.copytree(out, Path(keep) / out.name, dirs_exist_ok=True)
        return out

    def project(self, scene, **more):
        project = parity.BloodPlayer("test_every_sample_scene").project(scene, **more)
        return project.rename(self.work / f"{scene}-{self._testMethodName}")

    def settings(self, path, changes):
        lines = path.read_text().split("\n")
        settings = lines[3].split()
        for i, value in changes.items():
            settings[i] = str(value)
        path.write_text("\n".join([*lines[:3], " ".join(settings), *lines[4:]]))

    def both(self, project, script, *more):
        self.settings(project / "scene.pxs", {38: 2})  # the samples have no music
        outs = []
        for host in player.HOSTS:
            program = player.export(project, self.work / f"{project.name}-export-{host}", host)
            # A frame is instantaneous on the injected clock. Let the
            # renderer finish its slices against that same clock.
            with patch.dict(os.environ, BLOOD_THREADS="1"):
                outs.append(self.play(program, project, script, host, *more))
        c, blood = outs
        frames = [(out / "frames.txt").read_text().splitlines() for out in outs]
        self.assertGreater(len(frames[0]), 400)
        # The input must have moved something, or equal files would prove nothing.
        self.assertGreater(len({line.split()[2] for line in frames[0]}), 300, "the picture stood still")
        wrong = [a for a, b in zip(*frames) if a != b]
        self.assertEqual((wrong[:5], len(frames[0])), ([], len(frames[1])), f"{len(wrong)} frames differ")
        self.mouse = [line.split() for line in (c / "mouse.txt").read_text().splitlines()]
        self.assertEqual((c / "mouse.txt").read_text(), (blood / "mouse.txt").read_text(), "the mouse is held at other times")
        sound = [(out / "sound.f32").read_bytes() for out in outs]
        loud = max(map(abs, struct.unpack(f"<{len(sound[0]) // 4}f", sound[0])))
        self.assertTrue(0.05 < loud <= 1, f"peak {loud}")
        self.assertTrue(sound[0] == sound[1], "the sound differs")
        return struct.unpack(f"<{len(sound[0]) // 4}f", sound[0])

    def test_long_render_intervals_do_not_drain_a_primed_audio_queue(self):
        folder = self.project("rich")
        results = []
        for host in player.HOSTS:
            program = player.export(folder, self.work / f"{folder.name}-export-{host}", host)
            with patch.dict(os.environ, LIVE_AUDIO_STRESS="1"):
                out = self.play(program, folder, [*key("enter", 3, 5), (105, "quit")], host)
            depths = [int(row.split()[1]) for row in (out / "queue.txt").read_text().splitlines()]
            self.assertGreater(len(depths), 90)
            self.assertGreaterEqual(min(depths), 0, "device ran out of stereo frames")
            self.assertLess(max(depths), 15*512)
            results.append((depths, (out / "sound.f32").read_bytes()))
        self.assertEqual(results[0][0], results[1][0])
        self.assertTrue(results[0][1] == results[1][1])

    def test_input_at_three_frame_rates_and_a_stall(self):
        """A single recording must leave identical saves at 30, 60 and 144 Hz."""
        import test_game_mcp as games
        case = games.DesktopTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        folder = case.library / "test"
        programs = {host: player.export(folder, self.work / f"rates-{host}", host) for host in player.HOSTS}
        expected = None
        for hz in RATES:
            script, _ = cadence(hz)
            with patch.dict(os.environ, LIVE_HZ=str(hz), BLOOD_THREADS="1"):
                outs = [self.play(exe, folder, script, f"{host}-{hz}") for host, exe in programs.items()]
            for output in outs:
                save = next((output / "home").rglob("*.pxsave")).read_bytes()
                self.assertEqual(save[:8], b"PXSAVE02")
                self.assertEqual(struct.unpack_from("<I", save, 40)[0], 270, output.name)
                if expected is None:
                    expected = save
                self.assertTrue(save == expected, f"the save differs at {output.name}")
            for file in ("frames.txt", "sound.f32"):
                a, b = [(output / file).read_bytes() for output in outs]
                self.assertTrue(a and a == b, f"{file} differs at {hz} Hz")

    def test_focus_cancels_a_pending_pad_press_without_eating_a_normal_tap(self):
        """The frame after tick 10 has no tick at 144 Hz. Dash is still pending then."""
        folder = self.project("rich")
        for host in player.HOSTS:
            exe = player.export(folder, self.work / f"focus-{host}", host)
            states = {}
            for mode in ("idle", "tap", "blur"):
                script = [(2, "pad", 1), *key("enter", 73, 75)]
                if mode != "idle":
                    script.extend(hold("button", 85, 86, SOUTH))
                if mode == "tap":
                    script += [(97, "quit")]
                else:
                    script += [(86, "focus", 0), (106, "focus", 1), *key("p", 110, 112), (121, "quit")]
                with patch.dict(os.environ, LIVE_HZ="144"):
                    out = self.play(exe, folder, script, f"{host}-{mode}")
                states[mode] = next((out / "home").rglob("*.pxsave")).read_bytes()
                self.assertEqual(struct.unpack_from("<I", states[mode], 40)[0], 20, out.name)
            self.assertTrue(states["idle"] != states["tap"], f"{host} missed the short tap")
            self.assertTrue(states["idle"] == states["blur"], f"{host} carried a tap through pause")

    @unittest.skipUnless(os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT"),
                         "Needs Chrome and Playwright")
    def test_browser_input_matches_live_blood_and_cancels_an_interrupted_tap(self):
        """Run the same inputs in an offline export, including a tap just before focus loss."""
        import test_game_mcp as games
        case = games.DesktopTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        folder = case.library / "test"
        exe = player.export(folder, self.work / "rate-reference", "blood")
        with patch.dict(os.environ, LIVE_HZ="60"):
            native = self.play(exe, folder, cadence(60)[0], "reference")
        expected = next((native / "home").rglob("*.pxsave")).read_bytes()
        # Check the intended controls too. Two hosts ignoring input would also agree.
        plan = dict(steps=[dict(ticks=60), dict(ticks=90, x=100), dict(ticks=20, x=-100, dash=True),
                           dict(ticks=40, x=-100), dict(ticks=60)])
        seen = case.call("replay", host="native", seed=1, plan=plan, include_image=False, inspect={"from": 270, "count": 1})
        made = case.call("export", revision=case.base["revision"], target="browser")
        out = self.work / "browser-rates"
        out.mkdir()
        (out / "intervals.json").write_text(json.dumps({hz: cadence(hz)[1] for hz in RATES}))
        run = subprocess.run(["node", ROOT / "browser/play/checks/cadence.cjs", case.library / made["player"], out, seen["digest"]],
                             capture_output=True, text=True, timeout=180)
        if keep := os.environ.get("PARALLAX_KEEP"):
            shutil.copytree(out, Path(keep) / out.name, dirs_exist_ok=True)
        self.assertEqual(run.returncode, 0, run.stdout[-500:] + run.stderr[-1800:])
        for hz in RATES:
            save = (out / f"{hz}.pxsave").read_bytes()
            self.assertTrue(save == expected, f"browser at {hz} Hz differs from desktop at 60 Hz")

    def test_background_models_keep_play_sound_and_saves(self):
        """Start after two seconds on the title. Compare the first decision through Quit."""
        folder = self.project("rich")
        self.settings(folder / "scene.pxs", {38: 2})
        start = 120
        script = [(4, "pad", 1), (start - 1, "shot"), *key("enter", start, start + 2),
                  *key("d", start + 5, start + 22), *hold("button", start + 15, start + 17, SOUTH),
                  (start + 32, "shot"), (start + 45, "quit")]
        reference = None
        for host in player.HOSTS:
            exe = player.export(folder, self.work / f"loading-{host}", host)
            for width in ("1", "2"):
                with patch.dict(os.environ, BLOOD_THREADS=width, LIVE_HZ="60"):
                    output = self.play(exe, folder, script, f"{host}-{width}", "--sound-wait")
                frames = (output / "frames.txt").read_text().splitlines()
                self.assertEqual(len(frames), script[-1][0])
                # All sounds and controls include cold loading. A worker
                # may replace the full model during the title. Compare the
                # ready title and every picture from the first input.
                pictures = frames[start - 1:]
                self.assertGreater(len({line.split()[2] for line in pictures}), 30)
                save, = (output / "home").rglob("*.pxsave")
                self.assertEqual(save.read_bytes()[:8], b"PXSAVE02")
                values = {"pictures": pictures, "save": save.read_bytes(), "audio": (output / "sound.f32").read_bytes(),
                          "mouse": (output / "mouse.txt").read_bytes()}
                self.assertTrue(values["audio"])
                if reference is None:
                    reference = values
                else:
                    for part, data in values.items():
                        self.assertTrue(data == reference[part], f"{host} with {width} worker(s) differs in {part}")

    def test_gamepad(self):
        self.both(self.project("rich"), gamepad())

    def test_keyboard_and_mouse(self):
        self.both(self.project("waves"), keyboard())
        self.assertEqual(self.mouse, [], "only a camera that turns takes the mouse")

    def test_a_shop_and_the_bag(self):
        self.both(self.project("stall", cast=("goal", "hero"), text=parity.SHOP), shop())
        # What was bought is in the save of both.
        saves = [next((self.work / f"stall-{self._testMethodName}-{host}" / "home").rglob("*.pxsave")).read_bytes() for host in player.HOSTS]
        self.assertEqual(*saves)

    def test_language_before_play_and_on_pause(self):
        import test_web_shop
        root = test_web_shop.make_project(self, test_web_shop.WORDS).rename(self.work / "languages")
        # First start is in the other language. Switch back on Pause, via
        # the last button but one after the sound sliders. Then move and leave.
        steps = [(18, "shot"), *key("up", 22, 24), *key("up", 30, 32), *key("enter", 38, 40), (54, "shot"),
                 *key("down", 58, 60), *key("down", 64, 66), *key("enter", 74, 76), (110, "shot"),
                 *key("p", 120, 122), *key("up", 130, 132), *key("up", 140, 142), (155, "shot"),
                 *key("enter", 165, 167), (180, "shot"), *key("p", 190, 192),
                 *key("d", 200, 345), *key("a", 351, 496), (502, "shot"), (510, "quit")]
        self.both(root, steps)
        import project_review
        frames = self.work / "languages-blood"
        size = tuple(map(int, (frames / "frames.txt").read_text().splitlines()[0].split()[1].split("x")))
        before, after = (project_review.rgb((frames / file).read_bytes(), *size) for file in ("00155.png", "00180.png"))
        self.assertGreater(sum(abs(x - y) > 24 for x, y in zip(before, after)), 100, "Pause never changed language")

    def test_the_controls_page_and_captions(self):
        import test_web_shop
        root = test_web_shop.make_project(self, test_web_shop.WORDS).rename(self.work / "controls")
        # Forward on T and captions on from the title. W is no way then, T is one, and the first hit after three seconds
        # is written down. On pause a pad comes, and the dash takes the button of the bag.
        steps = [(24, "shot"), *key("up", 30, 32), *key("enter", 38, 40), (54, "shot"), *key("enter", 60, 62), (70, "shot"), *key("t", 76, 78), (88, "shot"),
                 *key("up", 94, 96), *key("up", 102, 104), *key("up", 110, 112), *key("enter", 118, 120), (128, "shot"), *key("esc", 134, 136),
                 *key("down", 142, 144), *key("enter", 150, 152), (156, "shot"), *key("w", 160, 196), (200, "shot"), *key("t", 206, 300), (304, "shot"), (345, "shot"),
                 *key("d", 350, 440), *key("a", 446, 510), *key("p", 520, 522), *key("up", 530, 532), *key("enter", 540, 542), (550, "pad", 1),
                 *(step for i in range(4) for step in hold("button", 560 + 8*i, 562 + 8*i, DOWN)), *hold("button", 604, 606, SOUTH), (612, "shot"),
                 *hold("button", 618, 620, NORTH), (630, "shot"), *hold("button", 640, 642, EAST), (650, "shot"), (660, "quit")]
        self.both(root, steps)
        kept = [next((self.work / f"controls-{host}" / "home").rglob("controls.txt")).read_text() for host in player.HOSTS]
        self.assertEqual(kept, ["1 23 4 22 7 44 225 8 5 3 1 2 0 1\n"] * 2)

    def test_translated_choices(self):
        # The same project as in Chrome, created through the public operations.
        import test_web_shop
        root = test_web_shop.make_project(self, test_web_shop.TRANSLATED).rename(self.work / "translated")
        self.both(root, choices())
        saves = [next((self.work / f"translated-{host}" / "home").rglob("*.pxsave")).read_bytes() for host in player.HOSTS]
        self.assertEqual(*saves)
        # both() checked every frame byte for byte across hosts. Compare different
        # times on one host here. The background accumulates temporal samples
        # even when paused. Text and focus have much higher contrast.
        import project_review
        captures = self.work / "translated-blood"
        frames = (captures / "frames.txt").read_text().splitlines()
        size = tuple(map(int, frames[0].split()[1].split("x")))

        def picture(frame):
            return project_review.rgb((captures / f"{frame:05d}.png").read_bytes(), *size)

        def changes(a, b):
            return sum(abs(x - y) > 24 for x, y in zip(a, b))

        opened, translated, large, selected, paused, back, bought = map(picture, [100, 130, 170, 230, 262, 310, 400])
        self.assertGreater(changes(opened, translated), 100)
        self.assertGreater(changes(translated, large), 100)
        self.assertGreater(changes(large, selected), 100)
        self.assertGreater(changes(selected, paused), 100)
        self.assertEqual(changes(selected, back), 0)
        self.assertGreater(changes(large, bought), 100)

    def test_a_camera_that_turns(self):
        project = self.project("rich")
        self.settings(project / "scene.pxs", {26: 3, 27: 22, 28: 52, 30: 60})
        self.both(project, camera())
        self.assertEqual([what for _, what in self.mouse], ["hold", "free"] * 3)
        at = [int(frame) for frame, _ in self.mouse]
        for got, want in zip(at, (30, 200, 220, 240, 260, 420)):
            self.assertLessEqual(abs(got - want), 3, f"{at}")

    def test_levels(self):
        project = parity.BloodPlayer.levels(self, self.project("minimal"))
        # A meadow at dusk with a minute to play, which Continue has to name.
        self.settings(project / "levels/cave.pxs", {17: 600, 33: 2, 40: 1})
        self.both(project, levels())

    def test_sound_files(self):
        """Two effects, a voice and music, brought in and exported by the tools: by cue, by rule, as a loop and as soundtrack."""
        project = self.project("rich")
        tones = (("effect", 3000, 0.2, 24000), ("voice", 5000, 4, 44100), ("music", 2000, 3, 48000), ("effect", 7000, 0.5, 22050))
        for ident, (kind, tone, seconds, rate) in enumerate(tones, 1):
            file = self.work / f"{kind}{ident}.wav"
            data = b"".join(struct.pack("<h", round(12000 * math.sin(2 * math.pi * tone * i / rate))) for i in range(int(rate * seconds)))
            file.write_bytes(sounds.header(rate, 1, len(data)) + data)
            self.assertEqual(sound_tools.bring_in(ROOT, project, file, kind)["id"], ident)
        manifest = project / "parallax.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "cues": dict.fromkeys(sounds.CUES, 1)}))
        lines = (project / "scene.pxs").read_text().split("\n")
        placed, parts, rules, texts = map(int, lines[2].split())
        lines[2] = f"{placed} {parts} {rules + 2} {texts}"
        at = 4 + placed + parts + rules
        lines[at:at] = ["1 0 0 30 0 2 0", "1 0 0 31 32 4 0"]  # start: play the voice, repeat the second effect at the crate
        (project / "scene.pxs").write_text("\n".join(lines))
        self.settings(project / "scene.pxs", {42: 3})

        heard = self.both(project, gamepad(), "--sound-wait")[::2]
        for (kind, tone, _, _), least in zip(tones, (0.1, 3, 4, 3)):
            # Seconds in which this pitch is heard, in blocks of 20 ms.
            loud = 0
            for at in range(0, len(heard) - 960, 960):
                a = sum(v * math.cos(2 * math.pi * tone * i / 48000) for i, v in enumerate(heard[at:at + 960]))
                b = sum(v * math.sin(2 * math.pi * tone * i / 48000) for i, v in enumerate(heard[at:at + 960]))
                loud += math.hypot(a, b) / 480 > 0.015
            self.assertGreater(loud * 0.02, least, f"{kind} at {tone} Hz was heard for {loud * 0.02:.2f} s")

    def test_volumes_in_the_pause_menu(self):
        """Keys and a dragging mouse turn music and ambience down, the game keeps them."""
        project = self.project("rich")
        scene = project / "scene.pxs"
        scene.write_text(scene.read_text().rstrip("\n") + "\n@room 1\n4 100 100 100 0 0 0 35 15\n")
        steps = [*key("enter", 30, 33), *key("esc", 150, 152), (165, "shot"), *key("down", 170, 171), *key("down", 174, 175), *key("down", 178, 179),
                 *(step for i in range(10) for step in key("a", 182 + 4 * i, 184 + 4 * i)), (226, "shot"),
                 *hold("mouse", 230, 244, 800, 634), (236, "move", 740, 700), (240, "move", 725, 700), (250, "shot"),
                 *key("p", 260, 262), (400, "shot")]
        heard = self.both(project, sorted(steps, key=lambda s: s[0]) + [(420, "quit")], "--sound-wait")
        for host in player.HOSTS:
            kept = next((self.work / f"{project.name}-{host}" / "home").rglob("volumes.txt"))
            self.assertEqual(kept.read_text(), "0 10 10 0\n")
        rms = [math.sqrt(sum(v * v for v in part) / len(part)) for part in (heard[:4 * 48000], heard[-2 * 48000:])]
        self.assertGreater(rms[0], .01)
        self.assertLess(rms[1], rms[0] * .05, "music and wind are still there")

    def test_the_script_for_real_devices(self):
        """try_devices.py must tell what arrived from what did not."""
        out = self.work / "devices"
        (out / "live").mkdir(parents=True)
        steps = [(5, "pad", 1), *key("enter", 30, 33), *key("d", 50, 60), *key("e", 70, 72), *hold("button", 80, 82, START),
                 (90, "axis", 0, 9000), (100, "pad", 0), (110, "quit")]
        (out / "script.txt").write_text("".join(" ".join(map(str, step)) + "\n" for step in steps))
        env = dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy", SDL_JOYSTICK_HIDAPI="0",
                   LIVE_PRELOAD=str(self.hook), LIVE_SCRIPT=str(out / "script.txt"), LIVE_OUT=str(out / "live"))
        subprocess.run([sys.executable, "-B", ROOT / "tools/try_devices.py", "--log", out / "log.txt"], env=env, check=True,
                       input="y\nit crackled\n", stdout=subprocess.DEVNULL, text=True, timeout=120)
        log = (out / "log.txt").read_text()
        for line in ("arrived   a walking key (1x)", "arrived   E (1x)", "arrived   gamepad found (1x)", "arrived   Start (1x)",
                     "arrived   left stick, a little", "arrived   gamepad unplugged (1x)", "NOT SEEN  left stick, fully",
                     "NOT SEEN  Space", "exit 0", "title screen? yes", "gaps? it crackled", "smoothly? no answer"):
            self.assertIn(line, log, log)


if __name__ == "__main__":
    unittest.main()
