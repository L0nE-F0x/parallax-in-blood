# Your own game code

The roles and rules of a scene cover much. For everything else a project can have code: put files into its folder `game/`, and they run 120 times a second together with the roles and rules. The code is written in Blood. You need no other file, no import and no build setup.

1. Write `game/game.blood`, for example pattern 1 below.
2. Call `project_code` with `action=build`, or run `python3 tools/game_code.py build PROJECT --cache FOLDER`. It checks the code, runs its tests and builds the game: the first time in about half a minute, later in seconds. Errors come back with file and line.
3. Call `project_playtest` or `project_replay`. They run the game with the code. If the code stops the game, they say where, in which tick and why.

Studio, the desktop player, exported games and the browser all play the same run: the same keys give the same game, bit for bit. After a change of the code, build again. Until then nothing starts it.

### Edit, test and recover over MCP

* Start with `project_code` and `action=read`. Keep the returned `code` hash for the next write, build or restore. Omit it on a first write when the project has no code. Use the returned `revision` for scene edits and exports. Changing the rules makes an earlier playtest out of date.
* A write returns `before` if it changed the files. To undo it, call `project_code` with `action=restore`, the current `code` and that token as `token`. A damaged snapshot leaves your files alone. Run `action=read` to see earlier tokens.
* If the build is missing or has changed, replay and export stop. Read the code and run `action=build` again if you trust the source. An old cache may need this once after an SDK update. A broken game can still be edited. `project_check` reports bad source files without running them. It skips `unwinnable` and `never_happens` because your code can change what is possible.
* A warning with `verify_code:true` means the scene leaves something to the script. For example, a level with no win rule can still win through `w.win()`. A door can open through `w.open(id,true)`. Prove the path with `project_replay` and supply the same `replay` with `status:"won"` to `project_export`. A warning alone does not show that a game can be won.

## Blood in two minutes

* A file starts with `namespace game`. All files of the folder see each other.
* `let n=3` makes a variable, and `n+=1` changes it. A line is a statement, no semicolon needed.
* Numbers have a type: `i32` and `i64` are whole, `u32` and `u64` whole and never negative, `f64` has decimals. Nothing converts by itself: write `n.to_f64()`. Where the type is not clear, write `0u32`, `let n:i32 = 0` or `let sum:f64 = 0.0`.
* `if a>1 && !b { } else { }`, `while a { }`, `for i in 0u64..10 { }`, `for t in list { }`. `if` also gives a value: `let speed=if far { 5.0 } else { 2.0 }`.
* A list is `Vec<i32>`, empty `[]`, with `push(x)`, `len()` and `list[i]`. Indexes are `u64` and count from 0. A table is `Map<i32,i32>`, empty `Map.new()`, with `insert(key,value)` and `get(key)`.
* A function that changes what it gets says `mut`, and so does the call: `fn grow(mut g:Game)` and `grow(mut g)`. Calls on `w`, such as `w.step(keys)`, do not need it.
* What may be missing is an `Option`: `let t=w.thing(7) ?? return` leaves the function when there is no thing 7, and `if w.thing(7) is .Some(t) { }` goes on with `t`. `list.remove(0) ?? return` works the same way.
* `let _=` in front of a call says that you do not need its answer.
* These stop the game with a message: an index outside of the list, a whole number that gets too large for its type or below 0 for `u32` and `u64`, a division by 0, and an endless loop. Converting stops nothing: `(-1i32).to_u64()` is a huge number.

## The game

`Game` is what your code remembers. Every field has a default, and it may hold numbers, text, lists, tables and other structs with `@derive(bind.Pack)`, at most 64 KB. It is part of every save. `tick` runs in every tick and calls `w.step(keys)` once: this moves everything and applies the rules. What you do before it counts in this tick already, and after it you see what has happened.

