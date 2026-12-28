# Parallax · Islands and rescues

For the current showcase start the [Tempest rescue](TEMPEST.md). The [Workbench](STUDIO.md) includes the village template, axis handles and an agent review panel. The original exploration and mission controls follow below.

Start with `./bin/parallax` for the [Project Hub and editor](STUDIO.md). This guide covers the samples accessible from the Hub or their original launch options.

## Fly between islands

From this folder, run `./bin/parallax --crossing --autoplay`. The aircraft starts on Rime's southern coast, flies to Ember and turns back. Autopilot releases the controls after 46 seconds. Move or drag to take over earlier. **Space** pauses, **H** toggles the instruments, and **Q** quits. For a manual departure, omit `--autoplay`.

The same crossings work in ordinary free flight after a chart landing. Take off with **Enter**, steer with the arrow keys or drag, and fly forward with **W**. Use **E** to climb and **C** to descend. The heading display names the neighbouring regions and highlights your direction of travel when flying forward.

| Flying from | West at 270° | East at 090° |
| --- | --- | --- |
| Cape Aster | Map edge | Rime Sound |
| Rime Sound | Cape Aster | Ember Cay |
| Ember Cay | Rime Sound | Map edge |

The map is a finite strip. The two outer ends and the northern and southern edges stop the aircraft. A region name changes over the water, before you reach its shoreline. If you turn straight back, the previous island is still in memory. Flying across keeps your height, heading, lighting controls and time of day. Each island has its own objects, editor undo history and layout save. Loose crates and the local lamp reset on a change of region. Rescue missions stay inside their own play areas.

## Explore the three islands

Run `make islands`. On the chart choose an island with the mouse or **1–3**. A dim chart means the previous island is still active. Wait for the new chart to select a pin or press **Enter** to queue the scenic approach. Switching choices cancels the queued flight. **L** or **Esc** closes the chart and cancels a pending transfer. A neighbouring island already loaded during free flight can open immediately.

| Key | Island | What to look for |
| --- | --- | --- |
| 1 | Cape Aster | Green volcanic slopes and the original harbor |
| 2 | Rime Sound | A narrow fjord under the aurora, with snowfall and snow-covered pines |
| 3 | Ember Cay | Banded sandstone terraces above a flooded caldera |

**Enter** skips the descent or lands the aircraft after arrival. Fly with **WASD** (hold **Shift** for a 1.6× speed boost in manual free flight) and **E/C**. **L** on the surface jumps to the chart, **P** flies back to orbit. Press **F1** (or **?**) for the in-app Controls & Shortcuts card and **F3** for the live Engine Telemetry overlay (FPS, CPU/GPU frame times, stage breakdown, patch counts and region status). Selecting a different island on the chart sets its default approach and lighting. In the inspector (**I**), **Shift+Arrows** nudges by 5 m, **Shift+1/2** rotates by 45°, **Z** / **Shift+Z** (or **Ctrl+Y**) undoes and redoes up to 64 edits, and **K/L** save and load the current island's layout and lighting. For custom-resolution offscreen stills, pass `--capture FILE.png --size WxH` (`800..3840` × `450..2160`).

## Icebound

Run `make icebound` to play on Rime Sound. Retrieve the batteries and bring them to Pip. The direct route to the lighthouse crosses seawater. Walk around the inlet with Pip. On the north-up map the gold dot is Pip, the gold line marks the calculated route, and the turquoise arrow is you. Your marker stays at the edge if you leave the map. Meet Pip on the far bank and press **Enter**.

## Beacon Rescue

From the Parallax folder, run `make rescue`. For a quieter game on a slower PC, run `make` once and then `./bin/parallax --game --quality low --fps 30 --effects-only`.

## How to play

1. Three batteries are missing. Walk into each glowing battery to collect it. The compass points to the nearest one. **Enter** turns you toward it. Press **W** to walk forward.
2. Bring all three to Pip, the little robot. Stand within 3.4 metres and press **Enter**.
3. Follow Pip along the shore. Pip stops if you fall more than eight metres behind and resumes when you're within five metres.
4. At the lighthouse, stand beside Pip and press **Enter** to bring back the light. The timer records the duration of this round. There is no time limit or penalty for going slowly.

