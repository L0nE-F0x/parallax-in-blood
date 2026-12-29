"""Play exported games with a gamepad, a keyboard and a mouse in both desktop programs.

test_live.c is preloaded into the shipped C and Blood players. It attaches a
virtual SDL gamepad, sends the same input at the same frames and records every
frame and every sound sample. Both programs must leave equal files. Set
PARALLAX_KEEP to a folder to look at the pictures and hear the sound of both.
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
       "e": (8, 101), "m": (16, 109), "p": (19, 112), "r": (21, 114), "s": (22, 115), "w": (26, 119), "down": (81, 0x40000051)}
SOUTH, EAST, WEST, START, UP, DOWN, LEFT, RIGHT = 0, 1, 2, 6, 11, 12, 13, 14


def hold(verb, first, last, *what):
    """Press at one frame, let go at another."""
    return [(first, verb, *what, 1), (last, verb, *what, 0)]


def key(name, first, last):
    return hold("key", first, last, *KEY[name])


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

    def project(self, scene):
        project = parity.BloodPlayer("test_every_sample_scene").project(scene)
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
            self.assertLess(max(depths), 15*256)
            results.append((depths, (out / "sound.f32").read_bytes()))
        self.assertEqual(results[0][0], results[1][0])
        self.assertTrue(results[0][1] == results[1][1])

    def test_gamepad(self):
        self.both(self.project("rich"), gamepad())

    def test_keyboard_and_mouse(self):
        self.both(self.project("waves"), keyboard())
        self.assertEqual(self.mouse, [], "only a camera that turns takes the mouse")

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
            for at in range(0, len(heard) - 480, 480):
                a = sum(v * math.cos(2 * math.pi * tone * i / 24000) for i, v in enumerate(heard[at:at + 480]))
                b = sum(v * math.sin(2 * math.pi * tone * i / 24000) for i, v in enumerate(heard[at:at + 480]))
                loud += math.hypot(a, b) / 240 > 0.015
            self.assertGreater(loud * 0.02, least, f"{kind} at {tone} Hz was heard for {loud * 0.02:.2f} s")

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
