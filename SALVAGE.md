# Salvage

Fly a four-rotor tug, recover the marked pods and bring them home. The winch moves with the airframe. Hard turns swing the cargo wide. A fast pass through the orange depot keeps the cargo attached.

## Play

Choose **Salvage** in the Hub, then **F5** in the editor. Or choose an unused directory and run these commands from the source kit with Blood 0.0.26.

```sh
make bin/parallax bin/forge bin/survey
python3 -I -B tools/px.py new projects/tug --template salvage --world rime
./bin/parallax --play-project projects/tug
```

On the hybrid laptop, prefix graphics commands with `prime-run`. The camera stays north-up and handles altitude. Hold **W+D** toward the first cyan ring. The tug automatically picks up the marked pod within 3.6 horizontal metres. Turn back with **S+A**, release movement and hold **E** to brake over the depot. The cargo must be within 4.2 m of the depot centre and moving at most 5 m/s horizontally. A delivery earns 250 points. The display switches between distance from the tug to the pod and distance from the suspended cargo to the depot.

**R** restarts. **Space** pauses or resumes. **M** toggles sound. **Esc** stops Play in the editor or exits the standalone game. To inspect the scene, use `./bin/parallax --project projects/tug` and switch to Plan.

## Author a route

These fields in `parallax.json` select the built-in game and bind it to scene placements by stable ID.

```json
{
  "play": "salvage",
  "salvage": { "depot": 1, "pods": [2, 3], "mass": 2 }
}
```

Pass `--mass 5` when creating a Salvage project to start with the heaviest cargo. Keep the remaining project fields. The component takes exactly three keys. Choose one depot, one to eight distinct pods in recovery order and an integer mass from 1 to 5 kg. All IDs must refer to existing placements. Keep each pod at least 12 horizontal metres from the depot. Unbound models are scenery. Moving a bound model moves its ring on the next Play. Undo restores a deleted placement and its original ID. A fresh replacement has its own ID. Broken references, duplicate keys and out-of-range values fail validation. Fix invalid edits before saving or playing. Reopen the project after editing the manifest.

Hover height follows the highest authored roof with clearance, rising over tall intervening terrain. Pickup and delivery zones are vertical cylinders. Flight stays on the project's island. The payload is a point mass with a terrain floor. It does not collide with individual model surfaces, trees or the cable. This built-in template uses data-only export. The trusted `logic/game.blood` path still belongs to [Circuit](GAMEPLAY.md).

## Reproduce and inspect

```sh
./bin/parallax --salvage-replay projects/tug --capture bin/tug-finish.png --size 960x540 --quality balanced
make salvage-movie PROJECT=projects/tug
```

The QA pilot steers with ordinary movement axes and brake at 30 updates per second. It checks restart after completion. The supplied two-pod route finishes at 500 points in 2,441 simulation ticks. The automated run has a 3,600-frame budget. Very long authored routes can exceed that two-minute replay limit. Manual play has no such timeout.

[Salvage](salvage.blood) drives two independent [engine](engine/) APIs. A second consumer can attach a payload to a moving arm using the same functions.

```blood
let rig=engine.empty_rig()
if !engine.pose_bone(mut rig,engine.Bone { offset:engine.vec3(0.0,8.0,0.0),yaw:0.3 }) { return }
if !engine.pose_bone(mut rig,engine.Bone { parent:0,offset:engine.vec3(0.0,-1.0,2.0) }) { return }
let frame=engine.bone_frame(rig,1) ?? return
let anchor=engine.vec3(frame[12],frame[13],frame[14])
let body=engine.Payload { position:anchor }
if !engine.tow_step(mut body,engine.TowPrefab {},anchor,anchor,0.5) { return }
```

- [Rig](engine/rig.blood) accepts up to 32 rigid bones in parent-first order. Offsets are local metres. Angles are radians. The column-major world frame is the parent frame multiplied by local translation, Y yaw, X pitch and Z roll. Invalid frames leave the pose unchanged. The sample animates a banked body, articulated arm, winch and four counter-rotating rotors. Mesh scale applies after pose evaluation. This is rigid attachment animation without vertex skinning.
- [Tow](engine/tow.blood) advances a persistent payload once per 120 Hz step. Supply consecutive winch positions, spring in N/m, damping in N·s/m, mass in kg, maximum payout in metres and the minimum payload centre height. Gravity, implicit damping, a radial limit and floor contact act on the payload. Invalid bounds or non-finite inputs return false and preserve the body. Changing mass in Salvage also changes the tug's loaded speed.
- [Game tests](salvage_tests.blood) exercise invalid bindings, pickup, high-speed delivery refusal, a slow drop, transform counts, pause, restart and playback at 7, 30, 60 and 144 Hz. [Rig tests](engine/rig_tests.blood) check composition and capacity. [Tow tests](engine/tow_tests.blood) check settling, floor contact, moving anchor limits and malformed parameters.