`keys` has `x` and `z` from -100 to 100, `dash`, `action` and `jump` while they are held, and `dash_pressed`, `action_pressed` and `jump_pressed` in the first tick. With a camera that the player turns, `looking` is true, and `turn` and `tilt` are the direction of the look in degrees, `tilt` upwards. `keys.pick` is a **request**. It names an offer from 1 to 31 on the first tick of a press and is zero while the same choice stays held. The offers are numbered in rule order, including other zones and the bag. You can set `keys.pick=0` before `w.step(keys)` to decline it. The engine checks the zone, stock and effect again when it processes the request.

To reward a purchase, check `w.happened(play.EVENT_BUY,0)` **after** `w.step(keys)`. The event ID is the one-based row in the full rule list. It can differ from the offer number. A save remembers a held press. Continuing with the same button held does not spend again.

```blood
pub fn tick(mut w:play.World, mut g:Game, keys:play.Keys) {
    w.step(keys)
    if keys.pick==1 && w.happened(play.EVENT_BUY,0) { w.add_score(7) }
}
```


Metres and seconds, +x is right, -z is away from the camera, y is up. Angles are in degrees: 0 looks along +z, 90 along +x.

| Ask `w` | |
|---|---|
| `player()` | the player as a `play.Thing`: `id role x y z yaw health value here template` |
| `thing(id)`, `here(id)` | one thing, and whether it is in the game now |
| `things(play.ENEMY)`, `near(x,z,radius)` | lists of things. Roles: `PICKUP GOAL HAZARD ENEMY WALL DOOR KEY SWITCH CHECKPOINT SPAWNER TURRET POWER CRATE ZONE SHOT PLATFORM ALLY` |
| `ground(x,z)` | height of the ground in metres: the hills of a large world and the hollows of streams. `put` and `spawn` take heights from 0, so add it |
| `scenery(x,z,radius)` | the solid scenery of a large world up to 64 m around a place, such as trunks and walls: `id x y z radius tall` |
| `happened(play.EVENT_HIT,id)` | in this tick, to this thing, or to any with 0. Events: `DASH COLLECT HIT DEFEAT PRESS WIN LOSE SHOOT JUMP LAND OPEN CHECKPOINT KEY POWER SPAWN SPARK MESSAGE PUSH RESPAWN BUY`. `BUY` has the index of the rule plus 1 as its ID. A hit on the player has the ID of who did it. `events()` is the list of all in this tick, with `code` and `id` |
| `tick()`, `seconds()`, `every(120)` | time since the start. `every(120)` is true once a second |
| `velocity()`, `on_ground()` | of the player |
| `get(play.PLAYER_JUMP)` | a number of the player, in the units of the scene settings |
| `state()` | everything else, see PLAY.md section 8 |

| Tell `w` | |
|---|---|
| `walk(id,x,z,speed)` | one tick of walking there, along walls. True when it has arrived. Give the thing motion `still` |
| `put(id,x,y,z)`, `face(id,x,z,degrees)` | move at once, or turn toward a place |
| `push(x,y,z)` | the velocity of the player, in metres a second. Walking slows the sideways part down again, with the setting `accel` 100 at once |
| `hurt(id,amount,by)`, `heal(amount)` | `by` is an ID or 0. `heal` is for the player |
| `spawn(template,x,y,z)`, `remove(id)` | a copy of a component with the flag `template`. The answer is its ID, or 0 when the world is full |
| `shoot(template,by,x,z)` | a copy of a `shot` flies from `by` toward a place |
| `show(id,on)`, `open(id,on)` | placements and doors |
| `say(number)` | a text of the scene, 6 to 31 |
| `sound(number,id)`, `music(number)` | play a cue of the project at a thing, or for the player with 0, and change the music. The numbers are those of the rule actions, see PLAY.md section 15 |
| `add_score(points)`, `set(play.PLAYER_SPEED,55)`, `win()`, `lose()` | |
| `random()` | 0 up to 1, the same in every run with the same seed |

