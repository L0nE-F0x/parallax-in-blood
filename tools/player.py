"""Build a relocatable graphical scene player from the current native host.

Only package the declared model files, scene and runtime manifest. Do not execute
project sources or copy personal assets, editor histories or developer tools.
Own code in game/ goes along as the program that this computer has already built
from it, never as source.
"""
import argparse
from contextlib import contextmanager, ExitStack
import datetime
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile

if __package__:
    from . import font_tools, game_code, sounds
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import font_tools
    import game_code
    import sounds

ROOT = Path(__file__).resolve().parents[1]
EXT = ".exe" if os.name == "nt" else ""
SHADERS = """
clouds.frag history.frag gate.vert gate.frag cosmos.frag finish.frag ground.frag land.frag land.vert landsea.frag
landtrees.frag landtrees.vert lighting.frag near.frag links.frag links.vert path.frag
path.vert planet.frag planet.vert pool.frag pool.vert prop.frag prop.vert screen.vert shadow.frag
shadow.vert snow.vert snow.frag spark.frag spark.vert stage.frag stars.frag stars.vert traffic.frag traffic.vert
ui.frag ui.vert ui_font.bin volume.frag look.glsl wind.glsl
""".split()


def unique_fields(fields):
    obj = dict(fields)
    if len(obj) != len(fields):
        raise ValueError("Duplicate manifest key")
    return obj


def scene_path(value):
    """A portable path inside the project that ends in .pxs."""
    return (isinstance(value, str) and value.endswith(".pxs") and len(value) <= 1024
            and not re.search(r"[\\:\x00-\x1f\x7f]", value)
            and all(part and part not in (".", "..") and not part.endswith((".", " ")) for part in value.split("/")))


def levels(doc):
    """The scenes of a project in play order, as (path, name). One scene has no name.
    PLAY.md section 14, with the words of level_list_problem in play_levels.blood."""
    if "levels" not in doc:
        return [(doc.get("scene"), None)]

    def need(ok, message):
        if not ok:
            raise ValueError(message)
    rows, seen = doc["levels"], set()
    need(isinstance(rows, list) and 2 <= len(rows) <= 12, "levels needs 2 to 12 entries. A game with one scene has no levels.")
    need(doc.get("play") == "game", 'levels needs "play":"game".')
    for n, row in enumerate(rows, 1):
        need(isinstance(row, dict) and set(row) == {"scene", "name"}, f"Level {n} needs a scene and a name, and nothing else.")
        scene, name = row["scene"], row["name"]
        need(scene_path(scene), f"Level {n} needs a scene: a .pxs file in the project.")
        need(n > 1 or scene == doc.get("scene"), f"Level 1 must be the scene of the project, {doc.get('scene')}.")
        need(scene not in seen, f"Level {n} uses {scene}, which another level already has.")
        need(isinstance(name, str) and name.strip() and len(name) <= 40, f"Level {n} needs a name of 1 to 40 characters.")
        need(re.fullmatch(r"[ -~]+", name), f"The name of level {n} has a character that cannot be shown. Use plain letters, digits and signs.")
        seen.add(scene)
    return [(row["scene"], row["name"]) for row in rows]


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


def world_files(root, scene):
    """What a scene's large world is made of. A folder without its index would play as a plain scene, so it is refused."""
    folder = PurePosixPath(scene).with_suffix(".world")
    if not os.path.lexists(root / folder):
        return {}
    if not (root / folder / "index.pxr").is_file():
        raise ValueError(f"The world {folder} has no index.pxr. Run tools/regions.py index PROJECT, or remove the folder.")
    out = {}
    for path in sorted((root / folder).iterdir()):
        if path.name == "index.pxr":
            out[f"{folder}/{path.name}"] = (".pxr", 2 << 20)
        elif path.name == "ground.png":
            out[f"{folder}/{path.name}"] = (".png", 8 << 20)
        elif re.fullmatch(r"-?[0-9]{1,2}_-?[0-9]{1,2}\.pxs", path.name):
            out[f"{folder}/{path.name}"] = (".pxs", 256 << 10)
    return out


def check_world(root, scene):
    """The player reads a square only when somebody comes near, so all of them are checked here."""
    if __package__:
        from . import regions
    else:
        import regions
    if problems := regions.Regions(root, scene).problems():
        raise ValueError(f"The world of {scene} is damaged. {problems[0]}")


