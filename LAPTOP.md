# Benchmarking Parallax

These historical measurements come from an earlier development build with different sample assets. Re-run the commands on your checkout to establish a local baseline.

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
