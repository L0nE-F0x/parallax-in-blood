"""Give a character the movements of another GLB with the same skeleton.

Joints are found by name. Bone lengths, size and the way a program turns its
bones may differ: only the turn away from the resting pose is taken over.
A file without a mesh often stands in some pose instead of at rest. If it is the
same skeleton, its joints turn exactly as they do there, whatever that pose is.
Between two skeletons that rest differently, arms and legs are lined up first,
and joints that only the file has hand their turns to the next ones.
tools/adopt_glb.py and the MCP tool project_animation use this.
"""
from array import array
from math import acos, degrees, sin, sqrt
from pathlib import Path
import re
import sys

if __package__:
    from . import adopt_glb
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import adopt_glb

check = adopt_glb.check
STILL = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0)


def times(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def back(q):
    return -q[0], -q[1], -q[2], q[3]


def turned(q, v):
    return times(times(q, (*v, 0.0)), back(q))[:3]


def unit(q):
    size = sqrt(sum(v * v for v in q))
    check(1e-9 < size < 1e9, "A joint of the model has a damaged turn.")
    return tuple(v / size for v in q)


def parts_of(node):
    """Place, turn and scale of a node, also when it has a matrix."""
    m = node.get("matrix")
    if m is None:
        out = tuple(tuple(float(v) for v in node.get(key, rest)) for key, rest in zip(("translation", "rotation", "scale"), STILL))
        check([len(v) for v in out] == [3, 4, 3], "A node of the model is damaged.")
        return out[0], unit(out[1]), out[2]
    check(isinstance(m, list) and len(m) == 16, "A node of the model is damaged.")
    rows = [m[0:3], m[4:7], m[8:11]]
    size = [sqrt(sum(v * v for v in row)) for row in rows]
    x, y, z = rows
    if sum(a * b for a, b in zip(x, (y[1] * z[2] - y[2] * z[1], y[2] * z[0] - y[0] * z[2], y[0] * z[1] - y[1] * z[0]))) < 0:
        size[0] = -size[0]
    check(all(abs(v) > 1e-12 for v in size), "A node of the model is damaged.")
    (a, b, c), (d, e, f), (g, h, i) = ([v / s for v in row] for row, s in zip(rows, size))
    # The largest of four ways to read a turn from a matrix keeps its digits.
    ways = ((a - e - i, (1 + a - e - i, b + d, g + c, f - h)), (e - a - i, (b + d, 1 - a + e - i, f + h, g - c)),
            (i - a - e, (g + c, f + h, 1 - a - e + i, b - d)), (a + e + i, (f - h, g - c, b - d, 1 + a + e + i)))
    return tuple(float(v) for v in m[12:15]), unit(max(ways)[1]), tuple(size)


class Skeleton:
    def __init__(self, glb):
        self.nodes = glb.list("nodes")
        self.rest = [parts_of(node) for node in self.nodes]
        self.parent = [-1] * len(self.nodes)
        for i, node in enumerate(self.nodes):
            for kid in node.get("children", []):
                check(type(kid) is int and 0 <= kid < len(self.nodes) and self.parent[kid] == -1 and kid != i, "The node tree of the model is damaged.")
                self.parent[kid] = i
        self.world = {}
        for i in range(len(self.nodes)):
            path = []
            while i != -1 and i not in self.world:
                check(len(path) <= len(self.nodes), "The node tree of the model is damaged.")
                path.append(i)
                i = self.parent[i]
            for i in reversed(path):
                place, turn, size = self.around(i)
                p, q, s = self.rest[i]
                self.world[i] = (tuple(a + size * b for a, b in zip(place, turned(turn, p))), times(turn, q),
                                 size * sum(abs(v) for v in s) / 3)
        # Bones only. A mesh may have the name of a bone.
        bones = {j for skin in glb.list("skins") for j in skin["joints"]}
        for i in list(bones):
            while self.parent[i] != -1:
                i = self.parent[i]
                bones.add(i)
        self.bones = {}
        for i, node in enumerate(self.nodes):
            if (not bones or i in bones) and isinstance(node.get("name"), str):
                self.bones.setdefault(plain(node["name"]), []).append(i)

    def around(self, i):
        """Place, turn and size of what a node stands in."""
        return self.world[self.parent[i]] if self.parent[i] != -1 else ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), 1.0)


def plain(name):
    """mixamorig:LeftArm, Left_Arm and LeftArm.001 are one joint."""
    return re.sub("[^a-z0-9]", "", re.sub(r"^mixamorig\d*", "", re.sub(r"\.\d{3}$", "", name.split(":")[-1].lower())))


