"""Large worlds through the same tools as a small scene. project_patch and the others call this file.

A scene holds what acts, 128 things at most. Everything else can stand in the squares beside it, see WORLD.md.
Nobody has to choose that beforehand: each operation goes where it fits, and a full scene grows by itself.
"""
import hashlib
import json
import math
import re
import shutil

if __package__:
    from . import game_scene, project_mcp as pm, px_release as release, regions
else:
    import game_scene
    import project_mcp as pm
    import px_release as release
    import regions

check = pm.check
# The players that run a game inside its world (WORLD.md, "Games in a large world"). Without any, nothing of a game
# may move there: it would neither show what stands in squares nor stop the player at it.
GAMES = ("native", "browser")
ONLY = ("y", "pitch", "roll", "solid", "shadow", "hidden")
SNAPSHOT_LIMIT = 192 << 20
MOST = 2048  # New things in one call. A copy can name 128.
ACTS = "Things that act stand on whole metres within 1850 m, on the ground, and use a model of slots 0 to 23."


def squares(project, keep=()):
    """The squares beside the open level. `keep` names things that must stay in the scene when it grows."""
    out = regions.Regions(project.root, project.path.relative_to(project.root).as_posix())
    standing = out.standing
    out.standing = lambda: {i: v for i, v in standing().items() if i not in keep}
    return out


def folder(project):
    return project.path.with_suffix(".world")


def exists(project):
    return (folder(project) / regions.INDEX).is_file()


def copy(source, target):
    """A copied level gets a world of its own."""
    if (source.with_suffix(".world") / regions.INDEX).is_file():
        shutil.copytree(source.with_suffix(".world"), target.with_suffix(".world"))


def measure(project):
    """After a change of the models: the index holds their sizes."""
    for n in range(1, len(project.levels) + 1):
        level = project.at(n)
        if exists(level):
            squares(level).rebuild()


def stage(project, dest):
    """Give a private copy the squares too."""
    for _, path, _ in project.levels:
        source = path.with_suffix(".world")
        if not (source / regions.INDEX).is_file():
            continue
        target = dest / source.relative_to(project.root)
        target.mkdir(parents=True)
        for file in pm.directory(source).iterdir():
            pm.regular(file, regions.GROUND_LIMIT)
            shutil.copyfile(file, target / file.name, follow_symlinks=False)


# Operations.

def placed_far(op):
    """Does this need a square, because a scene keeps whole metres within 1,850 m and 24 models?"""
    if any(k in op for k in ONLY) or op.get("slot", 0) >= game_scene.SLOTS:
        return True
    return any(k in op and (op[k] != int(op[k]) or not pm.LOCATION[k]["minimum"] <= op[k] <= pm.LOCATION[k]["maximum"])
               for k in ("x", "z", "height", "yaw"))


def handles(op):
    """The placements that a gameplay operation names. Negative ones are things added in the same batch."""
    fields = {"component": ("id", "link"), "component_remove": ("id",), "rule": ("subject", "object"), "game": ("shot",),
              "lamp": ("id",), "lamp_remove": ("id",)}
    return [(k, op[k]) for k in fields.get(op["op"], ()) if type(op.get(k)) is int
            and not (k == "object" and op.get("action") == "remove_scenery")]


def rule_actions(game, operations):
    """Restore an omitted action just for routing a rule's object. Track ordered moves and deletions."""
    actions = [row["action"] for row in game.rules] if game else []
    for op in operations:
        kind = op["op"]
        if kind == "rules_clear":
            actions.clear()
        elif kind in ("rule", "rule_remove"):
            index = op["index"]
            if kind == "rule_remove":
                if index < len(actions):
                    actions.pop(index)
            elif index <= len(actions):
                if index == len(actions):
                    actions.append(None)
                actions[index] = op.get("action", actions[index])
                if "object" in op and actions[index] == "remove_scenery":
                    op = {**op, "action": actions[index]}
                if "to" in op:
                    actions.insert(op["to"], actions.pop(index))
        yield op


def scenery_refs(game):
    if not game:
        return {}
    return {key: (row["object"], tuple(game_scene.rule_view(row)["square"]))
            for key, row in zip(game.rule_ids, game.rules) if row["action"] == "remove_scenery"}


