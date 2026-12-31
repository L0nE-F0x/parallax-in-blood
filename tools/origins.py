"""Where a model comes from: its file, its rights, the settings of its import and what it takes when it is unpacked.

The record is parallax-import.json in <model>.glb.source.zip, beside the untouched original files. So it goes wherever these go.
Studio and the agent tools write the same one. A model from before has none, and only its cost can be told.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import zipfile

if __package__:
    from . import adopt_glb, intake, pictures, sounds
else:
    import adopt_glb
    import intake
    import pictures
    import sounds

NAME = "parallax-import.json"
TEXT = 4000                 # characters of a licence that the record keeps. The whole file is in the archive
ROOM = 256 << 10
LICENCE = re.compile(r"(?i)(?:^|[-_ .])(?:ofl|licen[cs]e|copying|copyright|credits?|attribution|eula|rights)(?:[-_ .]|$)")
SETTINGS = ("up", "inside", "material", "normal", "repeat", "frames", "fps", "faces")


# ---- Rights ----------------------------------------------------------------

def line(text, most=TEXT):
    return re.sub(r"[^\S\n]+", " ", re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", str(text))).strip()[:most].strip()


def short(text, most=160):
    """The same on one line, for a message or a list."""
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " ..."


def said_by(doc):
    """What the asset of a glTF or VRM file says. Sketchfab and others write it into extras."""
    asset = doc.get("asset") if isinstance(doc, dict) else None
    asset = asset if isinstance(asset, dict) else {}
    extras = asset.get("extras") if isinstance(asset.get("extras"), dict) else {}
    parts = [asset.get("copyright")] + [extras.get(k) for k in ("title", "author", "license", "licence", "copyright", "source")]
    if __package__:
        from . import intake_vrm
    else:
        import intake_vrm
    person = line(intake_vrm.rights(doc))
    return person or ". ".join(dict.fromkeys(line(p, 400).rstrip(".") for p in parts if isinstance(p, str) and line(p, 400)))


def of_file(name, data):
    if name.lower().endswith(".gltf"):
        raw = data
    elif data[:4] == b"glTF" and len(data) > 28:
        raw = data[20:20 + int.from_bytes(data[12:16], "little")]
    elif name.lower().endswith(".3mf") and data[:2] == b"PK":
        if __package__:
            from . import intake_3mf
        else:
            import intake_3mf
        return line(intake_3mf.words_of(data))
    elif name.lower().endswith(".svg"):
        if __package__:
            from . import intake_svg
        else:
            import intake_svg
        return line(intake_svg.words_of(data))
    elif sounds.known(data):
        return line(sounds.words_of(data))
    else:
        return ""
    try:
        return said_by(json.loads(raw.decode("utf-8")))
    except (ValueError, RecursionError):
        return ""


def beside(folder, name):
    """Licence texts that belong to this file: Oak-LICENSE.txt for Oak.fbx, or any in a folder of its own below imports/."""
    path = Path(folder) / name
    stem, own = path.stem.lower(), len(Path(name).parts) > 1
    out = []
    try:
        for near in sorted(path.parent.iterdir())[:500]:
            if near.suffix.lower() in (".txt", ".md", ".license") and near.is_file() and not near.is_symlink() and near.stat().st_size <= 128 << 10 and \
               LICENCE.search(near.name) and (own or near.name.lower().startswith(stem)):
                out.append((near.name, near.read_text("utf-8", "replace")))
    except OSError:
        return []
    return out[:4]


def inside(data):
    """Licence texts of a ZIP that was opened as it is."""
    out = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for info in z.infolist()[:2000]:
                leaf = info.filename.rpartition("/")[2]
                if LICENCE.search(leaf) and leaf.lower().endswith((".txt", ".md")) and info.file_size <= 128 << 10 and len(out) < 4:
                    out.append((leaf, z.read(info).decode("utf-8", "replace")))
    except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile):
        pass
    return out


def rights(name, originals, folder=None, given=None):
    """(the words, who says so). What the author gives comes first, then the file, then a text that lies beside it."""
    if given and line(given):
        return line(given), "the author"
    found = [(leaf, text) for leaf, data in originals.items() if (text := of_file(leaf, data))]
    found += [row for data in originals.values() if data[:2] == b"PK" for row in inside(data)]
    if folder is not None:
        found += beside(folder, name)
    if not found:
        return "", ""
    return line("\n\n".join(text for _, text in found)), ", ".join(dict.fromkeys(leaf for leaf, _ in found))


# ---- Cost ------------------------------------------------------------------

def size_of(data):
    """Width and height of a PNG, JPEG or WebP, from its first bytes."""
    data = memoryview(data)
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack_from(">II", data, 16)
    if data[:4] == b"RIFF":
        return adopt_glb.webp_facts(data)[:2]
    at = 2
    while data[:2] == b"\xff\xd8" and at + 9 <= len(data):
        if data[at] != 0xff:
            break
        mark = data[at + 1]
        if mark in (0xff, 1) or 0xd0 <= mark <= 0xd9:
            at += 1 if mark == 0xff else 2
            continue
        if 0xc0 <= mark <= 0xcf and mark not in (0xc4, 0xc8, 0xcc):
            high, wide = struct.unpack_from(">HH", data, at + 5)
            return wide, high
        at += 2 + int.from_bytes(data[at + 2:at + 4], "big")
    return 0, 0


def cost(raw):
    """About what a model takes on the graphics card once it is unpacked: 44 bytes for a point, 4 for a corner, and 4 for a pixel with
    a third more for its smaller copies. The file itself says nothing about that: a JPEG of 1 MB with 4096 pixels a side takes 89 MB."""
    glb = adopt_glb.Glb(raw)
    rows, meshes, nodes = glb.list("accessors"), glb.list("meshes"), glb.list("nodes")
    points = corners = 0
    for node in nodes:
        if "mesh" not in node:
            continue
        for part in meshes[node["mesh"]]["primitives"]:
            many = rows[part["attributes"]["POSITION"]]["count"]
            points += many
            corners += rows[part["indices"]]["count"] if "indices" in part else many
    shown = []
    for image in glb.list("images"):
        if "bufferView" in image:
            data = glb.view(image["bufferView"])
            wide, high = size_of(data)
            shown.append({"kind": pictures.known(bytes(data[:32])) or "", "size": [wide, high], "bytes": len(data)})
    memory = points * 44 + corners * 4 + sum(p["size"][0] * p["size"][1] * 16 // 3 for p in shown)
    return {"file_bytes": len(raw), "unpacked_bytes": memory, "triangles": corners // 3, "points": points,
            "materials": len(glb.list("materials")), "clips": len(glb.list("animations")), "pictures": shown[:64]}


def megabytes(n):
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{max(n, 0) / 1e3:.1f} KB"


# ---- The record ------------------------------------------------------------

def read(model):
    """The record beside a model, or None. A damaged one counts as none: it only informs."""
    path = Path(str(model) + ".source.zip")
    try:
        if path.is_symlink() or not path.is_file():
            return None
        with zipfile.ZipFile(path) as z:
            if z.getinfo(NAME).file_size > ROOM:
                return None
            doc = json.loads(z.read(NAME))
        return doc if isinstance(doc, dict) and isinstance(doc.get("sources"), list) and all(isinstance(s, dict) for s in doc["sources"]) else None
    except (OSError, ValueError, KeyError, RuntimeError, NotImplementedError, zipfile.BadZipFile):
        return None


def again(how, before, name, head, size=0):
    """The settings of the last import, when the same file or another version of it comes in: a model that had to be turned needs that again."""
    kind, form = intake.sniff(head, name, size)
    own = {"picture": ("material", "normal", "repeat", "frames", "fps", "faces"), "archive": ("inside", "up")}.get(kind, ("up",) if form in ("obj", "ply", "stl", "bvh") else ())
    if not before or set(how) - {"rights"}:
        return how, []
    for source in reversed(before["sources"]):
        kept = {k: v for k, v in source.get("settings", {}).items() if k in SETTINGS and k in own}
        if kept and (source.get("file") == name or Path(str(source.get("file"))).suffix.lower() == Path(name).suffix.lower() and len(before["sources"]) == 1):
            told = ", ".join(f"{k}={v}" for k, v in kept.items())
            return {**kept, **how}, [f"Used the settings of the import before again: {told}. Give how to change them."]
    return how, []


def pack(name, data):
    """An archive with one original file."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.writestr(zipfile.ZipInfo(name), data, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def lost(sdk, before, after):
    """The movements and the skeleton that a new file does not bring. Everything placed goes on without them."""
    facts = []
    for path in (before, after):
        try:
            run = subprocess.run([sdk / "bin" / ("character" + (".exe" if os.name == "nt" else "")), "inspect", path], stdout=subprocess.PIPE, timeout=60)
            facts.append(json.loads(run.stdout))
        except (OSError, ValueError, subprocess.SubprocessError):
            return []
    old, new = facts
    if not old.get("ok") or not new.get("ok"):
        return []
    if old.get("joints") and not new.get("joints"):
        return ["The file before had a skeleton and this one has none. Its movements are gone, and the player moves it as one piece."]
    kept = {str(clip).lower() for clip in new.get("clips", [])}
    gone = [clip for clip in old.get("clips", []) if str(clip).lower() not in kept]
    return [f"The file before also had the movements {', '.join(str(g)[:40] for g in gone[:8])}{' and more' if len(gone) > 8 else ''}. "
            "Add them from their file, or name others with project_animation."] if gone else []


