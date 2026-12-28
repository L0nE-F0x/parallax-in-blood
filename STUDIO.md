# Project Hub and Scene Workbench

Run `make all` from the SDK root, then start `./bin/parallax`. Choose **Enter Parallax** on Welcome to open the Project Hub. After the first visit, the Hub opens directly when the app can save preferences. **Welcome** in its top bar brings the start screen back. Press **N** or **O** on either screen to create or open a project.

## Build a first scene

1. Press **N**, type `Blockout` and press **Enter**. You get an empty, metre-spaced construction grid. A project name in the Hub starts with an ASCII letter and takes up to 35 letters, digits or underscores. Creating and building projects requires Python 3.11+. Set `PARALLAX_PYTHON` to choose a local interpreter.
2. Click **Cube** in the Shapes tray to place the first object at the origin. Drag **Wall** into the viewport to place it under the pointer. Objects snap to whole metres. **Esc**, focus loss or release over another panel cancels the drag. **Ctrl+Z** removes the wall in one step. **Ctrl+Y** restores it.
3. Click an object or its row in the Outliner. **B** frames the selection. Right-click the grid or dry land to move it. Click a handle to nudge X, height or Z. Drag a handle to preview, then release to commit one edit. Shift snaps in 5 m steps. **Esc** or focus loss restores the original placement.
4. Try **F5** to play and press it again to pause or resume. **Enter** lands or takes off. **J** jumps on foot. **Esc** stops play and restores the scene, camera, selection, clock and history, including unsaved edits. Grid play is silent. Island projects also support weather, sound and **G** to throw a crate in free play. **F3** shows CPU and delayed GPU timing. CPU wall time includes presentation waits.
5. Save with **Ctrl+S**, return to the Hub with **Esc**, then reopen your project. **Build** exports the saved scene into a fresh `builds/<name>-<timestamp>/` directory in the project. Launch `bin/<name>` there. Keep the entire export together. It includes the project data, GLBs, shaders, atlas and notices. The native player needs the build platform, SDL3 and OpenGL 4.1 or later.

## Grid dimensions and limits

The grid has a flat floor at Y = 1 m. Object centres can range from −1850 to 1850 m on X and Z. Each starter shape is a local, generated GLB. Dimensions below use X × Y × Z in metres at the initial editor height.

| Slot | Shape | Dimensions |
| --- | --- | --- |
| A | Cube | 1 × 1 × 1 |
| B | Wall | 4 × 2 × 0.25 |
| C | Pillar | 1 × 3 × 1 |
| D | Ramp | 2 × 1 × 3 |
| E | Slab | 4 × 1 × 4 |

Height scales the whole model between 1 and 100 m tall. Objects sit on the floor. The ramp rises toward local +Z, but its collider is an oriented box, so walking on it won't follow the slope. **I** checks a placement's [footprint and approach](SITE.md). The grid supports free play and holds up to 128 placements across eight static model slots.

## Appearance and agent setup

Press **F1** on Welcome or in the Hub for five stops around the project library. Press it again while editing for six different stops around the Workbench. The tour points to each live control and blocks background edits. Use arrows to move, number keys to jump, Home or End to skip, Enter or Space to advance and finish, and Esc to leave.

Use **Ctrl+K** to find an action by name. Welcome and the Hub also search the current library, including projects on other pages, up to the existing limit of 64. Type a few letters, choose a row with the mouse or arrow keys and press Enter. Ctrl+Backspace clears the query. Esc cancels. While editing, try `camera`, `site` or `guided tour`. Hover over **Assign** and **Swap** for help before changing a model.

Open **Settings** with **Ctrl+,**. Choose **Ink** (dark, default) or **Proof** (light) from **Theme**. **F12** switches instantly. Set **Show Welcome at startup**, adjust editor look sensitivity from 25% to 200%, invert vertical look or copy the project library path. The camera and palette settings leave play controls, scene files, lighting and undo history intact. **About** shows the running versions. **Updates** checks for a writable installation folder and trusted local key before enabling the signed file chooser. It makes no online checks.

To persist these settings in a Linux source build, run `mkdir -p .studio` in the SDK root and start with `PARALLAX_HOME="$PWD/.studio" ./bin/parallax --hub`. The installed launcher supplies its own home. Preferences are local to that installation. Without a writable home they last for the session. Set `PARALLAX_THEME=proof` or `PARALLAX_THEME=ink` to preview a theme temporarily. See [local releases](PORTABILITY.md) for updates.

