# Parallax 0.1.0 portability and local releases

The engine pins Blood **0.0.24**. The authoring host uses SDL3, platform OpenGL and the platform C/math libraries. The GPU text and shape pass uses the bundled DejaVu atlas. Embedded GLB textures use stb_image. See [notices and sample provenance](THIRD_PARTY_LICENSES.md) before considering external distribution.

## Historical build coverage on 28 December 2026

These checks describe the previous development build. Use the verification procedures below to test the current source on your machine.

| Target | Evidence from Linux x86-64 | Remaining checks |
| --- | --- | --- |
| Linux x86-64 | Native compiler, SDL3 host, offscreen OpenGL and local bundle installation | Repeat real-window input, pacing and speaker checks on the intended display |
| Linux arm64 | Survey and desktop Blood code compiled to AArch64 ELF objects | Native dependencies, link and run |
| macOS arm64 | Survey and desktop Blood code compiled to Mach-O arm64 objects | Apple SDK headers, linker and real Mac. Local Clang lacks `AvailabilityMacros.h`. |
| Windows x86-64 | Survey and desktop Blood code compiled to x64 COFF objects. All nine host C files compiled with Wine CRT and SDL3 headers. Checked the host exports named by Blood. | Actual Windows SDK, SDL3 import library and runtime, platform linker, hardware verification |
| wasm32-wasip1 | Survey compiled to WebAssembly objects | WASI link and execution. Graphics would require a separate browser or GPU host. |

The desktop checks exercise the Blood side of the FFI. The Wine check also caught a Windows macro collision in the HUD. Matching symbol names alone cannot prove calling conventions, layouts or runtime behavior. Native links attempted for Survey on macOS and Windows failed on this Linux installation. Neither platform is a verified binary release. The engine still uses OpenGL. A future SDL_GPU backend could target Metal, Vulkan and D3D12 separately.

### Repeat the object checks

Run in `parallax/` with Python 3.11+, the pinned Blood compiler and Clang. Use a private temporary directory visible to the compiler outside Git. Set `BLOOD` for an alternate compiler path. The optional Wine check also needs `llvm-nm`, SDL3 headers and Wine headers under `/usr/include/wine/` as installed on Arch Linux.

```sh
python3 -I -B tools/px.py doctor --json
python3 -I -B tools/px.py cross-check
python3 -I -B tools/px.py cross-check --entry parallax.main
python3 -I -B tools/px.py cross-check --entry parallax.main --windows-host --target x86_64-pc-windows-msvc
```

The checks emit target-specific LLVM IR with Blood, compile every shard to an object with Clang, and remove the private output. Survey produced 46 objects per target and the desktop produced 65 on ARM64 and 66 on Windows in the Tempest object check. The Windows check compiled nine C files and matched 40 Blood `px_*` references to the compiled C definitions by name. It supplies a missing Wine SAL annotation as an empty macro.

### Verify the native host on Linux, macOS or Windows

Run `python3 -I -B tools/verify_native.py` from the kit on each target. On Windows use `py -3 -I -B tools/verify_native.py` in a native developer shell. Supply `--blood PATH` for a specific 0.0.24 compiler or `--temp-dir DIR` for a writable scratch directory outside Git. Install Python 3.11+, Clang, the native SDK and linker, SDL3 headers, library and runtime, and a working OpenGL 4.1+ desktop driver first. Ensure the SDL3 runtime is discoverable from a fresh directory.

The script copies the explicit source manifest into a temporary workspace, rejects links, isolates caches and runs offline. It checks and lints the workspace, builds and links Parallax, Forge and Survey, audits all islands, generates a station GLB, runs the hidden editor replay, completes Circuit, Salvage and Tempest on all three islands, verifies the moved player's file inventory and compares Harbor captures before and after relocating the exported player. A missing dependency or failed stage returns a nonzero status. Linux uses SDL offscreen video. Windows and macOS require a graphics session for hidden windows. The final PNG digest is specific to the tested renderer.

## Inspect an exported player

Every new player includes `REVIEW.json` with relative paths, file sizes, SHA-256 digests and an explicit list of GLBs for rights review. From the SDK run `python3 -I -B tools/player.py --verify path/to/export` before and after moving the player. Check for a zero exit status. A modified or extra file, missing notice or unexpected link fails verification. This local inventory is unsigned. Someone able to rewrite the entire folder can also replace its inventory. Preserve an independent copy. Review the [notices](THIRD_PARTY_LICENSES.md), models, source terms and runtime separately before any public release.

## Graphics and runtime

