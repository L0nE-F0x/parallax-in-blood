# Parallax on the road

## Inspect a slow frame · 30 December 2026

Run the built-in routes with the release executable. The default replay draws to a hidden window. Add `PARALLAX_GL41=1` for the 4.1 compatibility path.

```sh
./bin/parallax --islands --replay --quality high --profile
./bin/parallax --crossing --replay --quality high --profile
./bin/parallax --stars 1000000 --replay --quality high --profile
```

The `Worst` line gives the zero-based frame, wall time and four CPU stages in nanoseconds. The three `Overlap` lines mark the first frame on each descent where both orbit and terrain are visible. Their frame numbers follow the camera. Stage totals can be below wall time because commands, timers and other work can fall outside a stage. Draw includes the blocking one-pixel read on hidden replays. GPU results arrive later and appear in the aggregate profile.

Blood callers can read a completed frame with `engine.sample_at(prof, frame)`. It returns `.Some(FrameSample)` with `frame`, `wall_ns` and `stage_ns` indexed by `engine.STAGE_SIM`, `STAGE_STREAM`, `STAGE_CULL` and `STAGE_DRAW`. Requests for an unfinished or expired frame return `.None`. The profiler retains its existing 16–4,096 sample window. Reading one sample needs no sorting or allocation.

On AC power with a GeForce RTX 4050 Laptop, NVIDIA 620.85.02 and Blood 0.0.26, the first blend at frame 182 took 17.18–17.58 ms in two High runs with empty shader caches. Drawing orbit into its blend target avoids a full-resolution colour copy. Releasing the shadow program before clearing terrain depth removed a separate first-use stall. At 1600 × 900 on OpenGL 4.3, the slowest frames of three fresh runs were 7.12, 6.96 and 7.14 ms. Two repeat runs peaked at 6.72 and 6.78 ms. All five covered 1,260 frames each. Peak process RSS was below 264 MiB. These are SDL offscreen measurements. A separate capture pass matched 21 original frames byte for byte on both OpenGL profiles.

## Coastal depth and GPU timing · 28 December 2026

The renderer draws opaque terrain and trees first, then shades sky and water where the cleared depth remains. The full-screen triangle uses equality at the far depth and leaves the depth buffer intact. Transparent actors, snow and postprocessing keep their original order. Use `PARALLAX_SKY_FIRST=1` to restore the original order for a driver comparison. Both paths keep the same models, terrain, storm, detail, shaders and output size.

### Repeat the fixed-view test

Use a fresh directory name for the project. Run the loop on each GPU. On this dual-GPU Linux host SDL offscreen normally selects NVIDIA. We used `prime-run` there, and set `__EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json` without the wrapper for Intel. Always verify the printed renderer.

```bash
make all
python3 -I -B tools/px.py new projects/coastlab --template tempest --world rime --look cinematic
export SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy
for quality in high balanced low; do
  for first in 1 0 0 1 0 1; do
    PARALLAX_SKY_FIRST=$first ./bin/parallax --play-project projects/coastlab \
      --weather 100 --safe-fx --quality "$quality" --size 1600x900 --bench 120 --profile
  done
done
PARALLAX_PASSES=1 ./bin/parallax --play-project projects/coastlab \
  --weather 100 --safe-fx --quality high --size 1600x900 --bench 120 --profile
python3 -I -B tools/test_sky.py -v
```

Blood 0.0.24 release, Linux x86-64, AC power, Mesa 26.3.1 Intel RPL-P and NVIDIA 620.85.02 RTX 4050 Laptop, OpenGL 4.3 path. Fixed Rime Sound start, default template and seed, no cap. Each process warms 24 frames, then times 120 draws including a blocking one-pixel readback. Startup, simulation, video encoding and display presentation are outside this interval. The fixed view disables temporal accumulation. Live play has different costs.

Each cell gives original → new in milliseconds, except for hitch counts. Values are medians of the three per-run statistics, the largest observed maximum, and total frames over 16.667 ms out of 360. GPU time comes from the existing delayed draw queries. Low renders the scene at 960 × 540 and Balanced at 1280 × 720 before output at 1600 × 900. High is native.

| GPU and view | Median | p95 | p99 | Worst | Hitches | GPU median |
|---|---:|---:|---:|---:|---:|---:|
| Intel High | 54.32 → 37.56 | 55.97 → 39.42 | 60.15 → 41.83 | 63.34 → 45.20 | 360 → 360 | 53.57 → 36.84 |
| Intel Balanced | 30.55 → 20.07 | 30.82 → 20.94 | 31.98 → 21.02 | 39.04 → 26.45 | 360 → 360 | 29.92 → 19.41 |
| Intel Low | 15.52 → 10.35 | 16.30 → 10.58 | 17.08 → 10.68 | 20.65 → 15.09 | 9 → 0 | 14.94 → 9.73 |
| RTX High | 7.67 → 5.14 | 7.89 → 5.23 | 8.00 → 5.29 | 10.40 → 5.44 | 0 → 0 | 7.48 → 4.94 |
| RTX Balanced | 4.09 → 2.48 | 4.13 → 2.54 | 4.15 → 2.57 | 4.37 → 2.66 | 0 → 0 | 3.94 → 2.35 |
| RTX Low | 2.07 → 1.29 | 2.15 → 1.32 | 2.30 → 1.37 | 2.82 → 1.42 | 0 → 0 | 1.96 → 1.19 |
| Intel High wide | 49.58 → 35.64 | 55.48 → 39.15 | 59.37 → 40.00 | 95.42 → 71.98 | 360 → 360 | 48.66 → 34.57 |
| RTX High wide | 6.79 → 4.45 | 6.98 → 4.58 | 7.01 → 4.62 | 7.95 → 4.71 | 0 → 0 | 6.68 → 4.35 |

Wide adds `--shot wide --focus-id 3` and uses the review camera. Intel's three new wide medians ranged from 34.60 to 41.14 ms. Background load and clocks were uncontrolled. An earlier isolated implementation test in the same session measured 62.15 → 44.25 ms on Intel High and 9.13 → 6.03 ms on RTX High. The change helped in both rounds. Use the paired comparisons within each round. Intel High still misses a 30 fps budget.

