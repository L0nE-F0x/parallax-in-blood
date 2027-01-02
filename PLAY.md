# Parallax Play · shared gameplay framework

One data-driven game runtime, written once in Blood. The desktop player links it natively. The browser player runs the same source compiled to WebAssembly. Studio and MCP edit the same components. A game made this way needs no project source code, so an agent can create one from an empty library without a compiler or an operator.

This file is the contract between the runtime, the scene format, Studio, the MCP server and both players. Change it first, then the code.

## 1. Units and determinism

* World is Y-up, +X right, −Z north. Yaw 0 faces +Z. Placements keep whole metres, height in metres and yaw in whole degrees.
* Component and setting integers use **tenths** (0.1 m, 0.1 m/s, 0.1 s) unless marked *ticks* (1/120 s), *percent*, *degrees* or *count*.
* The simulation runs at a fixed 120 Hz. State is one flat `@repr(C)` struct of `u32`, `i32` and `f64`. It holds no pointers and is little-endian on every target, so its bytes are the save format.
* Only `+ − × ÷ sqrt`, comparison and integer operations may affect state. Use the package's own `sin_cos` and `atan2` (polynomials). Never call `std.f64` transcendental functions in the runtime. No fused multiply-add.
* Same payload, seed and controls must give the same `digest` at every tick natively (debug, release) and in WebAssembly.
* Controls are quantised before the runtime sees them: `x` and `z` are integers −100..100, `buttons` is a bit set: 1 dash, 2 action, 4 jump, bits 3 to 7 the offer that is taken, and from bit 8 on where the player looks.

### Controls and camera, the same in both players

* The runtime and recorded plans use world axes. The runtime limits the `(x, z)` vector to length 100, so diagonals are not faster.
* The host limits the stick to length 1, turns it by the camera, then rounds. With camera yaw `a`: `x = right·cos a + back·sin a`, `z = −right·sin a + back·cos a`. Turn it only for `control` 0. Slide and runner use the stick as it is.
* `play.stick_axes(right,back,yaw)` takes the combined live axes after device dead zones, and yaw in radians. It returns the two rounded integers for one game tick. `play.stick_percent(x,z)` prepares **world-aligned** percentages that survive the same conversion at zero yaw. Use it only when preparing a new control sequence for a live input test.
* Camera: `eye = focus + (sin a · distance, height, cos a · distance)`. At yaw 0 it sits on +Z and looks toward −Z. `fixed` focuses on `(bound_cx, bound_cz)`. `follow` focuses on the player. `side` follows the player's X and height and keeps Z at `bound_cz`. These two look 0.3 of the player's height above the feet, and the eye rises with them.
* `third_person` stands behind the player and looks over the shoulder, and the player turns it: mouse, right stick, or a drag on the right half of a phone. It needs `control` 0, or `check` says `camera_control`. A run starts behind the player as the scene turned them, and looks down as `camera_height` and `camera_distance` say. The distance between the two stays. `camera_yaw` is only for cameras that do not turn. Walls, doors, platforms and the ground hold it back instead of standing in the picture. Crates, creatures and thin things do not, they open softly as below. `play/camera.blood` has all of it, for both players: speed, limits, walls and the angle that turns the stick, which is the yaw `a` above.
* The look direction travels in `buttons`: bit 8 says that one is given, bits 9..20 are the turn (0..4095, like the yaw of a placement, 0 is +Z) and bits 21..31 the tilt (−1024..1023, up is positive), both in 4096ths of a full turn. Bits 3..7 are an offer, see section 4. For every camera but `first_person` the rules ignore it, because the host already turned the stick, by this same rounded angle. State and digest do not hold it, so it changes no old recording or save. A step of a plan has it as `turn` and `tilt`.
* `first_person` looks out of the eyes, 0.88 of the player's height above the feet, and turns the same way. It starts level, along the turn of the placed player, and needs `control` 0. The player is not drawn after the title. `camera_fov` is the vertical field of view, 65 to 75 suits it. `camera_yaw`, `camera_height`, `camera_distance` and `camera_lag` do nothing here. A dot in the middle of the picture shows where attacks go.
* In first person the rules use the look. A shot leaves the eyes and flies through the middle of the picture, also up and down, until something, the ground or `shot_range` stops it. A melee swing goes where the player looks. Nothing aims by itself. Input without a look, such as an old plan, attacks as with every other camera. The test player looks at what it fights and writes `turn` and `tilt` into its plan.
* Setting 44 `held` is the ID of a placement whose model is held in view in first person, 0 for none. Give it a component with the `template` flag, so it is not in the level as well, and set its size with `scale`. Its yaw is how it lies in the hand, 0 points ahead. A shot pushes it back and a melee attack swings it. It is display only.
* The mouse is taken while a game with such a camera is played. Every menu, a lost window and Escape let it go, and the click that takes it again does not attack.
* `camera_lag` is a time constant in hundredths of a second: `focus += (target − focus) · (1 − exp(−dt · 100 / lag))`. 0 is rigid. It is display only and never touches State.
* Light: `play/look.blood` turns the settings and the scene's light row into numbers, and `shaders/look.glsl` turns those into colours, for both players. `make play-look` copies the shader text to `browser/play/light.js`. Change a colour, a curve or a constant only there. `tools/test_look.py` compares the pictures.
* To soften the sun, send `{"op":"light","cover":7}` in `project_patch` at the inspected revision. Cloud cover runs from 0 (clear) to 10 (overcast). It lowers direct light and shadow contrast. At high quality, values 4–10 also soften cast edges away from contact. Compare the same tick with `project_replay` and restore the patch snapshot with `project_revert`. In Studio while editing, use **Fewer clouds** (`-`) or **More clouds** (`=`), then Play. These edits support Undo and Save.
* Directional shadows in Play share a texel-relative bias. The high tier uses four filtered depth samples in clear weather and nine under heavier cloud. At partial edges the shader compares again 25 cm toward the sun and adds a centre sample to sharpen contact. Desktop `--quality balanced` and `--quality low` and the corresponding browser tiers always use just four. Changing quality leaves the simulation untouched. After changing the cast section of `shaders/look.glsl`, run both `make play-look` and `node browser/regions/embed.mjs`.
* A tree or another thing with leaves goes away as a whole. When scenery covers the player or a quarter of the screen, all of it dithers out in 0.2 seconds, keeps its shadow and comes back in half a second. That needs nothing in the project and works the same for things of a large world. A solid as wide as its picture, such as a house, keeps the round window. `third_person` also stops at solids of the large world. Something clearly taller than wide with only a box around it does not stop the camera: give a tower or a pillar solid parts if it should. Nothing of this reaches State, so digests stay.
* A clear view: scenery, walls, doors, platforms, crates, goals, checkpoints, switches and spawners open softly where they stand between the camera and the player. Enemies, allies, hazards, turrets, shots and things to collect never do, and neither do the ground, anything as low as the player's feet, or any shadow. It is drawing only.
* Keys: Space jumps if the game has a jump, otherwise dashes if it has a dash, otherwise acts. Shift dashes. E, J or the left mouse button acts. B opens the bag, when it has offers. Gamepad: A as Space, X acts, B dashes, Y opens the bag, Start pauses. Escape or P pauses, R restarts, M mutes.

### Reactive water on the grid

Safe water (ground style 4, ground_hurts off) on the flat play grid receives a wake as the player moves along its surface. Blood samples actual displacement at 120 Hz and retains up to 72 ticks of path. Dashing widens the ridges. An actual hit can leave a short arc at contact. An overlap without a hit does not trigger the arc. These cues affect light and color only. They confer no drag, buoyancy, damage or collision.

The wake is a local display effect outside State, saves and digests. Loading, restarting, changing levels or teleporting clears the path. Play resumes with undisturbed water. The browser can run an older module without the optional wake exports. That case, the stationary editor and terrain remain on the original surface. The extra stage data is 16 rows of four finite floats. Row 0 bounds the visible patch in world XZ metres, rows 1–13 hold the newest to oldest samples (X, Z, width, strength), and 14–15 describe the contact. A zero block is inactive.

Control foam strength and impact response separately on the **Game → World → Water** sheet. The natural response uses the player's collision radius and keeps small bodies subtler. An explicit 100% selects full strength even for a small body. Wake strength changes foam and water detail, while impact spray controls the burst and its contact arc. Width still follows the hull. The controls are hidden for terrain, harmful water and other surfaces. Stored settings survive surface changes.

Select **Simulate ripples** or type **Ripples** in Wake strength for a moving patch of shallow waves. Move, turn, dash and stop to see the crests settle. Impact spray adds a short impulse on a real hit. Use **Reset wake to Natural** to return to the path effect. Both fields store 0 for Natural (the original reserved value), −1 for Off and 1 to 200 for an explicit percentage. Wake strength alone accepts −2 for Ripples. MCP and Studio take **0 percent as Off** and offer the modes by name. Restore Natural before opening an edited project in an older kit that lacks this mode. The game digest excludes the local visual history, but newly exported payloads have their own save identity.

Blood hosts call `play.water_tick(mut path,state,reset,wake,spray)` only on safe grid water. In Ripples mode a 10 × 10 field follows the hull on a 0.75 m world grid. Overlap stays in place when the window moves. New cells start at rest. The 120 Hz damped wave equation uses a reference depth of 1.5 m with a moving pressure dip, a raised rim and absorbing edges. Height is limited to ±0.125 m and vertical speed to ±2 m/s. `play.ripple_sample(path,x,z)` bilinearly samples `height` and `vertical_speed` inside the active patch in world XZ metres. The field sleeps after three seconds without a disturbance and clears on loss of contact, discontinuity or reset. The field changes shading only. It does not conserve volume or simulate floating bodies. Use the closed Basin API for those quantities.

When float 63 is 1, floats 4–53 replace the path samples with 100 heights ordered along X then Z. Each exact integer packs two millimetre readings offset by 127, low byte first. Floats 54 and 55 are the minimum X and Z of the grid. The shader interpolates the heights and slopes with a cubic curve. The contact data at 56–61 is unchanged. The full display history fits the existing 8192-byte browser limit.

### Sampling a burst

`play.burst_rows(spec,age,mut rows)` samples a `play.Burst` using a seed and a 120 Hz tick age. For example, `let spec=play.Burst { seed:15,count:18,nx:0.0,nz:1.0 }` emits along positive Z. Give the function a 256-element f32 array. Read only the returned count of eight-float rows. Each row holds world X/Y/Z in metres, radius in metres, opacity, a seeded colour variation, 0 in flight or 1 on landing, and the index within this burst. Output capacity and all parameters are checked before writing.

Up to 32 particles live for at most 240 ticks. XZ direction must be nonzero. Set spread and an optional hollow half-angle in radians, offset in metres, speed and lift in m/s, gravity in m/s² and planar drag in inverse seconds. Landing is analytic against the horizontal plane through the source. A landing stays there for up to six ticks. The sampler allocates no pool and consumes no simulation randomness. It does not test scenery, terrain or other particles.

The water effect uses one fan with two open sides. The first directed hit in a tick starts a 36-tick response. A subsequent hit replaces the previous burst. Rules without a physical source, idle overlap, immunity and clock expiry produce no spray. Airborne and platform movement do not extend the wake. Seeking from a save starts with clear water. The optional Wasm `px_spray` reads the same history as `px_wake`. Older modules simply omit droplets. Browser reduced motion halves the displayed particle count and softens the flash.

## 2. Components

At most one component per placement, keyed by stable placement ID. Column order is fixed. JSON names are the MCP names.

| # | Field | Range | Default | Meaning |
| - | --- | --- | --- | --- |
| 0 | `id` | 1..2147483646 | – | Placement ID |
| 1 | `role` | table below | – | What it does |
| 2 | `motion` | table below | 0 | How it moves |
| 3 | `link` | 0 or a placement ID | 0 | Door a key/switch opens, template a spawner/turret emits, zone target |
| 4 | `radius` | 0..500 | 0 | Contact radius in tenths. 0 derives from model extents |
| 5 | `speed` | 0..500 | 0 | Tenths m/s. 0 uses the motion default |
| 6 | `range` | 0..5000 | 0 | Patrol length, sight distance, orbit radius, turret range |
| 7 | `angle` | 0..359 | 0 | Degrees. Patrol or fire direction, orbit phase |
| 8 | `period` | 0..6000 | 0 | Tenths s. Fire/spawn interval, hazard on-off cycle, respawn delay |
| 9 | `value` | −9999..9999 | 0 | Points, damage, power type (a heal gives 1), spawn count |
| 10 | `health` | 0..999 | 0 | Hits to defeat (enemy, turret, spawner, breakable wall). 0 = indestructible for walls, 1 for enemies |
| 11 | `flags` | bit set | 0 | 1 solid, 2 starts inactive, 4 respawns after `period`, 8 optional (not needed for a win), 16 template (never shown, copied by spawners/shots), 32 contact does not consume/hurt twice until left, 64 important (of a template: a large world forgets the changes of its copies last) |
| 12 | `scale` | 10..1000 | 100 | Percent. Visual and contact size on top of placement height |
| 13 | `lift` | 0..500 | 0 | Tenths m above the ground |
| 14 | `tint` | −1 or 0..16777215 | −1 | 0xRRGGBB multiplied with the model colour |

Roles: 0 `scenery`, 1 `player` (exactly one), 2 `pickup`, 3 `goal`, 4 `hazard`, 5 `enemy`, 6 `wall`, 7 `door`, 8 `key`, 9 `switch`, 10 `checkpoint`, 11 `spawner`, 12 `turret`, 13 `power` (value 1 heal, 2 shield, 3 haste, 4 magnet, 5 rapid fire), 14 `crate` (pushable), 15 `zone` (invisible trigger), 16 `shot` (projectile template), 17 `platform` (solid you can stand on), 18 `ally` (escort: follows the player when touched, stops about one body width away, steps aside for a player who walks into it, counts as collected at the goal).

Motions: 0 `still`, 1 `patrol` (there and back over `range` along `angle`), 2 `orbit` (around the placement at `range`), 3 `chase` (when the player is within `range`, otherwise returns home), 4 `flee`, 5 `wander` (seeded, inside `range` of home), 6 `spin`, 7 `bob`, 8 `fall` (drops from `lift` to the ground in `period`), 9 `scroll` (moves along `angle`, wraps after `range`), 10 `track` (turns to face the player), 11 `follow` (paths toward the player around solids).

