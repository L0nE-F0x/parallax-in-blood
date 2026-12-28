"""Prepare a static Tripo GLB offline with Blender's glTF importer.

Usage from the Parallax directory:
    python3 tools/prepare_glb.py path/to/dronedock.glb [--name dock]

The result is a new file under imports/. Existing files are never replaced.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

IMPORTS = Path(__file__).resolve().parents[1] / "imports"
COMPRESSED = {"EXT_meshopt_compression", "KHR_mesh_quantization"}


def inspect_glb(path, *, prepared=False):
    size = path.stat().st_size
    if not path.is_file() or not 28 <= size <= 128 * 1024 * 1024:
        raise ValueError("Expected a GLB file of at most 128 MiB")
    with path.open("rb") as f:
        magic, version, total, n, tag = struct.unpack("<4sIII4s", f.read(20))
        if (magic, version, total, tag) != (b"glTF", 2, size, b"JSON") or n > min(size - 28, 1048576) or n % 4:
            raise ValueError("Expected a GLB 2.0 file with a JSON chunk")
        doc = json.loads(f.read(n).decode("utf-8"))
        length, tag = struct.unpack("<I4s", f.read(8))
        if tag != b"BIN\0" or length % 4 or length + n + 28 != size:
            raise ValueError("Expected exactly one binary chunk")
    if not isinstance(doc, dict) or doc.get("animations") or doc.get("skins"):
        raise ValueError("Only static props are supported")
    extensions = set(doc.get("extensionsUsed", ())) | set(doc.get("extensionsRequired", ()))
    if extensions and (prepared or extensions - COMPRESSED):
        raise ValueError(f"Unsupported extensions: {sorted(extensions)}")
    for item in doc["buffers"] + doc.get("images", []):
        if "uri" in item:
            raise ValueError("All buffers and images must be embedded")
    for item in doc["buffers"]:
        if not 0 < item["byteLength"] <= 128 * 1024 * 1024:
            raise ValueError("Oversized or empty buffer")
    parts = [part for mesh in doc["meshes"] for part in mesh["primitives"]]
    if len(parts) != 1 or "targets" in parts[0] or parts[0].get("mode", 4) != 4:
        raise ValueError("Expected one static triangle primitive")
    attrs = parts[0]["attributes"]
    if "TEXCOORD_0" not in attrs:
        raise ValueError("The prop needs UV coordinates")
    if prepared:
        if len(doc["nodes"]) != 1 or "NORMAL" not in attrs or "indices" not in parts[0]:
            raise ValueError("Exported geometry is incompatible with Parallax")
        if any(doc["accessors"][attrs[key]]["componentType"] != 5126 for key in ("POSITION", "NORMAL", "TEXCOORD_0")):
            raise ValueError("Blender did not unpack the vertex attributes")
        if any(img.get("mimeType") not in ("image/png", "image/jpeg") for img in doc.get("images", [])):
            raise ValueError("Expected embedded JPEG or PNG images")
    return len(doc.get("images", []))


def convert(source, output):
    """Entry point in Blender's bundled Python."""
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=source)
    parts = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if len(parts) != 1:
        raise ValueError("Expected one mesh instance")
    bpy.ops.object.select_all(action="DESELECT")
    obj = parts[0]
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    if obj.parent:
        bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.export_scene.gltf(
        filepath=output, export_format="GLB", use_selection=True,
        export_yup=True, export_animations=False, export_tangents=False,
        export_image_format="AUTO", export_draco_mesh_compression_enable=False,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--name", help="new filename, without .glb")
    args = parser.parse_args()
    source = args.source.resolve()
    name = args.name if args.name is not None else source.stem
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._ -]{0,95}", name):
        parser.error("Choose a simple filename with --name (letters, digits, spaces, dots, underscores or dashes)")
    target = IMPORTS / (name + ".glb")
    if IMPORTS.is_symlink() or target.exists() or target.is_symlink():
        parser.error(f"Refusing to replace {target}. Choose another --name.")
    blender = shutil.which("blender")
    if not blender:
        parser.error("Install Blender with Meshopt support or provide a plain GLB")
    try:
        images = inspect_glb(source)
        IMPORTS.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=IMPORTS) as scratch:
            output = Path(scratch) / "model.glb"
            env = dict(os.environ, TMPDIR=scratch, XDG_CACHE_HOME=scratch, XDG_CONFIG_HOME=scratch,
                       BLENDER_USER_RESOURCES=scratch, PYTHONDONTWRITEBYTECODE="1")
            subprocess.run([blender, "--background", "--factory-startup", "--disable-autoexec",
                            "--offline-mode", "-t", "4", "--python-exit-code", "1",
                            "--python", str(Path(__file__).resolve()), "--", str(source), str(output)],
                           check=True, env=env)
            if inspect_glb(output, prepared=True) < images:
                raise ValueError("One or more textures were lost during conversion")
            # Publish only after validation. A hard link cannot overwrite a
            # destination created during the Blender run.
            os.link(output, target)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Could not prepare GLB: {exc}\n")
    print(f"Ready: {target}")


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        convert(*sys.argv[sys.argv.index("--") + 1:])
    else:
        main()