Both draw orders produced byte-identical PNGs on each GPU for the starting view, hero and wide at High, plan at Balanced and vista at Low. The review shots focus on ID 3. The [automated check](tools/test_sky.py) also compares walking, flight, Icebound and crossing on the normal and fallback GL paths. The pairs compare each GPU against itself. Motion and foreground display latency remain separate tests.

### Where the time goes

`PARALLAX_PASSES=1` enables optional timestamps on fully coastal frames. The host checks GL timestamp support, skips 24 eligible draws, reads complete rows eight frames later when available, and keeps the last 2,048 samples. It prints median, p95 and max per stage on closing the context. Slow or non-monotonic rows are counted as missed. It never waits at shutdown. A short session may produce zero samples. Unsupported timers leave rendering available.

Separate instrumented High runs collected 112 rows each with zero misses and eight pending. Median terrain and sky went from 42.66 to 24.83 ms on Intel and from 5.42 to 2.77 ms on RTX. With the new order, Intel history and mist cost 7.04 ms, finishing 4.54 ms and shadow work 1.16 ms. The RTX figures were 1.19, 0.51 and 0.20 ms. Stage boundaries include driver scheduling and timestamp overhead. Independently computed medians need not add to total frame time. Investigate mist and terrain next, including movement near the waterline.

### Measure presentation on a fixed route

```sh
./bin/parallax --islands --replay --present --quality high --profile
./bin/parallax --crossing --replay --present --quality balanced --fps 60 --profile
```

`--present` opens a real window and times swaps instead of reading a pixel. It works only with `--replay` on the three routes above. The default uses the display interval. `--fps 30` and `--fps 60` select the software limiter. The camera and game inputs still use the recorded time steps. Running a replay faster can shorten its duration. A window size change aborts the benchmark so a run always uses one resolution. Close the window or press Escape to cancel. With SDL offscreen, omit `--present`.

The `Present replay` line confirms the exact measured count. Frame zero is swap 25 after 24 warmup draws, so frame 182 is swap 207. Checks after the timed route, including both sides of each crossing, stay outside the presentation log. The stage timer for draw includes the limiter and swap. See `Present limiter`, `Present swap` and `Present gpu` separately. A swap return says when the driver handed control back. It cannot tell when the panel displayed the frame.

One observed High island replay through Xwayland on the RTX laptop at 1600 × 900 reported 143.89 Hz with swap interval 1. All 1,260 intervals stayed below 16.67 ms. Median and worst were 6.94 and 13.55 ms. Three exceeded 1.5 display periods. The slowest interval spent 13.34 ms in the swap. The same route on Intel integrated graphics under a virtual Wayland compositor at 60 Hz had a 24.56 ms median and missed the 60 fps target. These two setups use different displays and drivers.

## Windowed timing on 28 December 2026

Open the same new Rime Sound project at its default Tempest start. These commands exercise the live event loop with a finite run. Omit `prime-run` on the integrated GPU. Use `--quality low --fps 30` for the lighter profile.

```sh
make all
python3 -I -B tools/px.py new projects/windowtest --template tempest --world rime --look cinematic
PARALLAX_PRESENT=1 SDL_VIDEO_DRIVER=x11 prime-run ./bin/parallax --play-project projects/windowtest --quality high --safe-fx --mute --fps 60 --frames 264 --profile
```

The optional [presentation log](graphics/present.h) measures wall time between SDL swap returns. `before_draw` includes input, simulation and streaming before the host draw call. `draw` includes submission and any driver waits in that call. `limiter` is time spent at the software cap, and `swap` covers SDL_GL_SwapWindow. The GPU column uses delayed GL_TIME_ELAPSED samples matched to the original swap. GPU work overlaps CPU time. The newest queries may be pending at exit. No forced GPU drain occurs. The existing Blood profile has its own window and counts presentation inside draw.

The first 24 swaps warm up. Up to 10,000 subsequent samples are retained. A hitch exceeds 1.5 times the cap period, or the initial display period when uncapped (60 Hz fallback for unknown refresh). The separate 16,666,667 ns counter is sensitive to even small variations at a 60 FPS cap. A hidden benchmark or replay produces no presentation log.

### Recorded results

Linux x86-64 on AC power, Blood 0.0.24 release. SDL3 used X11 through Xwayland on an inactive Hyprland workspace to avoid interrupting the desktop. Refresh reported 143.89 Hz, swap interval 0. The window resized to 1890 × 1140 pixels during warm-up. High rendered at full size and Low at 1134 × 684. The CPU stamps measure driver return times. They cannot establish visible scanout regularity, input latency or performance during a busy flight.

Each row summarizes three complete runs of 240 intervals. Times are milliseconds. The table uses the median of the three run statistics except for the largest single interval and total hitch count. Each run returned 236 GPU samples. Two earlier Intel High probes reached a 20-second harness timeout before 264 frames. Extending the timeout allowed all three complete runs.

| GPU and profile | Median | p95 | p99 | Worst | Hitches / 720 | GPU median | Swap median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| RTX 4050 Laptop, High 60 | 16.670 | 16.760 | 16.823 | 17.599 | 0 | 10.891 | 0.236 |
| Intel RPL-P, High 60 | 81.057 | 84.298 | 87.079 | 89.754 | 720 | 80.119 | 80.713 |
| Intel RPL-P, Low 30 | 33.334 | 33.423 | 33.471 | 33.693 | 0 | 22.150 | 0.230 |

NVIDIA 620.85.02 enabled eight-phase temporal filtering. Mesa 26.3.1 used the spatial fallback with mist on High. These samples preceded the last moving-edge smoothing adjustment. They support **High at 60 on this RTX laptop** and **Low at 30 on this Intel GPU** for this particular starting view. Measure other drivers, gameplay, streaming and foreground presentation separately.

### Matched motion check

The release renderer and the initial public build (`9e27036`) ran a fixed Rime Sound Tempest view on the RTX 4050 Laptop GPU. SDL offscreen, High Cinematic, 1600 × 900, 100% storm. Each build ran three times in the order old, new, new, old, old, new. This workload includes a one-pixel synchronizing readback every frame. It freezes simulation and tests overhead in this view only.

