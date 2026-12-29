# Skeletal animation in Parallax for browsers

There are two runtimes here. New games use the first.

- **Any character, on the GPU.** `loadModel` in `model.js` reads every model a
  scene can hold and returns `{children, bounds, dispose, rig}`. `rig` is null
  for a prop. `Cast` in `cast.js` poses objects by id and `Palette` in
  `palette.js` puts the joints on the GPU. Rules, limits and clip names are in
  [the animation guide](../../ANIMATION.md). The desktop reads files the same way.
- **The fox and keeper actors.** `actors.js` and `skin.js`, used by the Vale and
  Star Keeper pages, pose on the CPU and return scene nodes. The rest of this
  page describes them.

```js
import {loadModel} from './model.js';
import {Cast} from './cast.js';
const model=await loadModel(bytes),cast=new Cast(128);
cast.add(slot,model.rig);
// Each tick: object id, clip 0-7, ticks in it, speed in mm/s, height in metres.
cast.pose(slot,id,1,ticks,3200,1.7);
cast.end();              // forget objects that were not posed
cast.row(id);            // the palette row to write into the instance data, or -1
```

A WebGL 2 host adds `skinVertex` to its vertex shader, calls `bend(position,
normal)`, and binds `attach` and `rows` for each mesh. `browser/play/stage.js`
is the example to copy.

Lantern Vale uses an original skinned fox facing +Z, standing at Y = 0. Its
undeformed height is 1.4645 m. The generated asset has 30 joints, 4,707
vertices, 9,084 triangles and five motion clips. Of these vertices, 586
carry more than one nonzero weight. The chest, legs, ears, plume and scarf
share motion between adjacent bones.

Star Keeper uses the same rig, clip timings and topology. Its body, outfit
and mask span three mesh nodes and five primitives. The silk scarf and
ribbons share an embroidered star texture. The clasp has a separate
engraved dial. To play the textured version, use a fresh project name
from the SDK root.

```sh
python3 -IB tools/px.py new ../SkyWatcher --template keeper
python3 -IB tools/px.py web ../SkyWatcher --out ../SkyWatcher.html --replay browser/guest/keeper-run.json
```

Open the resulting HTML in Chrome. The menu shows the scarf moving in
close-up. Press Enter, steer with the arrows and dash with Space. Press F3
to see the active backend. Existing projects keep their pinned characters.

The native Studio preview uses one base-colour atlas for both characters.
New `fox-idle.glb` proxies embed sampled joint palettes for all five motions.
The native preview shares the pose across placements and omits the
embroidered details. To regenerate the proxy in a new file, run
`node browser/skin/proxy.mjs browser/skin ../fox-idle.glb` from the SDK root.
The browser exporter strips the native motion cache only on an exact match
to the bundled proxy. The project file stays intact.

## Check material maps

The WebGL 2 Play stage reads base colour, normal, packed surface and
emissive textures on characters and static props. It uses sRGB for colour and
emission, linear data for the other two. The packed channels are red
for ambient occlusion, green for roughness and blue for metal. Supply
the same image for occlusion and metallic roughness to enable occlusion.
The static reader rejects a separate occlusion image at preflight. Older
animated characters can keep a separate image, which has no effect.
The normal follows UV set zero on the posed mesh. Degenerate UVs
keep the original surface normal.
Explicit roughness and metal overrides on a project slot replace the
corresponding sampled values, including a setting of zero.

The shared loader budgets up to 32 distinct images and 16,777,216
uploaded pixels per GLB, each image up to 4096 × 4096. A single texture
used as colour and data decodes once and costs two uploads. The device
may impose a lower limit. A failed upload releases the new textures in
that batch and reports the dimensions. The player rebuilds those uploads
from the decoded images after WebGL context loss.
Call the model's `dispose()` after the last draw and once no recovery
can need its images. The older gallery and CPU actor examples still use
their base colour materials.

With Node, Playwright, Chrome and the command-line tools built, run
the following from the source root. The last command also loses and
restores the WebGL context, redraws the final pose and checks every pixel
and the material texture count.

