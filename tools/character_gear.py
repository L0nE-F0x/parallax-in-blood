"""Hats, scarves, capes and things to hold for tools/character.py."""
from math import cos, pi, sin

if __package__:
    from .character_mesh import GLOSS, GLOW, MATTE, METAL, TAU, add, between, mix, mul, quat, qmul, shade, smooth, turn, unit
    from .character_rig import mirror, pose
else:
    from character_mesh import GLOSS, GLOW, MATTE, METAL, TAU, add, between, mix, mul, quat, qmul, shade, smooth, turn, unit
    from character_rig import mirror, pose

STEEL = (0.72, 0.75, 0.8)
WOOD = (0.2, 0.085, 0.03)


def ring(fig, center, tilt=0.0, points=24, grow=0.0, clay=None):
    """A loop where a tilted plane through `center` cuts the body."""
    out, rot = [], quat(tilt)
    for i in range(points):
        d = turn(rot, (sin(TAU * i / points), 0, cos(TAU * i / points)))
        p = fig.clay.reach(center, d)
        if clay:
            q = clay.reach(center, d) if clay.at(*center) < 0 else center
            if sum((a - b) ** 2 for a, b in zip(q, center)) > sum((a - b) ** 2 for a, b in zip(p, center)):
                p = q
        out.append(add(p, mul(d, grow)))
    return out


def hat_seat(fig, high):
    """Center and radii for a brim, `high` of the way up the head. Hair counts."""
    c, r = fig.head, fig.head_size
    center = add(c, (0, r[1] * high, -r[2] * 0.06))
    loop = ring(fig, center, -8, 24, 0, fig.top)
    x = max(abs(p[0]) for p in loop)
    front, back = max(p[2] for p in loop), min(p[2] for p in loop)
    return (0, center[1], (front + back) / 2), x, (front - back) / 2


def cover(fig, at, rot):
    fig.lid = add(at, turn(rot, (0, 0.012 * fig.scale, 0))), turn(rot, (0, 1, 0))


def cap(fig):
    c, k = fig.color, fig.scale
    at, rx, rz = hat_seat(fig, 0.5)
    rot, fz = quat(-8), rz / rx
    r = rx * 1.05
    cover(fig, at, rot)
    fig.shape.lathe([(r, -0.012 * k), (r * 1.03, 0), (r * 0.99, 0.05 * k), (r * 0.82, 0.105 * k), (r * 0.5, 0.138 * k), (0.0, 0.15 * k)], at, c["outfit"], "head", rot=rot, squash=(1, fz), crease=60, segments=26)
    fig.shape.ball(add(at, turn(rot, (0, 0.152 * k, 0))), (0.02 * k, 0.012 * k, 0.02 * k), c["accent"], "head", segments=12, rings=6)
    # The peak is a flat lip that bends down.
    points, faces = [], []
    for row, (out, drop) in enumerate(((0.0, 0.0), (0.05, -0.004), (0.098, -0.02), (0.1, -0.027), (0.05, -0.013), (0.0, -0.012))):
        for i in range(13):
            a = (i / 12 - 0.5) * 2.3
            reach = out * k * cos(a * 0.62) ** 0.8
            points.append(add(at, turn(rot, (sin(a) * (r + reach * 0.45), drop * k - 0.004 * k * a * a, cos(a) * r * fz + reach))))
    for row in range(5):
        for i in range(12):
            a, b = row * 13 + i, row * 13 + i + 1
            faces += [(a, a + 13, b + 13), (a, b + 13, b)]
    fig.shape.add(points, faces, c["accent"], "head", crease=50)
    p = add(at, turn(rot, (0, 0.055 * k, r * fz * 0.985)))
    fig.shape.ball(p, (0.034 * k, 0.034 * k, 0.01 * k), c["second"], "head", rot=qmul(rot, quat(-14)), segments=18, rings=8)


