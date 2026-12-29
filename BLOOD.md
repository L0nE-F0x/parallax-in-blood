# How much of Parallax is built in Blood

Parallax is built in Blood. It is not entirely Blood, and this page says what the rest is, whether it can move, and what a move costs. Every number was measured on one Linux x86-64 desktop PC (Ryzen 9 9950X3D, GeForce RTX 5070 Ti) on 28 and 29 December 2026. Windows and macOS were not run.

## Studio panels in Blood

The desktop editor calls `studio_docks.blood` for display scale, layout, preferences
and drag state. `studio_widgets.blood` builds the dock tabs, divider targets and
preview, Console, Profiler and Browser tray. These run without a window in
`studio_docks_tests.blood`. Each call emits at most 32 records including owned
text and actions. The adapter in `graphics/studio_panels.h` maps those records to
the existing text, shape and hit testing functions. It keeps the SDL cursor, events
and file I/O. No pointers cross a frame.

The Behavior and Game tabs use `studio_line.blood` for single-line editing.
One 224-byte record holds up to 200 printable scene characters, selection
and scroll position. A field can impose a smaller limit. Blood fits the
visible range to the current font advances and places the caret at the
nearest glyph boundary on a click. SDL supplies keys, committed text and
the clipboard. The C adapter measures and draws the visible part. Neither
side keeps a borrowed pointer. Run the three headless tests with
`blood test -k "Inspector line"` and the live edit test in `tools/test_play_flow.py`.

The model tray calls `studio_shelf.blood` for layout, visible slots, paging,
keyboard movement, label disambiguation and allowed actions. A 60-byte
`Shelf` stores the view. One 32-byte `ShelfTile` describes a model at a time.
The optional last card is a file import target. The replacement prompt in
`studio_widgets.blood` counts uses in the open level and emits a bounded
`Painting`. `studio_shelf_tests.blood` checks both records and the dialog.
The C adapter draws pictures and labels, handles SDL input and file pickers,
and maps shortcuts to these operations. `studio.blood` and `project.blood`
still validate changes under the project lock.

Studio opts into a separate font atlas only during its draw pass.
`graphics/build_studio_font.py` takes a directory containing the Space
Grotesk variable and Anton regular desktop fonts. Keep both OFL notices.
A normal kit build uses the packaged atlas without running the generator.

Other panels still use C for much of their layout and drawing. Keep the old
layout file and action numbers compatible when moving another panel. Check
`tools/test_studio_flow.py` under the same resolution and display scale as the
prior build. The counts and migration estimates below describe the earlier build.

## Current player and asset work

