# Parallax in Blood

[![The Rime Sound lighthouse beneath the aurora](https://parallax-in-blood.netlify.app/media/social.jpg)](https://parallax-in-blood.netlify.app/)

**An open-source 3D game engine written in [Blood](https://github.com/anomalyco/blood).** Build a coastal village, play your scene in the editor and review changes proposed by local AI agents. The same simulation runs in the editor, the standalone player and automated playtests.

[Explore the engine](https://parallax-in-blood.netlify.app/) · [Watch Tempest](https://parallax-in-blood.netlify.app/#tempest) · [Editor guide](STUDIO.md) · [MCP guide](tools/MCP.md) · [Roadmap](ROADMAP.md)

## Start on Linux

Use Linux x86-64 with a working OpenGL driver, SDL3 and OpenGL development headers and libraries, Clang, GNU Make, Git and Python 3.11+. The renderer targets OpenGL 4.3 and has a 4.1 fallback. Install **[Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24)**, keeping its distribution together. Add the directory containing `blood` to your PATH or use `make all BLOOD=/absolute/path/to/blood`.

```sh
git clone https://github.com/L0nE-F0x/parallax-in-blood.git
cd parallax-in-blood
make all
./bin/parallax --hub
```

Choose **New project**, enter a fresh name, select **Tempest** and press **Enter**. Use **F5** to play. Fly with **WASD**, land near Mara with **Enter**, then approach her and press **Enter** again. Recover two parts, rebuild the lens and light the harbor. **Stop** returns to editing. Read [the controls and mission guide](TEMPEST.md) for the full route.

Press **I** in the editor to check the [building footprint and approach](SITE.md). A proposal-only worker can check the same site with `project_audit_site`. Watch [Mara’s joint animation](ANIMATION.md) as you land. In the standalone player, press **Space** to pause and **K** to save or **L** to load.

To start a separate playable project with lightning flashes disabled, run these commands from the repository root.

```sh
python3 -I -B tools/px.py new projects/stormlab --template tempest --world rime --look cinematic
./bin/parallax --play-project projects/stormlab --quality high --fps 60 --safe-fx
```

## Try an agent team

This example runs locally without a model account. A scripted lead and two workers use the real Model Context Protocol servers over stdio. One proposes lighting changes and one raises a lookout. The team plays the proposed scene, measures it, and renders a comparison without changing the saved project. Use a fresh output directory for each run.

```sh
python3 -I -B tools/team_demo.py bin/crew-example
./bin/parallax --project bin/crew-example/library/Quay --fps 60
```

Press **F4**. Switch between **Saved**, **Proposed** and **Difference**, then approve or reject a proposal. Inspect `bin/crew-example/qa.json` and `profile.json` alongside the captures. To connect your own clients, follow the [project MCP setup](tools/MCP.md). Set `PARALLAX_PROPOSALS_ONLY=1` for workers using `PARALLAX_PROJECTS`. The default trusted project server can edit directly. Agent names are self-reported, and a process with filesystem access can write independently of the server.

## Explore the code

| Interest | Entry point |
| --- | --- |
| Fixed 120 Hz simulation, geometry, triggers, quests and traffic | [Engine](engine/) · [Build a flight circuit](GAMEPLAY.md) · [Tow cargo](SALVAGE.md) |
| Terrain streaming, collision, pathfinding and island flight | [Surface](surface/) · [Exploration and rescue](GUIDE.md) · `make crossing` |
| Procedural villages, seeded GLBs and terrain surveys | [Forge](forge/) · [Survey](survey/) · `./bin/survey --all` |
| SDL3 host, OpenGL passes, storm lighting and sound | [Desktop](desktop.c) · [Rendering](CINEMATIC.md) · [Weather](STORM.md) · [Audio](sound.blood) |
| A million stars and a seeded travel network | [Swarm](swarm/) · [Routes](routes/) · `make journey` |
| Edit, undo, play and export | [Workbench](STUDIO.md) · [Player packaging](PORTABILITY.md) |

## Inspect motion and frame pacing

Run `PARALLAX_PRESENT=1 ./bin/parallax --play-project projects/stormlab --fps 60 --frames 264 --profile` after creating the example above. The [timing guide](LAPTOP.md) explains the results on integrated and discrete graphics. To check moving rotor blades or the gate lights frame by frame, use the [matched replay example](CINEMATIC.md#compare-a-recorded-flight).

## Verify a change

```sh
make check all
BLOOD_NO_VERDICT_CACHE=1 make test asan
make smoke integration
make kit
```

Rendering tests need an offscreen-capable OpenGL driver. `make blender-test` additionally uses Blender. See [working on the engine](AGENTS.md), [benchmark methodology](LAPTOP.md) and [source kit instructions](tools/PACK.md). The static showcase lives in the repository’s `site/` directory and is deployed by Netlify from `main`. To preview it locally, run `python3 -m http.server 8000 --bind 127.0.0.1 --directory site`. The source kit omits the website.

Parallax is in active development. Linux x86-64 is the tested host. The project agent workflow relies on POSIX filesystem features. Tempest is a short rescue with one local checkpoint per matching scene. See the [roadmap](ROADMAP.md) for current boundaries and planned work.

## License

[MIT](LICENSE) for the original engine, website and generated samples. The [third-party notices](THIRD_PARTY_LICENSES.md) cover included libraries and fonts. Check the rights to your own assets when exporting a game.

---

[Built by ApexForge](https://ame-apexforge.org/)
