"""Sound files over MCP: import, list, cues, check and both exports. Needs bin/play."""
import base64
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parallax_mcp as bridge
import player
import project_mcp as project
import sound_tools
import sounds
import test_sounds
import web_export

SDK = Path(__file__).resolve().parents[1]
HAS_SOUND = unittest.skipUnless((SDK / "bin" / ("sound" + project.EXT)).is_file(), "Build bin/sound")


@unittest.skipUnless((SDK / "bin" / ("play" + project.EXT)).is_file(), "Build bin/play")
class SoundTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Path(folder.name) / "projects"
        self.library.mkdir()
        env = patch.dict(os.environ, {"PARALLAX_PROJECTS": str(self.library)})
        env.start()
        self.addCleanup(env.stop)
        self.server = bridge.Server()
        self.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        self.root = self.library / "Song"
        self.answer("create", template="game")
        self.assertNotIn("note", self.answer("check"))
        (self.root / "imports").mkdir(exist_ok=True)

    def request(self, name, **args):
        return self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": "project_" + name, "arguments": {"project": "Song", **args}}})["result"]

    def answer(self, name, **args):
        result = self.request(name, **args)
        self.assertFalse(result.get("isError"), result["content"][0].get("text", "")[:600])
        return result["structuredContent"]

    def refuse(self, name, **args):
        result = self.request(name, **args)
        self.assertTrue(result.get("isError"), str(result)[:300])
        return result["content"][0]["text"]

    def now(self):
        return self.answer("inspect")

    def sound(self, action, **args):
        return self.answer("sound", revision=self.now()["revision"], action=action, **args)

    def no_sound(self, action, **args):
        before = self.now()["revision"]
        said = self.refuse("sound", revision=before, action=action, **args)
        self.assertEqual(self.now()["revision"], before)
        return said

    def put(self, file, seconds=0.5, **form):
        raw = test_sounds.wav(test_sounds.tone(seconds, form.get("rate", 24000), form.get("channels", 1), level=form.pop("level", 0.5)), **form)
        (self.root / "imports" / file).write_bytes(raw)
        return raw

    def listen(self, **args):
        result = self.request("listen", **args)
        self.assertFalse(result.get("isError"), result["content"][0]["text"][:500])
        text, clip = result["content"]
        self.assertEqual(json.loads(text["text"]), result["structuredContent"])
        self.assertEqual((clip["type"], clip["mimeType"]), ("audio", "audio/wav"))
        raw = base64.b64decode(clip["data"], validate=True)
        info = result["structuredContent"]
        self.assertEqual((info["bytes"], info["sha256"]), (len(raw), hashlib.sha256(raw).hexdigest()))
        return info, raw

    @HAS_SOUND
    def test_make_plays_measured_effects_without_imports_and_preserves_replaced_audio(self):
        (self.root / "imports").rmdir()
        rev = self.now()["revision"]
        recipes = [dict(id=8, name="Counter", preset="coin", pitch=95, ms=271, seed=41),
                   dict(preset="wood"), dict(id=1, preset="splash")]
        preview = self.sound("make", sounds=recipes, dry_run=True)
        self.assertEqual(rev, self.now()["revision"])
        self.assertFalse((self.root / "sounds").exists())
        saved = self.sound("make", sounds=recipes)
        self.assertEqual(saved["sounds"], preview["sounds"])
        self.assertEqual([row["id"] for row in saved["sounds"]], [8, 2, 1])
        first, second, _ = saved["sounds"]
        self.assertEqual(first["recipe"], dict(preset="coin", pitch=95, ms=271, seed=41))
        self.assertEqual(second["recipe"], dict(preset="wood", pitch=100, ms=360, seed=1))
        self.assertEqual([first[k] for k in ("rate", "channels", "kind", "clipped")], [24000, 1, "effect", 0])
        self.assertFalse((self.root / "imports").exists())
        _, pcm = self.listen(revision=saved["revision"], id=8, mode="source")
        self.assertEqual(len(pcm), 44+271*48)
        self.assertEqual((self.root / first["file"]).read_bytes(), pcm)
        self.refuse("sound", revision=rev, action="make", sounds=recipes)
        replaced = self.sound("make", sounds=[dict(id=8, preset="switch")])
        self.assertEqual(replaced["sounds"][0]["name"], "Counter")
        self.assertNotEqual(replaced["sounds"][0]["file"], first["file"])
        self.answer("revert", revision=replaced["revision"], snapshot=replaced["snapshot"])
        self.assertEqual(self.listen(revision=self.now()["revision"], id=8, mode="source")[1], pcm)

    @HAS_SOUND
    def test_bad_effects_fail_before_generation_and_one_bad_render_cancels_a_batch(self):
        for bad in (dict(seed=0), dict(ms=59), dict(ms=1601), dict(pitch=161), dict(pitch=True),
                    dict(kind="music"), dict(file="sample.wav"), dict(preset="unknown")):
            self.no_sound("make", sounds=[dict(preset="coin"), {"preset": "glass", **bad}])
        self.no_sound("add", sounds=[dict(preset="coin", file="coin.wav", kind="effect")])
        run = subprocess.run
        def damaged(command, **kwargs):
            if command[1:3] == ["--effect", "splash"]:
                return subprocess.CompletedProcess(command, 0, stdout=b"partial")
            return run(command, **kwargs)
        with patch.object(sound_tools.subprocess, "run", damaged):
            message = self.no_sound("make", sounds=[dict(preset="switch"), dict(preset="splash")])
        self.assertIn("unchanged", message)
        self.assertFalse((self.root / "sounds").exists())

    @HAS_SOUND
    def test_stdio_delivers_audio_to_authors_workers_and_reviewers(self):
        # A short stereo knock with known silent margins and unequal channels.
        knock = struct.pack("<hhhhhhhh", 16000, -8000, 8000, -4000, -16000, 8000, -8000, 4000) * 20
        original = test_sounds.wav(bytes(800 * 4) + knock + bytes(400 * 4), rate=8000, channels=2)
        (self.root / "imports/knock.wav").write_bytes(original)
        made = self.sound("add", sounds=[{"id": 7, "file": "knock.wav", "kind": "effect", "volume": 50}])
        example = (SDK / "tools/MCP.md").read_text(encoding="utf-8").split("### Hear an imported sound", 1)[1]
        args = json.loads(example.split("```json\n", 1)[1].split("```", 1)[0])
        args["revision"] = made["revision"]
        before = self.answer("history")
        messages = [("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {}),
                    ("tools/call", {"name": "project_listen", "arguments": {**args, "id": 4}}),
                    ("tools/call", {"name": "project_listen", "arguments": args}), ("ping", {})]
        if os.getenv("PARALLAX_MCP_GL_TEST") == "1":
            messages.append(("tools/call", {"name": "project_preview", "arguments": {"project": "Song"}}))
        request = "".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": p}) + "\n"
                          for i, (m, p) in enumerate(messages))
        for worker, lead in (("0", "0"), ("1", "1"), ("0", "1")):
            process = subprocess.run([sys.executable, "-IB", SDK / "tools/parallax_mcp.py"], input=request, text=True,
                                     cwd=self.library, capture_output=True, timeout=45, check=True,
                                     env=dict(os.environ, PARALLAX_PROPOSALS_ONLY=worker, PARALLAX_REVIEW_LEAD=lead))
            self.assertEqual(process.stderr, "")
            rows = [json.loads(line) for line in process.stdout.splitlines()]
            self.assertEqual([r["id"] for r in rows], list(range(len(messages))))
            tools = {t["name"]: t for t in rows[1]["result"]["tools"]}
            self.assertTrue(tools["project_listen"]["annotations"]["readOnlyHint"])
            self.assertEqual("project_sound" in tools, worker == "0")
            self.assertEqual(tools["project_listen"]["inputSchema"]["required"], ["project", "revision", "id"])
            self.assertTrue(rows[2]["result"]["isError"])
            data = rows[3]["result"]
            self.assertNotIn(str(self.library), json.dumps(data))
            text, audio = data["content"]
            self.assertEqual((audio["type"], audio["mimeType"]), ("audio", "audio/wav"))
            info = data["structuredContent"]
            self.assertEqual(json.loads(text["text"]), info)
            self.assertEqual([info[k] for k in args], list(args.values()))
            self.assertEqual((info["source_frames"], info["start_frame"], info["frames"]), (1280, 600, 400))
            self.assertEqual((info["silent"], info["silence_start_ms"], info["silence_end_ms"]), (False, 25, 15))
            self.assertEqual((info["volume"], info["mode"], info["peak_db"]), (50, "player", -21.4))
            raw = base64.b64decode(audio["data"], validate=True)
            with wave.open(io.BytesIO(raw)) as wav:
                self.assertEqual(wav.getparams()[:4], (2, 2, 8000, 400))
                wav.setpos(200)
                self.assertEqual(struct.unpack("<hh", wav.readframes(1)), (2800, -1400))
            self.assertEqual(rows[4]["result"], {})
            if len(rows) > 5:
                image = rows[5]["result"]["content"][1]
                self.assertEqual((image["type"], image["mimeType"]), ("image", "image/png"))
                self.assertTrue(base64.b64decode(image["data"], validate=True).startswith(bridge.PNG))
        self.assertEqual(self.answer("history"), before)

    @HAS_SOUND
    def test_listen_preserves_source_frames_and_distinguishes_a_muted_effect(self):
        raw = self.put("tick.wav", rate=11025)
        made = self.sound("add", sounds=[{"file": "tick.wav", "kind": "effect", "volume": 0}])
        args = {"id": 1, "revision": made["revision"]}
        silent, muted = self.listen(**args)
        self.assertTrue(silent["silent"])
        self.assertIsNone(silent["peak_db"])
        self.assertEqual(muted[44:], bytes(len(raw) - 44))
        one, a = self.listen(**args, mode="source", duration_ms=123)
        two, b = self.listen(**args, mode="source", start_ms=123)
        self.assertEqual(one["frames"], two["start_frame"])
        self.assertEqual(a[44:] + b[44:], raw[44:])
        self.assertEqual(two["source_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertLess(two["duration_ms"], 400)
        self.assertFalse(two["silent"])
        self.assertEqual(self.now()["revision"], args["revision"])

    @HAS_SOUND
    def test_listen_is_bounded_and_rechecks_the_revision(self):
        pcm = bytes(48000 * 4 * 3 + 4)
        (self.root / "imports/hush.wav").write_bytes(test_sounds.wav(pcm, rate=48000, channels=2))
        made = self.sound("add", sounds=[{"file": "hush.wav", "kind": "effect"}])
        args = {"id": 1, "revision": made["revision"]}
        info, raw = self.listen(**args, duration_ms=3000)
        self.assertEqual((len(raw), info["frames"]), (576044, 144000))
        self.assertEqual(self.listen(**args)[0]["duration_ms"], 2000)
        self.assertEqual(self.listen(**args, start_ms=3000)[0]["frames"], 1)
        for bad in ({"duration_ms": 3001}, {"duration_ms": 0}, {"start_ms": 3001}, {"start_ms": -1}, {"id": True},
                    {"file": "hush.wav"}, {"mode": "mix"}, {"start_ms": 0.2}, {"id": 65}):
            self.refuse("listen", **{**args, **bad})
        self.assertIn("revision", self.refuse("listen", id=1))
        self.assertIn("Stale revision", self.refuse("listen", id=1, revision="0" * 64))
        real = sounds.audition

        def concurrent_edit(*call):
            self.sound("change", sounds=[{"id": 1, "volume": 8}])
            return real(*call)

        with patch.object(sounds, "audition", concurrent_edit):
            stale = self.request("listen", **args)
        self.assertEqual(stale["structuredContent"], {"error": "stale_revision", "revision": self.now()["revision"]})
        self.assertEqual(len(stale["content"]), 1)

        def file_changed(*call):
            result = real(*call)
            path = self.root / made["sounds"][0]["file"]
            path.write_bytes(b"interrupted")
            return result

        with patch.object(sounds, "audition", file_changed):
            self.assertIn("changed while listening", self.refuse("listen", id=1, revision=self.now()["revision"]))

    def test_listen_refuses_missing_linked_and_damaged_imports_before_decoding(self):
        original = self.put("tick.wav")
        made = self.sound("add", sounds=[{"file": "tick.wav", "kind": "effect"}])
        args = {"id": 1, "revision": made["revision"], "duration_ms": 1}
        path = self.root / made["sounds"][0]["file"]
        with patch.object(sounds, "audition", side_effect=AssertionError("must not decode")) as decoder:
            path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            self.assertIn("changed", self.refuse("listen", **args))  # Damage beyond the requested clip.
            path.write_bytes(b"bad!" + original[4:])
            self.assertIn("WAV", self.refuse("listen", **args))
            with path.open("wb") as file:
                file.truncate(44 + 30 * 48000 * 4 + 1)
            self.assertIn("The most is", self.refuse("listen", **args))
            path.unlink()
            self.assertIn("sound 1", self.refuse("listen", **args))
            for make, words in ((os.link, "hard link"), (os.symlink, "not a regular file")):
                make(self.root / "imports/tick.wav", path)
                self.assertIn(words, self.refuse("listen", **args))
                path.unlink()
            os.mkfifo(path)
            self.assertIn("not a regular file", self.refuse("listen", **args))
            path.unlink()
            path.write_bytes(original)
            path.parent.rename(self.root / "saved")
            path.parent.symlink_to(self.root / "saved")
            self.assertIn("links", self.refuse("listen", **args))
            path.parent.unlink()
            (self.root / "saved").rename(path.parent)
            decoder.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Rebuild bin/sound"):
            project.listen(self.library, self.root, args)
        self.assertEqual(self.now()["revision"], made["revision"])

    def game(self, soundtrack=0, *rules):
        """Set the music of the scene and put these rules in place of all others, through the real tools."""
        self.answer("patch", revision=self.now()["revision"], operations=[
            {"op": "rules_clear"}, {"op": "game", "soundtrack": soundtrack},
            *({"op": "rule", "index": i, "event": "start", **rule} for i, rule in enumerate(rules))])

    def test_files_come_in_get_a_number_and_are_measured(self):
        raw = self.put("Old Door.wav", before=b"LIST\x04\0\0\0priv")
        self.put("wind_2.wav", 40)
        done = self.sound("add", sounds=[{"file": "Old Door.wav", "kind": "effect", "sha256": hashlib.sha256(raw).hexdigest()},
                                         {"file": "wind_2.wav", "kind": "music", "name": "Wind", "volume": 25}])
        door, wind = done["sounds"]
        self.assertEqual((door["id"], door["name"], door["seconds"], wind["id"], wind["name"], wind["volume"]), (1, "Old Door", 0.5, 2, "Wind", 25))
        self.assertRegex(door["file"], r"^sounds/old_door_[0-9a-f]{16}\.wav$")
        self.assertNotIn("original", door)  # Only its tags went.
        self.assertNotIn(b"priv", (self.root / door["file"]).read_bytes())
        if (SDK / "bin/sound").is_file():
            self.assertAlmostEqual(door["loudness_db"], -9, delta=0.3)
            self.assertAlmostEqual(door["volume"], 51, delta=2)  # -9 dB down to -24, after the 0.35 of the players.
        self.assertEqual(done["list"], [f"1 Old Door, effect, volume {door['volume']}", "2 Wind, music, volume 25"])
        listed = self.now()["sounds"]
        self.assertEqual([set(row) for row in listed], [sounds.FIELDS] * 2)
        checked = self.answer("check")
        self.assertTrue(checked["ok"])
        self.assertNotIn("note", checked)
        self.assertNotIn("note", done)
        # Another file under the same id keeps the name and the volume that somebody chose.
        self.put("storm.wav", 50, level=0.2)
        new = self.sound("add", sounds=[{"id": 2, "file": "storm.wav", "kind": "music"}])["sounds"][0]
        self.assertEqual((new["id"], new["name"], new["volume"]), (2, "Wind", 25))
        self.assertNotEqual(new["file"], wind["file"])
        self.assertTrue((self.root / wind["file"]).is_file())
        back = self.answer("revert", revision=self.now()["revision"], snapshot=self.answer("history")["snapshots"][0])
        self.assertEqual([[a["file"], b["file"]] for a, b in back["changes"]["sounds"]], [[new["file"], wind["file"]]])
        self.assertEqual(self.now()["sounds"], listed)
        # The whole list can go and come back, but not without its files.
        kept = self.sound("remove", sounds=[{"id": 1}])["snapshot"]
        (self.root / door["file"]).rename(self.root / "door")
        self.assertIn("which is no longer in the project", self.refuse("revert", revision=self.now()["revision"], snapshot=kept))
        (self.root / "door").rename(self.root / door["file"])
        self.answer("revert", revision=self.now()["revision"], snapshot=kept)
        self.assertEqual(self.now()["sounds"], listed)

    def test_a_converted_file_keeps_its_untouched_original(self):
        raw = test_sounds.wav(bytes(range(1, 250)) * 90, bits=24)
        (self.root / "imports/deep.wav").write_bytes(raw)
        done = self.sound("add", sounds=[{"file": "deep.wav", "kind": "effect"}])["sounds"][0]
        self.assertEqual(done["converted"], "24 bit to 16 bit")
        self.assertEqual((self.root / done["original"]).read_bytes(), raw)
        self.assertEqual(done["original"][-20:-4], hashlib.sha256(raw).hexdigest()[:16])
        # The same file again is no new file.
        before = sorted((self.root / "sounds").iterdir())
        self.sound("add", sounds=[{"file": "deep.wav", "kind": "effect", "name": "Twice"}])
        self.assertEqual(sorted((self.root / "sounds").iterdir()), before)

    def test_studio_brings_in_a_file_from_anywhere_with_one_line_of_json(self):
        def run(*args, code=0):
            done = subprocess.run([sys.executable, "-I", "-B", SDK / "tools/sound_tools.py", self.root, *args], capture_output=True, text=True, timeout=60)
            self.assertEqual((done.returncode, done.stderr, done.stdout.count("\n")), (code, "", 1), done.stdout)
            said = json.loads(done.stdout)
            self.assertEqual(said["ok"], not code)
            self.assertTrue(said["message"].isascii() and 5 < len(said["message"]) < 200, said)
            return said
        with tempfile.TemporaryDirectory() as folder:
            tune = Path(folder, "Sch\u00f6ne Nacht; rm -rf.WAV")
            tune.write_bytes(test_sounds.wav(test_sounds.tone(40)))
            # The folder of the project gets nothing but the sound, and the engine reads the list.
            before = {p.name for p in self.root.iterdir()}
            said = run(tune, "--kind", "music", "--name", "Night")
            self.assertEqual((said["id"], said["kind"], said["seconds"]), (1, "music", 40))
            self.assertEqual({p.name for p in self.root.iterdir()} - before, {"sounds", ".mcp-history"} - before)
            self.assertEqual(self.now()["sounds"], [{k: said[k] for k in ("id", "file", "kind", "volume")} | {"name": "Night"}])
            self.assertTrue(self.answer("check")["ok"])
            # A name nobody typed is made from the file, and stays plain.
            self.assertEqual(run(tune, "--kind", "music")["message"][:12], "sound is sou")
            # A new file for a sound keeps what somebody chose, and undo brings the old one back.
            deep = Path(folder, "deep.wav")
            deep.write_bytes(test_sounds.wav(bytes(range(1, 250)) * 90, bits=24))
            self.assertEqual(run(deep, "--id", "1")["message"][:16], "Night is sound 1")
            row = self.now()["sounds"][0]
            self.assertEqual((row["name"], row["kind"], row["volume"], "original" in row), ("Night", "music", said["volume"], True))
            self.answer("revert", revision=self.now()["revision"], snapshot=self.answer("history")["snapshots"][0])
            self.assertEqual(self.now()["sounds"][0]["file"], said["file"])
            now = self.now()["revision"], sorted((self.root / "sounds").iterdir())
            words = Path(folder, "words.wav")
            words.write_text("no sound")
            for args, answer in (((tune,), "Choose effect"), ((tune, "--kind", "effect"), "30 s"), ((words, "--kind", "voice"), "words.wav"),
                                 ((Path(folder), "--kind", "voice"), "not a file"), ((Path(folder, "no.mp3"), "--kind", "voice"), "not there"),
                                 ((tune, "--id", "9"), "no sound 9"), ((tune, "--kind", "music", "--name", "\u00fc" * 300), "plain letters"),
                                 ((Path(__file__), "--kind", "voice"), "WAV, MP3, OGG, FLAC, AIFF or M4A")):
                self.assertIn(answer, run(*args, code=1)["message"])
            (self.root / "sounds").chmod(0o500)
            other = Path(folder, "other.wav")
            other.write_bytes(test_sounds.wav(test_sounds.tone(1)))
            try:
                self.assertIn("space on the disk", run(other, "--kind", "effect", code=1)["message"])
            finally:
                (self.root / "sounds").chmod(0o700)
            self.assertEqual((self.now()["revision"], sorted((self.root / "sounds").iterdir())), now)

    def test_a_replay_says_which_sounds_the_rules_played(self):
        self.put("door.wav")
        self.put("wind.wav", 40)
        self.sound("add", sounds=[{"file": "door.wav", "kind": "effect", "name": "Old door"}, {"file": "wind.wav", "kind": "music"}])
        thing = self.answer("query", role="pickup")["matches"][0]
        self.game(0, {"action": "play", "value": 1, "object": thing["id"]}, {"action": "loop", "value": 1, "object": thing["id"]},
                  {"action": "play", "value": 5}, {"action": "music", "value": 2},
                  {"event": "time", "count": 5, "action": "stop", "value": 0}, {"event": "time", "count": 10, "action": "music", "value": -1})
        run = {"plan": {"steps": [{"ticks": 240}]}, "include_image": False}
        said = self.answer("replay", **run)
        where = f"{thing.get('name') or 'pickup'} ({thing['id']})"
        self.assertEqual([(r["at"], r["what"], r["sound"], r.get("from")) for r in said["heard"]],
                         [(0, "play", "1 Old door", None), (0, "play", "5, not in the list, so silent", None), (0, "music", "2 wind", None),
                          (0, "loop", "1 Old door", where), (0.5, "stop", "every loop", None), (0.5, "loop_end", "1 Old door", where),
                          (1, "music", "silence", None)])
        self.assertAlmostEqual(said["heard"][0]["x"], thing["x"], delta=0.06)
        self.assertNotIn("heard_more", said)
        self.game(0, *[{"action": "play", "value": 1}] * 20)
        said = self.answer("replay", **run)
        self.assertEqual((len(said["heard"]), said["heard_more"]), (16, 4))
        self.game()
        self.assertNotIn("heard", self.answer("replay", **run))

    def test_a_dry_run_and_a_refusal_leave_nothing_behind(self):
        self.put("a.wav")
        plan = self.sound("add", sounds=[{"file": "a.wav", "kind": "effect"}], dry_run=True)
        self.assertEqual((plan["dry_run"], len(plan["list"])), (True, 1))
        self.assertFalse((self.root / "sounds").exists())
        for sound, words in (({"file": "b.wav", "kind": "effect"}, "There is no file b.wav in the imports folder of Song"),
                             ({"file": "a.wav"}, "add needs file and kind"), ({"file": "a.wav", "kind": "effect", "sha256": "0" * 64}, "changed since"),
                             ({"file": "../a.wav", "kind": "effect"}, "file"), ({"file": "a.wav", "kind": "loud"}, "kind")):
            self.assertIn(words, self.no_sound("add", sounds=[sound]))
        self.assertIn("Name each sound once", self.no_sound("add", sounds=[{"id": 4, "file": "a.wav", "kind": "effect"}] * 2))
        self.assertIn("the other actions take sounds", self.no_sound("add", cues=[{"cue": "open", "id": 1}]))
        self.assertIn("This project has none yet", self.no_sound("remove", sounds=[{"id": 3}]))
        self.assertFalse((self.root / "sounds").exists())
        with patch.object(sounds, "PROJECT_LIMIT", 30000):
            self.put("big.wav", 1)
            self.assertIn("The largest are 1 big (0 MiB)", self.no_sound("add", sounds=[{"file": "big.wav", "kind": "effect"}]))
        with patch.object(project.os, "replace", side_effect=OSError("full")):  # The power goes at the last step.
            self.refuse("sound", revision=self.now()["revision"], action="add", sounds=[{"file": "a.wav", "kind": "effect"}])
        self.assertEqual(list(self.root.glob("sounds/*")), [])

    def test_names_volumes_kinds_and_cues_change_and_used_sounds_stay(self):
        self.put("a.wav")
        self.put("long.wav", 31)
        self.sound("add", sounds=[{"file": "a.wav", "kind": "effect"}, {"file": "long.wav", "kind": "voice"}])
        done = self.sound("change", sounds=[{"id": 1, "name": "Hinge", "volume": 7}])
        self.assertEqual(done["list"][0], "1 Hinge, effect, volume 7")
        self.assertIn("effect has at most 30 s", self.no_sound("change", sounds=[{"id": 2, "kind": "effect"}]))
        self.assertIn("No change", self.no_sound("change", sounds=[{"id": 1, "volume": 7}]))
        done = self.sound("cues", cues=[{"cue": "open", "id": 1}, {"cue": "land", "id": 0}])
        self.assertEqual(done["cues"], {"open": 1, "land": 0})
        self.assertIn("There is no sound 9 for the cue jump", self.no_sound("cues", cues=[{"cue": "jump", "id": 9}]))
        self.sound("change", sounds=[{"id": 2, "kind": "music"}])
        self.assertIn("sound 2 is music", self.no_sound("cues", cues=[{"cue": "jump", "id": 2}]))
        self.assertIn("still named by cue open", self.no_sound("remove", sounds=[{"id": 1}]))
        self.assertEqual(self.sound("cues", cues=[{"cue": "open"}])["cues"], {"land": 0})
        file = self.now()["sounds"][0]["file"]
        self.sound("remove", sounds=[{"id": 1}, {"id": 2}])
        self.assertNotIn("sounds", self.now())
        self.assertTrue((self.root / file).is_file())
        self.sound("cues", cues=[{"cue": "land"}])
        self.assertNotIn(b"cues", (self.root / "parallax.json").read_bytes())

    def test_check_finds_damaged_files_and_numbers_without_a_sound(self):
        self.put("a.wav")
        self.put("tune.wav", 2)
        self.sound("add", sounds=[{"file": "a.wav", "kind": "effect"}, {"file": "tune.wav", "kind": "music"}])
        self.sound("cues", cues=[{"cue": "open", "id": 1}])
        self.assertEqual(self.answer("check")["warnings"], [])
        self.game(1, {"action": "play", "value": 1}, {"action": "play", "value": 2}, {"action": "loop", "value": 9},
                  {"action": "music", "value": 2}, {"action": "music", "value": -1}, {"action": "stop", "value": 50})
        found = [w for w in self.answer("check")["warnings"] if w["code"] != "music_mono"]
        self.assertEqual([(w["code"], w["message"].split(" needs")[0].split(" names")[0]) for w in found],
                         [("sound_kind", "The setting soundtrack"), ("sound_kind", "Rule 1"), ("no_sound", "Rule 2")])
        self.assertIn("rule 3", self.no_sound("remove", sounds=[{"id": 2}]))
        self.assertEqual(sound_tools.users(project.Project(self.root)), {1: ["cue open", "the setting soundtrack", "rule 0"], 2: ["rule 1", "rule 3"], 9: ["rule 2"],
                                                      50: ["rule 5"]})
        file = self.root / self.now()["sounds"][0]["file"]
        data = file.read_bytes()
        file.write_bytes(data[:-2] + b"\7\7")
        found = self.answer("check")
        self.assertEqual((found["ok"], found["issues"][0]["code"]), (False, "sound_file"))
        self.assertIn("Import it again", found["issues"][0]["message"])
        file.unlink()
        self.assertIn("is missing in this project. Import the sound again", self.answer("check")["issues"][0]["message"])
        self.sound("add", sounds=[{"id": 1, "file": "a.wav", "kind": "effect", "name": "Back"}])
        self.assertTrue(self.answer("check")["ok"])

    def test_what_somebody_says_is_a_use_of_its_sound(self):
        self.put("line.wav")
        self.put("tune.wav", 2)
        self.sound("add", sounds=[{"file": "line.wav", "kind": "voice"}, {"file": "tune.wav", "kind": "music"}])
        at = next(ident for ident, c in project.Project(self.root).scene.game.components.items() if c["role"] == "player")
        says = lambda index, ident: dict(op="acting", index=index, who=at, does="say", sound=ident)
        self.answer("patch", revision=self.now()["revision"], operations=[
            dict(op="text", index=6, value="@acting 2"), says(0, 1), says(1, 2), says(2, 9)])
        raw = (self.root / "scene.pxs").read_bytes()
        self.assertEqual(list(sounds.named(raw)), [(1, "acting 0", "say"), (2, "acting 1", "say"), (9, "acting 2", "say")])
        self.assertEqual([row["id"] for row in sounds.shipped(json.loads((self.root / "parallax.json").read_text()), [raw])[0]], [1, 2])
        found = [w for w in self.answer("check")["warnings"] if w["code"] != "music_mono"]
        self.assertEqual([(w["code"], w["message"].split(" needs")[0].split(" names")[0]) for w in found], [("sound_kind", "Acting 1"), ("no_sound", "Acting 2")])
        self.assertIn("still named by acting 0", self.no_sound("remove", sounds=[{"id": 1}]))
        # A line counts in the cost of an export, and nobody takes its row for a rule.
        current = project.Project(self.root)
        payload, _ = project.game_module().pack(SDK, current, self.library)
        report = web_export.build_game(SDK, current, payload, self.library / "index.html", "html")
        self.assertIn([dict(action="say", level=1, acting=0)], [row["examples"] for row in report["largest_sounds"]])

    @HAS_SOUND
    def test_check_warns_about_what_a_player_would_hear_as_wrong(self):
        self.put("tune.wav", 2, channels=2)
        self.put("talk.wav", 2)
        self.put("quiet.wav", 1, level=0)
        self.put("crash.wav", 1, level=3)
        self.sound("add", sounds=[{"file": "tune.wav", "kind": "music"}, {"file": "talk.wav", "kind": "voice"},
                                  {"file": "quiet.wav", "kind": "effect"}, {"file": "crash.wav", "kind": "effect"}])
        self.game(1, *({"action": "play", "value": n} for n in (2, 3, 4)))

        def warned():
            return {w["code"]: (w["sound"], w["message"]) for w in self.answer("check")["warnings"]}
        found = warned()
        self.assertEqual({code: ident for code, (ident, _) in found.items()}, {"sound_silent": 3, "sound_clipped": 4})
        self.sound("change", sounds=[{"id": 1, "volume": 100}, {"id": 2, "volume": 20}])
        found = warned()
        self.assertEqual((found["sound_loud"][0], found["voice_covered"][0]), (1, 2))
        self.assertIn("under music 1 tune", found["voice_covered"][1])
        self.answer("patch", revision=self.now()["revision"], operations=[{"op": "room", "duck": 0}])
        self.assertNotIn("voice_covered", warned())
        # A game that does not use a sound hears nothing wrong.
        self.game()
        self.assertEqual(warned(), {})
        self.put("one.wav", 2)
        self.sound("add", sounds=[{"file": "one.wav", "kind": "music"}])
        self.game(5)
        self.assertEqual(list(warned()), ["music_mono"])

    def test_an_export_ships_what_the_game_can_play_and_no_original(self):
        self.put("a.wav")
        self.put("b.wav", 0.4)
        (self.root / "imports/deep.wav").write_bytes(test_sounds.wav(bytes(range(1, 250)) * 90, bits=24))
        self.sound("add", sounds=[{"file": "a.wav", "kind": "effect"}, {"file": "b.wav", "kind": "effect"}, {"file": "deep.wav", "kind": "voice"}])
        self.sound("cues", cues=[{"cue": "open", "id": 3}, {"cue": "land", "id": 0}])
        listed = self.now()["sounds"]
        with contextlib.ExitStack() as files, contextlib.redirect_stderr(io.StringIO()):
            stage, *_ = player.stage_project(self.root, self.root / "builds" / "one", files)
            doc = json.loads((stage / "project/parallax.json").read_text())
            self.assertEqual(doc["sounds"], [{k: v for k, v in listed[2].items() if k != "original"}])
            self.assertEqual(doc["cues"], {"open": 3, "land": 0})
            self.assertEqual([p.name for p in (stage / "project/sounds").iterdir()], [Path(listed[2]["file"]).name])
        # The rules of a level count too, and a damaged file stops the export.
        doc = json.loads((self.root / "parallax.json").read_text())
        self.game(2, {"action": "play", "value": 1}, {"action": "stop", "value": 3})
        rows, cues = sounds.shipped(doc, [(self.root / "scene.pxs").read_bytes()])
        self.assertEqual(([row["id"] for row in rows], cues), ([1, 2, 3], {"open": 3, "land": 0}))
        self.game(0, {"action": "stop", "value": 3})
        self.assertEqual(sounds.shipped({k: v for k, v in doc.items() if k != "cues"}, [(self.root / "scene.pxs").read_bytes()]), ([], {}))
        file = self.root / listed[2]["file"]
        file.write_bytes(file.read_bytes()[:-2] + b"\7\7")
        with contextlib.ExitStack() as files, self.assertRaisesRegex(ValueError, "changed. Import it again"):
            player.stage_project(self.root, self.root / "builds" / "two", files)

    def test_export_cost_counts_physical_audio_and_follows_stable_rule_ids(self):
        for name in ("door.wav", "lock.wav", "unused.wav"):
            self.put(name)
        self.sound("add", sounds=[{"file": name, "kind": "effect"}
                                  for name in ("door.wav", "lock.wav", "unused.wav")])
        self.sound("cues", cues=[dict(cue="open", id=2)])
        self.game(0, dict(action="play", value=2))
        self.game(0, dict(action="play", value=1), dict(action="stop", value=2))
        first = self.now()["game"]["rules"][0]["rule_id"]
        self.assertGreater(first, 1)
        current = project.Project(self.root)
        clip = (self.root / current.sounds[0]["file"]).read_bytes()
        payload, _ = project.game_module().pack(SDK, current, self.library)
        for kind in ("folder", "html"):
            built = self.library / kind
            built.mkdir()
            report = web_export.build_game(SDK, current, payload, built / "index.html", kind)
            self.assertEqual(report["sound_count"], 2)
            one, two = report["largest_sounds"]
            self.assertEqual(one["examples"], [dict(action="play", level=1, rule_id=first)])
            self.assertEqual(two["examples"], [dict(cue="open")])
            self.assertEqual(one["bytes"], len(clip))
            if kind == "folder":
                files = list(built.rglob("*.wav"))
                self.assertEqual(len(files), 1)
                self.assertEqual(files[0].stat().st_size, report["sound_bytes"])
                self.assertEqual(two["shared_with"], 1)
            else:
                uri = web_export.encode("audio/wav", clip)
                self.assertEqual((built / "index.html").read_text().count(uri), 2)
                self.assertEqual(report["sound_bytes"], 2 * len(uri))
                self.assertNotIn("shared_with", two)

    def test_the_browser_gets_an_mp3_only_for_voices_and_shorter_music(self):
        tag = b"ID3\x04\0\0\0\0\x02\0" + b"private words".ljust(256, b"\0")
        frame = b"\xff\xfb\x90\x64" + bytes(32) + b"Info\0\0\0\0" + b"LAME3.100" + bytes(12) + b"\x24\x05\x55" + bytes(400)
        end = b"TAG" + b"private".ljust(125, b"\0")
        ape = b"APETAGEX" + bytes(4) + (32 + 9).to_bytes(4, "little") + bytes(16)
        self.assertEqual(sounds.without_tags(tag + frame + b"secret 12" + ape + end), frame)
        self.assertEqual(sounds.without_tags(frame), frame)
        self.assertIsNone(sounds.without_tags(tag))
        self.assertIsNone(sounds.without_tags(b"ID3"))
        packed = tag + frame + end
        name = f"sounds/x_{hashlib.sha256(packed).hexdigest()[:16]}.mp3"
        (self.root / "sounds").mkdir()
        (self.root / name).write_bytes(packed)
        rows, limit = [], web_export.MP3_SECONDS
        for ident, kind, seconds in ((1, "voice", 3), (2, "effect", 3), (3, "music", limit), (4, "music", limit + 1)):
            raw = sounds.header(8000, 1, 16000 * seconds) + bytes([ident]) * (16000 * seconds)
            file = sounds.path_for(kind, raw, "wav")
            (self.root / file).write_bytes(raw)
            rows.append({"id": ident, "name": kind, "file": file, "kind": kind, "volume": 50, "original": name})
        doc = json.loads((self.root / "parallax.json").read_text())
        (self.root / "parallax.json").write_text(json.dumps({**doc, "sounds": rows, "cues": {"open": 1, "jump": 2}}))
        self.game(3, {"action": "music", "value": 4})
        current = project.Project(self.root)
        found, cues = web_export.music_and_voices(current)
        self.assertEqual([(r["id"], mime, seconds) for r, mime, _, seconds in found],
                         [(1, "audio/mpeg", 3), (2, "audio/wav", 3), (3, "audio/mpeg", limit), (4, "audio/wav", limit + 1)])
        self.assertEqual((found[0][2], cues), (frame, {"open": 1, "jump": 2}))
        # Pictures need no sound: the private copy of a replay has the list, but not the files.
        copy = self.library / "copy"
        current.stage(copy)
        self.assertFalse((copy / "sounds").exists())
        built = self.library / "page"
        built.mkdir()
        (built / "game.bin").write_bytes(b"1")
        web_export.build_game(SDK, project.Project(copy), built / "game.bin", built / "index.html", "folder", {"seed": 1, "steps": []})
        self.assertNotIn(b'"sounds"', b"".join(p.read_bytes() for p in built.rglob("*.json")))
        # A deleted or changed original is no loss.
        (self.root / name).write_bytes(packed + b"1")
        self.assertEqual({mime for _, mime, _, _ in web_export.music_and_voices(current)[0]}, {"audio/wav"})
        (self.root / name).unlink()
        self.assertEqual({mime for _, mime, _, _ in web_export.music_and_voices(current)[0]}, {"audio/wav"})


if __name__ == "__main__":
    unittest.main()
