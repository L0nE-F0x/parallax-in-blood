# Reuse a door, a light and a rule

A linked group, also called a prefab, has one source and a set of copies. The source is a selection in a saved level. Every copy is made of ordinary editable objects. The desktop and browser players see normal levels, so opening a door never needs an authoring tool. A shared model or sound can serve every copy.

## Try a switch that opens its own door

Use an author connection to the [local tools](tools/MCP.md). In a new library call `project_create` with `{"project":"Locks","template":"game","world":"grid"}`. Inspect the result. On this starter 2 and 3 are gems and the rules are empty. If the project has changed, use the IDs from `project_inspect`. Every write takes the project name and the latest returned revision. Give every ordinary scene edit its level when there are several levels.

1. Make room with `project_patch` using `operations=[{"op":"game","bound_x":620}]`. Half width here is 62 metres. Add a second level with `project_level` using `action=copy`, `level=1` and `name="River"`.
2. Call `project_sound` with `action=make` and `sounds=[{"id":5,"name":"Bell","preset":"coin"}]`.
3. Use the following `operations` in one `project_patch` on level 1. Check that the new rule has `rule_id=1`. Its position in the list is 0.

```json
[
  {"op":"edit","id":3,"x":0,"z":4,"height":3,"slot":4,"name":"Sluice","group":"Lock"},
  {"op":"component","id":3,"role":"door","motion":"still","lift":0},
  {"op":"lamp","id":3,"strength":145,"colour":"#32aaba"},
  {"op":"edit","id":2,"x":0,"z":6,"name":"Pad","group":"Lock/Trigger"},
  {"op":"component","id":2,"role":"switch","motion":"still","lift":0,"link":3},
  {"op":"rule","index":0,"event":"pressed","subject":2,"action":"play","object":3,"value":5}
]
```

4. Preview `project_prefab` with the revision from step 3. Compare the new IDs, level numbers and asset sizes, then omit `dry_run` to save. Retry exactly the same request, including its original revision and request ID, if a reply gets lost.

```json
{
  "project":"Locks","revision":"<latest revision>","name":"Sluice",
  "action":"create","level":1,"ids":[3,2],"rules":[1],
  "copies":[{"level":1,"x":8,"z":4},{"level":2,"x":-8,"z":4}],
  "dry_run":true,"request_id":"install-doors"
}
```

The first ID is the pivot. The second pad now sits at (−8, 6) in level 2. Its link and the new rule point to the door in that level. The sound is still 5. Check `project_inspect` on level 2 and `project_check`. Use `project_replay` to watch the pad open the gate. The starter still has its original victory requirements. Review these and the on-screen instructions after changing any gem.

## Keep one copy special

Take the door ID from the second response row in `copies`. In Studio change its name, or use `project_patch` on level 2 to change that placement. Save. Try `project_prefab` again, passing the new revision.

```json
{
  "project":"Locks","revision":"<latest revision>","name":"Sluice",
  "action":"update","operations":[{"op":"edit","id":3,"height":4,"name":"Gate"}],
  "dry_run":true,"request_id":"taller-gates"
}
```

Both doors get taller. The second keeps its chosen name. The preview identifies changed fields and exceptions using the IDs of the destination level. The change to the source and the updates to the copies share one snapshot. Omit `dry_run` to apply.

In **Studio on Linux**, edit and save the source, then open **Game > Levels** and choose **Update Sluice**. Review the count, affected levels and exceptions. Cancel leaves every copy alone. When the source was already saved separately, undoing the update returns the copies to their prior state and keeps that source edit. **Restore previous list** offers the latest linked change or level list edit. The same command can undo the restore. A changed scene needed by either side of a swap blocks recovery. Review the newer change first.

## What an agent can change

Use `project_prefab` with `project`, `revision`, `name` and `action`. Names start with an English letter and can contain 1–24 English letters, digits, underscores or hyphens. The optional `request_id` has 8–64 letters, digits, underscores or hyphens. `dry_run=true` previews without saving or consuming the request. If the revision has moved, inspect the latest state and make a new preview with a fresh request ID.

