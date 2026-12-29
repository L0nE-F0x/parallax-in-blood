"""A survey team passes a signal box between two stands.

The two skins are independent. The rail is a separate rigid mesh, with an
authored path. Its socket points are specified once on the rail. Blood
follows each socket during a different interval. The grippers are keyed.
"""
import json
from math import cos, pi, sin

from character import _chunks, encode
from character_mesh import GLOSS, GLOW, MATTE, METAL, Shape, add, linear, mix, pack_glb, quat, smooth
from . import step

ACTORS = [("Copper", -.495, 63, "R", 32, 132), ("Tern", .495, -63, "L", 108, 208)]
RAIL = "Signal rail"
DURATION = 240


def sleeves(suit):
    """Reinforced cuffs keep the bend and wrist readable in close-up."""
    ink, steel, trim = map(linear, ("#162032", "#617895", "#ffc248"))
    for side, sign in (("L", 1), ("R", -1)):
        arm, fore, wrist = (key+side for key in ("arm", "fore", "wrist"))
        a, b, c = map(suit.at, (arm, fore, wrist))

        def band(joint, left, right, radii, color):
            suit.shape.tube([left, right], radii, color, joint, segments=20)

        band(arm, mix(a, b, .82), b, [.061, .056], ink)
        band(fore, b, mix(b, c, .18), [.066, .065], ink)
        band(fore, mix(b, c, .16), mix(b, c, .21), [.067, .063], steel)
        band(fore, mix(b, c, .88), mix(b, c, .92), [.053, .052], trim)
        suit.shape.ball(c, .047, ink, wrist)
        suit.shape.ball(add(b, (sign*.045, 0, 0)), (.029, .042, .044), steel, fore, METAL)
        suit.shape.ball(add(b, (sign*.070, 0, 0)), (.008, .021, .023), ink, fore)


def actor(name, x, yaw, side, start, end):
    suit = step.make_suit(name)
    sleeves(suit)
    sign = -1 if side == "R" else 1
    far = "L" if side == "R" else "R"

    def reach(t):
        tick = t*DURATION
        held = smooth((tick-start+32)/32) * smooth((end+32-tick)/32)
        effort = sin(t*pi)**2
        lean = 4 + 6*effort
        return {
            "hips.y": -.033*held - .039*effort, "hips.z": .034*effort,
            "hips.x": .018*sign*held, "spine.rx": lean,
            "head.rx": 19 - 10*effort, "head.ry": sign*8*held,
            "arm"+side+".rx": -24*held, "fore"+side+".rx": -45*held,
            "arm"+side+".rz": sign*(4+9*held), "wrist"+side+".rx": 69*held-lean,
            "grip"+side+".rz": -53*sign*held,
            "arm"+far+".rx": 7 + 12*effort, "fore"+far+".rx": -16-7*held,
            "arm"+far+".rz": -sign*7,
        }

    clips = {"idle": suit.record("idle", 2, lambda t: {"head.ry": 6*sin(2*pi*t)}),
             "attack": suit.record("attack", 2, reach, loop=False)}
    doc, tail = _chunks(pack_glb(name, suit.joints, suit.shape, clips, suit.glow, 1.3, 2.1))
    for node in doc["nodes"]:
        node["name"] = name + "/" + node["name"]
    doc["nodes"][0].update(rotation=quat(y=yaw), translation=[x, 0, 0])
    return doc, tail[8:]


def travel(t):
    u = smooth((t-.15)/.7)
    lift = smooth((t-.15)/.22)*smooth((.85-t)/.22)
    return ((-.235+.47*u, 1.07+.122*lift, .304+.035*lift),
            quat(y=13*lift*sin(2*pi*t), z=6*lift*sin(2*pi*t)))


def socket(index):
    """Wrist pivot relative to the signal box."""
    return ((-1 if index == 0 else 1)*.167, .066, .034)


def handle(index):
    """Centre of the ivory cap under the palm."""
    return ((-1 if index == 0 else 1)*.156, .027, 0)


def prop(moving):
    shape = Shape()
    steel, ink, amber, lamp, ivory = map(linear, ("#8796a4", "#162032", "#f69b1a", "#92e4df", "#efeee2"))
    name = RAIL if moving else "Signal stands"

    def plate(center, w, h, d, paint, kind=MATTE):
        shape.slab([(-w, -h), (w, -h), (w, h), (-w, h)], d, center,
                   quat(), paint, name, kind, bevel=.11)

    def bar(a, b, r, color, material=METAL):
        shape.tube([a, b], r, color, name, material, segments=16)

    clips = {}
    if moving:
        plate((0, -.064, 0), .126, .096, .079, ink)
        plate((0, -.068, .074), .113, .076, .019, amber, GLOSS)
        plate((0, -.06, .095), .074, .025, .006, ink)
        plate((0, -.06, .101), .06, .009, .003, lamp, GLOW)
        bar((-.18, .025, 0), (.18, .025, 0), .014, steel)
        for sign in (-1, 1):
            x = sign*.156
            bar((x, .032, 0), (x, -.087, 0), .015, amber, MATTE)
            bar((x, -.087, 0), (0, -.087, 0), .012, steel)
            shape.ball((x, .027, 0), .022, ivory, name)
        path = [travel(i/60) for i in range(61)]
        clips = {"idle": (2, {(name, "translation"): [path[0][0]]*2}),
                 "attack": (2, {(name, "translation"): [p for p, q in path],
                                (name, "rotation"): [q for p, q in path]})}
    else:
        for x in (-.235, .235):
            bar((x, 0, .304), (x, .04, .304), [.127, .09], ink, MATTE)
            bar((x, .04, .304), (x, .88, .304), [.045, .026], steel)
            bar((x, .74, .304), (x, .87, .304), .038, ink, MATTE)
            bar((x, .79, .304), (x, .813, .304), .039, amber, MATTE)
            plate((x, .886, .304), .129, .024, .089, steel)
            plate((x, .886, .393), .074, .007, .004, lamp, GLOW)
    doc, tail = _chunks(pack_glb(name, [(name, -1, (0, 0, 0))], shape, clips, lamp, 1, 1))
    del doc["skins"]
    doc["nodes"] = [{"name": name, "mesh": 0, "translation": travel(0)[0] if moving else [0, 0, 0]}]
    for part in doc["meshes"][0]["primitives"]:
        del part["attributes"]["JOINTS_0"], part["attributes"]["WEIGHTS_0"]
    for clip in doc["animations"]:
        for channel in clip["channels"]:
            channel["target"]["node"] = 0
    return doc, tail[8:]


