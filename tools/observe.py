"""Resolve an optional bin/play inspection in the project that supplied its payload."""
import hashlib
import json
import re
import tempfile
from pathlib import Path

if __package__:
    from . import game_scene, project_mcp as pm
else:
    import game_scene
    import project_mcp as pm


def _comparison(comp, last, reason, resume=None):
    pm.check(isinstance(comp, dict) and comp.get("mode") == ("resume" if resume else "plan")
             and comp.get("from") == (resume or 0)
             and type(comp.get("through")) is int and (resume or 0) <= comp["through"] <= last
             and type(comp.get("same_state")) is bool, reason)
    through = comp["through"]
    if "first_input" in comp:
        keys = comp["first_input"]
        pm.check(isinstance(keys, dict) and type(keys.get("tick")) is int and 1 <= keys["tick"] <= through
                 and isinstance(keys.get("left"), dict) and isinstance(keys.get("right"), dict), reason)
    if comp["same_state"]:
        pm.check(through == last and "first_state" not in comp and "plan_end" not in comp, reason)
    elif "first_state" in comp:
        diff = comp["first_state"]
        pm.check("plan_end" not in comp and isinstance(diff, dict) and diff.get("tick") == through
                 and isinstance(diff.get("field"), str) and "left" in diff and "right" in diff, reason)
    else:
        pm.check(comp.get("plan_end") == {"tick": through + 1, "shorter": "left" if through == last else "right"}, reason)


def _page(report, truth, start, count, seed, comparing, resume=None):
    """An old or inconsistent binary must not give the agent a different run."""
    reason = f"The inspection and replay disagree. {game_scene.REBUILD}"
    last = truth["ticks"]
    size = min(count, last - start + 1)
    rows = report.get("rows")
    pm.check(report.get("ticks") == last and report.get("digest") == truth["digest"]
             and report.get("seed") == seed and report.get("from") == start and report.get("count") == size
             and report.get("next_tick") == (start + size if start + size <= last else None)
             and isinstance(rows, list) and len(rows) == size, reason)
    if comparing or resume is not None:
        _comparison(report.get("comparison"), last, reason, resume)
        if resume is not None:
            pm.check("first_input" not in report["comparison"] and "plan_end" not in report["comparison"], reason)
    else:
        pm.check("comparison" not in report, reason)
    for tick, row in enumerate(rows, start):
        pm.check(isinstance(row, dict) and row.get("tick") == tick and isinstance(row.get("digest"), str)
                 and re.fullmatch("[0-9a-f]{16}", row["digest"])
                 and (tick != last or row["digest"] == truth["digest"])
                 and isinstance(row.get("player"), dict) and isinstance(row.get("objective"), dict), reason)
        left = row["objective"].get("left")
        pm.check(isinstance(left, list) and len(left) <= 8 and all(type(n) is int and n > 0 for n in left), reason)
        for name, cap in (("events", 32), ("contacts", 8), ("actions", 8), ("gate_changes", 8)):
            entries = row.get(name, [] if name == "gate_changes" else None)
            pm.check(isinstance(entries, list) and len(entries) <= cap and all(isinstance(r, dict) for r in entries), reason)
    return rows


def _burst_labels(game, row):
    """An emission can outlive the action row. Resolve it in this staged level."""
    if "particle_bursts" not in row:
        return
    bursts = row["particle_bursts"]
    active = bursts.get("active") if isinstance(bursts, dict) else None
    reason = f"Invalid particle layers from bin/play. {game_scene.REBUILD}"
    pm.check(isinstance(active, list) and len(active) <= 3, reason)
    presets = game_scene.tables().bursts
    for layer in active:
        index = layer.get("rule") if isinstance(layer, dict) else None
        pm.check(type(index) is int and 0 <= index < len(game.rule_ids), reason)
        rule = game.rules[index]
        pm.check(rule["action"] == "particle_burst" and 0 <= rule["value"] < len(presets)
                 and layer.get("preset") == presets[rule["value"]]
                 and type(layer.get("tick")) is int and 1 <= layer["tick"] <= row["tick"], reason)
        layer["rule_id"] = game.rule_ids[index]


