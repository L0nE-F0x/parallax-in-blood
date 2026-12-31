#!/usr/bin/env python3
"""Two people change one game and one of them is cut off: killed before each thing it does to a file, or out of space from
there on. The other goes on, and nothing that anybody was told is saved may be missing. Needs bin/play, no graphics."""
import contextlib
import errno
import fcntl
import io
import json
import os
from pathlib import Path
import random
import resource
import shutil
import signal
import sys
import tempfile
import time
import traceback
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import code_tools
import parallax_mcp as bridge
import project_mcp as project
import studio_world
import world_tools

SDK = Path(__file__).resolve().parents[1]
GROW, SWAP, FREE = "grow", "swap", "free"


def tree(x, z, **more):
    return {"op": "add", "x": x, "z": z, "height": 5, "yaw": 0, **more}


class Cut:
    """An audit hook that sees each file that is made, renamed or removed in one folder, before it happens."""

    def __init__(self, folder, at, full):
        self.folder, self.at, self.full, self.count = str(folder), at, full, 0
        sys.addaudithook(self.saw)

    def kind(self, event, args):
        if event == "open":
            return GROW if type(args[2]) is int and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) else None
        return {"os.mkdir": GROW, "os.link": GROW, "os.rename": SWAP, "os.remove": FREE, "os.rmdir": FREE}.get(event)

    def saw(self, event, args):
        kind = self.kind(event, args)
        if not kind or not isinstance(args[0], (str, os.PathLike)):
            return
        path = os.fspath(args[0])
        if not os.path.isabs(path):
            # rmtree names files by their open folder.
            if type(args[-1]) is not int or args[-1] < 0:
                return
            path = os.path.join(os.readlink(f"/proc/self/fd/{args[-1]}"), path)
        if not path.startswith(self.folder):
            return
        if self.full and kind != GROW:
            return
        self.count += 1
        if self.full and self.count >= self.at:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), args[0])
        if not self.full and self.count == self.at:
            os.kill(os.getpid(), signal.SIGKILL)