def append(doc, data, item):
    """Join two original embedded fixtures without sharing node or skin IDs."""
    extra, binary = item
    offsets = {k: len(doc[k]) for k in ("bufferViews", "accessors", "materials", "nodes", "skins", "meshes")}
    for view in extra["bufferViews"]:
        view["byteOffset"] += len(data)
    for accessor in extra["accessors"]:
        accessor["bufferView"] += offsets["bufferViews"]
    for mesh in extra["meshes"]:
        for part in mesh["primitives"]:
            part["material"] += offsets["materials"]
            part["indices"] += offsets["accessors"]
            for label in part["attributes"]:
                part["attributes"][label] += offsets["accessors"]
    for node in extra["nodes"]:
        for name, table in (("mesh", "meshes"), ("skin", "skins")):
            if name in node:
                node[name] += offsets[table]
        if "children" in node:
            node["children"] = [i+offsets["nodes"] for i in node["children"]]
    for skin in extra.get("skins", []):
        skin["skeleton"] += offsets["nodes"]
        skin["inverseBindMatrices"] += offsets["accessors"]
        skin["joints"] = [i+offsets["nodes"] for i in skin["joints"]]
    for clip, addition in zip(doc["animations"], extra["animations"]):
        assert clip["name"] == addition["name"]
        for channel in addition["channels"]:
            channel["sampler"] += len(clip["samplers"])
            channel["target"]["node"] += offsets["nodes"]
            clip["channels"].append(channel)
        for sampler in addition["samplers"]:
            sampler["input"] += offsets["accessors"]
            sampler["output"] += offsets["accessors"]
            clip["samplers"].append(sampler)
    doc["scenes"][0]["nodes"].append(offsets["nodes"])
    for table in offsets:
        doc[table].extend(extra.get(table, []))
    data.extend(binary)


def build():
    doc, raw = actor(*ACTORS[0])
    data = bytearray(raw)
    append(doc, data, actor(*ACTORS[1]))
    append(doc, data, prop(True))
    append(doc, data, prop(False))
    doc["buffers"][0]["byteLength"] = len(data)
    return encode(doc, len(data).to_bytes(4, "little") + b"BIN\0" + data)


def point(matrix, local):
    return [matrix[12+i]+sum(matrix[j*4+i]*v for j, v in enumerate(local)) for i in range(3)]


def generate(folder, run):
    """Pin the four feet, then the two wrists. No source path is overwritten."""
    source = folder / "Handoff.glb"
    source.write_bytes(build())
    rest = {n["name"]: n for n in run("rig", source)["nodes"]}
    rail = rest[RAIL]["id"]
    feet, hands, palms = [], [], []
    for i, (name, x, yaw, side, start, end) in enumerate(ACTORS):
        def node(joint):
            return rest[name+"/"+joint]
        for leg in ("L", "R"):
            target = node("ankle"+leg)["position"]
            pole = [target[0] + sin(yaw*pi/180), .54, target[2] + cos(yaw*pi/180)]
            feet.append(dict(chain=[node(n+leg)["id"] for n in ("thigh", "shin", "ankle")],
                             target=target, pole=pole, start=0, end=DURATION, bend_deg=[5, 135]))
        sample = run("rig", source, 1, start)
        frame = next(n for n in sample["nodes"] if n["id"] == rail)
        hands.append(dict(chain=[node(n+side)["id"] for n in ("arm", "fore", "wrist")],
                          target=point(frame["matrix"], socket(i)), follow=rail, start=start, end=end,
                          pole=[1.68*x, .63, .54], blend=32, bend_deg=[14, 146]))
        # Match the original wrist pivot exactly at contact. Express the
        # socket-to-cap vector in the glove's authored unit-scale basis.
        wrist = next(n["matrix"] for n in sample["nodes"] if n["id"] == hands[-1]["chain"][-1])
        cap = point(frame["matrix"], handle(i))
        delta = [p-q for p, q in zip(cap, hands[-1]["target"])]
        offset = [sum(wrist[4*j+r]*delta[r] for r in range(3)) for j in range(3)]
        palms.append(dict(hands[-1], grip=offset, target=cap))

    def bake(model, contacts, suffix):
        plan = folder / f"handoff-{suffix}.json"
        plan.write_text(json.dumps(dict(schema=1, clip=1, contacts=contacts), indent=2)+"\n")
        output = folder / f"Handoff-{suffix}.glb"
        result = run("pin", model, plan, output)
        return output, result

    stance, legs = bake(source, feet, "feet")
    final, arms = bake(stance, hands, "held")
    _, grips = bake(stance, palms, "grip")
    limit, stops = bake(stance, [dict(c, bend_deg=[128, 150]) for c in hands], "limit")
    for path in (source, stance):
        run("pack", path, path.with_suffix(".pxc"))
    return dict(feet=legs, hands=arms, grip=grips, limit=stops)
