"""Body plans and clips for tools/character.py: humanoid, quadruped, bird, blob."""
from math import atan2, cos, pi, sin

if __package__:
    from .character_gear import dress
    from .character_mesh import GLOSS, GLOW, MATTE, METAL, TAU, Clay, add, between, mix, mul, pack_glb, quat, qmul, shade, smooth, sub, turn, unit
    from .character_rig import Figure, bump, keyed, mirror, pose, scaled, step, wave
else:
    from character_gear import dress
    from character_mesh import GLOSS, GLOW, MATTE, METAL, TAU, Clay, add, between, mix, mul, pack_glb, quat, qmul, shade, smooth, sub, turn, unit
    from character_rig import Figure, bump, keyed, mirror, pose, scaled, step, wave

WHITE = (0.95, 0.95, 0.95)
SHUT = {"eyes.sy": -0.9}
LIFE = {"cheerful": 1.15, "calm": 0.8, "fierce": 1.0, "sleepy": 0.6, "shy": 0.75}


def on(fig, origin, yaw, pitch, clay=None):
    """Point and normal where a look direction leaves the body."""
    clay, y, p = clay or fig.clay, yaw * pi / 180, pitch * pi / 180
    at = clay.reach(origin, (sin(y) * cos(p), sin(p), cos(y) * cos(p)))
    return at, clay.normal(at)


def face(fig, center, size, yaw=25, pitch=-6, eye=(0.03, 0.043), blush=(38, -24)):
    """Eyes, brows and cheeks in the mood of the character."""
    shape, mood, dark = fig.shape, fig.spec["mood"], fig.color["eyes"]
    w, h, d = eye[0] * size, eye[1] * size, 0.02 * size
    fig.eyes = []
    p, _ = on(fig, center, yaw, pitch)
    # Eyes close by getting flat, about this joint.
    fig.joint("eyes", "head", (0, p[1], p[2] - d))
    for s in (1, -1):
        p, n = on(fig, center, yaw * s, pitch)
        rot = between((0, 0, 1), n)
        shape.ball(add(p, mul(n, -d * 0.35)), (w, h, d), dark, "eyes", GLOSS, rot, 16, 10)
        glint = add(p, mul(n, d * 0.45))
        shape.ball(add(glint, turn(rot, (w * 0.3, h * 0.38, -d * 0.12))), (w * 0.36, h * 0.3, d * 0.3), WHITE, "eyes", GLOSS, rot, 10, 6)
        shape.ball(add(glint, turn(rot, (-w * 0.32, -h * 0.4, -d * 0.1))), (w * 0.17, h * 0.13, d * 0.25), WHITE, "eyes", GLOSS, rot, 8, 5)
        fig.eyes.append((p, n))
        if mood in ("fierce", "shy", "sleepy"):
            slope = {"fierce": 13, "shy": -10, "sleepy": -4}[mood]
            rise = 24 if mood != "fierce" else 19
            path = []
            for k in range(6):
                t = k / 5
                q, m = on(fig, center, s * (yaw - 13 + 27 * t), pitch + rise + slope * (t - 0.5) + 4 * sin(pi * t))
                path.append(add(q, mul(m, 0.009 * size)))
            shape.tube(path, [size * v for v in (0.006, 0.011, 0.013, 0.012, 0.01, 0.006)], fig.color["dark"], "head", segments=8)
        if blush:
            q, _ = on(fig, center, blush[0] * s, blush[1])
            rosy = mix(fig.color["main"], (1.0, 0.16, 0.13), 0.42 if mood in ("cheerful", "shy") else 0.22)
            fig.clay.paint(q, (0.036 * size, 0.024 * size, 0.04 * size), rosy, edge=0.7)
    fig.base["eyes.sy"] = {"sleepy": -0.5, "fierce": -0.16, "calm": -0.06}.get(mood, 0.0)


def smile(fig, center, size, pitch=-28, width=15, color=(0.12, 0.02, 0.025)):
    mood = fig.spec["mood"]
    lips(fig, *on(fig, center, 0, pitch), size)
    bend = {"cheerful": 7, "calm": 4, "fierce": -4, "sleepy": 2, "shy": 3}[mood]
    path = []
    for k in range(9):
        t = k / 4 - 1
        p, n = on(fig, center, width * t, pitch + bend * t * t)
        path.append(add(p, mul(n, 0.001 * size)))
    if mood == "cheerful":
        # An open grin: the curve, closed by a straight upper lip.
        ring = path + [mix(path[-1], path[0], k / 6) for k in range(1, 6)]
        lift = [on(fig, center, 0, pitch + bend * 0.6)[1]] * len(ring)
        ring = [add(p, mul(n, 0.004 * size)) if i >= len(path) else p for i, (p, n) in enumerate(zip(ring, lift))]
        for i in range(len(path), len(ring)):
            t = (i - len(path) + 1) / 6
            p, n = on(fig, center, width * (1 - 2 * t), pitch + bend)
            ring[i] = add(p, mul(n, 0.001 * size))
        middle, n = on(fig, center, 0, pitch + bend * 0.55)
        points = ring + [add(middle, mul(n, 0.0025 * size))]
        faces = [(len(ring), i, (i + 1) % len(ring)) for i in range(len(ring))]
        fig.shape.add([add(p, mul(n, 0.0015 * size)) for p in points], faces, color, "head", crease=80)
        fig.shape.tube(ring, 0.0045 * size, color, "head", segments=6, closed=True)
        t, m = on(fig, center, 0, pitch + 1.8)
        fig.shape.ball(add(t, mul(m, 0.0005 * size)), (0.02 * size, 0.009 * size, 0.005 * size), (0.75, 0.12, 0.13), "head", rot=between((0, 0, 1), m), segments=10, rings=6)
    else:
        fig.shape.tube(path, [0.004 * size] + [0.006 * size] * 7 + [0.004 * size], color, "head", segments=8)


def lips(fig, at, normal, size):
    """A shut mouth for whoever speaks: flat behind the drawn line until its joint
    is stretched. It is modelled upright and tilted onto the face by the pose, so
    that it opens along the skin."""
    fig.joint("mouth", "head", add(at, (0, 0.003 * size, 0)))
    fig.shape.ball(at, (0.03 * size, 0.0042 * size, 0.003 * size), (0.12, 0.02, 0.025), "mouth", segments=14, rings=8)
    fig.shape.ball(add(at, (0, -0.0018 * size, 0.0017 * size)), (0.017 * size, 0.0016 * size, 0.0019 * size), (0.75, 0.12, 0.13), "mouth", segments=10, rings=6)
    fig.base["mouth.rx"] = atan2(-normal[1], normal[2]) * 180 / pi


def snout(fig, tip, radii, size, color):
    """A muzzle with a wet nose and a mouth. Call before `face`."""
    fig.clay.ball(tip, radii, "head", color)
    front = add(tip, (0, radii[1] * 0.42, radii[2] * 0.86))
    fig.shape.ball(front, (0.024 * size, 0.017 * size, 0.015 * size), fig.color["dark"], "head", GLOSS, segments=14, rings=8)
    lift = {"cheerful": 1.0, "calm": 0.7, "fierce": -0.3, "sleepy": 0.4, "shy": 0.5}[fig.spec["mood"]]
    ink = (0.05, 0.015, 0.015)
    for s in (1, -1):
        path = []
        for k in range(6):
            t = k / 5
            x = s * radii[0] * 0.62 * t
            y = tip[1] - radii[1] * (0.36 + 0.34 * sin(pi * t * 0.75) - 0.28 * lift * t)
            path.append(add(fig.clay.reach((0, tip[1], tip[2] - radii[2] * 0.3), unit((x, y - tip[1], radii[2] * 1.1))), (0, 0, 0.001)))
        fig.shape.tube(path, [0.0042 * size] * 5 + [0.003 * size], ink, "head", segments=6)
    under = fig.clay.reach((0, tip[1], tip[2] - radii[2] * 0.3), unit((0, -radii[1] * 0.5, radii[2] * 1.1)))
    lips(fig, under, fig.clay.normal(under), size)


def ears(fig, style, center, radii, size, colors):
    """Ears or horns on a head. Long ones trail behind the motion."""
    if style == "none":
        return
    rx, ry, _ = radii
    outer, inner = colors
    clay, k = fig.clay, size
    spots = {
        "round": (0.72, 0.72, 0.0), "cat": (0.56, 0.76, 0.0), "fox": (0.56, 0.76, 0.0), "bunny": (0.36, 0.86, -0.1),
        "floppy": (0.78, 0.5, 0.0), "elf": (0.96, 0.0, -0.05), "horns": (0.5, 0.8, 0.1),
    }
    fx, fy, fz = spots[style]
    hats = [a for a in fig.spec["accessories"] if a in ("cap", "wizard_hat", "helmet")]
    upright = style in ("round", "cat", "fox")
    if upright and hats and hats[0] != "cap":
        return  # A brim or steel leaves only the tips, which look like spikes.
    root = add(center, (rx * fx, ry * fy, radii[2] * fz))
    if upright and hats:
        # Through a cap the whole ear shows, so it starts at the cloth.
        root = add(root, mul(unit((fx, fy + 0.2, 0)), 0.045 * size))
    tips = {
        "round": (0.035, 0.05, 0), "cat": (0.045, 0.1, 0), "fox": (0.05, 0.15, 0), "bunny": (0.03, 0.25, -0.03),
        "floppy": (0.075, -0.1, 0.0), "elf": (0.13, 0.05, -0.03), "horns": (0.06, 0.12, 0.0),
    }
    tip = add(root, mul(tips[style], k))
    fig.pair("ear", "head", root)
    for side in (1, -1):
        flip = (lambda p: p) if side == 1 else mirror
        name = "earL" if side == 1 else "earR"
        a, b = flip(root), flip(tip)
        if style == "round":
            c = flip(add(root, mul((0.022, 0.03, 0), k)))
            clay.ball(c, (0.056 * k, 0.056 * k, 0.03 * k), name, outer)
            clay.paint(add(c, (0, 0, 0.03 * k)), (0.034 * k, 0.034 * k, 0.03 * k), inner, (name,))
        elif style in ("cat", "fox"):
            wide = (0.05 if style == "cat" else 0.056) * k
            rot = quat(0, 0, -side * (22 if style == "cat" else 16))
            fig.shape.lathe([(wide, -0.035 * k), (wide * 0.98, 0.0), (wide * 0.72, tips[style][1] * k * 0.42), (wide * 0.36, tips[style][1] * k * 0.8), (0.005 * k, tips[style][1] * k * 1.05), (0.0, tips[style][1] * k * 1.06)],
                            a, lambda p, a=a: fig.color["dark"] if style == "fox" and p[1] > a[1] + 0.105 * k else outer, name, rot=rot, squash=(1, 0.52), crease=60, segments=16)
            # The inside lies on the front of the ear, with its rim just under the surface.
            tall, rows, cols, points, faces = tips[style][1] * k, 8, 7, [], []
            line = [(-0.035 * k, wide), (0.0, wide * 0.98), (tall * 0.42, wide * 0.72), (tall * 0.8, wide * 0.36), (tall * 1.05, 0.005 * k)]
            for i in range(rows):
                h = tall * (-0.12 + 0.88 * i / (rows - 1))
                r = next(p[1] + (q[1] - p[1]) * (h - p[0]) / (q[0] - p[0]) for p, q in zip(line, line[1:]) if h <= q[0])
                for j, across in enumerate((-1, -0.94, -0.5, 0, 0.5, 0.94, 1)):
                    u = across * 0.68 * (1 - (i / (rows - 1)) ** 3)
                    rim = i in (0, rows - 1) or j in (0, cols - 1)
                    points.append(add(a, turn(rot, (u * r, h, 0.52 * r * (1 - u * u) ** 0.5 + (-0.01 if rim else 0.003) * k))))
            for i in range(rows - 1):
                for j in range(cols - 1):
                    c = i * cols + j
                    faces += [(c, c + 1, c + cols + 1), (c, c + cols + 1, c + cols)]
            fig.shape.add(points, faces, inner, name, crease=70)
        elif style == "bunny":
            clay.ball(mix(a, b, 0.52), (0.036 * k, 0.15 * k, 0.022 * k), name, outer, quat(6, 0, -side * 7))
            clay.paint(add(mix(a, b, 0.55), (0, 0, 0.022 * k)), (0.019 * k, 0.11 * k, 0.02 * k), inner, (name,), rot=quat(6, 0, -side * 7))
        elif style == "floppy":
            clay.ball(add(mix(a, b, 0.6), (0, 0, 0)), (0.03 * k, 0.095 * k, 0.055 * k), name, outer, quat(0, 0, side * 24))
        elif style == "elf":
            clay.limb(a, b, 0.028 * k, 0.006 * k, name, outer)
        else:
            path = [flip(add(root, mul(p, k))) for p in ((-0.01, -0.02, 0), (0.02, 0.03, 0.005), (0.045, 0.07, 0.012), (0.045, 0.115, 0.03))]
            fig.shape.tube(path, [0.028 * k, 0.024 * k, 0.016 * k, 0.003 * k], fig.color["accent"], name, segments=12, crease=70)
        if style in ("bunny", "floppy", "fox", "cat", "round", "elf"):
            soft = {"bunny": (90, 6, 0.35), "floppy": (70, 5, 0.5)}.get(style, (260, 14, 0.12))
            fig.swing(name, b, soft[0], soft[1], soft[2], 60 if style in ("bunny", "floppy") else 22)


