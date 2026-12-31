"""Exercise the public character tools and joint matrices on both players.

make bin/character bin/cast_view
python3 -IB tools/test_rig.py [NEW_EVIDENCE_DIRECTORY]
"""
from array import array
import json
from math import acos, asin, degrees, dist, sqrt
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from character import _chunks, encode, make_character
from rigs import handoff, relay, stairs, step, traverse

CLI = ROOT / "bin/character"


def run(*args, fail=False):
    result = subprocess.run([CLI, *map(str, args)], stdout=subprocess.PIPE, timeout=15)
    doc = json.loads(result.stdout)
    assert result.returncode == int(fail) and doc["ok"] is not fail, doc
    if fail:
        assert doc["reason"]
    return doc


def compare_files(source, pinned, clip):
    old, data = _chunks(source.read_bytes())
    new, tail = _chunks(pinned.read_bytes())
    assert tail[8:].startswith(data[8:])  # Preserve every original buffer byte.
    for name, value in old.items():
        if name in ("accessors", "bufferViews"):
            assert new[name][:len(value)] == value
        elif name == "animations":
            assert len(new[name]) == len(value)
            for i, animation in enumerate(value):
                edited = new[name][i]
                if i != clip:
                    assert animation == edited
                else:
                    assert edited["name"] == animation["name"]
                    assert edited["samplers"][:len(animation["samplers"])] == animation["samplers"]
                    for channel in animation["channels"]:
                        if channel["target"]["path"] != "rotation":
                            assert channel in edited["channels"]
        elif name != "buffers":
            assert value == new[name]


def played_frames(path, script, count=241, seconds=2.0):
    """Read each 120 Hz pose after runtime compression and interpolation."""
    packed = path.with_suffix(".pxc")
    rig = run("pack", path, packed)
    assert rig["states"]["attack"]["seconds"] == seconds
    native = path.with_suffix(".native")
    web = path.with_suffix(".browser")
    subprocess.run([ROOT / "bin/cast_view", "poses", packed, script, native], check=True, timeout=15)
    subprocess.run(["node", ROOT / "browser/skin/check_rig.mjs", path, script, web], check=True, timeout=15)
    a, b = [array("f", f.read_bytes()) for f in (native, web)]
    stride = 12 * rig["joints"]
    assert len(a) == len(b) == count * stride
    gap = max(abs(x-y) for x, y in zip(a, b))
    assert gap < 3e-5, gap
    rest = run("rig", path)
    assert len(rest["palette"]) == rig["joints"]
    return rest, stride, a, b, gap


def check_bend(at, contact):
    """A flipped joint bends away from the pole even with perfect tip error."""
    def dot(u, v):
        return sum(x*y for x, y in zip(u, v))

    root, joint, tip = contact["chain"]
    for t in range(contact["start"], contact["end"]+1):
        origin = at(root, t)
        axis, bend, pole = [[x-y for x, y in zip(pt, origin)] for pt in
                            (at(tip, t), at(joint, t), contact["pole"])]
        assert dot(bend, pole)*dot(axis, axis) > dot(bend, axis)*dot(pole, axis), (joint, t)
    return max(dist(at(joint, t), at(joint, t-1)) for t in range(1, 241))


def exercise_players(path, script, mapped=None):
    rest, stride, a, b, gap = played_frames(path, script)
    low, high = rest["bounds"]["min"], rest["bounds"]["max"]
    mid = [(low[0]+high[0])*.5, low[1], (low[2]+high[2])*.5]
    height = high[1]-low[1]
    palette = {j["node"]: j for j in rest["palette"]}
    positions = {j["id"]: j["position"] for j in rest["nodes"]}
    rows = {}
    for player, frames in (("desktop", a), ("browser", b)):
        def at(node, tick, sole=None):
            # A rest-space point carried by this runtime palette matrix.
            # The first idle key is the unmodified bind pose, with no yaw.
            if mapped is not None:
                node = mapped[node]
            entry = palette[node]
            p = positions[node].copy()
            if sole is not None:
                p[1] -= .088
                p[2] += sole
            p.append(1)
            i = stride*tick + entry["id"]*12
            return [mid[r]+height*sum(frames[i+r*4+k]*v for k, v in enumerate(p)) for r in range(3)]

        errors = []
        changes = []
        for contact in step.PLAN["contacts"]:
            end = contact["chain"][-1]
            times = range(contact["start"], contact["end"]+1)
            errors.append(max(dist(at(end, t), contact["target"]) for t in times))
            assert errors[-1] < .0005, (player, end, errors)
            changes.append(check_bend(at, contact))
        assert max(changes) < .05, changes
        sole_drift = 0.0
        clearance = 1.0
        for node, start, end in ((10, 64, 176), (11, 0, 240)):
            for offset in (-.081, .203):
                first = at(node, start, offset)
                for tick in range(241):
                    pos = at(node, tick, offset)
                    floor = .185 if pos[2] >= .242 else 0
                    clearance = min(clearance, pos[1]-floor)
                    if start <= tick <= end:
                        sole_drift = max(sole_drift, dist(first, pos))
        assert sole_drift < .001 and clearance > -.001, (sole_drift, clearance)
        rows[player] = dict(max_m=errors, sole_drift_m=sole_drift, min_clearance_m=clearance,
                            max_bend_step_m=max(changes))
    return dict(height_m=height, ticks=241, matrix_gap=gap, **rows)


