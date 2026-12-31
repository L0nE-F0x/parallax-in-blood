"""SVG drawings as pictures: shapes, paths, strokes, gradients, clips, groups, symbols and simple styles.

Everything is painted here, without a library, so an import needs nothing installed. Letters, filters, masks, patterns
and pictures inside the drawing are left out and named. The file is untrusted and is read in the worker of tools/intake.py.
"""
from math import acos, atan2, ceil, cos, hypot, isfinite, pi, radians, sin, sqrt, tan
import re
import time
import xml.etree.ElementTree as ET

SIDE = 1024             # of the longer side of the picture
SECONDS = 60
AGAIN = "Save it again, or export it as PNG."
STILL = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
NAMES = dict(row.split(":") for row in (
    "aliceblue:f0f8ff antiquewhite:faebd7 aqua:00ffff aquamarine:7fffd4 azure:f0ffff beige:f5f5dc bisque:ffe4c4 black:000000 blanchedalmond:ffebcd blue:0000ff blueviolet:8a2be2 brown:a52a2a "
    "burlywood:deb887 cadetblue:5f9ea0 chartreuse:7fff00 chocolate:d2691e coral:ff7f50 cornflowerblue:6495ed cornsilk:fff8dc crimson:dc143c cyan:00ffff darkblue:00008b darkcyan:008b8b "
    "darkgoldenrod:b8860b darkgray:a9a9a9 darkgreen:006400 darkgrey:a9a9a9 darkkhaki:bdb76b darkmagenta:8b008b darkolivegreen:556b2f darkorange:ff8c00 darkorchid:9932cc darkred:8b0000 "
    "darksalmon:e9967a darkseagreen:8fbc8f darkslateblue:483d8b darkslategray:2f4f4f darkslategrey:2f4f4f darkturquoise:00ced1 darkviolet:9400d3 deeppink:ff1493 deepskyblue:00bfff dimgray:696969 "
    "dimgrey:696969 dodgerblue:1e90ff firebrick:b22222 floralwhite:fffaf0 forestgreen:228b22 fuchsia:ff00ff gainsboro:dcdcdc ghostwhite:f8f8ff gold:ffd700 goldenrod:daa520 gray:808080 green:008000 "
    "greenyellow:adff2f grey:808080 honeydew:f0fff0 hotpink:ff69b4 indianred:cd5c5c indigo:4b0082 ivory:fffff0 khaki:f0e68c lavender:e6e6fa lavenderblush:fff0f5 lawngreen:7cfc00 lemonchiffon:fffacd "
    "lightblue:add8e6 lightcoral:f08080 lightcyan:e0ffff lightgoldenrodyellow:fafad2 lightgray:d3d3d3 lightgreen:90ee90 lightgrey:d3d3d3 lightpink:ffb6c1 lightsalmon:ffa07a lightseagreen:20b2aa "
    "lightskyblue:87cefa lightslategray:778899 lightslategrey:778899 lightsteelblue:b0c4de lightyellow:ffffe0 lime:00ff00 limegreen:32cd32 linen:faf0e6 magenta:ff00ff maroon:800000 "
    "mediumaquamarine:66cdaa mediumblue:0000cd mediumorchid:ba55d3 mediumpurple:9370db mediumseagreen:3cb371 mediumslateblue:7b68ee mediumspringgreen:00fa9a mediumturquoise:48d1cc "
    "mediumvioletred:c71585 midnightblue:191970 mintcream:f5fffa mistyrose:ffe4e1 moccasin:ffe4b5 navajowhite:ffdead navy:000080 oldlace:fdf5e6 olive:808000 olivedrab:6b8e23 orange:ffa500 "
    "orangered:ff4500 orchid:da70d6 palegoldenrod:eee8aa palegreen:98fb98 paleturquoise:afeeee palevioletred:db7093 papayawhip:ffefd5 peachpuff:ffdab9 peru:cd853f pink:ffc0cb plum:dda0dd "
    "powderblue:b0e0e6 purple:800080 rebeccapurple:663399 red:ff0000 rosybrown:bc8f8f royalblue:4169e1 saddlebrown:8b4513 salmon:fa8072 sandybrown:f4a460 seagreen:2e8b57 seashell:fff5ee "
    "sienna:a0522d silver:c0c0c0 skyblue:87ceeb slateblue:6a5acd slategray:708090 slategrey:708090 snow:fffafa springgreen:00ff7f steelblue:4682b4 tan:d2b48c teal:008080 thistle:d8bfd8 "
    "tomato:ff6347 turquoise:40e0d0 violet:ee82ee wheat:f5deb3 white:ffffff whitesmoke:f5f5f5 yellow:ffff00 yellowgreen:9acd32").split())
# What a thing takes over from the group that it is in.
HANDED = ("fill", "fill-opacity", "fill-rule", "clip-rule", "stroke", "stroke-width", "stroke-opacity", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray",
          "stroke-dashoffset", "color", "visibility", "font-size")
UNITS = {"": 1, "px": 1, "pt": 4 / 3, "pc": 16, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96, "q": 96 / 101.6, "em": 16, "rem": 16, "ex": 8}
NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def tag(node):
    return node.tag.rpartition("}")[2] if isinstance(node.tag, str) else ""


def length(text, whole=0.0, usual=0.0):
    found = re.fullmatch(rf"\s*({NUMBER})\s*(%|[A-Za-z]*)\s*", text or "")
    if not found or found[2] != "%" and found[2].lower() not in UNITS:
        return usual
    value = float(found[1])
    return value * whole / 100 if found[2] == "%" else value * UNITS[found[2].lower()]


def numbers(text):
    return [float(v) for v in re.findall(NUMBER, text or "")]


def times(a, b):
    """First b, then a."""
    return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
            a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])


