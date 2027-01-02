# Optional systems of a game

Water with a level of its own, the sound of a place, loose bodies, joints, crowds, characters that step, people who act a scene, the light of a level,
and large worlds where things act. Each is an operation of `project_patch`, and a game can use several at once. `project_inspect` with `operation=water` or another
name shows the fields. Below is one part for each, with an example and its limits. How they are built comes last.

Four things that first games stumble over:

- A switch is pressed by touching it. Give a lever a `radius` a little wider than its model.
- Loose bodies start where they are placed. Put a barrel near the water line, or it first rises from the floor of the basin.
- A gate for water is a `door`. Nobody has to walk through it: a switch opens it, and the water does the rest.
- A picture of the start shows tick 0. Look at a moment some seconds later to see water run and people walk.

## streaming

`acts` on a thing in a square names a template of the level: a pickup, power, hazard, enemy, wall, turret, crate or
platform. Asleep the thing is scenery and one bit. Within `wake` metres of the player it becomes an ordinary copy of the
template, so its model, animation, collisions and the rules that name the template work as for any copy. A rule for
`collected` or `defeated` may also name one such thing by its ID.

What happened to it is kept: collected and defeated things stay away, and one that was hurt or has moved is found again as
it was left. `restore_scenery` brings back a thing, and `remove_scenery` takes one away for good. With `keep` this goes on
into every later level that has the same world. Saves hold all of it.

Limits: 16,384 acting things in a world. About 100 are awake at a time, the nearest first, and 16 places stay free for
shots. Everything that is gone for good is remembered, for all 16,384. The place and health of what was hurt or moved is
remembered for 256 things that sleep. When one more changes, the one left longest ago is again as the world has it. Give a
template the flag `important`, such as a boss or a crate of a puzzle, and its copies are remembered first: they only make
room for one another, and a plain thing never takes their place. Nothing is lost in silence. `project_playtest` and
`project_replay` say with `forgotten` how often it happened, and a playtest warns with `memory_full`.
Rules can take away 128 pieces of plain scenery. Things in squares never count towards winning by themselves.

## water

Water with a level and a flow. Every row gives a placement one `part`:

| part | on | what it does |
|---|---|---|
| `basin` | a zone | Water may stand and flow in `width` by `length` around it, along x and z, in cells of `grid`. `floor` is its height above the ground, `level` that of the water at the start. |
| `fill` | a zone in a basin | At the start the water stands at `level` here, as far as walls and closed doors let it. |
| `source`, `drain` | anything in a basin | Gives or takes `flow` while the placement is shown, a door or switch while it is open or down. It stops at `level`. |
| `pipe` | anything in a basin | Joins this place with the placement `link` in the same or another basin, `flow` at 1 m of difference. |
| `float` | a crate or a still platform | `weight` in percent of water: 50 is half under, over 100 sinks. `moored` moves up and down only. Crates float at 50 without a row. |
| `gauge` | a zone in a basin | Entered by the water when it reaches `level`, no longer by the player: `{"event": "entered", "subject": 9, "action": "open", "object": 14}`. |

Nothing is said twice. Walls, things that stand on the floor, sunk crates and closed doors hold the water, so a door is a
gate and a low wall is a weir. A lock:

    {"op": "water", "id": 20, "part": "basin", "width": 240, "length": 60, "level": 7}
    {"op": "water", "id": 21, "part": "fill", "level": 26}
    {"op": "water", "id": 22, "part": "float", "moored": true}
    {"op": "rule", "index": 0, "event": "pressed", "subject": 23, "action": "open", "object": 24}

The player wades slower the deeper it gets, swims from 72 percent of the own height, drifts with the flow and climbs onto
what is little higher than the water. Things on a raft go along with it. The ground style `water` stays what it was, a
picture without depth, and both may be in one scene.

Water is neither made nor lost but by sources and drains: a scene holds what it had, plus what came, minus what went, to one part
in a billion, also through a dam that breaks and a save in the middle of it. Code reads `w.water(x,z)`. `water_force` gives force and torque
on a box in any pose and `water_push` the same back to the water.

Limits: 8 basins with 2048 cells together, 56 other rows, 16 m deep. Below the ground only in a stream or pond. Enemies do not
notice water, scenery of a large world does not hold it, and a floating thing does not raise the level. With 10 m³ in a
second a source or drain may end 10 cm past its level.

