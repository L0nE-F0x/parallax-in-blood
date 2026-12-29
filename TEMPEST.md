# Tempest

Three trawlers are lost in a squall. Land at the keeper’s cottage, meet Mara, and get the lighthouse working again. The Rime Sound village is the default. Cape Aster and Ember Cay have their own approaches.

## Play

From the engine root, use a fresh project directory. The Hub also offers **Tempest** when creating a project.

```sh
make all bin/forge
python3 -I -B tools/px.py new projects/stormlab --template tempest --world rime --look cinematic
./bin/parallax --play-project projects/stormlab --quality high --safe-fx
```

Omit `--safe-fx` to enable lightning. Use `--weather 0` for a dry run. [Coastal weather](STORM.md) explains the quality settings. For the other locations, use `--world aster` or `--world ember` with a different project path.

1. Fly with **WASD**, climb or descend with **E/C**, and look by dragging or using the arrow keys. Follow the marker to Mara’s orange jacket. Press **Enter** over the street to land. Landing over water may take you to a nearby beach.
2. Walk within 3.2 m of Mara. Press **Enter** when the prompt appears. Recover the copper coil and spare glass in either order. The marker points to the nearer missing part. Check the inventory at top right.
3. Use **Enter** at the repair bench to turn both parts into one lens. Bring it to the lighthouse switch. Each successful interaction is worth 100 points. **J** jumps. Away from a prompt, **Enter** takes off.
4. Release the controls and install the lens. The storm clears as the light sweeps over the harbor. Movement, dragging, turning, **J** or **Enter** cancels the six-second guided departure. A takeoff already in progress finishes its short transition. Press **Enter** again to change travel mode. You can keep exploring after the score appears.

**Space** pauses or resumes. **M** mutes sound. **R** restarts while playing. **Esc** or **Q** exits the standalone player. In the editor, use **Stop** to restore the pre-play scene.

Mara’s [joint animation](ANIMATION.md) uses the same fixed clock as the rescue. Watch her wave as you approach, then look for her pointing gesture after the conversation.

## Save a rescue

In `--play-project` or an exported Tempest game, press **Space** to pause, then **K** to save. Look for the objective count below the controls. After restarting or reopening the game, pause and press **L** to load. **Space** resumes above the harbor with the same objectives, inventory, score and rescue clock. You fly in again from the starting approach. Momentum, exact position and guided camera motion reset.

Only **K** replaces the checkpoint. Restarting, quitting, editor play and automated replays leave it alone. Identical copies of the manifest and scene share one local slot. Changing either file, even its formatting, selects a different slot. An exported game may have a different manifest from its source project. Save files use SDL’s Parallax/Tempest preferences folder, normally `~/.local/share/Parallax/Tempest/` on Linux. Where the folder of the first versions, `ApexForge/Parallax`, exists, it stays in use.

Version 1 stores both input files and a checksummed progress line in `tempest-*.pxsave`. A load replays the objective rules to rebuild the inventory and rejects invalid timing or damaged data before changing play. Saves use atomic replacement. If a slot is unreadable, the player preserves it. Back it up and move it out of the folder before creating a fresh slot. The checksum detects accidental corruption. Treat save files as local data that can include project metadata.

Concurrent checkpoint writers have only been tested with POSIX locks. Avoid simultaneous saves to a shared slot on Windows.

## Build a village

Forge generates six editable static models from local Blood code and an embedded atlas. No imported lighthouse or external texture is needed by this template. From the SDK, `./bin/forge bin/mylight.glb --kind beacon --seed 573` creates a 24 m gallery tower. `./bin/forge --village rime` prints the original v4 layout. The same commands accept the other procedural kinds or island names where relevant. Use a fresh model path. The generator refuses to overwrite an existing file.

Slot A is the beacon, B the lookout, C the cottage, D the boathouse, E the chandlery and F the lamps. The supplied scene has 15 placements. The wet lane and tree exclusion follow a straight line from the keeper to the beacon with an offset of 7 m along world Z. Each interaction point is on the positive world Z side of the associated bounds. Keep that side open for the player. Moving the buildings does not plan a road or guarantee a clear approach. Test a rearrangement with the pilot before saving it as a template.

## Replay and inspect

```sh
./bin/parallax --tempest-replay projects/stormlab --quality balanced --size 1280x720 --capture bin/stormlab-finish.png
make tempest-movie PROJECT=projects/stormlab
```

The replay steers using the normal movement, look and Enter paths. Both manual play and the replay use the same 120 Hz landing, quest and departure logic. The recording uses 30 frames per second. The supplied scenes score 500 at 4,068 simulation ticks on Rime and Ember and 3,720 on Aster. These are in-game times. The replay also checks restart. It times out after 3,600 frames. Manual play has no time limit.

## Author a route

Keep the project fields and bind five distinct placement IDs in `parallax.json`.

```json
{
  "play": "tempest",
  "tempest": { "keeper": 1, "coil": 2, "glass": 3, "bench": 4, "beacon": 5 }
}
```

The last field of each version 4 placement row is its stable ID. Row order can change. Duplicate keys, unknown roles, missing IDs and shared IDs fail validation. Undo restores deleted IDs. Reopen after changing the manifest. New projects include four Forge models, with the lamp in slot 5.

- In Play, each interaction point sits 1.6 m beyond the model footprint on the world **+Z** side. The footprint includes yaw. Keep a dry lane several metres wide along that frontage, with clear space for the approach from the southwest. Check sightlines and walking paths after edits. ID validation alone cannot establish reachability. The replay assumes a clear approach.
- Actors use rigid parts, simple contact shapes and text dialogue. Buildings have no playable interiors. The pilot accepts 128 authored shapes and five runtime shapes. The renderer uses the existing instance batches. No extra native actor interface is required.
- The fleet uses an axis-aligned stretch of water near the beacon. Every terrain vertex in a 56 × 8 m rectangle must lie at least 0.47 m below sea level. The search checks candidate centres up to 176 m along either axis. Three trawlers run 19 m in formation once the light comes on. They are animated scenery with no hull collision or fluid simulation. Custom scenes may obscure the camera or fleet. If no channel fits, the boats are omitted and the radio rescue still completes.

## Reuse the quest API

[Quest](engine/quest.blood) supports 32 one-shot steps and eight item slots holding up to 65,535 units each. The game owns step IDs, inventory meanings and prerequisite masks. Bit `i` requires step `i`. `can_complete` checks without mutation. `complete_step` checks prerequisites, stock and capacity before changing any counts or marking a step complete. Invalid IDs, repeats, missing stock or overflow return false with the original state intact. Cyclic dependencies cannot progress. Invalid slot reads return `.None`.

For a second example, add this to `projects/stormlab/lock_tests.blood` and run the pinned Blood compiler’s `test stormlab` command in the project directory.

```blood
namespace stormlab

test "a key opens one gate" {
    let q=engine.start_quest()
    let key=engine.QuestStep { id:0 }
    key.grant[3]=1
    let gate=engine.QuestStep { id:1,prerequisites:1 }
    gate.consume[3]=1
    assert !engine.can_complete(q,gate)
    assert engine.complete_step(mut q,key)
    assert engine.complete_step(mut q,gate)
    assert engine.item_count(q,3)==.Some(0u16)
    assert !engine.complete_step(mut q,gate)
}
```

[Quest tests](engine/quest_tests.blood) cover branch order and atomic recipes. [Tempest tests](tempest_tests.blood) cover bindings, grounded interaction, cue order, replay, restart, scene restoration, manual takeover, rates from 7 to 144 Hz, ship clearance on all three islands and the instance budget.
