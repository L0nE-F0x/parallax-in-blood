"""Can something stand there, or a way run there? For games and scenes on the grid, large worlds included.

The game's own rules answer, through bin/play site: the land and its slopes, the hollow and the water of a stream, what
the scene holds and the solid scenery of a large world, all as they are at the start. See SITE.md.
"""
import math

if __package__:
    from . import ground_map, project_mcp as pm, regions as rg
else:
    import ground_map
    import project_mcp as pm
    import regions as rg

check = pm.check
PIECE = 4               # metres of a way that get one answer
MOST = 2000             # questions in one call
SHOWN = 12


def millis(*values):
    return " ".join(str(round(v * 1000)) for v in values)


def ask(sdk, project, folder, lines):
    """What the rules see at each place. A scene without a game becomes one in the private copy."""
    game = pm.game_module()
    if project.doc.get("play", "free") != "game":
        game.make_game(project)
        project.reload()
        check(project.scene.instances, "Add the first placement to this scene, so that there is something to check.")
        # A game needs a player, who is measured as a person. So nobody of the scene plays it as long as there is room for one more, far away.
        rows, far = project.scene.instances, 1850
        if len(rows) < pm.PLACEMENTS:
            corner = max(((x, z) for x in (-far, far) for z in (-far, far)), key=lambda c: min(math.hypot(p["x"] - c[0], p["z"] - c[1]) for p in rows))
            who = project.scene.next_id
            project.scene.apply([{"op": "add", "x": corner[0], "z": corner[1], "height": 2, "yaw": 0, "slot": rows[0]["slot"]}], len(project.slots))
        else:
            who = max(p["id"] for p in rows)
        project.scene.apply([{"op": "component", "id": who, "role": "player"}], len(project.slots))
        project.path.write_bytes(project.scene.encode())
        project = pm.Project(project.root)
    check(project.scene.game.settings["ground_style"] not in ("none", 5),
          "This level has no ground (ground_style none), so nothing can stand on it. Check needs another ground_style.")
    payload, _ = game.pack(sdk, project, folder)
    questions = folder / "sites.txt"
    questions.write_text("\n".join(lines) + "\n", encoding="ascii")
    rows = game.play(sdk, "site", *pm.world_module().folders(project), payload, questions).get("sites")
    check(isinstance(rows, list) and len(rows) == len(lines) and all(isinstance(r, dict) and isinstance(r.get("footprint"), dict) for r in rows),
          f"Unexpected answer of bin/play site. {pm.game_scene.REBUILD}")
    return rows


def streamed(project, ident):
    """A thing of the large world with its size, or none."""
    if not pm.world_module().exists(project):
        return None, None
    world = pm.world_module().squares(project)
    models, rows = world.index()
    key = world.where([ident], rows)[ident]
    item = next(rg.world(i, key) for i in world.read(key)[0].items if i["id"] == ident)
    size = models[item["slot"]]
    return item, [size[k] * item["height"] / 10000 for k in ("half_x", "half_z")]


def reasons(area):
    return [*(k for k in ("steep", "flooded", "outside") if area[k]), *(["blocked"] if area["blocker"] else [])]


def audit(sdk, project, args, folder):
    check(("id" in args) != ("through" in args), "Give id for a placement, or through for a way.")
    if "through" in args:
        check(not {"near", "length"} & args.keys(), "A way takes through and width.")
        return way(sdk, project, args, folder)
    ident, length, width = args["id"], args.get("length", 8), args.get("width", 2)
    item = next((dict(p) for p in project.scene.instances if p["id"] == ident), None)
    size = None
    if item is None:
        item, size = streamed(project, ident)
    check(item, "Unknown placement ID after applying the proposed operations.")
    strip = millis(length, width)
    first = f"thing {ident} {strip}" if size is None else f"plot {millis(item['x'], item['z'], *size, item['yaw'], item['height'])} {ident} {strip}"
    found = ask(sdk, project, folder, [first])[0]
    out = {"world": "grid", "seed": pm.WORLD_SEEDS["grid"], "id": ident, "length": length, "width": width, "placement": item, **found}
    if "near" in args:
        out["free"] = free(sdk, project, args, folder, item, found, strip)
    return out


