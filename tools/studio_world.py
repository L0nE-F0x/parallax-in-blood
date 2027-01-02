"""What Studio changes in the large world, through the same rules as project_patch.

studio_world.py PROJECT SCENE < operations.json

The operations are those of project_patch: add, edit and remove for things in squares, land, stream and meadow. All of
them are saved or none, with a snapshot that Changes shows. One line of JSON says what happened: {"ok": true, "added":
[ids of new things], "missing": [ids that had left the world already], "before": the SHA-256 of the index until now,
"said": what the operations answer} or {"ok": false, "reason": a sentence}.
"""
import hashlib
import json
from pathlib import Path
import sys

if __package__:
    from . import project_mcp as pm, regions, world_tools
else:
    # -I leaves the folder of the script out.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import project_mcp as pm
    import regions
    import world_tools

LIMIT = 1 << 20


def prepared(project, operations):
    """The operations for project_patch, and the IDs that another program took out while Studio changed them.

    A copy says with `like` whose name and group it has. The original may have left the world since."""
    pm.check(all(isinstance(op, dict) for op in operations), "An operation is an object.")
    named = {op["like"] for op in operations if "like" in op}
    wanted = named | {op["id"] for op in operations if op.get("op") in ("edit", "remove") and "id" in op}
    world, found = world_tools.squares(project), {}
    if wanted and world.exists():
        for key in world.files():
            found.update({i["id"]: i for i in world.read(key)[0].items if i["id"] in wanted})
    here, out, missing = {p["id"] for p in project.scene.instances}, [], []
    for op in operations:
        if op.get("op") in ("edit", "remove") and "id" in op and op["id"] not in found and op["id"] not in here:
            missing.append(op["id"])
            continue
        if "like" in op:
            source = found.get(op["like"], {})
            op = {**{k: v for k, v in op.items() if k != "like"}, **{k: source[k] for k in ("name", "group") if source.get(k)}}
        out.append(op)
    return out, missing


def seal(project):
    """The SHA-256 of the index of its squares, or nothing."""
    index = world_tools.folder(project) / regions.INDEX
    return hashlib.sha256(pm.read(index, regions.INDEX_LIMIT)).hexdigest() if index.is_file() else ""


def change(root, scene, operations):
    pm.check(isinstance(operations, list) and len(operations) <= 4096, "Supply 1 to 4096 operations.")
    root = pm.directory(Path(root).resolve())
    if not operations:
        # Studio opens a project in which another program was cut off. The lock finishes that change.
        with pm.lock(root, True):
            return {"ok": True, "added": [], "missing": [], "before": "", "said": {}}
    for last in (False, False, True):
        try:
            return attempt(root, scene, operations)
        except Overtaken:
            # An agent has saved in the meantime. The same changes fit its version as well.
            pm.check(not last, "Another program keeps changing this project. Try Save again.")


class Overtaken(Exception):
    pass


def attempt(root, scene, operations):
    with pm.scratch(root.parent) as tmp:
        with pm.lock(root):
            current = pm.Project(root)
            level = next((n for n, file in enumerate(current.files(), 1) if file == scene), 0)
            pm.check(level, f"{scene} is no level of this project any more.")
            current.open(level)
            stage = Path(tmp) / root.name
            current.stage(stage)
            before = seal(current)
        staged = pm.Project(stage).open(level)
        operations, missing = prepared(staged, operations)
        candidate = None
        if operations:
            said = world_tools.apply(staged, operations, True)
            candidate = pm.Project(stage).open(level)
        with pm.lock(root, True):
            original = pm.Project(root)
            if original.revision != current.revision:
                raise Overtaken
            # Studio retires missing IDs from its edit history. A peer can
            # restore one while we search even when no changes remain to write.
            if candidate is None:
                return {"ok": True, "added": [], "missing": missing, "before": before, "said": {}}
            original.open(level)
            token = pm.commit(original, candidate, False, None, None)
    return {"ok": True, "added": said.pop("added_ids", []), "missing": missing, "before": before, "snapshot": token, "said": said}


def linked(root, scene, wish):
    """Only update a known source after a revision-bound Studio preview.

    The native editor checks local edits first. A concurrent save between
    that check, planning, confirmation and publication still stops the write.
    """
    sdk = Path(__file__).resolve().parents[1]
    pm.check(set(wish) == {"prefab", "manifest", "scenes", "revision"} and isinstance(wish["revision"], str),
             "Invalid linked update. Close and reopen Levels.")
    root = pm.directory(Path(root).resolve())
    problem = pm.connect(sdk)
    pm.check(not problem, problem or "")
    preview = not wish["revision"]
    with pm.lock(root):
        current = pm.Project(root)
        pm.check(scene in current.files() and hashlib.sha256(current.meta).hexdigest() == wish["manifest"]
                 and [hashlib.sha256(b).hexdigest() for b in current.raws] == wish["scenes"],
                 "A scene changed. Reload the project and preview the linked update again.")
        if not preview:
            current.expect(wish["revision"])
    args = dict(project=root.name, action="update", name=wish["prefab"], revision=current.revision, dry_run=preview)
    pm.validate(args, pm.TOOLS["project_prefab"][1])
    out, _ = pm.prefab_module().run(sdk, root, args)
    nested = out.get("nested", [])
    rows = [m for group in (out, *nested) for m in group["copies"]]
    exceptions = [str(item["key"]) for item in rows if item["overrides"] or item["overrides_more"]]
    changed = sum(item["changed"] > 0 for item in rows)
    kept = f" Keep local edits on #{', #'.join(exceptions[:4])}" if exceptions else ""
    if kept:
        kept += (f" and {len(exceptions)-4} more." if len(exceptions) > 4 else ".")
    levels = len(out["levels_changed"])
    extra = f" Includes {len(nested)} containing groups." if nested else ""
    message = f"{changed} of {len(rows)} copies will change in {levels} {'level' if levels == 1 else 'levels'}.{kept}{extra}"
    return dict(ok=True, revision=out["revision"], unchanged=out.get("unchanged", False), message=message,
                manifest=hashlib.sha256(pm.read(root / "parallax.json", pm.MANIFEST_LIMIT)).hexdigest())


def main(argv):
    try:
        pm.check(len(argv) == 3, "studio_world.py PROJECT SCENE < operations.json")
        raw = sys.stdin.buffer.read(LIMIT + 1)
        pm.check(len(raw) <= LIMIT, "Too many changes at once.")
        wish = json.loads(raw, object_pairs_hook=pm.unique)
        answer = linked(argv[1], argv[2], wish) if isinstance(wish, dict) else change(argv[1], argv[2], wish)
    except (ValueError, OSError, RecursionError) as error:
        answer = {"ok": False, "reason": str(error) if isinstance(error, ValueError) else "Project files could not be read or written. Reload before retrying."}
    print(json.dumps(answer))
    return 0 if answer["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
