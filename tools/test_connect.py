"""px connect. Every settings file here is invented and lives in a temporary home folder."""
import contextlib
import io
import json
import os
from pathlib import Path
import random
import shlex
import stat
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import connect
import project_mcp
import px

PLAY = ROOT / "bin/play"
GL = os.environ.get("PARALLAX_MCP_GL_TEST") == "1"
BROWSER = {k: os.environ[k] for k in ("PARALLAX_CHROME", "PARALLAX_PLAYWRIGHT") if os.environ.get(k)}
WRITABLE = [k for k, c in connect.CLIENTS.items() if c.get("home") and c.get("format") != "yaml"]
FOLDERS = [k for k, c in connect.CLIENTS.items() if c.get("folder")]


def read(client, text):
    return tomllib.loads(text) if client.get("format") == "toml" else connect.parse(text)[0]


@unittest.skipUnless(os.name == "posix", "Project tools need a POSIX host")
class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home, self.library = self.tmp / "home", self.tmp / "My games"
        self.home.mkdir()
        self.library.mkdir()
        clean = {k: v for k, v in os.environ.items() if not k.startswith("PARALLAX_") and k not in connect.KEEP}
        self.enterContext(patch.dict(os.environ, {**clean, "HOME": str(self.home)}, clear=True))
        self.assertEqual(Path.home(), self.home)  # Never the home folder of the person who runs this.

    def px(self, *args):
        """Run px in this process. Returns its exit code and everything it printed."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), patch.object(sys, "stdin", io.StringIO()):
            try:
                code = px.main(["connect", "--projects", str(self.library), *map(str, args)])
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue()

    def files(self):
        return {p.relative_to(self.tmp): p.read_bytes() for p in self.tmp.rglob("*") if p.is_file()}


class PrintTests(Case):
    def test_every_format_carries_the_same_command(self):
        server = connect.server_entry(self.library)
        self.assertEqual(server["args"][-1], str(ROOT / "tools/parallax_mcp.py"))
        for key, client in connect.CLIENTS.items():
            with self.subTest(key):
                text = connect.snippet(client, client["entry"](server))
                if client.get("format") == "yaml":
                    for line in (f"    cmd: {json.dumps(server['command'])}", f"    args: {json.dumps(server['args'])}",
                                 f"      PARALLAX_PROJECTS: {json.dumps(str(self.library))}"):
                        self.assertIn(line, text.splitlines())
                    continue
                entry = connect.lookup(read(client, text), (*client["keys"], "parallax"))
                command = entry["command"] if isinstance(entry["command"], list) else [entry["command"], *entry["args"]]
                self.assertEqual(command, [server["command"], *server["args"]])
                self.assertEqual(entry.get("env", entry.get("environment")), server["env"])
                if client.get("command"):
                    run = shlex.split(shlex.join(client["command"](server)))
                    self.assertTrue(server["command"] in run or server["command"] == json.loads(run[-1])["command"])

    def test_printing_opens_and_changes_nothing(self):
        for key in WRITABLE:
            path = self.home / connect.CLIENTS[key]["home"][0]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("secret-token")
        before = self.files()
        with patch.object(connect, "current", side_effect=AssertionError("opened")), \
                patch.object(connect, "save", side_effect=AssertionError("written")):
            code, said = self.px()
        self.assertEqual(code, 0)
        self.assertNotIn("secret", said)
        for client in connect.CLIENTS.values():
            self.assertIn(client["name"], said)
            self.assertIn(client["source"], said)
        self.assertEqual(self.files(), before)

    def test_roles_paths_and_mistakes(self):
        self.assertIn('"PARALLAX_PROPOSALS_ONLY": "1"', self.px("cursor", "--role", "worker")[1])
        self.assertIn('"PARALLAX_REVIEW_LEAD": "1"', self.px("cursor", "--role", "lead")[1])
        for args, message in ((("emacs",), "px knows: claude-code"), (("codex", "--check"), "Use one of"),
                              (("codex", "--yes"), "belong to --write"), (("--write", "nothing"), "Unknown client")):
            code, said = self.px(*args)
            self.assertNotEqual(code, 0)
            self.assertIn(message, said)
        # Several clients replace ${NAME} inside these strings.
        with self.assertRaisesRegex(ValueError, "misread this path"):
            connect.server_entry(self.tmp / "a${HOME}b")
        self.assertIn("mkdir -p", connect.library_note(connect.server_entry(self.tmp / "none yet")))
        (self.tmp / "link").symlink_to(self.library)
        self.assertIn("behind a link", connect.library_note(connect.server_entry(self.tmp / "link")))


class WriteTests(Case):
    def test_a_new_file_and_a_second_run(self):
        for key in WRITABLE:
            with self.subTest(key):
                client = connect.CLIENTS[key]
                code, said = self.px("--write", key, "--yes")
                self.assertEqual(code, 0, said)
                path = self.home / client["home"][0]
                entry = connect.lookup(read(client, path.read_text()), (*client["keys"], "parallax"))
                self.assertEqual(entry, client["entry"](connect.server_entry(self.library)))
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                before = self.files()
                self.assertIn("Nothing to change", self.px("--write", key, "--yes")[1])
                self.assertEqual(self.files(), before)

    def test_a_project_folder_can_have_its_own_file(self):
        folder = self.tmp / "work"
        folder.mkdir()
        for key in FOLDERS:
            code, said = self.px("--write", key, "--folder", folder, "--yes")
            self.assertEqual(code, 0, said)
            client = connect.CLIENTS[key]
            self.assertTrue(connect.lookup(read(client, (folder / client["folder"][0]).read_text()), (*client["keys"], "parallax")))
        self.assertEqual(list(self.home.iterdir()), [])

    def test_everything_else_in_the_file_stays(self):
        old = """// my settings
{
    "theme": "dark", /* keep */
    "context_servers": {
        // the one I use at work
        "other": {"command": "x", "env": {"TOKEN": "s3cret"},},
    },
    "last": [1, 2.50, "\\u00e9"], // end
}
"""
        path = self.home / ".config/zed/settings.json"
        path.parent.mkdir(parents=True)
        path.write_text(old)
        path.chmod(0o640)
        code, said = self.px("--write", "zed", "--yes")
        self.assertEqual(code, 0, said)
        self.assertNotIn("s3cret", said)
        new = path.read_text()
        at, end = new.index('        "parallax": {'), new.index('    },\n    "last"')
        self.assertEqual(new[:at] + new[end:], old)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        backup, = path.parent.glob("settings.json.before-parallax-*")
        self.assertEqual((backup.read_text(), stat.S_IMODE(backup.stat().st_mode)), (old, 0o640))
        self.assertIn(str(backup), said)
        # Changing the role is separate from agreeing to a write.
        path.write_text(new.replace('"parallax": {', '"parallax": {"mine": true,'))
        self.library = self.tmp
        self.px("--write", "zed", "--yes", "--role", "worker")
        entry = connect.parse(path.read_text())[0]["context_servers"]["parallax"]
        self.assertTrue(entry["mine"])
        self.assertEqual(entry["env"], {"PARALLAX_PROJECTS": str(self.tmp), "PARALLAX_PROPOSALS_ONLY": "1"})
        before = self.files()
        self.assertEqual(self.px("--write", "zed", "--yes")[0], 0)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.px("--write", "zed", "--yes", "--role", "author")[0], 0)
        entry = connect.parse(path.read_text())[0]["context_servers"]["parallax"]
        self.assertEqual(entry["env"], {"PARALLAX_PROJECTS": str(self.tmp)})

    def test_repair_preserves_each_role_after_a_move(self):
        for key in ("codex", "claude-code", "opencode"):
            client = connect.CLIENTS[key]
            field = "environment" if key == "opencode" else "env"
            for role in ("worker", "lead", "author"):
                with self.subTest(key=key, role=role):
                    folder = self.tmp / (key + role)
                    path = folder / client["folder"][0]
                    path.parent.mkdir(parents=True)
                    server = connect.server_entry(self.library, role)
                    server["args"][-1] = "/old/engine/tools/parallax_mcp.py"
                    server["env"]["CUSTOM"] = "stay"
                    server["env"].setdefault("PARALLAX_REVIEW_LEAD", "0")
                    path.write_text(connect.snippet(client, client["entry"](server)))
                    args = ("--write", key, "--folder", folder, "--yes")
                    code, said = self.px(*args)
                    self.assertEqual(code, 0, said)
                    entry = connect.saved_entry(client, path.read_text())
                    self.assertEqual(connect.entry_role(entry), role)
                    self.assertEqual(entry[field], server["env"])
                    self.assertIn(str(ROOT / "tools/parallax_mcp.py"), entry.get("args", entry["command"]))
                    before = self.files()
                    self.assertIn("Nothing to change", self.px(*args)[1])
                    self.assertEqual(self.files(), before)

    def test_absent_and_ambiguous_access(self):
        client = connect.CLIENTS["cursor"]
        for text in ("", "{}", '{"mcpServers":{"other":{}}}'):
            self.assertIsNone(connect.saved_entry(client, text))
        self.assertIsNone(connect.entry_role(None))
        worker = {"PARALLAX_PROPOSALS_ONLY": "1"}
        for bad in (None, 1, [], {"env": None}, {"env": ["flag"]}, {"env": {"CUSTOM": False}},
                    {"environment": worker}, {"envs": worker}, {"env": {}, "environment": worker},
                    {"env": {**worker, "PARALLAX_REVIEW_LEAD": "1"}}, {"env": {"PARALLAX_REVIEW_LEAD": "yes"}},
                    {"env": {"PARALLAX_PROPOSALS_ONLY": 1}}, {"env": {"PARALLAX_PROPOSALS_ONLY": "true"}}):
            with self.subTest(bad=bad):
                path = self.tmp / "settings.json"
                text = json.dumps({"mcpServers": {"parallax": bad}})
                path.write_text(text)
                with self.assertRaises(ValueError):
                    connect.saved_entry(client, text)
                for role in ((), ("--role", "author")):
                    code, said = self.px("--write", "cursor", "--config", path, "--yes", *role)
                    self.assertEqual(code, 1, said)
                    self.assertIn("was not changed", said)
                    self.assertNotIn("PARALLAX_PROJECTS", said)
                    self.assertEqual(path.read_text(), text)
        self.assertEqual(len(self.files()), 1)

    def test_managed_repair_keeps_its_client_and_library(self):
        for key in ("codex", "opencode"):
            with self.subTest(key=key):
                client = connect.CLIENTS[key]
                path = self.library / client["folder"][0]
                path.parent.mkdir(parents=True, exist_ok=True)
                server = connect.server_entry(self.library, "worker")
                server["args"][-1] = "/old/engine/tools/parallax_mcp.py"
                binding = {"PARALLAX_CLIENT": key, "PARALLAX_LIBRARY_ID": "a" * 32, "PARALLAX_DESTINATION_ID": "b" * 32}
                server["env"].update(binding)
                path.write_text(connect.snippet(client, client["entry"](server)))
                args = ("--write", key, "--folder", self.library, "--yes")
                self.assertEqual(self.px(*args)[0], 0)
                entry = connect.saved_entry(client, path.read_text())
                self.assertEqual(connect.entry_role(entry), "worker")
                self.assertEqual(entry[client.get("env_field", "env")], server["env"])
                before = self.files()
                code, said = self.px(*args, "--role", "lead")
                self.assertEqual(code, 1, said)
                self.assertIn("separate manual connection", said)
                self.assertEqual(self.files(), before)
                code, said = self.px(*args, "--role", "author")
                self.assertEqual(code, 0, said)
                setup = f"./start --agent --client {key} --folder {shlex.quote(str(self.library))}"
                self.assertIn(f"{setup} --role author --allow-upgrade", said)
                entry = connect.saved_entry(client, path.read_text())
                self.assertEqual(connect.entry_role(entry), "author")
                self.assertEqual(entry[client.get("env_field", "env")], {**binding, "PARALLAX_PROJECTS": str(self.library)})
                code, said = self.px(*args, "--role", "worker")
                self.assertEqual(code, 0, said)
                self.assertIn(f"{setup} --role worker", said)
                self.assertNotIn("--allow-upgrade", said)
                before = self.files()
                code, said = self.px(*args, "--projects", self.tmp)
                self.assertEqual(code, 1, said)
                self.assertIn(f"./start --agent --client {key} --folder {shlex.quote(str(self.tmp))}", said)
                self.assertEqual(self.files(), before)

    def test_incomplete_or_wrong_client_binding_stops_repair(self):
        client = connect.CLIENTS["codex"]
        path = self.library / client["folder"][0]
        path.parent.mkdir()
        for binding in ({"PARALLAX_CLIENT": "codex"},
                        {"PARALLAX_CLIENT": "cursor", "PARALLAX_LIBRARY_ID": "a" * 32, "PARALLAX_DESTINATION_ID": "b" * 32}):
            server = connect.server_entry(self.library, "worker")
            server["env"].update(binding)
            path.write_text(connect.snippet(client, client["entry"](server)))
            before = self.files()
            code, said = self.px("--write", "codex", "--folder", self.library, "--yes", "--role", "author")
            self.assertEqual(code, 1, said)
            self.assertIn("./start --agent --client codex", said)
            self.assertEqual(self.files(), before)

    def test_redirected_input_or_output_never_prompts(self):
        for tty_in, tty_out in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(stdin=tty_in, stdout=tty_out), contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(sys.stdin, "isatty", return_value=tty_in), \
                    patch.object(sys.stdout, "isatty", return_value=tty_out), \
                    patch("builtins.input", return_value="no") as prompt:
                self.assertEqual(connect.write("cursor", connect.server_entry(self.library)), 1)
                self.assertEqual(prompt.called, tty_in and tty_out)
                self.assertFalse(self.files())

    def test_toml_keeps_its_comments_and_tables(self):
        old = """# mine
