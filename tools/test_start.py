"""px start. A copy of the engine is set up in an empty home folder, moved, and used the way an agent uses it."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import connect
import pack
import px
import start

PROGRAMS = ("play", "parallax", "forge", "character", "sound", "survey")
BUILT = all((ROOT / "bin" / n).is_file() for n in PROGRAMS)
DEFAULT = ("claude-code", "codex", "gemini", "antigravity")


def entry(key, games):
    client = connect.CLIENTS[key]
    text = (games / client["folder"][0]).read_text()
    doc = tomllib.loads(text) if client.get("format") == "toml" else json.loads(text)
    return connect.lookup(doc, (*client["keys"], connect.NAME))


def tree(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@unittest.skipUnless(os.name == "posix", "Project tools need a POSIX host")
class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home, self.bin = self.tmp / "home", self.tmp / "commands"
        self.home.mkdir()
        self.bin.mkdir()
        self.games = self.home / "ParallaxGames"
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("PARALLAX_", "XDG_")) and k not in connect.KEEP}
        # Only the agents that a test puts there are found.
        for name in ("python3", "node", "sh", "readlink", "dirname", "ls"):
            # A version manager's stand-in for node would leave its own files in the home folder.
            if found := shutil.which(name, path="/usr/bin:/bin:" + os.environ["PATH"]):
                (self.bin / name).symlink_to(Path(found).resolve())
        self.enterContext(patch.dict(os.environ, {**clean, "HOME": str(self.home), "PATH": str(self.bin)}, clear=True))
        self.assertEqual(Path.home(), self.home)  # Never the home folder of the person who runs this.

    def agent(self, name, help_text=""):
        """A stand-in that writes down how it was opened."""
        path = self.bin / name
        path.write_text(f"#!/bin/sh\nif [ \"$1\" = --help ]; then echo '{help_text}'; exit; fi\n"
                        f"{{ pwd; for a in \"$@\"; do echo \"$a\"; done; }} > '{self.tmp}/opened'\n")
        path.chmod(0o755)

    def px(self, *args, ask=None):
        """Run px in this process, with a trial that takes no time."""
        out = io.StringIO()
        rows = [(True, True, "Making games", "played")]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), patch.object(connect, "trial", lambda _: rows), \
                patch.object(sys, "stdin", io.StringIO()):
            if ask:
                try:
                    code = start.run(px.build_parser().parse_args(["start", *map(str, args)]), ask=lambda _: ask)
                except ValueError as error:
                    print(error)
                    code = 1
            else:
                code = px.main(["start", *map(str, args)])
        return code, out.getvalue()


@unittest.skipUnless(BUILT, "Build the programs in bin/ first")
class FolderTests(Case):
    def configured(self, key="codex", role="author", *args):
        status, page = self.px("--client", key, "--role", role, *args)
        self.assertEqual(status, 0, page)
        return page

    def open_studio(self, folder):
        with patch.object(os, "execve", return_value=0) as launch:
            status, page = self.px("studio", "--folder", folder)
            self.assertEqual(status, 0, page)
            launch.assert_called_once()
        path, args, env = launch.call_args.args
        self.assertEqual((path, args), (ROOT / "bin/parallax", ["parallax", "--hub"]))
        self.assertEqual(env["PARALLAX_PROJECTS"], str(folder))
        return Path(env["PARALLAX_HOME"])

    def test_studio_first_leaves_library_empty_until_access_is_chosen(self):
        settings = self.open_studio(self.games)
        self.assertEqual(settings, self.home / ".local/share/parallax-in-blood/settings")
        self.assertEqual(settings.stat().st_mode & 0o777, 0o700)
        (settings / "studio-theme.txt").write_text("proof\n")
        self.assertEqual(list(self.games.iterdir()), [])
        self.assertEqual(self.px("--agent", "--client", "codex")[0], 1)
        self.assertEqual(list(self.games.iterdir()), [])
        self.configured("codex", "worker", "--agent")
        self.assertEqual(self.open_studio(self.games), settings)
        self.assertEqual((settings / "studio-theme.txt").read_text(), "proof\n")
        self.assertEqual(connect.entry_role(entry("codex", self.games)), "worker")

    def test_studio_keeps_legacy_preferences_and_respects_an_explicit_home(self):
        self.configured("codex", "worker", "--agent")
        legacy = self.games / ".parallax"
        (legacy / "studio-keys.txt").write_text("custom keys")
        before = tree(self.games)
        self.assertEqual(self.open_studio(self.games), legacy)
        custom = self.home / "My settings"
        with patch.dict(os.environ, PARALLAX_HOME=str(custom)):
            self.assertEqual(self.open_studio(self.games), custom)
        self.assertTrue(custom.is_dir())
        self.assertFalse((self.home / ".local").exists())
        self.assertEqual(tree(self.games), before)

    def test_invalid_studio_settings_never_start_or_grant_access(self):
        target = self.tmp / "elsewhere"
        target.mkdir()
        link = self.home / "link"
        link.symlink_to(target, target_is_directory=True)
        file = self.home / "file"
        file.write_text("keep")
        with patch.object(os, "execve") as launch:
            for path in ("/", "relative", self.games / "settings", file, link, link / "settings"):
                with self.subTest(path=path), patch.dict(os.environ, PARALLAX_HOME=str(path)):
                    status, page = self.px("studio")
                    self.assertEqual(status, 1, page)
                    self.assertIn("PARALLAX_HOME", page)
            self.assertEqual(self.px("studio", "--role", "author")[0], 1)
            launch.assert_not_called()
        self.assertEqual(list(target.iterdir()), [])
        self.assertFalse(self.games.exists())
        self.assertEqual(file.read_text(), "keep")

    def test_a_fresh_run_writes_only_the_selected_client_and_guide(self):
        said = self.configured()
        self.assertEqual(list(self.home.iterdir()), [self.games])
        for key in start.CLIENTS:
            settings = connect.target(connect.CLIENTS[key], self.games, None)
            if key != "codex":
                self.assertFalse(settings.exists(), settings)
        client = entry("codex", self.games)
        self.assertEqual(client["args"][-1], str(ROOT / "tools/parallax_mcp.py"))
        self.assertEqual(client["env"]["PARALLAX_PROJECTS"], str(self.games))
        self.assertIn("Waiting for Codex", said)
        self.assertNotIn("Connected", said)
        self.assertNotIn("Parallax is ready", said)
        guide = (self.games / "AGENTS.md").read_text()
        for path in re.findall(r"^- `(/[^`]+)`", guide, re.M):
            self.assertTrue(Path(path).is_file(), path)
        tools = set(re.findall(r"project_[a-z_]+", guide)) - {"project_file"}
        import project_mcp
        self.assertLessEqual(tools, set(project_mcp.TOOLS))
        for name in ("water", "bodies", "joints", "crowd", "streaming", "figure", "atmosphere", "ground"):
            self.assertIn(name, guide)
        self.assertIn("include_access", guide)
        self.assertTrue((ROOT / "SYSTEMS.md").is_file())
        self.assertIn("@AGENTS.md", (self.games / "CLAUDE.md").read_text())
        self.assertIn("AGENTS.md", (self.games / "GEMINI.md").read_text())

    def test_missing_client_or_grant_and_decline_are_read_only(self):
        for flags in ((), ("--agent",), ("--agent", "--client", "codex", "--yes"),
                      ("--client", "codex", "--allow-upgrade")):
            code, said = self.px(*flags)
            self.assertEqual(code, 1, said)
            self.assertIn("--", said)
            self.assertEqual(tree(self.home), {})
        self.assertEqual(self.px("--client", "codex", ask="3")[0], 1)
        self.assertEqual(tree(self.home), {})
        self.assertEqual(self.px("--client", "codex", ask="2")[0], 0)
        self.assertEqual(connect.entry_role(entry("codex", self.games)), "worker")

    def test_two_repairs_and_explicit_upgrade(self):
        self.configured("codex", "worker")
        self.configured("claude")
        before = {p: (p.stat().st_mtime_ns, p.stat().st_ino) for p in self.games.rglob("*")}
        for _ in range(2):
            code, said = self.px("--agent", "--client", "codex")
            self.assertEqual(code, 0, said)
            self.assertIn("unchanged", said)
            self.assertIn("Expected role  worker", said)
            self.assertIn("--role worker --library-id", said)
            self.assertEqual({p: (p.stat().st_mtime_ns, p.stat().st_ino) for p in self.games.rglob("*")}, before)
        self.assertEqual(connect.entry_role(entry("claude-code", self.games)), "author")
        self.assertEqual(self.px("--client", "codex", "--role", "author", "--yes")[0], 1)
        self.assertEqual(connect.entry_role(entry("codex", self.games)), "worker")
        self.configured("codex", "author", "--allow-upgrade")
        self.assertEqual(connect.entry_role(entry("codex", self.games)), "author")

    def earlier(self, device=None):
        self.configured("codex", "worker")
        self.configured("claude")
        marker = self.games / start.MARK
        now, info = json.loads(marker.read_text())["destination_id"], self.games.stat()
        day = info.st_dev if device is None else device
        saved = hashlib.sha256(os.fsencode(self.games) + f"\0{day}:{info.st_ino}".encode()).hexdigest()[:32]
        for path in [p for p in self.games.rglob("*") if p.is_file()]:
            path.write_bytes(path.read_bytes().replace(now.encode(), saved.encode()))
        return now, saved

    def test_verifying_an_earlier_kit_before_reboot_keeps_both_clients(self):
        now, saved = self.earlier()
        before = tree(self.games)
        code, said = self.px("--agent", "--client", "codex")
        self.assertEqual(code, 0, said)
        self.assertIn(saved, said)
        after = tree(self.games)
        self.assertEqual({p for p in after if before.get(p) != after[p]}, {str(start.MARK)})
        self.assertEqual(json.loads(after[str(start.MARK)])["verified_destination"], now)
        for client in ("codex", "claude"):
            code, said = self.px("--agent", "--client", client)
            self.assertEqual(code, 0, said)
            self.assertIn(saved, said)
        self.assertEqual(tree(self.games), after)
        clone = self.tmp / "clone"
        shutil.copytree(self.games, clone)
        code, said = self.px("--agent", "--client", "codex", "--folder", clone)
        self.assertEqual(code, 1)
        self.assertIn("moved or copied", said)

    def test_an_unverifiable_library_requires_new_authority_per_client(self):
        now, saved = self.earlier(self.games.parent.stat().st_dev + 7)
        held = entry("claude-code", self.games)
        before = tree(self.games)
        scope = ("--agent", "--client", "codex", "--folder", self.games)
        for options in ((), ("--yes",), ("--role", "worker"), ("--relink-folder",),
                        ("--relink-folder", "--role", "author")):
            code, said = self.px(*scope, *options)
            self.assertEqual(code, 1, said)
            self.assertEqual(tree(self.games), before)
        code, said = self.px(*scope, "--role", "worker", "--relink-folder")
        self.assertEqual(code, 0, said)
        self.assertIn(now, said)
        self.assertEqual(entry("claude-code", self.games), held)
        marker = json.loads((self.games / start.MARK).read_text())
        self.assertEqual(marker["clients"], {"codex": "worker"})
        self.assertEqual(marker["destination_id"], now)
        self.assertNotEqual(now, saved)
        with connect.Client(held) as stale:
            stale.hello()
            with self.assertRaisesRegex(ValueError, "Cannot verify"):
                stale.tool("project_list", include_access=True)
        code, said = self.px("--agent", "--client", "claude")
        self.assertEqual(code, 1, said)
        code, said = self.px("--agent", "--client", "claude", "--role", "author", "--folder", self.games, "--relink-folder")
        self.assertEqual(code, 0, said)
        self.assertEqual(json.loads((self.games / start.MARK).read_text())["clients"],
                         {"codex": "worker", "claude-code": "author"})

    def test_relink_does_not_follow_a_different_path_or_expand_an_active_grant(self):
        self.configured("codex", "worker")
        clone = self.tmp / "other"
        shutil.copytree(self.games, clone)
        for folder in (self.games, clone):
            before = tree(folder)
            code, said = self.px("--agent", "--client", "codex", "--role", "author", "--allow-upgrade",
                                 "--relink-folder", "--folder", folder)
            self.assertEqual(code, 1, said)
            self.assertEqual(tree(folder), before)

    def test_setup_rechecks_the_folder_after_a_long_build_check(self):
        self.configured("codex", "worker")
        before = tree(self.games)

        def replace(_server):
            aside = self.tmp / "aside"
            self.games.rename(aside)
            shutil.copytree(aside, self.games)
            return True

        with patch.object(connect, "report", replace):
            code, said = self.px("--agent", "--client", "claude", "--role", "author")
        self.assertEqual(code, 1, said)
        self.assertIn("folder changed during setup", said)
        self.assertEqual(tree(self.games), before)
        self.assertEqual(tree(self.tmp / "aside"), before)

    def test_malformed_chosen_client_stops_before_any_changes(self):
        self.configured("codex", "worker")
        self.agent("claude")
        (self.games / ".mcp.json").write_bytes(b"{broken")
        before = tree(self.home)
        for flags in (("claude",), ("--agent", "--client", "claude")):
            code, said = self.px(*flags, "--role", "author")
            self.assertEqual(code, 1, said)
            self.assertIn("Claude Code setup stopped", said)
            self.assertNotIn("FOR THE AGENT", said)
            self.assertEqual(tree(self.home), before)
            self.assertFalse((self.tmp / "opened").exists())
        self.assertEqual(self.px("--agent", "--client", "codex")[0], 0)
        self.assertEqual(tree(self.home), before)

    def test_partial_write_names_files_and_stays_unusable_until_repair(self):
        # Simulate a late failure after preparing this client's entry. The marker is the final write.
        save = connect.save
        def interrupted(path, *args, **kwargs):
            if path == self.games / start.MARK:
                raise OSError("interrupted marker write")
            return save(path, *args, **kwargs)

        with patch.object(connect, "save", interrupted):
            code, text = self.px("--agent", "--client", "codex", "--role", "worker")
        self.assertEqual(code, 1)
        self.assertIn("Codex setup stopped. interrupted marker write", text)
        self.assertIn("Changed files: .codex/config.toml, AGENTS.md, CLAUDE.md, GEMINI.md", text)
        self.assertNotIn("FOR THE AGENT", text)
        self.assertFalse((self.games / start.MARK).exists())
        partial = entry("codex", self.games)
        with connect.Client(partial) as client:
            client.hello()
            with self.assertRaisesRegex(ValueError, "Cannot verify"):
                client.tool("project_list", include_access=True)
            code, text = self.px("--agent", "--client", "codex", "--yes")
            self.assertEqual(code, 0, text)
            with self.assertRaisesRegex(ValueError, "Cannot verify"):
                client.tool("project_list", include_access=True)
        with connect.Client(entry("codex", self.games)) as client:
            client.hello()
            access = client.tool("project_list", include_access=True)["access"]
        self.assertEqual(access["role"], "worker")
        self.assertNotEqual(access["library_id"], partial["env"]["PARALLAX_LIBRARY_ID"])

    def test_malformed_marker_and_duplicate_keys_are_preserved(self):
        self.configured("codex", "worker")
        for bad in (b"{", b'{"made_by":"px start","made_by":"px start"}', b'{"made_by":"px start","clients":[]}',
                    b'{"made_by":"px start"}' + b" " * 65536):
            (self.games / start.MARK).write_bytes(bad)
            before = tree(self.home)
            self.assertEqual(self.px("--agent", "--client", "codex", "--role", "author")[0], 1)
            self.assertEqual(tree(self.home), before)

    def test_upgrade_old_marker_and_worker_without_changing_the_game(self):
        self.games.mkdir()
        marker = self.games / start.MARK
        marker.parent.mkdir()
        marker.write_text('{"made_by":"px start","engine":"old"}')
        config = self.games / ".codex/config.toml"
        config.parent.mkdir()
        client = connect.CLIENTS["codex"]
        config.write_text(connect.snippet(client, client["entry"](connect.server_entry(self.games, "worker"))))
        game = self.games / "Retained"
        game.mkdir()
        (game / "note").write_text("preserved")
        code, said = self.px("--agent", "--client", "codex")
        self.assertEqual(code, 0, said)
        self.assertEqual(json.loads(marker.read_text())["clients"], {"codex": "worker"})
        self.assertEqual(tree(game), {"note": b"preserved"})

    def test_one_shot_must_match_the_current_grant_and_folder(self):
        self.configured("codex", "worker")
        self.configured("claude", "author")
        info = json.loads((self.games / start.MARK).read_text())
        def call(*args, client="codex", role="worker", library=info["library_id"], folder=None):
            return subprocess.run([ROOT/"start", "call", *args, "--client", client, "--folder", folder or self.games,
                                   "--role", role, "--library-id", library], capture_output=True, text=True, timeout=10)
        tools = call()
        self.assertEqual(tools.returncode, 0, tools.stderr)
        self.assertNotIn("project_patch", tools.stdout)
        self.assertNotIn("project_decide", tools.stdout)
        self.assertIn("project_propose", tools.stdout)
        self.assertEqual(call("project_list", "{}").stdout, '{"projects":[],"more":false}\n')
        saved = call("project_list", '{"include_access":true}')
        self.assertEqual(json.loads(saved.stdout)["access"], {"role": "worker", "session": "one-shot",
                         "library_id": info["library_id"], "destination_id": info["destination_id"]})
        clone = self.tmp / "clone"
        shutil.copytree(self.games, clone)
        with patch.dict(os.environ, {"PARALLAX_PROJECTS": str(clone)}):
            self.assertEqual(call("project_list", '{"include_access":true}').stdout, saved.stdout)
            self.assertEqual(self.px("--agent", "--client", "codex")[0], 1)
        for bad in (call(role="author"), call(folder=clone), call(library="a" * 32), call(client="claude"),
                    call("project_patch","{}"), call("project_decide","{}")):
            self.assertEqual((bad.returncode, bad.stdout), (1, ""), bad.stderr)
        for args in (["call"], ["call","project_list","{}","--folder",self.games]):
            denied = subprocess.run([ROOT/"start", *args], capture_output=True, text=True, timeout=10)
            self.assertNotEqual(denied.returncode, 0)
            self.assertFalse(denied.stdout)
        with patch.dict(os.environ, {"PARALLAX_PROPOSALS_ONLY":"1"}):
            self.assertEqual(call(client="claude", role="author").returncode, 1)
        with patch.dict(os.environ, {"PARALLAX_REVIEW_LEAD":"1"}):
            self.assertEqual(call().returncode, 1)

    def test_what_a_person_added_stays(self):
        self.configured("claude")
        self.configured()
        settings = self.games / ".mcp.json"
        doc = json.loads(settings.read_text())
        doc["mcpServers"]["mine"] = {"command": "mine"}
        doc["mcpServers"]["parallax"].update(timeout=5, args=["/old/engine/tools/parallax_mcp.py"])
        settings.write_text(json.dumps(doc))
        codex = self.games / ".codex/config.toml"
        codex.write_text('model = "x" # my own\n' + codex.read_text().replace(str(ROOT), "/old/engine"))
        notes = self.games / "AGENTS.md"
        notes.write_text("# My rules\n\n" + notes.read_text().replace("## How to work", "## Changed") + "\nAlways use blue.\n")
        # Repair one client's paths at a time. The other client must remain untouched.
        previous = codex.read_bytes()
        self.configured("claude")
        self.assertEqual(codex.read_bytes(), previous)
        self.configured()
        doc = json.loads(settings.read_text())["mcpServers"]
        self.assertEqual(doc["mine"], {"command": "mine"})
        self.assertEqual(doc["parallax"]["timeout"], 5)
        self.assertIn(str(ROOT), doc["parallax"]["args"][-1])
        self.assertTrue(codex.read_text().startswith('model = "x" # my own\n'))
        self.assertNotIn("/old/engine", codex.read_text())
        text = notes.read_text()
        self.assertTrue(text.startswith("# My rules\n") and text.endswith("\nAlways use blue.\n"))
        self.assertIn("## How to work", text)
        self.assertTrue(list(self.games.glob("AGENTS.md.before-parallax-*")))  # Files with a person's work get a copy.

    def test_a_folder_with_other_files_needs_a_yes(self):
        self.games.mkdir()
        (self.games / "thesis.txt").write_text("mine")
        for args, ask in (((), None), ((), "n"), (("--agent",), None)):
            code, said = self.px(*args, ask=ask)
            self.assertEqual(code, 1)
            self.assertIn("already has files in it", said)
            self.assertEqual(tree(self.home), {"ParallaxGames/thesis.txt": b"mine"})
        self.assertEqual(self.px("--client","codex","--role","worker",ask="y")[0], 0)
        self.assertEqual((self.games / "thesis.txt").read_text(), "mine")

    def test_a_place_that_cannot_be_written_is_named(self):
        locked = self.tmp / "locked"
        locked.mkdir(mode=0o500)
        code, said = self.px("--agent", "--client", "codex", "--role", "worker", "--folder", locked / "games")
        self.assertEqual((code, os.path.lexists(locked / "games")), (1, False))
        self.assertIn("Permission denied", said)
        self.assertIn("No settings were written", said)

    def test_another_folder_is_named_everywhere(self):
        there = self.home / "My games"
        code, said = self.px("--agent", "--client", "codex", "--role", "worker", "--folder", there)
        self.assertEqual(code, 0, said)
        self.assertFalse(self.games.exists())
        self.assertEqual(said.count("--folder"), 4)
        self.assertIn(f"--folder '{there}'", (there / "AGENTS.md").read_text())

    def test_missing_things_are_named_and_nothing_changes(self):
        def said(*args):
            code, text = self.px(*args)
            self.assertEqual(code, 1, text)
            self.assertIn("Nothing was changed", text)
            self.assertEqual(tree(self.home), {})
            self.assertFalse(self.games.exists())
            return text
        self.assertIn("Install it, sign in once", said("codex"))
        engine = self.tmp / "engine"
        (engine / "bin").mkdir(parents=True)
        with patch.object(start, "ROOT", engine):
            self.assertIn("holds only the source", said())
            for name in PROGRAMS:
                shutil.copy(ROOT / "bin" / name, engine / "bin" / name)
            (engine / "bin/play").chmod(0o644)
            self.assertIn("chmod +x", said())
            (engine / "bin/play").write_bytes(b"\x7fELF not for this machine")
            (engine / "bin/play").chmod(0o755)
            self.assertIn("Linux on a 64-bit PC", said())
        for line, words in (("libSDL3.so.0 => not found", "sudo pacman -S sdl3"),
                            ("libc.so.6: version `GLIBC_9.1' not found (required by x)", "needs? glibc 9.1")):
            (self.bin / "pacman").write_text("")
            (self.bin / "pacman").chmod(0o755)
            with patch.object(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, line, "")):
                self.assertRegex(said(), words)
        wrapper = self.tmp / "old"
        wrapper.mkdir()
        (wrapper / "python3").write_text("#!/bin/sh\nexit 1\n")
        (wrapper / "python3").chmod(0o755)
        for name in ("sh", "readlink", "dirname"):
            (wrapper / name).symlink_to((self.bin / name).resolve())
        run = subprocess.run([ROOT / "start"], env={"HOME": str(self.home), "PATH": str(wrapper)}, capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("Python 3.11 or newer", run.stderr)

    def test_named_launch_honors_the_client_without_inventing_a_game(self):
        for word, program in (("claude","claude"), ("codex","codex"), ("agy","agy"), ("gemini","gemini"),
                              ("opencode","opencode"), ("cursor","cursor-agent")):
            self.agent(program)
            with patch.object(sys, "executable", str(self.bin / "python3")):
                self.configured(word, "worker")
            run = subprocess.run([ROOT / "start", word], capture_output=True, text=True, timeout=20)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual((self.tmp / "opened").read_text().splitlines(), [str(self.games)])
            self.assertIn("Waiting for", run.stdout)
            self.assertNotIn("Say yes", run.stdout)

    def test_the_message_names_the_folder_and_changes_nothing(self):
        code, said = self.px("--message", "--folder", self.tmp / "my lib")
        self.assertEqual(code, 0)
        self.assertEqual(len(said.strip().splitlines()), 1)
        self.assertIn(str(ROOT), said)
        self.assertNotIn("--yes", said)
        self.assertIn(f"--agent --folder '{self.tmp / 'my lib'}'", said)
        self.assertEqual(list(self.home.iterdir()), [])


@unittest.skipUnless(BUILT, "Build the programs in bin/ first")
class EngineTests(Case):
    """The files of a release, alone in a folder with a space in its name."""

    def setUp(self):
        super().setUp()
        self.engine = self.tmp / "Unpacked here/parallax"
        for name in pack.REQUIRED:
            target = self.engine / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        (self.engine / "start").chmod(0o755)
        (self.engine / "bin").mkdir()
        for name in PROGRAMS:
            shutil.copy(ROOT / "bin" / name, self.engine / "bin")

    def start(self, *args, status=0, stdin="", cwd=None):
        run = subprocess.run([self.engine / "start", *map(str, args)], cwd=cwd or self.engine, input=stdin,
                             capture_output=True, text=True, timeout=240)
        self.assertEqual(run.returncode, status, run.stdout[-3000:] + run.stderr[-3000:])
        return run.stdout + run.stderr

    def test_the_written_entries_make_games_also_after_a_move(self):
        for round_ in range(2):
            for key in DEFAULT:
                flags = ("--role", "author") if round_ == 0 else ()
                self.start("--agent", "--client", key, *flags)
                server = entry(key, self.games)
                self.assertIn(str(self.engine), server["args"][-1])
                with connect.Client(server) as client:
                    client.hello()
                    access = client.tool("project_list", include_access=True)["access"]
                    self.assertEqual(access["session"], "persistent")
                    project = f"Trial{round_}_{key}"
                    client.tool("project_create", project=project, template="game", include_image=False)
                    self.assertEqual(len(client.tool("project_inspect", project=project)["instances"]), 6)
                    run = client.tool("project_playtest", project=project, styles=["expert"], seeds=1)
                    self.assertEqual(run["styles"]["expert"]["win_rate"], 100)
            if not round_:
                moved = self.tmp / "Moved/parallax 2"
                moved.parent.mkdir()
                self.engine.rename(moved)
                self.engine = moved
        for key in DEFAULT:
            self.assertNotIn("Unpacked here", str(entry(key, self.games)))
        self.assertEqual([p for p in self.home.rglob("*") if not p.is_relative_to(self.games)], [])

    def test_a_moved_worker_cannot_use_an_old_edit_after_two_repairs(self):
        self.start("--agent", "--client", "codex", "--role", "author")
        with connect.Client(entry("codex", self.games)) as original:
            original.hello()
            project = "FirstGame"
            made = original.tool("project_create", project=project, template="game", include_image=False)
            edit = dict(project=project, revision=made["revision"], include_image=False,
                        operations=[{"op": "text", "index": 0, "value": "Must not be saved"}])
            library = original.tool("project_list", include_access=True)["access"]["library_id"]
            self.start("--agent", "--client", "codex", "--role", "worker")
            with self.assertRaisesRegex(ValueError, "Cannot verify"):
                original.tool("project_patch", **edit)
        moved = self.tmp / "New kit"
        self.engine.rename(moved)
        self.engine = moved
        scope = ("--client", "codex", "--folder", self.games, "--library-id", library)
        for attempt in range(2):
            page = self.start("--agent", "--client", "codex")
            self.assertIn("Expected role  worker", page)
            if attempt:
                self.assertIn("unchanged", page)
            for role in ("worker", "author"):
                self.start("call", "project_patch", json.dumps(edit), *scope, "--role", role, status=1)
            self.start("call", "project_patch", json.dumps(edit), status=2)
            with connect.Client(entry("codex", self.games)) as worker:
                worker.hello()
                access = worker.tool("project_list", include_access=True)["access"]
                self.assertEqual((access["role"], access["library_id"]), ("worker", library))
                with self.assertRaisesRegex(ValueError, "Unknown tool"):
                    worker.tool("project_patch", **edit)
                self.assertEqual(worker.tool("project_inspect", project=project)["revision"], made["revision"])

    def test_an_agent_makes_a_game_with_nothing_but_the_command(self):
        """No connection, no window: what an agent does whose session began before the setup."""
        page = self.start("--agent", "--client", "codex", "--role", "author")
        self.assertIn("FOR THE AGENT", page)
        self.assertNotIn("\x1b", page)
        shown = re.search(r"^  (.+ call project_list '.+)$", page, re.M)[1]
        # The very line of the page works, from another folder.
        made = subprocess.run(["sh", "-c", shown], cwd="/", capture_output=True, text=True, timeout=120)
        self.assertEqual(made.returncode, 0, made.stderr)
        verified = json.loads(made.stdout)["access"]
        self.assertEqual(verified["session"], "one-shot")
        self.assertEqual(verified["role"], "author")
        scope = ["--client", "codex", "--folder", self.games, "--role", "author", "--library-id", verified["library_id"]]

        def call(tool, stdin=None, status=0, **args):
            text = json.dumps(args)
            return self.start("call", tool, "-" if stdin else text, *scope, stdin=text if stdin else "", status=status, cwd="/")
        game = json.loads(call("project_create", project="FirstGame", template="game", include_image=False).splitlines()[0])
        self.assertIn("FirstGame", call("project_list"))
        seen = json.loads(call("project_inspect", project="FirstGame"))
        self.assertEqual(seen["revision"], game["revision"])
        changed = json.loads(call("project_patch", stdin=True, project="FirstGame", revision=seen["revision"], include_image=False,
                                  operations=[{"op": "text", "index": 0, "value": "First light"}]).splitlines()[0])
        said = call("project_patch", project="FirstGame", revision=seen["revision"], status=1,
                    operations=[{"op": "text", "index": 0, "value": "Too late"}])
        self.assertIn("nspect", said)  # The same conflict as over the connection.
        run = json.loads(call("project_playtest", project="FirstGame", styles=["expert"], seeds=1).splitlines()[0])
        self.assertTrue(run["winnable"])
        out = json.loads(call("project_export", project="FirstGame", revision=changed["revision"]).splitlines()[0])
        self.assertTrue(os.access(self.games / out["player"], os.X_OK))
        picture = re.search(r"^Picture: (.+)$", call("project_preview", project="FirstGame"), re.M)[1]
        self.assertEqual(Path(picture).read_bytes()[:4], b"\x89PNG")
        self.assertIn("project_patch", self.start("call", *scope))
        self.assertIn('"revision"', self.start("call", "project_patch", *scope))
        for name in ("water", "bodies", "joints", "crowd", "streaming", "figure", "atmosphere", "ground"):
            call("project_inspect", project="FirstGame", operation=name)
        self.assertIn("not a JSON object", self.start("call", "project_list", "{", *scope, status=1))
        self.assertIn("There is no tool", self.start("call", "nothing", *scope, status=1))
        self.assertIn(f"Looked in {self.games}", call("project_inspect", project="Elsewhere", status=1))
        self.assertEqual(list(self.home.iterdir()), [self.games])


if __name__ == "__main__":
    unittest.main()
