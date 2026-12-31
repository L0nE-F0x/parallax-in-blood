# Build a browser player

Open a saved free grid and select **Browser** in the bottom tray, or use **Ctrl+K → Browser inspector**. Select a scene object to inspect its game role and stable ID. Missing role assignments, missing camera or character targets and stale references appear here. The build still checks the complete saved settings, assets and game rules. Save edits before launching. **F5** plays the native grid.

Choose **Play in browser** to make an offline HTML preview. Cycle **Preview renderer** to try WebGL 2 or WebGPU. Press F3 in the player to check the active renderer. The **Export package** control picks the saved format, a standalone HTML file or a folder for a static web host. **Export player** and the top **Web** button use that choice. Overrides last until you close the project. They leave the manifest and agent defaults alone.

The authoring host needs Python 3.11+ and Node.js 22.7+ on PATH. Chrome on Linux is the tested player. It needs ES modules, import maps, WebAssembly and WebGL 2 or a supported WebGPU device. Local storage and sound depend on browser permissions. Stay in the tab for play. Open **F3** for counters. Add `?backend=webgpu` or `?backend=webgl2` to select a backend for a test. Check the actual backend in the overlay, since [WebGPU falls back to WebGL 2](browser/gpu/README.md) when initialization or device recovery requires it.

The default view is an interactive 3D gallery. Drag to orbit, Shift-drag to pan and scroll to zoom. Select an object to frame it. **G** toggles the grid, **T** switches to plan and **F** frames everything. In runner mode choose a character with Left and Right. **Enter** starts or retries. Steer with Left and Right, jump with Up or Space and slide with Down. Swipes work too. **Esc** pauses, **M** mutes, **R** shows records from the menu and **F3** shows renderer counters during a run. The diagnostic shows submitted draws, geometry and frame cadence. It cannot tell you GPU time.

## Export a game made with components and rules