def check_scenery(project, previous, changed_squares=()):
    """Check only new, retargeted or affected references, once per affected square, after the whole batch."""
    targets = {}
    for key, (ident, square) in scenery_refs(project.scene.game).items():
        if previous.get(key) != (ident, square) or square in changed_squares:
            targets.setdefault(square, []).append((key, ident))
    if not targets:
        return
    check(exists(project), "remove_scenery needs a streamed world. Add scenery with large_world=true first.")
    world = squares(project)
    models, rows = world.index()
    for square, rules in targets.items():
        check(square in rows, f"Rule ID {rules[0][0]} needs square {list(square)}. Retarget or remove the rule in this batch.")
        region, raw = world.read(square)
        check(regions.row(square, region, raw, models) == rows[square],
              f"Square {list(square)} changed. Restore it or rebuild its index before choosing a target.")
        ids = {item["id"] for item in region.items}
        for key, ident in rules:
            check(ident in ids, f"Rule ID {key} needs streamed placement {ident} in square {list(square)}. "
                                "Use project_query to check its ID and square. Retarget or remove the rule in this batch.")


def copied(row, op):
    """The operation add for a copy of this thing. Only what differs from a plain thing is named."""
    plain = {"y": 0, "pitch": 0, "roll": 0, "solid": True, "shadow": True, "hidden": False}
    return {"op": "add", **{k: v for k, v in row.items() if k != "id" and (k not in plain or v != plain[k])},
            "x": round(row["x"] + op.get("dx", 0), 2), "z": round(row["z"] + op.get("dz", 0), 2)}


def incoming(project, operations):
    """Each new thing in order: the operation that adds it, and what it copies. What stands in squares or changes first is not known yet."""
    changes = set(touched(operations))
    rows = {p["id"]: p for p in project.scene.instances if p["id"] not in changes}
    for op in operations:
        if op["op"] == "add":
            yield op, 0
        elif op["op"] == "copy":
            yield from ((copied(rows[i], op) if i in rows else None, i) for i in op["ids"])


def may(project, large=False):
    """A game moves into a large world only when somebody says so, because it loses something there."""
    return project.doc.get("play", "free") != "game" or bool(GAMES) and (large or exists(project))


def offer(project):
    """What a game can do about its limits, for the end of a refusal."""
    if may(project) or not GAMES:
        return ""
    lost = "" if "browser" in GAMES else " and runs only in the desktop player"
    return f" Or let this game go on in a large world: send the call again with large_world=true. In this version the test player cannot play such a game{lost}."


def apply(project, operations, large=False):
    """Change the private copy. Returns the IDs of new things in the order of the operations, and what the world did."""
    operations = list(rule_actions(project.scene.game, operations))
    acting = {-n for op in operations for _, n in handles(op) if n < 0}
    named = {n for op in operations for _, n in handles(op) if n > 0}
    allowed = may(project, large)
    news = list(incoming(project, operations))
    check(len(news) <= MOST, f"One call adds up to {MOST} things. This would add {len(news)}.")
    # What acts, and what this batch changes before it is copied, is copied inside the scene.
    here = {p["id"] for p in project.scene.instances}
    act = here & (set((*project.scene.game.components, *project.scene.game.lamps) if project.scene.game else ()) | named | set(touched(operations)))
    stay = acting | {n for n, (_, source) in enumerate(news, 1) if source in act}
    streamed = {-op["object"] for op in operations if op.get("action") == "remove_scenery" and op.get("object", 0) < 0}
    check(not streamed & stay, "A streamed target cannot also be a scene actor. Use different placements.")
    check(not streamed or allowed, "To add a streamed target, set large_world=true.")
    far = list(streamed) + [n for n, (op, _) in enumerate(news, 1) if op and placed_far(op)] + [op["id"] for op in operations if op["op"] == "edit" and placed_far(op)]
    check(allowed or not far, "Decimals, y, pitch, roll, solid, shadow and hidden, places beyond 1850 m and models from slot 24 on need a "
                              "large world. Use whole metres within 1850 m and slots 0 to 23." + offer(project))
    try:
        return routed(project, operations, news, far, stay, named, allowed)
    except ValueError as error:
        if offer(project) and "The scene" in str(error) and "is the most" in str(error):
            raise ValueError(str(error) + offer(project)) from None
        raise


