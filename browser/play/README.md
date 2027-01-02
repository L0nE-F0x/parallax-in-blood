# Parallax Play in the browser

One page plays every game made with the shared gameplay framework. The rules run in `play.wasm`, compiled from the same Blood package the desktop player links. This folder only reads State, draws it, plays sound and sends integer controls. [PLAY.md](../../PLAY.md) is the contract.

## The project object

The exporter writes one JSON object and the page reads it as `window.parallax`. Every resource is a `data:` URI in a standalone HTML file, or `assets/<sha256>.<ext>` in a folder export.

```js
{
  mode: "play",
  world: "grid",
  name: "SkyRun",                    // project name, also the storage key for saves
  wasm: "assets/….wasm",             // browser/play/play.wasm, application/wasm
  payload: "assets/….bin",           // exact bytes from play.encode, application/octet-stream
  assets: [                          // one row per model slot that any placement uses
    {slot: 0, uri: "assets/….glb", roughness: -1, metallic: -1, glow: 0}
  ],
  placements: [                      // every placement in the scene, templates included
    {id: 7, slot: 0, height: 2, tint: "#ffcc33"}
  ],
  texts: ["Sky Run", "Collect the stars", …],   // up to 37, index as in PLAY.md section 5
  settings: [0, 55, 60, …],          // the 48 integers of PLAY.md section 3, in order
  light: {exposure: 0, sun: 6, cover: 0},        // optional, the scene's light row
  lamps: [[7, 0xffd08a, 60, 100, 80, 0, 0, 0, 0, 90, 0]],   // optional, the lights of objects, columns as in PLAY.md
  look: "cinematic",                 // optional, the look of the project. Without it the classic one
  backend: "webgl2",                 // optional. "webgpu" requests the accelerated path
  gpu_effects: false,                // visual particles and water on WebGPU
  gpu_contacts: false,               // sweep sparks and droplets against up to 8 wall or door boxes
  gpu_light: true,                   // bounce light, glow and lamp shadows on WebGPU, false for none
  shadow_lamp: 0,                    // optional, one cone light by placement ID
  soils: [6, 7],                     // optional, slots whose material lies on the ground, see px_soils
  ruleIds: [41, 8],                  // optional, one stable ID per rule in payload order
  sounds: [                          // optional, the sound files of PLAY.md section 15
    {id: 3, uri: "assets/….wav", type: "audio/wav", kind: "effect", volume: 80, seconds: 1.25}
  ],
  cues: {open: 3, land: 0},          // optional. A file in place of a built-in sound, 0 for silence
  replay: {seed: 1, steps: […]}      // optional, previews only. See "Hooks for tools"
}
```

| Field | Rule |
| --- | --- |
| `payload` | The only source of rules. The page reads positions, settings, components and model extents from it too. |
| `settings` | Must equal words 6..53 of the payload. A mismatch means a stale export, and the page refuses to start. |
| `placements` | `id`, `slot` and `height` must match the payload. `tint` is `#rrggbb`. Leave it out when the component tint is −1. |
| `texts` | Real spaces, not `~`. Missing or empty entries fall back to a plain default. |
| `assets` | `roughness` and `metallic` are −1..10 as in other players. `glow` is 0..1 and adds the texture colour as light. |

`mixer.js` plays the sound files and `sound.js` everything else. Effects are read ahead, up to 96 MB decoded. A voice or a piece of music that is not ready starts late, an effect is left out, and a cue then uses its built-in sound. WAV music above 20 seconds is decoded in pieces of 4 seconds. A file that is missing or damaged is silent and stops nothing. Browsers play no sound before the first click, key or touch, so the title is silent until then.

A game with 2 to 12 levels has `levels` in place of `placements`, `texts`, `settings`, `ruleIds` and `light`. `payload` is then the whole file of PLAY.md section 14, `replay` is `{seed, levels: [{steps: […]}, …]}`, and `sounds` and `cues` count for all levels.

```js
levels: [{name: "The harbor", placements: […], texts: […], settings: […], light: {…}}, …]
```

The template keeps `<link rel="stylesheet" href="./style.css">` and `<script type="module" src="./main.js"></script>` once each, for the exporter to replace. `style.css` names its fonts by file name. They live in `browser/arcade/`.

## Playing

| | Keyboard | Gamepad | Touch |
| --- | --- | --- | --- |
| Move | WASD or arrows | left stick or pad | left thumb, anywhere on the left half |
| Jump, dash, act | Space, Shift, E or click | A, B, X | only the buttons the game uses |
| Pause | Esc or P | Start | pause button |
| Nearby choices | E | X | tap the prompt |
| Bag | B | Y | bag button |
| Confirm | Enter or E | A | tap the row |
| Leave choices | Escape | B | Close |
| Pause in choices | P | Start | switching away pauses |

