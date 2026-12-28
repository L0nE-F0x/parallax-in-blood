# Parallax tools for local agents

Use one local stdio server per agent. Set `PARALLAX_PROJECTS` for a shared project library. Leaving it unset selects the original five checkout tools for models, Blender and layouts. These modes are separate. Neither starts a network listener, calls Tripo or needs an API key.

## Propose a cube from the editor

1. Build the SDK with `make all` on Linux. Open the Hub with `./bin/parallax`. Press **N**, type `Blockout`, then press **Enter**. The empty grid has five generated models. Use a dedicated local project library with no symlinked components.
2. In the Hub or editor, press **F2**, then **C** to copy the MCP settings. Merge the `parallax` entry under your client's `mcpServers`. If your client uses a different format, copy the command, arguments and environment into its stdio settings. Restart the client. Studio leaves your client's files alone.
3. Ask the agent to call `project_list` and then `project_inspect` with `{"project":"Blockout"}`. Replace `REV` below with the returned revision and call `project_propose` once.

```json
{
  "project": "Blockout", "revision": "REV",
  "author": "Layout", "task": "Place a metre cube at the origin",
  "operations": [
    {"op":"add", "x":0, "z":0, "height":1, "yaw":0, "slot":0}
  ]
}
```

4. Open **F4** in the saved project. Compare **1** Saved, **2** Proposed and **3** Difference. Check the operation and click **Approve** or **Reject**. The copied configuration sets `PARALLAX_PROPOSALS_ONLY=1`. Agents using that connection can inspect and propose. Creating projects or directly committing edits requires other permissions. Separate shell and filesystem access remains unchanged.

Grid proposals default to **Vista**, a fixed camera aimed at the origin. This keeps the view stable when geometry changes. For a distant object, give a `focus_id` that exists both before and after the edit and omit `shot` to use a relative Wide view. A moving camera can also produce pixel differences. Read the operations even when the preview looks unchanged.

## Try the local team workflow

Build the SDK, then use an unused output path from its root on Linux.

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

Every client points to the same library and SDK. A trusted project server exposes 21 project tools. To require human approval for scene changes, use the limited worker configuration below. It cannot access checkout imports, select arbitrary paths, execute project scripts or compile project sources. Only the trusted SDK's fixed programs run. A blank or invalid library setting fails closed.

### Queue a scene edit for a human reviewer

For a supervised team, create the project once with a trusted server or use this command from the SDK root, with `PARALLAX_PROJECTS` set as above.

```sh
python3 -I -B tools/px.py new "$PARALLAX_PROJECTS/fjord" --template harbor --world rime
```

Give each worker the same library and set `"PARALLAX_PROPOSALS_ONLY": "1"` in its MCP `env`. Workers get 13 read-only tools and `project_propose`. This hides and rejects direct scene changes, project and baseline creation, asset additions, export, merge and revert. A missing library in this mode exposes no tools. Only the local editor and review command can approve or reject proposals. The setting limits calls on that MCP connection. A worker with separate shell or filesystem access still has the operating system permissions of its account. Author labels identify work by convention and are unauthenticated.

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

### Search a level and check its frame budget

`project_query` filters by role, slot and case-insensitive model path fragment. Roles include `scenery`, `gate`, `pod`, `depot`, `keeper`, `coil`, `glass`, `bench` and `beacon`. Gate and pod results include a one-based order. Add `x`, `z` and `radius` in metres, or `near_id` and `radius`, for a horizontal centre-to-centre search. The latter excludes its own origin. Results sort by distance and stable ID for spatial queries, otherwise by scene order. `count` is the number of matches before `limit` (1–128). Placements report model height. Use `project_sites` to inspect terrain elevation and relief.

Call `project_audit_site` with `{"project":"fjord","revision":"REV","id":2}` to check a placement and its local +Z approach. The Blood survey measures the rotated model footprint and an 8 × 2 m approach over actual terrain triangles. For each area check `low`, `high`, `grade`, `flooded`, `steep`, `blocker` (zero or the lowest intersecting ID) and `clear`. Set `length` (1–48 m) and `width` (1–20 m) in whole metres. Optional `operations` apply in a temporary copy, including for proposal-only workers. Use the inspected `next_id` for a proposed addition. Check the [worked example and placement limits](../SITE.md) before interpreting the result. This query needs `bin/survey` and has a 30-second process limit. It leaves project files, history and proposals unchanged.

Call `project_profile` with the inspected revision. To test proposed edits privately, pass the same `operations` array as in the proposal. For a queued edit, copy the operations, camera fields and current revision from `project_review`.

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

