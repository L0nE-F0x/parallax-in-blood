"""Build and exercise a private copy of the reviewed kit on this native host."""

import argparse
import ast
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PIN = "0.0.26"
EXE = ".exe" if os.name == "nt" else ""


def compiler(explicit):
    if explicit:
        return Path(explicit).resolve(strict=True)
    for base in (ROOT, ROOT.parent):
        candidate = base / ".blood-tools" / PIN / ("blood" + EXE)
        if candidate.is_file():
            return candidate
    found = shutil.which("blood")
    if not found:
        raise ValueError(f"Supply --blood PATH to Blood {PIN}")
    return Path(found).resolve(strict=True)


def depth(name):
    """How many path parts a kit entry may have. tools/pack.py uses the same rule."""
    if name.startswith(("browser/guest/vale/", "browser/guest/relay/", "browser/guest/keeper/", "browser/play/checks/")):
        return 4
    return 3 if name.startswith(("browser/", "play/", "tools/rigs/", "tests/")) else 2


def source_bytes(name):
    """Read one regular input, rejecting linked parents, junctions and special files."""
    parts = name.split("/")
    if (len(parts) > depth(name) or any(p in ("", ".", "..") or ":" in p or "\\" in p for p in parts)):
        raise ValueError(f"Invalid kit path {name!r}")
    path = ROOT
    for component in parts:
        path /= component
        info = path.lstat()
        if (stat.S_ISLNK(info.st_mode)
                or (os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            raise ValueError(f"Linked kit input {path}")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Expected a regular kit input at {path}")
    if os.name == "nt":
        # No dir_fd or O_NOFOLLOW on Windows. Compare the opened file identity
        # with the checked non-reparse input before reading any bytes.
        fd = os.open(path, os.O_RDONLY | os.O_BINARY)
    else:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        parent = os.open(ROOT, flags)
        try:
            for component in parts[:-1]:
                child = os.open(component, flags, dir_fd=parent)
                os.close(parent)
                parent = child
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        finally:
            os.close(parent)
    with os.fdopen(fd, "rb") as f:
        current = os.fstat(fd)
        if not os.path.samestat(info, current) or not stat.S_ISREG(current.st_mode):
            raise ValueError(f"Kit input changed before opening {name}")
        data = f.read()
        if len(data) != info.st_size or os.fstat(fd).st_mtime_ns != info.st_mtime_ns:
            raise ValueError(f"Kit input changed while copying {name}")
        return data


def copy_kit(dest):
    # Read the literal list without executing the Linux-only packer on Windows.
    pack = source_bytes("tools/pack.py")
    names = []
    for node in ast.parse(pack).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "REQUIRED"):
            call = node.value
            if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
                    or call.func.attr != "split" or call.args or call.keywords):
                raise ValueError("Unsupported source kit manifest")
            names.extend(ast.literal_eval(call.func.value).split())
    if "tools/pack.py" not in names or len(set(names)) != len(names):
        raise ValueError("Missing or duplicate source kit manifest entries")
    for name in names:
        data = pack if name == "tools/pack.py" else source_bytes(name)
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)
    return len(names)


