# Rigid box piles

A Blood game can push a crate off a moving pile, take away a support and
save the resulting tumble. The same 120 Hz solve runs headlessly, in a
native library and in browser Wasm. The [tower](tests/bodies/demo.blood)
is a standalone consumer. Its foot, gravity and strikes are game code.

## Build a small world

Depend on `engine`. In a function that handles `engine.BodyError { why }`,
make the world once. Distances are metres, +Y is up and vectors have XYZ order.

```blood
let w=engine.box_world()
engine.box_add(mut w,engine.BoxBody { id:1,kg:0.0,center:[0.0,-0.25,0.0],size:[12.0,0.5,12.0] })?
engine.box_add(mut w,engine.BoxBody { id:27,center:[0.0,0.5,0.0] })?
engine.box_add(mut w,engine.BoxBody { id:31,center:[0.0,1.5,0.0] })?
engine.box_impulse(mut w,31,[0.0,1.85,0.15],[2.5,0.0,0.0])?
for _ in 0u64..120 { engine.box_step(mut w,[0.0,-9.81,0.0])? }
let stats=engine.box_stats(w)
let upper=engine.box_by_id(w,31)
```

- Add up to 16 bodies including static scenery. Each ID is a distinct
  positive u32. Iterate `box_at(w,index)` from zero to `stats.count` exclusive
  in ascending ID order. Store the ID across additions or removals.
- `size` gives full lengths of 0.125–64 m along local axes. `center` is
  within ±8192 m per world axis. `rotation` is a unit local-to-world XYZW
  quaternion. Initial faces may touch. Interpenetrating spawns involving
  a dynamic body fail. A default box is a 1 kg unit cube at rest.
- Use 0.1–100 kg for dynamics. Zero kg fixes the body and requires zero
  motion. `velocity` and `spin` are world vectors bounded to 400 m/s and
  256 rad/s in magnitude. `friction` ranges from 0 to 2 (default 0.6),
  `bounce` from 0 to 1 (default 0). Pairs use geometric mean friction
  and the greater restitution. Bounce activates above 0.6 m/s approach.
- `box_impulse(mut w,id,world_point,impulse_ns)` applies a linear impulse
  at the given point. A lever arm creates angular momentum. Keep the point
  within 64 m of the centre and impulse magnitude at or below 40000 N·s.
  The resulting motion must also pass the speed checks.
- `box_remove(mut w,id)`, adding or striking a body wakes the whole world.
  A changed gravity vector wakes it on the next `box_step`. Supply gravity in
  m/s² up to magnitude 100. A step advances exactly one tick or leaves the
  world intact on error. Check `why` before retrying. Use a smaller impulse
  or thicker geometry if the substep budget was exhausted.
- `stats` reports tick, count, number of sleeping dynamic bodies, internal
  substeps, peak sampled penetration in metres and contact points carrying
  normal impulse in the last substep. Sleeping keeps the last contact
  measurements with zero new substeps. Edits reset the measurements.

## Save mid-impact

`box_save_size(w)` gives the exact size. Call `box_save(w,mut bytes)` with
that many bytes or a buffer of `engine.MAX_BOX_SAVE` (2564). A short buffer
stays untouched. Pass only the written prefix to `box_restore(bytes)`.
Replace the world on success. Store the game's future actions separately.

PXBX v1 uses a 64-byte little-endian header, 156 bytes per body and a
four-byte damage checksum. The header preserves tick, quiet time, gravity
and contact observations. Body rows hold the stable ID and 19 binary64
numbers for centre, dimensions, orientation, velocities and material.
The reader checks version, size, counters, order, ranges and checksum
before returning a new world. Use trusted saves. The checksum provides
no authentication.

## Reproduce the tower

Use the workspace Blood toolchain plus Python 3, Node, Chrome and Playwright.
`BLOOD`, `PARALLAX_CHROME` and `PARALLAX_PLAYWRIGHT` select alternate paths.
Run from the root with a fresh output directory.

```sh
blood test engine --release
blood test engine --asan
python3 -IB tests/bodies/check.py --proof proof
```

