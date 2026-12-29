#!/usr/bin/env python3
"""Rebuild the trusted runner with Blood 0.0.26. No downloads or user source."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SOURCES = ("package.blood", "workspace.blood", "course.blood", "gameplay.blood",
           "state.blood", "runner_tests.blood", "sim.js", "test.mjs")


def find_compiler():
    if os.getenv("BLOOD"):
        return os.environ["BLOOD"]
    for top in ROOT.parents:
        binary = top / ".blood-tools/0.0.26/blood"
        if binary.is_file():
            return str(binary)
    return "blood"


def find_linker():
    if os.getenv("BLOOD_WASM_LD"):
        return os.environ["BLOOD_WASM_LD"]
    if shutil.which("wasm-ld"):
        return "wasm-ld"
    if shutil.which("rustc"):
        sysroot = subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip()
        for ld in sorted(Path(sysroot).glob("lib/rustlib/*/bin/gcc-ld/wasm-ld")):
            if os.access(ld, os.X_OK):
                return str(ld)
    raise SystemExit("Set BLOOD_WASM_LD to a local wasm-ld executable.")


def executable(tool):
    found = shutil.which(tool)
    if not found:
        raise SystemExit(f"Cannot find {tool}")
    # LLVM selects the driver from argv[0]. Do not follow wasm-ld symlinks.
    return str(Path(found).absolute())


def compile_runner(options, scratch):
    blood = executable(options.blood or find_compiler())
    linker = executable(options.linker or find_linker())
    version = subprocess.check_output([blood, "--version"], text=True)
    if version.split()[:2] != ["blood", "0.0.26"]:
        raise SystemExit(f"Expected Blood 0.0.26, got {version.strip()}")
    project = scratch / "runner"
    project.mkdir()
    for filename in SOURCES:
        shutil.copyfile(ROOT / filename, project / filename)
    # Blood refuses caches inside Git. On this laptop only the private
    # directory is writable inside the mount namespace, at a non-Git path.
    prefix = []
    visible = scratch
    for folder in ("tmp", "home/cache/blood"):
        (scratch / folder).mkdir(parents=True)
    if any((p / ".git").exists() for p in scratch.parents):
        if not shutil.which("bwrap"):
            raise SystemExit("Pass --scratch outside a Git checkout or install bubblewrap.")
        visible = Path("/tmp")
        prefix = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                  "--bind", str(scratch), str(visible), "--chdir", str(visible/"runner")]
    env = dict(os.environ, BLOOD_OFFLINE="1", BLOOD_TOOLCHAIN="local", BLOOD_NO_VERDICT_CACHE="1",
               ASAN_OPTIONS="detect_leaks=1", BLOOD_WASM_LD=linker, HOME=str(visible/"home"),
               BLOOD_CACHE_DIR=str(visible/"home/cache/blood"), TMPDIR=str(visible/"tmp"),
               XDG_CACHE_HOME=str(visible/"home/cache"))

    def run(*args):
        subprocess.run([*prefix, blood, *args], cwd=project, env=env, check=True)

    if options.test:
        run("check")
        run("lint")
        run("test")
        run("test", "--release")
        run("test", "--asan")
    run("build", "runner", "--target", "wasm32-unknown-unknown", "--emit", "cdylib",
        "--release", "-o", "runner.wasm")
    test = ["node", "test.mjs"]
    if options.reference:
        test.append(str(options.reference.resolve()))
    subprocess.run(test, cwd=project, check=True)
    return (project / "runner.wasm").read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", help="Blood 0.0.26 binary")
    parser.add_argument("--linker", help="wasm-ld binary")
    parser.add_argument("--scratch", type=Path, default=ROOT, help="existing temporary directory")
    parser.add_argument("--test", action="store_true", help="run native debug, release and ASan tests")
    parser.add_argument("--reference", type=Path, help="optional original Railrift web/ directory")
    parser.add_argument("--verify", action="store_true", help="compare bytes without replacing the bundle")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(), prefix="build-") as scratch:
        data = compile_runner(args, Path(scratch))
    dest = ROOT / "runner.wasm"
    if args.verify:
        if not dest.is_file() or data != dest.read_bytes():
            raise SystemExit("Rebuild differs from packaged runner.wasm.")
        print(f"Verified {len(data):,} bytes")
    else:
        with tempfile.TemporaryDirectory(dir=ROOT) as stage:
            path = Path(stage) / dest.name
            path.write_bytes(data)
            os.replace(path, dest)
        print(f"Saved {dest.name}, {len(data):,} bytes")


if __name__ == "__main__":
    main()