def verify(work, blood):
    root = work / "parallax"
    count = copy_kit(root)
    print(f"Native verification | {platform.system()} {platform.machine()} | {count} kit files")
    env = dict(os.environ, BLOOD=str(blood), BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1",
               BLOOD_NO_VERDICT_CACHE="1", SDL_AUDIO_DRIVER="dummy", SDL_AUDIODRIVER="dummy")
    for name, directory in (
        ("HOME", "home"), ("USERPROFILE", "home"), ("TMPDIR", "tmp"), ("TMP", "tmp"),
        ("TEMP", "tmp"), ("BLOOD_CACHE_DIR", "blood-cache"), ("XDG_CACHE_HOME", "cache"),
        ("__GL_SHADER_DISK_CACHE_PATH", "cache"), ("PARALLAX_HOME", "hub"),
        ("PARALLAX_PROJECTS", "projects"),
    ):
        (work / directory).mkdir(exist_ok=True)
        env[name] = str(work / directory)
    if sys.platform.startswith("linux"):
        env.update(SDL_VIDEO_DRIVER="offscreen", SDL_VIDEODRIVER="offscreen")

    def run(*command, cwd=root, expect=None):
        print("+", *command, flush=True)
        process = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300,
                                 text=True, encoding="utf-8", errors="replace")
        print(process.stdout, end="", flush=True)
        process.check_returncode()
        if expect and expect not in process.stdout:
            raise ValueError(f"Missing confirmation from {command[0]}: {expect}")
        return process.stdout

    if not re.match(r"blood " + re.escape(PIN) + r"(?:\s|$)", run(blood, "--version")):
        raise ValueError(f"Expected Blood {PIN}")
    run(blood, "check")
    run(blood, "lint")
    binaries = root / "bin"
    binaries.mkdir()
    for name in ("parallax", "forge", "survey"):
        run(blood, "build", "--release", "forgecli.main" if name == "forge" else name + ".main", "-o", binaries / (name + EXE))
    run(binaries / ("survey" + EXE), "--all", expect="Archipelago audit complete")
    model = work / "station.glb"
    run(binaries / ("forge" + EXE), model, "--kind", "station", "--bays", "2")
    if model.read_bytes()[:12] != struct.pack("<4sII", b"glTF", 2, model.stat().st_size):
        raise ValueError("Forge did not write a GLB 2.0 file")
    host = binaries / ("parallax" + EXE)
    run(host, "--editor-replay", expect="Workbench replay passed")
    project = work / "harbor"
    package = work / "player"
    python = (sys.executable, "-I", "-B")
    run(*python, "tools/px.py", "new", project, "--template", "harbor")
    # Exercise shipped Blood gameplay and the optional gate shaders on
    # each terrain. A successful native build alone cannot prove the course.
    for template, goals in (("circuit", 5), ("salvage", 2), ("tempest", 5)):
        ticks = set()
        for world in ("aster", "rime", "ember"):
            race = work / (template + "_" + world)
            run(*python, "tools/px.py", "new", race, "--template", template, "--world", world)
            result = run(host, f"--{template}-replay", race, "--capture", race.with_suffix(".png"),
                         "--size", "800x450", expect=f"Course complete | {goals}/{goals} | 500 points")
            proof = re.search(r"500 points \| (\d+) ticks", result)
            if not proof:
                raise ValueError(f"Missing completion time for {template} on {world}")
            if template == "tempest" and int(proof.group(1)) != (3720 if world == "aster" else 4068):
                raise ValueError(f"Unexpected Tempest pilot duration on {world}")
            ticks.add(proof.group(1))
        if template != "tempest" and len(ticks) != 1:
            raise ValueError(f"Expected matching {template} ticks on all three worlds")
    before, after = work / "before.png", work / "after.png"
    run(host, "--play-project", project, "--capture", before, "--size", "800x450")
    run(*python, "tools/player.py", project, "--out", package)
    project.rename(work / "original project")
    moved = package.rename(work / "Moved player")
    run(*python, "tools/player.py", "--verify", moved, expect="Rights review still required")
    run(moved / "bin" / ("harbor" + EXE), "--capture", after, "--size", "800x450", cwd=work)
    png = before.read_bytes()
    if (not png.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 800, 450))
            or after.read_bytes() != png):
        raise ValueError("Expected matching 800x450 Harbor and relocated player captures")
    print(f"Native verification passed | 800x450 Harbor PNG SHA-256 {hashlib.sha256(png).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", default=os.environ.get("BLOOD"), help="Pinned compiler executable")
    parser.add_argument("--temp-dir", type=Path, help="Existing scratch parent outside Git")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="px-native-", dir=args.temp_dir) as tmp:
            verify(Path(tmp).resolve(), compiler(args.blood))
    except (ValueError, OSError, SyntaxError, subprocess.SubprocessError) as error:
        sys.exit(f"Native verification failed: {error}")
