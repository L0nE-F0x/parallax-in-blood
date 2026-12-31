"""Resolve an optional bin/play inspection in the project that supplied its payload."""
import hashlib
import json
import math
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
        for name, cap in (("events", 32), ("contacts", 8), ("actions", 8), ("gate_changes", 8), ("collisions", 8)):
            entries = row.get(name, [] if name in ("gate_changes", "collisions") else None)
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


def _effect_labels(game, row):
    """The same for effects of the author's own, which also say what found no room."""
    if "effects" not in row:
        return
    found, reason = row["effects"], f"Invalid effects from bin/play. {game_scene.REBUILD}"
    active = found.get("active") if isinstance(found, dict) else None
    pm.check(isinstance(active, list) and len(active) <= 12
             and all(type(found.get(k)) is int and found[k] >= 0 for k in ("added", "particles", "budget", "dropped", "asked_in_all", "dropped_in_all", "cleared")), reason)
    for one in active:
        index = one.get("rule") if isinstance(one, dict) else None
        pm.check(type(index) is int and 0 <= index < len(game.rule_ids) and game.rules[index]["action"] == "particle_burst", reason)
        one["rule_id"] = game.rule_ids[index]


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


def _offer_labels(game, row, identify):
    """What can be bought or chosen on the next tick, with the author's words."""
    reason = f"Invalid offer from bin/play. {game_scene.REBUILD}"
    offers = row.get("offers", [])
    pm.check(isinstance(offers, list) and len(offers) <= 31, reason)
    for item in offers:
        keys = {"pick", "rule", "subject_id", "state"}
        paid = keys | {"slot", "price", "missing"}
        pm.check(isinstance(item, dict) and set(item) in (keys, paid) and all(type(item[k]) is int for k in set(item) - {"state", "slot"})
                 and 1 <= item["pick"] <= 31 and 0 <= item["rule"] < len(game.rule_ids)
                 and item["state"] in ("ready", "short", "taken", "no_use", "away"), reason)
        rule = game.rules[item["rule"]]
        pm.check(rule["event"] in game_scene.OFFER_EVENTS and rule["subject"] == item["subject_id"]
                 and (rule["event"] in game_scene.PAID_EVENTS) == ("slot" in item)
                 and item.get("price", 0) == rule["count"], reason)
        item["rule_id"] = game.rule_ids[item["rule"]]
        item["label"] = game.texts.get(rule["text"], "")
        if item["subject_id"]:
            identify(item, "subject_id", "subject_name")
    for event in row["events"]:
        if event.get("event") == "buy":
            pm.check(type(event.get("rule")) is int and 0 <= event["rule"] < len(game.rule_ids), reason)
            event["rule_id"] = game.rule_ids[event["rule"]]


def _scenery_labels(game, row):
    removed = row.get("removed_scenery", [])
    reason = "Invalid streamed scenery record from bin/play. " + game_scene.REBUILD
    pm.check(isinstance(removed, list) and len(removed) <= 128, reason)
    seen = set()
    for entry in removed:
        pm.check(isinstance(entry, dict) and set(entry) == {"rule", "object_id", "square"}, reason)
        index, target, square = entry["rule"], entry["object_id"], entry["square"]
        # Rule null: an earlier level that shares this world removed it.
        pm.check((index is None or type(index) is int and 0 <= index < len(game.rules))
                 and type(target) is int and target not in seen and isinstance(square, list)
                 and len(square) == 2 and all(type(n) is int and -32 <= n <= 31 for n in square), reason)
        seen.add(target)
        if index is None:
            continue
        rule = game.rules[index]
        pm.check(rule["action"] == "remove_scenery" and rule["object"] == target
                 and rule["value"] == game_scene.scenery_value(square), reason)
        entry["rule_id"] = game.rule_ids[index]


