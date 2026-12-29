"""Pixel and scene comparisons for Parallax's fixed-size review captures.

This intentionally accepts only 800 x 450 non-interlaced RGB/RGBA PNGs.
The fixed dimensions bound decompression of files from the local library.
"""
import struct
import zlib

if __package__:
    from . import game_scene
else:
    import game_scene

WIDTH, HEIGHT = 800, 450
PNG = b"\x89PNG\r\n\x1a\n"


def _chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def _require(condition):
    if not condition:
        raise ValueError("Invalid review PNG. Capture a new baseline with the native player.")


def _unfilter(row, previous, kind, stride):
    # SDL's built-in encoder uses the fast, unfiltered path. Allow the
    # standard filters when a platform supplies another PNG backend.
    _require(kind <= 4)
    if not kind:
        return
    for i, value in enumerate(row):
        left = row[i - stride] if i >= stride else 0
        up = previous[i]
        if kind == 1:
            estimate = left
        elif kind == 2:
            estimate = up
        elif kind == 3:
            estimate = (left + up) // 2
        else:
            corner = previous[i - stride] if i >= stride else 0
            p = left + up - corner
            a, b, c = abs(p - left), abs(p - up), abs(p - corner)
            estimate = left if a <= b and a <= c else up if b <= c else corner
        row[i] = (value + estimate) & 255


def rgb(image, width=WIDTH, height=HEIGHT):
    """Validate framing, dimensions, filters and channel layout. Ignore alpha."""
    _require(image.startswith(PNG) and len(image) <= 8 << 20)
    pos = len(PNG)
    stride = 0
    data = bytearray()
    while True:
        _require(pos + 12 <= len(image))
        size, kind = struct.unpack_from(">I4s", image, pos)
        end = pos + 8 + size
        _require(end + 4 <= len(image))
        _require(zlib.crc32(image[pos + 4:end]) == struct.unpack_from(">I", image, end)[0])
        chunk = image[pos + 8:end]
        if not stride:
            _require(kind == b"IHDR" and size == 13)
            w, h, depth, color, method, filt, interlace = struct.unpack(">IIBBBBB", chunk)
            _require((w, h) == (width, height) and depth == 8 and color in (2, 6)
                     and method == filt == interlace == 0)
            stride = 3 if color == 2 else 4
        elif kind == b"IDAT":
            data.extend(chunk)
        elif kind == b"IEND":
            _require(size == 0 and end + 4 == len(image))
            break
        else:
            _require(kind[0] & 32)  # skip ancillary chunks, never interpret metadata
        pos = end + 4
    row_bytes = width * stride
    length = (row_bytes + 1) * height
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(data, length + 1)
    except zlib.error as exc:
        raise ValueError("Corrupt image data in review capture.") from exc
    _require(len(raw) == length and decoder.eof and not decoder.unused_data)
    pixels = bytearray()
    previous = bytearray(row_bytes)
    for offset in range(0, length, row_bytes + 1):
        row = bytearray(raw[offset + 1:offset + row_bytes + 1])
        _unfilter(row, previous, raw[offset], stride)
        pixels.extend(row)
        previous = row
    if stride == 4:
        del pixels[3::4]
    return pixels


def pack(width, height, pixels):
    """Encode RGB rows. The caller owns the size limits."""
    row = width * 3
    data = b"".join(b"\0" + pixels[i:i + row] for i in range(0, row * height, row))
    return (PNG + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(data, 6)) + _chunk(b"IEND", b""))


def centre(pixels, width, height, w, h):
    left, top = (width - w) // 2 * 3, (height - h) // 2
    return b"".join(bytes(pixels[(y * width) * 3 + left:(y * width) * 3 + left + w * 3]) for y in range(top, top + h))