`play.metres(a,b)` is the distance of two things, `play.angle(x,z)` the direction of a step, and `play.along(degrees,metres)` that step again.

### In a large world

`w.step(keys)`, `walk`, `ground` and `scenery` know the whole world with its hills. What acts in the squares is in `near` and `things` while it is awake, with the ID it has in the world, and `walk` keeps it on the ground. The game loads squares as it goes. Within 32 metres of the player everything is always there. If your code asks for a place farther away whose square is missing, the answer is flat and empty land for the moment. Then the whole tick is undone, with everything in `Game`, and runs again once the square has loaded. So the result is always the right one, but code must not stop at a height of 0 or an empty list, and it should not ask for far places in every tick, or players wait.

Three more functions are possible, and each may be left out:

* `pub fn begin(mut w:play.World,mut g:Game,level:u32)` runs once, before the first tick. In a large world the game stands on its hills by then.
* `pub fn progress(g:Game) -> i64`: a larger number says that this run is closer to the goal. It is there for the test player, which does not use it yet.
* `pub fn likeness(g:Game) -> u64` lets the test player distinguish runs that look the same from controls, score and time alone. Give two similar runs the same number. This runs under the same work limit as a tick.

## Carrying progress into another level

`Game` lives for the whole run. `begin` receives the number of the level, starting at 1. Your project can use it to keep an ability, count visits or reset a temporary counter. The common rules already handle health, lives, inventory and the running score. Only add the new points you earned.

```blood
namespace game

@derive(bind.Pack)
pub struct Game { pub stamps:Vec<u32> = [] }

pub fn begin(mut w:play.World,mut g:Game,level:u32) {
    g.stamps.push(level)
    w.add_score(level.to_i32()*10+g.stamps.len().to_i32())
}

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) { w.step(keys) }
```

This adds 11, 22 and 33 points on entering the first three levels. Win level one to carry its first stamp to level two. **Retry level** starts again with the stamps you had just before entering. **Continue** resumes the saved tick and keeps the current stamps. Neither awards a second copy. Opening an isolated level for editing gives you a fresh Game with no earlier wins. The single-level agent preview numbers that isolated scene 1. For a real transition, play the full project.