def wizard_hat(fig):
    c, k = fig.color, fig.scale
    at, rx, rz = hat_seat(fig, 0.52)
    rot, fz, r = quat(-9), rz / rx, rx * 1.02
    cover(fig, at, rot)
    fig.shape.lathe([(r * 0.9, -0.012 * k), (r * 1.62, -0.026 * k), (r * 1.68, -0.018 * k), (r * 1.62, -0.008 * k), (r * 1.02, 0.012 * k), (r * 0.98, 0.03 * k)], at, c["outfit"], "head", rot=rot, squash=(1, fz), segments=30, crease=50)
    fig.shape.lathe([(r * 1.0, 0.004 * k), (r * 1.05, 0.008 * k), (r * 1.02, 0.045 * k), (r * 0.95, 0.049 * k)], at, c["accent"], "head", rot=rot, squash=(1, fz), segments=30)
    bend = add(at, turn(rot, (0, 0.15 * k, -0.02 * k)))
    fig.joint("hat", "head", bend)
    path = [turn(rot, p) for p in ((0, 0.03 * k, 0), (0, 0.09 * k, -0.004 * k), (0, 0.15 * k, -0.02 * k), (0.006 * k, 0.205 * k, -0.055 * k), (0.02 * k, 0.24 * k, -0.105 * k), (0.032 * k, 0.245 * k, -0.15 * k))]
    path = [add(at, p) for p in path]
    fig.shape.tube(path, [r * 0.97, r * 0.72, r * 0.5, r * 0.31, r * 0.16, r * 0.03], c["outfit"], lambda p: {"hat": smooth((p[1] - bend[1] + 0.04 * k) / (0.08 * k)) + 1e-4, "head": 1.0001 - smooth((p[1] - bend[1] + 0.04 * k) / (0.08 * k))}, segments=22, crease=70, up=(0, 0, 1))
    fig.swing("hat", path[-1], 120, 6, 0.3, 40)
    star(fig, add(at, turn(rot, (0, 0.075 * k, r * fz * 0.86))), 0.03 * k, qmul(rot, quat(-16)), c["accent"], "head")


def star(fig, at, size, rot, color, joint, material=MATTE):
    points, faces = [], []
    for i in range(10):
        a, r = TAU * i / 10, size * (1.0 if i % 2 == 0 else 0.46)
        points.append(add(at, turn(rot, (r * sin(a), r * cos(a), 0))))
    points += [add(at, turn(rot, (0, 0, size * 0.32))), add(at, turn(rot, (0, 0, -size * 0.32)))]
    for i in range(10):
        j = (i + 1) % 10
        faces += [(10, j, i), (11, i, j)]
    fig.shape.add(points, faces, color, joint, material, 20)


def crown(fig):
    c, k = fig.color, fig.scale
    at, rx, rz = hat_seat(fig, 0.66)
    rot, fz, r = quat(-9), rz / rx, rx * 1.0
    n, points, faces = 30, [], []
    for inner in (0, 1):
        for row in (0, 1):
            for i in range(n):
                a, q = TAU * i / n, r * (0.94 if inner else 1.0) * (1 + 0.07 * row)
                y = (-0.012 if row == 0 else 0.05 + 0.045 * (1 - abs((i % 5) / 2.5 - 1)) ** 1.0) * k
                points.append(add(at, turn(rot, (q * sin(a), y, q * fz * cos(a)))))
    for i in range(n):
        j = (i + 1) % n
        a, b, d, e = i, j, n + i, n + j
        faces += [(a, b, e), (a, e, d), (2 * n + a, 2 * n + e, 2 * n + b), (2 * n + a, 2 * n + d, 2 * n + e), (d, e, 2 * n + e), (d, 2 * n + e, 2 * n + d)]
    fig.shape.add(points, faces, c["accent"], "head", METAL, 25)
    for i in range(6):
        a = TAU * i / 6 + TAU / 12
        fig.shape.ball(add(at, turn(rot, (r * 1.02 * sin(a), 0.018 * k, r * 1.02 * fz * cos(a)))), 0.014 * k, c["outfit"], "head", GLOSS, segments=10, rings=6)