```sh
node browser/crew/test.mjs
node browser/skin/test_character.mjs
bin/character pack tools/rigs/tinker.glb tinker.pxc
bin/cast_view strip tinker.pxc tinker.ppm --stage --focus 0 .96 0 11 attack 20 1.09 0 12 24 36 48 61 73 79
node browser/skin/sheet.cjs proof tools/rigs/tinker.glb --recover --strip --stage --focus 0 .96 0 11 attack 20 1.09 0 12 24 36 48 61 73 79
```

To exercise the slot override shader, run
`node browser/skin/sheet.cjs proof/checks --materials` in a fresh output
folder. This uses the kit's original `tools/rigs/tinker.glb` and in-memory
copies with one map removed. Chrome needs a WebGL 2 driver with
`WEBGL_lose_context`. Set `PARALLAX_CHROME` to the browser executable and
`PARALLAX_PLAYWRIGHT` to the Node package directory if needed.

The test compares four punch poses. Removing the normal map must visibly
change the strip. With the packed surface removed, the same pixels must
return only when both overrides apply (roughness 7, metal 0). Texture
counts and context recovery must pass too. A one-pixel fixture checks
rollback for an oversized descriptor and a simulated out-of-memory error,
then retries with a shared texture. No fixed GPU hash is required.

Tinker's brass has shallow rivets and changing polished highlights over
the punch. Compare `proof/tinker-strip-chrome.png` to `tinker.ppm`.

## Add the fox to a scene

```js
import {createFox} from './fox.js';
const fox = await createFox(await (await fetch('./fox.glb')).arrayBuffer());
scene.add(fox.root);
fox.root.position.set(2, 0, 4);
fox.root.rotation.y = Math.PI / 2;
fox.pose(0, 0, 'idle');
fox.pose(1 / 60, 5, 'move');
// Render as usual. When leaving the level, call fox.dispose().
```

The example assumes an HTTP origin. The offline game receives the same
GLB bytes embedded in the exported HTML. Use one actor per character.
Pass elapsed seconds and speed in metres per second each frame. The
controller integrates distance for a 1.35 m stride up to 5 m/s, with
250 ms maximum per update. A decreasing clock resets movement phase.
Use `idle` and `move` for locomotion. Hold `dash` for 0.2 s, `hurt` for
0.35 s or `cheer` to loop a victory hop. The two short reactions start
on entry and fade into locomotion at the end. Gameplay owns translation,
turning and collision.

## Bind actions on another character

Use `loadActor(bytes, animations)` in the browser. Supply a supported GLB as
an ArrayBuffer or Uint8Array. Match each action to the exact name in the
GLB, including capitals and spaces. Only `idle` is required.

```js
import {loadActor} from './actors.js';
const actor = await loadActor(bytes, {
  idle:'Look around', move:'Trot', dash:'Burst', hurt:'Flinch', cheer:'Celebrate'
});
scene.add(actor.root);
actor.pose(0, 0, 'idle');
actor.pose(1 / 60, 5, 'move');
actor.dispose();
```

The example assumes matching named clips. A prop with just a `Sway` clip
can use `{idle:'Sway'}`. Omitted actions use the available movement or
idle clip. Invalid keys, empty names and missing clip references throw
during construction. Each actor owns its pose arrays and local clock.
Create separate actors to play independent poses.

For geometry inspection in Node, use synchronous `createActor` with the same
arguments. It checks image headers and snapshots the embedded image bytes.
Call `await actor.prepareTextures()` before rendering a textured actor.
The async `loadActor` above includes this step and cleans up on failure.

The same stride, timing units and movement speed cap apply as for the
fox. One movement loop is one stride, regardless of clip length. The
controller fades into full movement by 2 m/s. Pass nonnegative speed
and the current action each frame. Holding `dash` or `hurt` plays a
reaction once. Return to locomotion before triggering it again.
Use the lower-level sampler below for other timing policies.

Author in metres, +Y up and +Z forward. A single primitive retains its
original mesh root. A multi-part character has a group root. Use
`actor.parts` to get the ordered mesh array in either case. Place the
whole actor using `actor.root`. Both `actor.bounds` and
`actor.root.bounds` describe its bind pose with `min`, `max`, `center` and
X-axis `width`. To fit a Studio placement, divide target height by
`max[1] - min[1]` after checking it is positive. Translate the root by
`[-center[0], -min[1], -center[2]]` inside a parent node and apply
world scale, yaw and position to that parent. The bounds stay fixed
as the character moves.

