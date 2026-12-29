# Animated characters

A character is one GLB 2.0 file with a skeleton, node animation or both. Desktop and browser read it with the same rules and pose it on the GPU. Every object plays its own motion.

## Make one

```sh
python3 tools/character.py --schema              # everything a description can say
python3 tools/character.py fox.json fox.glb      # humanoid, quadruped, bird or blob
python3 tools/adopt_glb.py walk.glb out.glb --onto rigged.glb  # add the movements of a second file
python3 tools/prepare_glb.py rigged.glb          # clean a file with Blender that is still refused
bin/character inspect fox.glb                    # what the engine understood, or why it refused
```

`inspect` prints the clip, length and stride behind each state. Read it before you place a character. A state with `"clip":null` moves procedurally.

## Inspect a rig in Blood

    bin/character rig fox.glb           # rest transforms
    bin/character rig fox.glb 0 60      # clip 0 at logical tick 60

Pass a regular GLB up to 32 MiB. A successful JSON report has `ok: true`,
`schema: 1`, `space: "gltf_scene_m"`, `up: "Y"`, `hz: 120`, `clips`,
`clip` (null for rest), `tick`, `ticks`, `channels`, `nodes`, `palette` and `bounds`.
Clip and node IDs are zero-based glTF indices in this asset revision. Sample
0 through `ticks` inclusive from the first through the last key. This uses
source tracks before playback compression, centering or instance transforms.

For a selected clip, `channels` lists each supported transform track with
its raw glTF channel `id`, target `node` ID, `path` (translation, rotation
or scale), `interpolation` and number of key times in `keys`. Ignored
channels can leave gaps in the IDs. The list is empty at rest. There are
at most three rows per node and 3,072 total.

Follow `node.parent` to a root (null). Each active node gives its scene
position in metres, distance to its parent, column-major scene matrix,
absolute axis scales and flags for a mirrored transform, joint membership
and duplicate names. Labels longer than 128 bytes appear as null. Address
nodes by ID even if labels match. The palette maps runtime skin slots to
node IDs and inverse bind matrices. `weighted_vertices` counts nonzero
influences after weight packing. `bounds.min` and `bounds.max` enclose
the posed mesh. A refused query exits 1 with `ok: false` and `reason`.

## Pin a foot or hand in one clip

Generate an original biped and check its node IDs and available clip ticks.

```sh
printf '%s\n' '{"kind":"humanoid","name":"Juniper","proportions":{"legs":1.6}}' > juniper.json
python3 tools/character.py juniper.json juniper.glb
bin/character rig juniper.glb 0 0
```

Save a plan as `step.json`. Here the left ankle moves up onto a step. The
knee bends towards a point in front of the character.

```json
{"schema":1,"clip":0,"contacts":[
  {"chain":[6,8,10],"target":[0.0608,0.10,0.03],"pole":[0.06,0.3,1],
   "start":6,"end":72,"blend":6}
]}
```

```sh
bin/character pin juniper.glb step.json stepped.glb
bin/character rig stepped.glb 0 32
bin/character inspect stepped.glb
```

- Plans are regular JSON files up to 16 KiB. Select one clip with nonzero
  duration and at most 1,200 logical ticks. Supply 1–16 contacts on up to four
  independent chains of three direct parent-to-child node IDs. Separate
  chains may share a parent.
  Overlapping and nested chains, fixed matrices on targeted nodes and
  reflected, sheared or nonuniformly scaled joint frames are refused.
- `target` and `pole` are absolute XYZ points in the scene space of the
  rig report. Each coordinate must be within ±10,000 metres. Give the
  pole room off the line from the first joint to the target.
- To follow a moving point, add `follow` with the node ID of an independent
  frame such as a rail. Supply `target` in **scene metres at tick `start`**.
  Blood converts it to that node’s local space once, then follows both
  translation and rotation. The pole stays in scene space. Omit `follow`
  for a stationary target. Follow nodes cannot depend on any chain in
  the same plan. They need a rigid frame with constant positive uniform
  scale. Animated scale on the node or its ancestors is rejected.