def helmet(fig):
    c, k = fig.color, fig.scale
    at, rx, rz = hat_seat(fig, 0.3)
    rot, fz, r = quat(-10), rz / rx, rx * 1.07
    h = fig.head_size[1] * 0.95
    cover(fig, at, rot)
    fig.shape.lathe([(r * 0.98, -0.02 * k), (r * 1.05, -0.018 * k), (r * 1.05, 0.012 * k), (r, 0.016 * k), (r * 0.97, h * 0.45), (r * 0.78, h * 0.78), (r * 0.42, h), (0, h * 1.06)], at, mix(c["outfit"], STEEL, 0.85), "head", METAL, rot, squash=(1, fz), crease=30, segments=26)
    path = [add(at, turn(rot, (0, h * 1.05 * sin(a) + 0.004 * k, r * fz * 1.0 * cos(a)))) for a in (0.75, 1.1, 1.45, 1.8, 2.15, 2.5, 2.85)]
    fig.shape.tube(path, [0.012 * k, 0.03 * k, 0.04 * k, 0.045 * k, 0.045 * k, 0.038 * k, 0.014 * k], c["accent"], "head", segments=12, crease=70)


def flower(fig):
    c, k = fig.color, fig.scale
    origin = fig.head
    d = unit((0.72, 0.62, 0.42))
    p = fig.clay.reach(origin, d)
    if fig.top and fig.top.at(*origin) < 0:
        q = fig.top.reach(origin, d)
        p = max((p, q), key=lambda v: sum((a - b) ** 2 for a, b in zip(v, origin)))
    rot = between((0, 0, 1), unit((0.55, 0.45, 0.72)))
    for i in range(5):
        a = TAU * i / 5
        fig.shape.ball(add(p, turn(rot, (0.036 * k * sin(a), 0.036 * k * cos(a), 0.012 * k))), (0.028 * k, 0.028 * k, 0.01 * k), c["outfit"], "head", rot=rot, segments=12, rings=8)
    fig.shape.ball(add(p, turn(rot, (0, 0, 0.018 * k))), (0.022 * k, 0.022 * k, 0.016 * k), c["accent"], "head", rot=rot, segments=12, rings=8)


def lenses(fig, thick, color, glass):
    k, paths = fig.scale, []
    for (p, n), s in zip(fig.eyes, (1, -1)):
        rot = between((0, 0, 1), unit((n[0] * 0.6, n[1] * 0.4, n[2])))
        c = add(p, mul(n, 0.022 * k))
        r = 0.056 * k
        fig.shape.tube([add(c, turn(rot, (r * cos(TAU * i / 20), r * sin(TAU * i / 20), 0))) for i in range(20)], thick * k, color, "head", METAL if glass else MATTE, 8, True)
        if glass:
            fig.shape.ball(add(c, turn(rot, (0, 0, 0.002))), (r * 0.98, r * 0.98, 0.012 * k), glass, "head", GLOSS, rot, 18, 8)
        paths.append((c, rot, r))
    a, b = paths[0], paths[1]
    fig.shape.tube([add(a[0], turn(a[1], (-a[2], 0, 0))), add(mix(a[0], b[0], 0.5), (0, 0.008 * k, 0.012 * k)), add(b[0], turn(b[1], (b[2], 0, 0)))], thick * 0.8 * k, color, "head", segments=8)
    return paths


def glasses(fig):
    k = fig.scale
    for (c, rot, r), s in zip(lenses(fig, 0.0075, fig.color["dark"], None), (1, -1)):
        side = fig.clay.reach(add(fig.head, (0, c[1] - fig.head[1], 0)), unit((s, 0, 0.12)))
        fig.shape.tube([add(c, turn(rot, (r * s, 0.004 * k, 0))), add(side, (0.004 * s, 0.004 * k, 0.03 * k)), add(side, (0.0, 0, -0.03 * k))], 0.006 * k, fig.color["dark"], "head", segments=8)