def halve(pixels, width, height):
    """Average 2 by 2 blocks. Both sides must be even."""
    out, row = bytearray(width // 2 * (height // 2) * 3), width * 3
    for y in range(0, height, 2):
        a, b = pixels[y * row:(y + 1) * row], pixels[(y + 1) * row:(y + 2) * row]
        start = y // 2 * (row // 2)
        for c in range(3):
            out[start + c:start + row // 2:3] = bytes(
                (p + q + r + s + 2) >> 2 for p, q, r, s in zip(a[c::6], a[c + 3::6], b[c::6], b[c + 3::6]))
    return bytes(out)


def sheet(cells, width, height, columns):
    """Place equal cells in reading order with a thin gap between them."""
    gap, rows = 6, -(-len(cells) // columns)
    full = columns * (width + gap) - gap
    blank = bytes((24, 27, 33))
    out = []
    for r in range(rows):
        line = cells[r * columns:(r + 1) * columns]
        line += [blank * (width * height)] * (columns - len(line))
        for y in range(height):
            out.append((blank * gap).join(c[y * width * 3:(y + 1) * width * 3] for c in line))
        if r + 1 < rows:
            out.append(blank * (full * gap))
    return pack(full, rows * (height + gap) - gap, b"".join(out))


def compare(before, after, tolerance, budget, include_image):
    """Count a pixel once when any absolute RGB channel delta exceeds tolerance."""
    left, right = rgb(before), rgb(after)
    changed = total = peak = 0
    x0, y0, x1, y1 = WIDTH, HEIGHT, -1, -1
    heat = bytearray(len(left)) if include_image else None
    for i in range(0, len(left), 3):
        r = abs(left[i] - right[i])
        g = abs(left[i + 1] - right[i + 1])
        b = abs(left[i + 2] - right[i + 2])
        delta = max(r, g, b)
        peak = max(peak, delta)
        total += r + g + b
        if delta > tolerance:
            changed += 1
            y, x = divmod(i // 3, WIDTH)
            x0, y0 = min(x0, x), min(y0, y)
            x1, y1 = max(x1, x), max(y1, y)
            if include_image:
                # Violet for subtle differences, gold for large differences.
                heat[i] = min(255, 150 + delta * 3)
                heat[i + 1] = min(230, 30 + delta * 2)
                heat[i + 2] = max(15, 240 - delta * 4)
        elif include_image:
            heat[i] = heat[i + 1] = heat[i + 2] = (right[i] + 2*right[i+1] + right[i+2]) // 16
    result = {"width": WIDTH, "height": HEIGHT, "tolerance": tolerance,
              "max_changed_pixels": budget, "passed": changed <= budget, "changed_pixels": changed,
              "peak_channel_error": peak, "mean_channel_error": total / len(left),
              "bounds": {"x": x0, "y": y0, "width": x1-x0+1, "height": y1-y0+1} if changed else None}
    if not include_image:
        return result, None
    # One inline image works in clients that display only the first PNG.
    result["panels"] = ["baseline", "candidate", "difference"]
    header = struct.pack(">IIBBBBB", WIDTH * 3, HEIGHT, 8, 2, 0, 0, 0)
    data = bytearray()
    for offset in range(0, len(left), WIDTH * 3):
        data.append(0)
        for source in (left, right, heat):
            data.extend(source[offset:offset + WIDTH * 3])
    strip = PNG + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(data, 3)) + _chunk(b"IEND", b"")
    return result, strip


def scene_delta(base, current):
    """Semantic changes only. Reordering explicitly matters for gate courses."""
    def changed(a, b):
        # Name and group are omitted when empty. Include additions and clears.
        return {k: [a.get(k, ""), b.get(k, "")] for k in a | b if a.get(k) != b.get(k)}

    old = {p["id"]: p for p in base.instances}
    new = {p["id"]: p for p in current.instances}
    return {
        "added": [p for i, p in new.items() if i not in old],
        "removed": [i for i in old if i not in new],
        "edited": [{"id": i, "fields": changed(old[i], p)} for i, p in new.items()
                   if i in old and old[i] != p],
        "light": changed(base.light, current.light),
        "materials": [{"slot": i, "fields": changed(a, b)}
                      for i, (a, b) in enumerate(zip(base.materials, current.materials)) if a != b],
        "order_changed": [i for i in old if i in new] != [i for i in new if i in old],
        **(game_scene.delta(base.game, current.game) if base.game or current.game else {}),
    }


def conflicts(base, current, operations, circuit):
    """Keep intent per field, even if an agent explicitly sets the old value.

    New IDs are issued by the current head. Never retarget an edit of a
    guessed new ID to another writer's concurrent insertion.
    """
    old = {p["id"]: p for p in base.instances}
    live = {p["id"]: p for p in current.instances}
    issues = []
    if current.next_id < base.next_id:
        issues.append({"reason": "id_counter_rewound"})
    if circuit and list(old) != list(live) and any(op["op"] in ("add", "copy", "remove") for op in operations):
        issues.append({"reason": "gate_sequence_changed"})

    def disagree(key, a, b, op):
        for field in a | b:
            before, now = a.get(field, ""), b.get(field, "")
            if field in op and before != now and op[field] != now:
                yield {**key, "field": field, "base": before, "current": now, "requested": op[field]}

    def fields(*args):
        issues.extend(disagree(*args))

    for op in operations:
        kind = op["op"]
        if kind == "light":
            fields({"scope": "light"}, base.light, current.light, op)
        elif kind == "material":
            slot = op["slot"]
            fields({"scope": "material", "slot": slot}, base.materials[slot], current.materials[slot], op)
        elif kind == "transform":
            # A relative transform cannot be replayed against an already
            # moved pivot or member. Metadata and untouched axes can merge.
            axes = ("x", "z", "yaw") if op.get("turns") else tuple(k for k in ("x", "z") if op.get("d" + k))
            for ident in op["ids"]:
                if ident not in old:
                    issues.append({"id": ident, "reason": "absent_from_base"})
                elif ident not in live:
                    issues.append({"id": ident, "reason": "removed_by_peer"})
                else:
                    for field in axes:
                        if old[ident][field] != live[ident][field]:
                            issues.append({"scope": "placement", "id": ident, "field": field,
                                           "base": old[ident][field], "current": live[ident][field],
                                           "reason": "transform_input_changed"})
        elif kind == "copy":
            # The copy would not be what its author saw.
            for ident in op["ids"]:
                if ident not in old:
                    issues.append({"id": ident, "reason": "absent_from_base"})
                elif ident not in live:
                    issues.append({"id": ident, "reason": "removed_by_peer"})
                elif old[ident] != live[ident]:
                    issues.append({"id": ident, "reason": "edited_by_peer"})
        elif kind in ("remove", "edit"):
            ident = op["id"]
            if ident not in old:
                issues.append({"id": ident, "reason": "absent_from_base"})
            elif ident not in live:
                issues.append({"id": ident, "reason": "removed_by_peer"})
            elif kind == "remove" and old[ident] != live[ident]:
                issues.append({"id": ident, "reason": "edited_by_peer"})
            elif kind == "edit":
                fields({"scope": "placement", "id": ident}, old[ident], live[ident], op)
    if base.game or current.game or any(op["op"] in game_scene.KINDS for op in operations):
        issues.extend(game_scene.conflicts(base.game, current.game, old.keys(), live.keys(), operations, disagree))
    return issues
