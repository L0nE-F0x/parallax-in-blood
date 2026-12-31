# Check a building and its approach

In Studio edit mode, select a placement and click **Check** in the inspector or press **I**. The check covers the model's ground footprint and an 8 m long, 2 m wide strip starting at the middle of its local +Z face. At zero yaw the strip extends toward increasing Z. At 90° it extends toward increasing X. A solid outline marks the footprint and a dashed outline marks the approach. The outlines follow sampled ground and remain visible through the model. The panel reports each area's lowest elevation, steepest grade and warnings. A # identifies the first blocking object by stable ID. Teal means clear and amber flags a warning.

Rotate, move, resize, select another model or undo a change. The report updates after each edit and hides during a drag. Use **F8** for a plan view or **B** to focus. Press **I** again to dismiss.

The strip represents an assumed entrance. Check the asset's orientation before treating it as the actual doorway. The audit is advisory. It never saves, moves a model, blocks a valid edit or changes the simulation.

## In a game

A game has no island. There **Check** asks the rules themselves, on the first tick, so it knows the same ground, hollows, water, walls and streamed scenery that a player meets. It also says **Outside the play area**. A level that cannot start yet has no answer, and **Play** says why. While a large world loads, the report follows as soon as the squares below are there.

Agents ask with `project_audit_site` and get what Studio shows. This works in a game, in a large world, for a thing of its squares and for a free scene on the grid:

```json
{"project": "hills", "revision": "REV", "id": 7, "near": 25}
```

`near` also lists up to 8 places within so many metres where the same thing would be clear together with the strip before it, the nearest first. Each has `x`, `z`, `distance`, `low` and `high`. Move the thing there with an `edit`.

A road, a brook or a path is checked before it is made. Give `through` instead of `id`, with the points that you would give to `paint` or `stream`. The check follows the same curve, `width` metres wide:

```json
{"project": "hills", "revision": "REV", "through": [[-40, 0], [10, 25], [70, 20]], "width": 4}
```

`way` has `length`, `low`, `high`, the steepest `grade`, the deepest water `deep` and `clear`. If it is not clear, `trouble` names each bad stretch: `from` and `to` in metres along the way, its first place `x` and `z`, `why` (`steep`, `flooded`, `blocked`, `outside`) and the `blocker`. A way may have 24 points and about 8 km.

With `operations` both look at a proposal. They change nothing.

For a repeatable capture of the third building in a fresh Rime Sound Tempest project, run the command below. The PNG includes the Workbench and its project path. Check it for private directory names before sharing.

```sh
./bin/parallax --project projects/stormlab --site-check --shot hero --focus-id 3 --quality high --safe-fx --size 1600x900 --capture bin/site.png
```

## Reproduce a blocked entrance

Run from the SDK root on Linux with the pinned Blood toolchain. This example writes two temporary scenes and requires no OpenGL context.

```sh
make bin/survey
scratch=$(mktemp -d)
cat > "$scratch/blocked.pxs" <<'SCENE'
PARALLAX 4
0 0 0 3 -1 -1 -1 -1 -1 -1 -1 -1 -1 -1 -1 -1 -1 -1 -1 -1
-218 1202 8 0 0 1
-218 1208 3 20 1 2
SCENE
sed 's/-218 1208/-228 1208/' "$scratch/blocked.pxs" > "$scratch/open.pxs"
for scene in blocked open; do
  ./bin/survey --audit-site rime 1 8 2 "$scratch/$scene.pxs" models/lookout.glb models/lighthouse.glb
done
```

Both scenes put an 8 m lookout on Rime Sound above 3.95 m of elevation. In the first result the footprint passes but `approach.blocker` is 2. The second moves that obstacle 10 m west. Both areas should now report `clear: true`.

The arguments are world (`aster`, `rime`, `ember`), stable placement ID, approach length (1–48), full width (1–20), a version 4 scene and one to eight GLBs **in model slot order**. Use whole metres. Supply the files from `parallax.json` in the order `model`, `second`, `asset2` through `asset7` as present. Survey decodes each GLB with the same normalized vertex layout as Studio. Scene size is limited to 16 KiB and each GLB to 128 MiB. An invalid scene, missing ID, unsupported model or invalid dimensions give a nonzero exit. A blocked site returns valid JSON and exits successfully.

## Check a proposal before handing it to a reviewer

The [project MCP server](tools/MCP.md) supports this check even in proposal-only mode. Create a fresh Rime Harbor project called `fjord`, inspect it, then call `project_audit_site` with the revision and next placement ID from `project_inspect`. On a fresh Harbor project the next ID is 3.

```json
{
  "project": "fjord", "revision": "REV", "id": 3,
  "length": 8, "width": 2,
  "operations": [
    {"op":"edit", "id":1, "x":-218, "z":1208, "height":3, "yaw":20},
    {"op":"add", "slot":1, "x":-218, "z":1202, "height":8, "yaw":0}
  ]
}
```

Here the lighthouse has ID 1. Move it to X = −228 in the operations, repeat the query and inspect the new approach. For an existing placement omit `operations`. The default corridor is 8 × 2 m. Passing `revision` pins the starting state. MCP converts older scenes only in a private copy, stages operations in order, and rejects results if the live revision changed. Review, approval and save rules stay in force.

## Interpret the two areas

| Field | Meaning |
| --- | --- |
| `low`, `high` | Minimum and maximum terrain elevation in metres across the area. Check the difference for foundation fit. |
| `grade` | Maximum magnitude of a terrain triangle's gradient, expressed as rise divided by horizontal run. A value of 0.5 means 50%. |
| `flooded` | Any ground below the 0.5 m placement margin above sea level. |
| `steep` | Grade above 0.5. This is an authoring guideline. |
| `blocker` | Lowest ID of an overlapping placement. Zero means no overlap. Shared edges alone are clear. |
| `deep` | Games only: the deepest water in metres. `flooded` is more than 0.05. |
| `outside` | Games only: a part lies beyond the play area. |
| `clear` | All checks pass in this area. |

In a game `blocker` is the lowest number of a thing that stands in the way at its height. Zones, templates, floors up to 0.35 m, which a player steps onto, and whatever hangs above are not in the way. Things of a large world have their own large numbers. What moves counts where it starts.

Survey clips the actual 2 m terrain triangles against each rotated rectangle. Only triangles with positive intersection area contribute slope. Tiny overlaps are ignored for numerical stability (twice area ≤ 1e−10 m² for terrain and separation margin 1e−9 m for model boxes). Each placement uses its normalized model's maximum absolute X and Z times authored height. The overlap check is horizontal and ignores openings, vertical separation and runtime actors. A passing result does not guarantee a level foundation, a traversable route or mission completion. Check gameplay separately.

## Reuse the Blood query

Call `surface.audit_site(heights, site, others, length, width)` with a `surface.island_map` grid and dimensions in metres. Use `surface.Site { id, x, z, half_x, half_z, yaw }` with yaw in **radians**. Each ID must be unique and positive. Exclude the selected site from the vector of at most 127 other boxes. Both the footprint and corridor must fit inside the ±2048 m island. Half-extents start at 0.001 m and are capped at 100 m for the selected placement and 4096 m for peers. Invalid sizes, nonfinite inputs in the queried region and unsupported bounds return `.None`. On success, read `SiteAudit.footprint` and `SiteAudit.approach` as `SiteArea` values.

Run `blood test surface survey` to exercise geometry and parsing, then `python3 -I -B tools/test_project_mcp.py -v` after building Survey for the real stdio workflow.
