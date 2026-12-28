"""Build a native player with a trusted project's logic/game.blood.

The compiler and the packaged smoke test can execute arbitrary code. Only
build source you have reviewed. The regular scene exporter ignores this file.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

# Python -I excludes the caller and this directory. Import only SDK helpers.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import player
import verify_native


LOGIC_LIMIT = 1 << 20


def checked_info(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"Refusing linked project input: {path}")
    return info


def read_logic(project):
    """Read exactly one source without following links or waiting on a pipe."""
    logic = project / "logic"
    source = logic / "game.blood"
    if not stat.S_ISDIR(checked_info(logic).st_mode):
        raise ValueError("Expected a logic directory")
    info = checked_info(source)
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= LOGIC_LIMIT:
        raise ValueError("Expected a regular, nonempty logic/game.blood up to 1 MiB")
    if os.name == "nt":
        fd = os.open(source, os.O_RDONLY | os.O_BINARY)
    else:
        parent = os.open(logic, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open("game.blood", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        finally:
            os.close(parent)
    with os.fdopen(fd, "rb") as f:
        opened = os.fstat(fd)
        if not os.path.samestat(info, opened) or not stat.S_ISREG(opened.st_mode):
            raise ValueError("logic/game.blood changed before opening")
        data = f.read(LOGIC_LIMIT + 1)
        if len(data) != info.st_size or os.fstat(fd).st_mtime_ns != info.st_mtime_ns:
            raise ValueError("logic/game.blood changed while reading")
    if "\x00" in data.decode("utf-8"):
        raise ValueError("Unexpected NUL in logic/game.blood")
    return data


def build(project, out, *, trust_source=False, blood=None, temp_dir=None):
    if not trust_source:
        raise ValueError("Review logic/game.blood first, then pass --trust-source")
    if not stat.S_ISDIR(checked_info(project).st_mode):
        raise ValueError("Expected a project directory")
    project = project.resolve(strict=True)
    out = out.absolute()
    if out.exists() or out.is_symlink():
        raise ValueError(f"Destination already exists: {out}")
    data = read_logic(project)
    meta = player.project_file(project, "parallax.json", ".json", 65536)
    original = meta.read_bytes()
    doc = json.loads(original, object_pairs_hook=player.unique_fields)
    if not isinstance(doc, dict) or doc.get("play") != "circuit":
        raise ValueError("Use a Circuit project to enable the gameplay entry point")
    compiler = verify_native.compiler(blood or os.environ.get("BLOOD")).resolve(strict=True)
    if compiler.is_relative_to(project):
        raise ValueError("Select a trusted Blood compiler outside the project")
    with tempfile.TemporaryDirectory(prefix="px-game-", dir=temp_dir) as tmp:
        work = Path(tmp).resolve()
        root = work / "parallax"
        verify_native.copy_kit(root)
        entry = root / "game.blood"
        if not entry.is_file():
            raise ValueError("The source kit is missing its game.blood entry point")
        entry.write_bytes(data)
        env = dict(os.environ, BLOOD=str(compiler), BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1",
                   BLOOD_NO_VERDICT_CACHE="1", SDL_AUDIO_DRIVER="dummy", SDL_AUDIODRIVER="dummy")
        for key, folder in (
            ("HOME", "home"), ("USERPROFILE", "home"), ("TMPDIR", "tmp"), ("TMP", "tmp"),
            ("TEMP", "tmp"), ("BLOOD_CACHE_DIR", "blood-cache"), ("XDG_CACHE_HOME", "cache"),
            ("__GL_SHADER_DISK_CACHE_PATH", "cache"), ("PARALLAX_HOME", "hub"),
            ("PARALLAX_PROJECTS", "projects"),
        ):
            (work / folder).mkdir(exist_ok=True)
            env[key] = str(work / folder)
        if sys.platform.startswith("linux"):
            env.update(SDL_VIDEO_DRIVER="offscreen", SDL_VIDEODRIVER="offscreen")

        def run(*command, **options):
            return subprocess.run(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                  check=True, timeout=300, **options)

        version = run(compiler, "--version", capture_output=True, text=True).stdout
        if not re.match(r"blood " + re.escape(verify_native.PIN) + r"(?:\s|$)", version):
            raise ValueError(f"Expected Blood {verify_native.PIN}")
        print(f"Compiling trusted {project / 'logic/game.blood'} with {version.strip()}", flush=True)
        print(f"Reviewed logic SHA-256 {hashlib.sha256(data).hexdigest()}", flush=True)
        run(compiler, "check")
        run(compiler, "lint")
        (root / "bin").mkdir()
        binary = root / "bin" / ("parallax" + verify_native.EXE)
        run(compiler, "build", "--release", "parallax.main", "-o", binary)
        if read_logic(project) != data or player.project_file(project, "parallax.json", ".json", 65536).read_bytes() != original:
            raise ValueError("Project logic or manifest changed while compiling")
        # Keep scene validation, capture and atomic publication identical to
        # regular player builds. Only the privately compiled host differs.
        run(sys.executable, "-I", "-B", root / "tools/player.py", project, "--out", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("project", type=Path)
    parser.add_argument("--trust-source", action="store_true", required=True,
                        help="Allow compiling and executing reviewed logic/game.blood")
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--blood", help="Trusted pinned Blood compiler executable")
    parser.add_argument("--temp-dir", type=Path, help="Existing scratch parent outside Git")
    args = parser.parse_args()
    try:
        build(**vars(args))
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as exc:
        sys.exit(f"Game build failed. {exc}")