## Drive a different rig

```js
import {loadSkin} from './skin.js';
const actor = loadSkin(bytes);
await actor.prepareTextures();
scene.add(actor.root);
const duration = actor.clips.get('swing');
actor.pose([{clip:'swing', time:duration/2, loop:false, mix:0.75}]);
actor.pose([]);  // Return to bind pose
actor.dispose();
```

`clips` maps names to seconds. Supply at most eight layers in order.
Each samples from the rest transforms, then blends into the previous
result. Defaults are time zero, looping enabled and full weight.
Translation and scale interpolate linearly. Quaternion interpolation
follows the shortest arc. A non-looping track holds its final key.
Each call evaluates the hierarchy once, multiplies joint world matrices
by the inverse bind matrices, and skins positions and normals on the CPU.
The ordered `bindings` array exposes each mesh, bind data and palette
for pose baking. Treat these as read-only views. Matrix arrays change
in place on each new pose. Each part retains its vertex arrays and
increments its geometry version in sync. Disposing detaches the actor
and closes all decoded images. The renderer owns GPU resources.

## Supported GLB subset

- One self-contained glTF 2 binary up to 8 MiB with up to 1 MiB of JSON,
  one embedded buffer, up to 16 skinned mesh nodes and 32 indexed triangle
  primitives combined. All mesh nodes must be skinned. Several nodes can
  share a palette, or use distinct palettes in the same hierarchy.
  No extensions, sparse accessors, morphs or external resources.
- Up to 65,535 vertices and 65,536 triangles per character. Float32 positions and
  normals, four unsigned byte or unsigned short joint indices, four float
  or normalized unsigned byte or unsigned short weights per vertex.
  Supply the weights within 0.01 of unity. Optional RGB or RGBA
  vertex colours and UVs use floats or normalized unsigned byte or short
  channels. Repeated primitives also count against geometry budgets.
- Each primitive has an opaque material. Optional base-colour, metallic
  and roughness factors combine with vertex colours and the sRGB
  base-colour map. Alpha is ignored. Use `TEXCOORD_0`, with repeat wrapping
  and SDK filtering. `emissiveFactor` glows in all browser renderers. No other maps. At most eight
  embedded PNG or JPEG images per character. At most 4,096 pixels per axis
  and 8,388,608 pixels total. Repeated image references decode only once.
  A damaged compressed payload may fail when the browser decodes it.
- One active scene containing every node. Up to 128 nodes and 96 joints per skin,
  with translation, unit quaternion and positive scale, plus a float
  inverse bind matrix for each joint. At most 64 named clips with
  LINEAR or STEP translation, rotation or scale channels. Use ascending
  nonnegative times, at most 4,096 keys per channel and 100,000 overall.
- Bounds violations, invalid joints and weights, unsupported channels
  and invalid sample requests throw. Keep the last good pose and surface
  the error in the host. Collision and the simulation never depend on
  these vertices.

## Rebuild and inspect

From this directory use Node 22.7+ and run `node test.mjs`. This compares
the checked-in GLB to a fresh in-memory build, samples every clip, checks
a separate two-joint fixture, exercises failures and compares locomotion
at 30 and 120 updates per second. Run `node test_actors.mjs` to verify
clip remapping, timing and idle-only playback. Run `node test_parts.mjs`
to compare the single and multiple mesh poses, validation and image
ownership. Use `node generate.mjs` or `node generate.mjs --keeper` only to
replace the adjacent `fox.glb` or `keeper.glb` respectively.

From the SDK root with Chrome and Playwright installed, run the checks
below on a new export. These use controlled frame times, real keyboard
input and actual browser image decoding. WebGPU requires a compatible device.

```sh
KEEPER_SILK=1 node browser/checks/keeper.cjs ../SkyWatcher.html ../KeeperGL webgl2
KEEPER_SILK=1 node browser/checks/keeper.cjs ../SkyWatcher.html ../KeeperGPU webgpu
```

For offline inspection, import `keeper.glb` in Blender, select one of the
five armature actions and enable material preview to examine the texture.

[Built by ApexForge](https://ame-apexforge.org/)