The [loader](graphics/gl_api.c) resolves recent OpenGL entry points through SDL3. The desktop requests 4.3 Core and retries 4.1 if context creation fails. GLSL 410 core, explicit sampler binding and fallbacks for texture storage and instanced drawing preserve the 4.1 path. Use `PARALLAX_GL41=1` to exercise compatibility code on Linux. A matching Linux capture only demonstrates parity on the tested driver.

On POSIX, the app stores onboarding and camera preferences in `studio-settings.txt` and the theme in `studio-theme.txt` under a writable absolute `PARALLAX_HOME`. Missing or invalid settings restore the defaults. For unattended Hub tests use `PARALLAX_SKIP_WELCOME=1`. Hidden captures normally open the Hub. Set `PARALLAX_SHOW_WELCOME=1` for a Welcome capture. The optional illustration and title use [the Blender source](tools/render_welcome.py) and [the atlas generator](graphics/build_font.py). Missing assets fall back to native shapes and the standard font.

The generated atlas in [shaders/ui_font.bin](shaders/ui_font.bin) and its [glyph metrics](graphics/ui_font.h) require no system fonts. [build_font.py](graphics/build_font.py) uses Pillow for optional regeneration. Python handles project scaffolding, local updates and packaging. The compiled scene runtime has no Python dependency. The tested host uses SDL 3.4.22 and Clang 23.1.5. Source-kit generation currently uses Linux file descriptor operations in [pack.py](tools/pack.py).

## Studio appearance

The Hub and editor start in **Ink**. Use **F12** or the theme button to switch to **Proof**. On POSIX, set `PARALLAX_HOME` to an existing, writable absolute directory to keep your choice across launches. The editor stores `ink` or `proof` followed by one newline in `studio-theme.txt` there. It replaces the file atomically on a switch. A missing or malformed file starts in Ink. If the directory is unavailable or the platform lacks this persistence path, a switch applies for the session.

To compare both palettes without reading or changing your saved preference, run these commands separately from the SDK root. Either override still allows switching while Studio runs.

```sh
PARALLAX_THEME=ink ./bin/parallax --hub
PARALLAX_THEME=proof ./bin/parallax --hub
```

The theme is independent of a project's lighting, gameplay, revisions and exported player. See [Studio](STUDIO.md) for the tour, shortcuts and project formats.

## Local projects

[Game authoring](GAMEPLAY.md) covers the Circuit template, the explicitly trusted local build and its relationship to ordinary scene players. [Studio](STUDIO.md) covers project v4 and migration limits. The verifier checks matching times for the two shared layouts and per-world timings for the shorter Aster village and its Rime and Ember counterparts. Project MCP needs POSIX directory locking. The non-POSIX editor and exporter use file checks and require single-writer discipline.

```sh
python3 -I -B tools/px.py new projects/first_grid
python3 -I -B tools/px.py new projects/harbor_demo --template harbor
./bin/parallax --project projects/first_grid
./bin/parallax --play-project projects/harbor_demo
```

Use empty destinations. A name alone creates an empty construction grid with five generated GLBs ready to place. Pass `--world aster` for a blank island. Harbor starts with a lighthouse and a lookout. Each project stores relative model paths and `scene.pxs` in a schema 1 `parallax.json`. Hosts predating the grid require an island world. Legacy manifests with no world retain Aster. Keep the full project together. The four vendored packages are `engine`, `surface`, `assets` and `swarm`. The generated `main.blood` is a separately compilable headless SDK probe. Opening an authored scene does not execute arbitrary project code. Legacy headless-only projects still build independently. To author a scene, start a fresh scene project and migrate any application logic deliberately.

## Signed offline bundles

A **trusted** installed copy of `tools/px.py` can create, verify and install local bundles. No online feed, service registration, background checks, automatic key discovery or system changes are involved. Use a separately trusted Ed25519 public key and OpenSSL 3+ on the invoking system. Keep private keys outside project and bundle directories.

### Private release rehearsal

Use a fresh work directory for every rehearsal. The following creates a disposable local test identity. Its signature tests the mechanism and conveys no publisher identity. Supply an existing private work directory as `PX_TEST_ROOT`.

