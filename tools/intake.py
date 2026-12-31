"""One way in for files of other programs. Studio, the MCP tool project_add_asset and this command use the same code.

    python3 tools/intake.py --blender-check
    python3 tools/intake.py FILE OUT.glb [--onto CHARACTER.glb] [--up y|z] [--inside NAME]

What a file is follows from its content, not from its name. The reader runs in a process of its own, with limits on
memory, time and size, and on Linux with bubblewrap without network and without any other file than those beside the
model. The answer names what came in, what did not, and what to do about it. The originals stay in OUT.glb.source.zip.
"""
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile

if __package__:
    from . import adopt_glb, intake_files, pictures, sounds
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import adopt_glb
    import intake_files
    import pictures
    import sounds

check = adopt_glb.check
MODELS = {"glb": "GLB", "gltf": "glTF", "fbx": "FBX", "obj": "OBJ", "stl": "STL", "ply": "PLY", "blend": "Blender", "usd": "USD",
          "dae": "COLLADA", "3mf": "3MF", "bvh": "BVH"}
KINDS = {**dict.fromkeys(MODELS, "model"), "zip": "archive"}
OUTPUT = 128 << 20
ANSWER = 32 << 10
SECONDS = 150
NAME = r"(?:[A-Za-z0-9][A-Za-z0-9 _.()+-]{0,79}/){0,3}[A-Za-z0-9][A-Za-z0-9 _.()+-]{0,119}\.[A-Za-z0-9]{1,8}"


def sniff(head, name="", size=0):
    """(kind, form) of a file from its first 4096 bytes. The name only decides where the content leaves a choice."""
    ending = name.rpartition(".")[2].lower()
    if head[:2] in (b"\xff\xfe", b"\xfe\xff") and ending == "dae":
        head = head[:len(head) & ~1].decode("utf-16", "replace").encode()
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if head[:4] == b"glTF":
        return "model", "glb"
    # A ZIP can show the head of the file inside.
    if head[:4] == b"PK\3\4" and ending == "3mf":
        return "model", "3mf"
    if head[:4] in (b"PK\3\4", b"PK\5\6") and ending != "usdz":
        return "archive", "zip"
    if head[:18] == b"Kaydara FBX Binary" or b"FBXHeaderExtension" in head or re.match(rb"; *FBX", text):
        return "model", "fbx"
    if head[:7] == b"BLENDER" or ending in ("blend", "blend1") and head[:4] in (b"\x28\xb5\x2f\xfd", b"\x1f\x8b\x08\x00", b"\x1f\x8b\x08\x08"):
        return "model", "blend"
    if head[:8] == b"PXR-USDC" or head[:5] == b"#usda" or ending == "usdz" and head[:2] == b"PK":
        return "model", "usd"
    if re.match(rb"ply\r?\n", head):
        return "model", "ply"
    if head[:4] in (b"\0\1\0\0", b"OTTO", b"true", b"ttcf", b"wOFF", b"wOF2"):
        return "font", {b"OTTO": "otf", b"ttcf": "ttc", b"wOFF": "woff", b"wOF2": "woff2"}.get(head[:4], "ttf")
    if (found := sounds.known(head)) and not (found == "mp3" and ending in pictures.SUFFIXES):
        return "sound", found
    if text[:5] == b"solid" and re.search(rb"facet\s+normal", head) or size > 84 and size == 84 + 50 * int.from_bytes(head[80:84], "little"):
        return "model", "stl"
    if re.match(rb"HIERARCHY\s+ROOT\s", text):
        return "model", "bvh"
    if text[:1] == b"{":
        if b'"__header__"' in head and b"LDtk" in head:
            return "level", "ldtk"
        if ending in ("tmj", "tsj") or b'"tiledversion"' in head or b'"tilewidth"' in head and b'"layers"' in head:
            return "level", "tmj"
        if b'"frames"' in head and b'"frame"' in head and re.search(rb'"[wh]"\s*:', head):
            return "picture", "sheet"
        if ending == "gltf" or re.search(rb'"(?:asset|scenes|nodes|meshes|accessors|bufferViews)"\s*:', head) and ending != "json":
            return "model", "gltf"
        return "table", "json"
    if text[:1] == b"[":
        return "table", "json"
    if text[:1] == b"<":
        if re.search(rb"<map[\s>]", head):
            return "level", "tmx"
        if re.search(rb"<COLLADA", head):
            return "model", "dae"
        if re.search(rb"(?i)<!doctype html|<html", head):
            return "other", "html"
        if re.search(rb"<(?:\w+:)?svg[\s>]", head) or ending == "svg":
            return "picture", "svg"
        return "other", "xml"
    if head[:26].startswith(b"version https://git-lfs"):
        return "other", "lfs"
    if (found := pictures.known(head)) and (found not in ("tga", "ppm") or ending in ("tga", "icb", "vda", "ppm", "pgm", "pnm")):
        return "picture", found
    if ending == "stl":
        return "model", "stl"
    plain = b"\0" not in head
    if plain and re.search(rb"(?m)^\s*(?:v|vn|vt|f)\s+[-+\d.]", head) or ending == "obj" and plain and re.search(rb"(?m)^\s*(?:mtllib|usemtl|o|g)\s", head):
        return "model", "obj"
    if plain and re.search(rb"(?m)^\s*newmtl\s", head):
        return "other", "mtl"
    if ending in ("po", "pot") and plain and re.search(rb'(?m)^\s*(?:msgid|msgctxt)\s+"', head):
        return "words", "po"
    if ending in ("yarn", "ink"):
        return "other", ending
    if ending in ("csv", "tsv") and (plain or head[:2] in (b"\xff\xfe", b"\xfe\xff")):
        return "table", ending
    if ending in ("max", "ma", "mb", "c4d", "ztl", "lwo", "3ds", "skp", "step", "stp", "sldprt", "x", "dae", "abc", "bvh", "3mf"):
        return "other", ending
    return "other", ""