Use **WASD** to walk, drag or use the arrows to look and press **J** to jump (with 110 ms coyote time and pre-landing jump buffering). **Space** pauses, **9** toggles background sound, **M** mutes everything, **R** restarts, **F1** shows controls, **F3** toggles engine telemetry, and **Esc** or **Q** quits. Press **Enter** after winning to play again. Each mission is independent and has no permanent score history.

## Storm Signal and checkpoints

Run `make storm` for a different pickup trail and a two-leg escort. In the rain, follow Pip to the boat first. When the compass reads **PIP** and you're within 3.4 metres, press **Enter** to call shore. A radio response confirms the call and Pip starts the second leg. At the tower press **Enter** again to restore the beam. The squall eases.

In all three missions **K** saves and **L** loads. A successful load pauses until you press **Space**. The save records collected cells, the mission stage, the radio call, the elapsed time and Pip's progress. You resume at the search start or near Pip. In Icebound, loading during the escort places you slightly behind Pip along the planned path. Camera direction, a jump in progress, and short-lived effects reset. **R** starts a new round and leaves the save alone. Files are `bin/beacon.pxsave`, `bin/storm.pxsave` and `bin/icebound.pxsave`, separate from editor layouts. A later save replaces the same mission's previous one. Give sync time to finish before switching machines.

Add `--autoplay` to any mission to watch a live playthrough. For example, run `./bin/parallax --icebound --autoplay`. Walk, drag, jump or press Enter to take over. The controller uses the film's ordinary movement and interaction commands. See the [performance guide](LAPTOP.md) to compare GPU presets.

## Sound

The Blood mixer produces footfalls, Pip's servo sounds, pickup and delivery cues, the beacon relay, landings, crate impacts, wind and surf. Use `--effects-only` for cues without ambience, or `--mute` for silence.

## Graphics in plain language

| Feature | What you see | Current implementation |
| --- | --- | --- |
| Anti-aliasing | Smoother diagonal lines and railings | Balanced and High use a fast, edge-aware filter before drawing the interface. It works on the current frame and can leave some shimmer in motion. |
| Anisotropic filtering | Sharper painted surfaces viewed at an angle | Up to 4× or 16× on model textures when the driver supports it. The startup log prints the actual setting. |
| Occlusion | Softer darkening where objects meet and light has trouble reaching | Terrain considers local ridges. Balanced adds smooth 6-tap jittered screen-space contact AO and High uses 12-tap jittered contact AO. Packed ORM maps supply per-model occlusion. |
| Visibility culling | Better performance by skipping unseen terrain and foliage | Blood runs a single-pass frustum + conservative 1D horizon-occlusion culler shared across terrain and biome-culled canopy batches. Canopy shaders reject off-screen trees and empty sky pixels before noise evaluation. |
| Materials | Wood, painted metal, snow and cliff strata respond distinctly to light | The importer handles multi-node hierarchies, multi-primitive meshes, embedded color/normal/ORM/emissive maps and automatic sRGB+ORM palette synthesis for multi-material untextured GLBs. Terrain renders triplanar cliff strata, alpine snow/sastrugi and damp sand. |
| Shadows | Soft penumbras and drifting cloud shadows across land, sea, trees and props | A 1024²–3072² sun depth map uses interleaved-gradient-rotated 8-tap Vogel-disk PCF. Drifting cloud shadows project continuously from the 2600 m cumulus deck. Local lights add illumination without casting shadow maps. |
| Ray tracing | Follow light paths for reflections or shadows | Water already traces reflected rays against the height map. Hills can block direct light. Hardware ray tracing, full-scene ray reflections and path tracing are outside this renderer. |

## Choosing a preset

Set `--quality low`, `--quality balanced` or `--quality high` when launching a game, an editor session or an export. The default is High. Use `--fps 30` or `--fps 60` to cap a live game. With `--fps 0`, the default, Parallax requests display synchronization. The cap cannot make a slow device draw faster. Captures and films use their own timing.

The game scales the 3D scene while the interface retains its full resolution. For a 1600 × 900 output the profiles use the following budgets.

| Preset | Scene | Shadow map | Filtering limit |
| --- | --- | --- | --- |
| Low | 960 × 540 | 1024² | 1× |
| Balanced | 1280 × 720 | 1536² | 4× |
| High | 1600 × 900 | 3072² | 16× |

See [Cinematic](CINEMATIC.md) for project lighting, [performance measurements](LAPTOP.md) for reproduction steps and [platform coverage](PORTABILITY.md) for native dependencies.
