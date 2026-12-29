# Routing a crowd through a gate

[The crossing](tests/crowd/demo.blood) is an independent Blood caller. Choose the regular 64-person, busy 144-person or full 192-person crossing. Two groups shuttle between 16 stops in the same 36 × 20 m courtyard. Busy and full groups use pairs of adjacent stops to reduce crossing conflicts. Request a centre gate closure and arriving agents route around the north and south ends of the wall. Anyone already in the opening can finish crossing before the gate becomes solid.

The full roster uses 6 m side passages, with the ends of the central barrier at Z ±4 m. The older layouts retain 3.5 m passages and ends at Z ±6.5 m. On that narrower layout with 192 travellers and a continuously closed gate, seed 19 left 41 travellers without a first arrival at tick 12,000. Capacity depends on route geometry. Test both directions under load.

## Use the engine

Depend on `engine` in a Blood package. In a function that can fail with `engine.CrowdError`, create an XZ floor and step it at 120 Hz. X and Z are metres on a level Y-up plane. Velocities are metres per second.

```blood
let space=engine.CrowdSpace { half_x:7.0,half_z:4.0,gate:true }
let gate=engine.CrowdWall { left: -0.5,right:0.5,back: -1.5,front:1.5 }
let stops=[engine.crowd_point(-6.0,0.0),engine.crowd_point(6.0,0.0)]
let courier=engine.CrowdSpawn { id:43,position:stops[0],goal:1,next:0 }
let crowd=engine.crowd_start(space,[gate],stops,[courier])?
let report=engine.crowd_step(mut crowd,false)?
let first=engine.crowd_agent(crowd,0)
```

The half extents range from 1 to 256 m. The shared radius defaults to 0.28 m and accepts 0.12–0.8 m. Supply 1–192 agents with distinct positive u32 IDs, a speed of 0.5–5 m/s (default 2) and a clear spawn. Agent getters use zero-based indices in ascending ID order. Use `crowd_count`, `crowd_agent` and `crowd_goal` to inspect them. Supply 1–16 stops, clear with the gate closed. Goal and next are zero-based stop indices. Equal indices give one trip. Different indices make the agent shuttle, swapping targets within radius + 0.26 m. Leave enough space between stops for distinct arrival zones.

Up to 12 axis-aligned walls fit inside the floor. With `gate:true`, the first is a gate that starts open. Give `crowd_step` the desired open state each tick. A close request excludes the gate from new routes immediately. While `report.closing` is true the gate stays physically open, so draw it clear of occupants. `report.unreachable` counts agents with no current route. Inspect `slowed` for congestion and check `arrivals` per ID over time. A stalled but connected group can have zero unreachable agents.

The engine builds a corner visibility graph and one shortest-distance field per stop when the navigable walls change. Corners use radius + 0.12 m clearance. Static clearance uses a square around each agent. Moving pairs use discs. Both agents steer from the same preferred velocities with up to 0.95 s anticipation. Final contact projection alternates ascending and descending ID order each tick.

The broad phase divides X and Z into 4.25 m strips. Each strip stores a bit per agent. Intersecting nearby X and Z strips selects candidates in stable ID order for the 4 m steering radius and the smaller contact checks. Each move updates both axes. The index uses 6,144 bytes of fixed scratch space and needs no heap allocation. Pair checks remain quadratic in the worst case. Dense groups or geometry too tight for the corner padding can stall, including an occupied gate with obstructed exits. The solver covers one level plane. Slopes, stairs, arbitrary meshes, multiple floors and crowd motion in editable grid-game projects remain outside this example.

## Save and resume

Allocate `crowd_save_size(crowd)` bytes, at most `engine.MAX_CROWD_SAVE` (6,192 bytes). `crowd_save(crowd,mut bytes)?` returns the number written. Recreate the original scene and initial roster, then call `crowd_load(mut crowd,bytes)?`. PXCW version 1 stores 48 header and checksum bytes plus 32 per agent, little-endian. The layout fingerprint and checksum detect mistakes and accidental corruption. The decoder checks the clock, counts, IDs, trip direction, positions, velocity and overlaps before replacing live state. Future gate requests belong to the caller. The tick cap is 40 million.

## Verify independently

From a checkout with the pinned Blood compiler, Python 3 and Node on Linux, use a new output path. The script copies the two packages into a temporary workspace, compiles native and WebAssembly libraries and writes both libraries, snapshots and `report.json`. The optional stress run checks 80 seeds and three schedules.

```sh
"$BLOOD" test engine --release -k crowd
python3 -IB tests/crowd/check.py ../crowd-proof --stress
```

