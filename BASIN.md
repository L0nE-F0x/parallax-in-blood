# Closed shallow-water basins

Use a `play.Basin` for a pool, sluice or lock with a moving waterline. Close a gate, let a wave reflect, then open it and sample the current downstream. The same Blood code runs on native targets and in the optional `basinweb` WebAssembly module.

Each field belongs to its caller. The library has no clock, scene, renderer, AI service or device dependency. Call it once per 120 Hz simulation tick, with the same ordered commands on each host. Existing game scenes, player saves and ordinary exports keep their existing formats.

## Try the reservoir

From the workspace root with the pinned Blood compiler and Node.js available, run

```sh
mkdir -p bin
blood build basinweb.main --release -o bin/basin
./bin/basin 120
./bin/basin 720
./bin/basin 300 --bytes > bin/release.pxb
blood test play -k basin --release
blood build basinweb --target wasm32-unknown-unknown --emit cdylib --release -o bin/basin.wasm
node basinweb/test.mjs bin/basin bin/basin.wasm --measure
./bin/basin --measure
```

The native command takes a tick from 0 through 7200, default 720. The default output is JSON. `--bytes` writes the field checkpoint to stdout. The scenario has 32 × 18 cells half a metre wide. At tick 120 a six-face opening releases 117 m³ from the left reservoir. Water crosses a low sill and finds a gap in a breakwater. An impulse at 300 and partial closure at 480 are followed by a sequence of pulses. Commands at tick `t` affect the state at `t + 1`. At X 8.25 m, Z 3.25 m, a buoy drops onto the dry bed and lifts when the water arrives.

Verify 234 wet cells at tick 120, 240 at tick 121 and 563 at tick 720, with the same total volume. The Node test checks native checkpoint bytes, grid data, velocities and buoy motion across nine checkpoints through tick 1200. It resumes from a native save and exercises limits, malformed input and 32 seeded sequences. The two `--measure` runs report nanoseconds for the step and grid copy separately. Each uses 120 warmup and 1200 measured ticks starting from a two-to-one depth step at both 32 × 18 and 64 × 64. The measurements exclude graphics and presentation.

## Use the Blood API

A consumer with a dependency on `play` can start from a two-cell lock. The function below returns the water depth downstream of the gate in metres.

```blood
pub fn downstream() -> Option<f64> {
    let b=play.basin_new(2,1,1.0) ?? return .None
    if !play.basin_cell(mut b,0,0,0.0,1.0,false) { return .None }
    if !play.basin_gate(mut b,0,0,true,true) { return .None }
    for _ in 0u32..120 { if !play.basin_step(mut b) { return .None } }
    if !play.basin_gate(mut b,0,0,true,false) || !play.basin_step(mut b) { return .None }
    let s=play.basin_sample(b,1.5,0.5) ?? return .None
    .Some(s.depth)
}
```

Coordinates use metres, Y up. The minimum corner is (0, 0) with positive X across columns and positive Z down rows. Integer cell `(i,j)` spans `[i,i+1) × [j,j+1)` scaled by `spacing`. Translate game coordinates into this local frame before sampling. A sample reads the containing cell, with no interpolation across a gate or shore.

| Call in `play` | Contract |
| --- | --- |
| `basin_new(nx,nz,spacing)` | Returns `Option<Basin>`. Use 1–64 cells per axis and 0.5–8 m spacing. New cells start dry with bed 0. `basin_init(mut b,nx,nz,spacing)` reuses storage. |
| `basin_cell(mut b,i,j,bed,depth,wall)` | Sets bed elevation from −128 to 128 m, initial depth from 0 to 8 m and zero speed before the first step. Walls require zero depth. A high bed can be overtopped. |
| `basin_gate(mut b,i,j,along_x,closed)` | Closes or reopens the positive X face when `along_x` is true, otherwise the positive Z face. Requires a neighbouring column and no wall on either side. Closing a gate preserves water on both sides. |
| `basin_impulse(mut b,i,j,vx,vz)` | Adds horizontal velocity in m/s to a wet cell. Both the added and resulting speeds must be at most 12 m/s. |
| `basin_step(mut b)` | Advances by 1/120 second. Stops at the largest `u32` tick. |
| `basin_sample(b,x,z)` | Returns `Option<BasinSample>` with `bed, depth, height, vx, vz, nx, ny, nz, wet, wall`. Height is bed plus depth. The upward unit normal uses differences over connected wet neighbours. A valid wall reads dry. Outside the field returns `None`. |
| `basin_grid(b,mut out)` | Copies exactly `nx*nz*4` f32 values in X-fastest order. Each row entry holds surface height, depth, velocity X and velocity Z. A wrong length leaves the output untouched. |
| `basin_stats(b)` | Reports `nx, nz, spacing, tick, wet, volume, error, max_depth, max_speed, substeps, clamped, bytes`. Volume and its signed drift from the initial fill use m³. The two counters describe the last tick. `clamped` counts speed limits applied across all substeps. |
| `basin_save(b)` and `basin_load(bytes)` | Return `Vec<u8>` and `Option<Basin>`. A failed decode leaves the old field available. Save buoy state and pending commands alongside the field. |