def stage_project(root, out, cleanup):
    version, raw = read_source(root, "parallax.json", ".json", 65536)
    snapshot = {"parallax.json": (".json", 65536, version)}
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(doc, dict) or type(doc.get("schema")) is not int or doc["schema"] != 1:
        raise ValueError("Unknown project schema")
    if doc.get("world") == "grid" and doc.get("play", "free") not in ("free", "game"):
        raise ValueError("The grid requires free or game play")
    if doc.get("play") == "game" and doc.get("world") != "grid":
        raise ValueError("A game runs on the grid world")
    name = doc.get("project")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing project name")
    # Keep a manually authored display name in the scene without using it as
    # a path component. Windows device names are reserved even with .exe.
    if (not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,126}", name)
            or re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", name, re.I)):
        name = "scene_player"
    entries = {}
    if any(re.fullmatch(r"asset[0-9]+", key) and key not in {f"asset{i}" for i in range(2, 512)} for key in doc):
        raise ValueError("Invalid asset slot")
    models = ["model", "second"]
    for index in range(2, 512):
        field = f"asset{index}"
        if field in doc:
            if len(models) != index:
                raise ValueError("Missing asset slot")
            models.append(field)
    for key in ["scene", *models]:
        ext, limit = (".pxs", 65536) if key == "scene" else (".glb", 128 << 20)
        value = doc.get(key)
        if not isinstance(value, str):
            raise ValueError(f"Missing resource {key}")
        entries[value] = (ext, limit)
    for scene, _ in levels(doc):
        entries[scene] = (".pxs", 65536)
        if doc.get("play") == "game":
            entries.update(world_files(root, scene))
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
    runtime = ("schema", "project", "engine_version", "blood_toolchain", *models, "scene", "world", "look", "play", "levels")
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
    for relative, (ext, limit) in entries.items():
        # read_source validates before using a manifest entry as an output path.
        version, _ = read_source(root, relative, ext, limit, target=data / relative)
        snapshot[relative] = (ext, limit, version)
    # After the copy: the last look at the sources says that they are still the ones that were checked.
    for scene, _ in levels(doc):
        if PurePosixPath(scene).with_suffix(".world").joinpath("index.pxr").as_posix() in entries:
            check_world(root, scene)
    if doc.get("play") == "game":
        # Only what the game can play goes along, and never the untouched originals.
        rows, cues = sounds.shipped(doc, [(data / scene).read_bytes() for scene, _ in levels(doc)])
        for row in rows:
            version, _ = read_source(root, row["file"], ".wav", sounds.FILE_LIMIT, target=data / row["file"])
            snapshot[row["file"]] = (".wav", sounds.FILE_LIMIT, version)
            with open(data / row["file"], "rb") as f:
                sounds.verify(row, f.read(44), version[0][2], version[1].hex())
        doc.update(sounds=rows, cues=cues)
        runtime += (*["sounds"] * bool(rows), *["cues"] * bool(cues))
        wanted, font = font_tools.shipped(doc)
        for file, (ending, limit) in wanted.items():
            (data / file).parent.mkdir(exist_ok=True)
            version, _ = read_source(root, file, ending, limit, target=data / file)
            snapshot[file] = (ending, limit, version)
        if font:
            doc["font"] = font
            runtime += ("font",)
    (data / "parallax.json").write_text(json.dumps({k: doc[k] for k in runtime if k in doc},
                                                  ensure_ascii=False) + "\n", encoding="utf-8")
    return stage, out, name, snapshot, doc.get("play", "free"), doc.get("world") == "grid"


def game_keys(*scenes):
    """The controls of this game over all its levels, by the rules of abilities() in browser/play/input.js."""
    rows = [[int(n) for n in s.read_text(encoding="ascii").splitlines()[3].split()] for s in scenes]
    jump, dash, act = any(r[6] > 0 for r in rows), any(r[3] > 0 for r in rows), any(r[8] in (2, 3) for r in rows)
    space = "jumps" if jump else "dashes" if dash else "attacks" if act else None
    other = ["Shift dashes."] * dash + ["E, J or the left mouse button attacks."] * act
    return " ".join(["WASD or the arrow keys move." if any(r[0] == 0 for r in rows) else "A and D or the left and right arrow keys move.",
                     *["The mouse looks around."] * any(len(r) > 26 and r[26] > 2 for r in rows), *([f"Space {space}."] if space else []), *other])