@unittest.skipUnless(sys.platform.startswith("linux") and (SDK / "bin/play").is_file(), "Linux, with bin/play")
class TwoWriters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name).resolve()
        # The pictures are for people. Here the saved files count, so nothing is drawn.
        drawn = patch.object(project, "render", lambda *a, **k: None)
        drawn.start()
        cls.addClassCleanup(drawn.stop)
        cls.enter(cls.folder / "first")
        cls.said("create", project="Isle", template="game", world="grid")
        cls.change("patch", operations=[tree(300.5, 0, name="Old fir"), tree(-300.5, 0)], large_world=True)
        cls.change("level", action="copy", level=1, name="Cave")
        cls.change("level", action="copy", level=1, name="Tower")
        cls.first = cls.library

    @classmethod
    def enter(cls, library):
        library.mkdir(exist_ok=True)
        cls.library, cls.root = library, library / "Isle"
        os.environ["PARALLAX_PROJECTS"] = str(library)
        cls.server = bridge.Server()
        cls.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})

    @classmethod
    def ask(cls, tool, **args):
        return cls.server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": "project_" + tool, "arguments": {"project": "Isle", **args}}})["result"]

    @classmethod
    def said(cls, tool, **args):
        result = cls.ask(tool, **args)
        assert not result.get("isError"), result["content"][0].get("text", "")[:600]
        return result["structuredContent"]

    @classmethod
    def change(cls, tool, **args):
        return cls.said(tool, revision=cls.said("inspect")["revision"], **({"include_image": False} if tool in ("patch", "revert") else {}), **args)

    def fresh(self):
        """A library of its own for each try."""
        library = self.folder / "try"
        shutil.rmtree(library, ignore_errors=True)
        shutil.copytree(self.first, library)
        self.enter(library)

    def state(self):
        """What both of them see: the levels in order, what stands in each and in its world."""
        now, out = project.Project(self.root), []
        for n, (name, path, _) in enumerate(now.levels, 1):
            level = now.at(n)
            world = world_tools.squares(level)
            self.assertEqual(world.problems(), [], (n, name))
            things = {i["id"]: (i["x"], i["z"], i.get("name", "")) for key in world.files() for i in world.read(key)[0].items}
            out.append((name, path.name, {p["id"]: (p["x"], p["z"], p.get("name", "")) for p in level.scene.instances}, things))
        return out

    def cut(self, work, at, full):
        """Run work in a process of its own and cut it off. None when it was through before that, else how it ended."""
        read, write = os.pipe()
        child = os.fork()
        if child == 0:
            code = 70
            try:
                os.close(read)
                os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
                hook = Cut(self.root, at, full)
                try:
                    answer = work()
                    failed = bool(answer.get("isError"))
                    text = answer["content"][0].get("text", "") if failed else ""
                except (OSError, ValueError) as error:
                    failed, text = True, str(error)
                hook.folder = "\0"
                os.write(write, json.dumps([hook.count, failed, text]).encode())
                code = 0
            except BaseException:
                os.write(write, traceback.format_exc().encode())
            finally:
                os._exit(code)
        os.close(write)
        with open(read, "rb") as stream:
            raw = stream.read()
        _, status = os.waitpid(child, 0)
        if os.WIFSIGNALED(status):
            return "killed"
        self.assertEqual(os.waitstatus_to_exitcode(status), 0, raw.decode())
        count, failed, text = json.loads(raw)
        return None if count < at else ("failed", text) if failed else "saved"

    WORKS = {
        "rename": lambda s: s.ask("level", revision=s.seen, action="rename", level=2, name="Upper cave"),
        "delete": lambda s: s.ask("level", revision=s.seen, action="remove", level=2),
        "reorder": lambda s: s.ask("level", revision=s.seen, action="move", level=3, to=1),
        "copy": lambda s: s.ask("level", revision=s.seen, action="copy", level=1, name="Twin"),
        "scene": lambda s: s.ask("patch", revision=s.seen, level=2, include_image=False, operations=[tree(3, 3, name="Pine")]),
        "world": lambda s: s.ask("patch", revision=s.seen, level=2, large_world=True, include_image=False, operations=[
            tree(300.5, 4, name="New fir"), tree(-300.5, 4), tree(600.5, 0), tree(3, 3, name="Pine")]),
    }

    def try_all(self, name, full):
        """Cut one kind of change off at each step. What the other one does afterwards always works, and stays."""
        work = self.WORKS[name]
        self.fresh()
        old = self.state()
        self.seen = project.Project(self.root).revision
        self.assertFalse(work(self).get("isError"))
        new = self.state()
        self.assertNotEqual(old, new)
        ends = {"old": 0, "new": 0}
        for at in range(1, 400):
            with self.subTest(change=name, step=at, full=full):
                self.fresh()
                self.seen = project.Project(self.root).revision
                end = self.cut(lambda: work(self), at, full)
                if end is None:
                    break
                # The other one opens the project. All of the change is there, or nothing of it.
                self.assertFalse(self.ask("inspect").get("isError"), end)
                now = self.state()
                self.assertIn(now, (old, new), end)
                if end == "saved":
                    self.assertEqual(now, new)
                if end[0] == "failed":
                    self.assertEqual(now, old, end)
                ends["old" if now == old else "new"] += 1
                # An edit of the other one, in a scene that the first did not touch.
                self.change("patch", level=1 if now[0][0] != "Tower" else 2, operations=[tree(-4, -4, name="Mine")])
                # The first one comes back, looks, and does it again if it is not there.
                if now == old:
                    self.seen = project.Project(self.root).revision
                    again = work(self)
                    self.assertFalse(again.get("isError"), again["content"][0].get("text"))
                last = self.state()
                def plain(levels):
                    """IDs of things that are made twice differ."""
                    return [(name, file, *(sorted(v for v in part.values() if v[2] != "Mine") for part in rest)) for name, file, *rest in levels]
                self.assertEqual(plain(last), plain(new))
                # A copy that was made after the edit has it too.
                self.assertEqual(sum(v[2] == "Mine" for level in last for part in level[2:] for v in part.values()), 1 + (name == "copy" and now == old))
                # Nothing is left lying about, and the last step can be taken back.
                left = [p.name for p in (*self.library.iterdir(), *self.root.iterdir()) if p.name.startswith((project.PARTIAL, project.CHANGE))]
                self.assertEqual(left, [])
        else:
            self.fail("It never came to an end.")
        self.assertGreater(ends["old"], 3)
        return at - 1, ends

    def test_own_code_changes_in_all_its_files_or_in_none(self):
        self.fresh()
        old = {"game.blood": b"namespace game\n// one\n", "help.blood": b"namespace game\n// two\n"}
        new = {"game.blood": b"namespace game\n// three\n", "more.blood": b"namespace game\n// four\n"}
        home = self.root / "game"
        def now():
            with project.lock(self.root):
                return {f.name: f.read_bytes() for f in home.iterdir()} if home.is_dir() else {}
        def work():
            with project.lock(self.root, True):
                code_tools.save(self.root, old, new)
            return {}
        for full in (False, True):
            seen = set()
            for at in range(1, 200):
                shutil.rmtree(home, ignore_errors=True)
                home.mkdir()
                for name, data in old.items():
                    (home / name).write_bytes(data)
                if self.cut(work, at, full) is None:
                    break
                self.assertIn(now(), (old, new), at)
                seen.add(now() == new)
            self.assertIn(False, seen)
            self.assertEqual(now(), new)

    def test_a_disk_that_fills_up_in_the_middle_of_a_file(self):
        """The system itself stops the write, at any size: only a part of the file is there then."""
        self.fresh()
        self.seen, old = project.Project(self.root).revision, self.state()
        before = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        self.addCleanup(signal.signal, signal.SIGXFSZ, before)
        soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
        refused = 0
        for size in (0, 1, 60, 200, 700, 1500, 3000, 5000, 7000, 9000):
            for name in ("rename", "delete", "world"):
                with self.subTest(size=size, change=name):
                    try:
                        resource.setrlimit(resource.RLIMIT_FSIZE, (size, hard))
                        with contextlib.redirect_stderr(io.StringIO()):
                            answer = self.WORKS[name](self)
                    finally:
                        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
                    if answer.get("isError"):
                        refused += 1
                        self.assertEqual(self.state(), old)
                        self.assertEqual(project.Project(self.root).revision, self.seen, "a refused change leaves the revision alone")
                    else:
                        self.assertNotEqual(self.state(), old)
                        self.fresh()
                        self.seen = project.Project(self.root).revision
        self.assertGreater(refused, 10)

    def test_two_at_work_at_the_same_time_and_both_are_killed_again_and_again(self):
        """One plants in the first level and in its world, the other in a second one, and renames it, moves it and takes a third
        out. Whatever was answered with success is there at the end."""
        self.fresh()
        self.change("level", action="copy", level=1, name="Yard")
        dice, told = random.Random(20261231), {"A": [], "B": []}
        turns = {"A": 0, "B": 0}

        def retried(tool, **args):
            """Look again when the other one was faster, as the message asks."""
            for _ in range(60):
                result = self.ask(tool, revision=self.said("inspect")["revision"], **args)
                text = "" if not result.get("isError") else result["content"][0].get("text", "")
                if not text or "No change to publish" in text:  # It stood there already.
                    return
                assert "tale" in text or "changed" in text, text
            raise AssertionError("never got through")

        def number(name):
            now = json.loads((self.root / "parallax.json").read_text())["levels"]
            return next(i for i, row in enumerate(now, 1) if row["name"].startswith(name))

        def life(who, turn, out):
            for k in range(turn, 1000):
                mark = f"{who}{k}"
                spot = (k % 40) * 0.2
                if who == "A":
                    far = 300.5 if k % 2 else 5
                    retried("patch", level=number("Level 1"), include_image=False, large_world=bool(k % 2), operations=[tree(far, spot, name=mark)])
                elif k % 5 == 4:
                    retried("level", action="rename", level=number("Cave"), name=f"Cave {k}")
                    mark = f"name {k}"
                elif k % 5 == 3:
                    retried("level", action="move", level=number("Tower"), to=1 + k % 3)
                    mark = ""
                elif k == 2:
                    retried("level", action="remove", level=number("Yard"))
                    mark = "gone"
                else:
                    retried("patch", level=number("Cave"), include_image=False, operations=[tree(5, spot, name=mark)])
                os.write(out, (json.dumps([k, mark]) + "\n").encode())

        def begin(who):
            read, write = os.pipe()
            child = os.fork()
            if child == 0:
                try:
                    os.close(read)
                    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
                    life(who, turns[who], write)
                except BaseException:
                    os.write(write, json.dumps([-1, traceback.format_exc()[-1500:]]).encode() + b"\n")
                finally:
                    os._exit(0)
            os.close(write)
            return child, read

        def end(who, child, read):
            os.kill(child, signal.SIGKILL)
            with open(read, "rb") as stream:
                rows = [json.loads(line) for line in stream.read().splitlines() if line.endswith(b"]")]
            os.waitpid(child, 0)
            for k, mark in rows:
                self.assertGreaterEqual(k, 0, mark)
                told[who].append(mark)
                turns[who] = k + 1
            turns[who] += 1  # What was cut off may be there or not. Its mark is not used again.

        kills, until = 0, time.monotonic() + 40
        running = {who: begin(who) for who in "AB"}
        while time.monotonic() < until:
            time.sleep(dice.uniform(0.05, 1.2))
            who = dice.choice("AB")
            end(who, *running[who])
            running[who] = begin(who)
            kills += 1
        for who in "AB":
            end(who, *running[who])
        last = self.state()
        names = [row[0] for row in last]
        found = {v[2] for level in last for part in level[2:] for v in part.values()}
        for mark in (m for who in "AB" for m in told[who] if m[:1] in "AB" and m):
            self.assertIn(mark, found)
        if "gone" in told["B"]:
            self.assertNotIn("Yard", names)
        renamed = [int(m[5:]) for m in told["B"] if m.startswith("name ")]
        if renamed:
            self.assertGreaterEqual(int(next(n for n in names if n.startswith("Cave"))[5:]), renamed[-1])
        self.assertGreater(min(len(told["A"]), len(told["B"])), 5)
        print(f"together: {kills} times killed, {len(told['A'])} and {len(told['B'])} changes were confirmed, and all of them are there")

    def test_a_plan_from_elsewhere_touches_nothing_outside(self):
        self.fresh()
        victim = self.library / "victim.txt"
        victim.write_text("mine")
        (self.library / "away").mkdir()
        for file in ("../victim.txt", str(victim), "a/../../victim.txt", ".mcp-history/x", "link/victim.txt", ""):
            home = self.root / project.CHANGE
            shutil.rmtree(home, ignore_errors=True)
            home.mkdir()
            (home / "new-0").write_text("theirs")
            (home / "plan.json").write_text(json.dumps([[0, file, True, True]]))
            if file.startswith("link"):
                (self.root / "link").symlink_to(self.library)
            result = self.ask("inspect")
            if file.startswith("link"):
                # It cannot be carried out, so nothing of it is.
                self.assertFalse(result.get("isError"))
                self.assertFalse(home.exists())
            else:
                self.assertIn("Move that folder out of the project", result["content"][0]["text"])
            self.assertEqual(victim.read_text(), "mine")
            shutil.rmtree(home, ignore_errors=True)

    def test_a_killed_call_leaves_no_copy_of_the_project_for_good(self):
        self.fresh()
        old, busy, other = (self.library / name for name in (project.WORK + "abcd1234", project.WORK + "live5678", ".mcp-auth"))
        for folder in (old, busy, other):
            folder.mkdir()
            (folder / "scene.pxs").write_text("x")
            os.utime(folder, (1, 1))
        fd = os.open(busy, os.O_RDONLY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_SH)
        self.assertFalse(self.ask("check").get("isError"))
        self.assertEqual([f.exists() for f in (old, busy, other)], [False, True, True])

    def test_killed_at_every_step(self):
        for name in self.WORKS:
            steps, ends = self.try_all(name, False)
            print(f"killed: {name}, {steps} steps, {ends['old']} times nothing of it, {ends['new']} times all of it")

    def test_no_space_from_any_step_on(self):
        for name in self.WORKS:
            steps, ends = self.try_all(name, True)
            print(f"no space: {name}, {steps} steps, {ends['old']} times nothing of it, {ends['new']} times all of it")


if __name__ == "__main__":
    unittest.main()
