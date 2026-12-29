# Build and play a Circuit

The Circuit template is a short first-person time trial. Its five gates follow the objects in your scene. The reusable parts are the 120 Hz clock, swept triggers, the scene and its identifiers, the player export path and the MCP workflow. The sample rules and HUD are specific to this game.

[Salvage](SALVAGE.md) is the second built-in game. It shares the 120 Hz clock, player export, pause, restart and HUD with Circuit. Stable IDs tag depot and pod positions independently of the order of scenery. A rigid bone hierarchy drives the rotor assembly and a spring supports the payload. Select its template directly. The trusted Blood source override described below applies to Circuit.

New Circuit projects put a package boundary at `logic/package.blood`. The headless SDK probe can compile in the project root without scanning host-only `Journey` hooks. The trusted builder reads `logic/game.blood` explicitly. For older projects, compare against a fresh Circuit and copy only the missing package marker.

## Fly the course

From the engine folder, build the three native tools with the pinned Blood 0.0.26 compiler. Choose an unused project directory.

```sh
make bin/parallax bin/forge bin/survey
python3 -I -B tools/px.py new projects/skyline --template circuit --world rime
./bin/parallax --project projects/skyline
```

Press **F5**, hold **W** and fly into the bright teal gate. Drag to turn toward the next gate. Its faint outline shows the next leg. When the current gate is outside the screen, follow the arrow. Move sideways with **A/D**, back up with **S**, and adjust height with **E/C**. For this course, the starting height works all the way round. **R** starts a fresh run, **Space** pauses and **M** toggles audio. **Esc** stops Play or exits a standalone game.

Move a tower in the editor. The marker follows it on the next Play. Use **Plan** to check the route, **Vista** for the landscape and **Hero** to inspect the selected model. Adding an object appends a gate. All models are targets, including imported decorations. Keep at least two, space them more than 24 m apart and leave room for the 68 m approach along the first leg. Look for dry ground with `./bin/survey --sites rime -218 1202 15`. Check slopes and obstructions in Play. Terrain checks alone cannot prove a route is flyable.

## Verify and record

```sh
./bin/parallax --circuit-replay projects/skyline --capture bin/finish.png
./bin/parallax --play-project projects/skyline --shot wide --focus-id 2 --capture bin/wide.png
./bin/parallax --play-project projects/skyline --bench 300 --profile --quality high
make circuit-movie PROJECT=projects/skyline
```

On the hybrid Linux laptop, prefix graphics commands with `prime-run`. The QA pilot uses normal movement axes and mouse deltas at 30 frames per second. It verifies restart after finishing. It stops after 3,600 flight frames if it cannot complete the route. The controller does not plan around arbitrary obstacles. A timeout leaves the project intact. A missing ID or invalid project exits with an error. An 800 × 450 preview, terrain survey, revision-controlled edits, playtest and data-only export are available over [MCP](tools/MCP.md).

The movie target uses FFmpeg, writes a new folder in `bin/` and prints the final local path. The two passes use the same fixed-step flight. Keep the project unchanged during recording. The video stream is 1600 × 900 bottom-up RGBA at 30 Hz. The sound stream uses the game's stereo ambience and gate cues at 24 kHz, signed 16-bit little-endian. The film adds three seconds of scenery before launch and 1.5 seconds after the result. The score excludes both. These exports include readback and encoding work and are unsuitable for timing a frame.

## Change the rules in Blood

**Review the code before trusting it.** Hub Play, Build, the ordinary player exporter and project MCP tools always use the engine's built-in rules. Custom source is a separate native program with your privileges. The trusted compiler and runtime can execute arbitrary code. Use this path only with code you trust.

Open `projects/skyline/logic/game.blood`. Change `GAME_TITLE` to `"FIRST LIGHT"` and `POINTS_PER_GATE` to `250`. Then run the commands below with an unused output directory.

```sh
python3 -I -B tools/build_game.py projects/skyline --trust-source --out bin/first-light
./bin/first-light/bin/skyline
./bin/first-light/bin/skyline --circuit-replay bin/first-light/project --capture bin/custom-win.png
```

The five-gate finish should give **1,250 points**. The program name comes from the project. The title comes from Blood. The builder prints the SHA-256 of the reviewed source, checks and lints a private SDK copy, links a release player and tests an offscreen capture. The approved UTF-8 entry is limited to 1 MiB. A broken entry, missing compiler, existing destination or failed smoke test prevents publication. Blood 0.0.26 needs a writable scratch location outside a Git checkout. Use `--blood PATH --temp-dir DIR` to select these explicitly. The separate top-level project `main.blood` demonstrates the headless SDK.

### Contract

- [game.blood](game.blood) defines `Game`, `game_start`, `game_tick` and `game_display` in the host's `parallax` namespace. The trusted build substitutes just this file. This is a source-level integration for the matching SDK, with access to its internals. Rebuild after a change.
- [game_host.blood](game_host.blood) resets state on Play or restart. The clock carries fractional steps and accepts at most 250 ms of elapsed time per frame. After each 120 Hz update the rules receive the new pose and can request a cue from [sound.blood](sound.blood). Zero means silence. Pause suppresses advances and Stop restores the authoring snapshot.
- [engine.trigger_entry](engine/triggers.blood) returns the earliest fraction in [0,1] at which a segment enters a closed sphere. A start inside reports zero. A miss or nonpositive radius returns None. The sample tests the previous and current positions against a 12 m sphere. The shared flight altitude is 16 m above the highest placed model top.
- The display supplies a short title (1–79 UTF-8 bytes), score, completed and total counts, elapsed ticks, finish flag and two world-space targets. The host copies two four-float records (XYZ, radius), checks bounds and draws depth-tested procedural markers. A zero preview radius hides the following gate. No GPU handle belongs to authored code.
- [Tests](project_tests.blood) compare finish ticks at 7, 30, 60 and 144 Hz, verify restart and validate saved scene bounds. [The native verifier](tools/verify_native.py) flies all three worlds. [The trusted build test](tools/test_build_game.py) relocates a custom game and checks its title.
