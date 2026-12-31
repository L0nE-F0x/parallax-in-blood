"""Pack a prebuilt Linux Studio locally, using only reviewed kit inputs."""

import argparse
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack
import px
import px_release as release
import verify_native

PLATFORM = "linux-x86_64"
STUDIO_VERSION = "0.1.0-beta.3"
PROGRAMS = ("parallax", "forge", "survey", "play", "character", "sound", "picture", "player")
# The runtime is linked into both editions. Keep Blood's notices even when
# omitting the compiler. These bytes come from the pinned Linux 0.0.26 archive.
NOTICES = {
    "LICENSE": "b1fe69afe2f6fe0884efc8936dab69bbdf3a319b3828a965ee1304fbd6a60021",
    "THIRD-PARTY-NOTICES.md": "0920dac6e3c806e9d752e8ce3a78fa1b67db77ad0dd921880f85cd349963d9d5",
    "UNICODE-LICENSE.txt": "e7a93b009565cfce55919a381437ac4db883e9da2126fa28b91d12732bc53d96",
}
REQUIRED_NOTICES = {
    "LICENSE", "THIRD_PARTY_LICENSES.md", "graphics/ui_font_license.txt",
    "graphics/space-grotesk-OFL.txt", "graphics/anton-OFL.txt", "graphics/stb_image.h",
    "browser/arcade/anton-LICENSE.txt", "browser/arcade/barlow-LICENSE.txt",
}
LAUNCHER = """#!/bin/sh
set -eu
launcher=$(readlink -f -- "$0")
sdk="${launcher%/*}/parallax"
: "${PARALLAX_HOME:=${XDG_DATA_HOME:-$HOME/.local/share}/Parallax}"
# After ./start, show the games that the coding agent makes, unless this library already holds some.
games="${HOME-}/ParallaxGames"
if [ -z "${PARALLAX_PROJECTS-}" ] && [ -f "$games/.parallax/games.json" ] &&
    [ -z "$(ls -A -- "${PARALLAX_HOME%/}/Projects" 2>/dev/null)" ]; then
    PARALLAX_PROJECTS=$(cd -- "$games" && pwd -P)
fi
: "${PARALLAX_PROJECTS:=${PARALLAX_HOME%/}/Projects}"
for dir in "$PARALLAX_HOME" "$PARALLAX_PROJECTS"; do
    case "$dir" in
        /?*) ;;
        *) echo "Choose absolute directories for PARALLAX_HOME and PARALLAX_PROJECTS." >&2; exit 2 ;;
    esac
done
(umask 077; mkdir -p -- "$PARALLAX_HOME" "$PARALLAX_PROJECTS")
export PARALLAX_HOME PARALLAX_PROJECTS
if [ "${1-}" = --mcp ]; then
    if [ "$#" -ne 1 ]; then echo "Use --mcp by itself." >&2; exit 2; fi
    exec python3 -I -B "$sdk/tools/parallax_mcp.py"
fi
if [ "$#" -eq 0 ]; then set -- --hub; fi
exec "$sdk/bin/parallax" "$@"
"""
START = """#!/bin/sh
# Connect your coding agent to Parallax: ./start, ./start claude, ./start studio
export PARALLAX_START="$0"
exec "$(dirname -- "$(readlink -f -- "$0")")/parallax/start" "$@"
"""


def runtime(path):
    """Read ELF requirements of the staged bytes without executing the app."""
    release.check_binary(path)
    report = subprocess.run(["readelf", "-dVW", path], env=dict(os.environ, LC_ALL="C"),
                            capture_output=True, text=True, check=True, timeout=15).stdout
    versions = re.findall(r"\bGLIBC_([0-9.]+)", report)
    libs = sorted(re.findall(r"\(NEEDED\).*?\[(.*?)\]", report))
    if not versions or not libs:
        raise ValueError(f"Missing Linux runtime requirements in {path.name}")
    return {"glibc": max(versions, key=lambda s: tuple(map(int, s.split(".")))), "needed": libs}


def programs(sdk):
    (sdk / "bin").mkdir()
    needs = {}
    for name in PROGRAMS:
        relative = f"bin/{name}"
        info = (pack.ROOT / relative).lstat()
        if not stat.S_ISREG(info.st_mode) or not info.st_mode & 0o111 or not 64 <= info.st_size <= 128 << 20:
            raise ValueError(f"Expected a regular executable of at most 128 MiB at {relative}")
        data = verify_native.source_bytes(relative)
        if pack.HOME.search(data):
            raise ValueError(f"Rebuild {relative} without private home paths")
        path = sdk / relative
        path.write_bytes(data)
        path.chmod(0o755)
        needs[name] = runtime(path)
    return needs