- With `follow`, add `grip: [x,y,z]` to hold a prop by a point on the
  palm. These are **local coordinates of the last node** in the chain,
  in its authored units (each within ±10,000). Its scene frame must be
  rigid with constant positive uniform scale during the solve. Set
  `target` to the desired scene position of this point at `start`.
  The hand keeps its orientation relative to the prop from that tick.
  Blood solves for the wrist behind the palm as the prop turns.
  Use `[0,0,0]` to rotate with the prop at the wrist origin. Omit
  `grip` to pin the wrist origin and preserve its animated orientation.
- An optional `bend_deg` pair sets the minimum and maximum flexion at
  the elbow or knee. Zero means straight and 180 means fully folded.
  The default is `[0,180]`. Supply 0 ≤ minimum ≤ maximum ≤ 180 with
  minimum below 180. The limits apply at full contact. The ramps blend
  back to the authored pose, which may bend outside this interval.
- `start` through `end` are inclusive clip ticks. Optional `blend`
  (0–120 ticks, default 0) eases in before contact and out after it.
  Allow room on both sides to avoid cuts. The ramps stop at clip boundaries.
  Repeat the same three IDs for additional steps or grips. Each contact can
  have its own target, pole, moving reference and limits. Two contacts on
  the same chain cannot both have positive influence at one tick. A hold
  from 20 through 40 with a blend of 10 affects ticks 11 through 49.
  A second hold with the same blend may start at 59. By default the
  original clip supplies the pose in gaps. All holds on a chain share three output
  rotation tracks. The report keeps the input order.
- Add `"swing_m": 0.074` to a hold to lift its tip **74 mm above the
  higher of the two targets** on the way to the next hold on this chain.
  Blood picks the next hold by time, even with unordered input. Supply a
  lift greater than zero and at most 10 m. Both holds need static targets,
  zero blend and identical bend limits. Leave at least four ticks from
  release (`end`) to landing (next `start`). The first quarter handles
  an upward level change, the middle half carries the tip in XZ and the
  last quarter handles descent. A smooth arc adds lift throughout. The
  pole eases between the authored points. The solve preserves tip
  orientation from the clip, including toe roll. It cannot see intervening
  obstacles. Check `contacts[].swing` for `lift_m`, `landing_tick`, interior
  `samples`, `limited`, `unreachable`, `worst_tick` and `after_max_m`.
  These samples are counted separately from both holds.
- Check `contacts[].before_max_m`, `after_max_m` and `unreachable`.
  These are the maximum distance from target before and after the bake,
  measured over all contact ticks, and the number of samples where
  the solve has more than 0.0000001 m of residual. `limited` counts
  samples where the bend limits change the closest reachable point by
  more than that tolerance. `observed_bend_deg` gives the range measured
  after reimport. `target_travel_m` sums the distances between target
  points during the hold. A stationary contact reports `follow: null`.
  Check `before_worst_tick` and `worst_tick` for the first largest
  position error before and after baking.
  On grips the distances measure the palm point. `before_max_deg` and
  `after_max_deg` measure the largest hand orientation errors relative
  to the prop. `worst_angle_tick` locates the latter. The solver keeps
  bone lengths fixed, so a distant target gives a closest reach with a
  residual even when the orientation matches.
- A successful run writes a **new** GLB up to 32 MiB. Review and import it,
  or keep the original. Occupied output paths are refused. The engine adds
  120 Hz LINEAR rotation tracks for those nodes across the whole selected
  clip, retaining other clips, nonrotation tracks, extras and existing binary
  data. STEP and cubic movement may change between ticks. Reapply edits to
  the original to avoid accumulating unused samplers and keys.

These measurements use the reimported float32 curves before runtime pose
compression and root travel removal. All targets live inside the asset.
Game movement, object scale and animation transitions can move the contact
on screen. A rotating toe may still slide with only the ankle pinned.
The solver has no twist limits, terrain query or collision
response. The rail follows its own animation even if the grip misses.

The same code is callable from Blood as `assets.inspect_rig`,
`assets.two_bone`, `assets.two_bone_limited` (extra pair of flexion limits
in degrees) and `assets.pin_rig`. The latter takes GLB and JSON byte
slices and returns a `Pinned` containing `bytes` and a JSON `report`.
Inspection and baking can fail with `assets.GltfError { why }`.

