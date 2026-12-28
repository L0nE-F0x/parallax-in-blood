"""Clean, smooth and simplify a local textured prop with offline Blender."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAX_SIZE = 128 * 1024 * 1024
TIMEOUT = 120


def inspect(path):
    """Accept only the static subset shared by Parallax and Blender."""
    if __package__:
        from .prepare_glb import inspect_glb
    else:
        from prepare_glb import inspect_glb

    try:
        textures = inspect_glb(path, prepared=True)
        with path.open("rb") as f:
            f.seek(12)
            length = struct.unpack("<I", f.read(4))[0]
            f.seek(20)
            doc = json.loads(f.read(length))
        primitive = doc["meshes"][0]["primitives"][0]
        indices = doc["accessors"][primitive["indices"]]["count"]
        positions = doc["accessors"][primitive["attributes"]["POSITION"]]["count"]
        if (type(indices) is not int or not 3 <= indices <= 3000000 or indices % 3
                or type(positions) is not int or not 3 <= positions <= 1000000):
            raise ValueError("Invalid or oversized indexed mesh.")
        if not textures or not all("bufferView" in im for im in doc["images"]):
            raise ValueError("Use a prop with embedded textures.")
        # Reject external references even in unrecognized extension fields.
        def internal(value):
            if isinstance(value, list):
                return all(internal(v) for v in value)
            if isinstance(value, dict):
                return "uri" not in value and "extensions" not in value and all(map(internal, value.values()))
            return True

        if not internal(doc):
            raise ValueError("External references and extensions are unsupported.")
        return indices // 3, textures
    except (KeyError, IndexError, TypeError, AttributeError, RecursionError, struct.error, OverflowError) as exc:
        raise ValueError("Malformed GLB structure.") from exc


def refine(root, model, name, triangles=12000, smooth=2):
    """Run one fixed Blender script on a private snapshot, then publish once."""
    if (not isinstance(model, str) or ".." in model or not re.fullmatch(
            r"(?:models|imports)/[a-zA-Z0-9][a-zA-Z0-9_. -]{0,110}\.glb", model)):
        raise ValueError("Choose a local GLB from models/ or imports/.")
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", name):
        raise ValueError("Choose a simple new prop name without an extension.")
    if type(triangles) is not int or not 500 <= triangles <= 100000:
        raise ValueError("triangles must be an integer from 500 to 100000.")
    if type(smooth) is not int or not 0 <= smooth <= 4:
        raise ValueError("smooth must be an integer from 0 to 4.")
    source = root / model
    imports = root / "imports"
    target = imports / (name + ".glb")
    if source.parent.is_symlink() or imports.is_symlink() or not stat.S_ISREG(source.lstat().st_mode):
        raise ValueError("Expected regular local files and directories without symlinks.")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Choose a new name. {target.name} already exists.")
    imports.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=imports) as folder:
        tmp = Path(folder)
        snapshot = tmp / "input.glb"
        output = tmp / "output.glb"
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f, snapshot.open("xb") as copy:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SIZE:
                raise ValueError("Expected a regular GLB of at most 128 MiB.")
            shutil.copyfileobj(f, copy)
        before, images = inspect(snapshot)
        blender = shutil.which("blender")
        if not blender:
            raise ValueError("Install Blender with the glTF add-on and offline mode.")
        # No client-supplied command, script, environment or Blender options.
        env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": folder, "TMPDIR": folder,
               "BLENDER_USER_RESOURCES": str(tmp / "blender"), "XDG_CACHE_HOME": str(tmp / "cache"),
               "XDG_CONFIG_HOME": str(tmp / "config"), "XDG_DATA_HOME": str(tmp / "data"),
               "XDG_STATE_HOME": str(tmp / "state"), "PYTHONDONTWRITEBYTECODE": "1",
               "__GL_SHADER_DISK_CACHE": "0", "MESA_SHADER_CACHE_DISABLE": "true"}
        cmd = [blender, "--background", "--factory-startup", "--offline-mode", "--disable-autoexec",
               "-t", "4", "--python-exit-code", "1", "--python", str(Path(__file__).resolve()),
               "--", str(snapshot), str(output), str(triangles), str(smooth)]
        result = subprocess.run(cmd, cwd=tmp, env=env, timeout=TIMEOUT, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode or not output.is_file() or output.is_symlink():
            raise ValueError("Blender refinement failed. Check Blender and the source mesh.")
        after, maps = inspect(output)
        if maps < images or after > before:
            raise ValueError("Refinement lost textures or added triangles. No file was saved.")
        os.link(output, target)
        return {"model": f"imports/{target.name}", "input_triangles": before, "triangles": after,
                "textures": maps, "bytes": target.stat().st_size}


def blender_pass(source, output, triangles, smooth):
    """Executed only in Blender's bundled Python."""
    import bmesh
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=source, import_pack_images=True, merge_vertices=True)
    objects = [item for item in bpy.context.scene.objects if item.type == "MESH"]
    if len(objects) != 1:
        raise ValueError("Expected a single mesh instance.")
    obj = objects[0]
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    mesh = obj.data
    if not mesh.uv_layers or not mesh.polygons or not max(obj.dimensions) > 0:
        raise ValueError("Expected a textured surface.")
    if mesh.has_custom_normals:
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        # The GLB splits positions along UV seams. Merge coincident geometry
        # while keeping per-corner UVs and the existing embedded textures.
        epsilon = max(obj.dimensions) * 1e-7
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=epsilon)
        bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=epsilon)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.normal_update()
        hard = math.radians(50)
        for face in bm.faces:
            face.smooth = True
        for edge in bm.edges:
            edge.smooth = edge.is_manifold and edge.calc_face_angle() < hard
        soft = [v for v in bm.verts if v.is_manifold and all(e.smooth for e in v.link_edges)]
        for _ in range(int(smooth)):
            # A small reverse pass limits the shrinkage of Laplacian smoothing.
            for factor in (0.38, -0.40):
                bmesh.ops.smooth_vert(bm, verts=soft, factor=factor,
                                      use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    if count > int(triangles):
        modifier = obj.modifiers.new(name="Triangle budget", type="DECIMATE")
        modifier.ratio = int(triangles) / count
        modifier.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=modifier.name)
    bpy.ops.export_scene.gltf(filepath=output, export_format="GLB", use_selection=True,
                              export_animations=False, export_yup=True, export_normals=True,
                              export_texcoords=True, export_image_format="AUTO",
                              export_draco_mesh_compression_enable=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", help="project-relative GLB in imports/ or models/")
    parser.add_argument("--name", required=True, help="new basename for the GLB in imports/")
    parser.add_argument("--triangles", type=int, default=12000)
    parser.add_argument("--smooth", type=int, default=2)
    args = parser.parse_args()
    try:
        print(json.dumps(refine(ROOT, **vars(args))))
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Could not refine GLB. {exc}\n")


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        blender_pass(*sys.argv[sys.argv.index("--") + 1:])
    else:
        sys.path.insert(0, str(ROOT / "tools"))
        main()