| Action | Extra arguments | Result |
| --- | --- | --- |
| `create` | `level` defaults to 1. Give `ids` in pivot order, optional `rules` in playback order, and `copies` | Record the source, place the copies and assign a stable key to each copy |
| `place` | `copies` | Append more copies with fresh keys. Update any saved source changes first |
| `update` | Optional `operations` on the source | Use the saved source or edit its properties in the same operation. Accepts `edit`, `component`, `lamp`, `figure`, `bodies` or `rule` with its existing `rule_id` and index |
| `reset` | `key` | Drop this copy's local changes and follow the published source again |
| `release` | Optional `key` | Keep all objects and rules as they are. Release the selected copy, or the entire group if the key is omitted |

Each entry in `copies` gives a level number starting at 1 and `x`, `z` in whole metres, from −1850 to 1850, within the actual play area. Height is along Y. Placement and rule IDs are positive integers scoped to one scene. Linked copy keys are project-wide. Use `project_inspect.prefabs` to find a group by name, its source level, IDs, count and detached copies. `here` lists the inspected level's keys and IDs. The saved override count reflects the last update. Preview again to see newly edited fields. Moving a level keeps its identities. Duplicating an entire level makes independent objects. Taking a level out keeps its files. Restore a missing level or release its links before updating.

The response includes `levels_changed` and per-copy `ids`, `rules`, `key`, `created`, `changed`, `fields` and `overrides`. Read `fields_more` and `overrides_more` for omitted counts. Preview also shows source `dependencies` with model slots, sound IDs and file sizes in bytes. `nested` lists further affected groups. `unchanged` needs no save. For a real change, use `project_revert` with the returned `snapshot` and latest revision. Keep the new snapshot to redo. Superseded scenes stay in the project for recovery. The normal export includes the active levels.

## Nesting and limits

* A building can contain a complete copy of a door. Select all placements and saved rules of that copy in the building's source. Updates travel from child to parent. A parent shared by two branches updates once. Review pending edits to the parent first. Partial children and cycles are rejected.
* A source has 1–32 placements, up to 16 explicit rules and a 16 KiB saved description. The project holds up to 32 sources and 128 copies in total, subject to the 64 KiB manifest and each level's limits. Keep group paths short enough for the `Link` prefix and copy key. The full path has at most three parts and 39 characters.
* Use a data-only grid game. Linked edits do not replace streamed worlds. Keep the player, references to outside objects, numbered system rows, scenery edits and message rules on the level. Select every linked target. Identity follows saved IDs even after rules move. For a different set of members, lights, components or system rows, release the group and create a new one.
* Local differences are recorded per property when updated. They stay local even when a subsequent source change coincides with the same value. A reset explicitly clears those exceptions. Before deleting a linked object or rule, release its link. A saved partial deletion is rejected. Creation, placement, reset and release are available through the author tool. Studio can edit members, review an update and restore it.
* The Blood implementation lives in `play/prefab*.blood`. `bin/play prefab SCENE REQUEST.json` runs the in-memory checks. It accepts a selection, a bounded group graph, an identity check or a before/after change. See `playtest/prefab.blood`. Project authors use the public operation so revision checks, history and all levels travel together.

## Find what made the export grow

Run `project_export` before and after the change, with the same target, host and format. Compare `size` and `model_bytes`. Match `largest_models` to `model_uses` by slot. The latter counts ordinary level placements, excluding terrain and streamed scenery. Fit, texture splitting and packaging can change the final footprint.

`sound_count` counts included IDs. `sound_bytes` counts the actual unique audio file bytes in a folder, or all inline audio URI characters in a single HTML file. `largest_sounds` shows up to five IDs with name, format, raw `bytes`, `stored` size, reference count and up to three examples. `shared_with` names the earlier ID using the same file. Examples lead to a cue, a level soundtrack or a stable `rule_id` and, where available, a linked group and key. A stop action alone needs no audio. The totals exclude metadata and the rest of the player. Check the full package size before promising a download budget.