def routed(project, operations, news, far, stay, named, allowed):
    """Send each operation to the scene or to the squares."""
    previous = scenery_refs(project.scene.game)
    here = {p["id"] for p in project.scene.instances}
    acting = {-n for op in operations for _, n in handles(op) if n < 0}
    check(not stay & {n for n, (op, _) in enumerate(news, 1) if op and placed_far(op)}, ACTS)
    gone = {op["id"] for op in operations if op["op"] == "remove"} & here
    room = pm.PLACEMENTS - len(here) + len(gone)
    grown, moved = None, set()
    if allowed and len(stay if exists(project) else news) > room:
        # What this batch names stays where it is.
        world = squares(project, named | {op["id"] for op in operations if "id" in op} | {i for op in operations for i in op.get("ids", ())})
        try:
            grown = world.grow()
        except ValueError:
            pass  # Everything acts. New scenery still finds its place in the squares.
        project.reload()
        moved = here - {p["id"] for p in project.scene.instances}
        here -= moved
    far_away = allowed and (exists(project) or len(news) > room or bool(far))
    # order says for each new thing whether it went to a square or into the scene, and as which one there.
    inside, outside, order, placed = [], [], [], 0
    report = {"added": 0, "changed": 0, "removed": 0, "squares": set()}

    def flush():
        if outside:
            said = squares(project).apply(outside)
            report["squares"] |= {tuple(s) for s in said["squares"]}
            order[:] = [said["added"].pop(0) if i == "square" else i for i in order]
            for op in outside:
                report[{"add": "added", "edit": "changed", "remove": "removed"}[op["op"]]] += 1
            outside.clear()

    def add(op):
        nonlocal placed
        if far_away and len(order) + 1 not in stay:
            outside.append(op)
            order.append("square")
        else:
            check(not placed_far(op), ACTS)
            inside.append(op)
            placed += 1
            order.append(("scene", placed))

    for op in operations:
        kind = op["op"]
        if kind == "add":
            add(op)
        elif kind == "copy" and (far_away or not set(op["ids"]) <= here):
            if not set(op["ids"]) <= here:
                check(exists_or(project, outside), f"Unknown placement ID {next(i for i in op['ids'] if i not in here)}.")
                flush()
            rows = things(project, op["ids"])
            # Links inside the group need one operation for all that stays together in the scene.
            group = [i for n, i in enumerate(op["ids"], len(order) + 1) if i in here and n in stay]
            if group:
                inside.append({**op, "ids": group})
            first, placed = placed, placed + len(group)
            for ident in op["ids"]:
                if ident in group:
                    order.append(("scene", first + group.index(ident) + 1))
                else:
                    add(copied(rows[ident], op))
        elif kind == "copy":
            inside.append(op)
            order += [("scene", placed + n) for n in range(1, len(op["ids"]) + 1)]
            placed += len(op["ids"])
        elif kind in ("edit", "remove") and op["id"] not in here and exists_or(project, outside):
            outside.append(op)
        elif kind == "edit" and placed_far(op) and op["id"] in here:
            raise ValueError(f"Thing {op['id']} is in the scene, where things stand on whole metres within 1850 m, on the ground, with a model "
                             "of slots 0 to 23. Remove it and add it again to place it freely in the world.")
        elif kind == "transform" and not set(op["ids"]) <= here and exists_or(project, outside):
            flush()
            first, second = turned(project, op, here)
            inside += first
            outside += second
        else:
            if op.get("action") == "remove_scenery" and op.get("object", 0) < 0:
                check(-op["object"] <= len(order), "Add the streamed target before naming it in a rule.")
            inside.append(op)
    flush()
    remap = {n: i[1] for n, i in enumerate(order, 1) if type(i) is tuple}
    if inside:
        inside = [{**op, **{k: -remap.get(-n, -n) for k, n in handles(op) if n < 0}} for op in inside]
        world = exists(project)
        for i, op in enumerate(inside):
            if op.get("action") == "remove_scenery" and op.get("object", 0) < 0:
                target = order[-op["object"] - 1]
                check(type(target) is int, "This target stands in the scene. Choose a streamed placement.")
                inside[i] = {**op, "object": target}
            for _, n in handles(op):
                check(n <= 0 or n in here or not world or n not in standing_outside(project, n),
                      f"Thing {n} stands in the world and cannot act there. Add it to the scene again with its component in the same batch, "
                      "and remove this one.")
        added = project.scene.apply(inside, len(project.slots))
        project.path.write_bytes(project.scene.encode())
        order = [added[i[1] - 1] if type(i) is tuple else i for i in order]
        if any(op["op"] == "material" for op in inside) and exists(project):
            squares(project).rebuild()
    check_scenery(project, previous, report["squares"])
    extra = {"added_ids": order}
    if report["squares"] or grown:
        extra["world"] = {k: v for k, v in {**report, "squares": sorted(map(list, report["squares"]))[:16]}.items() if v}
        if grown:
            extra.update(message=grown["message"] + " They keep their IDs, and every tool finds them as before.", moved=moved)
    return extra