The check builds the engine and consumer together in a disposable
two-package workspace. Use `--build proof` for the two libraries alone.
Native, Node and an offline Chrome page compare snapshots after each tick.
During the minute hold each host checks repeated body bytes against tick
120 before omitting duplicates from the trace. Eleven checkpoints start
parallel worlds and compare every subsequent byte until the next restore.
The test also measures the lowest cube corners independently of the solver.

| Action | Hold | Result with the supplied five 1 kg cubes |
| --- | --- | --- |
| Remove support 2 | 7200 ticks | Top falls left to X −6.45 m, pile sleeps after 405 more ticks |
| Strike 12 with (6, 0, 1) N·s | 120 ticks | Top falls right to X 5.99 m, pile sleeps after 472 more ticks |

In this fixture the largest horizontal drift through the first minute is
0.409 mm or less. The bodies sleep by tick 60. The side strike briefly
produces about 11.12 mm of sampled overlap. Floor intrusion stays below
0.025 mm. These measurements apply to the supplied scene only.

### Tower ABI

Call `__wasm_call_ctors` if present. Borrow a 16-byte aligned buffer of
`px_boxes_size()` bytes per world, using `blood_alloc(size,16)` in Wasm.
Initialise it with `px_boxes_reset(w)` or a successful restore. Keep all
buffers distinct. Release each Wasm allocation with `blood_free(ptr,size)`.
The in-memory layout is opaque. Scalars are u32 except where indicated.

| Function | Contract |
| --- | --- |
| `px_boxes_reset(w)`, `px_boxes_step(w)`, `px_boxes_drop(w)` | Reset tower, advance one tick or remove foot 2. Return 1 on success, 0 on refusal. |
| `px_boxes_push(w,id,x,y,z)` | f32 impulse in N·s, world offset (0, 0.35, 0.18) m from centre. Returns 1 on success. The demo refuses magnitudes above 6.5 and targets moving faster than 1 m/s. |
| `px_boxes_stat(w,k)` | 0 count, 1 tick, 2 contacts, 3 sleeping count, 4 support present, 5 substeps |
| `px_boxes_get(w,index,k)` | f32 fields 0 ID, 1–3 centre, 4–6 full size, 7–10 XYZW, 11 kg, 12 asleep, 13–15 velocity, 16–18 spin. Out-of-range queries return 0. |
| `px_boxes_save(w,ptr,len)`, `px_boxes_restore(w,ptr,len)` | Return bytes written or restore success (1), zero on failure. Native buffer lengths are size_t. |

## Solver boundary

Oriented boxes use 15 separating axes. Face contacts clip the incident
quad to the reference face. Skew edges use finite closest points. The
solver applies linear and angular impulses using solid-box inertia,
a unilateral normal and a shared Coulomb friction disk. Pair order follows
IDs. A substep uses at most 960 candidate points and 96 alternating passes.
The world sleeps together after 60 quiet ticks with small overlap.

This is a small discrete solver. Adaptive substeps bound pre-solve tip
travel to half the thinnest dimension, up to 64 substeps per tick.
Speculative contacts can rebound early. Rotation or an unexpected impact
within a substep can still cause overlap. The thin-wall test covers a
360 m/s axis-aligned hit against a 125 mm wall. For a continuous
translation query see the engine's separate `sweep_boxes` API. There are
no curved shapes, gyroscopic precession, per-island
sleep, terrain contacts or automatic project component bindings here.

## Take a moving box out of memory

Use a `BoxPage` when one square owns an isolated group of boxes, including
their supports.

The [Blood API](engine/box_page.blood) uses metres and a 128 m square centred
on (128 × rx, 128 × rz). Supply the 32-byte world index hash and coordinates
from −32 to 31. Gravity is fixed for the lifetime of the page. Spawning
validates 1–16 boxes and their IDs with the ordinary box rules. Each box's
swept world-aligned bounds must remain inside the square throughout each tick.

```blood
let site=engine.BoxSite { world:index_hash,rx:0,rz:0 }
let page=engine.box_page(site,boxes)?
engine.box_page_impulse(mut page,0,21,point,[6.4,3.0,0.0])?
let _=engine.box_page_advance(mut page,19,19)?
let cold=[0u8;2648]
let n=engine.box_page_evict(mut page,mut cold)?
// At this point box_page_stats(page).count is zero. The cell can be reused.
// Read the authored boxes from the verified square again before returning.
page=engine.box_page_restore(site,boxes,cold[0..n])?
let progress=engine.box_page_advance(mut page,154,11)?
```

