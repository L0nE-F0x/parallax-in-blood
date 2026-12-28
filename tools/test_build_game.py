"""Check the opt-in code boundary and play a relocated custom Circuit."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

# Python -I omits the script directory. Use the same compiler resolver as
# build_game.py for an installed or explicitly selected pinned toolchain.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_native


ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-I", "-B"]
BUILD = [*PYTHON, ROOT / "tools/build_game.py"]
EXT = ".exe" if os.name == "nt" else ""


class GameFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="trusted game test ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.project = self.work / "source project"
        self.out = self.work / "my game"
        self.logic = self.project / "logic/game.blood"
        self.build = [*BUILD, self.project, "--out", self.out, "--temp-dir", self.work]

    def invoke(self, *command, ok=True):
        env = dict(os.environ, SDL_AUDIO_DRIVER="dummy", SDL_AUDIODRIVER="dummy")
        if env.get("BLOOD"):
            # Make may pass a path relative to the SDK, before changing cwd.
            env["BLOOD"] = str(Path(env["BLOOD"]).resolve())
        if sys.platform.startswith("linux"):
            env.update(SDL_VIDEO_DRIVER="offscreen", SDL_VIDEODRIVER="offscreen")
        result = subprocess.run(command, cwd=self.work, env=env, stdin=subprocess.DEVNULL,
                                text=True, capture_output=True, timeout=450)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        self.assertFalse(list(self.work.glob("px-game-*")))
        self.assertFalse(list(self.work.glob(".player-*")))
        return result


class BuildGuards(GameFixture):
    def setUp(self):
        super().setUp()
        self.logic.parent.mkdir(parents=True)

    def refused(self, *args):
        result = self.invoke(*self.build, "--trust-source", *args, ok=False)
        self.assertFalse(self.out.exists())
        return result.stderr

    def test_explicit_trust_and_fresh_output_required(self):
        for flags in ([], ["--trust"]):
            error = self.invoke(*self.build, *flags, ok=False)
            self.assertIn("--trust-source", error.stderr)
            self.assertFalse(self.out.exists())
        self.out.mkdir()
        marker = self.out / "keep"
        marker.write_bytes(b"original")
        error = self.invoke(*self.build, "--trust-source", ok=False)
        self.assertIn("Destination already exists", error.stderr)
        self.assertEqual(marker.read_bytes(), b"original")

    def test_only_one_regular_bounded_source(self):
        (self.project / "game.blood").write_bytes(b"not the entry point")
        self.assertIn("game.blood", self.refused())
        self.logic.mkdir()
        self.assertIn("regular", self.refused())
        self.logic.rmdir()
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.logic)
            self.assertIn("regular", self.refused())
            self.logic.unlink()
        for data in (b"", b"x" * ((1 << 20) + 1), b"bad\0input", b"\xff"):
            self.logic.write_bytes(data)
            self.assertIn("Game build failed", self.refused())

    def test_source_and_its_directory_must_not_be_links(self):
        original = self.project / "example.blood"
        original.write_bytes(b"source")
        try:
            self.logic.symlink_to(original)
        except OSError as exc:
            self.skipTest(f"Symlinks unavailable on this host: {exc}")
        self.assertIn("linked project input", self.refused())
        self.logic.unlink()
        self.logic.parent.rmdir()
        self.logic.parent.symlink_to(self.project, target_is_directory=True)
        self.assertIn("linked project input", self.refused())

    def test_wrong_compiler_and_invalid_gameplay_never_publish(self):
        self.logic.write_text("invalid Blood source", encoding="utf-8")
        manifest = self.project / "parallax.json"
        manifest.write_text('{"play":"free"}', encoding="utf-8")
        self.assertIn("Circuit project", self.refused())
        manifest.write_text('{"play":"circuit"}', encoding="utf-8")
        self.assertIn("Expected Blood 0.0.24", self.refused("--blood", sys.executable))
        self.assertIn("check", self.refused())
        self.assertEqual(self.logic.read_text(encoding="utf-8"), "invalid Blood source")


class Circuit(GameFixture):
    def test_headless_sdk_skips_host_only_game_rules(self):
        self.invoke(*PYTHON, ROOT / "tools/px.py", "new", self.project, "--name", "tide",
                    "--template", "circuit")
        compiler = verify_native.compiler(os.environ.get("BLOOD"))
        env = dict(os.environ, BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1",
                   BLOOD_NO_VERDICT_CACHE="1", BLOOD_CACHE_DIR=str(self.work / "cache"))

        def blood(*args):
            result = subprocess.run([compiler, *args], cwd=self.project, env=env,
                                    stdin=subprocess.DEVNULL, text=True, capture_output=True,
                                    timeout=300)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout + result.stderr

        # The headless project must compile without host types and its SDK
        # tests must still work halfway through an edit in logic/.
        blood("check")
        self.logic.write_text("incomplete rule", encoding="utf-8")
        self.assertRegex(blood("test", "--release", "tide"), r"\bpassed=[1-9][0-9]*\b")

    def test_relocated_native_game_runs_only_the_reviewed_source(self):
        self.invoke(*PYTHON, ROOT / "tools/px.py", "new", self.project, "--name", "tide",
                    "--template", "circuit")
        built_in = (ROOT / "game.blood").read_bytes()
        self.assertIn(b'"SKYLINE"', self.logic.read_bytes())
        custom = self.logic.read_bytes().replace(b'"SKYLINE"', b'"TIDELINE"')
        self.logic.write_bytes(custom)
        for extra in ["main.blood", "game.blood", "package.blood", "logic/other.blood",
                      "sdk/engine/ignore.blood"]:
            (self.project / extra).write_bytes(b"not valid Blood code")
        self.invoke(*self.build, "--trust-source")
        self.assertEqual(self.logic.read_bytes(), custom)
        self.assertEqual((ROOT / "game.blood").read_bytes(), built_in)
        self.assertFalse(list(self.out.rglob("*.blood")))
        self.project.rename(self.work / "away")
        moved = self.out.rename(self.work / "relocated game")
        image = self.work / "capture.png"
        played = self.invoke(moved / "bin" / ("tide" + EXT), "--capture", image, "--size", "800x450")
        self.assertIn("Game | TIDELINE", played.stderr)
        self.assertEqual(image.read_bytes()[:24],
                         b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 800, 450))


if __name__ == "__main__":
    unittest.main()