def exists_or(project, outside):
    return exists(project) or bool(outside)


def standing_outside(project, ident):
    world = squares(project)
    try:
        return world.where([ident], world.index()[1])
    except ValueError:
        return {}


def things(project, ids):
    """These things in metres and degrees, wherever they stand."""
    out = {p["id"]: p for p in project.scene.instances if p["id"] in ids}
    rest = set(ids) - out.keys()
    if rest:
        world = squares(project)
        homes = world.where(rest, world.index()[1])
        for key in set(homes.values()):
            for item in world.read(key)[0].items:
                if item["id"] in rest:
                    out[item["id"]] = regions.world(item, key)
    return out


def touched(operations):
    """What the operations moved, for the picture."""
    return [i for op in operations if op["op"] in ("edit", "transform") for i in op.get("ids", [op.get("id")])]


def turned(project, op, here):
    """The operation transform for a group that stands at least partly in squares, as single edits."""
    rows = things(project, op["ids"])
    pivot, turns = rows[op["ids"][0]], op.get("turns", 0) % 4
    inside, outside = [], []
    for ident in op["ids"]:
        p = rows[ident]
        u, v = p["x"] - pivot["x"], p["z"] - pivot["z"]
        for _ in range(turns):
            u, v = v, -u
        edit = {"op": "edit", "id": ident, "x": round(pivot["x"] + u + op.get("dx", 0), 2), "z": round(pivot["z"] + v + op.get("dz", 0), 2),
                "yaw": round((p["yaw"] + 90 * turns) % 360, 1)}
        if ident in here:
            check(not placed_far(edit), f"Transform would put thing {ident} of the scene off whole metres or beyond 1850 m. Turn the group around a "
                                        "thing on whole metres.")
            inside.append({**edit, **{k: int(edit[k]) for k in ("x", "z", "yaw")}})
        else:
            outside.append(edit)
    return inside, outside


# Saving and undo.

def changed(original, candidate):
    """Files of all worlds that differ, as {path in the project: is it a square?}."""
    out = {}
    for _, path, _ in candidate.levels:
        name = path.with_suffix(".world").relative_to(candidate.root)
        files = {f.name for root in (original.root, candidate.root) if (root / name).is_dir() for f in (root / name).iterdir()}
        for file in files:
            a, b = original.root / name / file, candidate.root / name / file
            if not (a.is_file() and b.is_file() and a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()):
                out[(name / file).as_posix()] = file != regions.INDEX
    return out


def publish(original, candidate, files):
    """Bring these files from the private copy into the project, the index last."""
    for file in sorted(files, key=lambda f: (not files[f], f)):
        source = candidate.root / file
        if source.is_file():
            (original.root / file).parent.mkdir(exist_ok=True)
            if source.name == regions.GROUND:
                # A copied level has a new folder. Publish its PNG byte for
                # byte while the manifest still references only the old levels.
                pm.regular(source, regions.GROUND_LIMIT)
                pm.write_new(original.root / file, source)
            else:
                release.atomic_write_text(original.root / file, source.read_text("ascii"))
    for file in files:
        if not (candidate.root / file).is_file():
            (original.root / file).unlink(missing_ok=True)
    for home in {(original.root / file).parent for file in files}:
        if home.is_dir() and not any(home.iterdir()):
            home.rmdir()