def _trail_labels(game, row, identify):
    """Attach scene labels only to evidence from the same staged simulation."""
    reason = "Invalid collision or gate evidence from bin/play. " + game_scene.REBUILD
    collisions = row.get("collisions", [])
    for hit in collisions:
        pm.check(type(hit.get("id")) is int and hit["id"] > 0 and isinstance(hit.get("role"), str)
                 and type(hit.get("streamed", False)) is bool
                 and all(type(hit.get(d)) in (float, int) and math.isfinite(hit[d]) for d in ("push_x", "push_z")), reason)
        if not hit.get("streamed"):
            identify(hit)
            identify(hit, "source_id", "source_name")
    if "trail" not in row:
        pm.check(not collisions, reason)
        return
    trail = row["trail"]
    pm.check(isinstance(trail, dict) and type(trail.get("id")) is int and trail["id"] > 0
             and trail.get("kind") in ("solid", "door", "goal"), reason)
    number, kind = trail["id"], trail["kind"]
    if not trail.get("streamed"):
        identify(trail)
    if kind == "goal":
        pm.check(any(t.get("id") == number and t.get("role") == "goal" and t.get("goal_open") is False
                     for t in row["contacts"]) and type(trail.get("open_after")) is bool, reason)
        trail["hint"] = ("Opened after contact this tick." if trail["open_after"] else
                         "Goal closed. Check objective.left and the remaining requirements.")
    else:
        at = next((i for i, hit in enumerate(collisions) if hit["id"] == number
                   and hit.get("streamed", False) == trail.get("streamed", False)), None)
        pm.check(at is not None, reason)
        trail["collision"] = at
    if kind == "door":
        pm.check(trail.get("role") == "door" and collisions[at]["role"] == "door"
                 and all(type(trail.get(k)) is bool for k in ("open_at_contact", "open_after", "solid_after"))
                 and type(trail.get("ready")) is int and type(trail.get("linked")) is int
                 and 0 <= trail["ready"] <= trail["linked"] <= 128
                 and isinstance(trail.get("hint"), str) and len(trail["hint"]) <= 120, reason)
        for group in ("links", "zones", "rules"):
            entries = trail.get(group)
            pm.check(isinstance(entries, list) and len(entries) <= 8 and all(isinstance(v, dict) for v in entries), reason)
        pm.check(len(trail["links"]) == min(8, trail["linked"]), reason)
        for key, roles in (("links", ("key", "switch")), ("zones", ("zone",))):
            for link in trail[key]:
                who = link.get("id")
                pm.check(type(who) is int and who in game.components and game.components[who]["role"] in roles
                         and game.components[who]["link"] == number, reason)
                if key == "links":
                    pm.check(type(link.get("ready")) is bool and type(link.get("visible")) is bool, reason)
                identify(link)
        for rule in trail["rules"]:
            index = rule.get("rule")
            pm.check(type(index) is int and 0 <= index < len(game.rule_ids), reason)
            spec = game.rules[index]
            pm.check(spec["object"] == number and spec["action"] in ("open", "close")
                     and all(rule.get(k) == spec[k] for k in ("action", "event", "count"))
                     and rule.get("phase" if spec["event"] == "phase" else "subject_id", 0) == spec["subject"]
                     and type(rule.get("times")) is int and rule["times"] >= 0, reason)
            rule["rule_id"] = game.rule_ids[index]
            identify(rule, "subject_id", "subject_name")
        trail["links_more"] = trail["linked"] - len(trail["links"])
    elif kind == "solid":
        trail["hint"] = "Solid contact. Check the position and collision shape."
    # Indices point into this row only. A cue request does not prove audibility.
    related = {number, *(v["id"] for v in trail.get("links", [])), *(v["id"] for v in trail.get("zones", []))}
    trail["cue_events"] = [i for i, event in enumerate(row["events"]) if event.get("id") in related and "cue" in event]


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

    if "first_gate" in report:
        gate = report["first_gate"]
        reason = "Invalid first gate from bin/play. " + game_scene.REBUILD
        pm.check(isinstance(gate, dict) and type(gate.get("tick")) is int and 1 <= gate["tick"] <= report["ticks"]
                 and type(gate.get("id")) is int and gate.get("role") in ("door", "goal")
                 and game.components.get(gate["id"], {}).get("role") == gate["role"], reason)
        identify(gate)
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
        game_scene.check_story(row, inspect=True)
        row["moment"] = str(row["tick"])
        if "guide" in row["objective"]:
            guide = row["objective"]["guide"]
            reason = f"Invalid objective guide from bin/play. {game_scene.REBUILD}"
            pm.check(isinstance(guide, dict) and set(guide) == {"id", "source"}
                     and type(guide["id"]) is int and 0 < guide["id"] < 2147483647
                     and type(guide["source"]) is int and guide["source"] in game.components, reason)
            identify(guide, "source")
            guide["role"] = game.components[guide["source"]]["role"]
        _trail_labels(game, row, identify)
        _burst_labels(game, row)
        _effect_labels(game, row)
        _inventory_label(game, row)
        _scenery_labels(game, row)
        if "inventory_shortage" in row:
            identify(row["inventory_shortage"], "subject_id", "subject_name")
        _offer_labels(game, row, identify)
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


