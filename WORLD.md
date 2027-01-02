# Large worlds

A scene holds 128 things and 24 models. A project that needs more gets a world: scenery in squares of 128 m beside the scene. The engine loads the squares near the player and drops the ones left behind. The desktop and the browser read the same files, and the same Blood code makes the decisions on both.

| | Scene alone | With a world |
| --- | --- | --- |
| Things | 128 | 524,288 that only stand there, and 128 that act |
| Models | 24 | 512 |
| Places | whole metres on the ground | centimetres, at any height, tilted |
| Land | flat | hills and hollows, see "Land with a shape" |
| Size | about 3.7 km | 8.2 km |

Nobody chooses this in advance. A scene that is full grows, see "A scene that grows".

You can build a world, edit it, walk and fly through it, and export it for the web. A game made with `play/` runs inside it, on the desktop and in the browser. Large worlds are not meant for phones yet. "Games in a large world" says what works and where the limits are.

## Try it

```sh
python3 -I -B tools/regions.py generate ../Wide --side 32 --seed 7
./bin/parallax --world ../Wide
python3 -I -B tools/regions.py web ../Wide --out ../WideWeb
python3 -I -B tools/regions.py serve ../WideWeb
```

`generate` makes a new project with villages, woods, lakes, roads and orchards. `--models 512` gives it 512 different models and `--dense` fills nearly every square.

In the viewer use W A S D to move, the mouse to look, E and C for height, Shift to go faster and G to walk with collisions.

## Remove a building, leave and come back

