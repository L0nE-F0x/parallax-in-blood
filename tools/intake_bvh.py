"""Our own reader for BVH, recordings of movement: a skeleton with its bones and one clip, and no skin.

The file does not say how long its unit is. The figure tells: a person stands about as tall as a person.
"""
from array import array
from math import cos, isfinite, pi, sin
import re

if __package__:
    from . import join_moves
    from .intake_fbx import thin
    from .intake_mesh import Found, Thing, check, matrix, worlds
    from .intake_plain import number
else:
    import join_moves
    from intake_fbx import thin
    from intake_mesh import Found, Thing, check, matrix, worlds
    from intake_plain import number

again = "Export or download it again."
FASTEST = 60
# How long one unit usually is. The last is how the recordings of Carnegie Mellon University were written.
UNITS = (("centimetre", .01), ("metre", 1.0), ("inch", .0254), ("millimetre", .001), ("unit of the CMU recordings", .0564444))
AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


def usual(names):
    """The names that most characters have for these joints, where a recording uses one of the two other families, or None.

    Poser and DAZ write hip, abdomen and lShldr. Many motion studios write LeftCollar, LeftElbow and LeftKnee.
    """
    low = {n.lower() for n in names}
    if {"hip", "abdomen", "lthigh"} <= low:
        table = {"hip": "Hips", "abdomen": "Spine", "chest": "Spine1", "neck": "Neck", "head": "Head"}
        parts = {"collar": "Shoulder", "shldr": "Arm", "forearm": "ForeArm", "hand": "Hand", "thigh": "UpLeg", "shin": "Leg", "foot": "Foot", "toe": "ToeBase",
                 **{f"{a}{n}": f"Hand{b}{n}" for a, b in (("thumb", "Thumb"), ("index", "Index"), ("mid", "Middle"), ("ring", "Ring"), ("pinky", "Pinky")) for n in (1, 2, 3)}}
        table |= {side[0].lower() + a: side + b for side in ("Left", "Right") for a, b in parts.items()}
    elif {"leftelbow", "leftknee"} <= low:
        table = {"hips": "Hips", "chest": "Spine", "chest2": "Spine1", "chest3": "Spine2", "chest4": "Spine3", "neck": "Neck", "head": "Head"}
        table |= {(side + a).lower(): side + b for side in ("Left", "Right") for a, b in (("Collar", "Shoulder"), ("Shoulder", "Arm"), ("Elbow", "ForeArm"), ("Wrist", "Hand"),
                                                                                         ("Hip", "UpLeg"), ("Knee", "Leg"), ("Ankle", "Foot"), ("Toe", "ToeBase"))}
    else:
        return None
    return [table.get(n.lower(), n) for n in names]


def turned(joint, values):
    q = (0.0, 0.0, 0.0, 1.0)
    for k, (axis, kind) in enumerate(joint["ways"]):
        if kind == "rotation":
            a = values[joint["from"] + k] * pi / 360
            q = join_moves.times(q, (*(v * sin(a) for v in AXES[axis]), cos(a)))
    return q


def lowest(joints, values, up):
    """The height of the lowest joint in one frame."""
    out = []
    for joint in joints:
        own = list(joint["at"])
        for k, (axis, kind) in enumerate(joint["ways"]):
            if kind == "position":
                own["XYZ".index(axis)] = values[joint["from"] + k]
        q = turned(joint, values)
        if joint["above"] is not None:
            at, around = out[joint["above"]]
            own, q = [a + b for a, b in zip(at, join_moves.turned(around, own))], join_moves.times(around, q)
        out.append((own, q))
    return min(at[up] for at, _ in out)


