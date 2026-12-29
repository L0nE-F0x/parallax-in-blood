"""Give a character the movements of another GLB with the same skeleton.

Joints are found by name. Bone lengths, size and the way a program turns its
bones may differ: only the turn away from the resting pose is taken over.
tools/adopt_glb.py and the MCP tool project_animation use this.
"""
from array import array
from math import acos, degrees, sqrt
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
    size, own = extent(by, found), extent(to, [i for f in found for i in pairs[f][:1]])
    check(size > 0 and own > 0, "The skeletons cannot be compared.")
    ratio, how = own / size, {}
    # Clothes often bring a second skeleton with the same names. Some files leave its bones in one point: it follows the first.
    flat = {n for n in range(1, max(len(row) for row in pairs.values()))
            if extent(to, [i for f in found for i in pairs[f][n:n + 1]]) < own * 1e-6}
    model = {j: row[0] if n in flat else j for row in pairs.values() for n, j in enumerate(row)}
    for i in found:
        for j in {model[j] for j in pairs[i]}:
            _, around_by, size_by = by.around(i)
            _, around_to, size_to = to.around(j)
            check(size_by > 0 and size_to > 0, "A node of the model is damaged.")
            left = unit(times(back(around_to), around_by))
            right = unit(times(back(by.world[i][1]), to.world[j][1]))
            how[i, j] = left, right, ratio * size_by / size_to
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
                values = carry(source, path, by.rest[i], to.rest[model[j]], how[i, model[j]], cubic)
                made["samplers"].append({**{k: v for k, v in sampler.items() if k == "interpolation"}, "input": copied[sampler["input"]],
                                         "output": base.add_accessor(values, "VEC4" if lanes == 4 else "VEC3")})
                made["channels"].append({"sampler": len(made["samplers"]) - 1, "target": {"node": j, "path": path}})
                node = to.nodes[j]
                if "matrix" in node:
                    del node["matrix"]
                    node["translation"], node["rotation"], node["scale"] = map(list, to.rest[j])
        if made["channels"]:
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
    if bent(by, to, pairs, found) > 20:
        notes.append("The two skeletons rest in different poses. Look at the arms and legs.")
    return base.pack(), notes, added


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
        size = sqrt(sum(x * x for x in a) * sum(x * x for x in b))
        if size > 1e-12 and to.parent[j] == k:
            worst = max(worst, degrees(acos(min(max(sum(x * y for x, y in zip(a, b)) / size, -1), 1))))
    return worst