def commit(original, candidate, files, request=None):
    """One snapshot for the scene and its squares together, then all of them or none."""
    before = original.root / ".mcp-history"
    before.mkdir(exist_ok=True, mode=0o700)
    remaining = pm.storage(before, available=True)["remaining"]
    token = pm.snapshot_name(original, ".pxw")
    scene = original.path.relative_to(original.root).as_posix()

    def old(file):
        return (original.root / file).read_text("ascii") if (original.root / file).is_file() else None
    check(all(not square or regions.NAME.fullmatch(file.rpartition("/")[2]) for file, square in files.items()),
          "This edit also changes a world resource. Keep the ground image and other files when editing squares.")
    saved = {"schema": 1, "scene": original.raw.decode("ascii"), "files": {file: old(file) for file in files if files[file]}}
    index = {file: old(file) for file in files if not files[file]}
    raw = json.dumps(saved).encode("ascii")
    receipt = b""
    if (original.doc.get("play") == "game" and exists(original) and exists(candidate)
            and len(saved["files"]) <= 32 and len(raw) <= 4 << 20):
        # Keep schema 1 readable. The previous index binds all unchanged
        # squares too, without copying the entire world into history.
        check(remaining >= 2, ".mcp-history needs room for the square snapshot and index. Archive older pairs first.")
        prior = pm.read(pm.directory(folder(original)) / regions.INDEX, regions.INDEX_LIMIT)
        receipt = ((hashlib.sha256(raw).hexdigest() + "\n").encode("ascii") + pm.world_receipt(candidate)
                   + (hashlib.sha256(prior).hexdigest() + "\n").encode("ascii") + prior)
    snapshot = pm.directory(before) / token
    if request:
        request.reserve()
    pm.save_snapshot(snapshot, raw, receipt)
    try:
        publish(original, candidate, files)
        if candidate.raw != original.raw:
            release.atomic_write_text(original.root / scene, candidate.raw.decode("ascii"))
    except OSError:
        for file, text in {**saved["files"], **index}.items():
            (original.root / file).unlink(missing_ok=True) if text is None else release.atomic_write_text(original.root / file, text)
        release.atomic_write_text(original.root / scene, saved["scene"])
        snapshot.unlink()
        if receipt:
            pm.history_receipt_path(snapshot).unlink()
        raise
    return token


def restore(project, staged, snapshot):
    """Put the private copy back to the moment of a snapshot of its scene. A snapshot holds only the squares that its own change
    touched, so every later change of the world is taken back first, the newest first. Returns the scene of that moment, if it is there."""
    history = pm.directory(project.root / ".mcp-history")
    where = folder(staged).relative_to(staged.root).as_posix()
    mark = pm.mark(staged.path.relative_to(staged.root).as_posix())
    scene = None
    later = [f.name for f in history.iterdir() if f.suffix == ".pxw" and re.fullmatch(pm.SNAPSHOT, f.name) and f.name >= snapshot
             and f.name[32:-4].lstrip("-") in ("", mark)]
    for name in sorted(later, reverse=True):
        data = json.loads(pm.read(history / name, SNAPSHOT_LIMIT))
        check(isinstance(data, dict) and data.keys() == {"schema", "scene", "files"} and data["schema"] == 1 and isinstance(data["scene"], str)
              and isinstance(data["files"], dict) and all(
                  regions.NAME.fullmatch(file.rpartition("/")[2]) and (text is None or isinstance(text, str) and text.isascii())
                  for file, text in data["files"].items()), f"The snapshot {name} is damaged.")
        if any(file.rpartition("/")[0] != where for file in data["files"]):
            continue  # From another scene, before this game had a list of levels.
        for file, text in data["files"].items():
            if text is None:
                (staged.root / file).unlink(missing_ok=True)
            else:
                (staged.root / file).parent.mkdir(exist_ok=True)
                release.atomic_write_text(staged.root / file, text)
        scene = data["scene"].encode("ascii")
    return scene if snapshot in later else None