```sh
prime-run ./bin/parallax --play-project projects/windowtest --shot wide --focus-id 3 --quality high --weather 100 --size 1600x900 --bench 240 --profile
```

| Build | Three frame medians, ms | Median p95 | Median p99 | Worst | Frames over 16.67 ms |
| --- | --- | ---: | ---: | ---: | ---: |
| Camera-only | 7.116, 7.540, 7.544 | 7.717 | 7.772 | 7.894 | 0 / 720 |
| Motion-aware | 6.895, 7.570, 7.370 | 7.663 | 7.839 | 7.952 | 0 / 720 |

Run-to-run ranges overlap. The data supports no speedup claim. In the separate [moving replay check](CINEMATIC.md#compare-a-recorded-flight), spatial, current and initial public renderers completed with identical scores and tick counts. All used High at 1600 × 900 on Rime. Each pair of values below gives the crop’s mean absolute RGB channel distance to the spatial pass (0–255), before and after. This measures a change in rendering, including the effect of jitter.

| Game | Frames sampled | Ticks | Score | Initial | Current |
| --- | --- | ---: | ---: | ---: | ---: |
| Salvage | 42–49 | 2441 | 500 | 1.3664 | 1.2651 |
| Circuit | 119–122 | 1244 | 500 | 2.9398 | 2.1665 |
| Tempest | 986–989 | 4068 | 500 | 2.3121 | 2.2664 |

## Tempest · 28 December 2026

Linux x86-64, Blood 0.0.24 release, AC connected, RTX 4050 Laptop GPU via PRIME, 620.85.02, OpenGL 4.3, SDL offscreen and dummy audio. Test the original Forge village in a new Rime Tempest project. Use the same camera, 1920 × 1080 output, default Cinematic request, uncapped, weather 0 then 100 in passes 1 and 3 and reversed in pass 2. Each cell consists of three separate launches, each with 24 warmups and 240 timed frames. The clock and simulation are fixed. Frame time includes a blocking one-pixel readback. GPU queries are delayed. Startup, first resource upload, PNG capture and monitor presentation fall outside the measurement. Low renders 1152 × 648 with the cheaper lighting path. Use the preset printed by each run.

Frame and GPU columns are the median across runs of each statistic in milliseconds. Worst and process peak RSS (MiB) are the largest of three measurements. Hitches count all frames over 16.67 ms across the three runs. RSS comes from Linux wait4 and excludes GPU memory.

| Quality | Weather | Frame | p95 | p99 | Worst | Hitches | GPU | GPU p95 | RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Low | 0 | 2.07 | 2.11 | 2.23 | 2.89 | 0 | 2.01 | 2.05 | 179.9 |
| Low | 100 | 2.48 | 2.53 | 2.56 | 2.61 | 0 | 2.41 | 2.46 | 180.1 |
| Balanced | 0 | 4.40 | 4.51 | 4.55 | 4.78 | 0 | 4.32 | 4.42 | 180.2 |
| Balanced | 100 | 5.07 | 5.18 | 5.25 | 5.67 | 0 | 4.97 | 5.10 | 180.1 |
| High | 0 | 8.10 | 8.30 | 8.44 | 8.90 | 0 | 7.98 | 8.17 | 180.1 |
| High | 100 | 9.53 | 9.73 | 9.84 | 10.54 | 0 | 9.39 | 9.55 | 180.3 |

At High, the measured storm cost was 1.43 ms on the median frame. The complete final matrix had no frames above 16.67 ms. Keep the distinction between a fixed view and interactive pacing. During an earlier prototype pass with the imported tower, competing jobs and uncontrolled clocks, Low clear reached 167.25 ms and Balanced storm reached 150.14 ms. The quieter prototype repeat had no hitches. The cause remains unresolved. Record physical presentation, driver scheduling and clock state before setting a public frame-rate target.

```sh
python3 -I -B tools/px.py new projects/squall --template tempest
prime-run ./bin/parallax --play-project projects/squall --shot wide --focus-id 3 --weather 100 --bench 240 --profile --size 1920x1080 --quality high
```

For regression workloads the 1600 × 900 High smoke run reported 4.36 ms median and 7.73 ms p99 over the 1,920-frame million-star return trip. The 1,260-frame island transfer reached 12.67 ms worst, and the 1,380-frame Rime–Ember return crossing reached 8.39 ms worst. These are single offscreen observations. Use [Weather](STORM.md) for the shader-only comparison and [Tempest](TEMPEST.md) for end-to-end gameplay.

## Earlier laptop sessions

Measurements from one laptop on 28 December 2026. It was plugged in, running Linux and Wayland with a Core 5 210H, 12 hardware threads, integrated Intel graphics and a 6 GiB RTX 4050 Laptop GPU. No system power settings were changed.

## Salvage, canopy and volumetric light · 28 December 2026

The laptop, GeForce RTX 4050 Laptop GPU, driver 620.85.02, OpenGL 4.3, Blood 0.0.24 release. Same desktop session, SDL offscreen, uncapped at 1600 × 900, unchanged power settings. Timed serially against the previous local kit `dc907ad596b0`. The desktop remained available throughout. Other software and GPU clocks were uncontrolled. Repeated runs alternate order. Values are milliseconds, with the median of three medians and of three percentiles, worst single frame and summed hitches above 16.67 ms. GPU figures use delayed queries. Fixed draws block for completion and exclude initialization, 24 warm-up frames and PNG export. They do not measure interactive input, compositor pacing or display latency.

| Workload | Previous median → current | Current p95 / p99 | Previous max → current | Hitches before → after | Current GPU median / p95 | Peak RSS MiB |
| --- | --- | --- | --- | --- | --- | --- |
| Skyline Low, 300 frames | 1.55 → 1.56 | 1.59 / 1.66 | 1.89 → 1.88 | 0 → 0 | 1.49 / 1.51 | 265 |
| Skyline Balanced | 3.03 → 3.13 | 3.21 / 3.23 | 3.94 → 3.91 | 0 → 0 | 3.04 / 3.11 | 265 |
| Skyline High | 4.42 → 5.60 | 5.79 / 5.91 | 5.53 → 6.74 | 0 → 0 | 5.47 / 5.66 | 265 |
| Million stars High, 1,920 frames | 3.75 → 3.73 | 4.77 / 6.52 | 23.53 → 7.33 | 2 → 0 | 3.58 / 4.54 | 290 |
| Islands High, 1,260 frames | 4.01 → 3.94 | 4.52 / 6.54 | 22.01 → 21.44 | 2 → 2 | 3.75 / 4.36 | 261 |
| Rime → Ember → Rime High, 1,380 frames | 3.72 → 3.75 | 5.36 / 6.17 | 20.70 → 20.66 | 3 → 3 | 3.50 / 4.41 | 269 |

Skyline is a Rime Circuit at its playable start, Cinematic enabled. To match it, create a fresh Rime Circuit, add a two-bay Forge station with seed 77 in slot C, set placement ID 4 to that slot at height 10 and yaw 34, then set roughness 6 and metallic 4 in tenths on slot C. Run `./bin/parallax --play-project projects/skyline --quality high --bench 300 --profile`. The previous high medians ranged from 4.42 to 5.13 ms, the current ones from 5.57 to 6.12. Budget the increased cost for the whole pass including geometry, shadows and temporal resolve. The 99 chart-transfer frames including draw measured 3.23 ms median, 3.85 p95, 5.49 worst. Crossing p95 rose from 4.83 to 5.36. The worst new crossing outlier occurred at frame 1339, away from the seam. The results do not establish a speedup for the legacy scenes.

A separate 4,000-frame High run gave 5.30 / 5.54 / 5.61 / 5.91 ms median, p95, p99 and max, with zero hitches. The earlier build gave 4.23 / 7.84 / 7.96 / 18.69 with one hitch. This short single pair is a stress check only. It does not establish a thermal or long-session pacing improvement.

For the image check, render Hero at 800 × 450 with mist disabled, toggling temporal accumulation. Compare each RGB channel to a 2400 × 1350 spatial-only render of the same scene reduced with a 3 × 3 box filter. Mean absolute error in 8-bit levels fell from 2.42 to 1.97 on Rime and 1.91 to 1.44 on Aster. Changed LOD and effects at the reference resolution limit the comparison. These stills measure neither motion shimmer nor trailing. Inspect the [rendering controls](CINEMATIC.md), especially the foreground trees and fast-moving rotors.

## Circuit, Cinematic and project capacity · 28 December 2026

**Workload.** Same laptop on AC, Linux, pinned Blood 0.0.24 release, RTX 4050 via PRIME, NVIDIA 620.85.02, GL 4.3. SDL offscreen at 1600 × 900, uncapped with dummy audio and default seeds. Each replay runs with its own shaders. The baseline is the local `aa4c90266344` checkpoint. Three paired passes rotate workload and build order. The first baseline launch overlapped the last few seconds of a Python packaging test. No other scheduled GPU measurements ran alongside these. Performance can vary with power and driver state.

Times are milliseconds. Each cell summarizes the three per-run results using the median, except worst frame and peak resident memory which use the maximum. The wall clock includes a blocking pixel read. Delayed GPU queries exclude CPU stages. Resident memory includes driver allocations and excludes VRAM. Presentation, frame caps, startup and screenshot encoding are outside the replay timings. All 18 runs reported zero frames above the 16.67 ms threshold.

| High replay | Build | Frames | Median | p95 | p99 | Worst | GPU median / p95 | Peak MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Million stars | Previous | 1920 | 3.57 | 4.51 | 6.31 | 6.86 | 3.44 / 4.38 | 298 |
| Million stars | Circuit | 1920 | 3.64 | 4.62 | 6.43 | 6.88 | 3.50 / 4.45 | 290 |
| Island transfers | Previous | 1260 | 3.84 | 4.54 | 6.58 | 12.36 | 3.68 / 4.40 | 260 |
| Island transfers | Circuit | 1260 | 3.81 | 4.40 | 6.34 | 11.66 | 3.63 / 4.23 | 261 |
| Rime–Ember–Rime | Previous | 1380 | 3.27 | 3.92 | 4.20 | 5.93 | 3.04 / 3.60 | 260 |
| Rime–Ember–Rime | Circuit | 1380 | 3.35 | 4.00 | 4.20 | 5.95 | 3.11 / 3.68 | 261 |

The 99 chart transfer frames including draw measured 3.24 / 3.68 / 4.17 ms median, p95 and worst previously, then 3.15 / 3.56 / 4.00 ms. Million-star medians ranged from 3.55–3.60 before to 3.63–3.66 after. Island medians overlapped at 3.73–4.07 and 3.79–3.89. Crossing medians overlapped at 3.22–3.40 and 3.32–3.44. The small million-star regression merits review. A separate trial hardwiring Classic in the final shader still measured 3.64 ms for the median of three star medians, so that change stayed out. Replay with `--stars 1000000`, `--islands` or `--crossing` followed by `--quality high --replay --profile`.

### Actual cost of the project look

Use the [Circuit template](GAMEPLAY.md) on Rime (seed 731). The measured Skyline project adds a Forge station in slot C, two bays, seed 77. Entity 4 uses C at 10 m and yaw 34°, roughness 6 and metallic 4. The camera, five placements, two markers, HUD and lighting stay fixed. Run the command below three times per look and quality, alternating look order. The benchmark excludes 24 warm-up draws, including their stage counters. It times rendering and blocking synchronization at a fixed pose. The camera controller and simulation are idle. All 18 runs reported zero hitches. The largest process footprint was 265 MiB rounded up.

```sh
prime-run ./bin/parallax --play-project bin/expansion/showcase/skyline --quality high --look cinematic --bench 300 --profile
```

| Quality | Look | Median | p95 | p99 | Worst | GPU median / p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Low | Classic | 1.53 | 1.55 | 1.60 | 1.95 | 1.47 / 1.48 |
| Low | Cinematic request, Classic fallback | 1.53 | 1.56 | 1.63 | 2.34 | 1.46 / 1.48 |
| Balanced | Classic | 2.53 | 2.60 | 2.66 | 2.76 | 2.44 / 2.46 |
| Balanced | Cinematic | 3.05 | 3.14 | 3.20 | 3.47 | 2.95 / 3.01 |
| High | Classic | 3.64 | 3.73 | 3.76 | 3.91 | 3.55 / 3.64 |
| High | Cinematic | 4.43 | 4.52 | 4.59 | 4.69 | 4.30 / 4.39 |

High adds 0.79 ms median wall time in this view. See [Cinematic](CINEMATIC.md) for the lighting trade-offs. Slow hardware, different placements, large textures and other camera angles require separate measurements. These figures do not establish monitor pacing or sustained thermal performance.

## Authoring build and paired measurements · 28 December 2026

Run `prime-run ./bin/parallax --hub --quality high --fps 60` and follow [the workbench guide](STUDIO.md). The docked editor now renders the 3D image into a viewport-sized target. At 1600 × 900 High that is 1074 × 573 for the editor and 650 × 316 for the Hub preview. The GPU widget pass renders at window resolution. The only direct dynamic dependencies in the Linux release are SDL3, GL, libm and libc. The older build also required Cairo, libpng and libturbojpeg.

Each row summarizes three runs of the same recorded command on each build, paired by workload and rotating scene order. The baseline was the 150-file `6dde9da2c9b8` checkpoint with its own shaders. Both ran Blood 0.0.24 release, default seeds, 1600 × 900 High, uncapped SDL offscreen, dummy audio, RTX 4050 via PRIME, NVIDIA 620.85.02, GL 4.3. No changes to input, draw order of scenes, warm-up count or timing boundaries. CPU wall includes a blocking one-pixel read per frame. GPU query time is delayed and excludes CPU work and HUD texture preparation. Values in ms are the median of three per-run statistics except the maximum and peak process RSS, which take the largest observation. RSS includes the driver and excludes VRAM. All runs recorded zero frames over 16.67 ms.

| Workload | Version | Frames/run | Median | p95 | p99 | Worst | GPU median / p95 | RSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Chart and descent | Prior | 1260 | 3.77 | 4.58 | 6.58 | 9.07 | 3.55 / 4.27 | 284.1 |
| Chart and descent | Editor | 1260 | 3.76 | 4.39 | 6.34 | 12.20 | 3.59 / 4.23 | 259.7 |
| Rime–Ember return | Prior | 1380 | 3.35 | 3.97 | 4.15 | 7.74 | 3.07 / 3.61 | 269.4 |
| Rime–Ember return | Editor | 1380 | 3.28 | 3.93 | 4.16 | 5.74 | 3.05 / 3.61 | 260.0 |
| Million-star trip | Prior | 1920 | 3.59 | 4.88 | 6.66 | 9.72 | 3.44 / 4.48 | 289.8 |
| Million-star trip | Editor | 1920 | 3.58 | 4.57 | 6.36 | 6.90 | 3.46 / 4.44 | 289.9 |

The median differences are small relative to run-to-run variation. Editor-build medians ranged from 3.75 to 3.99 ms for islands, 3.25 to 3.30 for crossing and 3.57 to 3.69 for stars. The 99 actual chart transfer frames including draw had median p95 of 6.78 ms before and 3.61 ms after. The new island maximum consistently occurred at frame 182 during the first descent, outside those transfers, at 10.98–12.20 ms. Investigate first use of the overlapping planet and terrain passes there. The cause is unconfirmed. Reproduce each row with `prime-run ./bin/parallax --quality high --replay --profile` plus `--islands`, `--crossing` or `--stars 1000000` and both SDL environment variables set as above.

For a separate 360-frame offscreen swap test (`--profile --frames 360 --fps 0 --mute`, final 256-frame window), observed median GPU time at Low / Balanced / High was 0.31 / 0.45 / 0.60 ms in `--hub` and 0.63 / 0.97 / 1.52 ms in `--editor`. These are delayed samples with driver queuing. They do not measure monitor presentation or input latency. The forced GL 4.1 crossing completed all four rebase comparisons with zero hitches. GL 4.1 and GL 4.3 Beacon Rescue and Harbor captures matched byte for byte on this machine.

## Play

Run these in the Parallax directory. The launchers use the local Blood 0.0.26 compiler if a build is needed.

```sh
make rtx PLAY="--crossing --autoplay"
make rtx PLAY=--islands
make rtx PLAY="--icebound --autoplay"
make road PLAY=--storm
make rtx PLAY=--storm
make road PLAY="--game --autoplay"
make rtx PLAY="--stars 1000000"
```

The **road** launcher selects Low and caps the game at 30 fps. On this laptop the default renderer is Intel. The **rtx** launcher uses `prime-run`, High and a 60 fps cap. Both accept a different scene through `PLAY` and default to the Project Hub. Check the GL device printed at startup on other laptops. Neither launcher powers off a GPU. Battery runtime and thermal throttling during a long trip remain unmeasured.

Use **Enter** to face the next objective or interact, **W** to move, **K** to save and **L** to load. A loaded mission pauses until **Space**. Press **F1** for the in-game controls card and **F3** for live CPU/GPU telemetry. See the [mission guide](GUIDE.md) for details.

## Engine sprint benchmarks (28 December 2026)

Measured on the laptop (Core 5 210H, 12 threads, plugged in, NVIDIA GeForce RTX 4050 Laptop GPU, GL 4.3.0 NVIDIA 620.85.02, Blood `0.0.24` store vintage `#e480e909`) after the core engine systems & SIMD optimization pass: 8-wide AVX2 SIMD procedural terrain + domain-warp bounding-circle culling (`surface/island.blood`, 0-ULP bit-exact), zero-copy `surface.RegionStreamer` + SIMD 16 m macro-cell pyramid (`surface/streamer.blood`, `surface/tiles.blood`), AoSoA-8 AVX2 SIMD leapfrog orbits (`swarm/orbits.blood`, 0 gather/scatter shuffles), hierarchical 128 m / 16 m / 2 m analytical triangle DDA raycaster (`surface/query.blood`), 1D sort-and-sweep rigid broadphase up to 2,048 bodies (`surface/debris.blood`), local-culled & node-memoized A* (`surface/trail.blood`), reusable 6-plane frustum/transform SDK (`engine/spatial.blood`), zero-regrow GLB geometry decode (`assets/geometry.blood`), persistent dynamic instance VBOs (`graphics/mesh.c`), incremental polyphase terrain mipmaps (`land.c`), and dirty-subrect HUD fast paths (`desktop.c`).

High replay rows show the middle of three rotated uncapped offscreen runs (`--profile`, 1600 × 900, blocking pixel readback, 0 frames over 16.67 ms across all runs). Balanced and Low show one uncapped offscreen run each.

| Workload | Profile | Median | p95 | p99 | Worst | Streaming / GPU note | Peak RSS |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| `--crossing --replay` (1,380 f) | High (3 runs) | 3.24 ms | 3.87 ms (3.83–3.91) | 4.09 ms | 7.56 ms (7.50–7.56) | 65 prefetch: 4.23 p95 / 4.39 max; stream avg 0.02 ms; GPU 2.98 / 3.52 ms; max rebase err 0.0073 / 255 | 269 MiB |
| `--crossing --replay` (1,380 f) | Balanced (720p) | 2.29 ms | 2.83 ms | 3.38 ms | 6.58 ms | 65 prefetch: 3.54 p95 / 3.78 max; GPU 2.07 / 2.46 ms; max rebase err 0.0073 / 255 | 277.9 MiB |
| `--crossing --replay` (1,380 f) | Low (540p) | 1.44 ms | 1.96 ms | 2.25 ms | 5.74 ms | 65 prefetch: 2.34 p95 / 2.51 max; GPU 1.22 / 1.52 ms; max rebase err 0.0065 / 255 | 269.7 MiB |
| `--islands --replay` (1,260 f) | High (3 runs) | 3.65 ms | 4.42 ms (4.42–4.44) | 6.42 ms | 8.59 ms (8.50–8.72) | 99 transfers: **3.30 med** / 6.77 p95 ms; stream avg 0.04 ms; GPU 3.45 / 4.14 ms | 275 MiB |
| `--islands --replay` (1,260 f) | Balanced (720p) | 2.62 ms | 3.26 ms | 5.28 ms | 7.69 ms | 99 transfers: 2.90 med / 6.25 p95 ms; GPU 2.39 / 2.85 ms | 277.5 MiB |
| `--islands --replay` (1,260 f) | Low (540p) | 1.66 ms | 2.52 ms | 4.36 ms | 7.63 ms | 99 transfers: 2.37 med / 5.99 p95 ms; GPU 1.47 / 1.75 ms | 269.7 MiB |
| `--stars 1000000 --replay` (1,920 f) | High (3 runs) | 3.50 ms | 4.72 ms (4.71–4.75) | 6.42 ms | 9.23 ms (9.19–9.36) | GPU 3.35 med / 4.32 p95 ms; 0 hitches | 289–298 MiB |

Compared against the pre-sprint 28 December RTX 4050 High baseline (`a51a89b2ea9d`), p95 frame time dropped **53.0%** on archipelago chart transfers (`9.40 → 4.42 ms`, 99-transfer median `9.47 → 3.30 ms` = **2.87× faster**, worst `15.63 → 8.59 ms`), **45.8%** on the continuous crossing (`7.14 → 3.87 ms`, 65-frame prefetch max `15.03 → 4.39 ms` = **3.42× faster**, worst `15.03 → 7.56 ms`), and **34.0%** on the million-star round trip (`7.15 → 4.72 ms`).

### Core Engine CPU Microbenchmarks (`make engine-bench`, Blood `-O3`, single-core)

| Benchmark (`blood bench engine surface assets swarm routes`) | Median | p95 | Workload |
| --- | ---: | ---: | --- |
| `surface.bench_raycast_4km_accel` | **6.36 µs** | 6.45 µs | 16 analytical 4 km Rime rays (**398 ns/ray**, 128 m/16 m/2 m DDA) |
| `engine.bench_frustum_cull_4k` | **10.14 µs** | 12.03 µs | 4,096 bounding spheres vs 6 frustum planes (**2.47 ns/sphere**) |
| `surface.bench_visibility_horizon_cull` | **15.94 µs** | 16.19 µs | 1,024 patches + 64-bin azimuthal horizon occlusion + canopy |
| `swarm.bench_orbit_aosoa_simd` | **35.20 µs** | 35.52 µs | 65,536-body AoSoA-8 AVX2 leapfrog step (**0.54 ns/body**) |
| `surface.bench_debris_512_broadphase` | **67.77 µs** | 74.08 µs | 512 active colliding rigid bodies, 1D sort-and-sweep solver |
| `engine.bench_traffic_tick_10000` | **70.20 µs** | 76.29 µs | 10,000 autonomous ships 30 Hz lane tick |
| `engine.bench_traffic_pack_10000` | **144.21 µs** | 145.90 µs | 10,000 ships 3D sin/cos transform packing |
| `assets.bench_glb_multinode_decode` | **178.06 µs** | 190.05 µs | 2-node 2,048-tri GLB 2.0 parse, transform & normalization |
| `surface.bench_astar_dynamic_replan` | **239.37 µs** | 384.21 µs | Dynamic obstacle-aware A* + shortcut simplification on Rime |
| `engine.bench_traffic_32k_step_pack` | **672.49 µs** | 688.82 µs | 32,768 ships tick + hoisted-basis 3D packing |
| `surface.bench_patch_bounds_index` | **678.45 µs** | 714.39 µs | Full 4.2M-vertex `2049²` SIMD patch + 16 m macro-cell pyramid |
| `surface.bench_terrain_rime_strip` | **1.40 ms** | 1.80 ms | 64 × 2,049 = 131,136 Rime vertices (single core, 8-wide AVX2) |
| `surface.bench_terrain_ember_strip` | **1.86 ms** | 1.89 ms | 64 × 2,049 = 131,136 Ember vertices (single core, 8-wide AVX2) |
| `surface.bench_terrain_aster_strip` | **2.15 ms** | 2.31 ms | 64 × 2,049 = 131,136 Aster vertices (single core, 8-wide AVX2) |
| `routes.bench_routes_knn_graph` | **1.95 ms** | 1.98 ms | 2,400-star exact 7-NN spatial graph |

### Fixed 240-frame views and multi-threaded CPU workloads (High 1600 × 900)

| Workload | Median | p95 | Max | GPU med / p95 | Notes | Peak RSS |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| `--bench 240 --scene flight --island rime` | 3.77 ms | 3.86 ms | 4.37 ms | 3.66 / 3.75 ms | CPU cull 0.05 ms | 263.0 MiB |
| `--bench 240 --scene flight --island aster` | 3.52 ms | 3.61 ms | 4.09 ms | 3.41 / 3.49 ms | CPU cull 0.04 ms | 262.6 MiB |
| `--bench 240 --scene harbor` | 3.45 ms | 3.57 ms | 4.10 ms | 3.37 / 3.40 ms | CPU cull 0.03 ms | 263.2 MiB |
| `--bench 240 --stars 1000000` | 1.98 ms | 2.00 ms | 2.54 ms | 1.95 / 1.98 ms | 1M stars steady state | 143.7 MiB |
| `--bench 240 --scene planet --traffic 32768` | **1.95 ms** | 2.01 ms | 2.45 ms | 1.91 / 1.96 ms | **0.00 ms** CPU cull (was 0.60 ms / 2.73 ms total) | 121.6 MiB |
| `--bench 240 --scene walk --island aster` | 4.67 ms | 4.77 ms | 4.84 ms | 4.56 / 4.66 ms | Single-pass canopy+terrain cull 0.04 ms | 263.2 MiB |
| `--bench 240 --scene walk --island rime` | 4.15 ms | 4.26 ms | 4.77 ms | 4.02 / 4.12 ms | CPU cull 0.06 ms | 263.1 MiB |
| `--physics 120 --stars 1000000` | — | — | — | — | Serial **162.74 ms** (was 342.6 ms, **2.11× faster**, 0 shuffles); pool(12) **85.46 ms** (0.712 ms/step, DRAM-bound), checksum `6149265538819172050` | 91.1 MiB |
| `blood profile survey.main -- --all` | — | — | — | — | All 3 islands (`12.6M` verts) + pyramid + Rime A*/LOS + 2 Forge GLBs in **41.2 ms** (was **189.8 ms**, **4.60× faster**; insns **9.90B → 1.83B**, br-miss **2.04M → 179K**, allocs **264 → 175**) | 34.8 MiB |

### Capped 60 fps offscreen autoplays (RTX 4050 High, dummy audio)

| Run | Frames | Average | p95 interval | Max interval | Outcome | Peak RSS |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| `--game --autoplay --fps 60` | 3,200 | 60.0 fps | 16.73 ms | 16.92 ms | Beacon Rescue: 3 cells, stage 4 of 4 | 259.4 MiB |
| `--storm --autoplay --fps 60` | 3,520 | 60.0 fps | 16.73 ms | 16.80 ms | Storm Signal: 3 cells, stage 4 of 4 | 259.4 MiB |
| `--icebound --autoplay --fps 60` | 4,080 | 60.0 fps | 16.73 ms | 16.76 ms | Icebound: 3 cells, stage 4 of 4 | 259.8 MiB |
| `--crossing --autoplay --fps 60` | 2,850 | 60.0 fps | 16.73 ms | 17.02 ms | 2 region transitions, 1,380 steps (`0 hitches` verified on 600-f cap-threshold run) | 262.2 MiB |

Note on capped GPU timing: live frame-cap hitch thresholds now scale to the active FPS cap (`18.5 ms` at 60 fps, `35.0 ms` at 30 fps, yielding `0 hitches` in capped play), while NVIDIA power management still clocks the RTX 4050 down between paced offscreen frames (inflating `GL_TIME_ELAPSED` relative to uncapped `--replay --profile`). Real monitor display latency, live speaker listening, Intel iGPU re-benchmarking for this sprint, and unplugged battery/thermal behavior remain unverified.

## Baseline measurements prior to sprint (28 December 2026)

### Continuous flight on the RTX 4050

The [46-second route](docs/crossing.mp4) covers 5.06 km from Rime Sound to Ember Cay and back. The minimum clearance was 55 m. The first crossing required 64 terrain strips and one mipmap update. The return reused Rime's grid. High took 7.26 ms and 6.95 ms on the frames that changed regions.

| Profile | Internal resolution | Median | 95th percentile | Loading frames, 95th percentile | Worst frame |
| --- | --- | ---: | ---: | ---: | ---: |
| High | 1600 × 900 | 3.19 ms | 7.10 ms | 7.92 ms | 14.84 ms |
| Balanced | 1280 × 720 | 2.21 ms | 6.43 ms | 7.80 ms | 14.83 ms |
| Low | 960 × 540 | 1.42 ms | 5.66 ms | 6.89 ms | 13.78 ms |

Each row is one uncapped offscreen replay with 24 warm-up draws and 1,380 measured frames, including terrain work, rendering and a blocking pixel read. After timing, the replay freezes the camera and clock for four pairs of images across the two straits in both directions. The largest mean absolute channel change on High was 0.0061 on a 0–255 scale. The replay also checks that the chart can reuse a loaded neighbour.

Separate High runs measured peak process resident memory with Linux `wait4`. The crossing reached 260.3 MiB and the chart replay reached 274.0 MiB. These measurements include the renderer and driver allocations in the process. GPU memory is separate. Three 257 × 257 height previews occupy about 0.76 MiB before mipmaps.

With the 60 fps cap, the event loop averaged 60.0 fps over 2,850 frames. The 95th percentile was 16.73 ms and the maximum was 16.93 ms. This used offscreen video and dummy audio. Display pacing and speakers still need a live check for the crossing.

```sh
SDL_VIDEODRIVER=offscreen prime-run ./bin/parallax --crossing --quality high --replay
SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy prime-run ./bin/parallax --crossing --quality high --fps 60 --autoplay --frames 2850
```

## The archipelago on the RTX 4050

All three islands ran in one GL context. The 42-second scripted route goes from Aster's chart to Rime, Ember and back to Aster. `SDL_VIDEODRIVER=offscreen prime-run ./bin/parallax --islands --replay` runs it as quickly as the renderer allows, with the HUD and a blocking pixel readback. This samples 1,260 frames after warm-up. The 99 transfer frames are part of that total. Each switch generates and uploads 32 strips and uses a final frame to build mipmaps and activate the new grid. At 60 fps the 33 updates take about 0.55 s. Switching is possible while the chart is open.

| Profile | Internal resolution | Median | 95th percentile | Transfer 95th percentile | Worst frame |
| --- | --- | ---: | ---: | ---: | ---: |
| High | 1600 × 900 | 3.46 ms | 9.46 ms | 11.36 ms | 15.78 ms |
| Balanced | 1280 × 720 | 2.40 ms | 9.00 ms | 10.63 ms | 15.05 ms |
| Low | 960 × 540 | 1.54 ms | 8.45 ms | 10.22 ms | 14.34 ms |

Each row represents one offscreen run on 28 December. Initial measurements reached 27.03 ms on High. Building the patch bounds and chart as each strip arrives reduced work on the final frame. Results vary with load and driver caching. Each full CPU height grid is about 16 MiB. At most two grids are required, plus the current strip, patch index, chart and GPU resources. These figures describe terrain data only.

With the frame limiter enabled, **Icebound** completed stage 4 and collected three cells over 4,080 presentations at 60.0 fps, with 16.73 ms at the 95th percentile and a 17.04 ms maximum. This exercised the live event loop, simulation, audio queue and buffer swaps with offscreen video and dummy audio. The laptop display, speaker output and user input latency were outside this check.

```sh
SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy prime-run ./bin/parallax --icebound --quality high --fps 60 --autoplay --frames 4080
```

## Desktop checkpoint on laptop hardware

I built the unchanged 27 December source kit (`050fb428332c`) locally and tested each preset three times on each GPU. Preset order rotated between runs. The benchmark included 24 warm-up frames, the Beacon Rescue opening view for 240 frames and the separate 1,920-frame million-star round trip. It used 1600 × 900 hidden windows and a blocking GPU readback. The draw times exclude live audio, display synchronization and input polling.

| GPU | Preset | Rescue median | Trip median | Trip p95 | Trip max | Frames over 16.67 ms (of 5,760) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Intel | Low | 13.45 ms | 11.32 ms | 15.66 ms | 36.76 ms | 184 |
| Intel | Balanced | 21.12 ms | 17.47 ms | 23.86 ms | 42.21 ms | 2,987 |
| Intel | High | 31.45 ms | 23.88 ms | 33.39 ms | 47.58 ms | 4,237 |
| RTX 4050 | Low | 1.84 ms | 1.46 ms | 5.14 ms | 6.95 ms | 0 |
| RTX 4050 | Balanced | 2.90 ms | 2.30 ms | 6.05 ms | 8.18 ms | 0 |
| RTX 4050 | High | 4.35 ms | 3.28 ms | 7.24 ms | 10.47 ms | 0 |

Each median and p95 is the middle of the corresponding three run statistics. The maximum is the slowest individual trip frame. The desktop RTX 5070 Ti previously measured 1.02 ms median and 7.65 ms worst on High. See the [desktop measurements](docs/quality.txt) and [laptop measurements](docs/laptop.txt). The TripoSR installation was downloading packages during some runs.

For CPU orbits at one million bodies and 120 steps the median was **262.43 ms serial and 94.03 ms pooled**, a 2.79× improvement. Every run matched the desktop checksum `6149265538819172050`. This measures objects moving in a shared gravity field. The GPU draws the visible stars separately.

## Live Storm Signal playthrough

The commands below include the event loop, rendering, swap, frame limiter and the audio mixer using SDL's dummy output. The window ran on workspace 4. The first presentation is excluded. The values measure submission intervals, which cannot establish input latency or battery life.

```sh
SDL_AUDIO_DRIVER=dummy ./bin/parallax --storm --autoplay --quality low --fps 30 --frames 1740
SDL_AUDIO_DRIVER=dummy prime-run ./bin/parallax --storm --autoplay --quality high --fps 60 --frames 3480
```

Both live runs completed the mission with three cells and reached stage four. On this Wayland session the compositor settled on a 1512 × 912 window.

| Device | Scene | Frames | Average | 95th percentile interval | Longest interval |
| --- | --- | ---: | ---: | ---: | ---: |
| Intel, Low | 907 × 547 | 1,740 | 30.0 fps | 33.40 ms | 33.54 ms |
| RTX 4050, High | 1512 × 912 | 3,480 | 60.0 fps | 16.78 ms | 32.91 ms |

## Offline asset production

The CPU-only [TripoSR environment](tools/LOCAL.md) lives in `.parallax-cache/ai`, two folders above the Parallax folder and outside the synced project. It takes about 3.8 GiB including installation caches. The installer checked the 1,677,246,742-byte checkpoint, source and configurations. The generator verifies the model again and disables model downloads. Keep the cache for offline generation. Playing uses the finished GLBs alone.

| Input | CPU time including startup | Peak process RSS | Original triangles | Refined triangles | Blender time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lighthouse | 49.02 s | 3.44 GiB | 27,992 | 12,000 | 1.16 s |
| Beached rowboat | 44.53 s | 3.45 GiB | 27,970 | 11,999 | 0.81 s |

These are single successful runs using a 256³ grid, a 28,000-face target, a 1024² texture and eight PyTorch threads. The desktop lighthouse took 21.95 s. The first boat process was interrupted before export. Both refined GLBs retained their embedded PNG byte for byte. Blender 5.3.0 ran in background offline mode. No cloud inference or API key was needed.

These two test models stay in `imports/` and are not part of the kit. The packaged [lighthouse](models/lighthouse.glb) and [rowboat](models/rowboat.glb) come from [Forge](forge/) code, not from a picture.

To make another prop without overwriting these files, choose fresh names and run the following with a local reference image.

```sh
python3 -I -B tools/generate_local.py /path/to/your-picture.png --name shore-study --grid 256 --faces 28000
python3 -I -B tools/refine_blender.py imports/shore-study.glb --name shore-study-low --triangles 12000 --smooth 2
./bin/parallax --scene harbor --model imports/shore-study-low.glb
```
