"""Prepare a prop or an animated character offline with Blender's glTF importer.

Usage from the Parallax directory:
    python3 tools/prepare_glb.py path/to/dronedock.glb [--name dock]

The result is a new file under imports/. Existing files are never replaced.
A file with a skeleton or clips keeps them. Blender unpacks compression, drops
shape keys, cameras and lights, bakes every clip to plain keys and shrinks
textures above 2048 pixels.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

IMPORTS = Path(__file__).resolve().parents[1] / "imports"
CHARACTER = Path(__file__).resolve().parents[1] / "bin/character"
COMPRESSED = {"EXT_meshopt_compression", "KHR_mesh_quantization"}


def read_doc(path):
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
    if not isinstance(doc, dict):
        raise ValueError("Expected a JSON object in the GLB file")
    return doc


def is_character(path):
    doc = read_doc(path)
    return bool(doc.get("skins") or doc.get("animations"))


def loose_parts(doc):
    """Rest positions in the scene of all meshes that hang on a node without a skin."""
    nodes, found = doc["nodes"], []

    def walk(at, parent):
        node = nodes[at]
        if "matrix" in node:
            m = node["matrix"]
            local = [[m[c * 4 + r] for c in range(4)] for r in range(3)]
        else:
            x, y, z, w = node.get("rotation", (0, 0, 0, 1))
            s, t = node.get("scale", (1, 1, 1)), node.get("translation", (0, 0, 0))
            turn = ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
                    (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
                    (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))
            local = [[turn[r][c] * s[c] for c in range(3)] + [t[r]] for r in range(3)]
        world = [[sum(parent[r][k] * local[k][c] for k in range(3)) + (parent[r][3] if c == 3 else 0)
                  for c in range(4)] for r in range(3)]
        if "mesh" in node and "skin" not in node:
            found.append([row[3] for row in world])
        for child in node.get("children", ()):
            walk(child, world)

    children = {child for node in nodes for child in node.get("children", ())}
    for root in range(len(nodes)):
        if root not in children:
            walk(root, [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]])
    return sorted(found)


def same_places(before, after):
    size = max([1e-3] + [abs(v) for p in before for v in p])
    left = list(after)
    for p in before:
        near = min(left, key=lambda q: math.dist(p, q), default=None)
        if near is None or math.dist(p, near) > size * .01:
            return False
        left.remove(near)
    return not left


def carry_choices(path, extras):
    """Blender drops asset.extras, where clip choices, stride and facing live."""
    data, doc = path.read_bytes(), read_doc(path)
    doc["asset"].setdefault("extras", {})["parallax"] = extras
    head = json.dumps(doc, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    rest = data[20 + struct.unpack_from("<I", data, 12)[0]:]
    path.write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 20 + len(head) + len(rest), len(head), b"JSON") + head + rest)


def inspect_character(path):
    """Check a finished character with the engine's own reader."""
    doc = read_doc(path)
    if not CHARACTER.is_file():
        raise ValueError("Build the character reader first: make bin/character")
    run = subprocess.run([str(CHARACTER), "inspect", str(path)], capture_output=True, text=True, timeout=120)
    if run.returncode:
        raise ValueError((run.stderr or run.stdout).strip()[-400:] or "The engine cannot read the character")
    return len(doc.get("images", [])), len(doc.get("animations", [])), run.stdout.strip()


def inspect_glb(path, *, prepared=False):
    doc = read_doc(path)
    if doc.get("animations") or doc.get("skins"):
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


def convert_character(source, output):
    """Entry point in Blender's bundled Python, for a skeleton or clips."""
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 60  # clip times snap to frames
    bpy.ops.import_scene.gltf(filepath=source)
    # Blender 5.3 hangs a part on a bone's tail, but takes the bone length after
    # the skeleton's scale. A skeleton in centimetres throws it far away.
    for obj in bpy.context.scene.objects:
        if obj.parent_type == "BONE" and obj.parent.type == "ARMATURE":
            length = obj.parent.data.bones[obj.parent_bone].length
            obj.location.y += length * (obj.parent.matrix_world.to_scale().y - 1)
    if not any(obj.type == "MESH" for obj in bpy.context.scene.objects):
        raise ValueError("The file has no mesh")
    for img in bpy.data.images:
        if max(img.size) > 2048:
            scale = 2048 / max(img.size)
            img.scale(max(1, round(img.size[0] * scale)), max(1, round(img.size[1] * scale)))
    bpy.ops.export_scene.gltf(
        filepath=output, export_format="GLB", export_yup=True,
        export_animations=True, export_animation_mode="ACTIONS", export_force_sampling=True,
        export_morph=False, export_skins=True, export_cameras=False, export_lights=False,
        export_tangents=False, export_image_format="AUTO", export_draco_mesh_compression_enable=False,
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
        character = is_character(source)
        before = read_doc(source) if character else None
        images = 0 if character else inspect_glb(source)
        IMPORTS.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=IMPORTS) as scratch:
            output = Path(scratch) / "model.glb"
            env = dict(os.environ, TMPDIR=scratch, XDG_CACHE_HOME=scratch, XDG_CONFIG_HOME=scratch,
                       BLENDER_USER_RESOURCES=scratch, PYTHONDONTWRITEBYTECODE="1")
            subprocess.run([blender, "--background", "--factory-startup", "--disable-autoexec",
                            "--offline-mode", "-t", "4", "--python-exit-code", "1",
                            "--python", str(Path(__file__).resolve()), "--", str(source), str(output),
                            *["character"] * character],
                           check=True, env=env)
            if character:
                extras = before.get("asset", {}).get("extras") or {}
                if "parallax" in extras:
                    carry_choices(output, extras["parallax"])
                _, clips, report = inspect_character(output)
                if clips < len(before.get("animations", [])):
                    raise ValueError("One or more clips were lost during conversion")
                if not same_places(loose_parts(before), loose_parts(read_doc(output))):
                    raise ValueError("Blender moved a part that hangs on a bone. Join it to the skinned mesh first")
                print(report)
            elif inspect_glb(output, prepared=True) < images:
                raise ValueError("One or more textures were lost during conversion")
            # Publish only after validation. A hard link cannot overwrite a
            # destination created during the Blender run.
            os.link(output, target)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Could not prepare GLB: {exc}\n")
    print(f"Ready: {target}")


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        source, output, *kind = sys.argv[sys.argv.index("--") + 1:]
        (convert_character if kind == ["character"] else convert)(source, output)
    else:
        main()