### Reproduce the stair contact test

After building `bin/character` and `bin/cast_view`, run the following with
Python 3 and Node. Use a new directory. Omitting the directory runs the
same test in temporary storage.

```sh
python3 -IB tools/test_rig.py proof
bin/cast_view sheet proof/Copper-plus.pxc proof/copper.ppm -30
node browser/skin/sheet.cjs proof proof/Copper-plus.glb --turn -30
```

[The original fixture](tools/rigs/step.py) makes Copper (1.832 m) and
Tern (1.683 m) with different limb lengths. Their two-second step uses
clip 1, bound to the attack action (sixth column). Each GLB includes a
rigid 185 mm tread and rail for reference. The right ankle stays on the
floor. The left foot lifts, plants during ticks 64–176 and comes down
again. The wrist holds during ticks 54–186.

Compare the source with `-plus` (pinned) and `-limit` (an unreachable
wrist target). The JSON for each suit records reimport errors, both
players' matrix differences, heel and toe drift, clearance and the
overreach residual. `poses.txt` replays 241 poses in the desktop and
browser cast implementations. This CPU comparison needs no window.
The two sheet commands exercise the graphics drivers separately. The
browser sheet draws the play sky and its own shadow filter.

### Follow the signal box through a handoff

The same test creates [a two-skin scene](tools/rigs/handoff.py). Four
ankles stay planted while Copper passes a signal box to Tern. The box,
torso lean and finger curls are keyed. Blood solves the knees, elbows
and hand contacts. The box has no prop physics or live parenting.

Inspect the rail (node 42), plant all four ankles, then try three
different hand plans from that same stance.

```sh
bin/character rig proof/Handoff.glb 1 32
bin/character pin proof/Handoff.glb proof/handoff-feet.json stance.glb
bin/character pin stance.glb proof/handoff-held.json held.glb
bin/character pin stance.glb proof/handoff-limit.json constrained.glb
bin/character pin stance.glb proof/handoff-grip.json grasp.glb
bin/character rig grasp.glb 1 120
```

Copper's first contact in `handoff-grip.json` holds a point on the glove
against the ivory cap on the rail. The coordinates below are rounded.

```json
{"chain":[13,15,17],"target":[-0.391,1.097,0.304],"follow":42,
 "grip":[0.042266,-0.030646,-0.008512],"start":32,"end":132,
 "pole":[-0.8316,0.63,0.54],"blend":32,"bend_deg":[14,146]}
```

Tern takes hold at tick 108 and lets go after 208. Both grips are active
on ticks 108–132. In `Handoff-held` the wrists meet their sockets, yet
the two palm points slip by up to 3.47 and 5.44 mm. In `Handoff-grip`
both stay within 0.001 mm in this fixture. In `Handoff-limit` a 128°
minimum bend leaves the wrists short of the rail.

`Handoff.json` compares all three bakes on the desktop and browser
players at 241 ticks including the endpoint. For example, look under
`Handoff-grip.desktop.palms[0].samples` for Copper's per-tick wrist
and palm errors against the **played** rail and the largest turn of
any hand axis relative to that rail since contact began. Check
`browser` for the same samples in the browser player running in Node.
The GPU commands below render both views separately.

For a project, import `Handoff.glb` in slot 0 and call `project_animation`
with `slot: 0`, the current `revision` and the contents of `handoff-feet.json`
as `pin`. Use the resulting revision with `handoff-grip.json`, setting
`pose_tick: 120` and `dry_run: true` to preview the shared hold. Inspect
the residuals and repeat without `dry_run` to save. Keep the returned
snapshot for `project_revert`.

## Climb two uneven treads and return

Two generated stylized human rigs use the same six-contact plan. Each
foot rests on the floor, lifts onto its own step, then returns to the floor.
The treads are 12 and 19.2 cm high. The source clip supplies the swing,
weight shift and lift. The edit fits the planted ankles to the new heights.
The treads travel with the asset and have no game collision.

Build the fixtures in a new directory. For an editable project import
`Lark.glb` or `Sorrel.glb`, then send the matching plan as the `pin` field
of [project_animation](tools/MCP.md). Preview with `dry_run:true` and
`pose_tick:116`. Inspect the ankle errors and keep the snapshot when saving.
Use the following commands for a local bake and matched views.

