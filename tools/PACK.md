# Parallax source kit and Linux Studio

## Run the prebuilt Linux Studio

Use a fresh directory on a Linux x86-64 machine. Verify the archive digest against the value supplied by the builder before extracting a trusted build. Keep the entire `Parallax` folder together when moving it. The launcher and the `parallax` SDK directory inside it have different names on a case-sensitive disk.

```sh
tar -xzf /path/to/Parallax-Studio-linux-x86_64.tar.gz
(cd Parallax && sha256sum --check --quiet SHA256SUMS)
./Parallax/Parallax
```

The launcher opens the Project Hub. On first launch choose **Enter Parallax** on the Welcome screen. Set `PARALLAX_SKIP_WELCOME=1` to go straight to the project list. An agent can use the same launcher as its local stdio MCP command with the single argument `--mcp`. See [MCP roles and tools](MCP.md) before granting write access. The launcher leaves client configuration and system packages alone.

Settings live in `$PARALLAX_HOME`, which defaults to `$XDG_DATA_HOME/Parallax` or `$HOME/.local/share/Parallax`. Both entry points use `$PARALLAX_PROJECTS`, defaulting to `$PARALLAX_HOME/Projects`. The Parallax launcher creates missing directories. The separate `./start studio` route uses the Direct library described in [first steps](../ONBOARDING.md). Use absolute writable paths without symlinks. Set both variables in Studio's environment and the agent client to use a different library. Back up that library separately.

| Capability | Requirements on the target machine |
| --- | --- |
| Studio and native games | Linux x86-64, a compatible glibc, SDL3 (`libSDL3.so.0`), desktop OpenGL 4.1+ (`libGL.so.1`) and a graphics driver. Studio uses `/bin/sh`, `readlink` and `mkdir`. The default Blood build targets Intel Haswell or AMD Zen and newer. |
| Project creation, MCP and desktop export | Python 3.11+ with the standard library. Project MCP needs POSIX directory locking. Native export checks the result in an OpenGL context. Data-only projects use the included executables and need no compiler. |
| Browser export and inspection | Node.js 22.7+ for local export validation. Browser captures also need sandboxed Chrome or Chromium, Playwright for Node and working graphics. [Browser setup](MCP.md) describes the environment variables. |
| Trusted [game code](../GAMECODE.md) | Blood 0.0.26 with its standard store, Clang 16+, native development libraries and linker. WebAssembly builds also need `wasm-ld` from LLD. The compiler edition includes Blood. The other tools are system dependencies. |

`Parallax/BUILD.json` records the engine and compiler pins, source kit digest, optional compiler archive digest, direct shared libraries and highest glibc symbol version required by each of the eight programs. Check these before moving a build to an older distribution. For example, a build here with glibc 2.44 and SDL 3.4.22 requires glibc 2.43 for Studio and 2.42 for the helpers. Consult the actual archive for your build.

## Make a local Studio archive

