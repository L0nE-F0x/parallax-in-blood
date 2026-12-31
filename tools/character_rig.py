"""Skeleton, poses and follow-through for tools/character.py.

A pose is a flat table of small offsets such as {"chest.rx": 4, "foot*.y": .1}.
A star means both sides, with the right one mirrored. Channels are rx ry rz in
degrees, x y z in model units and sx sy sz (or s) as a change of scale. Feet
stay where they stand unless a pose moves them, so legs always reach the ground.
"""
from math import ceil, cos, exp, pi, sin, sqrt

if __package__:
    from .character_mesh import Clay, Shape, add, between, cross, dot, linear, mix, mul, qinv, qmul, quat, smooth, sub, turn, unit
else:
    from character_mesh import Clay, Shape, add, between, cross, dot, linear, mix, mul, qinv, qmul, quat, smooth, sub, turn, unit

FPS = 30
MIRRORED = ("x", "ry", "rz")
STILL = (0.0, 0.0, 0.0, 1.0)


def mirror(p): return (-p[0], p[1], p[2])


def pose(*tables, **_):
    """Add tables together and expand the stars."""
    out = {}
    for table in tables:
        for key, value in table.items():
            if "*" in key:
                sign = -1 if key.rsplit(".", 1)[1] in MIRRORED else 1
                for name, v in ((key.replace("*", "L"), value), (key.replace("*", "R"), value * sign)):
                    out[name] = out.get(name, 0.0) + v
            else:
                out[key] = out.get(key, 0.0) + value
    return out


def scaled(table, amount): return {k: v * amount for k, v in table.items()}


def keyed(u, *keys):
    """Smooth blend through (time, pose) keys. Times run from 0 to 1."""
    for (a, before), (b, after) in zip(keys, keys[1:]):
        if u <= b:
            break
    t = smooth((u - a) / (b - a))
    before, after = pose(before), pose(after)
    return {k: before.get(k, 0.0) + (after.get(k, 0.0) - before.get(k, 0.0)) * t for k in {**before, **after}}


def wave(u, phase=0.0): return sin(2 * pi * (u - phase))


def bump(u, at, width):
    """1 at `at`, fading to 0 at `width` on either side."""
    return smooth(1 - abs(u - at) / width)


def step(u, reach, duty, lift, heel=14.0, toe=30.0, length=0.05, lead=0.44):
    """One foot over one cycle. It moves straight back at constant speed while
    it stands, so the ground never slides under it. lead is the share of the
    step in front of the hip."""
    u %= 1.0
    if u < duty:
        t = u / duty
        pitch = -heel * (1 - smooth(t / 0.25)) + toe * smooth((t - 0.6) / 0.4)
        return reach * (lead - t), length * abs(sin(pitch * pi / 180)), pitch
    t = (u - duty) / (1 - duty)
    pitch = toe + (-heel - toe) * smooth(t * 1.15)
    # Leaves and lands at ground speed, so there is no jerk at contact.
    speed = -reach / duty * (1 - duty)
    h = (2 * t**3 - 3 * t**2 + 1) * (lead - 1) * reach + (t**3 - 2 * t**2 + t) * speed + (3 * t**2 - 2 * t**3) * lead * reach + (t**3 - t**2) * speed
    return h, length * abs(sin(pitch * pi / 180)) * (1 - sin(pi * t)) + lift * sin(pi * t), pitch


