<h1>
  <a href="https://parallaxinblood.com/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/.github/images/parallax-ink.jpg">
      <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/.github/images/parallax-proof.jpg">
      <img src="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/.github/images/parallax-ink.jpg" width="100%" alt="Parallax. Make games with agents. Built in Blood.">
    </picture>
  </a>
</h1>

**Parallax is an open-source, AI-first 3D game engine written in [Blood](https://github.com/anomalyco/blood).** You and your coding agent work on the same editable project. Ask your agent to clear a path, review the change in Studio, then play the scene and adjust the spacing by hand.

**[Get Parallax Studio Beta 4 for Linux x86-64](https://parallaxinblood.com/#start)** · [Changelog and plans](https://parallaxinblood.com/docs/#changelog) · [Come from an earlier beta](https://parallaxinblood.com/docs/#from-earlier) · [Installation and requirements](https://parallaxinblood.com/docs/#beta) · [Verify the download](https://parallaxinblood.com/docs/#verify-beta)

Copy the setup prompt into your coding agent with your game idea, or install from a terminal. Choose whether the agent can edit games in your folder or only propose changes for review. Studio is optional. The standalone build needs an x86-64-v3 CPU with AVX2, glibc 2.43+, SDL3, OpenGL 4.1+ and Python 3.11+.

[Website](https://parallaxinblood.com/) · [Build on Linux](#build-on-linux) · [Try agent review](#try-agent-review) · [Studio controls](STUDIO.md) · [MCP guide](tools/MCP.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/website/campaign/assets/studio-ink.webp?v=0c4b4115725a">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/website/campaign/assets/studio-proof.webp?v=8f4580f7c7b1">
  <img src="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/website/campaign/assets/studio-ink.webp?v=0c4b4115725a" width="100%" alt="East Spire is selected at X 4 in Meridian. The red steps to the split sun are clear.">
</picture>

*Both screenshots show Meridian in a private Studio preview with the Aperture layout and K Horizon controls. The earlier source kit and `main` use a different interface. The banner is concept art.*

## Clear the steps in Meridian

A spire blocks the steps to the sun. In this scripted walkthrough, a worker proposes moving East Spire three metres to the right. Open **Agent review** to compare the saved scene with the proposal before accepting it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/website/campaign/assets/review-ink.webp?v=6eb1de52681e">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/website/campaign/assets/review-proof.webp?v=a6082afc4bcd">
  <img src="https://raw.githubusercontent.com/L0nE-F0x/parallax-in-blood/main/website/campaign/assets/review-ink.webp?v=6eb1de52681e" width="100%" alt="Agent review in Studio shows the proposed move of East Spire from X 0 to X 3.">
</picture>

*While you review the proposal, the saved spire stays at X 0.*

After approval, all 19 other objects stay put. Give the stairs one more metre of clearance in Studio and save. The agent can read back **X 4** on the same object.

With the website kit, [export Meridian as an offline 3D gallery](https://parallaxinblood.com/docs/#gallery). Open the HTML file in Chrome and select **Court / East Spire #1** to check your saved position.

[See all four steps](https://parallaxinblood.com/#studio) · [Open Meridian](https://parallaxinblood.com/docs/#meridian)

[Download the earlier website source kit (.tar.gz)](https://parallaxinblood.com/Parallax.tar.gz)

## Build on Linux

Choose the compiler for the version of Parallax you have. Each source tree specifies its version in [`workspace.blood`](workspace.blood).

| Parallax build | Blood version | What you can try |
| --- | --- | --- |
| [Studio Beta 4](https://parallaxinblood.com/docs/#beta) | [0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) | Use the prebuilt Studio and project tools without installing Blood. Custom Blood code needs the matching compiler. |
| [Beta 4 source](https://github.com/L0nE-F0x/parallax-in-blood/tree/engine-source) (`engine-source`) | [0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) | Read or build the exact source of Studio Beta 4. |
| This checkout (`main`) | [0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24) | Edit scenes, review local agent proposals, playtest and export native players. |
| [Website source kit](https://parallaxinblood.com/docs/#linux) | [0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24) | Edit Meridian or [try Keeper offline](https://parallaxinblood.com/docs/#keeper) with Python and Node.js. |
| Private Studio preview shown above | [0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) | Follow the [scripted walkthrough](https://parallaxinblood.com/#studio). |

For the Meridian and Keeper walkthroughs, use the [website source kit](https://parallaxinblood.com/docs/#linux). The website kit and this checkout both use Blood 0.0.24. Meridian’s ZIP uses scene format 5, which opens in the website kit and Studio Beta 4. This checkout reads up to format 4. Both older builds can run the [scripted Quay review](#try-agent-review).

### Build this checkout

Use **Linux x86-64** with Git, GNU Make, Clang, Python 3.11+ and the development packages for SDL3 and OpenGL. The renderer targets OpenGL 4.3 with a 4.1 fallback.

Keep the **Blood 0.0.24** distribution together. Add its executable directory to `PATH` or set `BLOOD` to the compiler’s absolute path. The compiler needs a writable cache outside Git.

```sh
git clone https://github.com/L0nE-F0x/parallax-in-blood.git
cd parallax-in-blood
make all
mkdir -p .studio projects
PARALLAX_HOME="$PWD/.studio" \
PARALLAX_PROJECTS="$PWD/projects" \
./bin/parallax --hub
```

1. Choose **Enter Parallax** if the welcome screen appears. In the Hub, press **N**, enter a new project name such as `FirstLight` and press **Enter**. Click **Cube** to place it at the origin. Drag **Wall** onto the grid.
2. Press **F5** to play. **Esc** takes you back to your camera, selection and unsaved edits. Select the wall and press **B** to frame it.
3. Save with **Ctrl+S**. Choose **Build** to export a Linux player. Open a terminal in the newest folder under your project’s `builds/` directory.
4. Check `PLAY.txt` for the executable name and controls. For `FirstLight`, run `./bin/firstlight`. Drag to look around, move with **WASD** and press **Esc** to quit.

Keep the player folder together, including the notices. It needs Linux x86-64, SDL3 and OpenGL 4.1+. Before sharing your game, check the list of models and other items in `REVIEW.json`.

The Circuit, Salvage and Tempest players built from this checkout still show a studio credit when paused or complete. The website kit also shows it in browser galleries and game menus.

## Try agent review

**With your own agent.** Press **F2** then **C** in Studio to copy the proposal-only configuration. Press **Esc** to close **Connect your agents** so **F4** can open review. Add the Parallax entry to a client that supports the Model Context Protocol (MCP) over standard input and output. Reconnect, then follow the [first proposal](tools/MCP.md#propose-a-cube-from-the-editor).

This connection lets an agent inspect a scene and propose edits. Check any separate shell and file permissions in your client. This checkout uses Studio for review. The optional MCP review lead and browser preview tools are in the [website kit](https://parallaxinblood.com/docs/#connect).

**Without a model account.** Review two scripted proposals in Quay. Scenery raises the lookout, and Lighting changes how the village looks in a storm. After building Studio, run these commands from the repository root. On a repeat run, change `crew` on both lines to a fresh name.

```sh
python3 -IB tools/team_demo.py bin/crew &&
./bin/parallax --project bin/crew/library/Quay --fps 60
```

Press **F4** and use the arrow keys to find **Scenery**. Compare **1** Saved, **2** Proposed and **3** Difference. Approve the taller lookout, then reopen **F4**. Lighting now shows **rebased**. Reject it to keep the original light.

The scripted playtest scored 500 points on a private copy before either decision. Inspect `qa.json`, `profile.json` and `review.png` in `bin/crew/`.

## Inside the engine

| Area | Code and guides |
| --- | --- |
| Studio and project files | [Editor](studio.blood) · [Project model](project.blood) · [Native controls](graphics/studio.c) · [Recovery](STUDIO.md#recover-after-an-interruption) |
| Agent tools | [MCP server](tools/project_mcp.py) · [Team demo](tools/team_demo.py) · [Proposal review](STUDIO.md#review-agent-proposals) |
| Simulation and game rules | [Engine](engine/) · [Write rules in Blood](GAMEPLAY.md#change-the-rules-in-blood) · [Animation](ANIMATION.md) · [Physics](SALVAGE.md) |
| Terrain and navigation | [Surface](surface/) · [Site checks](SITE.md) · [Survey](survey/) · [Routes](routes/) · [Swarm](swarm/) |
| Models, graphics and audio | [Forge](forge/) · [GLB loader](assets/) · [Desktop host](desktop.c) · [Rendering](CINEMATIC.md) · [Weather](STORM.md) · [Sound](sound.blood) |
| Testing and distribution | [Profiling](LAPTOP.md) · [Replay](CINEMATIC.md#compare-a-recorded-flight) · [Native export](STUDIO.md#command-line) · [Portability](PORTABILITY.md) · [Source kit](tools/PACK.md) |

### Run the checks

```sh
make check all
BLOOD_NO_VERDICT_CACHE=1 make test asan
SDL_VIDEODRIVER=offscreen make smoke integration
make kit
```

Rendering tests require an offscreen-capable OpenGL driver. See the [contributor notes](AGENTS.md) for more checks and the [website guide](https://github.com/L0nE-F0x/parallax-in-blood/tree/main/website) for local preview and Netlify deployment.

## Where we’re going

Our goal is a general-purpose engine where an agent can take a brief, build a game, play it, fix what it finds and export a tested build. You can open the project in Studio at any point and keep working by hand. The [engineering roadmap](ROADMAP.md) tracks the work behind that goal.

**Private automated trial.** In one run, a fresh agent used MCP to build a rooftop game, spot an invisible shortcut marker in playtest frames and fix it. It replayed the same moves to check the change. Separate tests won on both routes in the offline Linux and Chrome exports. The game is private. [Read how the trial worked](https://parallaxinblood.com/docs/#trial).

**Private Studio preview.** In Prism, Studio and a connected agent share the history of saved scene edits. In one test, a worker proposed X 4. The object moved to X 5 in Studio before review. Parallax flagged the conflict and kept X 5. [Read the test notes](https://parallaxinblood.com/docs/#prism).

**Private replay test.** We played the same inputs through one streamed level with and without a rule that cleared a fallen rock. Both runs finished. Clearing the road raised the score from 20 to 40. [Trace the score change](https://parallaxinblood.com/docs/#compare).

**Standalone browser studies.** We also tested [moving cargo, crowds, foot placement and water](https://parallaxinblood.com/docs/#studies) in private browser experiments. These are separate from the Studio tools in this checkout.

## License

Parallax is available under the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_LICENSES.md) for the libraries, fonts and artwork. Check the rights to your own assets before distributing a game.
