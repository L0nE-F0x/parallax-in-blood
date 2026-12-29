# Tidal loads on jointed bodies

The `tideforce` package bridges [breakable box assemblies](CHAINS.md)
and the finite-volume shallow-water field in `play`. Each 120 Hz tick
reads the current grid, clips the oriented boxes against the individual
water columns, applies buoyancy and drag to each body, returns opposite
horizontal drag momentum to each touched cell, advances both solvers
and commits the pair together.

## A mooring in a current

Declare dependencies on `play`, `engine` and `tideforce`. In a function
that propagates `engine.BodyError`, build the authored shapes once.

```blood
let water=play.basin_new(8,8,0.5) ?? { fail engine.BodyError { why:"Invalid basin." } }
for z in 0u32..8 {
    for x in 0u32..8 {
        if !play.basin_cell(mut water,x,z,0.0,1.0,false) ||
           !play.basin_impulse(mut water,x,z,1.0,0.0) {
            fail engine.BodyError { why:"Invalid starting column." }
        }
    }
}
let boxes=[
    engine.BoxBody { id:1,kg:0.0,center:[0.4,1.0,2.0],size:[0.25;3] },
    engine.BoxBody { id:2,kg:40.0,center:[2.0,1.0,2.0],size:[0.5;3] }
]
let joints=[engine.ChainJoint { id:7,a:1,b:2,pivot:[2.0,1.0,2.0],limit:20.0 }]
let chain=engine.chain_world(boxes,joints)?
let patches=[tideforce.Patch {};64]
let report=tideforce.step(mut chain,mut water,[2],tideforce.Drive {},[],mut patches)?
let bytes=tideforce.save(chain,water)?
tideforce.restore(mut chain,mut water,boxes,joints,bytes)?
```

The cube covers four columns. Its wet volume is 0.0625 m³, giving
613.125 N of lift. Check `report.bodies[0]` and the first four patches.
The mooring's reaction along X balances the drag on the fixed centre.

## Shared contract

* Coordinates are local metres, Y up. Column (0,0) starts at XZ (0,0).
  The basin has 1–64 cells per axis at 0.5–8 m spacing. Control its
  internal faces with `play.basin_gate`. A gate controls water only.
  Add body colliders explicitly for walls, ground, stops and closed gates.
* Select 1–8 dynamic body IDs. The combined bounds may touch up to 64
  candidate columns per tick, including dry cells and counting each
  body separately. Clipped portions outside the grid receive no load and
  set the body's `outside` flag. Use the [flotation](FLOTATION.md)
  density, drag and mass limits. Each body and each external kick takes
  one of the 16 input slots. Optional `Drive.release` and `Drive.pair`
  behave like their chain equivalents.
* Pass at least 64 `Patch` slots or a zero-length mutable slice. The
  first `report.patches` entries are actual wet intersections in ascending
  body ID, Z, X order. Each body has a `first` index and patch count.
  Samples include volume, centroid, per-cell force components, torque
  about the box centre, horizontal water impulse and accepted transfer
  fraction. The output describes the loads that caused the step.
* For independent consumers, `engine.box_float_footprint` returns the
  projected XZ bounds. `box_cell_immersion` clips a single column. The
  `FloatCell` minimum XZ corner, bed and level must be within ±8192 m,
  width 0.125–64 m and flow speed at most 12 m/s. `box_cell_load`
  also accounts for the finite water mass, divided by a supplied count
  of 1–8 possible contributors. Dry or untouched cells exert no force.
* The bridge stages an independent `play.basin_snapshot` and uses
  `engine.chain_load_step` to spread the forces over actual solver
  substeps. Both clocks must match. A rejected request leaves the live
  pair and output slice unchanged. The staging copy is one bounded
  basin, including up to 4096 columns. No per-cell heap allocations.
* PXTIDE01 wraps the unmodified PXJC and PXBASN01 checkpoints. It
  preserves both clocks, water state, gates, body velocities and ruptures.
  The envelope is bounded by `tideforce.MAX_SAVE` (150796 bytes).
  Recreate the same authored bodies and joints. The water field is
  self-contained. Supply the selected IDs, drive and kicks again each
  tick. Treat saves as local trusted data or validate input history
  separately for untrusted storage.

## Physical scope

Each flat column clips the box against its bed, surface and four sides.
Coplanar faces count once. The sum over adjacent equal-height cells
recovers the same submerged volume and buoyancy torque as a single
plane. Tilt across a stepped or moving field can produce a righting
moment even when the box centre is dry.

Drag acts at each clipped centroid, including the effect of spin.
The horizontal reaction updates that cell's velocity before the next
shallow-water solve. If the field speed cap refuses a transfer, the
same factor reduces drag on both sides. Up to 16 attempts halve the
transfer before omitting it. `report.limited` counts reduced patches.
The opposite XZ impulses refer to the coupling interval. Shore reactions,
joint forces, numerical dissipation and the field's own speed cap can
change total momentum over a complete tick.

The shallow-water field has no vertical momentum state. Lift affects
the bodies. Body displacement is measured for buoyancy but does not
remove or redistribute cell volume. For uniform tanks whose level
rises with the immersed solid, use `engine.float_world`.

## Focused verification

Run with the workspace compiler and a fresh disposable cache path.
The independent consumer compiles a minimal local workspace. It
requires Node, Playwright and Chrome for headless browser parity.

```sh
blood test engine --release
blood test tideforce --release
blood test engine --asan
blood test tideforce --asan
python3 -IB tests/tideforce/check.py "$CACHE/tideforce-proof"
```

The test in `tests/tideforce/study.blood` drives two linked 48 kg
floats with independently operated gates in a 16 × 10 basin. A surge
swings the free member toward a marked XZ location. The win criterion
at tick 720 is to bring its centre within 0.31 m of the mark while
retaining both pins. Eight recorded gate schedules exercise the first
pin rupture, a late manual release, a stronger mooring, idle water and
different closure times. The test compares the entire 160-cell field,
per-cell exchange, body poses and joint reactions at every tick. Fresh
restores must match a second uninterrupted simulation. The command
writes `report.json`, the route definitions and exact byte traces. This
is a headless numerical check.
