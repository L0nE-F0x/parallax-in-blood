"""Exercise the public masked motion operation and compare two casts.

make bin/character bin/cast_view
python3 -IB tests/layer/check.py [NEW_DIRECTORY]
"""
from bisect import bisect_right
import json
from math import acos, degrees, dist, hypot, sin
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(HERE)]
from character import _chunks, encode
from character_mesh import qinv, qmul
from rigs import step
from test_rig import played_frames, run
import surveyor


def normalized(q):
    return tuple(v/hypot(*q) for v in q)


def blend(a, b, weight):
    cosine = sum(x*y for x, y in zip(a, b))
    if cosine < 0:
        b = tuple(-x for x in b)
    angle = acos(min(1, abs(cosine)))
    if angle < 1e-7:
        return a
    return normalized(tuple(sin((1-weight)*angle)*x + sin(weight*angle)*y for x, y in zip(a, b)))


def local_rotations(doc, binary, clip):
    """Read fixture float32 keys independently of either player."""
    def data(index, fmt):
        accessor = doc["accessors"][index]
        view = doc["bufferViews"][accessor["bufferView"]]
        at = 8+view["byteOffset"]+accessor.get("byteOffset", 0)
        n = accessor["count"]*struct.calcsize(fmt)
        return list(struct.iter_unpack(fmt, binary[at:at+n]))

    animation = doc["animations"][clip]
    curves = {}
    for channel in animation["channels"]:
        if channel["target"]["path"] == "rotation":
            sampler = animation["samplers"][channel["sampler"]]
            times = [v for v, in data(sampler["input"], "<f")]
            keys = [normalized(q) for q in data(sampler["output"], "<4f")]
            curves[channel["target"]["node"]] = (times, keys, sampler.get("interpolation", "LINEAR"))

    def sample(node, t):
        if node not in curves:
            return doc["nodes"][node].get("rotation", (0, 0, 0, 1))
        times, keys, mode = curves[node]
        i = bisect_right(times, t)-1
        if i < 0:
            return keys[0]
        if i == len(times)-1 or mode == "STEP":
            return keys[i]
        assert mode == "LINEAR"
        return blend(keys[i], keys[i+1], (t-times[i])/(times[i+1]-times[i]))

    return sample


def verify_keys(source, output, plan, result, source_offset=0):
    old, binary = _chunks(source.read_bytes())
    new, tail = _chunks(output.read_bytes())
    assert tail[8:].startswith(binary[8:])
    assert old["animations"] == new["animations"][:-1]
    for name in ("accessors", "bufferViews"):
        assert new[name][:len(old[name])] == old[name]
    for name in ("meshes", "skins", "nodes", "materials", "scenes"):
        assert new[name] == old[name]
    old["asset"]["extras"]["parallax"]["clips"][plan["state"]] = plan["name"]
    assert new["asset"] == old["asset"]
    base, overlay = old["animations"][1:3]
    target = new["animations"][result["target_clip"]]
    assert target["samplers"][:len(base["samplers"])] == base["samplers"]
    for index, channel in enumerate(base["channels"]):
        key = channel["target"]
        if key["node"] not in plan["nodes"] or key["path"] != "rotation":
            assert target["channels"][index] == channel

    # Check all 241 local quaternion keys, including a noncommuting
    # reference pose, nonzero clip origins, held samples and blend ramps.
    rest = local_rotations(old, binary, 1)
    motion = local_rotations(old, binary, 2)
    baked = local_rotations(new, tail, result["target_clip"])
    start, end = plan.get("start", 0), plan.get("end", 240)
    ramp = plan.get("blend", 0)
    gap = 0
    assert [row["node"] for row in result["tracks"]] == plan["nodes"]
    for row in result["tracks"]:
        node = row["node"]
        key = {"path": "rotation", "node": node}
        assert target["channels"][row["target_channel"]]["target"] == key
        assert overlay["channels"][row["source_channel"]]["target"] == key
        if row["base_channel"] is None:
            assert all(c["target"] != key for c in base["channels"])
        else:
            assert base["channels"][row["base_channel"]]["target"] == key
        peak = 0
        for tick in range(241):
            t = tick/120
            a = rest(node, t)
            expected = a
            if start <= tick <= end:
                weight = plan.get("weight", 1)
                if ramp:
                    v = min(1, (tick-start)/ramp, (end-tick)/ramp)
                    weight *= v*v*(3-2*v)
                b = motion(node, source_offset + (tick-start)/(end-start))
                if plan.get("mode", "add") == "add":
                    b = qmul(a, qmul(qinv(motion(node, source_offset)), b))
                expected = blend(a, b, weight)
            q = baked(node, t)
            peak = max(peak, 2*degrees(acos(min(1, abs(sum(x*y for x, y in zip(a, q)))))))
            gap = max(gap, min(dist(expected, q), dist(expected, tuple(-v for v in q))))
        assert abs(peak-row["peak_deg"]) < .002, (node, peak, row)
    assert gap < 5e-6, gap
    return gap


