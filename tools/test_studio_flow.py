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
            if entry not in ("tools/test_studio_flow.c", "tools/px.py", "tools/px_release.py"):
                continue
        elif path.suffix not in (".blood", ".c", ".h", ".vert", ".frag", ".bin", ".glb", ".pxs"):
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
    def test_new_edit_import_save_reopen_play_and_return(self):
        with tempfile.TemporaryDirectory(prefix=".studio-flow-", dir=os.environ.get("TMPDIR") or ROOT) as tmp:
            scratch = Path(tmp).resolve()
            app = scratch / "parallax"
            library = scratch / "Projects with spaces"
            library.mkdir()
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
                PARALLAX_PROJECTS=str(library), PARALLAX_PYTHON=sys.executable,
                PARALLAX_HOME=str(scratch / "home"),
            )
            subprocess.run([BLOOD, "build", "--release", "parallax.main", "-o", binary],
                           cwd=app, env=env, timeout=180, check=True)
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