On a moving camera, the direction arrow uses the same Blood target as the desktop HUD. `px_guide` returns the current instance ID, or zero when there is no active target. The page projects the point into its own viewport. It preserves the earlier browser selection for old modules without this export. The opening keyboard or touch hint can stay visible for up to 560 ticks.

Choice lists also have **A+** for larger text. If the level includes a second set of words, the other language is a button beside it. The title and Pause offer the same switch, even in games without choices. Changing text or returning from Pause keeps the selected row. A missing translation uses the original line. The browser reads names, prices, shortage messages and selection status from the same Blood code as the desktop players. Older player modules without `px_choices` still use their original offer interface.


R restarts and M mutes. F3 shows frame time, pixels and draw calls. A game pauses when its window is hidden or loses focus. A brief action pressed between ticks waits for the next tick. Opening a menu or losing focus cancels any waiting button press.

A clock shows only in games with a time limit. It counts down in whole seconds, rounded up. Result screens show the played time with tenths, rounded down, from the tick count. The desktop player prints the same text.

The page saves at every checkpoint, on pause and when it closes. Continue appears only for a save the rules accept. There is one save. In a single level, a run that starts over keeps the older one until it reaches a checkpoint, or until it has lasted longer than an older run that never reached any. The page says so at the start and on the pause card. The desktop has the same rule. A save that cannot be opened never blocks a new game. Its bytes move to `parallax.play.<name>.save.kept.1` to `.5`, the title says so, and later saves never touch them. Only a sixth refused save drops the oldest. Best score, wins and mute are kept apart from the save.

If the browser cannot store a backup, the original stays in its slot. Play can continue with saving disabled. Allow site storage or make space without clearing this game's data, then reopen the game. A failed ordinary save can be retried by resuming and pausing. If another tab changed or finished the run, return to the title for the latest save. The page checks the bytes again before replacing, clearing or moving a save. Browser storage has no atomic comparison across tabs, so use one active tab for each game.

Returning to the title from Pause or a level card retries a failed save. If it still fails, the title warns that recent progress was not saved. Continue opens the last saved run, even if it shows the same level. Without a saved run, only a new game is available.

### Levels

A won level shows a card with its score and time, the total and the name of the next level. The page saves the start of the next level as soon as it is ready. If storage is full, the card shows a warning. Make space while the card is open. The page retries when you choose Next level, return to the title or leave the page. If the warning persists, enter the next level and pause again after making space. This works even before its first checkpoint. Until a save succeeds, closing the page can lose your progress.

When Play Again returns to a level with streamed terrain and custom Blood code, the browser waits for the starting ground before saving the entry state. Losing before the first checkpoint still offers Restart level.

After a loss, Continue goes back to the last playable checkpoint and says how much time is left there. The browser takes the checkpoint on the exact simulation tick when you reach it. With storage available, losing on a later tick in the same frame still lets you Continue from that checkpoint. If a restarted level cannot write its new checkpoint, the older protected save stays available. If touching it ends the attempt on the same tick, the previous checkpoint or level start stays available. Restart level, also with R, begins the level again and keeps the save until the next checkpoint or level. New game asks once when the save is in level 2 or later. A new run can replace the old one at its first checkpoint or on reaching level 2. The corner shows the points of the whole run. A game in which nothing gives points shows no score at all.

### New abilities

Rules can change what the player can do. The page asks the rules after every step, so buttons, the key list, hearts and the dash ring always show what counts now. A new ability pops in, and a line names its key the first time in a run, such as "Space: Jump".

## WebGPU for authored games