Start in the source root with the [native build prerequisites](#rebuild-from-a-clean-extraction), Python 3.11+ and GNU `readelf` from binutils. Use the full original Blood installation so the packer can include the matching runtime notices. Build all seven release binaries from the same revision. If you changed browser gameplay, rebuild `browser/play/play.wasm` with `make play-web` first.

```sh
export BLOOD="/path/to/blood-0.0.26/blood"
export CACHE="$HOME/.cache/parallax-rebuild"
make -B -j1 all bin/player
python3 -I -B tools/pack_studio.py
```

This writes `bin/Parallax-Studio-linux-x86_64.tar.gz` and prints its SHA-256 digest. To also make `bin/Parallax-Studio-linux-x86_64-with-blood.tar.gz`, pass the original local compiler archive. The packer checks its [pinned SHA-256](px_release.py), licenses, standard store and compiler version before including it under `Parallax/parallax/.blood-tools/0.0.26/`.

```sh
export PX_BLOOD_ARCHIVE="/path/to/blood-0.0.26-linux-x86_64.tar.gz"
python3 -I -B tools/pack_studio.py --compiler "$PX_BLOOD_ARCHIVE"
PARALLAX_STUDIO_GL_TEST=1 PARALLAX_STUDIO_NODE_TEST=1 python3 -I -B tools/test_pack_studio.py -v
```

`--playwright "/path/to/node_modules/playwright"` also ships Playwright with its licence and notices in `Parallax/browser-preview/`. Then an agent sees web pages without an installation. It still needs Node.js and Chrome or Chromium.

The test uses temporary libraries and paths containing spaces. The GL option exercises the extracted Hub, MCP project creation, editor and desktop export. Adding the Node option compares the exported browser replay digest with the desktop result. Setting `PX_BLOOD_ARCHIVE` checks the compiler edition too.

Both editions package the [reviewed file list](pack.py) plus `bin/{parallax,forge,survey,play,character,sound,picture,player}`, the launcher, notices, build report and checksums. The source kit and its [licenses](../THIRD_PARTY_LICENSES.md) are under `Parallax/parallax/`. The smaller edition keeps Blood notices in `Parallax/Blood-0.0.26/`. No other files from the working tree's `bin/` directory are collected. The packer replaces a regular output only after completing the new archive. Repacking identical inputs with the same packaging tools produces the same bytes. These local archives are unsigned. Keep the outer digest independently and use the [signed release tools](../PORTABILITY.md) for trusted updates.

## Make a source kit

Run `python3 -B tools/pack.py` from the Parallax directory on Linux with Python 3.11 or later. This writes `bin/parallax-kit.tar.gz` and prints a SHA-256 digest. It only replaces a previous regular kit file once the new archive has been completed.

The archive has a single top-level directory named `parallax/`. It contains source, tests, shaders, the Makefile, local tools and guides, and the sample models. A script in the kit makes every one of them, see the [list](../THIRD_PARTY_LICENSES.md#sample-models-and-content). The two example layouts are `layouts/twins.pxs` and `layouts/harbor.pxs`. Run `make run` for the [Hub and editor](../STUDIO.md). Run `make islands` to explore, or play the three included missions with `make rescue`, `make storm` and `make icebound`. The manifest in [pack.py](pack.py) names every included file. Keep it in sync with the build when adding a source file.

It excludes personal imports, other layouts, editor saves, build products, model weights, caches, version history and recordings. Some guide links point to captures or comparison projects that remain on the original machine. Check rights to bundled assets before distributing the kit outside your team.

## Rebuild from a clean extraction

Blood 0.0.26 warns about optimized builds with Clang 23.1.5. Linux Beta 3 was built with Clang 22.1.8. On a system with several versions, set `BLOOD_CC` to the absolute path of the chosen Clang driver and put that same driver first on `PATH` for the C checks. Keep the driver version fixed for byte comparisons of native and Wasm builds.

Use an empty destination. The Linux build needs Blood 0.0.26 with its matching standard library, GNU Make, Clang, SDL3, OpenGL 4.1 or later and the corresponding development headers. The archive does not bundle the compiler. Point `CACHE` to a writable directory **outside the entire Git checkout**. Blood refuses a cache inside a checkout, including one under `bin/`. Replace both paths with your own.

```sh
tar -xzf /absolute/path/to/parallax-kit.tar.gz
cd parallax
export BLOOD="/path/to/blood-0.0.26/blood"
export CACHE="$HOME/.cache/parallax-rebuild"
make
SDL_VIDEODRIVER=offscreen XDG_CACHE_HOME="$CACHE" __GL_SHADER_DISK_CACHE_PATH="$CACHE" \
    ./bin/parallax --scene harbor --capture bin/smoke.png
```

Check `bin/smoke.png` and the printed OpenGL device. For the procedural tower, add `--model models/lookout.glb` and give the capture a fresh name. Use `make check test` for further verification. The standalone renderer needs no Tripo login, AI weights or network connection. Optional local AI setup and comparisons with other projects have separate requirements.

## Verify a handoff

Run `make crossing` for the continuous flight on the default GPU. For a quiet test, use `SDL_VIDEODRIVER=offscreen ./bin/parallax --crossing --replay`. It checks the eastbound and westbound transfers, including the previous island's cached chart.

Check the digest with `sha256sum bin/parallax-kit.tar.gz` before copying, then compare it with the digest at the destination. A second run of the packer with unchanged inputs and the same Python and zlib versions should produce the same digest. File order, timestamps, permissions and archive owner metadata are normalized. The script reads files directly from disk, including changes you have yet to commit.