ADVICE = {
    "html": "This is a web page, not the file itself. The download needs a sign-in or another link. Download the file again.",
    "lfs": "This is a Git LFS pointer, not the file itself. Run git lfs pull, or download the file from its page.",
    "mtl": "This holds only materials. Name the OBJ file instead. It takes its MTL file along.",
    "xml": "This XML file is no Tiled map. Parallax reads TMX, TMJ and LDtk.",
    "dae": "The name says COLLADA, but the file holds something else. Export or download it again.",
    "bvh": "The name says BVH, but the file does not begin with a skeleton. Export or download it again.",
    "3mf": "The name says 3MF, but the file is no archive. Export or download it again.",
    "yarn": "Parallax does not run Yarn conversations yet. Write the lines as texts 6 to 31 and the answers as rules with the event choose, see PLAY.md, Offers and choices.",
    "ink": "Parallax does not run Ink stories yet. Write the lines as texts 6 to 31 and the answers as rules with the event choose, see PLAY.md, Offers and choices.",
    "": "Parallax does not know this kind of file. It opens GLB, glTF, VRM, FBX, COLLADA, OBJ, STL, PLY, 3MF, BVH and Blender files, ZIP archives with one of them, "
        "pictures, SVG drawings, Aseprite sprites, WAV, MP3 and OGG sounds, TTF, OTF and WOFF fonts, Tiled and LDtk maps, PO translations, and CSV and JSON tables.",
}


def advice(form):
    return ADVICE.get(form) or f"Parallax does not open {form.upper() if len(form) < 6 else form} files. Open it in the program that made it and export " + (
        "GLB or FBX." if form in ("max", "ma", "mb", "c4d", "ztl", "lwo", "3ds", "skp", "step", "stp", "sldprt", "x", "abc") else
        "a common format.")


# ---- In the worker -------------------------------------------------------------

def gather(raw, beside):
    """One GLB from a .gltf file, its buffers and its pictures."""
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ValueError("This glTF file is cut off or no JSON. Export it again.") from None
    check(isinstance(doc, dict) and isinstance(doc.get("asset"), dict) and str(doc["asset"].get("version", "")).startswith("2"), "Expected glTF 2.0. Export the model again as glTF 2.0 or GLB.")
    glb = adopt_glb.Glb.__new__(adopt_glb.Glb)
    glb.doc, glb.new, glb.bin = doc, {}, memoryview(b"")

    def data_of(uri, what):
        import base64
        from urllib.parse import unquote
        check(isinstance(uri, str) and uri, f"{what} of this glTF file names no data.")
        if uri.startswith("data:"):
            try:
                return base64.b64decode(uri.partition(",")[2], validate=True)
            except ValueError:
                raise ValueError(f"{what} inside this glTF file is damaged.") from None
        check(not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]+:", uri), f"{what} lies on the web. Download it, put it beside the model and name it there.")
        spot = beside.find(unquote(uri))
        check(spot, f"Missing file {re.sub('[^ -~]', '?', unquote(uri))[-80:]}. Keep the glTF files together.")
        return beside.get(spot)
    parts, starts, at = [], [], 0
    for k, row in enumerate(glb.list("buffers")):
        data = data_of(row.get("uri"), f"Buffer {k}")
        size = row.get("byteLength")
        check(type(size) is int and 0 < size <= len(data), f"Buffer {k} of this glTF file is shorter than its byteLength. Its .bin file is cut off or belongs to another model.")
        parts.append(data[:size] + b"\0" * (-size % 4))
        starts.append(at)
        at += len(parts[-1])
        check(at <= 256 << 20, "The data of this glTF file is larger than 256 MiB.")
    glb.bin = memoryview(b"".join(parts))
    for k, row in enumerate(glb.list("bufferViews")):
        own = row.get("buffer")
        start, size = row.get("byteOffset", 0), row.get("byteLength")
        check(type(own) is int and 0 <= own < len(parts) and type(start) is int and type(size) is int and 0 <= start and 0 < size <= len(parts[own]) - start,
              f"Buffer view {k} of this glTF file lies outside its buffer.")
        row.update(buffer=0, byteOffset=starts[own] + start)
        for how in (row.get("extensions") or {}).values():
            if isinstance(how, dict) and type(how.get("buffer")) is int and 0 <= how["buffer"] < len(parts):
                how.update(byteOffset=starts[how["buffer"]] + how.get("byteOffset", 0), buffer=0)
    for k, row in enumerate(glb.list("images")):
        if "uri" in row:
            row["bufferView"] = glb.add_view(data_of(row.pop("uri"), f"Picture {k}"))
    return glb


