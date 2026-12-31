#!/usr/bin/env python3
"""Parallax SDK manager: diagnostics, project scaffolding, release feeds, and atomic slot updates."""

import argparse
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

# The Hub launches with Python's -I. Add only this trusted script directory,
# never the project, feed or caller's working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import px_release as release
from px_release import atomic_write_text, atomic_write_json, sha256_file

ENGINE_VERSION = "0.1.0"
PINNED_BLOOD = "0.0.26"
MIN_OPENGL = "4.1"
SDK_PACKAGES = ("engine", "surface", "assets", "swarm")
SUPPORTED_PLATFORMS = ("linux-x86_64", "linux-arm64", "macos-arm64", "windows-x86_64")
ROOT = Path(__file__).resolve().parents[1]


def find_blood(explicit=None):
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env_blood = os.environ.get("BLOOD")
    if env_blood:
        candidates.append(Path(env_blood))
    for base in (ROOT, ROOT.parent):
        candidates.append(base / ".blood-tools" / PINNED_BLOOD / ("blood.exe" if os.name == "nt" else "blood"))
    found = shutil.which("blood")
    if found:
        candidates.append(Path(found))
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand.resolve()
    return None


def probe_blood(blood_path):
    if not blood_path:
        return None, None
    try:
        proc = subprocess.run(
            [str(blood_path), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    raw = (proc.stdout or proc.stderr).strip()
    m = re.search(r"(\d+\.\d+\.\d+)", raw)
    return (m.group(1) if m else None), raw


def own_code_needs():
    """What is missing here to build a game's own code, in sentences. GAMECODE.md is its guide."""
    try:
        import game_code
    except ImportError:
        return []               # a small copy of the tools
    return game_code.missing_tools()


def cmd_doctor(args):
    blood_path = find_blood(args.blood)
    blood_ver, blood_raw = probe_blood(blood_path)
    clang_path = shutil.which("clang")
    glslang_path = shutil.which("glslangValidator")
    kit_path = ROOT / "bin" / "parallax-kit.tar.gz"
    report = {
        "engine_version": ENGINE_VERSION,
        "pinned_blood": PINNED_BLOOD,
        "min_opengl": MIN_OPENGL,
        "os": platform.system().lower(),
        "arch": platform.machine().lower(),
        "python": platform.python_version(),
        "blood_path": str(blood_path) if blood_path else None,
        "blood_version": blood_ver,
        "blood_raw": blood_raw,
        "blood_ok": blood_ver == PINNED_BLOOD,
        "clang_path": clang_path,
        "glslang_path": glslang_path,
        "own_code_needs": own_code_needs(),
        "kit_present": kit_path.is_file(),
        "sdk_packages": [p for p in SDK_PACKAGES if (ROOT / p / "package.blood").is_file()],
    }
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"Parallax SDK {ENGINE_VERSION} (OpenGL {MIN_OPENGL}+ core)")
        print(f"Platform    : {report['os']} / {report['arch']}")
        status = "OK" if report["blood_ok"] else "MISMATCH/MISSING"
        print(f"Blood       : {blood_ver or 'missing'} (pinned {PINNED_BLOOD}) [{status}]")
        if blood_path:
            print(f"  binary    : {blood_path}")
        print(f"Clang       : {clang_path or 'missing'}")
        print("Own code    : " + (" ".join(report["own_code_needs"]) or "ready to build"))
        print(f"glslang     : {glslang_path or 'missing'}")
        print(f"SDK pkgs    : {', '.join(report['sdk_packages'])}")
        print(f"Source kit  : {'present' if report['kit_present'] else 'not built (run make kit)'}")
    return 0 if report["blood_ok"] and len(report["sdk_packages"]) == len(SDK_PACKAGES) else 1


def copy_sdk_packages(sdk_root, dest_sdk_dir):
    sdk_root = Path(sdk_root)
    dest_sdk_dir = Path(dest_sdk_dir)
    dest_sdk_dir.mkdir(parents=True, exist_ok=True)
    for pkg in SDK_PACKAGES:
        src_dir = sdk_root / pkg
        if not (src_dir / "package.blood").is_file():
            raise ValueError(f"SDK package missing: {src_dir}")
        dst_dir = dest_sdk_dir / pkg
        dst_dir.mkdir(parents=True, exist_ok=True)
        for entry in sorted(src_dir.iterdir()):
            if not entry.is_file():
                continue
            name = entry.name
            if not name.endswith(".blood"):
                continue
            if name.endswith("_tests.blood") or name.endswith("_bench.blood"):
                continue
            shutil.copy2(entry, dst_dir / name)


def render_starter_main(pkg_name, grid):
    if grid:
        terrain_setup = "    let _ = seed\n    let heights = surface.grid_map()"
    else:
        terrain_setup = """    let heights = Vec.filled(surface.SIDE * surface.SIDE, 0.0f32)
    let ok = surface.fill_strip_serial(seed, surface.ASTER, 0, surface.SIDE, mut heights.view_of_mut())
    if !ok { return (clock.ticks, vis_count, -1.0) }"""
    return f"""namespace {pkg_name}

pub fn run_probe(seed: u64) -> (u64, u64, f64) {{
    let clock = engine.Clock {{}}
    engine.advance(mut clock, 50_000_000)
    let elapsed = engine.seconds(clock)

    let f = engine.frustum(0.0f32, 120.0f32, 200.0f32, 0.0, -0.25, 0.59, 16.0 / 9.0, 1.0f32, 2500.0f32)
    let spheres: Vec<engine.Sphere> = [
        engine.Sphere {{ center: engine.vec3(0.0f32, 40.0f32, 0.0f32), radius: 24.0f32 }},
        engine.Sphere {{ center: engine.vec3(0.0f32, 40.0f32, 600.0f32), radius: 12.0f32 }},
    ]
    let visible: Vec<u32> = Vec.with_capacity(2)
    let vis_count = engine.cull_spheres(f, spheres.view_of(), mut visible)

{terrain_setup}
    let terrain = surface.index(heights)
    let hit = surface.raycast_terrain_accel(terrain, heights, {0.0 if grid else -218.0}, 400.0, {0.0 if grid else 1202.0}, 0.0, -1.0, 0.0, 600.0)
    let hit_y = match hit {{
        .Some(h) => h.y
        .None => -1.0
    }}
    let _ = elapsed
    (clock.ticks, vis_count, hit_y)
}}

pub fn main() -> u8 needs {{ std.sys.Stdio }} {{
    let (ticks, visible, hit_y) = run_probe({0 if grid else 42}u64)
    if ticks != 6 || visible != 1 || !(hit_y > 0.0) {{
        std.sys.Stdio.eprintln("{pkg_name} probe failed")
        return 1
    }}
    try {{
        std.sys.Stdio.write_out("Parallax SDK project {pkg_name} | ticks ${{ticks}} | visible ${{visible}} | {"grid_y" if grid else "beacon_y"} ${{hit_y.round().to_i32()}} m\\n")?
        0
    }} catch {{ std.sys.IoError {{ .. }} => 1 }}
}}
"""


def render_starter_tests(pkg_name, grid):
    return f"""namespace {pkg_name}

test "fixed 120 Hz clock and frustum culling" {{
    let clock = engine.Clock {{}}
    engine.advance(mut clock, 100_000_000)
    assert(clock.ticks == 12)
    assert((engine.seconds(clock) - 0.1).abs() < 1e-6)

    let f = engine.frustum(0.0f32, 80.0f32, 150.0f32, 0.0, 0.0, 0.59, 16.0 / 9.0, 1.0f32, 1000.0f32)
    let spheres: Vec<engine.Sphere> = [
        engine.Sphere {{ center: engine.vec3(0.0f32, 80.0f32, 0.0f32), radius: 10.0f32 }},
        engine.Sphere {{ center: engine.vec3(0.0f32, 80.0f32, 400.0f32), radius: 10.0f32 }},
    ]
    let out: Vec<u32> = Vec.with_capacity(2)
    let count = engine.cull_spheres(f, spheres.view_of(), mut out)
    assert(count == 1)
    assert(out[0] == 0u32)
}}

test "terrain generation and pyramid-DDA raycast" {{
    let (ticks, visible, hit_y) = run_probe({0 if grid else 42}u64)
    assert(ticks == 6)
    assert(visible == 1)
    assert({"hit_y == surface.GRID_Y" if grid else "hit_y > 1.0 && hit_y < 200.0"})
}}
"""


WEB_STARTERS = ("vale", "relay", "keeper")
# Finished small games from tools/starter_games.py, and the short one agents start from.
GAMES = ("game", "valley", "escape", "arena", "climb", "runner", "wide")


def cmd_new(args):
    if args.template in WEB_STARTERS:
        if args.world and args.world != "grid":
            raise ValueError("Browser games require grid")
        args.world = "grid"
    if not args.world:
        args.world = {"blank": "grid", "tempest": "rime"}.get(args.template, "grid" if args.template in GAMES else "aster")
    if args.world == "grid" and args.template not in ("blank", *GAMES, *WEB_STARTERS):
        raise ValueError("The grid requires the blank template. Choose an island for a sample.")
    if args.template in GAMES and args.world != "grid":
        raise ValueError("A game runs on the grid world.")
    if args.mass is not None and args.template != "salvage":
        raise ValueError("--mass requires a Salvage project")
    target = Path(args.dir).resolve()
    raw_name = args.name or target.name
    pkg_name = re.sub(r"[^a-z0-9_]", "_", raw_name.lower())
    if len(pkg_name) > 127 or not re.fullmatch(r"[a-z][a-z0-9_]*", pkg_name) or pkg_name in SDK_PACKAGES:
        raise ValueError(f"Invalid Blood package name '{raw_name}' (normalized '{pkg_name}')")
    if target.exists() and any(target.iterdir()):
        raise ValueError(f"Target directory is not empty: {target}")

    sdk_root = Path(args.sdk).resolve() if args.sdk else ROOT
    engine_version, blood_version = release.sdk_versions(sdk_root)
    target.parent.mkdir(parents=True, exist_ok=True)

    workspace = f"""Workspace {{
    members: [".", "sdk/engine", "sdk/surface", "sdk/assets", "sdk/swarm"]
    toolchain: "{blood_version}"
}}
"""
    package = f"""Package {{
    name: "{pkg_name}"
    version: "0.1.0"
    entry: "{pkg_name}.main"
    deps: [Dep {{ name: "engine" }}, Dep {{ name: "surface" }}, Dep {{ name: "assets" }}, Dep {{ name: "swarm" }}]
}}
"""
    manifest = {
        "schema": 1,
        "project": pkg_name,
        "world": args.world,
        "look": args.look,
        "engine_version": engine_version,
        "blood_toolchain": blood_version,
        "min_opengl": MIN_OPENGL,
        "sdk_packages": list(SDK_PACKAGES),
        "scene": "scene.pxs",
    }
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".px-new-") as tmp:
        staged = Path(tmp) / "project"
        copy_sdk_packages(sdk_root, staged / "sdk")
        (staged / "models").mkdir()
        if args.world != "grid" and args.template != "tempest":
            manifest.update(model="models/lighthouse.glb", second="models/lookout.glb")
            for field in ("model", "second"):
                shutil.copy2(sdk_root / manifest[field], staged / manifest[field])
        if args.template in GAMES:
            import game_starter
            manifest["play"] = "game"
            title = raw_name.replace("_", " ").replace("-", " ").strip()[:40].strip()
            models = ops = None
            if args.template != "game":
                import starter_games
                models, ops = starter_games.built(args.template), starter_games.operations(args.template, title)
            paths = list(game_starter.write_models(staged / "models", models))
            for index, path in enumerate(paths):
                manifest[("model", "second")[index] if index < 2 else f"asset{index}"] = path
            atomic_write_text(staged / "scene.pxs", game_starter.scene(title, ops, len(paths)).decode("ascii"))
        elif args.world == "grid":
            import grid_primitives
            for index, path in enumerate(grid_primitives.write_models(staged / "models")):
                manifest[("model", "second")[index] if index < 2 else f"asset{index}"] = path
            atomic_write_text(staged / "scene.pxs", "PARALLAX 4\n0 6 0 1" + " -1" * 16 + "\n")
        elif args.template == "circuit":
            manifest["play"] = "circuit"
            (staged / "logic").mkdir()
            # Host-only game hooks refer to Journey. Keep them out of the
            # portable project's headless Blood build and test discovery.
            atomic_write_text(staged / "logic/package.blood", 'Package {\n    name: "rules"\n    version: "0.1.0"\n}\n')
            shutil.copy2(sdk_root / "game.blood", staged / "logic/game.blood")
            points = [(-216, 1298), (-176, 1254), (-208, 1186), (-264, 1190), (-262, 1288)]
            light = {"aster": "0 3 6", "rime": "0 2 3", "ember": "0 3 4"}[args.world]
            course = f"PARALLAX 4\n{light} 6" + " -1" * 16 + "\n"
            for i,(x,z) in enumerate(points):
                course += f"{x} {z} {20 if i==0 else 12} {i*45} {int(i>0)} {i+1}\n"
            atomic_write_text(staged / "scene.pxs", course)
        elif args.template == "tempest":
            # This uses the installed SDK's trusted Forge. An alternate
            # source directory must never supply an executable for px new.
            forge = ROOT / "bin" / ("forge.exe" if os.name == "nt" else "forge")
            if not forge.is_file() or forge.is_symlink():
                raise ValueError("Tempest needs the native Forge. Build bin/forge first.")
            manifest.update(play="tempest", tempest={"keeper": 1, "coil": 2, "glass": 3, "bench": 4, "beacon": 5})
            for index, kind in enumerate(("beacon", "lookout", "cottage", "boathouse", "chandlery", "lamp")):
                path = f"models/{kind}.glb"
                manifest[("model", "second")[index] if index < 2 else f"asset{index}"] = path
                subprocess.run([forge, staged / path, "--kind", kind, "--seed", str(573 + index)],
                               check=True, timeout=20, stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            rows = subprocess.run([forge, "--village", args.world], check=True, timeout=20,
                                  capture_output=True, text=True, stdin=subprocess.DEVNULL)
            atomic_write_text(staged / "scene.pxs", rows.stdout)
        elif args.template == "salvage":
            manifest.update(play="salvage", salvage={"depot": 1, "pods": [2, 3], "mass": args.mass or 2})
            yard = "PARALLAX 4\n0 2 3 5" + " -1" * 16 + "\n"
            yard += "-216 1298 10 0 0 1\n-176 1254 8 45 1 2\n-208 1186 8 90 1 3\n-264 1190 8 135 1 4\n"
            atomic_write_text(staged / "scene.pxs", yard)
        elif args.template == "harbor" and args.world == "aster":
            shutil.copy2(sdk_root / "layouts" / "harbor.pxs", staged / "scene.pxs")
        else:
            light = {"aster": "0 3 8", "rime": "0 2 3", "ember": "0 5 4"}[args.world]
            rows = ""
            if args.template == "harbor":
                # The cove in Rime cuts through the Aster building site.
                pier = "-204 1248 10 28" if args.world == "rime" else "-194 1240 12 105"
                rows = f"-218 1202 30 0 0\n{pier} 1\n"
            atomic_write_text(staged / "scene.pxs", f"PARALLAX {2 if rows else 1}\n{light}\n{rows}")
        atomic_write_text(staged / "workspace.blood", workspace)
        atomic_write_text(staged / "package.blood", package)
        atomic_write_text(staged / "main.blood", render_starter_main(pkg_name, args.world == "grid"))
        atomic_write_text(staged / "game_tests.blood", render_starter_tests(pkg_name, args.world == "grid"))
        atomic_write_json(staged / "parallax.json", manifest)
        if args.template in GAMES[1:] and args.template in starter_games.LANDS:
            starter_games.LANDS[args.template](ROOT, staged)
        if args.template in WEB_STARTERS:
            import web_starters
            web_starters.populate(sdk_root, staged, args.template)
        if target.exists() and os.name == "nt":
            target.rmdir()  # Windows cannot move a directory over an empty one.
        os.replace(staged, target)
    print(f"Created Parallax project '{pkg_name}' at {target} ({args.template}, Parallax {engine_version} / Blood {blood_version})")
    return 0


def cmd_release_manifest(args):
    kit = Path(args.kit).resolve()
    if not kit.is_file():
        raise ValueError(f"Kit archive not found: {kit}")
    digest = sha256_file(kit)
    size = kit.stat().st_size
    out = Path(args.out).resolve()
    manifest = {
        "schema": 1,
        "channel": args.channel,
        "engine_version": args.version,
        "blood_toolchain": args.blood_version,
        "min_opengl": MIN_OPENGL,
        "kit_filename": kit.name,
        "kit_url": args.url or kit.name,
        "kit_sha256": digest,
        "kit_size": size,
        "platforms": list(SUPPORTED_PLATFORMS),
    }
    atomic_write_json(out, manifest)
    print(f"Wrote release manifest {out} | Parallax {args.version} | Blood {args.blood_version} | SHA-256 {digest}")
    return 0


def cmd_bundle(args):
    """Assemble and sign a relocatable directory. The private key never ships."""
    if (args.with_survey or args.with_studio) and not args.with_host:
        raise ValueError("--with-survey and --with-studio require --with-host")
    out = Path(args.out).resolve()
    if out.exists():
        raise ValueError(f"Bundle destination already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".px-bundle-") as tmp:
        stage = Path(tmp)
        bundle = stage / "bundle"
        bundle.mkdir()
        kit = bundle / "parallax-kit.tar.gz"
        shutil.copyfile(args.kit, kit)
        release.safe_extract_tar(kit, stage / "inspect")
        source = stage / "inspect" / "parallax"
        version, blood_version = release.sdk_versions(source)
        compiler = release.compiler_metadata(blood_version)
        archive = bundle / compiler["filename"]
        shutil.copyfile(args.blood_archive, archive)
        release.verify_file(archive, compiler["sha256"])
        feed = bundle / "parallax-release.json"
        manifest = {
            "schema": 2,
            "engine_version": version,
            "blood_toolchain": blood_version,
            "kit_url": kit.name,
            "kit_sha256": sha256_file(kit),
            "kit_size": kit.stat().st_size,
            "compiler": compiler,
        }
        if args.with_host:
            manifest["host"] = release.copy_host(Path(args.with_host), bundle / "bin",
                                                 with_survey=args.with_survey, with_studio=args.with_studio)
        atomic_write_json(feed, manifest)
        release.openssl_signature(feed, args.sign_key, sign=True)
        os.replace(bundle, out)
    print(f"Signed local bundle {out} | Parallax {version} / Blood {blood_version} | {compiler['platform']}")
    return 0


def load_hub_state(hub_dir):
    state_path = Path(hub_dir) / "state.json"
    if not state_path.is_file():
        return {"schema": 1, "active": None, "slots": {}}
    with open(state_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if (not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("slots"), dict)
            or any(not isinstance(record, dict) for record in data["slots"].values())):
        raise ValueError(f"Malformed hub state file: {state_path}")
    return data


STAGING = ".staging-held-"


@contextmanager
def one_installer(engines_dir):
    """One process at a time changes a home. What a killed one left half unpacked is removed first."""
    if engines_dir.is_symlink():
        raise ValueError("Expected a local engines directory")
    engines_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        yield
        return
    import fcntl
    held = os.open(engines_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another installation is still working in this home. Try again when it has finished.") from None
        # Only folders with this name are made under the lock, so nobody works in them now.
        # Older installers use other names and no lock. Theirs stay.
        for left in engines_dir.glob(STAGING + "*"):
            if left.is_dir() and not left.is_symlink():
                shutil.rmtree(left)
        yield
    finally:
        os.close(held)


def install_slot_impl(kit_path, expected_sha256, version, blood_version, hub_dir, activate=True,
                      compiler=None, binaries=None):
    if not re.fullmatch(release.VERSION, version) or not re.fullmatch(release.VERSION, blood_version):
        raise ValueError("Invalid engine or Blood version")
    hub_dir = Path(hub_dir).resolve()
    with one_installer(hub_dir / "engines"):
        return install_held(kit_path, expected_sha256, version, blood_version, hub_dir, activate, compiler, binaries)


def install_held(kit_path, expected_sha256, version, blood_version, hub_dir, activate, compiler, binaries):
    state = load_hub_state(hub_dir)
    engines_dir = hub_dir / "engines"
    slot_dir = engines_dir / version
    record = {"blood_toolchain": blood_version, "kit_sha256": expected_sha256, "path": str(slot_dir)}
    compiler_rel = Path(".blood-tools") / blood_version / ("blood.exe" if os.name == "nt" else "blood")
    if compiler:
        record.update(blood_path=str(slot_dir / compiler_rel),
                      blood_sha256=release.compiler_metadata(blood_version)["sha256"])
        if binaries:
            record.update(host=binaries, executable=str(slot_dir / "bin" / release.HOST_BINARIES[0]))
    known = state["slots"].get(version)
    if slot_dir.is_symlink() or (known is not None and known != record):
        raise ValueError("Refusing to overwrite an existing engine slot with different contents")

    state["slots"][version] = record
    if activate or not state.get("active"):
        state["active"] = version
    with tempfile.TemporaryDirectory(dir=engines_dir, prefix=STAGING) as temp:
        stage = Path(temp)
        copy = stage / "kit.tar.gz"
        shutil.copyfile(kit_path, copy)
        release.verify_file(copy, expected_sha256)
        release.safe_extract_tar(copy, stage / "kit")
        inner = stage / "kit" / "parallax"
        if release.sdk_versions(inner) != (version, blood_version):
            raise ValueError("Release pins do not match the engine kit")
        if (inner / ".blood-tools").exists() or (inner / "bin").exists():
            raise ValueError("Unexpected generated files in source kit")
        if compiler:
            release.stage_compiler(compiler, stage, blood_version, (inner / compiler_rel).parent)
            if binaries:
                release.copy_host(compiler.parent / "bin", inner / "bin", binaries)
        # A hard exit after publishing bypasses TemporaryDirectory cleanup.
        # Release this operation's archive copies before that point.
        copy.unlink()
        if compiler:
            (stage / release.compiler_metadata(blood_version)["filename"]).unlink()
        if slot_dir.exists():
            # A crash may have published the directory immediately before the
            # state write. Reapply only after verifying every original byte.
            release.compare_slot(inner, slot_dir)
            atomic_write_json(hub_dir / "state.json", state)
        else:
            os.replace(inner, slot_dir)
            try:
                atomic_write_json(hub_dir / "state.json", state)
            except BaseException:
                os.replace(slot_dir, inner)
                raise
    return slot_dir, expected_sha256


def cmd_install_slot(args):
    slot_dir, digest = install_slot_impl(
        args.kit,
        args.sha256,
        args.version,
        args.blood_version,
        args.home,
        activate=not args.no_activate,
    )
    print(f"Installed Parallax {args.version} (Blood {args.blood_version}) -> {slot_dir} | SHA-256 {digest}")
    return 0


def cmd_update(args):
    feed_path = Path(args.feed).resolve()
    if not feed_path.is_file():
        raise ValueError(f"Release feed not found: {feed_path}")
    feed = release.read_feed(feed_path, args.public_key)
    compiler = feed_path.parent / feed["compiler"]["filename"] if feed["schema"] == 2 else None
    kit_url = feed["kit_url"]
    if "://" in kit_url:
        raise ValueError("Offline px updater only accepts local file paths in kit_url")
    kit_path = Path(kit_url)
    if not kit_path.is_absolute():
        kit_path = (feed_path.parent / kit_path).resolve()

    hub_dir = Path(args.home).resolve()
    state = load_hub_state(hub_dir)
    ver = feed["engine_version"]
    bver = feed["blood_toolchain"]
    existing = state["slots"].get(ver)
    already = existing is not None and existing.get("kit_sha256") == feed["kit_sha256"]

    if (not args.apply and already and state.get("active") == ver
            and bool(existing.get("blood_path")) == bool(compiler) and existing.get("host") == feed.get("host")):
        print(f"Up to date: Parallax {ver} (Blood {bver})")
        return 0

    if not args.apply:
        cur = state.get("active") or "none"
        print(f"Update available: active={cur} -> candidate={ver} (Blood {bver}) | SHA-256 {feed['kit_sha256']}")
        return 0

    slot_dir, digest = install_slot_impl(kit_path, feed["kit_sha256"], ver, bver, hub_dir, activate=True,
                                         compiler=compiler, binaries=feed.get("host"))
    print(f"Updated hub to Parallax {ver} (Blood {bver}) -> {slot_dir} | SHA-256 {digest} | slots={sorted(state['slots'].keys() | {ver})}")
    return 0


def cmd_use(args):
    """Go back to a version that is installed already, or on again. Needs no release file and deletes nothing."""
    hub_dir = Path(args.home).resolve()
    if not (hub_dir / "engines").is_dir():
        raise ValueError(f"No installed versions in {hub_dir}")
    if not args.version:
        state = load_hub_state(hub_dir)
        for version, record in sorted(state["slots"].items()):
            print(f"{'*' if version == state.get('active') else ' '} {version}  Blood {record.get('blood_toolchain')}")
        return 0
    with one_installer(hub_dir / "engines"):
        state = load_hub_state(hub_dir)
        record, slot_dir = state["slots"].get(args.version), hub_dir / "engines" / args.version
        if record is None or not re.fullmatch(release.VERSION, args.version):
            raise ValueError(f"Version {args.version} is not installed. Installed: {', '.join(sorted(state['slots'])) or 'none'}")
        if slot_dir.is_symlink() or not slot_dir.is_dir():
            raise ValueError(f"The files of version {args.version} are gone. Apply its release file again.")
        if release.sdk_versions(slot_dir) != (args.version, record.get("blood_toolchain")):
            raise ValueError(f"The files in {slot_dir} are of another version")
        programs = record.get("host") or {}
        if programs and frozenset(programs) not in release.PROGRAM_SETS:
            raise ValueError("Malformed list of installed programs")
        for name, digest in programs.items():
            release.verify_file(slot_dir / "bin" / name, digest)
        state["active"] = args.version
        atomic_write_json(hub_dir / "state.json", state)
    print(f"Now using Parallax {args.version} (Blood {record['blood_toolchain']}) -> {slot_dir}")
    return 0


def cmd_copy_project(args):
    """A second project with everything that is saved. Exports, drafts and the history of agents stay behind."""
    source, target = Path(args.project).absolute(), Path(args.dir).absolute()
    if source.is_symlink() or not (source / "parallax.json").is_file():
        raise ValueError(f"Not a Parallax project: {source}")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,126}", target.name):
        raise ValueError("Start the new name with a letter. Use letters, numbers, - and _.")
    if source == target or source in target.parents:
        raise ValueError("Choose a folder outside the project")
    if os.path.lexists(target):
        raise ValueError(f"There is already something at {target}")

    def left(folder, names):
        top = Path(folder) == source
        return [n for n in names if n == "__pycache__" or top and (n == "builds" or n.startswith(".") and n != ".parallax-picture.png")]
    held = None
    if os.name != "nt":
        import fcntl
        held = os.open(source, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if held is not None:
            fcntl.flock(held, fcntl.LOCK_SH)
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".parallax-copy-") as folder:
            staged = Path(folder) / "project"
            shutil.copytree(source, staged, symlinks=True, ignore=left)
            if os.path.lexists(target):
                raise ValueError(f"There is already something at {target}")
            os.rename(staged, target)
    finally:
        if held is not None:
            os.close(held)
    print(f"Copied {source.name} to {target}")
    return 0


def cmd_upgrade_project(args):
    proj = Path(args.project).resolve()
    manifest_path = proj / "parallax.json"
    ws_path = proj / "workspace.blood"
    if not manifest_path.is_file() or not ws_path.is_file():
        raise ValueError(f"Not a Parallax SDK project (missing parallax.json or workspace.blood): {proj}")

    sdk_root = Path(args.sdk).resolve() if args.sdk else ROOT
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    ws_text = ws_path.read_text(encoding="utf-8")

    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        raise ValueError("Unsupported project manifest")
    new_version, new_blood = release.sdk_versions(sdk_root)
    if (args.version and args.version != new_version) or (args.blood_version and args.blood_version != new_blood):
        raise ValueError("Requested pins do not match the target SDK")
    pins = release.PIN.findall(ws_text)
    if len(pins) != 1 or manifest.get("blood_toolchain") != pins[0][1]:
        raise ValueError("Expected one workspace toolchain pin matching parallax.json")
    updated_ws = release.PIN.sub(lambda m: m.group(1) + new_blood + '"', ws_text)

    def stage(new):
        copy_sdk_packages(sdk_root, new / "sdk")
        manifest.update(engine_version=new_version, blood_toolchain=new_blood,
                        sdk_packages=list(SDK_PACKAGES), min_opengl=MIN_OPENGL)
        atomic_write_json(new / "parallax.json", manifest)
        atomic_write_text(new / "workspace.blood", updated_ws)

    snapshot = release.replace_project(proj, stage)
    print(f"Upgraded project at {proj} -> Parallax {new_version} / Blood {new_blood} | rollback snapshot {snapshot}")
    return 0


def cmd_restore(args):
    project = Path(args.project).resolve()
    if args.cmd == "recover-project":
        release.recover_project(project)
        print(f"Recovered interrupted project upgrade at {project}")
    else:
        snapshot = release.restore_snapshot(project, args.snapshot)
        print(f"Restored {args.snapshot} | rollback snapshot {snapshot}")
    return 0


def cmd_cross_check(args):
    blood = find_blood(args.blood)
    if probe_blood(blood)[0] != PINNED_BLOOD:
        raise ValueError(f"Requires Blood {PINNED_BLOOD}")
    targets = args.target or release.CROSS_TARGETS
    if args.entry == "parallax.main":
        targets = [t for t in targets if not t.startswith("wasm")]
    if not targets:
        raise ValueError("The native desktop host requires a desktop target")
    if args.windows_host and ("x86_64-pc-windows-msvc" not in targets or args.entry != "parallax.main"):
        raise ValueError("--windows-host requires --entry parallax.main and a Windows target")
    with tempfile.TemporaryDirectory(prefix="px-cross-") as tmp:
        work = Path(tmp)
        env = dict(os.environ, BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1", BLOOD_NO_VERDICT_CACHE="1",
                   BLOOD_CACHE_DIR=str(work / "cache"))
        for target in targets:
            ir = work / (target + ".ir")
            subprocess.run([blood, "build", "--release", "--emit", "ir", "--target", target,
                            args.entry, "-o", ir], cwd=ROOT, env=env, check=True)
            out = work / target
            out.mkdir()
            files = sorted(ir.glob("*.ll"))
            if not files:
                raise ValueError(f"Missing IR for {target}")
            subprocess.run(["clang", "--target=" + target, "-Wno-override-module", "-c", *files],
                           cwd=out, env=env, check=True)
            if len(list(out.glob("*.o"))) + len(list(out.glob("*.obj"))) != len(files):
                raise ValueError(f"Incomplete object output for {target}")
            print(f"{args.entry} {target} | {len(files)} objects compiled, no link or runtime check")
            if args.windows_host and target == "x86_64-pc-windows-msvc":
                release.check_windows_host(ROOT, out, work, env)
    return 0


def cmd_web(args):
    import web_export
    if args.module and not args.trust_module:
        raise ValueError("Review Wasm first, then pass --trust-module. Preflight runs the module locally.")
    if args.build_rules and not args.trust_source:
        raise ValueError("Review PROJECT/rules first, then pass --trust-source to compile it locally.")
    if args.trust_source and not args.build_rules:
        raise ValueError("--trust-source requires --build-rules")
    if args.preview and not args.studio:
        raise ValueError("--preview is a Studio action")
    if args.studio and (args.module or (args.preview and args.format) or args.build_rules or args.replay):
        raise ValueError("Studio uses saved browser settings only.")
    if args.studio:
        try:
            report = web_export.local(ROOT, args.project, None, output_format="html" if args.preview else args.format)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            detail = " ".join(str(exc).split()).encode("ascii", "replace").decode("ascii")
            print(("Web export failed. "+detail)[:220], flush=True)
            return 1
        player = Path(report['player'])
        if args.preview:
            print(f"Preview builds/{player.name}", flush=True)
        elif report.get('format') == 'folder':
            print(f"Exported builds/{player.parent.name}/. Serve over HTTP.", flush=True)
        else:
            print(f"Exported builds/{player.name}. Open it in your browser.", flush=True)
    else:
        module = web_export.pm.read(Path(args.module), 4 << 20) if args.module else None
        if args.build_rules:
            # CLI trust applies only to this export. No change to MCP approvals or project defaults.
            with tempfile.TemporaryDirectory(prefix="px-rules-") as scratch:
                built = Path(scratch) / "rules.wasm"
                subprocess.run([sys.executable, "-I", "-B", ROOT / "browser/guest/build.py",
                                Path(args.project) / "rules", "--trust-source", "--out", built,
                                "--scratch", scratch], stdout=subprocess.DEVNULL, check=True, timeout=220)
                module = web_export.pm.read(built, 4 << 20)
        plan = json.loads(web_export.pm.read(Path(args.replay), 128 << 10)) if args.replay else None
        if args.replay and not isinstance(plan, dict):
            raise ValueError("Expected a replay object")
        result = web_export.local(ROOT, args.project, args.out, output_format=args.format,
                                  module=module, replay=plan)
        if module is not None:
            result["local_override"] = "rules" if args.build_rules else "module"
        print(json.dumps(result, indent=2))
    return 0


def plainly(step, args):
    import start
    try:
        return getattr(start, step)(args)
    except OSError as error:
        if error.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
            raise
        print(f"Parallax may not write to {error.filename}. An agent in a sandbox needs the person's permission for this "
              "command. Otherwise choose another place with --folder.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)  # For somebody who never heard of px.
        return 1


def cmd_start(args):
    return plainly("run", args)


def cmd_call(args):
    return plainly("call", args)


def cmd_connect(args):
    import connect
    return connect.run(args)


def build_parser():
    p = argparse.ArgumentParser(prog="px", description="Parallax SDK manager")
    sub = p.add_subparsers(dest="cmd", required=True)

    web = sub.add_parser("web", help="Export an interactive grid, runner, Vale or trusted Blood game")
    web.add_argument("project", help="Project directory containing parallax.json")
    output = web.add_mutually_exclusive_group()
    web.add_argument("--preview", action="store_true", help=argparse.SUPPRESS)
    output.add_argument("--studio", action="store_true", help=argparse.SUPPRESS)
    output.add_argument("--out", help="Unused HTML filename or new folder. Defaults to the project builds directory.")
    web.add_argument("--format", choices=("html","folder"), help="Override the project's saved package format")
    web.add_argument("--replay", help="Check a guest input plan and assertions before publishing")
    rules = web.add_mutually_exclusive_group()
    rules.add_argument("--build-rules", action="store_true", help="Compile PROJECT/rules locally for this export")
    web.add_argument("--trust-source", action="store_true", help="Allow this build to execute reviewed local source")
    rules.add_argument("--module", help="Use this reviewed Parallax guest Wasm instead of built-in game rules")
    web.add_argument("--trust-module", action="store_true", help="Allow preflight to execute a reviewed --module")
    web.set_defaults(func=cmd_web)

    d = sub.add_parser("doctor", help="Inspect toolchain, shaders, and SDK readiness")
    d.add_argument("--blood", help="Explicit path to Blood compiler binary")
    d.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    d.set_defaults(func=cmd_doctor)

    s = sub.add_parser("start", help="Make a games folder, connect your coding agent to it and open the agent or Studio")
    s.add_argument("what", nargs="?", choices=("claude", "codex", "gemini", "agy", "opencode", "cursor", "studio"),
                   help="Open this afterwards")
    s.add_argument("--folder", metavar="DIR", help="Where your games live (default ~/ParallaxGames)")
    s.add_argument("--yes", action="store_true", help="Confirm an unfamiliar folder only. Does not grant edit access.")
    s.add_argument("--client", help="Configure one client without opening it, e.g. codex or claude")
    s.add_argument("--role", choices=("author", "worker"), help="Edit games or only propose changes. Repairs retain the existing role.")
    s.add_argument("--allow-upgrade", action="store_true", help="Explicitly confirm a change from worker to author")
    s.add_argument("--relink-folder", action="store_true",
                   help="After verifying a changed drive, reconnect only the named client at the same path. Requires --folder, --client and --role.")
    s.add_argument("--plain", action="store_true", help="Use line-by-line numbered choices in an interactive terminal")
    s.add_argument("--agent", action="store_true", help="For a coding agent: ask nothing and end with what it has to know")
    s.add_argument("--message", action="store_true", help="Print a message to paste into your agent. Changes nothing")
    s.set_defaults(func=cmd_start)

    k = sub.add_parser("call", help="Use one tool of the MCP server without a connection. Without a name, list the tools")
    k.add_argument("tool", nargs="?", help="Such as project_list. Without arguments, show what it takes")
    k.add_argument("arguments", nargs="?", help="A JSON object, or - to read it from the standard input")
    k.add_argument("--folder", required=True, metavar="DIR", help="Exact games folder from setup")
    k.add_argument("--client", required=True, help="Client selected during setup")
    k.add_argument("--role", required=True, choices=("author", "worker"), help="Expected approved role")
    k.add_argument("--library-id", required=True, help="Library identifier printed by setup")
    k.set_defaults(func=cmd_call)
    # Keep usage diagnostics plain even on Python 3.14 with stderr attached to a TTY.
    p.color = s.color = k.color = False

    c = sub.add_parser("connect", help="Show how to connect a coding agent, set one up, or try what works")
    c.add_argument("client", nargs="?", help="Print the settings for this client only")
    c.add_argument("--write", metavar="CLIENT", help="Add Parallax to this client's settings, after showing the change")
    c.add_argument("--check", action="store_true", help="Start the server as a client does and try every part")
    c.add_argument("--projects", metavar="DIR", help="Project library (default PARALLAX_PROJECTS, else projects/ beside bin/)")
    c.add_argument("--role", choices=("author", "worker", "lead"),
                   help="author edits, worker only proposes, lead also approves. Omit to keep an existing role.")
    place = c.add_mutually_exclusive_group()
    place.add_argument("--folder", metavar="DIR", help="With --write: only for agents opened in this folder")
    place.add_argument("--config", metavar="FILE", help="With --write: change this file")
    c.add_argument("--yes", action="store_true", help="With --write: do not ask")
    c.set_defaults(func=cmd_connect)

    n = sub.add_parser("new", help="Scaffold a standalone Blood project using Parallax SDK packages")
    n.add_argument("dir", help="Target directory for the new project")
    n.add_argument("--name", help="Blood package name (defaults to directory basename)")
    n.add_argument("--sdk", help="Path to Parallax SDK root")
    n.add_argument("--world", choices=("grid", "aster", "rime", "ember"),
                   help="Default grid for blank, Rime for Tempest, Aster for other samples")
    n.add_argument("--look", choices=("classic", "cinematic"), default="cinematic")
    n.add_argument("--mass", type=int, choices=range(1, 6), help="Salvage payload mass (default 2)")
    n.add_argument("--template", choices=("blank", *GAMES, "harbor", "circuit", "salvage", "tempest", *WEB_STARTERS), default="blank")
    n.set_defaults(func=cmd_new)

    bundle = sub.add_parser("bundle", help="Build a signed, offline source kit + pinned compiler bundle")
    bundle.add_argument("--kit", default=str(ROOT / "bin" / "parallax-kit.tar.gz"))
    bundle.add_argument("--blood-archive", required=True)
    bundle.add_argument("--out", required=True, help="New output directory")
    bundle.add_argument("--with-survey", action="store_true",
                        help="Also include the native terrain survey for project MCP tools")
    bundle.add_argument("--with-studio", action="store_true",
                        help="Include every program that making and handing out games needs")
    bundle.add_argument("--with-host", nargs="?", const=str(ROOT / "bin"), metavar="BIN_DIR",
                        help="Include this host's release parallax and forge binaries (default bin/)")
    bundle.add_argument("--sign-key", required=True, help="Private signing key (OpenSSL Ed25519 PEM)")
    bundle.set_defaults(func=cmd_bundle)

    cross = sub.add_parser("cross-check", help="Compile target-specific object files without linking")
    cross.add_argument("--blood")
    cross.add_argument("--entry", choices=("survey.main", "parallax.main"), default="survey.main")
    cross.add_argument("--target", choices=release.CROSS_TARGETS, action="append")
    cross.add_argument("--windows-host", action="store_true", help="Check C objects too using Wine headers on Linux")
    cross.set_defaults(func=cmd_cross_check)

    rm = sub.add_parser("release-manifest", help="Generate a release feed JSON for a source kit")
    rm.add_argument("--kit", default=str(ROOT / "bin" / "parallax-kit.tar.gz"))
    rm.add_argument("--out", default=str(ROOT / "bin" / "parallax-release.json"))
    rm.add_argument("--channel", default="stable")
    rm.add_argument("--version", default=ENGINE_VERSION)
    rm.add_argument("--blood-version", default=PINNED_BLOOD)
    rm.add_argument("--url", help="Relative or local path for kit_url (defaults to kit basename)")
    rm.set_defaults(func=cmd_release_manifest)

    ins = sub.add_parser("install-slot", help="Atomically verify and install an engine slot")
    ins.add_argument("--kit", required=True)
    ins.add_argument("--sha256", required=True)
    ins.add_argument("--version", required=True)
    ins.add_argument("--blood-version", required=True)
    ins.add_argument("--home", required=True, help="Parallax hub home directory")
    ins.add_argument("--no-activate", action="store_true")
    ins.set_defaults(func=cmd_install_slot)

    up = sub.add_parser("update", help="Check or apply an atomic side-by-side slot update from a local feed")
    up.add_argument("--feed", required=True, help="Path to parallax-release.json")
    up.add_argument("--home", required=True, help="Parallax hub home directory")
    up.add_argument("--apply", action="store_true", help="Verify and install the update")
    up.add_argument("--public-key", default=os.environ.get("PARALLAX_UPDATE_KEY") or None,
                    help="Trusted PEM key for detached signatures (default PARALLAX_UPDATE_KEY)")
    up.set_defaults(func=cmd_update)

    use = sub.add_parser("use", help="Go back to an installed version without its release file, or list what is installed")
    use.add_argument("version", nargs="?", help="Such as 0.1.0. Without it, list the installed versions")
    use.add_argument("--home", required=True, help="Parallax hub home directory")
    use.set_defaults(func=cmd_use)

    cp = sub.add_parser("copy-project", help="Copy a project to a new folder, without its exports and history")
    cp.add_argument("project", help="Project directory containing parallax.json")
    cp.add_argument("dir", help="New directory")
    cp.set_defaults(func=cmd_copy_project)

    ug = sub.add_parser("upgrade-project", help="Atomically upgrade a project's vendored SDK and toolchain pin")
    ug.add_argument("project", help="Project directory containing parallax.json")
    ug.add_argument("--sdk", help="Path to target Parallax SDK root")
    ug.add_argument("--version", help="Require this exact SDK version")
    ug.add_argument("--blood-version", help="Require this exact SDK compiler pin")
    ug.set_defaults(func=cmd_upgrade_project)

    rollback = sub.add_parser("rollback-project", help="Restore an upgrade snapshot and preserve the current SDK")
    rollback.add_argument("project")
    rollback.add_argument("--snapshot", required=True)
    rollback.set_defaults(func=cmd_restore)
    recover = sub.add_parser("recover-project", help="Roll back an interrupted upgrade after its writer has stopped")
    recover.add_argument("project")
    recover.set_defaults(func=cmd_restore)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile, subprocess.SubprocessError) as err:
        print(f"px error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
