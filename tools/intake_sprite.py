"""Sprites: Aseprite files, and sheets that a JSON of Aseprite or TexturePacker or a number of columns and rows cuts up.

One frame is a picture like any other. Several become a flat board of one metre height with a clip for each tag, which
both players show as they show any model that moves. The file is untrusted and is read in the worker of tools/intake.py.
"""
from array import array
import json
import re
import struct
import zlib

if __package__:
    from . import adopt_glb
    from . import pictures
else:
    import adopt_glb
    import pictures

check = adopt_glb.check
SIDE = 2048             # of the picture that holds all frames. Many or large ones may take pictures.SIDE.
EDGE = 4                # pixels around each frame that repeat its border, so that no neighbour shines in
FRAMES = 250            # A model has at most 256 joints, and each frame hangs on one.
WORK = 1 << 26          # pixels of all layers in all frames
AGAIN = "Save it again in Aseprite."
MADE = "Parallax Sprite"
SAMPLE = 1 / 60         # Both players keep the poses of a clip in this step and move from one to the next.


class Sprite:
    def __init__(self, form, wide, high):
        self.form, self.wide, self.high = form, wide, high
        self.frames, self.times, self.tags, self.layers, self.notes, self.lost = [], [], [], [], [], []


class Bytes:
    def __init__(self, data, at=0, end=None):
        self.data, self.at, self.end = data, at, len(data) if end is None else end

    def take(self, form):
        size = struct.calcsize("<" + form)
        check(self.at + size <= self.end, f"The Aseprite file is cut off. {AGAIN}")
        out = struct.unpack_from("<" + form, self.data, self.at)
        self.at += size
        return out if len(out) != 1 else out[0]

    def raw(self, size):
        check(0 <= size and self.at + size <= self.end, f"The Aseprite file is cut off. {AGAIN}")
        self.at += size
        return self.data[self.at - size:self.at]

    def text(self):
        return self.raw(self.take("H")).decode("utf-8", "replace")

    def packed(self, size):
        try:
            out = zlib.decompressobj().decompress(self.data[self.at:self.end], size)
        except zlib.error:
            raise ValueError(f"A picture in the Aseprite file is damaged. {AGAIN}") from None
        check(len(out) == size, f"A picture in the Aseprite file is damaged. {AGAIN}")
        return out


# ---- How the colours of two layers mix, all from 0 to 255 ------------------------

def times(a, b):
    return (a * b + 127) // 255


def hard(b, s):
    return times(b, s * 2) if s < 128 else 255 - times(255 - b, 510 - s * 2)


def soft(b, s):
    b, s = b / 255, s / 255
    d = ((16 * b - 12) * b + 4) * b if b <= .25 else b ** .5
    return round(255 * (b - (1 - 2 * s) * b * (1 - b) if s <= .5 else b + (2 * s - 1) * (d - b)))