def inverse(m):
    size = m[0] * m[3] - m[1] * m[2]
    if abs(size) < 1e-18:
        return None
    a, b, c, d = m[3] / size, -m[1] / size, -m[2] / size, m[0] / size
    return a, b, c, d, -(a * m[4] + c * m[5]), -(b * m[4] + d * m[5])


def place(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def moved(text):
    """The matrix of a transform attribute."""
    out = STILL
    for name, inner in re.findall(r"([A-Za-z]+)\s*\(([^)]*)\)", text or ""):
        v = numbers(inner)
        if name == "matrix" and len(v) == 6:
            one = tuple(v)
        elif name == "translate" and v:
            one = 1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0
        elif name == "scale" and v:
            one = v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0
        elif name == "rotate" and v:
            a = radians(v[0])
            one = cos(a), sin(a), -sin(a), cos(a), 0, 0
            if len(v) > 2:
                one = times(times((1, 0, 0, 1, v[1], v[2]), one), (1, 0, 0, 1, -v[1], -v[2]))
        elif name == "skewX" and v:
            one = 1, 0, tan(radians(v[0])), 1, 0, 0
        elif name == "skewY" and v:
            one = 1, tan(radians(v[0])), 0, 1, 0, 0
        else:
            continue
        out = times(out, one)
    return out


def colour(text, own="black"):
    """(red, green, blue, opacity), or None for a paint that this is not."""
    text = (text or "").strip().lower()
    if text == "currentcolor":
        text = own.strip().lower() if own.strip().lower() != "currentcolor" else "black"
    text = "#" + NAMES[text] if text in NAMES else text
    if re.fullmatch(r"#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})", text):
        text = text[1:] if len(text) > 5 else "".join(c * 2 for c in text[1:])
        return (*(int(text[k:k + 2], 16) for k in (0, 2, 4)), int(text[6:8], 16) / 255 if len(text) == 8 else 1.0)
    if text == "transparent":
        return 0, 0, 0, 0.0
    found = re.fullmatch(r"(rgb|hsl)a?\(([^)]*)\)", text)
    if not found:
        return None
    parts = re.findall(rf"({NUMBER})(%|deg)?", found[2])
    if len(parts) < 3:
        return None
    alpha = min(max(float(parts[3][0]) / (100 if parts[3][1] else 1), 0), 1) if len(parts) > 3 else 1.0
    if found[1] == "rgb":
        return (*(min(max(round(float(v) * (2.55 if unit else 1)), 0), 255) for v, unit in parts[:3]), alpha)
    h, s, light = float(parts[0][0]) % 360 / 30, min(float(parts[1][0]) / 100, 1), min(float(parts[2][0]) / 100, 1)
    a = s * min(light, 1 - light)
    return (*(round(255 * (light - a * max(-1, min((n + h) % 12 - 3, 9 - (n + h) % 12, 1)))) for n in (0, 8, 4)), alpha)


def is_svg(data):
    """An SVG by its content. A web page can hold drawings too, and is none."""
    head = bytes(data[:3]).removeprefix(b"\xef\xbb\xbf") + bytes(data[3:4096])
    return head.lstrip()[:1] == b"<" and bool(re.search(rb"<(?:\w+:)?svg[\s>]", data)) and not re.search(rb"(?i)<!doctype html|<html[\s>]", head)


# ---- Outlines: lists of (points, closed) -----------------------------------------

def bend(points, fine):
    """A curve through two ends with one or two handles as short lines, without its first point."""
    far = sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:])) * fine
    n = min(max(ceil(sqrt(max(far, 0)) * 1.4), 2), 200)
    out = []
    for k in range(1, n + 1):
        t = k / n
        u = 1 - t
        w = (u * u, 2 * u * t, t * t) if len(points) == 3 else (u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t)
        out.append((sum(a * p[0] for a, p in zip(w, points)), sum(a * p[1] for a, p in zip(w, points))))
    return out


def arc(x0, y0, rx, ry, turn, large, sweep, x, y, fine):
    """A part of an ellipse as short lines, as the SVG standard describes it (F.6)."""
    rx, ry = abs(rx), abs(ry)
    if not rx or not ry or (x0, y0) == (x, y):
        return [(x, y)]
    a = radians(turn)
    ca, sa = cos(a), sin(a)
    dx, dy = (x0 - x) / 2, (y0 - y) / 2
    px, py = ca * dx + sa * dy, ca * dy - sa * dx
    big = (px / rx) ** 2 + (py / ry) ** 2
    if big > 1:
        rx, ry = rx * sqrt(big), ry * sqrt(big)
    under = (rx * py) ** 2 + (ry * px) ** 2
    f = sqrt(max(((rx * ry) ** 2 - under) / under, 0)) * (-1 if large == sweep else 1)
    qx, qy = f * rx * py / ry, -f * ry * px / rx
    cx, cy = ca * qx - sa * qy + (x0 + x) / 2, sa * qx + ca * qy + (y0 + y) / 2
    begin = atan2((py - qy) / ry, (px - qx) / rx)
    way = atan2((-py - qy) / ry, (-px - qx) / rx) - begin
    if sweep and way < 0:
        way += 2 * pi
    elif not sweep and way > 0:
        way -= 2 * pi
    n = min(max(ceil(abs(way) * sqrt(max(rx, ry) * fine) * 1.2), 2), 600)
    out = [(cx + rx * cos(begin + way * k / n) * ca - ry * sin(begin + way * k / n) * sa, cy + rx * cos(begin + way * k / n) * sa + ry * sin(begin + way * k / n) * ca) for k in range(1, n)]
    return [*out, (x, y)]