def _inventory_label(game, row):
    """Match a pending price to the very same rule and level as the replay."""
    bag = row.get("inventory")
    reason = f"Invalid inventory from bin/play. {game_scene.REBUILD}"
    if "inventory" in row:
        pm.check(isinstance(bag, list) and len(bag) == 4 and all(type(n) is int and 0 <= n <= 9999 for n in bag), reason)
    if "inventory_shortage" not in row:
        return
    item = row["inventory_shortage"]
    keys = {"rule", "subject_id", "required", "have", "missing"}
    pm.check(isinstance(item, dict) and set(item) == keys | {"slot", "spends"} and bag is not None
             and all(type(item[k]) is int for k in keys) and type(item["spends"]) is bool
             and row.get("status") == "playing" and row.get("tick", 0) > 0, reason)
    index, zone, slot = item["rule"], item["subject_id"], item["slot"]
    pm.check(0 <= index < len(game.rule_ids) and zone > 0 and slot in ("A", "B", "C", "D"), reason)
    rule = game.rules[index]
    pos = "ABCD".index(slot)
    event = ("spend_" if item["spends"] else "has_") + slot.lower()
    pm.check(rule["event"] == event and rule["subject"] == zone and game.components.get(zone, {}).get("role") == "zone"
             and 1 <= item["required"] == rule["count"] <= 9999 and item["have"] == bag[pos]
             and item["missing"] == item["required"] - item["have"] > 0, reason)
    item["rule_id"] = game.rule_ids[index]
    item["label"] = game.texts.get(37 + pos, "").strip() or slot


def _scenery_labels(game, row):
    removed = row.get("removed_scenery", [])
    reason = "Invalid streamed scenery record from bin/play. " + game_scene.REBUILD
    pm.check(isinstance(removed, list) and len(removed) <= len(game.rules), reason)
    seen = set()
    for entry in removed:
        pm.check(isinstance(entry, dict) and set(entry) == {"rule", "object_id", "square"}, reason)
        index, target, square = entry["rule"], entry["object_id"], entry["square"]
        pm.check(type(index) is int and 0 <= index < len(game.rules)
                 and type(target) is int and target not in seen and isinstance(square, list)
                 and len(square) == 2 and all(type(n) is int and -32 <= n <= 31 for n in square), reason)
        rule = game.rules[index]
        pm.check(rule["action"] == "remove_scenery" and rule["object"] == target
                 and rule["value"] == game_scene.scenery_value(square), reason)
        entry["rule_id"] = game.rule_ids[index]
        seen.add(target)


def _labels(project, report, rows):
    game = project.scene.game
    names = {item["id"]: item.get("name") for item in project.scene.instances}
    clips = {s["id"]: s["name"] for s in project.sounds}

    def identify(item, key="id", label="name"):
        ident = item.get(key)
        pm.check(ident is None or type(ident) is int, f"Invalid placement ID from bin/play. {game_scene.REBUILD}")
        if name := names.get(ident):
            item[label] = name
        if key == "id" and ident in game.components:
            item["role"] = game.components[ident]["role"]

    if goal := game.texts.get(1):
        report["goal"] = goal
    if diff := report.get("comparison", {}).get("first_state"):
        identify(diff)
    targets = sorted({n for row in rows for n in row["objective"]["left"]})
    if targets:
        report["targets"] = [{"id": n} for n in targets]
        for target in report["targets"]:
            identify(target)
    for row in rows:
        row["moment"] = str(row["tick"])
        _burst_labels(game, row)
        _inventory_label(game, row)
        _scenery_labels(game, row)
        if "inventory_shortage" in row:
            identify(row["inventory_shortage"], "subject_id", "subject_name")
        identify(row["player"])
        identify(row["player"], "support_id", "support_name")
        for entry in row["contacts"] + row["events"] + row.get("gate_changes", []):
            identify(entry)
            identify(entry, "source_id", "source_name")
            identify(entry, "link_id", "link_name")
        for action in row["actions"]:
            index = action["rule"]
            pm.check(type(index) is int and 0 <= index < len(game.rule_ids), "Replay action refers to an unknown rule.")
            action["rule_id"] = game.rule_ids[index]
            identify(action, "subject_id", "subject_name")
            identify(action, "object_id", "object_name")
        for event in row["events"]:
            if event.get("cue") in project.cues:
                event["sound"] = project.cues[event["cue"]]
            if clip := clips.get(event.get("sound")):
                event["sound_name"] = clip
            if event.get("event") == "message" and event.get("text") in game.texts:
                event["message"] = game.texts[event["text"]]