def common_pictures(glb, shop):
    """Pictures of any kind as PNG or JPEG. WebP stays for tools/adopt_glb.py only where bin/picture is missing."""
    changed = 0
    for k, row in enumerate(glb.list("images")):
        if type(row.get("bufferView")) is not int:
            continue
        data = bytes(glb.view(row["bufferView"]))
        kind = pictures.known(data)
        if kind in ("png", "jpg"):
            row["mimeType"] = pictures.mime(data)
            wide, high, _ = adopt_glb.plain_facts(data)
            if 0 < max(wide, high) <= pictures.SIDE and len(data) <= pictures.BYTES:
                continue
        out, mime, _ = shop.ready(data, str(row.get("name") or f"Picture {k + 1}")[:60])
        row["bufferView"], row["mimeType"] = glb.add_view(out), mime
        changed += 1
    for texture in glb.list("textures"):
        for name in ("EXT_texture_webp", "EXT_texture_avif", "KHR_texture_basisu", "MSFT_texture_dds"):
            own = (texture.get("extensions") or {}).pop(name, None)
            if isinstance(own, dict) and "source" in own and (name in ("EXT_texture_webp", "EXT_texture_avif") or "source" not in texture):
                texture["source"] = own["source"]
        if texture.get("extensions") == {}:
            del texture["extensions"]
    for name in ("EXT_texture_webp", "EXT_texture_avif", "KHR_texture_basisu", "MSFT_texture_dds"):
        glb.forget(name)
    return changed


def join_occlusion(glb, shop):
    """Soft shadows from a picture of their own go into the red channel beside roughness and metal."""
    made, count = {}, 0
    textures, images = glb.list("textures"), glb.list("images")

    def source(info):
        check(isinstance(info, dict) and type(info.get("index")) is int and 0 <= info["index"] < len(textures)
              and type(textures[info["index"]].get("source")) is int and 0 <= textures[info["index"]]["source"] < len(images), "A texture of the model refers to a missing picture.")
        return textures[info["index"]]["source"]
    for material in glb.list("materials"):
        own, surface = material.get("occlusionTexture"), material.setdefault("pbrMetallicRoughness", {})
        other = surface.get("metallicRoughnessTexture")
        if own is None or other is not None and source(other) == source(own):
            continue
        if other is not None and adopt_glb.placement(own) != adopt_glb.placement(other):
            continue    # adopt_glb says that it stays out.
        key = source(own), None if other is None else source(other)
        if key not in made:
            paths = [None if k is None else shop.put(bytes(glb.view(images[k]["bufferView"])), "The picture of the soft shadows")[0] for k in key]
            data = shop.bake([f"{paths[0]}:0:+", *([f"{paths[1]}:1:+", f"{paths[1]}:2:+"] if paths[1] else ["=255", "=255"])])
            images.append({"mimeType": pictures.mime(data), "bufferView": glb.add_view(data)})
            textures.append({**textures[own["index"]], "source": len(images) - 1})
            made[key] = len(textures) - 1
        surface["metallicRoughnessTexture"] = {**(other or own), "index": made[key]}
        surface["metallicRoughnessTexture"].pop("strength", None)
        material["occlusionTexture"] = {**own, "index": made[key]}
        count += 1
    return count


def loose_maps(found, beside, shop):
    """Pictures that no material names but that are called like the model or the material."""
    told = []
    names = [p for p in beside.siblings(beside.name) + [p for p in beside.store.sizes if p.startswith(tuple(
        f"{beside.home + '/' if beside.home else ''}{folder}/" for folder in ("textures", "Textures", "maps", "tex")))] if p.rpartition(".")[2].lower() in pictures.SUFFIXES]
    stem = re.sub(r"[^a-z0-9]+", "_", beside.name.rpartition("/")[2].rpartition(".")[0].lower()).strip("_")
    for material in found.materials or []:
        asked = getattr(material, "asked", {})
        for role, name in asked.items():
            spot = beside.find(name, pictures.SUFFIXES)
            if spot:
                material.maps[role], material.names[role] = beside.get(spot), spot.rpartition("/")[2]
            else:
                found.missing.append(re.split(r"[\\/]", name)[-1])
    drawn = {t.material for thing in found.things for t in thing.parts if t.uv is not None}
    for k, material in enumerate(found.materials):
        if material.maps or k not in drawn and found.materials:
            continue
        titles = [re.sub(r"[^a-z0-9]+", "_", material.name.lower()).strip("_")] + ([stem] if len(found.materials) == 1 else [])
        for title in titles:
            own = {}
            for path in names:
                base, what, directx = pictures.role(path.rpartition("/")[2])
                if title and base == title:
                    own.setdefault(what or "base", (path, directx))
            if "base" in own or len(own) > 1:
                for role, (path, directx) in own.items():
                    if role not in pictures.UNUSED:
                        material.maps[role], material.names[role] = beside.get(path), path.rpartition("/")[2]
                        material.directx |= role == "normal" and directx
                told += [path.rpartition("/")[2] for path, _ in own.values()]
                break
    if told:
        found.notes.append(f"The model names no pictures. These have its name and went onto it: {', '.join(told[:8])}.")


def by_blender(home, form):
    """What tools/intake.py let Blender export before this worker started."""
    path = Path(home) / "blender.glb"
    check(path.is_file(), f"Blender could not open this {MODELS[form]} file. Open it in Blender and export GLB.")
    check(not path.is_symlink() and path.stat().st_size <= OUTPUT, "Blender GLB exceeds the 128 MiB import limit or is linked.")
    return path.read_bytes()