class Figure:
    def __init__(self, spec):
        self.spec, self.size, self.has = spec, spec["proportions"], spec["features"]
        self.color = {name: linear(value) for name, value in spec["colors"].items()}
        self.joints, self.index, self.legs, self.loose, self.base = [], {}, {}, [], {}
        # Extra soft shapes with their cell size, joints that hang straight down, and what a hat covers.
        self.layers, self.hang, self.lid, self.tilt, self.bib = [], [], None, 8, (0, -0.25, 1)
        self.cloth = set()      # points of skirts, which carry nobody
        self.clay, self.shape = Clay(kin=self.kin, close=self.close), Shape()
        self.glow = self.color["accent"]
        self.joint("root", None, (0.0, 0.0, 0.0))

    def joint(self, name, parent, place):
        self.index[name] = len(self.joints)
        self.joints.append((name, self.index[parent] if parent else -1, tuple(map(float, place))))
        return place

    def pair(self, name, parent, place):
        for side, p in (("L", place), ("R", mirror(place))):
            self.joint(name + side, parent.replace("*", side), p)

    def kin(self, a, b):
        if a == b or callable(a) or callable(b):
            return True
        i, j = self.index[a], self.index[b]
        return self.joints[i][1] == j or self.joints[j][1] == i

    def close(self, a, b):
        """Kin, or a joint and its grandparent. Never two legs side by side."""
        up = lambda j: self.joints[j][1] if j is not None and j >= 0 else None
        i, j = self.index[a], self.index[b]
        return self.kin(a, b) or up(up(i)) == j or up(up(j)) == i

    def at(self, name): return self.joints[self.index[name]][2]

    def leg(self, name, bend):
        """legL, leg2L and leg3L are thigh, shin and foot. bend is where the knee points."""
        self.legs[name] = bend

    def plant(self):
        """The skin under an ankle follows the foot alone. A sole that hangs on
        the shin as well slides and tilts while the leg turns over it."""
        for name in self.legs:
            shin, foot = (name[:-1] + n + name[-1] for n in "23")
            mine = [i for i, w in enumerate(self.shape.weights) if w.get(foot, 0.0) > 0.0]
            sole = min((self.shape.points[i][1] for i in mine if self.shape.weights[i][foot] > 0.5), default=0.0)
            tall = max(1e-6, self.at(foot)[1] - sole)
            for i in mine:
                w = self.shape.weights[i]
                off = w.get(shin, 0.0) * (1 - smooth(((self.shape.points[i][1] - sole) / tall - 0.2) / 0.8))
                if off > 0.0:
                    w = self.shape.weights[i] = dict(w)
                    w[foot] += off
                    w[shin] -= off
                    if w[shin] < 0.01:
                        w[foot] += w.pop(shin)

    def swing(self, name, tip, stiff=130.0, damp=9.0, wind=0.0, limit=70.0):
        """Let a joint trail behind the body like a spring. wind bends it back at speed."""
        self.loose.append((name, tip, stiff, damp, wind, limit))

    # World rotation, position and scale of every joint.
    def solve(self, table):
        get, spin, place, scale, local, shift = table.get, [], [], [], [], []
        size = []
        for i, (name, parent, rest) in enumerate(self.joints):
            q = quat(get(name + ".rx", 0.0), get(name + ".ry", 0.0), get(name + ".rz", 0.0))
            s = get(name + ".s", 0.0)
            own = tuple(max(0.02, 1 + s + get(name + a, 0.0)) for a in (".sx", ".sy", ".sz"))
            foot = name[-2:-1] == "3" and name[:-2] + name[-1] in self.legs
            move = (0.0, 0.0, 0.0) if foot else (get(name + ".x", 0.0), get(name + ".y", 0.0), get(name + ".z", 0.0))
            if parent < 0:
                spin.append(q)
                place.append(add(rest, move))
                scale.append(own)
                shift.append(add(rest, move))
            else:
                off = add(sub(rest, self.joints[parent][2]), move)
                place.append(add(place[parent], turn(spin[parent], tuple(a * b for a, b in zip(off, scale[parent])))))
                spin.append(qmul(spin[parent], q))
                scale.append(tuple(a * b for a, b in zip(scale[parent], own)))
                shift.append(off)
            local.append(q)
            size.append(own)
        for name, bend in self.legs.items():
            self.reach(name, bend, table, spin, place, local)
        return {"spin": spin, "place": place, "scale": scale, "local": local, "shift": shift, "size": size}

    def reach(self, name, bend, table, spin, place, local):
        a, b, c = (self.index[name[:-1] + n + name[-1]] for n in ("", "2", "3"))
        parent = self.joints[a][1]
        hip, knee, ankle = (self.joints[i][2] for i in (a, b, c))
        get = lambda k: table.get(f"{name[:-1]}3{name[-1]}.{k}", 0.0)
        goal = add(ankle, (get("x"), get("y"), get("z")))
        free = min(1.0, max(0.0, get("free")))
        tilt = quat(get("rx"), get("ry"), get("rz"))
        # Standing feet belong to the ground, free ones hang from the body.
        ground = add(place[0], turn(spin[0], goal))
        hung = add(place[parent], turn(spin[parent], sub(goal, self.joints[parent][2])))
        goal = mix(ground, hung, free)
        first, second = sub(knee, hip), sub(ankle, knee)
        l1, l2 = sqrt(dot(first, first)), sqrt(dot(second, second))
        root = place[a]
        # A knee folds only so far. A foot that swings passes under its hip and
        # never through it, where the whole leg would whirl over the top.
        flat = ((goal[0] - root[0]) ** 2 + (goal[2] - root[2]) ** 2) / (0.7 * (l1 + l2)) ** 2
        top = max(ankle[1], root[1] - 0.42 * (l1 + l2) * sqrt(max(0.0, 1 - flat)))
        if flat < 1 and goal[1] > top:
            goal = (goal[0], top + (goal[1] - top) * free, goal[2])
        line = sub(goal, root)
        far = min(max(sqrt(dot(line, line)), abs(l1 - l2) + 1e-3), (l1 + l2) * 0.9995)
        line = unit(line)
        out = turn(spin[parent], bend)
        out = unit(sub(out, mul(line, dot(out, line))))
        along = (l1 * l1 - l2 * l2 + far * far) / (2 * far)
        middle = add(root, add(mul(line, along), mul(out, sqrt(max(0.0, l1 * l1 - along * along)))))
        end = add(root, mul(line, far))
        up = qmul(between(turn(spin[parent], first), sub(middle, root)), spin[parent])
        down = qmul(between(turn(up, second), sub(end, middle)), up)
        base = spin[0]
        if free:
            q, r = spin[0], spin[parent]
            if sum(x * y for x, y in zip(q, r)) < 0:
                r = tuple(-v for v in r)
            base = tuple(x + (y - x) * free for x, y in zip(q, r))
            n = sqrt(sum(v * v for v in base))
            base = tuple(v / n for v in base)
        foot = qmul(base, tilt)
        spin[a], spin[b], spin[c] = up, down, foot
        place[b], place[c] = middle, end
        local[a], local[b], local[c] = qmul(qinv(spin[parent]), up), qmul(qinv(up), down), qmul(qinv(down), foot)

    def refresh(self, now, start):
        """Positions below a joint after its rotation changed."""
        moved = {start}
        for i in range(start + 1, len(self.joints)):
            parent = self.joints[i][1]
            if parent in moved:
                moved.add(i)
                now["place"][i] = add(now["place"][parent], turn(now["spin"][parent], tuple(a * b for a, b in zip(now["shift"][i], now["scale"][parent]))))
                now["spin"][i] = qmul(now["spin"][parent], now["local"][i])

    def follow(self, frames, seconds, loop, speed):
        """Springs for tails, ears and cloth. Loops run until they settle."""
        count = len(frames) - 1
        dt, sub_steps = seconds / count, 8
        for name, tip, stiff, damp, wind, limit in self.loose:
            i = self.index[name]
            parent, arm = self.joints[i][1], sub(tip, self.joints[i][2])
            length = sqrt(dot(arm, arm))
            goals = []
            for f in frames:
                q = qmul(f["spin"][parent], f["local"][i])
                goals.append(add(add(f["place"][i], turn(q, arm)), (0.0, 0.0, -wind * speed * length)))
            p, v, h = goals[0], (0.0, 0.0, 0.0), dt / sub_steps
            laps = max(3, ceil(4 / seconds)) if loop else 1
            for lap in range(laps):
                for k in range(count + 1):
                    if k:
                        for s in range(sub_steps):
                            goal = mix(goals[k - 1], goals[k], (s + 1) / sub_steps)
                            v = add(mul(v, exp(-damp * h)), mul(sub(goal, p), stiff * h))
                            p = add(p, mul(v, h))
                    if lap < laps - 1:
                        continue
                    f = frames[k]
                    q = qmul(f["spin"][parent], f["local"][i])
                    now, want = turn(q, arm), sub(p, f["place"][i])
                    bend = between(now, want)
                    angle = 2 * abs(sqrt(max(0.0, 1 - bend[3] ** 2)))
                    top = 2 * sin(limit * pi / 360)
                    if angle > top:
                        want = add(mul(unit(now), 1), mul(sub(unit(want), unit(now)), top / angle))
                        bend = between(now, want)
                    spin = qmul(bend, q)
                    f["spin"][i] = spin
                    f["local"][i] = qmul(qinv(f["spin"][parent]), spin)
                    self.refresh(f, i)

    def within_reach(self, poses):
        """Lower the hips of a loop where a leg is too short for its step."""
        count = len(poses) - 1
        for _ in range(3):
            drops = []
            for table in poses:
                now, need = self.solve(table), 0.0
                for name in self.legs:
                    a, b, c = (self.index[name[:-1] + n + name[-1]] for n in ("", "2", "3"))
                    hip, knee, ankle = (self.joints[i][2] for i in (a, b, c))
                    goal = add(now["place"][0], add(ankle, tuple(table.get(f"{name[:-1]}3{name[-1]}.{k}", 0.0) for k in "xyz")))
                    line = sub(now["place"][a], goal)
                    first, second = sub(knee, hip), sub(ankle, knee)
                    room = ((sqrt(dot(first, first)) + sqrt(dot(second, second))) * 0.998) ** 2 - line[0] ** 2 - line[2] ** 2
                    need = max(need, line[1] - sqrt(max(0.0, room)))
                drops.append(need)
            if max(drops) < 1e-4:
                break
            # Widen, then soften, so the drop always covers the need.
            wide = [max(drops[(i + k) % count] for k in (-2, -1, 0, 1, 2)) for i in range(count)]
            for i, table in enumerate(poses):
                table["hips.y"] = table.get("hips.y", 0.0) - sum(wide[(i + k) % count] * w for k, w in ((-2, 0.1), (-1, 0.2), (0, 0.4), (1, 0.2), (2, 0.1)))
        return poses

    def firm(self, *starts):
        """Some points of the skin that carry a lying body, by joint: no hair, tails or skirts. starts picks joints by name."""
        samples, soft = {}, {row[0] for row in self.loose}
        for v in range(0, len(self.shape.points), 5):
            weights = self.shape.weights[v]
            joint = max(weights, key=weights.get)
            if joint not in soft and v not in self.cloth and (not starts or joint.startswith(starts)):
                samples.setdefault(self.index[joint], []).append(self.shape.points[v])
        return samples

    def lie(self, table):
        """The same pose on its back with head, back, heels and hands all on the ground, however big the head is."""
        back = self.firm("hips", "spine", "chest")
        for key, a, b, part in (("root.rx", -20, 35, self.firm("head")), ("leg3*.z", -0.12, 0.12, self.firm("leg")), ("arm*.rx", 70, -70, self.firm("arm", "fore", "hand", "thumb", "finger"))):
            if not part or not back:
                continue

            def over(v):
                now = self.solve(pose(self.base, table, {key: v}))
                return self.touch(now, part) - self.touch(now, back)

            # b lifts the part and a presses it down.
            for _ in range(12):
                middle = (a + b) / 2
                a, b = (middle, b) if over(middle) < 0 else (a, middle)
            table = pose(table, {key: (a + b) / 2})
        return table

    def touch(self, now, samples):
        """Height of the lowest sampled point of the skin."""
        low = 1e9
        for i, points in samples.items():
            q, p, s, rest = now["spin"][i], now["place"][i], now["scale"][i], self.joints[i][2]
            for point in points:
                low = min(low, p[1] + turn(q, tuple((a - b) * c for a, b, c in zip(point, rest, s)))[1])
        return low

    def record(self, name, seconds, make, loop=True, speed=0.0, settle=False):
        """Sample a pose function of time into glTF tracks."""
        count = max(2, round(seconds * FPS))
        poses = [pose(self.base, make(i / count)) for i in range(count + 1)]
        if self.legs and loop and speed:
            poses = self.within_reach(poses)
        frames = [self.solve(p) for p in poses]
        for joint in self.hang:
            i = self.index[joint]
            for f in frames:
                f["local"][i] = qmul(qinv(f["spin"][self.joints[i][1]]), f["spin"][0] if not settle else STILL)
                self.refresh(f, self.joints[i][1])
        self.follow(frames, seconds, loop, speed)
        if settle:
            samples = self.firm()
            for i, f in enumerate(frames):
                low = self.touch(f, samples)
                lift = -low * smooth((i / count - 0.35) / 0.3) if low > 0 else -low
                f["shift"][0] = add(f["shift"][0], (0.0, lift, 0.0))
        tracks = {}
        for i, (joint, parent, rest) in enumerate(self.joints):
            base = sub(rest, self.joints[parent][2]) if parent >= 0 else rest
            for path, still, rows in (("rotation", STILL, [f["local"][i] for f in frames]),
                                      ("translation", base, [f["shift"][i] for f in frames]),
                                      ("scale", (1.0, 1.0, 1.0), [f["size"][i] for f in frames])):
                rows = [tuple(round(v, 6) for v in r) for r in rows]
                if path == "rotation":
                    for k in range(1, len(rows)):
                        if sum(x * y for x, y in zip(rows[k], rows[k - 1])) < 0:
                            rows[k] = tuple(-v for v in rows[k])
                if all(max(abs(x - y) for x, y in zip(r, rows[0])) < 2e-5 for r in rows):
                    if max(abs(x - y) for x, y in zip(rows[0], still)) < 2e-5:
                        continue
                    rows = rows[:1] * 2
                tracks[(joint, path)] = rows
        return seconds, tracks