Roles beyond scenery that need a target must name it: `key`, `switch` → `door` (link), `spawner`, `turret` → template (link to a component with flag 16). A turret fires, and a spawner with a `range` works, while the player is within `range`. With patrol, orbit, wander, bob or scroll that number is the size of the path instead: then a turret sees 15 m and a spawner always works. A `door` opens when every key and switch linked to it has fired.

In numbers, at 120 ticks a second:

* Angle 0 points along +Z and 90 along +X. A still turret fires along `angle`, or along the placement's yaw when `angle` is 0.
* `speed` 0 means: patrol 2 m/s, orbit, chase, follow and scroll 3, flee 3.5, wander 1.5, spin 90 degrees/s, track 180. `range` 0 means: patrol 4 m, orbit 2, chase 10, flee 5, wander 4, bob 0.2, scroll 20, follow 20, a turret's sight 15.
* A turret fires every 1.5 s and a spawner spawns every 3 s unless `period` says otherwise. A spawner with `value` 0 never ends and keeps at most 8 copies alive. With a `value` it makes that many, at most 12 alive at once.
* A `hazard` with a `period` is out in the first half of it and hurts only while more than half out. `angle` shifts the cycle: 180 is the other half. Without a `period` it always hurts.
* `fall` takes 1.5 s, faster and faster. A fallen hazard hurts until just after it lands and then lies there harmless. With `respawns` a hazard falls again 0.2 s after landing, anything else after 1.25 s. A spawned copy disappears then.
* With `respawns`, what was collected or defeated comes back after `period`, or 5 s. A switch with `respawns` comes up `period` after the player or crate has left, and closes its door. Without it a switch stays down.
* A `zone` with a `link` opens that door or shows that placement each time the player enters.
* Flag 32 (`once`): contact counts again only after the player has left, and a pickup stays where it is.
* A dash passes through enemies and shots unhurt, not through hazards. A jump or dash pressed up to 14 ticks early still happens, and a jump up to 12 ticks after leaving an edge.
* Shield lasts 12 s or one hit, haste 8 s, magnet 10 s (pulls pickups from 5 m), rapid fire 8 s at half the pause.
* `combo` is the time in ticks to score again. Each time multiplies the points by one more, up to 9. Lost points are never multiplied.

## 3. Game settings

48 integers in this order. JSON names are shown. Unlisted columns are reserved and must be 0.

0 `control` (0 walk, 1 slide on X, 2 runner: constant −Z) · 1 `speed` 55 · 2 `accel` 60 (1..100, 100 instant) · 3 `dash_speed` 180 (0 off) · 4 `dash_ticks` 22 · 5 `dash_cooldown` 150 ticks · 6 `jump` 0 (tenths m apex, 0 off) · 7 `gravity` 250 (tenths m/s²) · 8 `attack` (0 none, 1 dash, 2 shoot, 3 melee, 4 stomp) · 9 `shot` template ID · 10 `shot_speed` 160 · 11 `shot_range` 120 · 12 `shot_cooldown` 30 ticks · 13 `shot_damage` 1 · 14 `health` 3 · 15 `invulnerable` 150 ticks · 16 `lives` 1 · 17 `time_limit` 0 tenths s · 18 `time_wins` 0/1 · 19 `win` bit set (1 collect every required pickup, 2 reach the goal, 4 defeat every required enemy, 8 reach `target_score`; all chosen must hold; the goal stays closed until the others hold) · 20 `target_score` · 21 `bound_x` 200, 22 `bound_z` 200 (tenths half extent, 0 none) · 23 `bound_cx`, 24 `bound_cz` (metres) · 25 `combo` ticks 0 · 26 `camera` (0 fixed, 1 follow, 2 side, 3 third_person, 4 first_person) · 27 `camera_height` 180 · 28 `camera_distance` 120 · 29 `camera_yaw` 0 degrees · 30 `camera_fov` 46 degrees · 31 `camera_lag` 10 · 32 `ground` 0x2b3a4a · 33 `ground_style` (0 plain, 1 tiles, 2 meadow, 3 court, 4 water, 5 none, 6 sand, 7 snow) · 34 `accent` 0x35e0d0 · 35 `sky_top` 0x1a2a55 · 36 `sky_horizon` 0x8fb4d8 · 37 `fog` 20 percent · 38 `music` (0 none, 1 calm, 2 adventure, 3 tense, 4 bright, 5 mystery) · 39 `tempo` 100 · 40 `light` (0 day, 1 dusk, 2 night, 3 indoor) · 41 `ground_hurts` 0/1 · 42 `soundtrack`, see section 15 · 43 `dark` 0..100 percent · 44 `held` ID of the model held in view, 0 none · 45 `wake_strength` · 46 `impact_spray` · 47 reserved.

43 `dark` 0..100 percent (0): takes the light of sun and sky away, in every `light`. Lamps keep theirs, so `light` night with `dark` 100 is a night in which only lamps show the way. 0 changes nothing, so older games look as before.

`ground_hurts` makes touching the bare ground a fall: one health, then back to the checkpoint. Use it for water or lava between platforms. Without it water is safe, for boats. `ground_style` 5 has no ground at all, so a fall there goes down to 8 m below. Whoever starts, returns, reaches a checkpoint or is teleported inside a solid stands on top of it instead.

With the stick at rest, shoot and melee turn to the nearest enemy, turret or spawner with health that is in range and not behind a solid, the lowest ID on a tie. While the stick moves the same rule holds for targets within 60 degrees either side of the walking direction. Without such a target the attack goes where the player faces, and a shot bends toward a target within 20 degrees of that line. Aiming never bends a dash. Control 1 never leaves its Z, whatever pushes, also when a checkpoint stands beside the line. Only a teleport moves the player to another line. Control 2 never aims behind itself, and only aims with the stick at rest.

A `platform` with `lift` above 0 can be jumped through from below and does not block sideways: it only holds what comes down on it. With `lift` 0 it is a block like a wall. A `wall` always blocks from every side. The player steps up edges of 0.35 m without a jump, and a landing that is up to 0.35 m short of an edge still counts.

Ranges, defaults and enumeration names for settings, components, rules and texts live in one place: the tables in `play/schema.blood`. **What moves takes along what stands on it**: the player, crates and stacks of them, and loose things as far as friction holds, on `patrol`, `orbit`, `scroll`, `bob` and `spin`. On a floor that spins they turn as well. A floor with `track` turns nobody. A crate stops at a wall while the floor goes on below it, a wall that moves pushes a crate before it, and a lift does not take one through a ceiling: when there is no way, the wall or lift goes by. A loose thing slides when a floor starts, stops or turns back at once, or asks for more than about 17 m/s² with the usual friction and gravity: 8 m/s on a circle of 4 m is just too much. A loose ball rolls off. A jump does not keep the speed of the floor, so on a floor of 4 m/s a jump of 1.5 m lands almost 3 m further back.

A setting shown above without a number defaults to 0. The parser and checker enforce them, Studio reads the tables directly, and tools in other languages read `bin/play schema`, which prints them as JSON. Never copy a range into another file.

`win` 0 leaves winning to rules. A game needs at least one way to win and one way to lose (hazard, enemy, turret, time limit, fall or rule).

## 4. Rules

Up to 64 rows: `event subject count action object value text`.

Events: 1 `start`, 2 `collected` (subject ID, or 0 for any pickup, key, power or saved ally: fires when `count` is reached; `total` and `all_collected` are about required pickups and allies only), 3 `opened`, 4 `pressed`, 5 `defeated` (ID, or 0 for any enemy, turret or spawner, with count), 6 `entered` (zone/goal/checkpoint), 7 `score` (≥ count), 8 `health` (≤ count: of the subject, an enemy, turret, spawner or wall with health, or of the player with subject 0), 9 `time` (tenths s elapsed ≥ count), 10 `all_collected`, 11 `all_defeated`, 12 `died` (a life lost), 13 `phase` (subject is the number of the phase, count the tenths s since it was set, see below).
Actions: 1 `open`, 2 `close`, 3 `show` (activate), 4 `hide` (deactivate), 5 `say` (text), 6 `score` (add value), 7 `heal`, 8 `damage`, 9 `win`, 10 `lose`, 11 `speed` (set object component speed, 0 stops it), 12 `spawn` (one from a spawner now), 13 `teleport` (player to object), 14 `phase` (set value), 15 `time` (add tenths s to the limit), 16 to 29 `set_…` (a number of the player, see below).
A boss changes its ways at half its health: `{"event": "health", "subject": 30, "count": 10, "action": "phase", "value": 2}`. The rule fires once, also when one hit takes the health past the number or to 0. Copies of a template have a health of their own that no rule can name.
`speed` 0 stops whatever moves by a speed, also a lift with the motion `bob`, and a later rule sends it on. As a component `speed` 0 still means the usual speed. A bobbing lift needs 1.5 × `range` ÷ `speed` seconds from the bottom to the top, so 3.8 s for 5 m at 2 m/s. A lift that is called with a switch and waits at the top:

```json
{"event": "start", "action": "speed", "object": 14, "value": 0}
{"event": "pressed", "subject": 9, "action": "speed", "object": 14, "value": 20}
{"event": "pressed", "subject": 9, "action": "phase", "value": 1}
{"event": "phase", "subject": 1, "count": 38, "action": "speed", "object": 14, "value": 0}
```

Counted events with subject 0 and count 0 repeat up to 8 times a tick, with overflow deferred. A footstep repeats once per qualifying contact. Most other rules fire once. Rules run in row order after movement and contacts, once per tick, and may trigger later rows in the same tick but not earlier ones.

### Blocked, struck and missed

Events 34 `blocked`, 35 `struck` and 36 `missed` tell three blows apart: a shield that stops one, a blow of the player that
takes health, and a shot of the player that ends on a wall, on something that takes no damage or at its range. `subject`
is 0. `count` 0 fires each time, a number fires once at that many. With `particle_burst` and `object` 0 the effect starts
where the blow landed and flies back to where it came from. With an ID it starts at that placement. A sword or a pounce
that touches nothing is no miss.

```json
{"event": "blocked", "action": "particle_burst", "value": "effect_1"}
{"event": "struck", "action": "particle_burst", "value": "effect_2"}
{"event": "missed", "action": "particle_burst", "value": "effect_3"}
```

A game counts them only when a rule listens. Without one its saves and digests stay as they were. `inspect` shows the
counts under `blows`.

In both players a shield puts a blue rim around the player until it breaks or expires. The rim stays out of
first person. A projectile leaves a tapered trace of its path for up to 24 ticks. Its colour follows the shot,
including a colour chosen by the author. A trace near the first-person camera fades so a block cannot tint the
whole view. Hits briefly lighten the struck actor. Reduced motion keeps the shield steady and hides the traces.
On desktop, traces use spare rows after markers, authored effects and impacts. A busy fight can shorten them
without affecting the collision or the event.

### Footsteps

Use event 22, `footstep`, to play an effect, change a counter or trigger
a different action as the player walks. In Studio choose **Footstep** under
**When**, then a **Surface** and a **Foot**. In MCP set `subject` to a
placed platform or zone ID, or use 0 for other ground. Set `count` to 0
for both feet, 1 for left or 2 for right. These fields default to zero.

A bound platform underfoot takes precedence over overlapping areas. The
first matching bound zone in rule order wins next. Otherwise use other
ground. Every rule matching that surface and side runs in order, even if
another rule has changed the world in this tick. A surface with only one
side assigned stays quiet on the other side.

The simulation alternates feet by grounded travel relative to the support.
A step spans 38 percent of player height, clamped to 0.40–1.20 metres.
There is at most one contact per 120 Hz tick. Passive rides, standing,
jumping and dashing earn no steps. This is distance timing, independent
of the selected animation. A save carries progress in micrometres and
the next side. Players without footstep rules leave these words zero.
Remove the new rules before sharing the scene with an older kit.