1. Call `project_list` with `{}`, then `project_create` with `{"project":"port","template":"harbor"}`. Use a fresh directory name with 1–127 ASCII letters, digits, underscores or hyphens, starting with a letter. A name alone, such as `{"project":"blocks"}`, creates an empty grid. Its unplaced slots 0–4 are cube, wall, pillar, ramp and slab. See [grid dimensions](../STUDIO.md#grid-dimensions-and-limits). For a playable route, try `{"project":"race","template":"circuit","world":"rime"}`. Circuit checkpoints follow placement order and require at least two placements. Only `blank` accepts `grid`, its default world. Choose `aster`, `rime` or `ember` explicitly for an empty island. Other templates choose Aster by default, except Tempest which chooses Rime. Looks are `cinematic` (default) and `classic`.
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

Create the `race` example above. Call `project_preview` with `{"project":"race","shot":"play"}` to see the player's start view and HUD. This camera requires Circuit, Salvage or Tempest and takes no `focus_id`. Camera settings also accept `weather` (0–100) and `safe_fx:true` to suppress lightning. These preview overrides leave project data unchanged. Then call `project_playtest` with `{"project":"race","revision":"REV"}` using the inspected revision. The revision is optional for a read-only playtest. Add `operations` to run the pilot on a private candidate scene. The response marks this with `proposed:true`.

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

4. Check `changes_since_base`, the proposed instances and the image. Use the same call with `dry_run` removed to publish and receive a recovery snapshot. Both edits survive. A later attempt to set ID 1's yaw to 87 from the old baseline at the new head yields `merge_conflict` with the base, current and requested values. Inspect the underlying intent before resolving.

The comparison image shows approved, candidate and difference panels from left to right. Gold highlights large changes and violet marks smaller ones. A pixel changes when **any** RGB byte differs by more than `tolerance` (0–255, default 8). The result sets `passed` when `changed_pixels` is within `max_changed_pixels` (0–360000, default 0). Read `bounds` as the top-left origin and size of the affected area in one 800 × 450 frame. It is null when nothing exceeds tolerance. Mean and peak absolute channel errors include every RGB sample. Alpha is ignored. Check `changes` for semantic edits and `dependencies_changed` for manifest or model drift even when the image passes.

Use the same GPU, driver and SDK for repeatability tests. Renderer and driver updates can move pixels without changing the project revision. Use multiple baselines to cover different views. The default `vista` starts from a fixed world view. Specifying only a focus ID selects `hero`. Focused cameras track the chosen placement, so changing its position or height can reframe the image. A missing focus ID requires a new camera. `include_image:false` skips the response image on baseline and compare.

Merge checks placement fields by stable ID, lights by field and materials by slot and field. It rejects competing values, edited deletions, missing or guessed IDs, a rewound counter, concurrent Circuit sequence edits, changed legacy files with positional IDs, and manifest or model drift. Additions receive fresh IDs on the latest head. Use returned `added_ids` in a subsequent edit. A merge that already matches the stored v4 bytes returns `unchanged:true`. A conflicting batch publishes nothing and returns up to 64 `conflicts` with `more` for truncation. A newer write during review still yields `stale_revision`.

List baselines using `project_history` with `{"project":"review","baselines":true}`. Page with `before` from the same list. Each `.pxb` file under `.mcp-baselines/` stores a bounded scene and PNG with a SHA-256 integrity check. These local references are retained until removed manually and stay outside player exports. Keep the project and its models in your backups. Use recovery snapshots for undo.

### Diagnose a failed proposal

Call `project_diagnose` with `{"project":"review","operations":[{"op":"add","x":1850,"z":1850,"height":48,"yaw":12}]}` to test a wet location on Rime. Omit `operations` to check the saved project. The optional revision pins the check. Read `status` and `stage` before acting.

- `invalid` identifies load or patch errors, or a confirmed wet site. Use the placement ID and coordinates in `issues` with `project_sites` to find a dry alternative.
- `warning` flags shared ground points and consecutive Circuit gates at most 24 m apart. Validate clearance in the player.
- `inconclusive` means the native host could not validate the scene. The server probes up to eight placements after a render failure, prioritizing edited and added IDs. Inspect `sampled_ids`, then check the host, survey binary, models and offscreen GL.
- `ok` means the staged vista rendered and no layout warning fired. Run `project_playtest` separately for a playable route.

### Edit contract and conflict recovery

- Submit 1–128 operations in order. `{"op":"add","x":-218,"z":1202,"height":30,"yaw":0,"slot":0}` appends a placement and returns its stable ID in `added_ids`. Slot defaults to 0. `edit` accepts an ID and any changed placement fields. `{"op":"remove","id":1}` removes only that ID. Surviving IDs stay unchanged. Projects allow up to 128 placements across eight active model slots.
- X and Z are integer metres in −1850…1850, height 1…100 m and yaw 0…359 degrees. `light` accepts exposure −20…20, sun and cover 0…10. `material` controls roughness and metallic per slot in tenths from 0…10. Set either to −1 to inherit the GLB value.
- Additional assets are `lighthouse`, `lookout`, `rowboat`, `forge_station` (1–4 bays), `forge_lookout` (1–5 stories), `forge_beacon`, `forge_rowboat`, `forge_cottage`, `forge_boathouse`, `forge_chandlery` and `forge_lamp`. Forge accepts a seed from 0…2147483647. Asset additions and scene patches are separate transactions. Both support `dry_run`. Only a committed addition publishes a model path.
- Each scene change writes PXS v4 by atomic replacement. Older layouts receive IDs starting at 1 in file order. A new model becomes active when the manifest switches. A malformed operation, failed render or stale revision prevents publication. An error with `structuredContent.error` equal to `stale_revision` includes the current revision. Inspect again, reconcile changed IDs and values, then submit a fresh batch. Blind retries can overwrite another agent's intent.
- `project_history` with `{"project":"port"}` returns recovery tokens newest first. Successful edits also return a `snapshot`. To undo, call `project_revert` with `{"project":"port","revision":"REV","snapshot":"TOKEN"}`. Reverting saves a new snapshot, so that operation can itself be undone. A `.pxs` snapshot restores scene settings and placements while keeping the ID counter high. A `.json` snapshot restores asset bindings and requires compatible project metadata. Undo placements referencing a new slot before reverting its addition. Model files remain available for redo. History and project lists return up to 64 entries. When `more` is true, pass the last item as `before` for history or `after` for projects.

`project_history` also reports `capacity` and `remaining`. At 2,048 history entries or 256 baselines, the corresponding writes stop. Archive older files with the project closed before adding more. The server never prunes recovery files automatically.

### Boundaries and verification

Use trusted project data on a private local filesystem with POSIX directory locks. The server checks revisions again under an exclusive project lock after rendering. Separate agents may plan, query and stage work concurrently. GPU launches serialize per library. The lock protects cooperating writers. Keep unrelated processes from changing paths or files during an operation. This is local tooling without OS sandboxing. Only direct project directories with valid manifests and regular, unlinked scene and GLB files qualify. Manifests are limited to 64 KiB, scenes to 16 KiB, GLBs to 128 MiB each and requests to 64 KiB. Previews and validation require offscreen OpenGL and have a 60-second process limit. Exports allow 120 seconds. Agent histories live under `.mcp-history/` in the project. Keep that directory with local backups.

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

The Blender integration test uses a temporary copy of `imports/local-beacon.glb` if available, otherwise the bundled lookout. It checks that the source stays unchanged, the mesh gets smaller, embedded images survive and the original and refined props produce distinct previews on the same version 1 layout.

Register this command in a local MCP client that supports stdio. Clients using an `mcpServers` JSON object can use this example.

```json
{
  "mcpServers": {
    "parallax": {
      "command": "python3",
      "args": ["-I", "/absolute/path/to/parallax/tools/parallax_mcp.py"]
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

- `kind` accepts `"lookout"` (timber tower, optional `stories` 1–5), `"station"` (optional `bays` 1–4), `"beacon"`, `"rowboat"`, `"cottage"`, `"boathouse"`, `"chandlery"` or `"lamp"`.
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

For command-line examples, see [local refinement](LOCAL.md#refine-a-model-offline).

## Preparing a model

An agent with separate Tripo access can export a GLB and save it locally. Tripo jobs can spend credits. Keep the original file. For a compressed single-mesh prop with Meshopt or quantized vertices, use the project's offline Blender helper from the Parallax directory with a fresh name.

```sh
python3 tools/prepare_glb.py "/path/to/source.glb" --name mydock
```

This puts the prepared model at `imports/mydock.glb`. Ask the agent to list models again and preview that file. For a plain compatible GLB, place it directly under `imports/`. Use one static indexed triangle mesh with normals, UVs and any textures embedded as PNG or JPEG. The importer does not handle character rigs, animations or external resource files.

## Scope

The server works in a trusted local checkout with trusted `bin/parallax`, Blender and local tool scripts. It handles one operation at a time. Offscreen rendering has a 30-second limit. Blender has a 120-second limit. Refinement copies the input into a private project directory, rejects external references, runs a fixed script using factory settings with auto-execution disabled and checks the GLB before publishing. Blender runs in offline mode. This is intended for trusted art files and does not sandbox Blender. It accepts only project-relative paths to regular files and rejects symlinked inputs and directories. It creates new `imports/*.glb`, `layouts/*.pxs` and `bin/previews/*.png` files, with no overwrite or delete tool. Keep the checkout private to avoid other processes replacing files while a preview is in progress.