The world viewer and the Blood region API can temporarily remove up to 128
placements. Their models, shadows and solids disappear together. The original
world, its index and its region files stay untouched. Use this for a missing
bridge or a collected prop. This is a separate checkpoint for streamed
scenery. To keep the change in a game, [bake it into a new project](#open-a-route-in-a-new-project).

Run these commands on the `Wide` project generated above. The square is
`0,0`, the placement ID is `1000008`, and the camera is in world metres.
Use a fresh directory for outputs. Both save commands refuse existing files.

```sh
./bin/parallax --world ../Wide --pose 5,10,6,0,-16 --capture before.png
./bin/parallax --world ../Wide --remove-placement 0,0,1000008 --save-changes gone.pxrm
./bin/parallax --world ../Wide --changes gone.pxrm --pose 5,10,6,0,-16 --capture gone.png
./bin/parallax --world ../Wide --changes gone.pxrm --restore-placement 0,0,1000008 --save-changes back.pxrm
./bin/parallax --world ../Wide --changes back.pxrm --pose 5,10,6,0,-16 --capture back.png
cmp before.png back.png
```

The two checkpoint operations run without a window. A single invocation
accepts an optional existing checkpoint and one removal or return. A save
without a change records the current set. `--changes` also works during
interactive play in the viewer, `--walk`, `--flight`, `--cycles` and
`--rehearse`. Find other targets with `tools/regions.py find`. Square
coordinates are indices between −32 and 31, independent of world metres.

For the exported world, use the same square after it has loaded in the
viewer. JavaScript passes the integer coordinates, positive ID and a
boolean to the Blood implementation. Keep `checkpoint` as a byte array.
The caller chooses storage. A failed restore leaves the prior set active.

```js
const {rules,source}=world;
rules.setRemoved(0,0,1000008,true);
const checkpoint=rules.saveChanges();
rules.setRemoved(0,0,1000008,false);
await rules.restoreChanges(checkpoint,source);
```

In Blood call `regions.set_removed(mut stream,world,items,rx,rz,id,true)`
at a tick boundary. Pass `false` to return the placement with its original
flags. `regions.reason(code)` describes a refusal. Repeating an operation
keeps `change_revision(stream)` unchanged. The overlay survives ordinary
evictions and `restart_stream` on graphics loss. Use `begin` for a new
world. An affected row still loads its original models and reserves the
same memory. Other squares skip the ID lookup.

`save_changes` writes PXRMOV01, the 32-byte index hash, a little-endian
32-bit count, sorted pairs of 32-bit placement ID and index row, and a
32-byte SHA-256 checksum. Size ranges from 76 through 1,100 bytes. Use
`restore_plan` and `stage_changes` to check the version, world identity,
size and checksum. For each `next_change_row` until −1, call `verify_changes`
with that square's original bytes. `apply_changes` replaces the set only
if the squares and IDs matched and the stream has not changed in the meantime.
This keeps verification bounded to a single square at a time. A modified
index requires a new checkpoint.

To exercise a real browser from the SDK, first build `../WideWeb` and
`gone.pxrm` as above. The browser camera height is measured from ground,
one metre below the absolute value given to the desktop viewer. The
`time=20` parameter holds the sky at the same instant as `--capture`.

```sh
node browser/regions/run.mjs ../WideWeb --angle gl --size 1600x900 \
  --query 'quality=high&memory=512&pose=5,9,6,0,-16&time=20' \
  --verify-removal 0,0,1000008 --checkpoint gone.pxrm --exact --proof review
```

The harness uses local Chrome, Playwright and a loopback server. It checks
visibility and triangles, unloads everything, returns to the original camera,
forces WebGL context loss, checks for stuck movement, then undoes and
reloads the change. `--checkpoint` compares the exact bytes with a native
file. `--proof` creates a new directory for six PNGs and the browser save.
`--exact` compares PNGs *within* the same browser at a fixed time. Use a
stationary view without frame counters. Omit it on devices with adaptive
resolution. Use `--local-models` to disable the Worker, or repeat with
`quality=low`, `memory=128` and `--size 800x450`.

## Open a route in a new project

`tools/regions.py bake` turns a verified set of temporary removals into
ordinary scenery edits in a **new** project. Studio, the headless
playtester, the desktop player and browser folder exports then use that
project's own squares and collision. The original project is your way
back. The copy retains the original display title and all surviving IDs.

Try a roadblock in a fresh Wide Valley game. Run this in the SDK with
`bin/parallax`, `bin/forge` and `bin/play` built. The browser export also
uses the ordinary web export prerequisites.

```sh
python3 -IB tools/px.py new ../Road --template wide --world grid
added=$(echo '[{"op":"add","slot":5,"x":9,"z":-5.75,"height":7,"name":"Roadblock"}]' |
  python3 -IB tools/regions.py apply ../Road)
id=$(echo "$added" | python3 -c 'import json,sys; print(json.load(sys.stdin)["added"][0])')
./bin/parallax --world ../Road --remove-placement "0,0,$id" --save-changes clear.pxrm
python3 -IB tools/regions.py bake ../Road clear.pxrm --out ../Clear --dry-run
```

Review `removed` (placement IDs), `squares` (indices), `things` (remaining
placements), `scene` and the before and after index hashes. Use the
preview's `base_revision` in the command below to reject an intervening
project edit. Keep the same checkpoint file. The optional `--scene` flag
selects a level by its relative path, for example `--scene return.pxs`.
The default is the first scene. Only the selected world's index and
affected squares change, even if another level has an identical world.

```sh
python3 -IB tools/regions.py bake ../Road clear.pxrm --out ../Clear --revision BASE_REVISION
./bin/parallax --play-project ../Clear
python3 -IB tools/player.py ../Clear --out ../ClearDesktop
python3 -IB tools/px.py web ../Clear --format folder --out ../ClearWeb
```

Follow the stars. The cottage that blocks the first star in Road is absent
in Clear. Reopen Road to restore the original route. For a repeatable check
run `python3 -IB tools/test_regions.py -v`. The same 300 ticks reach zero
stars in Road and one in Clear.

The tool locks the source for reading and validates a temporary copy.
Blood checks the checkpoint against the index, square contents and IDs.
The tool validates every resulting world and packs game projects before
publishing the folder. Empty removals, stale or corrupt checkpoints, links
and occupied destinations are refused. A dry run also makes a temporary
copy. Allow disk space for the saved project. Limits are 65,536 entries,
32 path components, 128 MiB per file and 2 GiB total. Builds, Python
caches and private top-level files other than the thumbnail stay behind.
Use a fresh sibling folder with an existing parent.

This is an authoring operation. The new world requires a new export and
its own play saves. A built-in game does not yet record live scenery
removals in its autosave, and a checkpoint from the old index cannot be
applied to the new one.

## Things in squares that act

`acts` on a thing in a square makes it a copy of a template of the scene while the player is near: a pickup, power,
hazard, enemy, wall, turret, crate or platform. Add the template to the scene with its component and the flag `template`,
then add the others anywhere in the world. One `project_patch` can do all of it, with negative IDs for what it adds:

    {"op": "add", "x": 0, "z": 40, "height": 1, "yaw": 0}
    {"op": "component", "id": -1, "role": "pickup", "flags": ["template"], "value": 5}
    {"op": "add", "x": 700.5, "z": 3.25, "height": 1, "yaw": 0, "acts": -1}
    {"op": "streaming", "wake": 48, "keep": false}

The world remembers what was collected, defeated, hurt or moved, in play and in saves, on the desktop and in a browser.
Give templates whose changes matter most the flag `important`, because places and health are kept for 256 things.
See [SYSTEMS.md](SYSTEMS.md) for the rules and limits. `acts: 0` turns a thing back into scenery.

## Edit a route in place

On a disposable game, get the current revision from `project_inspect`. Use
`project_query` with a centre and radius to find a streamed object and read
its stable ID. This example assumes the ID returned for a test obstruction.

```json
{"project":"Valley","revision":"REV","dry_run":true,"operations":[{"op":"remove","id":1015221}]}
```

Pass this to `project_patch`. Check `world.removed`, then omit `dry_run`
and send the same revision. Open **Changes → History** in Studio or call
`project_history` with the new revision and the returned `.pxw` token.
Compare the saved scene and the squares that edit touched. Square rows give
the ID, position and presence on each side. A row only describes that square.
Review supports 32 squares and 4 MiB per snapshot. To undo the save, use
`project_revert` with the current revision and snapshot. Review later changes
first because reverting also unwinds subsequent square edits on the level.

`project_replay` accepts a plan with `inspect.resume_at` or an alternative
`inspect.compare` plan. With several levels use `inspect.card_after` and the
whole recording. The headless reader checks the world index and loads the
solids. A browser recording uses fully loaded squares and its own Wasm
instances for uninterrupted and resumed play. These checks do not measure
streaming latency. A changed index invalidates older play saves. Keep them
separate and undo to the exact original content to replay them.

Run the fixture in a built kit. The GL option needs Chrome, Playwright and
offscreen desktop GL. Without it Node and bin/play check every tick. Use
a fresh evidence path or omit the path for automatic cleanup.

```sh
make all bin/player play-web regions-web
PARALLAX_ROUTE_PROOF=../new-proof PARALLAX_MCP_GL_TEST=1 python3 -IB tools/test_route_history.py -v
python3 -IB tools/test_studio_squares.py ../new-studio-proof
python3 -IB tools/test_studio_far.py ../new-placement-proof
```

The placement check runs Studio beside an agent. It exercises moves between squares, a draft left by another writer, and a high placement ID followed by Duplicate. Use an empty evidence path. It also runs in `make studio-test` on Linux.

The route test adds a cottage, removes it and restores it. The first 300 ticks
collect one star only on the clear road. A second lap carries one heart.
Repeating the controls causes a respawn. A timed heal at the start of lap
two lets the same route finish with 80 points. The automatic pilot remains
limited to grid-only levels.

## Files

```
scene.pxs                    the scene: everything that acts, the rules, the light
scene.world/index.pxr        what exists, where, how large, and its hash
scene.world/<rx>_<rz>.pxs    the things in one square
scene.world/ground.png       optional picture of roads, meadows, water and woods
```

The folder has the name of its scene, so each level of a game can have a world of its own. All of them share the models of the project. Projects without such a folder are not affected.

| Limit | Value |
| --- | --- |
| Square | 128 m by 128 m, centred on `rx * 128`, `rz * 128` |
| World | 64 by 64 squares, 8,192 m by 8,192 m, `rx` and `rz` from -32 to 31 |
| Things | 512 in a square, 524,288 in a world |
| Height above the ground | -50 to 500 m |
| Size | 0.01 to 200 m high |
| Models | 512, `model`, `second` and `asset2` to `asset511` in `parallax.json` |
| Model images | Used at up to 2,048 pixels on high quality and 1,024 otherwise, or less when the memory does not hold them |
| Meadows | 8, up to 256 plants on 8 by 8 m together, about 30,000 around the camera |
| Overhang | A model may reach 64 m past the edge of its square |
| Square file | 256 KiB |
| Index | 2 MiB |
| Ground picture | Square PNG, 16 to 1,024 pixels |

Write these files with `tools/regions.py`. The exact form matters only to programs that read them.

**A square** is text with one spelling for each content:

```
PARALLAX SQUARE 1
2 0 0
12 3 -1250 0 6399 325 900 0 0 1 Old~barn Farm/East
1000001 40 0 150 0 80 0 -900 0 3 - -
```

The second line counts the things, the things that act and the rows of ground heights, 0 or 65. A row has 65 heights in centimetres, from west to east, as steps: the first counts from the first of the row before, the others from their neighbour. Then one line for each thing, in the order of the IDs:

`id slot x y z height yaw pitch roll flags name group`

* `x`, `y`, `z` and `height` are centimetres. `x` and `z` count from the middle of the square, -6400 to 6399. `y` is the height of the foot above the ground.
* `yaw`, `pitch` and `roll` are tenths of a degree, 0 to 3599 for `yaw` and -1800 to 1800 for the others. The thing turns about the middle of its foot: roll first, then pitch, then yaw.
* `flags` adds 1 for solid, 2 for "casts no shadow" and 4 for hidden.
* `-` stands for no name, `~` for a space.

An ID belongs to one thing in the scene and all its squares. It stays when the thing moves to another square, so rules and saves can rely on it. New things in squares count from 1,000,001. The last placement ID is 2,147,483,646. When the next ID reaches 2,147,483,647 you can still edit and remove things. Removing a thing never frees its ID. A batch that needs more IDs than remain leaves the whole world unchanged. Studio creates copies and plants above the IDs already reserved by the current world index. Reopening can free unused temporary IDs. It cannot free IDs already used by the world.

**The index** starts with `PARALLAX REGIONS 2`. The next line has the size of a square, the squares, things, things that act (0), models, rows of ground heights (65 when a square has some) and the next free ID. One line follows for each model: half width and half depth in ten-thousandths of its height, KiB of graphics memory for its shapes, KiB for its images, roughness and metal from 0 to 10 or -1 for the model's own, and the number of its solid parts. Each part has a line below its model: low corner, high corner (x y z in ten-thousandths of the height, from the middle of the foot) and 1 for a round one. Then one line for each square: position, things, things that act (0), bounds in whole metres, bytes, SHA-256 and the models it uses.

Last comes one line for each meadow: `meadow`, name, seed, plants on 100 m², reach in metres, lowest and highest plant in centimetres, clumping in percent, flags (1 off roads, 2 off water, 4 off woods, 8 no wind), x, z and radius of its area (0 is everywhere), the number of models and the models, the number of bare places and x, z, radius and 0 of each circle, or x, z, half width and half length of each box. An index without meadows is the same as before.

A world of the first test version (`PARALLAX REGIONS 1`) is refused.

The four channels of the ground picture are the distance to a road (0 to 32 m), the tone of the meadow, how close water is, and woods. The picture covers the bounds of the index.

## Where a model is solid

A solid thing collides as the box around its model. That is right for a crate and wrong for a house with a door, an arch or a tree. Give such a model its own shapes in Blender or any other program:

* Add an object whose name starts with `collision`, for example `collision_wall`. Nobody draws it or anything below it.
* Each mesh in it is one solid box along the axes of the model. Turn the thing, not the box.
* With `round` in the name, as in `collision_round_trunk`, it is an upright cylinder.
* Use at most 32 for a model and 4,096 for all models. What reaches past the visible model is cut off.

A house needs its walls beside the door and its roof, a tree only its trunk. Run `tools/regions.py index` after you replace a model. Things in the scene itself collide as before.

## Edit a world

```sh
python3 -I -B tools/regions.py info ../Wide
python3 -I -B tools/regions.py check ../Wide
python3 -I -B tools/regions.py find ../Wide 900 -40 30
echo '[{"op":"add","x":900.25,"z":-40,"height":8,"slot":2,"name":"Lamp"}]' | python3 -I -B tools/regions.py apply ../Wide
python3 -I -B tools/regions.py index ../Wide
```

`--scene level2.pxs` chooses another level. The default is the first scene.

`apply` takes 1 to 4,096 operations in world metres and degrees and does all of them or none.

* `add` needs `x`, `z` and `height`. `y`, `yaw`, `pitch`, `roll`, `slot`, `solid`, `shadow`, `hidden`, `name` and `group` are optional. Things are solid and cast a shadow unless you say otherwise. The answer lists the new IDs.
* `edit` needs `id`, then any of the same fields. A new place can move the thing to another square.
* `remove` needs `id`.

Only the squares that change are written, then the index. The first `add` creates the folder. Run `index` after you change a file by hand, replace a model or change its look. Until then the engine refuses that square and says why.

From Python, `Regions(root, scene)` in `tools/regions.py` has the same methods. Hold `project_mcp.lock(root, write=True)` while you call them.

## Meadows

A meadow covers the land around the camera with small copies of a few models: grass, flowers, ferns, pebbles. It is a recipe in the index, so thousands of plants take one line and none of the 512 places of a square. In a coding agent, use `project_patch` with `large_world:true` for a game:

```json
{"op":"meadow","name":"Flowers","slots":[6,7,8],"density":0.5,"height":[0.2,0.4],"reach":50,"clump":90}
{"op":"meadow_remove","name":"Flowers"}
```

All fields are in [tools/MCP.md](tools/MCP.md). Every computer and browser grows the same plants from the same seed. They keep off roads and water of `ground.png`, off solid things and out of the bare places, bend a little in the wind and away from the player, and thin out until `reach`. They have no ID, stop nobody and cast no shadow, and the rules never see them, so replays and saves stay as they were.

The cost is the triangles of the model times the plants in view. The engine makes lighter copies for farther plants by itself: a tuft of 1,200 triangles has 219 a few metres away and 80 farther out. Two meadows of such a tuft and flowers at 2 and 0.5 per square metre added 0.4 ms to a frame at 1920 by 1080 on high in the classic look and 0.7 ms in the cinematic one (RTX). Lower `density` and `reach` first when a game is slow.

Things stand upright at the height of the land under their middle, so on a slope the lower side of a wide foot hangs in the air. `{"op":"settle","x":0,"z":0,"radius":400}` sinks them until the whole foot is in the ground.

## Paths and woods

`project_patch` paints on the ground of a large world with the operation `paint`. In a game add `large_world:true` the first time.

```json
{"op":"paint","kind":"path","points":[[-40,12],[-5,3],[30,20]],"width":2.5}
{"op":"paint","kind":"forest","points":[[60,-20]],"width":45}
{"op":"paint","kind":"grass","points":[[-20,8]],"width":6}
```

`points` are places in metres on a smooth curve, and one point alone is a round spot. `path` is bare earth, `forest` a floor of needles and old leaves, and `grass` takes both away again. Meadows with `keep_off` road or woods leave painted places free, also when they grew there before. The ground is only drawn: nobody walks faster on a path, and the rules never see it.

All this is one picture, `ground.png`, with 0.25 to 8 m to a pixel depending on how much land is painted. The answer says how fine it is and warns when a path is too narrow for it. The picture keeps its own place, so a world that grows moves no path. Undo takes a painted path back like every other edit. You can also paint the file yourself: 16 to 1024 pixels square, RGBA with 8 bits. Red is 255 in the middle of a path and falls by 8 for each metre away from it, green is the tone of the meadow (128 is normal), blue is water that is only drawn (128 at the bank, 4 more for each metre into it) and alpha is the woods. A file without a place, for example from a paint program, covers the squares of the index from its west and north side.

## Land with a shape

`project_patch` shapes the ground of a large world with the operation `land`. In a game add `large_world:true` the first time.

```json
{"op":"land","do":"noise","x":0,"z":0,"radius":400,"height":8,"size":90,"seed":3,"falloff":0.3}
{"op":"land","do":"level","x":12,"z":-4,"radius":18,"height":2}
{"op":"land","do":"slope","points":[[0,20],[30,60,6]],"width":8}
{"op":"land","do":"carve","points":[[-80,0],[0,10],[80,0]],"width":14,"depth":2}
{"op":"land","do":"picture","file":"hills.png","x":0,"z":0,"radius":500,"height":40}
```

| `do` | What it does | Also takes |
| --- | --- | --- |
| `raise`, `lower` | a hill or a hollow, `height` metres in the middle | `falloff` |
| `level` | a flat place at `height`, or as high as its middle is now | `falloff` |
| `smooth` | takes the edge off, over `size` metres (12) | `falloff` |
| `noise` | natural hills up to `height` metres up and down, the widest `size` metres (60) | `seed`, `falloff` |
| `picture` | a grey PNG from `imports/`, black is `low` (0) and white is `height`, 8 or 16 bits, up to 2,049 pixels | `low`, `falloff` |
| `clear` | flat again | `falloff` |
| `slope` | a way along `points`, level from side to side. A point can say its height | `falloff` |
| `carve` | a bed along `points`, `depth` metres deep, whose bottom only falls | `falloff` |

`falloff` is the part of the radius, or of half the width, in which the change fades out. Heights go from -50 to 200 m. One call is one undo, whatever it holds.

**What stands on it.** Everything keeps its height above the ground, so it moves with the land: scenery, players, enemies, crowds, loose things, pickups, zones and lamps. The player walks up 50 degrees (1.2 m on 1 m), slides down what is steeper, and does not lift off downhill. Platforms, walls, doors and crates keep their level while they move, like a ferry. Things of the scene stand on whole metres, things in squares, also those that act, on centimetres. `project_query` gives the height of the land at a place and below each thing it finds, and `project_check` names a cliff under an enemy, a house that hangs over a slope and a stream that would run out over its lower bank. Put a house on `level` land.

**Water.** A `stream` lies in the land and runs down with it. Make its way with `slope` first, wider than the water, or the lower bank does not hold it. A `water` basin over a carved bed keeps its level, so it makes a lake.

**How it works.** The design keeps four promises.

- *The same everywhere.* A square holds 65 by 65 heights, 2 m apart, in whole centimetres. Between them lie two triangles with the diagonal from (1, 0) to (0, 1). One function of Blood, `play.floor_at(state, land, x, z)`, gives the height of the land less the hollow of a stream, and rules, feet, water and the test player all ask it. The shaders read the same whole numbers and cut the same triangles, so a foot stands on what is drawn. The digest is the same on the desktop, in WebAssembly and without a picture.
- *No seam.* The edge of a square is stored on both sides. An edit writes both, and `project_check` finds a step. Far land is drawn in four rings of squares, each twice as wide as the one before, that turn into the next one before they end, so nothing cracks or jumps.
- *Old projects stay as they are.* A world without heights has none in its files, and rules, pictures and digests are those of flat ground.
- *Streaming, saves and undo.* Heights are part of a square. A tick that needs a square that is missing waits for it, as it does for solids. The scene is put on its land once, before the first tick, and a save holds the result. Undo brings squares back like every edit of a world.

Two things to know. A hill does not hide the player: enemies look along the land, not through the air. And with hills nobody falls out of the world at 8 m below 0, because a valley may lie deeper.

## A scene that grows

`tools/regions.py grow PROJECT`, or `Regions(root, scene).grow()`, makes room in a full scene. It moves what only stands there into squares: things without a component, and plain walls, which become solid. What acts stays, and so does everything that a rule, a link or a setting names. IDs, names, places and rules do not change. The answer has a sentence for the user in `message`.

An editor or a tool server calls it when somebody adds the 129th thing, takes a snapshot first, and puts the new thing where it belongs: with a component into the scene, without one into the squares. The 25th model needs no growing. Add it as `asset24` and use it in squares. Things that act use the first 24 models for now.

A stopped `grow` can be repeated. It never moves a thing twice.

## Streaming rules

`regions.step` runs once a frame. It gets the position, the velocity, a memory budget and a time budget, and returns commands: load, cancel, place, drop, and the same for models. The same inputs in the same order always give the same commands. It never reads a clock or a file.

* The square under the player comes first, then the way ahead for the next two seconds in the order of travel, then what is in sight from near to far, then the rest. When the velocity reverses, the forecast reaches at most 96 m for that frame. Continuing in the new direction restores the full lead. Sight and collision reach stay the same.
* The usual limit is 24 reads. The scheduler reserves a quarter of these for nearby solids. After a long jump, destination requests can start while old cells are still being dropped. A step issues at most 64 commands.
* A region stays until it is well outside the area that loads it, so walking along an edge does not load and drop in turn. Memory pressure can evict it sooner.
* The hosts give each request a fresh ticket. Check it before reporting an arrival, even after moving back to the same square. A canceled read can still finish. In the browser a sector download continues if the rules still need a square in it.
* `View.time` budgets placement work in estimated microseconds, normally 1,000. A square costs 10 plus half its item count, rounded down. A small positive budget saves unused time for the first whole square that cannot fit, up to 265 microseconds. Zero allows only urgent collision placements. The remaining time guides model uploads, which may still send one piece per frame.
* A failed read is tried again after 1, 2 and then every 4 seconds while it is wanted. From the fourth failure on it counts in `dead`, and the host shows the reason until it works again.
* Models load nearest first. Streaming allows 12 outstanding builds. The desktop sends at most four jobs to its model workers at once. A canceled job already running holds a worker until it finishes. The browser aborts obsolete fetches and closes any images that still arrive. A finished model can stay warm for 240 steps after the last square releases it.
* When the graphics memory is full, a near model takes the place of one that nobody needs or that is needed much farther away. What has no room then lies behind the haze and never in front of the player. The counter `starved` says that it happened.
* `shrink_for` looks for the busiest place of the world before the start and halves the images of all models until that place fits into the memory. Only then the budget starts to cost distance.

**Missing regions are hidden by haze.** `clear` is the distance to the nearest region that cannot be drawn yet. The haze closes in to that distance at once and opens again slowly. The first picture waits until the next 256 m are complete.

**Collisions do not depend on loading.** `walk` moves an upright cylinder along the solids. A thing collides as its solid parts, or as the box around it. What leans collides as the upright box around each part. One can walk below a bridge. While anything the step could touch is missing, it answers `MISSING` and does not move. The game must then skip the whole step for everybody and try again on the next frame. It takes the same steps on a fast disk and on a slow network, only later. Never treat `MISSING` as free space.

With the default sight, regions are requested about 768 m before the player reaches them. A read may take 768 m divided by the speed before the game has to wait: 55 seconds for a runner at 14 m/s, 3 seconds at 256 m/s.

## Use it from a game

Desktop, in `regions_host.blood`:

```
let folder=world_folder(project.scene)
let h=region_open(root,folder,project_models(project),STREAM_CELLS,quality,sight,kib)?   // after Desktop.open
let reads=…, builds=…, parcels=…                         // three std.sync.Channel values
let reader=fork { region_reader("$root/$folder",h.world,reads,parcels,0) }
let modeler=fork { region_modeler(root,h.world,models,h.stream.shrink,builds,parcels,0) }
// each frame
if !region_step(mut h,reads,builds,parcels,view) { … h.problem … }
// each simulation step
let (x,z)=region_walk(h,x,z,dx,dz,radius,foot,top) ?? { … wait … }
// when region_near(h,view) was true once
region_show(mut h,region_camera(x,y,z,yaw,pitch,aspect,sight),sun)
Desktop.draw(…)
// at the end: close reads and builds, join both tasks
```

`regions_run.blood` is a complete example, including the shutdown order. A game with its own movement can call `regions.solids` for the boxes in a circle and `regions.ready` to ask early.

A saved game or a teleport can move the player to a place that is not loaded. Set the view there and call `region_step` until `region_near` is true, then continue.

Browser, in `browser/regions/`:

```js
const rules=new Rules(await loadRules('regions.wasm'));
const source=await WorldSource.open('world/world.json');
rules.open(source.index,256,{sight,memory,least:low?1:0});   // metres and KiB
source.startModels(rules,'regions.wasm');
const layer=new RegionLayer(gl,rules,source,{low,sight,memory});
// each frame
if(!layer.update({x,z,vx,vz}))show(layer.problem);
layer.draw(view,projection,seconds);          // or scene.background=layer.background(seconds)
// each simulation step
const next=layer.walk(x,z,dx,dz,radius,foot,top);   // null means wait
```

Show the first picture when `layer.near()` is true. On `webglcontextlost` call `layer.contextLost()`, on `webglcontextrestored` call `layer.contextRestored()`. The layer builds everything again from its files.

`make regions-web` compiles the rules to `browser/regions/regions.wasm` and copies `shaders/regions.glsl` into `shader.js`. Commit both results.

## Games in a large world

```sh
python3 -I -B tools/px.py new ../Valley --template wide --world grid
```

This makes a 2 km wide land with villages, forest, lakes and roads, and a small game along the road from one village to the next. In the Hub it is under New project, "Wide Valley", and agents call `project_create` with `template=wide`.

`--template valley`, "Beacon Valley" in the Hub, is the finished example: a valley 1 km wide with hills, a brook with a bridge, three meadows, 8,000 trees, ferns and stones, a village and a beacon. Its land is one function of the place, `height()` in `tools/valley_world.py`, and its plants come from `tools/greenery.py`, which makes leafy trees, firs, bushes, hedges, grass, flowers, reeds, ferns and stones without any file.

The scene holds the game and the squares hold the scenery. All 128 objects of the scene are free for things that act. They stand on whole metres up to 1,850 m from the centre. The scenery stops players, enemies and shots like a wall in the scene does.

- **The same everywhere.** `play.step_in` takes the squares as a `play.Land`. When a tick needs a square that is not loaded, nothing changes and the host asks for it. Then the same tick runs again. A slow disk or network can delay a game but never change it.
- **Identity.** Version 2 of the payload ends with the SHA-256 of `index.pxr`, which holds the hash of every square. A changed world needs a new pack or export.
- **Characters beside 24 models.** Only models in slots 0 to 23 can act. `project_character` without a `slot` takes one of them: when all 24 are in use, a model that only shows scenery of this world moves behind the others. The answer names it in `made_room`, and `undo` lists the snapshots of the way back. When every slot belongs to the scene, the new character gets a slot from 24 on. There it can stand as scenery, and the answer says how it can act. `project_animation` changes a model in any slot.
- **Animated models as scenery.** Streamed squares use the imported standing pose. Build `bin/character` before indexing an animated slot. An unused slot may keep its original bind measurements. Before placing a previously unused animated model with old measurements, reindex a copy with `python3 -IB tools/regions.py index PROJECT` and check it. Retain the prior world and saves because an index change also changes the payload.
- **One light.** `shaders/regions.glsl` draws with `shaders/look.glsl`, so scenery and game share sun, haze and shadows on every player.
- **Tools.** `bin/play check`, `pack`, `replay` and `pilot` take `--world LEVEL=FOLDER`, for example `--world 1=Town/scene.world`.
- **Export.** The desktop export takes the folder of every level along. The browser export needs `format=folder`. On one data-only level, pass the same seed-1 steps you used in `project_replay` to `project_export` in `replay`, together with `status` or `min_score`. The check runs against the indexed world and again against the exported files. Without a plan, the test player tries to win and its game is the check. When it cannot, a short walk is. See the [agent guide](tools/MCP.md).

Limits of this version:

- The browser export is a folder, never a single file.
- Large worlds are not meant for phones. Pictures of far things keep their full size, so a phone can run out of memory.
- Land with a shape has no overhangs and no caves. Build those from models.
- Rules and game code cannot send a ray through the scenery. Code can list what is solid around a place.
- At most 128 things act at the same moment, see [SYSTEMS.md](SYSTEMS.md) for things in squares. Own game code runs in a large world too, see [GAMECODE.md](GAMECODE.md).
- The test player (`pilot`, `project_playtest`) goes by a fine map of 80 m around it and a coarse one of the whole way, whose cells grow with the distance: 1 m up to about 600 m, 4 m at 2.5 km. A way through a gap narrower than such a cell can escape it, so "unreachable" for something far away means that it found no way, not that there is none.
- The camera stops at solids and passes through leaves, which fade while they cover the view. A house without solid parts still lets it in.

## Browser export

`tools/regions.py web` writes a folder for a static host. Eight by eight regions share one file, so a full world is at most 64 region files. Each name holds the hash of its content, so a host can cache everything in `world/` except `world.json` for ever. Every region and model is checked against its hash before use.

## Tests and measurements

`make regions-test` needs no GPU. It runs the Blood tests, the tests for the tool, and a Node test that compares the browser rules with the desktop program on the same world. `make regions-host` runs the desktop program with slow reads, a fixed walk and repeated loading.

```sh
./bin/parallax --world ../Wide --flight 60 --slow 60
./bin/parallax --world ../Wide --walk 20 --slow 500
./bin/parallax --world ../Wide --cycles 30
node browser/regions/run.mjs ../WideWeb --query "flight=60" --slow 60
node browser/regions/run.mjs ../WideWeb --shot view.png --query "pose=0,13,70,10,-6"
```

`--all` and `flight=60&all` load everything at once for comparison.

`tools/test_travel.py` goes twenty times from a room to a street, to a place a kilometre away, onto a wing that flies 500 m and home again, while every square comes late. The browser's rules, the live page and the desktop must agree at every tick, and a picture after twenty returns must equal, byte for byte, that of a player which loaded nothing else before. `regions/travel_tests.blood` looks at the squares themselves: in every fourth frame all that is shown is compared with the files, and in every tick the walls near the player.

Flight duration sets the speed around the *entire* circuit. To sample
only its first few seconds use `--flight 60 --stop 4` or
`?flight=60&stop=4`. Both hosts calculate the smallest safe duration
with `regions.tour_seconds(world)` (`rules.tourSeconds()` in JavaScript).
It checks the peak X and Z velocity on each cubic leg, including between
frames, against 1,000 m/s per axis. A 32 × 32 world needs at least
15 seconds. A shorter request reports the needed duration before the
first region load. Each measurement is limited to 3,600 seconds in
total, including desktop loops. This caps the five native timing arrays
at 8,640,000 bytes.

For custom routes, call `regions.check_view(view)` and
`regions.reason(code)` before dispatch. In JavaScript a refused
`rules.step(view)` returns `null` with the reason in `rules.problem`.
Correct the position, speed, distances or limits and resubmit the view.
The refused step consumes no streaming tick.

## Measured on 28 December 2026, with the first file format

These figures are older than the present format, 512 models and tilted things.

One computer: Ryzen 9 9950X3D, 30 GB of memory, GeForce RTX 5070 Ti, Linux, driver 620.85. Before each run the graphics card was 2 to 15 % busy with other programs, and the processor load was 3 to 17. It was higher during the thirty rounds of loading and dropping. Each row is three runs, and each figure is their median, unless it says otherwise. Long frames count all runs.

`--slow` adds a delay to every read, so it stands for a slow disk or a network.

| World | Regions | Placements | Size | Models |
| --- | --- | --- | --- | --- |
| Wide | 1,013 | 53,960 | 4 km | 8 |
| Dense | 4,070 | 504,861 | 8 km | 8 |
| Districts | 1,013 | 53,960 | 4 km | 24, 16 of them with three 1,024 pixel images and used in one district each |

### Desktop, 1600 by 900

A flight of 12 to 20 seconds at up to 243 m/s.

| Wide | First picture | Full view | Work for a frame, median / p95 / p99 | Longest | Missing regions shown |
| --- | --- | --- | --- | --- | --- |
| Reads as they are | 6 ms | 73 ms | 0.61 / 0.76 / 0.87 ms | 1.8 ms | 0 |
| 20 ms for each read | 43 ms | 195 ms | 0.59 / 1.42 / 2.23 ms | 32.9 ms | 0 |
| 60 ms for each read | 123 ms | 407 ms | 0.63 / 0.80 / 0.89 ms | 3.0 ms | 0 |
| Everything loaded first | 70 ms | 72 ms | 0.75 / 0.97 / 1.19 ms | 23.6 ms | 0 |

Before the reads ran side by side, 60 ms for each read meant 5.9 seconds to the first picture and 3,720 missing regions.

While the first picture is up and the view is not full, haze covers what is missing. This lasts about 1.6 seconds of the flight, because the haze opens slowly on purpose.

Three of fifteen flights had one to three frames above 16 ms. Loading, uploading and choosing what to draw took at most 3.2 ms each in all of them, and it also happened with everything loaded. The rest of such a frame went into drawing calls, or the program was interrupted. The cause is not known.

### Where streaming starts to pay

The time to the first picture, measured in flights of 1 to 20 seconds. "Everything" uses the same loader with 24 reads at once. A loader made only for that would be faster, but it would still grow with the world.

| World | Each read | Streaming | Everything first |
| --- | --- | --- | --- |
| Wide, 1,013 regions, desktop | as it is | 6 ms | 70 ms |
| Dense, 4,070 regions, desktop | as it is | 21 ms | 452 ms |
| Districts, 1,013 regions, desktop | 60 ms | 122 ms | 3.5 s (two runs) |
| Dense, 4,070 regions, desktop | 60 ms | 125 ms | 13.9 s (two runs) |
| Dense, 4,070 regions, Chrome, from opening the page | 60 ms for each file | 0.8 s | 5.8 s |

* **On a fast local disk streaming hardly matters.** Even the dense world loads in less than half a second. Use it there for models, not for placements.
* **On a slow disk or a network it matters early.** At the rate above, everything takes about one second for 300 regions. Streaming takes about the same time for every size.
* **Frame time gains little.** In the dense world the median work was 0.86 ms with streaming and 1.40 ms with everything loaded. In the wide world the two were nearly equal.
* **Memory gains only when models belong to places.** Placements are small: 5 MB with streaming and 21 MB for all 504,861. Wide and Dense use every model everywhere, so both ways need 42 MB of graphics memory. In Districts it was 73 to 107 MB with streaming and 207 MB with everything.
* **Downloads shrink.** The first two seconds in Chrome needed 2.3 MB. Everything was 10.4 MB.

### Chrome 159, 1600 by 900

* An 8 second flight over Wide, one run: work 0.2 ms in the median, 0.5 ms at p99, 2.2 ms at most. No late frame and no missing region. The first picture came 0.4 seconds after opening the page.
* Dense with 60 ms for each file: 0.3 ms in the median, 0.6 ms at p99, no late frame and no missing region.

### Loading and dropping again and again

* Desktop, 30 rounds with 10,740 loads and as many drops, one run: graphics memory stayed at 38 MB. The program grew from 195 to 237 MB in the first 12 rounds and then stayed there.
* Chrome, 12 rounds with 4,296 loads and as many drops, one run: graphics memory stayed at 38 MB, the script heap at 3.4 to 3.5 MB after a forced collection, and Wasm at 3.5 MB.

### Android emulator, not a phone

Android 15 with WebView 124 on the same computer. Its graphics card did the drawing, so the frame times say nothing about a phone. WebGPU was not available and WebGL 2 was used, with textures of 4,096 pixels at most.

* Wide, two flights of 8 seconds: no late frame in 960, work at p99 0.5 and 0.9 ms. An earlier flight of 20 seconds had 25 late frames in 1,200, the longest 267 ms. The cause is not known.
* Eight rounds of loading and dropping: all memory figures stayed the same.
* Worked: two fingers at once, walking, turning the screen, the camera cutout, going to the background and back, and a forced loss of the graphics context, which was back after 0.12 seconds.
* With the server gone for six seconds the haze closed in, and the world came back by itself.
* The exported games Lantern Vale, Pulse Relay and Star Keeper and a campaign opened and could be played. They were played only briefly. Memory stayed flat over 18 level changes: 95 to 111 MB for the app and 73 to 92 MB for the page.

## Check on a real phone

Nobody has run this on a phone yet. The results above come from a desktop and from the Android emulator. The check takes about fifteen minutes.

1. Connect the phone by USB, turn on USB debugging and run `adb reverse tcp:8080 tcp:8080` on the computer. The page then counts as local, so nothing has to be opened to the network.
2. Run `python3 -I -B tools/regions.py serve ../WideWeb --port 8080` and open `http://127.0.0.1:8080/?stats` in Chrome on the phone.
3. Write down the phone, the Android version, the Chrome version, and the numbers in the corner after ten seconds.
4. Move with the stick and look around with the other hand at the same time. Both must work together.
5. Press Up and Down, then Walk. Walk against a house. You must slide along it and never enter it.
6. Turn the phone. The buttons must stay clear of the camera cutout and the gesture bar, and the picture must fill the screen.
7. Go to the home screen for a minute, open two other apps, and come back. The world must return without a reload. Note it if you see "Paused" for longer than a second.
8. Lock and unlock the screen. Do the same check.
9. Open `?flight=60` and copy `JSON.stringify(worldResult)` from `chrome://inspect` on the computer.
10. Play for ten minutes with `?stats`. Note the frame rate at the start and at the end, and whether the phone gets hot.
11. Turn on flight mode for five seconds while you fly forward, then turn it off. The haze must close in, open again, and show no message that stays.
12. Repeat steps 4 to 8 with an exported game from `tools/px.py web` and with a campaign from `tools/web_campaign.py`. Switch levels ten times and watch the memory in `chrome://inspect`.