def read_model(raw, form, beside, shop, options):
    """(GLB before adopt_glb, Found)"""
    if __package__:
        from .intake_mesh import Found, build
    else:
        from intake_mesh import Found, build
    up = options.get("up")
    if form in ("glb", "gltf", "blend", "usd"):
        found = Found({"glb": "GLB", "gltf": "glTF", "blend": "Blender", "usd": "USD"}[form], metres=1.0)
        glb = gather(raw, beside) if form == "gltf" else adopt_glb.Glb(by_blender(beside.work, form) if form in ("blend", "usd") else raw)
        found.program = re.sub(r"[^ -~]+", " ", str((glb.doc.get("asset") or {}).get("generator", "")))[:60]
        if __package__:
            from . import intake_vrm
        else:
            import intake_vrm
        turned = form == "glb" and intake_vrm.settle(glb, found)
        changed = common_pictures(glb, shop)
        if changed:
            found.notes.append(f"{changed} picture{'s are' if changed > 1 else ' is'} now PNG or JPEG.")
        joined = join_occlusion(glb, shop)
        if joined:
            found.notes.append("Ambient occlusion now shares a picture with roughness and metal.")
        found.notes += shop.notes
        plain = form == "glb" and not changed and not joined and not turned
        return (raw if plain else glb.pack()), found, {}
    if form in ("fbx", "dae", "3mf", "bvh"):
        reader = getattr(importlib.import_module("intake_" + form), "read_" + form)
        found = reader(raw, beside, *([up] if up and form == "bvh" else []))
    else:
        if __package__:
            from . import intake_plain
        else:
            import intake_plain
        reader = getattr(intake_plain, "read_" + form)
        found = reader(raw, *(() if form == "stl" else (beside,)), *([up] if up else []))
    missing = found.missing = getattr(found, "missing", [])
    loose_maps(found, beside, shop)
    if missing:
        names = list(dict.fromkeys(missing))
        found.lost.append(f"{len(names)} picture{'s' if len(names) > 1 else ''} that the model names ({', '.join(re.sub('[^ -~]', '?', n)[:48] for n in names[:6])}"
                          f"{' and more' if len(names) > 6 else ''}). Put {'them' if len(names) > 1 else 'it'} beside the model, or in a folder textures, and import again.")
    out, facts = build(found, shop, re.sub(r"[^ -~]+", "", Path(beside.name).stem)[:80] or "Model")
    return out, found, facts


ORDER = ("glb", "vrm", "gltf", "fbx", "blend", "usd", "dae", "obj", "ply", "3mf", "stl", "bvh")


def inside(store, wanted):
    """The model of an archive: the one that is asked for, or the best kind of file and the largest of these."""
    rows = []
    for name, size in store.sizes.items():
        ending = name.rpartition(".")[2].lower()
        ending = {"usda": "usd", "usdc": "usd", "usdz": "usd"}.get(ending, ending)
        if ending in ORDER:
            rows.append((ORDER.index(ending), -size, name))
    if wanted:
        found = [r for r in rows if r[2] == wanted] or [r for r in rows if r[2].rpartition("/")[2].lower() == wanted.lower()]
        check(found, f"The archive holds no {wanted[-80:]}. It has {', '.join(r[2][-60:] for r in sorted(rows)[:8]) or 'no model'}.")
        return found[0][2], []
    if not rows:
        return None, []
    rows.sort()
    return rows[0][2], [r[2] for r in rows[1:]]


