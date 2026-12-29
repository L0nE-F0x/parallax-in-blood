#!/usr/bin/env python3
"""Make a 3D model with a generator on this machine: one picture or one text goes in, one .glb comes out.

    python3 -I -B tools/generate.py                                  what is installed
    python3 -I -B tools/generate.py --picture chair.png chair.glb    make one model
    python3 -I -B tools/generate.py --text "an oak chair" chair.glb --with my-generator

Agents use the same path through project_generate. tools/LOCAL.md says how to add your own generator.

A generator runs apart from the MCP server, under a watcher that this file also contains. The watcher holds it
to its time and memory, and ends it when the server goes away. Only one runs at a time for each person.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import secrets
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time

SDK = Path(__file__).resolve().parents[1]
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
BUILT_IN, MODEL_LIMIT, PICTURE_LIMIT, KEPT = "triposr", 32 << 20, 16 << 20, 8
FIELDS = {"command", "about", "seconds", "memory_gb", "env"}
HOLES = {"picture", "text", "out", "folder", "faces"}
# What a generator gets of the server's environment. Its entry may add more under env.
PASSED = {"PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TZ", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
          "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "PARALLAX_AI"}
JOBS = {}


def check(ok, message):
    if not ok:
        raise ValueError(message)


# What is installed. Only the person decides that, in a file outside every project: a project that somebody
# downloads must never be able to name a program.

def settings():
    return Path(os.environ.get("PARALLAX_GENERATORS") or Path.home() / ".config/parallax/generators.json")


def ai_folder():
    return Path(os.environ.get("PARALLAX_AI") or SDK.parent.parent / ".parallax-cache/ai")


def entry(name, spec):
    say = f"Generator {name}: "
    check(re.fullmatch("[a-z0-9][a-z0-9_-]{0,31}", name), "Name a generator with small letters, digits, - and _.")
    check(isinstance(spec, dict) and not spec.keys() - FIELDS, f"{say}use only {', '.join(sorted(FIELDS))}.")
    command, env = spec.get("command"), spec.get("env", {})
    check(isinstance(command, list) and command and all(isinstance(c, str) and c and "\0" not in c for c in command),
          f"{say}command is a list of texts: the program and its arguments.")
    check(Path(command[0]).is_absolute(), f"{say}give the full path of the program.")
    holes = [h for c in command for h in re.findall(r"\{(\w+)\}", c) if h in HOLES]
    inputs = {"picture", "text"} & set(holes)
    check(len(inputs) == 1, f"{say}its command needs either {{picture}} or {{text}}.")
    check({"out", "folder"} & set(holes), f"{say}its command needs {{out}}, the .glb to write, or {{folder}}.")
    check("text" not in inputs or all("{text}" not in c or c == "{text}" for c in command),
          f"{say}{{text}} must be an argument of its own.")
    check(isinstance(env, dict) and all(isinstance(v, str) for v in env.values()), f"{say}env holds names and texts.")
    seconds, memory = spec.get("seconds", 600), spec.get("memory_gb", 5)
    check(type(seconds) is int and 1 <= seconds <= 7200, f"{say}seconds is a whole number from 1 to 7200.")
    check(type(memory) in (int, float) and 0.05 <= memory <= 1024, f"{say}memory_gb is a number of at least 0.05.")
    check(isinstance(spec.get("about", ""), str), f"{say}about is a text.")
    return {"name": name, "command": command, "input": inputs.pop(), "about": spec.get("about", "")[:300],
            "seconds": seconds, "memory_gb": memory, "env": env, "ready": os.access(command[0], os.X_OK)}


def installed():
    """The person's own generators in the order of their file, then the one that Parallax can install."""
    path, found = settings(), []
    if path.exists():
        try:
            listed = json.loads(path.read_bytes())
        except ValueError as error:
            raise ValueError(f"{path.name} is not valid JSON: {error}") from None
        check(isinstance(listed, dict), f"{path.name} holds one entry for each generator, by name.")
        found = [entry(name, spec) for name, spec in listed.items()]
    if all(g["name"] != BUILT_IN for g in found):
        own = entry(BUILT_IN, {
            "command": [sys.executable or "/usr/bin/python3", "-I", "-B", str(SDK / "tools/generate_local.py"),
                        "{picture}", "--out", "{out}", "--faces", "{faces}"],
            "about": "TripoSR on the processor. One object from one picture, with colour, without a skeleton.",
            "seconds": 300})
        found.append({**own, "ready": (ai_folder() / "venv/bin/python").exists()})
    return found


