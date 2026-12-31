"""Project storage for linked groups. Blood owns selection, remapping, local edits and validation.

Every live scene stays an ordinary v6 file, including after a release. A
single manifest switch publishes the new versions together. Superseded
files remain available to the scoped recovery operation in level_tools.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

if __package__:
    from . import game_scene, game_tools, level_tools, project_mcp as pm, sounds
    from .spec import check
else:
    import game_scene
    import game_tools
    import level_tools
    import project_mcp as pm
    import sounds
    from spec import check


MAX_KEY = 2147483646
BAD = "Invalid linked group data in parallax.json. Review the last linked update in History."
NO_COPY = "This copy is missing. Inspect the group and use its stable key."


def whole(n, low=1, high=MAX_KEY):
    return type(n) is int and low <= n <= high


def identifiers(ids, low, high):
    return (isinstance(ids, list) and low <= len(ids) <= high
            and all(whole(i) for i in ids) and len(set(ids)) == len(ids))


def registry(project):
    """Validate the bounded index without resolving any path from it."""
    data = copy.deepcopy(project.doc.get("prefabs", {"schema": 1, "next": 1, "sets": {}}))
    check(isinstance(data, dict) and set(data) == {"schema", "next", "sets"}
          and whole(data["schema"], 1, 1) and whole(data["next"], 1, MAX_KEY + 1)
          and isinstance(data["sets"], dict) and len(data["sets"]) <= 32, BAD)
    members = set()

    def occupy(row):
        check(isinstance(row["file"], str) and 1 <= len(row["file"]) <= 1024
              and identifiers(row["ids"], 1, 32) and identifiers(row["rules"], 0, 16), BAD)

    for name, entry in data["sets"].items():
        check(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,23}", name) and isinstance(entry, dict)
              and set(entry) == {"file", "ids", "rules", "base", "members"}
              and isinstance(entry["base"], str) and 1 <= len(entry["base"].encode()) <= 16384
              and isinstance(entry["members"], list) and len(entry["members"]) <= 128, BAD)
        occupy(entry)
        for m in entry["members"]:
            check(isinstance(m, dict) and set(m) == {"key", "file", "x", "z", "ids", "rules", "pins"}
                  and whole(m["key"], 1, data["next"] - 1) and m["key"] not in members
                  and all(whole(m[k], -1850, 1850) for k in ("x", "z"))
                  and isinstance(m["pins"], list) and len(m["pins"]) <= 128
                  and all(isinstance(f, str) and 1 <= len(f) <= 96 for f in m["pins"])
                  and len(set(m["pins"])) == len(m["pins"]), BAD)
            occupy(m)
            check(len(m["ids"]) == len(entry["ids"]) and len(m["rules"]) == len(entry["rules"]), BAD)
            members.add(m["key"])
    check(len(members) <= 128, "A project holds up to 128 linked copies. Release unused copies first.")
    return data


def describe(project):
    """Small project index plus the members on the inspected level only."""
    if "prefabs" not in project.doc:
        return {}
    try:
        data = registry(project)
    except ValueError as error:
        return {"prefab_error": str(error)}
    levels = {file: n for n, file in enumerate(project.files(), 1)}
    groups = []
    for name, entry in data["sets"].items():
        here = [dict(key=m["key"], ids=m["ids"], rules=m["rules"], overrides=len(m["pins"]))
                for m in entry["members"] if levels.get(m["file"]) == project.level]
        groups.append(dict(name=name, level=levels.get(entry["file"]), ids=entry["ids"], rules=entry["rules"],
                           count=len(entry["members"]), missing=sum(m["file"] not in levels for m in entry["members"]),
                           here=here))
    return {"prefabs": groups} if groups else {}


def checked(sdk, project, level, request):
    with tempfile.TemporaryDirectory(dir=project.root.parent) as path:
        folder = Path(path)
        scene, args = folder / "scene.pxs", folder / "request.json"
        scene.write_bytes(project.levels[level - 1][2].encode(gameplay=True))
        raw = json.dumps(request, separators=(",", ":"), ensure_ascii=True).encode()
        check(len(raw) <= 262144, "Link preview exceeds 256 KiB. Use fewer copies.")
        args.write_bytes(raw)
        try:
            return game_tools.play(sdk, "prefab", scene, args)
        except ValueError as error:
            raise ValueError(f"Level {level}. {error}") from None


def guard(sdk, original, candidate):
    """Check identity on ordinary saves, reattaching a scene and undoing a release.
    Only test a changed scene or a new binding. Another level may need repair.
    """
    links = registry(candidate)
    old = original.doc.get("prefabs")
    prior = dict(zip(original.files(), original.raws))
    bound = {row["file"] for g in links["sets"].values() for row in (g, *g["members"])}
    for n, (file, raw) in enumerate(zip(candidate.files(), candidate.raws), 1):
        if file not in bound or (old == links and prior.get(file) == raw):
            continue
        check(checked(sdk, candidate, n, dict(file=file, links=links)).get("valid") is True, game_scene.REBUILD)


def summary(data, args):
    entry = data["sets"].get(args["name"])
    return dict(name=args["name"], action=args["action"], remaining=len(entry["members"]) if entry else 0)


def order(sdk, project, data, start):
    # Use opaque scene numbers in the Blood graph. Identical IDs in two
    # different scenes never identify the same placement, even after a move.
    files = {}
    def site(row):
        return dict(scene=files.setdefault(row["file"], len(files) + 1), key=row.get("key", 0),
                    ids=row["ids"], rules=row["rules"])
    groups = [dict(name=name, source=site(g), copies=[site(m) for m in g["members"]])
              for name, g in sorted(data["sets"].items())]
    sequence = checked(sdk, project, 1, dict(groups=groups, start=start)).get("order")
    check(isinstance(sequence, list) and all(isinstance(n, str) and n in data["sets"] for n in sequence)
          and len(set(sequence)) == len(sequence)
          and (sequence[:1] == [start] if start else not sequence), game_scene.REBUILD)
    return sequence


def source_now(sdk, staged, name, group):
    levels = staged.files()
    check(group["file"] in levels, f"The source level for {name} was detached. Restore it or release the group.")
    current = checked(sdk, staged, levels.index(group["file"]) + 1, dict(ids=group["ids"], rules=group["rules"]))
    fresh = current.get("base")
    check(isinstance(fresh, str) and 0 < len(fresh.encode()) <= 16384, game_scene.REBUILD)
    return fresh


def source_edits(project, entry, operations):
    """Only properties of the chosen members belong in this transaction."""
    for op in operations:
        if op["op"] == "rule":
            check(op.get("rule_id") in entry["rules"] and "to" not in op,
                  "Use the saved rule_id of a source rule. Reorder separately.")
        else:
            check(op["op"] in ("edit", "component", "lamp", "figure", "bodies") and op.get("id") in entry["ids"],
                  "Update properties on source IDs only. Use edit, component, lamp, figure, bodies or rule.")
    project.scene.apply(operations, len(project.slots))
    game_tools.check_soils(project, operations)
    project.path.write_bytes(project.scene.encode(gameplay=True))


def prerequisites(project, entry, root):
    """Inventory the actual source files. Never infer export size from instance count."""
    base = entry["base"].encode()
    scene = pm.Scene.parse(base, len(project.slots))
    slots = sorted({p["slot"] for p in scene.instances})
    clips = sorted({i for i, _, _ in sounds.named(base)})
    lookup = {s["id"]: s for s in project.sounds}
    for ident in clips:
        check(ident in lookup, f"Source rule uses missing sound #{ident}. Add it or change the rule.")
    models = [dict(slot=slot, bytes=pm.regular(pm.resource(root, project.slots[slot], ".glb"), pm.MODEL_LIMIT).st_size)
              for slot in slots]
    recordings = [dict(id=i, bytes=pm.regular(pm.resource(root, lookup[i]["file"], ".wav"), sounds.FILE_LIMIT).st_size)
                  for i in clips]
    return dict(models=models, sounds=recordings)


def plan(sdk, root, staged, args):
    """Modify only the private stage. Public responses omit filenames and source fragments."""
    action, name = args["action"], args["name"]
    allowed = {"create": {"level", "ids", "rules", "copies"}, "place": {"copies"},
               "update": {"operations"}, "reset": {"key"}, "release": {"key"}}[action]
    check(not args.keys() - allowed - {"action", "name", "project", "revision", "request_id", "dry_run"},
          f"Unexpected fields for {action}. Use {', '.join(sorted(allowed))}.")
    data = registry(staged)
    groups = data["sets"]
    files = staged.files()
    levels = {file: k for k, file in enumerate(files, 1)}
    changes = {}
    if action == "create":
        check(name not in groups, "This group name is in use. Choose another name or use place.")
        level = args.get("level", 1)
        check(level <= len(files), "Choose an existing source level.")
        check("ids" in args, "Select source placement IDs. The first is the pivot.")
        groups[name] = dict(file=files[level-1], ids=args["ids"], rules=args.get("rules", []), members=[], base="")
    check(name in groups, "No group with this name. Read prefabs in project_inspect.")
    group = groups[name]
    if action == "release":
        if "key" in args:
            old = len(group["members"])
            group["members"] = [m for m in group["members"] if m["key"] != args["key"]]
            check(len(group["members"]) < old, NO_COPY)
        else:
            del groups[name]
        result = dict(**summary(data, args), released=True, copies=[])
    else:
        check(group["file"] in levels, "The source level was detached. Restore the level or release the group.")
        level = levels[group["file"]]
        source = staged.at(level)
        if "operations" in args:
            source_edits(source, group, args["operations"])
            changes[level] = source.path.read_bytes()
        fresh = source_now(sdk, staged, name, group)
        before = fresh if action == "create" else group["base"]
        check(before == fresh or action == "update", "The source was edited. Preview update before placing or resetting a copy.")
        group["base"] = fresh
        selected = group["members"][:] if action == "update" else []
        if action == "reset":
            selected = [m for m in group["members"] if m["key"] == args.get("key")]
            check(selected, NO_COPY)
        if action in ("create", "place"):
            check(args.get("copies"), "Give at least one copy with level, x and z in metres.")
            count = sum(len(g["members"]) for g in groups.values()) + len(args["copies"])
            check(count <= 128, "A project holds up to 128 linked copies. Release unused copies first.")
            for row in args["copies"]:
                check(row["level"] <= len(files), "Choose an existing level for each copy.")
                check(data["next"] <= MAX_KEY, "The project has run out of copy IDs.")
                new = dict(key=data["next"], file=files[row["level"] - 1], x=row["x"], z=row["z"],
                           ids=[], rules=[], pins=[])
                data["next"] += 1
                group["members"].append(new)
                selected.append(new)
        reports = []
        by_level = {}
        for m in selected:
            check(m["file"] in levels, f"Copy {m['key']} belongs to a detached level. Restore it or release that copy.")
            by_level.setdefault(levels[m["file"]], []).append(m)
        fields_left = 256
        for dest, members in sorted(by_level.items()):
            items = [{**{k: v for k, v in m.items() if k != "file"}, "reset": action == "reset"} for m in members]
            answer = checked(sdk, staged, dest, dict(before=before, after=fresh, members=items))
            rows = answer.get("members")
            check(isinstance(answer.get("text"), str) and isinstance(rows, list)
                  and len(rows) == len(members), game_scene.REBUILD)
            for member, result in zip(members, rows):
                check(isinstance(result, dict) and result.get("key") == member["key"]
                      and result.get("created") is (not member["ids"])
                      and type(result.get("changed")) is int and isinstance(result.get("fields"), list)
                      and isinstance(result.get("pins"), list), game_scene.REBUILD)
                if member["ids"]:
                    check(all(member[k] == result.get(k) for k in ("ids", "rules")), game_scene.REBUILD)
                member.update({k: result.get(k) for k in ("ids", "rules", "pins")})
                pins = member["pins"][:min(16, fields_left)]
                fields_left -= len(pins)
                fields = result["fields"][:fields_left]
                fields_left -= len(fields)
                reports.append(dict(level=dest, key=member["key"], created=result["created"],
                                    ids=member["ids"], rules=member["rules"], overrides=pins,
                                    overrides_more=len(member["pins"]) - len(pins), fields=fields,
                                    changed=result["changed"], fields_more=result["changed"] - len(fields)))
            if any(r["created"] or r["changed"] for r in rows):
                changes[dest] = answer["text"].encode()
        result = dict(**summary(data, args), level=level, copies=reports,
                      dependencies=prerequisites(staged, group, root))
    # Allocate fresh filenames only for levels whose contents change. A
    # surviving name can still be edited by Studio before and after undo.
    refs = [dict(scene=file, name=title or "Level 1") for file, title in pm.levels(staged.doc)]
    replaced = {}
    for n, raw in sorted(changes.items()):
        if raw == staged.raws[n - 1]:
            continue
        original = files[n - 1]
        check(not os.path.lexists((root / original).with_suffix(".world")),
              f"Level {n} has streamed scenery. Linked edits currently require a grid level without a world.")
        pm.Scene.parse(raw, len(staged.slots))
        file = level_tools.new_file(root, staged, f"link-{n}-{hashlib.sha256(raw).hexdigest()[:12]}")
        (staged.root / file).parent.mkdir(exist_ok=True)
        (staged.root / file).write_bytes(raw)
        refs[n - 1]["scene"] = file
        replaced[original] = file
    for g in groups.values():
        for item in (g, *g["members"]):
            item["file"] = replaced.get(item["file"], item["file"])
    result["levels_changed"] = sorted(levels[f] for f in replaced)
    if replaced or staged.doc.get("prefabs") != data:
        if replaced:
            level_tools.write_list(staged, refs)
        target = staged.root / "parallax.json"
        body = game_tools.set_field(target.read_bytes(), staged.doc, "prefabs", data)
        check(len(body) <= pm.MANIFEST_LIMIT, "The linked groups would exceed the 64 KiB project file. Select fewer members or release unused groups.")
        target.write_bytes(body)
    return result


def plan_all(sdk, root, staged, args):
    """Follow nested sources in Blood order. Only the final scene versions
    are ever published, even if an intermediate source changed them too.
    """
    action = args["action"]
    parents = []
    if action in ("update", "reset"):
        data = registry(staged)
        check(args["name"] in data["sets"], "No group with this name. Read prefabs in project_inspect.")
        parents = order(sdk, staged, data, args["name"])[1:]
        for name in parents:
            group = data["sets"][name]
            check(source_now(sdk, staged, name, group) == group["base"],
                  f"{name} contains this group and has unpublished edits. Preview update for {name} first.")
    result = plan(sdk, root, staged, args)
    candidate = pm.Project(staged.root)
    data = registry(candidate)
    if action in ("create", "place", "release"):
        order(sdk, candidate, data, "")
    nested = []
    for name in parents:
        group = data["sets"][name]
        if source_now(sdk, candidate, name, group) == group["base"]:
            continue
        inherited = plan(sdk, root, candidate, dict(name=name, action="update"))
        nested.append(inherited)
        candidate = pm.Project(staged.root)
        data = registry(candidate)
    if nested:
        result["nested"] = nested
        result["levels_changed"] = sorted({k for r in (result, *nested) for k in r["levels_changed"]})
    return result, candidate


def run(sdk, root, args):
    """An author-only operation with the ordinary guarded revision and retry receipt."""
    preview = args.get("dry_run", False)
    request = pm.PatchRequest(root, args) if "request_id" in args and not preview else None
    with tempfile.TemporaryDirectory() as folder:
        stage = Path(folder) / root.name
        with pm.lock(root):
            current = pm.Project(root)
            if request and (repeat := request.lookup(current)):
                return repeat, None
            current.expect(args["revision"])
            game_tools.game_only(current)
            check(not current.code, "Linked updates currently support data-only games.")
            current.stage(stage)
        staged = pm.Project(stage)
        extra, candidate = plan_all(sdk, root, staged, args)
        changed = current.meta != candidate.meta
        if args["action"] != "release":
            # Check the complete game against real models, campaign rules and sound IDs.
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                _, found = game_tools.pack(sdk, candidate, Path(temp))
                if found:
                    # A pre-existing unfinished level does not prevent
                    # work elsewhere. Never hide a new fault behind it.
                    check(len(found) < 64, "Too many level issues for a safe update. Run project_check and fix some first.")
                    prior = game_tools.issues(sdk, current, Path(temp))
                    for issue in found:
                        if issue in prior:
                            prior.remove(issue)
                            continue
                        place = f" #{issue['id']}" if issue.get("id") else ""
                        raise ValueError(f"Level {issue.get('level', 1)}{place}. {issue['message']} Nothing was saved.")
            missing = set(pm.sound_module().users(candidate)) - {s["id"] for s in candidate.sounds} - {0}
            check(not missing, f"The project needs sound IDs {sorted(missing)}. Repair their cues or rules first.")
        with pm.lock(root, not preview):
            original = pm.Project(root)
            if request and (repeat := request.lookup(original)):
                return repeat, None
            original.expect(current.revision)
            level_tools.recheck_added(original, candidate, False)
            if changed:
                level_tools.check_space(root / ".mcp-history")
            answer = dict(project=root.name, revision=current.revision, **extra)
            if preview or not changed:
                return {**answer, **({"dry_run": True} if preview else {}), **({"unchanged": True} if not changed else {})}, None
            token = pm.commit(original, candidate, False, request=request)
            saved = pm.Project(root)
            answer.update(snapshot=token, revision=saved.revision)
            if request:
                answer.update(request_id=request.key, repeated=False, base_revision=request.base)
                try:
                    request.finish(answer, [])
                except (ValueError, OSError):
                    answer["warning"] = "Saved. The retry receipt is unconfirmed. Inspect the project and History before retrying."
            return answer, None