def settle(staged):
    """Measure the squares again after a restore. Without any there is no world."""
    if any(regions.NAME.fullmatch(f.name) for f in folder(staged).iterdir()) if folder(staged).is_dir() else False:
        squares(staged).rebuild()
    elif folder(staged).is_dir():
        shutil.rmtree(folder(staged))


# Looking.

def overview(project):
    """For project_inspect: how much stands in the squares, and where."""
    if not exists(project):
        return {}
    found = squares(project).describe()
    return {"large_world": {**{k: found[k] for k in ("squares", "things", "min", "max")},
                            "about": "Scenery beside this scene. project_query with x, z and radius lists it."}}


def count(project):
    if not exists(project):
        return {}
    return {"in_the_world": sum(row[0] for row in squares(project).index()[1].values())}


def near(project, args, center):
    """Rows of project_query for what stands in squares."""
    world = squares(project)
    models = {i: name for i, name in enumerate(project.slots)}
    for item in world.find(center["x"], center["z"], args["radius"]):
        square = [regions.region_of(round(item[k] * 100)) for k in ("x", "z")]
        yield {**item, "role": "scenery", "model": models[item["slot"]], "square": square}


def problems(project):
    """For project_check, over all levels."""
    several = len(project.levels) > 1
    for n in range(1, len(project.levels) + 1):
        level = project.at(n)
        if exists(level):
            for message in squares(level).problems():
                yield {**({"level": n} if several else {}), "code": "world", "message": message}
            if project.doc.get("play") == "game" and not GAMES:
                yield {**({"level": n} if several else {}), "code": "world",
                       "message": "This scene has a large world beside it, which a game cannot use in this version. The game does not show it."}


def in_game(project):
    """Does a level of this game have a world?"""
    return project.doc.get("play") == "game" and any(exists(project.at(n)) for n in range(1, len(project.levels) + 1))


def advice(project):
    return [{"code": "world", "message": "Large worlds are not meant for phones yet."}] if in_game(project) else []


def folders(project):
    """How bin/play learns which level stands in which world."""
    return [word for n, (_, path, _) in enumerate(project.levels, 1) if exists(project.at(n)) for word in ("--world", f"{n}={path.with_suffix('.world')}")]


def check_alone(project):
    """project_check for a project without a game: only its world can be wrong."""
    found = list(problems(project))
    return {"ok": not found, "issues": found, "warnings": []}


def picture(sdk, project, args, ids):
    """Draw the world around some of its things, from the project's own files."""
    rows = list(things(project, ids).values()) if ids else project.scene.instances
    if not rows:
        found = squares(project).describe()
        rows = [{"x": found[k][0], "z": found[k][1], "height": 1} for k in ("min", "max")]
    low, high = ([f(r[k] for r in rows) for k in ("x", "z")] for f in (min, max))
    tall = max(r["height"] for r in rows)
    x, z = (low[0] + high[0]) / 2, (low[1] + high[1]) / 2
    size = max(high[0] - low[0], high[1] - low[1], tall, 6)
    # How far away, how steep and from which side.
    shot = args.get("shot", "hero")
    away, down, turn = {"plan": (1.5, 89, 0), "wide": (2.4, 30, -30), "vista": (1.9, 9, -30)}.get(shot, (1.5, 24, -30))
    away = min(max(size * away, 12), 600)
    flat, up = away * math.cos(math.radians(down)), away * math.sin(math.radians(down))
    pose = [x - flat * math.sin(math.radians(turn)), up + tall / 3, z + flat * math.cos(math.radians(turn)), turn, -down]
    capture = project.root.parent / "world.png"
    pm.invoke(sdk, [sdk / "bin" / ("parallax" + pm.EXT), "--world", project.root, "--capture", capture, "--size", "800x450",
                    "--pose", ",".join(str(round(v)) for v in pose)],
              "The large world could not be drawn. project_check names what is wrong with it.")
    return pm.screenshot(capture)


def export(sdk, project, out, form):
    """A folder for a static host. One file would be far too large."""
    check(form == "folder", "A large world needs format=folder: its squares load while the player moves.")
    done = regions.web(sdk, project.root, out)
    return {"files": done["files"], "size": done["bytes"], "sectors": done["sectors"],
            "serve": "Upload the folder to any static host. To look at it here: python3 -I -B tools/regions.py serve <folder>"}
