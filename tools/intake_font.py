"""TrueType and OpenType fonts for the texts of a game.

The desktop players draw letters from one grey sheet. This reads the outlines of a font and draws the same 225
characters as shaders/ui_font.bin, for a plain face (texts) and a bold one (titles and numbers). The browser takes the
font file itself. The file is untrusted, so tools/intake.py runs this in a process of its own.
"""
import json
from pathlib import Path
import re
import struct
import sys
import zlib

if __package__:
    from .adopt_glb import check
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from adopt_glb import check

LIMIT = 32 << 20
EM, WIDE, PAD, CHARS = 48, 2048, 4, 225
EXTRA = [8211, 8212, 8216, 8217, 8220, 8221, 8226, 8230, 8592, 8593, 8594, 8595, 8596, 8597, 8629, 8722, 8984, 9208, 9632, 9633, 9650, 9654, 9656,
         9660, 9662, 9664, 9670, 9671, 9673, 9675, 9679, 9733, 9888, 10003]
CODES = [*range(32, 127), *range(160, 256), *EXTRA]
CAPS = 35 / EM          # Height of a capital letter in the built-in font. Others are scaled to it, so that every sign keeps its size.
POINTS = 20000          # of one letter


class Font:
    """The tables of a font file, and outlines as lists of straight lines."""

    def __init__(self, raw):
        check(12 < len(raw) <= LIMIT, "Expected a font file of at most 32 MiB.")
        if raw[:4] == b"wOFF":
            raw = unwoff(raw)
        if raw[:4] == b"wOF2":
            raw = unwoff2(raw)
        start = struct.unpack_from(">I", raw, 12)[0] if raw[:4] == b"ttcf" else 0
        check(start + 12 <= len(raw) and raw[start:start + 4] in (b"\0\1\0\0", b"OTTO", b"true"), "This is not a TrueType or OpenType font.")
        self.raw, self.tables = raw, {}
        for k in range(struct.unpack_from(">H", raw, start + 4)[0]):
            check(start + 28 + 16 * k <= len(raw), "The font is cut off. Download it again.")
            tag, _, at, size = struct.unpack_from(">4sIII", raw, start + 12 + 16 * k)
            check(at + size <= len(raw), "The font is cut off. Download it again.")
            self.tables[tag.decode("latin-1")] = raw[at:at + size]
        for tag in ("cmap", "head", "hhea", "hmtx", "maxp"):
            check(tag in self.tables, f"The font has no {tag} table, so it cannot be used. Take the font from its original source.")
        self.em = struct.unpack_from(">H", self["head"], 18)[0]
        check(16 <= self.em <= 16384, "The font has a damaged head table.")
        self.count = struct.unpack_from(">H", self["maxp"], 4)[0]
        self.wide = struct.unpack_from(">H", self["hhea"], 34)[0]
        check(0 < self.wide <= self.count and len(self["hmtx"]) >= 4 * self.wide, "The font has damaged letter widths.")
        self.codes = self.read_cmap()
        if "glyf" in self.tables and "loca" in self.tables:
            long = struct.unpack_from(">h", self["head"], 50)[0]
            size = 4 if long else 2
            check(len(self["loca"]) >= size * (self.count + 1), "The font has a damaged loca table.")
            self.loca = [v * (1 if long else 2) for v in struct.unpack_from(f">{self.count + 1}{'I' if long else 'H'}", self["loca"])]
            self.cff = None
        else:
            check("CFF " in self.tables, "This font holds only pictures or a newer kind of outline (CFF2). Take a version with plain TrueType or OpenType outlines.")
            self.cff = Cff(self["CFF "])

    def __getitem__(self, tag):
        return self.tables[tag]

    def read_cmap(self):
        table, best = self["cmap"], None
        for k in range(struct.unpack_from(">H", table, 2)[0]):
            platform, kind, at = struct.unpack_from(">HHI", table, 4 + 8 * k)
            form = struct.unpack_from(">H", table, at)[0]
            rank = {(3, 10): 4, (0, 4): 4, (0, 6): 4, (3, 1): 3, (0, 3): 3, (0, 2): 2, (0, 1): 2, (0, 0): 2, (3, 0): 1}.get((platform, kind), 0)
            if form in (4, 12) and rank and (best is None or rank > best[0]):
                best = rank, form, at, kind == 0 and platform == 3
        check(best, "The font has no Unicode letters. It is an old symbol font.")
        _, form, at, symbol = best
        out = {}
        if form == 12:
            for k in range(min(struct.unpack_from(">I", table, at + 12)[0], len(table) // 12)):
                first, last, glyph = struct.unpack_from(">III", table, at + 16 + 12 * k)
                for code in CODES:
                    if first <= code <= last:
                        out[code] = glyph + code - first
            return out
        n = struct.unpack_from(">H", table, at + 6)[0] // 2
        for code in CODES:
            real = 0xf000 + code if symbol and code < 256 else code
            for k in range(n):
                last = struct.unpack_from(">H", table, at + 14 + 2 * k)[0]
                if real > last:
                    continue
                first, step, offset = (struct.unpack_from(">H", table, at + 16 + 2 * (n * j + k))[0] for j in (1, 2, 3))
                if real >= first:
                    glyph = real if not offset else 0
                    if offset:
                        spot = at + 16 + 2 * (n * 3 + k) + offset + 2 * (real - first)
                        glyph = struct.unpack_from(">H", table, spot)[0] if spot + 2 <= len(table) else 0
                    if glyph or not offset:
                        out[code] = glyph + step & 0xffff
                break
        return {code: glyph for code, glyph in out.items() if 0 < glyph < self.count}

    def advance(self, glyph):
        return struct.unpack_from(">H", self["hmtx"], 4 * min(glyph, self.wide - 1))[0]

    def outline(self, glyph):
        return self.cff.outline(glyph) if self.cff else self.simple(glyph, 0, [0])

    def simple(self, glyph, deep, spent):
        check(0 <= glyph < self.count and deep < 6, "The font has a damaged letter.")
        data = self["glyf"][self.loca[glyph]:self.loca[glyph + 1]]
        if len(data) < 10:
            return []
        rings = struct.unpack_from(">h", data)[0]
        if rings < 0:
            return self.composite(data, deep, spent)
        ends = struct.unpack_from(f">{rings}H", data, 10)
        total = ends[-1] + 1 if ends else 0
        spent[0] += total
        check(spent[0] <= POINTS, "A letter of the font has too many points.")
        at = 10 + 2 * rings
        at += 2 + struct.unpack_from(">H", data, at)[0]
        flags = []
        while len(flags) < total:
            flag = data[at]
            at += 1
            flags.append(flag)
            if flag & 8:
                flags += [flag] * data[at]
                at += 1
        lanes = []
        for short, same in ((2, 16), (4, 32)):
            value, row = 0, []
            for flag in flags[:total]:
                if flag & short:
                    value += data[at] if flag & same else -data[at]
                    at += 1
                elif not flag & same:
                    value += struct.unpack_from(">h", data, at)[0]
                    at += 2
                row.append(value)
            lanes.append(row)
        out, first = [], 0
        for end in ends:
            ring = [(lanes[0][i], lanes[1][i], flags[i] & 1) for i in range(first, end + 1)]
            first = end + 1
            if len(ring) > 1:
                out.append(quadratic(ring))
        return out

    def composite(self, data, deep, spent):
        at, more, out = 10, True, []
        while more:
            flags, glyph = struct.unpack_from(">HH", data, at)
            at += 4
            dx, dy = struct.unpack_from(">hh" if flags & 1 else ">bb", data, at)
            at += 4 if flags & 1 else 2
            a, b, c, d = 1.0, 0.0, 0.0, 1.0
            if flags & 8:
                a = d = struct.unpack_from(">h", data, at)[0] / 16384
                at += 2
            elif flags & 64:
                a, d = (v / 16384 for v in struct.unpack_from(">hh", data, at))
                at += 4
            elif flags & 128:
                a, b, c, d = (v / 16384 for v in struct.unpack_from(">4h", data, at))
                at += 8
            if not flags & 2:
                dx = dy = 0     # Placed by matching points, which hardly any font does.
            out += [[(a * x + c * y + dx, b * x + d * y + dy) for x, y in ring] for ring in self.simple(glyph, deep + 1, spent)]
            more = flags & 32
        return out

    def caps(self):
        """Height of a capital letter as a share of the em."""
        for letter in "HXE":
            if ord(letter) in self.codes:
                rings = self.outline(self.codes[ord(letter)])
                if rings:
                    return max(y for ring in rings for _, y in ring) / self.em
        return CAPS

    def names(self):
        """{0: copyright, 1: family, 2: style, 4: full name, 13: licence, 14: its address}"""
        table, out = self.tables.get("name", b""), {}
        if len(table) < 6:
            return out
        _, count, texts = struct.unpack_from(">HHH", table)
        for k in range(min(count, (len(table) - 6) // 12)):
            platform, kind, language, what, size, at = struct.unpack_from(">6H", table, 6 + 12 * k)
            raw = table[texts + at:texts + at + size]
            if what in (0, 1, 2, 4, 13, 14, 16) and (what not in out or platform == 3 and language == 0x409):
                text = raw.decode("utf-16-be" if platform in (0, 3) else "mac_roman", "replace")
                text = re.sub(r"[^\S\n]+", " ", re.sub(r"\r\n?", "\n", text))
                out[what] = "".join(c for c in text if c == "\n" or c.isprintable()).strip()[:8000]
        return out

    def forbids(self):
        """The font itself says that it may not travel inside other files."""
        table = self.tables.get("OS/2", b"")
        return len(table) >= 10 and struct.unpack_from(">H", table, 8)[0] & 0xf == 2


def unwoff(raw):
    """WOFF is a TrueType or OpenType font whose tables are packed with zlib."""
    flavour, _, count = struct.unpack_from(">4sIH", raw, 4)
    rows, parts, at = [], [], 12 + 16 * count
    for k in range(count):
        tag, start, packed, size, mark = struct.unpack_from(">4sIIII", raw, 44 + 20 * k)
        check(start + packed <= len(raw) and size <= LIMIT and at + size <= 2 * LIMIT, "The font is damaged. Download it again.")
        data = raw[start:start + packed]
        if packed < size:
            try:
                data = zlib.decompressobj().decompress(data, size)
            except zlib.error:
                raise ValueError("The font is damaged. Download it again.") from None
        check(len(data) == size, "The font is damaged. Download it again.")
        rows.append(struct.pack(">4sIII", tag, mark, at, size))
        parts.append(data + b"\0" * (-size % 4))
        at += len(parts[-1])
    return struct.pack(">4sHHHH", flavour, count, 0, 0, 0) + b"".join(rows + parts)


# The tables that WOFF2 names by a number.
TAGS = ("cmap head hhea hmtx maxp name OS/2 post cvt  fpgm glyf loca prep CFF  VORG EBDT EBLC gasp hdmx kern LTSH PCLT VDMX vhea vmtx BASE GDEF GPOS GSUB EBSC JSTF MATH CBDT CBLC COLR CPAL "
        "SVG  sbix acnt avar bdat bloc bsln cvar fdsc feat fmtx fvar gvar hsty just lcar mort morx opbd prop trak Zapf Silf Glat Gloc Feat Sill")
TAGS = [TAGS[k:k + 4] for k in range(0, len(TAGS), 5)]


def by_brotli(data, size):
    """Brotli comes from the library that browsers and desktops bring. Python has none of its own."""
    import ctypes
    for name in ("libbrotlidec.so.1", "libbrotlidec.1.dylib", "/opt/homebrew/lib/libbrotlidec.1.dylib", "/usr/local/lib/libbrotlidec.1.dylib", "brotlidec.dll", "libbrotlidec.dll"):
        try:
            unpack = ctypes.CDLL(name).BrotliDecoderDecompress
            break
        except (OSError, AttributeError):
            continue
    else:
        raise ValueError("Opening a WOFF2 font needs the library libbrotlidec on this computer. Install the package brotli, or take the TTF or OTF of the same font.")
    unpack.argtypes, unpack.restype = [ctypes.c_size_t, ctypes.c_char_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_char_p], ctypes.c_int
    out, made = ctypes.create_string_buffer(size), ctypes.c_size_t(size)
    check(unpack(len(data), data, made, out) == 1 and made.value == size, "This WOFF2 font is damaged. Download it again.")
    return out.raw


class Stream:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, form):
        out = struct.unpack_from(">" + form, self.data, self.at)
        self.at += struct.calcsize(">" + form)
        return out[0]

    def raw(self, size):
        check(self.at + size <= len(self.data), "This WOFF2 font is damaged. Download it again.")
        self.at += size
        return self.data[self.at - size:self.at]

    def number(self):
        """Seven bits in each byte, as many as it takes."""
        out = 0
        for _ in range(5):
            byte = self.take("B")
            out = out << 7 | byte & 127
            if byte < 128:
                return out
        raise ValueError("This WOFF2 font is damaged. Download it again.")

    def short(self):
        first = self.take("B")
        return self.take("H") if first == 253 else self.take("B") + 253 if first == 255 else self.take("B") + 506 if first == 254 else first


def unwoff2(raw):
    """WOFF2 is a font whose tables are packed together with Brotli, and whose outlines are written in a shorter way."""
    flavour, _, count, _, _, packed = struct.unpack_from(">4sIHHII", raw, 4)
    check(0 < count <= 200, "This WOFF2 font is damaged. Download it again.")
    check(flavour != b"ttcf", "This is a collection of several fonts, and browsers do not open these. Take one TTF or OTF.")
    head, rows, total = Stream(raw), [], 0
    head.at = 48
    for _ in range(count):
        mark = head.take("B")
        tag = head.raw(4).decode("latin-1") if mark & 63 == 63 else TAGS[mark & 63]
        size, way = head.number(), mark >> 6
        short = way != 3 if tag in ("glyf", "loca") else way != 0
        stored = head.number() if short else size
        check(size <= LIMIT and stored <= LIMIT and total <= 2 * LIMIT, "This WOFF2 font is damaged. Download it again.")
        rows.append((tag, size, stored, short))
        total += stored
    check(head.at + packed <= len(raw), "This WOFF2 font is cut off. Download it again.")
    data, at, tables, brief = by_brotli(raw[head.at:head.at + packed], total), 0, {}, {}
    for tag, size, stored, short in rows:
        (brief if short else tables)[tag] = data[at:at + stored]
        at += stored
    lefts = None
    if "glyf" in brief:
        tables["glyf"], tables["loca"], lefts = outlines(brief["glyf"])
        tables["head"] = tables["head"][:50] + b"\0\1" + tables["head"][52:]
    if "hmtx" in brief:
        own, wide, glyphs = Stream(brief["hmtx"]), struct.unpack_from(">H", tables["hhea"], 34)[0], struct.unpack_from(">H", tables["maxp"], 4)[0]
        marks = own.take("B")
        check(lefts is not None and 0 < wide <= glyphs <= len(lefts), "This WOFF2 font is damaged. Download it again.")
        widths = [own.take("H") for _ in range(wide)]
        first = lefts[:wide] if marks & 1 else [own.take("h") for _ in range(wide)]
        rest = lefts[wide:glyphs] if marks & 2 else [own.take("h") for _ in range(glyphs - wide)]
        tables["hmtx"] = b"".join(struct.pack(">Hh", w, x) for w, x in zip(widths, first)) + struct.pack(f">{len(rest)}h", *rest)
    tables.pop("DSIG", None)       # A signature of the packed file. It does not fit any more.
    return sfnt(flavour, tables)


def sfnt(flavour, tables):
    """A font file from its tables, with the sums that programs check."""
    def total(data):
        data += b"\0" * (-len(data) % 4)
        return sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xffffffff
    tables = {**tables, "head": tables["head"][:8] + bytes(4) + tables["head"][12:]}
    near = 1
    while near * 2 <= len(tables):
        near *= 2
    out, at, parts = struct.pack(">4sHHHH", flavour, len(tables), near * 16, near.bit_length() - 1, len(tables) * 16 - near * 16), 12 + 16 * len(tables), []
    for tag, data in sorted(tables.items()):
        out += struct.pack(">4sIII", tag.encode("latin-1"), total(data), at, len(data))
        parts.append(data + b"\0" * (-len(data) % 4))
        at += len(parts[-1])
    out += b"".join(parts)
    spot = next(struct.unpack_from(">I", out, 12 + 16 * k + 8)[0] for k in range(len(tables)) if out[12 + 16 * k:16 + 16 * k] == b"head")
    return out[:spot + 8] + struct.pack(">I", 0xb1b0afba - total(out) & 0xffffffff) + out[spot + 12:]


def outlines(data):
    """(glyf, loca, left edge of each letter) from the short form of WOFF2."""
    head = Stream(data)
    _, marks, count, _ = (head.take("H") for _ in range(4))
    streams = [head.take("I") for _ in range(7)]
    counts, points, flags, shapes, parts, boxes, code = (Stream(head.raw(size)) for size in streams)
    smooth = head.raw((count + 7) // 8) if marks & 1 else b""
    chosen = boxes.raw((count + 31 >> 5) << 2)
    out, loca, lefts = bytearray(), [0], []
    for glyph in range(count):
        rings, boxed = counts.take("h"), chosen[glyph >> 3] >> 7 - (glyph & 7) & 1
        if rings == 0:
            check(not boxed, "This WOFF2 font is damaged. Download it again.")
            lefts.append(0)
        elif rings < 0:
            check(boxed, "This WOFF2 font is damaged. Download it again.")
            box, start, more, says = boxes.raw(8), parts.at, True, False
            while more:
                how = parts.take("H")
                parts.raw(2 + (4 if how & 1 else 2) + (2 if how & 8 else 4 if how & 64 else 8 if how & 128 else 0))
                more, says = how & 32, says or how & 256
            out += struct.pack(">h", -1) + box + parts.data[start:parts.at]
            if says:
                size = shapes.short()
                out += struct.pack(">H", size) + code.raw(size)
            lefts.append(struct.unpack(">h", box[:2])[0])
        else:
            ends, last, x, y, rows = [], -1, 0, 0, []
            for _ in range(rings):
                last += points.short()
                ends.append(last)
            check(last < 65536, "This WOFF2 font is damaged. Download it again.")
            for _ in range(last + 1):
                flag = flags.take("B")
                dx, dy = step(flag & 127, shapes)
                x, y = x + dx, y + dy
                rows.append((dx, dy, flag < 128, x, y))
            size = shapes.short()
            if boxed:
                box = boxes.raw(8)
            else:
                xs, ys = [r[3] for r in rows] or [0], [r[4] for r in rows] or [0]
                box = struct.pack(">4h", min(xs), min(ys), max(xs), max(ys))
            out += struct.pack(">h", rings) + box + struct.pack(f">{rings}H", *ends) + struct.pack(">H", size) + code.raw(size)
            over = 64 if smooth and smooth[glyph >> 3] >> 7 - (glyph & 7) & 1 else 0
            out += bytes((1 if on else 0) | (over if k == 0 else 0) | (16 if dx == 0 else 0) | (32 if dy == 0 else 0) for k, (dx, dy, on, _, _) in enumerate(rows))
            out += b"".join(struct.pack(">h", r[0]) for r in rows if r[0]) + b"".join(struct.pack(">h", r[1]) for r in rows if r[1])
            lefts.append(struct.unpack(">h", box[:2])[0])
        out += b"\0" * (-len(out) % 4)
        loca.append(len(out))
        check(len(out) <= LIMIT, "This WOFF2 font is damaged. Download it again.")
    return bytes(out), struct.pack(f">{count + 1}I", *loca), lefts


def step(flag, shapes):
    """The way from one point to the next. Its length decides how many bytes it takes."""
    def signed(bit, value):
        return value if bit & 1 else -value
    if flag < 10:
        return 0, signed(flag, ((flag & 14) << 7) + shapes.take("B"))
    if flag < 20:
        return signed(flag, ((flag - 10 & 14) << 7) + shapes.take("B")), 0
    if flag < 84:
        n, byte = flag - 20, shapes.take("B")
        return signed(flag, 1 + (n & 48) + (byte >> 4)), signed(flag >> 1, 1 + ((n & 12) << 2) + (byte & 15))
    if flag < 120:
        n = flag - 84
        return signed(flag, 1 + (n // 12 << 8) + shapes.take("B")), signed(flag >> 1, 1 + (n % 12 >> 2 << 8) + shapes.take("B"))
    if flag < 124:
        a, b, c = (shapes.take("B") for _ in range(3))
        return signed(flag, (a << 4) + (b >> 4)), signed(flag >> 1, ((b & 15) << 8) + c)
    return signed(flag, shapes.take("H")), signed(flag >> 1, shapes.take("H"))


def quadratic(ring):
    """TrueType curves as lines. Between two control points lies a point in the middle."""
    full = []
    for k, (x, y, on) in enumerate(ring):
        px, py, before = ring[k - 1]
        if not on and not before:
            full.append(((x + px) / 2, (y + py) / 2, 1))
        full.append((x, y, on))
    start = next((k for k, p in enumerate(full) if p[2]), 0)
    full = full[start:] + full[:start]
    out = [full[0][:2]]
    k = 1
    while k < len(full):
        x, y, on = full[k]
        if on:
            out.append((x, y))
            k += 1
            continue
        ex, ey, _ = full[(k + 1) % len(full)]
        sx, sy = out[-1]
        out += [((1 - t) ** 2 * sx + 2 * t * (1 - t) * x + t * t * ex, (1 - t) ** 2 * sy + 2 * t * (1 - t) * y + t * t * ey) for t in (.125, .25, .375, .5, .625, .75, .875, 1)]
        k += 2
    return out


class Cff:
    """The outlines of an OpenType font in PostScript form (Type 2 charstrings)."""

    def __init__(self, data):
        self.data = data
        at = data[2]
        _, at = self.index(at)
        tops, at = self.index(at)
        _, at = self.index(at)
        self.shared, _ = self.index(at)
        check(tops, "The font has damaged outlines.")
        top = self.words(tops[0])
        check(17 in top, "The font has no outlines.")
        self.glyphs, _ = self.index(int(top[17][0]))
        self.own, self.select = [], None
        if (12, 36) in top:     # Fonts for Asian scripts have several sets of parts.
            sets, _ = self.index(int(top[(12, 36)][0]))
            self.own = [self.private(self.words(row)) for row in sets]
            self.select = self.choose(int(top[(12, 37)][0]))
        else:
            self.own = [self.private(top)]

    def index(self, at):
        count = struct.unpack_from(">H", self.data, at)[0]
        if not count:
            return [], at + 2
        size = self.data[at + 2]
        check(1 <= size <= 4 and at + 3 + size * (count + 1) <= len(self.data), "The font has damaged outlines.")
        ends = [int.from_bytes(self.data[at + 3 + size * k:at + 3 + size * (k + 1)], "big") for k in range(count + 1)]
        base = at + 2 + size * (count + 1)
        return [self.data[base + a:base + b] for a, b in zip(ends, ends[1:])], base + ends[-1]

    def words(self, row):
        out, stack, at = {}, [], 0
        while at < len(row):
            b = row[at]
            at += 1
            if b <= 21:
                key = b
                if b == 12:
                    key = 12, row[at]
                    at += 1
                out[key], stack = stack, []
            elif b == 28:
                stack.append(struct.unpack_from(">h", row, at)[0])
                at += 2
            elif b == 29:
                stack.append(struct.unpack_from(">i", row, at)[0])
                at += 4
            elif b == 30:
                text = ""
                while True:
                    pair = row[at]
                    at += 1
                    for n in (pair >> 4, pair & 15):
                        text += "0123456789.EE -f"[n] if n != 12 else "E-"
                    if pair & 15 == 15 or pair >> 4 == 15:
                        break
                try:
                    stack.append(float(text.split("f")[0].strip() or 0))
                except ValueError:
                    stack.append(0.0)
            elif b >= 247:
                stack.append((b - 247) * 256 + row[at] + 108 if b < 251 else -(b - 251) * 256 - row[at] - 108)
                at += 1
            else:
                stack.append(b - 139)
        return out

    def private(self, words):
        if 18 not in words or len(words[18]) < 2:
            return []
        size, at = map(int, words[18][:2])
        own = self.words(self.data[at:at + size])
        return self.index(at + int(own[19][0]))[0] if 19 in own else []

    def choose(self, at):
        if self.data[at] == 0:
            return list(self.data[at + 1:at + 1 + len(self.glyphs)])
        out = []
        for k in range(struct.unpack_from(">H", self.data, at + 1)[0]):
            first, which, last = struct.unpack_from(">HBH", self.data, at + 3 + 3 * k)
            check(first == len(out) and last <= 65535, "The font has damaged outlines.")
            out += [which] * (last - first)
        return out

    def outline(self, glyph):
        check(0 <= glyph < len(self.glyphs), "The font has a damaged letter.")
        which = self.select[glyph] if self.select else 0
        return Pen(self.shared, self.own[which] if which < len(self.own) else []).draw(self.glyphs[glyph])


class Pen:
    """Follows one Type 2 charstring."""

    def __init__(self, shared, own):
        self.shared, self.own, self.stack, self.rings, self.x, self.y = shared, own, [], [], 0.0, 0.0
        self.hints, self.wide, self.steps = 0, False, 0

    def draw(self, code):
        self.run(code, 0)
        return [ring for ring in self.rings if len(ring) > 2]

    def move(self, dx, dy):
        self.x, self.y = self.x + dx, self.y + dy
        self.rings.append([(self.x, self.y)])

    def line(self, dx, dy):
        self.x, self.y = self.x + dx, self.y + dy
        self.rings[-1].append((self.x, self.y))

    def curve(self, a, b, c, d, e, f):
        x0, y0 = self.x, self.y
        x1, y1 = x0 + a, y0 + b
        x2, y2 = x1 + c, y1 + d
        self.x, self.y = x2 + e, y2 + f
        for k in range(1, 9):
            t, u = k / 8, 1 - k / 8
            self.rings[-1].append((u ** 3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * self.x, u ** 3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * self.y))

    def run(self, code, deep):
        """True when the letter is complete."""
        check(deep < 11, "The font has a damaged letter.")
        s, at = self.stack, 0
        while at < len(code):
            self.steps += 1
            check(self.steps < POINTS and len(s) <= 513, "A letter of the font has too many points.")
            b = code[at]
            at += 1
            if b == 28:
                s.append(struct.unpack_from(">h", code, at)[0])
                at += 2
            elif b == 255:
                s.append(struct.unpack_from(">i", code, at)[0] / 65536)
                at += 4
            elif b >= 247:
                s.append((b - 247) * 256 + code[at] + 108 if b < 251 else -(b - 251) * 256 - code[at] - 108)
                at += 1
            elif b >= 32:
                s.append(b - 139)
            elif b in (1, 3, 18, 23, 19, 20):
                self.hints += len(s) // 2
                self.wide = True
                s.clear()
                if b in (19, 20):
                    at += (self.hints + 7) // 8
            elif b in (21, 22, 4):
                need = 2 if b == 21 else 1
                row = s[-need:]
                s.clear()
                self.wide = True
                self.move(*(row if b == 21 else (row[0], 0) if b == 22 else (0, row[0])))
            elif b in (10, 29):
                parts = self.own if b == 10 else self.shared
                k = int(s.pop()) + (107 if len(parts) < 1240 else 1131 if len(parts) < 33900 else 32768)
                check(0 <= k < len(parts), "The font has a damaged letter.")
                if self.run(parts[k], deep + 1):
                    return True
            elif b == 11:
                return False
            elif b == 14:
                return True
            elif b == 12:
                self.flex(code[at])
                at += 1
            else:
                self.shape(b)
        return False

    def shape(self, b):
        s = self.stack
        check(self.rings, "The font has a damaged letter.")
        if b == 5:
            for k in range(0, len(s) - 1, 2):
                self.line(s[k], s[k + 1])
        elif b in (6, 7):
            for k, v in enumerate(s):
                self.line(*((v, 0) if (k % 2 == 0) == (b == 6) else (0, v)))
        elif b in (8, 24):
            for k in range(0, len(s) - 5, 6):
                self.curve(*s[k:k + 6])
            if b == 24:
                self.line(*s[-2:])
        elif b == 25:
            for k in range(0, len(s) - 7, 2):
                self.line(s[k], s[k + 1])
            self.curve(*s[-6:])
        elif b in (26, 27):
            first = s.pop(0) if len(s) % 4 else 0
            for k in range(0, len(s) - 3, 4):
                a, c, d, e = s[k:k + 4]
                self.curve(*((first, a, c, d, 0, e) if b == 26 else (a, first, c, d, e, 0)))
                first = 0
        elif b in (30, 31):
            across, k = b == 31, 0
            while k + 4 <= len(s):
                a, c, d, e = s[k:k + 4]
                k += 4
                rest = s[k] if len(s) - k == 1 else 0
                self.curve(*((a, 0, c, d, rest, e) if across else (0, a, c, d, e, rest)))
                across = not across
        else:
            raise ValueError("The font has a letter that cannot be read.")
        s.clear()

    def flex(self, b):
        s = self.stack
        if b == 34:
            self.curve(s[0], 0, s[1], s[2], s[3], 0)
            self.curve(s[4], 0, s[5], -s[2], s[6], 0)
        elif b == 35:
            self.curve(*s[:6])
            self.curve(*s[6:12])
        elif b == 36:
            self.curve(s[0], s[1], s[2], s[3], s[4], 0)
            self.curve(s[5], 0, s[6], s[7], s[8], -(s[1] + s[3] + s[7]))
        elif b == 37:
            dx, dy = s[0] + s[2] + s[4] + s[6] + s[8], s[1] + s[3] + s[5] + s[7] + s[9]
            self.curve(*s[:6])
            self.curve(*s[6:10], *((s[10], -dy) if abs(dx) > abs(dy) else (-dx, s[10])))
        else:
            raise ValueError("The font has a letter that cannot be read.")
        s.clear()


def paint(rings, scale):
    """(width, height, left, top, grey bytes) of an outline. Each pixel gets the exact share that the letter covers."""
    rings = [[(x * scale, -y * scale) for x, y in ring] for ring in rings]
    points = [p for ring in rings for p in ring]
    if not points:
        return 0, 0, 0, 0, b""
    left, top = (int(min(p[k] for p in points) // 1) for k in (0, 1))
    wide, high = int(-(-max(p[0] for p in points) // 1)) - left, int(-(-max(p[1] for p in points) // 1)) - top
    check(wide <= 1024 and high <= 1024, "The font has a letter of absurd size.")
    if not wide or not high:
        return 0, 0, 0, 0, b""
    sums = [0.0] * ((wide + 2) * high)
    for ring in rings:
        for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
            if y0 == y1:
                continue
            way = 1.0
            if y0 > y1:
                x0, y0, x1, y1, way = x1, y1, x0, y0, -1.0
            slope = (x1 - x0) / (y1 - y0)
            x0, y0, x1, y1 = x0 - left, y0 - top, x1 - left, y1 - top
            y = y0
            while y < y1:
                row = min(int(y), high - 1)
                low = min(row + 1.0, y1)
                if low <= y:
                    break
                xa, xb = x0 + (y - y0) * slope, x0 + (low - y0) * slope
                if xa > xb:
                    xa, xb = xb, xa
                part, base = way * (low - y), row * (wide + 2)
                first, last = int(xa), int(xb)
                if first == last:
                    mid = (xa + xb) / 2 - first
                    sums[base + first] += part * (1 - mid)
                    sums[base + first + 1] += part * mid
                else:
                    # The line crosses several pixels of this row. Each gets the area to its right.
                    done, step = 0.0, part / (xb - xa)
                    for x in range(first, last + 1):
                        a, b = max(xa, x), min(xb, x + 1)
                        share = step * (b - a)
                        mid = (a + b) / 2 - x
                        sums[base + x] += share * (1 - mid)
                        sums[base + x + 1] += share * mid
                y = low
    out = bytearray(wide * high)
    for row in range(high):
        total, base = 0.0, row * (wide + 2)
        for x in range(wide):
            total += sums[base + x]
            out[row * wide + x] = min(255, int(abs(total) * 255 + .5))
    return wide, high, left, top, bytes(out)


def built_in(sdk):
    """Glyph rows and grey sheet of the built-in font: 4 faces with 225 rows each."""
    text = (Path(sdk) / "graphics/ui_font.h").read_text()
    rows = [tuple(map(int, row.split(","))) for row in re.findall(r"\{(-?\d+(?:,-?\d+){6})\}", text)]
    sheet = (Path(sdk) / "shaders/ui_font.bin").read_bytes()
    check(len(rows) == 4 * CHARS and len(sheet) % WIDE == 0, "The built-in font of this kit is damaged.")
    return rows, sheet


def letters(font, face, rows, sheet):
    """[(advance, painted)] for the 225 characters, and those that came from the built-in font."""
    out, lent, scale, caps = [], [], 0, 1
    if font:
        caps = font.caps()
        scale = EM / font.em * min(max(CAPS / max(caps, .05), .7), 1.5)
    for k, code in enumerate(CODES):
        if font and code in font.codes:
            glyph = font.codes[code]
            try:
                drawn = paint(font.outline(glyph), scale)
            except (struct.error, IndexError, TypeError):
                raise ValueError(f"The letter {chr(code)} of the font is damaged. Take the font from its original source.") from None
            check(max(drawn[:2]) < 250 and min(drawn[2:4]) >= -128 and max(drawn[2:4]) < 128, f"The letter {chr(code)} is too large for a game font.")
            out.append((min(round(font.advance(glyph) * scale * 16), 65535), drawn))
            continue
        x, y, wide, high, left, top, advance = rows[face * CHARS + k]
        out.append((advance, (wide, high, left, top, b"".join(sheet[(y + r) * WIDE + x:(y + r) * WIDE + x + wide] for r in range(high)))))
        if font and code < 8592 and code != 173:   # Arrows and signs of the menus are not in most fonts.
            lent.append(chr(code))
    return out, lent


def sheet_of(faces):
    """The file that the desktop players read: PXF1, CRC-32, characters, height, two faces of glyph rows, grey sheet."""
    x = y = PAD
    bottom, rows, spots = y, [], []
    for face in faces:
        for advance, (wide, high, left, top, pixels) in face:
            if x + wide + PAD > WIDE:
                x, y = PAD, bottom + PAD * 2
            rows.append(struct.pack("<HHBBbbH", x, y, wide, high, left, top, advance))
            spots.append((x, y, wide, high, pixels))
            x += wide + PAD * 2
            bottom = max(bottom, y + high)
    tall = (bottom + PAD + 3) // 4 * 4
    check(tall <= 2048, "The letters of this font are too large for one sheet.")
    sheet = bytearray(WIDE * tall)
    for x, y, wide, high, pixels in spots:
        for r in range(high):
            sheet[(y + r) * WIDE + x:(y + r) * WIDE + x + wide] = pixels[r * wide:(r + 1) * wide]
    body = struct.pack("<HH", CHARS, tall) + b"".join(rows) + bytes(sheet)
    return b"PXF1" + struct.pack("<I", zlib.crc32(body)) + body


def work(home, sdk, options):
    """options has files, one for `text` and one for `title`. Writes sheet.font and returns what is in the fonts."""
    rows, sheet = built_in(sdk)
    faces, seen = [], {}
    for face, use in enumerate(("text", "title")):
        name = options["files"].get(use)
        try:
            font = Font(Path(home, name).read_bytes()) if name else None
            if font and Path(home, name).read_bytes()[:4] == b"wOF2":
                Path(home, name + ".plain").write_bytes(font.raw)
            made, lent = letters(font, face, rows, sheet)
            faces.append(made)
            if font:
                own, style = font.names(), []
                table = font.tables.get("OS/2", b"")
                family = own.get(16) or own.get(1) or "Font"
                seen[use] = {"name": (own.get(4) or family)[:80], "caps": round(font.caps(), 3), "wide": round(sum(font.advance(font.codes[c]) for c in range(65, 91) if c in font.codes) / 26 / font.em, 3), "missing": "".join(lent), "forbids": font.forbids(),
                             "weight": struct.unpack_from(">H", table, 4)[0] if len(table) > 6 else 400,
                             "notes": "\n".join(dict.fromkeys(own[k] for k in (4, 0, 13, 14) if own.get(k)))}
                check(len(lent) < 120, f"This font has only {CHARS - len(lent)} of the {CHARS} letters and signs that games use. Take one with Latin letters.")
        except (struct.error, IndexError, KeyError, UnicodeDecodeError, ZeroDivisionError, OverflowError, TypeError, RecursionError):
            raise ValueError("The font is damaged. Take it from its original source.") from None
    Path(home, "sheet.font").write_bytes(sheet_of(faces))
    return {"ok": True, "fonts": seen}


def main(home, sdk):
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
        resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    except (ImportError, ValueError, OSError):
        pass
    try:
        said = work(home, sdk, json.loads(Path(home, "job.json").read_text()))
    except (ValueError, MemoryError) as error:
        said = {"ok": False, "reason": str(error)[:500] or "The font needs too much memory."}
    print(json.dumps(said))
    return 0 if said["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
