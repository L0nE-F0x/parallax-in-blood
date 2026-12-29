# A cable between two moving points

Use a line for a suspended load, character grip or mooring in a Blood simulation. The solver lives in [engine/cable.blood](../../engine/cable.blood). It has no window, GPU, clock, file or editor dependency. The [example](demo.blood) is a separate consumer. It shows six seconds of motion through the native and WebAssembly builds of the same Blood code.

## Run the study

From a source kit on Linux, set `BLOOD` to the compiler selected by `workspace.blood`. Use Python 3, Node, Playwright and Chrome with WebGL 2. Set `PARALLAX_CHROME` and `PARALLAX_PLAYWRIGHT` if they are outside their usual locations. Pick a fresh output directory.

```sh
"$BLOOD" test --release engine
python3 -IB tests/cable/check.py mooring-proof
```

Open `mooring-proof/Mooring.html` directly in a WebGL 2 browser. Its Wasm and renderer are embedded. The page works offline. Drag to orbit, or focus the scene and use the arrow keys. Home resets the camera. Play or step, and select **Contact normal** to see the largest collision correction. Change the pass count to recompute the entire trace from the same initial state.

- Two pins lower a 5.10 m line, carrying a 0.45 kg load, over two fixed balls. At tick 240 check the bend over both balls.
- Ticks 311–360 put the anchors farther apart than the available length. Check **Overstretch** and read **Excess length** for the shortfall and **Worst link stretch** for the largest local extension.
- On tick 361 the right attachment releases. The free end reaches the floor, then reattaches on tick 510 and rises through tick 660. Pin paths, release schedule and side force are authored. Blood computes the motion of the free nodes. The support posts, colors and shadows are visual guides.

`Mooring.json` records the compiler, measured errors, operation counts and trace hashes. `check.py` builds a small temporary workspace from the public engine sources. It recomputes segment lengths and closest distances to each collider from the returned positions. [The host check](check.cjs) compares every float of all 720 ticks across a native library, Node Wasm and actual Chrome Wasm. It locates the first different tick, node and field. It also checks the timeline, sampled GPU frames, playback, optional WebGL context restoration, five solver budgets and four mid-run restores. This individual test viewer does not change the game player, Studio or project file format.

## Attach, release and inspect

Add the `engine` package to the caller’s dependencies. Use right-handed Cartesian coordinates, metres, kilograms, seconds and newtons. Positive Y points up. A node index stays constant for this cable’s lifetime. Endpoints are 0 and `spec.segments`.

```blood
pub fn make_line() -> engine.Cable fails { engine.CableError } {
    let spec=engine.CableSpec { segments:16,length_m:5.1,radius_m:0.045 }
    engine.cable_start(spec,engine.vec3(-2.25,3.1,0.0),engine.vec3(2.25,3.1,0.0))?
}

pub fn tick_line(mut line:engine.Cable,hand:Option<engine.Vec3>) -> engine.CableReport fails { engine.CableError } {
    let pins=engine.CableDrive {
        a:.Some(engine.vec3(-2.25,3.1,0.0)),b:hand,floor:.Some(0.0),
        load:.Some(engine.CableLoad { node:8,mass_kg:0.45 })
    }
    let ball=engine.Sphere { center:engine.vec3(-0.82,0.61,0.0),radius:0.61 }
    engine.cable_step(mut line,pins,[ball])?
}
```

Call `cable_step` once per 120 Hz simulation tick. Pass consecutive **world positions** as `.Some(p)` to keep an endpoint attached. Pass `.None` when its parent disappears or lets go. Release retains the last velocity. Supplying a position again pins the end immediately. A teleported pin still lands exactly. Reconstructed and predicted speeds are capped at 100 m/s, and `speed_limited` counts the affected nodes.

`cable_node(line,id)` returns an optional position, velocity and pinned flag. `cable_tick` and `cable_spec` report the simulation tick and immutable parameters. Invalid constraints, invalid input or a node leaving the supported volume return `engine.CableError { why }` and leave the previous state intact.

| Input | Default | Valid range |
| --- | --- | --- |
| `segments` | 12 | 2–32 |
| `length_m` | 3 | 0.1–128 m, 0.02–10 m per link |
| `radius_m` | 0.025 | 0.001–1 m, diameter at most one link |
| `mass_kg` | 1 | 0.01–1,000 kg distributed evenly over all nodes |
| `damping` | 2 | 0–60 per second |
| `iterations` | 12 | 1–24 passes per tick |
| `a`, `b`, `floor` | absent | ±4,096 m per coordinate, floor is a Y value |
| `gravity` | (0, −9.81, 0) | ±100 m/s² per component |
| `load` | absent | One free node, 0–1,000 kg extra mass and ±10,000 N per component |
| `spheres` | pass `[]` for none | Up to eight, centres within ±4,096 m and radii 0.001–128 m |

## Interpret a solve

The line starts straight with zero velocity. Semi-implicit gravity, applied force and viscous damping predict the next positions. Mass-weighted projections alternate link order to reduce directional bias. Each link resists extension only. Slack can fold or gather without resisting compression. Each pass also projects the interiors of links off spheres, tests particle sweeps against sphere surfaces in caller order and applies the floor. Pins take priority over collisions.

- `span_m` measures the end distance. `excess_m` reports the unavoidable shortfall with two pins. When that is positive, the solve shares the excess evenly as extra allowance per link. `stretch_m` still compares against the original per-link length. `worst_segment` names the link’s first node. These distances measure extension. The solver does not estimate tension in newtons. Increasing passes can reduce ordinary constraint error. An impossible span and the transient after release can still produce appreciable stretch.
- `contacts` counts distinct node or link and collider pairs corrected or blocked during the solve. `deepest` reports the largest attempted displacement in metres, normal, node, `on_link` flag and collider. Collider 0 is the floor and 1–8 are sphere indices plus one. `penetration_m` measures the largest **remaining** overlap. Conflicting surfaces and obstructed pins can leave a residual.
- `link_checks` equals segments times passes. `sphere_checks` includes the final penetration check, giving (2 × segments + 1) × spheres × (passes + 1). The maxima are 768 and 13,000 per tick. Stepping uses fixed storage. The counts describe solver work and do not measure wall time.

This is a position-based line with one-way attachments. The caller owns obstacle motion. The solver has particle sweeps against fixed balls and discrete contact for link interiors. Fast moving spheres or an entire link crossing a thin obstacle between ticks can escape detection. There is no self-contact, friction, breakage, twist stiffness or force feedback to a character or rigid body.

## Save under the world’s checkpoint

`cable_save_size(line)` gives the exact byte count. Call `cable_save(line,mut buffer)` with at least that capacity and retain exactly the returned prefix. A short destination is untouched. `cable_restore(bytes)` creates a new cable after checking the version, dimensions, checksum, positions and velocities. Save inputs for future ticks separately, including attachment paths and timers.

The little-endian PXCL v1 format uses 116–836 bytes. The first ten words are magic, version, segment count, completed tick, endpoint pin mask, pass count, length, radius, mass and damping. Each node contributes XYZ position and velocity as six float32 words. The final word is an FNV-1a checksum over the preceding bytes for accidental corruption. Resume before the next tick. A counter at the maximum unsigned 32-bit value refuses further steps.