def free(sdk, project, args, folder, item, found, strip):
    """The nearest places in a circle where the same thing and the strip before it are clear, in whole metres."""
    radius = args["near"]
    step = max(1, math.ceil(radius / 14))
    spots = sorted((math.hypot(x, z), x, z) for x in range(-radius, radius + 1, step) for z in range(-radius, radius + 1, step) if 0 < math.hypot(x, z) <= radius)
    lines = [f"plot {millis(item['x'] + x, item['z'] + z, found['half_x'], found['half_z'], item['yaw'], item['height'])} {item['id']} {strip}" for _, x, z in spots]
    out = []
    for (away, x, z), row in zip(spots, ask(sdk, pm.Project(project.root).open(project.level), folder, lines) if lines else []):
        if row["footprint"]["clear"] and row["approach"]["clear"]:
            out.append({"x": item["x"] + x, "z": item["z"] + z, "distance": round(away, 1), "low": row["footprint"]["low"], "high": row["footprint"]["high"]})
        if len(out) == 8:
            break
    return out


def way(sdk, project, args, folder):
    """A road, brook or path: the smooth curve through the points, as paint and stream draw it, in pieces of a few metres."""
    points, width = [tuple(p) for p in args["through"]], args.get("width", 2)
    check(all(a != b for a, b in zip(points, points[1:])), "Two points in a row are the same.")
    line = ground_map.curve(points)
    line = [p for p, before in zip(line, [None, *line]) if p != before]
    turns = [math.atan2(b[0] - a[0], b[1] - a[1]) for a, b in zip(line, line[1:])]
    # On the outer side of a bend two pieces would leave a wedge open, so both reach a little further there.
    bends = [0, *(width / 2 * math.tan(min(abs(math.remainder(b - a, math.tau)), math.pi / 2) / 2) for a, b in zip(turns, turns[1:])), 0]
    pieces, at = [], 0.0
    for (ax, az), (bx, bz), turn, first, last in zip(line, line[1:], turns, bends, bends[1:]):
        long = math.hypot(bx - ax, bz - az)
        many = math.ceil(long / PIECE)
        for n in range(many):
            low, high = long * n / many - (first if n == 0 else 0), long * (n + 1) / many + (last if n == many - 1 else 0)
            t = (low + high) / 2 / long
            pieces.append((at + long * n / many, long / many, (high - low) / 2, ax + (bx - ax) * t, az + (bz - az) * t, math.degrees(turn)))
        at += long
    check(pieces, "A way needs two points.")
    check(len(pieces) <= MOST, f"This way has {len(pieces)} pieces and {MOST} can be checked at once. Check it in parts.")
    rows = ask(sdk, project, folder, [f"plot {millis(x, z, width / 2, half, yaw, 2)} 0 0 0" for _, _, half, x, z, yaw in pieces])
    areas = [r["footprint"] for r in rows]
    trouble = []
    for (start, long, _, x, z, _), area in zip(pieces, areas):
        why, last = reasons(area), trouble[-1] if trouble else None
        if not why:
            continue
        if last and last["why"] == why and last.get("blocker", 0) == area["blocker"] and abs(last["to"] - start) < .01:
            last["to"] = start + long
            continue
        trouble.append({"from": start, "to": start + long, "x": round(x, 1), "z": round(z, 1), "why": why, **({"blocker": area["blocker"]} if area["blocker"] else {})})
    for t in trouble:
        t.update({"from": round(t["from"], 1), "to": round(t["to"], 1)})
    return {"world": "grid", "width": width, "way": {
        "length": round(at, 1), "low": min(a["low"] for a in areas), "high": max(a["high"] for a in areas),
        "grade": max(a["grade"] for a in areas), "deep": max(a["deep"] for a in areas), "clear": not trouble,
        **({"trouble": trouble[:SHOWN], "troubles": len(trouble)} if trouble else {})}}