def work(home, files, sdk, options):
    """Read, convert, check. Everything untrusted happens here."""
    if __package__:
        from .intake_files import Archive, Beside, Folder
    else:
        from intake_files import Archive, Beside, Folder
    import io
    home, sdk, name = Path(home), Path(sdk), options["name"]
    store = Folder(files)
    beside = Beside(store, name)
    beside.work = home
    raw = beside.get(name)
    digest = hashlib.sha256(raw).hexdigest()
    kind, form = sniff(raw[:4096], name, len(raw))
    notes = []
    if kind == "archive":
        store = Archive(io.BytesIO(raw))
        lead, rest = inside(store, options.get("inside"))
        if not lead:
            if __package__:
                from .intake_maps import lead_of
            else:
                from intake_maps import lead_of
            lead = lead_of(store.sizes)
        if not lead and store.unsafe:
            raise ValueError(f"This ZIP archive has no model at a safe place. The path {re.sub('[^ -~]', '?', store.unsafe[0])[:80]} leads out of the archive, so it was not opened. Pack the files again without folders above them.")
        check(lead, "This ZIP archive holds no model and no picture that Parallax opens. It has " + (
            ", ".join(n[-60:] for n in list(store.sizes)[:6]) or ("only hidden files" if store.hidden else "no files")) + ".")
        archive_name, beside = name, Beside(store, lead)
        beside.work, beside.left = home, beside.left
        raw = beside.get(lead)
        kind, form = sniff(raw[:4096], lead, len(raw))
        check(form not in ("blend", "usd"), f"Unpack the archive first. {MODELS.get(form, 'This')} files open only by themselves.")
        notes.append(f"Took {lead[-80:]} from the archive." + (f" It also holds {', '.join(n[-50:] for n in rest[:6])}{' and more' if len(rest) > 6 else ''}. Take one with inside." if rest else ""))
        beside.read_files = {**beside.read_files}
        if store.unsafe:
            notes.append(f"Paths of the archive that lead out of it were not opened: {len(store.unsafe)}.")
    check(kind in ("model", "picture"), advice(form) if kind == "other" else
          f"{Path(name).name} is a map or a table and no model. The tool project_add_asset brings it into a level." if kind in ("level", "table") else
          f"{Path(name).name} is a font and no model. The tool project_add_asset brings it into a game, for its texts and titles." if kind == "font" else
          f"{Path(name).name} is a sound and no model. Import it under Sounds, or with project_add_asset.")
    shop = pictures.Shop(home, sdk / "bin/picture")
    title = Path(beside.name).stem
    onto, join = home / "base.glb" if options.get("onto") else None, options.get("join", "")
    if Path("/base.glb").is_file():
        onto = Path("/base.glb")
    maps, sprite = kind == "picture", False
    if options.get("frames") or options.get("fps") or options.get("faces") or form == "sheet":
        check(maps, "The fields frames, fps and faces belong to pictures with several frames.")
    if maps:
        if __package__:
            from . import intake_sprite
        else:
            import intake_sprite
        sprite, was = intake_sprite.moving(raw, form, options), intake_sprite.is_board(onto.read_bytes()) if onto else ""
        if was == "sprite" and not sprite:      # The picture has one frame now.
            sprite, onto, options = form == "ase", None, {**options, "onto": False}
        if sprite and onto and not was:
            check(form == "ase", "A sheet with several frames becomes a model of its own. Leave slot and replace_model out, or name a sprite that came in before.")
            sprite = False
            notes.append("The first frame of the sprite went onto the model. Without replace_model it becomes a board that moves.")
    check(sprite or not options.get("faces"), "The field faces is for a sprite with frames. For one picture give frames=1x1 as well.")
    if sprite:
        if __package__:
            from .intake_mesh import Found
        else:
            from intake_mesh import Found
        check(join != "--moves", f"{Path(beside.name).name} is a sprite. Its movements belong to its own pictures.")
        made, facts, told, lost = intake_sprite.work(raw, form, beside, shop, options, re.sub(r"[^ -~]+", "", title)[:80] or "Sprite")
        found, maps = Found(facts["format"], metres=1.0), False
        found.notes, found.lost = told, lost
        join = ""
    elif maps:
        if __package__:
            from . import intake_maps
            from .intake_mesh import Found
        else:
            import intake_maps
            from intake_mesh import Found
        check(join != "--moves", f"{Path(beside.name).name} is a picture and holds no movements.")
        made, facts, told, lost = intake_maps.work(home, beside, beside.name, onto.read_bytes() if onto else None, shop, options)
        found = Found(facts["format"], metres=1.0)
        found.notes, found.lost = told, lost
    else:
        for key in ("material", "normal", "repeat"):
            check(options.get(key) is None, f"The field {key} belongs to pictures, and this file is a model.")
        made, found, facts = read_model(raw, form, beside, shop, options)
    moves = not maps and adopt_glb.only_moves(made)
    joined = bool(options.get("onto")) and not sprite and (maps or join == "--onto" or join == "--slot" and moves)
    if joined and not maps:
        out, more = adopt_glb.adopt_moves(onto.read_bytes(), made, title)
    else:
        out, more = adopt_glb.adopt(made, title, moves=join == "--moves")
    (home / "model.glb").write_bytes(out)
    said = {}
    if join != "--moves":
        try:
            run = subprocess.run([sdk / "bin/character", "inspect", home / "model.glb"], stdout=subprocess.PIPE, timeout=60)
            said = json.loads(run.stdout)
        except (ValueError, subprocess.TimeoutExpired):
            raise ValueError("The model needs more memory or time than an import may use. Reduce it first, in Blender with the modifier Decimate.") from None
        check(said.get("ok"), said.get("reason", "The players cannot read the model."))
    changed = notes + found.notes + [n for n in more if not n.startswith("Left out: ")]
    lost = found.lost + [n[10:11].upper() + n[11:] for n in more if n.startswith("Left out: ")]
    opened = {"format": found.format, **({"program": found.program} if found.program else {}), **facts}
    if not facts and said:
        opened.update(triangles=said["triangles"], **({"clips": said["clips"][:40]} if said.get("clips") else {}))
        size = None if said.get("clips") or said.get("joints") else adopt_glb.bounds(adopt_glb.Glb(out))
        if size:
            opened["size_m"] = [round(b - a, 4) for a, b in zip(*size[:2])]
    if said.get("joints") and not maps and not sprite:
        # What the players take for legs, hands and a face, whatever kind of file it was. None is a thing to them.
        opened["body"] = said.get("body")
        only = said.get("states", {}).get("idle", {}).get("clip")
        if len(said.get("clips") or []) == 1 and only and (said.get("body") or {}).get("legs"):
            # Nobody can tell by such a name what it shows.
            opened["one_clip"] = f"{only[:80]} plays while it stands. If it is a walk, call project_animation with clips move set to it and own_motion idle."
    origin = None if joined or join == "--moves" else adopt_glb.origin(out, "m" if "size_units" not in opened else "units")
    if origin:
        changed.append(origin[1])
    kept = dict(beside.read_files) if store.__class__ is Folder else {name.rpartition("/")[2]: Path(files, name).read_bytes()}
    with zipfile.ZipFile(home / "source.zip", "x", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for leaf, data in sorted(kept.items()):
            how = zipfile.ZipInfo(leaf)
            how.compress_type = zipfile.ZIP_STORED if pictures.known(data[:32]) or data[:2] == b"PK" else zipfile.ZIP_DEFLATED
            archive.writestr(how, data)
    pin = hashlib.sha256("".join(f"{hashlib.sha256(data).hexdigest()} {leaf}\n" for leaf, data in sorted(kept.items())).encode()).hexdigest()
    same = form == "glb" and store.__class__ is Folder and out == raw
    return {"ok": True, "sha256": digest, "files": len(kept), "joined": joined, "same": same, "source_hash": pin, "opened": opened, **({"origin": origin[0]} if origin else {}),
            "changed": list(dict.fromkeys(changed)), "left_out": list(dict.fromkeys(lost))}


def worker(home, files, sdk):
    os.chdir(home)
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
        resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
        resource.setrlimit(resource.RLIMIT_FSIZE, (512 << 20, 512 << 20))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ImportError, ValueError, OSError):
        pass    # Windows has no such limits. The time limit still holds.
    try:
        said = work(home, files, sdk, json.loads(Path(home, "job.json").read_text()))
    except ValueError as error:
        said = {"ok": False, "reason": str(error)[:600]}
    except MemoryError:
        said = {"ok": False, "reason": "The file needs more memory than an import may use. Export fewer or smaller things."}
    except (OSError, subprocess.SubprocessError):
        said = {"ok": False, "reason": "The import could not write or start what it needs. Check the free space of the disk, and that bin/character and bin/picture are built."}
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError, RecursionError, ZeroDivisionError, struct.error, ArithmeticError, AssertionError) as error:
        if options_trace():
            raise
        said = {"ok": False, "reason": f"The file is damaged in a way that the reader does not know ({type(error).__name__}). Export it again, or export GLB."}
    print(json.dumps(said))
    return 0 if said["ok"] else 1