Use `u32` for integer parameters and `f64` for metric values. The mutating calls return `bool` and reject invalid inputs before applying the change. A failed impulse on a dry bank can be retried when the bank floods. `basin_stats` returns zero dimensions for an uninitialised field.

For vertical motion, pass a `Buoy { y, vy, height, density }` and the current sample to `basin_float(mut body,sample)` after each step. The default body starts at rest at Y 0 with height 1 m and relative density 0.5. Allowed height and relative density are 0.05–8. The body uses its centre Y and velocity in m/s. The limits are ±100,000 m and ±10,000 m/s. `basin_immersion(body,sample)` returns the fraction submerged. A density of 0.4 gives a 40% draft at equilibrium in deep water. Gravity, vertical drag and bed contact continue across wet and dry cells. A wall rejects the update. The caller handles horizontal movement, wall collisions and out-of-bounds bodies.

## WebAssembly ownership

Instantiate the optional module with no imports and call `__wasm_call_ctors` if present. The ABI is version 1. Every function below has the prefix `px_basin_`. Allocate with `blood_alloc(byteCount,16)`, use disjoint buffers and free each once with `blood_free(ptr,byteCount)`. Keep each field opaque. Call `init` or `load` before use. Refresh JS typed array views after any call that can grow memory. See [the independent consumer](basinweb/test.mjs).

* `abi(0..7)` returns the version, state bytes, state alignment, grid stride, maximum side, maximum save bytes, stats count and sample count respectively.
* Pass the state pointer first. `init`, `cell`, `gate` and `impulse` take the other arguments from the table. `step(p,count)` accepts 1–120 ticks. Split at any gate change, impulse or body update. Booleans use 0 and 1. Successful calls return 1 and refusals return 0 except for `abi` and `save`.
* `grid(p,out,n)` writes f32 values in the order above. `sample(p,x,z,out,10)` and `stats(p,out,12)` write f64 values in table order. `float(p,x,z,body,4)` updates the first two f64 values of `[y,vy,height,density]`. Lengths count elements and use ordinary JS numbers.
* `save(p,out,capacity)` returns the number of bytes used, or 0 if there is insufficient space. `load(p,bytes,length)` restores those bytes after length, version, checksum and numeric checks. To continue a run exactly, supply the same subsequent commands.

## Numerical and resource limits

This is a first-order finite-volume solution of the two horizontal shallow-water equations for momentum and the continuity equation for depth. Each shared face uses one Rusanov mass flux with opposite signs. Hydrostatic reconstruction balances the bed slope against pressure in a still lake. Outer walls, static banks and closed gates reflect normal flow. The CFL limit of 0.4, a minimum spacing of 0.5 m, the speed cap and a maximum total initial depth of 32,768 m across all cells bound a tick to 25 substeps. The solver retains films at or below 0.00001 m in the measured volume and treats them as dry with zero velocity.

The approximation diffuses sharp waves. Speed limiting, thin-film handling and wall reflections dissipate energy. Vertical buoyancy assumes a body with constant cross-section. It cannot displace water or rotate a hull. The model has no overturning waves, breaking spray, open boundaries, currents from outside the field or streaming between fields. Use metre-scale depths and horizontal extents large compared with the depth. Extreme pits in the tests exercise stability only.

Both measured targets use a fixed 163,880-byte field and about 96 KiB of step scratch. Stepping and grid reads allocate no heap storage. A maximum f32 grid needs 65,536 bytes. The standalone `PXBASN01` checkpoint uses a 44-byte header, 36 bytes per active cell and a 32-byte SHA-256 checksum. Its maximum length is 147,532 bytes. It stores exact little-endian binary64 values and u32 fields. The checksum detects accidental corruption. Validate untrusted files with `basin_load` and keep a known-good checkpoint before replacing one.