def same_bones(by, to, twin):
    """How many times as long the bones of `to` are, if both are one skeleton in different poses, or None.

    Where a joint sits in the frame of the one above it does not depend on the pose.
    `twin` has the joint of `to` for joints of `by`.
    """
    rows, turned_away = [], 0
    for i, j in twin.items():
        up = by.parent[i]
        while up != -1 and up not in twin:
            up = by.parent[up]
        if up == -1:
            continue                      # The first joint moves about freely.
        if by.parent[i] != up or to.parent[j] != twin[up]:
            return None
        a, b = ([v * one.world[k][2] for v in one.rest[n][0]] for one, n, k in ((by, i, up), (to, j, twin[up])))
        rows.append((a, b))
        turned_away = max(turned_away, angle([x - y for x, y in zip(by.world[i][0], by.world[up][0])],
                                             [x - y for x, y in zip(to.world[j][0], to.world[twin[up]][0])]))
    # Bones that already point the same way may still be rolled differently. The resting poses tell that.
    if turned_away < 1:
        return None
    long = [(sqrt(sum(v * v for v in a)), sqrt(sum(v * v for v in b))) for a, b in rows]
    most = max(b for _, b in long)
    sizes = sorted(b / a for a, b in long if a > 0 and b > most * .02)
    if len(sizes) < 3:
        return None
    size = sizes[len(sizes) // 2]
    # A few joints may also slide in a pose.
    off = sum(sqrt(sum((size * x - y) ** 2 for x, y in zip(a, b))) > .02 * n + .004 * most for (a, b), (_, n) in zip(rows, long))
    return size if off * 10 <= len(rows) else None


# Each part of an arm or leg and the joint where it ends, in the names of most characters and of Unreal, as `plain` writes them.
LIMBS = [{side + a: side + b for side in ("left", "right") for a, b in rows} | {a + side: b + side for side in "lr" for a, b in other}
         for rows, other in (((("arm", "forearm"), ("forearm", "hand")), (("upperarm", "lowerarm"), ("lowerarm", "hand"))),
                             ((("upleg", "leg"), ("leg", "foot")), (("thigh", "calf"), ("calf", "foot"))))]


def between(a, b, k):
    """The turn at k from 0 to 1 on the short way from a to b."""
    along = sum(x * y for x, y in zip(a, b))
    b, along = (b, along) if along >= 0 else (tuple(-v for v in b), -along)
    if along > .9995:
        return unit(tuple(x + k * (y - x) for x, y in zip(a, b)))
    whole = acos(along)
    return tuple((sin((1 - k) * whole) * x + sin(k * whole) * y) / sin(whole) for x, y in zip(a, b))


def turns(track, clock):
    """The turns of a track (times, numbers) at each time of a clock."""
    when, row, at = *track, 0
    for t in clock:
        while at + 1 < len(when) and when[at + 1] <= t:
            at += 1
        a = tuple(row[at * 4:at * 4 + 4])
        yield a if t <= when[at] or at + 1 == len(when) else between(a, tuple(row[at * 4 + 4:at * 4 + 8]), (t - when[at]) / (when[at + 1] - when[at]))


def pass_on(other, by, to):
    """Joints between two others that the character does not have hand their turns to the next ones. The names of those joints.

    Without this a back with one joint more would bend less, and all above it would lean.
    """
    named = [i in range(len(by.nodes)) and plain(str(by.nodes[i].get("name", ""))) in to.bones for i in range(len(by.nodes))]
    kids, above, below = {}, set(), set()
    for i, up in enumerate(by.parent):
        kids.setdefault(up, []).append(i)
    order = [i for i in range(len(by.nodes)) if by.parent[i] == -1]
    for i in order:
        order += kids.get(i, [])
        if by.parent[i] != -1 and (named[by.parent[i]] or by.parent[i] in above):
            above.add(i)
    for i in reversed(order):
        if named[i] or i in below:
            below.add(by.parent[i])
    tracks, busy = [], set()
    for clip in other.list("animations"):
        own = {}
        for c in clip["channels"]:
            if c["target"].get("path") == "rotation" and "node" in c["target"]:
                sampler = clip["samplers"][c["sampler"]]
                if sampler.get("interpolation", "LINEAR") != "LINEAR":
                    busy.add(c["target"]["node"])
                    continue
                row, lanes = other.values(sampler["output"])
                check(lanes == 4, "A clip has the wrong kind of numbers.")
                row = adopt_glb.as_floats(row, other.list("accessors")[sampler["output"]].get("normalized"))
                when = other.values(sampler["input"])[0]
                check(len(when) and len(row) == 4 * len(when), "A clip has the wrong kind of numbers.")
                own[c["target"]["node"]] = when, row
        tracks.append(own)
    gone, changed = [], set()
    for i in order:
        if named[i] or i not in above or i not in below or not any(i in own for own in tracks) or busy & {i, *kids[i]}:
            continue
        place, turn, size = by.rest[i]
        for own in tracks:
            if i not in own:
                continue
            for kid in kids[i]:
                still = array("f", [0.0]), array("f", by.rest[kid][1])
                clock = array("f", sorted({*own[i][0], *own.get(kid, still)[0]})) if kid in own else own[i][0]
                own[kid] = clock, array("f", [v for a, b in zip(turns(own[i], clock), turns(own.get(kid, still), clock)) for v in times(a, b)])
        for kid in kids[i]:
            p, q, s = by.rest[kid]
            grown = sum(abs(v) for v in size) / 3
            by.rest[kid] = tuple(a + grown * b for a, b in zip(place, turned(turn, p))), times(turn, q), tuple(grown * v for v in s)
            by.parent[kid] = by.parent[i]
            changed.add(kid)
            # A clip that leaves the joint alone still leaves its resting turn, which is now part of the next one.
            for own in tracks:
                if i not in own and kid in own:
                    own[kid] = own[kid][0], array("f", [v for k in range(0, len(own[kid][1]), 4) for v in times(turn, own[kid][1][k:k + 4])])
        kids[by.parent[i]] = [k for k in kids[by.parent[i]] if k != i] + kids[i]
        kids[i] = []
        gone.append(i)
    for clip, own in zip(other.list("animations"), tracks):
        clip["channels"] = [c for c in clip["channels"] if c["target"].get("node") not in gone and not (c["target"].get("path") == "rotation" and c["target"].get("node") in changed)]
        for kid in sorted(changed & set(own)):
            when, row = own[kid]
            clip["samplers"].append({"input": other.add_accessor(array("f", when), "SCALAR"), "output": other.add_accessor(row, "VEC4")})
            clip["channels"].append({"sampler": len(clip["samplers"]) - 1, "target": {"node": kid, "path": "rotation"}})
    return [str(by.nodes[i].get("name", "without a name")) for i in gone]


def onto(a, b):
    """The shortest turn from one direction to another."""
    a, b = ([v / sqrt(sum(x * x for x in one)) for v in one] for one in (a, b))
    along = sum(x * y for x, y in zip(a, b))
    if along < -.9999:
        return unit((*((0.0, -a[2], a[1]) if abs(a[0]) < .9 else (-a[1], a[0], 0.0)), 0.0))
    return unit((a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0], 1 + along))