def options_trace():
    return os.environ.get("PX_INTAKE_TRACE") == "1"


# ---- Outside -------------------------------------------------------------------

BLENDER_SETUP = """
import bpy, sys
if bpy.context.preferences.filepaths.use_scripts_auto_execute or bpy.app.online_access:
    raise RuntimeError("Blender must be offline with automatic scripts disabled")
bpy.ops.export_scene.gltf.get_rna_type()
"""

BLENDER = BLENDER_SETUP + """
source, form, target = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_homefile(use_empty=True)
if form == "blend":
    loaded = bpy.ops.wm.open_mainfile(filepath=source, load_ui=False, use_scripts=False)
else:
    loaded = bpy.ops.wm.usd_import(filepath=source)
if "FINISHED" not in loaded:
    raise RuntimeError("Could not open the model")
saved = bpy.ops.export_scene.gltf(filepath=target, export_format="GLB", export_apply=True, export_yup=True, export_lights=True,
                                 export_animations=True, use_visible=True, export_extras=False, export_cameras=False)
if "FINISHED" not in saved:
    raise RuntimeError("Could not export GLB")
"""


def sandbox(folder, *binds, libraries=()):
    """bubblewrap with the system read-only, one private folder, no network and nothing of the user."""
    cmd = [shutil.which("bwrap"), "--die-with-parent", "--unshare-all", "--new-session", "--clearenv",
           "--setenv", "PATH", "/usr/bin", "--setenv", "HOME", "/tmp", "--setenv", "PYTHONDONTWRITEBYTECODE", "1", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
           "--ro-bind", "/usr", "/usr", "--ro-bind-try", "/lib", "/lib", "--ro-bind-try", "/lib64", "/lib64", "--ro-bind-try", "/etc/fonts", "/etc/fonts"]
    if options_trace():
        cmd += ["--setenv", "PX_INTAKE_TRACE", "1"]
    if libraries:
        cmd += ["--dir", "/runtime", "--setenv", "LD_LIBRARY_PATH", "/runtime"]
        for name, source in libraries:
            cmd += ["--ro-bind", source, "/runtime/" + name]
    for kind, source, target in binds:
        cmd += [kind, source, target]
    return [*cmd, "--bind", folder, "/work", "--chdir", "/work"]


def apart(script, home, files=None, seconds=90):
    """The answer of a small reader in tools/, which runs in a process of its own. It gets `home`, then `files` or this kit."""
    sdk = Path(__file__).resolve().parents[1]
    if sys.platform == "linux" and shutil.which("bwrap"):
        parts = ("tools", "graphics/ui_font.h", "shaders/ui_font.bin") if files is None else ("tools",)
        cmd = sandbox(home, *(("--ro-bind", sdk / part, f"/sdk/{part}") for part in parts), *([("--ro-bind", files, "/files")] if files else []))
        cmd += ["/usr/bin/python3", "-IB", f"/sdk/tools/{script}", "/work", "/files" if files else "/sdk"]
    else:
        cmd = [sys.executable, "-IB", sdk / "tools" / script, home, files or sdk]
    try:
        run = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=None if options_trace() else subprocess.DEVNULL, timeout=seconds)
        said = json.loads(run.stdout)
    except (ValueError, subprocess.TimeoutExpired):
        raise ValueError("The file needs more memory or time than an import may use. Try a smaller one.") from None
    check(said.pop("ok", False), said.get("reason", "The file cannot be read."))
    return said


LIBRARY = re.compile(r"lib[a-zA-Z0-9_+.-]{1,96}\.so(?:\.[0-9]{1,6})*")
MAX_LIBRARIES = 32


def trusted_library(source, name):
    """Only an installed shared object, never a user directory or a file from the model."""
    if not LIBRARY.fullmatch(name) or not source.is_absolute() or source.name != name:
        return None
    try:
        real = source.resolve(strict=True)
        if not real.is_relative_to("/opt") or not LIBRARY.fullmatch(real.name) or not (real.name == name or real.name.startswith(name + ".")):
            return None
        for path in (real, *real.parents):
            info = path.lstat()
            if info.st_uid != 0 or info.st_mode & 0o022 or stat.S_ISLNK(info.st_mode):
                return None
            if path == real and (not stat.S_ISREG(info.st_mode) or not 64 <= info.st_size <= 512 << 20):
                return None
        with real.open("rb") as stream:
            header = stream.read(18)
        if header[:4] == b"\x7fELF" and header[4:6] in (b"\x01\x01", b"\x02\x01") and header[16:18] == b"\x03\x00":
            return real
    except (OSError, RuntimeError):
        pass
    return None