def inventory(folder):
    """Inventory shipped bytes without including source paths or inferring rights."""
    files = {}
    review, heard, letters = [], [], []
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
            elif item.suffix.lower() == ".wav":
                heard.append(path)
            elif item.suffix.lower() == ".font":
                letters.append(path)
    visit(folder)
    for required in ("bin/player.px", "project/parallax.json", "IMAGE_LICENSE.txt",
                     "FONT_LICENSE.txt", "THIRD_PARTY_LICENSES.md"):
        if required not in files:
            raise ValueError(f"Missing required player file: {required}")
    if not review:
        raise ValueError("Missing player model inventory")
    return {"schema": 1, "files": files, "model_rights_review_required": review,
            **({"sound_rights_review_required": heard} if heard else {}),
            **({"font_rights_review_required": letters} if letters else {}),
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


# bin/player is the same app without any C of ours. It draws grid projects only.
HOSTS = {"c": "parallax", "blood": "player"}


def export(root, out=None, host="c", *, shadow_lamp=None, weather_transition=None):
    root = root.resolve(strict=True)
    program = ROOT / "bin" / (HOSTS[host] + EXT)
    if not program.is_file():
        raise ValueError(f"Missing bin/{program.name}. Run make bin/{program.name} first.")
    with ExitStack() as cleanup:
        with project_reader(root):
            project_id = root.lstat()
            stage, out, name, snapshot, play, grid = stage_project(root, out, cleanup)
            code = game_code.built_program(root) if play == "game" else None
            parent_id = out.parent.stat()
        if host == "blood" and not grid:
            raise ValueError("The Blood player draws grid projects only. Export this one with --host c.")
        tmp = stage.parent
        binary = stage / "bin" / (name + EXT)
        binary.parent.mkdir()
        shutil.copy2(program, binary)
        if code:
            shutil.copy2(code, binary.parent / ("code" + EXT))   # play_code.blood starts it
        (binary.parent / "player.px").write_text("PARALLAX PLAYER 1\n", encoding="ascii")
        if shadow_lamp is not None or weather_transition is not None:
            if play != "game" or not grid or code:
                raise ValueError("Weather and lamp effects need a data-driven grid game.")
            if __package__:
                from . import project_mcp as pm
            else:
                import project_mcp as pm
            reason = pm.connect(ROOT)
            if reason:
                raise ValueError(reason)
            project = pm.Project(stage / "project")
            if shadow_lamp is not None:
                pm.game_module().validate_shadow_lamp(project, shadow_lamp)
                (binary.parent / "shadow-lamp.px").write_bytes(f"{shadow_lamp}\n".encode("ascii"))
            if weather_transition is not None:
                if not re.fullmatch(r"[0-9]{1,7}(?:,[0-9]{1,6}){6}", weather_transition):
                    raise ValueError("Use start,duration,light,rain,fog,dark,cover.")
                cue = dict(zip(pm.WEATHER_FIELDS, map(int, weather_transition.split(",")), strict=True))
                row = pm.game_module().weather_row(project, cue)
                if weather_transition != row:
                    raise ValueError("Use decimal integers without leading zeros.")
                (binary.parent / "weather-transition.px").write_bytes((row + "\n").encode("ascii"))
        (stage / "shaders").mkdir()
        # A game draws with programs that older players do not have. Ship every one, so a new
        # shader cannot be forgotten here. The check below draws the first frame with them.
        programs = SHADERS if play != "game" else sorted(
            {"ui_font.bin", *(p.name for p in (ROOT / "shaders").iterdir() if p.suffix in (".frag", ".vert") or p.name in ("look.glsl", "wind.glsl", "regions.glsl"))})
        for asset in programs:
            shutil.copyfile(ROOT / "shaders" / asset, stage / "shaders" / asset)
        shutil.copyfile(ROOT / "graphics/ui_font_license.txt", stage / "FONT_LICENSE.txt")
        stb = (ROOT / "graphics/stb_image.h").read_text(encoding="utf-8")
        (stage / "IMAGE_LICENSE.txt").write_text(stb[stb.rindex("ALTERNATIVE A"):], encoding="utf-8")
        shutil.copyfile(ROOT / "THIRD_PARTY_LICENSES.md", stage / "THIRD_PARTY_LICENSES.md")
        controls = ("Fly through the gates in order. R restarts the circuit.\n" if play == "circuit" else
                    "Enter lands or takes off. J jumps. G throws a crate.\n")
        if play == "game":
            doc = json.loads((stage / "project/parallax.json").read_bytes())
            scenes = [scene for scene, _ in levels(doc)]
            controls = (game_keys(*[stage / "project" / s for s in scenes]) + "\n"
                        f"A controller works too. Enter starts, Esc pauses and R restarts{' the level' * (len(scenes) > 1)}. M toggles sound.\n")
        elif grid:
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
            + (controls if play == "game" else
               f"{controls}Space pauses. " + ("" if grid else "M toggles sound. ") + "Esc quits.\n"),
            encoding="utf-8")
        (stage / "REVIEW.json").write_text(json.dumps(inventory(stage), indent=2, sort_keys=True) + "\n",
                                           encoding="utf-8")
        # Validate packaged bytes, image decode, pins, terrain and player entry
        # point before publishing. A failed check never replaces an older build.
        env = dict(os.environ, SDL_AUDIO_DRIVER="dummy")
        if sys.platform.startswith("linux"):
            env.setdefault("SDL_VIDEODRIVER", "offscreen")
        drawn = subprocess.run([binary, "--capture", Path(tmp) / "check.png", "--size", "800x450"],
                               cwd=tmp, env=env, timeout=90, stderr=subprocess.PIPE)
        said = drawn.stderr.decode(errors="replace")
        if drawn.returncode:
            raise ValueError("The packaged player could not draw this project. " + "".join(said.splitlines()[-1:]))
        print(said, end="", file=sys.stderr)
        verify(stage)
        with project_reader(root):
            if (not os.path.samestat(project_id, root.lstat())
                    or not os.path.samestat(parent_id, out.parent.stat())):
                raise ValueError("Project or output directory moved during export")
            for relative, (ext, limit, token) in snapshot.items():
                read_source(root, relative, ext, limit, expected=token)
            if code and game_code.built_program(root) != code:
                raise ValueError("The code in game/ changed during export")
            publish(stage, out)
    return out / "bin" / binary.name


