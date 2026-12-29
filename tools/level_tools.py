"""The levels of a game for coding agents: change the list, and play it as a whole. PLAY.md section 14.

player.levels reads and checks the list. Project.levels holds its scenes, and Project.open chooses the one that
the other tools work on."""
import copy
import json
import os
import re

if __package__:
    from . import game_scene, game_tools, project_mcp as pm
    from .spec import check
else:
    import game_scene
    import game_tools
    import project_mcp as pm
    from spec import check

MOST = 12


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


def bare(scene):
    """The player, look and settings of a scene, and nothing else."""
    scene = copy.deepcopy(scene)
    game = scene.game or game_scene.Game()
    game.components = {i: part for i, part in game.components.items() if part["role"] == "player"}
    game.rules, game.texts, game.lamps, scene.game = [], {}, {}, game
    game.rule_ids, game.next_rule_id = [], 1
    scene.instances = [row for row in scene.instances if row["id"] in game.components]
    check(scene.instances, "Level 1 has no player to begin with. Copy a level instead, or give level 1 a player first.")
    return scene


def change(root, staged, args):
    """Apply one action to the private copy. root is the saved project, which keeps the files of removed levels."""
    game_tools.game_only(staged)
    action, count = args["action"], len(staged.levels)
    rows = [{"scene": path.relative_to(staged.root).as_posix(), "name": name or "Level 1"} for name, path, _ in staged.levels]
    needs = {"add": {"name"}, "copy": {"level", "name"}, "rename": {"level", "name"}, "move": {"level", "to"}, "remove": {"level"}}[action]
    takes = needs | {"add": {"to", "scene"}, "copy": {"to"}}.get(action, set())
    given = args.keys() & {"level", "name", "to", "scene"}
    check(needs <= given <= takes, f"{action} needs {' and '.join(sorted(needs))}"
          + (f" and can take {' and '.join(sorted(takes - needs))}" if takes - needs else "") + ".")
    if "level" in args:
        check(args["level"] <= count, few(count))
    at = args.get("level", 0) - 1
    said = {}
    if action in ("add", "copy"):
        check(count < MOST, f"A game has at most {MOST} levels.")
        if "scene" in args:
            path = args["scene"]
            check(all(row["scene"] != path for row in rows), f"{path} is a level already.")
            check(os.path.lexists(root / path), f"There is no scene {path} in this project.")
            raw = pm.read(pm.resource(root, path, ".pxs"), pm.GAME_LIMIT)
        else:
            path = new_file(root, staged, args["name"])
            raw = staged.levels[at][1].read_bytes() if action == "copy" else bare(staged.levels[0][2]).encode(gameplay=True)
        pm.Scene.parse(raw, len(staged.slots))
        target = staged.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        if action == "copy":
            pm.world_module().copy(staged.levels[at][1], target)
        to = args.get("to", count + 1)
        check(to <= count + 1, f"The new level can take place 1 to {count + 1}.")
        rows.insert(to - 1, {"scene": path, "name": args["name"]})
        said["level"] = to
        if action == "add" and "scene" not in args:
            said["next"] = (f"The new level has the player, look and settings of level 1 and nothing else. Fill it with "
                            f"project_patch level={to}, then see project_check level={to}.")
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
                      "seconds": game_tools.seconds(run["ticks"]), "score": run["score"], "digest": run["digest"], **game_tools.loss(run)}
                     for (style, seed), run in zip(jobs, runs)]}