INSTALL = ("The person can install one: bash tools/setup_local.sh in the Parallax folder downloads about 2 GB and needs "
           "4 GB of disk space, on Linux x86-64. Or they add their own, see tools/LOCAL.md. Ask them first.")


def choose(name, kind):
    known = installed()
    if name is not None:
        found = next((g for g in known if g["name"] == name), None)
        check(found, f"There is no generator {name}. There is: {', '.join(g['name'] for g in known)}.")
        check(found["ready"], f"{name} is not installed. " + (INSTALL if name == BUILT_IN else
                                                             "The program in its entry does not exist or may not be run."))
        check(found["input"] == kind, f"{name} takes a {found['input']}, not a {kind}.")
        return found
    fitting = [g for g in known if g["ready"] and g["input"] == kind]
    others = sorted({g["input"] for g in known if g["ready"]})
    check(fitting, f"No generator for a {kind} is installed on this machine. "
          + (f"The installed ones take a {' or a '.join(others)}." if others else INSTALL)
          + " Without one, build models with project_model or project_character.")
    return fitting[0]


# The watcher. It runs as its own process and reads one line, the job. When its input closes, it stops the work.

def available():
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            return next(int(line.split()[1]) << 10 for line in f if line.startswith("MemAvailable"))
    except (OSError, StopIteration):
        return None  # Not Linux


def members(leader):
    """The generator and everything it started, with the bytes that each really holds. Mapped files do not count."""
    found = {}
    if not os.path.isdir("/proc/self"):  # macOS
        for row in subprocess.run(["ps", "-axo", "pid=,pgid=,rss="], capture_output=True, text=True).stdout.splitlines():
            pid, group, size = map(int, row.split())
            if group == leader:
                found[pid] = size << 10
        return found
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/stat", "rb") as f:
                state, _, _, session = f.read().rsplit(b")", 1)[1].split()[:4]
                if int(session) != leader or state in b"ZX":  # Another session, or already dead
                    continue
            with open(f"/proc/{pid}/status", encoding="utf-8", errors="replace") as f:
                found[int(pid)] = sum(int(line.split()[1]) << 10 for line in f if line.startswith(("RssAnon", "RssShmem")))
        except (OSError, ValueError, IndexError):
            continue  # It has just ended.
    return found


def restrain(limit):
    """In the new process, before the generator starts: a second line of defence, should the watcher itself die."""
    import resource
    os.nice(10)
    # One process can never take more than twice its limit, not even between two looks of the watcher.
    for what, most in ((resource.RLIMIT_DATA, 2 * limit), (resource.RLIMIT_FSIZE, 2 << 30), (resource.RLIMIT_CORE, 0)):
        try:
            resource.setrlimit(what, (most, most))
        except (OSError, ValueError):
            pass
    try:
        with open("/proc/self/oom_score_adj", "w", encoding="ascii") as f:
            f.write("1000")  # If the machine runs out of memory, this goes first and not somebody's work.
        import ctypes
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)  # End with the watcher.
    except (OSError, AttributeError):
        pass


