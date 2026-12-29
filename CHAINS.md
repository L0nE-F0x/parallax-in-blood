# Rigid chains and breakable ball joints

Use `ChainWorld` to hang a crate from several moving bodies, connect
free weights or attach multiple payloads to a moving spreader. Each
ball joint constrains one world point shared by two bodies. Both bodies
keep their angular freedom. Fixed supports, payloads and scenery use
the same [oriented boxes](BODIES.md). For a single fixed rotation
axis use a hinge. For a flexible line with particles use a cable.

## Hang, preview and drop

This example uses metres, kilograms, seconds and Y up. Propagate
`engine.BodyError` or show its `why` message.

```blood
let boxes=[
    engine.BoxBody { id:1,kg:0.0,center:[0.0,4.0,0.0],size:[0.4;3] },
    engine.BoxBody { id:2,kg:1.0,center:[0.0,3.0,0.0],size:[0.2,0.8,0.2] },
    engine.BoxBody { id:3,kg:2.0,center:[0.0,2.0,0.0],size:[0.7;3] },
    engine.BoxBody { id:4,kg:0.0,center:[0.0,-0.25,0.0],size:[8.0,0.5,8.0] }
]
let joints=[
    engine.ChainJoint { id:8,a:1,b:2,pivot:[0.0,3.5,0.0],limit:2.0 },
    engine.ChainJoint { id:9,a:2,b:3,pivot:[0.0,2.5,0.0],limit:1.0 }
]
let w=engine.chain_world(boxes,joints)?
let kick=engine.BoxKick { id:3,at:boxes[2].center,impulse:[2.0,0.0,0.0] }
let first=engine.chain_step(mut w,engine.ChainDrive {},[kick])?
let reading=engine.chain_read(w,9)
let drop=engine.ChainDrive { release:9,pair:[3,4] }
let preview=[engine.ChainSample {};120]
let n=engine.chain_predict(w,drop,[],3,120,true,mut preview)?
let committed=engine.chain_step(mut w,drop,[])?
```

The prediction starts at the next tick. It leaves `w` unchanged. Its
last sample may be a carrying contact with body 4. Check
`preview[n-1].report.contact.tick` for a nonzero result before treating
the end of the prediction as an impact.

## Author the assembly

Supply 2–16 bodies, including any fixed geometry, and 1–15 joints.
Use a positive unique u32 ID within each set. Input order is free.
Joint endpoints `a` and `b` name distinct bodies. Supply `pivot` in
world coordinates within 32 m of each centre. The engine creates a
local anchor on each body from its original pose. Place pivots near
the ends of the bodies with room to rotate. Adjacent boxes still
collide. Use the same shape, speed, spin and mass limits as
`box_add`. Start at rest to avoid unintended attachment impulses.

Each connected component may have at most one fixed body (mass zero).
Separate trees, branching joints and unconnected scenery are valid.
Loops and connections between fixed roots are refused. Joining both
ends of a bridge to the ground would require a different solve.

The rupture limit is the **magnitude of accumulated linear impulse
per tick**, in N·s. Range 0.0001–100000, default 10. A 3 kg payload
at rest under standard gravity needs 0.24525 N·s every tick. Include
all downstream mass, impacts and swing motion when sizing supports.
For a mean reaction force over a complete tick multiply the impulse
by 120. This conversion does not give peak impact force.

## Drive and inspect

- `chain_step(mut w,drive,kicks)?` advances exactly 1/120 s. Supply
  up to 16 world-space `BoxKick` values in caller order. Gravity
  defaults to `[0,-9.81,0]` and permits magnitude up to 100 m/s².
  `release` opens one attached joint deliberately, or zero to keep
  all attached. Repeating a release after it opened is an error.
- `pair` restricts contact reporting to the two supplied body IDs in
  either order. Zeroes select the first carrying contact anywhere.
  Every box still participates. `ChainReport` includes that contact,
  overload count `ruptures`, deliberate joint ID `released`, direct
  system solves, substep retries and maximum accepted positional
  correction `correction_m`. Zero contact tick means no matching hit.
- `chain_read(w,jointID)` returns the joint, both current anchors,
  `gap_m`, reaction vector on B and magnitude `load`. On rupture,
  `broke` and `substep` retain the first failure tick and one-based
  substep. The retained vector is the attempted reaction before
  re-solving without that joint. A deliberate release records
  `manual:true`, substep one and zero reaction.
- Use `chain_stats`, `chain_at` and `chain_body` for the box world.
  `chain_count` includes detached joints. `chain_energy(w,gravity)?`
  sums translational, rotational and gravitational potential energy
  in joules, with potential zero at the world origin.
- `chain_predict(w,drive,kicks,body,ticks,stop_on_contact,mut out)?`
  writes one `ChainSample` per predicted tick and returns the used
  length. Supply 1–240 slots for the chosen horizon. Kick and release
  apply only on the first tick. Gravity and pair persist. Each sample
  includes the tick, selected centre and rotation, and report.
  A forecast is capped at 2,048 solves. If it fails, shorten the
  horizon. The output remains intact on any failure.

## Restore an assembly

```blood
let data=[0u8;3212]
let n=engine.chain_save(w,mut data)?
let resumed=engine.chain_restore(boxes,joints,data[0..n])?
```

`chain_save_size(w)` returns the exact size, 468–3,212 bytes.
PXJC v1 records the initial layout digest, one 40-byte entry per
joint in ID order, the unchanged PXBX v1 body record and a damage
checksum. Recreate the original authored bodies and joints. Loading
checks member identity, material and shape, fixed poses, event timing,
reaction limits and coincidence of attached anchors. Treat these as
trusted local saves. Bind game progress separately to recorded inputs.

## Numerical scope

The solver factors the joint effective inverse mass matrix directly
in stable order. After each box contact pass, it solves joint
velocities again. A half-step centripetal term accounts for rotating
anchors. Finite rotation leaves a small positional residual. A tree
translation restores the anchors around the fixed body or preserves
the free tree's centre of mass. Corrections above 0.25 mm trigger
a shorter trial. Each substep advances at most 1/480 s. The world
stays awake to measure load every tick.

When several links overload, the largest ratio to its limit opens
first. Equal ratios prefer the smaller ID. The solver discards that
trial's impulses and repeats from the unrestrained velocities. At
most 64 accepted substeps, 96 shortened retries and 240 trial solves
are allowed per tick. Each trial allows up to 96 contact passes.
An error preserves the complete previous tick.

```sh
blood test engine --release
blood test engine --asan
```

Focused tests cover the full 15-joint and save limits, a branching
support, moving pivots, release into collision, overload rollback,
preview equality and resumed motion in reversed authoring order.
A five-joint planar test checks contact-free swing under an 8 N·s
kick for 2,400 ticks. Relative to the end of tick one, absolute
energy drift must stay below 0.05 J and finish below 0.007 J. All
attached gaps must remain below 10⁻¹¹ m. Larger kicks and collisions
can dissipate more energy. The box model has no free gyroscopic
precession, joint motors, twist limits, fatigue or continuous
collision detection. This is a bounded gameplay approximation.