All three rosters run seeds 1 and 42 for 6,000 ticks with the gate open, closed, or requested closed for ticks 696 through 3,000 inclusive. The harness compares all 6,001 saved states per run byte for byte between native and Node Wasm. Six times per run, a second native instance and the Wasm instance restore a native checkpoint after starting with the other roster and a different seed, reject damaged data, then continue against uninterrupted native play. It checks body separation, every wall and each centre line traversal from the actual positions. The regular and busy tick 700 snapshots must match the four original digests.

For seed 1 the two groups produced these totals in the test courtyard. Arrivals include repeat journeys. The comparison runs without a GPU.

| Agents | Gate | Centre traversals | Detours | Arrivals | First closed tick |
| --- | --- | --- | --- | --- | --- |
| 64 | Open | 176 | 52 | 189 | — |
| 64 | Closed | 0 | 216 | 180 | 1 |
| 64 | Toggle | 96 | 126 | 182 | 816 |
| 144 | Open | 244 | 251 | 414 | — |
| 144 | Closed | 0 | 403 | 335 | 1 |
| 144 | Toggle | 113 | 338 | 374 | 814 |

The optional Wasm sweep covers seeds 0–79 for each schedule. It checks closure by tick 3,000 on the toggle schedule and reports first arrivals against a 6,000-tick target. All 240 regular runs met the target. With 144 agents, 239 of 240 runs met it. In the closed run for seed 56, agent 142 first arrived at tick 6,003. The harness lists late IDs in `busy_stress` and follows any delayed trips for at most another 6,000 ticks to check for a persistent stall. The longest busy gate drain was 171 ticks.

## Demo ABI

Allocate an opaque `px_size()` byte block aligned to 16 bytes. Query the size for every library version because the in-memory capacity has grown. In Wasm instantiate with no imports, call `__wasm_call_ctors?.()` then use `blood_alloc(size,16)` and `blood_free(pointer,size)`. Use `px_reset(p,seed)` for IDs 1–64, `px_reset_busy(p,seed)` for IDs 1–144 or `px_reset_full(p,seed)` for IDs 1–192. Each starting team holds half the IDs. All resets and `px_step(p,open)` return 1 for success. Pass open as 0 or 1.

Use separate storage for snapshots. `px_limit()` gives the maximum size of 6,212 bytes, including the seed and two crossing counters. Pass that capacity to `px_save(p,bytes,length)` and keep only the returned length, 2,116 bytes for regular, 4,676 for busy or 6,212 for full. A zero return means the save failed. `px_load(p,bytes,length)` accepts those exact lengths, including earlier regular and busy checkpoints, and restores the saved roster. It returns 1 for success. Getter indices and fields are zero-based.

| Function | Fields in order |
| --- | --- |
| `px_agent(p,i,k)` f32 | ID, X, Z, velocity X and Z, starting team (0 left, 1 right), current goal X and Z, arrivals |
| `px_wall(p,i,k)` f32 | min X, min Z, max X, max Z. Skip wall zero while the gate is open |
| `px_stat(p,k)` u32 | tick, agent count, actual gate open, total arrivals, agents below 0.4 m/s, start-of-tick pairs closer than 1 m, contact corrections, cumulative centre traversals, cumulative detour traversals, wall count, closing, unreachable agents, steering pairs |

## Cross a bridge above another crowd

The [walkway API](engine/walkways.blood) attaches up to four rectangular
decks to a 120 Hz clock. Each runs an ordinary planar crowd in its own
local XZ coordinates. A deck can be level, slope down from a ridge,
or have a flat centre between two ramps. This keeps the planar save
reader and all its lane, gate and steering rules unchanged.

Use `CrowdError { why }` for setup, stepping and saves. Supply metres
and Y up. This example places walker 4 on the bridge. A second
walker 4 passes underneath. Both keep their own paths and velocities.

```blood
let w=engine.walkways()
let high=engine.WalkDeck { id:17,origin:[0.0,3.0,0.0],crest:4.0,grade:0.375,
                          space:engine.CrowdSpace { half_x:12.0,half_z:3.0 } }
let low=engine.WalkDeck { id:5,along_z:true,
                         space:engine.CrowdSpace { half_x:3.0,half_z:12.0 } }
let gap=engine.walkway_clearance(high,low)?
let a=engine.CrowdSpawn { id:4,position:engine.crowd_point(-10.0,0.0),goal:0,next:0 }
let b=engine.CrowdSpawn { id:4,position:engine.crowd_point(0.0,-10.0),goal:0,next:0 }
engine.walkways_add(mut w,high,[],[engine.crowd_point(10.0,0.0)],[a])?
engine.walkways_add(mut w,low,[],[engine.crowd_point(0.0,10.0)],[b])?
for _ in 0u64..610 { engine.walkways_step(mut w,[])? }
let bridge=engine.walkways_agent(w,17,0)
let quay=engine.walkways_agent(w,5,0)
```

