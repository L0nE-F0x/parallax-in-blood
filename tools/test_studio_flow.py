"""Exercise the real Linux Hub and workbench with offscreen SDL events."""

import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
BLOOD = Path(os.environ.get("BLOOD") or ROOT.parent / ".blood-tools/0.0.24/blood").resolve()


def copy_runtime(destination):
    """Copy only the reviewed kit inputs used by the runtime and px new."""
    entries = runpy.run_path(str(ROOT / "tools/pack.py"))["REQUIRED"]
    for entry in entries:
        path = Path(entry)
        if path.parts[0] == "tools":
            if entry not in ("tools/test_studio_flow.c", "tools/px.py", "tools/grid_primitives.py",
                             "tools/px_release.py", "tools/parallax_mcp.py", "tools/refine_blender.py",
                             "tools/project_mcp.py", "tools/project_review.py", "tools/player.py"):
                continue
        elif path.suffix not in (".blood", ".c", ".h", ".vert", ".frag", ".bin", ".png", ".glb", ".pxs"):
            continue
        source = ROOT / path
        if source.is_symlink() or not source.resolve().is_relative_to(ROOT):
            raise ValueError(f"Unexpected runtime source {path}")
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    # Blood 0.0.24 limits native linker flags. Substitute a test-only
    # translation unit in this copy, leaving production sources unmodified.
    package = destination / "package.blood"
    text = package.read_text()
    if text.count('"desktop.c"') != 1:
        raise ValueError("Expected one desktop host in package.blood")
    package.write_text(text.replace('"desktop.c"', '"tools/test_studio_flow.c"'))


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux SDL offscreen integration")
class StudioFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Compile the native event fixture once. Each test runs a separate
        # process against a fresh project library under this temporary root.
        tmp = tempfile.TemporaryDirectory(prefix=".studio-flow-", dir=os.environ.get("TMPDIR") or ROOT)
        cls.addClassCleanup(tmp.cleanup)
        scratch = Path(tmp.name).resolve()
        app = scratch / "parallax"
        copy_runtime(app)
        # Keep a valid GLB and PNG signature so failure occurs at native
        # image upload, after staging the replacement geometry.
        broken = bytearray((app / "models/lookout.glb").read_bytes())
        width = broken.index(b"\x89PNG\r\n\x1a\n") + 16
        broken[width:width + 4] = (8193).to_bytes(4, "big")
        (app / "models/broken.glb").write_bytes(broken)
        (app / "bin").mkdir()
        binary = app / "bin/flow"
        env = dict(
            os.environ,
            HOME=str(scratch), TMPDIR=str(scratch), XDG_DATA_HOME=str(scratch / "data"),
            BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1", BLOOD_NO_VERDICT_CACHE="1",
            BLOOD_CACHE_DIR=str(scratch / "blood"), XDG_CACHE_HOME=str(scratch / "cache"),
            __GL_SHADER_DISK_CACHE_PATH=str(scratch), SDL_VIDEODRIVER="offscreen",
            SDL_VIDEO_DRIVER="offscreen", SDL_AUDIO_DRIVER="dummy",
            PARALLAX_PYTHON=sys.executable,
            PARALLAX_HOME=str(scratch / "home"),
            PARALLAX_SKIP_WELCOME="1",
        )
        for key in ("PARALLAX_THEME", "PARALLAX_UPDATE_KEY", "PARALLAX_SHOW_WELCOME",
                    "PX_TEST_THEME", "PX_TEST_GRID",
                    "PX_TEST_ONBOARD", "PX_TEST_DRAFT", "PX_TEST_CHECKPOINT", "PX_TEST_FEED"):
            env.pop(key, None)
        subprocess.run([BLOOD, "build", "--release", "parallax.main", "-o", binary],
                       cwd=app, env=env, timeout=180, check=True)
        cls.scratch, cls.app, cls.binary, cls.env = scratch, app, binary, env

    @staticmethod
    def _captures(env, label):
        if shots := env.get("PX_TEST_SCREENSHOTS"):
            destination = Path(shots).resolve()
            destination.mkdir(parents=True, mode=0o700, exist_ok=True)
            env["PX_TEST_SCREENSHOTS"] = tempfile.mkdtemp(prefix=label + "-", dir=destination)
            print(label, "flow screenshots in", env["PX_TEST_SCREENSHOTS"], file=sys.stderr)

    def test_first_launch_welcome_settings_and_guided_tour(self):
        home = self.scratch / "Welcome profile"
        library = self.scratch / "Empty library"
        home.mkdir()
        library.mkdir()
        env = dict(self.env, PARALLAX_HOME=str(home), PARALLAX_PROJECTS=str(library))
        del env["PARALLAX_SKIP_WELCOME"]
        self._captures(env, "welcome")
        settings = home / "studio-settings.txt"
        theme = home / "studio-theme.txt"
        normal = b"PARALLAX 1\nseen 1\nwelcome 0\nspeed 4\ninvert 0\n"

        def launch(phase):
            # Exercise the ordinary no-argument entry once, then start the
            # same profile again in fresh processes to check persistence.
            args = [] if phase == "first" else ["--hub", "--quality", "low", "--mute", "--fps", "60"]
            run = subprocess.run([self.binary, *args], cwd=self.app, env=dict(env, PX_TEST_ONBOARD=phase),
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("Welcome flow complete", run.stderr)
            if phase == "revisit":
                self.assertIn("Hub palette passed", run.stderr)
            self.assertEqual(list(library.iterdir()), [], "modal input must not create a project")

        launch("first")
        self.assertEqual(settings.read_bytes(), normal)
        launch("settings")
        self.assertEqual(settings.read_bytes(), b"PARALLAX 1\nseen 1\nwelcome 1\nspeed 5\ninvert 1\n")
        self.assertEqual(theme.read_bytes(), b"proof\n")
        launch("repeat")
        self.assertEqual(settings.read_bytes(), normal)
        self.assertEqual(theme.read_bytes(), b"ink\n")
        launch("revisit")
        self.assertEqual(settings.read_bytes(), normal)
        # A malformed camera setting cannot silently suppress Welcome.
        settings.write_bytes(normal.replace(b"speed 4", b"speed 9"))
        launch("fallback")
        self.assertEqual(settings.read_bytes(), normal)
        # Refuse to follow or replace a linked preference in a shared home.
        target = home / "sentinel"
        target.write_bytes(normal)
        settings.unlink()
        settings.symlink_to(target)
        launch("fallback")
        self.assertTrue(settings.is_symlink())
        self.assertEqual(target.read_bytes(), normal)

    def test_cancel_offline_update(self):
        home = self.scratch / "Update profile"
        library = self.scratch / "Update library"
        home.mkdir()
        library.mkdir()
        key, feed = home / "test.pem", home / "parallax-release.json"
        feed.write_bytes(b"{}\n")
        env = dict(self.env, PARALLAX_HOME=str(home), PARALLAX_PROJECTS=str(library),
                   PARALLAX_UPDATE_KEY=str(key), PX_TEST_FEED=str(feed),
                   PARALLAX_PYTHON=str(home / "no-installer"))
        self._captures(env, "update")
        # Header preflight only. No actual key or installation is needed.
        pem = b"-----BEGIN PUBLIC KEY-----\n" + b"A"*64 + b"\n-----END PUBLIC KEY-----\n"
        for phase, data in (("bad-key", b"invalid"), ("update", pem)):
            key.write_bytes(data)
            run = subprocess.run([self.binary, "--hub", "--quality", "low", "--mute", "--fps", "60"],
                                 cwd=self.app, env=dict(env, PX_TEST_ONBOARD=phase),
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("Welcome flow complete", run.stderr)
            self.assertEqual({p: p.read_bytes() for p in home.iterdir()}, {key:data, feed:b"{}\n"})
            self.assertEqual(list(library.iterdir()), [])

    def test_grid_new_drag_save_reopen_play_and_help(self):
        library = self.scratch / 'Grid "projects"'
        library.mkdir()
        home = self.scratch / "Grid profile"
        home.mkdir()
        env = dict(self.env, PARALLAX_HOME=str(home), PARALLAX_PROJECTS=str(library), PX_TEST_GRID="1")
        self._captures(env, "grid")
        run = subprocess.run([self.binary, "--hub", "--quality", "low", "--mute", "--fps", "60"],
                             cwd=self.app, env=env, capture_output=True, text=True, timeout=90)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((home / "studio-theme.txt").read_bytes(), b"proof\n")
        for message in ("Editor palette passed", "Grid flow reached final Hub", "Studio | Saved scene",
                        "Studio | Playing a copy", "Studio | Stopped."):
            self.assertIn(message, run.stderr)
        copies = [json.loads(chunk.partition("\nGrid clipboard end")[0])
                  for chunk in run.stderr.split("Grid clipboard begin\n")[1:]]
        self.assertEqual(len(copies), 2)
        self.assertEqual(copies[0], copies[1], "Editor and Hub MCP configurations must agree")
        server = copies[0]["mcpServers"]["parallax"]
        self.assertEqual(server["command"], sys.executable)
        self.assertEqual(server["args"][:2], ["-I", "-B"])
        self.assertEqual(len(server["args"]), 3)
        self.assertEqual(Path(server["args"][2]).resolve(), self.app / "tools/parallax_mcp.py")
        self.assertEqual(Path(server["env"]["PARALLAX_PROJECTS"]).resolve(), library)
        self.assertEqual(server["env"]["PARALLAX_PROPOSALS_ONLY"], "1")
        # Actually use the copied entry. JSON round-tripping alone would
        # miss bad paths, missing modules and incorrectly exposed tools.
        calls = [{"method": "initialize"}, {"method": "tools/list"},
                 {"method": "tools/call", "params": {"name": "project_list", "arguments": {}}}]
        stdin = "".join(json.dumps(dict(call, jsonrpc="2.0", id=i)) + "\n" for i, call in enumerate(calls))
        process = subprocess.run([server["command"], *server["args"]], env={**env, **server["env"]},
                                 cwd=self.scratch, text=True, input=stdin, capture_output=True, timeout=20)
        self.assertEqual(process.returncode, 0, process.stderr)
        _, listed, projects = [json.loads(line)["result"] for line in process.stdout.splitlines()]
        actions = {t["name"] for t in listed["tools"]}
        self.assertIn("project_propose", actions)
        self.assertNotIn("project_patch", actions)
        self.assertEqual(projects["structuredContent"]["projects"], ["grid_test"])
        project = library / "grid_test"
        manifest = json.loads((project / "parallax.json").read_text())
        self.assertEqual(manifest["world"], "grid")
        for field, name in zip(("model", "second", "asset2", "asset3", "asset4"),
                               ("cube", "wall", "pillar", "ramp", "slab")):
            self.assertEqual(manifest[field], f"models/{name}.glb")
            self.assertEqual((project / manifest[field]).read_bytes()[:4], b"glTF")
        header, settings, cube, wall = (project / "scene.pxs").read_text().splitlines()
        self.assertEqual(header, "PARALLAX 4")
        self.assertEqual(settings.split()[:3], ["0", "6", "0"])
        self.assertEqual(cube, "0 0 1 0 0 1")
        self.assertNotEqual(wall.split()[:2], ["0", "0"])
        self.assertEqual(wall.split()[2:], ["2", "0", "1", "2"])
        self.assertFalse((project / ".parallax-draft").exists())

    def test_theme_across_launches_and_temporary_overrides(self):
        home = self.scratch / "Theme profile"
        library = self.scratch / "Theme projects"
        home.mkdir()
        library.mkdir()
        setting = home / "studio-theme.txt"

        def launch(sequence, override=None):
            # I and P are rendered Ink and Proof frames, with an F12 event
            # between each pair. Each launch starts fresh.
            env = dict(self.env, PARALLAX_PROJECTS=str(library), PARALLAX_HOME=str(home),
                       PX_TEST_THEME=sequence)
            if override:
                env["PARALLAX_THEME"] = override
            run = subprocess.run([self.binary, "--hub", "--quality", "low", "--mute", "--fps", "60"],
                                 cwd=self.app, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)

        launch("IP")
        self.assertEqual(setting.read_bytes(), b"proof\n")
        launch("P")
        launch("IPI", "ink")
        self.assertEqual(setting.read_bytes(), b"proof\n")
        launch("PI")
        self.assertEqual(setting.read_bytes(), b"ink\n")
        launch("PIP", "proof")
        self.assertEqual(setting.read_bytes(), b"ink\n")
        # A valid prefix is insufficient. Opening a Hub must leave a
        # malformed preference alone until the user explicitly switches.
        malformed = b"proof\ninvalid\n"
        setting.write_bytes(malformed)
        launch("I")
        self.assertEqual(setting.read_bytes(), malformed)

    def test_new_edit_import_save_reopen_play_and_return(self):
        scratch, app, binary = self.scratch, self.app, self.binary
        library = scratch / "Projects with spaces"
        library.mkdir()
        env = dict(self.env, PARALLAX_PROJECTS=str(library))
        project = library / "studio_test"
        scene = project / "scene.pxs"
        meta = project / "parallax.json"
        saved = "PARALLAX 4\n0 3 8 2 0" + " -1"*15 + "\n-217 1202 31 15 0 1\n"
        external = saved.replace("31 15", "29 15")
        latest = external.replace("8 2 0", "8 28 0") + "-185 1252 12 105 3 27\n"

        def replace(path, text):
            temp = path.with_suffix(".external")
            temp.write_text(text)
            temp.replace(path)

        # Synchronize with the hidden host at presentation boundaries.
        # All simulated concurrent writes stay in this fresh library.
        logs = []
        with subprocess.Popen([binary, "--hub", "--quality", "low", "--mute", "--fps", "60"],
                              cwd=app, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True) as process:
            timer = threading.Timer(90, process.kill)
            timer.start()
            try:
                for line in process.stdout:
                    logs.append(line)
                    if line == "External edit | scene\n":
                        self.assertEqual(scene.read_text(), saved)
                        replace(scene, external)
                    elif line == "External edit | manifest\n":
                        self.assertEqual(scene.read_text(), external)
                        self.assertFalse((project / "models/rowboat.glb").exists())
                        manifest = json.loads(meta.read_text())
                        manifest["asset3"] = "models/extra.glb"
                        shutil.copyfile(app / "models/rowboat.glb", project / manifest["asset3"])
                        replace(meta, json.dumps(manifest))
                        replace(scene, latest)
                    else:
                        continue
                    process.stdin.write("ok\n")
                    process.stdin.flush()
                self.assertEqual(process.wait(), 0, "".join(logs))
            finally:
                timer.cancel()
                if process.poll() is None:
                    process.kill()
        output = "".join(logs)
        for message in ("Studio flow reached final Hub", "Invalid or oversized material image",
                        "Studio | Could not open the ApexForge website.",
                        "Studio | Paused", "Studio | Resumed", "Studio | Import failed.",
                        "Studio | Save refused.", "Studio | Reloaded scene and models"):
            self.assertIn(message, output)
        stale = output.partition("External edit | scene\n")[2].partition("External edit | manifest\n")[0]
        self.assertIn("Studio | Import failed.", stale)
        self.assertIn("Studio | Save refused.", stale)
        self.assertEqual(scene.read_text(), latest)
        manifest = json.loads(meta.read_text())
        self.assertEqual(manifest["asset3"], "models/extra.glb")
        self.assertEqual(manifest["second"], "models/lookout.glb")
        self.assertEqual(manifest["asset2"], "models/station.glb")
        self.assertEqual((project / manifest["asset2"]).read_bytes()[:4], b"glTF")
        self.assertRegex(manifest["model"], r"^models/lookout-[0-9]+\.glb$")
        # Cancelled and rejected drops must leave no copied model.
        self.assertEqual(list((project / "models").glob("lookout-*.glb")), [project / manifest["model"]])
        self.assertEqual((project / manifest["model"]).read_bytes(), (app / "models/lookout.glb").read_bytes())
        self.assertEqual((project / "models/lighthouse.glb").read_bytes(),
                         (app / "models/lighthouse.glb").read_bytes())
        self.assertFalse((project / "models/broken.glb").exists())
        self.assertFalse(list(project.glob(".import-*.tmp")))
        self.assertFalse(list((app / "bin").glob("*.px*")))
        draft = project / ".parallax-draft"
        self.assertFalse(draft.exists())
        for phase, status in (("interrupt", 73), ("restore", 0)):
            probe = subprocess.run(
                [binary, "--project", project, "--quality", "low", "--mute", "--fps", "60"],
                cwd=app, env=dict(env, PX_TEST_DRAFT=phase), capture_output=True, text=True, timeout=30)
            self.assertEqual(probe.returncode, status, probe.stderr)
            self.assertEqual(scene.read_text(), latest)
            self.assertEqual(draft.is_file(), phase == "interrupt")
        self.assertIn("Recovered unsaved edits", probe.stderr)
        self._tempest_players(scratch, app, library, binary, env)

    def _tempest_players(self, scratch, app, library, binary, env):
        # Reuse the test host for both entry points. Each process starts with
        # a new in-memory journey and a profile outside the player inventory.
        for entry in ("tools/player.py", "graphics/ui_font_license.txt", "THIRD_PARTY_LICENSES.md"):
            shutil.copyfile(ROOT / entry, app / entry)
        shutil.copy2(binary, app / "bin/parallax")
        subprocess.run([BLOOD, "build", "--release", "forge.main", "-o", app / "bin/forge"],
                       cwd=app, env=env, timeout=180, check=True)
        project = library / "TempestProbe"
        export = scratch / "Player copy"

        def tool(name, *args):
            subprocess.run([sys.executable, "-I", "-B", app / "tools" / name, *args],
                           cwd=app, env=env, timeout=90, check=True)

        tool("px.py", "new", project, "--template", "tempest")
        tool("player.py", project, "--out", export)
        self.assertIn("K saves", (export / "PLAY.txt").read_text())
        for label, command in (("live", [binary, "--play-project", project]),
                               ("export", [export / "bin/tempestprobe"])):
            data = scratch / (label + " preferences")

            def sequence(keys):
                result = subprocess.run(
                    [*command, "--quality", "low", "--safe-fx", "--mute", "--fps", "60"],
                    cwd=app, env=dict(env, PX_TEST_CHECKPOINT=keys, XDG_DATA_HOME=str(data)),
                    capture_output=True, text=True, timeout=45)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stderr

            # K/L while flying must be inert. R also queues Space on the
            # same frame to exercise restart before the next simulation tick.
            log = sequence("kl lk Rl q")
            self.assertEqual(log.count("No checkpoint for this scene."), 1, log)
            self.assertEqual(log.count("Saved 0/5 objectives."), 1, log)
            self.assertEqual(log.count("Loaded 0/5. Resume above the harbor."), 1, log)
            slot, = (data / "ApexForge/Parallax").glob("tempest-*.pxsave")
            record = slot.read_bytes()
            self.assertIn("Loaded 0/5. Resume above the harbor.", sequence(" l q"))
            self.assertEqual(slot.read_bytes(), record)
            # Independent v1 fixture. Keeper and glass, 21 s at 120 Hz.
            line = b"5 2520 2400 0"
            mid = record.rsplit(b"\n", 2)[0] + b"\n" + line + f" {zlib.crc32(line)}\n".encode()
            slot.write_bytes(mid)
            log = sequence(" lk q")
            self.assertIn("Loaded 2/5. Resume above the harbor.", log)
            self.assertIn("Saved 2/5 objectives.", log)
            self.assertEqual(slot.read_bytes(), mid)
            slot.write_bytes(mid[:-1])
            log = sequence(" lk q")
            self.assertEqual(log.count("Unreadable checkpoint. File preserved."), 2, log)
            self.assertEqual(slot.read_bytes(), mid[:-1])
        tool("player.py", export, "--verify")


if __name__ == "__main__":
    unittest.main()