def library_cache():
    """Consult the system loader cache for exact names, ignoring caller-controlled search paths."""
    tool = next((p for p in ("/usr/bin/ldconfig", "/usr/sbin/ldconfig", "/sbin/ldconfig") if Path(p).is_file()), None)
    if not tool:
        return {}
    with tempfile.TemporaryFile() as listing:
        result = subprocess.run([tool, "-p"], stdin=subprocess.DEVNULL, stdout=listing, stderr=subprocess.DEVNULL,
                                env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}, timeout=5)
        if result.returncode or listing.tell() > 4 << 20:
            return {}
        listing.seek(0)
        rows = re.findall(rb"^\s*(\S+) \([^)\n]+\) => (/[^\n]+)$", listing.read(), re.M)
    paths = {}
    for key, source in rows:
        paths.setdefault(os.fsdecode(key), []).append(Path(os.fsdecode(source)))
    return paths


def blender_runtime(folder, form):
    """Check the converter without exposing an import. Inspect only the installed binary's loader trace."""
    blender = shutil.which("blender")
    check(blender, f"Opening a {MODELS[form]} file needs Blender on this computer. Install it from blender.org, or export the model as GLB there.")
    check(sys.platform == "linux" and shutil.which("bwrap"), f"Opening a {MODELS[form]} file here needs Linux and bubblewrap. Export the model as GLB from Blender.")
    program = Path(blender).resolve()
    installed = program.is_relative_to("/usr")
    binds = [] if installed else [("--ro-bind", program.parent, "/blender")]
    run = str(program) if installed else "/blender/" + program.name
    libraries, available = {}, None
    failure = "Blender could not start in isolation. Check the Blender installation and bubblewrap, or export GLB."
    try:
        # A trusted system Blender may depend on driver or compiler libraries
        # installed under /opt. Resolve transitive requirements in bounded rounds
        # with no project mount. Never run a supplied asset to discover libraries.
        for _ in range(5):
            cmd = sandbox(folder, *binds, libraries=libraries.items())
            cmd += ["/usr/bin/prlimit", "--cpu=10", f"--as={24 << 30}", f"--data={3 << 30}", "--fsize=1048576"]
            trace = installed and program.stat().st_uid == 0
            if trace:
                cmd += ["/usr/bin/env", "LD_TRACE_LOADED_OBJECTS=1"]
            with tempfile.TemporaryFile() as output:
                result = subprocess.run([*cmd, run, "--version"], stdin=subprocess.DEVNULL, stdout=output,
                                        stderr=subprocess.DEVNULL, timeout=12)
                check(result.returncode == 0 and 0 < output.tell() <= 1 << 20, failure)
                output.seek(0)
                missing = sorted(set(re.findall(rb"^\s*(\S+) => not found\s*$", output.read(), re.M))) if trace else []
            if not missing:
                return run, binds, sorted(libraries.items())
            check(len(libraries) + len(missing) <= MAX_LIBRARIES, failure)
            if available is None:
                available = library_cache()
            for key in missing:
                name = os.fsdecode(key)
                check(LIBRARY.fullmatch(name), failure)
                found = next((p for path in available.get(name, ()) if (p := trusted_library(path, name))), None)
                check(found and name not in libraries,
                      f"Blender needs {name} inside the isolated converter. Repair the system Blender libraries or export GLB.")
                libraries[name] = found
    except (OSError, subprocess.SubprocessError):
        raise ValueError(failure) from None
    raise ValueError(failure)


def blender_check():
    """Probe in an empty workspace with the same libraries and restrictions as conversion."""
    with tempfile.TemporaryDirectory(prefix="px-blender-") as folder:
        run, binds, libraries = blender_runtime(folder, "blend")
        cmd = sandbox(folder, *binds, libraries=libraries)
        cmd += ["/usr/bin/prlimit", "--cpu=15", f"--as={24 << 30}", f"--data={3 << 30}", f"--fsize={512 << 20}",
                run, "--background", "--factory-startup", "--disable-autoexec", "--offline-mode", "-t", "2",
                "--python-exit-code", "1", "--python-expr",
                BLENDER_SETUP + "print('PARALLAX_READY', '.'.join(map(str,bpy.app.version)))"]
        with tempfile.TemporaryFile() as output:
            try:
                result = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL, timeout=25)
            except (OSError, subprocess.SubprocessError):
                raise ValueError("Blender could not start in isolation. Check bubblewrap or export GLB.") from None
            output.seek(0)
            version = re.search(rb"^PARALLAX_READY ([0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3})$", output.read(1 << 20), re.M)
        check(result.returncode == 0 and version, "Check Blender's offline mode, script settings and glTF exporter, or export GLB.")
        return {"ok": True, "blender": version[1].decode(), "scripts": False, "network": False,
                "extra_libraries": [name for name, _ in libraries]}


def export_by_blender(folder, files, name, form):
    """Blender opens its own files, without their scripts, without network and with limits."""
    run, binds, libraries = blender_runtime(folder, form)
    (Path(folder) / "script.py").write_text(BLENDER)
    cmd = sandbox(folder, ("--ro-bind", files, "/files"), *binds, libraries=libraries)
    cmd += ["/usr/bin/prlimit", f"--as={24 << 30}", f"--data={3 << 30}", "--cpu=120", f"--fsize={512 << 20}", run, "--background", "--factory-startup",
            "--disable-autoexec", "--offline-mode", "-t", "2", "--python-exit-code", "1", "--python", "/work/script.py", "--", f"/files/{name}", form, "/work/blender.glb"]
    try:
        done = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    except subprocess.TimeoutExpired:
        raise ValueError(f"Blender took over three minutes with this {MODELS[form]} file. Open it in Blender and export GLB.") from None
    except OSError:
        raise ValueError("The isolated Blender converter could not start. Check bubblewrap or export GLB.") from None
    check(done.returncode not in (126, 127), "Blender could not start in isolation. Check its libraries or export GLB.")
    check(done.returncode == 0, f"Blender could not convert this {MODELS[form]} file (exit {done.returncode}). Check its contents or export GLB.")
    target = Path(folder) / "blender.glb"
    check(target.is_file() and not target.is_symlink() and 0 < target.stat().st_size <= OUTPUT,
          "Blender must produce a GLB of at most 128 MiB. Check visible objects and texture sizes.")


