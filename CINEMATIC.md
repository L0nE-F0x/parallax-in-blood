# Cinematic coastal lighting

Choose **Cinematic** when creating a project. Balanced and High use the new lighting. Low always uses Classic. A manifest without a `look` field keeps Classic. The session override below lets you compare the same scene without changing its saved settings.

From the engine folder, use a fresh project name and two unused capture paths.

```sh
python3 -I -B tools/px.py new projects/tidepool --template harbor --world aster --look cinematic
./bin/parallax --play-project projects/tidepool --quality high --look classic --capture bin/tidepool-classic.png
./bin/parallax --play-project projects/tidepool --quality high --look cinematic --capture bin/tidepool-cinematic.png
./bin/parallax --project projects/tidepool --quality high
```

Compare the lighthouse footings, sunlit paint, tree crowns and the reflection below the lookout. In the [Workbench](STUDIO.md), adjust the sun and cloud cover before exposure. Press **Play** to watch the surf move and **F3** to check GPU time. Still captures freeze the simulation.

For a closer look at the forest, create a **Circuit** on **Rime** and inspect the snow beneath the conifers around the first gate. On **Aster**, fly low across the trees to see boughs fade clear of the camera. To repeat a fixed launch view, use a fresh project name.

```sh
python3 -I -B tools/px.py new projects/firline --template circuit --world rime --look cinematic
./bin/parallax --play-project projects/firline --quality high --size 1280x720 --capture bin/firline.png
./bin/parallax --play-project projects/firline --quality high --size 1280x720 --bench 240 --profile
```

## Temporal filtering and light shafts

In High Cinematic, compare these views of the same saved project. The controls also work on exported players, which already know their own project path.

```sh
./bin/parallax --play-project projects/tidepool --shot hero --temporal off --mist 0 --capture bin/spatial.png
./bin/parallax --play-project projects/tidepool --shot hero --temporal on --mist 35 --capture bin/temporal.png
```

Vary **--mist** from 0 to 100. The default is 35. Eight depth samples per ray combine height-dependent density with directional lighting from the sun. The pass samples prop and tree shadows and approximates terrain occlusion with three height lookups. Density integration stops at 320 m. Existing long-distance haze remains. Use low sun and backlit trees to inspect the effect.

[Temporal resolve](graphics/temporal.h) alternates two RGBA16F targets storing linear light and view depth. At 1600 × 900 they need 23,040,000 bytes plus driver overhead. It checks viewport precision and the floating-point viewport entry point before offsetting geometry across eight subpixel positions. [History](shaders/history.frag) reprojects the last resolved image from the camera transform, rejects newly exposed samples and clamps to a 3 × 3 neighborhood. Camera jumps, scene changes and resize discard history. Lighting and filtering precede the HUD. Missing optional history resources keep the spatial path. **--temporal off --mist 0** avoids both history targets. Balanced and Low skip this pass.

## Moving parts and gates

High Cinematic with eight-phase filtering follows the previous transform of the tug, rotor blades, trawlers and other ordered rigid parts. The renderer stores a tag in the linear scene alpha channel. Each of up to 512 parts uses three rows of four 32-bit floats to map a point to the previous frame. The [table](graphics/motion.h) occupies 24,576 GPU bytes plus driver overhead. No additional full-screen velocity buffer is needed. The camera still supplies the background motion.

The two additive Circuit gates never write depth. Their bright edges mark the sample for a fresh resolve, preserving the underlying water normal. The filter checks the sign of the nearest old depth to reject newly uncovered surfaces. A local spatial pass softens moving edges. The previous matrices are ignored after camera cuts, resize, changed batch counts, singular transforms and large jumps. Debris can reorder, so it always receives a fresh sample. A same-count reorder of other parts still needs a cut. The host expects six ordered batches and column-major transforms in metres.

Set `PARALLAX_MOTION=0` before launch to compare camera-only reprojection. `--temporal off` selects spatial filtering. Missing transform storage retains the camera path. Motion tracking does not cover every particle or wave. Fast thin silhouettes can still shimmer and distant billboards can flatten from overhead.

### Compare a recorded flight

From a Linux checkout with a working offscreen GL driver, use a fresh project name and output path.

```sh
make all
python3 -I -B tools/px.py new projects/tug --template salvage --world rime --look cinematic
prime-run python3 -I -B tools/motion_check.py projects/tug --start 42 --count 8 --crop 475,275,650,560 --output bin/tug-motion
```

The [checker](tools/motion_check.py) renders the full route twice from a temporary project snapshot. The left panel uses spatial filtering and the second uses temporal filtering. Add `--baseline /path/to/older/bin/parallax` for a third panel with the earlier renderer and its own adjacent shaders. Only pass a trusted local executable. The checker requires eight-phase support for the temporal run. It rejects truncated films, mismatched outcomes and changed inputs.

