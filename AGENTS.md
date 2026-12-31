# If you were asked to make a game with Parallax

Keep the creator's brief. Ask what to build only if the idea is missing. You can leave Studio closed. Show the resolved games folder (default `~/ParallaxGames`) and ask whether this client may **edit games** throughout it or **propose changes** to saved games for review in F4. Stop on decline. Leave the engine and personal client settings alone.

After agreement run setup for this client and the chosen folder. For example, to propose through Codex with a confirmed default folder, run

```sh
./start --agent --client codex --role worker --folder "$HOME/ParallaxGames"
```

Use `author` for agreed edits. Other client keys include `claude`, `gemini`, `agy`, `opencode` and `cursor`. Only add `--yes` with explicit permission to use an unfamiliar nonempty folder. Repairs retain existing access when you omit the role. Widening proposal access requires separate consent and `--role author --allow-upgrade`.

Read the games folder's `AGENTS.md`. Respect the client's trust prompts. Stop on setup failure or refusal. Before reporting a connection, call `project_list` with `{"include_access":true}` through this client. Match both IDs, the role and the persistent session against setup. For an existing game, verify the saved revision with `project_inspect`. Repeat after restart. If the tools are unavailable and local commands are allowed, use setup's exact scoped command to verify temporary one-shot access. Describe it as temporary. Stop on any mismatch.

# Working on Parallax

This folder is a Blood 0.0.26 workspace with an experimental engine, an exploration demo and a game called Beacon Rescue. To set up the compiler and the native libraries, see [tools/PACK.md](tools/PACK.md). [README.md](README.md) gives a guided tour and explains the measurements. [ROADMAP.md](ROADMAP.md) lists the 18 experiments and their limits.

## Start here