def lined_up(by, to, pairs, turning):
    """For arms and legs that rest at another angle: the turn in the world that lines each one up, how far that lowers the hips,
    and how many times as long the legs of the character are."""
    lean, drop, long = {}, 0.0, [0.0, 0.0]
    at = {plain(str(by.nodes[i].get("name", ""))): i for i in pairs if pairs[i]}
    ends = {**{name: rows[0] for name, rows in by.bones.items()}, **at}
    for group, legs in zip(LIMBS, (False, True)):
        rows = {}
        for a, b in group.items():
            if a in at and at[a] in turning and b in ends and to.bones.get(b):
                ways = [[x - y for x, y in zip(one.world[q][0], one.world[p][0])] for one, p, q in ((by, at[a], ends[b]), (to, pairs[at[a]][0], to.bones[b][0]))]
                if all(sum(v * v for v in way) > 1e-12 for way in ways):
                    rows[at[a]] = ways
                    if legs:
                        long = [v + sqrt(sum(x * x for x in way)) for v, way in zip(long, ways)]
        if len(rows) < len(group) // 2 or max(angle(*ways) for ways in rows.values()) < 10:
            continue
        for i, (theirs, ours) in rows.items():
            lean[i] = onto(ours, theirs)
            if legs:
                own, far = (sqrt(sum(v * v for v in way)) for way in (ours, theirs))
                drop += (theirs[1] / far * own - ours[1]) / 2
        if not legs:
            # A hand and its fingers go with the arm. A foot stands on the floor in both.
            for i in sorted(pairs, key=lambda i: depth(by, i)):
                up = by.parent[i]
                while up != -1 and up not in pairs:
                    up = by.parent[up]
                if i not in lean and up in lean:
                    lean[i] = lean[up]
    return lean, drop, long[1] / long[0] if min(long) > 0 else None