A project with `"play":"game"` needs no Blood code, no trust flag and no browser settings. Its look, texts, controls and music come from the scene. Start one over [MCP](tools/MCP.md#make-a-game-from-nothing) or here.

```sh
python3 -IB tools/px.py new ../StarDash --template game
python3 -IB tools/px.py web ../StarDash --out ../StarDash.html
python3 -IB tools/px.py web ../StarDash --format folder --out ../StarDashWeb
python3 -IB tools/web_serve.py ../StarDashWeb --open
```

The browser runs `play.wasm`, compiled from the same Blood package as the desktop player, so both follow the same rules tick by tick. Before anything is written, the built-in player records a run. The exporter then reads its own files back, checks every hash, looks for private paths and replays that run on the shipped Wasm module. The final state must match exactly. If it does not, nothing is published.

Component games default to WebGL 2. For WebGPU, set `"backend":"webgpu"` in [project_export](tools/MCP.md#request-webgpu-for-a-component-game) or open the game with `?backend=webgpu`. F3 reports the selected path. Missing adapters or failed presentation checks fall back to WebGL 2. The [player guide](browser/play/README.md) describes the page, its saves and its controls. The sections below are about the other browser modes.

A game with the cinematic look (`"look":"cinematic"` in parallax.json) looks the same in both: light, soft sun shadows, tone, lit leaves, sunbeams, bloom, shading in corners and shadows of lamps. WebGPU adds light that one surface throws on the next. Phones, a browser that cannot draw half-float pictures and the lowest quality, which a slow computer reaches by itself, leave out sunbeams, bloom, corners and shadows of lamps with WebGL 2. Export a game again to bring the look into an older page.

A game project with a list of levels ([PLAY.md](PLAY.md), section 14) exports the same way, as one page with all its levels and one save. The campaign below is something else: it joins projects with custom rules.

## Stream a three-level game

These commands use a fresh directory beside the SDK. The first level starts before the others are downloaded. Pick another level from the menu or win to progress. Open F3 to inspect asset transfer and the active level. See the [level guide](browser/levels/README.md) for load limits, cancellation and recovery.

```sh
python3 -IB tools/px.py new ../Relay --template relay
python3 -IB tools/px.py new ../Keeper --template keeper
python3 -IB tools/px.py new ../Vale --template vale
python3 -IB tools/web_campaign.py --out ../Play ../Relay ../Keeper ../Vale
python3 -IB tools/web_serve.py ../Play --open
```

The games use a shared Blood guest interface. A native island game requires a port. A campaign switches complete levels and does not stream an unbounded landscape. For live agent review, follow the [MCP browser rehearsal](tools/MCP.md#inspect-browser-gameplay).

## Try it from the SDK

Run in an extracted SDK with a fresh output path. A new grid starts empty and exports immediately. Add shapes in Studio, save and export again to see them.

```sh
python3 -I -B tools/px.py new SkyWorkshop --world grid
python3 -I -B tools/px.py web SkyWorkshop --out Workshop.html
python3 -I -B tools/px.py web SkyWorkshop
```

The CLI reports a SHA-256, size, revision and geometry counts. The last command picks a unique name. Existing outputs are preserved. A locked project, changes during the build, an invalid placement or an unsupported GLB stop the export. Resolve unsaved edits and reload external changes in Studio before exporting. The gallery uses the saved light settings, slot roughness and metallic, placement transforms and any browser-only tints.

## Start with a playable game

Use fresh paths in a writable directory. Set the SDK path to the unpacked kit. Use an installed build or run `make all` for Studio and the native MCP previews.

```sh
sdk="$PWD"
python3 -IB "$sdk/tools/px.py" new ../MyStars --template keeper
python3 -IB "$sdk/tools/px.py" web ../MyStars --out ../Stars.html
python3 -IB "$sdk/tools/px.py" web ../MyStars --format folder --out ../StarsWeb --replay "$sdk/browser/guest/keeper-run.json"
python3 -IB "$sdk/tools/web_serve.py" ../StarsWeb --open
```

| Template | What to try | Starting point |
| --- | --- | --- |
| `vale` | Move with WASD or arrows, dash through pink wisps with Space, collect five fireflies, visit the shrine and go home | The garden uses typed roles per ID. Move a firefly in the grid. Automatic pilot checks the route. |
| `relay` | Move with A/D or arrows and hold Space to sprint. Return the orb three times | Two objects with imported meshes and a short editable paddle simulation |
| `keeper` | Catch six falling stars before three land. Use WASD and dash with Space | A skinned player, three falling objects and the Meridian observatory, a decorative GLB |

Press Enter to start, Esc to pause and M to mute. The SDK templates include effects. A soundtrack is opt-in. The local recording projects can contain separate licensed media.

A standalone HTML embeds its resources and opens from disk. A folder contains `index.html`, a SHA-256 manifest (`parallax-web.json`), content-addressed assets, a scene JSON file and a versioned module tree. Serve the whole folder from one origin with correct JS, Wasm and media types. Use localhost or HTTPS for WebGPU. Keep the entry page and manifest fresh when caching content-addressed files. The bundled POSIX preview server verifies a bounded 128 MiB snapshot and listens only on loopback. Ctrl+C stops it. Its checks detect damaged files and missing scene resources. A digest does not prove author identity. The exporter still preflights and loads a bounded level. Large-scale streaming and incremental level loading remain future work.

## Build a game over MCP

Use the [local stdio host](tools/MCP.md) with a separate project library. Only the trusted writer makes committed changes or exports. Give worker agents the proposal-only profile. Use `project_inspect` for IDs, browser defaults and the latest revision. Pass the returned revision into each subsequent write. Keep the project name in every call.

1. Call `project_create` with `{"project":"SkyRun","template":"blank","world":"grid"}`.
2. Call `project_patch` with the following data, replacing REV. The three placements receive IDs 1, 2 and 3 in this fresh project.

```json
{
  "project": "SkyRun", "revision": "REV",
  "operations": [
    {"op":"add","x":0,"z":4,"height":1,"yaw":0,"slot":0,"group":"Track/Launch"},
    {"op":"add","x":0,"z":0,"height":2,"yaw":0,"slot":1,"group":"Track/Loop"},
    {"op":"add","x":7,"z":0,"height":3,"yaw":0,"slot":2,"group":"Props/Loop"}
  ]
}
```

3. Call `project_web` with the returned revision. Add `"dry_run":true` to check the pilot before committing.

```json
{
  "project":"SkyRun", "revision":"REV",
  "web":{
    "mode":"runner", "title":"Sky Run",
    "markers":[
      {"id":1,"kind":"coin","guide":true},
      {"id":2,"kind":"gate","guide":true}
    ],
    "tints":[{"id":3,"color":"#00E1EC"}]
  }
}
```

4. Call `project_export` with `{"project":"SkyRun","revision":"REV","target":"browser"}`. Open the returned `player` relative to the configured library. The pilot uses the same Blood collision rules as the player. Verify the HTML in a real browser too.
5. To see the board as a 3D scene, call the same export with `"web":{"mode":"gallery"}`. The override applies once. `project_web` replaces the entire saved browser settings object in `parallax.json`. Restore its snapshot with `project_revert`. The native scene export remains the default for calls without `target`.

## Runner authoring contract

- Use up to 128 placements in total across eight model slots. Give each track placement an explicit marker ID, kind and guide flag. Changing the visible name or mesh leaves collision rules intact. Use exactly one guide per row. Kinds are `coin`, `magnet`, `double`, `shield`, `gate` for sliding, `barrier` for jumping and `train`. A train cannot guide. Pickups must guide.
- Start with `Track/Launch` and at least one more section. Use ASCII letters, digits or underscores for the section name. X equals −3, 0 or 3 metres. Within a section, rows run from highest Z to lowest Z in 4–8 metre increments scaled to 40–80 running metres. The first encounter is 32 metres away. Later sections repeat and mirror. See [the simulation](browser/runner/README.md) for timing and seeding.
- A `Props/Loop` placement shares its Z with a `Track/Loop` row. The exporter associates it with the guide's stable ID. Mirrored repeats reverse X and yaw. Keep the nearest edge at least 4.9 metres from the centre, the absolute X coordinate at most 12 m, height at most 10 m and rotated depth at most 12 m. Props are decorative. Clearance is checked against the track. Inspect placement against arches and other scenery. Use tints on props or gallery objects and material operations for slot roughness and metallic. Native Studio displays the board with the original materials.
- To import reviewed artwork, put a local GLB in the project's `imports/` folder. Call `project_add_asset` with project, revision, `"asset":"project_glb"`, `"file":"hachi.glb"` and `"sha256":"…"` from `sha256sum`. Use the returned `added_slot` in a placement or as the runner's optional `companion` slot. The original file stays in place. The host copies validated bytes to a new model binding. MCP has no arbitrary file upload. Use static indexed triangles with normals and an opaque base colour or an embedded PNG/JPEG base texture. The older free-grid and runner hosts draw the base colour and omit normal, roughness, occlusion and emissive maps. WebGL 2 Play uses the [material map reader for props and characters](browser/skin/README.md#check-material-maps). Check both hosts. Unsupported inputs include skins, animation clips and external resources.
- Optional runner `title` takes two words of 1–8 ASCII letters or digits. The default title and art are Railrift. To include permitted audio, place `browser.mp3` in the project root and set `music` to its lowercase SHA-256. No pin means no music file is read. Keep licensing records with the project.
- Normal exports run reviewed SDK or operator-approved guest code and read project data. The file limit is 32 MiB per embedded GLB, 48 MiB total and 12 MiB for the optional MP3. A game with `play=game` gets [smaller pictures](tools/MCP.md#good-to-know) in the exported copy instead of a refusal. Preflight checks bounds, resource totals and the course. Geometry caps include 1.5 million combined vertices, 1.5 million combined triangles and 5 million triangles after conservative instancing. For props the estimate assumes eight concurrent repeats. Browsers decode compressed media at runtime. An audio failure leaves the game playable.
- The runner preflight drives seed 0 at 30 updates per second for 120 simulated seconds. It rejects crashes and shield impacts. Passing one seed does not certify every route. Re-test guide changes, including high-speed transitions, after moving objects. When a scene patch adds or removes IDs, update browser settings to match before export.

## Write your own rules

The [Guest ABI v1 guide](browser/guest/README.md) describes the object table, input, fixed 120 Hz updates, events and limits. Review the starter’s `rules/` and try changing a speed or scoring rule. The normal export uses a known compiled module. To compile the edited package and export in one operation, use the explicit local command below. It needs Blood 0.0.26 and wasm-ld. Set `BLOOD` and `BLOOD_WASM_LD` if discovery fails.

```sh
python3 -IB tools/px.py web ../MyStars --build-rules --trust-source --out ../Variant.html
python3 -IB browser/guest/build.py ../MyStars/rules --trust-source --test --out ../Variant.wasm
python3 -IB tools/px.py web ../MyStars --module ../Variant.wasm --trust-module --format folder --out ../VariantWeb
```

Each override applies to one build. Inspect the reported module digest. The commands leave the project's saved pin intact. Never give the trust flags to unreviewed sources or binaries. Compilation and initialization execute code. Guest validation checks the ABI and snapshots, and cannot protect against a malicious program or infinite loop. A custom game needs to implement this interface. Existing native projects, island missions, SDL services and custom shaders require separate porting work.

### Connect the game to a grid

Inspect an existing starter with `project_inspect`. Send its entire updated `browser` object as `web` to `project_web` on a trusted connection. Request `dry_run` before committing. A fresh grid without browser settings defaults to an interactive gallery.

* In `mode=guest`, set `module` to the SHA-256 of the approved Wasm. The SDK includes Relay and Keeper. To authorize another reviewed module, the operator places it as `<sha256>.wasm` in a separate trusted directory and sets `PARALLAX_GUEST_LIBRARY` to that absolute directory for Studio or the MCP server. Keep it outside the project and worker-writable storage. Only exact pins are accepted. The server takes no source or executable path from the agent.
* `models` maps each used slot to a unique `kind` from 1 to 255. Defaults are slot + 1. Use `kind: 0` for one or more decorative slots. These render with authored heights and yaw, outside gameplay and collision. Optional `glow` is 0–100. Choose `stage: "court"` for the neon court or `stage: "scene"` for your own artwork. Choose a camera such as `{"height":16,"distance":9,"follow":1}`. Units are metres. Optional x/z parameters are offsets from the tracked object's position or the origin. Omit follow for a fixed shot.
* For one deforming character, put a supported GLB in `imports/<sha256>.glb`. Set `character` to `{"id":1,"sha256":"DIGEST","clips":{"idle":"Rest","move":"Run","dash":"Burst"}}`. The ID must be a gameplay placement. The renderer replaces the Studio model using the bind pose height. The [skin guide](browser/skin/README.md) covers mapping, supported interpolation, weights and restrictions. One 8 MiB character may have up to 16 skinned mesh nodes, 32 opaque indexed primitives and eight embedded base-colour textures totalling up to 8,388,608 pixels. Skinning runs on the CPU. The character and its editor proxy both count toward preflight budgets.
* Presentation settings include a two-word `title`, `goal`, `hint`, `instructions` and `dash` button label. The host supplies movement axes, dash and a secondary action (E or gamepad B), touch stick and dash, pause, retry, score storage, audio and rendering. UI text is plain text. The default HUD assumes a goal count and health.
* In `mode=vale`, supply `actors` entries with stable IDs and roles player, firefly, rock, shrine or wisp. This mode owns its visuals. The garden uses the bundled skinned fox. For layout validation and gameplay details see the [guest examples](browser/guest/README.md).

### Verify before publishing a local build

Pass `replay` beside `web` or `target` in an MCP call, or use the CLI's `--replay FILE`. The [paddle example](browser/guest/relay-run.json) and [star example](browser/guest/keeper-run.json) run with seed 1. An input step holds x/z from −100 through 100 and boolean dash/action for 1–7,200 ticks. Omitted controls are neutral. There are at most 512 steps and 72,000 ticks. A terminal state ends playback. Require `status` (won, lost or playing) and/or `min_score` to gate the build. The receipt gives the final state and event counts. No replay inputs enter the exported bytes. A mismatched expectation aborts publication.

Without a replay, generic guest validation only exercises startup and four ticks. Vale and Railrift additionally run their own pilots. A replay checks a specific path through game logic. Inspect the actual exported view and controls separately.

## Architecture and checks

The JavaScript host handles input, animation, graphics, HTML/CSS menus and Web Audio. Parallax supplies WebGL 2 with GLSL and WebGPU with WGSL. The [runner](browser/runner/README.md) and [guest games](browser/guest/README.md) use freestanding Blood compiled to Wasm. The browser host is independent of the SDL desktop renderer.

Run `make prepare web-test` with the pinned compiler and linker. For full browser checks use `node browser/checks/keeper.cjs Stars.html evidence webgl2` and repeat with webgpu or with the relay and vale scripts on their respective games. Rebuild and compare the trusted Wasm with `python3 -I -B browser/runner/build.py --verify --test`. Optional Playwright checks require local Chrome and the Playwright Node module. Use `node browser/gallery/check.cjs Workshop.html evidence` for a populated gallery. For the original Railrift course use `HW=1 node browser/checks/play.cjs Railrift.html evidence` and `node browser/checks/live.cjs Railrift.html evidence`. The former controls the clock in a temporary copy. The latter drives the unchanged file via keyboard and touch with gamepad access denied. Use `HW=0` to request software rendering.

[Built by ApexForge](https://ame-apexforge.org/)