```sh
make -j1 bin/character bin/cast_view
python3 -IB tools/rigs/stairs.py steps
bin/character pin steps/Lark.glb steps/Lark-plan.json steps/Lark-up.glb
bin/character pack steps/Lark-up.glb steps/Lark-up.pxc
bin/cast_view strip steps/Lark-up.pxc steps/full.ppm --stage attack 48 .75 0 32 56 84 116 153 180 220
node browser/skin/sheet.cjs steps steps/Lark-up.glb --recover --strip --stage attack 48 .75 0 32 56 84 116 153 180 220
```

The one-shot uses the existing `attack` binding. For a close view add
`--focus 0 .24 0 11` after `--stage`. Run
`python3 -IB tools/test_rig.py rig-proof` for both idle → climb → idle
transitions at 120 Hz. In `rig-proof/stairs`, each character report compares
288 native and browser-cast poses, measured in source metres. The browser
cast runs under Node. Sole probes sample the heel and toe relative to the
two tread tops. This checks a baked clip on known geometry. Live terrain
adaptation and moving the game character along the route remain separate.

## Bake a traverse and repair foot slip after transfer

[Traverse](tools/rigs/traverse.py) supplies Copper's body path, arm
swing and boot pitch. The plan supplies ten holds and eight arcs across
three risers of 80, 110 and 70 mm over 1.05 m. Blood solves the legs,
then transfers the clip to the shorter Tern, which starts with idle
only. Reapply the same plan to correct the different leg lengths.

```sh
python3 -IB tools/rigs/traverse.py route
bin/character pin route/Copper.glb route/route.json route/Copper-up.glb
bin/character retarget route/Copper-up.glb route/Tern-idle.glb route/transfer.json route/Tern.glb
bin/character pin route/Tern.glb route/route.json route/Tern-up.glb
bin/character rig route/Tern-up.glb 1 556
```

For an interactive comparison use the output of the full rig check
above. Open the new HTML file directly in a WebGL 2 browser. It embeds
the three GLBs and the player modules. **Find slip** selects the largest
uncorrected hold error in Tern's report, 38.7 mm at tick 556 on this
fixture. Toggle **Foot IK** for the corrected pose at the same tick.
Drag to rotate, scrub the timeline or play the full six-second trip.
The error readout gives the peak for the whole clip in the bake report.

```sh
node tools/rigs/traverse.cjs proof/traverse traverse.html
bin/cast_view strip proof/traverse/Tern-up.pxc proof/treads.ppm --stage --focus 0 .322 0 19 attack -80 .8 140 164 210 336 489 552 556 566
node browser/skin/sheet.cjs proof proof/traverse/Tern-up.glb --recover --strip --stage --focus 0 .322 0 19 attack -80 .8 140 164 210 336 489 552 556 566
```

The paired desktop and Node casts in `proof/traverse` sample 768 poses
per suit, including transitions from and to idle. The JSON checks cover
knee direction, ankle targets, swing apex, heel and toe drift and minimum
clearance at those two probes. This is a baked one-shot in the `attack`
slot with authored treads. It does not adapt to changing game terrain.

## Transfer movement between rigs

Use `character map` to get candidate pairs. Inspect the two rest poses to
review the IDs. The command suggests only unique matches among the
visible joints and their ancestors. It ignores common namespace prefixes,
ASCII case, separators and a small set of common biped spelling
differences such as `rig:LeftUpLeg` and `thigh.L`. The schema-1 report lists
`source_clips`, `target_clips`, candidate `pairs`, `ambiguous` groups and
`unmatched` source IDs. Missing or very long labels require manual pairing.
A name match alone does not establish the intended anatomy.

The stair test also makes Relay, a version of Tern with new joint names,
different node indices, rotated rest axes and a centimetre skeleton.
Relay starts with just an idle clip. Reuse the test inputs in a fresh
output directory to review a transfer and pin the result.

```sh
bin/character map proof/Copper.glb proof/Relay.glb
bin/character rig proof/Copper.glb
bin/character rig proof/Relay.glb
bin/character retarget proof/Copper.glb proof/Relay.glb proof/transfer.json motion.glb
bin/character inspect motion.glb
bin/character pin motion.glb proof/relay-step.json contacts.glb
bin/character rig contacts.glb 1 120
```