def verify_playback(source, output, script, report):
    rest, stride, a, b, gap = played_frames(source, script)
    new, size, c, d, other = played_frames(output, script)
    assert new["palette"] == rest["palette"] and stride == size
    low, high = rest["bounds"]["min"], rest["bounds"]["max"]
    center = [(low[0]+high[0])*.5, low[1], (low[2]+high[2])*.5]
    height = high[1]-low[1]
    matrix = {p["node"]: p for p in rest["palette"]}
    affected = set(report["affected_nodes"])
    assert affected == {5, 13, 15, 17, 19, 20, 21, 22, 23}
    rows = {}
    for host, before, after in (("native", a, c), ("browser", b, d)):
        def point(frames, node, tick):
            row = matrix[node]
            offset = stride*tick+12*row["id"]
            p = [-v for v in row["inverse_bind"][12:15]]+[1]
            return [center[r]+height*sum(frames[offset+4*r+k]*v for k, v in enumerate(p)) for r in range(3)]

        for node, slot in matrix.items():
            if node not in affected:
                for tick in range(241):
                    i = stride*tick+12*slot["id"]
                    assert before[i:i+12] == after[i:i+12], (host, tick, node)
        errors = {}
        for hold in step.PLAN["contacts"]:
            tip = hold["chain"][-1]
            errors[tip] = max(dist(point(after, tip, t), hold["target"]) for t in range(hold["start"], hold["end"]+1))
        raised = max(dist(point(before, 17, t), point(after, 17, t)) for t in range(241))
        assert max(errors.values()) < .0005 and raised > .60, (host, errors, raised)
        rows[host] = dict(unchanged_joints=len(set(matrix)-affected), anchor_error_m=errors, wrist_travel_delta_m=raised)
    return dict(ticks=241, matrix_gap=max(gap, other), **rows)


def exercise(name, folder):
    raw, plan = surveyor.build(name)
    model, source, output = [folder / f"{name}{tag}.glb" for tag in ("", "-base", "-layer")]
    model.write_bytes(raw)
    run("pin", model, folder / "steps.json", source)
    original = source.read_bytes()
    spec = folder / f"{name}-mask.json"
    spec.write_text(json.dumps(plan, indent=2)+"\n")
    preview = run("layer", source, spec)
    assert not output.exists() and preview["dry_run"]
    assert run("layer", source, spec) == preview
    result = run("layer", source, spec, output)
    assert result == dict(preview, dry_run=False) and output.stat().st_size == result["bytes"]
    assert result["base"] == 1 and result["source_clip"] == 2 and result["target_clip"] == 3
    assert result["ticks"] == 240 and result["source_ticks"] == 120 and result["hz"] == 120
    assert [row["node"] for row in result["protected"]] == plan["protect"]
    assert all(row["drift_m"] == row["max_matrix_delta"] == 0 for row in result["protected"])
    assert all(row["peak_deg"] > 5 for row in result["tracks"])
    assert all(run("inspect", path)["states"]["cheer"]["clip"] == "cheer" for path in (source, output))
    assert run("inspect", output)["states"]["attack"]["clip"] == plan["name"]
    assert original == source.read_bytes()
    metric = verify_keys(source, output, plan, result)
    players = verify_playback(source, output, folder / "poses.txt", result)
    details = dict(bake=result, cast=players, max_quaternion_gap=metric)
    (folder / f"{name}.json").write_text(json.dumps(details, indent=2)+"\n")
    print(name, json.dumps(players), "quaternion error", metric)
    return source, plan


