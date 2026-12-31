#!/usr/bin/env python3
"""Making models with a generator on this machine, tried with small stand-ins that keep to the documented contract."""
import json
import math
import os
from pathlib import Path
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zlib

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import generate
import parallax_mcp
import project_mcp

BOAT = TOOLS.parent / "models/rowboat.glb"
GL = os.environ.get("PARALLAX_MCP_GL_TEST") == "1"
# Copies a finished model to {out}, after it did what the test wants to see.
STAND_IN = """import os, subprocess, sys, time
from pathlib import Path
source, out, act = sys.argv[1:4]
"""


def png():
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\0" * 18)) + chunk(b"IEND", b""))


def alive(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


@unittest.skipUnless((TOOLS.parent / "bin/character").is_file(), "Build bin/character first")
class GenerateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.library = self.tmp / "library"
        self.library.mkdir()
        self.file, self.go = self.tmp / "generators.json", self.tmp / "go"
        self.enterContext(patch.dict(os.environ, PARALLAX_PROJECTS=str(self.library), PARALLAX_AI=str(self.tmp / "ai"),
                                     PARALLAX_GENERATORS=str(self.file), TMPDIR=str(self.tmp)))
        # The lock lies there, and somebody may run these tests twice at the same time.
        self.enterContext(patch.object(tempfile, "tempdir", str(self.tmp)))
        self.enterContext(patch.object(project_mcp, "render", lambda *a, **k: b"picture"))
        self.addCleanup(lambda: [generate.forget(token) for token in list(generate.JOBS)])
        self.server = parallax_mcp.Server()
        self.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        self.revision = self.call("project_create", template="blank")["revision"]
        (self.library / "Bay/imports").mkdir()
        (self.library / "Bay/imports/chair.png").write_bytes(png())

    def call(self, tool, fails=False, /, **args):
        reply = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                    "params": {"name": tool, "arguments": {"project": "Bay", **args}}})["result"]
        self.assertEqual(reply.get("isError", False), fails, reply["content"][0])
        return reply["content"][0]["text"] if fails else reply["structuredContent"]

    def make(self, fails=False, **args):
        return self.call("project_generate", fails, **args)

    def install(self, act="", name="mine", hole="{picture}", **more):
        """A stand-in: act is Python that runs before the model is written."""
        script = self.tmp / f"{name}.py"
        script.write_text(STAND_IN + act + f"\nPath(out).write_bytes(Path({str(BOAT)!r}).read_bytes())\n")
        known = json.loads(self.file.read_text()) if self.file.exists() else {}
        known[name] = {"command": [sys.executable, "-I", "-B", str(script), hole, "{out}", str(self.go)], **more}
        self.file.write_text(json.dumps(known))

    def until(self, job, state, seconds=20):
        end = time.monotonic() + seconds
        while (now := self.make(job=job))["state"] == "running":
            self.assertLess(time.monotonic(), end, now)
            time.sleep(0.05)
        self.assertEqual(now["state"], state, now)
        return now

    def leftovers(self):
        return list(self.library.glob(".mcp-generate-*"))

    # It gives up by itself, so that a failing test leaves nothing running.
    WAIT = ("print('Loading /ho" "me/somebody/private/model.bin', flush=True)\nend = time.time() + 20\n"
            "while not os.path.exists(act) and time.time() < end: time.sleep(0.02)")

    def test_a_picture_becomes_a_model_without_holding_up_anything(self):
        self.install(self.WAIT)
        started = self.make(picture="chair.png")
        self.assertEqual((started["state"], started["generator"]), ("running", "mine"))
        job = started["job"]
        while not (now := self.make(job=job))["says"]:
            time.sleep(0.02)
        self.assertEqual(now["says"], "Loading model.bin")  # Never the folders of this machine.
        # Everything else goes on: reading, writing, and the project is not locked.
        began = time.monotonic()
        self.assertEqual(self.call("project_inspect")["revision"], self.revision)
        self.revision = self.call("project_model", revision=self.revision, models=[
            {"name": "box", "parts": [{"shape": "box", "size": [1, 1, 1], "at": [0, 0.5, 0], "color": "#a06030"}]}])["revision"]
        self.assertLess(time.monotonic() - began, 3)
        self.assertEqual(self.make(job=job, revision=self.revision)["state"], "running")  # Too early changes nothing.
        self.go.touch()
        ready = self.until(job, "ready")
        self.assertIn("dry_run", ready["next"])
        before = sorted(p.name for p in (self.library / "Bay/models").iterdir())
        tried = self.make(job=job, revision=self.revision, dry_run=True, name="Old chair")
        self.assertEqual((tried["dry_run"], tried["revision"]), (True, self.revision))
        self.assertEqual(sorted(p.name for p in (self.library / "Bay/models").iterdir()), before)
        saved = self.make(job=job, revision=self.revision, name="Old chair")
        slots = self.call("project_inspect")["assets"]
        self.assertEqual(slots[saved["slot"]]["model"], saved["model"])
        self.assertRegex(saved["model"], "^models/old-chair_")
        self.assertEqual((self.library / "Bay" / saved["model"]).read_bytes(), BOAT.read_bytes())
        self.assertGreater(saved["triangles"], 100)
        for answer in (tried, saved):
            self.assertIn("no skeleton", answer["moves"])
            self.assertIn("project_character", answer["moves"])
        self.assertEqual(self.leftovers(), [])
        self.assertIn("no such job", self.make(True, job=job))
        self.call("project_revert", revision=saved["revision"], snapshot=saved["snapshot"])
        self.assertEqual(len(self.call("project_inspect")["assets"]), len(slots) - 1)

    def test_somebody_else_changed_the_project_meanwhile(self):
        self.install()
        job = self.make(picture="chair.png")["job"]
        self.until(job, "ready")
        self.assertIn("revision", self.make(True, job=job, revision="0" * 64).lower())
        self.assertEqual(self.make(job=job)["state"], "ready")  # Nothing is lost.
        other = self.call("project_create", project="Cove", template="blank")["revision"]
        self.assertIn("no such job for this project", self.make(True, project="Cove", job=job, revision=other))
        self.make(job=job, revision=self.revision, slot=0)
        self.assertRegex(self.call("project_inspect")["assets"][0]["model"], "^models/generated_")

    def test_a_leaning_model_can_be_put_upright(self):
        """The engine must place the turned model where plain trigonometry puts it."""
        self.install()
        job = self.make(picture="chair.png")["job"]
        self.until(job, "ready")
        raw = BOAT.read_bytes()
        size = struct.unpack("<I", raw[12:16])[0]
        doc, data = json.loads(raw[20:20 + size]), raw[28 + size:]
        at = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
        view = doc["bufferViews"][at["bufferView"]]
        first, step = view.get("byteOffset", 0) + at.get("byteOffset", 0), view.get("byteStride", 12)
        points = [struct.unpack_from("<3f", data, first + step * i) for i in range(at["count"])]

        def radius(tilt, yaw):
            """Half the widest reach from the middle, for a height of one. Leaning back turns the front, +Z, up."""
            t, w = math.radians(tilt), math.radians(yaw)
            leant = [(x, y * math.cos(t) + z * math.sin(t), z * math.cos(t) - y * math.sin(t)) for x, y, z in points]
            turned = [(x * math.cos(w) + z * math.sin(w), y, z * math.cos(w) - x * math.sin(w)) for x, y, z in leant]
            low, high = ([f(p[i] for p in turned) for i in range(3)] for f in (min, max))
            middle = [(a + b) / 2 for a, b in zip(low, high)]
            return max(math.hypot(p[0] - middle[0], p[2] - middle[2]) for p in turned) / (high[1] - low[1])
        seen = set()
        for tilt, yaw in ((0, 0), (33, 0), (-33, 0), (33, 60)):
            found = self.make(job=job, revision=self.revision, dry_run=True, tilt=tilt, yaw=yaw)
            self.assertAlmostEqual(found["radius"], radius(tilt, yaw), 3)
            seen.add(found["radius"])
        self.assertGreaterEqual(len(seen), 3)
        saved = self.make(job=job, revision=self.revision, tilt=33)
        self.assertAlmostEqual(saved["radius"], radius(33, 0), 3)
        self.assertTrue((self.library / "Bay" / saved["model"]).read_bytes().endswith(raw[20 + size:]))  # Same data

    def test_it_says_what_to_do_when_nothing_is_installed(self):
        listed = self.make()
        self.assertEqual([(g["name"], g["ready"]) for g in listed["generators"]], [("triposr", False)])
        self.assertIn("tools/setup_local.sh", listed["next"])
        for args in ({"picture": "chair.png"}, {"picture": "chair.png", "generator": "triposr"}):
            said = self.make(True, **args)
            self.assertIn("installed", said)
            self.assertIn("Ask them first", said)
        self.install()
        self.assertIn("take a picture", self.make(True, text="a chair"))
        self.assertIn("There is: mine, triposr", self.make(True, picture="chair.png", generator="other"))
        self.assertIn("no picture stool.png", self.make(True, picture="stool.png"))
        os.symlink(self.library / "Bay/imports/chair.png", self.library / "Bay/imports/link.png")
        self.assertIn("link.png is not a regular file", self.make(True, picture="link.png"))
        (self.library / "Bay/imports/text.png").write_text("not a picture")
        self.assertIn("PNG, JPEG or WebP", self.make(True, picture="text.png"))
        self.assertEqual(self.leftovers(), [])

    def test_it_stops_at_its_time(self):
        self.install(self.WAIT, seconds=1)
        job = self.make(picture="chair.png")["job"]
        self.assertIn("longer than 1 seconds", self.until(job, "failed")["failed"])
        self.assertEqual(self.leftovers(), [])

    def test_it_stops_at_its_memory_and_so_does_what_it_started(self):
        """160 MB where 107 are allowed, held by a process that the generator started."""
        note = self.tmp / "pid"
        hold = f"import os, time; open({str(note)!r}, 'w').write(str(os.getpid())); x = bytearray(160 << 20); time.sleep(30)"
        self.install(f"subprocess.run([sys.executable, '-c', {hold!r}])", memory_gb=0.1)
        job = self.make(picture="chair.png")["job"]
        self.assertIn("more than 0.1 GB of memory", self.until(job, "failed")["failed"])
        self.assertFalse(alive(int(note.read_text())))

    def test_only_one_runs_at_a_time_and_a_cancelled_one_ends(self):
        note = self.tmp / "pid"
        self.install(f"Path({str(note)!r}).write_text(str(os.getpid()))\n" + self.WAIT)
        job = self.make(picture="chair.png")["job"]
        self.assertIn("Only one runs at a time", self.make(True, picture="chair.png"))
        while not (note.exists() and note.read_text()):
            time.sleep(0.02)
        self.assertEqual(self.make(job=job, cancel=True)["state"], "cancelled")
        self.assertFalse(alive(int(note.read_text())))
        self.assertEqual(self.leftovers(), [])
        self.go.touch()
        self.until(self.make(picture="chair.png")["job"], "ready")

    def test_it_reports_faults_of_the_generator(self):
        for act, words in (("raise SystemExit('No object in /srv/x/chair.png')", "ended with an error: No object in chair.png"),
                           ("raise SystemExit(0)", "without a .glb file"),
                           ("[Path(out).with_name(n).write_bytes(b'x' * 99) for n in ('a.glb', 'b.glb')]; raise SystemExit(0)",
                            "several .glb files")):
            self.install(act)
            self.assertIn(words, self.until(self.make(picture="chair.png")["job"], "failed")["failed"])
        self.install("Path(out).write_bytes(b'x' * 99); raise SystemExit(0)")
        job = self.make(picture="chair.png")["job"]
        self.until(job, "ready")
        self.assertIn("cannot be used", self.make(True, job=job, revision=self.revision))
        self.assertEqual(self.call("project_inspect")["revision"], self.revision)
        # Many programs choose the name of the file themselves.
        self.install("Path(out).parent.joinpath('0').mkdir(); out = Path(out).with_name('0') / 'mesh.glb'")
        self.until(self.make(picture="chair.png")["job"], "ready")

    def test_a_text_reaches_the_program_as_one_argument(self):
        note = self.tmp / "note"
        self.install(f"Path({str(note)!r}).write_text(source + '|' + '|'.join(sorted(os.environ)))", hole="{text}",
                     env={"MY_SETTING": "1"})
        words = "a chair; $(touch /tmp/x) {out} `id` 'quoted'"
        with patch.dict(os.environ, SECRET_TOKEN="1"):
            self.until(self.make(text=words)["job"], "ready")
        text, *names = note.read_text().split("|")
        self.assertEqual(text, words)
        self.assertNotIn("SECRET_TOKEN", names)
        self.assertLessEqual({"MY_SETTING", "HF_HUB_OFFLINE", "HOME", "PATH"}, set(names))
        self.assertIn("letter or a digit", self.make(True, text="--help"))

    def test_an_entry_that_cannot_work_is_named(self):
        good = ["/usr/bin/true", "{picture}", "{out}"]
        for spec, words in (({"command": "make-it {picture}"}, "list of texts"), ({"command": ["true", *good[1:]]}, "full path"),
                            ({"command": ["/usr/bin/true", "{out}"]}, "either {picture} or {text}"),
                            ({"command": [*good, "{text}"]}, "either {picture} or {text}"),
                            ({"command": ["/usr/bin/true", "{picture}"]}, "needs {out}"),
                            ({"command": ["/bin/sh", "-c", "x {text} {out}"]}, "argument of its own"),
                            ({"command": good, "seconds": 0}, "seconds"), ({"command": good, "memory_gb": 0}, "memory_gb"),
                            ({"command": good, "input": "picture"}, "use only")):
            self.file.write_text(json.dumps({"mine": spec}))
            said = self.make(True)
            self.assertIn("mine", said)
            self.assertIn(words, said)
        self.file.write_text("{")
        self.assertIn("generators.json is not valid JSON", self.make(True))
        self.assertIn("belong to a job", self.make(True, picture="chair.png", dry_run=True))
        self.assertIn("one of picture, text or job", self.make(True, picture="chair.png", text="a chair"))

    def test_a_worker_cannot_start_programs(self):
        with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1"):
            self.assertNotIn("project_generate", parallax_mcp.Server().tools)

    def test_nothing_runs_on_after_the_connection_ends(self):
        """Even when the server is killed and cannot clean up."""
        note = self.tmp / "pid"
        self.install(f"Path({str(note)!r}).write_text(str(os.getpid()))\n" + self.WAIT)
        server = subprocess.Popen([sys.executable, "-I", "-B", TOOLS / "parallax_mcp.py"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        self.addCleanup(server.stdout.close)
        self.addCleanup(server.stdin.close)
        for i, (method, params) in enumerate((("initialize", {}), ("tools/call", {
                "name": "project_generate", "arguments": {"project": "Bay", "picture": "chair.png"}}))):
            server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}).encode() + b"\n")
            server.stdin.flush()
            reply = json.loads(server.stdout.readline())
        self.assertEqual(reply["result"]["structuredContent"]["state"], "running")
        while not (note.exists() and note.read_text()):
            time.sleep(0.02)
        pid = int(note.read_text())
        self.assertTrue(alive(pid))
        server.send_signal(signal.SIGKILL)
        server.wait()
        end = time.monotonic() + 5
        while (alive(pid) or self.leftovers()) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertFalse(alive(pid))
        self.assertEqual(self.leftovers(), [])

    def test_the_command_for_people(self):
        self.install("print('Halfway', flush=True); time.sleep(0.4)")
        run = [sys.executable, "-I", "-B", TOOLS / "generate.py"]
        shown = subprocess.run(run, capture_output=True, text=True, timeout=20)
        self.assertIn("mine: ready, takes a picture, at most 600 s and 5 GB", shown.stdout)
        self.assertIn("triposr: not installed", shown.stdout)
        picture, out = self.library / "Bay/imports/chair.png", self.tmp / "chair.glb"
        done = subprocess.run([*run, "--picture", picture, out], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Halfway", done.stdout)
        self.assertEqual(out.read_bytes(), BOAT.read_bytes())
        self.assertFalse(list(self.tmp.glob(".mcp-generate-*")))
        again = subprocess.run([*run, "--picture", picture, out], capture_output=True, text=True, timeout=20)
        self.assertIn("new file name", again.stderr)

    @unittest.skipUnless(GL, "Set PARALLAX_MCP_GL_TEST=1 to draw")
    def test_the_picture_before_saving(self):
        self.install()
        job = self.make(picture="chair.png")["job"]
        self.until(job, "ready")
        reply = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "project_generate", "arguments": {"project": "Bay", "job": job, "revision": self.revision,
                                                      "dry_run": True, "include_image": True}}})["result"]
        self.assertFalse(reply.get("isError"), reply["content"][0])
        self.assertEqual(reply["content"][1]["mimeType"], "image/png")


if __name__ == "__main__":
    unittest.main()