The example uses all 19 pairs. A partial plan to copy just pelvis travel
and movement of the left leg looks like this.

```json
{"schema":1,"clip":1,"state":"attack","name":"Short step","pairs":[
  {"source":2,"target":9,"translation_scale":0.9},
  {"source":6,"target":13},
  {"source":8,"target":15},
  {"source":10,"target":17}
]}
```

- Select a source clip with positive duration up to 1,200 ticks. Pick one
  state from the table below or `run`. Supply a unique destination name
  (1–128 bytes) and 1–128 explicit one-to-one pairs of active node IDs.
  Both GLBs and the JSON plan use the same regular file and size limits
  as `pin`. A full target (128 clips) is refused. The output must be new.
- Each mapped rotation is a change from the source local rest rotation,
  converted between the two parents' rest axes and applied to the
  destination's local rest rotation. The two scenes must face the same
  way. The nearest mapped ancestor of a source node must map to the
  nearest mapped ancestor of the target node. Unmapped joints retain
  their target rest transforms. A partial map omits unmapped motion.
- Translation is opt-in per pair. `translation_scale` is **target scene
  metres per source scene metre** (0.01–100). Here 10 cm of pelvis travel
  becomes 9 cm. Parent scale already accounts for metres versus centimetres.
  Only translation deltas are scaled. Preserve limb lengths by omitting
  this field on non-travelling bones. A ratio requires an actual source
  translation track.
- Mapped nodes must use translation, rotation and positive uniform scale.
  Mirrored, sheared or nonuniform rest frames and animated scale on the
  source chain are refused. This tool supports local rotation transfer
  between compatible chains. It does not infer a bind-pose correction
  between a T-pose and an A-pose, distribute twist or enforce joint limits.
- The new copy retains target meshes, materials, original clips and
  binary data. The engine appends 120 Hz LINEAR keys, binds the chosen
  state to the new name and preserves unrelated implicit clip choices.
  The JSON receipt names `source_clip`, `target_clip`, `state`, `name`,
  `ticks`, copied `tracks` and the count of `ignored_tracks`. Use
  `target_clip` and the **target** IDs for a follow-up pin. Inspect the
  contacts again after transfer because the limb lengths can differ.

In Blood, `assets.suggest_rig_map(source,target)` returns the review JSON
and `assets.retarget_rig(source,target,plan)` returns a `Pinned` copy and
receipt. Both take byte slices and can fail with `assets.GltfError`.

## Layer a signal over a step