def toolchain(stage, app, pin, archive):
    if pin != "0.0.26":
        raise ValueError("Review Blood notices and compiler pin before changing toolchains")
    if archive is not None:
        if not stat.S_ISREG(archive.lstat().st_mode) or archive.stat().st_size > 256 << 20:
            raise ValueError("Expected a regular compiler archive of at most 256 MiB")
        target = app / "parallax/.blood-tools" / pin
        release.stage_compiler(archive, stage, pin, target)
        return release.compiler_metadata(pin)["sha256"]

    blood = px.find_blood()
    if not blood:
        raise ValueError("Set BLOOD to the local Blood 0.0.26 executable to include its runtime notices")
    target = app / f"Blood-{pin}"
    target.mkdir()
    for name, digest in NOTICES.items():
        source = blood.parent / name
        info = source.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1 << 20:
            raise ValueError(f"Expected the original Blood {pin} notice {name}")
        (target / name).write_bytes(source.read_bytes())
        release.verify_file(target / name, digest)
    return None


def write_archive(app, output):
    # Only the private staging tree is enumerated. Long Blood store paths need PAX.
    files = {}
    for source in sorted(app.rglob("*")):
        if source.is_symlink() or not (source.is_file() or source.is_dir()):
            raise ValueError(f"Unexpected staged object {source.name}")
        if source.is_file():
            name = source.relative_to(app).as_posix()
            if not name.isprintable() or "\\" in name:
                raise ValueError(f"Invalid staged filename {name!r}")
            files[name] = source
    sums = app / "SHA256SUMS"
    sums.write_text("".join(f"{release.sha256_file(p)}  {n}\n" for n, p in files.items()), encoding="utf-8")
    files[sums.name] = sums
    with output.open("xb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0, compresslevel=6) as gz:
        with tarfile.open(mode="w|", fileobj=gz, format=tarfile.PAX_FORMAT) as tar:
            for name, source in sorted(files.items()):
                info = source.stat()
                entry = tarfile.TarInfo("Parallax/" + name)
                entry.size = info.st_size
                entry.mode = 0o755 if info.st_mode & 0o100 else 0o644
                with source.open("rb") as stream:
                    tar.addfile(entry, stream)
    return release.sha256_file(output)


def preview(app, source):
    """Playwright with its licence, so that agents see web pages without an installation."""
    for name in ("playwright", "playwright-core"):
        if not all((source.parent / name / part).is_file() for part in ("package.json", "LICENSE", "NOTICE")):
            raise ValueError(f"Expected the package {name} with its notices beside {source}")
        shutil.copytree(source.parent / name, app / "browser-preview/node_modules" / name)


def build(folder, compiler=None, playwright=None):
    if release.host() != PLATFORM:
        raise ValueError(f"Build the prebuilt Studio on {PLATFORM}")
    if not stat.S_ISDIR(folder.lstat().st_mode):
        raise ValueError(f"Expected a real output directory at {folder}")
    name = "Parallax-Studio-" + PLATFORM + ("-with-blood" if compiler else "") + ".tar.gz"
    target = folder / name
    if os.path.lexists(target) and not stat.S_ISREG(target.lstat().st_mode):
        raise ValueError(f"Refusing to replace a non-regular output at {target}")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".pack-studio-") as tmp:
        stage = Path(tmp)
        app = stage / "Parallax"
        sdk = app / "parallax"
        kit = stage / "kit.tar.gz"
        with kit.open("w+b") as out:
            _, digest = pack.write_kit(out)
        release.safe_extract_tar(kit, app)
        for notice in sorted(REQUIRED_NOTICES):
            if not (sdk / notice).is_file() or not (sdk / notice).stat().st_size:
                raise ValueError(f"Missing release notice {notice}")
        version, pin = release.sdk_versions(sdk)
        report = {"studio_version": STUDIO_VERSION, "engine_version": version, "platform": PLATFORM, "kit_sha256": digest,
                  "blood_toolchain": pin, "programs": programs(sdk),
                  "compiler_archive_sha256": toolchain(stage, app, pin, compiler)}
        (app / "BUILD.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="ascii")
        launcher = app / "Parallax"
        launcher.write_text(LAUNCHER, encoding="ascii")
        launcher.chmod(0o755)
        (app / "start").write_text(START, encoding="ascii")
        (app / "start").chmod(0o755)
        # A manual download should open with the same first steps as the website.
        guide = (sdk / "ONBOARDING.md").read_text(encoding="utf-8")
        (app / "README.md").write_text(guide.replace("](tools/", "](parallax/tools/"), encoding="utf-8")
        # An agent that is only told where Parallax is looks here first.
        note = (sdk / "CLAUDE.md").read_text(encoding="utf-8").replace("(AGENTS.md)", "(parallax/AGENTS.md)")
        for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
            (app / name).write_text(note, encoding="utf-8")
        if playwright:
            preview(app, playwright)
        archive = stage / name
        digest = write_archive(app, archive)
        os.replace(archive, target)
    return target, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, metavar="ARCHIVE",
                        help="Also ship the original pinned Blood 0.0.26 Linux x86_64 toolchain.")
    parser.add_argument("--playwright", type=Path, metavar="FOLDER",
                        help="Also ship Playwright from this folder, for pictures of web pages.")
    args = parser.parse_args()
    try:
        path, digest = build(pack.ROOT / "bin", args.compiler, args.playwright)
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Could not pack Studio. Run make all bin/player first. {error}") from error
    print(f"{digest}  bin/{path.name}")


if __name__ == "__main__":
    main()
