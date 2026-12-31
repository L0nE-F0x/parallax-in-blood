import array
import hashlib
import io
import json
import math
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sounds

TOOL = Path(__file__).resolve().parents[1] / "bin/sound"
ROW = {"id": 3, "name": "Old door", "file": "sounds/old_door_" + "a" * 16 + ".wav", "kind": "effect", "volume": 80}


def tone(seconds=0.5, rate=24000, channels=1, level=0.5):
    one = [max(-32768, min(32767, int(32767 * level * math.sin(i * 0.1)))) for i in range(int(seconds * rate))]
    return array.array("h", [v for v in one for _ in range(channels)]).tobytes()


def wav(data, rate=24000, channels=1, bits=16, code=1, size=None, before=b"", after=b""):
    """A WAV file as other programs write it, with chunks around the sound."""
    form = struct.pack("<HHIIHH", code, channels, rate, rate * channels * bits // 8, channels * bits // 8, bits)
    if code == 0xfffe:
        form += struct.pack("<HHIH14s", 22, bits, 0, 1, b"\0\0\0\0\x10\0\x80\0\0\xaa\0\x38\x9b\x71")
    body = b"WAVE" + before + b"fmt " + struct.pack("<I", len(form)) + form
    body += b"data" + struct.pack("<I", len(data) if size is None else size) + data + after
    return b"RIFF" + struct.pack("<I", len(body)) + body


class ImportTests(unittest.TestCase):
    def test_excerpt_checks_the_whole_file_with_small_reads(self):
        rate = 44100
        # The requested interval straddles a chunk boundary.
        raw = wav(tone(1.5, rate, 2), rate=rate, channels=2)
        row = {**ROW, "file": sounds.path_for("Door", raw, "wav")}

        class Guard(io.BytesIO):
            def read(self, count=-1):
                if not 0 < count <= 65536:
                    raise AssertionError("Unbounded audio read")
                return super().read(count)

        file = Guard(raw)
        info, clip = sounds.excerpt(row, file, len(raw), 370, 10)
        self.assertEqual(file.tell(), len(raw))
        a, b = 370 * rate // 1000, 380 * rate // 1000
        self.assertEqual(clip[44:], raw[44 + 4 * a:44 + 4 * b])
        self.assertEqual((info["start_frame"], info["frames"]), (a, b - a))
        with self.assertRaisesRegex(ValueError, "changed"):
            sounds.excerpt(row, Guard(raw[:-4]), len(raw), 0, 2)

    def test_the_one_form_has_a_plain_header_and_no_words_of_other_programs(self):
        data = tone()
        tag = b"LIST" + struct.pack("<I", 12) + b"INFOprivate!"
        raw, done = sounds.convert(wav(data, before=tag, after=tag), "door.wav", "effect")
        self.assertEqual((raw, done), (sounds.header(24000, 1, len(data)) + data, None))
        self.assertNotIn(b"private", raw)
        self.assertEqual(sounds.facts(raw, len(raw)), {"rate": 24000, "channels": 1, "seconds": 0.5})
        self.assertEqual(sounds.convert(raw, "door.wav", "effect"), (raw, None))  # Again changes nothing.
        self.assertEqual(sounds.convert(wav(data, code=0xfffe), "door.wav", "effect")[0], raw)
        for size in (0, 0xffffffff):  # The length is unknown to a program that writes to a pipe.
            self.assertEqual(sounds.convert(wav(data, size=size), "door.wav", "effect")[0], raw)
        self.assertEqual(sounds.convert(wav(data + b"\1"), "door.wav", "effect")[0], raw)  # Half a sample at the end.

    def test_other_depths_become_16_bit(self):
        want = [0, 256, -256, 32512, -32768]
        eight = bytes((v >> 8) + 128 for v in want)
        wide = {24: b"".join((v << 8).to_bytes(3, "little", signed=True) for v in want),
                32: b"".join((v << 16).to_bytes(4, "little", signed=True) for v in want), 8: eight}
        for bits, data in wide.items():
            raw, done = sounds.convert(wav(data, bits=bits), "a.wav", "effect")
            self.assertEqual((list(array.array("h", raw[44:])), done), (want, f"{bits} bit to 16 bit"))
        floats = array.array("f", [0, 0.5, -1, 7, float("nan")]).tobytes()
        self.assertEqual(list(array.array("h", sounds.convert(wav(floats, bits=32, code=3), "a.wav", "effect")[0][44:])),
                         [0, 16383, -32767, 32767, 0])

    def test_a_wrong_file_is_named_for_what_it_is(self):
        def refuse(raw, file, kind="effect"):
            with self.assertRaises(ValueError) as error:
                sounds.convert(raw, file, kind)
            return str(error.exception)
        self.assertIn("perhaps the error message of the service", refuse(b'{"detail": "quota"}', "voice.mp3"))
        self.assertIn("its content is WAV. Rename it", refuse(wav(tone()), "voice.mp3"))
        self.assertEqual("noise.wav is not a WAV file.", refuse(b"\1" * 99, "noise.wav"))
        self.assertIn("contains no sound", refuse(wav(b""), "a.wav"))
        long = wav(bytes(2 * 8000 * 31), rate=8000)
        self.assertIn("has 31.0 s, and effect has at most 30 s. Cut it, or import it as voice.", refuse(long, "a.wav"))
        self.assertEqual(len(sounds.convert(long, "a.wav", "voice")[0]), 44 + 2 * 8000 * 31)
        self.assertTrue(refuse(wav(bytes(2 * 8000 * 601), rate=8000), "a.wav", "music").endswith("600 s. Cut it."))
        with patch.object(sounds.shutil, "which", return_value=None):
            for raw, file in ((b"ID3" + bytes(99), "a.mp3"), (b"OggS" + bytes(99), "a.ogg"), (wav(tone(), rate=96000), "a.wav")):
                self.assertIn("ffmpeg is not installed. Install ffmpeg, or export the sound as WAV", refuse(raw, file))

    def test_flac_aiff_and_m4a(self):
        tool = shutil.which("ffmpeg")
        if not tool:
            self.skipTest("ffmpeg is not installed")
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "a.wav").write_bytes(wav(tone()))
            for name in ("a.flac", "a.aif", "a.m4a"):
                run = subprocess.run([tool, "-v", "error", "-i", f"{folder}/a.wav", f"{folder}/{name}"], capture_output=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                raw, done = sounds.convert(Path(folder, name).read_bytes(), name, "effect")
                self.assertAlmostEqual(sounds.facts(raw, len(raw))["seconds"], .5, delta=.1)
                self.assertRegex(done, "^(FLAC|AIFF|M4A) to 16 bit WAV with ffmpeg, 24000 Hz$")

    def test_what_a_file_says_about_its_maker(self):
        def frame(name, body):
            return name + len(body).to_bytes(4, "big") + b"\0\0" + body

        def words(*rows):
            rows = [r.encode() for r in rows]
            return b"\5\0\0\0maker" + len(rows).to_bytes(4, "little") + b"".join(len(r).to_bytes(4, "little") + r for r in rows)
        want = "Bell. By Mira K\u00f6nig. (c) 2026 Mira. CC BY 4.0"
        body = (frame(b"TIT2", b"\0Bell") + frame(b"TPE1", b"\1" + "Mira K\u00f6nig".encode("utf-16")) + frame(b"TCOP", b"\3(c) 2026 Mira\0") + frame(b"TXXX", b"\0LICENSE\0CC BY 4.0") + bytes(40))
        rows = ("TITLE=Bell", "artist=Mira K\u00f6nig", "COPYRIGHT=(c) 2026 Mira.", "License=CC BY 4.0", "comment=secret")
        info = b"INFO" + b"".join(k + (len(v)).to_bytes(4, "little") + v + bytes(len(v) & 1) for k, v in ((b"INAM", b"Bell\0"), (b"IART", "Mira K\u00f6nig".encode()), (b"ICOP", b"(c) 2026 Mira")))
        files = {"mp3": b"ID3\3\0\0" + bytes([0, 0, len(body) >> 7, len(body) & 127]) + body, "ogg": b"OggS" + bytes(60) + b"\3vorbis" + words(*rows), "opus": b"OggS" + bytes(60) + b"OpusTags" + words(*rows),
                 "flac": b"fLaC\0\0\0\42" + bytes(34) + b"\204" + len(words(*rows)).to_bytes(3, "big") + words(*rows)}
        for name, raw in files.items():
            self.assertEqual(sounds.words_of(raw), want, name)
        plain = wav(tone(.1))
        self.assertEqual(sounds.words_of(plain + b"LIST" + len(info).to_bytes(4, "little") + info), want.removesuffix(". CC BY 4.0"))
        self.assertEqual((sounds.words_of(plain), sounds.words_of(b""), sounds.words_of(b"OggS" + bytes(60) + b"\3vorbis" + words("title=Only a title"))), ("", "", ""))
        dice = random.Random(3)
        for raw in files.values():
            for _ in range(300):
                torn = bytearray(raw[:dice.randrange(4, len(raw))])
                for _ in range(3):
                    torn[dice.randrange(3, len(torn))] = dice.randrange(256)
                self.assertIsInstance(sounds.words_of(bytes(torn)), str)

    def test_ffmpeg_turns_the_rest_into_the_one_form(self):
        tool = shutil.which("ffmpeg")
        if not tool:
            self.skipTest("ffmpeg is not installed")

        def make(source, *how):
            run = subprocess.run([tool, "-v", "error", "-f", "wav", "-i", "pipe:0", *how, *([] if "-y" in how else ["pipe:1"])], input=source, capture_output=True)
            if run.returncode:
                self.skipTest(run.stderr.decode()[:100])
            return run.stdout
        source = wav(tone(1, 44100, 2), rate=44100, channels=2)
        mp3 = make(source, "-metadata", "title=private", "-f", "mp3")
        raw, done = sounds.convert(mp3, "a.mp3", "effect")
        found = sounds.facts(raw, len(raw))
        self.assertEqual((found["rate"], found["channels"], done.partition(". ")[0]), (44100, 2, "MP3 to 16 bit WAV with ffmpeg, 44100 Hz"))
        self.assertIn("This MP3 does not say how much silence", done)
        self.assertAlmostEqual(found["seconds"], 1, delta=0.06)
        self.assertGreater(max(array.array("h", raw[44:])), 12000)
        self.assertNotIn(b"private", raw)
        # A loop has no gap when the encoder says what it added. ffmpeg can add that to a file, but not to a pipe.
        self.assertFalse(sounds.gapless(sounds.without_tags(mp3)))
        with tempfile.TemporaryDirectory() as folder:
            for how in ((), ("-ar", "22050"), ("-ar", "24000", "-ac", "1"), ("-ac", "1"), ("-q:a", "4"), ("-write_xing", "0")):
                path = Path(folder, "a.mp3")
                make(source, *how, "-metadata", "title=private", "-y", "-f", "mp3", str(path))
                plain = sounds.without_tags(path.read_bytes())
                self.assertNotIn(b"private", plain)
                self.assertEqual(sounds.gapless(plain), "0" not in how, how)
            # A click stays on its sample, and the end is where it was.
            click = array.array("h", [0] * 44100)
            click[13671:13771] = array.array("h", [24000 if k // 6 % 2 else -24000 for k in range(100)])
            for ending, codec in (("mp3", "libmp3lame"), ("ogg", "libvorbis"), ("flac", "flac"), ("m4a", "aac")):
                path = Path(folder, "click." + ending)
                make(wav(click.tobytes(), rate=44100), "-c:a", codec, "-y", str(path))
                raw, done = sounds.convert(path.read_bytes(), path.name, "effect")
                heard = array.array("h", raw[44:])
                # The last block of an OGG file from ffmpeg can lack 128 samples, 3 ms.
                self.assertAlmostEqual(len(heard), 44100, delta=128 if ending == "ogg" else 0, msg=ending)
                self.assertAlmostEqual(next(k for k, v in enumerate(heard) if abs(v) > 11000), 13671, delta=2, msg=ending)
                self.assertNotIn("does not say", done)
        self.assertFalse(sounds.gapless(plain[:150]))
        self.assertFalse(sounds.gapless(b""))
        # A rate or a number of channels that the players do not take.
        raw, _ = sounds.convert(make(source, "-ar", "96000", "-ac", "6", "-f", "wav"), "a.wav", "effect")
        self.assertEqual([sounds.facts(raw, len(raw))[k] for k in ("rate", "channels")], [48000, 2])
        raw, _ = sounds.convert(make(source, "-ar", "12000", "-ac", "1", "-f", "mp3"), "a.mp3", "effect")
        self.assertEqual([sounds.facts(raw, len(raw))[k] for k in ("rate", "channels")], [16000, 1])
        long = make(wav(bytes(2 * 8000 * 40), rate=8000), "-f", "mp3")
        with self.assertRaisesRegex(ValueError, "effect has at most 30 s"):
            sounds.convert(long, "a.mp3", "effect")
        with self.assertRaisesRegex(ValueError, "ffmpeg could not read this MP3 file"):
            sounds.convert(b"ID3" + bytes(400), "a.mp3", "effect")


@unittest.skipUnless(TOOL.is_file(), "Build bin/sound")
class MeasureTests(unittest.TestCase):
    def test_audition_pipe_rejects_bad_input_without_a_partial_result(self):
        raw = wav(tone(0.1))
        for level, data in (("source", raw[:-1]), ("0", b"RIFF"), ("source", bytes(576045)), ("101", raw), ("-1", raw)):
            result = subprocess.run([TOOL, "--listen", level], input=data, capture_output=True, timeout=10)
            self.assertEqual((result.returncode, result.stdout), (2, b""))

    def measure(self, raw, *kind):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.wav"
            path.write_bytes(raw)
            return subprocess.run([TOOL, path, *kind], capture_output=True, text=True, timeout=60)

    def test_both_languages_agree_on_the_one_form(self):
        raw, _ = sounds.convert(wav(bytes(4800) + tone(0.5, 24000, 2) + bytes(9600), channels=2), "a.wav", "effect")
        seen = json.loads(self.measure(raw).stdout)
        self.assertEqual([seen[k] for k in ("seconds", "rate", "channels", "silence_start_ms", "silence_end_ms", "clipped", "loop_jump")],
                         [0.7, 24000, 2, 50, 100, 0, 0])
        self.assertAlmostEqual(seen["peak_db"], -6, delta=0.1)
        self.assertAlmostEqual(seen["loudness_db"], -9, delta=0.2)
        self.assertEqual((len(seen["waveform"]), seen["waveform"][0], seen["waveform"][20]), (60, 0, 50))
        # A loud recording is turned down, music further than a voice.
        self.assertLess(json.loads(self.measure(raw, "music").stdout)["volume"], seen["volume"])
        self.assertLess(seen["volume"], 100)
        for bad in (raw[:-1], raw + b"\0", raw[:44], b"RIFF", wav(tone(), before=b"LIST\0\0\0\0"), sounds.header(12000, 1, 2) + b"\0\0"):
            self.assertEqual((self.measure(bad).returncode, self.measure(bad).stdout), (2, ""))
            with self.assertRaises(ValueError):
                sounds.facts(bad, len(bad))
        self.assertEqual(self.measure(raw, "loud").returncode, 2)


class ListTests(unittest.TestCase):
    def test_the_shared_lists_get_the_answers_that_studio_gives_too(self):
        cases = json.loads((Path(__file__).resolve().parents[1] / "tests/sounds/lists.json").read_text(encoding="utf-8"))
        self.assertGreater(sum(c["answer"] == "good" for c in cases), 5)
        for case in cases:
            with self.subTest(case["case"]):
                try:
                    sounds.listing(case["manifest"])
                    answer = "good"
                except ValueError as error:
                    answer = str(error)
                self.assertEqual(answer, case["answer"])

    def test_the_list_is_read_strictly_and_says_what_is_wrong(self):
        self.assertEqual(sounds.listing({}), ([], {}))
        # A cue without a sound is silent and not an error of the file.
        good = {"sounds": [ROW, {**ROW, "id": 9, "original": "sounds/x_" + "b" * 16 + ".mp3"}], "cues": {"open": 3, "land": 0, "jump": 40}}
        self.assertEqual(sounds.listing(good), (good["sounds"], good["cues"]))
        for change, words in (({"id": 0}, "id must be 1 to 64"), ({"id": True}, "id must be"), ({"name": ""}, "name must"),
                              ({"name": "T\u00fcr"}, "name must"), ({"kind": "loud"}, "kind must be effect, voice, music"), ({"kind": []}, "kind must"),
                              ({"volume": 101}, "volume must"), ({"file": "sounds/../a.wav"}, "file must"), ({"file": "sounds/a.wav"}, "file must"),
                              ({"original": "/etc/passwd"}, "original must"), ({"loop": True}, "exactly id")):
            with self.assertRaisesRegex(ValueError, words):
                sounds.listing({"sounds": [{**ROW, **change}]})
        for doc, words in (({"sounds": []}, "leave the key out"), ({"sounds": {}}, "leave the key out"), ({"sounds": [ROW, ROW]}, "each id once"),
                           ({"sounds": [ROW, {**ROW, "id": 2}]}, "ascending"), ({"cues": {"spark": 3}}, "cues takes only"),
                           ({"cues": []}, "cues takes only"), ({"cues": {"open": -1}}, "Cue open needs"), ({"cues": {"open": 3.0}}, "Cue open needs")):
            with self.assertRaisesRegex(ValueError, words):
                sounds.listing(doc)

    def test_a_file_is_checked_for_its_content_form_and_length(self):
        raw, _ = sounds.convert(wav(tone()), "a.wav", "effect")
        path = sounds.path_for("Old door!", raw, "wav")
        self.assertEqual(path, f"sounds/old_door_{hashlib.sha256(raw).hexdigest()[:16]}.wav")
        self.assertRegex(sounds.path_for("\u6249", raw, "wav"), r"sounds/sound_[0-9a-f]{16}\.wav")
        self.assertLessEqual(len(sounds.path_for("x" * 90, raw, "wav")), 7 + 40 + 17 + 4)
        row = {**ROW, "file": path}
        self.assertEqual(sounds.verify(row, raw)["seconds"], 0.5)
        with self.assertRaisesRegex(ValueError, "Sound 3 .Old door.: the content of .* changed"):
            sounds.verify(row, raw[:-2] + b"\1\1")
        for bad in (raw[:44], wav(tone(), before=b"LIST\0\0\0\0"), sounds.header(12345, 1, 2) + b"\0\0", raw + b"\0"):
            with self.assertRaisesRegex(ValueError, "not a WAV file of a project"):
                sounds.verify({**row, "file": sounds.path_for("a", bad, "wav")}, bad)
        long = sounds.header(8000, 1, 16000 * 31) + bytes(16000 * 31)
        with self.assertRaisesRegex(ValueError, "effect has at most 30 s"):
            sounds.verify({**row, "file": sounds.path_for("a", long, "wav")}, long)

    def test_the_names_of_the_cues_are_those_of_the_contract(self):
        text = (Path(sounds.__file__).parents[1] / "PLAY.md").read_text(encoding="utf-8")
        codes = re.search(r"^Event codes: (.*?)\. The `id`", text, re.M)[1]
        names = re.findall(r"(?:^|, )[0-9]+ ([a-z_]+)", codes)
        self.assertEqual([n for n in names if n not in ("spark", "message") and not n.startswith("sound")], list(sounds.CUES))


if __name__ == "__main__":
    unittest.main()