def accessor_data(doc, index):
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    return 8+view["byteOffset"]+acc.get("byteOffset", 0), acc["count"]


def shift_input(doc, binary, bias, speed):
    overlay = {row["input"] for row in doc["animations"][2]["samplers"]}
    assert not any(row["input"] in overlay for clip in doc["animations"][:2] for row in clip["samplers"])
    for index in overlay:
        at, count = accessor_data(doc, index)
        for k in range(count):
            value, = struct.unpack_from("<f", binary, at+4*k)
            struct.pack_into("<f", binary, at+4*k, bias+speed*value)
        for key in ("min", "max"):
            bounds = doc["accessors"][index][key]
            bounds[0] = bias+speed*bounds[0]


def check_channels(source, plan):
    assert run("rig", source)["channels"] == []
    doc, binary = _chunks(source.read_bytes())
    for index, clip in enumerate(doc["animations"]):
        expected = []
        for i, channel in enumerate(clip["channels"]):
            sampler = clip["samplers"][channel["sampler"]]
            expected.append(dict(id=i, **channel["target"], interpolation=sampler.get("interpolation", "LINEAR"),
                                 keys=doc["accessors"][sampler["input"]]["count"]))
        assert run("rig", source, index, 0)["channels"] == expected

    with TemporaryDirectory() as temp:
        tmp = Path(temp)
        model, spec = tmp / "test.glb", tmp / "plan.json"
        spec.write_text(json.dumps(plan))
        # A node-less channel gets no player track. The following channel
        # IDs still count its position in the author's GLB.
        for clip in doc["animations"][1:]:
            clip["channels"].insert(0, dict(sampler=0, target=dict(path="translation")))
        model.write_bytes(encode(doc, binary))
        rows = run("rig", model, 2, 0)["channels"]
        assert rows[0]["id"] == 1
        report = run("layer", model, spec)
        assert report["tracks"][0]["source_channel"] == 2
        assert report["tracks"][0]["target_channel"] == 3

        # Three typed tracks at each of 1024 nodes. Share the sampler
        # data so the file stays small even at the channel-count limit.
        doc["scenes"][0]["nodes"].extend(range(len(doc["nodes"]), 1024))
        doc["nodes"] += [{} for _ in range(1024-len(doc["nodes"]))]
        doc["animations"][2]["channels"] = [
            dict(sampler=int(path == "rotation"), target=dict(node=i, path=path))
            for i in range(1024) for path in ("translation", "rotation", "scale")]
        model.write_bytes(encode(doc, binary))
        sample = run("rig", model, 2, 0)
        rows = sample["channels"]
        assert len(rows) == 3072 and rows[-1]["id"] == 3071 and rows[-1]["node"] == 1023
        size = len(json.dumps(rows, separators=(",", ":")).encode())
        assert size < 295*1024
        print("3072-channel report", size, "bytes of channel data")