def read_bvh(data, beside, up="y"):
    text = data.decode("utf-8-sig", "replace")
    top, _, rest = text.partition("MOTION")
    words = top.split()
    check(words and words[0].upper() == "HIERARCHY" and rest, f"This BVH file is cut off or damaged: it needs a skeleton and its movement. {again}")
    found, joints, stack, ends, at, lanes = Found("BVH"), [], [], [], 1, 0
    found.things.append(Thing("Scene"))

    def take(count):
        nonlocal at
        out = words[at:at + count]
        check(len(out) == count, f"The skeleton of this BVH file is cut off. {again}")
        at += count
        return out

    def spot():
        out = [float(v) if re.fullmatch(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", v) else None for v in take(3)]
        check(None not in out and all(map(isfinite, out)), f"A joint of this BVH file has a damaged place. {again}")
        return out
    while at < len(words):
        what = take(1)[0]
        if what.upper() in ("ROOT", "JOINT", "END"):
            name = []
            while at < len(words) and words[at] != "{":
                name += take(1)
            take(1)
            check(len(stack) < 200 and len(joints) < 2000, "The skeleton of this BVH file has too many joints.")
            above = stack[-1] if stack else None
            joints.append({"name": " ".join(name)[:80] or "Joint", "above": above, "at": [0.0, 0.0, 0.0], "ways": [], "from": lanes, "end": what.upper() == "END"})
            stack.append(len(joints) - 1)
        elif what == "}":
            check(stack, f"The skeleton of this BVH file is damaged. {again}")
            stack.pop()
        elif what.upper() == "OFFSET":
            check(stack, f"The skeleton of this BVH file is damaged. {again}")
            joints[stack[-1]]["at"] = spot()
        elif what.upper() == "CHANNELS":
            many = take(1)[0]
            check(stack and many.isdigit() and int(many) <= 9, f"The skeleton of this BVH file is damaged. {again}")
            ways = [re.fullmatch(r"([XYZ])(position|rotation|scale)", w, re.I) for w in take(int(many))]
            check(all(ways), f"The skeleton of this BVH file is damaged. {again}")
            own = joints[stack[-1]]
            own["ways"], own["from"] = [(w[1].upper(), w[2].lower()) for w in ways], lanes
            lanes += len(ways)
        else:
            raise ValueError(f"The skeleton of this BVH file is damaged near {re.sub('[^ -~]', '?', what)[:20]}. {again}")
    check(not stack and joints and lanes, f"The skeleton of this BVH file is cut off. {again}")
    head = re.match(r"\s*Frames\s*:?\s*(\d+)\s+Frame\s+Time\s*:?\s*([-+.\deE]+)", rest, re.I)
    check(head, f"This BVH file does not say how many frames it has. {again}")
    frames, pace = int(head[1]), number(head[2])
    body = rest[head.end():].replace(",", ".").split()
    check(frames * lanes <= 40000000, "This BVH file holds more than 40 million numbers. Export it in parts.")
    check(len(body) >= frames * lanes and frames, f"This BVH file is cut off: {len(body) // lanes} of {frames} frames are there. {again}")
    check(pace is not None and 1e-5 < pace < 10, f"This BVH file has no usable time between its frames. {again}")
    check(frames * pace < 1200, "The clip is longer than 20 minutes. Export it in parts.")
    every = max(int(1 / (pace * FASTEST) + .01), 1)
    picks = list(range(0, frames, every))
    if picks[-1] != frames - 1:
        picks.append(frames - 1)
    try:
        values = array("d", map(float, body[:frames * lanes]))
    except ValueError:
        raise ValueError(f"A frame of this BVH file holds something that is no number. {again}") from None
    check(all(map(isfinite, values)), f"A frame of this BVH file holds something that is no number. {again}")
    del body
    if known := usual([j["name"] for j in joints]):
        for joint, name in zip(joints, known):
            joint["name"] = name
        found.notes.append("The joints have the names that most characters use, such as LeftArm.")
    # The skeleton as it stands, to find the length of a unit.
    for joint in joints:
        found.things.append(Thing(joint["name"] if not joint["end"] else joints[joint["above"]]["name"] + " end", 0 if joint["above"] is None else joint["above"] + 1, tuple(joint["at"])))
    where = [m[12:15] for m in worlds(found.things)[1:]]
    tall = max(max(row) - min(row) for row in zip(*where))
    check(tall > 0, f"The skeleton of this BVH file has no length. {again}")
    name, unit = next(((n, u) for n, u in UNITS if 1.2 <= tall * u <= 2.3), ("", 1.7 / tall))
    found.metres = 1.0
    found.notes.append(f"A BVH file does not say how long its unit is. The figure is {tall * unit:.2f} m tall here" + (
        f", with one unit as one {name}." if name else ", because no usual unit makes it the size of a person.") + " On a character of yours it takes the size of that character.")
    # Most files rest with the hips on the floor and move them up in every frame. Here the figure rests on its feet where it begins.
    up_lane, still = "xyz".index(up), found.things[1].t
    first = {"XYZ".index(axis): joints[0]["from"] + k for k, (axis, kind) in enumerate(joints[0]["ways"]) if kind == "position"}
    if len(first) == 3:
        low = min(lowest(joints, values[frame * lanes:frame * lanes + lanes], up_lane) for frame in picks[::max(len(picks) // 400, 1)])
        ground = low if abs(low) > .1 * tall else 0.0
        still = [values[first[k]] for k in range(3)]
        still[up_lane] = ground + where[0][up_lane] - min(row[up_lane] for row in where)
        found.things[1].t = tuple(still)
        joints[0]["at"] = still
    if every > 1:
        found.notes.append(f"The recording has {1 / pace:.0f} frames a second. {1 / pace / every:.0f} of them came in.")
    half = .5 ** .5
    found.things[0] = Thing("Scene", -1, (0.0, 0.0, 0.0), (-half, 0.0, 0.0, half) if up == "z" else (0.0, 0.0, 0.0, 1.0), (unit,) * 3)
    when = array("f", [k * pace for k in picks])
    rows = []
    for n, joint in enumerate(joints):
        moves = [(axis, joint["from"] + k) for k, (axis, kind) in enumerate(joint["ways"]) if kind == "position"]
        if moves:
            row = array("f")
            for frame in picks:
                own = list(joint["at"])
                for axis, lane in moves:
                    own["XYZ".index(axis)] = values[frame * lanes + lane]
                row.extend(own)
            rows.append((n + 1, "translation", row, 3, joint["at"]))
        if any(kind == "rotation" for _, kind in joint["ways"]):
            row, last = array("f"), None
            for frame in picks:
                q = turned(joint, values[frame * lanes:frame * lanes + lanes])
                if last and sum(a * b for a, b in zip(q, last)) < 0:
                    q = tuple(-v for v in q)
                last = q
                row.extend(q)
            rows.append((n + 1, "rotation", row, 4, (0.0, 0.0, 0.0, 1.0)))
    out = []
    for spot_, path, row, wide, still in rows:
        first = row[:wide]
        if any(abs(row[k + n] - first[n]) > 1e-5 * max(1.0, abs(first[n])) for k in range(0, len(row), wide) for n in range(wide)):
            out.append((spot_, path, *thin(when, row, wide)))
        elif max(abs(a - b) for a, b in zip(first, still)) > 1e-5:
            out.append((spot_, path, array("f", [0.0]), array("f", first)))
    check(any(len(w) > 1 for _, _, w, _ in out), "Nothing moves in this BVH file.")
    title = beside.name.rpartition("/")[2].rpartition(".")[0] if beside else ""
    found.clips.append((title[:60] or "Take 001", out))
    return found
