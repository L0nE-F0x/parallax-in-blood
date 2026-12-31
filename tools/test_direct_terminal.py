"""Drive the real Linux launcher up to the access decision in a disposable home."""
import json
import os
from pathlib import Path
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

if sys.platform.startswith("linux"):
    import fcntl
    import termios

ROOT = Path(__file__).resolve().parents[1]
BUILT = all((ROOT / "bin" / program).is_file() for program in ("play", "parallax", "forge", "character", "sound"))
CSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
CHOOSE = b"Agent number ["
ACCESS = b"Access [1, 2, 3]"


@unittest.skipUnless(sys.platform.startswith("linux") and BUILT, "Build the Linux kit first")
class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for cmd in ("python3", "sh", "readlink", "dirname"):
            (self.bin / cmd).symlink_to(Path(shutil.which(cmd)).resolve())
        for cmd in ("claude", "codex"):
            path = self.bin / cmd
            path.write_text("#!/bin/sh\nexit 91\n")  # A cancelled setup must never launch a client.
            path.chmod(0o700)
        self.folder = self.home / "My Games"

    def launch(self, *args, steps=(), size=(24, 80), pipe=None, status=1, **env):
        """Send keys only after seeing each cue. Keep any input pipe open to detect blocking reads."""
        def files():
            return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.home.rglob("*")}

        baseline = files()
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        termios.tcsetwinsize(slave, size)
        before = termios.tcgetattr(slave)
        settings = dict(HOME=str(self.home), TMPDIR=str(self.tmp), PATH=str(self.bin), LC_ALL="C.UTF-8",
                        TERM="xterm-256color", SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy")
        settings.update(env)

        def foreground():
            os.setsid()
            fcntl.ioctl(1 if pipe == "in" else 0, termios.TIOCSCTTY, 0)
            signal.signal(signal.SIGINT, signal.SIG_DFL)

        command = [ROOT / "start", *args, "--folder", self.folder]
        output = b""
        with subprocess.Popen(command, cwd=self.tmp, env=settings, preexec_fn=foreground, stderr=slave,
                              stdin=subprocess.PIPE if pipe == "in" else slave,
                              stdout=subprocess.PIPE if pipe == "out" else slave) as process:
            try:
                for cue, keys in steps:
                    at = len(output)
                    deadline = time.monotonic() + 6
                    while cue not in CSI.sub(b"", output[at:]):
                        remaining = max(0, deadline - time.monotonic())
                        self.assertTrue(select.select([master], [], [], remaining)[0], (cue, output[-600:]))
                        output += os.read(master, 8192)
                    os.write(master, keys)
                process.wait(timeout=6)
                if process.stdout:
                    output += process.stdout.read()
                while select.select([master], [], [], 0)[0]:
                    output += os.read(master, 8192)
            finally:
                if process.poll() is None:
                    process.kill()
        self.assertEqual(process.returncode, status, output[-600:])
        self.assertNotIn(b"Traceback", output)
        self.assertEqual(before, termios.tcgetattr(slave))
        self.assertGreaterEqual(output.rfind(b"\033[?25h"), output.rfind(b"\033[?25l"))
        self.assertGreaterEqual(output.rfind(b"\033[?2004l"), output.rfind(b"\033[?2004h"))
        self.assertEqual(files(), baseline)
        return output.replace(b"\r\n", b"\n")

    def test_arrows_choose_a_client_and_escape_returns_to_the_chooser(self):
        output = self.launch(steps=[(CHOOSE, b"\033[B\r"), (ACCESS, b"\033"), (CHOOSE, b"q")])
        screen = CSI.sub(b"", output)
        self.assertRegex(screen, rb"Agent +Codex")
        self.assertIn(b"Agent number [2]", screen.split(ACCESS)[-1])
        self.assertIn(b"Decline", screen)
        self.assertIn(b"My Games", screen)

    def test_enter_alone_never_grants_edit_access(self):
        self.launch(steps=[(CHOOSE, b"\r"), (ACCESS, b"\r"), (ACCESS, b"q")])

    def test_bracketed_paste_cannot_choose_edit_access(self):
        pasted = b"\033[200~1\r\033[201~"
        result = self.launch("codex", steps=[(ACCESS, pasted + b"q")], PARALLAX_PROPOSALS_ONLY="1")
        self.assertIn(b"\033[?2004h", result)
        self.assertIn(b"Cancelled", result)

    def test_folder_consent_and_enter_cannot_widen_a_worker(self):
        settings = self.folder / ".codex/config.toml"
        settings.parent.mkdir(parents=True)
        settings.write_text('[mcp_servers.parallax.env]\nPARALLAX_PROPOSALS_ONLY = "1"\n'
                            f'PARALLAX_PROJECTS = {json.dumps(str(self.folder))}\n')
        self.launch("--client", "codex", "--role", "author", "--yes",
                    steps=[(b"Allow direct edits here?", b"\r")])

    def test_cancel_at_permission_choice_restores_the_terminal(self):
        for key in (b"q", b"\x04", b"\x03"):
            with self.subTest(key=key):
                output = self.launch("codex", steps=[(ACCESS, key)], NO_COLOR="1")
                self.assertNotRegex(output, rb"\x1b\[[0-9;]*m")
                self.assertIn(b"Codex", output)

    def test_plain_numbered_decline_at_narrow_width_and_on_request(self):
        for args, size, term in [((), (18, 44), "dumb"), ((), (18, 44), "xterm"),
                                 (("--plain",), (24, 80), "xterm")]:
            with self.subTest(args=args, size=size, term=term):
                output = self.launch(*args, size=size, TERM=term, steps=[(CHOOSE, b"2\n"), (ACCESS, b"3\n")])
                self.assertNotIn(b"\033", output)
                self.assertRegex(output, rb"Agent +Codex")
                self.assertIn(b"Propose changes", output)
                self.assertIn(b"Edit games", output)

    def test_narrow_access_shows_the_end_of_a_long_folder_name(self):
        self.folder = self.home / ("An agent's " + "unbroken" * 12 + " folder")
        screen = self.launch("--client", "codex", size=(18, 44), TERM="dumb",
                             steps=[(ACCESS, b"3\n")]).split(ACCESS)[0]
        self.assertIn(b"".join(bytes(self.folder).split()), b"".join(screen.split()))
        self.assertLessEqual(max(map(len, screen.splitlines())), 44)

    def test_ascii_shell_has_a_line_based_fallback(self):
        # -I ignores PYTHONIOENCODING, so force an ASCII interpreter even on a UTF-8 host.
        python = self.bin / "python3"
        executable = shlex.quote(str(python.resolve()))
        python.unlink()
        python.write_text(f'#!/bin/sh\nexec {executable} -X utf8=0 "$@"\n')
        python.chmod(0o700)
        output = self.launch("--client", "codex", LC_ALL="C", steps=[(ACCESS, b"3\n")])
        self.assertTrue(output.isascii())
        self.assertNotIn(b"\033", output)

    def test_a_pipe_on_either_side_never_waits_for_input(self):
        for stream in ("in", "out"):
            with self.subTest(stream=stream):
                output = self.launch("--client", "codex", pipe=stream)
                self.assertIn(b"--role", output)
                self.assertNotIn(b"\033", output)

    def test_machine_routes_ignore_an_interactive_terminal(self):
        message = self.launch("--message", status=0)
        self.assertEqual(message, self.launch("--message", status=0, pipe="out"))
        self.assertEqual(len(message.splitlines()), 1)
        self.assertIn(shlex.quote(str(self.folder)).encode(), message)
        self.assertNotIn(b"\033", message)
        for args, status in [(("--agent", "--client", "codex"), 1), (("call", "project_list", "{}"), 2)]:
            with self.subTest(args=args):
                output = self.launch(*args, status=status)
                self.assertIn(b"--role", output)
                self.assertNotIn(b"\033", output)


if __name__ == "__main__":
    unittest.main()
