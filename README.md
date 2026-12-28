# Parallax

**An open-source 3D game engine and native editor built in [Blood](https://github.com/anomalyco/blood).** Build a scene in the Workbench, press **F5** to play it, then return to your edits. Review changes from local coding agents in the same window.

[Website](https://parallax-in-blood.netlify.app/) · [Start on Linux](#start-on-linux) · [Editor guide](STUDIO.md) · [MCP guide](tools/MCP.md) · [Roadmap](ROADMAP.md)

![Parallax Scene Workbench editing a lighthouse in Northpoint, with the scene tree, transform handles, inspector and asset library](https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/site/media/workbench-ink.webp)

**Open Northpoint.** [Download Northpoint](https://parallax-in-blood.netlify.app/media/Northpoint.zip), extract the ZIP and choose **Open** in the Hub. Select `Northpoint/parallax.json`. All eight models and the editable scene are included.

## Start on Linux

Parallax is tested on **Linux x86-64**. Install Git, GNU Make, Clang, Python 3.11+ and the development packages for SDL3 and OpenGL. The renderer targets OpenGL 4.3 with a 4.1 fallback.

Keep the **[Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24)** distribution together and add its executable directory to your `PATH`. You can also set `BLOOD` to the compiler’s absolute path.

```sh
git clone https://github.com/L0nE-F0x/parallax-in-blood.git
cd parallax-in-blood
make all
mkdir -p .studio
PARALLAX_HOME="$PWD/.studio" ./bin/parallax --hub
```

Choose **Enter Parallax** to open your project library. Use **Ctrl+K** to find a project or command. **Settings** (**Ctrl+,**) lets you choose Ink (dark) or Proof (light), set camera sensitivity and decide whether to show Welcome at startup. Press **F1** in the Hub or editor for a tour that highlights the controls in that window.

![Parallax Welcome with shortcuts for new projects, agent setup and the guided tour](https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/site/media/welcome-ink.webp)

### Your first edit

1. In **Project Hub**, press **N**, enter an unused name such as `tideline` and press **Enter**. You start with a blank metre grid. **Browse templates** offers optional landscapes and examples.
2. Drag a shape from the tray onto the grid. Select it and press **B** to frame it. Drag a handle to move or resize it. **F1** opens the guided tour and **F12** switches between Ink and Proof.
3. Press **F5** to play. Use **WASD** to fly and drag to look around. **Shift+F5** stops play and restores your camera, selection, unsaved edits and undo history.
4. Press **Ctrl+S**, then choose **Build**. Open the newest folder under `projects/tideline/builds/` and run `bin/tideline` there. Keep the export together. The player needs the same platform, SDL3 and OpenGL.

![The Switchyard graybox in Proof, with 32 placements built from the five starter shapes](https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/site/media/blockout-proof.webp)

**[Download Switchyard](https://parallax-in-blood.netlify.app/media/Switchyard.zip)** and open its `parallax.json` to edit the blockout. Select the first cube and press **F7** for the view above. In landscape projects, **I** checks [slope, water and approach clearance](SITE.md).

To explore without creating a project, press **Enter** in the Hub to open the Harbor sandbox. The [Workbench guide](STUDIO.md) covers GLB imports, material editing, draft recovery and command-line exports.

| Project Hub | Agent review |
| --- | --- |
| ![Project Hub in the light Proof theme with a tour, sample gallery and agent setup](https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/site/media/hub-proof.webp) | ![The Difference view highlights a proposed change to a lookout in orange](https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/site/media/agent-difference-ink.webp) |

## Review changes from MCP agents

Press **F2** in the Hub or Workbench to copy a local, proposal-only setup for your MCP client. Press **F4** to review pending edits. The [MCP guide](tools/MCP.md) covers client setup and permissions.

In this local demo a scripted lead and two workers use the Model Context Protocol over stdio. They propose new lighting and a taller lookout, playtest the proposed scene and measure frame times. Your saved scene stays untouched. Run from the repository root with a fresh output directory. No model account is required.

```sh
python3 -I -B tools/team_demo.py bin/crew-example
./bin/parallax --project bin/crew-example/library/Quay --fps 60
```

Press **F4** to open **Agents**. Compare **Saved**, **Proposed** and **Difference**, read the edits, then approve or reject each proposal. The demo writes `qa.json`, `profile.json` and `review.png` in `bin/crew-example/`.

To [connect your own clients](tools/MCP.md), set `PARALLAX_PROJECTS` to the absolute path of a shared local library. Set `PARALLAX_PROPOSALS_ONLY=1` for workers that should submit edits for review. The trusted server can edit directly. MCP permissions only govern tool calls. Clients with filesystem access can still write independently. Project coordination uses POSIX directory locks.

## Build with Blood

New projects include a Blood workspace with local copies of the engine, surface, assets and swarm packages. The editor and ordinary player export use built-in game rules. To change scoring or triggers in source, follow the [Circuit example](GAMEPLAY.md#change-the-rules-in-blood) and review the code before using the separate trusted build.

| What you want to work on | Where to start |
| --- | --- |
| Editor input, scene history and play mode | [Workbench](studio.blood) · [Project model](project.blood) · [Native widgets](graphics/studio.c) |
| Fixed 120 Hz simulation, triggers, quests and animation | [Engine](engine/) · [Joint clips](ANIMATION.md) · [Cargo physics](SALVAGE.md) |
| Terrain streaming, collision and pathfinding | [Surface](surface/) · [Site checks](SITE.md) · [Survey](survey/) |
| Procedural models and GLB loading | [Forge](forge/) · [Assets](assets/) |
| SDL3, OpenGL and audio | [Desktop host](desktop.c) · [Rendering](CINEMATIC.md) · [Weather](STORM.md) · [Sound](sound.blood) |
| Large scenes and travel routes | [Swarm](swarm/) · [Routes](routes/) · [Exploration guide](GUIDE.md) |
| Player packaging and platform support | [Export a scene](STUDIO.md#command-line) · [Portability](PORTABILITY.md) |

## Measure and verify

Press **F3** in the Workbench for CPU and GPU timing. To inspect frame pacing for `tideline` in the default library, run a short session from the repository root.

```sh
PARALLAX_PRESENT=1 ./bin/parallax --play-project projects/tideline --fps 60 --frames 264 --profile
```

The [timing guide](LAPTOP.md) explains how to interpret swap intervals and GPU stage timings. The [flight replay guide](CINEMATIC.md#compare-a-recorded-flight) shows how to compare motion frame by frame.

```sh
make check all
BLOOD_NO_VERDICT_CACHE=1 make test asan
SDL_VIDEODRIVER=offscreen make smoke integration
make kit
```

Rendering tests need an offscreen-capable OpenGL driver. The optional `make blender-test` also requires Blender. See [contributor notes](AGENTS.md) and [source kit instructions](tools/PACK.md).

Netlify deploys `site/` from `main`. To preview it locally, run `python3 -m http.server 8000 --bind 127.0.0.1 --directory site`. The source kit omits the website.

## License

The original engine, website and generated samples use the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_LICENSES.md) for bundled libraries, fonts and artwork. Check the rights to your own assets before distributing a game.

---

[Built by ApexForge](https://ame-apexforge.org/)
