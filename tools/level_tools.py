"""The levels of a game for coding agents: change the list, and play it as a whole. PLAY.md section 14.

player.levels reads and checks the list. Project.levels holds its scenes, and Project.open chooses the one that
the other tools work on."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

if __package__:
    from . import game_scene, game_tools, project_mcp as pm
    from .spec import check
else:
    import game_scene
    import game_tools
    import project_mcp as pm
    from spec import check

MOST = 12
# A tagged manifest cannot fall back to a full manifest restore when its
# receipt is missing. Same format and names as Studio in studio_history.blood.
LIST_MARK = "-1e7e1570"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def list_hash(doc):
    # Neither path nor level name may contain a tab or newline.
    return digest("".join(f"{file}\t{name or 'Level 1'}\n" for file, name in pm.levels(doc)).encode())


def link_hash(old, old_root, now, now_root, meta):
    """Pin exactly the scenes leaving or joining the list, plus its order and link map.

    Unchanged levels may still be edited independently. The order and file
    bytes here match Studio's link_history_hash in level_recovery.blood.
    """
    raw = b""
    if "prefabs" in now:
        text = meta.decode("utf-8")
        _, start, end = game_tools.field(text, "prefabs")
        raw = text[start:end].encode()
    state = f"{list_hash(now)}\n{digest(raw)}\n"
    left, right = ([file for file, _ in pm.levels(doc)] for doc in (old, now))
    for names, kept, root in ((left, right, old_root), (right, left, now_root)):
        for name in names:
            if name in kept:
                continue
            path = pm.resource(root, name, ".pxs")
            check(not os.path.lexists(path.with_suffix(".world")), "A changed linked level has its own world. Review its scenes first.")
            state += f"{name}\t{digest(pm.read(path, pm.GAME_LIMIT))}\n"
    return digest(state.encode())


def receipt(before, after):
    if before.doc.get("prefabs") != after.doc.get("prefabs"):
        expected = link_hash(before.doc, before.root, after.doc, after.root, after.meta)
        return f"PARALLAX LINKS 1\n{digest(before.meta)}\n{expected}\n{digest(after.meta)}\n".encode()
    return f"PARALLAX LEVELS 1\n{digest(before.meta)}\n{list_hash(after.doc)}\n{digest(after.meta)}\n".encode()


def others(doc):
    return {k: v for k, v in doc.items() if k not in ("levels", "scene")}


def check_space(folder):
    check(pm.storage(folder)["remaining"] >= 2, ".mcp-history needs space for the level list and its receipt. Archive older pairs first.")


def restore_list(project, staged, path, previous, doc):
    """Undo only the list, with an overlap check. Keep unrelated changes and the latest scene bytes."""
    try:
        proof = pm.read(pm.history_receipt_path(path), 256)
    except (OSError, ValueError):
        raise ValueError("Missing or unreadable level list receipt. Recover the matching .json.refs file first.") from None
    check(re.fullmatch(rb"PARALLAX (?:LEVELS|LINKS) 1\n(?:[0-9a-f]{64}\n){3}", proof)
          and proof.splitlines()[1].decode() == digest(previous), "Damaged level list receipt. Restore the matching pair.")
    kind, _, expected, exact = proof.decode().splitlines()
    linked = kind == "PARALLAX LINKS 1"
    if linked:
        check(doc.get("prefabs") != project.doc.get("prefabs")
              and link_hash(doc, project.root, project.doc, project.root, project.meta) == expected,
              "A linked scene or its group list changed after this update. Restore the newer edits first. No level was replaced.")
    else:
        check(list_hash(project.doc) == expected and doc.get("prefabs") == project.doc.get("prefabs"),
              "The level list changed since that edit. Undo the newer list edit first or review the current list.")
    check(project.doc.get("play") == doc.get("play") == "game", "Level history belongs to a game.")
    rows = [{"scene": file, "name": name or "Level 1"} for file, name in pm.levels(doc)]
    for row in rows:
        if row["scene"] not in project.files():
            bring_back(project.root, staged, row["scene"])
            if linked:
                ident = {s["id"] for s in project.sounds}
                for used, what, _ in pm.sounds.named(pm.read(staged.root / row["scene"], pm.GAME_LIMIT)):
                    check(not used or used in ident, f"{row['name']} needs sound #{used} for {what}. Restore the sound first.")
    before, after = others(doc), others(project.doc)
    if linked:
        before.pop("prefabs", None)
        after.pop("prefabs", None)
    if exact == digest(project.meta) and before == after:
        (staged.root / "parallax.json").write_bytes(previous)
    else:
        write_list(staged, rows)
        if linked:
            target = staged.root / "parallax.json"
            data = target.read_bytes()
            target.write_bytes(game_tools.set_field(data, project.doc, "prefabs", doc["prefabs"])
                               if "prefabs" in doc else game_tools.drop_field(data, "prefabs"))
    return previous, proof, {}


def bring_back(root, staged, file):
    """Reattach an existing file with its own squares, without writing to either on disk."""
    check(os.path.lexists(root / file), f"There is no scene {file} in this project.")
    source = pm.resource(root, file, ".pxs")
    raw = pm.read(source, pm.GAME_LIMIT)
    pm.Scene.parse(raw, len(staged.slots))
    target = staged.root / file
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_bytes(raw)
    pm.world_module().stage_scene(source, target)


def recheck_added(original, candidate, reattaching):
    """New and detached levels are outside the live revision during a preview."""
    for file in sorted(set(candidate.files()) - set(original.files())):
        source = original.root / file
        for parent in Path(file).parents:
            if os.path.lexists(original.root / parent):
                pm.directory(original.root / parent)
        if not reattaching:
            check(not os.path.lexists(source) and not os.path.lexists(source.with_suffix(".world")),
                  "New level path is now occupied. Retry to choose another name.")
            continue
        target = candidate.root / file
        check(pm.read(source, pm.GAME_LIMIT) == target.read_bytes(), "Detached level changed during preview. Retry.")
        pm.world_module().stage_scene(source, target, verify=True)


def listing(project):
    return [{"level": n, "name": row[0], "scene": file}
            for n, (row, file) in enumerate(zip(project.levels, project.files()), 1)]


def write_list(staged, rows):
    """The first level is also the scene of the project, and one scene alone has no list."""
    meta, doc = staged.meta, staged.doc
    if doc["scene"] != rows[0]["scene"]:
        meta = game_tools.replace_field(meta, "scene", rows[0]["scene"])
    if len(rows) > 1:
        meta = game_tools.set_field(meta, json.loads(meta), "levels", rows)
    elif "levels" in doc:
        meta = game_tools.drop_field(meta, "levels")
    (staged.root / "parallax.json").write_bytes(meta)


def new_file(root, staged, name):
    """A path that no scene has, not even one that was taken out of the list."""
    stem = re.sub("[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "level"
    for n in range(1, 1000):
        path = f"levels/{stem}{f'-{n}' if n > 1 else ''}.pxs"
        if all(not os.path.lexists(candidate) and not os.path.lexists(candidate.with_suffix(".world"))
               for candidate in (root / path, staged.root / path)):
            return path
    raise ValueError("Give this level another name.")


def draft(sdk, staged, source, layout):
    """Use Studio's Blood operation on a private, normalised scene, including older layouts."""
    with tempfile.TemporaryDirectory(dir=staged.root.parent) as tmp:
        file = Path(tmp) / "source.pxs"
        file.write_bytes(staged.levels[source - 1][2].encode(gameplay=True))
        models = list(staged.models())[:game_scene.SLOTS] if layout == "starter" else []
        report = game_tools.play(sdk, "draft", layout, file, *models)
    text = report.pop("text", None)
    check(isinstance(text, str) and report.get("layout") == layout, game_scene.REBUILD)
    return text.encode("utf-8"), {"source": source, **report}