Inspect the PNGs and `report.json`. Coordinates start at the top left of a 1600 × 900 frame. Frame zero starts gameplay after the three-second introduction. Differences include camera jitter and shading, so a smaller pixel difference alone does not establish better image quality. For the Rime Circuit try `--start 119 --count 4 --crop 432,202,740,550`. For the returning fleet in Tempest use `--start 986 --count 4 --crop 450,285,900,520`.

## Inspect nearby trees

Use **High** with **Cinematic** on Aster or Rime. In a fresh Harbor project, select the lighthouse. Set the sun to 90% and cloud cover to 10% in the inspector. Press **F6**, then fly towards the forest with **WASD**, **E/C** and left drag. Circle a tree. Aster has a forked trunk and overlapping crown lobes. On Rime look for snow on the upper faces of the branches. Lower the sun to 50% to lengthen the shadow on exposed ground. Descend through the canopy to check camera clearance.

Back away slowly and then reverse. Each nearby mesh dissolves into its distant camera-facing canopy over 18 metres. The transition starts 54–71 metres from the root depending on the tree seed. Inspect the transition against open sky. Small differences in the two silhouettes can still be visible, especially during fast flight. Balanced keeps the camera-facing trees and root shading. Ember has no forest.

## Art direction

- **Aster** pairs warm ivory walls and ochre sand with cool forest shadows. Frame a clear roofline against the sky. Keep bright accents concentrated around the main structure.
- **Rime** uses blue mineral shadows and a rose horizon. Let dark silhouettes separate white snowfields from the aurora.
- **Ember** contrasts horizontal rust strata with vertical architecture and blue water. Keep the brightest sun reflection away from the main silhouette.

Work in metres. Use rough surfaces for sandstone, timber and painted walls. Reserve strong metallic reflections for exposed metal. Check texture scale at walking height and the silhouette from across the bay.

## Renderer contract

The host sets `uniform int cinematic` at link time on terrain, water/sky, canopy, props and finish programs. Zero selects Classic. One enables the following changes in GLSL 4.10 core.

- [Shared lighting](shaders/lighting.frag) varies direct light with sun elevation. Two exponential height layers add marine haze along each sightline. Terrain adds slope-dependent fine normals and samples the height field at 7 and 31 metres to darken concave slopes. Props use roughness-dependent sky reflection and reduced ground bounce near contact. Tree crowns use the existing sun visibility and fixed placement seed.
- [Canopy](shaders/landtrees.frag) shades Rime's tiers of snow-laden boughs and filters fine needles by pixel size. The camera clears foliage over 5.5–10 metres near the crowns and 1.1–2.6 metres near the ground. [Terrain](shaders/land.frag) shades the roots within 310 metres on detailed Aster and Rime terrain. It checks four nearby cells using the same seed, slope limits, clearing rules and `footprints[128]` as [tree placement](shaders/landtrees.vert). Keep these rules and the camera fade in sync. This contact shading is independent of the directional shadow.
- On High, [land.c](land.c) uses one index buffer and a 40 × 40 candidate grid for nearby trees on the active island. Crown-space noise cuts away branch edges. Projecting both representations onto a shared plane through the tree centre keeps the transition attached to the tree. The same geometry casts directional shadows into a 1536 × 1536 depth texture covering a 224 m square. The projection snaps to shadow texels as the camera moves. Terrain samples four filtered comparisons and fades the result from 57 to 89 m. Shadow casters thin out from 81 to 96 m, so low sun shadows can shorten near the edge. A framebuffer completeness failure logs a warning and falls back to the distant canopy.
- After a successful terrain draw, `land_tree_shadows` returns 1 when the current shadow map is available on texture unit 11. Sample a `sampler2DShadow` at `(position - origin) * basis + 0.5` in local metres and subtract 0.00045 from comparison depth. Restore the scene viewport with `px_scene_viewport` after the shadow draw so subpixel camera offsets survive.
- [Water](shaders/landsea.frag) uses depth-dependent absorption, moving caustics, breaking foam and distance-filtered capillary waves. Water stores projected wave tilt in the existing HDR alpha channel from 0 to 0.8. Opaque surfaces and sky write 1.
- [Finish](shaders/finish.frag) uses `camera.y` for eye height, `beam.x` for pitch in radians, and the existing HDR and depth buffers. A reflection ray takes at most 16 steps. The effect fades out from 280 to 480 metres of view depth. Contact shading uses 9 samples on Balanced and 18 on High. Highlight compression and a subtle warm/cool grade precede the editor overlay.

Screen-space reflections can miss thin or hidden objects and fade near the screen edge. The sky and terrain approximation remains underneath. Waves shade a flat sea plane. These effects add GPU work without changing terrain heights, object bounds or collision.
