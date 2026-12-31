"""Keyboard and line input for interactive setup. The renderer has no I/O or authority."""
from contextlib import contextmanager
import os
import select
import signal
import sys
import termios
import tty

if __package__:
    from . import direct_terminal
else:
    import direct_terminal


class Cancelled(Exception):
    """No settings have been written at any of the prompts."""


class Back(Exception):
    """Return from access to the agent list."""


@contextmanager
def keys(fd):
    """Keep signal handling and restore this terminal before running any checks or clients."""
    saved = termios.tcgetattr(fd)
    handlers = {}
    try:
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGTSTP):
            handlers[sig] = signal.signal(sig, signal.default_int_handler)
        tty.setcbreak(fd, termios.TCSANOW)
        # Do not interpret pasted text as a series of access decisions.
        print("\033[?2004h", end="", flush=True)
        yield
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSANOW, saved)
            print("\033[?2004l", end="", flush=True)
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)


def read_key(fd):
    byte = os.read(fd, 1)
    if byte in (b"", b"\x03", b"\x04"):
        raise EOFError
    if byte != b"\x1b":
        return byte.decode("ascii", errors="ignore").lower()
    if not select.select([fd], [], [], .08)[0]:
        return "b"
    if os.read(fd, 1) in (b"[", b"O"):
        # Consume the complete cursor sequence including any modifier digits.
        code = b""
        while len(code) < 32 and select.select([fd], [], [], .08)[0]:
            final = os.read(fd, 1)
            if not final:
                raise EOFError
            code += final
            if b"@" <= final <= b"~":
                if code in (b"200~", b"201~"):
                    return "paste" if code == b"200~" else "end-paste"
                return {b"A": "up", b"B": "down", b"C": "down", b"D": "up"}.get(final, "")
    return ""


class Terminal:
    def __init__(self, games, plain):
        term = os.environ.get("TERM", "").lower()
        columns, rows = os.get_terminal_size(sys.stdout.fileno())
        self.folder = str(games)
        self.width = columns or 80
        self.plain = (plain or term in ("", "dumb") or self.width < 60 or 0 < rows < 20
                      or (sys.stdout.encoding or "").lower() not in ("utf-8", "utf8"))
        self.color = (not self.plain and "NO_COLOR" not in os.environ and
                      ("256color" in term or os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit")))
        self.clients = []
        self.agent = 0

    def show(self, stage, client="", role="", selected=None):
        body = direct_terminal.render(stage, folder=self.folder, clients=self.clients, client=client, role=role,
                                      width=self.width, plain=self.plain, color=self.color, selected=selected)
        print(body)
        return body.count("\n") + 1

    def choose(self, labels):
        self.clients = labels
        self.agent = self.menu("choose", len(labels), self.agent)
        return self.agent

    def access(self, client, previous):
        roles = ("author", "worker", None)
        selected = roles.index(previous) if previous else None
        index = self.menu("access", len(roles), selected, client, previous or "")
        if roles[index] is None:
            raise Cancelled
        return roles[index]

    def menu(self, stage, count, selected, client="", role=""):
        # Never preselect a new grant. Enter can keep a previous role or accept an explicit choice.
        def prompt():
            if stage == "choose":
                return f"Agent number [{selected + 1}] or q to cancel > "
            return "Access [1, 2, 3] > "

        def back():
            if stage == "access" and self.clients:
                raise Back
            raise Cancelled

        if self.plain:
            self.show(stage, client, role, selected)
            while True:
                answer = input(prompt()).strip().lower()
                if answer in ("b", "\x1b"):
                    back()
                if answer == "q":
                    raise Cancelled
                if not answer and selected is not None:
                    return selected
                if answer in map(str, range(1, count + 1)):
                    return int(answer) - 1
                print("Choose a number or q to cancel.")

        fd = sys.stdin.fileno()
        with keys(fd):
            pasting = False
            lines = 0
            try:
                while True:
                    if lines:
                        print(f"\r\033[{lines}A\033[J", end="")
                    lines = self.show(stage, client, role, selected)
                    print("Arrows or number, Enter to confirm, Esc back, q quit.")
                    lines += 1
                    print(prompt(), end="", flush=True)
                    while True:
                        key = read_key(fd)
                        if key in ("paste", "end-paste"):
                            pasting = key == "paste"
                        elif not pasting:
                            break
                    if key == "q":
                        raise Cancelled
                    if key == "b":
                        back()
                    if key in ("\r", "\n") and selected is not None:
                        return selected
                    if key in ("down", "up"):
                        step = 1 if key == "down" else -1
                        selected = (selected + step) % count if selected is not None else (0 if step > 0 else count - 1)
                    elif key in map(str, range(1, count + 1)):
                        selected = int(key) - 1
            finally:
                print(flush=True)