def path(text, fine):
    """The rings and lines of a path. What follows a mistake is not drawn, as the standard asks."""
    words = re.findall(rf"[MmZzLlHhVvCcSsQqTtAa]|{NUMBER}", re.sub(r"[,\s]+", " ", text or ""))
    # The two marks of an arc may be written without a space: 1 1 0 01.5.5
    out, ring, k, x, y, sx, sy, last, handle = [], [], 0, 0.0, 0.0, 0.0, 0.0, "", None
    many = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2, "a": 7, "z": 0}
    how = None

    def finish(closed):
        nonlocal ring
        if len(ring) > 1 or ring and closed:
            out.append((ring, closed))
        ring = []
    while k < len(words):
        if re.fullmatch("[A-Za-z]", words[k]):
            how = words[k]
            k += 1
        elif how is None or how in "Zz":
            break
        low, near = how.lower(), how.islower()
        if low == "z":
            if ring:
                finish(True)
            x, y, last, handle = sx, sy, "z", None
            continue
        need, v = many[low], []
        while len(v) < need and k < len(words):
            word = words[k]
            if re.fullmatch("[A-Za-z]", word):
                break
            if low == "a" and len(v) in (3, 4) and word not in ("0", "1"):
                if word[0] not in "01":
                    break
                v.append(float(word[0]))
                rest = re.findall(NUMBER, word[1:])
                words[k:k + 1] = rest
                continue
            v.append(float(word))
            k += 1
        if len(v) < need:
            break
        bx, by = (x, y) if near else (0.0, 0.0)
        if low == "m":
            finish(False)
            x, y = v[0] + bx, v[1] + by
            sx, sy, ring, how = x, y, [(x, y)], "l" if near else "L"
        else:
            if not ring:
                ring = [(x, y)]
            if low == "l":
                x, y = v[0] + bx, v[1] + by
                ring.append((x, y))
            elif low == "h":
                x = v[0] + bx
                ring.append((x, y))
            elif low == "v":
                y = v[0] + by
                ring.append((x, y))
            elif low == "a":
                ex, ey = v[5] + bx, v[6] + by
                ring += arc(x, y, v[0], v[1], v[2], bool(v[3]), bool(v[4]), ex, ey, fine)
                x, y = ex, ey
            else:
                points = [(v[n] + bx, v[n + 1] + by) for n in range(0, need, 2)]
                if low in "st":
                    same = last in ("cs" if low == "s" else "qt") and handle
                    points = [(2 * x - handle[0], 2 * y - handle[1]) if same else (x, y), *points]
                handle = points[-2]
                ring += bend([(x, y), *points], fine)
                x, y = points[-1]
        if low not in "csqt":
            handle = None
        last = low
    finish(False)
    return out