def convert(files, name, onto=None, join="", **options):
    """(GLB, archive with the originals, report) for the model `name` below the folder `files`.

    onto is a character. join is --onto to add movements to it, --slot to do so only when the file holds nothing
    else, and --moves to return the movements by themselves."""
    files, sdk = Path(files).absolute(), Path(__file__).resolve().parents[1]
    check((sdk / "bin/character").is_file() or (sdk / "bin/character.exe").is_file(), "Build the Blood model reader with make bin/character.")
    check(files.is_dir() and files.resolve(strict=True) == files, "Use a local folder without links.")
    bwrap = sys.platform == "linux" and shutil.which("bwrap")
    with tempfile.TemporaryDirectory(prefix="px-intake-") as folder:
        home = Path(folder)
        source_hash = None
        with intake_files.open_source(files, name) as (source, size):
            head = source.read(4096)
            _, form = sniff(head, name, size)
            if form in ("blend", "usd"):
                # The separate converter and the archiver must agree on the
                # primary file even when a creator saves again during import.
                digest = hashlib.sha256(head)
                remaining = size - len(head)
                while remaining > 0:
                    data = source.read(min(remaining, 1 << 20))
                    check(data, "The file changed during import. Try again.")
                    digest.update(data)
                    remaining -= len(data)
                check(not remaining and not source.read(1), "The file changed during import. Try again.")
                source_hash = digest.hexdigest()
        if source_hash:
            export_by_blender(folder, files, name, form)
        (home / "job.json").write_text(json.dumps({"name": name, "join": join, "onto": bool(onto), **{k: v for k, v in options.items() if v is not None}}))
        if onto is not None:
            check(Path(onto).is_file() and Path(onto).stat().st_size <= OUTPUT, "Choose a regular character GLB.")
        if bwrap:
            cmd = sandbox(folder, ("--ro-bind", sdk / "tools", "/sdk/tools"), ("--ro-bind", sdk / "bin", "/sdk/bin"), ("--ro-bind", files, "/files"),
                          *([("--ro-bind", onto, "/base.glb")] if onto is not None else []))
            cmd += ["/usr/bin/python3", "-IB", "/sdk/tools/intake.py", "--worker", "/work", "/files", "/sdk"]
        else:
            if onto is not None:
                shutil.copyfile(onto, home / "base.glb")
            cmd = [sys.executable, "-IB", sdk / "tools/intake.py", "--worker", folder, files, sdk]
        try:
            run = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=None if options_trace() else subprocess.DEVNULL, timeout=SECONDS + 30)
        except subprocess.TimeoutExpired:
            raise ValueError("The import took over three minutes. Try a smaller model.") from None
        try:
            note = json.loads(run.stdout[-ANSWER * 8:])
        except ValueError:
            raise ValueError("The import needs more memory or time than it may use. Try a smaller model.") from None
        check(run.returncode == 0 and note.pop("ok", False), note.get("reason", "Could not read the file."))
        check(not source_hash or note.get("sha256") == source_hash, "The file changed during import. Try again.")
        model, archive = home / "model.glb", home / "source.zip"
        check(model.stat().st_size <= OUTPUT, "The model would be larger than 128 MiB. Use smaller pictures or fewer triangles.")
        return model.read_bytes(), None if note.pop("same") else archive.read_bytes(), note


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--blender-check", action="store_true", help="Test offline Blender and its GLB exporter without any project")
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("out", type=Path, nargs="?")
    parser.add_argument("--onto", type=Path)
    parser.add_argument("--up", choices=("y", "z"))
    parser.add_argument("--inside")
    parser.add_argument("--material")
    parser.add_argument("--normal", choices=("opengl", "directx"))
    parser.add_argument("--repeat", type=float)
    parser.add_argument("--frames", help="Columns x rows of a sheet, such as 8x4")
    parser.add_argument("--fps", type=float)
    parser.add_argument("--faces", choices=("right", "left"), help="Where a figure looks that is drawn from the side")
    args = parser.parse_args()
    try:
        if args.blender_check:
            if any(v is not None for k, v in vars(args).items() if k != "blender_check"):
                parser.error("Use --blender-check by itself")
            print(json.dumps(blender_check()))
            return 0
        if not args.file or not args.out:
            parser.error("Give a source and destination, or --blender-check")
        source = args.file.absolute()
        out, originals, note = convert(source.parent.resolve(), source.name, args.onto, "--onto" if args.onto else "", up=args.up, inside=args.inside, material=args.material, normal=args.normal, repeat=args.repeat, frames=args.frames, fps=args.fps, faces=args.faces)
        with args.out.open("xb") as f:
            f.write(out)
        if originals:
            with open(str(args.out) + ".source.zip", "xb") as f:
                f.write(originals)
        print(json.dumps({"ok": True, **note}, indent=1))
    except (OSError, ValueError) as error:
        print(json.dumps({"ok": False, "reason": str(error)}))
        sys.exit(1)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.exit(worker(*sys.argv[2:5]))
    main()