- `origin` is the centre of the top face, within ±8192 m per world
  axis. The slope axis is X unless `along_z` selects Z. `crest` is the
  central flat half-length, zero to the deck's half extent.
  `grade` is the vertical drop per horizontal metre on either side,
  0–0.5. Both default to zero. Height at local coordinate u along
  the slope axis is `origin.y − grade × max(0, abs(u) − crest)`.
- Specify vertical slab `thickness` of 0.02–8 m (default 0.25)
  and walker `height` of 0.25–8 m (default 1.85). The lower deck
  additionally reserves its grade times its crowd radius to keep
  clearance at the edge of an upright walker.
- `walkway_clearance(a,b)?` reports `upper`, `lower`, the smallest
  gap in `metres` and remaining `spare` after headroom. Zero IDs
  indicate disjoint footprints. The solver checks the overlap corners
  and every crest intersection. A negative spare blocks attachment.
- Use a unique positive u32 deck ID. The pair of deck and walker IDs
  identifies an agent. Add 1–192 per deck before the first tick.
  For independent local walls, stops and spawns use the ordinary
  crowd limits. Each deck can request its own gate. Pass a list of
  distinct gated deck IDs to `walkways_step` to request opening.
  Other gates request closure. A malformed request advances no deck.
- `walkways_count` returns the number of decks. Iterate `walkways_at`
  in increasing ID order. `walkways_people(w,id)` gives the walker
  count or zero for a missing deck. Use `walkways_agent(w,id,index)`
  in local ID order. Read `agent` for the full planar state, `ground`
  for the deck ID, XYZ position and unit normal, and `velocity` for
  world XYZ m/s tangent to the grade. The preferred speed is horizontal.
  At the crease itself the normal is up. Query any in-bounds local XZ
  point through `walkways_ground(w,id,[x,z])`. Missing lookups return
  `.None`. `walkways_report` returns the per-deck gate and traffic
  counters. Use `walkways_tick` for their shared clock.

### Find the right walker under a bridge

```blood
let actor=engine.walkways_find(w,17,4)
let down=engine.WalkRay { origin:[0.0,12.0,0.0] }
let crossing=engine.walkways_pick(w,down)?
let underneath=engine.walkways_pick(w,engine.WalkRay { origin:down.origin,deck:5 })?
```

Look up a loaded actor by deck and local ID independent of slot.
A missing pair returns `.None`. Pick from a world origin within
±16384 m on each axis, with unit XYZ direction, positive reach at
most 32768 m and deck zero for all floors or a loaded ID. Defaults
are straight down, 256 m reach and every floor. Set `slabs:false`
to see through a bridge or `walkers:false` to isolate the deck.
An unknown deck, invalid ray or both kinds disabled fails with
`CrowdError` before the scan.

The first two hits return as `first` and `next`. Each provides deck,
actor, distance in metres and world point. Zero deck means absent.
Zero actor on a hit means a slab. Ties sort by ascending deck then
actor. `total` and `walkers` count distinct hits at all depths. The
bounded query tests each sloping deck including sides and underside,
then each walker's upright clearance cylinder at the resolved floor
height. Starting inside counts at zero metres. Mesh detail,
decorative obstacles, rails and gate visibility are outside this
query.

### Place a lead walker's shoes

Handle `FootingError { why }` for these calls. Begin at tick zero.
Choose a deck at most 64 m on a side and radius at least 0.26 m.
The example continues the setup above from before the tick loop.

```blood
let gait=engine.walkways_gait(w,17,0,[1.0,0.0])?
engine.walkways_step(mut w,[])?
if engine.walkways_agent(w,17,0) is .Some(state) {
    let p=state.agent.position
    let _=engine.gait_step(mut gait,engine.walkways_tick(w),[p.x.to_f64(),p.z.to_f64()])?
    let fitted=engine.walkways_pose(w,17,0,gait)?
}
```

