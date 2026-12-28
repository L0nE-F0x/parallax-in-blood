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

Submit the root first (parent −1), then children after their parents. [Rig](engine/rig.blood) validates the hierarchy at insertion and returns column-major world frames for up to 32 rigid joints. Mesh skin weights, GLB clip import and quaternion tracks are outside this API.

See `keeper_pose` in [Tempest](tempest.blood) for an example of looping shoulder and wrist tracks blended into a directional cue. Run `make test` for the [track](engine/clip_tests.blood) and [gesture](keeper_tests.blood) cases.