def shape(node, how, view, fine):
    """The outline of a basic shape, or None for something that is no shape."""
    what, get = tag(node), lambda key, whole=0.0: length(how.get(key, node.get(key)), whole)
    wide, high = view
    if what == "path":
        return path(how.get("d", node.get("d")), fine)
    if what == "rect":
        x, y, w, h = get("x", wide), get("y", high), get("width", wide), get("height", high)
        if w <= 0 or h <= 0:
            return []
        given = [how.get(k, node.get(k)) for k in ("rx", "ry")]
        rx, ry = (length(v, s) if v not in (None, "auto") else None for v, s in zip(given, (wide, high)))
        rx, ry = rx if rx is not None else ry or 0, ry if ry is not None else rx or 0
        rx, ry = min(max(rx, 0), w / 2), min(max(ry, 0), h / 2)
        if not rx or not ry:
            return [([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)]
        ring = [(x + rx, y), (x + w - rx, y)]
        for ex, ey, tx, ty in ((x + w, y + ry, x + w, y + h - ry), (x + w - rx, y + h, x + rx, y + h), (x, y + h - ry, x, y + ry), (x + rx, y, None, None)):
            ring += arc(*ring[-1], rx, ry, 0, False, True, ex, ey, fine)
            if tx is not None:
                ring.append((tx, ty))
        return [(ring[:-1], True)]
    if what in ("circle", "ellipse"):
        x, y, both = get("cx", wide), get("cy", high), hypot(wide, high) / sqrt(2)
        rx, ry = (get("r", both),) * 2 if what == "circle" else (get("rx", wide), get("ry", high))
        if rx <= 0 or ry <= 0:
            return []
        return [([(x + rx, y), *arc(x + rx, y, rx, ry, 0, False, True, x - rx, y, fine), *arc(x - rx, y, rx, ry, 0, False, True, x + rx, y, fine)][:-1], True)]
    if what == "line":
        return [([(get("x1", wide), get("y1", high)), (get("x2", wide), get("y2", high))], False)]
    if what in ("polyline", "polygon"):
        v = numbers(node.get("points"))
        ring = list(zip(v[::2], v[1::2]))
        return [(ring, what == "polygon")] if len(ring) > 1 else []
    return None


def dashes(lines, sizes, start):
    """Lines cut into pieces with gaps between them."""
    whole, out = sum(sizes), []
    for ring, closed in lines:
        points = [*ring, ring[0]] if closed else ring
        at, n = start % whole, 0
        while at >= sizes[n]:
            at -= sizes[n]
            n = (n + 1) % len(sizes)
        left, now = sizes[n] - at, [points[0]] if n % 2 == 0 else None
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            far, gone = hypot(x1 - x0, y1 - y0), 0.0
            while far - gone > left:
                gone += left
                spot = x0 + (x1 - x0) * gone / far, y0 + (y1 - y0) * gone / far
                if now is not None:
                    out.append(([*now, spot], False))
                    check(len(out) < 200000, "The dashed lines of this SVG are too fine. " + AGAIN)
                n = (n + 1) % len(sizes)
                left, now = sizes[n], [spot] if n % 2 == 0 else None
            left -= far - gone
            if now is not None:
                now.append((x1, y1))
        if now and len(now) > 1:
            out.append((now, False))
    return out


def stroke(lines, wide, cap, joint, most, fine):
    """The area that a pen covers, as rings that all turn the same way."""
    half, out = wide / 2, []
    steps = min(max(ceil(sqrt(half * fine) * 4), 4), 120)

    def pie(x, y, a, b):
        """A piece of a circle around a corner."""
        n = max(ceil(abs(b - a) / pi * steps), 1)
        out.append([(x, y), *((x + half * cos(a + (b - a) * k / n), y + half * sin(a + (b - a) * k / n)) for k in range(n + 1))])
    for ring, closed in lines:
        points = [ring[0]]
        for p in ring[1:]:
            if hypot(p[0] - points[-1][0], p[1] - points[-1][1]) > 1e-9:
                points.append(p)
        if closed and len(points) > 1 and hypot(points[0][0] - points[-1][0], points[0][1] - points[-1][1]) <= 1e-9:
            points.pop()
        if len(points) == 1:
            x, y = points[0]
            if cap == "round":
                pie(x, y, 0, 2 * pi)
            elif cap == "square":
                out.append([(x - half, y - half), (x + half, y - half), (x + half, y + half), (x - half, y + half)])
            continue
        closed = closed and len(points) > 2
        ways = []
        for k in range(len(points) if closed else len(points) - 1):
            (x0, y0), (x1, y1) = points[k], points[(k + 1) % len(points)]
            far = hypot(x1 - x0, y1 - y0)
            ux, uy = (x1 - x0) / far, (y1 - y0) / far
            ways.append((ux, uy))
            if cap == "square" and not closed:
                if k == 0:
                    x0, y0 = x0 - ux * half, y0 - uy * half
                if k == len(points) - 2:
                    x1, y1 = x1 + ux * half, y1 + uy * half
            nx, ny = -uy * half, ux * half
            out.append([(x0 - nx, y0 - ny), (x1 - nx, y1 - ny), (x1 + nx, y1 + ny), (x0 + nx, y0 + ny)])
        if cap == "round" and not closed:
            for (x, y), (ux, uy) in ((points[0], ways[0]), (points[-1], (-ways[-1][0], -ways[-1][1]))):
                a = atan2(uy, ux)
                pie(x, y, a + pi / 2, a + 3 * pi / 2)
        for k in range(0 if closed else 1, len(points) if closed else len(points) - 1):
            (ax, ay), (bx, by), (x, y) = ways[k - 1], ways[k], points[k]
            cross, along = ax * by - ay * bx, ax * bx + ay * by
            if abs(cross) < 1e-6 and along > 0:
                continue
            side = -1 if cross > 0 else 1       # The gap is on the outside of the bend.
            p, q = (x - ay * half * side, y + ax * half * side), (x - by * half * side, y + bx * half * side)
            if joint == "round":
                a = atan2(p[1] - y, p[0] - x)
                b = a + (acos(min(max(along, -1), 1)) if cross > 0 or abs(cross) < 1e-6 else -acos(min(max(along, -1), 1)))
                pie(x, y, *((a, b) if b > a else (b, a)))
                continue
            corner = [(x, y), p, q]
            if joint not in ("bevel",) and (1 + along) * most * most >= 2:      # 1/sin of half the angle is at most the limit.
                far = half / sqrt((1 + along) / 2)
                mx, my = p[0] + q[0] - 2 * x, p[1] + q[1] - 2 * y
                size = hypot(mx, my)
                if size > 1e-12:
                    corner.insert(2, (x + mx / size * far, y + my / size * far))
            area = sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(corner, corner[1:] + corner[:1]))
            out.append(corner if area > 0 else corner[::-1])
    return out


# ---- Painting ---------------------------------------------------------------------

def in_time(end):
    check(time.monotonic() < end, "This SVG is too detailed to paint here. Export it as PNG.")


def cover(rings, wide, high, even, end):
    """For each row the pieces (from, to, share 0 to 255) that the rings cover."""
    rows = {}
    for ring in rings:
        in_time(end)
        for n, ((x0, y0), (x1, y1)) in enumerate(zip(ring, ring[1:] + ring[:1]), 1):
            if n % 1000 == 0:
                in_time(end)
            if y0 == y1:
                continue
            way = 1.0
            if y0 > y1:
                x0, y0, x1, y1, way = x1, y1, x0, y0, -1.0
            if y1 <= 0 or y0 >= high:
                continue
            slope = (x1 - x0) / (y1 - y0)
            if y0 < 0:
                x0, y0 = x0 - y0 * slope, 0.0
            y1, y, x = min(y1, high), y0, x0
            for row in range(int(y0), ceil(y1)):
                low = min(row + 1.0, y1)
                if low <= y:
                    continue
                to = x0 + (low - y0) * slope
                a, b = (x, to) if x <= to else (to, x)
                part, cells = way * (low - y), rows.setdefault(row, {})
                a, b = min(max(a, 0.0), wide), min(max(b, 0.0), wide)
                first, last = int(a), int(b)
                if first == last or b - a < 1e-9:
                    cell = cells.setdefault(first, [0.0, 0.0])
                    cell[0] += part
                    cell[1] += part * ((a + b) / 2 - first)
                else:
                    each = part / (b - a)
                    for n in range(first, last + 1):
                        p, q = max(a, n), min(b, n + 1)
                        if q > p:
                            cell = cells.setdefault(n, [0.0, 0.0])
                            cell[0] += each * (q - p)
                            cell[1] += each * (q - p) * ((p + q) / 2 - n)
                x, y = to, low

    def share(v):
        v = abs(v)
        if even:
            v %= 2
            v = 2 - v if v > 1 else v
        return min(int(v * 255 + .5), 255)
    for row, cells in rows.items():
        total, out, at = 0.0, [], 0
        for n in sorted(cells):
            if n > at and (full := share(total)):
                out.append((at, n, full))
            height, area = cells[n]
            if n < wide and (own := share(total + height - area)):
                out.append((n, n + 1, own))
            total += height
            at = n + 1
        if at < wide and (full := share(total)):
            out.append((at, wide, full))
        yield row, out