def depth(skeleton, i):
    many = 0
    while i != -1:
        i, many = skeleton.parent[i], many + 1
    return many


def extent(skeleton, joints):
    places = [skeleton.world[i][0] for i in joints]
    return max(max(row) - min(row) for row in zip(*places))


def join(raw, moves, name=""):
    """The character with the clips of `moves` added, notes, and the names of the new clips."""
    base, other = adopt_glb.Glb(raw), adopt_glb.Glb(moves)
    clips = other.list("animations")
    check(clips, "That file holds no movements.")
    check(base.list("skins") or base.list("animations"), "That model has no skeleton, so it cannot take over movements.")
    adopt_glb.name_lone_clip(other, name)
    to, by = Skeleton(base), Skeleton(other)
    moving = sorted({c["target"]["node"] for clip in clips for c in clip["channels"] if "node" in c["target"]})
    check(all(type(i) is int and 0 <= i < len(by.nodes) for i in moving), "A clip moves a missing joint.")
    pairs = {i: to.bones.get(plain(str(by.nodes[i].get("name", ""))), []) for i in moving}
    missing = [str(by.nodes[i].get("name", "without a name")) for i in moving if not pairs[i]]
    found = [i for i in moving if pairs[i]]
    if len(found) < min(12, (len(moving) + 1) // 2):
        raise ValueError(f"Only {len(found)} of the {len(moving)} joints that move are in this character. It has no "
                         f"{', '.join(missing[:4])}. Both files need the same skeleton.")
    passed = pass_on(other, by, to)
    if passed:
        moving = sorted({c["target"]["node"] for clip in clips for c in clip["channels"] if "node" in c["target"]})
        pairs = {i: to.bones.get(plain(str(by.nodes[i].get("name", ""))), []) for i in moving}
        missing = [str(by.nodes[i].get("name", "without a name")) for i in moving if not pairs[i]]
        found = [i for i in moving if pairs[i]]
    size, own = extent(by, found), extent(to, [i for f in found for i in pairs[f][:1]])
    if not (size > 0 and own > 0):
        # A nod moves a single joint. Then every joint that both skeletons have gives the size.
        both = [name for name in by.bones if name in to.bones]
        if both:
            size, own = (extent(one, [one.bones[name][0] for name in both]) for one in (by, to))
    check(size > 0 and own > 0, "The skeletons cannot be compared.")
    ratio, how = own / size, {}
    # Clothes often bring a second skeleton with the same names. Some files leave its bones in one point: it follows the first.
    flat = {n for n in range(1, max(len(row) for row in pairs.values()))
            if extent(to, [i for f in found for i in pairs[f][n:n + 1]]) < own * 1e-6}
    model = {j: row[0] if n in flat else j for row in pairs.values() for n, j in enumerate(row)}
    # All joints that both have, not only those that move, for each of the skeletons.
    skins = {j for skin in base.list("skins") for j in skin["joints"]}
    copied_from, posed = {}, None
    for n in range(max(len(row) for row in pairs.values())):
        twin = {rows[0]: to.bones[key][n] for key, rows in by.bones.items() if len(to.bones.get(key, [])) > n}
        twin = {i: j for i, j in twin.items() if n not in flat and (j in skins or not skins)}
        one = same_bones(by, to, twin) if twin else None
        if one:
            copied_from.update(((i, j), (one, by.parent[i] in twin)) for i, j in twin.items())
            posed = posed or one
    ratio = posed or ratio
    lean, drop, hips = {}, 0.0, None
    if not posed:
        lean, drop, legs = lined_up(by, to, {i: pairs[i] for i in found}, set.intersection(*(
            {c["target"].get("node") for c in clip["channels"] if c["target"].get("path") == "rotation"} for clip in clips)))
        if lean and legs:
            ratio = legs                  # Hanging arms make a figure narrower, not smaller.
    if drop:
        # The first joint above a leg that moves about carries the whole figure.
        about = {c["target"].get("node") for clip in clips for c in clip["channels"] if c["target"].get("path") == "translation"}
        hips = by.parent[next(i for i in lean if plain(by.nodes[i]["name"]) in LIMBS[1])]
        while hips != -1 and not (hips in about and hips in found):
            hips = by.parent[hips]
    rests = {}
    # A joint that never moves still stands in the pose of the file.
    for i in {i for i, _ in copied_from} - set(found):
        pairs[i] = to.bones[plain(by.nodes[i]["name"])]
        model.update((j, pairs[i][0] if n in flat else j) for n, j in enumerate(pairs[i]))
    for i in {*found, *(i for i, _ in copied_from)}:
        for j in {model[j] for j in pairs[i]}:
            rests[i, j] = by.rest[i], to.rest[j]
            _, around_by, size_by = by.around(i)
            _, around_to, size_to = to.around(j)
            check(size_by > 0 and size_to > 0, "A node of the model is damaged.")
            up = to.parent[j]
            while up != -1 and not any(up in pairs[k] for k in lean):
                up = to.parent[up] if not any(up in pairs[k] for k in found) else -1
            before = next((lean[k] for k in lean if up in pairs[k]), STILL[1])
            left = unit(times(times(back(around_to), back(before)), around_by))
            right = unit(times(times(back(by.world[i][1]), lean.get(i, STILL[1])), to.world[j][1]))
            if i == hips:
                shift = turned(back(around_to), (0.0, -drop / size_to, 0.0))
                rests[i, j] = by.rest[i], (tuple(a + b for a, b in zip(to.rest[j][0], shift)), *to.rest[j][1:])
            how[i, j] = left, right, ratio * size_by / size_to
            if (i, j) in copied_from:
                one, inner = copied_from[i, j]
                size = one * size_by / size_to
                # Only the first joint stands in something that is no joint, which the files may turn differently.
                left = STILL[1] if inner else left
                how[i, j] = left, STILL[1], size
                rests[i, j] = copy_rests(by.rest[i], to.rest[j], left, size, own / size_to)
    names = [clip.get("name") or f"Clip {k + 1}" for k, clip in enumerate(clips)]
    old = base.list("animations")
    kept = [clip for clip in old if clip.get("name") not in names]
    base.doc["animations"] = list(kept)
    copied = {}
    for clip, title in zip(clips, names):
        made = {"name": title, "samplers": [], "channels": []}
        for c in clip["channels"]:
            path, i = c["target"].get("path"), c["target"].get("node")
            if i not in found or path not in ("translation", "rotation", "scale"):
                continue
            sampler = clip["samplers"][c["sampler"]]
            if sampler["input"] not in copied:
                copied[sampler["input"]] = base.add_accessor(other.values(sampler["input"])[0], "SCALAR")
            source, lanes = other.values(sampler["output"])
            check(lanes == (4 if path == "rotation" else 3), "A clip has the wrong kind of numbers.")
            source = adopt_glb.as_floats(source, other.list("accessors")[sampler["output"]].get("normalized"))
            cubic = sampler.get("interpolation") == "CUBICSPLINE"
            for j in pairs[i]:
                values = carry(source, path, *rests[i, model[j]], how[i, model[j]], cubic)
                made["samplers"].append({**{k: v for k, v in sampler.items() if k == "interpolation"}, "input": copied[sampler["input"]],
                                         "output": base.add_accessor(values, "VEC4" if lanes == 4 else "VEC3")})
                made["channels"].append({"sampler": len(made["samplers"]) - 1, "target": {"node": j, "path": path}})
                plain_node(to, j)
        if made["channels"]:
            hold(base, made, copied_from, pairs, model, by, to, how, rests, own)
            base.doc["animations"].append(made)
    added = [clip["name"] for clip in base.doc["animations"][len(kept):]]
    check(added, "None of the movements fits this character.")
    check(len(base.doc["animations"]) <= 128, "A character takes at most 128 clips.")
    notes = [f"Added {len(added)} movement{'s' if len(added) > 1 else ''}: {', '.join(added[:8])}{' and more' if len(added) > 8 else ''}."]
    if len(kept) < len(old):
        notes.append(f"{len(old) - len(kept)} with the same name replaced.")
    if missing:
        notes.append(f"Joints that this character does not have: {', '.join(missing[:6])}{' and more' if len(missing) > 6 else ''}.")
    if ratio > 1.02 or ratio < .98:
        notes.append(f"The movement was made for a skeleton of another size, so distances are {ratio:.3g} times as long.")
    if passed:
        notes.append(f"The bends of {', '.join(passed[:4])}{' and more' if len(passed) > 4 else ''}, which this character does not have, went into the next joints.")
    if lean:
        notes.append("Arms or legs rest at another angle in the two files. That is evened out.")
    if not posed and bent(by, to, pairs, [i for i in found if by.parent[i] not in lean]) > 20:
        notes.append("The two skeletons rest in different poses. Look at the arms and legs.")
    return base.pack(), notes, added


def hold(base, made, copied_from, pairs, model, by, to, how, rests, tall):
    """A constant key for what a clip leaves alone, where the pose of the file is not the rest of the character."""
    keyed = {(c["target"]["node"], c["target"]["path"]) for c in made["channels"]}
    clocks, whole = {s["input"] for s in made["samplers"]}, None
    for i in sorted({i for i, _ in copied_from}):
        for j in pairs[i]:
            if (i, model[j]) not in copied_from:
                continue
            for k, path in enumerate(("translation", "rotation", "scale")):
                if (j, path) in keyed:
                    continue
                value = carry(array("f", by.rest[i][k]), path, *rests[i, model[j]], how[i, model[j]], False)
                rest = to.rest[j][k]
                if path == "rotation":
                    same = abs(sum(a * b for a, b in zip(value, rest))) > 1 - 1e-6      # 0.16 degrees
                else:
                    slack = 1e-3 * (tall / to.around(j)[2] if path == "translation" else 1)
                    same = all(abs(a - b) < slack for a, b in zip(value, rest))
                if same:
                    continue
                if whole is None:
                    clocks = [base.values(at)[0] for at in clocks]
                    whole = base.add_accessor(array("f", (min(v[0] for v in clocks), max(v[-1] for v in clocks))), "SCALAR")
                made["samplers"].append({"input": whole, "output": base.add_accessor(array("f", [*value, *value]), "VEC4" if k == 1 else "VEC3")})
                made["channels"].append({"sampler": len(made["samplers"]) - 1, "target": {"node": j, "path": path}})
                plain_node(to, j)


def plain_node(to, j):
    """A joint that moves has a place, turn and scale instead of a matrix."""
    node = to.nodes[j]
    if "matrix" in node:
        del node["matrix"]
        node["translation"], node["rotation"], node["scale"] = map(list, to.rest[j])


def copy_rests(rest_by, rest_to, left, size, tall):
    """Rests for `carry` that take places and scales as they are, unless those of the files have nothing in common."""
    place = [size * v for v in turned(left, rest_by[0])]
    near = sqrt(sum((a - b) ** 2 for a, b in zip(place, rest_to[0]))) < .5 * tall
    alike = all(b and .5 < a / b < 2 for a, b in zip(rest_by[2], rest_to[2]))
    pairs = [(a, b) if keep else (still, still) for a, b, still, keep in zip(rest_by, rest_to, STILL, (not near, False, not alike))]
    return tuple(zip(*pairs))


def carry(source, path, rest_by, rest_to, how, cubic):
    """Numbers of one joint of the other file, as this joint has to turn, move or grow."""
    left, right, size = how
    if path == "rotation":
        if min(abs(left[3]), abs(right[3])) > 1 - 1e-9:
            return source
        return array("f", [v for i in range(0, len(source) - 3, 4) for v in times(times(left, source[i:i + 4]), right)])
    out = array("f")
    for i in range(0, len(source) - 2, 3):
        # A curved key has a slope before and after its value. A slope has no resting place.
        slope = cubic and i // 3 % 3 != 1
        v, before, after = source[i:i + 3], (0, 0, 0) if slope else rest_by[path == "scale" and 2 or 0], rest_to[path == "scale" and 2 or 0]
        if path == "translation":
            way = turned(left, [size * (a - b) for a, b in zip(v, before)])
            out.extend(way if slope else [a + b for a, b in zip(after, way)])
        else:
            out.extend(a * c / b if b else c for a, b, c in zip(v, rest_by[2], after))
    return out


def bent(by, to, pairs, found):
    """The largest angle in degrees between the resting directions of the same bone."""
    worst = 0
    for i in found:
        up = by.parent[i]
        if up not in pairs or not pairs[up]:
            continue
        j, k = pairs[i][0], pairs[up][0]
        a = [x - y for x, y in zip(by.world[i][0], by.world[up][0])]
        b = [x - y for x, y in zip(to.world[j][0], to.world[k][0])]
        if to.parent[j] == k:
            worst = max(worst, angle(a, b))
    return worst


def angle(a, b):
    size = sqrt(sum(x * x for x in a) * sum(x * x for x in b))
    return degrees(acos(min(max(sum(x * y for x, y in zip(a, b)) / size, -1), 1))) if size > 1e-12 else 0
