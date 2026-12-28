"""Pixel and scene comparisons for Parallax's fixed-size review captures.

This intentionally accepts only 800 x 450 non-interlaced RGB/RGBA PNGs.
The fixed dimensions bound decompression of files from the local library.
"""
import struct
import zlib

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


def rgb(image):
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
            _require((w, h) == (WIDTH, HEIGHT) and depth == 8 and color in (2, 6)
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
    row_bytes = WIDTH * stride
    length = (row_bytes + 1) * HEIGHT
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
        return {k: [a[k], b[k]] for k in a if a[k] != b[k]}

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
    if circuit and list(old) != list(live) and any(op["op"] in ("add", "remove") for op in operations):
        issues.append({"reason": "gate_sequence_changed"})

    def fields(key, a, b, op):
        for field in a:
            if field in op and a[field] != b[field] and op[field] != b[field]:
                issues.append({**key, "field": field, "base": a[field],
                               "current": b[field], "requested": op[field]})

    for op in operations:
        kind = op["op"]
        if kind == "light":
            fields({"scope": "light"}, base.light, current.light, op)
        elif kind == "material":
            slot = op["slot"]
            fields({"scope": "material", "slot": slot}, base.materials[slot], current.materials[slot], op)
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
    return issues
