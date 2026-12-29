# Parallax Engine

This branch contains the current engine source for **Blood 0.0.26**. See [the build instructions](tools/PACK.md) for dependencies. The downloadable preview on the website is versioned separately.

**Linux preview** · [Run the prebuilt Studio](tools/PACK.md#run-the-prebuilt-linux-studio) · [Watch saved changes](STUDIO.md#watch-an-agent-from-studio) · [Work from a harness](tools/MCP.md#work-in-the-background-or-alongside-a-creator)

Parallax is an open-source 3D game engine and native editor built in [Blood](https://github.com/anomalyco/blood). Launch the prebuilt app with `./Parallax/Parallax` from its extraction folder. From a [source build](#reproduce), start `./bin/parallax`. Choose **Enter Parallax** for the Project Hub. **Ctrl+K** finds actions or projects. **Ctrl+,** opens Settings, including startup, appearance, camera controls, About and local updates. Press **N**, name your project and press **Enter** for an empty grid. Drag a shape into the viewport. Use **F1** for the tour, **F2** for agent setup and **F12** for Ink or Proof. Press **B** to focus, **I** to inspect the site and **F5** to play. Stop to return to your edits. Press **F4** in a saved project to review changes proposed by MCP agents.

**[Build a browser game](BROWSER.md)** with the Parallax WebGL 2 and WebGPU renderers. Try `python3 -IB tools/px.py new ../FirstGame --template keeper`, then `python3 -IB tools/px.py web ../FirstGame`. Open the reported HTML or choose **Ctrl+K → Play web preview** in Studio. The CLI and MCP also export HTTP folders. Edit the supplied Blood rules and compile to WebAssembly, map skinned character clips and test gameplay using repeatable input plans. [Read the browser scope and limits](BROWSER.md#write-your-own-rules).

**In the editor**, drag panel edges or press **F11** for a larger viewport. **Ctrl+F** finds and frames an object by model name or ID. Click an Inspector number to set its exact value. **Ctrl+Tab** starts keyboard navigation. [Try the controls](STUDIO.md#arrange-the-workbench).

[Workbench guide](STUDIO.md) · [Agent workflows](tools/MCP.md) · [Build in Blood](GAMEPLAY.md) · [Rendering](CINEMATIC.md) · [Project installation](PORTABILITY.md) · [Source kit](tools/PACK.md) · [Roadmap](ROADMAP.md)

**Try a complete scene.** [Download Northpoint](https://parallaxinblood.com/media/Northpoint.zip), extract the ZIP and open its `parallax.json` from the Hub. The [Salvage](SALVAGE.md) and [Tempest](TEMPEST.md) guides cover playable examples.

The authoring host uses Blood 0.0.26, SDL3 and OpenGL. The original million-star journey, continuous flight and three rescue games remain selectable samples. The rest of this guide covers those workloads and their measurements.

**Build with agents.** [Rehearse a team](tools/MCP.md#rehearse-an-agent-team) in a new library. A worker proposes a named, grouped scene. An explicitly enabled lead reviews the images, approves that revision and exports a player over MCP. Open the same scene in Studio, select a folder and use **1** or **2** to rotate its contents as one edit.

For a team of agents, start with the [two-agent review](tools/MCP.md#review-and-merge-work-from-two-agents). Approve a camera view, compare a proposed scene in pixels, diagnose bad placements and merge compatible edits by stable ID. Keep a separate private project library for each team. The editor offers **F10** to recover an interrupted session, then **Ctrl+Z** to undo the recovery.

## Cross the strait

![Rime Sound's snowfields with Ember Cay across the water](docs/strait.png)

Fly straight across the sea between **Cape Aster**, **Rime Sound** and **Ember Cay**. The [46-second flight](docs/crossing.mp4) leaves the southern snowfields, crosses to the mesas and turns back over the water. The same trip is playable.

```sh
make rtx PLAY="--crossing --autoplay"
```

Move or drag to take control. **WASD** moves the aircraft, **E/C** climbs or descends and **H** hides the compass. Hold a heading of **090°** to visit the next island east or **270°** to fly west. Try `make rtx PLAY=--crossing` for manual control from the start. The default GPU launcher is `make crossing`.

[View the flight instruments](docs/crossing.png) · [Read the flight guide](GUIDE.md) · [Check the laptop timings](LAPTOP.md)

## Fly the archipelago

![Aurora over the channel into Rime Sound](docs/rime.png)

Start in orbit with the landing chart open. Press **1** for Cape Aster, **2** for Rime Sound or **3** for Ember Cay. Press **Enter** while the island loads to queue a flight. To choose a specific landing site, wait for the new chart, click dry ground and press **Enter**. **L** reopens the chart from the surface with the inspector closed.

```sh
make rtx PLAY=--islands
make rtx PLAY="--scene flight --island ember"
make rtx PLAY="--icebound --autoplay"
```

`make islands` and `make icebound` use the default GPU. The RTX launcher uses NVIDIA PRIME and caps the live game at 60 fps. Move or press Enter to take over from autoplay.

[Fly all three islands in 42 seconds](docs/islands.mp4) · [See Ember Cay](docs/ember.png) · [Watch Icebound](docs/icebound.mp4) · [Flight controls and saves](GUIDE.md)

## Icebound

![Pip at the snowbound outpost](docs/icebound.png)

The fjord beacon has gone dark. Find three cells and guide Pip around a flooded inlet. The inset map shows the actual route chosen for this crossing. Watch for the turn at the head of the inlet, then meet Pip on the far bank and press **Enter**.

## Storm Signal

![The wrecked rowboat under the lighthouse](docs/storm.png)

Find the three cells in the squall. Walk with Pip to the beached rowboat and press **Enter** to send a distress call. Then guide the rescue crew in with the lighthouse. **K** saves your objectives and **L** loads them. Press **Space** to resume. Each mission has its own save.

```sh
make storm                            # Play at the default graphics quality
make road PLAY=--storm                # Default GPU, Low and a 30 fps cap
make rtx PLAY=--storm                 # NVIDIA PRIME, High and a 60 fps cap
make road PLAY="--storm --autoplay"   # Move or press Enter to take over
```

[Watch the mission](docs/storm.mp4) · [Laptop results and offline model workflow](LAPTOP.md) · [Controls and checkpoints](GUIDE.md)

[Watch the game](docs/rescue.mp4) · [Try the sound and graphics comparison](docs/field-guide.html) · [Game and technology guide](GUIDE.md) · [18 experiments](ROADMAP.md) · [Agent instructions](AGENTS.md)

![Pip, two buildings and three glowing cells on Cape Aster](docs/rescue-high.png)

## Play Beacon Rescue

```sh
make rescue
```

Press **Enter** to face the next battery and **W** to walk toward it. After all three pickups, press **Enter** beside Pip. Follow the robot along the shore and press **Enter** when prompted. **R** restarts and **Esc** quits. For a quieter experience try `./bin/parallax --game --effects-only`. You can also use `--quality low --fps 30` to reduce the rendering work and cap the frame rate.

## Explore the original demo

[Watch the updated 42-second flight](docs/voyage.mp4) · [Compare the two lighthouses](docs/lighthouses.html)

```sh
make journey
```

Press **Enter** to visit Helion, **Enter** to orbit Neris and **Enter** again to descend. Give the flight seven seconds. Once you're over the island, **B** frames the lighthouse and **Y** takes you to the robot. From flight, press **Enter** to land. Wait for **ON FOOT**, walk with **WASD**, jump with **J** and throw a breakable crate with **G**. Press **Enter** to take off or **P** to fly back to orbit.

For a shorter trip use `make harbor`. This opens the editor with a view of the lighthouse. Close the panel with **I** to explore. `make run` opens the Hub. Use `./bin/parallax --scene galaxy` for 150,000 stars. `make journey` selects one million.

| Control | What happens |
| --- | --- |
| Enter or green button | Go forward, finish the current approach, land or take off |
| P | Fly back from the island or reverse the current orbital flight |
| Tab in space | Cycle through the planets, moon and lead survey craft |
| L over Neris or on a coast | Open the island selector outside the inspector. Click a destination or press 1–3. Click dry land for a pin |
| U on the coast | Toggle a rotating beacon on the primary placement |
| T near Neris or the survey craft | Toggle orbital traffic |
| Backspace or Escape | Go back. Escape closes the inspector first and exits from the galaxy |
| Drag or arrows | Orbit in space or look around on the coast |
| Wheel or +/− | Zoom in space |
| W/A/S/D | Orbit in space, fly or walk on the coast |
| E/C | Fly up or down |
| 1, 2, 3 and G in the galaxy | Frame the galaxy and launch or hide probes |
| B, Y on the island | Frame the selected building or move to the robot |
| J, G on the island | Jump on foot or throw a crate |
| I, 9, M | Toggle the inspector, background sound or all sound |
| Space, H, R | Pause time, toggle the display or reset the current view |
| F or F11, Q | Toggle fullscreen or quit |

Start at any view with `./bin/parallax --scene NAME`. Choose `galaxy`, `system`, `planet`, `rings`, `moon`, `scout`, `cinder`, `frost`, `descent`, `flight`, `walk`, `harbor` or `robot`. Use `--traffic 0` to start without orbital traffic or `--mute` for a quiet start. The upper limit for traffic is 32,768.

## Build an outpost

1. Start with `make harbor`. Press **N** to copy the tower. Right-click a patch of dry land to put the copy there. Use the **arrow keys** for one-metre adjustments. Drag to look around.
2. Turn with **1/2** and change the height with **3/4**. **T** switches the selected model. **Tab** selects the next building, **B** moves the camera to it and **X** removes it. Keep at least one. **Z** undoes the last object edit, with up to 64 steps of history.
3. Use **,** and **.** to move the sun, **−** and **+** to change clouds and **[** and **]** to change brightness. **V** shows the triangles. **0** resets lighting.
4. **K** saves the layout and lighting for the current island to `bin/coast.pxs`, `bin/rime.pxs` or `bin/ember.pxs`, replacing the previous save for that island. **L** in the inspector reopens it. To start from a save, run `./bin/parallax --scene harbor --edit --layout bin/coast.pxs`.

A legacy sample layout records 1–16 placements. Slot A defaults to the lighthouse and slot B to the lookout. Supply `--model` and `--second` to override them. Version 1 saves use slot A. When a placement uses B, the editor writes version 2 with a slot number on each line. Keep any custom models and the launch command alongside the save.

```sh
./bin/parallax --scene harbor --edit --layout layouts/harbor.pxs
./bin/parallax --scene harbor --edit --model models/lookout.glb --layout layouts/twins.pxs
```

## Bring in your own objects

Use a self-contained static GLB 2.0 with a single indexed triangle primitive, positions, normals and UVs. PNG and JPEG textures must be embedded. Files are limited to 128 MiB and up to a million vertices. Compressed files and WebP textures from Tripo or Blender are unpacked during the import. The engine uses the GLB offline. The [local agent tools](tools/MCP.md) can list your models, refine them in Blender, place them and show a preview. Compare [before and after refinement](docs/field-guide.html#blender).

- The [converted Tripo drone dock](docs/drone.png) uses an asset already on this machine. Try `./bin/parallax --scene harbor --model imports/dronedock.glb`.
- [The local generator](tools/LOCAL.md) made [this beacon](docs/beacon.png) from a single concept image using TripoSR. Try `./bin/parallax --scene harbor --model imports/local-beacon.glb`.
- [The timber lookout](docs/editor.png), the lighthouse and the rowboat were generated in Blood by [Forge](forge/). Try a new one with the commands below. Pick an unused filename.

```sh
make bin/forge
mkdir -p imports
./bin/forge imports/alternate.glb --seed 43 --stories 1
./bin/parallax --scene harbor --edit --model imports/alternate.glb
```

The [source kit](tools/PACK.md) includes the lighthouse, the lookout and the rowboat, with the [scripts that make them](THIRD_PARTY_LICENSES.md#sample-models-and-content). Captures, videos, files under `imports/`, private layouts, saves and AI weights stay outside the kit.

## What runs where

Before Storm Signal, Blood accounted for approximately **63%** of the engine and demo source, or **76%** of the CPU code. That snapshot counted 3,060 lines of Blood, 988 of C and headers and 994 of GLSL. It excluded blank lines, whole-line // comments, manifests, tests, the standalone graph benchmark and offline tools including the generator.

- [assets/](assets/glb.blood) validates and reads the mesh. [graphics/material.c](graphics/material.c) decodes images and sends materials and shadows to the GPU. [workshop.blood](workshop.blood) handles placement and saving.
- [Traffic](engine/traffic.blood), [terrain visibility](surface/tiles.blood), [crate physics](surface/debris.blood), [the robot](surface/walker.blood), [flight transitions](passage.blood) and [sound generation](sound.blood) run in Blood. [audio.blood](audio.blood) queues samples with SDL, with no C between them.

- [engine/](engine/orbit.blood) supplies the 120 Hz clock, orbit camera, [mesh builders](engine/mesh.blood) and [survey pilots](engine/pilots.blood). [travel.blood](travel.blood) owns destinations and controls. [main.blood](main.blood) connects the game to the desktop and exports shots.
- [graphics/mesh.c](graphics/mesh.c) uploads indexed shapes and draws many copies. [scenery.c](scenery.c) and [planet.frag](shaders/planet.frag) handle the star system, lighting and shadows.
- [surface/](surface/island.blood) generates heights in parallel. The [pilot](surface/pilot.blood) tests contact against the same triangles the [terrain renderer](land.c) draws nearby. [Chart transfers](islands.blood) stage a second grid, chart and GPU texture in 32 strips. [Free flight](crossing.blood) uses 64 smaller strips, keeps the previous island ready for reversals and renders all three shorelines. The [local planner](surface/trail.blood) uses A* to route around water, steep grades and static obstacles.
- [routes/](routes/graph.blood) reproduces the original home galaxy's coordinates and seven ordered neighbors per system. A contiguous spatial grid and bounded insertion replace many temporary allocations and full sorts. The search keeps the original expanding-square stopping rule. This can differ from a global nearest-neighbor search.
- [network.blood](network.blood) derives probe arrival times from the graph. The resulting tree is a static buffer. Its stars and links orbit with the disc.
- [swarm/](swarm/stars.blood) generates the additional visible stars in independent, reproducible chunks. These stars add visual detail. The navigation graph always uses the original 2,400 systems.
- [swarm/orbits.blood](swarm/orbits.blood) runs a CPU leapfrog benchmark with a synchronization barrier after every parallel step. Each star moves in a fixed softened potential. Stars do not exert forces on one another. [The vertex shader](shaders/stars.vert) uses the analytic circular solution for display, with a vertical oscillation. The CPU benchmark is a separate experiment. The tests compare the CPU result to the analytic equations.
- [desktop.c](desktop.c) owns SDL3 input, OpenGL submission, the [GPU UI](graphics/ui.c) and image readback. [GLSL](shaders/) bakes a 3072² emission and dust map, integrates a volume along each sightline, projects orbiting stars, and applies bloom and tone mapping. All scenes share one depth-capable render target and a final color pass.

### The original galaxy experiment

[Draggable comparison](docs/compare.html) · [12-second galaxy flight](docs/tidal.mp4) · [Probe map](docs/network.png)

The comparison opens directly from disk with its neighboring images and video. With probes enabled, a gold ring marks home. Each wave follows one directed link every half second. The first visit determines which link is drawn. Following only these links reaches 1,718 of 2,400 systems. The original Pocket Universe game also allows occasional longer jumps, rivals and diplomacy. Its rules remain in the original project.

## Reproduce

The source kit requires a separate [Blood 0.0.26 installation](https://github.com/anomalyco/blood/releases/tag/v0.0.26). Download the archive for your host, verify its checksum against the release and extract the entire toolchain so the compiler can find its standard store. The [prebuilt Linux Studio](tools/PACK.md#run-the-prebuilt-linux-studio) can open, play and export data-only games without Blood. Only the optional compiler edition includes Blood.

On Linux, install GNU Make, Clang, SDL3 and desktop OpenGL 4.1 or later with development headers. Project creation and build tools use Python 3.11+. This preview used Clang 22.1.8. Blood warns of an optimizer issue with Clang 23.1.5. See [clean rebuild instructions](tools/PACK.md#rebuild-from-a-clean-extraction) for selecting the driver.

From the extracted `parallax` source folder, point `BLOOD` at the executable and keep `CACHE` outside any Git checkout. The build runs offline.

```sh
export BLOOD="/absolute/path/to/blood-0.0.26/blood"
export CACHE="$HOME/.cache/parallax-rebuild"
"$BLOOD" --version
make -j1 check all bin/player
./bin/parallax
```

| Command in this directory | Result |
| --- | --- |
| `make check test asan` | Blood check and lint, C warnings, native, release and AddressSanitizer tests |
| `make integration` | Run the renderer, open good and bad layouts, check scene changes and test the local MCP server with Python 3.11+ |
| `make blender-test` | Include a full offline Blender cleanup and a real renderer preview over stdio |
| `make rescue-movie` | Record a 52-second mission with the updated stereo effects in `bin/rescue.mp4` |
| `make storm-movie` | Record a minute of Storm Signal with synchronized audio in `bin/storm.mp4` |
| `make icebound-movie` | Record 70 seconds of Icebound with sound in `bin/icebound.mp4` |
| `make islands-movie` | Fly to Rime, Ember and Aster in `bin/islands.mp4` |
| `make crossing-movie` | Export the continuous flight and its sound to `bin/crossing.mp4` |
| `prime-run ./bin/parallax --crossing --replay` | Time the crossing, check clearance and compare four pairs of views at the two boundaries |
| `prime-run ./bin/parallax --islands --replay` | Measure the full trip and the subset of 99 transfer frames separately |
| `make kit` | Write a reproducible archive to `bin/parallax-kit.tar.gz` |
| `make smoke` | Captures, a short draw test, offscreen event loops and all three replay routes |
| `make compare` | Verify every route and time all three graph builders using Node and the original local source |
| `make bench` | Native rendering and one million CPU orbits, serial and pooled |
| `make measure` | Five paired rendering runs, five physics runs and graph comparison. Fresh data goes to `bin/results.json` |
| `make inspect` | Blood compiler profile with disassembly of the orbit loop and worker in `bin/step.asm` |
| `make scenes` | Time all 13 views with 24 warmups and 120 fixed-camera frames each |
| `./bin/parallax --stars 1000000 --replay` | Time a 32-second trip with navigation, scene changes, editing and landing |
| `make tour` | Export 1,260 frames plus stereo sound through FFmpeg to `bin/voyage.mp4` |
| `make film` | Export 360 frames through FFmpeg with libx264 to `bin/tidal.mp4` |
| `./bin/parallax --capture bin/tidal.png` | A 1600 × 900 frame, with no visible window |
| `./bin/parallax --capture bin/probes.png --routes --time 19 --hud` | Probe expansion at 19 seconds |

Use `SDL_VIDEODRIVER=offscreen` for headless GL runs. Check the printed GL device. A software renderer would invalidate the GPU comparison. The browser baseline uses Chromium, Node 26 and an existing playwright-core installation, resolving from this project or from the folder that `PLAYWRIGHT_FROM` names. For the optional reference benchmarks set **PARALLAX_REFERENCE_ROOT** to a local copy of the reference project. The browser benchmark reads its **dev.html** via Playwright interception and disables audio, networking from the page, adaptive scaling and camera drift. Set `CHROME_PATH` for a different Chromium executable. The route test reads **src/sim.js** and verifies its recorded digest before executing it. Leave those files in place for comparisons. Standalone native runs need neither Node nor Pocket Universe.

## Rendering measurements · 27 December 2026

[Current quality measurements](GUIDE.md#choosing-a-preset) compare nine runs of the full trip and nine fixed game views with the updated renderer. [Raw times](docs/quality.txt) include the GPU and frame counts.

### Earlier single-quality build

The [replay](replay.blood) drives the desktop commands for 32 simulated seconds after 24 warmup frames. It checks both directions of the orbital trip, editing, undo, wireframe, landing, jumping, crate breakage and return to the galaxy. Each run measures 1,920 frames with a million stars and the default traffic setting.

| Run | Median | 95th percentile | 99th percentile | Slowest | Over 16.67 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 0.967 ms | 2.845 ms | 3.897 ms | 7.331 ms | 0 |
| 2 | 0.926 ms | 2.979 ms | 3.792 ms | 34.724 ms | 4 |
| 3 | 0.958 ms | 2.859 ms | 3.700 ms | 7.488 ms | 0 |
| Repeat 1 | 0.949 ms | 2.871 ms | 3.588 ms | 6.610 ms | 0 |
| Repeat 2 | 0.962 ms | 2.848 ms | 3.699 ms | 6.008 ms | 0 |
| Repeat 3 | 0.969 ms | 2.927 ms | 3.653 ms | 7.376 ms | 0 |
| Final 1 | 0.866 ms | 2.771 ms | 3.513 ms | 7.677 ms | 0 |
| Final 2 | 0.941 ms | 2.891 ms | 3.533 ms | 7.031 ms | 0 |
| Final 3 | 0.913 ms | 2.716 ms | 3.598 ms | 6.387 ms | 0 |

[First series](docs/expedition.txt) · [Repeat](docs/expedition-repeat.txt) · [Final build](docs/expedition-final.txt) · [13 views](docs/views.txt) · [Earlier 18-second route](docs/trips.txt)

The RTX 5070 Ti rendered at 1600 × 900 in a hidden window. Timing includes simulation, drawing the instruments, transitions and a blocking one-pixel readback. It excludes startup, audio playback, device polling, presentation and display synchronization. Run 2 had a spike while walking at frame 1,188. The cause is unresolved. The other eight runs stayed under 16.67 ms throughout. The last three runs include the updated geometry and wood shader for broken crates. Live input latency and monitor performance need a playtest.

## Earlier galaxy measurements · 27 December 2026

The largest gain came from choosing a better algorithm. Moving the original JavaScript to a packed grid with bounded selection removed most of the graph construction cost. The Blood implementation reduced the remaining time by another 37–40%. Graph construction happens when the galactic phase starts.

| Median wall time | First series | Repeat |
| --- | ---: | ---: |
| Original JavaScript graph | 79.636 ms | 78.429 ms |
| Optimized JavaScript graph | 3.039 ms | 2.967 ms |
| Blood graph | 1.915 ms | 1.771 ms |
| WebGL 2 draw, 150,000 visible stars | 0.615 ms | 0.598 ms |
| Native draw, 150,000 visible stars | 0.514 ms | 0.484 ms |
| Native draw, 1,000,000 visible stars | 0.792 ms | 0.759 ms |
| Generate a million stars, serial / 32-worker pool | 65.99 / 4.49 ms | 67.75 / 4.22 ms |
| Integrate a million stars for 120 steps, serial / pool | 134.24 / 33.01 ms | 143.63 / 33.91 ms |

[First series](docs/results.json) · [Repeat](docs/replication.json) · [Browser frame metadata and one run's samples](docs/original.json)

- **Route parity.** The harness executes the original graph block in Node. It verifies all 7,200 float coordinates for TIDAL and all 16,800 route indices. It also checks a second galaxy, ties, duplicates and sparse cases. Each implementation gets 12 warmups and 31 timed builds. Timings include grid and result allocation and exclude process startup, input, output and coordinate generation.
- **Render scope.** Ryzen 9 9950X3D and RTX 5070 Ti. Five launches per renderer, alternating order, with the median of the five medians reported. Each launch uses 24 warmups and 120 timed frames. Both paths render TIDAL galaxy 10036 at time zero, vertical field of view 48°, azimuth 0.36 and elevation 0.55 radians, distance 183, 1600 × 900. Both include post processing and blocking readback of one pixel. First-series median p95 times were 1.550 ms for Chromium and 1.134 ms for native at 150,000 stars. Neither path times startup, map baking, the HUD, simulation, window presentation or vsync. The visuals and rendering APIs differ. GPU load varied during testing. These measurements describe this particular view and machine.
- **Physics and compiler.** Five runs per series. Construction of velocities, warmup and checksum calculation are excluded. Serial and pooled runs all yielded checksum `6149265538819172050`. The emitted x86-64 release assembly contains packed single-precision multiply, add and divide instructions on 256-bit YMM registers. That establishes vectorized code generation for this loop. It does not quantify how much vectorization contributed.
- **Testing boundary.** Native tests cover generation, math, graph behavior, input state and shot timing. SDL smoke runs exercise real GPU rendering and the event loop offscreen. Interactive control feel and sustained presentation on a monitor still need a playtest.

## Where to take it next

[The roadmap](ROADMAP.md) gives the limits of each experiment and describes the first mission that uses them together. The next authoring milestone is a data-driven scene beyond Cape Aster with stable asset IDs and a project-defined gameplay entry point.

[Bloodshot's architecture](https://github.com/anomalyco/bloodshot/blob/dev/ARCHITECTURE.md) also separates scene evaluation from the host and samples shots by timestamp. Its [workspace](https://github.com/anomalyco/bloodshot/blob/dev/workspace.blood) targets Blood 0.0.23 at review time. This prototype uses an independent native renderer on 0.0.26. Bloodshot could produce offline reference frames or GLB assets in a future mesh experiment.

---

[Built by ApexForge](https://ame-apexforge.org/)
