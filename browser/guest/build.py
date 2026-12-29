#!/usr/bin/env python3
"""Build a reviewed, flat Blood 0.0.26 package against Parallax Guest ABI v1."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def tools(blood, linker):
    blood = blood or os.getenv("BLOOD")
    if not blood:
        for parent in ROOT.parents:
            path = parent / ".blood-tools/0.0.26/blood"
            if path.is_file():
                blood = str(path)
                break
    compiler = shutil.which(blood or "blood")
    ld = shutil.which(linker or os.getenv("BLOOD_WASM_LD") or "wasm-ld")
    if not ld and not linker and not os.getenv("BLOOD_WASM_LD") and shutil.which("rustc"):
        home = subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip()
        for path in sorted(Path(home).glob("lib/rustlib/*/bin/gcc-ld/wasm-ld")):
            if os.access(path, os.X_OK):
                ld = str(path)
                break
    if not compiler or not ld:
        raise ValueError("Set BLOOD and BLOOD_WASM_LD to trusted local executables")
    if subprocess.check_output([compiler, "--version"], text=True).split()[:2] != ["blood", "0.0.26"]:
        raise ValueError("Expected Blood 0.0.26")
    # Retain wasm-ld's basename. LLVM selects a linker driver from argv[0].
    return str(Path(compiler).absolute()), str(Path(ld).absolute())


def copy_package(source, stage):
    if not stat.S_ISDIR(source.lstat().st_mode):
        raise ValueError("Expected a package directory, not a symlink")
    files = sorted(source.glob("*.blood"))
    if not 2 <= len(files) <= 64 or "package.blood" not in {p.name for p in files}:
        raise ValueError("Expected package.blood and 1–63 source files in a flat guest package")
    total = 0
    stage.mkdir()
    for path in files:
        if not re.fullmatch(r"[a-zA-Z0-9_]+\.blood", path.name) or path.name in ("abi.blood", "workspace.blood"):
            raise ValueError(f"Invalid or reserved source filename: {path.name}")
        info = path.lstat()
        total += info.st_size
        if not stat.S_ISREG(info.st_mode) or not info.st_size or total > (2 << 20):
            raise ValueError("Use regular, nonempty source files totaling at most 2 MiB")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as inp:
            if not os.path.samestat(info, os.fstat(inp.fileno())):
                raise ValueError("Source changed before staging")
            data = inp.read(info.st_size + 1)
            if len(data) != info.st_size or os.fstat(inp.fileno()).st_mtime_ns != info.st_mtime_ns:
                raise ValueError("Source changed during staging")
        (stage / path.name).write_bytes(data)
    shutil.copyfile(ROOT / "abi.blood.in", stage / "abi.blood")
    (stage / "workspace.blood").write_text('Workspace { members: ["."], toolchain: "0.0.26" }\n', encoding="ascii")


def compile_package(work, source, compiler, ld, test):
    stage = work / "game"
    copy_package(source, stage)
    for folder in ("home/cache/blood", "tmp"):
        (work / folder).mkdir(parents=True)
    prefix, visible = [], work
    # Blood's store cannot live under Git. Linux: expose only the temporary
    # staging area as writable at a non-Git path, never the original package.
    if any((p / ".git").exists() for p in work.parents):
        if not shutil.which("bwrap"):
            raise ValueError("Use --scratch outside Git or install bubblewrap")
        visible = Path("/tmp")
        prefix = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                  "--bind", str(work), "/tmp", "--chdir", "/tmp/game"]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("BLOOD_", "NODE_"))}
    # Keep the operator’s compiler override when isolating the Blood store.
    if os.environ.get("BLOOD_CC"):
        env["BLOOD_CC"] = os.environ["BLOOD_CC"]
    env.update(BLOOD_OFFLINE="1", BLOOD_TOOLCHAIN="local", BLOOD_NO_VERDICT_CACHE="1",
               BLOOD_WASM_LD=ld, BLOOD_CACHE_DIR=str(visible / "home/cache/blood"),
               XDG_CACHE_HOME=str(visible / "home/cache"), TMPDIR=str(visible / "tmp"),
               HOME=str(visible / "home"), ASAN_OPTIONS="detect_leaks=1")

    def run(*args):
        subprocess.run([*prefix, compiler, *args], env=env, cwd=stage, check=True,
                       stdout=sys.stderr, timeout=180)

    if test:
        run("check")
        run("lint")
        run("test")
        run("test", "--release")
        run("test", "--asan")
    run("build", "guest", "--target", "wasm32-unknown-unknown", "--emit", "cdylib",
        "--release", "-o", "game.wasm")
    wasm = stage / "game.wasm"
    if not stat.S_ISREG(wasm.lstat().st_mode) or not 0 < wasm.stat().st_size <= (4 << 20):
        raise ValueError("Expected a regular Wasm module of 1 byte to 4 MiB")
    probe = ('import {readFileSync} from "node:fs";import {initGuest} from "./host.js";'
             'initGuest(readFileSync(0));')
    data = wasm.read_bytes()
    subprocess.run(["node", "--no-addons", "--input-type=module", "-e", probe],
                   input=data, cwd=ROOT, env=env, check=True, timeout=15, stdout=sys.stderr)
    return data


def build(source, out, *, trust_source=False, scratch=None, verify=False,
          test=False, blood=None, linker=None):
    if not trust_source:
        raise ValueError("Review the full guest package before passing --trust-source")
    source = Path(source).absolute()
    out = Path(out).absolute()
    if out.suffix != ".wasm" or (not verify and os.path.lexists(out)):
        raise ValueError("Choose an unused .wasm destination")
    if verify and not stat.S_ISREG(out.lstat().st_mode):
        raise ValueError("Select a regular module for verification")
    compiler, ld = tools(blood, linker)
    with tempfile.TemporaryDirectory(prefix="guest-", dir=Path(scratch or ROOT).resolve()) as work:
        data = compile_package(Path(work), source, compiler, ld, test)
    if verify:
        if out.stat().st_size != len(data) or out.read_bytes() != data:
            raise ValueError("Guest module differs from this rebuild")
    else:
        # Publish once. A concurrent creator wins without being overwritten.
        with tempfile.TemporaryDirectory(prefix=".guest-", dir=out.parent) as tmp:
            path = Path(tmp) / out.name
            path.write_bytes(data)
            os.link(path, out)
    return dict(module=str(out), size=len(data), sha256=hashlib.sha256(data).hexdigest(), abi=1, verified=verify)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory of a reviewed guest package")
    parser.add_argument("--trust-source", action="store_true",
                        help="allow compilation and execution of this reviewed local source")
    parser.add_argument("--out", type=Path, required=True, help="unused .wasm path, or original with --verify")
    parser.add_argument("--scratch", type=Path, help="existing private working directory")
    parser.add_argument("--blood")
    parser.add_argument("--linker")
    parser.add_argument("--verify", action="store_true", help="rebuild and compare bytes without replacing output")
    parser.add_argument("--test", action="store_true", help="native checks, lint, debug, release and ASan tests")
    try:
        print(json.dumps(build(**vars(parser.parse_args()))))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Guest build failed. {exc}\n")


if __name__ == "__main__":
    main()