def exercise_variants(source):
    default = dict(schema=1, base=1, clip=2, state="attack", name="Quiet glance", nodes=[5, 20])
    with TemporaryDirectory() as temp:
        tmp = Path(temp)
        spec, out, copy = tmp / "look.json", tmp / "look.glb", tmp / "copy.glb"
        spec.write_text(json.dumps(default))
        result = run("layer", source, spec, out)
        assert run("layer", source, spec, copy) == result
        assert out.read_bytes() == copy.read_bytes()
        assert [result[k] for k in ("mode", "start", "end", "weight", "blend", "protected")] == ["add", 0, 240, 1, 0, []]
        verify_keys(source, out, default, result)

        # Non-zero source origin and held keys with sign discontinuities.
        # The receiving clip still runs on its original 0 to 2 s timeline.
        old, raw = _chunks(source.read_bytes())
        binary = bytearray(raw)
        shift_input(old, binary, 3.0, 1.0)
        clip = old["animations"][2]
        for channel in clip["channels"]:
            if channel["target"]["path"] == "rotation":
                sampler = clip["samplers"][channel["sampler"]]
                sampler["interpolation"] = "STEP"
                at, count = accessor_data(old, sampler["output"])
                for k in range(1, count, 2):
                    q = struct.unpack_from("<4f", binary, at+16*k)
                    struct.pack_into("<4f", binary, at+16*k, *(-v for v in q))
        stepped, partial = tmp / "step.glb", tmp / "partial.glb"
        stepped.write_bytes(encode(old, bytes(binary)))
        replace = dict(default, mode="replace", weight=.375, start=12, end=228, blend=38, name='A "wave"')
        spec.write_text(json.dumps(replace))
        result = run("layer", stepped, spec, partial)
        verify_keys(stepped, partial, replace, result, source_offset=3.0)

        # A second edit can consume the first result and preserve its mask.
        spec.write_text(json.dumps(dict(default, base=3, nodes=[13], name="Add right arm")))
        result = run("layer", out, spec, tmp / "nested.glb")
        assert result["base"] == 3 and result["target_clip"] == 4
        doc, _ = _chunks((tmp / "nested.glb").read_bytes())
        prior = doc["animations"][3]
        for index, row in enumerate(prior["channels"]):
            if row["target"]["node"] != 13:
                assert doc["animations"][4]["channels"][index] == row


def reject_bad_layers(source, plan):
    original = source.read_bytes()
    with TemporaryDirectory() as temp:
        tmp = Path(temp)
        spec, out, other = tmp / "plan", tmp / "out", tmp / "other"

        def reject(payload, reason=None, model=source):
            spec.write_text(payload if isinstance(payload, str) else json.dumps(payload))
            failed = run("layer", model, spec, out, fail=True)
            assert not out.exists() and (not reason or reason in failed["reason"]), (payload, failed)
            return failed

        for overrides in (
            dict(schema=2), dict(clip=1), dict(clip=99), dict(base=-1), dict(nodes=[]),
            dict(nodes=[5, 5]), dict(nodes=list(range(33))), dict(nodes=[5, "13"]), dict(nodes=[999]),
            dict(protect=[16, 16]), dict(protect=[999]), dict(protect="wristL"), dict(mode="average"),
            dict(weight=0), dict(weight=2), dict(weight="all"), dict(start=216), dict(end=241),
            dict(start=99, end=97), dict(start=0, end=240, blend=121), dict(blend=97),
            dict(name="idle"), dict(name=" "), dict(name="\n"), dict(name="é"*65),
            dict(state="whatever"), dict(extra=True),
        ):
            reject(dict(plan, **overrides))
        for key in plan:
            reject(dict(plan, **{key: None}))
        for payload in ("{", "[]", " " * 16385, json.dumps(plan)+"{}", '{"name":"twice",'+json.dumps(plan)[1:]):
            reject(payload)
        reject({k: v for k, v in plan.items() if k != "nodes"})
        reject(dict(plan, nodes=[0], protect=[]))
        reject(dict(plan, nodes=[1], protect=[]), "root")
        reject(dict(plan, protect=[21]), "Protected node 21")
        reject(dict(plan, nodes=[10], protect=[]), "no rotation channel")
        reject(dict(plan, start=0, end=1, blend=0), "No visible rotation")

        doc, binary = _chunks(original)
        doc["nodes"][5]["children"].append(len(doc["nodes"]))
        doc["nodes"].append(dict(name="Collision stone"))
        other.write_bytes(encode(doc, binary))
        reject(plan, "collision node", other)
        doc, binary = _chunks(original)
        doc["nodes"][5]["scale"] = [1, 1.2, 1]
        other.write_bytes(encode(doc, binary))
        reject(plan, "scaled", other)
        del doc["nodes"][5]["scale"]
        for index in (1, 2):
            channel = doc["animations"][index]["channels"][0]
            channel["target"]["path"] = "scale"
            other.write_bytes(encode(doc, binary))
            reject(plan, "animates scale", other)
            channel["target"]["path"] = "translation"

        data = bytearray(binary)
        shift_input(doc, data, 0.0, 11.0)
        other.write_bytes(encode(doc, bytes(data)))
        reject(plan, "1200 ticks", other)
        doc, binary = _chunks(original)
        data = bytearray(binary)
        head = doc["animations"][2]["samplers"][1]
        at, count = accessor_data(doc, head["output"])
        assert count > 5
        data[at+16*5:at+16*6] = bytes(16)
        other.write_bytes(encode(doc, bytes(data)))
        reject(plan, "Invalid rotation", other)
        doc["animations"].extend(dict(doc["animations"][0], name=f"Extra{i}") for i in range(125))
        other.write_bytes(encode(doc, binary))
        reject(plan, "128 animations", other)

        spec.write_text(json.dumps(plan))
        other.write_bytes(b"keep")
        alias = tmp / "alias"
        alias.symlink_to(other)
        for existing in (source, spec, other, alias):
            value = existing.read_bytes()
            run("layer", source, spec, existing, fail=True)
            assert value == existing.read_bytes()
        linked = tmp / "linked"
        linked.symlink_to(source)
        run("layer", linked, spec, out, fail=True)
        assert not out.exists() and alias.is_symlink() and original == source.read_bytes()


