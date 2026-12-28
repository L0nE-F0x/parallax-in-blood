"""Create bin/parallax-kit.tar.gz from the reviewed source manifest."""

import gzip
import hashlib
import os
from pathlib import Path
import secrets
import stat
import tarfile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = "parallax-kit.tar.gz"
# Keep this list explicit. A newly imported model, layout, utility or local
# note must never become part of a handoff just because of its extension.
REQUIRED = """
.gitignore LICENSE AGENTS.md README.md ROADMAP.md STUDIO.md GUIDE.md LAPTOP.md PORTABILITY.md THIRD_PARTY_LICENSES.md Makefile checkpoint.blood
islands.blood islands_tests.blood surface/trail.blood surface/trail_tests.blood
crossing.blood crossing_tests.blood
SITE.md ANIMATION.md engine/clip.blood engine/clip_tests.blood keeper_tests.blood
surface/site.blood surface/site_tests.blood site_view.blood survey/audit.blood
tempest_save.blood tempest_save_tests.blood graphics/passes.h tools/test_passes.c tools/test_sky.py
TEMPEST.md graphics/team.h tools/test_storm.c graphics/storm.h STORM.md tools/team.py tools/test_team_flow.c tools/test_team_flow.py
forge/beacon.blood forge/rowboat.blood forge/village.blood tools/team_demo.py tempest.blood tempest_tests.blood weather.blood engine/quest.blood engine/quest_tests.blood
SALVAGE.md salvage.blood salvage_tests.blood engine/rig.blood engine/rig_tests.blood engine/tow.blood engine/tow_tests.blood
tools/project_review.py CINEMATIC.md GAMEPLAY.md environment.blood game_host.blood game.blood engine/triggers.blood engine/triggers_tests.blood
studio.blood recovery.blood project.blood project_tests.blood
graphics/studio.c graphics/studio.h graphics/blood_mark.h graphics/welcome.h graphics/studio_theme.h graphics/studio_home.h graphics/studio_search.h graphics/studio_settings.h graphics/studio_tour.h shaders/welcome.png shaders/title.bin tools/render_welcome.py graphics/credit.h graphics/motion.h graphics/present.h tools/test_credit.c tools/test_motion.c tools/test_present.c tools/motion_check.py
graphics/temporal.h shaders/history.frag shaders/stage.frag graphics/stb_image.h
graphics/ui.c graphics/ui.h graphics/ui_font.h graphics/ui_font_license.txt graphics/build_font.py
shaders/ui.vert shaders/ui.frag shaders/ui_font.bin
tools/verify_native.py tools/test_material.c tools/test_ui.c tools/test_studio_flow.c tools/test_studio_flow.py tools/px_release.py tools/player.py tools/test_player.py tools/project_mcp.py tools/test_project_mcp.py tools/build_game.py tools/test_build_game.py
workspace.blood package.blood main.blood network.blood passage.blood replay.blood rescue.blood rescue_tests.blood
scene_tests.blood sound.blood sound_tests.blood tour.blood travel.blood travel_tests.blood
workshop.blood workshop_tests.blood
audio.c desktop.c land.c land.h scenery.c scenery.h
assets/package.blood assets/assets_bench.blood assets/geometry.blood assets/glb.blood assets/glb_tests.blood
engine/package.blood engine/engine_bench.blood engine/mesh.blood engine/mesh_tests.blood
engine/orbit.blood engine/orbit_tests.blood engine/pilots.blood engine/pilots_tests.blood
engine/profile.blood engine/profile_tests.blood
engine/spatial.blood engine/spatial_tests.blood
engine/traffic.blood engine/traffic_tests.blood
forge/package.blood forge/main.blood forge/atlas.blood forge/beams.blood
forge/station.blood forge/tower.blood forge/forge_tests.blood
graphics/gl_api.c graphics/gl_api.h graphics/material.c graphics/material.h graphics/mesh.c graphics/mesh.h
layouts/twins.pxs layouts/harbor.pxs models/lighthouse.glb models/lookout.glb models/rowboat.glb
routes/package.blood routes/benchmark.blood routes/galaxy.blood routes/graph.blood routes/graph_tests.blood routes/routes_bench.blood
shaders/clouds.frag shaders/cosmos.frag shaders/finish.frag shaders/land.frag shaders/land.vert
shaders/landsea.frag shaders/landtrees.frag shaders/landtrees.vert shaders/lighting.frag shaders/links.frag shaders/links.vert
shaders/path.frag shaders/path.vert shaders/planet.frag shaders/planet.vert shaders/prop.frag
shaders/prop.vert shaders/screen.vert shaders/shadow.frag shaders/shadow.vert shaders/stars.frag
shaders/snow.vert shaders/snow.frag shaders/gate.vert shaders/gate.frag
shaders/stars.vert shaders/traffic.frag shaders/traffic.vert shaders/volume.frag
surface/package.blood surface/contact.blood surface/contact_tests.blood
surface/debris.blood surface/debris_tests.blood surface/island.blood
surface/patrol.blood surface/patrol_tests.blood surface/pilot.blood surface/query.blood surface/query_tests.blood
surface/streamer.blood surface/streamer_tests.blood surface/surface_bench.blood
surface/surface_tests.blood surface/tiles.blood surface/tiles_tests.blood
surface/walker.blood surface/walker_tests.blood
survey/package.blood survey/main.blood survey/survey_tests.blood
swarm/package.blood swarm/orbits.blood swarm/stars.blood swarm/swarm_bench.blood swarm/swarm_tests.blood
tools/LOCAL.md tools/MCP.md tools/PACK.md tools/generate_local.py tools/graph.mjs
tools/measure.mjs tools/original.mjs tools/pack.py tools/parallax_mcp.py
tools/prepare_glb.py tools/px.py tools/grid_primitives.py tools/refine_blender.py tools/setup_local.sh tools/test_layout.py tools/test_mcp.py tools/test_px.py
""".split()
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def add_file(archive, name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or len(path.parts) > 2:
        raise ValueError(f"Unsafe manifest entry {name}")
    # Each entry has at most one directory below ROOT. Pin that directory,
    # then open the file relative to it, refusing symlinks at both levels.
    parent = os.open(ROOT / path.parent, DIR_FLAGS)
    try:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    finally:
        os.close(parent)
    with os.fdopen(fd, "rb") as source:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"Expected a regular file at {name}")
        entry = tarfile.TarInfo("parallax/" + name)
        entry.mode = 0o755 if name == "tools/setup_local.sh" else 0o644
        entry.size = before.st_size
        archive.addfile(entry, source)
        after = os.fstat(fd)
        if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
            raise ValueError(f"Source changed during packing. Retry after saving {name}")