PAIR_LIMIT = 4096


def browser_pair(sdk, project, payload, plan, seed, native, request, reply):
    """Only a differing tick needs a save. Ask Blood to validate it and decode the field.
    Neither the scratch bytes nor the digest arrays are part of the public result.
    """
    if __package__:
        from . import game_tools
    else:
        import game_tools

    reason = "The browser comparison does not match the requested run. " + game_scene.REBUILD
    pm.check(isinstance(reply, dict) and isinstance(reply.get("rows"), list)
             and isinstance(reply.get("pair"), dict), reason)
    report = reply["pair"]
    tick, first = report.get("through"), report.get("first_input_tick")
    end = min(PAIR_LIMIT, native["through"])
    pm.check(type(tick) is int and 0 <= tick <= end and "first_input_tick" in report
             and (first is None or type(first) is int and 1 <= first <= tick)
             and all(isinstance(report.get(k), str) and re.fullmatch("[a-f0-9]{16}", report[k])
                     for k in ("left_digest", "right_digest")), reason)
    marks = request["marks"]
    left, right = report["left_digest"], report["right_digest"]
    at = 16 * tick
    side = ("left" if left != marks["left"][at:at+16] else
            "right" if right != marks["right"][at:at+16] else None)
    pm.check(side == report.get("host_mismatch") and (side or tick == end), reason)
    expected = native.get("first_input", {}).get("tick")
    expected = expected if expected and expected <= tick else None
    result = dict(through=tick, first_input_tick=first, left_digest=left, right_digest=right,
                  matches_native=side is None and first == expected,
                  limited=tick == PAIR_LIMIT and tick < native["through"])
    if side:
        result["host_mismatch"] = side
    if side or left != right:
        # If the same plan drifted between hosts, compare that plan with the
        # browser. Otherwise compare the first plan with the browser's second.
        data = reply.get("snapshot")
        pm.check(isinstance(data, bytes) and data.startswith(b"PXSAVE02") and 40 < len(data) <= 1 << 20, reason)
        with tempfile.TemporaryDirectory(dir=Path(plan).parent) as folder:
            save = Path(folder) / "comparison.pxsave"
            save.write_bytes(data)
            source = plan
            if side == "right":
                source = Path(folder) / "alternate.json"
                source.write_text(json.dumps(request["alternate"]), encoding="ascii")
            worlds = pm.world_module().folders(project)
            loaded = game_tools.act(sdk, project, "inspect", *worlds, payload, source, "--seed", seed, "--resume", save)
        comp = loaded.get("comparison", {})
        delta = comp.get("first_state") if isinstance(comp, dict) else None
        pm.check(isinstance(delta, dict) and comp.get("mode") == "resume" and comp.get("from") == tick
                 and comp.get("through") == tick and delta.get("tick") == tick and isinstance(delta.get("field"), str)
                 and delta.get("left_digest") == marks[side or "left"][at:at+16]
                 and delta.get("right_digest") == (left if side == "left" else right), reason)
        _labels(project, loaded, [])
        result["first_state"] = delta
        if not side:
            pm.check(delta == native.get("first_state"), reason)
    else:
        pm.check("snapshot" not in reply and (result["limited"] or "first_state" not in native), reason)
    if not result["matches_native"]:
        result["warning"] = "The same recording differs across hosts. Check the build, controls and seed before editing the scene."
    native["browser"] = result
    return reply["rows"]


