# Parallax roadmap

The current release is a source build for Linux x86-64. You can create an island project, fly through it, review an agent’s proposal, run a playtest and export a native player. [Tempest](TEMPEST.md) ties these pieces together in one short rescue. The goals below describe future work. Each has a playable or measurable check for completion.

## 1. Frame pacing and moving objects

**Available now.** The [windowed profiler](LAPTOP.md) separates host work, software limiting and swap calls. It matches delayed GPU queries to the right swaps. [High Cinematic](CINEMATIC.md) follows ordered rigid parts across frames, discards old pixels on gate edges and supports an explicit camera-only comparison. The [replay checker](tools/motion_check.py) records matched frame crops and verifies the game outcome. Linux checks cover the three sample games, island changes, both directions of the crossing and the million-star journey.

- Measure foreground display presentation alongside CPU submission and GPU time. The current two-GPU windowed measurements stop at the driver return on a background workspace. Add actual presentation timestamps where supported, including during rapid streaming and resize.
- The [coastal renderer](LAPTOP.md) now skips hidden sky and water fragments. Use its GPU stage timings to isolate storm, shadow and contact-lighting costs on integrated graphics. Compare the same locations and camera paths, including worst frames.
- Carry stable instance IDs through reordering, add coverage for particles and foliage, and test thin silhouettes in motion. Keep the camera-only and spatial paths available.

## 2. Animated characters and world building

The [clip player](ANIMATION.md) animates Mara’s rigid joints. The GLB importer still handles static scenes. The [site inspector](SITE.md) shares exact footprint and approach tests with Survey and MCP agents.

- Add a small skinned GLB fixture, validate joint and weight bounds and test blending, looping and deformation in both editor and player. Reject unsupported inputs with an actionable message.
- Extend the single entrance strip to connected paths. Check slope and turning clearance for a walking character, then draw editable roads along feasible routes.
- Exercise undo, save and reopen on all three islands. Have an automated pilot complete the edited route and compare what the agent, editor and exported player see.

## 3. Native platform and release testing

[Portability checks](PORTABILITY.md) distinguish compilation from a working desktop player. The project MCP server currently depends on POSIX file semantics.

- Build from a clean checkout on Windows and macOS hardware. Verify shaders, controls, audio, high-DPI resizing, exports and cold starts on each target. Record the compiler, driver and hardware.
- Test interrupted writes, concurrent proposals and stale approvals on each supported filesystem. Keep unsupported operations explicit until equivalent safeguards exist.
- Run a clean-machine install and a full mission from the distributed player. Publish the corresponding source revision, notices and checksums with any future binary release.

## 4. A longer Tempest adventure

Today the player meets Mara, collects two parts, repairs a lens and guides the trawlers home. Standalone players can save and restore an exact scene’s objectives, inventory and timer above the harbor.

1. Add a recoverable backup for a damaged slot and a migration policy for revised scenes. Exercise interrupted writes, storage failures and manual takeover during replay. Preserve existing rescue checkpoints.
2. Let the player revisit a changed harbor and choose a second rescue. Make the weather, available equipment and survivor dialogue reflect the first trip.
3. Build both routes in the editor, playtest them through MCP and finish them manually in an exported game. Check that the route remains legible with flashes suppressed and sound muted.

Keep the original short mission available as a regression route. Discuss proposals and report reproducible problems in [GitHub Issues](https://github.com/L0nE-F0x/parallax-in-blood/issues).
