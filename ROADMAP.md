# Parallax · Engine roadmap

**Parallax Studio Beta 4, 2 January 2027.** [Recover and combine drafts](STUDIO.md#recover-after-an-interruption) from the project menu. Review team decisions with the keyboard. Campaigns protect progress when two windows are open. Compact browser menus keep the focused action visible. Distant crowds use simpler models and players show a clearer block when a shield stops a hit.

**Parallax Studio Beta 3, 31 December 2026.** Two people hand things over, talk, fall and get up. Characters made elsewhere get steady feet and hands. Replays look closely at a face or a hand, and sprites, drawings, fonts, maps and translations of other programs open.

**Parallax Studio Beta 2, 31 December 2026.** Crowds with timetables, gated and flooding brooks, floors that carry, story lighting, effects for hits and blocks, editable menus and keys, and five more model formats join the first beta. The [new abilities](README.md) are listed in the readme.

**Parallax Studio Beta 1, 30 December 2026.** [Ink and Proof](STUDIO.md) share a name-only blank project, construction grid, shape tray, optional landscape templates and local MCP setup. Welcome now opens the Hub. Ctrl+K finds commands and projects. Settings, About, signed local updates and two guided tours are in place. The [Workbench](STUDIO.md#arrange-the-workbench) now supports resizable panels, an expanded viewport, keyboard navigation, object search and exact numeric transforms. Named objects, nested groups and reversible multi-selection transforms now share stable IDs with MCP. The [agent rehearsal](tools/MCP.md#rehearse-an-agent-team) exercises the trusted lead and proposal-only workflow. The [browser SDK](BROWSER.md) now exports standalone games and static folders. Four games run on WebGL 2 and WebGPU. Three share a 120 Hz guest interface, including a skinned character on an authored GLB stage. Trusted writers can bootstrap games and require replay results before export. Studio can launch a standalone preview.

**Prism preview.** The [Browser tray](STUDIO.md#inspect-a-browser-game) checks scene bindings, switches preview renderers and selects an export format. The [MCP browser rehearsal](tools/MCP.md#inspect-browser-gameplay) compares real frames and the results of identical controls on saved and proposed layouts. Browser characters support multiple textured parts. Studio previews sampled motion on the starter fox. The [campaign tool](browser/levels/README.md) loads levels on demand.

**Next for browser projects.** Generalize native rig import beyond the generated single-atlas proxy. Add editable role assignments with reversible project changes. Stress test long campaigns and measure decode, upload and first-frame latency on physical mobile devices. Map shared native game components into the guest ABI, then port a small native game by hand to test the interface. Keep compilation opt-in.

The [public roadmap](https://github.com/L0nE-F0x/parallax-in-blood/blob/main/ROADMAP.md) covers live presentation and motion, animated characters and traversal tools, native platform checks, then a longer Tempest adventure. Standalone Tempest now resumes from a matching checkpoint. Verify manual end-to-end play and support recovery from damaged slots before adding the second rescue. [Launch and recovery notes](PORTABILITY.md).

The first launch introduces the [Project Hub](STUDIO.md) on Welcome. Build for creators prototyping a playable world on the laptop. The working goals are immediate scene feedback, reversible edits, portable project data and repeatable simulation at 120 Hz. Aim for a 16.67 ms frame at 1600 × 900 on the RTX 4050. Verify physical presentation separately from offscreen throughput. Use the Ink and Proof palettes, Blood red interaction cues and text labels alongside axis colors. Give the world the largest pane.

| Delivered on Linux | Next acceptance test |
| --- | --- |
| Hub, docked Workbench, [site checks](SITE.md), cancellable transform drags, F10 draft recovery and native agent review | Compare incompatible drafts, test large folder trees and verify keyboard access to every decision on a small display. |
| Blank, Harbor, [Circuit](GAMEPLAY.md) and [Salvage](SALVAGE.md), [joint clips](ANIMATION.md), tagged targets and spring cargo | Add swept cargo contacts against rotated props and a GLB skinned character with checked animation bounds. |
| 36 author [project tools](tools/MCP.md), 18 in proposal-only mode, revision checks, staged QA and bounded queues | Run a long multi-author project under contention, test an interrupted review on full storage and compare moving-camera sequences. |
| [Tempest](TEMPEST.md), inventory recipes, single-slot saves, editable village and three-boat reveal | Build a second quest with choices, portable save checkpoints and a resumable introduction. Measure first-time completion and manual takeover. |
| Six procedural village models in Forge and terrain-aware fleet channels | Add authored road splines and footprint checks. Validate steep, flooded and obstructed sites before placement. |
| [Weather](STORM.md), [Cinematic](CINEMATIC.md) water, temporal resolve, volumetric lighting, 3D trees and directional shadows | Extend ordered-part reprojection to stable IDs, check thin silhouettes, measure foreground presentation and profile the remaining chart and crossing hitches. |
| Shared batched GPU UI and self-contained PNG/JPEG decoder | Test keyboard traversal, high DPI, non-Latin text and resize behavior on physical displays. |
| Signed local updates, player file inventory, compiler pins and project upgrades | Run [native verification](PORTABILITY.md) on Windows and macOS. Recheck the dependency inventory for each platform. |

## Reference workloads

Use `make journey` for the full trip or `make harbor` for the legacy inspector. The original 18 experiments remain regression workloads.

| Phase | What works today | Next test or limit |
| --- | --- | --- |
| 1 · Galaxy | Orbit a million moving stars. Press **G** to send probes along the original routes. All 7,200 coordinates and 16,800 route indices match the original. | 2,400 systems supply the graph. A player can visit Helion. |
| 2 · 3D graphics | Orbit the planets, watch a moon pass Neris and see Vesper cast a shadow across its rings. Try `--scene rings`. | Orbits and object sizes are chosen for a good view. |
| 3 · Procedural worlds | `make islands` opens three 4,096 m square regions. Cape Aster has forested volcanic cones, Rime Sound has a glacial channel and Ember Cay has terraced sandstone. | Each island has its own seed and relief function. All three still use a common outpost location. |
| 4 · Movement and collision | **Enter** lands. **J** jumps with 110 ms coyote time and 110 ms jump buffering. Movement slides along rotated walls, steps on roofs and resolves contacts after moving buildings. [surface/query.blood](surface/query.blood) provides hierarchical 128 m / 16 m / 2 m analytical triangle DDA raycasting and LOS (~398 ns/ray, zero ridge tunneling). [engine/spatial.blood](engine/spatial.blood) provides `Vec3`, `Aabb3`, `Sphere`, `trs_y`, `mul_mat4`, and 6-plane `Frustum` batch culling. | Buildings use measured boxes or circular proxies. Trees remain scenery and there are no building interiors. |
| 5 · Terrain detail | **I**, then **V**, shows five stitched levels of detail. Distant islands use 16 m samples. [surface/island.blood](surface/island.blood) generates heights via 0-ULP bit-exact 8-wide AVX2 SIMD kernels with domain-warp culling and zero-copy `fill_strip`. [surface/streamer.blood](surface/streamer.blood) (`RegionStreamer`) streams reusable staging buffers with SIMD patch/macro-cell pyramids into persistent immutable `glTexStorage2D` atlases with incremental polyphase mipmaps. Blood performs single-pass frustum + conservative 1D horizon-occlusion culling and biome-aware canopy culling. | Two detailed grids fit in the cache. A U-turn reuses the last island in O(1). A late load holds the aircraft at the water boundary until the grid is ready. |
| 6 · Simulation | **T** shows or hides traffic near Neris. Up to 32,768 vehicles step and pack in 0.67 ms using hoisted lane bases, revision-cached packing, and a resident GPU VBO (`0.00 ms` CPU cull between 30 Hz ticks). [swarm/orbits.blood](swarm/orbits.blood) integrates 1M bodies in AoSoA-8 AVX2 SIMD (0 shuffles, 162.7 ms serial / 85.5 ms 12T DRAM-bound). Run `make engine-bench` for the 15-benchmark statistical CPU suite. | The million-body benchmark uses shared gravity and no forces between bodies (~78 GB/s memory-bandwidth bound on 12 threads). |
| 7 · Developer tools | Inspect lighting and live `(X, Y, Z)` coordinates, toggle **[F1]** Controls and **[F3]** live CPU/GPU Engine Telemetry, profile replays with `--profile`, export custom-sized `--size WxH` stills and render films. | Replays check scripted moments. Live display latency still needs human playtesting. |
| 8 · External models | Import static GLB 2.0 scenes including multi-node parent-child hierarchies, multi-primitive meshes, optional omitted UVs, embedded PNG/JPEG maps, and automatic sRGB albedo + ORM palette PNG synthesis for multi-material untextured GLBs. | Static geometry only; skeletal rigs, animations and external URIs remain unsupported. |
| 9 · Materials and shadows | **U** switches on the harbor beacon. Shared continuous archipelago atmosphere (`lighting.frag`), drifting cloud deck shadows across terrain/ocean/props/canopy, interleaved-gradient-rotated 8-tap Vogel-disk soft sun shadows, slope-gated triplanar cliff strata, alpine snow & sastrugi, smooth jittered contact AO on Balanced (6-tap) and High (12-tap), and mip-filtered coastal bathymetry. | One sun shadow map. Water traces terrain reflections. Local lights do not cast shadows. Transparent glass and hardware ray tracing remain open. |
| 10 · Agent tools and Blender | The [local MCP server](tools/MCP.md) can list models, generate procedural buildings with `forge_model`, refine models in Blender, create two-model layouts and preview them in the real engine. | Register it with a client to use it there. Blender runs a fixed offline cleanup script. Paid Tripo generation stays separate. |
| 11 · Local image to 3D | [TripoSR](tools/LOCAL.md) made a 27,995-triangle model from one drawing on the CPU. Blender reduced it to 11,999 triangles with the same embedded texture. | Decimation saves geometry. It cannot infer missing fine details or fix every generation defect. |
| 12 · Procedural models | The [Blood generator](forge/) builds two deterministic families: timber lookouts (`--kind lookout --stories 1..5`) and multi-node coastal research stations with a rotated child-node dock crane (`--kind station --bays 1..4`). | Expandable to further architecture families sharing `forge/beams.blood` and `forge/atlas.blood`. |
| 13 · Breakable objects | **G** throws a crate. Impacts can shatter other crates. Pieces exchange momentum, bounce and settle. Moving a platform wakes them. [surface/debris.blood](surface/debris.blood) uses a zero-alloc 1D Sort-and-Sweep broadphase scaling up to 2,048 bodies (`crates_with_capacity`, 67.8 µs for 512 colliding bodies). Ground debris exports obstacle footprints for dynamic navigation. | Spherical contact shapes and a bounded solver. Arbitrary mesh fracture and rigid joints remain open. |
| 14 · Animation | Pip walks with planted feet, pivots, idles, waves and waits. Icebound links those poses to a calculated route and runs budgeted 2 Hz live A* replanning when dynamic debris blocks the trail. | Other skeletons and imported animation clips remain open. |
| 15 · Audio | Boots, robot servos, jumps, crates, pickups, beacon and biome-aware coastal surf/wind (Aster, Rime fjord, Ember canyon) use distinct synthesis. **9** toggles ambience. **M** mutes everything. | Verified exported samples and SDL output to disk. Listening on the player's speakers remains a separate check. |
| 16 · Orbit to land | Press **L** over Neris, choose an island, click dry ground and press **Enter**. Arrive 60 m above your pin. Fly across either strait or return to orbit with **P**. | Orbital descent is guided. Free flight spans a finite east–west strip. Objects and walking physics use the active island. |
| 17 · Scene editor | **I** edits with live `(X, Y, Z)` readout. Use **N** to copy, **T** to switch models, **Z** / **Shift+Z** to undo/redo (64 steps), **Shift+Arrows** (5 m) / **Shift+1/2** (45°), **K** to save and **L** to reload. Both layout versions work. | 16 placements across two model slots. Choose the model paths separately when using custom GLBs. |
| 18 · Reuse | `make kit` packs the engine, demo, [Beacon Rescue](GUIDE.md), models, tests, agent guide and standalone headless consumer `bin/survey` (using `engine`, `surface`, `assets`, `forge` with zero C/SDL/OpenGL). A fresh extraction builds, tests and repacks identically. | The kit needs the Blood 0.0.26 compiler and native libraries for the graphical host; `survey/` builds headless with Blood alone. |

## First game

`make rescue` starts Beacon Rescue. The player collects power cells, brings them to Pip, escorts the robot and restores the lighthouse. The automated playthrough uses normal movement and interaction commands. It checks the ending and restart. [See the game and quality guide](GUIDE.md).

`make storm` starts **Storm Signal**. Pip has a two-leg route, with a distress call beside the rowboat between legs. The boat came through the [offline laptop workflow](LAPTOP.md). The two Cape Aster missions retain their authored routes.

`make icebound` starts the third mission on Rime Sound. The [planner](surface/trail.blood) samples the same triangles as the walker. It searches a one-metre grid, rejects wet or steep edges and occupied footprints, then checks each shortcut for clearance and cost. Icebound supplies the start and goal. The search allows at most 72 m separation per axis and 12 m of detour space beyond the endpoints. Pip plans at mission start and restart. There is no per-frame search or avoidance of moving objects. All three missions support saves, automated play and control handover.

## Continuous flight

Run `make rtx PLAY="--crossing --autoplay"` for a 5.06 km round trip from Rime Sound to Ember Cay. The [replay](crossing.blood) checks distance and clearance on every step and renders both sides of each coordinate change from a fixed viewpoint. See the [laptop results](LAPTOP.md) for timing and memory use.

## Next version: open the files people already have

Decided by the creator on 29 December 2026, after the current version: nobody should be limited by what the engine can open. This covers every kind of file a game needs, not only 3D models. Most people have Blender, but common files should not depend on it.

| Kind | Opens today | Next, in this order |
| --- | --- | --- |
| 3D models | [GLB, glTF, VRM, FBX, COLLADA, OBJ, STL, PLY, 3MF and ZIP](STUDIO.md#models-from-other-programs). BLEND and USD through Blender | Faces and swinging parts of VRM |
| Animation | Clips inside a GLB, FBX or COLLADA file, and files with clips only, BVH too, onto a character that is already in the project | |
| Pictures and textures | [PNG, JPEG, WebP, TGA, BMP, PSD, EXR, HDR, KTX2, DDS and SVG](tools/MCP.md#open-a-file-from-another-program), on a model or one of its materials, with the other maps of the set found by their names | Letters inside an SVG |
| Sound | WAV directly, MP3, OGG, FLAC, AIFF and M4A through ffmpeg | MP3 and OGG without ffmpeg |
| Fonts | [TTF, OTF, WOFF and WOFF2](tools/MCP.md#open-a-file-from-another-program), one for titles and one for texts, on desktop and in the browser | Letters beyond Western Europe |
| 2D and level data | [Tiled and LDtk maps](tools/MCP.md#open-a-file-from-another-program), square, isometric and hexagonal, as placements with their values, again after each change. [Aseprite files and sprite sheets](tools/MCP.md#open-a-file-from-another-program) as boards whose frames move | Sprites that turn to the camera |
| Text and tables | [CSV and JSON](tools/MCP.md#open-a-file-from-another-program) that place things or change their values, PO and CSV as the [second language](tools/MCP.md#open-a-file-from-another-program) of a level | Ink or Yarn for dialogue, letters beyond plain Latin |
| Video | None | MP4 and WebM for an intro or a screen in the world |

How it should work:

- **One way in.** Drop a file on Studio, or name it in one MCP call. Both use the same code and give the same answer.
- **Convert once, on import.** The project keeps the engine's own formats (GLB, WAV, PNG), so desktop and browser stay the same. The untouched original stays beside it, and a newer original can replace it without losing placements, names or behavior.
- **Say what is lost.** The answer names what came in, what did not and what to do about it. A missing converter is named together with how to get it.
- **Open common files without other programs.** Start with readers for glTF, OBJ, TGA and tables, which are small enough to write in Blood. For FBX, compare a reader of our own, a small library with a fitting license and Blender in the background. Use Blender for BLEND and as the fallback.
- **Treat every file as untrusted.** Converters run in their own process, with limits on memory, time and size, and without network access. Scripts inside a BLEND file never run.

It is done for one format when real files from several programs open in Studio and over MCP, look or sound the same on desktop and in the browser, and a damaged file gives a clear sentence instead of a crash. Count how many files of a large mixed collection open, before and after.

## Next engine work

Measure the first overlapping terrain and planet draw on island replay frame 182. Keep the full transition and timing boundaries. Prefer a second independent authored scene over extending any sample mission. Keep SDL_GPU research isolated until it can match the reference frames and profiling coverage on real targets.

## Evidence

Run `BLOOD_NO_VERDICT_CACHE=1 make check test asan integration smoke` to repeat the checks. [The guide](README.md) explains the measurements and the original galaxy comparison. Videos, screenshots, local AI models and benchmark logs stay in the working project and are excluded from the source kit.
