# Inspect a replay

Run a short window of [the game simulation](PLAY.md) at 120 ticks per second. Find out which trigger the player touched, whether it caused damage, which rules fired, or why a goal stayed closed. Compare two plans or verify a resumed run from the first byte that differs. No window, GPU, audio device or asset rendering is required.

## Inspect a project

Discover `inspect` in `project_replay` through `tools/list`. Use an existing game on the grid, or create one with `project_create` and `{"project":"Lantern","template":"game","world":"grid"}`. Get IDs and the current revision with `project_inspect`. For a game with several levels, choose one with `level`. For a streamed world, pass an explicit plan. Headless inspection preloads the verified solids for this revision. For a project with [custom Blood code](#inspect-custom-blood-code) use the approved build of the current revision.

For a complete example run [the streamed route check](WORLD.md#edit-a-route-in-place). It changes scenery through MCP, inspects the same three ticks on both sides of a removal, checks the first difference against an alternative route and restores the original. It then copies the cleared level, checks a card and replays a second-level heal. A save stays bound to its original payload and world index.

On a new game starter, check a proposed change to the hazard at #5. In an existing level substitute the IDs and starting coordinates from that level. Pin the inspected `revision` when sharing a project. These are the arguments for `project_replay`.

```json
{
  "project": "Lantern",
  "seed": 1,
  "operations": [
    {"op":"edit","id":5,"x":0,"z":8,"name":"Hedge"},
    {"op":"component","id":5,"role":"hazard","motion":"still","lift":0,"value":1}
  ],
  "plan": {"steps":[{"ticks":4}]},
  "inspect": {
    "from": 1, "count": 2,
    "compare": {"steps":[{"ticks":3},{"ticks":1,"x":50}]}
  },
  "include_image": false
}
```

The starter loses one health at tick 1. At tick 2 the player still touches the hazard and is invulnerable. The two plans first give different input on tick 4. Check `inspect.comparison` to learn when a saved field actually changes. The trial edits are private to the replay. With the same revision, edits and plan, request `"moments":["1","2"],"host":"both","include_image":true` to see the desktop and browser frames.

`inspect` uses the same staged level, edits and seed as the ordinary replay. Its digest and run length must match. It accepts optional `from` (default 0), `count` (default 1, range 1–8) and `compare` (a second plan containing only `steps`). The primary input can also be a pilot. Each plan holds at most 20,000 steps and 72,000 ticks. No client file path is accepted. The response adds `inspect` with the fields below, plus the level's `goal` text when present, `targets` identifying the remaining placements in the page, available names and roles, and `moment` strings for requesting frames. Text comes from the project.

### Compare the same two recordings in both players

Add `"host":"both"` to the first example. Chrome runs two independent WebAssembly players with the same seed and level, even with `"include_image":false`. The browser preview dependencies must be available. This also works with `"host":"browser"`. For a streamed level use an explicit plan. Read `inspect.comparison.browser`.

* `through` is the last tick checked in the browser. `limited:true` means the desktop comparison ran beyond the browser limit of 4,096 ticks (about 34 seconds). A match only covers this prefix. The desktop still checks the full requested range until it finds a difference.
* `matches_native` checks the two players' state digests against their desktop runs at each tick **and** checks `first_input_tick`. A match can include a deliberate difference between the two plans. Read the outer `same_state` to find out whether the plans agree.
* If both hosts see the same change, `browser.first_state` names the same field as `comparison.first_state`. If `host_mismatch` says `left` (original plan) or `right` (second plan), the field instead compares that **one plan** across desktop and browser. Check the build, controls and seed before changing the level. A control discrepancy with no state change can give a warning without a field.

The browser checks a digest per tick. Only the first divergent state returns as a private checkpoint. Blood validates it and locates the changed field. The tool deletes that checkpoint and returns neither save data nor digest lists. This check covers simulation, independent of the requested picture or camera.

## Find a blocked route

On a new game starter, send the following fields with the current `project` and `revision` to `project_replay`. This preview puts a locked door directly in the player's path.

```json
{
  "operations": [
    {"op":"edit","id":3,"x":0,"z":4,"height":3,"slot":4,"name":"Sluice"},
    {"op":"component","id":3,"role":"door","motion":"still","lift":0},
    {"op":"edit","id":2,"x":-4,"z":6,"name":"Brass key"},
    {"op":"component","id":2,"role":"key","motion":"still","lift":0,"link":3},
    {"op":"rule","index":0,"event":"time","count":8,"action":"open","object":3}
  ],
  "plan":{"steps":[{"ticks":110,"z":-100}]},
  "inspect":{"from":0},
  "include_image":false
}
```

Read `inspect.first_gate.tick`, then repeat with that tick in `inspect.from`. The first gate is a physical door that resisted movement or a goal touched while closed. A player can stand inside a closed goal. The report also finds a gate outside the requested page. Each row keeps the input, player, objective, rule actions, changes and requested sound cues for one simulation step.

* `collisions` records the solids that actually corrected horizontal player movement. `push_x` and `push_z` are the summed corrections in metres along the world axes. A glancing hit can still allow motion. Streamed solids use their persistent scenery IDs. Contacts are capped at eight solids per tick. `collisions_more` counts additional unrecorded corrections. Terrain slope and world boundary corrections have no object and are excluded.
* `trail` expands one door, otherwise a closed goal, otherwise the first solid. `collision` and `cue_events` are zero-based indices in the same row. A cue request alone cannot confirm that a sound was audible. For a goal read `objective.left`. A door can resist the player even after it starts to open. Compare `open_at_contact` with `open_after` and `solid_after`.
* All linked keys and switches must be ready for that route. Direct zones and rules can provide other ways in. `links` puts unmet links first. `ready` and `linked` count the whole set. Links, zones and direct open/close rules each show at most eight entries, with separate overflow counts. `rule_id` names a saved rule. Only `times` above zero indicates that it fired on this tick. In this example the time rule opens the door on tick 96.
* Move key #2 to the starting position (0, 8) and repeat the same plan to test a repair. Save desired operations through `project_patch` before sending `project_show`. Studio checks the revision, frame, actual collision, door ID and link counts before highlighting the door. A hit with health loss takes priority over a door when sharing a tick.

## Inspect custom Blood code

Call `project_code` with `action=read` first. Check the files and `built` for the current code hash. Only build code you trust. A replay never grants approval, rebuilds changed code or silently falls back to the built-in rules. Use the same `project_replay` call for both kinds of game. For a single level that runs for at least two seconds, try this example.

```json
{
  "project": "Lantern",
  "host": "both",
  "plan": {"steps": [{"ticks": 240}]},
  "inspect": {"from": 119, "count": 3, "resume_at": 120},
  "include_image": false
}
```

Omit `host` for a headless check. Tick zero includes the project's `begin`. Each later row reflects the complete `tick`, including effects before and after `w.step(keys)`. A hit from `w.hurt` has `cause:"game"`. Each row includes `game_bytes`, the length in bytes of the packed `Game`. When that state changes, `game_change` gives its first difference from the preceding tick. A length change reports `game.length`. With equal lengths, `game.bytes[0]` means the first byte, in `bind.Pack` order. `left` and `right` give the old and new numbers.

The digest includes the project's state. `compare` and `resume_at` check the built-in state first and then the packed `Game`. A difference in game code alone can explain two different futures while the visible score and position still match. Use the packed type in `game/` to interpret a byte offset. The report leaves the rest of the bytes private. Inspecting a selected level starts it fresh. Use a whole-game replay with `plan.levels` to check carried progress.

## Continue at a level card

In a whole-game `project_replay`, request `"inspect":{"card_after":1}` alone for the first transition. Choose a won, non-final level by its one-based position. Use a pilot or a complete `plan` such as `{"levels":[{"steps":[{"ticks":360,"x":100}]},{"steps":[{"ticks":240,"z":-100}]}]}`. Get a working plan with `include_plan:true` first. Each level has its own 72,000 tick ceiling.

The card checkpoint is taken at tick zero of the **next** level, after applying carried state and the project's `begin` hook when present. Read `inspect.checkpoint.format` for `PXSAVE03` (ordinary levels), `PXSAVE04` (a remembered world) or `PXSAVE05` (custom code, optionally with world state). Check `inspect.checkpoint` for level, prior score and ticks, length, SHA-256, start digest and restored digest. `comparison.same_state` checks that start, the remaining level endings and final totals. Read `checkpoint.entry` for actual health after clamping, remaining lives and the named player `settings` carried by rules, in [scene units](PLAY.md). For example, `speed:92` means 9.2 m/s. The comparison checks this entry on restore. It does not compare every intermediate tick. With `host:"both"`, the staged browser independently saves and continues, then checks restart. Require `digests_match` and all three `checkpoint.browser` flags below. Read `moments` for card, next start and end. The normal player save is untouched.

## Check Continue from the harness

Replace the example's `inspect` object with `{"resume_at":1}`. The page then starts on tick 1 unless you supply `from`. The checkpoint tick must be positive and earlier than the last simulated tick. Use one of `compare` or `resume_at` per request.

The native tool writes a private PXSAVE02 checkpoint. A second process restores it and compares the state against uninterrupted play at the saved tick and every subsequent tick. Inspect `comparison.same_state`, `through` and any `first_state` to find the first differing field. The checkpoint is deleted when the request finishes. Only its tick, byte length and SHA-256 are reported.

Adding `"host":"both"` or `"host":"browser"` also exercises the staged web player in a fresh browser session. This requires the browser preview dependencies even with `include_image:false`. The simulated run is independent of the displayed frame. In `inspect.checkpoint.browser`, check all three flags.

* `same_bytes` compares the native and browser checkpoint sizes and SHA-256.
* `same_state` compares the browser state immediately before saving and after restoring, then checks both final ticks and digests against the native run.
* `same_restart` checks that restarting the restored game with the original seed recovers the initial digest.

These are simulation and serialization tests. Separately test quit, actual files or browser storage and the Continue button in the exported game. No existing player save is read or replaced.

## Inspect a packed game

With `bin/play` and a one-level payload made by `play pack`, use the same [plan format as replay](PLAY.md). In a disposable directory with a game that runs through tick 3, these commands compare changed controls and then verify its own checkpoint.

```sh
printf '%s\n' '{"steps":[{"ticks":120}]}' > wait.json
printf '%s\n' '{"steps":[{"ticks":3},{"ticks":117,"x":50}]}' > steer.json
play inspect game.bin wait.json --seed 1 --from 3 --count 3 --compare steer.json
play replay game.bin wait.json --seed 1 --save-at 3 --state checkpoint.pxs
play inspect game.bin wait.json --from 3 --count 3 --resume checkpoint.pxs
```

The CLI accepts unsigned seeds through 4294967295. Project replay limits seeds to 2147483647. The default is 1 or the seed stored in the checkpoint. The CLI reads plans up to 8 MiB. It returns one JSON object on success or exit 2 with a diagnostic on stderr. A start beyond the last played tick reports the last available tick.

## Read a page

`ticks` and `digest` describe the end of the complete primary run. `seed`, `from`, `count` and `rows` describe the returned window. Follow `next_tick` if present. A page stops at the last played tick, even if there is unused input. Every page replays the primary plan from the beginning.

* Tick 0 is the initial state with `input:null`. Each later row has the consumed input, `tick`, post-step `digest`, `status`, `health`, `lives`, `score`, `phase`, `time_left` in ticks and `loss_reason` on loss. `changes` gives before and after values for changed counters, checkpoint or status. Coordinates here are metres, Y up, velocities are metres per second. The compact `play replay` hit list uses tenths of a metre.
* `player` gives ID, position, velocity, grounded state and the support ID when standing on an object. `objective` gives `requires`, `required_left`, relevant win counters and up to eight `left` placement IDs. A goal can be in `left` even though `required_left` counts only its prerequisites. Look for `goal_open`.
* `objective.guide`, when present, gives the live `id` and the original `source` of the nearest task. Public tools add the source role and name when available. Use `source` when editing, or `id` with `pick` on a browser replay. This field is independent of the camera. An arrow appears only outside the useful part of a moving view. A key can be a useful target even when it does not count toward the level total.
* `contacts` records the first eight actual player contacts in the trigger pass. Each includes runtime `id`, `role`, `entered` and, where applicable, `source_id` for a template and `link_id` for a related placement. `goal_open` here is sampled at contact. The end-of-tick objective can already have changed. `damage:0` means the contact took no health. An omitted damage value means the event queue prevented attribution. `active` records the hazard’s danger state. `dodging`, `invulnerable` and `shielded` describe protection at contact. This list excludes solid separation, crate contacts and projectile sweeps. Look for projectile impacts in `events`.
* `actions` lists up to eight rules that ran in index order. Each has its zero-based `rule`, event, action, count, value and execution count `times`. Subjects and targets use placement IDs. A phase trigger has a phase number instead of a placement. `gate_changes` records up to eight final switch, door and goal state changes, including silent closures. Omitted entries are counted by `contacts_more`, `actions_more`, `gate_changes_more` and `objective.left_more`.
* `events` preserves the engine's order, including simultaneous hits and heals where the engine emits an event. A hit gives its cause, per-hit health change and, if available, the responsible placement, actual `contact_id` or rule index. The engine queue holds 32 events. A full queue sets `event_limit_reached`, and `hits_omitted` counts unsent hits.
* A `cue` names a requested built-in effect. Project sound overrides add `sound` and any available `sound_name`. Zero can intentionally silence a cue. Rules can also request a sound directly. `audio_after` reports changed music and loops. These are requests to the host. Listening still requires a player.

## Find the first difference

`--compare` runs a second plan on the same payload and seed. `--resume` checks a one-level checkpoint against uninterrupted play using the original **whole** plan. Only the CLI accepts a checkpoint. Rows always describe the uninterrupted primary run, including rows earlier than a save.

`comparison.from` is 0 for plans or the saved tick for a resume. `through` is the last tick compared, inclusive. The comparator checks every canonical saved byte, including tick 0 or the loaded tick and internal counters. It stops comparing on the first state difference, when one plan runs out, or when play ends. Its range is independent of the requested page.

* `first_input`, if present, gives the earliest differing consumed controls. Two controls can have identical effects. Different lengths of otherwise identical holds can give exactly the same input each tick.
* `first_state` gives the first tick and scalar field in save order, both values, the object ID when applicable, scores and digests. A field such as `objects[0].x` uses a runtime index. Use the accompanying `id` to look up the object in the project. If one plan runs out first, `plan_end` identifies the missing tick and shorter side.
* `same_state:true` means both simulations agree at every compared tick and neither ran out of input early. It says nothing about how two renderers draw the result.

Blood consumers can reuse `play.step_observed` with `play.HitLog { inspect_contacts:true }`, `play.observe_tick(before,after)`, `play.contact_damage(log,id)` and `play.first_difference(left,right)`. They retain at most one tick of contact details. The CLI keeps a bounded page and a pair of live simulations during comparison. The browser bridge uses `--marks N` with `--compare` to request each plan's 16-digit hexadecimal digests from tick zero through the earlier of `through` and N (1–4096). Ordinary games and saves carry no trace history.

Run `blood test play -k inspection --release` and `python3 -IB tools/test_observe.py -v` in a built kit to check the shared queries, packed CLI, project helper, interrupted play and malformed inputs.
