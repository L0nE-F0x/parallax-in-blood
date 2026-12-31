"""Test a real Linux Studio package. Build with make all bin/player first."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack_studio as studio
import px_release as release


@unittest.skipUnless(release.host() == studio.PLATFORM, "Linux x86_64 Studio only")
class StudioPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="Studio package ")
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name).resolve()
        cls.tar, cls.digest = studio.build(cls.base)
        release.safe_extract_tar(cls.tar, cls.base / "clean install")
        cls.app = cls.base / "clean install/Parallax"
        cls.commands = cls.base / "only runtime commands"
        cls.commands.mkdir()
        for name in ("mkdir", "readlink", "python3"):
            (cls.commands / name).symlink_to(shutil.which(name))

    def setUp(self):
        self.work = self.base / self._testMethodName
        self.work.mkdir()
        self.env = {
            "HOME": str(self.work), "PATH": str(self.commands),
            "TMPDIR": str(self.work), "XDG_DATA_HOME": str(self.work / "new state"),
            "SDL_VIDEODRIVER": "offscreen", "SDL_AUDIO_DRIVER": "dummy",
            "BLOOD_OFFLINE": "1", "BLOOD_TOOLCHAIN": "local",
        }

    def launch(self, *args, stdin="", status=0, app=None):
        run = subprocess.run([(app or self.app) / "Parallax", *args], input=stdin, text=True,
                             capture_output=True, cwd=self.work, env=self.env, timeout=60)
        self.assertEqual(run.returncode, status, run.stderr[-1500:])
        return run.stdout

    def call(self, tool, app=None, **args):
        requests = [{"method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                    {"method": "tools/call", "params": {"name": tool, "arguments": args}}]
        data = "".join(json.dumps(dict(msg, jsonrpc="2.0", id=i)) + "\n" for i, msg in enumerate(requests, 1))
        rows = [json.loads(line) for line in self.launch("--mcp", stdin=data, app=app).splitlines()]
        self.assertEqual([r["id"] for r in rows], [1, 2])
        self.assertIn("result", rows[0])
        self.assertIn("result", rows[1])
        result = rows[1]["result"]
        self.assertFalse(result.get("isError"), str(result)[:500])
        return result["structuredContent"]

    def verify(self, app):
        lines = (app / "SHA256SUMS").read_text().splitlines()
        listed = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
        self.assertEqual(len(lines), len(listed))
        files = {p.relative_to(app).as_posix(): release.sha256_file(p) for p in app.rglob("*")
                 if p.is_file() and p != app / "SHA256SUMS"}
        self.assertEqual(sorted(files), sorted(listed))
        self.assertEqual([path for path, digest in files.items() if digest != listed[path]], [])
        return set(files)

    def test_exact_manifest_and_repeated_digest(self):
        files = self.verify(self.app)
        expected = {"Parallax", "start", "README.md", "BUILD.json", "AGENTS.md", "CLAUDE.md", "GEMINI.md"}
        expected.update("parallax/" + n for n in studio.pack.REQUIRED)
        expected.update("parallax/bin/" + n for n in ("parallax", "forge", "survey", "play", "player", "sound", "picture", "character"))
        expected.update("Blood-0.0.26/" + n for n in studio.NOTICES)
        self.assertEqual(files, expected)
        self.assertTrue(studio.REQUIRED_NOTICES <= set(studio.pack.REQUIRED))
        build = json.loads((self.app / "BUILD.json").read_bytes())
        self.assertEqual(build["studio_version"], "0.1.0-beta.3")
        self.assertEqual(build["engine_version"], "0.1.0")
        guide = (self.app / "README.md").read_text()
        self.assertIn("Parallax Studio Beta 3", guide)
        self.assertIn("./start --message", guide)
        self.assertIn("](parallax/tools/MCP.md#", guide)
        self.assertIsNone(build["compiler_archive_sha256"])
        self.assertEqual(build["platform"], "linux-x86_64")
        self.assertIn("libSDL3.so.0", build["programs"]["parallax"]["needed"])
        with tarfile.open(self.tar, "r|gz") as archive:
            names = []
            for item in archive:
                self.assertTrue(item.isfile())
                self.assertEqual((item.mtime, item.uid, item.gid), (0, 0, 0))
                names.append(item.name)
        self.assertEqual(names, sorted("Parallax/" + n for n in files | {"SHA256SUMS"}))
        self.assertEqual(release.sha256_file(self.tar), self.digest)
        self.assertEqual(studio.build(self.work)[1], self.digest)

    def test_bad_binary_or_compiler_preserves_previous_archive(self):
        previous = self.work / self.tar.name
        previous.write_bytes(b"previous")
        source = studio.verify_native.source_bytes
        with patch.object(studio.verify_native, "source_bytes", lambda n: bytes(128) if n == "bin/player" else source(n)):
            with self.assertRaisesRegex(ValueError, "linux-x86_64 binary"):
                studio.build(self.work)
        self.assertEqual(previous.read_bytes(), b"previous")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            studio.build(self.work, compiler=previous)
        self.assertEqual(list(self.work.iterdir()), [previous])
        link = self.base / "linked output"
        link.symlink_to(self.work, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "real output directory"):
            studio.build(link)

    def test_fresh_mcp_without_compiler(self):
        self.assertIsNone(shutil.which("blood", path=self.env["PATH"]))
        self.assertEqual(self.call("project_list")["projects"], [])
        self.assertTrue((self.work / "new state/Parallax/Projects").is_dir())
        self.env["PARALLAX_HOME"] = str(self.work / "app settings")
        self.env["PARALLAX_PROJECTS"] = str(self.work / "second library")
        self.assertEqual(self.call("project_list")["projects"], [])
        self.assertTrue((self.work / "app settings").is_dir())
        self.assertTrue((self.work / "second library").is_dir())
        self.launch("--mcp", "--extra", status=2)
        self.env["PARALLAX_PROJECTS"] = "relative path"
        self.launch("--mcp", status=2)
        self.assertFalse((self.work / "relative path").exists())
        self.verify(self.app)

    def test_the_app_shows_the_games_folder_of_the_agent(self):
        """./start makes ~/ParallaxGames. An app that listed another folder would look empty."""
        (self.work / "ParallaxGames/.parallax").mkdir(parents=True)
        (self.work / "ParallaxGames/.parallax/games.json").write_text("{}")
        self.env["PATH"] += ":/usr/bin:/bin"
        self.call("project_create", project="garden", template="blank", include_image=False)
        self.assertTrue((self.work / "ParallaxGames/garden/parallax.json").is_file())
        # Somebody who already has games in the old place keeps seeing those.
        (self.work / "new state/Parallax/Projects/older").mkdir(parents=True)
        self.assertEqual(self.call("project_list")["projects"], [])
        run = subprocess.run([self.app / "start", "--help"], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertIn("ParallaxGames", run.stdout, run.stderr)

    def test_agent_prompt_and_guides_survive_unpacking(self):
        self.env["PATH"] += ":/usr/bin:/bin"
        folder = self.work / "Games with spaces"
        run = subprocess.run([self.app / "start", "--message", "--folder", folder], env=self.env, cwd=self.work,
                             capture_output=True, text=True, timeout=30, check=True)
        self.assertEqual((run.stderr, len(run.stdout.splitlines()), folder.exists()), ("", 1, False))
        self.assertIn(str(self.app / "parallax/start"), run.stdout)
        self.assertIn(str(folder), run.stdout)
        self.assertIn("--client CLIENT --role ROLE", run.stdout)
        self.assertNotIn("--yes", run.stdout)
        for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
            self.assertIn("(parallax/AGENTS.md)", (self.app / name).read_text())
        guide = (self.app / "parallax/AGENTS.md").read_text()
        self.assertIn("include_access", guide)
        self.assertIn("--client codex --role worker", guide)

    @unittest.skipUnless(os.getenv("PARALLAX_STUDIO_GL_TEST") == "1", "set PARALLAX_STUDIO_GL_TEST=1 for SDL")
    def test_studio_opens_the_game_created_by_mcp(self):
        library = self.work / "game library"
        self.env.update(PARALLAX_HOME=str(self.work / "settings"), PARALLAX_PROJECTS=str(library))

        def capture(name, *args):
            path = self.work / name
            self.launch(*args, "--capture", path, "--size", "1280x720")
            data = path.read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            if keep := os.environ.get("PARALLAX_KEEP"):
                Path(keep).mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, keep)
            return hashlib.sha256(data).hexdigest()

        empty = capture("empty.png", "--hub")
        self.assertEqual(self.call("project_list")["projects"], [])
        made = self.call("project_create", project="glacier", template="game")
        self.assertEqual(self.call("project_list")["projects"], ["glacier"])
        self.assertEqual(self.call("project_inspect", project="glacier")["revision"], made["revision"])
        hub = capture("hub.png", "--hub")
        editor = capture("editor.png", "--project", library / "glacier")
        self.assertEqual(len({empty, hub, editor}), 3)
        game = dict(project="glacier", revision=made["revision"])
        desktop = self.call("project_export", **game)
        self.assertTrue((library / desktop["player"]).is_file())
        self.assertTrue(desktop["checked"]["replayed"])
        if os.getenv("PARALLAX_STUDIO_NODE_TEST") == "1":
            node = self.work / "node"
            node.symlink_to(shutil.which("node"))
            self.env["PATH"] += os.pathsep + str(self.work)
            browser = self.call("project_export", target="browser", **game)
            self.assertTrue((library / browser["player"]).is_file())
            self.assertEqual(browser["checked"]["digest"], desktop["checked"]["digest"])
        self.verify(self.app)

    @unittest.skipUnless(os.getenv("PX_BLOOD_ARCHIVE"), "set PX_BLOOD_ARCHIVE to test the compiler edition")
    def test_pinned_compiler_edition(self):
        archive = Path(os.environ["PX_BLOOD_ARCHIVE"])
        path, digest = studio.build(self.work, archive)
        self.assertEqual(studio.build(self.work, archive)[1], digest)
        release.safe_extract_tar(path, self.work)
        app = self.work / "Parallax"
        compiler = app / "parallax/.blood-tools/0.0.26"
        self.verify(app)
        with tarfile.open(archive, "r|gz") as files:
            expected = {entry.name for entry in files if entry.isfile()}
        self.assertEqual({p.relative_to(compiler).as_posix() for p in compiler.rglob("*") if p.is_file()}, expected)
        self.assertEqual(self.call("project_list", app=app)["projects"], [])
        for name, expected in studio.NOTICES.items():
            self.assertEqual(release.sha256_file(compiler / name), expected)
        run = subprocess.run([compiler / "blood", "--version"], env=self.env, cwd=self.work,
                             capture_output=True, text=True, timeout=15, check=True)
        self.assertIn("blood 0.0.26", run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