## stream

A brook, river or pond in the ground, dug with one operation. This one is 6 m wide, 1.2 m deep and runs from the first point
to the last:

    {"op": "stream", "through": [[-28, -6], [-10, 3], [6, -2], [28, 5]], "width": 60, "depth": 12}

The points are metres and become a smooth curve. A point may have a width and depth of its own, `[6, -2, 90, 15]`, and one
point alone is a round pond. Banks wander by `rough` percent, the water is shallow at the edge and deep in the middle, and it
shows its bed there. The player walks down the bank, wades and swims by the depth of each place. Crates float along
where it is deep enough, and things without a motion that stand at 0 lie on the bed. A platform that reaches both banks is a bridge.

`level` is the water below the ground, `flow` 0 lets it stand. The operation adds a zone for the water, and one each for
spring and mouth when it flows, in the group `Stream/0` and so on, so a later `-1` in the same call counts 3 more. The same
call with `"number": 0` digs that stream again, and with `"remove": true` fills it in. Walls, doors and the parts of `water` work
in it as in any basin: a door across the brook is a sluice. It stands on the deepest place below it, so make it as much
higher as the brook is deep. A wall on the ground holds the water down to the bed as well, also one that rests on both banks.
What has a `lift` lets the water run below it.

Limits: 8 streams with 46 points together, 6 m deep, and all water has 2048 cells. 60 m with bends get cells of about 1 m.
The rules see the water in those cells, the picture shows the exact bank. The ground needs a style other than `none`, and
it may not hurt. Things in the squares of a large world do not sink into a bed: lower
them yourself, and leave out models that lie there as ground, because they hide the hollow.

## room

How a scene sounds beside its files. One operation for the whole scene, and nothing sounds different without it:

    {"op":"room","space":"wood","wind":60,"rain":80,"water":70,"insects":50}