def watch():
    job = json.loads(sys.stdin.buffer.readline())
    folder, limit = Path(job["folder"]), int(job["memory_gb"] * (1 << 30))
    began, peak, stopped, code = time.monotonic(), 0, None, None
    try:
        with open(folder / "said", "wb") as said:
            child = subprocess.Popen(job["command"], cwd=folder / "work", env=job["env"], stdin=subprocess.DEVNULL,
                                     stdout=said, stderr=subprocess.STDOUT, start_new_session=True,
                                     preexec_fn=lambda: restrain(limit))
    except OSError as error:
        child, stopped = None, f"It could not be started: {error.strerror}."
    gone = False
    while child and (code := child.poll()) is None and not stopped:
        used, free = sum(members(child.pid).values()), available()
        peak = max(peak, used)
        if used > limit:
            stopped = f"It needed more than {job['memory_gb']:g} GB of memory and was stopped."
        elif free is not None and free < 1 << 30:
            stopped = "The machine had less than 1 GB of free memory left, so it was stopped."
        elif time.monotonic() - began > job["seconds"]:
            stopped = f"It took longer than {job['seconds']} seconds and was stopped."
        elif select.select([sys.stdin], [], [], 0.1)[0]:
            gone = True
            break
    if child:
        if code is None:
            child.kill()
            child.wait()
        # Also what it left running behind itself. Report only when its memory is free again.
        end = time.monotonic() + 5
        while (rest := members(child.pid)) and time.monotonic() < end:
            for pid in rest:
                try:
                    os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            time.sleep(0.02)
    if gone:
        shutil.rmtree(folder, ignore_errors=True)
        return
    result = {"seconds": round(time.monotonic() - began, 1), "peak_mb": peak >> 20, "failed": stopped,
              "code": code}
    (folder / "end.new").write_text(json.dumps(result), encoding="utf-8")
    os.replace(folder / "end.new", folder / "end")


# The side of the server. No function here ever waits for a generator.

def busy():
    """One generator at a time for each person, whichever project or agent asks. The lock ends with its holder."""
    import fcntl
    path = Path(tempfile.gettempdir()) / f"parallax-generate-{os.getuid()}.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        check(os.fstat(fd).st_uid == os.getuid(), f"{path} belongs to somebody else.")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise ValueError("Another model is being made on this machine. Only one runs at a time, because each needs "
                         "much memory. Try again in a minute, and go on with other work until then.") from None
    except ValueError:
        os.close(fd)
        raise
    return fd


def picture_kind(raw):
    return ("png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "jpg" if raw[:3] == b"\xff\xd8\xff"
            else "webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" else None)


def upright(raw, tilt=0, yaw=0):
    """Lean a model back and turn it, with one more node above everything. Its data stays as it is.

    A generator takes the camera of the picture for level. So a picture from above gives a model that leans forward."""
    if not tilt and not yaw:
        return raw
    try:
        size = struct.unpack("<I", raw[12:16])[0]
        doc, rest = json.loads(raw[20:20 + size]), raw[20 + size:]
        nodes = doc["nodes"]
        scenes = doc.setdefault("scenes", [])
        if not scenes:
            below = {child for node in nodes for child in node.get("children", [])}
            scenes.append({"nodes": [i for i in range(len(nodes)) if i not in below]})
        scene = scenes[doc.setdefault("scene", 0)]
        back, turn = -math.radians(tilt) / 2, math.radians(yaw) / 2
        nodes.append({"children": scene["nodes"], "rotation": [
            math.cos(turn) * math.sin(back), math.sin(turn) * math.cos(back), -math.sin(turn) * math.sin(back),
            math.cos(turn) * math.cos(back)]})
        scene["nodes"] = [len(nodes) - 1]
        head = json.dumps(doc, separators=(",", ":")).encode()
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, struct.error):
        raise ValueError("The generator's file is not a GLB that can be turned.") from None
    head += b" " * (-len(head) % 4)
    return raw[:8] + struct.pack("<III", 20 + len(head) + len(rest), len(head), 0x4E4F534A) + head + rest