Use [MCP to bind a sound](tools/MCP.md#make-footsteps-change-with-the-floor).
Replay with `inspect`. A step gives `footstep.side` and the bound
`footstep.surface_id` even when no action matches that side. Inspect
`actions` to find the rule and `events` to see what it played.

### Landing impacts

Event 23, `landing`, uses the same platform, zone and other-ground
selection as footsteps. Bind surfaces separately for each event. The
landing uses the original impact threshold, downward speed above 2 m/s.
It fires even if the player stops against a wall. `count` adds a minimum
downward speed in tenths of a metre per second, from 0 to 400. Studio
shows this value in m/s. For a splash on every landing in zone 5 use
`{"event":"landing","subject":5,"action":"play","value":2,"object":1}`.
A trigger with count 85 needs at least 8.5 m/s. The existing land cue
remains audible unless muted. The replay field `landing` lists
`speed_tenths` and `surface_id`. As with footsteps, the player must be
alive and supported after contacts. Older kits cannot load the new rules.

### Stock and trades

Four shared counters A through D hold 0 to 9,999 units apiece. The slot is the identity. Use text indices 37 through 40 for short display names (up to ten printable characters). Keeping a slot name consistent between levels is up to the author.

| Rule | What happens |
| --- | --- |
| Action 35–38, `add_a` through `add_d` | Add the signed value, clamped to the slot bounds. To require payment use a spend event. |
| Event 14–17, `has_a` through `has_d` | Run once when at least `count` units are available. Keep the goods. |
| Event 18–21, `spend_a` through `spend_d` | Under the same condition, take `count` units and run the action in the same rule. |

The count is 1 through 9,999. Subject 0 checks anywhere while the player is alive. Any other subject must be a zone ID, tested against that tick's contact pass. A player can arrive short and wait in the zone for supplies. Each successful rule fires once per level in authored order. A row later in the same tick sees all earlier credits and payments. A full destination can discard excess goods, so leave room for the reward. The new item actions and conditions default to one when chosen in Studio or MCP. A [trade preview](tools/MCP.md#give-the-player-stock-to-spend) exercises these rules.

An inspection reports `inventory` in A–D order for a level with trades or carried stock. Look in `changes.item_a` through `changes.item_d` for the net change during one tick. The Wasm query `px_inventory` takes a state and a zero-based slot, or 4 for the visible slot mask. Bits 0 to 3 indicate nonempty slots or slots used in rules. The state uses four previously reserved words. Older saves have zero there.

### Offers and choices

An offer is one rule that the player chooses on a screen. Its event says what pays, its action what the player gets, and its text what it is called.

| Event | Offer |
| --- | --- |
| 24–27, `buy_a` through `buy_d` | Costs `count` of that good, 1 to 9,999, as often as the player can pay |
| 28–31, `buy_once_a` through `buy_once_d` | The same, sold once per level |
| 32 `choose`, 33 `choose_once` | Free. `count` stays 0. For a way to go, a gift or a use of something carried |

Set `subject` to a zone ID to show a prompt there, or use 0 for the bag anywhere. A zone containing only free choices is titled **Choose** and shows no prices or purse. A paid menu defaults to **Shop**. The bag defaults to **Bag**. Texts 41 and 42 override the zone and bag titles for this level. Give each offer a message in slots 6 to 31. A colon followed by a space separates the name from the optional detail, as in `Potion: heals one heart`. The first 31 offers in rule order have numbers 1 to 31. A level can have at most 31 offers.

The action key opens the nearby screen. B on the keyboard or Y on a gamepad opens the bag. Navigate with arrows or the pad, choose with Enter, E or A, close with Escape or the back button. Use **A+** to enlarge the list and **A-** to shrink it. The language button shows the language you can switch to. P or Start pauses. Resume returns to the same choice. Changing the display keeps the same game state. These settings belong to this running player.

Unavailable choices stay readable. They show missing goods, an earlier selection, or an effect that cannot apply now. The player pays nothing if, for example, the clock is off, a cure would do nothing, the item would exceed the inventory limit, the spawner is full or the player has already left the zone.

One accepted choice takes one tick. The player follows it with a neutral tick while play continues to be held. Bits 3 to 7 of `buttons` carry the requested number. A held number counts only when it changes. Use `"pick":1` in a plan. Check `EVENT_BUY` to observe a completed action in [game code](GAMECODE.md). The event ID is the full rule row plus one.

Payment and action are one step: either both happen or neither. A purchase is event 26 `buy`, whose ID is the index of the rule plus 1. It has a sound of its own, which `project_sound` can replace. Hosts call `play.shop_here(state)` for the zone underfoot, `play.has_bag(state)` and `play.offers(state,place)`, where place 0 is the bag. In WebAssembly these are `px_shop(state)`, `px_bag(state)` and `px_offer(state,place,k,field)`: field 0 is the number of offers, then for offer k 1 number, 2 state (0 ready, 1 too few, 2 taken, 3 no use, 4 out of reach), 3 slot + 1, 4 price, 5 missing, 6 text and 7 once. The State has no new field. Games without offers keep every digest.

### Inventory-aware words

A goal (1) or a message (6–31) can use `[A>=2?Return to the market|Find another lamp]`. Choose A, B, C or D and a decimal threshold from 1 through 9999, with no leading zero. Keep both alternatives nonempty, without padding or additional brackets or bars. The whole line must fit the existing text limit. Malformed choices remain literal. Check reports a `guidance` warning for invalid choices with the comparison prefix.

Both hosts read the player's current count, including after a payment or resuming a save. An already visible message can change when the balance changes. This affects presentation only. A stage transition or a menu may override the label. No message is sent to a script evaluator. Plain text and the save format stay unchanged.

`bin/play inspect PAYLOAD PLAN.json --guidance SCENE.pxs --from 11 --count 2` takes the matching authored scene for words missing from the payload. Inspect `rows[].guidance` for the authored goal and message. The CLI trusts the caller to pair the scene with the payload. MCP supplies the matching staged scene. The optional Wasm export `px_guidance(state,line,length)` accepts up to 80 ASCII bytes, returning zero for literal text or `(start << 8) | end` for a half-open span.

### Remove scenery in play

Action 39 (`remove_scenery`) targets one stable world placement ID in the
object field. It never uses a scene row number. In a file, its value is
`(rz + 32) * 64 + rx + 32`, where rx and rz are square coordinates from
−32 through 31. In MCP supply the pair as `square:[rx,rz]`. Use the
square and placement picker in Studio. A scene without an indexed world,
an absent target, or a square that no longer matches the index fails
validation. Repair the rule on the original level before exporting.

Movement and contacts use the state at the start of the tick. When a rule
fires, the resulting frame omits the placement and its shadow. Later steps
omit its collision shapes. The rule latch keeps this result through eviction,
a reload and a cold restore on the same level. Starting a new run or entering
another level uses that level's own rules. No source square is changed.

`play.removed_scenery` reports unique square and ID pairs in authored order.
Provide 192 u32 words and read only the returned number of three-word rows
(square number, ID, zero-based rule index). Duplicate firings for the same
ID contribute one row. A direct collision query after restoring a save needs
`Land.sync_scenery`. The ordinary simulation updates the filter as it steps.
`project_replay` adds stable `rule_id` values to removal observations and
to the targeted browser visibility report. See [MCP](tools/MCP.md).

### Phases: a game in stages

The phase is one number, 0 at the start. The action `phase` sets it and starts its clock. The event `phase` waits for it: `subject` is the number of the phase or 0 for any, `count` the time since it was set in tenths of a second, 0 for at once.

A boss that opens its shield for 3 s, closes it for 5 s, and so on:

```json
{"event": "pressed", "subject": 9, "action": "phase", "value": 1}
{"event": "phase", "subject": 1, "action": "open", "object": 20}
{"event": "phase", "subject": 1, "count": 30, "action": "phase", "value": 2}
{"event": "phase", "subject": 2, "action": "close", "object": 20}
{"event": "phase", "subject": 2, "count": 50, "action": "phase", "value": 1}
```

* Such a rule fires once each time the phase is set, also to the number it already has. That makes a clock: `phase` 1 with count 50 sets `phase` 1.
* A new phase stops the waiting of the old one. "10 s after the start of phase 1" never fires when phase 2 began after 8 s.
* Rules see a new phase in the next tick. Of two rules that set it in one tick the later row counts.
* `check` reports `no_effect` for a rule that waits for a phase nobody sets. It warns about a phase that is set and that nobody waits for, and about a phase number in `count`.

### Abilities and upgrades: `set_…`

These actions give the player a new number while the game runs. The name is `set_` and the name of the setting, `value` is the new number and not a change, and the limits are those of the setting. `check` reports `range` for any other value. No other setting can change during play.

| Action | Value | | Action | Value |
| --- | --- | --- | --- | --- |
| 16 `set_speed` | 0..500 (0.1 m/s) | | 23 `set_attack` | 0 none, 1 dash, 2 shoot, 3 melee, 4 stomp |
| 17 `set_accel` | 1..100 (100 is instant) | | 24 `set_shot_speed` | 10..500 (0.1 m/s) |
| 18 `set_dash_speed` | 0..500 (0.1 m/s, 0 off) | | 25 `set_shot_range` | 5..5000 (0.1 m) |
| 19 `set_dash_ticks` | 0..240 ticks | | 26 `set_shot_cooldown` | 1..7200 ticks, also for melee |
| 20 `set_dash_cooldown` | 0..7200 ticks | | 27 `set_shot_damage` | 1..999, for every attack |
| 21 `set_jump` | 0..200 (0.1 m, 0 off) | | 28 `set_health` | 1..99, the most hearts |
| 22 `set_gravity` | 10..1000 (0.1 m/s²) | | 29 `set_invulnerable` | 0..7200 ticks |

* Boots that teach a jump of 2.5 m: `{"event": "collected", "subject": 12, "action": "set_jump", "value": 25}` in a game with `jump` 0.
* A stronger weapon after ten enemies: `{"event": "defeated", "count": 10, "action": "set_shot_damage", "value": 3}`.
* More hearts start empty. Add a rule with `heal` to fill them. Fewer hearts cut the health at once.
* `set_attack` 2 needs the setting `shot`, which names the template. The reach of melee follows from the size of the player and cannot be set.
* The number holds until another rule sets it, also after a lost life, and goes along into the next level (section 14). `check` warns with `no_effect` when the number is of no use in the scene, for example `set_shot_range` for a player who never shoots.
* What the player can do may differ from the settings of the scene. For buttons, help, the number of hearts and the dash cooldown a host reads `play.setting(state, index)`, in WebAssembly `px_setting(state, index)`, with the index of section 3 (0..25).

### Lamps: objects that shine

Any object can carry one light: a street lamp, a fire, a window, a glowing shot. It moves, turns and hides with the object, and a copy from a spawner or turret shines like its template. It is only for the eye. The payload, the rules, saves and digests know nothing of it.

| # | Field | Range | Default | Meaning |
| - | --- | --- | --- | --- |
| 0 | `id` | 1..2147483646 | – | Placement ID |
| 1 | `colour` | 0..16777215 | 0xffd08a | 0xRRGGBB |
| 2 | `reach` | 1..500 | 60 | Tenths m. The light ends there |
| 3 | `strength` | 0..1000 | 100 | Percent of a street lamp. 0 is dark |
| 4 | `height` | 0..1000 | 80 | Where it shines from, in percent of the object's height |
| 5, 6 | `side`, `front` | −1000..1000 | 0 | The same to its right and to its front |
| 7 | `flicker` | 0..100 | 0 | Percent. 40 is a fire |
| 8 | `cone` | 0..170 | 0 | Degrees across a beam. 0 shines all round |
| 9 | `tilt` | −90..90 | 90 | Where a beam points: 90 down, 0 ahead, −90 up |
| 10 | `turn` | 0..359 | 0 | Degrees that a beam turns away from the front |

* 16 shine in one picture, the ones that matter most where the camera looks: near, bright and wide. A light fades out before another takes its place, by position alone, so nothing jumps and a replay gives the same pictures. The small lights that the players give to shots, an open goal and things to collect at night come on top.
* A lamp belongs to a thing in the scene, at most 128. Things in the squares of a large world have none, so what shines stays in the scene when it grows.
* In the cinematic look the lamps that matter most throw shadows of the things in the scene: up to four on high, two on balanced, on the desktop and in the browser. What holds a lamp inside itself, such as a lantern, throws none, and neither does scenery of a large world. In the classic look and on low, lamps shine through walls. So they do on phones with WebGL 2. There, on a single grid level, use [shadow_lamp](tools/MCP.md) with one placement ID to shadow a cone on opaque surfaces. A short `reach` can keep other lights inside a room.
* In high quality on a grid, fog above 20% reveals the beam of a directional lamp. At `fog: 20` or less, at lower quality, or with `cone: 0`, the lamp still lights surfaces. The shaft ends at the first surface seen by the camera and follows the lamp's reach, cone and colour. A wall in front of the camera can hide the shaft. The atmospheric beam itself is an approximation and can pass through an intervening wall.
* Try `[{"op":"game","fog":85},{"op":"lamp","id":2,"colour":"#49bbff","reach":114,"strength":180,"height":94,"cone":34,"tilt":33,"turn":55}]` in `project_patch` on a night scene. Substitute a tall post's ID. Use `project_replay` at the same tick to compare, then `project_revert` with the patch snapshot to undo.
* At night the player glows a little. A lamp of its own replaces that, also one with `strength` 0.
* An imported prop with point or spot lights (KHR_lights_punctual, as Blender writes them) brings its brightest one. Each new object with this model gets it as a lamp over MCP.
* For hosts: `play.shine` in `play/lamps.blood` picks the lights and works out flicker and beams. The desktop hands them to `px_play_lights`, the page calls `px_shine`, and `shaders/look.glsl` draws them.

### Light that follows the story

Lighting uses actions 41–48. Earlier rows keep their numbers. Action 34 emits particles, 35–38 change inventory, 39 removes scenery and 40 restores it. Leave `object` at zero. Studio displays fade durations in seconds.

These actions move the whole picture to another look. `value` is how long that takes, in tenths of a second, 0..9999, and 0 is at once.

| Action | Look | `light` | `sky_top` | `sky_horizon` | `fog` |
| --- | --- | --- | --- | --- | --- |
| 41 `light_start` | the scene's own, as set in the game settings | own | own | own | own |
| 42 `light_dawn` | first sun, pink and gold | dusk | 0x4a5a8f | 0xf4b183 | 30 |
| 43 `light_day` | clear day | day | 0x2f6fc4 | 0xbfdcf0 | 15 |
| 44 `light_dusk` | low red sun | dusk | 0x2c2a5a | 0xe8743b | 25 |
| 45 `light_night` | moon and stars | night | 0x0b1230 | 0x24365f | 20 |
| 46 `light_storm` | grey and flat, far things fade | indoor | 0x3a424d | 0x6d7883 | 55 |
| 47 `light_danger` | dark red with embers | its own red light | 0x2a0508 | 0x8f1f18 | 40 |
| 48 `flash` | one flash of lightning over the present look, `value` must be zero | | | | |

* The sun rises at the end of a night watch: `{"event": "time", "count": 2000, "action": "light_dawn", "value": 400}`, then `{"event": "time", "count": 2400, "action": "light_day", "value": 200}`.
* Nightfall over 30 s: `{"event": "time", "count": 600, "action": "light_night", "value": 300}`.
* A boss gets angry: `{"event": "phase", "subject": 2, "action": "light_danger", "value": 10}`, and after the fight `{"event": "defeated", "subject": 30, "action": "light_start", "value": 30}`.
* Thunder every 7 s: `phase` 1 with count 70 does `flash`, and a second rule with the same event and count sets `phase` 1 again.
* A look replaces four settings that exist already. Only the red light of `light_danger` has no setting of its own: it keeps the picture red over ground of any colour, with the player's lantern and pickups lit as at night. A host makes the picture values of two looks as it does today, and blends every one of them by the share that `play` gives.
* Saves keep the previous and target looks, start tick, duration and tick of the last accepted flash. The five spare words stay zero in older games. Loading during a storm keeps the cooldown without repeating earlier flashes or thunder.
* A change in the middle of another one starts from the look that was being reached. A host softens that step over 0.3 s, as it does with the camera.
* `flash` starts at most once per 120 ticks. Sound cue 25 (`thunder`) follows 24 ticks later. This uses no gameplay event slots. With reduced motion (the system setting in the browser, `PARALLAX_REDUCED_MOTION=1` or `--safe-fx` on the desktop) a flash is a soft brightening of about half a second, never a hard one. `project_replay` shows that view with `"reduced_motion": true`. Replay frames show `story_light` with preset numbers `from` and `to`, fade `share` and `flash` strength in thousandths. The headless inspection also shows `calm_flash` and the `thunder` cue.
* A lost life keeps the light. Each level starts with its own.
* For hosts: `play.light(state)` gives the look before, the look now and the share from 0 to 1000. `play.LIGHT_PRESETS` in `play/story.blood` is the table above, with -1 for the scene's own look. WebAssembly has `px_light(state, which)` and `px_mood(mood, field)`. Both players use `play.light_tick` after stepping and `play.story_frame` before drawing. Weather still controls rain, cloud cover and darkness. Restore the starting look to give the weather cue control of the sky and fog again.

## 5. Text

Host-only. Printable ASCII, spaces stored as `~` (so `~` itself is not allowed). Index 0 title (≤ 40), 1 goal (≤ 60), 2 hint (≤ 80), 3 win (≤ 80), 4 lose (≤ 80), 5 instructions (≤ 200), 6..31 messages for `say` (≤ 80), 32 `counter` (≤ 40), 33 `goal_open` (≤ 60), 34 `touch_hint` (≤ 80), 35 `damage_tip` and 36 `time_tip` (≤ 56 each), 37–40 the goods A to D (≤ 10 each), 41 `shop` and 42 `bag` (≤ 24 each). Slots 43–46 name Close, Chosen, Sold and Free (≤ 16 each). In 47 put a shortage such as `Need # more`. The first `#` becomes the quantity, or the quantity follows the line if there is no `#`. Slot 48 explains an unavailable effect. Each of 47 and 48 accepts 24 characters. Slot 49 names the language (≤ 16).

Use **Game → Words → Edit translation** in Studio. Slots 50–99 hold a second set with the same limits, in the same order. Each missing translation falls back to its original. Name both languages so the switch can show the destination. Without a name it shows the destination number. On a level with a translation the title and pause screens offer the same switch as a choice list or bag. You can switch before moving, even without any offers. It also applies to authored goals, messages, inventory labels and the words of the menus. Current text and font support is limited to printable ASCII as above.

Slots 100–239 hold the words of the menus, the display in play, the page of the controls and the captions. Word `n` is in slot 100 + 2`n`, its translation right after it (≤ 24, `ask_again` ≤ 80). An empty word is English. A level uses the words of the first level unless it has its own. `#` stands for a number or a name, in turn. The names and the English are in `play/menu_words.blood`. The browser says a few things in its own English, such as Play for `start`, until you write the word. Four sentences about damaged saves and lost graphics are always English. An older kit refuses a scene with these slots.

| Slot, name, English | | |
| --- | --- | --- |
| 100 `start` Start | 102 `continue` Continue | 104 `new_game` New game |
| 106 `start_over` Start over | 108 `quit` Quit | 110 `paused` Paused |
| 112 `resume` Resume | 114 `restart` Restart | 116 `restart_level` Restart level |
| 118 `main_menu` Main menu | 120 `next_level` Next level | 122 `play_again` Play again |
| 124 `level` Level # of # | 126 `time_left` # left | 128 `next` Next: # |
| 130 `sound_on` Sound is on | 132 `sound_off` Sound is off | 134 `music` Music |
| 136 `effects` Effects | 138 `voices` Voices | 140 `ambience` Ambience |
| 142 `score` Score | 144 `elapsed` Elapsed | 146 `time` Time |
| 148 `total` Total | 150 `collected` Collected | 152 `defeated` Defeated |
| 154 `best` Best | 156 `best_time` Best time | 158 `new_best` New best |
| 160 `new_best_time` New best time | 162 `win` win | 164 `wins` wins |
| 166 `controls` Controls | 168 `move` Move | 170 `look` Look around |
| 172 `jump` Jump | 174 `dash` Dash | 176 `attack` Attack |
| 178 `pause` Pause | 180 `sound` Sound | 182 `forward` Forward |
| 184 `back` Backward | 186 `left` Left | 188 `right` Right |
| 190 `press_key` Press a key | 192 `standard_keys` Standard keys | 194 `done` Done |
| 196 `captions` Captions | 198 `on` On | 200 `off` Off |
| 202 `heard_hit` You are hit | 204 `heard_defeat` Enemy beaten | 206 `heard_switch` Switch |
| 208 `heard_shot` Shot | 210 `heard_door` Door opens | 212 `heard_checkpoint` Checkpoint |
| 214 `heard_key` Key taken | 216 `heard_power` Power taken | 218 `heard_spawn` Enemy appears |
| 220 `heard_push` Something is pushed | 222 `heard_thunder` Thunder | 224 `how_to_play` How to play |
| 226 `try_again` Try again | 228 `ask_again` Your run is in level #. Choose once more to start over. | 230 `use` Use |
| 232 `shield` Shield | 234 `haste` Haste | 236 `gate_open` Gate open |
| 238 `gate_closed` Gate closed |  |  |

### Keys, buttons and captions

**Controls** on the title and pause screens of every player shows each action that the game has, with its key and gamepad button. Choose a row and press another key or button. If something else had it, the two change places, so no action is ever left without one. Escape leaves the row as it was. Escape, Enter, Tab, the arrows, P, M, R, F, function and system keys keep their work. In menus the arrows, Enter, A and B always work, whatever they do in play. **Standard keys** puts everything back. On a phone without a gamepad only the captions are there. A key is a place on the keyboard, and the page shows what your layout writes there.

**Captions** write what is heard at the right edge for 300 ticks, three lines at most, with an arrow if it comes from the side: a hit on the player, a defeat, a switch, a shot by somebody else, a door, a checkpoint, a key, a power, an arrival, something heavy that slides, and thunder. A sound file of a rule is named by its file: `Old_bell.wav` is "Old bell". Music is not named. Captions are off until somebody turns them on.

Both belong to the person and hold for every game: `controls.txt` beside the saves on the desktop, `parallax.play.controls` in the browser. They never reach the rules, a save or a recording. A file that is damaged counts as none.

Write the player's current task in text 1. It stays visible during play on desktop and in the browser. The opening hint in text 2 lasts up to 560 ticks (about 4.7 seconds). A message can take priority. For example, use "Gather five sparks, then reach the summit" as the goal and "Steer clear of the red mines" as the hint. Without text 1, the players describe the standard win conditions.

On a moving camera an arrow points toward an off-screen task. `play.guide_target(state)` gives the live instance and original placement IDs of the nearest outstanding collectible, ally, enemy, key or usable exit. Distance uses the horizontal plane, with the smaller instance ID breaking an exact tie. Hidden, optional and already counted objects stay out of the search. An escort needs a goal even before the player can exit. The arrow gives a bearing. It cannot tell whether a route is blocked. A fixed overview and a paused or finished game show no arrow.

A touch screen can use a separate opening hint. In Studio, open Game and select Words, then enter **Touch hint** below **Hint**. In MCP use `{"op":"text","index":34,"value":"Drag to sail. Tap the right button to dash."}`. Empty uses text 2 and saves no extra row. The web player switches back to the keyboard hint on a gameplay key, and to the touch hint after a touch. Rule messages still take priority. Desktop uses text 2. Existing scenes and saves work unchanged. Clear text 34 before opening a newly customized scene in an older kit that only reads indexes 0–33.

**Loss tips** in Game → Words explain what the player can try next. Text 35 replaces “No health left.” after confirmed fatal damage. Text 36 replaces “Time ran out.” after expiry. Leave either blank for its usual reason. A scripted loss uses neither. The authored loss headline (4) and the main retry action stay in place. For example, `{"op":"text","index":35,"value":"Wait for the red engines or take the upper line."}` is a reversible project edit. Changing the text preserves the gameplay payload and saves. Clear any new rows before opening the scene in an older editor.

Two optional fields customize the HUD.

* `counter` is the word beside the number that has to be reached: `Pots` gives "Pots 4/5". A game that counts several things names them with commas, in the order collected, defeated, score: `Gems, Wolves`. A missing or empty name keeps its own word. Empty: "Collected", "Defeated" and "Score", which is "This level" in a game with levels.
* `goal_open` replaces the goal line when the exit opens, even if it starts open. For example, use "Carry the sparks to the red flag". Without this field, a game that requires collecting, defeating enemies or scoring before reaching the exit shows "Now get to the exit" when those requirements are met. A game that only requires reaching the exit keeps the original instruction.

A game without points shows no score, neither during play nor on the last card. `play.has_points(payload)`, in WebAssembly `px_has_points`, decides that for both players: a pickup, key, ally, enemy, turret or breakable wall with a `value` above 0, a `score` rule that adds points, or `win` with `score`. With levels one level with points is enough for all of them.

`check` warns with `no_effect` when the game shows no counter or has no goal to win by. Texts are not part of the payload, so new words keep every digest, save and plan.

## 6. Scene format v6

ASCII, at most 65536 bytes. v1–v5 readers are unchanged (16384 bytes, 8 slots). Write v6 only when the scene has gameplay (any component, rule, reserved rule ID, text or non-default setting) or more than 8 model slots. Otherwise keep writing v4/v5 byte for byte.

```
PARALLAX 6
exposure sun cover next_id r0 m0 … r23 m23
placements components rules texts [lamps [next_rule_id rule_id ...]]
<48 settings>
x z height yaw slot id name group          × placements (always with name/group tokens, "-" for empty)
<15 component columns>                     × components, ascending id
event subject count action object value text   × rules, in order
index token                                × texts, ascending index
<11 lamp columns>                          × lamps, ascending id
@name rows                                 × optional systems in use, each followed by its rows
```

Model slots grow from 8 to 24. Manifest keys are `model`, `second`, `asset2`…`asset23`, contiguous. A manifest with `"play":"game"` on world `grid` runs this framework. `free` stays the default. A project with components always has `"play":"game"`.

Rule IDs belong to one scene. Without an ID list, rule index `i` has ID `i+1`, and the next ID equals the rule count plus one. Omit a zero lamp count in this form. Older snapshots have no record of earlier reorders, so their initial IDs reflect their row order.

If the rule IDs or next ID differ from that sequence, write the lamp count even when zero, then the next ID (at most 2147483647), then one distinct positive ID below it for each rule in execution order. For example, `6 6 2 5 0 4 3 1` ends with R3 followed by R1. R2 was retired. An empty rule list can still reserve IDs. A writer must omit this extension when all IDs and the counter are sequential. Dawn and older kits cannot open extended scenes. Keep an original copy before editing with a newer kit.

IDs and their counter are authoring metadata and never enter the runtime payload. Existing saves remain readable when only this metadata changes. Changing a rule's parameters or execution order can change the payload and invalidate saves.

Optional systems, such as things that act in the squares of a large world, end the file and have their own guide, [SYSTEMS.md](SYSTEMS.md). A scene without one is the same file, payload, state and save as before they existed. Older kits refuse a scene that uses one.

A component whose placement is removed is removed with it. Links to a removed ID become 0. Duplicating a placement duplicates its component. The same goes for its lamp.

## 7. Payload

`play.encode` builds the only input to the runtime, from the parsed scene and per-slot model extents. The desktop host, `bin/play` and the exporter all call this one function. The browser receives its bytes. Little-endian 32-bit words:

```
0 magic 0x31475850 ("PXG1")   1 version 1, 2 for a level in a large world, or 3 with optional systems
2 objects  3 components  4 rules  5 slots
6..53 settings (48)
slots × (half_x, half_z)   model half extents for a 1 m tall model, in 1/10000
objects × (x, z, height, yaw, slot, id)     scene order
components × 15
rules × 7
8 words, versions 2 and 3: SHA-256 of the world's index.pxr, in version 3 zeros without a world
version 3 only: number of systems, then for each its number, how many rows and columns, and the values
```

At most 128 objects and 64 KiB. Shots and spawned things use the places that placements leave free. Without one nothing is fired or spawned, and `check` reports `no_room`: an issue when placements take all 128, a warning when shots and spawned things can need more than the rest at once.

## 8. State

The first 8264 bytes match Guest ABI v1 (see browser/guest/README.md): 12 `u32`, 3 `f64`, 128 objects × 56 bytes, 32 events × 32 bytes. Differences in v2:

* `Object.kind` = model slot + 1. The tail padding word of Object is now `source`: the placement ID whose height, tint and model settings apply (its own ID, or the template's for spawned objects). Hosts draw at `height(source) × scale`.
* `Object.flags`: 1 hidden, 2 active (open door, pressed switch, open goal, reached checkpoint), 4 hurt flash, 8 moving, 16 attacking, bits 8..11 animation: 0 idle, 1 move, 2 dash, 3 hurt, 4 cheer, 5 attack, 6 jump, 7 die.
* Spawned objects take IDs from 0x40000000 upward and free slots in the 128 table.

At byte 8264, 16 `u32`: `lives, keys, defeated, enemies, time_left (ticks), streak, message (text index, 0 none), message_tick, checkpoint (ID), animation, buttons, last_hit_tick, goal_open, required_left, shield, haste (ticks left)`. Runtime-private data follows, and hosts must not read it. The size is fixed at 41512 bytes, including 56 remaining reserved bytes that are always 0. A new private field takes its space from there, so old saves keep their size. A game with optional systems adds what these remember after it, see [SYSTEMS.md](SYSTEMS.md).

Event codes: 1 dash, 2 collect, 3 hit, 4 defeat, 5 press, 6 win, 7 lose, 8 shoot, 9 jump, 10 land, 11 open, 12 checkpoint, 13 key, 14 power, 15 spawn, 16 spark (shot hit something solid), 17 message (id = text index), 18 push, 19 respawn, 22 sound_at, 23 sound, 24 sound_end (these three are about sound files, section 15), 25 thunder (host sound cue only), 26 buy (id = index of the rule plus 1). The `id` of a `hit` is the placement that caused it: the enemy or hazard touched, the turret or enemy that fired the shot (the template when unknown), or 0 for a fall, the time limit or a `damage` rule. A copy made by a spawner is reported by the placement ID of its template, because that is the one an author can find and change. `Object.source` follows the same rule.

## 9. Blood API (package `play`)

```
pub fn parse(text: str) -> Option<Doc>                      // scene v6 gameplay sections
pub fn check(doc: Doc) -> Vec<Issue>                        // code, id, message: what surely cannot work
pub fn warnings(doc: Doc, extents: [i32]) -> Vec<Issue>     // what check is not sure about, empty while there are faults
pub fn encode(doc: Doc, extents: [i32]) -> Option<Vec<u8>>
pub fn check_placed(doc: Doc, extents: [i32]) -> Vec<Issue> // problems that depend on model sizes, after check
pub fn start(mut s: State, payload: [u8], seed: u32) -> bool
pub fn step(mut s: State, x: i32, z: i32, buttons: u32) -> bool
pub fn step_in(mut s: State, x: i32, z: i32, buttons: u32, mut land: Land) -> i32  // step in a large world (WORLD.md): 1, 0 or
                                                            // WAIT when a square is missing. Then nothing has changed
pub fn step_observed(mut s: State, x: i32, z: i32, buttons: u32, mut land: Land, mut log: HitLog) -> i32
pub fn loss_reason(s: State) -> u32
pub fn encode_in(doc: Doc, extents: [i32], world: [u8; 32]) -> Option<Vec<u8>>  // payload version 2
pub fn dump(s: State) -> Vec<u8>                            // State bytes, the save format
pub fn load(mut s: State, data: [u8], payload: [u8]) -> bool // validated restore, s unchanged on failure
pub fn digest(s: State) -> u64
pub fn write_save(s: State, payload: [u8]) -> Vec<u8>       // the whole save file of section 11
pub fn read_save(mut s: State, file: [u8], payload: [u8]) -> bool
pub fn save_error(file: [u8], payload: [u8]) -> str         // why not, "" when it loads
pub fn has_points(payload: [u8]) -> bool                    // can anything give points, or does winning need them
pub fn setting(s: State, k: u64) -> i32                     // what setting k is now, 0..25. Rules can change it
pub const CARRY: u64 = 128
pub fn carry(s: State) -> [u8;128]                          // what a won level hands to the next one, all 0 otherwise
pub fn enter(mut s: State, payload: [u8], seed: u32, carried: [u8]) -> bool     // tick 0 of a level
pub fn resume(mut s: State, data: [u8], payload: [u8], carried: [u8]) -> bool   // load, for a level that was entered this way
pub fn looks(s: [i32;48], exposure: i32, sun: i32, cover: i32) -> [f32;60] // the light, `look` in shaders/look.glsl
pub fn blend(a: [f32;60], b: [f32;60], share: i32) -> [f32;60] // the light between two looks, share 0..1000
pub fn colour(rgb: i32) -> [f64;3]                          // sRGB 0xRRGGBB as linear light
```

Browser replays use the optional Wasm export `px_observe` instead of `px_tick` (or `px_tick_in`). Pass the state, controls, world handle (0 for a grid) and a 162-word i32 slice. The first two words are hits and omissions this tick. Each of up to 32 hits gets five words in event order for cause, contact ID, rule index, health before and health after. Contact 0 and rule −1 mean absent. The cause numbers match `play.HIT_KINDS`. A waiting tick has no hits. Read before stepping again. Normal frame updates leave observations off. Custom code and older modules without this export report the original events. `px_damage_total(state,0)` and `px_damage_total(state,1)` read damage and deaths including progress loaded from a save. `px_loss_reason(state)` returns the same code as Blood. If absent the result screen omits the explanation.

To inspect hits, reuse a `play.HitLog {}` across calls to `step_observed`. This takes the same inputs and returns the same codes as `step_in`. For a game without a large world, pass an empty `play.Land {}`. Each call clears the log. A refused or waiting tick leaves it empty. Pair `log.hits` in order with just the `EVENT_HIT` entries of this tick. Each `HitDetail` gives `before` and `after` health, `kind` (see `HIT_KINDS` below), `contact` (runtime object ID or 0) and `rule` (index or −1). `log.missed` counts hits beyond the 32-event queue. The optional log lives outside the state, saves and digest.

`loss_reason` works on a current or restored state. It returns `LOSS_NONE` (0) while playing or after a win, `LOSS_DAMAGE` (1) for the last life, `LOSS_TIME` (2) for expiry and `LOSS_SCRIPTED` (3) for a `lose` rule or `World.lose`. On the last tick of the clock, an earlier terminal event in the rules takes precedence over expiry.

`parse` refuses a malformed file or a number outside its range. `parse_error(text)` gives the reason with its line number. `check` codes are stable. The first group are faults: `encode` returns `.None` and the game cannot start. The second group can start, but something in it surely cannot work. What only looks wrong, or depends on how the game is played, comes from `warnings(doc, extents)` with the same codes, and its message says what `check` is not sure about. Example: a goal inside a wall is an issue, but a warning when a rule hides that wall.

* `object_count`, `range`, `duplicate_id`, `unknown_id`, `no_player`, `two_players`, `player_flags`, `shot_flags`, `dangling_link`, `wrong_link`, `no_template`, `rule_target`
* `no_win`, `no_lose`, `nothing_to_collect`, `no_goal`, `nothing_to_defeat`, `no_attack`, `score_unreachable`, `no_time_limit`, `dash_is_off`, `stomp_needs_jump`, `ally_needs_goal`, `door_never_opens`, `never_shown`, `no_door`, `too_high`, `no_room`, `cannot_move`, `no_effect` (a rule or a spawner that changes nothing), `rule_text`
* A spawner whose template is a shot: the shot has no direction and is gone at once, but it strikes what stands on the same spot, also when the player has no attack. `no_attack` is then a warning, and `no_effect` is an issue only when the scene has nothing a shot could hurt. Use a turret for shots that fly. They hurt only the player
* Warnings about rules: `fires_at_start` when `health` waits for as much as there is at the start. `rule_target` when `health` names something that has none, because the rule then watches the player, or when the number of a phase seems to stand in `count`. `no_effect` for a phase that no rule waits for, and for a `set_…` that is of no use in this scene, or a HUD text that never shows
* From `check_placed`, which `bin/play check` includes because it needs the model sizes: `outside_bounds`, `off_track`, `inside_solid` (a required pickup, key or goal that nobody can reach) and `no_footing` (the player or a checkpoint has nothing under it where the ground is missing or hurts)

`unreached(doc, brought, known)` finds dead ends in the rules. It assumes a perfect player who reaches every place, and works out how often each rule can happen at most. Anything it reports can never happen, whatever the player does. Walls, distance and danger are ignored, so silence is no proof that a level can be won. `brought` is the most of each good and the attacks that earlier levels can give: start with `Brought {}` and call `after(doc)` for each of them in order. `known` holds the issues reported so far, and their causes are not repeated. Do not call it for a game with its own code, which can do what no rule does.

* `unwinnable` (issue): nothing that wins the level can happen. The message follows the rules back to the first one that is broken, gives the numbers and says what to change. Example: "Only rule 1 wins. Rule 1 never happens: it needs 3 of A, and no more than 2 can ever be had. Ask for 2 or less, or add more with action add_a."
  The same code reports goals that shut each other out. Goods can be spent once, so if every way to win pays more than can ever come in, the message names the payments: "Winning needs rule 1 for 3 and rule 2 for 3 of A (Coins). That is 6 together, and no more than 5 can ever be had." This covers prices, quests that take goods and answers in a dialogue that cost a token. As long as one choice of purchases might win, nothing is reported.
* `never_happens` (warning): a rule that can never happen in a level that can still be won. Rules that only wait for this one are named in the same message.

Typical causes: a price above all the goods there are, a thing that only a broken rule shows, rules that wait for each other, enemies without an attack to defeat them, a count that is higher than the number of things, a time after the time limit, and a wait in a phase that another rule always ends sooner.

A rule behind `unwinnable` or `never_happens` has a zero-based `rule` in the checker output. Studio jumps to that rule. `project_check` gives its current `index` and stable `rule_id` for the selected level and revision. A level-wide problem may have no single rule to fix.

For a project with its own Blood tick use `bin/play check SCENE MODEL.glb… --with-code`. It also accepts a list of levels. This describes the scope of the static check and never reads or executes game code. The Blood API is `play.check_for(doc,true)` with `play.warnings_for(doc,extents,true)`. The editor and agent tools set this from the project. They skip rule reachability claims and report `verify_code:true` for behavior the scene leaves to scripts. Check those paths in a replay with the approved build. Invalid scene data and missing resources still prevent export.

`bin/play check` includes both and adds up the goods and attacks of the levels before, in their current order. It adds `format` (parse refused the file) and `no_model` (a used slot has no GLB). `play/samples/index.json` lists valid and invalid scenes with the expected code.

Packages: `play` (rules, no dependencies or effects), `playweb` (exports only, so `px_*` never meets the C host) and `playtest` (the `bin/play` tool). `make play-web` builds the module.

WebAssembly module `browser/play/play.wasm`, import-free: `memory, blood_alloc, blood_free, px_abi(which)` (0 → 2, 1..4 as v1), `px_start(state, ptr, len, seed)`, `px_tick(state, x, z, buttons)` with `i32` axes, `px_load(state, data, data_len, payload, payload_len)`, `px_setting(state, index)` (what the setting is now), `px_has_points(payload, len)`, `px_digest(state, half)` (0 low, 1 high `u32`), `px_look(out, 60, settings, 48, exposure, sun, cover)` (1 when it wrote the light as 60 `f32`), `px_shine(out, 192, rows, 11n, poses, 5n, x, y, z, seconds, calm)` (how many lamps shine, 12 `f32` each). For a large world: `px_land_size()`, `px_land_open(world, index, len, payload, len)` (a `u64` handle, 0 when it is another world), `px_tick_in(state, x, z, buttons, land)` (2 when a square is missing), `px_land_wanted(land, out, len)`, `px_land_put(land, world, row, data, len)` (0 is success), `px_land_trim(land, most)` and `px_land_close(land)`.

## 10. `bin/play` (headless, no graphics)

JSON on stdout. Exit 0 when the command ran, even if the game was lost.

```
play schema                                       {"settings":[{"name","low","high","default"}],"components":[…],"rules":[…],
                                                   "roles":[…],"motions":[…],"events":[…],"actions":[…],"text_limits":[…],
                                                   "styles":[…]}   the test players of pilot
play check SCENE MODEL.glb… [--with-code]         {"ok":bool,"issues":[{"code","id","message"}],"warnings":[…]}
                                                   `ok` is about issues only, warnings come from play.warnings
play pack SCENE MODEL.glb… --out FILE             {"bytes","sha256"?}
play stick PLAN.json                               A new plan for world-aligned stick percentages
play replay PAYLOAD PLAN.json [--seed N] [--trace N] [--save-at T --state FILE] [--resume FILE]
play inspect PAYLOAD PLAN.json [--seed N] [--from T] [--count 1..8] [--compare OTHER.json | --resume FILE]
play pilot PAYLOAD --style expert|careful|reckless|idle|stand|random [--seed N] [--seeds COUNT] [--ticks MAX] [--plan-out FILE]
```

Use [tick inspection](INSPECT.md) to check a trigger contact, objective, action or sound request and to locate the first differing input and saved field. `inspect` takes a data-only game with one level on the grid.

`check`, `pack`, `replay`, `inspect` and `pilot` take `--world LEVEL=FOLDER` for a level in a large world.

Every settings, components and rules row in `play schema` also has `"kind"`: `int`, `bool`, `enum`, `bits`, `colour` or `id`. An `enum` row has `"names"` starting at its `low`. A `bits` row has `"names"` starting at bit 0. An `int` row has a `"unit"` where one applies: `0.1 m`, `0.1 m/s`, `0.1 m/s²`, `0.1 s`, `0.01 s`, `m`, `ticks`, `percent` or `degrees`. The names are part of `play/schema.blood`, so the Studio pickers and the MCP enumerations are the same words. For example `{"name":"camera","low":0,"high":2,"default":0,"kind":"enum","names":["fixed","follow","side"]}`.

A plan is `{"steps":[{"ticks":n,"x":-100..100,"z":-100..100,"dash":bool,"action":bool,"jump":bool,"turn"?:0..4095,"tilt"?:-1024..1023,"pick"?:1..31}],"status"?,"min_score"?}`. Up to 20000 steps and 72000 ticks. `replay` and `pilot` report `status, ticks, score, health, lives, collected, total, defeated, damage_taken, deaths, events{}, digest` (hex) and, with `--trace N`, digests every N ticks. Both also report:

* `hurt` holds the first 63 emitted hits and the latest. Each has `tick` at 120 Hz, `id` of the responsible placement (0 when none), the player's `x`, `y` and `z` in tenths of a metre at impact, and `died` for a lost life. Optional `hurt_more` counts omitted hits, including any dropped by the tick's event queue.
* Shared rules add `cause` from `HIT_KINDS` (`hazard`, `enemy`, `shot`, `fall`, `ground`, `rule`, `time_limit`), `health_before`, `health_after` and `damage`. Damage is the health actually taken at this hit, even with a heal or a second hit on the same tick. `contact_id` gives a shot or spawned object's runtime ID when different from `id`. `rule` gives the zero-based index of a damage rule. Expiry emits a hit cue with zero damage and no life lost. Shields and near misses emit no hit. Older tools and projects running custom Blood code can supply only the original event details.
* In a large world `forgotten` counts how often a changed thing went back to how the world has it, because 256 others had changed. It is left out while it is 0.
* On a loss, `loss_reason` is `damage`, `time` or `scripted`. A plan that runs out of input while still playing has no loss reason.
* `"left":[ids]`, the required pickups, enemies and goal still open at the end. Empty after a win.
* `"at":{"x","y","z"}`, where the player was at the end, in tenths of a metre.

A plan with `status` or `min_score` also gives `"as_planned":bool`. Without `--trace` there is no `"trace"`, with it `"trace":[{"tick","digest"}]`, which starts with tick 0. `replay` stops when the game ends. `--save-at T --state FILE` writes the save of section 11 when tick T is done and plays on. `--resume FILE` starts from a save and takes the same whole plan: its first ticks, up to the tick of the save, are skipped. A problem gives exit 2 and one sentence on stderr.

### Driving a plan through live input

Keep the original file for exact replay. The pilot can request any pair of integer world axes in −100..100. Live controls limit the combined vector **before** rounding each component. Feeding a pilot step like `(-95,-33)` to a live host as `(-0.95,-0.33)` therefore sends `(-94,-33)` to the rules. Movement still has its usual speed limit. A converted route can reach a different outcome, so test it separately.

```sh
bin/play pilot game.bin --seed 1 --plan-out pilot.json
bin/play stick pilot.json > stick.json
bin/play replay game.bin stick.json --seed 1
bin/play inspect game.bin pilot.json --seed 1 --compare stick.json
```

Write to a new path. `stick` accepts a single-level plan or a list of levels and writes the converted JSON to standard output. Step durations, button states, look values, level boundaries and optional `status`, `min_score` and `seed` are retained. Use the same explicit `--seed` with native playback. If any steps change, standard error reports their count and up to eight examples with zero-based step numbers and one-based ticks within the level. The last command compares two single-level runs.

To drive a converted step at zero yaw, supply `right=x/100` and `back=z/100` **after** combining devices and applying dead zones. For a turned walking camera, rotate the world vector back to the camera's frame first. An isolated gamepad may filter small values. For instance the browser filters each pad axis up to 0.18, so a test can combine a +1 key with a −0.82 pad axis for +0.18. The converter does not map hardware events or reproduce camera motion. Reapplying it gives the same controls. Two projection passes suffice for the integer range, including `(100,47)` → `(91,43)` → `(90,43)`.

### Pilot behavior

The pilot works out what wins from `win` and from the rules, also over several steps: a score opens a door, a zone behind it shows a key, the key wins. It keeps away from things that lose the game by a rule, and it does not get hurt on purpose.

Expert and careful routes give a higher cost to zones and platforms whose footstep or landing rules cause damage or loss. They also consider positive changes to A–D when a global inventory threshold causes damage or loss. A reward, sound, or reduction of that counter alone carries no penalty. This route estimate ignores the exact number of steps, surface priority, relief pickups and optional local trades. The real 120 Hz simulation still decides the result. Compare the same seeds with reckless and idle, and replay the controls before judging difficulty.

When `pilot` gives up it adds a `"reason"`. `"unreachable"` comes with `"unreachable":[ids]`, the ones it found no way to. `"no_goal"` means that nothing the player can do leads to a win, and the `why` row with ID 0 says so for each way to win. `"timeout"` means that it had a goal and ran out of time. `"stopped_early"` means that the scene takes too much computing: the pilot had to stop thinking ahead, so the run does not show whether the game can be won. `"why":[{"id","because"}]` has one plain sentence for each unreachable one: the jump that is out of reach with its distances, the closed door, or the solids around it. A game lost by falling adds `"hardest_jump":{"from","to","across","up","covers","possible"}` (tenths of a metre, `from` is the player's ID when the jump starts on the ground) and a `why` row with ID 0. These distances are estimates from the model boxes. "Unreachable" means that this test player found no way, not a proof that there is none.

The seed decides how the test player plays, not only what the game rolls: it notices something new up to 8 ticks late (careful 18, reckless 12), changes controls up to 2 ticks early or late (4, 3), holds the stick up to 2 degrees off (7, 12) and picks one of several targets that are about equally near. Expert and careful correct a slip they can see going wrong, up to three times. After that the level asks for more than those hands have. The same seed always gives the same run.

In a large world (`--world`) the pilot goes by a fine map of the 80 m around it and a coarse one of the whole way. It looks for things that sleep in the squares when the win or a rule asks for them, the nearest first, and `unreachable` then names their IDs in the world. See the limits in [WORLD.md](WORLD.md).

Every run is bounded, by counted work and not by the clock, so the same seed ends at the same tick on every machine. On an idle desktop computer one game stays below 10 seconds and 100 MB, whatever the scene. The games of `--seeds` share about 10 seconds. When these are used up the remaining games are not played, `of` counts those that were, and the warning `stopped_early` names the next seed.

`--seeds COUNT` (1 to 50) plays up to COUNT seeds from `--seed` on and prints `{"style","won","of","different","runs":[{"seed","status","ticks","score","health","damage_taken","reason"?,"unreachable"?}],"unused","warnings"}`. `different` counts the runs that differ in the recorded controls, the status, the ticks or the score. A win rate is worth as much as the number of different runs behind it. The digest cannot tell them apart, because the seed is part of the state. Eight or nine wins of ten different runs mean a hard level, not a broken one.

Every `pilot` report has `"unused":[ids]`: doors, keys, switches and platforms with a job that no winning run of this report used. It is empty when no run won. A door is used by going through it, a platform by standing on it, a key or switch when its door is used or a rule about it did something other than `say`. A platform has a job when it moves or when a rule or zone acts on it. A report over several seeds also says it in one sentence, as the warning `unused`: usually there is a way around a gate. A single run is no proof, so it only has the list. Whoever combines reports keeps the IDs that are in the list of every won run.

`stand` never touches the stick and holds action. Every `pilot` report has `"warnings":[{"code","message"}]`, empty for a healthy game. The pilot also plays seeds 1 to 5 without the stick, up to 3 minutes each: `plays_itself` when most are won with nothing pressed, `stand_and_attack` when most are won by only holding action. Then the game asks nothing of the player, whatever the chosen style did.

## 11. Saves

`PXSAVE02` + 32-byte SHA-256 of the payload bytes followed by the State bytes + State bytes, so one changed bit anywhere is found. Reject a wrong hash or size, or a failed `load`, and say why: `play.save_error(file, payload)` has the sentence. `PXSAVE01` hashed only the payload, was never shipped and is refused. A save the game wrote always loads: whatever `step` can reach, `load` accepts. A desktop save must load in the browser and the reverse. Autosave at checkpoints. Write atomically on desktop, `localStorage` (base64) in the browser. A damaged save must never block starting a new game.

### Playing in two windows

On Linux the desktop player remembers the save it inspected or continued. Before writing, deleting or moving that file,
it checks the current bytes again under the folder lock. If another window changed the save, this window keeps playing
with saving suspended. Close it and reopen the game to continue the stored run. A restart in an older window cannot
discard a newer run. This protection uses the existing save format.

The pause screen and the level and result cards keep the warning visible while saving is off. A busy folder
can also delay saving the next level. In that case the level card reports retries and clears the notice on success.
If you leave the card before it succeeds, the next level tells you the starting point was not saved.

### Records

A player remembers the best score, the number of wins and the best time of a game: `{"best", "wins", "bestTime"}`, with `bestTime` in ticks and 0 for none yet. They belong to the name of the game and not to its payload, so an update keeps them. The price: two different games with the same name share their records on one computer, and in the browser at one web address. Give each game a name of its own.

* They only ever get better. The score of a lost run counts, a time needs a win. With levels a run is the whole game (section 14).
* When a run ends, the host reads the stored records again and adds to them, because a second window or tab may play the same game.
* The end screen and the title show them in one line, "Best 1,240 / 3 wins / Best time 0:38.2", and the end screen says which are new.
* The desktop keeps them as JSON in `play-<name>.records` beside the saves, where `<name>` is the first 32 hex digits of the SHA-256 of the game's name. A damaged file is renamed like a damaged save and the records start at zero. The browser keeps them in `localStorage`.
* If a browser cannot read the records it leaves the stored copy alone. After a failed write it keeps the win in this tab, retries when a finished save frees space and tries again on return to the title. Check site storage before closing a tab that still shows a records warning.
* Studio, `--game-replay` and `seek` neither read nor write them. An `end` picture shows the records of a first run.

## 12. MCP operations

In a game with levels (section 14) every call with operations names its `level`. `project_level` changes the list.

These join the existing `operations` array, so patch, dry run, propose, review, merge, revert and history work without new permissions.

```
{"op":"component","id":7,"role":"pickup","value":10,…}    merges fields, creates if absent (role required)
{"op":"component_remove","id":7}
{"op":"game", <any setting>…}                             merges
{"op":"rule","index":0,"event":"collected",…}             index = length appends
{"op":"rule","index":1,"rule_id":2,"count":5,"to":0}     check R2, edit, move to index 0
{"op":"rule_remove","index":0,"rule_id":2}
{"op":"rules_clear"}
{"op":"text","index":6,"value":"The gate is open"}         empty value clears
{"op":"streaming","wake":48,"keep":true}                 an optional system, "remove":true takes it out
```

Enumerations are strings in JSON and integers in the file. `flags` is a list of names: `solid, inactive, respawns, optional, template, once`.

Read `game.rules` with `project_inspect` before editing. Existing rows accept an optional `rule_id` guard. A mismatch refuses the batch. Omit the guard for an append. `to` is the final zero-based index after moving the row. Subsequent operations see that new order. A guarded edit can follow its ID through a peer's reorder during explicit merge. A simultaneous move conflicts. Normal writes always require the current revision.

Colours are `"#RRGGBB"` strings in JSON and integers in the file. This covers `tint`, `ground`, `accent`, `sky_top` and `sky_horizon`. `"none"` clears a tint and stores −1.

A negative ID names a placement added earlier in the same batch: −1 is the first `add`, −2 the second. It works in `component.id`, `component_remove.id`, `component.link`, a rule's `subject` and `object`, and the `shot` setting. A batch can then add a placement and give it a role in one step, and a proposal never guesses an ID.

* Negative IDs are resolved when the batch is applied, never when it is proposed. The queue stores them as written. After a rebase onto a newer scene the additions get fresh IDs from that scene, and every negative ID in the batch follows them.
* A negative ID past the additions made so far in the batch is an error. Put the `add` first.
* The scene file never contains a negative ID.

## 13. Rendered frames for tools

Both players can draw an exact moment of a recorded plan. A moment is a tick number, `title` (the title screen before the first tick) or `end` (the last tick with the win or lose screen shown). A tick after the end gives the last tick with its real number. Tick frames show the HUD and no menu. Camera lag and cross-fades come from stepping every tick, never from wall time, so a frame repeats exactly.

Desktop, also from an exported player folder:

```
parallax --game-replay DIR --plan FILE --frames title,240,end --out FOLDER [--size WxH] [--seed N]
{"frames":[{"at":"240","tick":240,"status":"playing","score":30,"digest":"<16 lowercase hex>","renderer":{"triangles":1234,"calls":3},"file":"240.png"}],
 "ticks":N,"status":"won","score":N,"digest":"<hex>"}
```

`FOLDER` exists and is empty. `file` is a bare name inside it. The default seed is 1. An exported player always replays its own bundled project and does not take `DIR`.

Browser, only when the project object has `replay: {seed, steps}`:

```
await window.parallaxPlay.seek(240 | "title" | "end")  →  {at, tick, status, score, digest, drawn: {triangles, calls}}
```

It steps forward from tick 0, or restarts when the tick is behind, draws, and resolves after the draw. The digest equals the desktop one. The desktop's `renderer` and the page's `drawn` count model submissions in the main colour pass. MCP puts these counts in `frames[].renderer` for both. They can vary with distance and the backend's visibility tests. The counts never enter a save or a digest.

## 14. Levels

Use [linked groups](PREFABS.md) to reuse objects, lights, sounds and rules across levels, with local changes on individual copies. Every saved copy works as ordinary gameplay data on both hosts.

A project can play 2 to 12 scenes in order. Winning one leads to the next, winning the last one wins the game. Every scene is a complete game by the sections above, with its own placements, rules, texts, settings and look. All of them use the model slots of the project. The rules know one level at a time. Only the hosts, `bin/play` and the tools know the list.

**A project without levels does not change.** Its payload, digests, saves, plans, reports and the data object of its export stay the same byte for byte. Every reader tells the two kinds apart by the first bytes or by one key, never by a guess.

In files and tools the first level is number 1.

### Starting a level

Studio and `bin/play draft player SCENE` use `play.draft_level`. The input is a version 6 game scene. For Studio's blank level use `bin/play draft starter SCENE MODEL...` with GLB models in slot order. A successful result gives the level text, the layout and the object IDs kept, omitted or created. Each cleared link gives its owner, field and former target. The source stays unchanged.

Both layouts keep placement IDs, names, group paths, equipment, player tuning, look, camera and moves. A player draft keeps the win setting for editing. A starter uses the reach-a-goal condition, keeping existing goals and nearby supports or adding a goal if one is missing. Neither carries rules, dialogue, streamed regions or physical bodies into the draft. Run the game checker after supplying the new objectives and loss conditions.

### Level list recovery

Studio on Linux and the project tools write the exact prior manifest to `.mcp-history` with a `-1e7e1570.json` suffix. Its `.json.refs` file holds four newline-terminated lines. The first reads `PARALLAX LEVELS 1`. The other three are lowercase SHA-256 hashes of the previous manifest bytes, the resulting level order, and the resulting manifest bytes. The order uses one UTF-8 line per scene in play order, with its relative path, a tab, the name and a newline. An unnamed single level uses `Level 1`. The hashes detect mismatches between local files. They confer no authority.

Restore requires the matching pair and current order. It keeps newer edits outside `scene` and `levels`. Detached scenes and their world folders stay on disk. Restore reopens their latest contents. A second restore reverses the change. Project file versions and player saves stay unchanged.

### Project file

```json
"scene": "scene.pxs",
"levels": [
  {"scene": "scene.pxs", "name": "The harbor"},
  {"scene": "levels/cave.pxs", "name": "Crystal cave"}
]
```

* 2 to 12 entries in play order. A project with one scene has no `levels` key.
* `scene` follows the rules for the project's `scene`. All entries differ, and the first one equals the project's `scene`.
* `name` has 1 to 40 printable ASCII characters. It is only shown, so a new name keeps every save.
* Only with `"play": "game"`. Anything else is refused with the number of the level and the reason.

### What carries over

| | In the next level |
| --- | --- |
| Lives | As they were. The `lives` setting counts in level 1 only |
| Health | As it was, at most the `health` setting of the new level. Full for a player who won while waiting to return |
| Abilities | Every setting that a `set` rule changed, in this level or an earlier one. It replaces the setting of the new level |
| Score | `State.score` starts at 0 in every level, so `target_score` and score rules mean the points of that level. Hosts show and report the sum |
| Inventory | Four item counts, including unspent goods |
| Everything else | Starts fresh: keys, shield, haste, magnet, combo, phase, timers |

The package `play` decides this in one place:

```
pub const CARRY: u64 = 128
pub fn carry(s: State) -> [u8;128]                                              // from a won level, all 0 otherwise
pub fn enter(mut s: State, payload: [u8], seed: u32, carried: [u8]) -> bool     // tick 0 of a level
pub fn resume(mut s: State, data: [u8], payload: [u8], carried: [u8]) -> bool   // load, for a level that was entered this way
```

* The 128 bytes belong to `play`. Hosts store them and hand them back, and never look inside.
* Version 1 still encodes an empty inventory and ends with eight zero bytes. Version 2 stores four unsigned little-endian 16-bit counts at byte 120, A through D. At least one must be positive and none may exceed 9,999. Other versions are refused.
* 128 zero bytes mean a new run: `enter` then equals `start`, and `resume` equals `load`.
* `enter` refuses bytes that `carry` cannot have made. `resume` compares with `enter` and not with `start`, so more lives than the setting are valid when they were carried in.
* All levels of a run use the seed of the run.
* Studio can begin a run at the open level N. Such a run carries what level N gives anyway, `carry` of its own start marked as won, and not zero bytes: those are valid in level 1 only, and a save would be refused.
* State keeps its size and its meaning. `px_abi(0)` stays 2.

The module adds, with 1 for success. `payload` is always that of one level, and `carried` and `out` point at 128 bytes:

```
px_gaze(view, state, settings, 48)            // 1 when the player turns this camera. view: 8 doubles, see playweb/exports.blood
px_gaze_turn(view, settings, 48, right, down, stick_x, stick_y, seconds)   // the look bits for px_tick
px_gaze_watch(view, settings, 48, buttons)    // look where a recorded tick did
px_view(view, state, settings, 48, x, y, z, tall, wide, ticks, land)       // the camera of a player with feet at x y z. land: 0, or the squares
px_shade(backdrop, state, look, 18, out, 64)  // what is out of the picture: pairs of ID and step 0..31, see squares/veil.blood
px_held(view, state, out, x, y, z, part)      // the model in the hand: x, y, z, yaw, pitch, size
px_carry(state, out)
px_enter(state, payload, payload_len, seed, carried)
px_resume(state, data, data_len, payload, payload_len, carried)
px_setting(state, index)          // the value of a setting that counts now
```

Because a `set` rule can change jump, dash or attack, hosts ask `px_setting` (`play.setting` in Blood) and not the payload which buttons and meters to show.

### Payload

`play pack` with several scenes writes one file. Little-endian 32-bit words, then the payloads:

```
0 magic 0x314C5850 ("PXL1")   1 version 1   2 levels (2..12)
levels × length in bytes
the payloads of section 7 in play order, without gaps
```

A reader refuses any other length, a level that `play.start` refuses, and levels with different model slots or extents. At most 786,492 bytes. A file that starts with `PXG1` is a game with one level.

### Between levels

* After the last move of a won level the host shows a card over that level: "Level 2 of 5" for the level just won, its name, its score and time, the total score and the name of the next level. The win text of the level (index 3) stands on it when there is one. The card has one button, "Next level", and Escape goes to the title. It takes no ticks, and a button that was already down does not end it.
* The title screen uses the texts of level 1. The win screen appears after the last level, with its win text, the total score and the total time.
* The lose screen is the same for a last life, the time limit and a `lose` rule. It uses the lose text of the level that was lost and offers Continue, Restart level and Main menu. Continue is left out when it would only lead to the start of the same level.
* The HUD shows the total score. A level that is won by `target_score` also shows its own points against the target, such as "30 / 50". Otherwise a player with 110 points would not see why a goal of 50 is still open. The pause screen says "Level 2 of 5".
* Help shows the texts of the current level when it is opened from the pause screen, and those of level 1 from the title.
* Health is not refilled between levels. A level that should begin fresh has the rule `start` → `heal` with the health to give back. Rules run after contact, so this is too late for a danger that touches the player in the first tick.
* Restart level, also with R, goes back to tick 0 of the level with what was carried into it. It is still the same run with the same seed, and the save stays until the next checkpoint or level.
* New game begins at level 1 with another seed. It asks once when the save is in level 2 or later.
* Records (section 11) are about whole runs. Total score and total time are those of the way that was finished: what happened after a checkpoint and before a Continue does not count.

### Saves

```
0    "PXSAVE03"
8    SHA-256 of the whole payload file followed by everything from byte 40 on
40   level (1..12)   ticks of the finished levels   score of the finished levels   0
56   the 128 bytes carried into this level, 0 in level 1
184  State
```

* When a finished level had a large world with `streaming` and `keep`, the file starts with `PXSAVE04` instead. Word 52 holds the number of bytes that worlds remember, 13,352 for each, and these lie between the carried bytes and the State.
* 41,696 bytes without optional systems. The two sums stop at 4,000,000,000. The rules of section 11 hold here too, except those about when to save. `play.write_run`, `play.read_run` and `play.run_error` are the calls.
* The game saves at checkpoints and when a level begins, also at its tick 0. The next level is saved as soon as the one before is won, so closing the game at the card loses nothing. Hosts may also save when the player leaves or pauses.
* A loss ends the attempt and not the run. Hosts remember the last save from a checkpoint or the start of a level, or the save that was continued, and write it back on a loss. Continue goes there. Without one it enters the level anew. In a level with a time limit the button shows the time that is left at that point.
* Winning the last level removes the save.
* A new run replaces the save of an older one when it reaches a checkpoint or level 2, and never just because it lasted longer.

### Plans

```json
{"levels": [{"steps": [ … ]}, {"steps": [ … ]}], "status": "won", "min_score": 300}
```

* One entry for each level played, in order. Each starts at tick 0 of its level and has its own limit of 20,000 steps and 72,000 ticks, so the 10 minutes hold for a level and not for the game. The whole file has at most 8 MiB.
* Steps after the win of a level are ignored. A run stops where a level is lost, or where its steps end without a win. After a win it stands at tick 0 of the next level, also when the plan has nothing for it. So a plan for two of three levels can save at `3-0`.
* A level may have an empty list of steps.
* `status` and `min_score` are about the run. A plan with `steps` is for a game without levels, and each kind is refused for the other.

A moment inside a run is `LEVEL-TICK`, such as `2-600`. `2-card` is the card after level 2, and `title` and `end` keep their meaning. For a game with levels:

* An answer has `{at, level, tick, status, score, digest}`. `tick` and `status` are those of the level, `score` is the total.
* `2-99999` gives the last tick of level 2.
* Refused with the reason: a level the run never reached, such as `3-10` after a loss in level 2, `2-card` when level 2 was not won, and the card of the last level, which has none.
* A plan that ends with a win in level 2 of 3 has its `end` at tick 0 of level 3.
* The card is drawn as many ticks after the win as `end` is after the end of the game.
* A tick without a level is refused, because it could mean any of them. In a game without levels `2-600` is refused.

### `bin/play`

```
play check  SCENE.pxs SCENE.pxs… MODEL.glb…
play pack   SCENE.pxs SCENE.pxs… MODEL.glb… --out FILE
play replay PAYLOAD PLAN.json [--seed N] [--trace N] [--save-at 2-600 --state FILE] [--resume FILE]
play pilot  PAYLOAD [as in section 10] [--resume FILE]
```

* The first file is a scene. More files that end in `.pxs` are the next levels. With one scene nothing changes.
* `check` gives `{"ok","levels":[{"ok","issues","warnings"}],"issues","warnings"}`. The outer lists are about the order of levels, and their rows name the `level`. `lives_ignored` warns when a later level sets other lives than level 1. `rough_start` warns when a player who enters a later level with 1 health and 1 life and does nothing has lost within one second, which is measured by playing it. `no_shot` warns when a `set_attack` 2 of an earlier level leads into a level without `shot`. What an earlier level can give by a `set_…` rule turns an issue about a missing ability into a warning of the same code, and a number that is of no use in its own level gives no `no_effect` when a later level can use it.
* `replay` and `pilot` give `{"status","level","level_count","ticks","score","health","lives","digest","levels":[…]}`. `level` is where the run stopped, `ticks` and `score` are sums, `digest` is that of the last State. Each entry of `levels` is the whole report of section 10 for one level, with its `level`.
* `pilot` plays the levels in order with what it carried and stops where it does not win. `--ticks` counts for each level. `--plan-out` writes a plan with levels. With `--seeds` each row says the `level` it reached, and `levels` has `{"reached","won","unused","warnings"}` for each level.
* All levels and seeds of one `pilot` call share the time of section 10, about 10 seconds. A level takes what it needs, and a part is kept back for the levels after it. When it does not last, the run ends with the reason `stopped_early`, also for a level that was lost after the test player had to stop thinking. With `--seeds`, whole runs are played as long as the time lasts, `of` counts them, and the warning `stopped_early` names the next seed.
* What nobody tried is named and never counted as lost. A single run lists the later levels in `"not_played":[numbers]`, and with `--seeds` a level that no run got to has the warning `not_played`. To give one level all of the time, continue from a save at its start.
* `--resume` starts from a save, also for `pilot`. A save at `3-0` lets an agent work on level 3 without playing the first two again: the test player then does there exactly what it does in the whole run. The game keeps the seed of the save, and `--seed` or `--seeds` only change the hands of the test player. `--plan-out` needs a run from the beginning.

### Pictures and exports

* `--game-replay` takes the same plan and moments. Files are named like the moment (`2-600.png`), and the summary has `level` and `levels` with the `ticks`, `status`, `score` and `digest` of each. In the browser, `seek` takes the same words, and `__pxObserve` gains `level` while its `score` is the total.
* For a whole-game `replay --trace N`, both bin/play and browser/play/replay.mjs include `entry` on each level observed from tick zero. This reports actual health and lives and only the settings marked by rules, even if one equals its new default. A mid-level resume omits this field until the next transition. Use a matching play.wasm with the `px_changed` query.
* [Check Continue at a level card](INSPECT.md#continue-at-a-level-card) from MCP with the same full input plan, a native checkpoint and independent browser restore.
* One export holds all levels. Its data object has `levels: [{name, placements, texts, settings, light}]` in place of these four keys at the top, `payload` is the whole file, and `replay` is `{seed, levels}`. A model is included once when any level uses it.
* The desktop export holds every scene in the list.

## 15. Sound files

**Status: the tools, the rules, the exports, Studio, both desktop players and the browser player have it.**

Voices, effects and music from outside live in the project. A project without the keys below behaves as before, byte for byte.

### Project file

```json
"sounds": [
  {"id": 3, "name": "Old door", "file": "sounds/old_door_9f2c61d07ab35e18.wav", "kind": "effect", "volume": 80,
   "original": "sounds/old_door_51be0a7724cd9f63.mp3"}
],
"cues": {"open": 3, "land": 0}
```

* `sounds` has 1 to 64 entries in ascending `id` order. Without a sound the key is absent. All fields but `original` are required.
* `id` 1 to 64. Rules, settings and cues name a sound by it. A sound that something names cannot be removed.
* `name` 1 to 40 printable ASCII characters.
* `file` is `sounds/<slug>_<h>.wav`, where `<slug>` matches `[a-z0-9_]{1,40}` and `<h>` is the first 16 hex digits of the SHA-256 of the file. A file never changes: other content gets another name. Removing a sound keeps its file.
* Import, `project_check`, export, builds and going back to a version check the hash. Studio and the players check the header and the length when they open a file, so that a long piece starts at once.
* The format of `file` is always the same: a 44 byte RIFF header, then 16 bit PCM, 1 or 2 channels, at 8000, 11025, 16000, 22050, 24000, 32000, 44100 or 48000 Hz. No other chunks, so no tags of the tool that made it.
* `original` is the untouched import (`.wav`, `.mp3`, `.ogg`, `.flac`, `.aiff` or `.m4a`, same naming), only when its samples had to be converted. It may contain tags, so no export copies it as it is.
* `kind` is `effect` (at most 30 s), `voice` (120 s) or `music` (600 s). `volume` is 0 to 100 percent.
* `near` and `far` are optional whole metres for a sound with a place, `near` below `far`, at most 400. Without them they are 4 and 40.
* All `file` entries together have at most 256 MiB. Originals do not count.
* `cues` replaces built-in sounds. The names are those of the event codes 1 to 19 in section 8, without `spark` and `message`. The value is the `id` of an effect or a voice, 0 for silence.
* `sounds` and `cues` belong to the project and are the same in all levels.

### Settings and rules

Setting 42 `soundtrack` (0 to 64, default 0, kind `sound` in `play/schema.blood`) is the music file of the scene, from the title screen on. 0 is the composed tune of the setting `music`.

| Action | `value` | `object` |
| --- | --- | --- |
| 30 `play` | sound, 1 to 64 | the placement it comes from, 0 everywhere |
| 31 `loop` | sound, 1 to 64 | the same |
| 32 `stop` | sound, 0 for every loop | the same as in `loop`, 0 for every place |
| 33 `music` | sound, 0 for the setting `soundtrack` again, -1 for silence | |

The actions 16 to 29 are the `set_…` actions of section 4.

* `play` starts an effect or a voice once. It stays where it began.
* `loop` repeats an effect. It follows its placement and ends in the tick in which that is gone, also when it comes back later. A loop on the template of a spawner never sounds, and `check` warns about it. Starting a loop that already runs changes nothing. The rules of one scene can name at most 8 different loops (sound and object together), and `check` reports `loops` for more.
* `stop` ends loops, and an effect or a voice with that number that still runs. `value` 0 with an object ends only the loops at that place.
* Each level begins with the `soundtrack` of its own scene and without loops. What a rule chose in the level before is over.
* A tick has room for 28 events before a sound is left out, so that the end of a game is never lost among many sounds.
* The payload holds numbers only, so another file under the same `id` changes no digest, plan or save. The runtime does not know the list. A number without a sound is silent: the scene opens, saves and plays. Only the tools and Studio report it, as findings of `check`: `no_sound` for a number that is not in the list, `sound_kind` for music in `play` or `loop`, a voice in `loop`, or no music in `music` and `soundtrack`.

### State, events and what hosts call

Nine words of the reserved space hold the music and the loops, so both go on after a save is loaded. A running effect or voice does not. The size of State does not change, and all nine are 0 in a game without these rules.

Events: 22 `sound_at` (`id` is the sound, x y z the place), 23 `sound` (`id` is the sound, everywhere), 24 `sound_end` (`id` is the sound, 0 for all). Both players use 20 and 21 for cues of their own, the menu click and the last seconds.

```
play.sounds(s: State) -> [i32;17]        px_sounds(state, out)      // out: 17 signed 32-bit numbers
0 music: 0 not chosen by a rule, 1 to 64, -1 silence
1 + 2k: sound of loop k, 0 for none      2 + 2k: 1 + index of its object in State, 0 for everywhere
```

A host compares these numbers with what is playing after every step, load and level change, and starts or ends what differs. Events alone are not enough: a loaded game has none.

### Original effects

`soundfile.effect(preset,pitch,ms,seed)` returns a 24 kHz mono 16-bit project WAV or `.None` for an invalid request. The maximum is 38,400 frames. A short attack, a damped resonant body and seeded filtered noise model a single impact. The first and last samples are zero. Peak amplitude before project and player gain is 19,800. The saved WAV is authoritative for playback across platforms. Recipe version 1 appears in the generated filename with pitch, milliseconds and seed.

Use `bin/sound --effect wood 90 360 5 > knock.wav` with a fresh destination, or [make, listen and replace by ID](tools/MCP.md#make-effects-in-an-empty-library). The command accepts exactly one effect and writes WAV bytes to stdout.

### How it sounds, the same in both players

* Loudness: a sample of a file counts as `sample × volume / 100 × 0.35`, because finished recordings are much louder than the built-in sounds. This holds for all kinds.
* A cue gets left and right as built-in sounds do, and no distance.
* Place, for `play` and `loop` with an object: the distance `d` in metres from the player gives `max(0, 1 - max(0, d - near) / (far - near))` squared, so without `near` and `far` full volume up to 4 m and silence from 40 m. Left and right as for built-in sounds. A loop is updated in every frame and glides to its new place in about 40 ms, so it never hisses.
* Walls: solids and closed doors between the player's ears and the place make a sound duller and up to 8 dB quieter, `play.behind` says how much. The edge of a wall comes slowly, and what the sound stands in or on is no wall. `walls` 0 in the [room](SYSTEMS.md#room) turns it off.
* At most 16 effects and voices at once, besides the loops and the music. The oldest effect ends for a new one. Of the same effect at most 4 sound at once. One voice at a time: a new one ends the last, in 0.1 s.
* While a voice runs, music, ambience and loops go down to 35 % (`duck` in the room) in 0.3 s and come back in 0.8 s. This holds for the composed tune too.
* Music always loops. The first starts at full volume, a change is a crossfade of 1.5 s (`cross` in the room) that keeps its power, and the old piece goes on until the new one is ready. Between two levels with the same music it plays on without a break.
* Changed for older games too: the composed tune plays on the title, in pause and after the end, where the browser was silent or nearly so before. In the browser it begins with the first click, key or touch, and not at all while the sound is turned off there.
* Music from a file and the composed tune follow the same steps: 81 % on the title, 100 % while playing, 32 % in pause and after the end. In pause and on the title effects, voices and loops wait, and a crossfade goes on. After the end loops go on. A restart ends effects, voices and loops, and the music plays on.
* Both players mix at 48 kHz in stereo. The desktop brings files of any rate there with a band-limited filter, so nothing below 20 kHz is lost and no false tones appear. The built-in sounds and the composed tune are made at 24 kHz and widened.
* The sum of everything goes through one limiter. A mix below 0.95 of full scale passes unchanged. A louder one is turned down as a whole in 3 ms before the peak and comes back in 0.1 s, so it never clips.
* The pause menu of every player has a volume for each part that the game has: music, effects, voices and ambience. Half way sounds half as loud. They belong to the person: `volumes.txt` beside the saves on the desktop, `parallax.play.volumes` in the browser, both four numbers from 0 to 10.
* No clicks: whatever ends before the end of its file fades out in 10 ms, and a change of place or volume is spread over 10 ms.
* A file for `collect` keeps the rising pitch of a streak: it plays faster, at most at double speed.
* A listed file that is missing or damaged is silent and never keeps a project from opening, because tools draw pictures from a copy without its sounds.
* A host never waits for a sound. What is not ready is left out (effect), starts late (voice, music) or uses the built-in sound (cue).
* Mute, preview and `seek` behave as with built-in sounds.

### Tools and exports

* [Replay audio](PLAY_AUDIO.md) lets `project_replay` return a short WAV of the final mix, with actual trigger ticks, the level of music, effects, voices and ambience, and where a voice is covered. `project_check` warns about used files that are silent, clipped, mono music, 6 dB too loud, or a voice less than 3 dB above the music.
* `bin/play replay` lists the sounds of the rules in `heard`, with tick, number and place or placement: `play`, `stop`, `music`, `loop` and `loop_end`. So a test can prove one without hearing it. Cues sound with the events they replace, which `events` counts.
* `tools/sound_tools.py PROJECT FILE --kind KIND` brings in one file from anywhere, for Studio. It prints one line of JSON with `ok` and `message` and ends with 0 or 1. `tests/sounds/lists.json` has lists with the answer that every strict reader gives.
* `bin/sound FILE` prints length, rate, channels, peak, loudness (RMS), silence at both ends, clipped samples, the jump at the loop point, a `volume` that suits the built-in sounds, and a waveform as JSON.
* An export contains the sounds that a cue, a setting or a rule of any level names, and only those. `REVIEW.json` lists them for rights, like models.
* Browser: the data object gets `cues` and `sounds: [{id, uri, type, kind, volume, seconds}]`, where `type` is `audio/wav` or `audio/mpeg`. A voice or music of at most 240 s goes along as MP3 when `original` is one whose first frame (`Xing` or `Info`) gives the delay of its encoder, because only such a file loops without a gap. It goes along without its ID3 and APE tags. Everything else is the WAV. As one file the export keeps its limit of 48 MiB. When it does not fit, it names the biggest sounds and offers the folder format.

## 16. Versions

**Status: agreed format, not built yet.**

A version is the whole project under a name, to go back to, to compare and to build. It lives in the project and in no export and no kit, because it holds the words of a person.

```
versions/
  003-storm/
    version.json
    parallax.json, scene.pxs, levels/cave.pxs     the exact bytes, at their paths in the project
    look/1.png .. look/5.png                      pictures, optional
  files/<sha256>.glb                              models and sounds whose name does not carry their hash
builds/
  003-storm/          desktop
  003-storm-web/      browser
```

```json
{"schema": 1, "number": 3, "name": "Storm", "made": "2026-12-29T01:20:00Z", "by": "agent",
 "revision": "<64 hex>", "restored": null,
 "files": {"models/boat.glb": "<64 hex>", "sounds/old_door_9f2c61d07ab35e18.wav": "<64 hex>"},
 "said": ["The storm is too quiet."], "changed": ["Louder wind, rain on the deck."], "open": ["Thunder"],
 "playtest": null, "pictures": ["look/1.png"],
 "builds": {"desktop": "builds/003-storm", "browser": "builds/003-storm-web"}}
```

* The folder is `<number>-<slug>`: the number has at least three digits and is never used again, the slug matches `[a-z0-9-]{1,40}`. `name` has 1 to 40 printable ASCII characters. It can change later, the folder and the number cannot. Readers sort by `number`.
* `by` is `agent`, `person` (made in Studio) or `restore` (saved by itself before going back).
* `files` lists every model and sound of the manifest with its SHA-256. A file whose name carries its hash stays where it is. Any other is copied into `versions/files` once.
* `said`, `changed` and `open` have at most 20 entries of 1 to 1000 characters each, in any language. `said` holds what the person said, in their words.
* `playtest` is the short result of project_playtest, or null. `restored` is the number of the version it went back to, for `by` `restore` only.
* A folder is written beside its place and renamed, so a version is there as a whole or not at all. Later only `name`, `said`, `changed`, `open`, `playtest`, `pictures` and `builds` may change.
* Going back saves the present state as a version, checks every hash, writes missing files, then the scenes, then parallax.json. A file with a wrong hash stops it before the first change. `versions` and `builds` themselves stay as they are.
* Before the first write the number goes into `versions/.going-back`, and that file is removed last. Whoever finds it says that going back to that version was interrupted and must be repeated.
* A version holds what is saved. Studio asks a person to save or drop unsaved edits first.
* The words in `said`, `changed` and `open` never go into a message line, a log, an export or a kit.
* `builds/newest.txt` holds the folder name of the newest build of a version, in one line. Nothing deletes a build or a version by itself. When all builds together pass 5 GB, the answer says so with the sum.
* Unknown keys are kept and ignored. A higher `schema` is shown by name only, and nothing goes back to it.

## 17. Own game code

GAMECODE.md is the guide for authors. This is what tools and hosts need to know.

* The code is the `.blood` files directly in the project's folder `game/`. `tools/game_code.py` puts them into a copy of the packages `play`, `game`, `gamerun`, `playtest`, `assets` and `codeweb`, and builds two files: `play`, which is `bin/play` with this game, and `play.wasm` from `codeweb`, which replaces the one of `playweb`. Without own code nothing changes, and `gamerun` is exactly `play`.
* `code_hash` names the code: SHA-256 over name, 0, length, 0 and bytes of each file, sorted by name. Nothing runs before exactly this code was built on this computer. A build writes `<data folder>/Parallax/Games/code/<code_hash>` with two lines, the SHA-256 of the program and its path. Studio, replay with pictures and the desktop export start only a program that fits both hashes. They never build, and a program that lies in a project is ignored.
* In a large world the code lives by the rules of section 9: a tick that misses a square is taken back as a whole, here State and the code's state together, and the same call comes again. Three things used to stand in the way: `World.step` had no land to give to the rules, the process of the desktop knew no world, and `codeweb` had no `px_land_*`. Now `gamerun.step_in` lends the land to `play.World` for one tick, so our rules, `ground`, `scenery` and `walk` see the same one. `play serve --world 1=FOLDER` reads squares as ticks ask for them, and the land of the player itself is only for the camera and for feet. In a page `px_start` leaves the level at 0, and `px_stand` puts the game on its hills and lets the project's `begin` run.
* A project can have 1–12 levels. The same Game continues across wins. `begin` runs before the first tick of each entry. Retry starts from the previous win and calls `begin` again. Loading a save skips `begin`, including a save at tick zero.
* The dump is the variable-length State followed by four little-endian 32-bit words (used length, level, type identifier, version) and 65,536 bytes for Game with zero padding. Without optional systems it is 107,064 bytes. The digest covers State, level and used Game bytes.
* Single-level saves retain `PXSAVE02`. Data-only campaigns keep `PXSAVE03` or `PXSAVE04`. A custom campaign uses `PXSAVE05` with the same 184-byte prefix and checksum. At offset 52 the extra length includes the previous level's compact Game (header and used bytes, absent on level 1) followed by the remembered worlds. The current dump follows both. Both Game headers must agree on type and version, and both values must unpack before a run can resume.
* The version in each Game header defaults to 0. A higher `SAVE_VERSION` lets `game.migrate` convert an earlier layout before the run is replaced. The optional hook receives that version, its type identifier and the used bytes. Its result must fit in 65,536 bytes and unpack again. A version 0 build also recognises the earlier identifier for the same source. [Keeping earlier saves](GAMECODE.md#keeping-earlier-saves-after-a-change) gives an example.
* Code modules export the level calls in section 14. `px_kept` prepends the previous Game to its result. For level 2 and later pass that extended gift to `px_enter_with` followed by the one-based level number. For a custom `px_resume_with` pass State, dump pointer and length, payload pointer and length, gift pointer and length, level, output pointer and capacity. Allow the incoming gift size plus 65,552 bytes. On success use the returned byte count and the new gift for Retry and later saves. Zero means refusal. The built-in module keeps its original seven arguments. `px_level_ok` tests the scene without invoking project code. `px_observe` is specific to built-in rules. Call `px_tick` or `px_tick_in` for a custom game. A trap ends that instance. `px_remaining` at zero reports exhaustion of the work limit in a newly built custom module.
* Hosts on the desktop start `play serve` and talk to it over a pipe, see `play/wire.blood`. An exported game has that program as `bin/code`, and no source. When the code stops the game, Studio goes back to editing with a sentence, and an exported game goes back to its title. A save on the disk stays.
* `keys` for the code come from `buttons`: bits 0 to 2 as always, bits 3 to 7 the number of an offer that is taken, and bits 8 to 31 are the look direction of `play/camera.blood`.

## Particle burst

Action 34, `particle_burst`, is optional. Set `object` to a placement ID or 0 for the current player. The scene stores `value` as an index into `bin/play schema`'s `burst_presets`. Prefer those names in MCP.

| Style | Small | Medium | Large | Window at 120 Hz |
| --- | --- | --- | --- | --- |
| Sparks | 1 | 0 | 2 | 56 ticks including lower bounces |
| Dust | 4 | 3 | 5 | 88 ticks |
| Water splash | 7 | 6 | 8 | 70 ticks including the settling ring |

The display uses a local deterministic seed. It samples the placement once, at the end of the triggering tick. The fan, puffs or sparks stay there as the player moves. This action never adds a collision, sound or gameplay event. Like any new rule, it changes the project and the rule counters in a replay. Older players cannot read games that use action 34.

Up to three layers and 72 particle rows share the frame. Earlier active layers finish first. Requests that arrive with no space are dropped in rule order. Multiple firings of the same rule in one tick coalesce. In busy views a backend may also run out of sprite space. The replay inspector counts requests and active layers before rendering. Pause holds simulation time. Restart, level entry and save restoration clear the visual history. A saved trigger never plays twice. Set `PARALLAX_REDUCED_MOTION=1` on desktop or use reduced motion in the browser for a stationary fading mark lasting 30 ticks. Water splash is a decorative effect, independent of water physics and the damage spray.

The values `effect_1` to `effect_16` start effects of your own, see [effects](SYSTEMS.md#effects). They have a budget of 96 particles apart from the presets.