`space` is the echo of the place: outside, wood, room, hall or cave, `echo` how much of it. Effects, footsteps, landings,
loops and voices with a place go into it, music and a voice from everywhere stay dry. `wind`, `rain`, `water` and `insects`
are beds that the engine makes without a file. Wind comes in gusts and rises with rain and clouds, rain is heard while it
rains, insects at dusk and at night, and water comes from the side of the nearest basin or [stream](#stream), louder where it
runs. `walls` is how much solids, closed doors and hills take from what is behind them. `duck` is what a voice leaves of music and
ambience, `cross` the time from one music to the next.

It is only heard: no part of the state, a save or a digest. `project_replay` with `audio` returns the mix and the level of
each part. Good first values are 40 to 70, and 100 is loud.

## figure

Characters with legs move by themselves, in every game and without a row here: feet stay where they stand, find steps,
slopes and moving platforms, the hips follow, steps get longer and quicker with the real speed, the body leans into a
start, a stop and a turn, knees take a landing, a hit moves the spine, and the head follows a near enemy, a pickup or who
speaks. The clips of the model stay the base. A model without a walk gets one.

Each step is read from the clip itself: when a foot carries, where, and how far the loop goes. The clip then plays as fast
as the figure moves over the ground, with half of a change of speed in longer steps, and the sole that is down is held and
rolls. From one clip to the next the old movement goes on and dies away instead of a cross-fade. A blow or a hit over a
walk moves the upper body while the legs walk on. Somebody who stands breathes, shifts the weight and glances about, less
if the idle clip does it already. Eyes on one joint named `eyes` blink. Joints with names like tail, ear, hair, cape,
scarf, skirt or ribbon, and an unnamed chain behind the hips, are springs that trail behind a start, a turn and a fall.

A row only tunes one placement, or a template and all its copies:

    {"op":"figure","id":1,"stride":120,"lean":60,"look_at":7}

`on: false` plays the clips as they are. `feet`, `hips`, `stride`, `lean`, `landing`, `flinch` and `look` are percent,
`sight` is how far away it notices things and `look_at` holds its eyes on one placement. `life` (breath, weight, glances),
`springs` and `blend` (time from clip to clip) are percent too and 0 is off. `blink` and `layers` (blows over a walk) are
true or false. For a statue with an idle clip use `"life":0,"blink":false,"look":0`.

This is only drawn. `figures/` reads the state after each tick and gives joint matrices to both hosts, natively and
through `px_figure_*`. It is no part of the state, a save or a digest. So what it remembers starts afresh after a load.

A model is a figure when two or four legs of thigh, shin and foot are found, by names (generated characters, Mixamo,
Unreal, 3ds Max, Blender and the like) or else by their shape. All three joints must move vertices. Everything else keeps
its clips exactly. `bin/play figures GAME.bin PLAN.json MODEL.glb...` says how many legs each model has, and
`browser/play/checks/figures.mjs` measures how far soles slide and sink. `node browser/play/checks/gait.mjs --model
NAME=FILE.glb:HEIGHT:SPEED` lists for a model of yours the drift of each step in mm, jumps in the pose and knees that flip,
for slow, normal and fast walks, turns, stairs, platforms and every change of clip, and with `--film OUT.png --scene
walk|turn|stop|land|stand` draws a strip of it. `planted` is what a sole slides while it is pressed to the ground, `edges`
what it moves in the last millimetres before it lands, as it leaves and when it only skims the ground.

Soles that hang on the shin as well slide under every step, whatever the feet do. Give the skin below an ankle to the foot
alone, as `create_character` does.

### Comparing foot contact on one route

With `bin/play`, `bin/character` and `play-web` built, run the following from the engine directory.

    node browser/play/checks/gait.mjs --paired --crew man,tinker --json contacts.json
    node browser/play/checks/gait.mjs --paired --crew man --film turn.png --walker 16 --from 282 --every 5 --frames 6

The probe records 24 walkers for 900 ticks at 120 Hz in the normal crowd scene. It reads the same two pose rows and
blend as the browser player. It also gives each recorded path, facing and size to a separate copy of the individual
figure solver on flat ground. Each strip pair shows the shared pose on the left and the individual pose on the right
for the first model. `walker` counts from zero and `from` is the game tick. Keep the whole strip within 8,388,608
pixels (two images per frame times `wide` times `high`). These are software views of the skinned
mesh. The individual uses its own gait phase and supporting foot. This measures the motion of the feet, without
testing a switch between the two poses, camera visibility, hardware drawing or frame cost.

The table counts adjacent tick pairs after the first 31 ticks, at constant size, ending within 8 m of the origin.
It groups them by the crowd's current motion. `change` covers gait blends, `idle` standing, `straight` up to 0.3 rad/s,
`turn` up to 2 rad/s and `sharp` faster turns. A contact counts one foot pressed on both ticks, with its lowest sole
vertex below 0.1% of body height plus 0.5 mm. The probe follows the previous lowest vertex across that pair.

* `p95mm` measures the 95th percentile of horizontal contact movement. `mmPerM` sums it over all pressed feet and
  divides by the distance the walkers covered in the group. Per-metre figures need over 0.5 m of travel.
* Check `contacts` alongside `pairs` and `lowestP95mm`, the 95th percentile height of the lowest sole in mm.
  A foot that spends more time in the air can register less sliding.
* The JSON gives `worst` with walker, foot and ending tick. `noSpin` removes the displacement caused by turning the
  old contact about the walker. `noSpinOrSide` also replaces the travel vector with a forward step of the same length.
  Both are estimates in mm/m. `distanceErrorMmPerM` sums the absolute difference between each distance used to advance
  the gait and the distance actually travelled, in mm per metre.

## atmosphere

One row for the light of a level: where the sun stands, haze, sunbeams and tone. `light`, `fog` and the sky colours of the
`game` operation stay the base. A level without the row looks as before.

    {"op":"atmosphere","sun_turn":40,"sun_height":18,"warmth":35,"haze":200,"shafts":150}

`sun_turn` and `sun_height` are degrees, and shadows follow. `warmth` goes from -100, cold, to 100, golden. The others are
percent of the usual: `exposure`, `haze` of the fog, `shafts` of the beams, `bloom` and `saturation`. A field left out of a
new row is the usual one, and `"remove":true` takes the row away.

Beams need three things: haze, something that breaks the light, such as crowns or a doorway, and a camera that looks towards
a low sun. From above there is only soft haze. In clear air there are none.

`shafts`, `bloom` and `saturation` belong to the cinematic look, which new games have (`look` in parallax.json). Beams and
bloom are drawn on the desktop above low quality and in browsers with WebGPU. WebGL 2 shows the rest of the row.
This is only drawn: no part of the state, a save or a digest.

## bodies

A row makes a placement loose: it falls, stacks, tips and rolls, and can be pushed, shot, struck and stood on.

    {"op":"bodies","id":12,"mass":30,"friction":60,"bounce":0,"shape":"box"}

The box or ball is as large as the model in its placement. Scenery, crates, walls and hazards without a motion can be loose,
and so can templates, whose copies are then loose too. The player pushes about 50 kg, more in a dash. Loose things press
switches. They do not collect, enter zones, win or hurt enemies by falling on them. A thing at rest sleeps until something
touches it or what it is tied to goes away. One that falls below the world returns to its place if it restores, else it is gone.

In a basin of `water` a body floats by its mass: 300 kg in 1 m³ is 30 percent under, over 1000 kg sinks. It needs no `float`
row and gets none. The flow takes it along, also out over the edge of a basin without walls. It stays awake while it is wet.

## joints

A row ties a loose body `a` to `b`: another body, something solid, or 0 for a point of the world. Where things stand at the
start is how they are tied, so place a gate shut. `x`, `y`, `z` are cm from the middle of the base of `a`, along its own axes.

    {"op":"joints","index":0,"a":15,"b":14,"kind":"hinge","x":-100,"axis":"y","low":-100,"high":100}
    {"op":"joints","index":1,"a":13,"kind":"rope","y":100,"to_x":600,"to_y":800,"to_z":-500,"link":7,"links":6}

A `hinge` turns about one axis between `low` and `high`, with a motor when `force` is set. A `pin` turns every way. A `rope`
only pulls, a `spring` pulls and pushes. `breaks` is the load in N that tears it: weight in kg times gravity, and about four
times that in a flat rope bridge. A rope with it gives a little under a jerk and tears once it is a twentieth and 2 cm longer.
The others go by the mean load of a tick. A rope to a thing that is hidden or broken
lets go: hang a drawbridge on a latch and hide the latch with a rule. `link` names a placement, best a template, whose model
is drawn `links` times along a rope or spring. A rope bridge is planks with a hinge between each two and ropes to the banks.

No body gets through a wall, whatever its speed (80 m/s at most) and whatever strikes or squeezes it. Stacks of blocks that
differ in size and weight stand. Ten high with weights 1 to 20 a few still fall. So do ten of a few centimetres each, and a tower
that gets heavier block by block towards the top.

Limits: 128 bodies and 64 joints, each body one of the 128 objects. In a world of squares, bodies more than 48 m from the
player wait. A body that sleeps out of range there comes back upright. Copying a rope that ends in the world keeps that end.

## sway

Trees, bushes, ferns and tall grass move in the wind, near and in the large world, and their shadows with them. Nothing has to be
set: the players see by a model whether it has leaves, on cards with holes or as many loose sheets. A house, a fence, a trunk
without leaves and a figure with bones stand still. With `wind` in the [room](#room) it blows as hard as that sounds, and
harder in rain. One operation decides for one model:

    {"op":"sway","index":0,"slot":3,"amount":0}

`amount` is in percent: 0 holds it still, 100 is as usual, 300 a storm. A palm or a cactus that is one closed surface
can move that way too. It is only drawn: no part of the state, a save or a digest, and nothing bumps into a branch that
moved. Low quality leaves out the moving shadows of the large world.

## crowd

One row is a group of people beyond the 128 objects. `figure` names the placement whose model they have, usually a
template, and `count` says how many there are. `place` and up to three more name zones or other placements. `area` in
0.1 m makes a circle around each, and 0 takes the placement's own size.

| mood | what they do |
|---|---|
| wander | stroll to anywhere in their places and pause there |
| commute | walk the places in order and back |
| gather | stand around the second place, or the only one |
| leave | walk to the nearer end of their places and are gone |

With `through` they are gone at the last place and others come in at the first. `fears` names what they run from within
`distance`. At `phase` the group takes the mood `then`, so the rule action `phase` turns a market into a flight.

They go around walls, closed doors, crates and the solids of streamed squares, and around each other. They step aside for
the player, who gets through a dense crowd more slowly. On hills they walk up and down and keep off what is too steep.
Nobody appears or goes at full size while the player is near.

What moves on the ground, such as a cart, a sliding wall or a beam that turns, drives nobody through. People see it coming
1.6 s ahead and run to the nearer side at up to 3.2 m/s. Whoever is too late is pushed along, and one that is caught before
a wall is gone in a moment and comes in again later.
Its people share 256 poses of their model: one loop each of standing, walking and running, walked once with planted feet as
under `figure`, so soles hold on a straight way at any speed. In a turn and a change of gait they still slide. `on: false`
in the `figure` row of the model's placement takes the plain clips.

A figure with a skeleton takes its steps from the metres it has covered, as the player does. A model without
one glides. All people of a model share 256 poses that the host makes once.

Limits: 512 people in 16 groups. They walk on the ground and never on floors above it, find ways up to 200 m, and rest when
their group is more than 150 m from the player. Shots, switches and zones do not notice them.

## Distance detail

During play the two desktop players, WebGL 2 and WebGPU can draw several copies of a model at different detail levels
in the same frame. The original, its placement IDs, collisions and animation stay unchanged. A game replay prepares the lists
before the first capture. Live play begins with the full model available.

On a desktop with more than one Blood task slot, Studio Play, the exported grid game and `--game-report` prepare
one model at a time on a worker. The drawing thread checks for a finished list once per frame and uploads it there.
Stop and Play keep work for unchanged model buffers. Replacing a model or reloading the project invalidates its old
result. The worker's memory still counts until that result is collected. Closing the window cancels the worker.
Studio replay review, desktop captures, recording, fixed-view benchmarks and single-thread play still prepare lists
in short slices on the drawing thread. The frame when detail first changes can vary during live play.

For a model with at least 400 triangles, the engine tries surface offsets of 0.3%, 1% and 3% of its height. It checks
material boundaries, colour, normals, texture coordinates and joint motion. A list has to save at least 30% of the previous
list's triangles. Close objects and objects in hand keep the full model. A distant model may stay whole if no list qualifies
or the estimated preparation cost exceeds 64 MiB per model or 128 MiB across slots. These estimates are separate from
texture memory. To check a GLB before importing it, run `bin/character far tools/rigs/ray.glb` in the kit.

Detail changes with projected size. At high, balanced and low quality the target error at original corners is 0.6, 0.9 and
1.3 pixels respectively. The camera must move an extra 10% away before the model loses detail. On approach it regains
detail at the original threshold. These targets do not bound changes to every pixel in a moving silhouette or a shadow.
See [how to compare frames](tools/MCP.md#search-a-level-and-check-its-frame-budget).

## routine

A timetable for crowds. A row says what one group does in one phase of the game: `crowd` is the number of its row, `mood`
one of the four above, and `place` 1 to 4 keeps them to one of their places, with 0 for all. In a phase without a row the
group does what its own row says. Rules make the clock, and open the shops and light the lamps in the same moment:

    {"op":"routine","index":0,"crowd":0,"phase":1,"mood":"gather","place":2}
    {"op":"routine","index":1,"crowd":0,"phase":2,"mood":"wander","place":2}
    {"op":"routine","index":2,"crowd":0,"phase":3,"mood":"leave","place":1}
    {"op":"rule","index":0,"event":"start","action":"phase","value":1}
    {"op":"rule","index":1,"event":"phase","subject":1,"count":600,"action":"phase","value":2}

and so on from 2 to 3 and from 3 to 1. `leave` with a place lets them go home there, and in the next phase they come out at
that place again. Whoever comes back from farther than 250 m finds everybody where the phase has them, as if the day had
gone on. At that distance they change their places at once.

Limits: 64 rows. All groups share the one phase of the game. A group that is far away uses no time, so nothing happens to
its people there that rules could notice.

## acting

People who play a scene: they pick things up, hand them over, put them down, speak, look, go to each other, fall and get
up again. Each row is one thing that one of them does in one phase, `at` tenths of a second after the phase began:

    {"op":"acting","index":0,"who":2,"at":0,"does":"hold","thing":4,"hand":"both"}
    {"op":"acting","index":1,"who":2,"at":6,"does":"say","to":3,"text":6,"long":24}
    {"op":"acting","index":2,"who":2,"at":24,"does":"give","thing":4,"to":3}
    {"op":"acting","index":3,"who":3,"at":88,"does":"put","thing":4,"to":5}
    {"op":"acting","index":4,"who":2,"at":128,"does":"fall"}
    {"op":"acting","index":5,"who":2,"at":158,"does":"rise"}

Here 2 and 3 are characters, 4 is a basket and 5 a table, all of them plain placements. You say what happens, not how. They
walk up to each other, face each other and wait until the other one is there, and what is due waits until the hands are
free. Only `say` and `fall` come at once. Of rows that waited, the one with the smaller `at` begins first, and the smaller
index if they are the same. Leave time between the rows, or give `long`, the tenths of a second that a deed takes. `go`
and `fall` take as long as they take. A `hold` at 0 in phase 0 is in the hand from the first moment, also of somebody whom
a rule shows later.

- `hold` picks `thing` up with `hand` `right`, `left` or `both`, also from the floor. `give` hands it `to` somebody and
  goes after them if they walk away. `put` lays it on top of `to`, or on the floor without one. Whoever is to put down
  what they do not have yet waits for it.
- `say` shows text 6 to 31 and plays `sound`, a file of `project_sound`, or one of the two. The mouth follows the words as
  the player reads them, translated ones too. While `to` stands still, the two look at each other. The words stay for 3.5
  seconds. `long` is how long the mouth moves, 30 without it: give it the length of a recording.
- `look` turns to somebody for a while, `go` walks up to them.
- `fall` drops what the hands hold and stays down until `rise`. Nobody has to have a clip for it: a model without one sits
  down and rolls onto its back, and `rise` starts from however the clip for `die` lies there.

A new phase starts the next part of the scene, by a switch, a zone, a choice or the clock, like everything else that rules
do. Rows of the old phase that did not begin are left out, and nobody waits on for a thing or for the player. Replays, saves
and both players have the same scene at the same tick.

**Limits.** Somebody who gets no nearer for 20 seconds, because a wall is in the way, the other one runs or stands more
than an arm higher, gives up and goes on with the next row. The player and whoever waits for a thing have the whole phase.
After a deed, people on a `patrol`, `scroll` or `orbit` walk back to it. Bodies of the `bodies` system can only speak.

**Any model.** A character from `project_character`, a VRM or a GLB from elsewhere acts without being prepared. Hands
close around the real size of the thing, big and small people meet halfway, and the taller one bends. `opened.body` in the
report of an import and `animation.body` of `project_animation` say what was found: `legs`, `arms`, `hands`,
`finger_joints`, `head` and `speaks_with`. With two hands it grasps. Without fingers the hand rests against the thing. Four
legs carry with the mouth. For any other shape the thing goes along in front of it. `speaks_with` is a joint named `mouth`
that holds nothing but closed lips, up to 2 % of the height, which open by its size. Else it is one named `jaw`, or a `mouth` whose
skin hangs below it, which turn. Or else it is the nodding head. `"body":null` has no legs that the players know, so it moves as a whole.
Robots of stiff parts that hang on bones have a body like skin does. `opened.one_clip` means that the only clip plays
while they stand: if it shows a walk, set `clips.move` to it and `own_motion` to `idle` with `project_animation`.

**Look closely.** `project_replay` with `"close_up":{"id":2,"part":"face"}` takes its moments from close by, on both players.
`part` is `body`, `face`, `hands` or `feet` and follows them, also to the ground. `turn` goes round from the front, `lift` up,
both in degrees, and `distance_cm` is how far away. The game does not notice: digests stay the same.

Who acts is an ally, an enemy, plain scenery or the player, who can `hold`, `give`, `put` and `say` but is never moved: it
happens when they are near enough. What they carry is plain scenery, a pickup, a key or a power that stands still and is no
loose body. Limits: 128 rows. One thing at a time in a pair of hands. They walk straight at their goal and around what is
small, but find no way through a building. Give the clip `idle` a pose that stands: somebody whose only clip is a walk
walks on the spot until `project_animation` gives that clip to `move`. Things that hang on somebody, such as a second pair
of arms, go through the floor when they lie down.

## effects

Up to 16 particle effects of your own. A rule starts one with `particle_burst` and `effect_1` to `effect_16`, on any event.
With the events `blocked`, `struck` and `missed` a shield, a hit and a miss each look different:

    {"op":"effects","index":0,"effect":1,"material":"glow","colour":"#59c8ff","count":18,"life":45,"speed":60,"trail":2}
    {"op":"effects","index":1,"effect":2,"material":"spark","colour":"#ffb040","later":"#ff3010","count":16,"spread":50}
    {"op":"effects","index":2,"effect":3,"material":"smoke","colour":"#8a7a68","count":10,"life":80,"speed":12,"gravity":-5}

* `material` is spark, smoke, drop, ring, glow or shard. `colour` turns into `later` over the life, and `bright` is percent.
* `count`, `life` in hundredths of a second, `speed`, `spread` in degrees (0 a beam, 180 all round), `lift`, `gravity` and `drag` say how it flies.
* `size` in cm times the curve `grow_a` to `grow_d`, and opacity by the curve `fade_a` to `fade_d`. Both are percent at the
  start, at a third, at two thirds and at the end, with a smooth line between them.
* `trail` adds up to 5 smaller and fainter copies behind each particle, `gap` ticks apart.
* `seed` 0 looks different each time. Another number looks the same each time.

All effects share 96 particles, trails included, and 12 layers. A new effect always appears. The oldest ones end early to make
room, and `inspect` counts what they lost: `effects` has `added`, `particles`, `dropped`, `asked_in_all`, `dropped_in_all`
and `cleared`, and says for each active one which rule started it, at which blow, where and with which seed. A restart, a
loaded save or another level takes everything out of the air and gives the number as `cleared`. Reduced motion shows one still
mark for each. Effects are only drawn: no part of the state, a save or a digest.

## For work on the engine itself

A scene that uses no system keeps the exact bytes of its file, payload, state, save and digest. That is a rule for every
system and has a test (`a scene without systems keeps its payload, dump and size`).

### The parts of a system

| Where | What |
|---|---|
| `play/systems.blood` | Its number, name, key (`""` one row, `"id"` one row per placement, `"index"` a list) and fields with range, default, unit and note. Scene files, payloads, `bin/play schema`, MCP operations, project_inspect, copies, removal, merge and history all follow from this one table. |
| `play/NAME.blood` | The rules: a `@repr(C)` struct of plain numbers, `start_NAME`, the step, `visit_NAME` for dump and load, and `sound_NAME`, which refuses a save that the game could not have made. |
| `play/parts.blood` | One line each in `Parts`, `visit_parts`, `parts_size`, `start_parts` and `sound_parts`. |
| `play/api.blood` | The call in the tick. |
| `play/check.blood` | What does not fit together, as an issue with a code, the placement and what to do about it. |
| `play/observation_diff.blood` | Names for its fields, so that project_replay with inspect can say what differs. |
| `play/extras.blood` | Rows to draw for what is not one of the 128 objects, or lies on its side. |
| `play/NAME_tests.blood` | At least: old bytes stay, a payload survives and damage is refused, a save at any tick goes on exactly, damaged saves are refused, and the limits hold. |

In a scene file the tables follow the lights:

    @streaming 1
    48 0

`@name rows`, then the rows with every field in the order of the table. Names come in the order of their numbers.

### Rules for all of them

- A tick is a function of the state and the controls. No clock, no random numbers but those of the state, no `f32`, no
  order that depends on a hash map. Desktop and browser must agree in every bit, and the same save must work in both.
- Bounded: fixed tables and a stated most. A full table refuses the new thing or lets the least important one go. It never traps.
- A tick may be taken back when a square is missing. So everything a system remembers lies in its part of the state.
- Host code draws and never decides.
- A system costs nothing in a game without it, and a game says so with `play.uses`.

## ground

Your own pictures on the ground, one row for each layer: `grass` is the ground itself, in every game. `woods` and `path`
follow the map of a large world, and `steep` its hills. Put a square picture that repeats (PNG, JPG or WebP), or a ZIP with
the colour, normal and roughness of one material, into `imports/` and bring it in with
`project_add_asset asset=project_file file=Moss.zip how={"use":"ground"}`. The answer names its slot:

    {"op":"ground","layer":"grass","slot":6,"size":250}
    {"op":"ground","layer":"path","slot":7,"size":300,"strength":80,"tint":"#d8c8b0"}

`size` is the width of one picture in cm, `strength` percent against the usual ground, and `tint` multiplies the colour.
`vary` hides that the picture repeats. Turn it off for tiles and planks. A row can be changed field by field, and
`"remove":true` takes the layer away. Any model with a picture of its colour will do in place of an imported one.

Edges of paths, puddles, shadows and blades of grass stay those of the engine, and blades take the colour of the picture.
A model that lies on the ground as a floor of its own hides it. Low quality shows only the colours. This is only drawn: no
part of the state, a save or a digest.