def write_kit(out):
    names = sorted(REQUIRED)
    if len(set(names)) != len(names):
        raise ValueError("Duplicate manifest entry")
    count = 0
    # TarInfo starts with zero timestamps and IDs, and empty owner/group names.
    # Suppress both the temporary name and the wall clock in the gzip header.
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=6) as gz:
        with tarfile.open(mode="w|", fileobj=gz, format=tarfile.USTAR_FORMAT) as archive:
            for name in names:
                try:
                    add_file(archive, name)
                except FileNotFoundError:
                    raise ValueError(f"Required source missing: {name}") from None
                count += 1
    out.seek(0)
    return count, hashlib.file_digest(out, "sha256").hexdigest()


def main():
    (ROOT / "bin").mkdir(exist_ok=True)
    directory = os.open(ROOT / "bin", DIR_FLAGS)
    temporary = ".kit-" + secrets.token_hex(10)
    try:
        try:
            current = os.stat(OUTPUT, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISREG(current.st_mode):
                raise ValueError("Refusing to replace a non-regular output")
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "w+b") as out:
                count, digest = write_kit(out)
            os.replace(temporary, OUTPUT, src_dir_fd=directory, dst_dir_fd=directory)
        except BaseException:
            os.unlink(temporary, dir_fd=directory)
            raise
    finally:
        os.close(directory)
    print(f"bin/{OUTPUT} | {count} files | SHA-256 {digest}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, tarfile.TarError) as error:
        raise SystemExit(f"Could not pack Parallax. {error}") from error
