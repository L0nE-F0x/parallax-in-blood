"""Maps and tables of imports/ as placements: project_add_asset with a Tiled or LDtk map, or a CSV or JSON table.

A map gets a group of its own. Importing it again moves, adds and removes only what changed in the file, so placements
keep their IDs, and rules that name them go on working."""
import hashlib
import json
from pathlib import Path
import re
import tempfile

if __package__:
    from . import game_scene, intake, intake_level, project_mcp as pm
else:
    import game_scene
    import intake
    import intake_level
    import project_mcp as pm

check, key_of, number = pm.check, intake_level.key_of, intake_level.number
LIMIT = 64 << 20
HOW = {"models", "tile", "x", "z", "group", "height", "large_world", "inside"}


def read(folder, name, form, wanted, inside=None):
    """What the file holds. The reader runs in a process of its own and sees only the folder of the import."""
    with tempfile.TemporaryDirectory(prefix="px-level-") as home:
        Path(home, "job.json").write_text(json.dumps({"name": name, "form": form, "wanted": sorted(wanted), "inside": inside}))
        return intake.apart("intake_level.py", home, folder)


def label(text, most=24):
    """A name that a scene can hold."""
    text = re.sub(r"[^A-Za-z0-9 _-]+", " ", str(text))
    return re.sub(r"^[^A-Za-z0-9]+| +$", "", re.sub(r" {2,}", " ", text))[:most].rstrip()


def numbered(word, key, most=24):
    """The name with the end that keeps it apart from the others."""
    tail = label(key, 12) if len(label(key, 40)) <= 12 else hashlib.sha256(str(key).encode()).hexdigest()[:6]
    return f"{label(word, most - len(tail) - 1) or 'Thing'} {tail}".strip()


def standing(project, group):
    """What this file placed before, by name."""
    world, out = pm.world_module(), {p["name"]: p for p in project.scene.instances if p.get("group") == group and p.get("name")}
    if world.exists(project):
        place = world.squares(project)
        for key in place.index()[1]:
            for item in place.read(key)[0].items:
                if item.get("group") == group and item.get("name"):
                    out[item["name"]] = world.regions.world(item, key)
    return out


def component(props, keys, what):
    """(the fields of a component, the words that mean nothing) of the properties in the file."""
    columns, fields, other = {c.name: c for c in game_scene.tables().components if c.name != "id"}, {}, []
    for word, value in props.items():
        column = columns.get(word.strip().lower())
        if not column:
            other.append(word)
            continue
        if column.name == "link" and str(value) in keys:
            fields["link"] = ("key", str(value))
        elif column.kind == "bits":
            words = value if isinstance(value, list) else [w for w in re.split(r"[,;|\s]+", str(value).strip().lower()) if w]
            check(set(words) <= set(column.names), f"{what}: {word} takes {', '.join(column.names)}.")
            fields[column.name] = [n for n in column.names if n in words]
        elif column.kind == "enum":
            check(str(value).strip().lower() in column.names, f"{what}: {word} is {str(value)[:30]!r}. It takes {', '.join(column.names)}.")
            fields[column.name] = str(value).strip().lower()
        elif column.kind == "colour":
            fields[column.name] = "#" + str(value).strip().lstrip("#")[-6:].lower()     # Tiled writes the opacity before the colour.
        else:
            n = number(value, f"{what}: {word}")
            check(n == int(n), f"{what}: {word} takes whole numbers" + (f" of {column.unit}." if getattr(column, "unit", None) else "."))
            fields[column.name] = int(n)
    return fields, other


