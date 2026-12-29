# Local 3D props for Parallax

Take one picture of an object and build a textured, static GLB on this machine. The tool runs [TripoSR](https://github.com/VAST-AI-Research/TripoSR) with its [public checkpoint](https://huggingface.co/stabilityai/TripoSR) on the CPU. It accepts an image, runs locally and spends no Tripo Studio credits. The exported file works independently of Python and the AI model.

See the [laptop guide](../LAPTOP.md) for the 28 December offline runs on the Core 5 210H. The original timings below describe the Ryzen desktop.

## Try the completed lighthouse

From the Parallax directory, run the following command to inspect the [generated coastal beacon](../imports/local-beacon.glb).

```sh
./bin/parallax --scene harbor --model imports/local-beacon.glb
```

The reference was one concept picture of a lighthouse. The higher-resolution CPU run produced 27,995 triangles, a 1,024 × 1,024 embedded PNG and a 1,848,164-byte GLB in 21.95 seconds including process startup and checking the model. This was one run on the desktop. That measurement excludes initial setup and engine rendering. The native renderer loaded it at 1600 × 900.

The broad tower shape, red stripe, cottage and lantern came through. The railings blurred together, windows lost detail and the generated tower leaned slightly. I corrected the tilt by hand using the export options. The hidden side is an estimate. Compare several assets and the time you spend cleaning them up before deciding whether this can replace a paid service.

## Setup

Run `bash tools/setup_local.sh` from the Parallax directory. It uses Linux x86-64, Bash, uv, curl, sha256sum and GNU tar. Allow roughly 2 GB of public downloads and 4 GB of disk space. Installation needs the network. Once installed, inference works offline. Python, CPU PyTorch and model data live in `.parallax-cache/ai`, two folders above the Parallax directory. Set `PARALLAX_AI` to another folder, for example to share one installation between several copies of Parallax. No global Python packages are installed.

The installer verifies the source archive, checkpoint and both model configurations against pinned SHA-256 digests. It checks the checkpoint size of 1,677,246,742 bytes. The loader reads the weights on the CPU with `weights_only=True`. The local source changes defer optional demo imports and load the image encoder architecture from the cache. Inference verifies the checkpoint and configurations again and disables Hugging Face network access.

## Make another prop

Choose an isolated object with a clean background and a clear front or three-quarter view. A transparent PNG works best. For an opaque image the tool estimates a plain backdrop from the edges. Busy scenes can be reconstructed as part of the object.

```sh
python3 tools/generate_local.py /path/to/your-picture.png \
    --name my-beacon --grid 256 --faces 28000 --tilt -6.3 --yaw 120
./bin/parallax --scene harbor --model imports/my-beacon.glb
```

The new name must be unused. Images must be PNG, JPEG or WebP files under Projects with at most 24 megapixels. The tool publishes to `imports/` only after validating the GLB. It will refuse to overwrite another model.

| Option | Meaning |
| --- | --- |
| `--grid 192` | Default mesh sampling resolution. Try 128 for quick drafts or 256 for more detail |
| `--faces 18000` | Target triangle count after simplification. A target cannot add missing detail |
| `--texture 1024` | Texture width and height in pixels. Available sizes are 512, 1024 and 2048 |
| `--tilt 0 --yaw 0` | Optional X tilt and Y rotation in degrees. The example angles suited one picture of a lighthouse |

For a hidden render, append `--capture bin/my-beacon.png` to the engine command.

## Let a coding agent make models

An agent that is connected as a trusted author uses `project_generate`. It never waits, so the agent can go on building the game.

1. Put a picture into the project's `imports` folder. One object on a plain or transparent background works best.
2. `project_generate` with `picture: "chair.png"` answers at once with a `job`.
3. `project_generate` with that `job` tells you how far it is. `cancel: true` stops it.
4. When the state is `ready`, add the current `revision`, `dry_run: true` and `include_image: true` to see the model from the front and the back.
5. If the model leans forward, add `tilt`. A generator takes the camera for level, so a picture that looks down on the object by 33 degrees needs `tilt: 33`. `yaw` turns the front toward +Z. Both only turn the finished model, so trying another value takes less than a second. A picture taken from the front at eye level needs neither.
6. The same call without `dry_run` saves it in a free model slot, or in the `slot` that you name. `project_revert` takes it back.

Without a picture, text or job, the call lists the installed generators. If there is none, it says how the person can install one, and the agent has to ask first. Parallax never downloads a model by itself.

A generator gets at most 5 GB of memory and 5 minutes for the bundled one. Your own entries can change both. Only one runs at a time for each person. If it uses more, takes longer, or leaves the machine with less than 1 GB of free memory, it is stopped, and everything it started with it. It also ends when the agent's connection ends. Memory limits work on Linux. The macOS version of this check is untested, and there is no Windows version.

`peak_mb` in the answer is the memory that the generator itself held, all its processes together. That much has to be free: about 2.2 GB for the bundled one. A system monitor, or a memory limit around the whole program, can show up to 4 GB, because Linux also keeps the model file in its cache while memory is free. It gives that part back when another program needs it. With a limit of 3 GB around everything, the bundled generator is as fast: 16 seconds.

## Plug in another generator

Any program works that takes one picture or one text and writes one `.glb` file. List it in `~/.config/parallax/generators.json`, or in the file that `PARALLAX_GENERATORS` names:

```json
{
  "my-generator": {
    "command": ["/path/to/generator/venv/bin/python", "/path/to/generator/run.py", "{picture}", "--output", "{out}"],
    "about": "Good at furniture. Uses the graphics card.",
    "seconds": 900,
    "memory_gb": 12
  }
}
```

| Part | Meaning |
| --- | --- |
| `command` | The full path of the program, then its arguments. No shell reads it |
| `{picture}` or `{text}` | Use exactly one. `{picture}` becomes the path of a PNG, JPEG or WebP file. `{text}` becomes the words and must be an argument of its own |
| `{out}` or `{folder}` | Where the program writes the model: a file name that ends with `.glb`, or the folder. If it chooses the name itself, there must be exactly one `.glb` file in the end |
| `{faces}` | Optional. The number of triangles that the agent asked for |
| `about` | Optional. One line that tells the agent what the program is good at |
| `seconds`, `memory_gb` | Optional limits, 600 and 5 without an entry. Memory of the graphics card is not limited |
| `env` | Optional. More environment variables, such as `CUDA_VISIBLE_DEVICES` |

The rules for the program:

* It starts in an empty folder that disappears afterwards, and sees only the basic variables such as `HOME` and `PATH`. Give it anything else through `env`.
* The last line that it prints is shown as its progress.
* Exit code 0 means that it worked. With any other code, its last line is shown as the reason.
* The file must be a GLB 2.0 of at most 32 MB with everything inside it. The engine reads it before it enters a project.
* Hugging Face libraries are told to stay offline, so that making a model never starts a download. Download the model once yourself first, or change `HF_HUB_OFFLINE` under `env`.

Try it without an agent. The first command shows what is installed, the second makes one model:

```sh
python3 -I -B tools/generate.py
python3 -I -B tools/generate.py --picture chair.png chair.glb --with my-generator
```

Only you can add a generator. A project cannot name one, so a project from somebody else never starts a program on your machine. This is not a sandbox: a generator runs with your rights, so add only programs that you trust.

## Refine a model offline

The optional [Blender helper](refine_blender.py) cleans a textured static GLB, gently smooths curved regions and reduces the triangle count. Blender 5.3.1 on the desktop and 5.3.0 on the laptop were tested with the glTF add-on. It runs with factory settings, offline mode and automatic script execution disabled. The original stays untouched. Choose a new name for every run.

```sh
python3 -I -B tools/refine_blender.py imports/local-beacon.glb \
    --name beacon-game --triangles 12000 --smooth 2
./bin/parallax --scene harbor --model imports/beacon-game.glb
```

For a clean source kit without local imports, use `models/lookout.glb` and `--triangles 4000`. The tool only accepts direct GLB files inside `imports/` or `models/`. It writes a new file under `imports/`. An agent can run the same operation through [refine_model](MCP.md#optional-blender-refinement).

| Local lighthouse test | Original | Blender copy |
| --- | ---: | ---: |
| File | `imports/local-beacon.glb` | `imports/beacon-refined.glb` |
| Triangles | 27,995 | 11,999 |
| Size in bytes | 1,848,164 | 1,294,648 |
| Embedded color image | 1,024 × 1,024 PNG | Identical PNG bytes |

The copy loaded in Parallax at the harbor. The source file's SHA-256 digest was unchanged. The reduction saves geometry and disk space. Its effect on frame rate is unmeasured. To protect fine edges, compare the same view on both models before using the smaller copy. A smoothing level of 0 still cleans and simplifies the mesh. The triangle target is approximate, and this step cannot reconstruct missing railings or lettering.

## How it works

TripoSR estimates a three-dimensional density and color field. The converter samples that field in chunks, finds its surface with scikit-image marching cubes, removes small floating fragments and simplifies the mesh. Xatlas unfolds the surface into a flat texture layout. The CPU samples the neural color field for each covered pixel and fills the gaps around seams. Trimesh exports one static triangle mesh with normals, UVs and an embedded base-color texture.

Expect baked-in shading and uncertain fine details. The tool provides no animation, rigging or separate normal and roughness maps. Review the result from multiple angles before shipping. The TripoSR authors release their code and weights under the [MIT license](https://github.com/VAST-AI-Research/TripoSR/blob/107cefdc244c39106fa830359024f6a2f1c78871/LICENSE). Keep its license with redistributed copies and use reference artwork you have rights to use.