For an explicit Blood desktop export, build `bin/player` and ask
`project_export` for `host=blood` on a grid game. See [MCP](tools/MCP.md#export-through-the-blood-desktop-player).
An unavailable player is reported to the caller. The C host remains the default.

`assets.gather_gltf` in `assets/gltf.blood` checks buffer boundaries and packs
resolved data into a GLB without a window or device. The worker in
`tools/gltf_source.py` resolves local URIs, archives originals and calls
`bin/character gather` in a private directory. The GLB reader then checks the
result before Studio or MCP can change a project.

## Baseline at 60b8454

Lines without tests, package files and copied code (`stb_image.h`, the font table and the logo table):

| Language | Lines | Share | What it does |
| --- | ---: | ---: | --- |
| Blood | 33,739 | 42.7% | Game rules, worlds, physics, models, sound, project files, Studio's logic, the game player described below |
| Python | 16,952 | 21.4% | MCP servers, `px`, model and character makers, exporters |
| JavaScript | 12,856 | 16.3% | The browser player and web tools |
| C | 12,001 | 15.2% | The desktop window, OpenGL drawing, Studio's panels |
| Shaders | 3,522 | 4.5% | GLSL. OpenGL accepts nothing else |

## Every part that is not Blood

| Part | Lines | Can it move? | Evidence | Risk | Effort |
| --- | ---: | --- | --- | --- | --- |
| Sound output (`audio.c`) | 0 left | **Done.** `audio.blood` | Equal samples in every sound test. 0.1 µs slower per frame | Low | Done |
| Game player: window, input, models, characters, effects, menus | about 3,100 | **Yes, built.** `host/` and `player/`, `make bin/player` | Pictures and sound of recorded and of live games are equal byte for byte. Same frame time | Medium: a second host to keep equal until the C one goes | Done for grid games. An export ships it with `--host blood`. C stays the default |
| Studio's panels (`graphics/studio*`, `team.h`, `welcome.h`, `picture.h`) | about 5,000 | Yes | They draw through the same text and shape calls that `host/ui.blood` already has | Medium: the largest part, and it still changes daily | Large |
| Worlds and their passes (`land.c`, `scenery.c`, `storm.h`, `temporal.h` and others, and the rest of `desktop.c`) | about 2,600 | Yes | Same OpenGL calls as the player. The one hot loop, mip levels, was tried: Blood 383 to 475 µs, C 347 to 425 µs, and the last bits differed | Medium: pictures of all worlds must stay equal | Medium |
| Large worlds (`graphics/regions.c`) | about 450 | **Yes, built.** `host/regions.blood` | Ten pictures of one world, at high and low quality, are equal byte for byte. Streaming and choice of detail were Blood before | Medium: two copies until the C host goes | Done |
| Placed lights (`shaders/look.glsl`, `prop_lit`) | about 20 | **Yes, built.** `Player.set_lights` | A night, a cone, a flicker and more lights than shine at once: 27 pictures of three games are equal byte for byte, and six of a large world with a lamp in it | Low | Done |
| Contact sheets of characters (`tools/cast_view.c`) | 472 | Yes, with the C host | It is a test tool that includes the C drawing code | Low | Small |
| PNG and JPEG (`stb_image.h`, copied) | 7,988 | Not needed by the Blood player | SDL 3.4 decodes our PNG and JPEG test files with equal bytes. Gray and CMYK JPEG files are untested | Low | Goes with the C host |
| Browser player | 3,876 | Partly | See "The browser" | Medium | Medium |
| Other browser games and samples | about 7,600 | No reason to | They show how to write a guest in JavaScript | – | – |
| MCP servers (`project_mcp.py`, `parallax_mcp.py`) | 1,943 | Not yet | See "The MCP server" | High: agents that connect today would be refused | Large |
| Model and character makers (`character*.py`, `model_kit.py`) | about 3,000 | Yes | Plain arithmetic, and the importer they are tested against is already Blood | Medium: the same description must give the same bytes | Medium |
| `px`, game tools, exporters, packers, samples | about 8,200 | Yes, with little to gain | Most of them copy files, check JSON and call the compiler. Python 3.11 is already required for them | Medium on Windows | Large |
| Shaders | 3,522 | No | OpenGL compiles GLSL text | – | – |

## The game player in Blood

`bin/player` is the same program as `bin/parallax`, linked with `host/` and `player/` instead of the C files. Both implement the same `px_*` calls, so the rules, the project loader and the menus above them do not know which one runs. The program needs SDL3 and the C library, and no C source of ours.

```sh
make bin/parallax bin/player   # the C host and the Blood player
make parity                    # the same recorded and live games through both, everything compared
python3 -I -B tools/player.py PROJECT --out DIR --host blood   # export a game with the Blood player
```

What had looked as if it needed C, and does not:

- **OpenGL functions.** `SDL_GL_GetProcAddress` returns addresses. `extern service GL` calls them with `@indirect`. No loader in C is needed.
- **Callbacks.** Blood can hand a `@c_fn` to C. Tried with `SDL_EnumerateDirectory`.
- **Struct layouts.** Vertices and uniforms are flat arrays. `SDL_Event` is read as 128 bytes at fixed offsets, which SDL 3 keeps stable.
- **State between calls.** Blood has no mutable globals. The player lives in a box, and its address is kept as an SDL property.

So the smallest C that remains is none.

What was compared, on the same machine:

| | C host | Blood player |
| --- | ---: | ---: |
| Pictures that differ, of 346: six sample games, a game with three levels, eight kinds of ground, four kinds of light, three qualities, OpenGL 4.1, a project without a game | – | 0 |
| 303 earlier moments with random menus, numbers, texts and up to 192 effects | – | 0 differ |
| 282 batches of random mouse, key and gamepad events | – | 0 differ |
| Median time to draw a frame (minimal, rich, waves) | 0.303, 0.335, 0.335 ms | 0.302, 0.335, 0.332 ms |
| Load (minimal, rich, waves) | 281, 67, 68 ms | 284, 73, 70 ms |
| Program | 3.2 MB | 2.9 MB |

The games use plain and skinned models, generated characters, several parts per model, and PNG and JPEG textures. A copy with one number changed in the cross-fade fails in all six games. The random runs were made once with a changed copy and are not part of `make parity`. A run of three games under the address sanitizer was clean. Leaks were not checked.

What was tried with devices, with an exported game, in both players:

| | How | Result |
| --- | --- | --- |
| Gamepad | SDL's virtual gamepad inside the program, fixed clock, no window: stick from barely to fully, buttons, cross, unplugging | 480 frames and every sound sample are equal |
| Keyboard and mouse | SDL events inside the program, fixed clock, no window | 440 frames and every sound sample are equal |
| A game with levels | The same: the card, a checkpoint, two losses, Continue, the title with a saved run | 1,110 frames and every sound sample are equal |
| Sound files of a project | The same, with an imported effect, voice, loop and piece of music. Each has a pitch of its own, and each is found in the output | Every frame and every sound sample are equal |
| A camera that the player turns | The same with mouse and right stick, a menu and a lost window. Then a real Wayland window with a virtual mouse | 420 frames and every sound sample are equal. In the window the mouse is held and let go at the same moments |
| Mouse, keyboard, full screen, closing | A real Wayland window in a private session with a virtual pointer and a virtual keyboard, real clock | Same behaviour. Compared by eye |
| Sound | A real PipeWire stream into a silent sink, recorded | 9 seconds of music without a gap, and the same as what the game handed over, up to the rounding of the rate conversion |
| Another OpenGL driver | Mesa's software driver | The pictures of `make parity` are equal there too |

`tools/test_live.py` repeats what runs on a fixed clock and belongs to `make parity`. **No person has used a real mouse, gamepad or loudspeaker with the Blood player yet.** `python3 tools/try_devices.py` is made for that: it starts a game, says what to press and writes down what arrived. AMD and Intel graphics, a second monitor, Windows and macOS are untested.

On a computer that draws fewer than about 14 frames per second the sound has short gaps, in both players: the game keeps only 75 ms of sound ready.

One trap is worth knowing. The C compiler rounds `a * b + c` once, Blood rounds it twice. That moved a few pixels of a moving character by one step of 255. `std.f32.fma` gives the C result.

What it does not do:

- Studio, islands, the space journey and the storm. It says so and stops.
- The developer switches `PARALLAX_PRESENT` and `PARALLAX_PASSES`.
- Hold a project folder on Windows. The C host does not either.

What is missing before exported games use it by default:

1. A person tries it with real devices (`tools/try_devices.py`).
2. The kit and the signed bundles must build and carry `bin/player`.
3. A run on AMD or Intel graphics.

On Linux, agent game stills now use `bin/player` when installed, with
`bin/parallax` available for comparison or installations without the optional
binary. [project_replay](tools/MCP.md#compare-desktop-players) reports the
native player and can pin either one. A failed render stays visible to the
caller. The server never retries a failed render with a different player.
Studio still needs its viewport on `host/` before retiring C drawing for games.

One slow frame of 188 ms appeared in an early trial. That single frame was never reproduced: in 80 runs of 600 frames each, the C host and the Blood host had the same slow frames (at most 44.6 ms, in the C host, while waiting for a processor core).

## The browser

The rules already run as Wasm. Of the drawing side, skinning was moved as a trial. The code stays on the branch `native` until a player uses it:

| | JavaScript | Blood in Wasm |
| --- | ---: | ---: |
| One full pose for a crowd | 0.085 ms | 0.056 ms |
| An empty call across the boundary | – | 0.37 ns |
| Copying 2.4 MB out | – | 0.030 ms |

The matrices have equal bits. No player uses it yet: it should land together with a player that does. It was measured in Node, not in Chrome.

Particles were measured too: 0.015 ms per frame for about 600 of them. Moving them gains nothing. Object matrices, culling and the camera were not measured alone. They handle at most 128 objects of 16 numbers, far less than the poses of a crowd, so expect even less. JavaScript has to stay for WebGL and WebGPU calls, input, sound and storage, because Wasm cannot call them.

## The MCP server

A trial server in Blood, kept on the branch `native`, answers `initialize`, `tools/list` and one read-only tool, and passes its seven tests. It starts in 0.3 ms instead of 23 ms and uses 2.7 MB instead of 21 MB. That helps nobody enough, because the Blood library it stands on refuses clients that our Python server accepts. Before it can carry our tools:

1. The protocol versions 2024-11-05 and 2025-03-26 must be answered as asked, not raised to 2025-11-25.
2. `initialize` without `capabilities` must be accepted.
3. A call before `initialize` must give error -32002, not -32600.
4. Its packages must come with our kit. Today they are fetched.

## Images

The Blood package `image` reads all twelve PNG files of the trial with equal pixels. It would bring 31,000 lines and 0.66 MB for a job that SDL already does, and its JPEG pixels differ by up to 3 of 255. It stays an option for a platform without SDL.

## Order and share

Steps after the first three are estimates that count one line of Blood for one line replaced.

| Step | Share of Blood after it |
| --- | ---: |
| 1. Sound output (done) | 39% |
| 2. Game player, both hosts kept (done, not the default) | 42% |
| 3. Exported games ship the Blood player by default | 42% |
| 4. Worlds, then Studio's panels. Then the C host is deleted | 56% |
| 5. Skinning and motion of the browser player in Wasm | 57% |
| 6. Model and character makers | 61% |
| 7. MCP server, once the four points above are solved | 64% |

What is left then is mostly JavaScript in the browser, shaders and the Python tools around the compiler. A share near 100% would mean dropping the browser or writing our own shader compiler, and neither helps a player.

## Where Blood would make it worse today

- **Windows and macOS.** The Blood player compiles to objects for Windows x64, macOS arm64 and Linux arm64. It was never linked or run there. The C host is in the same position.
- **macOS** stops at OpenGL 4.1. The player's 4.1 path was compared on Linux only.
- **Debugging a driver** is easier in C: most tools and most examples expect it.
- **A second host** costs double work for every new drawing feature until the C one is gone.

## Following new Blood releases

`python3 -I -B tools/blood_watch.py` compares our pinned version with the latest official release and prints the notes that matter to us. It changes nothing.

To upgrade:

1. Download the Linux archive and its published checksum into a new folder. Compare them.
2. Build with the new compiler next to the old one: `BLOOD=/path/to/new/blood make check test asan play-web`. Compare the programs and digests of both.
3. Change the pin in `workspace.blood`, `Makefile`, `tools/px.py` and the documents that name it. `git grep` finds them.
4. Keep the old version in the list of versions that `px` opens. A project keeps the version it was made with.
5. Open, build and export an old project from the tests before and after. Never use your own library for this.

### Blood 0.0.26

The three shared packages for models, routes and sounds also had executable entry points with service requirements. Blood 0.0.26 rejects those entries below a workspace root. Build `forgecli.main`, `routescli.main` and `soundcli.main` through Make. The three executables retain their existing names. Game and editor clients still import `forge`, `routes` and `soundfile`.

Keep the same Clang, Blood and Wasm linker when checking reproducible builds. The compiler warned of an optimization bug with Clang 23.1.5. This preview uses Clang 22.1.8. The guest module and trusted game builds inherit the operator's `BLOOD_CC` override. Imported projects cannot select a compiler. Data readers accept 0.0.24, 0.0.25 and 0.0.26 manifests without rewriting their pins.

### What 0.0.25 brought us

Bug fixes and no speed. It was measured on this tree on a quiet machine, five times each, in turns (median):

| | 0.0.24 | 0.0.25 |
| --- | ---: | ---: |
| Check everything from nothing | 1,037 ms | 1,021 ms |
| Check after a change in `play/` | 37 ms | 36 ms |
| Release build after that change | 963 ms | 968 ms |
| Compiler | 52.6 MB | 52.6 MB |

`bin/parallax`, the test program and `play.wasm` (145,231 bytes) are equal byte for byte, so a tick costs the same with both: about 3.1 µs for the `rich` sample in Node, and less than 2.6 µs in the native program with loading included. The digests of all six sample games were equal every 60 ticks, natively and in Wasm, with both compilers. The release notes name a repaired slowdown of cold checks and one wrongly refused program. Neither had touched our code.