def exercise_limit(source, folder):
    # A rail beyond full extension should produce a straight arm and
    # measurable residual. The ankle and other wrist must not move for it.
    wrist = step.PLAN["contacts"][2]
    far = dict(wrist, target=[.299, 1.212, 1.05])
    plan = folder / "limit.json"
    if not plan.exists():
        plan.write_text(json.dumps(dict(step.PLAN, contacts=[*step.PLAN["contacts"][:2], far])))
    asset = folder / f"{source.stem}-limit.glb"
    result = run("pin", source, plan, asset)
    row = result["contacts"][2]
    assert row["unreachable"] == row["samples"] == 133 and row["after_max_m"] > .25
    solved = run("rig", asset, 1, 120)
    shoulder, elbow, end = (next(j for j in solved["nodes"] if j["id"] == n) for n in far["chain"])
    length = elbow["length"] + end["length"]
    assert abs(dist(shoulder["position"], end["position"]) - length) < 1e-5
    gap = dist(end["position"], far["target"])
    assert abs(dist(shoulder["position"], far["target"]) - length - gap) < 1e-5
    run("pack", asset, asset.with_suffix(".pxc"))
    return dict(report=result, residual_tick120_m=gap)


def exercise_suits(folder):
    step.write(folder)
    script = folder / "poses.txt"
    script.write_text("".join(f"1\n2 5 {t} 0 1.5\n" for t in range(241)))
    for name in step.SUITS:
        source = folder / f"{name}.glb"
        pinned = folder / f"{name}-plus.glb"
        data = source.read_bytes()
        result = run("pin", source, folder / "step.json", pinned)
        assert source.read_bytes() == data
        compare_files(source, pinned, 1)
        assert result["schema"] == 1 and result["ticks"] == 240
        assert len(result["contacts"]) == 3
        for c in result["contacts"]:
            assert c["before_max_m"] > .05 and c["after_max_m"] < 1e-5 and c["unreachable"] == 0
        assert run("rig", source, 0, 84) == run("rig", pinned, 0, 84)
        run("pack", source, source.with_suffix(".pxc"))
        metrics = exercise_players(pinned, script)
        limit = exercise_limit(source, folder)
        record = dict(bake=result, players=metrics, limit=limit)
        (folder / f"{name}.json").write_text(json.dumps(record, indent=2) + "\n")
        print(name, json.dumps(metrics), "reach limit", limit["residual_tick120_m"])