class Fade:
    """A gradient, looked up from a table of 256 colours."""

    def __init__(self, stops, spot, spread):
        self.spot, self.spread, self.table = spot, spread, []
        for k in range(256):
            t = k / 255
            before = next((s for s in reversed(stops) if s[0] <= t), stops[0])
            after = next((s for s in stops if s[0] > t), stops[-1])
            u = (t - before[0]) / (after[0] - before[0]) if after[0] > before[0] and t > before[0] else 0.0
            self.table.append(tuple(a + (b - a) * u for a, b in zip(before[1], after[1])))
        self.solid = all(s[1][3] >= 1 for s in stops)

    def at(self, x, y):
        t = self.spot(x + .5, y + .5)
        if t is None:
            return 0, 0, 0, 0.0
        if self.spread == "repeat":
            t %= 1
        elif self.spread == "reflect":
            t = t % 2 if t % 2 <= 1 else 2 - t % 2
        return self.table[0 if t <= 0 else 255 if t >= 1 else int(t * 255 + .5)]


class Drawing:
    def __init__(self, root, side):
        self.root, self.ids, self.rules, self.lost, self.end = root, {}, [], {}, time.monotonic() + SECONDS
        self.soft = False
        for node in root.iter():
            if node.get("id"):
                self.ids.setdefault(node.get("id"), node)
            if tag(node) == "style":
                self.read_rules("".join(node.itertext()))
        self.rules.sort(key=lambda rule: rule[0])
        box = numbers(root.get("viewBox"))
        box = box if len(box) == 4 and box[2] > 0 and box[3] > 0 else None
        w, h = (length(root.get(key), whole, whole) for key, whole in (("width", box[2] if box else 300.0), ("height", box[3] if box else 150.0)))
        if box and not root.get("width"):
            w = h * box[2] / box[3] if root.get("height") else box[2]
        if box and not root.get("height"):
            h = w * box[3] / box[2]
        check(isfinite(w * h) and w > 0 and h > 0 and 1 / 64 <= w / h <= 64, "This SVG has no usable size. Give it a width, a height and a viewBox.")
        scale = side / max(w, h)
        self.wide, self.high = max(round(w * scale), 1), max(round(h * scale), 1)
        self.view = box[2:] if box else [w, h]
        self.base = times((self.wide / w, 0, 0, self.high / h, 0, 0), fitted(root, box, w, h) if box else STILL)
        self.page = bytearray(self.wide * self.high * 4)

    def lose(self, what):
        self.lost[what] = self.lost.get(what, 0) + 1

    def read_rules(self, text):
        text = re.sub(r"/\*.*?\*/|<!--|-->", "", text, flags=re.S)
        for names, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text)[:5000]:
            own = declared(body)
            for name in names.split(","):
                found = re.fullmatch(r"\s*(\*|[A-Za-z][\w-]*)?((?:[.#][\w-]+)*)\s*", name)
                if found and (found[1] or found[2]) and not names.strip().startswith("@"):
                    marks = re.findall(r"[.#][\w-]+", found[2])
                    weight = 100 * sum(m[0] == "#" for m in marks) + 10 * sum(m[0] == "." for m in marks) + (found[1] not in (None, "*", ""))
                    self.rules.append((weight, found[1] if found[1] != "*" else None, {m[1:] for m in marks if m[0] == "."}, {m[1:] for m in marks if m[0] == "#"}, own))
                elif name.strip() and not name.strip().startswith("@"):
                    self.lose("styles for things inside others")

    def style(self, node, above):
        """What counts for a thing: its attributes, then the rules of the file, then its own style."""
        out = {k: above[k] for k in HANDED if k in above}
        out.update((k.rpartition("}")[2], v) for k, v in node.attrib.items())
        for _, name, classes, ids, own in self.rules:
            if (not name or name == tag(node)) and classes <= set((node.get("class") or "").split()) and ids <= {node.get("id")}:
                out.update(own)
        out.update(declared(node.get("style") or ""))
        for key, value in list(out.items()):
            if value == "inherit":
                out[key] = above.get(key, "")
        return out

    def linked(self, text):
        found = re.match(r"\s*(?:url\(\s*[\"']?)?#([^\"')\s]+)", text or "")
        return self.ids.get(found[1]) if found else None

    def paint(self, text, how, alpha, m, lines):
        """A colour or a gradient for something with that outline, or None."""
        text = (text or "").strip()
        if not text or text == "none":
            return None
        if text.startswith("url("):
            node, rest = self.linked(text), text.partition(")")[2].strip()
            if node is not None and tag(node) in ("linearGradient", "radialGradient"):
                return self.fade(node, alpha, m, lines)
            if node is not None:
                self.lose({"pattern": "patterns"}.get(tag(node), "paints of an unknown kind"))
            if not rest or rest == "none":
                return None
            text = rest
        own = colour(text, how.get("color", "black"))
        return own and (*own[:3], own[3] * alpha)

    def fade(self, node, alpha, m, lines):
        chain = [node]
        while (next_ := self.linked(chain[-1].get("href") or chain[-1].get("{http://www.w3.org/1999/xlink}href"))) is not None and next_ not in chain and len(chain) < 20:
            chain.append(next_)
        get = lambda key, usual=None: next((n.get(key) for n in chain if n.get(key) is not None), usual)
        rows = next((r for n in chain if (r := [s for s in n if tag(s) == "stop"])), [])
        stops, last = [], 0.0
        for row in rows:
            own = self.style(row, {})
            at = own.get("offset", "0").strip()
            last = max(last, min(max(length(at, 1.0), 0), 1))
            c = colour(own.get("stop-color", "black"), own.get("color", "black")) or (0, 0, 0, 1.0)
            stops.append((last, (*c[:3], c[3] * share_of(own.get("stop-opacity")) * alpha)))
        if not stops:
            return None
        if len(stops) == 1:
            return stops[0][1]
        points = [p for ring, _ in lines for p in ring]
        whole = get("gradientUnits", "objectBoundingBox") == "userSpaceOnUse"
        wide, high = self.view if whole else (1.0, 1.0)
        if not whole:
            left, top = (min(p[k] for p in points) for k in (0, 1))
            w, h = (max(p[k] for p in points) - v for k, v in ((0, left), (1, top)))
            if not w or not h:
                return stops[-1][1]
            m = times(m, (w, 0, 0, h, left, top))
        back = inverse(times(m, moved(get("gradientTransform"))))
        if back is None:
            return stops[-1][1]
        a, b, c, d, e, f = back
        if tag(chain[0]) == "linearGradient":
            x1, y1, x2, y2 = length(get("x1", "0%"), wide), length(get("y1", "0%"), high), length(get("x2", "100%"), wide), length(get("y2", "0%"), high)
            far = (x2 - x1) ** 2 + (y2 - y1) ** 2
            if not far:
                return stops[-1][1]
            # One number for each step to the right and down.
            u, v = (x2 - x1) / far, (y2 - y1) / far
            gx, gy, g = a * u + b * v, c * u + d * v, (e - x1) * u + (f - y1) * v
            return Fade(stops, lambda x, y: gx * x + gy * y + g, get("spreadMethod"))
        both = hypot(wide, high) / sqrt(2)
        cx, cy, r = length(get("cx", "50%"), wide), length(get("cy", "50%"), high), length(get("r", "50%"), both)
        fx, fy, fr = length(get("fx"), wide, cx), length(get("fy"), high, cy), length(get("fr", "0%"), both)
        if r <= 0:
            return stops[-1][1]
        dx, dy, dr = cx - fx, cy - fy, r - fr
        # A focus on the rim or outside of it moves just inside.
        if hypot(dx, dy) > .999 * r:
            k = .999 * r / hypot(dx, dy)
            fx, fy = cx - dx * k, cy - dy * k
            dx, dy = cx - fx, cy - fy
        qa = dx * dx + dy * dy - dr * dr

        def spot(x, y):
            px, py = a * x + c * y + e - fx, b * x + d * y + f - fy
            qb, qc = px * dx + py * dy + fr * dr, px * px + py * py - fr * fr
            if abs(qa) < 1e-12:
                return qc / (2 * qb) if qb else None
            under = qb * qb - qa * qc
            if under < 0:
                return None
            root = sqrt(under)
            t = max((qb + root) / qa, (qb - root) / qa)
            return t if fr + t * dr >= 0 else None
        return Fade(stops, spot, get("spreadMethod"))

    def fill(self, page, rings, paint, even, clip):
        """Lay a paint onto a page, where the rings and the clip allow it."""
        in_time(self.end)
        fade = isinstance(paint, Fade)
        if not fade:
            red, green, blue = (round(v) for v in paint[:3])
            strength = round(paint[3] * 255)
            if not strength:
                return
            self.soft |= strength < 255
        else:
            self.soft |= not paint.solid
        wide = self.wide
        for row, pieces in cover(rings, wide, self.high, even, self.end):
            base = row * wide
            for a, b, share in pieces:
                mask = None
                if clip:
                    mask = clip[base + a:base + b]
                    if not any(mask):
                        continue
                    if min(mask) == 255:
                        mask = None
                if not fade and mask is None and share == 255 and strength == 255:
                    page[(base + a) * 4:(base + b) * 4] = bytes((red, green, blue, 255)) * (b - a)
                    continue
                for x in range(a, b):
                    if fade:
                        red, green, blue, alpha = paint.at(x, row)
                        alpha = alpha * share
                    else:
                        alpha = strength * share / 255
                    if mask is not None:
                        alpha = alpha * mask[x - a] / 255
                    if alpha <= 0:
                        continue
                    at = (base + x) * 4
                    back = page[at + 3]
                    whole = alpha + back * (255 - alpha) / 255
                    k = alpha / whole
                    page[at:at + 4] = bytes((int(page[at] + (red - page[at]) * k + .5), int(page[at + 1] + (green - page[at + 1]) * k + .5),
                                             int(page[at + 2] + (blue - page[at + 2]) * k + .5), min(int(whole + .5), 255)))

    def clip_of(self, node, m, lines, above, before):
        """Where a clip lets through, as one byte for each pixel."""
        out, m = bytearray(self.wide * self.high), times(m, moved(node.get("transform")))
        if node.get("clipPathUnits") == "objectBoundingBox":
            points = [p for ring, _ in lines for p in ring]
            if not points:
                return out
            left, top = (min(p[k] for p in points) for k in (0, 1))
            m = times(m, (max(p[0] for p in points) - left, 0, 0, max(p[1] for p in points) - top, left, top))

        def walk(node, m, above, depth):
            for kid in node:
                own = self.style(kid, above)
                if own.get("display") == "none" or own.get("visibility") in ("hidden", "collapse"):
                    continue
                n = times(m, moved(own.get("transform")))
                if tag(kid) == "use" and depth < 5:
                    target = self.linked(kid.get("href") or kid.get("{http://www.w3.org/1999/xlink}href"))
                    if target is not None:
                        walk([target], times(n, (1, 0, 0, 1, length(kid.get("x"), self.view[0]), length(kid.get("y"), self.view[1]))), own, depth + 1)
                    continue
                found = shape(kid, own, self.view, size_of(n))
                if found:
                    for row, pieces in cover([[place(n, *p) for p in ring] for ring, _ in found], self.wide, self.high, own.get("clip-rule") == "evenodd", self.end):
                        for a, b, share in pieces:
                            base = row * self.wide
                            if b - a > 4 and share == 255:
                                out[base + a:base + b] = b"\xff" * (b - a)
                            else:
                                for x in range(base + a, base + b):
                                    out[x] = max(out[x], share)
        walk(node, m, {k: v for k, v in above.items() if k == "clip-rule"}, 0)
        if before:
            out = bytearray(a * b // 255 if a and b else 0 for a, b in zip(out, before))
        return out

    def outline(self, node, m, above, depth=0):
        """Everything inside, in the space of `node`, to find its box."""
        own, out = self.style(node, above), []
        for kid in node if tag(node) in ("g", "a", "svg", "switch") else ():
            if depth < 20:
                n = moved(kid.get("transform"))
                out += [([place(n, *p) for p in ring], closed) for ring, closed in self.outline(kid, m, own, depth + 1)]
        return out or shape(node, own, self.view, 1.0) or []

    def draw(self, node, m, above, page, clip, depth=0):
        what = tag(node)
        if what in ("", "defs", "style", "title", "desc", "metadata", "linearGradient", "radialGradient", "clipPath", "mask", "pattern", "symbol", "filter", "marker", "script", "namedview") and depth:
            return
        check(depth < 100, "This SVG is nested too deeply. " + AGAIN)
        own = self.style(node, above)
        if own.get("display") == "none":
            return
        m = times(m, moved(own.get("transform"))) if depth else m
        if what in ("text", "image", "foreignObject", "video"):
            if what != "text" or "".join(node.itertext()).strip():
                self.lose({"text": "letters. Turn them into paths before the export", "image": "pictures inside the drawing"}.get(what, "parts that are no drawing"))
            return
        for key, word in (("filter", "filters such as blur and shadow"), ("mask", "masks")):
            if own.get(key, "none") != "none" and self.linked(own[key]) is not None:
                self.lose(word)
        if own.get("mix-blend-mode", "normal") != "normal":
            self.lose("blend modes")
        cut = self.linked(own.get("clip-path")) if own.get("clip-path", "none") != "none" else None
        if cut is not None and tag(cut) == "clipPath":
            clip = self.clip_of(cut, m, self.outline(node, m, above), own, clip)
        fade, under = share_of(own.get("opacity")), page
        group = what in ("g", "svg", "a", "use", "switch")
        if fade < 1 and group and what != "use" or fade < 1 and what == "use":
            if not fade:
                return
            page = bytearray(len(page))
        if what == "use":
            target = self.linked(node.get("href") or node.get("{http://www.w3.org/1999/xlink}href"))
            if target is not None:
                self.uses = getattr(self, "uses", 0) + 1
                check(depth < 30 and self.uses < 20000, "The parts of this SVG name each other in a circle. " + AGAIN)
                n = times(m, (1, 0, 0, 1, length(node.get("x"), self.view[0]), length(node.get("y"), self.view[1])))
                if tag(target) in ("symbol", "svg"):
                    self.inner(target, n, own, page, clip, depth, node.get("width"), node.get("height"))
                else:
                    self.draw(target, n, own, page, clip, depth + 1)
        elif what == "svg" and depth:
            self.inner(node, times(m, (1, 0, 0, 1, length(node.get("x"), self.view[0]), length(node.get("y"), self.view[1]))), above, page, clip, depth, node.get("width"), node.get("height"))
        elif group:
            for kid in node:
                self.draw(kid, m, own, page, clip, depth + 1)
                if what == "switch" and tag(kid) and tag(kid) != "foreignObject":
                    break
        elif own.get("visibility") not in ("hidden", "collapse"):
            fine = size_of(m)
            pen = length(own.get("stroke-width", "1"), self.view[0], 1.0) * fine if own.get("stroke", "none") != "none" else 0
            lines = shape(node, own, self.view, fine * (2 if pen > 6 else 1))      # The outer edge of a wide line is longer than the curve.
            if lines:
                self.shape_of(lines, own, m, page, clip, fine, fade)
            for key in ("marker-start", "marker-mid", "marker-end"):
                if own.get(key, "none") != "none":
                    self.lose("arrow heads and other markers")
        if page is not under:
            self.soft = True
            line = self.wide * 4
            for row in range(self.high):
                part = page[row * line:(row + 1) * line]
                if any(part[3::4]):
                    for x in range(self.wide):
                        if alpha := part[x * 4 + 3] * fade:
                            at = row * line + x * 4
                            whole = alpha + under[at + 3] * (255 - alpha) / 255
                            for n in range(3):
                                under[at + n] = int(under[at + n] + (part[x * 4 + n] - under[at + n]) * alpha / whole + .5)
                            under[at + 3] = min(int(whole + .5), 255)

    def inner(self, node, m, above, page, clip, depth, wide, high):
        """A drawing in the drawing, or a symbol: it has a size and a view of its own."""
        own, box, view = self.style(node, above), numbers(node.get("viewBox")), self.view
        w, h = length(wide or node.get("width"), view[0], view[0]), length(high or node.get("height"), view[1], view[1])
        if len(box) == 4 and box[2] > 0 and box[3] > 0:
            m, self.view = times(m, fitted(node, box, w, h)), box[2:]
        for kid in node:
            self.draw(kid, m, own, page, clip, depth + 1)
        self.view = view

    def shape_of(self, lines, own, m, page, clip, fine, fade):
        paint = self.paint(own.get("fill", "black"), own, share_of(own.get("fill-opacity")) * fade, m, lines)
        rings = [[place(m, *p) for p in ring] for ring, _ in lines]
        check(all(isfinite(v) and abs(v) < 1e7 for ring in rings for p in ring for v in p), "A shape of this SVG lies far outside of the drawing. " + AGAIN)
        if paint:
            self.fill(page, rings, paint, own.get("fill-rule") == "evenodd", clip)
        paint = self.paint(own.get("stroke"), own, share_of(own.get("stroke-opacity")) * fade, m, lines)
        wide = length(own.get("stroke-width", "1"), hypot(*self.view) / sqrt(2), 1.0)
        if paint and wide > 0:
            sizes = [length(v, hypot(*self.view) / sqrt(2)) for v in re.split(r"[\s,]+", own.get("stroke-dasharray", "none").strip()) if v and v != "none"]
            if sizes and all(v >= 0 for v in sizes) and sum(sizes) > 0:
                lines = dashes(lines, sizes * (1 + len(sizes) % 2), length(own.get("stroke-dashoffset"), 1.0))
            area = stroke(lines, wide, own.get("stroke-linecap", "butt"), own.get("stroke-linejoin", "miter"), (numbers(own.get("stroke-miterlimit")) or [4.0])[0], fine)
            self.fill(page, [[place(m, *p) for p in ring] for ring in area], paint, False, clip)


def declared(text):
    out = {}
    for part in text.split(";"):
        key, colon, value = part.partition(":")
        if colon:
            out[key.strip().lower()] = re.sub(r"\s*!important\s*$", "", value.strip())
    return out


def share_of(text):
    found = re.fullmatch(rf"\s*({NUMBER})\s*(%?)\s*", text or "")
    return min(max(float(found[1]) / (100 if found[2] else 1), 0.0), 1.0) if found else 1.0


def size_of(m):
    return sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0


def fitted(node, box, w, h):
    """How a view box lies in its frame."""
    how = (node.get("preserveAspectRatio") or "xMidYMid meet").split()
    sx, sy = w / box[2], h / box[3]
    if how[0] == "none":
        return sx, 0, 0, sy, -box[0] * sx, -box[1] * sy
    s = max(sx, sy) if "slice" in how else min(sx, sy)
    x = 0 if "xMin" in how[0] else 1 if "xMax" in how[0] else .5
    y = 0 if "YMin" in how[0] else 1 if "YMax" in how[0] else .5
    return s, 0, 0, s, (w - box[2] * s) * x - box[0] * s, (h - box[3] * s) * y - box[1] * s


def tree(data):
    data = bytes(data)
    # Illustrator declares short words for the names of its standards. They are put in here, and nothing else of a declaration counts.
    found = re.search(rb"<!DOCTYPE[^\[>]*(?:\[(.*?)\]\s*)?>", data, re.S)
    if found:
        words = dict(re.findall(rb"<!ENTITY\s+([\w.-]+)\s+[\"']([^\"'&%<]{0,200})[\"']\s*>", found[1] or b"")[:100])
        data = data[:found.start()] + data[found.end():]
        check(len(data) + 200 * data.count(b"&") <= 64 << 20, "This SVG is too large to paint here. Export it as PNG.")
        data = re.sub(rb"&([\w.-]+);", lambda m: words.get(m[1], m[0]), data)
    check(not re.search(rb"<!(?:DOCTYPE|ENTITY)", data), "This SVG declares parts of its own that are not opened here. " + AGAIN)
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError):
        raise ValueError(f"This SVG is cut off or damaged. {AGAIN}") from None
    check(tag(root) == "svg", f"This is no SVG drawing. {AGAIN}")
    check(sum(1 for _ in root.iter()) <= 100000, "This SVG has more than 100,000 parts. Export it as PNG.")
    return root