def tail(fig, style, root, out, size, color, tip):
    """A tail that leaves the body at `root` towards `out`."""
    if style == "none":
        return
    k = size
    if style == "stub":
        fig.joint("tail", "hips", root)
        c = add(root, mul(unit(out), 0.035 * k))
        fig.clay.ball(c, 0.05 * k, "tail", tip)
        fig.swing("tail", c, 260, 12, 0.1, 25)
        return
    long = 0.13 if style == "fluffy" else 0.12
    way, points = unit(out), [root]
    for n in range(3):
        points.append(add(points[-1], mul(way, long * k)))
    parent = "hips"
    for n in range(3):
        name = f"tail{n + 1}"
        fig.joint(name, parent, points[n])
        parent = name
    sizes = (0.032, 0.062, 0.074, 0.012) if style == "fluffy" else (0.024, 0.02, 0.018, 0.018)
    for n in range(3):
        fig.clay.limb(points[n], points[n + 1], sizes[n] * k, sizes[n + 1] * k, f"tail{n + 1}", color)
        fig.swing(f"tail{n + 1}", points[n + 1], 130 - n * 25, 7, 0.3, 55)
    # Straight in the bind pose and curled by the standing one, so it bends smoothly both ways.
    fig.base.update({"tail2.rx": 26, "tail3.rx": 28})
    if style == "fluffy":
        fig.clay.paint(mix(points[2], points[3], 0.85), (0.09 * k, 0.075 * k, 0.09 * k), tip, ("tail3",), 0.8)
    else:
        fig.clay.ball(points[3], 0.032 * k, "tail3", tip)


def blink(u, *times): return scaled(SHUT, max(bump(u, t, 0.022) for t in times))


# ---- humanoid ---------------------------------------------------------------

def humanoid(spec):
    fig = Figure(spec)
    z, has, c = fig.size, fig.has, fig.color
    head, body, legs, arms, wide = (z[k] for k in ("head", "body", "legs", "arms", "width"))
    w = 0.6 + 0.4 * wide
    ankle, long = 0.052, 0.098 * legs
    hip = ankle + long * 1.94
    fig.joint("hips", "root", (0, hip + 0.015, 0))
    fig.joint("spine", "hips", (0, hip + 0.06 * body, 0))
    fig.joint("chest", "spine", (0, hip + 0.125 * body, 0))
    neck = hip + 0.2 * body
    fig.joint("head", "chest", (0, neck, 0.005))
    skull = (0, neck + 0.15 * head, 0.012)
    r = (0.178 * head, 0.165 * head, 0.165 * head)
    lx = 0.05 + 0.012 * wide
    fig.pair("leg", "hips", (lx, hip, 0))
    fig.pair("leg2", "leg*", (lx, ankle + long * 0.97, 0.012))
    fig.pair("leg3", "leg2*", (lx, ankle, 0))
    shoulder = (0.078 * wide + 0.012, neck - 0.028 * body, 0)
    way = (0.78, -0.62, 0)
    elbow = add(shoulder, mul(way, 0.092 * arms))
    wrist = add(elbow, mul(way, 0.09 * arms))
    fig.pair("arm", "chest", shoulder)
    fig.pair("fore", "arm*", elbow)
    fig.pair("hand", "fore*", wrist)
    fig.pair("fingers", "hand*", add(wrist, mul(way, 0.034)))
    fig.pair("fingers2", "fingers*", add(wrist, mul(way, 0.056)))
    fig.pair("thumb", "hand*", add(wrist, add(mul(way, 0.004), (0, 0.004, 0.026))))
    for s in "LR":
        fig.leg("leg" + s, (0.12 if s == "L" else -0.12, 0, 1))
    outfit, skin = has["outfit"], c["main"]
    shirt = {"tunic": c["outfit"], "robe": c["outfit"], "armor": shade(c["outfit"], -0.45), "overalls": c["second"]}[outfit]
    pants = {"tunic": shade(c["second"], -0.35), "robe": c["outfit"], "armor": shade(c["outfit"], -0.3), "overalls": c["outfit"]}[outfit]
    clay = fig.clay
    clay.ball(skull, r, "head", skin)
    clay.ball(add(skull, (0, -0.075 * head, 0.03 * head)), (0.13 * head, 0.085 * head, 0.12 * head), "head", skin)
    clay.limb((0, neck - 0.03, 0), (0, neck + 0.05, 0), 0.036, 0.04, "head", skin)
    clay.ball((0, hip + 0.02, 0), (0.088 * w * wide, 0.07 * body, 0.074 * w), "hips", c["outfit"])
    clay.ball((0, hip + 0.082 * body, 0.002), (0.082 * w * wide, 0.066 * body, 0.07 * w), "spine", shirt)
    clay.ball((0, hip + 0.142 * body, 0), (0.088 * w * wide, 0.06 * body, 0.068 * w), "chest", shirt)
    for s in (1, -1):
        side, flip = ("L", lambda p: p) if s == 1 else ("R", mirror)
        clay.limb(flip(shoulder), flip(elbow), 0.034, 0.03, "arm" + side, shirt)
        clay.limb(flip(elbow), flip(wrist), 0.031, 0.029, "fore" + side, shirt if outfit != "armor" else c["outfit"])
        # A mitten: a palm, four fingers in one that bend twice, and a thumb.
        clay.ball(flip(add(wrist, mul(way, 0.016))), (0.035, 0.036, 0.04), "hand" + side, skin)
        clay.limb(flip(add(wrist, mul(way, 0.036))), flip(add(wrist, mul(way, 0.056))), 0.029, 0.026, "fingers" + side, skin)
        clay.limb(flip(add(wrist, mul(way, 0.058))), flip(add(wrist, mul(way, 0.07))), 0.025, 0.02, "fingers2" + side, skin)
        clay.limb(flip(add(wrist, add(mul(way, 0.006), (0, 0.006, 0.03)))), flip(add(wrist, add(mul(way, 0.026), (0, 0.004, 0.05)))), 0.016, 0.014, "thumb" + side, skin)
        knee, foot = fig.at("leg2" + side), fig.at("leg3" + side)
        # A thigh stays inside its skirt, and a boot goes over the trouser leg.
        skirted = boot = outfit != "overalls"
        hip_at = add(fig.at("leg" + side), (0, -0.016 * skirted, 0))
        clay.limb(hip_at, mix(hip_at, knee, 0.8) if boot else knee, (0.033 if skirted else 0.041) * w, (0.03 if boot else 0.036) * w, "leg" + side, pants)
        clay.limb(knee, add(foot, (0, 0.012, 0)), (0.043 if boot else 0.037) * w, 0.037 * w, "leg2" + side, c["dark"] if outfit != "overalls" else pants)
        clay.ball(add(foot, (0, -0.012, 0.024)), (0.041 * w, 0.04, 0.066), "leg3" + side, c["dark"])
        # Cuffs and soles read well from a distance.
        cuff = add(wrist, mul(way, -0.016))
        fig.shape.lathe([(0.03, -0.014), (0.0415, -0.012), (0.0415, 0.012), (0.03, 0.014)], flip(cuff), c["accent"], "fore" + side, rot=between((0, 1, 0), flip(way)), segments=16)
        fig.shape.lathe([(0.0, 0.0), (0.9, 0.0), (1.0, 0.006), (1.0, 0.014), (0.93, 0.02)], (foot[0], 0.0, foot[2] + 0.024), shade(c["dark"], 0.35), "leg3" + side, squash=(0.043 * w, 0.067), segments=20)
    beast = has["ears"] in ("round", "cat", "fox", "bunny", "floppy") and has["hair"] == "none"
    if beast:
        snout(fig, add(skull, (0, -0.05 * head, 0.135 * head)), (0.066 * head, 0.047 * head, 0.055 * head), head, c["second"])
    face(fig, skull, head, yaw=24, pitch=-9, eye=(0.028, 0.045), blush=(41, -28))
    if not beast:
        smile(fig, skull, head, pitch=-34, width=13)
        fig.shape.ball(add(on(fig, skull, 0, -19)[0], (0, 0, 0.001)), (0.014 * head, 0.011 * head, 0.011 * head), shade(skin, -0.12), "head", segments=10, rings=6)
    ears(fig, has["ears"], skull, r, head * (0.7 + 0.3 * z["ears"]), (skin if beast or has["ears"] == "elf" else c["hair"], c["second"] if beast else mix(skin, (1, 0.4, 0.4), 0.3)))
    if has["ears"] in ("none", "horns"):
        for s in (1, -1):
            p, n = on(fig, skull, 88 * s, -12)
            clay.ball(p, (0.016 * head, 0.03 * head, 0.024 * head), "head", skin)
    hair = haircut(fig, has["hair"], skull, head)
    tail(fig, has["tail"], (0, hip + 0.02, -0.06), (0, 0.15, -1), 0.9 * z["tail"], skin if beast else c["hair"], c["second"])
    clothes(fig, outfit, hip, neck, body, wide, w, shoulder, long, ankle)
    fig.head, fig.head_size, fig.top = skull, r, hair
    fig.neck = (0, neck + 0.006, 0.0)
    fig.back = (0, hip + 0.12 * body, 0)
    fig.scale = head
    fig.waist = hip
    fig.long = long * 2
    fig.collar = "chest"
    fig.cape = ("chest", (0, neck - 0.022 * body, -0.078 * w), 0.075 * wide + 0.02, neck - 0.1, 0.16)
    fig.pack = ("chest", (0, hip + 0.12 * body, -0.068 * w), (0, 0, -1))
    fig.wrist, fig.way = wrist, way
    shoes = ("leg3",) if outfit == "overalls" else ("leg2", "leg3")

    def region(name):
        base = name[:-1] if name[-1] in "LR" else name
        return ("shoes" + name[-1] if base in shoes else "trousers" if base in ("hips", "leg", "leg2") else "shirt" if base in ("spine", "chest", "arm", "fore")
                else "hand" + name[-1] if base in ("hand", "fingers", "fingers2", "thumb") else "tail" if base.startswith("tail") else "head")

    fig.regions = region
    # Hands hang half closed.
    fig.base.update(pose(fig.base, {"fingers*.rz": -16, "fingers2*.rz": -20}))
    fig.base.update(pose(fig.base, {"arm*.rz": -36, "arm*.rx": 4, "fore*.rx": -16, "leg3*.x": 0.006, "hips.y": -0.006}))
    mood = spec["mood"]
    fig.base = pose(fig.base, {
        "fierce": {"chest.rx": 7, "head.rx": -4, "arm*.rz": 9, "leg3*.x": 0.018, "fore*.rx": -14},
        "sleepy": {"head.rx": 9, "chest.rx": 6, "arm*.rz": -5}, "shy": {"head.rx": 8, "leg3*.x": -0.012, "fore*.rx": -34, "arm*.rz": -6, "arm*.ry": -18},
        "calm": {}, "cheerful": {"head.rx": -3, "arm*.rz": 5}}[mood])
    return fig, two_legs