model = "m"   # chosen

[mcp_servers.other]
command = "x"

[mcp_servers.parallax]  # an old one
command = "gone"
[mcp_servers.parallax.env]
MINE = "1"

# about the profile
[profiles.fast]
model = "f"
"""
        path = self.home / ".codex/config.toml"
        path.parent.mkdir()
        path.write_text(old)
        self.assertEqual(self.px("--write", "codex", "--yes")[0], 0)
        new = path.read_text()
        start, end = old.index("[mcp_servers.parallax]"), old.index("\n# about")
        self.assertTrue(new.startswith(old[:start]) and new.endswith(old[end:]), new)
        doc = tomllib.loads(new)
        self.assertEqual(doc["mcp_servers"]["parallax"]["env"], {"MINE": "1", "PARALLAX_PROJECTS": str(self.library)})
        self.assertEqual({**doc, "mcp_servers": doc["mcp_servers"]["other"]},
                         {**tomllib.loads(old), "mcp_servers": tomllib.loads(old)["mcp_servers"]["other"]})

    def test_nothing_is_written_without_a_yes(self):
        before = self.files()
        code, said = self.px("--write", "cursor")
        self.assertEqual(code, 1)
        self.assertIn("Add --yes", said)
        server = connect.server_entry(self.library)
        for answer, written in (("", 1), ("no", 1), ("y", 0)):
            self.assertEqual(self.files(), before)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(connect.write("cursor", server, ask=lambda _: answer), written)
        self.assertNotEqual(self.files(), before)

    def test_files_px_does_not_understand_stay_untouched(self):
        path = self.tmp / "settings.json"
        for text in ('{"a": 1,, }', "[1]", '{"mcpServers": 5}', '{"a": 1, "a": 2}', "{", '{"a": 1} x', b"\xe9",
                     '{"mcpServers": ["x"]}', "[" * 5000):
            text = text if isinstance(text, bytes) else text.encode()
            path.write_bytes(text)
            code, said = self.px("--write", "cursor", "--config", path, "--yes")
            self.assertNotEqual(code, 0, text[:20])
            self.assertIn("was not changed", said)
            self.assertIn("try again", said)
            self.assertEqual(path.read_bytes(), text)
        for text in ("a = ", "[mcp_servers]\nparallax = 5\n", "mcp_servers = 3\n", 'mcp_servers = {other = {command = "x"}}\n',
                     "[mcp_servers.parallax.env]\nPARALLAX_PROPOSALS_ONLY = true\n"):
            path.write_text(text)
            code, said = self.px("--write", "codex", "--config", path, "--yes")
            self.assertNotEqual(code, 0, text)
            self.assertEqual(path.read_text(), text)
        self.assertEqual({p.name for p in self.tmp.iterdir()}, {"home", "My games", "settings.json"})

    def test_a_file_that_changes_meanwhile_wins(self):
        path = self.home / ".cursor/mcp.json"
        path.parent.mkdir()
        path.write_text("{}")

        def change(_):
            path.write_text('{"new": 1}')
            return "y"
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "changed in the meantime"):
            connect.write("cursor", connect.server_entry(self.library), ask=change)
        self.assertEqual(path.read_text(), '{"new": 1}')
        self.assertEqual([p.name for p in path.parent.iterdir() if p.name.startswith(".")], [])

    def test_a_link_into_dotfiles_stays_a_link(self):
        real = self.tmp / "dotfiles.json"
        real.write_text("{}")
        link = self.home / ".gemini/settings.json"
        link.parent.mkdir()
        link.symlink_to(real)
        self.assertEqual(self.px("--write", "gemini", "--yes")[0], 0)
        self.assertTrue(link.is_symlink())
        self.assertIn("parallax", json.loads(real.read_text())["mcpServers"])

    def test_clients_without_a_file_for_px_say_what_to_do(self):
        for key, part in (("claude-code", "its own command above, or --folder"), ("vscode", "--folder DIR"),
                          ("goose", "does not edit YAML"), ("stdio", "--config FILE")):
            code, said = self.px("--write", key, "--yes")
            self.assertNotEqual(code, 0)
            self.assertIn(part, said)
        self.assertEqual(self.files(), {})

    def test_random_files_keep_every_token(self):
        rng = random.Random(4)

        def pad():
            return rng.choice(["", " ", "\n", "\n  ", "\t", " // c, { \"x\n", "/* } , */", "\r\n"])

        def value(depth):
            kind = rng.randrange(6 if depth < 3 else 4)
            if kind < 4:
                return rng.choice(['"a\\"b"', "1.50", "true", "null", '"// no"', '"\u00e9 ]"', "-3e2"])
            items = [(f'"k{i}"{pad()}:{pad()}' if kind == 4 else "") + value(depth + 1) for i in range(rng.randrange(4))]
            inside = f"{pad()},{pad()}".join(items) + (rng.choice(["", ","]) if items else "")
            return "{["[kind - 4] + pad() + inside + pad() + "}]"[kind - 4]

        def tokens(text):
            return [m[0].strip() for m in connect.TOKEN.finditer(text) if m[0].strip()]
        server, client = connect.server_entry(self.library), connect.CLIENTS["opencode"]
        for _ in range(1500):
            ours = rng.choice(["", '"mcp": {},', '"mcp": {"servers": {}},', '"mcp": {"servers": {"other": 1, }},',
                               '"mcp": {"servers": {"parallax": {"old": [1]}, "z": 2}},'])
            old = pad() + "{" + pad() + ours + pad() + '"k":' + value(0) + pad() + rng.choice(["", ","]) + pad() + "}" + pad()
            new, _, after = connect.edited(client, old, server)
            doc = connect.parse(new)[0]
            self.assertEqual(doc["mcp"]["servers"]["parallax"], after)
            self.assertEqual(doc["k"], connect.parse(old)[0]["k"])
            if '"old"' not in ours:
                rest = iter(tokens(new))
                self.assertTrue(all(t in rest for t in tokens(old)), old)


class TryTests(Case):
    @unittest.skipUnless(PLAY.is_file(), "Build bin/play")
    def test_the_check_says_what_works_and_what_to_install(self):
        """The server really starts, with the few variables that a client passes on."""
        before = self.files()
        with patch.object(connect, "desktop_needs", lambda: ["a release"]), \
                patch.object(connect, "browser_needs", lambda: ["Chrome", "Node.js"]), \
                patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1", PYTHONPATH="/nowhere"):
            code, said = self.px("--check")
        self.assertEqual(code, 1, said)  # A new project is drawn once, so the desktop player is not optional.
        lines = [line for line in said.splitlines() if line.startswith(("works", "missing", "optional"))]
        self.assertEqual([line.split()[0] for line in lines], ["works"] * 4 + ["missing", "optional"], said)
        self.assertIn(f"offers {len(project_mcp.TOOLS)} tools", lines[0])
        self.assertIn("0 projects", lines[1])
        self.assertIn("install a release", lines[4])
        self.assertIn("install Chrome, and Node.js", lines[5])
        self.assertIn("cannot make games here yet", said)
        self.assertEqual(self.files(), before)

    def test_a_missing_browser_does_not_look_like_a_failure(self):
        rows = [(True, True, "Making games", "played"), (False, False, "Browser preview", "install Chrome")]
        with patch.object(connect, "trial", lambda _: rows):
            code, said = self.px("--check")
        self.assertEqual(code, 0)
        self.assertIn("optional Browser preview", said)
        self.assertIn("Without the browser preview everything else works.", said)
        self.assertIn("Engine checked", said)
        self.assertNotIn("Ready", said)

    def test_a_server_that_does_not_start_is_named(self):
        for command, message in ((["/nowhere/python3"], "No such file"),
                                 ([sys.executable, "-c", "raise SystemExit('no luck')"], "no luck"),
                                 ([sys.executable, "-c", "print('hello'); input()"], "")):
            server = {**connect.server_entry(self.library), "command": command[0], "args": command[1:]}
            (works, needed, title, words), = connect.trial(server)
            self.assertEqual((works, needed, title), (False, True, "Server"))
            self.assertIn(message, words)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(connect.try_it(server), 1)
        self.assertIn("cannot make games here yet", said.getvalue())

    def test_what_the_browser_preview_needs(self):
        with patch.dict(os.environ, PATH=str(self.tmp)):
            needs = " ".join(connect.browser_needs())
        self.assertIn("Node.js 22.7", needs)
        self.assertIn("Chrome or Chromium", needs)
        node = self.tmp / "node"
        node.write_text("#!/bin/sh\necho v18.2.0\n")
        node.chmod(0o755)
        with patch.dict(os.environ, PATH=f"{self.tmp}:/bin:/usr/bin"):
            self.assertIn("this is v18.2.0", connect.browser_needs()[0])

    @unittest.skipUnless(GL and PLAY.is_file() and (ROOT / "bin/parallax").is_file(), "Set PARALLAX_MCP_GL_TEST=1 with built players")
    def test_the_check_draws_with_the_real_players(self):
        """The server gets no DISPLAY here, like under most clients. Chrome once found no WebGL 2 then."""
        with patch.dict(os.environ, BROWSER):
            rows = {title: (works, words) for works, _, title, words in connect.trial(connect.server_entry(self.library))}
        self.assertEqual(rows["Desktop player"], (True, "drew a frame of that game off-screen"))
        if "PARALLAX_PLAYWRIGHT" in BROWSER:
            self.assertEqual(rows["Browser preview"], (True, "drew a frame of that game in Chrome"))


if __name__ == "__main__":
    unittest.main()
