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
                HOME=str(scratch), TMPDIR=str(scratch),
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


if __name__ == "__main__":
    unittest.main()