def haircut(fig, style, skull, k):
    """Hair is its own soft shape, so the hairline stays crisp. Returns its clay."""
    if style == "none":
        return None
    hair, c = Clay(0.016 * k, 0.02), fig.color["hair"]
    put = lambda p: add(skull, mul(p, k))
    if style != "mohawk":
        hair.ball(put((0, 0.034, -0.034)), (0.193 * k, 0.168 * k, 0.168 * k), "head", c)
    if style in ("short", "bob", "ponytail"):
        for a, b, ra, rb in (((0.02, 0.15, 0.1), (0.115, 0.085, 0.135), 0.045, 0.018), ((0.0, 0.155, 0.1), (0.02, 0.09, 0.168), 0.045, 0.016),
                             ((-0.02, 0.155, 0.1), (-0.105, 0.09, 0.14), 0.045, 0.02)):
            hair.limb(put(a), put(b), ra * k, rb * k, "head", c)
    if style == "short":
        for a, b in (((0, 0.17, -0.02), (0.03, 0.225, -0.05)), ((0.03, 0.16, -0.1), (0.05, 0.2, -0.16)), ((0, 0.02, -0.17), (0.02, -0.06, -0.19))):
            hair.limb(put(a), put(b), 0.04 * k, 0.008 * k, "head", c)
    if style == "bob":
        for s in (1, -1):
            hair.limb(put((0.15 * s, 0.03, -0.01)), put((0.158 * s, -0.115, 0.02)), 0.05 * k, 0.04 * k, "head", c)
        hair.ball(put((0, -0.05, -0.09)), (0.175 * k, 0.115 * k, 0.1 * k), "head", c)
    if style == "ponytail":
        fig.joint("hair", "head", put((0, 0.09, -0.19)))
        hair.ball(put((0, 0.09, -0.2)), 0.045 * k, "head", c)
        hair.limb(put((0, 0.09, -0.23)), put((0, -0.02, -0.29)), 0.045 * k, 0.062 * k, "hair", c)
        hair.limb(put((0, -0.02, -0.29)), put((0, -0.16, -0.28)), 0.062 * k, 0.01 * k, "hair", c)
        fig.swing("hair", put((0, -0.1, -0.28)), 90, 6, 0.45, 60)
        fig.shape.tube([put((0.045 * cos(TAU * i / 12), 0.095 + 0.043 * sin(TAU * i / 12), -0.205)) for i in range(12)], 0.012 * k, fig.color["accent"], "head", closed=True, segments=8)
    if style == "spiky":
        # A few thick tufts, all combed up and to one side like a wave.
        for root, tip, size in (((-0.075, 0.125, 0.1), (0.105, 0.135, 0.205), 0.06), ((-0.04, 0.15, 0.05), (0.16, 0.225, 0.13), 0.075),
                                ((-0.05, 0.16, -0.03), (0.15, 0.3, 0.02), 0.085), ((-0.03, 0.12, -0.11), (0.17, 0.235, -0.12), 0.08),
                                ((-0.02, 0.03, -0.14), (0.15, 0.08, -0.215), 0.07)):
            mid = add(mix(root, tip, 0.5), (-0.02, 0.035, 0.0))
            hair.limb(put(root), put(mid), size * k, size * 0.74 * k, "head", c)
            hair.limb(put(mid), put(tip), size * 0.74 * k, 0.012 * k, "head", c)
    if style == "mohawk":
        for i in range(7):
            a = (-0.55 + i * 0.36)
            d = (0, cos(a), -sin(a))
            hair.limb(put(mul(d, 0.13)), put(mul(d, 0.255 - 0.012 * abs(i - 2))), 0.036 * k, 0.012 * k, "head", c)
    fig.layers.append((hair, 1 / 62 * max(0.8, k)))
    return hair


def skirt(fig, top, hem, r0, r1, deep, color, trim, low=False):
    """An open cloth cone that follows the legs."""
    knee = fig.at("leg2L")[1]
    half = fig.at("legL")[0]

    def follow(p):
        t = smooth((top - 0.006 - p[1]) / max(0.04, (top - hem) * 0.62)) * 0.93
        left = smooth(0.5 + p[0] / (half * 3.2))
        shin = smooth((knee + 0.03 - p[1]) / 0.1) * 0.4 if low else 0.0
        out = {"hips": 1 - t}
        for side, share in (("L", left), ("R", 1 - left)):
            out["leg" + side] = t * share * (1 - shin)
            out["leg2" + side] = t * share * shin
        return {k: v for k, v in out.items() if v > 0.001}

    first = len(fig.shape.points)
    rows = 7 if low else 4
    out = [(r0 + (r1 - r0) * (i / rows) ** 0.8, top + (hem - top) * i / rows) for i in range(rows + 1)]
    band = 0.022
    side = [p for p in out if p[1] > hem + band * 1.3] + [(r1 - (r1 - r0) * band / (top - hem), hem + band)]
    fig.shape.lathe(side[::-1], (0, 0, 0), color, follow, squash=(1, deep), segments=28, crease=60)
    edge = [(r1 - 0.02, hem + band * 1.6), (r1 - 0.012, hem), (r1 + 0.004, hem - 0.002), (r1 + 0.005, hem + 0.004), (r1 - (r1 - r0) * band / (top - hem) + 0.004, hem + band), (r1 - (r1 - r0) * band / (top - hem) - 0.002, hem + band + 0.003)]
    fig.shape.lathe(edge, (0, 0, 0), trim, follow, squash=(1, deep), segments=28)
    inner = [(p[0] - 0.012, p[1]) for p in out]
    fig.shape.lathe(inner, (0, 0, 0), shade(color, -0.45), follow, squash=(1, deep), segments=28, crease=60)
    fig.cloth.update(range(first, len(fig.shape.points)))


