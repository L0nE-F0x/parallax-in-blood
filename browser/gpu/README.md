# Parallax WebGPU backend

The gallery, Railrift, Lantern Vale and custom Blood games such as Relay use the [display adapter](../host/display.js). Add `?backend=webgpu` to an exported player URL to request WebGPU or `?backend=webgl2` to force WebGL 2. Railrift defaults to WebGL 2. Check the active backend in the gallery footer or press **F3** during a run. Browser and device support determine which renderer actually starts.

When startup fails, the host attempts WebGL 2. Losing the WebGPU device in Railrift pauses the run, replaces the drawing canvas and recreates the renderer with WebGL 2. Press **Enter** to resume once the paused screen appears. If neither graphics API is available, the player shows a startup error.

If the browser returns a null adapter, Parallax tries the same adapter preference once more. Explicit WebGL 2 skips discovery. Rejected requests, permission errors and device failures are final for that startup. A device that accepts drawing commands can still produce a blank canvas. Before switching to WebGPU the renderer checks a single green pixel on a separate 2×2 canvas. This happens once per renderer. It reads no game frames. Browsers that block this readback also take the WebGL 2 path. The active canvas records the reason in `dataset.fallback`.

## Embedding

Choose a fresh canvas and create one renderer per active view. For automatic fallback use the display adapter, which owns the canvas replacement and loss handlers.

```js
import {display} from '../host/display.js';

const view = await display(canvas, 'auto', {
  change(nextCanvas) { bindControls(nextCanvas); },
  ready() { requestRedraw(); },
  fail(error) { showError(error.message); }
});
bindControls(view.canvas);
view.resize(960, 540, 1);
const stats = view.render(scene, {eye: [2, 3, 6], target: [0, 1, 0], fov: 46});
// On shutdown
view.dispose();
```

For an explicit WebGPU-only host use `await createGPU(canvas, options)` from [renderer.js](renderer.js). Options include `samples` (1 or 4, default 4), `shadows` (default true), `powerPreference` (default low-power) and `onLost(error)`. An unsupported adapter, invalid shader or configuration rejects startup. After initialization an uncaptured device error or device loss disposes this renderer and triggers the callback once. A deliberate `dispose()` suppresses the callback. Replace the canvas to switch context types. The scene and its decoded images remain caller-owned. A renderer retains uploaded meshes and texture maps until disposal.

Use the same SDK scene objects and linear colors as WebGL 2. Indexed triangles, instances, opaque, alpha, additive, emissive, unlit and rim materials share the camera and material definitions. Each pass translates the SDK clip-space depth into WebGPU's range. Shadow lookup flips the vertical coordinate for the texture origin. The light uses a 1024×1024 directional depth map. Base maps accept a canvas or ImageBitmap and generate mipmaps in linear light. Alpha cutouts apply in the color pass. Shadow casters use their opaque geometry.

For a custom background supply `scene.createBackgroundGPU(device, format, samples)`. Return an object with `draw(pass, view, projection)` and `dispose()`. The host calls it before opaque meshes in the color pass, using a `depth24plus` attachment. Keep depth writes disabled and leave the pass open. Changing the factory or disposing the renderer releases the active background. WebGL 2 uses its own `scene.background` callback. [Railrift weather](../railway/world-sky.js) shares the daylight palette, clock and cloud atlas across the GLSL and WGSL sky and ocean shaders.

For a posed mesh, supply `dynamic: true`, `version: 0` and matching `p` and `n` arrays on its geometry. Update positions and normals in place and increment the version before drawing. Topology, UVs and colors stay fixed. The version is uploaded once even when several instances and passes use the mesh. Submission counters describe draw calls and triangles. They do not measure GPU time.

## Checks

Run `node browser/gpu/check.cjs OUTPUT` from the SDK using a local Chrome and Playwright installation. Set `CHROME` to override the binary. `HW=1` selects the hardware fixture and `HW=0` selects SwiftShader. The default runs both. To include a textured static GLB, set `GLB` to its absolute path. Each fixture launches its own offline headless browser. Vulkan and SwiftShader switches apply only to that test process. Never alter browser preferences for this check.

The fixture checks a blank scene, a posed triangle, mipmapped ground, instancing, additive and transparent materials, shadow changes, invalid input, device loss and recreation. The software check compares the two rendered canvases and draw counts. On the original hybrid Linux laptop the low-power adapter rendered via Intel Gen12LP. Forcing the discrete NVIDIA adapter failed while importing the display surface. A successful adapter probe alone does not establish rendering support.

To test fallback separately run `HW=1 FALLBACK=force node browser/gpu/check.cjs OUTPUT`. This simulates a missing adapter and checks a real WebGL 2 frame. On a system where WebGPU actually fails use `FALLBACK=actual` instead. That mode requires a real startup failure. Both modes report the reason and a sampled pixel. Neither qualifies hardware WebGPU. Omit `FALLBACK` to require WebGPU rendering.

Run `node browser/gpu/check_rail.cjs Railrift.html OUTPUT` on the standalone Railrift trial. Repeat with `HW=0` for the software pair and forced device-loss check. A temporary test copy fixes the seed and frame clock. At 800×450 the test compares runner state, mesh submission counts and raw canvas RGB values for the menu, jump, slide, district transition, canyon, neon district and two unobstructed horizon views. The sky triangle is outside the mesh counters. JPEG captures include the HUD. Readbacks synchronize rendering and are unsuitable for timing comparisons.

[Built by ApexForge](https://ame-apexforge.org/)

## Instanced motion

The [component player](../play/README.md#webgpu-for-authored-games) shares the surface probes and has its own perspective renderer for authored games.
