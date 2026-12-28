# Local 3D props for Parallax

The optional [TripoSR](https://github.com/VAST-AI-Research/TripoSR) converter builds a textured static prop from one image. The engine and Forge work offline without this dependency. The three bundled models are built procedurally in Blood.

## Setup

Run `bash tools/setup_local.sh` on Linux x86-64 with Bash, uv, curl, sha256sum and GNU tar. Initial installation requires network access, roughly 2 GB of downloads and 4 GB of disk space. The model, Python runtime and CPU packages live under `$XDG_CACHE_HOME/parallax/ai` or `$HOME/.cache/parallax/ai`. To use another location, export `PARALLAX_AI_CACHE` as an absolute directory for both setup and inference. Inference works offline.

The installer verifies the source archive, checkpoint and both model configurations against pinned SHA-256 digests. It checks the checkpoint size of 1,677,246,742 bytes. The loader reads the weights on the CPU with `weights_only=True`. The local source changes defer optional demo imports and load the image encoder architecture from the cache. Inference verifies the checkpoint and configurations again and disables Hugging Face network access.

## Make another prop

Choose an isolated object with a clean background and a clear front or three-quarter view. A transparent PNG works best. For an opaque image the tool estimates a plain backdrop from the edges. Busy scenes can be reconstructed as part of the object.

```sh
python3 tools/generate_local.py "imports/concept.png" \
    --name my-beacon --grid 256 --faces 28000
./bin/parallax --scene harbor --model imports/my-beacon.glb
```

The new name must be unused. Images must be PNG, JPEG or WebP files under the Parallax checkout with at most 24 megapixels. The tool publishes to `imports/` only after validating the GLB. It will refuse to overwrite another model.

| Option | Meaning |
| --- | --- |
| `--grid 192` | Default mesh sampling resolution. Try 128 for quick drafts or 256 for more detail |
| `--faces 18000` | Target triangle count after simplification. A target cannot add missing detail |
| `--texture 1024` | Texture width and height in pixels. Available sizes are 512, 1024 and 2048 |
| `--tilt 0 --yaw 0` | Optional X tilt and Y rotation in degrees. Use these to correct the orientation of the object |

For a hidden render, append `--capture bin/my-beacon.png` to the engine command.

## Refine a model offline

The optional [Blender helper](refine_blender.py) cleans a textured static GLB, gently smooths curved regions and reduces the triangle count. Use Blender with the glTF add-on. It runs with factory settings, offline mode and automatic script execution disabled. The original stays untouched. Choose a new name for every run.

```sh
python3 -I -B tools/refine_blender.py imports/my-beacon.glb \
    --name beacon-game --triangles 12000 --smooth 2
./bin/parallax --scene harbor --model imports/beacon-game.glb
```

For a clean source kit without local imports, use `models/lookout.glb` and `--triangles 4000`. The tool only accepts direct GLB files inside `imports/` or `models/`. It writes a new file under `imports/`. An agent can run the same operation through [refine_model](MCP.md#optional-blender-refinement).

Compare both versions from the same camera angle to check edges and seams. The triangle target is approximate. A smoothing level of 0 still cleans and simplifies the mesh.

## How it works

TripoSR estimates a three-dimensional density and color field. The converter samples that field in chunks, finds its surface with scikit-image marching cubes, removes small floating fragments and simplifies the mesh. Xatlas unfolds the surface into a flat texture layout. The CPU samples the neural color field for each covered pixel and fills the gaps around seams. Trimesh exports one static triangle mesh with normals, UVs and an embedded base-color texture.

Expect baked-in shading and uncertain fine details. The tool provides no animation, rigging or separate normal and roughness maps. Review the result from multiple angles before shipping. The TripoSR authors release their code and weights under the [MIT license](https://github.com/VAST-AI-Research/TripoSR/blob/107cefdc244c39106fa830359024f6a2f1c78871/LICENSE). Keep its license with redistributed copies and use reference artwork you have rights to use.