```sh
set -eu
test -n "$PX_TEST_ROOT"
work=$(mktemp -d "$PX_TEST_ROOT/px-demo.XXXXXXXX")
openssl genpkey -algorithm Ed25519 -out "$work/test-only.pem"
openssl pkey -in "$work/test-only.pem" -pubout -out "$work/verify.pem"
make all bin/forge bin/survey kit
python3 -I -B tools/px.py bundle --kit bin/parallax-kit.tar.gz \
  --blood-archive ../.blood-tools/blood-0.0.24-linux-x86_64.tar.gz \
  --sign-key "$work/test-only.pem" --with-host --with-survey --out "$work/bundle"
rm -- "$work/test-only.pem"
export PARALLAX_HOME="$work/hub"
export PARALLAX_UPDATE_KEY="$work/verify.pem"
feed="$work/bundle/parallax-release.json"
python3 -I -B tools/px.py update --home "$PARALLAX_HOME" --feed "$feed" --public-key "$PARALLAX_UPDATE_KEY"
python3 -I -B tools/px.py update --home "$PARALLAX_HOME" --feed "$feed" --public-key "$PARALLAX_UPDATE_KEY" --apply
"$PARALLAX_HOME/engines/0.1.0/bin/parallax" --hub
```

Alternatively, start the Hub with both exported variables set, choose **Settings → Updates → Choose signed file** and select `parallax-release.json`. Check the name and confirm **Verify and install**. The panel checks file availability and the public key header. The installer verifies the signature before publishing an engine. The Hub passes the trusted key explicitly. The CLI accepts `PARALLAX_UPDATE_KEY` as its default. Never take the public key from an untrusted feed. The running editor keeps its current engine. Launch the installed executable for the new version. Existing projects retain their own versions.

- `bundle` requires a fresh output directory. It includes the source kit, the original locally supplied compiler archive, a schema 2 manifest and a detached `.sig`. The optional `--with-host [BIN_DIR]` includes exactly the release Parallax and Forge executables from `bin/` or a specified directory. Add `--with-survey` to also pin and install the Survey executable needed by MCP terrain tools. Build all selected programs from the same revision. Older updaters accept the two-executable form. Use this SDK’s updater for the three-executable form. Architecture checks cannot establish which source produced a binary. With fixed inputs and an Ed25519 test key, the payload and signature bytes repeat exactly.
- `update` without `--apply` checks the manifest and reports the candidate. Applying it verifies the kit and matching toolchain pins, compiler archive, platform, and optional executable hashes before publishing a version directory. The compiler must match a locally pinned 0.0.24 release digest in [px_release.py](tools/px_release.py), retain its notices and standard store, and pass a local version probe. Extending compiler support needs a reviewed digest and compatibility tests.
- Each version uses `$PARALLAX_HOME/engines/<version>/` with compiler files in `.blood-tools/<pin>/`. A source-only signed bundle without `--with-host` needs a local build after installation. Existing slots reject replacement with a different kit or binary set. Use a distinct version for each release, or a fresh home for test builds. Reapply a previous verified feed to select that version. `state.json` records the active slot. Serialise updates per home and protect the local installation from untrusted writers. The directory and state file are separate renames. If a process stops between those steps, reapply the same verified bundle. The installer compares all distributed files against a fresh staging copy before reactivating a slot. Changed files are preserved and activation is refused.
- The original `release-manifest` and `install-slot` commands support trusted local source archives. A schema 1 unsigned feed offers checksum matching only and cannot install a compiler. Keep this compatibility path separate from signed installations.

## Project upgrades and rollback

Close the project in the editor and stop any writers. Give the upgrade command the actual target SDK directory. It reads the engine version and toolchain pin from its manifests and rejects inconsistent project pins before touching files.

```sh
python3 -I -B tools/px.py upgrade-project projects/first_grid --sdk "$PARALLAX_HOME/engines/0.1.0"
python3 -I -B tools/px.py rollback-project projects/first_grid --snapshot "$SNAPSHOT_ID"
```

Use the snapshot ID printed by the upgrade to undo it. A reverse operation also prints a new ID. The transaction replaces only the vendored SDK, `workspace.blood`, `parallax.json` and their two manifest backups. Previous files remain under `.px-history/<id>/old/`. A failed rename restores the prior state. If the process stops during the swap, confirm no writer is running and run `python3 -I -B tools/px.py recover-project projects/first_grid`. An unrecognized staging directory without a journal requires inspection. The tests exercise process interruption, not sudden loss of storage power.

Run `python3 -I -B tools/test_px.py -v` to repeat the CLI and recovery checks. The full signing and compiler test needs OpenSSL plus the original matching compiler archive. Set `PX_BLOOD_ARCHIVE` to its absolute path when testing an extracted kit. Tests use temporary copies and a temporary signing key. Nothing is published. Public distribution remains gated on native verification, asset provenance and the creator's license decision.