- Keep the page clock and the game clock separate. While the page is absent
  only the game clock advances. Save that clock and any external actions with
  the cold bytes. On return hold interaction until `progress.remaining==0`.
  Each call can advance 1–30 fixed ticks, limited by the requested target.
  A failed batch leaves the prior tick and all bodies intact. A caller can
  also evict a partially caught-up page during a rapid reversal.
- `progress.first` gives the first normal impulse in a batch, ordered by
  tick, substep, ascending ID pair and solver point order. Its `tick` is zero
  when none occurred. The point is in world metres, normal points from
  `a` to `b`, and impulse is in N·s. A resting load can report repeatedly.
  For a single ordinary world, `box_step_contact` returns the same detail.
- `box_page_at`, `box_page_body`, `box_page_stats` mirror the box APIs.
  `box_page_size` returns the exact output length, or zero for an empty slot.
  `box_page_save` leaves the page active. `box_page_evict` empties the
  active slot only after a successful write. A short buffer stays untouched.
- PXBP v1 uses 308–2,648 bytes. Its 80-byte header contains the magic,
  u32 version, index hash, u32 square indices (rx+32, rz+32) and SHA-256 of
  the initial PXBX including gravity. An unchanged PXBX v1 and four-byte
  damage checksum follow. Word order is little endian. Loading checks the
  source, body definitions and fixed poses before returning a new page.
  These are local trusted saves. Changing the index or authored island
  requires loading the original revision or starting over.
- The game must provide every collider that can interact with this group.
  Cross-square motion, forces from absent neighbours and moving supports
  driven by outside input need a shared active simulation. A page does
  not promote arbitrary Studio scenery automatically.

### Read the full motion of a box

`box_bounds(body)?` returns the current world-space axis-aligned bounds.
For motion use `box_step_swept(mut world,gravity,mut bounds)?` with a
`BoxSweep` slot per active body. It returns the same contact as
`box_step_contact`. Read the first `box_stats(world).count` slots, in
ascending ID order. Each has an `id`, a `dynamic` flag (positive mass),
and `low` and `high` XYZ limits in metres. A refused step leaves both
the world and the output array untouched.

For each solver substep the engine includes both endpoint poses and
conservative padding for the corners' arcs between them. A horizontal
spinning beam can remain above a walker while a corner sweeps farther
sideways than either endpoint. A box page applies the same conservative
test at its boundary. Leave margin near an edge since the bounds can
overestimate motion. This records the swept region for queries and
[crowd routing](CROWD.md). The box contact solver still uses bounded
adaptive substeps.

## Attach a breakable hinge

Use [HingeWorld](engine/hinge.blood) when a dynamic child rotates about
one fixed bearing. The rest of the boxes use the same contact solver.
Supply 2–16 boxes in metres, kilograms and seconds. Keep Y up and give
each of 1–8 hinges its own positive u32 ID. The hinge and box IDs have
separate namespaces. A static box can carry several hinges. Each child
takes one pin. Start at rest or set only angular motion about the axis,
including the corresponding tangential centre velocity.

```blood
let boxes=[engine.BoxBody { id:2,kg:0.0,center:[0.0,0.0,-1.1] },
           engine.BoxBody { id:8,kg:2.0,center:[1.0,0.0,0.0],size:[2.0,1.0,1.0] }]
let pins=[engine.Hinge { id:73,support:2,child:8,pivot:[0.0;3],
                        axis:[0.0,0.0,1.0],limit:1.0 }]
let h=engine.hinge_world(boxes,pins)?
let kick=engine.BoxKick { id:8,at:[2.0,0.0,0.0],impulse:[0.0,1.0,0.0] }
let first=engine.hinge_step(mut h,[0.0;3],[kick])?
let reading=engine.hinge_read(h,73)
let bytes=[0u8;2900]
let n=engine.hinge_save(h,mut bytes)?
let resumed=engine.hinge_restore(boxes,pins,bytes[0..n])?
let next=engine.hinge_step(mut resumed,[0.0;3],[])?
```