def change(sdk, root, staged, args):
    """Apply one action to the private copy. root is the saved project, which keeps the files of removed levels."""
    game_tools.game_only(staged)
    action, count = args["action"], len(staged.levels)
    rows = [{"scene": path.relative_to(staged.root).as_posix(), "name": name or "Level 1"} for name, path, _ in staged.levels]
    needs = {"add": {"name"}, "copy": {"level", "name"}, "rename": {"level", "name"}, "move": {"level", "to"}, "remove": {"level"}}[action]
    takes = needs | {"add": {"to", "scene", "layout", "level"}, "copy": {"to"}}.get(action, set())
    given = args.keys() & {"level", "name", "to", "scene", "layout"}
    check(needs <= given <= takes, f"{action} needs {' and '.join(sorted(needs))}"
          + (f" and can take {' and '.join(sorted(takes - needs))}" if takes - needs else "") + ".")
    if "level" in args:
        check(args["level"] <= count, few(count))
    check("scene" not in args or not {"level", "layout"} & args.keys(),
          "To restore a scene omit level and layout. Those choose a source for a new draft.")
    at = args.get("level", 0) - 1
    said = {}
    if action in ("add", "copy"):
        check(count < MOST, f"A game has at most {MOST} levels.")
        to = args.get("to", count + 1)
        check(to <= count + 1, f"The new level can take place 1 to {count + 1}.")
        if "scene" in args:
            path = args["scene"]
            check(all(row["scene"] != path for row in rows), f"{path} is a level already.")
            bring_back(root, staged, path)
        else:
            path = new_file(root, staged, args["name"])
            if action == "copy":
                raw = staged.levels[at][1].read_bytes()
            else:
                raw, said["draft"] = draft(sdk, staged, args.get("level", 1), args.get("layout", "player"))
            pm.Scene.parse(raw, len(staged.slots))
            target = staged.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            if action == "copy":
                pm.world_module().copy(staged.levels[at][1], target)
        rows.insert(to - 1, {"scene": path, "name": args["name"]})
        said["level"] = to
        if action == "add" and "scene" not in args:
            said["next"] = (f"See draft for kept, omitted and new IDs and cleared links. "
                            f"Use project_patch level={to}, then project_check level={to}.")
    elif action == "rename":
        rows[at]["name"] = args["name"]
        said["level"] = at + 1
    elif action == "move":
        check(args["to"] <= count, few(count))
        rows.insert(args["to"] - 1, rows.pop(at))
        said["level"] = args["to"]
    else:
        check(count > 1, "A game needs at least one level.")
        gone = rows.pop(at)
        said["removed"] = {**gone, "next": "Its file stays in the project. To bring it back, use action=add with this scene and name."}
    write_list(staged, rows)
    return said