def inspect_replay(sdk, project, options, payload, path, seed, truth):
    """Use the private plan and payload already made by game_tools.replay.

    The caller supplies the same staged project, including proposed edits and
    level selection. This operation accepts no save path or file from a client.
    """
    if __package__:
        from . import game_tools
    else:
        import game_tools

    worlds = pm.world_module().folders(project)
    if "card_after" in options:
        pm.check(len(project.levels) > 1 and set(options) == {"card_after"},
                 "Use inspect.card_after alone with a whole game of two or more levels.")
        pm.check(not game_tools.own_code(project), "Check cards in a data-only game.")
        return card_resume(game_tools, sdk, options["card_after"], payload, path, seed, truth, worlds)
    pm.check(len(project.levels) == 1, "Tick inspection needs one level. Supply level and replay that level alone.")
    pm.check(not game_tools.own_code(project), "Tick inspection supports data-only games. Use moments for custom code.")
    pm.nested("inspect", pm.validate, options, pm.obj({
        "from": pm.integer(0, game_tools.MAX_TICKS), "count": pm.integer(1, 8),
        "resume_at": pm.integer(1, game_tools.MAX_TICKS),
        "compare": pm.obj({"steps": pm.PLAN["properties"]["steps"]}, "steps"),
    }))
    resume = options.get("resume_at")
    start, count = options.get("from", resume or 0), options.get("count", 1)
    if resume is not None:
        pm.check("compare" not in options, "Choose either inspect.compare or inspect.resume_at.")
        pm.check(resume < truth["ticks"], f"Save before the last tick ({truth['ticks']}) so there is a continuation.")
    pm.check(start <= truth["ticks"], f"inspect.from is beyond this run. The last tick is {truth['ticks']}.")
    args = [*worlds, payload, path, "--seed", seed, "--from", start, "--count", count]
    texts = project.scene.game.texts
    if any(line.strip().startswith("[") for i, line in texts.items() if i == 1 or 6 <= i <= 31):
        args.extend(["--guidance", project.levels[0][1]])
    if "compare" in options:
        plan = options["compare"]
        pm.check(sum(step["ticks"] for step in plan["steps"]) <= game_tools.MAX_TICKS,
                 f"inspect.compare holds up to {game_tools.MAX_TICKS} ticks.")
        with tempfile.TemporaryDirectory(dir=Path(path).parent) as folder:
            other = Path(folder) / "compare.json"
            other.write_text(json.dumps(plan), encoding="ascii")
            report = game_tools.play(sdk, "inspect", *args, "--compare", other)
    elif resume is not None:
        # A new temporary path for each request. Never open a creator's save.
        with tempfile.TemporaryDirectory(dir=Path(path).parent) as folder:
            checkpoint = Path(folder) / "check.pxsave"
            fresh = game_tools.play(sdk, "replay", *worlds, payload, path, "--seed", seed, "--save-at", resume, "--state", checkpoint)
            pm.check(fresh.get("digest") == truth["digest"] and fresh.get("ticks") == truth["ticks"],
                     "The checkpoint run did not match the original replay.")
            data = pm.read(checkpoint, 1 << 20)
            pm.check(data.startswith(b"PXSAVE02") and len(data) > 40, "Expected a single-level checkpoint.")
            report = game_tools.play(sdk, "inspect", *args, "--resume", checkpoint)
            report["checkpoint"] = {"tick": resume, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    else:
        report = game_tools.play(sdk, "inspect", *args)
    rows = _page(report, truth, start, count, seed, "compare" in options, resume)
    _labels(project, report, rows)
    return report


def card_resume(game_tools, sdk, after, payload, path, seed, truth, worlds=()):
    """Check the checkpoint an ordinary player makes before dismissing a card."""
    rows = truth["levels"]
    pm.check(type(after) is int and 1 <= after < len(rows) and rows[after - 1]["status"] == "won",
             f"No card after level {after} on this run. Ended in level {truth['level']} ({truth['status']}).")
    level = after + 1
    with tempfile.TemporaryDirectory(dir=Path(path).parent) as tmp:
        checkpoint = Path(tmp) / "transition.pxsave"
        fresh = game_tools.play(sdk, "replay", *worlds, payload, path, "--seed", seed, "--trace", game_tools.MAX_TICKS,
                                "--save-at", f"{level}-0", "--state", checkpoint)
        data = pm.read(checkpoint, 1 << 20)
        pm.check(data.startswith(b"PXSAVE03") and len(data) > 184, "Expected a multilevel checkpoint.")
        resumed = game_tools.play(sdk, "replay", *worlds, payload, path, "--trace", game_tools.MAX_TICKS, "--resume", checkpoint)
    totals = ("level", "ticks", "score", "digest", "status", "health", "lives")
    pm.check(all(truth[k] == fresh[k] for k in totals), "The checkpoint replay changed. Rebuild and replay again.")
    initial = fresh["levels"][0]["trace"][0]["digest"]
    before = fresh["levels"][after]["trace"][0]["digest"]
    restored = resumed["levels"][0]["trace"][0]["digest"]
    entry = fresh["levels"][after]["entry"]
    same = (before == restored and entry == resumed["levels"][0]["entry"] and all(resumed[k] == truth[k] for k in totals)
            and len(resumed["levels"]) == len(rows) - after and all(
                a["digest"] == b["digest"] for a, b in zip(rows[after:], resumed["levels"])))
    return {"moments": [f"{after}-card", f"{level}-0", "end"],
            "checkpoint": {"level": level, "tick": 0, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                           "entry": entry, "initial": initial, "digest": before, "restored": restored,
                           "prior_score": min(4_000_000_000, sum(row["score"] for row in rows[:after])),
                           "prior_ticks": sum(row["ticks"] for row in rows[:after])},
            "comparison": {"mode": "card", "same_state": same, "through": resumed["ticks"],
                           "end": truth["digest"], "after": resumed["digest"]}}