def add(sdk, project, args, folder, form):
    slot_of, title = pm.intake_module().slot_of, pm.intake_module().title
    how, name = args.get("how", {}), args["file"]
    check("slot" not in args and how.keys() <= HOW, f"A map or a table takes no slot, and of how only {', '.join(sorted(HOW))}.")
    raw = pm.read(folder / name, LIMIT)
    digest = hashlib.sha256(raw).hexdigest()
    check(args.get("sha256", digest) == digest and args.get("source_hash", digest) == digest, f"{name} changed since its hash was taken.")
    models = how.get("models", {})
    check(isinstance(models, dict) and len(models) <= 400 and all(isinstance(v, str) or type(v) is int for v in models.values()),
          'how.models takes an object such as {"tree": "Oak_Far_2", "wall": 3}, from the word in the file to a model or slot of the project.')
    slots = {}
    for n, path in reversed(list(enumerate(project.slots))):
        slots[key_of(title(path))] = n
        slots[key_of(f"{n}")] = n
    mapped = {key_of(word): (model if type(model) is int else slot_of(project, model)) for word, model in models.items()}
    for word, slot in mapped.items():
        check(0 <= slot < len(project.slots), f"There is no slot {slot}. This project has {len(project.slots)} models.")
    slots |= mapped
    said = read(folder, name, form, slots, how.get("inside"))
    group = label(how.get("group") or Path(name).stem, 39) if not how.get("group") else how["group"]
    pm.validate({"group": group}, pm.obj({"group": pm.LABELS["group"]}))
    before = standing(project, group)
    large = pm.world_module().exists(project) or how.get("large_world", False)
    tile, usual = how.get("tile", 1), how.get("height")
    heights = {}
    for p in project.scene.instances:
        heights.setdefault(p["slot"], p["height"])
    things, notes, unused = (rows if "rows" in said else tiles)(project, said, slots, group, how, tile, large)
    kinds = [{"kind": word, "count": n, **({"model": title(project.slots[slots[key_of(word)]]), "slot": slots[key_of(word)]} if key_of(word) in slots else {"model": None})} for word, n in said["kinds"]]
    lacking = [k for k in kinds if k["model"] is None and k["kind"] != "no model"]
    if not things:
        words = ", ".join(f"{k['kind']} ({k['count']})" for k in lacking[:12]) or "nothing that could stand in a game"
        have = ", ".join(dict.fromkeys(title(p) for p in project.slots)) if len(project.slots) <= 24 else f"{len(project.slots)} models"
        example = json.dumps({"models": {lacking[0]["kind"] if lacking else "tree": title(project.slots[0])}})
        raise ValueError(f"{name} has {words}, and no model of the project has such a name. Say which model shows what, for example how={example}. This project has {have}.")
    operations, late, moved, same, used = [], [], 0.0, 0, set()
    keys = {str(t["key"]) for t in things}
    ids, news = {}, 0
    names = {}
    for thing in things:
        names[thing["name"]] = names.get(thing["name"], 0) + 1
    for thing in things:
        if names[thing["name"]] > 1:
            thing["name"] = numbered(thing["name"], thing["key"])
    for thing in things:
        what = f"{thing['name'] or 'Row'}" + (f" (row {thing['row']})" if "row" in thing else "")
        fields, other = component(thing["props"], keys, what)
        for word in other:
            unused[word] = unused.get(word, 0) + 1
        old = thing.get("old") or before.get(thing["name"])
        acts = bool(fields) or bool(old and project.scene.game and old["id"] in project.scene.game.components)
        place = {k: thing[k] for k in ("x", "z", "yaw", "height", "slot") if thing.get(k) is not None}
        if "yaw" in place:
            place["yaw"] = round(place["yaw"], 1) % 360
        if "height" not in place and not old:
            place["height"] = usual or heights.get(thing["slot"], 1)
        if thing.get("y") and large and not acts:
            place["y"] = thing["y"]
        elif thing.get("y"):
            notes["y"] = notes.get("y", 0) + 1
        for k in ("x", "z", "yaw", "height"):
            if k in place and (acts or not large):
                exact = place[k]
                place[k] = int(exact // 1 + (exact % 1 >= .5)) if k != "height" else max(1, round(exact))
                if k == "yaw":
                    place[k] %= 360
                elif k != "height":
                    moved = max(moved, abs(exact - place[k]))
            elif k in place:
                place[k] = round(place[k], 2)
        if old:
            used.add(thing["name"])
            ids[str(thing["key"])] = old["id"]
            changed = {k: v for k, v in place.items() if old.get(k) != v}
            if changed:
                operations.append(({"op": "edit", "id": old["id"], **changed}, what))
            same += not changed
        else:
            check(not thing.get("must"), f"Row {thing.get('row')}: there is no placement {thing.get('must')} in this level.")
            check("x" in place and "z" in place, f"{what} needs x and z.")
            news += 1
            ids[str(thing["key"])] = -news
            operations.append(({"op": "add", "yaw": 0, **place, "group": thing.get("group") or group, **({"name": thing["name"]} if thing["name"] else {})}, what))
        if fields:
            late.append(({"op": "component", "id": ids[str(thing["key"])], **fields}, what))
    gone = [p for word, p in before.items() if word not in used and "rows" not in said]
    operations = [({"op": "remove", "id": p["id"]}, p["name"]) for p in gone] + operations
    out = finish(project, operations, late, ids, how)
    report = {"placed": {"added": news, "changed": sum(op["op"] == "edit" for op, _ in operations), "same": same, "removed": len(gone), "with_values": sum(bool(t["props"]) for t in things)},
              "group": group, "kinds": kinds[:40], **out, "source_hash": digest}
    if "rows" not in said:
        report["metres_per_tile"] = tile
        report["map_metres"] = [round(v * tile, 2) for v in said["size"]] if said.get("size") else None
    left = [f"{n} {what} are not in the game." for what, n in said["lost"].items()]
    if lacking:
        left.append(f"No model for {', '.join(k['kind'] + ' (' + str(k['count']) + ')' for k in lacking[:8])}{' and more' if len(lacking) > 8 else ''}. Name one in how.models, for example {json.dumps({lacking[0]['kind']: title(project.slots[0])})}.")
    if unused:
        left.append(f"Parallax has no field called {', '.join(list(unused)[:8])}. Values of the game are {', '.join(c.name for c in game_scene.tables().components if c.name != 'id')}.")
    if moved > .01:
        left.append(f"Places were rounded to whole metres, by up to {moved:.2f} m. " + ("What acts always stands on whole metres." if large else "A large world keeps them exact for scenery: how.large_world=true."))
    if notes.get("y"):
        left.append(f"{notes['y']} heights above the ground were left out. Only scenery of a large world has them.")
    if left:
        report["left_out"] = left
    report["next"] = "Look at it with project_preview or project_replay. Import the file again after a change: only what changed there changes here."
    return report


def tiles(project, said, slots, group, how, tile, large):
    """Things of a map in metres. The middle of the map goes to how.x and how.z. Down on the map is +z."""
    size = said.get("size")
    if not size:        # An endless map: the middle of what it holds.
        xs, ys = ([t[k] for t in said["things"]] or [0] for k in ("x", "y"))
        size = [min(xs) + max(xs), min(ys) + max(ys)]
    left, top = (v * tile / 2 for v in size)
    if not large and tile == int(tile):     # Let the middle of each tile fall on a whole metre.
        left, top = (tile / 2 + int(v - tile / 2) for v in (left, top))
    out = []
    words = {key_of(word): word for word, _ in said["kinds"]}
    for t in said["things"]:
        props = dict(t.get("props", {}))
        for word in ("model", "kind"):
            props.pop(word, None)
        lowered = {k.lower(): k for k in props}
        own = {k: number(props.pop(lowered[k]), k) for k in ("height", "yaw") if k in lowered}
        for word in ("rotation", "name"):
            props.pop(lowered.get(word), None)
        name = label(t.get("name", "")) or numbered(words[t["kind"]], t["key"])
        if re.search(r" -?\d+--?\d+$", t["key"]):       # A tile: its layer and place.
            layer, _, at = t["key"].rpartition(" ")
            at = re.sub("-(?=-)", "_", at).strip("-")
            name = f"{label(layer, 23 - len(at)) or 'Tiles'} {at}"
        out.append({"key": t["key"], "name": name, "slot": slots[t["kind"]], "x": how.get("x", 0) + t["x"] * tile - left, "z": how.get("z", 0) + t["y"] * tile - top,
                    "yaw": own.get("yaw", -t["turn"]), "height": own.get("height"), "props": props})
    return out, {}, {}


def rows(project, said, slots, group, how, tile, large):
    """Rows of a table in metres. A row with an id, or with the name of something that stands there, changes that."""
    out, by_name = [], {}
    flat = not any("z" in r for r in said["rows"])
    here = {p["id"]: p for p in project.scene.instances}
    for p in project.scene.instances:
        if p.get("name"):
            by_name.setdefault(p["name"].lower(), []).append(p)
    mine = standing(project, group)
    for r in said["rows"]:
        if r.get("id") in ("", None) and not r["kind"] and not r.get("name"):
            raise ValueError(f"Row {r['row']} names nothing. Give it a model with x and z for a new thing, or the id or name of a placement to change.")
        ident = r.get("id") if r.get("id") not in ("", None) else None
        old, name = None, label(r.get("name") or "")
        if ident is not None:
            ident = intake_level.whole(ident, f"id in row {r['row']}", 1, 2147483646)
            old = here.get(ident) or next((p for p in mine.values() if p["id"] == ident), None)
            check(old, f"Row {r['row']}: there is no placement {ident} in this level.")
        elif name and not mine.get(name):
            found = by_name.get(name.lower(), [])
            check(len(found) < 2 or r["kind"], f"Row {r['row']}: {len(found)} placements are called {name}. Give their id.")
            old = found[0] if len(found) == 1 else None
        if r["kind"] and r["kind"] not in slots:
            continue        # `lacking` says so.
        check(r["kind"] or old or mine.get(name), f"Row {r['row']}: there is no placement called {name}. Give a model and x and z for a new one.")
        at = {k: number(r[k], f"{k} in row {r['row']}") for k in ("x", "y", "z", "height", "yaw") if r.get(k) not in ("", None)}
        if flat and "y" in at:
            at["z"] = at.pop("y")
        shift = {"x": how.get("x", 0), "z": how.get("z", 0)}
        out.append({"row": r["row"], "key": ident or name or f"row {r['row']}", "name": name or numbered(r["word"], r["row"]) if not old else old.get("name", ""), "old": old,
                    "slot": slots.get(r["kind"]), **{k: v + shift.get(k, 0) for k, v in at.items()}, "group": label(r.get("group") or "", 39) or None, "props": r["props"]})
    return out, {}, {}


def finish(project, operations, late, ids, how):
    """Apply it as project_patch would."""
    schemas = {**pm.OPS, **game_scene.tables().operations()}
    for op, what in (*operations, *late):
        op.update({k: ids.get(v[1], 0) for k, v in op.items() if isinstance(v, tuple)})
        pm.nested(what, pm.validate, op, schemas[op["op"]])
    have = project.scene.game.components if project.scene.game else {}
    late = [(op, what) for op, what in late if op["id"] not in have or any(have[op["id"]].get(k) != v for k, v in op.items() if k not in ("op", "id"))]
    every = [op for op, _ in (*operations, *late)]
    check(every, "Nothing changed: everything in this file stands in the level already.")
    try:
        done = pm.world_module().apply(project, every, how.get("large_world", False))
    except ValueError as error:
        raise ValueError(str(error).replace("large_world=true", "how.large_world=true")) from None
    added = done.pop("added_ids", [])
    return {**({"added_ids": added[:200]} if added else {}), **done}