def studio_failure(error):
    """Keep local paths and raw tool output out of the editor's one-line report."""
    if isinstance(error, OSError):
        if error.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)):
            return "Free some disk space and try again."
        if error.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
            return "Check read and write access in the project folder."
        if error.errno in (errno.ENOTDIR, errno.EEXIST):
            return "Check that builds is a folder and the destination is free."
        if error.errno == errno.ENOENT:
            return "Check that the project files and Studio tools are still in place."
    if isinstance(error, subprocess.TimeoutExpired):
        return "The player took too long to start. Try Play before exporting again."
    if isinstance(error, ValueError):
        detail = str(error)
        if detail == "Invalid builds directory":
            return "Use a builds folder inside this project without links."
        if detail.startswith("Missing bin/"):
            return "The player is missing. Check the Studio installation."
        if detail.startswith(("Project changed", "Project moved", "Project or output", "The code in game/")):
            return "Check the latest saved project before trying again."
        if detail.startswith("The packaged player could not draw"):
            return "The player could not draw the scene. Check Play and the graphics driver."
    return "Check the project files and the terminal log."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true", help="Check an exported directory against REVIEW.json.")
    action.add_argument("--out", type=Path, help="New directory. Defaults to a fresh folder under PROJECT/builds.")
    action.add_argument("--studio", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--host", choices=HOSTS, default="c",
                        help="The program to ship: c (default), or blood for grid projects, still on trial.")
    parser.add_argument("--weather-transition", help="Single grid game. start,duration,light,rain,fog,dark,cover")
    parser.add_argument("--shadow-lamp", type=int, help="One grid game placement carrying a cone light.")
    args = parser.parse_args()
    if args.verify and (args.shadow_lamp is not None or args.weather_transition is not None):
        parser.error("Lamp and weather settings are export options.")
    try:
        target = verify(args.project) if args.verify else export(
            args.project, args.out, args.host, shadow_lamp=args.shadow_lamp, weather_transition=args.weather_transition)
        # The default builds folder uses a portable name and timestamp. Only
        # report it once the packaged game has rendered and passed verification.
        print(f"Exported builds/{target.parent.parent.name}/" if args.studio else target)
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError) as exc:
        if args.studio:
            print("Desktop export failed. " + studio_failure(exc), flush=True)
        sys.exit(f"Player build failed. {exc}")