After `project_code` builds your files, call `project_replay` with `plan.levels` and a list of step sequences. Check `level`, `score`, `ticks` and `digest`. Request `"inspect":{"card_after":1}` on a run that wins level one to test [restoring at the next level](INSPECT.md#continue-at-a-level-card). Add `"host":"both"` to compare the native and browser saves, final result and restart. Ask for `1-card` and `2-0` to see the change. Give the same controls and a required ending or minimum score to `project_export` as `replay`. The check uses seed 1 and runs the project's compiled rules. A failed check leaves the previous build in place.

## Keeping earlier saves after a change

Look at `project_code` with `action=read` before changing a packed type. Write down `save_format.version`, `layout` and any `previous_layout`. You can also find them in `project_inspect.code.save_format`. The default version is 0. Changes inside functions keep the type identifier. Changing the text of a packed declaration, even its field order or whitespace, can change it. The older reader sometimes counted the next function after a one-line type. A version 0 build accepts its earlier identifier too.

To add tickets to the stamps example, keep its `begin` and `tick`. Replace the old type with the declarations below. The two layout numbers are for the example exactly as printed above. Use the values recorded for **your** build. The earlier type describes the fields on disk, in order.

```blood
pub const SAVE_VERSION:u32 = 1
@derive(bind.Pack)
priv struct Earlier { stamps:Vec<u32> = [] }

@derive(bind.Pack)
pub struct Game { pub stamps:Vec<u32> = [], pub tickets:i32 = 8 }

pub fn migrate(version:u32,layout:u32,data:Vec<u8>) -> Option<Game> {
    if version!=0 || (layout!=3720631111 && layout!=2985720275) { return .None }
    let old=saved_as<Earlier>(data) ?? return .None
    if old.stamps.len()>12 { return .None }
    .Some(Game { stamps:old.stamps.clone(),tickets:8 })
}
```

Declare `SAVE_VERSION` once on its own line, from 1 to 4294967295. Raise it only when you mean to support a conversion. Return `.None` for unknown data. `saved_as` checks the bytes and rejects extra data. Check ranges and relationships yourself. Keep this function deterministic. A later level needs two conversions, one for Retry and one for Continue. Both must succeed. The engine refuses newer versions, changed layouts at the same version, missing conversions and results larger than 65,536 bytes.

This handles changes to `Game` with the **same playable scene data**. Editing a level can still invalidate its saves. Keep a copy of the old save. Test Continue and Retry separately against an uninterrupted run of the new build. Loading leaves the file alone. The next save uses the new format, which an older build will refuse.

## Ten patterns

Each is a whole `game/game.blood`. A test builds and plays every one of them.

**1. The smallest game.** Roles and rules do everything.

```blood
namespace game

@derive(bind.Pack)
pub struct Game { pub nothing:bool = false }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
}
```

**2. Remember something.** Three defeats in a row without a hit give points and health.

```blood
namespace game

@derive(bind.Pack)
pub struct Game { pub row:i32 = 0 }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    for e in w.events() { if e.code==play.EVENT_DEFEAT { g.row+=1 } }
    if w.happened(play.EVENT_HIT,0) { g.row=0 }
    if g.row<3 { return }
    g.row=0
    w.add_score(50)
    w.heal(1)
}
```

**3. Change the controls.** Every dash costs breath, and without breath there is no dash.

```blood
namespace game

@derive(bind.Pack)
pub struct Game { pub breath:f64 = 1.0 }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    let now=keys
    if keys.dash_pressed {
        if g.breath>=0.4 { g.breath-=0.4 } else { now.dash=false }
    } else if g.breath<1.0 {
        g.breath+=0.25/120.0
    }
    w.step(now)
}
```

**4. Time and chance.** Every ten seconds a larger wave comes, each guest at a random place. Component 9 is an enemy with the flag `template`.

```blood
namespace game

@derive(bind.Pack)
pub struct Game { pub wave:i32 = 0 }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    if !w.every(1200) { return }
    g.wave+=1
    let me=w.player()
    for _ in 0i32..g.wave+1 {
        let (x,z)=play.along(w.random()*360.0,8.0)
        let _=w.spawn(9,me.x+x,0.0,me.z+z)
    }
}
```

**5. Move things on a path of your own.** Placement 2 flies a figure of eight. Take a thing with motion `still`.

```blood
namespace game

@derive(bind.Pack)
pub struct Game { pub nothing:bool = false }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    let (side,_)=play.along(w.seconds()*60.0,6.0)
    let (wave,_)=play.along(w.seconds()*120.0,3.0)
    let _=w.put(2,side,1.5,wave)
    w.step(keys)
}
```

**6. A pack that surrounds the player.** All enemies share a ring around the player and take turns: one stops and warns, leaps to where the player was, and goes back. Give the enemies motion `still`.

```blood
namespace game

priv const RING:f64 = 3.5               // metres
priv const WARN:u32 = 60                // ticks
priv const LEAP:u32 = 40

@derive(bind.Pack)
pub struct Game {
    pub hunter:i32 = 0                  // whose turn it is
    pub since:u32 = 0
    pub to_x:f64 = 0.0
    pub to_z:f64 = 0.0
}

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    let me=w.player()
    let pack=w.things(play.ENEMY)
    if pack.is_empty() { return }
    if !w.here(g.hunter) || g.since>WARN+LEAP {
        g.since=0
        g.hunter=pack[(w.random()*pack.len().to_f64()).to_u64()].id
    }
    for t in pack {
        if t.id==g.hunter { hunt(mut w,mut g,t,me) } else { circle(mut w,pack,t,me) }
    }
}

/// Halfway between the two neighbours on the ring, and a little on, so that the pack circles.
priv fn circle(mut w:play.World,pack:Vec<play.Thing>,t:play.Thing,me:play.Thing) {
    let mine=play.angle(t.x-me.x,t.z-me.z)
    let ahead:f64 = 360.0
    let behind:f64 = 360.0
    for o in pack {
        if o.id==t.id { continue }
        let way=(play.angle(o.x-me.x,o.z-me.z)-mine+360.0)%360.0
        ahead=std.num.min(ahead,way)
        behind=std.num.min(behind,360.0-way)
    }
    // Along the ring and never straight through the player.
    let turn=std.num.clamp((ahead-behind)/2.0,-30.0,30.0)+8.0
    let (x,z)=play.along(mine+turn,RING)
    let _=w.walk(t.id,me.x+x,me.z+z,4.0)
    let _=w.face(t.id,me.x,me.z,6.0)
}

priv fn hunt(mut w:play.World,mut g:Game,t:play.Thing,me:play.Thing) {
    g.since+=1
    if g.since<WARN {
        g.to_x=me.x
        g.to_z=me.z
        let _=w.face(t.id,me.x,me.z,6.0)
    } else {
        let _=w.walk(t.id,g.to_x,g.to_z,11.0)   // touching the player hurts, as always
    }
}
```

**7. A second jump and a hook.** With `action` held, the player is pulled to the nearest crate in front.

```blood
namespace game

@derive(bind.Pack)
pub struct Game { pub jumps:i32 = 0, pub hook:i32 = 0 }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    let stood=w.on_ground()     // before the step, or the first press would use up both jumps
    w.step(keys)
    let (x,y,z)=w.velocity()
    if stood { g.jumps=0 } else if keys.jump_pressed && g.jumps<1 {
        g.jumps+=1
        let _=w.push(x,8.0,z)
    }
    let me=w.player()
    if keys.action_pressed { g.hook=crate_ahead(w,me) }
    if !keys.action { g.hook=0 }
    let to=w.thing(g.hook) ?? return
    if play.metres(me,to)<1.5 { return }
    let (pull_x,pull_z)=play.along(play.angle(to.x-me.x,to.z-me.z),14.0)
    let _=w.push(pull_x,if to.y>me.y { 6.0 } else { y },pull_z)
}

priv fn crate_ahead(w:play.World,me:play.Thing) -> i32 {
    let best=0i32
    let nearest=12.0
    for t in w.near(me.x,me.z,nearest) {
        let away=(play.angle(t.x-me.x,t.z-me.z)-me.yaw).abs()
        let ahead=away<40.0 || away>320.0
        if t.role==play.CRATE && ahead && play.metres(me,t)<nearest {
            best=t.id
            nearest=play.metres(me,t)
        }
    }
    best
}
```

**8. An inventory with crafting.** Pickups with value 1 are wood and with value 2 stone. Beside placement 5, a workbench, `action` turns two wood and one stone into an axe, and the axe opens door 6.

```blood
namespace game

priv const WOOD:i32 = 1
priv const STONE:i32 = 2
priv const AXE:i32 = 3

@derive(bind.Pack)
pub struct Game { pub bag:Map<i32,i32> = Map.new() }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    for e in w.events() {
        if e.code!=play.EVENT_COLLECT { continue }
        if w.thing(e.id.to_i32()) is .Some(t) { put_in(mut g,t.value,1) }
    }
    if !keys.action_pressed || !close(w,5) { return }
    if count(g,WOOD)>=2 && count(g,STONE)>=1 {
        put_in(mut g,WOOD,-2)
        put_in(mut g,STONE,-1)
        put_in(mut g,AXE,1)
    }
    if count(g,AXE)>0 { let _=w.open(6,true) }
}

priv fn count(g:Game,what:i32) -> i32 { g.bag.get(what) ?? 0 }
priv fn put_in(mut g:Game,what:i32,n:i32) { let _=g.bag.insert(what,count(g,what)+n) }

priv fn close(w:play.World,id:i32) -> bool {
    if w.thing(id) is .Some(t) { play.metres(w.player(),t)<2.0 } else { false }
}

test "things add up and are used up" {
    let g=Game {}
    put_in(mut g,WOOD,3)
    put_in(mut g,WOOD,-2)
    assert count(g,WOOD)==1 && count(g,STONE)==0
}
```

**9. An own goal.** Stand in zone 4 for five seconds to win. `begin` runs once before the first tick.

```blood
namespace game

@derive(bind.Pack)
pub struct Game { pub held:u32 = 0 }

pub fn begin(mut w:play.World,mut g:Game,level:u32) {
    g.held=0
    let _=w.set(play.PLAYER_SPEED,40+level.to_i32()*5)
}

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    let zone=w.thing(4) ?? return
    if play.metres(w.player(),zone)<1.0 { g.held+=1 } else { g.held=0 }
    if g.held==600 { w.win() }
}
```

**10. More work in a tick.** The default allowance is 20 microseconds of estimated work. If yours needs more, say how much, up to 1000. Try both exports on your target devices. Actual time depends on the machine.

```blood
namespace game

pub const TICK_LIMIT:u32 = 200

@derive(bind.Pack)
pub struct Game { pub crowded:i32 = 0 }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    g.crowded=0
    for a in w.things(play.ENEMY) {
        for b in w.things(play.ENEMY) { if a.id<b.id && play.metres(a,b)<1.0 { g.crowded+=1 } }
    }
}
```

## Finding mistakes

* With a trusted build, [inspect a replay](INSPECT.md#inspect-custom-blood-code) around the tick in question. On one level, `inspect.rows` includes damage from `w.hurt` and the first change to the packed `Game` in each tick. Use `compare` to find the first difference between two plans or `resume_at` to check a save and continuation.

* `test "name" { assert 1+1==2 }` in any file of `game/` runs with every build. Pattern 8 has one.
* `let _=dbg(g.row)` prints nothing in the finished game. When the code stops the game, the tools run it once more and send these lines along, the last 20.
* The test player finds its way by the roles and rules of the scene. It does not know a goal that only your code knows, so prove such a goal with a plan for `project_replay`.

## Limits

* At most 64 regular Blood files directly in `game/`, together 1 MB, with names such as `my_enemies.blood`. Keep folders and links out of `game/`. Other plain files such as notes stay there and do not count toward these limits.
* `Game` keeps at most 64 KB. Keep the same packed types, or [convert the previous version](#keeping-earlier-saves-after-a-change).
* Games have 1 to 12 levels. To test a carried Game, use the whole route, including the earlier levels.
* Models, menus, the HUD, the camera and shaders cannot be changed by code yet.

## What the code can and cannot do to a computer

The code gets no files, no network, no other programs and no C. The compiler enforces this, and tests try to get around it. On the desktop the game runs in a process of its own: on Linux with at most 1 GB of memory, and with a limit for the work in one tick. A mistake ends that process and never Studio.

New browser exports also stop a runaway game. Each tick starts with 1,000,000 steps plus 32,000 per unit of `TICK_LIMIT`. Entering a function or a loop costs one step, including the engine's own work. Other calls from the page, such as starting or loading, get 50 million each. The desktop uses Blood's own cost estimate. Neither limit guarantees a frame time. If the page reports that the game code took too long, the last save remains available. Check for loops that never finish before increasing the limit.

Build only code from people you trust.

* The real time, functions for other programs and memory by its number (`perf`, `@export`, `std.hot`) are refused by a search of the text, not by the compiler.
* Older exports keep their original behaviour. Rebuild and export again to get the browser limit.
* The memory limit does not exist on macOS and Windows. None of this was tried there yet.
