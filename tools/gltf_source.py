"""Resolve local URI bytes for the Blood glTF reader. Same adapter for Studio and MCP.

The outer process only starts a bounded, offline worker and reads its results.
The worker stages numbered input files and keeps an exact copy of the originals.
No URI is ever passed to a decoder as a filename.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import unquote
import zipfile

JSON_LIMIT = 8 << 20
BINARY_LIMIT = 32 << 20
OUTPUT_LIMIT = 128 << 20


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(items):
    out = {}
    for key, value in items:
        check(key not in out, "Duplicate JSON field in the .gltf file.")
        out[key] = value
    return out


def local_name(uri, image):
    check(len(uri) <= 768 and not re.search(r"%(?![0-9A-Fa-f]{2})|%2[fF]|%5[cC]", uri),
          "Invalid escape in a glTF file name.")
    name = unquote(uri, errors="strict").removeprefix("./")
    parts = name.split("/")
    check(len(name.encode()) <= 240 and len(parts) <= 12 and not re.search(r'[\\:*?"<>|#\x00-\x1f\x7f]', name)
          and all(p and not p.startswith(".") and not p.endswith((" ", ".")) for p in parts),
          "Use local glTF files beside the model or in subfolders. No URLs, absolute paths or parent folders.")
    check(Path(name).suffix.lower() in ((".jpg", ".jpeg", ".png", ".webp") if image else (".bin",)),
          "Use .bin buffers and .png, .jpg, .jpeg or .webp images.")
    return name


def read_local(name, limit):
    parts = name.split("/")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open("/files", flags | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.fdopen(os.open(parts[-1], flags, dir_fd=fd), "rb") as src:
            info = os.fstat(src.fileno())
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"Use a regular, unlinked copy of {name}.")
            check(0 < info.st_size <= limit, f"{name} is empty or exceeds the glTF size budget.")
            data = src.read(info.st_size + 1)
            check(len(data) == info.st_size, f"{name} changed during import. Try again.")
            return data
    except OSError:
        raise ValueError(f"Missing or linked file {name}. Keep the glTF files together.") from None
    finally:
        os.close(fd)


def resolve(uri, image, remaining, files):
    check(isinstance(uri, str) and uri, "Missing a glTF file URI.")
    if uri.startswith("data:"):
        head, sep, body = uri.partition(",")
        mimes = ("image/png", "image/jpeg", "image/webp") if image else ("application/octet-stream", "application/gltf-buffer")
        check(sep and head in ("data:" + mime + ";base64" for mime in mimes), "Expected a base64 glTF buffer or picture.")
        check(0 < len(body) <= 4 * ((remaining + 2) // 3), "Inline glTF resource exceeds the size budget.")
        try:
            data = base64.b64decode(body, validate=True)
        except ValueError:
            raise ValueError("Invalid base64 data in the glTF file.") from None
    else:
        name = local_name(uri, image)
        if name not in files:
            check(all(k.casefold() != name.casefold() for k in files), "Two glTF files differ only in capitalization.")
            files[name] = read_local(name, remaining)
        data = files[name]
    check(0 < len(data) <= remaining, "Keep glTF buffers and pictures together under 32 MiB.")
    return data


def stage(name):
    check(name.endswith(".gltf") and len(name.encode()) <= 200 and not re.search(r'[/\\:\x00-\x1f\x7f]', name)
          and not name.startswith("."), "Choose a .gltf file with a simple name.")
    raw = read_local(name, JSON_LIMIT)
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    check(isinstance(doc, dict), "Expected a glTF object.")
    files = {name: raw}
    Path("scene.gltf").write_bytes(raw)
    room = BINARY_LIMIT
    for key in ("buffers", "images"):
        rows = doc.get(key, [])
        check(isinstance(rows, list) and len(rows) <= 64, f"Use up to 64 glTF {key}.")
        for i, row in enumerate(rows):
            check(isinstance(row, dict), f"Check glTF {key} entry {i}.")
            if key == "images" and "uri" not in row:
                continue
            data = resolve(row.get("uri"), key == "images", room, files)
            room -= len(data)
            Path(f"{key}-{i}").write_bytes(data)
    # Stable bytes let an agent pin all the dependencies seen in its preview.
    with zipfile.ZipFile("source.zip", "x") as archive:
        for leaf, data in sorted(files.items()):
            archive.writestr(zipfile.ZipInfo(leaf), data)
    return hashlib.sha256(raw).hexdigest(), len(files)


def worker(name, join):
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
    resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (OUTPUT_LIMIT, OUTPUT_LIMIT))
    sys.path.insert(0, "/sdk/tools")
    import adopt_glb
    digest, count = stage(name)
    tool = "/sdk/bin/character"
    result = subprocess.run([tool, "gather"], stdout=subprocess.PIPE)
    if result.returncode:
        raise ValueError(json.loads(result.stdout) if result.stdout else "Blood could not gather this glTF within the import limits.")
    raw = Path("scene.glb").read_bytes()
    joined = join == "--onto" or (join == "--slot" and adopt_glb.only_moves(raw))
    if joined:
        out, notes = adopt_glb.adopt_moves(Path("/base.glb").read_bytes(), raw, Path(name).stem)
    else:
        out, notes = adopt_glb.adopt(raw, Path(name).stem)
    Path("model.glb").write_bytes(out)
    report = subprocess.run([tool, "inspect", "model.glb"], stdout=subprocess.PIPE)
    check(report.stdout, "The glTF model exceeded the inspection limits.")
    model = json.loads(report.stdout)
    check(report.returncode == 0 and model.get("ok"), model.get("reason", "Check the glTF mesh and materials."))
    notes.insert(0, f"Packed glTF from {count} local file{'s' if count != 1 else ''}. Kept originals in .source.zip.")
    return {"ok": True, "sha256": digest, "files": count, "joined": joined, "changed": notes}


def convert(source, onto=None, join=""):
    """Return model, original source archive and a bounded conversion report."""
    source = Path(source).absolute()
    sdk = Path(__file__).resolve().parents[1]
    command = shutil.which("bwrap")
    check(sys.platform == "linux" and command, "Offline glTF import needs bubblewrap on Linux. Install it or export a GLB.")
    check((sdk / "bin/character").is_file(), "Build the Blood model reader with make bin/character.")
    check(source.parent.resolve(strict=True) == source.parent, "Use a local glTF folder without links.")
    with tempfile.TemporaryDirectory(prefix="px-gltf-") as folder:
        cmd = [command, "--die-with-parent", "--unshare-all", "--new-session", "--clearenv",
               "--setenv", "PATH", "/usr/bin", "--setenv", "HOME", "/tmp", "--dev", "/dev", "--tmpfs", "/tmp",
               "--ro-bind", "/usr", "/usr", "--ro-bind-try", "/lib", "/lib", "--ro-bind-try", "/lib64", "/lib64",
               "--ro-bind", sdk / "tools", "/sdk/tools", "--ro-bind", sdk / "bin/character", "/sdk/bin/character",
               "--ro-bind", source.parent, "/files", "--bind", folder, "/work", "--chdir", "/work"]
        if onto is not None:
            info = onto.lstat()
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= OUTPUT_LIMIT,
                  "Choose a regular character GLB.")
            cmd += ["--ro-bind", onto, "/base.glb"]
        cmd += ["/usr/bin/python3", "-IB", "/sdk/tools/gltf_source.py", source.name, join]
        try:
            result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
        except subprocess.TimeoutExpired:
            raise ValueError("glTF import took over 30 seconds. Try a smaller model.") from None
        check(result.stdout and len(result.stdout) <= 4096, "Could not run the offline glTF reader. Check bubblewrap and model size.")
        note = json.loads(result.stdout)
        check(result.returncode == 0 and note.get("ok"), note.get("reason", "Could not read the glTF file."))
        model, archive = (Path(folder) / name for name in ("model.glb", "source.zip"))
        check(model.stat().st_size <= OUTPUT_LIMIT and archive.stat().st_size <= 41 << 20, "glTF output is too large.")
        original = archive.read_bytes()
        note["source_hash"] = hashlib.sha256(original).hexdigest()
        return model.read_bytes(), original, note


if __name__ == "__main__":
    try:
        note = worker(sys.argv[1], sys.argv[2])
        check(len(json.dumps(note)) <= 3700, "Too many conversion warnings. Simplify this glTF.")
        print(json.dumps(note))
    except (MemoryError, OSError, RecursionError, ValueError, OverflowError) as error:
        reason = str(error)[:360] or "glTF import exceeded the available memory."
        print(json.dumps({"ok": False, "reason": reason}))
        sys.exit(1)
