# Sweep a box against moving obstacles

Use [engine.sweep_boxes](../../engine/sweep.blood) to ask which gate blocks a
move or when a falling box will land on a lift. Give each body a nonzero
`u32` ID, world-space `engine.Aabb3` bounds in metres (Y up), and the
translation over the same interval. The translation defaults to zero. No
clock, renderer or allocation is needed for a valid query.

```blood
let pawn=engine.SweepBox {
    id:1,
    bounds:engine.Aabb3 { min:engine.vec3(-0.25,0.0,0.0),max:engine.vec3(0.25,0.5,0.5) },
    delta:engine.vec3(0.0,0.0,9.0)
}
let gate=engine.SweepBox {
    id:12,
    bounds:engine.Aabb3 { min:engine.vec3(-1.0,0.0,2.0),max:engine.vec3(1.0,1.0,2.01) }
}
if engine.sweep_boxes(pawn,[gate])? is .Some(hit) {
    // A 1.5 m move reaches the gate. Its normal points along negative Z.
    assert hit.id==12 && hit.fraction==1.0/6.0 && hit.normal.z== -1.0
}
```

The caller propagates `engine.SweepError` or catches it and displays
`why`. A successful query returns `.None` for free travel or `.Some(hit)`
for first contact. Set `layer` to one or more membership bits and `mask`
to the other layers this box can touch. Defaults are layer 1 and all
bits allowed. Both directions must match. An open gate can set its mask
to zero. Validation still includes disabled boxes.

* Pass 0–128 nearby obstacles with IDs distinct from each other and the
  mover. Supply finite ordered bounds within ±32,768 m, thickness at
  least 0.1 mm after float32 rounding, and displacement components within
  ±8,192 m. Rebase large scenes before small features lose precision.
* `fraction` is in [0, 1]. First contact at the endpoint counts. A
  touching pair can separate or slide parallel to its shared face.
  A path just grazing a corner without entering also stays free.
* `normal` points out of the obstacle. For a strict initial overlap,
  move the query box by `normal * penetration_m` to separate that pair.
  `point` is the face midpoint of the shared area at contact or after
  this separation. Re-query to detect other blocking surfaces.
* For simultaneous hits, larger penetration wins, then smaller ID.
  Axis ties use X, Y, Z in that order. For a centred overlap, equally
  short exits on the same axis prefer its negative direction.
* `engine.sweep_response(hit, velocity, surface, mass_kg, restitution,
  friction)` returns the mover's velocity in m/s and impulse in N·s.
  Both velocity inputs are world velocities bounded by ±10,000 m/s per
  component. Supply 0.001–1,000,000 kg, restitution 0–1 and friction
  coefficient 0–10. Friction cannot reverse the relative tangential
  velocity. The prescribed surface keeps its own velocity.

The query handles translation only. The caller owns gravity, movement
after impact, contact iteration limits and persistence. A dynamic
multi-body solver, angular momentum, frictional stacks, rotation, CCD
for curved paths and Studio/MCP authoring are outside this API.

## Reproduce the lift and puzzle

Run in the SDK with the Blood compiler, Wasm linker, Python 3, Node,
Chrome and Playwright set up. The check builds a standalone consumer in
a temporary directory, copying only `engine` and [this example](demo.blood).

```sh
blood test engine --release
python3 -IB tests/sweep/check.py
```

The puzzle moves 9 m in one turn. Gate 12 blocks it when closed and
wall 5 blocks it when open. In the second example a 2 kg box falls at
580 m/s onto a 1 mm platform in one 120 Hz tick. The platform holds
until tick 7,200, rises one metre, stops abruptly, then disappears at
tick 7,441. The box coasts briefly after the stop, lands again, then
falls to the floor. Compare time of impact, vertical position, speed,
collider and impulse across native Blood, Node Wasm and offline Chrome
Wasm at every tick. The harness resumes at six points from the previous
tick, foot position and speed, including during both free flights.