def inspect_replay(sdk, project, options, payload, path, seed, truth, *, pair=None):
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
        return card_resume(game_tools, sdk, project, options["card_after"], payload, path, seed, truth, worlds)
    pm.check(len(project.levels) == 1, "Tick inspection needs one level. Supply level and replay that level alone.")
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
            marks = ["--marks", PAIR_LIMIT] if pair is not None else []
            report = game_tools.act(sdk, project, "inspect", *args, "--compare", other, *marks)
    elif resume is not None:
        # A new temporary path for each request. Never open a creator's save.
        with tempfile.TemporaryDirectory(dir=Path(path).parent) as folder:
            checkpoint = Path(folder) / "check.pxsave"
            fresh = game_tools.act(sdk, project, "replay", *worlds, payload, path, "--seed", seed, "--save-at", resume, "--state", checkpoint)
            pm.check(fresh.get("digest") == truth["digest"] and fresh.get("ticks") == truth["ticks"],
                     "The checkpoint run did not match the original replay.")
            data = pm.read(checkpoint, 1 << 20)
            pm.check(data.startswith(b"PXSAVE02") and len(data) > 40, "Expected a single-level checkpoint.")
            report = game_tools.act(sdk, project, "inspect", *args, "--resume", checkpoint)
            report["checkpoint"] = {"tick": resume, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    else:
        report = game_tools.act(sdk, project, "inspect", *args)
    rows = _page(report, truth, start, count, seed, "compare" in options, resume)
    if pair is not None:
        comp = report["comparison"]
        marks = comp.pop("marks", {})
        width = 16 * (min(PAIR_LIMIT, comp["through"]) + 1)
        pm.check(isinstance(marks, dict) and set(marks) == {"left", "right"}
                 and all(isinstance(s, str) and len(s) == width and re.fullmatch("[a-f0-9]+", s) for s in marks.values()),
                 "The comparison lacks its native tick digests. " + game_scene.REBUILD)
        pair.update(alternate=options["compare"], marks=marks)
    _labels(project, report, rows)
    return report


def card_resume(game_tools, sdk, project, after, payload, path, seed, truth, worlds=()):
    """Check the checkpoint an ordinary player makes before dismissing a card."""
    rows = truth["levels"]
    pm.check(type(after) is int and 1 <= after < len(rows) and rows[after - 1]["status"] == "won",
             f"No card after level {after} on this run. Ended in level {truth['level']} ({truth['status']}).")
    level = after + 1
    prior_score = min(4_000_000_000, sum(row["score"] for row in rows[:after]))
    prior_ticks = sum(row["ticks"] for row in rows[:after])
    custom = game_tools.own_code(project)
    with tempfile.TemporaryDirectory(dir=Path(path).parent) as tmp:
        checkpoint = Path(tmp) / "transition.pxsave"
        fresh = game_tools.act(sdk, project, "replay", *worlds, payload, path, "--seed", seed, "--trace", game_tools.MAX_TICKS,
                                "--save-at", f"{level}-0", "--state", checkpoint)
        data = pm.read(checkpoint, 1 << 20)
        # The level card is the next scene at tick zero, after its begin hook.
        # Verify the requested boundary before the runtime validates the entire save.
        formats = (b"PXSAVE05",) if custom else (b"PXSAVE03", b"PXSAVE04")
        pm.check(len(data) > 184 and data[:8] in formats and
                 tuple(int.from_bytes(data[i:i+4], "little") for i in (40, 44, 48)) == (level, prior_ticks, prior_score),
                 "The checkpoint does not match the level card. Rebuild and replay again.")
        resumed = game_tools.act(sdk, project, "replay", *worlds, payload, path, "--trace", game_tools.MAX_TICKS, "--resume", checkpoint)
    totals = ("level", "ticks", "score", "digest", "status", "health", "lives")
    pm.check(all(truth[k] == fresh[k] for k in totals), "The checkpoint replay changed. Rebuild and replay again.")
    pm.check(len(fresh.get("levels", [])) == len(rows) and resumed.get("levels")
             and all(row.get("level") == n and row.get("trace") and row["trace"][0].get("tick") == 0
                     for n, row in [(1, fresh["levels"][0]), (level, fresh["levels"][after]), (level, resumed["levels"][0])]),
             "A checked level did not start at tick zero. Rebuild and replay again.")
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
                           "format": data[:8].decode("ascii"), "prior_score": prior_score, "prior_ticks": prior_ticks},
            "comparison": {"mode": "card", "same_state": same, "through": resumed["ticks"],
                           "end": truth["digest"], "after": resumed["digest"]}}