For an agent-built game use an isolated project library and the [MCP rehearsal](tools/MCP.md#rehearse-an-agent-team). Keep workers proposal-only. Only explicitly designated review leads should receive the additional decision tool. Use stable IDs, test the actual game loop and inspect the rendered result. Keep the native scene parser, Survey and Python MCP format aligned. Plain saves use PXS v4, names and group paths use v5.

For [Tempest](TEMPEST.md), keep the SDK host, Forge and Survey together. `make all` builds all three. The six village GLBs come from Forge at project creation. Keep the five mission IDs stable when editing and exercise `--tempest-replay` on each terrain. Run the [team demo](tools/MCP.md) against a new disposable library. Use proposal-only servers for workers. F4 is the local review point. Test native viewport gestures and unsaved-edit guards with `tools/test_team_flow.py`.

For [Circuit](GAMEPLAY.md), keep the built-in data-only path independent from the explicitly trusted source build. Keep shaders in both the kit and the player manifest. [Project MCP](tools/MCP.md) is selected by PARALLAX_PROJECTS. Keep its stdio output clean and run checkout tests with that variable unset. The editor and MCP cooperate via POSIX directory locks. Test conflict, rollback, reload and export while editing. [Cinematic](CINEMATIC.md) is a project look with a Classic fallback. Preserve the sample renderer and v1–v3 readers.

Read [STUDIO.md](STUDIO.md) for current authoring controls. The default launch now opens the Project Hub. [studio.blood](studio.blood) owns session transitions, [project.blood](project.blood) owns project files, editing and play snapshots, and [graphics/studio.c](graphics/studio.c) handles SDL events and widgets. Keep `make studio-test` and the [native verification](tools/verify_native.py) passing. [PORTABILITY.md](PORTABILITY.md) describes signed local installation and project recovery. Keep personal projects, test keys and local release feeds out of source archives.

Run commands in this directory. The Makefile uses the offline compiler in `../.blood-tools/0.0.26/` and caches in `../../.parallax-cache/`. Use `make` to build, `make rescue` to play, `make journey` for the interactive million-star trip, `make harbor` to edit the island and `./bin/parallax --help` for individual scenes. Keep the executable in `bin/` so its relative model and shader paths resolve.

For a quiet verification run use the following commands.

```sh
BLOOD_NO_VERDICT_CACHE=1 make check test asan
SDL_VIDEODRIVER=offscreen make integration smoke
```

Inspect the reported GPU before interpreting timings. The replay checks the full route in a single GL context including descent, takeoff, changing a setting, switching to wireframe and returning to the galaxy. The native tests exercise Blood logic. The ASan target unsets the forced GLX vendor for these processes, since they never open a graphics context and the forced NVIDIA driver retains startup allocations. Leak detection stays enabled. The separate integration tests exercise the real renderer and local MCP bridge. Capture the result of visual changes with `./bin/parallax --scene flight --edit --capture bin/check.png`.

## Reusing the code

- A second game can start with a new package directory in this workspace. Add its path to `workspace.blood`, give its package a unique name and add `Dep { name: "engine" }` to its dependencies. The root [package.blood](package.blood) shows how to link the optional native host. The package names and compiler version are local to this workspace.
- [engine/orbit.blood](engine/orbit.blood) supplies time and the orbit camera. [engine/profile.blood](engine/profile.blood) provides a zero-allocation rolling CPU/GPU stage profiler (`--profile` and live **F3** telemetry). [engine/spatial.blood](engine/spatial.blood) provides reusable `Vec3`, `Aabb3`, `Sphere`, column-major `trs_y`/`mul_mat4`/`transform_aabb`, and 6-plane `Frustum` / batch `cull_spheres`. Advance the clock once per frame with elapsed nanoseconds. Run fixed simulation updates for each new tick at 1/120 s. The clock caps long stalls at 250 ms.
- [engine/mesh.blood](engine/mesh.blood) builds indexed triangles. [graphics/mesh.c](graphics/mesh.c) uploads them and draws instances using persistent `GL_DYNAMIC_DRAW` instance VBOs (`glBufferSubData` fast path). Each vertex has eight floats in position, normal and UV order. Indices are unsigned 32-bit. Instance transforms are column-major 4×4 matrices. [engine/pilots.blood](engine/pilots.blood) shows how to steer a group and emit its transforms.
- [surface/](surface/) provides 8-wide AVX2 SIMD seeded terrain (`island.blood`, zero-copy `fill_strip`), reusable zero-copy world streaming (`streamer.blood`, `RegionStreamer`), SIMD patch bounds & 16 m macro-cell elevation pyramids + conservative 1D horizon occlusion (`tiles.blood`), hierarchical 128 m / 16 m / 2 m analytical triangle DDA raycasting & LOS (`query.blood`), 1D sort-and-sweep rigid debris physics scaling up to 2,048 bodies (`debris.blood`), local-culled & node-memoized dynamic A* replanning (`trail.blood`), collision, coyote/buffered jumps, and flight. Coordinates use metres and Y points up. Terrain generation needs a Blood task provider (or use `fill_strip_serial` for single-core callers). The [renderer](land.c) shares the height grid, tile size and triangle diagonal with the Blood sampler and streams incremental polyphase mipmaps into persistent immutable atlases.
- Run `make engine-bench` (`blood bench engine surface assets swarm routes`) for the 15-benchmark statistical CPU engine suite covering SIMD terrain, patch indexing, horizon culling, 4 km pyramid-DDA raycasting, dynamic A*, 512-body broadphase debris, AoSoA-8 SIMD orbits, 32k traffic, 4k frustum culling, multi-node GLB decode, and 2,400-star k-NN routing.
- [survey/](survey/) (`bin/survey`) is a standalone headless Blood engine consumer depending on `engine`, `surface`, `assets` and `forge` with zero C, SDL3 or OpenGL dependencies (`./bin/survey --all` completes in ~41 ms).
- [forge/](forge/) (`bin/forge`) generates deterministic procedural GLB 2.0 models: the packaged lighthouse and rowboat (`--kind lighthouse`, `--kind rowboat`), timber lookouts (`--kind lookout`) and multi-node coastal research stations with a rotated child dock crane (`--kind station`).
- [swarm/](swarm/) implements an 8-wide AoSoA SIMD leapfrog integrator (`orbits.blood`, zero gather/scatter shuffles) and seeded star generation (`stars.blood`). [routes/](routes/) implements the original game's network and is exercised by `make compare`. That optional comparison reads the sibling project.
- [travel.blood](travel.blood), [network.blood](network.blood) and [main.blood](main.blood) are the example game. Named worlds, camera presets, the original survey craft and its material IDs, and the overlay are specific to this demo. [desktop.c](desktop.c), [scenery.c](scenery.c) and the GLSL programs still include scene-specific rendering. Preserve the original demo as a reference when extracting a shared host.


## Working with a scene

- Run `./bin/parallax --scene harbor --model models/lookout.glb --layout layouts/twins.pxs --capture bin/harbor.png` for a repeatable asset check. Use `--second` to set the second GLB. The two asset paths and layout are separate inputs. Single-slot saves retain the original format. [workshop.blood](workshop.blood) owns placement, edit history and scene persistence. **K** and **L** in the inspector use the active island’s save file. Preserve a user's saved layout.
- [assets/](assets/) reads static indexed GLB 2.0 scenes including multi-node parent-child DAGs, multi-primitive meshes, optional omitted UVs, embedded PNG/JPEG textures, and synthesized sRGB+ORM palette PNGs for multi-material untextured GLBs. The host decodes embedded PNG or JPEG images. Keep vertex formats, texture slots, instance groups, shadow transforms, `px_draw` config length (`nc == 33`) and the main render pass consistent across [main.blood](main.blood), [desktop.c](desktop.c), [graphics/material.c](graphics/material.c) and the [shaders](shaders/). Use [tools/test_layout.py](tools/test_layout.py) for checks involving the whole executable.
- [engine/traffic.blood](engine/traffic.blood) handles ordered lanes at 30 Hz with revision-cached packing and resident GPU VBO reuse between ticks. [surface/](surface/) contains movement, contact, tile/canopy visibility, debris, raycasting and joint animation. [passage.blood](passage.blood) guides the orbital approach. [sound.blood](sound.blood) produces stereo samples with biome-aware coastal ambience for SDL and the movie. If a control changes, check [replay.blood](replay.blood), [tour.blood](tour.blood), the help text, the **F1** controls card and the overlay.
- See [tools/MCP.md](tools/MCP.md) for local agent commands, Blender conversion and refinement. Run `make blender-test` with Blender installed for the real round trip. [tools/LOCAL.md](tools/LOCAL.md) describes the optional CPU image-to-GLB tool. Use a fresh name under `imports/` for personal assets. The runtime can work offline without Tripo, Python, Blender or model weights.
- Keep new game rules and content in the consuming game. Include new engine files in the explicit [kit manifest](tools/pack.py). Run `make kit` and verify a clean extraction before handing it off. Copy only the files needed for the next project and check asset rights before external distribution.

## Islands and missions

Start the continuous Rime to Ember demo with `make rtx PLAY="--crossing --autoplay"`. The flight and its replay live in [crossing.blood](crossing.blood). Each movement step must use the current grid until the next grid, chart, patch bounds and texture are complete. Run `--crossing --replay` after changes to the camera, samplers or shader coordinates. Four pairs of full-frame reads check both boundaries in both directions outside the timing sample. Detached missions keep their single-island lighting and movement limits.

Run `make rtx PLAY=--islands` on the laptop. [islands.blood](islands.blood) shares the 32-strip streaming path between live travel, movie export and `--islands --replay`. Keep the last grid edge, incremental patch bounds, chart shading and GPU upload in sync. Test cancellation, retargeting, queued departures and pins after a swap. K/L in the inspector use `coast.pxs`, `rime.pxs` or `ember.pxs` in bin according to island. Preserve all personal layouts and mission saves.

`make rtx PLAY="--icebound --autoplay"` follows the local A* route around the inlet. [surface/trail.blood](surface/trail.blood) tests static collision footprints and grade, then runs the patrol animation between turns. Keep the route, map, checkpoints, clock and automated controller in agreement. Test the real mission and the synthetic blocked paths. The snapshot in bin/icebound.pxsave is independent of the first two missions.

## Laptop and second mission

Read [LAPTOP.md](LAPTOP.md) for the Intel and NVIDIA results. Use `make road PLAY=--storm` or `make rtx PLAY=--storm`. [checkpoint.blood](checkpoint.blood) stores objectives separately from editor layouts. Preserve both .pxsave files in bin. The lighthouse and the rowboat in models/ come from [Forge](forge/) and must ship in the kit. Run `./bin/forge NEW.glb --kind rowboat` after changing the code, and `tools/test_samples.py`. Personal files in imports/ stay separate. The two legs of the new route meet at the boat. Validate both against the real coast and check the radio call and restart. The original GPU and test numbers in older notes came from the desktop.

## Game and quality checks

[rescue.blood](rescue.blood) handles Beacon Rescue and its automated controller. [GUIDE.md](GUIDE.md) describes the mission, quality settings and limits. The desktop game starts with `--game`. `make rescue-movie` uses the same mission and ordinary inputs to reach the ending. Keep route validation against the actual terrain. Check the low, balanced and high profiles when modifying the render targets. The shared [lighting shader](shaders/lighting.frag) is linked with the terrain, water and prop shaders. The material sampler order and factor layout must match [assets/glb.blood](assets/glb.blood), [graphics/material.c](graphics/material.c) and [shaders/prop.frag](shaders/prop.frag).