In the Hub or editor, **F2** opens **Connect agents**. With a local project library in place, **C** copies a proposal-only MCP configuration. Merge the entry into your client, reconnect and try the [first grid proposal](tools/MCP.md#propose-a-cube-from-the-editor). Review pending changes with **F4**. The editor leaves client files untouched.

## Landscapes and samples

**Explore samples** reveals the live island preview. To create your own island project, select **Browse templates** in New project. **Tab** opens the chooser and cycles templates. Use **←/→** to choose Cape Aster, Rime Sound or Ember Cay. Inside the chooser **F2** switches between [Cinematic and Classic](CINEMATIC.md). **Return to empty grid** resets the template choices.

**Empty land** starts an island with zero placements. Harbor starts with a lighthouse and lookout. [Circuit](GAMEPLAY.md) creates a five-gate flight and [Salvage](SALVAGE.md) adds suspended cargo. [Tempest](TEMPEST.md) generates a village with a repair mission on Rime Sound by default.

## Models and materials

Use the **Shapes** tray on a grid or **+ Add** under an island model. **Assign** changes the model on the selected placement. Use the Inspector for rotation, sun, island cloud cover, exposure, roughness and metallic. Each material change affects **every placement using that slot**. Decrement below zero to restore the source GLB value.

**Swap** or **Import** replaces a slot with a static indexed GLB 2.0. Dropping a GLB targets the selected slot, or A if empty. **+ Import GLB** and **+ Forge station** append a new slot. Forge generates a two-bay station in Blood. Confirm with **Add model** or **Replace**, then browse the tray or island asset pages. **Esc** cancels.

**Replacing a slot saves the new reference immediately.** All instances using that slot change together, including those in undo history. Undo and Discard operate on scene edits only. The source model is preserved, and importing a duplicate name creates a new file. Unsupported geometry or an invalid embedded texture leaves the active model in place. Save before switching projects. [MCP clients](tools/MCP.md) can author the same saved project using revision checks. Between edits, the workbench checks the scene and manifest every 750 ms. **Ctrl+O** reloads changes, asking before discarding unsaved edits. Reopen from the Hub if the game type, terrain or look changes.

## Review agent proposals

From Edit mode in a saved project open **Agents** or **F4**. The editor reads a local proposal queue via the trusted SDK and renders two offscreen views. Use **1**, **2** and **3** for Saved, Proposed and Difference. The heat map highlights pixels whose largest RGB channel change exceeds 8. A camera can miss an edit, so read all operations. **Page Up** and **Page Down** page through the list. Left and right switch proposals. **R** refreshes. **Esc** closes the panel.

**Approve** writes a recovery snapshot and reloads the saved scene. Save or undo your own changes first. A stale revision requires a fresh review. A proposal marked **rebased** was rendered on top of compatible changes to the saved project. Conflicting proposals can only be rejected. **Reject** removes a pending proposal, leaving scene bytes alone. The two decision buttons require an explicit click. The tool rechecks the token and exact revision under lock. Approval records and unsaved local edits have different recovery paths. For an approved change use MCP history and revert. For unsaved edits use editor Undo or a compatible F10 draft.

This panel requires Python 3, a local SDK with the host in `bin/` and POSIX directory locks. The saved preview renders independently of the viewport and editor camera. Review does not start a game from an untrusted project script. See [MCP](tools/MCP.md) for client permissions and the local demo.

## Controls

| Task | Input |
| --- | --- |
| Open existing project | **O** or Open in Hub, then select `parallax.json`. Dropping the manifest also works. |
| Check a site | **I** toggles the [footprint and entrance report](SITE.md). Move, rotate or resize the selection to update it. **F8** gives a plan view. |
| Preview without saving | **Enter** in Hub or `--editor` opens the Harbor sandbox. |
| Fly and look | Hold **WASD**, climb or descend with **E/C**, drag the left mouse button. |
| Select and reframe | Click, **Tab** cycles, **B** focuses, **V** toggles wireframe. |
| Camera presets | **F6** Hero, **F7** Wide, **F8** Plan and **F9** Vista. Vista frames the landscape or a fixed grid view aimed at the origin. |
| Place and adjust | **Insert** adds A, **Shift+Insert** adds B, **N** duplicates, **T** switches slots, **Delete** removes. |
| Transform | Arrows move 1 m, **1/2** turn 15°, **3/4** scale height. Shift increases move and turn steps to 5 m and 45°. |
| Edit history | **Ctrl+Z** undoes, **Ctrl+Y** redoes. Save with **Ctrl+S** and reload with **Ctrl+O**. |
| Play and inspect | **F5** plays, pauses or resumes. **Esc** or **Shift+F5** stops. **Enter** lands or takes off, **J** jumps, **M** toggles sound on islands. |
| Exit | **Esc** returns from editing to Hub, then closes the Hub. Confirm before discarding a modified scene. |

## Storage and compatibility

The library scans up to 64 child projects in `projects/` beside the engine's `bin/`. Set `PARALLAX_PROJECTS` to an absolute writable directory to share projects between installed versions. **Open** also works for projects elsewhere. The release kit leaves projects, saves, imports and generated builds out. Back them up separately.

`parallax.json` schema 1 requires a project name, matching engine and Blood pins, and relative `scene`, `model` and `second` paths. New projects also record `world`, `look` and optionally `play`. Legacy manifests with missing fields retain Aster, Classic and free exploration. Newly created blank projects explicitly select `grid` and Cinematic. Additional model references use consecutive keys `asset2` through `asset7`. Model slots, transforms and material values use zero-based indices. The workbench labels slots A through H.

- The manifest is limited to 64 KiB, scenes to 16 KiB and each GLB to 128 MiB. Embedded PNG/JPEG textures have a limit of 8192 pixels per axis and 16,777,216 pixels per image. The set of RGBA8 material textures has a 768 MiB budget including mip levels. During reload the old set stays resident until the new one is ready. Mesh buffers, framebuffers, decode memory and driver overhead are separate.
- A project holds up to 128 placements of eight static models. Free exploration allows zero placements. Circuit requires two or more. Salvage references one depot and 1–8 pods by stable ID. Tempest binds five distinct IDs to the keeper, two supplies, workbench and beacon. Keep those placements when editing. Height is measured from terrain in metres. The hierarchy remains a flat list.
- **Back up projects before migration.** The editor reads v1, v2 and v3 and saves v4. Its first line is `PARALLAX 4`. Line two stores exposure, sun, cloud, the next positive entity ID and eight roughness/metallic pairs. Values are tenths from 0 to 10, or -1 to inherit a GLB value. Each following row stores X, Z, height, yaw, slot and a unique stable ID. IDs survive reordering and undo. Older hosts cannot read v4. The sample inspector's island saves and mission checkpoints stay separate.
- The editor rejects symlinked project file references and parent traversal. Save checks the loaded manifest and scene bytes before atomic replacement. POSIX directory locks coordinate Studio, player builds and MCP. The editor expects model files to stay immutable. Use the import controls to replace a reference. Independent filesystem writers and platforms without these locks need single-writer discipline. Build checks source generation and contents again after the smoke render.

## Recover after an interruption

Interactive project edits maintain a local `.parallax-draft` beside the manifest. Leave the file in place when reopening after a crash. The Workbench shows the saved scene first. Press **F10** on a clean scene to recover the draft, then inspect it. Press **Ctrl+S** to save or **Ctrl+Z** to return to the saved scene. Invalid game bindings can be repaired in the editor before Play or Save.

The [draft](recovery.blood) holds the exact saved manifest and scene followed by a complete v4 edit. A project directory lock coordinates local writers. A stale, symlinked, oversized or incomplete draft fails closed. A new session leaves a prior draft untouched until explicit recovery. Save, undo to a clean state and confirmed discard retire the session's own matching draft. A busy project can delay the update. On an external conflict, preserve a separate copy of the draft and the project before resolving it. There is one draft per project. A second editor should use a separate copy.

Drafts include placements, materials and lighting. They omit history, camera, running game state and asset bytes. Imports still update the manifest immediately. Keep backups of models. Players, hidden previews, the Hub, in-memory samples and captures do not write drafts. The Linux SDL regression terminates a private editor without cleanup, relaunches it and checks F10, undo and saved bytes.

## Command line

Use fresh destinations for new projects and exports. Add `--world aster` to the first command for an empty coast or `--template harbor` for the two-object sample.

```sh
python3 -I -B tools/px.py new projects/tideline
./bin/parallax --project projects/tideline
./bin/parallax --play-project projects/tideline
python3 -I -B tools/player.py projects/tideline --out bin/tideline-export
./bin/tideline-export/bin/tideline
```

Build packages the native scene host and only the declared data. It runs a hidden capture before publishing the folder. Project source files never execute when opening or exporting a scene. The separate generated Blood application in `main.blood` exercises the vendored SDK and builds independently using `blood build --release tideline.main -o tideline` from the project with the pinned compiler. To compile custom game rules, use the separate [trusted build path](GAMEPLAY.md).

Exports omit editor-only manifest extensions. A manually authored display name with spaces, punctuation or a reserved Windows device name gets a portable `scene_player` executable.

Use `make studio-test` for the workbench replay, export relocation and isolated Linux SDL flow. Use `--frames N` only for automated runs. It exits at the chosen frame without a save prompt. [Portability](PORTABILITY.md) covers local installation, signing, project upgrades and rollback. [Sample controls](GUIDE.md) covers the original exploration and rescue applications.

The **Built by ApexForge** footer opens [ApexForge](https://ame-apexforge.org/) in the system browser when you press and release the left mouse button over the link. Drag off or switch focus to cancel. Standalone Circuit, Salvage and Tempest players show the same link when paused or complete. Playing and launching a project work offline.
