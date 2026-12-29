# Float tanks and breakable moorings

Build a lock, tipping float, lifting gate or breakaway mooring from the same
[rigid boxes](BODIES.md) and [joint trees](CHAINS.md) used for dry mechanisms.
All calculations run in Blood. No graphics, file access or wall clock is
required. One call advances one 1/120 s tick. Distances are metres, Y is up,
mass is kg, rotations are XYZW and world angular speeds are radians/s.

## A minimal flooded mooring

```blood
let bodies=[
    engine.BoxBody { id:4,kg:0.0,center:[-1.2,0.75,0.0],size:[0.25;3] },
    engine.BoxBody { id:7,kg:40.0,center:[0.0,0.75,0.0],size:[0.5;3] }
]
let joints=[engine.ChainJoint { id:9,a:4,b:7,pivot:[0.0,0.75,0.0],limit:4.0 }]
let tank=engine.FloatTank { area_m2:1.0,initial_m3:0.4 }
let w=engine.float_world(bodies,joints,tank,[7])?
for _ in 0u64..37 {
    let _=engine.float_step(mut w,engine.FloatDrive { flow_m3_s:1.2 },[])?
}
let saved=[0u8;552]
let n=engine.float_save(w,mut saved)?
let resumed=engine.float_restore(bodies,joints,tank,[7],saved[0..n])?
```

The mooring holds the cube at its centre. Water reaches the cube at 0.5 m.
Until fully submerged, volume in the tank is level minus 0.25 times the
immersed height. At tick 36 the tank holds 0.76 m³. Buoyancy minus weight
stays just below the 4 N·s limit. Tick 37 reaches 0.77 m³ and the pin opens.
`float_joint(resumed,9)` identifies the first broken tick, substep and
attempted impulse. The released body continues floating freely.

## Three integration points

* `box_immersion(box,level)` clips all six faces of the oriented box at a
  horizontal plane. The volume and first moment use tetrahedra relative
  to an interior point on the waterline, so the cap has zero volume.
  `Immersion` reports `fraction`, `displaced_m3` and world `centre`.
  Dry boxes return their centre. Levels lie within ±8192 m.
* `box_float_load(box,WaterPlane { level,current })` takes one local water
  sample. Feed the `applied` field to
  `chain_load_step(mut world,drive,kicks,loads)` with standard gravity.
  A `BoxLoad` is a world-space force through the centre of mass and a
  world-space torque about it. Limit each vector magnitude to 10 million
  N or N·m. Kicks happen first. Continuous loads, including gravity,
  share each actual solver substep. The old `chain_step` uses zero
  continuous loads and retains its existing contract.
* `float_world` owns a chain, tank geometry, enrolled body IDs and water
  balance. `float_step(mut w,drive,kicks)` solves displacement, applies
  the loads and updates the tank. IDs, topology, contact query and
  deliberate joint release follow the chain API. 16 total input slots
  include one load for each enrolled body. Errors leave the previous
  tick available.

Lift is 9.81 × density × displaced volume in newtons, applied at the
submerged centroid. Drag uses the velocity there, including spin and
relative XZ current. It removes d/(120 + d) of the directional relative
speed in isolation, using the effective inverse mass including rotation.
Here d is drag times immersed fraction. `FloatLoad` exposes lift, drag,
torque, immersion and the resulting continuous load. A load is sampled
once per tick and held constant in world space over its substeps.

## What the tank models

* Enrol 1–8 unique dynamic boxes by stable ID. A box must weigh at least
  1/8 of its fully displaced water mass. Use 1–2000 kg/m³ density
  (default 1000), 0–120/s drag (default 12) and signed horizontal current
  up to ±8 m/s per component (default still).
* Use bed and rim within ±8192 m and 0.125–64 m apart (defaults 0, 2).
  Tank area is 0.1–4096 m² (default 4), at least 110% of the sum of the
  maximum horizontal projections of the enrolled boxes. For side lengths
  a, b, c this projection is √((ab)² + (bc)² + (ac)²). The bound keeps the
  volume equation monotonic at every angle. The initial volume (default
  2 m³) must fit below the rim including displacement.
* At the start of a tick the requested flow in m³/s defaults to zero and
  is bounded by ±4 times tank area. Positive flow fills and negative flow
  drains. Drain stops at empty. Wet volume is clipped between bed and
  surface. The new level solves area × depth − displacement = volume by
  44 bisections. Both filling and body motion can cause overflow.
  `initial + added = volume + drained + spilled` up to roundoff.
* The tank is horizontally uniform across enrolled bodies. It models one
  connected water volume, without surface propagation or a momentum grid.
  Horizontal current is prescribed. Provide physical bed and walls using
  colliders where needed. Dry supports consume no water volume. Keep
  enrolled boxes from intersecting to avoid double-counting displacement.
  The separate sampled-plane operation can take a local wave height and
  current from another simulation. It does not update the external field.

## Inspection and recovery

`float_state` returns surface level and the water, displacement, added,
drained and cumulative spill volumes. `FloatReport` returns the level
used for the just-applied loads, total lift, spill this tick and chain
solver diagnostics. `float_read(w,id,current)` samples the current pose
of an enrolled body. It can differ from the report after movement.
`float_stats`, `float_body`, `float_at` and `float_joint` expose the
usual box and pin observations. Stable IDs survive reordered authoring.

`float_predict(w,drive,kicks,body,joint,ticks,mut samples)` evaluates a
constant valve setting on a copy. Supply 1–240 `FloatSample` slots, one
per requested tick. Kicks and deliberate release apply once. The first
sample is one tick ahead. Samples include the body pose, level, spill,
joint load, first broken tick and rupture count. A prediction exceeding
2048 solver attempts fails without publishing a partial forecast.

Use `float_save_size` bytes, up to `MAX_FLOAT_SAVE` (3296). PXFL v1
contains the tank and enrolment fingerprint, four water counters, an
unmodified PXJC checkpoint and checksum. Recreate the same authored
definitions for `float_restore`. It checks the layout, nested state,
capacity and water budget, then recomputes level and immersion. These
are trusted local checkpoints. For untrusted progress validate the play
history separately before replacing a live game.

Run `blood test engine --release` and `blood test engine --asan` with
the workspace compiler. The fixtures cover clipping, righting torque,
drag, bed intersections, balanced reactions, metering, overflow,
rupture, release, reordered saves, prediction and invalid requests.