Use [project_export](../../tools/MCP.md#request-webgpu-for-a-component-game) or add `?backend=webgpu` to a game URL. WebGL 2 remains the default. `?backend=webgl2` forces it without probing. Both render the same Blood steps, camera, models, joint poses, streamed regions and HUD. On WebGPU the host uses WGSL, a depth pass, four samples per pixel, instanced scenery and separate near and far terrain shadows.

Check F3 and the `#view` dataset. `backend` is the active renderer. `presentation` is `direct` or `bitmap`. A failed canvas colour check triggers a second check via OffscreenCanvas and an image bitmap. This path needs no application readback during play. `?backend=webgpu&present=readback` explicitly requests a diagnostic copy. Missing adapters, failed probes or device loss can select WebGL 2 with a short `fallback` reason. A lost device pauses a live game, preserving the simulation. Release held buttons before resuming.

For a [private replay](../../tools/MCP.md#request-webgpu-for-a-component-game), check the frame's `renderer.retry` and `renderer.adapter` as well as the active backend. If Vulkan prevents both display paths from starting in Linux Chrome, the replay can retry in a clean browser with a diagnostic copy after a failed canvas check, or with WebGL 2. Normal play keeps the player's chosen settings. A lost device during a run uses the in-page recovery path.

`?backend=webgpu&effects=compute` adds GPU spray, debris and an 18 m patch of linear shallow water with foam. The 96 × 96 field uses a constant depth of 1.2 m. The 768 slots recycle older particles. These details never decide damage, buoyancy or saves. Reduced motion or `?effects=off` suppresses them. A dry level needs a relevant event to show particles.

Each [particle burst](../../PLAY.md#particle-burst) can add a second layer of GPU sparks, floating dust or droplets. A water contact still has its own slot alongside all three Blood sources. Small, medium and large add 24, 36 and 48 particles per layer. The position, birth tick, seed and lifetime come directly from the rules. Burst particles use the current simulation tick even when a frame catches up by 30 ticks. After a seek or a longer gap, live authored layers rebuild from their original seeds. The wave patch and contact spray can reset. Continue and level entry clear visual history. Older modules keep the sprite-based spark treatment. WebGL 2 and desktop keep the shared Blood effects.

For private inspection, copy `frame.stats.effects` inside `__pxObserve`. This object is reused. It is absent or null without the compute pass. `sources` holds up to three records with the following fields.

- The zero-based rule `index`, stable `ruleId` within the level and placement `object` ID. The optional `ruleIds` list must have the exact rule count and distinct integers from 1 to 2147483646. An absent or malformed list gives `ruleId:null`.
- The `event` and `subject` numbers of the triggering rule, or null if unavailable. Interpret the subject according to its event in [PLAY.md](../../PLAY.md).
- The `preset` index from the particle burst table, unsigned 32-bit `seed`, birth `tick`, `age` and `lifetime` in 120 Hz ticks, plus the latched world position `x`, `y`, `z` in metres with Y up.
- The `alive` count of GPU slots with remaining lifetime for this source, tracked without a GPU readback. Occlusion can hide particles. `effects.particles` includes contact and wake particles too.
- The `bounds.min` and `bounds.max` XYZ triples enclose the entire flight of this layer including its billboard or mark. They are conservative estimates in metres. `response` selects free flight (0), spark bounce (1) or droplet mark (2).

Check `effects.added` and `effects.dropped` for accepted and rejected layer requests on the latest tick. `effects.rejected` counts rejected requests since Blood last cleared the track, saturating at 4294967295. `effects.overwrites` counts live GPU slots recycled by later particles.

### Particle contact with a plane

Opt into WebGPU compute effects to enable contact for authored sparks and droplets on a visible, harmless flat floor. `effects.contacts` reports whether this floor is available. The plane lies at Y = 0.014 m to keep marks just above the ground. Dust stays airborne. Sources below Y = 0, hidden or harmful ground, unknown styles and streamed terrain skip contact. The default uses only the plane. Platforms, dynamic water height and moving obstacles are outside this model. A level change or a change in plane availability clears old contact state. A live layer can reconstruct its position after a camera cut.

Each spark loses 42% of its horizontal speed and rebounds with 34% of its vertical impact speed once. The next hit settles. Droplets become expanding marks that fade over ten ticks. These responses reuse their original slots and never create child emitters or gameplay events. A mark may finish fading before the slot expires. The extra device buffer holds 12,288 bytes for 768 slots. Ordinary play never copies it back.

For an independent portable calculation use `play.contact_step(mut particle,plane)` with `play.SurfaceParticle` and `play.ParticlePlane`. One call advances one 120 Hz tick. Use the default plane for sparks or set `restitution:0.0` for droplets. Initial positions must lie on or above the plane. Positions are bounded to ±100,000 m, speeds to ±1,000 m/s, friction and restitution to 0 through 1. A failed call returns false and preserves the particle. Keep the same plane for the entire flight.

For a private check, use `node browser/play/checks/gpu.cjs CASE NEW_OUTPUT`. Put a replay folder export at `CASE/replay` and `{"frames":[{"tick":65,"digest":"…"}]}` in `CASE/expect.json` using native trace rows. A matching ordinary folder export at `CASE/live` adds a simulated gamepad loss and resume check. The comparison uses gathered light for the cinematic look and plain light for the classic look. It requires matching simulation states before comparing colours. The default test uses SwiftShader. Set `PARALLAX_GPU_ARGS` for a hardware browser and `PARALLAX_GPU_PRESENT=bitmap` when that path is expected. `node browser/play/checks/compute.cjs NEW_OUTPUT` compares the wave solver and particle contacts with independent calculations and checks GPU particle positions after batching and cuts. `contacts.json` records launches and six subsequent samples with XYZ positions, XYZ velocities, hit count, ticks since impact and impact speed. Set `PARALLAX_NO_TIMING=1` to skip its timestamp workload. Both checks need Chrome and Playwright.

For native comparison, run the compute check with `PARALLAX_CONTACT_PARITY=1` and a new output directory. Inside its `parity` subdirectory run `blood test play --release` with the workspace compiler. This isolated fixture tests the actual 84 GPU launches against six later samples per particle. It checks all nine fields within 0.00005. The fixture excludes initialization randomness, rendering and the water grid.

When frames stay slow the page first lowers resolution, then shadows and grass, and goes back if that did not help.

### Sparks and droplets against a door

With `gpu_effects: true` and `gpu_contacts: true`, sparks and droplets also hit up to eight still, box-shaped walls or doors in placement order. For a reversible comparison, use `?backend=webgpu&effects=compute&contacts=solids`, change `solids` to `plane` for the original ground response or to `off` for no contacts. WebGL 2, the native players and reduced motion retain the ordinary Blood visuals. Older Wasm modules keep their existing floor effects.

Only a visible, harmless flat floor enables these extra contacts. Blood samples the active gameplay boxes at each 120 Hz tick, including their actual yaw and elevation. A door still blocks particles while its lower half sinks. Once the gameplay body stops blocking, new particles can pass. A droplet resting on a vanished door falls. Walls with a motion, round bodies, crates, platforms, spawned objects and streamed worlds are excluded. Use the gameplay collision shape to interpret a hit. Gaps between slats and other fine mesh details do not cut holes in a solid box.

Both incident and reflected segments are swept against 14 mm of clearance. An emitter inside an obstacle can escape. Simultaneous hits resolve by lowest stable placement ID with ground first. One bounce retains 34% of the incoming normal speed and 58% of tangential speed. Droplets draw a fading ring along the contact face. Gameplay, score and saves never depend on these contacts.

The optional `effects.solids` report lists current `ids`, `skipped` moving or circular wall and door count, `overflow` beyond eight and `uploaded` bytes this frame. IDs are sampled while a burst is active. A module without the extra query reports `unsupported`. The GPU adds `historyBytes` (35,200) and `markBytes` (12,288). Live catch-up adds up to 12,000 bytes per frame. A seek can reconstruct the preceding 88 ticks, including a door change. Normal drawing uses no impact readback.

Run `node browser/play/checks/lamp.cjs NEW_OUTPUT --solids` for the shutter example. It writes an editable project, a replay, the input plan and matched frames with two simultaneous effects. Check `report.json` for the gate and side-wall pixel comparisons. A later release of sparks should pass through the opening while the walls still stop particles. For a headless comparison, `play.box_step(mut particle,plane,boxes)` accepts up to eight `play.ParticleBox` values with a centre, half lengths, yaw sine and cosine, and distinct positive IDs. The compute check also writes `walls.json`. With `PARALLAX_CONTACT_PARITY=1` run `blood test play --release` in its `parity-solids` folder to compare 12 fields and the exact impact ID against the Blood reference.

### From daylight to a rainstorm

A single grid level can fade from its authored lighting to one new set of conditions. For example, to start at one second and reach a rainy night two seconds later, include this option beside `shadow_lamp` in the exported page.

```js
weather_transition: {start:120, duration:240, light:2, rain:75, fog:45, dark:35, cover:8}
```

Use all seven integers. `start` ranges from 0 to 1,000,000 simulation ticks and `duration` from 1 to 120,000 ticks at 120 Hz. `light` selects day (0), dusk (1), night (2) or indoor (3). `rain`, `fog` and `dark` are percentages, each 0 to 100. `cover` ranges from 0 to 10. The sky colours, exposure, sun height and authored lamps stay under the scene's control. Blood eases the sunlight, ambient light, sky brightness, fog, clouds, automatic night lights and wetness. At the end the new look holds. The cue uses the current game tick, including after a restart, load or seek. It adds no save data or game rules.

Append `?weather_transition=120,240,2,75,45,35,8` to override it per launch, or `?weather_transition=off` to use the unchanged scene. Both desktop hosts take `--weather-transition 120,240,2,75,45,35,8` or `--weather-transition off` with `--play-project` or `--game-replay`. An optional packaged `bin/weather-transition.px` holds that comma-separated decimal row and a single newline. Missing or damaged defaults leave the game playable.

Replay frames report `weather_transition` only when requested. Its `status` is `before`, `active` or `complete`, with `tick`, eased `share` in thousandths and current `rain` rounded to whole percent. Browser `frame.stats` also includes the report. Multi-level and streamed games report `unsupported` with a `reason`. Older Wasm modules and invalid browser requests do the same. The native command rejects malformed rows.

Run `make play-web bin/player bin/parallax` and `node browser/play/checks/lamp.cjs NEW_OUTPUT --weather` with Chrome and Playwright. Compare matched desktop and browser frames in `NEW_OUTPUT` and look for identical game digests in `report.json`. In `replay.html?backend=webgpu` call `await window.parallaxPlay.seek(240)` to inspect the midpoint. Reload with `&weather_transition=off` for the same view under the original light.

### A spotlight behind a moving shutter

Choose one placement carrying an authored cone lamp. In a single-level grid game, give `shadow_lamp` its **placement ID**, an integer from 1 to 2147483646. Set 0 or omit the key to keep ordinary lights. For a reversible comparison, append `?shadow_lamp=7` or `?shadow_lamp=0` to the exported page URL. The query overrides the project option. For a moving streetlamp on placement 7, for example,

```js
lamps: [[7, 0xffc67e, 148, 680, 90, 0, 0, 0, 100, 32, 0]],
shadow_lamp: 7
```

The row above puts the lamp 90% of the way up the model and aims a 100° cone 32° down, reaching 14.8 metres. Blood computes its pose and perspective projection. The same sixteen-light budget, flicker, priority, motion and game state apply with the option off or on. If the lamp is temporarily hidden, disabled or below budget, the depth pass stops. It resumes automatically.

WebGL 2, WebGPU and both native OpenGL players use one extra shadow map. High quality uses a 1024 × 1024 map and four filtered comparisons. Lower qualities use 512 × 512 and one filtered comparison. The draw includes rigid and skinned casters. Only the selected bearer skips its own lamp pass. Models close to the bearer can remain submitted beyond the camera edge. The mask applies to direct lighting on the models, floor, grass and wet floor highlights. Atmospheric beams, airborne particles and translucent overlays retain their usual approximations. Directional sun shadows remain separate.

For either desktop player, pass `--shadow-lamp 7` alongside `--play-project` or `--game-replay`. A packaged player can carry the default in `bin/shadow-lamp.px`, a decimal placement ID followed by a single newline. An explicit `--shadow-lamp 0` disables it. A damaged or absent default keeps the original lamp lit. Desktop players reuse an unchanged depth map, so a stationary light can report zero draws while active.

A requested lamp adds `shadow_lamp` to browser replay `seek()`, `frame.stats` and each native replay frame. Its fields are `id, status, size, draws, depthBytes` and a short `reason` when unavailable. `depthBytes` budgets four bytes per depth texel, including retained storage while inactive. Driver overhead varies. Status is `active`, `inactive` or `unsupported`. A missing lamp, omnidirectional light, template, shot, zone, multi-level game, streamed world or older module yields an unsupported report. The original level remains playable.

Run `node browser/play/checks/lamp.cjs NEW_OUTPUT` with Chrome and Playwright for a self-contained moving lantern, gate and skinned character. The script saves `replay.html`, matched frames and `report.json` for both backends and detail levels. Append `?backend=webgpu` to that replay and use `await window.parallaxPlay.seek(120)` then `seek(160)` on the same object to see light pass through the opening. Set `PARALLAX_OLDER_PLAY` to an older compatible play module to test fallback. Use `PARALLAX_GPU_ARGS` and `PARALLAX_GPU_PRESENT=bitmap` with a suitable hardware browser.

Use `make bin/player bin/parallax` and append `--desktop` to the fixture command for the same replay on both desktop players as well. It writes an editable grid project under `NEW_OUTPUT/project`. Run `bin/player --play-project NEW_OUTPUT/project --shadow-lamp 16777217` to play. Wait until the gate opens, walk right and head straight for the cyan portal.

For timings on an idle machine only, use `node browser/play/checks/lamp.cjs NEW_OUTPUT --timing`. This alternates off and on for two rounds by default. Set `PARALLAX_LAMP_REPEAT` from 1 to 6. It measures 90 frames through tick 240 at 960 × 540. Screenshots are outside the window. WebGPU `shadowMs` covers both shadow passes when active. WebGL's GPU clock covers the scene as a whole. Check support and the number of samples before interpreting a timing.

### Light between surfaces

With `backend: "webgpu"` corners and the feet of objects darken, coloured surfaces throw light on what stands beside them, bright things glow and the lamps that objects carry throw shadows. Set `gpu_light: false` in the export, or open the page with `?backend=webgpu&light=plain`, for the picture without them. WebGL 2 and the native players never draw them. Rules, saves and digests never depend on them.

The solid scene is drawn once more at half width (`nearMs`), then compute passes gather light within three metres and build the glow (`gatherMs`). In a close-up the search for reflected colour is limited to the distance spanned by a quarter of the picture height at that surface. A surface farther back can still block the sky. Only what the camera sees takes part. No earlier frame is used, so nothing trails and a seek always gives the same picture. The four lamps nearest to the focus, weighed by reach, throw shadows (`lampsMs`). Each has a cube of 256 x 256 maps that is drawn again only when something in its light moves. Medium quality takes two thirds of the samples and two lamps. Low quality leaves out all of it and frees the pictures. Streamed scenery and grass throw no lamp shadows. `data-light` on the canvas says `gathered`, `plain` or what failed.

### Streamed scenery visibility

Use `?backend=webgpu&cull=gpu` to refine streamed scenery submissions for the camera and both shadow maps on the GPU. A browser export can also request this with `gpu_cull:true`. Compare using `?cull=camera` for camera refinement alone and `?cull=off` for Blood selection alone. The default remains off. Missing storage or compute support keeps Blood visibility. WebGL 2 uses the same Blood path.

Blood selects squares, filters placement spheres and computes the three detail levels and their fades. WebGPU can then reject a mesh whose rotated box falls entirely beyond one of six clip planes. Each remaining row keeps its order within its draw. Each shadow map starts with the complete set of nearby casters. An offscreen tree can still cast a visible shadow.

F3 and `motion.stream.visible` count Blood candidates, including two rows during a detail transition. Check `motion.stream.cullMode` and `motion.stream.shadowCullMode` for the active paths. The combined control upload is `motion.uploads.visibilityBytes`. GPU intervals appear under `motion.costs.visibilityMs` and `motion.costs.shadowVisibilityMs` when supported. A cached shadow map needs no new computation. Device buffers reserve up to 2,988,112 extra bytes for camera visibility. Shadow buffers grow with streamed demand up to the same limit per map, for a total of 8,964,336 extra device bytes across all three views.

After `seek` or `motion` on a private replay page, call `await window.parallaxPlay.visibility()` for that camera submission. Pass a placement ID from 1 to 2147483646 to inspect up to two rows of one object. Passing 0 requests only totals and samples. The request reads GPU commands asynchronously outside ordinary play, up to 286 KiB for the camera and 30 KiB per shadow map. The report includes these fields.

- `tick`, `mode` (`gpu`, `blood` or `none`), `candidates`, `submitted`, `culled`, `triangles` submitted, `trianglesCulled`, `candidatesByLod` and `byLod` submitted in near-to-far order.
- On WebGPU, `shadows` describes the actual shadow atlas with its own `mode`, render `tick`, `cached` flag and `candidates` per map. Each of `near` and `far` reports `submitted`, `culled`, `triangles` and `trianglesCulled`. The ID samples and target below refer to the camera only.
- Up to 24 submitted `ids` and 24 entirely omitted `culledIds`. The optional `target` contains `id`, `status` and `instances`. Each instance includes the model slot, detail level, submission state, foot position and height in world metres, Y up.
- `submitted` means a row entered a colour draw. Depth, transparency and dithering still affect its pixels. `culled` means all its candidate rows missed the camera test. `outside-candidates` means Blood supplied no rows, which can also happen for unloaded or removed objects. `unavailable` covers levels without streamed scenery and older region modules without stable ID inspection.

Run `node browser/regions/visibility.cjs` for clip-plane and camera-cut checks with a real WebGPU device or SwiftShader. Add `CASE NEW_OUTPUT` with the Valley replay files described above to compare landscape and portrait frames byte for byte and exercise loss and fallback. For a shadow test, export two disposable copies of this case with placement 1000008 (oak, slot 11) moved to (−10, 0, 4) metres and scaled to 15 m high. Keep its shadow enabled in the first and disable only its shadow in the second. Append those two case paths to check the offscreen tree and the pixels it shades at tick 65.

## Light

`light.js` is generated from `shaders/look.glsl` and holds the tone curve, the light on models, the ground, the sky and the window around the player. The desktop compiles the same text. Run `make play-look` after a change there; `embed.mjs --check` in `make web-test` finds a stale copy. The constants come from `play/look.blood` through `px_look`.

The hollows of streams and ponds are the same formula as `hollow()` in `play/beds.blood`, but a pixel looks at 12 of up to 46 pieces: those that may dig deepest there. After a change to it run `node browser/play/checks/hollow.mjs`. It compares those 12 with all pieces in WebGL 2 and WebGPU for three scenes and nine of chance, right below and from 2 metres away, as a slanting look does.

## Skinned slots

A model file with a skeleton or clips is found by its content and needs no mark in the project. `loadSlot` returns its rig, and one `Cast` from `browser/skin/cast.js` holds the pose of every object, up to 128 rows and all placements. After each step the view calls `cast.pose(slot, id, clip, ticks, speed, height)` for every visible object and then `cast.end()`. `clip` is the animation number from the state, `ticks` counts from when it began, `speed` is in mm/s and `height` in metres. Walks follow the distance covered, clips fade into each other, and the graphics card bends the vertices for the picture and the shadow. The desktop runs the same logic, so both show the same limbs. All other models get procedural motion from the animation flags.

## Measuring a moving scene

Add `?profile=1` to enable optional GPU timing and press F3. The device can refuse timestamps. The game still runs and reports unavailable timing. The last reading includes its simulation tick because GPU results arrive later. WebGL 2 measures the scene with a disjoint timer query. WebGPU collects timestamps across active scene passes. WebGL includes the final blit. WebGPU excludes queue writes and the bitmap transfer. The final screenshot sits outside both intervals. Neither clock measures display latency.

On a private single-level replay page with profiling enabled, `await window.parallaxPlay.motion(300,120)` warms at tick 60 and draws two simulation ticks per animation frame until 300. Use [project_replay](../../tools/MCP.md#profile-motion-in-a-replay) for a project comparison and final screenshot. A motion call only reports available results. It never waits for a missing GPU timestamp.

For a slow window, inspect `motion.gpu.slowest`. It pairs the slowest valid device timestamp with its original tick, CPU time, dynamic stage bytes and main model draw counts. A missing measurement gives `null`. Check `motion.models` for the range of triangles and peak draw calls, then seek to the reported tick to look at the scene. The screenshot and any extra seek are outside the measurement.

Run `node browser/play/checks/motion.cjs CASE NEW_OUTPUT 300 120` with the same files as the GPU check above, including tick 300 in the native trace. It checks both backends at 800 × 450. Append a repeat count from 1 to 8 to alternate backend order. Set `PARALLAX_GPU_EFFECTS=1` on a wet level to repeat a window after another run and compare compute activity and final pixels. Save the browser version, flags, GPU, resolution and window with comparisons. Keep the timing machine idle.

## Hooks for tools

With `replay` in the project object the page draws exact moments of that plan and nothing moves by itself. Without it `window.parallaxPlay` does not exist.

```js
await window.parallaxPlay.seek(240)      // tick 240 with the heads-up display
await window.parallaxPlay.seek("title")  // the title screen
await window.parallaxPlay.seek("end")    // the last tick with the win or lose screen
// → {at: 240, tick: 240, status: "playing", score: 30, digest: "b6d7633326440cc0"}
```

The promise resolves after the frame is on screen. A tick after the end gives the last tick with its real number. A tick behind the current one starts again from 0. `"end"` shows the plain last tick when the plan stops before the game does. Camera, effects and interpolation advance once per tick, so the same seek always sends the same data to the graphics card. The graphics driver may still round a few see-through pixels, such as dust, one step of 255 up or down, so compare pictures with that tolerance and use `digest` for exact equality. `digest` equals the one from `bin/play replay`.

With levels a moment is `LEVEL-TICK`: `seek("2-600")`, or `seek("2-card")` for the card after level 2. The answer also has `level`, `tick` and `status` are those of the level, and `score` is the total. A level the plan never reaches is refused with the reason.

A project with game code of its own ships its own module in `wasm`, with the same exports. The page refuses any module that has imports, so that code cannot reach the network, storage or the page. It decides only what is in the State, which may have 128 KiB. When it fails in the middle of a tick, a card says so and offers a new run, and the last save stays. An endless loop is not caught here: `project_playtest` finds it before the export.

During normal play a tool can set `globalThis.__pxObserve = frame => …` before the page starts. It is called after every draw with `stats, tick, status, score, health, lives, collected, total, phase, digest, actorCount` the first 24 `actors`, `yaw` for a camera that the player turns, and `sound`, which is null without sound and else `{music, shots, loops, held}`: what plays now. A game with levels adds `level`, and its `score` is the total.

On the title, `frame.stats.portrait` reports the chosen `yaw` in radians and `lift` in player heights. `before` and `after` count blocked sightlines in the initial and selected views, each out of 72 samples across the hero, screen shapes and camera sway. `blocker` and `remaining` give the smallest blocking object ID in each view, or 0 when clear. The report is null outside the title and with older game modules.

The shared Blood camera tests oriented model bounds for up to 128 visible game objects, including non-solid scenery. Mesh holes, animation and streamed cells can affect the final pixels. Check an actual title frame. Starting play eases back to the authored view. Movement, action, camera input, automatic running and reduced motion skip the remaining transition.

Each reported actor includes `spawnProgress`, a visual value from 0 to 1 or `null` for a row with no visible instance tracked by the view. The scale effect has finished at 1. The first frame of Continue shows existing instances at 1. Later spawns still animate. This value describes the animation alone. It cannot tell whether a mesh is off camera or occluded. It has no effect on saved bytes or the gameplay digest.

### Which object covers a pixel?

After a private replay's `seek` or `motion`, use `pick(x,y,target=0)`. Give integer pixels from the top left of the draw buffer. A screenshot can have a different size. For example, on the crate fixture in [pick.cjs](checks/pick.cjs) at 960 × 540 CSS pixels,

```js
await window.parallaxPlay.seek(59)
const view = document.querySelector('#view')
const x = Math.floor(480.5 * view.width / 960)
const y = Math.floor(235.5 * view.height / 540)
const result = await window.parallaxPlay.pick(x, y, 16777216)
// result.target.status === "occluded", result.occluder.id === 16777217
await window.parallaxPlay.seek(61)
const clear = await window.parallaxPlay.pick(x, y, 16777216)
// clear.target.status === "visible"
```

- The reply includes `supported, backend, width, height, x, y, tick, hit, target, occluder`. A hit gives `kind, id, source, depth`. Near and far clip planes are 0 and 1. `object` names a game instance and its original placement, including spawned copies. `scenery` names a streamed placement in its own ID space. Ground, grass, solid effects and sky have zero IDs.
- Give a game object ID from 1 to 2147483646 to test the same pixel against that object alone. `target` gives `id, status, depth`. A `visible` or `occluded` target has depth. For `occluded` the front hit is also `occluder`. A `miss` means the submitted object leaves this sample clear. `not-submitted` includes hidden, culled and unknown IDs. Both have null depth. The default 0 skips this pass and leaves `target` null.
- `panels` lists the boxes over this pixel separately from the solid result. Each box has `id,left,top,right,bottom` in draw-buffer pixels, including left and top and excluding right and bottom. Pixel centres determine coverage. Check the image for transparent corners, rounded edges, overlapping boxes or fading text. No text content or DOM paths are returned. Panel IDs are `health, goal, inventory, score_time, combo, aim, arrow, message, hint, bag, sound, pause, stick, act, dash, jump, enter, menu, card, shop`. Older players can omit this list.
- The solid sample uses the displayed pose, triangles, depth order and cutouts on WebGL 2 or WebGPU. It ignores overlays and translucent particles. A single centre sample may differ from a multisampled edge. Inspect one or two neighbouring pixels when uncertain. Seek again after resizing or changing device. Older region modules without placement IDs can return `supported:false` with a reason.
- A request repeats solid geometry into a 1 × 1 integer target. It reads 16 bytes per pass, up to 32 bytes total. It can process up to 512 submitted game rows and 65,536 streamed rows, including a temporary 256 KiB stream index buffer. Allow time for shader compilation on the first call. Normal play has no inspection draws or readback.

### Trace the sun shadow

For a solid surface in an ordinary grid game, pass `true` as the fourth argument. The shadow always refers to the **front hit**. Seek before and after a change to test whether removing a caster clears the ground under it.

```js
await window.parallaxPlay.seek(59)
const dark = await window.parallaxPlay.pick(562, 293, 0, true)
await window.parallaxPlay.seek(61)
const light = await window.parallaxPlay.pick(562, 293, 0, true)
// In the same fixture, dark.shadow.caster.id === 16777217
// light.shadow.caster === null and light.shadow.visibility === 1
```

- `shadow.visibility` samples the renderer's filtered sun map, from 0 for shade to 1 for full light. The directional shadow factor is `1 - strength * (1 - visibility)`. Material, incidence angle, local lamps and contact darkening also affect pixel colour.
- `size` is the square map's side in pixels. `texelMetres` gives the width of one texel on the light plane. `x,y` are zero-based indices from the **lower left** of that map. `receiverDepth` uses the same slope-dependent normal offset and depth bias as the colour pass.
- `caster` gives the nearest submitted mesh at that texel centre, using the light camera, shadow winding and dissolve cutoff. It includes the game instance ID, source placement ID and projected depth. The mesh can be the receiver itself. A null value means this texel is empty. A soft edge can still be shaded by neighbours. Use `visibility` for the actual filter result. The probe is one sample, so derivatives of fine surface detail and coverage at a silhouette can vary.
- Sky, unlit materials, back-facing receivers, points outside the map and streamed scenes return `shadow.supported:false` with a reason. The probe does not resolve the separate streamed cascades. An ordinary shadow request adds at most two solid passes and 32 bytes of result data. No shadow inspection runs in live play.

Use `?tier=high`, `?tier=medium` or `?tier=low` on private replays to compare detail at the **same resolution**. High uses a 2048 map. Medium and low use 1024, with different grass and airborne particle budgets. Low also uses the reduced streamed scenery budget. Normal play retains automatic quality.

Run `node browser/play/checks/pick.cjs NEW_OUTPUT` in Chrome with Playwright. Add a Valley replay folder as the second argument for the scenery test. It also exercises the WebGPU indirect path.

In Node, `replay.mjs` runs a plan through the same host without a page, and `savefile.mjs` reads and writes whole save files.

## Checks

```sh
node browser/play/checks/test.mjs            # rules, saves, plans, pacing. No browser
node browser/play/checks/orders.mjs          # a seek sends the same picture whichever way it is reached. No browser
node browser/play/checks/far.mjs             # imported rig, memory limits, interrupted uploads
node browser/play/checks/gltime.mjs          # simulated WebGL counters and timing
node browser/play/checks/gputime.mjs         # simulated WebGPU counters and timing
node browser/play/checks/check.cjs ../Shots  # real Chrome: scenes, menus, saves, levels, new abilities, held keys, HUD, touch, sound, flicker, previews
node browser/play/checks/check.cjs ../Small compact hybrid  # keyboard and touch, rotation, pause and Continue
node browser/play/checks/perf.cjs ../Shots   # frame pacing and garbage
python3 -I -B tools/test_live.py -v -k input -k focus_cancel # Linux and Chrome exports at simulated 30, 60 and 144 Hz. Build both desktop players first.
python3 -I -B tools/test_web_shop.py -v      # shop and bag: keys, a gamepad, touch, small screens, own game code. PARALLAX_PICTURES keeps the pictures
node browser/play/checks/bundle.mjs meadow ../Meadow.html
```

Set `PARALLAX_PLAYWRIGHT` and `PARALLAX_CHROME` when they are not in the usual place. The scenes come from `checks/demo.mjs` and `play/samples`, which need `bin/play`. Phone views are Chrome emulation, not a phone.