def goggles(fig):
    k, c = fig.scale, fig.color
    # Worn up on the forehead, so the eyes stay visible.
    up = 0.34
    loop = ring(fig, add(fig.head, (0, fig.head_size[1] * up, 0)), -14, 24, 0.004 * k, fig.top)
    fig.shape.tube(loop, 0.012 * k, c["dark"], "head", segments=8, closed=True, flat=1.6)
    for i in (1, -1):
        p = loop[i * 2]
        n = unit((p[0] * 0.8, 0.12, 0.2 * k))
        rot = between((0, 1, 0), n)
        fig.shape.lathe([(0.04 * k, -0.012 * k), (0.046 * k, 0.0), (0.046 * k, 0.02 * k), (0.036 * k, 0.024 * k)], p, c["accent"], "head", METAL, rot, 18)
        fig.shape.ball(add(p, mul(n, 0.016 * k)), (0.037 * k, 0.012 * k, 0.037 * k), mix(c["outfit"], (0.5, 0.9, 1), 0.5), "head", GLOSS, rot, 16, 8)


def scarf(fig):
    k, c = fig.scale, fig.color
    color = c["accent"] if fig.spec["kind"] == "humanoid" else c["outfit"]
    loop = ring(fig, fig.neck, fig.tilt, 20, 0.018 * k)
    mid = tuple(sum(p[i] for p in loop) / len(loop) for i in range(3))
    # Keep it round even where shoulders stick out.
    far = sorted(sum((a - b) ** 2 for a, b in zip(p, mid)) ** 0.5 for p in loop)[len(loop) // 3] * 1.12
    loop = [add(mid, mul(unit(tuple(a - b for a, b in zip(p, mid))), min(far, sum((a - b) ** 2 for a, b in zip(p, mid)) ** 0.5))) for p in loop]
    fig.shape.tube(loop, 0.03 * k, color, fig.collar, segments=10, closed=True, flat=1.05)
    # Two broad ends that hang from a knot. Each turns a little on its way
    # down, so one of them shows its flat side from wherever a player looks.
    back = add(min(loop, key=lambda p: p[2] - p[0] * 0.8), (0, 0, -0.012 * k))
    fig.shape.ball(back, (0.034 * k, 0.03 * k, 0.026 * k), color, fig.collar, segments=14, rings=9)
    for name, long, aside, twist in (("scarf", 0.27, 0.06, 62), ("shawl", 0.17, -0.035, -48)):
        drop = max(0.05 * k, min(long * k, back[1] - 0.05))
        tip = add(back, (aside * k, -drop, -0.05 * k - (long * k - drop) * 0.85))
        at = lambda t: add(mix(back, tip, t), (0, 0, -0.03 * k * sin(pi * t)))
        mid = at(0.45)
        fig.joint(name, fig.collar, back)
        fig.joint(name + "2", name, mid)

        def follow(p, name=name, tip=tip):
            t = sum((a - b) * (c - b) for a, b, c in zip(p, back, tip)) / sum((c - b) ** 2 for b, c in zip(back, tip))
            low = smooth((t - 0.2) / 0.5)
            return {key: v for key, v in {name: 1 - low, name + "2": low}.items() if v > 0.001}

        rows = [i / 9 for i in range(10)]
        wide = [(0.024 + 0.036 * smooth(t / 0.55) - 0.008 * smooth((t - 0.6) / 0.4)) * k * (1 if name == "scarf" else 0.84) for t in rows]
        ups = [turn(quat(0, twist * smooth(t * 1.2)), (0, 0, 1)) for t in rows]
        band = lambda p, tip=tip: shade(color, 0.45) if sum((a - b) ** 2 for a, b in zip(p, tip)) ** 0.5 < 0.05 * k else color
        fig.shape.tube([at(t) for t in rows], wide, band, follow, segments=12, flat=[0.0078 * k / w for w in wide], up=ups, crease=50)
        fig.swing(name, mid, 75, 7, 0.7, 48)
        fig.swing(name + "2", tip, 45, 4, 0.55, 42)


def bow(fig):
    k, c = fig.scale, fig.color
    p = fig.clay.reach(fig.neck, unit(fig.bib))
    color = c["accent"] if fig.spec["kind"] == "humanoid" else c["outfit"]
    at = add(p, (0, 0, 0.012 * k))
    for s in (1, -1):
        fig.shape.tube([at, add(at, (0.03 * k * s, 0.004 * k, 0.004 * k)), add(at, (0.062 * k * s, 0.006 * k, 0))], [0.01 * k, 0.026 * k, 0.034 * k], color, fig.collar, segments=10, flat=0.5, up=(0, 0, 1), crease=60)
    fig.shape.ball(add(at, (0, 0, 0.006 * k)), (0.017 * k, 0.019 * k, 0.014 * k), shade(color, -0.25), fig.collar, segments=12, rings=8)


def bell(fig):
    k, c = fig.scale, fig.color
    loop = ring(fig, fig.neck, fig.tilt, 20, 0.004 * k)
    mid = tuple(sum(p[i] for p in loop) / len(loop) for i in range(3))
    far = sorted(sum((a - b) ** 2 for a, b in zip(p, mid)) ** 0.5 for p in loop)[len(loop) // 3] * 1.12
    loop = [add(mid, mul(unit(tuple(a - b for a, b in zip(p, mid))), min(far, sum((a - b) ** 2 for a, b in zip(p, mid)) ** 0.5))) for p in loop]
    fig.shape.tube(loop, 0.014 * k, c["outfit"], fig.collar, segments=8, closed=True, flat=1.3)
    top = add(loop[0], (0, -0.004 * k, 0.01 * k))
    fig.joint("bell", fig.collar, top)
    fig.shape.ball(add(top, (0, -0.03 * k, 0.004 * k)), 0.03 * k, c["accent"], "bell", METAL, segments=16, rings=10)
    fig.shape.tube([add(top, (0.0305 * k * sin(a), -0.034 * k, 0.004 * k + 0.0305 * k * cos(a))) for a in (TAU * i / 16 for i in range(16))], 0.0035 * k, c["dark"], "bell", closed=True, segments=6)
    fig.swing("bell", add(top, (0, -0.04 * k, 0)), 160, 4, 0.1, 40)


def cape(fig):
    c = fig.color
    joint, top, half, length, lean = fig.cape
    color = c["accent"] if fig.spec["kind"] == "humanoid" and fig.has["outfit"] != "overalls" else c["outfit"]
    down, out = (0, -cos(lean), -sin(lean)), (0, sin(lean), -cos(lean))
    at = lambda t: add(top, mul(down, length * t))
    fig.joint("cape", joint, at(0))
    fig.joint("cape2", "cape", at(0.45))
    rows, cols, points, faces, under = 9, 9, [], [], []
    for side in (0, 1):
        for i in range(rows):
            t = i / (rows - 1)
            for j in range(cols):
                s = j / (cols - 1) * 2 - 1
                fold = 0.012 * cos(s * pi * 3) * t + s * s * 0.055 * (1 - t * 0.75) + (0.007 if side else 0.0)
                p = add(at(t * (1 + 0.1 * s * s)), mul(out, -fold))
                points.append((half * (0.72 + 0.75 * t ** 0.8) * s, p[1], p[2]))
    n = rows * cols
    for i in range(rows - 1):
        for j in range(cols - 1):
            a, b, d, e = i * cols + j, i * cols + j + 1, (i + 1) * cols + j, (i + 1) * cols + j + 1
            faces += [(a, b, e), (a, e, d)]
            under += [(n + a, n + e, n + b), (n + a, n + d, n + e)]
    rim = [j for j in range(cols)] + [i * cols + cols - 1 for i in range(1, rows)] + [(rows - 1) * cols + j for j in range(cols - 2, -1, -1)] + [i * cols for i in range(rows - 2, 0, -1)]
    edge = []
    for a, b in zip(rim, rim[1:] + rim[:1]):
        edge += [(a, n + a, n + b), (a, n + b, b)]

    def follow(p):
        t = (down[1] * (p[1] - top[1]) + down[2] * (p[2] - top[2])) / length
        low, stay = smooth((t - 0.3) / 0.4), 1 - smooth(t / 0.2)
        return {k: v for k, v in {joint: stay, "cape": (1 - stay) * (1 - low), "cape2": (1 - stay) * low}.items() if v > 0.001}

    fig.shape.add(points, faces + edge, color, follow, crease=60)
    fig.shape.add(points, under, shade(color, -0.5), follow, crease=60)
    fig.swing("cape", at(0.45), 75, 7, 0.75, 75)
    fig.swing("cape2", at(1), 60, 6, 0.6, 60)
    for s in (1, -1):
        p = add((half * 0.72 * s, top[1], top[2]), mul(out, -0.062))
        fig.shape.ball(p, (0.017, 0.017, 0.012), c["accent"], joint, METAL, segments=12, rings=6)


def backpack(fig):
    c, k = fig.color, 1.0
    joint, at, out = fig.pack
    color = c["accent"] if fig.spec["kind"] == "humanoid" else c["outfit"]
    rot = between((0, 0, -1), out)
    put = lambda p: add(at, turn(rot, p))
    square = [(cos(a) * (0.066 + 0.01 * abs(sin(2 * a))), sin(a) * (0.074 + 0.012 * abs(sin(2 * a)))) for a in (TAU * i / 16 for i in range(16))]
    fig.shape.slab(square, 0.038, put((0, 0, -0.03)), rot, color, joint, bevel=0.2)
    fig.shape.slab([(x * 0.7, y * 0.5) for x, y in square], 0.016, put((0, -0.026, -0.074)), rot, shade(color, 0.18), joint, bevel=0.2)
    fig.shape.tube([put((-0.07, 0.078, -0.03)), put((0, 0.084, -0.03)), put((0.07, 0.078, -0.03))], 0.024, c["second"], joint, segments=12, crease=60)
    fig.shape.ball(put((0, 0.004, -0.076)), (0.011, 0.011, 0.007), c["dark"], joint, METAL, segments=10, rings=6)


def wings(fig):
    c = fig.color
    joint, at, out = fig.pack
    color = c["second"]
    fig.pair("fan", joint, add(at, (0.028, 0.03, -0.008)))
    for side, flip in (("L", lambda p: p), ("R", mirror)):
        name = "fan" + side
        for i, (a, long, wide) in enumerate(((62, 0.23, 0.034), (38, 0.235, 0.034), (14, 0.205, 0.032), (-12, 0.16, 0.029), (-40, 0.115, 0.025))):
            d = unit((cos(a * pi / 180), sin(a * pi / 180), -0.42))
            root = add(at, (0.028, 0.03, -0.012 - 0.004 * i))
            fig.shape.tube([flip(add(root, mul(d, long * t))) for t in (0.0, 0.25, 0.55, 0.8, 0.95, 1.0)], [wide * v for v in (0.45, 0.85, 1.0, 0.8, 0.4, 0.08)],
                           (lambda p, r=flip(root), long=long: mix(color, c["accent"], smooth((sum((a - b) ** 2 for a, b in zip(p, r)) ** 0.5 / long - 0.6) * 4) * 0.75)), name, segments=8, flat=0.3, up=(0, 0, 1), crease=60)
        fig.swing(name, flip(add(at, (0.18, 0.12, -0.08))), 150, 7, 0.5, 45)


def grip(fig):
    # Fingers close around what the right hand holds.
    fig.base = pose(fig.base, {"fingersR.rz": 40, "fingers2R.rz": 46})
    return add(fig.wrist, mul(fig.way, 0.024))


def sword(fig):
    c, hand = fig.color, mirror(grip(fig))
    put = lambda p: add(hand, p)
    fig.shape.tube([put((0, 0, -0.045)), put((0, 0, 0.04))], 0.012, c["dark"], "handR", segments=10)
    fig.shape.ball(put((0, 0, -0.052)), 0.018, c["accent"], "handR", METAL, segments=12, rings=8)
    fig.shape.tube([put((0, -0.062, 0.05)), put((0, -0.03, 0.043)), put((0, 0.03, 0.043)), put((0, 0.062, 0.05))], [0.012, 0.014, 0.014, 0.012], c["accent"], "handR", METAL, 10, crease=60)
    # The blade is flat and pointed, with a ridge.
    points, faces = [], []
    for z, w in ((0.045, 0.027), (0.27, 0.03), (0.33, 0.0)):
        for x, y in ((0, w), (0.0075 if w else 0, 0), (0, -w), (-0.0075 if w else 0, 0)):
            points.append(put((x, y, z)))
    for r in range(2):
        for i in range(4):
            a, b = r * 4 + i, r * 4 + (i + 1) % 4
            faces += [(a, b, b + 4), (a, b + 4, a + 4)]
    fig.shape.add(points, [f[::-1] for f in faces], STEEL, "handR", METAL, 15)


def staff(fig):
    c, hand = fig.color, mirror(grip(fig))
    put = lambda p: add(hand, p)
    fig.shape.tube([put((0, 0, -0.2)), put((0.002, 0.002, 0)), put((0, -0.002, 0.2)), put((0, 0.0, 0.3))], [0.013, 0.013, 0.014, 0.018], WOOD, "handR", segments=10)
    for i in range(3):
        a = TAU * i / 3
        fig.shape.tube([put((0.01 * cos(a), 0.01 * sin(a), 0.29)), put((0.045 * cos(a), 0.045 * sin(a), 0.325)), put((0.044 * cos(a), 0.044 * sin(a), 0.365)), put((0.02 * cos(a), 0.02 * sin(a), 0.4))], [0.01, 0.011, 0.009, 0.004], WOOD, "handR", segments=8)
    fig.shape.ball(put((0, 0, 0.352)), 0.034, c["accent"], "handR", GLOW, segments=16, rings=10)


def lantern(fig):
    c, hand = fig.color, mirror(grip(fig))
    fig.joint("lamp", "handR", add(hand, (0, -0.02, 0.03)))
    # Built hanging in front of the resting hand. The spring keeps it upright.
    at = add(hand, (0, -0.115, 0.03))
    put = lambda p: add(at, p)
    fig.shape.tube([put((-0.03, 0.045, 0)), put((-0.024, 0.08, 0)), put((0, 0.095, 0)), put((0.024, 0.08, 0)), put((0.03, 0.045, 0))], 0.005, c["dark"], "lamp", METAL, 8)
    fig.shape.lathe([(0.0, 0.06), (0.02, 0.055), (0.044, 0.036), (0.044, 0.03), (0.0, 0.03)][::-1], at, c["dark"], "lamp", METAL)
    fig.shape.lathe([(0.0, -0.05), (0.042, -0.05), (0.044, -0.036), (0.0, -0.034)], at, c["dark"], "lamp", METAL)
    fig.shape.ball(put((0, -0.002, 0)), (0.033, 0.036, 0.033), c["accent"], "lamp", GLOW, segments=16, rings=10)
    for i in range(4):
        a = TAU * i / 4 + 0.6
        fig.shape.tube([put((0.038 * cos(a), -0.04, 0.038 * sin(a))), put((0.038 * cos(a), 0.034, 0.038 * sin(a)))], 0.004, c["dark"], "lamp", METAL, 6)
    fig.hang.append("lamp")
    fig.swing("lamp", at, 60, 2.5, 0.2, 45)


def shield(fig):
    c = fig.color
    a, b = fig.at("foreL"), fig.at("handL")
    face = turn(quat(0, 0, 36), (1, 0, 0.0))
    at = add(mix(a, b, 0.6), mul(face, 0.05))
    rot = qmul(between((0, 0, 1), face), quat(0, 0, 0))
    disc = [(0.105 * cos(TAU * i / 24), 0.105 * sin(TAU * i / 24)) for i in range(24)]
    fig.shape.slab(disc, 0.011, at, rot, c["outfit"], "foreL", bevel=0.12, dome=0.022)
    fig.shape.tube([add(at, turn(rot, (*[1.0 * v for v in p], 0))) for p in disc], 0.013, mix(c["accent"], STEEL, 0.3), "foreL", METAL, 8, True)
    star(fig, add(at, turn(rot, (0, 0, 0.026))), 0.055, rot, c["accent"], "foreL", METAL)


MAKE = {f.__name__: f for f in (cap, wizard_hat, crown, helmet, flower, glasses, goggles, scarf, bow, bell, cape, backpack, wings, sword, staff, lantern, shield)}


def dress(fig):
    for item in fig.spec["accessories"]:
        MAKE[item](fig)