def words_of(data):
    """Title, maker and licence, as Inkscape and others note them. Nothing is opened for it."""
    from html import unescape
    data = bytes(data)
    begin = data.find(b"<metadata")
    text = data[begin:max(data.find(b"</metadata>", begin), begin)][:1 << 16].decode("utf-8", "replace") if begin >= 0 else ""

    def inner(name):
        nonlocal text
        found = re.search(rf"<dc:{name}\b[^>]*>(.*?)</dc:{name}>", text, re.S)
        text = text.replace(found[0], "") if found else text
        return " ".join(unescape(re.sub(r"<[^>]*>", " ", found[1])).split())[:300] if found else ""
    maker, _, owner, title = (inner(k) for k in ("creator", "contributor", "rights", "title"))
    found = re.search(r"""<cc:license\b[^>]*rdf:resource=["']([^"'<>]{1,200})""", text)
    parts = [p.rstrip(".") for p in (maker, owner, found[1] if found else "") if p]
    return ". ".join(([title.rstrip(".")] if title else []) + parts) if parts else ""


def flat(data, side=SIDE):
    """(width, height, RGBA bytes, what is left out) of a drawing."""
    one = Drawing(tree(data), side)
    try:
        one.draw(one.root, one.base, {}, one.page, None)
    except RecursionError:
        raise ValueError(f"This SVG is nested too deeply. {AGAIN}") from None
    except (OverflowError, ZeroDivisionError):
        raise ValueError(f"A number in this SVG is far too large. {AGAIN}") from None
    check(any(one.page[3::4]), "Nothing of this SVG can be drawn here" + (f": it has only {', '.join(w.partition('.')[0] for w in one.lost)}" if one.lost else "") + ". Turn letters into paths, or export it as PNG.")
    lost = [f"In the drawing: {'; '.join(list(one.lost)[:6])}."] if one.lost else []
    if one.soft:
        lost.append("See-through colours. Where nothing lies behind them, a colour under 40% is a hole here and a stronger one is solid.")
    return one.wide, one.high, bytes(one.page), lost
