"""Create bin/parallax-kit.tar.gz from the reviewed source manifest."""

import gzip
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from verify_native import depth
OUTPUT = "parallax-kit.tar.gz"
# Keep this list explicit. A newly imported model, layout, utility or local
# note must never become part of a handoff just because of its extension.
REQUIRED = """
history_world.blood studio_scenery.blood studio_squares.blood studio_squares_tests.blood tools/test_studio_squares.py tools/test_route_history.py
engine/gait.blood engine/gait_tests.blood
engine/walkways.blood engine/walkways_pick.blood engine/walkways_save.blood engine/walkways_tests.blood
engine/walkways_transit.blood engine/walkways_transit_save.blood engine/walkways_transit_tests.blood
surface/sole.blood surface/sole_tests.blood
TIDEFORCE.md engine/flotation_cell.blood engine/flotation_cell_tests.blood play/basin_snapshot.blood
tideforce/package.blood tideforce/checkpoint.blood tideforce/coupling.blood tideforce/coupling_tests.blood
tests/tideforce/package.blood tests/tideforce/study.blood tests/tideforce/check.py tests/tideforce/check.cjs
engine/support_pose.blood engine/support_pose_tests.blood
FLOTATION.md engine/flotation.blood engine/flotation_predict.blood engine/flotation_save.blood engine/flotation_tank.blood engine/flotation_tests.blood
CHAINS.md engine/chain.blood engine/chain_predict.blood engine/chain_save.blood engine/chain_solve.blood engine/chain_step.blood engine/chain_tests.blood
engine/grip.blood engine/grip_tests.blood
assets/live_rig.blood assets/live_rig_tests.blood assets/live_aim.blood assets/live_aim_tests.blood
engine/pelvis.blood engine/pelvis_tests.blood
engine/footing.blood engine/footing_tests.blood
BODIES.md CROWD.md tools/rigs/traverse.py tools/rigs/traverse.cjs
engine/box_page.blood engine/box_page_tests.blood engine/box_sweep.blood
engine/crowd_motion.blood engine/crowd_motion_tests.blood
browser/engine/impact.js
engine/hinge.blood engine/hinge_step.blood engine/hinge_save.blood engine/hinge_tests.blood
engine/bodies.blood engine/bodies_contact.blood engine/bodies_save.blood engine/bodies_step.blood engine/bodies_tests.blood
tests/bodies/check.py tests/bodies/check.cjs tests/bodies/demo.blood tests/bodies/package.blood
engine/crowd.blood engine/crowd_save.blood engine/crowd_step.blood engine/crowd_tests.blood
tests/crowd/check.py tests/crowd/check.cjs tests/crowd/demo.blood tests/crowd/package.blood tests/crowd/save.blood
browser/play/README.md browser/play/checks/bundle.mjs browser/play/checks/check.cjs
browser/play/checks/demo.mjs browser/play/checks/perf.cjs browser/play/checks/orders.mjs browser/play/checks/samples.mjs browser/play/checks/shapes.mjs
browser/play/checks/test.mjs browser/play/embed.mjs browser/play/light.js browser/play/effects.js browser/play/host.js browser/play/index.html browser/play/levels.js
browser/play/mixer.js browser/play/checks/mixer.mjs browser/play/checks/heard.cjs browser/play/checks/replay-audio.cjs browser/play/checks/code.cjs browser/play/checks/lamp.cjs tools/test_web_sounds.py tools/test_web_code.py
browser/play/input.js browser/play/look.js browser/play/main.js browser/play/pace.js browser/play/plan.js
browser/play/programs.js browser/play/replay.mjs browser/play/save.js browser/play/savefile.mjs
browser/play/sound.js browser/play/stage.js browser/play/style.css browser/play/ui.js browser/play/view.js
browser/play/motion.js browser/play/gputime.js browser/play/checks/gltime.mjs browser/play/checks/gputime.mjs browser/play/checks/motion.cjs browser/play/checks/recovery.cjs
browser/play/pick.js browser/play/checks/pick.cjs
browser/play/webgpu.js browser/play/wgsl.js browser/play/compute.js browser/play/checks/compute.cjs browser/play/checks/gpu.cjs
graphics/play_screen.h music.blood clips.blood clips_host.blood clips_tests.blood play_host.blood play_host_tests.blood play_replay.blood scene_play.blood
scene_play_tests.blood shaders/ground.frag shaders/air.frag shaders/air.vert shaders/grass.frag shaders/grass.vert shaders/look.glsl graphics/look.h play/look.blood play/wake.blood play/wake_tests.blood play/particles.blood play/particles_tests.blood play/particle_contact.blood play/particle_contact_tests.blood play/burst_track.blood play/burst_track_tests.blood play/lamps.blood play/lamps_tests.blood play/look_tests.blood
tools/look_chart.py tools/test_look.py shaders/spark.frag shaders/spark.vert tools/test_play_flow.c
graphics/studio_sheet.h graphics/studio_keys.h graphics/studio_menu.h graphics/studio_games.h graphics/picture.h shaders/picture.vert shaders/picture.frag
graphics/studio_levels.h
studio_lights.blood studio_lights_tests.blood studio_history.blood studio_history_land.blood studio_history_tests.blood studio_consequences.blood
studio_sheet.blood studio_sheet_tests.blood studio_line.blood studio_line_tests.blood
tools/test_play_flow.py
play/check_placed.blood play/footing_tests.blood play/footsteps.blood play/footsteps_tests.blood
playtest/goals.blood playtest/pilot.blood playtest/plan.blood playtest/replay.blood playtest/heard.blood playtest/run.blood
playtest/search.blood playtest/terrain.blood play/scout.blood playtest/landing.blood playtest/leaps.blood playtest/effort.blood
playtest/pilot_tests.blood playtest/unused.blood
play/fight_tests.blood play/rule_tests.blood play/solid_tests.blood
play/check_tests.blood
WORLD.md browser/regions/embed.mjs browser/regions/index.html browser/regions/layer.js browser/regions/gpulayer.js browser/regions/models.js
browser/regions/visibility.js browser/regions/visibility.cjs
browser/regions/regions.wasm browser/regions/rules.js browser/regions/run.mjs browser/regions/shader.js
browser/regions/source.js browser/regions/test.mjs browser/regions/view.js browser/regions/worker.js
graphics/regions.c graphics/regions.h regions/changes.blood regions/format.blood regions/package.blood regions/regions_tests.blood
regions/simplify.blood regions/solids.blood regions/stream.blood regions/view.blood regions_host.blood regions_host_tests.blood regions_run.blood
regionsweb/exports.blood regionsweb/package.blood shaders/regions.glsl
tools/region_world.py tools/regions.py tools/test_regions.py tools/test_regions_host.py
play/camera.blood play/camera_tests.blood play/levels.blood play/levels_tests.blood playtest/levels.blood tools/test_levels.py tools/levels_chrome.cjs tools/test_web_levels.py
playtest/chain.blood playtest/chain_tests.blood
play/scenery.blood play/scenery_tests.blood play/carry.blood play/inventory.blood play/inventory_tests.blood play/guidance.blood play/guidance_tests.blood play/carry_tests.blood play/world.blood play/world_tests.blood
play_levels.blood play_levels_tests.blood play_records.blood play_records_tests.blood
level_list.blood level_page.blood level_list_tests.blood sound_list.blood sound_list_tests.blood
playtest/limits_tests.blood
PLAY.md browser/play/play.wasm browser/play/test_runtime.mjs play/api.blood play/check.blood play/doc.blood
INSPECT.md play/observation.blood play/consequences.blood play/observation_diff.blood play/observation_tests.blood
playtest/inspect.blood playtest/inspect_page.blood tools/observe.py tools/test_observe.py tools/moment.py
BASIN.md play/basin.blood play/basin_step.blood play/basin_sample.blood play/basin_save.blood
play/basin_tests.blood play/basin_io_tests.blood
host/stage.blood
basinweb/package.blood basinweb/exports.blood basinweb/demo.blood basinweb/measure.blood basinweb/test.mjs
play/emit.blood play/encode.blood play/flow.blood play/harm.blood play/impacts.blood play/impacts_tests.blood play/motion.blood play/number.blood
play/package.blood play/parse.blood play/play_tests.blood play/player.blood play/random_scenes.mjs play/rules.blood
play/samples/bad-ally-needs-goal.pxs play/samples/bad-dangling-link.pxs play/samples/bad-dash-is-off.pxs
play/samples/bad-door-never-opens.pxs play/samples/bad-format-count.pxs play/samples/bad-format-magic.pxs
play/samples/bad-format-range.pxs play/samples/bad-format-text.pxs play/samples/bad-never-shown.pxs
play/samples/bad-no-attack.pxs play/samples/bad-no-door.pxs play/samples/bad-no-goal.pxs play/samples/bad-no-lose.pxs
play/samples/bad-no-player.pxs play/samples/bad-no-template.pxs play/samples/bad-no-time-limit.pxs
play/samples/bad-no-win.pxs play/samples/bad-nothing-to-collect.pxs play/samples/bad-nothing-to-defeat.pxs
play/samples/bad-off-track.pxs play/samples/bad-outside-bounds.pxs play/samples/bad-player-flags.pxs
play/samples/bad-rule-target.pxs play/samples/bad-rule-text.pxs play/samples/bad-score-unreachable.pxs
play/samples/bad-stomp-needs-jump.pxs play/samples/bad-too-high.pxs play/samples/bad-two-players.pxs
play/samples/bad-wrong-link.pxs play/samples/climb.pxs play/samples/index.json play/samples/minimal.pxs
play/samples/rich.pxs play/samples/runner.pxs play/samples/slide.pxs play/samples/waves.pxs play/save.blood
play/save_tests.blood play/scene_tests.blood play/schema.blood play/schema_tests.blood play/solid.blood
play/heard.blood play/heard_tests.blood play/sound.blood play/start.blood play/state.blood play/touch.blood playtest/main.blood playtest/package.blood
playtest/schema.blood playtest/trace.blood playweb/exports.blood playweb/package.blood
game/package.blood game/game.blood game/parallax.blood gamerun/package.blood gamerun/built.blood gamerun/run.blood gamerun/run_tests.blood
codeweb/package.blood codeweb/exports.blood playtest/guard.blood tools/game_code.py tools/test_game_code.py tools/code_tools.py
tools/test_code_tools.py browser/play/test_code.mjs playtest/serve.blood play/wire.blood play_code.blood
play/land.blood play/land_tests.blood playtest/lands.blood squares/package.blood squares/scenery.blood squares/squares.blood squares/squares_tests.blood play_world.blood
playweb/land.blood browser/play/world.js
play_code_tests.blood GAMECODE.md tools/test_code_desktop.py tools/test_game_guide.py
browser/skin/keeper.glb browser/skin/test_parts.mjs browser/host/levels.js
tools/web_campaign.py tools/test_web_campaign.py browser/levels/README.md browser/levels/test.mjs browser/levels/check.cjs
browser_view.blood browser_view_tests.blood graphics/studio_browser.h
tools/web_rehearsal.py tools/web_inspect.mjs tools/web_inspect.py tools/test_web_inspect.py
browser/skin/proxy.mjs browser/samples/fox-idle.glb browser/samples/observatory.py browser/samples/meridian.glb
browser/samples/relay.py browser/samples/paddle.glb browser/samples/orb.glb browser/samples/star.py browser/samples/star.glb
tools/web_starters.py browser/checks/keeper.cjs tools/web_package.py tools/web_serve.py tools/test_web_folder.py tools/test_web_serve.py
browser/checks/vale.cjs browser/gpu/README.md browser/gpu/check.cjs browser/gpu/check_rail.cjs
browser/gpu/programs.js browser/gpu/renderer.js browser/gpu/surface.js browser/gpu/readback.js browser/gpu/instances.js browser/guest/README.md
browser/guest/replay.js browser/guest/test_replay.mjs browser/guest/keeper-run.json browser/guest/relay-run.json
browser/guest/keeper.json browser/guest/keeper.wasm browser/guest/keeper/game.blood browser/guest/keeper/package.blood
browser/guest/abi.blood.in browser/checks/relay.cjs browser/guest/build.py browser/guest/host.js
browser/guest/pilot.js browser/guest/relay.json browser/guest/relay.wasm
browser/guest/relay/game.blood browser/guest/relay/package.blood browser/guest/test.mjs browser/guest/test_keeper.mjs
browser/guest/test_build.py browser/guest/vale.json browser/guest/vale.wasm
browser/guest/vale/game.blood browser/guest/vale/game_tests.blood browser/guest/vale/package.blood
browser/host/controls.js browser/host/display.js browser/host/court.js browser/host/objects.js
browser/skin/README.md browser/skin/fox.glb browser/skin/actors.js browser/skin/test_actors.mjs browser/skin/fox.js
browser/skin/generate.mjs browser/skin/skin.js browser/skin/test.mjs
browser/vale/garden.js browser/vale/index.html browser/vale/main.js
browser/vale/style.css browser/vale/world.js
BROWSER.md tools/web_export.py tools/test_web_export.py browser/package.json
browser/railway/props.js browser/railway/test_props.mjs
browser/arcade/anton-400-normal.woff2 browser/arcade/anton-LICENSE.txt browser/arcade/audio.js
browser/arcade/barlow-700-normal.woff2 browser/arcade/barlow-900-italic.woff2 browser/arcade/barlow-LICENSE.txt
browser/arcade/collect.js browser/arcade/index.html browser/arcade/main.js browser/arcade/mark.svg
browser/arcade/style.css browser/arcade/view.js
browser/checks/live.cjs browser/checks/play.cjs browser/checks/preflight.mjs
browser/crew/convert_hachi.py browser/crew/glb.js browser/crew/rig.js browser/crew/runners.js browser/crew/test.mjs
browser/engine/lights.js browser/engine/forms.js browser/engine/programs.js browser/engine/renderer.js browser/engine/scene.js
browser/engine/test_scene.mjs browser/engine/ui.js
browser/gallery/check.cjs browser/gallery/grid.js browser/gallery/index.html browser/gallery/main.js browser/gallery/test.mjs
browser/railway/test_world.mjs browser/railway/world-shapes.js browser/railway/world-sky.js browser/railway/world.js
browser/runner/README.md browser/runner/build.py browser/runner/course.blood browser/runner/gameplay.blood
browser/runner/package.blood browser/runner/runner.wasm browser/runner/runner_tests.blood browser/runner/sim.js
browser/runner/state.blood browser/runner/test.mjs browser/runner/workspace.blood
.gitignore LICENSE AGENTS.md README.md BLOOD.md ROADMAP.md STUDIO.md GUIDE.md LAPTOP.md PORTABILITY.md THIRD_PARTY_LICENSES.md Makefile checkpoint.blood
islands.blood islands_tests.blood surface/trail.blood surface/trail_tests.blood
crossing.blood crossing_tests.blood
SITE.md ANIMATION.md engine/clip.blood engine/clip_tests.blood keeper_tests.blood
surface/site.blood surface/site_tests.blood site_view.blood survey/audit.blood
tempest_save.blood tempest_save_tests.blood graphics/passes.h tools/test_passes.c tools/test_sky.py
TEMPEST.md graphics/team.h tools/test_storm.c graphics/storm.h STORM.md tools/team.py tools/test_team_flow.c tools/test_team_flow.py
forge/beacon.blood forge/lighthouse.blood forge/rowboat.blood forge/village.blood tools/test_samples.py tools/team_demo.py tempest.blood tempest_tests.blood weather.blood engine/quest.blood engine/quest_tests.blood
SALVAGE.md salvage.blood salvage_tests.blood engine/rig.blood engine/rig_tests.blood engine/tow.blood engine/tow_tests.blood
tools/project_review.py CINEMATIC.md GAMEPLAY.md environment.blood game_host.blood game.blood engine/triggers.blood engine/triggers_tests.blood
studio.blood recovery.blood project.blood project_tests.blood
scene_merge.blood scene_merge_tests.blood
scene_nodes.blood engine/node_text.blood graphics/studio_nodes.h tools/agent_rehearsal.py
studio_docks.blood studio_docks_tests.blood studio_widgets.blood graphics/studio_docks.h
studio_shelf.blood studio_shelf_tests.blood studio_follow.blood studio_changes.blood studio_review.blood studio_review_tests.blood studio_invite.blood
graphics/studio.c graphics/studio.h graphics/blood_mark.h graphics/welcome.h graphics/studio_theme.h graphics/studio_home.h graphics/studio_panels.h graphics/studio_number.h graphics/studio_focus.h graphics/studio_search.h graphics/studio_settings.h graphics/studio_tour.h shaders/welcome.png shaders/starters.png shaders/title.bin tools/render_welcome.py tools/render_starters.py graphics/credit.h graphics/motion.h graphics/present.h tools/test_motion.c tools/test_present.c tools/motion_check.py
graphics/temporal.h shaders/history.frag shaders/stage.frag graphics/stb_image.h
graphics/ui.c graphics/ui.h graphics/ui_font.h graphics/ui_font_license.txt graphics/build_font.py
graphics/build_studio_font.py graphics/space-grotesk-OFL.txt graphics/anton-OFL.txt shaders/studio_font.bin
shaders/studio-mark.png shaders/studio-lockup-ink.png shaders/studio-lockup-proof.png
shaders/studio-horizon-idle.png shaders/studio-horizon-hover.png shaders/studio-horizon-pressed.png
shaders/studio-welcome-ink.png shaders/studio-welcome-proof.png
shaders/ui.vert shaders/ui.frag shaders/ui_font.bin
tools/verify_native.py tools/test_material.c tools/test_ui.c tools/test_studio_flow.c tools/test_studio_flow.py tools/px_release.py tools/player.py tools/test_player.py tools/project_mcp.py tools/test_project_mcp.py tools/build_game.py tools/test_build_game.py
workspace.blood package.blood main.blood network.blood passage.blood replay.blood rescue.blood rescue_tests.blood
scene_tests.blood sound.blood sound_tests.blood tour.blood travel.blood travel_tests.blood
workshop.blood workshop_tests.blood
PLAY_AUDIO.md play/audio.blood play/audio_tests.blood tools/replay_audio.py tools/test_replay_audio.py tools/test_web_replay_audio.py
replay_audio.blood replay_mix.blood replay_audio_events.blood replay_audio_tests.blood
audio.blood audio_tests.blood desktop.c land.c land.h scenery.c scenery.h
assets/pose.blood assets/pose_tests.blood assets/names.blood assets/names_tests.blood assets/character.blood assets/rig.blood assets/rig_map.blood assets/retarget.blood assets/retarget_tests.blood assets/ik.blood assets/pin.blood assets/pin_glb.blood assets/layer.blood assets/layer_tests.blood assets/rig_tests.blood assets/motion.blood assets/character_tests.blood
character/package.blood character/main.blood character/gather.blood tools/character.py tools/character_mesh.py tools/character_rig.py tools/character_gear.py tools/character_kinds.py tools/test_character.py tools/test_rig.py tools/rigs/step.py tools/rigs/relay.py tools/rigs/handoff.py browser/skin/check_rig.mjs
browser/skin/names.js browser/skin/motion.js browser/skin/character.js browser/skin/cast.js browser/skin/palette.js browser/skin/model.js browser/skin/sheet.cjs browser/skin/test_character.mjs tools/rigs/make.py tools/rigs/stairs.py tools/rigs/tinker.glb tools/rigs/ray.glb graphics/actors.h tools/test_actors.c tools/cast_view.c
assets/package.blood assets/assets_bench.blood assets/geometry.blood assets/glb.blood assets/glb_tests.blood assets/gltf.blood
engine/package.blood engine/engine_bench.blood engine/mesh.blood engine/mesh_tests.blood
engine/orbit.blood engine/orbit_tests.blood engine/pilots.blood engine/pilots_tests.blood
engine/profile.blood engine/profile_tests.blood
engine/cable.blood engine/cable_save.blood engine/cable_tests.blood
tests/layer/check.py tests/layer/surveyor.py
tests/cable/package.blood tests/cable/demo.blood tests/cable/check.py tests/cable/check.cjs tests/cable/viewer.html tests/cable/README.md
engine/spatial.blood engine/spatial_tests.blood engine/sweep.blood engine/sweep_tests.blood
tests/sweep/README.md tests/sweep/package.blood tests/sweep/demo.blood tests/sweep/check.py tests/sweep/check.cjs
engine/traffic.blood engine/traffic_tests.blood
forgecli/package.blood forgecli/main.blood
forge/package.blood forge/main.blood forge/atlas.blood forge/beams.blood
forge/station.blood forge/tower.blood forge/forge_tests.blood
graphics/gl_api.c graphics/gl_api.h graphics/material.c graphics/material.h graphics/mesh.c graphics/mesh.h
layouts/twins.pxs layouts/harbor.pxs models/lighthouse.glb models/lookout.glb models/rowboat.glb
routescli/package.blood routescli/main.blood
routes/package.blood routes/benchmark.blood routes/galaxy.blood routes/graph.blood routes/graph_tests.blood routes/routes_bench.blood
shaders/clouds.frag shaders/cosmos.frag shaders/finish.frag shaders/land.frag shaders/land.vert
shaders/landsea.frag shaders/landtrees.frag shaders/landtrees.vert shaders/lighting.frag shaders/links.frag shaders/links.vert
shaders/path.frag shaders/path.vert shaders/planet.frag shaders/planet.vert shaders/prop.frag
shaders/prop.vert shaders/screen.vert shaders/shadow.frag shaders/shadow.vert shaders/stars.frag
shaders/snow.vert shaders/snow.frag shaders/gate.vert shaders/gate.frag
shaders/stars.vert shaders/traffic.frag shaders/traffic.vert shaders/volume.frag
soundcli/package.blood soundcli/main.blood
soundfile/package.blood soundfile/main.blood soundfile/effect.blood soundfile/effect_tests.blood soundfile/measure.blood soundfile/soundfile_tests.blood soundfile/wav.blood
surface/package.blood surface/contact.blood surface/contact_tests.blood
surface/debris.blood surface/debris_tests.blood surface/island.blood
surface/patrol.blood surface/patrol_tests.blood surface/pilot.blood surface/query.blood surface/query_tests.blood
surface/streamer.blood surface/streamer_tests.blood surface/surface_bench.blood
surface/surface_tests.blood surface/tiles.blood surface/tiles_tests.blood
surface/walker.blood surface/walker_tests.blood
survey/package.blood survey/main.blood survey/survey_tests.blood
swarm/package.blood swarm/orbits.blood swarm/stars.blood swarm/swarm_bench.blood swarm/swarm_tests.blood
tools/spec.py tools/game_scene.py tools/game_tools.py tools/game_starter.py tools/starter_games.py tools/test_starter_games.py tools/model_kit.py tools/play_check.mjs
tools/test_game_mcp.py tools/test_export_gate.py
tools/LOCAL.md tools/MCP.md tools/PACK.md tools/generate_local.py tools/graph.mjs
tools/measure.mjs tools/original.mjs tools/pack.py tools/pack_studio.py tools/test_pack_studio.py tools/parallax_mcp.py
tools/blood_watch.py tools/test_blood_watch.py tools/connect.py tools/test_connect.py
tools/generate.py tools/test_generate.py
tools/sounds.py tools/sound_tools.py tools/test_sounds.py tools/test_sound_tools.py tests/sounds/lists.json
tools/build_player.py tools/test_blood_player.py tools/test_live.py tools/test_live.c tools/try_devices.py
host/package.blood host/window.blood host/gl.blood host/program.blood host/image.blood host/font.blood host/ui.blood
host/screen.blood host/input.blood host/actors.blood host/models.blood host/regions.blood host/player.blood host/host_tests.blood
player/package.blood player/calls.blood
tools/level_tools.py tools/test_level_tools.py
tools/prepare_glb.py tools/adopt_glb.py tools/gltf_source.py tools/join_moves.py tools/meshopt.py tools/test_adopt_glb.py tools/px.py tools/grid_primitives.py tools/refine_blender.py tools/setup_local.sh tools/test_layout.py tools/test_mcp.py tools/test_px.py
tools/world_tools.py tools/test_world_tools.py
""".split()
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def add_file(archive, name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or len(path.parts) > depth(name):
        raise ValueError(f"Unsafe manifest entry {name}")
    # Resolve every nested directory relative to its pinned parent.
    parent = os.open(ROOT, DIR_FLAGS)
    try:
        for part in path.parts[:-1]:
            child = os.open(part, DIR_FLAGS, dir_fd=parent)
            os.close(parent)
            parent = child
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


def unlisted(root, names):
    """Sources of workspace packages that the manifest forgot.

    A kit without them looks complete and fails to compile on another machine.
    """
    text = (root / "workspace.blood").read_text(encoding="utf-8")
    members = re.findall(r'"([^"]+)"', text[text.index("members"):text.index("]")])
    found = {path.relative_to(root).as_posix() for member in members
             for path in (root / member).glob("*.blood")}
    return sorted(found - set(names))


TOOL = re.compile(r"""["'](?:tools/)?(\w+\.(?:py|mjs))["']""")
PAGE = re.compile(r"""["']((?:checks|crew|guest|play|runner|skin)/[\w./-]+\.\w+)["']""")
IMPORT = re.compile(r"^\s*(?:from \.?(\w*) import (.+)|import (.+))$", re.M)
LINK = re.compile(r"""(?:from\s*|import\s*\(?\s*|url\(\s*|src=|href=)["']?(\.{1,2}/[\w./-]+)""")


def unreachable(root, names):
    """Files that a listed tool or browser page loads at run time, but the manifest forgot.

    Without them a release starts and then fails in the middle of an export.
    """
    known, missing = set(names), set()
    # web_export finds a page by its folder name, so no other file mentions it.
    pending = [*names, *(p.relative_to(root).as_posix() for p in root.glob("browser/*/index.html"))]
    seen = set()
    while pending:
        name = pending.pop()
        path = root / name
        if name in seen or not path.is_file():
            continue
        seen.add(name)
        if name not in known:
            missing.add(name)
        found = []
        if name.startswith("tools/") and path.suffix in (".py", ".mjs"):
            text = path.read_text(encoding="utf-8")
            words = [w for groups in IMPORT.findall(text) for w in re.findall(r"\w+", " ".join(groups))]
            found = [f"tools/{w}.py" for w in words] + [f"tools/{n}" for n in TOOL.findall(text)]
            found += [f"browser/{n}" for n in PAGE.findall(text)]
        elif name.startswith("browser/") and path.suffix in (".js", ".mjs", ".html", ".css"):
            text = path.read_text(encoding="utf-8")
            found = [os.path.normpath(os.path.join(os.path.dirname(name), link)) for link in LINK.findall(text)]
        pending += [f for f in found if (root / f).is_file()]
    return sorted(missing)


HOME = re.compile(rb"/(?:home|Users)/[\w.-]+/")


def private(root, names):
    """Places that name somebody's home folder. Nobody else has it, and it tells who built the kit."""
    found = []
    for name in names:
        path = root / name
        data = path.read_bytes() if path.is_file() else b""
        if b"\0" not in data[:4096]:
            found += [f"{name}:{i}" for i, line in enumerate(data.split(b"\n"), 1) if HOME.search(line)]
    return found


def write_kit(out):
    names = sorted(REQUIRED)
    if len(set(names)) != len(names):
        raise ValueError("Duplicate manifest entry")
    if missing := unlisted(ROOT, names) + unreachable(ROOT, names):
        raise ValueError("Add these sources to REQUIRED in tools/pack.py: " + ", ".join(missing))
    if named := private(ROOT, names):
        raise ValueError("Write a general path instead of a home folder: " + ", ".join(named))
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