class Job:
    def __init__(self, generator, parent, picture=None, text=None, faces=18000):
        need, free = int(generator["memory_gb"] * (1 << 30)), available()
        check(free is None or free > need + (1 << 30),
              f"{generator['name']} may need {generator['memory_gb']:g} GB of memory, and only "
              f"{(free or 0) / (1 << 30):.1f} GB are free. Close something large and try again.")
        if text is not None:
            check(text.isprintable() and text[:1].isalnum(), "Start the text with a letter or a digit, on one line.")
        lock = busy()
        try:
            self.folder = Path(tempfile.mkdtemp(dir=parent, prefix=".mcp-generate-"))
            work = self.folder / "work"
            work.mkdir()
            self.out = work / "model.glb"
            fill = {"out": str(self.out), "folder": str(work), "faces": str(faces), "text": text}
            if picture is not None:
                kind = picture_kind(picture)
                check(kind, "Use a PNG, JPEG or WebP picture.")
                fill["picture"] = str(self.folder / ("picture." + kind))
                Path(fill["picture"]).write_bytes(picture)
            env = {k: v for k, v in os.environ.items() if k in PASSED}
            # Making a model must not start a download that nobody asked for. An entry may change this.
            env.update(TMPDIR=str(work), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", PYTHONUNBUFFERED="1")
            env.update(generator["env"])
            command = [re.sub(r"\{(\w+)\}", lambda m: fill.get(m[1]) or m[0], c) for c in generator["command"]]
            self.watcher = subprocess.Popen([sys.executable or "python3", "-I", "-B", str(Path(__file__).resolve()), "--watch"],
                                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, cwd=SDK,
                                            pass_fds=(lock,), start_new_session=True)
            self.watcher.stdin.write(json.dumps({**{k: generator[k] for k in ("seconds", "memory_gb")}, "env": env,
                                                 "command": command, "folder": str(self.folder)}).encode() + b"\n")
            self.watcher.stdin.flush()
        except BaseException:
            if hasattr(self, "folder"):
                shutil.rmtree(self.folder, ignore_errors=True)
            raise
        finally:
            os.close(lock)
        self.generator, self.began, self.end = generator, time.monotonic(), None

    def said(self):
        """The last line that the generator wrote, without the folders of this machine."""
        try:
            with open(self.folder / "said", "rb") as f:
                f.seek(max(0, os.fstat(f.fileno()).st_size - 4096))
                lines = [line.strip() for line in re.split(r"[\r\n]+", f.read().decode(errors="replace")) if line.strip()]
        except OSError:
            return ""
        line = re.sub(r"(?<![^\s'\"(=:])/(?:[^/\s'\"]+/)*", "", lines[-1]) if lines else ""
        return "".join(c for c in line if c.isprintable())[:200]

    def look(self):
        """Where it stands now: running, ready or failed."""
        if self.end is None:
            path, over = self.folder / "end", self.watcher.poll() is not None
            if path.exists():
                self.watcher.stdin.close()
                self.watcher.wait(timeout=5)
                self.end = json.loads(path.read_bytes())
                self.end["failed"] = self.end["failed"] or self.fault(self.end.pop("code"))
            elif over:
                self.end = {"failed": "Its watcher ended early, so it was stopped."}
            else:
                return {"state": "running", "seconds": round(time.monotonic() - self.began), "says": self.said(),
                        "limits": {"seconds": self.generator["seconds"], "memory_gb": self.generator["memory_gb"]}}
        end = {k: v for k, v in self.end.items() if v is not None and k != "code"}
        return {"state": "failed" if "failed" in end else "ready", **end}

    def fault(self, code):
        if code:
            said = self.said()
            return "It ended with an error" + (f": {said}" if said else f", code {code}.")
        if not self.out.exists():
            # Many programs choose the name themselves.
            found = [p for p in sorted((self.folder / "work").rglob("*.glb")) if not p.is_symlink()][:2]
            if len(found) != 1:
                return "It ended without a .glb file." if not found else "It wrote several .glb files. Only one may stay."
            self.out = found[0]
        if self.out.is_symlink() or not self.out.is_file() or not 28 <= self.out.stat().st_size <= MODEL_LIMIT:
            return f"Its .glb file is empty, a link or larger than {MODEL_LIMIT >> 20} MB."
        return None

    def model(self):
        fd = os.open(self.out, os.O_RDONLY | os.O_NOFOLLOW)
        with open(fd, "rb") as f:
            return f.read(MODEL_LIMIT + 1)

    def close(self):
        if not self.watcher.stdin.closed:
            self.watcher.stdin.close()
        try:
            self.watcher.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.watcher.kill()
            self.watcher.wait()
        shutil.rmtree(self.folder, ignore_errors=True)


def report(job, token):
    now = job.look()
    now = {"job": token, "generator": job.generator["name"], **now}
    if now["state"] == "running":
        now["next"] = "Go on with other work. Ask again with this job in 5 to 10 seconds."
    elif now["state"] == "ready":
        now["next"] = ("Look at it first with job, revision, dry_run and include_image. If it leans forward, because the "
                       "picture looked down on the object, add tilt, often 20 to 40. Then save it with the same values "
                       "and without dry_run.")
    return now


def forget(token):
    JOBS.pop(token)[1].close()


def tool(library, project, args, read):
    """One step of project_generate. Returns an answer, and the model when this call should save or show it."""
    asked = [k for k in ("picture", "text", "job") if k in args]
    check(len(asked) <= 1, "Give one of picture, text or job.")
    check("job" in args or not {"revision", "dry_run", "include_image", "cancel", "name", "slot", "tilt", "yaw"} & args.keys(),
          "revision, slot, name, tilt, yaw, dry_run, include_image and cancel belong to a job that already runs.")
    mine = {token: job for token, (owner, job) in JOBS.items() if owner == project}
    if not asked:
        check(not {"generator", "faces"} & args.keys(), "Give a picture or a text to start with.")
        shown = [{k: g[k] for k in ("name", "input", "about", "ready", "seconds", "memory_gb")} for g in installed()]
        return {"generators": shown, "jobs": [report(job, token) for token, job in mine.items()],
                **({} if any(g["ready"] for g in shown) else {"next": INSTALL})}, None
    if "job" in args:
        token = args["job"]
        check(token in mine, "This connection has no such job for this project. Jobs end with the connection that started them.")
        if args.get("cancel"):
            forget(token)
            return {"job": token, "state": "cancelled"}, None
        now = report(mine[token], token)
        if now["state"] == "failed":
            forget(token)
        if now["state"] == "ready" and "revision" in args:
            return {k: now[k] for k in ("job", "generator", "seconds", "peak_mb")}, upright(
                mine[token].model(), args.get("tilt", 0), args.get("yaw", 0))
        check(not args.get("dry_run") or "revision" in args or now["state"] != "ready", "Give the revision too.")
        return now, None
    kind = asked[0]
    generator = choose(args.get("generator"), kind)
    check(len(JOBS) < KEPT, f"{KEPT} jobs wait. Save or cancel one first: {', '.join(JOBS)}.")
    job = Job(generator, library, picture=read(args["picture"]) if kind == "picture" else None, text=args.get("text"),
              faces=args.get("faces", 18000))
    token = "job-" + secrets.token_hex(4)
    JOBS[token] = project, job
    return report(job, token), None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--watch", action="store_true", help=argparse.SUPPRESS)
    given = parser.add_mutually_exclusive_group()
    given.add_argument("--picture", type=Path, help="PNG, JPEG or WebP of one object")
    given.add_argument("--text", help="what to make")
    parser.add_argument("--with", dest="generator", metavar="NAME", help="which generator, default the first that fits")
    parser.add_argument("--faces", type=int, default=18000, help="how many triangles, if the generator can choose")
    parser.add_argument("out", type=Path, nargs="?", help="the new .glb file")
    args = parser.parse_args()
    if args.watch:
        return watch()
    if not args.out:
        for g in installed():
            state = "ready" if g["ready"] else "not installed"
            print(f"{g['name']}: {state}, takes a {g['input']}, at most {g['seconds']} s and {g['memory_gb']:g} GB. {g['about']}")
        print(f"\nYour own generators belong in {settings()}. tools/LOCAL.md shows how.")
        return None
    check(args.picture or args.text, "Give --picture or --text.")
    check(not os.path.lexists(args.out) and args.out.suffix == ".glb", "Choose a new file name that ends with .glb.")
    kind = "picture" if args.picture else "text"
    if args.picture:
        check(args.picture.is_file() and args.picture.stat().st_size <= PICTURE_LIMIT, "Missing or oversized picture.")
    job = Job(choose(args.generator, kind), args.out.resolve().parent, args.picture and args.picture.read_bytes(),
              args.text, args.faces)
    try:
        last = None
        while (now := job.look())["state"] == "running":
            if now["says"] != last:
                last = now["says"]
                print(f"{now['seconds']:4} s  {last}", flush=True)
            time.sleep(0.2)
        check(now["state"] == "ready", now.get("failed"))
        with open(args.out, "xb") as f:
            f.write(job.model())
        print(f"Made {args.out} in {now['seconds']} s with at most {now['peak_mb']} MB of memory.")
    finally:
        job.close()
    return None


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        raise SystemExit(f"generate: {error}") from None
