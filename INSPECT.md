# Inspect a replay

Run a short window of [the game simulation](PLAY.md) at 120 ticks per second. Find out which trigger the player touched, whether it caused damage, which rules fired, or why a goal stayed closed. Compare two plans or verify a resumed run from the first byte that differs. No window, GPU, audio device or asset rendering is required.

## Inspect a project

Discover `inspect` in `project_replay` through `tools/list`. Use an existing data-only game on the grid, or create one with `project_create` and `{"project":"Lantern","template":"game","world":"grid"}`. Get IDs and the current revision with `project_inspect`. For a game with several levels, choose one with `level`. For a streamed world, pass an explicit plan. Headless inspection preloads the verified solids for this revision. Use ordinary replay moments for custom Blood code.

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

## Continue at a level card

In a whole-game `project_replay`, request `"inspect":{"card_after":1}` alone for the first transition. Choose a won, non-final level by its one-based position. Use a pilot or a complete `plan` such as `{"levels":[{"steps":[{"ticks":360,"x":100}]},{"steps":[{"ticks":240,"z":-100}]}]}`. Get a working plan with `include_plan:true` first. Each level has its own 72,000 tick ceiling.

The card checkpoint uses PXSAVE03 at tick zero of the **next** level. Check `inspect.checkpoint` for level, prior score and ticks, length, SHA-256, start digest and restored digest. `comparison.same_state` checks that start, the remaining level endings and final totals. Read `checkpoint.entry` for actual health after clamping, remaining lives and the named player `settings` carried by rules, in [scene units](PLAY.md). For example, `speed:92` means 9.2 m/s. The comparison checks this entry on restore. It does not compare every intermediate tick. With `host:"both"`, the staged browser independently saves and continues, then checks restart. Require `digests_match` and all three `checkpoint.browser` flags below. Read `moments` for card, next start and end. The normal player save is untouched.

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

Blood consumers can reuse `play.step_observed` with `play.HitLog { inspect_contacts:true }`, `play.observe_tick(before,after)`, `play.contact_damage(log,id)` and `play.first_difference(left,right)`. They retain at most one tick of contact details. The CLI keeps a bounded page and a pair of live simulations during comparison. Ordinary games and saves carry no trace history.

Run `blood test play -k inspection --release` and `python3 -IB tools/test_observe.py -v` in a built kit to check the shared queries, packed CLI, project helper, interrupted play and malformed inputs.
