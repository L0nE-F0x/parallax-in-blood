"""Imported sounds in the browser player: from the import to what Chrome plays.

Every file is one tone, so a page that listens knows which of them it hears. Needs bin/play, Chrome and Playwright."""
import array
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_sound_tools
import test_sounds

SDK = Path(__file__).resolve().parents[1]
MUSIC, VOICE, EFFECT = 440, 1000, 3000


def tone(hz, seconds, rate=24000):
    return array.array("h", [int(16000 * math.sin(2 * math.pi * hz * i / rate)) for i in range(int(seconds * rate))]).tobytes()


@unittest.skipUnless(os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT"), "Needs Chrome and Playwright")
class Heard(unittest.TestCase):
    # The same project and the same tools as in test_sound_tools.py.
    setUp, request, answer, now, sound, game = (getattr(test_sound_tools.SoundTests, name) for name in ("setUp", "request", "answer", "now", "sound", "game"))

    def bring(self, kind, name, hz, seconds, mp3=False):
        file = self.root / "imports" / (name + ".wav")
        file.write_bytes(test_sounds.wav(tone(hz, seconds)))
        if mp3:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-i", file, file.with_suffix(".mp3")], check=True, timeout=60)
            file = file.with_suffix(".mp3")
        return self.sound("add", sounds=[{"file": file.name, "kind": kind, "volume": 100}])["sounds"][0]["id"]

    def listen(self, packed):
        music = self.bring("music", "song", MUSIC, 30, packed)
        voice = self.bring("voice", "hello", VOICE, 3, packed)
        effect = self.bring("effect", "swish", EFFECT, 0.4)
        self.sound("cues", cues=[{"cue": "dash", "id": effect}])
        self.game(music, {"action": "play", "value": voice})
        done = self.answer("export", revision=self.now()["revision"], target="browser")
        self.assertTrue(done["checked"]["replayed"])
        page = self.library / done["player"]
        data = page.read_text()
        self.assertEqual("audio/mpeg" in data, packed)
        run = subprocess.run(["node", SDK / "browser/play/checks/heard.cjs", page, *map(str, (MUSIC, VOICE, EFFECT))],
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        got = json.loads(run.stdout)
        self.assertEqual(got["faults"], [])
        rows, full = got["rows"], 16000 / 32768 * 0.35
        def near(name, *want):
            for hz, value, share in zip((MUSIC, VOICE, EFFECT), rows[name]["tones"], want):
                self.assertAlmostEqual(value / full, share, delta=0.06, msg=f"{hz} Hz, {name}: {rows}")
        self.assertFalse(rows["before"]["context"], "sound before the first press")
        near("title", 0.81, 0, 0)
        self.assertEqual((rows["voice"]["mode"], rows["voice"]["sound"]["shots"]), ("play", [voice]))
        near("voice", 0.35, 1, 0)
        near("music", 1, 0, 0)
        self.assertGreater(rows["effect"]["tones"][2] / full, 0.5, rows)
        near("muted", 0, 0, 0)
        near("again", 1, 0, 0)
        near("paused", 0.32, 0, 0)
        self.assertFalse(rows["kept"]["context"], "a player who turned the sound off hears a note")

    def test_a_voice_an_effect_and_music_from_wav_files(self):
        self.listen(False)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Needs ffmpeg")
    def test_the_same_from_mp3_files(self):
        self.listen(True)


if __name__ == "__main__":
    unittest.main()