def imported_clips(folder):
    # Blender exports. Tinker has centimetre bones and near-constant
    # scale keys. The manta uses cubic curves and a nonhumanoid rig.
    for name, base, clip, nodes, protect in (
        ("tinker", 1, 2, [10, 9], [0, 3]),
        ("ray", 0, 1, [1, 0], [2, 4]),
    ):
        source = ROOT / "tools" / "rigs" / f"{name}.glb"
        original = source.read_bytes()
        old, binary = _chunks(original)
        plan = dict(schema=1, base=base, clip=clip, nodes=nodes, protect=protect,
                    name="Gesture", state="attack", blend=10)
        spec, out = folder / f"{name}-mask.json", folder / f"{name}-layer.glb"
        spec.write_text(json.dumps(plan, indent=2)+"\n")
        report = run("layer", source, spec, out)
        assert all(row["max_matrix_delta"] == row["drift_m"] == 0 for row in report["protected"])
        assert all(row["peak_deg"] > 40 for row in report["tracks"])
        new, tail = _chunks(out.read_bytes())
        assert source.read_bytes() == original
        assert tail[8:].startswith(binary[8:]) and old["animations"] == new["animations"][:-1]
        for key in ("nodes", "skins", "meshes", "materials", "textures", "images"):
            assert old.get(key) == new.get(key)
        assert run("pack", out, out.with_suffix(".pxc"))["states"]["attack"]["clip"] == plan["name"]
        (folder / f"{name}.json").write_text(json.dumps(report, indent=2)+"\n")
        print(name, "layered", nodes, "protected", protect, "new clip", report["target_clip"])


def check(folder):
    folder.mkdir()
    (folder / "steps.json").write_text(json.dumps(step.PLAN, indent=2)+"\n")
    (folder / "poses.txt").write_text("".join(f"1\n2 5 {t} 0 1.5\n" for t in range(241)))
    for name in ("Copper", "Tern"):
        source, plan = exercise(name, folder)
        if name == "Copper":
            check_channels(source, plan)
            exercise_variants(source)
            reject_bad_layers(source, plan)
    imported_clips(folder)
    print("Layer checks passed")


if __name__ == "__main__":
    with TemporaryDirectory() as temporary:
        check(Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else Path(temporary) / "proof")
