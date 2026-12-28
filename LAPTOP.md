# Benchmarking Parallax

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

## Windowed timing on 28 December 2026

Open the same new Rime Sound project at its default Tempest start. These commands exercise the live event loop with a finite run. Omit `prime-run` on the integrated GPU. Use `--quality low --fps 30` for the lighter profile.

```sh
make all
python3 -I -B tools/px.py new projects/windowtest --template tempest --world rime --look cinematic
PARALLAX_PRESENT=1 SDL_VIDEO_DRIVER=x11 prime-run ./bin/parallax --play-project projects/windowtest --quality high --safe-fx --mute --fps 60 --frames 264 --profile
```

The optional [presentation log](graphics/present.h) measures wall time between SDL swap returns. `before_draw` includes input, simulation and streaming before the host draw call. `draw` includes submission and any driver waits in that call. `limiter` is time spent at the software cap, and `swap` covers SDL_GL_SwapWindow. The GPU column uses delayed GL_TIME_ELAPSED samples matched to the original swap. GPU work overlaps CPU time. The newest queries may be pending at exit. No forced GPU drain occurs. The existing Blood profile has its own window and counts presentation inside draw.

The first 24 swaps warm up. Up to 10,000 subsequent samples are retained. A hitch exceeds 1.5 times the cap period, or the initial display period when uncapped (60 Hz fallback for unknown refresh). The separate 16,666,667 ns counter is sensitive to even small variations at a 60 FPS cap. A noninteractive benchmark or replay produces no presentation log.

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

The older offscreen results below come from a development build with different sample assets. Re-run the commands on your checkout to establish a local baseline.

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

## Repeat the measurements

1. Build the SDK with `make all` and create one Tempest project as shown above. Keep its saved layout, seed and models unchanged.
2. Set the SDL video driver to `offscreen` and audio driver to `dummy` for unattended tests. Choose one GPU and confirm its name in the log. The optional `prime-run` wrapper selects the discrete GPU on supported Linux hybrid systems. Omit it to use the default device.
3. Repeat the same command at `--weather 0` and `--weather 100` for all three quality levels. Keep the pre-roll, capture policy and resolution identical. Record each launch including outliers.
4. Run `make bench` for repeated fixed-view and simulation workloads. Use `make engine-bench` for individual CPU kernels. To test the full journeys run `./bin/parallax --stars 1000000 --replay`, `./bin/parallax --islands --replay` and `./bin/parallax --crossing --replay`. Measure physical presentation with an actual window separately.

For interactive use, `make road` selects Low at 30 fps and `make rtx` uses PRIME with High at 60 fps. Append `PLAY=--storm` to launch Storm Signal or `PLAY=--hub` to open the project list.

## Optional historical comparisons

The archived JavaScript reference inputs are separate from this repository. `make compare` requires Node and `PARALLAX_SIM_JS`, the path to the matching reference script. The graph harness verifies a pinned digest before running the script. `make measure` also needs `PARALLAX_BASELINE_HTML` pointing to the corresponding page, a local `playwright-core` installation and Chromium. Set `CHROME_PATH` if Chromium is installed elsewhere. Only use trusted local copies. The standard test and benchmark targets work without these files.
