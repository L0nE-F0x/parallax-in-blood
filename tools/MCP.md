# Parallax tools for local agents

Use one local stdio server per agent. Set `PARALLAX_PROJECTS` for a shared project library. Leaving it unset selects the original five checkout tools for models, Blender and layouts. These modes are separate. Neither starts a network listener, calls Tripo or needs an API key.

## Work in the background or alongside a creator

Your harness can use the stdio server without opening Studio. Keep
**PARALLAX_PROJECTS** pointed at its chosen library. Use the public tools below
for edits and tests. Rendered previews still need a graphics backend.
A creator can optionally run **bin/parallax --project /path/to/library/garden --follow**
against the very same directory, or turn on **Project → Follow saved edits**.
No extra tokens or server connection are needed by Studio.

Inspect first and use each returned revision for the next edit. Preview with
**dry_run** where supported. Only committed edits become visible. Allow about
750 ms between distinct visual steps. The watcher can skip intermediate saves.
A stale revision requires another inspect even after restoring identical bytes.
[Studio](../STUDIO.md#watch-an-agent-from-studio) protects drafts, unsaved edits
and history. A reviewer still decides whether to accept a proposal.

## Look up one edit

If the client clips `tools/list`, call `project_inspect` with the project and an `operation`. This read-only form returns the current revision and the same constraints used by the validation step. No scene rows or images are included.

| Arguments for an existing game | What to read |
| --- | --- |
| `{"project":"summit","operation":"list"}` | Operation names available with this installation and the batch limit. |
| `{"project":"summit","operation":"component"}` | Required fields and `fields`, including the roles, motions, flags, units and ranges. Include at least one field from `change_one_of` when present. |
| `{"project":"summit","operation":"component.speed"}` | The speed constraint alone. A speed of 60 is 6 metres per second. |
| `{"project":"summit","operation":"transform"}` | Supply a nonzero value in at least one of `nonzero_one_of`. |

Use a plain `project_inspect` or `project_query` to find the placement ID. Set the height of a placement with `edit`. A moving hazard uses `component` with `motion`, `angle`, `speed` and `range`. For example, if 2 is an existing hazard, try `{"op":"component","id":2,"motion":"patrol","angle":90,"speed":60,"range":80}` inside a dry-run batch on the inspected revision. A schema lookup cannot prove that references or a route work. Validate the batch and replay the game.

## Make a game from nothing

Use [`project_prefab`](../PREFABS.md) to create and update linked groups across levels. `project_inspect` shows their source and copy IDs. `project_export` lists the biggest models and sounds and gives examples of the placements, rules and cues that use them.

The tools cover the whole way from an empty library to a tested desktop and browser game. An agent needs no compiler, no Studio and no extra permission. The server sends this loop to every client when it connects.

| Step | Tool | What you get |
| --- | --- | --- |
| Start | `project_create` with `template=game` | A small game that already works: a hero, three gems, a drone and a goal. `valley`, `escape`, `arena`, `climb`, `runner` and `wide` are finished games to change. `valley` shows hills, a brook, meadows, evening light and sound beds together. |
| Import | `project_add_asset` | A [file of another program](#open-a-file-from-another-program): FBX, COLLADA, OBJ, STL, PLY, 3MF, GLB, glTF, VRM, BVH, BLEND or ZIP. Give a slot or a name to replace a model. |
| Make things | `project_model`, `project_character` | Models from simple shapes, and rigged characters with nine animations. Each fills a model slot. |
| Look | `project_model_preview`, `project_preview` | Pictures of models before you save them, and of the game as it starts. |
| Listen | `project_sound`, `project_listen` | Import sounds, then hear a short WAV at the chosen volume and inspect its levels. |
| Build | `project_patch` | One atomic batch of placements, components, settings, rules and texts. |
| Check | `project_check` | Everything that stops the game from working, with the placement and the fix. `unwinnable` follows a chain to the first broken rule, or names the payments that cannot all be made. When available, use `index` and `rule_id` together to repair it in this level. Warnings allow export. For a `verify_code:true` warning, check that the [project's own code](../GAMECODE.md) provides the missing behavior. |
| Play | `project_playtest` | Several play styles and seeds: win rate, time, what hurt the player and what was never reached. |
| Share | `project_show` | Leave one paused replay moment for Studio Follow. A trusted author can offer it while Studio is closed. |
| See | `project_replay` | Frames of a run at the moments you choose. `host=both` also compares the desktop and browser state. |
| Ship | `project_export` | A desktop folder or a browser page. The written files must replay a recorded run exactly. |

Every change needs the `revision` you last saw. It returns the new one, the `changes` as `[before, after]`, `counts` and `next_id`, but not the rest of the scene: `project_inspect` has that. Fields that you leave out of a component, game or rule keep their value. A stale revision changes nothing: inspect and try again. `project_revert` undoes any change, including models.

Write device-independent **How to play** instructions in text 5. The browser puts your paragraph above its own keyboard or touch controls. Describe the objective, risk and actions. Use text 34 for an optional touch version of the opening hint in text 2. A `touch_help` warning identifies likely keyboard-only wording in a goal, opening hint, help paragraph or message. Setting text 34 replaces the opening hint on touch and moves that check from text 2 to text 34. Review the exported page with touch enabled.

For keyboard-specific hints, use the bindings of the actual game. WASD or the arrow keys move. Space jumps, or dashes in a game without a jump, or attacks in a game with neither. Shift dashes. E or a click attacks. Esc pauses, R restarts and M mutes. These are the standard keys. A player can choose others under Controls, so prefer the name of the action in a hint.

### Replay keyboard input precisely

A plan contains the world axes **after** the host maps the controls. With a
fixed unrotated camera, pressing W+A together for 1.25 seconds gives
**{"ticks":150,"x":-71,"z":-71}**. A alone for the next 0.15 seconds gives
**{"ticks":18,"x":-100}**. The host normalizes a diagonal before rounding
it to integer hundredths. Supplying -100 on both axes can take a similar
route with a different state digest. For other camera angles see
[Controls and camera](../PLAY.md#controls-and-camera-the-same-in-both-players).
Pin the revision, seed and moments before comparing the exported game.

### Open a file from another program

Put it under `imports/` of the project, with the files that belong to it beside it, and name it:

```json
{"project":"summit","revision":"<revision>","asset":"project_file","file":"Oak Far 2.fbx","dry_run":true}
```

| File | What comes in |
| --- | --- |
| FBX 6 and newer, binary or text | Meshes, materials, pictures inside or beside it, skeleton, skin and clips. Units and axes are read from the file |
| COLLADA (DAE, ZAE) | Meshes, materials, pictures beside it, skeleton, skin and clips. Units and axes are read from the file |
| VRM 0 and 1 | A person with skeleton, skin, materials and rights. The joints get the usual names, so clips from Mixamo and recordings fit. Faces, swinging hair and the drawn look stay out |
| BVH | A recorded movement for a character. See below |
| 3MF | Meshes, colours and pictures of a print, in the unit of the file, with its rights |
| OBJ with MTL, STL, PLY | Meshes, materials and their maps, colours of points. They name no unit, so 1 unit counts as 1 m. `"how":{"up":"y"}` changes which axis points up (OBJ `y`, STL and PLY `z`) |
| GLB, glTF | As before, and also with TGA, DDS, EXR and other pictures |
| BLEND, USD | Open a single file with Linux, bubblewrap and Blender's offline glTF exporter. Pack textures in the source first |
| PNG, JPEG, WebP, TGA, PSD, HDR, EXR, DDS, KTX2, BMP, SVG | A texture and the other maps of the same material beside it, onto a model of the project. See below |
| ASE, ASEPRITE, a sheet with its JSON, or a plain sheet with `"how":{"frames":"8x4"}` | A sprite: a flat board whose frames move, with a clip for each tag. See below |
| TTF, OTF, WOFF, WOFF2 | The letters of the game: titles, buttons, display and messages, on desktop and in the browser. See below |
| WAV, MP3, OGG, FLAC, AIFF, M4A | A sound of the game, as `project_sound` adds it. Everything but WAV needs ffmpeg. `"how":{"use":"music"}` says what it is for. See below |
| TMX, TMJ (Tiled), LDtk | A level: tiles and objects become placements with the values that they have there. See below |
| CSV, TSV, JSON | A list of things to place, or of values to change. See below |
| PO, or a CSV with a column for each language | The second language of a level. See below |
| ZIP | Unpack BLEND or USD first. For other formats choose the model or maps. `"how":{"inside":"tree_b.fbx"}` names one of several |

To check the converter before importing, run `python3 -IB tools/intake.py --blender-check` from the kit. This opens an empty, offline Blender with file scripts disabled. It reports the version and any extra system library names it needed. The converter reads the import folder and reviewed system files in isolation. If a library is missing, repair the local installation or export GLB. Keep the original model and external media together. For BLEND and USD the saved source archive includes the primary file only. Preview with `dry_run` and supply its `source_hash` when applying. An import error leaves the previous asset in place.

- `opened` says what the file holds, `changed` what Parallax did, `left_out` what is missing and what helps. `origin` says where the file had the model, because a model stands on the middle of its foot.
- A new version of a model: `"replace_model":"Oak_Far_2"` finds the slot by name and keeps that name, whatever the new file is called. It also works with `project_glb` and `project_gltf`.
- Every model has a name of its own. A second `boulder` becomes `boulder_2`, and `changed` says so.
- A file that does not say how rough its surfaces are gets 0.8, and `left_out` names the materials. Blender writes no roughness that comes from nodes: export GLB, or put the roughness picture on afterwards.
- A picture without a map's name at its end, such as `Sign.png`, counts as colour. Without a model to go onto it becomes a flat board of 1 m height.
- A file with movements only, such as an FBX from Mixamo without skin, goes onto a character: name the character in `replace_model`, or use `project_animation` with `file`.
- A BVH recording also goes onto a character with `replace_model`. The clip gets the name of the file. Mixamo, Poser and DAZ names of joints are understood, and those of studios that write LeftElbow and LeftKnee. A BVH does not name its unit, so `changed` says how tall the figure was taken to be. At most 60 frames a second come in.
- The two skeletons may rest differently. Arms and legs that rest at another angle are evened out, and a joint that only the recording has hands its bend to the next one. `changed` says both. Look at the hands and feet of a figure with other proportions.
- `source_hash` from the preview pins every file that was read. The untouched files stay in `<model>.glb.source.zip`.
- `rights` is what the file says about its maker, or a text that belongs to it: `Oak-LICENSE.txt` beside `Oak.fbx`, a licence in the ZIP, or one in a folder of its own such as `imports/oak/`. `"how":{"rights":"Oak by Mira, CC BY 4.0"}` says it yourself. Nothing is guessed, and `left_out` tells when nobody says it.
- `cost` is about what the model takes on the graphics card once it is unpacked, with its triangles and the size of every picture. Four pictures of 2048 pixels take 89 MB, however small their files are.
- File, settings, rights and cost stay together in `parallax-import.json` inside `<model>.glb.source.zip`. Studio writes the same. `project_inspect` with `operation=models` lists them for the whole game, with `unclear_rights` for the slots to check before you share it.
- A new version of a file gets the settings of the last import again, such as `up`, unless you give `how`. `left_out` names movements and pictures that the new file does not bring.
- Pictures over 4096 pixels shrink to 4096. Readers run in a process of their own without network, for at most 150 seconds and 2 GiB.

**Textures.** Name one picture of a set and the model that wears it:

```json
{"project":"summit","revision":"<revision>","asset":"project_file","file":"Bark_BaseColor.png","replace_model":"Oak_Far_2","how":{"material":"Trunk","repeat":2}}
```

The other maps are found by their names: `BaseColor`, `Albedo`, `Diffuse`, `Normal`, `Roughness`, `Gloss`, `Metallic`, `AO`, `Emissive`, `Opacity`, `ORM`, `ARM`, `MaskMap` and their usual short forms. `opened.maps` says which file became what. Without `material` they go onto every material. A normal map with `DX` or `DirectX` in its name is turned to OpenGL, and `"normal":"directx"` does that for any other. A model without texture coordinates gets them from six sides, 1 m for one picture, and `repeat` makes the picture smaller. Without a model the picture becomes a flat board of 1 m height, for signs and paintings. One with holes is mirrored from behind. A changed picture with other proportions reshapes its board.

**Drawings.** An SVG is painted 1024 pixels wide or high, with shapes, lines, gradients, clips, groups, symbols and simple styles. `left_out` names what is not painted: letters (turn them into paths), blur and other filters, masks, patterns and pictures inside.

**Sprites.** Name the `.aseprite` file, or the JSON that Aseprite or TexturePacker writes beside a sheet. Layers, linked cels, tilemaps, blend modes and the time of each frame come in, and hidden layers stay out. Each tag becomes a clip, so tags called `idle`, `walk`, `run` and `jump` play by themselves. `project_animation` binds other names. A figure of a side view, with `camera` `side` and `control` `slide`, needs `"how":{"faces":"right"}`, or `left` if the drawing looks left. Then it is seen while it walks, and mirrored on the way back. Without `faces` a figure that walks across the picture turns its edge to the camera. A plain sheet needs its columns and rows:

```json
{"project":"summit","revision":"<revision>","asset":"project_file","file":"Coin.png","how":{"frames":"8x1","fps":12}}
```

Small drawings keep sharp pixels. A sprite takes 250 different frames. It does not turn to the camera by itself. After a change in Aseprite, import the file again with `replace_model`: places, rules and settings stay.

**Fonts.** `{"asset":"project_file","file":"Cinzel.ttf"}` gives every text of the game that font. `"how":{"use":"title"}` changes only titles, buttons and numbers, `"use":"text"` the rest, so a game can have two. Capitals keep their size, whatever the font. Characters that the font lacks come from the built-in one, and `left_out` names them. The licence notes in the font, and a file such as `OFL.txt` beside it, stay in `fonts/` and go into every export. `left_out` also says when a font forbids embedding. Take `font` out of `parallax.json` for the built-in one. A WOFF2 is unpacked with the system library `libbrotlidec`, which Linux desktops have. Without it, use the TTF or OTF of the same font.

**Maps.** Draw a level in Tiled or LDtk, save it in `imports/` with its tileset beside it, and say which word of the map stands for which model:

```json
{"project":"summit","revision":"<revision>","asset":"project_file","file":"Village.tmx","how":{"models":{"wall":"Block","tree":"Oak_Far_2"},"tile":2,"x":0,"z":-20},"dry_run":true}
```

- The word is the class of a tile or an object, or the name of an entity or an IntGrid value in LDtk. A word that a model has as its name needs no entry in `models`. `kinds` lists every word with its count and its model, and tiles without a model, such as painted grass, stay out.
- Properties of a tile, an object or its layer become fields of the component: `role`, `value`, `speed`, `motion`, `flags` (`solid,once`) and the others of the operation `component`. `height` is in metres, and `link` can name another object of the map.
- `tile` is the size of a tile in metres. The middle of the map goes to `x` and `z`, and down on the map is +Z. A clockwise turn in the map stays one.
- Hexagonal maps of Tiled come in with all six neighbours one tile apart, and isometric ones lie straight. Give a hexagonal map `"large_world":true`, or a large `tile`, because its places are no whole metres.
- Everything goes into a group with the name of the file. Import a new version of the same file, and only what changed there is moved, added or removed. The rest keeps its IDs, and so do the rules that name them.
- Things that act stand on whole metres. `"large_world":true` keeps exact places for scenery and takes more than a scene holds. In a game with several levels, `level` says which one.

**Sounds.** An MP3 loses exactly the silence that its encoder added, so a hit is on time and a loop has no gap, the same on the desktop and in the browser. An MP3 that does not say how much that is can start up to 0.05 s late, and `converted` tells you. OGG, FLAC, M4A and WAV keep their time. `rights` is what the tags of the file say about its maker, or a text beside it such as `Bell-LICENSE.txt`, or your own `"how":{"rights":"Bell by Mira, CC0"}`. The project keeps it in `<sound>.rights.json` beside the sound. Exports leave the tags out.

**Translations.** A PO file, or a table with a column for each language, fills the second language of a level. The title and pause screens switch between both.

```json
{"project":"summit","revision":"<revision>","asset":"project_file","file":"words.csv","how":{"language":"Indonesian"},"dry_run":true}
```

```
key,English,Indonesian
goal,Bring six gems,Bawa enam permata
message 8,Well done,Bagus
menu start,Start,Mulai
```

- An entry finds its place by the original text, word for word. That also goes for the words of the menus, such as Start. Or it names the place, in the first column or in the context of a PO entry: `goal`, `win`, `item a`, `menu quit`, or the number of a [text](../PLAY.md#5-text). A table that names places writes the original as well.
- A level holds one language beside the original. With more columns, `how.language` chooses. It also names the language of a PO file that does not say it. In a game with several levels, `level` says which one. The menus follow the first level.
- The players draw plain Latin letters. So accents go (é becomes e, in German ü becomes ue), and a translation in other letters stays out. `left_out` counts both.
- A translation that is too long, or lacks the `#` or the `[A>=1?..|..]` of its original, stays out and the original shows. `left_out` names it. Entries marked fuzzy wait until somebody has checked them.
- Import the file again after a change. Only what changed there changes here, and an empty entry leaves your own word alone. Rules, saves and replays stay the same.

**Tables.** The first line of a CSV names the columns, and JSON is a list of objects. `model`, `x`, `z`, `height`, `yaw`, `name` and the fields of a component add things. A row with the `id` or `name` of something that stands there, and without `model`, changes only what its cells say, so the balance of a whole game can live in one sheet:

```
name,value,speed
Red gem,25,
Guard,,40
```

FBX older than 6, 3MF lattices made of beams, and compressed DWA or PIZ pictures in EXR are refused with a sentence that says how to convert them.

### Import a glTF model from a project

A trusted writer can put `Jewel.gltf`, `Jewel.bin` and `Jewel.png` under the
project's `imports/`. Start with `project_create` using `template=game` or
inspect an existing project. The three files in this example come from one
export. Supply the SHA-256 of the JSON file as lowercase hex. Use the
`project_add_asset` tool with arguments of this form, substituting the hashes.

```json
{"project":"summit","revision":"<revision from project_inspect>","asset":"project_gltf","file":"Jewel.gltf","sha256":"<64 hex digits>","dry_run":true}
```

- Choose a descriptive file name. Studio shows `Jewel.gltf` as **Jewel**. New
  imports keep the file stem with a unique suffix. Use the returned slot and
  asset path. Existing references are unchanged.
- Omit `slot` to append. Set it to an existing scene model number from 0 to 23
  to replace it across levels. The same option works with `asset=project_glb`
  for a single binary GLB. Placed IDs, names, transforms and rules stay in the scene.
- Read `changed`, `files`, `added_slot` or `replaced_slot` and the changed asset
  binding. For glTF, repeat with `dry_run=false` and copy the returned
  `source_hash` into the request to require exactly the same original file set.
  The preview path is provisional. If a file changed, inspect and preview again.
  An unpinned call takes the sidecars it reads at import time.
- A successful write returns the new `revision`, a `snapshot` for
  `project_revert`, and for glTF the relative `original` ZIP path. Revert
  switches the binding back. Both model versions and their originals stay on disk.
  Check the appearance with `project_model_preview` or a `project_replay` frame.
- A write lands whole or not at all, also when a program is killed or the disk is full.
  `.mcp-change` in a project is a complete change on its way in. The next tool, or Studio,
  finishes it. Leave that folder alone unless a message asks you to move it.
- Use a simple ASCII filename starting with a letter or digit, up to 80 letters,
  digits, underscores and hyphens before the extension. Keep all referenced
  files under the same folder. See [Studio](../STUDIO.md#separate-gltf-files)
  for limits, dependencies and supported formats. No network URLs.

### Make effects in an empty library

`project_sound` with `action=make` renders a short hit directly in Blood. It needs no imports, external process beyond the local kit, audio device or account. On a game project, preview a batch with a fresh revision.

```json
{"project":"Market","revision":"REV","action":"make","dry_run":true,
 "sounds":[{"preset":"coin","name":"Payment","pitch":112,"ms":280,"seed":9},
           {"preset":"wood","name":"Counter","volume":45}]}
```

Choose wood, metal, coin, glass, splash, step, switch or thud. Set `pitch` in percent (60–160, default 100), `ms` (60–1,600, default 360) and `seed` for texture (1–65,535, default 1). Each result contains the recipe, ID, volume, peak, clipping count and waveform. A preview writes no project files. Apply by omitting `dry_run`, then call `project_listen` with the returned revision and sound ID. Keep the recipe to vary it later. Include that ID in a new `make` request to replace one effect. Check its users first. Use `project_revert` and the saved snapshot to recover a previous binding.

To play a sale sound at a stall, use a `play` rule with the stall's placement ID as `object` and the returned sound ID as `value`. Use `project_replay` with `audio` on that level to hear the mix. Players need only the finished mono WAV. A successful batch returns the same project sound format used by Studio and imports.

### Make footsteps change with the floor

In a fresh `template=game` project call `project_sound` with
`action:"make"` and `sounds:[{"id":1,"preset":"wood","ms":80},{"id":2,"preset":"splash","ms":90}]`.
With its new revision preview these operations in `project_replay` for
128 ticks with X at 100. Include `audio:{"from":0,"ticks":128}`.

```json
[
  {"op":"game","time_limit":300,"speed":60,"accel":100},
  {"op":"edit","id":5,"name":"Puddle","x":3,"z":8},
  {"op":"component","id":5,"role":"zone","motion":"still","lift":0},
  {"op":"rule","index":0,"event":"footstep","action":"play","object":1,"value":1},
  {"op":"rule","index":1,"event":"footstep","subject":5,"action":"play","object":1,"value":2}
]
```

The platform underfoot wins if bound, then the first bound zone, then
the default surface. To change only the left or right foot set `count`
to 1 or 2 on that surface. To keep both, use 0. Check the sound onset
in the returned audio events and replay that tick with `inspect` to see
`footstep` and the actions. Save via `project_patch` after preview. Retain
the snapshot for `project_revert`. A removed surface needs its rule
removed or retargeted in the same patch.

For a splash on impact even with no steps, add a similar rule with
`"event":"landing"`. In that rule `count` is the minimum impact speed in
tenths of a metre per second. Set 0 for any [landing](../PLAY.md#landing-impacts).
An ordinary stride, a landing and jumping off the pier are distinct events.

### Hear an imported sound

Call `project_inspect` on a game. Pick an `id` from `sounds` and use the
current `revision`. If the list is empty, an author can put a recording in
the project's `imports/` directory and call `project_sound` with
`action="add"` and `sounds=[{"file":"knock.wav","kind":"effect","id":7,"volume":50}]`.
Use the new revision after the import. For example, to check a door knock
around the 100 ms mark, pass these arguments to `project_listen` after
replacing `REV` with that revision.

```json
{"project":"Song","revision":"REV","id":7,"start_ms":75,"duration_ms":50}
```

Anyone with project read access, including workers, can listen. The tool
reads the saved sound by ID (1–64). It never takes a path. A stale revision
or a damaged file returns an error without audio. Inspect again after edits.
The server needs the SDK's `bin/sound` and no sound device.

- `start_ms` defaults to 0 and takes integers from 0 to 599999 before the end
  of the recording. `duration_ms` defaults to 2000 and takes 1 to 3000.
  Both boundaries round down to whole frames. Playback ends at the last
  available frame, without looping.
- The default `mode="player"` uses the isolated sound at its saved volume
  multiplied by the player's 0.35 gain. It keeps the imported channels and
  rate, before resampling, placement, pitch changes and mixing. For a muted
  effect try `mode="source"` to hear the imported PCM at full gain.
  To see when a rule triggers it, check `heard` in `project_replay`.
- The MCP result contains text and an `audio` block. Base64-decode the block's
  `data` to get `audio/wav`, 16-bit PCM, at most 576044 bytes. The text matches
  `structuredContent`, which identifies the project, revision, sound and
  mode. `start_frame` is zero-based. `frames`, `source_frames`, `rate` in Hz
  and `channels` describe the exact range. `sha256` covers the returned WAV
  and `source_sha256` covers the entire imported WAV.
- Clients without audio playback can inspect `peak_db` (null for digital
  silence), `loudness_db` (gated RMS), `silent`, `clipped` (sample count),
  `silence_start_ms` and `silence_end_ms`. These are measurements of the
  returned clip. A quiet margin uses the same −60 dB threshold as import.

### Compare desktop players

Use `project_replay` with `host=native` or `both` for desktop pictures. On Linux
the server prefers the Blood player when installed. The response names
the selected `native_player`. Request `"native_player":"blood"` or
`"native_player":"c"` to pin a comparison. Both take the same seed, plan and
moments. A missing pinned binary or failed draw reports an error. Omit this
option for browser-only views, phone captures and requests without pictures.

For example, after creating a grid game named `test`, replay the first second.

```json
{"project":"test","host":"both","native_player":"blood","plan":{"steps":[{"ticks":120,"z":-100}]},"moments":["0","60","120"]}
```

### Export through the Blood desktop player

A grid game ships the Blood player, the same one that draws `project_replay`.
Name `host=blood` or `host=c` to choose. The kit operator builds `bin/player` with `make bin/player`.
The exporter checks that the executable is the selected player and replays
the written game before publishing locally. Check `host`, `player` and
`checked` in the response. Games on islands, and a kit without `bin/player`,
use `host=c`. Omit `host` for a browser export. The [host comparison](../BLOOD.md) describes device coverage.

On a grid game, including a level with streamed scenery, add `"replay":{"steps":[{"ticks":120,"z":-100}],"status":"playing","min_score":0}` to either export to check that exact input before publishing. Substitute your own seed-1 recording. Supply at least one of `status` and `min_score`. Allow up to 512 steps per level, 7,200 ticks each and 72,000 ticks total. A failed check leaves previous builds untouched. Inspect `checked.gate`, `seed`, `ticks`, `score`, `status`, `health` and `digest` inside the returned check. The browser check executes the packaged Wasm in Node. Use `project_replay` or open the exported page for frame and device checks. For streamed scenery, use a browser folder or a native build. The check uses the same indexed squares as this revision. Omitting the plan in a streamed game checks a short walk. For multiple levels use `"replay":{"levels":[{"steps":[{"ticks":240,"z":-100}]},{"steps":[{"ticks":180,"x":100}]}],"status":"won"}` with the controls from your own `project_replay`. Check the sum of the scores. The exported game contains no solution. For custom Blood, run `project_code` with `action=build` first. The route must pass with that exact code.

### Give the player stock to spend

Use `project_create` with `template=game`. Read the project. For this small test, send the following operations to `project_replay` with the current revision, `plan={"steps":[{"ticks":10}]}`, `inspect={"from":1,"count":2}` and `include_image=false`. Clearing the starter rules here affects only the preview.

```json
[
  {"op":"rules_clear"},
  {"op":"text","index":37,"value":"Copper"},
  {"op":"text","index":38,"value":"Fuel"},
  {"op":"rule","index":0,"event":"start","action":"add_a","value":3},
  {"op":"rule","index":1,"event":"spend_a","count":2,"action":"add_b"},
  {"op":"rule","index":2,"event":"has_b","action":"score","value":5}
]
```

Give the player a different direction when their stock changes. After the trade above, use `project_patch` with `{"op":"text","index":1,"value":"[B>=1?Deliver the parcel|Find the trader]"}`. Use the same form for messages 6–31. One slot A–D, threshold 1–9999, one nonempty phrase on each side of `|`. Keep the complete goal within 60 printable ASCII characters and a message within 80. Avoid nested brackets and extra separators. Test with `project_replay`, `inspect.from` and `count` spanning the payment. Look for `guidance.goal` and `guidance.message` in each inspection row of the single-level recording. These are resolved authored lines. A gate notice or a menu may hide them. Use the old snapshot to restore the wording. Text alone leaves game saves and digests intact.

When a player reaches a trade without enough items, inspect `inventory_shortage` on the tick. It names the first waiting zone and rule by stable ID, the slot and label, how many are required, held and missing, and whether the transaction spends them. A global check, a completed trade and a zone the player has left do not produce a prompt.

At tick 1, `inspect.rows[0].inventory` is `[1,1,0,0]`. Inspect `changes.item_a` and `changes.item_b`. Each trade fires once. To sell at a stall, add a placement and set its component role to `zone`, then set the purchase rule's `subject` to its ID. The rule waits for both stock and contact. For a new placement in the same batch use its negative reference. A cost defaults to one, as does an addition. Earlier rows have priority. Slots A through D persist through saves and level cards. Labels at 37 through 40 have up to ten characters and apply to their level. Keep them consistent across the game. Use `inspect.card_after` on the whole route and check `checkpoint.entry.inventory` before committing an economy change with `project_patch`. [Rule details](../PLAY.md#stock-and-trades)

### Open a shop and a bag

An offer is a rule with the event `buy_a` to `buy_d`, `buy_once_a` to `buy_once_d`, `choose` or `choose_once`. The players draw the screen. Give a zone its offers with `subject`, or leave it at 0 for the bag. `count` is the price and `text` the message that names it. For a new game, with a placement 9 where the stall stands:

```json
[
  {"op":"component","id":9,"role":"zone","radius":25},
  {"op":"text","index":37,"value":"Coins"},
  {"op":"text","index":41,"value":"Fox stall"},
  {"op":"text","index":6,"value":"Potion: heals one heart"},
  {"op":"text","index":7,"value":"Old map: opens the north gate"},
  {"op":"text","index":8,"value":"Rest: skip to the evening"},
  {"op":"rule","index":0,"event":"collected","action":"add_a","value":2},
  {"op":"rule","index":1,"event":"buy_a","subject":9,"count":3,"text":6,"action":"heal","value":1},
  {"op":"rule","index":2,"event":"buy_once_a","subject":9,"count":5,"text":7,"action":"open","object":12},
  {"op":"rule","index":3,"event":"choose_once","text":8,"action":"phase","value":2}
]
```

One rule is one effect. For more, let the purchase set a phase, or add a good that `spend_` rules use up. Preview with `project_replay` and `inspect`. While the player can choose, a row has `offers` with `pick`, `rule_id`, `label`, `state` (`ready`, `short`, `taken`, `no_use`), `price` and `missing`. Take one with a step such as `{"ticks":1,"pick":1}`. A step takes its offer once, so put `{"ticks":1}` between two purchases of the same thing. The row of the purchase has a `buy` event with its rule. `project_playtest` shops on its own and reaches a gate that is for sale. Name the shop and the bag with texts 41 and 42. `project_sound` can replace the built-in sound as cue `buy`. [Rule details](../PLAY.md#offers-a-shop-and-a-bag)

### Translate the same screen

Add these `project_patch` operations to the example above. Use the revision from `project_inspect`. Set `dry_run` first and review the changed text IDs. For application send the same operations with that revision and a fresh `request_id`. Reuse that ID for an exact retry.

```json
[
  {"op":"text","index":49,"value":"English"},
  {"op":"text","index":49,"alternate":true,"value":"Indonesia"},
  {"op":"text","index":6,"alternate":true,"value":"Ramuan: isi satu hati"},
  {"op":"text","index":37,"alternate":true,"value":"Koin"},
  {"op":"text","index":41,"alternate":true,"value":"Kios rubah"},
  {"op":"text","index":43,"alternate":true,"value":"Tutup"},
  {"op":"text","index":47,"alternate":true,"value":"Kurang # lagi"}
]
```

`alternate:true` accepts original indexes 0–49. It writes the corresponding slot 50–99. It also accepts the even indexes from 100, the words of the menus, and writes the next slot: 100 is Start, and 100 with `alternate:true` is its translation in 101. Once slot 99 names the second language, `project_inspect` lists what is still English in `menu_words_left`, by slot and name. The whole list is in [Text](../PLAY.md#5-text). For example, 6 with `alternate:true` and 56 identify the same translation, so two edits to it can conflict. Leave an alternate empty to use the original. Players can switch on the title and pause screens, with or without any offers. See [the text limits](../PLAY.md) for details. A zone with only `choose` and `choose_once` offers shows a choice without currency. You can use this to branch a conversation or pick a route with `phase`.

### A complete example

These calls make a new game from the starter. Replace `REV` with the revision from the call before.

`project_create`

```json game
{"project": "Star_Dash", "template": "game"}
```

`project_model` makes a crystal in the next free slot, 6. The answer includes `place`, the height and scale that show it at the size you authored.

```json game
{"project": "Star_Dash", "revision": "REV", "models": [
  {"name": "Crystal", "parts": [
    {"shape": "cone", "size": [0.8, 1.2, 0.8], "at": [0, 0.8, 0], "segments": 6, "smooth": false, "color": "#7be0ff", "roughness": 0.2},
    {"shape": "cylinder", "size": [1, 0.2, 1], "color": "#39424e"}
  ]}
]}
```

`project_patch` places it, makes it an optional pickup, sets a time limit of 90 seconds (the unit is 0.1 s) and adds two rules: collecting it shows a message and slows the drone, which has ID 5 in the starter. In one batch, `-1` is the first placement you add, `-2` the second.

```json game
{"project": "Star_Dash", "revision": "REV", "operations": [
  {"op": "add", "slot": 6, "x": 5, "z": -6, "height": 2, "yaw": 0, "name": "Big Crystal"},
  {"op": "component", "id": -1, "role": "pickup", "motion": "spin", "value": 50, "flags": ["optional"], "scale": 70},
  {"op": "game", "time_limit": 900},
  {"op": "text", "index": 0, "value": "Crystal Run"},
  {"op": "text", "index": 6, "value": "Crystal power! The drone slows down"},
  {"op": "rule", "index": 0, "event": "collected", "subject": -1, "action": "say", "text": 6},
  {"op": "rule", "index": 1, "event": "collected", "subject": -1, "action": "speed", "object": 5, "value": 10}
], "include_image": true}
```

`project_check`, then `project_playtest`

```json game
{"project": "Star_Dash"}
```

```json game
{"project": "Star_Dash", "styles": ["expert", "reckless", "idle"], "seeds": 2}
```

`project_replay` shows the run as a contact sheet.

```json game
{"project": "Star_Dash", "pilot": "expert", "moments": ["title", "240", "end"], "host": "both"}
```

`project_export` once for each target. The `player` path in the answer is relative to the library.

```json game
{"project": "Star_Dash", "revision": "REV"}
```

```json game
{"project": "Star_Dash", "revision": "REV", "target": "browser", "format": "html"}
```

### Good to know

* **Units.** Placements are in metres, yaw in degrees. Each gameplay field states its own unit in `tools/list`, such as 0.1 m/s for speed. +X is right, -Z is north and away from the camera. Models face +Z.
* **Plans use world axes.** A plan for `project_replay` is a list of held inputs at 120 ticks per second. `"z": -100` always runs north, whatever the camera does. It is not a stick direction.
* **Size.** The importer makes every model one metre tall. The placement `height` and the component `scale` give the real size. Use the `place` values that model tools return.
* **Large models in the browser.** A browser export takes 48 MiB of models. When a game has more, the export writes their pictures again as JPEG, and as PNG with exact transparency where a picture has holes. If that is not enough, it halves pictures step by step, first where it shows least. `fitted` in the answer lists the size before and after and every smaller picture. The project and the desktop export keep the original models, and both play the same game. For a faster start ask for less, such as `"model_mb": 32`. Shapes never change, so an export that still does not fit names its largest models.
* **Check dangerous terrain.** Expert and careful pilots try to avoid authored zones and platforms where a footstep or landing harms the player directly or adds to a harmful global inventory counter. Reckless ignores that planning cost. Compare several seeds and inspect the actual rule firings. A pilot can miss a winning route.
* **Read a playtest.** Only `plays_itself` and `stand_and_attack` set the saved playtest flag `asks_nothing`. Rerun older tests to refresh that flag. `unused` names doors, keys, switches and lifts that no winning run needed, so there is a way around them. An `expert` that never wins means the game is too hard or cannot be finished. A `reckless` run that is never hurt means it is too easy. Seeds are not always independent. `"runs": 6, "different": 1` is one result and not six, and `win_rate` counts only runs that differ. `trouble` and `unreachable` identify placements by name and ID.
* **Listen in context.** Add `"audio":{"from":100,"ticks":120,"cue":"hit"}` to a single data-only grid `project_replay`. Omit cue for the final mix with music and ambience. Returns a native stereo WAV, the level of each part and how often a voice is covered. The audio window starts at tick 0 by default and lasts 1 to 360 ticks (default 120). Use `include_image:true` for frames alongside the WAV. Even with `host:"both"`, the mix is native. [Audio report and silence diagnostics](../PLAY_AUDIO.md).
* **Leave a moment in Studio.** On a trusted connection, inspect the saved game. Replay with `include_plan:true` and `include_image:false`. Send `project_show` the same `project`, `revision`, `seed`, `plan`, final `digest` and the exact `tick` from 0 through the last played tick. For a fresh single-level game a minimal call is `{"project":"garden","revision":"REV","plan":{"steps":[{"ticks":60,"z":-100}]},"tick":15}` with the inspected revision substituted. The seed defaults to 1. The optional digest must match. Read `frame` for the tick digest, `subject` for the stable ID when available, and `token` for this invitation. A paused moment requires a saved single-level data-only grid. For a sequence of grids, omit tick and use the level recording below. An operation preview cannot be offered. Save first and replay.
* **Replace deliberately.** Each project has one local slot. To supersede it include `replace` set to the current `project_inspect.agent_review.token`, even after dismissal. A repeat of the same request returns `repeated:true` without reposting. If another writer arrived first, `invitation_changed` returns the current token. Inspect again before choosing a replacement. The invitation contains inputs and tick details, never a screenshot. Studio with [Follow](../STUDIO.md#review-a-moment-from-an-agent) can read it now or on a later launch. The tool leaves the authoring revision, selection, game saves and exports alone. Workers in proposal-only mode cannot post.
* **Explain a moment.** Add `"inspect":{"from":216,"count":3}` to a `project_replay` call on a single level, including a streamed world with an explicit plan. With [approved game code](../INSPECT.md#inspect-custom-blood-code), check `game_bytes` and `game_change` for changes to the project's packed state. Omit `moments` for the frame at tick 216 or set `include_image:false` for a headless check. Follow `inspect.next_tick` for more rows. For a blocked route use `inspect.first_gate.tick` as the next `from`. The row’s `trail` names the door, missing keys and switches, direct rules and requested cues. See [Find a blocked route](../INSPECT.md#find-a-blocked-route). Each page has one to eight successive states, beginning at tick zero by default. Read the player, remaining objectives, contacts, actions and cue IDs on that tick. For a second input sequence, put `"compare":{"steps":[{"ticks":320,"z":-100}]}` inside `inspect`. The comparison starts at zero on the same revision and seed. It can report different controls before any game state changes. With `host=both` read `inspect.comparison.browser` for the first differing field, `matches_native` and the last tick checked. `limited:true` means the browser covered only 4,096 ticks. [Compare both players](../INSPECT.md#compare-the-same-two-recordings-in-both-players). [Inspection guide](../INSPECT.md) covers truncation and the command-line save comparison.
* **Drive a recording with a stick.** Set `stick:true` and `include_plan:true` in `project_replay` with a pilot or plan. Raw recordings accept independent world X and Z percentages, even outside the unit circle. Devices normalize the pair before rounding. Opt in to produce stable world-aligned percentages after dead zones and before any camera rotation. Read `stick.changed_steps` and `stick.first_changes` for the first adjustment per affected level. Level and tick start at one, step at zero. The returned plan, score, digest and expectations use the new controls. Pilot diagnostics describe the original attempt. Keep the original recording to compare with `inspect.compare`. Confirm the converted route still wins.
* **Continue across a level card.** This also checks scripts in an approved build and worlds with `keep`. Read `inspect.checkpoint.format` for the save version. For streamed levels supply `plan.levels` directly, one steps array per level. For a grid-only game with at least two levels, use `project_replay` with the current revision, `"pilot":"expert","include_plan":true`. If the first level was won, pass its returned whole `plan` (an ordered `levels` array of objects containing `steps`) and seed back with `"host":"both","inspect":{"card_after":1}`. Omit the pilot and any level filter. See [what a checkpoint proves](../INSPECT.md#continue-at-a-level-card).
* **Test Continue.** On one level, including [streamed scenery](../WORLD.md#edit-a-route-in-place), try `"plan":{"steps":[{"ticks":240,"z":-70}]},"inspect":{"resume_at":120},"include_image":false` with your saved revision. Pick a positive tick before the run ends. Omit `compare`. The first row defaults to the saved tick. A fresh headless process restores a temporary save and compares every subsequent tick through the end, reporting `inspect.comparison.same_state` or the first differing tick and field. No player save is opened. `inspect.checkpoint` reports byte count and SHA-256. With `host:"both"` or `"browser"`, Chrome also checks a new WebAssembly instance even without frames. Check its `browser.same_bytes` against the native save, `same_state` at restoration and the end, and `same_restart` against the seeded start. This checks the codecs and game rules. Test actual quit and storage separately.
* **Find the damaging tick.** Run `project_replay` with `include_image:false`. Each level's `impacts` contains up to eight hit events in order (first seven and latest), with `impacts_more` if any are omitted. Each entry gives the 120 Hz `tick`, a ready-to-use `moment`, the player's `at` position in metres, `died` for a life lost and `cue`. An explicit `sound` gives the cue override ID, with 0 for silence. The cue describes the event even in a headless run.
* **Identify what to change.** `id` names the responsible placement, with `name` and `role` when known. `contact_id` identifies a distinct moving copy or projectile. A `rule` hit gives its index, event, subject and count. Shared rules report `cause`, `damage`, `health_before` and `health_after` at each hit. Custom code and older runtimes may omit these details. A near miss gives no impact. Expiry gives a `time_limit` hit with zero damage. A lost game reports `loss_reason` as `damage`, `time` or `scripted`.
* **See the hit.** For a hit at tick 124, repeat the same plan, seed and revision with `"moments":["123","124","125"],"host":"both"`. In a whole-game replay, use the level prefix from `moment`, such as `"2-124"`. Try a proposed correction with `operations` and repeat the same inputs to compare without saving.
* **Characters.** `project_character` takes a short description, such as `{"kind": "humanoid", "name": "Bram", "mood": "fierce", "accessories": ["sword"]}`. Kinds are humanoid, quadruped, bird and blob. The same description always gives the same file. A character takes about a second to make and 0.3 to 1.5 MB, so use one model for several placements and give them different tints. A browser game can hold 48 MiB of models. `project_export` returns `model_bytes` and the largest models.
* **A playtest belongs to one state of the game.** `project_inspect`, `project_check` and every change return the last result as `playtest`. `out_of_date` turns true after any change to the scene, a setting or a model. A model of another size can make a jump or a gap impossible, so test again.
* **When a run cannot go on,** `blocked` gives the reason for each placement, such as a jump that is too far with its distances, a closed door or the walls around it. `hardest_jump` and `last_hits` explain a lost run. `unreachable` means that this test player found no way, not that there is none. A `careful` run can time out on crate puzzles and hard elevators.
* **What a picture shows.** `project_preview`, and any change with `include_image`, shows a game at its first moment. `project_preview` with `shot=plan` shows the whole level from above, in the game's own ground and light. `shot=hero`, `wide` or `vista` and `focus_id` show the editor's daylight and grid instead, which is good for a layout but is not how the game looks. The result says which one it is in `view`. `project_replay` shows later moments. Several models in one `project_model_preview` get one labelled cell each. `project_character` with `dry_run` and `include_image` draws a character without saving it.
* **Games save by themselves,** at each checkpoint and when the player leaves, and the title then offers Continue. Both players also keep the best score, the number of wins and the fastest time. A placement with the role `checkpoint` is also where the player returns after a fall or, with `lives` above 1, after losing a life. `project_check` mentions a long level that has none
* **Several levels.** `project_level` makes a game of up to 12 levels: `add`, `copy`, `rename`, `move` and `remove`. Then `level` opens one in `project_patch`, `project_inspect`, `project_preview` and the other tools. A change without `level` is refused when there are several, so nobody edits the wrong one by accident. `project_check` and `project_playtest` cover the whole game in order, or one level by itself with `level`. `project_replay` with `pilot` shows the whole game, with moments such as `2-600` or `1-card` for the card between two levels. `project_export` always contains all levels. A removed level keeps its file, and `add` with `scene` brings it back. The revision covers every level.
  To try Studio’s blank layout, call `project_level` with `{"project":"Camp","revision":"…","action":"add","name":"Pass","level":1,"layout":"starter","dry_run":true,"request_id":"camp-pass-01"}`. The default `player` layout brings the player and equipment from level 1. `starter` adds a goal and support. Set `level` to choose another source and `to` to insert at a particular place. `draft` lists the IDs kept, omitted and created, with `cleared` giving each owner's `id`, `field` and previous target `was`. The source stays unchanged. Use `copy` to keep the entire level. To bring back an existing file supply `scene` without `layout` or `level`.
  Review the result, omit `dry_run` to save, then use `project_check` on the new level for missing goals or ways to lose. Keep the optional `request_id` (8 to 64 letters, digits, underscores or hyphens) for all retries of the exact save, including its original revision. Use a fresh ID for a new change. If another author saved since, inspect the current revision before editing further.
  To undo, call `project_revert` with the returned `snapshot` and the latest `revision`, first with `dry_run:true` to inspect `levels`. Save the returned undo snapshot for redo. New level records restore just the names, order and scene paths. Scene edits and other project settings survive. The active list must still match the edit being undone. If it changed, review it and undo the newer list change first. A copied world is independent. Restoring an existing level reuses its current world.
* **Sound files.** Put WAV, MP3 or OGG files into the project's `imports` folder. `project_sound` with `add` turns each into 16-bit WAV, gives it an ID and measures its length, loudness, silence and clipping. [Listen to the result](#hear-an-imported-sound) before assigning it. MP3 and OGG need ffmpeg on this computer, and the untouched original stays beside the WAV. An effect has at most 30 s, a voice 120 s, music 600 s, and all together 256 MiB. `cues` puts a sound in place of a built-in one such as `collect` or `jump`. Exports contain only sounds that the game can play.
* **Losing.** At 0 health the player loses a life and, while one is left, returns to the last checkpoint with full health. With `lives` at 1 the game is lost at once. A fall costs 1 health and also leads back to the checkpoint. What was collected, opened or defeated stays so.
* **Change one rule safely.** Read `game.rules` with `project_inspect`. Each row has an execution `index` and a stable scene-local `rule_id`. In the example above, try `{"op":"rule","index":1,"rule_id":2,"value":20,"to":0}` in `project_patch` with `dry_run:true` and your inspected revision. This changes the speed and moves the rule to the front if R2 is still at index 1. Leave out `to` to keep the order. Verify the preview, apply the same operations without `dry_run`, then open the returned snapshot in `project_history`. Each rule row gives its ID, changed `field`, numeric scene values `from` and `to`, readable detail and `related` placement IDs. For `added` or `removed`, the values are indexes with −1 for absence. The placement filter matches either side of a change. The optional ID guard also works with `rule_remove`. A new rule uses the current count as index with no guard. Keep a backup for [older kits](../PLAY.md#6-scene-format-v6).
* **All rules at once.** `rules_clear` removes every rule. New ones in the same batch start again at index 0 with fresh IDs. Undo retains the ID counter so an abandoned rule cannot become another rule by accident.
* **A scene holds 128 placements and 24 models.** `counts` in every change and in `project_check` says how many are left. Merge scenery that never moves into fewer, larger models
* **Own rules in code.** What rules and components cannot say, a game can do in Blood: files in the folder `game/` of its project, compiled into the desktop checks and the page. `project_code` reads, writes, checks, builds and restores them. A mistake comes back with its file and line, and `project_replay` names the line and the tick when the code stops a game. After `action=build`, replay, playtest and export run the code. They refuse while the code differs from the last build. The compiler gives the code no files, no network and no other programs. Still, ask the person before you build code that you did not write. It needs Blood and clang on this computer, and `lld` for the page. The same `Game` carries over through up to 12 levels. On retry the player gets the value from the previous win. Use `plan.levels` to check the full run. Before editing a packed type, read `save_format` with `action=read`. The same object is under `project_inspect.code`. It gives `version` (default 0), `layout`, an optional `previous_layout` for older version 0 saves and `migrate` (whether the project declares a conversion). Record the identifiers and use [SAVE_VERSION and migrate](../GAMECODE.md#keeping-earlier-saves-after-a-change) to convert older saves of the same playable levels. [GAMECODE.md](../GAMECODE.md) is the guide.
* **Large worlds.** A scene that is not a game grows by itself, and a game when `project_patch` gets `large_world=true`. The 129th placement moves everything that only stands there into a large world beside the scene, in squares of 128 m, up to 8 by 8 km and 524,288 things. The same goes for a place beyond 1850 m or with decimals, and for `y`, `pitch`, `roll`, `solid`, `shadow`, `hidden` and models from slot 24 to 511. IDs stay, `project_patch` finds a thing wherever it stands, and up to 512 operations fit in one call. `project_query` with `x`, `z` and `radius` lists what is near, and `project_revert` takes scene and world back together. Export with `target=browser` and `format=folder`. A game moves into a large world only with `large_world=true` in `project_patch`, because browser exports then require a folder and own code does not run there. `project_playtest` and pilots play such games too. Things that act stand in the scene, or in the squares with `acts` as copies of a template that wake near the player. The format is in [WORLD.md](../WORLD.md).
* **Water, loose things, crowds and scenes.** Eight optional systems are operations of `project_patch`, and any of them can be in one game. `water` gives a zone a basin with a level, and sources, drains, pipes, gates and floating things for it. `bodies` makes a placement fall, tip, roll and float, and `joints` ties such things with hinges, ropes and springs. `crowd` fills a place with up to 512 people who walk around walls and each other, and `routine` gives them a timetable by the phase of the game. `streaming` lets things in a large world act near the player. `acting` lets characters play a scene: they pick up, hand over and put down things, speak, fall and get up. Characters with legs already step, lean and look around by themselves, and `figure` tunes that. Ask `project_inspect` with `operation=water` or another name for the fields, and read [SYSTEMS.md](../SYSTEMS.md) for examples and limits. `ground` there puts the creator's own pictures on grass, woods, paths and steep land.
* **Imported models.** `project_add_asset` takes a GLB from the project's import folder, as Blender, Tripo, Meshy or Mixamo tools write it. WebP pictures, Meshopt and Draco compression, small whole numbers, shape keys and moved texture coordinates are rewritten in the copy for the game, and `changed` says what was done or left out. The file in `imports` stays as it is. Draco needs Blender on this computer, WebP needs Blender or the Python package Pillow. `project_model_preview` with `slots` lists the clips, and `project_animation` chooses the clip for each state.
* **Rain.** Preview a wet surface and moving rain with `{"op":"game","rain":40}` in `project_replay.operations` for a grid game. Use a whole percentage from 0 (Off) to 100. Compare identical seeds and moments. Reduced motion retains wetness. Save with `project_patch`, then use the returned snapshot to revert.
* **Clear an area of a large world.** `{"op":"clear","x":300,"z":0,"radius":40}` in `project_patch.operations` takes away all scenery of the squares within 40 m that stood there before the call. Add `slot` for one model or `group` for one group with everything inside it, such as `Wood` with `Wood/Oak`. The scene itself stays. One `project_revert` brings everything back.
* **Shape the land.** `{"op":"land","do":"noise","x":0,"z":0,"radius":400,"height":8,"seed":3}` in `project_patch.operations` gives a large world hills. `raise`, `lower`, `level`, `smooth`, `noise`, `picture` and `clear` work in a circle, `slope` and `carve` along `points`. Everything keeps its height above the ground and moves along. Then put houses on `level` places, ways on `slope` and brooks in a way that is level from side to side, and read the warnings of `project_check`. `project_query` tells the height at a place. See "Land with a shape" in [WORLD.md](../WORLD.md).
* **Let trees stand in a slope.** `{"op":"settle","x":0,"z":0,"radius":400}` sinks every upright thing of the large world in that circle until its whole foot is in the ground, by at most a fifth of its height. `slot` or `group` narrow it. Call it after shaping the land or adding things, and again when you change either. Leaning and hung up things stay.
* **Paint paths and woods.** `{"op":"paint","kind":"path","points":[[-40,12],[-5,3],[30,20]],"width":2.5}` in `project_patch.operations` draws bare earth along a smooth curve on the ground of a large world. `forest` gives a floor of needles, `grass` takes both away. One point is a round spot. Meadows keep off a path by themselves. It is only drawn. `project_inspect` shows what the picture covers. See "Paths and woods" in [WORLD.md](../WORLD.md).
* **Grow a meadow.** `{"op":"meadow","name":"Grass","slots":[13],"density":2,"height":[0.3,0.6]}` in `project_patch.operations` covers the land around the camera with small copies of a model, thousands instead of the 512 things of a square. Several `slots` grow mixed. `density` is in plants per square metre up to 4, `reach` (10–120 m) says how far they stand, thinning out towards the end. `clump` 0 spreads them evenly, 100 leaves only patches. `keep_off` lists `road`, `water` and `woods` from the ground picture, at first the first two. `area` `[x,z,radius]` limits a meadow, and up to 16 circles `[x,z,radius]` or boxes `[x,z,half width,half length]` in `clear` stay bare. A new meadow starts with the water of the scene in it. After digging a stream later, remove the meadow and add it again, or its plants hang over the bed. Another `seed` gives another meadow, `wind:false` suits stones. Plants never stand inside solid things. They only decorate: no ID, no collision, no shadow, no effect on the rules or a replay. The same name changes a meadow, `{"op":"meadow_remove","name":"Grass"}` takes it away, and `project_revert` undoes both. Up to 8 meadows are in one world. A game needs `large_world:true` with the first one. Use light models of a few hundred triangles.
* **Pictures in any size.** `project_replay` takes `size`, such as `1920x1080`, with 1 to 4 named moments. One moment alone comes in full size, several at half of it on one sheet. `quality` is `low`, `balanced` or `high` for the desktop player.
* **Clear a streamed obstruction during play.** In a game with a large world, run `project_query` with `x`, `z` and `radius` in metres. A streamed result carries its `id` and `square`. If the next rule index is 3, try `{"op":"rule","index":3,"event":"time","count":10,"action":"remove_scenery","object":1000007,"square":[0,0]}` with those actual values under `project_patch.operations` and `dry_run:true`. That example removes the obstruction at one second. The next step sees clear space. Use a pickup, switch or spend event for a player choice. A negative object ID names an earlier addition in the same batch. Use `large_world:true` to start a world. A streamed target cannot have a scene component. Use `square` instead of a numeric `value`. Both coordinates run from −32 to 31. If an edit moves the target to another square or removes it, update or delete its rule in the same batch.
  Replay a recorded plan and inspect `removed_scenery` on later ticks. Each entry has `rule`, `rule_id`, `object_id` and `square`. Duplicate firings count once, in rule order. Continue keeps the removal in the same level. Restart starts from authored scenery. The rule does not alter the project files. To remove the original placement for everyone, use a reversible project edit instead.
* **Particle burst.** Inspect the game and append at its rule count. For example, if there are four rules and placement 12 exists, use `{"op":"rule","index":4,"event":"health","count":2,"action":"particle_burst","object":12,"value":"sparks_small"}`. This fires once when the player has two or fewer hearts, regardless of which object caused the damage. Set object to 0 for the player. Choose `sparks`, `dust` or `water_splash`, with optional `_small` or `_large`. Preview the operations on `project_replay` with the revision, plan and `inspect:{"from":91,"count":2}` for a trigger at 91. The optional `particle_bursts` field returns active layers with stable `rule_id`, zero-based `rule` index, emission tick, placement ID, preset and fixed X/Y/Z coordinates in metres. Added and dropped counts cover that tick only. Apply via `project_patch` and keep its snapshot for `project_revert`. Studio offers the same controls under Game → Rules → Particle burst.
* **Effects of your own.** Describe one with `{"op":"effects","index":0,"effect":1,"material":"glow","colour":"#59c8ff","count":18,"trail":2}` and start it with `"action":"particle_burst","value":"effect_1"` in the same batch. The events `blocked`, `struck` and `missed` with subject 0 tell a shield hit, a hit and a miss apart, and object 0 puts the effect at the place of the blow. `inspect` on `project_replay` returns `effects` with the active ones, their `rule_id`, `blow`, place and `seed`, and `added`, `particles`, `budget`, `dropped`, `asked_in_all`, `dropped_in_all` and `cleared`. See [the columns](../SYSTEMS.md#effects).
* **Water feedback.** In `project_inspect` read the revision and game settings. For an existing game on the flat grid, preview `{"op":"game","ground_style":"water","ground_hurts":false,"wake_strength":"Ripples","impact_spray":165}` inside `project_patch.operations` with `dry_run:true`. Alternatively pass the same revision and operations to `project_replay` with a movement plan and `host:"both"`. Use an impact's returned moment to see damage. Apply with the inspected revision, keep the snapshot for `project_revert`, then inspect and replay. Each control takes `"Natural"` (hull scale), `"Off"` or a whole percentage from 0 to 200. Zero switches off. Only wake strength takes `"Ripples"`. This replaces the path effect with a bounded, moving height field. Compare a sharp turn and a stop against Natural. Studio offers **Simulate ripples** under Game → World → Water. These controls affect only motion feedback on safe grid water. They do not add physical drag or change damage.
* **Weather over time**. Add `"weather_transition":{"start":120,"duration":240,"light":2,"rain":75,"fog":45,"dark":35,"cover":8}` to `project_replay` with images or `project_export` for either target. Use one data-driven grid level. This fades toward a rainy night from second 1 to second 3. All seven fields are integers. Start at tick 0–1,000,000 and fade over 1–120,000 ticks at 120 Hz. Light 0–3 selects day, dusk, night or indoors. Rain, fog and darkness are percentages, cover is in tenths. Inspect `frames[].weather_transition` at moments `["0","120","240","360"]` for status (`before`, `active`, `complete`), tick, eased share (0–1000) and current rain. Seeking or restoring a save samples the same curve. Omit the option to preserve the original light. The option affects pictures only and leaves the project unchanged. [Override or disable it at launch](../browser/play/README.md) using `?weather_transition=off` or `--weather-transition off`.
* **Light that follows the story.** Rules can fade the whole picture to dawn, day, dusk, night, storm or danger red, restore the light of the level, and flash lightning with thunder 0.2 seconds later: `{"op":"rule","index":3,"event":"time","count":600,"action":"light_night","value":300}`. `value` is the fade in tenths of a second. See [the table in PLAY.md](../PLAY.md#light-that-follows-the-story). Replay pictures return `frames[].story_light` with `from`, `to`, `share` and `flash`. Some players ask their system for reduced motion, and lightning is then a soft swell. Add `"reduced_motion":true` to `project_replay` with images to see their view on both hosts. The game itself runs the same, so the digest does not change. For the thunder use `audio` with `"cue":"thunder"`.
* **Local shadows**. On one data-driven grid level, use `project_patch` with `{"op":"lamp","id":1,"cone":72,"reach":100,"height":180,"tilt":36}` on a visible placement such as the starter player. Confirm its ID in `game.lamps`. Add `"shadow_lamp":1` to a replay with pictures or a desktop or browser export. The ID must be 1–2147483646 and cannot be a template, zone or shot. See [the lamp contract](../browser/play/README.md) for quality and fallback. Each requested replay picture returns the ID, status, map size, draw count, nominal depth bytes and a short reason when unavailable. The final motion frame reports its own lamp. Export reports the requested ID. Omit the option for the previous look, or append `?shadow_lamp=0` to an exported page for comparison. Desktop builds keep the selection in `bin/shadow-lamp.px` with the other inventoried files. Pass `--shadow-lamp 0` to disable it. The choice changes rendering only. It leaves the editable scene unchanged.
* **Lamps and dark nights.** The operation `lamp` lets any object shine: `{"op": "lamp", "id": -1, "colour": "#ff9040", "reach": 70, "flicker": 40}` makes a fire of the placement that was just added. `cone` turns it into a beam. It moves, turns and hides with its object, so a rule with `hide` puts it out. Up to 16 shine at once. One beam can cast shadows when selected for a replay or export. The game setting `dark` takes the light of sun and sky away: with `light` night and `dark` 80 to 100 only lamps show the way. A model from Blender brings its brightest point or spot light along. `lamp_remove` takes a light away.
* **Movements from other files.** Many programs write one file for each movement. `project_animation` with `file` and `sha256` adds the clips of a second GLB to a character. Joints are found by name, so both need the same skeleton. Size and resting turns may differ. An only clip without a name of its own is called like its file, so `Walking.glb` becomes the walk.
* **Models from pictures.** `project_generate` makes a textured model with a generator that is installed on your machine. It answers at once and never holds up other calls. [Local 3D props](LOCAL.md#let-a-coding-agent-make-models) explains it, and how to add your own generator
* **Unused models.** Every model slot is part of an export. `project_model_remove` takes out one that no placement uses. Slots have no gaps, so the last model moves into its place, and `moved` tells you the new number. `undo` lists the snapshots for `project_revert` in the right order.
* **Workers.** A proposal-only client can check, play, replay and preview with private `operations`, then send them with `project_propose`. It cannot add models or export. Ask an author for those. Browser frames of a game need no `PARALLAX_WEB_PREVIEW`, because the page runs only SDK code and reads the project as data. Projects with their own compiled rules still need it.
* **What export proves.** The answer has `checked`: the file count, the replayed ticks and the matching digest. It carries a `warning` when no playtester style could win. It does not judge whether the game is fun, or your rights to imported models.
* **Older SDK builds.** Game tools need `bin/play`. Without it they return the reason and the build command, and every other tool still works. Browser frames need Node.js, Chrome and Playwright, see [the browser setup](#inspect-browser-gameplay).
* **Your own Blood rules** remain available through the [trusted build workflow](../GAMEPLAY.md). The tools above never compile or run project source.

## Inspect, transfer and constrain motion

A project client can inspect a skinned GLB without starting Studio or a GPU. Use
`project_add_asset` with `asset:"project_glb"` and a verified import as above.
Keep the returned `added_slot` or `replaced_slot`. The example uses slots 0
and 1, two different characters. The numbers below are examples from the
[articulated test rigs](../ANIMATION.md). Use the IDs returned for your files.

1. Call `project_model_preview` with `{"project":"Cast","slots":[1],"rig":{"source_slot":0}}`.
   One saved target slot with `rig:{}` gives the rest pose. Add `clip` and an
   optional `tick` inside `rig` to sample at 120 Hz. Positions, lengths and
   skinned bounds are in glTF scene metres, Y up, before placement. The image
   draws front and side skeletons at a fixed rest-pose scale and origin.
   Open squares and dotted links mark roots. Check the diagram's outside_ids
   for points beyond the frame. The report includes parent IDs, weights by vertex count,
   scale, mirrored axes, duplicate names and clip durations for the sampled
   clip. Set rig.node to one active node ID to include its column-major
   world matrix and palette entries for a socket calculation. The Blood
   CLI prints every matrix. For an animated pose, `rig.channels` describes up
   to 64 transform tracks with node, path, interpolation and key count.
   Pass `next_channel_offset` as `rig.channel_offset` when present. Use node
   IDs for edits. A channel ID indexes the source clip, not the skeleton.
2. With `source_slot` the response also includes suggested `mapping.pairs`.
   Resolve ambiguous names, missing nodes and rest-pose differences. Check the
   source clip. A joint ID belongs to one model revision. Never copy a source
   ID straight into a target plan. You can inspect both rigs as a worker.
   Applying motion requires a trusted author.
3. Send `project_animation` with the latest project revision, target `slot`,
   `dry_run:true`, `pose_tick:120` and **one** of the plans below. For a
   transfer, use the complete reviewed pair list. This abbreviated example
   shows how to include translation on a hip. The target receives a new
   clip bound to the selected game state.

```json
{"retarget":{"schema":1,"source_slot":0,"clip":1,"state":"attack","name":"Step transfer",
 "pairs":[{"source":2,"target":9,"translation_scale":0.9},{"source":3,"target":10}]}}
```

4. Check mapped tracks, ignored tracks, binding, shape and returned pose.
   Omit `dry_run` to apply, then retain the new revision and snapshot.
   For a foot or wrist hold, use the **target** clip and target node IDs.
   The pole is a point toward which the middle joint should bend.

```json
{"pin":{"schema":1,"clip":1,"contacts":[{"chain":[13,15,17],"target":[0.108,0.273,0.354],
 "pole":[0.19,0.8,1.5],"start":64,"end":176,"blend":36}]}}
```

5. For a moving grip add a contact's `follow` node ID. The solver transports
   the target from the hold's first sample with that independent rigid node.
   Keep the pole in scene space. Optional `bend_deg:[14,146]` limits the full
   hold's middle joint. Zero is straight. Use an ordered interval in 0–180
   with minimum below 180. A constrained joint may miss its target.
6. To layer rotations from another clip on this same skeleton, inspect
   both clips first. Give `layer` instead of `pin` or `retarget`. This
   example waves without moving the feet or the hand holding the rail.
   The numbers belong to the two-clip survey rig in `tests/layer`.

```json
{"layer":{"schema":1,"base":1,"clip":2,"state":"attack","name":"Rail signal",
 "nodes":[5,13,15,17,19,20,21,22],"protect":[10,11,16],
 "start":24,"end":216,"blend":24,"mode":"add","weight":1}}
```

   Choose 1–32 unique rotation nodes. The optional protected list takes
   up to 32 nodes. Root and protected ancestors cannot be masked.
   Times are ticks at 120 Hz. Both clips must be 1–1200 ticks long.
   The window defaults to the entire base clip. Blend defaults to zero and
   may span up to 120 ticks on each side, at most half the window.
   Add applies the overlay's change from its first rotation in local space.
   Replace blends toward its sampled orientation. Weight is above zero
   through 1, default 1. Translation and scale stay on the base clip.
   Check `layer.tracks`, `layer.affected_nodes` and `layer.protected` for
   angle changes and matrix drift. Use `target_clip` when reopening.
7. Inspect `pin.contacts` for maximum errors in metres and unreachable samples.
   These are joint positions. Check toe, heel and prop contact visually too.
   Red marks the requested tips during the hold on a pin preview. The
   reopened clip contains baked transforms. Compare the returned nodes and
   `motion_sha256` for the same plan, then check actual gameplay with
   `project_replay`. The GLB changes under every placement of that slot.
   Each edit writes a new file. Use `project_revert` with its snapshot and
   the current revision to restore the prior binding. Dry runs publish no
   files. Refresh the rig after a revision conflict.

Plans are limited to 16 KiB, assets to 32 MiB each. Use up to 128 pairs or
four disjoint three-node chains. Transfer rotation only by default. Give
`translation_scale` in target metres per source metre (0.01–100) only for
a translation track. Bake at most 1200 ticks with inclusive hold endpoints
and an optional 0–120 tick blend on either side. See [motion limits](../ANIMATION.md)
for rest rotations, uniform scales and admissible hierarchies.

## Request WebGPU for a component game

Use `project_inspect` to read the current revision of a saved `play=game` project. For example, after saving the game above, substitute its project name and revision in `project_export`.

```json
{"project":"Port","revision":"REV","target":"browser","format":"folder","backend":"webgpu","gpu_effects":true}
```

The optional top-level `backend` is `webgl2` (default) or `webgpu`. `gpu_effects` defaults to false. True requires WebGPU and enables [visual particles and shallow water](../browser/play/README.md#webgpu-for-authored-games). These are export options. They leave the project revision and simulation unchanged. Use `html` for a single local page on a grid. Streamed games require `folder` over HTTP. Native games and other project types reject these options.

Add `"gpu_contacts":true` alongside `"backend":"webgpu","gpu_effects":true` for grid games with a visible, safe flat floor. Sparks and droplets then sweep against the first eight active stationary wall or door boxes in placement order. This setting also works for a motion replay. Moving objects, round bodies, platforms and streamed terrain are outside this model. Use `?contacts=plane` on an export to compare ground alone, or `?contacts=off` for free flight. See [particle contacts](../browser/play/README.md) for clearance, door timing and fallback behavior.

`gpu_light` defaults to true with WebGPU and adds light between nearby surfaces, glow around bright things and shadows from lamps. Set `"gpu_light":false` in `project_export` or `project_replay` for the plain picture.

The export receipt contains `requested_backend`, `gpu_effects`, `gpu_contacts`, `gpu_cull` and `gpu_light`. A successful export replay verifies game rules. To see the active renderer, run `project_replay` with your plan, `"include_image":true`, `"host":"both"` or `"host":"browser"` and `"backend":"webgpu"`. Read `renderer.backend`, `renderer.presentation` and any `renderer.fallback` on each browser image. Effects default to off. For final appearance check the exported game on the intended device. WebGPU can fall back to WebGL 2.

If both renderers fail to start together on Linux, the private replay can retry in a fresh Chrome process. Only a failed canvas presentation allows a WebGPU diagnostic copy, bounded to 2,090,000 pixels. If the renderer is still unavailable the tool can retry WebGL 2 separately. All attempts share the same time limit. A failed game step stops the request.

Look for `renderer.retry` on affected frames. A `readback` presentation copies pixels to the CPU and can make capture slower. For WebGPU, `renderer.adapter` may identify the vendor, architecture and whether the browser selected a software adapter. An omitted flag means unknown. A diagnostic copy proves that WebGPU drew those frames. Check direct or bitmap presentation on the target before promising live performance. The exported game's default renderer is unchanged.

### Find what covers an object

With a game open, inspect its revision and pick a gameplay object ID.
Ask `project_replay` for a browser frame. Find a pixel in that frame and
repeat with `pick`. Use the original individual frame, even when several
pictures are displayed together. Origin is top left. X grows right and Y
grows down. Desktop is 960 × 540, phone is 390 × 844. A desktop view
accepts `size` with even dimensions up to `2560x1440`. The minimum
is `640x360` for `host:"browser"` and `800x450` for native or both.

```json
{"project":"Port","revision":"REV","host":"browser","backend":"webgpu","include_image":true,"plan":{"steps":[{"ticks":60}]},"moments":["title","1","end"],"pick":[480,264,1]}
```

On each browser frame read `pick.hit` for the closest solid at that
pixel. It includes the surface kind, instance ID, original placement ID
as `source`, name where available, and depth from near 0 to far 1.
Streamed scenery and gameplay objects have separate ID spaces. Omit
the third number for a hit alone. With an object ID, `pick.target.status`
is `visible`, `occluded` (see `occluder`), `miss` for a submitted object
off that pixel, or `not-submitted` for a missing, hidden or culled object.
Check `pick.panels` as well. A solid can be `visible` in the scene
and sit behind a score, button or message on screen. Each overlapping
panel supplies `id,left,top,right,bottom` in pixels. The left and top
edges count, the right and bottom edges do not. Boxes include rounded
and transparent corners. An empty list means none of the tracked boxes
covers this pixel. Older players may omit the list. For example, try
`pick:[485,44,5]` on a `640x480` browser image. If the hit is 5 and
a panel has ID `score_time`, check the score area in the picture.
Repeat the same request after an edit to check the new sight line.

For a grid game with a single level, add `"inspect":{"from":420}`
to a replay reaching tick 420. Match `moments:["420"]` to this tick.
Look at `inspect.rows[0].objective.guide` to find the suggested target.
The live `id` is for picking and `source` is the authored placement.
A fixed camera can still report a target. A moving camera points to
it only near or beyond the screen edge. A direction cannot prove the
player can get there.

Choose one level and one to four moments. On unsupported targets check
`pick.reason`. WebGL 2 and WebGPU inspect the displayed solid pose and
cutouts. The solid pass omits overlays and translucent particles. Edges
may differ from the final antialiased picture. A second readback for a
target tests just that object. See the [browser limits](../browser/play/README.md).

To inspect sunlight on the solid hit in a grid game, add `"sun":"high"`
to the replay request above. Use `"medium"` or `"low"` to repeat at a lower
browser quality tier. The frame size stays fixed. The reply includes
`pick.shadow` with the filtered visibility from 0 (shadow) to 1 (lit),
strength, map size, texel width in metres, texel coordinates from the
lower left, receiver depth and the nearest `caster` in that column.
A null caster means the centre is clear. Neighbouring texels can
contribute to a soft edge. The centre caster alone cannot explain the
whole filter or a separate foot decal. An unsupported probe includes a
reason, for instance when the scene combines several streamed shadow maps.

### Inspect a placement in a streamed game

First inspect the project and select one level with a world. Copy the recorded plan and one stable scenery ID. For the first pass use the default renderer. To compare the exact same ticks through WebGPU, add `"backend":"webgpu","gpu_cull":true`. Here is a short `project_replay` request.

```json
{"project":"Port","revision":"REV","host":"both","plan":{"steps":[{"ticks":300,"x":100}]},"moments":["65","300"],"visibility":1000005,"include_image":true}
```

* Use `visibility:0` for a summary, or a placement ID from 1 through 2147483646. Ask for one to four numeric ticks or `end`. Each requested browser frame includes `visibility` and its tick. Check the actual renderer first. WebGL 2 and the unrefined path use Blood candidates. A failed GPU check can leave the game on this path.
* Counts describe submitted scenery instances for the camera. Two detail levels can briefly overlap. Each list of sample IDs is capped at 24. The requested placement is checked separately, including its detail level, position in metres, and whether the draw was submitted. A submitted instance can still be hidden by another object. Outside the candidate list can mean the placement is distant, unloaded, hidden, or absent. Check the saved square before moving it.
* On WebGPU, `shadows` reports the map's originating tick and `cached` flag, the shared caster candidate count, and separate near and far tile statistics. A previous map can remain valid while its exact light matrices and resident set are unchanged. A placement outside the camera can still cast into a tile. The numbers measure submitted geometry. They cannot establish that an object is visible through other scenery.
* Compare with the frame and use the same recorded run to verify any edit. Readback after the frame is optional. To ship the same opt-in refinement with a streamed game use `project_export` with `target:"browser"`, `format:"folder"`, `backend:"webgpu"` and `gpu_cull:true`. Check the running result as well as the request receipt. Append `?cull=off` for a control run.

### Profile motion in a replay

Ask `project_replay` to follow one level through a busy section. Supply the project's current revision and a plan that reaches the requested moment. For example, in a game that stays active through tick 300, try

```json
{"project":"Port","revision":"REV","plan":{"steps":[{"ticks":300,"x":100}]},"host":"both","include_image":true,"backend":"webgpu","moments":["300"],"motion":120}
```

Use one numeric ending tick and 1–240 frames. Select a single level for a campaign. This example prepares tick 60, then draws ticks 62 through 300. Add `"gpu_effects":true` with WebGPU to include compute effects during the window. A seek clears earlier visual history. For a fair comparison keep seed, inputs, window, size and effects fixed. Confirm `digests_match` and the renderer before interpreting the browser row of `frames`.

* `motion.costs` gives milliseconds as median, p95, p99 and max with sample count `n`. Callback intervals have one fewer sample. `over33ms` counts intervals longer than 1/30 s. `worstCpuTick` identifies a moment to inspect.
* `cpuMs` includes Blood rules, drawing and the HUD. Draw time includes stream and culling work. Subsets overlap. `captureMs` measures the final browser screenshot separately. This controlled two-tick cadence does not measure end-user frame rate.
* `motion.gpu.slowest` gives the slowest measured scene's `tick`, `sceneMs`, `cpuMs`, `stageBytes` and main model pass `triangles`, `full_triangles` and `calls`. Use that tick in `moments` to inspect it. Delayed readings match the original submission. Ties use the earliest tick. With no valid GPU readings the value is `null`.
* `motion.models` gives `minTriangles`, `peakTriangles` and `peakCalls` over all drawn frames in the window, including any without a device reading. Compare those with the slow tick before changing a model. Clock changes and other GPU work can also affect the time.
* `gpu` explains missing timestamps. `sceneMs` is device time. WebGPU can also report individual passes. Compare the same backend and presentation mode across changes. Treat missing or quantized samples with care.
* `uploads` separates base stage, compute and streamed instance writes. These counts exclude initial assets and region uniforms. `fullInstanceBytes` estimates resending all active rows each draw. `stream` gives visible counts, peak live regions and placements, estimated layer bytes and frames flagged blocked by the layer. Replay preloads source data. These values cannot establish live loading stalls or total device memory.
* `effects` shows active compute, maximum particle count, frames with water and dispatches. Check actual activity even when requested.

A resize, renderer switch or early game end can interrupt a window. Retry at a fixed size, move the endpoint earlier or shorten the window. Replay leaves the authored project intact.

## Export a browser game with custom Blood rules

For an immediate playable example, send `project_create` with `{"project":"Orbit","template":"keeper"}`. Use the returned revision for `project_export` with `{"project":"Orbit","revision":"REV","target":"browser","format":"folder"}`. Use `html` for an offline file. The receipt's player path is relative to the configured project library. Use [the Keeper plan](../browser/guest/keeper-run.json) as the optional `replay` object in the call to require a win. A replay checks the fixed-step rules. The native MCP preview shows a static proxy for the skinned hero. Inspect the exported browser view too.

The available grid games are `vale`, `keeper` and `relay`. [Authoring documentation](../BROWSER.md#write-your-own-rules) covers custom modules, stage and camera, animations, resource limits and independent replay validation. Review leads and trusted authors can export. The default Hub snippet creates a proposal-only worker. An explicitly configured writer still cannot authorize or compile project source from a tool request.

See the [complete three-object example](../BROWSER.md#build-a-game-over-mcp). A trusted writer can pin a GLB from project imports with `project_add_asset` using `asset=project_glb`, a filename and SHA-256. Use `project_patch` for placement and materials, then `project_web` for the saved mode, marker roles, tints, title and optional companion and music. This tool accepts dry runs and records metadata snapshots. `project_inspect` returns the browser settings. Export a pinned grid with `project_export` and `target=browser` to get an offline HTML path, digest, geometry budget and pilot or requested replay results. Omit the target for the existing native player. Workers remain proposal-only.

## Inspect browser gameplay

Add `"PARALLAX_WEB_PREVIEW":"1"` to the environment of a project server and restart that connection. Each role gains one read-only tool, `project_web_preview`. Proposal-only workers can inspect a private edit without permission to publish it. The ordinary native `project_review` and explicit approval are still required to accept a queued proposal.

The host needs Node.js 22.7+, Chrome or Chromium with sandbox support, and Playwright for Node. The server looks for Chrome and the Playwright CLI on the host PATH. To select trusted local installations explicitly, set `PARALLAX_CHROME` to the absolute browser executable and `PARALLAX_PLAYWRIGHT` to the absolute `playwright` package directory containing `index.mjs`. No browser or dependencies are downloaded. Use a graphics-capable session. The tested setup used Linux Chrome 159 and Playwright 1.64.1.

Create the Keeper starter above, or inspect an existing saved browser project. Substitute its exact project name and revision in this `project_web_preview` request.

```json
{
  "project": "Orbit",
  "revision": "REV",
  "backend": "webgl2",
  "viewport": "desktop",
  "steps": [
    {"frames": 1, "keys": ["Enter"]},
    {"frames": 32, "keys": ["ArrowLeft", "Space"]},
    {"frames": 5}
  ]
}
```

Expect a PNG and a `preview` object with the actual backend, frame digest, screen mode, submitted draws, geometry counts and an input trace. In the original Keeper starter this reaches tick 76 with 145 points and one star. Repeat with `"operations":[{"op":"edit","id":2,"z":0}]`. The same controls now miss that star. The result has `proposed:true` and a different `package.sha256`. The original scene and its history stay unchanged. To check a pending edit, use the operations and current revision from `project_review`. A revision race discards the capture.

* Each request starts at the menu or gallery. Omit steps for a startup frame. Send 1–32 steps with at most 360 frames total at a controlled 60 Hz. The tool presses keys in order, holds them together for the indicated frames and releases them. Omit keys to wait. Use the arrow keys and Space to play, Escape to pause and Enter to resume. `tools/list` includes the complete key list. Gallery accepts a stable `focus_id` and `t` for plan view.
* The available viewports are `desktop` (1280 × 720), `compact` (960 × 540) and `phone` (390 × 844 with simulated touch support). The input script uses real browser keyboard events. Guest snapshots include the first 24 actors with IDs, kind codes, positions and flags. The runner keeps its normal random seed. Use the separate fixed-tick `replay` export gate for repeatable guest assertions.
* The browser honors the saved format and renderer unless you specify a backend. Inspect `preview.backend` and any `fallback` reason. On a tested Linux Vulkan host we used `PARALLAX_PREVIEW_VULKAN=1` with `--backend webgpu` for the rehearsal, without the NVIDIA PRIME wrapper. This optional setting applies only to the private browser. `firstDrawMs` measures navigation to the first observed draw submission. The controlled clock makes F3 rates unsuitable for performance measurement.
* Each call builds a fresh private export from the reviewed SDK, uses an isolated offline Chrome profile and returns the final frame. The only available resources are the staged files served in process. No existing tabs, URLs, shell commands, browser flags, JavaScript, source builds or arbitrary module paths can be supplied through the tool. A browser timeout, unsupported graphics device or missing dependency returns an error. Leave the feature disabled to keep the standard tool list and dependencies.

### Record a browser QA rehearsal

From a built SDK, choose a new output directory. The test command adds a real browser pass to the protocol tests. The rehearsal runs a trusted lead and a proposal-only worker through stdio.

```sh
PARALLAX_MCP_BROWSER_TEST=1 python3 -IB tools/test_web_inspect.py -v
python3 -IB tools/web_rehearsal.py "$PWD/browser-check-$(date +%Y%m%d-%H%M%S)"
```

Open the output's `index.html` and press 1–4 to compare native layout, browser gameplay, a private edit and a complete win. The worker tests 17 keyboard steps against the saved game. The lead exports it only after a six-star win at tick 648 with all three hearts. The script verifies the actual exported bytes against the worker's preview. `trace.jsonl` contains the calls and results. The captures document a scripted workflow in a new sample library. Keep that library and trace private.

## Connect a coding agent

**In a terminal**, run `./start` in the unpacked folder. Choose the client and its access. `./start claude`, `codex`, `gemini`, `agy`, `opencode` and `cursor` select and open that client. Use `./start studio` to open the editor separately. They share `~/ParallaxGames` by default. Use `--folder DIR` consistently for another folder. Only interactive terminals prompt. Use `./start --plain` for numbered line input. Narrow and limited terminals switch to plain mode automatically. `NO_COLOR` disables color.

**From inside an agent**, keep the brief and ask only for missing details. Show the actual games folder and confirm whether to edit all its games (`author`) or propose changes for review (`worker`). Stop on decline. Run setup for this client alone after agreement. For example, for Codex with proposal access in the default folder, run

```sh
./start --agent --client codex --role worker --folder "$HOME/ParallaxGames"
```

Other folder clients are `claude-code` (alias `claude`), `gemini`, `antigravity` (alias `agy`), `opencode`, `cursor`, `vscode` and `windsurf`. `--yes` confirms only that an unfamiliar nonempty folder may be used. On repair omit `--role` to keep existing access. To widen proposal access, get explicit approval and use `--role author --allow-upgrade`. Keep review leads separate. Repeat setup for each client after moving the kit. A copied or moved games folder is a different destination. Return to the original.

Older kits used a device number that can change at startup. Running setup while the original ID still matches records the filesystem ID for future restarts. This preserves existing client bindings. Read-only discovery never upgrades a marker.

If a destination cannot be verified, stop. Only after the creator checks the drive, the folder and its contents and confirms this client's access, use `./start --agent --client codex --role worker --folder "/original/games/path" --relink-folder` with the chosen client and role. The saved client must refer to this library at the same path. The first relink on a changed drive drops other grants from the marker and leaves other client files unchanged. Confirm each affected client separately. Recheck access before editing. Neither `--yes` nor an ordinary repair authorizes a relink.

Setup tests a temporary game and prepares the selected settings. If it stops, inspect the named client and any files reported changed. Malformed settings block that client's setup before edits. Each replacement is atomic, but a later write failure can leave earlier changes in place. Repair and retry. Respect client trust prompts and stop if declined.

**Verify through the client.** Open or restart it in the games folder as needed. Run `project_list` with `{"include_access":true}` on its own Parallax connection. An ordinary list still returns only `projects` and `more`. The opt-in response adds `access` with these fields.

| Field | Required check |
| --- | --- |
| `library_id` | Match the opaque 32-digit hexadecimal ID from setup. Unregistered or older libraries may return null. |
| `destination_id` | Match the second ID from setup, derived locally from the resolved directory, its filesystem and inode. It survives a restart when the filesystem provides a persistent ID. |
| `role` | Match the agreed `author` or `worker` access. A separate manual review connection can report `lead`. |
| `session` | Expect `persistent` through MCP or `one-shot` for a local call. |

Stop on mismatch. For an existing game, check its saved revision with `project_inspect`. Compare again after a restart, access change or Studio save. Only report what the chosen route verified. A library ID identifies a library. It does not authorize a client.

**Temporary access.** If the current session lacks project tools and local commands are permitted, use the exact check printed by setup. A worker check has this form, with the ID and folder from setup.

```sh
./start call project_list '{"include_access":true}' --client codex --role worker --library-id "$LIBRARY_ID" --folder "$HOME/ParallaxGames"
```

Check for `one-shot` and match the other three fields before working. Repeat all four flags for every call, including discovery. Omit the JSON to see a tool's inputs, omit both tool and JSON to list available tools, or use `-` for JSON on stdin. A successful invocation prints JSON first. Optional `Picture:` and `Sound:` lines name files in `.parallax/pictures/`. Generator jobs require a persistent connection. A worker may propose changes to a saved game and cannot save or approve them. Keep separate shell and filesystem permissions in mind.

**One client by hand.** `px connect` prints the exact settings for each client, with the full paths of this copy of Parallax. It changes nothing.

```sh
python3 -I -B tools/px.py connect --projects "$PARALLAX_PROJECTS"                 # every client
python3 -I -B tools/px.py connect codex --projects "$PARALLAX_PROJECTS"           # one client
python3 -I -B tools/px.py connect --write codex --projects "$PARALLAX_PROJECTS"   # add it, after showing the change
python3 -I -B tools/px.py connect --check --projects "$PARALLAX_PROJECTS"         # try what works
```

The last column records earlier manual connection checks. For the current folder setup, Codex CLI 0.180.0 read disposable projects through its app-server before and after a restart. The other clients still need independent verification of this flow.

| Client | Name for px | `--write` | Earlier client checks |
| --- | --- | --- | --- |
| Claude Code | `claude-code` | with `--folder` | 2.1.358 connected |
| Codex | `codex` | yes | 0.180.0 connected |
| OpenCode 2 | `opencode` | yes | 2.6.7 connected |
| Antigravity | `antigravity` | yes | CLI 1.6.4 lists it as enabled |
| Gemini CLI | `gemini` | yes | no |
| Cursor | `cursor` | yes | no |
| VS Code | `vscode` | with `--folder` | no |
| Windsurf, now Devin Desktop | `windsurf` | yes | no |
| Zed | `zed` | yes | no |
| LM Studio | `lm-studio` | yes | no |
| Goose | `goose` | no, it uses YAML | no |
| Anything else that speaks MCP over stdio | `stdio` | with `--config FILE` | |

* Every format comes from the client's own documentation, read on 28 December 2026. The address is printed with it. Clients change their formats, so look there if an entry is refused.
* `--write` shows our entry, asks, keeps a copy of the file beside it and then replaces it in one step. Comments and everything else in the file stay. If px cannot read a file safely it leaves it alone and explains why. `--yes` skips the question. `--folder DIR` writes the file that applies to one project folder only.
* For manual connections, `--role worker` allows proposals and `--role lead` also allows approval. An omitted role keeps the previous grant during repair. New manual connections default to author. When changing a setup-managed role, confirm the new access through `./start` and restart the client. Use a separate manual entry for a lead.
* `--check` starts the server with the few variables that clients pass on, makes a small game in a temporary folder, and says what works: the test player, characters, the desktop player and the browser preview. It names what to install for the rest. Only the browser preview and characters are optional. It only counts the projects in your library.
* The entry holds full paths. Connect again after you move Parallax.
* Exports and playtests can take longer than one minute. The entries for Codex, Antigravity and Goose raise the client's time limit. In other clients raise it if a call is cut off.
* **Local models.** Parallax does not care which model a client uses. By their own documentation, these clients can use one on your machine: Claude Code and Codex through Ollama, OpenCode, Zed and Goose through Ollama or LM Studio, VS Code through a model provider extension, and LM Studio itself. We have not tested any of them with a local model yet. The model must be able to call tools.
* The standard author tool list approaches 70 KB of compact JSON. A worker receives a smaller list. Programs that run local models often start with a shorter context, so raise it. Ollama's guides for Claude Code and Codex ask for 64,000 tokens or more.

## Connect from the editor

Start in a dedicated project library. **F2** in the Hub or editor opens **Connect agents**. **C** copies the same setup prompt as `./start --message --folder DIR` from the Hub with no selections. Arrow keys choose the client. **1** or **2** add the access preference. An open project adds its key and, when available, its saved revision from the same project reader as MCP. Check it against `project_inspect` before editing. **V** previews the prompt. Copying grants nothing. Confirm access and follow the checks above. See [Studio controls](../STUDIO.md#connect-an-agent).

**P** copies a separate manual worker entry with the local Python command, absolute server path, library and `PARALLAX_PROPOSALS_ONLY=1`. Use it in a client that accepts `mcpServers`, or adapt the command, arguments and environment for another stdio client. Leave managed settings separate. Restart the client, request `project_list` with `{"include_access":true}` and check the worker role and saved project with `project_inspect`. An unregistered library needs setup before it can supply a library ID.

Try asking “Propose a one-metre cube in slot 0 at X 0 and Z 0. Leave it pending for me.” Use **F4** in that saved grid to review the change. Grid proposals default to a fixed Vista near the origin so moving a block does not move the comparison camera. For distant objects give a stable `focus_id` without a shot to request a relative Wide view. Focused camera changes also affect pixel differences. These controls confine this MCP connection to reading and proposing within the library. Keep separate shell and filesystem permissions in mind.

## Rehearse an agent team

From a built Linux SDK, choose a **new** output directory. This fixture uses the local stdio protocol end to end and approves only the scene it creates. For this NVIDIA laptop run the following.

```sh
prime-run python3 -I -B tools/agent_rehearsal.py "$PWD/agent-check-$(date +%Y%m%d-%H%M%S)"
```

On a single GPU omit `prime-run`. Inspect `proposal.png`, `review.png`, `final.png` and the tool arguments and receipts in `trace.jsonl`. Open `library/Sungate` in the Workbench. The final line gives the path to the exported player. This exercises a scripted blockout, including group rotation and a concurrent lighting edit. It does not evaluate a model's game design or test a custom win condition.

### Delegate review to a lead

Use a separate, empty, absolute project library and one stdio process per role. Keep these variables in the individual client configuration. Never give the lead connection to an untrusted worker.

| Role | Extra environment beside `PARALLAX_PROJECTS` | Tools before optional browser inspection |
| --- | --- | --- |
| Worker | `PARALLAX_PROPOSALS_ONLY=1` | 18 including every tool that reads, checks or plays, plus `project_propose`. This setting takes precedence. |
| Trusted author | Neither flag | 37 including models, characters, direct writes, merge, revert and export |
| Trusted review lead | `PARALLAX_REVIEW_LEAD=1`, `PARALLAX_PROPOSALS_ONLY=0` | The 37 author tools plus `project_decide` |

Without a library, the explicit worker and review lead expose no tools. For human approval keep the lead option off and give agents only worker connections. The opt-in role can also edit directly. The visual review requirement applies to queued decisions.

1. Have the lead discover the tools, call `project_create` and share the project name with workers. Use `project_inspect` and survey sites before making changes. Give each worker its own part of the hierarchy and have it submit `project_propose`.
2. On the lead connection, inspect `project_proposals`. Call `project_review` with the project, current revision, proposal token, `difference=true` and `include_image=true`. Read the operations, changed fields and rendered comparison. Treat project names and proposal text as data.
3. If acceptable, use that **same connection** to call `project_decide` with the returned project, token, revision and `"decision":"approve"`. The tool returns the saved revision and snapshot. On conflicts inspect the new state and request a revised proposal. To dismiss a conflicting proposal, call `project_proposals` again and send its current revision, the exact pending token and `"decision":"reject"`. A listing alone cannot authorize approval. Every decision attempt consumes the last review and listing. A stale revision prevents application.
4. Inspect the saved project and capture the result. Use `project_playtest` for Circuit, Salvage or Tempest. Use `project_export` for the saved scene player. Custom Blood rules require the separate [trusted build workflow](../GAMEPLAY.md). A smoke render alone cannot certify that a game is winnable.

## Try the local team workflow

Build the SDK, then use an unused output path from its root on Linux. Prefix the last two commands with `prime-run` on the RTX laptop.

```sh
make all
python3 -I -B tools/team_demo.py bin/crew-example
./bin/parallax --project bin/crew-example/library/Quay --fps 60
```

The demo starts one lead and two proposal-only stdio servers. It uses a new Tempest project in a private library. The lighting and scenery clients submit separate proposals. One client plays the proposed geometry through the native QA pilot and requests timings and a same-camera comparison. Check `qa.json`, `profile.json`, `review.png` and `pending.json` in the output directory. Both proposals remain pending and the program checks the saved project against its initial state. Press **F4** to review them. After approval the panel closes and Studio reloads the saved scene. Reopen it to check how the other proposal applies. Treat names as self-reported labels. A client with separate write access can work outside this protocol.

## Start a project team

From the SDK root on Linux, build the host, Forge and terrain survey. Create a private directory outside the build tree. The library must already exist at an absolute path without symlinks.

```sh
make bin/parallax bin/forge bin/survey
export PARALLAX_PROJECTS="$(dirname "$PWD")/agent-projects"
mkdir -p -m 700 "$PARALLAX_PROJECTS"
python3 -I -B tools/parallax_mcp.py
```

The server waits for newline-delimited MCP requests on stdin. To have a client launch it, adjust both absolute paths in this example. On hybrid graphics systems use `prime-run` as the command with `python3` first in the argument list if needed.

```json
{
  "mcpServers": {
    "parallax-team": {
      "command": "python3",
      "args": ["-I", "-B", "/path/to/parallax/tools/parallax_mcp.py"],
      "env": {"PARALLAX_PROJECTS": "/path/to/agent-projects"}
    }
  }
}
```

Every client points to the same library and SDK. A trusted project server exposes 37 project tools in this kit. Use tools/list to check the active role. To require human approval for scene changes, use the limited worker configuration below. It cannot access checkout imports, select arbitrary paths, execute project scripts or compile project sources. The server uses SDK code and any guest modules explicitly authorized in the operator's library. A blank or invalid library setting fails closed.

### Queue a scene edit for a human reviewer

For a supervised team, create the project once with a trusted server or use this command from the SDK root, with `PARALLAX_PROJECTS` set as above.

```sh
python3 -I -B tools/px.py new "$PARALLAX_PROJECTS/fjord" --template harbor --world rime
```

Give each worker the same library and set `"PARALLAX_PROPOSALS_ONLY": "1"` in its MCP `env`. Workers get read-only tools and `project_propose`. This hides and rejects direct scene changes, project and baseline creation, asset additions, export, merge and revert. A missing library in this mode exposes no tools. By default the local editor and review command handle approval and rejection. The opt-in review lead above adds this capability to one trusted MCP connection. The setting limits calls on that MCP connection. A worker with separate shell or filesystem access still has the operating system permissions of its account. Author labels identify work by convention and are unauthenticated.

1. Call `project_inspect` with `{"project":"fjord"}`. Substitute its `revision` for `REV`.
2. Call `project_query` with `{"project":"fjord","near_id":1,"radius":100,"model":"lookout"}`. The Rime lookout sits about 48 m from the lighthouse.
3. Send these arguments to `project_propose`. The SDK validates the private scene in the actual player, then queues the edit and returns a token and preview. The saved scene, undo history and project revision stay unchanged.

```json
{
  "project":"fjord", "revision":"REV",
  "author":"Scenery", "task":"Give the fjord lookout a taller silhouette",
  "shot":"wide", "focus_id":1,
  "operations":[{"op":"edit","id":2,"height":28,"yaw":340}]
}
```

4. Call `project_proposals` with `{"project":"fjord"}` to recover pending tokens and recent decisions after a restart. Use `project_review` with `{"project":"fjord","token":"TOKEN","difference":true}` for the complete ordered edits, field deltas and a 2400 × 450 PNG showing the current scene, candidate and changed pixels. The strip highlights RGB differences over 8. The `passed` signal in `difference` means no pixels exceeded that threshold. Visible edits should change pixels. Both proposal calls accept `include_image:false` to omit the response image.
5. Open `./bin/parallax --project "$PARALLAX_PROJECTS/fjord"`, save any local edits, then select **Agents** or press **F4**. Use arrow keys or **Previous** and **Next** to pick a proposal. **R** refreshes. Press **1**, **2** or **3** for Saved, Proposed or Difference. Page Up and Page Down scroll the full action list. Select **Approve** to save and reload, **Reject** to dismiss or **Esc** to close. If the project changed on disk, close and reload it with **Ctrl+O** before approving.

A `ready` proposal matches its original revision. A `rebased` proposal includes compatible edits made by other contributors since then. Approval validates the scene again and checks both the reviewed revision and immutable token before saving. On a stale revision, refresh and inspect again. On a conflict, reject and ask the author to resubmit at the current revision. Approval saves an undo snapshot. Rejection keeps the current scene. Direct edits by a trusted client are still possible outside this queue.

An `edit` operation states which fields you intend to set. For example, if you propose just `x:5` and a peer moves the object along Z, review keeps their Z and shows your new X. To propose a complete destination, supply both `x` and `z`, including any unchanged coordinate. A competing change to either field then conflicts. Studio's **Combine** and **Ctrl+F10** recover complete positions from scene snapshots and treat X and Z as one destination.

Authors use 1–40 ASCII characters starting with a letter or digit. Spaces, underscores, periods, hyphens and slashes are allowed. Tasks are 1–90 printable ASCII characters with a non-space first character and at least one letter or digit. Use 1–128 ordered operations. Keep a focus ID present before and after the edit. Set all fields on a new placement in its `add` operation. Guessing the next ID, deleting it in the same batch and submitting a patch with no net change fail validation.

#### Review without opening Studio

Use an absolute project path. The first line of `show` contains nine tab-separated fields in this order, `OK`, zero-based index, pending count, token, current revision, author, task, summary and state. The newest proposal appears first. An empty list gives state `empty`. `--image` appends a candidate PNG, `--difference` appends the comparison strip and `--panel` includes both the full action list and strip. Empty and conflicting entries have no PNG. Keep binary output out of the terminal.

```sh
scene="$PARALLAX_PROJECTS/fjord"
python3 -I -B tools/team.py "$scene" show 0
# Copy the token and revision from columns 4 and 5.
python3 -I -B tools/team.py "$scene" inspect TOKEN
tmp="$(mktemp -d)"
python3 -I -B tools/team.py "$scene" show 0 --difference >"$tmp/review.bin"
python3 -c 'from pathlib import Path
import sys
folder = Path(sys.argv[1])
header, image = (folder / "review.bin").read_bytes().split(b"\n",1)
print(header.decode())
if image: (folder / "review.png").open("xb").write(image)' "$tmp"
printf '%s\n' "$tmp/review.png"
# Check that the image header still matches both values before deciding.
python3 -I -B tools/team.py "$scene" approve TOKEN REVISION
```

Use `reject` in place of `approve` to dismiss an edit. Each project keeps up to 16 pending proposals and its latest 64 decisions in `.mcp-team.json`, capped at 1 MiB. It stores author labels, operations, base scenes and model fingerprints. Previews regenerate on demand. An interrupted approval leaves a journal entry. The next read compares the current revision and scene with the intended change. A pending edit survives an interrupted pre-swap. A completed swap retires it. If another writer has since changed the scene, an `uncertain` entry prompts manual inspection of the scene and any available snapshot. The next team write persists reconciliation. Back up the sidecar with the project. Player exports omit it.

### Name, find and move a set of objects

Use a blank grid for this example. A trusted lead calls `project_create` with `{"project":"Courtyard"}` and shares the revision with a worker. Replace `REV` below with that value. The worker calls `project_propose` to build a gate using two walls.

```json
{
  "project":"Courtyard", "revision":"REV", "author":"Builder", "task":"Block out the south gate",
  "operations":[
    {"op":"add","name":"West wall","group":"Town/South Gate","x":-4,"z":0,"height":2,"yaw":0,"slot":1},
    {"op":"add","name":"East wall","group":"Town/South Gate","x":4,"z":0,"height":2,"yaw":0,"slot":1}
  ]
}
```

After approval, call `project_query` with `{"project":"Courtyard","group":"Town","name":"wall"}`. Names match a case-insensitive fragment. A group matches the exact case-sensitive path and its descendants. `Town` includes `Town/South Gate` and excludes `Township`. Use `"group":""` for ungrouped objects. Both query and inspect omit empty name and group fields. Names can repeat. Use stable IDs to choose which copies to edit.

For the next proposal, take the **new revision and IDs** from the query response. The example below assumes IDs 1 and 2. Replace them with your results, placing the west wall first to use it as the pivot.

```json
{
  "project":"Courtyard", "revision":"NEW_REV", "author":"Builder", "task":"Face the gate east",
  "operations":[{"op":"transform","ids":[1,2],"turns":1,"dx":4,"dz":4}]
}
```

`transform` rotates around the first ID, then moves all selected placements in whole metres. One positive quarter turn maps a relative (X, Z) to (Z, −X) and adds 90° to yaw. Here the two walls finish at (0, 4) and (0, −4). Supply 1–128 distinct IDs. `turns` accepts −3 through 3, `dx` and `dz` accept −3700 through 3700. Omitted values default to zero. At least one must be nonzero. Out-of-bounds moves reject the batch. For review, send the same operations to `project_audit_site` or use `project_review` with `difference:true`. A trusted lead can also call `project_patch` with `dry_run:true` for a private preview.

`{"op":"copy","ids":[1,2],"dx":6,"dz":0}` stands the same things beside the originals. The new IDs come in the order of `ids`. Copies keep name, group, size, turn, model and behaviour. A link between two copied things leads to the copy, and any other link stays. Rules are not copied, so a rule that names the original does not know the copy.

The ID list fixes membership even if another worker adds a wall to the folder later. Re-query before approving if the task depends on including every new member. A peer changing a transform input, including the pivot, causes a merge conflict. Check the current layout before recomputing a relative move. A replay can otherwise move a group twice.

Use `{"op":"edit","id":1,"name":"West pillar","group":"Town/Arch/Left"}` to rename or regroup one object. Assign the same group to multiple IDs in one batch. An empty string clears the corresponding field. Names allow 24 ASCII characters. Group paths allow up to three slash-separated segments and 39 characters overall. Each name or segment starts with a letter or digit. Other allowed characters are spaces, underscores and hyphens. Avoid trailing spaces. The group tree organizes placements without changing their world coordinates, game bindings or gate order.

### Search a level and check its frame budget

`project_query` filters by role, slot and case-insensitive model path fragment. Roles include `scenery`, `gate`, `pod`, `depot`, `keeper`, `coil`, `glass`, `bench` and `beacon`. Gate and pod results include a one-based order. Add `x`, `z` and `radius` in metres, or `near_id` and `radius`, for a horizontal centre-to-centre search. The latter excludes its own origin. Results sort by distance and stable ID for spatial queries, otherwise by scene order. `count` is the number of matches before `limit` (1–128). Placements report model height. Use `project_sites` to inspect terrain elevation and relief.

In a game, a large world or any scene on the grid `project_audit_site` asks the rules and needs `bin/play`. It adds `deep` and `outside`, finds free places with `near`, and checks a road or brook before it is made with `through`. See [Check a site](../SITE.md#in-a-game). The rest of this part is about islands.

Call `project_audit_site` with `{"project":"fjord","revision":"REV","id":2}` to check a placement and its local +Z approach. The Blood survey measures the rotated model footprint and an 8 × 2 m approach over actual terrain triangles. For each area check `low`, `high`, `grade`, `flooded`, `steep`, `blocker` (zero or the lowest intersecting ID) and `clear`. Set `length` (1–48 m) and `width` (1–20 m) in whole metres. Optional `operations` apply in a temporary copy, including for proposal-only workers. Use the inspected `next_id` for a proposed addition. Check the [worked example and placement limits](../SITE.md) before interpreting the result. This query needs `bin/survey` and has a 30-second process limit. It leaves project files, history and proposals unchanged.

Call `project_profile` with the inspected revision. The game player draws 300 offscreen frames. It walks and acts for up to two ticks per frame, stopping at a win or loss. After 30 warm-up frames the player measures the remaining 270 frames. Another `shot` or a `focus_id` measures the editor's view instead. To test proposed edits privately, pass the same `operations` array as in the proposal. For a queued edit, copy the operations, camera fields and current revision from `project_review`.

For a saved grid game, compare the cost of the same view before and after a proposed edit. Use `project_profile` with
`{"project":"Yard","revision":"REV","size":"1280x720","quality":"high","budget_ms":16}`. The running game reports
`rules_ms`, `frame_ms` (drawing) and `combined_ms` (rules and drawing timed together) with median, p95, p99 and maximum.
`within_budget` uses the combined p95. Older players supply separate times only, so their two p95 values are added.
Check `ticks` (including warm-up) and `status` (`playing`, `won` or `lost`) before comparing games. When play ends before
tick 600, `budget_note` explains that timings and `within_budget` include the rest of the draws. `idle_frames` counts
measured frames with no gameplay ticks. A win at tick 60 leaves all 270 measurements idle, so the result tells you
only how fast the final view draws. Older reports without ticks and status omit this information.
`hitches_over_16_67_ms` counts combined samples over one sixtieth of a second, independent of the requested budget.
`last_frame_models` counts triangles and calls for the last frame's models. GPU samples may be unavailable.
Window latency and startup are outside this timing.

For a specific moment use `project_replay` with `{"project":"Yard","revision":"REV","host":"both","size":"1280x720","plan":{"steps":[{"ticks":240}]},"moments":["200"]}`.
Each image's `frames[].renderer.triangles` and `calls` count submitted model triangles and draws in the main colour pass.
`full_triangles` counts the same instances at full detail. Subtract `triangles` to see how much distance detail saved
in this frame. The same counts appear in `last_frame_models` for `project_profile`.
These exclude shadow, light, terrain and overlay passes. Visibility culling can differ between backends.
Compare at the same tick, lens, resolution and quality. See [distance detail](../SYSTEMS.md#distance-detail).

```json
{
  "project":"fjord", "revision":"REV", "shot":"wide", "focus_id":1,
  "quality":"high", "size":"1600x900", "frames":120, "budget_ms":16,
  "operations":[{"op":"edit","id":2,"height":28,"yaw":340}]
}
```

The fixed offscreen benchmark warms up for 24 draws. `frame_ms` reports median, p95, p99 and worst wall time including one-pixel blocking readback. `mean_stage_ms` reports average simulation, streaming, culling and drawing costs supplied by the native profiler. Fixed views skip simulation and travel. `gpu_ms` uses delayed GPU timings where available. Window presentation, startup and full PNG capture are outside the measurement. Compare repeated runs on the same SDK, GPU, camera and workload.

`within_budget` checks frame p95 against `budget_ms` (integer 1–100, default 1000/60). The native hitch count always uses 16,666,667 ns. Use 30–600 frames at `800x450`, `1280x720`, `1600x900` or `1920x1080`, with `low`, `balanced` or `high` quality. Defaults are 120 frames at 1600 × 900 high. Benchmark timeout is 90 seconds.

### Build and review a scene together with trusted clients

1. Call `project_list` with `{}`, then `project_create` with `{"project":"port","template":"harbor"}`. Use a fresh directory name with 1–127 ASCII letters, digits, underscores or hyphens, starting with a letter. A project name alone creates an empty grid with five unplaced graybox models. For a playable route, try `{"project":"race","template":"circuit","world":"rime"}`. Circuit checkpoints follow placement order and require at least two placements. Blank defaults to `grid`. Other templates require an island. Tempest defaults to `rime`, others to `aster`. Use `ember` for Ember Cay. Looks are `cinematic` (default) and `classic`.
2. Each worker calls `project_inspect` with `{"project":"port"}`. The result includes `revision`, `instances` with stable IDs, `next_id`, `assets` with material overrides, `light`, `world`, `look` and `play`. Use the returned revision unchanged where the examples show `REV`. Success data is available in `structuredContent` and as JSON in the first text block.
3. A level designer calls `project_sites` with `{"project":"port","x":-218,"z":1202,"step":20}`. The native Blood survey samples a 9 × 9 grid clipped to the placement bounds in the project's world. Step is 1–100 metres. The centre must be at least 0.5 m above water for `dry` to be true. Smaller `relief` means less height variation across nine samples on an 8 m square. Use `project_audit_site` to check the full model and entrance against terrain and other placements.
4. An artist calls `project_patch` with the following arguments. The real player renders the proposed scene and returns an inline 800 × 450 PNG. Remove `dry_run` to commit the same operations if satisfied. A dry run leaves the original revision, files and history untouched.

```json
{
  "project":"port", "revision":"REV", "dry_run":true, "include_image":true,
  "shot":"wide",
  "operations":[
    {"op":"light","exposure":7},
    {"op":"edit","id":1,"height":60}
  ]
}
```

5. A modeler calls `project_add_asset` with `{"project":"port","revision":"REV","asset":"forge_station","seed":42,"bays":2}` using the latest revision. This appends one model. Use its `added_slot` in the next patch. On a fresh harbor the slot is 2. Use `project_patch` with the new revision to place the station and set its material.

```json
{
  "project":"port", "revision":"REV",
  "operations":[
    {"op":"edit","id":1,"slot":2},
    {"op":"material","slot":2,"roughness":3,"metallic":8}
  ]
}
```

6. A reviewer calls `project_preview` with `{"project":"port","shot":"plan","focus_id":1}` for an inline image. Use `hero` (default), `wide`, `plan` or `vista`. A focus ID must exist in the scene being rendered. Preview and terrain queries accept an optional revision.
7. Call `project_export` with `{"project":"port","revision":"REV"}`. The SDK verifies a local player in a hidden capture before publishing to a fresh `port/builds/` subdirectory. The returned `player` path is relative to the library. Keep the binary with its packaged project and shaders. The target needs compatible SDL3 and OpenGL.

To open the saved project in Studio, run `./bin/parallax --project "$PARALLAX_PROJECTS/port"`. Reopen after asset binding changes so the editor reads the new manifest.

### Fly a circuit, retrieve cargo or relight the beacon

Create the `race` example above. Call `project_preview` with `{"project":"race","shot":"play"}` to see the player's start view and HUD. This camera needs a running game (Circuit, Salvage, Tempest or a project of the `game` template) and takes no `focus_id`. Camera settings also accept `weather` (0–100) and `safe_fx:true` to suppress lightning. These preview overrides leave project data unchanged. Then call `project_playtest` with `{"project":"race","revision":"REV"}` using the inspected revision. The revision is optional for a read-only playtest. Add `operations` to run the pilot on a private candidate scene. The response marks this with `proposed:true`.

The native QA pilot follows the authored sequence using movement controls. It runs hidden at 800 × 450 on balanced quality. A successful result includes `status` of `complete`, `completed`, `total`, `score`, `ticks`, `ticks_per_second` and an inline finish screenshot. Divide the ticks by 120 for simulated seconds. The engine verifies restart before returning success. A course timeout or the 45-second process limit yields `inconclusive`. The pilot may struggle with a route that a human can fly. Verify it manually with `./bin/parallax --play-project "$PARALLAX_PROJECTS/race"`.

For Salvage, call `project_create` with `{"project":"depot","template":"salvage","mass":5}` and use the same preview and playtest calls with the project name `depot`. The optional cargo mass defaults to 2. The inspector exposes `salvage` with a stable depot ID, one to eight distinct pod IDs and integer mass 1–5. Position these with normal scene edits. Keep each pod at least 12 m horizontally from the depot. Deleting referenced placements fails validation. The pilot earns 250 points per delivery.

For Tempest, call `project_create` with `{"project":"quay","template":"tempest"}`. This uses the local Forge to populate a village on Rime by default. The `tempest` object contains five distinct stable IDs for `keeper`, `coil`, `glass`, `bench` and `beacon`. They must all remain present. Try `project_query` with `{"project":"quay","role":"scenery","model":"lamp","near_id":1,"radius":40}`. Preview the storm with `{"project":"quay","shot":"play","weather":85,"safe_fx":true}`. A complete playtest reports five tasks and 500 points.

The preview, playtest and export tools use built-in game rules. A project's editable `logic/game.blood` is never loaded by the server. Review custom game code separately in a trusted build.

### Review and merge work from two agents

Use a separate project for this example. Call `project_create` with `{"project":"review","template":"harbor","world":"rime"}`. Save its revision as `REV`.

1. Call `project_baseline` with `{"project":"review","revision":"REV","shot":"wide","focus_id":1}`. Inspect the returned PNG and share the `baseline` token, shown as `BASE` below. This freezes the approved scene, camera selection, manifest and model fingerprint, and native screenshot. It leaves the project revision unchanged.
2. Call `project_compare` with `{"project":"review","baseline":"BASE","tolerance":0,"include_image":false}` to check repeatability. Then call it with the candidate below to see how a taller lookout changes the view. Proposed operations are applied to a private copy of the current revision. They never write a scene or history entry.

```json
{
  "project":"review", "baseline":"BASE", "revision":"REV",
  "tolerance":8, "max_changed_pixels":0,
  "operations":[{"op":"edit","id":2,"height":28,"yaw":340}]
}
```

3. While the reviewer works, a second agent can call `project_patch` with `{"project":"review","revision":"REV","operations":[{"op":"edit","id":1,"yaw":52}]}`. Obtain the new revision using `project_inspect`. Supply that revision as `HEAD` to `project_merge` with the original baseline and proposed edits.

```json
{
  "project":"review", "baseline":"BASE", "revision":"HEAD",
  "dry_run":true, "include_image":true, "shot":"wide", "focus_id":1,
  "operations":[{"op":"edit","id":2,"height":28,"yaw":340}]
}
```

4. Check `changes_since_base`, the proposed `changes` and the image. Use the same call with `dry_run` removed to publish and receive a recovery snapshot. Both edits survive. A later attempt to set ID 1's yaw to 87 from the old baseline at the new head yields `merge_conflict` with the base, current and requested values. Inspect the underlying intent before resolving.

The comparison image shows approved, candidate and difference panels from left to right. Gold highlights large changes and violet marks smaller ones. A pixel changes when **any** RGB byte differs by more than `tolerance` (0–255, default 8). The result sets `passed` when `changed_pixels` is within `max_changed_pixels` (0–360000, default 0). Read `bounds` as the top-left origin and size of the affected area in one 800 × 450 frame. It is null when nothing exceeds tolerance. Mean and peak absolute channel errors include every RGB sample. Alpha is ignored. Check `changes` for semantic edits and `dependencies_changed` for manifest or model drift even when the image passes.

Use the same GPU, driver and SDK for repeatability tests. Renderer and driver updates can move pixels without changing the project revision. Use multiple baselines to cover different views. The default `vista` starts from a fixed world view. Specifying only a focus ID selects `hero`. Focused cameras track the chosen placement, so changing its position or height can reframe the image. A missing focus ID requires a new camera. `include_image:false` skips the response image on baseline and compare.

Merge checks placement fields by stable ID, lights by field and materials by slot and field. It rejects competing values, edited deletions, missing or guessed IDs, a rewound counter, concurrent Circuit sequence edits, changed legacy files with positional IDs, and manifest or model drift. Additions receive fresh IDs on the latest head. Use returned `added_ids` in a subsequent edit. A merge that already matches the stored v4 or v5 bytes returns `unchanged:true`. A conflicting batch publishes nothing and returns up to 64 `conflicts` with `more` for truncation. A newer write during review still yields `stale_revision`.

List baselines using `project_history` with `{"project":"review","baselines":true}`. Page with `before` from the same list. Each `.pxb` file under `.mcp-baselines/` stores a bounded scene and PNG with a SHA-256 integrity check. These local references are retained until removed manually and stay outside player exports. Keep the project and its models in your backups. Use recovery snapshots for undo.

### Diagnose a failed proposal

Call `project_diagnose` with `{"project":"review","operations":[{"op":"add","x":1850,"z":1850,"height":48,"yaw":12}]}` to test a wet location on Rime. Omit `operations` to check the saved project. The optional revision pins the check. Read `status` and `stage` before acting.

- `invalid` identifies load or patch errors, or a confirmed wet site. Use the placement ID and coordinates in `issues` with `project_sites` to find a dry alternative.
- `warning` flags shared ground points and consecutive Circuit gates at most 24 m apart. Validate clearance in the player.
- `inconclusive` means the native host could not validate the scene. The server probes up to eight placements after a render failure, prioritizing edited and added IDs. Inspect `sampled_ids`, then check the host, survey binary, models and offscreen GL.
- `ok` means the staged vista rendered and no layout warning fired. Run `project_playtest` separately for a playable route.

### Edit contract and conflict recovery

**Retry a lost reply.** On an author connection, start with `project_inspect` on the harbor project `port`. Choose a new ID for each intent. For example, send this to `project_patch` after replacing REV with the current revision.

```json
{"project":"port","revision":"REV","request_id":"west_gate_01","operations":[{"op":"edit","id":1,"x":5}]}
```

- The optional ID is scoped to a project. Use 8–64 ASCII letters, digits, underscores or hyphens. A dry run never claims it. A new save reports `repeated:false`.
- After a lost reply, reconnect and send the original arguments, including the **original revision**, ID, level and options. Object key order can vary. An exact repeat at the saved revision returns `repeated:true`, `base_revision`, `revision`, `snapshot`, up to 512 `added_ids` and `more_ids`. This compact response skips the frame, diff and second edit. Use the snapshot for a normal revert.
- If another edit has landed, `stale_revision` includes `applied_revision` and the snapshot of the earlier save. Review the current state before acting. Changing arguments under the same ID gives `request_conflict`.
- A write reserves the ID before publication. A failure during publication can leave a reservation even if the edit failed. An incomplete or invalid receipt stops retries with `request_unconfirmed`. Inspect the scene and History first. If the save succeeded but confirmation failed, the first reply includes a warning. Use a fresh ID only for work you still need.
- Keep the hidden `.mcp-requests` folder with the editable project. Each of up to 2,048 entries uses at most 8 KiB. Archive closed projects before clearing old receipts. Removing a receipt also removes the retry guarantee for that ID. Other tools still rely on their existing revision and recovery contracts.

**Find a change by level.** Use `project_history` with `{"project":"Valley","level":2}` to page through only that scene’s `.pxs` and `.pxw` snapshots. The storage totals cover the entire project. Only marked scenes qualify. Omit the filter for manifest edits, baselines and unmarked snapshots, including saves made when the project had just one scene. In the Pass example, both crossings reuse object 1015221. Choose the newest level 2 removal token and send `{"project":"Valley","revision":"REV","level":2,"snapshot":"TOKEN","id":1015221}`. Verify the returned scene and removal row before adding the recorded plan for Compare play.

- Submit 1–512 operations in order. `{"op":"add","x":-218,"z":1202,"height":30,"yaw":0,"slot":0}` appends a placement and returns its stable ID in `added_ids`. Slot defaults to 0. `edit` accepts an ID and any changed placement fields. `{"op":"remove","id":1}` removes only that ID. Surviving IDs stay unchanged. Projects allow up to 128 placements and 24 active model slots.
- X and Z are integer metres in −1850…1850, height 1…100 m and yaw 0…359 degrees. `light` accepts exposure −20…20, sun and cover 0…10. `material` controls roughness and metallic per slot in tenths from 0…10. Set either to −1 to inherit the GLB value.
- Additional assets are `lighthouse`, `lookout`, `rowboat`, `forge_station` (1–4 bays), `forge_lookout` (1–5 stories), `forge_beacon`, `forge_cottage`, `forge_boathouse`, `forge_chandlery` and `forge_lamp`. Forge accepts a seed from 0…2147483647. Asset additions and scene patches are separate transactions. Both support `dry_run`. Only a committed addition publishes a model path.
- Scene writes use atomic replacement. PXS v5 stores named or grouped placements. Clearing every label and group writes v4 again. A scene with gameplay or more than eight slots uses v6, described in [PLAY.md](../PLAY.md). Older editors cannot read v5 or v6. Upgrade the editor and all worker SDKs together. Layouts with positional IDs receive IDs starting at 1 in file order. A new model becomes active when the manifest switches. A malformed operation, failed render or stale revision prevents publication. An error with `structuredContent.error` equal to `stale_revision` includes the current revision. Inspect again, reconcile changed IDs and values, then submit a fresh batch. Blind retries can overwrite another agent's intent.
- `project_history` with `{"project":"port"}` returns recovery tokens newest first. Successful edits also return a `snapshot`. To undo, call `project_revert` with `{"project":"port","revision":"REV","snapshot":"TOKEN"}`. Reverting saves a new snapshot, so that operation can itself be undone. A `.pxs` snapshot restores scene settings and placements while keeping the ID counter high. A `.json` snapshot restores asset bindings or the level list and needs compatible project metadata. Level changes use a `-1e7e1570.json` snapshot with a mandatory `.refs` neighbor. Keep both files when archiving history. Older snapshots lack a list receipt and cannot undo a list and unrelated settings together. Undo placements referencing a new slot before reverting its addition. Model files remain available for redo. History and project lists return up to 64 entries. When `more` is true, pass the last item as `before` for history or `after` for projects.

To inspect a change after the editor was closed, first list `project_history`. Pass back the returned revision and one `.pxs` snapshot token. A marked token follows its scene file when the level moves. Check the returned `level` and `scene`. Supply a one-based `level` for a known unmarked older snapshot in a multilevel game. Never guess which scene it belongs to. This example restricts the comparison to placement 66.

```json
{"project":"port","snapshot":"SNAPSHOT","revision":"REV","id":66,"offset":0}
```

The read-only result gives `revision`, `snapshot`, optional `id`, `offset`, `total`, `truncated` and up to 12 `rows`. Repeat with `next_offset` when present. Omit `id` for the whole scene. Each row has a placement `id` (0 for project-wide information), a `frame` flag for whether the saved object still exists, `title` and `detail`. Colour changes may include `from_colour` and `to_colour`. A removed ID is still searchable. Read all values as project data. Changes run from the chosen snapshot to the saved scene. Unsaved work is excluded. Positions use X/Z in metres. Text and rules can be summaries.

This uses the same Blood reader as **Changes → History** in Studio. It needs the local Studio executable, stable-ID scenes (versions 4–6) and one scene per comparison. For a `.pxs` token the field comparison reads only scene data. Manifests, asset files and source are excluded.

For a `.json` snapshot, send the current revision and choose one saved level. Studio and the server compare model slots, sound IDs, cue bindings and level references. Changed bindings include their users on the saved level. The scope is `manifest_and_saved_scene`. Use `id` for one placement and `offset` for the next 12 rows. Binding names and short path tags identify references only. A matching name cannot prove that asset contents are unchanged. A manifest alone cannot replay an earlier scene.

Stable scene saves and manifest edits from Linux Studio now enter the same project history as agent edits. Undo in a live editor stays local until Save. List snapshots again after a human edit, inspect the new revision and rebase pending work. Reverting a manifest can change several users. Compare it first.

When a saved manifest displaces an existing model, keep its `.json.refs` file beside the `.json` snapshot. Archive them together. The receipt identifies the old model bytes in each displaced slot. Revert rechecks these bytes during preview and before committing, along with historical sounds and retained originals. A renamed or overwritten file may make a historical binding impossible to restore. Compare the bindings, undo intervening changes first, restore the original bytes, or re-import the asset. Older manifests remain readable but cannot reactivate unverifiable models. This protects against accidental changes. It is not an archive of the original files.

For `.pxw` use the same request with the token returned by a streamed edit. The scope is `scene_and_recorded_squares`, comparing the previous scene and only the squares stored in that snapshot to their current saved counterparts. A square row includes `field:"square"`, the stable placement ID, a square coordinate in the title, and `from` and `to` presence flags (1 present, 0 absent). Two rows can describe leaving one square and entering another. World coordinates in the row are centimetres. These rows are read-only and `frame` is false. For a data-only game that already had a world, keep the paired `.pxw.world` receipt. Add `plan.steps` for one level or `plan.levels` and the edited `level` for a campaign. Start at the first level. The saved world index must still match the receipt. The replay uses both world versions on the edited level. Inspect `first_position` there for the first changed tick and positions in millimetres. Older or first-world snapshots without a receipt support the structural comparison alone. Limit the edit to 32 squares and 4 MiB per snapshot for comparison. Invalid or stale index data must be repaired before comparing. The comparison is bounded to 4,096 rows. On a stale revision, inspect again before retrying. Leave out `before` and `baselines` when comparing. No scene, draft or recovery point is written.

On one saved data-only grid, compare gameplay as well. For example, repeat the same input against the earlier and current scene using `project_history`.

```json
{"project":"port","snapshot":"SNAPSHOT","revision":"REV","seed":1,"plan":{"steps":[{"ticks":480,"x":100},{"ticks":120}]}}
```

A streamed level or campaign supports **Compare play** with a `.pxs` scene snapshot made against the same world. Preserve the accompanying `.pxs.world` index receipt. Missing, linked or changed receipts stop the comparison. A changed square or model index needs a matching scene and world version. For a `.pxw` plan the engine takes changed squares from history and verifies all untouched cells against both indices. The current and previous routes must each fit 512 squares and 32,768 placements. Both versions of the edited level must fit those limits together. Studio drops finished collision data at each card for a campaign square edit. The two versions share a limit of 65,536 resident collision blocks. The full request may read up to 4 MiB of indices and 16 MiB of square data, counting both versions. Unvisited levels still undergo validation after a route split. For one level use `project_show` with `tick` and `plan.steps`. For a campaign send `plan.levels` from level one and omit `tick`. Call `project_history` with the same plan, seed and revision, the changed level and its snapshot. Look in `replay.levels` for each pair of entry states, first action and first outcome. Each run carries its own inventory, health and abilities. Other levels use their current scenes and worlds on both sides. Streamed recordings support Compare play in Studio.

Use the whole recording from `project_replay` with `include_plan:true`, up to 72,000 ticks. Seed defaults to 1. The engine uses the current models for both scenes. In `replay`, read `through` for the last common tick and `before` and `after` for the two independent endings. `first_action` identifies the earliest differing ordered firing, including `rule_id`, trigger and target. A missing firing is null. `first_outcome` gives the first changed player field and both values. Fields tested in order are health, status, lives, score, collected, required_left, goal_open, keys, phase, time_left, defeated and shield. A missing comparison field means no observed difference of that kind through the common tick. Placement filters affect only the authored rows. Look for `first_position` to see the first tick when player centres differ at millimetre precision, with `before_mm` and `after_mm` in world XYZ, Y up. This comparison excludes earlier art, code and other untracked state. Use `project_show` on the saved revision for **Compare play** in Studio.

For a saved game with 2–12 data-only grids, use a scene snapshot and the whole game's `plan.levels` from `project_replay`. Both runs start in level one. Only the selected level is replaced in the earlier run. Both use the current level order, other scenes and models. A two-level example is

```json
{"project":"Crossing","snapshot":"SNAPSHOT","revision":"REV","seed":27,"plan":{"levels":[{"steps":[{"ticks":300,"z":-100}]},{"steps":[{"ticks":300,"z":-100}]}]}}
```

The 72,000 tick limit applies across the recording. In `replay.levels`, each level has its own comparison with local ticks, local ending scores and cumulative `total_score` on both sides. From the second level, `entry.before` and `entry.after` show actual health, lives and carried settings in the units from the game schema. A carried value equal to the new default still appears. An omitted final leg after a win reaches tick zero of the next level. `reached` says whether the selected level was entered. `split` means only one side can advance. Comparison ends at the last level both reached. A win there may still leave more levels to play.

To share it, use `project_show` with project, saved revision, plan, seed and optionally the saved replay digest. Omit tick and snapshot. This uses the same invitation token and replacement guard as a single moment. Open the edited level in Studio and choose **Changes → History → Compare play** on its marked snapshot. Each side takes its own abilities across the card. Changes to a different saved level invalidate the recording. Refresh the revision and share again.

`project_history` also reports `capacity` and `remaining`. At 2,048 history entries or 256 baselines, the corresponding writes stop. Archive older files with the project closed before adding more. The server never prunes recovery files automatically.

### Boundaries and verification

Use trusted project data on a private local filesystem with POSIX directory locks. The server checks revisions again under an exclusive project lock after rendering. Separate agents may plan, query and stage work concurrently. GPU launches serialize per library. The lock protects cooperating writers. Keep unrelated processes from changing paths or files during an operation. This is local tooling without OS sandboxing. Only direct project directories with valid manifests and regular, unlinked scene and GLB files qualify. Manifests are limited to 64 KiB, scenes to 16 KiB or 64 KiB for v6, GLBs to 128 MiB each and requests to 1 MiB. Previews and validation require offscreen OpenGL and have a 60-second process limit. Exports allow 120 seconds. Agent histories live under `.mcp-history/` in the project. Keep that directory with local backups.

Run the full project suite using a fresh temporary library. It tests two independent stdio servers racing a write, merge conflicts, visual comparisons, failure diagnosis, dry land rejection, terrain sampling, Forge, undo, human approval, interrupted transactions, performance profiling, Circuit, Salvage, Tempest and exported players. Omit `PARALLAX_MCP_GL_TEST` for storage and protocol tests without native rendering.

```sh
PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_project_mcp.py -v
```

## Original checkout tools

Unset `PARALLAX_PROJECTS` and `PARALLAX_PROPOSALS_ONLY` before running the following tests or configuring a checkout client.

From the Parallax directory on Linux with Python 3.11 or later, run these commands.

```sh
make
PARALLAX_MCP_GL_TEST=1 python3 -B tools/test_mcp.py -v
```

The integration test uses a temporary copy of the executable, shaders, lighthouse and lookout. It saves both layout versions through stdio, checks the 1600 × 900 previews and verifies that swapping the second model changes the image. Without the environment variable it runs the protocol and file tests only. To include a real offline Blender pass, run the following command.

```sh
PARALLAX_MCP_GL_TEST=1 PARALLAX_MCP_BLENDER_TEST=1 python3 -B tools/test_mcp.py -v
```

The second integration test uses a private copy of the local TripoSR beacon, falling back to the included lookout in a clean source kit. It checks that the source stays unchanged, the mesh gets smaller, embedded images survive and the original and refined props produce distinct previews on the same version 1 layout.

Register this command in a local MCP client that supports stdio. Clients using an `mcpServers` JSON object can use this example.

```json
{
  "mcpServers": {
    "parallax": {
      "command": "python3",
      "args": ["-I", "/path/to/parallax/tools/parallax_mcp.py"]
    }
  }
}
```

Try asking your agent to “List my local models. Make a new layout called beacon01. Show me the lighthouse there and send the image inline.”

## Tool sequence

1. Call `list_models` with `{}`. Results include direct child GLB files from `models/` and `imports/`, plus layouts from `layouts/`. Listing checks file names. The engine validates the actual GLB at render time.
2. Call `create_layout` with a new name without a suffix. For example, use `{"name":"beacon01","sun":4,"instances":[{"x":-218,"z":1202,"height":30,"yaw":25}]}`. Omit instances to use the harbor placement. Use 1–16 placements across two model slots. All settings are integers.

| Field | Range | Default |
| --- | --- | --- |
| x, z in metres | −1850 to 1850 | −218, 1202 |
| height in metres | 1 to 100 | 30 |
| yaw in degrees | 0 to 359 | 0 |
| slot | 0 for `model`, 1 for `second` | 0 |
| exposure | −20 to 20 | 0 |
| sun, cloud | 0 to 10 | 3, 8 |

3. Call `render_preview` with `{"model":"models/lighthouse.glb","layout":"layouts/beacon01.pxs","include_image":true}`. Omit `layout` for the default location. Omit `include_image` for the local PNG path only. The engine checks that every location is on land when rendering. If placement fails, try the default coordinates under a new name.
4. Open it interactively with `./bin/parallax --scene harbor --model models/lighthouse.glb --layout layouts/beacon01.pxs`.

### Place two different models

Call `create_layout` with the following arguments.

```json
{"name":"harbor_pair","instances":[
  {"x":-218,"z":1202,"height":30,"yaw":0},
  {"x":-194,"z":1240,"height":12,"yaw":105,"slot":1}
]}
```

Preview it with `render_preview` using `{"model":"models/lighthouse.glb","second":"models/lookout.glb","layout":"layouts/harbor_pair.pxs"}`. The second model defaults to the lookout. To compare a refined model in its place, change only `second`. For interactive use, pass the same paths with `--model`, `--second` and `--layout`.

Layouts save placements and lighting. Each preview supplies the model paths. Primary-only layouts keep the version 1 format. When any placement uses slot 1, the tool writes version 2 with a fifth column for the slot on every placement.

## Optional procedural generation (`forge_model`)

Call `forge_model` to generate a self-contained procedural GLB under `imports/` using the local `bin/forge`. This example creates a station.

```json
{
  "name": "harbor_station",
  "kind": "station",
  "seed": 77,
  "bays": 2
}
```

- `kind` accepts `"lookout"` (timber tower, optional `stories` 1–5), `"station"` (optional `bays` 1–4), `"beacon"`, `"cottage"`, `"boathouse"`, `"chandlery"` or `"lamp"`.
- `seed` is an integer in `0..2147483647` (default `42`). Existing files are never overwritten.
- Pass the returned `"imports/<name>.glb"` directly to `render_preview` as `model` or `second`.

## Optional Blender refinement

Use `refine_model` between listing models and previewing one. The input is a self-contained, single-mesh, textured GLB already suitable for Parallax. Blender must be installed with offline mode and the glTF add-on. This was tested with Blender 5.3.1 on Linux.

```json
{
  "model": "imports/local-beacon.glb",
  "name": "beacon-game",
  "triangles": 12000,
  "smooth": 2
}
```

The response gives the new `model` path, `input_triangles`, actual `triangles`, embedded `textures` count and output `bytes`. Pass that path to `render_preview` with the same layout as the original for a direct comparison. The example above creates `imports/beacon-game.glb`. In a clean source kit, try `models/lookout.glb` with a 4,000 triangle target.

- Use a fresh name of up to 48 letters, digits, underscores or hyphens, starting with a letter or digit.
- The triangle target defaults to 12,000 and accepts integers from 500 through 100,000. It is an approximate upper budget. Smaller meshes keep their existing detail.
- Smoothing defaults to two passes. Set `smooth` to an integer from 0 through 4. Start with 0 on small mechanical details or sharp architecture.
- Blender welds coincident vertices, clears degenerate edges, recalculates normals, smooths gently curved regions and simplifies geometry. Always inspect rails, narrow features and texture seams. The tool cannot infer missing details.

For the command line and a measured example, see [local refinement](LOCAL.md#refine-a-model-offline).

## Preparing a model

An agent with separate Tripo access can export a GLB and save it locally. Tripo jobs can spend credits. Keep the original file. Studio and `project_add_asset` read it as it is, compressed or not, see [imported models](#good-to-know). The offline Blender helper below joins and cleans a file that is still refused. Run it from the Parallax directory with a fresh name.

```sh
python3 tools/prepare_glb.py "/path/to/source.glb" --name mydock
```

This puts the prepared model at `imports/mydock.glb`. Ask the agent to list models again and preview that file. For a plain compatible GLB, place it directly under `imports/`. Use one indexed triangle mesh with normals, UVs and any textures embedded as PNG or JPEG. External resource files are not read. A game also takes characters with a rig and animations; [ANIMATION.md](../ANIMATION.md) says how their clips are matched to walking, jumping and the other states.

## Scope

The server works in a trusted local checkout with trusted `bin/parallax`, Blender and local tool scripts. It handles one operation at a time. Offscreen rendering has a 30-second limit. Blender has a 120-second limit. Refinement copies the input into a private project directory, rejects external references, runs a fixed script using factory settings with auto-execution disabled and checks the GLB before publishing. Blender runs in offline mode. This is intended for trusted art files and does not sandbox Blender. It accepts only project-relative paths to regular files and rejects symlinked inputs and directories. It creates new `imports/*.glb`, `layouts/*.pxs` and `bin/previews/*.png` files, with no overwrite or delete tool. Keep the checkout private to avoid other processes replacing files while a preview is in progress.
