"""Models, checks and play sessions for game projects.

bin/play is the referee. These functions stage private files, run it and turn its
output into short reports that name placements the way an author does.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import struct
import subprocess
import sys
import tempfile

if __package__:
    from . import game_scene, model_kit, project_mcp as pm
else:
    import game_scene
    import model_kit
    import project_mcp as pm

check = pm.check


def play(sdk, *args, timeout=60):
    """Run one bin/play command. Problems it cannot put in a report arrive on stderr."""
    game_scene.tables()
    try:
        result = subprocess.run([sdk / "bin" / ("play" + pm.EXT), *map(str, args)], cwd=sdk, timeout=timeout,
                                stdin=subprocess.DEVNULL, capture_output=True)
    except subprocess.TimeoutExpired:
        raise ValueError(f"bin/play {args[0]} did not finish within {timeout} seconds.") from None
    folders = [Path(a).parent for a in map(str, args) if Path(a).is_absolute()]
    check(result.returncode == 0, f"bin/play {args[0]} failed." + (pm.reason(result.stderr, sdk, *folders) or " It gave no reason."))
    try:
        report = json.loads(result.stdout)
    except ValueError:
        report = None
    check(isinstance(report, dict), f"bin/play {args[0]} did not return a report. {game_scene.REBUILD}")
    return report


def game_only(project):
    check(project.doc.get("play") == "game",
          "This needs a game project. Call project_make_game first, or create one with template=game.")


def placed(project, ident, scene=None):
    """Red Drone (12), or enemy (12) when nobody named it. `scene` is for a level after the first."""
    scene = scene or project.scene
    row = next((p for p in scene.instances if p["id"] == ident), None)
    if row is None:
        return f"placement ({ident})" if ident else "fall or time limit"
    part = scene.game.components.get(ident) if scene.game else None
    return f"{row.get('name') or (part or {}).get('role') or 'placement'} ({ident})"


def scene_files(project, folder):
    """The levels as bin/play reads them, in order. Most games have one."""
    paths = []
    for n, (_, _, scene) in enumerate(project.levels, 1):
        paths.append(folder / ("game.pxs" if n == 1 else f"level-{n}.pxs"))
        paths[-1].write_bytes(scene.encode(gameplay=True))
    return paths


def everything(project, folder):
    """Scenes, models and worlds for check and pack. Models from slot 24 on belong to the world, which has a list of its own."""
    return [*pm.world_module().folders(project), *scene_files(project, folder), *list(project.models())[:game_scene.SLOTS]]


def issues(sdk, project, folder):
    """What stops the game from working. Only this blocks a playtest or an export."""
    return findings(sdk, project, folder)["issues"]


def findings(sdk, project, folder):
    """The runtime's issues, and its warnings about what runs but hardly as meant. Each names its placement."""
    game_only(project)
    # The trusted SDK can reason about hooks without compiling or running a project.
    options = ["--with-code"] if own_code(project) else []
    report = play(sdk, "check", *everything(project, folder), *options)
    several = len(project.levels) > 1
    reports = report.get("levels") if several else [report]
    check(type(report.get("ok")) is bool and isinstance(reports, list) and len(reports) == len(project.levels)
          and all(isinstance(r.get(k), list) for r in (report, *reports) for k in ("issues", "warnings")),
          f"Unexpected check report. {game_scene.REBUILD}")

    def said(row, level, scene):
        ident = row.get("id")
        item = {**({"level": level} if several else {}), "code": row["code"],
                **({"id": ident, "placement": placed(project, ident, scene)} if ident else {}), "message": row["message"]}
        if "rule" in row:
            index = row["rule"]
            check(type(index) is int and 0 <= index < len(scene.game.rule_ids),
                  f"Unexpected rule in check report. {game_scene.REBUILD}")
            item.update(index=index, rule_id=scene.game.rule_ids[index])
        if row.get("verify_code") is True:
            item["verify_code"] = True
        return item

    def rows(kind):
        for n, (part, (_, _, scene)) in enumerate(zip(reports, project.levels), 1):
            yield from (said(i, n, scene) for i in part[kind])
        # With levels the outer lists are about their order. Those rows name the level themselves.
        if several:
            yield from (said(i, i["level"], project.levels[i["level"]-1][2]) for i in report[kind])
    return {k: list(rows(k))[:64] for k in ("issues", "warnings")}


def field(text, key):
    """Where a top-level manifest field stands: the end of the one before it, its value and its end."""
    decoder, space = json.JSONDecoder(), re.compile(r"\s*")
    before = text.index("{") + 1
    at = before
    while True:
        name, end = decoder.raw_decode(text, space.match(text, at).end())
        start = re.compile(r"\s*:\s*").match(text, end).end()
        _, end = decoder.raw_decode(text, start)
        if name == key:
            return before, start, end
        before, at = end, text.index(",", end) + 1


def replace_field(raw, key, value):
    """Swap one top-level manifest value and keep every other byte."""
    text = raw.decode("utf8")
    _, start, end = field(text, key)
    return (text[:start] + json.dumps(value, separators=(",", ":")) + text[end:]).encode("utf8")


def drop_field(raw, key):
    text = raw.decode("utf8")
    before, _, end = field(text, key)
    # The first field has no comma before it. Take the one behind it instead.
    end = end if text[before - 1] != "{" or "," not in text[end:] else text.index(",", end) + 1
    return (text[:before] + text[end:]).encode("utf8")


def set_field(raw, doc, key, value):
    if key in doc:
        return replace_field(raw, key, value)
    return raw.rstrip()[:-1].rstrip() + f",\n  {json.dumps(key)}: {json.dumps(value)}\n}}\n".encode("utf8")


NEXT = ("Place a model with an add operation: its slot and place.height, then a component with place.scale. "
        "This gives the size you authored.")


