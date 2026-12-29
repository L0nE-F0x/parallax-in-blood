# Parallax Guest ABI v1

The browser host runs a reviewed Blood game in its own WebAssembly instance. Blood owns the rules and every fixed tick. JavaScript supplies a scene, controls, a clock and a read-only snapshot for rendering. None of the three examples imports a system service or a JS function. The renderer, animation and audio stay in the host.

## Play and verify

[Lantern Vale](vale/game.blood) uses [17 sample placements](vale.json). Move with WASD or arrows and dash through a shadow wisp to clear it. Gather the five fireflies, approach the shrine, then return to the start. The shrine and exit trigger automatically. Each wisp hit costs one of three hearts and grants 1.4 seconds of protection. Dashes last 22 ticks with a 150-tick cooldown. Speed is 5 m/s walking or 18 m/s dashing. Winning adds a time and remaining-health bonus.

[Relay](relay/game.blood) is a second game using the same host. Use [two placements](relay.json), paddle in slot 0 at (0, 6) and orb in slot 2 at (−4, −5). Move left and right. Hold dash for a faster paddle. Return the orb three times to win. A miss ends the round.

[Star Keeper](keeper/game.blood) uses a skinned player and three falling stars. The SDK starter binds the player to ID 1, the stars to kind 3 and the observatory to decorative kind 0. The [four gameplay placements](keeper.json) travel to Blood. The static stage stays in the renderer. [Replay controls](../../BROWSER.md#verify-before-publishing-a-local-build) drive complete wins in Keeper and Relay.

From this directory, with Node 22.7+ and Python 3.11+, run

```sh
node test.mjs
node test_keeper.mjs
node test_replay.mjs
python3 -I -B test_build.py -v
python3 -I -B build.py vale --trust-source --out vale.wasm --verify --test
python3 -I -B build.py relay --trust-source --out relay.wasm --verify --test
python3 -I -B build.py keeper --trust-source --out keeper.wasm --verify --test
```

The Node tests use the packaged modules. The Python commands require the pinned Blood 0.0.26 compiler and a local wasm-ld. Set BLOOD and BLOOD_WASM_LD if needed. The tool can find the adjacent compiler release and rustc's local LLVM linker. Use `--scratch DIR` for a private working directory. Under Git the Linux builder uses Bubblewrap to map only the temporary build directory to writable storage. Elsewhere use a non-Git scratch directory. Verification compares bytes with the checked module. Repeat with the same compiler and linker. The test option runs checks, lint, debug, release and AddressSanitizer tests without verdict caching.

## Build another game

Copy `relay/` into a new directory. Keep its flat package named guest. Supply a default-constructible, flat `@repr(C) pub struct Game`, `priv fn begin(mut s: State) -> bool` and `priv fn update(mut s: State, key: Controls)` in namespace guest. Keep only scalar fields, flat records and fixed arrays in Game. The builder adds [abi.blood](abi.blood.in) and its own workspace in a private copy. Those filenames are reserved. It stages package.blood and up to 63 more regular .blood files, 2 MiB total. Use a new destination.

```sh
python3 -I -B build.py /path/to/my-package --trust-source --out my-game.wasm
```

The CLI prints a JSON receipt with the path, byte count, digest and ABI version. Review every package and module first. Compiler hooks, tests and module initialization execute code. The bounds checks prevent invalid snapshots from reaching the renderer. They cannot enforce a CPU budget or stop a module that loops forever. Keep compilation and module loading out of untrusted project requests. The checked-in ABI is a template to prevent the desktop compiler from trying to resolve game-specific symbols. The builder stages it as abi.blood.

## Use the adapter

```js
import {Guest,initGuest} from './host.js';
const bytes = await (await fetch('./relay.wasm')).arrayBuffer();
const scene = await (await fetch('./relay.json')).json();
const game = new Guest(initGuest(bytes),scene,1);
game.step(1/60,{x:-1,z:0,dash:false,action:false});
console.log(game.tick,game.objects,game.events.splice(0));
game.restart();
game.dispose();
```

Use a local server for the fetch example. Exported standalone HTML embeds the data. Input objects carry unique positive 32-bit IDs, x and z in metres, optional y, yaw in radians and positive uniform scale. The world is Y-up, +X right and −Z north. A zero yaw faces +Z. Kind accepts 1–255 or the names player, firefly, shrine, wisp and rock for 1–5 respectively. For custom games use the numeric `kindId` in snapshots. The project exporter derives it from model slot + 1. Object flags are game-defined. Vale uses bit 0 to hide collected objects and bit 1 to light the shrine.

Call `step(seconds, controls)` with finite nonnegative time, axes x and z in [−1, 1] and boolean dash and action. The adapter caps elapsed time at 250 ms, retains sub-tick taps and runs up to 30 updates at 120 Hz. Blood receives held buttons and rising edges. For a recorded control stream call `step(1/120, controls)` once per tick. Snapshots include initial and current objects, tick, time, status (playing, won, lost), health, score, collected, total, phase and remaining cooldown, dash and invulnerability seconds. Vale phases 0, 1 and 2 mean gathering, ready for the shrine and escaping. Drain `events` each frame. Codes 1–7 become dash, collect, hit, banish, light, win and lose. Codes 8–255 remain numeric.

Restart constructs fresh memory from the original placements and the same seed unless given another unsigned 32-bit seed. A trap or invalid snapshot preserves the last complete tick and requires restart. Call dispose on replacement. The QA-only [pilot](pilot.js) reads snapshots and supplies controls. Its 120-second timeout and sampled visibility graph can reject a playable layout. Check edited gardens manually as well.

## Binary contract

V1 modules are import-free, at most 4 MiB. They export memory, Blood allocation and release, `px_abi`, `px_start` and `px_tick`. The adapter checks export arities, ABI version, strides, allocation and ranges. One 16-byte-aligned allocation holds State followed by the incoming object table. The host reacquires the memory view after calls and rejects shared memory or a returned buffer larger than 64 MiB. Each update either publishes a complete validated tick or invalidates that instance.

The little-endian State prefix contains 12 u32 fields and three f64 timers in declaration order. At byte 72 are 128 Object records of 56 bytes. At byte 7240 are 32 Event records of 32 bytes. Game-private data follows. State may be at most 64 KiB. The provided emit helper drops excess events after 32 per tick. The JS queue retains the most recent 96. Declare every object ID once per snapshot. Keep coordinates and angles within ±100000, positive scale up to 10000 and nonnegative timers up to 100000 seconds.

[Built by ApexForge](https://ame-apexforge.org/)
