"""Build a relocatable graphical scene player from the current native host.

Only package the declared model files, scene and runtime manifest. Do not execute
project sources or copy personal assets, editor histories or developer tools.
"""
import argparse
from contextlib import contextmanager, ExitStack
import datetime
import errno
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

ROOT = Path(__file__).resolve().parents[1]
EXT = ".exe" if os.name == "nt" else ""
SHADERS = """
clouds.frag history.frag gate.vert gate.frag cosmos.frag finish.frag land.frag land.vert landsea.frag
landtrees.frag landtrees.vert lighting.frag links.frag links.vert path.frag
path.vert planet.frag planet.vert prop.frag prop.vert screen.vert shadow.frag
shadow.vert snow.vert snow.frag stage.frag stars.frag stars.vert traffic.frag traffic.vert
ui.frag ui.vert ui_font.bin volume.frag
""".split()


def unique_fields(fields):
    obj = dict(fields)
    if len(obj) != len(fields):
        raise ValueError("Duplicate manifest key")
    return obj


def project_file(root, relative, suffix, limit):
    if (not isinstance(relative, str) or not relative.endswith(suffix)
            or len(relative) > 1024 or "\\" in relative or ":" in relative
            or any(ord(c) < 32 for c in relative)):
        raise ValueError(f"Expected a relative {suffix} path")
    source = root
    for component in relative.split("/"):
        if not component or component in (".", "..") or component.endswith((" ", ".")):
            raise ValueError(f"Invalid component in {relative}")
        source = source / component
        info = source.lstat()
        if (stat.S_ISLNK(info.st_mode) or not source.resolve().is_relative_to(root)
                or (os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            raise ValueError(f"Invalid project link in {relative}")
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        raise ValueError(f"Missing or oversized {suffix} resource")
    return source


@contextmanager
def project_reader(root):
    # Studio and MCP writers take an exclusive lock on this same directory.
    # Do not hold the Python lock across GPU validation. The GUI can retain
    # its own shared lock while the child is working.
    if os.name != "posix":
        yield
        return
    import fcntl
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        if not os.path.samestat(os.fstat(fd), root.lstat()):
            raise ValueError("Project moved during export")
        yield
    finally:
        os.close(fd)


def generation(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def read_source(root, relative, suffix, limit, *, target=None, expected=None):
    """Copy and fingerprint the same bounded input stream, including in-place changes."""
    source = project_file(root, relative, suffix, limit)
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        raise ValueError(f"Project changed before opening {relative}")
    version = generation(info)
    if expected and expected[0] != version:
        raise ValueError(f"Project changed during export: {relative}")
    digest = hashlib.sha256()
    raw = bytearray()
    with ExitStack() as files:
        def opener(path, flags):
            return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        file = files.enter_context(open(source, "rb", opener=opener))
        if generation(os.fstat(file.fileno())) != version:
            raise ValueError(f"Project changed before opening {relative}")
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
        out = files.enter_context(target.open("xb")) if target else None
        remaining = info.st_size
        while remaining:
            block = file.read(min(remaining, 1 << 20))
            if not block:
                raise ValueError(f"Short read of {relative}")
            remaining -= len(block)
            digest.update(block)
            if out:
                out.write(block)
            elif expected is None:
                raw.extend(block)
        token = version, digest.digest()
        if generation(os.fstat(file.fileno())) != version or (expected and token != expected):
            raise ValueError(f"Project changed during export: {relative}")
    return token, raw


def publish(stage, out):
    # POSIX rename can silently remove a competing empty directory. Linux
    # provides an atomic no-replace operation. Windows rename already refuses
    # existing destinations. Retain a last-moment check on other systems.
    if sys.platform.startswith("linux"):
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        if hasattr(libc, "renameat2"):
            libc.renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                                       ctypes.c_char_p, ctypes.c_uint]
            libc.renameat2.restype = ctypes.c_int
            at_fdcwd, no_replace = -100, 1
            if libc.renameat2(at_fdcwd, os.fsencode(stage), at_fdcwd, os.fsencode(out), no_replace) == 0:
                return
            code = ctypes.get_errno()
            if code not in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
                raise OSError(code, os.strerror(code), out)
    if os.path.lexists(out):
        raise FileExistsError(f"Destination already exists: {out}")
    stage.rename(out)


def stage_project(root, out, cleanup):
    version, raw = read_source(root, "parallax.json", ".json", 65536)
    snapshot = {"parallax.json": (".json", 65536, version)}
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(doc, dict) or type(doc.get("schema")) is not int or doc["schema"] != 1:
        raise ValueError("Unknown project schema")
    if doc.get("world") == "grid" and doc.get("play", "free") != "free":
        raise ValueError("The grid requires free play")
    name = doc.get("project")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing project name")
    # Keep a manually authored display name in the scene without using it as
    # a path component. Windows device names are reserved even with .exe.
    if (not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,126}", name)
            or re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", name, re.I)):
        name = "scene_player"
    entries = {}
    if any(re.fullmatch(r"asset[0-9]+", key) and key not in {f"asset{i}" for i in range(2, 8)} for key in doc):
        raise ValueError("Invalid asset slot")
    models = ["model", "second"]
    for index in range(2, 8):
        field = f"asset{index}"
        if field in doc:
            if len(models) != index:
                raise ValueError("Missing asset slot")
            models.append(field)
    for key in ["scene", *models]:
        ext, limit = (".pxs", 16384) if key == "scene" else (".glb", 128 << 20)
        value = doc.get(key)
        if not isinstance(value, str):
            raise ValueError(f"Missing resource {key}")
        entries[value] = (ext, limit)
    if out is None:
        builds = root / "builds"
        if builds.is_symlink() or not builds.resolve().is_relative_to(root):
            raise ValueError("Invalid builds directory")
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        out = builds / f"{name}-{stamp}"
    out = out.absolute()
    if out.exists() or out.is_symlink():
        raise ValueError(f"Destination already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = cleanup.enter_context(tempfile.TemporaryDirectory(prefix=".player-", dir=out.parent))
    stage = Path(tmp) / "player"
    data = stage / "project"
    data.mkdir(parents=True)
    # Unknown authoring extensions can contain machine-local metadata.
    runtime = ("schema", "project", "engine_version", "blood_toolchain", *models, "scene", "world", "look", "play")
    if doc.get("play") == "tempest":
        spec = doc.get("tempest")
        if (not isinstance(spec, dict) or set(spec) != {"keeper", "coil", "glass", "bench", "beacon"}
                or any(type(i) is not int or not 0 < i < 2147483647 for i in spec.values())
                or len(set(spec.values())) != 5):
            raise ValueError("Expected five distinct Tempest placement IDs")
        runtime += ("tempest",)
    if doc.get("play") == "salvage":
        spec = doc.get("salvage")
        if not isinstance(spec, dict) or set(spec) != {"depot", "pods", "mass"}:
            raise ValueError("Expected only depot, pods and mass in Salvage component")
        pods, mass = spec["pods"], spec["mass"]
        if (type(mass) is not int or not 1 <= mass <= 5
                or not isinstance(pods, list) or not 1 <= len(pods) <= 8
                or any(type(i) is not int or not 0 < i < 2147483647 for i in [spec["depot"], *pods])
                or len(set(pods)) != len(pods) or spec["depot"] in pods):
            raise ValueError("Invalid Salvage mass or placement IDs")
        runtime += ("salvage",)
    (data / "parallax.json").write_text(json.dumps({k: doc[k] for k in runtime if k in doc},
                                                  ensure_ascii=False) + "\n", encoding="utf-8")
    for relative, (ext, limit) in entries.items():
        # read_source validates before using a manifest entry as an output path.
        version, _ = read_source(root, relative, ext, limit, target=data / relative)
        snapshot[relative] = (ext, limit, version)
    return stage, out, name, snapshot, doc.get("play", "free"), doc.get("world") == "grid"


def inventory(folder):
    """Inventory shipped bytes without including source paths or inferring rights."""
    files = {}
    review = []
    def visit(directory):
        for item in sorted(directory.iterdir()):
            path = item.relative_to(folder).as_posix()
            info = item.lstat()
            if item.is_symlink() or getattr(item, "is_junction", lambda: False)():
                raise ValueError(f"Unexpected link in player: {path}")
            if stat.S_ISDIR(info.st_mode):
                visit(item)
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError(f"Expected a private regular file: {path}")
            if path == "REVIEW.json":
                continue
            with item.open("rb") as source:
                digest = hashlib.sha256()
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
            files[path] = {"bytes": info.st_size, "sha256": digest.hexdigest()}
            if item.suffix.lower() == ".glb":
                review.append(path)
    visit(folder)
    for required in ("bin/player.px", "project/parallax.json", "IMAGE_LICENSE.txt",
                     "FONT_LICENSE.txt", "THIRD_PARTY_LICENSES.md"):
        if required not in files:
            raise ValueError(f"Missing required player file: {required}")
    if not review:
        raise ValueError("Missing player model inventory")
    return {"schema": 1, "files": files, "model_rights_review_required": review,
            "other_review_required": ["engine and game terms", "runtime and platform notices",
                                      "scene and sample rights"]}


def verify(folder):
    check = inventory(folder)
    report = folder / "REVIEW.json"
    if report.stat().st_size > 1 << 20:
        raise ValueError("Oversized player inventory")
    saved = json.loads(report.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    if check != saved:
        raise ValueError("Player inventory mismatch. Check changed, missing or extra files.")
    return f"Verified {len(check['files'])} player files. Rights review still required."


def export(root, out=None):
    root = root.resolve(strict=True)
    with ExitStack() as cleanup:
        with project_reader(root):
            project_id = root.lstat()
            stage, out, name, snapshot, play, grid = stage_project(root, out, cleanup)
            parent_id = out.parent.stat()
        tmp = stage.parent
        binary = stage / "bin" / (name + EXT)
        binary.parent.mkdir()
        shutil.copy2(ROOT / "bin" / ("parallax" + EXT), binary)
        (binary.parent / "player.px").write_text("PARALLAX PLAYER 1\n", encoding="ascii")
        (stage / "shaders").mkdir()
        for asset in SHADERS:
            shutil.copyfile(ROOT / "shaders" / asset, stage / "shaders" / asset)
        shutil.copyfile(ROOT / "graphics/ui_font_license.txt", stage / "FONT_LICENSE.txt")
        stb = (ROOT / "graphics/stb_image.h").read_text(encoding="utf-8")
        (stage / "IMAGE_LICENSE.txt").write_text(stb[stb.rindex("ALTERNATIVE A"):], encoding="utf-8")
        shutil.copyfile(ROOT / "THIRD_PARTY_LICENSES.md", stage / "THIRD_PARTY_LICENSES.md")
        controls = ("Fly through the gates in order. R restarts the circuit.\n" if play == "circuit" else
                    "Enter lands or takes off. J jumps. G throws a crate.\n")
        if grid:
            controls = ("Drag to look. WASD moves. E/C changes altitude in flight.\n"
                        "Enter lands or takes off. J jumps. This workspace is silent.\n")
        elif play == "tempest":
            controls = ("Drag to look. WASD moves. E/C changes altitude in flight. J jumps.\n"
                        "Enter lands, interacts nearby or takes off away from a task. R restarts.\n"
                        "Talk to Mara, collect both parts, craft a lens and relight the beacon.\n"
                        "While paused, K saves progress. L loads it above the harbor. Space resumes.\n"
                        "Use --safe-fx to disable lightning. --weather 0..100 adjusts the storm.\n")
        elif play == "salvage":
            controls = ("WASD pilots the tug. E brakes. R restarts.\n"
                        "Approach each marked pod to tow it, then return to the depot for 250 points.\n")
        else:
            controls = "Drag to look. WASD moves. E/C changes altitude.\n" + controls
        (stage / "PLAY.txt").write_text(
            f"Run bin/{binary.name} on the build platform with SDL3 and OpenGL 4.1 or newer.\n"
            "Keep the project and shaders directories beside bin.\n"
            f"{controls}Space pauses. " + ("" if grid else "M toggles sound. ") + "Esc quits.\n",
            encoding="utf-8")
        (stage / "REVIEW.json").write_text(json.dumps(inventory(stage), indent=2, sort_keys=True) + "\n",
                                           encoding="utf-8")
        # Validate packaged bytes, image decode, pins, terrain and player entry
        # point before publishing. A failed check never replaces an older build.
        env = dict(os.environ, SDL_AUDIO_DRIVER="dummy")
        if sys.platform.startswith("linux"):
            env.setdefault("SDL_VIDEODRIVER", "offscreen")
        subprocess.run([binary, "--capture", Path(tmp) / "check.png", "--size", "800x450"],
                       cwd=tmp, env=env, check=True, timeout=90)
        verify(stage)
        with project_reader(root):
            if (not os.path.samestat(project_id, root.lstat())
                    or not os.path.samestat(parent_id, out.parent.stat())):
                raise ValueError("Project or output directory moved during export")
            for relative, (ext, limit, token) in snapshot.items():
                read_source(root, relative, ext, limit, expected=token)
            publish(stage, out)
    return out / "bin" / binary.name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true", help="Check an exported directory against REVIEW.json.")
    action.add_argument("--out", type=Path, help="New directory. Defaults to a fresh folder under PROJECT/builds.")
    args = parser.parse_args()
    try:
        print(verify(args.project) if args.verify else export(args.project, args.out))
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError) as exc:
        sys.exit(f"Player build failed. {exc}")