def few(count):
    return "This game has one level." if count == 1 else f"This game has {count} levels."


def playtest(sdk, project, args, folder):
    """Play the whole game in order, then say for each level how it went."""
    jobs, runs, found, played, short = game_tools.try_out(sdk, project, args, folder)
    several, rows = len(project.levels), []
    for n, (name, _, scene) in enumerate(project.levels, 1):
        here = [(job, run["levels"][n - 1]) for job, run in zip(jobs, runs) if len(run["levels"]) >= n]
        row = {"level": n, "name": name, "reached": len(here), "won": sum(run["status"] == "won" for _, run in here)}
        issues = [i for i in found if i.get("level") == n]
        if here:
            told = game_tools.summary(project.at(n), [job for job, _ in here], [run for _, run in here], issues,
                                      {style: sum(job[0] == style for job, _ in here) for style in played})
            styles = {s: {k: v for k, v in entry.items() if k != "runs"} for s, entry in told["styles"].items()}
            row.update({k: v for k, v in told.items() if v and k not in ("runs", "styles", "winnable")}, styles=styles)
        else:
            row["advice"] = [*(i["message"] for i in issues),
                             f"No run came this far. Playtest it by itself with level={n}."]
        rows.append(row)
    styles = {}
    for style in played:
        group = [run for job, run in zip(jobs, runs) if job[0] == style]
        won = [run for run in group if run["status"] == "won"]
        styles[style] = {"runs": played[style], "different": len(group), "win_rate": round(100 * len(won) / len(group)),
                         "farthest_level": max(run["level"] for run in group),
                         "seconds": game_tools.seconds(game_tools.middle([run["ticks"] for run in won or group])),
                         "score": game_tools.middle([run["score"] for run in group])}
    winnable = any(entry["win_rate"] for style, entry in styles.items() if style != "idle")
    warnings = [{"level": row["level"], **w} for row in rows for w in row.pop("warnings", [])]
    if short:
        warnings = [game_tools.short_note(short, args.get("seeds", 2)), *(w for w in warnings if w["code"] != game_tools.STOPPED)]
    advice = []
    if not winnable:
        far = max(entry["farthest_level"] for entry in styles.values())
        advice.append(f"No run won the whole game. The best one ended in level {far} of {several}. Start with its blocked, "
                      "trouble and left.")
    return {"winnable": winnable, "warnings": warnings, "advice": advice, "styles": styles, "levels": rows,
            "runs": [{"style": style, "seed": seed, "status": game_tools.outcome(run), "level": run["level"],
                      "seconds": game_tools.seconds(run["ticks"]), "score": run["score"], "digest": run["digest"], **game_tools.loss(run), **game_tools.forgotten(run)}
                     for (style, seed), run in zip(jobs, runs)]}