`fitted.pose` contains the world-space legs and sole poses.
`fitted.normal[0]` and `[1]` give the left and right surface normals.
Place the bottom of each boot at its sole point. Incline the toe
direction to stay tangent to its own normal. Each grade is concave,
so a tangent sole that spans a crease can overhang the lower face.
Check `legs[j].miss` for unreachable ankles. Keep the gait speed
limit of 3 m/s, including contact corrections. Use a simpler distant
model or reinitialise on a fresh route after a discontinuous move.

### Restore one crossing

Reserve `walkways_save_size(w)` bytes or `MAX_WALKWAYS_SAVE` (25060).
`walkways_save(w,mut bytes)?` returns the used length. Recreate the
same decks in any order and call `walkways_load(mut w,bytes[0..n])?`.
PXWY v1 stores a 16-byte little-endian header, each 68-byte geometry
record and its intact PXCW v1 in deck ID order, and a four-byte
damage checksum. All clocks and floors validate before replacement.
Keep any custom gait history or game actions separately.

Ordinary walkway scenes keep their original floors. The fixed-deck
capacity test steps four groups of 192 for twelve ticks and restores
their 25,060 bytes.
There is no arbitrary mesh sampling, pitch-aware obstacle impulse
or interaction through a ceiling.

## Connect walkways with timed transfers

`WalkTransit` owns an independent copy of two to four tick-zero decks.
Supply an empty people slice to `walkways_add` for an unoccupied
destination. The standalone `crowd_start` still requires a walker.
Give each pedestrian a unique positive ID across the whole network.

```blood
let w=engine.walkways()
let start=engine.crowd_point(-4.0,0.0)
let end=engine.crowd_point(4.0,0.0)
let stops=[start,end]
let lower=engine.WalkDeck { id:3 }
let upper=engine.WalkDeck { id:8,origin:[0.0,4.0,0.0] }
let visitor=engine.CrowdSpawn { id:71,position:start,goal:1,next:1 }
engine.walkways_add(mut w,lower,[],stops,[visitor])?
engine.walkways_add(mut w,upper,[],stops,[])?
let lift=engine.WalkLink { id:12,from:3,board:1,to:8,landing:1,goal:0,ticks:120 }
let route=engine.transit_start(w,[lift])?
for _ in 0u64..500 { engine.transit_step(mut route,[])? }
let owner=engine.transit_owner(route,71)
let car=engine.transit_ride(route,12)
```

Links use **zero-based stop indices** and positive unique link IDs.
Each of 1–16 directed links carries one passenger for 1–72,000 ticks
at 120 Hz. Only one link may depart from each boarding stop. A walker
with equal goal and next stop boards after reaching that stop. A
two-stop patrol stays on its own floor. At the far end, the walker
keeps their ID and preferred speed. They enter at `landing` with
zero starting velocity and set both stops to `goal`. A goal can
itself feed another link, including a loop. The destination floor
defines personal radius and headroom.

Each step takes the same open gate IDs as `walkways_step`. Invalid
requests leave all floors and seats intact. Arrivals run first in
ascending link ID order. A full 192-person floor or another walker
within one diameter keeps the passenger on the link. Free seats
then take the lowest eligible ID in each queue. A rider must be
within one radius plus 0.26 m of the stop and have clear access.
The floor solvers then steer everyone on the decks. A newly landed
traveller therefore has one floor step before the next observation.
Sustained competition can starve a higher ID. There is no automatic
rerouting, timeout or deadlock resolution.

- `transit_owner(route,id)` identifies one deck or link. Zero in a
  field means absent. Unknown IDs return `.None`. Use
  `transit_find(route,id)` to read a walker on a floor. During a
  trip, call `transit_ride(route,link)` for actor ID, actual boarding
  position, source and destination stops, departure and due tick,
  hold state, capacity and current blocker ID. A held passenger may
  clear on the following tick if the blocker moved during steering.
- `transit_tick` and `transit_population` cover the whole network.
  `transit_people`, `transit_report` and `transit_at` cover a deck.
  `transit_pick` sees only slabs and people on the decks. Cab motion
  and collision during a trip are outside the deck solver.
- Reserve `MAX_TRANSIT_SAVE` (25,056) bytes or call
  `transit_save_size(route)` for the current size. Keep the length
  returned by `transit_save(route,mut bytes)?`. Recreate the network
  and use `transit_load(mut route,bytes[0..n])?` for one atomic load.
  PXTR v1 binds the original floor layouts, shapes and links. It
  stores a 28-byte header, a 16-byte seat record per link, each
  active floor in PXCW v1 layout and a trailing damage checksum.
  The roster must be complete, unique and reachable along the
  authored routes within the recorded time. This check does not
  authenticate a player's actions.
