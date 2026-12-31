"""Models of a web folder, packed so that the title of a game stands early.

A packed model holds the same GLB file. Only the order of the numbers is another one, which halves shapes, and nothing
is rounded. Large pictures travel twice: a small one inside, and the real one in a file of its own that the page puts in
its place while the title already stands. browser/play/packed.js reads both.
"""
import array
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import zlib

if __package__:
    from . import pictures, web_fit
else:
    import pictures
    import web_fit

check = pictures.check
MAGIC = b"PXZ1"
LARGE = 96 << 10      # A smaller picture is there from the start.
FIRST = 512           # The most dots along a side of the picture that comes first.
ROUGH = {"colour": "60", "normal": "60", "map": "50"}
FORMS = {1: "B", 2: "H", 4: "I"}


def turned(raw, width, lanes):
    """Numbers column by column, each as the step from the one before, lowest bytes first."""
    form, top = FORMS[width], (1 << 8 * width) - 1
    values = array.array(form, raw)
    if sys.byteorder == "big":
        values.byteswap()
    out = bytearray()
    for lane in range(lanes):
        column = values[lane::lanes]
        steps = [(b - a) & top for a, b in zip([0, *column], column)]
        half = 8 * width - 1
        steps = array.array(form, [(s << 1 & top) ^ (top if s >> half else 0) for s in steps])
        if sys.byteorder == "big":
            steps.byteswap()
        data = steps.tobytes()
        for place in range(width):
            out += data[place::width]
    return bytes(out)


def straight(raw, width, lanes):
    """The way back from turned()."""
    rows, top = len(raw) // width // lanes, (1 << 8 * width) - 1
    values = array.array(FORMS[width], bytes(len(raw)))
    for lane in range(lanes):
        data, part = bytearray(rows * width), raw[lane * rows * width:(lane + 1) * rows * width]
        for place in range(width):
            data[place::width] = part[place * rows:(place + 1) * rows]
        v = 0
        for i, z in enumerate(struct.unpack(f"<{rows}{FORMS[width]}", data)):
            v = v + (z >> 1 ^ -(z & 1)) & top
            values[i * lanes + lane] = v
    if sys.byteorder == "big":
        values.byteswap()
    return values.tobytes()


def pack(raw):
    size, = struct.unpack_from("<I", raw, 12)
    doc, start = json.loads(raw[20:20 + size]), 28 + size
    rows, body, seen = [], bytearray(raw), {}
    for a in doc.get("accessors", ()):
        view = a.get("bufferView")
        width, lanes = web_fit.WIDTH.get(a["componentType"]), web_fit.LANES.get(a["type"])
        fits = "sparse" not in a and view is not None and width and lanes and not a.get("byteOffset") and view not in seen
        seen[view] = (width, lanes, a["count"]) if fits else None
    for number, found in seen.items():
        if not found:
            continue
        width, lanes, count = found
        view = doc["bufferViews"][number]
        at, length = start + view.get("byteOffset", 0), view["byteLength"]
        # Only numbers that lie close together at a place of their own.
        if "byteStride" in view or length != width * lanes * count or at % 4 or lanes > 16:
            continue
        body[at:at + length] = turned(raw[at:at + length], width, lanes)
        rows.append((at, length, width, lanes))
    spans = sorted((at, at + length) for at, length, _, _ in rows)
    if any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
        rows, body = [], raw
    text = struct.pack("<I", len(rows)) + b"".join(struct.pack("<4I", *r) for r in rows) + bytes(body)
    return MAGIC + struct.pack("<I", len(text)) + zlib.compress(text, 9)


def unpack(raw):
    check(raw[:4] == MAGIC, "Not a packed model.")
    text = zlib.decompress(raw[8:])
    count, = struct.unpack_from("<I", text)
    check(len(text) == struct.unpack_from("<I", raw, 4)[0], "A packed model is damaged.")
    body = bytearray(text[4 + 16 * count:])
    for i in range(count):
        at, length, width, lanes = struct.unpack_from("<4I", text, 4 + 16 * i)
        body[at:at + length] = straight(bytes(body[at:at + length]), width, lanes)
    return bytes(body)


def pack_all(sdk, models):
    """{slot: (bytes to load first, [(number of the image, its real bytes)])} for {slot: GLB}."""
    found = {slot: web_fit.Model(dict(raw=raw, name="", scene=True, hero=False, metres=1)) for slot, raw in models.items()}
    jobs = {}
    for m in found.values():
        for p in m.pictures.values():
            if len(p.raw) > LARGE:
                jobs.setdefault((hashlib.sha256(p.raw).digest(), p.kind), []).append(p)
    tool = Path(sdk) / "bin" / ("picture.exe" if os.name == "nt" else "picture")
    if not tool.is_file():
        jobs = {}   # The pictures come with their models then.
    with tempfile.TemporaryDirectory(prefix="parallax-pack-") as folder:
        def small(job):
            number, same = job
            same[0].most = FIRST
            same[0].climb(tool, Path(folder), number, ROUGH)
            for p in same:
                p.steps = same[0].steps
        with concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            list(pool.map(small, enumerate(jobs.values())))
    out = {}
    for slot, m in found.items():
        later = []
        for number, p in enumerate(m.pictures.values()):
            if p.steps and len(p.now[2]) * 2 < len(p.raw):
                later.append((number, p.raw))
            else:
                p.steps, p.at = [(*web_fit.pictures_size(p.raw), p.raw)], 0
        raw = m.write() if later else m.raw
        short = pack(raw)
        out[slot] = (short if len(short) < len(raw) * .95 else raw, later)
    return out


def whole(first, later, model):
    """Do the files of one model hold what the model holds?"""
    if not later:
        return first == model
    kept = [p.raw for p in web_fit.Model(dict(raw=model, name="", scene=True, hero=False, metres=1)).pictures.values()]
    mine = [p.raw for p in web_fit.Model(dict(raw=first, name="", scene=True, hero=False, metres=1)).pictures.values()]
    later = dict(later)
    return web_fit.same_shape(model, first) and len(kept) == len(mine) and [later.get(i, raw) for i, raw in enumerate(mine)] == kept