def bind(project, slot, name, data):
    """Write a new model file in the private stage and point a slot at it. Old files stay for revert."""
    slots = project.slots
    slot = len(slots) if slot is None else slot
    check(slot < project.most_models(), f"All {project.most_models()} slots are used. Give a slot to replace.")
    check(slot <= len(slots), f"The next free slot is {len(slots)}. Leave slot out to use it.")
    (project.root / "models").mkdir(exist_ok=True)
    stem = re.sub("[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "model"
    path = f"models/{stem}_{secrets.token_hex(8)}.glb"
    pm.write_new(project.root / path, data)
    project.meta = set_field(project.meta, json.loads(project.meta), pm.KEYS[slot], path)
    slots[slot:slot + 1] = [path]
    (project.root / "parallax.json").write_bytes(project.meta)
    return {"slot": slot, "model": path}


def soils(scene):
    """The pictures on the ground of a level, one row for each layer. Each shows the material of a model."""
    return scene.game.systems.get("ground", []) if scene.game else []


def check_soils(project, operations):
    """A layer of the ground needs a model with a picture of its colours."""
    if not any(op["op"] == "ground" for op in operations):
        return
    for row in soils(project.scene):
        slot, layer = row["slot"], row["layer"]
        check(slot < game_scene.SLOTS, f"Slot {slot} is only for scenery of the large world. Bring the picture in once more with project_add_asset asset=project_file "
              "how={\"use\": \"ground\"}, which finds a slot for it.")
        check(slot < len(project.slots), f"The {layer} of the ground uses slot {slot}, and this project has models in slots 0 to {len(project.slots) - 1}.")
        raw = pm.read(list(project.models())[slot], pm.MODEL_LIMIT)
        doc = json.loads(raw[20:20 + struct.unpack_from("<I", raw, 12)[0]])
        part = next((p for mesh in doc.get("meshes", ()) for p in mesh["primitives"]), {})
        surface = doc["materials"][part["material"]].get("pbrMetallicRoughness", {}) if "material" in part else {}
        check("baseColorTexture" in surface, f"The model in slot {slot}, {project.slots[slot]}, has no picture of its colours, so the {layer} of the "
              "ground cannot show it. Put a PNG, JPG or WebP, or a ZIP with colour, normal and roughness, into imports/ and bring it in with project_add_asset asset=project_file.")


def remove_model(root, stage, args):
    """Take an unused model out of a project. Slots have no gaps, so the last model moves into its place.

    That needs several files, and only one can change at a time. So this is a short row of ordinary changes, and after
    each of them every placement looks as it did before. A stop in between harms nothing. The whole row runs on a private
    copy first, so whatever refuses it does so before the project changes."""
    with pm.lock(root, not args.get("dry_run")):
        first = pm.Project(root).expect(args["revision"])
        trial = stage.parent / "trial"
        trial.mkdir()
        report = removal(first, trial / stage.name, args["slot"], None)
        if args.get("dry_run"):
            return {**report, "revision": first.revision, "dry_run": True}
        shutil.rmtree(trial)
        needed = 2 * report.pop("steps")
        folder = root / ".mcp-history"
        check(pm.storage(folder)["remaining"] >= needed, f".mcp-history needs room for {needed} files. Archive older pairs first.")
        undo = []
        report = removal(first, stage, args["slot"], undo)
    report.pop("steps")
    return {**report, "undo": undo, "next": "To undo, call project_revert with each snapshot in undo, in this order."}


def removal(first, stage, slot, undo):
    """The steps of remove_model on the private copy. With a list for undo each one is also saved."""
    world, last = pm.world_module(), len(first.slots) - 1
    check(slot <= last, f"Use an active model slot, 0 to {last}.")
    several, users = len(first.levels) > 1, []
    for n, (_, _, scene) in enumerate(first.levels, 1):
        where = f" in level {n}" if several else ""
        users += [placed(first, item["id"], scene) + where for item in scene.instances if item["slot"] == slot]
        users += [f"thing {i} of the large world{where}" for i in world.using(first.at(n), slot)]
        users += [f"the {r['layer']} of the ground{where}" for r in soils(scene) if r["slot"] == slot]
        users += [f"meadow {m['name']}{where}" for m in world.meadows(first.at(n), slot)]
    check(not users, f"{len(users)} placements still use slot {slot}: {', '.join(users[:6])}. "
                     "Remove them or give them another slot first.")
    check(last >= 2, "A project keeps at least two model slots. Replace this model with project_model instead.")
    check("browser" not in first.doc, "The browser settings of this project name models by slot. Remove models before you set them.")
    steps = Steps(first, stage, undo)
    if slot != last:
        steps.rebind(replace_field(first.meta, pm.KEYS[slot], first.slots[last]))
    steps.reslot(last, slot)
    steps.rebind(drop_field(pm.Project(stage).meta, pm.KEYS[last]))
    return {**steps.done().since(first), "removed": first.slots[slot], "steps": steps.count,
            **({"moved": {"model": first.slots[last], "from": last, "to": slot}} if slot != last else {})}


class Steps:
    """A row of changes on a private copy that keep every picture. With a list for undo each one is also saved."""
    def __init__(self, first, stage, undo):
        self.first, self.stage, self.undo, self.now, self.count = first, stage, undo, first, 0
        first.stage(stage)

    def step(self, level=1):
        """The copy has changed. Save the difference, unless an earlier attempt stopped behind this step."""
        self.now, after = self.now.open(level), pm.Project(self.stage).open(level)
        if (after.meta, after.raw) == (self.now.meta, self.now.raw) and not pm.world_module().changed(self.now, after):
            return
        self.count += 1
        if self.undo is not None:
            self.undo.insert(0, pm.commit(self.now, after, False))
            self.now = pm.Project(self.first.root)

    def rebind(self, meta):
        (self.stage / "parallax.json").write_bytes(meta)
        pm.world_module().measure(pm.Project(self.stage))
        self.step()

    def reslot(self, old, new):
        """Everything that shows model `old` shows model `new`, which is the same file by now."""
        world, plain = pm.world_module(), dict.fromkeys(pm.MATERIAL, -1)
        for level in range(1, len(self.first.levels) + 1):
            copy = pm.Project(self.stage).open(level)
            scene = copy.scene
            # From slot 24 on a model has no material in the scene. The index of its world may still hold a surface.
            look = plain if new == old else scene.materials[old] if old < len(scene.materials) else {**plain, **world.surface(copy, old)}
            moved, painted = [item for item in scene.instances if item["slot"] == old], [dict(m) for m in scene.materials]
            for item in moved:
                item["slot"] = new
            if new < len(painted):
                painted[new] = dict(look)
            if old < len(painted):
                painted[old] = plain
            under = [row for row in soils(scene) if row["slot"] == old]
            for row in under:
                row["slot"] = new
            if moved or under or painted != scene.materials:
                scene.materials = painted
                copy.path.write_bytes(scene.encode())
            world.reslot(pm.Project(self.stage).open(level), old, new, look)
            self.step(level)

    def done(self):
        return (pm.Project(self.stage) if self.undo is None else self.now).open(1)


STANDS = ("Slot {slot} is only for scenery of the large world: this model stands there in its standing pose and never acts, "
          "because components, lamps and rules reach slots 0 to 23. ")


def spare_slot(project):
    """A slot that can act and shows only scenery of the large world, for a new model that finds no other. Or None.
    What nobody has placed yet stays where it is: it may be the character of the call before this one."""
    if not game_scene.SLOTS <= len(project.slots) < project.most_models():
        return None
    used = {item["slot"] for _, _, scene in project.levels for item in (*scene.instances, *soils(scene))}
    world, levels = pm.world_module(), [project.at(n) for n in range(1, len(project.levels) + 1)]
    return next((k for k in reversed(range(game_scene.SLOTS)) if k not in used
                 and any(world.using(level, k) or world.meadows(level, k) for level in levels)), None)


def make_room(root, stage, args):
    """Free a slot that can act for a new character. The model there only shows in the large world and goes on
    behind the others. The same row of small steps as remove_model, and a trial run comes first."""
    if "slot" in args:
        return args, {}
    if "character" in args:
        described(args["character"])
    with pm.lock(root, not args.get("dry_run")):
        first = pm.Project(root).expect(args.get("revision"))
        slot, end = spare_slot(first), len(first.slots)
        if slot is None:
            return args, {}
        said = {"made_room": {"model": first.slots[slot], "from": slot, "to": end}}
        if args.get("dry_run"):
            return {**args, "slot": slot}, said

        def run(copy, undo):
            steps = Steps(first, copy, undo)
            steps.rebind(set_field(first.meta, first.doc, pm.KEYS[end], first.slots[slot]))
            steps.reslot(slot, end)
            return steps

        trial = stage.parent / "trial"
        trial.mkdir()
        needed = 2 * run(trial / stage.name, None).count + 2
        shutil.rmtree(trial)
        check(pm.storage(root / ".mcp-history")["remaining"] >= needed, f".mcp-history needs room for {needed} files. Archive older pairs first.")
        undo = []
        room = stage.parent / "room"
        room.mkdir()
        now = run(room / stage.name, undo).done()
    return {**args, "slot": slot, "revision": now.revision}, {**said, "undo": undo}


def add_models(project, specs):
    taken = [spec["slot"] for spec in specs if "slot" in spec]
    check(len(set(taken)) == len(taken), "Two models use the same slot.")
    report, faults = [], []
    for i, spec in enumerate(specs):
        try:
            data, info = pm.nested(f"models[{i}]", model_kit.package, spec["name"], spec["parts"])
        except ValueError as error:
            faults.append({"model": spec["name"], "why": str(error)})
            continue
        report.append({**pm.nested(f"models[{i}]", bind, project, spec.get("slot"), spec["name"], data), **info})
    # One model with a fault does not cost the work on the others.
    check(report, " ".join(f["why"] for f in faults))
    left = {"not_built": faults, "message": f"{len(report)} of {len(specs)} models are built. Correct {', '.join(f['model'] for f in faults)} "
                                            "and send only that again."} if faults else {}
    return {**left, "models": report, "next": NEXT}


def maker():
    """The character generator is a separate SDK module. Name it when this SDK does not have it."""
    try:
        if __package__:
            from . import character
        else:
            import character
    except ImportError:
        raise ValueError("Characters need tools/character.py. Install a current Parallax SDK.") from None
    return character


def described(spec):
    character = maker()
    known = character.SCHEMA["properties"]
    extra, missing = spec.keys() - known.keys(), set(character.SCHEMA["required"]) - spec.keys()
    check(not extra and not missing, "character: " + (f"Unknown: {pm.names(extra)}. " if extra else "")
          + (f"Missing: {pm.names(missing)}. " if missing else "") + f"Use {', '.join(known)}.")
    return pm.nested("character", lambda: character.check_character(**spec))


def add_character(project, args):
    """A dry run completes the description. It builds the character only to show it, because that takes longer."""
    spec = described(args["character"])
    if args.get("dry_run") and not args.get("include_image"):
        return {"character": spec}, None
    data, report = pm.nested("character", lambda: maker().make_character(**args["character"]))
    made = bind(project, args.get("slot"), spec["name"], data)
    return {**made, **{k: v for k, v in report.items() if k != "spec"}, "character": report["spec"],
            # A humanoid is 0.83 in the file. Twice that stands well beside the kit's one-metre objects,
            # and animals and slimes keep their size relative to it.
            "place": model_kit.placement(2 * report["height"]),
            "next": NEXT.replace("the size you authored", "a natural size beside other characters. Any other size works too")
                    if made["slot"] < game_scene.SLOTS else STANDS.format(slot=made["slot"]) + "Place it with an add operation and large_world=true. "
                    "To let it act, call this again with the slot of a model that you can give up."}, data


def bind_animation(sdk, project, args, moves=None):
    """Choose which clip plays in each state, for a character made elsewhere, or first add the clips of another file."""
    slot = args["slot"]
    paths = list(project.models())
    check(slot < len(paths), f"Use an active model slot, 0 to {len(paths) - 1}.")
    if {"pin", "retarget", "layer", "pose_tick"} & args.keys():
        return bake_motion(sdk, project, paths, args)
    given = {k: args[k] for k in ("clips", "stride", "yaw") if k in args}
    clips = {**given.pop("clips", {}), **dict.fromkeys(args.get("own_motion", []))}
    check(clips or given or moves, "Give clips, own_motion, stride, yaw or the file of new movements.")
    check(len(clips) == len(args.get("clips", {})) + len(args.get("own_motion", [])), "A state is in both clips and own_motion.")
    data, changed = pm.read(paths[slot], pm.MODEL_LIMIT), []
    if moves:
        data, changed = pm.adopter().adopt_moves(data, moves, Path(args["file"]).stem)
    if clips or given:
        data = maker().bind_clips(data, clips or None, **given)
    made = bind(project, slot, re.sub("_[0-9a-f]{16}$", "", paths[slot].stem), data)
    return {**made, "animation": inspect_model(sdk, project.root / made["model"]), **({"changed": changed} if changed else {}), **stands(slot)}


def stands(slot):
    return {"note": STANDS.format(slot=slot) + "Its clips are kept for later."} if slot >= game_scene.SLOTS else {}


def character_report(sdk, *arguments):
    """Use the bundled Blood importer for both playback metadata and rig operations."""
    tool = sdk / "bin" / ("character" + pm.EXT)
    check(tool.is_file(), "Model details need bin/character. Build it with make bin/character.")
    result = subprocess.run([tool, *arguments], cwd=sdk, timeout=60, stdin=subprocess.DEVNULL, capture_output=True)
    try:
        report = json.loads(result.stdout)
    except ValueError:
        report = {"ok": False, "reason": "bin/character gave no report."}
    check(report.pop("ok", False) and result.returncode == 0, f"This model cannot be used. {report.get('reason', '')}".strip())
    return report


def inspect_model(sdk, path):
    """What the importer made of a model: its size, clips and the clip of every state."""
    return character_report(sdk, "inspect", path)


def rig_source(paths, target, source):
    check(type(source) is int and 0 <= source < len(paths) and source != target,
          "Give source_slot as another active model slot in this project.")
    return paths[source]


def pose(sdk, path, options):
    check("tick" not in options or "clip" in options, "Give rig.clip with rig.tick. Omit both for the rest pose.")
    sample = [str(options["clip"]), str(options.get("tick", 0))] if "clip" in options else []
    report = character_report(sdk, "rig", path, *sample)
    # Return at most one world matrix and its inverse bind entries. The
    # full palette is also available from the local character rig command.
    palette = report.pop("palette")
    # Page authored tracks separately so a pose still draws the entire rig.
    # IDs are raw glTF channel IDs, not offsets in this filtered array.
    channels = report.pop("channels", [])
    offset = options.get("channel_offset", 0)
    check(offset == 0 or offset < len(channels),
          f"Transform channel count is {len(channels)}. Omit rig.channel_offset to start again.")
    report.update(channels=channels[offset:offset+64], channel_count=len(channels))
    if offset+64 < len(channels):
        report["next_channel_offset"] = offset+64
    focus = options.get("node")
    if focus is not None:
        check(any(n["id"] == focus for n in report["nodes"]), "Use rig.node from this model's active nodes.")
    for node in report["nodes"]:
        if node["id"] == focus:
            node["palette"] = [item for item in palette if item["node"] == focus]
        else:
            node.pop("matrix")
    parents = {n["id"]: n["parent"] for n in report["nodes"]}
    joints = {n["id"] for n in report["nodes"] if n["joint"]} or set(parents)
    roots = []
    for i in sorted(joints):
        parent = parents[i]
        while parent in parents and parent not in joints:
            parent = parents[parent]
        if parent is None:
            roots.append(i)
    report["root_ids"] = roots
    # Frame against the same rest pose for before/after and across a clip.
    # A large root motion may leave the diagnostic. Never expand the raster
    # or iterate over a segment of arbitrary length in response to an asset.
    rest = character_report(sdk, "rig", path) if sample else report
    points = [n["position"] for n in rest["nodes"]]
    check(points and all(math.isfinite(x) for p in points for x in p), "No finite rest pose to draw.")
    low, high = zip(*[(min(axis), max(axis)) for axis in zip(*points)])
    width = 1.25 * max(.001, *(b-a for a, b in zip(low, high)))
    centre = [(a+b)*.5 for a, b in zip(low, high)]
    report["diagram"] = {"views": "Front (+X right) and side (+Z right), Y up. Open squares indicate roots. Dotted lines connect them. "
                          "Red marks requested tips during a pin hold.",
                          "centre_m": centre, "view_width_m": width,
                          "outside_ids": [n["id"] for n in report["nodes"] if any(
                              abs(v-c) > width*.47 for v, c in zip(n["position"], centre))]}
    return report


def rig_picture(rig, contacts=()):
    """Orthographic diagnostic only. All world positions and the pose come from Blood."""
    points = {n["id"]: n["position"] for n in rig["nodes"]}
    check(points and all(math.isfinite(x) for point in points.values() for x in point), "No finite active rig to draw.")
    ends = {c["chain"][-1] for c in contacts if c["start"] <= rig["tick"] <= c["end"]}
    parents = {n["id"]: n["parent"] for n in rig["nodes"]}
    joints = {n["id"] for n in rig["nodes"] if n["joint"]} or points.keys()
    bounds = rig["diagram"]
    centre, scale = bounds["centre_m"], 640 / bounds["view_width_m"]
    visible = joints - set(bounds["outside_ids"])
    width, height = 1280, 640
    ink, bone, joint, red = (bytes.fromhex(c) for c in ("0c0c0d", "a9a9ad", "f5f5f3", "ff392b"))
    pixels = bytearray(ink * (width * height))
    for y in range(32, height-32):
        offset = (y * width + 639) * 3
        pixels[offset:offset+6] = bytes.fromhex("39393c") * 2

    def dot(x, y, radius, color):
        for dy in range(-radius, radius+1):
            reach = math.isqrt(radius**2 - dy**2)
            start = ((y+dy)*width+x-reach)*3
            count = 2*reach+1
            pixels[start:start+3*count] = color * count

    for axis, x0 in ((0, 320), (2, 960)):
        view = {i: (round(x0+(p[axis]-centre[axis])*scale), round(320-(p[1]-centre[1])*scale))
                for i, p in points.items() if i in visible}
        for i in visible:
            parent = parents[i]
            while parent in parents and parent not in joints:
                parent = parents[parent]
            if parent not in visible:
                continue
            (x, y), (u, v) = view[i], view[parent]
            steps = max(abs(u-x), abs(v-y), 1)
            root_link = parent in rig["root_ids"]
            for k in range(steps+1):
                if root_link and k % 16 >= 6:
                    continue
                dot(x+(u-x)*k//steps, y+(v-y)*k//steps, 1 if root_link else 3, bone)
        for i in sorted(visible):
            dot(*view[i], 10, ink)
            dot(*view[i], 7, joint)
        for i in visible.intersection(rig["root_ids"]):
            x, y = view[i]
            for dy in range(-9, 10):
                start = ((y+dy)*width+x-9)*3
                pixels[start:start+57] = joint * 19 if abs(dy) >= 6 else joint * 4 + ink * 11 + joint * 4
        for i in ends & visible:
            dot(*view[i], 15, ink)
            dot(*view[i], 12, joint)
            dot(*view[i], 10, red)
    return pm.review.pack(width//2, height//2, pm.review.halve(pixels, width, height))


def bake_motion(sdk, project, paths, args):
    """Blood validates the complete plan and writes only to a private unoccupied destination."""
    plans = args.keys() & {"pin", "retarget", "layer"}
    check(len(plans) == 1 and not args.keys() - plans - {"project", "revision", "slot", "pose_tick", "dry_run"},
          "Use exactly one pin, retarget or layer plan. Apply other animation edits separately.")
    mode = plans.pop()
    slot = args["slot"]
    plan = dict(args[mode])
    inputs = [paths[slot]]
    if mode == "retarget":
        inputs.insert(0, rig_source(paths, slot, plan.pop("source_slot", None)))
    raw = json.dumps(plan, separators=(",", ":"), allow_nan=False).encode()
    check(len(raw) <= 16384, "Keep the rig plan within 16 KiB.")
    with tempfile.TemporaryDirectory(dir=project.root.parent) as tmp:
        script, dest = Path(tmp) / "plan.json", Path(tmp) / "motion.glb"
        pm.write_new(script, raw)
        report = pm.nested(mode, character_report, sdk, mode, *inputs, script, dest)
        if mode == "layer":
            # The importer validates a temporary GLB even for a preview.
            report["dry_run"] = args.get("dry_run", False)
        data = pm.read(dest, 32 << 20)
        result = {mode: report, "animation": inspect_model(sdk, dest),
                  "motion_sha256": hashlib.sha256(data).hexdigest()}
        if "pose_tick" in args:
            clip = report["clip" if mode == "pin" else "target_clip"]
            result["rig"] = pose(sdk, dest, {"clip": clip, "tick": args["pose_tick"]})
    name = re.sub("_[0-9a-f]{16}$", "", paths[slot].stem)
    return {**bind(project, slot, name, data), **result, **stands(slot)}


def add_generated(sdk, project, args, data):
    """Bind what a generator made. The importer reads it first, so nothing broken enters a project."""
    try:
        try:
            data, changed = pm.adopter().adopt(data, args.get("name", ""))
        except ValueError as error:
            raise ValueError(f"This model cannot be used. {error}") from None
        made = bind(project, args.get("slot"), args.get("name", "generated"), data)
        info = inspect_model(sdk, project.root / made["model"])
    except ValueError as error:
        raise ValueError(f"{error} The generator's file does not fit. The job stays: cancel it, or let the person convert "
                         "the file with tools/prepare_glb.py.") from None
    still = {} if info.get("clips") else {"moves": "This model has no skeleton, so it stands or slides like a statue. For a "
                                                   "character that walks and acts use project_character. An animated GLB from "
                                                   "another program goes in with project_add_asset and project_animation."}
    return {**made, **info, **still, **({"changed": changed} if changed else {}), "bytes": len(data),
            "place": "Every generated model is 1 m tall. The height of a placement scales it."}


def show_generated(sdk, data, info, folder):
    """From the front and the back, like every other model."""
    size = [2 * info["radius"], 1, 0]
    return portrait(folder / "kit", sdk, data, size, (15, 195), (800, 450))[1]


def make_game(project):
    doc = project.doc
    check(doc.get("world") == "grid", "Only a grid project can become a game. Create one with template=game.")
    check(doc.get("play", "free") == "free", "This project is already a game.")
    game_scene.tables()
    (project.root / "parallax.json").write_bytes(set_field(project.meta, doc, "play", "game"))


def show(sdk, data, height, folder):
    return portrait(folder / "kit", sdk, data, [height, height, 0], (15, 195), (800, 450))[1]


def lettering(sdk, text, width):
    """A line of the engine's own font, white on dark: rows of RGB, 34 high. A long line loses its end."""
    face = (sdk / "graphics/ui_font.h").read_text(encoding="ascii").split("glyphs[4]", 1)[1]
    glyphs = [tuple(map(int, g.split(","))) for g in re.findall(r"\{([-\d,]+)\}", face)[:95]]
    atlas, wide, high, pen = (sdk / "shaders/ui_font.bin").read_bytes(), 2 * width, 68, 24
    line = bytearray(b"\x18" * (wide * high))
    for c in text:
        x, y, w, h, left, top, advance = glyphs[ord(c) - 32 if " " <= c <= "~" else 31]
        if pen + advance // 16 > wide - 24:
            break
        for row in range(h):
            source, at = (y + row) * 2048 + x, (50 + top + row) * wide + round(pen) + left
            line[at:at + w] = bytes(max(24, v) for v in atlas[source:source + w])
        pen += advance / 16
    return pm.review.halve(bytes(v for v in line for _ in range(3)), wide, high)


def display(library, sdk, models, args):
    """One model from both sides, or one labelled cell for each of several."""
    front = args.get("yaw", 15)
    if len(models) == 1:
        raw, info, _ = models[0]
        return portrait(library / "kit", sdk, raw, info["size_m"], (front, front + 180), (800, 450))[1]
    cells = [portrait(library / f"kit{i}", sdk, raw, info["size_m"], (front,), (400, 366))[0] + lettering(sdk, text, 400)
             for i, (raw, info, text) in enumerate(models)]
    return pm.review.sheet(cells, 400, 400, columns(len(cells)))


def columns(count):
    return count if count < 4 else 2 if count == 4 else 3 if count < 7 else 4


def portrait(root, sdk, raw, size, yaws, crop):
    """Render one model larger than life in a throwaway project. Returns its pixels and a PNG."""
    # Whole-metre heights round badly for small props. Magnify them instead.
    zoom = 12 / max(size)
    (root / "models").mkdir(parents=True)
    doc = {"schema": 1, "project": "kit", "engine_version": "0.1.0", "blood_toolchain": "0.0.26",
           "world": "grid", "look": "cinematic", "scene": "scene.pxs"}
    # A project always binds two slots.
    doc[pm.KEYS[0]] = doc[pm.KEYS[1]] = "models/0.glb"
    (root / "models/0.glb").write_bytes(raw)
    cell = zoom * math.hypot(size[0], size[2]) + 1
    lines = ["PARALLAX 4", " ".join(map(str, [0, 6, 0, len(yaws) + 1] + [-1] * 16))]
    for n, yaw in enumerate(yaws):
        # The camera looks from the front right at 36 degrees. Turn the row and the model to face it.
        across = (n - (len(yaws) - 1) / 2) * cell
        height = max(1, min(100, round(zoom * size[1])))
        lines.append(" ".join(map(str, [round(0.81 * across), round(-0.59 * across), height, (yaw + 36) % 360, 0, n + 1])))
    (root / "parallax.json").write_text(json.dumps(doc), encoding="ascii")
    (root / "scene.pxs").write_text("\n".join(lines) + "\n", encoding="ascii")
    # Without --shot the player frames everything it opened.
    capture = root.with_suffix(".png")
    pm.invoke(sdk, [sdk / "bin" / ("parallax" + pm.EXT), "--play-project", pm.Project(root).root,
                    "--capture", capture, "--size", "1280x720"], "The native player could not draw these models.")
    pixels = pm.review.centre(pm.review.rgb(pm.read(capture, 8 << 20), 1280, 720), 1280, 720, *crop)
    return pixels, pm.review.pack(*crop, pixels)


def preview_models(sdk, project, args, folder):
    """Look at parts before saving them, or read back the parts of a saved kit model."""
    if "rig" in args:
        slots, options = args.get("slots", []), args["rig"]
        check(len(slots) == 1 and "models" not in args and "yaw" not in args,
              "For rig inspection give one saved slot, without models or yaw.")
        paths, slot = list(project.models()), slots[0]
        check(slot < len(paths), f"Use an active model slot, 0 to {len(paths) - 1}.")
        report = pose(sdk, paths[slot], options)
        result = {"slot": slot, "rig": report}
        if "source_slot" in options:
            source = rig_source(paths, slot, options["source_slot"])
            result.update(source_slot=options["source_slot"], mapping=character_report(sdk, "map", source, paths[slot]))
        return result, rig_picture(report)
    check(("models" in args) != ("slots" in args), "Give either models to try or slots to look at.")
    built, report = [], []
    for i, spec in enumerate(args.get("models", [])):
        raw, info = pm.nested(f"models[{i}]", model_kit.package, spec["name"], spec["parts"])
        built.append((raw, info, f"{spec['name']}, {info['size_m'][1]:g} m tall"))
        report.append(info)
    paths = list(project.models())
    for slot in args.get("slots", []):
        check(slot < len(paths), f"Use an active model slot, 0 to {len(paths) - 1}.")
        raw = pm.read(paths[slot], pm.MODEL_LIMIT)
        source, info = model_kit.source(raw), None
        if source:
            try:
                raw, info = model_kit.package(source["name"], source["parts"])
                report.append({"slot": slot, **info, "parts": source["parts"]})
            except ValueError:
                pass  # The file only claims to be a kit model. Look at what it holds instead.
        if info is None:
            # Every imported model is one metre tall. Only its proportions are known here.
            info = inspect_model(sdk, paths[slot])
            report.append({"slot": slot, "model": project.slots[slot], **info})
            info = {"size_m": [2 * info["radius"], 1, 0]}
        built.append((raw, info, f"Slot {slot}: " + re.sub("_[0-9a-f]{16}$", "", paths[slot].stem)))
    return {"models": report, **({"image": f"One cell per model in this order, {columns(len(built))} to a row."}
                                 if len(built) > 1 else {})}, display(folder, sdk, built, args)


RATE, MAX_TICKS = 120, 72000


def told(found):
    return " ".join((f"Level {i['level']}: " if "level" in i else "") + i["message"] for i in found[:4])


def pack(sdk, project, folder):
    """Encode the game exactly as every player receives it. Also returns what check found."""
    found = issues(sdk, project, folder)
    out = folder / "game.bin"
    try:
        play(sdk, "pack", *everything(project, folder), "--out", out)
    except ValueError as error:
        check(not found, "This game cannot start yet. " + told(found)
              + " Call project_check for every issue.")
        raise error
    return out, found


def act(sdk, project, *args):
    """Replay and pilot run the project's own code when it has some."""
    code = pm.code_module()
    made = code.built(sdk, project)
    return play(sdk, *args) if made is None else code.run(sdk, project, made, args)


def pilot(sdk, project, payload, style, seed, ticks, plan):
    return act(sdk, project, "pilot", *pm.world_module().folders(project), payload, "--style", style, "--seed", seed, "--ticks", ticks, "--plan-out", plan)


def own_code(project):
    return bool(pm.code_module().state(project.root))


def seconds(ticks):
    return round(ticks / RATE, 1)


def middle(values):
    values = sorted(values)
    return values[len(values) // 2] if values else None


def try_out(sdk, project, args, folder):
    """Play with every style and seed. Returns the runs that differ, what check found, the games per style, and
    the styles that stopped early."""
    payload, found = pack(sdk, project, folder)
    styles = args.get("styles", ["expert", "careful", "reckless", "idle"])
    first, seeds = args.get("seed", 1), args.get("seeds", 2)
    limit, done = args.get("seconds", 180) * RATE, {}
    # Each run is one short process without graphics. Leave cores for the rest of the machine.
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        def play_all(jobs):
            done.update(zip(jobs, pool.map(
                lambda job: pilot(sdk, project, payload, *job, limit, folder / f"{job[0]}-{job[1]}.json"), jobs)))
        play_all([(style, first) for style in styles])
        # Where the scene is too much for the test player, another seed costs as long and says as little.
        short = [style for style in styles if stopped_early(done[style, first])]
        play_all([(style, seed) for style in styles if style not in short for seed in range(first + 1, first + seeds)])
    jobs = [(style, seed) for style in styles for seed in range(first, first + seeds) if (style, seed) in done]
    runs = [done[job] for job in jobs]
    kinds = [(style, controls(folder / f"{style}-{seed}.json"), run["status"], run["ticks"], run["score"])
             for (style, seed), run in zip(jobs, runs)]
    first = [i for i, kind in enumerate(kinds) if kinds.index(kind) == i]
    played = {style: sum(s == style for s, _ in jobs) for style in styles}
    return [jobs[i] for i in first], [runs[i] for i in first], found, played, short


def playtest(sdk, project, args, folder):
    """Let the built-in player try the game in several ways, then say where it goes wrong."""
    jobs, runs, found, played, short = try_out(sdk, project, args, folder)
    result = summary(project, jobs, runs, found, played)
    if short:
        # One sentence for the whole report, in place of what each run says about itself.
        result["warnings"] = [short_note(short, args.get("seeds", 2)), *(w for w in result["warnings"] if w["code"] != STOPPED)]
    return result


STOPPED = "stopped_early"


def short_note(styles, seeds):
    return {"code": STOPPED, "message":
            f"The scene takes so much computing that the test player stopped early ({', '.join(styles)})."
            + (f" The other {'seed was' if seeds == 2 else 'seeds were'} skipped there." if seeds > 1 else "")
            + " These runs do not show whether the game can be won. Fewer solids and fewer moving things make it faster."}


def stopped_early(run):
    """The code is a contract. The sentences beside it may change. With levels only the last one can stop a run."""
    run = run.get("levels", [run])[-1]
    return run.get("reason") == STOPPED or any(w["code"] == STOPPED for w in run.get("warnings", []))


def controls(plan):
    """Which run this was. The digest cannot tell, because it contains the seed."""
    try:
        return hashlib.sha256(plan.read_bytes()).digest()
    except FileNotFoundError:
        return None


def outcome(run):
    return run["status"] if run["status"] != "playing" else run.get("levels", [run])[-1].get("reason", "timeout")


def hit_rows(run):
    """Accept the original five fields even when a player cannot supply details."""
    rows = run.get("hurt", [])
    check(isinstance(rows, list) and len(rows) <= 64 and all(
        isinstance(row, dict) and type(row.get("died")) is bool and
        all(type(row.get(k)) is int and abs(row[k]) < 2**31 for k in ("id", "tick", "x", "z")) and min(row["id"], row["tick"]) >= 0
        for row in rows), f"Invalid hit list from bin/play. {game_scene.REBUILD}")
    return rows


def hit_name(project, row):
    if row["id"]:
        return placed(project, row["id"])
    cause = row.get("cause")
    if cause == "rule":
        return f"damage rule {row['rule']}" if type(row.get("rule")) is int and 0 <= row["rule"] < 64 else "damage rule"
    return {"fall": "fall", "ground": "harmful ground", "time_limit": "time limit"}.get(str(cause)) or placed(project, 0)


def hurts(project, rows):
    """Group what hurt the player by its cause, worst first."""
    causes = {}
    for style, row in rows:
        causes.setdefault(hit_name(project, row), []).append((style, row))
    out = [{"placement": name, "hits": len(hits), "deaths": sum(r["died"] for _, r in hits),
            "near": {k: round(middle([r[k] for _, r in hits]) / 10, 1) for k in "xz"},
            "first_seconds": seconds(min(r["tick"] for _, r in hits)),
            **({"styles": sorted({s for s, _ in hits})} if hits[0][0] else {})} for name, hits in causes.items()]
    return sorted(out, key=lambda c: (-c["deaths"], -c["hits"], c["placement"]))[:8]


def named(project, text):
    """The runtime's sentences hold bare IDs. Give each one its name, and leave distances alone."""
    known = {p["id"] for p in project.scene.instances}
    return re.sub(r"(?<![\d.])\d+(?!\d|\.\d| m\b)", lambda m: placed(project, int(m[0])) if int(m[0]) in known else m[0], text)


def metres(row, keys="xz"):
    return {k: round(row[k] / 10, 1) for k in keys}


def obstacles(project, runs):
    """Why runs ended early: what blocked the way, the hardest jump and the last hit of each lost run."""
    why, jump, last = {}, None, []
    for (style, seed), run in runs:
        for row in run.get("why", []):
            why.setdefault(row["id"], {"placement": placed(project, row["id"]) if row["id"] else "fall",
                                       "because": named(project, row["because"]), "runs": 0})["runs"] += 1
        leap = run.get("hardest_jump")
        if leap and (jump is None or jump["possible"] > leap["possible"]):
            jump = leap
        if run["status"] == "lost" and run.get("hurt"):
            hit = hit_rows(run)[-1]
            last.append({"placement": hit_name(project, hit), "style": style, "seed": seed,
                         "seconds": seconds(hit["tick"]), "at": metres(hit)})
    return {**({"blocked": sorted(why.values(), key=lambda w: -w["runs"])[:8]} if why else {}),
            **({"hardest_jump": {"from": placed(project, jump["from"]), "to": placed(project, jump["to"]),
                                 **{k + "_m": round(jump[k] / 10, 1) for k in ("across", "up", "covers")},
                                 "possible": jump["possible"]}} if jump else {}),
            **({"last_hits": last[:6]} if last else {})}


def summary(project, jobs, runs, found, played):
    """jobs and runs hold only runs that differ. played counts all of them per style."""
    by_style, trouble, left, stuck = {}, [], {}, set()
    for (style, seed), run in zip(jobs, runs):
        by_style.setdefault(style, []).append(run)
        trouble += [(style, row) for row in hit_rows(run)]
        stuck.update(run.get("unreachable", []))
        if style != "idle" and run["status"] != "won":
            for ident in run.get("left", []):
                left[ident] = left.get(ident, 0) + 1
    styles = {}
    for style, group in by_style.items():
        won = [r for r in group if r["status"] == "won"]
        ends = [outcome(r) for r in group]
        styles[style] = {"runs": played[style], "different": len(group), "win_rate": round(100 * len(won) / len(group)), "ends": {e: ends.count(e) for e in sorted(set(ends))},
                         "seconds": seconds(middle([r["ticks"] for r in won or group])),
                         "score": middle([r["score"] for r in group]),
                         "damage": round(sum(r["damage_taken"] for r in group) / len(group), 1)}
    names = [placed(project, i) for i in sorted(stuck)]
    skilled = [s for s in styles if s in ("expert", "careful")]
    winnable = any(styles[s]["win_rate"] for s in styles if s != "idle")
    advice = [i["message"] for i in found]
    if names:
        advice.append(f"This test player found no way to {', '.join(names[:6])}. That does not prove there is none. "
                      "See blocked for the reason and project_replay for the place.")
    ends = sorted({e for s in skilled for e in styles[s]["ends"]} - {STOPPED})
    if ends and not any(styles[s]["win_rate"] for s in skilled):
        advice.append(f"No skilled run won. They ended with {' and '.join(ends)}. "
                      "Start with the placements under trouble and left.")
    if winnable and styles.get("reckless", {}).get("win_rate") == 100 and not styles["reckless"]["damage"]:
        advice.append("Even reckless play wins unhurt. Add danger on the way if the game should have tension.")
    # Every report carries the same finding, because the runtime makes it from the game and not from one run.
    # The numbers in it count games. They are not IDs.
    warnings = {w["code"]: w["message"] for r in runs for w in r.get("warnings", [])}
    # One process knows one run. Only what every winning run left alone is unused.
    alone = [set(r.get("unused", [])) for r in runs if r["status"] == "won"]
    idle = [placed(project, i) for i in sorted(set.intersection(*alone))] if alone else []
    if idle:
        warnings["unused"] = (f"No winning pilot used {', '.join(idle[:6])}. "
                              "Test optional routes with a recorded plan before changing the layout.")
    return {"warnings": [{"code": code, "message": text} for code, text in warnings.items()],
            "winnable": winnable, "advice": advice, **obstacles(project, list(zip(jobs, runs))), "styles": styles,
            "trouble": hurts(project, trouble),
            "left": [{"placement": placed(project, i), "runs": n} for i, n in sorted(left.items(), key=lambda p: (-p[1], p[0]))[:8]],
            "unreachable": names, "unused": idle,
            "runs": [{"style": style, "seed": seed, "status": outcome(run), "seconds": seconds(run["ticks"]),
                      "score": run["score"], **({"stopped_at": metres(run["at"])} if "at" in run and run["status"] != "won" else {}),
                      "digest": run["digest"], **loss(run), **forgotten(run)} for (style, seed), run in zip(jobs, runs)]}


VIEW = {"desktop": (960, 540), "phone": (390, 844)}


def view(args):
    """The size of one replay picture."""
    if "size" not in args:
        return VIEW["phone" if args.get("viewport") == "phone" else "desktop"]
    check(args.get("viewport") != "phone", "viewport=phone has a size of its own. Omit size.")
    width, height = map(int, args["size"].split("x"))
    # A larger PNG of a wood is more than an agent's connection takes in one answer.
    # A compact browser window also needs room for a touch control row.
    # Native and paired captures keep their existing display minimum.
    w, h = (640, 360) if args.get("host") == "browser" else (800, 450)
    check(w <= width <= 2560 and h <= height <= 1440 and not width % 2 and not height % 2,
          f"size is WIDTHxHEIGHT, even numbers from {w}x{h} to 2560x1440.")
    return width, height


def as_planned(plan, run):
    """An export and the replay that preceded it use the same ending conditions."""
    return (("status" not in plan or run["status"] == plan["status"])
            and ("min_score" not in plan or run["score"] >= plan["min_score"]))


def stick_plan(sdk, path, controls, level):
    """Convert only the staged plan. Count holds, including any beyond where play ends."""
    converted = play(sdk, "stick", path)
    pm.validate(converted, pm.PLAN)
    before, after = controls.get("levels", [controls]), converted.get("levels", [converted])
    invalid = f"Unexpected stick plan from bin/play. {game_scene.REBUILD}"
    check(converted.keys() == controls.keys() and len(before) == len(after), invalid)
    first_changes, changed = [], 0
    for n, (source, target) in enumerate(zip(before, after), level):
        check(len(source["steps"]) == len(target["steps"]), invalid)
        tick = 1
        for index, (a, b) in enumerate(zip(source["steps"], target["steps"])):
            check(a["ticks"] == b["ticks"], invalid)
            if any(a.get(axis, 0) != b.get(axis, 0) for axis in ("x", "z")):
                changed += 1
                if not first_changes or first_changes[-1]["level"] != n:
                    first_changes.append({"level": n, "step": index, "tick": tick,
                                          "before": {"x": a.get("x", 0), "z": a.get("z", 0)},
                                          "after": {"x": b.get("x", 0), "z": b.get("z", 0)}})
            tick += a["ticks"]
    path.write_text(json.dumps(converted, separators=(",", ":")), encoding="ascii")
    return converted, {"changed_steps": changed, "first_changes": first_changes}


def weather_row(project, cue):
    pm.validate(cue, pm.WEATHER_TRANSITION)
    check(project.doc.get("play") == "game" and project.doc.get("world") == "grid" and
          len(project.levels) == 1 and not pm.world_module().in_game(project) and not own_code(project),
          "Use weather_transition on one data-driven grid without streaming.")
    return ",".join(str(cue[key]) for key in pm.WEATHER_FIELDS)


def check_weather(frame, cue):
    report = frame.get("weather_transition")
    tick = frame.get("tick")
    problem = "Missing or inconsistent weather transition. Rebuild both players and the browser module."
    check(isinstance(report, dict) and type(tick) is int and report.get("tick") == tick, problem)
    phase = "before" if tick < cue["start"] else "active" if tick < cue["start"] + cue["duration"] else "complete"
    check(report.get("status") == phase and type(report.get("rain")) is int and 0 <= report["rain"] <= 100
          and type(report.get("share")) is int and 0 <= report["share"] <= 1000, problem)
    if phase == "complete":
        check(report["share"] == 1000 and report["rain"] == cue["rain"], problem)


def validate_contacts(project, effects, contacts):
    if contacts:
        check(effects, "Use gpu_contacts with gpu_effects=true and backend=webgpu.")
        check(not pm.world_module().in_game(project), "Use gpu_contacts on flat grid games. Streamed worlds have no wall contacts.")


CLOSE_PARTS = ("body", "face", "hands", "feet")


def close_row(project, wanted):
    """The five numbers that both players take for a picture from close by: placement, part, turn, lift and centimetres."""
    ident, part = wanted["id"], wanted.get("part", "body")
    check(any(p["id"] == ident for _, _, scene in project.levels for p in scene.instances),
          f"close_up: placement {ident} is not in this game. project_inspect lists the IDs.")
    # Every level has an ID of its own like this one. So only a player knows how large what it shows is: figures/close.blood.
    return [ident, CLOSE_PARTS.index(part), wanted.get("turn", 25), wanted.get("lift", 8), wanted.get("distance_cm", 0)]


def validate_shadow_lamp(project, ident):
    """A stable, authored placement must own exactly the cone we can follow."""
    check(type(ident) is int and 1 <= ident <= 2147483646, "Give the ID of a placement with a cone lamp.")
    check(len(project.levels) == 1 and project.doc.get("world") == "grid" and not pm.world_module().in_game(project),
          "A shadow lamp needs one grid level. For replay select level and its plan.")
    check(not own_code(project), "Use shadow_lamp with data-driven play. Omit it for a code project.")
    game = project.scene.game
    light = game.lamps.get(ident)
    check(light and light["cone"] > 0, f"Placement {ident} needs a lamp with cone above 0. Check game.lamps.")
    item = game.components.get(ident, {})
    check("template" not in item.get("flags", []) and item.get("role") not in ("shot", "zone"),
          f"Choose a visible placement for shadow_lamp. Placement {ident} is a template, shot or zone.")


def check_shadow_lamp(row, ident):
    report = row.get("shadow_lamp")
    required = {"id", "status", "size", "depthBytes", "draws"}
    error = "Invalid shadow_lamp report. Rebuild the player and retry."
    check(isinstance(report, dict) and set(report) - {"reason"} == required
          and all(type(report[k]) is int for k in required - {"status"})
          and report["id"] == ident and report["size"] in (0, 512, 1024)
          and report["depthBytes"] == 4 * report["size"] ** 2
          and 0 <= report["draws"] <= 1000000, error)
    if report["status"] == "active":
        check("reason" not in report and report["size"] > 0, error)
    else:
        check(report["status"] in ("inactive", "unsupported") and report["draws"] == 0
              and isinstance(report.get("reason"), str) and 0 < len(report["reason"]) <= 240, error)


def replay(sdk, project, args, folder, *, sound_root=None):
    """Play one plan in bin/play, then draw chosen moments of it in the real players."""
    check(("plan" in args) != ("pilot" in args), "Give either a plan to replay or a pilot style to record.")
    hosts = {"native": ["native"], "browser": ["browser"], "both": ["native", "browser"]}[args.get("host", "native")]
    phone = args.get("viewport") == "phone"
    if phone:  # Only the browser player has a phone's shape and touch buttons.
        hosts = ["browser"]
    check("sun" not in args or "pick" in args, "To inspect a sun shadow supply pick=[x,y] on a browser picture.")
    if "pick" in args:
        check("browser" in hosts and args.get("include_image", "audio" not in args),
              "A pixel pick needs a browser picture. Use host=browser or both and include_image=true.")
        check(len(project.levels) == 1, "Pick one level. Supply level and its plan.")
        width, height = view(args)
        check(args["pick"][0] < width and args["pick"][1] < height,
              f"Use top-left pixel coordinates x=0..{width-1}, y=0..{height-1} in the individual browser frame.")
        points = args.get("moments", [])
        check(1 <= len(points) <= 4 and all(t in ("title", "end") or t.isdecimal() for t in points),
              "Pick one pixel at 1 to 4 moments. Use title, a tick or end.")
    size, quality = view(args), args.get("quality")
    if "size" in args or quality:
        check(args.get("include_image", "audio" not in args), "size and quality are for pictures. Use include_image=true.")
    if "size" in args:
        check(1 <= len(args.get("moments", [])) <= 4, "With size, name 1 to 4 moments. One moment alone comes in full size, several at half of it.")
    check(not quality or args.get("host", "native") == "native" and not phone, "quality is for the desktop player. Use host=native.")
    payload, _ = pack(sdk, project, folder)
    several = len(project.levels) > 1
    seed, path = args.get("seed", 1), folder / "plan.json"
    extra = {"host": "browser, the only one with a phone view"} if phone and args.get("host") != "browser" else {}
    if "native" in hosts and own_code(project) and not pm.code_module().DESKTOP:
        hosts, extra = ["browser"], {"host": "browser, because the desktop player does not run own code in this version"}
    if pm.world_module().in_game(project):
        able = [host for host in hosts if host in pm.world_module().GAMES]
        check(able, "The browser does not show a game inside a large world in this version. Use host=native.")
        if able != hosts:
            hosts, extra = able, {"host": f"{able[0]}, the only player that shows a game inside a large world in this version"}
    player = None
    images = args.get("include_image", "audio" not in args)
    if "weather_transition" in args:
        check(images, "Use include_image=true for weather_transition.")
        weather_row(project, args["weather_transition"])
    calm = args.get("reduced_motion", False)
    check(not calm or images, "Use include_image=true for reduced_motion.")
    if calm:
        extra["reduced_motion"] = True
    if "close_up" in args:
        check(images, "Use include_image=true for close_up.")
        close_row(project, args["close_up"])
    if "shadow_lamp" in args:
        check(images, "Use include_image=true for shadow_lamp.")
        validate_shadow_lamp(project, args["shadow_lamp"])
    if args.get("gpu_cull") or "visibility" in args:
        check("browser" in hosts and images, "Use host=browser or both and include_image=true for visibility.")
        check(not several and pm.world_module().in_game(project), "Choose one streamed level and its replay plan for scenery visibility.")
        check(not args.get("gpu_cull") or args.get("backend") == "webgpu", "Set backend=webgpu for gpu_cull or omit it.")
        if "visibility" in args:
            points = args.get("moments", [])
            check(1 <= len(points) <= 4 and all(t == "end" or t.isdecimal() for t in points),
                  'Visibility needs 1–4 game ticks or end, for example moments=["300"].')
    check("gpu_light" not in args or args.get("backend") == "webgpu" and images, "Use gpu_light with backend=webgpu and include_image=true, or omit it.")
    validate_contacts(project, args.get("gpu_effects"), args.get("gpu_contacts"))
    if "gpu_effects" in args:
        check("motion" in args and args.get("backend") == "webgpu",
              "Use gpu_effects with motion and backend=webgpu, or omit gpu_effects.")
    if "motion" in args:
        check("browser" in hosts and images, "Motion requires browser frames. Use host=browser or both with include_image=true.")
        check(not several, "Motion needs one level. Select a level and its plan.")
        end = args.get("moments", [])
        check(len(end) == 1 and end[0].isascii() and end[0].isdecimal(),
              'Motion needs one numeric ending tick, for example moments=["300"].')
        check(int(end[0]) >= 2 * args["motion"], "Allow two ticks per motion frame. Choose a later tick or request fewer frames.")
    if "backend" in args:
        check("browser" in hosts and images, "backend requires browser frames. Use host=browser or both with include_image=true.")
    if "native_player" in args:
        check(images and "native" in hosts, "native_player needs desktop pictures. Use host=native or both, viewport=desktop and include_image=true.")
    if images and "native" in hosts:
        player = replay_player(sdk, args.get("native_player"))
        extra["native_player"] = player
    if "pilot" in args:
        run = pilot(sdk, project, payload, args["pilot"], seed, args.get("seconds", 180) * RATE, path)
        plan = json.loads(pm.read(path, 8 << 20))
        extra |= {"pilot": args["pilot"], "ended": outcome(run),
                  **obstacles(project.at(run.get("level", 1)), [((args["pilot"], seed), run.get("levels", [run])[-1])])}
    else:
        plan = args["plan"]
        if several:
            check("levels" in plan and "steps" not in plan,
                  "A plan is for one level with steps. Use plan.levels for the whole game or select one level.")
            check(len(plan["levels"]) <= len(project.levels), f"Use at most {len(project.levels)} levels in this plan.")
        else:
            check("steps" in plan and "levels" not in plan, "One level needs plan.steps and no plan.levels.")
        for n, part in enumerate(plan.get("levels", [plan]), 1):
            check(sum(step["ticks"] for step in part["steps"]) <= MAX_TICKS, f"A plan holds up to {MAX_TICKS} ticks per level (level {n}).")
    # An expected ending belongs to this tool. The players only need the controls.
    controls = {k: plan[k] for k in ("steps", "levels") if k in plan}
    path.write_text(json.dumps(controls), encoding="ascii")
    if args.get("stick"):
        controls, extra["stick"] = stick_plan(sdk, path, controls, args.get("level", 1))
    worlds = pm.world_module().folders(project)
    truth = act(sdk, project, "replay", *worlds, payload, path, "--seed", seed)
    ticks, rows = truth["ticks"], truth.get("levels", [truth])
    if "motion" in args:
        check(int(args["moments"][0]) <= ticks, f"The run stops at tick {ticks}. Move the motion window earlier.")
    inspected = []
    pair = {} if "browser" in hosts and "compare" in args.get("inspect", {}) else None
    if "inspect" in args:
        if __package__:
            from . import observe
        else:
            import observe
        extra["inspect"] = observe.inspect_replay(sdk, project, args["inspect"], payload, path, seed, truth, pair=pair)
        inspected = extra["inspect"].get("moments") or [str(extra["inspect"]["from"])]
    moments = args.get("moments") or inspected or (["title", *(str(ticks * i // 4) for i in (1, 2, 3)), "end"] if not several else
                                      way_through(rows, len(project.levels), 12 // len(hosts)))
    # 060 and 60 are one moment.
    moments = list(dict.fromkeys(re.sub(r"\b0+(?=[0-9])", "", m) for m in moments))
    for m in moments:
        check(m in ("title", "end") or several == ("-" in m), f"Moment {m}: " + (
            "this game has several levels, so name the level and the tick, such as 2-600, or 1-card for the card after it."
            if several else "one level has plain ticks, such as 600."))
    fit = 12 // len(hosts)
    if moments[fit:]:
        extra["left_out"] = {"moments": moments[fit:], "why": f"One picture holds 12 frames, so host=both shows {fit} moments."}
        moments = moments[:fit]
    extra.update(seed=seed, status=truth["status"], ticks=ticks, seconds=seconds(ticks), score=truth["score"],
                 health=truth["health"], digest=truth["digest"])
    if several:
        # The caller did not select an individual level. Report where the
        # shared run ended, even when the editor is still in level one.
        extra.update(level=truth["level"], **loss(rows[-1]), **forgotten(rows[-1]))
        extra["levels"] = [{"level": n, "name": project.levels[n - 1][0], "status": row["status"], "seconds": seconds(row["ticks"]),
                            "ticks": row["ticks"], "score": row["score"], **remains(project.at(n), row, n)} for n, row in enumerate(rows, 1)]
    else:
        extra.update(remains(project, truth))
    if "status" in plan or "min_score" in plan:
        extra["as_planned"] = as_planned(plan, truth)
    if args.get("include_plan"):
        extra["plan"] = controls
    wav = None
    if "audio" in args:
        if __package__:
            from . import replay_audio
        else:
            import replay_audio
        extra["audio"], wav = replay_audio.preview(sdk, project, args["audio"], payload, path, seed, truth,
                                                   sound_root=sound_root)
    resume = extra.get("inspect", {}).get("checkpoint")
    verify = dict(checkpoint=resume, truth=truth) if resume is not None and "browser" in hosts else {}
    if pair is not None:
        verify = {"comparison": (extra["inspect"]["comparison"], pair)}
    if not images:
        if verify:
            browser_frames(sdk, project, payload, path, seed, [], size, folder, **verify)
        return extra, pm.ReplayMedia(wav) if wav is not None else None
    shots = []
    for host in hosts:
        draw = native_frames if host == "native" else browser_frames
        options = verify if host == "browser" else {"player": player, **({"quality": quality} if quality else {})}
        if "weather_transition" in args:
            options = {**options, "weather_transition": args["weather_transition"]}
        if calm:
            options = {**options, "calm": True}
        if "close_up" in args:
            options = {**options, "close_up": args["close_up"]}
        if host == "browser":
            options = {**options, **{key: args[key] for key in ("backend", "motion", "gpu_effects", "gpu_contacts", "gpu_cull", "gpu_light", "visibility", "pick", "sun", "shadow_lamp") if key in args}}
        elif "shadow_lamp" in args:
            options["shadow_lamp"] = args["shadow_lamp"]
        frames = draw(sdk, project, payload, path, seed, moments, size, folder, **options)
        shots.append([(host, frame, image) for frame, image in frames])
    numbered = [min(int(m.split("-")[-1]), rows[int(m.split("-")[0]) - 1]["ticks"] if several else ticks)
                for m in moments if m[-1].isdigit() and (not several or int(m.split("-")[0]) <= len(rows))]
    step = math.gcd(*numbered) if any(numbered) else 0
    traced = act(sdk, project, "replay", *worlds, payload, path, "--seed", seed, "--trace", step or MAX_TICKS)
    known = {(row.get("level"), at["tick"]): at["digest"] for row in traced.get("levels", [traced])
             for at in (*row["trace"], {"tick": row["ticks"], "digest": row["digest"]})}
    extra.update(judge(shots, known))
    # One row per moment when both hosts are shown, so that a pair sits side by side.
    order = [shot for pair in zip(*shots) for shot in pair]
    extra["frames"] = [{"host": host, **{k: frame[k] for k in ("at", "level", "tick", "status", "score", "digest", "renderer", "motion", "visibility", "pick", "shadow_lamp", "weather_transition", "story_light", "close_up") if k in frame}}
                       for host, frame, _ in order]
    if len(order) == 1:
        png = order[0][2]
        return extra, pm.ReplayMedia(wav, png) if wav is not None else png
    cells = [pm.review.halve(pm.review.rgb(image, *size), *size) for _, _, image in order]
    columns = min(len(cells), 2 if len(hosts) == 2 or len(cells) == 4 else 6 if phone else 3)
    extra["image"] = f"Contact sheet in the order of frames, {columns} to a row."
    png = pm.review.sheet(cells, size[0] // 2, size[1] // 2, columns)
    return extra, pm.ReplayMedia(wav, png) if wav is not None else png


def loss(run):
    reason = run.get("loss_reason")
    return {"loss_reason": reason} if run["status"] == "lost" and reason in ("damage", "time", "scripted") else {}


def forgotten(run):
    """How often a changed thing of a large world went back to how the world has it, for want of memory."""
    n = run.get("forgotten")
    return {"forgotten": n} if type(n) is int and n > 0 else {}


def impact(project, row, level):
    """Resolve an event in the exact scene that ran, including proposed edits."""
    ident, tick = row["id"], row["tick"]
    hit = {"tick": tick, "moment": f"{level}-{tick}" if level else str(tick), "id": ident,
           "at": metres(row, "xyz" if type(row.get("y")) is int and abs(row["y"]) < 2**31 else "xz"), "died": row["died"], "cue": "hit"}
    if "hit" in project.cues:
        hit["sound"] = project.cues["hit"]
    game = project.scene.game
    if ident:
        name = next((p.get("name") for p in project.scene.instances if p["id"] == ident), None)
        if name:
            hit["name"] = name
        if ident in game.components:
            hit["role"] = game.components[ident]["role"]
    if type(row.get("contact_id")) is int and 0 < row["contact_id"] < 2**31:
        hit["contact_id"] = row["contact_id"]
    if row.get("cause") in ("hazard", "enemy", "shot", "fall", "ground", "rule", "time_limit", "game"):
        hit["cause"] = row["cause"]
    index = row.get("rule")
    if hit.get("cause") == "rule" and type(index) is int and 0 <= index < len(game.rules):
        rule = game.rules[index]
        if rule["action"] == "damage":
            hit["rule"] = {"index": index, "event": rule["event"], "subject": rule["subject"], "count": rule["count"]}
    before, after, amount = (row.get(k) for k in ("health_before", "health_after", "damage"))
    if all(type(v) is int for v in (before, after, amount)) and 0 <= after <= before <= 99 and before - after == amount:
        hit.update(health_before=before, health_after=after, damage=amount)
    return hit


def remains(project, run, level=None):
    """Keep early hits and the final one. Count both report and summary omissions."""
    rows = hit_rows(run)
    selected = rows[:7] + rows[-1:] if len(rows) > 8 else rows
    more = run.get("hurt_more", 0)
    check(type(more) is int and more >= 0, f"Invalid omitted hit count from bin/play. {game_scene.REBUILD}")
    more += len(rows) - len(selected)
    return {"collected": run["collected"], "total": run["total"], "trouble": hurts(project, [(None, row) for row in rows]),
            "impacts": [impact(project, row, level) for row in selected], **({"impacts_more": more} if more else {}), **loss(run), **forgotten(run),
            "left": [placed(project, i) for i in run.get("left", [])[:8]], **heard(project, run)}


def heard(project, run):
    """The sound files that the rules played, with the names a person gave them."""
    rows = run.get("heard", [])
    names = {row["id"]: row["name"] for row in project.sounds}

    def told(row):
        n, what = row["sound"], row["what"]
        place = {"from": placed(project, row["object"])} if "object" in row else \
            metres(row) if "x" in row else {}
        # 0 and -1 are no sounds, but words of the rules.
        word = {"music": {0: "the soundtrack of the scene", -1: "silence"}, "stop": {0: "every loop"}}.get(what, {}).get(n)
        return {"at": seconds(row["tick"]), "what": what, "sound": word or (f"{n} {names[n]}" if n in names else f"{n}, not in the list, so silent"), **place}
    more = max(0, len(rows) - 16) + run.get("heard_more", 0)
    return {"heard": [told(row) for row in rows[:16]], **({"heard_more": more} if more else {})} if rows else {}


def way_through(rows, count, most):
    """The title, the middle of each level that was played, the first card and the end."""
    middles = [f"{n}-{row['ticks'] // 2}" for n, row in enumerate(rows, 1)]
    card = ["1-card"] if rows[0]["status"] == "won" and count > 1 else []
    spare = most - 2 - len(card)
    return ["title", *middles[:1], *card, *middles[1:spare], "end"]


def judge(shots, known):
    """Every host has to be in the exact state that bin/play has at that tick. A tick it does not know counts as wrong."""
    wrong = []
    for row in zip(*shots):
        ticks = {host: frame["tick"] for host, frame, _ in row}
        digests = {host: frame["digest"] for host, frame, _ in row}
        want = known.get((row[0][1].get("level"), min(ticks.values())))
        if len(set(ticks.values())) > 1 or set(digests.values()) != {want}:
            wrong.append({"at": row[0][1]["at"], "ticks": ticks,
                          "digests": {**digests, **({"bin/play": want} if want else {})}})
    return {"digests_match": not wrong, **({"mismatches": wrong, "warning":
            "The players disagree about the same plan. This is a fault in the SDK build, not in your scene. "
            "Rebuild bin/play, bin/parallax and play.wasm from one source, or report the plan and seed."} if wrong else {})}


def frame_rows(rows, moments):
    keys = {"tick": int, "status": str, "score": int, "digest": str}
    check(isinstance(rows, list) and all(isinstance(r, dict) for r in rows) and [str(r.get("at")) for r in rows] == moments
          and all(type(r.get(k)) is t for r in rows for k, t in keys.items())
          and all(re.fullmatch("[0-9a-f]{16}", r["digest"]) for r in rows), "The player returned unexpected frame data.")
    for row in rows:
        game_scene.check_story(row)
    return [{**r, "at": str(r["at"])} for r in rows]


def film(sdk, command, plan, moments, size, seed, folder, message, *, calm=False):
    """Ask a desktop player for frames, whether from the SDK or an exported folder."""
    out = folder / f"frames-{secrets.token_hex(4)}"
    out.mkdir()
    command = [*command, "--plan", plan, "--frames", ",".join(moments), "--out", out,
               "--size", f"{size[0]}x{size[1]}", "--seed", str(seed)]
    # The request decides, not the desktop of whoever runs the server.
    env = dict(pm.runtime_env(), PARALLAX_REDUCED_MOTION=str(int(calm)))
    result = subprocess.run(command, cwd=sdk, timeout=120, env=env, stdin=subprocess.DEVNULL, capture_output=True)
    check(result.returncode == 0, message + pm.reason(result.stderr, sdk, folder, *(Path(c).parent for c in command[2:3])))
    try:
        rows = json.loads(result.stdout)["frames"]
    except (ValueError, KeyError, TypeError):
        raise ValueError(message) from None
    rows = frame_rows(rows, moments)
    check(all(re.fullmatch(r"[a-z0-9-]{1,12}\.png", str(r.get("file"))) for r in rows), message)
    return [(row, pm.read(out / row["file"], 24 << 20)) for row in rows]


def opening(sdk, project, folder, size=(800, 450)):
    """The game as its player first sees it."""
    payload, _ = pack(sdk, project, folder)
    plan = folder / "opening.json"
    plan.write_text('{"steps": [{"ticks": 1}]}', encoding="ascii")
    return native_frames(sdk, project, payload, plan, 1, ["1"], size, folder)[0][1]


def above(sdk, project, folder):
    """The whole level in the game's own ground and light. A private copy gets a high camera, and no fog or words."""
    stage = folder / "above"
    project.stage(stage)
    copy = pm.Project(stage)
    # The player draws hearts, clock and score near the rim. The picture is taken taller, and that part cut off.
    game, width, height, tall = copy.scene.game, 800, 450, 600
    s = game.settings
    if s["bound_x"] and s["bound_z"]:
        half = [s["bound_x"] / 10, s["bound_z"] / 10]
    else:  # An open level reaches as far as its placements do.
        spots = [[p[k] for p in copy.scene.instances] for k in ("x", "z")]
        middle = [(min(v) + max(v)) // 2 for v in spots]
        half = [max(max(v) - m, m - min(v)) + 5 for v, m in zip(spots, middle)]
        s.update(bound_cx=middle[0], bound_cz=middle[1])
    # A little from the front, so that things show a side as well. The margin covers that slant.
    need = max(half[1] * 1.2, half[0] * height / width * 1.08) * tall / height
    limit = next(f.high for f in game_scene.tables().settings if f.name == "camera_height") / 10
    # A narrow lens keeps far and near things alike in size. Only a huge level needs a wider one.
    fov = min(60, max(30, math.ceil(2 * math.degrees(math.atan(need / limit)))))
    up = need / math.tan(math.radians(fov / 2))
    s.update(camera="fixed", camera_height=round(10 * min(up, limit)), camera_distance=round(2.5 * min(up, limit)), camera_yaw=0,
             camera_fov=fov, camera_lag=0, fog=0)
    # Without a goal and texts no message covers the level. The player still draws it.
    s.update(win=[], time_wins=False)
    game.texts = {}
    keep = [i for i, r in enumerate(game.rules) if r["action"] != "say" and r["event"] not in ("all_collected", "all_defeated")]
    game.rules = [game.rules[i] for i in keep]
    game.rule_ids = [game.rule_ids[i] for i in keep]
    copy.path.write_bytes(copy.scene.encode())
    pixels, rim = pm.review.rgb(opening(sdk, copy, folder, (width, tall)), width, tall), (tall - height) // 2
    return (pm.review.pack(width, height, pixels[rim * width * 3:(tall - rim) * width * 3]),
            ("The whole level" if up <= limit else "The middle of the level, which is too large for one picture,")
            + " from above, in the game's own ground and light. Fog, texts, hearts and score are left out. shot=play shows what the player sees.")


def measure(sdk, project, args):
    """Frame times of the running game. The player walks a square and acts, and nothing is shown."""
    size, quality = args.get("size", "1600x900"), args.get("quality", "high")
    run = subprocess.run([sdk / "bin" / ("parallax" + pm.EXT), "--game-report", project.root, "--size", size, "--quality", quality],
                         cwd=sdk, timeout=90, env=pm.runtime_env(), stdin=subprocess.DEVNULL, capture_output=True)
    try:
        data = json.loads(run.stdout)
        if run.returncode or not isinstance(data, dict):
            raise ValueError

        def milliseconds(value):
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError
            return float(value)

        def times(part):
            keys = ("median", "p95", "p99", "max") if "p99" in data[part] else ("median", "p95", "max")
            values = {k: milliseconds(data[part][k]) for k in keys}
            if sorted(values.values()) != list(values.values()):
                raise ValueError
            return values

        draw, rules = times("draw_ms"), times("rules_ms")
        load, frames = milliseconds(data["load_ms"]), data["frames"]
        if type(frames) is not int or frames <= 0:
            raise ValueError
        gpu = None if data["gpu_ms"] is None else times("gpu_ms")
        extra = {}
        if "ticks" in data or "status" in data:
            # game_report draws every frame, even after the last tick of the level.
            # The first 30 frames warm up the renderer. A frame with one tick still counts as play.
            ticks, status = data["ticks"], data["status"]
            planned = 2 * (frames + 30)
            if type(ticks) is not int or not 0 <= ticks <= planned or status not in ("playing", "won", "lost"):
                raise ValueError
            if status == "playing" and ticks != planned:
                raise ValueError
            idle = min(frames, (planned - ticks) // 2)
            extra.update(ticks=ticks, status=status, idle_frames=idle)
            if ticks < planned:
                extra["budget_note"] = (f"Play ended at tick {ticks} of {planned}. Timings and within_budget cover "
                                        f"all {frames} measured frames. {idle} of them had no gameplay ticks.")
        # Earlier players report just the two distributions.
        p95 = draw["p95"] + rules["p95"]
        if "combined_ms" in data:
            combined = times("combined_ms")
            p95 = combined["p95"]
            slow = data["hitches_over_16_67_ms"]
            models = {k: data["renderer"][k] for k in ("triangles", "calls")}
            if "full_triangles" in data["renderer"]:
                models["full_triangles"] = data["renderer"]["full_triangles"]
            if type(slow) is not int or not 0 <= slow <= frames:
                raise ValueError
            if any(type(n) is not int or not 0 <= n <= 0xffffffff for n in models.values()):
                raise ValueError
            if models.get("full_triangles", models["triangles"]) < models["triangles"]:
                raise ValueError
            extra.update(combined_ms=combined, hitches_over_16_67_ms=slow, last_frame_models=models)
    except (ValueError, KeyError, TypeError, OverflowError):
        raise ValueError("The desktop player could not measure this game. Check bin/parallax and offscreen OpenGL, and that "
                         "project_check finds no issue." + pm.reason(run.stderr, sdk, project.root)) from None
    budget = args.get("budget_ms", 1000 / 60)
    renderer = next((line[:220] for line in run.stderr.decode(errors="replace").splitlines() if line.startswith("GL ")), None)
    return {"frames": frames, "size": size, "quality": quality, "camera": {"shot": "play"}, "renderer": renderer,
            "measurement": "running_game_offscreen", "proposed": "operations" in args, "load_ms": load,
            "frame_ms": draw, "rules_ms": rules, "gpu_ms": gpu, "p95_budget_ms": budget,
            "within_budget": p95 <= budget, **extra}


def no_checkpoint(scene, seconds, several=False):
    """A warning for a long level without any place to return to. A short one, or an arena, needs none.

    seconds is how long won runs of the last playtest took. Without one, the way at walking speed has to do."""
    game, places = scene.game, {p["id"]: (p["x"], p["z"]) for p in scene.instances}
    roles = {}
    for ident, part in (game.components if game else {}).items():
        roles.setdefault(part["role"], []).append(places[ident])
    if "checkpoint" in roles or "player" not in roles:
        return None
    start = at = roles["player"][0]
    goals = roles.get("goal", [])
    todo, length = [p for role in ("pickup", "key", "switch", "ally") for p in roles.get(role, [])], 0
    if max((math.dist(start, p) for p in todo + goals), default=0) < 30:
        return None
    while todo or goals:  # From one to the next nearest, then to the goal
        if not todo:
            todo, goals = goals[:1], []
        near = min(todo, key=lambda p: math.dist(at, p))
        todo.remove(near)
        length, at = length + math.dist(at, near), near
    seconds = seconds or length / max(0.1, game.settings["speed"] / 10)
    if seconds < 60:
        return None
    return {"code": "no_checkpoint", "message":
            f"A run takes about {seconds / 60:.1f} minutes, and this level has no checkpoint. Give one or more placements along the "
            "way the role checkpoint: the game saves there, and the player returns there after a fall"
            + (". Without one, losing starts this level again." if several else
               ". With lives above 1 also after losing a life. Now lives is 1, so losing starts everything again."
               if game.settings["lives"] == 1 else " or a lost life.")}


def replay_player(sdk, requested=None):
    """Only an absent optional build allows automatic fallback. Never hide a failed replay."""
    if requested is None:
        return "blood" if sys.platform == "linux" and (sdk / "bin/player").is_file() else "c"
    check(requested in ("blood", "c"), "Choose native_player=blood or c.")
    return requested


def native_frames(sdk, project, payload, plan, seed, moments, size, folder, *, player=None, shadow_lamp=None, weather_transition=None, quality=None, calm=False, close_up=None):
    selected = replay_player(sdk, player)
    name = {"c": "parallax", "blood": "player"}[selected] + pm.EXT
    program = sdk / "bin" / name
    other = "c" if selected == "blood" else "blood"
    check(program.is_file() and os.access(program, os.X_OK),
          f"Missing or non-executable bin/{name}. Rebuild it or request native_player={other}.")
    message = (f"The {selected} desktop player could not replay this game. Check bin/{name} and offscreen OpenGL. "
               f"To compare, request native_player={other}.")
    command = [program, "--game-replay", project.root]
    if quality:
        command.extend(["--quality", quality])
    if close_up is not None:
        command.extend(["--close-up", ",".join(map(str, close_row(project, close_up)))])
    if shadow_lamp is not None:
        command.extend(["--shadow-lamp", str(shadow_lamp)])
    if weather_transition is not None:
        command.extend(["--weather-transition", weather_row(project, weather_transition)])
    result = film(sdk, command, plan, moments, size, seed, folder, message, calm=calm)
    if weather_transition is not None:
        for row, _ in result:
            check_weather(row, weather_transition)
    if shadow_lamp is not None:
        for row, _ in result:
            check_shadow_lamp(row, shadow_lamp)
    return result


def browser_checkpoint(checkpoint, truth, reply):
    """Bound the browser results. Surface mismatches separately from a failed launch."""
    reason = "The browser returned an invalid save comparison. Rebuild the player and retry."
    check(isinstance(reply, dict) and isinstance(reply.get("resume"), dict), reason)
    row = reply["resume"]
    hashes = ("initial", "before", "restored", "end", "after", "restart")
    limit = MAX_TICKS * truth.get("level_count", 1)
    check(all(isinstance(row.get(key), str) and re.fullmatch("[0-9a-f]{16}", row[key]) for key in hashes)
          and all(type(row.get(key)) is int for key in ("tick", "bytes", "ticks", "through"))
          and row["tick"] == checkpoint["tick"] and 40 < row["bytes"] <= 1 << 20
          and row["tick"] <= row["through"] <= limit and row["tick"] <= row["ticks"] <= limit
          and isinstance(row.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", row["sha256"]), reason)
    same = (row["before"] == row["restored"] and row["end"] == row["after"] == truth["digest"]
            and row["ticks"] == row["through"] == truth["ticks"])
    if "level" in checkpoint:
        check(row.get("level") == checkpoint["level"], reason)
        same = (same and row["before"] == checkpoint["digest"] and row["initial"] == checkpoint["initial"]
                and row.get("score") == row.get("after_score") == truth["score"]
                and row.get("last_level") == row.get("after_level") == truth["level"])
    checkpoint["browser"] = {
        **{key: row[key] for key in (*hashes, "bytes", "sha256", "ticks", "through")},
        "same_bytes": row["sha256"] == checkpoint["sha256"] and row["bytes"] == checkpoint["bytes"],
        "same_state": same, "same_restart": row["initial"] == row["restart"]}
    return reply.get("rows")


def check_pick(row, request, size, instances, sun=None):
    """Require the readback from this exact frame. Only project data can label hits."""
    p = row.get("pick")
    renderer = row.get("renderer")
    reason = "Pixel readback does not match this browser frame. Retry with the current player."
    base = {"x", "y", "width", "height", "tick", "backend", "supported", "hit", "target", "occluder"}
    expected = dict(x=request[0], y=request[1], width=size[0], height=size[1], tick=row["tick"])
    check(isinstance(p, dict) and isinstance(renderer, dict) and type(p.get("supported")) is bool
          and p.get("backend") in ("webgpu", "webgl2") and p["backend"] == renderer.get("backend")
          and all(type(p.get(k)) is int and p[k] == v for k, v in expected.items()), reason)
    if not p["supported"]:
        check(set(p) == base | {"reason"} and isinstance(p["reason"], str) and 0 < len(p["reason"]) <= 180
              and all(p[k] is None for k in ("hit", "target", "occluder")), reason)
        return

    # Older browser players only reported the nearest solid surface.
    if "panels" in p:
        base.add("panels")
        names = {"health", "goal", "inventory", "score_time", "combo", "aim", "arrow", "message", "hint",
                 "bag", "sound", "pause", "stick", "act", "dash", "jump", "enter", "menu", "card", "shop"}
        panels = p["panels"]
        check(type(panels) is list and len(panels) <= len(names), reason)
        for box in panels:
            check(isinstance(box, dict) and set(box) == {"id", "left", "top", "right", "bottom"}
                  and isinstance(box["id"], str) and box["id"] in names
                  and all(type(box[k]) is int for k in ("left", "top", "right", "bottom"))
                  and 0 <= box["left"] <= p["x"] < box["right"] <= p["width"]
                  and 0 <= box["top"] <= p["y"] < box["bottom"] <= p["height"], reason)
            names.remove(box["id"])

    def depth(value):
        return type(value) in (float, int) and 0 <= value <= 1

    if sun:
        base.add("shadow")
        part = p.get("shadow")
        check(isinstance(part, dict) and type(part.get("supported")) is bool, reason)
        if part["supported"]:
            check(set(part) == {"supported", "size", "texelMetres", "x", "y", "receiverDepth",
                                "visibility", "strength", "caster"}, reason)
            pixels = 2048 if sun == "high" else 1024
            check(type(part["size"]) is int and part["size"] == pixels
                  and all(type(part[k]) is int and 0 <= part[k] < pixels for k in ("x", "y"))
                  and type(part["texelMetres"]) in (float, int) and 0 < part["texelMetres"] < 1000000
                  and all(depth(part[k]) for k in ("receiverDepth", "visibility", "strength")), reason)
            caster = part["caster"]
            if caster is not None:
                check(isinstance(caster, dict) and set(caster) == {"kind", "id", "source", "depth"}
                      and caster["kind"] in ("object", "effect")
                      and all(type(caster[k]) is int and 0 <= caster[k] <= 2147483646 for k in ("id", "source"))
                      and (caster["id"] > 0) == (caster["kind"] == "object") and depth(caster["depth"]), reason)
        else:
            check(set(part) == {"supported", "reason"} and isinstance(part["reason"], str)
                  and 0 < len(part["reason"]) <= 180, reason)
    hit = p.get("hit")
    check(set(p) == base and isinstance(hit, dict) and set(hit) == {"kind", "id", "source", "depth"}
          and hit["kind"] in ("object", "ground", "grass", "scenery", "sky", "effect")
          and all(type(hit[k]) is int and 0 <= hit[k] <= 2147483646 for k in ("id", "source"))
          and depth(hit["depth"]), reason)
    if hit["kind"] in ("object", "scenery"):
        check(hit["id"] > 0 and (hit["kind"] != "scenery" or hit["id"] == hit["source"]), reason)
    else:
        check(hit["id"] == hit["source"] == 0, reason)
    target = request[2] if len(request) == 3 else 0
    obj = p["target"]
    if target:
        check(isinstance(obj, dict) and set(obj) == {"id", "status", "depth"}
              and type(obj["id"]) is int and obj["id"] == target
              and obj["status"] in ("visible", "occluded", "miss", "not-submitted"), reason)
        check((obj["status"] == "visible") == (hit["kind"] == "object" and hit["id"] == target), reason)
        if obj["status"] in ("visible", "occluded"):
            check(depth(obj["depth"]) and hit["depth"] <= obj["depth"] + 1e-6, reason)
            if obj["status"] == "visible":
                check(hit["depth"] == obj["depth"], reason)
        else:
            check(obj["depth"] is None, reason)
    else:
        check(obj is None, reason)
    if target and obj["status"] == "occluded":
        check(p["occluder"] == hit, reason)
    else:
        check(p["occluder"] is None, reason)
    names = {item["id"]: item.get("name") for item in instances}
    if sun and (caster := part.get("caster")) and caster["kind"] == "object":
        if name := names.get(caster["source"] or caster["id"]):
            caster["name"] = name
    if hit["kind"] == "object" and names.get(hit["source"] or hit["id"]):
        hit["name"] = names[hit["source"] or hit["id"]]
        if p["occluder"]:
            p["occluder"]["name"] = hit["name"]
    if target and names.get(target):
        obj["name"] = names[target]


def check_visibility(row, identifier, game=None):
    """Never attribute a late GPU readback or a different placement to this frame."""
    v = row.get("visibility")
    check(isinstance(v, dict) and v.get("tick") == row["tick"] and v.get("mode") in ("blood", "gpu", "none"),
          "Visibility does not match the rendered tick. Retry with a current player.")
    counts = ("candidates", "culled", "submitted", "triangles", "trianglesCulled")
    check(all(type(v.get(k)) is int and v[k] >= 0 for k in counts)
          and v["submitted"] + v["culled"] == v["candidates"],
          "Inconsistent visibility counts. Inspect the browser renderer.")
    for key in ("ids", "culledIds"):
        ids = v.get(key)
        check(isinstance(ids, list) and len(ids) <= 24 and all(type(n) is int and 0 < n < 2147483647 for n in ids),
              "Invalid visibility ID sample. Retry with a current player.")
    if "shadows" in v:
        atlas = v["shadows"]
        check(isinstance(atlas, dict) and atlas.get("mode") in ("gpu", "blood")
              and type(atlas.get("candidates")) is int and 0 <= atlas["candidates"] <= 65536
              and type(atlas.get("tick")) is int and atlas["tick"] >= 0
              and type(atlas.get("cached")) is bool and (atlas["cached"] or atlas["tick"] == row["tick"]),
              "Shadow atlas is inconsistent with its frame. Retry with the current renderer.")
        totals = []
        for name in ("near", "far"):
            tile = atlas.get(name)
            check(isinstance(tile, dict) and all(type(tile.get(k)) is int and tile[k] >= 0 for k in counts[1:])
                  and tile["submitted"] + tile["culled"] == atlas["candidates"],
                  f"Inconsistent {name} shadow counts. Inspect the streamed renderer.")
            totals.append(tile["triangles"] + tile["trianglesCulled"])
        check(totals[0] == totals[1], "The two shadow tiles disagree on the input geometry.")
    if identifier:
        target = v.get("target")
        check(isinstance(target, dict) and type(target.get("id")) is int and target.get("id") == identifier
              and target.get("status") in ("submitted", "culled", "outside-candidates", "unavailable"),
              "Visibility did not describe the requested placement. Retry with a current player.")
        if "removed" in target:
            detail = target["removed"]
            reason = "Streamed visibility does not match the game's removal rule. Retry with a current player."
            check(game and target["status"] == "outside-candidates" and target.get("instances") == []
                  and identifier not in v["ids"] + v["culledIds"]
                  and isinstance(detail, dict) and set(detail) == {"rule", "square"}, reason)
            index, square = detail["rule"], detail["square"]
            check((index is None or type(index) is int and 0 <= index < len(game.rules))
                  and isinstance(square, list) and len(square) == 2
                  and all(type(n) is int and -32 <= n <= 31 for n in square), reason)
            if index is not None:  # otherwise an earlier level that shares this world removed it
                rule = game.rules[index]
                check(rule["action"] == "remove_scenery" and rule["object"] == identifier
                      and rule["value"] == game_scene.scenery_value(square), reason)
                detail["rule_id"] = game.rule_ids[index]


def browser_frames(sdk, project, payload, plan, seed, moments, size, folder, *, checkpoint=None, comparison=None, truth=None, backend="webgl2", motion=None, gpu_effects=False, gpu_contacts=False, gpu_cull=False, gpu_light=True, visibility=None, pick=None, sun=None, shadow_lamp=None, weather_transition=None, calm=False, close_up=None):
    if __package__:
        from . import web_export, web_inspect
    else:
        import web_export
        import web_inspect
    built = folder / f"web-{secrets.token_hex(4)}"
    built.mkdir()
    web_export.build_game(sdk, project, payload, built / "index.html", "folder", {"seed": seed, **json.loads(plan.read_bytes())},
                          backend=backend, gpu_effects=gpu_effects, gpu_contacts=gpu_contacts, gpu_cull=gpu_cull, gpu_light=gpu_light, shadow_lamp=shadow_lamp,
                          weather_transition=weather_transition, close_up=close_up)
    options = {"backend": backend}
    if calm:
        options["calm"] = True
    if visibility is not None:
        options["visibility"] = visibility
    if pick is not None:
        options["pick"] = pick
        if sun:
            options["sun"] = sun
    if motion is not None:
        options["motion"] = motion
    if checkpoint is not None:
        options["resume_at"] = {"card_after": checkpoint["level"] - 1} if "level" in checkpoint else checkpoint["tick"]
    if comparison is not None:
        options["pair"] = comparison[1]
    rows, images = web_inspect.frames(sdk, built, moments, size, **options)
    if comparison is not None:
        if __package__:
            from . import observe
        else:
            import observe
        rows = observe.browser_pair(sdk, project, payload, plan, seed, *comparison, rows)
    if checkpoint is not None:
        rows = browser_checkpoint(checkpoint, truth, rows)
    rows = frame_rows(rows, moments)
    if weather_transition is not None:
        for row in rows:
            check_weather(row, weather_transition)
    if shadow_lamp is not None:
        for row in rows:
            check_shadow_lamp(row, shadow_lamp)
    if pick is not None:
        for row in rows:
            check_pick(row, pick, size, project.scene.instances, sun)
    if visibility is not None:
        for row in rows:
            check_visibility(row, visibility, project.scene.game)
    if motion is not None:
        report = rows[0].get("motion")
        end = int(moments[0])
        check(isinstance(report, dict) and report.get("frames") == motion and report.get("to") == rows[0]["tick"] == end
              and report.get("from") == end - 2 * motion and (report.get("width"), report.get("height")) == size,
              "Browser motion did not cover the requested window or size. Retry with a fresh player.")
    return list(zip(rows, images))


def proof(sdk, project, folder, replay=None):
    """An author's run or the strongest one we can record. The export must repeat it exactly."""
    if replay is not None:
        pm.validate(replay, pm.EXPORT_REPLAY)
        check("status" in replay or "min_score" in replay,
              "Give replay.status or min_score to check the ending, or omit replay for an automatic test.")
        check(project.doc.get("world") == "grid",
              "Export replay needs a grid game. Omit replay for an automatic test.")
        count = len(project.levels)
        if count == 1:
            check("steps" in replay and "levels" not in replay, "One level needs replay.steps only.")
        else:
            check("levels" in replay and "steps" not in replay and len(replay["levels"]) <= count,
                  f"Use replay.levels with up to {count} step lists and no top-level steps.")
        ticks = sum(s["ticks"] for level in replay.get("levels", [replay]) for s in level["steps"])
        check(0 < ticks <= MAX_TICKS, f"Export replay needs 1 to {MAX_TICKS} ticks in total.")
    payload, found = pack(sdk, project, folder)
    check(not found, "Fix these issues before exporting. " + told(found))
    if replay is not None:
        # Only controls go to the players. The export stays interactive and the plan stays private.
        plan = folder / "proof-author.json"
        plan.write_text(json.dumps({k: replay[k] for k in ("steps", "levels") if k in replay}), encoding="ascii")
        run = act(sdk, project, "replay", *pm.world_module().folders(project), payload, plan, "--seed", 1)
        gate = {k: replay[k] for k in ("status", "min_score") if k in replay}
        expected = ", ".join(f"{k}={v}" for k, v in gate.items())
        check(as_planned(gate, run),
              f"Export replay expected {expected}. At tick {run['ticks']} with seed 1, status={run['status']}, "
              f"score={run['score']}. Nothing was exported. Inspect these steps with project_replay and seed=1.")
        return payload, plan, {**run, "seed": 1, "gate": gate}
    best, wide = None, pm.world_module().in_game(project)
    # A skilled player can lose a hard but fair game on one seed.
    for style, seed in (("expert", 1), ("expert", 2), ("careful", 1), ("expert", 3), ("careful", 2)):
        plan = folder / f"proof-{style}-{seed}.json"
        run = {**pilot(sdk, project, payload, style, seed, 300 * RATE, plan), "seed": seed}
        whole = json.loads(pm.read(plan, 8 << 20))
        plan.write_text(json.dumps({k: whole[k] for k in ("steps", "levels") if k in whole}), encoding="ascii")
        if best is None or run["status"] == "won":
            best = plan, run
        if run["status"] == "won":
            break
    if wide and best[1]["status"] != "won":
        # Nobody has shown that this game can be won. The files must still play a walk exactly as here.
        plan = folder / "proof-walk.json"
        walking = {"steps": [{"ticks": 240, "z": -100}, {"ticks": 240, "x": 100}, {"ticks": 240, "x": -70, "z": 70}, {"ticks": 480, "x": -100}]}
        plan.write_text(json.dumps(walking if len(project.levels) == 1 else {"levels": [walking]}))
        return payload, plan, {**act(sdk, project, "replay", *pm.world_module().folders(project), payload, plan, "--seed", 1), "seed": 1, "walk": True}
    return payload, *best


def proved(run, files):
    report = {"files": files, "replayed": True, "status": run["status"], "seconds": seconds(run["ticks"]),
              "score": run["score"], "digest": run["digest"]}
    if "levels" in run:
        report["levels"] = len(run["levels"])
    if "gate" in run:
        report.update({k: run[k] for k in ("gate", "seed", "ticks", "health")})
    elif run.get("walk"):
        report["warning"] = (f"The files repeat a {seconds(run['ticks'])}-second walk. This does not verify a win. "
                             "Pass a seed-1 replay with status=won to project_export to check the ending.")
    elif run["status"] != "won":
        report["warning"] = "The files are intact, but no playtester run won this game in five tries."
    return report


def verify_ending(run, played, target, fields):
    """The exported player's reported outcome must agree even when its digest matches."""
    if "gate" in run:
        for field in fields:
            check(played.get(field) == run[field],
                  f"The {target} export disagrees on {field} at tick {run['ticks']} with seed 1. "
                  f"Expected {run[field]}, got {played.get(field)}. Nothing was exported. Rebuild the players together.")


def clean(name, data, words):
    """Fail if shipped bytes name a folder of this machine."""
    check(not any(str(w).encode() in data for w in words if len(str(w)) > 3),
          f"{name} contains a local path. Nothing was exported.")


def private(root, words):
    for path in sorted(root.rglob("*")):
        if path.is_file():
            clean(path.relative_to(root), path.read_bytes(), words)


def export_browser(sdk, project, built, output_format, folder, library, replay=None, *, backend='webgl2', gpu_effects=False, gpu_contacts=False, gpu_cull=False, gpu_light=True, shadow_lamp=None, weather_transition=None, model_mb=None):
    if __package__:
        from . import web_export
    else:
        import web_export
    check(not pm.world_module().in_game(project) or "browser" in pm.world_module().GAMES,
          "The browser does not show a game inside a large world in this version. Export it with target=native.")
    payload, plan, run = proof(sdk, project, folder, replay)
    options = {} if backend == "webgl2" and not gpu_effects else dict(backend=backend, gpu_effects=gpu_effects)
    if gpu_contacts:
        options["gpu_contacts"] = True
    if gpu_cull:
        options["gpu_cull"] = True
    if not gpu_light:
        options["gpu_light"] = False
    if shadow_lamp is not None:
        options["shadow_lamp"] = shadow_lamp
    if weather_transition is not None:
        options["weather_transition"] = weather_transition
    if model_mb is not None:
        options["model_mb"] = model_mb
    report = web_export.build_game(sdk, project, payload, built / "index.html", output_format, **options)
    if weather_transition is not None:
        report["weather_transition"] = weather_transition
    if shadow_lamp is not None:
        report["shadow_lamp"] = shadow_lamp
    return {**report, "requested_backend": backend, "gpu_effects": gpu_effects, "gpu_contacts": gpu_contacts, "gpu_cull": gpu_cull, "gpu_light": gpu_light and backend == "webgpu", **web_export.verify_game(sdk, project, built, payload, plan, run, (library, sdk, Path.home()))}


def weigh(sizes):
    """Models are most of what a player has to download. sizes holds (slot, file, bytes)."""
    rows = sorted(sizes, key=lambda s: -s[2])
    return {"model_bytes": sum(s[2] for s in rows),
            "largest_models": [{"slot": slot, "model": name, "bytes": size} for slot, name, size in rows[:5]]}


def asset_use(project, sizes, audio):
    """Trace the largest included assets to a few stable IDs, outside the player.
    audio holds (row, format, raw length, shipped length, unique storage key).
    A folder may reuse one file for several sound IDs. Inline URIs each count.
    """
    model_uses, sound_uses, linked = {}, {}, {}
    if "prefabs" in project.doc:
        try:
            sets = pm.prefab_module().registry(project)["sets"]
        except ValueError:
            sets = {}  # Optional editing metadata must not block play.
        for name, entry in sets.items():
            for row in (entry, *entry["members"]):
                for field in ("ids", "rules"):
                    for ident in row[field]:
                        linked.setdefault((row["file"], field, ident), []).append(
                            {"group": name, **({"key": row["key"]} if "key" in row else {})})
    for n, (file, raw, (_, _, scene)) in enumerate(zip(project.files(), project.raws, project.levels), 1):
        for item in scene.instances:
            who = dict(level=n, id=item["id"])
            if links := linked.get((file, "ids", item["id"])):
                who["links"] = links[:2]
            model_uses.setdefault(item["slot"], []).append(who)
        for ident, index, action in pm.sounds.references(raw):
            if action == "stop":
                continue
            who = dict(level=n, action=action)
            if action == "say":
                who["acting"] = index
            elif index is not None:
                ids = scene.game.rule_ids
                who["rule_id"] = ids[index] if ids else index + 1
                if links := linked.get((file, "rules", who["rule_id"])):
                    who["links"] = links[:2]
            sound_uses.setdefault(ident, []).append(who)
    for cue, ident in pm.sounds.listing(project.doc)[1].items():
        sound_uses.setdefault(ident, []).append({"cue": cue})
    shipped = {}
    details = []
    for row, mime, size, stored, key in audio:
        uses = sound_uses.get(row["id"], [])
        details.append(dict(id=row["id"], name=row["name"], format=mime, bytes=size, stored=stored,
                            references=len(uses), examples=uses[:3],
                            **({"shared_with": shipped[key][0]} if key in shipped else {})))
        shipped.setdefault(key, (row["id"], stored))
    models = []
    for slot, _, _ in sorted(sizes, key=lambda s: -s[2])[:5]:
        used = model_uses.get(slot, [])
        models.append(dict(slot=slot, placements=len(used), examples=used[:3]))
    return dict(model_uses=models, sound_bytes=sum(size for _, size in shipped.values()),
                sound_count=len(details), largest_sounds=sorted(details, key=lambda d: -d["stored"])[:5])


def export_native(sdk, project, built, folder, library, host="c", replay=None, *, shadow_lamp=None, weather_transition=None):
    check(not own_code(project) or pm.code_module().DESKTOP, "The desktop player does not run own code in this version. Export with target=browser.")
    payload, plan, run = proof(sdk, project, folder, replay)
    visual = {}
    if shadow_lamp is not None:
        validate_shadow_lamp(project, shadow_lamp)
        visual["shadow_lamp"] = shadow_lamp
    if weather_transition is not None:
        weather_row(project, weather_transition)
        visual["weather_transition"] = weather_transition
    if visual:
        binary = pm.export(sdk, project, built, host, **visual)
    else:
        binary = pm.export(sdk, project, built, host) if host == "blood" else pm.export(sdk, project, built)
    sizes = [(i, name, (built / "project" / name).stat().st_size) for i, name in enumerate(project.slots)]
    checked = verify_native(sdk, project, built, binary, payload, plan, run, folder, library, **visual)
    audio = []
    for row in pm.sounds.shipped(project.doc, project.raws)[0]:
        size = (built / "project" / row["file"]).stat().st_size
        audio.append((row, "audio/wav", size, size, row["file"]))
    return binary, {"size": sum(p.stat().st_size for p in built.rglob("*") if p.is_file()), **weigh(sizes),
                    "checked": checked, **visual, **asset_use(project, sizes, audio)}


def verify_native(sdk, project, built, binary, payload, plan, run, folder, library, *, shadow_lamp=None, weather_transition=None):
    """Repack and replay what was written, not what was meant to be written."""
    if __package__:
        from . import player
    else:
        import player
    count = len(player.inventory(built)["files"])
    player.verify(built)
    private(built, (library, sdk, Path.home()))
    again = folder / "shipped"
    again.mkdir()
    copy, _ = pack(sdk, pm.Project(built / "project"), again)
    check(copy.read_bytes() == payload.read_bytes(), "The exported scene or models differ from the project.")
    (end, _), = film(sdk, [built / "bin" / binary, "--game-replay"], plan, ["end"], (800, 450), run["seed"], folder,
                     "The exported player could not replay the game.")
    if weather_transition is not None:
        check_weather(end, weather_transition)
    if shadow_lamp is not None:
        check_shadow_lamp(end, shadow_lamp)
        check(end["shadow_lamp"]["status"] != "unsupported",
              "Desktop export could not draw the shadow lamp. Check the renderer or omit shadow_lamp.")
    # The tick is that of the last level. A run with several adds them up.
    check((end["tick"], end["digest"]) == (run.get("levels", [run])[-1]["ticks"], run["digest"]),
          "The exported player plays differently from this project. Rebuild bin/play and the selected desktop host from one source.")
    verify_ending(run, end, "native", ("status", "score"))
    return proved(run, count)