def check_basis(source, target, baked, mapped, clip):
    """Independent scene-space check for Copper's translation-only bind pose."""
    def nodes(asset, *selection):
        return {row["id"]: row for row in run("rig", asset, *selection)["nodes"]}

    def rotate(m, vector):
        return [sum(m[i+j*4]*v for j, v in enumerate(vector)) for i in range(3)]

    before, rest = nodes(source), nodes(target)
    angle_gap, position_gap = 0, 0
    for t in (0, 16, 32, 54, 64, 120, 151, 176, 208, 236, 240):
        original, transferred = nodes(source, 1, t), nodes(baked, clip, t)
        expected = {0: [0, 0, 0]}
        for node, row in original.items():
            if node not in mapped:
                continue
            dest = mapped[node]
            start, actual = rest[dest], transferred[dest]
            ancestor = row["parent"]
            offset = [p-q for p, q in zip(start["position"], rest[start["parent"]]["position"])]
            delta = rotate(original[ancestor]["matrix"], offset)
            expected[node] = [p+q for p, q in zip(expected[ancestor], delta)]
            if node == 2:
                for i, p in enumerate(row["position"]):
                    expected[node][i] += .9*(p-before[node]["position"][i])
            position_gap = max(position_gap, dist(expected[node], actual["position"]))
            for at in (0, 4, 8):
                axis = rotate(row["matrix"], start["matrix"][at:at+3])
                angle_gap = max(angle_gap, dist(axis, actual["matrix"][at:at+3]) / start["scale"][at//4])
    assert max(angle_gap, position_gap) < 2e-5, (angle_gap, position_gap)
    return dict(max_axis_gap=angle_gap, max_position_gap_m=position_gap)


def reject_bad_transfers(source, target, valid, mapped):
    with TemporaryDirectory() as temp:
        path = Path(temp)
        spec, other, out = [path / f for f in ("test.json", "other.glb", "new.glb")]

        def refuse(plan, reason, src=source, dest=target):
            spec.write_text(json.dumps(plan))
            info = run("retarget", src, dest, spec, out, fail=True)
            assert reason in info["reason"] and not out.exists(), info

        pairs = valid["pairs"]
        refuse(dict(valid, pairs=pairs + [pairs[0]]), "appears twice")
        refuse(dict(valid, pairs=[dict(pairs[0], target=pairs[1]["target"]), *pairs[1:]]), "appears twice")
        refuse(dict(valid, pairs=[dict(p, target=mapped[8 if p["source"] == 6 else 6]) if p["source"] in (6, 8)
                                  else p for p in pairs]), "Incompatible parent")
        refuse(dict(valid, pairs=[dict(pairs[0], translation_scale=1000)]), "target metres")
        refuse(dict(valid, pairs=[dict(pairs[0], target=10000)]), "outside")
        refuse(dict(valid, pairs=[]), "at least one")
        refuse(dict(valid, clip=3), "No source")
        refuse(dict(valid, name="idle"), "already has")
        refuse(dict(valid, state="fade"), "Select idle")
        refuse(dict(valid, pairs=pairs[:1]), "No selected")

        doc, tail = _chunks(target.read_bytes())
        doc["nodes"][mapped[17]]["name"] = doc["nodes"][mapped[16]]["name"]
        other.write_bytes(encode(doc, tail))
        match = run("map", source, other)
        assert 17 in match["unmatched"] and match["ambiguous"][0]["source"] == [16]
        assert set(match["ambiguous"][0]["target"]) == {mapped[16], mapped[17]}
        assert not any(p["source"] in (16, 17) for p in match["pairs"])
        doc["animations"] *= 128
        other.write_bytes(encode(doc, tail))
        refuse(valid, "128 animations", dest=other)

        doc, tail = _chunks(source.read_bytes())
        hips = next(c for c in doc["animations"][1]["channels"] if c["target"]["node"] == 2)
        hips["target"]["path"] = "scale"
        other.write_bytes(encode(doc, tail))
        refuse(valid, "animates scale", src=other)

        doc, tail = _chunks(target.read_bytes())
        doc["nodes"][mapped[12]]["scale"] = [1, 1.05, 1]
        other.write_bytes(encode(doc, tail))
        refuse(valid, "scaled parent", dest=other)
        # A skin-only GLB with no preexisting animation tables or metadata.
        del doc["nodes"][mapped[12]]["scale"], doc["asset"]["extras"], doc["animations"]
        other.write_bytes(encode(doc, tail))
        spec.write_text(json.dumps(dict(valid, name="Wave")))
        row = run("retarget", source, other, spec, out)
        assert row["target_clip"] == 0
        states = run("inspect", out)["states"]
        assert states["attack"]["clip"] == "Wave" and states["cheer"]["clip"] is None


def exercise_relay(folder):
    source, target, baked, solved = (folder / (name + ".glb") for name in
                                      ("Copper", "Relay", "Relay-transfer", "Relay-plus"))
    target.write_bytes(relay.build())
    orig, dest = source.read_bytes(), target.read_bytes()
    suggested = run("map", source, target)
    (folder / "map.json").write_text(json.dumps(suggested, indent=2) + "\n")
    assert not suggested["ambiguous"] and suggested["unmatched"] == [0]
    pairs = suggested["pairs"]
    mapped = {p["source"]: p["target"] for p in pairs}
    assert mapped == {i: (i+7) % 21 for i in range(1, 20)}
    assert suggested["target_clips"] == [{"id": 0, "name": "idle"}]
    next(p for p in pairs if p["source"] == 2)["translation_scale"] = .9
    transfer = dict(schema=1, state="attack", clip=1, name="Step transfer", pairs=pairs)
    plan = folder / "transfer.json"
    plan.write_text(json.dumps(transfer, indent=2) + "\n")
    reject_bad_transfers(source, target, transfer, mapped)
    run("retarget", source, target, plan, target, fail=True)
    report = run("retarget", source, target, plan, baked)
    assert report["source_clip"] == 1 and report["target_clip"] == 1 and report["ticks"] == 240
    assert report["ignored_tracks"] == 0 and len(report["tracks"]) == 12
    assert source.read_bytes() == orig and target.read_bytes() == dest
    before, raw = _chunks(dest)
    after, data = _chunks(baked.read_bytes())
    assert data[8:].startswith(raw[8:])
    for field in ("nodes", "meshes", "skins", "materials", "scenes"):
        assert before[field] == after[field]
    before["asset"]["extras"]["parallax"]["clips"]["attack"] = "Step transfer"
    assert before["asset"] == after["asset"] and before["animations"] == after["animations"][:1]
    assert run("inspect", baked)["states"]["attack"]["clip"] == "Step transfer"
    basis = check_basis(source, target, baked, mapped, report["target_clip"])
    contacts = [dict(c, chain=[mapped[n] for n in c["chain"]]) for c in step.PLAN["contacts"]]
    pin = folder / "relay-step.json"
    pin.write_text(json.dumps(dict(step.PLAN, contacts=contacts, clip=report["target_clip"]), indent=2) + "\n")
    result = run("pin", baked, pin, solved)
    assert all(c["unreachable"] == 0 and c["after_max_m"] < 1e-5 for c in result["contacts"])
    metrics = exercise_players(solved, folder / "poses.txt", mapped)
    for asset in (target, baked):
        run("pack", asset, asset.with_suffix(".pxc"))
    record = dict(transfer=report, basis=basis, bake=result, players=metrics)
    (folder / "Relay.json").write_text(json.dumps(record, indent=2) + "\n")
    print("Relay", json.dumps(basis), json.dumps(metrics))


def contact_errors(path, script, feet, hands, grips):
    """Measure against the rigid rail's played transform, including rotation."""
    rest, stride, desktop, browser, gap = played_frames(path, script)
    low, high = rest["bounds"]["min"], rest["bounds"]["max"]
    mid = [(low[0]+high[0])*.5, low[1], (low[2]+high[2])*.5]
    height = high[1]-low[1]
    palette = {j["node"]: j for j in rest["palette"]}
    rows = {}
    for player, frames in (("desktop", desktop), ("browser", browser)):
        def at(node, tick, offset=(0, 0, 0)):
            # Each skin has translation-only inverse binds. Its rotated
            # scene root is already accounted for by the played palette.
            entry = palette[node]
            p = [offset[k]-entry["inverse_bind"][12+k] for k in range(3)] + [1]
            i = stride*tick + entry["id"]*12
            return [mid[r]+height*sum(frames[i+r*4+k]*v for k, v in enumerate(p)) for r in range(3)]

        changes = [check_bend(at, contact) for contact in feet+hands]
        assert max(changes) < .05, changes
        def basis(node, tick):
            centre = at(node, tick)
            axes = []
            for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
                pt = at(node, tick, v)
                length = dist(pt, centre)
                axes.append([(x-y)/length for x, y in zip(pt, centre)])
            return axes

        def relative_axes(tip, rail, tick):
            # Independent of the baker's quaternions. Runtime matrices can
            # contract during interpolation, so compare normalized axes.
            frame = basis(rail, tick)
            return [[sum(x*y for x, y in zip(u, v)) for v in frame] for u in basis(tip, tick)]

        ankle, sole, wrist, angles, palms = [], [], [], [], []
        for leg in feet:
            tip = leg["chain"][-1]
            ankle.append(max(dist(at(tip, t), leg["target"]) for t in range(241)))
            for offset in ((0, -.088, -.081), (0, -.088, .203)):
                first = at(tip, 0, offset)
                sole.append(max(dist(first, at(tip, t, offset)) for t in range(241)))
        for index, arm in enumerate(hands):
            misses, bends = [], []
            tip, rail = arm["chain"][-1], arm["follow"]
            start = relative_axes(tip, rail, arm["start"])
            samples = []
            for t in range(arm["start"], arm["end"]+1):
                a, b, c = [at(n, t) for n in arm["chain"]]
                misses.append(dist(c, at(rail, t, handoff.socket(index))))
                palm = at(tip, t, grips[index]["grip"])
                error = dist(palm, at(rail, t, handoff.handle(index)))
                axes = relative_axes(tip, rail, t)
                drift = max(degrees(2*asin(min(1, dist(x, y)*.5))) for x, y in zip(start, axes))
                samples.append(dict(tick=t, wrist_m=misses[-1], palm_m=error, axis_deg=drift))
                cosine = sum((y-x)*(z-y) for x, y, z in zip(a, b, c))/(dist(a, b)*dist(b, c))
                bends.append(degrees(acos(cosine)))
            wrist.append(max(misses))
            angles.append([min(bends), max(bends)])
            palms.append(dict(node=tip, palm_max_m=max(r["palm_m"] for r in samples),
                              axis_max_deg=max(r["axis_deg"] for r in samples), samples=samples))
            measured = palms[-1]["palm_max_m"] if "grip" in arm else wrist[-1]
            assert abs(measured-arm["after_max_m"]) < .0005, (player, measured)
            if "grip" in arm:
                assert wrist[-1] < .0005, (player, wrist)
            assert dist(angles[-1], arm["observed_bend_deg"]) < .1, (player, angles)
        assert max(ankle + sole) < .0005, (player, ankle, sole)
        rows[player] = dict(ankle_max_m=ankle, sole_drift_m=max(sole), wrist_max_m=wrist,
                            bend_deg=angles, max_bend_step_m=max(changes), palms=palms)
    return dict(ticks=241, matrix_gap=gap, **rows)


def reject_bad_contacts(source, plan):
    data = source.read_bytes()
    first, second = plan["contacts"]
    rail = first["follow"]
    with TemporaryDirectory() as temp:
        other, spec, out = [Path(temp) / f for f in ("other.glb", "plan.json", "out.glb")]

        def refuse(contact, message, model=source):
            spec.write_text(json.dumps(dict(plan, contacts=[contact, second])))
            row = run("pin", model, spec, out, fail=True)
            assert message in row["reason"] and not out.exists(), row

        doc, tail = _chunks(data)
        grip = doc["nodes"][second["chain"][-1]]["children"][0]
        for node in (first["chain"][0], grip):
            refuse(dict(first, follow=node), "depends on a pinned chain")
        refuse(dict(first, follow=99999), "outside")
        refuse({**{k: v for k, v in first.items() if k != "follow"}, "grip": [0, 0, 0]}, "needs an independent follow")
        refuse(dict(first, grip=[0, 10001, 0]), "10000")
        for bounds in ([85, 70], [0, 181], [-1, 120], [180, 180]):
            refuse(dict(first, bend_deg=bounds), "bend_deg")
        for scale in ([1, 2, 1], [-1, 1, 1]):
            doc["nodes"][rail]["scale"] = scale
            other.write_bytes(encode(doc, tail))
            refuse(first, "uniform positive scale", other)
        del doc["nodes"][rail]["scale"]
        tip = first["chain"][-1]
        doc["nodes"][tip]["scale"] = [1, 1, 1.5]
        other.write_bytes(encode(doc, tail))
        refuse(dict(first, grip=[0, 0, 0]), f"Grip node {tip}", other)
        del doc["nodes"][tip]["scale"]
        next(c for c in doc["animations"][1]["channels"] if c["target"] ==
             {"node": rail, "path": "translation"})["target"]["path"] = "scale"
        other.write_bytes(encode(doc, tail))
        refuse(first, "animated scale", other)
        assert source.read_bytes() == data


def exercise_handoff(folder):
    report = handoff.generate(folder, run)
    grip = folder / "Handoff-grip.glb"
    source, stance, held, limit = (folder / f"Handoff{suffix}.glb" for suffix in ("", "-feet", "-held", "-limit"))
    compare_files(source, stance, 1)
    for asset in (held, limit, grip):
        compare_files(stance, asset, 1)
    reject_bad_contacts(stance, json.loads((folder / "handoff-held.json").read_text()))
    feet, hands, stops = [report[k]["contacts"] for k in ("feet", "hands", "limit")]
    assert len(feet) == 4 and len(hands) == len(stops) == 2
    assert all(c["after_max_m"] < 1e-5 and c["limited"] == c["unreachable"] == 0 for c in feet+hands)
    assert all(c["follow"] is None and c["target_travel_m"] == 0 for c in feet)
    assert all(c["target_travel_m"] > .35 and c["before_max_m"] > .1 for c in hands)
    assert hands[0]["end"] - hands[1]["start"] + 1 == 25
    for arm in stops:
        assert arm["unreachable"] == arm["limited"] == arm["samples"] == 101
        assert arm["after_max_m"] > .12 and dist(arm["observed_bend_deg"], [128, 128]) < 1e-4
    grips = report["grip"]["contacts"]
    for arm in grips:
        assert arm["after_max_m"] < 1e-5 and arm["after_max_deg"] < .001 and not arm["unreachable"]
        assert arm["start"] <= arm["worst_angle_tick"] <= arm["end"]
    for model, contacts in ((held, hands), (limit, stops), (grip, grips)):
        stats = contact_errors(model, folder / "poses.txt", feet, contacts, grips)
        report[model.stem] = stats
        for player in ("desktop", "browser"):
            for palm in stats[player]["palms"]:
                if model == held:
                    # A good wrist position still leaves measurable palm drift.
                    assert palm["palm_max_m"] > .002 and palm["axis_max_deg"] > 5, palm
                if model == grip:
                    assert palm["palm_max_m"] < .0005 and palm["axis_max_deg"] < .1, palm
                print(model.stem, player, {k: v for k, v in palm.items() if k != "samples"})
    (folder / "Handoff.json").write_text(json.dumps(report, indent=2) + "\n")


def exercise_rejections(folder):
    model, plan = folder / "Copper.glb", folder / "step.json"
    with TemporaryDirectory() as sub:
        sub = Path(sub)
        out, alias = sub / "preserve", sub / "alias"
        out.write_bytes(b"keep")
        alias.symlink_to(out)
        for occupied in (model, out, alias, sub):
            original = occupied.read_bytes() if occupied.is_file() else None
            run("pin", model, plan, occupied, fail=True)
            assert original is None or original == occupied.read_bytes()
        assert alias.is_symlink()
        dangling = sub / "dangling"
        dangling.symlink_to(sub / "missing")
        run("pin", model, plan, dangling, fail=True)
        assert dangling.is_symlink() and not dangling.exists()
        linked = sub / "model"
        linked.symlink_to(model)
        run("rig", linked, fail=True)
        run("pin", linked, plan, sub / "new", fail=True)
        run("pin", model, alias, sub / "new", fail=True)
        for size in (16*1024+1, 32*1024*1024+1):
            with (sub / "huge").open("wb") as f:
                f.truncate(size)
            if size < 20000:
                run("pin", model, sub / "huge", sub / "new", fail=True)
            else:
                run("rig", sub / "huge", fail=True)
                run("pin", sub / "huge", plan, sub / "new", fail=True)
        bad = sub / "bad.json"
        for payload in ("{}", "[]", "[", plan.read_text()+"x", plan.read_text().replace("16", "17")):
            bad.write_text(payload)
            run("pin", model, bad, sub / "new", fail=True)
        assert not (sub / "new").exists()
        # Two concurrent clients requesting the same path produce one winner.
        jobs = [subprocess.Popen([CLI, "pin", model, plan, sub / "new"], stdout=subprocess.PIPE) for _ in range(2)]
        wins = [json.loads(job.communicate(timeout=15)[0])["ok"] for job in jobs]
        assert sum(wins) == 1 and sorted(job.returncode for job in jobs) == [0, 1]
        assert (sub / "new").read_bytes() == (folder / "Copper-plus.glb").read_bytes()


def regressions(folder):
    # A walk with a scaled Blender root and an independent four-legged rig.
    spec = {"schema": 1, "clip": 1, "contacts": [
        {"chain": [2, 1, 0], "target": [.12, .13, .03], "pole": [.12, .3, 1],
         "start": 6, "end": 68, "blend": 6}]}
    plan = folder / "walk.json"
    plan.write_text(json.dumps(spec))
    model, pinned = ROOT / "tools/rigs/tinker.glb", folder / "walk.glb"
    result = run("pin", model, plan, pinned)
    compare_files(model, pinned, 1)
    row = result["contacts"][0]
    assert row["unreachable"] == 0 and row["after_max_m"] < 1e-5 < row["before_max_m"]
    print("Tinker walk", json.dumps(row))
    animal = folder / "cub.glb"
    animal.write_bytes(make_character("quadruped")[0])
    assert len(run("rig", animal, 1, 8)["palette"]) >= 10


def exercise_stairs(folder):
    stairs.write(folder)
    script = folder / "idle-climb-idle.txt"
    # The host enters and leaves the one-shot through its normal cross-fades.
    rows = [(0, t) for t in range(24)] + [(5, t) for t in range(240)] + [(0, t) for t in range(24)]
    script.write_text("".join(f"1\n2 {clip} {t} 0 1.5\n" for clip, t in rows))
    for name in stairs.PEOPLE:
        source, plan = folder / f"{name}.glb", folder / f"{name}-plan.json"
        model = folder / f"{name}-up.glb"
        report = run("pin", source, plan, model)
        compare_files(source, model, 1)
        contacts = report["contacts"]
        assert len(contacts) == 6
        assert max(c["before_max_m"] for c in contacts) > .025
        assert all(c["after_max_m"] < .00001 and not c["unreachable"] for c in contacts)

        rest, stride, native, web, gap = played_frames(model, script, count=len(rows))
        palette = {j["node"]: j for j in rest["palette"]}
        # Posed frames are normalized to the first idle sample in both casts.
        bounds = run("rig", model, 0, 0)["bounds"]
        low, high = bounds["min"], bounds["max"]
        center = [(low[0]+high[0])*.5, low[1], (low[2]+high[2])*.5]
        height = high[1]-low[1]
        metrics = dict(height_m=height, matrix_gap=gap, frames=len(rows))
        for host, frames in (("native", native), ("web", web)):
            def at(node, tick, sole=None):
                bone = palette[node]
                point = [-v for v in bone["inverse_bind"][12:15]]+[1]
                if sole is not None:
                    point[1] = 0
                    point[2] += sole*stairs.SCALE
                start = (tick+24)*stride + bone["id"]*12
                return [center[r]+height*sum(frames[start+r*4+k]*v for k, v in enumerate(point)) for r in range(3)]

            errors = []
            drift, clearance, peak = 0, 1, 0
            for hold in contacts:
                tip = hold["chain"][-1]
                times = range(hold["start"], hold["end"]+1)
                errors.append(max(dist(at(tip, t), hold["target"]) for t in times))
                check_bend(at, hold)
                for offset in (-.036, .084):
                    first = at(tip, hold["start"], offset)
                    drift = max(drift, max(dist(first, at(tip, t, offset)) for t in times))
            for node in (8, 9, 10, 11):
                peak = max(peak, max(dist(at(node, t-1), at(node, t)) for t in range(-23, 264)))
            for tip, side in ((10, "L"), (11, "R")):
                rise = stairs.TREADS[side][2] * stairs.SCALE
                for offset in (-.036, .084):
                    for tick in range(-24, 264):
                        _, y, z = at(tip, tick, offset)
                        floor = rise if z >= stairs.FRONT * stairs.SCALE else 0
                        clearance = min(clearance, y-floor)
            metrics[host] = dict(max_m=errors, sole_drift_m=drift, min_clearance_m=clearance, peak_step_m=peak)
            assert max(errors) < .001 and drift < .001 and clearance > -.001 and peak < .065, (name, metrics)
        (folder / f"{name}.json").write_text(json.dumps(dict(bake=report, players=metrics), indent=2)+"\n")
        print(name, json.dumps(metrics))


def exercise_traverse(folder):
    traverse.write(folder)
    ticks = traverse.TICKS
    script = folder / "idle-traverse-idle.txt"
    rows = [(0, t) for t in range(24)] + [(5, t) for t in range(ticks)] + [(0, t) for t in range(24)]
    script.write_text("".join(f"1\n2 {state} {t} 0 1.5\n" for state, t in rows))
    for name in ("Copper", "Tern"):
        source, out = folder / f"{name}.glb", folder / f"{name}-up.glb"
        transfer = None
        if name == "Tern":
            # The shorter suit starts with idle only. Reuse Copper's finished
            # clip, including its leg rotations, before solving for Tern.
            transfer = run("retarget", folder / "Copper-up.glb", folder / "Tern-idle.glb",
                           folder / "transfer.json", source)
            assert transfer["target_clip"] == 1 and not transfer["ignored_tracks"]
        original = source.read_bytes()
        report = run("pin", source, folder / "route.json", out)
        assert source.read_bytes() == original and report["ticks"] == ticks
        compare_files(source, out, 1)
        holds = report["contacts"]
        swings = [c["swing"] for c in holds if "swing" in c]
        assert len(holds) == 10 and len(swings) == 8
        assert sum(c["samples"] for c in holds + swings) == 2 * (ticks + 1)
        assert max(c["before_max_m"] for c in holds) > .02
        worst = max(holds, key=lambda c: c["before_max_m"])
        assert worst["start"] <= worst["before_worst_tick"] <= worst["end"]
        pose = run("rig", source, 1, worst["before_worst_tick"])
        foot = next(n for n in pose["nodes"] if n["id"] == worst["chain"][-1])
        assert abs(dist(foot["position"], worst["target"]) - worst["before_max_m"]) < 1e-5
        assert all(c["after_max_m"] < 1e-5 and not c["unreachable"] and not c["limited"]
                   for c in holds + swings)
        rest, stride, a, b, gap = played_frames(out, script, len(rows), ticks / 120)
        palette = {j["node"]: j for j in rest["palette"]}
        lo, hi = rest["bounds"]["min"], rest["bounds"]["max"]
        center = [(lo[0]+hi[0])*.5, lo[1], (lo[2]+hi[2])*.5]
        height = hi[1]-lo[1]
        played = dict(height_m=height, matrix_gap=gap, frames=len(rows))
        for host, frames in (("desktop", a), ("browser", b)):
            def at(node, tick, sole=None):
                bone = palette[node]
                p = [-v for v in bone["inverse_bind"][12:15]] + [1]
                if sole is not None:
                    p[1] -= .088
                    p[2] += sole
                start = (tick+24)*stride + bone["id"]*12
                return [center[r]+height*sum(frames[start+r*4+k]*v for k, v in enumerate(p)) for r in range(3)]

            error, drift, lift_error, clearance, peak = 0, 0, 0, 1, 0
            for c in holds:
                tip = c["chain"][-1]
                check_bend(at, c)
                times = range(c["start"], c["end"]+1)
                error = max(error, max(dist(at(tip, t), c["target"]) for t in times))
                for offset in (-.081, .203):
                    foot = at(tip, c["start"], offset)
                    drift = max(drift, max(dist(foot, at(tip, t, offset)) for t in times))
                if "swing" in c:
                    swing = c["swing"]
                    t = swing["landing_tick"]
                    target = next(h["target"] for h in holds if h["start"] == t and h["chain"] == c["chain"])
                    middle = [(x+y)*.5 for x, y in zip(target, c["target"])]
                    middle[1] = max(target[1], c["target"][1]) + swing["lift_m"]
                    lift_error = max(lift_error, dist(at(tip, (c["end"]+t)//2), middle))
            for tick in range(-23, ticks+24):
                for tip in (10, 11):
                    for offset in (-.081, .203):
                        _, y, z = at(tip, tick, offset)
                        level = sum(z >= traverse.FRONT + i*traverse.RUN for i in range(3))
                        clearance = min(clearance, y - traverse.TOPS[level])
                for node in (8, 9, 10, 11):
                    peak = max(peak, dist(at(node, tick-1), at(node, tick)))
            played[host] = dict(hold_max_m=error, sole_drift_m=drift, apex_error_m=lift_error,
                                min_clearance_m=clearance, peak_step_m=peak)
            assert max(error, drift, lift_error, -clearance) < .001 and peak < .052, (name, played)
        record = dict(transfer=transfer, bake=report, players=played)
        (folder / f"{name}.json").write_text(json.dumps(record, indent=2)+"\n")
        print(name, "traverse", json.dumps(played))


def exercise_reach(folder):
    """Hands on points that an arm can reach, read back from the finished file by its own forward pass."""
    folder.mkdir(parents=True, exist_ok=True)
    dice, worst, count = Random(17), 0.0, 0
    for name, sizes in (("usual", {}), ("lanky", {"arms": 1.6, "legs": 0.7}), ("stout", {"arms": 0.7, "width": 1.5, "head": 1.4})):
        source = folder / f"{name}.glb"
        source.write_bytes(make_character(kind="humanoid", name=name, proportions=sizes)[0])
        for clip, ticks, holds in ((0, 384, 8), (1, 96, 4)):
            contacts, slot = [], ticks // holds
            for k in range(holds):
                start, end = k*slot + 5, (k + 1)*slot - 5
                poses = [{n["name"]: n for n in run("rig", source, clip, t)["nodes"]} for t in range(start, end + 1, 4)]
                for side in "LR":
                    chain = [poses[0][n + side] for n in ("arm", "fore", "hand")]
                    long = sum(dist(a["position"], b["position"]) for a, b in zip(chain, chain[1:]))
                    # In front and to the side of the shoulder, at 30 to 90 % of the arm in every tick of the hold.
                    for _ in range(500):
                        way = [(0.2 + dice.random())*(1 if side == "L" else -1), dice.uniform(-1, 1), dice.uniform(-0.2, 1)]
                        size = dice.uniform(0.4, 0.85)*long/sqrt(sum(v*v for v in way))
                        target = [a + b*size for a, b in zip(chain[0]["position"], way)]
                        if all(0.3*long < dist(p["arm" + side]["position"], target) < 0.9*long for p in poses):
                            break
                    else:
                        raise AssertionError((name, clip, k, "no point stays within reach"))
                    pole = [chain[0]["position"][0]*1.5, chain[0]["position"][1] - long, -2*long]
                    contacts.append(dict(chain=[n["id"] for n in chain], target=target, pole=pole, start=start, end=end, blend=4))
            plan, out = folder / f"{name}-{clip}.json", folder / f"{name}-{clip}.glb"
            plan.write_text(json.dumps(dict(schema=1, clip=clip, contacts=contacts)))
            report = run("pin", source, plan, out)
            for c, r in zip(contacts, report["contacts"]):
                assert r["unreachable"] == 0 and r["after_max_m"] < 0.001, (name, clip, r)
                nodes = {n["id"]: n["position"] for n in run("rig", out, clip, (c["start"] + c["end"])//2)["nodes"]}
                worst, count = max(worst, dist(nodes[c["chain"][2]], c["target"]), r["after_max_m"]), count + 1
    assert worst < 0.001, worst
    print(f"reach {count} hand targets, worst error {worst*1000:.4f} mm on characters about 1 m tall")


def check(folder):
    exercise_suits(folder)
    exercise_reach(folder / "reach")
    exercise_stairs(folder / "stairs")
    exercise_traverse(folder / "traverse")
    exercise_relay(folder)
    exercise_handoff(folder)
    exercise_rejections(folder)
    regressions(folder)
    print("Rig checks passed")


if __name__ == "__main__":
    with TemporaryDirectory() as temporary:
        check(Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else Path(temporary) / "fixtures")