def keep(archive, model, name, how, report, folder=None, before=None, onto=False):
    """(archive with the record, the record, what to tell). `before` is the record of the model that this one takes the place of,
    and `onto` says that the file was added to that model."""
    originals = {}
    if archive:
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            originals = {info.filename: z.read(info) for info in z.infolist()}
    words, who = rights(name, originals or {name: model}, folder, how.get("rights"))
    opened = report.get("opened", {})
    source = {"file": name, "source_hash": report.get("source_hash") or hashlib.sha256(model).hexdigest(),
              **{k: opened[k] for k in ("format", "program") if opened.get(k)},
              "settings": {k: how[k] for k in SETTINGS if k in how}, "rights": words, "rights_from": who}
    earlier = [s for s in before["sources"] if s.get("file") != name] if before and onto else []
    price = cost(model)
    record = {"parallax_import": 1, "sources": [*earlier[-15:], source], "model_sha256": hashlib.sha256(model).hexdigest(), "cost": price}
    told, left = [f"It takes about {megabytes(price['unpacked_bytes'])} when it is unpacked, with {price['triangles']:,} triangles."], []
    if words:
        told.append(f"Rights, by {who}: {short(words)}")
    else:
        old = next((s["rights"] for s in reversed(before["sources"]) if s.get("rights")), "") if before else ""
        left.append("Nothing says who owns this file and how it may be used. Check that before you share the game, and note it with how.rights."
                    + (f" About the model before it: {short(old)}" if old else ""))
    if before and not onto and (lost := [s["file"] for s in before["sources"][1:] if s.get("file")]):
        left.append(f"{', '.join(lost[:4])} had been put onto the file before. Import {'them' if len(lost) > 1 else 'it'} again if the new file does not bring {'them' if len(lost) > 1 else 'it'}.")
    out = io.BytesIO(archive or b"")
    with zipfile.ZipFile(out, "a") as z:
        z.writestr(zipfile.ZipInfo(NAME), json.dumps(record, indent=1, ensure_ascii=False).encode())
    return out.getvalue(), record, told, left


def listing(project):
    """Every model of a project with its cost, its files and its rights, for project_inspect operation=models."""
    rows, total = [], 0
    for slot, path in enumerate(project.models()):
        raw = path.read_bytes()
        found = read(path)
        price = found["cost"] if found and found.get("model_sha256") == hashlib.sha256(raw).hexdigest() and isinstance(found.get("cost"), dict) else cost(raw)
        total += price["unpacked_bytes"]
        sources = [{k: short(s[k], 300) if k == "rights" else s[k] for k in ("file", "format", "program", "settings", "rights", "rights_from") if s.get(k)}
                   for s in found["sources"]] if found else []
        rows.append({"slot": slot, "model": path.relative_to(project.root).as_posix(), **{k: price[k] for k in ("file_bytes", "unpacked_bytes", "triangles")},
                     "pictures": [p["size"] for p in price["pictures"]][:8], **({"sources": sources} if sources else {"sources": "Not recorded"})})
    return {"models": rows, "unpacked_bytes": total,
            "unclear_rights": [r["slot"] for r in rows if isinstance(r["sources"], str) or not all(s.get("rights") for s in r["sources"])]}
