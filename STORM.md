# Coastal weather

Use `--weather 0` for clear skies or `--weather 100` for a full squall. Intermediate values blend the front into the normal sky and gradually wet the landscape. Tempest starts at 100 by default. Other projects default to 0. Add `--safe-fx` to suppress lightning. The separate `--storm` option starts the original Storm Signal rescue.

## Compare the same village

Choose a fresh project path and two unused output filenames. In the village, stand near a streetlamp and look along the wheel tracks toward the lighthouse. Turn toward the open water for the gusts and distant cloud front. Open the project in the Workbench with `--project` and press **F3** to inspect GPU time during Play.

```sh
python3 -I -B tools/px.py new projects/gale --template tempest --world rime --look cinematic
./bin/parallax --play-project projects/gale --quality high --safe-fx
./bin/parallax --play-project projects/gale --shot wide --focus-id 3 --quality high --size 1280x720 --weather 0 --capture bin/gale-clear.png
./bin/parallax --play-project projects/gale --shot wide --focus-id 3 --quality high --size 1280x720 --weather 100 --capture bin/gale-rain.png
```

For a second scene, create a Cinematic Harbor project on Aster and use `--shot vista`. Replace each `--capture` and filename with `--bench 180 --profile` to measure the fixed view. Use `--quality balanced` and `--quality low` to compare lower GPU budgets. A still freezes time. During movement look for rain sliding across near geometry, foliage in the lane, glowing panes outside the village, or text obscured by droplets. These would be regressions.

## Renderer contract

Blood supplies strength and simulation time. The GL host calls `storm_street` with two local island points in metres as `[x0,z0,x1,z1]`, then `storm_upload(strength,seconds,safe,village)` before drawing. Strength is clamped to 0–1. Nonfinite input strength becomes zero. The lightning envelope peaks at 2 seconds and every 12 seconds thereafter, with a 0.26 second Gaussian scale. The safe flag zeros the envelope. Cloud movement, surface wetness and rain remain active. No simulation, terrain height or collision data changes.

- **High** traces up to 14 cloud samples per sky ray. Cinematic mist samples the same moving noise volume along the sunlight direction, using the existing terrain, prop and canopy blockers. Optional lamp halos stop at scene depth. Droplets are drawn after history resolve and before the HUD.
- **Balanced** traces up to eight cloud samples and skips the High mist pass. **Low** uses projected cloud layers and two rain shells. Balanced and High allocate one 64³ R8 lattice on first use, 256 KiB of texels on texture unit 12. The projected fallback also handles allocation failure. Resize unregisters the temporal program before deletion. The context owns the lattice until shutdown.
- **Village** enables the Forge atlas light tile (9, on the 256×256 color and 32×32 surface pair) and up to eight lamp positions from asset slot 5 in scene order. Moving, scaling or rotating a lamp moves its spill. Keep that slot and the lamp glass pivot intact. The street follows the supplied segment, clears trees and ground contact marks within 5.5 m of its centre, and remains visible when dry. Null, nonfinite or zero-length segments disable it. Other projects keep their original materials.

The clouds approximate single scattering. Rain runs on directional shells clipped by the first visible surface and sea plane, with no physical droplet trajectories or roof shelter. Rime keeps its snow as sleet. Waves change shading, foam and reflections on the existing flat sea plane. Lamp light spills onto nearby surfaces without additional lamp shadow maps. See [Cinematic](CINEMATIC.md) for the existing reflection and history limits.

## Historical renderer measurements on 28 December 2026

The following observations were recorded before the public sample asset changes. Use the capture and timing commands above for your own build.

Blood 0.0.24 release, NVIDIA GeForce RTX 4050 Laptop GPU, GL 4.3 driver 620.85.02 via PRIME, SDL offscreen, uncapped 1280×720. A private renderer harness used a fixed Aster Harbor vista and the 15-object Rime village wide view focused on entity 3 with gameplay disabled. It supplied the same village lighting and street settings in both Rime runs. High used Cinematic with 35% mist. Three pairs of 180 measured frames followed 24 warm-up frames per run. Pair order alternated. Times are milliseconds. Columns through p99 give the median of the three corresponding run statistics. Worst and hitch counts cover all 540 measured frames in each row.

| High fixed view | Weather | GPU median | GPU p95 | Frame median | Frame p95 | Frame p99 | Worst | >16.67 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Aster | 0 | 3.76 | 4.94 | 3.87 | 6.00 | 6.46 | 22.44 | 1 |
| Aster | 100 | 4.67 | 5.77 | 4.83 | 7.21 | 7.30 | 22.22 | 1 |
| Rime | 0 | 4.43 | 4.67 | 4.53 | 4.77 | 5.94 | 21.59 | 2 |
| Rime | 100 | 5.13 | 5.43 | 5.26 | 5.53 | 7.03 | 22.90 | 2 |

Delayed GPU queries cover drawing. Frame times include the blocking one-pixel readback. These figures exclude startup, the first weather allocation, interactive presentation, capture and gameplay simulation. Laptop power and competing work were uncontrolled. A separate three-pair clear Aster comparison to the 07415df70671 source kit measured 3.33 ms before and 3.34 ms after for median GPU time. Clear 1280×720 hero and vista PNGs on all three islands were byte-identical. The Aster vista also matched for each combination of Low, Balanced, High and the two requested looks. Low uses Classic for either choice.
