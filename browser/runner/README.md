# Parallax runner module

The trusted gameplay module runs the three-lane runner in Blood. The same Blood package builds for native tests and as a freestanding `wasm32-unknown-unknown` cdylib. The shipped Wasm has no system, JavaScript or WASI imports. Browser builds can use the prebuilt bytes without running a compiler or trusting project-provided code.

## Build and test

Use Node 22.7+ and Python 3.11+. From this directory run

```sh
node test.mjs
python3 -I -B build.py --verify --test
```

The first command exercises the packaged module. The second needs the pinned Blood 0.0.26 release and a local `wasm-ld`. Set `BLOOD` and `BLOOD_WASM_LD` if needed. The build checks the adjacent compiler release and PATH and recognizes the LLVM wasm linker in a local Rust toolchain. Use `--scratch DIR` for an existing private scratch path. Blood refuses caches inside Git. On this Linux laptop Bubblewrap remaps the temporary build directory to a writable private path and keeps the rest read-only. Other environments can use a scratch location outside Git. No compilation is needed for play.

Run `python3 -I -B build.py` to replace the bundled module after a successful fresh build and smoke test. Add `--test` to check, lint, and run debug, release and ASan tests with verdict caching disabled. Add `--reference ../../../Parallax/AgentTrial/Projects/Railrift/web` on the original machine to compare the exact state and events of 20 controlled three-minute runs against the original JS game. Only the test decodes legacy marker names. The build flag `--verify` compares bytes and leaves the shipped module untouched. A different linker can emit different bytes, so repeat the comparison with the same toolchain.

## Consumer

```js
import {initRunner,Run} from './sim.js';
initRunner(await (await fetch('./runner.wasm')).arrayBuffer());
const run = new Run([
  {id:1, group:'Track/Launch', x:0, z:0, kind:'shield', guide:true},
  {id:2, group:'Track/Bridge', x:0, z:0, kind:'gate', guide:true},
  {id:3, group:'Track/Bridge', x:3, z:0, kind:'train', guide:false}
],42);
run.input('slide');
run.step(1/60);
console.log(run.tick,run.distance,run.events.splice(0));
run.dispose();
```

Every run has independent Wasm memory. Initialization takes either module bytes or a compiled WebAssembly.Module, including bytes embedded in local HTML. A single aligned allocation holds all state and both input tables. The host checks ABI strides and refreshes DataViews on memory growth. JS publishes the position and score snapshot, entities in stable creation order, upcoming rows and a 96-event queue. Treat the snapshot as read-only. The simulation advances in fixed 120 Hz steps with a cap of 250 ms per call. A terminal collision freezes it until the host constructs a new run. Call `dispose()` on replacement. No host callbacks, timers or random sources run from the module.

Each of 2–256 sections is identified by a `Track/<section>` group of letters, digits and underscores. Launch comes first. Other sections retain their first-seen order, with Chicane and Skyhook delayed until 700 m where alternatives exist. The module samples and mirrors sections deterministically. Each course has up to 4096 rows. Rows descend in Z by 4–8 editor metres, scaling to 40–80 running metres. Marker IDs are unique positive 32-bit integers. X is −3, 0 or 3, one marker per lane. Each row needs exactly one guide. Use `coin`, `shield`, `double`, `magnet`, `gate`, `barrier` or `train`. A pickup requires guide status and a train cannot guide. Cosmetic changes to names and mesh slots leave gameplay unchanged. Invalid courses throw before a round starts.
