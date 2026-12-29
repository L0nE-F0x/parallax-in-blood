#!/usr/bin/env python3
"""Build a static textured Parallax GLB from one local image, using CPU TripoSR."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT.parent.parent
CACHE = Path(os.environ.get("PARALLAX_AI") or PROJECTS / ".parallax-cache/ai")
MODEL = CACHE / "model"
IMPORTS = ROOT / "imports"
CHUNK = 65536


def isolate(scratch):
    python = CACHE / "venv/bin/python"
    if not python.exists():
        raise SystemExit("First run tools/setup_local.sh to install the CPU model.")
    for key, subdir in {
        "HOME": "home", "TMPDIR": "tmp", "XDG_CACHE_HOME": "cache", "HF_HOME": "hf",
        "XDG_CONFIG_HOME": "config", "XDG_DATA_HOME": "share", "XDG_STATE_HOME": "state",
        "UV_CACHE_DIR": "uv", "UV_PYTHON_INSTALL_DIR": "python", "TORCH_HOME": "torch",
    }.items():
        os.environ[key] = str(scratch / subdir)
        if scratch != CACHE:
            (scratch / subdir).mkdir(exist_ok=True)
    os.environ.update(CUDA_VISIBLE_DEVICES="", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", OMP_NUM_THREADS="8", OPENBLAS_NUM_THREADS="4",
                      MKL_NUM_THREADS="8")
    if Path(sys.prefix) != CACHE / "venv" or not sys.flags.isolated:
        os.execv(python, [str(python), "-I", "-B", str(Path(__file__).resolve()), *sys.argv[1:]])
    sys.path.insert(0, str(CACHE / "src"))


def check_file(path, expected):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"Integrity check failed for {path}")


def prepare(source):
    # Match the reconstruction model's training crop. For opaque concepts,
    # estimate a studio backdrop per row and remove only edge-connected pixels.
    with Image.open(source, formats=["PNG", "JPEG", "WEBP"]) as im:
        if im.width * im.height > 24000000:
            raise ValueError("Reference exceeds 24 megapixels")
        im.thumbnail((1536, 1536))
        image = im.convert("RGBA")
    alpha = np.array(image.getchannel("A"))
    if alpha.min() == 255:
        rgb = np.array(image, dtype=np.float32)[:, :, :3]
        border = np.concatenate([rgb[:, :4], rgb[:, -4:]], axis=1)
        background = np.median(border, axis=1, keepdims=True)
        similar = np.max(np.abs(rgb - background), axis=2) < 24
        rim = np.zeros_like(similar)
        rim[:, [0, -1]] = True
        rim[[0, -1], :] = True
        mask = ~ndimage.binary_propagation(rim & similar, mask=similar)
        labels, n = ndimage.label(mask)
        if not n:
            raise ValueError("Empty foreground. Try a transparent PNG.")
        sizes = np.bincount(labels.ravel())
        mask &= sizes[labels] > mask.size * 0.0004
        image.putalpha(Image.fromarray(mask.astype(np.uint8) * 255))
    crop = image.getchannel("A").getbbox()
    if not crop:
        raise ValueError("The image has no visible subject")
    image = image.crop(crop)
    side = round(max(image.size) / 0.85)
    canvas = Image.new("RGB", (side, side), (127, 127, 127))
    canvas.paste(image, ((side-image.width)//2, (side-image.height)//2), image)
    return canvas


def build_surface(query, radius, grid, faces):
    # Sample in bounded chunks, independent of the size of the final volume.
    field = np.empty(grid**3, dtype=np.float32)
    scale = 2 * radius / (grid-1)
    for start in range(0, field.size, CHUNK):
        i = np.arange(start, min(field.size, start + CHUNK))
        points = np.stack((i // (grid*grid), i // grid % grid, i % grid), axis=1)
        points = points.astype(np.float32) * scale - radius
        field[start:start+CHUNK] = query(points, "density_act").ravel()
    verts, triangles, _, _ = marching_cubes(
        field.reshape((grid,)*3), level=25.0, allow_degenerate=False)
    mesh = trimesh.Trimesh(verts * scale - radius, triangles, process=True)
    # Suppress floating surface noise without dropping substantial detached parts.
    components = trimesh.graph.connected_components(mesh.face_adjacency, nodes=np.arange(len(mesh.faces)),
                                                       min_len=max(8, len(mesh.faces)//500))
    if not components:
        raise ValueError("No usable surface. Try one isolated object in a transparent PNG.")
    mesh.update_faces(np.concatenate(components))
    mesh.remove_unreferenced_vertices()
    if mesh.volume < 0:
        mesh.invert()
    trimesh.smoothing.filter_taubin(mesh, lamb=0.4, nu=0.42, iterations=4)
    if len(mesh.faces) > faces:
        mesh = mesh.simplify_quadric_decimation(face_count=faces)
    mesh.process(validate=True)
    if not mesh.is_empty and np.all(np.linalg.norm(mesh.vertex_normals, axis=1) > 0.99):
        return mesh
    raise ValueError("The generated surface is degenerate. Try a higher --grid.")


def atlas_positions(vertices, faces, uv, size):
    """Rasterize UV triangles into 3D positions at texel centres on the CPU."""
    points = np.full((size, size, 3), np.nan, dtype=np.float32)
    texels = uv * size - 0.5
    for start in range(0, len(faces), 256):
        batch = faces[start:start+256]
        tri = texels[batch]
        lo = np.maximum(np.ceil(tri.min(1)).astype(int), 0)
        hi = np.minimum(np.floor(tri.max(1)).astype(int), size-1)
        width, height = np.maximum(0, hi-lo+1).T
        counts = width * height
        ids = np.repeat(np.arange(len(batch)), counts)
        offsets = np.arange(ids.size) - (np.cumsum(counts)-counts)[ids]
        x = lo[ids,0] + offsets % width[ids]
        y = lo[ids,1] + offsets // width[ids]
        a, b, c = tri.transpose(1,0,2)
        ab, ac = b-a, c-a
        dx, dy = x-a[ids,0], y-a[ids,1]
        area = (ab[:,0]*ac[:,1] - ab[:,1]*ac[:,0])[ids]
        with np.errstate(divide="ignore", invalid="ignore"):
            u = (dx*ac[ids,1]-dy*ac[ids,0])/area
            v = (dy*ab[ids,0]-dx*ab[ids,1])/area
            ok = (u>=0) & (v>=0) & (u+v<=1)
        a, b, c = vertices[batch[ids[ok]]].transpose(1,0,2)
        points[y[ok],x[ok]] = a + u[ok,None]*(b-a) + v[ok,None]*(c-a)
    return points


def textured_glb(mesh, query, size, tilt, yaw):
    atlas = xatlas.Atlas()
    atlas.add_mesh(np.asarray(mesh.vertices, dtype=np.float32), np.asarray(mesh.faces, dtype=np.uint32))
    pack = xatlas.PackOptions()
    pack.resolution, pack.padding = size, 4
    atlas.generate(pack_options=pack)
    mapping, faces, uv = atlas[0]
    verts = mesh.vertices[mapping]
    points = atlas_positions(verts, faces, uv, size)
    valid = np.isfinite(points[..., 0])
    if not valid.any():
        raise ValueError("Empty texture atlas")
    samples = points[valid]
    colors = np.empty(samples.shape, dtype=np.uint8)
    for start in range(0, len(samples), CHUNK):
        rgb = query(samples[start:start+CHUNK], "color")
        colors[start:start+CHUNK] = np.rint(np.clip(rgb, 0, 1) * 255).astype(np.uint8)
    texture = np.empty((size, size, 3), dtype=np.uint8)
    texture[valid] = colors
    # Pad island edges, avoiding black seams when minifying the texture.
    nearest = ndimage.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    image = Image.fromarray(texture[tuple(nearest)])
    material = trimesh.visual.material.PBRMaterial(baseColorTexture=image, metallicFactor=0, roughnessFactor=0.82)
    # Trimesh flips V on glTF export. Transform Z-up to Y-up once here.
    coords = np.column_stack((uv[:,0], 1-uv[:,1]))
    prop = trimesh.Trimesh(vertices=verts[:, [1,2,0]], faces=faces, process=False,
                           vertex_normals=mesh.vertex_normals[mapping][:, [1,2,0]],
                           visual=trimesh.visual.TextureVisuals(uv=coords, material=material))

    # Correct the reconstructed orientation without changing the neural
    # sampling positions or asking the runtime to apply an extra transform.
    if tilt:
        prop.apply_transform(trimesh.transformations.rotation_matrix(np.radians(tilt), [1, 0, 0]))
    if yaw:
        prop.apply_transform(trimesh.transformations.rotation_matrix(np.radians(yaw), [0, 1, 0]))

    def single_node(doc):
        doc["nodes"] = [{"mesh": 0}]
        doc["scenes"] = [{"nodes": [0]}]
        doc["asset"]["generator"] = "Parallax / local TripoSR"

    return trimesh.exchange.gltf.export_glb(prop, include_normals=True, tree_postprocessor=single_node)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--name", help="new basename in imports/, omitting .glb")
    target.add_argument("--out", type=Path, help="write this new .glb instead, and keep every other file beside it")
    parser.add_argument("--grid", type=int, choices=[96, 128, 160, 192, 256], default=192)
    parser.add_argument("--faces", type=int, default=18000)
    parser.add_argument("--texture", type=int, choices=[512, 1024, 2048], default=1024)
    parser.add_argument("--tilt", type=float, default=0, help="correct X tilt, in degrees")
    parser.add_argument("--yaw", type=float, default=0, help="turn around Y after tilt, in degrees")
    args = parser.parse_args()
    if not -180 <= args.tilt <= 180 or not -360 <= args.yaw <= 360:
        parser.error("Expected a finite tilt within ±180 and yaw within ±360 degrees")
    source = args.image.resolve()
    if not source.is_file() or not args.out and not source.is_relative_to(PROJECTS):
        parser.error("Provide a local image" + ("" if args.out else " inside Projects"))
    if not args.out and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", args.name):
        parser.error("Use only letters, digits, dots, underscores or dashes in the name")
    if not 500 <= args.faces <= 80000:
        parser.error("--faces must be in the range 500 to 80000")
    output = args.out.absolute() if args.out else IMPORTS / (args.name + ".glb")
    folder = output.parent
    if folder.is_symlink() or output.exists() or output.is_symlink():
        parser.error(f"Refusing to overwrite {output}")
    # With --out the installation is only read, so several copies of Parallax can share one.
    isolate(folder if args.out else CACHE)
    check_file(MODEL/"config.yaml", "74ca708ce086bf68e97709ea6b3d91f14717921c04691e84043f0eb8fcc68e62")
    check_file(MODEL/"dino/config.json", "b87c0270b97db085fd82cf114a761fd0f62ae7914fbd407c752a2260646b689c")
    check_file(MODEL/"model.ckpt", "429e2c6b22a0923967459de24d67f05962b235f79cde6b032aa7ed2ffcd970ee")
    global np, torch, trimesh, xatlas, Image, ndimage, marching_cubes
    import numpy as np
    import torch
    import trimesh
    import xatlas
    from PIL import Image
    from scipy import ndimage
    from skimage.measure import marching_cubes
    from tsr.system import TSR

    torch.set_num_threads(8)
    start = time.monotonic()
    print("Reconstructing reference on CPU", flush=True)
    with torch.inference_mode():
        model = TSR.from_pretrained(str(MODEL), "config.yaml", "model.ckpt").eval()
        code = model([prepare(source)], device="cpu")[0]

        def query(points, field):
            features = model.renderer.query_triplane(model.decoder, torch.from_numpy(points), code)
            return features[field].numpy()

        print("Extracting mesh", flush=True)
        mesh = build_surface(query, model.renderer.cfg.radius, args.grid, args.faces)
        print(f"Baking {len(mesh.faces)} triangles at {args.texture} px", flush=True)
        data = textured_glb(mesh, query, args.texture, args.tilt, args.yaw)

    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        tmp = Path(scratch)/"prop.glb"
        tmp.write_bytes(data)
        sys.path.insert(0, str(ROOT/"tools"))
        from prepare_glb import inspect_glb
        if inspect_glb(tmp, prepared=True) != 1:
            raise ValueError("Expected one embedded texture")
        os.link(tmp, output)
    print(f"Saved {output} ({len(data):,} bytes, {time.monotonic()-start:.1f}s after imports)")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as error:
        raise SystemExit(f"Local generation failed: {error}") from None
