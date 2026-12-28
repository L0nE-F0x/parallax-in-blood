# Working on Parallax

Use this guide for changes to the engine, editor or sample games. Read the [overview](README.md), [roadmap](ROADMAP.md) and [source kit instructions](tools/PACK.md) before changing an interface. Pin the compiler and its standard library to Blood 0.0.24. Keep portable simulation in Blood and native APIs narrow. Preserve personal imports, saves, layouts, running sessions and previous archives.

## Start here

For [Tempest](TEMPEST.md), keep the SDK host, Forge and Survey together. `make all` builds all three. The six village GLBs come from Forge at project creation. Keep the five mission IDs stable when editing and exercise `--tempest-replay` on each terrain. Run the [team demo](tools/MCP.md) against a new disposable library. Use proposal-only servers for workers. F4 is the local review point. Test native viewport gestures and unsaved-edit guards with `tools/test_team_flow.py`.

For [Circuit](GAMEPLAY.md), keep the built-in data-only path independent from the explicitly trusted source build. Keep shaders in both the kit and the player manifest. [Project MCP](tools/MCP.md) is selected by PARALLAX_PROJECTS. Keep its stdio output clean and run checkout tests with that variable unset. The editor and MCP cooperate via POSIX directory locks. Test conflict, rollback, reload and export while editing. [Cinematic](CINEMATIC.md) is a project look with a Classic fallback. Preserve the sample renderer and v1–v3 readers.

Read [STUDIO.md](STUDIO.md) for current authoring controls. The default launch now opens the Project Hub. [studio.blood](studio.blood) owns session transitions, [project.blood](project.blood) owns project files, editing and play snapshots, and [graphics/studio.c](graphics/studio.c) handles SDL events and widgets. Keep `make studio-test` and the [native verification](tools/verify_native.py) passing. [PORTABILITY.md](PORTABILITY.md) describes signed local installation and project recovery. Keep personal projects, test keys and local release feeds out of source archives.

Run commands from the repository root. The [Makefile](Makefile) searches the SDK, its parent and then PATH. Set `BLOOD` to the compiler's absolute path to override discovery. Set `CACHE` to a writable directory outside Git. Use `make` to build, `make rescue` to play, `make journey` for the interactive million-star trip, `make harbor` to edit the island and `./bin/parallax --help` for individual scenes. Keep the executable in `bin/` so its relative model and shader paths resolve.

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
- [Survey](survey/) is a headless Blood consumer. Run `./bin/survey --all` to audit each island.
- [Forge](forge/) builds procedural GLBs from deterministic seeds. Run `./bin/forge --help` to see the available model families and layout generator.
- [Swarm](swarm/) implements the seeded stars and SIMD leapfrog integrator. [Routes](routes/) builds the galactic travel network. `make bench` exercises local workloads. The optional `make compare` and `make measure` targets require a separate trusted JavaScript reference implementation. See [benchmarking](LAPTOP.md).
- [travel.blood](travel.blood), [network.blood](network.blood) and [main.blood](main.blood) are the example game. Named worlds, camera presets, the original survey craft and its material IDs, and the overlay are specific to this demo. [desktop.c](desktop.c), [scenery.c](scenery.c) and the GLSL programs still include scene-specific rendering. Preserve the original demo as a reference when extracting a shared host.


## Working with a scene

- Run `./bin/parallax --scene harbor --model models/lookout.glb --layout layouts/twins.pxs --capture bin/harbor.png` for a repeatable asset check. Use `--second` to set the second GLB. The two asset paths and layout are separate inputs. Single-slot saves retain the original format. [workshop.blood](workshop.blood) owns placement, edit history and scene persistence. **K** and **L** in the inspector use the active island’s save file. Preserve a user's saved layout.
- [assets/](assets/) reads static indexed GLB 2.0 scenes including multi-node parent-child DAGs, multi-primitive meshes, optional omitted UVs, embedded PNG/JPEG textures, and synthesized sRGB+ORM palette PNGs for multi-material untextured GLBs. The host decodes embedded PNG or JPEG images. Keep vertex formats, texture slots, instance groups, shadow transforms, `px_draw` config length (`nc == 33`) and the main render pass consistent across [main.blood](main.blood), [desktop.c](desktop.c), [graphics/material.c](graphics/material.c) and the [shaders](shaders/). Use [tools/test_layout.py](tools/test_layout.py) for checks involving the whole executable.
- [engine/traffic.blood](engine/traffic.blood) handles ordered lanes at 30 Hz with revision-cached packing and resident GPU VBO reuse between ticks. [surface/](surface/) contains movement, contact, tile/canopy visibility, debris, raycasting and joint animation. [passage.blood](passage.blood) guides the orbital approach. [sound.blood](sound.blood) produces stereo samples with biome-aware coastal ambience for SDL and the movie. If a control changes, check [replay.blood](replay.blood), [tour.blood](tour.blood), the help text, the **F1** controls card and the overlay.
- See [tools/MCP.md](tools/MCP.md) for local agent commands, Blender conversion and refinement. Run `make blender-test` with Blender installed for the real round trip. [tools/LOCAL.md](tools/LOCAL.md) describes the optional CPU image-to-GLB tool. Use a fresh name under `imports/` for personal assets. The runtime can work offline without Tripo, Python, Blender or model weights.
- Keep new game rules and content in the consuming game. Include new engine files in the explicit [kit manifest](tools/pack.py). Run `make kit` and verify a clean extraction before handing it off. Copy only the files needed for the next project and check asset rights before external distribution.

## Islands and missions

Start the continuous Rime to Ember demo with `make crossing`. The flight and its replay live in [crossing.blood](crossing.blood). Each movement step must use the current grid until the next grid, chart, patch bounds and texture are complete. Run `--crossing --replay` after changes to the camera, samplers or shader coordinates. Four pairs of full-frame reads check both boundaries in both directions outside the timing sample. Detached missions keep their single-island lighting and movement limits.

Run `make islands`. [islands.blood](islands.blood) shares the 32-strip streaming path between live travel, movie export and `--islands --replay`. Keep the last grid edge, incremental patch bounds, chart shading and GPU upload in sync. Test cancellation, retargeting, queued departures and pins after a swap. K/L in the inspector use `coast.pxs`, `rime.pxs` or `ember.pxs` in bin according to island. Preserve all personal layouts and mission saves.

`./bin/parallax --icebound --autoplay` follows the local A* route around the inlet. [surface/trail.blood](surface/trail.blood) tests static collision footprints and grade, then runs the patrol animation between turns. Keep the route, map, checkpoints, clock and automated controller in agreement. Test the real mission and the synthetic blocked paths. The snapshot in bin/icebound.pxsave is independent of the first two missions.

## Storm Signal

Launch with `make storm`. The two legs of the route meet at the Forge rowboat in `models/`. Check the radio call, restart and both legs against the coast. [Checkpoints](checkpoint.blood) store mission objectives separately from editor layouts.

## Game and quality checks

[rescue.blood](rescue.blood) handles Beacon Rescue and its automated controller. [GUIDE.md](GUIDE.md) describes the mission, quality settings and limits. The desktop game starts with `--game`. `make rescue-movie` uses the same mission and ordinary inputs to reach the ending. Keep route validation against the actual terrain. Check the low, balanced and high profiles when modifying the render targets. The shared [lighting shader](shaders/lighting.frag) is linked with the terrain, water and prop shaders. The material sampler order and factor layout must match [assets/glb.blood](assets/glb.blood), [graphics/material.c](graphics/material.c) and [shaders/prop.frag](shaders/prop.frag).