def belt(fig, y, color, joint, buckle=None, thick=0.011):
    ring = []
    for i in range(24):
        d = (sin(TAU * i / 24), 0, cos(TAU * i / 24))
        ring.append(add(fig.clay.reach((0, y, 0), d), mul(d, thick * 0.35)))
    # A tail or an arm at this height does not count as waist.
    size = lambda p: (p[0] ** 2 + p[2] ** 2) ** 0.5
    most = sorted(map(size, ring))[len(ring) // 2] * 1.2
    ring = [(p[0] * min(1, most / size(p)), y, p[2] * min(1, most / size(p))) for p in ring]
    fig.shape.tube(ring, thick, color, joint, closed=True, segments=8, flat=1.4)
    if buckle:
        p = ring[0]
        square = [(-0.02, -0.018), (0.02, -0.018), (0.02, 0.018), (-0.02, 0.018)]
        fig.shape.slab(square, 0.006, add(p, (0, 0, thick * 0.9)), (0, 0, 0, 1), buckle, joint, METAL)


def plate(fig, low, high, color, widest):
    """A breastplate a little outside the body. The arms do not count."""
    rows, n, points, faces = 9, 26, [], []
    for i in range(rows):
        t = i / (rows - 1)
        y = low + (high - low) * t
        for j in range(n):
            d = (sin(TAU * j / n), 0, cos(TAU * j / n))
            p = fig.clay.reach((0, y, 0), d)
            r = min(widest * (1 - 0.45 * smooth((t - 0.62) / 0.38)), (p[0] ** 2 + p[2] ** 2) ** 0.5 + 0.011)
            points.append((d[0] * r, y, d[2] * r))
    for i in range(rows - 1):
        for j in range(n):
            a, b = i * n + j, i * n + (j + 1) % n
            faces += [(a, b, b + n), (a, b + n, a + n)]
    fig.shape.add(points, faces, color, "chest", METAL, 60)


def clothes(fig, outfit, hip, neck, body, wide, w, shoulder, long, ankle):
    c, shape = fig.color, fig.shape
    waist = hip + 0.05 * body
    r0 = 0.093 * w * wide
    deep = 0.9 / (0.7 + 0.3 * wide)
    if outfit == "tunic":
        skirt(fig, waist, hip - long * 0.62, r0, r0 + 0.045, deep, c["outfit"], c["accent"])
        belt(fig, waist, c["dark"], "spine", c["accent"])
        # A pale collar.
        ring = [add((0, neck - 0.018, 0.004), (0.056 * sin(TAU * i / 16), 0.006 * cos(TAU * i / 16), 0.05 * cos(TAU * i / 16))) for i in range(16)]
        shape.tube(ring, 0.014, c["second"], "chest", closed=True, segments=8)
    elif outfit == "robe":
        skirt(fig, waist, ankle - 0.012, r0, r0 + 0.075, deep, c["outfit"], c["accent"], True)
        belt(fig, waist, c["accent"], "spine", None, 0.013)
        for s, side in ((1, "L"), (-1, "R")):
            a, b = fig.at("fore" + side), fig.at("hand" + side)
            d = unit(tuple(y - x for x, y in zip(a, b)))
            shape.lathe([(0.03, -0.05), (0.036, -0.03), (0.058, 0.012), (0.061, 0.014), (0.052, 0.006), (0.03, -0.01)], b, c["outfit"], "fore" + side, rot=between((0, 1, 0), d), segments=18)
        ring = [add((0, neck - 0.014, 0.004), (0.056 * sin(TAU * i / 16), 0.006 * cos(TAU * i / 16), 0.052 * cos(TAU * i / 16))) for i in range(16)]
        shape.tube(ring, 0.017, c["accent"], "chest", closed=True, segments=8)
    elif outfit == "armor":
        steel = mix(c["outfit"], (0.72, 0.75, 0.8), 0.88)
        y, top = hip + 0.045 * body, neck - 0.008
        plate(fig, y, top, steel, r0 * 1.12)
        belt(fig, y + 0.008, c["dark"], "spine", c["accent"])
        p = fig.clay.reach((0, hip + 0.135 * body, 0), (0, 0, 1))
        shape.slab([(0, -0.026), (0.022, -0.004), (0.022, 0.02), (-0.022, 0.02), (-0.022, -0.004)], 0.006, add(p, (0, 0, 0.014)), quat(-6), c["accent"], "chest", METAL)
        for s, side in ((1, "L"), (-1, "R")):
            at = add((shoulder[0] * s, shoulder[1], 0), (0.014 * s, 0.012, 0))
            shape.ball(at, (0.052, 0.046, 0.054), steel, "arm" + side, METAL, quat(0, 0, -s * 36), 18, 7, 0.55)
            knee = fig.at("leg2" + side)
            shape.ball(add(knee, (0, 0, 0.03 * w)), (0.03, 0.034, 0.02), steel, "leg2" + side, METAL, segments=12, rings=8)
        skirt(fig, y + 0.006, hip - long * 0.35, r0 * 1.02, r0 + 0.026, deep, c["outfit"], c["accent"])
    else:
        # Bib, straps, buttons and a pocket. They lie on the torso. A ray
        # through the whole body would leave by the head.
        clay = fig.clay
        torso = clay.only(lambda name: name in ("hips", "spine", "chest"))
        low, high, half = hip + 0.045 * body, hip + 0.158 * body, 0.052 * w * wide
        rows, cols, points, faces = 9, 11, [], []
        for i in range(rows):
            for j in range(cols):
                t, u = min(1, max(0, (i - 1) / (rows - 3))), min(1, max(-1, (j - 1) / (cols - 3) * 2 - 1))
                x, y = u * half * (1 - 0.14 * t), low + (high - low) * t - 0.012 * body * t * abs(u) ** 4
                rim = i in (0, rows - 1) or j in (0, cols - 1)
                points.append(add(torso.reach((x, y, 0), (0, 0, 1)), (0, 0, -0.006 if rim else 0.005)))
        for i in range(rows - 1):
            for j in range(cols - 1):
                a = i * cols + j
                faces += [(a, a + 1, a + cols + 1), (a, a + cols + 1, a + cols)]
        up = lambda p: smooth((p[1] - low) / (high - low))
        shape.add(points, faces, c["outfit"], lambda p: {"spine": 1.001 - up(p), "chest": up(p) + 1e-3}, crease=60)
        for s in (1, -1):
            path, out = [], []
            for a in (0.1, 0.5, 0.95, 1.4, 1.9, 2.4, 2.9, 3.3, 3.65, 3.95):
                way = unit((0.10 * s, sin(a), cos(a)))
                p = torso.reach((0.036 * s * wide, hip + 0.13 * body, 0), way)
                p = clay.reach(p, way, 0.02) if clay.at(*p) < 0 else p
                path.append(add(p, mul(way, 0.004)))
                out.append(way)
            shape.tube(path, 0.012, c["outfit"], "chest", segments=8, flat=0.55, up=out)
            shape.ball(add(path[0], (0, -0.004, 0.008)), (0.013, 0.013, 0.008), c["accent"], "chest", METAL, segments=12, rings=6)
        p = add(torso.reach((0, hip + 0.09 * body, 0), (0, 0, 1)), (0, 0, 0.006))
        shape.slab([(-0.026, 0.018), (-0.024, -0.014), (0, -0.022), (0.024, -0.014), (0.026, 0.018)], 0.004, p, quat(2), shade(c["outfit"], 0.12), "spine")


def two_legs(fig):
    """Clips for anything that walks on two legs and has arms."""
    k = LIFE[fig.spec["mood"]]
    gear = fig.spec["accessories"]
    armed = any(g in gear for g in ("sword", "staff", "lantern"))
    held = {}
    if armed:
        held = {"armR.rx": -8, "foreR.rx": -34 if "sword" in gear else -52 if "lantern" in gear else -58, "armR.rz": -4}
    if "shield" in gear:
        held = pose(held, {"armL.rx": -14, "foreL.rx": -48, "armL.ry": 14})
    fig.base = pose(fig.base, held)
    calm = {"armR": 0.35 if armed else 1.0, "armL": 0.4 if "shield" in gear else 1.0}
    long, drop = fig.long, lambda x: x

    def swing(table):
        return {key: v * calm.get(key.split(".")[0], 1.0) for key, v in pose(table).items()}

    def idle(u):
        b, s = wave(2 * u), wave(u)
        look = smooth(bump(u, 0.38, 0.16)) - smooth(bump(u, 0.7, 0.14))
        return pose({"hips.y": -0.005 + 0.004 * b, "hips.x": 0.007 * s, "hips.rz": 1.2 * s, "spine.rx": 1.2 * b, "chest.rx": -2.2 * b, "chest.rz": -1.6 * s,
                     "arm*.rz": 2.5 * b, "fore*.rx": 3 * wave(2 * u, 0.12), "head.ry": 15 * k * look, "head.rz": 4 * k * s, "head.rx": -1.6 * wave(2 * u, 0.1)}, blink(u, 0.2, 0.55, 0.61))

    def gait(u, reach, duty, lift, hop, arm, lean, twist, elbow):
        out = {}
        for side, at in (("L", u), ("R", u + 0.5)):
            z, y, pitch = step(at, reach, duty, lift, length=0.05)
            out.update({f"leg3{side}.z": z, f"leg3{side}.y": y, f"leg3{side}.rx": pitch})
        s = cos(2 * pi * u)   # 1 when the left foot lands
        return pose(out, {"leg3*.x": -0.022}, swing({"armL.rx": arm * s, "armR.rx": -arm * s, "foreL.rx": elbow + arm * 0.35 * s, "foreR.rx": elbow - arm * 0.35 * s}),
                    {"hips.y": hop, "hips.ry": -twist * s, "chest.ry": twist * 2.0 * s, "head.ry": -twist * 0.9 * s, "hips.rx": lean, "head.rx": -lean * 0.7,
                     "hips.rz": -2.6 * wave(u, 0.05) * k, "head.rz": 2.4 * wave(u, 0.12) * k})

    def move(u):
        return gait(u, walk[0], walk[1], 0.05, -0.012 - 0.007 * cos(4 * pi * u), 34 * k, 3, 7, -14)

    def run(u):
        # Lowest in mid stance, highest in flight.
        mid = run_shape[1] / 2
        return gait(u, run_shape[0], run_shape[1], 0.1, -0.002 - 0.024 * cos(4 * pi * (u - mid)), 52, 13, 10, -58)

    walk = (long * 0.98, 0.56)
    run_shape = (long * 1.2, 0.32)
    air = {"leg3*.free": 1}

    def dash(u):
        dive = {**air, "hips.rx": 34, "chest.rx": 8, "head.rx": -34, "hips.y": 0.012, "leg3L.z": 0.1, "leg3L.y": 0.07, "leg3L.rx": -10, "leg3R.z": -0.12, "leg3R.y": 0.05, "leg3R.rx": 55}
        trail = swing({"arm*.rx": 62, "arm*.rz": 14, "fore*.rx": 6})
        flutter = {"hips.rz": 2 * wave(u * 3), "head.rz": -2 * wave(u * 3)}
        return pose(keyed(u, (0, {}), (0.3, pose(dive, trail)), (1, pose(dive, trail, {"hips.y": -0.006}))), scaled(flutter, smooth(u * 3)))

    def hurt(u):
        ouch = {"hips.rx": -16, "chest.rx": -14, "head.rx": -20, "head.rz": 12, "hips.z": -0.035, "hips.y": -0.028, "arm*.rz": 58, "arm*.rx": -28, "fore*.rx": -30, "leg3L.z": 0.02, "leg3R.z": -0.05, **SHUT}
        fold = {"hips.rx": 12, "chest.rx": 12, "head.rx": 10, "hips.y": -0.03, "arm*.rx": -20, "fore*.rx": -40, "leg3R.z": -0.05, "eyes.sy": -0.7}
        return keyed(u, (0, {}), (0.2, ouch), (0.55, fold), (1, {}))

    def cheer(u):
        # Two hops. The second one spins.
        h = (u * 2) % 1
        crouch = bump(h, 0.0, 0.2) + bump(h, 1.0, 0.2)
        up = max(0.0, sin(pi * min(1, max(0, (h - 0.14) / 0.72))))
        high = up * (0.1 + 0.05 * (u >= 0.5)) * (0.7 + 0.3 * k)
        spin = 360 * smooth((u - 0.57) / 0.36)
        wag = wave(u * 4)
        return pose({"root.ry": spin, "hips.y": high - 0.042 * crouch, "hips.rx": 6 * crouch, "leg3*.y": high * 0.92 + 0.025 * up, "leg3*.rx": 24 * up, "leg3*.x": 0.02 * up,
                     "arm*.rz": 112 - 32 * crouch, "arm*.rx": -8, "fore*.rx": 8, "foreL.rz": 26 * wag, "foreR.rz": 26 * wag * (0.4 if armed else 1), "chest.rx": -7 * up + 8 * crouch, "head.rx": -10 * up + 6 * crouch,
                     "head.rz": 8 * wave(u), "eyes.sy": -0.55 * up})

    def attack(u):
        if armed or True:
            wind = {"hips.ry": -22, "chest.ry": -30, "chest.rx": -8, "head.ry": 40, "hips.y": -0.018, "hips.z": -0.012, "armR.rx": -128 if armed else 34, "armR.rz": -34 if armed else -22,
                    "foreR.rx": -44 if armed else -84, "armL.rx": -42, "armL.rz": 16, "leg3L.z": 0.05, "leg3R.z": -0.05, "leg3R.ry": -24}
            hit = {"hips.ry": 26, "chest.ry": 34, "chest.rx": 20, "head.ry": -44, "head.rx": -12, "hips.y": -0.034, "hips.z": 0.05, "armR.rx": -46 if armed else -88, "armR.rz": 20 if armed else 6,
                   "foreR.rx": 28 if armed else 20, "armL.rx": 38, "armL.rz": 24, "leg3L.z": 0.1, "leg3R.z": -0.07, "leg3R.rx": 26, "leg3R.y": 0.018, "eyes.sy": -0.25}
            after = {**hit, "chest.ry": 40, "armR.rx": -22 if armed else -70, "armR.rz": 30 if armed else 8}
        return keyed(u, (0, {}), (0.26, wind), (0.42, hit), (0.6, after), (1, {}))

    def jump(u):
        squat = {"hips.y": -0.05, "hips.rx": 14, "chest.rx": 10, "arm*.rx": 40, "head.rx": -10}
        push = {**air, "hips.y": 0.02, "leg3*.y": 0.0, "leg3*.rx": 42, "arm*.rz": 96, "arm*.rx": -20, "chest.rx": -8, "head.rx": -8}
        tuck = {**air, "hips.y": 0.012, "leg3L.y": 0.085, "leg3L.z": 0.05, "leg3L.rx": 10, "leg3R.y": 0.035, "leg3R.z": -0.05, "leg3R.rx": 40, "arm*.rz": 74, "arm*.rx": -10, "fore*.rx": -8, "head.rx": -4}
        return keyed(u, (0, scaled(squat, 0.7)), (0.1, squat), (0.3, pose(push)), (0.75, tuck), (1, pose(tuck, {"arm*.rz": 8, "leg3L.y": -0.02})))

    flat = fig.lie({"root.rx": -90, "arm*.rz": 52, "head.rz": 14, "leg3*.free": 1, "leg3*.x": 0.035, "leg3*.rx": 24, "leg3*.ry": 22, **SHUT})

    def die(u):
        reel = {"hips.rx": -12, "chest.rx": -12, "head.rx": -16, "arm*.rz": 60, "arm*.rx": -20, "hips.y": -0.02, "leg3L.z": 0.05}
        knees = {"root.rx": -24, "hips.rx": -4, "hips.y": -0.03, "arm*.rz": 80, "arm*.rx": -40, "head.rx": 10, "leg3*.free": 0.3, "eyes.sy": -0.4}
        bounce = pose(flat, {"root.rx": 9, "leg3*.z": 0.05, "leg3*.y": 0.03, "arm*.rx": -26, "head.rx": 8})
        return keyed(u, (0, {}), (0.16, reel), (0.36, knees), (0.6, flat), (0.72, bounce), (0.86, flat), (1, flat))

    stride = walk[0] / walk[1]
    far = run_shape[0] / run_shape[1]
    return {
        "idle": fig.record("idle", 3.2, idle), "move": fig.record("move", 0.8, move, speed=0.5),
        "dash": fig.record("dash", 0.5, dash, False, 1.6), "hurt": fig.record("hurt", 0.4, hurt, False),
        "cheer": fig.record("cheer", 1.5, cheer), "attack": fig.record("attack", 0.5, attack, False),
        "jump": fig.record("jump", 0.55, jump, False, 0.4), "die": fig.record("die", 1.3, die, False, settle=True),
        "run": fig.record("run", 0.56, run, speed=1.2),
    }, stride, far



# ---- quadruped --------------------------------------------------------------

def quadruped(spec):
    fig = Figure(spec)
    z, has, c = fig.size, fig.has, fig.color
    head, body, wide = z["head"], z["body"], 0.5 + 0.5 * z["width"]
    ankle, long = 0.04, 0.086 * (z["legs"] + z["arms"]) / 2
    hip = ankle + long * 1.94
    y, half = hip + 0.045, 0.115 * body
    main, second, dark = c["main"], c["second"], c["dark"]
    fig.joint("hips", "root", (0, y, -half))
    fig.joint("chest", "hips", (0, y, half * 0.2))
    fig.joint("neck", "chest", (0, y + 0.055, half + 0.03))
    fig.joint("head", "neck", (0, y + 0.12, half + 0.055))
    skull = (0, y + 0.12 + 0.115 * head, half + 0.075)
    r = (0.158 * head, 0.138 * head, 0.142 * head)
    lx = 0.05 + 0.014 * wide
    for name, parent, at, bend in (("front", "chest", half + 0.005, -1), ("back", "hips", -half - 0.005, 1)):
        fig.pair(name, parent, (lx, hip, at))
        fig.pair(name + "2", name + "*", (lx, ankle + long * 0.97, at + 0.014 * bend))
        fig.pair(name + "3", name + "2*", (lx, ankle, at))
        for s in "LR":
            fig.leg(name + s, (0.1 if s == "L" else -0.1, 0, bend))
    clay, socks = fig.clay, has["pattern"] in ("socks", "stripes")
    clay.ball((0, y + 0.012, half), (0.102 * wide, 0.104, 0.102), "chest", main)
    clay.ball((0, y + 0.002, 0), (0.093 * wide, 0.094, 0.12 * body), lambda p: {"chest": smooth(p[2] / 0.12 + 0.5) + 1e-3, "hips": 1.001 - smooth(p[2] / 0.12 + 0.5)}, main)
    clay.ball((0, y + 0.004, -half), (0.1 * wide, 0.1, 0.1), "hips", main)
    clay.limb((0, y + 0.05, half + 0.03), (0, y + 0.15, half + 0.06), 0.075, 0.07, "neck", main)
    clay.ball(skull, r, "head", main)
    clay.ball(add(skull, (0, -0.045 * head, 0.02 * head)), (0.135 * head, 0.09 * head, 0.12 * head), "head", main)
    for name, thick in (("front", 0.042), ("back", 0.046)):
        for s in "LR":
            a, b, d = fig.at(name + s), fig.at(name + "2" + s), fig.at(name + "3" + s)
            clay.limb(add(a, (0, 0.01, 0)), b, thick, 0.034, name + s, main)
            clay.limb(b, d, 0.034, 0.031, name + "2" + s, dark if socks else main)
            clay.ball(add(d, (0, -0.008, 0.012)), (0.037, 0.032, 0.046), name + "3" + s, dark if socks else second if has["pattern"] == "belly" else main)
    long_nose = has["muzzle"] == "long"
    pale = second if has["pattern"] != "plain" else shade(main, 0.18)
    nose = add(skull, (0, -0.052 * head, (0.148 if long_nose else 0.122) * head))
    if has["pattern"] in ("belly", "socks", "spots", "stripes"):
        clay.paint(add(nose, (0, -0.012 * head, 0)), (0.12 * head, 0.05 * head, 0.09 * head), second, ("head",), 0.4)
        clay.paint((0, y - 0.075, 0.03), (0.075 * wide, 0.06, 0.22 * body), second, ("chest", "hips"), 0.6)
        clay.paint((0, y + 0.02, half + 0.1), (0.07 * wide, 0.12, 0.07), second, ("chest", "neck"), 0.6)
    if has["pattern"] == "stripes":
        for i in range(5):
            at = half * (0.95 - i * 0.5)
            clay.paint((0, y + 0.1, at), (0.12, 0.085 - 0.012 * (i % 2), 0.013), dark, ("chest", "hips"), 0.35)
        for s in (-1, 0, 1):
            clay.paint(add(skull, (0.05 * s * head, 0.135 * head, 0.05 * head)), (0.012 * head, 0.05 * head, 0.1 * head), dark, ("head",), 0.35)
    if has["pattern"] == "spots":
        for x, h, d, size in ((0.08, 0.05, 0.08, 0.034), (-0.075, 0.06, 0.02, 0.04), (0.06, 0.08, -0.06, 0.036), (-0.09, 0.02, -0.1, 0.03), (0.09, 0.0, -0.12, 0.03), (-0.05, 0.09, 0.12, 0.028), (0.0, 0.1, -0.02, 0.026)):
            clay.paint((x * wide, y + h, d * body), (size, size, size), dark, ("chest", "hips"), 0.35)
        clay.paint(add(skull, (0.075 * head, 0.03 * head, 0.11 * head)), (0.052 * head, 0.062 * head, 0.06 * head), dark, ("head",), 0.4)
    snout(fig, nose, (0.066 * head, 0.047 * head, (0.082 if long_nose else 0.055) * head), head, pale)
    face(fig, skull, head, yaw=27, pitch=-2, eye=(0.026, 0.04), blush=(46, -20))
    ears(fig, has["ears"], skull, r, head * z["ears"], (main, pale))
    tail(fig, has["tail"], (0, y + 0.045, -half - 0.075), (0, 0.5, -1), z["tail"], main, second if has["pattern"] != "plain" else pale)
    fig.head, fig.head_size, fig.top, fig.scale = skull, r, None, head
    fig.neck, fig.tilt, fig.collar = (0, y + 0.105, half + 0.045), 24, "neck"
    fig.cape = ("chest", (0, y + 0.128, half * 0.55), 0.075 * wide + 0.02, 0.25 * body, 1.32)
    fig.pack = ("chest", (0, y + 0.1, half * 0.1), (0, 1, -0.12))
    fig.long, fig.half = long * 2, half
    fig.base = pose(fig.base, {"hips.y": -0.004, "front3*.x": -0.004}, {
        "fierce": {"head.rx": 4, "neck.rx": 10, "hips.y": -0.01, "front3*.x": 0.012, "back3*.x": 0.012}, "sleepy": {"head.rx": 10, "neck.rx": 8}, "shy": {"head.rx": 9, "neck.rx": 6, "chest.rx": 3},
        "calm": {}, "cheerful": {"head.rx": -3, "tail1.rx": 8}}[spec["mood"]])
    return fig, four_legs


def four_legs(fig):
    k, long, tailed = LIFE[fig.spec["mood"]], fig.long, "tail1" in fig.index
    lead = "tail1" if tailed else "tail" if "tail" in fig.index else None

    def wag(u, wide, lift=0.0):
        return {lead + ".ry": wide * wave(u), lead + ".rx": lift} if lead else {}

    def feet(u, order, reach, duty, lift, length=0.04):
        out = {}
        for name, start in order.items():
            z, y, pitch = step(u - start, reach, duty, lift, 8, 26, length)
            at = name[:-1] + "3" + name[-1]
            out.update({at + ".z": z, at + ".y": y, at + ".rx": pitch})
        return out

    def idle(u):
        b, s = wave(2 * u), wave(u)
        look = smooth(bump(u, 0.36, 0.15)) - 0.7 * smooth(bump(u, 0.72, 0.13))
        flick = bump(u, 0.52, 0.03) + 0.7 * bump(u, 0.58, 0.03)
        out = pose({"hips.y": 0.0025 * b, "chest.rx": -0.8 * b, "neck.rx": 1.4 * b, "head.ry": 20 * k * look, "head.rz": 7 * k * look + 1.5 * s, "head.rx": -2 * wave(2 * u, 0.15), "hips.rz": 0.8 * s},
                   blink(u, 0.18, 0.55, 0.6), wag(u * 5, 13 * k))
        if "earL" in fig.index:
            out["earL.rz"] = -16 * flick
        return out

    walk = (long * 0.86, 0.64)
    gallop = (long * 1.12, 0.24)

    def move(u):
        out = feet(u, {"backL": 0.0, "frontL": 0.25, "backR": 0.5, "frontR": 0.75}, *walk, 0.042)
        return pose(out, {"hips.y": -0.006 - 0.005 * cos(4 * pi * u), "hips.ry": -4 * cos(2 * pi * u), "chest.ry": 7 * cos(2 * pi * (u - 0.08)), "head.ry": -4 * cos(2 * pi * (u - 0.08)),
                          "hips.rz": -2.2 * wave(u) * k, "head.rz": 2.5 * wave(u, 0.1) * k, "neck.rx": 3 + 3 * cos(4 * pi * (u - 0.1)), "head.rx": -3 * cos(4 * pi * (u - 0.16))}, wag(u, 16 * k))

    def run(u):
        out = feet(u, {"backL": 0.0, "backR": 0.09, "frontL": 0.45, "frontR": 0.54}, *gallop, 0.075)
        # The back rounds as the hind legs reach under, then stretches out.
        fold = cos(2 * pi * (u + 0.04))
        return pose(out, {"hips.rx": 6 * fold + 1, "chest.rx": -10 * fold - 1, "neck.rx": 5 * fold + 12, "head.rx": -1.5 * fold - 12, "hips.y": 0.016 - 0.022 * cos(4 * pi * (u - 0.17)),
                          "hips.z": -0.01 * fold}, wag(u, 0, 14 + 14 * cos(2 * pi * (u - 0.2))))

    air = {"front3*.free": 1, "back3*.free": 1}

    def dash(u):
        dive = {**air, "hips.rx": 5, "chest.rx": 3, "neck.rx": 24, "head.rx": -24, "hips.y": -0.006, "front3*.z": 0.13, "front3*.y": 0.075, "front3*.rx": 40, "back3*.z": -0.13, "back3*.y": 0.07, "back3*.rx": 66}
        return pose(keyed(u, (0, {}), (0.3, dive), (1, pose(dive, {"hips.y": -0.004}))), {"hips.rz": 2.5 * wave(3 * u) * smooth(3 * u)}, wag(0, 0, -22 * smooth(3 * u)))

    def hurt(u):
        ouch = {"hips.z": -0.05, "hips.y": -0.045, "hips.rx": 8, "chest.rx": -16, "neck.rx": -18, "head.rx": -14, "head.rz": 16, "ear*.rz": -30, "front3*.x": 0.02, **SHUT}
        fold = {"hips.y": -0.05, "hips.z": -0.03, "chest.rx": 10, "neck.rx": 16, "head.rx": 8, "ear*.rz": -30, "eyes.sy": -0.7}
        return pose(keyed(u, (0, {}), (0.2, clean(ouch)), (0.55, clean(fold)), (1, {})), wag(0, 0, -30 * sin(pi * u)))

    def clean(table):
        return {k: v for k, v in table.items() if k.split(".")[0].replace("*", "L") in fig.index}

    def cheer(u):
        h = (u * 2) % 1
        crouch = bump(h, 0.0, 0.2) + bump(h, 1.0, 0.2)
        up = max(0.0, sin(pi * min(1, max(0, (h - 0.14) / 0.72))))
        high = up * (0.11 + 0.04 * (u >= 0.5)) * (0.7 + 0.3 * k)
        rear = sin(2 * pi * min(1, max(0, (h - 0.1) / 0.8)))
        out = {"root.ry": 360 * smooth((u - 0.57) / 0.36), "hips.y": high - 0.035 * crouch, "hips.rx": -14 * rear, "neck.rx": -8 * up + 10 * crouch, "head.rx": -12 * up, "head.rz": 10 * wave(u),
               "front3*.y": high + 0.05 * up, "front3*.z": 0.05 * up, "front3*.rx": 40 * up, "back3*.y": high * 0.95 + 0.012 * up, "back3*.rx": 24 * up, "eyes.sy": -0.5 * up}
        return pose(out, wag(u * 6, 30, 10))

    def attack(u):
        wind = {"hips.z": -0.06, "hips.y": -0.035, "chest.rx": 12, "neck.rx": -10, "head.rx": -8, "hips.rx": -2}
        hit = {"hips.z": 0.11, "hips.y": 0.035, "hips.rx": -14, "chest.rx": 6, "neck.rx": 26, "head.rx": -4, "head.rz": 14, "front3*.z": 0.2, "front3*.y": 0.075, "front3*.rx": 24, "back3*.rx": 24, "back3*.y": 0.015, "eyes.sy": -0.3}
        land = {"hips.z": 0.06, "hips.y": -0.03, "neck.rx": 18, "head.rx": -6, "head.rz": -10, "front3*.z": 0.11, "chest.rx": 6}
        return pose(keyed(u, (0, {}), (0.26, wind), (0.44, hit), (0.64, land), (1, {})), wag(0, 0, 24 * sin(pi * u)))

    def jump(u):
        squat = {"hips.y": -0.05, "hips.rx": 4, "chest.rx": -4, "neck.rx": 6}
        push = {**air, "hips.rx": -22, "chest.rx": -4, "neck.rx": 8, "hips.y": 0.012, "front3*.y": 0.09, "front3*.z": 0.05, "front3*.rx": 50, "back3*.z": -0.05, "back3*.y": 0.004, "back3*.rx": 50}
        glide = {**air, "hips.rx": -6, "chest.rx": 2, "neck.rx": 8, "hips.y": 0.012, "front3*.y": 0.055, "front3*.z": 0.075, "front3*.rx": 16, "back3*.z": -0.075, "back3*.y": 0.045, "back3*.rx": 56}
        return pose(keyed(u, (0, scaled(squat, 0.7)), (0.1, squat), (0.34, push), (0.8, glide), (1, pose(glide, {"front3*.y": -0.012}))), wag(0, 0, 20 * smooth(u * 2)))

    def die(u):
        reel = {"hips.y": -0.02, "neck.rx": -20, "head.rx": -10, "hips.rz": -8, "front3L.z": 0.04}
        sink = {"root.rz": -24, "hips.y": -0.055, "neck.rx": 8, "eyes.sy": -0.5, "front3*.free": 0.4, "back3*.free": 0.4}
        side = {"root.rz": -87, "front3*.free": 1, "back3*.free": 1, "front3*.z": 0.05, "back3*.z": -0.05, "front3*.y": 0.012, "back3*.y": 0.012, "front3*.rx": 30, "back3*.rx": 30, "neck.rx": 4, "head.rz": -10, "head.rx": 6, **SHUT}
        bounce = pose(side, {"root.rz": 9, "front3L.y": 0.04, "back3L.y": 0.05, "head.rz": 12})
        return pose(keyed(u, (0, {}), (0.16, reel), (0.36, sink), (0.58, side), (0.7, bounce), (0.84, side), (1, side)), wag(0, 0, -26 * smooth(u * 2)))

    return {
        "idle": fig.record("idle", 3.2, idle), "move": fig.record("move", 0.86, move, speed=0.5),
        "dash": fig.record("dash", 0.5, dash, False, 1.6), "hurt": fig.record("hurt", 0.42, hurt, False),
        "cheer": fig.record("cheer", 1.4, cheer), "attack": fig.record("attack", 0.5, attack, False),
        "jump": fig.record("jump", 0.55, jump, False, 0.4), "die": fig.record("die", 1.25, die, False, settle=True),
        "run": fig.record("run", 0.5, run, speed=1.2),
    }, walk[0] / walk[1], gallop[0] / gallop[1]


# ---- bird -------------------------------------------------------------------

def bird(spec):
    fig = Figure(spec)
    z, has, c = fig.size, fig.has, fig.color
    head, body, wide = z["head"], z["body"], 0.5 + 0.5 * z["width"]
    main, second, accent = c["main"], c["second"], c["accent"]
    ankle, long = 0.022, 0.062 * z["legs"]
    hip = ankle + long * 1.94
    y = hip + 0.1 * body
    fig.joint("hips", "root", (0, hip + 0.02, 0))
    fig.joint("chest", "hips", (0, y, 0))
    neck = y + 0.115 * body
    fig.joint("head", "chest", (0, neck, 0.02))
    skull = (0, neck + 0.085 * head, 0.03)
    r = (0.142 * head, 0.13 * head, 0.135 * head)
    lx = 0.062 * wide
    fig.pair("leg", "hips", (lx, hip, 0))
    fig.pair("leg2", "leg*", (lx, ankle + long * 0.97, -0.012))
    fig.pair("leg3", "leg2*", (lx, ankle, 0))
    for s in "LR":
        fig.leg("leg" + s, (0, 0, -1))
    clay = fig.clay
    clay.ball((0, y - 0.005, -0.008), (0.146 * wide, 0.128 * body, 0.152), "chest", main, quat(-14))
    clay.ball((0, hip + 0.055 * body, -0.012), (0.115 * wide, 0.075 * body, 0.118), "hips", main)
    clay.ball(skull, r, "head", main)
    if has["pattern"] in ("belly", "mask"):
        clay.paint((0, y - 0.03, 0.13), (0.105 * wide, 0.12 * body, 0.09), second, ("chest", "hips"), 0.6)
    if has["pattern"] == "mask":
        for s in (1, -1):
            clay.paint(add(skull, (0.055 * s * head, 0.0, 0.11 * head)), (0.066 * head, 0.068 * head, 0.07 * head), second, ("head",), 0.4)
    for s, side in ((1, "L"), (-1, "R")):
        a, b, d = fig.at("leg" + side), fig.at("leg2" + side), fig.at("leg3" + side)
        clay.limb(add(a, (0, 0.02, 0)), mix(a, b, 0.5), 0.042, 0.03, "leg" + side, main)
        fig.shape.tube([a, b], 0.013, accent, "leg" + side, segments=10)
        fig.shape.tube([b, add(d, (0, -0.012, 0))], 0.013, accent, "leg2" + side, segments=10)
        for turned in (-34, 0, 34):
            way = turn(quat(0, turned), (0, 0, 1))
            fig.shape.tube([add(d, (0, -0.01, -0.004)), add(d, add(mul(way, 0.034), (0, -0.011, 0))), add(d, add(mul(way, 0.062), (0, -0.013, 0)))], [0.012, 0.0125, 0.007], accent, "leg3" + side, segments=8)
        fig.shape.tube([add(d, (0, -0.01, 0)), add(d, (0, -0.013, -0.034))], [0.011, 0.006], accent, "leg3" + side, segments=8)
    beak = has["beak"]
    base, n = on(fig, skull, 0, -10)
    k = head
    if beak == "duck":
        fig.shape.ball(add(base, (0, 0.002 * k, 0.034 * k)), (0.052 * k, 0.017 * k, 0.055 * k), accent, "head", rot=quat(-8), segments=18, rings=10)
        fig.shape.ball(add(base, (0, -0.016 * k, 0.026 * k)), (0.042 * k, 0.012 * k, 0.042 * k), shade(accent, -0.3), "head", segments=16, rings=8)
    else:
        size, drop = {"short": (0.062, -0.006), "long": (0.135, -0.03), "hook": (0.08, -0.05)}[beak]
        ways = [(0, 0.004, -0.02), (0, 0.006, size * 0.35), (0, drop * 0.3, size * 0.75), (0, drop, size)]
        fig.shape.tube([add(base, mul(p, k)) for p in ways], [0.036 * k, 0.032 * k, 0.02 * k, 0.004 * k], accent, "head", segments=14, crease=70)
        fig.shape.tube([add(base, mul(p, k)) for p in ((0, -0.016, -0.02), (0, -0.02, size * 0.3), (0, -0.018 + drop * 0.2, size * 0.62))], [0.028 * k, 0.022 * k, 0.004 * k], shade(accent, -0.3), "head", segments=12, crease=70)
    fig.base["eyes.sy"] = 0
    face(fig, skull, head, yaw=33, pitch=6, eye=(0.027, 0.037), blush=(52, -16))
    # Wings are modelled spread out and fold down along the body.
    shoulder = (0.118 * wide, y + 0.055 * body, -0.012)
    a, reach = 0.12 * z["arms"], 0.24 * z["arms"]
    fig.pair("arm", "chest", shoulder)
    fig.pair("fore", "arm*", add(shoulder, (a, 0, -0.01)))
    plumes = Clay(0.012, 0.03, fig.kin)
    for s, side in ((1, "L"), (-1, "R")):
        flip = (lambda p: p) if s == 1 else mirror
        put = lambda *p: flip(add(shoulder, p))
        plumes.ball(put(a * 0.5, 0, -0.012), (a * 0.72, 0.017, 0.056), "arm" + side, main)
        plumes.ball(put(a * 1.35, 0, -0.022), (a * 0.62, 0.014, 0.052), "fore" + side, main)
        for i, (x, back, turned) in enumerate(((0.5, 0.075, 14), (0.95, 0.088, 2), (1.4, 0.086, -16), (1.78, 0.066, -40), (1.98, 0.036, -66))):
            plumes.ball(put(a * x, -0.003, -back * 0.62 - 0.012), (0.026, 0.0105, back * 0.62), ("arm" if x < 0.9 else "fore") + side, c["dark"], quat(0, s * turned))
    fig.layers.append((plumes, 1 / 74))
    fig.wide = False
    root = (0, y - 0.005, -0.135)
    fig.joint("tail", "chest", root)
    t = z["tail"]
    for i in (-1, 0, 1):
        way = turn(quat(-16, i * 17), (0, 0.2, -1))
        fig.shape.tube([add(root, mul(way, v * t)) for v in (-0.02, 0.03, 0.075, 0.105, 0.118)], [0.02, 0.028, 0.03, 0.02, 0.004], c["dark"] if i else main, "tail", segments=10, flat=0.32, crease=70)
    fig.swing("tail", add(root, (0, 0.03, -0.11 * t)), 220, 10, 0.12, 30)
    if has["crest"] != "none":
        top = add(skull, (0, r[1] * 0.93, -0.01))
        fig.joint("crest", "head", top)
        rows = ((-0.35, 0.075), (0.15, 0.1), (0.7, 0.075)) if has["crest"] == "tuft" else ((0.35, 0.18),)
        for lean, size in rows:
            bend = 0.35 if has["crest"] == "tuft" else 0.9
            path = [add(top, mul((0, cos(lean + bend * v), -sin(lean + bend * v)), size * v * k)) for v in (-0.15, 0.25, 0.5, 0.72, 0.9, 1.0)]
            fig.shape.tube(path, [v * k * (1 if len(rows) > 1 else 0.85) for v in (0.016, 0.021, 0.021, 0.016, 0.009, 0.002)], c["hair"], "crest", segments=12, crease=180, up=(1, 0, 0))
        if has["crest"] == "plume":
            fig.shape.ball(path[-1], 0.027 * k, c["hair"], "crest", segments=14, rings=8)
        fig.swing("crest", path[-1], 170, 6, 0.3, 40)
    fig.head, fig.head_size, fig.top, fig.scale = skull, r, None, head
    fig.neck, fig.tilt, fig.collar = (0, neck + 0.005, 0.012), 6, "chest"
    fig.cape = ("chest", (0, y + 0.085 * body, -0.125), 0.07 * wide + 0.015, 0.2, 0.55)
    fig.pack = ("chest", (0, y + 0.03 * body, -0.13), unit((0, 0.35, -1)))
    fig.long = long * 2
    fig.base = pose(fig.base, FOLDED, {
        "fierce": {"chest.rx": 6, "head.rx": -6, "arm*.rz": 10}, "sleepy": {"head.rx": 9}, "shy": {"head.rx": 10, "chest.rx": 4}, "calm": {}, "cheerful": {"head.rx": -3, "arm*.rz": 4}}[spec["mood"]])
    return fig, two_wings


FOLDED = {"arm*.rz": -78, "arm*.ry": 4, "fore*.rz": 9, "fore*.ry": 6}
SPREAD = {"arm*.rz": 78, "arm*.ry": -4, "fore*.rz": -9, "fore*.ry": -6}


def two_wings(fig):
    k, long = LIFE[fig.spec["mood"]], fig.long
    air = {"leg3*.free": 1}

    def flap(t, amount=1.0):
        return {"arm*.rz": 46 * wave(t) * amount, "fore*.rz": 30 * wave(t, 0.14) * amount}

    def idle(u):
        b, s = wave(2 * u), wave(u)
        look = smooth(bump(u, 0.3, 0.1)) - smooth(bump(u, 0.62, 0.12))
        shrug = bump(u, 0.84, 0.05)
        return pose({"hips.y": 0.003 * b, "chest.rx": -1.5 * b, "arm*.rz": 2 * b + 14 * shrug, "head.ry": 26 * k * look, "head.rz": 12 * k * look + 2 * s, "head.y": 0.006 * shrug, "tail.rx": 10 * shrug}, blink(u, 0.2, 0.5, 0.72))

    def gait(u, reach, duty, lift, hop, roll, lean):
        out = {}
        for side, at in (("L", u), ("R", u + 0.5)):
            z, y, pitch = step(at, reach, duty, lift, 10, 34, 0.045)
            out.update({f"leg3{side}.z": z, f"leg3{side}.y": y, f"leg3{side}.rx": pitch})
        # The head holds still in space, then snaps forward, twice a cycle.
        h = (2 * u + 0.1) % 1
        nod = 0.5 - h / 0.7 if h < 0.7 else -0.5 + smooth((h - 0.7) / 0.3)
        return pose(out, {"leg3*.x": -0.018, "hips.y": hop, "hips.rz": -roll * wave(u, 0.03), "hips.x": 0.012 * wave(u, 0.03), "head.rz": roll * 0.75 * wave(u, 0.03), "hips.rx": lean, "head.rx": -lean,
                          "head.z": 0.026 * nod * k, "hips.ry": -5 * cos(2 * pi * u), "tail.ry": 9 * wave(u, 0.1)})

    walk, sprint = (long * 1.0, 0.56), (long * 1.2, 0.26)

    def move(u):
        return pose(gait(u, *walk, 0.036, -0.007 - 0.005 * cos(4 * pi * u), 8 * k, 3), {"arm*.rz": 7 + 4 * cos(4 * pi * u)})

    def run(u):
        return pose(gait(u, *sprint, 0.07, 0.002 - 0.02 * cos(4 * pi * (u - 0.15)), 5, 15), {"arm*.rz": 44 + 12 * wave(2 * u), "arm*.ry": 26, "fore*.rz": 10 * wave(2 * u, 0.15), "fore*.ry": 14})

    def dash(u):
        dive = pose(air, SPREAD, {"hips.rx": 48, "head.rx": -44, "hips.y": 0.035, "arm*.ry": 34, "arm*.rz": 8, "fore*.ry": 22, "leg3*.z": -0.05, "leg3*.y": 0.045, "leg3*.rx": 60, "tail.rx": -14})
        return pose(keyed(u, (0, {}), (0.3, dive), (1, dive)), {"arm*.rz": 7 * wave(3 * u) * smooth(3 * u), "hips.rz": 4 * wave(2 * u) * smooth(3 * u)})

    def hurt(u):
        ouch = {"hips.rx": -20, "head.rx": -20, "head.rz": 16, "hips.z": -0.035, "hips.y": -0.01, "arm*.rz": 96, "fore*.rz": 20, "leg3L.z": 0.03, **SHUT}
        fold = {"hips.rx": 10, "head.rx": 14, "hips.y": -0.02, "arm*.rz": 30, "eyes.sy": -0.7}
        return keyed(u, (0, {}), (0.2, ouch), (0.55, fold), (1, {}))

    def cheer(u):
        h = (u * 2) % 1
        crouch = bump(h, 0.0, 0.2) + bump(h, 1.0, 0.2)
        up = max(0.0, sin(pi * min(1, max(0, (h - 0.14) / 0.72))))
        high = up * (0.12 + 0.05 * (u >= 0.5)) * (0.7 + 0.3 * k)
        return pose({"root.ry": 360 * smooth((u - 0.57) / 0.36), "hips.y": high - 0.022 * crouch, "leg3*.y": high * 0.96 + 0.02 * up, "leg3*.rx": 34 * up, "hips.rx": -8 * up, "head.rx": -10 * up, "head.rz": 10 * wave(u),
                     "arm*.rz": 74, "eyes.sy": -0.5 * up, "tail.rx": 14 * up}, flap(u * 6))

    def attack(u):
        wind = {"hips.rx": -22, "head.rx": -16, "hips.z": -0.03, "arm*.rz": 62, "head.y": 0.012, "leg3R.z": -0.03}
        hit = {"hips.rx": 46, "head.rx": 2, "hips.z": 0.06, "hips.y": -0.01, "head.z": 0.04, "arm*.rz": 74, "arm*.ry": 40, "leg3L.z": 0.05, "leg3R.z": -0.05, "leg3R.rx": 28, "leg3R.y": 0.018, "tail.rx": -20, "eyes.sy": -0.3}
        again = pose(scaled(hit, 0.45), {"head.rx": -8})
        return keyed(u, (0, {}), (0.26, wind), (0.42, hit), (0.6, again), (0.72, scaled(hit, 0.85)), (1, {}))

    def jump(u):
        squat = {"hips.y": -0.03, "hips.rx": 8, "arm*.rz": 30}
        push = pose(air, {"hips.rx": -10, "arm*.rz": 92, "leg3*.rx": 46, "leg3*.y": 0.0})
        tuck = pose(air, {"hips.rx": 2, "arm*.rz": 80, "leg3*.rx": 34, "leg3*.y": 0.035, "leg3*.z": -0.014})
        return pose(keyed(u, (0, scaled(squat, 0.7)), (0.1, squat), (0.3, push), (0.7, tuck), (1, tuck)), flap(u * 3 + 0.25, smooth((u - 0.1) * 4) * (1 - 0.8 * smooth((u - 0.8) * 5))))

    flat = fig.lie({"root.rx": -92, "arm*.rz": 70, "arm*.ry": -10, "head.rx": 4, "head.rz": 16, "leg3*.free": 1, "leg3*.y": 0.012, "leg3*.rx": -8, "leg3*.x": 0.014, **SHUT})

    def die(u):
        reel = {"hips.rx": -14, "head.rx": -14, "arm*.rz": 90, "hips.y": -0.008, "leg3L.z": 0.03}
        fall = {"root.rx": -40, "arm*.rz": 96, "leg3*.free": 0.6, "eyes.sy": -0.5}
        bounce = pose(flat, {"root.rx": 10, "arm*.rz": 22, "leg3L.y": 0.02, "leg3R.z": 0.03})
        return keyed(u, (0, {}), (0.16, reel), (0.36, fall), (0.58, flat), (0.7, bounce), (0.84, flat), (1, flat))

    return {
        "idle": fig.record("idle", 3.0, idle), "move": fig.record("move", 0.62, move, speed=0.4),
        "dash": fig.record("dash", 0.5, dash, False, 1.6), "hurt": fig.record("hurt", 0.4, hurt, False),
        "cheer": fig.record("cheer", 1.4, cheer), "attack": fig.record("attack", 0.5, attack, False),
        "jump": fig.record("jump", 0.6, jump, False, 0.4), "die": fig.record("die", 1.25, die, False, settle=True),
        "run": fig.record("run", 0.44, run, speed=1.1),
    }, walk[0] / walk[1], sprint[0] / sprint[1]


# ---- blob -------------------------------------------------------------------

def blob(spec):
    fig = Figure(spec)
    z, has, c = fig.size, fig.has, fig.color
    wide, tall, main = z["width"], z["body"] * (1.28 if has["shape"] == "tall" else 1.0), c["main"]
    covered = any(a in spec["accessories"] for a in ("cap", "wizard_hat", "crown", "helmet"))
    fig.surface = GLOSS
    fig.joint("body", "root", (0, 0, 0))
    fig.joint("head", "body", (0, 0.16 * tall, 0))
    fig.joint("top", "head", (0, 0.33 * tall, 0))

    def sway(p):
        a, b = smooth((p[1] / tall - 0.05) / 0.2), smooth((p[1] / tall - 0.27) / 0.14)
        return {k: v for k, v in {"body": 1 - a, "head": a * (1 - b), "top": a * b}.items() if v > 0.002}

    clay = fig.clay
    clay.blend = 0.05
    k = 0.5 * (z["head"] + 1)
    clay.ball((0, 0.11 * tall, 0), (0.262 * wide, 0.12 * tall, 0.25 * wide), sway, main)
    clay.ball((0, 0.225 * tall, 0), (0.215 * wide * k, 0.165 * tall, 0.205 * wide * k), sway, main)
    peak = 0.39 * tall
    if has["shape"] == "drop" and not covered and has["top"] in ("none", "sprout", "antenna"):
        clay.limb((0, 0.33 * tall, 0), (0, 0.45 * tall, -0.02), 0.09, 0.016, sway, main)
        peak = 0.455 * tall
    middle = (0, 0.215 * tall, 0)
    clay.paint((0, 0.09 * tall, 0.21 * wide), (0.13 * wide, 0.075 * tall, 0.1 * wide), c["second"], None, 1.4)
    face(fig, middle, 1.12 * z["head"], yaw=22, pitch=4, eye=(0.031, 0.048), blush=(42, -14))
    smile(fig, middle, 1.05 * z["head"], pitch=-14, width=13)
    # A pale shine that belongs to the slime itself.
    p, n = on(fig, middle, 38, 48)
    rot, points, faces, count = qmul(between((0, 0, 1), n), quat(0, 0, -24)), [], [], 16
    for size, lift in ((0.4, 0.004), (0.75, 0.0035), (0.95, 0.002), (1.0, -0.003)):
        for j in range(count):
            q = add(p, turn(rot, (0.034 * size * cos(TAU * j / count), 0.016 * size * sin(TAU * j / count), 0)))
            points.append(add(clay.reach(middle, unit(sub(q, middle))), mul(n, lift)))
    points.append(add(p, mul(n, 0.004)))
    for j in range(count):
        faces.append((4 * count, j, (j + 1) % count))
        for i in range(3):
            a, b = i * count + j, i * count + (j + 1) % count
            faces += [(a, a + count, b + count), (a, b + count, b)]
    fig.shape.add(points, faces, shade(c["second"], 0.4), "head", GLOSS, 180)
    top, joint = has["top"], "top"
    crest = (0, peak, -0.02 if peak > 0.42 * tall else 0)
    if top == "sprout" and not covered:
        fig.joint("leaf", joint, add(crest, (0, -0.012, 0)))
        fig.shape.tube([add(crest, p) for p in ((0, -0.02, 0), (0.002, 0.03, 0), (0, 0.062, 0.004))], [0.012, 0.009, 0.008], c["dark"], "leaf", segments=8)
        for s in (1, -1):
            root = add(crest, (0, 0.058, 0.003))
            fig.shape.tube([add(root, p) for p in ((0, 0, 0), (0.03 * s, 0.022, 0.004), (0.068 * s, 0.03, 0.006), (0.105 * s, 0.018, 0.004))], [0.006, 0.026, 0.028, 0.003], c["hair"], "leaf", segments=10, flat=0.28, up=(0, 1, 0), crease=70)
        fig.swing("leaf", add(crest, (0, 0.08, 0)), 150, 5, 0.35, 45)
    elif top == "antenna" and not covered:
        for s, side in ((1, "L"), (-1, "R")):
            base = clay.reach((0, 0.3 * tall, 0), unit((0.36 * s, 1, 0.1)))
            tip = add(base, (0.045 * s, 0.12, 0.01))
            fig.joint("feeler" + side, joint, base)
            fig.shape.tube([add(base, (-0.004 * s, -0.012, 0)), mix(base, add(tip, (-0.02 * s, 0, 0)), 0.6), tip], [0.01, 0.008, 0.007], c["dark"], "feeler" + side, segments=8)
            fig.shape.ball(tip, 0.024, c["accent"], "feeler" + side, GLOW, segments=14, rings=8)
            fig.swing("feeler" + side, tip, 160, 5, 0.3, 45)
    elif top == "horns":
        for s in (1, -1):
            base = clay.reach((0, 0.27 * tall, 0), unit((0.75 * s, 0.85, 0.1)))
            path = [add(base, (x * s, y, 0.0)) for x, y in ((-0.02, -0.02), (0.022, 0.025), (0.04, 0.062), (0.03, 0.1))]
            fig.shape.tube(path, [0.033, 0.028, 0.018, 0.003], c["accent"], "head", segments=12, crease=70)
    elif top == "mushroom" and not covered:
        at = (0, 0.335 * tall, 0)
        rim = max(abs(p[0]) for p in (clay.reach(at, (1, 0, 0)), clay.reach(at, (0, 0, 1)))) * 1.02
        cap_color = c["outfit"]
        fig.shape.lathe([(rim * 0.7, -0.012), (rim * 1.3, -0.03), (rim * 1.42, -0.014), (rim * 1.33, 0.04), (rim * 1.02, 0.1), (rim * 0.54, 0.145), (0.0, 0.16)], at, lambda p: c["second"] if p[1] < at[1] - 0.013 and p[0] ** 2 + p[2] ** 2 < (rim * 1.32) ** 2 else cap_color, "top", crease=60, segments=30)
        for a, up in ((0.3, 0.075), (1.7, 0.08), (2.9, 0.07), (4.2, 0.085), (5.4, 0.07), (0.9, 0.125), (3.6, 0.128)):
            q = rim * (1.19 if up < 0.1 else 0.74)
            n = unit((sin(a) * (0.8 if up < 0.1 else 0.45), 0.7, cos(a) * (0.8 if up < 0.1 else 0.45)))
            fig.shape.ball((q * sin(a), at[1] + up - 0.004, q * cos(a)), (0.026, 0.026, 0.009), c["second"], "top", rot=between((0, 0, 1), n), segments=12, rings=6)
    if has["feet"] == "stubs":
        for s, side in ((1, "L"), (-1, "R")):
            at = (0.095 * wide * s, 0.02, 0.17 * wide)
            fig.joint("stub" + side, "body", at)
            fig.shape.ball(at, (0.052, 0.036, 0.062), c["dark"], "stub" + side, GLOSS, segments=16, rings=10)
    fig.head, fig.head_size, fig.top, fig.scale = (0, 0.225 * tall, 0), (0.215 * wide * k, 0.165 * tall, 0.205 * wide * k), None, 1.0
    fig.neck, fig.tilt, fig.collar, fig.bib = (0, 0.115 * tall, 0), 4, "body", (0, 0.05, 1)
    fig.cape = ("head", (0, 0.3 * tall, -0.175 * wide), 0.09 * wide, 0.26 * tall, 0.5)
    fig.pack = ("head", (0, 0.2 * tall, -0.2 * wide * k), (0, 0.2, -1))
    fig.base = pose(fig.base, {"fierce": {"head.rx": 5}, "sleepy": {"body.sy": -0.08, "body.sx": 0.04, "body.sz": 0.04}, "shy": {"head.rx": 7}, "calm": {}, "cheerful": {"head.rx": -3}}[spec["mood"]])
    return fig, bounces


def squash(tall):
    """Height change that keeps the volume."""
    side = 1 / (1 + tall) ** 0.5 - 1
    return {"body.sy": tall, "body.sx": side, "body.sz": side}


def bounces(fig):
    k = LIFE[fig.spec["mood"]]

    def idle(u):
        b = wave(2 * u)
        look = smooth(bump(u, 0.36, 0.14)) - smooth(bump(u, 0.7, 0.13))
        return pose(squash(0.045 * k * b), {"body.ry": 14 * k * look, "head.rz": 3 * k * wave(u), "top.rz": 6 * k * wave(u, 0.12), "top.rx": 3 * wave(2 * u, 0.2)}, blink(u, 0.2, 0.52, 0.57))

    def hop(u, reach, duty, high, lean):
        if u < duty:
            t = u / duty
            z = reach * (0.5 - t)
            tall = -0.3 * sin(pi * min(1, t / 0.75)) * (1 - 0.2 * t) + 0.2 * smooth((t - 0.6) / 0.4) + 0.08 * (1 - smooth(t / 0.3))
            y = 0.0
        else:
            t = (u - duty) / (1 - duty)
            speed = -reach / duty * (1 - duty)
            z = (2 * t**3 - 3 * t**2 + 1) * -0.5 * reach + (t**3 - 2 * t**2 + t) * speed + (3 * t**2 - 2 * t**3) * 0.5 * reach + (t**3 - t**2) * speed
            y = high * 4 * t * (1 - t)
            tall = 0.2 * (1 - smooth(t / 0.5)) + 0.08 * smooth((t - 0.6) / 0.4) - 0.05 * sin(pi * t)
        # Leans back to push off, forward in the air, and rights itself on the ground.
        tilt = lambda at: lean * (cos(2 * pi * (at - duty)) * 0.8 + 0.3)
        tip = tilt(u) if u >= duty else tilt(1) + (tilt(duty) - tilt(1)) * (u / duty) ** 2
        return pose(squash(tall * (0.75 + 0.25 * k)), {"body.y": y, "body.z": z, "body.rx": tip, "top.rx": -tip * 0.9, "head.rx": -tip * 0.4, "stub*.rx": 30 * (y / high)})

    small, big = (0.13, 0.34), (0.24, 0.26)

    def move(u): return hop(u, *small, 0.1, 7)
    def run(u): return hop(u, *big, 0.17, 13)

    def dash(u):
        shot = pose(squash(-0.24), {"body.sz": 0.42, "body.rx": 10, "body.y": 0.03, "top.rx": -34, "head.rx": -8})
        return pose(keyed(u, (0, {}), (0.12, squash(-0.2)), (0.34, shot), (1, pose(shot, {"body.sz": -0.06}))), {"body.sx": 0.03 * wave(4 * u) * smooth(3 * u)})

    def hurt(u):
        shake = 14 * sin(u * 26) * (1 - u) * smooth(u * 5)
        return pose(keyed(u, (0, {}), (0.18, pose(squash(-0.36), {"body.rx": -14, "body.z": -0.05}, SHUT)), (0.45, pose(squash(0.16), {"body.z": -0.03}, SHUT)), (0.7, squash(-0.08)), (1, {})), {"head.rz": shake, "top.rz": shake})

    def cheer(u):
        h = (u * 2) % 1
        crouch = bump(h, 0.0, 0.2) + bump(h, 1.0, 0.2)
        up = max(0.0, sin(pi * min(1, max(0, (h - 0.14) / 0.72))))
        high = up * (0.13 + 0.06 * (u >= 0.5)) * (0.7 + 0.3 * k)
        stretch = 0.2 * sin(2 * pi * min(1, max(0, (h - 0.05) / 0.9)) + 0.9) * (1 - crouch)
        return pose(squash(stretch - 0.28 * crouch), {"root.ry": 360 * smooth((u - 0.57) / 0.36), "body.y": high, "head.rz": 9 * wave(u), "top.rz": 14 * wave(2 * u, 0.1), "eyes.sy": -0.55 * up, "stub*.rx": 30 * up})

    def attack(u):
        rear = pose(squash(0.16), {"body.rx": -22, "body.z": -0.05, "top.rx": -14, "head.rx": -8})
        slam = pose(squash(-0.1), {"body.rx": 34, "body.z": 0.12, "body.y": 0.05, "top.rx": 22, "head.rx": 10, "eyes.sy": -0.3, "body.sz": 0.12})
        flat = pose(squash(-0.34), {"body.rx": 8, "body.z": 0.1, "top.rx": 14})
        return keyed(u, (0, {}), (0.26, rear), (0.44, slam), (0.6, flat), (0.8, squash(0.08)), (1, {}))

    def jump(u):
        return keyed(u, (0, squash(-0.24)), (0.1, squash(-0.32)), (0.32, pose(squash(0.34), {"top.rx": 8, "stub*.rx": 40})), (0.7, pose(squash(0.06), {"top.rx": -8, "stub*.rx": 24})), (1, pose(squash(0.12), {"stub*.rx": 16})))

    def die(u):
        gasp = pose(squash(0.2), {"body.rx": -8, "head.rx": -8})
        wobble = pose(squash(-0.3), {"head.rz": 12, "top.rz": 26, "eyes.sy": -0.5})
        rise = pose(squash(-0.08), {"head.rz": -10, "top.rz": -26, "eyes.sy": -0.6})
        puddle = pose({"body.sy": -0.76, "body.sx": 0.52, "body.sz": 0.46, "top.rz": 34, "top.s": -0.2, "head.rx": -20}, SHUT)
        return keyed(u, (0, {}), (0.14, gasp), (0.32, wobble), (0.5, rise), (0.76, puddle), (0.86, pose(puddle, {"body.sy": 0.06, "body.sx": -0.05, "body.sz": -0.05})), (1, puddle))

    return {
        "idle": fig.record("idle", 2.6, idle), "move": fig.record("move", 0.62, move, speed=0.4),
        "dash": fig.record("dash", 0.5, dash, False, 1.2), "hurt": fig.record("hurt", 0.45, hurt, False),
        "cheer": fig.record("cheer", 1.3, cheer), "attack": fig.record("attack", 0.55, attack, False),
        "jump": fig.record("jump", 0.55, jump, False, 0.2), "die": fig.record("die", 1.4, die, False),
        "run": fig.record("run", 0.5, run, speed=0.8),
    }, small[0] / small[1], big[0] / big[1]


KINDS = {"humanoid": humanoid, "quadruped": quadruped, "bird": bird, "blob": blob}


def build(spec):
    fig, animate = KINDS[spec["kind"]](spec)
    dress(fig)
    # Skin, shirt, trousers and shoes are bodies of their own, so their edges
    # are sharp lines. In one mesh the colours would run over whole triangles.
    regions = getattr(fig, "regions", None) or (lambda name: 0)
    for region in dict.fromkeys(regions(part[0]) for part in fig.clay.parts):
        fig.shape.clay(fig.clay.only(lambda name: regions(name) == region), getattr(fig, "surface", MATTE))
    for clay, cell in fig.layers:
        fig.shape.clay(clay, cell=cell, lid=fig.lid)
    fig.plant()
    clips, stride, far = animate(fig)
    glb = pack_glb(spec["name"], fig.joints, fig.shape, clips, fig.glow, stride, far)
    used = {v for faces in fig.shape.faces.values() for f in faces for v in f}
    ys = [fig.shape.points[v][1] for v in used]
    return glb, {
        "vertices": len(used), "triangles": sum(map(len, fig.shape.faces.values())), "joints": len(fig.joints),
        "height": round(max(ys) - min(ys), 4), "stride": round(stride, 4), "seconds": {k: v[0] for k, v in clips.items()},
    }