MIX = {1: times, 2: lambda b, s: b + s - times(b, s), 3: lambda b, s: hard(s, b), 4: min, 5: max,
       6: lambda b, s: 0 if b == 0 else 255 if b >= 255 - s else b * 255 // (255 - s), 7: lambda b, s: 255 if b == 255 else 0 if 255 - b >= s else 255 - (255 - b) * 255 // s,
       8: hard, 9: soft, 10: lambda b, s: abs(b - s), 11: lambda b, s: b + s - 2 * times(b, s),
       16: lambda b, s: min(b + s, 255), 17: lambda b, s: max(b - s, 0), 18: lambda b, s: 0 if b == 0 else 255 if b >= s else b * 255 // s}


def lay(under, wide, high, over, w, h, x, y, strength, mode):
    """Put a picture onto another one, both RGBA, with its left upper corner at x and y."""
    left, right, mix = max(0, -x), min(w, wide - x), MIX.get(mode)
    if left >= right or not strength:
        return
    for row in range(max(0, -y), min(h, high - y)):
        line, to = over[(row * w + left) * 4:(row * w + right) * 4], ((y + row) * wide + x + left) * 4
        alphas = line[3::4]
        if not any(alphas):
            continue
        if strength == 255 and not mix and min(alphas) == 255:
            under[to:to + len(line)] = line
            continue
        for k, alpha in enumerate(alphas):
            if not alpha:
                continue
            a, at, i = times(alpha, strength), to + 4 * k, 4 * k
            back = under[at + 3]
            if not a:
                continue
            if not back:
                under[at:at + 4] = bytes((line[i], line[i + 1], line[i + 2], a))
                continue
            whole = a + back - times(a, back)
            for n in range(3):
                b, s = under[at + n], line[i + n]
                if mix:
                    s = (s * (255 - back) + mix(b, s) * back + 127) // 255
                under[at + n] = min(255, max(0, b + ((s - b) * a * 2 + whole) // (2 * whole)))
            under[at + 3] = whole


# ---- Aseprite ---------------------------------------------------------------------

def read_ase(data, only=None):
    """All frames of an Aseprite file with their layers laid on each other, or the first `only` ones."""
    data = bytes(data)
    head = Bytes(data)
    _, magic, count, wide, high, depth, flags = head.take("IHHHHHI")
    check(magic == 0xA5E0 and depth in (8, 16, 32) and wide and high, f"This is no Aseprite file, or it is damaged. {AGAIN}")
    check(wide * high <= pictures.PIXELS and count, f"The canvas of this Aseprite file is larger than {pictures.PIXELS >> 20} million pixels.")
    head.at = 28
    clear = head.take("B")
    head.at = 34
    ratio = head.take("BB")
    out, palette, layers, sets, cels, spent, at = Sprite("Aseprite", wide, high), {}, [], {}, [], 0, 128
    size, odd = depth // 8, set()

    def colours(raw, back=False):
        """RGBA of the pixels of a cel or a tileset."""
        if size == 4:
            return bytes(raw)
        if size == 2:
            done = bytearray(len(raw) * 2)
            done[0::4] = done[1::4] = done[2::4] = raw[0::2]
            done[3::4] = raw[1::2]
            return bytes(done)
        table = [bytes(palette.get(k, (0, 0, 0, 255))) for k in range(256)]
        if not back:
            table[clear] = bytes(4)
        return b"".join(map(table.__getitem__, raw))
    for frame in range(count):
        part = Bytes(data, at)
        length, magic, old, time, new = part.take("IHHH2xI")
        check(magic == 0xF1FA and length >= 16 and at + length <= len(data), f"The Aseprite file is cut off at frame {frame + 1}. {AGAIN}")
        part.end, own = at + length, []
        out.times.append(max(time, 1) / 1000)
        for _ in range(new or old):
            start = part.at
            long, kind = part.take("IH")
            check(long >= 6 and start + long <= part.end, f"The Aseprite file is damaged. {AGAIN}")
            row = Bytes(data, part.at, start + long)
            part.at = start + long
            if kind == 0x2004:
                marks, sort, level, _, _, mode, strength = row.take("HHHHHHB3x")
                name = row.text()
                layers.append({"name": name, "seen": bool(marks & 1) and not marks & 64, "back": bool(marks & 8), "sort": sort, "level": level, "mode": mode, "strength": strength if flags & 1 else 255,
                               "set": row.take("I") if sort == 2 else None})
            elif kind == 0x2005:
                layer, x, y, strength, sort, order = row.take("HhhBHh5x")
                check(layer < len(layers), f"The Aseprite file is damaged. {AGAIN}")
                own.append((layer + order, order, layer, x, y, strength, sort, row))
            elif kind == 0x2018:
                many = row.take("H8x")
                for _ in range(many):
                    first, last, way, _ = row.take("HHBH6x4x")
                    out.tags.append((row.text(), first, last, way))
            elif kind == 0x2019:
                _, first, last = row.take("III8x")
                check(first <= last < 65536, f"The palette of the Aseprite file is damaged. {AGAIN}")
                for k in range(first, last + 1):
                    marks, *palette[k] = row.take("H4B")
                    if marks & 1:
                        row.text()
            elif kind in (0x0004, 0x0011) and not palette:
                k, old_palette = 0, {}
                for _ in range(row.take("H")):
                    skip, many = row.take("BB")
                    k += skip
                    for _ in range(many or 256):
                        rgb = row.take("3B")
                        old_palette[k] = [*(v if kind == 4 else v * 255 // 63 for v in rgb), 255]
                        k += 1
                palette.update(old_palette)
            elif kind == 0x2023:
                ident, marks, many, w, h, _ = row.take("IIIHHh14x")
                row.text()
                if marks & 1:
                    row.take("II")
                if marks & 2:
                    check(w and h and w * h * many <= WORK, "A tileset in the Aseprite file is too large.")
                    row.take("I")
                    sets[ident] = w, h, many, row.packed(w * h * many * size)
        cels.append(own)
        at += length
        if only and frame + 1 >= only:
            break
    # A group hides and fades what is in it.
    above = []
    for layer in layers:
        above = above[:layer["level"]]
        layer["seen"] &= all(g["seen"] for g in above)
        if flags & 2:
            for g in above:
                layer["strength"] = times(layer["strength"], g["strength"])
        if layer["sort"] == 1:
            above += [layer] * (layer["level"] + 1 - len(above))
    pictures_of = {}

    def picture(frame, layer, row, sort):
        """(width, height, RGBA) of a cel. A linked one is that of an earlier frame."""
        nonlocal spent
        key = frame, layer
        if key in pictures_of:
            return pictures_of[key]
        if sort == 1:
            first = row.take("H")
            check(first < frame, f"The Aseprite file is damaged. {AGAIN}")
            found = next((c for c in cels[first] if c[2] == layer), None)
            made = picture(first, layer, found[7], found[6]) if found else (0, 0, b"")
        else:
            w, h = row.take("HH")
            spent += w * h
            check(w * h <= pictures.PIXELS and spent <= WORK, "The Aseprite file has more pixels than an import may use. Export a sheet, or split it.")
            if sort == 0:
                made = w, h, colours(row.raw(w * h * size), layers[layer]["back"])
            elif sort == 2:
                made = w, h, colours(row.packed(w * h * size), layers[layer]["back"])
            elif sort == 3:
                made = tiles(w, h, layers[layer]["set"], row)
            else:
                raise ValueError("The Aseprite file has a kind of picture that Parallax does not know. Export it as a sheet with JSON.")
        pictures_of[key] = made
        return made

    def tiles(w, h, ident, row):
        nonlocal spent
        bits, mask, *flips = row.take("HIIII10x")
        check(bits == 32 and ident in sets, "The Aseprite file takes its tiles from another file. Embed the tileset and save again.")
        tw, th, many, raw = sets[ident]
        spent += w * h * tw * th
        check(spent <= WORK, "The Aseprite file has more pixels than an import may use. Export a sheet, or split it.")
        grid, whole, line = array("I", row.packed(w * h * 4)), bytearray(w * tw * h * th * 4), w * tw * 4
        if struct.pack("=I", 1) != struct.pack("<I", 1):
            grid.byteswap()
        done = {}
        for n, value in enumerate(grid):
            tile = value & mask
            if not tile:
                continue
            check(tile < many, f"The Aseprite file names a tile that is not there. {AGAIN}")
            if value not in done:
                one = colours(raw[tile * tw * th * size:(tile + 1) * tw * th * size])
                rows = [[one[(y * tw + x) * 4:(y * tw + x) * 4 + 4] for x in range(tw)] for y in range(th)]
                if value & flips[2] and tw == th:
                    rows = [list(r) for r in zip(*rows)]
                if value & flips[0]:
                    rows = [r[::-1] for r in rows]
                if value & flips[1]:
                    rows = rows[::-1]
                done[value] = [b"".join(r) for r in rows]
            for y, part in enumerate(done[value]):
                to = (n // w * th + y) * line + n % w * tw * 4
                whole[to:to + len(part)] = part
        return w * tw, h * th, bytes(whole)
    before = {}
    for frame, own in enumerate(cels):
        canvas = bytearray(wide * high * 4)
        spent += wide * high
        check(spent <= WORK, "The Aseprite file has more pixels than an import may use. Export a sheet, or split it.")
        for _, _, layer, x, y, strength, sort, row in sorted(own, key=lambda c: c[:2]):
            kept = row.at
            now = layers[layer]
            if now["seen"]:
                w, h, raw = picture(frame, layer, row, sort)
                if now["mode"] and now["mode"] not in MIX:
                    odd.add(now["name"])
                lay(canvas, wide, high, raw, w, h, x, y, times(strength, now["strength"]), now["mode"])
            row.at = kept
        key = bytes(canvas)
        out.frames.append(before.setdefault(key, key))
    out.layers = [(row["name"], row["seen"]) for row in layers if row["sort"] != 1]
    if odd:
        out.lost.append(f"The blend mode of {', '.join(sorted(odd)[:4])} (hue, saturation, colour or luminosity) counts as normal here. Merge the layer in Aseprite to keep its look.")
    if ratio[0] and ratio[1] and ratio[0] != ratio[1]:
        out.lost.append(f"The file shows its pixels {ratio[0]} to {ratio[1]}. Here they are square.")
    return out


def flat(data):
    """Width, height and RGBA bytes of the first frame, as a picture."""
    one = read_ase(data, 1)
    return one.wide, one.high, one.frames[0]


# ---- Sheets -----------------------------------------------------------------------

def cut(raw, wide, x, y, w, h):
    return b"".join(raw[((y + k) * wide + x) * 4:((y + k) * wide + x + w) * 4] for k in range(h))


def read_sheet(data, beside, shop):
    """The frames that a JSON of Aseprite or TexturePacker lists."""
    try:
        doc = json.loads(data.decode("utf-8-sig"))
        rows = doc["frames"]
        rows = [(str(k), v) for k, v in rows.items()] if isinstance(rows, dict) else [(str(v.get("filename", n)), v) for n, v in enumerate(rows)]
        meta = doc.get("meta") or {}
        check(rows and all(isinstance(v, dict) for _, v in rows), "This sheet lists no frames.")
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("This JSON is cut off or lists no frames of a sheet. Export it again, with its picture beside it.") from None
    name = str(meta.get("image") or "")
    stem = beside.name.rpartition("/")[2].rpartition(".")[0]
    spot = beside.find(name, pictures.SUFFIXES) if name else None
    spot = spot or next((s for s in (beside.find(f"{stem}.{e}") for e in ("png", "webp", "jpg", "tga")) if s), None)
    check(spot, f"The picture of this sheet, {re.sub('[^ -~]', '?', name or stem + '.png')[-80:]}, is not there. Put it beside the JSON.")
    wide, high, raw = shop.pixels(beside.get(spot), spot.rpartition("/")[2])

    def box(row, *keys):
        values = [row.get(k) for k in keys]
        check(all(type(v) is int and 0 <= v <= 65535 for v in values), "A frame of this sheet has a damaged place. Export it again.")
        return values
    first = rows[0][1]
    own = first.get("sourceSize") if isinstance(first.get("sourceSize"), dict) else first.get("frame") or {}
    out = Sprite("sheet", *box(own, "w", "h"))
    check(out.wide * out.high and out.wide * out.high * len(rows) <= WORK, "The frames of this sheet are too large.")
    names = []
    for title, row in rows:
        check(isinstance(row.get("frame"), dict), "A frame of this sheet has a damaged place. Export it again.")
        x, y, w, h = box(row["frame"], "x", "y", "w", "h")
        turned = row.get("rotated") is True
        fw, fh = (h, w) if turned else (w, h)
        check(x + fw <= wide and y + fh <= high, f"The frame {title[:40]} lies outside its picture. Export the sheet and its JSON together.")
        part = cut(raw, wide, x, y, fw, fh)
        if turned:       # It lies on its side, a quarter turn clockwise.
            part = b"".join(part[(k * fw + (fw - 1 - j)) * 4:(k * fw + (fw - 1 - j)) * 4 + 4] for j in range(h) for k in range(w))
        inner = row.get("spriteSourceSize") if row.get("trimmed") and isinstance(row.get("spriteSourceSize"), dict) else {"x": 0, "y": 0}
        dx, dy = box(inner, "x", "y")
        canvas = bytearray(out.wide * out.high * 4)
        lay(canvas, out.wide, out.high, part, w, h, dx, dy, 255, 0)
        out.frames.append(bytes(canvas))
        time = row.get("duration", 100)
        out.times.append(max(time, 1) / 1000 if isinstance(time, (int, float)) and time < 1e6 else .1)
        names.append(title)
    ways = {"forward": 0, "reverse": 1, "pingpong": 2, "pingpong_reverse": 3}
    for tag in meta.get("frameTags") or ():
        if isinstance(tag, dict) and type(tag.get("from")) is int and type(tag.get("to")) is int:
            out.tags.append((str(tag.get("name", "")), tag["from"], tag["to"], ways.get(tag.get("direction"), 0)))
    if not out.tags:
        # walk_01.png and walk_02.png are one movement.
        groups = {}
        for k, title in enumerate(names):
            groups.setdefault(re.sub(r"[\s_.\-/(]*\d+\)?$", "", re.sub(r"\.(?:png|ase|aseprite|webp)$", "", title, flags=re.I)).rpartition("/")[2] or "", []).append(k)
        if 1 < len(groups) < len(names):
            out.tags = [(title, rows, None, 0) for title, rows in groups.items()]
    out.notes.append(f"Took the frames from {spot.rpartition('/')[2]}.")
    return out


def read_grid(data, name, shop, options):
    """A sheet without a list: columns x rows of frames that are all alike."""
    columns, rows = map(int, options["frames"].split("x"))
    wide, high, raw = shop.pixels(data, name)
    check(wide % columns == 0 and high % rows == 0, f"{name} is {wide} x {high} pixels, and that does not divide into {columns} columns and {rows} rows.")
    out = Sprite("sheet", wide // columns, high // rows)
    for k in range(columns * rows):
        out.frames.append(cut(raw, wide, k % columns * out.wide, k // columns * out.high, out.wide, out.high))
    while len(out.frames) > 1 and not any(out.frames[-1][3::4]):
        out.frames.pop()
    out.times = [.1] * len(out.frames)
    return out


# ---- The board --------------------------------------------------------------------

def order_of(first, last, way):
    rows = first if last is None else list(range(first, last + 1))
    if way & 1:
        rows = rows[::-1]
    return rows + rows[-2:0:-1] if way & 2 else rows


def board(sprite, title, faces=None):
    """One picture with all frames, a board for each, and clips that show one after the other. A figure that is drawn from the
    side `faces` right or left. Its board stands along its way, so a camera beside it sees it, and sees it mirrored on the way back."""
    seen = sorted({k for tag in sprite.tags for k in order_of(*tag[1:])}) if sprite.tags else range(len(sprite.frames))
    unique = {}
    for k in seen:
        unique.setdefault(sprite.frames[k], len(unique))
    check(len(unique) <= FRAMES, f"This sprite has {len(unique)} different frames. A board takes {FRAMES}. Split it by its tags.")
    wide, high = sprite.wide, sprite.high
    # What no frame uses goes away, so that the feet stand on the ground and the picture is small.
    lines = [any(any(f[(y * wide) * 4 + 3:((y + 1) * wide) * 4:4]) for f in unique) for y in range(high)]
    rows = [any(any(f[x * 4 + 3::wide * 4]) for f in unique) for x in range(wide)]
    check(any(lines), "All frames of this sprite are empty, or its layers are hidden.")
    top, low = lines.index(True), high - lines[::-1].index(True)
    left, right = rows.index(True), wide - rows[::-1].index(True)
    w, h, n = right - left, low - top, len(unique)

    def fits(scale, side):
        across = side // (w * scale + 2 * EDGE)
        return across and -(-n // across) * (h * scale + 2 * EDGE) <= side
    limit = SIDE if fits(1, SIDE) else pictures.SIDE
    check(fits(1, limit), f"{n} frames of {w} x {h} pixels do not fit into one picture of {pictures.SIDE}. Export the sprite smaller, or split it by its tags.")
    # Small drawings are kept sharp: every pixel becomes a square of several.
    scale = max(s for s in range(1, 17) if s == 1 or fits(s, limit) and max(w, h) * s <= 1024)
    cell_w, cell_h = w * scale + 2 * EDGE, h * scale + 2 * EDGE
    across = min(limit // cell_w, n)
    # As square as it can be.
    across = min((c for c in range(1, across + 1) if -(-n // c) * cell_h <= limit), key=lambda c: max(c * cell_w, -(-n // c) * cell_h))
    pw, ph = across * cell_w, -(-n // across) * cell_h
    bands = []
    for band in range(-(-n // across)):
        parts = [filled(cut(f, wide, left, top, w, h), w, h) for f in list(unique)[band * across:(band + 1) * across]]
        lines = []
        for y in range(h):
            line = b"".join(part[y * w * 4:y * w * 4 + 4] * EDGE + grown(part[y * w * 4:(y + 1) * w * 4], scale) + part[(y + 1) * w * 4 - 4:(y + 1) * w * 4] * EDGE for part in parts)
            lines += [b"\0" + line + bytes((pw * 4) - len(line))] * (scale + (EDGE if y == 0 else 0) + (EDGE if y == h - 1 else 0))
        bands.append(b"".join(lines))
    picture = pictures.png(pw, ph, 4, b"".join(bands))
    head = json.dumps({"asset": {"version": "2.0", "generator": MADE}, "scene": 0, "scenes": [{"nodes": [0, n + 1]}], "nodes": [{"name": "Sprite", "children": list(range(1, n + 1))}]}).encode()
    head += b" " * (-len(head) % 4)
    glb = adopt_glb.Glb(struct.pack("<4sIII4s", b"glTF", 2, 32 + len(head), len(head), b"JSON") + head + struct.pack("<I4sI", 4, b"BIN\0", 0))
    nodes, half = glb.doc["nodes"], w / h / 2
    points, normals, uv, corners, joints, middles = array("f"), array("f"), array("f"), array("I"), array("H"), array("f", [0, 0, 0])
    turn = {"right": lambda x, y, z: [-z, y, x], "left": lambda x, y, z: [z, y, -x]}.get(faces, lambda x, y, z: [x, y, z])    # Forward is +Z in a model.
    # Two frames that follow each other are whole for a moment, so they never lie in one plane.
    beside = [set() for _ in range(n)]
    for tag, *way in sprite.tags or [(title, 0, len(sprite.frames) - 1, 0)]:
        line = [unique[sprite.frames[k]] for k in order_of(*way)]
        for one, two in zip(line, line[1:] + line[:1]):
            if one != two:
                beside[one].add(two)
                beside[two].add(one)
    steps = []
    for k in range(n):
        steps.append(next(s for s in range(n) if all(j >= k or steps[j] != s for j in beside[k])))
    for k, frame in enumerate(unique):
        # The players blend from pose to pose, so for a moment the next frame grows and the last one shrinks. Each frame has a front
        # and a back board, and grows from the middle of what it shows. So the whole frame covers the small one from both sides.
        drawn = [(x, y) for y in range(top, low) for x in range(left, right) if frame[(y * wide + x) * 4 + 3]] or [(left, top)]
        x, y = (sum(p[i] for p in drawn) / len(drawn) + .5 for i in (0, 1))
        middle = turn((x - left) / h - half, (low - y) / h, 0)
        middles.extend(middle)
        nodes.append({"name": f"Frame {k + 1}", "translation": middle, "scale": [1.0 if k == 0 else 0.0] * 3})
        u, v = k % across * cell_w + EDGE, k // across * cell_h + EDGE
        a, b, c, d = u / pw, (u + w * scale) / pw, v / ph, (v + h * scale) / ph
        for z in (.006 + steps[k] * .0008, -.006 - steps[k] * .0008):
            corners.extend(len(points) // 3 + i for i in ((0, 1, 2, 0, 2, 3) if z > 0 else (0, 2, 1, 0, 3, 2)))
            points.extend(v for x, y in ((-half, 0), (half, 0), (half, 1), (-half, 1)) for v in turn(x, y, z))
            normals.extend(turn(0, 0, 1 if z > 0 else -1) * 4)
            uv.extend([a, d, b, d, b, c, a, c])
            joints.extend([k + 1, 0, 0, 0] * 4)
    # The players measure a figure by its pose, and by the mean of its walk if that is all it has. Two corners that never
    # change keep every sprite as high and as wide as its board. Their triangle has no surface.
    points.extend([*turn(-half, 0, 0), *turn(half, 1, 0)])
    normals.extend(turn(0, 0, 1) * 2)
    uv.extend([0, 0] * 2)
    corners.extend([8 * n, 8 * n + 1, 8 * n + 1])
    joints.extend([0, 0, 0, 0] * 2)
    nodes.append({"name": "Board", "mesh": 0, "skin": 0})
    doc = glb.doc
    doc["images"], doc["textures"] = [{"mimeType": "image/png", "bufferView": glb.add_view(picture)}], [{"source": 0}]
    doc["materials"] = [{"name": "Sprite", "alphaMode": "MASK", "alphaCutoff": .4, "doubleSided": True, "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": .8, "baseColorTexture": {"index": 0}}}]
    doc["meshes"] = [{"name": "Sprite", "primitives": [{"attributes": {
        "POSITION": glb.add_accessor(points, "VEC3"), "NORMAL": glb.add_accessor(normals, "VEC3"), "TEXCOORD_0": glb.add_accessor(uv, "VEC2"),
        "JOINTS_0": glb.add_accessor(joints, "VEC4"), "WEIGHTS_0": glb.add_accessor(array("f", [1, 0, 0, 0] * (8 * n + 2)), "VEC4")},
        "indices": glb.add_accessor(corners, "SCALAR"), "material": 0}]}]
    still = [v for k in range(n + 1) for v in (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *(-m for m in middles[3 * k:3 * k + 3]), 1)]
    doc["skins"] = [{"joints": list(range(n + 1)), "skeleton": 0, "inverseBindMatrices": glb.add_accessor(array("f", still), "MAT4")}]
    doc["animations"], names = [], set()
    for tag, *way in sprite.tags or [(title, 0, len(sprite.frames) - 1, 0)]:
        base = name = re.sub("[^ -~]", "", tag).strip()[:70] or title
        while name in names:
            name = f"{base} {len(names) + 1}"
        names.add(name)
        clip, at, shown = {"name": name, "samplers": [], "channels": []}, 0.0, []
        for k in order_of(*way):
            one = unique[sprite.frames[k]]
            if shown and shown[-1][0] == one:
                shown[-1][2] = at + sprite.times[k]
            else:
                shown.append([one, at, at + sprite.times[k]])
            at += sprite.times[k]
        check(at < 1200, "A movement of this sprite is longer than 20 minutes.")
        for one in range(n):
            keys = {0.0: 0.0, at: 0.0}
            for k, begin, end in shown:
                if k == one:
                    keys[max(begin - SAMPLE, 0.0)] = 1.0       # A moment early, so that there is always one whole frame.
                    keys[end] = 0.0 if end < at else 1.0
            times_, last = sorted(keys), shown[-1][0] == one
            keys[at] = 1.0 if last else 0.0
            clip["samplers"].append({"interpolation": "STEP", "input": glb.add_accessor(array("f", times_), "SCALAR"),
                                     "output": glb.add_accessor(array("f", [v for t in times_ for v in [keys[t]] * 3]), "VEC3")})
            clip["channels"].append({"sampler": len(clip["samplers"]) - 1, "target": {"node": one + 1, "path": "scale"}})
        doc["animations"].append(clip)
    check(len(names) <= 128, "This sprite has more than 128 tags.")
    return glb.pack(), {"size_m": [round(w / h, 4), 1.0, 0.0], "frames": len(sprite.frames), "size_px": [wide, high], "clips": [c["name"] for c in doc["animations"]][:40]}, (left, top, right, low)


def grown(line, scale):
    return line if scale == 1 else b"".join(line[k:k + 4] * scale for k in range(0, len(line), 4))


def filled(raw, w, h):
    """Clear pixels beside a drawn one take its colour, so that no dark rim appears where the players mix them."""
    alphas = raw[3::4]
    if 0 not in alphas:
        return raw
    out = bytearray(raw)
    for k, alpha in enumerate(alphas):
        if not alpha:
            x = k % w
            for near, ok in ((k - 1, x), (k + 1, x < w - 1), (k - w, k >= w), (k + w, k < w * (h - 1))):
                if ok and alphas[near]:
                    out[k * 4:k * 4 + 3] = raw[near * 4:near * 4 + 3]
                    break
    return bytes(out)


def is_board(raw):
    """"sprite" for a model of this reader, "picture" for a flat board with one picture, or nothing."""
    if __package__:
        from .intake_maps import is_panel
    else:
        from intake_maps import is_panel
    glb = adopt_glb.Glb(raw)
    return "sprite" if glb.doc.get("asset", {}).get("generator") == MADE else "picture" if is_panel(glb) else ""


def moving(raw, form, options):
    """Does this picture hold more than one frame?"""
    return form == "sheet" or bool(options.get("frames")) or form == "ase" and struct.unpack_from("<H", raw, 6)[0] > 1


def work(raw, form, beside, shop, options, title):
    """(GLB, facts, changed, left out) for a sprite with several frames."""
    name = beside.name.rpartition("/")[2]
    for key in ("material", "normal", "repeat"):
        check(options.get(key) is None, f"The field {key} belongs to pictures of a material, and this file is a sprite with frames.")
    check(not (options.get("frames") and form in ("ase", "sheet")), "This file says itself where its frames are. Leave how.frames out.")
    sprite = read_ase(raw) if form == "ase" else read_sheet(raw, beside, shop) if form == "sheet" else read_grid(raw, name, shop, options)
    if options.get("fps"):
        sprite.times = [1 / options["fps"]] * len(sprite.frames)
    many = len(sprite.frames)
    kept = [tag for tag in sprite.tags if (all(0 <= k < many for k in tag[1]) if tag[2] is None else 0 <= tag[1] <= tag[2] < many)]
    if len(kept) < len(sprite.tags):
        sprite.lost.append("Tags whose frames are not there.")
    sprite.tags = kept
    made, facts, (left, top, right, low) = board(sprite, title, options.get("faces"))
    if options.get("faces"):
        facts["faces"] = options["faces"]
    if sprite.tags:
        sprite.notes.append(f"Each tag is a clip: {', '.join(facts['clips'][:8])}{' and more' if len(facts['clips']) > 8 else ''}. The players look for names such as idle, walk, run and jump.")
        loose = many - len({k for tag in sprite.tags for k in order_of(*tag[1:])})
        if loose:
            sprite.lost.append(f"{loose} frame{'s' if loose > 1 else ''} outside of all tags.")
    if (left, top, right, low) != (0, 0, sprite.wide, sprite.high):
        sprite.notes.append(f"Empty borders that no frame uses are cut off: {right - left} x {low - top} of {sprite.wide} x {sprite.high} pixels stay.")
    if hidden := [layer for layer, seen in sprite.layers if not seen]:
        sprite.lost.append(f"Hidden layers: {', '.join(re.sub('[^ -~]', '?', n)[:40] for n in hidden[:6])}{' and more' if len(hidden) > 6 else ''}.")
    if sprite.layers:
        facts["layers"] = [re.sub("[^ -~]", "?", n)[:60] for n, seen in sprite.layers if seen][:24]
    sprite.notes.append(("The board stands along the way of the figure: a camera beside it sees it walk, and mirrored on the way back. " if options.get("faces") else
                         "The sprite is a flat board of 1 m height, seen from both sides, mirrored from behind. A figure of a side view needs how.faces, or it is seen edge-on when it walks. ") + "Import the file again with replace_model after a change: places, rules and settings stay.")
    return made, {"format": "Aseprite" if form == "ase" else "Sprite sheet", **facts}, shop.notes + sprite.notes, sprite.lost
