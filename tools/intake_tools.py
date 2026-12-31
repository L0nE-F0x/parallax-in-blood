"""project_add_asset with asset=project_file: any file from imports/ into a project. The hooks in project_mcp.py are small."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import secrets

if __package__:
    from . import font_tools, intake, intake_files, map_tools, model_kit, origins, project_mcp as pm, word_tools
else:
    import font_tools
    import intake
    import intake_files
    import map_tools
    import model_kit
    import origins
    import project_mcp as pm
    import word_tools

check = pm.check
LIMIT = 128 << 20


FILE = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9 _.()+-]{0,79}/){0,3}[A-Za-z0-9][A-Za-z0-9 _.()+-]{0,119}\.[A-Za-z0-9]{1,8}")


HOW = pm.obj({"material": {"type": "string", "maxLength": 80, "description": "The name of a material of the model."}, "normal": pm.choice("opengl", "directx"),
              "repeat": pm.number(.01, 1000), "frames": {**pm.pattern("[1-9][0-9]?x[1-9][0-9]?"), "description": "Columns x rows of a sheet"}, "fps": pm.number(.1, 120), "faces": {**pm.choice("right", "left"), "description": "Where a figure looks in a sprite drawn from the side, for a side view"}, "up": pm.choice("y", "z"),
              "inside": {"type": "string", "maxLength": 200, "description": "The name of a file in the ZIP."},
              "use": {**pm.choice("title", "text", "effect", "voice", "music", "ground"), "description": "Of a font, sound or picture"},
              "models": {"type": "object", "additionalProperties": True, "description": "Of a map or table: {word in the file: model or slot}"},
              "tile": {**pm.number(.05, 100), "description": "Metres for one tile"}, "x": pm.number(-4096, 4096), "z": pm.number(-4096, 4096),
              "rights": {"type": "string", "maxLength": 2000, "description": "Who made the file and how it may be used, for the record"},
              "height": {**pm.number(.01, 200), "description": "Metres, for things without a height"}, "group": {"type": "string", "maxLength": 39}, "language": {"type": "string", "minLength": 2, "maxLength": 40, "description": "Of a translation: its name or its column"}, "large_world": pm.BOOL})


def title(path):
    """The name of a model without the ending that keeps files apart: oak_far2 for models/oak_far2_0123456789abcdef.glb."""
    return re.sub(r"(?:_[0-9a-f]{16}|-\d{10,})$", "", Path(path).stem)


def own_name(project, stem):
    """(a name that no model of the project has, what to say about it). So replace_model always finds the right one."""
    have = {title(path).lower() for path in project.slots}
    name = next(s for s in (stem, *(f"{stem[:76]}_{n}" for n in range(2, 99))) if s.lower() not in have)
    return name, [] if name == stem else [f"The project has a model called {stem} already, so this one is called {name}. To replace the other one, give replace_model={stem}."]


def slot_of(project, name):
    """The slot of the model with this name. The name may be that of its file."""
    want = title(name.removesuffix(".glb")).lower()
    names = [title(path) for path in project.slots]
    found = [i for i, own in enumerate(names) if own.lower() == want]
    if len(found) > 1:
        exact = [i for i, path in enumerate(project.slots) if Path(path).stem.lower() == name.removesuffix(".glb").lower()]
        found = exact or found
    if not found:
        near = difflib.get_close_matches(want, [n.lower() for n in names], 4, .5)
        listed = [n for n in dict.fromkeys(names) if n.lower() in near] or list(dict.fromkeys(names))[:8]
        raise ValueError(f"There is no model called {name}. This project has {', '.join(listed)}. Leave replace_model out to add a new model.")
    check(len(found) == 1, f"{len(found)} models are called {name}: slots {', '.join(map(str, found))}. Give slot instead.")
    return found[0]


def ready(root, project, args):
    """Check the request while the project is locked. Returns the arguments with a slot, and the folder and the name of the file."""
    kind = args["asset"]
    if "replace_model" in args:
        check("slot" not in args, "Give slot or replace_model, not both.")
        check(kind in ("project_file", "project_glb", "project_gltf"), "replace_model takes a file: project_file, project_glb or project_gltf.")
        slot = slot_of(project, args["replace_model"])
        args = {**args, "slot": slot, "keep_name": title(project.slots[slot])}
    if "slot" in args and kind in ("project_file", "project_glb", "project_gltf") and args["slot"] < len(project.slots):
        args = {**args, "before": origins.read(root / project.slots[args["slot"]])}
    if kind in ("project_glb", "project_gltf") and "file" in args:
        args = {**args, "folder": root / "imports"}
        check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}" + "\\." + kind[8:], args["file"]), f"{kind} takes a name such as Oak.{kind[8:]}. For any other name use asset=project_file.")
    check(kind == "project_file" or not {"how", "level"} & args.keys(), "Only project_file takes how and level.")
    pm.nested("how", pm.validate, args.get("how", {}), HOW)
    if kind != "project_file":
        return args, None
    check("slot" not in args or args["slot"] < len(project.slots), "Replace an existing slot, or leave slot out to add a new model.")
    check("file" in args, "Give file, a name in the imports folder of the project.")
    folder = root / "imports"
    check(FILE.fullmatch(args["file"]), "Give the path inside imports/, such as props/Oak 2.fbx. Names have letters, digits, spaces and _ . ( ) + -, and start with a letter or digit.")
    if not os.path.lexists(folder / args["file"]):
        there = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and not p.name.startswith("."))[:2000] if folder.is_dir() else []
        near = difflib.get_close_matches(args["file"], there, 3, .5) or there[:6]
        raise ValueError(f"There is no file {args['file']} in the imports folder of {root.name}." + (f" It has {', '.join(near)}." if near else " Put the file there first."))
    path = pm.resource(root, "imports/" + args["file"], Path(args["file"]).suffix)
    pm.regular(path, LIMIT)
    check("slot" in args or len(project.slots) < project.most_models() or kind_of(folder, args["file"])[0] in ("font", "sound", "level", "table", "words"), f"All {project.most_models()} model slots are used. Replace a model by its slot or its name.")
    return args, pm.directory(folder)


def first_bytes(folder, name):
    try:
        with intake_files.open_source(folder, name, LIMIT) as (f, size):
            return f.read(4096), size
    except (OSError, ValueError):
        return b"", 0


def kind_of(folder, name):
    """What a file is, by its content."""
    head, size = first_bytes(folder, name)
    return intake.sniff(head, name, size) if head else ("", "")


def add_any(sdk, project, args, folder):
    """Bring a file into the private copy as what it is: a model, pictures for one, a font or a sound."""
    kind, form = kind_of(folder, args["file"])
    how = args.get("how", {})
    if kind == "font":
        check("slot" not in args and how.keys() <= {"use"} and how.get("use", "text") in font_tools.USES, "A font takes no slot, and of how only use=title or use=text. Without use it is for all texts.")
        return font_tools.add(pm, project, args, folder)
    if kind == "sound":
        check("slot" not in args and how.keys() <= {"use", "rights"} and how.get("use", "effect") not in font_tools.USES, "A sound takes no slot, and of how only rights and use=effect, use=voice or use=music.")
        return add_sound(sdk, project, args, folder)
    if kind == "words" or form in ("csv", "tsv") and word_tools.is_table(folder, args["file"], how):
        return word_tools.add(project, args, folder, form)
    check("language" not in how, "how.language is for translations: a PO file, or a table with a column for each language.")
    if kind in ("level", "table"):
        return map_tools.add(sdk, project, args, folder, form)
    if how.get("use") == "ground":
        check(kind != "map" and not how.keys() - {"use", "normal", "inside"}, "For the ground, how takes only use, normal and inside.")
        out = add_file(sdk, project, {**args, "how": {k: v for k, v in how.items() if k != "use"}}, folder)
        slot = out.get("added_slot", out.get("replaced_slot"))
        check(slot < pm.game_scene.SLOTS, "The ground reads its pictures from slots 0 to 23, and none of them is free. Give slot or replace_model, or remove a model from them first.")
        out.pop("place", None)
        out["next"] = f'Show it with project_patch: {{"op": "ground", "layer": "grass", "slot": {slot}, "size": 250}}. The layers are grass, woods, path and steep.'
        return out
    check("use" not in how, "how.use is for fonts, sounds and pictures of the ground.")
    check(not how.keys() & (map_tools.HOW - {"inside"}), "how.models, tile, x, z, group, height and large_world are for maps and tables.")
    return add_file(sdk, project, args, folder)


def add_sound(sdk, project, args, folder):
    """The same as project_sound with action add. Long sounds are music, unless how.use says otherwise."""
    item = {"file": args["file"], "name": re.sub(r"[^ -~]+|[_\s]+", " ", Path(args["file"]).stem).strip()[:40].strip() or "Sound", "kind": args.get("how", {}).get("use") or "effect", **{k: args[k] for k in ("sha256",) if k in args}, **{k: args["how"][k] for k in ("rights",) if k in args.get("how", {})}}
    try:
        said = pm.sound_module().change(sdk, folder.parent, project, {"action": "add", "sounds": [item]})
    except pm.sounds.TooLong:
        check("use" not in args.get("how", {}), "This sound is too long for that use.")
        said = pm.sound_module().change(sdk, folder.parent, project, {"action": "add", "sounds": [{**item, "kind": "music"}]})
    row = said["sounds"][0]
    return {"sound": row, "source_hash": hashlib.sha256(pm.read(folder / args["file"], pm.sounds.ORIGINAL_LIMIT)).hexdigest(),
            "next": f"It is sound {row['id']}, as {row['kind']}. Name it in a rule, or with project_sound action=cues. how.use sets effect, voice or music."}


def add_file(sdk, project, args, folder):
    """Convert the file outside of every lock, and bind the result in the private copy."""
    slot = args.get("slot", len(project.slots))
    name, fresh = args["file"], args.get("fresh", "slot" not in args)
    onto = None if fresh else project.root / project.slots[slot]
    before = args.get("before")
    how, same = origins.again(args.get("how", {}), before, name, *first_bytes(folder, name))
    data, archive, report = intake.convert(folder, name, onto, "--slot" if onto else "", **{k: v for k, v in how.items() if k != "rights"})
    check(args.get("sha256", report["sha256"]) == report["sha256"], f"{name} changed since its hash was taken.")
    check(args.get("source_hash", report["source_hash"]) == report["source_hash"], "One of the files changed. Preview again with dry_run.")
    # Movements do not rename the character, and a new version keeps the name of the old one.
    stem = args.get("keep_name") or (title(project.slots[slot]) if report["joined"] else
                                     re.sub(r"[^A-Za-z0-9_-]+", "_", Path(name).stem).strip("_-")[:80] or "Model")
    stem, renamed = own_name(project, stem) if fresh else (stem, [])
    relative = f"models/{stem}_{secrets.token_hex(8)}.glb"
    (project.root / "models").mkdir(exist_ok=True)
    pm.write_new(project.root / relative, data)
    archive, record, told, unknown = origins.keep(archive, data, name, how, report, folder, before, report["joined"])
    if onto and not report["joined"]:
        unknown += origins.lost(sdk, onto, project.root / relative)
    pm.write_new(project.root / (relative + ".source.zip"), archive)
    details = {"original": relative + ".source.zip", "cost": record["cost"], "rights": origins.short(record["sources"][-1]["rights"], 400)}
    if "slot" in args:
        meta = pm.game_module().replace_field(project.meta, pm.KEYS[slot], relative)
    else:
        meta = pm.game_module().set_field(project.meta, json.loads(project.meta), pm.KEYS[slot], relative)
    (project.root / "parallax.json").write_bytes(meta)
    out = {("added_slot" if fresh else "replaced_slot"): slot, "model": relative, "source_hash": report["source_hash"], "files": report["files"],
           "joined": report["joined"], **details, "opened": report["opened"], **({"origin": report["origin"]} if "origin" in report else {})}
    for key, more in (("changed", same + told), ("left_out", unknown)):
        if report[key] or more:
            out[key] = [*report[key][:24 - len(more)], *more]
    if renamed:
        out["changed"] = [*renamed, *out.get("changed", [])][:24]
    size, units = report["opened"].get("size_m"), report["opened"].get("size_units")
    tall = (size or units or [0, 0])[1]
    if tall and .01 <= tall <= 1000 and not report["joined"]:
        out["place"] = model_kit.placement(tall)
        out["next"] = ("Place it with an add operation: its slot and place.height, then a component with place.scale. " if "added_slot" in out else "Everything that shows this model shows the new one. ") + \
            ("place is the size it has in the file." if size else "The file names no unit. place takes one unit for a metre.")
    return out


def movements(folder, args):
    """The clips of any file for project_animation, as a GLB."""
    data, _, report = intake.convert(folder, args["file"], None, "--moves")
    check(args.get("sha256", report["sha256"]) == report["sha256"], f"{args['file']} changed since its hash was taken.")
    return data