- `pivot` is a world point within 64 m of both centres. `axis` is a
  unit world vector, default +Y. `limit` is the maximum bearing impulse
  in N·s per 120 Hz tick, 0.0001–100000 inclusive. The default limit
  is 1 N·s and the default pivot is the origin.
- `hinge_step` applies 0–16 world-space kicks in caller order using the
  box impulse limits. It returns the first carrying contact in the tick.
  For one pair, call `hinge_step_pair(mut h,gravity,kicks,a,b)?` instead.
  It ignores earlier contacts with other bodies when choosing the
  observation. Contacts still affect the solve. Missing bodies, invalid
  input or too many substeps leave the old world intact.
- Use `hinge_stats`, `hinge_at` and `hinge_body` as for ordinary boxes.
  `hinge_read(h,id)` returns the pin, signed speed in rad/s, total child
  kinetic energy in joules, separation of the original anchors in metres
  and the bearing's linear reaction vector and magnitude. The reaction
  is the change of the child's momentum less external impulses,
  including kicks, gravity and contacts. It includes radial support.
- Compare the cumulative vector magnitude with the limit after every
  substep. On overload, the solver records the attempted reaction,
  `broke` tick and one-based `substep`, then repeats that substep without
  the pin. These values stay available during the collapse. A held pin
  has zero failure counters. Its load is the latest solved tick's value.
  A sleeping world retains that reading until it wakes.
- Contact impulses use the child's single angular degree of freedom
  and solid-box inertia about the pin. A released child regains full
  linear and angular motion. Hinged worlds target at most one eighth
  of the smallest dimension of travel before contact resolution, with
  the same 64-substep ceiling. Each retry releases at least one pin,
  giving at most nine solves per substep.
- `hinge_save_size` is exact. PXHJ v1 stores a 44-byte header with the
  hinge count and a SHA-256 digest of the original boxes and pins,
  36 bytes per pin in ID order, an unchanged PXBX v1 and a four-byte
  damage checksum. The range is 464–2900 bytes. Load with the original
  specs in any order. These are trusted local checkpoints.

The hinge is a fixed-axis joint with a linear shear threshold. Moving
parents, reattachment, angular stops, fatigue, and breakage under pure
torque need additional rules. A box placed in the swing can act as
a physical stop. The contacts remain discrete.

### Use a swinging or fallen gate in a crowd route

`hinge_step_swept(mut h,query,kicks,mut paths)?` returns the same first
contact and commits one tick. `HingeQuery` defaults to gravity
`[0.0,-9.81,0.0]` and `pair:[0,0]` for any contact. Supply two nonzero
box IDs in either order to narrow the contact observation. Reserve one
`BoxSweep` per body. Each sweep includes the arc around the off-centre
bearing, plus all free motion if the hinge breaks during the tick.

For a crowd and a gate, replace both separate ticks with one operation.
Handle `CrowdError` and `BodyError`. Use the same layer, permanent static
walls and twelve-wall budget as [other moving obstacles](CROWD.md).

```blood
let paths=[engine.BoxSweep {};16]
let query=engine.HingeQuery { pair:[8,9] }
let plan=engine.crowd_hinge_step(mut crowd,mut h,false,engine.CrowdLayer {},
                                 query,[],mut paths)?
```

When `plan.route.blocked_agent` is zero, both worlds advance and
`paths` receives the complete sweeps in ascending body ID order.
`plan.route.ids` lists the diverted walkers up to `plan.route.diverted`.
A veto names the agent and the blocking ID in `plan.route.blocker`.
Inspect `plan.blocked` for the offending sweep and `plan.bearing` for
the proposed reaction and failure time if the blocker has a hinge.
`plan.contact` describes the proposed box step even on veto. Both
worlds, pending kicks and the output array remain untouched on veto or
failure. Retry the same tick with revised inputs. A conservative box
can block empty space beside a diagonal panel. Walkers never push the
panel or receive an impact impulse.

The engine tests include an off-centre corner crossing that both
endpoint poses miss. A second case vetoes an impact that would break
the pin. Four walkers take two 720-tick routes around a swinging or
fallen gate, with five paired restores on each route.