Keep the body stepping onto a stair and the left hand on a rail while
the right hand waves. The plan can use any two compatible clips inside
one GLB. For a different skeleton, [transfer the gesture](#transfer-movement-between-rigs)
first. Inspect the source clip's `channels` for rotation targets and the
base clip's `nodes` for the joints to protect.

The following example uses two original survey androids. The script
needs Python 3, Node and an unused directory. It builds both GLBs, pins
the feet and wrist, layers the authored gesture and checks all 241 poses
in the desktop and browser casts. The browser pose check runs in Node.
`Copper-base.glb` is the result of pinning `Copper.glb` with `steps.json`.
The first `layer` command previews the full bake without saving a file.

```sh
make -j1 bin/character bin/cast_view
python3 -IB tests/layer/check.py layer-proof
bin/character rig layer-proof/Copper-base.glb 1 120
bin/character rig layer-proof/Copper-base.glb 2 60
bin/character layer layer-proof/Copper-base.glb layer-proof/Copper-mask.json
bin/character layer layer-proof/Copper-base.glb layer-proof/Copper-mask.json signal.glb
bin/character rig signal.glb 3 120
```

Two additional plans exercise the original Blender exports in
`tools/rigs/`. Tinker adds an arm punch to a walk while preserving both feet.
The manta layers a tail strike over its swim and protects both wing tips.
Their source clips use centimetre bones and cubic curves respectively.

```sh
bin/character layer tools/rigs/tinker.glb layer-proof/tinker-mask.json
bin/character layer tools/rigs/ray.glb layer-proof/ray-mask.json
```

Copper's mask selects the head, right upper arm, forearm, wrist, grip, both
eyes and jaw. The antenna moves with its parent. The overlay also moves
the hips, leg and supporting arm in the source file. Those tracks stay
out of the mask.

```json
{"schema":1, "base":1, "clip":2, "state":"attack", "name":"Rail signal",
 "nodes":[5,13,15,17,19,20,21,22], "protect":[10,11,16],
 "mode":"add", "weight":1, "start":24, "end":216, "blend":24}
```

- Supply `schema` 1, different zero-based `base` and `clip` IDs, one
  [state](#which-clip-plays-when) including optional `run`, a unique
  nonblank `name` of 1–128 UTF-8 bytes and 1–32 distinct `nodes`.
  Each node must influence the skin, have a palette joint above it and
  have an authored rotation in `clip`. A missing base rotation uses the
  node's rest orientation. Scene roots, top joints, fixed selected nodes,
  hidden collision descendants, reflected or uneven frames and animated
  scales on the selected paths are refused. Near-constant scale keys
  are accepted when positive and uniform within two parts per million
  across all keys and axes, with zero tangents for cubic tracks.
- Optional `protect` lists up to 32 distinct active node IDs. The default
  is `[]`. A protected node and every ancestor must stay outside the mask.
  Blood checks every component of each protected scene matrix after
  reimport at every logical tick. Any difference cancels the edit.
- `mode` defaults to `add`. Blood applies the gesture relative to its
  first orientation in local joint space, using
  `base(t) × inverse(source(0)) × source(u)`. The alternative
  `replace` targets the source's local orientation directly. This also
  works for a held pose on a clip with positive duration. `weight`
  defaults to 1 and must be above 0 and at most 1. It controls shortest
  arc interpolation from the base to the target. An empty gesture fails.
- Both clips must have positive duration up to 1,200 logical ticks.
  The entire source timeline maps onto `start` through `end` inclusive
  in the base clip. Defaults are tick 0 and the base's final tick.
  Use 0 ≤ start < end ≤ base ticks. `blend` defaults to 0. A nonzero
  blend eases in and out **inside** the window, up to 120 ticks per
  ramp. Both ramps must fit. The new clip keeps the base duration.
- The JSON plan is limited to 16 KiB. Omit optional fields to use the
  defaults. Use a regular GLB up to 32 MiB, with room for one of 128 clips.
  The output path must be unused. The new file retains the original
  clips, meshes, materials and all unselected base tracks. It appends the
  new clip and changes the chosen state binding. Keep the original and
  revise the plan to avoid accumulating duplicate keys.
- Check `dry_run`, `bytes`, `source_clip`, `target_clip`, `ticks`,
  `source_ticks` and the resolved plan. `tracks` lists each selected
  node with `source_channel`, `base_channel` (null for rest),
  `target_channel` and the largest local rotation change `peak_deg`.
  `affected_nodes` includes descendants. The `protected` rows give
  `drift_m` and `max_matrix_delta` against the original base.
  The Blood entry point `assets.layer_rig(glb,plan,dry_run)` takes byte
  slices and a boolean. It returns a `Pinned` with the JSON report and
  bytes of the new file, empty on preview, or fails with `GltfError`.

Layering bakes selected local rotations as LINEAR samples at logical
120 Hz intervals. STEP and cubic curves may differ between samples.
State transitions and runtime compression still apply. Foot and wrist
contact here comes from the earlier pin operation. The gaze, hand and
small mouth movements use authored bones. There is no runtime mask
mixer, face tracking, morph animation or automatic contact solve here.

Compare the gesture and gaze from the same camera on both hosts. To see
the original pose, substitute `Copper-base`. To show the boots and the
supporting hand too, omit `--focus` and its four values.

```sh
bin/cast_view strip layer-proof/Copper-layer.pxc layer-proof/detail.ppm --stage --focus -.17 1.25 -.08 14 attack -20 1.45 0 48 72 96 120 144 180 216
node browser/skin/sheet.cjs layer-proof layer-proof/Copper-layer.glb --strip --stage --focus -.17 1.25 -.08 14 attack -20 1.45 0 48 72 96 120 144 180 216
```

## Match a pose across hosts

For the same ground-level view of individual player ticks on both hosts,
use a fixed state, azimuth in degrees (−360 to 360, zero in front), eye
height above the floor (0.01 to 3 metres) and one to eight increasing ticks
(0 to 1,200). The player draws a 1.5 m character with a 27° vertical field
of view, one 448 × 512 frame per tick in a single strip.

```sh
bin/cast_view strip proof/Copper-plus.pxc proof/step.ppm attack -30 .21 0 32 64 120 176 208 236
node browser/skin/sheet.cjs proof proof/Copper-plus.glb --strip attack -30 .21 0 32 64 120 176 208 236
```

The browser writes `proof/Copper-plus-strip-chrome.png`. Both tools replay
object ID 2 from tick zero. Choose one of the eight state names below.
These are player ticks, so idle phase, distance-driven walk and return
from an action can differ from a direct source clip lookup.

For a close-up, put optional `--stage` and `--focus X Y Z FOV` before
the state, in that order. The first adds a directional key, cool rim,
warm fill and dark floor. The second aims at a stage point in metres
(each component −3 to 3) with an 8–75° vertical field of view. Coordinates
here use the 1.5 m preview scale. Subtract the rig's rest bounds centre
in X and Z and floor in Y, then multiply by 1.5 divided by its height.
The default target is (0, 0.75, 0).

```sh
bin/cast_view strip proof/Handoff-grip.pxc proof/grip.ppm --stage --focus -.22 .99 .15 8 attack -26 1.5 32 48 66 80 98 108 120 132
node browser/skin/sheet.cjs proof proof/Handoff-held.glb proof/Handoff-grip.glb --recover --strip --stage --focus -.22 .99 .15 8 attack -26 1.5 32 48 66 80 98 108 120 132
```

For Tern, change the focus X to `.22` and the yaw to `26`, then use
ticks `108 120 132 150 167 180 192 208`.

## What a file may hold

One embedded buffer and PNG or JPEG images. Any number of meshes and nodes up to 1,024. Up to 16 different materials, 256 joints that move something, 128 clips, 262,144 vertices and 524,288 triangles. Joint indices may be u8 or u16. The four strongest of up to eight weights count. Channels may be LINEAR, STEP or CUBICSPLINE. Vertex colours, base colour, normal, roughness and metal, occlusion and emission maps are read. WebGL 2 Play reads those maps on animated characters and static props, including occlusion packed in the red channel of the metal and roughness image. See [browser material checks](browser/skin/README.md#check-material-maps).

Imports in Studio and over MCP rewrite the rest in their own copy with `tools/adopt_glb.py`: WebP pictures, Meshopt, Draco, quantized numbers, moved texture coordinates and shape keys, of which the resting shape stays. They say what they changed or left out.

## Which clip plays when

| State | Names that match, best first | Without a clip |
| --- | --- | --- |
| `idle` | idle, breathe, stand, rest, wait, hover, look | breathes |
| `move` | walk, move, trot, jog, run, fly, swim, crawl, hop | hops along |
| `dash` | dash, dodge, roll, sprint, charge, boost | leans into the run |
| `hurt` | hurt, hit, damage, flinch, react, stagger | recoils |
| `cheer` | cheer, victory, win, celebrate, dance, wave | jumps for joy |
| `attack` | attack, punch, slash, bite, strike, kick, shoot, cast | lunges |
| `jump` | jump, leap, fall, air | stretches |
| `die` | die, death, defeat, knockout, collapse | falls over |

`Armature|WalkCycle_02` matches as walk. So does an only clip called `Take 001` in a file called `Walking.glb`. A character that has nothing but a walk stands in the middle pose of it. Names such as `walk_back` or `turn_left` are used only if nothing better exists. `run` is an optional ninth clip. `move` fades into it at speed.

To choose by hand, store it in the file. `bind_clips` in `tools/character.py` writes this and checks the names:

```json
"asset": {"extras": {"parallax": {"clips": {"attack": "Tail strike", "jump": null}, "stride": 1.2, "yaw": 90}}}
```

`null` asks for the procedural motion. `stride` is the distance one loop of the walk covers, in the units of the file. Leave it out and the importer measures it from the feet. `yaw` turns a model that does not face +Z.

## How it moves

Idle, move and cheer loop. Hurt and attack play once and return. Jump and die hold their last pose. The walk advances with the distance covered, so feet do not slide. Changes fade over a few ticks. State belongs to the object id, never to its place in a list.

The host sends rows of `id, clip, ticks, speed` to `px_actors`: ticks at 120 Hz since the clip began and speed in millimetres per second. `px_heights` sets metres per object. In the browser, `Cast.pose` in [cast.js](browser/skin/cast.js) takes the same values. Neither reads a clock, so a replay looks the same every time.

## Check a change

```sh
make bin/character bin/cast_view
python3 -B tools/test_character.py          # generator, Blender round trip
node browser/skin/test_character.mjs        # browser against desktop, bit for bit
bin/character pack fox.glb fox.pxc
bin/cast_view match fox.pxc                 # GPU against CPU skinning
bin/cast_view bench fox.pxc                 # 1, 16 and 64 characters
bin/cast_view sheet fox.pxc fox.ppm 20      # every clip at four moments
node browser/skin/sheet.cjs out fox.glb     # the same sheet in Chrome
```

[tools/rigs](tools/rigs/make.py) holds two characters made in Blender for these checks. `tinker.glb` has centimetre bones, prefixed names, four materials and a loose part. `ray.glb` has curved keys and an inside-out back that only a double-sided material shows. Both are original work under the licence of this repository.

Older fox and keeper proxies carry five baked motions under `asset.extras.poseView` ([PXP1](assets/pose.blood)). They keep working.

# Keyframing a rigid character

## Watch Mara signal

Create a fresh [Tempest](TEMPEST.md) project from the engine root.

```sh
make all
python3 -I -B tools/px.py new projects/keeper --template tempest --world rime --look cinematic
./bin/parallax --play-project projects/keeper --quality high --safe-fx
```

Fly to the orange coat with **WASD**, press **Enter** to land, walk within 3.2 m and press **Enter** again. Stay facing Mara. She switches from a wave to a nod and points toward the part nearest her cottage. Your marker follows the nearest part to *you*. Either order works. **Space** pauses the gesture with the mission. When the beacon lights, both arms rise.

For an automated view, use `./bin/parallax --tempest-replay projects/keeper --quality high --safe-fx`. Watch the handoff around mission second eight.

## Drive a joint

A clip is a set of local tracks sampled at a common clock. This example rocks the root of a prop through a two-second cycle at 120 Hz.

```blood
priv fn rocking_prop(tick:u64) -> Option<[f32;16]> {
    let keys=[
        engine.BoneKey { tick:0,pose:engine.Bone { roll: -0.3 } },
        engine.BoneKey { tick:120,pose:engine.Bone { roll:0.3 } }
    ]
    let pose=engine.sample_bone(keys,tick,240) ?? return .None
    let rig=engine.empty_rig()
    if !engine.pose_bone(mut rig,pose) { return .None }
    engine.bone_frame(rig,0)
}
```

[Clip sampling](engine/clip.blood) takes 1–64 keys starting at zero, with strictly increasing ticks and one parent. Set the period to zero for a one-shot that holds the last pose. A positive period must exceed the final key time and includes the return to the first pose. Each key eases out to the next with smoothstep. Use `ease:false` for linear timing. Seeking needs only the tick.

Use `engine.blend_bone(a,b,weight)` before posing a joint. A weight of zero selects A, one selects B. Offsets interpolate in metres. Yaw, pitch and roll follow the shortest arc per axis in radians. Insert intermediate keys for deliberate large turns. Invalid tracks, non-finite poses, mismatched parents and weights outside [0, 1] return `.None`. Keep the previous good pose or use a rest pose if input comes from a tool.

Submit the root first (parent −1), then children after their parents. [Rig](engine/rig.blood) validates the hierarchy at insertion and returns column-major world frames for up to 32 rigid joints. For a skinned GLB see [above](#animated-characters).

See `keeper_pose` in [Tempest](tempest.blood) for an example of looping shoulder and wrist tracks blended into a directional cue. Run `make test` for the [track](engine/clip_tests.blood) and [gesture](keeper_tests.blood) cases.
